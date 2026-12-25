# -*- coding: utf-8 -*-
"""書き試しが自分で出した DS0300 では、続けて書く・プログラムを送るを止めない。前からあった DS0300 は止める（2026-12-25）。
偽物の機械（書くと DS0300 が出る形）。実機は未確認。"""
import os
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nd287_app import easy_backlash as EB            # noqa: E402
from nd287_app import easy_machine_in as M           # noqa: E402
from test_easy_backlash import TestWrite as _Base    # noqa: E402
from nd287_app import focas_ops as O                 # noqa: E402

DS300_X = [300, 10, 1, "APC ALARM: NEED REF RETURN"]


def setUpModule():
    O.set_estop_mode("released_only")


def tearDownModule():
    O.set_estop_mode("estop_only")


class TestTrialOwnApc(_Base):
    scenario = {"alarms": [], "write_alarms": {1851: [DS300_X]}}
    locals().update({k: None for k in dir(_Base) if k.startswith("test_")})

    def mk_job(self):
        names = self.names()
        return EB.plan_job(self.bk(), self.settings, {names[0][:1]: {"1851": "12"}}, names, unit="23", host="127.0.0.1", port=8193)

    def test_own_ds0300_from_the_trial_does_not_stop_the_write(self):
        job = self.mk_job()
        self.assertTrue(job["verify_keys"])
        tr = M.run_trial(self.client, self.settings, job, ignore_unit="23")
        self.assertEqual(tr["state"], "ok", tr["text"])
        self.assertEqual(job.get("trial_own_codes"), ["DS0300"])
        res = M.run_write(self.client, self.settings, job, ignore_unit="23")
        self.assertEqual(res["state"], "done", res["text"])
        self.assertEqual(M.own_apc_allowed(job), ("DS0300@1",))            # プログラムを送る時も、書いた軸の分だけ止めない

    def test_old_ds0300_still_stops(self):
        self.m.alarms += [tuple(DS300_X)]
        job = self.mk_job()
        tr = M.run_trial(self.client, self.settings, job, ignore_unit="23")
        self.assertEqual(tr["state"], "not_ready")
        self.assertIn("DS0300", tr["text"])


if __name__ == "__main__":
    unittest.main()
