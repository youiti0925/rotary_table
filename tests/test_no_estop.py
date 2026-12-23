# -*- coding: utf-8 -*-
"""効率モード: 非常停止を押さずに、 その号機で同じ値の試しが通った番号だけ書ける（2026-12-23。偽物の機械。実機は未確認）。"""
import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from nd287_app import easy_machine_in as M, focas_backup as B, focas_ops as F, no_estop as N, param_build as P, switch_trial as T   # noqa: E402
from nd287_app.settings import DEFAULTS   # noqa: E402
from fake_client import DirectClient   # noqa: E402
from test_focas_write_dialog import WriteDialogBase   # noqa: E402
from test_focas_ops_write import ALL_KINDS, CNC_ID, PWE, WriteBase   # noqa: E402

EXTRA = ((1815, 68, "00110010"), (2000, 68, "00000010"), (2020, 70, "265"), (2023, 70, "8192"), (2084, 70, "1"))
SEMI = {"1815": "00110000", "1821": "4000", "2023": "4096", "2084": "9"}


class Base(WriteBase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.settings = copy.deepcopy(DEFAULTS)
        self.settings["focas_verified_kinds"]["31i"] = list(ALL_KINDS)
        self.settings["focas_backup_dir"] = str(self.tmp / "控えの場所")
        self.client = DirectClient({"alarms": [PWE]}).connect()
        self.m = self.client.machine
        lines = [l for l in self.m.param_dat.decode("latin-1").split("\n")
                 if not any(l.startswith(f"N{no:05d}") for no, _t, _v in EXTRA)]
        for no, ty, v in EXTRA:
            self.m.types[no] = ty
            for k in [k for k in self.m.params if k[0] == no]:
                del self.m.params[k]
            self.m.params[(no, "A1")] = self.m.params[(no, "A2")] = v
            at = next(i for i, l in enumerate(lines) if l.startswith("N") and int(l[1:6]) > no)
            lines.insert(at, f"N{no:05d}Q1A1P{v}A2P{v}")
        self.m.param_dat = "\n".join(lines).encode("latin-1")
        r = B.take_backup(self.client, self.tmp / "控え", self.settings)
        self.assertTrue(r.complete, r.problems)
        self.folder, self.info = r.folder, r.info
        self.raw = (self.folder / "パラメータ.DAT").read_bytes().decode("cp932")
        self.types = F._backup_values(self.folder)[1]
        self.log, self.job = self.tmp / "log.csv", self.tmp / F.JOB_NAME
        F.set_estop_mode("estop_only")                                 # 設定は既定のまま
        self.settings["efficiency_mode"] = True
        self.m.status.update(emergency=0, aut=1)                       # メモリ運転・非常停止なし

    def tearDown(self):
        F.set_estop_mode("released_only")
        super().tearDown()

    def items(self, values=None, axis=1):
        p = P.prepare(self.raw, values or SEMI, axis=axis, reference="", zero_params=(), zero_scope="product")
        w = F.plan_writes(self.raw, p, self.types, verified=ALL_KINDS)
        self.assertEqual(w["blockers"], [])
        self.newtext = p["newtext"]
        return w["items"]

    def trial(self, items):
        return N.run_numbers(self.client, N.trial_items(items, N.load(self.settings, CNC_ID)), cnc_id=CNC_ID, backup_info=self.info,
                             settings=self.settings, family="31i", log_path=self.log)

    def write(self, items, first_ok=(), **kw):
        return self.run_write(items, allow_own_power_alarms=True, rule=N.Rule("write", N.load(self.settings, CNC_ID), first_ok), **kw)

    def refused(self, items, word, **kw):
        n = self.wr_calls()
        with self.assertRaises(F.WriteRefused) as cm:
            self.write(items, **kw)
        self.assertIn(word, str(cm.exception))
        self.assertEqual(self.wr_calls(), n)                           # 1件も書いていない


class TestRules(Base):
    def test_only_proven_numbers_then_1815_with_a_mark(self):
        its = self.items()
        self.assertEqual({i["no"] for i in its}, {1815, 1821, 2023, 2084})
        ok = [N.key_of(i) for i in N.first_items(its)]
        self.refused(its, "試し（同じ値）が通っていない", first_ok=ok)
        r = self.trial(its)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["done"], 3)                                 # 1815 は試さない
        self.assertEqual(self.machine_value(1821, "A1"), next(i["old"] for i in its if i["no"] == 1821))      # 値は変わっていない
        self.refused(its, "原点の決め直し")                               # 1815 は印が要る
        res = self.write(its, newtext=self.newtext, first_ok=ok)
        self.assertEqual(res.state, "done", res.stop_reason)
        self.assertEqual(self.machine_value(1821, "A1"), "4000")
        # 元に戻すのは、番号の決まりに止められない
        u = F.run_undo(self.client, res, cnc_id=CNC_ID, backup_info=self.info, settings=self.settings, family="31i",
                       rule=N.Rule("undo"))
        self.assertEqual(u.state, "done", u.stop_reason)
        self.assertEqual(self.machine_value(2084, "A1"), "1")

    def test_proof_is_per_axis_and_per_machine(self):
        self.assertTrue(self.trial(self.items())["ok"])
        self.refused(self.items({"1821": "4000"}, axis=2), "通っていない番号")
        self.assertEqual(N.load(self.settings, "OTHER"), {})
        p = N.path_of(self.settings, CNC_ID)
        q = N.path_of(self.settings, "OTHER")
        q.write_bytes(p.read_bytes())                                  # 別の機械の記録を写しても使わない
        self.assertEqual(N.load(self.settings, "OTHER"), {})
        p.write_text("{壊れた", encoding="utf-8")
        self.refused(self.items({"1821": "4000"}), "通っていない番号")

    def test_1815_alone_needs_something_proven_on_the_axis(self):
        its = self.items({"1815": "00110000"})
        self.refused(its, "1つも無い", first_ok=[N.key_of(its[0])])

    def test_motor_number_and_servo_init_never(self):
        self.assertTrue(self.trial(self.items())["ok"])
        its = self.items({"2020": "255", "2000": "00000000"})
        self.refused(its, "非常停止を押して", first_ok=[N.key_of(i) for i in its])
        self.assertEqual(N.group_of({"no": 2000, "old": "00000010", "new": "00000011"}), "first")
        self.assertEqual(N.group_of({"no": 2000, "old": "00000000", "new": "00000010"}), "never")
        self.assertEqual(N.group_of({"no": 2000, "old": "?", "new": "?"}), "never")

    def test_pressed_estop_works_as_before(self):
        self.m.status["emergency"] = 1
        r = self.trial(self.items())
        self.assertFalse(r["ok"])                                      # 押したままでは、非常停止なしの証拠にならない
        self.assertEqual(self.wr_calls(), 0)
        self.assertEqual(self.write(self.items()).state, "done")

    def test_unknown_estop_moving_or_other_alarm_refuses(self):
        its = self.items({"1821": "4000"})
        self.assertTrue(self.trial(its)["ok"])
        self.m.status["emergency"] = 2
        self.refused(its, "非常停止の状態が読めません")
        self.m.status.update(emergency=0, motion=1)
        self.refused(its, "軸が動いています")
        self.m.status["motion"] = 0
        self.settings["focas_allowed_alarms"] = ["SW0100", "PW0000"]
        self.m.alarms.append((0, 1, 0, "POWER MUST BE OFF"))           # 前からある PW0000 も、非常停止なしでは通さない
        self.refused(its, "PW0000")

    def test_without_the_rule_nothing_changes(self):
        self.assertTrue(self.trial(self.items())["ok"])
        with self.assertRaises(F.WriteRefused) as cm:                  # 効率モードを通らない書込は、非常停止が要る
            self.run_write(self.items({"1821": "4000"}))
        self.assertIn("非常停止", str(cm.exception))


class TestTrialStops(Base):
    def test_mismatch_is_put_back_and_stops(self):
        its = self.items()
        self.client.lib.sc["write_store"] = {"2023": "77"}
        orig = self.client.call

        def call(cmd, args=None, **kw):
            r = orig(cmd, args, **kw)
            if cmd == "param_write":
                self.client.lib.sc.pop("write_store", None)            # おかしくなるのは1回だけ。戻す書き込みは通る
            return r
        r1821 = [i for i in its if i["no"] == 1821]
        self.assertTrue(self.trial(r1821)["ok"])
        self.client.call = call
        r = self.trial(its)
        self.assertFalse(r["ok"])
        self.assertIn("戻して", r["text"])
        self.assertEqual(self.machine_value(2023, "A1"), "8192")
        rec = N.load(self.settings, CNC_ID)
        self.assertTrue(rec["1821/A1"]["passed"])
        self.assertFalse(rec["2023/A1"]["passed"])
        self.assertNotIn("2084/A1", rec)                               # 残りは試していない

    def test_new_alarm_stops(self):
        self.client.lib.sc["write_alarms"] = {"1821": [[410, 6, 1, "EXCESS ERROR"]]}
        r = self.trial(self.items())
        self.assertFalse(r["ok"])
        self.assertEqual(self.wr_calls(), 1)

    def test_own_power_alarm_does_not_stop_the_trial(self):
        self.client.lib.sc["write_alarms"] = {"1821": [[0, 1, 0, "POWER MUST BE OFF"]]}
        r = self.trial(self.items())
        self.assertTrue(r["ok"], r)
        self.assertIn("電源の入れ直し", "\n".join(r["lines"]))


class TestEasyJob(Base):
    def job_of(self, its):
        return {"cnc_id": CNC_ID, "family": "31i", "backup_info": self.info, "backup_folder": str(self.folder), "items": its,
                "expected": len(its), "unwritable": [], "verify_keys": [], "newtext": self.newtext, "unit": "23", "seiban": ""}

    def test_easy_mode_always_uses_estop(self):
        """はじめてモードの書き方は、効率モード・「取り外しにして書く」を選んでも変わらない（2026-12-23 ゆうさん）。"""
        its = self.items()
        self.assertTrue(self.trial(its)["ok"])                         # 番号は全部通っている
        self.m.pmc[("G", 124)] = self.m.pmc[("F", 110)] = 0xFF         # 取り外しにもなっている
        job, n = self.job_of(its), self.wr_calls()
        for mode in ("estop_only", "detached_only"):
            F.set_estop_mode(mode)
            self.m.status["emergency"] = 0
            for fn in (M.run_trial, M.run_write):
                r = fn(self.client, self.settings, job, ignore_unit="23")
                self.assertEqual(r["state"], "not_ready", mode)
                self.assertIn("非常停止ボタンを押してください", r["text"])
            self.assertEqual(self.wr_calls(), n)
        self.m.pmc[("G", 124)] = self.m.pmc[("F", 110)] = 0             # 押せば、取り外しでなくても今までどおり書ける
        self.m.status["emergency"] = 1
        self.assertEqual(M.run_trial(self.client, self.settings, job, ignore_unit="23")["state"], "ok")
        self.assertEqual(M.run_write(self.client, self.settings, job, ignore_unit="23")["state"], "done")
        F.set_estop_mode("released_only")                               # 前からある設定は、そのまま
        self.assertEqual(F.easy_estop_mode(), "released_only")


class TestOffMeansAsBefore(unittest.TestCase):
    def test_defaults(self):
        self.assertFalse(DEFAULTS["efficiency_mode"])
        self.assertEqual(DEFAULTS["carto_wait"], "split")
        self.assertNotIn(N.MODE, F.ESTOP_MODES)

    def test_windows(self):
        from PySide6 import QtCore, QtWidgets
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        from nd287_app import carto_dialog, experiment_dialog, gui
        for on in (False, True):
            st = dict(copy.deepcopy(DEFAULTS), efficiency_mode=on, carto_switch_mode="dwell")      # 前の名前の設定は読まない
            c = carto_dialog.CartoRunDialog(None, st, "TWA-100", "123")
            e = experiment_dialog.ExperimentDialog(None, st)
            w = gui.FocasWriteDialog(None, st, None)
            u = gui.FocasWriteDialog(None, st, None, undo_only=True)
            try:
                self.assertEqual(c._switch_mode(), "split")            # 待ち方 C は効率モードと関係なく選べる
                self.assertEqual(e.trial_btn["numbers"].isVisibleTo(e), on)
                self.assertEqual(e.e_axis.isVisibleTo(e), on)
                self.assertTrue(e.trial_btn["split"].isVisibleTo(e))
                self.assertIn(f"2〜{9 if on else 8}", e.lbl_now.text())
                self.assertEqual((w._eff, u._eff), (on, False))
                self.assertFalse(w.noestop_box.isVisibleTo(w))         # つなぐ前は出ない
            finally:
                for d in (c, e, w, u):
                    d.close()
                    d.deleteLater()
                app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)


class TestWindow(WriteDialogBase):
    """機械へ直接書く窓: 試す → 書く → 元に戻す を、非常停止なしで最後まで。"""
    VALUES = {"1420": "8000.000", "1815": "00000011"}

    def setUp(self):
        super().setUp()
        self.settings["focas_verified_kinds"]["31i"] = list(ALL_KINDS)
        F.set_estop_mode("estop_only")
        self.client.connect()
        self.client.machine.status.update(emergency=0, aut=1)
        self.client.close()

    def tearDown(self):
        F.set_estop_mode("released_only")
        super().tearDown()

    def test_off_asks_for_estop(self):
        d = self.dialog()
        self.go(d)
        self.assertFalse(d.b_write.isEnabled())
        self.assertIn("非常停止ボタンを押してください", d.lbl_why.text())
        self.assertFalse(d.noestop_box.isVisibleTo(d))

    def test_on_try_mark_write_undo(self):
        self.settings["efficiency_mode"] = True
        d = self.dialog()
        self.go(d)
        first = [r for r in self.rows(d) if "1815" in r[0]]
        self.assertTrue(d.noestop_box.isVisibleTo(d), d.lbl_why.text())
        self.assertFalse(d.b_write.isEnabled())
        self.assertIn("通っていない番号", d.lbl_why.text())
        before = self.machine_value(1420, "A4")
        d.b_try_numbers.click()
        self.wait(d)
        self.assertIn("今と同じ値を書けました", d.txt_result.toPlainText())
        self.assertEqual(self.machine_value(1420, "A4"), before)
        self.assertTrue(first)
        self.assertFalse(d.b_write.isEnabled())
        self.assertIn("原点の決め直し", d.lbl_why.text())
        d.chk_first.setChecked(True)
        self.assertTrue(d.b_write.isEnabled(), d.lbl_why.text())
        d.b_write.click()
        self.wait(d)
        self.assertEqual(d._result.state, "done", d.txt_result.toPlainText())
        self.assertNotEqual(self.machine_value(1420, "A4"), before)
        d.b_backup.click()
        self.wait(d)
        d.b_undo.click()
        self.wait(d)
        self.assertEqual(self.machine_value(1420, "A4"), before, d.txt_result.toPlainText())


class TestExperimentItem(Base):
    def test_item_9(self):
        ctx = {"axis": "x", "numbers": [1821, 2023, 1815, 2020, 9999]}
        T.run_item("read", self.client, self.settings, {})
        T.mark(T.record_path(T.root_of(self.settings), CNC_ID), CNC_ID, "read", True)
        r = T.run_item("numbers", self.client, self.settings, ctx)
        text = "\n".join(r["lines"])
        self.assertTrue(r["ok"], text)
        for w in ("N01815", "N02020", "N09999", "取り外しではありません"):
            self.assertIn(w, text)
        self.assertEqual({k for k, v in N.load(self.settings, CNC_ID).items() if v["passed"]}, {"1821/A1", "2023/A1"})
        self.assertEqual(self.wr_calls(), 2)
        self.assertEqual(F.estop_mode(), "estop_only")
        n = self.wr_calls()
        self.assertFalse(T.run_item("numbers", self.client, self.settings, dict(ctx, axis="Q"))["ok"])
        self.assertEqual(self.wr_calls(), n)


if __name__ == "__main__":
    unittest.main()
