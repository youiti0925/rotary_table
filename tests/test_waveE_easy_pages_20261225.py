# -*- coding: utf-8 -*-
"""波E: はじめてモードの「機械に入れる」の全部の頁で、押せるはずの所が覆われていないか（2026-12-25）。
決まった道（27号機・RTV-223,SC・セミ）を、本物のボタンの順で最後の送る頁まで進め、頁を描くたびに調べる。字7と字12・1280×672。"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import test_easy_clamp_page_20261225 as C                                 # noqa: E402
from test_easy_switch import setUpModule, tearDownModule                 # noqa: E402,F401
from test_waveE_clickable_20261225 import covered                        # noqa: E402


class EasyPages(C.ClampPage):
    locals().update({k: None for k in dir(C.ClampPage) if k.startswith("test_")})

    def test_every_page_on_the_way_has_no_covered_button(self):
        import nd287_app.gui as G
        from PySide6 import QtWidgets
        app = QtWidgets.QApplication.instance()
        found, seen = [], []
        orig = None

        for pt in (7, 12):
            G.apply_font(app, pt)
            self.register(**{"クランプ": "○"})
            p = self.panel()
            win = p.window()
            win.resize(1280, 672)
            win.show()
            orig = p._render

            def watch(*a, _o=orig, _p=p, _w=win, _pt=pt, **k):
                r = _o(*a, **k)
                for _ in range(20):
                    app.processEvents()
                seen.append((_pt, _p.page))
                for b in covered(_w):
                    found.append((_pt, _p.page, b))
                return r
            p._render = watch
            self.decide(p)
            self.one_stage(p, "セミ")
            self.estop(False)
            for _ in range(3):
                if p.page != "power":
                    break
                p._main()
            if p.page != "prog":
                p._main()
            p._render()
        self.assertTrue(len(seen) >= 6, seen)
        self.assertEqual(found, [], f"頁ごとの覆われた物（見た頁: {sorted(set(seen))}）")


if __name__ == "__main__":
    unittest.main()
