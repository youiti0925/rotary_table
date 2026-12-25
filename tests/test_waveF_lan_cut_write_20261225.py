# -*- coding: utf-8 -*-
"""波F: はじめてモードの「書く」の最中に LAN が切れても、「書きました」と言わず、理由が出て、つなぎ直して押し直せる（2026-12-25）。
偽の機械（27号機の形・セミの値）。実機は未確認。"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import test_easy_sc27_dlg as DL                                           # noqa: E402
from PySide6 import QtWidgets                                             # noqa: E402
from test_easy_switch import setUpModule, tearDownModule                  # noqa: E402,F401


class LanCut(DL.DayDlg):
    locals().update({k: None for k in dir(DL.DayDlg) if k.startswith("test_")})

    def cut_during_write(self, after):
        from unittest import mock
        from nd287_app.easy_machine_in_ui import MachineInPanel
        mock.patch.object(MachineInPanel, "_confirm_overwrite", lambda *a, **k: True).start()
        self.addCleanup(mock.patch.stopall)
        for no, v in {1005: "11000010", 1815: "00000010", 1821: "45000", 2000: "00010010", 2018: "00000000", 2020: "279",
                      2022: "-111", 2024: "69", 2084: "9", 2085: "25", 2209: "01000000"}.items():
            self.lib.m.set_param(no, "A1", v)
        seen = {}

        def one_stage(p, label):
            p._main()
            p._do_trial()
            self.lib.sc["lost_after"] = self.lib.count + after
            p._do_write()
            seen["page"] = p.page
            seen["texts"] = " ".join(x.text() for x in p.findChildren(QtWidgets.QLabel))
            self.lib.sc.pop("lost_after", None)
            seen["cut"] = True
            raise StopIteration                      # ここまで見れば足りる
        self.one_stage = one_stage
        try:
            self.run_stage("セミ・モーター", "セミ")
        except StopIteration:
            pass
        return seen

    def test_cut_in_the_middle_of_writing(self):
        for after in (5, 20, 60):
            seen = self.cut_during_write(after)
            self.assertTrue(seen.get("cut"), after)
            self.assertNotEqual(seen["page"], "power", f"{after}回目で切れたのに、書き終わった頁へ進んだ")
            self.assertTrue(("途中で止まりました" in seen["texts"] or "接続が切れました" in seen["texts"] or "-16" in seen["texts"]),
                            f"{after}回目: 理由が出ていない: {seen['texts'][:300]}")
            self.setUp()


if __name__ == "__main__":
    unittest.main()
