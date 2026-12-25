# -*- coding: utf-8 -*-
"""DS0300 が出たまま送る・起動する頁に、一文だけ出す（2026-12-25）。止める所は足さない。偽の機械。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_client import DirectClient                      # noqa: E402


class Ds0300Note(unittest.TestCase):
    def test_check_program_send_returns_alarms(self):
        from nd287_app import focas_ops, fanuc
        c = DirectClient({"alarms": [[300, 10, 1, "APC ALARM: NEED ZRN"]]})
        c.connect()
        r = focas_ops.check_program_send(c, fanuc.nc_bytes("%\nO7900\nM30\n%\n"), fanuc.DEFAULT_EOB, folder="//CNC_MEM/USER/PATH1/", cnc_id="", backup_info=None,
                                         allowed=("SW0100", "DS0300@1"))
        self.assertEqual([a["code"] for a in r["alarms"]], ["DS0300"])

    def test_note_sources_present(self):
        root = Path(__file__).resolve().parent.parent / "nd287_app"
        self.assertIn("DS0300（APC アラーム: 原点復帰が要る）", (root / "easy_machine_in_ui.py").read_text(encoding="utf-8"))
        self.assertIn("DS0300（APC アラーム: 原点復帰が要る）", (root / "easy_mode.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
