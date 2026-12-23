# -*- coding: utf-8 -*-
"""段の切り替えを「M00で止めて、CARTOの準備のあとアプリが起動信号で再開」（パターンB）にした通し（偽の機械・偽の CARTO・偽の時計）。
通しの最後の「正式な保存と判定まで自動」もここで見る。2026-12-22 ゆうさん「M00との2パターン切り替えて」「自動で」。
**M00 のあと起動信号で本当に再開するかは実機未確認。** 偽の機械は、受ける・受けない・1行で止まる、を切り替えられる。
設計の場面の番号は test_sNN に付けてある。"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from nd287_app import carto_m00, carto_nc, carto_read, carto_run as R, xr_jog
from tests.test_rotary_full_day import Day, STEM

TILT = "RT-283,F_266492TY_傾斜_セミクロ_"


def fake_rta(c):
    """段の条件（CARTO に入れた物と同じ）から作る RTA。ぐるぐるは行き帰り1回、再現性は位置ごとに 行き・帰り を回数ぶん。"""
    if c.sequence != "pendulum":
        return carto_read.to_rta(c, carto_read.targets_in_order(c)[0] + carto_read.targets_in_order(c)[1])
    n = c.targets
    at = list(c.positions) if c.positions else [c.first + i * c.interval for i in range(n)]
    lines = ["HEADER::", "File type: RTA", "Owner: Angle", "", "TARGET DATA::", f"Target-count: {n}", "Targets:"]
    lines += [f"{t:g}" for t in at] + ["", "DEVIATIONS::", "Run Target Data:"]
    for k in range(c.runs):
        lines += [f"{2 * k + 1} {i + 1} 0.0010" for i in range(n)]
        lines += [f"{2 * k + 2} {n - i} -0.0010" for i in range(n)]
    return "\n".join(lines) + "\n"


class Case(unittest.TestCase):
    """1回の通しを回して、機械・CARTO・窓の記録・保存されたファイルを返す。"""

    def day(self, mode="m00", tilt=False, read=False, settings=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        day = Day(tmp.name, leftover=False)
        self.addCleanup(day.main.close)
        self.addCleanup(day.d.close)
        d = day.d
        if tilt:
            day.machine.axis = "Z"
            day.main.e_model.setText("RT-283,F")
            day.main.e_machine.setText("266492")
            d.c_kind.setCurrentText("傾斜")
            d.c_loop.setCurrentText("セミクロ")
            d.e_model.setText("RT-283,F")
            d.e_machine.setText("266492")
            d.e_axis.setText("Z")
            d.s_start.setValue(-40)
            d.s_end.setValue(40)
            d.s_wheel.setValue(20)
            d.s_span.setValue(5)
            d.s_div.setValue(5)
            d.s_points.setValue(3)
            d.pull_main = lambda: None
            real = d._capture

            def capture(settle, real=real):                 # アライメント画面の部品は模擬に無いので、0°のリファレンスは取れた事にする
                c = real(settle)
                c.reference = lambda force=False: True
                c.align_jog = lambda dump_path=None: None
                return c
            d._capture = capture
        d.x_read.setChecked(read)
        if not read:
            d.s_span.setValue(5 if tilt else 10)
            d.s_div.setValue(5 if tilt else 10)
            d.x_read.setChecked(False)
        d.settings.update(settings or {})
        if mode == "m00":                                 # M00 で止める形は窓では選べない（2026-12-23）。残してある中身の試験
            d.c_switch_mode.addItem("M00", "m00")
        d.c_switch_mode.setCurrentIndex(d.c_switch_mode.findData(mode))
        def export(title, day=day):
            """CARTO の書き出しの代わり: その段の条件どおりの点数の RTA を置く（偏差は小さい作り物）。CARTO に保存が無ければ失敗。"""
            if title not in day.carto.saved:
                raise R.CartoError("not_saved", f"CARTO の一覧に「{title}」がありません")
            c = day.d.sections()[day.d.titles().index(title)]
            out = day.folder / f"{title}.rta"
            out.write_text(fake_rta(c), encoding="utf-8")
            return out
        day.export = export
        day.overwrite = []
        day.main._ask_overwrite = lambda names, x: day.overwrite.append(names) or "cancel"
        return day

    def go(self, day, **kw):
        with mock.patch("PySide6.QtWidgets.QMessageBox.information"), mock.patch("PySide6.QtWidgets.QMessageBox.warning"), \
                mock.patch("PySide6.QtWidgets.QMessageBox.question"):
            return day.press(**kw)

    def said(self, day, text):
        return [s for s in day.said if text in s]

    def saved(self, day):
        return [x for x in day.carto.saved if not x.startswith("途中")]


class TestProgram(unittest.TestCase):
    sections = staticmethod(lambda: [R.wheel(10), R.worm(10, 10), R.repeat()])

    def test_m00_replaces_the_switch_dwell(self):
        lines, _ = carto_nc.build(self.sections(), number=1, switch_mode="m00")
        self.assertEqual(lines.count("M00"), 2)
        self.assertNotIn("G04X150.", lines)
        self.assertEqual(carto_nc.m00_positions(lines), [0.0, 0.0])      # 回転の段はどれも始めた角度で終わる
        dwell, _ = carto_nc.build(self.sections(), number=1)
        self.assertEqual((dwell.count("M00"), dwell.count("G04X150.")), (0, 2))

    def test_switch_dwell_setting_is_used_by_rotary(self):
        lines, _ = carto_nc.build(self.sections(), number=1, switch_dwell=100.0)
        self.assertEqual(lines.count("G04X100."), 2)

    def test_tilt_m00_positions_are_the_next_section_start(self):
        secs = [R.tilt_wheel(-40, 40, 20), R.worm(5, 5), R.tilt_repeat(-40, 40, 3, 7)]
        lines, _ = carto_nc.build_tilt(secs, number=1, axis="Z", return_to=0.0, switch_mode="m00")
        got = carto_nc.m00_positions(lines)
        self.assertEqual(len(got), 3)
        self.assertEqual(got[0], -40.0)
        self.assertEqual(got[1], secs[1].first)
        self.assertEqual(got[2], secs[2].first)
        self.assertFalse([ln for ln in lines if ln.startswith("G04X") and float(ln[4:]) >= 10])

    def test_dwells(self):
        self.assertEqual((carto_nc.DWELL, carto_nc.BIG_MOVE_DWELL, carto_nc.BIG_MOVE_DEG), (4.0, 6.0, 30.0))
        rep, _ = carto_nc.build([R.repeat()], number=1)
        self.assertIn("G04X6.", rep)
        wheel, _ = carto_nc.build([R.wheel(10)], number=1)
        self.assertNotIn("G04X6.", wheel)
        for step, long in ((29.9, False), (30.0, True)):
            got, _ = carto_nc.build([R.Conditions(0, step, step)], number=1)
            self.assertEqual("G04X6." in got, long, step)
        custom, _ = carto_nc.build([R.repeat()], number=1, dwell_s=3.0, big_dwell_s=8.0, big_deg=100.0)
        self.assertNotIn("G04X8.", custom)
        self.assertEqual((carto_nc.dwell_value(1.0), carto_nc.dwell_value("x"), carto_nc.dwell_value(99)), (2.2, 4.0, 8.0))

    def test_test_program_has_no_axis_command(self):
        lines = carto_nc.m00_test_lines(7920)
        self.assertEqual(lines.count("M00"), 2)
        self.assertFalse([ln for ln in lines if ln.startswith("G0") and not ln.startswith("G04")])

    def test_mode_falls_back_to_a(self):
        st = {carto_m00.RESULT_KEY: {"X": {"result": "ng", "date": "2026-12-22 10:00"}}}
        self.assertEqual(carto_m00.effective_mode("m00", st, "X")[0], "split")      # M00 から再開できない機械は、段ごとに分ける形
        self.assertEqual(carto_m00.effective_mode("split", {}, "X"), ("split", ""))
        self.assertEqual(carto_m00.effective_mode("split", {}, "X", launch_on=False)[0], "dwell")
        self.assertEqual(carto_m00.effective_mode("m00", st, "Y")[0], "m00")
        self.assertEqual(carto_m00.effective_mode("m00", {}, "Y", launch_on=False)[0], "dwell")
        self.assertEqual(carto_nc.switch_mode_value("zzz"), "dwell")


class TestRotaryB(Case):
    def test_s01_three_sections_resume_twice_and_save_and_judge(self):
        day = self.day()
        self.assertIsNone(self.go(day), day.said[-12:])
        m = day.machine
        self.assertEqual((m.starts, m.resumes, m.st_writes, m.from_middle, m.resets), (1, 2, 2, 0, 0))
        self.assertEqual(self.saved(day), [STEM + k for k in ("ホイール", "ウォーム", "再現性")])
        self.assertTrue(self.said(day, "正式に保存しました"), day.said[-8:])
        self.assertTrue(self.said(day, "判定"), day.said[-8:])
        self.assertTrue(list(Path(day.folder / "save").rglob("*.csv")))
        a = self.day(mode="dwell")
        self.assertIsNone(self.go(a), a.said[-12:])
        self.assertEqual(a.machine.resumes, 0)
        self.assertLess(day.clk.t, a.clk.t - 100)

    def test_s02_read_worm_also_uses_m00(self):
        day = self.day(read=True)
        day.d.s_span.setValue(0.020)
        day.d.s_div.setValue(10)
        day.d.x_read.setChecked(True)
        self.assertIsNone(self.go(day), day.said[-12:])
        self.assertEqual((day.machine.starts, day.machine.resumes), (1, 2))
        self.assertTrue(self.said(day, "正式に保存しました"), day.said[-8:])

    def test_s04_first_signal_not_taken_is_retried_once(self):
        day = self.day()
        day.machine.resume_mode = "burst"
        self.assertIsNone(self.go(day), day.said[-12:])
        self.assertEqual(day.machine.st_writes, 3)        # 1つめは2回、2つめは覚えた形で1回
        self.assertEqual(day.d.settings[carto_m00.RESULT_KEY]["SIM35"]["burst"], True)

    def test_s05_signal_never_taken_switches_to_a_without_a_person(self):
        day = self.day()
        day.machine.resume_mode = "no"
        self.assertIsNone(self.go(day), day.said[-14:])
        self.assertEqual(day.machine.st_writes, 2)
        self.assertEqual(self.saved(day), [STEM + k for k in ("ホイール", "ウォーム", "再現性")])
        self.assertEqual((day.machine.starts, day.machine.resets), (2, 1))
        self.assertNotIn(b"M00", day.machine.programs[7920])
        self.assertEqual(day.d.settings[carto_m00.RESULT_KEY]["SIM35"]["result"], "ng")
        self.assertTrue(self.said(day, "正式に保存しました"), day.said[-8:])
        # 次の開始は、B を選んでいても、M00 を使わない C
        day.machine.st_writes = 0
        day.carto.saved.clear()
        self.assertIsNone(self.go(day), day.said[-12:])
        self.assertEqual(day.machine.st_writes, 0)

    def test_s04b_a_person_presses_while_we_wait(self):
        day = self.day()
        day.machine.resume_mode, day.machine.press_after = "no", 100.0
        self.assertIsNone(self.go(day), day.said[-12:])
        self.assertTrue(self.said(day, "人が押した"))
        self.assertEqual(self.saved(day), [STEM + k for k in ("ホイール", "ウォーム", "再現性")])
        self.assertEqual(day.d.settings[carto_m00.RESULT_KEY]["SIM35"]["result"], "ng")

    def test_s08_one_line_stop_is_not_written_again(self):
        day = self.day()
        day.machine.resume_mode = "one_line"
        err = self.go(day)                                  # 動いたか分からないので、入れ直さず、別のプログラムでも続けず、止めて知らせる
        self.assertEqual(getattr(err, "kind", ""), "unsure", day.said[-12:])
        self.assertEqual((day.machine.st_writes, day.machine.starts), (1, 1))
        self.assertTrue(self.said(day, "1行でまた止まりました"))

    def test_s11_missing_point_does_not_resume_and_leaves_machine_reset(self):
        day = self.day()
        day.carto.miss = 1
        err = self.go(day)
        self.assertEqual(getattr(err, "kind", ""), "points", day.said[-8:])
        self.assertEqual(day.machine.st_writes, 0)
        self.assertEqual(day.machine.resets, 1)
        self.assertIsNone(day.machine.now())
        self.assertFalse(day.machine.pending)
        self.assertFalse(self.said(day, "正式に保存しました"))

    def test_s13_does_not_start_on_a_machine_left_at_m00(self):
        day = self.day()
        day.machine.pending, day.machine.stopped_at = [[]], 0.0
        err = self.go(day)
        self.assertIn("止まったまま", str(err))
        self.assertEqual((day.machine.starts, day.machine.from_middle), (0, 0))

    def test_s09_feed_hold_inside_a_section_is_not_a_boundary(self):
        day = self.day()
        m, orig = day.machine, day.machine.call
        held = [0]

        def call(cmd, args=None, **kw):
            if cmd == "status" and m.starts == 1 and not m.resumes and 0 < held[0] < 20:
                held[0] += 1
                r = orig(cmd, args, **kw)
                r["values"]["run"], r["text"]["run"] = 2, "一時停止"
                return r
            if cmd == "status" and m.starts == 1 and not held[0]:
                held[0] = 1
            return orig(cmd, args, **kw)
        m.call = call
        self.assertIsNone(self.go(day), day.said[-12:])
        self.assertTrue(self.said(day, "アプリは起動の信号を入れません"))
        self.assertEqual((m.st_writes, m.from_middle), (2, 0))

    def test_s12_cancel_in_b_leaves_machine_reset(self):
        day = self.day()
        m, orig = day.machine, day.machine.call

        def call(cmd, args=None, **kw):
            if cmd == "status" and m.starts and day.clk.t > 40:
                day.d._stop.set()
            return orig(cmd, args, **kw)
        m.call = call
        err = self.go(day)
        self.assertEqual(getattr(err, "kind", ""), "stopped", day.said[-8:])
        self.assertEqual((m.st_writes, m.resets, m.pending, m.now()), (0, 1, [], None))

    def test_s14_without_launch_checkbox_it_is_a(self):
        day = self.day()
        day.d.x_launch.setChecked(False)
        self.assertNotIn(b"M00", day.d.program()[0])


class TestSplit(Case):
    """C: 段ごとに別のプログラム（M30 で終わる）にし、リセット状態から次をアプリが起動する（2026-12-23 23号機は M00 から再開できなかった）。"""
    ALL = [STEM + k for k in ("ホイール", "ウォーム", "再現性")]

    def test_programs_keep_every_line_but_m00(self):
        lines, _ = carto_nc.build(TestProgram.sections(), number=7920, axis="A", switch_mode="m00")
        parts = carto_nc.split_sections(lines, 7920)
        self.assertEqual([p[0].split("(")[0] for p in parts], ["O7920", "O7921", "O7922"])
        for p in parts:
            self.assertEqual((p[1], p[-1], p.count("M30"), p.count("M00")), ("G91", "M30", 1, 0))
        move = lambda ls: [ln for ln in ls if ln.startswith(("G0", "G90"))]      # noqa: E731
        self.assertEqual([ln for p in parts for ln in move(p)], move(lines))
        secs = [R.tilt_wheel(-40, 40, 20), R.worm(5, 5), R.tilt_repeat(-40, 40, 3, 7)]
        lines, _ = carto_nc.build_tilt(secs, number=100, axis="Z", return_to=0.0, switch_mode="m00")
        parts = carto_nc.split_sections(lines, 100)
        self.assertEqual(len(parts), 4)                                          # 開始角へ／ホイール／ウォーム／再現性
        self.assertEqual([p[1:3] for p in parts[1:]], [["G94", "G91"]] * 3)
        self.assertEqual([ln for p in parts for ln in move(p)], move(lines))

    def test_rotary_runs_three_programs_in_order_and_saves(self):
        day = self.day(mode="split")
        self.assertIsNone(self.go(day), day.said[-12:])
        m = day.machine
        self.assertEqual((m.started, m.resumes, m.from_middle, m.resets), ([7920, 7921, 7922], 0, 0, 0))
        self.assertNotIn(b"M00", m.programs[7920])
        self.assertEqual(self.saved(day), self.ALL)
        self.assertTrue(self.said(day, "正式に保存しました"), day.said[-8:])

    def test_b_on_a_machine_that_cannot_resume_uses_split(self):
        day = self.day(settings={carto_m00.RESULT_KEY: {"SIM35": {"result": "ng", "date": "2026-12-23 19:05"}}})
        self.assertIsNone(self.go(day), day.said[-12:])
        self.assertEqual((day.machine.started, day.machine.st_writes), ([7920, 7921, 7922], 0))
        self.assertTrue(self.said(day, "段ごとにプログラムを分ける形"))

    def test_read_worm_in_split(self):
        day = self.day(mode="split", read=True)
        day.d.s_span.setValue(0.020)
        day.d.s_div.setValue(10)
        day.d.x_read.setChecked(True)
        self.assertIsNone(self.go(day), day.said[-12:])
        self.assertEqual(day.machine.started, [7920, 7921, 7922])
        self.assertTrue(self.said(day, "正式に保存しました"), day.said[-8:])

    def test_tilt_runs_four_programs(self):
        day = self.day(mode="split", tilt=True)
        self.assertIsNone(self.go(day), day.said[-14:])
        self.assertEqual((day.machine.started, day.machine.from_middle), ([7920, 7921, 7922, 7923], 0))
        self.assertEqual(self.saved(day), [TILT + k for k in ("ホイール", "ウォーム", "再現性")])
        self.assertTrue(self.said(day, "正式に保存しました"), day.said[-8:])

    def test_missing_point_does_not_start_the_next_program(self):
        day = self.day(mode="split")
        day.carto.miss = 1
        err = self.go(day)
        self.assertEqual(getattr(err, "kind", ""), "points", day.said[-8:])
        self.assertEqual(day.machine.started, [7920])
        self.assertFalse(self.said(day, "正式に保存しました"))

    def test_unsure_start_stops_and_starts_nothing_more(self):
        """2本目が始まったか分からない: 入れ直し・別のプログラムでの続行・0° 戻しを、自動ではしない（回転も傾斜も）。"""
        for tilt in (False, True):
            for after in (0, 1):                                    # 1本目の起動でも、段の合間でも
                day = self.day(mode="split", tilt=tilt)
                day.machine.unsure_from = after
                err = self.go(day)
                self.assertEqual(getattr(err, "kind", ""), "unsure", (tilt, after, day.said[-8:]))
                self.assertEqual(day.machine.started, [7920, 7921][:after + 1], (tilt, after))
                self.assertTrue(self.said(day, "続きは自動で起動しません"), day.said[-8:])

    def test_jog_waits_for_light_as_long_as_it_takes(self):
        """機械が続きの起動を待つ形（B・C）では、光が合うまで待つ。固定の待ち（A）は今までどおり時間切れで止まる。"""
        from nd287_app import carto_dialog as D

        class Clk:
            t = 0.0

            def sleep(self, s):
                self.t += s

        class Cap:
            def __init__(self, clk, at):
                self.clk, self.at = clk, at

            def reference(self, force=False):
                return True

            def align_jog(self, dump_path=None):
                return None

            def status(self):
                return {"laser": "良好" if self.clk.t >= self.at else "光線遮断", "xr20": "接続"}

        class Client:
            def call(self, cmd, args=None, **kw):
                return {"run_flags": {"sbk": False, "dry": False, "mlk": False, "skip": False},
                        "position": {"value": {"Z": -40.0}}}.get(cmd, {"values": {"run": 0, "motion": 0}, "text": {"run": "リセット"}})
        from nd287_app import experiment_ops as E
        for patient in (True, False):
            clk, said = Clk(), []
            with mock.patch.object(E, "select_program", lambda c, n: (True, "")), mock.patch.object(E, "start_with_retry", lambda *a, **k: (True, "")):
                run = lambda: D.align_single(Client(), Cap(clk, 2000.0), 7920, -40.0, said.append, axis="Z", jog_wait=300.0,      # noqa: E731
                                             sleep=clk.sleep, clock=lambda: clk.t, patient=patient)
                if patient:
                    run()
                    self.assertGreaterEqual(clk.t, 2000.0)
                    self.assertGreater(len([s for s in said if "急がなくて大丈夫" in s]), 10)
                else:
                    with self.assertRaises(R.CartoError):
                        run()

    def test_not_enough_program_slots_uses_one_program(self):
        for left, want in ((2, [7920]), (3, [7920, 7921, 7922])):
            day = self.day(mode="split")
            orig = day.machine.call
            day.machine.call = lambda cmd, args=None, orig=orig, left=left, **kw: (
                {"remaining": left} if cmd == "prog_info" else orig(cmd, args, **kw))
            new = lambda *a, **k: {7920: "new", 7921: "new", 7922: "new"}      # noqa: E731
            with mock.patch("nd287_app.focas_ops.inspect_programs", new):
                self.assertIsNone(self.go(day), day.said[-12:])
            self.assertEqual(day.machine.started, want)
            self.assertEqual(self.saved(day), self.ALL)
            self.assertEqual(bool(self.said(day, "枠が足りないので")), left == 2)

    def test_a_reset_by_a_person_does_not_start_the_next_program(self):
        day = self.day(mode="split")
        m, orig, hit = day.machine, day.machine.call, []

        def call(cmd, args=None, **kw):
            got = m.now()
            if cmd == "status" and not hit and got is not None and got[2] > 95.0:      # 100° あたりで人がリセット
                hit.append(1)
                m.pos, m.t0, m.pending = got[2], None, []
            return orig(cmd, args, **kw)
        m.call = call
        err = self.go(day)
        self.assertEqual(getattr(err, "kind", ""), "machine", day.said[-8:])
        self.assertIn("リセットされたようです", str(err))
        self.assertEqual(m.started, [7920])

    def test_next_not_started_is_reported_and_stops(self):
        day = self.day(mode="split")
        day.machine.refuse_from = 1
        err = self.go(day)
        self.assertIsNotNone(err)
        self.assertEqual(day.machine.started, [7920])
        self.assertEqual(self.saved(day), self.ALL[:1])                          # 済んだ段は残る
        self.assertFalse(self.said(day, "正式に保存しました"))

    def test_start_next_refuses_other_angle_or_running_machine(self):
        for run, pos in ((1, 0.0), (2, 0.0), (3, 0.0), (0, 5.0)):
            calls = []

            def call(cmd, args=None, run=run, pos=pos, calls=calls, **kw):
                calls.append(cmd)
                return {"status": {"values": {"run": run, "motion": 0}, "blk": 1}, "position": {"value": {"A": pos}}}[cmd]
            ok, _ = carto_m00.start_next(type("C", (), {"call": staticmethod(call)})(), 7921, 0.0, axis="A")
            self.assertFalse(ok)
            self.assertFalse(set(calls) - {"status", "position"}, (run, pos))


class TestTryButton(Case):
    """窓の「この機械でBを試す」（軸が動かないプログラム）。"""

    def run_try(self, mode):
        day = self.day(mode="dwell")
        day.machine.resume_mode = mode
        with mock.patch("PySide6.QtWidgets.QMessageBox.information"):
            day.d._run = lambda work, hands_off=False: work()
            from tests.test_carto_whole import patch_time
            restore = patch_time(day.clk)
            cwd = os.getcwd()
            os.chdir(day.folder)
            try:
                day.d.test_m00()
            finally:
                os.chdir(cwd)
                restore()
        return day

    def test_s17_ok_is_recorded(self):
        day = self.run_try("ok")
        m = day.machine
        self.assertEqual((m.starts, m.resumes, m.resets), (1, 2, 0), day.said)
        self.assertEqual(day.d._switch_mode(), "dwell")        # 選んである物は変えない。M00 で止める形は窓で選ばせない（2026-12-23）
        self.assertIn("確かめ済み", carto_m00.result_text(carto_m00.result_of(day.d.settings, day.d._m00_cnc)))
        self.assertIsNone(m.now())
        self.assertTrue((day.folder / carto_m00.LOG_NAME).exists())

    def test_s17_burst_only(self):
        day = self.run_try("burst")
        self.assertEqual(day.machine.resumes, 2, day.said)
        self.assertTrue(day.d.settings[carto_m00.RESULT_KEY]["SIM35"]["burst"])

    def test_s17_not_taken_is_reset_and_remembered(self):
        day = self.run_try("no")
        m = day.machine
        self.assertEqual((m.resumes, m.resets, m.pending), (0, 1, []), day.said)
        self.assertEqual(day.d.settings[carto_m00.RESULT_KEY]["SIM35"]["result"], "ng")
        self.assertEqual(day.d._switch_mode(), "dwell")


class TestTiltB(Case):
    def test_s03_tilt_stops_at_start_angle_and_between_sections(self):
        day = self.day(tilt=True)
        self.assertIsNone(self.go(day), day.said[-14:])
        m = day.machine
        self.assertEqual((m.starts, m.resumes, m.from_middle), (1, 3, 0), day.said[-14:])
        self.assertNotIn(b"G04X390", m.programs[7920])
        self.assertEqual(self.saved(day), [TILT + k for k in ("ホイール", "ウォーム", "再現性")])
        self.assertTrue(self.said(day, "正式に保存しました"), day.said[-8:])

    def test_s05_tilt_falls_back_to_a(self):
        day = self.day(tilt=True)
        day.machine.resume_mode = "no"
        self.assertIsNone(self.go(day), day.said[-18:])
        self.assertEqual(self.saved(day), [TILT + k for k in ("ホイール", "ウォーム", "再現性")])
        self.assertIn(b"G04X390", day.machine.programs[7920])


class TestFinish(Case):
    def test_same_name_is_asked_and_not_overwritten(self):
        day = self.day()
        self.assertIsNone(self.go(day), day.said[-12:])
        path = next(iter(Path(day.folder / "save").rglob("*.csv")))
        before = path.read_bytes()
        day.carto.saved.clear()
        self.assertIsNone(self.go(day), day.said[-12:])
        self.assertTrue(day.overwrite)
        self.assertTrue(self.said(day, "正式な保存はしていません"), day.said[-8:])
        self.assertEqual(path.read_bytes(), before)

    def test_short_data_is_not_saved(self):
        day = self.day()
        from tests.test_carto_import import WHEEL
        problems = day.d.finish_problems([str(WHEEL)], [R.wheel(5)])
        self.assertTrue([p for p in problems if "点の数が合いません" in p], problems)
        self.assertTrue(day.d.finish_problems([], [R.wheel(10)]))


class TestJog(unittest.TestCase):
    class Jog:
        def __init__(self, at, light_at):
            self.c, self.light_at, self.taps = at, light_at, 0

        def read(self): return self.c
        def ok(self): return abs(self.c - self.light_at) < 1.0
        def tap(self, s): self.c += 0.5 * s; self.taps += 1
        def hold(self, s, sec): self.c += s * 1.54 * sec * sec

    def clock(self):
        t = [0.0]
        return dict(clock=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s))

    def test_stops_when_turned_too_far(self):
        jog, said = self.Jog(0.0, 999.0), []
        jog.hold = lambda s, sec: setattr(jog, "c", jog.c + 50.0)       # 何を押しても同じ向きに回る
        jog.tap = lambda s: setattr(jog, "c", jog.c + 0.5)
        done, _err, _sec = xr_jog.follow(jog, 20.0, say=said.append, max_seconds=900, **self.clock())
        self.assertFalse(done)
        self.assertTrue([s for s in said if "回しすぎ" in s], said)

    def test_a_passing_flash_does_not_end(self):
        jog, n = self.Jog(0.0, 999.0), [0]

        def ok():
            n[0] += 1
            return n[0] == 1                                            # 一度だけ光る
        jog.ok = ok
        done, _err, _ = xr_jog.follow(jog, 40.0, max_seconds=30, **self.clock())
        self.assertGreater(abs(jog.c), 7.0)                             # 光った所で終わらず、目標へ向かって回し続けた

    def test_remembers_direction_and_approach_ignores_light(self):
        mem = {}
        jog = self.Jog(0.0, 40.0)
        done, _e, _s = xr_jog.follow(jog, 40.0, memory=mem, **self.clock())
        self.assertTrue(done)
        self.assertEqual(mem["sign"], 1)
        jog = self.Jog(0.0, 0.0)
        done, err, _ = xr_jog.follow(jog, 40.0, approach_only=True, **self.clock())
        self.assertLessEqual(abs(err), xr_jog.FINE_BAND)


if __name__ == "__main__":
    unittest.main()
