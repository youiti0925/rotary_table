# -*- coding: utf-8 -*-
"""波0: 今日ゆうさんが踏んだ流れ（RTH-522 の条件・Y軸・ホイールだけクランプ・分割＋再現）を、はじめてモードの
プログラムの頁から送って、主画面で測って保存するまで（2026-12-25）。偽の機械（27号機の形）。実機は未確認。"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import test_easy_clamp_page_20261225 as C                                 # noqa: E402
from test_easy_switch import setUpModule, tearDownModule                 # noqa: E402,F401
from nd287_app import kind_conditions as K                               # noqa: E402


class Wave0(C.ClampPage):
    locals().update({k: None for k in dir(C.ClampPage) if k.startswith("test_")})

    def go_y(self, p):
        p.unit = "23"
        for r in p.rows:
            r["axis"] = "Y"
        p._prog_axis = "Y"
        p._prog_clamp_over = None
        p._prog_reset()
        p._prog_make_plan()
        p._render()

    def test_wheel_only_clamp_y_axis_to_save(self):
        self.register(**{"クランプ": "○", K.CLAMP_PARTS: "ホイール"})
        p = self.to_prog_page()
        self.go_y(p)
        self.assertEqual((p.box_clamp.e_c.text(), p.box_clamp.e_u.text()), ("M22", "M23"))
        cp = p.box_clamp.chk_part
        self.assertEqual([cp[k].isChecked() for k in ("fanuc_clamp_wheel", "fanuc_clamp_worm", "fanuc_clamp_repeat")], [True, False, False])
        text = self.sent_text(p)
        wheel = text.split("(WORM CW)")[0]
        rest = text.split("(WORM CW)")[1]
        self.assertIn("M22", wheel)
        self.assertNotIn("M22", rest, "ホイールだけのはずが、ウォーム・再現にもクランプが入った")
        # 主画面で測って保存まで
        main = self.day.main
        modes = [main.mode_combo.itemText(i) for i in range(main.mode_combo.count())]
        both = next((m for m in modes if "回転" in m and "分割" in m and "再現" in m), None)
        self.assertIsNotNone(both, modes)
        main.mode_combo.setCurrentText(both)
        main.set_measure_kind("セミ・モーター")
        self.measure_save("RTH-522_Y_ホイールだけクランプ")
        last = self.log[-1]
        self.assertEqual(last[0], "RTH-522_Y_ホイールだけクランプ")
        self.assertTrue(last[1], "保存したファイルが無い")


if __name__ == "__main__":
    unittest.main()
