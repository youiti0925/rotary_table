# -*- coding: utf-8 -*-
"""ピッチエラー補正の窓・印刷の選び方（客先用／社内用）を、本物の窓で通す。"""
import copy
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets

from nd287_app import gui as G

FILES = [str(p) for p in sorted((Path(__file__).parent / "fixtures" / "carto").glob("RT-283*.rta"))]


class TestDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from nd287_app import nd287, settings as S
        cls.tmp = Path(tempfile.mkdtemp())
        cls.patches = [mock.patch.object(S, "settings_path", lambda: cls.tmp / "settings.json"),
                       mock.patch.object(nd287.time, "sleep", lambda s: None), mock.patch.object(G, "save_settings")]
        for p in cls.patches:
            p.start()
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        st = copy.deepcopy(S.DEFAULTS)
        st.update(focas_auto_find=False, save_root=str(cls.tmp / "s"), bs_save_root=str(cls.tmp / "b"),
                  webapp_sync_enabled=False, result_tips_csv=str(cls.tmp / "t.csv"))
        cls.w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        cls.w.load_carto(FILES)

    @classmethod
    def tearDownClass(cls):
        cls.w.close()
        for p in cls.patches:
            p.stop()

    def pick(self, label):
        """選ぶ窓で label のボタンを押したことにする。"""
        def click(box):
            box.show()
            next(b for b in box.buttons() if b.text() == label).click()
        return mock.patch.object(QtWidgets.QMessageBox, "exec", click)

    def test_table_and_choice(self):
        d = G.PitchCorrectionDialog(self.w)
        d.sp_interval.setValue(10)
        self.assertEqual(d.table.rowCount(), 18)
        self.assertEqual([d.table.item(4, c).text() for c in (1, 2, 4)], ["0", "0.0", "0"])
        self.assertEqual(d.table.item(0, 4).text(), "-20")
        self.assertEqual(d._page["repeats"], 7)
        with self.pick("社内用"):
            self.assertFalse(self.w.choose_pcorr_kind(d._page, d)["customer"])
        self.assertEqual(self.w.settings["pcorr_print_kind"], "社内用")          # 次は社内用が先に選ばれている
        with self.pick("客先用"):
            self.assertTrue(self.w.choose_pcorr_kind(d._page, d)["customer"])
        with self.pick("やめる"):
            self.assertIsNone(self.w.choose_pcorr_kind(d._page, d))
        f = G.FanucPitchParamDialog(d, d._rows, 10.0)
        with mock.patch.object(self.w, "print_pcorr") as p:
            f.print_sheet()
        self.assertEqual([r["abs"] for r in p.call_args[0][0]["rows"]], [r["abs"] for r in d._page["rows"]])

    def test_spec_row_follows_the_view(self):
        """規格 45″ はピッチエラー補正を入れた後の値で見る物。［P補正後］なら補正後の見込みを出す（前は 120.7″ のままだった）。"""
        seen = []
        orig = self.w._render_accuracy_tables
        with mock.patch.object(self.w, "_render_accuracy_tables", lambda devs, extra=None: seen.append(str(extra)) or orig(devs, extra=extra)):
            self.w._pitch_now = (10.0, 0.001)
            self.w.set_corrected(True, pitch=True)
            self.assertIn('傾斜角精度 CW（補正後の見込み・規格 45"）\', \'OK 16.3"', seen[-1])     # CW・CCW それぞれ
            self.assertIn('傾斜角精度 CCW（補正後の見込み・規格 45"）\', \'OK 36.9"', seen[-1])
            self.w._pitch_now = (30.0, 0.001)
            self.w.set_corrected(True, pitch=True)
            self.assertIn("（規格は10°毎）", seen[-1])                              # 規格と違う間隔では合否を出さない
            self.assertNotIn("補正後の見込み・規格 45\"）', 'OK", seen[-1])
            self.w.set_corrected(False)
            self.assertIn('参考 120.7"（補正前）', seen[-1])
        self.assertIn('OK 6.7"', seen[-1])

    def test_report_pdf_with_correction_sheet(self):
        self.w.set_corrected(True, pitch=True)
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "a.pdf")
            with mock.patch.object(QtWidgets.QMessageBox, "question", return_value=QtWidgets.QMessageBox.Yes), \
                    self.pick("客先用"), \
                    mock.patch.object(QtWidgets.QFileDialog, "getSaveFileName", return_value=(path, "")):
                self.w.save_report_pdf()
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["a.pdf", "a_ピッチエラー補正.pdf"])


if __name__ == "__main__":
    unittest.main()
