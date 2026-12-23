import unittest
from nd287_app import power_sequence as P, switchbot


class T(unittest.TestCase):
    def deps(self):
        self.pressed, self.up = [], [True]
        def press(role):
            self.pressed.append(role)
            self.up[0] = False
            return True, "押した"
        def sleep(s):
            if self.pressed and not self.up[0] and len(self.pressed) == 1:
                self.up[0] = True      # 人が入れた
        t = [0.0]
        def now():
            t[0] += 1
            return t[0]
        return {"press": press, "focas_up": lambda: self.up[0], "now": now, "sleep": sleep}

    def test_off_only_never_presses_on_bot(self):
        ok, log = P.cnc_power_cycle(self.deps(), on_by_person=True)
        self.assertTrue(ok, log)
        self.assertEqual(self.pressed, ["cnc_off"])
        self.assertTrue(any("人" in l for l in log))

    def test_mode_and_roles(self):
        s = {"power_bot_mode": "off_only"}
        self.assertEqual(switchbot.power_mode(s), "off_only")
        self.assertEqual(switchbot.power_roles(s), ("cnc_off",))
        self.assertEqual(switchbot.power_mode({}), "two")
