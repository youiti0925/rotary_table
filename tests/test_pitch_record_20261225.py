# -*- coding: utf-8 -*-
"""測る前の機械の補正の記録・全体の補正表・結果の頁の中の窓（2026-12-25）。偽の機械だけ。"""
import copy
import math
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np                                                           # noqa: E402
from PySide6 import QtWidgets                                                # noqa: E402

from nd287_app import fanuc_pcorr, pcorr, pcorr_print, pitch_apply as PA     # noqa: E402
from fake_client import DirectClient                                         # noqa: E402
from test_pitch_apply_20261225 import add_param                              # noqa: E402

A = [float(a) for a in range(0, 361, 10)]
RAW = [30 * math.sin(math.radians(a) * 2) + 0.2 * (a % 40) for a in A]
RAW[-1] = RAW[0]


def meas(old_fn=lambda a: 0.0):
    cw = [a + (r + old_fn(a) * 3.6) / 3600 for a, r in zip(A, RAW)]
    return {"wheel_cw": (list(A), cw), "wheel_ccw": (list(A), [x + 12 / 3600 for x in cw])}


OLD_UNITS = [int(round(-r / 3.6 / 2)) for r in RAW[:-1]] + [0]
OLD_UNITS[0] = 0
OLD = {"angles": list(A), "units": [float(u) for u in OLD_UNITS], "rotary": True}


def old_at(a):
    return float(np.interp(a % 360, A, OLD_UNITS, period=360))


class TestTable(unittest.TestCase):
    def test_no_old_is_unchanged(self):
        """機械に補正が入っていない・記録が無い時: 行の中身は今までと同じ（余分な欄も足さない）。"""
        d = meas()
        t = pcorr.compensation_table(d, 10, 0.001)
        self.assertEqual(t, pcorr.compensation_table(d, 10, 0.001, old=None))
        for r in t:
            self.assertEqual(set(r), {"no", "angle", "cw", "ccw", "units", "comp_sec"})
        base = t[0]["cw"]
        self.assertEqual([r["units"] for r in t[:-1]], [int(round(-((r["cw"] - base) / 3600.0) / 0.001)) for r in t[:-1]])
        self.assertEqual(t[-1]["units"], 0)
        p0 = pcorr_print.page_data(d, 10, 0.001, model="X", machine="1", date="d")
        p1 = pcorr_print.page_data(d, 10, 0.001, model="X", machine="1", date="d", old=None)
        self.assertEqual(p0, p1)
        self.assertFalse(p0["with_old"])

    def test_old_makes_total_table(self):
        """補正が入ったまま測った結果でも、全体の表は『補正が無い時に測った表』と同じ（足す）。"""
        raw_t = pcorr.compensation_table(meas(), 10, 0.001)
        with_old = pcorr.compensation_table(meas(old_at), 10, 0.001, old=OLD)
        self.assertEqual([r["units"] for r in with_old], [r["units"] for r in raw_t])
        wrong = pcorr.compensation_table(meas(old_at), 10, 0.001)            # 足さない表（今までの表）は足りない
        self.assertNotEqual([r["units"] for r in wrong], [r["units"] for r in raw_t])
        self.assertEqual([r["units"] for r in with_old][-1], 0)

    def test_after_estimate_uses_increment_and_print_rows_are_total(self):
        d = meas(old_at)
        t = pcorr.compensation_table(d, 10, 0.001, old=OLD)
        after = pcorr.apply_compensation(d, t)
        self.assertLess(max(abs(v) for v in after["wheel_cw"][1]) - min(after["wheel_cw"][1]) if False else
                        (max(after["wheel_cw"][1]) - min(after["wheel_cw"][1])), 4.0)       # 見込みは補正できた値になる
        pg = pcorr_print.page_data(d, 10, 0.001, model="X", machine="1", date="d", old=OLD)
        self.assertTrue(pg["with_old"])
        self.assertEqual([r["abs"] for r in pg["rows"]][1:], [r["units"] for r in t][1:])
        k = pcorr_print.page_data(d, 10, 0.001, old=None)
        self.assertNotEqual([r["abs"] for r in pg["rows"]], [r["abs"] for r in k["rows"]])   # 足さない表とは違う

    def test_fanuc_params_total(self):
        t = pcorr.compensation_table(meas(old_at), 10, 0.001, old=OLD)
        p = fanuc_pcorr.build_pitch_params(t, interval_deg=10, detect_unit_deg=0.001, rotary=True, start_no=0)
        t0 = pcorr.compensation_table(meas(), 10, 0.001)
        p0 = fanuc_pcorr.build_pitch_params(t0, interval_deg=10, detect_unit_deg=0.001, rotary=True, start_no=0)
        self.assertEqual(p["points"], p0["points"])


class TestRecord(unittest.TestCase):
    def machine(self, with_comp):
        base = DirectClient({}).connect()
        for no in PA.CFG_NOS:
            add_param(base.machine, no, 7 if no in (3624, 3625) else 6, {})
        return base

    def test_empty_machine(self):
        b = self.machine(False)
        rec = PA.record_now(DirectClient(lib=b.lib).connect(), 4, rotary=True)
        self.assertTrue(rec["ok"] and rec["empty"] and rec["old"] is None)
        self.assertIn("入っていませんでした", PA.record_text(rec))

    def test_unreadable_does_not_raise(self):
        b = self.machine(False)
        b.lib.sc["no_pitch_option"] = True
        rec = PA.record_now(DirectClient(lib=b.lib).connect(), 4, rotary=True)
        self.assertFalse(rec["ok"])
        self.assertIn("オプション", rec["reason"])
        self.assertIn("読めませんでした", PA.record_text(rec))
        self.assertIn("測定は続けました", PA.record_text(rec))
        self.assertIn("読んでいません", PA.record_text(None))

    def test_no_connection_does_not_raise(self):
        class Dead:
            def call(self, *a, **k):
                raise RuntimeError("つながりません")
        rec = PA.record_now(Dead(), 4, rotary=True)
        self.assertFalse(rec["ok"])
        self.assertIn("つながりません", rec["reason"])


class TestEasyHook(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from test_easy_pitch_flow_20261225 import TestFinishButton
        TestFinishButton.setUpClass.__func__(TestFinishButton)
        cls.T = TestFinishButton

    @classmethod
    def tearDownClass(cls):
        cls.T.tearDownClass.__func__(cls.T)

    def test_start_reads_and_does_not_block(self):
        from nd287_app import easy_mode
        t = self.T()
        d = t.dialog(skip_machine=False, drive_unit=False, axes=[("回転", "A")])
        base = DirectClient({}).connect()
        for no in PA.CFG_NOS:
            add_param(base.machine, no, 7 if no in (3624, 3625) else 6, {})
        d.host._rz_client_factory = lambda st: DirectClient(lib=base.lib)
        d.host.pitch_record = None
        d._enter(easy_mode.INDEX["start1"])
        for _ in range(300):
            t.app.processEvents()
            if d.host.pitch_record is not None:
                break
            __import__("time").sleep(0.02)
        self.assertEqual(easy_mode.STEPS[d.i]["id"], "start1")                # 測定の頁へは進んだ（止めていない）
        self.assertTrue(d.host.pitch_record["ok"] and d.host.pitch_record["empty"])
        self.assertEqual(base.machine.pitch_writes, [])                         # 読むだけ

    def test_start_unreadable_still_goes_on(self):
        from nd287_app import easy_mode
        t = self.T()
        d = t.dialog(skip_machine=False, drive_unit=False, axes=[("回転", "A")])
        d.host._rz_client_factory = lambda st: (_ for _ in ()).throw(RuntimeError("つながりません"))
        d._enter(easy_mode.INDEX["start1"])
        for _ in range(300):
            t.app.processEvents()
            if d.host.pitch_record is not None:
                break
            __import__("time").sleep(0.02)
        self.assertEqual(easy_mode.STEPS[d.i]["id"], "start1")
        self.assertFalse(d.host.pitch_record["ok"])
        self.assertIn("つながりません", d.host.pitch_record["reason"])

    def test_window_is_inside_result_page(self):
        from nd287_app import easy_mode
        t = self.T()
        d = t.dialog(skip_machine=False, drive_unit=False, axes=[("傾斜", "B")])
        before = {id(w) for w in QtWidgets.QApplication.topLevelWidgets() if w.isVisible()}
        d._pitch_open()
        t.app.processEvents()
        panel = d._pitch_panel
        self.assertIsNotNone(panel)
        self.assertFalse(panel.isWindow())                                      # 別の窓にしない
        self.assertIs(panel.parent(), d.embed)
        after = {id(w) for w in QtWidgets.QApplication.topLevelWidgets() if w.isVisible()}
        self.assertEqual(before, after)
        panel.b_close.click()                                                    # 結果の頁にもどる
        for _ in range(20):
            t.app.processEvents()
        self.assertIsNone(d._pitch_panel)


if __name__ == "__main__":
    unittest.main()
