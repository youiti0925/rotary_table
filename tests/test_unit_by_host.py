import unittest

from nd287_app.carto_dialog import _UnitByHostClient


class _C:
    def __init__(self, cid):
        self.cid = cid

    def call(self, name, *a, **kw):
        return {"cnc_id": self.cid, "x": 1}


class TestUnitByHost(unittest.TestCase):
    def test_no_cnc_id_uses_unit_at_host_only_when_decided(self):
        s = {"focas_host": "192.168.1.1", "focas_unit_by_host": {"192.168.1.1": "18"}}
        assert _UnitByHostClient(_C(None), s).call("identify")["cnc_id"] == "号機18@192.168.1.1"
        # IP が決めた物と違う → 今までどおり（CNC ID なし）
        s2 = {"focas_host": "192.168.1.9", "focas_unit_by_host": {"192.168.1.1": "18"}}
        assert not _UnitByHostClient(_C(None), s2).call("identify")["cnc_id"]
        # 決めていない
        assert not _UnitByHostClient(_C(None), {"focas_host": "192.168.1.1"}).call("identify")["cnc_id"]
        # CNC ID が読める機械は何もしない
        assert _UnitByHostClient(_C("AB-CD"), s).call("identify")["cnc_id"] == "AB-CD"
        # identify 以外は素通し
        assert _UnitByHostClient(_C(None), s).call("status") == {"cnc_id": None, "x": 1}
