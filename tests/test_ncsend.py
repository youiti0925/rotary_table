# -*- coding: utf-8 -*-
import tempfile
import unittest
from pathlib import Path

from nd287_app import fanuc, ncsend


class TestNcBytes(unittest.TestCase):
    def test_eob_is_machine_format(self):
        # 改行はどう書かれていても実機と同じ LF CR CR に統一する
        self.assertEqual(ncsend.nc_bytes("A\nB\r\nC\rD"),
                         b"A\n\r\rB\n\r\rC\n\r\rD\n\r\r")

    def test_eob_selectable(self):
        self.assertEqual(ncsend.nc_bytes("A\nB", fanuc.EOB_CRLF), b"A\r\nB\r\n")

    def test_non_ascii_removed(self):
        # 日本語コメントは "?" にせず取り除く（"?" もISOコードに無い文字）
        out = ncsend.nc_bytes("(コメント)\nM30")
        self.assertIn(b"M30", out)
        self.assertNotIn(b"?", out)
        self.assertTrue(all(b < 128 for b in out))

    def test_semicolon_never_written(self):
        # ";" は文字として書かない（実機が読み込めなくなる）
        self.assertNotIn(b";", ncsend.nc_bytes("%\nG00A10. ;\nM30 ;\n%"))


class TestFilename(unittest.TestCase):
    def test_machine_name(self):
        self.assertEqual(ncsend.default_filename("261942"), "261942.NC")

    def test_fallback_to_o_number(self):
        self.assertEqual(ncsend.default_filename("", main_number=100), "O0100.NC")

    def test_fallback_default(self):
        self.assertEqual(ncsend.default_filename("", None), "program.NC")

    def test_path_separators_sanitized(self):
        # 機番に / や \\ が混ざってもサブフォルダ扱いにならない
        self.assertEqual(ncsend.default_filename("AB/CD"), "AB_CD.NC")
        self.assertEqual(ncsend.default_filename("AB\\CD"), "AB_CD.NC")

    def test_path_traversal_neutralized(self):
        name = ncsend.default_filename("../../etc/passwd")
        self.assertNotIn("/", name)
        self.assertNotIn("\\", name)
        self.assertTrue(name.endswith(".NC"))

    def test_dotdot_falls_back(self):
        # ".." はサニタイズで空になり O番号 へフォールバック（..NC を作らない）
        self.assertEqual(ncsend.default_filename("..", main_number=100), "O0100.NC")


class TestSendToFolder(unittest.TestCase):
    def test_writes_file_in_machine_format(self):
        with tempfile.TemporaryDirectory() as d:
            path = ncsend.send_to_folder("%\nO0100\nM30\n%", d, "261942.NC")
            self.assertTrue(Path(path).exists())
            data = Path(path).read_bytes()
            self.assertEqual(data, b"%\n\r\rO0100\n\r\rM30\n\r\r%\n\r\r")
            self.assertNotIn(b";", data)

    def test_missing_folder_raises_clear_error(self):
        missing = str(Path(tempfile.gettempdir()) / "no_such_dir_xyz_123")
        with self.assertRaises(FileNotFoundError):
            ncsend.send_to_folder("x", missing, "a.NC")

    def test_empty_folder_raises(self):
        with self.assertRaises(ValueError):
            ncsend.send_to_folder("x", "", "a.NC")


class TestSendDispatch(unittest.TestCase):
    def test_folder_method_routes_to_folder(self):
        with tempfile.TemporaryDirectory() as d:
            settings = dict(nc_send_method="folder", nc_send_folder=d)
            dest = ncsend.send("%\nM30\n%", settings, machine="261942")
            self.assertTrue(dest.endswith("261942.NC"))
            self.assertTrue(Path(dest).exists())

    def test_ftp_method_without_host_raises(self):
        settings = dict(nc_send_method="ftp", nc_ftp_host="")
        with self.assertRaises(ValueError):
            ncsend.send("x", settings, machine="261942")


if __name__ == "__main__":
    unittest.main()


class EffectiveSendMethodTest(unittest.TestCase):
    def test_empty_folder_defaults_to_focas(self):
        from nd287_app import ncsend
        self.assertEqual(ncsend.effective_send_method({"nc_send_method": "folder", "nc_send_folder": ""}), "focas")
        self.assertEqual(ncsend.effective_send_method({}), "focas")

    def test_keeps_folder_when_set(self):
        from nd287_app import ncsend
        self.assertEqual(ncsend.effective_send_method({"nc_send_method": "folder", "nc_send_folder": r"\\m\nc"}), "folder")

    def test_keeps_other_methods(self):
        from nd287_app import ncsend
        self.assertEqual(ncsend.effective_send_method({"nc_send_method": "ftp"}), "ftp")
        self.assertEqual(ncsend.effective_send_method({"nc_send_method": "focas"}), "focas")
