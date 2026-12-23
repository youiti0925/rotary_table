# -*- coding: utf-8 -*-
"""仮モーターの軸選び（2026-12-23 23号機: X に αiF2/5000(255) を付けたのに、2020=255 のまま残っていた Y を選んだ）。
決まり: 2020 が一致するだけで軸を決めない／取り外されている軸は同容量の中で後回し／同容量が残れば理由を出す。"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nd287_app import easy_machine_in as M, machine_decide, wizard_probe as P      # noqa: E402

# 23号機の実測: X は 2020=265・20A、Y は 2020=255・20A（前に付いていたモーターの番号が残っている）
PROBE = {"axis_names": ["X", "Y", "Z", "A"], "detached": ["Y", "Z", "A"],
         "axes": {1: {"motor_id": "265", "amr": "25"}, 2: {"motor_id": "255", "amr": "25"},
                  3: {"motor_id": "273", "amr": "45"}, 4: {"motor_id": "272", "amr": "45"}}}
TEMP = {"no": "255", "cap": "20A", "voltage": "200V", "model": "αiF2/5000"}
PROD = [{"kind": "傾斜", "cap": "20A", "voltage": "200V", "motor_id": "255", "values": {}}]


class T(unittest.TestCase):
    def test_choose_axes_temp_ignores_2020(self):
        probe = dict(PROBE, detached=None)
        r = machine_decide.choose_axes([{"cap": "20A", "voltage": "200V", "motor_id": "255", "temp": True}], probe, "200V")[0]
        self.assertEqual(r["axis"], "X")
        self.assertIn("同じ容量の軸が2つ", r["why"])
        self.assertEqual(r["alternatives"], ["X", "Y"])

    def test_product_motor_still_uses_2020(self):             # 製品のモーターなら今までどおり 2020 で絞る
        probe = dict(PROBE, detached=None)
        r = machine_decide.choose_axes([{"cap": "20A", "voltage": "200V", "motor_id": "255"}], probe, "200V")[0]
        self.assertEqual(r["axis"], "Y")

    def test_detached_axis_is_not_chosen(self):
        probe = dict(PROBE, detached=["X"])                    # X が取り外し → 同容量の取り付いている Y
        r = machine_decide.choose_axes([{"cap": "20A", "voltage": "200V", "motor_id": "255", "temp": True}], probe, "200V")[0]
        self.assertEqual(r["axis"], "Y")
        self.assertIn("取り外されている軸", r["why"])
        r = machine_decide.choose_axes([{"cap": "20A", "voltage": "200V", "motor_id": "255", "temp": True}], PROBE, "200V")[0]
        self.assertEqual(r["axis"], "X")                       # Y が取り外し・X が有効

    def test_decide_rows_said_temp(self):
        rows = M.decide_rows(PROD, PROBE, None, motors=[TEMP])
        r = rows[0]
        self.assertEqual((r["axis"], r["motor"]), ("X", "temp"))
        self.assertTrue(r["said_temp"])

    def test_decide_rows_no_2020_pick_when_capacity_unknown(self):
        probe = {"axis_names": ["X", "Y"], "detached": None,
                 "axes": {1: {"motor_id": "265", "amr": ""}, 2: {"motor_id": "255", "amr": ""}}}
        r = M.decide_rows(PROD, probe, None, motors=[dict(TEMP, cap="")])[0]
        self.assertEqual(r["axis"], "")                         # 2020 が同じ Y を勝手に選ばず、人に選んでもらう

    def test_prefer_attached(self):
        self.assertEqual(P.prefer_attached([1, 2], PROBE), ([1], ["Y"]))
        self.assertEqual(P.prefer_attached([2], PROBE), ([2], []))                      # 1つだけなら触らない
        self.assertEqual(P.prefer_attached([2, 3], PROBE), ([2, 3], []))                # 全部取り外しなら絞らない
        self.assertEqual(P.prefer_attached([1, 2], dict(PROBE, detached=None)), ([1, 2], []))

    def test_read_detached(self):
        class C:
            def call(self, name, a=None):
                return {"bytes": [0b0110 if a["area"] == "G" else 0]}
        self.assertEqual(P.read_detached(C(), ["X", "Y", "Z", "A"]), ["Y", "Z"])
        self.assertIsNone(P.read_detached(C(), []))


if __name__ == "__main__":
    unittest.main()
