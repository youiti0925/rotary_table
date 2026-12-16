"""通し測定のプログラムと進行（偽の CARTO・偽の機械）。"""
import unittest

from nd287_app import carto_flow as F
from nd287_app import carto_nc as N
from nd287_app import carto_run as R

SHORT = [R.wheel(120), R.worm(2.5, 2), R.repeat(points=1)]


class TestProgram(unittest.TestCase):
    def positions(self, lines):
        pos, shots = 0.0, []
        for line in lines:
            if line.startswith("G00A"):
                pos = round(pos + float(line[4:]), 4)
            if line == "G04X5.":
                shots.append(pos)
        return shots, pos

    def test_short_program_as_run_on_machine_27(self):
        lines, shots = N.build(SHORT, number=7920)
        got, end = self.positions(lines)
        self.assertEqual(shots, 28)
        self.assertEqual(got, [0, 120, 240, 360, 360, 240, 120, 0, 0, 1.25, 2.5, 2.5, 1.25, 0] + [0] * 14)
        self.assertEqual(end, 0)
        self.assertEqual(lines.count("G04X120."), 2)
        self.assertIn("G00A-4.", lines)
        self.assertIn("G00A1.25", lines)
        self.assertTrue(N.nc_bytes(lines).startswith(b"%\n\r\rO7920(CARTO MEASURE)\n\r\r"))

    def test_pendulum_four_points(self):
        lines, shots = N.build([R.repeat()], number=7922)
        got, end = self.positions(lines)
        self.assertEqual(shots, 56)
        self.assertEqual([got.count(p) for p in (0, 90, 180, 270)], [14] * 4)
        self.assertEqual(end, 270)


class FakeMachine:
    def __init__(self, states):
        self.states, self.t = list(states), 0.0

    def call(self, cmd):
        s = self.states.pop(0) if len(self.states) > 1 else self.states[0]
        return {"text": {"run": s[0], "motion": s[1], "alarm": "なし", "emergency": "なし"}}

    def clock(self):
        return self.t

    def sleep(self, sec):
        self.t += sec


def watch_of(states):
    m = FakeMachine(states)
    return F.MachineWatch(m, clock=m.clock, sleep=m.sleep)


class TestFlow(unittest.TestCase):
    def test_short_dwells_are_not_a_switch(self):
        states = ([("運転中", "ドウェル")] * 10 + [("運転中", "移動中")]) * 3 + [("リセット", "なし")]
        self.assertEqual(watch_of(states).wait(), "end")

    def test_long_dwell_is_a_switch(self):
        self.assertEqual(watch_of([("運転中", "ドウェル")] * 40).wait(), "switch")

    def test_saves_each_section(self):
        log = []

        class Cap:
            def __getattr__(self, name):
                return lambda *a, **k: log.append((name,) + a)

        states = ([("運転中", "ドウェル")] * 25 + [("運転中", "移動中")]) * 2 + [("運転中", "移動中"), ("リセット", "なし")]
        saved = F.run_all(Cap(), watch_of(states), SHORT, ["A", "B", "C"])
        self.assertEqual(saved, ["A", "B", "C"])
        self.assertEqual([x[1] for x in log if x[0] == "save"], ["A", "B", "C"])


if __name__ == "__main__":
    unittest.main()


class TestDialog(unittest.TestCase):
    def test_remeasure_starts_from_chosen_section(self):
        from PySide6 import QtWidgets
        from nd287_app.carto_dialog import CartoRunDialog
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        d = CartoRunDialog(None, {}, "M", "1")
        full = d.program()[1]
        d.c_from.setCurrentIndex(2)
        self.assertEqual(d.program()[1], 56)              # 再現性だけ
        self.assertGreater(full, 56)
        d.close()
