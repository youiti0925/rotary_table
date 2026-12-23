# -*- coding: utf-8 -*-
import tempfile
import unittest
from unittest import mock

from nd287_app import experiment_ops as E


class FakeClient:
    def __init__(self, pmc=None, set_result=None):
        self.pmc = pmc or {}
        self.calls = []
        self.set_result = set_result

    def call(self, cmd, args=None, **kw):
        self.calls.append((cmd, args))
        if cmd == "status":
            return {"values": {"aut": 1, "run": 0, "motion": 0, "emergency": 0, "alarm": 0}, "text": {"aut": "メモリ"}}
        if cmd == "pmc_read":
            return {"bytes": [self.pmc.get((args["area"], args["start"]), 0)]}
        return self.set_result


class TestFocasStart(unittest.TestCase):
    def test_connects_starts_and_closes(self):
        closed = []

        class C(FakeClient):
            def start(self):
                pass

            def close(self):
                closed.append(1)

        c = C(set_result={"address": "G0007.2", "seen_on": True, "started": True})
        ok, msg = E.focas_cycle_start({"focas_host": "h"}, lambda s: c)
        self.assertTrue(ok, msg)
        self.assertEqual([x for x, _ in c.calls], ["connect", "cycle_start"])
        self.assertEqual(closed, [1])

    def test_failure_is_a_message_not_an_exception(self):
        def boom(s):
            raise RuntimeError("つながりません")
        self.assertEqual(E.focas_cycle_start({}, boom), (False, "つながりません"))


class TestOps(unittest.TestCase):
    def test_snapshot_reads_only_and_records_knob(self):
        c = FakeClient({("G", 43): 1})
        row, lines = E.read_snapshot(c, "メモリ運転")
        self.assertEqual(row["pmc"]["G0043"], 1)
        self.assertTrue(any("00000001" in l and "G0043" in l for l in lines))
        self.assertEqual({cmd for cmd, _ in c.calls}, {"status", "pmc_read"})

    def test_mode_and_start_always_send_approval_and_report_failure(self):
        c = FakeClient(set_result={"changed": True, "before": 0, "after": 0, "held": False,
                                   "aut_before": 0, "aut_after": 0})
        ok, msg = E.set_mode(c, 1)
        self.assertFalse(ok)
        self.assertIn("保たれません", msg)
        self.assertEqual(c.calls[-1], ("pmc_set", {"name": "mode", "value": 1, "approved": True}))
        c = FakeClient(set_result={"address": "G0007.2", "seen_on": False, "started": False})
        ok, msg = E.cycle_start(c)
        self.assertEqual(c.calls[-1], ("cycle_start", {"confirm": "CYCLE_START_ST"}))
        self.assertFalse(ok)
        self.assertIn("始まっていません", msg)

    def test_power_cycle_uses_roles_and_stops_without_bot(self):
        pressed = []
        ok, log = E.power_cycle({"focas_host": "127.0.0.1", "focas_port": 1}, press=lambda r: (pressed.append(r) or (False, "未設定")))
        self.assertFalse(ok)
        self.assertEqual(pressed, ["cnc_off"])

    def test_save_record(self):
        with tempfile.TemporaryDirectory() as d:
            p = E.save_record([{"a": 1}], d)
            self.assertTrue(p.endswith(".json"))


if __name__ == "__main__":
    unittest.main()


class TestSelect(unittest.TestCase):
    def test_select_reports(self):
        c = FakeClient(set_result={"selected": True, "before": {"main": 1}, "after": {"main": 7920}})
        self.assertTrue(E.select_program(c, 7920)[0])
        self.assertEqual(c.calls[-1], ("prog_select", {"number": 7920, "approved": True}))
        c = FakeClient(set_result={"selected": False, "before": {"main": 1}, "after": {"main": 1}})
        self.assertFalse(E.select_program(c, 7920)[0])


class TestRestartCheck(unittest.TestCase):
    def test_write_enable_alone_after_restart_is_not_a_failure(self):
        for text, ok in (("書込許可のみ（SW0100）", True), ("アラーム", False)):
            c = mock.Mock()
            c.call.side_effect = lambda cmd, args=None, text=text: (
                {"text": {"alarm": text, "emergency": "なし"}} if cmd == "status" else {"alarms": [{"code": "SV0417", "text": "x"}]})
            seen = {}
            with mock.patch.object(E.power_sequence, "restart_and_check",
                                   side_effect=lambda deps, **kw: seen.update(deps["read_state"]()) or (True, [], [])):
                E.restart_check({}, lambda: c)
            self.assertEqual(seen["alarm"] == "なし", ok, text)
            self.assertTrue(any("8900#0" in n for n in seen["notes"]))
            self.assertEqual(any("書込可の表示" in n for n in seen["notes"]), ok)

    def test_pwe_is_read_from_the_last_bit(self):
        for raw, want in (("00000001", 1), ("00000000", 0), (None, None)):
            c = mock.Mock()
            c.call.return_value = {"value": raw}
            self.assertEqual(E.read_pwe(c), want)
        c.call.side_effect = RuntimeError
        self.assertIsNone(E.read_pwe(c))

    def test_whole_restart_passes_with_only_write_enable_showing(self):
        for text, ok in (("書込許可のみ（SW0100）", True), ("アラーム", False)):
            log = []
            deps = {"read_state": lambda t=text: {"alarm": "なし" if ok else t, "emergency": "なし", "alarms": [] if ok else ["SV0417"],
                                                  "notes": ["書込可の表示"]}}
            with mock.patch.object(E.power_sequence, "cnc_power_cycle", return_value=(True, log)):
                got = E.power_sequence.restart_and_check(deps)
            self.assertEqual(got[0], ok)
            self.assertIn("書込可の表示", got[1])

    def test_pressing_failure_stops(self):
        ok, log, todo = E.restart_check({"focas_host": "127.0.0.1", "focas_port": 1},
                                        lambda: None, press=lambda r: (False, "未設定"))
        self.assertFalse(ok)
