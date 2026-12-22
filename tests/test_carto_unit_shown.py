"""通しの窓の右上の号機は、つないだ時に機械を読んで決めた物だけを出す（2026-12-22 ゆうさん）。
本物の会社PCで、35号機がつながっているのに、IP に結び付けた古い設定で「18号機 192.168.1.1」と出た。"""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nd287_app import carto_dialog as D, carto_unit, controllers, master_seed

CTL = controllers.parse_controllers(master_seed.SEED_CSV)
AMR = {"10A": 15, "20A": 25, "40A": 45, "80A": 85, "160A": 165}


class FakeFocas:
    """unit 号機の 2165 を返す偽物の機械。"""

    def __init__(self, unit, cnc_id="", cnc_type="0i-F Plus"):
        self.ctl = next(c for c in CTL if str(c.unit) == str(unit))
        self.cnc_id, self.cnc_type = cnc_id, cnc_type

    def call(self, name, args=None, **kw):
        if name == "identify":
            return {"cnc_id": self.cnc_id, "cnc_type": self.cnc_type, "axis_names": self.ctl.axes()}
        if name == "param_read_many":
            out = []
            for it in args["items"]:
                k = int(it["label"][1:])
                ax = self.ctl.axes()[k - 1]
                out.append({"ok": True, "no": it["no"], "label": it["label"], "value": AMR[self.ctl.caps[ax]]})
            return {"items": out}
        return {}


class TestUnitIsReadNotGuessedFromIp(unittest.TestCase):
    def test_unit_35_wins_over_old_ip_setting(self):
        got = carto_unit.read_unit(FakeFocas("35"), {}, CTL)
        self.assertEqual(got["unit"], "35")

    def test_unreadable_machine_shows_no_unit(self):
        class Dead:
            def call(self, *a, **k):
                raise RuntimeError("つながらない")
        got = carto_unit.read_unit(Dead(), {}, CTL)
        self.assertEqual(got["unit"], "")

    def test_wrapper_does_not_use_ip_setting_for_another_machine(self):
        s = {"focas_host": "192.168.1.1", "focas_unit_by_host": {"192.168.1.1": "18"}}
        c35 = D._UnitByHostClient(FakeFocas("35"), s, unit="35", units=["35"])
        self.assertEqual(c35.call("identify")["cnc_id"], "号機35@192.168.1.1")   # CNC ID が空でも、読んだ号機を使う
        undecided = D._UnitByHostClient(FakeFocas("35"), s, unit="", units=[])
        self.assertEqual(undecided.call("identify")["cnc_id"], "")                # 決まらない時は IP の設定で号機を決めない
        listed = D._UnitByHostClient(FakeFocas("18"), s, unit="", units=["18", "19"])
        self.assertEqual(listed.call("identify")["cnc_id"], "号機18@192.168.1.1")  # 読んだ候補に入っている時だけ人が決めた号機を使う

    def test_dialog_chip(self):
        from PySide6 import QtWidgets
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        s = {"focas_host": "192.168.1.1", "focas_unit_by_host": {"192.168.1.1": "18"}}
        d = D.CartoRunDialog(None, s, "M", "1")
        self.assertNotIn("18号機", d._chip_text(""))                  # 古い設定があっても、つなぐ前に号機は出さない
        self.assertEqual(d._chip_text(""), "192.168.1.1")
        d._machine_unit = carto_unit.read_unit(FakeFocas("35"), s, CTL)["unit"]
        self.assertEqual(d._chip_text("つながっています"), "35号機 192.168.1.1 つながっています")
        d.close()


if __name__ == "__main__":
    unittest.main()
