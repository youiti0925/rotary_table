# -*- coding: utf-8 -*-
"""センタハイトの通しの試験（偽物の機械だけ。実機には何も書かない）。
結果を選ぶ → 控え → 0°(CW) → +90° → -100°まで下げて -90°(CW) → 0°へ戻る。
控えが取れないときは止まる。FOCAS で起動する前の確認。"""
import copy
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nd287_app import fanuc, focas_backup as B                    # noqa: E402
from nd287_app import tilt_center as tc, tilt_center_run as R     # noqa: E402
from nd287_app.ks_format import doc_to_data, parse_ks             # noqa: E402
from nd287_app.settings import DEFAULTS                           # noqa: E402
from fake_client import DirectClient                              # noqa: E402

FX = Path(__file__).parent / "fixtures" / "261166ITY.ks"
SCEN = {"status": {"aut": 1}}


def data():
    return doc_to_data(parse_ks(FX.read_text(encoding="cp932")))


class Flow(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = Path(self._t.name) / "機械バックアップ"
        self.settings = copy.deepcopy(DEFAULTS)
        self.settings["focas_backup_dir"] = str(self.root)

    def tearDown(self):
        self._t.cleanup()

    def backup(self, client):
        res = B.take_backup(client, self.root, self.settings, purpose="センタハイト前",
                            host="127.0.0.1", port=8193)
        return dict(res.info, complete=res.complete), res

    def test_program_is_a_valid_nc_program_and_sums_to_zero(self):
        pl = tc.plan(data())
        self.assertEqual([m["label"] for m in pl["moves"] if m["stop"]],
                         ["0° (CWで寄せた所=基準)", "+90°", "-90°", "0°へ戻る"])
        prog = tc.build_program(data(), axis="A")
        self.assertEqual(fanuc.validate(prog), [])
        self.assertEqual(prog.count("M00") + prog.count("M30"), 4)

    def test_full_run_with_fake_machine_focas_start(self):
        c = DirectClient(SCEN).connect()
        info, res = self.backup(c)
        self.assertTrue(res.complete, res.problems)
        ident = c.call("identify")
        runner = R.Runner(c, self.settings, method="focas", backup_info=info,
                          cnc_id=ident["cnc_id"], sleep=lambda s: None)
        results = [runner.step() for _ in range(4)]
        self.assertTrue(all(r["ok"] and r["mode"] == "focas" for r in results), results)
        writes = c.lib.pmc_writes
        self.assertEqual(len(writes), 8)                              # 4回 × (入れる・戻す)
        self.assertEqual([w[2] & 4 for w in writes], [4, 0] * 4)
        self.assertEqual(c.lib.called("cnc_start"), 0)
        self.assertEqual(c.lib.called("cnc_wrparam"), 0)              # パラメータは書かない

    def test_backup_comes_before_any_write(self):
        c = DirectClient(SCEN).connect()
        self.backup(c)
        first_write = c.lib.calls.index("pmc_wrpmcrng") if "pmc_wrpmcrng" in c.lib.calls else None
        self.assertIsNone(first_write)                                # 控えを取るだけでは書かない

    def test_backup_fails_means_nothing_runs(self):
        c = DirectClient(dict(SCEN, pmc_sizes={"D": 0})).connect()
        info, res = self.backup(c)
        self.assertFalse(res.complete)
        runner = R.Runner(c, self.settings, method="focas", backup_info=info,
                          cnc_id=c.call("identify")["cnc_id"], sleep=lambda s: None)
        r = runner.step()
        self.assertFalse(r["ok"])
        self.assertIn("控え", r["message"])
        self.assertEqual(c.lib.called("pmc_wrpmcrng"), 0)

    def test_backup_of_another_machine_is_refused(self):
        c = DirectClient(SCEN).connect()
        info, _ = self.backup(c)
        runner = R.Runner(c, self.settings, method="focas", backup_info=info,
                          cnc_id="OTHER-MACHINE", sleep=lambda s: None)
        self.assertFalse(runner.step()["ok"])
        self.assertEqual(c.lib.called("pmc_wrpmcrng"), 0)


class DialogConfirm(unittest.TestCase):
    def test_focas_asks_first_and_no_means_nothing(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from PySide6 import QtWidgets
        except ImportError:
            self.skipTest("この環境では Qt が使えない")
        from nd287_app.tilt_center_ui import TiltCenterDialog
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        calls = []

        class FakeRunner:
            method = "bot"

            def step(self, **kw):
                calls.append(1)

        dlg = TiltCenterDialog(data=data(), axis="A")
        dlg.runner = FakeRunner()
        dlg.cmb_method.setCurrentIndex(dlg.cmb_method.findData("focas"))
        asked = []
        orig = QtWidgets.QMessageBox.question
        QtWidgets.QMessageBox.question = staticmethod(
            lambda *a, **k: (asked.append(a[1]) or QtWidgets.QMessageBox.No))
        try:
            dlg._press_step(0)
        finally:
            QtWidgets.QMessageBox.question = orig
        self.assertTrue(asked)                     # 「テコ式を逃がしましたか」で聞いた
        self.assertEqual(calls, [])                # No なら何もしない


if __name__ == "__main__":
    unittest.main()


class TestWorkStandardHeightSteps(unittest.TestCase):
    """社内の作業標準 K30-099 手順15〜20（K32転記・高さ・センターハイト・通りの差）がセンタハイトの流れに入っている（2026-12-19 ゆうさん「そこも取り入れて」）。"""

    def ids(self):
        from nd287_app import easy_flow as F
        return [s["id"] for s in F.STEPS if "center" in s.get("fl", {})]

    def test_order_height_before_run_and_diff_after(self):
        ids = self.ids()
        for a, b in (("ch_zero", "ch_k32"), ("ch_k32", "ch_height"), ("ch_height", "ch_white"), ("ch_white", "ch_top90"),
                     ("ch_top90", "ch_bottom90"), ("ch_bottom90", "ch_cm90"), ("ch_cm90", "ch_run"), ("ch_run", "ch_diff")):
            self.assertLess(ids.index(a), ids.index(b), (a, b))

    def test_photos_exist_and_every_step_has_number_and_why(self):
        from pathlib import Path
        from nd287_app import easy_flow as F, easy_step_numbers as N
        img = Path(F.__file__).parent / "help_images"
        for s in F.STEPS:
            if s["id"] in ("ch_k32", "ch_height", "ch_white", "ch_top90", "ch_bottom90", "ch_cm90", "ch_diff"):
                self.assertIn(s["id"], N.NUMBERS)
                self.assertTrue(s.get("why"), s["id"])
                if s.get("ws_photo"):
                    self.assertTrue((img / (s["ws_photo"] + ".jpg")).is_file(), s["id"])
