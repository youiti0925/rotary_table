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


# 品質規格の読み取りの表（精度規格_845・855.csv）と同じ形の行（2026-12-20 の表から抜き出し。出典は短くした）
REAL = """型式,測り方,項目,許容値,出典,要確認
'RTT-437,,傾斜角精度（傾斜）,±25,845-KQ-126-02 p1 845-KQ\\101～200\\845-KQ-126-02'RTT-437).pdf,
RTT-143,,傾斜角精度（傾斜）,25,845-KQ-341-01 p1 845-KQ\\301～400\\845-KQ-341-01(RTT-143).pdf,
RTT-143,,再現精度（傾斜）,4,845-KQ-341-01 p1 x.pdf,
RTT-143,,再現精度（回転）,4,845-KQ-341-01 p1 x.pdf,
RTT-143,,割出精度（回転）,20,845-KQ-341-01 p1 x.pdf,
RTH-536,セミ,割出精度（回転）,35,845-KQ-027-03 p1 x.pdf,
RTH-536,フル・スケール付き,割出精度（回転）,15,845-KQ-027-03 p1 x.pdf,
RTH-536,セミ,再現精度（回転）,8,845-KQ-027-03 p1 x.pdf,
"RTH-106,**",,割出精度（回転）,20,"845-KQ-244-01 p1 845-KQ\\201～300\\845-KQ-244-01 (RTH-106,＊＊).pdf",
"RTH-106,AA",,割出精度（回転）,12,845-KQ-999-01 p1 x.pdf,
RT-269,,割出精度（回転）,±7,845-KQ-099-02 p1 x.pdf,
RTT-139,,傾斜角精度（傾斜）,30,845-KQ-307-02 p1 x.pdf,同じ型式に値が複数（条件・列: 0°~+90°）
RTT-139,,傾斜角精度（傾斜）,40,845-KQ-307-02 p1 x.pdf,同じ型式に値が複数（条件・列: -30°~+90°）
RCV-1000,,割出精度（回転）,10,845-KQ-224-01 p1 x.pdf,読み取りの自信が低い
RCV-1000,,割出精度（回転）,10,845-KQ-224-02 p1 x.pdf,
RTH-810,,割出精度（回転）,15,845-KQ-304-02 p1 x.pdf,
RTH-810,,割出精度（回転）,25,845-KQ-003-04 p1 x.pdf,
MDP-0001,,割出精度（回転）,,855-KQ-718-01 p1 x.pdf,許容値のマスが読めない
"""


class TestRealTableFormat(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".csv")
        with os.fdopen(fd, "w", encoding="utf-8-sig") as f:
            f.write(REAL)
        self.t = A.load(self.path)

    def tearDown(self):
        os.remove(self.path)

    def test_axis_in_item(self):
        rot = A.lookup(self.t, "RTT-143", tilt=False)
        tilt = A.lookup(self.t, "RTT-143", tilt=True)
        self.assertEqual(rot["割出精度"]["limit"], 20)
        self.assertEqual(rot["再現精度"]["limit"], 4)
        self.assertNotIn("傾斜角精度", rot)
        self.assertEqual(tilt["傾斜角精度"]["limit"], 25)
        self.assertNotIn("割出精度", tilt)
        self.assertFalse(rot["割出精度"]["check"])
        self.assertEqual(rot["割出精度"]["source"], "845-KQ-341-01 p1")

    def test_plus_minus_is_reference(self):
        r = A.lookup(self.t, "RT-269", tilt=False)["割出精度"]
        self.assertTrue(r["check"])
        rows = A.spec_rows({"割出精度": r}, tilt=False, summary={"wheel_cw": {"pp": 30.0}})
        self.assertEqual(rows[0], ('精度規格 割出精度（型式の値 ±7"・±の当て方は未決）', '参考 30.0"'))
        self.assertEqual(overall_judgement(rows + [["傾き", "OK"]]), "OK")
        self.assertTrue(A.lookup(self.t, "RTT-437", tilt=True)["傾斜角精度"]["check"])   # 先頭の ' は無視

    def test_semi_full_differ_is_reference(self):
        spec = A.lookup(self.t, "RTH-536", tilt=False)
        self.assertTrue(spec["割出精度"]["check"])
        self.assertIn("値が複数", spec["割出精度"]["note"])
        self.assertFalse(spec["再現精度"]["check"])          # セミの1行だけなら使う
        self.assertEqual(A.adjacent_limit(spec, 10.0), 10.0)

    def test_wildcard_model(self):
        self.assertEqual(A.lookup(self.t, "RTH-106", tilt=False)["割出精度"]["limit"], 20)
        self.assertEqual(A.lookup(self.t, "RTH-106,BB", tilt=False)["割出精度"]["limit"], 20)
        self.assertEqual(A.lookup(self.t, "RTH-106,AA", tilt=False)["割出精度"]["limit"], 12)  # 型式そのものの行が先
        self.assertEqual(A.lookup(self.t, "RTH-1060", tilt=False), {})

    def test_duplicates(self):
        self.assertTrue(A.lookup(self.t, "RTT-139", tilt=True)["傾斜角精度"]["check"])   # 全部要確認
        r = A.lookup(self.t, "RCV-1000", tilt=False)["割出精度"]                       # 確かな方が1つで同じ値
        self.assertFalse(r["check"])
        self.assertEqual(r["limit"], 10)
        self.assertTrue(A.lookup(self.t, "RTH-810", tilt=False)["割出精度"]["check"])  # 確かな値が2つで違う
        self.assertEqual(A.lookup(self.t, "MDP-0001", tilt=False), {})                 # 値の無い行は読まない


class TestScaleCondition(unittest.TestCase):
    """規格書の条件が「スケールフィードバック無し」だけの規格は、フル・スケール付きに当てない（2026-12-25 RTV-223 の赤）。"""
    CSV = ("型式,測り方,項目,許容値,出典,要確認\n"
           "RTV-223,,割出精度（回転）,30,845-KQ-136-01 p1 x.pdf,\n"            # 出典の条件は「スケール無し」→ 表でセミに
           "RTV-223,,再現精度（回転）,4,845-KQ-136-01 p1 x.pdf,\n"
           "\"RTV-223,※※\",,割出精度（回転）,30,835-KQ-691-01 p1 y.pdf,\n"
           "RTT-100,,割出精度（回転）,20,999-KQ-001-01 p1 z.pdf,\n")           # 条件の記録なし → どちらにも

    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".csv")
        with os.fdopen(fd, "w", encoding="utf-8-sig") as f:
            f.write(self.CSV)
        self.t = A.load(self.path)

    def tearDown(self):
        os.remove(self.path)

    def test_no_scale_spec_not_for_full(self):
        self.assertEqual(A.lookup(self.t, "RTV-223", False, "セミ")["割出精度"]["limit"], 30)
        self.assertEqual(A.lookup(self.t, "RTV-223", False, "フル"), {})
        self.assertEqual(A.lookup(self.t, "RTV-223", False, "")["割出精度"]["limit"], 30)   # 種類が決まっていない時は今までどおり
        self.assertEqual(A.lookup(self.t, "RTV-223,SC", False, "フル"), {})                   # 枝番どれでも(※※)の規格もフルには当てない
        self.assertEqual(A.lookup(self.t, "RTV-223,SC", False, "セミ")["割出精度"]["limit"], 30)

    def test_scale_excluded(self):
        self.assertTrue(A.scale_excluded(self.t, "RTV-223", False, "フル"))
        self.assertTrue(A.scale_excluded(self.t, "RTV-223,SC", False, "フル"))
        self.assertFalse(A.scale_excluded(self.t, "RTV-223", False, "セミ"))
        self.assertFalse(A.scale_excluded(self.t, "RTV-223", False, ""))
        self.assertFalse(A.scale_excluded(self.t, "RTT-100", False, "フル"))   # 条件の記録なし＝フルにも当てる
        self.assertFalse(A.scale_excluded(self.t, "XXX-1", False, "フル"))     # 登録の無い型式は統一規格のまま
        self.assertFalse(A.scale_excluded(self.t, "RTV-223", True, "フル"))    # 傾斜の規格は無い＝登録なし扱い


if __name__ == "__main__":
    unittest.main()
