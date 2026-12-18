# -*- coding: utf-8 -*-
import unittest

from nd287_app.focas_ops import apz_dropped


class TestApzDropped(unittest.TestCase):
    def test_full_to_semi_on_machine35(self):
        self.assertTrue(apz_dropped(1815, "00110010", "00110000", "00100000"))

    def test_other_differences_stay_mismatch(self):
        self.assertFalse(apz_dropped(1815, "00110010", "00110000", "00110010"))   # 書けていない
        self.assertFalse(apz_dropped(1815, "00110010", "00110000", "00000000"))   # 他のビットも違う
        self.assertFalse(apz_dropped(1815, "00110000", "00110000", "00100000"))   # 検出器を変えていない
        self.assertFalse(apz_dropped(2000, "00011010", "00001010", "00000000"))   # 別の番号


if __name__ == "__main__":
    unittest.main()
