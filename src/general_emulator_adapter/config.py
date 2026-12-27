"""通用模拟器与原生 Android 连接配置。"""

from typing import Annotated

from auto_mas_core import (
    ConfigGroup,
    DeviceStatus,
    DualKeyCollection,
    EmulatorDeviceEntry,
    EmulatorEntry,
    ExecutablePath,
    UiVisibility,
    collection,
    config_manager,
    ui,
    ui_visibility,
    virtual_field,
)
from pydantic import Field, PrivateAttr


class GeneralDevice(EmulatorDeviceEntry):
    class Info(EmulatorDeviceEntry.Info):
        slot: Annotated[int, ui(visibility=UiVisibility.DISABLE)] = Field(
            default=0, ge=0, description="历史设备槽位，不再参与设备身份分配"
        )
        adb_address: Annotated[str, ui(visibility=UiVisibility.SHOW, span=24)] = Field(
            default="", description="ADB 地址或设备序列号"
        )
        arguments: Annotated[list[str], ui(span=24)] = Field(
            default_factory=list, description="启动参数"
        )
        auto_adjust_display: Annotated[bool, ui(span=24)] = Field(
            default=False, description="自动调整分辨率和 DPI"
        )

    class Session(ConfigGroup):
        backup: dict = Field(default_factory=dict, description="任务临时调整前的原值")

    info: Info = Field(default_factory=Info)  # pyright: ignore[reportIncompatibleVariableOverride]
    session: Annotated[Session, ui(visibility=UiVisibility.HIDE)] = Field(
        default_factory=Session
    )
    _can_close: bool = PrivateAttr(default=False)
    _has_window: bool = PrivateAttr(default=False)

    async def update_status(
        self, status: DeviceStatus, *, can_close: bool = False, has_window: bool = False
    ) -> None:
        """仅提交有变化的连接状态，窗口及进程权限只在本次运行有效。"""
        if self.info.status != status:
            self.info.status = status
            await self.commit()
        if (self._can_close, self._has_window) != (can_close, has_window):
            with config_manager.runtime_transaction(self):
                self._can_close = can_close
                self._has_window = has_window

    @ui_visibility("action.open")
    def _vis_open(self) -> UiVisibility:
        visibility = super()._vis_open()
        if visibility != UiVisibility.SHOW:
            return visibility
        game = self._game
        if (
            not isinstance(game, GeneralGame)
            or not game.info.path
            or not self.info.adb_address
        ):
            return UiVisibility.DISABLE
        return UiVisibility.SHOW

    @ui_visibility("action.close")
    def _vis_close(self) -> UiVisibility:
        visibility = super()._vis_close()
        if visibility == UiVisibility.SHOW and not self._can_close:
            return UiVisibility.DISABLE
        return visibility

    @ui_visibility("action.show")
    def _vis_show(self) -> UiVisibility:
        # 隐藏、最小化、最大化沿用基类对 _vis_show 的调用。
        visibility = super()._vis_show()
        if visibility == UiVisibility.SHOW and not self._has_window:
            return UiVisibility.DISABLE
        return visibility

    @virtual_field("ui.recovery_pending")
    def _get_recovery_pending(self) -> bool:
        return not self.info.tombstone and bool(self.session.backup)


class GeneralGame(EmulatorEntry):
    class Info(EmulatorEntry.Info):
        path: Annotated[ExecutablePath, ui(span=24, format="optional")] = Field(
            default=None, description="可留空，仅连接现有设备"
        )
        adb_path: Annotated[ExecutablePath, ui(span=16)] = Field(
            default=None, description="ADB 程序，留空使用系统 adb"
        )

    info: Info = Field(default_factory=Info)  # pyright: ignore[reportIncompatibleVariableOverride]
    devices: DualKeyCollection[GeneralDevice] = collection(  # type: ignore[assignment]  # pyright: ignore[reportIncompatibleVariableOverride]
        GeneralDevice, collection_type=DualKeyCollection
    )


@GeneralGame.connect(phase="runtime", group="info")
async def rebuild_on_configuration_change(sender, event):
    """驱动捕获的配置改变时重建，名称与设置策略变化沿用当前控制器。"""
    if event.field in {"adb_path", "path"} and event.value != event.old_value:
        from auto_mas_core.host.core import GameManager

        await GameManager.rebuild_control(sender)


GAME_TYPE_KEY = "general_emulator"
