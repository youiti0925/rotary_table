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


if __name__ == "__main__":
    unittest.main()
