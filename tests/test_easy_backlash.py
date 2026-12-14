# -*- coding: utf-8 -*-
"""測り終えたあとのバックラッシ補正の入れ直し（easy_backlash）。偽物の機械へ直接つなぐ。実機にはつながない。"""
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nd287_app import easy_backlash as EB            # noqa: E402
from nd287_app import easy_machine_in as M           # noqa: E402
from nd287_app import fanuc_param as FP              # noqa: E402
from test_focas_ops_write import WriteBase, CNC_ID   # noqa: E402
from nd287_app import focas_ops as O                 # noqa: E402


def setUpModule():
    O.set_estop_mode("released_only")


def tearDownModule():
    O.set_estop_mode("estop_only")


class TestPure(unittest.TestCase):
    def test_check_value(self):
        self.assertEqual(EB.check_value(" 12 "), ("12", ""))
        self.assertEqual(EB.check_value("-5")[0], "-5")
        for bad in ("", "1.5", "abc", "10000", "-10000"):
            self.assertIsNone(EB.check_value(bad)[0], bad)

    def test_measured_rows_only_composite_backlash(self):
        rows = [("総合バックラッシ MAX", '3.2"'), ("主点精度", "1"), ("総合バックラッシ MIN", '1.0"')]
        self.assertEqual(len(EB.measured_rows(rows)), 2)

    def test_default_choice_only_when_sources_agree(self):
        a = [{"source": "seen", "value": "12"}, {"source": "backup", "value": "12"}]
        self.assertEqual(EB.default_choice(a)["value"], "12")
        self.assertIsNone(EB.default_choice(a + [{"source": "backup", "value": "9"}]))
        self.assertIsNone(EB.default_choice([]))

    def test_candidates_skip_zero_and_use_oldest_backup(self):
        with tempfile.TemporaryDirectory() as d:
            for name, v in (("a古い", "12"), ("b新しい", "0")):
                (Path(d) / name).mkdir()
                (Path(d) / name / "パラメータ.DAT").write_bytes(f"N01851Q1A1P{v}A2P0\nN01852Q1A1P{v}A2P0\n%\n".encode("cp932"))
            c = EB.candidates(["B"], ["X", "B"], seen={"B": {"1851": "7", "1852": "0"}},
                              folders=[Path(d) / "a古い", Path(d) / "b新しい"])
            # B は 2 番目の軸 = A2 → 控えの値は 0 なので候補に入らない。機械から読んだ 7 だけ
            self.assertEqual([x["source"] for x in c["B"]["1851"]], ["seen"])
            self.assertEqual(c["B"]["1852"], [])
            c = EB.candidates(["X"], ["X", "B"], folders=[Path(d) / "a古い", Path(d) / "b新しい"])
            self.assertEqual([(x["source"], x["value"]) for x in c["X"]["1851"]], [("backup", "12")])


class TestWrite(WriteBase):
    scenario = {"alarms": []}

    def bk(self):
        return {"ident": {"family": "31i", "cnc_id": CNC_ID}, "res": types.SimpleNamespace(info=self.info),
                "raw": self.raw, "types": self.types, "folder": self.folder}

    def names(self):
        return list((self.client.call("identify") or {}).get("axis_names") or [])

    def test_writes_only_the_chosen_number_and_reads_back(self):
        names = self.names()
        ax = names[0][:1]
        job = EB.plan_job(self.bk(), self.settings, {ax: {"1851": "12"}}, names, unit="23", host="127.0.0.1", port=8193)
        self.assertEqual([(i["no"], i["new"]) for i in job["items"]], [(1851, "12")])
        self.assertEqual(job["verify_keys"], ["word/A"] if job["verify_keys"] else [])
        if job["verify_keys"]:                                                # 窓の「書き試し」と同じ（今と同じ値を書いて読み戻す）
            tr = M.run_trial(self.client, self.settings, job, ignore_unit="23")
            self.assertEqual(tr["state"], "ok", tr["text"])
        res = M.run_write(self.client, self.settings, job, ignore_unit="23")
        self.assertEqual(res["state"], "done", res["text"])
        self.assertEqual(self.machine_value(1851, "A1"), "12")
        self.assertEqual(self.machine_value(1852, "A1"), "0")                 # 選ばなかった番号は触らない
        ck = M.check_step(self.settings, lambda st: self.client, job)
        self.assertTrue(ck["ok"] and all(r["ok"] for r in ck["rows"]), ck)

    def test_zero_records_the_old_value_then_writes_zero_and_reads_back(self):
        from nd287_app import focas_backup as FB
        names = self.names()
        ax = names[0][:1]
        self.client.call("param_write", {"no": 1851, "label": "A1", "value": "12", "verified": ["word/A"]})
        res = FB.take_backup(self.client, self.tmp / "控え2", self.settings)
        raw2 = (res.folder / "パラメータ.DAT").read_bytes().decode("cp932")
        bk = {"ident": {"family": "31i", "cnc_id": CNC_ID}, "res": res, "raw": raw2,
              "types": O._backup_values(res.folder)[1], "folder": res.folder}
        job = EB.plan_job(bk, self.settings, {ax: {"1851": "0", "1852": "0"}}, names, unit="23", host="127.0.0.1", port=8193)
        self.assertEqual([(i["no"], i["old"], i["new"]) for i in job["items"]], [(1851, "12", "0")])   # 0 のものは書かない
        # 書く前の値は、控えから元の値の候補として読める
        c = EB.candidates([ax], names, folders=[res.folder])
        self.assertEqual([(x["source"], x["value"]) for x in c[ax]["1851"]], [("backup", "12")])
        if job["verify_keys"]:
            self.assertEqual(M.run_trial(self.client, self.settings, job, ignore_unit="23")["state"], "ok")
        out = M.run_write(self.client, self.settings, job, ignore_unit="23")
        self.assertEqual(out["state"], "done", out["text"])
        self.assertEqual(self.machine_value(1851, "A1"), "0")
        with self.assertRaises(M.EasyError):                                    # もう 0 なら、書くものが無い
            EB.plan_job(self.bk(), self.settings, {ax: {"1851": "0"}}, names)

    def test_refuses_bad_value_and_same_value_and_unknown_axis(self):
        names = self.names()
        ax = names[0][:1]
        for wanted in ({ax: {"1851": "1.5"}}, {"?": {"1851": "5"}}):
            with self.assertRaises(M.EasyError):
                EB.plan_job(self.bk(), self.settings, wanted, names)
        with self.assertRaises(M.EasyError):                                  # いまと同じ値（0）は書くものが無い
            EB.plan_job(self.bk(), self.settings, {ax: {"1851": "0"}}, names)
        self.assertEqual(self.wr_calls(), 0)

    def test_not_written_while_machine_is_running(self):
        names = self.names()
        job = EB.plan_job(self.bk(), self.settings, {names[0][:1]: {"1851": "12"}}, names)
        self.m.status["run"] = 3
        res = M.run_write(self.client, self.settings, job, ignore_unit="")
        self.assertEqual(res["state"], "not_ready")
        self.assertEqual(self.wr_calls(), 0)


class TestFlow(unittest.TestCase):
    def test_step_position_and_when_needed(self):
        from nd287_app import easy_flow as F
        ids = [s["id"] for s in F.STEPS]
        self.assertLess(ids.index("result"), ids.index("bl_back"))
        self.assertLess(ids.index("bl_back"), ids.index("finish"))
        st = F.OFFLINE
        self.assertTrue(F.needed("bl_back", st, {"ws_last": True}))
        self.assertFalse(F.needed("bl_back", st, {"ws_last": False}))
        self.assertFalse(F.needed("bl_back", st, {"rz_return_mode": True}))
        self.assertTrue(F.done_now("bl_back", st, {}))         # 行き止まりにしない（入れずに先へ進める）


if __name__ == "__main__":
    unittest.main()
