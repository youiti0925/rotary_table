# -*- coding: utf-8 -*-
"""はじめてモードを編集できる画面の土台（番号・直した分・道を回す）。画面なしで試験する。"""
import tempfile
import unittest
from pathlib import Path

from nd287_app import easy_flow as F
from nd287_app import easy_routes as R
from nd287_app import easy_step_numbers as N
from nd287_app import easy_steps_store as S


class TestNumbers(unittest.TestCase):
    def test_every_step_has_a_number(self):
        # 足し忘れの知らせ。STEPS に手順を足したら easy_step_numbers.NUMBERS にも1行足す
        self.assertEqual(N.missing([s["id"] for s in F.STEPS]), [])

    def test_table_is_consistent(self):
        self.assertEqual(N.problems(), [])

    def test_parse_and_label(self):
        self.assertEqual(N.label("start1"), "No.036")
        self.assertEqual(N.parse("No.036"), 36)
        self.assertEqual(N.step_of(36), "start1")
        self.assertEqual(N.label("zzz"), "番号なし")

    def test_pages_match_machine_in_pages(self):
        import re
        src = (Path(__file__).resolve().parent.parent / "nd287_app" / "easy_machine_in_ui.py").read_text(encoding="utf-8")
        pages = re.search(r"^PAGES = \((.*?)\)", src, re.M).group(1).replace('"', "").replace(" ", "").split(",")
        self.assertEqual(sorted(N.PAGE_NUMBERS), sorted("page:" + p for p in pages if p))


class TestStore(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.shared, self.hist, self.draft = self.d / "s.csv", self.d / "h.csv", self.d / "d.csv"

    def edit(self, sid, **kw):
        return S.make_row(sid, kw, "清水", "PC1", "2026-12-15T09:00")

    def test_untouched_step_uses_base_text(self):
        v = S.view("start1")
        b = S.base_view("start1")
        self.assertEqual((v["title"], v["lines"], v["why"]), (b["title"], b["lines"], b["why"]))
        self.assertFalse(v["edited"])

    def test_same_as_base_is_not_an_edit(self):
        b = S.base_view("start1")
        row = self.edit("start1", 題=b["title"], なぜ=b["why"], 文1=b["lines"][0], 文2=b["lines"][1])
        self.assertTrue(S.is_empty(row))

    def test_draft_publish_history_and_restore(self):
        n = N.number("start1")
        row = self.edit("start1", 題="緑のボタンを押す", 文1="押します", なぜ="準備のため")
        S.save_draft(self.draft, self.shared, {n: row})
        self.assertFalse(self.shared.exists())                       # 下書きは共有に行かない
        res = S.publish(self.shared, self.hist, self.draft, "清水", "PC1", "2026-12-15T09:05")
        self.assertEqual((res["published"], res["conflicts"]), ([n], []))
        v = S.view("start1", S.load(self.shared)[n])
        self.assertEqual((v["title"], v["lines"], v["why"]), ("緑のボタンを押す", ["押します"], "準備のため"))
        self.assertEqual(S.load(self.draft), {})                     # 出した下書きは消える
        h = S.field_history(self.hist, n)
        self.assertIn("題", [x["項目"] for x in h])
        self.assertTrue(S.restore_to_base(self.shared, self.hist, n, "清水", "PC1", "2026-12-15T09:10"))
        self.assertFalse(S.view("start1", S.load(self.shared).get(n))["edited"])

    def test_conflict_is_not_overwritten_silently(self):
        n = N.number("start1")
        S.save_draft(self.draft, self.shared, {n: self.edit("start1", 題="私の題")})    # 私は共有に行が無い状態から始めた
        S.save(self.shared, {n: S.make_row("start1", {"題": "先に出された題"}, "田中", "PC2", "2026-12-15T09:03")})   # その間に田中さんが出した
        res = S.publish(self.shared, self.hist, self.draft, "清水", "PC1", "2026-12-15T09:05")
        self.assertEqual(res["published"], [])
        self.assertEqual(res["conflicts"][0]["theirs_who"], "田中")
        self.assertEqual(S.load(self.shared)[n]["題"], "先に出された題")
        self.assertIn(n, S.load(self.draft))                          # 下書きは残る
        res = S.publish(self.shared, self.hist, self.draft, "清水", "PC1", "2026-12-15T09:06", force=(n,))
        self.assertEqual(res["published"], [n])
        self.assertEqual(S.load(self.shared)[n]["題"], "私の題")

    def test_stale_mark_when_base_text_changed(self):
        n = N.number("start1")
        row = self.edit("start1", 題="X", なぜ="Y")
        row["元の文の印"] = "00000000"
        self.assertTrue(S.view("start1", row)["stale"])
        self.assertFalse(S.view("start1", self.edit("start1", 題="X"))["stale"])

    def test_validate(self):
        self.assertTrue(any("なぜ" in p for p in S.validate("home", self.edit("home", 題="x", なぜ=""))))   # 元の「なぜ」も無い手順
        self.assertEqual(S.validate("home", self.edit("home", 題="x", なぜ="入り口のため")), [])
        self.assertEqual(S.validate("start1", self.edit("start1", 題="x")), [])
        self.assertTrue(S.validate("start1", self.edit("start1", 文1="FOCAS で読みます")))
        self.assertTrue(S.validate("start1", self.edit("start1", 文1="あ" * 100)))
        # 元の文は、直していなければ確かめに引っかからない（全手順）
        for s in F.STEPS:
            if F.WHY.get(s["id"]):
                self.assertEqual(S.validate(s["id"], {}), [], s["id"])

    def test_admin(self):
        self.assertTrue(S.check_admin({"admin_password": "a"}, "a", "清水"))
        self.assertFalse(S.check_admin({"admin_password": "a"}, "a", ""))
        self.assertFalse(S.check_admin({"admin_password": "a"}, "b", "清水"))

    def test_csv_merges_by_row_with_shared_sync(self):
        from nd287_app import shared_sync as SS
        n1, n2 = N.number("start1"), N.number("fields")
        base = self.d / "b.csv"
        S.save(base, {})
        mine, theirs = self.d / "m.csv", self.d / "t.csv"
        S.save(mine, {n1: self.edit("start1", 題="A")})
        S.save(theirs, {n2: self.edit("fields", 題="B")})
        out = SS.merge("はじめて手順.csv", base.read_bytes(), mine.read_bytes(), theirs.read_bytes())
        merged = self.d / "o.csv"
        merged.write_bytes(out if isinstance(out, bytes) else out[0])
        self.assertEqual(sorted(S.load(merged)), sorted([n1, n2]))


class TestRoutes(unittest.TestCase):
    def test_routes_are_subsequences_of_steps(self):
        for r in R.ROUTES:
            for opts in ((), ("tilt",), ("two_axis",), ("renzoku",), ("division",), ("repeat",), ("both",)):
                q = R.run(r, opts)
                self.assertTrue(q, (r, opts))
                idx = [F.INDEX[s] for s in q]
                self.assertEqual(idx, sorted(idx))

    def test_drive_has_no_panel_steps(self):
        q = R.run("drive")
        for s in F.DRIVE_SKIP:
            self.assertNotIn(s, q)

    def test_tilt_adds_work_standard(self):
        self.assertIn("ws_tools", R.run("connect", ("tilt",)))
        self.assertNotIn("ws_tools", R.run("connect"))

    def test_diagram_marks_shared_and_branch_only(self):
        d = R.diagram(("connect", "manual"))
        by = {r["id"]: r for r in d["rows"]}
        self.assertTrue(by["fields"]["all"])
        self.assertFalse(by["params_manual"]["all"])
        self.assertEqual(by["params_manual"]["in"], ["manual"])

    def test_every_varying_step_has_a_condition_label(self):
        self.assertEqual(R.unlabeled(), [])


if __name__ == "__main__":
    unittest.main()


class TestMachineInPages(unittest.TestCase):
    """「機械に入れる」の中の頁（No.301〜）。"""

    def test_pages_come_from_the_real_transition_function(self):
        import re
        from nd287_app import easy_machine_pages as MP
        src = (Path(__file__).resolve().parent.parent / "nd287_app" / "easy_machine_in_ui.py").read_text(encoding="utf-8")
        pages = re.search(r"^PAGES = \((.*?)\)", src, re.M).group(1).replace('"', "").replace(" ", "").split(",")
        self.assertEqual(sorted(MP.PAGES), sorted(pages))                       # 頁の名前が画面と同じ
        seen = set()
        for key in ("unit", "temp", "drive", "other"):
            for hf in (True, False):
                for sk in (True, False):
                    seen |= set(MP.run(key, how_first=hf, set_kind=sk))
        seen |= set(MP.run("unit", switch=True))                                # フル⇔セミの切替の道
        seen |= set(MP.run("unit", full=True))                                  # フルクロ: FSSB の頁を通る道
        self.assertEqual(seen, set(pages))                                      # 抜けた頁・余った頁が無い
        for pg in pages:
            self.assertIn("page:" + pg, S.PAGE_BASE)
            self.assertIsNotNone(N.number("page:" + pg))

    def test_screen_uses_the_function_for_every_simple_transition(self):
        """画面のコードに、移り先を直書きした _go("頁") が残っていない（残るのは「もどる」と最初の頁だけ）。"""
        import re
        root = Path(__file__).resolve().parent.parent / "nd287_app"
        left = []
        for f in ("easy_machine_in_ui.py", "easy_manual_ui.py"):
            for i, ln in enumerate((root / f).read_text(encoding="utf-8").splitlines(), 1):
                m = re.search(r'self\._go\("(\w+)"\)', ln)
                if m and "もどる" not in ln and "選び直す" not in ln:
                    left.append((f, i, m.group(1)))
        # 残っていてよいのは、機械の読み・状態で決まる分かれ目（決まった移り先を持たないもの）
        self.assertLessEqual(len(left), 12, left)

    def test_real_routes_match_expected_orders(self):
        self.assertEqual(R.pages_for("manual"), ["how", "order", "mparams", "mprog"])
        self.assertEqual(R.pages_for("drive"), ["how", "order", "drive", "dprog"])
        c = R.pages_for("connect")
        self.assertEqual(c[:4], ["how", "order", "kind", "motor"])
        self.assertEqual(c[-4:], ["decide", "write", "power", "prog"])

    def test_page_base_text_obeys_rules(self):
        for sid in S.PAGE_BASE:
            self.assertEqual(S.validate(sid, {}), [], sid)


class TestRequests(unittest.TestCase):
    def test_add_close_roundtrip(self):
        import tempfile
        from pathlib import Path
        from nd287_app import easy_steps_store as S
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "頼み.csv"
            S.add_request(p, 12, "  写真が\n古い ", "田中", "PC1", "2026-12-15 10:00")
            S.add_request(p, 12, "字が小さい", "", "PC2", "2026-12-15 10:05")
            self.assertEqual(len(S.open_requests(p)[12]), 2)
            self.assertEqual(S.open_requests(p)[12][0]["頼み"], "写真が 古い")
            with self.assertRaises(ValueError):
                S.add_request(p, 12, "  ", "", "PC", "x")
            with self.assertRaises(ValueError):
                S.add_request(p, 12, "あ" * 121, "", "PC", "x")
            self.assertEqual(S.close_request(p, 12, "t", "PC1", "管理"), 2)
            self.assertEqual(S.open_requests(p), {})
            self.assertEqual(len(S.load_requests(p)), 2)       # 行は消さない
