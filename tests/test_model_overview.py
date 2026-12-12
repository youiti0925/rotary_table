# -*- coding: utf-8 -*-
"""型式ごとの登録を1枚で見る（案11）。"""
import os
import tempfile
import unittest
from pathlib import Path

from nd287_app import kind_conditions as K
from nd287_app import model_overview as MO


def table_with(rot, tilt, plan=None, model="TW-1"):
    d = tempfile.mkdtemp()
    p = Path(d) / K.FILE_NAME
    K.build_template(p, [], [])
    K.save_model(p, model, rot, tilt, plan or {})
    return K.load(p)


class TestOverview(unittest.TestCase):
    def test_cells_and_empty_list(self):
        t = table_with({"セミ・モーター": {"歯数": 72}, "セミ・駆動装置": {"ホイール刻み": 1}}, {"セミ・モーター": {"刻み": 2.5}},
                       {"回転": {"フルで測る": "両方", "セミで測る": "分割だけ", "セミの種類": "セミ・モーター"}})
        ov = MO.overview(t, "TW-1")
        rot, tilt = ov["rows"]
        self.assertEqual([c["done"] for c in rot["cells"]], [True, True, False])
        self.assertEqual([c["done"] for c in tilt["cells"]], [True, False, False])
        self.assertIn(("傾斜", "セミ・駆動装置"), ov["empty"])
        self.assertEqual(MO.summary_line(ov), "回転 2／3　傾斜 1／3 登録済み")
        self.assertIn("フル: 両方", ov["plan"][0])
        self.assertIn("回転と同じ", ov["plan"][1])           # 傾斜の予定が空のときは、回転と同じ（測る側と同じ決まり）。登録されたと誤解させない

    def test_variants_are_listed(self):
        t = table_with({"セミ・モーター": {"歯数": 72}}, None)
        self.assertEqual(MO.overview(t, "TW-1")["rows"][0]["cells"][0]["names"], ["標準"])

    def test_unknown_model_is_all_empty_and_blank_model_is_empty(self):
        t = table_with({"セミ・モーター": {"歯数": 72}}, None)
        ov = MO.overview(t, "XXX-9")
        self.assertEqual(len(ov["empty"]), 6)
        self.assertEqual(MO.overview(t, "")["rows"], [])


class TestDialog(unittest.TestCase):
    def test_dialog_has_buttons_for_empty_cells_that_open_register(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        from nd287_app import model_overview_ui as UI
        calls = []
        d = tempfile.mkdtemp()
        p = Path(d) / K.FILE_NAME
        K.build_template(p, [], [])
        K.save_model(p, "TW-1", {"セミ・モーター": {"歯数": 72}}, None, {})
        dlg = UI.ModelOverviewDialog(None, {"kind_conditions_xlsx": str(p)}, model="TW-1", open_register=calls.append)
        dlg.show()
        app.processEvents()
        self.assertIsInstance(dlg.cells[("回転", "セミ・駆動装置")], QtWidgets.QPushButton)
        self.assertIsInstance(dlg.cells[("回転", "セミ・モーター")], QtWidgets.QLabel)
        dlg.cells[("傾斜", "セミ・モーター")].click()
        self.assertEqual(calls, ["TW-1"])
        dlg.close()


if __name__ == "__main__":
    unittest.main()
