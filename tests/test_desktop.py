"""隔离桌面配置和模拟器，验证与页面交互的 Python 接口。"""
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import app
import bot
import qte


class VirtualBot:
    def __init__(self, logger, config):
        self.cycles = self.actions = 0
        self.log = logger
        self.config = config
        self.stopped = threading.Event()
        self.m = SimpleNamespace(serial="test", shot=lambda: SimpleNamespace(shape=(900, 1600, 3)))

    def run(self, max_cycles):
        self.actions = 3
        self.log("测试设备就绪")
        if max_cycles == 1:
            self.cycles = 1
        else:
            self.stopped.wait(10)

    def stop(self):
        self.stopped.set()


class DesktopTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "config.json"
        self.enterContext(patch.object(app, "config_path", return_value=str(self.path)))
        self.adb = str(self.path.parent / "MuMu Player 12" / "nx_main" / "adb.exe")
        self.detect = self.enterContext(patch.object(app, "find_adb", return_value=self.adb))
        self.factory = self.enterContext(patch.object(app, "FishingBot", side_effect=VirtualBot))
        self.api = app.DesktopApi()
        self.initial = self.api.initialize()
        self.config = self.initial["config"]

    def wait_for(self, phase):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            status = self.api.poll()
            if status["phase"] == phase:
                return status
            time.sleep(0.01)
        self.fail(f"未进入 {phase}，当前状态 {status}")

    def test_first_run_and_schema(self):
        keys = {group: {key for key, _, _ in fields} for group, _, fields in self.initial["groups"]}
        self.assertEqual(keys, {k: set(v) for k, v in bot.default_config().items()})
        self.assertEqual(json.loads(self.path.read_text()), {**bot.default_config(), "adb_path": self.adb})
        self.assertEqual(
            set(self.initial["status"]),
            {"phase", "adbPath", "target", "cycles", "actions", "seconds", "messages"},
        )
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.assertEqual(self.api.poll()["messages"], [])

    def test_save_and_restore(self):
        self.config["timing"]["settle_timeout_s"] = "12.5"
        self.config["comp"]["enabled"] = False
        self.config["swipes"]["cast"] = ["1599", "899", "0", "0", "300"]
        saved = self.api.save(self.config)["config"]
        self.assertEqual(saved["timing"]["settle_timeout_s"], 12.5)
        self.assertFalse(saved["comp"]["enabled"])
        self.assertEqual(saved["swipes"]["cast"], [1599, 899, 0, 0, 300])
        self.assertEqual(app.DesktopApi().initialize()["config"], saved)
        self.api.save(self.initial["defaults"])
        self.assertEqual(json.loads(self.path.read_text()), {**bot.default_config(), "adb_path": self.adb})

    def test_start_after_opening_emulator_later(self):
        self.detect.side_effect = app.AdbError("请先启动 MuMu")
        self.path.unlink()
        state = self.api.initialize()
        self.assertNotIn("adb_path", json.loads(self.path.read_text()))
        self.assertIn("请先启动", self.api.start(1, state["config"])["error"])
        self.factory.assert_not_called()
        self.detect.side_effect = None
        self.assertIn("config", self.api.start(1, state["config"]))
        self.wait_for("completed")
        self.assertEqual(self.factory.call_args.kwargs["config"]["adb_path"], self.adb)
        self.assertEqual(json.loads(self.path.read_text())["adb_path"], self.adb)

    def test_adb_path_repair_preserves_other_fields(self):
        before = {"timing": {"hold_ms": 2678}, "extra": "keep", "adb_path": "missing"}
        self.path.write_text(json.dumps(before))
        state = self.api.initialize()
        self.detect.assert_called_with("missing")
        self.assertEqual(json.loads(self.path.read_text()), {**before, "adb_path": self.adb})
        self.assertNotIn("adb_path", state["config"])
        with patch.object(app, "remember_adb") as save:
            app.DesktopApi().initialize()
            self.detect.assert_called_with(self.adb)
            save.assert_not_called()

    def test_adb_path_rechecked_before_each_task(self):
        moved = str(self.path.parent / "new" / "adb.exe")
        self.detect.return_value = moved
        self.api.start(1, self.config)
        self.wait_for("completed")
        self.detect.assert_called_with(self.adb)
        self.assertEqual(self.factory.call_args.kwargs["config"]["adb_path"], moved)
        self.assertEqual(json.loads(self.path.read_text())["adb_path"], moved)

    def test_bad_config_never_overwrites_disk_or_starts(self):
        original = self.path.read_bytes()
        for section, key, bad in [
            ("timing", "hold_ms", "3.2"), ("timing", "cast_to_lift_ms", ""),
            ("freq", "click_per_sec", "nan"), ("freq", "click_per_sec", 0),
            ("taps", "reel", [1600, 1]), ("swipes", "cast", [1, 2, 3]),
            ("comp", "enabled", "false"), ("thr", "tpl", 1.1),
        ]:
            with self.subTest(key=key, value=bad):
                config = bot.default_config()
                config[section][key] = bad
                result = self.api.start(2, config)
                self.assertEqual(result["field"], section + "." + key)
                self.assertEqual(self.path.read_bytes(), original)
        self.factory.assert_not_called()

    def test_invalid_existing_json_is_reported_and_preserved(self):
        self.path.write_text("{bad", encoding="utf-8")
        state = self.api.initialize()
        self.assertTrue(any(line.startswith("!") for _, line in state["status"]["messages"]))
        self.assertIn("error", self.api.start(1, state["config"]))
        self.factory.assert_not_called()
        self.assertEqual(self.path.read_text(), "{bad")
        self.assertIn("config", self.api.save(state["config"]))
        self.assertIsNone(self.api.initialize()["warning"])

    def test_invalid_fields_leave_other_settings_intact(self):
        self.config["timing"]["hold_ms"] = 2789
        self.config["taps"]["lift"] = [10]
        self.config["comp"] = []
        self.path.write_text(json.dumps(self.config))
        state = self.api.initialize()
        self.assertIn("提竿按钮", state["warning"])
        self.assertEqual(state["config"]["timing"]["hold_ms"], 2789)
        self.assertEqual(state["config"]["taps"], bot.default_config()["taps"])
        self.assertEqual(state["config"]["comp"], bot.default_config()["comp"])

    def test_invalid_target(self):
        for count in (0, -1, 1000, 2.5, True):
            self.assertIn("error", self.api.start(count, self.config))
        self.factory.assert_not_called()

    def test_full_target_completes_and_only_saves_config(self):
        with patch.object(bot, "MuMu"):
            worker = bot.FishingBot(logger=self.api._log, config=self.config)
        worker.m.foreground.return_value = "com.bf.sgs.hdexp"
        worker.m.shot.return_value = SimpleNamespace(shape=(900, 1600, 3))
        worker._battle_t0 = time.perf_counter() - 15
        worker._last_fill = 990
        self.factory.side_effect = None
        self.factory.return_value = worker
        with (
            patch.object(worker, "is_settle", return_value=False),
            patch.object(worker, "is_idle", return_value=True),
            patch.object(worker, "one_cycle", return_value=True) as cycle,
        ):
            self.assertIn("config", self.api.start(999, self.config))
            done = self.wait_for("completed")
        self.assertEqual((done["cycles"], done["target"], cycle.call_count), (999, 999, 999))
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_complete_and_restart(self):
        self.api.start(1, self.config)
        done = self.wait_for("completed")
        self.assertEqual((done["cycles"], done["actions"]), (1, 3))
        self.assertIn("config", self.api.start(1, self.config))
        self.wait_for("completed")

    def test_stop_and_reject_concurrent_start(self):
        self.api.start(2, self.config)
        self.wait_for("running")
        self.assertIn("error", self.api.start(2, self.config))
        self.factory.assert_called_once()
        self.api.stop()
        self.wait_for("stopped")

    def test_stop_while_connecting(self):
        entered, release = threading.Event(), threading.Event()

        def connect(**kwargs):
            entered.set()
            release.wait(3)
            return VirtualBot(**kwargs)

        self.factory.side_effect = connect
        self.api.start(1, self.config)
        self.assertTrue(entered.wait(2))
        self.api.stop()
        release.set()
        self.assertEqual(self.wait_for("stopped")["actions"], 0)

    def test_resolution_mismatch_stops_before_actions(self):
        fake = VirtualBot(self.api._log, self.config)
        fake.m.shot = lambda: SimpleNamespace(shape=(720, 1280, 3))
        self.factory.side_effect = lambda **kwargs: fake
        self.api.start(1, self.config)
        self.assertEqual(self.wait_for("error")["actions"], 0)

    def test_config_open_uses_local_file(self):
        with patch.object(app.subprocess, "Popen") as spawn:
            self.assertEqual(self.api.open_config(), {})
            spawn.assert_called_once_with(["notepad.exe", str(self.path)])

    def test_image_resources_load_without_device(self):
        with patch.object(bot, "MuMu"):
            worker = bot.FishingBot(config=self.config)
        self.assertEqual(len(worker.tpl), 5)
        self.assertEqual(len(qte._templates()), 8)
