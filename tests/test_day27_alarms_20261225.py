# -*- coding: utf-8 -*-
"""12-25 の27号機と同じ形で、通常の「受注番号から かんたん作成」を①〜保存まで通す（偽物の機械・偽物の表示器。実機は未確認）。
伝票 50015080（RTV-223,SC。会社の .prm はフルクロの値）・27号機 X軸・フルクロ。
1回目: アラームが消えた状態で、書く→電源入れ直し→測る→保存。
2回目: X軸にもうフルの値が入っていて、SW0100・DS0300（X）・DS0306（X）が出ている・非常停止を押してある状態で、
       ③は0件で「続けてプログラムを送る」→ 非常停止を解除 → ④の赤い帯の下「この機械では許す」→ 送る → 測定へ → 測る → 保存。
"""
import os
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets                                              # noqa: E402
import test_swap_whole as SW                                               # noqa: E402
import test_rtv223_normal_day as ND                                        # noqa: E402

DS300_X = (300, 10, 1, "APC ALARM: NEED REF RETURN")
DS306_X = (306, 10, 1, "APC ALARM: BATTERY VOLTAGE 0")


class Day27WithAlarms(ND.TestSCFull27):
    locals().update({k: None for k in dir(ND.TestSCFull27) if k.startswith("test_")})

    def setUp(self):
        super().setUp()
        txt = ("System Version=Ver.1.10\nModel=RTV-223,SC\nSeiban=50015080\nGear Rate='1/180\nAxis=R\nDirection=CCW\n"
               "Motor Number=A06B-0229-B000#0100\nMotor Model=αiF8/3000HV\nSeparate Detector=αA1000S\nServo Amp Model=\n"
               '"番号","軸","和名","英名","値","説明"\n' + "".join(f'"{n}","---","","","{v}",""\n' for n, v in self.PB_ROWS))
        (self.prod / "R50015080.prm").write_text(txt, encoding="cp932")
        self.day.main._focas_watch_host = "127.0.0.1"

    def pump(self, n=100):
        for _ in range(n):
            QtWidgets.QApplication.processEvents()

    def second_pass(self, dlg):
        """③は0件 → ④で許す → 送る。"""
        log = self.log
        dlg._writer_auto = True
        dlg.resize(1280, 640)
        dlg.e_seiban.setText("50015080")
        dlg.search()
        dlg._on_wkind("フル・スケール付き")
        for f in dlg._files:
            f["chk"].setChecked(True)
        dlg.cmb_motor.setCurrentIndex(dlg.cmb_motor.findData("product"))
        dlg._update_candidates()
        i = next(k for k, (c, _a) in enumerate(dlg._cand) if str(c.unit) == self.UNIT)
        dlg.cmb_ctrl.setCurrentIndex(dlg.cmb_ctrl.findData(i))
        dlg._apply_mode()
        self.until(lambda: not getattr(dlg, "_semi_pending", False), "同じ型式の実物をさがす")
        _wp = mock.patch.object(QtWidgets.QMessageBox, "warning", lambda *a, **k: QtWidgets.QMessageBox.Yes)
        _wp.start()
        self.addCleanup(_wp.stop)
        dlg._on_next()
        dlg._on_next()
        for _ in range(3):
            if dlg._writer is None:
                dlg._on_next()
        w = dlg._writer
        self.until(lambda: w._connected and not w._busy, "つなぐ")
        self.until(lambda: w._wplan is not None and not w._busy, "アラームが出ていても、控えは自動（押さない）")
        self.pump()
        dlg._tick_now()
        n_items = len((w._wplan or {}).get("items") or [])
        log.append(("2回目 ③ 赤い帯", w.lbl_estop.text().replace("\n", " ")[:160]))
        log.append(("2回目 ③ 書く件数", n_items, "帯", dlg.now_kind, dlg.now_raw.replace("\n", " ")[:120], "次へのボタン", dlg._params_same))
        self.assertEqual(n_items, 0)
        self.assertEqual(dlg.now_kind, "done")
        self.assertTrue(dlg._params_same)
        # 非常停止を解除（アラームは出たまま）→ ④へ
        self.estop(False)
        self.lib.m.remaining = 33
        dlg._on_prog()
        self.until(lambda: dlg._prog_dlg is not None, "④の窓")
        d = dlg._prog_dlg
        self.until(lambda: d._connected and d._status is not None and not d._busy, "④ つなぐ")
        self.pump(200)
        dlg._tick_now_prog()
        log.append(("2回目 ④ 赤い帯", d.lbl_estop.text().replace("\n", " ")[:200]))
        log.append(("2回目 ④ 上の帯", dlg.now_kind, dlg.now_raw.replace("\n", " ")[:220]))
        log.append(("2回目 ④ 許すボタン", not d.b_allow.isHidden(), d.b_allow.text()))
        self.assertIn("許していないアラーム", d.lbl_estop.text())
        self.assertFalse(d.b_allow.isHidden())
        self.assertIn("X軸の DS0300", d.b_allow.text())
        self.shot(dlg, "27号機_アラームあり_④_許す前")
        d.b_allow.click()                                               # 1回押すだけ（窓は出ない）
        self.assertTrue(d.lbl_estop.isHidden())
        out = []
        self.send_programs(dlg, out)
        for x in out:
            log.append(("2回目 ④",) + tuple(x))
        res = {n: (it.get("written"), it.get("match")) for n, it in dlg._p_results.items()}
        self.assertTrue(res and all(wr and ma for wr, ma in res.values()), res)
        log.append(("2回目 ④ 測定へ進むボタン", not dlg.b_measure.isHidden()))
        self.assertFalse(dlg.b_measure.isHidden())
        self.shot(dlg, "27号機_アラームあり_④_送った後")
        log.append(("2回目 機械に残っているアラーム", [a[:3] for a in self.lib.m.alarms]))

    def test_day(self):
        main = self.day.main
        try:
            # 1回目: アラームが消えた状態（SW0100 だけ）で ①〜保存
            self.phase("50015080", False, "1回目 アラームなし フル")
            n1 = len(self.log)
            # 2回目: フルの値が入ったまま、27号機の今日のアラーム
            self.lib.m.alarms = [SW.SW, DS300_X, DS306_X]
            self.estops += 1
            self.estop(True)
            SW.SEIBAN = "50015080"
            with self.wizard(self.second_pass):
                main.show_param_dialog()
            main.set_measure_kind("フル・スケール付き")
            self.MACHINE_NO = "50015081"                                # 2回目は別の機番（同じ名前の上書きにしない）
            self.measure_save("2回目 アラームあり フル 保存")
            saved = self.log[-1]
            self.assertIn("50015081C.csv", saved[1], saved)
            self.assertGreater(len(self.log), n1)
        finally:
            self.dump()


if __name__ == "__main__":
    import unittest
    unittest.main()
