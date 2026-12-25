# -*- coding: utf-8 -*-
import tempfile
import unittest
from pathlib import Path

from nd287_app import search_wait as W


class TestSearchWait(unittest.TestCase):
    def test_no_basis_shows_elapsed_only(self):
        t = W.build_text("探している場所: X", 0, 0, 3, None)
        self.assertTrue(t.startswith("検索中なのでお待ちください"))
        self.assertIn("経過 3秒", t)
        self.assertNotIn("あと", t)
        self.assertNotIn("前回", t)

    def test_eta_from_progress(self):
        t = W.build_text("読んでいます", 100, 400, 10, None)
        self.assertIn("100 / 400 件目", t)
        self.assertIn("あと約30秒", t)

    def test_few_done_no_eta(self):
        self.assertNotIn("あと", W.build_text("x", 5, 400, 10, None))

    def test_eta_from_last_run(self):
        t = W.build_text("x", 0, 0, 4, 20)
        self.assertIn("あと約16秒", t)
        self.assertIn("前回は約20秒", t)

    def test_over_last(self):
        t = W.build_text("x", 0, 0, 30, 20)
        self.assertIn("もう少しかかっています", t)
        self.assertNotIn("あと約", t)

    def test_store_roundtrip(self):
        orig = W._store_path
        with tempfile.TemporaryDirectory() as d:
            W._store_path = lambda: Path(d) / "s.json"
            try:
                self.assertIsNone(W.load_last("k"))
                W.save_last("k", 12.34)
                self.assertEqual(W.load_last("k"), 12.3)
            finally:
                W._store_path = orig


if __name__ == "__main__":
    unittest.main()
