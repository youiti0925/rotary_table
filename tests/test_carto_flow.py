"""通し測定のプログラムと進行（偽の CARTO・偽の機械）。"""
import re
import unittest
from dataclasses import replace
from unittest import mock

from nd287_app import carto_flow as F
from nd287_app import carto_nc as N
from nd287_app import carto_run as R

SHORT = [R.wheel(120), R.worm(2.5, 2), R.repeat(points=1)]


class TestTiltProgram(unittest.TestCase):
    def test_tilt_goes_to_each_start_in_machine_coordinates_and_returns(self):
        sections = [R.tilt_wheel(-110, 110, 10), R.worm(5, 10), R.tilt_repeat(-110, 110, 5, 7)]
        lines, shots = N.build(sections, number=7920, axis="B", home=0.0)
        pos, got = None, []
        for line in lines:
            if line.startswith("G90G53G01B"):
                pos = float(line[10:].split("F")[0])
            elif line.startswith("G01B"):
                pos = round(pos + float(line[4:].split("F")[0]), 4)
            if line in ("G04X4.", "G04X6."):              # 測定点の停止（30°以上動いた後は6秒）
                got.append(pos)
        self.assertEqual(shots, 46 + 22 + 70)
        self.assertEqual(len(got), shots)
        self.assertEqual(got[:23], list(range(-110, 111, 10)))
        self.assertEqual(sorted(set(got[-70:])), [-110, -55, 0, 55, 110])
        self.assertEqual((min(got), max(got), pos), (-110, 110, 0))
        self.assertLessEqual(max(len(x) for x in lines), 24)
        self.assertFalse([x for x in lines if "G00" in x], "傾斜は早送りを使わない")

    def test_tilt_swings_at_zero_then_enters_from_before_the_start_angle(self):
        lines, _ = N.build([R.tilt_wheel(-110, 110, 10)], number=7920, axis="B", home=0.0)
        self.assertEqual(lines[:21], [
            "%", "O7920(CARTO MEASURE)", "G94", "G91",
            "G90G53G01B0.F1000.", "G91",
            "G01B-10.F1000.", "G04X1.", "G01B10.F1000.", "G04X1.", "M00",
            "G90G53G01B-120.F1000.", "G91", "G90G53G01B-110.F1000.", "G91", "G04X1.", "M00",
            "G90G53G01B-110.F1000.", "G91", "G04X1.", "G01B-4.F1000."])


class TestTiltCartoForm(unittest.TestCase):
    def run_lines(self, lines):
        pos, rel, got = 0.0, False, []
        for line in lines:
            if line == "G91":
                rel = True
            elif line.startswith("G90"):
                rel = False
            if "G01B" in line:
                v = float(line.split("G01B")[1].split("F")[0])
                pos = round(pos + v, 4) if rel else v
            if line == "G04X3.5":
                got.append(pos)
        return got, pos

    def test_goes_slowly_to_start_stops_then_measures(self):
        lines, shots = N.build_tilt([R.tilt_wheel(-110, 110, 10)], number=7930)
        self.assertEqual(lines[:9], ["%", "O7930(CARTO MEASURE)", "G90G94G01B-110.F216.", "M00", "G91",
                                     "G01B-4.F600.", "G04X0.5", "G01B4.F600.", "G04X3.5"])
        got, end = self.run_lines(lines)
        self.assertEqual(shots, 46)
        self.assertEqual(got, list(range(-110, 111, 10)) + list(range(110, -111, -10)))
        self.assertEqual(end, -110)
        self.assertEqual(lines.count("M00"), 1)
        self.assertFalse([x for x in lines if "G00" in x or "G53" in x])
        self.assertLessEqual(max(len(x) for x in lines), 24)

    def test_repeat_and_both_sections(self):
        rep = R.tilt_repeat(-110, 110, 5, 7)
        lines, shots = N.build_tilt([rep], number=7931)
        got, _ = self.run_lines(lines)
        self.assertEqual(shots, 70)
        self.assertEqual(sorted(set(got)), [-110, -55, 0, 55, 110])
        both, shots = N.build_tilt([R.tilt_wheel(-110, 110, 10), rep], number=7930)
        self.assertEqual(shots, 46 + 70)
        self.assertEqual(both.count("G04X150."), 1)
        self.assertEqual(both.count("M00"), 1)
        self.assertEqual(self.run_lines(both)[0][-70:], got)


    def test_no_move_when_already_at_the_start(self):
        wheel, rep = R.tilt_wheel(-110, 110, 10), R.tilt_repeat(-110, 110, 5, 7)
        both, _ = N.build_tilt([wheel, rep], number=7930)
        self.assertEqual(sum(x.startswith("G90G94G01") for x in both), 1)
        lines, _ = N.build_tilt([rep], number=7931, start_at=-110.0)
        self.assertEqual(lines[2:5], ["G94", "M00", "G91"])
        self.assertEqual(self.run_lines(N.build_tilt([rep], number=7931)[0])[1], 110)


    def test_last_program_returns_to_zero(self):
        lines, shots = N.build_tilt([R.tilt_repeat(-110, 110, 5, 7)], number=7941, return_to=0.0)
        self.assertEqual(lines[-4:], ["G90G01B0.F216.", "G90", "M30", "%"])
        self.assertEqual(self.run_lines(lines)[1], 0)
        self.assertEqual(shots, 70)


class TestProgram(unittest.TestCase):
    def positions(self, lines):
        pos, shots = 0.0, []
        for line in lines:
            if line.startswith("G00A"):
                pos = round(pos + float(line[4:]), 4)
            if line in ("G04X4.", "G04X6."):              # 測定点の停止（30°以上動いた後は6秒）
                shots.append(pos)
        return shots, pos

    def test_short_program_as_run_on_machine_27(self):
        lines, shots = N.build(SHORT, number=7920)
        got, end = self.positions(lines)
        self.assertEqual(shots, 28)
        self.assertEqual(got, [0, 120, 240, 360, 360, 240, 120, 0, 0, 1.25, 2.5, 2.5, 1.25, 0] + [0] * 14)
        self.assertEqual(end, 0)
        self.assertEqual(lines.count("G04X150."), 2)
        self.assertIn("G00A-4.", lines)
        self.assertIn("G00A1.25", lines)
        self.assertTrue(N.nc_bytes(lines).startswith(b"%\n\r\rO7920(CARTO MEASURE)\n\r\r"))

    def test_pendulum_four_points(self):
        lines, shots = N.build([R.repeat()], number=7922)
        got, end = self.positions(lines)
        self.assertEqual(shots, 56)
        self.assertEqual([got.count(p) for p in (0, 90, 180, 270)], [14] * 4)
        self.assertEqual(end, 0)      # 最後は 0° へ戻って終わる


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

    def test_dwells_in_different_blocks_are_not_a_switch(self):
        """短い移動は読めず「ドウェル」が続いて見えても、ブロックが進んでいれば切り替えにしない。"""
        m = FakeMachine([])
        n = [0]

        def call(cmd):
            n[0] += 1
            run = "運転中" if n[0] < 200 else "リセット"
            return {"text": {"run": run, "motion": "ドウェル", "alarm": "なし", "emergency": "なし"},
                    "blk": n[0] // 8}

        m.call = call
        self.assertEqual(F.MachineWatch(m, clock=m.clock, sleep=m.sleep).wait(), "end")

    def test_long_dwell_is_a_switch(self):
        self.assertEqual(watch_of([("運転中", "移動中")] + [("運転中", "ドウェル")] * 40).wait(), "switch")

    def test_wait_already_at_start_angle_is_not_a_switch(self):
        """見張りを始めた時にもう開始角で待っている（1本のプログラムを先に起動した通し）。その長い待ちは切り替えではない
        （2026-12-21 18号機: -40° の待ちを切り替えと読んで、1点も取らずに止まった）。"""
        start_wait = [("運転中", "ドウェル")] * 60
        points = ([("運転中", "移動中")] + [("運転中", "ドウェル")] * 5) * 3
        self.assertEqual(watch_of(start_wait + points + [("リセット", "なし")]).wait(), "end")

    def test_saves_each_section(self):
        log = []

        class Cap:
            def __getattr__(self, name):
                return lambda *a, **k: log.append((name,) + a)

        # 切り替えの停止は、保存と次の条件入れのあいだも続いている（2026-12-16 実機）
        move, stop = [("運転中", "移動中")], [("運転中", "ドウェル")] * 25
        states = move + stop + stop + move + stop + stop + move + [("リセット", "なし")]
        saved = F.run_all(Cap(), watch_of(states), SHORT, ["A", "B", "C"])
        self.assertEqual(saved, ["A", "B", "C"])
        self.assertEqual([x[1] for x in log if x[0] == "save"], ["A", "B", "C"])


class TestLauncher(unittest.TestCase):
    """アプリからの起動: 傾斜（M00 で止まった続き）はプログラムを呼び直さない。"""

    def calls(self, paused):
        from nd287_app import experiment_ops as E
        from nd287_app.carto_dialog import launcher
        got = []
        with mock.patch.object(E, "select_program", lambda c, n: got.append(("select", n)) or (True, "")), \
                mock.patch.object(E, "cycle_start", lambda c, resume_program=None, expect_program=None, **kw: got.append(("start",) if resume_program is None else ("start", resume_program)) or (True, "")):
            self.assertTrue(launcher(None, 7930, paused)()[0])
        return got

    def test_paused_program_is_only_started(self):
        self.assertEqual(self.calls(True), [("start", 7930)])
        self.assertEqual(self.calls(False), [("select", 7930), ("start",)])


if __name__ == "__main__":
    unittest.main()


class TestAlarmAfterDone(unittest.TestCase):
    def run_one(self, state):
        log = []

        class Cap:
            def status(self):
                return {"state": state}

            def __getattr__(self, name):
                return lambda *a, **k: log.append(name)

        class Watch:
            def wait(self, **kw):
                raise F.CartoError("machine", "機械がアラームか非常停止です")

        try:
            saved = F.run_all(Cap(), Watch(), SHORT[:1], ["A"])
        except F.CartoError:
            saved = None
        return saved, log

    def test_finished_result_is_saved(self):
        saved, log = self.run_one("テストを完了しました")
        self.assertEqual(saved, ["A"])
        self.assertIn("save", log)
        self.assertNotIn("abort", log)

    def test_unfinished_result_is_not_saved(self):
        saved, log = self.run_one("トリガー中")
        self.assertIsNone(saved)
        self.assertNotIn("save", log)
        self.assertIn("abort", log)


class TestNoPoints(unittest.TestCase):
    def run_with(self, tables):
        """2026-12-16: 0.002°刻みは 1 点も取れず、最後まで動いてから失敗と出る。"""
        said, tables = [], list(tables)

        class Cap:
            def __getattr__(self, name):
                return lambda *a, **k: None

            def table(self):
                return tables.pop(0)

        move = [("運転中", "移動中")]
        approach, point = [("運転中", "ドウェル")] * 2, [("運転中", "ドウェル")] * 10
        states = approach + (move + point) * 4 + [("リセット", "なし")]
        F.run_all(Cap(), watch_of(states), SHORT[:1], ["A"], say=said.append)
        return [t for t in said if "点が入っていない" in t]

    def test_warns_once_when_table_does_not_change(self):
        self.assertEqual(len(self.run_with([("0", "--"), ("0", "--")])), 1)

    def test_quiet_when_values_appear(self):
        self.assertEqual(self.run_with([("0", "--"), ("0", "1.2")]), [])


class TestReadFromScreen(unittest.TestCase):
    """2026-12-16: 0.002°刻みは帰りが取れないので、停止中の画面の角度を読む。"""

    def test_parse(self):
        from nd287_app.carto_read import parse_angle
        self.assertEqual(parse_angle("2.50464°"), 2.50464)
        self.assertEqual(parse_angle("-2.24728°"), -2.24728)
        self.assertIsNone(parse_angle("-.-----°"))

    def test_tolerance_floor(self):
        self.assertEqual(R.worm(0.02, 10).tolerance, 0.001)
        self.assertEqual(R.worm(2.5, 10).tolerance, 0.05)

    def test_unsteady_display_stops_with_reason(self):
        from nd287_app import carto_read as Q
        t, n = [0.0], [0]

        class Client:
            def call(self, cmd):
                n[0] += 1
                return {"blk": n[0] // 30, "text": {"run": "運転中", "motion": "ドウェル", "alarm": "なし", "emergency": "なし"}}

        with self.assertRaisesRegex(R.CartoError, "落ち着かず"):
            Q.read_stops(Client(), lambda: n[0] * 0.01, 4, clock=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s))

    def test_reads_each_stop_and_keeps_lost_motion(self):
        import math
        import tempfile
        from pathlib import Path
        from nd287_app import carto_import as I
        from nd287_app import carto_read as Q
        c = R.worm(0.006, 3)
        lines, shots = N.build_read(c, number=7921)
        self.assertEqual((shots, lines.count("G04X7."), lines.count("G00A0.002")), (8, 8, 3))
        angles = [10.0, 10.002, 10.004, 10.006, 10.0075, 10.0055, 10.0035, 10.0015]   # 帰りは 0.0015° 残る
        t, states = [0.0], []
        for blk, a in enumerate(angles):
            states += [(blk, "ドウェル", a)] * 30 + [(blk, "移動中", a)]
        now = [None]

        class Client:
            def call(self, cmd):
                now[0] = states.pop(0)
                return {"blk": now[0][0], "text": {"run": "運転中", "motion": now[0][1], "alarm": "なし", "emergency": "なし"}}

        values = Q.read_stops(Client(), lambda: now[0][2], shots, clock=lambda: t[0],
                              sleep=lambda s: t.__setitem__(0, t[0] + s))
        self.assertEqual(values, angles)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "M_1_ウォーム.rta"
            p.write_text(Q.to_rta(c, values), encoding="utf-8")
            data = I.read_rta(p)["series"]
        self.assertAlmostEqual((data["cw"][1][0] - 0.0) * 3600, 0.0, places=3)
        ccw = dict(zip(*data["ccw"]))
        self.assertAlmostEqual((ccw[0.0] - 0.0) * 3600, 0.0015 * 3600, places=3)


class TestSingleRepeat(unittest.TestCase):
    def test_one_position_splits_cw_and_ccw_by_run(self):
        """2026-12-16: 0°だけの再現性で、行きと帰りが全部 CCW になり 18.78″ と出た。"""
        import tempfile
        from pathlib import Path
        from nd287_app import carto_import as I
        rows = "\n".join(f"{r} 1 {0.085 if r % 2 == 0 else -0.001}" for r in range(1, 15))
        text = ("HEADER::\nFile type: RTA\nOwner: Angle\nTARGET DATA::\nTarget-count: 1\nTargets:\n0.0\n\n"
                f"DEVIATIONS::\nRun Target Data:\n{rows}\n")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "M_1_再現性.rta"
            p.write_text(text, encoding="utf-8")
            values = I.read_rta(p)["repeat"]
        self.assertEqual({k: len(v) for k, v in values.items()}, {("cw", 0): 7, ("ccw", 0): 7})


class TestLoadSingleRepeat(unittest.TestCase):
    def test_screen_shows_one_block(self):
        """2026-12-16: 0°だけの再現性を取り込むと「2箇所・終了270°」と出た。"""
        import copy
        import tempfile
        from pathlib import Path
        from PySide6 import QtCore, QtWidgets
        from nd287_app import gui
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        rows = "\n".join(f"{r} 1 {0.085 if r % 2 == 0 else -0.001}" for r in range(1, 15))
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            st = copy.deepcopy(DEFAULTS)
            st.update(focas_auto_find=False, save_root=str(t / "s"), bs_save_root="", webapp_sync_enabled=False,
                      user_rotary_csv=str(t / "r.csv"), user_tilt_csv=str(t / "t.csv"),
                      user_rotary_repeat_csv=str(t / "rr.csv"), user_tilt_repeat_csv=str(t / "tr.csv"))
            p = t / "M_1_再現性.rta"
            p.write_text("HEADER::\nFile type: RTA\nOwner: Angle\nTARGET DATA::\nTarget-count: 1\nTargets:\n0.0\n\n"
                         f"DEVIATIONS::\nRun Target Data:\n{rows}\n", encoding="utf-8")
            w = gui.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
            try:
                w.load_carto([str(p)])
                self.assertEqual((w.e_blocks.value(), w.e_repeats.value(), w.e_rend.value()), (1, 7, 0.0))
                self.assertEqual(w.repeat_blocks(), [0.0])
            finally:
                w.close()
                w.deleteLater()
                app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)


class TestReadBack(unittest.TestCase):
    def test_compares_numbers_and_rejects_empty(self):
        from nd287_app.carto_uia import same_value
        self.assertTrue(same_value("0.02", "0.02000"))
        self.assertTrue(same_value("360", "360°"))
        self.assertTrue(same_value("M_1_ウォーム", "M_1_ウォーム"))
        self.assertFalse(same_value("0.02", ""))
        self.assertFalse(same_value("0.02", "0.5"))


class TestSendMessage(unittest.TestCase):
    def test_selected_program_refused_tells_what_to_do(self):
        """2026-12-16: 呼び出し中の O7920 の入れ替えを断られ、長い生の結果が出た。"""
        from nd287_app.carto_dialog import send_message
        r = {"ok": False, "items": [{"existed": True, "note": "書けませんでした: … 戻り値 13 EW_REJECT"}]}
        self.assertIn("7921", send_message(r, 7920))
        self.assertIn("呼び出している", send_message(r, 7920))


    def test_capture_puts_hand_set_tolerance_and_stability(self):
        put = []

        class Probe(R.Capture):
            def __init__(self):
                pass

            def tab(self, node):
                pass

            def _need(self, *a, **k):
                return type("E", (), {"rect": lambda self: (100, 0, 200, 20)})()

            def _put(self, label, value, x):
                put.append((label, value, x))

        c = Probe()
        c.settle = 0.5
        c.set_tolerance(replace(R.worm(2.5, 10), fixed_tolerance=0.02, stability=0.002))
        self.assertEqual(put, [("公差", "0.02", 150), ("安定時間", "0.5", 150), ("安定範囲", "0.002", 150)])


class TestLaunch(unittest.TestCase):
    def test_uses_open_window_or_starts_from_its_own_folder(self):
        from nd287_app import carto_app as A
        started, opened = [], []

        class Win:
            def elements(self):
                return [1]

        already = Win()
        self.assertIs(A.launch(A.CAPTURE_TITLE, find=lambda t: already, start=started.append), already)
        self.assertEqual(started, [])
        w = A.launch(A.CAPTURE_TITLE, sleep=lambda s: None, start=started.append,
                     find=lambda t: opened[0] if started and opened else (opened.append(Win()) if started else None))
        self.assertIsNotNone(w)
        self.assertEqual(started[0].name, "Capture.exe")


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


    def test_main_tilt_conditions_fill_the_dialog(self):
        """RT-283,F: 主画面の傾斜 -40〜130°・5°刻み・5箇所×7回 を窓に入れると、その範囲のプログラムになる。"""
        from PySide6 import QtWidgets
        from nd287_app.carto_dialog import CartoRunDialog
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        d = CartoRunDialog(None, {}, "RT-283,F", "18")
        d.apply_tilt_conditions(-40, 130, 5, 5, 7)
        d.set_stage("セミクロ", True)
        d.e_axis.setText("B")
        first, worm, rep = d.sections()
        self.assertEqual((first.first, first.last, first.interval, first.targets), (-40, 130, 5, 35))
        self.assertEqual((worm.first, worm.last, worm.interval, worm.targets), (0, 5, 0.5, 11))
        self.assertEqual((rep.first, rep.last, rep.targets, rep.runs), (-40, 130, 5, 7))
        text = d.program()[0].decode("ascii", "ignore")
        self.assertIn("G90G94G01B-40.F216.", text)
        d.close()


    def test_axis_worm_positions_from_main(self):
        """軸・ウォーム・再現の位置を入れられる。位置が等間隔でなければ CARTO の自動測定は始めない（NC は位置どおり）。"""
        from PySide6 import QtWidgets
        from nd287_app import carto_nc, carto_run
        from nd287_app.carto_dialog import CartoRunDialog, program_for
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        d = CartoRunDialog(None, {}, "RT-283,F", "18")
        d.set_axis("z")
        d.apply_tilt_conditions(-40, 130, 5, 5, 7, worm_range=5, worm_pitch=0.5)
        d.set_stage("セミクロ", True)
        self.assertEqual(d.e_axis.text(), "Z")
        self.assertEqual((d.s_span.value(), d.s_div.value()), (5, 10))
        d.e_rpos.setText("-40, 0 45，90、130")
        self.assertEqual(d.positions(), [-40, 0, 45, 90, 130])
        rep = d.sections()[2]
        self.assertEqual((rep.targets, rep.uniform, rep.first, rep.last), (5, False, -40, 130))
        text = d.program()[0].decode("ascii", "ignore")
        self.assertIn("G01Z40.F216.", text)       # -40 → 0
        self.assertIn("G01Z45.F216.", text)
        self.assertIn("G01Z40.F216.", text)       # 90 → 130
        number, data = program_for(d, "セミクロ", True, "Z")
        self.assertIn("Z", data.decode("ascii", "ignore"))
        for bad in ("1", "5 3", "a b"):
            d.e_rpos.setText(bad)
            with self.assertRaises(ValueError):
                d.positions()
        d.e_rpos.setText("")
        self.assertIsNone(d.positions())
        self.assertTrue(carto_run.tilt_repeat(-40, 130, 5, 7).uniform)
        with self.assertRaises(carto_run.CartoError):
            carto_run.Capture.set_targets(object(), carto_run.tilt_repeat(-40, 130, 5, 7, positions=[-40, 0, 45]))
        d.close()

    def test_window_fits_1280x672(self):
        """会社PC 150%（文字 7pt・使える所 1280×672）で、窓の縦が収まる。"""
        from PySide6 import QtGui, QtWidgets
        from nd287_app.carto_dialog import CartoRunDialog
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        f = QtGui.QFont(app.font())
        f.setPointSize(7)
        app.setFont(f)
        d = CartoRunDialog(None, {}, "RT-283,F", "18")
        d.set_stage("セミクロ", True)
        d.lbl_hands_off.show()
        hint = d.sizeHint()
        self.assertLessEqual(hint.height(), 672 - 40, hint)
        self.assertLessEqual(hint.width(), 1280, hint)
        d.close()


class TestFasterTilt(unittest.TestCase):
    """2026-12-18: 安定時間 0.5 秒・停止 3.5 秒・送り F600。"""

    def timeline(self, lines):
        """プログラム → [(始まる時刻, 終わる時刻, ブロック番号, 移動かドウェルか)]。"""
        t, inc, pos, feed, out = 0.0, False, 0.0, 1.0, []
        for n, line in enumerate(lines):
            if "G90" in line:
                inc = False
            if "G91" in line:
                inc = True
            f = re.search(r"F([\d.]+)", line)
            feed = float(f.group(1)) if f else feed
            dwell = re.search(r"G04X([\d.]+)", line)
            move = re.search(r"B(-?[\d.]+)", line)
            if dwell:
                sec, kind = float(dwell.group(1)), "ドウェル"
            elif move:
                x = float(move.group(1))
                sec = abs(x if inc else x - pos) / feed * 60
                pos, kind = (pos + x if inc else x), "移動中"
            else:
                continue
            out.append((t, t + sec, n, kind))
            t += sec
        return out, t

    def watch(self, lines, latency=0.05):
        steps, total = self.timeline(lines)
        m = FakeMachine([])

        def call(cmd):
            m.t += latency
            for a, b, n, kind in steps:
                if a <= m.t < b:
                    return {"text": {"run": "運転中", "motion": kind, "alarm": "なし", "emergency": "なし"}, "blk": n}
            return {"text": {"run": "リセット", "motion": "なし", "alarm": "なし", "emergency": "なし"}, "blk": 0}

        m.call = call
        seen = []
        got = F.MachineWatch(m, clock=m.clock, sleep=m.sleep).wait(on_points=lambda: seen.append(m.t))
        return got, seen

    def test_dwell_follows_settle(self):
        lines, shots = N.build_tilt([R.tilt_wheel(-110, 110, 10)], number=7930)
        self.assertIn("G04X3.5", lines)
        self.assertEqual(shots, 46)
        slow, shots = N.build_tilt([R.tilt_wheel(-110, 110, 10)], number=7930, settle=1.0, measure_feed=216)
        self.assertIn("G04X4.", slow)
        self.assertIn("G01B10.F216.", slow)
        self.assertEqual(shots, 46)
        self.assertEqual((N.settle_value(None), N.settle_value(9), N.settle_value(0)), (0.5, 2.0, 0.3))
        self.assertEqual((N.measure_feed_value("x"), N.measure_feed_value(9000), N.measure_feed_value(10)),
                         (600.0, 1200.0, 216.0))
        self.assertGreater(N.point_dwell(0.3), F.POINT_DWELL + 0.5)

    def test_short_worm_moves_are_not_read_as_a_switch(self):
        for settle in (0.3, 0.5):
            for feed in (600, 1200):
                for latency in (0.02, 0.1, 0.3):
                    lines, _ = N.build_tilt([R.worm(5, 10)], number=7930, settle=settle, measure_feed=feed)
                    start = next(i for i, x in enumerate(lines) if x == "G91")
                    got, seen = self.watch(lines[start:], latency)
                    self.assertEqual((got, len(seen)), ("end", 1), (settle, feed, latency))

    def test_capture_puts_settle_time_in_the_tolerance_column(self):
        put = []

        class Probe(R.Capture):
            def __init__(self):
                pass

            def tab(self, node):
                pass

            def _need(self, *a, **k):
                return type("E", (), {"rect": lambda self: (100, 0, 200, 20)})()

            def _put(self, label, value, x):
                put.append((label, value, x))

        c = Probe()
        c.set_tolerance(R.wheel(10))
        self.assertEqual(put, [("公差", "0.5", 150)])
        put.clear()
        c.settle = 0.5
        c.set_tolerance(R.wheel(10))
        self.assertEqual(put, [("公差", "0.5", 150), ("安定時間", "0.5", 150)])


class TestLaunch(unittest.TestCase):
    def cap(self, log):
        class Cap:
            def __getattr__(self, name):
                return lambda *a, **k: log.append(name)
        return Cap()

    def test_launch_after_carto_ready_then_waits(self):
        order, said = [], []
        states = [("運転中", "移動中")] + [("運転中", "ドウェル")] * 25 + [("リセット", "なし")]
        F.run_all(self.cap(order), watch_of(states), SHORT[:1], ["A"], say=said.append,
                  launch=lambda: (order.append("launch") or (True, "ok")))
        self.assertLess(order.index("release"), order.index("launch"))
        self.assertTrue(any("アプリが機械を起動" in t for t in said))

    def test_launch_failure_aborts_without_waiting(self):
        order = []
        with self.assertRaises(R.CartoError):
            F.run_all(self.cap(order), watch_of([("リセット", "なし")]), SHORT[:1], ["A"],
                      launch=lambda: (False, "呼べない"))
        self.assertIn("abort", order)
        self.assertNotIn("save", order)


class TestStallWatch(unittest.TestCase):
    """運転中なのにブロックが進まないとき、理由を言う（機械が動かない原因の候補。2026-12-21 18号機）。"""

    def test_says_why_after_8_seconds_and_again_after_30(self):
        said, asked = [], []
        m = FakeMachine([("運転中", "移動中")] * 100 + [("リセット", "なし")])
        w = F.MachineWatch(m, clock=m.clock, sleep=m.sleep, stall=lambda: asked.append(m.t) or "送りオーバーライドが 0%", say=said.append)
        self.assertEqual(w.wait(), "end")
        self.assertEqual(len(said), 2)
        self.assertTrue(said[0].startswith("★"))
        self.assertGreaterEqual(asked[0], 8)
        self.assertGreaterEqual(asked[1] - asked[0], 30)

    def test_silent_when_no_reason_or_when_progressing(self):
        said = []
        m = FakeMachine([("運転中", "移動中")] * 60 + [("リセット", "なし")])
        w = F.MachineWatch(m, clock=m.clock, sleep=m.sleep, stall=lambda: "", say=said.append)
        w.wait()
        self.assertEqual(said, [])
        n = [0]

        def call(cmd):
            n[0] += 1
            return {"text": {"run": "運転中" if n[0] < 80 else "リセット", "motion": "移動中", "alarm": "なし", "emergency": "なし"},
                    "blk": n[0] // 4}
        m2 = FakeMachine([])
        m2.call = call
        asked = []
        F.MachineWatch(m2, clock=m2.clock, sleep=m2.sleep, stall=lambda: asked.append(1) or "x", say=said.append).wait()
        self.assertEqual(asked, [])


class TestStallCheck(unittest.TestCase):
    def test_causes(self):
        from nd287_app import stall_check as S
        ok = {"g7": 0, "g8": 0xFF, "g12": 155, "g44": 0, "g130": 0xFF, "g124": 0, "f0": 0x80, "f110": 0}
        self.assertEqual(S.causes(ok, ["X", "Y", "Z"], "Z"), [])
        self.assertEqual(S.override_percent(155), 100)
        self.assertIn("0%", S.causes(dict(ok, g12=0xFF))[0])
        self.assertTrue(any("*SP" in c for c in S.causes(dict(ok, g8=0xFF & ~0x20))))
        self.assertTrue(any("SPL" in c for c in S.causes(dict(ok, f0=0x90))))
        self.assertTrue(any("マシンロック" in c for c in S.causes(dict(ok, g44=0x02))))
        self.assertTrue(any("取り外し" in c for c in S.causes(dict(ok, g124=0x04), ["X", "Y", "Z"], "Z")))
        self.assertEqual(S.causes(dict(ok, g124=0x04), ["X", "Y", "Z"], "X"), [])
        self.assertTrue(any("*ITx" in c for c in S.causes(dict(ok, g130=0xFF & ~0x04), ["X", "Y", "Z"], "Z")))

    def test_explain_reads_pmc(self):
        from nd287_app import stall_check as S

        class C:
            def call(self, name, args=None):
                a, s = args["area"], args["start"]
                data = {("G", 7): [0, 0xFF, 0, 0, 0, 0xFF], ("G", 44): [0], ("G", 130): [0xFF], ("G", 124): [0],
                        ("F", 0): [0], ("F", 110): [0]}[(a, s)]
                return {"bytes": data}
        text = S.explain(C(), ["X", "Y", "Z"], "Z")
        self.assertIn("運転中なのに軸が動いていません", text)
        self.assertIn("0%", text)

        class Bad:
            def call(self, name, args=None):
                raise RuntimeError("x")
        self.assertEqual(S.explain(Bad()), "")


class TestSplitAtStartM00(unittest.TestCase):
    def test_split(self):
        sec = [R.tilt_wheel(-40, 130, 5), R.worm(5, 10), R.tilt_repeat(-40, 130, 5, 7)]
        lines, shots = N.build_tilt(sec, number=7920, axis="Z", return_to=0.0)
        a, b = N.split_at_start_m00(lines, 7921)
        self.assertEqual(a.count("M00"), 1 - 1)
        self.assertEqual(a[-2:], ["M30", "%"])
        self.assertTrue(a[-3].startswith("G90G94G01Z-40"))          # 前半は開始角へ行って終わる
        self.assertNotIn("M00", b)
        self.assertEqual(b[:3], ["%", "O7921(CARTO MEASURE 2)", "G94"])
        self.assertEqual(b[3], "G91")
        self.assertEqual(b[-2:], ["M30", "%"])
        self.assertEqual(lines[len(a) - 2 + 1:], b[3:])             # M00 より後ろは1行も変えない
        with self.assertRaises(ValueError):
            N.split_at_start_m00(["%", "M30"], 1)


class TestSplitLaunch(unittest.TestCase):
    """傾斜は前半（M30）と後半に分け、前半が終わってリセットになったのを読んでから、後半を選んで起動する。"""

    class C:
        def __init__(self, runs):
            self.runs, self.n = list(runs), 0

        def call(self, name, args=None):
            v = self.runs[min(self.n, len(self.runs) - 1)]
            self.n += 1
            return {"values": {"run": v[0], "motion": v[1]}}

    def test_wait_reset(self):
        from nd287_app import carto_dialog as D
        t = [0.0]
        ok, _ = D.wait_reset(self.C([(3, 1), (3, 1), (0, 0)]), sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0])
        self.assertTrue(ok)
        ok, why = D.wait_reset(self.C([(3, 1)]), timeout=3, sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0])
        self.assertFalse(ok)
        self.assertIn("リセット状態になっていません", why)
        ok, _ = D.wait_reset(self.C([(2, 0)]), timeout=1, sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0])
        self.assertFalse(ok)                       # 一時停止（HOLD）はリセットではない

    def test_wait_reset_timeout_reconnects_once(self):
        """状態読みが時間切れ→つなぎ直して1回だけ読み直す。15秒で待つ。2回目の時間切れは理由を返す。"""
        from nd287_app import carto_dialog as D
        from nd287_app import focas_client as F

        class Cl:
            def __init__(self, fails):
                self.fails, self.timeouts, self.reconnects = fails, [], 0

            def call(self, name, args=None, timeout=None):
                self.timeouts.append(timeout)
                if self.fails:
                    self.fails -= 1
                    raise F.FocasError("timeout", "機械から返事がありません。")
                return {"values": {"run": 0, "motion": 0}}

            def reconnect(self):
                self.reconnects += 1

        c = Cl(1)
        ok, _ = D.wait_reset(c)
        self.assertTrue(ok)
        self.assertEqual(c.reconnects, 1)
        self.assertEqual(c.timeouts[0], 15.0)
        c = Cl(5)
        ok, why = D.wait_reset(c)
        self.assertFalse(ok)
        self.assertEqual(c.reconnects, 1)
        self.assertIn("機械の状態が読めません", why)

    def test_launcher_selects_second_then_starts_only_after_reset(self):
        from nd287_app import experiment_ops as E
        from nd287_app import carto_dialog as D
        got = []
        with mock.patch.object(E, "select_program", lambda c, n: got.append(("select", n)) or (True, "")), \
                mock.patch.object(E, "cycle_start", lambda c, resume_program=None, expect_program=None, **kw: got.append(("start", resume_program)) or (True, "")), \
                mock.patch.object(D, "wait_reset", lambda c, **k: got.append(("wait",)) or (True, "")):
            self.assertTrue(D.launcher(None, 7920, True, second=7921)()[0])
        self.assertEqual(got, [("wait",), ("select", 7921), ("start", None)])
        got.clear()
        with mock.patch.object(E, "select_program", lambda c, n: got.append(("select", n)) or (True, "")), \
                mock.patch.object(E, "cycle_start", lambda c, resume_program=None, expect_program=None, **kw: got.append(("start",)) or (True, "")), \
                mock.patch.object(D, "wait_reset", lambda c, **k: (False, "まだ")):
            ok, msg = D.launcher(None, 7920, True, second=7921)()
        self.assertFalse(ok)
        self.assertEqual(got, [])                  # リセットでなければ選びも起動もしない

    def test_dialog_sends_one_program_for_tilt(self):
        from PySide6 import QtWidgets
        from nd287_app.carto_dialog import CartoRunDialog
        from nd287_app import focas_ops
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        d = CartoRunDialog(None, {}, "RT-283,F", "18")
        d.set_stage("セミクロ", True)
        d.e_axis.setText("Z")
        n = int(d.s_number.value())
        self.assertEqual(d.numbers(), [n, n + 1, n + 2, n + 3])        # 初めに選んであるのは「プログラムを分ける」（2026-12-23）
        d.c_switch_mode.setCurrentIndex(d.c_switch_mode.findData("dwell"))
        self.assertEqual(d.numbers(), [n])
        data, shots = d.program()
        progs = focas_ops.split_programs(data, "\n\r\r")
        self.assertEqual([p["number"] for p in progs], [n])           # 1本だけ（18号機は登録が満杯）
        self.assertNotIn(b"M00", data)
        self.assertIn(b"G04X390.", data)                                # 開始角で 300秒＋90秒 止まる
        self.assertEqual(data.count(b"M30"), 1)
        d.close()

    def test_single_program_shape(self):
        lines, _ = N.build_tilt([R.tilt_wheel(-40, 40, 5)], number=7920, axis="Z")
        one = N.single_program(lines, 390)
        i = one.index("G04X390.")
        self.assertEqual(one[i - 1], "G90G94G01Z-40.F216.")
        self.assertEqual(one[i + 1], "G94")
        self.assertNotIn("M00", one)
        self.assertEqual(one[:i - 1], lines[:lines.index("M00") - 1])
        self.assertEqual(one[i + 2:], lines[lines.index("M00") + 1:])


class TestAlignToStart(unittest.TestCase):
    """0° でリファレンス → 開始角へ（O番号）→ ジョグで XR20 を寄せる → 信号を確かめる、の順。"""

    def run_flow(self, jog, laser=("光線遮断", "ok")):
        from nd287_app import carto_dialog as D
        from nd287_app import experiment_ops as E
        log = []
        lasers = list(laser)

        class Cap:
            def reference(self, force=False): log.append("reference")
            def align_jog(self, dump_path=None):
                log.append("jog?")
                return jog
            def status(self):
                v = lasers.pop(0) if len(lasers) > 1 else lasers[0]
                return {"laser": "光線遮断" if v == "光線遮断" else "戻り良好", "xr20": "接続"}
        with mock.patch.object(E, "select_program", lambda c, n: log.append(("select", n)) or (True, "")), \
                mock.patch.object(E, "cycle_start", lambda c, resume_program=None, expect_program=None, **kw: log.append("start") or (True, "")), \
                mock.patch.object(D, "wait_reset", lambda c, **k: log.append("wait") or (True, "")):
            D.align_to_start(None, Cap(), 7921, -40.0, lambda t: log.append(t), sleep=lambda s: None,
                             jog_follow=lambda j, target, **k: (log.append(("follow", target)) or (True, 0.1, 5.0)))
        return log

    def test_order(self):
        log = self.run_flow(object())
        marks = [x for x in log if not isinstance(x, str) or x in ("reference", "start", "wait", "jog?")]
        self.assertEqual(marks[:6], ["reference", "wait", ("select", 7921), "start", "wait", "jog?"])
        self.assertIn(("follow", -40.0), log)

    def test_without_jog_buttons_waits_for_laser_then_goes_on(self):
        log = self.run_flow(None)
        self.assertTrue(any("ジョグの部品が見つかりません" in x for x in log if isinstance(x, str)))
        self.assertNotIn(("follow", -40.0), log)

    def test_laser_never_returns_raises(self):
        from nd287_app import carto_dialog as D
        from nd287_app import carto_run
        t = [0.0]
        with self.assertRaises(carto_run.CartoError):
            self.run_flow_laser_lost(D, t)

    def run_flow_laser_lost(self, D, t):
        from nd287_app import experiment_ops as E

        class Cap:
            def reference(self, force=False): pass
            def align_jog(self, dump_path=None): return None
            def status(self): return {"laser": "光線遮断", "xr20": "接続"}
        with mock.patch.object(E, "select_program", lambda c, n: (True, "")), \
                mock.patch.object(E, "cycle_start", lambda c, resume_program=None, expect_program=None, **kw: (True, "")), \
                mock.patch.object(D, "wait_reset", lambda c, **k: (True, "")):
            D.align_to_start(None, Cap(), 7921, -40.0, lambda x: None, sleep=lambda s: t.__setitem__(0, t[0] + s),
                             clock=lambda: t[0], wait_laser=5.0)


class TestAlignUsesPosition(unittest.TestCase):
    def go(self, pos):
        from nd287_app import carto_dialog as D
        from nd287_app import experiment_ops as E
        got = []

        class Client:
            def call(self, name, args=None):
                got.append((name, args))
                if pos is None:
                    raise RuntimeError("読めない")
                return {"value": {"Z": pos}}

        class Cap:
            def reference(self, force=False): pass
            def align_jog(self, dump_path=None): return object()
            def status(self): return {"laser": "戻り良好", "xr20": "接続"}
        with mock.patch.object(E, "select_program", lambda c, n: (True, "")), \
                mock.patch.object(E, "cycle_start", lambda c, resume_program=None, expect_program=None, **kw: (True, "")), \
                mock.patch.object(D, "wait_reset", lambda c, **k: (True, "")):
            D.align_to_start(Client(), Cap(), 7921, -40.0, lambda t: None, axis="Z", sleep=lambda s: None,
                             jog_follow=lambda j, target, **k: got.append(("target", target)) or (True, 0.0, 1.0))
        return got

    def test_target_is_the_read_position(self):
        self.assertIn(("target", -40.2), self.go(-40.2))

    def test_unreadable_falls_back_to_start_angle(self):
        self.assertIn(("target", -40.0), self.go(None))

    def test_not_arrived_stops(self):
        from nd287_app import carto_run
        with self.assertRaises(carto_run.CartoError):
            self.go(-10.0)


class TestBigMoveSlow(unittest.TestCase):
    def test_big_move_in_repeat_uses_slow_feed(self):
        rep = R.tilt_repeat(-40, 130, 5, 1, positions=[-40, 2.5, 45, 87.5, 130])
        lines, _ = N.build_tilt([rep], number=7931, axis="Z")
        big = [ln for ln in lines if ln.startswith("G01Z42.5")]
        self.assertTrue(big and all(ln.endswith("F216.") for ln in big), big)
        small = [ln for ln in lines if ln.startswith("G01Z4.")]
        self.assertTrue(all(ln.endswith("F600.") for ln in small))


class TestArmedBeforeMotion(unittest.TestCase):
    class W:
        def __init__(self, running, dwell, pos=None):
            self.r, self.d, self.pos = running, dwell, pos
        def in_dwell(self): return self.r, self.d

    def test_machine_already_moving_stops_with_reason(self):
        with self.assertRaises(F.CartoError) as cm:
            F._guard_armed_before_motion(self.W(True, False), "ウォーム", lambda t: None)
        self.assertEqual(cm.exception.kind, "late")

    def test_waiting_in_dwell_or_not_started_is_fine(self):
        said = []
        F._guard_armed_before_motion(self.W(True, True), "ウォーム", said.append)
        F._guard_armed_before_motion(self.W(False, False), "ウォーム", said.append)
        F._guard_armed_before_motion(object(), "ウォーム", said.append)       # in_dwell の無い見張りは何もしない
        self.assertEqual(len(said), 1)

    def test_first_point_position_check(self):
        said = []

        class Client:
            def call(self, cmd, args=None):
                return {"value": {"Z": POS[0]}}
        POS = [-39.5]
        w = F.MachineWatch(Client(), say=said.append)
        w.axis = "Z"
        w._check_first(-40.0)
        self.assertTrue(said[-1].startswith("★") and "0.50°" in said[-1])
        POS[0] = -40.05
        w._check_first(-40.0)
        self.assertIn("合っています", said[-1])


class TestIsOurs(unittest.TestCase):
    def test_only_recorded_numbers_are_ours(self):
        import tempfile
        from pathlib import Path
        from nd287_app import sent_programs as SP
        with tempfile.TemporaryDirectory() as d:
            st = {"focas_backup_dir": d}
            SP.record(st, {"items": [{"number": 7920, "written": True, "match": True}]}, cnc_id="ID1", folder="//CNC_MEM/USER/PATH1/")
            self.assertTrue(SP.is_ours(st, "ID1", "//CNC_MEM/USER/PATH1/", 7920))
            self.assertFalse(SP.is_ours(st, "ID1", "//CNC_MEM/USER/PATH1/", 7921))      # 送っていない番号
            self.assertFalse(SP.is_ours(st, "ID2", "//CNC_MEM/USER/PATH1/", 7920))      # 別の機械


class TestConditionsRemembered(unittest.TestCase):
    def test_conditions_survive_a_restart(self):
        from PySide6 import QtWidgets
        from nd287_app.carto_dialog import CartoRunDialog
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        st = {}
        d = CartoRunDialog(None, st, "RT-283,F", "18")
        d.set_stage("セミクロ", True)
        d.apply_tilt_conditions(-40, 130, 5, 5, 1, worm_range=5, worm_pitch=0.5)
        d.e_axis.setText("Z")
        d.e_axis.editingFinished.emit()
        d.s_number.setValue(7930)
        d.s_dwell.setValue(4.0)
        saved = dict(st)                                       # 設定ファイルに書かれたもの
        self.assertIn("carto_conditions", saved)
        d.close()
        d2 = CartoRunDialog(None, saved, "RT-283,F", "18")     # 入れ替え・起動し直しのあと
        self.assertEqual((d2.s_start.value(), d2.s_end.value(), d2.s_wheel.value()), (-40, 130, 5))
        self.assertEqual((d2.c_kind.currentText(), d2.c_loop.currentText(), d2.e_axis.text(), int(d2.s_number.value())),
                         ("傾斜", "セミクロ", "Z", 7930))
        self.assertEqual((d2.s_span.value(), int(d2.s_div.value())), (5, 10))
        d2.close()


class TestMainFieldsLocked(unittest.TestCase):
    def test_values_from_main_are_shown_but_not_editable_and_pulled_at_start(self):
        from PySide6 import QtWidgets
        from nd287_app.carto_dialog import CartoRunDialog
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        d = CartoRunDialog(None, {}, "RT-283,F", "18")
        d.apply_tilt_conditions(-40, 130, 5, 5, 1, worm_range=5, worm_pitch=0.5)
        for n in ("s_start", "s_end", "s_wheel", "s_points", "s_runs", "s_span", "s_div"):
            self.assertFalse(getattr(d, n).isEnabled(), n)
        self.assertEqual((d.s_start.value(), d.s_end.value()), (-40, 130))
        called = []
        d.pull_main = lambda: called.append(1)
        d._conditions_ok = lambda: False                      # 始める前の受け取りだけ確かめる（先へは進まない）
        d.start()                                   # 始める前に主画面の値を受け取り直す
        self.assertTrue(called)
        d.close()


class TestStartDoesEverything(unittest.TestCase):
    def test_start_is_the_one_primary_button(self):
        """窓の見た目の決まり3: 濃紺の主ボタンは窓に1つ（「通し測定を始める」）。送る・取り込むは段の一覧の行の中。"""
        from PySide6 import QtWidgets
        from nd287_app.carto_dialog import CartoRunDialog
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        d = CartoRunDialog(None, {}, "RT-283,F", "18")
        self.assertEqual(d.b_start.objectName(), "primary")
        self.assertEqual(d.b_start.text(), "通し測定を始める")
        shown = [b.text() for b in d.findChildren(QtWidgets.QPushButton) if b.objectName() == "primary" and b.isVisibleTo(d)]
        self.assertEqual(shown, ["通し測定を始める"])
        self.assertIn("プログラムを送る", d.b_start.toolTip())
        d.close()


class TestSuffixButton(unittest.TestCase):
    def make(self):
        from PySide6 import QtWidgets
        from nd287_app.carto_dialog import CartoRunDialog
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        return CartoRunDialog(None, {}, "RT-283,F", "266492")

    def test_button_exists_next_to_machine(self):
        d = self.make()
        self.assertTrue(hasattr(d, "b_suffix"))
        self.assertIn("末尾", d.b_suffix.text())
        d.close()

    def test_tail_comes_from_conditions_tilt_semi_and_full(self):
        d = self.make()
        d.c_kind.setCurrentText("傾斜")
        d.c_loop.setCurrentText("セミクロ")
        self.assertTrue(d._tilt())
        self.assertEqual(d.current_suffix(), "TY")
        d.c_loop.setCurrentText("フルクロ")
        self.assertEqual(d.current_suffix(), "CTY")
        self.assertTrue(d.titles()[0].startswith("RT-283,F_266492CTY"), d.titles())
        d.close()

    def test_drive_unit_from_main_conditions_and_user_choice_sticks(self):
        d = self.make()
        d.suffix_args = lambda: {"motor": "driver", "clamp": False}
        d.c_kind.setCurrentText("傾斜")
        d.c_loop.setCurrentText("セミクロ")
        self.assertEqual(d.current_suffix(), "KTY")
        d._suffix_user = True
        d.suffix_sel.__init__(motor="normal", clamp=False, kinds=[])
        d.c_loop.setCurrentText("フルクロ")
        self.assertEqual(d.current_suffix(), "")
        d.close()


class TestStartNeedsNames(unittest.TestCase):
    def test_refuses_without_loop_or_suffix(self):
        from PySide6 import QtWidgets, QtCore
        from nd287_app.carto_dialog import CartoRunDialog
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        d = CartoRunDialog(None, {}, "RT-283,F", "117073")
        said = []
        d.said.connect(said.append, QtCore.Qt.DirectConnection)
        d.pull_main = lambda: None
        d.c_loop.setCurrentIndex(0)                      # 指定なし
        self.assertTrue(any("フルクロ/セミクロ" in x for x in d.missing_names()))
        d.start()
        self.assertTrue(any(x.startswith("始めません") for x in said), said)
        d.c_loop.setCurrentIndex(2)                      # セミクロ
        d.e_machine.setText("")
        self.assertIn("機番", d.missing_names())
        d.close()
        app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
