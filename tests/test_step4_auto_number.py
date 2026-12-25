# -*- coding: utf-8 -*-
"""かんたん作成④: 機械に同じ番号で別のプログラム（手で作った物）がある時、アプリが空いている番号を選び、
「送る」1回で進む（2026-12-25 ゆうさん「ループするよ」）。本体の M98 の呼び先も、サブの番号とそろって変わる。偽の機械。"""
import re
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_wizard_step4 as T                                           # noqa: E402


class AutoNumber(T.Step4Base):
    def wait_moved(self, w):
        t0 = time.monotonic()
        while time.monotonic() - t0 < 20:
            self.app.processEvents()
            d = w._prog_dlg
            if not d._busy and w._p_states and "differs" not in w._p_states.values():
                self.app.processEvents()
                if not d._busy:
                    return
            time.sleep(0.01)
        self.fail(f"空いている番号に変わりません: {w._p_states}")

    def test_taken_number_is_avoided_and_one_send_goes_through(self):
        w = self.step4()                                                # 偽の機械の O1000 は、手で作った別のプログラム
        self.wait_moved(w)
        nums = dict((r, sp.value()) for r, sp in w._p_spins)
        self.assertEqual(nums["main"], 100)
        self.assertNotEqual(nums["sub"], 1000)
        code = w.txt_p_code.toPlainText()
        self.assertEqual(set(re.findall(r"M98\s*P(\d+)", code)), {str(nums["sub"])})       # 本体の呼び先がサブとそろう
        self.assertIn(f"{nums['sub']:04d}", " ".join(re.findall(r"^O(\d+)", code, re.M)))
        self.assertIn(f"O1000 → O{nums['sub']:04d}", w.lbl_p_moved.text())                 # 選んだ番号を1行で出す
        self.assertFalse(w.lbl_p_moved.isHidden())
        before = repr(self.client.machine.programs[T.FOLDER + "O1000"])
        self.send(w)                                                    # 「送る」1回
        self.assertEqual(self.results(w), ["OK", "OK"])
        self.assertFalse(w.b_measure.isHidden())                        # 「測定へ進む」が出る
        self.assertEqual(repr(self.client.machine.programs[T.FOLDER + "O1000"]), before)   # 機械の手で作った物は消していない・変えていない

if __name__ == "__main__":
    unittest.main()
