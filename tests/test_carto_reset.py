"""リセットと 0° 戻し（carto_reset）。"""
import unittest

from nd287_app import carto_reset


class FakeClient:
    def __init__(self, pos=45.0, reset_ok=True):
        self.pos, self.reset_ok, self.calls, self.running = pos, reset_ok, [], False

    def call(self, name, args=None):
        self.calls.append(name)
        if name == "reset":
            self.running = False
            return {"before": {"run": 3, "motion": 1}, "after": {"run": 0, "motion": 0}, "reset_done": self.reset_ok}
        if name == "position":
            return {"value": {"B": self.pos}}
        if name == "status":
            return {"values": {"run": 3 if self.running else 0, "motion": 1 if self.running else 0}}
        raise AssertionError(name)


def patch_ops(test, client, started):
    from nd287_app import experiment_ops as E
    old = (E.select_program, E.cycle_start)
    E.select_program = lambda c, n: (True, "ok")

    def start(c, **kw):
        started.append(1)
        c.pos = 0.0
        return True, "ok"
    E.cycle_start = start
    test.addCleanup(lambda: (setattr(E, "select_program", old[0]), setattr(E, "cycle_start", old[1])))


class T(unittest.TestCase):
    def test_already_reset_does_not_send_cnc_reset(self):
        c, said = FakeClient(pos=0.0), []
        ok, msg = carto_reset.reset(c, said.append)
        self.assertTrue(ok)
        self.assertNotIn("reset", c.calls)
        self.assertIn("リセットは送りません", msg)

    def test_zero_program_is_absolute_slow_move(self):
        lines = carto_reset.zero_lines(7930, "B")
        self.assertIn("G90", lines)
        self.assertIn("G01B0.F1000.", lines)
        self.assertNotIn("G00B0.", lines)

    def test_already_zero_does_nothing(self):
        c, said = FakeClient(pos=0.01), []
        self.assertFalse(carto_reset.ensure_zero(c, "B", 7930, said.append, lambda d: (True, ""), lambda: (True, "")))
        self.assertNotIn("reset", c.calls)

    def test_not_zero_resets_returns_and_resends_measure(self):
        c, sent, started, measured = FakeClient(pos=-40.0), [], [], []
        c.running = True
        patch_ops(self, c, started)
        self.assertTrue(carto_reset.ensure_zero(c, "B", 7930, lambda t: None,
                                                lambda d: (sent.append(d) or True, ""), lambda: (measured.append(1) or True, "")))
        self.assertIn("reset", c.calls)
        self.assertEqual((len(sent), len(started), len(measured)), (1, 1, 1))
        self.assertIn(b"G01B0.", sent[0])

    def test_measure_program_is_selected_again_after_resend(self):
        c, started, picked = FakeClient(pos=-40.0), [], []
        patch_ops(self, c, started)
        from nd287_app import experiment_ops as E
        E.select_program = lambda cl, n: (picked.append(n) or True, "ok")
        carto_reset.ensure_zero(c, "B", 7930, lambda t: None, lambda d: (True, ""), lambda: (True, ""))
        self.assertEqual(picked[-1], 7930)

    def test_normal_start_never_resets_or_moves_when_not_at_zero(self):
        c = FakeClient(pos=-40.0)
        said = []
        with self.assertRaises(carto_reset.ResetError) as cm:
            carto_reset.require_zero(c, "B", said.append)
        self.assertIn("-40", str(cm.exception))
        self.assertEqual(set(c.calls), {"position"})          # reset・send・起動は一切出していない

    def test_normal_start_at_zero_does_nothing_to_the_machine(self):
        c = FakeClient(pos=0.0)
        carto_reset.require_zero(c, "B", lambda t: None)
        self.assertEqual(set(c.calls), {"position"})

    def test_start_retries_once_with_burst_when_not_accepted(self):
        from nd287_app import experiment_ops as E
        calls = []

        def fake(c, resume_program=None, expect_program=None, burst=False, **kw):
            calls.append(burst)
            return (False, "x。※運転は始まっていません") if len(calls) == 1 else (True, "ok")
        old = E.cycle_start
        E.cycle_start = fake
        self.addCleanup(lambda: setattr(E, "cycle_start", old))
        ok, msg = E.start_with_retry(None, sleep=lambda s: None)
        self.assertEqual((ok, calls), (True, [True, True]))

    def test_start_does_not_retry_when_it_started(self):
        from nd287_app import experiment_ops as E
        calls = []
        old = E.cycle_start
        E.cycle_start = lambda c, resume_program=None, expect_program=None, burst=False, **kw: (calls.append(burst) or True, "ok")
        self.addCleanup(lambda: setattr(E, "cycle_start", old))
        self.assertTrue(E.start_with_retry(None, sleep=lambda s: None)[0])
        self.assertEqual(calls, [True])

    def test_recover_reports_failure_without_raising(self):
        c = FakeClient(pos=10.0, reset_ok=False)
        c.running = True
        ok, why = carto_reset.recover(c, "B", 7930, lambda t: None, lambda d: (True, ""), lambda: (True, ""))
        self.assertFalse(ok)
        self.assertIn("リセット", why)

    def test_dialog_client_reconnects_once_when_not_connected(self):
        from nd287_app import carto_dialog, focas_client

        class Raw:
            def __init__(self):
                self.calls = []
                self.connected = False

            def call(self, name, args=None):
                self.calls.append(name)
                if name == "connect":
                    self.connected = True
                    return {}
                if not self.connected:
                    raise focas_client.FocasError("not_connected", "機械につながっていません")
                return {"ok": 1}

        raw = Raw()
        c = carto_dialog._UnitByHostClient(raw, {"focas_host": "192.168.1.1"})
        self.assertEqual(c.call("reset", {"approved": True}), {"ok": 1})
        self.assertEqual(raw.calls, ["reset", "connect", "reset"])


if __name__ == "__main__":
    unittest.main()


class TestReadRetryAfterTimeout(unittest.TestCase):
    def test_status_timeout_reconnects_and_reads_again(self):
        from nd287_app import carto_dialog, focas_client
        calls = []

        class C:
            n = 0
            def call(self, name, *a, **kw):
                calls.append((name, kw.get("timeout")))
                if name == "status" and C.n == 0:
                    C.n += 1
                    raise focas_client.FocasError("timeout", "機械から返事がありません", {"kind": "timeout"})
                return {"values": {"run": 0, "motion": 0}} if name == "status" else {}
        w = carto_dialog._UnitByHostClient.__new__(carto_dialog._UnitByHostClient)
        w._c, w._unit, w._host, w._settings = C(), None, "", {"focas_host": "192.168.1.1"}
        r = w.call("status")
        self.assertEqual(r["values"]["run"], 0)
        self.assertEqual([c[0] for c in calls], ["status", "connect", "status"])
        self.assertGreaterEqual(calls[-1][1], 15)

    def test_cycle_start_timeout_is_not_retried(self):
        from nd287_app import carto_dialog, focas_client

        class C:
            def call(self, name, *a, **kw):
                raise focas_client.FocasError("timeout", "x", {"kind": "timeout"})
        w = carto_dialog._UnitByHostClient.__new__(carto_dialog._UnitByHostClient)
        w._c, w._unit, w._host, w._settings = C(), None, "", {}
        with self.assertRaises(focas_client.FocasError):
            w.call("cycle_start")


class TestSlowCommandTimeouts(unittest.TestCase):
    def test_cycle_start_waits_longer_than_helper(self):
        from nd287_app import focas_client
        t = focas_client.DEFAULT_TIMEOUTS
        self.assertGreater(t["cycle_start"], 5 + 2 + 1)   # ヘルパーの wait(最大5秒)＋hold(最大2秒)＋読み
        self.assertGreaterEqual(t["prog_select"], 10)


class TestManualStartFallback(unittest.TestCase):
    def test_wait_started_sees_run(self):
        from nd287_app import carto_dialog as D
        seq = [{"run": 0, "motion": 0}, {"run": 0, "motion": 0}, {"run": 3, "motion": 1}]

        class C:
            def call(self, name, args=None):
                return {"values": seq.pop(0) if len(seq) > 1 else seq[0]}
        t = [0.0]
        self.assertTrue(D.wait_started(C(), 10, sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0]))

    def test_wait_started_times_out(self):
        from nd287_app import carto_dialog as D

        class C:
            def call(self, name, args=None):
                return {"values": {"run": 0, "motion": 0}}
        t = [0.0]
        self.assertFalse(D.wait_started(C(), 5, sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0]))
