import unittest

from nd287_app import carto_check as C
from nd287_app import carto_flow as F


class TestJumps(unittest.TestCase):
    def test_block_shifted_by_one_step_is_found(self):
        t = [i * 0.5 for i in range(20)]
        m = [x + 0.001 for x in t]
        for i in range(6):                      # 最初の6点が 0.5° ずれて取られた
            m[i] += 0.5
        j = C.find_jumps(t, m)
        self.assertEqual([x[0] for x in j], [6])
        self.assertAlmostEqual(abs(j[0][2]), 1800.0, delta=20)

    def test_normal_deviation_has_no_jump(self):
        t = [i * 0.5 for i in range(20)]
        m = [x + (3 if i % 2 else -3) / 3600.0 for i, x in enumerate(t)]
        self.assertEqual(C.find_jumps(t, m), [])
        self.assertEqual(C.find_jumps([0, 1], [0, 1]), [])


class TestEvents(unittest.TestCase):
    def test_laser_block_while_measuring_is_recorded_with_point(self):
        class Cap:
            def status(self): return {"laser": "光線遮断", "xr20": "Ok", "message": "", "state": ""}

        class Watch:
            def wait(self, **kw):
                kw["on_tick"](3)
                return "end"
        events, said = [], []
        orig = F.time.monotonic
        F.time.monotonic = lambda: 100.0
        try:
            F._measure.__globals__["DONE_TEXT"]
            cap = Cap()
            cap.wait_state = lambda *a, **k: None
            F._measure(cap, Watch(), 1, "ウォーム", said.append, lambda: False, events=events)
        finally:
            F.time.monotonic = orig
        self.assertEqual(events[0]["kind"], "laser")
        self.assertEqual((events[0]["title"], events[0]["point"]), ("ウォーム", 3))
        self.assertTrue(any("3 点目" in s for s in said))


if __name__ == "__main__":
    unittest.main()
