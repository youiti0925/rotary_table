# -*- coding: utf-8 -*-
import os
import tempfile
import unittest
from pathlib import Path

from nd287_app import seiban_flow as S
from nd287_app import controllers as C


def _prm(model="RTT-137", seiban="50013078", axis="T", amp="", motor="αiS4/5000-B",
         sep=""):
    return (
        ";   System Versio\nSystem Version=Ver.1.10\n"
        f";   Model parameters\nModel={model},AA\n"
        f";   Seiban parameters\nSeiban={seiban}\n"
        "Gear Rate='1/36\n"
        f";   Axis parameters\nAxis={axis}\n"
        "Direction=CCW\n"
        f"Motor Number=A06B-2215-B000\nMotor Model={motor}\n"
        f"Separate Detector={sep}\n"
        f"Servo Amp Model={amp}\n"
        '"番号","軸","和名","英名","値","説明"\n'
        '"1815","A4","","","00000010",""\n')


class TestFindSeibanFiles(unittest.TestCase):
    def test_finds_tilt_and_rotary_by_prefix(self):
        d = tempfile.mkdtemp()
        for n in ("T50013078.prm", "R50013078.prm", "Z99999.prm", "T70000.prm"):
            (Path(d) / n).write_text("%\n", encoding="cp932")
        got = S.find_seiban_files(d, "50013078")
        self.assertEqual([f["prefix"] for f in got], ["T", "R"])  # T,Rの順
        self.assertEqual([f["kind"] for f in got], ["傾斜", "回転"])
        self.assertTrue(got[0]["name"].startswith("T50013078"))

    def test_only_rotary_present(self):
        d = tempfile.mkdtemp()
        (Path(d) / "R260976.prm").write_text("%\n", encoding="cp932")
        got = S.find_seiban_files(d, "260976")
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["kind"], "回転")

    def test_many_files_and_extensions_and_case(self):
        # 共有サーバのように件数が多くても、名前だけで絞って拾う（2026-11-24 実測 15,741件で 29秒→0.2秒）
        d = Path(tempfile.mkdtemp())
        for i in range(3000):
            (d / f"R{50000000 + i}.prm").write_bytes(b"%\n")
        (d / "t50014984.PRM").write_bytes(b"%\n")          # 小文字・大文字の拡張子
        (d / "R50014984.txt").write_bytes(b"%\n")
        (d / "R50014984.xls").write_bytes(b"x")            # 拡張子違いは拾わない
        (d / "T50014984.prm.bak").write_bytes(b"x")        # 拡張子が .bak のものは拾わない
        got = S.find_seiban_files(d, "50014984")
        self.assertEqual([f["prefix"] for f in got], ["T", "R"])
        self.assertEqual(got[0]["name"], "t50014984.PRM")
        self.assertEqual(got[1]["name"], "R50014984.txt")      # 名前順で最初のもの（.prm は 50014984 に無い）

    def test_no_match(self):
        d = tempfile.mkdtemp()
        (Path(d) / "T111.prm").write_text("%\n", encoding="cp932")
        self.assertEqual(S.find_seiban_files(d, "999"), [])

    def test_model_named_and_tr_output_not_matched(self):
        # 型式名ファイル(RTT-137_…)や2軸出力(TR…)を誤って製品と判定しない
        d = tempfile.mkdtemp()
        for n in ("RTT-137_50013078.prm", "TR50013078.prm"):
            (Path(d) / n).write_text("%\n", encoding="cp932")
        self.assertEqual(S.find_seiban_files(d, "50013078"), [])
        # 頭文字直後＋補足つき（コピー等）は引き続きヒットする
        (Path(d) / "R50013078 (1).prm").write_text("%\n", encoding="cp932")
        got = S.find_seiban_files(d, "50013078")
        self.assertEqual([f["kind"] for f in got], ["回転"])


class TestDeriveCapacity(unittest.TestCase):
    def test_alpha_amp(self):
        self.assertEqual(S.derive_capacity("αiSV 40"), "40A")
        self.assertEqual(S.derive_capacity("βiSV 80"), "80A")
        self.assertEqual(S.derive_capacity("SVM 160"), "160A")
        self.assertEqual(S.derive_capacity("20"), "20A")

    def test_unknown_returns_empty(self):
        self.assertEqual(S.derive_capacity(""), "")
        self.assertEqual(S.derive_capacity("A06B-6240-H208"), "")  # 容量数字が無い

    def test_no_partial_digit_match(self):
        # 4000 を 40 と誤検出しない（語境界）
        self.assertEqual(S.derive_capacity("αiA4000"), "")


class TestReadProductMeta(unittest.TestCase):
    def test_reads_header_fields(self):
        meta = S.read_product_meta(_prm(axis="T", amp="αiSV 160"))
        self.assertEqual(meta["model"], "RTT-137,AA")
        self.assertEqual(meta["kind"], "傾斜")
        self.assertEqual(meta["capacity"], "160A")
        self.assertEqual(meta["gear"], "1/36")

    def test_axis_field_overrides(self):
        meta = S.read_product_meta(_prm(axis="R"), kind="傾斜")
        self.assertEqual(meta["kind"], "回転")  # 中身の Axis=R を優先

    def test_separate_detector_full_hint(self):
        meta = S.read_product_meta(_prm(sep="αiCZ"))
        self.assertEqual(meta["mode_hint"], "フル")


class TestStandardCapacity(unittest.TestCase):
    def test_no_guess_from_the_size(self):
        # 2026-12-12 利用者: 番手からの推定はやめる（αiF4/5000 を 20A と出したが、29号機の 2165 は 45＝40A だった）。分からなければ ""
        for m in ("αiS2/5000", "αiS4/5000-B", "αiS8/4000", "αiS12/4000", "αiS22/4000", "αiS50/3000", "αiF8/3000",
                  "αiF4/5000", "αiS8/4000HV", "αiS2/5000HV"):
            self.assertEqual(S.standard_capacity(m), "", m)

    def test_d_motor_still_from_the_manual(self):
        self.assertEqual(S.standard_capacity("αiF4/5000-D"), "40A")       # 説明書 B-65270JA の標準 2165＝45

    def test_out_of_range_and_empty(self):
        self.assertEqual(S.standard_capacity("αiS100/2500"), "")  # マスタ範囲外
        self.assertEqual(S.standard_capacity(""), "")

    def test_dd_motor_not_guessed(self):
        # FANUC DDモーター(DiS系)は番手＝トルク。αiSの番手として誤推定しないこと
        self.assertTrue(S.is_dd_motor("DiS60"))
        self.assertTrue(S.is_dd_motor("DiS-60-B"))
        self.assertEqual(S.standard_capacity("DiS60"), "")
        self.assertEqual(S.standard_capacity("DiS-60-B"), "")
        self.assertEqual(S.standard_capacity("DiS22"), "")   # 旧コードは80Aと誤答していた

    def test_non_fanuc_motors_empty(self):
        # 三菱HG/安川SGM/TPC等は容量推定しない（"" → 手入力/対応表）
        for mm in ("HG-H104T", "SGM7P-08A7K", "TPC-Jr-K3B", "MDS-E/EH"):
            self.assertEqual(S.standard_capacity(mm), "", mm)


class TestDetectSystem(unittest.TestCase):
    def _p(self, motor="", amp="", printform="1", extra_param=""):
        return (f"System Version=Ver.1.10\nPrintForm={printform}\n"
                f"Model=X\nSeiban=1\nAxis=R\n"
                f"Motor Model={motor}\nServo Amp Model={amp}\n"
                '"1815","---","","","00000010",""\n' + extra_param)

    def test_fanuc(self):
        self.assertEqual(S.detect_system(self._p(motor="αiS2/5000")), "FANUC")
        self.assertEqual(S.detect_system(self._p(motor="α6/2000")), "FANUC")  # 旧αも
        self.assertTrue(S.is_fanuc_product(self._p(motor="αiF12/4000-B")))

    def test_mitsubishi(self):
        self.assertEqual(S.detect_system(self._p(motor="HG-H104T", amp="MDS-E/EH",
                                                 printform="20")), "三菱")
        self.assertFalse(S.is_fanuc_product(self._p(motor="HF-204S", amp="MDS-D/DH")))

    def test_yaskawa_tpc(self):
        self.assertEqual(S.detect_system(self._p(motor="TPC-Jr-K3B", printform="34")),
                         "安川/TPC")
        self.assertEqual(S.detect_system(self._p(motor="SGM7P-08A7K", printform="33")),
                         "安川/TPC")

    def test_meta_has_system(self):
        m = S.read_product_meta(self._p(motor="HG-H104T", amp="MDS-E/EH", printform="20"))
        self.assertEqual(m["system"], "三菱")


    def test_motor_voltage(self):
        self.assertEqual(S.motor_voltage("αiS8/4000HV"), "400V")
        self.assertEqual(S.motor_voltage("αiS8/4000"), "200V")
        self.assertEqual(S.motor_voltage(""), "")
        self.assertTrue(S.is_hv("αiS8/4000HV"))
        self.assertFalse(S.is_hv("αiS8/4000"))

    def test_meta_hv_sets_voltage_and_half_capacity(self):
        text = _prm(axis="R", amp="", motor="αiS22/4000HV")
        from unittest import mock
        with mock.patch("nd287_app.motor_capacity.capacity_for", return_value=("", "")):   # 容量の表に無いとき
            meta = S.read_product_meta(text)
        self.assertEqual(meta["voltage"], "400V")
        self.assertEqual(meta["capacity"], "")       # 推定しない（2026-12-12）

    def test_meta_uses_standard_when_no_table(self):
        text = _prm(axis="R", amp="", motor="αiS2/5000")
        meta = S.read_product_meta(text)        # 対応表もアンプの欄も無ければ、容量は分からない（推定しない 2026-12-12）
        self.assertEqual(meta["capacity"], "")
        self.assertEqual(meta["capacity_src"], "")

    def test_table_overrides_standard(self):
        import tempfile
        p = Path(tempfile.mkdtemp(), "m.csv")
        p.write_text("モーター型式,容量\nαiS2/5000,40A\n", encoding="cp932")
        t = S.load_motor_caps(str(p))
        text = _prm(axis="R", amp="", motor="αiS2/5000")
        meta = S.read_product_meta(text, motor_caps=t)
        self.assertEqual(meta["capacity"], "40A")        # 対応表が標準を上書き
        self.assertEqual(meta["capacity_src"], "対応表")


class TestMotorCaps(unittest.TestCase):
    CSV = ("モーター型式,モーター番号,モーターID,容量,メモ\n"
           "αiS2/5000,A06B-0212-B000,262,20A,TWA-130\n"
           "αiS4/5000-B,A06B-2215-B000,,40,\n"
           "空行は無視,,, ,\n")

    def _table(self):
        d = tempfile.mkdtemp()
        p = Path(d, "motor.csv")
        p.write_text(self.CSV, encoding="cp932")
        return S.load_motor_caps(str(p))

    def test_lookup_by_number_model_id(self):
        t = self._table()
        self.assertEqual(S.capacity_for_motor(t, motor_no="A06B-0212-B000"), "20A")
        self.assertEqual(S.capacity_for_motor(t, motor_model="αiS4/5000-B"), "40A")
        self.assertEqual(S.capacity_for_motor(t, motor_id="262"), "20A")
        self.assertEqual(S.capacity_for_motor(t, motor_no="UNKNOWN"), "")

    def test_blank_capacity_rows_ignored(self):
        d = tempfile.mkdtemp()
        p = Path(d, "m.csv")
        p.write_text("モーター型式,容量\nαiS2/5000,\n", encoding="cp932")
        t = S.load_motor_caps(str(p))
        self.assertEqual(S.capacity_for_motor(t, motor_model="αiS2/5000"), "")

    def test_meta_uses_table_when_amp_empty(self):
        # 実データ相当: Servo Amp Model 空、Motor で対応表から容量を引く
        t = self._table()
        text = _prm(model="TWA-130", axis="R", amp="", motor="αiS2/5000")
        # Motor Number を実データに合わせる
        text = text.replace("A06B-2215-B000", "A06B-0212-B000")
        meta = S.read_product_meta(text, motor_caps=t)
        self.assertEqual(meta["capacity"], "20A")
        self.assertEqual(meta["capacity_src"], "対応表")
        self.assertEqual(meta["kind"], "回転")

    def test_meta_reads_param_2020(self):
        text = _prm(amp="")
        text = text.replace('"1815","A4","","","00000010",""\n',
                            '"1815","A4","","","00000010",""\n"2020","---","","","262",""\n')
        meta = S.read_product_meta(text)
        self.assertEqual(meta["motor_id"], "262")


class TestCapableControllers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        real = Path(__file__).resolve().parent.parent / "マスタ" / "制御装置マスタ.csv"
        cls.ctls = C.load_controllers(str(real))

    def test_single_axis_need(self):
        got = S.capable_controllers(self.ctls, ["160A"])
        units = {c.unit for c, _ in got}
        self.assertIn("10", units)   # 10号機は A=160A
        # 各割り当ては容量に一致
        for c, asg in got:
            self.assertEqual(c.caps[asg[0]], "160A")

    def test_excluded_controllers_gives_reason_and_partitions(self):
        for volt, conv in (("", False), ("200V", False), ("400V", True), ("200V", True)):
            kept = {id(c) for c, _ in S.capable_controllers(self.ctls, ["160A"], volt, conv)}
            ex = S.excluded_controllers(self.ctls, ["160A"], volt, conv)
            self.assertEqual(kept | {id(c) for c, _ in ex}, {id(c) for c in self.ctls})
            self.assertFalse(kept & {id(c) for c, _ in ex})        # 残った号機と外した号機は重ならない
            self.assertTrue(all(why for _c, why in ex))            # 理由は必ず出る

    def test_two_axes_need_distinct(self):
        got = S.capable_controllers(self.ctls, ["160A", "160A"])
        for c, asg in got:
            self.assertEqual(len(set(asg)), 2)              # 別々の軸
            self.assertTrue(all(c.caps[a] == "160A" for a in asg))

    def test_unknown_capacity_uses_any_axis(self):
        got = S.capable_controllers(self.ctls, ["", ""])
        # 2軸以上ある号機はすべて該当
        for c, asg in got:
            self.assertEqual(len(set(asg)), 2)

    def test_empty_needs_returns_all(self):
        got = S.capable_controllers(self.ctls, [])
        self.assertEqual(len(got), len(self.ctls))

    def test_voltage_filter_400v(self):
        # 400V製品は400V号機(27/28)のみ。号機27は AV400V で 20A 軸あり
        got = S.capable_controllers(self.ctls, ["20A"], voltage="400V")
        units = {c.unit for c, _ in got}
        # 35号機は 400V、33・34号機は電圧が空欄（不明は外さない）。200V の号機は入らない
        self.assertEqual(units, {"27", "28", "33", "34", "35"})
        for c, _ in got:
            self.assertIn(S.controller_voltage(c), ("400V", ""))     # 電圧不明（33・34号機）は外さない

    def test_voltage_filter_200v_excludes_400v(self):
        got = S.capable_controllers(self.ctls, ["20A"], voltage="200V")
        units = {c.unit for c, _ in got}
        self.assertNotIn("27", units)
        self.assertNotIn("28", units)

    def test_convert_400v_product_on_200v_machine(self):
        # 400V 20A の製品は 200V 号機では 40A の軸。外さずに読み替えて探す
        got = S.capable_controllers(self.ctls, ["20A"], voltage="400V", convert=True)
        units = {c.unit for c, _ in got}
        self.assertTrue(units - {"27", "28"})          # 200V号機も候補に残る
        for c, asg in got:
            want = "20A" if S.controller_voltage(c) in ("400V", "") else "40A"
            self.assertEqual(c.caps[asg[0]], want)

    def test_controller_voltage_norm(self):
        c27 = next(c for c in self.ctls if c.unit == "27")
        self.assertEqual(S.controller_voltage(c27), "400V")
        c10 = next(c for c in self.ctls if c.unit == "10")
        self.assertEqual(S.controller_voltage(c10), "200V")


if __name__ == "__main__":
    unittest.main()


class TestDisB:
    def test_is_dis_b(self):
        from nd287_app import seiban_flow as sf
        assert sf.is_dis_b("Dis80/400HV-B") and sf.is_dis_b("Dis60/1500-B")
        assert not sf.is_dis_b("Dis60/400") and not sf.is_dis_b("αiF12/4000-B")

    def test_smooth_series_matches_master_marks(self):
        from nd287_app import seiban_flow as sf, controllers as C
        import os
        cs = C.load_controllers(os.path.join(os.path.dirname(__file__), "..", "マスタ", "制御装置マスタ.csv")) \
            if hasattr(C, "load_controllers") else []
        if not cs:
            return
        j = {c.unit for c in cs if sf.servo_has_smooth(c.servo)}
        o = {c.unit for c in cs if c.b_corr.startswith("○")}
        assert j == o == {"32", "33", "34", "35"}
