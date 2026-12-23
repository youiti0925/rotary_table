# -*- coding: utf-8 -*-
"""起動は、始まったか分からない時に送り直さない（2026-12-23 23号機: 0.17秒で終わる運転を見逃して、同じプログラムが3回走った）。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nd287_app import carto_nc, experiment_ops as E, switch_trial as T, tilt_center_run      # noqa: E402
from fake_client import DirectClient        # noqa: E402


class Client:
    settings = {}

    def __init__(self, *answers):
        self.answers, self.sent = list(answers), []

    def call(self, cmd, args=None, **kw):
        assert cmd == "cycle_start", cmd
        self.sent.append(dict(args or {}))
        return dict({"address": "G0007.2", "seen_on": False, "started": False, "unsure": False, "blk_moved": False, "diag": {}}, **self.answers.pop(0))


class TestStartOnce(unittest.TestCase):
    def test_unsure_is_never_sent_again(self):
        c = Client({"unsure": True})
        ok, msg = E.start_with_retry(c, expect_program=7998, sleep=lambda s: None)
        self.assertFalse(ok)
        self.assertEqual(len(c.sent), 1)
        self.assertIn("送り直していません", msg)
        self.assertNotIn("運転は始まっていません", msg)              # この文があると、呼ぶ側が人に起動ボタンを頼む

    def test_surely_not_started_is_sent_once_more(self):
        c = Client({}, {"started": True})
        self.assertTrue(E.start_with_retry(c, expect_program=7998, sleep=lambda s: None)[0])
        self.assertEqual([bool(a.get("burst")) for a in c.sent], [True, True])

    def test_started_is_not_sent_again(self):
        c = Client({"started": True})
        self.assertTrue(E.start_with_retry(c, sleep=lambda s: None)[0])
        self.assertEqual(len(c.sent), 1)

    def test_programs_that_write_or_wait_outlast_the_start_signal(self):
        """アプリが作る短いプログラムは、信号を続けて書く間（最長1秒）より長く走る。"""
        lines = T.g10_lines(7998, [(20, None, "4")])
        self.assertLess(lines.index("G04X3."), lines.index("G10L52"))
        for ls in (lines, carto_nc.m00_test_lines(7999)):
            first = next(ln for ln in ls if not ln.startswith(("%", "O")))
            self.assertGreaterEqual(float(first[4:]), 2.0)

    def test_center_run_asks_to_look_before_pressing(self):
        c = Client({"unsure": True})
        run = tilt_center_run.__dict__[next(k for k, v in tilt_center_run.__dict__.items() if hasattr(v, "_focas_start"))]
        me = type("M", (), {"settings": {}, "client": c})()
        mode, msg, moved = run._focas_start(me)
        self.assertEqual((mode, moved, len(c.sent)), ("manual", False, 1))
        self.assertIn("まだ動いていない時だけ", msg)



class TestLostAnswer(unittest.TestCase):
    def test_no_answer_is_unsure_and_not_sent_again(self):
        """信号を入れた後に機械の返事が切れた: 動いたか分からないので入れ直さない。"""
        from nd287_app import focas_client

        class Dead:
            n = 0

            def call(self, cmd, args=None, **kw):
                self.n += 1
                raise focas_client.FocasError("timeout", "時間切れ")
        c = Dead()
        ok, msg = E.start_with_retry(c, sleep=lambda s: None)
        self.assertFalse(ok)
        self.assertTrue(E.is_unsure(msg))
        self.assertEqual(c.n, 1)

    def test_first_failure_is_told_and_changes_are_kept(self):
        said = []
        c = DirectClient(scenario={"status": {"aut": 1}, "st_ignored": True})
        c.connect()
        r = {}
        E.start_with_retry(c, say=said.append, sleep=lambda s: None, result=r)
        self.assertTrue(any("1回目の起動が受け付けられませんでした" in s and "診断" in s for s in said), said)
        self.assertIn("since_select", r["diag"])
        self.assertTrue(r["diag"]["trace"])


class TestHoldLeft(unittest.TestCase):
    """*SP(G8.5)=0 の時は、起動の信号を入れる前に断る。*SP は書かない（2026-12-23 23号機 19:14）。"""

    def test_refused_before_writing(self):
        c = DirectClient(scenario={"status": {"aut": 1}, "pmc": {("G", 8): 0x11}})
        c.connect()
        ok, msg = E.start_with_retry(c, sleep=lambda s: None)
        self.assertFalse(ok)
        self.assertIn("操作盤の起動ボタンを1回押してください", msg)
        self.assertEqual(c.lib.pmc_writes, [])


if __name__ == "__main__":
    unittest.main()
