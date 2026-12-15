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
        self.assertFalse(F.auto_next("prog_select", True, 99))                     # 入ったときもう呼んであった → 人が確かめる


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
