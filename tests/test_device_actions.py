import asyncio
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from auto_mas_core import TRIGGER_TICKET, Config, ConfigCollection, EmulatorExpect
from auto_mas_core.host.config_errors import ReportableError
from auto_mas_core.host.core import GameManager
from auto_mas_core.utils import ProcessResult

from general_emulator_adapter.adb import Adb
from general_emulator_adapter.config import GeneralDevice, GeneralGame
from general_emulator_adapter.control import Control


class DeviceActionsTest(unittest.IsolatedAsyncioTestCase):
    def emulator_path(self) -> Path:
        # 宿主在所有平台都按 Windows 可执行文件后缀校验启动路径。
        path = Path(self.enterContext(TemporaryDirectory())) / "emulator.exe"
        path.touch()
        return path

    async def make_device(self, *, path=None, address="127.0.0.1:16384"):
        self.games = ConfigCollection.build([GeneralGame])
        await self.games.activate()
        uid = self.games.add(GeneralGame, payload={"info": {"path": path}})
        await self.games.commit()
        self.game = self.games[uid]
        self.control = Control(config=self.game)
        self.game._game_control = self.control
        self.uid = self.game.devices.add(
            GeneralDevice, payload={"info": {"adb_address": address}}
        )
        await self.game.devices.commit()
        self.device = self.game.devices[self.uid]
        self.adb = AsyncMock(return_value=ProcessResult("device", "", 0))
        self.enterContext(
            patch("general_emulator_adapter.adb.ProcessRunner.run_process", self.adb)
        )

    def actions(self):
        data = self.device.model_dump(mode="json", context={"audience": "api"})
        return {
            item["field"]: item["editable"] for item in data["ui"]["hints"]["action"]
        }

    async def test_adb_only_device_keeps_app_actions(self):
        await self.make_device()
        await self.control.refresh()
        actions = self.actions()
        for action in ("close", "show", "hide", "minimize", "maximize"):
            self.assertFalse(actions[action])
        self.assertTrue(actions["install_app"])
        self.assertTrue(actions["open_store"])
        self.adb.return_value = ProcessResult("offline", "", 1)
        await self.control.refresh()
        self.assertFalse(self.actions()["open"])

    async def test_ensure_online_reports_adb_timeout(self):
        await self.make_device()
        self.adb.return_value = ProcessResult("offline", "", 1)
        adb = Adb(self.device, None)
        wait_time = self.game.info.max_wait_time
        for address, detail in (
            (adb.address, f"{wait_time} 秒，127.0.0.1:16384"),
            ("   ", f"{wait_time} 秒"),
        ):
            with self.subTest(address=address):
                adb.address = address
                with (
                    patch("asyncio.timeout", return_value=asyncio.timeout(0)),
                    self.assertRaises(ReportableError) as caught,
                ):
                    await self.control._ensure_online(adb)
                self.assertIsInstance(caught.exception.__cause__, TimeoutError)
                self.assertEqual(
                    str(caught.exception),
                    f"等待模拟器 ADB 在线超时（{detail}），请检查模拟器是否已启动以及 ADB 地址是否正确",
                )

        # 单次 ADB 命令内部超时（未达到整体 max_wait_time）不得被误报为整体等待超时。
        with (
            patch.object(
                adb, "status", side_effect=TimeoutError("adb get-state timeout")
            ),
            self.assertRaisesRegex(TimeoutError, "adb get-state timeout"),
        ):
            await self.control._ensure_online(adb)

    async def test_external_window_does_not_grant_process_ownership(self):
        path = self.emulator_path()
        await self.make_device(path=path)
        self.assertTrue(self.actions()["open"])
        process = Mock()
        process.pid = 123
        process.info = {"name": path.name}
        process.exe.return_value = str(path)
        module = "general_emulator_adapter.process"
        with (
            patch(f"{module}.IS_WINDOWS", True),
            patch(f"{module}.psutil.process_iter", return_value=[process]) as processes,
            patch(f"{module}.ProcessManager") as manager,
        ):
            external = manager.return_value
            external.launched_process = None
            external.search_process = AsyncMock()
            external.main_hwnd = 456
            external.show_window = AsyncMock(return_value=True)
            external.is_running = AsyncMock(return_value=True)
            external.kill = AsyncMock()
            await self.control.refresh()
            self.assertTrue(self.actions()["show"])
            await self.control.show(self.uid, ticket=TRIGGER_TICKET)
            self.assertFalse(self.actions()["close"])
            with self.assertRaises(RuntimeError):
                await self.control.close(self.uid, ticket=TRIGGER_TICKET)
            external.kill.assert_not_called()
            processes.return_value = []
            await self.control.refresh()
            self.assertFalse(self.actions()["show"])

    async def test_launched_child_can_close_without_window_until_it_exits(self):
        await self.make_device(path=self.emulator_path(), address="test-serial")
        offline = ProcessResult("offline", "", 1)
        online = ProcessResult("device", "", 0)
        self.adb.side_effect = [offline, online, online, online]
        module = "general_emulator_adapter.control"
        with (
            patch("general_emulator_adapter.process.IS_WINDOWS", False),
            patch(f"{module}.ProcessManager") as manager,
        ):
            child = manager.return_value
            child.open_process = AsyncMock()
            child.is_running = AsyncMock(return_value=True)
            child.main_hwnd = None
            child.kill = AsyncMock()
            await self.control.open(self.uid, ticket=TRIGGER_TICKET)
            self.assertTrue(self.actions()["close"])
            self.assertFalse(self.actions()["show"])
            await self.control.close(self.uid, ticket=TRIGGER_TICKET)
            child.kill.assert_awaited_once()
            self.assertFalse(self.actions()["close"])
            self.assertTrue(self.actions()["install_app"])

    async def test_console_shutdown_only_when_supported(self):
        await self.make_device(address="emulator-5554")
        online = ProcessResult("device", "", 0)
        self.adb.side_effect = [
            online,
            ProcessResult("kill  stop emulator", "", 0),
            online,
            TimeoutError(),
        ]
        await self.control.refresh()
        self.assertTrue(self.actions()["close"])
        await self.control.refresh()
        self.assertFalse(self.actions()["close"])
        self.assertTrue(self.actions()["install_app"])

    async def run_display_task(self, *, auto_adjust=None):
        self.adb.reset_mock()
        with patch.object(Config, "GameConfig", self.games):
            if auto_adjust is not None:
                await GameManager.update_device(
                    self.game.uid,
                    self.uid,
                    {"info": {"auto_adjust_display": auto_adjust}},
                )
            control, ticket = await GameManager.subscribe(
                self.game.uid, subscriber_id=uuid4()
            )
            try:
                await control.subscribe_device(
                    ticket, self.uid, "test", EmulatorExpect(1280, 720, dpi=240)
                )
                await control.open(self.uid, "com.example.game", ticket=ticket)
            finally:
                await GameManager.unsubscribe(ticket)
        commands = [
            call.args[4:]
            for call in self.adb.await_args_list
            if call.args[3] == "shell"
        ]
        self.assertIn("monkey", [args[0] for args in commands])
        return commands

    async def test_display_adjustment_requires_device_opt_in(self):
        await self.make_device(address="test-serial")
        commands = await self.run_display_task()
        self.assertNotIn("wm", [args[0] for args in commands])
        self.assertFalse(self.device.session.backup)

        commands = await self.run_display_task(auto_adjust=True)
        self.assertIn(("wm", "size", "1280x720"), commands)
        self.assertIn(("wm", "density", "240"), commands)
        self.assertIn(("wm", "size", "reset"), commands)
        self.assertIn(("wm", "density", "reset"), commands)
        self.assertFalse(self.device.session.backup)

        commands = await self.run_display_task(auto_adjust=False)
        self.assertNotIn("wm", [args[0] for args in commands])

    async def test_disabled_device_restores_pending_backup_before_launch(self):
        await self.make_device(address="test-serial")
        self.device.session.backup = {"size": "1920x1080", "density": "280"}
        await self.device.commit()

        async def offline_at_subscription(*args, **kwargs):
            self.adb.side_effect = None
            return ProcessResult("", "device offline", 1)

        self.adb.side_effect = offline_at_subscription
        commands = await self.run_display_task()
        self.assertEqual(
            commands[:-1],
            [
                ("wm", "size", "1920x1080"),
                ("wm", "size", "1920x1080"),
                ("wm", "density", "280"),
            ],
        )
        self.assertEqual(commands[-1][0], "monkey")
        self.assertFalse(self.device.session.backup)

    async def test_display_backup_survives_failed_restore_and_retry(self):
        await self.make_device(address="test-serial")
        display = {"size": "1600x900", "density": ""}
        writes = []

        async def run(_program, _target, _serial, _shell, _wm, key, value=None, **_):
            if value is None:
                override = display[key]
                output = f"Override {key}: {override}" if override else ""
                return ProcessResult(output, "", 0)
            writes.append((key, value))
            if value == "reset" and writes.count((key, value)) == 1:
                return ProcessResult("", "device offline", 1)
            display[key] = "" if value == "reset" else value
            return ProcessResult("", "", 0)

        self.adb.side_effect = run
        adb = Adb(self.device, None)
        await adb.apply_display(EmulatorExpect(1280, 720, dpi=240))
        await adb.apply_display(EmulatorExpect(1920, 1080))
        self.assertEqual(display, {"size": "1920x1080", "density": "240"})
        handle = adb.acquire()
        with self.assertRaisesRegex(RuntimeError, "device offline"):
            await adb.restore_and_release(handle)
        self.assertTrue(handle.closed)
        self.assertEqual(
            self.device.session.backup, {"size": "1600x900", "density": ""}
        )
        await self.control.restore_resources()
        self.assertEqual(display, {"size": "1600x900", "density": ""})
        self.assertFalse(self.device.session.backup)

    async def _prepare_display_close(self, *, fail_restore=False, restore_started=None):
        await self.make_device(address="emulator-49199")
        self.device.info.auto_adjust_display = True
        await self.device.commit()
        state = {"online": True, "size": "1600x900", "density": ""}
        calls = []

        async def run(_program, _target, _serial, *args, **_):
            calls.append(args)
            if args == ("get-state",):
                return ProcessResult(
                    "device" if state["online"] else "offline",
                    "",
                    0 if state["online"] else 1,
                )
            if not state["online"]:
                return ProcessResult("", "device offline", 1)
            if args == ("emu", "help"):
                return ProcessResult("kill  stop emulator", "", 0)
            if args == ("emu", "kill"):
                state["online"] = False
                return ProcessResult("", "", 0)
            self.assertEqual(args[:2], ("shell", "wm"))
            key = args[2]
            if len(args) == 3:
                value = state[key]
                return ProcessResult(f"Override {key}: {value}" if value else "", "", 0)
            value = args[3]
            if restore_started is not None and value == "1600x900":
                restore_started.set()
                await asyncio.Event().wait()
            if fail_restore and value == "1600x900":
                return ProcessResult("", "failed restoring display", 1)
            state[key] = "" if value == "reset" else value
            return ProcessResult("", "", 0)

        self.adb.side_effect = run
        ticket = await self.game.lock_s(cascade=False)
        self.addAsyncCleanup(self.game.unlock, ticket)
        expect = EmulatorExpect(1280, 720, dpi=240)
        # The public host exercises the real subscription; this unit isolates the
        # close ordering using the same ticket/expect and already-captured backup.
        self.control._subs[self.uid] = Mock(ticket=ticket, expect=expect)
        adb = Adb(self.device, None)
        self.control._resources[self.uid] = (adb, Mock())
        await adb.apply_display(expect)
        self.assertEqual(state["size"], "1280x720")
        return state, calls, ticket

    async def test_console_close_restores_display_before_shutdown(self):
        state, calls, ticket = await self._prepare_display_close()
        await self.control.close(self.uid, ticket=ticket)
        self.assertFalse(state["online"])
        self.assertEqual(state["size"], "1600x900")
        self.assertEqual(state["density"], "")
        self.assertFalse(self.device.session.backup)
        self.assertLess(
            calls.index(("shell", "wm", "density", "reset")),
            calls.index(("emu", "kill")),
        )
        # Reopening during the same lease re-applies the expectation and saves
        # the actual baseline again, not the temporary display setting.
        state["online"] = True
        await self.control.open(self.uid, ticket=ticket)
        self.assertEqual((state["size"], state["density"]), ("1280x720", "240"))
        self.assertEqual(
            self.device.session.backup, {"size": "1600x900", "density": ""}
        )
        await self.control.close(self.uid, ticket=ticket)
        self.assertEqual((state["size"], state["density"]), ("1600x900", ""))

    async def test_owned_process_close_restores_before_kill(self):
        state, calls, ticket = await self._prepare_display_close()
        manager = Mock(is_running=AsyncMock(return_value=True))

        async def kill():
            self.assertEqual((state["size"], state["density"]), ("1600x900", ""))
            self.assertFalse(self.device.session.backup)
            state["online"] = False

        manager.kill = AsyncMock(side_effect=kill)
        self.control._launched[self.uid] = manager
        await self.control.close(self.uid, ticket=ticket)
        manager.kill.assert_awaited_once()
        self.assertNotIn(("emu", "kill"), calls)

    async def test_failed_restore_preserves_backup_and_still_closes(self):
        state, calls, ticket = await self._prepare_display_close(fail_restore=True)
        await self.control.close(self.uid, ticket=ticket)
        self.assertFalse(state["online"])
        self.assertEqual(
            self.device.session.backup, {"size": "1600x900", "density": ""}
        )
        self.assertLess(
            calls.index(("shell", "wm", "size", "1600x900")),
            calls.index(("emu", "kill")),
        )

    async def test_trigger_close_does_not_restore_another_lease(self):
        state, calls, _ticket = await self._prepare_display_close()
        await self.control.close(self.uid, ticket=TRIGGER_TICKET)
        self.assertFalse(state["online"])
        self.assertEqual(state["size"], "1280x720")
        self.assertEqual(
            self.device.session.backup, {"size": "1600x900", "density": ""}
        )
        self.assertNotIn(("shell", "wm", "size", "1600x900"), calls)

    async def test_slow_restore_cannot_consume_close_budget(self):
        observed = asyncio.Event()
        state, calls, ticket = await self._prepare_display_close(
            restore_started=observed
        )
        await self.control.close(self.uid, ticket=ticket)
        self.assertTrue(observed.is_set())
        self.assertFalse(state["online"])
        self.assertEqual(
            self.device.session.backup, {"size": "1600x900", "density": ""}
        )
        self.assertIn(("emu", "kill"), calls)

    async def test_cancelled_close_does_not_continue_to_kill(self):
        observed = asyncio.Event()
        state, calls, ticket = await self._prepare_display_close(
            restore_started=observed
        )
        task = asyncio.create_task(self.control.close(self.uid, ticket=ticket))
        await asyncio.wait_for(observed.wait(), timeout=1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(state["online"])
        self.assertEqual(
            self.device.session.backup, {"size": "1600x900", "density": ""}
        )
        self.assertNotIn(("emu", "kill"), calls)
