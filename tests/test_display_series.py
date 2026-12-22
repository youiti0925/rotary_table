"""補正後の表示（傾きを直す＋ゼロに戻す）の決まり（2026-12-14 利用者）。"""
import copy
import tempfile
import unittest
from pathlib import Path

import numpy as np


class TestDisplaySeries(unittest.TestCase):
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

    def _at0(self, d, k):
        t, v = d[k]
        return v[int(np.argmin(np.abs(np.array(t))))]

    def _zero_ok(self, d):
        for k in ("wheel_cw", "worm_cw"):
            self.assertAlmostEqual(self._at0(d, k), 0.0, places=9)
        self.assertAlmostEqual(self._at0(d, "wheel_ccw"), self._at0(d, "worm_ccw"), places=9)

    def test_tilt_wheel_not_detrended_worm_is(self):
        w = self.w
        w.load_ks_file(str(self.fx / "261166ITY.ks"))
        self.assertTrue(w.is_tilt())
        w.set_corrected(False); raw = w.display_series_devs()
        w.set_corrected(True); cor = w.display_series_devs()
        for k in ("wheel_cw", "wheel_ccw"):   # 傾斜のホイールは傾き補正なし＝幅は同じ
            self.assertAlmostEqual(np.ptp(raw[k][1]), np.ptp(cor[k][1]), places=9)
        self.assertNotAlmostEqual(np.ptp(raw["worm_ccw"][1]), np.ptp(cor["worm_ccw"][1]), places=3)
        self._zero_ok(cor)

    def test_rotary_all_detrended_and_zero(self):
        w = self.w
        w.load_bs_file(str(self.fx / "260976K_fragment.bs"))
        w.set_corrected(True)
        self._zero_ok(w.display_series_devs())

    def test_closed_no_detrend_but_zero(self):
        w = self.w
        w.load_bs_file(str(self.fx / "260976K_fragment.bs"))
        w.set_corrected(False); raw = w.display_series_devs()
        w.is_closed_measure = lambda: True
        try:
            w.set_corrected(True); cor = w.display_series_devs()
        finally:
            del w.is_closed_measure
        for k in raw:
            self.assertAlmostEqual(np.ptp(raw[k][1]), np.ptp(cor[k][1]), places=9)
        self._zero_ok(cor)


    def test_pitch_param_rotary_default_follows_mode(self):
        """ピッチエラー補正パラメータ: 回転は「1回転で閉じる」ON、傾斜はOFF（傾斜は一周しない）。"""
        from PySide6 import QtWidgets
        import nd287_app.gui as G
        w = self.w
        class P(QtWidgets.QDialog):
            pass
        for loader, f, want in ((w.load_ks_file, "261166ITY.ks", False), (w.load_bs_file, "260976K_fragment.bs", True)):
            loader(str(self.fx / f))
            p = P(); p.win = w
            rows = [dict(no=1, angle=0.0, mean=0.0, units=0, comp_sec=0.0), dict(no=2, angle=30.0, mean=1.0, units=0, comp_sec=0.0)]
            d = G.FanucPitchParamDialog(p, rows, 30.0)
            self.assertEqual(d.c_rotary.isChecked(), want)
            self.assertEqual(d.c_rotary.isEnabled(), want)   # 傾斜は直線軸型で固定
            d.cmb_maker.setCurrentIndex(1)                    # 三菱メルダス（単一）に切替
            self.assertTrue(d.is_meldas())
            self.assertEqual(d.sp_base.value(), 4101)
            self.assertIn("#4000,Pinc,0", d.preview.toPlainText())
            d.cmb_maker.setCurrentIndex(0)
            self.assertEqual(d.sp_base.value(), 0)             # FANUC に戻すと元の先頭番号（FANUC は機械の空きから選ぶ・既定 0）



class TestTiltLinearPitch(unittest.TestCase):
    def test_numbers_follow_linear_example(self):
        """傾斜(直線軸型): 負側端 ≦ 基準 < 正側端、No.3625なし（説明書 B-64113EN-1 §1.3.1 直線軸の例 3621=33・3620=40・3622=56）。"""
        from pathlib import Path
        from nd287_app.ks_format import parse_ks, doc_to_data
        from nd287_app import pcorr as P, fanuc_pcorr as F
        d = doc_to_data(parse_ks((Path(__file__).parent / "fixtures" / "261166ITY.ks").read_text(encoding="utf-8")))
        rows = P.compensation_table(d, 30.0, 0.001)
        p = F.build_pitch_params(rows, interval_deg=30.0, rotary=False, start_no=0)
        cfg = {num: val for (num, _ax, val, _d) in p["config"]}
        self.assertNotIn(3625, cfg)
        self.assertLessEqual(cfg[3621], cfg[3620])
        self.assertLess(cfg[3620], cfg[3622])
        self.assertEqual(len(p["points"]), len(rows) - 1)    # 差は点と点の間の数
        self.assertEqual(len(p["abs_points"]), len(rows))    # 傾斜は全点そのまま（360°を外さない）


if __name__ == "__main__":
    unittest.main()
