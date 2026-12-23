# -*- coding: utf-8 -*-
"""設定の保存が同時に起きても落ちない（2026-12-23 test_slots_whole が全試験の並列実行で1回だけ
FileNotFoundError: settings.json.tmp で落ちた。保存の別名が固定で、同時の保存が互いの別名を置き換えていた）。"""
import json
import tempfile
import threading
import unittest
from pathlib import Path

from nd287_app import settings as S


class TestSaveRace(unittest.TestCase):
    def test_many_threads_save_at_once(self):
        tmp = Path(tempfile.mkdtemp()) / "settings.json"
        errors = []

        def work(n):
            try:
                for i in range(40):
                    S.save_settings({"a": n, "i": i}, path=tmp)
            except Exception as e:
                errors.append(e)
        ts = [threading.Thread(target=work, args=(n,)) for n in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(errors, [])
        self.assertIn("a", json.loads(tmp.read_text(encoding="utf-8")))
        self.assertEqual([p.name for p in tmp.parent.iterdir() if p.name.endswith(".tmp")], [])      # 別名は残らない


if __name__ == "__main__":
    unittest.main()
