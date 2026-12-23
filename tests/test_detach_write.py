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


if __name__ == "__main__":
    unittest.main()


# ---- 書く流れ全体（run_write）を、取り外しの条件つきで最初から最後まで -------------------------------------
from test_focas_ops_write import WriteBase, setUpModule as _su, tearDownModule as _td   # noqa: E402,F401


class TestRunWriteDetached(WriteBase):
    """20 番（偽物で読み書きできる番号）を2つの段に分けて書く。取り外しでなければ1件も書かず、電源入れ直しのあとも同じ。"""

    def setUp(self):
        super().setUp()
        F.set_estop_mode("detached_only")
        F.set_detach_axes(["X"])
        self.m.status["emergency"] = 0               # 非常停止は押していない

    def tearDown(self):
        F.set_estop_mode("released_only")
        F.set_detach_axes([])
        super().tearDown()

    def items(self, values):
        from nd287_app import param_build as P
        p = P.prepare(self.raw, values, axis=4, reference="", zero_params=(), zero_scope="all")
        return F.plan_writes(self.raw, p, self.types, verified=["byte/none"])["items"], p

    def go(self, items, p):
        return self.run_write(items, newtext=p["newtext"])

    def test_refuses_without_detach_and_writes_nothing(self):
        items, p = self.items({"20": "4"})
        for g, f in ((0, 0), (1, 0), (0, 1)):
            self.m.pmc[("G", 124)], self.m.pmc[("F", 110)] = g, f
            with self.assertRaises(F.WriteRefused) as cm:
                self.go(items, p)
            self.assertIn("取り外し", str(cm.exception))
        self.assertEqual(self.wr_calls(), 0)
        self.assertEqual(self.machine_value(20), "9")

    def test_two_stages_with_power_cycle_and_readback(self):
        self.m.pmc[("G", 124)] = self.m.pmc[("F", 110)] = 1                    # X 軸が取り外し
        items, p = self.items({"20": "4"})
        res = self.go(items, p)                                               # 1段目
        self.assertEqual(res.state, "done", res.stop_reason)
        self.assertEqual(self.machine_value(20), "4")
        self.assertEqual(self.wr_calls(), 1)
        # 電源入れ直し（偽物では接続し直すだけ）→ 取り外しは戻す → 2段目は取り外しでないと書かない
        self.client = type(self.client)(lib=self.client.lib).connect()
        from nd287_app import focas_backup as B
        r = B.take_backup(self.client, self.tmp / "控え2", self.settings)          # 入れ直したあとは控えを取り直す（書く前の決まり）
        self.assertTrue(r.complete)
        self.folder, self.info = r.folder, r.info
        self.raw = (self.folder / "パラメータ.DAT").read_bytes().decode("cp932")
        self.types = F._backup_values(self.folder)[1]
        self.m.pmc[("G", 124)] = self.m.pmc[("F", 110)] = 0
        items2, p2 = self.items({"20": "5"})
        with self.assertRaises(F.WriteRefused):
            self.go(items2, p2)
        self.assertEqual(self.machine_value(20), "4")
        self.m.pmc[("G", 124)] = self.m.pmc[("F", 110)] = 1
        res2 = self.go(items2, p2)
        self.assertEqual(res2.state, "done", res2.stop_reason)
        self.assertEqual(self.machine_value(20), "5")

    def test_detach_lost_in_the_middle_stops_the_rest(self):
        self.m.pmc[("G", 124)] = self.m.pmc[("F", 110)] = 1
        items, p = self.items({"20": "4", "21": "1", "22": "1"})
        orig = self.client.call
        n = {"w": 0}

        def call(cmd, args=None, **kw):
            r = orig(cmd, args, **kw)
            if cmd == "param_write":
                n["w"] += 1
                if n["w"] == 1:                                               # 1件書いたところで、スイッチが戻された
                    self.m.pmc[("G", 124)] = self.m.pmc[("F", 110)] = 0
            return r
        self.client.call = call
        res = self.go(items, p)
        self.assertEqual(res.state, "stopped")
        self.assertEqual(self.wr_calls(), 1)
        self.assertEqual([i["status"] for i in res.items][1:], ["refused", "pending"])      # 2件目は直前の確認で断られ、3件目は書かない
        self.assertIn("取り外し", res.stop_reason or " ".join(i.get("note", "") for i in res.items))
