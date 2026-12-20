# -*- coding: utf-8 -*-
"""機械に増えた古い測定プログラムの片付け（2026-12-05 利用者: 増える一方なので、アプリが作ったものは消せるように）。
消すのはこのアプリが作ったもの（頭が ND287 など）だけ。手で作ったものは、頼まれても消さない。"""
import tempfile
import unittest

from fake_client import DirectClient
from nd287_app import fanuc
from nd287_app import focas_backup as B
from nd287_app import focas_ops as O

FOLDER = "//CNC_MEM/USER/PATH1/"
EOB = fanuc.DEFAULT_EOB


def titled(n, title, body="G90"):
    return fanuc.nc_bytes(f"%\nO{n:04d}({title})\n{body}\nM30\n%\n", EOB)


class TestLeftovers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.c = DirectClient({}).connect()
        self.addCleanup(self.c.close)
        res = B.take_backup(self.c, self.tmp.name, {}, purpose="測定プログラム書込前")
        self.cid = self.c.call("identify")["cnc_id"]
        for n, t in ((160, "MEASURE KEISHA BUNKATSU"), (161, "ND287 TWA-160 BUNKATSU SAIGEN"), (1610, "SAIGEN SUB"),
                     (7900, "ND287 TWA-160 BUNKATSU")):
            r = O.run_programs_send(self.c, titled(n, t), EOB, approved=True, folder=FOLDER, cnc_id=self.cid,
                                    backup_info=res.info)
            self.assertTrue(r["ok"], r)
        res = B.take_backup(self.c, self.tmp.name, {}, purpose="測定プログラム書込前")
        self.assertTrue(res.complete, res.problems)
        self.backup = res.folder

    def test_lists_only_app_made_and_keeps_the_current_numbers(self):
        got = O.app_leftovers(self.backup, folder=FOLDER, keep=[7900, 7901, 7910])
        self.assertEqual([g["number"] for g in got], [160, 161, 1610])
        self.assertNotIn(901, [g["number"] for g in got])               # 偽物の機械の手作りの O901 は出ない

    def test_delete_only_after_approval_and_only_app_made(self):
        items = O.app_leftovers(self.backup, folder=FOLDER, keep=[7900])
        with self.assertRaises(O.WriteRefused):
            O.run_leftover_delete(self.c, items, approved=False, folder=FOLDER, cnc_id=self.cid)
        with self.assertRaises(O.WriteRefused):
            O.run_leftover_delete(self.c, items, approved=True, folder=FOLDER, cnc_id="OTHER")
        res = O.run_leftover_delete(self.c, items, approved=True, folder=FOLDER, cnc_id=self.cid)
        self.assertTrue(all(r["ok"] for r in res), res)
        for n in (160, 161, 1610):
            self.assertNotIn(FOLDER + f"O{n}", self.c.machine.programs)
        self.assertIn(FOLDER + "O7900", self.c.machine.programs)         # 選んでいないものは残る
        # 手で作ったもの（O901）は、頼まれても消さない
        before = dict(self.c.machine.programs)
        res = O.run_leftover_delete(self.c, [{"number": 901, "comment": "ND287 X"}], approved=True,
                                    folder=FOLDER, cnc_id=self.cid)
        self.assertFalse(res[0]["ok"])
        self.assertEqual(self.c.machine.programs, before)

    def test_running_machine_is_not_touched(self):
        items = O.app_leftovers(self.backup, folder=FOLDER, keep=[])
        self.c.machine.status["run"] = 3
        res = O.run_leftover_delete(self.c, items[:1], approved=True, folder=FOLDER, cnc_id=self.cid)
        self.assertFalse(res[0]["ok"])
        self.assertIn(FOLDER + "O160", self.c.machine.programs)


    def test_selected_program_is_switched_before_delete(self):
        """消すプログラムが選ばれていたら、先に別のプログラムを選んでから消す（2026-12-20 ゆうさん）。"""
        items = O.app_leftovers(self.backup, folder=FOLDER, keep=[7900])
        self.c.lib.sc["main_prog"] = 160
        res = O.run_leftover_delete(self.c, items[:1], approved=True, folder=FOLDER, cnc_id=self.cid, prefer_select=7900)
        self.assertTrue(res[0]["ok"], res)
        self.assertEqual(self.c.lib.sc["main_prog"], 7900)
        self.assertNotIn(FOLDER + "O160", self.c.machine.programs)

    def test_not_deleted_when_cannot_switch(self):
        items = O.app_leftovers(self.backup, folder=FOLDER, keep=[7900])
        self.c.lib.sc["main_prog"] = 160
        self.c.lib.sc["search_ignored"] = True
        res = O.run_leftover_delete(self.c, items[:1], approved=True, folder=FOLDER, cnc_id=self.cid, prefer_select=7900)
        self.assertFalse(res[0]["ok"], res)
        self.assertIn(FOLDER + "O160", self.c.machine.programs)

    def test_send_selects_main_program(self):
        res = B.take_backup(self.c, self.tmp.name, {}, purpose="測定プログラム書込前")
        r = O.run_programs_send(self.c, titled(7950, "ND287 X"), EOB, approved=True, folder=FOLDER, cnc_id=self.cid,
                                backup_info=res.info)
        self.assertTrue(r["ok"], r)
        self.assertTrue(r["select"]["ok"], r)
        self.assertEqual(self.c.lib.sc["main_prog"], 7950)
        self.assertTrue(any("選びました" in t for t in O.describe_program_send(r)))


if __name__ == "__main__":
    unittest.main()
