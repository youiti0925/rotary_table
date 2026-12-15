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
        self.publish("finish", 題="書き換えようとした題", ひとこと1="片付けを忘れずに")
        h, dlg = make(self.d)
        self.goto(dlg, "finish")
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
