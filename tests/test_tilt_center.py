import unittest
from pathlib import Path
from nd287_app import tilt_center as tc
from nd287_app.ks_format import parse_ks, doc_to_data

FX = Path(__file__).parent / "fixtures" / "261166ITY.ks"


def data():
    return doc_to_data(parse_ks(FX.read_text(encoding="cp932")))


class TiltCenter(unittest.TestCase):
    def test_sign_stops_short_means_move_more(self):
        # 90°指令で100"手前(偏差-100")、0°は偏差0 → 90°+100"
        d = {"wheel_cw": ([-90.0, 0.0, 90.0, 180.0],
                          [-90.0, 0.0, 90.0 - 100 / 3600, 180.0]),
             "wheel_ccw": ([180.0, 90.0, 0.0, -90.0], [180.0, 90.0, 0.0, -90.0])}
        pl = tc.plan(d)
        self.assertAlmostEqual(pl["points"][90.0]["pos"], 90 + 100 / 3600, places=4)

    def test_fixture_values_match_design_table(self):
        pl = tc.plan(data())
        self.assertEqual(pl["error"], "")
        self.assertEqual(pl["points"][90.0]["pos"], 90.0008)
        self.assertEqual(pl["points"][-90.0]["pos"], -89.9963)
        self.assertAlmostEqual(pl["points"][90.0]["dev"], -3.0, places=1)
        self.assertAlmostEqual(pl["points"][-90.0]["dev"], -13.5, places=1)

    def test_moves_order_and_sum_zero(self):
        pl = tc.plan(data())
        labels = [m["label"] for m in pl["moves"]]
        self.assertEqual([m["label"] for m in pl["moves"] if m["stop"]],
                         ["0° (CWで寄せた所=基準)", "+90°", "-90°", "0°へ戻る"])
        self.assertIn("-100°まで下げる", labels)
        self.assertAlmostEqual(sum(m["step"] for m in pl["moves"]), 0.0, places=9)
        # -90°へは-100°まで行ってから正の向き(CW)に寄せる
        i = labels.index("-100°まで下げる")
        self.assertLess(pl["moves"][i]["step"], 0)
        self.assertGreater(pl["moves"][i + 1]["step"], 0)

    def test_ccw_form_is_only_by_choice(self):
        pl = tc.plan(data())
        self.assertEqual(pl["minus90"], "cw")
        c = tc.plan(data(), minus90="ccw")
        self.assertEqual(c["minus90"], "ccw")
        self.assertAlmostEqual(sum(m["step"] for m in c["moves"]), 0.0, places=9)
        # CCWの偏差(9.5-... -90°は6.0") - 0°のCW(-1.0") = 7.0" → -90°-7.0"
        self.assertAlmostEqual(c["points"][-90.0]["dev"], 7.0, places=1)

    def test_outside_range_is_reported_not_switched(self):
        pl = tc.plan(data(), overshoot=10.0)
        self.assertFalse(pl["outside"])           # このファイルは-180°から測っている
        d = {"wheel_cw": ([-95.0, 0.0, 90.0], [-95.0, 0.0, 90.0]),
             "wheel_ccw": ([90.0, 0.0, -95.0], [90.0, 0.0, -95.0])}
        d["wheel_cw"] = ([-90.0, 0.0, 90.0], [-90.0, 0.0, 90.0])
        pl = tc.plan(d, overshoot=10.0)
        self.assertTrue(pl["outside"])
        self.assertEqual(pl["minus90"], "cw")      # 勝手にCCWへ切り替えない

    def test_zero_interpolated_and_missing(self):
        d = {"wheel_cw": ([-90.0, 60.0, 120.0], [-90.0, 60.0, 120.0]), "wheel_ccw": ([], [])}
        pl = tc.plan(d)
        self.assertTrue(pl["zero_interp"])
        d = {"wheel_cw": ([10.0, 90.0], [10.0, 90.0]), "wheel_ccw": ([], [])}
        self.assertNotEqual(tc.plan(d)["error"], "")

    def test_program_needs_axis_and_is_relative(self):
        d = data()
        self.assertEqual(tc.build_program(d, axis=""), "")
        prog = tc.build_program(d, axis="A")
        self.assertIn("O0090", prog)
        self.assertNotIn("O9090", prog)
        self.assertIn("G91G00A-10.", prog)
        self.assertIn("A10.0008", prog)
        self.assertIn("A-190.0008", prog)
        self.assertIn("A10.0037", prog)
        self.assertEqual(prog.count("M00"), 3)
        self.assertEqual(prog.count("M30"), 1)
        self.assertNotIn(";", prog)

    def test_result_rows_cw_only(self):
        rows = tc.result_rows(data())
        text = " ".join(a + b for a, b in rows)
        self.assertIn("90.0008", text)
        self.assertIn("-89.9963", text)
        self.assertNotIn("CCW", text)
        self.assertNotIn("0°合わせ後", text)


class TiltCenterUi(unittest.TestCase):
    def test_dialog(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from PySide6 import QtWidgets
        except ImportError:
            self.skipTest("この環境では Qt が使えない")
        from nd287_app.tilt_center_ui import TiltCenterDialog
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        dlg = TiltCenterDialog(data=data(), axis="")
        self.assertIn("軸を選ぶ", dlg.txt.toPlainText())     # 軸が空のあいだはプログラムを出さない
        dlg.cmb_axis.setCurrentIndex(dlg.cmb_axis.findText("A"))
        self.assertIn("A10.0008", dlg.txt.toPlainText())
        dlg.sp_no.setValue(100)                              # 測定プログラムの番号とは重ならない
        self.assertIn("別の番号", dlg.txt.toPlainText())      # 番号が重なるときはプログラムを出さない
        self.assertNotIn("G91", dlg.txt.toPlainText())
        self.assertLessEqual(dlg.minimumSizeHint().width(), 1024)
        self.assertLessEqual(dlg.minimumSizeHint().height(), 768)


if __name__ == "__main__":
    unittest.main()
