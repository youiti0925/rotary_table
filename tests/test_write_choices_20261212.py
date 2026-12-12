# -*- coding: utf-8 -*-
"""2026-12-12 29号機: はじめてモードが TWA-200 の客先の範囲（1320=+111／1321=-31）を選びも無く書き、
測る範囲（-180〜+180）が入らなくなった。範囲を選ぶ・項目を外す・狭ければ止める、の試験。"""
import unittest

from nd287_app import easy_machine_in as M
from nd287_app import fanuc_param

from tests.test_easy_machine_in import PanelBase

RAW = ("%\nN01320Q1A1P-1.0A2P-1.0A3P-1.0A4P111.0\nN01321Q1A1P1.0A2P1.0A3P1.0A4P-31.0\n"
       "N02021Q1A1P0A2P0A3P512A4P384\n%\n")


class TestHelpers(unittest.TestCase):
    def test_limits_read_from_the_text(self):
        self.assertEqual(M.axis_limits(RAW, "A4"), (111.0, -31.0, True))
        self.assertEqual(M.axis_limits(RAW, "A3"), (-1.0, 1.0, False))        # -1/+1 は範囲なし

    def test_range_problem_when_measure_does_not_fit(self):
        msg = M.range_problem(RAW, "A4", (-180.0, 180.0), name="傾斜（A軸）")
        self.assertIn("傾斜（A軸）", msg)
        self.assertIn("入りません", msg)
        self.assertEqual(M.range_problem(RAW, "A4", (-30.0, 110.0)), "")
        self.assertEqual(M.range_problem(RAW, "A3", (0.0, 360.0)), "")
        self.assertIn("確かめられません", M.range_problem(RAW, "A4", None))

    def test_exclude_items_keeps_the_machine_value(self):
        job = {"items": [{"no": 2021, "label": "A3", "old": "0", "new": "512", "key": "word/A"},
                         {"no": 2021, "label": "A4", "old": "0", "new": "384", "key": "word/A"},
                         {"no": 1320, "label": "A4", "old": "-1.0", "new": "111.0", "key": "real/A"}],
               "expected": 3, "verify_keys": ["word/A", "real/A"], "newtext": RAW}
        out = M.exclude_items(job, {(2021, "A3"), (2021, "A4")})
        self.assertEqual([it["no"] for it in out["items"]], [1320])
        self.assertEqual(out["expected"], 1)
        self.assertEqual(out["verify_keys"], ["real/A"])
        self.assertEqual(fanuc_param.get_value(out["newtext"], "2021", "A3"), "0")
        self.assertEqual(fanuc_param.get_value(out["newtext"], "2021", "A4"), "0")
        self.assertEqual(len(job["items"]), 3)                                 # 元は変えない

    def test_varying_numbers_counts_same_model_only(self):
        import tempfile, os
        d = tempfile.mkdtemp()
        rows = {"a.prm": "384", "b.prm": "0", "c.prm": "384"}
        for name, v in rows.items():
            with open(os.path.join(d, name), "w", encoding="cp932") as fh:
                fh.write(f'"2021","---","","","{v}","x"\n"1425","---","","","\'229.000","y"\n')
        index = {"a.prm": {"model": "TWA-200", "axis": "T"}, "b.prm": {"model": "TWA-200", "axis": "T"},
                 "c.prm": {"model": "TWA-100", "axis": "T"}}
        vary, n = M.varying_numbers(index, d, "TWA-200", "T", [2021, 1425])
        self.assertEqual(vary, {2021})
        self.assertEqual(n, 2)


class TestPanelChoices(PanelBase):
    def walk_to_decide(self, p):
        self.connected(p)
        p._main()
        self.assertEqual(p.page, "decide")
        self.choose_undecided(p)
        self.assertIsNotNone(p.job, p.lbl_text.text())

    def test_range_choice_starts_at_no_range_and_items_can_be_left_out(self):
        p = self.panel()
        self.walk_to_decide(p)
        self.assertEqual(p.cmb_soft.currentData(), "disable")                 # 初めは範囲なし
        self.assertTrue(p.item_checks)
        n = len(p.job["items"])
        key = next(iter(p.item_checks))
        p.item_checks[key].setChecked(False)
        self.assertEqual(len(p.job["items"]), n - 1)
        self.assertNotIn(key, [M.item_key(it) for it in p.job["items"]])
        self.assertEqual(len(p.job_full["items"]), n)
        p.item_checks[key].setChecked(True)
        self.assertEqual(len(p.job["items"]), n)

    def test_from_seiban_writes_as_the_slip_at_first(self):
        p = self.panel()
        self.walk_to_decide(p)
        self.assertEqual(p.excluded, set())                                   # 伝票番号から: 初めは伝票どおり（設計 I4）

    def test_all_items_left_out_goes_to_programs_not_dead_end(self):
        p = self.panel()
        self.walk_to_decide(p)
        for ch in list(p.item_checks.values()):
            ch.setChecked(False)
        self.assertEqual(p.job["items"], [])
        self.assertTrue(p.b_main.isEnabled())
        self.assertIn("プログラム", p.b_main.text())
        p._main()
        self.assertEqual(p.page, "prog")
        self.assertTrue(p.params_skipped)

    def test_narrow_range_stops_before_writing(self):
        p = self.panel()
        self.walk_to_decide(p)
        r = p._measured_row()
        label = f"A{M.AXES.index(r['axis']) + 1}"
        text, _ = fanuc_param.set_value(p.job["newtext"], "1320", "111.0", label)
        text, _ = fanuc_param.set_value(text, "1321", "-31.0", label)
        p.job = dict(p.job, newtext=text)
        p.meas = {r["kind"]: (-180.0, 180.0)}
        self.assertIn("入りません", p.range_message())
        p._render()
        self.assertFalse(p.b_main.isEnabled())


if __name__ == "__main__":
    unittest.main()
