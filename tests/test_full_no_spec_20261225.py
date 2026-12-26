# -*- coding: utf-8 -*-
"""フル・スケール付きの測定に、規格書が「スケールフィードバック無し」だけの規格（RTV-223 の割出30・再現4）と統一の隣接10秒を
当てない（2026-12-25 RTV-223,SC フルクロで赤が6件出た。ゆうさん「223のフルクロって測定交差って実測値やから規格ないようなもん」）。
セミ・登録の無い型式は今までどおり。"""
import copy
import os
import shutil
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

from nd287_app import gui  # noqa: E402
from nd287_app.firestore_sync import ng_items, overall_judgement  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

CSV = ("型式,測り方,項目,許容値,出典,要確認\n"
       "\"RTV-223,※※\",,割出精度（回転）,30,835-KQ-691-01 p1 y.pdf,\n"
       "\"RTV-223,※※\",,再現精度（回転）,4,835-KQ-691-01 p1 y.pdf,\n"
       "\"RTV-229,※※\",,割出精度（回転）,30,845-KQ-137-01 p1 y.pdf,\n")      # 条件は「スケール無し」。ゆうさんが言ったのは RTV-223 だけ


class TestFullNoSpec(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from nd287_app import settings as S
        cls._tmp = tempfile.mkdtemp()
        cls._orig_path = S.settings_path
        S.settings_path = lambda: Path(cls._tmp) / "settings.json"
        cls.csv = Path(cls._tmp) / "精度規格.csv"
        cls.csv.write_text(CSV, encoding="utf-8-sig")

    @classmethod
    def tearDownClass(cls):
        from nd287_app import settings as S
        S.settings_path = cls._orig_path
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def setUp(self):
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        st = copy.deepcopy(DEFAULTS)
        t = Path(tempfile.mkdtemp(dir=self._tmp))
        st.update(focas_auto_find=False, save_root=str(t / "save"), bs_save_root=str(t / "bs"),
                  webapp_sync_enabled=False, accuracy_spec_csv=str(self.csv),
                  user_rotary_csv=str(t / "r.csv"), user_tilt_csv=str(t / "t.csv"),
                  user_rotary_repeat_csv=str(t / "rr.csv"), user_tilt_repeat_csv=str(t / "tr.csv"))
        self.w = gui.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        self.w.flow_timer.stop()
        self.w.blink_timer.stop()

    def tearDown(self):
        self.w.flow_timer.stop()
        self.w.blink_timer.stop()
        self.w.close()
        self.w.deleteLater()

    def _set(self, model, kind):
        w = self.w
        w.e_model.setText(model)
        w.kind_by_axis[w._axis_tilt()] = kind

    def test_full_has_no_spec(self):
        w = self.w
        self._set("RTV-223,SC", "フル・スケール付き")
        self.assertTrue(w.spec_none_for_kind())
        self.assertEqual(w.accuracy_spec(), {})
        self.assertIsNone(w.adjacent_limit())
        for grp in ("wheel", "worm"):
            for kind in ("pp", "single", "adjacent"):
                self.assertIsNone(w._spec_limit(grp, kind), (grp, kind))
        self.assertEqual(w._spec_text("wheel", "adjacent"), "—")
        # 検査アプリへ送る判定・NG件数にも出ない（隣接13秒でも）
        rows = [("ウォーム CW 隣接誤差", '13.0"'), ("ホイール CW 隣接誤差", '11.0"')]
        self.assertEqual(ng_items(rows, w.adjacent_limit_for_judge()), [])
        self.assertNotEqual(overall_judgement(rows, w.adjacent_limit_for_judge()), "NG")

    def test_other_model_full_keeps_unified_adjacent(self):
        w = self.w
        self._set("RTV-229,SC", "フル・スケール付き")      # 規格書の30秒（スケール無し）は当てないが、統一の隣接10秒は今までどおり
        self.assertFalse(w.spec_none_for_kind())
        self.assertEqual(w.accuracy_spec(), {})
        self.assertEqual(w.adjacent_limit(), 10.0)

    def test_semi_keeps_spec(self):
        w = self.w
        self._set("RTV-223,SC", "セミ・モーター")
        self.assertFalse(w.spec_none_for_kind())
        self.assertEqual(w._spec_limit("wheel", "pp"), 30)
        self.assertEqual(w.adjacent_limit(), 10.0)
        self.assertEqual(w._spec_limit("wheel", "single"), 5.0)

    def test_unregistered_model_keeps_unified(self):
        w = self.w
        self._set("RTT-999", "フル・スケール付き")
        self.assertFalse(w.spec_none_for_kind())
        self.assertEqual(w.adjacent_limit(), 10.0)
        self.assertEqual(w._spec_limit("wheel", "single"), 5.0)
        rows = [("ホイール CW 隣接誤差", '11.0"')]
        self.assertEqual(ng_items(rows, w.adjacent_limit_for_judge()), ["ホイール CW 隣接誤差"])

    def _red_count(self):
        import numpy as np
        w = self.w
        t = list(range(0, 360, 10))
        d = [(36.0 if i % 2 else -36.0) * (1 if k != "x" else 1) for i in range(len(t)) for k in "x"]   # 隣接が大きく外れる並び
        devs = {k: (t, d) for k in ("wheel_cw", "wheel_ccw")}
        w._render_accuracy_tables(devs)
        w.table_series.setVisible(True); w.table_series2.setVisible(True); w.table_misc.setVisible(True)
        return len([x for x in w._flow_ng_items() if "精度PP" in x[0] or "隣接" in x[0] or "単一" in x[0] or x[1].strip().endswith('"')])

    def test_suffixed_model_with_plain_csv_row(self):
        """社内の表の行が「RTV-223」（枝番の指定なし）でも、型式「RTV-223,SA」のフルは規格なし。傾きも赤にしない。"""
        self.csv.write_text("型式,測り方,項目,許容値,出典,要確認\n"
                            "RTV-223,セミ,割出精度（回転）,30,845-KQ-076-01 p1 y.pdf,\n", encoding="utf-8-sig")
        self.addCleanup(self.csv.write_text, CSV, encoding="utf-8-sig")
        w = self.w
        w.master_judge = {"slope_h": 3.0, "slope_w": 5.0}
        self._set("RTV-223,SA", "フル・スケール付き")
        self.assertTrue(w.spec_none_for_kind())
        self.assertIsNone(w.adjacent_limit())
        self.assertIsNone(w._spec_limit("wheel", "slope"))
        self.assertEqual(w.slope_judgement_rows({"wheel_cw": {"slope": 9.0}}), [])
        self._set("RTV-223,SA", "セミ・モーター")                 # セミは今までどおり
        self.assertEqual(w._spec_limit("wheel", "slope"), 3.0)
        self.assertEqual(w.adjacent_limit(), 10.0)

    def test_wording_is_no_spec_not_unregistered(self):
        """規格が無いと決まっている物は「未登録」と書かない（登録が要るように読める）。"""
        from nd287_app import easy_live, flow_guide
        self.assertIn("規格なし・実測値", easy_live.verdict(0, False, spec_none=True)[1])
        self.assertIn("未登録", easy_live.verdict(0, False)[1])
        kw = dict(nd_ok=True, finished=True, count=(10, 10))
        self.assertNotIn("未登録", flow_guide.main_flow(spec_none=True, **kw)["text"])
        self.assertIn("未登録", flow_guide.main_flow(**kw)["text"])

    def test_scale_free_models_with_suffix(self):
        """品質規格の条件が「スケール無し」だけの6型式は、枝番が付いていてもフルに当てない。合否を全部やめるのは RTV-223 だけ。"""
        from nd287_app import accuracy_spec as A
        table = A.load(Path(__file__).resolve().parents[1] / "マスタ" / A.FILE_NAME)
        w = self.w
        for no in (229, 231, 312, 315, 320, 321):
            for model in (f"RTV-{no}", f"RTV-{no},SA"):
                got = A.lookup(table, model, False, "フル")
                self.assertEqual([k for k, r in got.items() if not r["check"]], [], model)
                self._set(model, "フル・スケール付き")
                self.assertFalse(w.spec_none_for_kind(), model)          # 統一の隣接10秒は今までどおり
                self.assertEqual(w.adjacent_limit(), 10.0, model)
        # 枝番を外して、別の枝番の規格を当てない（枝番で規格が変わる）
        self.assertEqual(A.lookup(table, "RTV-312,PA", False, "セミ")["割出精度"]["limit"], 25.0)
        self.assertEqual(A.lookup(table, "RTV-312,MA", False, "セミ")["割出精度"]["limit"], 30.0)
        self.assertEqual(A.lookup(table, "RTV-312,SA", False, "セミ"), {})

    def test_tables_not_red_for_full_but_red_for_unregistered(self):
        self._set("RTV-223,SC", "フル・スケール付き")
        self.assertEqual(self._red_count(), 0)
        self._set("RTT-999", "フル・スケール付き")
        self.assertGreater(self._red_count(), 0)


if __name__ == "__main__":
    unittest.main()
