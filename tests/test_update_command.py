# -*- coding: utf-8 -*-
"""「新しい版があります ▶ 入れ直す」: 共有の インストール.bat を黒い窓で動かす（押した直後から順番が見える）。無ければ exe を直接。"""
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from nd287_app import shared_sync as SS


class TestUpdateCommand(unittest.TestCase):
    def setUp(self):
        t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, t, True)
        self.root = t / "共有 サーバー"
        d = self.root / SS.DIST_DIR / SS.BUNDLE_NAME
        (d / "app_20261225-1135").mkdir(parents=True)
        (d / "app_20261225-1135" / "nd287_bunkatsu.exe").write_bytes(b"x")
        (d / "version.txt").write_text("20261225-1135\r\n")
        self.d = d
        self.st = {"shared_root": str(self.root), "shared_enabled": True}

    def test_windows_runs_the_bat_in_its_own_console_with_wait_pid_and_start(self):
        (self.d / "インストール.bat").write_bytes(b"@echo off\r\n")
        with mock.patch.object(SS.sys, "platform", "win32"), mock.patch.dict(SS.os.environ, {"TEMP": "C:\\Temp"}):
            cmd, cwd, flags = SS.update_command(self.st, 1234)
        self.assertEqual(flags, 0x10)                                          # CREATE_NEW_CONSOLE（窓が出る）
        self.assertTrue(cmd.startswith('cmd.exe /c ""'))
        self.assertIn(f'{self.d / "インストール.bat"}" --wait-pid 1234 --start"', cmd)   # 外側の引用符で囲む
        self.assertEqual(cwd, "C:\\Temp")                                      # 共有（UNC）を作業場所にしない

    def test_without_the_bat_it_runs_the_exe_directly_as_before(self):
        with mock.patch.object(SS.sys, "platform", "win32"):
            cmd, cwd, flags = SS.update_command(self.st, 7)
        self.assertEqual(cmd[1:], ["--install", "--wait-pid", "7", "--start"])
        self.assertEqual(flags, 0x00000008 | 0x00000200)
        self.assertTrue(cmd[0].endswith("nd287_bunkatsu.exe"))

    def test_no_exe_is_an_error(self):
        (self.d / "app_20261225-1135" / "nd287_bunkatsu.exe").unlink()
        with self.assertRaises(FileNotFoundError):
            SS.update_command(self.st, 1)


if __name__ == "__main__":
    unittest.main()
