# -*- coding: utf-8 -*-
"""操作の記録（案3）。"""
import os
import tempfile
import unittest
from pathlib import Path

from nd287_app import op_log


class TestOpLog(unittest.TestCase):
    def test_log_writes_daily_file_and_tail(self):
        d = tempfile.mkdtemp()
        op_log.log("頁", "intro", base=d)
        op_log.log("押した", "次へ ▶", base=d)
        fs = list((Path(d) / "操作の記録").glob("*.log"))
        self.assertEqual(len(fs), 1)
        txt = fs[0].read_text(encoding="utf-8")
        self.assertIn("[頁] intro", txt)
        self.assertIn("[押した] 次へ ▶", txt)
        self.assertTrue(any("次へ" in x for x in op_log.tail(5)))

    def test_bundle_has_text_and_shot(self):
        d = tempfile.mkdtemp()
        op_log.log("赤", "取込が始まりません", base=d)
        out = op_log.bundle("取込が始まらない", {"online": True, "aut": 0, "emergency": 1}, save_shot=lambda p: Path(p).write_bytes(b"x"), base=d)
        self.assertTrue((out / "画面.png").exists())
        t = (out / "記録.txt").read_text(encoding="utf-8")
        self.assertIn("取込が始まらない", t)
        self.assertIn("非常停止=1", t)
        self.assertIn("取込が始まりません", t)

    def test_bundle_survives_shot_failure_and_prunes(self):
        d = tempfile.mkdtemp()

        def boom(p):
            raise RuntimeError("だめ")
        out = op_log.bundle("x", None, save_shot=boom, base=d)
        self.assertIn("保存できませんでした", (out / "記録.txt").read_text(encoding="utf-8"))
        import datetime
        for i in range(op_log.KEEP_BUNDLES + 5):
            op_log.bundle("y", None, base=d, now=datetime.datetime(2026, 1, 1, 0, 0, 0) + datetime.timedelta(seconds=i))
        n = len(list((Path(d) / "画面の記録").iterdir()))
        self.assertEqual(n, op_log.KEEP_BUNDLES)

    def test_never_raises_when_unwritable(self):
        with tempfile.NamedTemporaryFile(delete=False) as f:       # ファイルの下には書けない（Windows でも Linux でも）
            pass
        self.addCleanup(os.unlink, f.name)
        self.assertIsNone(op_log.log("頁", "x", base=os.path.join(f.name, "zzz")))

    def test_no_write_into_app_dir_under_unittest(self):
        self.assertIsNone(op_log.log("頁", "x"))


if __name__ == "__main__":
    unittest.main()


class TestDialogButton(unittest.TestCase):
    def test_record_button_exists_and_does_not_crash(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        from tests.test_easy_mode import FakeHost, FakePoller, S
        from nd287_app import easy_mode
        d = easy_mode.EasyModeDialog(FakeHost(), FakePoller(S()))
        d.show()
        app.processEvents()
        d._start_flow("measure")
        self.assertTrue(d.b_rec.isVisible())
        saved = []
        orig = op_log.bundle
        op_log.bundle = lambda reason, st=None, save_shot=None, extra="", base=None, now=None: saved.append((reason, extra)) or Path("x/記録")
        try:
            d.b_rec.click()
        finally:
            op_log.bundle = orig
        self.assertEqual(saved[0][0], "手で記録")
        self.assertIn("頁:", saved[0][1])
        d.done(0)
