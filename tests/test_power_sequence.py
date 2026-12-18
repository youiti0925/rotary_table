# -*- coding: utf-8 -*-
import unittest

from nd287_app import power_sequence as PS


class Clock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


def deps(up_script, press_ok=True, **kw):
    c = Clock()
    pressed = []
    ups = list(up_script)

    def focas_up():
        return ups.pop(0) if len(ups) > 1 else ups[0]

    def press(role):
        pressed.append(role)
        return (press_ok, role + " 押した") if role not in kw.get("fail", ()) else (False, "失敗")

    d = {"press": press, "focas_up": focas_up, "now": c.now, "sleep": c.sleep,
         "set_mode": lambda v: (True, "ok"), "start": lambda: (True, "started")}
    d.update({k: v for k, v in kw.items() if k != "fail"})
    return d, pressed


class TestPower(unittest.TestCase):
    def test_cycle_waits_for_down_then_up(self):
        d, pressed = deps([True, True, False, False, True])
        ok, log = PS.cnc_power_cycle(d)
        self.assertTrue(ok, log)
        self.assertEqual(pressed, ["cnc_off", "cnc_on"])

    def test_stops_when_it_never_goes_down_and_does_not_press_on(self):
        d, pressed = deps([True])
        ok, log = PS.cnc_power_cycle(d, {"down_wait": 10})
        self.assertFalse(ok)
        self.assertEqual(pressed, ["cnc_off"])

    def test_stops_when_it_never_comes_up(self):
        d, pressed = deps([False])
        ok, log = PS.cnc_power_cycle(d, {"up_wait": 10})
        self.assertFalse(ok)
        self.assertEqual(pressed, ["cnc_off", "cnc_on"])
        self.assertIn("つながりません", log[-1])

    def test_press_failure_stops_at_once(self):
        d, pressed = deps([True], fail=("cnc_off",))
        self.assertFalse(PS.cnc_power_cycle(d)[0])
        self.assertEqual(pressed, ["cnc_off"])

    def test_start_measurement_order_and_stop_on_mode_failure(self):
        d, _ = deps([True])
        self.assertTrue(PS.start_measurement(d, mode_value=1)[0])
        d["set_mode"] = lambda v: (False, "断られた")
        started = []
        d["start"] = lambda: started.append(1) or (True, "x")
        self.assertFalse(PS.start_measurement(d, mode_value=1)[0])
        self.assertEqual(started, [])

    def test_start_by_bot(self):
        d, pressed = deps([True])
        self.assertTrue(PS.start_measurement(d, use_focas_start=False)[0])
        self.assertEqual(pressed, ["start"])


if __name__ == "__main__":
    unittest.main()


class TestUnattended(unittest.TestCase):
    def mk(self, running_script, **over):
        c = Clock()
        calls = []
        r = list(running_script)
        d = {"set_mode": lambda v: (calls.append("mode") or (True, "ok")),
             "select_program": lambda n: (calls.append("sel") or (True, "ok")),
             "start": lambda: (calls.append("start") or (True, "ok")),
             "is_running": lambda: r.pop(0) if len(r) > 1 else r[0],
             "now": c.now, "sleep": c.sleep}
        d.update(over)
        return d, calls

    def test_order_and_finish(self):
        d, calls = self.mk([False, True, True, False])
        ok, log = PS.run_program_unattended(d, 7920, mode_value=1)
        self.assertTrue(ok, log)
        self.assertEqual(calls, ["mode", "sel", "start"])

    def test_select_failure_never_starts(self):
        d, calls = self.mk([False], select_program=lambda n: (False, "呼べない"))
        self.assertFalse(PS.run_program_unattended(d, 7920, mode_value=1)[0])
        self.assertNotIn("start", calls)

    def test_never_starts_running_fails_after_30s(self):
        d, _ = self.mk([False])
        ok, log = PS.run_program_unattended(d, 7920)
        self.assertFalse(ok)
        self.assertIn("始まりません", log[-1])

    def test_timeout(self):
        d, _ = self.mk([True])
        self.assertFalse(PS.run_program_unattended(d, 7920, finish_wait=20)[0])


class TestRestartCheck(unittest.TestCase):
    def test_ok_emergency_is_a_human_todo_not_failure(self):
        d, _ = deps([True, False, True])
        d["read_state"] = lambda: {"alarm": "なし", "emergency": "非常停止", "alarms": []}
        ok, log, todo = PS.restart_and_check(d)
        self.assertTrue(ok, log)
        self.assertEqual(todo, ["非常停止を解除する（人）"])

    def test_alarm_after_power_on_is_failure(self):
        d, _ = deps([True, False, True])
        d["read_state"] = lambda: {"alarm": "アラーム", "emergency": "なし", "alarms": ["SV0401"]}
        ok, log, _ = PS.restart_and_check(d)
        self.assertFalse(ok)
        self.assertIn("SV0401", log[-1])

    def test_cycle_failure_skips_reading(self):
        d, _ = deps([True], fail=("cnc_off",))
        d["read_state"] = lambda: 1 / 0
        self.assertFalse(PS.restart_and_check(d)[0])
