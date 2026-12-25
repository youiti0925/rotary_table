# -*- coding: utf-8 -*-
import unittest
from pathlib import Path

from nd287_app import fssb, fanuc_param

BASIC = (Path(__file__).parent / "fixtures" / "F27BASIC_real.PRM").read_bytes().decode("cp932", errors="replace")


def with_m1(text):
    t = text.replace("N01905Q1A1P00000000", "N01905Q1A1P01000000", 1)
    return t


class T(unittest.TestCase):
    def test_semi_basic_has_no_leftover(self):
        self.assertEqual(fssb.semi_leftover(BASIC, BASIC, {1}), [])

    def test_m1_left_when_new_is_semi(self):
        raw = with_m1(BASIC)
        self.assertEqual(fssb.style(raw), "1936")
        self.assertEqual(fssb.current(raw, "1936", 1), 1)
        left = fssb.semi_leftover(raw, BASIC, {1})
        self.assertEqual(left, [("X", 1)])
        self.assertIn("X軸の M1 を 0 にして", fssb.m1_line(left))

    def test_full_target_is_not_told(self):
        raw = with_m1(BASIC)
        full = raw.replace("N01815Q1A1P00000000", "N01815Q1A1P00100010", 1)
        self.assertEqual(fssb.semi_leftover(raw, full, {1}), [])


if __name__ == "__main__":
    unittest.main()
