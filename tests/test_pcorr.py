# -*- coding: utf-8 -*-
import unittest
from pathlib import Path

from nd287_app.bs_format import parse_bs, doc_to_data
from nd287_app.pcorr import apply_compensation, compensation_table

FIXTURE = Path(__file__).parent / "fixtures" / "260976K_fragment.bs"


class TestCompensationTable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = doc_to_data(parse_bs(FIXTURE.read_text(encoding="utf-8")))

    def test_grid_points(self):
        # 10°間隔 → 0,10,…,360 の37点（測定も10°刻みなので全点）
        table = compensation_table(self.data, 10.0, 0.001)
        self.assertEqual(len(table), 37)
        self.assertEqual(table[0]["angle"], 0.0)
        self.assertEqual(table[-1]["angle"], 360.0)
        # 30°間隔 → 13点（主点のみ）
        table30 = compensation_table(self.data, 30.0, 0.001)
        self.assertEqual(len(table30), 13)
        self.assertEqual([r["angle"] for r in table30][:3], [0.0, 30.0, 60.0])

    def test_compensation_cancels_mean(self):
        # 40°点: CW -0.5", CCW +17.5" → 平均 +8.5"。0°の平均を引いてから丸める（0°の補正は必ず 0）
        table = compensation_table(self.data, 10.0, 0.001)
        row = table[4]
        self.assertEqual(row["angle"], 40.0)
        self.assertAlmostEqual(row["cw"], -0.5, places=6)
        self.assertAlmostEqual(row["ccw"], 17.5, places=6)
        self.assertAlmostEqual(row["mean"], 8.5, places=6)
        self.assertEqual(row["units"], round(-(8.5 - table[0]["mean"]) / 3600.0 / 0.001))
        self.assertEqual(table[0]["units"], 0)
        self.assertAlmostEqual(row["comp_sec"], row["units"] * 3.6, places=6)

    def test_apply_reduces_spread(self):
        # 補正後はCWの0°が0（0°合わせ）。CW/CCWの平均のばらつきは量子化誤差（±半単位=±1.8"）以内に収まる
        table = compensation_table(self.data, 10.0, 0.001)
        corrected = apply_compensation(self.data, table)
        t_cw, dev_cw = corrected["wheel_cw"]
        t_ccw, dev_ccw = corrected["wheel_ccw"]
        self.assertAlmostEqual(dev_cw[t_cw.index(0.0)], 0.0, places=9)
        means = [(d1 + d2) / 2.0 for d1, d2 in zip(dev_cw, dev_ccw)]
        self.assertLessEqual(max(means) - min(means), 3.6 + 1e-6)

    def test_empty_data(self):
        self.assertEqual(compensation_table({}, 10.0, 0.001), [])
        self.assertEqual(apply_compensation({}, []), {})


class TestZeroAlignment(unittest.TestCase):
    """P補正でも0°合わせ（CWの0°を0に・CCWは同じ量ずらす）をする。傾き補正はしない（2026-12-14 利用者）。"""

    def test_cw0_is_zero_and_ccw_shifted_same(self):
        from pathlib import Path
        from nd287_app.ks_format import parse_ks, doc_to_data
        d = doc_to_data(parse_ks((Path(__file__).parent / "fixtures" / "261166ITY.ks").read_text(encoding="utf-8")))
        rows = compensation_table(d, 30.0, 0.001)
        r0 = [r for r in rows if r["angle"] == 0.0][0]
        self.assertAlmostEqual(r0["cw"], 0.0, places=9)
        self.assertAlmostEqual(r0["ccw"], 15.5, places=6)      # 14.5 +1.0（CWと同じ量）
        self.assertAlmostEqual(r0["ccw"] - r0["cw"], 15.5, places=6)   # バックラッシは変わらない
        first = rows[0]
        self.assertAlmostEqual(first["cw"], -4.5, places=6)    # -5.5 +1.0（傾きは直さない）


    def test_before_series_uses_same_zero_base(self):
        """補正表のグラフの「補正前」も0°合わせ済み（補正後と同じ土台）。"""
        from pathlib import Path
        from nd287_app.ks_format import parse_ks, doc_to_data
        from nd287_app.pcorr import zeroed_wheel_series
        d = doc_to_data(parse_ks((Path(__file__).parent / "fixtures" / "261166ITY.ks").read_text(encoding="utf-8")))
        z = zeroed_wheel_series(d)
        t, v = z["wheel_cw"]
        self.assertAlmostEqual(v[min(range(len(t)), key=lambda i: abs(t[i]))], 0.0, places=6)

if __name__ == "__main__":
    unittest.main()
