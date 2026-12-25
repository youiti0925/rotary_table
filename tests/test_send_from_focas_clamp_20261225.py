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

    def _connected(self, clamp=True, kind="セミ・モーター"):
        w, d = self._setup()
        w.kind_by_axis[bool(w.is_tilt())] = kind                  # 主画面で選んだ測る種類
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
        self._pick(d, "35", "Y")                                   # 35号機も同じ表（ゆうさん 12-25「同じ」）
        self.assertIn("M22\nG04X1.\nM80\nM23\n", self._text(d))
        self.assertNotIn("未確認", d.lbl_send_note.text())

    def test_full_and_semi_give_different_numbers_and_read_back(self):
        """23号機のY軸: フルクロは M41/M23、セミクロは M22/M23（ゆうさん 12-25）。つないだ機械へ送って読み戻しまで合う。"""
        for kind, want in (("フル・スケール付き", "M41\nG04X1.\nM80\nM23\n"), ("セミ・モーター", "M22\nG04X1.\nM80\nM23\n")):
            w, d = self._connected(kind=kind)
            self._pick(d, "23", "Y")
            text = self._text(d)
            self.assertIn(want, text, kind)
            self.assertNotIn("M10", text)
            self.assertIn("フルクロ: 締めてサーボオフ" if "フル" in kind else "セミクロ: 締めるだけ", d.lbl_send_note.text())
            # ウォームはクランプしない（初めの値）: ウォームの区間に M41/M22 が無く、M80 の数は同じ
            worm = text.split("(WORM CW)")[1].split("(--- SAIGEN")[0]
            self.assertNotIn(want.split("\n")[0] + "\n", worm)
            self.assertIn("G04X1.\nM80\n", worm)
            self.assertIn(want.split("\n")[0] + "\n", text.split("(WORM CW)")[0])      # ホイールにはある
            d.close()

    def test_unknown_kind_is_not_sent(self):
        w, d = self._connected(kind="")
        self._pick(d, "23", "Y")
        self.assertEqual(d._send_panel._nc, b"")
        self.assertIn("測る種類", d.lbl_send_note.text())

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
        d._send_clamp = ("M60", "M61", "semi")
        d._send_learn({"items": [{"written": True, "match": True}]})
        self.assertEqual(d.settings["clamp_mcodes_learned"], {"23|X|semi": ["M60", "M61"]})
        self._pick(d, None, "X")
        d._refresh_send_job()
        self.assertIn("M60\n", self._text(d))


if __name__ == "__main__":
    unittest.main()
