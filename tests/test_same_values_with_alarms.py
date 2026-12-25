# -*- coding: utf-8 -*-
"""書く窓: 機械にもう同じ値が入っていて、DS0300・電池のアラームが出ている（2026-12-25 27号機）。
控えを自動で取り、書く物 0 件と分かり、帯が「続けてプログラムを送る」を出す。偽の機械。"""
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_focas_write_dialog as B                                    # noqa: E402
from test_focas_write_dialog import setUpModule, tearDownModule         # noqa: E402,F401

DS = [[300, 10, 1, "APC ALARM: NEED REF RETURN"], [306, 10, 1, "APC ALARM: BATTERY VOLTAGE 0"]]


class SameValuesWithAlarms(B.WriteDialogBase):
    SCENARIO = {"alarms": [B.PWE] + DS}

    def settle(self, d):
        t0 = time.monotonic()
        while time.monotonic() - t0 < 30:
            self.app.processEvents()
            if not d._busy and d._backup is not None:
                self.app.processEvents()
                if not d._busy:
                    return
            time.sleep(0.01)
        self.fail("控えが自動で取られません")

    def test_auto_backup_and_next_is_offered(self):
        d0 = self.dialog()                                             # 機械の今の値を読むため、いちど手で控えを取る
        self.go(d0)
        raw = d0._raw
        from nd287_app import fanuc_param
        same = {no: str(fanuc_param.value_on_axis(raw, no, 4)) for no in self.VALUES}
        d0.close()
        import nd287_app.gui as G
        from nd287_app import param_build as P
        d = G.FocasWriteDialog(None, self.settings,
                               lambda raw, zero_scope="product", keep_motor=False, axis=None:
                               P.prepare(raw, same, axis=axis or 4, reference="", zero_params=(), zero_scope=zero_scope),
                               client_factory=lambda s: self.client, auto_backup=True)
        d._timer.setInterval(600000)
        d._warn = d._info = lambda t, x: None
        d.show()
        self.dialogs.append(d)
        d.b_connect.click()
        self.settle(d)                                                 # 赤い帯（アラーム）が出ていても、控えは自動で取る
        self.assertIn("許していないアラーム", d.lbl_estop.text())
        self.assertEqual(len(d._wplan["items"]), 0)
        g = d.guide_state()
        self.assertEqual((g["kind"], g["next"]), ("done", True), g["text"])
        self.assertIn("続けてプログラムを送る", g["text"])


if __name__ == "__main__":
    unittest.main()
