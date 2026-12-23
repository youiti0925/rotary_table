# -*- coding: utf-8 -*-
"""決めた値の一覧を G10 で書く（偽物の機械。2026-12-23）。危ない番号は G10 で書かない。実機は未確認。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_switch_trial import Base, Sim, make   # noqa: E402
from nd287_app import g10_list as G, switch_trial as T   # noqa: E402

TARGETS = {1622: "64", 1320: "99999", 1420: "12000", 1851: "20", 2020: "255", 2000: "00000000", 2084: "1", 9999: "5"}


class TestG10List(Base):
    def prep(self, passed=True, status=None, **sc):
        c = make(sc or None, status=status or {"aut": 1})
        m = c.lib.m
        m.types.update({1622: 3, 2020: 3, 2000: 0, 2084: 3, 9999: 3})      # 偽物の型の表に無い番号を足す（1421 は足さない＝読めない）
        for no, v in {1622: "32", 1320: "1000", 1420: "8000", 1851: "10", 2020: "265", 2000: "00000010", 2084: "1", 9999: "7"}.items():
            m.set_param(no, "A1", v)
        if passed:
            for i in ("read", "g10_same"):
                T.mark(self.path(c), self.CNC_ID, i, True)
        return c

    def ctx2(self, c, **kw):
        ctx = self.ctx(c, **kw)
        ctx["reconnect"] = lambda: self._re(c)
        return ctx

    def _re(self, old):
        n = Sim(lib=old.lib)
        n.connect()
        return n

    def go(self, c, confirmed=True, power=False, targets=None, unread=False, **kw):
        if unread:
            c.lib.m.types.pop(1622)
            c.lib.m.params.pop((1622, "A1"))
        ctx = self.ctx2(c, **kw)
        if not power:
            ctx.pop("power_fn")
        return G.run(c, self.settings, targets=targets or TARGETS, axis_no=1, ctx=ctx, confirmed=confirmed)

    def test_classify_unknown_number_is_danger(self):
        self.assertEqual(G.classify(1622)[0], "safe")
        for n in (1320, 1321, 1420, 1421, 1620, 1621, 1826, 1851, 1852, 2020, 2000, 1815, 2084, 2085, 2022, 1828, 99999):
            self.assertEqual(G.classify(n)[0], "danger", n)

    def test_decimal_is_never_sent(self):
        r = G.plan({1622: "64.0"}, {1622: "32"})[0]
        self.assertEqual(r["kind"], "danger")
        self.assertIn("小数点", r["why"])

    def test_refused_while_waiting_for_the_power_cycle(self):
        c = self.prep()
        c.lib.m.params[(2000, "A1")] = "00000000"
        r = self.go(c)
        self.assertFalse(r["ok"])
        self.assertIn("電源を入れ直して", r["lines"][-1])
        self.assertEqual(c.lib.m.params[(1622, "A1")], "32")

    def test_plan_stage_shows_list_and_writes_nothing(self):
        c = self.prep()
        r = self.go(c, confirmed=False)
        self.assertTrue(r["ok"], r["lines"])
        self.assertEqual(r["stage"], "plan")
        self.assertIn(2020, r["danger"])
        self.assertIsNone(c.lib.m.programs.get("//CNC_MEM/USER/PATH1/O7995"))
        self.assertEqual(c.lib.m.params[(1622, "A1")], "32")

    def test_writes_only_safe_numbers_and_never_the_dangerous(self):
        c = self.prep()
        r = self.go(c)
        self.assertTrue(r["ok"], r["lines"])
        m = c.lib.m
        self.assertEqual([m.params[(n, "A1")] for n in (1622, 1320, 1420, 1851)], ["64", "1000", "8000", "10"])
        self.assertEqual(m.params[(2020, "A1")], "265")             # 危ない側は触らない
        self.assertEqual(m.params[(2000, "A1")], "00000010")
        self.assertEqual(m.params[(9999, "A1")], "7")
        self.assertEqual(m.writes, [])
        prog = m.programs["//CNC_MEM/USER/PATH1/O7995"][0].decode("latin-1")
        self.assertIn("N01622P1R64", prog)
        for n in ("N02020", "N02000", "N09999", "N01320", "N01420", "N01851"):
            self.assertNotIn(n, prog)
        self.assertIn(2020, r["danger"])
        self.assertTrue(Path(r["log"]).exists())

    def test_refused_when_not_passed_or_write_enable_off(self):
        c = self.prep(passed=False)
        r = self.go(c)
        self.assertFalse(r["ok"])
        self.assertIsNone(c.lib.m.programs.get("//CNC_MEM/USER/PATH1/O7995"))
        self.settings["focas_backup_dir"] = str(self.root / "控え2")
        c = self.prep()
        c.lib.m.alarms = []
        r = self.go(c)
        self.assertFalse(r["ok"])
        self.assertIn("書込許可", r["lines"][-1])

    def test_bad_value_or_unread_number_stops_before_writing(self):
        c = self.prep()
        r = self.go(c, targets={1622: "abc"})
        self.assertFalse(r["ok"])
        self.assertEqual(c.lib.m.params[(1622, "A1")], "32")
        c = self.prep()
        r = self.go(c, targets={1622: "64"}, unread=True)              # 1622 が読めない機械
        self.assertFalse(r["ok"])
        self.assertIsNone(c.lib.m.programs.get("//CNC_MEM/USER/PATH1/O7995"))

    def test_g10_ignored_stops_with_readback_mismatch(self):
        c = self.prep(g10_ignore=True)
        r = self.go(c)
        self.assertFalse(r["ok"])
        self.assertEqual(r["stage"], "4")

    def test_other_alarm_after_write_stops(self):
        c = self.prep(g10_alarms=[(417, 1, 0, "SV0417 PARAMETER")])
        r = self.go(c)
        self.assertFalse(r["ok"])
        self.assertEqual(self.pressed, [])

    def test_no_write_enable_g10_alarm_means_nothing_changed(self):
        c = self.prep()
        c.lib.sc["g10_ignore"] = False
        r = self.go(c, targets={2020: "255"})                         # 危ない側だけ → G10 では何も書かない
        self.assertTrue(r["ok"])
        self.assertEqual(r["stage"], "nothing")
        self.assertEqual(c.lib.m.params[(2020, "A1")], "265")

    def test_power_cycle_then_readback(self):
        c = self.prep()
        r = self.go(c, power=True)
        self.assertTrue(r["ok"], r["lines"])
        self.assertEqual(self.pressed, ["power"])
        self.assertTrue(any("入れ直したあとの値" in l for l in r["lines"]))

    def test_never_cuts_power_when_running(self):
        c = self.prep()
        r = self.go(c, power=True, saved=False)
        self.assertFalse(r["ok"])
        self.assertEqual(self.pressed, [])


if __name__ == "__main__":
    unittest.main()
