# -*- coding: utf-8 -*-
"""送り待ち（outbox.py）と、送っていない件数（shared_sync.pending_data・status_text）。

利用者の決定（2026-12-13 ゆうさん）: ネットワークが切れたらこのPCに一時保存し、つながったら自動で送る。
同時に書かれても壊さない。送れていない件数を画面に出す。
"""
import os
import shutil
import tempfile
import threading
import time
import unittest
from unittest import mock
from pathlib import Path

from nd287_app import outbox as OB
from nd287_app import shared_sync as SS


def writer(text):
    return lambda p: Path(p).write_bytes(text.encode("cp932"))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="nd287_outbox_"))
        self.app = self.tmp / "PC1"
        self.app.mkdir()
        self.k = self.tmp / "K" / "検査表" / "データ"          # 検査表のフォルダ（K:）の代わり
        self.cut = {"v": True}
        self._reach = OB._reachable
        OB._reachable = lambda root, timeout=1: (not self.cut["v"]) and self._reach(root, timeout)
        self.backup = self.tmp / "共有" / "控え" / "検査表"

    def tearDown(self):
        OB._reachable = self._reach
        shutil.rmtree(self.tmp, ignore_errors=True)

    def connect(self):
        self.cut["v"] = False
        self.k.mkdir(parents=True, exist_ok=True)

    def dest(self, name="50012345C.BS"):
        return self.k / "RWE" / name


class TestOffline(Base):
    def test_saved_locally_while_cut_and_sent_when_back(self):
        ok, notes = OB.save_file(self.app, self.dest(), writer("測定1"), root=self.k)
        self.assertFalse(ok)                                   # 切れている（フォルダが見えない）
        self.assertEqual(OB.count(self.app), 1)
        self.assertEqual(OB.labels(self.app), ["50012345C.BS"])
        self.assertIn(str(self.dest()), OB.pending_dests(self.app))
        self.assertEqual(OB.flush(self.app)[:2], (0, 1))      # まだ切れている: 置いたまま
        self.connect()                                         # つながった
        sent, left, notes = OB.flush(self.app)
        self.assertEqual((sent, left, notes), (1, 0, []))
        self.assertEqual(self.dest().read_bytes().decode("cp932"), "測定1")
        self.assertEqual(OB.count(self.app), 0)

    def test_connected_sends_at_once(self):
        self.connect()
        ok, _ = OB.save_file(self.app, self.dest(), writer("測定1"), root=self.k)
        self.assertTrue(ok)
        self.assertEqual(self.dest().read_bytes().decode("cp932"), "測定1")
        self.assertEqual(OB.count(self.app), 0)
        self.assertEqual([p.name for p in self.dest().parent.iterdir()], ["50012345C.BS"])   # 一時の名前が残らない

    def test_other_pc_saved_same_name_while_cut_is_not_overwritten(self):
        OB.save_file(self.app, self.dest(), writer("このPC"), root=self.k)
        self.connect()
        self.dest().parent.mkdir(parents=True)
        self.dest().write_bytes("ほかのPC".encode("cp932"))
        sent, left, notes = OB.flush(self.app, shared_backup=self.backup)
        self.assertEqual((sent, left), (1, 0))
        self.assertEqual(self.dest().read_bytes().decode("cp932"), "ほかのPC")     # 相手のものを残す
        kept = list(self.backup.iterdir())
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0].read_bytes().decode("cp932"), "このPC")
        self.assertEqual(len(list((OB.folder(self.app) / OB.CONFLICT_DIR).iterdir())), 1)
        self.assertEqual(len(notes), 1)
        self.assertIn("上書きせず", notes[0])

    def test_overwrite_chosen_replaces_and_keeps_old(self):
        self.connect()
        self.dest().parent.mkdir(parents=True)
        self.dest().write_bytes(b"old")
        ok, notes = OB.save_file(self.app, self.dest(), lambda p: Path(p).write_bytes(b"new"), root=self.k,
                                 overwrite=True, shared_backup=self.backup)
        self.assertTrue(ok)
        self.assertEqual(self.dest().read_bytes(), b"new")
        self.assertEqual([p.read_bytes() for p in self.backup.iterdir()], [b"old"])
        self.assertEqual(notes, [])

    def test_same_content_already_there_is_just_done(self):
        self.connect()
        self.dest().parent.mkdir(parents=True)
        self.dest().write_bytes(b"same")
        ok, notes = OB.save_file(self.app, self.dest(), lambda p: Path(p).write_bytes(b"same"), root=self.k,
                                 shared_backup=self.backup)
        self.assertTrue(ok)
        self.assertEqual(notes, [])
        self.assertFalse(self.backup.exists())

    def test_half_written_item_is_not_sent_or_counted(self):
        d = OB.folder(self.app) / "書きかけ"
        d.mkdir(parents=True)
        (d / "x.BS").write_bytes(b"x")
        self.assertEqual(OB.count(self.app), 0)
        self.connect()
        self.assertEqual(OB.flush(self.app)[:2], (0, 0))
        old = time.time() - OB.INCOMPLETE_SEC - 10
        os.utime(d, (old, old))
        OB.flush(self.app)
        self.assertFalse(d.exists())                           # 1日たった書きかけは片づける

    def test_item_being_sent_by_other_is_left_until_lock_is_stale(self):
        OB.save_file(self.app, self.dest(), writer("a"), root=self.k)
        d, _m = OB.items(self.app)[0]
        (d / OB.LOCK).write_text("other")
        self.connect()
        self.assertEqual(OB.flush(self.app)[:2], (0, 1))
        old = time.time() - OB.LOCK_STALE_SEC - 5
        os.utime(d / OB.LOCK, (old, old))
        self.assertEqual(OB.flush(self.app)[:2], (1, 0))

    def test_two_flushes_at_once_send_each_item_once(self):
        for i in range(20):
            OB.save_file(self.app, self.dest(f"5001{i:04d}C.BS"), writer(f"m{i}"), root=self.k)
        self.connect()
        results, errors = [], []

        def run():
            try:
                results.append(OB.flush(self.app)[0])
            except Exception as e:                             # 壊れたら試験を落とす
                errors.append(e)
        ts = [threading.Thread(target=run) for _ in range(4)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(sum(results), 20)
        self.assertEqual(OB.count(self.app), 0)
        self.assertEqual(len(list((self.k / "RWE").iterdir())), 20)

    def test_manifest_that_cannot_be_deleted_is_not_sent_twice(self):
        """Windows では、ほかの糸が読んでいる一瞬は消せない（2026-12-16 に 21 != 20 で落ちた）。"""
        OB.save_file(self.app, self.dest("50019999C.BS"), writer("m"), root=self.k)
        self.connect()
        real = Path.unlink

        def busy(p, *a, **k):
            if p.name == OB.MANIFEST:
                raise PermissionError("busy")
            return real(p, *a, **k)

        with mock.patch.object(Path, "unlink", busy), mock.patch.object(OB.shutil, "rmtree"):
            self.assertEqual(OB.flush(self.app)[:2], (1, 0))
            self.assertEqual(OB.flush(self.app)[:2], (0, 0))

    def test_missing_drive_is_cut_but_missing_folder_on_a_drive_is_not(self):
        self.assertTrue(self._reach(str(self.tmp / "まだ無い" / "データ")))   # 前と同じく、フォルダは作る
        letters = [c for c in "QRSTUVWXYZ" if not Path(f"{c}:\\").exists()]
        if letters:
            self.assertFalse(self._reach(f"{letters[0]}:\\検査表\\データ"))   # つながっていないドライブ

    def test_web_retry(self):
        self.assertTrue(OB.web_retry("送信失敗: <urlopen error [Errno 11001] getaddrinfo failed>"))
        self.assertTrue(OB.web_retry("送信失敗 HTTP 503: unavailable"))
        self.assertFalse(OB.web_retry("送信失敗 HTTP 403: denied"))
        self.assertFalse(OB.web_retry("Web連携が未設定です（webapp_api_key など）"))

    def test_web_item_is_kept_and_counted(self):
        OB.put_web(self.app, "50012345C_20261213", {"model": "RWE-200"}, label="Web 50012345C")
        self.assertEqual(OB.labels(self.app), ["Web 50012345C"])
        self.assertEqual(OB.flush(self.app, {})[:2], (0, 1))   # Web の設定が無ければ送らず置いておく


class TestCounts(unittest.TestCase):
    def setUp(self):
        self._stable = SS.STABLE_SEC
        SS.STABLE_SEC = 0
        self.tmp = Path(tempfile.mkdtemp(prefix="nd287_outbox_"))
        self.server = self.tmp / "共有"
        self.server.mkdir()
        self.app = self.tmp / "PC1"
        (self.app / "マスタ").mkdir(parents=True)
        (self.app / "測定データ" / "RWE").mkdir(parents=True)
        self.s = {"shared_enabled": True, "shared_root": str(self.server), "save_root": "測定データ"}

    def tearDown(self):
        SS.STABLE_SEC = self._stable
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_data_saved_while_cut_is_counted_then_sent(self):
        f = self.app / "測定データ" / "RWE" / "50012345C.csv"
        f.write_text("a", encoding="utf-8")
        self.assertEqual(SS.pending_data(self.s, self.app), ["RWE/50012345C.csv"])
        cut = dict(self.s, shared_root=str(self.tmp / "無い"))
        rep = SS.sync(cut, self.app, timeout=2)
        self.assertFalse(rep.connected)
        text, kind = SS.status_text(rep, (), unsent=1, outbox=2)
        self.assertEqual(kind, "warn")
        self.assertIn("送っていないもの 3 件（つながったら自動で送ります）", text)
        rep = SS.sync(self.s, self.app, timeout=5)
        self.assertTrue(rep.connected)
        self.assertEqual(SS.pending_data(self.s, self.app), [])
        f.write_text("b", encoding="utf-8")                    # 直したら、また送っていないものに数える
        self.assertEqual(SS.pending_data(self.s, self.app), ["RWE/50012345C.csv"])

    def test_outbox_shown_when_connected_and_when_shared_off(self):
        rep = SS.Report()
        rep.connected = True
        self.assertEqual(SS.status_text(rep, outbox=1), ("共有サーバー: 送れていないもの 1 件（次に送ります）", "warn"))
        rep = SS.Report()
        rep.error = "使わない設定"
        self.assertEqual(SS.status_text(rep), ("", "ok"))
        self.assertEqual(SS.status_text(rep, outbox=2)[1], "warn")


if __name__ == "__main__":
    unittest.main()


class TestCarry(unittest.TestCase):
    """ネットワークがずっとだめなとき、USB に写して、つながるPCから送る（2026-12-13 ゆうさん）。"""

    def setUp(self):
        from nd287_app import carry
        self.carry = carry
        self._stable = SS.STABLE_SEC
        SS.STABLE_SEC = 0
        self.tmp = Path(tempfile.mkdtemp(prefix="nd287_carry_"))
        self.server = self.tmp / "共有"
        self.k = self.tmp / "K" / "データ"
        self.usb = self.tmp / "USB"
        self.usb.mkdir()
        self.pc1, self.pc2 = self.tmp / "PC1", self.tmp / "PC2"
        for pc in (self.pc1, self.pc2):
            (pc / "マスタ").mkdir(parents=True)
            (pc / "測定データ").mkdir()
        self.server.mkdir()
        (self.server / "マスタ").mkdir()
        (self.server / "マスタ" / "制御装置マスタ.csv").write_bytes("号機,CNC\r\n21,0i-F\r\n".encode("utf-8-sig"))
        self.s = {"shared_enabled": True, "shared_root": str(self.server), "save_root": "測定データ"}
        SS.sync(self.s, self.pc1, timeout=5)                    # PC1 は前に一度つながって、マスタを写してある
        SS.sync(self.s, self.pc2, timeout=5)

    def tearDown(self):
        SS.STABLE_SEC = self._stable
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cut_work_on_pc1(self):
        (self.pc1 / "測定データ" / "RWE").mkdir()
        (self.pc1 / "測定データ" / "RWE" / "50012345C.csv").write_text("m", encoding="utf-8")
        mp = self.pc1 / "マスタ" / "制御装置マスタ.csv"
        mp.write_bytes(mp.read_bytes() + "29,0i-F\r\n".encode("utf-8"))
        OB.put_file(self.pc1, self.k / "RWE" / "50012345C.BS", lambda p: Path(p).write_bytes(b"BS"), root=self.k)

    def test_write_out_then_send_from_other_pc(self):
        self.cut_work_on_pc1()
        what = self.carry.what_to_carry(self.s, self.pc1)
        self.assertEqual(self.carry.count(what), 3)
        out, _ = self.carry.write_out(self.s, self.pc1, self.usb)
        self.assertEqual(self.carry.find_carried(self.usb), [out])
        self.assertEqual(self.carry.count(self.carry.what_to_carry(self.s, self.pc1)), 3)   # このPCからは消さない
        self.k.mkdir(parents=True)
        r = self.carry.send_in(self.s, self.pc2, out)
        self.assertEqual((r["送った"], r["残した"]), (3, []))
        self.assertEqual((self.k / "RWE" / "50012345C.BS").read_bytes(), b"BS")
        self.assertEqual((self.server / "測定データ" / "RWE" / "50012345C.csv").read_text(encoding="utf-8"), "m")
        self.assertIn("29,0i-F", (self.server / "マスタ" / "制御装置マスタ.csv").read_bytes().decode("utf-8-sig"))
        r = self.carry.send_in(self.s, self.pc2, out)            # 2回送っても増えない
        self.assertEqual(r["送った"], 1)                         # 送り待ちは同じ中身なので、置き直すだけ（変わらない）
        self.assertEqual((self.server / "マスタ" / "制御装置マスタ.csv").read_bytes().decode("utf-8-sig").count("29,0i-F"), 1)
        SS.sync(self.s, self.pc1, timeout=5)                     # あとで PC1 がつながっても、2重にならない
        OB.flush(self.pc1)
        self.assertEqual((self.server / "マスタ" / "制御装置マスタ.csv").read_bytes().decode("utf-8-sig").count("29,0i-F"), 1)
        self.assertEqual(OB.count(self.pc1), 0)
        self.assertEqual(SS.pending_data(self.s, self.pc1), [])

    def test_different_data_on_server_is_not_overwritten(self):
        self.cut_work_on_pc1()
        out, _ = self.carry.write_out(self.s, self.pc1, self.usb)
        (self.server / "測定データ" / "RWE").mkdir(parents=True)
        (self.server / "測定データ" / "RWE" / "50012345C.csv").write_text("ほか", encoding="utf-8")
        r = self.carry.send_in(self.s, self.pc2, out)
        self.assertEqual((self.server / "測定データ" / "RWE" / "50012345C.csv").read_text(encoding="utf-8"), "ほか")
        self.assertEqual(len(r["残した"]), 1)
        self.assertEqual(Path(r["残した"][0]).read_text(encoding="utf-8"), "m")

    def test_nothing_to_carry_and_cut_receiver(self):
        with self.assertRaises(self.carry.CarryError):
            self.carry.write_out(self.s, self.pc1, self.usb)
        self.cut_work_on_pc1()
        out, _ = self.carry.write_out(self.s, self.pc1, self.usb)
        cut = dict(self.s, shared_root=str(self.tmp / "無い"))
        with self.assertRaises(self.carry.CarryError):
            self.carry.send_in(cut, self.pc2, out)
