# -*- coding: utf-8 -*-
"""最近の作業（案10）。"""
import datetime
import os
import tempfile
import unittest

from nd287_app import recent_work as R


class TestStore(unittest.TestCase):
    def test_add_orders_dedups_and_limits(self):
        d = tempfile.mkdtemp()
        t = datetime.datetime(2026, 12, 12, 10, 0)
        for i in range(7):
            R.add({"model": f"M-{i}", "mode": "回転分割", "kind": "セミ・モーター", "unit": "23"}, base=d, now=t)
        rows = R.load(d)
        self.assertEqual(len(rows), R.KEEP)
        self.assertEqual(rows[0]["model"], "M-6")
        R.add({"model": "M-3", "mode": "回転分割", "kind": "セミ・モーター", "unit": "23"}, base=d, now=t + datetime.timedelta(hours=1))
        rows = R.load(d)
        self.assertEqual(rows[0]["model"], "M-3")
        self.assertEqual([r["model"] for r in rows].count("M-3"), 1)

    def test_blank_model_and_unwritable(self):
        self.assertIsNone(R.add({"model": " "}, base=tempfile.mkdtemp()))
        with tempfile.NamedTemporaryFile(delete=False) as f:       # ファイルの下には書けない（Windows でも Linux でも）
            pass
        self.addCleanup(os.unlink, f.name)
        self.assertIsNone(R.add({"model": "A"}, base=os.path.join(f.name, "nope")))
        self.assertEqual(R.load(os.path.join(f.name, "nope")), [])

    def test_label(self):
        self.assertEqual(R.label({"model": "TWA-200", "mode": "傾斜分割", "kind": "セミ・駆動装置", "unit": ""}), "TWA-200　傾斜分割　駆動装置")
        self.assertIn("23号機", R.label({"model": "A", "unit": "23"}))


class TestDialog(unittest.TestCase):
    def test_home_shows_recent_buttons_and_start_applies(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        from tests.test_easy_mode import FakeHost, FakePoller, S
        from nd287_app import easy_mode
        applied = []

        class H(FakeHost):
            def easy_apply_recent(self, rec):
                applied.append(rec)
        rows = [{"model": "TWA-200", "mode": "傾斜分割", "kind": "セミ・モーター", "unit": "29", "date": "2026-12-12 10:00"}]
        orig_load, orig_box = R.load, QtWidgets.QMessageBox.exec
        R.load = lambda base=None: rows
        d = easy_mode.EasyModeDialog(H(), FakePoller(S()))
        try:
            d.show()
            app.processEvents()
            d._refresh()
            btns = [b for b in d.home.findChildren(QtWidgets.QPushButton) if "TWA-200" in b.text()]
            self.assertEqual(len(btns), 1)
            QtWidgets.QMessageBox.exec = lambda self_: 0          # 「入れ直す」のまま（飛ばさない）
            btns[0].click()
            self.assertEqual(applied[0]["model"], "TWA-200")
            self.assertEqual(d.ctx.get("unit"), "29")
            self.assertFalse(d.ctx.get("skip_machine"))
        finally:
            R.load, QtWidgets.QMessageBox.exec = orig_load, orig_box
            d.host.capturing, d.host.saved = False, True
            d.done(0)


if __name__ == "__main__":
    unittest.main()


class TestPlanTable(unittest.TestCase):
    def test_finish_shows_done_and_next_rows(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        from tests.test_easy_mode import FakeHost, FakePoller, S
        from nd287_app import easy_mode, easy_flow as F

        class H(FakeHost):
            def easy_repeat_mode(self):
                return "回転再現性"
        h = H()
        d = easy_mode.EasyModeDialog(h, FakePoller(S()))
        d.show()
        app.processEvents()
        d._start_flow("measure")
        try:
            h.saved = True
            h.finished = True
            h.easy_ctx = lambda orig=h.easy_ctx: dict(orig(), saved_path=r"C:\x\50014861C.BS", mode="回転分割")
            d._plan_done_add()
            d._plan_done_add()                 # 同じ保存名は1回だけ
            self.assertEqual(len(d.ctx["plan_done"]), 1)
            d.ctx["saved"] = True
            d._enter(F.INDEX["finish"])
            from PySide6 import QtTest
            QtTest.QTest.qWait(150)
            box = d._extra_widgets.get("plan_table")
            self.assertIsNotNone(box)
            texts = [(w.full() if hasattr(w, "full") else w.text()) for w in box.findChildren(QtWidgets.QLabel)] + [b.text() for b in box.findChildren(QtWidgets.QPushButton)]   # 長い保存名は縮めて出すので、全文は full() で読む
            self.assertIn("✓ 済み", texts)
            self.assertIn("50014861C.BS", texts)
            self.assertTrue(any("次はこれ" in t for t in texts))
            self.assertIn("回転再現性", texts)
        finally:
            d.host.capturing, d.host.saved = False, True
            d.done(0)
