# -*- coding: utf-8 -*-
"""落ちたときの記録が「記録\\落ちた記録.txt」に残る（2026-12-05 機番入力中に落ちて、場所が分からなかった）。"""
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from nd287_app import crash_log


class TestCrashLog(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.saved = (sys.excepthook, threading.excepthook)

    def tearDown(self):
        import faulthandler
        faulthandler.disable()
        sys.excepthook, threading.excepthook = self.saved
        if crash_log._file:
            crash_log._file.close()
            crash_log._file = None
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_errors_are_written(self):
        p = crash_log.install(self.tmp)
        self.assertEqual(p, self.tmp / "記録" / "落ちた記録.txt")
        t = threading.Thread(target=lambda: 1 / 0, name="読み取り")
        t.start(); t.join()
        try:
            raise ValueError("画面のエラー")
        except ValueError:
            sys.excepthook(*sys.exc_info())
        text = p.read_text(encoding="utf-8")
        self.assertIn("起動", text)
        self.assertIn("ZeroDivisionError", text)
        self.assertIn("画面のエラー", text)


if __name__ == "__main__":
    unittest.main()
