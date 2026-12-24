# -*- coding: utf-8 -*-
"""主画面（初期画面。2026-12-21 設計 7-2: 左=入れる所・中=グラフ(ホイール7:ウォーム3 の横並び。2026-12-22)・右=結果）を本物のアプリで開き、1280×672・字7pt で写す。
偽の機械・偽のCARTOだけ。会社PC・機械には触らない。使い方: QT_QPA_PLATFORM=offscreen python tools/初期画面を写す.py 出力フォルダ"""
import copy, os, sys, tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets, QtCore
from nd287_app import settings as S, nd287
_tmp = Path(tempfile.mkdtemp())
S.settings_path = lambda: _tmp / "settings.json"
nd287.time.sleep = lambda s: None
from nd287_app import gui as G, easy_mode, easy_flow, carto_app, carto_dialog as D, carto_flow as F
from nd287_app.settings import DEFAULTS
from tests.test_carto_whole import World, FakeClient, FakeCap, patch_time, wrap

D.fit_size = lambda dlg, w, h, margin=40: (dlg.resize(w, min(h, 612)), (w, h))[1]      # 書き出し用の仮の画面は 800×600 なので、会社PCの使える所 1280×672 のつもりで大きさを決める
SIZE = tuple(int(v) for v in os.environ.get('SHOT_SIZE', '1280x672').split('x'))      # 広い画面でも写す時は SHOT_SIZE=1920x1040
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "模擬_画面"
OUT.mkdir(parents=True, exist_ok=True)
lines = []


def say(s):
    lines.append(str(s)); print(s)


app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
FPT = int(os.environ.get("FPT", "7"))      # 字の大きさ(pt)。12 なら FPT=12
G.apply_font(app, FPT)
G.apply_theme(app, "ネイビー・コーポレート")


def pump(n=6):
    for _ in range(n):
        app.processEvents(); QtCore.QThread.msleep(20)


def settle(widget):
    """実際の画面は700msごとの時計で点検の札・点滅が更新される。写す道具は待たないので、その分をここで1回進める。"""
    try:
        pre = getattr(getattr(widget, "better", None), "pre", None)
        if pre is not None:
            pre.tick()
        widget._blink_tick()
    except Exception:
        pass
    pump(3)


def shot(widget, name):
    pump()
    settle(widget)
    if hasattr(widget, '_refresh_flow'):
        widget._flow_key = None; widget._refresh_flow(); pump()
    f = OUT / f"{name}.png"
    widget.grab().save(str(f))
    say(f"{f.name}: {widget.width()}x{widget.height()}")


def make_main():
    st = copy.deepcopy(DEFAULTS)
    st.update(focas_auto_find=False, save_root=str(_tmp / "save"), bs_save_root="", webapp_sync_enabled=False, ui_font_pt=FPT,
              carto_jog_wait=300.0)
    w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
    w.flow_timer.stop()
    w.resize(1280, 672)
    w.show(); pump()
    w.e_model.setText("RT-283,F"); w.e_machine.setText("117073")
    w.easy_cond_mode("division", True)
    for k, v in (("wstart", -40), ("wend", 130), ("wheel", 5), ("blocks", 5), ("repeats", 7)):
        w.easy_cond_set(k, v)
    return w


def wire(d, world, tag):
    """窓を偽の機械・偽のCARTOにつなぐ（試験と同じ）。送る所は偽の送り。"""
    d._run = lambda work, hands_off=False: work()
    d._confirm = lambda text: True
    d._connect = lambda: FakeClient(world)
    d._capture = lambda settle: FakeCap(world)
    d._export_work = lambda: None
    world.all_points = world.points
    world.sent_log = []

    def fake_send(client, data, nums, number):
        kind = "zero" if b"RETURN ZERO" in data else "measure"
        if kind == "measure" and "measure" in world.sent_log:       # 送り直し: 残りの段だけの時間割
            k = d.c_from.currentIndex()
            world.points = tuple(world.all_points[i] for i, _ in d.kinds() if i >= k and (d.only is None or i in d.only))
            world.first = d.chosen()[0][0].first
            world.section, world.state = -1, ""
        world.sent[number] = data
        world.sent_log.append(kind)
        return True, "ok"
    d._send_data = fake_send
    d.x_launch.setChecked(True)

    def watch(client, say_):
        wt = F.MachineWatch(client, clock=world.clk.monotonic, sleep=world.clk.sleep, say=say_)
        wt.axis = "Z"
        return wt
    d._watch = watch
    d._xr20_to_zero = lambda cap, say_: setattr(world, "counter", world.counter if abs(wrap(world.counter - world.base0)) < 1 else world.base0)
    KEY = [("0° でリファレンス", "リファレンス"), ("に着きました（読み取り）", "開始角に着いた"), ("寄せました", "XR20を寄せた"),
           ("CARTO が測定待ちになりました", "測定待ち"), ("ホイール: 保存しました", "ホイール保存"), ("ウォーム: 保存しました", "ウォーム保存"),
           ("再現性: 保存しました", "再現性保存"), ("書き出して取り込みます", "全部保存"),
           ("自動で1回測り直します", "自動で測り直し"), ("まだ失敗しました", "2回目も失敗"), ("規格から外れた段だけ測り直します", "規格外だけ測り直し"),
           ("すでに1回測り直しました", "規格外2回目は断る")]
    seen = set()

    def on_said(t):
        for key, name in KEY:
            if key in t and name not in seen:
                seen.add(name)
                shot(d, f"{tag}_{len(seen) + 2}_{name}")
    d.said.connect(on_said)


def run_start(d, world):
    restore = patch_time(world.clk)
    cwd = os.getcwd(); os.chdir(tempfile.mkdtemp())
    try:
        with mock.patch.object(carto_app, "open_explore", lambda **k: None), mock.patch.object(carto_app, "open_capture", lambda **k: None), \
                mock.patch.object(carto_app, "close_all", lambda **k: None):
            try:
                d.start(); return None
            except Exception as e:
                return e
    finally:
        restore(); os.chdir(cwd)




from nd287_app import gui as GG
fx = ROOT / "tests" / "fixtures"
w = make_main_plain = None


def plain_main():
    st = copy.deepcopy(DEFAULTS)
    st.update(focas_auto_find=False, save_root=str(_tmp / "save"), bs_save_root="", webapp_sync_enabled=False, ui_font_pt=FPT)
    win = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
    win.flow_timer.stop()
    win.statusBar().setSizeGripEnabled(False)          # 最大にしない写真用の窓だけに出る右下の白い四角（最大の窓には出ない）
    win.fit_before_show()
    win.resize(*SIZE)
    win.show(); pump(10)
    return win


win = plain_main()
win._refresh_verdict(); pump()
shot(win, "7b_始める前")
cg = win.cond_group
say(f"  測定条件の必要幅 {cg.sizeHint().width()} 最低 {cg.minimumSizeHint().width()} 見える幅 {win.cond_scroll.viewport().width()}")
for n in ("wheel_group","worm_group","repeat_group","order_group","eval_group","worm_eval_col","box_ranges"):
    g=getattr(win,n); say(f"    {n}: 最低幅 {g.minimumSizeHint().width()} 高さ {g.sizeHint().height()} 見える={g.isVisibleTo(win)}")
say(f"    mode_combo {win.mode_combo.sizeHint().width()} comment {win.e_comment.minimumSizeHint().width()} e_worm {win.e_worm.sizeHint().width()} e_range {win.e_range.sizeHint().width()} e_start {win.e_start.sizeHint().width()}"); say(f"始める前: 窓 {win.width()}x{win.height()} 最低 {win.minimumSizeHint().width()}x{win.minimumSizeHint().height()}")
for name in ("side_col", "cond_scroll", "plots_widget", "right_scroll"):
    wd = getattr(win, name); say(f"  {name}: {wd.width()}x{wd.height()}")
win.e_model.setText("RW-250R"); win.e_machine.setText("260976K")
win.load_bs_file(str(fx / "260976K_fragment.bs")); pump(10)
win._flow_measured = True
win.b_save.setEnabled(True)
win._refresh_verdict(); pump()
shot(win, "7a_測り終わり"); say(f"測り終わり: 窓 {win.width()}x{win.height()}")
for name in ("side_col", "cond_scroll", "plots_widget", "right_scroll"):
    wd = getattr(win, name); say(f"  {name}: {wd.width()}x{wd.height()}")
say(f"  測定条件の縦スクロール: 必要 {win.cond_group.sizeHint().height()} / 見える {win.cond_scroll.viewport().height()}")
# 傾斜
win.close()
win = plain_main()
win.e_model.setText("RT-283,F"); win.e_machine.setText("117073")
win.easy_cond_mode("division", True)
for k, v in (("wstart", -40), ("wend", 130), ("wheel", 5), ("blocks", 5), ("repeats", 7)):
    win.easy_cond_set(k, v)
pump(10)
shot(win, "7c_傾斜の条件_始める前")
say(f"傾斜: 測定条件 必要 {win.cond_group.sizeHint().width()}x{win.cond_group.sizeHint().height()} 見える {win.cond_scroll.viewport().width()}x{win.cond_scroll.viewport().height()} 横バー={win.cond_scroll.horizontalScrollBar().isVisible()}")
win.load_ks_file(str(fx / "261166ITY.ks")); pump(10)
win._flow_measured = True; win.b_save.setEnabled(True); win._refresh_verdict(); pump()
if os.environ.get("DUMP_AX"):
    pi = win.plot_wheel.getPlotItem()
    print("AX", {k: pi.axes[k]["item"].isVisible() for k in pi.axes}, pi.vb.border, win.plot_wheel.width(), pi.vb.geometry())
if os.environ.get("DUMP_WORM"):
    print("WORM", win.worm_leg.geometry(), win.plot_worm.geometry(), win.legend_worm.geometry(), win.worm_leg.objectName(), win.worm_leg.maximumWidth(), win.plots_grid.columnMinimumWidth(1), win.plots_grid.cellRect(0,1), win.plots_grid.cellRect(1,1))
shot(win, "7d_傾斜_測り終わり")
win.right_scroll.verticalScrollBar().setValue(win.right_scroll.verticalScrollBar().maximum()); pump(5)
shot(win, "7d2_傾斜_測り終わり_右の列を下まで")
win.right_scroll.verticalScrollBar().setValue(0); pump(3)
from PySide6 import QtWidgets as _QW
say("  central min %s; " % win.centralWidget().minimumSizeHint() + "; ".join(f"{c.objectName() or type(c).__name__}={c.minimumSizeHint().width()}" for c in win.centralWidget().findChildren(_QW.QWidget) if c.parent() is win.centralWidget() or c.parent() is win.centralWidget().findChild(_QW.QSplitter)))
say(f"傾斜 測り終わり: 窓 {win.width()}x{win.height()} 最低 {win.minimumSizeHint().width()}x{win.minimumSizeHint().height()} 左の列 {win.side_col.width()} 右の列 {win.right_scroll.width()} 右の最低 {win.right_scroll.minimumSizeHint().width()} 縦の動かし棒(測定条件)={win.cond_scroll.verticalScrollBar().isVisible()}")
# 回転分割+再現（グラフ3枚: 上の段=ホイール7:ウォーム3、下の段=再現。2026-12-22）
win.close()
win = plain_main()
win.mode_combo.setCurrentText("回転分割+再現")
win.e_model.setText("RTT-457,WB"); win.e_machine.setText("266493CRY"); win.e_operator.setText("shimizu"); win.e_temp.setText("23.5")
win.e_wheel.setValue(10); win.e_worm.setValue(0.002); win.e_range.setValue(0.02)
win.e_blocks.setValue(4); win.e_repeats.setValue(7)
win.start()
_n = 0
while not win.seq.done() and _n < 5000:
    win.take_manual(); _n += 1
pump(10)
win._flow_measured = True; win.b_save.setEnabled(True); win._refresh_verdict(); pump()
shot(win, "7e_回転分割と再現_測り終わり")
if os.environ.get("DUMP_RIGHT"):
    L = win.right_col.layout()
    print("RIGHT", L.spacing(), L.contentsMargins().left(), [(type(L.itemAt(i).widget()).__name__, L.itemAt(i).widget().objectName() if L.itemAt(i).widget() else None, (L.itemAt(i).widget().text()[:12] if hasattr(L.itemAt(i).widget(),'text') else '')) for i in range(L.count()) if L.itemAt(i).widget()])
    pl = win.plots_widget.layout(); print("PLOTS", pl.spacing(), win.plots_grid.horizontalSpacing(), win.worm_leg.geometry(), win.plot_worm.geometry(), win.plots_widget.parentWidget().objectName(), type(win.plots_widget.parentWidget()).__name__)
if os.environ.get("DUMP_SPEC"):
    sp = win.table_spec
    print("SPEC", sp.rowCount(), sp.columnCount(), [(sp.item(r,0).text() if sp.item(r,0) else None, sp.columnSpan(r,0)) for r in range(sp.rowCount())], [sp.columnWidth(c) for c in range(3)], sp.width())
if os.environ.get("DUMP_FILL"):
    def _df(w, d=0):
        if d > 5: return
        for c in w.children():
            if isinstance(c, QtWidgets.QWidget) and c.isVisibleTo(win):
                g = c.geometry()
                if c.autoFillBackground() or isinstance(c, (QtWidgets.QScrollArea, QtWidgets.QFrame)) and not isinstance(c,(QtWidgets.QLabel,QtWidgets.QAbstractScrollArea)) or isinstance(c,QtWidgets.QScrollArea):
                    print("FILL "+"  "*d + f"{type(c).__name__} #{c.objectName()} {g.x()},{g.y()} {g.width()}x{g.height()} af={c.autoFillBackground()}")
                _df(c, d+1)
    _df(win)
if os.environ.get("DUMP_TREE"):
    def _dump(w, d=0):
        if d > 6: return
        for c in w.children():
            if isinstance(c, QtWidgets.QWidget) and c.isVisibleTo(win):
                g = c.geometry()
                print("  "*d + f"{type(c).__name__} #{c.objectName()} {g.x()},{g.y()} {g.width()}x{g.height()}")
                _dump(c, d+1)
    _dump(win)
win.right_scroll.verticalScrollBar().setValue(win.right_scroll.verticalScrollBar().maximum()); pump(5)
shot(win, "7e2_回転分割と再現_右の列を下まで")
win.right_scroll.verticalScrollBar().setValue(0); pump(3)
for name in ("side_col", "cond_scroll", "plots_widget", "right_scroll", "plot_wheel", "plot_worm", "rep_box"):
    wd = getattr(win, name); say(f"  {name}: {wd.width()}x{wd.height()}")
say(f"  測定条件の縦スクロール: 必要 {win.cond_group.sizeHint().height()} / 見える {win.cond_scroll.viewport().height()}")
# 傾斜分割+再現・傾斜再現性（字が大きい時の左の列が縦に入りきる事を、写真と数字で確かめる）
for _mode in ("傾斜分割+再現", "傾斜再現性"):
    win.close()
    win = plain_main()
    win.e_model.setText("RT-283,F"); win.e_machine.setText("117073"); win.e_operator.setText("shimizu"); win.e_temp.setText("23.5")
    win.mode_combo.setCurrentText(_mode); pump(10)
    shot(win, "7h_" + _mode.replace("+", "と") + "_始める前")
    say(f"  {_mode}: 左の列 {win.side_col.width()} 測定条件 必要{win.cond_group.sizeHint().height()}/見える{win.cond_scroll.viewport().height()} 縦の動かし棒={win.cond_scroll.verticalScrollBar().isVisible()}")
win.close()
from nd287_app import main_big_b as _MB
for _mode in ("回転分割", "傾斜分割+再現", "回転再現性", "傾斜再現性", "回転分割+再現", "傾斜分割"):
    win = plain_main()
    win.e_model.setText("RT-283,F"); win.e_machine.setText("117073"); win.e_operator.setText("shimizu"); win.e_temp.setText("23.5")
    win.mode_combo.setCurrentText(_mode); pump(10)
    shot(win, "10a_" + _mode.replace("+", "と") + "_始める前")
    _MB.open_panel(win); pump(10)
    shot(win, "10b_" + _mode.replace("+", "と") + "_板を開いた所")
    _pn = win._b_panel
    say(f"  板 {_mode}: 位置 {_pn.geometry().x()},{_pn.geometry().y()} 大きさ {_pn.width()}x{_pn.height()} 窓の中央 {win.centralWidget().width()}x{win.centralWidget().height()} 左の列 {win.side_col.width()} 左に動かし棒=" + str(any(s_.isVisible() for s_ in win.side_col.findChildren(_QW.QScrollBar))))
    win.close()
win = plain_main()
win.e_model.setText("RT-283,F"); win.e_machine.setText("117073"); win.e_operator.setText("shimizu"); win.e_temp.setText("23.5")
win.mode_combo.setCurrentText("傾斜分割+再現"); pump(10)
win._reg_snap = dict(win.easy_cond_get()); win.e_range.setValue(4.0); win.e_start.setValue(0.5); pump(10)
shot(win, "10c_傾斜分割と再現_登録と違う値")
_MB.open_panel(win); pump(10)
shot(win, "10d_傾斜分割と再現_板を開いた所_登録と違う値あり")
win.close()
win = plain_main()
win.mode_combo.setCurrentText("回転再現性"); pump(10)
shot(win, "7f_再現性だけ_始める前")
say(f"  再現性だけ: plot_wheel {win.plot_wheel.width()} / plots_widget {win.plots_widget.width()} / side_col {win.side_col.width()}")
# 再現性だけ・測り終わり（横=測った順 1〜28、CW ○・CCW ×。2026-12-23 今までのソフトと同じ表示）と、成績表（印刷）の絵
def report_png(w, name):
    from PySide6 import QtGui, QtCore
    doc = w.build_report_document()
    sz = doc.pageSize() if doc.pageSize().width() > 0 else doc.size()
    img = QtGui.QImage(int(sz.width() * 1.5), int(sz.height() * 1.5), QtGui.QImage.Format_RGB32)
    img.fill(QtCore.Qt.white)
    p = QtGui.QPainter(img); p.scale(1.5, 1.5); doc.drawContents(p, QtCore.QRectF(0, 0, sz.width(), sz.height())); p.end()
    img.save(str(OUT / f"{name}.png")); say(f"{name}.png: {img.width()}x{img.height()} 枚数 {doc.pageCount()}")
win.e_model.setText("RTT-457,WB"); win.e_machine.setText("266492CRY"); win.e_operator.setText("shimizu"); win.e_temp.setText("23.5")
win.e_blocks.setValue(4); win.e_repeats.setValue(7)
win.start()
_n = 0
while not win.seq.done() and _n < 500:
    win.take_manual(); _n += 1
pump(10)
win._refresh_verdict(); pump()
shot(win, "7g_再現性だけ_測り終わり")
say("  再現性の表の列の幅: " + str([win.table_series.columnWidth(c) for c in range(win.table_series.columnCount())]) + f" 表の幅 {win.table_series.width()} 右の列 {win.right_scroll.width()}")
report_png(win, "8a_成績表_再現性")
win.close()
win = plain_main()
win.mode_combo.setCurrentText("回転分割+再現")
win.e_model.setText("RTT-457,WB"); win.e_machine.setText("266493CRY"); win.e_operator.setText("shimizu"); win.e_temp.setText("23.5")
win.e_wheel.setValue(10); win.e_worm.setValue(0.002); win.e_range.setValue(0.02); win.e_blocks.setValue(4); win.e_repeats.setValue(7)
win.start()
_n = 0
while not win.seq.done() and _n < 5000:
    win.take_manual(); _n += 1
pump(10)
report_png(win, "8b_成績表_分割と再現")
# 測定順の番号・「ここだけ測り直す」の窓・機械の動きが合わない時の赤い帯（2026-12-23）
from nd287_app import fanuc as _fanuc
from tests import nc_walk as _walk
win.close()
win = plain_main()
win.e_model.setText("RTT-457,WB"); win.e_machine.setText("266493CRY"); win.e_operator.setText("shimizu"); win.e_temp.setText("23.5")
win.e_wheel.setValue(10); win.e_worm.setValue(0.5); win.e_range.setValue(5)
win.start()
_n = 0
while not win.seq.done() and _n < 5000:
    win.take_manual(); _n += 1
pump(10)
win._flow_measured = True; win.b_save.setEnabled(True); win._refresh_verdict(); pump()
shot(win, "9a_測り終わり_測定順の番号と測り直しの入口")
_dlg = G.PartialRemeasureDialog(win, ["worm_ccw"])
_dlg.show(); pump()
shot(_dlg, "9b_一部の系列だけ測り直す窓")
_dlg.c_ready.setChecked(True); pump()
shot(_dlg, "9c_一部の系列だけ測り直す窓_プログラムを確かめた後")
_dlg.close()
# 測り直しは「ウォーム CCW だけ」。機械は全部を測るプログラムのまま → 赤い帯で止まる
_kw = dict(rotary=True, include_division=True, include_repeat=False, wheel_pitch=10.0, worm_pitch=0.5, worm_range=5.0, worm_start=0.0)
_vals = _walk.positions(_fanuc.generate(_fanuc.FanucConfig(), **_kw))


class _Feed(type(win.dev)):
    q = []

    def poll_received(self):
        out, type(self).q = type(self).q, []
        return out
win.dev.__class__ = _Feed
win.start_partial(["worm_ccw"])
_Feed.q = list(_vals[:4]); win.poll_serial(); pump()
say(f"  赤い帯: 出ている={win.order_box.isVisible()} 文={win.lbl_order_stop.text()}")
shot(win, "9d_機械の動きが合わない時の赤い帯")
win.b_order_abort.click(); pump()
say(f"  やめた後: 前のデータに戻った={bool(win.data and len(win.data['worm_ccw'][0]) == 11)} 表の行={win.table_series.rowCount()}")
(OUT / "結果.txt").write_text("\n".join(lines), encoding="utf-8")
os._exit(0)
