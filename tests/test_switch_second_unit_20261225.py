# -*- coding: utf-8 -*-
"""同じ伝票（同じ型式）で、2台目をフルから始めてセミへ切り替える（原点OFF・2026-12-25）。
1台目の切替の記録が残っていても、2台目は2台目の記録で切り替わり、書く 1815 の #5 は 0 のまま。偽物の機械。実機は未確認。"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import test_easy_switch as T                          # noqa: E402
from nd287_app import easy_switch as ES               # noqa: E402
from nd287_app.easy_machine_in_ui import MachineInPanel as _MP  # noqa: E402

FULL_OFF = {**T.FULL, 1815: "00000010"}        # 原点OFF: #5(APC)=0 で書いたフルの値
SEMI_OFF = {**T.SEMI, 1815: "00000000"}


class TestSecondUnit(T.PanelFlow):
    locals().update({k: None for k in dir(T.PanelFlow) if k.startswith("test_")})

    def off(self):
        p = mock.patch.object(_MP, "origin_pick", "off", create=True)
        p.start()
        self.addCleanup(p.stop)

    def full_from_start(self):
        p = self.panel()
        self.to_decide(p, choose=False)
        p._main()
        self.write_and_read(p)
        return p

    def test_second_unit_from_full_then_semi_keeps_bit5_zero(self):
        self.off()
        start = {no: self.machine(no) for no in T.FULL}                       # 機械がフルになる前の値（2台目の元にする）
        self.full_from_start()                                                  # 1台目: フルを書く
        self.assertEqual(self.now7(), FULL_OFF)
        p = self.switch_panel("semi")
        p._main()
        self.write_and_read(p)                                                  # 1台目: セミへ切替
        self.assertEqual(self.now7(), SEMI_OFF, self.now7())
        # 2台目: 別の機械（機械ごとの番号が違う）が、フルの前の値から始まる
        self.lib.m.cnc_id = [0x3C7B5D01, 0x11111111, 0x22222222, 0x33333333]
        for no, v in start.items():
            self.lib.m.set_param(no, "A3", v)
        self.full_from_start()                                                  # 2台目: フルを書く（新しい記録）
        self.assertEqual(self.now7(), FULL_OFF)
        files = list((self.work / "控え" / ES.FOLDER).glob("*.json"))
        self.assertEqual(len(files), 2, files)                                  # 1台目と2台目の記録が別々
        p2 = self.switch_panel("semi")
        p2._main()
        self.assertEqual(p2.page, "write", p2._sw_error)
        self.write_and_read(p2)                                                 # 2台目: セミへ切替
        self.assertEqual(self.now7(), SEMI_OFF, self.now7())
        self.assertEqual(self.machine(1815)[2], "0")                            # #5 は 0 のまま

    def test_same_machine_second_unit_after_1352_record_and_hand_zeroed_bit5(self):
        """1台目は 1352（原点ON相当）でフル→セミまで済み、記録のセミ側は 1815=00100000。人が #5 を 0 にした機械（1815=00000000）から、
        同じ27号機・同じ軸・同じ伝票の2台目（機番だけ違う）をフルから書いて、セミへ切り替える。"""
        on = mock.patch.object(_MP, "origin_pick", "on", create=True)             # 1352 の動き
        on.start()
        self.first_full()
        p = self.switch_panel("semi")
        p._main()
        self.write_and_read(p)
        self.assertEqual(self.machine(1815), "00100000")
        old = {int(k): v for k, v in self.record()["values"]["semi"].items()}
        self.assertEqual(old[1815], "00100000")                                   # 記録のセミ側は #5=1
        on.stop()
        self.lib.m.set_param(1815, "A3", "00000000")                              # 人が #5 を 0 にした
        self.off()                                                                # 新しい版の初め: 原点OFF
        self.full_from_start()                                                    # 2台目: フルを書く
        self.assertEqual(self.machine(1815), "00000010", self.now7())             # #5 は 0 のまま
        self.assertEqual(self.now7(), FULL_OFF)
        p2 = self.switch_panel("semi")                                            # 古い記録が残っていても
        p2._main()
        self.assertEqual(p2.page, "write", p2._sw_error)
        self.write_and_read(p2)
        self.assertEqual(self.now7(), SEMI_OFF, self.now7())
        self.assertEqual(self.machine(1815)[2], "0")


if __name__ == "__main__":
    unittest.main()
