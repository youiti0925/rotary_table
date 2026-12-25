"""はじめてモード（EasyModeDialog 全体）・RTV-223,SC・27号機・50015080（会社の .prm はフルの値）。
フルだけ（続けて測らない・分割＋再現性）→ 閉じる → セミ・モーターだけ、の2本を、最初の頁から保存まで。偽の機械。"""
import os
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_easy_sc27_day as D                                           # noqa: E402
import test_easy_nd287_day as ND                                          # noqa: E402
from PySide6 import QtWidgets                                             # noqa: E402
from test_easy_switch import setUpModule, tearDownModule                  # noqa: E402,F401


class DayDlg(D.Day27):
    locals().update({k: None for k in dir(D.Day27) if k.startswith("test_")})

    def setUp(self):
        super().setUp()
        from unittest import mock as _mk
        from nd287_app.easy_machine_in_ui import MachineInPanel as _MP
        _p = _mk.patch.object(_MP, "origin_pick", None, create=True)      # この画面の試験は、原点確立の既定（OFF: 1005 の ZRN=1・1815 の #5=0 で書く）で見る
        _p.start()
        self.addCleanup(_p.stop)
        import nd287_app.gui as _G
        _r = _mk.patch.object(_G, "origin_mode_of", lambda owner: "on" if getattr(owner, "origin_mode", "off") == "on" else "off")   # 土台(test_swap_whole)の「ON に固定」を外す
        _r.start()
        self.addCleanup(_r.stop)
        rows = D.PB_ROWS + [("1013", "'00000000"), ("1260", "'360.000"), ("1820", "2")]
        d = Path(self.settings["param_product_dir"])
        (d / "R50015080.prm").write_text(D.prm("RTV-223,SC", "50015080", rows), encoding="cp932")
        import kinds_fixture as KF
        x2 = self.work / "kinds_dlg.xlsx"
        KF.make(x2, extra=KF.SC_ROWS)
        bd = Path(self.settings["param_basic_dir"])               # 本物の 27号機の BASIC（セミの値のまま。2026-12-25 ゆうさんの共有）
        for f in bd.glob("F27BASIC*"):
            f.write_bytes((Path(__file__).resolve().parent / "fixtures" / "F27BASIC_real.PRM").read_bytes())
        main = self.day.main
        main.settings["kind_conditions_xlsx"] = str(x2)
        main.reload_kind_table()

    def open_dialog(self, kind):
        import test_easy_mode as TM
        from nd287_app import easy_mode, easy_flow as F
        main = self.day.main
        main._rz_client_factory = lambda st: self.day.machine
        main._rz_port_open = lambda ip, port, timeout=0.3: True
        main.e_model.setText("RTV-223,SC")
        if not os.environ.get("DLG_PLAIN_MODE"):
            main.mode_combo.setCurrentText("回転分割+再現")
        main.on_model_entered()
        dlg = easy_mode.EasyModeDialog(main, TM.FakePoller(TM.S(aut=0, emergency=1)))
        dlg._lan_run = lambda script, timeout=20: "[]"
        dlg.show()
        QtWidgets.QApplication.processEvents()
        dlg._start_flow("measure")
        dlg.ctx["params"], dlg.ctx["prog"] = "auto", "auto"
        self.F = F
        for _ in range(4):
            if F.STEPS[dlg.i]["id"] == "cond_check":
                break
            dlg._next()
            QtWidgets.QApplication.processEvents()
        dlg._choose_kind(kind)
        QtWidgets.QApplication.processEvents()
        self.log.append(("測り方の頁", F.STEPS[dlg.i]["id"], main.chosen_kind(), main.current_mode(), "次へ", dlg.b_next.isEnabled()))
        self.addCleanup(dlg.close)
        return dlg

    def run_stage(self, kind, label):
        F = None
        main = self.day.main
        dlg = self.open_dialog(kind)
        F = self.F
        pages = []
        for _ in range(4):
            dlg._next()
            QtWidgets.QApplication.processEvents()
            pages.append(F.STEPS[dlg.i]["id"])
            if pages[-1] == "machine_in":
                break
        return self.drive(dlg, kind, label, pages)

    on_power = None

    def finish(self, p, label, kind):
        if self.on_power:
            self.on_power(p)
        return super().finish(p, label, kind)

    def drive(self, dlg, kind, label, pages):
        main = self.day.main
        F = self.F
        w = dlg._wiz
        w.factory = lambda s: self.day.machine
        w.sync = True
        w.env["axis_gate_ask"] = lambda g: True
        pages.append(w.page)
        w._main()                                                         # 何で回しますか（製品のモーター）→ 伝票番号
        pages.append(w.page)
        w.e_seiban.setText("50015080")
        w._search()
        t0 = time.monotonic()
        while time.monotonic() - t0 < 20 and not w.products:
            QtWidgets.QApplication.processEvents()
            time.sleep(0.05)
        for _ in range(50):
            QtWidgets.QApplication.processEvents()
        self.log.append((label + " 伝票の頁", w.page, "検出器", w.semi, "次へ", w.b_main.isEnabled(), "種類", main.chosen_kind(), "モード", main.current_mode()))
        w._main()
        pages.append(w.page)
        for _ in range(5):
            if w.page == "kind":
                cs = w._cond_state()
                self.log.append((label + " 測り方の頁", "種類", main.chosen_kind(), "検出器", w.semi, "選んでいる", cs.get("chosen") or cs.get("kind"),
                                 "条件", (cs.get("div") or {}).get("params"), "次へ", w.b_main.isEnabled()))
                w._main()
                pages.append(w.page)
            else:
                break
        self.log.append((label + " 頁の順", pages))
        ND.TestPanel.pick(self, w, "27")
        w._main()
        pages.append(w.page)
        w._read()
        self.log.append((label + " 読み", w.rd.get("ok"), w.rd.get("error")))
        w._main()
        for k, r in enumerate(list(w.rows)):
            if not r["axis"]:
                w._apply_axis(k, D.AX)
        w._render()
        self.log.append((label + " 決まったこと", w.page, [(r.get("kind"), r.get("axis")) for r in w.rows], "種類", main.chosen_kind(), "モード", main.current_mode()))
        self.one_stage(w, label)
        self.finish(w, label, kind)
        return dlg, w

    def test_semi_only_machine_now_full(self):
        """本物の27号機の今のX軸（12-25 09:13 の控え＝フルの値）と本物の BASIC で、セミだけ。書く一覧に7件全部（2000 も）。"""
        from unittest import mock
        from nd287_app.easy_machine_in_ui import MachineInPanel
        mock.patch.object(MachineInPanel, "_confirm_overwrite", lambda *a, **k: True).start()
        self.addCleanup(mock.patch.stopall)
        for no, v in {1005: "11000010", 1815: "00000010", 1821: "45000", 2000: "00010010", 2018: "00000000", 2020: "279",
                      2022: "-111", 2024: "69", 2084: "9", 2085: "25", 2209: "01000000"}.items():
            self.lib.m.set_param(no, "A1", v)
        try:
            self.run_stage("セミ・モーター", "セミ")
            lst = [x[3] for x in self.log if x[0] == "セミ 書く頁"][0]
            self.assertEqual(sorted(n for n, _a in lst), [1005, 1815, 1821, 2000, 2024, 2084, 2085, 2209])   # 1005: 原点確立OFF（ZRN=1）
            m = [x[2] for x in self.log if x[0] == "セミ 書いたあと"][0]
            self.assertEqual((m[1005], m[1815], m[1821], m[2000], m[2018], m[2022], m[2024], m[2084], m[2085], m[2209]),
                             ("11000011", "00000000", "2000", "00000010", "00000000", "-111", "12500", "1", "500", "00000000"))
        finally:
            for x in self.log:
                print("LOGD", str(x)[:500])

    def test_semi_with_m1_left_says_one_line_and_does_not_stop(self):
        """27号機 X 軸にフルで入れた別置の口(M1=1: 1905#6=1・1936=0)が残ったまま、セミへ替える: 電源の頁に1行、読み戻しの頁にも1行。止めない。"""
        from unittest import mock
        from PySide6 import QtWidgets as QW
        from nd287_app.easy_machine_in_ui import MachineInPanel
        mock.patch.object(MachineInPanel, "_confirm_overwrite", lambda *a, **k: True).start()
        self.addCleanup(mock.patch.stopall)
        m = self.lib.m
        m.types[1905], m.types[1936] = m.types[1815], m.types[1821]                      # 本物の BASIC にある番号（偽の機械の表に足す）
        m.param_dat = m.param_dat.replace(b"\n%", b"\nN01905Q1A1P00000000A2P00000000A3P00000000A4P00000000 \n"
                                          b"N01936Q1A1P0A2P0A3P0A4P0 \n%", 1) if b"N01905" not in m.param_dat else m.param_dat
        for a in ("A1", "A2", "A3", "A4", "A5", "A6"):
            m.params.setdefault((1905, a), "00000000")
            m.params.setdefault((1936, a), "0")
        for no, v in {1005: "11000010", 1815: "00000010", 1821: "45000", 2000: "00010010", 2018: "00000000", 2020: "279",
                      2022: "-111", 2024: "69", 2084: "9", 2085: "25", 2209: "01000000", 1905: "01000000", 1936: "0"}.items():
            m.set_param(no, "A1", v)

        def texts(w):
            return [x.text() for x in w.findChildren(QW.QLabel)]
        seen = {}

        def hook(p):
            seen["page"] = p.page
            seen["before"] = texts(p)
            from nd287_app import fssb as FS
            seen["dbg"] = (bool(p.job.get("newtext")), p.job.get("axes"), FS.style(FS.raw_of(p.job)), p._m1_leftover(), p.job.get("backup_folder"))
            self.estop(False)
            p._main()                                         # 電源を入れ直したあとの読み戻し
            for _ in range(60):
                QW.QApplication.processEvents()
                time.sleep(0.05)
                if p._checked is not None:
                    break
            seen["ck"] = p._checked
            seen["after"] = texts(p)
            seen["enabled"] = p.b_main.isEnabled()
            self.estop(True)
        self.on_power = hook
        try:
            dlg, w = self.run_stage("セミ・モーター", "セミ")
            self.assertEqual(seen["page"], "power")
            self.assertTrue(any("M1 を 0 にして" in t and "X軸" in t for t in seen["before"]), (seen["before"], seen["dbg"]))
            ck = seen["ck"]
            self.assertTrue(ck and ck["ok"] and ck["all_ok"], ck)
            self.assertTrue(any(r.get("m1") == "X" for r in ck["rows"]))
            self.assertTrue(any("M1 を 0 にして" in t for t in seen["after"]), seen["after"])
            self.assertTrue(seen["enabled"])                  # 止めない
        finally:
            for x in self.log:
                print("LOGD", str(x)[:300])

    def test_own_ds0300_on_x_does_not_stop_program_send_and_no_origin_page(self):
        """フル→続けてセミの書く道: 1815 を書いて X 軸に DS0300 が出ても、「原点の決め直しが要ります」と言わず、原点の頁も出さず、プログラムは送れる。"""
        from unittest import mock
        from nd287_app.easy_machine_in_ui import MachineInPanel
        mock.patch.object(MachineInPanel, "_confirm_overwrite", lambda *a, **k: True).start()
        self.addCleanup(mock.patch.stopall)
        for no, v in {1005: "11000010", 1815: "00010010", 1821: "45000", 2000: "00010010", 2018: "00000000", 2020: "279",
                      2022: "-111", 2024: "69", 2084: "9", 2085: "25", 2209: "01000000"}.items():
            self.lib.m.set_param(no, "A1", v)
        orig_trial = MachineInPanel._do_trial

        def trial_then_alarm(w):                      # 本物は、同じ値を書く試しでは出ず、値が変わる本番の書込で出る
            orig_trial(w)
            self.lib.sc["write_alarms"] = {1815: [[300, 10, 1, "APC ALARM: NEED REF RETURN"]]}
        mock.patch.object(MachineInPanel, "_do_trial", trial_then_alarm).start()
        seen = {}
        self.on_power = lambda p: self.lib.m.alarms.append((300, 10, 1, "APC ALARM: NEED REF RETURN"))    # 電源を入れ直したあとも、X 軸の DS0300 が出たまま
        orig = MachineInPanel._page_write

        def spy(w):
            orig(w)
            from PySide6 import QtWidgets as QW
            seen["write"] = [x.text() for x in w.findChildren(QW.QLabel)]
        mock.patch.object(MachineInPanel, "_page_write", spy).start()
        try:
            dlg, w = self.run_stage("セミ・モーター", "セミ")
            self.assertFalse(any("が要ります" in t and "原点" in t for t in seen["write"]), seen["write"])
            self.assertTrue(any("決め直さなくて構いません" in t for t in seen["write"]), seen["write"])
            self.assertEqual(tuple(w._own_apc), ("DS0300@1",))                       # この書込で出た X 軸の DS0300（プログラムを送る時も止めない）
            self.assertFalse(dlg.ctx.get("ref_needed"))
            sent = [x for x in self.log if x[0] == "セミ 送った"]
            self.assertTrue(sent, self.log)
            self.assertTrue(any(p.endswith("O7900") for p in self.lib.m.programs), list(self.lib.m.programs))
        finally:
            for x in self.log:
                print("LOGD", str(x)[:300])

    def test_origin_on_keeps_product_1005_and_asks_for_origin_return(self):
        """原点確立 ON: 1005 は製品の値のまま（ZRN=0 で機械も同じなら書かない）、書いたあとは原点復帰の道へ進む。"""
        from unittest import mock
        from nd287_app.easy_machine_in_ui import MachineInPanel
        mock.patch.object(MachineInPanel, "_confirm_overwrite", lambda *a, **k: True).start()
        mock.patch.object(MachineInPanel, "origin_pick", "on", create=True).start()
        self.addCleanup(mock.patch.stopall)
        for no, v in {1005: "11000010", 1815: "00010010", 1821: "45000", 2000: "00010010", 2018: "00000000", 2020: "279",
                      2022: "-111", 2024: "69", 2084: "9", 2085: "25", 2209: "01000000"}.items():
            self.lib.m.set_param(no, "A1", v)
        try:
            dlg, w = self.run_stage("セミ・モーター", "セミ")
            lst = [x[3] for x in self.log if x[0] == "セミ 書く頁"][0]
            self.assertNotIn(1005, [n for n, _a in lst])
            self.assertTrue(w.ref_axes, "ON のときは原点復帰の頁へ進む")
            m = [x[2] for x in self.log if x[0] == "セミ 書いたあと"][0]
            self.assertEqual(m[1005], "11000010")
        finally:
            for x in self.log:
                print("LOGD", str(x)[:300])

    def test_semi_without_m1_has_no_line(self):
        from unittest import mock
        from PySide6 import QtWidgets as QW
        from nd287_app.easy_machine_in_ui import MachineInPanel
        mock.patch.object(MachineInPanel, "_confirm_overwrite", lambda *a, **k: True).start()
        self.addCleanup(mock.patch.stopall)
        for no, v in {1815: "00000010", 1821: "45000", 2000: "00010010", 2024: "69", 2084: "9", 2085: "25", 2209: "01000000"}.items():
            self.lib.m.set_param(no, "A1", v)
        dlg, w = self.run_stage("セミ・モーター", "セミ")
        self.assertFalse(any("M1 を 0 にして" in x.text() for x in w.findChildren(QW.QLabel)))

    def test_once_second_stage_skips(self):
        """フルのあと続けてセミ（今回だけ・切替の用意が無い道）: 2回目は 何で回すか・伝票番号・種類 を聞き直さず号機の頁から。
        セミの書く7件・分割＋再現性まで通す。"""
        from unittest import mock
        from nd287_app.easy_machine_in_ui import MachineInPanel
        mock.patch.object(MachineInPanel, "_confirm_overwrite", lambda *a, **k: True).start()
        self.addCleanup(mock.patch.stopall)
        main = self.day.main
        try:
            dlg = self.open_dialog("フル・スケール付き")
            dlg._rz_once_pick("セミ・モーター")
            pages = []
            for _ in range(6):
                dlg._next()
                QtWidgets.QApplication.processEvents()
                pages.append(self.F.STEPS[dlg.i]["id"])
                if pages[-1] == "machine_in":
                    break
            _d, w = self.drive(dlg, "フル・スケール付き", "フル", pages)
            self.estop(True)
            w.finished.emit(1)
            QtWidgets.QApplication.processEvents()
            dlg._rz_switch = lambda *a, **k: None          # 切替の用意が無い道
            dlg._rz_advance()
            QtWidgets.QApplication.processEvents()
            w2 = dlg._wiz
            self.assertIsNot(w2, w)
            w2.factory = lambda s: self.day.machine
            t0 = time.monotonic()
            while time.monotonic() - t0 < 10 and w2.page in ("how", "order", "kind") :
                QtWidgets.QApplication.processEvents()
                time.sleep(0.05)
            self.log.append(("2回目 最初の頁", w2.page, "検出器", w2.semi, "種類", main.chosen_kind()))
            self.assertEqual(w2.page, "unit", "2回目に 何で回すか・伝票番号・種類 を聞き直した")
            self.assertEqual(w2.semi, [True])
            w2.sync = True
            w2.env["axis_gate_ask"] = lambda g: True
            ND.TestPanel.pick(self, w2, "27")
            w2._main()
            w2._read()
            w2._main()
            for k, r in enumerate(list(w2.rows)):
                if not r["axis"]:
                    w2._apply_axis(k, D.AX)
            w2._render()
            self.one_stage(w2, "セミ2回目")
            self.finish(w2, "セミ2回目", "セミ・モーター")
            lst = [x[3] for x in self.log if x[0] == "セミ2回目 書く頁"][0]
            self.assertEqual(sorted(n for n, _a in lst), [1815, 1821, 2000, 2024, 2084, 2085, 2209])
        finally:
            for x in self.log:
                print("LOGD", str(x)[:400])

    def test_real_state_with_alarms(self):
        """27号機と同じ状態: X軸はフルの値が入り済み・SW0100/DS0300/DS0306・非常停止。最初の頁から順に押して、止まる所を見る。"""
        from unittest import mock
        from nd287_app.easy_machine_in_ui import MachineInPanel
        mock.patch.object(MachineInPanel, "_confirm_overwrite", lambda *a, **k: True).start()
        self.addCleanup(mock.patch.stopall)
        for no, v in {1005: "11000010", 1815: "00000010", 1821: "45000", 2000: "00010010", 2018: "00000000", 2020: "279",
                      2022: "-111", 2024: "69", 2084: "9", 2085: "25", 2209: "01000000"}.items():
            self.lib.m.set_param(no, "A1", v)
        self.lib.m.alarms = [(100, 0, 0, "PARAMETER WRITE ENABLE"), (300, 10, 1, "APC ALARM: NEED REF RETURN"),
                             (306, 10, 1, "APC ALARM: BATTERY VOLTAGE 0")]
        kind = os.environ.get("DLG_KIND", "フル・スケール付き")
        if os.environ.get("DLG_UNKNOWN_UNIT"):                     # 台帳・マスタに当てはまらない機械（号機は「分からない」）
            self.lib.m.version = b"99.0"
            self.lib.m.cnc_id = [0x1, 0x2, 0x3, 0x4]
        try:
            _d, w = self.run_stage(kind, "実状態")
            self.log.append(("実状態 最後の頁の文", w.page, w.lbl_title.text(), w.lbl_text.text()[:200], getattr(w, "lbl_prog", None) and w.lbl_prog.text()[:300],
                             [b.text() for b in (w.b_main, w.b_prev)], w.b_main.isEnabled(),
                             [l.text()[:160] for l in w.findChildren(QtWidgets.QLabel) if l.isVisible() and ("アラーム" in l.text() or "書けません" in l.text() or "送れません" in l.text())]))
        except Exception as e:
            import traceback
            self.log.append(("止まった", repr(e)[:300], traceback.format_exc()[-600:]))
        finally:
            for x in self.log:
                print("LOGD", str(x)[:700])

    def _poll_until(self, w, cond, secs=15):
        w.sync = False                                    # 本物の画面と同じ: 裏で読む
        t0 = time.monotonic()
        while time.monotonic() - t0 < secs and not cond():
            w._phase = (w._phase // 12 + 1) * 12 + 1 if w.page == "write" else (w._phase // 12 + 1) * 12 - 1      # _tick が先に +1 する
            w._tick()
            for _ in range(10):
                QtWidgets.QApplication.processEvents()
                time.sleep(0.03)
        return cond()

    def test_alarm_cleared_is_noticed_without_going_back(self):
        """アラーム（DS0300・DS0306）が消えたら、「ひとつ前」「次へ」を押さなくても、同じ頁のまま送る・書くが進められる。"""
        from unittest import mock
        from nd287_app.easy_machine_in_ui import MachineInPanel
        mock.patch.object(MachineInPanel, "_confirm_overwrite", lambda *a, **k: True).start()
        self.addCleanup(mock.patch.stopall)
        for no, v in {1005: "11000011", 1815: "00000010", 1821: "45000", 2000: "00010010", 2018: "00000000", 2020: "279",
                      2022: "-111", 2024: "69", 2084: "9", 2085: "25", 2209: "01000000"}.items():
            self.lib.m.set_param(no, "A1", v)       # 1005 は ZRN=1（原点確立しない＝OFF の値）。製品の ZRN=0 のままだと、OFF では 1005 を書く
        al = [(100, 0, 0, "PARAMETER WRITE ENABLE"), (300, 10, 1, "APC ALARM: NEED REF RETURN"), (306, 10, 1, "APC ALARM: BATTERY VOLTAGE 0")]
        # フルだけ: 書くものが無く、プログラムの頁で止まる
        self.lib.m.alarms = list(al)
        _d, w = self.run_stage("フル・スケール付き", "フル")
        self.assertEqual(w.page, "prog")
        self.assertFalse(w.b_main.isEnabled())
        self.lib.m.alarms = [al[0]]
        ok = self._poll_until(w, lambda: w.b_main.isEnabled())
        self.assertTrue(ok, "アラームが消えても「送る」が押せるようにならない")
        w.sync = True
        w.env["axis_gate_ask"] = lambda g: True
        w._prog_do_send()
        self.assertTrue(ND.M_all_in(w))

    def test_registered_repeat_is_chosen_first(self):
        """測り方の登録に再現（4か所×7回）があるのに、画面が分割のままだと「分割だけ」で始まっていた。最初から「分割＋再現」。"""
        from unittest import mock
        from nd287_app.easy_machine_in_ui import MachineInPanel
        mock.patch.object(MachineInPanel, "_confirm_overwrite", lambda *a, **k: True).start()
        self.addCleanup(mock.patch.stopall)
        os.environ["DLG_PLAIN_MODE"] = "1"
        self.addCleanup(os.environ.pop, "DLG_PLAIN_MODE", None)
        try:
            for kind, label in (("フル・スケール付き", "フル"), ("セミ・モーター", "セミ")):
                self.estop(True)
                self.run_stage(kind, label)
                self.assertEqual([x[2] for x in self.log if x[0] == label + " プログラムの頁"][0], "one", label)
                self.assertEqual([x[4] for x in self.log if x[0] == label + " プログラムの頁"][0], [[7900, 7910]], label)
        finally:
            for x in self.log:
                print("LOGD", str(x)[:300])

    def test_full_then_semi_dialog(self):
        from unittest import mock
        from nd287_app.easy_machine_in_ui import MachineInPanel
        mock.patch.object(MachineInPanel, "_confirm_overwrite", lambda *a, **k: True).start()
        self.addCleanup(mock.patch.stopall)
        try:
            self.run_stage("フル・スケール付き", "フル")
            self.estop(True)
            self.run_stage("セミ・モーター", "セミ")
            after = {x[0]: x[2] for x in self.log if len(x) > 2 and x[0].endswith("書いたあと")}
            f, m = after["フル 書いたあと"], after["セミ 書いたあと"]
            self.assertEqual((f[1815], f[1821], f[2024], f[2084]), ("00000010", "45000", "69", "9"), "フルの回にセミの値が入った")
            self.assertEqual((m[1815], m[1821], m[2024], m[2084]), ("00000000", "2000", "12500", "1"), "セミの回にフルの値のまま")
            progs = {x[0]: x[4] for x in self.log if len(x) > 4 and x[0].endswith("プログラムの頁")}
            self.assertEqual(progs, {"フル プログラムの頁": [[7900, 7910]], "セミ プログラムの頁": [[7900, 7910]]})
        finally:
            for x in self.log:
                print("LOGD", str(x)[:600])

    # ---- 原点OFF: フルで 1815 を書いて出た X 軸の DS0300 が残っても、続けてセミの「書く」へ進める。止めるのは狭く4つ ----
    def _full_then_semi(self, *, origin="off", forget=False, other_axis=False, alarm_before=False):
        from unittest import mock
        from nd287_app import focas_ops
        from nd287_app.easy_machine_in_ui import MachineInPanel
        mock.patch.object(MachineInPanel, "_confirm_overwrite", lambda *a, **k: True).start()
        mock.patch.object(MachineInPanel, "origin_pick", origin, create=True).start()
        self.addCleanup(mock.patch.stopall)
        focas_ops.OWN_APC.clear()
        self.addCleanup(focas_ops.OWN_APC.clear)
        for no, v in {1005: "11000011", 1815: "00010010", 1821: "2000", 2000: "00000010", 2018: "00000000", 2020: "279",
                      2022: "-111", 2024: "12500", 2084: "1", 2085: "500", 2209: "00000000"}.items():
            self.lib.m.set_param(no, "A1", v)
        orig_trial = MachineInPanel._do_trial

        def trial_then_alarm(w):                      # 本物は、同じ値を書く試しでは出ず、値が変わる本番の書込で出る
            orig_trial(w)
            self.lib.sc["write_alarms"] = {1815: [[300, 10, 1, "APC ALARM: NEED REF RETURN"]]}
        mock.patch.object(MachineInPanel, "_do_trial", trial_then_alarm).start()
        axis = 2 if other_axis else 1
        apc = (300, 10, axis, "APC ALARM: NEED REF RETURN")
        if alarm_before:
            self.lib.m.alarms.append(apc)
        self.on_power = lambda p: (self.lib.m.alarms.append(apc) if apc not in self.lib.m.alarms else None)
        try:
            self.run_stage("フル・スケール付き", "フル")
            if forget:
                focas_ops.OWN_APC.clear()
            self.estop(True)
            self.on_power = None
            self.run_stage("セミ・モーター", "セミ")
        finally:
            for x in self.log:
                print("LOGD", str(x)[:300])
        return self.lib.m.params.get((1815, "A1"))

    def test_origin_off_semi_write_goes_on_with_own_ds0300_left(self):
        self.assertEqual(self._full_then_semi(), "00000000")                  # セミの値まで書けた（送る・保存まで通る）
        sent = [x for x in self.log if x[0] == "セミ 送った"]
        self.assertTrue(sent, self.log)

    def test_origin_on_stops_at_semi_write_with_ds0300(self):
        self.assertNotEqual(self._full_then_semi(origin="on"), "00100000")       # ON: セミの値(#5=1)は書かれない

    def test_other_axis_ds0300_still_stops(self):
        self.assertNotEqual(self._full_then_semi(other_axis=True), "00000000")

    def test_forgotten_own_ds0300_still_stops(self):
        self.assertNotEqual(self._full_then_semi(forget=True), "00000000")

    def test_ds0300_before_this_apps_write_still_stops(self):
        self.assertNotEqual(self._full_then_semi(alarm_before=True), "00000000")


if __name__ == "__main__":
    unittest.main()
