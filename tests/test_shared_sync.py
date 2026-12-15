# -*- coding: utf-8 -*-
"""共有サーバーとのやり取り（shared_sync.py）。共有サーバーの代わりに一時フォルダを使う。

利用者の決定（2026-12-08）: マスタは共有が正・このPCで直したものはつながったら送る（切れていても失わない）・
同時に書いても消えない・測定データはみんなで共有・つながらないときは前の写しで動いて画面に出す。
"""
import io
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path

from nd287_app import shared_sync as SS


def csv_bytes(rows, bom=True):
    text = "\r\n".join(",".join(r) for r in rows) + "\r\n"
    return (b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8")


def read_csv(p):
    import csv
    return list(csv.reader(io.StringIO(Path(p).read_bytes().decode("utf-8-sig"))))


class Base(unittest.TestCase):
    def setUp(self):
        self._stable = SS.STABLE_SEC
        SS.STABLE_SEC = 0
        self.tmp = Path(tempfile.mkdtemp(prefix="nd287_shared_"))
        self.server = self.tmp / "共有" / "分割測定管理"
        self.server.mkdir(parents=True)
        self.pc1 = self.tmp / "PC1"
        self.pc2 = self.tmp / "PC2"
        for pc in (self.pc1, self.pc2):
            (pc / "マスタ").mkdir(parents=True)
            (pc / "測定データ").mkdir(parents=True)
        self.settings = {"shared_enabled": True, "shared_root": str(self.server), "save_root": "測定データ"}

    def tearDown(self):
        SS.STABLE_SEC = self._stable
        shutil.rmtree(self.tmp, ignore_errors=True)

    def sync(self, pc, settings=None, data=True):
        return SS.sync(settings or self.settings, pc, data=data, timeout=5)


class TestMasters(Base):
    def test_first_pc_puts_its_masters_on_the_server(self):
        (self.pc1 / "マスタ" / "制御装置マスタ.csv").write_bytes(csv_bytes([["号機", "CNC"], ["21", "0i-F"]]))
        rep = self.sync(self.pc1)
        self.assertTrue(rep.connected)
        self.assertIn("制御装置マスタ.csv", rep.uploaded)
        self.assertEqual((self.server / "マスタ" / "制御装置マスタ.csv").read_bytes(),
                         (self.pc1 / "マスタ" / "制御装置マスタ.csv").read_bytes())
        self.assertTrue(rep.last_ok)

    def test_new_pc_takes_the_server_and_keeps_its_old_file(self):
        (self.pc1 / "マスタ" / "a.csv").write_bytes(csv_bytes([["型式", "x"], ["RT-1", "2"]]))
        self.sync(self.pc1)
        old = csv_bytes([["型式", "x"], ["RT-1", "1"]])          # 配布セットに入っていた古いもの
        (self.pc2 / "マスタ" / "a.csv").write_bytes(old)
        rep = self.sync(self.pc2)
        self.assertIn("a.csv", rep.downloaded)
        self.assertEqual(read_csv(self.pc2 / "マスタ" / "a.csv")[1], ["RT-1", "2"])
        kept = list((self.pc2 / "マスタ" / "控え").glob("a_共有に合わせる前_*.csv"))
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0].read_bytes(), old)
        self.assertEqual(read_csv(self.server / "マスタ" / "a.csv")[1], ["RT-1", "2"])   # 古いものを共有に送らない

    def test_server_change_comes_to_pc(self):
        (self.pc1 / "マスタ" / "a.csv").write_bytes(csv_bytes([["型式", "x"], ["RT-1", "1"]]))
        self.sync(self.pc1)
        self.sync(self.pc2)
        (self.server / "マスタ" / "a.csv").write_bytes(csv_bytes([["型式", "x"], ["RT-1", "9"]]))
        rep = self.sync(self.pc1)
        self.assertIn("a.csv", rep.downloaded)
        self.assertEqual(read_csv(self.pc1 / "マスタ" / "a.csv")[1], ["RT-1", "9"])

    def test_two_pcs_register_different_rows_and_nothing_is_lost(self):
        (self.pc1 / "マスタ" / "ユーザー回転条件.csv").write_bytes(csv_bytes([["型式", "ホイール刻み"], ["RT-1", "10"]]))
        self.sync(self.pc1)
        self.sync(self.pc2)
        # 2台とも、つながる前にそれぞれ登録した
        (self.pc1 / "マスタ" / "ユーザー回転条件.csv").write_bytes(csv_bytes([["型式", "ホイール刻み"], ["RT-1", "10"], ["RT-2", "5"]]))
        (self.pc2 / "マスタ" / "ユーザー回転条件.csv").write_bytes(csv_bytes([["型式", "ホイール刻み"], ["RT-1", "12"], ["RT-3", "3"]]))
        r1 = self.sync(self.pc1)
        r2 = self.sync(self.pc2)
        self.assertIn("ユーザー回転条件.csv", r1.uploaded)
        self.assertIn("ユーザー回転条件.csv", r2.uploaded)
        rows = {r[0]: r[1] for r in read_csv(self.server / "マスタ" / "ユーザー回転条件.csv")[1:]}
        self.assertEqual(rows, {"RT-1": "12", "RT-2": "5", "RT-3": "3"})
        self.assertEqual({r[0]: r[1] for r in read_csv(self.pc2 / "マスタ" / "ユーザー回転条件.csv")[1:]}, rows)
        self.sync(self.pc1)                                       # PC1 にも PC2 の分が来る
        self.assertEqual({r[0]: r[1] for r in read_csv(self.pc1 / "マスタ" / "ユーザー回転条件.csv")[1:]}, rows)
        self.assertTrue(list((self.server / "マスタ" / "控え").glob("ユーザー回転条件_*.csv")))   # 書き換える前の控え

    def test_delete_on_one_pc(self):
        (self.pc1 / "マスタ" / "a.csv").write_bytes(csv_bytes([["型式", "x"], ["RT-1", "1"], ["RT-2", "2"]]))
        self.sync(self.pc1)
        self.sync(self.pc2)
        (self.pc2 / "マスタ" / "a.csv").write_bytes(csv_bytes([["型式", "x"], ["RT-1", "1"], ["RT-3", "3"]]))
        (self.pc1 / "マスタ" / "a.csv").write_bytes(csv_bytes([["型式", "x"], ["RT-2", "2"]]))
        self.sync(self.pc2)
        self.sync(self.pc1)
        keys = [r[0] for r in read_csv(self.server / "マスタ" / "a.csv")[1:]]
        self.assertEqual(sorted(keys), ["RT-3"])                  # PC2 が RT-2 を消して RT-3 を足し、PC1 が RT-1 を消した

    def test_log_rows_are_added_not_replaced(self):
        head = ["日時", "号機", "番号"]
        (self.pc1 / "マスタ" / "FOCAS書込ログ.csv").write_bytes(csv_bytes([head, ["2026-12-01", "21", "1"], ["2026-12-01", "21", "1"]]))
        self.sync(self.pc1)
        self.sync(self.pc2)
        (self.pc1 / "マスタ" / "FOCAS書込ログ.csv").write_bytes(csv_bytes([head, ["2026-12-01", "21", "1"], ["2026-12-01", "21", "1"], ["2026-12-08", "23", "2"]]))
        (self.pc2 / "マスタ" / "FOCAS書込ログ.csv").write_bytes(csv_bytes([head, ["2026-12-01", "21", "1"], ["2026-12-01", "21", "1"], ["2026-12-08", "29", "3"]]))
        self.sync(self.pc1)
        self.sync(self.pc2)
        rows = read_csv(self.server / "マスタ" / "FOCAS書込ログ.csv")[1:]
        self.assertEqual(len(rows), 4)
        self.assertIn(["2026-12-08", "23", "2"], rows)
        self.assertIn(["2026-12-08", "29", "3"], rows)

    def test_header_changed_on_both_keeps_server_and_keeps_pc_copy(self):
        (self.pc1 / "マスタ" / "a.csv").write_bytes(csv_bytes([["型式", "x"], ["RT-1", "1"]]))
        self.sync(self.pc1)
        (self.server / "マスタ" / "a.csv").write_bytes(csv_bytes([["型式", "x", "y"], ["RT-1", "1", "0"]]))
        (self.pc1 / "マスタ" / "a.csv").write_bytes(csv_bytes([["型式", "z"], ["RT-1", "1"]]))
        rep = self.sync(self.pc1)
        self.assertEqual(read_csv(self.server / "マスタ" / "a.csv")[0], ["型式", "x", "y"])
        self.assertEqual(read_csv(self.pc1 / "マスタ" / "a.csv")[0], ["型式", "x", "y"])
        kept = list((self.server / "マスタ" / "控え").glob("a_*合わせられなかったこのPCのもの.csv"))
        self.assertEqual(len(kept), 1)
        self.assertEqual(read_csv(kept[0])[0], ["型式", "z"])
        self.assertTrue(any("合わせられませんでした" in t for t in rep.notes))

    def test_cp932_csv_stays_cp932(self):
        data = "型式,メモ\r\nRT-1,あ\r\n".encode("cp932")
        (self.pc1 / "マスタ" / "c.csv").write_bytes(data)
        self.sync(self.pc1)
        self.sync(self.pc2)
        (self.pc1 / "マスタ" / "c.csv").write_bytes("型式,メモ\r\nRT-1,あ\r\nRT-2,い\r\n".encode("cp932"))
        (self.server / "マスタ" / "c.csv").write_bytes("型式,メモ\r\nRT-1,う\r\n".encode("cp932"))
        self.sync(self.pc1)
        text = (self.server / "マスタ" / "c.csv").read_bytes().decode("cp932")
        self.assertIn("RT-1,う", text)
        self.assertIn("RT-2,い", text)

    def test_other_pc_writing_holds_the_upload(self):
        (self.pc1 / "マスタ" / "a.csv").write_bytes(csv_bytes([["型式", "x"], ["RT-1", "1"]]))
        self.sync(self.pc1)
        (self.server / "マスタ" / SS.LOCK_NAME).write_text("CR9999 2026-12-08 22:00:00\n", encoding="utf-8")
        (self.pc1 / "マスタ" / "a.csv").write_bytes(csv_bytes([["型式", "x"], ["RT-1", "2"]]))
        rep = self.sync(self.pc1)
        self.assertEqual(rep.uploaded, [])
        self.assertTrue(any("書き込み中" in why for _n, why in rep.pending))
        self.assertEqual(read_csv(self.server / "マスタ" / "a.csv")[1], ["RT-1", "1"])
        self.assertEqual(read_csv(self.pc1 / "マスタ" / "a.csv")[1], ["RT-1", "2"])      # このPCの登録は残る
        old = time.time() - SS.LOCK_STALE_SEC - 10                # 止まったPCの札は取り直す
        os.utime(self.server / "マスタ" / SS.LOCK_NAME, (old, old))
        rep = self.sync(self.pc1)
        self.assertIn("a.csv", rep.uploaded)
        self.assertFalse((self.server / "マスタ" / SS.LOCK_NAME).exists())

    def test_backup_and_temp_files_are_not_shared(self):
        m = self.pc1 / "マスタ"
        for n in ("x.csv.bak", "x.csv.bak_20261205", "~$測定条件_種類別.xlsx", ".x.tmp", "x.tmp"):
            (m / n).write_bytes(b"1")
        (m / "控え").mkdir()
        (m / "控え" / "y.csv").write_bytes(b"1")
        self.sync(self.pc1)
        self.assertEqual(sorted(p.name for p in (self.server / "マスタ").iterdir() if p.is_file()), [])


class TestXlsx(Base):
    def make(self, path, rotary_rows):
        import openpyxl
        from openpyxl.styles import PatternFill
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "回転"
        ws.append(["型式", "測定の種類", "ホイール刻み"])
        for r in rotary_rows:
            ws.append(r)
        ws["A1"].fill = PatternFill("solid", fgColor="FFFF00")
        ws.column_dimensions["A"].width = 30
        h = wb.create_sheet("説明")
        h.append(["説明の行"])
        wb.save(str(path))

    def rows(self, path, sheet="回転"):
        import openpyxl
        wb = openpyxl.load_workbook(str(path))
        return [list(r) for r in wb[sheet].iter_rows(min_row=2, values_only=True)]

    def test_kind_table_rows_from_two_pcs(self):
        name = "測定条件_種類別.xlsx"
        self.make(self.pc1 / "マスタ" / name, [["RT-1", "セミ・モーター", 0.5], ["RT-1", "フル・スケール付き", 10]])
        self.sync(self.pc1)
        self.sync(self.pc2)
        self.make(self.pc1 / "マスタ" / name, [["RT-1", "セミ・モーター", 0.5], ["RT-1", "フル・スケール付き", 10], ["RT-2", "セミ・モーター", 1]])
        self.make(self.pc2 / "マスタ" / name, [["RT-1", "セミ・モーター", 0.25], ["RT-1", "フル・スケール付き", 10], ["RT-9", "", 5]])
        self.sync(self.pc1)
        rep = self.sync(self.pc2)
        self.assertIn(name, rep.uploaded)
        got = self.rows(self.server / "マスタ" / name)
        self.assertIn(["RT-1", "セミ・モーター", 0.25], got)
        self.assertIn(["RT-2", "セミ・モーター", 1], got)
        self.assertIn(["RT-9", None, 5], got)
        self.assertEqual(len(got), 4)
        import openpyxl
        wb = openpyxl.load_workbook(str(self.server / "マスタ" / name))
        self.assertEqual(wb["回転"]["A1"].fill.fgColor.rgb[-6:], "FFFF00")       # 色・幅は残る
        self.assertEqual(wb["回転"].column_dimensions["A"].width, 30)
        self.assertEqual(wb["説明"]["A1"].value, "説明の行")


class TestDisconnected(Base):
    def test_unreachable_runs_on_last_copy_and_sends_later(self):
        (self.pc1 / "マスタ" / "a.csv").write_bytes(csv_bytes([["型式", "x"], ["RT-1", "1"]]))
        first = self.sync(self.pc1)
        # 共有サーバーが見えなくなった（名前を変えて、読めない場所にする）
        hidden = self.server.with_name("分割測定管理_切れている")
        self.server.rename(hidden)
        (self.pc1 / "マスタ" / "a.csv").write_bytes(csv_bytes([["型式", "x"], ["RT-1", "1"], ["RT-5", "5"]]))
        (self.pc1 / "測定データ" / "RT" ).mkdir()
        (self.pc1 / "測定データ" / "RT" / "123.csv").write_bytes(b"data")
        rep = self.sync(self.pc1)
        self.assertFalse(rep.connected)
        self.assertEqual(rep.last_ok, first.last_ok)
        text, kind = SS.status_text(rep, SS.pending_local(self.pc1))
        self.assertEqual(kind, "warn")
        self.assertIn("共有サーバーにつながっていません（", text)
        self.assertIn("時点のデータで動いています）", text)
        self.assertIn("送っていないもの 1 件（つながったら自動で送ります）", text)
        self.assertEqual(read_csv(self.pc1 / "マスタ" / "a.csv")[2], ["RT-5", "5"])     # このPCの登録は残る
        hidden.rename(self.server)                                                # つながった
        rep = self.sync(self.pc1)
        self.assertTrue(rep.connected)
        self.assertIn("a.csv", rep.uploaded)
        self.assertEqual(rep.data_up, 1)
        self.assertEqual(read_csv(self.server / "マスタ" / "a.csv")[2], ["RT-5", "5"])
        self.assertEqual((self.server / "測定データ" / "RT" / "123.csv").read_bytes(), b"data")
        self.assertEqual(SS.pending_local(self.pc1), [])

    def test_unknown_host_gives_up_quickly(self):
        s = dict(self.settings, shared_root=r"\\nd287-no-such-host-for-test\share")
        t = time.time()
        rep = SS.sync(s, self.pc1, timeout=2)
        self.assertFalse(rep.connected)
        self.assertLess(time.time() - t, 4)

    def test_disabled_does_nothing(self):
        rep = SS.sync(dict(self.settings, shared_enabled=False), self.pc1)
        self.assertFalse(rep.connected)
        self.assertEqual(SS.status_text(rep), ("", "ok"))
        self.assertEqual(list(self.server.iterdir()), [])

    def test_practice_mode_never_touches_server(self):
        os.environ["ND287_PRACTICE_DIR"] = str(self.pc1)
        try:
            self.assertFalse(SS.enabled(self.settings))
        finally:
            del os.environ["ND287_PRACTICE_DIR"]


class TestData(Base):
    def test_both_ways_and_nothing_deleted(self):
        (self.pc1 / "測定データ" / "TWA").mkdir()
        (self.pc1 / "測定データ" / "TWA" / "a.csv").write_bytes(b"a1")
        self.sync(self.pc1)
        rep = self.sync(self.pc2)
        self.assertEqual(rep.data_down, 1)
        self.assertEqual((self.pc2 / "測定データ" / "TWA" / "a.csv").read_bytes(), b"a1")
        (self.pc2 / "測定データ" / "TWA" / "b.csv").write_bytes(b"b1")
        self.sync(self.pc2)
        self.sync(self.pc1)
        self.assertEqual((self.pc1 / "測定データ" / "TWA" / "b.csv").read_bytes(), b"b1")
        (self.pc1 / "測定データ" / "TWA" / "a.csv").unlink()           # このPCで消しても、共有からは消さない
        self.sync(self.pc1)
        self.assertTrue((self.server / "測定データ" / "TWA" / "a.csv").exists())

    def test_resave_overwrites_and_keeps_old_on_server(self):
        (self.pc1 / "測定データ" / "a.csv").write_bytes(b"v1")
        self.sync(self.pc1)
        time.sleep(0.05)
        (self.pc1 / "測定データ" / "a.csv").write_bytes(b"v2")
        rep = self.sync(self.pc1)
        self.assertEqual(rep.data_up, 1)
        self.assertEqual((self.server / "測定データ" / "a.csv").read_bytes(), b"v2")
        kept = list((self.server / "控え" / "測定データ").glob("a_*.csv"))
        self.assertEqual([k.read_bytes() for k in kept], [b"v1"])

    def test_absolute_save_root_is_not_shared(self):
        s = dict(self.settings, save_root=str(self.tmp / "どこか"))
        self.assertIsNone(SS.data_folder(s, self.pc1))


class TestVersion(Base):
    def test_update_available(self):
        d = self.server / "配布" / "ND287分割測定"
        d.mkdir(parents=True)
        (d / "版.txt").write_text("20261209-0900\n作ったPC: CR0579\n", encoding="utf-8")
        self.assertEqual(SS.update_available(self.settings, own="20261208-2215"), "20261209-0900")
        self.assertEqual(SS.update_available(self.settings, own="20261209-0900"), "")
        self.assertEqual(SS.update_available(self.settings, own=""), "")      # ソースから動かしているとき

    def test_publish_bundle(self):
        b = self.tmp / "配布セット"
        (b / "app").mkdir(parents=True)
        (b / "app" / "nd287_bunkatsu.exe").write_bytes(b"exe")
        (b / "インストール.bat").write_bytes(b"bat")
        lines = SS.publish_bundle(b, self.server, "20261209-0900")
        self.assertTrue(lines)
        self.assertEqual(SS.server_build(self.server), "20261209-0900")
        d = self.server / "配布" / "ND287分割測定"
        self.assertEqual((d / "app_20261209-0900" / "nd287_bunkatsu.exe").read_bytes(), b"exe")
        self.assertEqual((d / "version.txt").read_bytes(), b"20261209-0900\r\n")    # インストール.bat が読む
        self.assertEqual(SS.installer_exe(self.settings), d / "app_20261209-0900" / "nd287_bunkatsu.exe")
        # 次の版は別のフォルダ（前の exe が開かれていて上書きできなくても置ける）。古い版は3つまで
        for v in ("20261210-0900", "20261211-0900", "20261212-0900"):
            SS.publish_bundle(b, self.server, v)
        self.assertEqual(SS.server_build(self.server), "20261212-0900")
        self.assertEqual(sorted(p.name for p in d.iterdir() if p.is_dir()),
                         ["app_20261210-0900", "app_20261211-0900", "app_20261212-0900"])
        self.assertEqual((d / "インストール.bat").read_bytes(), b"bat")

    def test_when_text(self):
        self.assertEqual(SS.when_text("2026-12-08T22:05:00"), "12月8日 22時05分")
        self.assertEqual(SS.when_text(""), "")


class TestBasic(Base):
    """BASIC（号機ごとの基本パラメータ）も共有に置いてみんなで使う（2026-12-08 ゆうさん）。"""

    def test_basic_and_machine_basic_go_to_every_pc(self):
        (self.pc1 / "BASIC").mkdir()
        (self.pc1 / "BASIC" / "F10BASIC.dat").write_bytes(b"F10")
        (self.pc1 / "機械から取ったBASIC").mkdir()
        (self.pc1 / "機械から取ったBASIC" / "F23BASIC.dat").write_bytes(b"F23")
        rep = self.sync(self.pc1, data=False)                  # 起動時（測定データは無し）でも BASIC は送る
        self.assertEqual(rep.basic_up, 2)
        self.assertEqual((self.server / "BASIC" / "F10BASIC.dat").read_bytes(), b"F10")
        rep = self.sync(self.pc2, data=False)
        self.assertEqual(rep.basic_down, 2)
        self.assertEqual((self.pc2 / "機械から取ったBASIC" / "F23BASIC.dat").read_bytes(), b"F23")
        (self.pc2 / "機械から取ったBASIC" / "F29BASIC.dat").write_bytes(b"F29")   # PC2 で機械から取った
        self.sync(self.pc2)
        self.sync(self.pc1)
        self.assertEqual((self.pc1 / "機械から取ったBASIC" / "F29BASIC.dat").read_bytes(), b"F29")

    def test_same_name_in_both_folders_is_kept_apart(self):
        for d, b in (("BASIC", b"A"), ("機械から取ったBASIC", b"B")):
            (self.pc1 / d).mkdir()
            (self.pc1 / d / "F23BASIC.dat").write_bytes(b)
        self.sync(self.pc1)
        self.sync(self.pc2)
        self.assertEqual((self.pc2 / "BASIC" / "F23BASIC.dat").read_bytes(), b"A")
        self.assertEqual((self.pc2 / "機械から取ったBASIC" / "F23BASIC.dat").read_bytes(), b"B")

    def test_machine_backups_are_shared_when_inside_the_app(self):
        bk = self.pc1 / "機械バックアップ" / "3C7B5D01_0i_号機29" / "20261205_112600_BASIC登録"
        bk.mkdir(parents=True)
        (bk / "パラメータ.DAT").write_bytes(b"P")
        rep = self.sync(self.pc1)
        self.assertEqual((rep.backup_up, rep.data_up), (1, 0))       # 測定データとは別に数える
        self.sync(self.pc2)
        self.assertEqual((self.pc2 / "機械バックアップ" / "3C7B5D01_0i_号機29" / "20261205_112600_BASIC登録" / "パラメータ.DAT").read_bytes(), b"P")
        s = dict(self.settings, focas_backup_dir=str(self.tmp / "外"))
        self.assertIsNone(SS.backup_folder(s, self.pc1))


    def test_setting_points_at_synced_basic_only_when_empty_or_missing(self):
        from nd287_app import shared_ui
        (self.pc1 / "BASIC").mkdir()
        s = {"param_basic_dir": str(self.tmp / "もう無い")}
        self.assertTrue(shared_ui.use_shared_basic(s, self.pc1, save=False))
        self.assertEqual(s["param_basic_dir"], str(self.pc1 / "BASIC"))
        own = self.tmp / "自分の場所"
        own.mkdir()
        s = {"param_basic_dir": str(own)}
        self.assertFalse(shared_ui.use_shared_basic(s, self.pc1, save=False))
        self.assertEqual(s["param_basic_dir"], str(own))
        s = {"param_basic_dir": ""}
        self.assertFalse(shared_ui.use_shared_basic(s, self.pc2, save=False))   # 写したものが無ければ触らない


class TestHungSharedDoesNotBlock(unittest.TestCase):
    """切れた共有の場所を触っても、起動が20秒止まらない（is_dir_fast は timeout で「無い」とみなす）。"""

    def test_is_dir_fast_gives_up_on_a_hung_path(self):
        from unittest import mock
        real = Path.is_dir

        def hung(self_):
            time.sleep(3)
            return True
        with mock.patch.object(Path, "is_dir", hung):
            t0 = time.monotonic()
            self.assertFalse(SS.is_dir_fast("K:\\hung", timeout=0.3))
            self.assertLess(time.monotonic() - t0, 1.5)
        self.assertTrue(SS.is_dir_fast(tempfile.gettempdir(), timeout=2.0))
        self.assertIs(Path.is_dir, real)

    def test_reach_timeout_is_short(self):
        self.assertLessEqual(SS.REACH_TIMEOUT, 3.0)


if __name__ == "__main__":
    unittest.main()
