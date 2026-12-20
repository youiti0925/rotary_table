# -*- coding: utf-8 -*-
"""登録の無い型式で傾斜を測るとき、はじめてモードの「分割の条件」は、測る範囲の仮の数字（-30〜110）を見せない。
どこから・どこまでを人が入れるまで空欄で、「次へ」は押せない。入れた値は、そのまま測定と登録に使う（2026-12-13 利用者「流れ2の52が意味がわからない」）。"""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from PySide6 import QtWidgets          # noqa: E402
from nd287_app import easy_flow, easy_mode, nd287   # noqa: E402
from nd287_app import gui as G          # noqa: E402


class Poller:
    def __init__(self):
        self.st = easy_flow.machine_state({"values": {"aut": 1, "run": 3, "emergency": 0, "alarm": 0}}, [], online=True)

    def state(self):
        return dict(self.st)

    def pause(self): pass
    def resume(self): pass
    def stop(self): pass


class TestTiltRangeBlank(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        st = dict(G.load_settings() if hasattr(G, "load_settings") else {})
        st.update(user_tilt_csv=str(self.tmp / "t.csv"), user_rotary_csv=str(self.tmp / "r.csv"),
                  user_tilt_repeat_csv=str(self.tmp / "tr.csv"), user_rotary_repeat_csv=str(self.tmp / "rr.csv"),
                  kind_conditions_xlsx=str(self.tmp / "k.xlsx"), save_root=str(self.tmp / "save"), bs_save_root="")
        self.w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        self.w.flow_timer.stop()
        self.w.e_model.setText("NOREG-TILT")
        self.w.on_model_entered()
        self.d = easy_mode.EasyModeDialog(self.w, Poller())
        self.addCleanup(lambda: (self.d._timer.stop(), setattr(self.w, "saved", True), self.d.deleteLater(), self.w.deleteLater()))

    def _enter_cond_div(self):
        d = self.d
        d._start_flow("measure")
        d._cond_from_check(once=True)
        d.ctx.update(cond_kind="division", cond_tilt=True)
        d.host.easy_cond_mode("division", True)
        d.history = [easy_flow.INDEX["home"]]
        d._enter(easy_flow.INDEX["cond_div"])
        d._refresh()

    def test_blank_until_entered_then_next_is_enabled(self):
        self._enter_cond_div()
        d = self.d
        sp = d._cond_spins
        self.assertEqual(sp["wstart"].text(), "（入れてください）")
        self.assertEqual(sp["wend"].text(), "（入れてください）")
        self.assertIn("仮の数字は入れていません", d.lbl_cond.text())
        self.assertFalse(d.b_next.isEnabled())
        self.assertTrue(self.w.tilt_range_unconfirmed())
        sp["wstart"].setValue(0.0)
        d._refresh()
        self.assertFalse(d.b_next.isEnabled())               # 片方だけでは決まらない
        self.assertIsNone(self.w._now_snapshot()["cond_source"][True])
        sp["wend"].setValue(90.0)
        d._refresh()
        self.assertTrue(d.b_next.isEnabled())
        self.assertFalse(self.w.tilt_range_unconfirmed())    # 測る直前の「仮の数字ですが」の窓は出ない
        self.assertEqual((self.w.e_wstart.value(), self.w.e_wend.value()), (0.0, 90.0))
        snap = self.w._now_snapshot()                        # 入れた直後に、上の帯の「条件」は「まだ」ではなくなる
        self.assertEqual(snap["cond_source"][True], "手(今回だけ)")
        snap = self.w._now_snapshot()
        self.assertEqual(snap["cond_source"][True], "手(今回だけ)")

    def test_manual_range_survives_model_reload(self):
        """入れたあと、型式の読み直し（受注伝票の頁など）が起きても、測る直前の確かめ窓は出ない（2026-12-13 撮影で窓が残っていた）。"""
        self._enter_cond_div()
        sp = self.d._cond_spins
        sp["wstart"].setValue(0.0)
        sp["wend"].setValue(90.0)
        self.w.on_model_entered()
        self.assertFalse(self.w.tilt_range_unconfirmed())
        self.assertEqual((self.w.e_wstart.value(), self.w.e_wend.value()), (0.0, 90.0))
        self.w.easy_reset_conditions()                       # 型式が替われば、また未確定にもどる
        self.w.on_model_entered()
        self.assertTrue(self.w.tilt_range_unconfirmed())

    def test_tilt_repeat_positions_inside_division_range(self):
        """傾斜の再現性の位置は、分割の範囲の中（0〜90° なら 0・30・60・90°）。回転の 0・90・180・270° のままにしない（2026-12-13 流れの写真）。"""
        self._enter_cond_div()
        sp = self.d._cond_spins
        sp["wstart"].setValue(0.0)
        sp["wend"].setValue(90.0)
        # 箇所数の初めは5（過去の傾斜の再現性ファイル500件で一番多い。会社PC 12-20）→ 範囲を5等分
        self.assertEqual(list(self.w.repeat_blocks()), [0.0, 22.5, 45.0, 67.5, 90.0])
        self.w.easy_cond_set("rend", 60.0)                   # 人が入れた位置は、分割の範囲で置き換えない
        self.w._tilt_repeat_from_division()
        self.assertEqual(self.w.e_rend.value(), 60.0)

    def test_tilt_repeat_blocks_typed_by_person_are_kept(self):
        self._enter_cond_div()
        self.w.easy_cond_set("blocks", 4)                    # 人が入れた箇所数は、初めの5で置き換えない
        sp = self.d._cond_spins
        sp["wstart"].setValue(0.0)
        sp["wend"].setValue(90.0)
        self.assertEqual(list(self.w.repeat_blocks()), [0.0, 30.0, 60.0, 90.0])


if __name__ == "__main__":
    unittest.main()
