# -*- coding: utf-8 -*-
"""RTH-522 の条件（ホイール10°・ウォーム360°5°刻み・再現4か所×7回・クランプあり）の276点を、
偽物の機械が主画面の取り込みへ送り、最後まで取り込んで「セーブ」できるか（2026-12-25）。実機は未確認。"""
import unittest

from PySide6 import QtWidgets

from nd287_app import fanuc
from tests import nc_walk
from tests import test_measure_order as T


class TestRth522Import(T.TestRemeasureOnScreen):
    locals().update({k: None for k in dir(T.TestRemeasureOnScreen) if k.startswith("test_")})

    def setUp(self):
        super().setUp()
        w = self.w
        w.mode_combo.setCurrentText("回転分割+再現")
        w.e_model.setText("RTH-522")
        w.e_wheel.setValue(10.0)
        w.e_worm.setValue(5.0)
        w.e_range.setValue(360.0)
        w.e_blocks.setValue(4)
        w.e_repeats.setValue(7)
        w.e_rstart.setValue(0.0)
        w.e_rend.setValue(270.0)

    def program_positions(self, chunk):
        w = self.w
        cfg = fanuc.FanucConfig(clamp_enabled=True)
        text = fanuc.generate(cfg, rotary=True, include_division=True, include_repeat=True, wheel_pitch=10.0,
                              wheel_start=0.0, wheel_end=360.0, worm_pitch=5.0, worm_range=360.0, worm_start=0.0,
                              blocks=w.repeat_blocks(), repeats=7, order=w.current_measure_order())
        return [p + 0.0005 * ((i % 3) - 1) for i, p in enumerate(nc_walk.positions(text, axis=cfg.axis, mcode=cfg.mcode))]

    def test_276_points_are_imported_and_saved(self):
        w = self.w
        self.assertEqual(w.repeat_blocks(), [0.0, 90.0, 180.0, 270.0])
        w.start()
        self.assertIsNotNone(w.seq)
        vals = self.program_positions(3)
        self.assertEqual(len(vals), 276)
        for chunk in (1, 2, 3, 7):                       # 届き方（1回に何点まとまって届くか）が違っても同じ
            if chunk != 1:
                w.start()
            self.feed(vals, chunk=chunk)
            self.assertTrue(w.seq.done(), f"chunk={chunk}")
            self.assertFalse(w.order_box.isVisible(), f"chunk={chunk}: 順が違うと止められた")
            self.assertEqual(len(w.data["wheel_cw"][1]) + len(w.data["wheel_ccw"][1]), 74, f"chunk={chunk}")
            self.assertEqual(len(w.data["worm_cw"][1]) + len(w.data["worm_ccw"][1]), 146, f"chunk={chunk}")
        self.app.processEvents()
        calls = []
        w.save_bs_file = lambda no, *a, **k: calls.append(no)
        w.sync_to_webapp = lambda *a, **k: None
        w.save()
        self.assertTrue(list((self.tmp / "s").rglob("M100*.csv")))
        self.assertEqual(calls[:1], ["M100"])


if __name__ == "__main__":
    unittest.main()
