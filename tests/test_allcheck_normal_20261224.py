# -*- coding: utf-8 -*-
"""通常画面と道具の窓の全動作確認(2026-12-24)で見つけた不具合の再発防止。
・［部分再測定］ボタンを本当に押すと落ちていた（ボタンの信号の bool が preselect に入った）
・字が大きい時、機械の窓のポート欄・状態の札・「はじめての設定」ボタンが切れた
・詳細表示の窓が画面より高かった／折り返す文のある窓が字12ptで文を重ねた"""
import copy
import tempfile
import unittest
from pathlib import Path

from PySide6 import QtWidgets

from nd287_app import gui as G, settings as S, window_parts as WP
from nd287_app.nd287 import DummyDevice
from nd287_app.settings import DEFAULTS

FX = Path(__file__).parent / "fixtures"


class TestAllCheck(unittest.TestCase):
    def setUp(self):
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.tmp = tempfile.TemporaryDirectory()
        self._sp = S.settings_path
        S.settings_path = lambda: Path(self.tmp.name) / "s.json"
        self._font = self.app.font()
        self._exec = QtWidgets.QDialog.exec

    def tearDown(self):
        QtWidgets.QDialog.exec = self._exec
        self.app.setFont(self._font)
        S.settings_path = self._sp
        self.tmp.cleanup()

    def window(self, pt=7):
        st = copy.deepcopy(DEFAULTS)
        st.update(focas_auto_find=False, save_root=self.tmp.name, bs_save_root="", webapp_sync_enabled=False, ui_font_pt=pt)
        G.apply_font(self.app, pt)
        G.apply_theme(self.app, "ネイビー・コーポレート")
        w = G.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        w.flow_timer.stop()
        w.show()
        return w

    def test_partial_button_click_opens_dialog(self):
        w = self.window()
        w.load_bs_file(str(FX / "260976K.bs"))
        opened = []
        QtWidgets.QDialog.exec = lambda self: (opened.append(type(self).__name__), 0)[1]
        w.b_partial.click()                       # 本当にボタンを押す（信号の bool が引数に入る）
        self.assertEqual(opened, ["PartialRemeasureDialog"])
        w.close()

    def test_connect_band_fields_fit_at_12pt(self):
        for pt in (7, 12):
            w = self.window(pt)
            d = G.FocasDialog(w, w.settings)
            d.show()
            self.app.processEvents()
            self.assertGreaterEqual(d.sp_port.width() + 2, d.sp_port.minimumSizeHint().width(), f"{pt}pt ポート欄が切れる")
            self.assertGreaterEqual(d.lbl_state.minimumWidth(), d.lbl_state.fontMetrics().horizontalAdvance("つながっていません"))
            d.close()
            w.close()

    def test_detail_dialog_not_taller_than_screen(self):
        from nd287_app import detail_view as D
        w = self.window()
        d = D.DetailDialog(w)
        avail = self.app.primaryScreen().availableGeometry().height()
        self.assertLessEqual(d.height(), avail)
        d.close()
        w.close()


if __name__ == "__main__":
    unittest.main()
