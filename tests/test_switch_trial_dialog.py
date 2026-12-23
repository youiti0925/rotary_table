# -*- coding: utf-8 -*-
"""実験の窓の ⑦ 実機の確かめ（偽物の機械。実機は未確認）。"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6 import QtCore, QtWidgets                      # noqa: E402

from nd287_app import experiment_dialog as D, switch_trial as T     # noqa: E402
from test_switch_trial import make                                   # noqa: E402

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class InlineThread:
    def __init__(self, target, daemon=None):
        self.target = target

    def start(self):
        self.target()


class TestDialog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.settings = {"focas_backup_dir": str(Path(self.tmp.name) / "控え"), "focas_host": "127.0.0.1"}
        self.dlg = D.ExperimentDialog(None, self.settings)
        self.client = make(status={"aut": 1})
        self.dlg._client = lambda: self.client

    def tearDown(self):
        self.dlg.close()
        self.dlg.deleteLater()
        APP.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        self.tmp.cleanup()

    def test_only_the_read_item_is_enabled_at_first_and_the_rest_wait_for_the_gate(self):
        d = self.dlg
        self.assertTrue(d.trial_btn["read"].isEnabled())
        self.assertFalse(any(d.trial_btn[i].isEnabled() for i in T.ITEM_IDS[1:]))
        d.c_on.setChecked(True)
        self.assertFalse(d.trial_btn["m00"].isEnabled())          # 1（読む）が通るまで押せない
        self.assertIn("使えません", d.lbl_auto.text())

    def test_reading_unlocks_the_next_item_and_records_it(self):
        d = self.dlg
        d.c_on.setChecked(True)
        with mock.patch.object(D.threading, "Thread", InlineThread):
            d._trial_run("read")
        self.assertIn("通った", d.trial_lbl["read"].text())
        self.assertTrue(all(d.trial_btn[i].isEnabled() for i in T.ITEM_IDS))      # 項目どうしは独立（読めれば、どれも押せる）

    def test_declined_confirmation_runs_nothing(self):
        d = self.dlg
        with mock.patch.object(D.QtWidgets.QMessageBox, "question", return_value=D.QtWidgets.QMessageBox.No), \
                mock.patch.object(D.threading, "Thread", InlineThread):
            d._trial_click("g10_same", True, T.TITLE["g10_same"])
        self.assertEqual(self.client.lib.m.writes, [])
        self.assertNotIn("//CNC_MEM/USER/PATH1/O7998", self.client.lib.m.programs)

    def test_pressing_says_something_at_once_and_failure_shows_the_reason(self):
        """2026-12-23 会社PC: 1 を押しても何も出なかった（つながるか時間切れになるまで黙っていた）。"""
        d = self.dlg
        held = []

        class Held(InlineThread):                          # つないでいる途中（糸はまだ終わらない）
            def start(self):
                held.append(self.target)
        self.assertIn("まず 1", d.lbl_now.text())
        with mock.patch.object(D.threading, "Thread", Held):
            d.trial_btn["read"].click()
            self.assertIn("つないでいます", d.log.toPlainText())
            self.assertIn("127.0.0.1", d.lbl_now.text())
            self.assertFalse(d.trial_btn["read"].isEnabled())

            def boom():
                raise D.focas_client.FocasError("connect", "機械から返事がありません")
            d._client = boom
            held[0]()
        self.assertIn("機械から返事がありません", d.log.toPlainText())
        self.assertIn("機械には何もしていません", d.log.toPlainText())
        self.assertTrue(d.trial_btn["read"].isEnabled())    # もう一度押せる
        self.assertIn("まず 1", d.lbl_now.text())

    def test_failed_connection_closes_the_helper(self):
        c = mock.Mock()
        c.call.side_effect = D.focas_client.FocasError("connect", "だめ")
        with mock.patch.object(D.focas_client, "make_client", return_value=c), self.assertRaises(D.focas_client.FocasError):
            D.ExperimentDialog._client(self.dlg)
        c.close.assert_called_once()

    def test_checks_come_first_and_the_old_controls_are_folded_away(self):
        d = self.dlg
        self.assertFalse(d.detail.isVisible())
        d.b_detail.setChecked(True)
        self.assertFalse(d.detail.isHidden())
        titles = [g.title() for g in d.findChildren(QtWidgets.QGroupBox)]
        self.assertTrue(any(t.startswith("実機の確かめ") for t in titles))
        self.assertFalse(any(t[:1] in "①②③④⑤⑥⑦" for t in titles))                # 番号が2組に重ならない

    def test_bot_mode_is_saved_to_settings(self):
        d = self.dlg
        with mock.patch.object(D, "save_settings") as sv:
            d.c_botmode.setCurrentIndex(d.c_botmode.findData("one"))
        self.assertEqual(self.settings["power_bot_mode"], "one")
        sv.assert_called()


if __name__ == "__main__":
    unittest.main()
