# -*- coding: utf-8 -*-
"""容量を番手から推定しない・軸はモーター番号とギヤ比で見当をつけて人が確かめる（2026-12-12 利用者。TWA-200 を 29号機で）。"""
import unittest

from nd287_app import easy_live, easy_machine_in as E, product_search as PS, seiban_flow as S

# 29号機を読んだ値（読むだけ。2026-12-12）: X・Y は 255・2165=25（20A）、Z・A は 273・2165=45（40A）、ギヤ比 Z=1/125・A=1/250
PROBE29 = {"axes": {1: {"motor_id": "255", "amr": "25", "g2084": "3", "g2085": "1000"},
                    2: {"motor_id": "255", "amr": "25", "g2084": "3", "g2085": "1000"},
                    3: {"motor_id": "273", "amr": "45", "g2084": "1", "g2085": "125"},
                    4: {"motor_id": "273", "amr": "45", "g2084": "1", "g2085": "250"}}}


class C29:
    voltage = "AC200V"


def twa200(tilt_gear="1/250", rot_gear="1/125", motor="273"):
    return [{"kind": "傾斜", "cap": "", "voltage": "200V", "motor_id": motor, "gear": tilt_gear},
            {"kind": "回転", "cap": "", "voltage": "200V", "motor_id": motor, "gear": rot_gear}]


class TestNoGuess(unittest.TestCase):
    def test_alpha_if4_is_not_guessed_as_20a(self):
        self.assertEqual(S.standard_capacity("αiF4/5000"), "")             # 番手からは決めない
        cap, src = S.product_capacity("", "αiF4/5000", "A06B-0223-B000", "273", None)
        self.assertNotEqual(cap, "20A")
        if cap:                                                            # 容量の表（根拠のある値）にあれば、その値と出どころ
            self.assertEqual(src, "容量表")
        self.assertEqual(PS.capacity_text({"system": "FANUC", "capacity": "", "voltage": "200V"}), "容量不明 200V")

    def test_registered_capacity_is_used(self):
        caps = S.parse_motor_caps("モーター型式,モーター番号,モーターID,容量\n,A06B-0223-B000,,40A\n")
        self.assertEqual(S.product_capacity("", "αiF4/5000", "A06B-0223-B000", "273", caps), ("40A", "対応表"))


class TestDecideByMotorAndGear(unittest.TestCase):
    def test_twa200_goes_to_z_and_a_not_x_and_y(self):
        rows = E.decide_rows(twa200(), PROBE29, C29())
        self.assertEqual([r["axis"] for r in rows], ["A", "Z"])          # 傾斜はギヤ比 1/250 の A、回転は 1/125 の Z
        self.assertTrue(all(r.get("confirm") for r in rows))              # 「この軸でいいですか？」
        self.assertTrue(all(r["motor"] == "product" for r in rows))
        text = E.card_text({"units": ["29"]}, rows)
        self.assertIn("傾斜→A軸（モーター 273・40A）", text)
        self.assertIn("回転→Z軸（モーター 273・40A）", text)
        self.assertIn("ギヤ比も同じ（1/250）", rows[0]["why"])

    def test_without_gear_the_same_motor_axes_still_come_first(self):
        rows = E.decide_rows(twa200(tilt_gear="", rot_gear=""), PROBE29, C29())
        self.assertEqual(sorted(r["axis"] for r in rows), ["A", "Z"])

    def test_person_can_swap_and_pick_any_axis(self):
        rows = E.decide_rows(twa200(), PROBE29, C29())
        out = E.change_axis(rows, 0, "Z", PROBE29)                        # 傾斜を Z に → 回転は A に入れ替わる
        self.assertEqual([r["axis"] for r in out], ["Z", "A"])
        out = E.change_axis(out, 0, "X", PROBE29)                         # X（255）も選べる。仮モーターになる
        self.assertEqual(out[0]["axis"], "X")
        self.assertEqual((out[0]["motor"], out[0]["motor_id"]), ("temp", "255"))

    def test_no_same_motor_asks_the_person(self):
        rows = E.decide_rows(twa200(motor="285"), PROBE29, C29())          # αiS8/4000 の製品を 29号機へ（仮モーター）
        self.assertEqual([r["axis"] for r in rows], ["", ""])
        self.assertEqual(rows[0]["alternatives"], ["X", "Y", "Z", "A"])
        self.assertIn("使う軸を選んでください", rows[0]["why"])

    def test_known_capacity_picks_by_capacity_and_warns_when_changed(self):
        prods = [{"kind": "回転", "cap": "40A", "voltage": "200V", "motor_id": "273", "gear": "1/125"}]
        rows = E.decide_rows(prods, PROBE29, C29())
        self.assertIn(rows[0]["axis"], ("Z", "A"))
        out = E.change_axis(rows, 0, "X", PROBE29)
        self.assertIn("機械のこの軸は 20A。製品は 40A です", out[0]["why"])

    def test_file_gear_reads_2084_2085(self):
        self.assertEqual(E.file_gear({"values": {2084: "1", 2085: "250"}}), "1/250")
        self.assertEqual(E.file_gear({"values": {}}), "")


class TestKnownCapacityStillLooksAtGear(unittest.TestCase):
    def test_twa200_with_40a_goes_to_a_and_z_by_gear(self):
        prods = [dict(p, cap="40A") for p in twa200()]
        rows = E.decide_rows(prods, PROBE29, C29())
        self.assertEqual([r["axis"] for r in rows], ["A", "Z"])
        self.assertTrue(all(r.get("confirm") for r in rows))


class TestBandWhileTheMachineInPageConnects(unittest.TestCase):
    def test_paused_says_the_page_connects(self):
        chips = easy_live.status_chips({}, {"online": False}, {"machine_paused": True})
        self.assertIn(("機械", "この画面でつなぎます", "plain"), chips)
        chips = easy_live.status_chips({}, {"online": False}, {})
        self.assertIn(("機械", "見えていません", "wait"), chips)


if __name__ == "__main__":
    unittest.main()
