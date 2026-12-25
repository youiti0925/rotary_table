# -*- coding: utf-8 -*-
"""1352 で用意した切替の記録（セミ側の 1815 が 00100000＝#5=1）が残ったまま、原点OFFで切り替える（2026-12-25）。
古い記録の値で #5=1 を書いてしまわないか・行き止まりにならないかを見る。偽物の機械。実機は未確認。"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import test_easy_switch as T                          # noqa: E402
from nd287_app.easy_machine_in_ui import MachineInPanel as _MP  # noqa: E402


class TestOldRecordOriginOff(T.PanelFlow):
    locals().update({k: None for k in dir(T.PanelFlow) if k.startswith("test_")})

    def origin_off(self):
        """フルを書いた（記録を作った）あとで、新しい版の初め＝原点確立しない、にする。"""
        p = mock.patch.object(_MP, "origin_pick", "off", create=True)
        p.start()
        self.addCleanup(p.stop)

    def test_old_record_with_bit5_on_does_not_write_bit5_when_origin_off(self):
        self.first_full()
        self.origin_off()
        rec = self.record()
        self.assertEqual({int(k): v for k, v in rec["values"]["semi"].items()}[1815], "00100000")   # 1352 の記録と同じ（#5=1）
        w = self.writes()
        p = self.switch_panel()
        p._main()
        self.assertEqual(p.page, "write", p._sw_error)
        self.assertEqual(self.writes(), w)
        self.write_and_read(p, ds0300=False)
        self.assertEqual(self.machine(1815)[2], "0", self.machine(1815))      # #5 は 0 のまま（古い記録の #5=1 を書かない）

    def test_old_record_and_a_hand_zeroed_bit5_is_not_a_dead_end(self):
        self.first_full()
        self.origin_off()
        self.lib.m.set_param(1815, "A3", "00000010")                  # 人が #5 を 0 にしてから切替
        p = self.switch_panel()
        p._main()
        self.assertEqual(p.page, "write", p._sw_error)
        self.write_and_read(p, ds0300=False)
        self.assertEqual(self.machine(1815)[2], "0", self.machine(1815))


if __name__ == "__main__":
    unittest.main()


if __name__ == "__main__":
    unittest.main()
