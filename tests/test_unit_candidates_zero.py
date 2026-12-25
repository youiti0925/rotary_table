"""制御装置マスタの「Oi-MD」（0が英字のO）を、機械の 0i として見分ける（27・28号機。2026-12-25）。"""
import unittest
from pathlib import Path

from nd287_app import controllers as C, focas_backup as FB

MASTER = Path(__file__).resolve().parent.parent / "マスタ" / "制御装置マスタ.csv"


class TestZero(unittest.TestCase):
    def test_27_is_found_by_machine_reading(self):
        cs = C.load_controllers(str(MASTER))
        got = FB.unit_candidates({"cnc_type": "0", "mt_type": "M", "version": "21.0", "axes": 4}, cs)
        self.assertEqual(got, ["27"])          # 12/16 の27号機の控え: 0i・D4F1・21.0・4軸

    def test_letter_o_and_zero_are_same(self):
        cs = [C.Controller("1", cnc="Oi-MD", ver="13.0"), C.Controller("2", cnc="0i-MD", ver="13.0"), C.Controller("3", cnc="31i-MA", ver="13.0")]
        for c in cs:
            c.caps = {a: "20A" for a in ("X", "Y", "Z", "A")}
        got = FB.unit_candidates({"cnc_type": "0", "mt_type": "M", "version": "13.0", "axes": 4}, cs)
        self.assertEqual(got, ["1", "2"])


if __name__ == "__main__":
    unittest.main()
