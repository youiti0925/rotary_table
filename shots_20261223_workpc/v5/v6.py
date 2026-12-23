import copy, os, sys, tempfile, io
from pathlib import Path
ROOT = Path(r"C:\Users\AA4344\Documents\nd287_install_work_20261222\repo"); sys.path.insert(0, str(ROOT))
os.environ["QT_QPA_PLATFORM"]="offscreen"; os.environ["QT_QPA_FONTDIR"]=r"C:\Windows\Fonts"; os.environ["QT_FONT_DPI"]="144"
sys.stdout=io.TextIOWrapper(sys.stdout.buffer,encoding="utf-8",line_buffering=True)
from PySide6 import QtWidgets, QtCore, QtGui
from nd287_app import settings as S, nd287
_tmp = Path(tempfile.mkdtemp()); S.settings_path = lambda: _tmp / "settings.json"
nd287.time.sleep = lambda s: None
from nd287_app import gui as G
from nd287_app.settings import DEFAULTS
D = Path(r"C:\Users\AA4344\Documents\nd287_install_work_20261222\shots_20261223"); OUT=D/"v5"; DATA=D/"v4data"
app = QtWidgets.QApplication([]); G.apply_font(app, 7); G.apply_theme(app, "ネイビー・コーポレート")
def pump(n=10):
    for _ in range(n): app.processEvents(); QtCore.QThread.msleep(25)
st = copy.deepcopy(DEFAULTS)
st.update(focas_auto_find=False, save_root=str(_tmp/"save"), bs_save_root="", webapp_sync_enabled=False, ui_font_pt=7)
def newwin():
    w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, st); w.flow_timer.stop()
    w.statusBar().setSizeGripEnabled(False); w.fit_before_show(); w.resize(1280,672); w.show(); pump(); return w
w = newwin()
def settle():
    pump(); w._refresh_verdict(); w._fit_side_width(); pump()
def g(x):
    p=x.mapTo(w,QtCore.QPoint(0,0)); return f"y{p.y()} 高{x.height()} 下{p.y()+x.height()}"
def info(tag):
    sc=w.cond_scroll; vb=sc.verticalScrollBar(); hb=sc.horizontalScrollBar()
    print(f"[{tag}] 窓{w.width()}x{w.height()} mode={w.mode_combo.currentText()} side_col幅{w.side_col.width()} cond_group.sizeHint高{w.cond_group.sizeHint().height()} cond_scroll.viewport高{sc.viewport().height()}x幅{sc.viewport().width()} 縦棒{vb.isVisible()}(最大{vb.maximum()}) 横棒{hb.isVisible()}(最大{hb.maximum()}) _rg_stacked={w._rg_stacked} _cond_narrow={w._cond_narrow}")
    print(f"     info_group {g(w.info_group)} / who {g(w.who_group)} / cond_scroll {g(sc)} / statusBar y{w.statusBar().mapTo(w,QtCore.QPoint(0,0)).y()}")
    for sa in w.findChildren(QtWidgets.QScrollArea):
        if sa.isVisible() and (sa.verticalScrollBar().isVisible() or sa.horizontalScrollBar().isVisible()):
            print(f"     動かし棒: {sa.width()}x{sa.height()} 縦{sa.verticalScrollBar().isVisible()}({sa.verticalScrollBar().maximum()}) 横{sa.horizontalScrollBar().isVisible()}({sa.horizontalScrollBar().maximum()})")
def shot(n, tag):
    settle(); w.grab().save(str(OUT/f"{n}.png")); info(tag)
def load(f): w.load_path(str(DATA/f)); settle()
def fresh(model="RTT-457,WB", mach="266492CRY"):
    global w
    w.close(); w = newwin(); w.e_model.setText(model); w.e_machine.setText(mach); settle()


import time
def wait2(sec=1.0):
    t=time.time()
    while time.time()-t<sec: app.processEvents(); QtCore.QThread.msleep(20)
def kinfo(tag):
    print(f"   {tag}: _cond_tight={w._cond_tight}")
def noneb(tag):
    b=w._kind_btns[""]; bf=QtGui.QFont(b.font()); bf.setBold(True)
    print(f"   [{tag}] 今の値のまま 幅{b.width()} 太字字幅{QtGui.QFontMetrics(bf).horizontalAdvance(b.text())} 通常字幅{b.fontMetrics().horizontalAdvance(b.text())} checked={b.isChecked()} min{b.minimumWidth()} sizeHint{b.sizeHint().width()} visible={b.isVisible()}")
fresh(); w.mode_combo.setCurrentText("傾斜分割+再現"); wait2(); shot("c5b4172_a_傾斜分割+再現_空","a"); kinfo("a")
fresh("RTT-457,WB","266492TY"); load("266492CTY_20261218_傾斜.csv"); wait2(); shot("c5b4172_b_傾斜CTY開いた後","b"); kinfo("b")
print("   登録ボタン:",[ (x.text(),x.isVisible()) for x in w.findChildren(QtWidgets.QPushButton) if "この型式" in x.text()])
fresh(); load("266492CRY.csv"); wait2(); shot("c5b4172_c_回転分割+再現_CRY","c"); kinfo("c")
fresh(); w.mode_combo.setCurrentText("回転分割"); w.refresh_kind_choices(); wait2(); shot("c5b4172_d1_回転分割_種類を選ぶ画面","d1"); kinfo("d1"); noneb("d1")
print("   kinds:",list(w._kind_btns.keys()), "measure_kind=",repr(w.measure_kind))
for k in list(w._kind_btns.keys()):
    if k:
        w._on_kind_button(k); w.refresh_kind_choices(); wait2(0.5); shot(f"c5b4172_d2_種類選択後_{k}","d2 "+k); noneb("d2 "+k); break
w._on_kind_button(""); wait2(0.5); shot("c5b4172_d3_今の値のまま選択","d3"); noneb("d3")
