# -*- coding: utf-8 -*-
import unittest

from nd287_app import fanuc_pcorr as F


def rows(angle_mean):
    """[(angle, mean_sec)] → compensation_table 形式の行（本モジュールは angle/mean のみ使用）。"""
    return [{"no": i + 1, "angle": a, "cw": m, "ccw": m, "mean": m,
             "units": 0, "comp_sec": 0.0} for i, (a, m) in enumerate(angle_mean)]


class TestBuildPitchParams(unittest.TestCase):
    def test_abs_comp_normalized_to_reference(self):
        # 0°=0", 90°=+3.6", 180°=+7.2", 270°=+3.6"  → A=-誤差（検出単位0.001°）
        r = rows([(0, 0.0), (90, 3.6), (180, 7.2), (270, 3.6)])
        p = F.build_pitch_params(r, interval_deg=90, rotary=False, start_no=0)
        cum = [c for _a, c in p["abs_points"]]
        self.assertEqual(cum[0], 0)                       # 基準(0°)は0
        self.assertEqual(cum, [0, -1, -2, -1])            # -誤差/検出単位

    def test_increments_reconstruct_cumulative_non_rotary(self):
        r = rows([(0, 0.0), (90, 3.6), (180, 7.2), (270, 3.6)])
        p = F.build_pitch_params(r, interval_deg=90, rotary=False, start_no=0)
        incr = [pt[3] for pt in p["points"]]
        # 積算で絶対補正に戻る（非回転は残差配分しない＝完全一致）
        acc = []
        s = 0
        for v in incr:
            s += v
            acc.append(s)
        self.assertEqual(acc, [pt[2] for pt in p["points"]])

    def test_rotary_increments_sum_to_zero(self):
        r = rows([(0, 0.0), (90, 3.6), (180, 7.2), (270, 3.6)])
        p = F.build_pitch_params(r, interval_deg=90, rotary=True, start_no=0)
        incr = [pt[3] for pt in p["points"]]
        self.assertEqual(sum(incr), 0)                    # 1回転で閉じる
        self.assertEqual([pt[0] for pt in p["points"]], [1, 2, 3, 4])   # 基準+1〜基準+点数
        self.assertEqual(p["points"][-1][1], 360.0)       # 最後は1周して基準(0°)と同じ位置へ戻る点
        self.assertEqual(p["points"][-1][2], 0)           # その補正は基準と同じ（公式の例: 60と68が同じ）

    def test_config_numbers(self):
        r = rows([(0, 0.0), (90, 3.6), (180, 7.2), (270, 3.6)])
        p = F.build_pitch_params(r, interval_deg=90, rotary=True,
                                 detect_unit_deg=0.001, axis=4, start_no=0)
        cfg = {num: (ax, val) for (num, ax, val, _d) in p["config"]}
        self.assertEqual(cfg[3620], (4, 0))           # 基準点番号（0°=index0）
        self.assertEqual(cfg[3621], (4, 0))           # 負側端
        self.assertEqual(cfg[3622], (4, 4))           # 正側端（+4点）
        self.assertEqual(cfg[3623], (4, 1))               # 倍率
        self.assertEqual(cfg[3624], (4, 90000))           # 間隔 90°/0.001
        self.assertEqual(cfg[3625], (4, 360000))          # 1回転 360°/0.001

    def test_non_rotary_has_no_perrev(self):
        r = rows([(0, 0.0), (90, 3.6), (180, 7.2), (270, 3.6)])
        p = F.build_pitch_params(r, interval_deg=90, rotary=False, start_no=0)
        self.assertNotIn(3625, [num for (num, *_rest) in p["config"]])

    def test_sign_flips_direction(self):
        r = rows([(0, 0.0), (90, 3.6)])
        pos = F.build_pitch_params(r, interval_deg=90, rotary=False, sign=1, start_no=0)
        neg = F.build_pitch_params(r, interval_deg=90, rotary=False, sign=-1, start_no=0)
        self.assertEqual(pos["points"][0][2], -1)
        self.assertEqual(neg["points"][0][2], 1)

    def test_prm_text_wellformed(self):
        r = rows([(0, 0.0), (90, 3.6), (180, 7.2), (270, 3.6)])
        p = F.build_pitch_params(r, interval_deg=90, rotary=True, axis=4, start_no=0)
        text = F.to_prm_text(p, newline="\n")
        lines = text.strip().splitlines()
        self.assertEqual(lines[0], "%")
        self.assertEqual(lines[-1], "%")
        self.assertIn("N03620Q1A4P0", lines)          # 設定は軸指定つき
        self.assertTrue(any(l.startswith("N10001Q1P") for l in lines))  # データは番号なしP
        # 5桁ゼロ詰め
        self.assertTrue(all(l == "%" or l.startswith("N") for l in lines))

    def test_too_few_points(self):
        p = F.build_pitch_params(rows([(0, 0.0)]), interval_deg=90, start_no=0)
        self.assertEqual(p["config"], [])
        self.assertTrue(p["notes"])


    def test_rotary_360_row_not_counted(self):
        """0°〜360°の両端を測った表: 360°の点は0°と同じ位置。点数×間隔＝1回転（公式 B-64113EN-1 §1.3.1 No.3625）。"""
        r = rows([(0, 0.0), (90, 3.6), (180, 7.2), (270, 3.6), (360, 0.0)])
        p = F.build_pitch_params(r, interval_deg=90, rotary=True, start_no=0)
        cfg = {num: val for (num, _ax, val, _d) in p["config"]}
        self.assertEqual(len(p["points"]), 4)
        self.assertEqual((cfg[3622] - cfg[3621]) * cfg[3624], cfg[3625])
        self.assertEqual(sum(pt[3] for pt in p["points"]), 0)

    def test_non_rotary_keeps_all_points(self):
        r = rows([(-90, 0.0), (0, 0.0), (90, 3.6)])
        p = F.build_pitch_params(r, interval_deg=90, rotary=False, start_no=0)
        self.assertEqual(len(p["abs_points"]), 3)

    def test_linear_numbers_match_official_example(self):
        """直線軸の番号（公式 接続説明書 §1.3.1）: 基準40・-400〜+800・間隔50 → 負側端33・正側端56。
        機械と同じ積み上げ（基準から外へ）をすると、全点で絶対補正に戻る。"""
        r = rows([(a, 3.6 * ((a // 50) % 5) - 0.01 * a) for a in range(-400, 801, 50)])
        p = F.build_pitch_params(r, interval_deg=50, rotary=False, start_no=33)
        cfg = {num: val for (num, _ax, val, _d) in p["config"]}
        self.assertEqual((cfg[3620], cfg[3621], cfg[3622]), (40, 33, 56))
        data = {no: v for no, v, _a in p["data"]}
        self.assertEqual((min(data), max(data), len(data)), (33, 56, 24))
        for ang, want in p["abs_points"]:
            k = round(ang / 50)
            got = (sum(data[40 + i] for i in range(1, k + 1)) if k >= 0
                   else -sum(data[40 - i] for i in range(0, -k)))
            self.assertEqual(got, want, ang)

if __name__ == "__main__":
    unittest.main()


class TestChooseStart(unittest.TestCase):
    def test_skips_other_axes_and_keeps_own(self):
        self.assertEqual(F.choose_start_no(9, [(0, 0), (0, 0)]), 0)           # 未使用の軸は無視
        self.assertEqual(F.choose_start_no(9, [(0, 99)]), 100)               # 他の軸の後ろ
        self.assertEqual(F.choose_start_no(20, [(0, 99), (110, 200)]), 201)  # 隙間に入らない
        self.assertEqual(F.choose_start_no(9, [(0, 99), (110, 200)], prefer=100), 100)
        self.assertEqual(F.choose_start_no(9, [(0, 99)], prefer=50), 100)    # 重なる希望は使わない
        self.assertIsNone(F.choose_start_no(9, [(0, 1530)]))
