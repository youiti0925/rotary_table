# -*- coding: utf-8 -*-
"""モーター→アンプ容量の表（motor_capacity）。2026-12-12 番手からの推定をやめ、根拠のある値だけにした。"""
import os
import tempfile
import unittest
from pathlib import Path

from nd287_app import motor_capacity as MC

REPO = Path(__file__).resolve().parent.parent


class TestBundledTable(unittest.TestCase):
    def setUp(self):
        self.t = MC.Table(MC.bundled()[1])

    def test_repo_master_is_same_as_bundled(self):
        v, rows, has = MC.read(REPO / "マスタ" / MC.FILE_NAME)
        self.assertTrue(has)
        self.assertEqual(v, MC.bundled()[0])
        self.assertEqual(rows, MC.bundled()[1])

    def test_every_capacity_has_a_source(self):
        for r in MC.bundled()[1]:
            if r["容量"]:
                self.assertTrue(r["根拠"], r)

    def test_aif4_5000_is_40a_not_guessed_20a(self):
        # 29号機 Z/A など社内の機械 12軸すべて 2165=45。前の表は番手から 20A と推定していた
        self.assertEqual(self.t.capacity_for("273")[0], "40A")
        self.assertEqual(self.t.capacity_for("", "αiF4/5000")[0], "40A")
        self.assertEqual(self.t.capacity_for("8")[0], "40A")             # αiF4/5000-D 説明書 2165=45

    def test_beta_by_manual(self):
        # B-65270EN/08: βiはモーターIDがアンプごとに別
        self.assertEqual(self.t.capacity_for("258")[0], "20A")
        self.assertEqual(self.t.capacity_for("259")[0], "40A")
        self.assertEqual(self.t.capacity_for("274")[0], "40A")
        self.assertEqual(self.t.capacity_for("", "βiS8/3000"), ("", ""))   # 20Aと40Aの2つ → 不明

    def test_unknown_stays_unknown(self):
        self.assertEqual(self.t.capacity_for("262"), ("", ""))             # αiS2/5000 根拠なし
        self.assertEqual(self.t.capacity_for("", "αiS2/5000"), ("", ""))
        self.assertEqual(self.t.capacity_for("99999", "なにか"), ("", ""))

    def test_old_seiban_loader_still_reads(self):
        from nd287_app import seiban_flow as sf
        tab = sf.load_motor_table(REPO / "マスタ" / MC.FILE_NAME)
        self.assertEqual(tab["273"]["cap"], "40A")
        self.assertNotIn("#版", tab)


class TestEnsureTable(unittest.TestCase):
    def test_old_file_is_replaced_and_user_rows_kept(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / MC.FILE_NAME
            p.write_text("モーター番号,モーター型式,容量,別名,出典件数\n273,αiF4/5000,20A,,1617\n", encoding="utf-8-sig")
            msg = MC.ensure_table(p)
            self.assertIn("新しい版", msg)
            self.assertEqual(MC.load(p).capacity_for("273")[0], "40A")
            self.assertTrue(list(Path(d).glob(MC.FILE_NAME + ".bak_*")))
            # 利用者が入れた行は次の入れ替えでも残る
            v, rows, _ = MC.read(p)
            rows.append({"モーター番号": "", "モーター型式": "テスト仮モーター", "容量": "80A", "根拠": "利用者 2026-12-12",
                         "別名": "", "製品データ件数": "", "メモ": ""})
            for r in rows:
                if r["モーター番号"] == "262":
                    r.update({"容量": "20A", "根拠": "利用者 2026-12-12"})
            MC.write(p, rows, "20000101-0")
            MC.ensure_table(p)
            t = MC.load(p)
            self.assertEqual(t.capacity_for("262")[0], "20A")
            self.assertEqual(t.capacity_for("", "テスト仮モーター")[0], "80A")
            self.assertEqual(MC.ensure_table(p), "")

    def test_missing_file_is_created(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "マスタ" / MC.FILE_NAME
            self.assertTrue(MC.ensure_table(p))
            self.assertEqual(MC.read(p)[0], MC.bundled()[0])


class TestDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_edit_cap_marks_user_and_saves(self):
        from nd287_app import motor_capacity_ui as U
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / MC.FILE_NAME
            MC.ensure_table(p)
            dlg = U.MotorCapacityDialog(None, path=p, focus_model="αiS2/5000")
            rows = [i for i in range(dlg.tbl.rowCount()) if dlg.tbl.item(i, U.C_NO).text() == "262"]
            self.assertEqual(len(rows), 1)
            self.assertFalse(dlg.tbl.isRowHidden(rows[0]))
            dlg.tbl.cellWidget(rows[0], U.C_CAP).setCurrentText("20A")
            self.assertTrue(dlg.tbl.item(rows[0], U.C_SRC).text().startswith("利用者"))
            dlg.save()
            self.assertEqual(MC.load(p).capacity_for("262"), ("20A", dlg.tbl.item(rows[0], U.C_SRC).text()))

    def test_cannot_delete_manual_row(self):
        from nd287_app import motor_capacity_ui as U
        from PySide6 import QtWidgets
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / MC.FILE_NAME
            MC.ensure_table(p)
            dlg = U.MotorCapacityDialog(None, path=p)
            n = dlg.tbl.rowCount()
            dlg.tbl.setCurrentCell(0, 0)
            orig = QtWidgets.QMessageBox.information
            QtWidgets.QMessageBox.information = lambda *a, **k: None
            try:
                dlg.delete_row()
            finally:
                QtWidgets.QMessageBox.information = orig
            self.assertEqual(dlg.tbl.rowCount(), n)


if __name__ == "__main__":
    unittest.main()
