# -*- coding: utf-8 -*-
"""出し先（easy_dest・easy_flow.set_assignments・easy_steps_store の読み書き）の試験。2026-12-15 設計 §2。"""
import itertools
import unittest

from nd287_app import easy_dest as D
from nd287_app import easy_flow as F
from nd287_app import easy_routes as R
from nd287_app import easy_steps_store as S
from nd287_app import easy_step_numbers as N


def all_ctx():
    keys = dict(detector=("", "セミ", "フル"), tilt=(False, True), vertical=(False, True), axis_other=([], ["Y"]), skip_machine=(False, True),
                drive_unit=(False, True), cond_kind=("", "division", "repeat", "one"), rz_unit=(1, 2), rz_pos=(0, 1))
    names = list(keys)
    for vals in itertools.product(*[keys[k] for k in names]):
        yield dict(zip(names, vals))


class TestFacets(unittest.TestCase):
    def test_exactly_one_label_per_closed_facet(self):
        for ctx in all_ctx():
            for f in ("測るもの", "軸の数", "道", "検出器", "回"):
                hit = [l for l, fn in dict(D.FACETS)[f] if fn(ctx)]
                self.assertEqual(len(hit), 1, (f, ctx, hit))

    def test_old_tags_same_as_new_labels(self):
        for tag, (f, ls) in D.OLD_TAGS.items():
            for ctx in all_ctx():
                old = F.ADDED_TAGS[tag](ctx)
                new = D.evaluate([{f: ls}], ctx)
                self.assertEqual(old, new, (tag, ctx))
        self.assertEqual(set(D.OLD_TAGS) | {"いつも", "駆動装置でないとき"} , set(F.ADDED_TAGS) | set(D.OLD_TAGS))

    def test_parse_format_roundtrip(self):
        for t in ("測るもの=傾斜+縦置き回転;道=つなぐ+つながない | 軸の数=2軸", "測るもの=傾斜", "出さない", "いつも"):
            g = D.parse(t)
            self.assertIsNotNone(g, t)
            self.assertEqual(D.format(D.parse(D.format(g))), D.format(g))
        self.assertEqual(D.format(D.parse("道=つなぐ+つながない+駆動装置")), "いつも")     # 全部＝どれでも
        for bad in ("道=ほげ", "ほげ=傾斜", "測るもの=", "傾斜", "測るもの=傾斜|測るもの=傾斜|測るもの=傾斜|測るもの=傾斜"):
            self.assertIsNone(D.parse(bad), bad)

    def test_store_text_keeps_old_form_when_possible(self):
        self.assertEqual(D.store_text(D.parse("測るもの=傾斜;道=つなぐ")), "傾斜を測るとき,機械につなぐ道")
        self.assertEqual(D.store_text(D.parse("測るもの=傾斜+縦置き回転")), "測るもの=傾斜+縦置き回転")
        for t in ("傾斜を測るとき,機械につなぐ道", "測るもの=傾斜+縦置き回転"):
            self.assertEqual(D.format(D.read_text(D.store_text(D.read_text(t)))), D.format(D.read_text(t)))

    def test_never_matches(self):
        self.assertTrue(D.never_matches(D.parse("出さない")))
        self.assertFalse(D.never_matches(D.parse("測るもの=傾斜")))
        self.assertTrue(D.never_matches([{"測るもの": frozenset({"傾斜"})}, ][:0]))

    def test_label(self):
        self.assertEqual(D.label(D.parse("測るもの=傾斜+縦置き回転;道=駆動装置")), "傾斜・縦置き回転かつ駆動装置")
        self.assertEqual(D.label(D.parse("いつも")), "いつも")


class TestAssignments(unittest.TestCase):
    def tearDown(self):
        F.set_assignments({})

    def test_roster_is_the_ws_steps(self):
        ws = [s["id"] for s in F.STEPS if s["id"].startswith("ws_") and s["id"] != "ws_backlash"]
        self.assertEqual(sorted(ws), sorted(F.ASSIGNABLE))
        for sid in F.ASSIGNABLE:
            st = F.step(sid)
            self.assertEqual(st["kind"], "machine", sid)
            self.assertFalse(st.get("detect"), sid)
            self.assertIsNotNone(N.number(sid), sid)
        self.assertEqual(D.format(D.parse(F.DEFAULT_DEST)), F.DEFAULT_DEST)

    def test_default_is_unchanged(self):
        before = {(r, o): R.run(r, o) for r in R.ROUTES for o in ((), ("tilt",), ("tilt", "two_axis"))}
        F.set_assignments({s: D.parse(F.DEFAULT_DEST) for s in F.ASSIGNABLE})
        after = {(r, o): R.run(r, o) for r in R.ROUTES for o in ((), ("tilt",), ("tilt", "two_axis"))}
        self.assertEqual(before, after)

    def test_vertical_rotation_gets_the_standard_when_assigned(self):
        self.assertIn("ws_tools", R.run("connect", ("vertical",)))       # 直していない元の出し先: 傾斜と縦置き回転（2026-12-26 ゆうさん「回転もほぼ一緒」）
        self.assertNotIn("ws_tools", R.run("connect", ("vertical",), extra={"meter": "carto"}))   # レニショーは分割測定機の手順を出さない
        self.assertIn("ws_check", R.run("connect", (), extra={"meter": "carto"}))                 # 回転でも、仕様確認・記入・片付けの3つは出す
        F.set_assignments({s: D.parse("測るもの=傾斜+縦置き回転") for s in F.ASSIGNABLE})
        self.assertIn("ws_tools", R.run("connect", ("vertical",)))
        self.assertIn("ws_tools", R.run("connect", ("tilt",)))
        self.assertNotIn("ws_tools", R.run("connect", ()))              # 横置き回転には出ない

    def test_nowhere_and_always_reach_finish(self):
        for text in ("出さない", "いつも", "道=駆動装置", "測るもの=縦置き回転;軸の数=2軸"):
            F.set_assignments({s: D.parse(text) for s in F.ASSIGNABLE})
            for r in R.ROUTES:
                for o in ((), ("tilt",), ("vertical",), ("two_axis", "tilt")):
                    self.assertEqual(R.run(r, o)[-1], "finish", (text, r, o))

    def test_non_roster_is_ignored(self):
        F.set_assignments({"start1": D.parse("出さない"), "ws_backlash": D.parse("出さない")})
        self.assertIn("start1", R.run("connect"))
        self.assertEqual(F._ASSIGN, {})

    def test_label_follows_assignment(self):
        self.assertTrue(R.label_of("ws_tools").startswith("傾斜を測るとき"))
        F.set_assignments({"ws_tools": D.parse("測るもの=傾斜+縦置き回転")})
        self.assertIn("縦置き回転", R.label_of("ws_tools"))
        self.assertIn("1つの製品で最初の1回だけ", R.label_of("ws_tools"))


class TestStore(unittest.TestCase):
    def tearDown(self):
        F.set_assignments({})
        F.set_added_steps([])

    def test_row_roundtrip_for_builtin(self):
        n = N.number("ws_tools")
        row = S.make_row("ws_tools", {"出す条件": "測るもの=傾斜+横置き回転"}, "管理", "PC", "t")
        self.assertEqual(row["出す条件"], "測るもの=傾斜+横置き回転")
        self.assertFalse(S.is_empty(row))
        self.assertEqual(S.validate("ws_tools", row), [])
        ov = S.dest_overrides({n: row})
        self.assertEqual(D.format(ov["ws_tools"]), "測るもの=傾斜+横置き回転")
        same = S.make_row("ws_tools", {"出す条件": F.DEFAULT_DEST}, "管理", "PC", "t")      # 元と同じ→空
        self.assertEqual(same["出す条件"], "")
        self.assertTrue(S.is_empty(same))

    def test_never_matching_is_reported(self):
        row = S.make_row("ws_tools", {"出す条件": "測るもの=傾斜"}, "", "", "")
        row["出す条件"] = "測るもの=傾斜"
        self.assertEqual(S.validate("ws_tools", row), [])
        row["出す条件"] = "ほげ=1"
        self.assertTrue(S.validate("ws_tools", row))

    def test_added_step_new_form(self):
        spec = {"number": 501, "kind": "やりました", "anchor": "start1", "side": "後", "tags": [],
                "dest": D.parse("測るもの=縦置き回転"), "title": "試し", "lines": ["x"], "why": "y", "state": ""}
        F.set_added_steps([spec])
        self.assertNotIn("add501", R.run("connect", ()))
        self.assertIn("add501", R.run("connect", ("vertical",)))

    def test_old_tags_still_read(self):
        rows = {501: {"足した手順の種類": "やりました", "場所": "No.%03d の後" % N.number("start1"), "題": "a", "なぜ": "b",
                      "出す条件": "傾斜を測るとき,機械につなぐ道", "文1": "c"}}
        sp = S.added_specs(rows)
        self.assertEqual(sp[0]["tags"], ["傾斜を測るとき", "機械につなぐ道"])
        self.assertIsNone(sp[0]["dest"])


if __name__ == "__main__":
    unittest.main()


class TestPlacementStep(unittest.TestCase):
    def tearDown(self):
        F.set_assignments({})

    def test_asked_only_when_a_dest_separates_the_placements(self):
        self.assertIn("placement", R.run("connect", ("vertical",)))                 # 直していない作業標準は縦置きだけ回転に出す→置き方を聞く
        self.assertNotIn("placement", R.run("connect", ("vertical",), extra={"meter": "carto"}))   # レニショーは聞かない
        F.set_assignments({x: D.parse("測るもの=傾斜+縦置き回転") for x in F.ASSIGNABLE})
        self.assertIn("placement", R.run("connect", ("vertical",)))
        self.assertNotIn("placement", R.run("connect", ("tilt",)))                  # 傾斜では聞かない
        F.set_assignments({x: D.parse("測るもの=傾斜+縦置き回転+横置き回転") for x in F.ASSIGNABLE})   # 回転は置き方に関係なく出す
        self.assertNotIn("placement", R.run("connect", ("vertical",)))
        F.set_assignments({x: D.parse("つなぐ".join(["道=", ""])) for x in F.ASSIGNABLE})          # 置き方に触れない出し先
        self.assertNotIn("placement", R.run("connect", ("vertical",)))

    def test_placement_is_before_the_standard_and_numbered(self):
        self.assertLess(F.INDEX["placement"], F.INDEX["ws_tools"])
        self.assertEqual(N.number("placement"), 55)

    def test_known_or_drive_area_skips_asking(self):
        F.set_assignments({"ws_tools": D.parse("測るもの=縦置き回転")})
        self.assertIn("placement", R.run("connect", ("vertical",)))
        self.assertNotIn("placement", R.run("connect", ("vertical",), extra={"vertical_known": True}))


    def test_next_is_enabled_once_an_answer_is_selected(self):
        self.assertTrue(F.done_now("placement", F.machine_state(None, None, online=False), {"vertical": False}))
        self.assertFalse(F.done_now("placement", F.machine_state(None, None, online=False), {}))


class TestAreaFacet(unittest.TestCase):
    def tearDown(self):
        F.set_assignments({})
        F.set_added_steps([])

    def test_area_only_matches_when_set(self):
        g = D.parse("エリア=中間分割縦")
        self.assertTrue(D.evaluate(g, {"drive_area": "中間分割縦"}))
        self.assertFalse(D.evaluate(g, {"drive_area": "中間分割1"}))
        self.assertFalse(D.evaluate(g, {}))

    def test_detector_facet(self):
        """検出器の札: ctx["detector"] が「フル」ならフル・それ以外（未設定も）はセミ。書き方も読み書きできる。"""
        g = D.parse("検出器=フル")
        self.assertEqual(D.format(g), "検出器=フル")
        self.assertTrue(D.evaluate(g, {"detector": "フル"}))
        self.assertFalse(D.evaluate(g, {"detector": "セミ"}))
        self.assertFalse(D.evaluate(g, {}))
        self.assertTrue(D.evaluate(D.parse("検出器=セミ"), {}))
        self.assertTrue(D.evaluate(D.parse("検出器=フル;測るもの=傾斜"), {"detector": "フル", "tilt": True}))

    def test_unknown_facet_from_a_newer_or_older_version_falls_back(self):
        """古い版と新しい版が混ざる間: 知らない仲間・札の行は読めない(None)＝今までどおりの動き。検出器の札を知らない版でも、
        他の行は壊れない。検出器の無い古い行は、新しい版でもそのまま読める。"""
        self.assertIsNone(D.parse("未来の仲間=あ"))
        self.assertIsNone(D.parse("検出器=半分"))
        self.assertIsNone(S._new_dest("未来の仲間=あ"))
        self.assertEqual(D.format(D.parse("測るもの=傾斜;道=つなぐ")), "測るもの=傾斜;道=つなぐ")
        self.assertTrue(D.evaluate(D.parse("測るもの=傾斜"), {"tilt": True}))
        # 「全部にチェック」は仲間を書かないのと同じ（検出器の両方を選んでも、条件にならない）
        self.assertEqual(D.parse("検出器=セミ+フル"), [dict()])

    def test_detector_option_in_the_flow_diagram(self):
        """流れ図の「フルクロで見る」: 今ある手順はどれも検出器で出入りしない＝図は変わらない（変わる手順を足すと変わる）。"""
        a = R.diagram(("connect",), ())
        b = R.diagram(("connect",), ("full",))
        self.assertEqual([r["id"] for r in a["rows"]], [r["id"] for r in b["rows"]])

    def test_area_before_machine_in_is_reported(self):
        base = dict(kind="やりました", 題="a", なぜ="b", 出す条件="エリア=中間分割縦")
        row = S.make_row("add501", {"足した手順の種類": "やりました", "題": "a", "なぜ": "b", "場所": "No.002 の後", "出す条件": "エリア=中間分割縦"}, "", "", "")
        self.assertTrue(any("No.007" in p for p in S.validate_added(row, {})))
        row["場所"] = "No.020 の後"
        self.assertEqual(S.validate_added(row, {}), [])


class TestModelFacet(unittest.TestCase):
    def tearDown(self):
        F.set_assignments({})
        F.set_added_steps([])

    def test_model_match_front_and_case(self):
        g = D.parse("型式=rtv-231 + TWA-160")
        self.assertEqual(D.format(g), "型式=RTV-231+TWA-160")
        self.assertTrue(D.evaluate(g, {"model": "RTV-231"}))
        self.assertTrue(D.evaluate(g, {"model": "rtv-231,ZA"}))      # 型式の後ろの「,ZA」も前から一致
        self.assertFalse(D.evaluate(g, {"model": "RTV-23"}))
        self.assertFalse(D.evaluate(g, {}))
        self.assertIsNone(D.parse("型式="))
        self.assertIsNone(D.to_old_tags(g))
        self.assertIn("型式 RTV-231", D.label(g))

    def test_combined_with_other_facets_and_roundtrip(self):
        g = D.parse("測るもの=傾斜+縦置き回転;型式=RTV")
        self.assertEqual(D.format(D.parse(D.format(g))), D.format(g))
        self.assertTrue(D.evaluate(g, {"tilt": True, "model": "RTV-1"}))
        self.assertFalse(D.evaluate(g, {"tilt": True, "model": "TWA"}))
        self.assertFalse(D.never_matches(g))

    def test_added_step_per_model(self):
        spec = {"number": 501, "kind": "やりました", "anchor": "start1", "side": "後", "tags": [],
                "dest": D.parse("型式=TWA-160"), "title": "t", "lines": ["x"], "why": "y", "state": ""}
        F.set_added_steps([spec])
        self.assertIn("add501", R.run("connect", (), extra={"model": "TWA-160"}))
        self.assertNotIn("add501", R.run("connect", (), extra={"model": "RTV-231"}))
        self.assertNotIn("add501", R.run("connect", ()))


class TestVariants(unittest.TestCase):
    def setUp(self):
        S.set_model("")
        S._VARIANTS = {}

    tearDown = setUp

    def _row(self, n, models, **f):
        fields = {"場所": "No.%03d" % N.number("override"), "出す条件": "型式=" + models}
        fields.update(f)
        return S.make_row("override@%d" % n, fields, "管理", "PC", "t")

    def test_ids_and_numbers(self):
        self.assertEqual(N.number("override@1001"), 1001)
        self.assertEqual(S._t("override@1001"), "override")
        r = self._row(1001, "RTV-231", 題="x")
        self.assertEqual(S.variant_id(1001, r), "override@1001")
        self.assertEqual(S.variant_models(r), ["RTV-231"])
        self.assertEqual(S.validate("override@1001", r), [])
        r2 = self._row(1002, "")
        r2["出す条件"] = ""
        self.assertTrue(S.validate("override@1002", r2))

    def test_overrides_swap_only_for_matching_model(self):
        base = {"題": "標準の題", "文1": "標準の文", "なぜ": "標準のなぜ"}
        v = self._row(1001, "RTV-231+TWA-160", 文1="RTV用の文", 写真1="a.jpg")
        S._VARIANTS = {"override": [(frozenset(S.variant_models(v)), v)]}
        S.set_model("RTV-231,ZA")
        ov = S.overrides("override", base)
        self.assertEqual(ov["lines"], ["RTV用の文"])
        self.assertEqual(ov["title"], "標準の題")                 # 入れていない項目は元のまま
        self.assertEqual([n for n, _c in ov["photos"]], ["a.jpg"])
        S.set_model("WBX")
        ov2 = S.overrides("override", base)
        self.assertEqual(ov2["lines"], ["標準の文"])
        self.assertEqual(ov2["photos"], [])
        S.set_model("")
        self.assertEqual(S.overrides("override", base)["lines"], ["標準の文"])

    def test_load_for_run_reads_variants_and_ignores_them_as_steps(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            v = self._row(1001, "RTV", 文1="RTV用")
            S.save(S.master_path(None, Path(d)), {1001: v})
            rows = S.load_for_run(None, Path(d))
            self.assertEqual(rows, {})                          # 型式別の版は、ふつうの手順の行には入らない
            S.set_model("RTV-1")
            self.assertEqual(S.overrides("override", None)["lines"], ["RTV用"])
