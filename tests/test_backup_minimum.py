# -*- coding: utf-8 -*-
"""書く前の控えは「パラメータ全部＋アプリの番号のプログラム」だけ（2026-12-25 ゆうさん「そんなにいるが」）。偽の機械。
控えが減っても、型情報・latest_backup・値の読み出し（戻す・履歴の土台）が壊れない事、全部の控え(手動)は今までどおりな事。"""
import copy
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nd287_app import easy_machine_in as M            # noqa: E402
from nd287_app import focas_backup as B               # noqa: E402
from nd287_app import focas_ops                       # noqa: E402
from nd287_app.settings import DEFAULTS               # noqa: E402
from fake_client import DirectClient                  # noqa: E402


class T(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "控え"
        self.settings = copy.deepcopy(DEFAULTS)
        self.settings["focas_backup_dir"] = str(self.root)
        self.addCleanup(self._tmp.cleanup)

    def test_write_backup_is_param_and_app_programs_only(self):
        c = DirectClient().connect()
        bk = M.backup_step(c, self.settings, unit="", host="127.0.0.1", port=8193, root=self.root)
        f = bk["folder"]
        for gone in ("ピッチ誤差補正.DAT", "カスタムマクロ変数.DAT", "工具補正.DAT", "ワーク原点オフセット.DAT",
                     "PMC_T_タイマ.bin", "PMC_K_キープリレー.bin", "PMC_C_カウンタ.bin", "PMC_D_データ表.bin"):
            self.assertFalse((f / gone).exists(), gone)
        self.assertTrue((f / "パラメータ.DAT").is_file())
        full = B.take_backup(DirectClient().connect(), self.root, self.settings, host="127.0.0.1", port=8193)
        self.assertEqual(len(bk["types"]), full.info["types_count"])               # 型情報は全部読む（書く一覧・型の確かめに要る）
        self.assertGreater(len(bk["types"]), 0)
        self.assertEqual(sorted(bk["res"].info["partial"]["dumps"]), ["param"])
        self.assertTrue(bk["res"].complete, bk["res"].problems)
        vm, types = focas_ops._backup_values(f)                                     # 戻す・履歴・読み戻しの土台
        self.assertTrue(vm and types)
        found = B.latest_backup(self.root, bk["ident"]["cnc_id"])
        self.assertEqual(Path(found[0]), f)
        self.assertEqual(M.full_backup_for(str(f), bk["ident"]["cnc_id"]), str(f))  # 2回目(プログラム送る前)は、これを使える

    def test_extra_dumps_are_kept_when_asked(self):
        c = DirectClient().connect()
        bk = M.backup_step(c, self.settings, unit="", host="127.0.0.1", port=8193, root=self.root, extra_dumps=("pitch",))
        self.assertTrue((bk["folder"] / "ピッチ誤差補正.DAT").is_file())
        self.assertFalse((bk["folder"] / "工具補正.DAT").exists())

    def test_manual_full_backup_is_unchanged(self):
        c = DirectClient().connect()
        r = B.take_backup(c, self.root, self.settings, host="127.0.0.1", port=8193)
        for name in ("パラメータ.DAT", "ピッチ誤差補正.DAT", "カスタムマクロ変数.DAT", "工具補正.DAT"):
            self.assertTrue((r.folder / name).is_file(), name)
        self.assertTrue(any(p.name.startswith("PMC_") for p in r.folder.iterdir()))


if __name__ == "__main__":
    unittest.main()
