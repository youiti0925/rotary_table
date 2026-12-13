# -*- coding: utf-8 -*-
"""通常の画面（はじめてモード以外）も、はじめてモードと同じ決まりにした（2026-12-12 利用者「元の機能も整備しろ」）。

- かんたん作成: 2軸の製品は「今回使うもの（傾斜だけ／回転だけ／両方）」を初めは選ばない。測定の種類を3つ並べ、
  駆動装置なら号機・つなぐ・書く・送るを飛ばす。
- 測定の画面: 登録が無い→「登録する／今回だけ手で入れる」、登録と違う→知らせる、保存後→「この測定条件で登録」、
  フルクロのあと→セミクロ、セミクロのあと→フルクロへ戻すか、閉じる前の確かめ。
- 測定条件の登録: 同じ型式・同じ種類に「条件の名前」で特殊な条件を足し、選べる。
"""
import copy
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from nd287_app import kind_conditions as K        # noqa: E402
from nd287_app import wizard_steps as W           # noqa: E402


class TestStepState(unittest.TestCase):
    def test_two_axis_asks_which(self):
        st = W.step_state(1, found=True, selected=0, seiban="1", ask_which=True)
        self.assertFalse(st["can_next"])
        self.assertIn("傾斜だけ／回転だけ／両方", st["missing"][0])

    def test_driver_needs_no_motor_and_no_next(self):
        st = W.step_state(1, found=True, selected=1, seiban="1", driver=True)
        self.assertFalse(st["can_next"])
        self.assertTrue(st["driver"])
        self.assertFalse(any("モーター" in m for m in st["missing"]))
        self.assertEqual(st["missing"], [W.DRIVER_NEED_MODEL])          # 型式がまだ分からない
        st = W.step_state(1, seiban="", driver=True, model="TWA-200")
        self.assertEqual(st["missing"], [])                              # 型式が分かれば伝票番号は要らない


class TestVariants(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.x = self.tmp / K.FILE_NAME
        K.build_template(self.x, [
            {"型式": "TWA-160", "測定の種類": "セミ・モーター", "ホイール刻み": 10},
            {"型式": "TWA-160", "測定の種類": "セミ・モーター", "ホイール刻み": 5, K.VARIANT: "客先指定"}])

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_standard_is_default_and_variant_selectable(self):
        t = K.load(self.x)
        self.assertEqual(t["problems"], [])                      # 名前が違えば「重なっています」にしない
        self.assertEqual(K.variants_of(t, "TWA-160", False, "セミ・モーター"), ["", "客先指定"])
        self.assertEqual(K.find(t, "TWA-160", False, "セミ・モーター")["ホイール刻み"], "10")
        self.assertEqual(K.find(t, "TWA-160", False, "セミ・モーター", "客先指定")["ホイール刻み"], "5")

    def test_save_variant_keeps_standard(self):
        K.save_model(self.x, "TWA-160", rotary_by_kind={"セミ・モーター": {"ホイール刻み": "2", K.VARIANT: "ブレーキ付き"}},
                     keep_missing=True)
        t = K.load(self.x)
        self.assertEqual(K.variants_of(t, "TWA-160", False, "セミ・モーター"), ["", "ブレーキ付き", "客先指定"])
        self.assertEqual(K.find(t, "TWA-160", False, "セミ・モーター")["ホイール刻み"], "10")
        K.save_model(self.x, "TWA-160", rotary_by_kind={"セミ・モーター": {"ホイール刻み": "3", K.VARIANT: "客先指定"}},
                     keep_missing=True)                          # 名前の行だけ書き換える
        t = K.load(self.x)
        self.assertEqual(K.find(t, "TWA-160", False, "セミ・モーター", "客先指定")["ホイール刻み"], "3")
        self.assertEqual(K.find(t, "TWA-160", False, "セミ・モーター")["ホイール刻み"], "10")


class MainBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from nd287_app import settings as S
        cls._tmp = tempfile.mkdtemp()
        cls._orig = S.settings_path
        S.settings_path = lambda: Path(cls._tmp) / "settings.json"

    @classmethod
    def tearDownClass(cls):
        from nd287_app import settings as S
        S.settings_path = cls._orig
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def make(self):
        from PySide6 import QtWidgets
        from nd287_app import gui as G
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        t = Path(tempfile.mkdtemp(dir=self._tmp))
        x = t / K.FILE_NAME
        K.build_template(x, [{"型式": "REG-1", "測定の種類": "セミ・モーター", "ホイール刻み": 10},
                             {"型式": "REG-1", "測定の種類": "セミ・モーター", "ホイール刻み": 5, K.VARIANT: "客先指定"}])
        st = copy.deepcopy(DEFAULTS)
        st.update(focas_auto_find=False, save_root=str(t / "save"), bs_save_root="", webapp_sync_enabled=False,
                  kind_conditions_xlsx=str(x), last_kinds={},
                  user_rotary_csv=str(t / "r.csv"), user_tilt_csv=str(t / "t.csv"),
                  user_rotary_repeat_csv=str(t / "rr.csv"), user_tilt_repeat_csv=str(t / "tr.csv"))
        w = G.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        w.flow_timer.stop()
        self.addCleanup(lambda: (setattr(w, "saved", True), w.deleteLater()))
        return w

    def note(self, w):
        return w.lbl_note.text() if not w.band_note.isHidden() else ""


class TestMainNotes(MainBase):
    def test_no_registration_offers_register_or_manual(self):
        w = self.make()
        w.e_model.setText("NOREG-1")
        w.on_model_entered()
        self.assertIn("測り方の登録がありません", self.note(w))
        self.assertEqual([b.text() for b in w._note_btns if not b.isHidden()], ["登録する", "今回だけ手で入れる"])
        w._note_btns[1].click()
        self.assertEqual(self.note(w), "")

    def test_changed_from_registration_is_told_and_revertable(self):
        w = self.make()
        w.e_model.setText("REG-1")
        w.on_model_entered()
        self.assertEqual(w.chosen_kind(), "セミ・モーター")
        self.assertEqual(self.note(w), "")
        w.e_wheel.setValue(2.5)
        self.assertIn("登録と違います", self.note(w))
        self.assertIn("ホイール刻み 10→2.5", self.note(w))
        w._note_btns[0].click()                                     # 登録の値に戻す
        self.assertEqual(w.e_wheel.value(), 10.0)
        self.assertEqual(self.note(w), "")

    def test_variant_choice(self):
        w = self.make()
        w.e_model.setText("REG-1")
        w.on_model_entered()
        self.assertFalse(w.cmb_variant.isHidden())
        self.assertEqual([w.cmb_variant.itemText(i) for i in range(w.cmb_variant.count())], ['条件: 標準', '条件: 客先指定'])
        w._on_variant("客先指定")
        self.assertEqual(w.e_wheel.value(), 5.0)
        self.assertEqual(self.note(w), "")                         # 選んだ条件の値を覚え直す
        w.e_model.setText("NOREG-1")
        w.on_model_entered()
        self.assertEqual(w.measure_scale, "")                      # 型式を替えたら標準に戻る
        self.assertTrue(w.cmb_variant.isHidden())

    def _measure_and_save(self, w):
        from PySide6 import QtWidgets
        w.e_machine.setText("2612345")
        w.e_operator.setText("試験")
        w.e_temp.setText("20")
        w._suffix_confirmed = True
        with mock.patch.object(QtWidgets.QMessageBox, "question", lambda *a, **k: QtWidgets.QMessageBox.Yes), \
                mock.patch.object(QtWidgets.QMessageBox, "information", lambda *a, **k: QtWidgets.QMessageBox.Ok):
            w.start()
            while w.seq is not None and not w.seq.done():
                w.take_manual()
            self.assertIn("保存していません", w.unsaved_reason())
            w.save()
        self.assertEqual(w.unsaved_reason(), "")

    def test_full_then_semi_then_offer_restore(self):
        w = self.make()
        w.e_model.setText("NOREG-2")
        w.on_model_entered()
        w._on_kind_button("フル・スケール付き")
        w.e_wheel.setValue(30)
        self._measure_and_save(w)
        self.assertIn("続けてセミクロも測れます", self.note(w))
        self.assertIn("この測定条件で登録", [b.text() for b in w._note_btns if not b.isHidden()])
        w._note_btns[0].click()                                     # セミクロを測る
        self.assertEqual(w.chosen_kind(), "セミ・モーター")
        self._measure_and_save(w)
        self.assertIn("機械をフルクロに戻しますか", self.note(w))
        self.assertEqual(w._note_btns[0].text(), "機械を元に戻す")


from test_wizard_machine_write import WizardBase   # noqa: E402


class TestWizardUse(WizardBase):
    def test_two_axis_starts_unchosen_and_driver_skips_machine(self):
        import nd287_app.gui as G
        data = Path(self.settings["param_product_dir"])
        (data / "T50014984.prm").write_text((data / "R50014984.prm").read_text(encoding="cp932").replace("Axis=R", "Axis=T"),
                                            encoding="cp932")
        w = G.ParamWizardDialog(None, self.settings, normal=True)
        try:
            w.e_seiban.setText("50014984")
            w.search()
            self.assertEqual(sorted(w._fanuc_kinds()), ["傾斜", "回転"])
            self.assertEqual(w._selected_files(), [])               # 傾斜も回転も初めは選ばない
            self.assertEqual(w._which_now(), "")
            w._on_which("tilt")
            self.assertEqual([f["kind"] for f in w._selected_files()], ["傾斜"])
            w._on_which("both")
            self.assertEqual(sorted(f["kind"] for f in w._selected_files()), ["傾斜", "回転"])
            w._on_wkind("セミ・駆動装置")
            self.assertTrue(w.is_driver())
            self.assertTrue(w.b_next.isHidden())
            self.assertFalse(w.b_go_driver.isHidden())
            self.assertIn("社内の機械にはつなぎません", w.lbl_conn.text())     # 「③でつなぎます」と言わない
            self.assertIn("駆動装置なので使いません", w.lbl_steps.text())
            self.assertNotIn("受注伝票番号を入れて", w.lbl_decided.text())
            w._on_which("rotary")
            w._driver_go()
            self.assertTrue(w.handoff["driver"])
            self.assertEqual([s["mode"] for s in w.handoff["steps"]], ["回転分割"])
        finally:
            w.deleteLater()

    def test_main_screen_mode_is_not_asked_again(self):
        """主画面で型式と「傾斜分割」を決めて開いたら、2軸の製品でも傾斜だけを選んでおく（同じことを2回聞かない）。"""
        import nd287_app.gui as G
        data = Path(self.settings["param_product_dir"])
        (data / "T50014984.prm").write_text((data / "R50014984.prm").read_text(encoding="cp932").replace("Axis=R", "Axis=T"),
                                            encoding="cp932")
        probe = G.ParamWizardDialog(None, self.settings, normal=True)
        probe.e_seiban.setText("50014984")
        probe.search()
        model = next(str(f["meta"].get("model") or "") for f in probe._files if f["meta"].get("model"))
        probe.deleteLater()
        w = G.ParamWizardDialog(None, self.settings, normal=True, model=model, which="tilt")
        try:
            w.e_seiban.setText("50014984")
            w.search()
            self.assertEqual(w._which_now(), "tilt")
            self.assertEqual([f["kind"] for f in w._selected_files()], ["傾斜"])
        finally:
            w.deleteLater()
        w = G.ParamWizardDialog(None, self.settings, normal=True, model="OTHER-1", which="tilt")
        try:
            w.e_seiban.setText("50014984")
            w.search()
            self.assertEqual(w._which_now(), "")                    # 別の型式を入れていたら聞く
        finally:
            w.deleteLater()

    def test_inside_beginner_mode_keeps_old_behaviour(self):
        """はじめてモードの中の部品（normal=False）は、今までどおり両方にチェックが入る（あちらの流れを変えない）。"""
        import nd287_app.gui as G
        data = Path(self.settings["param_product_dir"])
        (data / "T50014984.prm").write_text((data / "R50014984.prm").read_text(encoding="cp932").replace("Axis=R", "Axis=T"),
                                            encoding="cp932")
        w = G.ParamWizardDialog(None, self.settings)
        try:
            w.e_seiban.setText("50014984")
            w.search()
            self.assertEqual(len(w._selected_files()), 2)
            self.assertFalse(w.is_driver())
        finally:
            w.deleteLater()


if __name__ == "__main__":
    unittest.main()


class TestModelChangeResets(MainBase):
    def test_typed_new_model_does_not_keep_previous_conditions(self):
        w = self.make()
        w.e_model.setText("REG-1")
        w._on_model_typed()
        w._on_variant("客先指定")
        self.assertEqual(w.e_wheel.value(), 5.0)
        default = w._easy_cond_defaults["wheel"]
        w.e_model.setText("NOREG-9")
        w._on_model_typed()
        self.assertEqual(w.e_wheel.value(), default)               # 前の型式の 5 が残らない
        w.e_wheel.setValue(7.5)
        w._on_model_typed()                                         # 同じ型式のまま（欄を出ただけ）は消さない
        self.assertEqual(w.e_wheel.value(), 7.5)


class TestKindVsList(MainBase):
    def _twa(self, worm, rng):
        w = self.make()
        if not (w.masters or {}).get("conditions"):
            self.skipTest("会社の一覧（測定条件.csv）が無い")
        x = Path(w.settings["kind_conditions_xlsx"])
        x.unlink()
        K.build_template(x, [{"型式": "TWA-200", "測定の種類": "セミ・モーター", "ホイール刻み": 12,
                              "ウォーム刻み": worm, "ウォーム範囲": rng, "ウォーム開始": 0}])
        w.reload_kind_table()
        w.e_model.setText("TWA-200")
        w._on_model_typed()
        self.assertEqual(w.chosen_kind(), "セミ・モーター")
        return w

    def test_kind_registration_differs_from_company_list(self):
        """種類別の登録が会社の一覧と違うときは、主画面で知らせる（TWA-200 の会社の一覧は 0〜12°を0.6°ごと。度分秒の直し後）。"""
        w = self._twa(0.5, 10)
        n = self.note(w)
        self.assertIn("会社の一覧で測り方が違います", n)
        self.assertIn("0〜10°を0.5°ごと（21点）／0〜12°を0.6°ごと（21点）", n)
        w._note_btns[2].click()                                     # このまま測る
        self.assertEqual(self.note(w), "")
        self.assertEqual(w.e_worm.value(), 0.5)

    def test_twa200_registration_matches_company_list(self):
        """2026-12-12 度分秒の直し: 会社の一覧の TWA-200 は 0〜12°/0.6°（以前は 0〜7.2°/0.36° と読み違えていた）。
        登録（0〜12°/0.6°）と同じなので、違いの知らせは出ない。"""
        w = self._twa(0.6, 12)
        self.assertNotIn("測り方が違います", self.note(w))
        self.assertEqual(w.e_worm.value(), 0.6)

    def test_driver_without_registration_says_company_list(self):
        """2026-12-12 写真 5c: 駆動装置の登録が無いのに、点検が「この型式の登録から入りました」と言っていた。
        駆動装置は社内の号機につながないので、2軸の帯も「機械を読んで確かめます」と言わない・機械を読まない。"""
        w = self.make()
        x = Path(w.settings["kind_conditions_xlsx"])
        x.unlink()
        K.build_template(x, [{"型式": "TWA-200", "測定の種類": "セミ・モーター", "ホイール刻み": 12,
                              "ウォーム刻み": 0.6, "ウォーム範囲": 12, "ウォーム開始": 0}])
        w.reload_kind_table()
        w.e_model.setText("TWA-200")
        w._on_model_typed()
        w.set_measure_kind("セミ・駆動装置")
        self.assertEqual(w.chosen_kind(), "セミ・駆動装置")
        self.assertEqual(w.better.pre._has_conditions("TWA-200"), "list")
        self.assertIsNone(w._axis_read_fn())
        self.assertIn("駆動装置で測るので、機械は読みません", w.lbl_axis_state.text())
        w.set_measure_kind("セミ・モーター")
        self.assertIs(w.better.pre._has_conditions("TWA-200"), True)
        self.assertIn("取込開始のときに機械を読んで", w.lbl_axis_state.text())

    def test_model_change_clears_main_grid(self):
        """2026-12-12 写真 6: TWA-200 の主点評価 30等分が、登録の無い型式に残り「測定12等分と割り切れません」と出た。"""
        w = self.make()
        w.e_model.setText("NOREG-8")
        w.on_model_entered()
        w.e_evald.setValue(30)
        w.e_model.setText("NOREG-9")
        w._on_model_typed()
        self.assertEqual(w.e_evald.value(), 0)

    def test_precheck_ok_only_when_everything_came_from_registration(self):
        """2026-12-12 写真の見直し E9: ✓「登録から入りました」は、全部が登録どおりのときだけ。
        空欄の所は初めの値・手で変えたら✓を出さない。"""
        from nd287_app import precheck
        w = self.make()
        x = Path(w.settings["kind_conditions_xlsx"])
        x.unlink()
        K.build_template(x, [{"型式": "REG-9", "測定の種類": "セミ・モーター", "ホイール刻み": 10},
                             {"型式": "REG-8", "測定の種類": "セミ・モーター", "ホイール刻み": 10,
                              "ウォーム刻み": 0.5, "ウォーム範囲": 5, "ウォーム開始": 0}])
        w.reload_kind_table()
        w.e_model.setText("REG-9")
        w._on_model_typed()
        w.set_measure_kind("セミ・モーター")
        v = w.better.pre._has_conditions("REG-9")
        self.assertTrue(isinstance(v, str) and v.startswith("partial:"), v)        # ウォームは登録が空欄
        self.assertIn("ウォーム刻み", v)
        txt = " ".join(r["text"] for r in precheck.checks(nd_ok=True, nd_dummy=False, missing=[], model="REG-9", has_conditions=v))
        self.assertIn("空欄の項目", txt)
        self.assertNotIn("この型式の登録から入りました", txt)
        w.e_model.setText("REG-8")
        w._on_model_typed()
        w.set_measure_kind("セミ・モーター")
        self.assertIs(w.better.pre._has_conditions("REG-8"), True)                  # 全部登録どおり
        w.e_wheel.setValue(2.5)                                                     # 手で変えた
        self.assertEqual(w.better.pre._has_conditions("REG-8"), "changed")

    def test_kinds_registered_but_none_chosen_asks_even_with_old_row(self):
        """2026-12-12 写真5b: 種類なしの行（今までの登録）が入っていても、種類ごとの登録があるなら、どの種類で測るか聞く。"""
        w = self.make()
        x = Path(w.settings["kind_conditions_xlsx"])
        x.unlink()
        K.build_template(x, [{"型式": "REG-7", "測定の種類": "", "ホイール刻み": 12, "ウォーム刻み": 0.6, "ウォーム範囲": 12, "ウォーム開始": 0},
                             {"型式": "REG-7", "測定の種類": "セミ・モーター", "ホイール刻み": 12, "ウォーム刻み": 0.6,
                              "ウォーム範囲": 12, "ウォーム開始": 0}])
        w.reload_kind_table()
        w.e_model.setText("REG-7")
        w._on_model_typed()
        if w.chosen_kind():
            w.set_measure_kind("")
        self.assertTrue(w._pick_pending())
        self.assertIn("測定の種類ごとに測り方の登録があります", self.note(w))
        self.assertEqual(w.better.pre._has_conditions("REG-7"), "choose")
        w._note_pick_ok()                                          # 「今の値で測る」と言えば、聞き直さない
        self.assertFalse(w._pick_pending())
