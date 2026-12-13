# -*- coding: utf-8 -*-
"""測定の種類（モーター／駆動装置／フルクロ）を、登録が無い型式でも選べること（2026-12-05）。
・型式の下に3つの種類を必ず出す。機械の1815（フル/セミ）で先に選び、人は選び直すだけ
・選んだ種類は保存の CSV に残り、読み戻すと画面に戻る（旧形式 BS/KS/RS/RSK の中身は変えない）
・［この型式・種類で登録］で、その場の測定条件を 測定条件_種類別.xlsx に1行だけ登録（ほかの種類・規格の欄は触らない）
・はじめてモードでも、登録が無い型式で3つの種類を出し、登録すると次から選ぶだけで入る
表・保存先はすべて一時フォルダ。"""
import copy
from PySide6 import QtWidgets
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nd287_app import kind_conditions as K
from nd287_app import kind_runtime as KR


class TestRuntimeParts(unittest.TestCase):
    def test_kind_of_label(self):
        self.assertEqual(KR.kind_of_label("モーター"), "セミ・モーター")
        self.assertEqual(KR.kind_of_label("フルクロ"), "フル・スケール付き")
        self.assertEqual(KR.kind_of_label("セミ・駆動装置"), "セミ・駆動装置")
        self.assertEqual(KR.kind_of_label(""), "")
        self.assertEqual(KR.kind_of_label("なにか"), "")

    def test_kind_from_loop(self):
        self.assertEqual(KR.kind_from_loop("フル"), "フル・スケール付き")
        self.assertEqual(KR.kind_from_loop("セミ"), "セミ・モーター")
        self.assertEqual(KR.kind_from_loop("セミ", "セミ・駆動装置"), "セミ・駆動装置")
        self.assertEqual(KR.kind_from_loop("セミ", "フル・スケール付き"), "セミ・モーター")
        self.assertEqual(KR.kind_from_loop(None, "セミ・駆動装置"), "")

    def test_kind_from_serial(self):
        self.assertEqual(KR.kind_from_serial("50014861C"), "フル・スケール付き")
        self.assertEqual(KR.kind_from_serial("50014861KG"), "セミ・駆動装置")
        self.assertEqual(KR.kind_from_serial("50014861KC"), "フル・スケール付き")
        self.assertEqual(KR.kind_from_serial("50014861IG"), "セミ・モーター")
        self.assertEqual(KR.kind_from_serial("50014861"), "")
        self.assertEqual(KR.kind_from_serial("50014861C-X1"), "フル・スケール付き")
        self.assertEqual(KR.kind_from_serial("C"), "フル・スケール付き")
        self.assertEqual(KR.kind_from_serial(""), "")
        for x in ("246847K2", "246847K3", "246847K4", "246847KG2", "1578192K-2", "K2"):   # 数字で終わる末尾（旧データで約1,500本）
            self.assertEqual(KR.kind_from_serial(x), "セミ・駆動装置", x)
        self.assertEqual(KR.kind_from_serial("246847C2"), "フル・スケール付き")
        self.assertEqual(KR.kind_from_serial("246847-2"), "")
        # 実験スレッドが旧データ 77,789 本に当てて食い違った形（取り込み側にそろえる）
        self.assertEqual(KR.kind_from_serial("162448Ｋ-Ｘ1"), "セミ・駆動装置")     # 全角
        self.assertEqual(KR.kind_from_serial("167079ＭKR-X2"), "セミ・モーター")
        for x in ("167200T-C", "190096IR-0304C", "056277S_UCL", "169226M-0713_FM_04_TCL"):   # - や _ の後はメモ
            self.assertEqual(KR.kind_from_serial(x), "セミ・モーター", x)
        # 数字と末尾のあいだに区切りが1つ（旧データ270本）
        for x, k in (("158009-TS", "セミ・モーター"), ("167027-C", "フル・スケール付き"), ("158025-K", "セミ・駆動装置"),
                     ("266587-K2-1X", "セミ・駆動装置"), ("1769342-IYR", "セミ・モーター"), ("158025_K", "セミ・駆動装置"),
                     ("158025 C", "フル・スケール付き"), ("246847-2", ""), ("246847--K", "")):
            self.assertEqual(KR.kind_from_serial(x), k, x)

    def test_screen_row(self):
        v = dict(wheel=5, worm=0.5, range=5, start=0, wstart=-30, wend=90, blocks=4, repeats=7, rstart=0, rend=270)
        self.assertEqual(KR.screen_row(False, v), {"ホイール刻み": "5", "ウォーム刻み": "0.5", "ウォーム範囲": "5", "ウォーム開始": "0"})
        t = KR.screen_row(True, v, division=True, repeat=True, scale="RCN")
        self.assertEqual((t["開始角度"], t["終了角度"], t["刻み"], t["ブロック数"], t["回数"], t["スケール名"]),
                         ("-30", "90", "5", "4", "7", "RCN"))
        self.assertNotIn("ホイール刻み", t)
        r = KR.screen_row(False, v, division=False, repeat=True)
        self.assertNotIn("ホイール刻み", r)
        self.assertEqual(r["再現終了"], "270")

    def test_register_one_keeps_other_kinds_and_judgement(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        p = d / K.FILE_NAME
        K.build_template(p, [{"型式": "AA-1", "測定の種類": "フル・スケール付き", "ホイール刻み": 5, "MAXB": 20},
                             {"型式": "AA-1", "測定の種類": "", "ホイール刻み": 10}])
        st = {"kind_conditions_xlsx": str(p)}
        path, existed = KR.register_one(st, "AA-1", False, "セミ・モーター", {"ホイール刻み": "0.5"})
        self.assertFalse(existed)
        t = K.load(path)
        self.assertEqual(K.kinds_of(t, "AA-1", False), ["フル・スケール付き", "セミ・モーター"])
        self.assertEqual(K.params(K.find(t, "AA-1", False, "セミ・モーター"), False)["wheel_pitch"], 0.5)
        _p, existed = KR.register_one(st, "AA-1", False, "フル・スケール付き", {"ホイール刻み": "2"})   # 書き換え
        self.assertTrue(existed)
        t = K.load(path)
        full = K.find(t, "AA-1", False, "フル・スケール付き")
        self.assertEqual(K.params(full, False)["wheel_pitch"], 2.0)
        self.assertEqual(K.judgement(full)["max_b"], 20.0)                        # 規格の欄は触らない
        self.assertTrue(any(r["測定の種類"] == "" for r in t["rotary"]))           # 種類なしの行も残る
        self.assertEqual(len([r for r in t["rotary"] if r["型式"] == "AA-1"]), 3)

    def test_save_model_without_keep_missing_still_deletes(self):
        """今までの登録画面の動き（空の種類の行は消す）は変えていない。"""
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        p = d / K.FILE_NAME
        K.build_template(p, [{"型式": "AA-1", "測定の種類": "フル・スケール付き", "ホイール刻み": 5}])
        K.save_model(p, "AA-1", {"セミ・モーター": {"ホイール刻み": "1"}}, None, confirm_delete=lambda names: True)
        self.assertEqual(K.kinds_of(K.load(p), "AA-1", False), ["セミ・モーター"])


class _Host(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from nd287_app import settings as S
        cls._tmp = tempfile.mkdtemp()
        cls._orig_path = S.settings_path
        S.settings_path = lambda: Path(cls._tmp) / "settings.json"

    @classmethod
    def tearDownClass(cls):
        from nd287_app import settings as S
        S.settings_path = cls._orig_path
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def setUp(self):
        from PySide6 import QtWidgets
        from nd287_app import gui as G
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        t = Path(tempfile.mkdtemp(dir=self._tmp))
        self.t = t
        K.build_template(t / "k.xlsx", [{"型式": "TK-1", "測定の種類": "フル・スケール付き", "ホイール刻み": 5}])
        st = copy.deepcopy(DEFAULTS)
        st.update(focas_auto_find=False, save_root=str(t / "save"), bs_save_root=str(t / "bs"), webapp_sync_enabled=False,
                  kind_conditions_xlsx=str(t / "k.xlsx"), last_kinds={},
                  user_rotary_csv=str(t / "r.csv"), user_tilt_csv=str(t / "t.csv"),
                  user_rotary_repeat_csv=str(t / "rr.csv"), user_tilt_repeat_csv=str(t / "tr.csv"))
        self.w = G.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        self.w.flow_timer.stop()

    def tearDown(self):
        self.w.flow_timer.stop()
        self.w.close()
        self.w.deleteLater()


class TestMainScreen(_Host):
    def test_three_kinds_shown_and_machine_preselects(self):
        w = self.w
        w.e_model.setText("NEW-1"); w.on_model_entered()
        self.assertEqual([b.text() for b in w._kind_btns.values()], ["今の値のまま", "モーター", "駆動装置", "フルクロ"])
        self.assertEqual(w.chosen_kind(), "")
        w._on_loop_read("フル")                                   # 機械の1815がフル → フルクロ（登録は無い）
        self.assertEqual(w.chosen_kind(), "フル・スケール付き")
        self.assertEqual(w.active_kind(), "")                     # 登録が無いので、測り方は今までの登録から
        self.assertEqual(w.suffix_sel.suffix(), "C")
        self.assertFalse(w.b_kind_register.isHidden())
        w._kind_btns["セミ・駆動装置"].click()                    # 人が選び直す
        self.assertEqual(w.chosen_kind(), "セミ・駆動装置")
        self.assertEqual(w.suffix_sel.suffix(), "K")
        w._kind_btns[""].click()                                  # 決めない → 機械の読みで戻さない
        w.on_model_entered()
        self.assertEqual(w.chosen_kind(), "")

    def test_serial_suffix_picks_kind_when_not_chosen(self):
        w = self.w
        w.e_model.setText("NEW-8"); w.on_model_entered()
        self.assertEqual(w.chosen_kind(), "")
        w.e_machine.setText("50014861C")
        w.e_machine.editingFinished.emit()
        self.assertEqual(w.chosen_kind(), "フル・スケール付き")
        w._kind_btns["セミ・モーター"].click()                    # 人が選んだら、末尾では変えない
        w.e_machine.setText("50014861K")
        w.e_machine.editingFinished.emit()
        self.assertEqual(w.chosen_kind(), "セミ・モーター")

    def test_suffix_table_picks_kind_when_not_chosen(self):
        w = self.w
        w.e_model.setText("NEW-9"); w.on_model_entered()
        w.e_machine.setText("M9")
        w.suffix_sel.__init__(motor="driver", clamp=False, kinds=[], multi_axis=1, ng=0)
        w._suffix_changed()
        self.assertEqual(w.chosen_kind(), "セミ・駆動装置")
        self.assertEqual(w.suffix_sel.suffix(), "K")               # 表の選びは消さない

    def test_semi_machine_picks_motor(self):
        w = self.w
        w._on_loop_read("セミ")
        w.e_model.setText("NEW-2"); w.on_model_entered()
        self.assertEqual(w.chosen_kind(), "セミ・モーター")
        self.assertEqual(w.suffix_sel.suffix(), "")

    def test_register_here_then_pick_fills(self):
        w = self.w
        w.e_model.setText("NEW-3"); w.on_model_entered()
        w._kind_btns["セミ・モーター"].click()
        w.e_wheel.setValue(0.5)
        w.e_worm.setValue(0.05)
        self.assertTrue(w.register_kind_here(ask=False))
        t = K.load(self.t / "k.xlsx")
        self.assertEqual(K.kinds_of(t, "NEW-3", False), ["セミ・モーター"])
        self.assertEqual(K.kinds_of(t, "TK-1", False), ["フル・スケール付き"])          # ほかの型式は触らない
        self.assertEqual(w._kind_btns["セミ・モーター"].text(), "●モーター")
        w.e_model.setText("TK-1"); w.on_model_entered()
        w.e_model.setText("NEW-3"); w.on_model_entered()                               # 登録が1つ → 自動で入る
        w.e_wheel.setValue(10); w.e_worm.setValue(0.5)
        w.on_model_entered()
        self.assertEqual(w.active_kind(), "セミ・モーター")
        self.assertAlmostEqual(w.e_wheel.value(), 0.5)
        self.assertAlmostEqual(w.e_worm.value(), 0.05)

    def test_register_needs_kind(self):
        w = self.w
        w.e_model.setText("NEW-4"); w.on_model_entered()
        self.assertFalse(w.register_kind_here(ask=False))

    def test_kind_saved_in_csv_and_restored_on_load(self):
        from nd287_app.export import SERIES_KEYS
        w = self.w
        w.save_bs_file = lambda *a, **k: None
        w.sync_to_webapp = lambda *a, **k: None
        w.e_model.setText("NEW-5"); w.on_model_entered()
        pts = [i * 10.0 for i in range(37)]
        w.data = {k: (list(pts), list(pts)) for k in SERIES_KEYS}
        w.view_kind = "indexing"
        w.e_machine.setText("M5")
        w._kind_btns["セミ・駆動装置"].click()                    # 登録の無い種類でも CSV に残る
        self.assertEqual(w.suffix_sel.suffix(), "K")
        w.save()
        p = self.t / "save" / "NEW" / "M5K.csv"
        self.assertTrue(p.exists(), list((self.t / "save").rglob("*")))
        self.assertIn("駆動装置", p.read_text(encoding="cp932"))
        w._kind_btns[""].click()
        self.assertEqual(w.chosen_kind(), "")
        w.load_path(str(p))
        self.assertEqual(w.chosen_kind(), "セミ・駆動装置")
        self.assertTrue(w._kind_btns["セミ・駆動装置"].isChecked())


class TestEasyMode(_Host):
    def open_step(self, model):
        sys.path.insert(0, str(Path(__file__).parent))
        import test_easy_mode as TE
        from nd287_app import easy_mode
        self.w.e_model.setText(model)
        self.w.on_model_entered()
        dlg = easy_mode.EasyModeDialog(self.w, TE.FakePoller(TE.S(aut=0, emergency=1)))
        self.app.processEvents()
        dlg._start_flow("measure")
        dlg._enter(easy_mode.INDEX["cond_check"])
        self.addCleanup(dlg.deleteLater)
        self.addCleanup(dlg._timer.stop)
        return dlg

    def test_free_kinds_and_register_button(self):
        from nd287_app.masters import upsert_user_condition, _user_path
        from nd287_app.gui import condition_targets, condition_record
        w = self.w
        w.e_model.setText("NEW-6")
        spec = condition_targets()["回転分割"]                 # 今までの登録はある（測れる）が、種類の登録は無い
        w.e_wheel.setValue(2.0)
        upsert_user_condition(_user_path(w.settings, spec["key"], spec["default"]), spec["fields"], condition_record(w, spec))
        w.reload_masters()
        w._on_loop_read("セミ")
        dlg = self.open_step("NEW-6")
        self.assertEqual(sorted(dlg._kind_btns), sorted(K.KINDS))
        self.assertTrue(dlg._kind_btns["セミ・モーター"].isChecked())          # 機械の読みで先に選んである
        self.assertIn("kind_register", dlg._extra_widgets)
        dlg._choose_kind("セミ・駆動装置", False)
        self.assertEqual(w.chosen_kind(), "セミ・駆動装置")
        dlg._extra_widgets["kind_register"].click()
        self.assertEqual(K.kinds_of(K.load(self.t / "k.xlsx"), "NEW-6", False), ["セミ・駆動装置"])
        self.assertEqual(w.active_kind(), "セミ・駆動装置")                     # 登録した種類がそのまま使われる

    def test_easy_cond_register_also_registers_kind(self):
        w = self.w
        w.e_model.setText("NEW-7"); w.on_model_entered()
        w._kind_btns["フル・スケール付き"].click()
        w.e_wheel.setValue(3.0)
        msgs = w.easy_cond_register("division", False)
        self.assertTrue(any("フルクロの測り方としても登録" in m for m in msgs), msgs)
        t = K.load(self.t / "k.xlsx")
        self.assertEqual(K.params(K.find(t, "NEW-7", False, "フル・スケール付き"), False)["wheel_pitch"], 3.0)


if __name__ == "__main__":
    unittest.main()


class TestFieldsSuffix(TestEasyMode):
    """はじめてモードの機番を入れる所に、末尾の表（通常画面と同じ選び）・日付・コメント（2026-12-12 利用者「末尾ないよ」）。"""

    def test_fields_step_has_suffix_table_date_comment(self):
        from nd287_app import easy_mode
        w = self.w
        w._on_loop_read("セミ")
        dlg = self.open_step("TK-1")
        dlg._enter(easy_mode.INDEX["fields"])
        self.app.processEvents()
        panel = getattr(dlg, "_fields_suffix_panel", None)
        self.assertIsNotNone(panel)
        self.assertFalse(panel.isVisibleTo(dlg))                           # 初めはたたむ（右の札を縦に押し出していた）。自動で選んだ末尾は「保存する名前」に出る
        dlg._extra_widgets["suffix_toggle"].click()
        self.assertTrue(panel.picker.isVisibleTo(dlg))
        self.assertIs(panel.picker.sel, w.suffix_sel)                     # 通常画面と同じ選び
        self.assertFalse(w._suffix_confirmed)
        dlg._extra_widgets["suffix_ok"].click()
        self.assertTrue(w._suffix_confirmed)
        dates = dlg.findChildren(QtWidgets.QDateEdit)
        self.assertTrue(dates)
        w.e_machine.setText("12345")
        w.refresh_save_name()
        texts = [x.text() for x in dlg.findChildren(QtWidgets.QLabel) if x.objectName() == "save_name"]
        self.assertTrue(any("12345" in s for s in texts), texts)


class TestStartRefusedReason(_Host):
    """取込を始めなかったとき、理由を返す（2026-12-12 「取込を始められませんでした: 取込を始められませんでした」）。"""

    def test_reason_is_given(self):
        from unittest import mock
        w = self.w
        w.e_model.setText("TK-1"); w.e_machine.setText("1"); w.e_operator.setText("a"); w.e_temp.setText("20")
        with mock.patch.object(type(w), "_axis_gate_ok", lambda s: False), \
             mock.patch.object(type(w), "_confirm_tilt_range", lambda s: True):
            with self.assertRaises(RuntimeError) as cm:
                w.easy_start_capture()
        self.assertIn("測らない方の軸", str(cm.exception))
        self.assertNotIn("取込を始められませんでした", str(cm.exception))


class TestPlanDiff(TestEasyMode):
    """主画面で手で変えた条件が登録と違うとき、黙って測らない（2026-12-12 利用者）。"""

    def test_diff_blocks_until_chosen(self):
        from nd287_app import easy_mode
        w = self.w
        dlg = self.open_step("TK-1")
        w._choose_kind_for_test = None
        w.kind_by_axis[False] = "フル・スケール付き"
        w.on_model_entered()
        self.assertEqual(w.easy_plan_diff(), [])
        w.e_wheel.setValue(10.0)                                   # 登録は 5
        diff = w.easy_plan_diff()
        self.assertEqual([d[0] for d in diff], ["ホイール刻み"])
        self.assertIn("登録と違う条件の確かめ", dlg._all_ctx()["missing"])
        dlg._enter(easy_mode.INDEX["fields"])
        self.assertIn("plan_diff", dlg._extra_widgets)
        dlg._extra_widgets["plan_reset"].click()
        self.assertEqual(w.e_wheel.value(), 5.0)
        self.assertEqual(w.easy_plan_diff(), [])
        w.e_wheel.setValue(10.0)
        dlg._enter(easy_mode.INDEX["fields"])
        dlg._extra_widgets["plan_keep"].click()
        self.assertNotIn("登録と違う条件の確かめ", dlg._all_ctx().get("missing") or ())


class TestEasyModelChangeClears(_Host):
    """はじめてモードで型式・製品が替わったら、前の種類（両方の軸）と条件を残さない（2026-12-12）。"""

    def test_kinds_and_conditions_cleared(self):
        w = self.w
        env = w.easy_machine_in_env()
        env["set_model"]("TK-1")
        w.easy_set_kind("セミ・駆動装置", False)
        w.easy_set_kind("セミ・駆動装置", True)
        w.e_wheel.setValue(12.0)
        w.e_wstart.setValue(-180.0)
        env["set_model"]("NEW-2")
        self.assertEqual(w.chosen_kind(False), "")
        self.assertEqual(w.chosen_kind(True), "")
        self.assertEqual(w.e_wheel.value(), w._easy_cond_defaults["wheel"])
        self.assertEqual(w.e_wstart.value(), w._easy_cond_defaults["wstart"])
