# -*- coding: utf-8 -*-
"""特注パラ(Excel)を1ファイル＝1製品で読む tokuchu.py の試験（実物の形を写した小さな見本を作って読む）。"""
import tempfile
import unittest
from pathlib import Path

import openpyxl

from nd287_app import tokuchu as T

W = 9


def _row(*cells):
    r = list(cells) + [""] * (W - len(cells))
    return r[:W]


def table_sheet(model, rt, motor_order, motor_name, pairs, cnc="31iM"):
    """NC ATT.PARAMETER LIST の形。rt は R か T。pairs は [(番地, 値)]（左の表に並べる）。"""
    rows = [_row(), _row("NC ATT.PARAMETER LIST"),
            _row(" 型  式", model, "", "", " GEAR RATE.(減速比)", "", "1/1"),
            _row("受注伝票番号", "", "", "", " ROT.(回転) / TILT.(傾斜･ｽ", "", rt),
            _row("", "", "", "", " MOTOR MODEL", "", motor_order),
            _row("", "", "", "", "", "", motor_name),
            _row("番 地", "", "項  目", "設定値"),
            _row(cnc, "---")]
    for a, v in pairs:
        rows.append(_row(float(a), "---", "x", v))
    return rows


def dd_sheet(model, title, pairs):
    rows = [_row(), _row("NC PARAMETER LIST"), _row("(FANUC Series 30i/31i/", "", " MODEL", model),
            _row(title), _row("Initialization parameter"), _row("No.", "Value")]
    for a, v in pairs:
        rows.append(_row(float(a), v))
    return rows


def save(path, sheets):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, grid in sheets:
        ws = wb.create_sheet(name)
        for row in grid:
            ws.append(row)
    wb.save(path)


class TestNames(unittest.TestCase):
    def test_model_exact_and_base(self):
        self.assertEqual(T.norm_model("ＲＴＴ－112,JB"), T.norm_model("rtt-112,jb"))
        self.assertNotEqual(T.norm_model("RTT-112"), T.norm_model("RTT-112,JB"))
        self.assertEqual(T.model_base("RTT-112,JB"), T.norm_model("RTT-112"))

    def test_old_path(self):
        self.assertTrue(T.is_old_path("G:/特注/RTT/OLD/a.xls"))
        self.assertTrue(T.is_old_path("G:/特注/RWE Series/_OLD/a.xls"))
        self.assertTrue(T.is_old_path("G:/特注/RTH-612/旧/a.xls"))
        self.assertFalse(T.is_old_path("G:/特注/RTT/RTT-112/a.xls"))

    def test_marks(self):
        m = T.filename_marks("【現場駆動用、提出禁止】RTT-219,AA(社内0i-MD駆動用).xlsx")
        self.assertTrue(m["internal"] and m["no_submit"])
        m = T.filename_marks("20260401_RTT-112,JB(サーボ調整対応).xls")
        self.assertEqual(m["date"], "20260401")
        self.assertFalse(m["internal"])


class TestReadProduct(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def test_two_axis_dd_with_adjust(self):
        p = self.d / "20260401_RTT-112,JB(サーボ調整対応).xlsx"
        save(p, [
            ("1 ROT(提出用)", table_sheet("RTT-112,JB", "R", "A06B-0493-B200", "Dis60/400",
                                           [(2020, 557), (2022, 111), (2300, "1***111*")])),
            ("1 ROT(調整用)", table_sheet("RTT-112,JB", "R", "A06B-0493-B200", "Dis60/400",
                                           [(2020, 553), (2022, -111)])),
            ("2 ROT DD", dd_sheet("RTT-112,JB", "FANUC Dis60/400モータ初期設定", [(2165, 45), (2013, "00001000")])),
            ("3 TILT(提出用)", table_sheet("RTT-112,JB", "T", "A06B-0494-B300", "Dis150/300", [(2020, 557)])),
            ("4 TILT DD", dd_sheet("RTT-112,JB", "FANUC Dis150/300モータ初期設定", [(2165, 85)])),
        ])
        pr = T.read_product(p)
        self.assertEqual(pr["model"], "RTT-112,JB")
        self.assertEqual(pr["date"], "20260401")
        self.assertEqual(sorted(pr["axes"]), ["傾斜", "回転"])
        rot = pr["axes"]["回転"]
        self.assertEqual(sorted(rot), sorted([T.ROLE_TABLE, T.ROLE_ADJUST, T.ROLE_DD]))
        self.assertEqual(rot[T.ROLE_DD]["values"]["2165"], "45")           # DD初期設定の軸は題のモーター名で決まる
        self.assertEqual(pr["axes"]["傾斜"][T.ROLE_DD]["values"]["2165"], "85")
        self.assertEqual(rot[T.ROLE_ADJUST]["values"]["2020"], "553")
        self.assertEqual(rot[T.ROLE_TABLE]["motor_name"], "Dis60/400")
        self.assertTrue(rot[T.ROLE_TABLE]["dd"])
        self.assertEqual(pr["unresolved"], [])

    def test_single_axis_rt_cell(self):
        p = self.d / "20260515_RTH-904,BA.xlsx"
        save(p, [("印刷(FANUC)", table_sheet("RTH-904,BA", "R", "A06B-2253-B100", "αiF30/4000-B",
                                          [(1815, "*01*0000"), (2020, 193)]))])
        pr = T.read_product(p)
        self.assertEqual(list(pr["axes"]), ["回転"])
        self.assertFalse(pr["axes"]["回転"][T.ROLE_TABLE]["dd"])            # 減速比1/1だけではDDにしない

    def test_unknown_axis_is_not_rotation(self):
        p = self.d / "RTV-216,AA.xlsx"
        grid = table_sheet("RTV-216,AA", "", "A06B-0000-B000", "αiF8/3000", [(2020, 1)])
        grid[3] = _row("受注伝票番号")                                       # R/T 欄なし
        save(p, [("固定側", grid), ("移動側", grid)])
        pr = T.read_product(p)
        self.assertEqual(pr["axes"], {})
        self.assertEqual(len(pr["unresolved"]), 2)

    def test_spindle_and_other_maker(self):
        p = self.d / "RTH-202,AA.xlsx"
        save(p, [("1 ROT", table_sheet("RTH-202,AA", "R", "A06B-1", "αiF4/5000", [(2020, 1)])),
                 ("2 ROT (ｻｰﾎﾞ主軸制御)", table_sheet("RTH-202,AA", "R", "A06B-1", "αiF4/5000", [(4133, 1)])),
                 ("印刷(MELDAS)", table_sheet("RTH-202,AA", "R", "HG", "x", [(1100, 1)], cnc="CNC80"))])
        pr = T.read_product(p)
        self.assertIn(T.ROLE_SPINDLE, pr["axes"]["回転"])
        self.assertEqual(len(pr["other"]), 1)
        self.assertEqual(pr["other"][0]["role"], T.ROLE_OTHER_MAKER)


class TestIndexAndFind(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        (self.d / "RTT-112").mkdir()
        (self.d / "OLD").mkdir()
        for sub, nm, model in (("RTT-112", "20251128_RTT-112(a).xlsx", "RTT-112"),
                               ("RTT-112", "20260401_RTT-112,JB(a).xlsx", "RTT-112,JB"),
                               ("RTT-112", "【社内】20260401_RTT-112,JB(社内).xlsx", "RTT-112,JB"),
                               ("OLD", "20180101_RTT-112,JB.xlsx", "RTT-112,JB")):
            save(self.d / sub / nm, [("1 ROT", table_sheet(model, "R", "A06B-1", "αiF4/5000", [(2020, 1)]))])

    def test_find_exact_similar_old(self):
        idx = T.build_index(self.d)
        ex, sim, old = T.find_products(idx, "RTT-112,JB")
        self.assertEqual(len(ex), 2)                                         # RTT-112 は混ざらない
        self.assertTrue(ex[0]["internal"])                                   # 同じ日付なら社内用が先
        self.assertEqual([p["model"] for p in sim], ["RTT-112"])             # ,の前だけ同じは似た型式
        self.assertEqual(len(old), 1)                                        # OLD は一致に入れない
        ex2, sim2, _ = T.find_products(idx, "RTT-112")
        self.assertEqual(len(ex2), 1)
        self.assertEqual(len(sim2), 2)

    def test_incremental_reuse(self):
        idx = T.build_index(self.d)
        first = {p["path"]: id(p) for p in idx["products"]}
        again = T.build_index(self.d, old_index=idx)
        self.assertEqual({p["path"]: id(p) for p in again["products"]}, first)  # 変わらないファイルは読み直さない
        out = self.d / "idx.json"
        T.write_index(out, again)
        self.assertEqual(len(T.read_index(out)["products"]), 4)


class TestPlanAxis(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def _prod(self, adj_2020=553):
        p = self.d / "20260401_RTT-112,JB.xlsx"
        blank_row = [("1850", "")]
        tbl = table_sheet("RTT-112,JB", "T", "A06B-0494-B300", "Dis150/300",
                          [(2013, "*******1"), (2020, 557), (2022, 111), (1815, "00100000"), (2001, "00100000")])
        tbl.append(_row(1851.0, "---", "ﾊﾞｯｸﾗｯｼ", ""))
        adj = table_sheet("RTT-112,JB", "T", "A06B-0494-B300", "Dis150/300",
                          [(2013, "*******1"), (2020, adj_2020), (2022, -111), (2001, "00011000")])
        dd = dd_sheet("RTT-112,JB", "FANUC Dis150/300モータ初期設定", [(2165, 85), (2013, "00001000"), (2040, 1234)])
        save(p, [("3 TILT(提出用)", tbl), ("3 TILT(調整用)", adj), ("4 TILT DD", dd)])
        return T.read_product(p)

    def test_layers_and_guard(self):
        pr = self._prod()
        pl = T.plan_axis(pr, "傾斜")
        rows = {r["addr"]: r for r in pl["rows"]}
        self.assertEqual(rows["2013"]["value"], "*******1")                 # 調整用が初期設定に勝つ
        self.assertEqual(rows["2013"]["source"], T.LAYER_ADJUST)
        self.assertEqual(rows["2013"]["others"], [(T.LAYER_DD, "00001000")])  # 食い違いは黙って落とさない
        self.assertEqual(rows["2040"]["source"], T.LAYER_DD)                # 初期設定の値は全部入る
        self.assertNotIn("1815", rows)                                      # 提出用だけの番地は書かない
        self.assertEqual({d["addr"] for d in pl["diffs"] if d["guard"]}, {"2022"})
        self.assertIn("2020", {d["addr"] for d in pl["diffs"]})                  # 違いは見せる
        self.assertEqual(rows["2020"]["value"], "553")                           # 2020 は調整用を使う（ゆうさん 12-19）
        self.assertEqual({c["addr"] for c in pl["conflicts"]}, {"2022"})           # 2020 は赤で止めない・2001 も止めない
        self.assertFalse(pl["can_write"])                                   # 選ぶまで書かない
        self.assertEqual([b["addr"] for b in pl["blanks"]], ["1851"])       # 空欄は書かず別に出す

    def test_choose_unblocks(self):
        pr = self._prod()
        pl = T.plan_axis(pr, "傾斜", choose={"2022": "提出用"})
        self.assertTrue(pl["can_write"])
        rows = {r["addr"]: r for r in pl["rows"]}
        self.assertEqual((rows["2020"]["value"], rows["2022"]["value"]), ("553", "111"))

    def test_no_conflict_when_same(self):
        pr = self._prod(adj_2020=557)
        pl = T.plan_axis(pr, "傾斜", choose={"2022": "提出用"})
        self.assertEqual([c["addr"] for c in pl["conflicts"]], ["2022"])
        self.assertTrue(pl["can_write"])

    def test_machine_2165_mismatch_blocks(self):
        pr = self._prod(adj_2020=557)
        pl = T.plan_axis(pr, "傾斜", choose={"2022": "提出用"}, machine_2165=45)
        self.assertFalse(pl["can_write"])
        self.assertTrue(any(c.get("machine") for c in pl["conflicts"]))
        pl2 = T.plan_axis(pr, "傾斜", choose={"2022": "提出用"}, machine_2165=85)
        self.assertTrue(pl2["can_write"])


class TestMachineVoltage(unittest.TestCase):
    def test_35(self):
        from nd287_app import seiban_flow as S
        ax = {1: {"motor_id": 767, "amr": 10}, 5: {"motor_id": 40, "amr": 45}, 6: {"motor_id": 811, "amr": 85}}
        self.assertEqual(S.machine_voltage(ax)[0], "400V")

    def test_unknown_when_only_shared_values(self):
        from nd287_app import seiban_flow as S
        self.assertEqual(S.machine_voltage({1: {"motor_id": "", "amr": 45}, 2: {"motor_id": "", "amr": 85}}), ("", ""))
        self.assertEqual(S.machine_voltage({1: {"motor_id": "", "amr": 165}})[0], "200V")


if __name__ == "__main__":
    unittest.main()


class TestCautions(unittest.TestCase):
    def test_bl_brake_hv(self):
        from nd287_app import cautions as C
        cs = C.cautions_for([{"kind": "回転", "meta": {"motor": "αiS12/4000-B", "motor_det": "αiA4000BL", "voltage": "200V", "motor_no": "A06B-2238-B408#0100"}},
                             {"kind": "傾斜", "meta": {"motor": "αiF22/3000 HV-D", "motor_det": "αiA4000-D", "voltage": "400V"},
                              "name": "RTT ブレーキ付き"}])
        keys = [c["key"] for c in cs]
        self.assertEqual(keys[:2], ["bl", "brake"])            # 壊すおそれが先
        self.assertIn("hv", keys)
        self.assertIn("d", keys)
        self.assertEqual([c["key"] for c in C.cautions_for([{"kind": "回転", "meta": {"motor": "αiS12/4000-B", "motor_det": "αiA4000"}}])], ["brake?"])


class TestBrakeAndVoltage(unittest.TestCase):
    def test_brake_by_motor_no(self):
        from nd287_app import cautions as C
        self.assertTrue(C.is_brake_motor_no("A06B-2238-B408#0100"))
        self.assertFalse(C.is_brake_motor_no("A06B-2235-B100"))
        keys = [c["key"] for c in C.cautions_for([{"kind": "回転", "meta": {
            "motor": "αiS12/4000-B", "motor_det": "αiA4000BL", "motor_no": "A06B-2238-B408#0100"}}])]
        self.assertEqual(keys, ["bl", "brake"])                 # 両方の注意を出す

    def test_200v_not_on_400v_unit(self):
        from nd287_app import controllers as CT, seiban_flow as S
        cs = CT.load_controllers(str(Path(__file__).resolve().parent.parent / "マスタ" / "制御装置マスタ.csv"))
        units = {c.unit for c, _a in S.capable_controllers(cs, ["40A"], "200V", convert=True)}
        self.assertNotIn("35", units)
        self.assertNotIn("27", units)
        units4 = {c.unit for c, _a in S.capable_controllers(cs, ["40A"], "400V", convert=True)}
        self.assertIn("35", units4)


class TestCautionRules(unittest.TestCase):
    def keys(self, no, motor, det="", usage="product"):
        from nd287_app import cautions as C
        return [c["key"] for c in C.cautions_for([{"kind": "傾斜", "meta": {"motor": motor, "motor_no": no, "motor_det": det}}], usage)]

    def test_design_table(self):                      # 設計書 4章の実物の組
        self.assertEqual(self.keys("A06B-0205-B000", "αiF2/5000", "αiA1000"), [])
        self.assertEqual(self.keys("A06B-0238-B400", "αiS12/4000", "αiA1000"), ["brake"])
        self.assertEqual(self.keys("A06B-2238-B408#0100", "αiS12/4000-B", "αiA4000BL"), ["bl", "brake"])
        self.assertEqual(self.keys("A06B-2265-B108", "αiS22/4000-B", "αiA4000BL"), ["bl"])
        self.assertEqual(self.keys("A06B-3204-B400", "αiF30/4000-D", "αiA4000-D"), ["brake", "d"])
        self.assertEqual(self.keys("A06B-0372-B088", "α2/2000", "αA1000"), ["brake?"])      # 古いα: ブレーキ不明・BLにしない
        self.assertIn("brake?", self.keys("A06B-0494-B300", "Dis150/300"))                  # DDは付きにしない
        self.assertEqual(self.keys("", "SGM7P"), ["brake?"])

    def test_bl_by_number_only(self):
        self.assertIn("bl", self.keys("A06B-2235-B108#0100", "αiS8/4000-B", "αiA4000"))     # 図番の最後が8（検出器欄は BL でない＝食い違い）

    def test_temp_motor_is_gray(self):
        from nd287_app import cautions as C
        cs = C.cautions_for([{"kind": "傾斜", "meta": {"motor": "αiS12/4000-B", "motor_no": "A06B-2238-B408", "motor_det": "αiA4000BL"}}], "temp")
        self.assertEqual([c["level"] for c in cs], ["info"])


class TestCautionOverrides(unittest.TestCase):
    def test_override_text(self):
        from nd287_app import cautions as C
        d = Path(tempfile.mkdtemp()) / "モーター注意.csv"
        d.write_text("名前,題,文,説明\nbl,,直した文,x\n", encoding="utf-8-sig")
        try:
            C.load_overrides(str(d))
            cs = C.cautions_for([{"kind": "回転", "meta": {"motor": "m", "motor_no": "A06B-2265-B108", "motor_det": "αiA4000BL"}}])
            self.assertEqual(cs[0]["body"].split("\n")[0], "直した文")
        finally:
            C.OVERRIDES.clear()

    def test_drive_usage_text(self):
        from nd287_app import cautions as C
        cs = C.cautions_for([{"kind": "回転", "meta": {"motor": "m", "motor_no": "A06B-2265-B108", "motor_det": "αiA4000BL"}}], "drive")
        self.assertIn("社内の号機にはつなぎません", cs[0]["body"])


class TestCncFamily:
    def test_family(self):
        from nd287_app.tokuchu import cnc_matches as m
        assert m("30i", "35i-MB") and m("31iM", "31i-MA") and m("0i-D", "Oi-MD") and m("0i-D", "0i-MD")
        assert not m("30i", "Oi-MD") and not m("0i-D", "35i-MB")
        assert not m("30i", "")          # 号機のCNCが空 → 残さない
        assert m("", "35i-MB")           # 表が空 → 絞らない


class TestDisB0i:
    def test_0i_table_blocked_for_dis_b(self):
        from nd287_app import tokuchu as T
        assert T._is_dis_b("Dis80/400HV-B") and not T._is_dis_b("Dis60/400")
        assert T._cnc_family("0i-D") == "0" and T._cnc_family("31iM") == "30"


class TestTrailingComma:
    def test_trailing_comma_ignored(self):
        from nd287_app import tokuchu as T
        assert T.norm_model("RTT-112,") == T.norm_model("RTT-112")
        assert T.norm_model("RTT-112,JB") != T.norm_model("RTT-112")


class TestDdUnitsByModel:
    def test_rtt112_units(self):
        from nd287_app import tokuchu as T
        assert T.dd_units_for("RTT-112,JB") == ("18", "22", "23", "31")
        assert T.dd_units_for("RTT-219") is None
