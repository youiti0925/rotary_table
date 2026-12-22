# -*- coding: utf-8 -*-
"""CARTO通し測定を、窓の「始める」から最後まで、偽の機械・偽の CARTO・偽の XR20 で回す試験（2026-12-21 ゆうさん「対策しろ」）。
本物の CartoRunDialog.start() の中身（点検→送る→0°→リファレンス→起動→開始角→ジョグ→ホイール→ウォーム→再現→保存、
止まった時の自動の立て直し、「失敗した段だけ」のやり直し）を通す。時計は偽物で、待ちは一瞬で進む。"""
import inspect
import time as _time
import types
import unittest
from unittest import mock

from PySide6 import QtWidgets

from nd287_app import carto_app, carto_dialog as D, carto_flow as F, carto_reset, carto_run as R, experiment_ops, xr_jog
from nd287_app import carto_m00, carto_read, carto_nc


class Err(Exception):
    def __init__(self, kind, message="x"):
        super().__init__(message)
        self.kind, self.message = kind, message


class Clock:
    def __init__(self):
        self.t = 0.0

    def sleep(self, s):
        self.t += s

    def monotonic(self):
        return self.t


def wrap(x):
    return (x + 180.0) % 360.0 - 180.0


class World:
    """機械（時計で動く）・XR20 のカウンター・CARTO の画面をまとめた偽の世界。"""
    HOLD = 390.0

    def __init__(self, first=-40.0, points=(3, 3, 3)):
        self.clk = Clock()
        self.first, self.points = first, points
        self.all_points = points
        self.fail_if = None                     # 関数(世界)→真のとき CARTO が失敗画面になる
        self.start_t, self.kind = None, None
        self.pos0 = 0.0
        self.counter = 360.0                    # XR20 のカウンターは1周を超えている（機械 0° ＝ カウンター 360°）
        self.base0 = 360.0
        self.sent, self.saved, self.calls = {}, [], []
        self.sent_log = []                      # 送ったプログラムの順（0° 戻しの短い物・測定プログラムの送り直しが見える）
        self.selected = 2
        self.xr20 = "接続"
        self.state = ""
        self.jog_log, self.referenced = [], 0
        self.fail_state_at_section = None       # この番号の区切りで CARTO が失敗画面になる
        self.section = -1
        self.sbk = False
        self.st_refused = 0                     # この回数だけ起動を受け付けない

    def timeline(self):
        if self.kind == "zero":
            return [(3.0, "move", "to0")]
        out = [(5.0 if abs(self.pos0 - self.first) > 0.5 else 0.2, "move", "tofirst"), (self.HOLD, "dwell", None)]
        for i, n in enumerate(self.points):
            for _ in range(n):
                out += [(1.0, "move", None), (3.5, "dwell", None)]
            if i + 1 < len(self.points):
                out.append((150.0, "dwell", None))
        return out

    def phase(self):
        if self.start_t is None:
            return None
        dt, acc = self.clk.t - self.start_t, 0.0
        for n, (length, motion, mv) in enumerate(self.timeline()):
            if dt < acc + length:
                return n, motion, mv, dt - acc
            acc += length
        return "end"

    def angle(self):
        ph = self.phase()
        if ph == "end":
            self.pos0 = 0.0
            self.start_t = None
            return self.pos0
        if ph is None:
            return self.pos0
        n, motion, mv, into = ph
        if mv == "to0":
            return self.pos0 * (1 - into / 3.0)
        if mv == "tofirst":
            return self.pos0 + (self.first - self.pos0) * min(1.0, into / 5.0)
        return self.first

    def call(self, cmd, args=None, **kw):
        self.calls.append(cmd)
        if cmd == "status":
            self.angle()
            ph = self.phase()
            running = ph is not None
            m = ph[1] if running else None
            return {"values": {"run": 3 if running else 0, "motion": 1 if m == "move" else 0, "emergency": 0, "alarm": 0, "aut": 1},
                    "text": {"run": "運転中" if running else "リセット", "motion": ("ドウェル" if m == "dwell" else "移動") if running else "停止",
                             "alarm": "なし", "emergency": "なし"}, "blk": ph[0] if running else 0}
        if cmd == "position":
            return {"value": {args["axis"]: round(self.angle(), 4)}}
        if cmd == "reset":
            self.pos0 = self.angle()
            self.start_t = None
            return {"reset_done": True, "before": {"run": 0, "motion": 0}, "after": {"run": 0, "motion": 0}}
        if cmd == "prog_select":
            self.selected = int(args["number"])
            return {"selected": True, "before": {"main": 2}, "after": {"main": self.selected}}
        if cmd == "prog_number":
            return {"main": self.selected, "running": self.selected}
        if cmd == "run_flags":
            return {"sbk": self.sbk, "dry": False, "mlk": False, "skip": False}
        if cmd == "cycle_start":
            if args and args.get("expect_program") not in (None, self.selected):
                raise Err("not_ready", f"起動しません: O{args['expect_program']} が選ばれていません（いま O{self.selected}）")
            if self.st_refused > 0 and not (args or {}).get("burst"):
                self.st_refused -= 1
                return {"address": "G7.2", "seen_on": False, "started": False, "diag": {}}
            data = self.sent.get(self.selected, b"")
            self.kind = "zero" if b"RETURN ZERO" in data else "measure"
            self.pos0 = self.angle()
            self.start_t = self.clk.t
            self.clk.sleep(1.0)                          # 本物のヘルパーは ST を 0.5〜1 秒保持して、動き出すのを読んでから返る
            return {"address": "G7.2", "seen_on": True, "started": True, "diag": {}}
        if cmd == "identify":
            return {"cnc_id": "ID", "axis_names": ["X", "Y", "Z"]}
        raise AssertionError("偽の機械が知らない命令: " + cmd)

    def light_ok(self):
        return abs(wrap(self.counter - self.base0 - self.angle())) < 1.5 and self.xr20 != "切断"

    def cap_status(self):
        laser = "OK" if self.light_ok() else "光線遮断"
        st = self.state
        if (self.fail_if and self.fail_if(self) and self.phase() not in (None, "end") and self.phase()[0] >= 4) or self.fail_state_at_section is not None and self.section in (self.fail_state_at_section if isinstance(self.fail_state_at_section, tuple) else (self.fail_state_at_section,)) and self.phase() not in (None, "end") \
                and self.phase()[0] >= 4 + 2 * 0:
            st = "テストが失敗しました"
        return {"message": "", "state": st, "xr20": self.xr20, "laser": laser}


class FakeClient:
    def __init__(self, w):
        self.w = w

    def call(self, cmd, args=None, **kw):
        return self.w.call(cmd, args)

    def close(self):
        pass


class FakeCap:
    def __init__(self, w):
        self.w, self.sleep = w, w.clk.sleep

    def release(self): pass
    def status(self): return self.w.cap_status()
    def reference(self, **kw):
        self.w.referenced += 1
        self.w.base0 = self.w.counter
        return True
    def set_targets(self, c): self.w.section += 1
    def set_tolerance(self, c): pass
    def table(self): return None
    def abort(self): return False
    def recover_home(self, say=lambda t: None): pass
    def start(self, timeout=180): self.w.state = "オーバーランを待っています"

    def wait_state(self, text, timeout):
        if self.w.cap_status()["state"] == "テストが失敗しました":
            raise R.CartoError("failed", "CARTO が失敗しました")
        self.w.state = text
        return text

    def save(self, title): self.w.saved.append(title)

    def align_jog(self, dump_path=None):
        w = self.w

        class Jog:
            def read(s): return round(w.counter, 2)
            def ok(s): return w.light_ok()
            def tap(s, sign): w.counter += 0.5 * sign; w.jog_log.append(("tap", sign)); w.clk.sleep(0.25)

            def hold(s, sign, sec):
                dist = 1.54 * sec * sec
                while dist > 0 and not w.light_ok():
                    step = min(0.3, dist)
                    w.counter += sign * step
                    dist -= step
                w.jog_log.append(("hold", sign, sec))
                w.clk.sleep(sec)
        return Jog()


def patch_time(clk):
    """時間を偽物にする。関数の引数の既定値（sleep=time.sleep など）も差し替える。戻り: 元に戻す関数。"""
    fake = types.SimpleNamespace(monotonic=clk.monotonic, sleep=clk.sleep, strftime=_time.strftime, time=_time.time)
    mods = [D, F, R, carto_reset, experiment_ops, xr_jog, carto_m00]
    undo = []
    for m in mods:
        if hasattr(m, "time"):
            undo.append((m, "time", m.time))
            m.time = fake
        for obj in list(vars(m).values()):
            funcs = [obj] if inspect.isfunction(obj) else [v for v in vars(obj).values() if inspect.isfunction(v)] if inspect.isclass(obj) else []
            for fn in funcs:
                if fn.__defaults__:
                    new = tuple(fake.sleep if d is _time.sleep else fake.monotonic if d is _time.monotonic else d for d in fn.__defaults__)
                    if new != fn.__defaults__:
                        undo.append((fn, "__defaults__", fn.__defaults__))
                        fn.__defaults__ = new
                if fn.__kwdefaults__:
                    new = {k: (fake.sleep if d is _time.sleep else fake.monotonic if d is _time.monotonic else d) for k, d in fn.__kwdefaults__.items()}
                    if new != fn.__kwdefaults__:
                        undo.append((fn, "__kwdefaults__", dict(fn.__kwdefaults__)))
                        fn.__kwdefaults__ = new

    def restore():
        for o, a, v in reversed(undo):
            setattr(o, a, v)
    return restore


class Base(unittest.TestCase):
    def make(self, w):
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        d = D.CartoRunDialog(None, {"carto_jog_wait": 300.0}, "RT-283,F", "266492")
        d.c_kind.setCurrentText("傾斜")
        d.c_loop.setCurrentText("セミクロ")
        d.e_axis.setText("Z")
        d.x_launch.setChecked(True)
        d.s_number.setValue(7920)
        d.s_start.setValue(-40)
        d.s_end.setValue(40)
        d.s_wheel.setValue(20)
        d.said_log = []
        d.said.connect(d.said_log.append)
        d._run = lambda work, hands_off=False: work()
        d._confirm = lambda text: True
        d._connect = lambda: FakeClient(w)
        d._capture = lambda settle: FakeCap(w)
        d._export_work = lambda: None
        def fake_send(client, data, nums, number):
            kind = "zero" if b"RETURN ZERO" in data else "measure"
            if kind == "measure" and "measure" in w.sent_log:       # 送り直し: 残りの段だけのプログラム（c_from が画面で選んだ段）
                k = d.c_from.currentIndex()
                w.points = tuple(w.all_points[i] for i, _ in d.kinds() if i >= k and (getattr(d, "only", None) is None or i in d.only))
                w.first = d.chosen()[0][0].first
                w.section, w.state = -1, ""
            w.sent[number] = data
            w.sent_log.append(kind)
            return True, "ok"
        d._send_data = fake_send

        def watch(client, say):
            wt = F.MachineWatch(client, clock=w.clk.monotonic, sleep=w.clk.sleep, say=say)
            wt.axis = "Z"
            return wt
        d._watch = watch
        d._xr20_to_zero = lambda cap, say: setattr(w, "counter", w.counter if abs(wrap(w.counter - w.base0)) < 1 else w.base0)
        self.addCleanup(d.close)
        return d

    def start(self, d, w, **kw):
        restore = patch_time(w.clk)
        self.addCleanup(restore)
        import os, tempfile
        cwd, tmp = os.getcwd(), tempfile.mkdtemp()
        os.chdir(tmp)                                   # 窓が「CARTOの表示の記録.txt」などを現在の場所に書くので、一時の場所で回す
        self.addCleanup(lambda: os.chdir(cwd))
        with mock.patch.object(carto_app, "open_explore", lambda **k: None), mock.patch.object(carto_app, "open_capture", lambda **k: None), \
                mock.patch.object(carto_app, "close_all", lambda **k: None):
            try:
                d.start(**kw)
                err = None
            except Exception as e:
                err = e
        restore()
        return err


class TestWhole(Base):
    def test_all_the_way_through(self):
        w = World()
        d = self.make(w)
        err = self.start(d, w)
        self.assertIsNone(err, d.said_log[-5:])
        self.assertEqual(len(w.saved), len(d.titles()), (w.saved, d.said_log[-6:]))
        self.assertGreaterEqual(w.referenced, 1)
        self.assertIn("cycle_start", w.calls)
        self.assertTrue(any(k[0] == "hold" for k in w.jog_log) or w.jog_log)
        self.assertNotIn("reset", w.calls)                         # 普通に始める時は機械にリセットを出さない

    def test_normal_start_when_not_at_zero_stops_without_touching_machine(self):
        w = World()
        w.pos0 = -40.0
        d = self.make(w)
        self.start(d, w)
        self.assertNotIn("reset", w.calls)
        self.assertNotIn("cycle_start", w.calls)
        self.assertEqual(w.saved, [])

    def test_single_block_on_stops_before_anything_moves(self):
        w = World()
        w.sbk = True
        d = self.make(w)
        self.start(d, w)
        self.assertNotIn("cycle_start", w.calls)
        self.assertNotIn("reset", w.calls)

    def test_start_not_accepted_is_retried_with_burst_then_goes(self):
        w = World()
        w.st_refused = 1
        d = self.make(w)
        err = self.start(d, w)
        self.assertIsNone(err, d.said_log[-5:])
        self.assertEqual(len(w.saved), len(d.titles()))

    def test_failure_in_second_section_recovers_to_zero_and_retry_step_measures_only_the_rest(self):
        """ウォームで2回続けて失敗（自動の1回でも直らない）→止まって 0° へ戻る→人が「失敗した段だけ」を押すと残りだけ測る。"""
        w = World()
        w.fail_if = lambda x: (x.sent_log.count("measure") == 1 and x.section == 1) or (x.sent_log.count("measure") == 2 and x.section == 0)
        d = self.make(w)
        self.start(d, w)
        self.assertEqual(w.saved, [d.titles()[0]])                        # ホイールは保存済み
        self.assertIn("reset", w.calls)                                   # 動き出した後の失敗は止めて 0° へ戻す
        self.assertEqual(w.sent_log[-1], "measure")                       # 止めたあと、測定プログラムを送り直した（やり直せる状態）
        self.assertAlmostEqual(w.angle(), 0.0, places=1)
        self.assertEqual(d.c_from.currentIndex(), 1)                      # 次は止まった段から
        w.fail_if = None
        err = self.start(d, w, retry="step")
        self.assertIsNone(err, d.said_log[-5:])
        self.assertEqual(w.saved, d.titles())                             # ホイールは測り直さず、残りだけ増えた

    def test_error_before_machine_moves_does_no_reset(self):
        w = World()
        w.xr20 = "切断"
        d = self.make(w)
        orig = FakeCap.recover_home

        def bad(self_, say=lambda t: None):
            raise R.CartoError("screen", "CARTO が始められる画面ではありません")
        with mock.patch.object(FakeCap, "recover_home", bad):
            self.start(d, w)
        self.assertNotIn("reset", w.calls)
        self.assertNotIn("cycle_start", w.calls)


if __name__ == "__main__":
    unittest.main()
