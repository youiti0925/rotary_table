# -*- coding: utf-8 -*-
"""小数で返る番号の見比べ: 機械の読み「4000.0」と製品の「4000」は同じ値。違う値は同じにしない。ビットと文字は文字のまま。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nd287_app import fanuc_param as F                        # noqa: E402


def row(no, v, ax="A4"):
    return f"N{int(no):05d}{ax}P{v}\n"


class TestDecimalDiff(unittest.TestCase):
    def d(self, a, b):
        return F.diff(row(1420, a), row(1420, b))

    def test_same_number_is_not_a_difference(self):
        self.assertEqual(self.d("4000.0", "4000"), [])
        self.assertEqual(self.d("4000", "4000.000"), [])
        self.assertEqual(self.d("-0.5", "-0.50"), [])

    def test_different_numbers_stay_different(self):
        self.assertEqual(len(self.d("4000.0", "4001")), 1)
        self.assertEqual(len(self.d("4000.5", "4000")), 1)
        self.assertEqual(len(self.d("20000.0", "4000")), 1)

    def test_integers_without_a_point_stay_text_compare(self):
        self.assertEqual(len(self.d("2000", "2001")), 1)
        self.assertEqual(self.d("2000", "2000"), [])

    def test_bits_and_text_are_not_numbers(self):
        self.assertEqual(len(F.diff(row(1815, "00100010"), row(1815, "00100000"))), 1)
        self.assertEqual(len(F.diff(row(2000, "00010010"), row(2000, "00000010"))), 1)
        self.assertEqual(len(self.d("abc", "4000.0")), 1)

    def test_missing_side_is_a_difference(self):
        self.assertEqual(len(F.diff(row(1420, "4000.0"), "")), 1)


if __name__ == "__main__":
    unittest.main()
