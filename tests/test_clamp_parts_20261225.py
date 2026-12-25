# -*- coding: utf-8 -*-
"""クランプする系列をホイール・ウォーム・再現ごとに決める（2026-12-25 ゆうさん「ホイールはクランプするけど、ウォームはしない」）。
見本 tests/見本/ の2本（フルクロ M41/M23・セミクロ M22/M23、ホイールだけクランプ）と、動きが同じになることを比べる。偽の機械・実機は未確認。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nd287_app import fanuc, kind_conditions as K, clamp_mcodes as CM     # noqa: E402

SAMPLES = Path(__file__).resolve().parent / "見本"


def gen(cm, ucm, **parts):
    cfg = fanuc.FanucConfig(axis="Y", clamp_enabled=True, clamp_mcode=cm, unclamp_mcode=ucm,
                            main_number=7900, rep_sub_number=7910, **parts)
    return fanuc.generate(cfg, rotary=True, title="RTH-522 WHEEL CLAMP", wheel_pitch=10.0, wheel_start=0.0, wheel_end=360.0,
                          worm_pitch=5.0, worm_range=360.0, worm_start=0.0, blocks=[0.0, 90.0, 180.0, 270.0], repeats=7)


class Samples(unittest.TestCase):
    def check(self, name, cm, ucm):
        want = (SAMPLES / name).read_text(encoding="utf-8").replace("\r", "").split("\n")
        got = gen(cm, ucm, clamp_wheel=True, clamp_worm=False, clamp_repeat=True).split("\n")   # ホイール・再現あり、ウォームなし
        self.assertEqual(len(got), len(want))
        self.assertEqual(got[2:], want[2:])                                  # 1・2行目（%・プログラム名）以外は全部同じ（再現のサブにクランプあり）

    def test_full_clock_sample(self):
        self.check("RTH-522_Y軸_フルクロ_M41_ホイールだけクランプ.txt", "M41", "M23")

    def test_semi_clock_sample(self):
        self.check("RTH-522_Y軸_セミクロ_M22_ホイールだけクランプ.txt", "M22", "M23")

    def test_point_count_does_not_change(self):
        a = gen("M41", "M23", clamp_wheel=True, clamp_worm=False, clamp_repeat=True)
        b = gen("M41", "M23", clamp_wheel=True, clamp_worm=True, clamp_repeat=True)
        self.assertEqual(a.count("M80"), b.count("M80"))
        self.assertGreater(b.count("M41"), a.count("M41"))
        w = a.split("(WORM CW)")[1].split("(--- SAIGEN")[0]
        self.assertNotIn("M41", w)                                           # ウォームはクランプしない
        self.assertIn("G04X1.\nM80\n", w)                                    # 測定ドゥエル＋M80 だけ
        sub = a.split("O7910")[1]
        self.assertIn("M41", sub)                                            # 再現はあり

    def test_default_object_is_unchanged(self):
        """FanucConfig を直に作る既定は全部あり（今までのプログラムと1バイトも変わらない）。"""
        a = gen("M41", "M23")
        b = gen("M41", "M23", clamp_wheel=True, clamp_worm=True, clamp_repeat=True)
        self.assertEqual(a, b)

    def test_division_subs_respect_parts(self):
        cfg = fanuc.FanucConfig(axis="Y", clamp_enabled=True, clamp_mcode="M41", unclamp_mcode="M23", division_subs=True,
                                clamp_wheel=True, clamp_worm=False, clamp_repeat=False)
        t = fanuc.generate(cfg, rotary=True, wheel_pitch=10.0, worm_pitch=5.0, worm_range=360.0, blocks=[0.0], repeats=2)
        subs = t.split("O7911")[1:] if "O7911" in t else []
        self.assertTrue(subs or "M98" in t)
        self.assertIn("M41", t)

    def test_from_settings_default_is_wheel_and_repeat(self):
        c = fanuc.FanucConfig.from_settings({"fanuc_clamp_enabled": True})
        self.assertEqual((c.clamp_wheel, c.clamp_worm, c.clamp_repeat), (True, False, True))
        c = fanuc.FanucConfig.from_settings({"fanuc_clamp_worm": True, "fanuc_clamp_repeat": False})
        self.assertEqual((c.clamp_wheel, c.clamp_worm, c.clamp_repeat), (True, True, False))


class Registry(unittest.TestCase):
    def test_parse_parts(self):
        d = K.DEFAULT_PARTS
        self.assertEqual(K.parse_parts(""), (d, ""))
        self.assertEqual(K.parse_parts("ホイール・ウォーム・再現")[0], {"fanuc_clamp_wheel": True, "fanuc_clamp_worm": True, "fanuc_clamp_repeat": True})
        self.assertEqual(K.parse_parts("ホイール")[0], {"fanuc_clamp_wheel": True, "fanuc_clamp_worm": False, "fanuc_clamp_repeat": False})
        p, junk = K.parse_parts("ほげ")
        self.assertEqual((p, junk), (d, "ほげ"))                              # 読めない字は初めの値＋知らせる

    def test_old_row_with_only_clamp_circle_reads_as_wheel_and_repeat(self):
        s, note = K.clamp_settings({"クランプ": "○"})
        self.assertEqual((s["fanuc_clamp_wheel"], s["fanuc_clamp_worm"], s["fanuc_clamp_repeat"]), (True, False, True))
        s, note = K.clamp_settings({"クランプ": "○", K.CLAMP_PARTS: "ウォーム"})
        self.assertEqual((s["fanuc_clamp_wheel"], s["fanuc_clamp_worm"], s["fanuc_clamp_repeat"]), (False, True, False))
        s, note = K.clamp_settings({"クランプ": "○", K.CLAMP_PARTS: "ほげ"})
        self.assertIn(K.CLAMP_PARTS, note)

    def test_text_shows_parts(self):
        self.assertIn("ホイール・再現", K.clamp_text({"fanuc_clamp_enabled": True, "fanuc_clamp_mcode": "M41", "fanuc_unclamp_mcode": "M23"}))


class Mode(unittest.TestCase):
    def test_mode_of(self):
        self.assertEqual(CM.mode_of("フル・スケール付き"), "full")
        self.assertEqual(CM.mode_of("セミ・モーター"), "semi")
        self.assertEqual(CM.mode_of("セミ・駆動装置"), "semi")
        self.assertEqual(CM.mode_of(""), "")
        self.assertEqual(CM.mode_of("フル・スケール付き", semi=True), "semi")      # かんたん作成で「セミクロにする」

    def test_y23_both_modes(self):
        self.assertEqual(CM.from_table("23", "Y", "full")[:2], ("M41", "M23"))
        self.assertEqual(CM.from_table("23", "Y", "semi")[:2], ("M22", "M23"))
        self.assertEqual(CM.from_table("23", "Y", ""), ("", "", ""))


if __name__ == "__main__":
    unittest.main()
