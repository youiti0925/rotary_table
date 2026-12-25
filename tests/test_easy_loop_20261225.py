"""はじめてモード: RTV-223,SC・フルクロ・続けてセミ（モーター）→ 何で回しますか → 伝票番号 50015080 → 種類の頁。
種類の頁のボタンを押しても、同じ頁（何で回しますか・伝票番号）を2回通らない事を確かめる（2026-12-25 ゆうさん「ループする」）。偽の機械。"""
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_easy_sc27_dlg as DL                                           # noqa: E402
from PySide6 import QtWidgets                                             # noqa: E402
from test_easy_switch import setUpModule, tearDownModule                  # noqa: E402,F401


def pump(n=60):
    for _ in range(n):
        QtWidgets.QApplication.processEvents()
        time.sleep(0.01)


class Loop(DL.DayDlg):
    locals().update({k: None for k in dir(DL.DayDlg) if k.startswith("test_")})

    def to_kind(self, dlg):
        F = self.F
        pages = []
        for _ in range(6):
            dlg._next()
            pump(5)
            pages.append(F.STEPS[dlg.i]["id"])
            if pages[-1] == "machine_in":
                break
        w = dlg._wiz
        pages.append(w.page)
        w._main()
        pages.append(w.page)
        w.e_seiban.setText("50015080")
        w._search()
        t0 = time.monotonic()
        while time.monotonic() - t0 < 20 and not w.products:
            pump(3)
        pump()
        w._main()
        pages.append(w.page)
        return w, pages

    def extra_buttons(self, w):
        def walk(lay, out):
            for i in range(lay.count()):
                it = lay.itemAt(i)
                if it.widget() is not None:
                    x = it.widget()
                    out += [c for c in [x] + x.findChildren(QtWidgets.QPushButton) if isinstance(c, QtWidgets.QPushButton)]
                elif it.layout() is not None:
                    walk(it.layout(), out)
            return out
        return walk(w.extra, [])

    def test_planned_semi_is_not_asked_again(self):
        """続けてセミ（モーター）を選んで来た: 種類の頁に、同じ事を聞くボタンを出さない。「次へ」で号機の頁へ進む。"""
        dlg = self.open_dialog("フル・スケール付き")
        dlg._rz_once_pick("セミ・モーター")
        pump()
        w, pages = self.to_kind(dlg)
        self.assertEqual(pages[-3:], ["how", "order", "kind"])
        self.assertEqual([b.text() for b in self.extra_buttons(w) if "続けてセミクロ" in b.text()], [])
        self.assertTrue(w.b_main.isEnabled())
        w._main()
        self.assertEqual(w.page, "unit")

    def test_detour_comes_back_to_kind_page(self):
        """続けて測らないで来て、種類の頁の「続けてセミクロも測る…」を押す → 測り方の頁 → 次へ。
        何で回しますか・伝票番号をもう一度通らず、種類の頁にもどる（製品は裏で探す＝本物の画面と同じ）。伝票番号の欄が消えていても同じ。"""
        for dead in (False, True):
            with self.subTest(dead=dead):
                dlg = self.open_dialog("フル・スケール付き")
                F = self.F
                w, pages = self.to_kind(dlg)
                self.assertEqual(w.page, "kind")
                self.assertFalse(w.sync)
                go = [b for b in self.extra_buttons(w) if "続けてセミクロ" in b.text()]
                self.assertEqual(len(go), 1)
                if dead:
                    w.e_seiban = None                                     # 本物の画面: 種類の頁では、伝票番号の欄はもう消えている
                go[0].click()
                pump()
                self.assertEqual(F.STEPS[dlg.i]["id"], "cond_check")
                self.assertEqual((dlg.ctx.get("other_preset") or {}).get("query"), "50015080")
                seen = []
                for _ in range(4):
                    dlg._next()
                    pump()
                    seen.append(F.STEPS[dlg.i]["id"])
                    if seen[-1] == "machine_in":
                        break
                w2 = dlg._wiz
                t0 = time.monotonic()
                while time.monotonic() - t0 < 20 and w2.page != "kind":
                    seen.append(w2.page)
                    pump(3)
                self.assertEqual(w2.page, "kind", seen[:8])
                self.assertNotIn("how", seen)
                self.assertTrue(w2.products)
                dlg.close()


if __name__ == "__main__":
    unittest.main()
