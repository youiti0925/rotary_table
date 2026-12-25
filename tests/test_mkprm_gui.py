# -*- coding: utf-8 -*-
"""セミクロの .prm でフルクロを選んだ時、csv から計算したフルクロの値に重ねる（gui の _derive_full / _apply_derived_full）。"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from nd287_app import gui, prm_format                           # noqa: E402
from test_mkprm_calc import ROWS, SEMI, FULL                    # noqa: E402


class Stub:
    _normal = True
    _wkind = "フル・スケール付き"


def prm_text(values, seiban="50099999"):
    head = "[Header]\nModel=RTV-223,SC\nSeiban=%s\n[Parameters]\n" % seiban
    return head + "".join(f'"{n}","A1","","","{v}",""\n' for n, v in values.items())


class T(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        (self.d / "data").mkdir(); (self.d / "csv").mkdir()
        (self.d / "csv" / "26H5050099999.csv").write_bytes("\r\n".join(f"{a},{b}" for a, b in ROWS).encode("cp932"))
        (self.d / "data" / "R50099999.prm").write_text("x", encoding="cp932")
        self.f = {"path": str(self.d / "data" / "R50099999.prm"), "kind": "回転", "meta": {"system": "FANUC"}}

    def ptext(self, vals):
        import test_mkprm_gui as me
        return me.prm_text(vals)

    def test_semi_prm_gets_full(self):
        orig = gui.prm_format.iter_params
        gui.prm_format.parse_prm = gui.prm_format.parse_prm
        fake = [(n, v, "", "") for n, v in SEMI.items()]
        gui.prm_format.iter_params = lambda doc: iter(fake)
        try:
            d = gui.ParamWizardDialog._derive_full(Stub(), self.f, "x")
        finally:
            gui.prm_format.iter_params = orig
        self.assertTrue(d and d["ok"], d)
        new, chg = gui.ParamWizardDialog._apply_derived_full(Stub(), {"1815": "'00100000", "1821": "2000"}, d)
        self.assertEqual(new["1815"], "'00100010")
        self.assertEqual(new["1821"], "45000")
        self.assertEqual(new["2209"], "*1******")

    def test_not_full_choice_or_no_csv(self):
        s = Stub(); s._wkind = "セミ・モーター"
        self.assertIsNone(gui.ParamWizardDialog._derive_full(s, self.f, "x"))
        (self.d / "csv" / "26H5050099999.csv").unlink()
        d = gui.ParamWizardDialog._derive_full(Stub(), self.f, "x")
        self.assertFalse(d["ok"])
        self.assertEqual(d["values"], {})


if __name__ == "__main__":
    unittest.main()
