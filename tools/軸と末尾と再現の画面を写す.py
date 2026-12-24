# -*- coding: utf-8 -*-
"""まとめ枝の変わった画面（号機の一覧と軸の欄・軸を押して選ぶ所・合わない時の赤い知らせ・機番の末尾の表・RSKの「n か所目」）を
会社PCの条件（1280×672・字7pt・ネイビー・コーポレート）で写す。偽の機械だけ。
使い方: QT_QPA_PLATFORM=offscreen python tools/軸と末尾と再現の画面を写す.py 出力フォルダ"""
import copy, os, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "模擬_画面"
OUT.mkdir(parents=True, exist_ok=True)
from PySide6 import QtWidgets, QtCore
from nd287_app import settings as S, nd287
_tmp = Path(tempfile.mkdtemp())
S.settings_path = lambda: _tmp / "settings.json"
nd287.time.sleep = lambda s: None
from nd287_app import gui as G
from tests.test_easy_machine_in import TestPanelNoDeadEnd20261212, TestPanel

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
G.apply_font(app, 7)
G.apply_theme(app, "ネイビー・コーポレート")


def pump(n=8):
    for _ in range(n):
        app.processEvents(); QtCore.QThread.msleep(20)


def shot(w, name):
    pump()
    f = OUT / f"{name}.png"
    w.grab().save(str(f))
    print(f"{f.name}: {w.width()}x{w.height()}")


class Shots(TestPanelNoDeadEnd20261212):
    def _show(self, p):
        p.resize(1280, int(os.environ.get("PH", "640"))); p.show(); pump()

    def test_zz_shots(self):
        self.up[0] = True
        p = self.panel(); self._show(p)
        TestPanel.to_unit(self, p)
        self.pick(p, "23"); p._render(); shot(p, "軸1_号機を選んだ_40Aは1つ")
        p.products[0]["cap"] = "20A"
        self.pick(p, "23"); p._render(); shot(p, "軸2_同じ容量が複数_押す前")
        p._pre_press("回転", "Y"); shot(p, "軸3_Yを押した後")
        p._pre_pick("回転", "Z"); p._main(); p._read(); p._main(); shot(p, "軸4_容量が合わない_赤い知らせ")


def main():
    suite = unittest.TestSuite([Shots("test_zz_shots")])
    unittest.TextTestRunner(verbosity=1).run(suite)
    from nd287_app.serial_suffix_ui import SuffixDialog
    d = SuffixDialog(None, serial="266492"); d.resize(int(os.environ.get("SW", "394")), int(os.environ.get("SH", "305"))); d.show(); shot(d, "末尾1_機番の末尾の表")
    # RSK（角度が決まらない）を主画面で
    import copy as cp
    from nd287_app.settings import DEFAULTS
    from nd287_app.rs_format import data_to_rs_doc, save_rs
    pts = [0.0, 10.0, 20.0]
    data = {}
    for b, a in enumerate(pts):
        data[("cw", b)] = [a + (0.5 + b) / 3600, a + 1.0 / 3600, a + 0.2 / 3600]
        data[("ccw", b)] = [a + (2.0 + b) / 3600, a + 1.5 / 3600, a + 3.0 / 3600]
    path = _tmp / "266492TY.RSK"
    save_rs(str(path), data_to_rs_doc(pts, data, model="RT-283,F", date="2026/12/24", operator="TEST"))
    st = cp.deepcopy(DEFAULTS)
    st.update(focas_auto_find=False, save_root=str(_tmp / "s"), bs_save_root="", webapp_sync_enabled=False, ui_font_pt=7)
    w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
    w.flow_timer.stop(); w.resize(1280, 672); w.show(); pump()
    w.load_path(str(path)); w.resize(1280, 672); shot(w, "再現1_RSKはn か所目")


if __name__ == "__main__":
    main()
