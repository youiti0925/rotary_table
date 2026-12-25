# -*- coding: utf-8 -*-
"""フルクロの FSSB（別置の口）: 人に聞いて、画面で入れてもらい、読んで確かめる。アプリは書かない。偽物の機械だけ。"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nd287_app import easy_machine_in as M                      # noqa: E402
from nd287_app import fssb as F                                  # noqa: E402
from test_easy_switch import PanelFlow, setUpModule, tearDownModule   # noqa: E402,F401


def text(**lines):
    return "%\n" + "\n".join(f"N{int(k[1:]):05d}Q1" + "".join(f"A{i}P{v}" for i, v in enumerate(vals, 1)) + " "
                             for k, vals in lines.items()) + "\n%\n"


def job(raw, new=None, axes=("B",), items=()):
    return {"axes": list(axes), "newtext": new or raw, "items": list(items), "expected": len(items), "verify_keys": []}


FULL = ["00100000"] * 4 + ["00100010", "00100000"]
SEMI = ["00100000"] * 6


class Pure(unittest.TestCase):
    def test_asks_only_when_the_axis_becomes_full(self):
        raw = text(n1815=SEMI, n24096=[0] * 6)
        self.assertEqual(F.needs(job(raw), raw), [])
        full = text(n1815=FULL, n24096=[0] * 6)
        self.assertEqual(F.needs(job(raw, full), raw), [{"axis": "B", "n": 5, "now": 0}])

    def test_no_number_on_this_machine_means_no_question(self):
        raw = text(n1815=FULL)
        self.assertEqual(F.needs(job(raw), raw), [])

    def test_1936_style_counts_from_zero(self):
        raw = text(n1815=FULL, n1905=["00000000"] * 4 + ["01000000", "00000000"], n1936=[0, 0, 0, 0, 1, 0])
        self.assertEqual(F.needs(job(raw), raw)[0]["now"], 2)

    def test_must_choose_and_not_twice(self):
        raw = text(n1815=["00100010"] * 6, n24096=[0] * 6)
        asked = F.needs(job(raw, axes=("A", "B")), raw)
        self.assertIn("選んで", F.problem(raw, asked, {4: 1}))
        self.assertIn("同じ口", F.problem(raw, asked, {4: 1, 5: 1}))
        self.assertEqual(F.problem(raw, asked, {4: 1, 5: 2}), "")

    def test_port_used_by_another_axis_is_refused(self):
        raw = text(n1815=FULL, n24096=[0, 0, 0, 3, 4, 0])          # 35号機の控え（A=3・B=4）
        asked = F.needs(job(raw), raw)
        self.assertIn("A4", F.problem(raw, asked, {5: 3}))
        self.assertEqual(F.problem(raw, asked, {5: 4}), "")
        self.assertTrue(F.done_already(asked, {5: 4}))

    def test_screen_numbers_are_never_in_the_write_list(self):
        raw = text(n1815=FULL, n24096=[0] * 6, n1821=[1] * 6)
        new = text(n1815=FULL, n24096=[0, 0, 0, 0, 2, 0], n1821=[1, 1, 1, 1, 7, 1])
        items = [{"no": 24096, "label": "A5", "old": "0", "new": "2"}, {"no": 1821, "label": "A5", "old": "1", "new": "7"}]
        out = F.strip(job(raw, new, items=items))
        self.assertEqual([it["no"] for it in out["items"]], [1821])
        self.assertIn("N24096Q1A1P0A2P0A3P0A4P0A5P0", out["newtext"])


class Panel(PanelFlow):
    """今までの道でフルを書くと、書いたあとに FSSB の頁が出る。"""

    def setUp(self):
        super().setUp()
        m = self.lib.m
        m.types[24096] = 69
        for k in range(1, 13):
            m.params[(24096, f"A{k}")] = "0"
        lines = m.param_dat.decode("latin-1").split("\n")
        end = max(i for i, x in enumerate(lines) if x.strip() == "%")
        lines.insert(end, "N24096Q1" + "".join(f"A{k}P0" for k in range(1, 13)) + " ")
        m.param_dat = "\n".join(lines).encode("latin-1")

    def to_fssb(self):
        p = self.panel()
        self.to_decide(p, choose=False)
        p._main()
        p._do_trial()
        self.assertTrue(p.trial_ok, p._outcome)
        p._do_write()
        self.assertEqual(p.page, "fssb", p._outcome)
        return p

    def test_page_shows_0iMD_key_photo(self):
        """FSSB の頁は、0i-MD の実物の写真（押すキーを丸と番号で示したもの）を出す（2026-12-25 ゆうさんの写真）。"""
        from nd287_app import easy_photo
        self.assertIsNotNone(easy_photo.builtin("fssb_keys_0iMD"))
        p = self.to_fssb()
        self.assertIsNotNone(getattr(p.art, "_pix", None))

    def test_cannot_go_on_without_choosing_and_app_does_not_write_it(self):
        p = self.to_fssb()
        self.assertFalse(p.b_main.isEnabled())
        p._main()
        self.assertEqual(p.page, "fssb")
        w = self.writes()
        p._set_fssb(3, 2)
        self.assertTrue(p.b_main.isEnabled())
        p._main()
        self.assertEqual(p.page, "power")
        self.assertEqual(self.writes(), w)
        self.assertNotIn(24096, [it["no"] for it in p.job["items"]])

    def test_readback_checks_what_the_person_set(self):
        p = self.to_fssb()
        p._set_fssb(3, 2)
        p._main()
        p._main()                                                   # まだ画面で入れていない
        self.assertFalse(p._checked["all_ok"])
        bad = [r for r in p._checked["rows"] if not r["ok"]]
        self.assertEqual([(r["no"], r["label"]) for r in bad], [(24096, "A3")])
        self.assertIn("M1 を 2", bad[0]["note"])
        p._fssb_again()
        self.assertEqual(p.page, "fssb")
        p._main()
        self.lib.m.params[(24096, "A3")] = "2"                      # 人が FSSB 画面で入れた
        p._main()
        self.assertTrue(p._checked["all_ok"], p._checked)


for _name in [n for n in dir(PanelFlow) if n.startswith("test_")]:
    setattr(Panel, _name, None)                                    # 切替の試験は test_easy_switch で回す
del PanelFlow, _name

if __name__ == "__main__":
    unittest.main()


class LongText(unittest.TestCase):
    def test_long_text_row_goes_to_notes(self):
        from nd287_app import easy_live as EL
        t = {"headers": ["", "精度PP"], "rows": [[("傾斜 CW", "#000000"), ("9.8\"", "#000000")],
                                                   [("センタハイト", "#000000"), ("+90° の点がありません（前後の測定点が無い）", "#000000")]]}
        m = EL.merge_tables([t])
        self.assertEqual([r[0][0] for r in m["rows"]], ["傾斜 CW"])
        self.assertIn("前後の測定点が無い", m["notes"][0][0])


class KeepModelSuffix(unittest.TestCase):
    def test_handoff_does_not_drop_the_comma_part(self):
        from types import SimpleNamespace as NS
        from nd287_app import gui
        seen = []
        e = NS(text=lambda: "RTT-457,WB", setText=seen.append)
        host = NS(e_model=e, mode_combo=NS(setCurrentText=lambda t: None), current_mode=lambda: "回転分割",
                  note_two_axis=lambda *a: None, on_model_entered=lambda: None, _refresh_flow=lambda: None,
                  statusBar=lambda: NS(showMessage=lambda *a: None))
        gui.MainWindow._apply_wizard_handoff(host, {"model": "RTT-457", "steps": [{"mode": "回転分割"}]})
        self.assertEqual(seen, [])


class NoWorm(unittest.TestCase):
    def test_memo_row_measures_the_wheel_only(self):
        from nd287_app import kind_conditions as K, fanuc
        rec = {"型式": "X", "開始角度": -110, "終了角度": 110, "刻み": 10, "メモ": "このスケールはウォームを測らない"}
        p = K.params(rec, True)
        self.assertTrue(p["no_worm"])
        self.assertFalse(K.params(dict(rec, **{"メモ": ""}), True)["no_worm"])
        text = fanuc.generate(fanuc.FanucConfig(), rotary=False, wheel_pitch=10, wheel_start=-110, wheel_end=110,
                              worm_pitch=0.0 if p["no_worm"] else p["worm_pitch"], worm_range=p["worm_range"],
                              include_repeat=False)
        self.assertNotIn("WORM", text)
        self.assertIn("WHEEL CW", text)


class DriveChoice(unittest.TestCase):
    def test_hidden_when_the_model_has_no_drive_row(self):
        from nd287_app import easy_mode as E
        cls = next(c for c in vars(E).values() if isinstance(c, type) and "_drop_drive" in vars(c))
        me = type("M", (), {"ctx": {}, "DRIVE_KIND": "セミ・駆動装置"})()
        allk = [{"kind": k} for k in ("セミ・モーター", "セミ・駆動装置", "フル・スケール付き")]
        st = {"kinds": [allk[0], allk[2]], "all": allk, "chosen": ""}
        self.assertEqual(len(cls._drop_drive(me, st)["all"]), 2)
        self.assertEqual(len(cls._drop_drive(me, dict(st, kinds=[]))["all"]), 3)      # 登録の無い型式は今までどおり
        me.ctx = {"how_choice": "drive"}
        self.assertEqual(len(cls._drop_drive(me, st)["all"]), 3)


class FullChosenButSemiData(unittest.TestCase):
    def test_asks_for_the_port_of_the_axis_measured_as_full(self):
        raw = text(n1815=SEMI, n24096=[0] * 6)
        self.assertEqual(F.needs(job(raw), raw), [])
        self.assertEqual([a["axis"] for a in F.needs(dict(job(raw), fssb_axes=["B"]), raw)], ["B"])
        full = job(raw, text(n1815=FULL, n24096=[0] * 6), axes=("A", "B"))
        self.assertEqual([a["axis"] for a in F.needs(dict(full, fssb_axes=["A"], fssb_skip=True), raw)], ["A"])
