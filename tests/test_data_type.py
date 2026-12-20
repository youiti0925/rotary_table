# -*- coding: utf-8 -*-
from nd287_app import data_type as D


def test_four_sheets_of_35():
    assert D.loop_and_motor("", "266492TY", "CARTO セミクロ XL-80") == ("セミクロ", "正規モーター")
    assert D.loop_and_motor("", "266492CTY_20261218", "CARTO フルクロ XL-80") == ("フルクロ", "正規モーター")


def test_letters_and_kind():
    assert D.loop_and_motor("セミ・駆動装置", "123456K", "") == ("セミクロ", "駆動装置")
    assert D.loop_and_motor("", "123456KCTY", "") == ("フルクロ", "駆動装置")
    assert D.loop_and_motor("セミ・モーター", "123456I", "") == ("セミクロ", "仮モーター")


def test_no_guess_and_conflict():
    assert D.loop_and_motor("", "266492", "") == (D.UNKNOWN, D.UNKNOWN)
    assert D.loop_and_motor("", "266492TY", "")[0] == "セミクロ"
    assert D.loop_and_motor("セミ・モーター", "123456CTY", "")[0] == D.CONFLICT
    assert D.loop_and_motor("セミ・モーター", "123456KTY", "")[1] == D.CONFLICT


def test_attached_suffix():
    assert D.attached_suffix("266492CTY_20261218") == "CTY"
    assert D.attached_suffix("266492TY") == "TY"
    assert D.attached_suffix("266492-X1") == ""
    assert D.attached_suffix("266492") == ""
    assert D.attached_suffix("266492ZZ") == "ZZ" and D.known_suffix("266492ZZ") == ""


def test_name_from_file():
    assert D.name_from_file("266492", "266492TY_傾斜") == "266492TY"
    assert D.name_from_file("266492", "266492CTY_20261218_傾斜_再現") == "266492CTY_20261218"
    assert D.name_from_file("266492", "266492_傾斜") == "266492"
    assert D.name_from_file("266492", "控え_傾斜") == "266492"
    assert D.name_from_file("266492", "2664921_傾斜") == "266492"


def test_banner():
    s = D.banner("傾斜", "", "266492CTY", "CARTO フルクロ", True, False, True)
    assert s == "【傾斜】　フルクロ　／　正規モーター　／　ホイールあり ・ ウォームなし ・ 再現あり"


# run_tests.py は unittest で流す（pytest 書式の関数は見つからず「0件で失敗」になっていた）ので、同じ関数を unittest からも呼ぶ
import unittest


class TestDataType(unittest.TestCase):
    def test_all_functions(self):
        for name, fn in sorted(globals().items()):
            if name.startswith("test_") and callable(fn):
                with self.subTest(name):
                    fn()
