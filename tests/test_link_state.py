# -*- coding: utf-8 -*-
import unittest
from nd287_app.link_state import LinkState, suggest_reason, ordered_options

MASTER = ["端面キズ", "分割精度不良", "分割傾き不良", "傾きNG再測定", "その他"]


class T(unittest.TestCase):
    def test_suggest(self):
        self.assertEqual(suggest_reason("tilt", MASTER), "傾きNG再測定")
        self.assertEqual(suggest_reason("precision", MASTER), "分割精度不良")
        self.assertEqual(suggest_reason("tilt", ["その他"]), "")
        self.assertEqual(ordered_options(MASTER, "傾きNG再測定")[0], "傾きNG再測定")
        self.assertEqual(len(ordered_options(MASTER, "傾きNG再測定")), len(MASTER))

    def test_flow(self):
        t = [1000.0]
        s = LinkState(now=lambda: t[0])
        self.assertEqual(s.headline(), "")
        s.prepare({"workId": "L_u0", "model": "TEST-RENDO", "machine": "TEST-RENDO-1", "mode": "回転分割", "stepTitle": "工程5 測定開始"})
        self.assertEqual(s.headline(), "🔗 TEST-RENDO-1（TEST-RENDO・回転分割） 工程5 測定開始")
        s.capturing("L_u0"); t[0] += 75
        self.assertEqual(s.status(), "測定中 01:15")
        s.done("NG", 0)
        s.remeasure(1, "tilt", MASTER)
        self.assertEqual(s.ask["options"][0], "傾きNG再測定")
        self.assertIn("えらんでください", s.status())
        self.assertEqual(s.pick("傾きNG再測定"), (1, "傾きNG再測定"))
        self.assertIn("不良内容: 傾きNG再測定", s.status())
        self.assertIsNone(s.pick("x"), "選ぶ時でなければ送らない")
        s.done("OK", 1)
        self.assertEqual(s.status(), "測り終わり・判定 OK（測り直し1回のあと）")

    def test_no_invented_fields(self):
        s = LinkState()
        s.prepare({"workId": "W"})
        self.assertEqual(s.headline(), "🔗 W")

    def test_new_work_resets(self):
        s = LinkState()
        s.prepare({"workId": "A", "machine": "M1"})
        s.prepare({"workId": "B"})
        self.assertEqual(s.machine, "")


class TInspection(unittest.TestCase):
    def test_lines_and_other_lot(self):
        s = LinkState()
        s.prepare({"workId": "LOT1_u0", "machine": "M1"})
        self.assertEqual(s.inspection_lines(), [])
        s.set_inspection({"lotId": "LOT1", "current": "3. 分割測定 #1", "currentStatus": "作業中", "next": "4. 外観 #1"})
        self.assertEqual(s.inspection_lines(), ["今: 3. 分割測定 #1（作業中）", "次: 4. 外観 #1"])
        s.set_inspection({"lotId": "LOT2", "current": "別のロット"})
        self.assertIn("今: 3. 分割測定 #1（作業中）", s.inspection_lines(), "別のロットの状態は出さない")
        s.set_inspection({"lotId": "LOT1", "current": ""})
        self.assertEqual(s.inspection_lines(), ["今: 製品検査で作業中の工程はありません"])


if __name__ == "__main__":
    unittest.main()


class TestLinkStages(unittest.TestCase):
    """2026-12-20 製品検査と段で両方向に合わせる（窓の中身の決め方）。"""

    def test_page_stage_map(self):
        from nd287_app import easy_flow as f
        self.assertEqual(f.link_stage_of("power"), "controller")
        self.assertEqual(f.link_stage_of("ws_parallel"), "jig")
        self.assertEqual(f.link_stage_of("machine_in"), "program")
        self.assertEqual(f.link_stage_of("start1"), "measure")
        self.assertEqual(f.link_stage_of("summary"), "result")
        self.assertEqual(f.link_stage_of("ch_t1"), "center")
        self.assertEqual(f.link_stage_of("home"), "")
        self.assertEqual(f.link_stage_of("finish"), "")

    def test_mismatch_only_after_product_read(self):
        t = [100.0]
        st = LinkState(now=lambda: t[0])
        st.prepare({"workId": "L1_u0"})
        st.set_own_stage("jig")
        st.set_inspection({"lotId": "L1", "current": "1. 制御装置用意 #1", "stage": "controller", "workId": "L1_u0", "updatedAtEpoch": 99000})
        self.assertIsNone(st.mismatch())            # 製品検査はまだこちらの知らせを読む前
        st.set_inspection({"lotId": "L1", "current": "1. 制御装置用意 #1", "stage": "controller", "workId": "L1_u0", "updatedAtEpoch": 101000})
        self.assertEqual(st.mismatch(), ("controller", "jig"))
        st.set_inspection({"lotId": "L1", "stage": "jig", "workId": "L1_u0", "updatedAtEpoch": 102000})
        self.assertIsNone(st.mismatch())
        st.set_inspection({"lotId": "L1", "stage": "controller", "workId": "L1_u1", "updatedAtEpoch": 103000})
        self.assertIsNone(st.mismatch())            # 製品検査は別の台を見ている

    def test_product_stage_and_remeasure(self):
        st = LinkState(now=lambda: 0.0)
        st.set_product_stage({"workId": "L1_u0", "stage": "controller", "stepTitle": "1. 制御装置用意", "lotLabel": "TEST"})
        self.assertIn("制御装置用意", st.status())
        self.assertIn("1. 制御装置用意", st.headline())
        st.product_remeasure("L1_u0", 2)
        self.assertIn("測り直し 2回目", st.status())
        self.assertIn("製品検査", st.status())
        self.assertIsNone(st.ask)


class TestLinkAbort(unittest.TestCase):
    def test_abort_and_reason_wait(self):
        st = LinkState(now=lambda: 0.0)
        st.prepare({"workId": "L1_u0"})
        opts = ["端面キズ", "測定失敗（置き方・プログラムの間違い）", "傾きNG再測定", "測定失敗（途中で止まった）"]
        st.abort(1, opts)
        self.assertEqual(st.ask["options"][:2], ["測定失敗（途中で止まった）", "測定失敗（置き方・プログラムの間違い）"])
        self.assertIn("中止", st.status())
        self.assertEqual(st.pick("測定失敗（途中で止まった）"), (1, "測定失敗（途中で止まった）"))
        self.assertIn("理由: 測定失敗（途中で止まった）", st.status())
        # 製品検査で理由が空の回(2回目)がある → 窓でも聞く。別の台・測定中は聞かない
        st.set_inspection({"lotId": "L1", "reasonWait": {"workId": "L1_u0", "round": 2, "abort": False}})
        self.assertTrue(st.reason_wait(opts))
        self.assertEqual(st.ask["round"], 2)
        self.assertIn("理由が空", st.status())
        st.ask = None
        st.phase = "測定中"
        self.assertFalse(st.reason_wait(opts))
        st.phase = "終わった"
        st.set_inspection({"lotId": "L1", "reasonWait": {"workId": "L1_u1", "round": 2}})
        self.assertFalse(st.reason_wait(opts))
