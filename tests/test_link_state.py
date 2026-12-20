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
