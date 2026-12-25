"""はじめてモード（EasyModeDialog 全体）・RTV-223,SC・27号機・50015080（会社の .prm はフルの値）。
フルだけ（続けて測らない・分割＋再現性）→ 閉じる → セミ・モーターだけ、の2本を、最初の頁から保存まで。偽の機械。"""
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_easy_sc27_day as D                                           # noqa: E402
import test_easy_nd287_day as ND                                          # noqa: E402
from PySide6 import QtWidgets                                             # noqa: E402
from test_easy_switch import setUpModule, tearDownModule                  # noqa: E402,F401


class DayDlg(D.Day27):
    locals().update({k: None for k in dir(D.Day27) if k.startswith("test_")})

    def setUp(self):
        super().setUp()
        rows = D.PB_ROWS + [("1013", "'00000000"), ("1260", "'360.000"), ("1820", "2")]
        d = Path(self.settings["param_product_dir"])
        (d / "R50015080.prm").write_text(D.prm("RTV-223,SC", "50015080", rows), encoding="cp932")
        import kinds_fixture as KF
        x2 = self.work / "kinds_dlg.xlsx"
        KF.make(x2, extra=KF.SC_ROWS)
        main = self.day.main
        main.settings["kind_conditions_xlsx"] = str(x2)
        main.reload_kind_table()

    def open_dialog(self, kind):
        import test_easy_mode as TM
        from nd287_app import easy_mode, easy_flow as F
        main = self.day.main
        main.e_model.setText("RTV-223,SC")
        main.on_model_entered()
        dlg = easy_mode.EasyModeDialog(main, TM.FakePoller(TM.S(aut=0, emergency=1)))
        dlg._lan_run = lambda script, timeout=20: "[]"
        dlg.show()
        QtWidgets.QApplication.processEvents()
        dlg._start_flow("measure")
        dlg.ctx["params"], dlg.ctx["prog"] = "auto", "auto"
        self.F = F
        for _ in range(4):
            if F.STEPS[dlg.i]["id"] == "cond_check":
                break
            dlg._next()
            QtWidgets.QApplication.processEvents()
        dlg._choose_kind(kind)
        QtWidgets.QApplication.processEvents()
        self.log.append(("測り方の頁", F.STEPS[dlg.i]["id"], main.chosen_kind(), main.current_mode(), "次へ", dlg.b_next.isEnabled()))
        self.addCleanup(dlg.close)
        return dlg

    def run_stage(self, kind, label):
        F = None
        main = self.day.main
        dlg = self.open_dialog(kind)
        F = self.F
        pages = []
        for _ in range(4):
            dlg._next()
            QtWidgets.QApplication.processEvents()
            pages.append(F.STEPS[dlg.i]["id"])
            if pages[-1] == "machine_in":
                break
        w = dlg._wiz
        pages.append(w.page)
        w._main()                                                         # 何で回しますか（製品のモーター）→ 伝票番号
        pages.append(w.page)
        w.e_seiban.setText("50015080")
        w._search()
        t0 = time.monotonic()
        while time.monotonic() - t0 < 20 and not w.products:
            QtWidgets.QApplication.processEvents()
            time.sleep(0.05)
        for _ in range(50):
            QtWidgets.QApplication.processEvents()
        self.log.append((label + " 伝票の頁", w.page, "検出器", w.semi, "次へ", w.b_main.isEnabled(), "種類", main.chosen_kind(), "モード", main.current_mode()))
        w._main()
        pages.append(w.page)
        for _ in range(5):
            if w.page == "kind":
                cs = w._cond_state()
                self.log.append((label + " 測り方の頁", "種類", main.chosen_kind(), "検出器", w.semi, "選んでいる", cs.get("chosen") or cs.get("kind"),
                                 "条件", (cs.get("div") or {}).get("params"), "次へ", w.b_main.isEnabled()))
                w._main()
                pages.append(w.page)
            else:
                break
        self.log.append((label + " 頁の順", pages))
        ND.TestPanel.pick(self, w, "27")
        w._main()
        pages.append(w.page)
        w._read()
        self.log.append((label + " 読み", w.rd.get("ok"), w.rd.get("error")))
        w._main()
        for k, r in enumerate(list(w.rows)):
            if not r["axis"]:
                w._apply_axis(k, D.AX)
        w._render()
        self.log.append((label + " 決まったこと", w.page, [(r.get("kind"), r.get("axis")) for r in w.rows], "種類", main.chosen_kind(), "モード", main.current_mode()))
        self.one_stage(w, label)
        self.finish(w, label, kind)
        return dlg, w

    def test_full_then_semi_dialog(self):
        try:
            self.run_stage("フル・スケール付き", "フル")
            self.estop(True)
            self.run_stage("セミ・モーター", "セミ")
        finally:
            for x in self.log:
                print("LOGD", str(x)[:600])


if __name__ == "__main__":
    unittest.main()
