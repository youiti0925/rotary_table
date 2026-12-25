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

    def test_only_matches_real_table_shape_where_model_cell_holds_the_comma(self):
        """実際の表は 1列目に「RTV-223,SC」が丸ごと入り、2列目が種類（セミ・モーター等）。2026-12-25 会社PCの下見で、2行が拾えなかった。"""
        head = ["型式", "種類", "分割数"]
        S = xlsx([head, ["RTV-223", "セミ・モーター", "36"]])
        L = xlsx([head, ["RTV-223", "セミ・モーター", "36"], ["RTV-223,SC", "セミ・モーター", "72"],
                  ["RTV-223,SC", "フル・スケール付き", "36"], ["RTV-223,SCX", "セミ・モーター", "1"]])
        out = self.tool.only_rows("a.xlsx", S, L, {"RTV-223,SC"})
        d = self.tool.row_diff("a.xlsx", S, out)
        self.assertEqual(len(d), 2)
        self.assertTrue(all("足す  RTV-223,SC," in x for x in d))           # RTV-223,SCX は拾わない

    def test_diff_does_not_confuse_rows_with_the_same_first_three_columns(self):
        """同じ型式・種類・条件名の行が複数ある表（例: RTT-112,FA）でも、同じ表どうしなら違いは0、1行足せば足す1行だけ。"""
        head = ["型式", "種類", "条件", "開始"]
        rows = [head, ["RTT-112", "FA", "セミ", "-110"], ["RTT-112", "FA", "セミ", "-112.5"], ["RTT-112", "FA", "セミ", "0"]]
        same = xlsx(rows)
        self.assertEqual(self.tool.row_diff("a.xlsx", same, xlsx(rows)), [])
        more = xlsx(rows + [["RTV-223", "SC", "セミ", "5"]])
        d = self.tool.row_diff("a.xlsx", same, more)
        self.assertEqual(len(d), 1)
        self.assertIn("足す  RTV-223,SC,セミ,5", d[0])
        rows2 = [rows[0], rows[2], rows[1], rows[3]]                 # 並びだけ違う
        self.assertEqual(self.tool.row_diff("a.xlsx", same, xlsx(rows2)), [])


if __name__ == "__main__":
    unittest.main()


class TestAppMergeWithDuplicateKeys(unittest.TestCase):
    """先頭3列が同じ行が複数ある表（RTT-112,FA など）でも、アプリ本体の合わせ（SS.merge）が行を取り違えない。"""
    HEAD = ["型式", "種類", "条件", "開始"]
    BASE = [HEAD, ["RTT-112", "FA", "セミ", "-110"], ["RTT-112", "FA", "セミ", "-112.5"], ["RTT-112", "FA", "セミ", "0"], ["A", "", "x", "1"]]

    def rows(self, data):
        return SS._xlsx_rows(data)["回転"]

    def test_added_rows_only_when_others_have_duplicates(self):
        S = xlsx(self.BASE + [["他PC", "", "y", "9"]])                   # 共有は他のPCが1行足した
        L = xlsx(self.BASE + [["RTV-223", "SC", "セミ", "5"]])           # このPCは1行足した
        out, _notes = SS.merge("測定条件_種類別.xlsx", xlsx(self.BASE), L, S)
        got = self.rows(out)
        want = self.BASE + [["他PC", "", "y", "9"], ["RTV-223", "SC", "セミ", "5"]]
        self.assertEqual(got, want)                                      # 重複のある3行は、値も並びも同じ

    def test_when_shared_is_unchanged_the_app_writes_this_pcs_file_as_is(self):
        # 共有が前に合わせた時のまま（S==B）なら、合わせ(merge)は呼ばず、このPCの中身がそのまま共有へ行く
        import inspect
        src = inspect.getsource(SS._sync_one)
        self.assertIn("if S == B:\n        result, notes = L, []", src)
