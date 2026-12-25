# -*- coding: utf-8 -*-
"""波D: 「制御装置へ送る」を押したあと、LANが切れる・登録本数がいっぱい・同じ番号のプログラムがある、でも、
「送り終わりました」と言わず、理由が画面に出て、機械の中を壊さない（2026-12-25）。偽の機械。実機は未確認。"""
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_send_one_press_rth522_20261225 as S                       # noqa: E402


class States(S.OnePress):
    locals().update({k: None for k in dir(S.OnePress) if k.startswith("test_")})

    def setUp(self):
        super().setUp()
        from nd287_app import full_alert
        p = mock.patch.object(full_alert, "show", lambda *a, **k: None)      # 大きな知らせの窓は試験では出さない
        p.start()
        self.addCleanup(p.stop)

    def done_or_text(self, p, secs=40):
        t0 = time.monotonic()
        while time.monotonic() - t0 < secs and p._result is None and "送りませんでした" not in p.txt_result.toPlainText():
            self.app.processEvents()
            time.sleep(0.01)

    def test_lan_cut_in_the_middle_is_not_reported_as_done(self):
        for n in (30, 60, 90):
            with self.subTest(cut_after=n):
                d, p = self.panel({"lost_after": n})
                d.b_send.click()
                self.done_or_text(p, 25)
                shown = p.txt_result.toPlainText() + p.lbl_backup.text() + str(p.warnings)
                self.assertNotIn("送り終わりました", shown)
                if p._result is not None:
                    self.assertFalse(p._result.get("ok"), shown)

    def test_program_slots_full_is_reported(self):
        d, p = self.panel({"remaining": 0, "dwn_rc": 5})
        d.b_send.click()
        self.done_or_text(p, 30)
        shown = p.txt_result.toPlainText() + str(p.warnings)
        self.assertNotIn("送り終わりました", shown)
        self.assertTrue(p._result is None or not p._result.get("ok"), shown)

    def test_download_error_is_reported(self):
        d, p = self.panel({"download_rc": 7})
        d.b_send.click()
        self.done_or_text(p, 30)
        shown = p.txt_result.toPlainText() + str(p.warnings)
        self.assertNotIn("送り終わりました", shown)
        self.assertTrue(p._result is None or not p._result.get("ok"), shown)


if __name__ == "__main__":
    unittest.main()
