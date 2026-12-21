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
            def expand(self_): pass
            def value(self_): return state["v"]
        cap._need = lambda *a, **k: Combo()
        cap._find = lambda *a, **k: Item()
        return cap

    def test_retry_until_selected(self):
        cap = self._cap(["Pendulum", "Linear"])
        cap.choose_sequence("positioning")
        self.assertEqual(len(cap.steps), 1)

    def test_fail_after_three(self):
        cap = self._cap(["Pendulum"] * 3)
        with self.assertRaises(R.CartoError):
            cap.choose_sequence("positioning")

    def test_unreadable_does_not_block(self):
        cap = self._cap(["???"])
        cap.choose_sequence("pendulum")
