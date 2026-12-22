"""CARTO の操作の手順のうち、画面が無くても確かめられる所（条件と失敗の見分け）。"""
import unittest

from nd287_app import carto_run as R


class TestConditions(unittest.TestCase):
    def test_tolerance_and_targets(self):
        w = R.wheel(2.5)
        self.assertEqual((w.targets, w.tolerance, w.overrun), (145, 0.5, 4.0))
        self.assertEqual(R.wheel(120).tolerance, 0.5)
        o = R.worm(2.5, 10)
        self.assertEqual((o.targets, o.tolerance), (11, 0.05))
        r = R.repeat()
        self.assertEqual((r.targets, r.last, r.runs, r.sequence), (4, 270.0, 7, "pendulum"))
        one = R.repeat(points=1)
        self.assertEqual((one.targets, one.first, one.last, one.tolerance), (1, 0.0, 0.0, 0.5))


class TestErrors(unittest.TestCase):
    def test_messages_seen_on_the_machine(self):
        cases = [
            (dict(message="テストに失敗しました: Data loss"), "data_loss"),
            (dict(message="テストに失敗しました: XR20-W が検出されました"), "xr20"),
            (dict(xr20="切断"), "xr20"),
            (dict(laser="光線遮断"), "laser"),
            (dict(state="テストに失敗しました"), "failed"),
        ]
        for status, kind in cases:
            self.assertEqual(R.classify(**status)[0], kind, status)

    def test_normal_screen_is_not_an_error(self):
        self.assertIsNone(R.classify(state="オーバーランを待っています", xr20="Ok", laser="OK"))
        self.assertIsNone(R.classify(state="テストを完了しました", xr20="Ok", laser="OK"))


class TestReference(unittest.TestCase):
    def test_reference_is_taken_when_screen_says_not_done(self):
        """2026-12-16: 開始すると「リファレンス」の小窓で止まった。画面の表示を読んで自分で取る。"""
        pressed = []
        states = [("リファレンス未実施", "OK"), ("リファレンス未実施", "光線遮断"), ("Ok", "光線遮断"), ("Ok", "OK")]

        class Button:
            def invoke(self):
                pressed.append(True)

        class Cap(R.Capture):
            def status(self):
                x, l = states.pop(0) if len(states) > 1 else states[0]
                return {"message": "", "state": "", "xr20": x, "laser": l}

            def _find(self, auto_id=None, *a, **k):
                return Button() if auto_id == "DatumPromptView_Datum" else None

        c = Cap(window=object(), sleep=lambda s: None)
        self.assertTrue(c.reference())
        self.assertEqual(len(pressed), 1)
        self.assertFalse(c.reference())


if __name__ == "__main__":
    unittest.main()


class TestChooseSequence(unittest.TestCase):
    def _cap(self, values):
        cap = R.Capture.__new__(R.Capture)
        cap.sleep = lambda s: None
        cap.steps = []
        cap.step = cap.steps.append
        it = iter(values)
        state = {"v": None}

        class Item:
            def click(self_):
                state["v"] = next(it)

        class Combo:
            enabled = True
            def expand(self_): pass
            def value(self_): return state["v"]
        cap._need = lambda *a, **k: Combo()
        cap._find = lambda *a, **k: Item()
        return cap

    def test_retry_until_selected(self):
        cap = self._cap(["Pendulum", "Linear"])
        cap.choose_sequence("positioning")

    def test_fail_after_three(self):
        cap = self._cap(["Pendulum"] * 3)
        with self.assertRaises(R.CartoError):
            cap.choose_sequence("positioning")

    def test_unreadable_passes(self):
        cap = self._cap(["???"] * 3)               # 読めない時は止めない（2026-12-21 画面は合っているのに読み戻せず止まった）。逆の種類と読めた時だけ止める
        cap.choose_sequence("pendulum")


class TestAlignJogIds(unittest.TestCase):
    """CARTO のジョグ部品は自動IDで探す（名前は空。CW と CCW を取り違えない）。"""

    def make(self, ids):
        from nd287_app import carto_run as R

        class E:
            def __init__(self, auto_id, name="", kind=50000):
                self.auto_id, self.name, self.control_type = auto_id, name, kind
                self.clicked = 0

            def rect(self): return (0, 0, 10, 10)
            def click(self): self.clicked += 1

        els = [E(i, "0.00002°" if i.endswith("Reading") else "", 50020 if i.endswith("Reading") else 50000) for i in ids]

        class W:
            def elements(self): return els

        cap = R.Capture.__new__(R.Capture)
        cap.w = W()
        cap.step = lambda *a, **k: None
        cap.sleep = lambda s: None
        return cap, {e.auto_id: e for e in els}

    IDS = ["XR20AlignmentView_JogLargeCWButton", "XR20AlignmentView_JogLargeCCWButton",
           "XR20AlignmentView_JogSmallCWButton", "XR20AlignmentView_JogSmallCCWButton",
           "XR20AlignmentView_FlipButton", "XR20StatusView_Reading"]

    def test_finds_by_auto_id_and_directions(self):
        cap, by = self.make(self.IDS)
        jog = cap.align_jog()
        self.assertIsNotNone(jog)
        self.assertIs(jog.plus, by["XR20AlignmentView_JogLargeCWButton"])
        self.assertIs(jog.minus, by["XR20AlignmentView_JogLargeCCWButton"])     # CCW はマイナス（CW に取り違えない）
        self.assertEqual(jog.read(), 0.00002)
        jog.tap(1); jog.tap(-1)
        self.assertEqual((by["XR20AlignmentView_JogSmallCWButton"].clicked, by["XR20AlignmentView_JogSmallCCWButton"].clicked), (1, 1))

    def test_missing_part_gives_none(self):
        cap, _ = self.make([i for i in self.IDS if "LargeCCW" not in i])
        self.assertIsNone(cap.align_jog())


class TestSequenceRecheck(unittest.TestCase):
    def test_set_targets_stops_when_sequence_is_still_the_old_one(self):
        from nd287_app import carto_run as R
        cap = R.Capture.__new__(R.Capture)
        for n in ("keep_stopped_data", "step", "tab", "choose_sequence", "_put"):
            setattr(cap, n, lambda *a, **k: None)

        class Box:
            def __init__(self, v): self.v = v
            def rect(self): return (0, 0, 10, 10)
            def value(self): return self.v
        cap._need = lambda name=None, **k: Box("5" if "Runs" in str(name) else "3")
        cap.sequence_now = lambda: "pendulum"          # 前回の再現のまま
        c = R.Conditions(-40, 40, 5, runs=1, sequence="positioning")
        c = R.Conditions(0.0, 80.0, 10.0, runs=int(5), sequence="positioning")
        cap._need = lambda name=None, **k: Box(str(c.targets) if "PerRun" in str(name) else str(c.runs))
        with self.assertRaises(R.CartoError) as cm:
            cap.set_targets(c)
        self.assertIn("位置決め", str(cm.exception))
        cap.sequence_now = lambda: None                 # 読めないときは止めない（2026-12-21 画面は合っているのに読めず止まった）
        cap.set_targets(c)
        cap.sequence_now = lambda: "positioning"
        cap.set_targets(c)                              # 合っていれば通る


class TestPopupAndHome(unittest.TestCase):
    def make(self, els):
        from nd287_app import carto_run as R
        class W:
            def __init__(self): self.els = els
            def elements(self, visible=True): return self.els
            def front(self): pass
        cap = R.Capture.__new__(R.Capture)
        cap.w = W()
        cap.sleep = lambda s: None
        cap.popup_log = None
        return cap

    def el(self, auto_id="", name="", kind=50000):
        class E:
            invoked = 0
            def invoke(s): s.invoked += 1
            def click(s): s.invoked += 1
            enabled = True
        e = E()
        e.auto_id, e.name, e.control_type = auto_id, name, kind
        e.rect = lambda: (0, 0, 1, 1)
        return e

    def test_feed_popup_is_closed_with_ok(self):
        ok = self.el("", "OK")
        no = self.el("", "キャンセル")
        msgs = []
        cap = self.make([self.el("", "プログラムされた送り速度の変更", 50020), no, ok])
        cap.popup_log = msgs.append
        cap.status()
        self.assertEqual((ok.invoked, no.invoked), (1, 0))
        self.assertTrue(msgs and "閉じました" in msgs[0])

    def test_feed_notice_without_ok_is_never_answered(self):
        """2026-12-22 再現性: OK の無い「プログラムされた送り速度」の表示で「閉じる」「はい」を押し、テストを止めた。"""
        others = [self.el("", n) for n in ("閉じる", "はい", "Yes", "続行", "キャンセル")]
        msgs = []
        cap = self.make([self.el("", "プログラムされた送り速度の変更", 50020)] + others)
        cap.popup_log = msgs.append
        cap.status()
        cap.status()
        self.assertEqual([e.invoked for e in others], [0] * 5)
        self.assertEqual(len(msgs), 1)                       # 同じ表示は1回だけ言う

    def test_no_popup_nothing_pressed(self):
        ok = self.el("", "OK")
        cap = self.make([ok])
        cap.status()
        self.assertEqual(ok.invoked, 0)

    def test_recover_home_stops_with_reason_when_not_startable(self):
        cap = self.make([self.el("DataCaptureView_TestStateLabel", "テストが失敗しました", 50020),
                         self.el("messageBoxText", "光線遮断", 50020)])
        with self.assertRaises(R.CartoError) as cm:
            cap.recover_home()
        self.assertIn("光線遮断", str(cm.exception))

    def test_recover_home_ok_when_start_button_there(self):
        cap = self.make([self.el("DataCaptureView_StartButton", "開始")])
        cap.recover_home()


class TestJogTapDirection(unittest.TestCase):
    def test_tap_minus_clicks_ccw_even_when_small_buttons_exist(self):
        clicked = []

        class B:
            def __init__(self, n):
                self.n = n

            def click(self):
                clicked.append(self.n)
        j = R.CaptureJog.__new__(R.CaptureJog)
        j.plus, j.minus, j.small_plus, j.small_minus = B("cw"), B("ccw"), B("scw"), B("sccw")
        j.tap(-1)
        j.tap(1)
        self.assertEqual(clicked, ["sccw", "scw"])


class TestJogCounterIsReadLive(unittest.TestCase):
    def test_read_uses_current_name_not_the_snapshot(self):
        class Counter:
            name = "358.58°"                      # 探した時の写し（変わらない）

            def __init__(self):
                self.now = "358.58°"

            def current_name(self):
                return self.now
        j = R.CaptureJog.__new__(R.CaptureJog)
        j.counter = Counter()
        self.assertAlmostEqual(j.read(), 358.58)
        j.counter.now = "392.70°"
        self.assertAlmostEqual(j.read(), 392.70)


class TestDumpParts(unittest.TestCase):
    def test_writes_all_parts_and_never_raises(self):
        import os, tempfile

        class E:
            control_type, auto_id, name = 50004, "SignalBar", "75"
            def rect(self): return (1, 2, 3, 4)

        class W:
            def elements(self, visible=True): return [E()]
        cap = R.Capture.__new__(R.Capture)
        cap.w = W()
        p = os.path.join(tempfile.mkdtemp(), "x.txt")
        self.assertTrue(cap.dump_parts(p))
        self.assertIn("SignalBar", open(p, encoding="utf-8").read())
        cap.w = None
        self.assertFalse(cap.dump_parts(p))
