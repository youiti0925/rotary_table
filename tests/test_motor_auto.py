import os, tempfile, unittest
from nd287_app import motor_auto as M, motor_capacity as MC


class TestMotorAuto(unittest.TestCase):
    def setUp(self):
        self.p = os.path.join(tempfile.mkdtemp(), "t.csv")
        MC.write(self.p, [{"モーター番号": "315", "モーター型式": "A", "容量": "40A", "根拠": "x"},
                          {"モーター番号": "316", "モーター型式": "B", "容量": "", "根拠": ""}], "1", backup=False)

    def test_machine_adds_new_fills_empty_reports_conflict(self):
        axes = {"X": {"motor_id": "999", "amr": "45"}, "Y": {"motor_id": "315", "amr": "85"},
                "Z": {"motor_id": "316", "amr": "25"}, "A": {"motor_id": "", "amr": "45"}}
        res = M.apply(self.p, M.propose_from_machine(axes, "23"))
        self.assertEqual(res["added"], ["999"]); self.assertEqual(res["filled"], ["316"])
        self.assertEqual(len(res["conflicts"]), 1)
        t = MC.load(self.p); self.assertEqual(t.capacity_for("999")[0], "40A")
        self.assertEqual(t.capacity_for("315")[0], "40A")                 # 食い違いでも直さない
        self.assertEqual(M.apply(self.p, M.propose_from_machine(axes, "23"))["added"], [])   # 2回目は何も足さない

    def test_same_number_different_caps_not_added(self):
        axes = {"X": {"motor_id": "777", "amr": "45"}, "Y": {"motor_id": "777", "amr": "85"}}
        self.assertEqual(M.propose_from_machine(axes), [])

    def test_skip_dd_ids(self):
        self.assertEqual(M.propose_from_machine({"X": {"motor_id": "553", "amr": "45"}}, skip_ids={"553"}), [])

    def test_classify(self):
        self.assertIn("400V(HV)", M.classify("A06B-3185-B100", "αiF12/4000HV-D"))
        self.assertIn("ブレーキ付き", M.classify("A06B-0268-B300", "αiS8/4000"))
        self.assertIn("DiS-B(なめらか補正が要る)", M.classify("", "Dis80/400HV-B"))


class TestFromProduct(unittest.TestCase):
    def test_product_meta(self):
        meta = {"model": "RTT-9", "motor": "αiF12/4000-B", "motor_no": "A06B-0268-B300#0100", "motor_id": "281",
                "amr": "45", "voltage": "", "motor_det": "αiA4000"}
        r = M.propose_from_product_meta(meta)
        self.assertEqual(r[0]["モーター番号"], "281"); self.assertEqual(r[0]["容量"], "40A")
        self.assertIn("ブレーキ付き", r[0]["メモ"]); self.assertEqual(r[0]["根拠"], "製品データ")
        self.assertEqual(M.propose_from_product_meta({**meta, "amr": ""}), [])
        self.assertEqual(M.propose_from_product_meta({**meta, "motor": "Dis80/400HV-B"}), [])
        self.assertEqual(M.propose_from_product_meta(meta, skip_ids={"281"}), [])


class TestFromProductAmp(unittest.TestCase):
    def test_amp_model_when_no_2165(self):
        meta = {"model": "X", "motor": "αiS8/4000", "motor_no": "A06B-0235-B000", "motor_id": "269", "amr": "",
                "capacity": "40A", "capacity_src": "アンプ", "amp_model": "A06B-6240-H206"}
        r = M.propose_from_product_meta(meta)
        self.assertEqual(r[0]["容量"], "40A"); self.assertIn("アンプ", r[0]["メモ"])
        self.assertEqual(M.propose_from_product_meta({**meta, "capacity_src": "標準"}), [])   # 推定の容量では足さない
