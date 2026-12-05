# -*- coding: utf-8 -*-
"""［詳細表示］いまの位置の読み・再現・ロストモーションが、測っている途中でも出る（2026-12-05 利用者）。"""
import copy
import os
import shutil
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

from nd287_app import detail_view as D  # noqa: E402
from nd287_app import gui  # noqa: E402
from nd287_app.rs_format import data_to_rs_doc, format_rs  # noqa: E402
from nd287_app.sequence import CombinedSequence, IndexingSequence, RepeatabilitySequence  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class TestNumbers(unittest.TestCase):
    def test_rep_block_matches_rs_file(self):
        """再現の範囲・ロストモーションは .RS のブロック行と同じ数字。"""
        pts = [0.0, 90.0]
        data = {("cw", 0): [0.0, 1 / 3600, 3 / 3600], ("ccw", 0): [5 / 3600, 6 / 3600, 4 / 3600],
                ("cw", 1): [90.0, 90 + 2 / 3600], ("ccw", 1): [90 - 1 / 3600]}
        b = D.rep_block(pts, data, 0)
        self.assertAlmostEqual(b["cw_range"], 3.0, places=6)
        self.assertAlmostEqual(b["ccw_range"], 2.0, places=6)
        self.assertAlmostEqual(b["lost"], 5.0 - 4 / 3, places=6)      # mean(CCW) − mean(CW)
        line = format_rs(data_to_rs_doc(pts, data, model="X")).splitlines()[4]
        self.assertEqual(line, "1,3.0,2.0,3.7")
        b1 = D.rep_block(pts, data, 1)
        self.assertIsNone(b1["ccw_range"])                               # 1回だけでは範囲は出さない
        self.assertAlmostEqual(b1["lost"], -1.0 - 1.0, places=6)

    def test_rep_block_wraps_zero(self):
        """0° の読みが 359.99… でも折り返して偏差にする。"""
        b = D.rep_block([0.0], {("cw", 0): [359.9997222222, 0.0003]}, 0)
        self.assertAlmostEqual(b["cw"][0], -1.0, places=3)
        self.assertAlmostEqual(b["cw_range"], 2.08, places=2)

    def test_div_rows_lost_motion(self):
        data = {"wheel_cw": ([0.0, 10.0], [0.0, 10 + 2 / 3600]), "wheel_ccw": ([10.0], [10 + 5 / 3600])}
        rows = D.div_rows(data, "wheel")
        self.assertEqual(rows[0][3], None)
        self.assertAlmostEqual(rows[1][3], 3.0, places=6)                # CCW偏差 − CW偏差

    def test_last_step(self):
        div = IndexingSequence(90, 1, 2)
        rep = RepeatabilitySequence([0, 90], 2, interleave=True)
        seq = CombinedSequence(div, rep)
        self.assertIsNone(D.last_step(seq))
        seq.record(0.0)
        s = D.last_step(seq)
        self.assertEqual((s["kind"], s["key"], s["target"]), ("div", "wheel_cw", 0.0))
        while not div.done():
            seq.record(0.0)
        seq.record(0.0)
        seq.record(0.0)
        s = D.last_step(seq)
        self.assertEqual((s["kind"], s["dirn"], s["block"], s["rep"]), ("rep", "ccw", 0, 0))


class TestDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from nd287_app import settings as S
        cls._tmp = tempfile.mkdtemp()
        cls._orig_path = S.settings_path
        S.settings_path = lambda: Path(cls._tmp) / "settings.json"

    @classmethod
    def tearDownClass(cls):
        from nd287_app import settings as S
        S.settings_path = cls._orig_path
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def setUp(self):
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        st = copy.deepcopy(DEFAULTS)
        t = Path(self._tmp)
        st.update(focas_auto_find=False, save_root=str(t / "save"), bs_save_root="", webapp_sync_enabled=False,
                  user_rotary_csv=str(t / "r.csv"), user_tilt_csv=str(t / "t.csv"),
                  user_rotary_repeat_csv=str(t / "rr.csv"), user_tilt_repeat_csv=str(t / "tr.csv"))
        self.w = gui.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        self.w.flow_timer.stop()
        self.w.blink_timer.stop()

    def tearDown(self):
        self.w.flow_timer.stop()
        self.w.blink_timer.stop()
        dlg = getattr(self.w, "_detail_dlg", None)
        if dlg is not None:
            dlg.close()
        self.w.close()
        self.w.deleteLater()

    def test_follows_measurement(self):
        w = self.w
        w.mode_combo.setCurrentText("回転分割+再現")
        w.e_model.setText("RWE-200"); w.e_machine.setText("M1"); w.e_operator.setText("a"); w.e_temp.setText("20")
        w.e_wheel.setValue(30); w.e_worm.setValue(1.0); w.e_range.setValue(5)
        w.e_blocks.setValue(4); w.e_repeats.setValue(3)
        w.show_detail()                                    # 測る前に開いても落ちない
        dlg = w._detail_dlg
        self.assertIn("まだ読みがありません", dlg.sub.text())
        w.start()
        w.take_manual()
        self.assertIn("分割 ホイール CW", dlg.head.text())        # 読みのたびに自動で変わる
        self.assertFalse(dlg.table2.isVisibleTo(dlg))             # 再現の読みが無いうちはブロックの表は出さない
        n = 0
        while not w.seq.done() and n < 3000:
            w.take_manual()
            n += 1
        self.assertIn("ブロック4/4", dlg.head.text())
        self.assertIn("測り終わっています", dlg.sub.text())
        self.assertEqual(dlg.table.rowCount(), 3)
        self.assertEqual(dlg.table2.rowCount(), 4)
        b = D.rep_block(w.rep_points, w.rep_data, 3)
        self.assertEqual(dlg.big[2][1].text(), D.fmt(b["lost"], True))
        dlg.pick.setCurrentIndex(2)                               # ブロックを選んで見る
        self.assertIn("ブロック2/4", dlg.head.text())


if __name__ == "__main__":
    unittest.main()
