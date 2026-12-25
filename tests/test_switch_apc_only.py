# -*- coding: utf-8 -*-
"""フル→セミの切替: 機械の 1815 が、用意した切替前と #5(APC) だけ違う時（#1 は合っている）は、止めずに今の値を元の値にして書ける。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nd287_app import easy_switch as ES      # noqa: E402


def bk(v1815, v1821="45000"):
    raw = f"N01815Q1A1P{v1815}A2P00000000 \nN01821Q1A1P{v1821}A2P0 \n%"
    return {"ident": {"cnc_id": "X"}, "raw": raw}


REC = {"cnc_id": "X", "axis_no": 1, "stage": "full",
       "values": {"full": {"1815": "00100010", "1821": "45000"}, "semi": {"1815": "00100000", "1821": "2000"}}}


class T(unittest.TestCase):
    def test_apc_only_difference_is_accepted_and_machine_value_becomes_the_from_value(self):
        b = bk("00000010")
        r = ES.check_from(b, REC, "semi")
        self.assertEqual(r, [], r)
        t = ES.targets_now(b, REC, "semi")
        self.assertEqual(t[1815]["from"], "00000010")
        self.assertEqual(t[1815]["to"], "00100000")

    def test_normal_case_unchanged(self):
        b = bk("00100010")
        self.assertEqual(ES.check_from(b, REC, "semi"), [])
        self.assertEqual(ES.targets_now(b, REC, "semi")[1815]["from"], "00100010")

    def test_other_bits_still_stop(self):
        for v in ("00000011", "00100011", "00100110"):       # #1 が違う／ほかのビットが違う
            self.assertTrue(ES.check_from(bk(v), REC, "semi") not in ([], ["already"], ["partial"]), v)

    def test_off_forces_bit5_zero_on_an_old_record(self):
        b = bk("00100010")
        self.assertEqual(ES.targets_now(b, REC, "semi", off=True)[1815]["to"], "00000000")
        self.assertEqual(ES.targets_now(b, REC, "semi", off=False)[1815]["to"], "00100000")

    def test_already_switched_with_bit5_zero_is_already(self):
        self.assertEqual(ES.check_from(bk("00000000", "2000"), REC, "semi"), ["already"])

    def test_other_machine_still_stops(self):
        b = bk("00000010")
        b["ident"]["cnc_id"] = "Y"
        self.assertNotEqual(ES.check_from(b, REC, "semi"), [])


if __name__ == "__main__":
    unittest.main()
