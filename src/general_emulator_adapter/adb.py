"""单个 Android 连接的 ADB 命令、显示设置与独占锁。"""

import hashlib
import re
import tempfile
from pathlib import Path
from typing import BinaryIO

from auto_mas_core import (
    DeviceStatus,
    DeviceSubscribeError,
    EmulatorExpect,
    config_manager,
)
from auto_mas_core.utils import ProcessResult, ProcessRunner, file_lock

from .config import GeneralDevice

CLOSE_ADB_PREPARATION_TIMEOUT = 3


class Adb:
    def __init__(self, device: GeneralDevice, program: Path | None):
        self.device = device
        self.program = program or "adb"
        self.address = device.info.adb_address
        if not self.address:
            raise ValueError("尚未配置 ADB 地址")

    def acquire(self) -> BinaryIO:
        """不同托管甚至不同进程也不能同时改动同一个 Android 设备。"""
        directory = Path(tempfile.gettempdir()) / "AUTO-MAS" / "adb-locks"
        directory.mkdir(parents=True, exist_ok=True)
        key = hashlib.sha256(self.address.encode()).hexdigest()
        handle = (directory / key).open("a+b")
        try:
            file_lock.acquire(handle)
        except OSError as error:
            handle.close()
            raise DeviceSubscribeError(
                "ADB 设备已被其他任务占用", usage="其他 Android 任务"
            ) from error
        return handle

    async def restore_and_release(self, handle: BinaryIO) -> None:
        """恢复失败时保留备份，但始终释放对应地址的独占锁。"""
        with handle:
            try:
                await self.restore_display()
            finally:
                file_lock.release(handle)

    async def run(
        self, *args: str, timeout: float = 20, check: bool = True
    ) -> ProcessResult:
        if ":" in self.address:
            await ProcessRunner.run_process(
                self.program,
                "connect",
                self.address,
                timeout=timeout,
                if_merge_std=True,
            )
        result = await ProcessRunner.run_process(
            self.program, "-s", self.address, *args, timeout=timeout, if_merge_std=True
        )
        if check and result.returncode:
            raise RuntimeError(result.failure_detail())
        return result

    async def status(self) -> DeviceStatus:
        result = await self.run("get-state", check=False)
        if result.returncode == 0 and result.stdout.strip() == "device":
            return DeviceStatus.ONLINE
        return DeviceStatus.OFFLINE

    async def can_close(self) -> bool:
        """只探测 Android Emulator 控制台，普通 TCP 连接和真机不尝试关机。"""
        if not re.fullmatch(r"emulator-[0-9]+", self.address):
            return False
        try:
            result = await self.run(
                "emu", "help", timeout=CLOSE_ADB_PREPARATION_TIMEOUT, check=False
            )
        except TimeoutError:
            return False
        return result.returncode == 0 and bool(re.search(r"\bkill\b", result.stdout))

    async def launch_app(self, package: str) -> None:
        await self.run(
            "shell",
            "monkey",
            "-p",
            package,
            "-c",
            "android.intent.category.LAUNCHER",
            "1",
        )

    async def open_store(self) -> None:
        await self.run(
            "shell",
            "am",
            "start",
            "-a",
            "android.intent.action.VIEW",
            "-d",
            "market://search?q=game",
        )

    async def install(self, path: Path, timeout: float) -> None:
        result = await self.run("install", "-r", str(path), timeout=timeout)
        if "Success" not in result.stdout:
            raise RuntimeError(result.failure_detail())

    async def _save_backup(self, backup: dict[str, str]) -> None:
        self.device.session.backup = backup
        await self.device.commit()
        await config_manager.flush()

    async def apply_display(self, expect: EmulatorExpect) -> None:
        # 先持久化原值。再次打开或上次恢复失败时不得用临时设置覆盖原备份。
        if not self.device.session.backup:
            backup = {}
            for command in ("size", "density"):
                result = await self.run("shell", "wm", command)
                match = re.search(r"Override (?:size|density):\s*(\S+)", result.stdout)
                backup[command] = match.group(1) if match else ""
            await self._save_backup(backup)
        await self.run("shell", "wm", "size", f"{expect.width}x{expect.height}")
        if expect.dpi is not None:
            await self.run("shell", "wm", "density", str(expect.dpi))

    async def restore_display(self) -> None:
        backup = self.device.session.backup
        if not backup:
            return
        for command, value in backup.items():
            await self.run("shell", "wm", command, value or "reset")
        await self._save_backup({})
