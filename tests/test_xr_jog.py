import unittest

from nd287_app import xr_jog as J


class Plant:
    """実測のジョグを真似る XR20: 1回 0.5°・長押しは 2026-12-21 実測（3秒で 13.84°）に合わせて k×秒²（実際の k は kk）。
    flip_button=True: ジョグ＋がカウンターを減らす。flip_counter=True: 機械の角度とカウンターが逆向き（信号は機械の角度で決まる）。"""

    def __init__(self, counter=0.0, machine=-40.0, flip_button=False, flip_counter=False, kk=J.K_START):
        self.c, self.machine, self.fb, self.fc, self.kk = counter, machine, flip_button, flip_counter, kk
        self.taps = self.holds = 0
        self.t = 0.0

    def read(self):
        return round(self.c, 2)

    def ok(self):
        want = -self.machine if self.fc else self.machine
        return abs(self.c - want) < 1.5

    def _move(self, sign, amount):
        self.c += (-1 if self.fb else 1) * sign * amount

    def tap(self, sign):
        self._move(sign, J.TAP_STEP)
        self.taps += 1
        self.t += 0.25

    def hold(self, sign, sec):
        self._move(sign, self.kk * sec * sec)
        self.holds += 1
        self.t += sec


def run(plant, target, **kw):
    clock = [0.0]

    def sleep(s):
        clock[0] += s
    oh, ot = plant.hold, plant.tap

    def hold(sign, sec):
        clock[0] += sec
        oh(sign, sec)

    def tap(sign):
        clock[0] += 0.25
        ot(sign)
    plant.hold, plant.tap = hold, tap
    return J.follow(plant, target, sleep=sleep, clock=lambda: clock[0], **kw)


class TestFollow(unittest.TestCase):
    def test_big_move_under_a_minute(self):
        p = Plant(0.0)
        ok, err, sec = run(p, -40.0)
        self.assertTrue(ok, (err, sec))
        self.assertLess(sec, 60)
        self.assertLessEqual(p.holds, 6)

    def test_never_holds_longer_than_3_seconds(self):
        for d in (5, 14, 40, 110):
            self.assertLessEqual(J.hold_for(d), J.HOLD_MAX)
        self.assertEqual(J.hold_for(1.5), 0.0)
        self.assertEqual(J.hold_for(2.5), 0.0)             # 余裕 2° を引くと 0.8 秒に届かない
        self.assertAlmostEqual(J.moved(3.0), 13.84, places=2)

    def test_measured_3s_hold_matches_today(self):
        """今日の実測: -28.25° から 3 秒で -42.09°（13.84° 動いた）。モデルがそれと合う。"""
        self.assertAlmostEqual(-28.25 - J.moved(3.0), -42.09, places=2)

    def test_reversed_jog_button_is_fixed_after_the_probe(self):
        p = Plant(0.0, flip_button=True)
        ok, err, sec = run(p, -40.0)
        self.assertTrue(ok, (err, sec))
        self.assertEqual(p.taps >= 2, True)

    def test_probe_taps_come_before_any_long_hold(self):
        order = []
        p = Plant(0.0)
        ot, oh = p.tap, p.hold
        p.tap = lambda s: (order.append("tap"), ot(s))[1]
        p.hold = lambda s, sec: (order.append("hold"), oh(s, sec))[1]
        run(p, -40.0)
        self.assertEqual(order[:2], ["tap", "tap"])
        self.assertLess(order.index("tap"), order.index("hold"))

    def test_counter_reversed_against_machine_flips_target(self):
        """カウンターが機械の角度と逆向き: 目標（機械 -40°）へ寄せても信号が戻らない → 目標の符号を反転して寄せ直す。"""
        p = Plant(0.0, machine=-40.0, flip_counter=True)       # 信号が戻るのは、カウンターが +40° のとき
        ok, err, sec = run(p, -40.0)
        self.assertTrue(ok, (err, sec))
        self.assertGreater(p.read(), 30)

    def test_gain_is_learned_from_actual_moves(self):
        p = Plant(0.0, kk=J.K_START * 0.5)                      # 実際は半分しか動かない
        ok, err, sec = run(p, -40.0)
        self.assertTrue(ok, (err, sec))

    def test_unreadable_counter_times_out_without_exception(self):
        class Dead:
            def read(self): return None
        clock = [0.0]
        ok, err, sec = J.follow(Dead(), 10, sleep=lambda s: clock.__setitem__(0, clock[0] + s), clock=lambda: clock[0], max_seconds=5)
        self.assertFalse(ok)
        self.assertIsNone(err)


if __name__ == "__main__":
    unittest.main()


class TestStopsAtLight(unittest.TestCase):
    class P:
        def __init__(s, light_at=-33.0):
            s.c, s.taps, s.holds, s.at = 0.0, 0, 0, light_at

        def read(s): return s.c
        def ok(s): return abs(s.c - s.at) < 1.0
        def tap(s, sign): s.c += sign * 0.5; s.taps += 1

        def hold(s, sign, sec):                               # 光が戻ったら押すのをやめる（press_hold の until と同じ）
            dist = 1.5 * sec * sec
            while dist > 0 and not s.ok():
                step = min(0.2, dist)
                s.c += sign * step
                dist -= step
            s.holds += 1

    def go(self, p, target):
        t = [0.0]

        def sleep(x): t[0] += x
        return J.follow(p, target, sleep=sleep, clock=lambda: t[0], max_seconds=120)

    def test_stops_when_light_returns_even_before_target_angle(self):
        p = self.P(-33.0)
        ok, err, sec = self.go(p, -40.0)
        self.assertTrue(ok)
        self.assertLess(abs(p.c + 33.0), 1.0)                  # 光が戻った所で止まる。-40° まで行かない

    def test_light_on_the_opposite_side_is_found_after_flip(self):
        p = self.P(+40.0)                                      # 目標 -40° の逆側に光がある
        ok, err, sec = self.go(p, -40.0)
        self.assertTrue(ok)
        self.assertLess(abs(p.c - 40.0), 1.0)
