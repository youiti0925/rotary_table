"""CARTO（Capture）を開いた直後にエラー窓が出て落ちたら、窓を閉じて1回だけ開き直す（2026-12-22 ゆうさん）。
偽物の Capture（1回目は「Goodhew.Analytics のロード試行中に例外…」の窓を出して消える）で、open_capture まで通す。"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from nd287_app import carto_app as A, carto_errdlg as E
from nd287_app.carto_run import CartoError

MSG = "モジュール Goodhew.Analytics のロード試行中に例外が発生しました。アプリケーションが終了します。"


class Clock:
    t = 0.0

    def sleep(self, s):
        self.t += s


class FakeWindow:
    hwnd = 0

    class El:
        def __init__(s, auto_id, name="", ctype=None):
            s.auto_id, s.name, s.control_type = auto_id, name, ctype
        def select(s): pass
        def invoke(s): pass

    def elements(self):
        return [self.El(n, n) for n in ("データ設定", "XR20StatusView_Status")] + [self.El("XR20StatusView_Status", "接続")]

    def front(self): pass
    def release(self): pass


class World:
    """starts 回目に起動した時の振る舞い: fail_starts に入っている回は、エラー窓を出して数秒後にアプリが消える。"""

    def __init__(self, fail_starts, late=False):
        self.clk, self.starts, self.fail, self.late = Clock(), 0, set(fail_starts), late
        self.dialog_open = self.proc = self.window = False
        self.dismissed, self.said = [], []
        self.bad, self.t0 = False, 0.0

    def start(self, path):
        self.starts += 1
        self.t0 = self.clk.t
        self.bad = self.starts in self.fail
        self.proc = True
        self.window = self.dialog_open = False

    def tick(self):
        dt = self.clk.t - self.t0 if self.starts else 0
        if self.bad and not self.late and dt >= 2 and self.proc and not self.dismissed_this():
            self.dialog_open = True
        if self.bad and self.late and dt >= 3 and self.proc and not self.dismissed_this():
            self.window, self.dialog_open = True, True
        if not self.bad and dt >= 3:
            self.window = True

    def dismissed_this(self):
        return len(self.dismissed) >= self.starts

    def dialogs(self):
        self.tick()
        return [{"hwnd": 1, "title": "Capture", "text": MSG}] if self.dialog_open else []

    def dismiss(self, d):
        self.dismissed.append(d)
        self.dialog_open = False
        self.proc = False
        self.window = False

    def running(self):
        return self.proc

    def find(self, title):
        self.tick()
        return FakeWindow() if self.window else None


class TestLaunchRetry(unittest.TestCase):
    def run_open(self, world):
        with tempfile.TemporaryDirectory() as t:
            exe = Path(t) / "Capture.exe"
            exe.write_text("x")
            with mock.patch.object(A, "exe_path", lambda title: exe), \
                    mock.patch.object(A, "window", world.find), mock.patch.object(A, "maximize", lambda w: None), \
                    mock.patch.object(E, "find_error_dialogs", lambda *a: world.dialogs()), \
                    mock.patch.object(E, "dismiss", world.dismiss), mock.patch.object(E, "process_running", lambda n: world.running()), \
                    mock.patch.object(A.os, "startfile", lambda p, cwd=None: world.start(p), create=True):
                return A.open_capture(say=world.said.append, sleep=world.clk.sleep, need_xr20=False)

    def test_first_start_dies_with_error_window_then_reopens_once(self):
        w = World(fail_starts={1})
        self.run_open(w)
        self.assertEqual(w.starts, 2)
        self.assertEqual(len(w.dismissed), 1)
        text = "\n".join(w.said)
        self.assertIn("Goodhew.Analytics", text)
        self.assertIn("開き直しています", text)

    def test_normal_start_does_not_reopen(self):
        w = World(fail_starts=set())
        self.run_open(w)
        self.assertEqual((w.starts, len(w.dismissed)), (1, 0))

    def test_error_window_after_the_main_window_appeared(self):
        w = World(fail_starts={1}, late=True)
        self.run_open(w)
        self.assertEqual(w.starts, 2)

    def test_second_failure_stops_with_the_reason_and_does_not_loop(self):
        w = World(fail_starts={1, 2, 3})
        with self.assertRaises(CartoError) as cm:
            self.run_open(w)
        self.assertEqual(w.starts, 2)                          # 開き直しは1回だけ
        self.assertIn("Goodhew.Analytics", str(cm.exception))
        self.assertIn("開き直しても同じ", str(cm.exception))

    def test_already_open_is_used_as_is(self):
        w = World(fail_starts=set())
        w.window = True
        self.run_open(w)
        self.assertEqual(w.starts, 0)


class TestIsLaunchError(unittest.TestCase):
    def test_words(self):
        self.assertTrue(E.is_launch_error("Capture", MSG))
        self.assertFalse(E.is_launch_error("保存", "テストを保存しますか？"))


if __name__ == "__main__":
    unittest.main()
