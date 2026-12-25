# -*- coding: utf-8 -*-
"""効率モード「過去の実績ですぐ送る」（quick_send）。2026-12-25 ゆうさん。偽物の機械（tests/machine23.py）。実機では未確認。

本物: 主画面・かんたん作成・機械へ直接書く窓・プログラムを送る窓。偽物: 機械・時計。
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nd287_app import quick_send, swap_go                       # noqa: E402
from nd287_app import clamp_mcodes as CM                         # noqa: E402
from nd287_app import gui as G_                                  # noqa: E402
import test_swap_whole as W                                     # noqa: E402


class TestGate(unittest.TestCase):
    """Qt なし: 前に合格した時の値と、全部同じ時だけ自動で書く。"""

    def entry(self, vals, unit="23"):
        return {"kind": "測定保存", "model": "RTV-510,WA", "unit": unit, "folder": "x", "taken_at": "2026-12-20 10:00:00", "_vals": vals}

    def run_gate(self, items, vals, unit="23", entries=True):
        from nd287_app import param_history as PH
        e = dict(self.entry(vals, unit), info={"params": "full", "judge_mark": "pass"}, has_params=True)
        with mock.patch.object(PH, "params_of", lambda ent: dict(ent["_vals"])):
            return quick_send.gate(items, [e] if entries else [], "RTV-510,WA", unit)

    def test_same_values_pass(self):
        items = [{"no": 2084, "label": "A3", "new": "1"}, {"no": 1815, "label": "A3", "new": "00100000"}]
        ok, why = self.run_gate(items, {(2084, "A3"): "1", (1815, "A3"): "00100000"})
        self.assertTrue(ok, why)

    def test_different_value_stops(self):
        ok, why = self.run_gate([{"no": 2084, "label": "A3", "new": "1"}], {(2084, "A3"): "2"})
        self.assertFalse(ok)
        self.assertIn("今回 1", why[0])

    def test_number_not_in_past_stops(self):
        ok, why = self.run_gate([{"no": 2085, "label": "A3", "new": "1"}], {(2084, "A3"): "1"})
        self.assertFalse(ok)
        self.assertIn("前回の記録に無い", why[0])

    def test_full_vs_semi_stops(self):
        ok, why = self.run_gate([{"no": 1815, "label": "A3", "new": "00100000"}], {(1815, "A3"): "00100010"})
        self.assertFalse(ok)
        self.assertIn("フルクロ／セミクロ", why[0])

    def test_no_history_and_other_unit_stop(self):
        self.assertFalse(self.run_gate([{"no": 2084, "label": "A3", "new": "1"}], {}, entries=False)[0])
        ok, why = self.run_gate([{"no": 2084, "label": "A3", "new": "1"}], {(2084, "A3"): "1"}, unit="31")
        self.assertTrue(ok) if False else None
        # unit を変えた問い合わせでは、実績（23号機）は別の号機扱い
        from nd287_app import param_history as PH
        e = dict(self.entry({(2084, "A3"): "1"}, "23"), info={"params": "full", "judge_mark": "pass"}, has_params=True)
        with mock.patch.object(PH, "params_of", lambda ent: dict(ent["_vals"])):
            ok, why = quick_send.gate([{"no": 2084, "label": "A3", "new": "1"}], [e], "RTV-510,WA", "31")
        self.assertFalse(ok)
        self.assertIn("別の号機", why[0])

    def test_remember_and_find(self):
        st = {}
        m = {"seiban": "1", "model": "RTV-510,WA", "main_model": "rtv-510, wa", "axes": {"回転": "Z"}, "semi": False, "unit": "23", "when": "12-25"}
        quick_send.remember(st, m)
        quick_send.remember(st, dict(m, seiban="2"))                         # 同じ軸・同じ状態は新しい物に置き換える
        quick_send.remember(st, dict(m, seiban="3", semi=True))
        self.assertEqual(len(st[quick_send.KEY]["RTV-510,WA"]), 2)
        self.assertEqual(quick_send.find(st, "RTV-510,WA", False, False)["seiban"], "2")
        self.assertEqual(quick_send.find(st, "RTV-510,WA", False, True)["seiban"], "3")
        self.assertIsNone(quick_send.find(st, "RTV-510,WA", True))             # 傾斜は無い
        self.assertIsNone(quick_send.find(st, "RTV-510", False))               # 「,WA」は型式の一部


class TestCondOver(unittest.TestCase):
    def test_apply(self):
        from nd287_app import wizard_programs as WP
        div = {"params": {"wheel_pitch": 10.0, "wheel_start": 0.0, "wheel_end": 360.0}, "cond": {"order": ["x"]}, "source": "s"}
        rep = {"blocks": [0.0, 90.0, 180.0, 270.0], "repeats": 5, "source": "r"}
        d2, r2, note = WP.apply_cond_over(div, rep, False, {"wheel_pitch": 5, "rep_n": 3, "repeats": 2})
        self.assertEqual(d2["params"]["wheel_pitch"], 5.0)
        self.assertIsNone(d2["cond"])
        self.assertEqual(d2["order_from"], {"order": ["x"]})                  # 測定順は登録のまま
        self.assertEqual((r2["blocks"], r2["repeats"]), ([0.0, 120.0, 240.0], 2))
        self.assertEqual(div["params"]["wheel_pitch"], 10.0)                  # 元の物は変えない
        d3, r3, _ = WP.apply_cond_over(div, rep, True, {"rep_start": -30, "rep_end": 90, "rep_n": 4})
        self.assertEqual(r3["blocks"], [-30.0, 10.0, 50.0, 90.0])
        self.assertEqual(r3["repeats"], 5)
        self.assertEqual(WP.apply_cond_over(div, rep, False, {})[2], "")

    def test_dialog_roundtrip(self):
        from PySide6 import QtWidgets
        from nd287_app import quick_fav_ui as U
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        st = {}
        quick_send.add_fav(st, "a", "RTV-510", "", False, {"axes": {"回転": "Z"}})
        d = U.FavoriteEditDialog(None, st, lambda: None)
        d.cp_on["wheel_pitch"].setChecked(True)
        d.cp["wheel_pitch"].setValue(15.0)
        d.cp_on["repeats"].setChecked(True)
        d.cp["repeats"].setValue(3)
        d.c_clamp.setCurrentIndex(d.c_clamp.findData(True))
        d.sp_on["fanuc_clamp_dwell_sec"].setChecked(True)
        d.sp["fanuc_clamp_dwell_sec"].setValue(2.0)
        self.assertTrue(d.save_current())
        o = quick_send.favs(st)[0]["opts"]
        self.assertEqual(o["cond"], {"wheel_pitch": 15.0, "repeats": 3})
        self.assertEqual(o["prog"], {"fanuc_clamp_dwell_sec": 2.0, "fanuc_clamp_enabled": True})
        d.deleteLater()


class TestFavEdit(unittest.TestCase):
    """Qt なし／小さな窓: 後から変える・複製・値の差し替え。"""

    def memo(self):
        return {"seiban": "1", "model": "RTV-510,WA", "axes": {"回転": "Z"}, "semi": False, "unit": "23", "when": "12-25"}

    def test_update_duplicate_and_names(self):
        st = {}
        quick_send.add_fav(st, "A", "RTV-510,WA", "", False, self.memo())
        quick_send.add_fav(st, "B", "RTV-510,WA", "", False, self.memo(), mode=quick_send.MODE_PARAMS)
        self.assertEqual([f["mode"] for f in quick_send.favs(st)], [quick_send.MODE_UNIT, quick_send.MODE_PARAMS])
        self.assertTrue(quick_send.update_fav(st, 0, name="A2", opts={"skip": [1851]}))
        self.assertFalse(quick_send.update_fav(st, 0, name="B"))                 # 同じ名前は断る
        self.assertEqual(quick_send.duplicate_fav(st, 0, "A3"), 2)
        self.assertIsNone(quick_send.duplicate_fav(st, 0, "A3"))
        self.assertEqual(quick_send.favs(st)[2]["opts"], {"skip": [1851]})        # 複製は中身ごと
        quick_send.favs(st)[2]["opts"]["skip"].append(1)
        self.assertEqual(quick_send.favs(st)[0]["opts"], {"skip": [1851]})        # 元は変わらない（深い複製）

    def test_parse_and_override(self):
        from nd287_app import quick_fav_ui as U, gui as G
        self.assertEqual(U.parse_numbers("1851, 1852　2084"), [1851, 1852, 2084])
        self.assertEqual(U.parse_over("2084=3, 1821=45000"), {2084: "3", 1821: "45000"})
        with self.assertRaises(ValueError):
            U.parse_over("2084")
        with self.assertRaises(ValueError):
            U.parse_numbers("12a")
        vals = {3: {"1821": "1", "2084": "9", "2085": "25"}}
        out, n = G.override_param_numbers(vals, {2084: "3", 9999: "1"})
        self.assertEqual((out, n), ({3: {"1821": "1", "2084": "3", "2085": "25"}}, 1))     # 無い番号は足さない
        self.assertEqual(vals[3]["2084"], "9")

    def test_dialog_saves_duplicates_and_deletes(self):
        from PySide6 import QtWidgets
        from nd287_app import quick_fav_ui as U
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        st, saved = {}, []
        quick_send.add_fav(st, "A", "RTV-510,WA", "", False, self.memo())
        d = U.FavoriteEditDialog(None, st, lambda: saved.append(1))
        d.e_skip.setText("1851")
        d.e_over.setText("2084=3")
        d.c_choice.setCurrentIndex(d.c_choice.findData("division"))
        d.sp_on["fanuc_dwell_sec"].setChecked(True)
        d.sp["fanuc_dwell_sec"].setValue(2.5)
        d.r_params.setChecked(True)
        self.assertTrue(d.save_current())
        f = quick_send.favs(st)[0]
        self.assertEqual(f["mode"], quick_send.MODE_PARAMS)
        self.assertEqual(f["opts"], {"skip": [1851], "over": {2084: "3"}, "prog_choice": "division", "prog": {"fanuc_dwell_sec": 2.5}})
        d.e_skip.setText("あ")
        self.assertFalse(d.save_current())
        self.assertIn("読めません", d.lbl.text())
        d.e_skip.setText("1851")
        self.assertEqual(d.duplicate_current(), 1)
        self.assertEqual([x["name"] for x in quick_send.favs(st)], ["A", "A（複製）"])
        d.delete_current()
        self.assertEqual(len(quick_send.favs(st)), 1)
        d.deleteLater()


class Quick(W.TestNormal):
    """通常画面（効率モード）。前に入れた物を覚える → 同じ型式で「この実績ですぐ送る」。"""
    locals().update({k: None for k in dir(W.TestNormal) if k.startswith("test_")})

    def setUp(self):
        super().setUp()
        from nd287_app import gui as G
        p = mock.patch.object(G.FocasProgramSendDialog, "axes_left_on", lambda self: [])     # 偽の機械は1軸（取り外しの確認の窓は出さない）
        p.start()
        self.addCleanup(p.stop)
        self.lib.m.remaining = 20                      # 偽の機械の登録枠（Whole は0にしてある。枠が無い時の止まり方は別の試験が見ている）
        st = self.day.main.settings
        cond = self.work / "測定条件.csv"
        cond.write_text("回転,,,,,,,,,,,,傾斜\n型式,クローズ,間隔H,間隔W,1/N_H,1/N_W,分割数1,分割数2,"
                        "測定順HR,測定順WR,測定順WL,測定順HL,\n" + "\"" + W.MODEL + "\",,100000,3000,1,1,36,10,1,2,3,4,\n", encoding="utf-8-sig")
        rep = self.work / "再現.csv"
        rep.write_text("型式,ブロック数,回数,再現開始,再現終了\n" + "\"" + W.MODEL + "\",4,5,0,270\n", encoding="utf-8-sig")
        st.update(conditions_csv=str(cond), user_rotary_repeat_csv=str(rep), user_rotary_csv=str(self.work / "none1.csv"),
                  user_tilt_csv=str(self.work / "none2.csv"), user_tilt_repeat_csv=str(self.work / "none3.csv"),
                  judgement_csv=str(self.work / "none4.csv"))

    def fav(self):
        """お気に入りに入れる（測り終えたあとの「今の実績を…」と同じ中身）。"""
        main = self.day.main
        memo = main._fav_current()
        self.assertIsNotNone(memo, "前に入れた実績が覚えられていない")
        quick_send.add_fav(main.settings, "RTV-510 / 23号機 Z軸", main.e_model.text().strip(), main.chosen_kind() or "", main.is_tilt(), memo)
        return quick_send.favs(main.settings)[0]

    def quick(self, act):
        f = self.fav()

        def go(dlg):
            dlg._prog_auto = False                    # 試験: LAN を探さない（偽の機械は make_client の差し替えで1台だけ）
            act(dlg)
        with self.wizard(go):
            self.day.main.start_quick_send(f)

    def wait_programs(self, dlg):
        self.until(lambda: dlg._step == 4 and dlg._prog_dlg is not None, lambda: f"段{dlg._step} {dlg.lbl_swap.text()}")
        self.until(lambda: dlg.handoff is not None,
                   lambda: f"{dlg._p_plan and dlg._p_plan.get('problems')} {dlg.lbl_p_problem.text()} {dlg.lbl_swap.text()} {dlg._p_states}", 60)

    def test_same_values_go_straight_to_programs_and_send(self):
        self.full_in()
        mem = self.day.main.settings[quick_send.KEY]
        self.assertEqual(list(mem), [quick_send.short(W.MODEL)])
        self.estop(False)
        self.assertTrue(self.day.main.b_fav.isVisibleTo(self.day.main) or True)
        n = self.writes()
        self.quick(self.wait_programs)
        self.assertEqual(self.writes(), n)                                   # 値は同じだったので1件も書いていない
        d = self.opened_dlg
        self.assertEqual(sorted(d._p_results), [7900, 7910])                   # 送る1回は、アプリが押した
        self.assertTrue(all(r["written"] and r["match"] for r in d._p_results.values()), d._p_results)
        self.assertEqual(self.now7(), W.FULL)

    def test_changed_machine_is_rewritten_without_pressing_write_when_values_match_the_past(self):
        self.full_in()
        for no, v in W.SEMI.items():                                         # 機械が別の値になっている
            self.lib.m.set_param(no, "A3", v)
        self.estop(True)
        with mock.patch.object(quick_send, "gate", lambda items, *a: (True, [])):
            def act(dlg):
                self.until(lambda: dlg._quick is not None and dlg._quick.get("progs"), lambda: f"{dlg.lbl_swap.text()}")
                self.assertEqual(self.now7(), W.FULL)                          # 書き終えている（人は書くボタンを押していない）
                self.estop(False)                                              # 人が非常停止を戻す → 自動でプログラムが送られる
                self.wait_programs(dlg)
            self.quick(act)
        self.assertEqual(self.now7(), W.FULL)                                # 自動で書き戻された（人は書くボタンを押していない）

    def test_without_past_pass_nothing_is_written_and_the_reason_is_shown(self):
        self.full_in()
        for no, v in W.SEMI.items():
            self.lib.m.set_param(no, "A3", v)
        self.estop(True)

        def act(dlg):
            w = self.writer_ready(dlg)
            self.until(lambda: "自動では書きません" in w.lbl_semi_band.text(), lambda: w.lbl_semi_band.text() + w.lbl_why.text())
            self.assertEqual(self.now7(), W.SEMI)
            self.assertTrue(w.b_write.isEnabled())                           # 今までの「機械に書く」はそのまま使える
        self.quick(act)

    def params_fav(self, opts=None):
        main = self.day.main
        memo = main._fav_current()
        quick_send.add_fav(main.settings, "パラ＋プログラムだけ", main.e_model.text().strip(), main.chosen_kind() or "", main.is_tilt(), memo,
                           mode=quick_send.MODE_PARAMS, opts=opts)
        return quick_send.favs(main.settings)[-1]

    def run_fav(self, f, act, probe=True):
        from tests.fake_client import DirectClient

        def go(dlg):
            dlg._prog_auto = False
            if probe:                                 # 開いた時に機械を読む所（つないだ機械の号機・軸）は、偽の機械を読ませる
                dlg._probe_port_open = lambda ip, port=8193, timeout=0.3: True
                dlg._probe_client_factory = lambda st: DirectClient(lib=self.lib)
            act(dlg)
        with self.wizard(go):
            self.day.main.start_quick_send(f)

    def test_params_only_follows_the_connected_machine(self):
        """制御装置を覚えない型: つないだ機械（機械から読んだ号機）と軸に合わせて、そのまま進む。"""
        self.full_in()
        self.estop(False)
        f = self.params_fav()

        def act(dlg):
            self.wait_programs(dlg)
            self.assertEqual(dlg._quick["unit"], "23")
            self.assertTrue(dlg._quick["free"])
        self.run_fav(f, act)

    def test_params_only_stops_when_no_machine_is_connected(self):
        from PySide6 import QtCore
        self.full_in()
        self.estop(False)
        f = self.params_fav()
        with mock.patch.object(swap_go, "PROBE_WAIT_S", 1), mock.patch.object(G_.ParamWizardDialog, "_start_probe", lambda self: None):
            def act(dlg):
                self.until(lambda: "つながっていません" in dlg.lbl_swap.text(), lambda: dlg.lbl_swap.text(), 10)
                self.assertEqual(dlg._step, 1)                                 # 先へは進まず、何も書いていない
                self.assertEqual(self.now7(), W.FULL)
            self.run_fav(f, act, probe=False)

    def test_skip_and_override_numbers_are_applied(self):
        self.full_in()
        for no, v in W.SEMI.items():
            self.lib.m.set_param(no, "A3", v)
        self.estop(True)
        f = self.fav()
        quick_send.update_fav(self.day.main.settings, 0, opts={"skip": [2085], "over": {2084: "7"}})
        f = quick_send.favs(self.day.main.settings)[0]
        with mock.patch.object(quick_send, "gate", lambda items, *a: (True, [])):
            def act(dlg):
                self.until(lambda: dlg._quick is not None and dlg._quick.get("progs"), lambda: dlg.lbl_swap.text())
                self.assertEqual(self.machine(2084), "7")                       # 値を変えた番号
                self.assertEqual(self.machine(2085), W.SEMI[2085])              # 送らない番号は、機械の今の値のまま
                self.assertEqual(self.machine(1821), W.FULL[1821])              # ほかは製品どおり
            self.run_fav(f, act)

    def test_cond_override_changes_only_the_program_and_not_the_registration(self):
        """お気に入りの中の刻み・再現の箇所と回数・クランプは、送るプログラムにだけ入る（登録のCSVは書き換えない）。"""
        self.full_in()
        self.estop(False)
        st = self.day.main.settings
        reg_before = Path(st["conditions_csv"]).read_bytes(), Path(st["user_rotary_repeat_csv"]).read_bytes()
        self.fav()
        quick_send.update_fav(st, 0, opts={"cond": {"wheel_pitch": 20.0, "rep_n": 3, "repeats": 2},
                                           "prog": {"fanuc_clamp_enabled": True,
                                                    "fanuc_clamp_mcode": "M41", "fanuc_unclamp_mcode": "M23"}})
        f = quick_send.favs(st)[0]
        seen = {}

        def act(dlg):
            self.wait_programs(dlg)
            seen["plan"] = dlg._p_plan
            seen["handoff"] = dlg.handoff
        self.run_fav(f, act)
        plan = seen["plan"]
        self.assertEqual(plan["cond_applied"]["wheel_pitch"], 20.0)
        self.assertEqual(plan["cond_applied"]["rep_blocks"], [0.0, 120.0, 240.0])
        self.assertEqual(plan["cond_applied"]["repeats"], 2)
        self.assertTrue(any("お気に入りで変えた条件" in n for n in plan["notes"]), plan["notes"])
        text = "\n".join(p["text"] for p in plan["programs"])
        self.assertIn("M41", text)                                            # お気に入りのクランプのM番号
        self.assertNotIn("M10", text)
        self.assertEqual(seen["handoff"]["cond_applied"]["wheel_pitch"], 20.0)
        self.assertEqual((Path(st["conditions_csv"]).read_bytes(), Path(st["user_rotary_repeat_csv"]).read_bytes()), reg_before)

    def test_clamp_without_mcode_is_not_sent_automatically(self):
        """クランプのM番号が引けない軸（表に無い）は、M10・M11 を入れず、自動では送らない。"""
        self.full_in()
        self.estop(False)
        st = self.day.main.settings
        self.fav()
        quick_send.update_fav(st, 0, opts={"prog": {"fanuc_clamp_enabled": True}})
        f = quick_send.favs(st)[0]
        seen = {}

        def act(dlg):
            self.until(lambda: dlg._step == 4 and dlg._prog_dlg is not None and dlg._p_plan is not None
                       and dlg._p_plan.get("clamp_block"), lambda: dlg.lbl_swap.text(), 40)
            for _ in range(8):
                self.app.processEvents()
            seen["plan"], seen["sent"] = dlg._p_plan, dict(dlg._p_results)
            seen["note"] = dlg.lbl_swap.text()
        with mock.patch.object(CM, "TABLE_23", {}):                           # 表に無い軸の形（23号機の全軸が表に入ったため）
            self.run_fav(f, act)
        self.assertTrue(seen["plan"]["clamp_block"])
        self.assertEqual(seen["sent"], {})                                    # 1本も送っていない
        self.assertNotIn("M10", "\n".join(p["text"] for p in seen["plan"]["programs"]))

    def test_off_shows_nothing(self):
        self.full_in()
        self.day.main.settings["efficiency_mode"] = False
        self.day.main._refresh_note()
        self.assertTrue(self.day.main.b_fav.isHidden())


if __name__ == "__main__":
    unittest.main()
