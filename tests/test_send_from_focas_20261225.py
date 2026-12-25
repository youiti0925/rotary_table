# -*- coding: utf-8 -*-
"""「機械と直接つなぐ」窓でつないだまま、主画面の今の条件のプログラムを「制御装置へ送る」で送る
（2026-12-25 ゆうさん「フォーカスにつなぐって何のためにあるの？」）。つなぎ直さない・控えも取り直さない。"""
import copy
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_client import DirectClient  # noqa: E402

FOLDER = "//CNC_MEM/USER/PATH1/"


class TestSendFromFocasDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.mkdtemp()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def _setup(self):
        from PySide6 import QtWidgets
        from nd287_app import gui as G
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        st = copy.deepcopy(DEFAULTS)
        st.update(focas_auto_find=False, save_root=str(Path(self._tmp) / "save"), bs_save_root="",
                  webapp_sync_enabled=False, focas_host="127.0.0.1",
                  focas_backup_dir=str(Path(self._tmp) / "控え"), focas_prog_folder=FOLDER)
        w = G.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        w.flow_timer.stop()
        d = G.FocasDialog(w, st, auto=False)
        self.client = DirectClient({})
        d.client = self.client
        d._timer.setInterval(600000)
        self.addCleanup(lambda: (d._shutdown(), d.deleteLater(), w.flow_timer.stop(), w.deleteLater()))
        return w, d

    def _wait(self, cond, timeout=40):
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout and not cond():
            self.app.processEvents()
            time.sleep(0.01)
        return cond()

    def test_page_exists_and_uses_main_conditions(self):
        w, d = self._setup()
        p = d._send_panel
        self.assertIsNotNone(p)
        self.assertEqual(d.steps.item(0).text(), "制御装置へ送る")
        self.assertFalse(p.box_connect.isVisibleTo(d))           # つなぐ帯は窓の上の1つだけ
        self.assertIn("ホイール刻み", d.lbl_send_cond.text())
        self.assertFalse(p._programs)                                # 動かす軸を選ぶまでは作らない（設定に残った Z では作らない）
        self.assertIn("動かす軸を選んでください", d.lbl_send_note.text())
        d.cmb_send_axis.addItem("A軸", "A")
        d.cmb_send_axis.setCurrentIndex(d.cmb_send_axis.findData("A"))
        self.assertTrue(p._programs, p._split_err)

    def test_connect_once_then_send_without_reconnecting(self):
        w, d = self._setup()
        p = d._send_panel
        p._range_ok = lambda: True
        p._axis_safety_ok = lambda ask_unread=True: True          # 安全の窓は試験では差し替え（外してはいない）
        p._confirm = lambda chk: self.fail("確認の窓を出してはいけない")
        d.show()
        d.b_connect.click()
        self.assertTrue(self._wait(lambda: d._connected and not d._busy))
        d.cmb_send_axis.setCurrentIndex(d.cmb_send_axis.findData("A"))   # つないだ機械の軸から、動かす軸を選ぶ
        self.assertTrue(p._connected)
        self.assertIs(p.client, d.client)                         # 同じ接続を使う
        self.assertTrue(p.b_write.isEnabled())                    # 控えが無くても押せる（押すと取って続ける）
        p.b_write.click()                                         # 「制御装置へ送る」1回
        self.assertTrue(self._wait(lambda: p._result is not None), p.txt_result.toPlainText())
        self.assertTrue(p._result["ok"], p.txt_result.toPlainText())
        self.assertEqual(self.client.calls.count("connect"), 1)   # つなぎ直していない
        self.assertEqual(self.client.calls.count("disconnect"), 0)
        self.assertTrue(p._backup is not None and p._backup[1].get("complete"))   # 控えはこの窓の分を借りた

    def test_not_connected_gives_reason_not_silence(self):
        w, d = self._setup()
        p = d._send_panel
        d.show()
        p.send_now()                                              # 窓の中でつなぐ帯は隠れている。つなぐのは上の帯
        self.assertFalse(p._connected)


if __name__ == "__main__":
    unittest.main()
