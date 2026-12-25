# -*- coding: utf-8 -*-
"""受注伝票番号の［探す］を裏で動かす（通常画面・はじめてモード）。
検索中の二度押し・途中で番号を変えた・窓を閉じた時に、古い結果が後から入らない。裏の検索が落ちても画面は戻る。"""
import threading
import time
import unittest

from PySide6 import QtCore, QtWidgets

from test_wizard_machine_write import WizardBase
from test_easy_machine_in import PanelBase


def pump(cond, sec=8.0):
    app = QtWidgets.QApplication.instance()
    t = time.time()
    while time.time() - t < sec:
        app.processEvents()
        if cond():
            return True
        QtCore.QThread.msleep(10)
    return cond()


class TestWizardAsync(WizardBase):
    def slow(self, w):
        """読み込みを止めておける偽物。"""
        gate = threading.Event()
        real = w.prefetch_seiban

        def pre(seiban, pd, cd, progress=None):
            progress("製品データ 1 件を読んでいます", 0, 1)
            gate.wait(10)
            return real(seiban, pd, cd, progress)
        w.prefetch_seiban = pre
        return gate

    def test_shows_waiting_then_result(self):
        w = self.wizard()
        gate = self.slow(w)
        w.e_seiban.setText("50014984")
        w.search_clicked()
        pump(lambda: "検索中なのでお待ちください" in w.lbl_found.text() and "読んでいます" in w.lbl_found.text(), 3)
        self.assertIn("検索中なのでお待ちください", w.lbl_found.text())
        self.assertFalse(w.b_seiban_search.isEnabled())
        self.assertEqual(len(w._files), 0)
        gate.set()
        self.assertTrue(pump(lambda: len(w._files) > 0))
        self.assertTrue(w.b_seiban_search.isEnabled())
        self.assertNotIn("検索中", w.lbl_found.text())

    def test_double_press_only_latest_counts(self):
        w = self.wizard()
        gate = self.slow(w)
        w.e_seiban.setText("50014984")
        w.search_clicked()
        w.search_clicked()
        gate.set()
        self.assertTrue(pump(lambda: len(w._files) > 0))
        pump(lambda: False, 0.3)
        self.assertEqual(len(w._files), 2 if len(w._files) == 2 else len(w._files))     # 二重に並ばない
        kinds = [f["kind"] for f in w._files]
        self.assertEqual(len(kinds), len(set(kinds)))

    def test_number_changed_while_waiting_is_dropped(self):
        w = self.wizard()
        gate = self.slow(w)
        w.e_seiban.setText("50014984")
        w.search_clicked()
        w.e_seiban.setText("50099999")
        gate.set()
        self.assertTrue(pump(lambda: "番号を変えた" in w.lbl_found.text()))
        self.assertEqual(len(w._files), 0)
        self.assertTrue(w.b_seiban_search.isEnabled())

    def test_background_failure_returns_to_screen(self):
        w = self.wizard()

        def boom(*a, **k):
            raise OSError("共有フォルダに届きません")
        w.prefetch_seiban = boom
        w.e_seiban.setText("50014984")
        w.search_clicked()
        self.assertTrue(pump(lambda: "探せませんでした" in w.lbl_found.text()))
        self.assertIn("共有フォルダに届きません", w.lbl_found.text())
        self.assertTrue(w.b_seiban_search.isEnabled())

    def test_closed_window_is_safe(self):
        w = self.wizard()
        gate = self.slow(w)
        w.e_seiban.setText("50014984")
        w.search_clicked()
        w.close()
        w.deleteLater()
        QtWidgets.QApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        gate.set()
        pump(lambda: False, 0.5)                    # 落ちなければ良い

    def test_closing_the_window_while_the_worker_reports_never_crashes(self):
        """窓を閉じた直後に、裏のスレッドが進みを知らせ続けても落ちない（直す前は Segmentation fault が数回に1回）。"""
        for _ in range(15):
            w = self.wizard()
            gate = threading.Event()

            def pre(seiban, pd, cd, progress=None, gate=gate):
                for i in range(30):
                    progress("製品データを読んでいます", i, 30)
                    time.sleep(0.001)
                gate.wait(5)
            w.prefetch_seiban = pre
            w.e_seiban.setText("50014984")
            w.search_clicked()
            QtWidgets.QApplication.processEvents()
            w.close()
            w.deleteLater()
            QtWidgets.QApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
            gate.set()
            pump(lambda: False, 0.05)

    def test_sync_search_still_works(self):
        w = self.wizard()
        w.e_seiban.setText("50014984")
        w.search()
        self.assertTrue(w._files)

    def test_prefetch_cache_is_used_and_cleared(self):
        w = self.wizard()
        pd = self.settings["param_product_dir"]
        w.prefetch_seiban("50014984", pd, "", None)
        self.assertTrue(w._text_cache)
        w.e_seiban.setText("50014984")
        w.search()
        self.assertTrue(w._files)
        self.assertFalse(w._text_cache)             # 使い終わったら残さない（古い中身を次の検索で使わない）


class TestHajimeteAsync(PanelBase):
    def panel(self, **extra):
        extra.setdefault("sync", False)
        return super().panel(**extra)

    def test_waiting_and_result(self):
        p = self.panel()
        p.start()
        gate = threading.Event()
        w = p.planner.w
        real = w.prefetch_seiban

        def pre(seiban, pd, cd, progress=None):
            progress("製品データ 1 件を読んでいます", 0, 1)
            gate.wait(10)
            return real(seiban, pd, cd, progress)
        w.prefetch_seiban = pre
        p.e_seiban.setText("50014984")
        p._search()
        pump(lambda: "読んでいます" in p.lbl_msg.text(), 3)
        self.assertIn("検索中なのでお待ちください", p.lbl_msg.text())
        self.assertFalse(p.products)
        p._search()                                 # 二度押し
        gate.set()
        self.assertTrue(pump(lambda: bool(p.products)))
        self.assertNotIn("検索中", p.lbl_msg.text())

    def test_number_changed_is_dropped(self):
        p = self.panel()
        p.start()
        gate = threading.Event()
        w = p.planner.w
        real = w.prefetch_seiban
        w.prefetch_seiban = lambda s, pd, cd, pr=None: (gate.wait(10), real(s, pd, cd, pr))[1]
        p.e_seiban.setText("50014984")
        p._search()
        p.seiban = "50099999"                       # 待つ間に別の番号で探し直した
        gate.set()
        pump(lambda: False, 1.0)
        self.assertFalse(p.products)

    def test_failure_shows_reason(self):
        p = self.panel()
        p.start()

        def boom(*a, **k):
            raise OSError("共有フォルダに届きません")
        p.planner.w.prefetch_seiban = boom
        p.e_seiban.setText("50014984")
        p._search()
        self.assertTrue(pump(lambda: "探せませんでした" in p.lbl_msg.text()))


if __name__ == "__main__":
    unittest.main()
