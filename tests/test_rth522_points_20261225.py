# -*- coding: utf-8 -*-
"""RTH-522 の条件（ホイール10°・ウォーム360°を5°刻み・再現4か所×7回・クランプあり）で、
アプリが待つ点の数・順番と、プログラムの完了信号（M80）の数・順番が一致するか（2026-12-25）。偽の機械でたどる。"""
import unittest

from nd287_app import fanuc
from nd287_app.sequence import IndexingSequence, RepeatabilitySequence, CombinedSequence
from tests import nc_walk

KW = dict(rotary=True, wheel_pitch=10.0, wheel_start=0.0, wheel_end=360.0, worm_pitch=5.0, worm_range=360.0, worm_start=0.0)
BLOCKS = [0.0, 90.0, 180.0, 270.0]


def circ(a, b):
    return abs((a - b + 180) % 360 - 180)


class TestRth522(unittest.TestCase):
    def cfgs(self):
        return {"クランプあり": fanuc.FanucConfig(clamp_enabled=True), "クランプなし": fanuc.FanucConfig(),
                "サブ形・クランプあり": fanuc.FanucConfig(clamp_enabled=True, division_subs=True)}

    def test_division_only_is_220(self):
        want = [t for _k, t, _d in IndexingSequence(wheel_pitch=10.0, worm_pitch=5.0, worm_range=360.0).steps]
        self.assertEqual(len(want), 220)                                   # ホイール 74 + ウォーム 146
        for name, cfg in self.cfgs().items():
            with self.subTest(name):
                got = nc_walk.positions(fanuc.generate(cfg, include_division=True, include_repeat=False, **KW), axis=cfg.axis, mcode=cfg.mcode)
                self.assertEqual(len(got), 220)
                for i, (g, w) in enumerate(zip(got, want)):
                    self.assertLess(circ(g, w), 1e-6, f"{i + 1}点目 {g} と {w}")

    def test_with_repeat_is_276_in_the_same_order(self):
        div = IndexingSequence(wheel_pitch=10.0, worm_pitch=5.0, worm_range=360.0)
        rep = RepeatabilitySequence(BLOCKS, 7, interleave=True)
        comb = CombinedSequence(div, rep)
        want = [t for _k, t, _d in div.steps] + [s[3] for s in rep.steps]
        self.assertEqual(len(want), 276)
        for name, cfg in self.cfgs().items():
            with self.subTest(name):
                got = nc_walk.positions(fanuc.generate(cfg, include_division=True, include_repeat=True, blocks=BLOCKS, repeats=7, **KW),
                                        axis=cfg.axis, mcode=cfg.mcode)
                self.assertEqual(len(got), 276, len(got))
                bad = [i + 1 for i, (g, w) in enumerate(zip(got, want)) if circ(g, w) > 1e-6]
                self.assertEqual(bad[:5], [], f"位置が合わない点（先頭5つ）: {bad[:5]}")

    def test_expected_signal_count(self):
        self.assertEqual(fanuc.expected_signal_count(include_division=True, n_wheel=37, n_worm=73, include_repeat=True, n_blocks=4, repeats=7), 276)
        self.assertEqual(fanuc.expected_signal_count(include_division=True, n_wheel=37, n_worm=73, include_repeat=False, n_blocks=4, repeats=7), 220)


if __name__ == "__main__":
    unittest.main()
