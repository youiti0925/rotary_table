# -*- coding: utf-8 -*-
"""はじめてモードで、今日の形: 伝票 50015080（RTV-223,SC・αiF8/3000HV）・27号機のX軸（実機の控え 12/16 の値）・製品のモーター。
セミだけ／フル（伝票 50013490 の値）→セミ。測定条件は、表に SC の2行（SA と同じ条件）を足した写しを使う。
偽物: 機械（27号機の識別 0i・D4F1・21.0・4軸、値は控え）・表示器。実機は未確認。"""
import os
import shutil
import sys
import unittest
from PySide6 import QtWidgets
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import test_easy_nd287_day as ND                                          # noqa: E402
import test_swap_whole as W                                               # noqa: E402
from test_easy_switch import setUpModule, tearDownModule                 # noqa: E402,F401

AX, AXN = "X", "A1"
X27 = {1005: "11000001", 1006: "00000000", 1320: "-1.0", 1321: "1.0", 1420: "4000.0", 1425: "183.0", 1620: "250", 1815: "00000010",
       1820: "2", 1821: "45000", 1825: "3000", 1828: "3333", 1851: "0", 1852: "0", 2000: "00001010", 2018: "00000001",
       2020: "279", 2021: "0", 2022: "111", 2023: "8192", 2024: "69", 2084: "9", 2085: "25", 2165: "25", 2209: "01000000"}
OTHER = {2020: "289 289 319", 2165: "45 45 85", 1815: "00000000 00000000 00000000", 2000: "00000010 00001010 00011010",
         1420: "18000.0 18000.0 1000.0", 1425: "255.0 255.0 23.0", 1821: "6000 6000 5000", 2022: "-111 -111 111",
         2024: "12500 12500 69", 2084: "3 3 1", 2085: "500 500 200", 2209: "00000000 00000000 01000000"}
HEAD = ("System Version=Ver.1.10\nModel={model}\nSeiban={seiban}\nGear Rate='1/180\nAxis=R\nDirection=CCW\n"
        "Motor Number=A06B-0229-B000#0100\nMotor Model=αiF8/3000HV\nSeparate Detector=αA1000S\nServo Amp Model=\n"
        '"番号","軸","和名","英名","値","説明"\n')
SC_ROWS = [("2000", "'***0***0"), ("2020", "279"), ("2022", "-111"), ("2023", "8192"), ("2024", "12500"), ("2084", "1"), ("2085", "500"),
           ("2209", "'*0******"), ("1005", "'******10"), ("1006", "'**0*****"), ("1420", "'4000.000"), ("1425", "'183.000"),
           ("1815", "'00100000"), ("1821", "2000"), ("1820", "2"), ("1825", "3000"), ("2021", "0")]
PB_ROWS = [("1005", "'******10"), ("1006", "'**0*****"), ("1420", "'4000.000"), ("1425", "'183.000"), ("1815", "'00100010"),
           ("1821", "45000"), ("2000", "'***1***0"), ("2018", "'*******0"), ("2020", "279"), ("2022", "-111"), ("2023", "8192"),
           ("2024", "69"), ("2084", "9"), ("2085", "25"), ("2209", "'*1******")]


def prm(model, seiban, rows):
    return HEAD.format(model=model, seiban=seiban) + "".join(f'"{n}","---","","","{v}",""\n' for n, v in rows)


class Day27(ND.Day):
    locals().update({k: None for k in dir(ND.Day) if k.startswith("test_")})

    def machine(self, no):
        return self.lib.m.params[(no, AXN)]

    MACHINE_NO = "50015080"
    dgpr_back = False                                         # 27号機は 2020 が同じで2段書きにならない

    def setUp(self):
        super().setUp()
        # 2回目のプログラム送りで出る「プログラムの入れ替え」の確認（既存の窓）。試験は［入れ替える］を押した形にする
        from nd287_app import easy_machine_in_ui as _U
        pp = mock.patch.object(_U.MachineInPanel, "_confirm_overwrite", lambda self_, numbers: True)
        pp.start()
        self.addCleanup(pp.stop)
        m = self.lib.m
        m.cnc_type, m.mt_type, m.series, m.version = b"0 ", b"M ", b"D4F1", b"21.0"
        m.axes_txt, m.max_axis, m.axis_names = b"4 ", 4, [b"X", b"Y", b"Z", b"A"]
        m.cnc_id = [0x0A270027, 0x11223344, 0x55667788, 0x99AABBCC]
        allv = {1005: "11000001 11000001 11000001 11000001", 1006: "00000000 00000000 00000000 00000000", 1425: "183.0 255.0 255.0 23.0",
                2000: "00001010 00000010 00001010 00011010", 2018: "00000001 00000001 00000001 00000001"}
        txt = m.param_dat.decode("latin-1")
        extra = "".join(f"N{no:05d}Q1" + "".join(f"A{i + 1}P{v}" for i, v in enumerate(vs.split())) + "\n" for no, vs in allv.items()
                        if f"N{no:05d}Q1" not in txt)
        k = txt.rfind("%")
        m.param_dat = (txt[:k] + extra + txt[k:]).encode("latin-1")
        for no in (1005, 1006, 2000, 2018):
            m.types.setdefault(no, 68)
        for no, vs in allv.items():
            for i, v in enumerate(vs.split()):
                m.params[(no, f"A{i + 1}")] = v
        for no, v in X27.items():
            m.set_param(no, "A1", v)
        for no, vs in OTHER.items():
            for ax, v in zip(("A2", "A3", "A4"), vs.split()):
                m.set_param(no, ax, v)
        d = Path(self.settings["param_product_dir"])
        (d / "R50015080.prm").write_text(prm("RTV-223,SC", "50015080", SC_ROWS), encoding="cp932")
        (d / "R50013490.prm").write_text(prm("RTV-223,PB", "50013490", PB_ROWS), encoding="cp932")
        bd = Path(self.settings["param_basic_dir"])
        for f in list(bd.glob("F23BASIC*")):
            shutil.copy(f, bd / f.name.replace("23", "27"))
        for f in bd.glob("F27BASIC*"):                            # 本物の 27号機の BASIC（セミの値のまま）
            f.write_bytes((Path(__file__).resolve().parent / "fixtures" / "F27BASIC_real.PRM").read_bytes())
        main = self.day.main                                      # 表に SC の2行（SA と同じ条件）を足した写し
        import kinds_fixture as KF
        x2 = self.work / "kinds.xlsx"
        KF.make(x2)
        import openpyxl
        wb = openpyxl.load_workbook(x2)
        ws = wb["回転"]
        ws.append(["RTV-223,SC", "セミ・モーター", None, None, 5, 0.5, 5, 0, 4, 7, 0, 270, "試験用の行"])
        ws.append(["RTV-223,SC", "フル・スケール付き", None, None, 10, 0.5, 5, 0, 4, 7, 0, 270, "試験用の行"])
        wb.save(x2)
        main.settings["kind_conditions_xlsx"] = str(x2)
        self.settings["kind_conditions_xlsx"] = str(x2)
        main.reload_kind_table()
        main.e_model.setText("RTV-223,SC")
        main.on_model_entered()
        from nd287_app import focas_helper as H
        ks = {H.kind_key(t, lab) for t in set(m.types.values()) for lab in ("A1", "A2", "A3", "A4", "")}
        main.settings["focas_verified_kinds"] = {"31i": sorted(ks) + ["byte/none"]}

    def panel(self, **extra):
        extra["model"] = "RTV-223,SC"
        real = self.day.main.easy_machine_in_env()                # 本物の主画面が渡すもののうち、測り方・種類に関わる物
        for k in ("kind_fn", "chosen_kind_fn", "kind_table_fn", "kinds_fn", "set_kind", "model_fn", "serial_fn", "plan_fn", "now",
                  "set_mode_tilt", "kinds_of_model", "how_first", "set_model"):
            extra.setdefault(k, real[k])
        return super().panel(**extra)

    def decide(self, p, seiban="50015080", kind="セミ・モーター"):
        pages = []
        p.start()
        pages.append(p.page)
        p._how_pick("unit")
        p._main()
        pages.append(p.page)
        p.e_seiban.setText(seiban)
        p._search()
        p._main()
        pages.append(p.page)
        for _ in range(4):
            if p.page == "kind":
                cs = p._cond_state()
                self.log.append(("測り方の頁", "選べる種類", cs.get("choices"), "登録のある種類", cs.get("kinds"), "選んでいる", cs.get("chosen") or cs.get("kind")))
                p._cond_pick_kind(kind)
                self.log.append(("測り方の頁・選んだあとの条件", p._cond_state().get("div")))
                p._main()
                pages.append(p.page)
            elif p.page in ("unit",):
                break
            else:
                break
        self.log.append(("頁の順", pages, "主画面の型式", self.day.main.e_model.text()))
        ND.TestPanel.pick(self, p, "27")
        p._main()
        pages.append(p.page)
        p._read()
        self.log.append(("読み", p.rd.get("ok"), p.rd.get("error")))
        p._main()
        self.log.append(("頁", p.page, [(r.get("kind"), r.get("axis"), r.get("need"), r.get("motor"), r.get("motor_id"), r.get("pid")) for r in p.rows]))
        for k, r in enumerate(list(p.rows)):
            if not r["axis"]:
                p._apply_axis(k, AX)
        p._render()

    def one_stage(self, p, label):
        p._main()
        self.log.append((label + " 書く頁", p.page, p._job_error, sorted((it["no"], it["label"]) for it in (p.job or {}).get("items", []))))
        p._do_trial()
        self.log.append((label + " 試し", p.trial_ok, p._outcome if not p.trial_ok else ""))
        p._do_write()
        self.log.append((label + " 書いたあと", p.page, {n: self.machine(n) for n in (1005, 1815, 1821, 2000, 2018, 2020, 2022, 2024, 2084, 2085, 2209)}))
        self.estop(False)
        self.power_cycle()
        self.estop(True)

    def run_semi(self):
        p = self.panel()
        self.decide(p)
        self.one_stage(p, "セミ")
        return p

    def finish(self, p, label, kind):
        self.estop(False)
        for _ in range(3):
            if p.page != "power":
                break
            self.log.append((label + " 電源の頁から進む", p.page, p.lbl_power.text() if hasattr(p, "lbl_power") else ""))
            p._main()
        if p.page != "prog":
            p._main()
        self.log.append((label + " プログラムの頁", p.page, (p.prog_plan or {}).get("choice"), (p.prog_plan or {}).get("problems"),
                         [pr["numbers"] for pr in (p.prog_plan or {}).get("programs", [])]))
        p._prog_do_send()
        self.log.append((label + " 送った", ND.M_all_in(p), getattr(p, "_prog_error", "")))
        main = self.day.main
        main.set_measure_kind(kind)
        self.measure_save(label + "保存")

    def test_model_after_order(self):
        try:
            p = self.panel()
            self.decide(p, "50013490", kind="フル・スケール付き")
            self.log.append(("伝票 50013490 のあとの主画面の型式", self.day.main.e_model.text(), p.env["model_fn"]()))
        finally:
            for x in self.log:
                print("LOGH", str(x)[:600])

    def test_semi_only(self):
        try:
            p = self.run_semi()
            self.finish(p, "セミ", "セミ・モーター")
        finally:
            for x in self.log:
                print("LOGH", str(x)[:700])

    def test_full_then_semi(self):
        try:
            p = self.panel()
            self.decide(p, "50013490")
            self.one_stage(p, "フル")
            self.finish(p, "フル", "フル・スケール付き")
            self.estop(True)
            q = self.panel()
            self.decide(q, "50015080")
            self.one_stage(q, "セミ")
            self.finish(q, "セミ", "セミ・モーター")
        finally:
            for x in self.log:
                print("LOGH", str(x)[:700])

    def test_real_full_prm_semi(self):
        """会社の R50015080.prm がフルの値（50013490 と同じ35行相当。1013・1260・1820を含む）に作り直された日:
        はじめてモードで 50015080 のまま、セミ・モーターを選ぶと、セミの値を計算して書く。"""
        rows = PB_ROWS + [("1013", "'00000000"), ("1260", "'360.000"), ("1820", "2")]
        d = Path(self.settings["param_product_dir"])
        (d / "R50015080.prm").write_text(prm("RTV-223,SC", "50015080", rows), encoding="cp932")
        try:
            p = self.panel()
            self.decide(p, "50015080", kind="フル・スケール付き")
            self.log.append(("位置を読む検出器の選び（製品の頁）", [(o["kind"], o["full"], o["stop"]) for o in p.semi_opts], p.semi))
            p._set_semi(0, True)                                              # 「セミクロにする（社内用）」
            for _ in range(200):
                QtWidgets.QApplication.processEvents()
            self.log.append(("セミクロにするを選んだ", p.semi, [(o["stop"], o.get("basis")) for o in p.semi_opts]))
            self.one_stage(p, "セミ")
            self.finish(p, "セミ", "セミ・モーター")
        finally:
            for x in self.log:
                print("LOGH", str(x)[:700])


if __name__ == "__main__":
    unittest.main()
