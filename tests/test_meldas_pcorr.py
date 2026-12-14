# -*- coding: utf-8 -*-
import unittest

from nd287_app import meldas_pcorr as M, fanuc_pcorr as F


def rows(angle_mean):
    return [{"no": i + 1, "angle": a, "cw": m, "ccw": m, "mean": m, "units": 0, "comp_sec": 0.0}
            for i, (a, m) in enumerate(angle_mean)]


R = rows([(0, 0.0), (90, 3.6), (180, 7.2), (270, 3.6), (360, 0.0)])


class TestMeldas(unittest.TestCase):
    def test_single_values_are_absolute_not_incremental(self):
        p = M.build_pitch_params(R, interval_deg=90, rotary=True)
        self.assertEqual([c for _n, _a, c in p["data"]], [0, -1, -2, -1, 0])

    def test_rotary_ends_at_zero_with_360_point(self):
        p = M.build_pitch_params(R, interval_deg=90, rotary=True)
        self.assertEqual([a for _n, a, _c in p["data"]], [0, 90, 180, 270, 360])
        self.assertEqual(p["data"][-1][2], 0)
        cfg = {n: v for n, _nm, v, _d in p["config"]}
        self.assertEqual((cfg[4000], cfg[4003], cfg[4004], cfg[4005]), (0, 4101, 4101, 4105))

    def test_fanuc_accumulates_to_meldas_values(self):
        f = F.build_pitch_params(R, interval_deg=90, rotary=True, start_no=0)
        acc, s = [0], 0
        for _n, _a, _c, inc in f["points"]:
            s += inc
            acc.append(s)
        m = M.build_pitch_params(R, interval_deg=90, rotary=True)
        self.assertEqual(acc, [c for _n, _a, c in m["data"]])

    def test_linear_keeps_all_points_and_reference(self):
        r = rows([(-30, 1.8), (0, 0.0), (30, 3.6), (60, 7.2)])
        p = M.build_pitch_params(r, interval_deg=30, rotary=False)
        cfg = {n: v for n, _nm, v, _d in p["config"]}
        self.assertEqual(len(p["data"]), 4)
        self.assertEqual(cfg[4003], 4102)                  # 0°の点
        self.assertEqual((cfg[4004], cfg[4005]), (4101, 4104))
        self.assertEqual(p["data"][1][2], 0)

    def test_unconfirmed_is_shown_and_csv(self):
        p = M.build_pitch_params(R, interval_deg=90, rotary=True, axis_name="B")
        self.assertTrue(any(n.startswith("未確認") for n in p["notes"]))
        t = M.to_csv_text(p)
        self.assertIn("#4001,cmpax,B", t)
        self.assertIn("#4105,360,0", t)


if __name__ == "__main__":
    unittest.main()


class TestSheet(unittest.TestCase):
    def test_sheet_both_makers(self):
        from nd287_app import pcorr_sheet as S
        for maker, mod in (("meldas", M), ("fanuc", F)):
            p = (M.build_pitch_params(R, interval_deg=90, rotary=True) if maker == "meldas"
                 else F.build_pitch_params(R, interval_deg=90, rotary=True, start_no=0))
            sd = S.sheet_data(p, maker, rotary=True, interval_deg=90)
            self.assertTrue(sd["config"] and sd["rows"])
            h = S.build_html(sd, [("型式", "X")])
            self.assertIn("設定するパラメータ", h)
            self.assertEqual(len(S.xlsx_sheets(sd, [("型式", "X")])), 2)
        self.assertEqual(S.orientation(13), "portrait")
        self.assertEqual(S.orientation(73), "landscape")
