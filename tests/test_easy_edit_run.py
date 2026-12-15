# -*- coding: utf-8 -*-
"""直した文・写真が、本番のはじめてモードの画面に出る（段2）。"""
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtGui, QtWidgets

from nd287_app import easy_flow as F
from nd287_app import easy_mode as EM
from nd287_app import easy_step_numbers as N
from nd287_app import easy_steps_store as S
from nd287_app import shared_sync as SS

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class Host(QtWidgets.QWidget):
    settings = {}


def make(d):
    h = Host()
    dlg = EM.EasyModeDialog(h, None)
    dlg.photo_base = d
    return h, dlg


class TestRun(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def publish(self, sid, **kw):
        S.save(S.master_path(None, self.d), {N.number(sid): S.make_row(sid, kw, "清水", "PC1", "2026-12-15T09:00")})

    def goto(self, dlg, sid):
        dlg.step_rows = dlg._load_step_rows()
        dlg.flow = "measure"
        dlg._enter(F.INDEX[sid])

    def test_edited_text_and_number_show_on_real_screen(self):
        self.publish("override", 題="早送りは 25% で", 文1="つまみを 25% に合わせます", なぜ="速すぎると危ないから", ひとこと1="オイルを確かめます")
        h, dlg = make(self.d)
        self.goto(dlg, "override")
        self.assertEqual(dlg.lbl_title.text(), "早送りは 25% で")
        self.assertIn("つまみを 25% に合わせます", dlg.lbl_lines.text())
        self.assertIn("オイルを確かめます", dlg.lbl_lines.text())
        self.assertIn("速すぎると危ない", dlg.lbl_why.text())
        self.assertEqual(dlg.lbl_no.text(), N.label("override"))

    def test_untouched_step_is_unchanged_and_has_number(self):
        h, dlg = make(self.d)
        self.goto(dlg, "dial_mem")
        self.assertEqual(dlg.lbl_title.text(), F.step("dial_mem")["title"])
        self.assertEqual(dlg.lbl_no.text(), "No.%03d" % N.number("dial_mem"))

    def test_app_made_step_keeps_its_own_text_but_gets_extra(self):
        self.publish("start1", 題="書き換えようとした題", ひとこと1="片付けを忘れずに")
        h, dlg = make(self.d)
        self.goto(dlg, "start1")
        self.assertNotEqual(dlg.lbl_title.text(), "書き換えようとした題")      # アプリが作る文の題は直せない（段5まで）
        self.assertIn("片付けを忘れずに", dlg.lbl_lines.text())

    def test_photo_shows_and_missing_photo_does_not_break(self):
        img = QtGui.QImage(400, 300, QtGui.QImage.Format_RGB32)
        img.fill(0x884422)
        (self.d / "はじめて写真").mkdir()
        img.save(str(self.d / "はじめて写真" / "a.jpg"))
        self.publish("override", 写真1="a.jpg", 写真の説明1="つまみの位置", 写真2="nai.jpg", 先に出すもの="写真")
        h, dlg = make(self.d)
        self.goto(dlg, "override")
        self.assertEqual(dlg._step_photo.name, "a.jpg")
        self.assertIn("つまみの位置", dlg.lbl_lines.text() + "".join(l.text() for l in dlg.findChildren(QtWidgets.QLabel)))

    def test_broken_csv_falls_back_to_base(self):
        p = S.master_path(None, self.d)
        p.parent.mkdir(parents=True)
        p.write_bytes(b"\xff\xfe broken \x00")
        h, dlg = make(self.d)
        self.goto(dlg, "override")
        self.assertEqual(dlg.lbl_title.text(), F.step("override")["title"])

    def test_entry_buttons_exist(self):
        h, dlg = make(self.d)
        self.assertTrue(hasattr(dlg, "b_edit_steps"))
        self.assertTrue(hasattr(dlg, "lbl_no"))

    def test_photos_are_shared_by_sync(self):
        self.assertEqual(SS.PHOTO_DIR, "はじめて写真")
        root = Path(tempfile.mkdtemp())
        (self.d / "はじめて写真").mkdir()
        (self.d / "はじめて写真" / "x.jpg").write_bytes(b"abc")
        rep = SS.Report()
        SS.sync_data(self.d / SS.PHOTO_DIR, root / SS.PHOTO_DIR, {}, rep, key="photos", kind=SS.PHOTO_DIR, count="photo",
                     now=4e9)
        self.assertEqual(rep.photo_up, 1)
        self.assertTrue((root / SS.PHOTO_DIR / "x.jpg").exists())


if __name__ == "__main__":
    unittest.main()


class TestAdded(unittest.TestCase):
    """現場で足した手順（段3）。"""

    def tearDown(self):
        F.set_added_steps([])

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        row = S.make_row("add501", {"題": "エアーの元栓を開ける", "文1": "壁の元栓を開けます", "なぜ": "エアーが無いと、機械が動かないためです",
                                    "足した手順の種類": "やりました", "場所": "No.036 の前", "出す条件": "傾斜を測るとき"}, "清水", "PC1", "t")
        row2 = S.make_row("add502", {"題": "片付ける前に写真を撮る", "なぜ": "記録に残すためです", "足した手順の種類": "見るだけ",
                                     "場所": "No.501 の後", "出す条件": "いつも", "状態": "休み"}, "清水", "PC1", "t")
        S.save(S.master_path(None, self.d), {501: row, 502: row2})

    def test_added_step_appears_only_when_condition_holds_and_rest_is_skipped(self):
        h, dlg = make(self.d)
        dlg.step_rows = dlg._load_step_rows()
        self.assertIn("add501", F.INDEX)
        self.assertNotIn("add502", F.INDEX)                          # 休みは入らない
        ids = lambda ctx: [s["id"] for s in F.STEPS if "measure" in s["fl"] and F.needed(s["id"], F.OFFLINE, ctx)]
        self.assertIn("add501", ids({"tilt": True}))
        self.assertNotIn("add501", ids({}))
        self.assertLess(F.INDEX["add501"], F.INDEX["start1"])
        self.assertEqual(F.INDEX["add501"] + 1, F.INDEX["start1"])

    def test_added_step_is_shown_and_can_be_passed_with_yarimashita(self):
        h, dlg = make(self.d)
        dlg.step_rows = dlg._load_step_rows()
        dlg.flow = "measure"
        dlg._enter(F.INDEX["add501"])
        self.assertEqual(dlg.lbl_title.text(), "エアーの元栓を開ける")
        self.assertIn("壁の元栓", dlg.lbl_lines.text())
        self.assertEqual(dlg.lbl_no.text(), "No.501")
        self.assertIn("エアーが無い", dlg.lbl_why.text())
        dlg._manual_done()                                             # 人が「やりました」を押す
        dlg._next()
        self.assertNotEqual(dlg.i, F.INDEX["add501"])

    def test_validate_added_blocks_bad_rows(self):
        bad = S.make_row("add503", {"題": "x", "足した手順の種類": "やりました", "場所": "No.036 の前"}, "a", "p", "t")
        self.assertTrue(any("なぜ" in p for p in S.validate("add503", bad)))
        bad["なぜ"] = "y"
        bad["出す条件"] = "いつも,傾斜を測るとき,2軸のとき"
        self.assertTrue(any("2つまで" in p for p in S.validate("add503", bad)))
        bad["出す条件"] = "でたらめ"
        self.assertTrue(S.validate("add503", bad))
        bad["出す条件"] = "いつも"
        bad["場所"] = "No.001 の前"                                    # ホームの前
        self.assertTrue(S.validate("add503", bad))
        bad["場所"] = "No.036 の前"
        self.assertEqual(S.validate("add503", bad), [])

    def test_routes_show_added_step(self):
        from nd287_app import easy_routes as R
        F.set_added_steps(S.added_specs(S.load(S.master_path(None, self.d))))
        self.assertIn("add501", R.run("connect", ("tilt",)))
        self.assertNotIn("add501", R.run("connect"))


class TestTemplated(unittest.TestCase):
    """アプリが文を作る手順も、差し込みの印を使って直せる（段5）。"""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def test_unknown_marks_are_rejected(self):
        row = S.make_row("axis_on", {"題": "{軸}を有効にする", "なぜ": "測るため"}, "a", "p", "t")
        self.assertEqual(S.validate("axis_on", row), [])
        row = S.make_row("axis_on", {"題": "{じく}を有効にする", "なぜ": "測るため"}, "a", "p", "t")
        self.assertTrue(any("{じく}" in p for p in S.validate("axis_on", row)))
        row = S.make_row("fields", {"題": "{軸}", "なぜ": "x"}, "a", "p", "t")
        self.assertTrue(S.validate("fields", row))

    def test_axis_on_title_filled_on_real_screen(self):
        S.save(S.master_path(None, self.d), {N.number("axis_on"): S.make_row(
            "axis_on", {"題": "測る軸（{軸}）の取り外しを有効にする", "なぜ": "有効にしないと動かないためです"}, "清水", "PC1", "t")})
        h, dlg = make(self.d)
        dlg.step_rows = dlg._load_step_rows()
        dlg.flow = "measure"
        dlg.ctx["axes"] = [("回転", "X")]
        dlg._enter(F.INDEX["axis_on"])
        t = dlg.lbl_title.text()
        self.assertIn("測る軸（", t)
        self.assertNotIn("{", t)
        self.assertIn("X軸", t)
        self.assertEqual(S.fill("{件数}件", {"件数": 3}), "3件")
