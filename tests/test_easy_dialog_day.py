# -*- coding: utf-8 -*-
"""明日の形を、はじめてモードの窓全体（EasyModeDialog＋本物の主画面＋本物の専用画面）で、最初から両方の保存まで1回で通す（2026-12-24）。

RTV-223,SA・伝票 50015179（製品 αiS8/4000・80A・2020=285）／23号機 A軸（80A・2020=288）。登録: フル10°・セミ5°・ウォーム0.5°×5°・再現4か所×7回、
測る予定は フル「両方」→ セミ「両方」。表示器は偽物（DummyDevice）・機械は偽物（23号機のくせ）・機械の運転は偽の読み（Poller）で動かす。実機は未確認。
"""
import os
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import openpyxl                                                          # noqa: E402
import test_easy_nd287_day as ND                                         # noqa: E402
from test_easy_nd287_day import setUpModule, tearDownModule              # noqa: E402,F401
from nd287_app import easy_flow, easy_mode, kind_conditions as K, themes   # noqa: E402

W = ND.W
MODEL, SEIBAN = "RTV-223,SA", "50015179"
ROOT = Path(__file__).resolve().parent.parent


def make_table(path):
    shutil.copy(ROOT / "マスタ" / "測定条件_種類別.xlsx", path)
    wb = openpyxl.load_workbook(path)
    ws = wb["回転"]
    hdr = [c.value for c in ws[1]]

    def row(**kw):
        ws.append([kw.get(h) for h in hdr])
    common = dict(型式=MODEL, ウォーム刻み=0.5, ウォーム範囲=5, ウォーム開始=0, ブロック数=4, 回数=7, 再現開始=0, 再現終了=270, 傾きH=3, 傾きW=5)
    row(測定の種類="セミ・モーター", ホイール刻み=5, **common)
    row(測定の種類="フル・スケール付き", スケール名="スケール付き", ホイール刻み=10, **common)
    wb["測る予定"].append([MODEL, "回転", "両方", "両方", "セミ・モーター", None])
    wb.save(path)


class Poller:
    machine = None                                   # 偽の機械。非常停止は機械の今の値を読む（上の帯と頁の操作を食い違わせない）

    def __init__(self):
        self.set()

    def set(self, **k):
        v = {"aut": 1, "run": 0, "emergency": 1, "alarm": 0}
        v.update(k)
        self.st = easy_flow.machine_state({"values": v}, [], online=True)

    def state(self):
        st = dict(self.st)
        if self.machine is not None:
            st["emergency"] = self.machine.status["emergency"]
        return st

    def pause(self): pass
    def resume(self): pass
    def stop(self): pass


class DayDialog(ND.Day):
    locals().update({k: None for k in dir(ND.Day) if k.startswith("test_")})
    steps = []

    def pump(self, n=10):
        for _ in range(n):
            self.app.processEvents()
            W.time.sleep(0.02)
        self.check_chips()

    def check_chips(self):
        """上の帯の札が、字より狭く詰められて切れていないこと（字7。2026-12-26）。"""
        d = getattr(self, "d", None)
        if d is None or not d.isVisible():
            return
        for h, v in getattr(d, "_chip_pairs", None) or []:
            for w in (h, v):
                if w.isVisible():
                    self.assertGreaterEqual(w.width(), w.sizeHint().width() - 1, (w.text(), w.width(), w.sizeHint().width()))

    def sid(self):
        return easy_flow.STEPS[self.d.i]["id"]

    def setUp(self):
        super().setUp()
        self.app = W.QtWidgets.QApplication.instance()
        themes.apply_theme(self.app, themes.DEFAULT_THEME)
        themes.apply_font(self.app, 7)
        tbl = self.work / "kinds.xlsx"
        make_table(tbl)
        mw = self.mw = self.day.main
        mw._carto_run = None                                              # 明日は表示器（CARTO の窓は開かない）
        mw.settings["kind_conditions_xlsx"] = str(tbl)
        mw.kind_table = K.load(str(tbl))
        txt = (ND.full_product().replace("RTV-510,WA", MODEL).replace("50014984", SEIBAN).replace('"2020","A5","","","299"', '"2020","A5","","","285"')
               .replace("Motor Model=αiS8/4000-B", "Motor Model=αiS8/4000").replace("A06B-2215-B000", "A06B-2215-B100"))
        (Path(self.settings["param_product_dir"]) / f"R{SEIBAN}.prm").write_text(txt, encoding="cp932")
        for k in ("focas_backup_dir", "focas_registry_csv"):
            mw.settings[k] = self.settings[k]
        for q in [mock.patch.object(W.QtWidgets.QMessageBox, n, lambda *a, **k: W.QtWidgets.QMessageBox.Yes)
                  for n in ("question", "warning", "information", "critical")]:
            q.start()
            self.addCleanup(q.stop)
        self.lib.m.programs[ND.FOLDER + "O0100"] = self.o0100 = (b"O0100 (OTHER)\nM30\n%", "OTHER")       # 機械にもとからある別の O0100
        self.pol = Poller()
        self.pol.machine = self.lib.m
        self.d = easy_mode.EasyModeDialog(mw, self.pol)
        self.addCleanup(self.d.close)
        self.d.show()
        self.d.resize(1280, 672)
        self.pump()
        self.shots = []

    def where(self):
        p = self.d._wiz
        self.steps.append((self.sid(), getattr(p, "page", None)))
        return self.steps[-1]

    # ---- 専用の画面（機械に入れる）を、人の代わりに押す
    def panel_ready(self, p):
        if getattr(p, "_day_ready", False):
            return
        p._day_ready = True
        p.sync = True
        p.factory = lambda s: self.day.machine
        p.port_open = lambda ip, port, timeout=0.3: True
        p.env["lan_run"] = lambda script, timeout=20: "[]"
        p.env["backup_root"] = self.work / "控え"
        p.env["axis_gate_ask"] = lambda g: True

    def power_and_check(self, p):
        """書いたあと: 電源を入れ直して（非常停止ははずす→入れ直す→また押す）、読み戻す。"""
        self.estop(False)
        self.power_cycle()
        self.estop(True)

    def drive_panel(self, stop=None):
        p = self.d._wiz
        self.panel_ready(p)
        for _ in range(80):
            if self.d._wiz is not p:
                return True
            pg = p.page
            if stop is not None and pg == stop:
                return False
                return False
            self.log.append(("panel", pg))
            if pg == "how":
                p._main()
            elif pg == "order":
                if not p.products:
                    p.e_seiban.setText(SEIBAN)
                    p._search()
                p._main()
            elif pg in ("kind", "motor"):
                p._main()
            elif pg == "unit":
                W.TestPanel.pick(self, p, "23") if hasattr(W, "TestPanel") else ND.TestPanel.pick(self, p, "23")
                p._main()
            elif pg == "connect":
                if p.rd and p.rd.get("ok") and p._rd_unit == p.unit:
                    p._main()
                else:
                    p._read()
            elif pg == "decide":
                for k, r in enumerate(list(p.rows)):
                    if not r["axis"]:
                        p._apply_axis(k, ND.AX)
                p._render()
                p._main()
            elif pg == "switch":
                self.estop(True)
                p._main()
            elif pg == "write":
                self.estop(True)
                p._do_trial()
                self.assertTrue(p.trial_ok, p._outcome)
                p._do_write()
                self.assertEqual(p.page, "power", p._outcome)
            elif pg == "power":
                if (p.job or {}).get("stage1"):
                    self.power_and_check(p)
                    p._main()                                              # 機械を読み直して2回目へ
                elif p._checked is None:
                    self.power_and_check(p)
                    p._main()                                              # 読み戻し
                    self.assertTrue(p._checked["all_ok"], p._checked)
                else:
                    p._main()
            elif pg == "prog":
                self.estop(False)                                           # プログラムは、非常停止をもどして送る
                if not p.prog_sent and not getattr(p, "_day_sent", False):
                    p._day_sent = True
                    if getattr(p, "switch", None) is None or p.prog_plan.get("programs"):
                        p._confirm_overwrite = lambda nums: self.overwrites.append(list(nums)) or True   # 人が［入れ替える］を選んだ（前にアプリが作った物だけ）
                        p._prog_do_send()
                    if "非常停止です" in " ".join(l.text() for l in p.findChildren(W.QtWidgets.QLabel) if l.isVisibleTo(p)):
                        p._prog_reread()                                    # 非常停止をもどしたあと、［もう一度確かめる］
                        p._prog_do_send()
                    self.log.append(("prog", p.prog_results and {k: (v.get("written"), v.get("skip_reason"), v.get("note")) for k, v in p.prog_results.items()}, p._prog_error))
                p._main()
            else:
                self.fail(f"知らない頁 {pg}")
            self.pump(3)
        self.fail("専用の画面が終わりません " + str(self.log[-3:]) + str([x for x in self.log if x[0] == "prog"]) + " | ".join(l.text() for l in p.findChildren(W.QtWidgets.QLabel) if l.text() and l.isVisibleTo(p))[:1500])

    def fields(self):
        mw = self.mw
        mw.e_machine.setText(SEIBAN)
        mw.e_operator.setText("試験")
        mw.e_temp.setText("20")
        mw._suffix_confirmed = True

    def measure_now(self):
        mw = self.mw
        n = 0
        while mw.seq is not None and not mw.seq.done() and n < 6000:
            mw.take_manual()
            n += 1
        self.assertTrue(mw.seq is not None and mw.seq.done(), n)
        view = getattr(self.d, "v_measure", None)          # 取り終わった直後の測定の頁: 「値を待っています」に戻らない
        if view is not None:
            view.refresh(mw, mw.easy_ctx())
            self.assertIn(f"{len(mw.seq)} ／ {len(mw.seq)} 点", view.lbl_count.text())
            self.assertEqual(view.lbl_remain.text(), "全部入りました")

    def go_next(self):
        self.d._next()
        self.pump()

    def run_one(self, label):
        """いまの流れから、測って保存するところまで。機械の読み（偽の運転）で、起動2回は自動で進む。"""
        d = self.d
        for _ in range(60):
            sid = self.sid()
            self.log.append(("step", sid))
            if sid == "machine_in":
                self.drive_panel()
                self.pump()
            elif sid == "fields":
                self.fields()
                self.go_next()
            elif sid == "start1":
                self.assertTrue(d._hctx().get("capturing"), "取込が始まっていません")
                self.pol.set(run=3)
                d._tick()
                self.pol.set(run=0)
                d._tick()
                self.pump(5)
                self.assertEqual(self.sid(), "counter0", "起動1回目で自動で進みません")
            elif sid == "start2":
                self.pol.set(run=0)
                d._tick()
                self.pol.set(run=3)
                d._tick()
                self.pump(5)
                self.assertEqual(self.sid(), "measuring", "起動2回目で自動で進みません")
            elif sid == "measuring":
                self.measure_now()
                self.pol.set(run=0)
                d._tick()
                self.pump()
                if self.sid() == "measuring":
                    self.go_next()
            elif sid == "result" and not getattr(self, "_saved_" + label, False):
                setattr(self, "_saved_" + label, True)
                self.save_here(label)
                return
            else:
                self.go_next()
        self.fail("保存まで来ません " + str(self.log[-10:]))

    def save_here(self, label):
        d, mw = self.d, self.mw
        d._save()
        self.pump()
        import glob
        files = sorted(os.path.basename(f) for f in glob.glob(str(Path(mw.settings["save_root"]) / "**" / "*.csv"), recursive=True))
        self.log.append((label, files, mw.chosen_kind(), self.sid()))

    def test_whole_day(self):
        self.log = []
        self.overwrites = []
        d, mw = self.d, self.mw
        d._start_flow("measure")
        self.pump()
        mw.e_model.setText(MODEL)
        mw.on_model_entered()
        self.assertEqual(mw.chosen_kind(), "セミ・モーター")                  # 登録が自動で入る（初めは、登録のある種類）
        self.run_one("フル")
        self.go_next()
        self.log.append(("保存のあと", self.sid(), self.d.lbl_title.text()))
        self.run_one("セミ")
        for x in self.log:
            print("LOG", x)
        print("OVERWRITES", self.overwrites)
        self.assertEqual(self.lib.m.programs.get(ND.FOLDER + "O0100"), self.o0100)    # 機械の O0100 はそのまま
        for nums in self.overwrites:                                       # 入れ替えを聞かれたのは、アプリが前に作った7900番台だけ（O0100などには触れない）
            self.assertTrue(all(7900 <= n < 7920 for n in nums), nums)


if __name__ == "__main__":
    unittest.main()
