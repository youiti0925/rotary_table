# -*- coding: utf-8 -*-
"""枠が足りない時に消して、終わったら戻す（prog_slots.py。2026-12-23）。偽の機械（fake_fwlib）で確かめる。"""
import json
import tempfile
import unittest
from pathlib import Path

from nd287_app import focas_backup as B, focas_client as C, focas_ops as F, prog_slots as S
from tests.fake_client import DirectClient

PATH = "//CNC_MEM/USER/PATH1/"
EOB = "\n\r\r"


def nc(*numbers):
    body = "".join(f"O{n}(CARTO MEASURE){EOB}G91{EOB}M30{EOB}" for n in numbers)
    return ("%" + EOB + body + "%" + EOB).encode()


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.st = {"focas_backup_dir": tmp.name}
        self.c = DirectClient({"remaining": 1}).connect()
        m = self.m = self.c.machine
        for p in list(m.programs):
            if "/PATH1/" in p:
                del m.programs[p]
        self.add(900, "%\nO0900(MAIN) \nM98P1000 \nG65P1100A1. \nM98P0031200 \nM30 \n%")
        for n in (1000, 1100, 1200, 2000, 2100, 8100, 9010):
            self.add(n, f"%\nO{n}(PRG {n}) \nG04X1. \nM99 \n%")
        self.add(3000, "%\nO3000(CARTO MEASURE) \nG91 \nM30 \n%")
        m.current_main = 900
        self.before = {p: d for p, (d, _c) in m.programs.items()}
        self.id = self.c.call("identify")["cnc_id"]

    def add(self, n, text):
        self.m.add_program(f"{PATH}O{n}", text.encode(), "")

    def main(self, n):
        from unittest import mock
        p = mock.patch.object(F, "main_program_number", lambda c: self.sel[0])
        self.sel = [n]
        p.start()
        self.addCleanup(p.stop)
        q = mock.patch.object(F, "select_main", lambda c, k: (self.sel.__setitem__(0, int(k)) or True, f"O{k}"))
        q.start()
        self.addCleanup(q.stop)

    def backup(self):
        r = B.take_backup(self.c, Path(self.st["focas_backup_dir"]), self.st, purpose="枠を空ける前", dumps=())
        return Path(r.folder), r.info

    def pick(self, keep=(7920, 7921, 7922), main=900):
        d, info = self.backup()
        return S.candidates(d, info, PATH, keep=keep, main=main)

    def free(self, items, temp=(7920, 7921, 7922), **kw):
        return S.free(self.c, self.st, items, **dict(dict(cnc_id=self.id, folder=PATH, temp=temp, approved=True), **kw))

    def restore(self, **kw):
        return S.restore(self.c, self.st, self.id, **dict(dict(wait=0), **kw))

    def path1(self):
        return {p: d for p, (d, _c) in self.m.programs.items()}


class TestCandidates(Base):
    def test_only_safe_ones_app_made_first(self):
        got = self.pick()
        self.assertEqual([i["number"] for i in got["items"]], [3000, 2100, 2000])   # 選択中・呼ばれている物・O8000 以上は出ない
        self.assertEqual(got["notes"], [])

    def test_measuring_numbers_and_main_are_kept(self):
        self.assertEqual([i["number"] for i in self.pick(keep=(3000,), main=2100)["items"]], [2000, 900])

    def test_calls_that_cannot_be_followed_leave_only_app_made(self):
        for extra in ("M98P#100 ", "M98<SUB> "):
            self.add(9010, f"%\nO9010(X) \n{extra}\nM99 \n%")
            got = self.pick()
            self.assertEqual([i["number"] for i in got["items"]], [3000])
            self.assertIn("O9010", got["notes"][0])

    def test_unreadable_program(self):
        d, info = self.backup()
        (d / B._safe_rel(PATH + "O2100")).unlink()
        self.assertEqual([i["number"] for i in S.candidates(d, info, PATH, main=900)["items"]], [3000])

    def test_no_main_or_short_list_means_nothing(self):
        d, info = self.backup()
        with self.assertRaises(S.SlotError):
            S.candidates(d, info, PATH, main=None)
        info["programs"]["list_rcs"][0]["rc_all"] = 0
        with self.assertRaises(S.SlotError):
            S.candidates(d, info, PATH, main=900)

    def test_shortage(self):
        self.assertEqual(S.shortage(self.c, nc(7920, 7921, 7922), EOB, PATH), {"new": [7920, 7921, 7922], "left": 1, "short": 2})


class TestFreeAndRestore(Base):
    def setUp(self):
        super().setUp()
        self.main(900)
        self.items = self.pick()["items"][:2]                                         # 3000・2100

    def measure(self):
        """測定用の3本を送って、選んだ形にする。"""
        d = F.run_program_send(self.c, nc(7920, 7921, 7922), EOB, approved=True, folder=PATH, cnc_id=self.id,
                               backup_info={"complete": True, "cnc_id": self.id})
        self.assertTrue(d["ok"], d)
        self.sel[0] = 7922

    def test_there_and_back(self):
        self.assertEqual(self.free(self.items), [3000, 2100])
        self.assertEqual(self.m.remaining, 3)
        self.assertEqual([i["number"] for i in S.pending(self.st)[0]["items"]], [3000, 2100])
        self.measure()
        r = self.restore()
        self.assertEqual((r["ok"], r["restored"], r["left"]), (True, [3000, 2100], []), r["lines"])
        self.assertEqual(self.path1(), self.before)
        self.assertEqual(self.sel[0], 900)
        self.assertEqual(S.pending(self.st), [])
        self.assertEqual(self.restore()["restored"], [])                              # 2度目は何もしない

    def test_needs_the_persons_yes(self):
        with self.assertRaises(S.SlotError):
            self.free(self.items, approved=False)
        self.assertEqual(self.path1(), self.before)

    def test_content_changed_after_backup_is_not_deleted(self):
        self.add(3000, "%\nO3000(CARTO MEASURE) \nG90 \nM30 \n%")
        now = self.path1()
        with self.assertRaises(S.SlotError):
            self.free(self.items)
        self.assertEqual(self.path1(), now)

    def test_local_copy_cannot_be_written_means_nothing_deleted(self):
        from unittest import mock
        with mock.patch.object(S, "_write", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.free(self.items)
        self.assertEqual(self.path1(), self.before)

    def test_running_or_estop_does_nothing(self):
        for k, v in (("run", 3), ("motion", 1), ("emergency", 1)):
            self.m.status[k] = v
            with self.assertRaises(S.SlotError):
                self.free(self.items)
            self.assertEqual(self.path1(), self.before)
            self.m.status[k] = 0
            self.restore()                                                            # 機械にあると確かめて、一覧から外れる
            self.assertEqual(S.pending(self.st), [])

    def test_cut_while_deleting_keeps_the_list(self):
        """1本消した所で LAN が切れる → 一覧に2本とも残る → つなぎ直して戻す。"""
        orig, n = self.c.call, []

        def call(cmd, args=None, **kw):
            if cmd == "prog_delete_same":
                n.append(1)
                if len(n) == 2:
                    raise C.FocasError("lost", "つながりが切れました")
            return orig(cmd, args, **kw)
        self.c.call = call
        with self.assertRaises(S.SlotError):
            self.free(self.items)
        self.assertEqual([i["number"] for i in S.pending(self.st)[0]["items"]], [3000, 2100])
        self.c.call = orig
        r = self.restore()
        self.assertTrue(r["ok"], r["lines"])
        self.assertEqual(self.path1(), self.before)

    def test_power_off_while_writing_back(self):
        """戻す途中で切れて、書きかけが残る → 次は続きから。書きかけだけは入れ替える。"""
        self.free(self.items)
        self.measure()
        orig = self.c.call

        def call(cmd, args=None, **kw):
            if cmd == "prog_write" and args["number"] == 3000:
                self.add(3000, "%\nO3000(CARTO MEASURE) \nG9%")
                raise C.FocasError("lost", "つながりが切れました")
            return orig(cmd, args, **kw)
        self.c.call = call
        r = self.restore()
        self.assertEqual((r["ok"], r["left"]), (False, [3000, 2100]))
        self.c.call = orig
        r = self.restore()
        self.assertTrue(r["ok"], r["lines"])
        self.assertEqual(self.path1(), self.before)

    def test_unreadable_copy_stays_in_the_list_and_the_rest_is_restored(self):
        self.free(self.items)
        rec = S.pending(self.st)[0]
        for k in ("file", "backup"):
            Path(rec["items"][0][k]).write_bytes(b"broken")
        r = self.restore()
        self.assertEqual((r["ok"], r["restored"], r["left"]), (False, [2100], [3000]))
        self.assertEqual([i["number"] for i in S.pending(self.st)[0]["items"]], [3000])

    def test_someone_else_used_the_number(self):
        self.free(self.items)
        self.add(2100, "%\nO2100(NEW ONE) \nM30 \n%")
        r = self.restore()
        self.assertEqual(r["left"], [2100])
        self.assertIn(b"NEW ONE", self.m.programs[PATH + "O2100"][0])

    def test_running_machine_is_not_touched_by_restore(self):
        self.free(self.items)
        self.m.status["run"] = 3
        now = self.path1()
        self.assertEqual(self.restore()["left"], [3000, 2100])
        self.assertEqual(self.path1(), now)

    def test_another_machine_is_not_touched(self):
        self.free(self.items)
        self.m.cnc_id = [1, 2, 3, 4]
        now = self.path1()
        self.assertFalse(self.restore()["ok"])
        self.assertEqual(self.path1(), now)

    def test_broken_list_is_told_not_hidden(self):
        self.free(self.items)
        path = S._dir(self.st, self.id) / "一覧.json"
        path.write_text(json.dumps({"cnc_id": self.id}), encoding="utf-8")
        self.assertIn("読めません", S.pending(self.st)[0]["broken"])
        with self.assertRaises(S.SlotError):
            self.free(self.items)

    def test_helper_refuses_protected_and_selected(self):
        for n in (8100, 9010):
            with self.assertRaises(C.FocasError):
                self.c.call("prog_delete_same", {"folder": PATH, "number": n, "sha256": "0" * 64})
        with self.assertRaises(C.FocasError):
            self.c.call("prog_delete_same", {"folder": PATH, "number": 2100, "sha256": "0" * 64})
        self.assertEqual(self.path1(), self.before)


if __name__ == "__main__":
    unittest.main()
