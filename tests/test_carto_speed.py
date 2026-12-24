# -*- coding: utf-8 -*-
"""CARTO の画面操作の時短（2026-12-22）: 値が同じ欄は入れない・入力欄の部品の値で確かめる・固定待ちを状態待ちに・窓の記録の時刻。
本物の CARTO では未確認（入力欄の部品が見つかるか・値が読めるか）。見つからない・読めない時は従来どおり押して読み戻すことも確かめる。"""
import re
import unittest
from unittest import mock

from nd287_app import carto_run as R, carto_uia as U


class Field:
    control_type, name, auto_id, enabled, offscreen, hwnd = U.EDIT, "", "", True, False, 0

    def __init__(self, val, y=100, readable=True):
        self.val, self.y, self.readable = val, y, readable

    def rect(self): return 50, self.y, 150, self.y + 20
    def value(self):
        if not self.readable:
            raise U.UiaError("読めない")
        return self.val


class Label:
    control_type, auto_id, enabled, offscreen, hwnd = U.TEXT, "", True, False, 0

    def __init__(self, name, y=100): self.name, self.y = name, y
    def rect(self): return 0, self.y, 40, self.y + 20


class Win:
    def __init__(self, els): self.els = els
    def elements(self, visible=True): return list(self.els)
    def front(self): pass


class Clock:
    def __init__(self): self.t = 0.0
    def sleep(self, s): self.t += s


class TestPut(unittest.TestCase):
    def cap(self, els):
        clk = Clock()
        c = R.Capture(window=Win(els), sleep=clk.sleep)
        c.clk = clk
        return c

    def test_same_value_is_not_typed(self):
        c = self.cap([Label("公差"), Field("0.5")])
        said = []
        c.field_log = said.append
        with mock.patch.object(U, "type_at") as t:
            c._put("公差", "0.5", 100)
        t.assert_not_called()
        self.assertIn("入れません", said[0])

    def test_different_value_is_typed_with_field(self):
        f = Field("0.1")
        c = self.cap([Label("公差"), f])
        with mock.patch.object(U, "type_at") as t:
            c._put("公差", "0.5", 100)
        t.assert_called_once_with(100, 110, "0.5", field=f)

    def test_without_field_part_works_as_before(self):
        c = self.cap([Label("公差")])
        with mock.patch.object(U, "type_at") as t:
            c._put("公差", "0.5", 100)
        t.assert_called_once_with(100, 110, "0.5")

    def test_unreadable_field_falls_back_to_old_way(self):
        c = self.cap([Label("公差"), Field("x", readable=False)])
        with mock.patch.object(U, "type_at") as t:
            c._put("公差", "0.5", 100)
        t.assert_called_once_with(100, 110, "0.5")

    def test_empty_readback_is_retried_and_then_passes(self):
        """2026-12-24 オークマ: 読み戻しが空で止まった。待って入れ直し、2回目で入れば先へ進む。"""
        f = Field("1")
        c = self.cap([Label("最初のターゲット"), f])
        calls = []

        def type_at(x, y, t, field=None):
            calls.append(t)
            if len(calls) == 1:
                raise U.UiaError("読み戻し: 「」")
            f.val = t
        with mock.patch.object(U, "type_at", type_at):
            c._put("最初のターゲット", "0", 100)
        self.assertEqual(len(calls), 2)

    def test_value_already_in_field_after_empty_readback_passes(self):
        f = Field("1")
        c = self.cap([Label("最初のターゲット"), f])

        def type_at(x, y, t, field=None):
            f.val = t
            raise U.UiaError("読み戻し: 「」")      # コピーは空だったが、欄には入っている
        with mock.patch.object(U, "type_at", type_at):
            c._put("最初のターゲット", "0", 100)

    def test_never_matching_still_stops(self):
        c = self.cap([Label("公差")])
        with mock.patch.object(U, "type_at", side_effect=U.UiaError("x")), self.assertRaises(U.UiaError):
            c._put("公差", "0.5", 100)

    def _unsaved(self, state, enabled=True):
        import types
        c = self.cap([])
        c.status = lambda: {"state": state}
        c._find = lambda auto_id=None, **k: types.SimpleNamespace(enabled=enabled) if auto_id == "DataCaptureView_SaveButton" else None
        c.saved = []
        c.save = c.saved.append
        return c

    def test_unsaved_finished_test_is_saved_before_going_on(self):
        """2026-12-24 オークマ: 保存の名前が入らず完了した61点が未保存のまま残り、次の「シーケンスの種類」が操作できず止まった。"""
        c = self._unsaved("テストを完了しました")
        self.assertTrue(c.keep_stopped_data())
        self.assertTrue(c.saved[0].startswith("未保存_"))
        c = self._unsaved("テストを停止しました")
        self.assertTrue(c.keep_stopped_data())
        self.assertTrue(c.saved[0].startswith("途中停止_"))

    def test_nothing_to_save_does_nothing(self):
        c = self._unsaved("テストを完了しました", enabled=False)
        self.assertFalse(c.keep_stopped_data())
        c = self._unsaved("オーバーランを待っています")
        self.assertFalse(c.keep_stopped_data())
        self.assertEqual(c.saved, [])

    def test_title_box_uses_the_same_checked_typing(self):
        """保存の名前の欄も、入ったか確かめられなければ入れ直し、確かめられなければ止まる。"""
        f = Field("")
        c = self.cap([f])
        n = []

        def type_at(x, y, t, field=None):
            n.append(t)
            if len(n) < 3:
                raise U.UiaError("読み戻し: 「」")
            f.val = t
        with mock.patch.object(U, "type_at", type_at):
            c._type(100, 110, "RBS-250_261398_セミクロ_ホイール", f, "テストタイトル")
        self.assertEqual(len(n), 3)

    def test_field_at_picks_smallest_edit_containing_point(self):
        small, big = Field("a"), Field("b")
        big.rect = lambda: (0, 0, 500, 500)
        self.assertIs(U.field_at([big, small], 100, 110), small)
        self.assertIsNone(U.field_at([small], 400, 400))


class TestTypeAtReadBack(unittest.TestCase):
    def run_type(self, field):
        calls = []
        with mock.patch.object(U, "click_at"), mock.patch.object(U, "_key"), mock.patch.object(U, "_set_clipboard"), \
                mock.patch.object(U.time, "sleep"), mock.patch.object(U, "read_at", lambda x, y: calls.append("read_at") or "0.5"):
            U.type_at(1, 2, "0.5", field=field)
        return calls

    def test_field_value_replaces_click_and_copy(self):
        self.assertEqual(self.run_type(Field("0.50")), [])

    def test_no_field_reads_back_by_copy(self):
        self.assertEqual(self.run_type(None), ["read_at"])

    def test_field_with_other_value_still_checked_by_copy(self):
        self.assertEqual(self.run_type(Field("9")), ["read_at"])


class TestSettle(unittest.TestCase):
    def test_returns_early_when_ready_and_never_longer_than_old_wait(self):
        clk = Clock()
        c = R.Capture(window=Win([]), sleep=clk.sleep)
        self.assertTrue(c._settle(lambda: True, 3.0, first=0.5))
        self.assertAlmostEqual(clk.t, 0.5)
        clk.t = 0
        self.assertFalse(c._settle(lambda: False, 3.0, first=0.5, tick=0.25))
        self.assertAlmostEqual(clk.t, 3.0)

    def test_step_waits_only_until_marker_shows(self):
        clk = Clock()
        shown = {"n": 0}

        class Btn:
            enabled = True
            def click(self): pass

        class W(Win):
            def elements(s, visible=True):
                shown["n"] += 1
                return [] if shown["n"] < 4 else [type("E", (), {"auto_id": "DataCaptureView_StartButton", "name": "", "control_type": U.BUTTON,
                                                                  "enabled": True, "offscreen": False})()]
        c = R.Capture(window=W([]), sleep=clk.sleep)
        c._need = lambda **k: Btn()
        c.step("データ取得")
        self.assertLess(clk.t, 1.5)
        self.assertGreaterEqual(clk.t, 0.5)


class TestStampedLog(unittest.TestCase):
    def test_log_lines_start_with_time(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets
        from nd287_app import carto_dialog as D
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        lines = []
        fake = type("F", (), {"log": type("L", (), {"appendPlainText": lambda s, t: lines.append(t)})()})()
        D.CartoRunDialog._log_stamped(fake, "測っています")
        self.assertRegex(lines[0], r"^\d\d:\d\d:\d\d 測っています$")


if __name__ == "__main__":
    unittest.main()
