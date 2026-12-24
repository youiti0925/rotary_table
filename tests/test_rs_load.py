# -*- coding: utf-8 -*-
"""「ロード」で .RS/.RSK を読み戻すと保存したときと同じ偏差になること、.KS/.BS が今までどおり開くこと（2026-12-24）"""
import copy
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class TestRsLoad(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        from nd287_app import settings as S, nd287
        cls.tmp = Path(tempfile.mkdtemp())
        cls._orig = S.settings_path
        S.settings_path = lambda: cls.tmp / "settings.json"
        cls._sleep = nd287.time.sleep
        nd287.time.sleep = lambda s: None
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        import nd287_app.gui as G
        st = copy.deepcopy(S.DEFAULTS)
        st.update(focas_auto_find=False, save_root=str(cls.tmp / "s"), bs_save_root=str(cls.tmp / "b"),
                  webapp_sync_enabled=False, result_tips_csv=str(cls.tmp / "t.csv"))
        cls.w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        cls.fx = Path(__file__).parent / "fixtures"

    @classmethod
    def tearDownClass(cls):
        from nd287_app import settings as S, nd287
        cls.w.close()
        S.settings_path = cls._orig
        nd287.time.sleep = cls._sleep

    def _roundtrip(self, ext, pts, mode):
        from nd287_app.rs_format import data_to_rs_doc, save_rs
        data = {}
        for b, p in enumerate(pts):
            data[("cw", b)] = [p + (0.5 + b) / 3600, p + 1.0 / 3600, p]
            data[("ccw", b)] = [p + (2.0 + b) / 3600, p + 1.5 / 3600, p + 3.0 / 3600]
        doc = data_to_rs_doc(pts, data, model="RTT-315", date="2026/06/15", operator="TEST")
        path = str(self.tmp / ("266492CRY" + ext))
        save_rs(path, doc)
        w = self.w
        w.load_path(path)
        self.assertEqual(w.mode_combo.currentText(), mode)
        self.assertEqual(w.e_machine.text(), "266492CRY")
        self.assertEqual(w.e_model.text(), "RTT-315")
        self.assertEqual(len(w.rep_points), len(pts))
        got = data_to_rs_doc(w.rep_points, w.rep_data, model="RTT-315", date="2026/06/15", operator="TEST")
        for (a, b), (c, e) in zip(doc["blocks"], got["blocks"]):
            self.assertEqual([round(x, 4) for x in a], [round(x, 4) for x in c])
            self.assertEqual([round(x, 4) for x in b], [round(x, 4) for x in e])

    def test_rs(self):
        self._roundtrip(".RS", [0.0, 90.0, 180.0, 270.0], "回転再現性")

    def test_rsk(self):
        self._roundtrip(".RSK", [0.0, 10.0, 20.0], "傾斜再現性")

    def test_ks_bs_still_open(self):
        w = self.w
        w.load_path(str(self.fx / "261166ITY.ks"))
        self.assertEqual(w.mode_combo.currentText(), "傾斜分割")
        w.load_path(str(self.fx / "260976K_fragment.bs"))
        self.assertTrue(any(t for t, _ in w.data.values()))


if __name__ == "__main__":
    unittest.main()
