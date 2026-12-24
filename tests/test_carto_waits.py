"""固定の待ちを「できたら次へ」に変えた wait_until（carto_uia）。Windows 専用の部分を呼ばずに、待ちの決まりだけ確かめる。"""
import sys
import types
import unittest

if sys.platform != "win32":                    # ctypes.windll が無くても import できるようにする（試験は待ちの関数だけ使う）
    import ctypes
    if not hasattr(ctypes, "windll"):
        ctypes.windll = types.SimpleNamespace()
        ctypes.WINFUNCTYPE = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)
        ctypes.oledll = types.SimpleNamespace()

from nd287_app import carto_uia as U


class Clock:
    def __init__(self):
        self.t = 0.0
        self.sleeps = []

    def sleep(self, s):
        self.t += s
        self.sleeps.append(s)


class TestWaitUntil(unittest.TestCase):
    def test_fast_response_returns_after_the_floor_only(self):
        c = Clock()
        self.assertTrue(U.wait_until(lambda: True, 0.4, 1.0, sleep=c.sleep))
        self.assertAlmostEqual(c.t, 0.4)

    def test_slow_response_returns_when_ready(self):
        c = Clock()
        self.assertTrue(U.wait_until(lambda: c.t >= 0.7, 0.4, 1.0, sleep=c.sleep))
        self.assertLess(c.t, 0.8)

    def test_never_ready_waits_exactly_the_old_fixed_time_at_most(self):
        c = Clock()
        self.assertFalse(U.wait_until(lambda: False, 0.4, 1.0, sleep=c.sleep))
        self.assertAlmostEqual(c.t, 1.0, places=6)

    def test_unreadable_is_not_ready_and_waits_the_old_time(self):
        c = Clock()

        def boom():
            raise U.UiaError("読めない")
        self.assertFalse(U.wait_until(boom, 0.1, 0.3, sleep=c.sleep))
        self.assertAlmostEqual(c.t, 0.3, places=6)

    def test_ready_after_one_failed_try_inside_the_limit(self):
        c = Clock()
        calls = []

        def ready():
            calls.append(1)
            if len(calls) == 1:
                raise U.UiaError("一度だけ読めない")
            return True
        self.assertTrue(U.wait_until(ready, 0.05, 0.3, sleep=c.sleep))
        self.assertLessEqual(c.t, 0.3)


class LagField:
    """入力が向くまで focus_lag 回、値が入るまで value_lag 回かかる欄。Tab の後は入力が外れる。"""

    def __init__(self, focus_lag, value_lag, final="0.5"):
        self.focus_lag, self.value_lag, self.final = focus_lag, value_lag, final
        self.f = self.v = 0
        self.tabbed = False

    def has_focus(self):
        if self.tabbed:
            return False
        self.f += 1
        return self.f > self.focus_lag

    def value(self):
        self.v += 1
        return self.final if self.v > self.value_lag else "1"


class TestTypeAtWaits(unittest.TestCase):
    OLD = 1.0 + 0.3 + 0.3

    def run_type(self, field):
        from unittest import mock
        c = Clock()
        keys = []

        def key(vk=0, scan=0, flags=0):
            keys.append(vk)
            if vk == 0x09:
                field.tabbed = True
        with mock.patch.object(U, "click_at"), mock.patch.object(U, "_key", key), mock.patch.object(U, "_set_clipboard"), \
                mock.patch.object(U.time, "sleep", c.sleep), mock.patch.object(U, "read_at", lambda x, y: "0.5"):
            U.wait_until.__defaults__ = (0.05, c.sleep)
            try:
                U.type_at(1, 2, "0.5", field=field)
            finally:
                U.wait_until.__defaults__ = (0.05, __import__("time").sleep)
        return c.t

    def test_fast_machine_waits_less_than_before(self):
        self.assertLess(self.run_type(LagField(0, 0)), self.OLD - 0.5)

    def test_slow_machine_never_waits_longer_than_before(self):
        self.assertLessEqual(self.run_type(LagField(5, 5)), self.OLD + 0.01)

    def test_field_that_never_answers_waits_the_old_time_and_is_still_checked(self):
        self.assertLessEqual(self.run_type(LagField(10 ** 6, 10 ** 6)), self.OLD + 0.01)


if __name__ == "__main__":
    unittest.main()
