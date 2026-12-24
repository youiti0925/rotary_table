# -*- coding: utf-8 -*-
"""測定中にレーザーの光が弱くなった時の案内（2026-12-24 ゆうさん「一瞬弱くて画面赤。赤くなったらどうするか画面に出して」）。
窓は出さない。弱くなった時刻・角度・点を記録し、一瞬で戻れば「そのまま続けてよい」、戻らなければ止める手順、終わった後に前後と比べる。"""
import types
import unittest

from PySide6 import QtWidgets

from nd287_app import carto_dialog as D, carto_flow as F


class Cap:
    def __init__(self):
        self.laser, self.strength, self.angle = "OK", 76.0, "120.00000°"

    def status(self):
        return {"state": "トリガー中", "laser": self.laser, "xr20": "Ok", "message": ""}

    def angle_text(self):
        return self.angle

    def signal_strength(self):
        return self.strength


class TestLaserWeak(unittest.TestCase):
    def make(self):
        cap, said, events = Cap(), [], []
        return cap, said, events, F.LaserWeak(cap, "RBS-250_261398_セミクロ_ホイール", said.append, events)

    def test_flash_returns_in_a_second_keep_going(self):
        cap, said, events, lw = self.make()
        lw.update(cap.status(), 20, 0.0)
        cap.laser = "光量低下"
        lw.update(cap.status(), 21, 1.0)
        self.assertTrue(said[0].startswith("★レーザーの光が弱くなりました"))
        self.assertIn("120°付近", said[0])
        self.assertIn("そのまま続けてよい", said[0])
        cap.laser = "OK"
        lw.update(cap.status(), 21, 2.0)
        self.assertTrue(said[1].startswith("光が戻りました"))
        self.assertIn("そのまま続けてよい", said[1])
        self.assertEqual(len(events), 1)
        self.assertEqual((events[0]["kind"], events[0]["angle"], events[0]["point"]), ("laser_weak", 120.0, 21))
        self.assertAlmostEqual(events[0]["seconds"], 1.0)

    def test_weak_for_long_gives_the_stop_steps_once(self):
        cap, said, events, lw = self.make()
        cap.laser = "光線遮断"
        for t in range(0, 14):
            lw.update(cap.status(), 30, float(t))
        hold = [s for s in said if s.startswith("★レーザーの光が戻りません")]
        self.assertEqual(len(hold), 1)
        for step in ("1. 機械を止める", "2. テーブルを始めた角度へ戻す", "3. レーザーを合わせ直す", "失敗した段だけやり直す"):
            self.assertIn(step, hold[0])
        self.assertIn("ホイール", hold[0])

    def test_signal_strength_drop_is_weak_even_when_the_status_says_ok(self):
        """状態の文は「OK」のままで、光の強さのバーだけが下がる（会社PCの記録）。ふだんの値の6割未満を弱いとする（仮の目安）。"""
        cap, said, events, lw = self.make()
        for t in range(10):
            lw.update(cap.status(), t, float(t))
        self.assertEqual(said, [])
        cap.strength = 30.0
        lw.update(cap.status(), 11, 11.0)
        self.assertTrue(said and said[0].startswith("★レーザーの光が弱くなりました"))
        self.assertIn("30", said[0])
        cap.strength = 75.0
        lw.update(cap.status(), 12, 12.0)
        self.assertTrue(said[-1].startswith("光が戻りました"))

    def test_unreadable_strength_and_normal_light_say_nothing(self):
        cap, said, events, lw = self.make()
        cap.strength = None
        for t in range(20):
            lw.update(cap.status(), t, float(t))
        self.assertEqual((said, events), ([], []))
        del Cap.signal_strength
        try:
            lw.update(cap.status(), 21, 21.0)
        finally:
            Cap.signal_strength = lambda self: self.strength
        self.assertEqual(said, [])

    def test_jump_at_finds_a_point_that_jumps_from_its_neighbours(self):
        t = list(range(0, 360, 10))
        d = [0.1 * i for i in range(len(t))]
        self.assertFalse(F.jump_at(t, d, 120.0)[3])
        d[12] += 8.0
        r = F.jump_at(t, d, 118.0)                                   # 120° の点に寄せる
        self.assertEqual(r[0], 120.0)
        self.assertTrue(r[3])
        self.assertGreater(r[1], r[2])
        self.assertIsNone(F.jump_at([0, 10], [0, 0], 0))             # 比べられない

    def test_dialog_shows_the_alert_in_the_small_panel_and_clears_it(self):
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        d = D.CartoRunDialog(None, {"carto_wait": "dwell"}, "RBS-250", "261398")
        self.addCleanup(d.close)
        mini = d._mini_panel()
        mini.show()
        d._say_phase("★レーザーの光が弱くなりました（光量低下）。120°付近・21点目付近・12:30:00。一瞬で戻れば、そのまま続けてよい（何もしないでください）")
        self.assertIn("レーザーの光が弱くなりました", mini.hands.text())
        self.assertIn("そのまま続けてよい", mini.hands.text())
        d._say_phase("★レーザーの光が戻りません（120°付近）。1. 機械を止める（リセット）　2. …")
        self.assertIn("機械を止めてください", mini.hands.text())
        self.assertIn("レーザーを合わせ直す", mini.hands.text())
        d._say_phase("光が戻りました（2秒）。そのまま続けてよい。120°付近の点は、測り終わってから前後と比べて確かめます")
        self.assertEqual(mini.hands.text(), mini.HANDS_TEXT)
        self.assertNotIn("弱", d.now_band.text())

    def test_report_after_import_names_the_angle_and_checks_the_neighbours(self):
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        d = D.CartoRunDialog(None, {"carto_wait": "dwell"}, "RBS-250", "261398")
        self.addCleanup(d.close)
        said = []
        d.said.connect(said.append)
        t = [float(x) for x in range(0, 360, 10)]
        m = [x + 0.0001 * i for i, x in enumerate(t)]
        m[12] += 0.002                                               # 120° の点だけ約7秒飛ぶ
        d.parent = lambda: types.SimpleNamespace(data={"CW": (t, m)})
        d._run_events = [{"kind": "laser_weak", "angle": 120.0, "at": "12:30:00", "seconds": 2.0}]
        d._laser_report()
        self.assertTrue(said[0].startswith("★レーザーが弱くなった所: 12:30:00・120° 付近"), said)
        self.assertIn("120° の点が、前後から", said[0])
        said.clear()
        m[12] -= 0.002
        d._laser_report()
        self.assertIn("前後から飛んだ点は見つかりませんでした", said[0])


if __name__ == "__main__":
    unittest.main()
