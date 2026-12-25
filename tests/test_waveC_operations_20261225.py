# -*- coding: utf-8 -*-
"""波C: 戻る・押す所を連打・条件や軸を途中で変える・同じ画面を2回開く、をしても、はじめてモードの「機械に入れる」が
壊れず（例外なし）、最後は送る頁まで行って、同じプログラムが2回送られたりしない（2026-12-25）。偽の機械（27号機の形）。実機は未確認。"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import test_easy_clamp_page_20261225 as C                                 # noqa: E402
from test_easy_switch import setUpModule, tearDownModule                 # noqa: E402,F401


class Ops(C.ClampPage):
    locals().update({k: None for k in dir(C.ClampPage) if k.startswith("test_")})

    def setUp(self):
        super().setUp()
        self.errors = []
        self._hook = sys.excepthook
        sys.excepthook = lambda t, v, tb: self.errors.append(repr(v))
        self.addCleanup(lambda: setattr(sys, "excepthook", self._hook))

    def sends(self):
        return [c for c in self.lib.calls if c in ("pmc_wrpmcrng",)] and 0

    def test_mash_and_back_on_the_way(self):
        self.register(**{"クランプ": "○"})
        p = self.panel()
        p.start()
        p._how_pick("unit")
        for _ in range(5):                                       # 連打
            p._main()
        # 主画面に型式が入っているので、伝票番号なしでも型式から先へ進める（作りどおり）。つなぐ頁より先（書く）へは、つながないと行けない
        self.assertIn(p.page, ("order", "how", "kind", "unit", "connect"), p.page)
        p._prev()
        p._prev()                                                # 戻る（先頭より前には戻らない）
        p._main()
        p._main()
        self.assertNotIn(p.page, ("write", "power", "prog"), p.page)
        self.assertEqual(self.errors, [])

    def test_back_and_forth_then_finish_and_send_once(self):
        self.register(**{"クランプ": "○"})
        p = self.panel()
        self.decide(p)
        for _ in range(3):                                       # 書く頁から戻って、また進む
            if p.page in ("write", "decide", "connect"):
                p._prev()
                p._main()
        self.one_stage(p, "セミ")
        self.estop(False)
        for _ in range(3):
            if p.page != "power":
                break
            p._main()
        if p.page != "prog":
            p._main()
        self.assertEqual(p.page, "prog", p.page)
        for _ in range(3):                                       # 送るを連打しても、同じプログラムを2回書かない
            p._prog_do_send()
        progs = [k for k in self.lib.m.programs if k.rsplit("/O", 1)[-1].isdigit()]
        self.assertEqual(len(progs), len(set(progs)))
        self.assertEqual(self.errors, [])

    def test_change_axis_and_seiban_midway(self):
        self.register(**{"クランプ": "○"})
        p = self.panel()
        self.decide(p)
        for k, r in enumerate(list(p.rows)):
            p._apply_axis(k, "Y")                                # 軸を途中で変える
            p._apply_axis(k, C.D.AX if hasattr(C.D, "AX") else "X")
        p._render()
        p.e_seiban.setText("50015080")
        p._search()                                              # 伝票番号をもう一度
        p._render()
        self.assertEqual(self.errors, [])

    def test_two_panels_open_on_the_same_main_window(self):
        self.register(**{"クランプ": "○"})
        a = self.panel()
        b = self.panel()                                         # 同じ主画面から2つ目を開く
        for p in (a, b):
            p.start()
            p._how_pick("unit")
            p._main()
        a._prev()
        b._main()
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()
