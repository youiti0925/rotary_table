# -*- coding: utf-8 -*-
"""はじめてモード: 「社内の号機 ＋ 製品のモーター」と言ったとき、機械のモーター番号（2020）が製品と違っても、製品の番号を書く（2026-12-24）。

通常画面と同じ2段の書き方（two_stage.stage1_plan）: 1回目 = 2020 と DGPR(2000#1)=0 だけ → 電源の入れ直し → 機械を読み直す → 2回目 = 残り。
「仮モーター」と言った道・どちらとも言っていない道は、今までのまま（2020 を書かない）。偽物の機械だけ（実機は未確認）。
"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nd287_app import easy_machine_in as M                      # noqa: E402
from test_easy_switch import SwitchBase, setUpModule, tearDownModule   # noqa: E402,F401
from test_easy_machine_in import PanelBase                      # noqa: E402


class Pure(unittest.TestCase):
    PROBE = {"axes": {3: {"motor_id": "288"}}}

    def rows(self, said_product, said_temp=False, probe=None):
        r = {"kind": "回転", "axis": "Z", "alternatives": ["Z"], "why": "", "pid": "285", "said_product": said_product}
        if said_temp:
            r.update(said_temp=True, temp={"no": "290"})
        return M.set_motors([r], probe or {"axes": {3: {"motor_id": "288"}}})[0]

    def test_said_product_writes_the_product_number_even_if_it_differs(self):
        r = self.rows(True)
        self.assertEqual((r["motor"], r["motor_rewrite"], r["motor_cur_unread"]), ("product", True, False))

    def test_not_said_stays_temporary(self):
        r = self.rows(False)
        self.assertEqual((r["motor"], r.get("motor_rewrite")), ("temp", None))

    def test_said_temp_wins_and_never_rewrites(self):
        r = self.rows(True, said_temp=True)
        self.assertEqual(r["motor"], "temp")
        self.assertFalse(r.get("motor_rewrite"))

    def test_unreadable_machine_number_still_writes_the_product_number(self):
        for mid in ("0", ""):
            r = self.rows(True, probe={"axes": {3: {"motor_id": mid}}})
            self.assertEqual((r["motor"], r["motor_rewrite"], r["motor_cur_unread"], r["motor_unread"]), ("product", True, True, False), mid)

    def test_same_number_needs_no_rewrite(self):
        r = self.rows(True, probe={"axes": {3: {"motor_id": "285"}}})
        self.assertEqual((r["motor"], r["motor_rewrite"]), ("product", False))


class Panel(PanelBase):
    said_product = True
    scenario = PanelBase.scenario

    def setUp(self):
        super().setUp()
        # SwitchBase と同じ、2000 などを機械に足す
        import test_easy_switch as ESW
        m = self.lib.m
        lines = m.param_dat.decode("latin-1").split("\n")
        have = {int(x[1:x.index("Q")]) for x in lines if x.startswith("N") and "Q" in x}
        end = max(i for i, x in enumerate(lines) if x.strip() == "%")
        for no, (ty, v) in ESW.EXTRA.items():
            if no in have:
                continue
            m.types[no] = ty
            for k in range(1, 13):
                m.params[(no, f"A{k}")] = v
            lines.insert(end, f"N{no:05d}Q1" + "".join(f"A{k}P{v}" for k, v in enumerate([v] * 12, 1)) + " ")
            end += 1
        m.param_dat = "\n".join(lines).encode("latin-1")
        from test_easy_semi import full_product
        self.prod = Path(self.settings["param_product_dir"])
        (self.prod / "R50014984.prm").write_text(full_product(), encoding="cp932")

    def decide(self, p):
        p.start()
        p.e_seiban.setText("50014984")
        p._search()
        p._main()
        if p.page == "how":
            p._how_choose("unit")
        from test_easy_machine_in import TestPanel
        TestPanel.pick(self, p, "23")
        p._main()
        p._read()
        self.assertTrue(p.rd["ok"], p.rd)
        p._main()
        self.assertEqual(p.page, "decide")
        for k, r in enumerate(list(p.rows)):
            if not r["axis"]:
                p._apply_axis(k, "Z")
        p._render()

    def machine(self, no):
        return self.lib.m.params[(no, "A3")]

    def test_two_stages_then_the_rest(self):
        p = self.panel()
        self.decide(p)
        r = p.rows[0]
        self.assertEqual((r["motor"], r["motor_rewrite"], r["motor_id"], r["pid"]), ("product", True, "290", "299"))
        self.assertNotIn("I", p.result().get("motor_temp") and "I" or "")
        p._main()                                                       # 書く頁（1回目）
        self.assertEqual(p.page, "write", p._job_error)
        self.assertIsNotNone(p.job["stage1"])
        self.assertEqual(sorted(it["no"] for it in p.job["items"]), [2000, 2020])
        self.assertEqual(self.machine(2020), "290")
        p._do_trial()
        self.assertTrue(p.trial_ok, p._outcome)
        n2020 = self.lib.calls.count("cnc_wrparam")
        p._do_write()
        self.assertEqual(p.page, "power", p._outcome)
        self.assertEqual(self.machine(2020), "299")
        self.assertEqual(self.machine(2000)[-2], "0")                     # DGPR(#1) = 0
        # 残りは、電源を入れ直すまで書いていない
        self.assertEqual(self.machine(2024), "0")
        # 電源の入れ直し（機械は DGPR を 1 に戻す）→ つなぎ直して2回目
        self.lib.m.set_param(2000, "A3", "00000010")
        p._main()
        self.assertEqual(p.page, "decide", (p.rd or {}).get("error"))
        self.assertIsNotNone(p.job, p._job_error)
        self.assertIsNone(p.job["stage1"])
        nos = {it["no"] for it in p.job["items"]}
        self.assertNotIn(2020, nos)
        self.assertTrue(nos)
        self.assertEqual(p.rows[0]["motor"], "product")
        self.assertFalse(p.rows[0]["motor_rewrite"])
        p._main()
        self.assertEqual(p.page, "write")
        p._do_trial()
        self.assertTrue(p.trial_ok, p._outcome)
        p._do_write()
        self.assertEqual(p.page, "power", p._outcome)
        self.assertEqual(self.machine(2020), "299")
        self.assertEqual(self.machine(2024), "69")                       # 製品の値（残り）
        p._main()
        self.assertTrue(p._checked["all_ok"], p._checked)

    def test_unread_machine_number_also_goes_two_stages(self):
        self.lib.m.set_param(2020, "A3", "0")
        p = self.panel()
        self.decide(p)
        self.assertTrue(p.rows[0]["motor_cur_unread"])
        p._main()
        self.assertEqual(p.page, "write", p._job_error)
        self.assertEqual(sorted(it["no"] for it in p.job["items"]), [2000, 2020])

    def test_not_said_keeps_the_old_temporary_motor(self):
        self.said_product = False
        p = self.panel()
        self.decide(p)
        self.assertEqual(p.rows[0]["motor"], "temp")
        p._main()
        self.assertIsNone(p.job["stage1"])
        self.assertNotIn(2020, [it["no"] for it in p.job["items"]])


if __name__ == "__main__":
    unittest.main()
