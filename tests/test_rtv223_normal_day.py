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


class TestNormalProductMotor(Whole):
    locals().update({k: None for k in dir(Whole) if k.startswith("test_")})

    swap = SW.TestNormal.swap                                              # 効率モードの入れ替えの窓の押し方（同じ）

    def stage_write(self, dlg, semi=False):
        dlg._writer_auto = True
        dlg.e_seiban.setText(SW.SEIBAN)
        dlg.search()
        for f in dlg._files:
            f["chk"].setChecked(True)
        dlg.cmb_motor.setCurrentIndex(dlg.cmb_motor.findData("product"))
        if semi:
            dlg.cmb_semi.setCurrentIndex(dlg.cmb_semi.findData("semi"))
        dlg._update_candidates()
        i = next(k for k, (c, _a) in enumerate(dlg._cand) if str(c.unit) == "23")
        dlg.cmb_ctrl.setCurrentIndex(dlg.cmb_ctrl.findData(i))
        dlg._apply_mode()
        if semi:
            dlg.cmb_semi.setCurrentIndex(dlg.cmb_semi.findData("semi"))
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
        self.log.append(("書く画面の中身", [(r[0], r[1], r[3], r[4]) for r in self._rows(w)]))
        self.write(w)
        self.log.append(("1回目の書きのあと", w.lbl_power.text() if hasattr(w, "lbl_power") else "", not w.b_continue.isHidden()))
        if not w.b_continue.isHidden():                                    # 2段書き: 電源入れ直し → 残りを書く
            self.power_cycles += 1                                         # 非常停止は押したまま（入れ直しても押したまま）
            self.lib.m.set_param(2000, "A3", "00000010")                    # 電源を入れ直すと、機械が DGPR を 1 に戻す
            self.lib.m.alarms = [SW.SW]
            w.b_continue.click()
            self.until(lambda: not w._busy, "つなぎ直して続ける")
            self.until(lambda: not w._busy and w._wplan is not None, "残りの一覧")
            self.log.append(("2段目の中身", [(r[0], r[1], r[3], r[4]) for r in self._rows(w)]))
            self.write(w)

    def _rows(self, w):
        t = w.tbl if hasattr(w, "tbl") else None
        if t is None:
            return [(i["no"], i["label"], "", "") for i in (w._wplan or {}).get("items", [])]
        return [[t.item(r, c).text() if t.item(r, c) else "" for c in range(t.columnCount())] for r in range(t.rowCount())]

    def measure_save(self, label):
        main = self.day.main
        main.e_machine.setText("50015179")
        main.e_operator.setText("試験")
        main.e_temp.setText("20")
        main._suffix_confirmed = True
        with mock.patch.object(QtWidgets.QMessageBox, "question", lambda *a, **k: QtWidgets.QMessageBox.Yes), \
                mock.patch.object(QtWidgets.QMessageBox, "information", lambda *a, **k: QtWidgets.QMessageBox.Ok), \
                mock.patch.object(QtWidgets.QMessageBox, "warning", lambda *a, **k: QtWidgets.QMessageBox.Ok):
            main.start()
            while main.seq is not None and not main.seq.done():
                main.take_manual()
            main.save()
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
