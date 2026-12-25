# -*- coding: utf-8 -*-
"""「測定条件を種類別に登録する」の窓: 登録済みの一覧と検索（2026-12-25 ゆうさん「登録済み読み込むしてもダメ」
「登録してあるものを表とか検索とかで見れるようなとこないってことか」）。"""
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtWidgets                                    # noqa: E402

from nd287_app import kind_conditions as K                               # noqa: E402
from nd287_app import kind_conditions_ui as U                            # noqa: E402


class TestRegisteredList(unittest.TestCase):
    def setUp(self):
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.tmp = Path(tempfile.mkdtemp())
        self.x = self.tmp / "k.xlsx"
        rot = [{"型式": "RTV-223,SC", "測定の種類": "セミ・モーター", "ホイール刻み": 5, "ウォーム刻み": 0.5},
               {"型式": "RTV-223,SC", "測定の種類": "フル・スケール付き", "ホイール刻み": 10, "ウォーム刻み": 0.5},
               {"型式": "RTV-231", "測定の種類": "セミ・駆動装置", "歯数": 72},
               {"型式": "RWE-200", "測定の種類": "セミ・モーター", "ホイール刻み": 5}]
        tilt = [{"型式": "TWA-160", "測定の種類": "セミ・モーター", "開始角度": -30, "終了角度": 110, "刻み": 5}]
        K.build_template(self.x, rot, tilt)
        self.dlgs = []

    def tearDown(self):
        for d in self.dlgs:
            d.close()
            d.deleteLater()
        self.app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def dlg(self, model=""):
        d = U.KindConditionDialog(None, {"kind_conditions_xlsx": str(self.x)}, model)
        self.dlgs.append(d)
        return d

    def rows(self, d):
        return [tuple(d.lst.item(r, c).text() for c in range(5)) for r in range(d.lst.rowCount()) if not d.list_note]

    def test_empty_shows_everything(self):
        d = self.dlg()
        got = self.rows(d)
        self.assertEqual([r[0] for r in got], ["RTV-223,SC", "RTV-231", "RWE-200", "TWA-160"])
        self.assertEqual(got[0], ("RTV-223,SC", "標準", "回転", "モーター／フル", "ホイール 5°・ウォーム 0.5°"))
        self.assertEqual(got[1][3:], ("駆動装置", "歯数 72"))
        self.assertEqual(got[3][2:], ("傾斜", "モーター", "-30〜110°・5°ごと"))

    def test_typing_narrows_and_ignores_width_case_spaces(self):
        d = self.dlg()
        for text, want in (("rtv", ["RTV-223,SC", "RTV-231"]), ("ｒｔｖ－２２３", ["RTV-223,SC"]), ("223 , sc", ["RTV-223,SC"]),
                           ("200", ["RWE-200"]), ("", ["RTV-223,SC", "RTV-231", "RWE-200", "TWA-160"])):
            d.e_model.setText(text)
            d._filter_list()
            self.assertEqual([r[0] for r in self.rows(d)], want, text)
        d.e_model.setText("ZZZ")
        d._filter_list()
        self.assertIn("当たる型式はありません", d.list_note)

    def test_click_loads_the_row(self):
        d = self.dlg()
        d.e_model.setText("twa")
        d._filter_list()
        d._list_clicked(0, 0)
        self.assertEqual(d.e_model.text(), "TWA-160")
        self.assertEqual(d.tabs.currentIndex(), 1)                       # 傾斜の行を押したら、傾斜の札
        self.assertEqual(d.g_tilt.item(d.g_tilt.fields.index("刻み"), 0).text(), "5")

    def test_load_button_with_empty_model_is_not_silent(self):
        d = self.dlg()
        d.b_load.click()
        self.assertEqual(len(self.rows(d)), 4)
        self.assertIn("型式が空です", d.lbl_msg.text())

    def test_model_typed_in_other_forms_is_loaded(self):
        """全角・小文字・空白まじりで打っても、登録を読む（前は大文字小文字だけそろえていて、全角だと表が空のままだった）。"""
        for text in ("rtv-223,sc", "ＲＴＶ－２２３，ＳＣ", " RTV-223 , SC "):
            d = self.dlg()
            d.e_model.setText(text)
            d.load_model()
            self.assertEqual(d.g_rot.item(d.g_rot.fields.index("ホイール刻み"), 2).text(), "10", text)

    def test_unregistered_model_says_so(self):
        d = self.dlg()
        d.e_model.setText("RTV-999")
        d.load_model()
        self.assertIn("登録はありません", d.lbl_msg.text())

    def test_saved_model_appears_in_the_list(self):
        d = self.dlg()
        d.e_model.setText("NEW-1")
        d.g_rot.item(d.g_rot.fields.index("ホイール刻み"), 0).setText("3")
        self.assertTrue(d.save())
        d.e_model.setText("new")
        d._filter_list()
        self.assertEqual([r[0] for r in self.rows(d)], ["NEW-1"])

    def test_2300_rows_do_not_freeze(self):
        rot = [{"型式": f"M{i // 2:04d}-{i % 7}", "測定の種類": K.KINDS[i % 3], "ホイール刻み": 5, "ウォーム刻み": 0.5} for i in range(2300)]
        self.x.unlink()
        K.build_template(self.x, rot, [])
        d = self.dlg()
        self.assertGreater(d.lst.rowCount(), 1000)
        t0 = time.monotonic()
        for text in ("M", "M0", "M01", "M012", "M0123"):
            d.e_model.setText(text)
            d._filter_list()
        self.assertLess(time.monotonic() - t0, 1.0)                     # 5回打って1秒かからない（表は読み直さない）


if __name__ == "__main__":
    unittest.main()
