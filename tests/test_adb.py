"""只使用临时目录和进程替身，不连接或操作真实设备。"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import mumu


class DiscoveryTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "模拟器" / "MuMu Player 12"
        self.enterContext(patch.dict(os.environ, {"MUMU_ADB": ""}))
        self.enterContext(patch.object(mumu, "_ADB_CANDIDATES", []))
        self.processes = self.enterContext(patch.object(mumu.psutil, "process_iter", return_value=[]))

    def file(self, relative_path):
        path = self.root / relative_path
        path.parent.mkdir(exist_ok=True, parents=True)
        path.touch()
        return str(path)

    def process(self, relative_path):
        path = self.root / relative_path
        return SimpleNamespace(info={"name": path.name}, exe=Mock(return_value=str(path)))

    def test_explicit_path_then_cache_without_scanning(self):
        custom = self.file("custom/adb.exe")
        cached = self.file("nx_main/adb.exe")
        os.environ["MUMU_ADB"] = f'"{custom}"'
        self.assertEqual(mumu.find_adb(cached), custom)
        Path(custom).unlink()
        self.assertEqual(mumu.find_adb(cached), cached)
        self.processes.assert_not_called()

    def test_moved_installation_and_multiple_processes(self):
        self.file("nx_device/12.0/shell/adb.exe")
        main = self.file("nx_main/adb.exe")
        self.processes.return_value = [
            self.process("nx_device/12.0/shell/MuMuNxDevice.exe"),
            self.process("nx_main/MuMuNxMain.EXE"),
        ]
        os.environ["MUMU_ADB"] = str(self.root / "missing/adb.exe")
        self.assertEqual(mumu.find_adb(str(self.root / "old/adb.exe")), main)

    def test_device_only_can_use_root_shell(self):
        self.processes.return_value = [self.process("nx_device/15.0/shell/MuMuNxDevice.exe")]
        adb = self.file("shell/adb.exe")
        self.assertEqual(mumu.find_adb(), adb)

    def test_versioned_shell_and_inaccessible_process(self):
        inaccessible = self.process("nx_main/MuMuNxMain.exe")
        inaccessible.exe.side_effect = mumu.psutil.AccessDenied(123)
        unrelated = self.process("other/adb.exe")
        self.processes.return_value = [unrelated, inaccessible, self.process("nx_main/MuMuNxService.exe")]
        adb = self.file("nx_device/16.0/shell/adb.exe")
        self.assertEqual(mumu.find_adb(), adb)
        unrelated.exe.assert_not_called()

    def test_no_process_can_use_standard_location(self):
        fallback = self.file("shell/adb.exe")
        with patch.object(mumu, "_ADB_CANDIDATES", [fallback]):
            self.assertEqual(mumu.find_adb(), fallback)

    def test_no_emulator_or_unrelated_adb(self):
        self.file("adb.exe")
        self.processes.return_value = [self.process("OtherProgram.exe")]
        with self.assertRaisesRegex(mumu.AdbError, "启动 MuMu"):
            mumu.find_adb(self.file("other.exe"))
