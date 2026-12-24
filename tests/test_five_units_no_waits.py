# -*- coding: utf-8 -*-
"""2026-12-24 ゆうさん「ここ1週間ずっと俺の時間を奪っとる、対策を今すぐ」。
つながない通し（オークマ等）で5台続けて測る時、人がするのは 機械の起動ボタン と 載せ替え（機番を変える）だけ。
アプリが人に出す窓・確認（_confirm・QMessageBox・QDialog.exec）は1回も出ない。出たら失敗。
本物のアプリの窓を開き、偽の CARTO（時計で進む）で最後まで保存まで流す。"""
import os
import tempfile
import unittest
from unittest import mock

from PySide6 import QtWidgets

from nd287_app import carto_app, carto_dialog as D
from tests.test_carto_offline import OfflineCarto
from tests.test_carto_whole import Clock, patch_time


class Prompts:
    """人に出た窓・確認を全部数える。"""
    def __init__(self):
        self.seen = []

    def log(self, what):
        def f(*a, **k):
            self.seen.append(what + ": " + " ".join(str(x)[:60] for x in a if isinstance(x, str)))
            return QtWidgets.QMessageBox.Yes
        return f


class TestFiveUnits(unittest.TestCase):
    def test_five_units_in_a_row_ask_nobody_anything(self):
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        p = Prompts()
        clk = Clock()
        cap = OfflineCarto(clk)
        d = D.CartoRunDialog(None, {"carto_wait": "dwell"}, "RBS-250", "100001")
        self.addCleanup(d.close)
        d.c_kind.setCurrentText("回転")
        d.c_loop.setCurrentText("セミクロ")
        d.e_axis.setText("A")
        d.x_offline.setChecked(True)
        d.said_log = []
        d.said.connect(d.said_log.append)
        d._run = lambda work, hands_off=False: work()
        d._confirm = lambda text: (p.seen.append("_confirm: " + text[:60]) or True)
        d._capture = lambda settle: cap
        d._export_work = lambda: None
        d._connect = mock.Mock(side_effect=AssertionError("機械へつないだ"))
        restore = patch_time(clk)
        self.addCleanup(restore)
        cwd, tmp = os.getcwd(), tempfile.mkdtemp()
        os.chdir(tmp)
        self.addCleanup(lambda: os.chdir(cwd))
        qm = QtWidgets.QMessageBox
        with mock.patch.object(carto_app, "open_explore", lambda **k: None), mock.patch.object(carto_app, "open_capture", lambda **k: None), \
                mock.patch.object(carto_app, "close_all", lambda **k: None), \
                mock.patch.object(qm, "question", p.log("QMessageBox.question")), mock.patch.object(qm, "warning", p.log("QMessageBox.warning")), \
                mock.patch.object(qm, "information", p.log("QMessageBox.information")), mock.patch.object(qm, "critical", p.log("QMessageBox.critical")), \
                mock.patch.object(QtWidgets.QDialog, "exec", p.log("QDialog.exec")):
            for unit in range(5):
                d.e_machine.setText(f"10000{unit + 1}")
                cap.saved.clear()
                cap.section = -1
                d.start()
                self.assertTrue(cap.saved, f"{unit + 1}台目が保存まで進んでいない")
        self.assertEqual(p.seen, [], "人に出た窓・確認:\n" + "\n".join(p.seen))


if __name__ == "__main__":
    unittest.main()


class TestFiveUnitsSave(unittest.TestCase):
    def test_five_units_import_and_official_save_ask_nobody_anything(self):
        """測り終わった後（取り込み → 正式な保存）も、5台続けて何も聞かない。機番が違えば保存名も違うので、同名の確認も出ない。"""
        import copy
        import shutil
        from pathlib import Path
        from nd287_app import gui
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        from tests.test_carto_import import WHEEL, WORM_OLD
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        p = Prompts()
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            st = copy.deepcopy(DEFAULTS)
            st.update(focas_auto_find=False, save_root=str(t / "save"), bs_save_root="", webapp_sync_enabled=False,
                      user_rotary_csv=str(t / "r.csv"), user_tilt_csv=str(t / "t.csv"),
                      user_rotary_repeat_csv=str(t / "rr.csv"), user_tilt_repeat_csv=str(t / "tr.csv"))
            win = gui.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
            self.addCleanup(win.close)
            win.e_model.setText("RBS-250")
            worm = t / WHEEL.name.replace("ホイール", "ウォーム")
            shutil.copy(WORM_OLD, worm)
            qm = QtWidgets.QMessageBox
            with mock.patch.object(qm, "question", p.log("QMessageBox.question")), mock.patch.object(qm, "warning", p.log("QMessageBox.warning")), \
                    mock.patch.object(qm, "information", p.log("QMessageBox.information")), mock.patch.object(qm, "critical", p.log("QMessageBox.critical")), \
                    mock.patch.object(QtWidgets.QDialog, "exec", p.log("QDialog.exec")):
                for unit in range(5):
                    win.load_carto([str(WHEEL), str(worm)])
                    win.e_machine.setText(f"20000{unit + 1}")                       # 取り込みで機番が同じファイルの物になるので、台ごとの機番にする
                    win._easy_saving = True
                    win._flow_saved = False
                    try:
                        win.save()
                    finally:
                        win._easy_saving = False
                    self.assertTrue(win._flow_saved, f"{unit + 1}台目が保存できていない: {win.statusBar().currentMessage()} / {p.seen} / 機番={win.e_machine.text()}")
        self.assertEqual(p.seen, [], "人に出た窓・確認:\n" + "\n".join(p.seen))
