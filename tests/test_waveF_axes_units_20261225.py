# -*- coding: utf-8 -*-
"""波F: 軸 X・Z・A・B・C と、200V（23号機）・400V（27号機）で、波0と同じ流れ（ホイールだけクランプ・分割＋再現）を
プログラムの頁から送って、主画面で測って保存するまで（2026-12-25）。偽の機械。実機は未確認。"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import test_easy_clamp_page_20261225 as C                                 # noqa: E402
from test_easy_switch import setUpModule, tearDownModule                 # noqa: E402,F401
from nd287_app import kind_conditions as K, clamp_mcodes as CM           # noqa: E402


class WaveF(C.ClampPage):
    locals().update({k: None for k in dir(C.ClampPage) if k.startswith("test_")})

    def run_axis(self, unit, axis):
        self.register(**{"クランプ": "○", K.CLAMP_PARTS: "ホイール"})
        p = self.to_prog_page()
        p.unit = unit
        for r in p.rows:
            r["axis"] = axis
        p._prog_axis = axis
        p._prog_clamp_over = None
        p._prog_reset()
        p._prog_make_plan()
        p._render()
        want_c, want_u = CM.TABLE_23[axis][0], CM.TABLE_23[axis][1]
        self.assertEqual((p.box_clamp.e_c.text(), p.box_clamp.e_u.text()), (want_c, want_u), f"{unit}号機 {axis}軸")
        text = self.sent_text(p)
        wheel, rest = text.split("(WORM CW)")[0], text.split("(WORM CW)")[1]
        self.assertIn(want_c, wheel)
        self.assertNotIn(want_c, rest, f"{unit}号機 {axis}軸: ウォーム・再現にもクランプが入った")
        main = self.day.main
        modes = [main.mode_combo.itemText(i) for i in range(main.mode_combo.count())]
        both = next((m for m in modes if "回転" in m and "分割" in m and "再現" in m), None)
        self.assertIsNotNone(both, modes)
        main.mode_combo.setCurrentText(both)
        main.set_measure_kind("セミ・モーター")
        name = f"RTH-522_{unit}_{axis}"
        self.measure_save(name)
        self.assertEqual(self.log[-1][0], name)
        self.assertTrue(self.log[-1][1], "保存したファイルが無い")


def _mk(unit, axis):
    def t(self):
        self.run_axis(unit, axis)
    return t


for _u in ("23", "27"):
    for _a in "XZABC":
        setattr(WaveF, f"test_u{_u}_axis_{_a}", _mk(_u, _a))

if __name__ == "__main__":
    unittest.main()
