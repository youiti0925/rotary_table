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
        ok, err, sec = run(p, -40.0, max_seconds=120)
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


class _WrapJog:
    """カウンターが 1周を超えている（458°）XR20。光は 400°（=40°）付近で戻る。"""
    def __init__(self, start, light_at):
        self.pos, self.light_at, self.dir = start, light_at, 1

    def read(self):
        return self.pos

    def tap(self, sign):
        self.pos += 0.5 * sign

    def hold(self, sign, sec):
        self.pos += 1.54 * sec * sec * sign

    def ok(self):
        return abs(self.pos - self.light_at) <= 1.0


def test_follow_wraps_counter_over_one_turn():
    from nd287_app import xr_jog
    t = [0.0]
    jog = _WrapJog(458.4, 400.0)
    done, err, sec = xr_jog.follow(jog, 40.0, sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0], max_seconds=120)
    assert done and abs(jog.pos - 400.0) <= 1.0


def test_follow_stops_as_soon_as_light_returns():
    from nd287_app import xr_jog
    t = [0.0]
    jog = _WrapJog(30.0, 30.0)          # 目標 40° の手前、いまの所で光が戻っている
    done, err, sec = xr_jog.follow(jog, 40.0, sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0], max_seconds=60)
    assert done and jog.pos == 30.0


def test_follow_relative_to_base_and_flip_to_other_side():
    """0° で光が合った時のカウンター 360° から: まず +40°（400°）を狙い、光が無ければ逆の 320° を狙う。"""
    from nd287_app import xr_jog
    t = [0.0]
    jog = _WrapJog(360.0, 320.0)
    done, err, sec = xr_jog.follow(jog, 40.0, base=360.0, sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0], max_seconds=300)
    assert done and abs(jog.pos - 320.0) <= 1.0


class TestHoldReleasesAtLight(unittest.TestCase):
    def test_long_hold_stops_at_light_and_no_overshoot(self):
        class P:
            def __init__(s): s.c, s.holds = 0.0, 0
            def read(s): return s.c
            def ok(s): return abs(s.c - (-33.0)) < 1.0
            def tap(s, sign): s.c += sign * 0.5
            def hold(s, sign, sec):                      # press_hold の until と同じ: 光が戻ったら離す
                dist = 1.5 * sec * sec
                while dist > 0 and not s.ok():
                    step = min(0.2, dist); s.c += sign * step; dist -= step
                s.holds += 1
        p, t = P(), [0.0]
        ok, err, sec = J.follow(p, -40.0, sleep=lambda x: t.__setitem__(0, t[0] + x), clock=lambda: t[0], max_seconds=120)
        self.assertTrue(ok)
        self.assertLess(abs(p.c + 33.0), 1.0)
