# -*- coding: utf-8 -*-
"""波F: はじめてモードの「プログラムを送る頁」で、非常停止が押されたまま着く → 赤い帯に理由と次にやる事が出る →
非常停止を戻して「もう一度確かめる」を押す → 同じ頁のまま送れて、最後まで入る（2026-12-25）。偽の機械。実機は未確認。"""
import os
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import test_easy_sc27_dlg as DL                                           # noqa: E402
import test_easy_nd287_day as ND                                          # noqa: E402
from PySide6 import QtWidgets                                             # noqa: E402
from test_easy_switch import setUpModule, tearDownModule                  # noqa: E402,F401


class Recheck(DL.DayDlg):
    locals().update({k: None for k in dir(DL.DayDlg) if k.startswith("test_")})

    def test_estop_on_program_page_then_released_and_recheck(self):
        from unittest import mock
        from nd287_app.easy_machine_in_ui import MachineInPanel
        mock.patch.object(MachineInPanel, "_confirm_overwrite", lambda *a, **k: True).start()
        self.addCleanup(mock.patch.stopall)
        for no, v in {1005: "11000011", 1815: "00000010", 1821: "45000", 2000: "00010010", 2018: "00000000", 2020: "279",
                      2022: "-111", 2024: "69", 2084: "9", 2085: "25", 2209: "01000000"}.items():
            self.lib.m.set_param(no, "A1", v)
        self.estop(True)                                   # 非常停止が押されたまま
        _d, w = self.run_stage("フル・スケール付き", "フル")
        self.assertEqual(w.page, "prog")
        self.assertFalse(w.b_main.isEnabled())
        texts = " ".join(x.text() for x in w.findChildren(QtWidgets.QLabel))
        self.assertIn("非常停止", texts)
        self.assertIn("非常停止をもどしてから送ります", texts)
        self.estop(False)
        btn = next((b for b in w.findChildren(QtWidgets.QPushButton) if b.text() == "もう一度確かめる"), None)
        self.assertIsNotNone(btn, "「もう一度確かめる」が出ていない")
        btn.click()
        t0 = time.monotonic()
        while time.monotonic() - t0 < 20 and not w.b_main.isEnabled():
            QtWidgets.QApplication.processEvents()
            time.sleep(0.05)
        self.assertTrue(w.b_main.isEnabled(), "非常停止を戻して確かめ直しても「送る」が押せない")
        w.sync = True
        w.env["axis_gate_ask"] = lambda g: True
        w._prog_do_send()
        self.assertTrue(ND.M_all_in(w))


if __name__ == "__main__":
    unittest.main()
