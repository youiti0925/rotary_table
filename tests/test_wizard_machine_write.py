# -*- coding: utf-8 -*-
"""かんたん作成（受注番号から）の「機械へ直接書く…」。

別の窓として作らず、既存の入口（受注番号 → 号機 → BASIC）に足したもの。
作る中身の決め方は「作成 → 出力先」と同じ（_gather・plan_prepare）で、土台だけを機械の控えに替える。
機械にはつながない（書く窓 FocasWriteDialog は偽物に差し替える）。
"""
import copy
import os
import shutil
import tempfile
import unittest
import unittest.mock as mock
from pathlib import Path
from nd287_app import seiban_flow

HERE = Path(__file__).resolve().parent
REPO = HERE.parent

PRODUCT = (
    ";   System Versio\nSystem Version=Ver.1.10\n;   Model parameters\nModel=RTV-510,WA\n"
    ";   Seiban parameters\nSeiban=50014984\nGear Rate='1/180\n;   Axis parameters\nAxis=R\n"
    "Direction=CCW\nMotor Number=A06B-2215-B000\nMotor Model=αiS8/4000-B\n"
    "Separate Detector=\nServo Amp Model=\n"
    '"番号","軸","和名","英名","値","説明"\n'
    '"2020","A5","","","299",""\n"2022","A5","","","1",""\n')


class WizardBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from nd287_app import settings as S
        cls._tmp = tempfile.mkdtemp()
        cls._orig_path = S.settings_path
        S.settings_path = lambda: Path(cls._tmp) / "settings.json"     # 本番の settings.json を触らせない

    @classmethod
    def tearDownClass(cls):
        from nd287_app import settings as S
        S.settings_path = cls._orig_path
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def setUp(self):
        from PySide6 import QtWidgets
        from nd287_app.settings import DEFAULTS
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.work = Path(tempfile.mkdtemp(dir=self._tmp))
        prod = self.work / "data"
        prod.mkdir()
        (prod / "R50014984.prm").write_text(PRODUCT, encoding="cp932")
        basic = self.work / "BASIC"
        basic.mkdir()
        shutil.copy(HERE / "fixtures" / "focas_param_31i.DAT", basic / "F23BASIC.dat")
        self.settings = copy.deepcopy(DEFAULTS)
        self.settings.update(
            param_product_dir=str(prod), param_basic_dir=str(basic),
            controller_master_csv=str(REPO / "マスタ" / "制御装置マスタ.csv"),
            param_change_csv=str(self.work / "db.csv"),
            param_custom_index_csv=str(self.work / "idx.csv"), model_standard_csv=str(self.work / "型式の標準.csv"),
            motor_capacity_csv=str(HERE / "fixtures" / "モーター容量_試験用.csv"))   # 番手の推定はやめた（2026-12-12）。試験の製品の容量は登録で入れる
        self.opened = []

    def wizard(self):
        import nd287_app.gui as G
        w = G.ParamWizardDialog(None, self.settings)
        w.warnings = []
        return w

    def ready(self, w, unit="23", motor=None):
        """受注番号 → 探す → 作るものにチェック → モーター → 号機を選ぶ（画面と同じ順）。"""
        w.e_seiban.setText("50014984")
        w.search()
        for f in w._files:
            f["chk"].setChecked(True)
        if motor:
            w.cmb_motor.setCurrentIndex(w.cmb_motor.findData(motor))
        w._update_candidates()
        i = next((k for k, (c, _a) in enumerate(w._cand) if str(c.unit) == unit), None)
        self.assertIsNotNone(i, f"号機{unit}が候補にありません: {[str(c.unit) for c, _ in w._cand]}")
        w.cmb_ctrl.setCurrentIndex(w.cmb_ctrl.findData(i))
        return w

    def pick_star(self, w):
        """人が★（つながっている機械）の行を選ぶ。号機はアプリが選ばない（docs/はじめてモード_決めたやり方.md）。"""
        for i in range(w.cmb_ctrl.count()):
            if w.cmb_ctrl.itemText(i).startswith("★"):
                w.cmb_ctrl.setCurrentIndex(i)
                w.cmb_ctrl.activated.emit(i)
                self.app.processEvents()
                return i
        self.fail("★ の行がありません: " + " / ".join(w.cmb_ctrl.itemText(i) for i in range(w.cmb_ctrl.count())))

    def run_machine(self, w):
        import nd287_app.gui as G

        class Fake:
            def __init__(s, *a, **kw):
                self.opened.append((a, kw))

            def exec(s):
                return 0
        with mock.patch.object(G, "FocasWriteDialog", Fake), \
                mock.patch.object(G.QtWidgets.QMessageBox, "question",
                                  lambda *a, **k: G.QtWidgets.QMessageBox.Yes), \
                mock.patch.object(G.QtWidgets.QMessageBox, "warning",
                                  lambda *a, **k: w.warnings.append(a[2] if len(a) > 2 else "")):
            w.write_to_machine()


class TestSimpleSteps(WizardBase):
    """1つずつ進む画面（かんたん表示）。部品は同じで、出し入れだけ。"""

    def test_starts_simple_and_shows_only_step1(self):
        w = self.wizard()
        self.assertEqual(w._mode, "simple")
        self.assertFalse(w.box2.isHidden() is False and w.box2.isVisibleTo(w))
        self.assertTrue(w.box1.isVisibleTo(w))
        self.assertFalse(w.box2.isVisibleTo(w))
        self.assertFalse(w.box3.isVisibleTo(w))
        self.assertFalse(w.b_next.isEnabled())

    def test_step1_needs_motor_then_step2_shows_controllers(self):
        w = self.wizard()
        w.e_seiban.setText("50014984")
        w.search()
        for f in w._files:
            f["chk"].setChecked(True)
        w._update_candidates()
        self.assertTrue(w.box_motor.isVisibleTo(w))
        self.assertFalse(w.b_next.isEnabled())               # モーター未選択
        self.assertIn("モーター", w.lbl_decided.text())
        w.cmb_motor.setCurrentIndex(w.cmb_motor.findData("product"))
        self.assertTrue(w.b_next.isEnabled())
        w.b_next.click()
        self.assertEqual(w._step, 2)
        self.assertTrue(w.box2.isVisibleTo(w))
        self.assertFalse(w.box1.isVisibleTo(w))
        self.assertTrue(w.b_back.isVisibleTo(w))
        w.b_back.click()
        self.assertEqual(w._step, 1)

    def test_step3_embeds_the_writer_and_back_closes_it(self):
        w = self.ready(self.wizard(), motor="product")
        w._step = 2
        w._apply_mode()
        self.assertTrue(w.b_next.isEnabled())
        import nd287_app.gui as G
        with mock.patch.object(G.QtWidgets.QMessageBox, "question",
                               lambda *a, **k: G.QtWidgets.QMessageBox.Yes):
            w.b_next.click()
        self.assertEqual(w._step, 3)
        self.assertIsNotNone(w._writer)
        self.assertTrue(w.panel.isVisibleTo(w))
        self.assertFalse(w._writer.isWindow())                # 別の窓ではなく、この画面の中
        self.assertEqual(w._writer._expect_unit, "23")
        w.b_back.click()
        self.assertEqual(w._step, 2)
        self.assertIsNone(w._writer)

    def test_toggle_to_full_shows_everything(self):
        w = self.wizard()
        w._toggle_mode()
        self.assertEqual(w._mode, "full")
        for b in (w.box1, w.box2, w.box3, w.box_motor):
            self.assertTrue(b.isVisibleTo(w))
        self.assertTrue(w.b_machine.isVisibleTo(w))
        self.assertFalse(w.b_next.isVisibleTo(w))


class TestWizardMachineWrite(WizardBase):
    def test_button_exists_next_to_create(self):
        w = self.wizard()
        self.assertEqual(w.b_machine.text(), "機械へ直接書く…")

    def test_opens_the_write_window_with_the_same_plan_input(self):
        w = self.ready(self.wizard(), motor="product")
        w.e_out.setText("")                       # 出力先は要らない
        self.run_machine(w)
        self.assertEqual(w.warnings, [])
        self.assertEqual(len(self.opened), 1)
        self.assertFalse(self.opened[0][1]["keep_motor"])
        self.assertEqual(self.opened[0][1]["expect_unit"], "23")      # 選んだ号機を窓へ渡す
        self.assertTrue(self.opened[0][1]["auto_backup"])             # つないだら控えを自動で取る
        (args, kw) = self.opened[0]
        self.assertTrue(kw["auto"])                              # 自動接続・台帳を使う
        self.assertEqual(kw["seiban"], "50014984")
        self.assertEqual(len(kw["product_axes"]), 1)           # 割り当てた軸1本（どの軸かは号機の割り当て次第）
        self.assertIn("23", kw["subtitle"])
        # 土台を機械の控えに替えた plan_fn が、同じ prepare を通って作成結果を返す
        plan_fn = args[2]
        machine_raw = (HERE / "fixtures" / "focas_param_31i.DAT").read_text(encoding="cp932")
        plan = plan_fn(machine_raw)
        nums = {str(r[0]) for r in plan["rows"]}
        self.assertTrue({"2020", "2022"} <= nums, nums)

    def test_keep_motor_leaves_2020_out_of_the_plan(self):
        # 仮モーターが付いていて製品の 2020 と違うとき、2020 を書かない選択ができる
        w = self.ready(self.wizard(), motor="temp")
        w.e_out.setText("")
        self.run_machine(w)
        self.assertTrue(self.opened[0][1]["keep_motor"])
        plan_fn = self.opened[0][0][2]
        machine_raw = (HERE / "fixtures" / "focas_param_31i.DAT").read_text(encoding="cp932")
        with_motor = {str(r[0]) for r in plan_fn(machine_raw)["rows"] if r[5]}
        kept = plan_fn(machine_raw, keep_motor=True)
        without = {str(r[0]) for r in kept["rows"] if r[5]}
        self.assertIn("2020", with_motor)
        self.assertNotIn("2020", without)
        self.assertTrue(without)                      # ほかの項目は残る

    def test_drop_param_numbers(self):
        import nd287_app.gui as G
        self.assertEqual(G.drop_param_numbers({3: {2020: "1", 2022: "2"}}, [2020]), {3: {2022: "2"}})
        self.assertEqual(G.drop_param_numbers({2020: 1, (2020, "L1"): 2, 2021: 3}, [2020]), {2021: 3})

    def test_motor_id_field_only_for_temp_motor_and_is_passed_on(self):
        w = self.ready(self.wizard())
        w.e_out.setText("")
        self.assertFalse(w.e_motor_id.isEnabled())
        w = self.ready(w, motor="temp")
        self.assertTrue(w.e_motor_id.isEnabled())
        w.e_motor_id.setText("299")
        self.run_machine(w)
        self.assertEqual(self.opened[0][1]["motor_id"], "299")

    def test_temp_motor_lists_every_unit_and_axis_without_voltage_filter(self):
        w = self.ready(self.wizard())
        n_product = len(w._cand)
        w.cmb_motor.setCurrentIndex(w.cmb_motor.findData("temp"))
        self.assertGreaterEqual(len(w._cand), n_product)
        self.assertIn("23", {str(c.unit) for c, _a in w._cand})     # 200V の23号機も選べる
        b23 = [a for c, a in w._cand if str(c.unit) == "23"]
        self.assertIn(["B"], b23)                                    # 軸（B）は人が選べる
        w.cmb_motor.setCurrentIndex(w.cmb_motor.findData("product"))
        self.assertEqual(len(w._cand), n_product)

    def test_temp_motor_with_number_lists_units_only(self):
        w = self.ready(self.wizard(), motor="temp")
        n_axes = len(w._cand)
        w.e_motor_id.setText("299")
        w._update_candidates()
        units = [str(c.unit) for c, _a in w._cand]
        self.assertEqual(len(units), len(set(units)))               # 号機ごとに1行
        self.assertLess(len(w._cand), n_axes)
        self.assertIn("号機を選んでください", w.lbl_need.text())
        self.assertIn("自動", w.cmb_ctrl.itemText(1))

    def test_motor_number_shows_name_and_filters_by_capacity(self):
        tbl = self.work / "モーター番号表.csv"
        tbl.write_text("モーター番号,モーター型式,容量,別名,出典件数\n"
                       "293,αiS8/4000,20A,,3\n299,αiF22/3000 HV,40A,,12\n", encoding="utf-8-sig")
        self.settings["motor_table_csv"] = str(tbl)
        w = self.ready(self.wizard(), motor="temp")
        w.e_motor_id.setText("9999")
        self.assertIn("番号表にありません", w.lbl_motor_info.text())
        n_all = len(w._cand)
        w.e_motor_id.setText("293")
        self.assertIn("αiS8/4000", w.lbl_motor_info.text())
        self.assertIn("20A", w.lbl_motor_info.text())
        self.assertLess(len(w._cand), n_all)                          # 20A の軸がある号機だけ
        for c, a in w._cand:
            self.assertTrue(any(c.caps[x] == "20A" for x in a))

    def test_suggests_same_capacity_motors_when_no_temp_motor_decided(self):
        tbl = self.work / "モーター番号表.csv"
        tbl.write_text("モーター番号,モーター型式,容量,別名,出典件数\n"
                       "293,αiS8/4000,20A,,3\n299,αiF22/3000 HV,40A,,12\n"
                       "300,αiS12/4000,40A,,5\n", encoding="utf-8-sig")
        self.settings["motor_table_csv"] = str(tbl)
        w = self.ready(self.wizard(), motor="temp")
        w._show_motor_info()
        cap = w._product_capacity()
        self.assertTrue(cap)
        items = [w.cmb_motor_suggest.itemData(i) for i in range(1, w.cmb_motor_suggest.count())]
        items = [x for x in items if x]                   # 見出しの行は除く
        self.assertTrue(items)
        pv = {f["meta"].get("voltage") for f in w._selected_files()}.pop()
        for no in items:                                  # 同じ電圧は同じ容量、別の電圧は読み替えた容量だけ
            i = w._motor_table[no]
            v = seiban_flow.motor_voltage(i["model"])
            self.assertEqual(i["cap"], cap if v == pv else seiban_flow.equivalent_cap(cap, pv, v))
        idx = [k for k in range(w.cmb_motor_suggest.count()) if w.cmb_motor_suggest.itemData(k) == items[0]][0]
        w.cmb_motor_suggest.setCurrentIndex(idx)
        w._pick_suggested_motor(idx)
        self.assertEqual(w.e_motor_id.text(), items[0])
        self.assertTrue(w.cmb_motor_suggest.isHidden())   # 番号が入ったら候補は隠す

    def test_connected_machine_unit_is_chosen_automatically(self):
        w = self.wizard()
        w._connected_unit = lambda: "23"
        w = self.ready(w, unit="23")
        self.assertEqual(str(w._cand[0][0].unit), "23")           # つながっている機械が先頭
        self.assertEqual(w.cmb_ctrl.currentData(), 0)              # 自動で選ばれている
        self.assertIn("つながっています", w.lbl_need.text())

    def test_motor_must_be_chosen_first(self):
        w = self.ready(self.wizard())
        w.e_out.setText("")
        self.run_machine(w)
        self.assertEqual(self.opened, [])
        self.assertTrue(any("モーター" in t for t in w.warnings))

    def test_refuses_when_nothing_is_selected(self):
        w = self.wizard()
        self.run_machine(w)
        self.assertEqual(self.opened, [])
        self.assertTrue(any("作るもの" in t for t in w.warnings))

    def test_refuses_bit_options_for_machine_write(self):
        # DGPR・原点確立は BASIC を基準にビットを組む。機械の今の値の他のビットを壊すので、黙って無視せず断る
        w = self.ready(self.wizard())
        w.chk_zero.setChecked(True)
        self.run_machine(w)
        self.assertEqual(self.opened, [])
        self.assertTrue(any("DGPR" in t for t in w.warnings))
        w.chk_zero.setChecked(False)
        w.cmb_origin.setCurrentIndex(w.cmb_origin.findData("on"))
        w.warnings.clear()
        self.run_machine(w)
        self.assertEqual(self.opened, [])
        self.assertTrue(any("原点確立" in t for t in w.warnings))

    def test_create_to_file_still_needs_the_output_folder(self):
        import nd287_app.gui as G
        w = self.ready(self.wizard())
        w.e_out.setText("")
        with mock.patch.object(G.QtWidgets.QMessageBox, "warning",
                               lambda *a, **k: w.warnings.append(a[2])):
            w.create()
        self.assertTrue(any("出力先" in t for t in w.warnings))

    def test_guide_mentions_both_ways(self):
        w = self.ready(self.wizard())
        w.e_out.setText(str(self.work))
        w._update_guide()
        t = w.lbl_guide.text()
        self.assertIn("作成 → 出力先", t)
        self.assertIn("機械へ直接書く", t)


if __name__ == "__main__":
    unittest.main()


class TestModelPick(WizardBase):
    """かんたん作成の「型式で探す」: 一覧から選ぶと、受注番号で探したときと同じ形で①に入る（2026-12-05）。"""

    def test_pick_fills_like_order_number(self):
        from nd287_app import product_pick_ui as U
        self.settings["product_list_index"] = str(self.work / "一覧索引.json")
        w = self.wizard()
        d = U.ProductPickDialog(None, **w.product_pick_args("RTV-510"), auto=False)
        d.sync = True
        d.start()
        self.assertEqual(len(d.groups), 1)
        self.assertEqual(d.tbl.item(0, 1).text(), "回転だけ")
        self.assertEqual(d.tbl.item(0, 5).text(), "不明（1815 が読めない）")         # 1815 の行が無い製品データ
        self.assertEqual(d.tbl.item(0, 6).text(), "—")
        d.tbl.selectRow(0)
        self.assertTrue(d.b_use.isEnabled())
        d._use()
        w.use_product_group(d.chosen)
        self.assertEqual(w.e_seiban.text(), "50014984")
        sel = w._selected_files()
        self.assertEqual(len(sel), 1)
        self.assertEqual(sel[0]["meta"]["model"], "RTV-510,WA")
        w2 = self.wizard()                                          # 受注番号で探したときと同じ中身
        w2.e_seiban.setText("50014984")
        w2.search()
        self.assertEqual(w2._selected_files()[0]["meta"], sel[0]["meta"])
        self.assertEqual([str(c.unit) for c, _a in w._cand], [str(c.unit) for c, _a in w2._cand])

    def test_model_in_order_field_uses_the_standard(self):
        """在庫品: 1回目に選んで標準にしたら、2回目は伝票番号の欄に型式を入れるだけで同じものが入る（一覧は開かない）。"""
        self.settings["product_list_index"] = str(self.work / "一覧索引.json")
        self.settings["model_standard_csv"] = str(self.work / "型式の標準.csv")
        from nd287_app import product_search as PS
        w = self.wizard()
        res = PS.search(**{k: v for k, v in w.product_pick_args("RTV-510").items() if k not in ("query", "extra_rows")},
                        query="RTV-510")
        w.use_product_group(res["groups"][0], register=True)
        w2 = self.wizard()
        import nd287_app.gui as G
        opened = []
        orig = G.ParamWizardDialog.search_by_model
        G.ParamWizardDialog.search_by_model = lambda self_: opened.append(1)
        try:
            w2.e_seiban.setText("rtv-510")
            w2.search()
        finally:
            G.ParamWizardDialog.search_by_model = orig
        self.assertEqual(opened, [])
        self.assertEqual(w2.e_seiban.text(), "50014984")
        self.assertIn("RTV-510,WA の標準", w2.lbl_found.text())
        self.assertEqual(len(w2._selected_files()), 1)

    def test_model_without_standard_opens_the_list(self):
        self.settings["model_standard_csv"] = str(self.work / "型式の標準.csv")
        import nd287_app.gui as G
        w = self.wizard()
        opened = []
        orig = G.ParamWizardDialog.search_by_model
        G.ParamWizardDialog.search_by_model = lambda self_: opened.append(self_.e_model.text())
        try:
            w.e_seiban.setText("TWA-160")
            w.search()
        finally:
            G.ParamWizardDialog.search_by_model = orig
        self.assertEqual(opened, ["TWA-160"])
