# -*- coding: utf-8 -*-
"""非常停止の代わりに「書く軸が取り外し（G0124・F0110 の両方）のときだけ書く」（2026-12-23。選んだときだけ。実機は未確認）。"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nd287_app import focas_ops as F   # noqa: E402
from test_switch_trial import make     # noqa: E402

ST = {"values": {"run": 0, "motion": 0, "emergency": 0}, "text": {"run": "x", "motion": "x", "emergency": "x"}, "interpreted": True}
AL = [{"code": "SW0100", "text": "PWE"}]
BK = {"complete": True, "cnc_id": "X"}


class T(unittest.TestCase):
    def tearDown(self):
        F.set_estop_mode("estop_only")
        F.set_detach_axes([])

    def d(self, g, f, need=("X",), names=("X", "Y", "Z"), error=""):
        return {"need": list(need), "names": list(names), "g124": g, "f110": f, "error": error}

    def test_reasons(self):
        self.assertEqual(F.detach_reasons(self.d(1, 1)), [])
        self.assertEqual(F.detach_reasons(self.d(0b101, 0b101, need=("X", "Z"))), [])
        self.assertTrue(F.detach_reasons(self.d(0, 0)))                          # 取り外しでない
        r = F.detach_reasons(self.d(1, 0))                                       # 片方だけ
        self.assertTrue(r and "片方だけ" in r[0])
        self.assertTrue(F.detach_reasons(self.d(0b001, 0b001, need=("X", "Z"))))  # Z が取り外しでない
        self.assertTrue(F.detach_reasons(self.d(None, None)))                     # 読めない
        self.assertTrue(F.detach_reasons(self.d(1, 1, need=())))                  # 軸が決まっていない
        self.assertTrue(F.detach_reasons(self.d(1, 1, need=("Q",))))              # 機械に無い軸

    def test_writable_state_only_in_detached_mode(self):
        F.set_estop_mode("detached_only")
        w = lambda det: F.writable_state(ST, AL, backup_info=BK, cnc_id="X", detach=det)
        self.assertTrue(w(self.d(1, 1))["ok"])
        self.assertFalse(w(self.d(0, 0))["ok"])
        self.assertFalse(w(None)["ok"])                         # 読んでいない呼び出しは書かない
        F.set_estop_mode("estop_only")
        self.assertFalse(w(self.d(1, 1))["ok"])                 # 既定は今までどおり（非常停止が要る）

    def test_gate_reads_pmc_from_machine(self):
        F.set_estop_mode("detached_only")
        F.set_detach_axes(["X"])
        c = make(status={"aut": 1})
        c.lib.m.alarms = [(100, 0, 0, "PARAMETER WRITE ENABLE")]
        cid = c.call("identify")["cnc_id"]
        for g, f, ok in ((0, 0, False), (1, 0, False), (1, 1, True)):
            c.lib.m.pmc[("G", 124)], c.lib.m.pmc[("F", 110)] = g, f
            reasons, _ = F._gate(c, cnc_id=cid, backup_info={"complete": True, "cnc_id": cid},
                                 allowed=F.DEFAULT_ALLOWED_ALARMS)
            self.assertEqual(not reasons, ok, reasons)

    def test_unreadable_pmc_refuses(self):
        F.set_estop_mode("detached_only")
        F.set_detach_axes(["X"])
        c = make(status={"aut": 1}, scenario={"pmc_sizes": {"G": 100, "F": 100}})     # 124・110 は範囲の外＝読めない
        d = F.read_detach(c)
        self.assertTrue(d["error"])
        self.assertTrue(F.detach_reasons(d))


# ---- 書く流れ全体（run_write）を、取り外しの条件つきで最初から最後まで -------------------------------------
import copy   # noqa: E402
from nd287_app import focas_backup as B, param_build as P   # noqa: E402
from nd287_app.settings import DEFAULTS   # noqa: E402
from fake_client import DirectClient   # noqa: E402
from test_focas_ops_write import ALL_KINDS, PWE, WriteBase   # noqa: E402


class TestRunWriteDetached(WriteBase):
    """23号機のX軸と同じ形: 1段目 2020（265→255）と 2000#1=0 → PW0000 → 電源入れ直し → 控えの取り直し → 2段目 1821。
    偽物の表に無い 2000・2020 は、行と型を足してから控えを取る（値の並びは仮。実機の控えではない）。"""

    FIRST = {"2020": "255", "2000": "00000000"}

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.settings = copy.deepcopy(DEFAULTS)
        self.settings["focas_verified_kinds"]["31i"] = list(ALL_KINDS)
        self.client = DirectClient({"alarms": [PWE], "write_alarms": {"2020": [[0, 1, 0, "POWER MUST BE OFF"]]}}).connect()
        self.m = self.client.machine
        t = self.m.param_dat.decode("latin-1")
        key = next(l for l in t.split("\n") if l.startswith("N02165"))
        add = ""
        for no, ty, x, y in ((2000, 68, "00000010", "00000010"), (2020, 70, "265", "255")):
            self.m.types[no] = ty
            self.m.params[(no, "A1")], self.m.params[(no, "A2")] = x, y
            add += f"N{no:05d}Q1A1P{x}A2P{y}\n"
        self.m.param_dat = t.replace(key, add + key).encode("latin-1")
        self.backup("控え")
        self.log, self.job = self.tmp / "log.csv", self.tmp / F.JOB_NAME
        F.set_estop_mode("detached_only")
        F.set_detach_axes([])                              # 設定に書き忘れても、書く行の軸で確かめる
        self.m.status["emergency"] = 0                     # 非常停止は押していない

    def tearDown(self):
        F.set_estop_mode("released_only")
        F.set_detach_axes([])
        super().tearDown()

    def backup(self, name):
        r = B.take_backup(self.client, self.tmp / name, self.settings)
        self.assertTrue(r.complete, r.problems)
        self.folder, self.info = r.folder, r.info
        self.raw = (self.folder / "パラメータ.DAT").read_bytes().decode("cp932")
        self.types = F._backup_values(self.folder)[1]

    def detach(self, g, f):
        self.m.pmc[("G", 124)], self.m.pmc[("F", 110)] = g, f

    def go(self, values, axis=1):
        p = P.prepare(self.raw, values, axis=axis, reference="", zero_params=(), zero_scope="product")
        w = F.plan_writes(self.raw, p, self.types, verified=ALL_KINDS)
        self.assertEqual(w["blockers"], [])
        self.assertEqual({i["label"] for i in w["items"]}, {f"A{axis}"})
        return self.run_write(w["items"], newtext=p["newtext"], allow_own_power_alarms=True)

    def refused(self, values, word, axis=1):
        n = self.wr_calls()
        with self.assertRaises(F.WriteRefused) as cm:
            self.go(values, axis)
        self.assertIn(word, str(cm.exception))
        self.assertEqual(self.wr_calls(), n)               # 1件も書いていない

    def test_refuses_without_detach_and_writes_nothing(self):
        for g, f, word in ((0, 0, "取り外しになっていません"), (1, 0, "片方だけ"), (0, 1, "片方だけ")):
            self.detach(g, f)
            self.refused(self.FIRST, word)
        self.assertEqual(self.machine_value(2020, "A1"), "265")

    def test_the_axis_written_is_checked_not_only_the_setting(self):
        F.set_detach_axes(["X"])
        self.detach(1, 1)                                  # X だけ取り外し。書く先は Y
        self.refused({"2020": "300"}, "Y軸が取り外しになっていません", axis=2)
        self.assertEqual(self.machine_value(2020, "A2"), "255")

    def test_unreadable_signal_writes_nothing(self):
        self.detach(1, 1)
        self.client.lib.sc["pmc_sizes"] = {"F": 100}       # F0110 が読めない機械
        self.refused(self.FIRST, "読めません")

    def test_two_stages_with_power_cycle_and_readback(self):
        self.detach(1, 1)
        r = self.go(self.FIRST)
        self.assertEqual(r.state, "done", r.stop_reason)
        self.assertTrue(r.power_cycle)                     # PW0000 → 電源を入れ直してください
        self.assertEqual((self.machine_value(2020, "A1"), self.machine_value(2000, "A1")), ("255", "00000000"))
        self.assertEqual(self.machine_value(2020, "A2"), "255")
        # PW0000 は書込を止めない（2026-12-05 実機で決めた）。止めるのは 2000 の #1 が 0 のままのとき
        self.backup("控え入れ直し前")
        self.refused({"1821": "4000"}, "電源を入れ直して")
        # 電源入れ直し: つなぎ直し・PW0000 が消える
        self.client = type(self.client)(lib=self.client.lib).connect()
        self.m.alarms = [a for a in self.m.alarms if a[1] != 1]
        self.m.params[(2000, "A1")] = "00000010"             # 入れ直すと機械が DGPR を 1 に戻す（FANUC の説明書。偽物では手で戻す）
        self.m.param_dat = self.m.param_dat.replace(b"N02000Q1A1P00000000", b"N02000Q1A1P00000010")
        self.assertEqual(self.machine_value(2020, "A1"), "255")
        self.backup("控え2")
        self.detach(0, 0)
        self.refused({"1821": "4000"}, "取り外しになっていません")
        self.detach(1, 1)
        r = self.go({"1821": "4000"})
        self.assertEqual(r.state, "done", r.stop_reason)
        self.assertEqual(self.machine_value(1821, "A1"), "4000")

    def test_order_of_servo_init_is_forced(self):
        self.detach(1, 1)
        self.refused({"2020": "255"}, "2020 だけでは書きません")
        self.refused(dict(self.FIRST, **{"1821": "4000"}), "電源を入れ直してから残り")
        self.m.params[(2000, "A1")] = "00000000"              # 前の人・ほかのPCが書いて、入れ直していない
        its = [{"no": 1821, "label": "A1", "old": "1", "new": "4000"}]
        R = F.servo_init_reasons
        self.assertIn("途中", R(self.client, its)[0])
        self.assertIn("途中", R(self.client, its, dd_once=True)[0])
        self.assertEqual(R(self.client, [dict(its[0], label="A2")]), [])      # ほかの軸は書ける
        self.assertEqual(R(self.client, [{"no": 2020, "label": "A1", "old": "265", "new": "255"}]), [])    # 1段目の続き
        self.assertTrue(R(self.client, [{"no": 2000, "label": "A1", "old": "00000000", "new": "00000010"}]))   # 印を消させない

    def test_dd_table_is_written_at_once(self):
        """特注の「DD初期設定」は 2000 の #1 を表のとおり・1回で書く（ゆうさんの決定）。"""
        its = [{"no": 2000, "label": "A1", "old": "00000010", "new": "00000000"},
               {"no": 1821, "label": "A1", "old": "1", "new": "4000"}]
        self.assertTrue(F.servo_init_reasons(self.client, its))
        self.assertEqual(F.servo_init_reasons(self.client, its, dd_once=True), [])

    def test_unreadable_2000_is_refused(self):
        its = [{"no": 1821, "label": "A1", "old": "1", "new": "4000"}]
        self.assertTrue(F.servo_init_reasons(self.client, its, read=lambda lab: "?"))
        self.assertEqual(F.servo_init_reasons(None, its, read=lambda lab: None), [])

    def test_undo_is_still_possible_while_waiting(self):
        self.detach(1, 1)
        r = self.go(self.FIRST)
        self.assertEqual(r.state, "done", r.stop_reason)
        self.backup("控え3")
        u = F.run_undo(self.client, r, cnc_id=self.info["cnc_id"], backup_info=self.info, settings=self.settings, family="31i",
                       log_path=self.log, job_path=self.job)
        self.assertEqual((self.machine_value(2020, "A1"), self.machine_value(2000, "A1")), ("265", "00000010"), u.stop_reason)

    def test_detach_lost_in_the_middle_stops_the_rest(self):
        self.detach(1, 1)
        orig = self.client.call

        def call(cmd, args=None, **kw):
            r = orig(cmd, args, **kw)
            if cmd == "param_write":                       # 1件書いたところで、スイッチが戻された
                self.detach(0, 0)
            return r
        self.client.call = call
        r = self.go(self.FIRST)
        self.assertEqual(r.state, "stopped")
        self.assertEqual(self.wr_calls(), 1)
        self.assertEqual([i["status"] for i in r.items], ["ok", "refused"])

    def test_default_mode_is_unchanged(self):
        F.set_estop_mode("estop_only")
        self.detach(1, 1)
        self.refused(self.FIRST, "非常停止")


if __name__ == "__main__":
    unittest.main()
