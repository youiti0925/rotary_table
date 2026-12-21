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


class TestDownloadRefusedWhere(unittest.TestCase):
    """機械が cnc_download4 を断ったとき、どのバイト・どの行かが文に出る。"""

    def test_message_has_position_and_lines(self):
        from nd287_app import focas_client, focas_helper
        data = b"%\n\r\rO7920(X)\n\r\rG91\n\r\r" + b"G01Z5.F360.\n\r\r" * 3 + b"%\n\r\r"
        d = focas_helper._where_in(data, 0, 1280)
        self.assertEqual((d["at"], d["total"]), (0, len(data)))
        self.assertIn("O7920(X)", d["near"])
        err = {"kind": "focas", "func": "cnc_download4", "rc": 5, "name": "EW_DATA", **d}
        text, _hint = focas_client.describe(err)
        self.assertIn("データ不正", text)
        self.assertIn("O7920(X)", text)


class TestProgramCountFull(unittest.TestCase):
    """18号機（登録72本・残り0）: 「データ不正」と断られたら登録数がいっぱいだと大きく言う。"""

    class Client:
        def __init__(self, remaining, fail=False):
            self.remaining, self.fail = remaining, fail

        def call(self, name, args=None):
            if name == "prog_info":
                return {"registered": 72, "remaining": self.remaining, "used": 32500, "unused": 106000}
            raise AssertionError(name)

    def test_full(self):
        from nd287_app import focas_ops as F
        g = F.capacity_guidance(self.Client(0))
        self.assertTrue(g["full"])
        self.assertIn("登録数がいっぱいです。不要なプログラムを選んで消してください", g["text"])
        self.assertIn("72", g["text"])

    def test_not_full(self):
        from nd287_app import focas_ops as F
        g = F.capacity_guidance(self.Client(5))
        self.assertFalse(g["full"])
        self.assertEqual(g["text"], "")

    def test_data_error_detected(self):
        from nd287_app import focas_client as C, focas_ops as F
        e = C._from_dict({"kind": "focas", "func": "cnc_download4", "rc": 5, "name": "EW_DATA"})
        self.assertTrue(F.is_data_error(e))
        self.assertIn("データ不正", e.message)
        self.assertFalse(F.is_data_error(C._from_dict({"kind": "focas", "func": "cnc_download4", "rc": 7})))


class TestFullAlertWindow(unittest.TestCase):
    def test_shows_big_window_only_when_full(self):
        from PySide6 import QtWidgets
        from nd287_app import focas_ops as F, full_alert as A
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.assertEqual(A.full_reason(["機械が動いています"]), "")
        r = A.full_reason([F.FULL_TEXT + "（登録 72 本）"])
        self.assertIn("登録数がいっぱいです", r)
        self.assertEqual(A.result_text({"full": False, "items": []}), "")
        self.assertIn("消してください", A.result_text({"full": True, "items": [{"note": F.FULL_TEXT}]}))
        self.assertIsNone(A.show(None, ""))
        box = A.show(None, r)
        self.assertIn("登録数がいっぱいです", box.text())
        box.close()


class TestFreeMainUnknown(unittest.TestCase):
    def test_unreadable_main_selects_another_before_delete(self):
        from nd287_app import focas_ops as F

        class C:
            def __init__(self):
                self.sel = []

            def call(self, name, args=None):
                if name == "prog_number":
                    return {"main": None}
                if name == "prog_list":
                    return {"programs": [{"name": "O7920"}, {"name": "O0100"}]}
                if name == "prog_select":
                    self.sel.append(args["number"])
                    return {"selected": True, "verified": False, "before": {}, "after": {}}
                raise AssertionError(name)
        c = C()
        ok, why = F.free_main_before_delete(c, "//CNC_MEM/USER/PATH1/", [7920])
        self.assertTrue(ok)
        self.assertEqual(c.sel, [100])
        self.assertIn("O0100", why)
