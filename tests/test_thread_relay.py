# -*- coding: utf-8 -*-
"""裏のスレッドが、閉じかけの窓の信号へ知らせても落ちない（2026-12-24。検索の不具合と同じ形が他にも無いようにする）。"""
import os
import threading
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtWidgets  # noqa: E402

from nd287_app import thread_relay  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class Win(QtWidgets.QDialog):
    said = QtCore.Signal(str)
    done = QtCore.Signal()

    def __init__(self):
        super().__init__()
        thread_relay.make_safe(self, "said", "done")
        self.got = []
        self.said.connect(self.got.append)


def pump(sec):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.002)


class TestThreadRelay(unittest.TestCase):
    def test_main_thread_emit_is_still_immediate(self):
        w = Win()
        w.said.emit("a")
        self.assertEqual(w.got, ["a"])                       # その場で届く（今までどおり）
        w.said.disconnect(w.got.append)
        w.said.emit("b")
        self.assertEqual(w.got, ["a"])

    def test_a_signal_named_done_does_not_break_dialog_accept_and_reject(self):
        w = Win()                                            # CartoRunDialog などは done という信号を持つ（QDialog.done と同じ名前）
        w.show()
        w.accept()
        self.assertEqual(w.result(), 1)
        w = Win()
        w.show()
        w.reject()
        self.assertEqual(w.result(), 0)

    def test_thread_emit_arrives_on_the_main_thread(self):
        w = Win()
        seen = []
        w.said.connect(lambda t: seen.append((t, QtCore.QThread.currentThread() is app.thread())))
        th = threading.Thread(target=lambda: w.said.emit("x"))
        th.start(); th.join()
        pump(0.1)
        self.assertEqual(seen, [("x", True)])

    def test_closing_the_window_while_a_thread_keeps_emitting_never_crashes(self):
        for _ in range(12):  # noqa: E741
            w = Win()
            go = threading.Event()

            def work(w=w, go=go):
                for i in range(400):
                    try:
                        w.said.emit(f"n{i}")
                    except RuntimeError:
                        pass                                 # 窓が先に消えた（落ちずに知らせてくれる分には問題ない）
                    time.sleep(0.0005)
            th = threading.Thread(target=work, daemon=True)
            th.start()
            pump(0.004 + (_ % 5) * 0.002)                    # 裏が emit している最中に閉じて消す
            w.close()
            w.deleteLater()
            QtWidgets.QApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
            th.join(5)
        pump(0.1)                                            # 落ちなければよい


if __name__ == "__main__":
    unittest.main()
