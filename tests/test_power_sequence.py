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
