# -*- coding: utf-8 -*-
"""param_history（書く前の控え＋測定保存のパラメータの一覧・検索）。偽物の機械。実機にはつながない。"""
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
                                  hosts=["127.0.0.1"], port_open=lambda *a, **k: True, root=self.hist,
                                  expect_cnc_id=meta.pop("_expect", "3C7B5D01-49C1F435-5E28C389-6592C486"))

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
        f = H.snapshot_success(self.settings, {"serial": "B9"}, expect_cnc_id="X", hosts=["10.0.0.9"],
                               port_open=lambda *a, **k: False, root=self.hist)
        e = self.entries()[0]
        self.assertFalse(e["has_params"])
        self.assertIn("つながっていなかった", e["note"])
        self.assertTrue((f / H.INFO).is_file())

    def test_other_machine_not_recorded(self):
        f = H.snapshot_success(self.settings, {"serial": "D1", "unit": "23号機"}, expect_cnc_id="ZZZZ-OTHER",
                               factory=lambda st: DirectClient(), hosts=["127.0.0.1"],
                               port_open=lambda *a, **k: True, root=self.hist)
        e = self.entries()[0]
        self.assertFalse(e["has_params"])
        self.assertIn("測った機械ではなかった", e["note"])
        self.assertFalse((f / H.PARAM_FILE).exists())

    def test_no_expected_machine_not_read(self):
        calls = []
        f = H.snapshot_success(self.settings, {"serial": "D2"}, expect_cnc_id="",
                               factory=lambda st: calls.append(1) or DirectClient(), hosts=["127.0.0.1"],
                               port_open=lambda *a, **k: True, root=self.hist)
        self.assertEqual(calls, [])
        self.assertFalse(self.entries()[0]["has_params"])
        self.assertIn("読みに行きませんでした", self.entries()[0]["note"])

    def test_strength_and_track_record(self):
        self.snap(judge_mark="pass", judge="合格（OK 2項目）")
        self.snap(serial="N1", judge_mark="ng", judge="NGあり（NG 1・OK 1）")
        self.snap(serial="N1", judge_mark="pass", judge="合格（OK 2項目）")        # 同じ機番の測り直し
        H.snapshot_success(self.settings, {"serial": "Q", "model": "RTT-457", "unit": "23号機"}, expect_cnc_id="",
                           root=self.hist)
        es = self.entries()
        self.assertEqual(sorted(H.strength(e) for e in es), ["弱い", "強い", "強い", "数えるだけ"])
        r = H.track_record(es, "RTT-457", unit="23号機")
        self.assertEqual((r["台数"], r["強い"]), (3, 2))
        self.assertEqual(H.track_record(es, "RTT-999")["台数"], 0)

    def test_unit_record_text(self):
        self.snap(judge_mark="pass", judge="合格（OK 2項目）")
        es = self.entries()
        t = H.unit_record_text(es, ["RTT-457"], "23")
        self.assertIn("実績 同じ型式 1台（合格1）", t)
        self.assertEqual(H.unit_record_text(es, ["RTT-457"], "35"), "")
        self.assertEqual(H.unit_record_text(es, ["RTT-999"], "23号機"), "")

    def test_last_good_and_diff(self):
        self.snap(judge_mark="pass", judge="合格（OK 2項目）", state="s1")
        self.snap(serial="N", judge_mark="ng", judge="NGあり（NG 1・OK 0）", state="s1")
        es = self.entries()
        e, same = H.last_good(es, "RTT-457", unit="23号機", state="s1")
        self.assertTrue(same)
        self.assertEqual(e["serial"], "A123")
        self.assertEqual(H.last_good(es, "RTT-457", unit="35号機", state="s1")[1], False)
        self.assertIsNone(H.last_good(es, "RTT-457", state="zzz")[0])
        prev = H.params_of(e)
        k = next(k for k in prev if k[0] not in H.INDIVIDUAL_NUMBERS)
        ind = next((k2 for k2 in prev if k2[0] in H.INDIVIDUAL_NUMBERS), None)
        planned = {k: "999999"}
        if ind:
            planned[ind] = "12345"
        d = H.diff_with_last_good(planned, e)
        self.assertEqual([x[:2] for x in d["違う"]], [k])
        self.assertEqual(d["同じ"], 0)                                   # 個体の値は比べない
        self.assertEqual(H.diff_with_last_good({k: prev[k]}, e)["同じ"], 1)

    def test_last_good_columns(self):
        self.snap(judge_mark="pass", judge="合格（OK 2項目）")
        es = self.entries()
        prev = H.params_of(es[0])
        k = next(k for k in prev if k[0] not in H.INDIVIDUAL_NUMBERS)
        ik = next((k2 for k2 in prev if k2[0] in H.INDIVIDUAL_NUMBERS), None)
        items = [{"no": k[0], "label": k[1], "new": prev[k]}, {"no": 99999, "label": "", "new": "1"}]
        if ik:
            items.append({"no": ik[0], "label": ik[1], "new": "1"})
        cols, note = H.last_good_columns(items, es, "RTT-457", "23")
        self.assertEqual(cols[0][0], "同じ")
        self.assertEqual(cols[1][0], "（前回の記録に無し）")
        if ik:
            self.assertIn("比べません", cols[2][0])
        self.assertIn("前に合格した時", note)
        cols2, note2 = H.last_good_columns(items, es, "RTT-000", "23")
        self.assertIn("実績: 無し", note2)
        self.assertEqual(H.last_good_columns(items, es, "", "23"), ([], ""))

    def test_master_suggestions(self):
        from nd287_app.controllers import Controller
        f = self.snap(judge_mark="pass")
        import json
        info = json.loads((f / H.INFO).read_text(encoding="utf-8"))
        info["cnc"] = {"servo": "90J7 15.0", "version": "18.0"}
        (f / H.INFO).write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
        es = self.entries()
        ctl = [Controller("23", cnc="31i-MA", ver="", servo=""), Controller("35", cnc="0i-F", ver="18.0", servo="90J7 15.0")]
        sug = H.master_suggestions(es, ctl)
        self.assertEqual({(s["項目"], s["種類"]) for s in sug}, {("サーボ", "空欄"), ("版(ver)", "空欄")})
        ctl2 = [Controller("23", cnc="31i-MA", ver="12.0", servo="90J0 28.0")]
        self.assertEqual({s["種類"] for s in H.master_suggestions(es, ctl2)}, {"食い違い"})
        self.assertEqual(H.master_suggestions(es, [Controller("23", ver="18.0", servo="90J7 15.0")]), [])

    def test_motor_suggestions(self):
        self.snap(judge_mark="pass")
        es = self.entries()
        vals = {(2020, "A1"): "315", (2165, "A1"): "165", (2020, "A2"): "999", (2165, "A2"): "45"}
        ld = lambda e: vals
        rows = [{"モーター番号": "315", "容量": "80A", "根拠": "特注表"}, {"モーター番号": "888", "容量": "20A", "根拠": "特注表"}]
        got = H.motor_suggestions(es, rows, load=ld)
        self.assertEqual({(g["項目"], g["種類"]) for g in got}, {("モーター 315", "表と食い違い"), ("モーター 999", "表に無い")})
        rows[0]["容量"] = "160A"
        got = H.motor_suggestions(es, rows, load=ld)
        self.assertEqual([g["種類"] for g in got], ["表に無い"])
        rows[0].update({"容量": "80A", "根拠": "利用者"})                    # 手で足した行は何も言わない
        self.assertEqual([g["種類"] for g in H.motor_suggestions(es, rows, load=ld)], ["表に無い"])

    def test_record_notes(self):
        self.snap(judge_mark="pass")                                   # 23号機で RTT-457
        es = self.entries()
        self.assertEqual(H.record_notes(es, ["RTT-457"], ["31", "35"]), {"外れたのに実績": ["23"], "初めて": True})
        self.assertEqual(H.record_notes(es, ["RTT-457"], ["23号機"]), {"外れたのに実績": [], "初めて": False})
        self.assertEqual(H.record_notes(es, ["RTT-999"], ["31"]), {"外れたのに実績": [], "初めて": True})
        self.assertEqual(H.record_notes(es, ["RTT-457"], []), {"外れたのに実績": ["23"], "初めて": False})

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
