# -*- coding: utf-8 -*-
"""道具の窓（設定・機械と直接つなぐ・過去データなど。2026-12-21 設計「窓の見た目の設計し直し」4章）を本物のアプリの窓で開き、
会社PCの使える所 1280×672・字7pt の条件で写す。偽の機械・一時フォルダだけ。会社PC・機械には触らない。
使い方: QT_QPA_PLATFORM=offscreen python tools/道具の窓を写す.py 出力フォルダ [名前の一部 …]"""
import copy, os, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets, QtCore
from nd287_app import settings as S, nd287
_tmp = Path(tempfile.mkdtemp())
S.settings_path = lambda: _tmp / "settings.json"
nd287.time.sleep = lambda s: None
from nd287_app import gui as G, window_parts as WP
from nd287_app.settings import DEFAULTS

G.fit_to_screen = lambda dlg, w, h, margin=60: (dlg.resize(w, min(h, 612)), (w, h))[1]      # 書き出し用の仮の画面は 800×600
WP.fit_size = lambda dlg, w, h, margin=40: (dlg.resize(w, min(h, 612)), (w, h))[1]
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "模擬_画面"
ONLY = sys.argv[2:]
OUT.mkdir(parents=True, exist_ok=True)
lines = []
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
G.apply_font(app, 7)
G.apply_theme(app, "ネイビー・コーポレート")


def say(s):
    lines.append(str(s)); print(s)


def pump(n=6):
    for _ in range(n):
        app.processEvents(); QtCore.QThread.msleep(20)


def st():
    d = copy.deepcopy(DEFAULTS)
    d.update(focas_auto_find=False, save_root=str(_tmp / "save"), bs_save_root="", webapp_sync_enabled=False, ui_font_pt=7)
    return d


def snap(name, make, after=None):
    if ONLY and not any(o in name for o in ONLY):
        return
    try:
        d = make()
    except Exception as e:                                   # 1枚の失敗で全部を止めない
        say(f"{name}: 開けませんでした {type(e).__name__}: {e}"); return
    d.show(); pump()
    if after:
        after(d); pump()
    f = OUT / f"{name}.png"
    d.grab().save(str(f))
    bars = [sa for sa in d.findChildren(QtWidgets.QScrollArea) if sa.verticalScrollBar().isVisible()]
    hb = [sa for sa in d.findChildren(QtWidgets.QScrollArea) if sa.horizontalScrollBar().isVisible()]
    say(f"{name}: {d.width()}x{d.height()} 縦の動かし棒 {len(bars)}か所 横 {len(hb)}か所 (最低 {d.minimumSizeHint().width()}x{d.minimumSizeHint().height()})")
    d.close(); d.deleteLater()
    app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)


def tab(i):
    return lambda d: d.tabs.setCurrentIndex(i)


snap("01_設定_表示・通信", lambda: G.SettingsDialog(None, st()))
snap("01_設定_保存先・一覧", lambda: G.SettingsDialog(None, st()), tab(1))
snap("01_設定_自動測定のボット", lambda: G.SettingsDialog(None, st()), tab(2))
snap("01_設定_電源のボット", lambda: G.SettingsDialog(None, st()), tab(3))
def step(i):
    return lambda d: d.steps.setCurrentRow(i)


snap("15_FOCAS_機械の状態", lambda: G.FocasDialog(None, st()))
snap("15_FOCAS_控えを取る", lambda: G.FocasDialog(None, st()), step(1))
snap("15_FOCAS_自己診断", lambda: G.FocasDialog(None, st()), step(3))
import shutil, time as _t


def main_win(bs_root=""):
    d = st(); d["bs_save_root"] = bs_root
    w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, d)
    w.flow_timer.stop(); w.resize(1280, 672); w.show(); pump(); return w


def past(root, model="RW", machine=""):
    w = main_win(str(root))
    w.e_model.setText(model); w.e_machine.setText(machine)
    dlg = G.PastDataDialog(w)
    _t.sleep(1.0); pump(20)
    dlg._keep = w
    return dlg


_fx = ROOT / "tests" / "fixtures"
_bs = _tmp / "bs"; (_bs / "RW").mkdir(parents=True, exist_ok=True); shutil.copy(_fx / "260976K.bs", _bs / "RW" / "260976K.bs")
(_bs / "TWA").mkdir(exist_ok=True); shutil.copy(_fx / "261166ITY.ks", _bs / "TWA" / "261166ITY.ks")
snap("20_過去データ_1件", lambda: past(_bs, "RW"))
snap("20_過去データ_空", lambda: past(_tmp / "none_here", "RW"))
def stepw(i):
    return lambda d: d.steps.setCurrentRow(i)


snap("29_機械へ書く_控え", lambda: G.FocasWriteDialog(None, st(), lambda *a, **k: None, subtitle="RT-283,F 傾斜"))
snap("29_機械へ書く_確認と書く", lambda: G.FocasWriteDialog(None, st(), lambda *a, **k: None, subtitle="RT-283,F 傾斜"), stepw(1))
snap("29_機械へ書く_結果", lambda: G.FocasWriteDialog(None, st(), lambda *a, **k: None), stepw(2))
snap("24_元に戻す_確認", lambda: G.FocasWriteDialog(None, st(), None, undo_only=True), stepw(1))
snap("30_プログラムを機械へ送る", lambda: G.FocasProgramSendDialog(None, st(), __import__("nd287_app.fanuc", fromlist=["x"]).nc_bytes("%\nO1234 (TEST)\nG04 X1.\nM30\n%\n"), None, machine="18号機"))


def menu_shot():
    if ONLY and not any(o in "00_その他メニュー" for o in ONLY):
        return
    w = main_win()
    m = w.b_tools.menu()
    m.popup(QtCore.QPoint(50, 50)); pump(10)
    m.grab().save(str(OUT / "00_その他メニュー.png"))
    say(f"00_その他メニュー: {m.width()}x{m.height()}")
    m.hide(); w.close()


menu_shot()
(OUT / "結果.txt").write_text("\n".join(lines), encoding="utf-8")
os._exit(0)
