# -*- coding: utf-8 -*-
"""書き方の選び（取り外しの時だけ書く・G10の一覧書き）を画面から選ぶ（偽物の機械。2026-12-23。実機は未確認）。"""
import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6 import QtCore, QtWidgets                                  # noqa: E402

import nd287_app.gui as GUI                                             # noqa: E402
from nd287_app import focas_ops as F, g10_dialog as GD, switch_trial as T    # noqa: E402
from nd287_app.settings import DEFAULTS                                 # noqa: E402
from test_focas_write_dialog import WriteDialogBase                     # noqa: E402
from test_switch_trial import Base                                      # noqa: E402
import test_g10_list                                                    # noqa: E402

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class InlineThread:
    def __init__(self, target, daemon=None):
        self.start = target


def _drop(d):
    d.close()
    d.deleteLater()
    APP.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)


class TestSettingsChoice(unittest.TestCase):
    def values(self, pick=None, **st):
        d = GUI.SettingsDialog(None, dict(copy.deepcopy(DEFAULTS), **st))
        try:
            if pick:
                d.cmb_estop.setCurrentIndex(d.cmb_estop.findData(pick))
            return d.values()["param_write_estop"], d.lbl_estop_note.text()
        finally:
            _drop(d)

    def test_default_stays_estop_and_detach_warns(self):
        self.assertEqual(self.values()[0], "estop_only")
        v, note = self.values("detached_only")
        self.assertEqual(v, "detached_only")
        self.assertIn("見つかっていません", note)

    def test_other_modes_already_in_settings_are_kept(self):
        for m in ("released_only", "either"):
            self.assertEqual(self.values(param_write_estop=m)[0], m)


class TestWriteWindow(WriteDialogBase):
    def tearDown(self):
        F.set_estop_mode("estop_only")
        super().tearDown()

    def test_note_shows_only_when_detach_is_chosen_and_g10_needs_a_plan(self):
        F.set_estop_mode("released_only")
        d = self.dialog()
        self.assertFalse(d.b_g10.isEnabled())
        self.go(d)
        self.assertTrue(d.lbl_detach.isHidden())
        self.assertTrue(d.b_g10.isEnabled())
        F.set_estop_mode("detached_only")
        d._refresh_enabled()
        self.assertFalse(d.lbl_detach.isHidden())

    def test_backup_is_taken_again_after_g10_wrote(self):
        F.set_estop_mode("released_only")
        d = self.dialog()
        self.go(d)
        for touched in (False, True):
            with mock.patch.object(GD.G10ListDialog, "exec", lambda s, t=touched: setattr(s, "touched", t)), \
                    mock.patch.object(d, "take_backup") as tb:
                d.open_g10()
            self.assertEqual(tb.called, touched)
            self.assertTrue(d._timer.isActive())


class TestG10Dialog(Base):
    prep = test_g10_list.TestG10List.prep

    def setUp(self):
        super().setUp()
        self.c = self.prep()
        items = [{"no": 1622, "label": "A1", "new": "64"}, {"no": 1320, "label": "A1", "new": "99999"},
                 {"no": 1622, "label": "A2", "new": "48"}, {"no": 20, "label": "", "new": "4"}]
        self.d = GD.G10ListDialog(None, self.settings, items, self.c)
        p = mock.patch.object(GD.threading, "Thread", InlineThread)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(lambda: _drop(self.d))

    def value(self):
        return self.c.lib.m.params[(1622, "A1")]

    def test_nothing_is_written_until_the_person_agrees(self):
        d = self.d
        self.assertFalse(d.b_write.isEnabled())
        d.b_plan.click()
        self.assertEqual(d.tbl.rowCount(), 2)
        self.assertIn("1 件", d.b_write.text())
        with mock.patch.object(d, "_question", return_value=False):
            d.b_write.click()
        self.assertEqual((self.value(), d.touched), ("32", False))
        d.cmb_axis.setCurrentIndex(1)                       # 軸を変えたら、一覧を見直すまで書けない
        self.assertFalse(d.b_write.isEnabled())

    def test_agreed_write_goes_through_and_can_be_repeated(self):
        d = self.d
        for v in ("32", "33"):                              # 2回目は、機械に残った O7995 を入れ替える
            self.c.lib.m.set_param(1622, "A1", v)
            self.c.lib.m.status["aut"] = 1
            d.b_plan.click()
            with mock.patch.object(d, "_question", return_value=True):
                d.b_write.click()
            self.assertEqual(self.value(), "64", d.log.toPlainText())
        self.assertTrue(d.touched)
        self.assertEqual(self.c.lib.m.params[(1320, "A1")], "1000")

    def test_refusal_reason_is_shown(self):
        self.c.lib.m.alarms = []
        self.d.b_plan.click()
        self.assertIn("書込許可", self.d.log.toPlainText())
        self.assertFalse(self.d.b_write.isEnabled())


if __name__ == "__main__":
    unittest.main()
