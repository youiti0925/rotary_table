# -*- coding: utf-8 -*-
"""「検索中なのでお待ちください」が出ている最中の窓を、会社PCの条件(1280×672・字7pt)で写す。偽のデータだけ。
使い方: QT_QPA_PLATFORM=offscreen python tools/検索中の窓を写す.py 出力フォルダ"""
import copy, os, sys, tempfile, threading, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets, QtCore
from nd287_app import settings as S, nd287
_tmp = Path(tempfile.mkdtemp())
S.settings_path = lambda: _tmp / "settings.json"
from nd287_app import gui as G, report, product_search as PS, product_pick_ui as U, search_wait
from nd287_app.settings import DEFAULTS
search_wait._store_path = lambda: _tmp / "sec.json"
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
G.apply_font(app, 7); G.apply_theme(app, "ネイビー・コーポレート")
def pump(n=10):
    for _ in range(n):
        app.processEvents(); QtCore.QThread.msleep(20)
def st():
    d = copy.deepcopy(DEFAULTS)
    d.update(focas_auto_find=False, save_root=str(_tmp / "save"), bs_save_root=str(_tmp), webapp_sync_enabled=False, ui_font_pt=7)
    return d
release = threading.Event()
def slow(root, model="", machine="", limit=None, progress=None):
    progress("保存先のフォルダから .BS/.KS を集めています", 0, 0); time.sleep(0.4)
    for i in range(0, 400, 5):
        progress("400 件の見出しを読んでいます", i, 400)
        if i >= 120 and not release.is_set():
            release.wait(30)
        time.sleep(0.02)
    return []
report.search_inspection = slow
w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, st()); w.flow_timer.stop(); w.resize(1280, 672); w.show(); pump()
d = G.PastDataDialog(w); d.resize(900, 316); d.show(); search_wait.save_last("past_data", 20)
d.reload(); time.sleep(1.2); pump(30)
t = d.lbl_root.text(); print("過去データ:", t)
d.grab().save(str(OUT / "検索中_過去データ.png")); release.set(); time.sleep(1.5); pump(30)
print("終わり:", d.lbl_root.text())
# 型式で探す（製品の窓）
def slow_ps(folder, q, **kw):
    kw["progress"](100, 5000)
    PS.STATE.update(done=100, total=5000, busy=True, started=time.time() - 10)
    kw["progress"](100, 5000); release2.wait(30)
    PS.STATE["busy"] = False
    return {"groups": [], "n_files": 0, "n_index": 0, "too_many": False}
release2 = threading.Event(); PS.search = slow_ps
p = U.ProductPickDialog(None, folder="X", query="RTV-231", auto=False); p.resize(900, 560); p.show(); pump()
p.start(); time.sleep(1.2); pump(30); print("型式で探す:", p.lbl.text())
p.grab().save(str(OUT / "検索中_型式で探す.png")); release2.set(); time.sleep(0.5); pump(20); print("終わり:", p.lbl.text())
