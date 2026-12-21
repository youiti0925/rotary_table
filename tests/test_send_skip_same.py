import types, unittest
from unittest import mock
from nd287_app import carto_dialog as D


class TestSkipSame(unittest.TestCase):
    def stub(self):
        s = types.SimpleNamespace()
        s.said = types.SimpleNamespace(emit=lambda t: None)
        s.settings = {}
        s._confirm = lambda t: False
        return s

    class C:
        def call(self, cmd, *a):
            return {"cnc_id": "X"}

    def test_same_content_is_not_sent(self):
        with mock.patch.object(D.focas_ops, "inspect_programs", return_value={7920: "same"}), \
             mock.patch.object(D.focas_backup, "take_backup", side_effect=AssertionError("控えも送りも不要")):
            ok, msg = D.CartoRunDialog._send_data(self.stub(), self.C(), b"x", {7920}, 7920)
        self.assertTrue(ok)
        self.assertIn("送りません", msg)

    def test_different_content_goes_on_to_send(self):
        with mock.patch.object(D.focas_ops, "inspect_programs", return_value={7920: "app_old"}), \
             mock.patch.object(D.focas_backup, "take_backup", side_effect=RuntimeError("送りへ進んだ")):
            with self.assertRaises(RuntimeError):
                D.CartoRunDialog._send_data(self.stub(), self.C(), b"x", {7920}, 7920)


if __name__ == "__main__":
    unittest.main()
