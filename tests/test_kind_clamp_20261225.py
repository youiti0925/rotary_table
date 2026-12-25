# -*- coding: utf-8 -*-
"""登録の条件にクランプ（有無・M番号・ドゥエル）を持たせる（2026-12-25 利用者 RTH-522）。
条件を選ぶと はじめてモード/かんたん作成/測定プログラムの窓に自動で付き、クランプの無い条件を選ぶと外れる。古い表もそのまま読める。偽の機械・実機は未確認。"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nd287_app import kind_conditions as K            # noqa: E402
from nd287_app import wizard_programs as WP           # noqa: E402

KIND = "セミ・モーター"
STD = {"歯数": "", "ホイール刻み": "10", "ウォーム刻み": "0.5", "ウォーム範囲": "5", "ブロック数": "4", "回数": "7",
       "再現開始": "0", "再現終了": "270"}
CLAMPED = dict(STD, **{"ホイール刻み": "10", "ウォーム刻み": "5", "ウォーム範囲": "360", K.VARIANT: "ウォーム360°・5°刻み",
                       "クランプ": "○", "クランプM": "10", "アンクランプM": "M11", "クランプ後ドゥエル": "1.5", "アンクランプ後ドゥエル": "2"})


def table(tmp, std=True, clamped=True):
    p = Path(tmp) / K.FILE_NAME
    K.build_template(p)
    if std:
        K.save_model(p, "RTH-522,ZA", rotary_by_kind={KIND: dict(STD)}, keep_missing=True)
    if clamped:
        K.save_model(p, "RTH-522,ZA", rotary_by_kind={KIND: dict(CLAMPED)}, keep_missing=True)
    return K.load(p), p


class ClampSettings(unittest.TestCase):
    def test_columns_and_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            t, _p = table(tmp)
            self.assertEqual(t["problems"], [])
            self.assertEqual(K.variants_of(t, "RTH-522,ZA", False, KIND), ["", "ウォーム360°・5°刻み"])
            rec = K.find(t, "RTH-522,ZA", False, KIND, "ウォーム360°・5°刻み")
            s, note = K.clamp_settings(rec)
            self.assertEqual(note, "")
            self.assertEqual(s, {"fanuc_clamp_enabled": True, "fanuc_clamp_mcode": "M10", "fanuc_unclamp_mcode": "M11",
                                 "fanuc_clamp_dwell_sec": 1.5, "fanuc_unclamp_dwell_sec": 2.0})
            std = K.find(t, "RTH-522,ZA", False, KIND, "")
            self.assertEqual(K.clamp_settings(std)[0], {"fanuc_clamp_enabled": False})
            self.assertEqual(K.clamp_settings(None), ({}, ""))

    def test_old_table_without_clamp_columns_still_reads(self):
        import openpyxl
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / K.FILE_NAME
            K.build_template(p)
            wb = openpyxl.load_workbook(p)
            ws = wb["回転"]
            old = [c.value for c in ws[1]]
            keep = [i for i, h in enumerate(old) if h not in K.CLAMP_COLUMNS]
            ws.delete_cols(len(old) - len(K.CLAMP_COLUMNS) + 1, len(K.CLAMP_COLUMNS))
            ws.append(["RTH-522", KIND] + [""] * (len(keep) - 2))
            wb.save(p)
            t = K.load(p)
            self.assertEqual(t["problems"], [])
            self.assertEqual(K.clamp_settings(K.find(t, "RTH-522", False, KIND))[0], {"fanuc_clamp_enabled": False})
            # 古い表へ保存しても、クランプの列が右に足されて壊れない
            K.save_model(p, "RTH-522", rotary_by_kind={KIND: dict(CLAMPED, **{K.VARIANT: ""})}, keep_missing=True)
            self.assertTrue(K.clamp_settings(K.find(K.load(p), "RTH-522", False, KIND))[0]["fanuc_clamp_enabled"])

    def test_bad_values_are_reported_not_silent(self):
        s, note = K.clamp_settings({"クランプ": "○", "クランプM": "X5", "クランプ後ドゥエル": "abc"})
        self.assertTrue(s["fanuc_clamp_enabled"])
        self.assertNotIn("fanuc_clamp_mcode", s)
        self.assertNotIn("fanuc_clamp_dwell_sec", s)
        self.assertIn("クランプM", note)
        self.assertIn("クランプ後ドゥエル", note)


class MakePlan(unittest.TestCase):
    def plan(self, t, scale, settings=None, **kw):
        return WP.make_plan(dict(settings or {}), {}, "RTH-522,ZA", ["rotary"], tilt=False, kind=KIND, scale=scale,
                            kind_table=t, axes=[("", "A")], **kw)

    def text(self, plan):
        self.assertEqual(plan["problems"], [], plan["problems"])
        return "\n".join(p["text"] for p in plan["programs"])

    def test_choosing_the_clamp_condition_adds_clamp_and_standard_removes_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            t, _p = table(tmp)
            on = self.text(self.plan(t, "ウォーム360°・5°刻み"))
            self.assertIn("M10", on)
            self.assertIn("M11", on)
            self.assertIn("M10\nG04X1.5\nM80\nM11\nG04X2.\n", on)
            # 前に（設定で）クランプを入れていても、クランプの無い標準を選べば外れる
            off = self.plan(t, "", settings={"fanuc_clamp_enabled": True, "fanuc_clamp_mcode": "M10", "fanuc_unclamp_mcode": "M11"})
            self.assertNotIn("M10", self.text(off))
            self.assertEqual(off["clamp"], "クランプ: なし")

    def test_favorite_override_wins_over_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            t, _p = table(tmp)
            pl = self.plan(t, "ウォーム360°・5°刻み", overrides={"fanuc_clamp_enabled": False})
            self.assertNotIn("M10", self.text(pl))

    def test_no_registry_leaves_settings_alone(self):
        self.assertEqual(WP.clamp_overlay({"fanuc_clamp_enabled": True}, None, "ZZZ-1", False)[0], {"fanuc_clamp_enabled": True})


class Dialog(unittest.TestCase):
    def test_program_dialog_takes_registered_clamp_without_touching_settings(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets, QtCore
        import nd287_app.gui as G
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        settings = {"fanuc_clamp_enabled": False}
        params = dict(rotary=True, include_division=True, wheel_pitch=10.0, wheel_start=0.0, wheel_end=360.0,
                      worm_pitch=5.0, worm_range=360.0, worm_start=0.0, machine="RTH-522")
        over = {"fanuc_clamp_enabled": True, "fanuc_clamp_mcode": "M12", "fanuc_clamp_dwell_sec": 1.5}
        d = G.ProgramDialog(None, settings, dict(params), clamp=over)
        self.assertTrue(d.c_clamp.isChecked())
        self.assertEqual(d.e_clamp_m.text(), "M12")
        self.assertEqual(d.e_clamp_dwell.value(), 1.5)
        self.assertEqual(settings, {"fanuc_clamp_enabled": False})
        d.close(); d.deleteLater()
        d2 = G.ProgramDialog(None, {"fanuc_clamp_enabled": True}, dict(params), clamp={"fanuc_clamp_enabled": False})
        self.assertFalse(d2.c_clamp.isChecked())
        d2.close(); d2.deleteLater()
        app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)


if __name__ == "__main__":
    unittest.main()
