# -*- coding: utf-8 -*-
"""操作盤の軸取り外しのスイッチ（PMC G0124・F0110）を読んで、はじめてモードの手順に出す（2026-12-05 29号機）。"""
import unittest

from nd287_app import easy_flow as E


class TestDetach(unittest.TestCase):
    def test_bits_become_axis_letters(self):
        # 29号機: G0124=7・F0110=7 → X・Y・Z が取り外し中
        self.assertEqual(E.detached_axes(["X", "Y", "Z", "A"], 7, 7), ["X", "Y", "Z"])
        self.assertEqual(E.detached_axes(["X", "Y", "Z", "A"], 0, 0), [])
        self.assertEqual(E.detached_axes(["X", "Y", "Z", "A"], 1, 0), ["X"])      # 指令だけ（途中）も外れている扱い

    def test_status_line_for_the_axes_the_app_chose(self):
        self.assertIn("まだ取り外し中", E.detach_status_line([("傾斜", "X")], ["X", "Y", "Z"]))
        self.assertIn("有効になっています", E.detach_status_line([("傾斜", "X")], ["Y", "Z"]))
        self.assertEqual(E.detach_status_line([("傾斜", "X")], None), "")          # 読めない機械は写真のまま
        self.assertIn("ありません", E.detach_status_line([], []))

    def test_machine_state_keeps_unread_as_none(self):
        self.assertIsNone(E.machine_state({"values": {"emergency": 1}}, [], online=True)["detached"])
        self.assertEqual(E.machine_state({"values": {}}, [], online=True, detached=["x"])["detached"], ["X"])


if __name__ == "__main__":
    unittest.main()
