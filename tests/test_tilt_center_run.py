import unittest
from nd287_app import tilt_center_run as R


class Stub:
    def __init__(self, seq):
        self.seq, self.i, self.calls = seq, 0, []

    def call(self, cmd, args=None):
        self.calls.append(cmd)
        v = self.seq[min(self.i, len(self.seq) - 1)]
        self.i += 1
        return {"values": v}


def st(run=1, motion=0, aut=1, emergency=0, alarm=0):
    return dict(run=run, motion=motion, aut=aut, emergency=emergency, alarm=alarm)


class Clock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


def runner(seq, configured=True, press_ok=True):
    c = Clock()
    pressed = []
    cl = Stub(seq)
    r = R.Runner(cl, {}, press=lambda s: (pressed.append(1) or press_ok, "x"),
                 configured=lambda s: configured, sleep=c.sleep, clock=c.now)
    return r, cl, pressed


class RunnerTest(unittest.TestCase):
    def test_bot_press_then_started_then_stopped(self):
        r, cl, pressed = runner([st(), st(), st(run=3, motion=1), st(run=3, motion=1), st(run=2), st(run=2)])
        res = r.step()
        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "bot")
        self.assertEqual(len(pressed), 1)
        self.assertNotIn("cnc_start", cl.calls)
        self.assertTrue(all(c == "status" for c in cl.calls))

    def test_not_configured_falls_back_to_manual(self):
        r, _, pressed = runner([st(), st(run=3), st(run=2), st(run=2)], configured=False)
        res = r.step()
        self.assertEqual(res["mode"], "manual")
        self.assertEqual(pressed, [])
        self.assertTrue(res["ok"])

    def test_press_failed_falls_back_to_manual(self):
        r, _, pressed = runner([st(), st(run=3), st(run=2), st(run=2)], press_ok=False)
        res = r.step()
        self.assertEqual(res["mode"], "manual")
        self.assertIn("起動ボタンを押してください", res["note"])

    def test_refuses_when_busy_or_estop(self):
        for bad in (st(run=3), st(emergency=1), st(alarm=1)):
            r, _, pressed = runner([bad])
            res = r.step()
            self.assertFalse(res["ok"])
            self.assertEqual(pressed, [])

    def test_never_started(self):
        r, _, _ = runner([st()])
        res = r.step(start_wait=2.0)
        self.assertFalse(res["ok"])
        self.assertFalse(res["started"])

    def test_alarm_after_stop(self):
        r, _, _ = runner([st(), st(run=3), st(run=2, alarm=1), st(run=2, alarm=1)])
        self.assertFalse(r.step()["ok"])


if __name__ == "__main__":
    unittest.main()
