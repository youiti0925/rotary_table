# -*- coding: utf-8 -*-
"""書く窓: 選んだ号機の軸の容量と、つないだ機械の軸の容量（控えの 2165）が違えば書かせない（2026-12-25 27号機）。"""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from nd287_app import controllers, focas_ops, nc_param          # noqa: E402

RAW_27 = "%\nN02165A1P25A2P45A3P45A4P85\n%\n"                    # 27号機: X20A・Y40A・Z40A・A80A


def unit(no):
    return next(c for c in controllers.load_controllers(str(REPO / "マスタ" / "制御装置マスタ.csv")) if str(c.unit) == no)


class Guard(unittest.TestCase):
    def test_other_unit_axis_is_stopped(self):
        """35号機のZ軸（20A）を選んだまま、27号機（Zは40A）につないだ: 止める。"""
        msg = focas_ops.axis_cap_mismatch(RAW_27, unit("35"), [3], nc_param.axis_name)
        self.assertIn("35号機", msg)
        self.assertIn("Z軸は、選んだ号機では 20A、つないだ機械では 40A", msg)

    def test_same_unit_passes(self):
        self.assertEqual(focas_ops.axis_cap_mismatch(RAW_27, unit("27"), [1], nc_param.axis_name), "")

    def test_axis_not_on_machine(self):
        """35号機のC軸（6番目）を選んだまま、4軸の機械につないだ: 止める。"""
        self.assertIn("つないだ機械にありません", focas_ops.axis_cap_mismatch(RAW_27, unit("35"), [6], nc_param.axis_name))

    def test_unknown_value_does_not_stop(self):
        """2165 から容量が分からない時・号機が分からない時は、比べられないので止めない。"""
        self.assertEqual(focas_ops.axis_cap_mismatch("%\nN02165A1P999\n%\n", unit("27"), [1], nc_param.axis_name), "")
        self.assertEqual(focas_ops.axis_cap_mismatch(RAW_27, None, [1], nc_param.axis_name), "")


if __name__ == "__main__":
    unittest.main()
