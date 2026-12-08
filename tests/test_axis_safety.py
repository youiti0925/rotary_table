# -*- coding: utf-8 -*-
"""2軸テーブルで測らない軸を動かすとケガになる（2026-12-05 利用者）。
機械に書く前に、プログラムで動かさない軸が操作盤で外れているかを読んで、外れていなければ止めて人に確かめてもらう。"""
import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

from nd287_app import easy_flow as E, fanuc, gui  # noqa: E402
from nd287_app.fanuc import FanucConfig  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def tilt_program(axis="X"):
    return fanuc.generate(FanucConfig(axis=axis), rotary=False, wheel_pitch=6.0, wheel_start=-180.0,
                          wheel_end=180.0, worm_pitch=0.6, worm_range=6.0, include_repeat=False)


class TestProgramAxes(unittest.TestCase):
    def test_measurement_program_moves_only_its_axis(self):
        # G04 X…（ドゥエル）は軸の動きに数えない
        self.assertEqual(E.program_axes(tilt_program("X")), ["X"])
        self.assertEqual(E.program_axes(tilt_program("Y").encode("ascii")), ["Y"])
        self.assertEqual(E.program_axes("O1(X AXIS)\nG04 X1.0\nG91 G00 A-30.\nM30"), ["A"])

    def test_axes_left_on(self):
        # 29号機: X だけ有効（G0124=14）で X を測る → 残っている軸なし
        det = E.detached_axes(["X", "Y", "Z", "A"], 14, 14)
        self.assertEqual(E.axes_left_on(["X", "Y", "Z", "A"], det, ["X"]), [])
        # 傾斜X・回転Y の 2 軸で、Y を外し忘れた
        det = E.detached_axes(["X", "Y", "Z", "A"], 12, 12)
        self.assertEqual(E.axes_left_on(["X", "Y", "Z", "A"], det, ["X"]), ["Y"])
        self.assertIsNone(E.axes_left_on(["X", "Y"], None, ["X"]))


class FakeClient:
    def __init__(self, g, f):
        self.g, self.f = g, f

    def call(self, cmd, args=None):
        if cmd == "pmc_read":
            return {"bytes": [self.g if args["area"] == "G" else self.f]}
        raise RuntimeError(cmd)


class TestDialog(unittest.TestCase):
    def make(self, detached):
        d = gui.FocasProgramSendDialog(None, {}, fanuc.nc_bytes(tilt_program("X"), fanuc.DEFAULT_EOB),
                                       fanuc.DEFAULT_EOB)
        d._ident = {"axis_names": ["X", "Y", "Z", "A"]}
        d._detached = detached
        return d

    def test_reads_detach_bits(self):
        self.assertEqual(gui._focas_read_detached(FakeClient(14, 14), {"axis_names": ["X", "Y", "Z", "A"]}),
                         ["Y", "Z", "A"])
        self.assertIsNone(gui._focas_read_detached(FakeClient(0, 0), {}))

    def test_other_axes_off_passes_without_asking(self):
        d = self.make(["Y", "Z", "A"])
        with mock.patch.object(QtWidgets.QMessageBox, "exec") as ex:
            self.assertTrue(d._axis_safety_ok())
            ex.assert_not_called()

    def test_confirm_text_shows_the_axis_state(self):
        self.assertIn("取り外されています", self.make(["Y", "Z", "A"]).axis_safety_html())
        self.assertIn("Y軸 が取り外されていません", self.make(["Z", "A"]).axis_safety_html())
        self.assertIn("目で確かめて", self.make(None).axis_safety_html())

    def test_other_axis_on_stops_and_does_not_write(self):
        d = self.make(["Z", "A"])
        d._wizard = True                         # 「送る」1回の形は確認の窓が無いので、ここで止める
        self.assertEqual(d.axes_left_on(), ["Y"])
        shown = {}

        def fake_exec(box):
            shown["text"] = box.text()
            return 0
        with mock.patch.object(QtWidgets.QMessageBox, "exec", fake_exec):
            with mock.patch.object(d, "_write") as w:
                d._checked({"reasons": []})
                w.assert_not_called()
        self.assertIn("Y軸 が取り外されていません", shown["text"])
        self.assertIn("やめました", d.txt_result.toPlainText())

    def test_unread_machine_asks_the_person(self):
        d = self.make(None)
        with mock.patch.object(QtWidgets.QMessageBox, "exec", lambda box: 0):
            self.assertFalse(d._axis_safety_ok())        # 何も押さない＝やめる
        self.assertTrue(d._axis_safety_ok(ask_unread=False))   # 「送る」1回の形は、手順の写真で確かめ済み


if __name__ == "__main__":
    unittest.main()
