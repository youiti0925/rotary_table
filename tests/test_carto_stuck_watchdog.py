"""CARTO の画面操作が同じ所で止まり続けたら、窓に「どこで」を出す（2026-12-22 回転フルクロの条件入れで3分以上、何も出ずに止まった）。"""
import unittest
from unittest import mock

from nd287_app import carto_run
from nd287_app import carto_uia as U


class FakeDialog:
    STUCK_AFTER = 45.0
    STUCK_AGAIN = 60.0

    def __init__(self):
        self.lines = []

        class S:
            def emit(s, t):
                self.lines.append(t)
        self.said = S()


class Alive:
    def __init__(self, n):
        self.n = n

    def is_alive(self):
        self.n -= 1
        return self.n >= 0


class TestWatchdog(unittest.TestCase):
    def test_says_where_after_45_seconds_and_again_after_60(self):
        from nd287_app.carto_dialog import CartoRunDialog
        t = [1000.0]
        carto_run.WHERE.update(text="「最後のターゲット」の欄に 360 を入れる", since=1000.0)
        d = FakeDialog()
        CartoRunDialog._watchdog(d, Alive(40), sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0])
        self.assertEqual(len(d.lines), 3)       # 45・105・165 秒あたり（200 秒ぶん）
        self.assertIn("最後のターゲット", d.lines[0])
        self.assertIn("窓", d.lines[0])

    def test_silent_when_progress_moves(self):
        from nd287_app.carto_dialog import CartoRunDialog
        t = [1000.0]
        d = FakeDialog()

        def sleep(s):
            t[0] += s
            carto_run.WHERE.update(text="進んでいる", since=t[0])
        CartoRunDialog._watchdog(d, Alive(60), sleep=sleep, clock=lambda: t[0])
        self.assertEqual(d.lines, [])

    def test_set_targets_marks_each_field(self):
        seen = []
        orig = carto_run.mark
        carto_run.mark = lambda x: seen.append(x)
        try:
            class W:
                def front(self): pass
            c = carto_run.Capture(window=W(), sleep=lambda s: None)
            c._need = lambda *a, **k: (_ for _ in ()).throw(carto_run.CartoError("screen", "x"))
            with self.assertRaises(carto_run.CartoError):
                c.step("データ設定")
        finally:
            carto_run.mark = orig
        self.assertIn("データ設定", seen[0])


class TestSequenceComboDisabled(unittest.TestCase):
    """シーケンス欄が無効（0x80040200）のとき、分かる文で止まる。前のテストが残っていれば退避してから開く。"""

    def _cap(self, enabled_seq, expand_error=None):
        from nd287_app import carto_uia as U

        class Combo:
            def __init__(self):
                self.opened = 0

            @property
            def enabled(self):
                return enabled_seq.pop(0) if len(enabled_seq) > 1 else enabled_seq[0]

            def expand(self):
                if expand_error:
                    raise U.UiaError("画面の操作に失敗しました（3 / 0x80040200）")
                self.opened += 1

        class W:
            def front(self): pass
        c = carto_run.Capture(window=W(), sleep=lambda s: None)
        combo = Combo()
        c._need = lambda *a, **k: combo
        c._saved = []
        c.keep_stopped_data = lambda: c._saved.append(1)
        return c, combo

    def test_disabled_after_saving_gives_clear_message(self):
        c, combo = self._cap([False, False])
        with self.assertRaises(carto_run.CartoError) as cm:
            c.choose_sequence("positioning")
        self.assertIn("操作できません", str(cm.exception))
        self.assertEqual(c._saved, [1])

    def test_expand_failure_is_explained(self):
        c, combo = self._cap([True], expand_error=True)
        with self.assertRaises(carto_run.CartoError) as cm:
            c.choose_sequence("positioning")
        self.assertIn("開けません", str(cm.exception))


class TestMachineTail(unittest.TestCase):
    def test_typed_suffix_is_kept_and_rotary_full_is_cry(self):
        from nd287_app.carto_dialog import with_tail
        self.assertEqual(with_tail("266493CRY", "C"), "266493CRY")
        self.assertEqual(with_tail("266493", "CRY"), "266493CRY")
        self.assertEqual(with_tail("266493", ""), "266493")
        from nd287_app import serial_suffix as S
        self.assertEqual(S.suffix("normal", False, ["close", "rotary_set"]), "CRY")


class PanelClient:
    def __init__(self, g12=155, sbk=False, moving=True, run="リセット"):
        self.g12, self.sbk, self.moving, self.run, self.n = g12, sbk, moving, run, 0

    def call(self, cmd, args=None):
        if cmd == "run_flags":
            return {"sbk": self.sbk, "dry": False, "mlk": False, "skip": False}
        if cmd == "pmc_read":
            return {"bytes": [0, 0, 0, 0, 0, self.g12]} if args["start"] == 7 else {"bytes": [0]}
        if cmd == "status":
            self.n += self.moving
            return {"blk": self.n, "text": {"run": self.run, "motion": "移動中"}}
        raise AssertionError(cmd)


class TestPreflight(unittest.TestCase):
    """CARTO を進める前に送り 0%・シングルブロックを読む。起動のあとは進んだかを見る（2026-12-22 回転フルクロ）。"""

    def check(self, word, **kw):
        from nd287_app.carto_dialog import preflight
        ok, why = preflight(PanelClient(**kw))
        self.assertFalse(ok)
        self.assertIn(word, why)

    def test_stops_with_what_to_fix(self):
        self.check("オーバーライド", g12=0xFF)
        self.check("シングルブロック", sbk=True)
        self.check("運転中", run="運転中")

    def test_ready_machine_passes_even_if_interlock_bits_are_unused(self):
        from nd287_app.carto_dialog import preflight
        self.assertEqual(preflight(PanelClient()), (True, ""))      # G8 が 0 でも、割り当ての違う機械を止めない

    def moving(self, client):
        from nd287_app.carto_dialog import verify_moving
        t = [0.0]
        return verify_moving(client, sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0])

    def test_started_but_not_advancing_is_reported(self):
        ok, why = self.moving(PanelClient(g12=0xFF, moving=False, run="運転中"))
        self.assertFalse(ok)
        self.assertIn("オーバーライド", why)
        self.assertTrue(self.moving(PanelClient(run="運転中"))[0])


class LeftoverCarto:
    """CARTO の模擬: 前に止めたテストが実行中のまま。実行中は条件の欄（シーケンス）が無効。"""

    def __init__(self, stoppable=True):
        self.running, self.unsaved, self.stoppable = True, False, stoppable
        self.typed, self.log = {}, []

    def front(self): pass
    def release(self): pass

    def elements(self, visible=True):
        w = self

        class E:
            hwnd = 0

            def __init__(s, auto_id="", name="", kind=None, enabled=True, act=None, val=""):
                s.auto_id, s.name, s.control_type, s.enabled, s.act, s.val = auto_id, name, kind, enabled, act, val

            def rect(s): return 0, 0, 10, 10
            def value(s): return s.val
            def current_name(s): return s.name

            def click(s):
                w.log.append(s.auto_id or s.name)
                if s.act:
                    s.act()
            invoke = click

            def expand(s):
                if not s.enabled:
                    raise U.UiaError("画面の操作に失敗しました（3 / 0x80040200）")

        def stop():
            if w.stoppable:
                w.running, w.unsaved = False, True

        def saved():
            w.unsaved = False
        state = "オーバーランを待っています" if w.running else ("テストを停止しました" if w.unsaved else "")
        free = not w.running and not w.unsaved
        return ([E(n, n) for n in ("データ設定", "データ取得", "アライメント")]
                + [E("TestLayoutView_TargetsTreeNode"), E("TestLayoutView_InstrumentsTreeNode"),
                   E("DataCaptureView_TestStateLabel", state),
                   E("DataCaptureView_AbortButton", enabled=w.running, act=stop),
                   E("DataCaptureView_StartButton", enabled=free),
                   E("DataCaptureView_SaveButton", enabled=w.unsaved),
                   E("OK", "OK", U.BUTTON, act=saved),
                   E("TestTargetsView_TargetSequenceKindComboBox", enabled=free),
                   E("TestTargetsView_NumberOfRunsTextBox", val="1"), E("TestTargetsView_TargetsPerRunTextBox", val="37")]
                + [E("", n, U.TEXT) for n in ("最初のターゲット", "最後のターゲット", "間隔", "実行回数", "オーバーラン", "公差", "自動",
                                              "安定時間", "機械オペレータ")]
                + ([E("", "テストタイトル", U.TEXT)] if w.unsaved else [])
                + [E("", n, U.LISTITEM) for n in carto_run.SEQUENCE_ITEM.values()])


class TestLeftoverTest(unittest.TestCase):
    """前に止めたテストが実行中のまま残っていても、終わらせて保存してから条件を入れる（2026-12-22 35号機 回転フルクロ）。"""

    def run_flow(self, w):
        from nd287_app import carto_flow
        cap = carto_run.Capture(window=w, sleep=lambda s: None)
        cap.start = lambda timeout=180: w.log.append("START")
        cap.save = (lambda title, orig=cap.save: (w.log.append("SAVE " + title), orig(title)) if w.unsaved else w.log.append("SAVE " + title))
        said = []
        with mock.patch.object(U, "type_at", lambda x, y, t: w.log.append("TYPE " + t)), \
                mock.patch.object(carto_flow, "_measure", lambda *a, **k: "end"):
            saved = carto_flow.run_all(cap, None, [carto_run.wheel(10)], ["RTT-457_266493CRY_ホイール"], say=said.append)
        return saved, said

    def test_before_fix_conditions_cannot_be_entered(self):
        w = LeftoverCarto()
        with mock.patch.object(U, "type_at", lambda *a: None), self.assertRaises(carto_run.CartoError):
            carto_run.Capture(window=w, sleep=lambda s: None).set_targets(carto_run.wheel(10))

    def test_ends_saves_then_enters_conditions(self):
        w = LeftoverCarto()
        saved, said = self.run_flow(w)
        self.assertEqual(saved, ["RTT-457_266493CRY_ホイール"])
        kept = next(i for i, x in enumerate(w.log) if x.startswith("SAVE 途中停止_"))
        self.assertLess(w.log.index("DataCaptureView_AbortButton"), kept)
        self.assertLess(kept, w.log.index("TYPE 360"))
        self.assertTrue(any("終わらせました" in t for t in said))

    def test_says_so_when_it_cannot_be_ended(self):
        with self.assertRaises(carto_run.CartoError) as cm:
            self.run_flow(LeftoverCarto(stoppable=False))
        self.assertIn("終わらせられません", str(cm.exception))

    def test_failure_while_preparing_does_not_leave_a_test_running(self):
        from nd287_app import carto_flow
        cap = mock.Mock()
        cap.start.side_effect = carto_run.CartoError("timeout", "x")
        with self.assertRaises(carto_run.CartoError):
            carto_flow.run_all(cap, None, [carto_run.wheel(10)], ["a"])
        cap.abort.assert_called_once()

    def test_mark_is_cleared_after_each_operation(self):
        carto_run.WHERE.update(text="", since=0.0)
        carto_run.Capture(window=LeftoverCarto(), sleep=lambda s: None).step("アライメント")
        self.assertEqual(carto_run.WHERE["text"], "")               # このあとの長い待ち（ジョグ・測定中）で誤って知らせない


if __name__ == "__main__":
    unittest.main()
