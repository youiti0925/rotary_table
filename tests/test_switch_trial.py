# -*- coding: utf-8 -*-
"""G10 の切替の「実機の確かめ」と自動の切替（偽物の機械。2026-12-22）。

通る場合と断られる場合を、最初から最後まで通す。偽物は G10 L52 を読んで、書込許可（SW0100）があれば値を変え、
無ければ P/S アラームを出す。**実機は未確認**（偽物の動きは取説の読みに基づく）。
"""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nd287_app import focas_client as C      # noqa: E402
from nd287_app import focas_ops, power_sequence, switch_auto as A, switch_trial as T, switchbot   # noqa: E402
from fake_client import DirectClient                                                              # noqa: E402

PWE = (100, 0, 0, "PARAMETER WRITE ENABLE")
DS0300 = (300, 10, 1, "APC ALARM")


class Sim(DirectClient):
    """DirectClient に、G10 の実行・モードの表示・リセットを足した偽物。scenario の追加の鍵:
    g10_ignore=True: G10 が走っても値を変えない／ g10_alarms=[...]: 走ったあとにアラームが増える／
    reset_keeps_pwe=True: リセットで SW0100 が消えない"""

    def call(self, cmd, args=None, **kw):
        r = super().call(cmd, args, **kw)
        sc, m = self.lib.sc, self.lib.m
        if cmd == "cycle_start":
            self._exec_program()
        elif cmd == "pmc_set" and (args or {}).get("name") == "mode":
            if r.get("changed") and r.get("held", True):     # 書いて保たれたときだけ、モードの表示が変わる（ラダーが書き戻したら変わらない）
                v = int(m.pmc.get(("G", 43), 0)) & 7
                if v in (0, 1):
                    m.status["aut"] = v
        elif cmd == "reset" and not sc.get("reset_keeps_pwe"):
            m.alarms = [a for a in m.alarms if not (a[0] == 100 and a[1] == 0)]
        return r

    def _exec_program(self):
        m, sc = self.lib.m, self.lib.sc
        n = sc.get("main_prog")
        item = m.programs.get(f"//CNC_MEM/USER/PATH1/O{n}")
        if not item:
            return
        text = item[0].decode("latin-1").replace("\r", "\n")
        lines = [l.strip() for l in text.split("\n") if l.strip()]
        if "G10L52" not in lines:
            return
        pwe = m.params.get((8900, ""), "0")[-1] == "1"            # 書込許可は 8900#0。表示（SW0100）が消えていても書ける
        for l in lines[lines.index("G10L52") + 1:]:
            if l.startswith("G11"):
                break
            mm = re.match(r"N(\d+)(?:P(\d+))?R(\S+)", l)
            if not mm:
                continue
            if not pwe:
                m.alarms.append((301, 3, 0, "PS0301 PARAMETER INPUT"))
                return
            if sc.get("g10_ignore"):
                continue
            no, axis, val = int(mm.group(1)), mm.group(2), mm.group(3)
            m.set_param(no, f"A{axis}" if axis else "", val)
        for a in sc.get("g10_alarms") or []:
            m.alarms.append(tuple(a))


def make(scenario=None, pwe=True, status=None):
    sc = {"alarms": [PWE] if pwe else []}
    sc.update(scenario or {})
    if status:
        sc["status"] = status
        sc.setdefault("pmc", {("G", 43): int(status.get("aut", 0)) & 7})        # つまみの位置と G0043 を合わせておく
    c = Sim(scenario=sc)
    c.lib.m.params[(8900, "")] = "00000001" if pwe else "00000000"
    c.connect()
    return c


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.settings = {"focas_backup_dir": str(self.root / "控え"), "focas_host": "127.0.0.1",
                         "switchbot_roles": {"cnc_off": {"mac": "AA:AA:AA:AA:AA:01"}, "cnc_on": {"mac": "AA:AA:AA:AA:AA:02"}}}
        self.pressed = []
        self.said = []

    def tearDown(self):
        self.tmp.cleanup()

    def ctx(self, client, saved=True, power_ok=True, m00_ok=True):
        def power():
            self.pressed.append("power")
            return power_ok, ["OK 切る", "OK 入れる"] if power_ok else ["NG ボットが未設定"], []
        return {"say": self.said.append, "sleep": lambda s: None, "saved_ok": saved, "power_fn": power, "axis": "X",
                "m00": lambda c: (m00_ok, "M00 から再開できました（偽物）" if m00_ok else "M00 から再開できません（偽物）"),
                "send": lambda data, nums, number: self._send(client, data, number)}

    def _send(self, client, data, number):
        return T.send_program(client, self.settings, data, {number}, number, confirm_overwrite=lambda n: True)

    CNC_ID = "3C7B5D01-49C1F435-5E28C389-6592C486"

    def path(self, client=None):
        return T.record_path(T.root_of(self.settings), self.CNC_ID)

    def run_item(self, item, client, **kw):
        return T.run_item(item, client, self.settings, self.ctx(client, **kw))


class TestTrialPass(Base):
    def test_all_items_pass_in_order_and_are_recorded_per_machine(self):
        c = make(status={"aut": 1})
        for item in T.ITEM_IDS:
            r = self.run_item(item, c)
            self.assertTrue(r["ok"], (item, r["lines"]))
            if item == "bot_power":
                c.connect()                                # 電源を切る前に、つなぎは外してある
        rec = T.load(self.path(c))
        self.assertEqual(T.next_item(rec), "")
        self.assertTrue(all(T.passed(rec, i) for i in T.ITEM_IDS))
        self.assertEqual(rec["cnc_id"], "3C7B5D01-49C1F435-5E28C389-6592C486")
        self.assertEqual(self.pressed, ["power"])
        # ④⑤は同じ値だけを書く: 0020 は元のまま
        self.assertEqual(c.lib.m.params[(20, "")], "9")
        self.assertEqual({w[:2] for w in c.lib.m.writes}, {(20, ""), (1821, "A1")})
        # ⑥のあと SW0100 は消えている
        self.assertFalse(any(a[0] == 100 for a in c.lib.m.alarms))

    def test_read_item_records_signals_and_params(self):
        c = make()
        r = self.run_item("read", c)
        self.assertTrue(r["ok"])
        d = r["detail"]
        self.assertTrue(d["sw0100"])
        self.assertIn("G0043", d["pmc"])
        self.assertIn("8900", d["params"])               # 偽物の機械に無い番号は None（読めません）で残す
        self.assertTrue(any("読めません" in l for l in r["lines"]))
        self.assertEqual({cmd for cmd in c.calls if cmd.startswith("param_write") or cmd in ("reset", "cycle_start", "pmc_set")}, set())

    def test_the_trial_programs_use_g10_l52_and_the_same_value(self):
        c = make(status={"aut": 1})
        self.run_item("read", c)
        self.run_item("m00", c)
        self.run_item("mode", c)
        self.assertTrue(self.run_item("write_same", c)["ok"])
        self.assertTrue(self.run_item("g10_same", c)["ok"])
        prog = c.lib.m.programs["//CNC_MEM/USER/PATH1/O7998"][0].decode("latin-1")
        self.assertIn("G10L52", prog)
        self.assertIn("N00020R9", prog)
        self.assertIn("G11", prog)


class TestIndependent(Base):
    def test_g10_passes_even_when_m00_and_mode_fail(self):
        """つまみに触らないのが G10 の狙い。M00 もモード切替もだめな機械でも、G10 は試せて、結果は全部残る。"""
        c = make({"pmc_ladder_holds": [("G", 43)]}, status={"aut": 1})
        self.assertTrue(self.run_item("read", c)["ok"])
        r2 = self.run_item("m00", c, m00_ok=False)
        r3 = self.run_item("mode", c)
        self.assertFalse(r2["ok"])
        self.assertFalse(r3["ok"])
        self.assertIn("ラダー", " ".join(r3["lines"]))
        self.assertTrue(self.run_item("write_same", c)["ok"])
        self.assertTrue(self.run_item("g10_same", c)["ok"])
        self.assertTrue(self.run_item("reset_sw0100", c)["ok"])
        self.assertTrue(self.run_item("bot_power", c)["ok"])
        rec = T.load(self.path(c))
        self.assertEqual({i: T.passed(rec, i) for i in T.ITEM_IDS},
                         {"read": True, "m00": False, "mode": False, "write_same": True, "g10_same": True,
                          "reset_sw0100": True, "bot_power": True, "split": False, "numbers": False})
        self.assertEqual(len(rec["history"]), 7)                      # だめな結果も履歴に残る
        ok, why = T.auto_allowed({"g10_switch_enabled": True}, rec, self.CNC_ID)
        self.assertTrue(ok, why)                                      # 自動に要る 1・5・6・7 だけで使える

    def test_bot_item_stops_when_no_bot_is_registered(self):
        c = make(status={"aut": 1})
        self.settings["switchbot_roles"] = {}
        self.assertTrue(self.run_item("read", c)["ok"])
        r = self.run_item("bot_power", c)
        self.assertFalse(r["ok"])
        self.assertIn("登録されていません", " ".join(r["lines"]))
        self.assertEqual(self.pressed, [])
        self.settings["power_bot_mode"] = "one"
        r = self.run_item("bot_power", c)
        self.assertIn("入り切り兼用", " ".join(r["lines"]))

    def test_failed_start_after_reset_records_the_signals(self):
        """12-21 の18号機: リセットのあとの起動が効かなかった。信号（G7・G8・F0・F3とアラーム）を記録に残す。"""
        c = make({"st_ignored": True}, status={"aut": 1})
        self.assertTrue(self.run_item("read", c)["ok"])
        r = self.run_item("reset_sw0100", c)
        self.assertFalse(r["ok"])
        self.assertFalse(r["detail"]["started"])
        sig = r["detail"]["signals"]
        for k in ("G0007", "G0008", "G0043", "F0000", "F0003"):
            self.assertIn(k, sig["pmc"])
        self.assertIn("alarms", sig)
        self.assertTrue(any("そのときの信号" in l for l in r["lines"]))
        saved = T.load(self.path(c))["items"]["reset_sw0100"]
        self.assertIn("signals", saved["detail"])


class TestTrialRefuses(Base):
    def test_everything_needs_the_read_item_first_but_nothing_else(self):
        c = make(status={"aut": 1})
        r = self.run_item("g10_same", c)
        self.assertFalse(r["ok"])
        self.assertIn("先に「1 信号と状態を読む」", r["lines"][0])
        self.assertEqual(c.lib.m.writes, [])
        self.assertNotIn("//CNC_MEM/USER/PATH1/O7998", c.lib.m.programs)

    def test_write_same_refuses_when_emergency_stop_is_on_and_writes_nothing(self):
        c = make(status={"aut": 1, "emergency": 1})
        self.run_item("read", c)
        T.mark(self.path(c), c.call("identify")["cnc_id"], "mode", True)
        T.mark(self.path(c), c.call("identify")["cnc_id"], "m00", True)
        r = self.run_item("write_same", c)
        self.assertFalse(r["ok"])
        self.assertEqual(c.lib.m.writes, [])

    def test_write_same_reports_protected_when_write_enable_is_off(self):
        c = make({"pwe_required": True}, pwe=False, status={"aut": 1})
        cid = self.CNC_ID
        for i in ("read", "m00", "mode"):
            T.mark(self.path(c), cid, i, True)
        r = self.run_item("write_same", c)
        self.assertFalse(r["ok"])
        self.assertTrue(any("書込許可" in l for l in r["lines"]), r["lines"])
        self.assertFalse(T.passed(T.load(self.path(c)), "write_same"))

    def test_write_same_stops_when_the_machine_changes_the_value(self):
        c = make({"write_store": {20: "5"}}, status={"aut": 1})
        cid = self.CNC_ID
        for i in ("read", "m00", "mode"):
            T.mark(self.path(c), cid, i, True)
        r = self.run_item("write_same", c)
        self.assertFalse(r["ok"])
        self.assertIn("値が変わっています", r["lines"][-1])

    def test_g10_without_write_enable_records_the_alarm_and_fails(self):
        c = make(pwe=False, status={"aut": 1})
        cid = self.CNC_ID
        for i in T.ITEM_IDS[:4]:
            T.mark(self.path(c), cid, i, True)
        r = self.run_item("g10_same", c)
        self.assertFalse(r["ok"])
        self.assertTrue(any("PS0301" in l for l in r["lines"]), r["lines"])
        self.assertEqual(c.lib.m.params[(20, "")], "9")

    def test_g10_refuses_when_not_in_memory_mode(self):
        c = make(status={"aut": 0})
        cid = self.CNC_ID
        for i in T.ITEM_IDS[:4]:
            T.mark(self.path(c), cid, i, True)
        r = self.run_item("g10_same", c)
        self.assertFalse(r["ok"])
        self.assertIn("メモリ運転", r["lines"][0])
        self.assertNotIn("//CNC_MEM/USER/PATH1/O7998", c.lib.m.programs)

    def test_reset_item_fails_and_says_why_when_sw0100_stays(self):
        c = make({"reset_keeps_pwe": True}, status={"aut": 1})
        cid = self.CNC_ID
        for i in T.ITEM_IDS[:5]:
            T.mark(self.path(c), cid, i, True)
        r = self.run_item("reset_sw0100", c)
        self.assertFalse(r["ok"])
        self.assertFalse(r["detail"]["cleared"])
        self.assertTrue(r["detail"]["started"])
        self.assertIn("書込許可を 0 に戻してから", " ".join(r["lines"]))

    def test_unit_23_shape_goes_through_start_with_write_enable_on(self):
        """23号機 2026-12-23: SW0100 の間 alarm=1・G0043 は書いても戻る・リセットで SW0100 が消えない（3116#2=0）。"""
        c = make({"pmc_ladder_holds": [("G", 43)], "reset_keeps_pwe": True}, status={"aut": 1})
        st = c.call("status")
        self.assertEqual((st["values"]["alarm"], st["text"]["alarm"]), (1, "書込許可のみ（SW0100）"))
        got = {i: T.run_item(i, c, self.settings, self.ctx(c)) for i in ("read", "write_same", "mode", "g10_same", "reset_sw0100")}
        self.assertEqual({i: r["ok"] for i, r in got.items()},
                         {"read": True, "write_same": True, "mode": False, "g10_same": True, "reset_sw0100": False}, got)
        self.assertTrue(got["reset_sw0100"]["detail"]["started"])          # 消えなくても、起動まで進む
        self.assertIn("リセットだけでは消えません", got["reset_sw0100"]["lines"][-1])

    def test_exception_in_the_middle_keeps_lines_and_signals_and_records_failure(self):
        c = make(status={"aut": 1})
        T.run_item("read", c, self.settings, self.ctx(c))
        orig = c.call

        def call(cmd, args=None, **kw):
            if cmd == "prog_select":
                raise C.FocasError("refused", "呼び出しません（試験）")
            return orig(cmd, args, **kw)
        c.call = call
        r = T.run_item("reset_sw0100", c, self.settings, self.ctx(c))
        self.assertFalse(r["ok"])
        text = "\n".join(r["lines"])
        for w in ("リセットします", "SW0100: 消えました", "送る", "呼び出しません（試験）", "そのときの信号", "アラーム:"):
            self.assertIn(w, text)
        it = r["rec"]["items"]["reset_sw0100"]
        self.assertFalse(it["passed"])
        self.assertIn("呼び出しません", it["note"])
        self.assertIn("pmc", it["detail"]["signals"])

    def test_reset_item_needs_sw0100_to_be_showing(self):
        c = make(pwe=False, status={"aut": 1})
        cid = self.CNC_ID
        for i in T.ITEM_IDS[:5]:
            T.mark(self.path(c), cid, i, True)
        r = self.run_item("reset_sw0100", c)
        self.assertFalse(r["ok"])
        self.assertEqual(c.lib.resets if hasattr(c.lib, "resets") else 0, 0)

    def test_bot_power_never_cuts_without_saved_check_or_while_running(self):
        c = make(status={"aut": 1})
        cid = self.CNC_ID
        for i in T.ITEM_IDS[:6]:
            T.mark(self.path(c), cid, i, True)
        r = self.run_item("bot_power", c, saved=False)
        self.assertFalse(r["ok"])
        self.assertEqual(self.pressed, [])
        c2 = make(status={"aut": 1, "run": 3, "motion": 1})
        for i in T.ITEM_IDS[:6]:
            T.mark(self.path(c2), cid, i, True)
        r = self.run_item("bot_power", c2, saved=True)
        self.assertFalse(r["ok"])
        self.assertEqual(self.pressed, [])

    def test_bot_failure_is_recorded_as_not_passed(self):
        c = make(status={"aut": 1})
        cid = self.CNC_ID
        for i in T.ITEM_IDS[:6]:
            T.mark(self.path(c), cid, i, True)
        r = self.run_item("bot_power", c, power_ok=False)
        self.assertFalse(r["ok"])
        self.assertFalse(T.passed(T.load(self.path(c)), "bot_power"))
        self.assertEqual(len([h for h in T.load(self.path(c))["history"] if h["item"] == "bot_power"]), 1)


class TestAutoGate(Base):
    def test_disabled_by_default_and_needs_every_required_item(self):
        from nd287_app.settings import DEFAULTS
        self.assertFalse(DEFAULTS["g10_switch_enabled"])
        rec = {"cnc_id": "X", "items": {}}
        self.assertFalse(T.auto_allowed({"g10_switch_enabled": True}, rec)[0])
        for i in T.REQUIRED_FOR_AUTO:
            rec["items"][i] = {"passed": True}
        self.assertFalse(T.auto_allowed({}, rec)[0])
        self.assertTrue(T.auto_allowed({"g10_switch_enabled": True}, rec, "X")[0])
        self.assertFalse(T.auto_allowed({"g10_switch_enabled": True}, rec, "OTHER")[0])
        rec["items"]["bot_power"]["passed"] = False
        self.assertFalse(T.auto_allowed({"g10_switch_enabled": True}, rec)[0])


class TestSplitTrial(Base):
    """8: 待ち方C を軸なしで試す（2026-12-23。23号機は M00 からアプリで再開できないため）。"""

    def ready(self, scenario=None):
        c = make(scenario, status={"aut": 1})
        self.assertTrue(self.run_item("read", c)["ok"])
        self.started = []
        real = c.call

        def call(cmd, args=None, **kw):
            if cmd == "cycle_start":
                self.started.append(c.lib.sc.get("main_prog"))
            return real(cmd, args, **kw)
        c.call = call
        return c

    def test_two_programs_run_in_order_without_axis_moves(self):
        c = self.ready()
        r = self.run_item("split", c)
        self.assertTrue(r["ok"], r["lines"])
        self.assertEqual(self.started, [7993, 7994])
        self.assertIn("gap", r["detail"])
        self.assertFalse([l for l in T.split_trial_lines() if re.search(r"G0?[01][A-Z]|[XYZABC]-?\d", l.replace("G04X5.", ""))])

    def test_feed_hold_left_sends_and_starts_nothing(self):
        c = self.ready({"pmc": {("G", 8): 0x11, ("G", 43): 1}})
        r = self.run_item("split", c)
        self.assertFalse(r["ok"])
        self.assertIn("起動ボタンを1回押してください", " ".join(r["lines"]))
        self.assertEqual((self.started, c.lib.dwn_n), ([], 0))
        self.assertFalse([w for w in c.lib.pmc_writes if w[1] in (7, 8)])

    def test_when_the_first_start_is_not_confirmed_the_second_is_not_started(self):
        c = self.ready({"st_ignored": True})
        r = self.run_item("split", c)
        self.assertFalse(r["ok"])
        self.assertNotIn(7994, self.started)


class TestAutoSwitch(Base):
    FROM_TO = {1815: {"from": "00000010", "to": "00000000"}, 1821: {"from": "3000", "to": "360000"}}

    def prep(self, scenario=None, enable=True, passed=True, status=None):
        c = make(scenario, status=status or {"aut": 1})
        cid = self.CNC_ID
        # 機械を切替前の値にしておく（軸1）
        c.lib.m.set_param(1815, "A1", "00000010")
        c.lib.m.set_param(1821, "A1", "3000")
        if passed:
            for i in T.ITEM_IDS:
                T.mark(self.path(c), cid, i, True)
        self.settings["g10_switch_enabled"] = enable
        return c

    def ctx2(self, client, **kw):
        ctx = self.ctx(client, **kw)
        ctx["reconnect"] = lambda: self._reconnect(client)
        return ctx

    def _reconnect(self, old):
        self.reconnected = True
        n = Sim(lib=old.lib)
        n.connect()
        return n

    def go(self, c, **kw):
        return A.run(c, self.settings, targets=self.FROM_TO, axis_no=1, to_stage="semi", ctx=self.ctx2(c, **kw))

    def test_full_pass_writes_with_g10_only_and_power_cycles_once(self):
        c = self.prep(status={"aut": 1})
        r = self.go(c)
        self.assertTrue(r["ok"], r["lines"])
        m = c.lib.m
        self.assertEqual(m.params[(1815, "A1")], "00000000")
        self.assertEqual(m.params[(1821, "A1")], "360000")
        self.assertEqual(m.writes, [])                         # FOCAS の書込（cnc_wrparam）は1回も使わない
        self.assertEqual(self.pressed, ["power"])
        prog = m.programs["//CNC_MEM/USER/PATH1/O7996"][0].decode("latin-1")
        self.assertIn("N01815P1R00000000", prog)
        self.assertIn("N01821P1R360000", prog)
        self.assertTrue(Path(r["log"]).exists())
        self.assertTrue(any("リセットで消えました" in l for l in r["lines"]), r["lines"])

    def test_refused_when_disabled_or_not_passed(self):
        c = self.prep(enable=False)
        r = self.go(c)
        self.assertFalse(r["ok"])
        self.assertIn("無効", r["lines"][0])
        self.assertEqual(c.lib.m.programs.get("//CNC_MEM/USER/PATH1/O7996"), None)
        self.settings["focas_backup_dir"] = str(self.root / "控え2")        # 前の確かめの記録を引き継がない
        c = self.prep(passed=False)
        r = self.go(c)
        self.assertFalse(r["ok"])
        self.assertIn("確かめが通っていない", r["lines"][0])
        self.assertEqual(self.pressed, [])

    def test_refused_without_write_enable_or_saved_data_or_when_values_are_unknown(self):
        c = self.prep()
        c.lib.m.alarms = []
        self.assertIn("書込許可", self.go(c)["lines"][-1])
        c = self.prep()
        self.assertIn("保存済み", self.go(c, saved=False)["lines"][-1])
        c = self.prep()
        c.lib.m.set_param(1821, "A1", "1234")
        r = self.go(c)
        self.assertFalse(r["ok"])
        self.assertIn("書きません", r["lines"][-1])
        self.assertNotIn("//CNC_MEM/USER/PATH1/O7996", c.lib.m.programs)
        self.assertEqual(self.pressed, [])

    def test_does_not_cut_power_when_readback_does_not_match(self):
        c = self.prep({"g10_ignore": True})
        r = self.go(c)
        self.assertFalse(r["ok"])
        self.assertEqual(r["stage"], "4")
        self.assertEqual(self.pressed, [])
        self.assertIn("電源は切りません", r["lines"][-1])

    def test_does_not_cut_power_when_another_alarm_appears(self):
        c = self.prep({"g10_alarms": [(1, 6, 1, "SV0001 OVERLOAD")]})
        r = self.go(c)
        self.assertFalse(r["ok"])
        self.assertEqual(self.pressed, [])

    def test_power_failure_stops_and_says_values_are_written(self):
        c = self.prep()
        r = self.go(c, power_ok=False)
        self.assertFalse(r["ok"])
        self.assertEqual(r["stage"], "5")
        self.assertIn("値は書けています", r["lines"][-1])

    def test_unsupported_value_is_not_written(self):
        with self.assertRaises(ValueError):
            A.build_entries({1815: {"from": "001*0000", "to": "001*0000"}}, 1)
        with self.assertRaises(ValueError):
            A.build_entries({1821: {"from": "1", "to": "abc"}}, 1)


class TestPowerBots(unittest.TestCase):
    def deps(self, up):
        log = []
        state = {"up": True}

        def press(role):
            log.append(role)
            state["up"] = not state["up"]
            return True, "押しました"
        return {"press": press, "focas_up": lambda: state["up"], "now": lambda: 0.0 if not log else float(len(log)),
                "sleep": lambda s: None}, log

    def test_two_bots_press_off_then_on(self):
        d, log = self.deps(True)
        t = {"down_wait": 5.0, "up_wait": 5.0, "poll": 0.0, "off_pause": 0.0}
        ok, _ = power_sequence.cnc_power_cycle(d, t)
        self.assertTrue(ok)
        self.assertEqual(log, ["cnc_off", "cnc_on"])

    def test_one_bot_presses_the_same_switch_twice(self):
        d, log = self.deps(True)
        t = {"down_wait": 5.0, "up_wait": 5.0, "poll": 0.0, "off_pause": 0.0}
        ok, _ = power_sequence.cnc_power_cycle(d, t, one_button=True)
        self.assertTrue(ok)
        self.assertEqual(log, ["cnc_power", "cnc_power"])

    def test_power_mode_and_roles(self):
        self.assertEqual(switchbot.power_mode({}), "two")
        self.assertEqual(switchbot.power_roles({}), ("cnc_off", "cnc_on"))
        self.assertEqual(switchbot.power_roles({"power_bot_mode": "one"}), ("cnc_power", "cnc_power"))
        s = {"switchbot_roles": {"cnc_power": {"mac": "AA:BB:CC:DD:EE:FF"}}}
        self.assertTrue(switchbot.role_configured(s, "cnc_power"))
        self.assertEqual(switchbot.duplicate_macs(s), [])
        ok, msg = switchbot.press_role(dict(s, switchbot_dry_run=True), "cnc_power")
        self.assertTrue(ok)
        self.assertIn("空打ち", msg)


if __name__ == "__main__":
    unittest.main()
