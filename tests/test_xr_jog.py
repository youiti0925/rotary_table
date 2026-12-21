import unittest

from nd287_app import xr_jog as J


class Plant:
    """12-18 に測ったジョグの動き（0.5°/回・長押し 0.4 秒後 5°/秒→約3秒で34°/秒・離したあと惰性）を真似る XR20。"""

    def __init__(self, angle=0.0, flip=False):
        self.angle, self.t, self.flip, self.taps, self.holds = angle, 0.0, flip, 0, 0

    def read(self):
        return round(self.angle, 2)

    def ok(self):
        return True

    def tap(self, sign):
        self.angle += (-1 if self.flip else 1) * sign * J.TAP_STEP
        self.taps += 1
        self.t += 0.4

    def hold(self, sign, sec):
        self.angle += (-1 if self.flip else 1) * sign * (J.travel(sec) + J.coast(sec))
        self.holds += 1
        self.t += sec


class TestFollow(unittest.TestCase):
    def run_follow(self, plant, target):
        clock = [0.0]

        def sleep(s):
            clock[0] += s
            plant.t += s
        orig_hold, orig_tap = plant.hold, plant.tap

        def hold(sign, sec):
            clock[0] += sec
            orig_hold(sign, sec)

        def tap(sign):
            orig_tap(sign)
        plant.hold, plant.tap = hold, tap
        return J.follow(plant, target, sleep=sleep, clock=lambda: clock[0])

    def test_big_move_under_a_minute(self):
        p = Plant(0.0)
        ok, err, sec = self.run_follow(p, -40.0)
        self.assertTrue(ok, (err, sec))
        self.assertLessEqual(abs(err), 0.5)
        self.assertLess(sec, 60)
        self.assertLessEqual(p.holds, 4)

    def test_reversed_jog_direction_is_fixed(self):
        p = Plant(0.0, flip=True)
        ok, err, sec = self.run_follow(p, 40.0)
        self.assertTrue(ok, (err, sec))

    def test_hold_for_matches_model(self):
        for d in (5, 10, 40, 110):
            h = J.hold_for(d)
            end = J.travel(h) + J.coast(h)
            self.assertLessEqual(end, d)
            self.assertGreater(end, d - 3.5)
        self.assertEqual(J.hold_for(1.5), 0.0)

    def test_unreadable_counter_times_out_without_exception(self):
        class Dead:
            def read(self): return None
        clock = [0.0]
        ok, err, sec = J.follow(Dead(), 10, sleep=lambda s: clock.__setitem__(0, clock[0] + s), clock=lambda: clock[0], max_seconds=5)
        self.assertFalse(ok)
        self.assertIsNone(err)


if __name__ == "__main__":
    unittest.main()
