# -*- coding: utf-8 -*-
"""波B: 軸 X・Y・Z・A・B・C × フルクロ/セミクロ × クランプの場所（ホイール・ウォーム・再現の全部の組）× 号機で、
クランプ番号が表どおりに自動で決まり、作るプログラムの測定点の数（276）と、クランプが入る所・入らない所が合うか（2026-12-25）。
200V/400V は、パラメータを書く側の違いで、測定プログラムは同じ（この試験は見ない）。偽の機械は使わない（プログラムの文字を調べる）。"""
import itertools
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nd287_app import fanuc, clamp_mcodes as CM       # noqa: E402
from tests import nc_walk                             # noqa: E402

BLOCKS = [0.0, 90.0, 180.0, 270.0]
UNITS = ("21", "23", "27", "29", "35", "")
AXES = ("X", "Y", "Z", "A", "B", "C")


def gen(axis, cm, ucm, w, o, r, subs=False):
    cfg = fanuc.FanucConfig(axis=axis, clamp_enabled=True, clamp_mcode=cm, unclamp_mcode=ucm, main_number=7900, rep_sub_number=7910,
                            clamp_wheel=w, clamp_worm=o, clamp_repeat=r, division_subs=subs)
    return fanuc.generate(cfg, rotary=True, title="RTH-522", wheel_pitch=10.0, wheel_start=0.0, wheel_end=360.0,
                          worm_pitch=5.0, worm_range=360.0, worm_start=0.0, blocks=BLOCKS, repeats=7)


class TestAxisParts(unittest.TestCase):
    def test_numbers_follow_the_table_for_every_axis_unit_and_mode(self):
        for axis, unit, mode in itertools.product(AXES, UNITS, ("full", "semi")):
            with self.subTest(axis=axis, unit=unit, mode=mode):
                c, u, src = CM.resolve(unit, axis, mode=mode)
                want_c = CM.TABLE_23[axis][2 if mode == "full" else 0]
                self.assertEqual((c, u), (want_c, CM.TABLE_23[axis][1]), src)

    def test_unknown_mode_is_not_filled_in_silently(self):
        for axis in AXES:
            c, u, _ = CM.resolve("23", axis, mode="")
            self.assertEqual((c, u), ("", ""), axis)                       # フルかセミか分からなければ入れない

    def test_unknown_axis_is_not_filled_in(self):
        for axis in ("W", "", "U"):
            c, u, _ = CM.resolve("23", axis, mode="semi")
            self.assertEqual((c, u), ("", ""), axis)

    def test_program_has_clamp_only_where_asked_and_276_points(self):
        for axis, mode, parts in itertools.product(AXES, ("full", "semi"), itertools.product((False, True), repeat=3)):
            c, u, _ = CM.resolve("23", axis, mode=mode)
            w, o, r = parts
            for subs in (False, True):
                with self.subTest(axis=axis, mode=mode, parts=parts, subs=subs):
                    text = gen(axis, c, u, w, o, r, subs)
                    self.assertEqual(len(nc_walk.positions(text, axis=axis, mcode="M80")), 276)
                    if not subs:
                        main, sub = text.split("O7910")[0], text.split("O7910")[1]
                        wheel = main.split("(WORM CW)")[0]
                        worm = main.split("(WORM CW)")[1]
                        for name, part, flag in (("ホイール", wheel, w), ("ウォーム", worm, o), ("再現", sub, r)):
                            self.assertEqual(f"{c}\n" in part.replace("\r", ""), flag, f"{name} flag={flag}")


if __name__ == "__main__":
    unittest.main()
