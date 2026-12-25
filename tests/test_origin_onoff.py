# -*- coding: utf-8 -*-
"""原点確立 ON/OFF（1005 の #0 ZRN）。偽物の機械だけ。
OFF（初め）: 書く 1005 の ZRN を 1 にする＝原点復帰なしで自動運転できる。ON: 製品の値のまま。"""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
REPO = HERE.parent

from test_focas_write_dialog import WriteDialogBase, PWE, setUpModule, tearDownModule     # noqa: E402,F401


def _basic():
    return (REPO / "tests/fixtures/F27BASIC_real.PRM").read_bytes().decode("cp932", errors="replace")


class TestPrepare(unittest.TestCase):
    def rows(self, origin):
        from nd287_app import param_build as P
        r = P.prepare(_basic(), None, axis=None, axis_values={1: {"1005": "'******10", "1815": "'00100010"}}, origin=origin)
        return {str(x[0]): x[3] for x in r["rows"]}

    def test_off_sets_zrn_on_the_measured_axis_only(self):
        self.assertEqual(self.rows("off")["1005"], "11000011")      # 製品 ******10 の #0 を 1 に（ほかのビットは機械のまま）

    def test_on_and_none_keep_the_product_value(self):
        self.assertEqual(self.rows("on")["1005"], "11000010")
        self.assertEqual(self.rows(None)["1005"], "11000010")

    def test_off_adds_the_row_even_if_product_has_no_1005(self):
        from nd287_app import param_build as P
        r = P.prepare(_basic(), None, axis=None, axis_values={1: {"1815": "'00100010"}}, origin="off")
        self.assertEqual({str(x[0]): x[3] for x in r["rows"]}.get("1005"), "11000001")   # 機械が元から ZRN=1 なら、書く差は無い


class TestApc(unittest.TestCase):
    def test_off_also_writes_1815_bit5_as_0_and_on_keeps_it(self):
        from nd287_app import param_build as P
        def v(o):
            r = P.prepare(_basic(), None, axis=None, axis_values={1: {"1815": "'00100010"}}, origin=o)
            return {str(x[0]): x[3] for x in r["rows"]}["1815"]
        self.assertEqual(v("off"), "00000010")        # #5(APC)=0: 原点確立しない（DS0300 を出さない）
        self.assertEqual(v("on"), "00100010")

    def test_readback_accepts_a_human_changed_bit5_only_when_off(self):
        from nd287_app import easy_machine_in as M
        it = {"no": 1815, "new": "00100000"}
        self.assertTrue(M.apz_tolerant_same(it, "00000000", off=True))      # 書くと #5 が 1 に戻る版: 人が機械で 0 にした
        self.assertFalse(M.apz_tolerant_same(it, "00000000"))
        self.assertFalse(M.apz_tolerant_same(it, "00000010", off=True))     # #1 が違えば合っていない
        self.assertFalse(M.apz_tolerant_same(it, "00100000", off=False))


class TestOwnAllowed(unittest.TestCase):
    def test_off_allows_ds0300_on_the_measured_axis_even_without_a_1815_row_and_on_does_not(self):
        from nd287_app import focas_ops
        from nd287_app.easy_machine_in_ui import MachineInPanel as P
        focas_ops.OWN_APC.clear()

        class Stub:
            job, rd, _own_apc = None, None, ()
            rows = [{"axis": "X"}]
            _own_allowed = P._own_allowed

            def __init__(self, mode):
                self.mode = mode

            def _origin_now(self):
                return self.mode, ""
        self.assertEqual(Stub("off")._own_allowed(), ("DS0300@1",))
        self.assertEqual(Stub("on")._own_allowed(), ())


class TestDialog(WriteDialogBase):
    VALUES = {"1005": "'******10"}

    def test_default_off_writes_zrn_1_and_on_keeps_product_and_restore_brings_1005_back(self):
        import copy
        from PySide6 import QtWidgets
        from nd287_app import param_build as P
        import nd287_app.gui as G
        parent = QtWidgets.QWidget()
        parent.origin_mode = "off"
        self.addCleanup(parent.deleteLater)
        m = self.client.lib.m                              # 偽の機械に 1005 を足す（原点復帰が要る値 11000010）
        m.types[1005] = m.types[1815]
        m.param_dat = m.param_dat.replace(b"\n%", b"\nN01005Q1" + b"".join(b"A%dP11000010" % k for k in range(1, 13)) + b" \n%", 1)
        for k in range(1, 13):
            m.params[(1005, f"A{k}")] = "11000010"

        def plan_fn(raw, zero_scope="product", keep_motor=False, axis=None):
            return P.prepare(raw, self.VALUES, axis=axis or 4, reference="", zero_params=("1850", "1851", "1852"),
                             zero_scope=zero_scope, origin=getattr(parent, "origin_mode", "off"))
        d = G.FocasWriteDialog(parent, self.settings, plan_fn, client_factory=lambda s: self.client)
        d._timer.setInterval(600000)
        d.warnings = []
        d._warn = lambda t, x: d.warnings.append((t, x))
        d._info = lambda t, x: d.warnings.append((t, x))
        d.show()
        self.dialogs.append(d)
        self.go(d)
        self.assertEqual(d._origin_mode()[0], "off")
        self.assertFalse(d.chk_origin.isChecked())
        mode_off = [r for r in self.rows(d) if "1005" in r[0] or "01005" in r[0]]
        self.assertTrue(mode_off, self.rows(d))
        self.assertIn("11000011", " ".join(mode_off[0]))
        # 1815 と同じ型（ビット・軸型）は、実機では書いたことがある型
        keys = sorted(d._wplan["unverified"])
        self.assertTrue(keys, "型の確かめが要るはず")
        from nd287_app import focas_ops
        for k in keys:
            focas_ops.add_verified_kind(self.settings, d._ident.get("family") or "", k)
        d._build_plan()
        self.wait(d)
        d.b_write.click()                                  # OFF のまま書く → 機械の 1005 は ZRN=1
        self.wait(d)
        self.assertEqual(self.machine_value(1005, "A4"), "11000011")
        d.b_undo.click()                                   # 元に戻す → 1005 も控えの値に戻る
        self.wait(d)
        self.assertEqual(self.machine_value(1005, "A4"), "11000010")
        d._rewrite_blocked = False
        d.chk_origin.setChecked(True)                      # ON → 製品の値のまま（#0=0）
        self.wait(d)
        self.assertEqual(d._origin_mode()[0], "on")
        new_on = [r for r in self.rows(d) if "1005" in r[0] or "01005" in r[0]]
        self.assertEqual(new_on, [])                       # ON: 製品の値 ******10 は機械と同じなので書かない（ZRN=0 のまま）


if __name__ == "__main__":
    unittest.main()
