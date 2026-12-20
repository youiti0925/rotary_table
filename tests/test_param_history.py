# -*- coding: utf-8 -*-
"""param_history（書く前の控え＋測定成功のパラメータの一覧・検索）。偽物の機械。実機にはつながない。"""
import copy
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nd287_app import focas_backup as B       # noqa: E402
from nd287_app import param_history as H      # noqa: E402
from nd287_app.settings import DEFAULTS       # noqa: E402
from fake_client import DirectClient          # noqa: E402


class T(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.bk, self.hist = self.tmp / "機械バックアップ", self.tmp / "パラメータ履歴"
        self.settings = copy.deepcopy(DEFAULTS)
        self.settings["focas_backup_dir"] = str(self.bk)

    def tearDown(self):
        self._tmp.cleanup()

    def snap(self, **meta):
        meta = {"serial": "A123", "model": "RTT-457", "seiban": "50014861", "unit": "23号機", "axis": "傾斜",
                "kind": "セミクロ", "judge": "合格", **meta}
        return H.snapshot_success(self.settings, meta, factory=lambda st: DirectClient(),
                                  hosts=["127.0.0.1"], port_open=lambda *a, **k: True, root=self.hist)

    def entries(self):
        return H.list_entries(self.settings, hist_root=self.hist, bk_root=self.bk)

    def test_success_snapshot_and_list(self):
        f = self.snap()
        self.assertTrue((f / H.PARAM_FILE).is_file())
        es = self.entries()
        self.assertEqual(len(es), 1)
        e = es[0]
        self.assertEqual((e["kind"], e["serial"], e["seiban"], e["has_params"]), (H.K_SUCCESS, "A123", "50014861", True))
        self.assertEqual(e["info"]["params"], "full")

    def test_backup_listed_with_success(self):
        c = DirectClient().connect()
        B.take_backup(c, self.bk, self.settings, purpose="書込前", unit="23号機", host="127.0.0.1", port=8193)
        self.snap()
        kinds = sorted(e["kind"] for e in self.entries())
        self.assertEqual(kinds, sorted([H.K_BEFORE, H.K_SUCCESS]))
        self.assertEqual(len(H.search(self.entries(), "書く前")), 1)

    def test_no_machine_still_recorded(self):
        f = H.snapshot_success(self.settings, {"serial": "B9"}, hosts=["10.0.0.9"],
                               port_open=lambda *a, **k: False, root=self.hist)
        e = self.entries()[0]
        self.assertFalse(e["has_params"])
        self.assertIn("つながっていなかった", e["note"])
        self.assertTrue((f / H.INFO).is_file())

    def test_search_words_and_param_number(self):
        self.snap()
        self.snap(serial="Z999", seiban="50000001")
        es = self.entries()
        self.assertEqual(len(H.search(es, "a123")), 1)
        self.assertEqual(len(H.search(es, "RTT-457 傾斜")), 2)
        self.assertEqual(len(H.search(es, "50000001")), 1)
        self.assertEqual(len(H.search(es, "zzz")), 0)
        rows = H.param_rows(es[0])
        self.assertTrue(rows)
        no = rows[0][0]
        self.assertEqual(len(H.search(es, f"N{no}")), 2)         # 番号で探す
        self.assertEqual(len(H.search(es, f"{no}=__nothing__")), 0)
        self.assertEqual(len(H.search(es, "", kinds=[H.K_BEFORE])), 0)

    def test_axis_order(self):
        labs = ["A10", "A2", "", "L1", "A1"]
        self.assertEqual(sorted(labs, key=lambda x: H._axis_order(1815, x)), ["", "A1", "A2", "A10", "L1"])

    def test_compare(self):
        self.snap()
        self.snap(serial="C")
        a, b = self.entries()
        self.assertEqual(H.compare(a, b), [])
        b2 = dict(b, folder=str(self.tmp / "none"))
        self.assertTrue(len(H.compare(a, b2)) > 0)


if __name__ == "__main__":
    unittest.main()
