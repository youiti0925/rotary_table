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


    def test_pitch_view_on_main_screen(self):
        """［P補正後］: ホイールが補正表どおりの見込みになり、CWの0°は0・ウォームは補正後と同じ。
        測った値は変わらず、成績書を作ると補正前へ戻る（見込みを混ぜない）。"""
        from nd287_app import gui as G, pcorr as P
        w = self.w
        w.load_ks_file(str(self.fx / "261166ITY.ks"))
        keep = {k: (list(v[0]), list(v[1])) for k, v in w.data.items()}
        w._pitch_now = None
        w.set_corrected(True); cor = w.display_series_devs()
        w.b_pitch.click()
        self.assertTrue(w.show_pitch and w.b_pitch.isChecked() and not w.b_after.isChecked())
        got = w.display_series_devs()
        want = P.apply_compensation(w.data, P.compensation_table(w.data, *w.pitch_interval_unit()))
        for k in ("wheel_cw", "wheel_ccw"):
            np.testing.assert_allclose(got[k][1], want[k][1], atol=1e-9)
        self._zero_ok(got)
        np.testing.assert_allclose(got["worm_cw"][1], cor["worm_cw"][1], atol=1e-9)
        self.assertIn("ピッチエラー補正後", w.legend_wheel.text())      # 題は凡例の行に出る（新しい形。どの字でも）
        self.assertEqual({k: (list(v[0]), list(v[1])) for k, v in w.data.items()}, keep)
        d = G.PitchCorrectionDialog(w)                       # 窓で間隔を変えて閉じると、主画面も同じ間隔になる
        d.sp_interval.setValue(30.0); d.reject()
        self.assertEqual(w.pitch_interval_unit()[0], 30.0)
        self.assertIn("30°ごと", w.legend_wheel.text())
        w.build_report_document()
        self.assertFalse(w.show_pitch)
        self.assertEqual(w._big_titles[w.plot_wheel], "ホイール")
        w._pitch_now = None

    def test_tilt_values_fit_in_right_column_and_bar_does_not_overflow(self):
        """1280 の画面で、傾斜の精度PP・傾きが右の列の中に入り、グラフの上の帯が横にあふれない。
        測っている間は 中止・手動取込・1点戻る が出る。"""
        from PySide6 import QtWidgets
        w = self.w
        w.load_ks_file(str(self.fx / "261166ITY.ks"))
        w.resize(1280, 672); w.show()
        for _ in range(10):
            QtWidgets.QApplication.processEvents()
        w._fit_right_col_width(); QtWidgets.QApplication.processEvents()
        t = w.table_series
        self.assertLessEqual(sum(t.columnWidth(c) for c in range(t.columnCount())), t.viewport().width() + 1)
        self.assertLessEqual(t.width(), w.right_scroll.viewport().width())
        self.assertLessEqual(w.bar_scroll.widget().minimumSizeHint().width(), w.bar_scroll.viewport().width())
        self.assertFalse(w.ops_group.isVisible()); self.assertTrue(w.b_pitch.isVisible())
        for b in (w.b_take, w.b_cancel):
            b.setEnabled(True)
        self.assertTrue(w.ops_group.isVisible()); self.assertFalse(w.b_pitch.isVisible())
        for b in (w.b_take, w.b_cancel):
            b.setEnabled(False)
        self.assertTrue(w.ops_group.isVisible())              # 新しい形は、測り始めたあとは終わっても行を残す（押せない形。main_big の設計）
        self.assertFalse(w.b_cancel.isEnabled()); self.assertFalse(w.b_take.isEnabled())
        self.assertTrue(w.b_pitch.isVisible())
        w.hide()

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
            rows = [dict(no=1, angle=0.0, cw=0.0, units=0, comp_sec=0.0), dict(no=2, angle=30.0, cw=1.0, units=0, comp_sec=0.0)]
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
