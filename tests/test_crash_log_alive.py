# -*- coding: utf-8 -*-
"""落ちた記録に「いつ落ちたか」を残す印（2026-12-24 会社PC 18:14 の落ちは時刻が分からなかった）。"""
import tempfile
import time
import unittest
from pathlib import Path

from nd287_app import crash_log as C


class TestAlive(unittest.TestCase):
    def test_previous_run_not_closed_is_reported_with_last_time(self):
        d = Path(tempfile.mkdtemp())
        p = C._alive_path(d)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("動いています 2026-12-24 17:58:03\n", encoding="utf-8")
        self.assertIn("2026-12-24 17:58:03 まで動いていて、正常に閉じていません", C._previous_run(p))

    def test_clean_exit_is_not_reported(self):
        d = Path(tempfile.mkdtemp())
        p = C._alive_path(d)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("終了しました 2026-12-24 17:58:03\n", encoding="utf-8")
        self.assertEqual(C._previous_run(p), "")
        self.assertEqual(C._previous_run(d / "無い.txt"), "")

    def test_mark_is_rewritten_every_interval(self):
        d = Path(tempfile.mkdtemp())
        p = C._alive_path(d)
        p.parent.mkdir(parents=True, exist_ok=True)
        C._start_alive(p, 0.05)
        first = p.read_text(encoding="utf-8")
        self.assertTrue(first.startswith("動いています"))
        time.sleep(1.3)                                  # 時刻は秒まで。上書きされて変わる
        self.assertNotEqual(p.read_text(encoding="utf-8"), first)


if __name__ == "__main__":
    unittest.main()
