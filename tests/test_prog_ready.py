# -*- coding: utf-8 -*-
"""測る直前のプログラム用意（2026-12-20 ゆうさん「プログラムはやる時までに準備して」）。
選ばれている→何もしない／機械にある→選ぶだけ／無い→控えを取って送って選ぶ／違う中身がある→入れ替えず理由。運転開始はしない。"""
import tempfile
import unittest

from fake_client import DirectClient
from nd287_app import easy_machine_in as M
from nd287_app import fanuc
from nd287_app import focas_ops as O

EOB = fanuc.DEFAULT_EOB
FOLDER = "//CNC_MEM/USER/PATH1/"


def prog(n, body="G90"):
    return fanuc.nc_bytes(f"%\nO{n:04d}(ND287 TEST BUNKATSU)\n{body}\nM30\n%\n", EOB)


def plan_for(n, body="G90"):
    return {"problems": [], "programs": [{"numbers": [n], "nc": prog(n, body)}]}


class TestEnsureReady(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.c = DirectClient({}).connect()
        self.addCleanup(self.c.close)
        self.st = {"focas_backup_dir": self.tmp.name}

    def go(self, n, plan=None):
        return M.ensure_program_ready(self.c, self.st, n, plan=plan, host="127.0.0.1", port=8193)

    def test_already_selected_does_nothing(self):
        self.c.lib.sc["main_prog"] = 7950
        r = self.go(7950)
        self.assertEqual(r["state"], "already")
        self.assertEqual(getattr(self.c.lib, "searched", []), [])

    def test_missing_program_is_backed_up_sent_and_selected(self):
        r = self.go(7950, plan_for(7950))
        self.assertEqual(r["state"], "sent", r)
        self.assertEqual(self.c.lib.sc["main_prog"], 7950)
        self.assertIn(FOLDER + "O7950", self.c.machine.programs)
        self.assertNotIn("cycle_start", self.c.calls)             # 運転は始めない

    def test_existing_program_is_only_selected(self):
        self.go(7950, plan_for(7950))
        self.c.lib.sc["main_prog"] = 1
        before = self.c.calls.count("prog_write")
        r = self.go(7950, plan_for(7950))
        self.assertEqual(r["state"], "selected", r)
        self.assertEqual(self.c.lib.sc["main_prog"], 7950)
        self.assertEqual(self.c.calls.count("prog_write"), before)  # 書かない

    def test_different_content_is_not_replaced(self):
        self.go(7950, plan_for(7950))
        self.c.lib.sc["main_prog"] = 1
        r = self.go(7950, plan_for(7950, body="G91"))
        self.assertEqual(r["state"], "blocked", r)
        self.assertEqual(self.c.lib.sc["main_prog"], 1)

    def test_missing_without_plan_is_blocked_with_reason(self):
        r = self.go(7951)
        self.assertEqual(r["state"], "blocked")
        self.assertIn("O7951", r["text"])

    def test_running_machine_is_not_touched(self):
        self.c.machine.status["run"] = 3
        r = self.go(7950, plan_for(7950))
        self.assertEqual(r["state"], "blocked", r)
        self.assertNotIn(FOLDER + "O7950", self.c.machine.programs)


class TestRunExclusive(unittest.TestCase):
    def test_pauses_and_resumes_poller(self):
        from nd287_app.easy_machine import MachinePoller
        clients = []

        def factory(st):
            c = DirectClient({})
            clients.append(c)
            return c
        p = MachinePoller({"focas_host": "127.0.0.1"}, factory, port_open=lambda *a, **k: True)
        got = p.run_exclusive(lambda cl, host, port: (host, port))
        self.assertEqual(got, ("127.0.0.1", 8193))
        self.assertFalse(p._paused.is_set())


if __name__ == "__main__":
    unittest.main()
