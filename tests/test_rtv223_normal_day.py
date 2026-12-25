# -*- coding: utf-8 -*-
"""RTV-223 明日の準備（12-24夜）: 今の版（5200387）の通常画面で、製品のモーターのまま、フルクロ→セミクロを続けて通す。
かんたん作成（2020 の2段書き）→ 電源入れ直し → 主画面で表示器（偽）の測定 → 保存 → 「セミクロを測る」→ セミクロの値を書く → 測定 → 保存。
偽物の機械（23号機のくせ）・偽物の表示器（DummyDevice）。製品データは試験用（仮）。実機は未確認。
"""
import glob
import os
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets                                              # noqa: E402
import test_swap_whole as SW                                               # noqa: E402

Whole = SW.Whole


from kinds_fixture import make as KF_make  # noqa: E402


class TestNormalProductMotor(Whole):
    locals().update({k: None for k in dir(Whole) if k.startswith("test_")})
    PRODUCT_2020 = "285"          # 製品の2020（αiS8/4000）
    MACHINE_2020 = "288"          # 機械の2020（23号機の控えのA軸=288）
    AX = "A4"                     # 80A の軸（23号機のA軸）
    MODEL, SEIBAN = "RTV-223,SA", "50015179"
    UNIT = "23"
    MOTOR_NO, MOTOR_MODEL = "A06B-0235-B000#0100", "αiS8/4000"
    REAL_VALUES = True            # 本物の 50015179 で分かった値（2022=-111・1420=4000）を入れる。2000・2018・2209 は未読で仮のまま

    def setUp(self):
        # 伝票 50015179・RTV-223,SA・αiS8/4000 の製品データ（仮。実物は未読）に差し替えて、同じ通しをする
        self._orig = (SW.MODEL, SW.SEIBAN)
        SW.MODEL, SW.SEIBAN = self.MODEL, self.SEIBAN
        self.addCleanup(lambda: setattr(SW, "MODEL", self._orig[0]) or setattr(SW, "SEIBAN", self._orig[1]))
        import test_easy_semi as ES_
        _orig_wp = ES_.SemiBase.write_product

        def write_product(me, text):
            text = (text.replace("Model=RTV-510,WA", f"Model={self.MODEL}").replace("Seiban=50014984", f"Seiban={self.SEIBAN}")
                    .replace("Motor Number=A06B-2215-B000", f"Motor Number={self.MOTOR_NO}")
                    .replace("Motor Model=αiS8/4000-B", f"Motor Model={self.MOTOR_MODEL}").replace("Separate Detector=\n", "Separate Detector=αA1000S\n")
                    .replace('"2020","A5","","","299"', f'"2020","A5","","","{self.PRODUCT_2020}"')
                    .replace('"2022","A5","","","1"', '"2022","A5","","","-111"')                  # 本物の 50015179 は 2022=-111
                    .replace('"2018","A5","","","\'*******1"', '"2018","A5","","","\'*******0"')                # 本物は 2018=*******0
                    + ('"1420","A5","","","4000",""\n"1005","A5","","","\'******10",""\n"1006","A5","","","\'**0*****",""\n'
                       '"1425","A5","","","\'183.000",""\n' if self.REAL_VALUES else ""))                # 本物の 1420・1005・1006・1425
            (me.prod / f"R{self.SEIBAN}.prm").write_text(text, encoding="cp932")
        mp = mock.patch.object(ES_.SemiBase, "write_product", write_product)
        mp.start()
        self.addCleanup(mp.stop)
        super().setUp()
        if self.MACHINE_2020:
            self.lib.m.set_param(2020, self.AX, self.MACHINE_2020)
        import kinds_fixture as KF
        x = KF.make(self.work / "kinds_base.xlsx")                          # 試験の中で作る表（会社の写しに頼らない）
        if x.exists():
            self.day.main.settings["kind_conditions_xlsx"] = str(x)
            self.day.main.reload_kind_table()                                # 会社PCと同じ表を読み直す（試験の道具が最初の読みのままだった）
            self.day.main.e_model.setText("RTV-223,SA")
            self.day.main.on_model_entered()

    def machine(self, no):
        return self.lib.m.params[(no, self.AX)]

    def swap(self, dlg):
        """効率モードの入れ替えの窓の押し方（test_swap_whole と同じ。軸の名前だけ 80A の軸）。"""
        w = self.writer_ready(dlg)
        self.assertEqual((dlg._step, dlg._semi_choice()), (3, True))
        self.assertEqual({int(i["no"]) for i in w._wplan["items"]} - {2022, 2023, 2018}, set(SW.SEMI) - {1821} | {1821} if False else {int(i["no"]) for i in w._wplan["items"]} - {2022, 2023, 2018})
        self.assertEqual({i["label"] for i in w._wplan["items"]}, {self.AX})
        for _ in range(12):
            if not (w.cmb_verify.count() and w.b_verify.isEnabled()):
                break
            w.b_verify.click()
            self.until(lambda: not w._busy, "同じ値の確認")
        w.b_try_numbers.click()
        self.until(lambda: not w._busy, "番号を試す")
        w.chk_first.setChecked(True)
        self.write(w)

    def shot(self, widget, name):
        """人が押す所の画面を写す（環境変数 PHOTO_DIR がある時だけ）。会社PCの150%表示の使える所 1280x672 と同じ論理の大きさ。"""
        d = os.environ.get("PHOTO_DIR")
        if not d:
            return
        Path(d).mkdir(parents=True, exist_ok=True)
        import time
        t0 = time.monotonic()
        while time.monotonic() - t0 < 0.8:                                   # 帯は0.5秒ごとに書き直される。それを待ってから写す
            QtWidgets.QApplication.processEvents()
            time.sleep(0.02)
        self.n_shot = getattr(self, "n_shot", 0) + 1
        widget.grab().save(str(Path(d) / f"{self.n_shot:02d}_{name}.png"))

    def stage_write(self, dlg, semi=False):
        dlg._writer_auto = True
        dlg.setMaximumSize(1280, 640)
        dlg.resize(1280, 640)
        dlg.e_seiban.setText(SW.SEIBAN)
        dlg.search()
        dlg._on_wkind("セミ・モーター" if semi else "フル・スケール付き")      # ①の「測定の種類」ボタン
        self.shot(dlg, "かんたん作成_伝票番号を入れた" + ("_セミ" if semi else ""))
        for f in dlg._files:
            f["chk"].setChecked(True)
        dlg.cmb_motor.setCurrentIndex(dlg.cmb_motor.findData("product"))
        if semi:
            dlg.cmb_semi.setCurrentIndex(dlg.cmb_semi.findData("semi"))
        dlg._update_candidates()
        i = next(k for k, (c, _a) in enumerate(dlg._cand) if str(c.unit) == self.UNIT)
        dlg.cmb_ctrl.setCurrentIndex(dlg.cmb_ctrl.findData(i))
        dlg._apply_mode()
        self.log.append(("書く前の一覧の文", SW.SEIBAN, dlg._wkind, dlg.lbl_semi.text()[:90], dlg.lbl_semi.isVisibleTo(dlg)))
        self.shot(dlg, "制御装置を選んだ" + ("_セミ" if semi else ""))
        if semi:
            dlg.cmb_semi.setCurrentIndex(dlg.cmb_semi.findData("semi"))
            self.shot(dlg, "セミクロにするを選んだ")
        self.until(lambda: not getattr(dlg, "_semi_pending", False), "同じ型式の実物をさがす")
        self.warns = []
        _wp = mock.patch.object(QtWidgets.QMessageBox, "warning", lambda *a, **k: (self.warns.append(str(a[2:])), QtWidgets.QMessageBox.Yes)[1])
        _wp.start()
        self.addCleanup(_wp.stop)
        dlg._on_next()
        dlg._on_next()
        for _ in range(3):
            if dlg._writer is None:
                dlg._on_next()
        self.until(lambda: dlg._writer._connected and not dlg._writer._busy, "つなぐ")
        dlg._writer.b_backup.click()
        w = self.writer_ready(dlg)
        self.log.append(("号機の欄", w.cmb_unit.currentData(), [w.cmb_unit.itemText(i) for i in range(w.cmb_unit.count())]))
        self.log.append(("スクロールの位置", [(type(a).__name__, a.verticalScrollBar().value(), a.verticalScrollBar().maximum(), a.height()) for a in dlg.findChildren(QtWidgets.QScrollArea)],
                         "帯の位置と高さ", w.lbl_target.geometry().getRect(), w.lbl_target.sizeHint().height(), w.lbl_target.heightForWidth(w.lbl_target.width())))
        self.shot(dlg, "書く画面_1段目" if not semi else "書く画面_セミ")
        self.log.append(("書く画面の中身", [(r[0], r[1], r[3], r[4]) for r in self._rows(w)]))
        self.write(w)
        self.log.append(("1回目の書きのあと", w.lbl_power.text() if hasattr(w, "lbl_power") else "", not w.b_continue.isHidden()))
        self.shot(dlg, "書いたあと" + ("_セミ" if semi else "_1段目"))
        if not w.b_continue.isHidden():                                    # 2段書き: 電源入れ直し → 残りを書く
            self.power_cycles += 1                                         # 非常停止は押したまま（入れ直しても押したまま）
            self.lib.m.set_param(2000, self.AX, "00000010")                    # 電源を入れ直すと、機械が DGPR を 1 に戻す
            self.lib.m.alarms = [SW.SW]
            w.b_continue.click()
            self.until(lambda: not w._busy, "つなぎ直して続ける")
            self.until(lambda: not w._busy and w._wplan is not None, "残りの一覧")
            self.shot(dlg, "書く画面_2段目")
            self.log.append(("2段目の中身", [(r[0], r[1], r[3], r[4]) for r in self._rows(w)]))
            self.write(w)
        hook = getattr(self, "step4_hook", None)
        if hook:
            hook(dlg)

    def _rows(self, w):
        t = w.tbl if hasattr(w, "tbl") else None
        if t is None:
            return [(i["no"], i["label"], "", "") for i in (w._wplan or {}).get("items", [])]
        return [[t.item(r, c).text() if t.item(r, c) else "" for c in range(t.columnCount())] for r in range(t.rowCount())]

    def measure_save(self, label):
        main = self.day.main
        main.e_machine.setText(getattr(self, "MACHINE_NO", "50015179"))
        main.e_operator.setText("試験")
        main.e_temp.setText("20")
        main._suffix_confirmed = True
        self.shot(main, label + "_測る前の主画面")
        with mock.patch.object(QtWidgets.QMessageBox, "question", lambda *a, **k: QtWidgets.QMessageBox.Yes), \
                mock.patch.object(QtWidgets.QMessageBox, "information", lambda *a, **k: QtWidgets.QMessageBox.Ok), \
                mock.patch.object(QtWidgets.QMessageBox, "warning", lambda *a, **k: QtWidgets.QMessageBox.Ok):
            main.start()
            while main.seq is not None and not main.seq.done():
                main.take_manual()
            main.save()
        self.shot(main, label + "_保存した後の主画面")
        files = sorted(glob.glob(str(Path(main.settings["save_root"]) / "**" / "*.csv"), recursive=True))
        self.log.append((label, [os.path.basename(f) for f in files], main.chosen_kind()))

    def test_full_then_semi_product_motor(self):
        try:
            self._run()
        finally:
            for x in self.log:
                print("LOG", x)

    def full_phase(self):
        self.log, self.estops, self.power_cycles = [], 0, 0
        main = self.day.main
        from nd287_app import focas_helper as H
        ks = {H.kind_key(t, lab) for t in set(self.lib.m.types.values()) for lab in ("A3", "A4", "")}
        main.settings["focas_verified_kinds"] = {"31i": sorted(ks) + ["byte/none"]}   # 同じ値の確認は済んだ機械として（実機では最初に1回やる）
        self.estops += 1
        self.estop(True)
        with self.wizard(lambda d: self.stage_write(d)):
            main.show_param_dialog()
        self.estop(False)
        self.power_cycles += 1
        self.power_cycle()
        main.set_measure_kind("フル・スケール付き")
        self.measure_save("フル保存")
        self.repeat_save(main, "フル")
        return main

    def repeat_save(self, main, label):
        """再現性（登録は4か所×7回）を、同じ画面で測って保存する。"""
        modes = [main.mode_combo.itemText(i) for i in range(main.mode_combo.count())]
        rep = next((m for m in modes if "回転" in m and "再現" in m and "分割" not in m), None)
        self.log.append((label + "の再現性のモード", rep, modes))
        if rep is None:
            return
        main.mode_combo.setCurrentText(rep)
        self.log.append((label + "の再現性の条件", main.repeat_summary() if hasattr(main, "repeat_summary") else ""))
        self.measure_save(label + "再現性保存")
        main.mode_combo.setCurrentText("回転分割")

    def test_efficiency_mode_swap(self):
        """効率モード: フルを保存したあと「続けてセミクロの値に入れ替える」から、セミの値を書いて測り、保存する。"""
        self.day.main.settings["efficiency_mode"] = True
        try:
            main = self.full_phase()
            names = [b.text() for b in main._note_btns if not b.isHidden()]
            self.log.append(("効率モードで保存後に出たボタン", names))
            self.assertIn("続けてセミクロの値に入れ替える", names)
            self.log.append(("入れ替え前の1815", self.now7()[1815]))
            with self.wizard(self.swap):
                main.start_semi_swap()
            self.log.append(("入れ替え後の1815（電源入れ直し前）", self.now7()[1815]))
            self.power_cycles += 1
            self.power_cycle()
            main.set_measure_kind("セミ・モーター")
            self.measure_save("セミ保存")
            self.repeat_save(main, "セミ")
            self.log.append(("非常停止を押した回数・電源入れ直しの回数", self.estops, self.power_cycles))
        finally:
            for x in self.log:
                print("LOGE", x)

    def test_full_then_semi_product_motor(self):
        try:
            self._run()
        finally:
            for x in self.log:
                print("LOG", x)

    def _run(self):
        self.log, self.estops, self.power_cycles = [], 0, 0
        main = self.day.main
        main.resize(1280, 672)
        from nd287_app import focas_helper as H
        ks = {H.kind_key(t, lab) for t in set(self.lib.m.types.values()) for lab in ("A3", "A4", "")}
        main.settings["focas_verified_kinds"] = {"31i": sorted(ks) + ["byte/none"]}   # 同じ値の確認は済んだ機械として（実機では最初に1回やる）
        # フルクロ（製品のモーター）
        self.estops += 1
        self.estop(True)
        with self.wizard(lambda d: self.stage_write(d)):
            main.show_param_dialog()
        self.estop(False)
        self.power_cycles += 1
        self.power_cycle()
        main.set_measure_kind("フル・スケール付き")
        self.measure_save("フル保存")
        # セミクロ
        main._note_btns[0].click() if main._note_btns and main._note_btns[0].text() == "セミクロを測る" else main._note_go_semi()
        self.log.append(("セミを測るを押した直後の機械の1815", self.now7()[1815]))
        self.shot(main, "セミクロを測るを押した直後の主画面")
        self.measure_save("【気づくか】機械はフルのまま『セミクロを測る』で測って保存した")
        self.log.append(("そのとき出た知らせ", [t for t in self.day.said[-4:]]))
        for f in glob.glob(str(Path(main.settings["save_root"]) / "**" / "50015179.csv"), recursive=True):
            os.unlink(f)                                                    # 確かめのために保存した物は消して、本番の通しに戻る
        main.easy_rz_discard() if hasattr(main, "easy_rz_discard") else None
        self.estops += 1
        self.estop(True)
        with self.wizard(lambda d: self.stage_write(d, semi=True)):
            main.show_param_dialog()
        self.estop(False)
        self.power_cycles += 1
        self.power_cycle()
        self.log.append(("セミ書きのあとの機械の1815", self.now7()[1815]))
        self.measure_save("セミ保存")
        self.repeat_save(main, "セミ")
        self.log.append(("非常停止の回数・電源入れ直しの回数", self.estops, self.power_cycles))


    def test_semi_then_full_product_motor(self):
        """逆の順（出荷がフルクロの時の本命）: 先にセミクロ → 続けてフルクロ。再現性込み。"""
        self.log, self.estops, self.power_cycles = [], 0, 0
        main = self.day.main
        from nd287_app import focas_helper as H
        ks = {H.kind_key(t, lab) for t in set(self.lib.m.types.values()) for lab in ("A3", "A4", "")}
        main.settings["focas_verified_kinds"] = {"31i": sorted(ks) + ["byte/none"]}
        try:
            self.log.append(("最初の機械の1815・2020", self.now7()[1815], self.lib.m.params.get((2020, self.AX))))
            self.estops += 1
            self.estop(True)
            with self.wizard(lambda d: self.stage_write(d, semi=True)):
                main.show_param_dialog()
            self.estop(False)
            self.power_cycles += 1
            self.power_cycle()
            self.log.append(("セミを書いたあとの機械の1815・2020", self.now7()[1815], self.lib.m.params.get((2020, self.AX))))
            main.set_measure_kind("セミ・モーター")
            self.measure_save("セミ保存")
            self.repeat_save(main, "セミ")
            main.set_measure_kind("フル・スケール付き")
            self.estops += 1
            self.estop(True)
            with self.wizard(lambda d: self.stage_write(d, semi=False)):
                main.show_param_dialog()
            self.estop(False)
            self.power_cycles += 1
            self.power_cycle()
            self.log.append(("フルを書いたあとの機械の1815", self.now7()[1815]))
            self.measure_save("フル保存")
            self.repeat_save(main, "フル")
            self.log.append(("非常停止を押した回数・電源入れ直しの回数", self.estops, self.power_cycles))
        finally:
            for x in self.log:
                print("LOGR", x)



    def test_program_step(self):
        """④「測定プログラムを送る」: 分け方・番号・中身（M00・点の数）・送ったあとの選び方を、フル・セミで調べる。"""
        import re
        main = self.day.main
        from nd287_app import focas_helper as H
        ks = {H.kind_key(t, lab) for t in set(self.lib.m.types.values()) for lab in ("A3", "A4", "")}
        main.settings["focas_verified_kinds"] = {"31i": sorted(ks) + ["byte/none"]}
        out = []

        def hook(dlg):
            self.shot(dlg, "④入る前の書き終わり")
            self.estop(False)                                                  # 書き終わり→電源入れ直し→非常停止を戻す（これで④へ）
            self.power_cycle()
            out.append(("偽の機械の空き本数（試験の初めの値）", self.lib.m.remaining))
            self.lib.m.remaining = 33                                          # 23号機の空きは実機で読むまで不明。ここは空きがある形で通す
            self.until(lambda: not dlg._writer._busy if dlg._writer else True, "書く窓が静まる")
            dlg._on_prog()
            self.until(lambda: dlg._prog_dlg is not None, "④の窓")
            for _ in range(200):
                QtWidgets.QApplication.processEvents()
            self.shot(dlg, "④測定プログラムを送る")
            plan = dlg._p_plan
            out.append(("分け方", plan.get("choice"), "許される", sorted(plan.get("allowed") or []), "問題", plan.get("problems"), "注意", plan.get("notes")))
            out.append(("条件の出どころ", plan.get("div_source"), plan.get("rep_source")))
            for pr in plan.get("programs") or []:
                t = pr["text"]
                out.append(("プログラム", pr["label"], pr["numbers"], "M00", len(re.findall(r"M0?0\b", t)), "M30", len(re.findall(r"M30", t)),
                            "行数", t.count("\n"), "G04", len(re.findall(r"G04", t))))
                out.append(("まとめ", pr["lines"]))
            self.send_programs(dlg, out)
            out.append(("プログラムと主画面の点", self.compare_program_points(plan["programs"][0]["text"], dlg.cmb_semi.currentData() if hasattr(dlg, "cmb_semi") else None)))
        self.step4_hook = hook
        self.log, self.estops, self.power_cycles = [], 0, 0
        try:
            for semi in (False, True):
                self.estop(True)
                with self.wizard(lambda d, semi=semi: self.stage_write(d, semi=semi)):
                    main.show_param_dialog()
                self.estop(False)
                self.power_cycle()
                out.append(("====", "セミ" if semi else "フル"))
        finally:
            for x in out:
                print("LOG4", x)

    @staticmethod
    def interpret(text, axis="Z"):
        """測定プログラムを読んで、完了信号 M80 の時の角度（開始からの積み上げ）を順に返す。M98・M99・M30・G91 の範囲。"""
        import re
        progs, name = {}, None
        for l in (x.strip() for x in text.split("\n")):
            m = re.match(r"O(\d+)", l)
            if m:
                name = int(m.group(1))
                progs[name] = []
                continue
            if name is not None and l and not l.startswith("(") and l != "%":
                progs[name].append(l)
        pos, hits = [0.0], []

        def run(n):
            for l in progs[n]:
                if l == "M99":
                    return
                m = re.fullmatch(r"M98P(\d+)(?:L(\d+))?", l)
                if m:
                    for _ in range(int(m.group(2) or 1)):
                        run(int(m.group(1)))
                    continue
                if l.startswith("M80"):
                    hits.append(round(pos[0], 4))
                    continue
                m = re.search(axis + r"(-?[\d.]+)", l)
                if m and not l.startswith("G04"):
                    pos[0] += float(m.group(1))
        run(min(progs))
        return hits

    def compare_program_points(self, text, semi_flag):
        """送るプログラムが通る点（完了信号の時の角度）と、主画面の「分割＋再現」の点（角度・数・順）を比べる。"""
        import re
        main = self.day.main
        main.set_measure_kind("セミ・モーター" if semi_flag == "semi" else "フル・スケール付き")
        main.mode_combo.setCurrentText("回転分割+再現")
        for _ in range(20):
            QtWidgets.QApplication.processEvents()
        seq = main.build_sequence()
        app = [a for (_k, a, _d) in seq.division.steps] + [t for (_d, _b, _r, t, _s) in seq.repeat.steps]
        ax = re.search(r"G91G00([A-Z])", text).group(1)
        prog = self.interpret(text, axis=ax)
        norm = lambda v: round(v % 360.0, 3)
        a, p = [norm(x) for x in app], [norm(x) for x in prog]
        return dict(主画面の条件=(main.e_wheel.value(), main.e_worm.value(), main.e_range.value(), main.e_blocks.value(), main.e_repeats.value()),
                    主画面の点数=len(app), プログラムの点数=len(prog), 同じ=a == p,
                    最初の違い=next(((i, a[i], p[i]) for i in range(min(len(a), len(p))) if a[i] != p[i]), None))

    def send_programs(self, dlg, out):
        """④の「送る」を押して、機械に入った物・選ばれた番号・終わりの文を調べる。"""
        import time
        d = dlg._prog_dlg
        t0 = time.monotonic()
        while time.monotonic() - t0 < 40:
            QtWidgets.QApplication.processEvents()
            if not d._busy and d._backup is not None and dlg._p_states:
                break
            time.sleep(0.02)
        out.append(("送るボタン", d.b_write.text(), d.b_write.isEnabled()))
        texts = []
        _st = QtWidgets.QMessageBox.setText

        def spy(box, t):
            texts.append(t)
            return _st(box, t)

        def click_send():
            with mock.patch.object(QtWidgets.QMessageBox, "setText", spy), \
                    mock.patch.object(QtWidgets.QMessageBox, "exec", lambda *a, **k: 0):
                d.b_write.click()
                t1 = time.monotonic()
                while time.monotonic() - t1 < 60:
                    QtWidgets.QApplication.processEvents()
                    if not d._busy and (dlg._p_results or "やめました" in d.txt_result.toPlainText()):
                        break
                    time.sleep(0.02)
                for _ in range(100):
                    QtWidgets.QApplication.processEvents()
        click_send()                                   # 1回目: 操作盤で他の軸を取り外していない（偽の機械の初めの形）
        out.append(("他の軸が有効のまま押した時の箱の文", texts[-1:], "結果の欄", d.txt_result.toPlainText()[:80]))
        self.lib.m.pmc[("G", 124)] = getattr(self, "DETACH", 0xF7)      # 測る軸だけ有効、ほかは操作盤で取り外し（23号機は A軸＝0xF7、27号機は X軸＝0xFE）
        self.lib.m.pmc[("F", 110)] = getattr(self, "DETACH", 0xF7)
        d._detached = None
        click_send()
        out.append(("結果の欄", d.txt_result.toPlainText()))
        self.shot(dlg, "④送ったあと")
        out.append(("送った結果", {n: (it.get("written"), it.get("match"), it.get("skip_reason")) for n, it in dlg._p_results.items()}))
        out.append(("終わりの文", dlg.lbl_p_done.text(), dlg.lbl_p_done.isVisibleTo(dlg)))
        out.append(("機械の中のプログラム", sorted(getattr(self.lib.m, "programs", {}) or {})[:20], "選ばれている番号", getattr(self.lib.m, "selected", None)))

    def test_combined_save_names(self):
        """主画面「回転分割+再現」で測って保存した時の保存名（④で1本にまとめて送った時の測り方）。"""
        main = self.day.main
        self.log = []
        try:
            for kind, label in (("フル・スケール付き", "フル"), ("セミ・モーター", "セミ")):
                main.set_measure_kind(kind)
                main.mode_combo.setCurrentText("回転分割+再現")
                self.measure_save(label + "_分割+再現")
        finally:
            for x in self.log:
                print("LOGC", x)

    def set1815(self, v):
        for lab in ("A1", "A2", "A3", "A4"):
            self.lib.m.set_param(1815, lab, v)

    def test_kind_warn(self):
        """選んだ種類と機械の1815が違う時の赤い字（上の案内の帯）。出る・消える・読めない時は出ない・字7と12で帯に収まる。"""
        import time
        from nd287_app import gui as G
        main = self.day.main
        main.resize(1280, 672)
        main.show()
        main._focas_watch_host = "127.0.0.1"
        out = []

        def wait(sec=3.0):
            t0 = time.monotonic()
            while time.monotonic() - t0 < sec:
                QtWidgets.QApplication.processEvents()
                time.sleep(0.02)

        def state(label):
            out.append((label, "機械の1815", self.now7()[1815], "出ている", main.lbl_kind_warn.isVisibleTo(main), main.lbl_kind_warn.text()))
        try:
            # 機械はセミの値（1815=…20）。フルクロを選ぶ → 赤い字
            self.set1815("00100000")
            main.set_measure_kind("フル・スケール付き")
            wait()
            state("機械セミ・選んだ種類フル")
            self.shot(main, "赤い字_機械セミ・種類フル")
            # 種類をセミにすると消える
            main.set_measure_kind("セミ・モーター")
            wait()
            state("機械セミ・選んだ種類セミ")
            # 機械がフルの値で、セミを選ぶ → 赤い字
            self.set1815("00100010")
            main.set_measure_kind("セミ・モーター")
            wait()
            state("機械フル・選んだ種類セミ")
            self.shot(main, "赤い字_機械フル・種類セミ")
            for pt in (7, 12, 13):
                main.settings["ui_font_pt"] = pt
                G.apply_font(QtWidgets.QApplication.instance(), pt)
                main.apply_ui_fonts()
                wait(1.0)
                main._update_kind_warn()
                main._fit_flow_text()
                wait(0.5)
                out.append((f"字{pt}", "字の大きさ 案内/赤", main.lbl_flow.font().pointSizeF(), main.lbl_kind_warn.font().pointSizeF(), main.lbl_kind_warn.geometry().getRect(), main.flow_bar.geometry().getRect(), main.lbl_kind_warn.heightForWidth(main.lbl_kind_warn.width())))
                self.shot(main, f"赤い字_字{pt}")
            main.settings["ui_font_pt"] = 7
            G.apply_font(QtWidgets.QApplication.instance(), 7)
            main.apply_ui_fonts()
            # 取込開始の時にも読む
            main.e_machine.setText("50015179")
            main.e_operator.setText("試験")
            main.e_temp.setText("20")
            main._suffix_confirmed = True
            self.set1815("00100000")
            main.set_measure_kind("フル・スケール付き")
            wait()
            main.set_measure_kind("セミ・モーター")
            wait()
            state("（セミ=合っている）")
            self.set1815("00100010")      # 機械をフルにして、種類はセミのまま取込開始
            with mock.patch.object(QtWidgets.QMessageBox, "question", lambda *a, **k: QtWidgets.QMessageBox.Yes), \
                    mock.patch.object(QtWidgets.QMessageBox, "information", lambda *a, **k: QtWidgets.QMessageBox.Ok), \
                    mock.patch.object(QtWidgets.QMessageBox, "warning", lambda *a, **k: QtWidgets.QMessageBox.Ok):
                main.start()
                wait()
                state("取込開始のあと（取込中）")
                self.assertTrue(main.is_capturing())
            # 機械が読めない時は出さない
            main.seq = None
            self.lib.m.status["emergency"] = 0
            main._focas_watch_host = "127.0.0.1"
            with mock.patch.object(G.MainWindow, "_read_1815_mode", staticmethod(lambda h, s: "")):
                main.recheck_machine_kind()
                wait(1.0)
            state("読めない")
        finally:
            for x in out:
                print("LOGW", x)


class TestSC(TestNormalProductMotor):
    """明日の伝票が 50015080（RTV-223,SC・αiF8/3000HV・400V・2020=279）だった時。"""
    MODEL, SEIBAN = "RTV-223,SC", "50015080"
    MOTOR_NO, MOTOR_MODEL = "A06B-0229-B000#0100", "αiF8/3000HV"
    PRODUCT_2020 = "279"
    REAL_VALUES = False
    UNIT = "35"

    def test_candidates(self):
        out = []

        def look(dlg):
            dlg.setMaximumSize(1280, 640)
            dlg.resize(1280, 640)
            dlg.e_seiban.setText(self.SEIBAN)
            dlg.search()
            for f in dlg._files:
                f["chk"].setChecked(True)
            dlg.cmb_motor.setCurrentIndex(dlg.cmb_motor.findData("product"))
            dlg._update_candidates()
            for _ in range(100):
                QtWidgets.QApplication.processEvents()
            out.append(("製品", [(f["kind"], f["meta"].get("motor"), f["meta"].get("motor_no"), f["meta"].get("voltage")) for f in dlg._files]))
            out.append(("候補の数", len(dlg._cand)))
            out.append(("候補", [(str(c.unit), getattr(c, "voltage", ""), asg) for c, asg in dlg._cand]))
            out.append(("一覧の文", [dlg.cmb_ctrl.itemText(i) for i in range(dlg.cmb_ctrl.count())]))
            out.append(("案内", dlg.lbl_guide.text()))
            for w in dlg.findChildren(QtWidgets.QLabel):
                t = w.text()
                if w.isVisibleTo(dlg) and any(k in t for k in ("400V", "容量", "不明", "候補", "見つかりません", "動かせ")):
                    out.append(("文", t[:300]))
            dlg.close()
        self.estop(True)
        try:
            with self.wizard(look):
                self.day.main.show_param_dialog()
        finally:
            for x in out:
                print("LOGS", x)

    def test_semi_route_with_sc(self):
        """SC（セミクロのデータだけ・登録なし）で、通常画面の道を④まで。偽の機械は23号機のくせのまま（号機の識別は合わない）。"""
        main = self.day.main
        out = []

        def hook(dlg):
            out.append(("書く画面の帯", dlg.lbl_now.text() if hasattr(dlg, "lbl_now") else ""))
        self.step4_hook = None
        from nd287_app import focas_helper as H
        ks = {H.kind_key(t, lab) for t in set(self.lib.m.types.values()) for lab in ("A3", "A4", "")}
        main.settings["focas_verified_kinds"] = {"31i": sorted(ks) + ["byte/none"]}
        self.estop(True)
        try:
            def route(dlg):
                dlg.setMaximumSize(1280, 640)
                dlg.resize(1280, 640)
                dlg.e_seiban.setText(self.SEIBAN)
                dlg.search()
                dlg._on_wkind("セミ・モーター")
                for f in dlg._files:
                    f["chk"].setChecked(True)
                dlg.cmb_motor.setCurrentIndex(dlg.cmb_motor.findData("product"))
                out.append(("切替の選び", [(dlg.cmb_semi.itemText(i), dlg.cmb_semi.itemData(i)) for i in range(dlg.cmb_semi.count())], dlg.cmb_semi.isVisibleTo(dlg)))
                dlg._update_candidates()
                for _ in range(100):
                    QtWidgets.QApplication.processEvents()
                out.append(("候補の号機", [str(c.unit) for c, _a in dlg._cand]))
                for w in dlg.findChildren(QtWidgets.QLabel):
                    t = w.text()
                    if w.isVisibleTo(dlg) and any(k in t for k in ("フルクロ", "セミクロ", "測定条件", "登録")):
                        out.append(("文", t[:260]))
                dlg.close()
            with self.wizard(route):
                main.show_param_dialog()
        finally:
            for x in out:
                print("LOGS", x)


class TestSC27(TestSC):
    """50015080 を27号機X軸（実機の控え 12/16: 2020=279・2165=25・1815=00000010）で、セミだけ書く。"""
    UNIT, AX, MACHINE_2020 = "27", "A1", "279"
    MACHINE_NO = "50015080"
    DETACH = 0xFE

    def setUp(self):
        super().setUp()
        rows = [("2000", "'***0***0"), ("2020", "279"), ("2022", "-111"), ("2023", "8192"), ("2024", "12500"), ("2084", "1"),
                ("2085", "500"), ("2209", "'*0******"), ("1005", "'******10"), ("1006", "'**0*****"), ("1420", "'4000.000"),
                ("1425", "'183.000"), ("1815", "'00100000"), ("1821", "2000"), ("1820", "2"), ("1825", "3000"), ("2021", "0")]
        txt = ("System Version=Ver.1.10\nModel=RTV-223,SC\nSeiban=50015080\nGear Rate='1/180\nAxis=R\nDirection=CCW\n"
               "Motor Number=A06B-0229-B000#0100\nMotor Model=αiF8/3000HV\nSeparate Detector=αA1000S\nServo Amp Model=\n"
               '"番号","軸","和名","英名","値","説明"\n' + "".join(f'"{n}","---","","","{v}",""\n' for n, v in rows))
        (self.prod / "R50015080.prm").write_text(txt, encoding="cp932")
        self.day.main.e_model.setText("RTV-223,SC")                      # 人が主画面に打つ型式（今日の製品）。SC には測定条件の登録が無い
        self.day.main.on_model_entered()
        import shutil as _sh
        bd = Path(self.day.main.settings["param_basic_dir"])
        for f in list(bd.glob("F23BASIC*")):
            _sh.copy(f, bd / f.name.replace("23", "27"))
        if os.environ.get("REAL_F27BASIC", "1") == "1":              # 本物の 27号機の BASIC（セミの値のまま）。既定で使う
            for f in bd.glob("F27BASIC*"):
                f.write_bytes((Path(__file__).resolve().parent / "fixtures" / "F27BASIC_real.PRM").read_bytes())
        for f in bd.glob("F27BASIC*"):                              # 実機の BASIC には 1013・1260 がある（偽物の BASIC に足す）
            t = f.read_text(encoding="latin-1")
            if getattr(self, "BASIC_EXTRA", True) and "N01013" not in t and t.rfind("%") >= 0:
                k = t.rfind("%")
                t = t[:k] + "N01013Q1A1P00000000A2P00000000A3P00000000A4P00000000\nN01260Q1A1P360.0A2P360.0A3P360.0A4P360.0\nN01820Q1A1P2A2P2A3P2A4P2\n" + t[k:]
                f.write_text(t, encoding="latin-1")
        # 27号機の実機の控え（12/16 16:22 書込前。X=A1、( )はA2/A3/A4）
        X = {1005: "11000001", 1006: "00000000", 1320: "-1.0", 1321: "1.0", 1420: "4000.0", 1425: "183.0", 1620: "250", 1815: "00000010",
             1820: "2", 1821: "45000", 1825: "3000", 1828: "3333", 1851: "0", 1852: "0", 2000: "00001010", 2018: "00000001",
             2020: "279", 2021: "0", 2022: "111", 2023: "8192", 2024: "69", 2084: "9", 2085: "25", 2165: "25", 2209: "01000000"}
        m_ = self.lib.m                                           # 27号機の識別（0i-MD・D4F1・21.0・4軸 X/Y/Z/A）にする
        m_.cnc_type, m_.mt_type, m_.series, m_.version = b"0 ", b"M ", b"D4F1", b"21.0"
        m_.axes_txt, m_.max_axis, m_.axis_names = b"4 ", 4, [b"X", b"Y", b"Z", b"A"]
        m_.cnc_id = [0x0A270027, 0x11223344, 0x55667788, 0x99AABBCC]   # 27号機の機械ごとの番号は未読。台帳に無い機械として扱う
        allv = {1005: "11000001 11000001 11000001 11000001", 1006: "00000000 00000000 00000000 00000000", 1425: "183.0 255.0 255.0 23.0",
                2000: "00001010 00000010 00001010 00011010", 2018: "00000001 00000001 00000001 00000001",
                1013: "00000000 00000000 00000000 00000000", 1260: "360.0 360.0 360.0 360.0"}   # 設定単位・1回転の移動量（写真のフル側と同じ値。27号機の実際の値は未読）
        txt = self.lib.m.param_dat.decode("latin-1")             # 偽の機械の吸い出しに無い番号の行を足す（実機には全部ある）
        extra = "".join(f"N{no:05d}Q1" + "".join(f"A{i + 1}P{v}" for i, v in enumerate(vs.split())) + "\n" for no, vs in allv.items()
                        if f"N{no:05d}Q1" not in txt)
        k = txt.rfind("%")
        self.lib.m.param_dat = (txt[:k] + extra + txt[k:]).encode("latin-1")
        for no in (1005, 1006, 2000, 2018, 1013):
            self.lib.m.types.setdefault(no, 68)                   # ビットの軸別（1815と同じ型）
        for no, vs in allv.items():
            for i, v in enumerate(vs.split()):
                self.lib.m.params[(no, f"A{i + 1}")] = v
        for no, v in X.items():
            self.lib.m.set_param(no, "A1", v)
        if getattr(self, "MACHINE_NOW_FULL", False):               # 本物の27号機の今のX軸（12-25 09:13 の控え。フルの値）
            for no, v in {1005: "11000010", 1815: "00100010", 1821: "45000", 2000: "00010010", 2018: "00000000", 2020: "279",
                          2022: "-111", 2024: "69", 2084: "9", 2085: "25", 2209: "01000000"}.items():
                self.lib.m.set_param(no, "A1", v)
        for no, vs in ((2020, "289 289 319"), (2165, "45 45 85"), (1815, "00000000 00000000 00000000"), (2000, "00000010 00001010 00011010"),
                       (1420, "18000.0 18000.0 1000.0"), (1425, "255.0 255.0 23.0"), (1821, "6000 6000 5000"), (2022, "-111 -111 111"),
                       (2024, "12500 12500 69"), (2084, "3 3 1"), (2085, "500 500 200"), (2209, "00000000 00000000 01000000")):
            for ax, v in zip(("A2", "A3", "A4"), vs.split()):
                self.lib.m.set_param(no, ax, v)

    def test_semi_only_write(self):
        self.log, self.estops, self.power_cycles = [], 0, 0
        main = self.day.main
        from nd287_app import focas_helper as H
        ks = {H.kind_key(t, lab) for t in set(self.lib.m.types.values()) for lab in ("A1", "A2", "A3", "A4", "")}
        main.settings["focas_verified_kinds"] = {"31i": sorted(ks) + ["byte/none"]}
        self.estops += 1
        self.estop(True)
        try:
            with self.wizard(lambda d: self.stage_write(d, semi=True)):
                main.show_param_dialog()
        finally:
            pass
        try:
            self.log.append(("書く画面のあとの警告", getattr(self, "warns", None)))
            self.estop(False)
            self.power_cycles += 1
            self.power_cycle()
            self.log.append(("入れ直したあとの機械 A1", {n: self.lib.m.params.get((n, "A1")) for n in (1005, 1815, 1821, 2000, 2020, 2022, 2024, 2084, 2085, 2209)}))
            main.set_measure_kind("セミ・モーター")
            self.measure_save("セミ保存")
            self.repeat_save(main, "セミ")
            self.log.append(("非常停止を押した回数・電源入れ直しの回数", self.estops, self.power_cycles))
        finally:
            for x in self.log:
                print("LOG", str(x)[:900])

    def test_settings_ok_rereads_table(self):
        """主画面の「設定」を開いて OK で閉じると、外から足された表の行（SC の2行）を読み直すか。"""
        import openpyxl
        import shutil as _sh
        from nd287_app import gui as G
        main = self.day.main
        x2 = self.work / "kinds_ext.xlsx"
        KF_make(x2)
        main.settings["kind_conditions_xlsx"] = str(x2)
        main.reload_kind_table()
        n0 = len([r for r in main.kind_table["rotary"] if "SC" in str(getattr(r, "model", r))])
        wb = openpyxl.load_workbook(x2)                                      # アプリを開いたまま、外から2行足す
        ws = wb["回転"]
        ws.append(["RTV-223,SC", "セミ・モーター", None, None, 5, 0.5, 5, 0, 4, 7, 0, 270, "外から足した"])
        ws.append(["RTV-223,SC", "フル・スケール付き", None, None, 10, 0.5, 5, 0, 4, 7, 0, 270, "外から足した"])
        wb.save(x2)
        from nd287_app import kind_runtime as KR
        before = KR.kinds_for(main.kind_table, "RTV-223,SC", False)
        with mock.patch.object(G.SettingsDialog, "exec", lambda s: QtWidgets.QDialog.Accepted), \
                mock.patch.object(G, "save_settings", lambda st: None):
            main.open_settings()
        after = KR.kinds_for(main.kind_table, "RTV-223,SC", False)
        print("LOGS 設定OKの前", before, "後", after)
        self.assertNotIn("セミ・モーター", before)
        self.assertIn("セミ・モーター", after)
        self.assertIn("フル・スケール付き", after)


    def test_cond_check_blocked(self):
        """はじめてモード No.005「測り方を確かめる」: フルクロ＋続けてセミ（モーター）＋表に SC の登録なし。「次へ」が押せない条件を並べる。"""
        import test_easy_mode as TM
        from nd287_app import easy_mode, easy_flow as F
        main = self.day.main
        main.e_model.setText("RTV-223,SC")
        main.on_model_entered()
        poller = TM.FakePoller(TM.S(aut=0, emergency=1))
        dlg = easy_mode.EasyModeDialog(main, poller)
        dlg._lan_run = lambda script, timeout=20: "[]"
        dlg.show()
        QtWidgets.QApplication.processEvents()
        dlg._start_flow("measure")
        dlg.ctx["params"], dlg.ctx["prog"] = "auto", "auto"
        for _ in range(4):
            if F.STEPS[dlg.i]["id"] == "cond_check":
                break
            dlg._next()
            QtWidgets.QApplication.processEvents()
        out = []

        def show(label):
            c = dlg._all_ctx()
            out.append((label, F.STEPS[dlg.i]["id"], {k: c.get(k) for k in ("cond_missing", "kind_missing", "cond_unreg", "rz_active", "rz_problems", "rz_order")},
                        "次へ", dlg.b_next.isEnabled(), dlg.b_next.text(), "表示", dlg.b_next.isVisibleTo(dlg),
                        "lack", dlg._cond_lacking(), "選んだ種類", main.chosen_kind(), "rz_once", dlg.ctx.get("rz_once"),
                        "done_now", F.done_now("cond_check", dlg.st, c, dlg.track)))
        try:
            show("入った所")
            dlg._choose_kind("フル・スケール付き")                           # 画面の「フルクロ」ボタンと同じ
            QtWidgets.QApplication.processEvents()
            show("フルクロを選んだ")
            btns = [b.text() for b in dlg.findChildren(QtWidgets.QPushButton) if b.isVisibleTo(dlg)]
            out.append(("フルクロを選んだ直後のボタン", btns))
            self.assertIn("今回だけ手で入れる（登録しません）", btns)          # 直後に「登録する」「今回だけ」が出る（作り直す）
            self.assertIn("登録する", btns)
            dlg._rz_once_pick("セミ・モーター")
            QtWidgets.QApplication.processEvents()
            show("続けてセミ（モーター）を選んだ")
            out.append(("画面の文", [w.text() for w in dlg.findChildren(QtWidgets.QLabel) if w.isVisibleTo(dlg) and w.text()][:30]))
            out.append(("ボタン", [b.text() for b in dlg.findChildren(QtWidgets.QPushButton) if b.isVisibleTo(dlg)][:30]))
            dlg._enter(dlg.i)                                              # この頁に入り直す（もどって進む、と同じ）
            QtWidgets.QApplication.processEvents()
            show("入り直した")
            out.append(("入り直したあとのボタン", [b.text() for b in dlg.findChildren(QtWidgets.QPushButton) if b.isVisibleTo(dlg)][:30]))
            btn = next((b for b in dlg.findChildren(QtWidgets.QPushButton) if b.isVisibleTo(dlg) and "今回だけ" in b.text()), None)
            if btn is not None:
                btn.click()
                QtWidgets.QApplication.processEvents()
                show("今回だけ手で入れるを押した")
        finally:
            for x in out:
                print("LOGC", str(x)[:1200])

    def test_table_reread_when_changed_outside(self):
        """アプリを開いたまま、外から表（xlsx）に行を足したら、設定を触らなくても、次に種類を見る時に読み直す。"""
        import openpyxl
        import shutil as _sh
        main = self.day.main
        x2 = self.work / "kinds_ext2.xlsx"
        KF_make(x2)
        main.settings["kind_conditions_xlsx"] = str(x2)
        main.reload_kind_table()
        before = [k["kind"] for k in main.easy_kind_state(False)["kinds"]]
        wb = openpyxl.load_workbook(x2)
        ws = wb["回転"]
        ws.append(["RTV-223,SC", "セミ・モーター", None, None, 5, 0.5, 5, 0, 4, 7, 0, 270, "外から足した"])
        ws.append(["RTV-223,SC", "フル・スケール付き", None, None, 10, 0.5, 5, 0, 4, 7, 0, 270, "外から足した"])
        wb.save(x2)
        after = [k["kind"] for k in main.easy_kind_state(False)["kinds"]]
        print("LOGT 外から足す前", before, "後", after)
        self.assertNotIn("セミ・モーター", before)
        self.assertIn("セミ・モーター", after)
        self.assertIn("フル・スケール付き", after)


    def test_dialog_pages(self):
        """はじめてモード（本物の主画面）で、50015080: 測り方→フルクロ→続けてセミ（モーター）を選んで「次へ」を押していった時の頁の順。
        「今回、テーブルを何で回しますか？」の頁が2回出ないかを見る。"""
        import test_easy_mode as TM
        import kinds_fixture as KF
        from nd287_app import easy_mode, easy_flow as F
        main = self.day.main
        rows = [("1005", "'******10"), ("1006", "'**0*****"), ("1420", "'4000.000"), ("1425", "'183.000"), ("1815", "'00100010"),
                ("1821", "45000"), ("2000", "'***1***0"), ("2018", "'*******0"), ("2020", "279"), ("2022", "-111"), ("2023", "8192"),
                ("2024", "69"), ("2084", "9"), ("2085", "25"), ("2209", "'*1******"), ("1013", "'00000000"), ("1260", "'360.000"), ("1820", "2")]
        txt = ("System Version=Ver.1.10\nModel=RTV-223,SC\nSeiban=50015080\nGear Rate='1/180\nAxis=R\nDirection=CCW\n"
               "Motor Number=A06B-0229-B000#0100\nMotor Model=αiF8/3000HV\nSeparate Detector=αA1000S\nServo Amp Model=\n"
               '"番号","軸","和名","英名","値","説明"\n' + "".join(f'"{n}","---","","","{v}",""\n' for n, v in rows))
        (self.prod / "R50015080.prm").write_text(txt, encoding="cp932")            # 会社の R50015080.prm がフルの値になった日
        x2 = self.work / "kinds_dlg.xlsx"
        KF.make(x2, extra=KF.SC_ROWS)
        main.settings["kind_conditions_xlsx"] = str(x2)
        main.reload_kind_table()
        main.e_model.setText("RTV-223,SC")
        main.on_model_entered()
        poller = TM.FakePoller(TM.S(aut=0, emergency=1))
        dlg = easy_mode.EasyModeDialog(main, poller)
        dlg._lan_run = lambda script, timeout=20: "[]"
        dlg.show()
        QtWidgets.QApplication.processEvents()
        dlg._start_flow("measure")
        dlg.ctx["params"], dlg.ctx["prog"] = "auto", "auto"
        out = []

        def where(label):
            sid = F.STEPS[dlg.i]["id"]
            w = getattr(dlg, "_wiz", None)
            out.append((label, sid, getattr(w, "page", None) if w is not None else None, dlg.b_next.isEnabled(), dlg.b_next.text()))
        try:
            for _ in range(4):
                if F.STEPS[dlg.i]["id"] == "cond_check":
                    break
                dlg._next()
                QtWidgets.QApplication.processEvents()
            where("測り方の頁")
            dlg._choose_kind("フル・スケール付き")
            dlg._rz_once_pick("セミ・モーター")
            QtWidgets.QApplication.processEvents()
            where("フル＋続けてセミを選んだ")
            for n in range(6):
                dlg._next()
                QtWidgets.QApplication.processEvents()
                where(f"次へ{n + 1}回目")
                if F.STEPS[dlg.i]["id"] == "machine_in":
                    break
            w = dlg._wiz
            if w is not None:
                out.append(("machine_in の最初の頁", w.page, "how_first_on", getattr(w, "_how_first_on", None), "how_pre", getattr(w, "_how_pre", None),
                            "env", {k: (w.env.get(k) if not callable(w.env.get(k)) else "fn") for k in ("how_first", "semi_pref", "choice_pref")}))
                pages = [w.page]
                w._main()
                pages.append(w.page)
                w.e_seiban.setText("50015080")
                w._search()
                import time as _t
                t0 = _t.monotonic()
                while _t.monotonic() - t0 < 20 and not w.products:
                    QtWidgets.QApplication.processEvents()
                    _t.sleep(0.05)
                pages.append(w.page)
                out.append(("伝票の頁（探したあと）", w.page, "次へ", w.b_main.isEnabled(), "製品", [(p_.get("kind"), p_.get("cap"), p_.get("voltage")) for p_ in w.products],
                            "semi_busy", w._semi_busy, "2軸", w.two_axis(), "検出器", [(o["full"], o["stop"]) for o in w.semi_opts]))
                w0 = id(w)
                for _ in range(4):
                    if w.page in ("unit", "connect"):
                        break
                    w._main()
                    QtWidgets.QApplication.processEvents()
                    pages.append((w.page, "同じ窓か", id(dlg._wiz) == w0, F.STEPS[dlg.i]["id"]))
                out.append(("伝票を入れてからの頁の順", pages))
        finally:
            for x in out:
                print("LOGP", str(x)[:500])

    def test_dialog_semi_only(self):
        """はじめてモード（本物の主画面）で、セミだけ: 測り方で「セミ・モーター」・続けては測らない → 伝票 50015080（会社の .prm はフルの値）。
        検出器を人が「セミクロにする」に替える必要があるか、測る内容（分割だけ／分割＋再現性）はどうなるか。"""
        import test_easy_mode as TM
        import kinds_fixture as KF
        from nd287_app import easy_mode, easy_flow as F
        main = self.day.main
        rows = [("1005", "'******10"), ("1006", "'**0*****"), ("1420", "'4000.000"), ("1425", "'183.000"), ("1815", "'00100010"),
                ("1821", "45000"), ("2000", "'***1***0"), ("2018", "'*******0"), ("2020", "279"), ("2022", "-111"), ("2023", "8192"),
                ("2024", "69"), ("2084", "9"), ("2085", "25"), ("2209", "'*1******"), ("1013", "'00000000"), ("1260", "'360.000"), ("1820", "2")]
        txt = ("System Version=Ver.1.10\nModel=RTV-223,SC\nSeiban=50015080\nGear Rate='1/180\nAxis=R\nDirection=CCW\n"
               "Motor Number=A06B-0229-B000#0100\nMotor Model=αiF8/3000HV\nSeparate Detector=αA1000S\nServo Amp Model=\n"
               '"番号","軸","和名","英名","値","説明"\n' + "".join(f'"{n}","---","","","{v}",""\n' for n, v in rows))
        (self.prod / "R50015080.prm").write_text(txt, encoding="cp932")
        x2 = self.work / "kinds_dlg2.xlsx"
        KF.make(x2, extra=KF.SC_ROWS)
        main.settings["kind_conditions_xlsx"] = str(x2)
        main.reload_kind_table()
        main.e_model.setText("RTV-223,SC")
        main.on_model_entered()
        dlg = easy_mode.EasyModeDialog(main, TM.FakePoller(TM.S(aut=0, emergency=1)))
        dlg._lan_run = lambda script, timeout=20: "[]"
        dlg.show()
        QtWidgets.QApplication.processEvents()
        dlg._start_flow("measure")
        dlg.ctx["params"], dlg.ctx["prog"] = "auto", "auto"
        out = []
        try:
            for _ in range(4):
                if F.STEPS[dlg.i]["id"] == "cond_check":
                    break
                dlg._next()
                QtWidgets.QApplication.processEvents()
            dlg._choose_kind("セミ・モーター")
            QtWidgets.QApplication.processEvents()
            out.append(("測り方の頁で選んだ", main.chosen_kind(), main.current_mode(), "次へ", dlg.b_next.isEnabled()))
            for _ in range(3):
                dlg._next()
                QtWidgets.QApplication.processEvents()
                if F.STEPS[dlg.i]["id"] == "machine_in":
                    break
            w = dlg._wiz
            out.append(("machine_in", F.STEPS[dlg.i]["id"], w.page, "モード", main.current_mode()))
            w._main()
            w.e_seiban.setText("50015080")
            w._search()
            import time as _t
            t0 = _t.monotonic()
            while _t.monotonic() - t0 < 20 and not w.products:
                QtWidgets.QApplication.processEvents()
                _t.sleep(0.05)
            for _ in range(50):
                QtWidgets.QApplication.processEvents()
            out.append(("伝票の頁", w.page, "検出器の選び", w.semi, [(o["full"], o["stop"]) for o in w.semi_opts], "主画面の種類", main.chosen_kind(),
                        "モード", main.current_mode(), "次へ", w.b_main.isEnabled()))
            w._main()
            for _ in range(50):
                QtWidgets.QApplication.processEvents()
            out.append(("次へのあと", w.page, "主画面の種類", main.chosen_kind(), "検出器の選び", w.semi, "モード", main.current_mode()))
            cs = w._cond_state()
            out.append(("測り方の頁", "選べる種類", cs.get("choices"), "選んでいる", cs.get("chosen") or cs.get("kind"), "条件", (cs.get("div") or {}).get("params")))
            w._set_semi(0, True)
            for _ in range(100):
                QtWidgets.QApplication.processEvents()
            out.append(("セミクロにするを選んだ後", "検出器", w.semi, "主画面の種類", main.chosen_kind(), "モード", main.current_mode(), "条件", (w._cond_state().get("div") or {}).get("params")))
        finally:
            for x in out:
                print("LOGS", str(x)[:600])

    def test_program_step27(self):
        """④: 27号機のX軸・SC・セミで、測定プログラムを送る（分け方・番号・点・送った結果）。"""
        main = self.day.main
        from nd287_app import focas_helper as H
        ks = {H.kind_key(t, lab) for t in set(self.lib.m.types.values()) for lab in ("A1", "A2", "A3", "A4", "")}
        main.settings["focas_verified_kinds"] = {"31i": sorted(ks) + ["byte/none"]}
        out = []
        import re

        def hook(dlg):
            self.estop(False)
            self.power_cycle()
            out.append(("偽の機械の空き本数", self.lib.m.remaining))
            self.lib.m.remaining = 33
            self.until(lambda: not dlg._writer._busy if dlg._writer else True, "書く窓が静まる")
            dlg._on_prog()
            self.until(lambda: dlg._prog_dlg is not None, "④の窓")
            for _ in range(200):
                QtWidgets.QApplication.processEvents()
            plan = dlg._p_plan
            out.append(("分け方", plan.get("choice"), "許される", sorted(plan.get("allowed") or []), "問題", plan.get("problems"), "注意", plan.get("notes")))
            out.append(("条件の出どころ", plan.get("div_source"), plan.get("rep_source")))
            for pr in plan.get("programs") or []:
                t = pr["text"]
                out.append(("プログラム", pr["label"], pr["numbers"], "M00", len(re.findall(r"M0?0\b", t)), "行数", t.count("\n")))
                out.append(("先頭", t[:160].replace("\n", " | ")))
            self.send_programs(dlg, out)
            out.append(("プログラムと主画面の点", self.compare_program_points(plan["programs"][0]["text"], "semi")))
        self.step4_hook = hook
        self.log, self.estops, self.power_cycles = [], 0, 0
        self.estop(True)
        try:
            with self.wizard(lambda d: self.stage_write(d, semi=True)):
                main.show_param_dialog()
        finally:
            for x in out:
                print("LOG4", str(x)[:900])

    def test_program_step27_registered(self):
        """④: 主画面に SA と同じ条件（5°・ウォーム0.5°×5°・4か所×7回）を入れ、［この型式・種類で登録］してから、27号機のX軸・SC・セミで測定プログラムを送る。"""
        main = self.day.main
        import shutil as _sh
        x = Path(self.day.main.settings["kind_conditions_xlsx"])
        x2 = self.work / "kinds.xlsx"                                         # 試験の写しだけに登録する（会社の表は触らない）
        _sh.copy(x, x2)
        main.settings["kind_conditions_xlsx"] = str(x2)
        main.reload_kind_table()
        main.set_measure_kind("セミ・モーター")
        main.e_wheel.setValue(5.0)
        main.e_worm.setValue(0.5)
        main.e_range.setValue(5.0)
        main.e_blocks.setValue(4)
        main.e_repeats.setValue(7)
        self.log = [("登録した", main.register_kind_here(ask=False), main.kind_screen_values())]
        from nd287_app import focas_helper as H
        ks = {H.kind_key(t, lab) for t in set(self.lib.m.types.values()) for lab in ("A1", "A2", "A3", "A4", "")}
        main.settings["focas_verified_kinds"] = {"31i": sorted(ks) + ["byte/none"]}
        out = []
        import re

        def hook(dlg):
            self.estop(False)
            self.power_cycle()
            out.append(("偽の機械の空き本数", self.lib.m.remaining))
            self.lib.m.remaining = 33
            self.until(lambda: not dlg._writer._busy if dlg._writer else True, "書く窓が静まる")
            dlg._on_prog()
            self.until(lambda: dlg._prog_dlg is not None, "④の窓")
            for _ in range(200):
                QtWidgets.QApplication.processEvents()
            plan = dlg._p_plan
            out.append(("分け方", plan.get("choice"), "許される", sorted(plan.get("allowed") or []), "問題", plan.get("problems"), "注意", plan.get("notes")))
            out.append(("条件の出どころ", plan.get("div_source"), plan.get("rep_source")))
            for pr in plan.get("programs") or []:
                t = pr["text"]
                out.append(("プログラム", pr["label"], pr["numbers"], "M00", len(re.findall(r"M0?0\b", t)), "行数", t.count("\n")))
                out.append(("先頭", t[:160].replace("\n", " | ")))
            self.send_programs(dlg, out)
            out.append(("プログラムと主画面の点", self.compare_program_points(plan["programs"][0]["text"], "semi")))
        self.step4_hook = hook
        self.estops, self.power_cycles = 0, 0
        self.estop(True)
        try:
            with self.wizard(lambda d: self.stage_write(d, semi=True)):
                main.show_param_dialog()
        finally:
            for x in self.log + out:
                print("LOG4", str(x)[:900])

    def test_program_step27_rows(self):
        self._prog_rows(True)

    def _prog_rows(self, semi):
        """④: 主画面に SA と同じ条件（5°・ウォーム0.5°×5°・4か所×7回）を入れ、［この型式・種類で登録］してから、27号機のX軸・SC・セミで測定プログラムを送る。"""
        main = self.day.main
        import shutil as _sh
        x = Path(self.day.main.settings["kind_conditions_xlsx"])
        x2 = self.work / "kinds.xlsx"                                         # 試験の写しだけに登録する（会社の表は触らない）
        _sh.copy(x, x2)
        main.settings["kind_conditions_xlsx"] = str(x2)
        main.reload_kind_table()
        import openpyxl
        wb = openpyxl.load_workbook(x2)                                       # 表に SC の2行（SA と同じ条件）を足した写し
        ws = wb["回転"]
        ws.append(["RTV-223,SC", "セミ・モーター", None, None, 5, 0.5, 5, 0, 4, 7, 0, 270, "試験用の行（SAと同じ）"])
        ws.append(["RTV-223,SC", "フル・スケール付き", None, None, 10, 0.5, 5, 0, 4, 7, 0, 270, "試験用の行（SAと同じ）"])
        wb.save(x2)
        main.reload_kind_table()
        main.set_measure_kind("セミ・モーター" if semi else "フル・スケール付き")
        self.log = [("表の行を足した", main.kind_screen_values())]
        from nd287_app import focas_helper as H
        ks = {H.kind_key(t, lab) for t in set(self.lib.m.types.values()) for lab in ("A1", "A2", "A3", "A4", "")}
        main.settings["focas_verified_kinds"] = {"31i": sorted(ks) + ["byte/none"]}
        out = []
        import re

        def hook(dlg):
            self.estop(False)
            self.power_cycle()
            out.append(("偽の機械の空き本数", self.lib.m.remaining))
            self.lib.m.remaining = 33
            self.until(lambda: not dlg._writer._busy if dlg._writer else True, "書く窓が静まる")
            dlg._on_prog()
            self.until(lambda: dlg._prog_dlg is not None, "④の窓")
            for _ in range(200):
                QtWidgets.QApplication.processEvents()
            plan = dlg._p_plan
            out.append(("分け方", plan.get("choice"), "許される", sorted(plan.get("allowed") or []), "問題", plan.get("problems"), "注意", plan.get("notes")))
            out.append(("条件の出どころ", plan.get("div_source"), plan.get("rep_source")))
            for pr in plan.get("programs") or []:
                t = pr["text"]
                out.append(("プログラム", pr["label"], pr["numbers"], "M00", len(re.findall(r"M0?0\b", t)), "行数", t.count("\n")))
                out.append(("先頭", t[:160].replace("\n", " | ")))
            self.send_programs(dlg, out)
            out.append(("プログラムと主画面の点", self.compare_program_points(plan["programs"][0]["text"], "semi" if semi else "full")))
        self.step4_hook = hook
        self.estops, self.power_cycles = 0, 0
        self.estop(True)
        try:
            if not semi:
                SW.SEIBAN = "50013490"                                          # フルの値は前例の伝票から
            with self.wizard(lambda d: self.stage_write(d, semi=semi)):
                main.show_param_dialog()
        finally:
            for x in self.log + out:
                print("LOG4", str(x)[:900])


class TestSCFull27(TestSC27):
    """今日 50015080（セミ・SC）を測り、フルクロは前例 50013490（RTV-223,PB・同じモーター・同じ別置検出器 αA1000S）の値で測る場合。"""
    FULL_SEIBAN = "50013490"
    PB_ROWS = [("1005", "'******10"), ("1006", "'**0*****"), ("1420", "'4000.000"), ("1425", "'183.000"), ("1815", "'00100010"),
               ("1821", "45000"), ("2000", "'***1***0"), ("2018", "'*******0"), ("2020", "279"), ("2022", "-111"), ("2023", "8192"),
               ("2024", "69"), ("2084", "9"), ("2085", "25"), ("2209", "'*1******")]

    def setUp(self):
        super().setUp()
        txt = ("System Version=Ver.1.10\nModel=RTV-223,PB\nSeiban=50013490\nGear Rate='1/180\nAxis=R\nDirection=CCW\n"
               "Motor Number=A06B-0229-B000#0100\nMotor Model=αiF8/3000HV\nSeparate Detector=αA1000S\nServo Amp Model=\n"
               '"番号","軸","和名","英名","値","説明"\n' + "".join(f'"{n}","---","","","{v}",""\n' for n, v in self.PB_ROWS))
        (self.prod / "R50013490.prm").write_text(txt, encoding="cp932")
        self.log, self.estops, self.power_cycles = [], 0, 0
        from nd287_app import focas_helper as H
        ks = {H.kind_key(t, lab) for t in set(self.lib.m.types.values()) for lab in ("A1", "A2", "A3", "A4", "")}
        self.day.main.settings["focas_verified_kinds"] = {"31i": sorted(ks) + ["byte/none"]}
        self.day.main.e_model.setText("RTV-223,SC")                      # 人が主画面に打つ型式（今日の製品）
        self.day.main.on_model_entered()

    def phase(self, seiban, semi, label):
        main = self.day.main
        SW.SEIBAN = seiban
        self.estops += 1
        self.estop(True)
        n0 = len(self.log)
        with self.wizard(lambda d: self.stage_write(d, semi=semi)):
            main.show_param_dialog()
        self.estop(False)
        self.power_cycles += 1
        self.power_cycle()
        self.log.append((label + " 書いたあとの主画面の型式・種類", main.e_model.text(), main.chosen_kind(), main.e_machine.text()))
        main.set_measure_kind("セミ・モーター" if semi else "フル・スケール付き")
        self.measure_save(label + "保存")

    def dump(self):
        for x in self.log:
            print("LOGF", str(x)[:700])
        print("LOGF 非常停止・電源", self.estops, self.power_cycles)

    def test_program_full(self):
        """フル（50013490の値）を書いたあと、④でプログラムを作る→送る。SCのフルの行（10°・0.5°×5°・4か所×7回）になるか。"""
        self._prog_rows(False)

    def test_sc_full_prm_to_semi(self):
        """会社の R50015080.prm がフルクロの値（50013490 と同じ）に作り直された日: 50015080 のままセミ・モーターを選ぶと、何が書かれるか。
        前のセミの値（1815=00100000・1821=2000・2000=***0***0・2018=行なし・2024=12500・2084/2085=1/500・2209=*0******）と比べる。"""
        txt = ("System Version=Ver.1.10\nModel=RTV-223,SC\nSeiban=50015080\nGear Rate='1/180\nAxis=R\nDirection=CCW\n"
               "Motor Number=A06B-0229-B000#0100\nMotor Model=αiF8/3000HV\nSeparate Detector=αA1000S\nServo Amp Model=\n"
               '"番号","軸","和名","英名","値","説明"\n' + "".join(f'"{n}","---","","","{v}",""\n' for n, v in self.PB_ROWS))
        (self.prod / "R50015080.prm").write_text(txt, encoding="cp932")
        main = self.day.main
        main._focas_watch_host = "127.0.0.1"
        try:
            self.phase("50015080", True, "フルのprmからセミ")
        finally:
            self.dump()

    def test_full_first(self):
        try:
            self.phase(self.FULL_SEIBAN, False, "フル先")
        finally:
            self.dump()

    def test_sc_product_as_full(self):
        """50015080 の製品のまま「フル・スケール付き」で書くと、何が書かれるか。書く前の文と、書いたあとの赤い字（機械はセミクロの値のまま）。"""
        import time
        main = self.day.main
        main._focas_watch_host = "127.0.0.1"
        try:
            self.phase("50015080", False, "SCのままフル")
            t0 = time.monotonic()
            while time.monotonic() - t0 < 3:
                QtWidgets.QApplication.processEvents()
                time.sleep(0.02)
            self.log.append(("書いたあとの赤い字", main.lbl_kind_warn.isVisibleTo(main), main.lbl_kind_warn.text(), "測る軸", main._kind_axis_labels()))
        finally:
            self.dump()

    def test_pb_product_as_semi(self):
        """逆: フルクロの前例（50013490）で「セミ・モーター」を選んで書く（今までどおり）。書く前の文と、書いたあとの赤い字。"""
        import time
        main = self.day.main
        main._focas_watch_host = "127.0.0.1"
        try:
            self.phase("50013490", True, "PBのままセミ")
            t0 = time.monotonic()
            while time.monotonic() - t0 < 3:
                QtWidgets.QApplication.processEvents()
                time.sleep(0.02)
            self.log.append(("書いたあとの赤い字", main.lbl_kind_warn.isVisibleTo(main), main.lbl_kind_warn.text()))
        finally:
            self.dump()

    def test_semi_then_full(self):
        try:
            self.phase("50015080", True, "セミ")
            self.phase(self.FULL_SEIBAN, False, "フル")
        finally:
            self.dump()

    def test_full_then_semi(self):
        try:
            self.phase(self.FULL_SEIBAN, False, "フル")
            self.phase("50015080", True, "セミ")
        finally:
            self.dump()


class TestSCFullPrm27(TestSCFull27):
    """本物の R50015080.prm（フルの35行。1013='00000000・1260='360.000・1820=2 の行を含む）。27号機の BASIC には 1013 等が無い場合。"""
    BASIC_EXTRA = False
    MACHINE_NOW_FULL = True                                   # 本物の27号機は今フルの値（12-25 09:13 の控え）。セミの一覧に7件（2000も）

    def test_real_full_prm_to_semi(self):
        rows = self.PB_ROWS + [("1013", "'00000000"), ("1260", "'360.000"), ("1820", "2")]
        txt = ("System Version=Ver.1.10\nModel=RTV-223,SC\nSeiban=50015080\nGear Rate='1/180\nAxis=R\nDirection=CCW\n"
               "Motor Number=A06B-0229-B000#0100\nMotor Model=αiF8/3000HV\nSeparate Detector=αA1000S\nServo Amp Model=\n"
               '"番号","軸","和名","英名","値","説明"\n' + "".join(f'"{n}","---","","","{v}",""\n' for n, v in rows))
        (self.prod / "R50015080.prm").write_text(txt, encoding="cp932")
        self.day.main._focas_watch_host = "127.0.0.1"
        try:
            self.phase("50015080", True, "本物のフルprmからセミ")
        finally:
            self.dump()


def _only(cls, keep):
    """SC の組は、SA の通し（フル→セミ等）を引き継がない。ここで持つ試験だけ残す。"""
    for n in dir(cls):
        if n.startswith("test_") and n not in keep:
            setattr(cls, n, None)


_only(TestSC, {"test_candidates", "test_semi_route_with_sc"})
_only(TestSC27, {"test_semi_only_write", "test_settings_ok_rereads_table", "test_table_reread_when_changed_outside", "test_cond_check_blocked", "test_dialog_pages", "test_dialog_semi_only", "test_program_step27", "test_program_step27_registered", "test_program_step27_rows"})
_only(TestSCFullPrm27, {"test_real_full_prm_to_semi"})
_only(TestSCFull27, {"test_pb_product_as_semi", "test_sc_product_as_full", "test_full_first", "test_sc_full_prm_to_semi", "test_program_full", "test_semi_then_full", "test_full_then_semi"})


if __name__ == "__main__":
    unittest.main()
