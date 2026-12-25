# -*- coding: utf-8 -*-
"""かんたん作成④（プログラムを送る窓）: 赤い帯の下の「この機械では許す」。
許せるのは、位置を覚える電池（DS0306〜0308）と、送るプログラムで動かす軸の DS0300 だけ。その機械だけ。確認の窓なし。
2026-12-25 27号機: DS0300・DS0306 が出ていて、④で送れず ②③④ を回った。偽の機械。"""
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_wizard_step4 as T                                           # noqa: E402
from nd287_app import easy_flow, focas_ops                              # noqa: E402


class AllowAlarms(T.Step4Base):
    def pump(self, w, until, what, secs=30):
        t0 = time.monotonic()
        while time.monotonic() - t0 < secs:
            self.app.processEvents()
            if not w._prog_dlg._busy and until():
                return
            time.sleep(0.01)
        self.fail(what)

    def axis_no(self, w, d):
        names = [str(n).upper()[:1] for n in (d._ident or {}).get("axis_names") or []]
        used = easy_flow.program_axes(d._nc)
        self.assertTrue(used, "送るプログラムの軸が読めません")
        return names.index(used[0]) + 1, used[0], names

    def open(self, alarms):
        w = self.step4(scenario={"alarms": alarms}, settle=False)
        d = w._prog_dlg
        self.pump(w, lambda: d._connected and d._status is not None, "つながりません")
        return w, d

    def test_battery_and_product_axis_origin_can_be_allowed_then_sent(self):
        w, d = self.open([[100, 0, 0, "PARAMETER ENABLE SWITCH ON"]])
        ax, letter, names = self.axis_no(w, d)
        self.client.machine.alarms = [(100, 0, 0, "SW"), (300, 10, ax, "APC ALARM: NEED REF RETURN"), (306, 10, ax, "APC ALARM: BATTERY VOLTAGE 0")]
        d._poll()
        self.pump(w, lambda: not d.lbl_estop.isHidden(), "赤い帯が出ません")
        self.assertIn("許していないアラーム", d.lbl_estop.text())
        self.assertFalse(d.b_allow.isHidden())
        self.assertIn(f"{letter}軸の DS0300", d.b_allow.text())
        self.assertIn("DS0306", d.b_allow.text())
        self.assertFalse(d.b_write.isEnabled())
        w._tick_now_prog()
        self.assertIn("この機械では許す", w.now_raw)                    # 上の帯が、下のボタンを案内する
        d.b_allow.click()                                               # 確認の窓なし。1回押すだけ
        self.assertTrue(d.lbl_estop.isHidden())
        self.assertTrue(d.b_allow.isHidden())
        key = focas_ops.machine_key(d._ident["cnc_id"])
        self.assertEqual(sorted(self.settings["alarm_ignore"][key]), sorted(["DS0306", f"DS0300@{letter}"]))
        self.settle(w)
        self.pump(w, lambda: "differs" not in w._p_states.values(), "番号が決まりません")
        self.send(w)
        self.assertEqual(self.results(w), ["OK", "OK"])
        self.assertFalse(w.b_measure.isHidden())

    def test_other_axis_origin_and_other_alarms_stay_blocked(self):
        w, d = self.open([[100, 0, 0, "SW"]])
        ax, letter, names = self.axis_no(w, d)
        other = next(i + 1 for i, n in enumerate(names) if n != letter)
        self.client.machine.alarms = [(100, 0, 0, "SW"), (300, 10, other, "APC ALARM: NEED REF RETURN")]
        d._poll()
        self.pump(w, lambda: not d.lbl_estop.isHidden(), "赤い帯が出ません")
        self.assertTrue(d.b_allow.isHidden())                           # 製品の軸ではない DS0300 は、許すボタンを出さない
        # 製品の軸の DS0300 を許したあとでも、ほかの軸の DS0300 が混ざれば止める
        focas_ops.program_allow_add(self.settings, d._ident["cnc_id"], [f"DS0300@{letter}"])
        self.client.machine.alarms = [(100, 0, 0, "SW"), (300, 10, ax, "x"), (300, 10, other, "y")]
        d._poll()
        self.pump(w, lambda: True, "")
        self.assertFalse(d.lbl_estop.isHidden())
        self.assertTrue(d.b_allow.isHidden())

    def test_allowed_only_on_that_machine_and_not_for_param_writes(self):
        s = {"alarm_ignore": {}}
        focas_ops.program_allow_add(s, "AAAA", ["DS0306", "DS0300@X"])
        al = [{"code": "DS0300", "axis": 1}, {"code": "DS0306", "axis": 1}]
        self.assertIn("DS0300", focas_ops.program_allowed_codes(s, "AAAA", al, ["X", "Y"]))
        self.assertIn("DS0306", focas_ops.program_allowed_codes(s, "AAAA", al, ["X", "Y"]))
        self.assertEqual(focas_ops.program_allowed_codes(s, "BBBB", al, ["X", "Y"]), tuple(focas_ops.DEFAULT_ALLOWED_ALARMS))
        self.assertNotIn("DS0300", focas_ops.param_allowed_codes(s))    # パラメータを書く点検は今までどおり
        self.assertNotIn("DS0306", focas_ops.param_allowed_codes(s))
        self.assertEqual(focas_ops.program_allow_candidates(s, "", al, ["X"], ["X"]), [])   # 機械の番号が読めなければ出さない


if __name__ == "__main__":
    unittest.main()
