# -*- coding: utf-8 -*-
"""道具の一覧と5つの窓（ピッチエラー補正・機械と直接つなぐ・機械へ直接書く・測定条件の登録）を、
本物のアプリの部品で、会社PCの使える所 1280×672 の画面に、字7・字12で写す（クラウド offscreen）。偽の機械・一時フォルダだけ。
使い方: QT_QPA_PLATFORM="offscreen:configfile=screen.json" python tools/道具の新しい見た目を写す.py 出力フォルダ 字(7 or 12) [名前の一部 …]
screen.json = {"screens":[{"name":"s","x":0,"y":0,"width":1280,"height":672,"logicalDpi":96,"logicalBaseDpi":96,"dpr":1}]}"""
import copy, os, sys, tempfile, time as _t
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets, QtCore
from nd287_app import settings as S, nd287
_tmp = Path(tempfile.mkdtemp())
S.settings_path = lambda: _tmp / "settings.json"
nd287.time.sleep = lambda s: None
from nd287_app import gui as G, window_parts as WP
from nd287_app.settings import DEFAULTS

OUT = Path(sys.argv[1]); PT = int(sys.argv[2]) if len(sys.argv) > 2 else 12
ONLY = sys.argv[3:]
OUT.mkdir(parents=True, exist_ok=True)
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
G.apply_font(app, PT)
G.apply_theme(app, "ネイビー・コーポレート")
WP.install_rules(app)
lines = []


def say(s):
    lines.append(str(s)); print(s)


def pump(n=8):
    for _ in range(n):
        app.processEvents(); QtCore.QThread.msleep(20)


def st():
    d = copy.deepcopy(DEFAULTS)
    d.update(focas_auto_find=False, save_root=str(_tmp / "save"), bs_save_root="", webapp_sync_enabled=False, ui_font_pt=PT)
    return d


def main_win():
    w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, st())
    w.flow_timer.stop(); w.resize(1280, 672); w.show(); pump()
    try:
        w.load_bs_file(str(ROOT / "tests" / "fixtures" / "260976K.bs")); pump(10)
    except Exception as e:
        say(f"データ読み込み: {e}")
    return w


def check(name, d, host=None):
    """切れ・はみ出し・覆われ・重なりを調べる: 窓が画面内／子の部品が窓の外に出ていない／最小の大きさが今の大きさ以内。"""
    bad = []
    scr = QtCore.QRect(0, 0, 1280, 672)
    gr = d.frameGeometry()
    if not scr.contains(gr):
        bad.append(f"窓が画面(1280×672)からはみ出す {gr.x()},{gr.y()} {gr.width()}×{gr.height()}")
    ms = d.minimumSizeHint()
    if ms.width() > d.width() + 1 or ms.height() > d.height() + 1:
        bad.append(f"最低の大きさ {ms.width()}×{ms.height()} が今 {d.width()}×{d.height()} より大きい")
    for wd in d.findChildren(QtWidgets.QWidget):
        if not wd.isVisibleTo(d) or isinstance(wd, (QtWidgets.QScrollBar, QtWidgets.QHeaderView)):
            continue
        r = QtCore.QRect(wd.mapTo(d, QtCore.QPoint(0, 0)), wd.size())
        if r.right() > d.width() + 1 or r.bottom() > d.height() + 1:
            if wd.parentWidget() is not None and type(wd.parentWidget()).__name__ in ("QWidget", "QStackedWidget"):
                continue
            bad.append(f"{type(wd).__name__}({wd.objectName() or (getattr(wd, 'text', lambda: '')() or '')[:14]}) が窓の外 {r.x()},{r.y()} {r.width()}×{r.height()}")
    # 文字が切れていないか（ラベル・ボタン）
    for wd in d.findChildren(QtWidgets.QLabel) + d.findChildren(QtWidgets.QPushButton):
        if not wd.isVisibleTo(d) or not hasattr(wd, "text"):
            continue
        t = wd.text()
        if not t or isinstance(wd, QtWidgets.QLabel) and (wd.wordWrap() or wd.pixmap() is not None):
            continue
        need = wd.fontMetrics().horizontalAdvance(t.replace("\n", ""))
        if isinstance(wd, QtWidgets.QPushButton):
            need += 16
        if wd.width() + 2 < need * 0.9 and not isinstance(wd, QtWidgets.QLabel):
            bad.append(f"ボタン『{t[:16]}』の幅 {wd.width()} < 字 {need}")
        elif isinstance(wd, QtWidgets.QLabel) and wd.width() + 2 < need * 0.9 and wd.objectName() != "tlHint":
            bad.append(f"ラベル『{t[:16]}』が切れる 幅 {wd.width()} < 字 {need}")
    return bad


def snap(name, make, after=None):
    if ONLY and not any(o in name for o in ONLY):
        return
    try:
        d = make()
    except Exception as e:
        import traceback; traceback.print_exc()
        say(f"{name}: 開けませんでした {type(e).__name__}: {e}"); return
    d.show(); pump()
    if after:
        after(d); pump()
    d.grab().save(str(OUT / f"{name}.png"))
    bars = [sa.objectName() or type(sa).__name__ for sa in d.findChildren(QtWidgets.QAbstractScrollArea)
            if sa.isVisibleTo(d) and (sa.verticalScrollBar().isVisible() or sa.horizontalScrollBar().isVisible())]
    bad = check(name, d)
    say(f"{name}: {d.width()}x{d.height()} 動かし棒 {bars} / 不具合 {len(bad)}件")
    for b in bad:
        say(f"    ! {b}")
    d.close(); d.deleteLater()
    app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)


# 1 道具の一覧
if not ONLY or any(o in "1_道具の一覧" for o in ONLY):
    w = main_win()
    w.b_tools.click(); pump(10)
    p = w.b_tools._panel
    p.grab().save(str(OUT / "1_道具の一覧_板.png"))
    w.grab().save(str(OUT / "1_道具の一覧_主画面.png"))
    # 主画面の上に板が載った姿（板は別の窓なので、2枚を重ねる）
    from PySide6 import QtGui
    base = w.grab(); img = QtGui.QPixmap(base)
    pp = p.mapTo(w, QtCore.QPoint(0, 0)) if False else (p.pos() - w.pos())
    qp = QtGui.QPainter(img); qp.drawPixmap(pp, p.grab()); qp.end()
    img.save(str(OUT / "1_道具の一覧.png"))
    bad = []
    scr = QtCore.QRect(0, 0, 1280, 672)
    if not scr.contains(p.frameGeometry()):
        bad.append(f"板が画面からはみ出す {p.frameGeometry()}")
    for wd in p.findChildren(QtWidgets.QLabel):
        if wd.isVisibleTo(p) and wd.text() and wd.pixmap() is None:
            need = wd.fontMetrics().horizontalAdvance(wd.text())
            if wd.width() + 2 < need:
                bad.append(f"切れる: {wd.text()[:20]} {wd.width()}<{need}")
    names = [it[1] for it in p.items]
    say(f"1_道具の一覧: 板 {p.width()}x{p.height()} 項目 {len(names)}件 {names} / 不具合 {len(bad)}件")
    for b in bad:
        say(f"    ! {b}")
    # さがす
    p.e_find.setText("ピッチ"); pump(4)
    say("   さがす『ピッチ』: " + str([n for w_, n, d in p.items if w_.isVisible()]))
    p.close(); w.close(); pump()

# 2 ピッチエラー補正
def pitch():
    w = main_win(); d = G.PitchCorrectionDialog(w); d._keep = w; return d
snap("2_ピッチエラー補正", pitch)


# 3 機械と直接つなぐ
snap("3_機械と直接つなぐ", lambda: G.FocasDialog(None, st()))
snap("3_機械と直接つなぐ_控えを取る", lambda: G.FocasDialog(None, st()), lambda d: d.steps.setCurrentRow(1))

# 4 機械へ直接書く
snap("4_機械へ直接書く", lambda: G.FocasWriteDialog(None, st(), lambda *a, **k: None, subtitle="RT-283,F 傾斜"))
snap("4_機械へ直接書く_確認と書く", lambda: G.FocasWriteDialog(None, st(), lambda *a, **k: None, subtitle="RT-283,F 傾斜"), lambda d: d.steps.setCurrentRow(1))


# 5 測定条件の登録
def kind(model="RBS-250"):
    from nd287_app import kind_conditions_ui as K
    import shutil, openpyxl
    td = _tmp / "k"; td.mkdir(exist_ok=True)
    xl = td / "kind.xlsx"; shutil.copy(ROOT / "マスタ" / "測定条件_種類別.xlsx", xl)
    s_ = st(); s_["kind_conditions_xlsx"] = str(xl)
    return K.KindConditionDialog(None, s_, model)
snap("5_測定条件の登録", kind)
snap("5_測定条件の登録_傾斜", lambda: kind("RT-283,F"), lambda d: d.tabs.setCurrentIndex(1))
(OUT / "結果.txt").write_text("\n".join(lines), encoding="utf-8")
