# -*- coding: utf-8 -*-
"""型式から製品データを探す（修理品など受注伝票番号が無いとき。2026-12-05 利用者）。"""
import json
import tempfile
import unittest
from pathlib import Path

from nd287_app import product_search as P


def prm(model="RTV-231", seiban="50014861", axis="R", motor="αiF12/4000-B", sep="", full=False,
        amp="", extra="", motor_no="A06B-2245-B000"):
    return (
        ";   System Versio\nSystem Version=Ver.1.10\nPrintForm=1\n"
        f"Model={model}\nSeiban={seiban}\nGear Rate='1/90\nAxis={axis}\n"
        f"Motor Number={motor_no}\nMotor Model={motor}\nMotor Detector=αiA4000\n"
        f"Separate Detector={sep}\nSeparate Convert.=\nServo Amp Model={amp}\nDATE=2025/01/01\n"
        f'"1815","---","","","\'{"00100010" if full else "00100000"}","別置検出器\nSEPARATE DETECTOR"\n'
        '"1820","---","","","2","CMR\n"\n'
        '"1851","---","","","\'12","バックラッシ\n"\n'
        '"2020","---","","","\'315","モーター\n"\n' + extra)


def write(d, name, text):
    (Path(d) / name).write_bytes(text.replace("\n", "\r\n").encode("cp932"))


class TestMatch(unittest.TestCase):
    def test_levels(self):
        self.assertEqual(P.match_level("RTV-231", "RTV-231"), 0)
        self.assertEqual(P.match_level("rtv231", "RTV-231"), 0)          # 小文字・ハイフン無しでも
        self.assertEqual(P.match_level("ＲＴＶ－２３１", "RTV-231"), 0)    # 全角でも
        self.assertEqual(P.match_level("RTV-231", "RTV-231,AA"), 1)
        self.assertEqual(P.match_level("RTV", "RTV-231,AA"), 2)
        self.assertIsNone(P.match_level("RTT-137", "RTV-231"))
        self.assertIsNone(P.match_level("", "RTV-231"))


class TestSearch(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.idx = str(Path(tempfile.mkdtemp()) / P.INDEX_NAME)

    def test_two_axis_set_and_info(self):
        write(self.d, "T50000001.prm", prm(seiban="50000001", axis="T", motor="αiF8/3000", full=True,
                                           sep="RCN8380"))
        write(self.d, "R50000001.prm", prm(seiban="50000001", axis="R", motor="αiF12/4000HV"))
        write(self.d, "R50000002.prm", prm(model="RTT-137", seiban="50000002"))
        res = P.search(self.d, "rtv231", index_path=self.idx)
        self.assertEqual(len(res["groups"]), 1)
        g = res["groups"][0]
        self.assertTrue(g["two_axis"])
        self.assertEqual(P.axes_text(g), "2軸（傾斜＋回転）")
        self.assertEqual(g["seiban"], "50000001")
        self.assertEqual(sorted(g["files"]), ["傾斜", "回転"])
        t, r = g["axes"]
        self.assertEqual((t["kind"], t["mode"], P.encoder_text(t)), ("傾斜", "フル", "RCN8380"))
        self.assertEqual((r["kind"], r["mode"], P.encoder_text(r)), ("回転", "セミ", "—"))
        # 番手から推定しない（2026-12-12）。容量は製品データ → 容量の表（根拠のある値。motor_capacity）だけ。無ければ不明
        from nd287_app import motor_capacity
        self.assertEqual(t["capacity"], motor_capacity.capacity_for(t["motor_id"], "αiF8/3000")[0])
        self.assertEqual((r["capacity"], r["voltage"]), (motor_capacity.capacity_for(r["motor_id"], "αiF12/4000HV")[0], "400V"))
        self.assertEqual(P.capacity_text(dict(r, capacity="")), "容量不明 400V")
        self.assertEqual(P.system_text(t), "ファナック")
        self.assertEqual(t["motor_id"], "315")

    def test_same_content_grouped_newest_used(self):
        for sb, bl in (("50000010", "12"), ("50000020", "30"), ("50000015", "5")):
            write(self.d, f"R{sb}.prm", prm(seiban=sb).replace("'12", "'" + bl))   # 1851（個体データ）だけ違う
        write(self.d, "R50000030.prm", prm(seiban="50000030", extra='"1825","---","","","5000","ゲイン\n"\n'))
        res = P.search(self.d, "RTV-231", index_path=self.idx)
        self.assertEqual(len(res["groups"]), 2)
        g = res["groups"][0]
        self.assertEqual(g["count"], 3)
        self.assertEqual(g["seiban"], "50000020")                   # 番号のいちばん大きい伝票のデータを使う
        self.assertEqual(g["seibans"], ["50000020", "50000015", "50000010"])
        self.assertTrue(g["files"]["回転"].endswith("R50000020.prm"))
        self.assertEqual(res["groups"][1]["count"], 1)

    def test_full_without_encoder_text(self):
        write(self.d, "R50000040.prm", prm(seiban="50000040", full=True, sep=""))
        g = P.search(self.d, "RTV-231", index_path=self.idx)["groups"][0]
        self.assertEqual(P.loop_text(g["axes"][0]), "フルクロ")
        self.assertEqual(P.encoder_text(g["axes"][0]), "（データに書いてない）")

    def test_non_fanuc_last(self):
        write(self.d, "R50000050.prm", prm(seiban="50000050", motor="HG104", amp="MDS-D-V1-20"))
        write(self.d, "R50000051.prm", prm(seiban="50000051", model="RTV-231,AA"))
        gs = P.search(self.d, "RTV-231", index_path=self.idx)["groups"]
        self.assertEqual([g["fanuc"] for g in gs], [True, False])
        self.assertEqual(P.system_text(gs[1]["axes"][0]), "三菱")
        self.assertEqual(P.capacity_text(gs[1]["axes"][0]), "—")

    def test_index_reused(self):
        write(self.d, "R50000060.prm", prm(seiban="50000060"))
        P.search(self.d, "RTV-231", index_path=self.idx)
        data = json.loads(Path(self.idx).read_text(encoding="utf-8"))
        rec = data["f"]["R50000060.prm"]
        self.assertEqual(rec["model"], "RTV-231")
        self.assertEqual(rec["d"]["mode"], "セミ")
        calls = []
        orig = P.read_detail
        P.read_detail = lambda *a, **k: calls.append(a) or orig(*a, **k)
        try:
            P.search(self.d, "RTV-231", index_path=self.idx)
        finally:
            P.read_detail = orig
        self.assertEqual(calls, [])                                 # 2回目は全文を読み直さない

    def test_detail_limit_and_cancel(self):
        for i in range(5):
            write(self.d, f"R5000010{i}.prm", prm(seiban=f"5000010{i}"))
        res = P.search(self.d, "RTV-231", index_path=self.idx, max_detail=2)
        self.assertTrue(res["too_many"])
        self.assertEqual(res["n_files"], 2)
        self.assertIsNone(P.search(self.d, "RTV-231", index_path="", cancel=lambda: True))

    def test_empty(self):
        self.assertEqual(P.search(self.d, "", index_path=self.idx)["groups"], [])
        self.assertEqual(P.search("/no/such/dir", "RTV", index_path=self.idx)["groups"], [])


if __name__ == "__main__":
    unittest.main()


class TestScanParallel(unittest.TestCase):
    def test_parallel_same_result_and_state(self):
        d = tempfile.mkdtemp()
        for i in range(120):
            write(d, f"R5100{i:04d}.prm", prm(seiban=f"5100{i:04d}", model="TWA-160" if i % 3 else "RTV-231"))
        a = P.scan(d, workers=1)
        b = P.scan(d, workers=16)
        self.assertEqual(a, b)
        self.assertEqual(len(a), 120)
        self.assertFalse(P.STATE["busy"])
        self.assertEqual(P.STATE["done"], 120)

    def test_warm_then_search_uses_index(self):
        d = tempfile.mkdtemp()
        idx = str(Path(tempfile.mkdtemp()) / P.INDEX_NAME)
        for i in range(30):
            write(d, f"R5200{i:04d}.prm", prm(seiban=f"5200{i:04d}"))
        t = P.warm(d, idx)
        t.join(10)
        self.assertTrue(Path(idx).is_file())
        calls = []
        orig = P.read_head
        P.read_head = lambda *a: calls.append(a) or orig(*a)
        try:
            res = P.search(d, "RTV-231", index_path=idx)
        finally:
            P.read_head = orig
        self.assertEqual(calls, [])                   # 見出しはもう索引にある
        self.assertEqual(res["groups"][0]["count"], 30)

    def test_eta(self):
        import time
        self.assertEqual(P.eta_text(10, 100, time.time() - 10), "")          # 始めて間もない
        self.assertEqual(P.eta_text(100, 1000, time.time() - 10), "残り 約2分")
        self.assertEqual(P.eta_text(900, 1000, time.time() - 9), "残り 約1秒")


class TestLoopMode(unittest.TestCase):
    """1815 の値に * が混ざる（* の桁は書かない）。会社PC で TWA-160 の一部が「不明」になった（2026-12-05）。"""

    def test_star_digits(self):
        self.assertEqual(P.loop_mode("'00100010"), "フル")
        self.assertEqual(P.loop_mode("'00100000"), "セミ")
        self.assertEqual(P.loop_mode("**1***0*"), "セミ")              # #1 が 0
        self.assertEqual(P.loop_mode("'******10"), "フル")             # #1 が 1
        self.assertEqual(P.loop_mode("*******0"), "機械")             # #1 が * ＝製品は決めない
        self.assertEqual(P.loop_mode("0"), "セミ")                    # 1桁は10進として fanuc_param に任せる
        self.assertEqual(P.loop_mode(None), "")
        self.assertEqual(P.loop_text({"mode": "機械"}), "決めていない（機械のまま）")

    def test_old_detail_is_read_again(self):
        d = tempfile.mkdtemp()
        idx = str(Path(tempfile.mkdtemp()) / P.INDEX_NAME)
        write(d, "R50300001.prm", prm(seiban="50300001").replace("'00100000", "**1***0*"))
        P.search(d, "RTV-231", index_path=idx)
        data = json.loads(Path(idx).read_text(encoding="utf-8"))
        data["f"]["R50300001.prm"]["d"]["dv"] = 1
        data["f"]["R50300001.prm"]["d"]["mode"] = ""
        Path(idx).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        g = P.search(d, "RTV-231", index_path=idx)["groups"][0]
        self.assertEqual(g["axes"][0]["mode"], "セミ")


class TestRealStarValue(unittest.TestCase):
    """会社PCの本物（TWA-160 T50013149 等）は 1815 が '001*0000。#1 は 0＝セミクロ（2026-12-05 見本で確かめた）。"""

    def test_fanuc_param_reads_digit_next_to_star(self):
        from nd287_app import fanuc_param as F
        self.assertEqual(F.closed_loop_mode("'001*0000", 1, 1), "セミ")
        self.assertEqual(F.closed_loop_mode("'001*0010", 1, 1), "フル")
        self.assertEqual(F.closed_loop_mode("'001*00*0", 1, 1), "")        # 見たい桁が * なら決めない
        self.assertEqual(P.loop_mode("'001*0000"), "セミ")
