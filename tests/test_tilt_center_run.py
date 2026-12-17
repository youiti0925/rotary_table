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


BK = dict(backup_info={"complete": True, "cnc_id": "X"}, cnc_id="X")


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
                 configured=lambda s: configured, sleep=c.sleep, clock=c.now, **BK)
    return r, cl, pressed


class FocasStub(Stub):
    def __init__(self, seq, start_result=None, start_error=None):
        super().__init__(seq)
        self.start_result, self.start_error = start_result, start_error
        self.started_args = None

    def call(self, cmd, args=None):
        if cmd == "cycle_start":
            self.calls.append(cmd)
            self.started_args = args
            if self.start_error:
                raise RuntimeError(self.start_error)
            return self.start_result
        return super().call(cmd, args)


def focas_runner(client):
    c = Clock()
    pressed = []
    r = R.Runner(client, {}, method="focas", press=lambda s: (pressed.append(1) or True, "x"),
                 configured=lambda s: True, sleep=c.sleep, clock=c.now, **BK)
    return r, pressed


class RunnerTest(unittest.TestCase):
    def test_no_backup_means_nothing_happens(self):
        for bk in ({}, dict(backup_info={"complete": False, "cnc_id": "X"}, cnc_id="X"),
                   dict(backup_info={"complete": True, "cnc_id": "Y"}, cnc_id="X"),
                   dict(backup_info={"complete": True, "cnc_id": "X"}, cnc_id=None)):
            for method in ("bot", "focas"):
                pressed = []
                cl = FocasStub([st()], start_result={"started": True})
                r = R.Runner(cl, {}, method=method, press=lambda s: (pressed.append(1) or True, ""),
                             configured=lambda s: True, **bk)
                res = r.step()
                self.assertFalse(res["ok"])
                self.assertIn("控え", res["message"])
                self.assertEqual(pressed, [])
                self.assertEqual(cl.calls, [])        # 機械を読みもしない・信号も書かない

    def test_focas_start_ok_does_not_press_bot(self):
        from nd287_app import focas_helper as H
        cl = FocasStub([st(), st(run=3), st(run=2), st(run=2)],
                       start_result={"started": True, "seen_on": True, "address": "G0007.2"})
        r, pressed = focas_runner(cl)
        res = r.step()
        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "focas")
        self.assertEqual(pressed, [])
        self.assertEqual(cl.started_args["confirm"], H.CYCLE_START_CONFIRM)
        self.assertNotIn("cnc_start", cl.calls)

    def test_focas_not_effective_falls_back_to_manual_not_bot(self):
        cl = FocasStub([st(), st(run=3), st(run=2), st(run=2)],
                       start_result={"started": False, "seen_on": False, "address": "G0007.2"})
        r, pressed = focas_runner(cl)
        res = r.step()
        self.assertEqual(res["mode"], "manual")
        self.assertIn("起動ボタンを押してください", res["note"])
        self.assertIn("上書き", res["note"])
        self.assertEqual(pressed, [])

    def test_focas_error_falls_back_to_manual(self):
        cl = FocasStub([st(), st(run=3), st(run=2), st(run=2)], start_error="起動しません: 非常停止中です")
        r, _ = focas_runner(cl)
        res = r.step()
        self.assertEqual(res["mode"], "manual")
        self.assertIn("非常停止", res["note"])

    def test_manual_method_never_presses(self):
        c = Clock()
        pressed = []
        cl = Stub([st(), st(run=3), st(run=2), st(run=2)])
        r = R.Runner(cl, {}, method="manual", press=lambda s: (pressed.append(1) or True, ""),
                     configured=lambda s: True, sleep=c.sleep, clock=c.now, **BK)
        self.assertTrue(r.step()["ok"])
        self.assertEqual(pressed, [])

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
