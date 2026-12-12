# -*- coding: utf-8 -*-
"""今回なにを測るか（1か所の入れ物）の試験。"""
import unittest
from nd287_app.measure_now import MeasureNow


class TestMeasureNow(unittest.TestCase):
    def test_model_change_clears_everything_else(self):
        n = MeasureNow()
        n.set_model("TWA-200")
        n.set(tilt=False, what="division", unit="29", cond_once="TWA-200", kind=(False, "セミ・モーター"))
        k = n.kind
        n.set_model("RTV-324,AA")
        self.assertIsNone(n.tilt)
        self.assertIsNone(n.what)
        self.assertEqual(n.unit, "")
        self.assertEqual(n.cond_once, "")
        self.assertEqual(n.kind, {False: "", True: ""})
        self.assertIs(n.kind, k)                       # 主画面と同じ dict のまま

    def test_listeners_get_changed_names(self):
        n = MeasureNow()
        got = []
        n.listeners.append(got.append)
        n.set(tilt=True)
        n.set(tilt=True)                               # 変わらなければ知らせない
        n.set_model("X")
        self.assertEqual(got, [frozenset({"tilt"}), frozenset({"model", "reset"})])

    def test_unknown_field_is_error(self):
        with self.assertRaises(KeyError):
            MeasureNow().set(nothing=1)


if __name__ == "__main__":
    unittest.main()
