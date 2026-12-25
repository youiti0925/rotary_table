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
                                 "fanuc_clamp_dwell_sec": 1.5, "fanuc_unclamp_dwell_sec": 2.0,
                                 "fanuc_clamp_wheel": True, "fanuc_clamp_worm": False, "fanuc_clamp_repeat": True})   # 「クランプ ○」だけの行=ホイール・再現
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


class AxisMcodes(unittest.TestCase):
    """クランプのM番号は号機・軸ごと（ゆうさん 12-25「軸によって違うだろ」）。M10・M11 を黙って入れない。"""

    def plan(self, t, axis, unit, settings=None, kind=KIND, **kw):
        return WP.make_plan(dict({"fanuc_clamp_enabled": True}, **(settings or {})), {}, "RTH-522,ZA", ["rotary"], tilt=False,
                            kind=kind, scale="", kind_table=t, axes=[("", axis)], unit=unit, **kw)

    def reg(self, tmp, **clamp):
        t, p = table(tmp, std=False, clamped=False)
        K.save_model(p, "RTH-522,ZA", rotary_by_kind={KIND: dict(STD, **clamp), "フル・スケール付き": dict(STD, **clamp)}, keep_missing=True)
        return K.load(p)

    def test_known_axis_fills_by_kind_full_or_semi(self):
        """フルクロ=締めてサーボOFF（Y M41/M23）、セミクロ=締めるだけ（Y M22/M23）。ゆうさん 12-25「フルクロだとサーボオフ、セミクロだとサーボオン」。"""
        full_k = "フル・スケール付き"
        with tempfile.TemporaryDirectory() as tmp:
            t = self.reg(tmp, **{"クランプ": "○"})
            for kind, mode, rows in (
                    (KIND, "semi", (("Y", ("M22", "M23")), ("X", ("M20", "M21")), ("Z", ("M24", "M25")), ("A", ("M26", "M27")),
                                    ("B", ("M16", "M17")), ("C", ("M18", "M19")))),
                    (full_k, "full", (("Y", ("M41", "M23")), ("X", ("M40", "M21")), ("Z", ("M42", "M25")), ("A", ("M43", "M27")),
                                      ("B", ("M44", "M17")), ("C", ("M45", "M19"))))):
                for axis, want in rows:
                    pl = self.plan(t, axis, "23", kind=kind)
                    c = pl["clamp_cfg"]
                    self.assertEqual((c["fanuc_clamp_mcode"], c["fanuc_unclamp_mcode"]), want, (kind, axis))
                    self.assertEqual(pl["clamp_mode"], mode)
                    self.assertNotIn("未確認", c["_source"])                      # 23号機は出さない
                    self.assertIn("フルクロ: 締めてサーボオフ" if mode == "full" else "セミクロ: 締めるだけ", c["_source"])
                    self.assertFalse(pl["clamp_block"])
            pl = self.plan(t, "Y", "23", kind=full_k)
            txt = "\n".join(p["text"] for p in pl["programs"])
            self.assertIn("M41\nG04X1.\nM80\nM23\n", txt)
            self.assertNotIn("M22", txt)
            # どの号機も同じ表（ゆうさん 12-25 10:34「同じ」）: 35号機・号機を選んでいない時も、軸と種類だけで入り、「未確認」は出ない
            for axis, unit, kind, want in (("Y", "21", KIND, ("M22", "M23")), ("Y", "35", full_k, ("M41", "M23")),
                                           ("A", "27", KIND, ("M26", "M27")), ("X", None, full_k, ("M40", "M21")),
                                           ("Z", "", KIND, ("M24", "M25"))):
                pl = self.plan(t, axis, unit, kind=kind)
                c = pl["clamp_cfg"]
                self.assertEqual((c["fanuc_clamp_mcode"], c["fanuc_unclamp_mcode"]), want, (axis, unit))
                self.assertNotIn("未確認", c["_source"])
                self.assertFalse(pl["clamp_block"])

    def test_unknown_kind_blocks_with_one_line_reason(self):
        from nd287_app import easy_machine_in as M
        with tempfile.TemporaryDirectory() as tmp:
            t = self.reg(tmp, **{"クランプ": "○"})
            pl = self.plan(t, "Y", "23", kind="")
            self.assertTrue(pl["clamp_block"])
            self.assertIn("測る種類", pl["clamp_block"])
            self.assertEqual(M.prog_nc(pl), b"")
            self.assertEqual(self.plan(t, "Y", "23", kind="", semi=True)["clamp_cfg"]["fanuc_clamp_mcode"], "M22")   # セミクロにした製品

    def test_learned_values_are_kept_apart_for_full_and_semi(self):
        from nd287_app import clamp_mcodes as CM
        s = {}
        self.assertTrue(CM.remember(s, "23", "Y", "M41", "M23", "full"))
        self.assertEqual(CM.learned(s, "23", "Y", "full"), ("M41", "M23"))
        self.assertEqual(CM.learned(s, "23", "Y", "semi"), ("", ""))             # 片方の番号がもう片方に出ない
        self.assertFalse(CM.remember(s, "23", "Y", "M41", "M23", ""))            # 種類が分からなければ覚えない
        with tempfile.TemporaryDirectory() as tmp:
            t = self.reg(tmp, **{"クランプ": "○"})
            st = {"clamp_mcodes_learned": {"35|Y|full": ["M61", "M62"]}}
            self.assertEqual(self.plan(t, "Y", "35", settings=st, kind="フル・スケール付き")["clamp_cfg"]["fanuc_clamp_mcode"], "M61")
            self.assertEqual(self.plan(t, "Y", "35", settings=st)["clamp_cfg"]["fanuc_clamp_mcode"], "M22")   # セミ側には出ない（表の番号）

    def test_unknown_axis_or_unit_is_blank_and_blocks_sending(self):
        from nd287_app import easy_machine_in as M
        with tempfile.TemporaryDirectory() as tmp:
            t = self.reg(tmp, **{"クランプ": "○"})
            for axis, unit in (("W", "23"), ("", "23"), (None, "23")):                       # 表に無い軸・軸が決まらない
                pl = self.plan(t, axis, unit)
                self.assertTrue(pl["clamp_block"], (axis, unit))
                self.assertIn("未登録", pl["clamp_block"])
                self.assertEqual(pl["clamp_cfg"]["fanuc_clamp_mcode"], "")
                txt = "\n".join(p["text"] for p in pl["programs"])
                self.assertNotIn("M10", txt)
                self.assertEqual(M.prog_nc(pl), b"")                     # 送れない
            # 設定に残っていた M10/M11 は使わない（表の番号が入る）
            pl = self.plan(t, "X", "27", settings={"fanuc_clamp_mcode": "M10", "fanuc_unclamp_mcode": "M11"})
            self.assertEqual(pl["clamp_cfg"]["fanuc_clamp_mcode"], "M20")

    def test_priority_override_registry_learned_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            import os
            os.makedirs(tmp + "/a")
            os.makedirs(tmp + "/b")
            reg = self.reg(tmp + "/a", **{"クランプ": "○", "クランプM": "M50", "アンクランプM": "M51"})
            plain = self.reg(tmp + "/b", **{"クランプ": "○", "クランプM": "", "アンクランプM": ""})
            self.assertEqual(self.plan(reg, "X", "27", settings={"clamp_mcodes_learned": {"27|X|semi": ["M60", "M61"]}})
                             ["clamp_cfg"]["fanuc_clamp_mcode"], "M50")                                   # 登録 > 覚えた値
            learned = {"clamp_mcodes_learned": {"23|Y|semi": ["M60", "M61"]}}
            self.assertEqual(self.plan(plain, "Y", "23", settings=learned)["clamp_cfg"]["fanuc_clamp_mcode"], "M60")   # 覚えた値 > 控え
            self.assertEqual(self.plan(plain, "Y", "23")["clamp_cfg"]["fanuc_clamp_mcode"], "M22")                       # 社内の表
            self.assertEqual(self.plan(plain, "X", "27", settings=learned,
                                       overrides={"fanuc_clamp_mcode": "M70", "fanuc_unclamp_mcode": "M71"})["clamp_cfg"]["fanuc_clamp_mcode"], "M70")

    def test_remember_after_sent(self):
        from nd287_app import clamp_mcodes as CM
        s = {}
        self.assertTrue(CM.remember(s, "27号機", "X", "M21", "M40", "semi"))
        self.assertEqual(CM.learned(s, "27", "x", "semi"), ("M21", "M40"))
        self.assertFalse(CM.remember(s, "", "X", "M21", "M40", "semi"))                  # 号機が分からなければ覚えない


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

    def dlg(self, settings=None, clamp=None):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets
        import nd287_app.gui as G
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        params = dict(rotary=True, include_division=True, wheel_pitch=10.0, wheel_start=0.0, wheel_end=360.0,
                      worm_pitch=5.0, worm_range=360.0, worm_start=0.0, blocks=[0.0, 90.0, 180.0, 270.0], repeats=7,
                      machine="RTH-522")
        d = G.ProgramDialog(None, dict(settings or {"fanuc_clamp_enabled": True, "fanuc_clamp_mcode": "M10",
                                                    "fanuc_unclamp_mcode": "M11"}), params, clamp=dict(clamp or {}, _mode="semi"))      # _mode=主画面で選んだ種類（セミクロ）
        d.focas_panel.cmb_unit.addItem("号機23", "23")
        d.focas_panel.cmb_unit.addItem("号機35", "35")
        return d

    def pick(self, d, axis=None, unit=None):
        if unit is not None:
            d.focas_panel.cmb_unit.setCurrentIndex(d.focas_panel.cmb_unit.findData(unit))
        if axis is not None:
            d.e_axis.setCurrentText(axis)

    def test_normal_screen_window_fills_by_unit_and_axis(self):
        d = self.dlg()
        self.assertTrue(d.c_clamp.isChecked())
        self.assertEqual((d.e_clamp_m.text(), d.e_unclamp_m.text()), ("M24", "M25"))   # 設定に残った軸（Z）の表の番号。設定の M10 は使わない
        self.assertFalse(d._clamp_block)
        self.assertNotIn("M10", d.preview.toPlainText())
        d._clamp_mode_given = ""                                                  # 測る種類が決まっていない: 空・送らない・一行の理由
        d.refresh()
        self.assertEqual(d.e_clamp_m.text(), "")
        self.assertTrue(d._clamp_block)
        self.assertIn("測る種類", d.lbl_clamp_note.text())
        self.assertNotIn("M80", d.preview.toPlainText())
        d._clamp_mode_given = "semi"
        self.pick(d, "Y", "23")
        self.assertEqual((d.e_clamp_m.text(), d.e_unclamp_m.text()), ("M22", "M23"))
        self.assertIn("社内のMコード表", d.lbl_clamp_note.text())
        self.assertIn("M22\nG04X1.\nM80\nM23\n", d.preview.toPlainText().replace("\r", ""))
        self.pick(d, "A")                                                         # 軸を選び直すと番号も付け直す
        self.assertEqual((d.e_clamp_m.text(), d.e_unclamp_m.text()), ("M26", "M27"))
        self.pick(d, "B")
        self.assertEqual((d.e_clamp_m.text(), d.e_unclamp_m.text()), ("M16", "M17"))
        self.pick(d, "Y", "35")                                                   # 35号機も同じ表
        self.assertEqual((d.e_clamp_m.text(), d.e_unclamp_m.text()), ("M22", "M23"))
        self.assertFalse(d._clamp_block)

    def test_shots_normal_window(self):
        import os
        out = os.environ.get("CLAMP_SHOTS")
        if not out:
            self.skipTest("CLAMP_SHOTS なし")
        from PySide6 import QtWidgets
        import nd287_app.gui as G
        self.dlg().close()                                   # QApplication を作る
        app = QtWidgets.QApplication.instance()
        for mode, label, want in (("full", "フルクロ", ("M41", "M23")), ("semi", "セミクロ", ("M22", "M23"))):
            d = self.dlg()
            d._clamp_mode_given = mode
            self.pick(d, "Y", "23")
            self.assertEqual((d.e_clamp_m.text(), d.e_unclamp_m.text()), want)
            for pt in (7, 12):
                G.apply_font(app, pt)
                d.resize(1280, 672)
                d.show()
                for _ in range(60):
                    app.processEvents()
                d.grab().save(str(Path(out) / f"通常画面_測定プログラムを作る窓_クランプ_Y軸_23号機_{label}_{want[0]}_{want[1]}_字{pt}.png"))
            d.close()

    def test_parts_checkboxes_wheel_repeat_default_and_worm_toggle(self):
        d = self.dlg()
        self.pick(d, "Y", "23")
        cb = d.c_cl_parts
        self.assertEqual([cb[k].isChecked() for k in ("fanuc_clamp_wheel", "fanuc_clamp_worm", "fanuc_clamp_repeat")], [True, False, True])
        txt = d.preview.toPlainText().replace("\r", "")
        self.assertNotIn("M22", txt.split("(WORM CW)")[1].split("(--- SAIGEN")[0])
        cb["fanuc_clamp_worm"].setChecked(True)
        txt = d.preview.toPlainText().replace("\r", "")
        self.assertIn("M22", txt.split("(WORM CW)")[1].split("(--- SAIGEN")[0])
        self.assertTrue(d._fanuc_settings()["fanuc_clamp_worm"])

    def test_full_kind_in_window_gives_servo_off_numbers_and_follows_kind_change(self):
        d = self.dlg()
        self.pick(d, "Y", "23")
        self.assertEqual((d.e_clamp_m.text(), d.e_unclamp_m.text()), ("M22", "M23"))
        d._clamp_mode_given = "full"                                                 # 続けて測る: フルへ変わった
        d.refresh()
        self.assertEqual((d.e_clamp_m.text(), d.e_unclamp_m.text()), ("M41", "M23"))
        d._clamp_mode_given = "semi"
        d.refresh()
        self.assertEqual((d.e_clamp_m.text(), d.e_unclamp_m.text()), ("M22", "M23"))

    def test_normal_screen_window_blocks_send_and_keeps_typed_value(self):
        from unittest import mock
        from PySide6 import QtWidgets
        d = self.dlg()
        d._clamp_mode_given = ""                                                   # 測る種類が決まっていない
        self.pick(d, "X", "35")
        self.assertTrue(d._clamp_block)
        with mock.patch.object(QtWidgets.QMessageBox, "warning") as w, mock.patch.object(d, "_send_by_focas") as sf:
            d.do_send()
            self.assertTrue(w.called)
            sf.assert_not_called()
        d.e_clamp_m.setText("M21")
        d.e_clamp_m.textEdited.emit("M21")
        d.e_unclamp_m.setText("M40")
        d.e_unclamp_m.textEdited.emit("M40")
        self.assertFalse(d._clamp_block)
        self.assertIn("M21\nG04X1.\nM80\nM40\n", d.preview.toPlainText().replace("\r", ""))
        d._clamp_mode_given = "semi"
        self.pick(d, None, "23")                                                   # 号機を選び直したら、入れた値より表を優先して付け直す
        self.assertEqual((d.e_clamp_m.text(), d.e_unclamp_m.text()), ("M20", "M21"))

    def test_normal_screen_registry_numbers_win_and_learned_value(self):
        d = self.dlg(clamp={"fanuc_clamp_enabled": True, "fanuc_clamp_mcode": "M50", "fanuc_unclamp_mcode": "M51"})
        self.pick(d, "X", "23")
        self.assertEqual((d.e_clamp_m.text(), d.e_unclamp_m.text()), ("M50", "M51"))
        d2 = self.dlg(settings={"fanuc_clamp_enabled": True, "clamp_mcodes_learned": {"23|X|semi": ["M21", "M40"]}})
        self.pick(d2, "X", "23")
        self.assertEqual((d2.e_clamp_m.text(), d2.e_unclamp_m.text()), ("M21", "M40"))
        d2._on_clamp_sent({"items": [{"written": True, "match": True}]})
        self.assertEqual(d2.settings["clamp_mcodes_learned"]["23|X|semi"], ["M21", "M40"])


if __name__ == "__main__":
    unittest.main()
