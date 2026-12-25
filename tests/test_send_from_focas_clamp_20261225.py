# -*- coding: utf-8 -*-
"""「機械と直接つなぐ」→「制御装置へ送る」: 動かす軸は選んだ軸（設定の残りの Z では作らない）。クランプのM番号は、つないだ号機と軸から自動で入る
（23号機のY軸なら M22/M23）。軸が決まらない・M番号が未登録なら、送らずに一行で理由を出す。偽の機械。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_send_from_focas_20261225 as T                # noqa: E402


class TestSendFromFocasClamp(T.TestSendFromFocasDialog):
    locals().update({k: None for k in dir(T.TestSendFromFocasDialog) if k.startswith("test_")})

    def _connected(self, clamp=True):
        w, d = self._setup()
        d.settings["fanuc_clamp_enabled"] = clamp
        w.settings["fanuc_clamp_enabled"] = clamp
        d.show()
        d.b_connect.click()
        self.assertTrue(self._wait(lambda: d._connected and not d._busy))
        return w, d

    def _pick(self, d, unit=None, axis=None):
        if unit is not None:
            d.cmb_unit.setCurrentIndex(d.cmb_unit.findData(unit))
        if axis is not None:
            d.cmb_send_axis.setCurrentIndex(d.cmb_send_axis.findData(axis))

    def _text(self, d):
        nc = d._send_panel._nc
        return (nc.decode("latin-1") if isinstance(nc, (bytes, bytearray)) else str(nc)).replace("\r", "")

    def test_clamp_m_numbers_follow_the_connected_unit_and_axis(self):
        w, d = self._connected()
        self.assertGreater(d.cmb_unit.findData("23"), 0)
        self._pick(d, "23", "Y")
        text = self._text(d)
        self.assertIn("M22\nG04X1.\nM80\nM23\n", text)
        self.assertIn("G91G00Y10.", text)                          # 動かす軸は選んだ Y（設定の Z ではない）
        self.assertNotIn("M10", text)
        self.assertIn("社内のMコード表", d.lbl_send_note.text())
        self._pick(d, None, "B")                                   # 軸を選び直すと番号も付いてくる
        self.assertIn("M16\nG04X1.\nM80\nM17\n", self._text(d))
        self._pick(d, "35", "Y")                                   # 根拠の無い号機: 空・送らない
        self.assertEqual(d._send_panel._nc, b"")
        self.assertIn("未登録", d.lbl_send_note.text())

    def test_axis_not_chosen_is_not_sent_with_leftover_z(self):
        w, d = self._connected(clamp=False)
        d.settings["fanuc_axis"] = "Z"
        self._pick(d, "23", "")
        self.assertEqual(d._send_panel._nc, b"")
        self.assertIn("動かす軸を選んでください", d.lbl_send_note.text())
        self._pick(d, None, "A")
        self.assertIn("G91G00A10.", self._text(d))
        self.assertNotIn("Z", self._text(d).split("(--- BUNKATSU")[0].replace("COUNTER RESET / SET 0 HERE", ""))

    def test_learned_value_after_sent(self):
        w, d = self._connected()
        self._pick(d, "23", "X")
        d._send_clamp = ("M60", "M61")
        d._send_learn({"items": [{"written": True, "match": True}]})
        self.assertEqual(d.settings["clamp_mcodes_learned"], {"23|X": ["M60", "M61"]})
        self._pick(d, None, "X")
        d._refresh_send_job()
        self.assertIn("M60\n", self._text(d))


if __name__ == "__main__":
    unittest.main()
