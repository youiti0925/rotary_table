"""install_last.txt は インストール.bat（CP932 の窓）が type する → CP932 で書く（UTF-8 だと文字化け。2026-12-25 US2788）。"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from nd287_app import install


class TestInstallLastEncoding(unittest.TestCase):
    def test_written_in_cp932(self):
        with tempfile.TemporaryDirectory() as d:
            dst = Path(d) / "dst"
            lines = ["ND287 分割測定アプリを入れました。", "写した件数: 1", "FOCAS 用: 32bit Python と Fwlib32.dll"]
            with mock.patch.object(install, "install", return_value=lines):
                install.main(["--install", "--quiet", "--dest", str(dst)])
            raw = (dst / "install_last.txt").read_bytes()
            self.assertEqual(raw.decode("cp932").splitlines(), lines)
            with self.assertRaises(UnicodeDecodeError):
                raw.decode("utf-8")


if __name__ == "__main__":
    unittest.main()
