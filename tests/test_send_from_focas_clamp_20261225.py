# -*- coding: utf-8 -*-
"""「機械と直接つなぐ」→「制御装置へ送る」で、クランプ入りのプログラムのクランプ M 番号が、つないだ号機と軸から自動で入るか（2026-12-25）。偽の機械。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_send_from_focas_20261225 as T                # noqa: E402


class TestSendFromFocasClamp(T.TestSendFromFocasDialog):
    locals().update({k: None for k in dir(T.TestSendFromFocasDialog) if k.startswith("test_")})

    def test_clamp_m_numbers_follow_the_connected_unit_and_axis(self):
        w, d = self._setup()
        d.settings["fanuc_clamp_enabled"] = True
        w.settings["fanuc_clamp_enabled"] = True
        p = d._send_panel
        d.show()
        d.b_connect.click()
        self.assertTrue(self._wait(lambda: d._connected and not d._busy))
        for i in range(d.cmb_unit.count()):                      # 23号機を選ぶ
            if str(d.cmb_unit.itemData(i)) == "23":
                d.cmb_unit.setCurrentIndex(i)
        self.assertEqual(p._nc, b"", "軸を選ぶまでは作らない")             # 軸を選んでいない
        cb = d.cmb_send_axis
        self.assertGreaterEqual(cb.findData("Y"), 0, [cb.itemText(i) for i in range(cb.count())])
        cb.setCurrentIndex(cb.findData("Y"))                           # 軸を選ぶ（選ぶと作り直される）
        d._refresh_send_job()
        text = p._nc.decode("latin-1") if isinstance(p._nc, (bytes, bytearray)) else str(p._nc)

        self.assertIn("M22\n", text, "号機・軸から M22 が入っていない")
        self.assertIn("M23\n", text)
        self.assertNotIn("M10\n", text)
        self.assertIn("Y", text.split("G91")[1][:20], "軸の文字が選んだ軸になっていない")


if __name__ == "__main__":
    unittest.main()
