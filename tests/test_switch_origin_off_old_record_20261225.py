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


class TestSecondStartWithOldRecord(T.PanelFlow):
    """1352 の古い記録（セミ側 #5=1）が控えに残ったまま、新しい版（原点OFF）で、もう一度フルから始める。"""
    locals().update({k: None for k in dir(T.PanelFlow) if k.startswith("test_")})

    def _again(self, same_seiban):
        import json
        from nd287_app import easy_switch as ES
        self.first_full()
        f = list((self.work / "控え" / ES.FOLDER).glob("*.json"))[0]
        old = json.loads(f.read_text(encoding="utf-8"))
        old["marker"] = "OLD-1352"
        if not same_seiban:
            old["seiban"] = "50000001"
        name = f.name
        text = json.dumps(old, ensure_ascii=False)
        self.setUp()                                                   # 機械・控えをまっさらにして、2回目のフルから
        d = self.work / "控え" / ES.FOLDER
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_text(text, encoding="utf-8")
        p = mock.patch.object(_MP, "origin_pick", "off", create=True)
        p.start()
        self.addCleanup(p.stop)
        try:
            self.first_full()
        except AssertionError as e:
            if "00000010" not in str(e):                                # 原点OFFで #5 を 0 で書いた違いだけは、よい
                raise
        return json.loads((d / name).read_text(encoding="utf-8"))

    def test_other_seiban_record_is_rebuilt_with_bit5_off(self):
        rec = self._again(False)
        self.assertNotEqual(rec.get("marker"), "OLD-1352", "古い記録のまま")
        self.assertEqual(str(rec["values"]["semi"]["1815"])[2], "0", rec["values"]["semi"]["1815"])

    def test_same_seiban_record_is_rebuilt_with_bit5_off(self):
        rec = self._again(True)
        self.assertEqual(str(rec["values"]["semi"]["1815"])[2], "0", (rec.get("marker"), rec["values"]["semi"]["1815"]))


if __name__ == "__main__":
    unittest.main()
