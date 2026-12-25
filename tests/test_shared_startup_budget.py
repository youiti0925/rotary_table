# -*- coding: utf-8 -*-
"""起動時の共有との合わせは、時間の枠で切り上げ、窓を待たせない。残りは次の合わせで写し、失わない（2026-12-25 会社PC: 共有を入れ直した最初の起動で窓が約3分半出なかった）。"""
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from nd287_app import shared_sync as SS


class TestStartupBudget(unittest.TestCase):
    def setUp(self):
        t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, t, True)
        self.app, self.root = t / "app", t / "srv"
        (self.app / SS.MASTER_DIR).mkdir(parents=True)
        (self.root / SS.MASTER_DIR).mkdir(parents=True)
        (self.root / SS.HISTORY_DIR).mkdir(parents=True)
        for i in range(60):
            (self.root / SS.HISTORY_DIR / f"h{i}.txt").write_text("x" * 50)
        self.st = {"shared_root": str(self.root), "shared_enabled": True}
        orig = shutil.copy2

        def slow(a, b, *k, **kw):
            time.sleep(0.05)
            return orig(a, b, *k, **kw)
        p = mock.patch.object(shutil, "copy2", slow)
        p.start()
        self.addCleanup(p.stop)

    def test_budget_cuts_short_and_the_rest_is_copied_later(self):
        t0 = time.monotonic()
        rep = SS.sync(self.st, self.app, data=False, budget=0.6)
        self.assertLess(time.monotonic() - t0, 2.0)               # 60件×0.05秒=3秒かかるところを、枠で切り上げる
        self.assertTrue(rep.cut_short)
        self.assertTrue(rep.connected)
        n1 = len(list((self.app / SS.HISTORY_DIR).glob("*.txt")))
        self.assertGreater(n1, 0)
        self.assertLess(n1, 60)
        rep2 = SS.sync(self.st, self.app, data=False)               # 動いているあいだの合わせ（枠なし）
        self.assertFalse(rep2.cut_short)
        self.assertEqual(len(list((self.app / SS.HISTORY_DIR).glob("*.txt"))), 60)   # 残りも写り、失われない

    def test_no_budget_is_unchanged(self):
        rep = SS.sync(self.st, self.app, data=False)
        self.assertFalse(rep.cut_short)
        self.assertEqual(len(list((self.app / SS.HISTORY_DIR).glob("*.txt"))), 60)

    def test_masters_come_before_the_budget_applies(self):
        (self.root / SS.MASTER_DIR / "m.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        rep = SS.sync(self.st, self.app, data=False, budget=0.1)
        self.assertTrue((self.app / SS.MASTER_DIR / "m.csv").exists())     # マスタは枠に関係なく先に全部合わせる

    def test_data_and_backup_folders_also_respect_the_budget(self):
        data = self.app / "測定データ"   # 既定の相対の場所（絶対の場所は共有しない）
        data.mkdir()
        for i in range(60):
            (data / f"d{i}.bs").write_text("x" * 50)
        import os
        old = time.time() - 600
        for f in data.iterdir():
            os.utime(f, (old, old))                                # 保存している途中ではない
        st = dict(self.st, save_root="測定データ")
        t0 = time.monotonic()
        rep = SS.sync(st, self.app, data=True, budget=0.5)
        self.assertLess(time.monotonic() - t0, 2.5)
        self.assertTrue(rep.cut_short)
        sent = len(list((self.root / SS.DATA_DIR).glob("*.bs")))
        self.assertLess(sent, 60)
        SS.sync(st, self.app, data=True)
        self.assertEqual(len(list((self.root / SS.DATA_DIR).glob("*.bs"))), 60)


if __name__ == "__main__":
    unittest.main()
