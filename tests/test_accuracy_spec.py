# -*- coding: utf-8 -*-
"""型式ごとの精度規格（2026-12-20）。"""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from nd287_app import accuracy_spec as A
from nd287_app.firestore_sync import overall_judgement, ng_items

CSV = """型式,測り方,項目,許容値,出典,要確認
RT-106,H/J,回転,割出精度,15,品質規格_RT106.pdf p1,
RT-106,H/J,,再現精度,4,品質規格_RT106.pdf p1,
ＲＴＴ－１４３,傾斜,傾斜角精度,25,品質規格_RTT143.pdf p2,
RTT-143,回転,割出精度,20,品質規格_RTT143.pdf p2,
RTT-143,,隣接誤差,8,品質規格_RTT143.pdf p2,
RTH-401,回転,割出精度,25,品質規格_RTH401.pdf p1,要確認
RTX-1,回転,平面度,0.01,x,
"""


class TestAccuracySpec(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".csv")
        with os.fdopen(fd, "w", encoding="utf-8-sig") as f:
            # 型式にカンマを含む行はクオートする（CSV の決まり）
            f.write(CSV.replace("RT-106,H/J,", '"RT-106,H/J",'))
        self.table = A.load(self.path)

    def tearDown(self):
        os.remove(self.path)

    def test_lookup(self):
        rot = A.lookup(self.table, "RT-106,H/J", tilt=False)
        self.assertEqual(rot["割出精度"]["limit"], 15)
        self.assertEqual(rot["再現精度"]["limit"], 4)
        self.assertEqual(A.lookup(self.table, "rtt 143", tilt=True)["傾斜角精度"]["limit"], 25)
        self.assertNotIn("傾斜角精度", A.lookup(self.table, "RTT-143", tilt=False))
        self.assertEqual(A.lookup(self.table, "RT-106", tilt=False), {})     # カンマの前だけ同じ型式には当てない
        self.assertEqual(A.lookup(self.table, "RTX-1", tilt=False), {})      # 分かっていない項目は読まない
        self.assertEqual(A.load("/no/such/file.csv"), {})

    def test_adjacent_and_rows(self):
        spec = A.lookup(self.table, "RTT-143", tilt=False)
        self.assertEqual(A.adjacent_limit(spec, 10.0), 8)
        self.assertEqual(A.adjacent_limit({}, 10.0), 10.0)
        summary = {"wheel_cw": {"pp": 18.0}, "wheel_ccw": {"pp": 21.5}}
        rows = A.spec_rows(spec, tilt=False, summary=summary)
        self.assertEqual(rows[0], ('精度規格 割出精度（型式の規格 20"）', 'NG 21.5"'))
        self.assertEqual(overall_judgement(rows + [["傾き", "OK"]]), "NG")
        # 型式の隣接規格8秒: 9秒は NG（統一規格の10秒なら OK）
        res = [["ホイールCW 隣接誤差", '9.0"'], ["傾き", "OK"]]
        self.assertEqual(overall_judgement(res), "OK")
        self.assertEqual(overall_judgement(res, 8), "NG")
        self.assertEqual(ng_items(res, 8), ["ホイールCW 隣接誤差"])

    def test_check_value_is_reference_only(self):
        spec = A.lookup(self.table, "RTH-401", tilt=False)
        rows = A.spec_rows(spec, tilt=False, summary={"wheel_cw": {"pp": 30.0}})
        self.assertTrue(rows[0][1].startswith("参考"))
        self.assertEqual(overall_judgement(rows + [["傾き", "OK"]]), "OK")

    def test_repeat(self):
        spec = A.lookup(self.table, "RT-106,H/J", tilt=False)
        rows = A.spec_rows(spec, tilt=False, summary={}, rsum={"overall": 4.6})
        self.assertEqual(rows[0][1], 'NG 4.6"')


if __name__ == "__main__":
    unittest.main()
