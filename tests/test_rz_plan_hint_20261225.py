# -*- coding: utf-8 -*-
"""「つづけて測ります」の頁（登録の無い型式）: 「次へ」が灰色の時に、何を押せば進めるかが、赤い帯の中に書いてある（2026-12-25）。"""
import re
import unittest
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "nd287_app" / "easy_renzoku.py").read_text(encoding="utf-8")


class TestHint(unittest.TestCase):
    def test_band_names_the_buttons_that_unlock_next(self):
        self.assertIn("「次へ」を押せるようにするには", SRC)
        self.assertIn("「続けず1回だけ」を押してください", SRC)
        i = SRC.index("「次へ」を押せるようにするには")
        self.assertIn("band.setText", SRC[i - 200:i + 600])


if __name__ == "__main__":
    unittest.main()
