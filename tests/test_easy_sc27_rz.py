"""はじめてモード・RTV-223,SC・27号機・50015080 だけで、「フルクロ」→「続けてセミクロも測る: モーターで測る」。
会社の R50015080.prm が フルクロの値（1013・1260・1820入り）の日。偽の機械。人が選び直す所が無いかを見る。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_easy_sc27_day as D                                           # noqa: E402
from PySide6 import QtWidgets                                             # noqa: E402
from test_easy_switch import setUpModule, tearDownModule                  # noqa: E402,F401


class DayRZ(D.Day27):
    locals().update({k: None for k in dir(D.Day27) if k.startswith("test_")})

    def test_full_then_semi_same_product(self):
        rows = D.PB_ROWS + [("1013", "'00000000"), ("1260", "'360.000"), ("1820", "2")]
        d = Path(self.settings["param_product_dir"])
        (d / "R50015080.prm").write_text(D.prm("RTV-223,SC", "50015080", rows), encoding="cp932")
        try:
            # --- フルクロ側（連続測定のフル工程: 製品どおり・分割＋再現性）---
            p = self.panel(semi_pref=False, choice_pref="one")
            self.decide(p, "50015080", kind="フル・スケール付き")
            self.log.append(("フル 位置を読む検出器", p.semi, [(o["full"], o["stop"]) for o in p.semi_opts]))
            self.one_stage(p, "フル")
            self.finish(p, "フル", "フル・スケール付き")
            self.estop(True)
            # --- セミクロ側（連続測定のセミ工程: 「セミクロにする」が初めから選ばれている）---
            q = self.panel(semi_pref=True, choice_pref="division")
            self.decide(q, "50015080", kind="セミ・モーター")
            for _ in range(200):
                QtWidgets.QApplication.processEvents()
            self.log.append(("セミ 位置を読む検出器（人は触っていない）", q.semi, [(o["full"], o["stop"], o.get("basis")) for o in q.semi_opts]))
            self.one_stage(q, "セミ")
            self.finish(q, "セミ", "セミ・モーター")
        finally:
            for x in self.log:
                print("LOGR", str(x)[:600])


if __name__ == "__main__":
    unittest.main()
