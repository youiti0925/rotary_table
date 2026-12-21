import unittest
from nd287_app import lan_check as L


def A(name, up, *ips):
    return {"name": name, "up": up, "ips": list(ips)}


class TestDiagnose(unittest.TestCase):
    def test_cable_unplugged(self):
        d = L.diagnose(["192.168.1.1"], adapter_list=[A("イーサネット 3", False, "192.168.1.2"), A("Wi-Fi", True, "10.0.0.5")])
        self.assertEqual(d["kind"], "pc_cable")
        self.assertIn("LAN ケーブルが抜けています", d["title"])
        self.assertIn("イーサネット 3", d["lines"][0])

    def test_usb_adapter_without_address(self):
        d = L.diagnose(["192.168.1.1"], adapter_list=[A("USB GbE Family Controller", False)])
        self.assertEqual(d["kind"], "pc_cable")

    def test_no_such_net(self):
        d = L.diagnose(["192.168.1.1"], adapter_list=[A("Wi-Fi", True, "10.0.0.5")])
        self.assertEqual(d["kind"], "pc_net")

    def test_pc_side_alive_machine_silent(self):
        d = L.diagnose(["192.168.1.1"], adapter_list=[A("イーサネット 3", True, "192.168.1.2")], ping_fn=lambda h: False)
        self.assertEqual(d["kind"], "no_ping")

    def test_ping_ok_port_closed(self):
        d = L.diagnose(["192.168.1.1"], adapter_list=[A("イーサネット 3", True, "192.168.1.2")], ping_fn=lambda h: True)
        self.assertEqual(d["kind"], "no_port")

    def test_cannot_tell(self):
        self.assertEqual(L.diagnose(["192.168.1.1"], adapter_list=None if False else [])["kind"], "pc_net")
        self.assertEqual(L.diagnose([], adapter_list=[])["kind"], "unknown")


if __name__ == "__main__":
    unittest.main()
