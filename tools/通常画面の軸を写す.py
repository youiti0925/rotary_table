# -*- coding: utf-8 -*-
"""通常画面（かんたん作成）の、つなぐ前の軸（同じ容量の軸が行に分かれる所・容量が合わず止まる文）を
1280×672・字7pt・ネイビー・コーポレートで写す。偽の機械だけ。
使い方: QT_QPA_PLATFORM=offscreen python tools/通常画面の軸を写す.py 出力フォルダ"""
import os, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "模擬_画面"
OUT.mkdir(parents=True, exist_ok=True)
from PySide6 import QtWidgets, QtCore
import nd287_app.gui as G
from test_wizard_probe_two_axis import TwoAxisBase

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
G.apply_font(app, 7)
G.apply_theme(app, "ネイビー・コーポレート")


def pump(n=8):
    for _ in range(n):
        app.processEvents(); QtCore.QThread.msleep(20)


def shot(w, name):
    pump()
    f = OUT / f"{name}.png"; w.grab().save(str(f)); print(f"{f.name}: {w.width()}x{w.height()}")


class Shots(TwoAxisBase):
    def test_zz(self):
        w, client = self.make(t_hv=True, r_hv=True, t_hits=(4,), r_hits=(5,))      # 傾斜・回転とも80A（A・B軸が同じ容量）
        w.resize(1280, 640); w.show(); pump()
        self.search(w)
        for i in range(w._stack.count() if hasattr(w, "_stack") else 0):
            pass
        # 簡単表示は1段ずつ。号機を選ぶ段まで進む
        for _ in range(4):
            if w.b_next.isEnabled() and not w.box2.isVisibleTo(w):
                w.b_next.click(); pump()
        shot(w, "通常1_制御装置の選び_軸ごとに行が分かれる")
        print("候補:", [w.cmb_ctrl.itemText(i) for i in range(w.cmb_ctrl.count())][:12])
        w.cmb_ctrl.showPopup(); pump()
        v = w.cmb_ctrl.view().window()
        shot(v, "通常2_候補の一覧")
        w.cmb_ctrl.hidePopup()
        # 容量が合わず止まる時の文（書く前の警告の文をそのまま窓にして写す）
        pr = w._machine_probe
        k = next(k for k in pr["axes"] if w._axis_letter(k) == "B")
        pr["axes"][k]["amr"] = "45"
        msgs = []
        orig = QtWidgets.QMessageBox.warning
        QtWidgets.QMessageBox.warning = staticmethod(lambda p, t, m, *a, **kw: msgs.append((t, m)))
        try:
            self.assertIsNone(w._gather(need_out=False))
        finally:
            QtWidgets.QMessageBox.warning = orig
        t, m = msgs[0]
        box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Warning, t, m); box.show(); shot(box, "通常3_容量が合わず止まる文")
        print(m)


if __name__ == "__main__":
    unittest.TextTestRunner(verbosity=1).run(unittest.TestSuite([Shots("test_zz")]))
