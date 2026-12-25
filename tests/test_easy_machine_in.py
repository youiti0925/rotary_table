# -*- coding: utf-8 -*-
"""はじめてモード「機械に入れる」専用画面（easy_machine_in / easy_machine_in_ui）と、focas_ops の追加の選択肢。

偽物の機械（fake_fwlib・fake_client）に直接つなぐ。実機にはつながない。
"""
import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nd287_app import controllers, focas_find                       # noqa: E402
from nd287_app import easy_machine_in as M                          # noqa: E402
from nd287_app import focas_ops as O                                # noqa: E402
from nd287_app.settings import DEFAULTS                             # noqa: E402
from fake_client import DirectClient                                # noqa: E402
from fake_fwlib import FakeFwlib                                    # noqa: E402
from test_focas_ops_write import WriteBase, CNC_ID, ALL_KINDS       # noqa: E402

PWE = [100, 0, 0, "ﾊﾟﾗﾒｰﾀ書き込み可能です"]
BATT = [307, 10, 2, "APC ALARM: BATTERY LOW"]          # DS0307（Y 軸）
DS300 = [300, 10, 2, "APC ALARM: NEED REF RETURN"]
PW0 = [0, 1, 0, "POWER MUST BE OFF"]


def setUpModule():
    O.set_estop_mode("released_only")


def tearDownModule():
    O.set_estop_mode("estop_only")
    # 窓を残したまま終わると、会社PCでは終了時に落ちることがある（access violation。2026-12-20 確認）。ここで閉じて消しきる
    from PySide6 import QtCore, QtWidgets
    app = QtWidgets.QApplication.instance()
    if app is not None:
        for w in app.topLevelWidgets():
            w.close()
            w.deleteLater()
        app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)


# ------------------------------------------------------------------ focas_ops の追加の選択肢
class TestOpsOptions(WriteBase):
    scenario = {"alarms": []}                 # SW0100 が出ていない機械（実機21: 書込許可は 1 でも、電源の入れ直しまで出なかった）

    def items(self):
        p, pl = self.plan({"20": "4", "21": "1"}, kinds=ALL_KINDS)
        return p, pl["items"]

    def test_default_still_requires_sw0100(self):
        p, items = self.items()
        with self.assertRaises(O.WriteRefused) as cm:
            self.run_write(items, newtext=p["newtext"])
        self.assertIn("パラメータ書込が許可されていません", " ".join(cm.exception.reasons))
        self.assertEqual(self.wr_calls(), 0)

    def test_pwe_by_alarm_false_writes_without_sw0100(self):
        p, items = self.items()
        res = self.run_write(items, newtext=p["newtext"], pwe_by_alarm=False)
        self.assertEqual(res.state, "done", res.stop_reason)
        self.assertFalse(res.protected)

    def test_other_gates_remain_when_pwe_by_alarm_is_false(self):
        p, items = self.items()
        self.m.status["run"] = 3
        with self.assertRaises(O.WriteRefused):
            self.run_write(items, newtext=p["newtext"], pwe_by_alarm=False)

    def test_machine_refusal_rc7_stops_and_is_reported(self):
        self.client.lib.sc["pwe_required"] = True          # 実機は書込許可 0 のとき戻り値 7（SW0100 が出ていないとき）
        p, items = self.items()
        res = self.run_write(items, newtext=p["newtext"], pwe_by_alarm=False)
        self.assertEqual(res.state, "stopped")
        self.assertTrue(res.protected)
        self.assertEqual(res.items[0]["rc"], 7)
        self.assertEqual(self.machine_value(20), self.plan({"20": "4"}, kinds=ALL_KINDS)[1]["items"][0]["old"])

    def test_write_trial_writes_same_value_and_reports_protect(self):
        _p, items = self.items()
        kw = dict(cnc_id=CNC_ID, backup_info=self.info, settings=self.settings, family="31i", log_path=self.log)
        out = O.write_trial(self.client, items[0], **kw)
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.machine_value(items[0]["no"], items[0]["label"]), items[0]["old"])      # 値は変わらない
        self.client.lib.sc["pwe_required"] = True
        out = O.write_trial(self.client, items[0], **kw)
        self.assertFalse(out["ok"])
        self.assertTrue(out["protected"])

    def test_own_power_alarms_continue_but_other_new_alarms_stop(self):
        p, items = self.items()
        first = items[0]["no"]
        self.client.lib.sc["write_alarms"] = {first: [PW0, DS300]}
        res = self.run_write(items, newtext=p["newtext"], pwe_by_alarm=False)
        self.assertEqual(res.state, "stopped")                        # 既定: DS0300 で止まる（PW0000 だけなら今までも続く）
        self.setUp()
        p, items = self.items()
        self.client.lib.sc["write_alarms"] = {items[0]["no"]: [PW0, DS300]}
        res = self.run_write(items, newtext=p["newtext"], pwe_by_alarm=False, allow_own_power_alarms=True)
        self.assertEqual(res.state, "done", res.stop_reason)
        self.assertTrue(res.power_cycle)
        self.assertTrue(res.ref_return)

    def test_other_new_alarm_stops_even_with_own_alarms_allowed(self):
        p, items = self.items()
        self.client.lib.sc["write_alarms"] = {items[0]["no"]: [BATT]}
        res = self.run_write(items, newtext=p["newtext"], pwe_by_alarm=False, allow_own_power_alarms=True)
        self.assertEqual(res.state, "stopped")

    def test_alarm_present_before_the_job_stops_it(self):
        p, items = self.items()
        self.m.alarms = [tuple(DS300)]
        with self.assertRaises(O.WriteRefused):
            self.run_write(items, newtext=p["newtext"], pwe_by_alarm=False, allow_own_power_alarms=True)

    def test_ignore_list_is_explicit_and_per_unit(self):
        p, items = self.items()
        self.m.alarms = [tuple(BATT)]
        self.settings["alarm_ignore"] = {"21": ["DS0307"], "*": []}
        with self.assertRaises(O.WriteRefused):                       # 既定は無視しない
            self.run_write(items, newtext=p["newtext"], pwe_by_alarm=False)
        with self.assertRaises(O.WriteRefused):
            self.run_write(items, newtext=p["newtext"], pwe_by_alarm=False, ignore_unit="22")
        res = self.run_write(items, newtext=p["newtext"], pwe_by_alarm=False, ignore_unit="21")
        self.assertEqual(res.state, "done", res.stop_reason)

    def test_ignore_star_applies_to_every_unit(self):
        self.settings["alarm_ignore"] = {"*": ["ds0307"]}
        self.assertEqual(O.ignored_codes(self.settings, "5"), ("DS0307",))
        self.assertEqual(O.allowed_codes(self.settings), ("SW0100",))              # 既定の呼び方は変わらない
        self.assertIn("DS0307", O.allowed_codes(self.settings, "5"))


# ------------------------------------------------------------------ Qt なしの決め方
CTL = controllers.load_controllers(str(Path(__file__).resolve().parent.parent / "マスタ" / "制御装置マスタ.csv"))
PROBE21 = {"axes": {1: {"amr": "85", "motor_id": "297"}, 2: {"amr": "165", "motor_id": "315"},
                    3: {"amr": "85", "motor_id": "297"}, 4: {"amr": "165", "motor_id": "303"}}, "cnc_type": "31"}


class TestLogic(unittest.TestCase):
    def test_write_needs_power_cycle_and_reference_return(self):
        it = {"no": 1815, "label": "A2", "old": "00110000", "new": "00100000", "type_code": 0}
        n = M.write_needs([it])
        self.assertTrue(n["power_cycle"])
        self.assertEqual(n["ref_axes"], ["Y"])
        self.assertEqual(n["lines"], ["書いたあと、電源の入れ直しが要ります"])        # 原点の決め直しは「要ります」と言わない（任意。2026-12-25）

    def test_own_apc_alarm_is_allowed_only_on_the_written_axis(self):
        from nd287_app import focas_ops
        job = {"items": [{"no": 1815, "label": "A1", "old": "00110000", "new": "00100000"}, {"no": 1821, "label": "A1"}]}
        allowed = tuple(focas_ops.DEFAULT_ALLOWED_ALARMS) + M.own_apc_allowed(job)
        self.assertEqual(M.own_apc_allowed(job), ("DS0300@1",))
        st = {"values": {"run": 0, "motion": 0, "emergency": 1, "alarm": 1}, "text": {}}
        x = [{"code": "SW0100", "axis": 0}, {"code": "DS0300", "axis": 1}]
        y = [{"code": "SW0100", "axis": 0}, {"code": "DS0300", "axis": 2}]
        bk = {"complete": True, "cnc_id": "a"}
        ok = lambda al: focas_ops.writable_state(st, al, allowed_alarms=allowed, backup_info=bk, cnc_id="a", for_params=False)["reasons"]
        self.assertFalse([r for r in ok(x) if "アラーム" in r])
        self.assertTrue([r for r in ok(y) if "DS0300" in r])
        self.assertTrue([r for r in focas_ops.writable_state(st, x, allowed_alarms=focas_ops.DEFAULT_ALLOWED_ALARMS, backup_info=bk, cnc_id="a",
                                                             for_params=False)["reasons"] if "DS0300" in r])

    def test_write_needs_by_type_bit_only(self):
        n = M.write_needs([{"no": 1020, "label": "A1", "old": "1", "new": "2", "type_code": 0x41}])
        self.assertTrue(n["power_cycle"])
        self.assertEqual(n["ref_axes"], [])
        n = M.write_needs([{"no": 1020, "label": "A1", "old": "1", "new": "2", "type_code": 0x01}])
        self.assertFalse(n["power_cycle"])
        self.assertEqual(n["lines"], [])

    def test_n1815_without_apz_change_needs_power_but_no_reference_return(self):
        n = M.write_needs([{"no": 1815, "label": "A2", "old": "00110000", "new": "00110010", "type_code": 0}])
        self.assertTrue(n["power_cycle"])
        self.assertEqual(n["ref_axes"], [])

    def test_apz_set_back_by_the_machine_is_accepted(self):
        it = {"no": 1815, "new": "00100000"}
        self.assertTrue(M.apz_tolerant_same(it, "00110000"))
        self.assertFalse(M.apz_tolerant_same(it, "00100000"))                # 同じなら、これは使わない
        self.assertFalse(M.apz_tolerant_same(it, "01110000"))                # 別のビットが違えば合っていない
        self.assertFalse(M.apz_tolerant_same({"no": 1020, "new": "1"}, "2"))

    def test_battery_text(self):
        al = [{"code": "DS0307", "type": 10, "no": 307, "axis": 2, "text": "x"}]
        self.assertEqual(M.battery_lines(al), ["Y軸の位置を覚える電池が弱っています。早めに交換してください"])
        self.assertEqual(M.battery_lines([{"code": "PS0010", "axis": 0}]), [])

    def test_ignore_add_remove_and_split(self):
        st = {}
        al = [{"code": "DS0307"}, {"code": "PS0010"}]
        self.assertEqual(M.split_alarms(al, st, "21"), (al, []))             # 既定は空
        self.assertEqual(M.add_ignore(st, "21", "ds0307"), "21")
        shown, hidden = M.split_alarms(al, st, "21")
        self.assertEqual([a["code"] for a in shown], ["PS0010"])
        self.assertEqual([a["code"] for a in hidden], ["DS0307"])
        self.assertEqual(M.split_alarms(al, st, "22")[1], [])                # 別の号機では無視しない
        M.add_ignore(st, "", "DS0308")                                       # 号機が分からなければ全部の機械
        self.assertEqual(st["alarm_ignore"]["*"], ["DS0308"])
        M.remove_ignore(st, "21", "DS0307")
        self.assertEqual(M.split_alarms(al, st, "21")[1], [])

    def test_unit_phrase_same_spec_continues(self):
        idn = M.identify(PROBE21, CTL)
        self.assertIn("21", idn["units"])
        self.assertIn("20", idn["units"])
        self.assertRegex(M.unit_phrase(idn), r"20号機か21号機（同じ仕様）")

    def test_card_axes_motor_and_change(self):
        ctl21 = next(c for c in CTL if c.unit == "21")
        prods = [{"kind": "回転", "cap": "160A", "voltage": "200V", "motor_id": "315"},
                 {"kind": "傾斜", "cap": "80A", "voltage": "200V", "motor_id": "999"}]
        rows = M.decide_rows(prods, PROBE21, ctl21)
        self.assertEqual([r["axis"] for r in rows], ["Y", "A" if False else rows[1]["axis"]])
        self.assertEqual(rows[0]["axis"], "Y")                                # 160A は Y か A。モーター番号が同じ Y
        self.assertEqual(rows[0]["motor"], "product")
        self.assertEqual(rows[1]["motor"], "temp")                           # 製品の 2020 が機械と違う → 仮（機械のいまの番号）
        self.assertEqual(rows[1]["motor_id"], PROBE21["axes"][1 if rows[1]["axis"] == "X" else 3]["motor_id"])
        self.assertIn("回転→Y軸", M.card_text({"units": ["21"]}, rows))
        self.assertIn("モーター：製品／仮（297）", M.card_text({"units": ["21"]}, rows))
        self.assertTrue(M.changeable(rows))
        other = [a for a in rows[1]["alternatives"] if a != rows[1]["axis"]][0]
        out = M.change_axis(rows, 1, other, PROBE21)
        self.assertEqual(out[1]["axis"], other)
        out2 = M.change_axis(rows, 1, "Y", PROBE21)                          # 容量が違う軸にも替えられる（人が選べる 2026-12-12）。一言出す
        self.assertEqual(out2[1]["axis"], "Y")
        self.assertIn("製品は 80A", out2[1]["why"])
        with self.assertRaises(M.EasyError):
            M.change_axis(rows, 1, "Q", PROBE21)                             # 機械に無い軸は選べない

    def test_no_capacity_match_leaves_a_choice_of_the_free_axes(self):
        ctl21 = next(c for c in CTL if c.unit == "21")
        prods = [{"kind": "傾斜", "cap": "80A", "voltage": "200V", "motor_id": "297"},
                 {"kind": "回転", "cap": "40A", "voltage": "200V", "motor_id": "293"}]
        rows = M.decide_rows(prods, PROBE21, ctl21)
        self.assertEqual(rows[0]["axis"], "X")
        self.assertEqual(rows[1]["axis"], "")                                 # 40A の軸は無い → 決めない
        self.assertEqual(rows[1]["alternatives"], ["Y", "Z", "A", "X"])       # 使われていない軸を先に（どの軸にも選び直せる）
        out = M.change_axis(rows, 1, "Y", PROBE21)
        self.assertEqual(out[1]["axis"], "Y")
        self.assertEqual(out[1]["motor"], "temp")                             # 製品の 2020 と機械の 315 が違う → 仮（315）
        self.assertEqual(out[1]["motor_id"], "315")
        self.assertIn("回転→Y軸", M.card_text({"units": ["21"]}, out))

    def test_400v_product_uses_double_capacity_axis(self):
        ctl21 = next(c for c in CTL if c.unit == "21")
        rows = M.decide_rows([{"kind": "回転", "cap": "40A", "voltage": "400V", "motor_id": ""}], PROBE21, ctl21)
        self.assertIn(rows[0]["axis"], ("X", "Z"))

    def test_needs_line_and_fit_and_lan_guide(self):
        prods = [{"kind": "傾斜", "cap": "80A", "voltage": "200V"}, {"kind": "回転", "cap": "40A", "voltage": "200V"}]
        self.assertEqual(M.needs_line(prods), "傾斜 80A・回転 40A（200V）")
        self.assertIn("200V の号機では 80A の軸", M.needs_line([{"kind": "回転", "cap": "40A", "voltage": "400V"}]))
        self.assertEqual(M.fits_unit({"units": ["20", "21"], "unknown": False}, "21"), "ok")
        self.assertEqual(M.fits_unit({"units": ["23"], "unknown": False}, "21"), "other")
        self.assertEqual(M.fits_unit({"units": [], "unknown": True}, "21"), "unknown")
        guide = M.lan_guide({}, "21")
        self.assertIn("21号機", guide[0])
        self.assertTrue(any("LAN" in x for x in guide))


# ------------------------------------------------------------------ 画面（本物の部品。偽物は機械だけ）
from test_wizard_machine_write import WizardBase                    # noqa: E402


class PanelBase(WizardBase):
    scenario = {"status": {"emergency": 1}}
    # 試験の機械の Z 軸は仮のモーター（290。製品は 299）。今までの試験は「製品のモーターとは言っていない」道を見ているので、
    # 「製品のモーター」と言った道（2回に分けて書く）を見る試験だけ True にする（2026-12-24）
    said_product = False

    def setUp(self):
        super().setUp()
        from PySide6 import QtWidgets
        self.settings.update(focas_backup_dir=str(self.work / "控え"), focas_write_log_csv=str(self.work / "log.csv"),
                             focas_families={"31": "31i"}, basic_from_machine_dir=str(self.work / "取ったBASIC"),
                             focas_registry_csv=str(self.work / "ledger.csv"),
                             model_standard_csv=str(self.work / "型式の標準.csv"))   # リポジトリのマスタに書かない
        self.lib = FakeFwlib(scenario=copy.deepcopy(self.scenario))
        self.saved = []
        m = self.lib.m                                   # この機械の Z 軸(A3)に、仮のモーター 290 が付いていて、2022 は 0
        lines = m.param_dat.decode("latin-1").split("\n")
        end = max(i for i, x in enumerate(lines) if x.strip() == "%")
        for no, z in ((2020, "290"), (2022, "0")):
            m.types[no] = 6
            vals = {k: (z if k == 3 else "0") for k in range(1, 13)}
            for k, v in vals.items():
                m.params[(no, f"A{k}")] = v
            lines.insert(end, f"N{no:05d}Q1" + "".join(f"A{k}P{v}" for k, v in vals.items()) + " ")
            end += 1
        m.param_dat = "\n".join(lines).encode("latin-1")
        reg = focas_find.registry_path(self.settings)
        focas_find.remember(reg, "3C7B5D01-49C1F435-5E28C389-6592C486", ip="127.0.0.1", unit="23")
        self.models = []
        O.set_estop_mode("estop_only")

    def tearDown(self):
        O.set_estop_mode("released_only")

    def choose_undecided(self, p, axis="Z"):
        """軸が決まらなかった製品（容量が分からず、モーター番号も機械と違う）に、人が軸を選ぶ（試験の機械の仮モーターの軸 Z）。"""
        for k, r in enumerate(list(p.rows)):
            if not r["axis"]:
                p._apply_axis(k, axis)
        p._render()

    def panel(self, **extra):
        from nd287_app.easy_machine_in_ui import MachineInPanel
        env = {"settings": self.settings, "sync": True, "client_factory": lambda st: DirectClient(lib=self.lib),
               "port_open": lambda ip, port, timeout=0.3: True, "set_model": self.models.append,
               "save_settings": lambda: self.saved.append(1), "backup_root": self.work / "控え",
               "axis_gate_ask": lambda g: (self.gate_asked.append(g), True)[1],
               "lan_run": lambda script, timeout=20: "[]"}          # 本物の PC の LAN の口は読まない・変えない
        self.gate_asked = getattr(self, "gate_asked", [])
        env.update(extra)
        p = MachineInPanel(env)
        if not self.said_product:
            p.product_said_list = lambda: [False] * len(p.products)
        self.addCleanup(p.reject)
        return p

    # 正しい順で、つないで読んだ画面まで進める（伝票番号 → 合う号機の一覧から選ぶ → つなぐ → 読む）
    def to_unit(self, p, seiban="50014984"):
        p.start()
        self.assertEqual(p.page, "order")
        p.e_seiban.setText(seiban)
        p._search()
        self.assertTrue(p.products)
        p._main()
        self.assertEqual(p.page, "how")            # 案5: 何で回しますか（1回だけ聞く）
        p._how_choose("unit")
        self.assertEqual(p.page, "unit")

    def pick(self, p, unit):
        for r in range(p.lst_unit.count()):
            if p.lst_unit.item(r).data(0x0100) == unit:        # Qt.UserRole
                p.lst_unit.setCurrentRow(r)
                return
        self.fail(f"{unit}号機は一覧にありません")

    def to_connect(self, p, unit="23", seiban="50014984"):
        self.to_unit(p, seiban)
        self.pick(p, unit)
        self.assertEqual(p.unit, unit)
        p._main()
        self.assertEqual(p.page, "connect")

    def connected(self, p, unit="23", seiban="50014984"):
        self.to_connect(p, unit, seiban)
        p._read()
        self.assertTrue(p.rd["ok"], p.rd)


class TestKataSearch(PanelBase):
    """伝票番号が無いとき（修理品など）: 型式で製品データを探して札から選ぶ → その先は伝票番号のときと同じ（2026-12-05 利用者）。"""

    def test_model_search_then_same_flow_as_order_number(self):
        self.settings["product_list_index"] = str(self.work / "一覧索引.json")
        p = self.panel()
        p.start()
        self.assertEqual(p.page, "order")
        p.e_kata.setText("rtv510")                                 # 小文字・ハイフン無しでも
        p._kata_search()
        groups = p.kata_res["groups"]
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["seiban"], "50014984")
        cards = [w for w in p.findChildren(type(p.b_main)) if w.objectName().startswith("kata")]
        self.assertEqual(len(cards), 1)
        self.assertIn("RTV-510,WA", cards[0].text())
        self.assertIn("αiS8/4000-B", cards[0].text())
        self.assertIn("不明", cards[0].text())                     # この製品データには 1815 の行が無い（フル/セミを決めない）
        self.assertIn("ファナック", cards[0].text())
        cards[0].click()
        self.assertTrue(p.products)
        self.assertEqual(p.seiban, "50014984")
        if p._kind_missing():                                       # 種類を選ぶまで進めない（洗い出し B12）
            self.assertFalse(p.b_main.isEnabled())
            p._cond_pick_kind("セミ・モーター")
        self.assertTrue(p.b_main.isEnabled())
        p._main()
        self.assertEqual(p.page, "how")            # 案5: 何で回しますか（1回だけ聞く）
        p._how_choose("unit")
        self.assertEqual(p.page, "unit")                            # 合う号機の一覧（選ぶのは人）
        self.pick(p, "23")
        p._main()
        self.assertEqual(p.page, "connect")
        p._read()
        self.assertTrue(p.rd["ok"], p.rd)
        self.assertEqual(self.lib.called("cnc_wrparam"), 0)       # 読むだけ

    def test_not_found(self):
        self.settings["product_list_index"] = str(self.work / "一覧索引.json")
        p = self.panel()
        p.start()
        p.e_kata.setText("ZZZ-999")
        p._kata_search()
        self.assertEqual(p.kata_res["groups"], [])
        self.assertFalse(p.products)
        self.assertFalse(p.b_main.isEnabled())


class TestModelStandard(PanelBase):
    """在庫品: 札を選ぶと型式の標準になり、次は伝票番号の欄に型式を入れるだけで入る（2026-12-05 利用者が決定）。"""

    def test_pick_registers_and_next_time_is_automatic(self):
        self.settings["product_list_index"] = str(self.work / "一覧索引.json")
        self.settings["model_standard_csv"] = str(self.work / "型式の標準.csv")
        p = self.panel()
        p.start()
        p.e_seiban.setText("RTV-510")                    # 伝票番号の欄に型式 → 標準が無いので一覧
        p._search()
        self.assertEqual(len(p.kata_res["groups"]), 1)
        self.assertFalse(getattr(p, "kata_make_std", False))   # 「この型式の標準にする」は初めは外れている（2026-12-12）
        p.kata_make_std = True                            # 人が入れたときだけ標準にする
        p._kata_use(p.kata_res["groups"][0])
        self.assertTrue(p.products)
        p2 = self.panel()
        p2.start()
        p2.e_seiban.setText("rtv510")
        p2._search()
        self.assertIsNone(p2.kata_res)                    # 一覧は出さずに標準が入る
        self.assertTrue(p2.products)
        self.assertEqual(p2.seiban, "50014984")
        btns = [b.objectName() for b in p2.findChildren(type(p2.b_main))]
        self.assertIn("kata_std", btns)
        p2._main()
        self.assertEqual(p2.page, "how")            # 案5: 何で回しますか（1回だけ聞く）
        p2._how_choose("unit")
        self.assertEqual(p2.page, "unit")

    def test_unchecked_does_not_register(self):
        self.settings["product_list_index"] = str(self.work / "一覧索引.json")
        self.settings["model_standard_csv"] = str(self.work / "型式の標準.csv")
        p = self.panel()
        p.start()
        p.kata_make_std = False
        p.e_seiban.setText("RTV-510")
        p._search()
        p._kata_use(p.kata_res["groups"][0])
        from nd287_app import model_standard
        self.assertIsNone(model_standard.lookup("RTV-510", self.settings["model_standard_csv"]))


class TestPanel(PanelBase):
    def test_first_screen_reads_only_and_shows_the_unit(self):
        p = self.panel()
        self.connected(p)
        self.assertEqual(p.page, "connect")
        self.assertEqual(p.idn["unit"], "23")
        self.assertTrue(p.b_main.isEnabled())
        self.assertEqual(self.lib.called("cnc_wrparam"), 0)                 # 読むだけ
        self.assertIn("23号機", p.lbl_title.text())

    def test_battery_alarm_makes_a_red_band_and_ignore_hides_it(self):
        self.lib.m.alarms = [tuple(BATT)]
        p = self.panel()
        self.connected(p)
        bands = [p.bands.itemAt(i).layout().itemAt(0).widget().text() for i in range(p.bands.count())]
        self.assertTrue(any("Y軸の位置を覚える電池が弱っています。早めに交換してください" in b for b in bands), bands)
        M.add_ignore(self.settings, "23", "DS0307")
        p._render()
        bands = [p.bands.itemAt(i).layout().itemAt(0).widget().text() for i in range(p.bands.count())]
        self.assertFalse(any("電池" in b for b in bands))
        self.assertTrue(any(b == "無視中: DS0307" for b in bands), bands)

    def band_buttons(self, p):
        out = []
        for i in range(p.bands.count()):
            lay = p.bands.itemAt(i).layout()
            out.append((lay.itemAt(0).widget().text(), [lay.itemAt(k).widget() for k in range(1, lay.count())]))
        return out

    def test_battery_band_has_an_ignore_button_that_unblocks_writing(self):
        self.lib.m.alarms = [tuple(BATT)]
        p = self.panel()
        self.connected(p)
        bands = self.band_buttons(p)
        batt = [b for b in bands if "電池" in b[0]]
        self.assertTrue(batt, bands)
        btn = batt[0][1][0]
        self.assertEqual(btn.text(), "この機械では無視する")
        self.assertEqual(self.settings.get("alarm_ignore") or {}, {})          # 押すまでは、何も変えない
        before = len(self.saved)                                               # 号機を選んだことは覚えて保存する（11/26）。無視はまだ
        btn.click()
        self.assertEqual(self.settings["alarm_ignore"], {"23": ["DS0307"]})   # 既存の設定（号機ごと）に残す
        self.assertEqual(len(self.saved), before + 1)                          # 既存の保存の道
        bands = self.band_buttons(p)
        self.assertFalse(any("電池" in b[0] for b in bands))
        self.assertTrue(any(b[0] == "無視中: DS0307" for b in bands), bands)
        self.walk_to_write(p)                                                  # 無視したので、書き試しが止まらない
        p._do_trial()
        self.assertTrue(p.trial_ok, p._outcome)

    def test_battery_alarm_not_ignored_still_blocks_writing(self):
        self.lib.m.alarms = [tuple(BATT)]
        p = self.panel()
        self.walk_to_write(p)
        p._do_trial()
        self.assertFalse(p.trial_ok)
        self.assertEqual(p._outcome["state"], "not_ready")

    def test_unknown_machine_offers_registration_with_candidates(self):
        self.lib.m.cnc_id = [1, 2, 3, 4]                                      # 台帳に無い機械
        p = self.panel()
        self.connected(p)
        if p.idn["unknown"]:
            self.assertFalse(p.b_main.isEnabled())
            self.assertTrue(hasattr(p, "e_unit"))
        else:                                                                 # 容量の並びが合う号機がある（20・21 など）
            self.assertTrue(p.idn["units"])

    def test_master_mismatch_red_band_and_fix_on_press(self):
        import shutil
        mp = self.work / "master.csv"
        raw = (Path(__file__).resolve().parent.parent / "マスタ" / "制御装置マスタ.csv").read_bytes()
        mp.write_bytes(raw.replace(b"\r\n23,", b"\r\n23,", 1))
        self.settings["controller_master_csv"] = str(mp)
        from nd287_app import controllers as C
        ctl = next(c for c in C.load_controllers(str(mp)) if c.unit == "23")
        # マスタの23号機の X 軸の容量を、機械と違う値にする
        from nd287_app import first_unit
        first_unit.apply_master_fix(str(mp), "23", {"X": "160A"}, "", order=["X", "Y", "Z", "A", "B", "C"])
        p = self.panel()
        self.connected(p)
        self.assertEqual(p.idn["how"], "台帳")
        texts = [p.bands.itemAt(i).layout().itemAt(0).widget().text() for i in range(p.bands.count())]
        self.assertTrue(any("マスタの23号機" in t for t in texts), texts)
        p._fix_master(M.mismatch_lines(p.rd["probe"], M.controller_of(p.planner.controllers(), "23")))
        p._render()
        texts = [p.bands.itemAt(i).layout().itemAt(0).widget().text() for i in range(p.bands.count())]
        self.assertFalse(any("マスタの23号機" in t for t in texts), texts)
        self.assertTrue(list(self.work.glob("master.csv.bak_*")))             # 直す前の控えが残る

    def walk_to_write(self, p):
        """正しい順: 伝票番号 → 合う号機の一覧から選ぶ → つなぐ → 決まったこと → 書く。"""
        self.connected(p)
        p._main()
        self.assertEqual(p.page, "decide")
        self.choose_undecided(p)                                       # 製品の容量が分からない（推定しない）: 人が軸を選ぶ
        self.assertIsNotNone(p.job, p.lbl_text.text())
        self.assertEqual(self.models[-1:], [p.products[0]["model"]])               # 型式は製品のデータから自動で入る
        p._main()
        self.assertEqual(p.page, "write")

    def test_full_flow_trial_then_write_then_power_cycle_check(self):
        p = self.panel()
        done = []
        p.finished.connect(done.append)
        self.walk_to_write(p)
        self.assertTrue(p.b_main.isEnabled())                                 # 「書けるか確かめる」のボタンは無い。書くを押すと、確かめてから続けて書く
        self.assertFalse(any(b.text().startswith("書けるか確かめる") for b in p.findChildren(__import__("PySide6.QtWidgets", fromlist=["x"]).QPushButton)))
        self.assertEqual(self.lib.called("cnc_wrparam"), 0)
        p._main()                                                             # 書く（1回: 同じ値を1件書いて確かめる → 本番）
        self.assertTrue(p.trial_ok, p._outcome)
        self.assertEqual(p.page, "power", p._outcome)
        self.assertEqual(p._outcome["state"], "done")
        self.assertGreater(self.lib.called("cnc_wrparam"), 1)                 # 確かめの1件 ＋ 本番
        p._main()                                                             # 確かめる
        self.assertTrue(p._checked["all_ok"], p._checked)
        p._main()                                                             # 次へ → 測定プログラムを送る段（読むだけ）
        self.assertEqual(p.page, "prog")
        self.assertEqual(done, [])
        p._prog_skip()                                                        # 送らない（機械で用意する）
        self.assertEqual(done, [1])
        r = p.result()
        self.assertTrue(r["handoff"])
        self.assertTrue(r["program_manual"])
        self.assertNotIn("program_handoff", r)

    def test_refusal_is_shown_with_the_setting_instruction(self):
        self.lib.sc["pwe_required"] = True                                    # 書込許可 0（SW0100 も出ていない）
        p = self.panel()
        self.walk_to_write(p)
        p._main()                                                             # 確かめで断られたら、本番は1件も書かない
        self.assertFalse(p.trial_ok)
        self.assertEqual(p._outcome["state"], "protected")
        self.assertIn("『パラメータ書込』を 1 にしてください", p.lbl_msg.text())
        self.assertTrue(p.b_main.isEnabled())                                 # 直したら、押し直せる
        self.assertLessEqual(self.lib.called("cnc_wrparam"), 1)

    def test_no_sw0100_is_not_a_reason_to_stop(self):
        p = self.panel()
        self.walk_to_write(p)
        self.assertEqual(self.lib.m.alarms, [])
        p._do_trial()
        self.assertTrue(p.trial_ok, p._outcome)

    def test_writing_notice_for_origin_bit(self):
        p = self.panel()
        self.walk_to_write(p)
        needs = M.write_needs(p.job["items"])
        texts = [p.extra.itemAt(i).widget().text() for i in range(p.extra.count()) if p.extra.itemAt(i).widget() is not None
                 and hasattr(p.extra.itemAt(i).widget(), "text")]
        for line in needs["lines"]:
            self.assertIn(line, texts)

    def test_poller_is_paused_while_panel_is_inside_the_easy_dialog(self):
        from test_easy_mode import FakeHost, FakePoller, S
        host = FakeHost()
        host.easy_machine_in_env = lambda: {"settings": self.settings, "sync": True,
                                            "client_factory": lambda st: DirectClient(lib=self.lib),
                                            "port_open": lambda ip, port, timeout=0.3: True}
        from nd287_app import easy_mode
        poller = FakePoller(S(aut=0, emergency=1))
        dlg = easy_mode.EasyModeDialog(host, poller)
        self.addCleanup(dlg.close)
        self.app.processEvents()
        dlg._start_flow("measure")
        dlg._enter(easy_mode.INDEX["machine_in"])
        self.assertEqual(type(dlg._wiz).__name__, "MachineInPanel")
        self.assertEqual(poller.log, ["pause"])
        self.assertTrue(dlg.b_next.isHidden())
        dlg._close_wizard()
        self.assertEqual(poller.log, ["pause", "resume"])


# ------------------------------------------------------------------ 正しい順: 伝票番号 → 号機（自動）→ つなぐ → 機械を読んで確かめる → 書く
class TestPanelNewOrder(PanelBase):
    """機械は最初つながっていない（port_open が False）。①伝票番号 → ②号機の一覧（人が選ぶ）→ ③つなぐ → ④読んで確かめる。"""

    def setUp(self):
        super().setUp()
        self.up = [False]

    def panel(self, **extra):
        extra.setdefault("port_open", lambda ip, port, timeout=0.3: self.up[0])
        return super().panel(**extra)

    def labels(self, p):
        """頁に出ている字（番号の表は枠の中に入っているので、中まで見る。2026-12-26）。"""
        from PySide6 import QtWidgets
        kinds = (QtWidgets.QLabel, QtWidgets.QCheckBox, QtWidgets.QPushButton)
        out = []
        for i in range(p.extra.count()):
            w = p.extra.itemAt(i).widget()
            if w is None:
                continue
            out += [x.text() for x in [w] + w.findChildren(QtWidgets.QWidget) if isinstance(x, kinds)]
        return out

    def rows(self, p):
        return [p.lst_unit.item(r).text() for r in range(p.lst_unit.count())]

    def bands(self, p):
        return TestPanel.band_buttons(self, p)

    def test_not_connected_starts_at_the_order_number_without_an_error(self):
        p = self.panel()
        p.start()
        self.assertEqual(p.page, "order")
        self.assertEqual(p.known_units, [])
        self.assertIsNone(p.rd)
        self.assertIn("伝票番号", p.lbl_stage.text())
        self.assertIn("受注伝票番号", p.lbl_title.text())
        self.assertTrue(p.lbl_msg.isHidden())
        self.assertEqual(self.lib.called("cnc_wrparam"), 0)

    def test_stage_names_follow_the_order(self):
        p = self.panel()
        p.start()
        t = p.lbl_stage.text()
        pos = [t.index(n) for n in ("伝票番号", "号機", "つなぐ", "決まったこと", "書く", "プログラム")]
        self.assertEqual(pos, sorted(pos))

    def test_candidates_are_the_units_that_hold_the_product_under_the_motor_rule(self):
        from nd287_app import seiban_flow
        p = self.panel()
        TestPanel.to_unit(self, p)
        prod = p.products[0]                                           # 50014984: 回転 400V 40A、モーター末尾 -B
        capable = [str(c.unit) for c, _a in seiban_flow.capable_controllers(CTL, [prod["cap"]], prod["voltage"], convert=True)]
        self.assertTrue(p.cand["units"])
        self.assertTrue(set(p.cand["units"]) <= set(capable))
        # -B の「30i〜35i の系統」は根拠が推測なので、-B では絞らない（17c0544）。外れるのは専用機だけ:
        # 制御装置マスタの「専用型式」欄がある号機（31・85・86）は、その型式以外の製品から外す（12-20 ゆうさん確定）。この製品は専用型式ではない
        out = set(capable) - set(p.cand["units"])
        self.assertEqual(out, {"31", "85", "86"})
        self.assertFalse(any("-B" in n and "31i" in n and "^" not in n for n in p.cand["notes"]), p.cand["notes"])

    def test_the_list_shows_only_those_units_and_the_person_chooses(self):
        p = self.panel()
        TestPanel.to_unit(self, p)
        rows = self.rows(p)
        self.assertEqual([r.split("号機")[0] for r in rows], p.cand["units"])      # 候補だけ
        self.assertIn("選んでください", p.lbl_title.text())
        self.assertEqual(p.unit, "")                                    # アプリは決めない
        self.assertFalse(p.b_main.isEnabled())
        self.assertNotIn("自動で決めました", p.lbl_text.text() + " ".join(self.labels(p)))
        TestPanel.pick(self, p, "23")
        self.assertEqual(p.unit, "23")
        self.assertTrue(p.b_main.isEnabled())
        self.assertIsNone(p.rd)                                         # まだつないでいない
        self.assertEqual(self.lib.called("cnc_rdparam"), 0)

    def test_single_candidate_is_still_chosen_by_the_person(self):
        p = self.panel()
        p.planner.candidates = lambda: {"units": ["23"], "assign": {"23": ["Z"]}, "notes": []}
        TestPanel.to_unit(self, p)
        self.assertEqual(len(self.rows(p)), 1)
        self.assertEqual(p.unit, "")
        self.assertFalse(p.b_main.isEnabled())
        self.assertNotIn("自動で決めました", p.lbl_text.text() + " ".join(self.labels(p)))
        TestPanel.pick(self, p, "23")
        self.assertTrue(p.b_main.isEnabled())

    def test_connected_machine_unit_is_only_starred_at_the_top(self):
        self.up[0] = True                                               # 入ったときすでに機械につながっている
        p = self.panel()
        p.start()
        self.assertEqual(p.page, "order")                               # 画面の順は変わらない
        self.assertEqual(p.known_units, ["23"])
        p.e_seiban.setText("50014984")
        p._search()
        p._main()
        p._how_choose("unit")            # 案5: 何で回しますか → 社内の号機
        rows = self.rows(p)
        self.assertTrue(rows[0].startswith("★ 23号機"), rows)
        self.assertEqual(sum(1 for r in rows if r.startswith("★")), 1)
        self.assertEqual(p.unit, "")                                    # ★ でも選ぶのは人
        self.assertFalse(p.b_main.isEnabled())

    def test_star_is_not_shown_for_a_machine_that_does_not_fit(self):
        self.up[0] = True
        p = self.panel()
        p.planner.candidates = lambda: {"units": ["22", "31"], "assign": {}, "notes": []}
        p.start()
        p.e_seiban.setText("50014984")
        p._search()
        p._main()
        p._how_choose("unit")            # 案5: 何で回しますか → 社内の号機
        self.assertFalse(any("★" in r for r in self.rows(p)))

    def test_no_capable_unit_is_a_red_stop(self):
        p = self.panel()
        p.planner.candidates = lambda: {"units": [], "assign": {}, "notes": []}
        p.start()
        p.e_seiban.setText("50014984")
        p._search()
        p._main()
        self.assertEqual(p.page, "how")            # 案5: 何で回しますか（1回だけ聞く）
        p._how_choose("unit")
        self.assertEqual(p.page, "unit")
        self.assertIn("合う号機が、マスタにありません", p.lbl_title.text())
        self.assertFalse(p.b_main.isEnabled())

    def test_connect_screen_guides_the_lan_and_reads_only_when_pressed(self):
        p = self.panel()
        TestPanel.to_connect(self, p)
        self.assertIn("23号機", p.lbl_title.text())
        self.assertIn("LAN", p.lbl_text.text() + " ".join(self.labels(p)))
        self.assertIn("127.0.0.1", " ".join(self.labels(p)))              # 台帳にある、前につないだ IP
        self.assertIn("つなぐ", self.labels(p))
        self.assertFalse(p.b_main.isEnabled())
        self.assertIsNone(p.rd)
        self.up[0] = True
        p._read()
        self.assertTrue(p.rd["ok"])
        self.assertIn("23号機とつながりました", p.lbl_title.text())
        self.assertEqual(M.fits_unit(p.idn, "23"), "ok")
        self.assertTrue(p.b_main.isEnabled())
        self.assertEqual(self.lib.called("cnc_wrparam"), 0)               # 読むだけ

    def test_connect_failure_offers_retry_and_blocks_next(self):
        p = self.panel()
        TestPanel.to_connect(self, p)
        p._read()                                                         # まだ機械が見つからない
        self.assertFalse(p.rd["ok"])
        self.assertIn("つながりません", p.lbl_title.text())
        self.assertIn("もう一度つなぐ", self.labels(p))
        self.assertFalse(p.b_main.isEnabled())
        self.up[0] = True
        p._read()
        self.assertTrue(p.rd["ok"])
        self.assertTrue(p.b_main.isEnabled())

    def test_connect_failure_offers_the_lan_address_and_retries(self):
        """PC の有線の口に住所が無い（169.254.…）: 入れるボタンを出し、押すと入れて、つなぎ直す（2026-12-12 利用者）。"""
        from PySide6 import QtWidgets
        from test_lan_setup import FakePS, eth
        ps = FakePS([eth(["169.254.167.182/16"])])
        real = ps.__call__

        def run(script, timeout=20):
            out = real(script, timeout)
            if "static" in script:
                self.up[0] = True                                         # 住所が入ったので、機械が見える
            return out
        p = self.panel(lan_run=run)
        TestPanel.to_connect(self, p)
        p._read()
        QtWidgets.QApplication.processEvents()
        self.assertFalse(p.rd["ok"])
        labels = " ".join(self.labels(p))
        self.assertIn("169.254.167.182", labels)
        btn = [p.extra.itemAt(i).widget() for i in range(p.extra.count())
               if isinstance(p.extra.itemAt(i).widget(), QtWidgets.QPushButton) and "192.168.1.2 を入れる" in p.extra.itemAt(i).widget().text()]
        self.assertTrue(btn, labels)
        btn[0].click()
        self.assertIn("-Verb RunAs", ps.calls[0])
        self.assertTrue(p.rd["ok"])                                       # 入れたあと、自動でつなぎ直した
        self.assertEqual(self.lib.called("cnc_wrparam"), 0)

    def test_connect_failure_without_a_port_to_fix_shows_no_lan_button(self):
        p = self.panel()
        TestPanel.to_connect(self, p)
        p._read()
        self.assertNotIn("を入れる", " ".join(self.labels(p)))

    def test_full_flow_unit_then_connect_then_axes_then_write(self):
        p = self.panel()
        TestPanel.to_connect(self, p)
        self.up[0] = True
        p._read()
        p._main()
        self.assertEqual(p.page, "decide")
        self.choose_undecided(p)                                       # 製品の容量が分からない（推定しない）: 人が軸を選ぶ
        self.assertEqual(p.unit, "23")
        self.assertTrue(all(r["axis"] for r in p.rows))                   # 軸は機械の 2165 から自動
        self.assertIn("使う機械：23号機", p.lbl_text.text())
        self.assertIsNotNone(p.job, p.lbl_text.text())
        self.assertEqual(self.lib.called("cnc_wrparam"), 0)
        p._main()
        self.assertEqual(p.page, "write")
        p._do_trial()
        self.assertTrue(p.trial_ok, p._outcome)
        p._main()
        self.assertEqual(p.page, "power", p._outcome)

    def test_two_products_get_two_different_axes_automatically(self):
        p = self.panel()
        p.start()
        p.e_seiban.setText("50014984")
        p._search()
        one = p.products[0]
        p.products = [dict(one, kind="傾斜", cap="80A", voltage="200V"), dict(one, kind="回転", cap="160A", voltage="200V")]
        p.cand = {"units": ["23"], "assign": {}, "notes": []}
        p._render()
        self.assertFalse(p.b_main.isEnabled())                         # 2軸: 今回測る方を選ぶまで進めない（初めはどちらも選ばない）
        self.assertFalse(any(b.isChecked() for b in p.measure_btns.values()))
        p._main()
        self.assertEqual(p.page, "order")
        p.measure_btns[True].click()                                   # 傾斜を測る
        self.assertTrue(p.measure_tilt)
        p.connect_btns[True].click()                                   # 今回つなぐのは両方（2軸）
        if p._kind_missing():                                          # 種類を選ぶまで進めない（洗い出し B12）
            p._cond_pick_kind("セミ・モーター")
        self.assertTrue(p.b_main.isEnabled())
        p._main()
        p._how_choose("unit")            # 案5: 何で回しますか → 社内の号機
        TestPanel.pick(self, p, "23")
        p._main()
        self.up[0] = True
        p._read()
        p._main()
        self.assertEqual(p.page, "decide")
        self.choose_undecided(p)                                       # 製品の容量が分からない（推定しない）: 人が軸を選ぶ
        axes = [r["axis"] for r in p.rows]
        self.assertEqual([r["kind"] for r in p.rows], ["傾斜", "回転"])
        self.assertIn(axes[0], ("A", "B"))                                # 23号機の 80A は A・B、160A は C
        self.assertEqual(axes[1], "C")
        self.assertEqual(len(set(axes)), 2)

    def test_machine_of_another_capable_unit_is_a_red_band_and_can_be_used(self):
        p = self.panel()
        TestPanel.to_connect(self, p, "22")
        self.up[0] = True
        p._read()                                                         # 機械は台帳で 23号機
        self.assertEqual(M.fits_unit(p.idn, "22"), "other")
        self.assertFalse(p.b_main.isEnabled())
        red = [b for b in self.bands(p) if "決めた 22号機ではありません" in b[0]]
        self.assertTrue(red, self.bands(p))
        self.assertEqual(red[0][1][0].text(), "23号機として続ける")           # 23号機もこの製品に合う（押すのは人）
        red[0][1][0].click()
        self.assertEqual(p.unit, "23")
        self.assertTrue(p.b_main.isEnabled())
        self.assertFalse(any("決めた" in b[0] for b in self.bands(p)))
        p._main()
        self.assertEqual(p.page, "decide")
        self.choose_undecided(p)                                       # 製品の容量が分からない（推定しない）: 人が軸を選ぶ

    def test_machine_of_a_unit_that_does_not_fit_can_still_go_on_as_that_unit(self):
        """2026-12-12 設計 C5: 候補の外の機械でも、行き止まりにしない（「◯号機で続ける」。軸は機械の値から選ぶ）。"""
        p = self.panel()
        p.planner.candidates = lambda: {"units": ["22"], "assign": {"22": ["Z"]}, "notes": []}
        TestPanel.to_connect(self, p, "22")
        self.up[0] = True
        p._read()
        self.assertEqual(M.fits_unit(p.idn, "22"), "other")
        red = [b for b in self.bands(p) if "決めた 22号機ではありません" in b[0]]
        self.assertTrue(red)
        self.assertEqual([b.text() for b in red[0][1]], ["23号機で続ける"])
        self.assertFalse(p.b_main.isEnabled())
        self.assertIn("もう一度つなぐ", self.labels(p))
        self.assertIn("号機を選び直す", self.labels(p))
        red[0][1][0].click()
        self.assertEqual(p.unit, "23")
        self.assertTrue(p.b_main.isEnabled())

    def test_unregistered_machine_offers_basic_registration_for_the_chosen_unit(self):
        self.lib.m.cnc_id = [9, 9, 9, 9]                                  # 台帳に無い
        for k in range(1, 5):
            self.lib.m.params[(2165, f"A{k}")] = "45"                      # どの号機の並びとも合わない（40A ばかり）
        p = self.panel()
        TestPanel.to_connect(self, p, "22")
        self.up[0] = True
        p._read()
        self.assertTrue(p.idn["unknown"], p.idn)
        self.assertIn("登録がありません", p.lbl_title.text())
        self.assertEqual(p.e_unit.text(), "22")                           # 選んだ号機を先に入れる
        self.assertFalse(p.b_main.isEnabled())

    def test_back_button_goes_back_in_the_order(self):
        p = self.panel()
        TestPanel.to_connect(self, p)
        self.up[0] = True
        p._read()
        p._main()
        self.assertEqual(p.page, "decide")
        self.choose_undecided(p)                                       # 製品の容量が分からない（推定しない）: 人が軸を選ぶ
        for want in ("connect", "unit", "how", "order"):
            p._prev()
            self.assertEqual(p.page, want)
        self.assertTrue(p.b_prev.isHidden())

    def test_changing_the_unit_after_connecting_asks_to_connect_again(self):
        p = self.panel()
        TestPanel.to_connect(self, p)
        self.up[0] = True
        p._read()
        p._prev()
        other = next(u for u in p.cand["units"] if u != "23")             # 別の号機（候補は電圧・専用機の決まりで変わるので、候補から選ぶ）
        TestPanel.pick(self, p, other)
        self.assertIsNone(p.rd)                                           # 別の号機: つなぎ直して確かめる
        p._main()
        self.assertIsNone(p.rd)
        self.assertFalse(p.b_main.isEnabled())

    def test_going_back_and_forth_without_changing_keeps_the_connection(self):
        p = self.panel()
        TestPanel.to_connect(self, p)
        self.up[0] = True
        p._read()
        p._prev()
        self.assertTrue(p.b_main.isEnabled())                             # 選んだ号機が残っている
        p._main()
        self.assertTrue(p.rd["ok"])
        self.assertTrue(p.b_main.isEnabled())

    def test_searching_another_order_drops_a_unit_that_no_longer_fits(self):
        p = self.panel()
        TestPanel.to_connect(self, p)
        p.planner.candidates = lambda: {"units": ["22"], "assign": {}, "notes": []}
        p._go("order")
        p.e_seiban.setText("50014984")
        p._search()
        self.assertEqual(p.unit, "")


# ------------------------------------------------------------------ 測定プログラムを送る段（かんたん作成の段④と同じ中身）
FOLDER = "//CNC_MEM/USER/PATH1/"


class TestPanelNoDeadEnd20261212(PanelBase):
    """2026-12-12 利用者「もう少し考えて」: 号機の一覧で止まらない。ほかの号機（仮モーター）・一覧に無い制御装置。"""
    def setUp(self):
        super().setUp()
        self.up = [False]

    def panel(self, **extra):
        extra.setdefault("port_open", lambda ip, port, timeout=0.3: self.up[0])
        return super().panel(**extra)

    labels = TestPanelNewOrder.labels
    rows = TestPanelNewOrder.rows

    def two_axis_panel(self, t_cap="80A", r_cap="160A"):
        """傾斜＋回転の2製品（T・R の2ファイル）。23号機のマスタ: 80A は A・B（同じ容量）、160A は C。"""
        from pathlib import Path
        from test_wizard_machine_write import PRODUCT
        data = Path(self.settings["param_product_dir"])
        (data / "R50014984.prm").write_text(PRODUCT, encoding="cp932")
        (data / "T50014984.prm").write_text(PRODUCT.replace("Axis=R", "Axis=T").replace('"2020","A5","","","299"', '"2020","A5","","","250"'),
                                            encoding="cp932")
        self.up[0] = True
        p = self.panel()
        built = []
        orig = p.planner.build
        p.planner.build = lambda seiban, unit, rows, **kw: (built.append([(r["kind"], r["axis"]) for r in rows]), orig(seiban, unit, rows, **kw))[1]
        self.built = built
        p.start()
        p.e_seiban.setText("50014984")
        p._search()
        self.assertEqual(sorted(x["kind"] for x in p.products), ["傾斜", "回転"])
        for x in p.products:
            x["cap"], x["voltage"] = (t_cap if x["kind"] == "傾斜" else r_cap), "200V"
        p.planner.candidates = lambda: {"units": ["23"], "assign": {}, "notes": []}     # 号機の候補は、この容量で決める（上で容量を書き換えたため）
        p.cand = p.planner.candidates()
        p._render()
        p._main()
        p.measure_btns[True].click()
        p.connect_btns[True].click()
        if p._kind_missing():
            p._cond_pick_kind("セミ・モーター")
        p._main()
        p._how_choose("unit")
        TestPanel.pick(self, p, "23")
        return p

    def test_two_axis_each_product_goes_to_the_axis_chosen_before_connecting(self):
        p = self.two_axis_panel()
        pre = {r["kind"]: r["axis"] for r in p.pre_rows()}
        self.assertEqual(pre, {"傾斜": "", "回転": "C"})                  # 傾斜(80A)は A か B（同じ容量）、回転(160A)は C だけ
        p._pre_press("傾斜", "B")
        p._main()
        p._read()
        p._main()
        self.assertEqual(p.page, "decide")
        self.assertEqual({r["kind"]: r["axis"] for r in p.rows}, {"傾斜": "B", "回転": "C"})      # 傾斜と回転は取り違えない
        self.assertEqual(p._pre_diffs(), [])
        self.assertIsNotNone(p.job, p._job_error)
        self.assertEqual(p.job["axes"], ["B", "C"])
        self.assertIn([("傾斜", "B"), ("回転", "C")], self.built)             # 傾斜の値は B、回転の値は C へ作る
        self.assertEqual(self.lib.called("cnc_wrparam"), 0)

    def test_two_axis_same_capacity_never_gets_the_same_axis_twice(self):
        p = self.two_axis_panel(t_cap="80A", r_cap="80A")                  # どちらも A・B
        self.assertEqual([r["axis"] for r in p.pre_rows()], ["", ""])
        p._pre_press("傾斜", "A")
        p._pre_press("回転", "A")                                           # 同じ軸を選び直しても、2つが A にはならない
        axes = [r["axis"] for r in p.pre_rows() if r["axis"]]
        self.assertEqual(axes, ["A"])
        p._main()
        p._read()
        p._main()
        self.assertEqual(p.page, "decide")
        got = [r["axis"] for r in p.rows]
        self.assertEqual(len(set(got)), 2, got)
        self.assertEqual({r["kind"]: r["axis"] for r in p.rows}["回転"], "A")      # 最後に選んだ回転→A を守る。傾斜は残りの B

    def test_two_axis_capacity_mismatch_on_one_product_writes_nothing(self):
        for kind, wrong in (("傾斜", "Z"), ("回転", "Y")):                  # 傾斜(80A)を 40A の Z へ／回転(160A)を 20A の Y へつなぐと決めてしまった
            p = self.two_axis_panel()
            p._pre_press("傾斜", "B")
            p._pre_pick(kind, wrong)
            p._main()
            p._read()
            p._main()
            self.assertEqual(p.page, "decide")
            self.assertTrue(p._pre_diffs(), kind)
            self.assertFalse(p.b_main.isEnabled(), kind)                    # どちらの製品も、書く画面へ進めない
            self.assertIsNone(p.job)
            self.assertEqual(self.lib.called("cnc_wrparam"), 0)

    def test_other_units_can_be_shown_and_chosen(self):
        p = self.panel()
        TestPanel.to_unit(self, p)
        n = p.lst_unit.count()
        b = [x for x in self.labels(p) if x.startswith("ほかの号機も出す")]
        self.assertTrue(b, self.labels(p))
        p._show_others()
        self.assertGreater(p.lst_unit.count(), n)
        self.assertTrue(any("ほかの号機" in t for t in self.rows(p)))
        other = [p.lst_unit.item(r).data(0x0100) for r in range(n, p.lst_unit.count()) if p.lst_unit.item(r).data(0x0100)]
        self.assertTrue(other)
        p.lst_unit.setCurrentRow(n + 1)
        self.assertEqual(p.unit, other[0])
        p._main()
        self.assertEqual(p.page, "connect")
        self.assertIn(f"{other[0]}号機の電源を入れて、LAN をつなぎます", p.lbl_title.text())

    def test_unlisted_controller_connects_without_a_unit_and_finds_it_by_the_ledger(self):
        self.up[0] = True
        p = self.panel()
        TestPanel.to_unit(self, p)
        self.assertIn("一覧に無い制御装置を使う（つないで読んで、登録します）", self.labels(p))
        p._use_unlisted()
        self.assertEqual((p.page, p.unit), ("connect", ""))
        self.assertIn("目の前の制御装置", p.lbl_title.text())
        p._read()
        self.assertTrue(p.rd["ok"])
        self.assertEqual(p.unit, "23")                                 # 台帳（CNC ID）で当たった号機
        self.assertEqual(self.lib.called("cnc_wrparam"), 0)

    def test_previous_unit_is_marked(self):
        self.settings["last_ctrl"] = {"unit": "23", "axes": []}
        p = self.panel()
        TestPanel.to_unit(self, p)
        self.assertTrue(any(t.startswith("23号機") and "（前回）" in t for t in self.rows(p)), self.rows(p))
        self.assertTrue(any(t.startswith("23号機") and t.count("（前回）") == 1 for t in self.rows(p)), self.rows(p))   # 2つ並んでいた(2026-12-24)

    def test_unit_page_shows_the_axis_before_connecting(self):
        p = self.panel()
        TestPanel.to_unit(self, p)
        self.pick(p, "23")
        p._render()
        txt = "\n".join(self.labels(p))
        self.assertIn("この線を Z軸（40A）につなぐ", txt)                   # 23号機のマスタ: 40A は Z だけ
        self.assertIn("機械を読んで、この軸と合うか確かめます", txt)

    def test_pre_axes_logic(self):
        c = controllers.Controller("23", caps={"X": "20A", "Y": "20A", "Z": "40A", "A": "80A", "B": "80A", "C": "160A"}, voltage="AC200V")
        need = lambda k, cap: {"kind": k, "cap": cap, "voltage": "200V"}
        r = M.pre_axes([need("回転", "160A"), need("傾斜", "40A")], c)
        self.assertEqual([(x["kind"], x["axis"]) for x in r], [("回転", "C"), ("傾斜", "Z")])      # 2軸とも
        r = M.pre_axes([need("回転", "20A")], c)                                                   # X・Y どちらかは読まないと決まらない: 推測しない
        self.assertEqual(r[0]["axis"], "")
        self.assertIn("X・Y", r[0]["reason"])
        self.assertEqual(M.pre_axes([need("回転", "")], c)[0]["axis"], "")                         # 容量が分からない
        self.assertIn("マスタに軸の容量が入っていません", M.pre_axes([need("回転", "20A")], controllers.Controller("9"))[0]["reason"].replace("（", "").replace("）", ""))
        probe = {"axes": {1: {"amr": "25"}, 2: {"amr": "25"}, 3: {"amr": "45"}}}
        self.assertEqual(M.pre_unsafe([{"kind": "回転", "axis": "Y", "need": "20A"}], probe, c), [])        # 容量が合う（番号は見ない）
        self.assertEqual(len(M.pre_unsafe([{"kind": "回転", "axis": "Z", "need": "20A"}], probe, c)), 1)    # 製品の容量と違う
        self.assertEqual(len(M.pre_unsafe([{"kind": "回転", "axis": "C", "need": "160A"}], probe, c)), 1)   # 機械にその軸が無い
        self.assertEqual(M.pre_mismatch([{"kind": "回転", "axis": "Y"}], [{"kind": "回転", "axis": "Z"}]), [("回転", "Y", "Z")])
        self.assertEqual(M.pre_mismatch([{"kind": "回転", "axis": "Z"}], [{"kind": "回転", "axis": "Z"}]), [])
        self.assertEqual(M.pre_mismatch([{"kind": "回転", "axis": ""}], [{"kind": "回転", "axis": "Z"}]), [])

    def test_connected_machine_matches_the_axis_decided_before(self):
        self.up[0] = True
        p = self.panel()
        TestPanel.to_connect(self, p)
        pre = {r["kind"]: r["axis"] for r in p.pre_rows()}
        self.assertEqual(pre, {"回転": "Z"})
        p._read()
        p._main()
        self.assertEqual(p.page, "decide")
        self.assertEqual(p._pre_diffs(), [])                          # 合っていれば何も聞かない
        self.assertNotIn("機械の読みが合いません", "\n".join(self.labels(p)))
        self.assertIsNotNone(p.job)

    def test_same_capacity_axes_are_offered_before_connecting_and_the_choice_is_kept(self):
        self.up[0] = True
        p = self.panel()
        TestPanel.to_unit(self, p)
        p.products[0]["cap"] = "20A"                                  # 23号機の20Aは X と Y
        self.pick(p, "23")
        p._render()
        txt = "\n".join(self.labels(p))
        self.assertIn("X軸かY軸（どちらも20A）。線をつなぐ方を押してください", txt)
        self.assertIn("回転: Y軸につなぐ", txt)
        p._pre_press("回転", "Y")                                      # 1回押して、Y につなぐ
        self.assertIn("この線を Y軸（20A）につなぐ", "\n".join(self.labels(p)))
        p._main()
        p._read()
        p._main()
        self.assertEqual(p.page, "decide")
        self.assertEqual({r["kind"]: r["axis"] for r in p.rows}, {"回転": "Y"})   # 容量が合っていれば選んだ軸を守る（機械の若い順は X）
        self.assertEqual(p._pre_diffs(), [])
        self.assertNotIn("容量が、機械の読みと合いません", "\n".join(self.labels(p)))
        self.assertTrue(p.b_main.isEnabled() or p.job is not None)

    def test_motor_number_difference_alone_does_not_stop_the_chosen_axis(self):
        # 試験の機械は Z 軸だけ仮のモーター（290）。Z の容量（40A）が合っていれば、モーター番号が違っても止めない
        self.up[0] = True
        p = self.panel()
        TestPanel.to_connect(self, p)
        p._read()
        p._main()
        self.assertEqual(p._pre_diffs(), [])
        self.assertIsNotNone(p.job)

    def test_capacity_mismatch_stops_and_does_not_write(self):
        self.up[0] = True
        p = self.panel()
        TestPanel.to_unit(self, p)
        p.products[0]["cap"] = "20A"
        self.pick(p, "23")
        p._pre_pick("回転", "Z")                                       # 20A の製品なのに 40A の Z につなぐと決めた（［変える］）
        p._main()
        p._read()
        p._main()
        self.assertEqual(p.page, "decide")
        d = p._pre_diffs()
        self.assertEqual([(k, a) for k, a, _h, _w in d], [("回転", "Z")])
        self.assertIn("容量が、機械の読みと合いません", "\n".join(self.labels(p)))
        self.assertFalse(p.b_main.isEnabled())
        self.assertIsNone(p.job)
        self.assertEqual(self.lib.called("cnc_wrparam"), 0)
        p._pre_ack()                                                   # 線を機械の読みの軸につなぎ直した
        self.assertEqual(p._pre_diffs(), [])


class TestPanelPrograms(PanelBase):
    def setUp(self):
        super().setUp()
        cond = self.work / "測定条件.csv"
        cond.write_text("回転,,,,,,,,,,,,傾斜\n型式,クローズ,間隔H,間隔W,1/N_H,1/N_W,分割数1,分割数2,"
                        "測定順HR,測定順WR,測定順WL,測定順HL,\nRTV-510,,100000,3000,1,1,36,10,1,2,3,4,\n",
                        encoding="utf-8-sig")
        rep = self.work / "再現.csv"
        rep.write_text("型式,ブロック数,回数,再現開始,再現終了\nRTV-510,4,5,0,270\n", encoding="utf-8-sig")
        self.settings.update(
            conditions_csv=str(cond), user_rotary_repeat_csv=str(rep),
            user_rotary_csv=str(self.work / "none1.csv"), user_tilt_csv=str(self.work / "none2.csv"),
            user_tilt_repeat_csv=str(self.work / "none3.csv"), judgement_csv=str(self.work / "none4.csv"),
            fanuc_main_number=100, fanuc_rep_sub_number=1000,   # 偽物の機械の O100・O1000 と重ねて確かめる（既定は O7900 番台）
            prog_log_csv=str(self.work / "proglog.csv"), focas_prog_folder=FOLDER)
        self.m = self.lib.m
        self.m.programs.pop(FOLDER + "O1000", None)                  # 偽物の機械にもともとある O1000（別の中身）は、別の試験で使う

    def panel(self, **extra):
        extra.setdefault("model_fn", lambda: "RTV-510")             # 製品を探さずに来たときの、測定の画面の型式
        p = super().panel(**extra)
        orig = p._skip_params

        def skip():                                                 # パラメータを書かないと動かす軸が分からない: 人が X を選んだことにする
            orig()
            if any("動かす軸が決まっていません" in t for t in (p.prog_plan or {}).get("problems") or []):
                p._prog_pick_axis("X")
        p._skip_params = skip
        p._skip_params_raw = orig
        return p

    def test_skipped_params_ask_for_the_axis_not_z(self):
        """パラメータを書かずに来たら、設定の Z で作らず、動かす軸を選ばせる（2026-12-05 洗い出し）。"""
        self.m.status["emergency"] = 0
        p = self.panel()
        self.connected(p)
        p._skip_params_raw()
        self.assertTrue(any("動かす軸が決まっていません" in t for t in p.prog_plan["problems"]))
        self.assertEqual(p.prog_plan["programs"], [])
        texts = " ".join(self.labels(p))
        self.assertIn("動かす軸が分かりません", texts)
        p._prog_pick_axis("Y")
        self.assertEqual(p.prog_plan["problems"], [])
        self.assertEqual(p.prog_plan["axis"], "Y")
        nc = M.prog_nc(p.prog_plan).decode("ascii", "replace")
        self.assertIn("Y", nc)
        self.assertNotIn("G00Z", nc)

    def written(self):
        return list(getattr(self.m, "written_programs", []))

    def to_prog_after_params(self, p):
        TestPanel.walk_to_write(self, p)
        p._do_trial()
        p._main()
        p._main()                                                            # 確かめる
        self.assertTrue(p._checked["all_ok"], p._checked)
        p._main()
        self.assertEqual(p.page, "prog")

    def labels(self, p):
        """頁に出ている字（番号の表は枠の中に入っているので、中まで見る。2026-12-26）。"""
        from PySide6 import QtWidgets
        kinds = (QtWidgets.QLabel, QtWidgets.QCheckBox, QtWidgets.QPushButton)
        out = []
        for i in range(p.extra.count()):
            w = p.extra.itemAt(i).widget()
            if w is None:
                continue
            out += [x.text() for x in [w] + w.findChildren(QtWidgets.QWidget) if isinstance(x, kinds)]
        return out

    def old_program(self, main):
        return b"%\nO" + b"%04d" % main + b"(OLD) \nM30 \n%"

    def test_other_content_on_the_sub_number_is_held_not_overwritten(self):
        """偽物の機械にもとからある O1000（別の中身）。本体とサブはセット。チェックが無ければ、どちらも送らない。"""
        self.m.add_program(FOLDER + "O1000", b"%\nO1000(MAIN) \nM98P901 \nM30 \n%", "MAIN")
        old = self.m.programs[FOLDER + "O1000"]
        self.m.status["emergency"] = 0
        p = self.panel()
        self.connected(p)
        p._skip_params()
        self.assertEqual(p.prog_rd["states"][1000], "differs")
        p._prog_do_send()
        self.assertEqual(self.written(), [])                                     # セットの片方だけは送らない
        self.assertEqual(self.m.programs[FOLDER + "O1000"], old)
        texts = " ".join(self.labels(p))
        self.assertIn("送っていません", texts)
        self.assertIn("もう一度確かめる", texts)
        self.assertFalse(p.b_main.isEnabled())

    def test_axis_left_on_blocks_program_send(self):
        """はじめてモードでも、送る前に測らない軸の取り外しを機械から読んで確かめる（2026-12-05 写真で見つかった）。"""
        from nd287_app import axis_gate
        self.m.status["emergency"] = 0
        p = self.panel(axis_gate_ask=lambda g: (self.gate_asked.append(g), False)[1])
        self.gate_asked = []
        self.connected(p)
        p._skip_params()
        p._prog_do_send()
        self.assertEqual(self.written(), [])                                     # やめた: 書かない
        self.assertEqual(self.gate_asked[-1]["state"], axis_gate.LEFT_ON)        # にせ物の機械は、どの軸も取り外していない
        self.assertFalse(p.prog_sent)
        self.m.pmc[("G", 124)] = 0xFF                                            # 全部の軸を取り外し中にしても、動かす軸は数えない
        self.m.pmc[("F", 110)] = 0xFF
        self.gate_asked.clear()
        p.env["axis_gate_ask"] = lambda g: (self.gate_asked.append(g), True)[1]
        p._prog_do_send()
        self.assertTrue(self.written())

    def test_battery_alarm_blocks_program_send_until_ignored_on_the_connect_band(self):
        self.m.status["emergency"] = 0
        self.m.alarms = [tuple(BATT)]
        p = self.panel()
        self.connected(p)
        p._skip_params()
        self.assertTrue(any("DS0307" in r for r in p.prog_rd["chk"]["reasons"]), p.prog_rd["chk"]["reasons"])
        p._prog_do_send()
        self.assertEqual(self.written(), [])                                     # 無視していないので、書かない
        p._go("connect")
        batt = [b for b in TestPanel.band_buttons(self, p) if "電池" in b[0]]
        batt[0][1][0].click()                                                    # ［この機械では無視する］
        p._skip_params()
        self.assertEqual(p.prog_rd["chk"]["reasons"], [])
        p._prog_do_send()
        self.assertTrue(self.written())

    def test_model_without_conditions_offers_registration_and_remakes_the_plan(self):
        """測定条件が無い型式: 行き止まりにせず、その場で登録する道を出す。登録したら作り直す（2026-11-25 流れの確認）。"""
        called = []
        self.m.status["emergency"] = 0
        p = self.panel(model_fn=lambda: "NOCOND-1", register_cond=lambda: called.append("cond"),
                       register_kind=lambda: called.append("kind"))
        self.connected(p)
        p._skip_params()
        self.assertEqual(p.page, "prog")
        p.env["model"] = "NOCOND-1"
        p._prog_make_plan()
        p._render()
        self.assertTrue(p.prog_plan["problems"])
        texts = " ".join(self.labels(p))
        self.assertIn("測り方を種類別に登録する", texts)
        self.assertIn("測り方を手で入れる", texts)
        p._prog_register("register_cond")
        self.assertEqual(called, ["cond"])
        self.assertEqual(p.page, "prog")

    def test_several_registered_kinds_without_a_choice_are_offered_as_buttons(self):
        """種類を3つ登録したのに、どれも選ばれていない: 段④に選ぶボタンを出す（選べないで止まらない）。"""
        picked = []
        self.m.status["emergency"] = 0
        p = self.panel(model_fn=lambda: "NOCOND-1",
                       kinds_fn=lambda: ([{"kind": "セミ・モーター", "label": "モーター"}, {"kind": "フル・スケール付き", "label": "フルクロ"}], ""),
                       set_kind=lambda k: picked.append(k))
        self.connected(p)
        p._skip_params()
        p.env["model"] = "NOCOND-1"
        p._prog_make_plan()
        p._render()
        texts = " ".join(self.labels(p))
        self.assertIn("どの種類で作りますか", texts)
        p._prog_pick_kind("フル・スケール付き")
        self.assertEqual(picked, ["フル・スケール付き"])

    def test_stage_names_include_programs(self):
        p = self.panel()
        self.connected(p)
        self.assertIn("プログラム", p.lbl_stage.text())

    def test_program_stage_reads_only_then_sends_once_with_readback(self):
        p = self.panel()
        self.to_prog_after_params(p)
        wr_params = self.lib.called("cnc_wrparam")
        self.assertEqual(self.written(), [])                                     # 読んだだけ。まだ何も書いていない
        nums = M.prog_numbers(p.prog_plan)
        self.assertTrue(nums and nums[0] == 100, nums)
        texts = " ".join(self.labels(p))
        for n in nums:
            self.assertIn(f"O{n:04d}", texts)                                    # 送る番号が見える
        self.assertTrue(any("非常停止" in t for t in self.labels(p)))            # プログラムは非常停止をもどしてから
        self.assertFalse(p.b_main.isEnabled())
        p._prog_do_send()                                                         # 非常停止のままなら、押しても書かない
        self.assertEqual(self.written(), [])
        self.m.status["emergency"] = 0                                            # もどした
        p._prog_reread()
        self.assertEqual(p.prog_rd["chk"]["reasons"], [], p.prog_rd["chk"]["reasons"])
        self.assertIn("送ります", " ".join(self.labels(p)))                      # 機械に同じ番号が無い
        self.assertTrue(p.b_main.isEnabled())
        self.assertEqual(p.b_main.text(), "送る")
        self.assertEqual(self.written(), [])
        p._main()                                                                 # ［送る］
        written = self.written()
        self.assertEqual(len(written), len(nums), written)
        self.assertEqual(self.lib.called("cnc_wrparam"), wr_params)              # パラメータは、ここでは書いていない
        texts = self.labels(p)
        for n in nums:
            self.assertTrue(any(t.startswith("✓") and f"O{n:04d}" in t for t in texts), texts)   # 番号ごとに ✓（読み戻し一致）
        self.assertTrue(all(it["match"] for it in p.prog_results.values()))
        self.assertIn("O0100 を選びました", " ".join(texts))                        # 送ったあと選んだことが画面に出る
        self.assertEqual(p.b_main.text(), "次へ ▶")
        done = []
        p.finished.connect(done.append)
        p._main()                                                                 # 次へ。もう一度は送らない
        self.assertEqual(done, [1])
        self.assertEqual(self.written(), written)
        r = p.result()
        self.assertFalse(r["program_manual"])
        self.assertEqual(r["program_handoff"]["steps"][0]["programs"], [100])
        self.assertTrue(r["handoff"])
        self.assertTrue(Path(self.settings["prog_log_csv"]).exists())            # 送った記録は、段④と同じ所に残る
        self.assertEqual(self.settings["wizard_prog_choice"], p.prog_plan["choice"])

    def test_second_press_of_send_does_not_write_again(self):
        p = self.panel()
        self.m.status["emergency"] = 0
        self.connected(p)
        p._skip_params()
        self.assertEqual(p.page, "prog")
        p._prog_do_send()
        n = len(self.written())
        self.assertGreaterEqual(n, 1)
        p._prog_do_send()
        self.assertEqual(len(self.written()), n)

    def test_usable_when_parameters_are_skipped(self):
        self.m.status["emergency"] = 0
        p = self.panel()
        self.connected(p)
        self.assertTrue(any(getattr(w, "text", lambda: "")().startswith("パラメータは書かない") for w in
                            [p.extra.itemAt(i).widget() for i in range(p.extra.count())]))
        p._skip_params()
        self.assertEqual(p.page, "prog")
        self.assertEqual(self.lib.called("cnc_wrparam"), 0)                      # パラメータは書かない
        self.assertEqual(self.written(), [])
        self.assertEqual(p.prog_rd["chk"]["reasons"], [])
        p._main()
        self.assertTrue(self.written())
        self.assertEqual(self.lib.called("cnc_wrparam"), 0)
        p._main()
        r = p.result()
        self.assertFalse(r["program_manual"])
        self.assertFalse(r["cycled"])
        self.assertIsNotNone(r["program_handoff"])

    def test_same_number_with_other_content_is_not_overwritten_without_the_check(self):
        self.m.status["emergency"] = 0
        p = self.panel()
        self.connected(p)
        main = 100
        path = FOLDER + f"O{main}"
        self.m.add_program(path, self.old_program(main), "OLD")
        old = self.m.programs[path]
        p._skip_params()
        self.assertEqual(p.prog_rd["states"][main], "differs")
        texts = self.labels(p)
        self.assertTrue(any("別のプログラム" in t for t in texts), texts)        # 何が入っているか見える
        self.assertNotIn(main, p._prog_checks)          # 手で作ったものなどは入れ替えを選べない（2026-12-05 利用者）
        asked = []
        p._confirm_overwrite = lambda nums: (asked.append(nums), True)[1]
        p._prog_do_send()
        self.assertEqual(asked, [])                                              # チェックが無いので聞かず、入れ替えない
        self.assertEqual(self.m.programs[path], old)

    def test_old_app_programs_can_be_cleaned_up_after_confirmation(self):
        """2026-12-05 利用者: 機械に増えた古い測定プログラム（アプリが作ったもの）を片付けられる。手で作ったものは出ない。"""
        from PySide6 import QtWidgets
        from nd287_app import prog_cleanup_ui as PC
        self.m.status["emergency"] = 0
        self.m.add_program(FOLDER + "O160", b"%\nO0160(MEASURE KEISHA BUNKATSU) \nM30 \n%", "MEASURE KEISHA BUNKATSU")
        self.m.add_program(FOLDER + "O1610", b"%\nO1610(SAIGEN SUB) \nM30 \n%", "SAIGEN SUB")
        p = self.panel()
        self.connected(p)
        p._skip_params()
        btns = [p.extra.itemAt(i).widget() for i in range(p.extra.count())
                if isinstance(p.extra.itemAt(i).widget(), QtWidgets.QPushButton)
                and "片付ける" in p.extra.itemAt(i).widget().text()]
        self.assertEqual(len(btns), 1)
        self.assertIn("2本", btns[0].text())
        seen = {}

        def run_dialog(dlg):
            seen["items"] = [it["number"] for it, _ck in dlg.checks]
            dlg._confirm = lambda items: False                       # 確かめで［やめる］→ 何も消さない
            dlg.delete_checked()
            seen["kept"] = FOLDER + "O160" in self.m.programs
            dlg._confirm = lambda items: True
            dlg.delete_checked()
            return QtWidgets.QDialog.Accepted
        orig = PC.LeftoverDialog.exec
        PC.LeftoverDialog.exec = run_dialog
        try:
            btns[0].click()
        finally:
            PC.LeftoverDialog.exec = orig
        self.assertEqual(seen["items"], [160, 1610])
        self.assertTrue(seen["kept"])
        self.assertNotIn(FOLDER + "O160", self.m.programs)
        self.assertNotIn(FOLDER + "O1610", self.m.programs)
        self.assertIn(FOLDER + "O901", self.m.programs)                 # 手で作ったものは残る

    def test_overwrite_needs_the_check_and_an_explicit_confirmation(self):
        """前にこのアプリが作った古いもの（頭が ND287）は、入れ替えに初めからチェック。送る直前に確かめる。"""
        self.m.status["emergency"] = 0
        p = self.panel()
        self.connected(p)
        main = 100
        path = FOLDER + f"O{main}"
        self.m.add_program(path, b"%\nO0100(ND287 RTV-510 BUNKATSU SAIGEN) \nM30 \n%", "OLD")
        old = self.m.programs[path]
        p._skip_params()
        self.assertEqual(p.prog_rd["states"][main], "app_old")
        self.assertTrue(p._prog_checks[main].isChecked())
        p._confirm_overwrite = lambda nums: False                                # 確認で［やめる］
        p._prog_do_send()
        self.assertEqual(self.m.programs[path], old)
        self.assertFalse(p.prog_sent)
        asked = []
        p._confirm_overwrite = lambda nums: (asked.append(nums), True)[1]
        p._prog_do_send()
        self.assertEqual(asked, [[main]])
        self.assertNotEqual(self.m.programs[path], old)                          # 確認のあと、入れ替わった
        self.assertTrue(any(t.startswith("✓") and f"O{main:04d}" in t for t in self.labels(p)))

    def test_already_same_content_is_not_sent_and_shows_a_check(self):
        self.m.status["emergency"] = 0
        p = self.panel()
        self.connected(p)
        p._skip_params()
        p._prog_do_send()
        first = self.written()
        p2 = self.panel()
        self.connected(p2)
        p2._skip_params()
        self.assertTrue(all(st == "same" for st in p2.prog_rd["states"].values()), p2.prog_rd["states"])
        self.assertTrue(any("もう入っています" in t for t in self.labels(p2)))
        p2._prog_do_send()                                                       # 同じ中身: 送るものは無い
        self.assertEqual(self.written(), first)

    def test_cannot_send_with_a_reason_and_skip_is_always_offered(self):
        p = self.panel()
        self.connected(p)
        p._skip_params()                                                         # 非常停止のまま
        self.assertTrue(p.prog_rd["chk"]["reasons"])
        self.assertFalse(p.b_main.isEnabled())
        self.assertTrue(any(t.startswith("プログラムは機械で用意する") for t in self.labels(p)))
        done = []
        p.finished.connect(done.append)
        p._prog_skip()
        self.assertEqual(done, [1])
        self.assertTrue(p.result()["program_manual"])
        self.assertEqual(self.written(), [])

    def test_easy_dialog_applies_the_program_handoff_and_keeps_programs_auto(self):
        from PySide6 import QtWidgets
        from test_easy_mode import FakeHost, FakePoller, S
        from nd287_app import easy_mode

        class MachineInPanel(QtWidgets.QWidget):
            def result(self):
                return {"handoff": True, "cycled": True, "unit": "23", "program_manual": False, "panel": True,
                        "program_handoff": {"model": "RTV-510", "steps": [{"mode": "回転分割+再現", "programs": [100]}]}}

            def reject(self):
                pass

        host = FakeHost()
        host.easy_apply_handoff = lambda h: host.calls.append(("handoff", h["model"]))
        dlg = easy_mode.EasyModeDialog(host, FakePoller(S(aut=0, emergency=1)))
        self.addCleanup(dlg.close)
        dlg._start_flow("measure")
        dlg._wiz = MachineInPanel(dlg.embed)
        dlg._wizard_finished(1)
        self.assertIn(("handoff", "RTV-510"), host.calls)
        self.assertNotEqual(dlg.ctx.get("prog"), "manual")                       # 送ったので、プログラムは機械で用意しない
        self.assertTrue(dlg.ctx["cycled"])                                       # 電源の入れ直しは、画面の中で済んだ
        self.assertTrue(dlg.ctx["handoff"])


if __name__ == "__main__":
    unittest.main()


class TestDriveKindSkipsUnit(PanelBase):
    """駆動装置はモーターと制御装置がセット: 号機を選ぶ・つなぐ・書く・送るを飛ばす（2026-12-12 利用者）。"""

    def test_drive_goes_to_drive_page_and_skips(self):
        skipped = []
        p = self.panel(chosen_kind_fn=lambda tilt=None: "セミ・駆動装置", skip_machine=lambda: skipped.append(1))
        p.start()
        p.e_seiban.setText("50014984")
        p._search()
        p._main()
        self.assertEqual(p.page, "how")            # 案5: 何で回しますか（1回だけ聞く）
        p._how_choose("drive")
        self.assertEqual(p.page, "drive")
        self.assertIn("号機は使いません", p.lbl_title.text())
        p._main()
        self.assertEqual(p.page, "dprog")           # 12-14: 駆動装置の制御装置にはプログラムが入っている。エリア→プログラムを選ぶ
        self.assertEqual(skipped, [])
        self.assertFalse(p.b_main.isEnabled())      # エリアを選ぶまで進めない
        p._dp_pick_area("中間分割1")
        self.assertFalse(p.b_main.isEnabled())      # 12-20: 写真の表の番号が初めから入る＝番号を選ぶまで進めない
        self.assertGreater(p.cmb_dp_teeth.count(), 2)       # ホイール歯数で絞れる
        p.cmb_dp_teeth.setCurrentIndex(p.cmb_dp_teeth.findData(36))
        self.assertTrue(all("歯数36" in rb.text() for rb in p._dp_group.buttons()))
        self.assertEqual(sorted(rb.text()[:6] for rb in p._dp_group.buttons()), ["O0101　", "O0105　"])   # 36歯: A表101・B表105
        p._dp_pick_prog(101)
        self.assertTrue(p.b_main.isEnabled())
        p._dp_pick_area("中間分割縦")                                   # 縦: 歯数・条・方向ごとの番号（100〜）。表が空の行き止まりは無い
        p.cmb_dp_teeth.setCurrentIndex(p.cmb_dp_teeth.findData(72))
        self.assertEqual(sorted(rb.text()[:6] for rb in p._dp_group.buttons()), ["O0103　", "O0113　", "O0203　", "O0213　", "O0301　", "O0311　", "O0401　", "O0411　"])   # 1条の4つ＋2条の4つ
        p._dp_pick_prog(103)
        self.assertTrue(p.b_main.isEnabled())
        p._prev()
        self.assertEqual(p.page, "drive")
        p._main()
        p._main()
        self.assertEqual(skipped, [1])

    def test_motor_still_goes_to_unit(self):
        p = self.panel(chosen_kind_fn=lambda tilt=None: "セミ・モーター")
        self.to_unit(p)

    def test_how_page_preselects_drive_and_other_skips(self):
        """案5: 何で回しますか。駆動装置を選んでいたら初めから「駆動装置」。「そのほか」は書く・送るを飛ばす。"""
        skipped, kinds = [], []
        p = self.panel(chosen_kind_fn=lambda tilt=None: "セミ・駆動装置", skip_machine=lambda: skipped.append(1),
                       set_kind=lambda k, t=None: kinds.append(k))
        p.start()
        p.e_seiban.setText("50014984")
        p._search()
        p._main()
        self.assertEqual(p.page, "how")
        self.assertIn("✓", p._how_btns["drive"][0].text())          # 選ばれた物には ✓（12-14 作り直し: 4つ同じ形の選び）
        self.assertNotIn("✓", p._how_btns["unit"][0].text())
        p._how_pick("unit")                                           # 選ぶだけでは進まず、✓ が移る
        self.assertEqual(p.page, "how")
        self.assertIn("✓", p._how_btns["unit"][0].text())
        p._how_pick("drive")
        self.assertTrue(p.b_main.isEnabled())               # 選ばれているものでよければ「次へ」で進める（2026-12-13）
        p._how_choose("other")
        self.assertEqual(skipped, [])                        # 12-14: すぐ飛ばさず、画面を見て手で打つ頁へ
        self.assertEqual(p.page, "mprog")                    # この試験の製品データには値の表が無いので、プログラムの頁から（行き止まりにしない）
        p._prev()
        self.assertEqual(p.page, "how")
        p._how_choose("unit")                               # 駆動装置を選んでいたが社内の号機で測る: モーターに選び直す
        self.assertEqual(p.page, "kind")                    # 12-14: 何で回すかの次に、測定の種類と測り方（測り方より前に聞く）
        p._main()
        self.assertEqual(p.page, "unit")
        self.assertEqual(kinds, ["セミ・モーター"])


class TestManualPages(TestPanelPrograms):
    """つながない道（そのほか・駆動装置）: パラメータとプログラムを画面に出して手で打つ（2026-12-14 ゆうさん）。機械には何も書かない・送らない。"""

    def _other(self, values=True, **extra):
        skipped = []
        p = self.panel(skip_machine=lambda: skipped.append(1), **extra)
        p.start()
        p.e_seiban.setText("50014984")
        p._search()
        if values:                                              # 試験の製品データには値の表が無いので、製品の値を入れる
            p.products[0]["values"] = {1815: "'00110000", 1851: "12", 2084: "1", 1320: "'+111.000", 1005: "*******1"}
        p._main()
        p._how_choose("other")
        return p, skipped

    def _texts(self, p):
        out = []
        for i in range(p.extra.count()):
            w = p.extra.itemAt(i).widget()
            if w is not None and hasattr(w, "text"):
                out.append(w.text())
        return out

    def test_other_shows_params_table_and_never_writes(self):
        p, skipped = self._other()
        self.assertEqual(p.page, "mparams")
        self.assertIn("手で打って", p.lbl_title.text())
        txt = "\n".join(self._texts(p))
        self.assertIn("測るあいだ 0 にする物", txt)
        self.assertIn("N01851", self._all_text(p))
        self.assertFalse(p.b_main.isEnabled())                 # 打った印が全部付くまで進めない
        for cb in p._mp_checks:
            cb.setChecked(True)
        self.assertTrue(p.b_main.isEnabled())
        self.assertEqual(skipped, [])
        self.assertEqual(self.lib.called("cnc_wrparam"), 0)       # 機械には何も書いていない

    def _all_text(self, p):
        from PySide6 import QtWidgets
        return "\n".join(l.text() for l in p.extra.parentWidget().findChildren(QtWidgets.QLabel))

    def test_program_page_uses_subprograms_and_finishes_through_skip(self):
        p, skipped = self._other()
        p._go("mprog")
        self.assertEqual(p.page, "mprog")
        self.assertFalse(p.b_main.isEnabled())                  # 軸を選ぶまで打つプログラムは出ない
        p._mp_pick_axis("X")
        self.assertEqual(p.page, "mprog")
        self.assertFalse((p.prog_plan or {}).get("problems"), (p.prog_plan or {}).get("problems"))
        text = "\n".join(c["text"] for c in __import__("nd287_app.manual_enter", fromlist=["x"]).program_cards(p.prog_plan))
        self.assertIn("M98P1001L36", text)                       # 分割もサブ（この試験の再現性サブは O1000 なので次の 1001〜）
        self.assertIn("全部で", self._all_text(p))
        for cb in p._mp_checks:
            cb.setChecked(True)
        self.assertTrue(p.b_main.isEnabled())
        p._main()
        self.assertEqual(skipped, [1])

    def test_manual_off_for_the_machine_path(self):
        p, _ = self._other()
        p._prev()
        p._how_choose("unit")
        self.assertFalse(p._manual_mode)
        self.assertNotIn("fanuc_division_subs", {k for k, v in p._prog_settings().items() if v})   # PC が送る形は今のまま



class TestManualCarto(TestManualPages):
    """つながない道で CARTO（レニショー）を測る: 打つのは CARTO 用のサブありプログラム（ファナックの書き方）。2026-12-23 ゆうさん。"""

    @staticmethod
    def _subs(axis, reverse):
        from nd287_app import carto_nc_subs as CS, carto_run as CR
        return CS.build([CR.wheel(10), CR.worm(10, 10)], axis=axis, reverse=reverse)

    def _carto(self, axis=""):
        return self._other(meter_fn=lambda: "carto", carto_subs=self._subs, carto_axis_fn=lambda: axis)

    def test_params_page_has_the_already_in_button_and_it_skips_to_programs(self):
        from PySide6 import QtWidgets
        p, _ = self._carto()
        self.assertEqual(p.page, "mparams")
        texts = [b.text() for b in p.extra.parentWidget().findChildren(QtWidgets.QPushButton)]
        self.assertTrue([t for t in texts if "もう機械に入っている（打たない）" in t], texts)
        p._mp_skip_marks()
        self.assertEqual(p.page, "mprog")

    def test_carto_program_page_picture_shows_the_number_to_type(self):
        from unittest import mock
        from nd287_app import easy_art
        calls = []
        real = easy_art.prog_manual
        p, _ = self._carto(axis="A")
        with mock.patch.object(easy_art, "prog_manual", lambda *a: (calls.append(a), real(*a))[1]):
            p._go("mprog")
        self.assertEqual(calls[-1], ("O7920",))                    # O0100 は ND287 用。絵の番号と、打つ番号を合わせる

    def test_carto_program_page_shows_cards_without_m_code_or_maker_question(self):
        p, skipped = self._carto(axis="A")
        p._go("mprog")
        self.assertEqual(p.page, "mprog")
        self.assertIsNotNone(p._mp_carto)
        self.assertEqual(p._mp_carto.axis(), "A")                  # 機械で決まった軸が入っている（選び直せる）
        text = self._all_text(p)
        self.assertIn("全部で 11 本", text)
        self.assertNotIn("完了信号", text)                         # 分割測定機用の欄は出さない
        self.assertNotIn("制御装置が違うときは", text)             # ファナックの書き方は同じ。直させない
        self.assertFalse(p.b_main.isEnabled())
        for cb in p._mp_carto._checks:
            cb.setChecked(True)
        self.assertTrue(p.b_main.isEnabled())
        p._main()
        self.assertEqual(skipped, [1])
        self.assertTrue(p.result()["offline_manual"])
        self.assertEqual(self.lib.called("cnc_wrparam"), 0)

    def test_carto_page_waits_for_an_axis(self):
        p, _ = self._carto(axis="")
        p._go("mprog")
        self.assertFalse(p.b_main.isEnabled())
        p._mp_carto.set_axis("B")
        for cb in p._mp_carto._checks:
            cb.setChecked(True)
        self.assertTrue(p.b_main.isEnabled())

    def test_nd287_keeps_the_old_program_page(self):
        p, _ = self._other(meter_fn=lambda: "nd287", carto_subs=self._subs)
        p._go("mprog")
        self.assertIsNone(p._mp_carto)

    def test_screens(self):
        """ND287_SHOTS_DIR があるときだけ、はじめてモードの3頁を写す（画面の確かめ用。ふだんは何もしない）。"""
        import os
        from PySide6 import QtTest
        out = os.environ.get("ND287_SHOTS_DIR")
        if not out:
            self.skipTest("写さない")
        from pathlib import Path
        Path(out).mkdir(parents=True, exist_ok=True)

        def shot(p, name):
            p.resize(1180, 640)
            p.show()
            for _ in range(8):
                self.app.processEvents()
                QtTest.QTest.qWait(30)
            p.grab().save(str(Path(out) / f"{name}.png"))
        p, _ = self._carto(axis="A")
        shot(p, "e1_パラメータ_もう入っている")
        p._go("mprog")
        shot(p, "e2_プログラム_CARTO_A軸")
        p._mp_carto.set_axis("")
        shot(p, "e3_プログラム_CARTO_軸を選ぶ前")
        q = self.panel()
        q.start()
        q.e_seiban.setText("50014984")
        q._search()
        q._main()
        shot(q, "e0_何で回しますか")

    def test_how_page_says_offline_makers_and_same_writing(self):
        p = self.panel()
        p.start()
        p.e_seiban.setText("50014984")
        p._search()
        p._main()
        self.assertEqual(p.page, "how")
        from PySide6 import QtWidgets
        text = self._all_text(p) + "\n".join(b.text() for b in p.extra.parentWidget().findChildren(QtWidgets.QPushButton))
        self.assertIn("オークマ・ブラザー・メルダス", text)
        self.assertIn("書き方はファナックと同じです", text)


for _n in dir(TestPanelPrograms):                                # 親の試験は親のクラスで流す（ここでは増やさない）
    if _n.startswith("test_") and _n not in TestManualPages.__dict__:
        setattr(TestManualPages, _n, None)


class TestHowFirst(PanelBase):
    """「何で回しますか」を伝票番号の前に聞く（2026-12-14 ゆうさん「受注番号はファナックのため？…その後に何で回すきくの？」）。"""

    def _start(self, **extra):
        p = self.panel(how_first=True, **extra)
        p.start()
        return p

    def test_starts_with_how_and_goes_on_to_order(self):
        p = self._start()
        self.assertEqual(p.page, "how")
        self.assertFalse(p.b_prev.isVisibleTo(p))           # 最初の頁にもどるは無い
        p._how_pick("other")
        p._main()
        self.assertEqual(p.page, "order")
        self.assertIn("型式を決めるために使います", p.lbl_text.text())     # ③④は伝票番号を型式のために聞く
        p._prev()
        self.assertEqual(p.page, "how")                       # 選び直せる

    def test_answer_is_used_after_the_product_is_found(self):
        p = self._start()
        p._how_pick("unit")
        p._main()
        p.e_seiban.setText("50014984")
        p._search()
        self.assertTrue(p.products)
        p._main()
        self.assertEqual(p.page, "kind" if p.env.get("set_kind") and p.env.get("chosen_kind_fn") else "unit")   # もう一度聞かない
        p._prev()
        self.assertEqual(p.page, "order")

    def test_other_goes_to_the_manual_pages(self):
        p = self._start()
        p._how_pick("other")
        p._main()
        p.e_seiban.setText("50014984")
        p._search()
        p._main()
        self.assertIn(p.page, ("mparams", "mprog"))
        p._prev()
        self.assertEqual(p.page, "order")


class TestOneQuestion(PanelBase):
    """駆動装置かどうかは最初の問いだけで決める（2026-12-15 ゆうさん「同じ内容のがきてた」）。"""

    def _go(self, how):
        p = self.panel(how_first=True, set_kind=lambda k, t=None: None, chosen_kind_fn=lambda tilt=None: "")
        p.start()
        p._how_pick(how)
        p._main()
        p.e_seiban.setText("50014984")
        p._search()
        return p

    def test_unit_answer_hides_drive_in_kind_choices(self):
        for how in ("unit", "temp"):
            p = self._go(how)
            self.assertNotIn("セミ・駆動装置", p._cond_state()["choices"])
            self.assertEqual(p.result().get("how_choice"), how)

    def test_drive_answer_keeps_it(self):
        p = self._go("drive")
        self.assertEqual(p.result().get("how_choice"), "drive")

    def test_prep_block_is_collapsed_and_supplementary(self):
        p = self.panel(set_prep=lambda k, v: None, prep=lambda: ("auto", "auto"))
        p._prep_choice()
        self.assertTrue(p.prep_box.isHidden())               # 初めは畳んである（両方「自動」）
        self.assertIn("一部だけ手で打つとき", p.prep_toggle.text())
        self.assertNotIn("準備の仕方", p.prep_toggle.text())
        self.assertIn(("params", "auto"), p.prep_btns)        # 開けば今までどおり選べる

    def test_flow_drops_drive_from_kind_state_after_unit_answer(self):
        from nd287_app.easy_mode import EasyModeDialog
        d = EasyModeDialog.__new__(EasyModeDialog)
        d.ctx = {"how_choice": "unit"}
        st = {"kinds": [{"kind": "セミ・駆動装置"}, {"kind": "セミ・モーター"}],
              "all": [{"kind": "セミ・駆動装置"}, {"kind": "セミ・モーター"}, {"kind": "フルクロ"}],
              "chosen": "セミ・駆動装置"}
        out = d._drop_drive(st)
        self.assertEqual([k["kind"] for k in out["all"]], ["セミ・モーター", "フルクロ"])
        self.assertEqual([k["kind"] for k in out["kinds"]], ["セミ・モーター"])
        self.assertEqual(out["chosen"], "")
        d.ctx = {"how_choice": "drive"}
        self.assertEqual(len(d._drop_drive(st)["all"]), 3)

    def test_second_axis_pass_also_drops_drive(self):
        """2軸の2回目（伝票番号と答えを引き継ぐ。_how_first_on でない）でも外す。"""
        p = self.panel(how_first=True, set_kind=lambda k, t=None: None, chosen_kind_fn=lambda tilt=None: "",
                       preset={"query": "50014984", "how": "temp"})
        p.start()
        self.assertFalse(p._how_first_on)
        self.assertEqual(p._how_pre, "temp")
        self.assertNotIn("セミ・駆動装置", p._cond_state()["choices"])
        self.assertEqual(p.result().get("how_choice"), "temp")

for _n in dir(TestManualPages):                                  # TestManualCarto は自分の試験だけ流す
    if _n.startswith("test_") and _n not in TestManualCarto.__dict__:
        setattr(TestManualCarto, _n, None)
