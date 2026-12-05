# -*- coding: utf-8 -*-
"""型式の標準（伝票番号の無い在庫品。2026-12-05 利用者が決定）。"""
import datetime
import tempfile
import unittest
from pathlib import Path

from nd287_app import model_standard as M


class TestModelStandard(unittest.TestCase):
    def setUp(self):
        self.p = Path(tempfile.mkdtemp()) / "型式の標準.csv"

    def g(self, model="TWA-160", seiban="50010001"):
        return {"model": model, "files": {"回転": f"/x/R{seiban}.prm"}, "seiban": seiban}

    def test_looks_like_model(self):
        self.assertTrue(M.looks_like_model("TWA-160"))
        self.assertTrue(M.looks_like_model("ｔｗａ１６０"))
        self.assertFalse(M.looks_like_model("50014861"))
        self.assertFalse(M.looks_like_model("５００１４８６１"))

    def test_register_lookup_replace(self):
        self.assertIsNone(M.lookup("TWA-160", self.p))
        M.register(self.g(), path=self.p, today=datetime.date(2026, 12, 5))
        r = M.lookup("twa160", self.p)
        self.assertEqual((r["型式"], r["回転のファイル"], r["もとの伝票"]), ("TWA-160", "/x/R50010001.prm", "50010001"))
        self.assertEqual(M.label(r), "TWA-160 の標準（2026-12-05 に登録・もとの伝票 50010001）")
        self.assertIsNotNone(M.lookup("TWA-160,AA", self.p))           # カンマの前が同じ
        self.assertIsNone(M.lookup("TWA", self.p))                     # 一部だけでは使わない
        M.register(self.g(seiban="50010002"), path=self.p)              # 同じ型式は置き換える
        self.assertEqual(len(M.load(self.p)), 1)
        self.assertEqual(M.lookup("TWA-160", self.p)["もとの伝票"], "50010002")
        self.assertTrue(M.remove("TWA-160", self.p))
        self.assertIsNone(M.lookup("TWA-160", self.p))

    def test_custom_and_db_sources(self):
        g = {"model": "TWA-160", "source": "特注パラ", "item": {"path": "G:/a.xls", "sheet_name": "S1"}, "files": {}}
        r = M.register(g, path=self.p)
        self.assertEqual((r["出どころ"], r["特注の場所"], r["特注のシート"]), ("特注パラ", "G:/a.xls", "S1"))
        g = {"model": "TWA-200", "source": "登録(DB)", "item": {"db_id": "abc"}, "files": {}}
        self.assertEqual(M.register(g, path=self.p)["登録の番号"], "abc")
        self.assertEqual(len(M.load(self.p)), 2)


if __name__ == "__main__":
    unittest.main()
