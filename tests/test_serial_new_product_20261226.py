# -*- coding: utf-8 -*-
"""別の製品を始めたら前の機番を残さない（2026-12-26。違う製品の結果が前の機番の名前で保存できた）。
2台続けて測り、保存の名前・成績表（.BS）・検査アプリへ送る番号が、2台目の機番になることを本物の主画面で通す。"""
import time
from pathlib import Path

from test_link_e2e import Base, pump  # noqa: F401


class TestSerialNewProduct(Base):
    def make_two(self):
        w = self.make(bs_save_root=str(Path(self.tmp) / "bs"))
        w.mode_combo.setCurrentText("回転分割")
        return w

    def pick(self, w, model, serial=None):
        """人が型式を入れて、次の欄へ移る（編集の終わり）。機番は、聞かれたときだけ打つ。"""
        w.e_model.setText(model)
        w._on_model_typed()
        if serial is not None:
            w.e_machine.setText(serial)

    def run_and_save(self, w):
        w.start()
        self.assertIsNotNone(w.seq, w._start_refused)
        self.assertGreater(self.measure(), 0)
        w.save()
        pump(1.5)
        time.sleep(1.1)                                      # 保存の名前は秒まで

    def names(self, sub, pattern):
        return sorted(p.name for p in (Path(self.tmp) / sub).rglob(pattern))

    def test_second_product_does_not_take_first_serial(self):
        w = self.make_two()
        self.pick(w, "RTV-223", "1001")
        self.run_and_save(w)
        self.pick(w, "RTV-510,WA")                           # 次の製品
        self.assertEqual(w.e_machine.text(), "")
        self.assertIn("機番", "、".join(w.missing_required_fields()))
        w.start()                                            # 機番を入れるまで始まらない
        self.assertTrue(w.seq is None or w.seq.done())
        w.e_machine.setText("2002")
        self.run_and_save(w)
        self.assertEqual([n[:4] for n in self.names("save", "*.csv") if n[:4] in ("1001", "2002")], ["1001", "2002"])
        self.assertEqual(self.names("bs", "*.BS"), ["1001.BS", "2002.BS"])
        sent = sorted((d["model"], d["machine"]) for _, d in self.docs("rotaryMeasurements"))
        self.assertEqual(sent, [("RTV-223", "1001"), ("RTV-510,WA", "2002")])

    def test_same_product_keeps_serial(self):
        w = self.make_two()
        self.pick(w, "RTV-223", "1001")
        self.run_and_save(w)
        self.pick(w, "RTV-223")                              # 同じ型式の続き（再現・測り直し）
        self.assertEqual(w.e_machine.text(), "1001")
        w.mode_combo.setCurrentText("回転再現性")
        self.assertEqual(w.e_machine.text(), "1001")

    def test_new_order_number_of_same_model_clears(self):
        """はじめてモード: 受注伝票番号が決まった時。同じ型式でも番号が違えば別の1台。"""
        w = self.make_two()
        env = w.easy_machine_in_env()
        env["set_model"]("RTV-223")
        env["note_product"]("RTV-223", "50000001")
        w.e_machine.setText("1001")
        self.run_and_save(w)
        env["note_product"]("RTV-223", "50000001")           # 同じ伝票番号（フルの後のセミ）
        self.assertEqual(w.e_machine.text(), "1001")
        env["note_product"]("RTV-223", "50000002")
        self.assertEqual(w.e_machine.text(), "")

    def test_serial_typed_before_model_stays(self):
        w = self.make_two()
        self.pick(w, "RTV-223", "1001")
        self.run_and_save(w)
        w.e_machine.setText("2002")                          # 次の機番を先に打ってから型式
        self.pick(w, "RTV-510,WA")
        self.assertEqual(w.e_machine.text(), "2002")


if __name__ == "__main__":
    import unittest
    unittest.main()
