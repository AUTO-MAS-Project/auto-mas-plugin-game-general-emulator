"""通用模拟器的设备生命周期、应用与窗口操作。"""

import asyncio
from pathlib import Path
from typing import BinaryIO, Literal
from uuid import UUID

from auto_mas_core import (
    BackgroundTaskGroup,
    Config,
    DeviceStatus,
    EmulatorControl,
    EmulatorExpect,
    LockTicket,
)
from auto_mas_core.devices import DeviceInfo, DeviceRef
from auto_mas_core.host.config_errors import ReportableError
from auto_mas_core.utils import IS_WINDOWS, ProcessManager, get_logger

from .adb import CLOSE_ADB_PREPARATION_TIMEOUT, Adb
from .config import GeneralDevice, GeneralGame
from .process import LaunchAudio, find_window_process, has_window, maximize_window

logger = get_logger("通用模拟器")


class Control(EmulatorControl[GeneralGame, GeneralDevice]):
    def __init__(self, config: GeneralGame | None = None) -> None:
        super().__init__(config=config)
        self.background_tasks: BackgroundTaskGroup | None = None
        self._operation = asyncio.Lock()
        self._resources: dict[UUID, tuple[Adb, BinaryIO]] = {}
        # 只登记自己启动的进程，定位到外部窗口不意味着可以关闭它。
        self._launched: dict[UUID, ProcessManager] = {}
        self._audio: dict[UUID, LaunchAudio] = {}

    @property
    def busy(self) -> bool:
        return self._operation.locked()

    def _adb(self, uid: UUID) -> Adb:
        return Adb(self.config.devices[uid], self.config.info.adb_path)

    async def _host_process(self, device: GeneralDevice) -> ProcessManager | None:
        manager = self._launched.get(device.uid)
        if manager is not None and await manager.is_running():
            return manager
        return await find_window_process(self.config.info.path, device.info.arguments)

    async def refresh(self) -> None:
        async with self.operation_scope(self._operation):
            await self._refresh()

    async def _refresh(self) -> None:
        for device in self.config.devices.values():
            if not device.info.adb_address:
                await device.update_status(DeviceStatus.OFFLINE)
                continue
            adb = self._adb(device.uid)
            status = await adb.status()
            if status != DeviceStatus.ONLINE:
                await device.update_status(status)
                continue
            manager = await self._host_process(device)
            owned = manager is not None and manager.launched_process is not None
            await device.update_status(
                status,
                can_close=owned or await adb.can_close(),
                has_window=manager is not None
                and await asyncio.to_thread(has_window, manager),
            )

    async def _on_device_subscribed(
        self, device_uid: UUID, expect: object | None
    ) -> None:
        if expect is not None and not isinstance(expect, EmulatorExpect):
            raise TypeError("通用模拟器期望须为 EmulatorExpect")
        adb = self._adb(device_uid)
        self._resources[device_uid] = (adb, adb.acquire())
        await self._try_restore_display(adb)

    async def _try_restore_display(self, adb: Adb) -> None:
        try:
            await adb.restore_display()
        except Exception as error:  # noqa: BLE001 - 离线设备开机后才可写入显示设置
            logger.warning(f"配置恢复失败，保留原备份并继续：{error}")

    async def _on_device_unsubscribed(self, device_uid: UUID) -> None:
        resource = self._resources.pop(device_uid, None)
        if resource is not None:
            adb, handle = resource
            await adb.restore_and_release(handle)

    async def restore_resources(self) -> None:
        for device in self.config.devices.values():
            if not device.session.backup:
                continue
            try:
                adb = self._adb(device.uid)
                handle = adb.acquire()
                await adb.restore_and_release(handle)
            except Exception as error:  # noqa: BLE001 - 单台设备离线不妨碍其余设备恢复
                logger.warning(f"启动恢复失败，留待下次尝试：{error}")

    async def _ensure_online(self, adb: Adb) -> None:
        if await adb.status() == DeviceStatus.ONLINE:
            return
        uid = adb.device.uid
        path = self.config.info.path
        current = self._launched.get(uid)
        launched = None
        if path is not None and (current is None or not await current.is_running()):
            launched = ProcessManager()
            await launched.open_process(
                path, *adb.device.info.arguments, breakaway=True
            )
            self._launched[uid] = launched
        wait_time = self.config.info.max_wait_time
        deadline = asyncio.timeout(wait_time)
        try:
            async with deadline:
                while await adb.status() != DeviceStatus.ONLINE:
                    await asyncio.sleep(1)
        except TimeoutError as error:
            if not deadline.expired():
                raise
            address = adb.address.strip()
            detail = f"{wait_time} 秒" + (f"，{address}" if address else "")
            raise ReportableError(
                f"等待模拟器 ADB 在线超时（{detail}），请检查模拟器是否已启动以及 ADB 地址是否正确"
            ) from error
        if launched is None or not IS_WINDOWS or self.background_tasks is None:
            return
        await self._restore_audio(uid)
        pid = launched.main_pid
        if pid is not None and Config.setting.Function.IfSilence:
            audio = await LaunchAudio.start(self.background_tasks, pid)
            if audio is not None:
                self._audio[uid] = audio

    async def open(
        self, device_uid: UUID, package: str | None = None, *, ticket: LockTicket
    ) -> None:
        self.check_subscription(device_uid, ticket)
        async with self.operation_scope(self._operation):
            adb = self._adb(device_uid)
            await self._ensure_online(adb)
            sub = self._subs.get(device_uid)
            if sub and isinstance(sub.expect, EmulatorExpect):
                if adb.device.info.auto_adjust_display:
                    await adb.apply_display(sub.expect)
                elif adb.device.session.backup:
                    # 订阅时设备可能还离线，启动游戏前再尝试恢复上次遗留的原值。
                    await self._try_restore_display(adb)
            if package:
                await adb.launch_app(package)
            await self._refresh()

    async def _restore_before_close(self, device_uid: UUID, ticket: LockTicket) -> None:
        # 只恢复本次订阅在仍在线时保存的显示设置；关机后 ADB 已不能写入。
        sub = self._subs.get(device_uid)
        resource = self._resources.get(device_uid)
        if sub is None or sub.ticket != ticket or resource is None:
            return
        try:
            # 复用关闭能力探测的短预算，为真正关机和状态检查留出时间。
            async with asyncio.timeout(CLOSE_ADB_PREPARATION_TIMEOUT):
                await resource[0].restore_display()
        except TimeoutError:
            logger.warning("关闭前恢复显示设置超时，保留原备份并继续关闭")
        except Exception as error:  # noqa: BLE001 - 恢复失败不阻止关机，原备份仍保留
            logger.warning(f"关闭前恢复显示设置失败，保留原备份并继续关闭：{error}")

    async def close(self, device_uid: UUID, *, ticket: LockTicket) -> None:
        self.check_subscription(device_uid, ticket)
        async with self.operation_scope(self._operation):
            await self._restore_audio(device_uid)
            manager = self._launched.get(device_uid)
            if manager is not None and await manager.is_running():
                await self._restore_before_close(device_uid, ticket)
                await manager.kill()
            else:
                adb = self._adb(device_uid)
                if not await adb.can_close():
                    raise RuntimeError(
                        "未持有此实例的启动进程，设备也未提供模拟器关闭入口"
                    )
                await self._restore_before_close(device_uid, ticket)
                await adb.run("emu", "kill")
            self._launched.pop(device_uid, None)
            await self._refresh()

    async def _window(
        self,
        uid: UUID,
        ticket: LockTicket,
        action: Literal["show", "hide", "minimize", "maximize"],
    ) -> None:
        self.check_subscription(uid, ticket)
        manager = await self._host_process(self.config.devices[uid])
        if manager is None:
            raise RuntimeError("此设备未提供可控制的宿主窗口")
        match action:
            case "show":
                ok = await manager.show_window()
            case "hide":
                ok = await manager.hide_window()
            case "minimize":
                ok = await manager.minimize_window()
            case "maximize":
                ok = await asyncio.to_thread(maximize_window, manager)
        if not ok:
            raise RuntimeError("模拟器窗口操作失败")

    async def show(self, device_uid: UUID, *, ticket: LockTicket) -> None:
        await self._window(device_uid, ticket, "show")

    async def hide(self, device_uid: UUID, *, ticket: LockTicket) -> None:
        await self._window(device_uid, ticket, "hide")

    async def minimize(self, device_uid: UUID, *, ticket: LockTicket) -> None:
        await self._window(device_uid, ticket, "minimize")

    async def maximize(self, device_uid: UUID, *, ticket: LockTicket) -> None:
        await self._window(device_uid, ticket, "maximize")

    async def launch_app(
        self, device_uid: UUID, package: str, *, ticket: LockTicket
    ) -> None:
        self.check_subscription(device_uid, ticket)
        await self._adb(device_uid).launch_app(package)

    async def open_store(self, device_uid: UUID, *, ticket: LockTicket) -> None:
        self.check_subscription(device_uid, ticket)
        await self._adb(device_uid).open_store()

    async def install_app(
        self, device_uid: UUID, path: Path, *, ticket: LockTicket
    ) -> None:
        self.check_subscription(device_uid, ticket)
        await self._adb(device_uid).install(path, self.config.info.max_wait_time)

    async def create_instance(self, name: str | None = None) -> UUID:
        devices = self.config.devices
        # 已有连接的编号可能是任意字符串，新增时选择第一个未使用的数字。
        used = {device.info.index for device in devices.values()}
        index = next(str(i) for i in range(len(used) + 1) if str(i) not in used)
        uid = devices.add(
            GeneralDevice,
            payload={"info": {"name": name or "Android 连接", "index": index}},
        )
        await devices.commit()
        return uid

    async def delete_instance(self, device_uid: UUID, *, ticket: LockTicket) -> None:
        self.check_subscription(device_uid, ticket)
        self.config.devices.remove(device_uid)
        await self.config.devices.commit()

    async def device_info(self, uid: UUID) -> DeviceInfo:
        adb = self._adb(uid)
        return DeviceInfo(adb.device.info.name, await adb.status(), adb.address)

    def resolve_device(self, uid: UUID) -> DeviceRef:
        return DeviceRef(
            "general",
            str(self.config.info.path or ""),
            self.config.devices[uid].info.index,
        )

    def get_adb_path(self) -> Path | None:
        return self.config.info.adb_path

    async def _restore_audio(self, uid: UUID) -> None:
        record = self._audio.get(uid)
        if record is not None:
            await record.restore()
            del self._audio[uid]

    async def close_resources(self) -> None:
        for uid in list(self._audio):
            await self._restore_audio(uid)
        for manager in self._launched.values():
            await manager.clear()
        self._launched.clear()


async def search() -> list[GeneralGame]:
    return []
