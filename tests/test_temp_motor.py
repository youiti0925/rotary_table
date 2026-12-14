# -*- coding: utf-8 -*-
"""仮モーターを先に言って、リストから選ぶ（2026-12-13 利用者「仮モーターってどこで言うの？ リストから選択できるように」）。"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nd287_app import controllers, easy_machine_in as M, temp_motor as TM      # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TABLE = ROOT / "マスタ" / "モーター番号表.csv"


class TestList(unittest.TestCase):
    def setUp(self):
        self.items = TM.load(TABLE)

    def test_house_axes_from_memo(self):
        self.assertEqual(TM.house_axes("社内の機械: 40A:23号機Z/29号機A・20A:85号機X ／ 前の表は20A"), ["23号機Z", "29号機A", "85号機X"])
        self.assertEqual(TM.house_axes("説明書の行"), [])

    def test_capacity_only_from_table(self):
        """容量は表にあるものだけ。無ければ「容量不明」（番手から推定しない）。"""
        e = TM.find(self.items, "273")
        self.assertEqual((e["model"], e["cap"]), ("αiF4/5000", "40A"))
        self.assertIn("23号機Z", e["house"])
        blank = next(x for x in self.items if not x["cap"])
        self.assertIn("容量不明", TM.label(blank))
        self.assertEqual(TM.find(self.items, "99999")["cap"], "")            # 表に無い番号: 番号だけ
        self.assertEqual(TM.find(self.items, TM.UNKNOWN_NO), {})

    def test_sections_order_and_filter(self):
        secs = TM.sections(self.items, recent=["293"])
        self.assertEqual([h for h, _l in secs][:2], ["前に選んだ仮モーター", "社内の号機の軸に入っているモーター"])
        self.assertEqual(secs[0][1][0]["no"], "293")
        self.assertNotIn("293", [e["no"] for e in secs[1][1]])               # 同じものを2回出さない
        hit = [e["no"] for _h, l in TM.sections(self.items, query="12/4000") for e in l]
        self.assertIn("293", hit)
        self.assertNotIn("273", hit)
        self.assertEqual([e["no"] for _h, l in TM.sections(self.items, query="273") for e in l][0], "273")
        first = TM.sections(self.items, prefer_cap="40A", prefer_voltage="200V")[0][1][0]
        self.assertEqual((first["cap"], first["voltage"]), ("40A", "200V"))   # 製品と同じ容量を先に

    def test_remember(self):
        st = {}
        TM.remember(st, "293")
        TM.remember(st, "273")
        TM.remember(st, "293")
        TM.remember(st, TM.UNKNOWN_NO)
        self.assertEqual(st[TM.RECENT_KEY], ["293", "273"])

    def test_units_by_temp_motor_capacity(self):
        """号機は、仮モーターの容量で絞る（製品の容量ではない）。容量不明なら絞らない。"""
        ctls = controllers.load_controllers(str(ROOT / "マスタ" / "制御装置マスタ.csv"))
        prods = [{"kind": "回転", "cap": "40A", "voltage": "200V", "motor": "αiF4/5000"}]
        got = TM.capable_units(ctls, TM.needs(prods, [TM.find(self.items, "293")]), rules=[])["units"]     # 80A
        for u in got:
            c = M.controller_of(ctls, u)
            self.assertTrue("80A" in c.caps.values() or "400" in c.voltage, u)
        self.assertNotIn("29", got)                                          # 29号機は 20A・40A だけ
        prod_only = TM.capable_units(ctls, TM.needs(prods, [None]), rules=[])["units"]
        self.assertIn("29", prod_only)
        allu = TM.capable_units(ctls, TM.needs(prods, [{}]), rules=[])["units"]
        self.assertEqual(len(allu), len([c for c in ctls if c.axes()]))
        self.assertIn("仮モーター 80A", TM.needs_line(TM.needs(prods, [TM.find(self.items, "293")])))


class TestDecide(unittest.TestCase):
    """決まったこと: 人が仮モーターと言った製品は、機械の番号が何でも仮モーター（2020 は書かない）。"""

    def probe(self, motors, caps):
        amr = {"20A": "25", "40A": "45", "80A": "85", "160A": "165"}
        return {"axes": {i + 1: {"motor_id": m, "amr": amr[c]} for i, (m, c) in enumerate(zip(motors, caps))}}

    def test_said_temp_rows(self):
        from nd287_app import machine_decide
        probe = self.probe(["255", "255", "293", "273"], ["20A", "20A", "80A", "40A"])
        self.assertEqual(machine_decide.machine_caps(probe)["Z"], "80A")
        prod = [{"kind": "回転", "cap": "40A", "voltage": "200V", "motor_id": "273", "values": {}}]
        rows = M.decide_rows(prod, probe, None, motors=[{"no": "293", "cap": "80A", "voltage": "200V", "model": "αiF12/4000"}])
        r = rows[0]
        self.assertEqual((r["axis"], r["motor"], r.get("temp_differs")), ("Z", "temp", False))
        self.assertEqual(r["product_pid"], "273")
        rows = M.decide_rows(prod, probe, None, motors=[{"no": "290", "cap": "80A", "voltage": "200V", "model": "x"}])
        self.assertTrue(rows[0]["temp_differs"])                             # 選んだ番号と機械の番号が違う → 画面で知らせる
        rows = M.decide_rows(prod, probe, None)                              # 言っていない: 今までどおり（A軸は製品と同じ番号）
        self.assertEqual((rows[0]["axis"], rows[0]["motor"]), ("A", "product"))
        self.assertFalse(rows[0].get("said_temp"))

    def test_unread_motor_number_is_not_called_temp(self):
        """機械のモーター番号が読めないだけのときは、仮モーターと言わない（機番の末尾 I にしない。2020 は書かないまま）。"""
        probe = {"axes": {1: {"motor_id": "", "amr": "45"}}}
        prod = [{"kind": "回転", "cap": "40A", "voltage": "200V", "motor_id": "273", "values": {}}]
        r = M.decide_rows(prod, probe, None)[0]
        self.assertEqual((r["axis"], r["motor"], r.get("motor_unread")), ("X", "temp", True))
        self.assertIn("番号が読めません", M.card_text({"units": ["23"]}, [r]))
        probe = {"axes": {1: {"motor_id": "255", "amr": "45"}}}             # 読めて番号が違う: 仮モーター
        r = M.decide_rows(prod, probe, None)[0]
        self.assertEqual((r["motor"], bool(r.get("motor_unread"))), ("temp", False))


class TestWords(unittest.TestCase):
    """流れの写真で見つけた言葉の食い違い（2026-12-13）。"""

    def test_tilt_does_not_say_turn(self):
        from nd287_app import live_guide as LG
        t = LG.narration("wheel_cw", 1, 10, tilt=True)
        self.assertNotIn("時計回り", t["name"] + t["note"])
        self.assertIn("傾けて", t["note"])
        self.assertIn("時計回り", LG.narration("wheel_cw", 1, 10)["name"])   # 回転は今までどおり
        self.assertNotIn("1周", LG.tilt_words("ホイール（1周を大きな刻みで）"))


from test_easy_machine_in import PanelBase                          # noqa: E402


class TestPanel(PanelBase):
    def to_how(self, p, seiban="50014984"):
        p.start()
        p.e_seiban.setText(seiban)
        p._search()
        p._main()
        self.assertEqual(p.page, "how")

    def test_say_temp_and_pick_from_list(self):
        p = self.panel()
        self.to_how(p)
        self.assertIn("temp", p._how_btns)
        self.assertIn("仮モーター", p._how_btns["temp"][0].text())          # 値は (ボタン, 見出し)
        p._how_choose("temp")
        self.assertEqual(p.page, "motor")
        self.assertFalse(p.b_main.isEnabled())                               # 選ぶまで進めない
        kind = p.products[0]["kind"]
        lst = p.lst_tm[kind]
        texts = [lst.item(i).text() for i in range(lst.count())]
        self.assertTrue(any("社内の号機の軸に入っているモーター" in t for t in texts))
        self.assertTrue(any("リストに無い・分からない" in t for t in texts))
        row = next(i for i in range(lst.count()) if lst.item(i).data(0x0100) == "293")
        lst.setCurrentRow(row)
        self.assertEqual(p.temp_by_kind[kind]["no"], "293")
        self.assertTrue(p.b_main.isEnabled())
        self.assertIn("αiF12/4000", p.lbl_tm.text())
        p._main()
        self.assertEqual(p.page, "unit")
        self.assertIn("仮モーター", p.lbl_text.text() + p.lbl_title.text())
        self.assertEqual(self.settings.get(TM.RECENT_KEY), ["293"])           # 覚える
        for u in p.cand["units"]:                                            # 仮モーター 80A の軸がある号機だけ
            c = M.controller_of(p.planner.controllers(), u)
            self.assertTrue("80A" in c.caps.values() or "400" in c.voltage, u)
        p._prev()
        self.assertEqual(p.page, "motor")                                    # ひとつ前は、仮モーターを選ぶ頁
        self.assertEqual(p.lst_tm[kind].currentItem().data(0x0100), "293")   # 選んだものが残っている
        self.assertTrue(p.result()["motor_temp"])                            # 機番の末尾 I
        self.assertIn("仮モーター", p.result()["temp_motors"])

    def test_back_to_product_motor_clears_temp(self):
        p = self.panel()
        self.to_how(p)
        p._how_choose("temp")
        kind = p.products[0]["kind"]
        lst = p.lst_tm[kind]
        lst.setCurrentRow(next(i for i in range(lst.count()) if lst.item(i).data(0x0100) == TM.UNKNOWN_NO))
        self.assertEqual(p.temp_by_kind[kind], {})
        self.assertIn("容量で絞りません", p.lbl_tm.text())
        p._prev()
        self.assertEqual(p.page, "how")
        self.assertIn("✓", p._how_btns["temp"][0].text())                 # 選ばれた物には ✓（12-14 作り直し）
        p._how_choose("unit")                                                # 製品のモーターに言い直す
        self.assertFalse(p.temp_on)
        self.assertIsNone(p.motors())
        self.assertFalse(p.result()["motor_temp"])

    def test_filter_keeps_page(self):
        p = self.panel()
        self.to_how(p)
        p._how_choose("temp")
        p._motor_filter("12/4000")
        kind = p.products[0]["kind"]
        lst = p.lst_tm[kind]
        nos = [lst.item(i).data(0x0100) for i in range(lst.count())]
        self.assertIn("293", nos)
        self.assertNotIn("273", nos)
        self.assertEqual(p.page, "motor")


class TestNormalWizard(PanelBase):
    """通常の画面のかんたん作成: 「仮モーターをリストから選ぶ…」→ 番号の欄に入る。"""

    def test_button_and_dialog(self):
        from PySide6 import QtWidgets
        from nd287_app import gui as G
        from nd287_app.temp_motor_ui import TempMotorDialog
        w = G.ParamWizardDialog(None, self.settings)
        self.addCleanup(w.deleteLater)
        w.cmb_motor.setCurrentIndex(w.cmb_motor.findData("temp"))
        self.assertFalse(w.b_motor_list.isHidden())
        w.cmb_motor.setCurrentIndex(w.cmb_motor.findData("product"))
        self.assertTrue(w.b_motor_list.isHidden())
        w.cmb_motor.setCurrentIndex(w.cmb_motor.findData("temp"))
        orig = TempMotorDialog.exec

        def fake_exec(d):
            lst = d.lists[0]
            lst.setCurrentRow(next(i for i in range(lst.count()) if lst.item(i).data(0x0100) == "293"))
            return QtWidgets.QDialog.Accepted
        TempMotorDialog.exec = fake_exec
        try:
            w._pick_motor_from_list()
        finally:
            TempMotorDialog.exec = orig
        self.assertEqual(w.e_motor_id.text(), "293")
        self.assertEqual(w.settings.get(TM.RECENT_KEY), ["293"])

    def test_dialog_filter_keeps_choice(self):
        from nd287_app.temp_motor_ui import TempMotorDialog
        d = TempMotorDialog(None, TM.load(TABLE), [], names=["傾斜", "回転"], current=["273", ""])
        self.addCleanup(d.deleteLater)
        self.assertEqual(d.chosen(), ["273", ""])
        d.e_query.setText("4/5000")
        self.assertEqual(d.chosen()[0], "273")
        d.e_query.setText("12/4000")
        nos = [d.lists[1].item(i).data(0x0100) for i in range(d.lists[1].count())]
        self.assertIn("293", nos)


if __name__ == "__main__":
    unittest.main()


class TestKeepLastAxes(unittest.TestCase):
    """同じ号機で続けて測るとき、前の回に決めた軸を使う（2026-12-13 流れ2: 2回目に傾斜も回転も Z軸を選べた）。"""

    def test_keeps_previous_axes_on_same_unit(self):
        from types import SimpleNamespace
        from nd287_app.easy_machine_in_ui import MachineInPanel
        probe = {"axes": {1: {"motor_id": "", "amr": "25"}, 2: {"motor_id": "", "amr": "25"},
                          3: {"motor_id": "", "amr": "45"}, 4: {"motor_id": "", "amr": "85"}}}
        prods = [{"kind": "傾斜", "cap": "", "voltage": "200V", "motor_id": "", "values": {}},
                 {"kind": "回転", "cap": "", "voltage": "200V", "motor_id": "", "values": {}}]
        rows = M.decide_rows(prods, probe, None)
        self.assertEqual([r["axis"] for r in rows], ["", ""])             # 容量が分からない: 決まらない
        fake = SimpleNamespace(env={"last_axes": {"unit": "31", "axes": [["傾斜", "Z"], ["回転", "A"]]}},
                               unit="31", rows=rows, rd={"probe": probe})
        MachineInPanel._keep_last_axes(fake)
        self.assertEqual([r["axis"] for r in fake.rows], ["Z", "A"])
        fake2 = SimpleNamespace(env={"last_axes": {"unit": "23", "axes": [["傾斜", "Z"]]}},
                                unit="31", rows=M.decide_rows(prods, probe, None), rd={"probe": probe})
        MachineInPanel._keep_last_axes(fake2)                              # 号機が違えば使わない
        self.assertEqual([r["axis"] for r in fake2.rows], ["", ""])
