# -*- coding: utf-8 -*-
"""マスタだけを共有へ送る道具: 下見は何も書かず、送る行を出す。--send はアプリと同じ決まりで、変えた行だけを共有へ当てる（偽の共有で）。"""
import importlib.util
import io
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import openpyxl

from nd287_app import shared_sync as SS

TOOL = Path(__file__).resolve().parent.parent / "tools" / "マスタだけ共有へ送る.py"


def load_tool():
    spec = importlib.util.spec_from_file_location("master_send_tool", TOOL)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def xlsx(rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "回転"
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


class TestTool(unittest.TestCase):
    def setUp(self):
        t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, t, True)
        self.app, self.root = t / "app", t / "srv"
        for d in (self.app / SS.MASTER_DIR / SS.BASE_DIR_NAME, self.root / SS.MASTER_DIR):
            d.mkdir(parents=True)
        head = ["型式", "種類", "分割数"]
        base = [head, ["RTV-223", "", "36"]]
        self.name = "測定条件_種類別.xlsx"
        (self.app / SS.MASTER_DIR / SS.BASE_DIR_NAME / self.name).write_bytes(xlsx(base))
        (self.root / SS.MASTER_DIR / self.name).write_bytes(xlsx(base + [["他PC", "", "10"]]))   # 共有は他のPCが1行足した
        (self.app / SS.MASTER_DIR / self.name).write_bytes(xlsx(base + [["RTV-223", "SC", "72"], ["RTV-223", "SC2", "36"]]))
        import os, time
        old = time.time() - 600
        os.utime(self.app / SS.MASTER_DIR / self.name, (old, old))
        (self.app / "settings.json").write_text('{"shared_root": "%s", "shared_enabled": true}' % str(self.root).replace("\\", "/"))
        self.tool = load_tool()

    def run_tool(self, *extra):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = self.tool.main(["x", "--app", str(self.app), *extra])
        return rc, buf.getvalue()

    def test_preview_lists_only_the_two_rows_and_writes_nothing(self):
        before = (self.root / SS.MASTER_DIR / self.name).read_bytes()
        rc, out = self.run_tool()
        self.assertEqual(rc, 0)
        self.assertIn("足す  RTV-223,SC,72", out)
        self.assertIn("足す  RTV-223,SC2,36", out)
        self.assertEqual(out.count("足す"), 2)
        self.assertNotIn("消える", out)
        self.assertEqual((self.root / SS.MASTER_DIR / self.name).read_bytes(), before)
        self.assertFalse((self.root / SS.MASTER_DIR / SS.LOCK_NAME).exists())

    def test_send_adds_rows_keeps_other_pcs_row_and_backs_up(self):
        rc, out = self.run_tool("--send")
        self.assertEqual(rc, 0)
        rows = SS._xlsx_rows((self.root / SS.MASTER_DIR / self.name).read_bytes())["回転"]
        flat = [",".join(r) for r in rows]
        self.assertIn("RTV-223,SC,72", flat)
        self.assertIn("他PC,,10", flat)                               # 他のPCの行は消えない
        self.assertFalse((self.root / SS.MASTER_DIR / SS.LOCK_NAME).exists())
        self.assertTrue(list((self.root / SS.MASTER_DIR / SS.BACKUP_DIR).glob("*")))   # 共有の前の中身が控えに残る
        rc, out = self.run_tool()
        self.assertIn("送る物はありません", out)

    def test_only_sends_just_the_named_rows_and_leaves_the_rest(self):
        # このPCでは SC のほかに、別の型式の行も直してある（これは送らない）
        lp = self.app / SS.MASTER_DIR / self.name
        rows = SS._xlsx_rows(lp.read_bytes())["回転"] + [["別の型式", "", "99"]]
        lp.write_bytes(xlsx(rows))
        import os, time
        old = time.time() - 600
        os.utime(lp, (old, old))
        rc, out = self.run_tool("--only", "RTV-223,SC")
        self.assertEqual(out.count("足す"), 1)
        self.assertIn("RTV-223,SC,72", out)
        before = (self.root / SS.MASTER_DIR / self.name).read_bytes()
        rc, out = self.run_tool("--only", "RTV-223,SC")           # 下見は書かない
        self.assertEqual((self.root / SS.MASTER_DIR / self.name).read_bytes(), before)
        rc, out = self.run_tool("--only", "RTV-223,SC", "--send")
        flat = [",".join(r) for r in SS._xlsx_rows((self.root / SS.MASTER_DIR / self.name).read_bytes())["回転"]]
        self.assertIn("RTV-223,SC,72", flat)
        self.assertIn("他PC,,10", flat)
        self.assertNotIn("別の型式,,99", flat)
        self.assertNotIn("RTV-223,SC2,36", flat)
        self.assertFalse((self.root / SS.MASTER_DIR / SS.LOCK_NAME).exists())
        self.assertTrue(list((self.root / SS.MASTER_DIR / SS.BACKUP_DIR).glob("*")))
        rc, out = self.run_tool("--only", "RTV-223,SC")
        self.assertIn("もう共有にあります", out)


if __name__ == "__main__":
    unittest.main()
