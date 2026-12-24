# -*- coding: utf-8 -*-
"""はじめてモード「操作性の案4」: 呼び出したプログラム番号と、早送りオーバーライドを機械から読む。

偽の機械での試験。実機（23号機）では未確認:
・cnc_rdprgnum の構造体の並び（short dummy[2]・long data・long mdata）
・早送り PMC G0014 の下2ビット（ROV1・ROV2）が、この機械のラダーでも標準どおりか
"""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from nd287_app import easy_flow as F, easy_machine, focas_helper as H   # noqa: E402
from fake_fwlib import FakeFwlib   # noqa: E402


def S(prog=None, rapid=None, online=True):
    return F.machine_state({"values": {"aut": 1, "run": 0, "emergency": 0, "alarm": 0}}, [], online=online, prog=prog, rapid=rapid)


class TestHelper(unittest.TestCase):
    def test_prog_number_reads_main_and_running(self):
        lib = FakeFwlib(scenario={"main_prog": 9011, "running_prog": 9012})
        hp = H.Helper(lib, sleep=lambda s: None)
        events = []
        r = hp.handle({"id": 1, "cmd": "connect", "args": {"host": "127.0.0.1"}}, events.append)
        self.assertTrue(r["ok"])
        r = hp.handle({"id": 2, "cmd": "prog_number", "args": {}}, events.append)
        self.assertTrue(r["ok"], r)
        self.assertEqual((r["result"]["main"], r["result"]["running"]), (9011, 9012))
        self.assertIn("cnc_rdprgnum", lib.calls)


class TestFlow(unittest.TestCase):
    def test_rapid_from_g14(self):
        self.assertEqual([F.rapid_from_g14(b) for b in (0, 1, 2, 3, 0xFC | 2)], [100, 50, 25, 0, 25])

    def test_prog_called(self):
        ctx = {"programs": [9011, 9012]}
        track = {"prog": F.expected_prog(ctx)}
        self.assertEqual(track["prog"], 9011)
        self.assertTrue(F.is_done("prog_called", S(prog=9011), track))
        self.assertFalse(F.is_done("prog_called", S(prog=1), track))
        self.assertFalse(F.is_done("prog_called", S(prog=None), track))        # 読めない → 人が押す
        self.assertFalse(F.is_done("prog_called", S(prog=9011), {"prog": None}))
        self.assertEqual(F.watch_line("prog_select", S(prog=9011), ctx)[0], "ok")
        k, t = F.watch_line("prog_select", S(prog=1), ctx)
        self.assertEqual(k, "wait")
        self.assertIn("O9011", t)
        self.assertIsNone(F.watch_line("prog_select", S(prog=None), ctx))
        self.assertIsNone(F.watch_line("prog_select", S(online=False), ctx))

    def test_rapid_is_shown_but_does_not_advance_unless_trusted(self):
        st = S(rapid=25)
        self.assertFalse(F.done_now("override", st, {}, {}))                      # 既定: 信用しない → 自動で進めない
        self.assertTrue(F.done_now("override", st, {"rapid_trusted": True}, {}))
        self.assertFalse(F.done_now("override", S(rapid=100), {"rapid_trusted": True}, {}))
        self.assertEqual(F.watch_line("override", S(rapid=25), {})[0], "ok")
        self.assertIn("目で確かめて", F.watch_line("override", S(rapid=25), {})[1])
        self.assertNotIn("目で確かめて", F.watch_line("override", S(rapid=25), {"rapid_trusted": True})[1])
        k, t = F.watch_line("override", S(rapid=100), {})
        self.assertEqual(k, "stop")
        self.assertIn("オイル", t)
        self.assertEqual(F.watch_line("override", S(rapid=50), {})[0], "wait")
        self.assertIsNone(F.watch_line("override", S(rapid=None), {}))

    def test_steps_stay_manual_without_detect(self):
        # 機械から読めなくても、これまでどおり人が「やりました」で進める（detect を付けていない）
        for sid in ("prog_select", "override"):
            self.assertFalse(F.step(sid).get("detect"), sid)
            self.assertTrue(F.step(sid).get("read"), sid)

    def test_auto_next_for_read_steps(self):
        self.assertTrue(F.auto_next("prog_select", False, F.AUTO_NEXT_TICKS))
        self.assertTrue(F.auto_next("prog_select", True, 99))                      # 入ったときもう呼んである（アプリが選んだ）→ そのまま進む（12-24 ゆうさん「できる事をさせるな」。早送りは人が確かめる）


class TestPoller(unittest.TestCase):
    def test_reads_only_while_asked(self):
        calls = []

        class C:
            def call(self, cmd, args=None, **k):
                calls.append((cmd, args))
                if cmd == "identify":
                    return {"axis_names": ["X", "Y", "Z", "B"]}
                if cmd == "status":
                    return {"values": {"aut": 1, "run": 0, "emergency": 0, "alarm": 0}}
                if cmd == "prog_number":
                    return {"main": 9011, "running": 0}
                if cmd == "pmc_read":
                    return {"bytes": [2]}
                return {}

            def close(self):
                pass
        p = easy_machine.MachinePoller({"focas_host": "127.0.0.1"}, lambda st: C(), port_open=lambda *a, **k: True)
        st = p.poll_once()
        self.assertIsNone(st["prog_main"])
        self.assertIsNone(st["rapid"])
        self.assertFalse([c for c in calls if c[0] == "prog_number"])
        p.want_read({"prog", "rapid"})
        st = p.poll_once()
        self.assertEqual(st["prog_main"], 9011)
        self.assertEqual(st["rapid"], 25)
        self.assertIn(("pmc_read", {"area": "G", "start": 14, "end": 14}), calls)
        p.want_read(())
        self.assertIsNone(p.poll_once()["prog_main"])


if __name__ == "__main__":
    unittest.main()


class TestExeprgname(unittest.TestCase):
    """2026-12-21 18号機(31i-MA 92.0): cnc_rdprgnum の値が合わず、cnc_exeprgname は O7920 と返る。"""

    def run_cmd(self, scenario, cmd="prog_number", args=None):
        lib = FakeFwlib(scenario=scenario)
        hp = H.Helper(lib, sleep=lambda s: None)
        ev = []
        self.assertTrue(hp.handle({"id": 1, "cmd": "connect", "args": {"host": "127.0.0.1"}}, ev.append)["ok"])
        return hp.handle({"id": 2, "cmd": cmd, "args": args or {}}, ev.append)

    GARBAGE = "00000000" + "1ef0ff1e" + "1ef0ff1e" + "00000000"    # 18号機の生の値（f01e が並ぶ）に近い、番号として読めない値

    def test_exeprgname_preferred_when_rdprgnum_is_garbage(self):
        r = self.run_cmd({"exeprg_name": "O7920", "rdprgnum_raw": self.GARBAGE})
        self.assertTrue(r["ok"], r)
        self.assertEqual((r["result"]["main"], r["result"]["source"]), (7920, "exeprgname"))
        self.assertIsNone(r["result"]["running"])

    def test_path_name_and_fallback_to_rdprgnum(self):
        r = self.run_cmd({"exeprg_name": "//CNC_MEM/USER/PATH1/O0123"})
        self.assertEqual(r["result"]["main"], 123)
        r = self.run_cmd({"main_prog": 9011, "running_prog": 9012})          # exeprgname が使えない機械は今までどおり
        self.assertEqual((r["result"]["main"], r["result"]["running"], r["result"]["source"]), (9011, 9012, "rdprgnum"))

    def test_unreadable_is_none_and_select_is_unverified(self):
        r = self.run_cmd({"rdprgnum_raw": self.GARBAGE})
        self.assertIsNone(r["result"]["main"])
        r = self.run_cmd({"rdprgnum_raw": self.GARBAGE, "search_ignored": True}, "prog_select", {"number": 7920, "approved": True})
        self.assertTrue(r["ok"], r)
        self.assertEqual((r["result"]["selected"], r["result"]["verified"]), (True, False))

    def test_select_verified_with_exeprgname(self):
        r = self.run_cmd({"exeprg_name": None, "main_prog": 0, "rdprgnum_raw": self.GARBAGE}, "prog_select",
                         {"number": 7920, "approved": True})
        self.assertEqual((r["result"]["selected"], r["result"]["verified"]), (True, True))
        r = self.run_cmd({"exeprg_name": "O1", "search_ignored": True, "rdprgnum_raw": self.GARBAGE}, "prog_select",
                         {"number": 7920, "approved": True})
        self.assertEqual((r["result"]["selected"], r["result"]["verified"]), (False, True))


class TestStallInEasyMode(unittest.TestCase):
    def test_poller_reports_stall_reason_and_watch_line_shows_it(self):
        from nd287_app import easy_machine
        P = easy_machine.MachinePoller({}, client_factory=lambda st: None, port_open=lambda *a, **k: True)

        class C:
            def call(self, name, args=None):
                a, s = args["area"], args["start"]
                return {"bytes": {("G", 7): [0, 0xFF, 0, 0, 0, 0xFF], ("G", 44): [0], ("G", 130): [0xFF], ("G", 124): [0],
                                  ("F", 0): [0], ("F", 110): [0]}[(a, s)]}
        P._client, P._axis_names = C(), ["X", "Y", "Z"]
        st = {"values": {"run": 3, "motion": 1}, "blk": 5}
        self.assertEqual(P._read_stall(st, now=100.0), "")
        self.assertEqual(P._read_stall(st, now=104.0), "")                      # まだ 8 秒経っていない
        self.assertIn("0%", P._read_stall(st, now=109.0))
        self.assertEqual(P._read_stall({"values": {"run": 3, "motion": 1}, "blk": 6}, now=110.0), "")   # 進んだら消える
        self.assertEqual(P._read_stall({"values": {"run": 3, "motion": 2}, "blk": 6}, now=130.0), "")   # ドウェルは待ちなので言わない
        state = F.machine_state({"values": {"aut": 1, "run": 3, "emergency": 0, "alarm": 0}}, [], online=True, stall="運転中なのに…0%")
        self.assertEqual(F.OFFLINE["stall"], "")
        self.assertIn("0%", state["stall"])


class TestStallInNormalScreen(unittest.TestCase):
    """通常画面の測定中: FOCAS で機械が見えていて取込中のときだけ読みに行く（表示器だけなら読まない）。"""

    def test_poller_only_while_capturing_with_host(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets
        from nd287_app import gui
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        import copy, tempfile
        from pathlib import Path
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        tmp = tempfile.TemporaryDirectory()
        t = Path(tmp.name)
        st = copy.deepcopy(DEFAULTS)
        st.update(focas_auto_find=False, save_root=str(t / "s"), bs_save_root="", webapp_sync_enabled=False,
                  user_rotary_csv=str(t / "r.csv"), user_tilt_csv=str(t / "t.csv"),
                  user_rotary_repeat_csv=str(t / "rr.csv"), user_tilt_repeat_csv=str(t / "tr.csv"))
        w = gui.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        made = []

        class FakePoller:
            def __init__(self, settings, **k):
                made.append(self)
                self.started = self.stopped = False
                self.axis = None
                self.st = {}
            def want_stall(self, a): self.axis = a
            def start(self): self.started = True
            def stop(self): self.stopped = True
            def state(self): return self.st
        from nd287_app import easy_machine
        orig = easy_machine.MachinePoller
        easy_machine.MachinePoller = FakePoller
        try:
            cap = {"v": False}
            w.is_capturing = lambda: cap["v"]
            w._focas_watch_host = ""
            cap["v"] = True
            w._sync_stall_poller()
            self.assertEqual(made, [])                       # 機械が見えていない（表示器だけ）→ 読まない
            w._focas_watch_host = "192.168.1.1"
            cap["v"] = False
            w._sync_stall_poller()
            self.assertEqual(made, [])                       # 取込中でない → 読まない
            cap["v"] = True
            w._sync_stall_poller()
            self.assertEqual(len(made), 1)
            self.assertTrue(made[0].started)
            w._sync_stall_poller()
            self.assertEqual(len(made), 1)                   # 2回目は作らない
            made[0].st = {"stall": "運転中なのに軸が動いていません。考えられる理由: 0%"}
            self.assertIn("0%", w._stall_text())
            cap["v"] = False
            w._sync_stall_poller()
            self.assertTrue(made[0].stopped)
            self.assertEqual(w._stall_text(), "")
        finally:
            easy_machine.MachinePoller = orig
            w.close()
            w.deleteLater()
            from PySide6 import QtCore
            app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
            tmp.cleanup()
