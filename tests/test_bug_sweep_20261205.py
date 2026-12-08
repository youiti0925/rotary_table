# -*- coding: utf-8 -*-
"""アプリ全体の洗い出し（2026-12-05）で見つかった不具合の試験。"""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

from nd287_app import wizard_programs as WP  # noqa: E402
from nd287_app import easy_mode, gui  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def tilt_row(**kw):
    r = {"型式": "TWA-160", "測定の種類": "", "スケール名": "", "開始角度": -180.0, "終了角度": 180.0, "刻み": 6.0,
         "ウォーム刻み": 0.6, "ウォーム範囲": 6.0, "ウォーム開始": 0.0, "ブロック数": None, "回数": None,
         "再現開始": None, "再現終了": None, "メモ": ""}
    r.update(kw)
    return r


class TestAxisNotDecidedStops(unittest.TestCase):
    """1. 軸を渡す画面で軸が空なら、設定の Z に落とさず止める。"""
    def test_empty_axes_stop(self):
        plan = WP.make_plan({"fanuc_axis": "Z"}, {}, "XX", ["回転"], axes=[])
        self.assertTrue(any("動かす軸が決まっていません" in p for p in plan["problems"]), plan["problems"])
        self.assertEqual(plan["programs"], [])

    def test_axes_not_given_keeps_settings(self):
        plan = WP.make_plan({"fanuc_axis": "Z"}, {}, "XX", ["回転"])
        self.assertFalse(any("動かす軸" in p for p in plan["problems"]))

    def test_single_rotary_uses_written_axis(self):
        plan = WP.make_plan({"fanuc_axis": "Z"}, {}, "XX", ["回転"], axes=[("回転", "X")])
        self.assertEqual(plan["axis"], "X")


class TestPlainKindRow(unittest.TestCase):
    """4. 種類別の表の「種類が空」の行（型式の標準）も、ほかに条件が無いときに使う。"""
    def table(self, **kw):
        return {"rotary": [], "tilt": [tilt_row(**kw)], "plan": [], "problems": []}

    def test_tilt_found(self):
        d = WP.division_conditions({}, "TWA-160", True, kind_table=self.table())
        self.assertIsNotNone(d)
        p = d["params"]
        self.assertEqual((p["wheel_pitch"], p["wheel_start"], p["wheel_end"]), (6.0, -180.0, 180.0))
        self.assertEqual((p["worm_pitch"], p["worm_range"]), (0.6, 6.0))
        self.assertIn("種類なし", d["source"])

    def test_tilt_plan_is_made(self):
        plan = WP.make_plan({"fanuc_axis": "Z"}, {}, "TWA-160", ["傾斜"], kind_table=self.table(), axes=[("傾斜", "X")])
        self.assertEqual(plan["problems"], [])
        self.assertTrue(plan["programs"])
        self.assertEqual(plan["axis"], "X")

    def test_repeat_and_both(self):
        t = self.table(**{"ブロック数": 4, "回数": 5, "再現開始": -30.0, "再現終了": 90.0})
        r = WP.repeat_conditions({}, "TWA-160", True, kind_table=t)
        self.assertEqual(r["repeats"], 5)
        self.assertEqual(len(r["blocks"]), 4)
        plan = WP.make_plan({}, {}, "TWA-160", ["傾斜"], kind_table=t, choice="one", axes=[("傾斜", "X")])
        self.assertEqual(plan["problems"], [])
        self.assertEqual(plan["choice"], "one")

    def test_user_registration_still_first(self):
        masters = {"user_tilt": {"TWA-160": {"型式": "TWA-160", "刻み": "10", "開始角度": "0", "終了角度": "90"}}}
        d = WP.division_conditions(masters, "TWA-160", True, kind_table=self.table())
        self.assertEqual(d["source"], "登録された傾斜の条件")

    def test_no_pitch_stops(self):
        d = WP.division_conditions({}, "TWA-160", True, kind_table=self.table(**{"刻み": None}))
        self.assertIn("error", d)

    def test_other_model_none(self):
        self.assertIsNone(WP.division_conditions({}, "RBS-250", True, kind_table=self.table()))


class TestModeForKinds(unittest.TestCase):
    """5. はじめてモードの帯: 傾斜だけの製品は、測り方も傾斜にする。"""
    def test(self):
        f = easy_mode.EasyModeDialog._mode_for_kinds
        self.assertEqual(f("回転分割", ["傾斜"]), "傾斜分割")
        self.assertEqual(f("傾斜分割+再現", ["回転"]), "回転分割+再現")
        self.assertEqual(f("回転分割", ["回転", "傾斜"]), "回転分割")
        self.assertEqual(f("回転分割", []), "回転分割")


class TestUnwrap(unittest.TestCase):
    """7. 画面の中に入れた窓は、中のスクロールを外す（二重のスクロールにしない）。"""
    def test_unwrap(self):
        d = QtWidgets.QDialog()
        v = QtWidgets.QVBoxLayout(d)
        lb = QtWidgets.QLabel("x")
        v.addWidget(lb)
        v.addWidget(QtWidgets.QPushButton("閉じる"))
        gui.wrap_scrollable(d, keep_bottom=1)
        self.assertTrue(d.findChildren(QtWidgets.QScrollArea))
        self.assertTrue(gui.unwrap_scrollable(d))
        w, chain = lb, []
        while w is not None:
            chain.append(w)
            w = w.parentWidget()
        self.assertFalse(any(isinstance(x, QtWidgets.QScrollArea) for x in chain))   # 中身はもうスクロールの中に無い
        self.assertIs(lb.window(), d)
        self.assertFalse(gui.unwrap_scrollable(d))
        d.deleteLater()


if __name__ == "__main__":
    unittest.main()


class TestWizardAxesFromAssignment(unittest.TestCase):
    """1. 通常画面のかんたん作成: 軸が決まっていない（同じ容量の軸が複数）ときは、書く先（②の割当）と同じ軸。"""
    def fake(self, decided_axes, decided_axis, cand, idx, sel):
        import types
        cmb = types.SimpleNamespace(currentData=lambda: idx)
        f = types.SimpleNamespace(_decided_axes=decided_axes, _decided_axis=decided_axis, _cand=cand, cmb_ctrl=cmb,
                                  _selected_files=lambda: sel)
        return types.MethodType(gui.ParamWizardDialog._p_axes, f)()

    def test_from_assignment(self):
        self.assertEqual(self.fake({}, "", [("c", ["X"])], 0, [{"kind": "回転"}]), [("回転", "X")])

    def test_decided_first(self):
        self.assertEqual(self.fake({}, "Y", [("c", ["X"])], 0, [{"kind": "回転"}]), [("回転", "Y")])

    def test_nothing(self):
        self.assertEqual(self.fake({}, "", [], None, [{"kind": "回転"}]), [])
