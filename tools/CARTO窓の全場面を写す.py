# -*- coding: utf-8 -*-
"""CARTO通しの窓（新しい見た目。2026-12-21 設計「窓の見た目の設計し直し」3章・7-1）を本物のアプリで開き、1280×672・字7pt で全場面を写す。
偽の機械・偽のCARTOだけ。会社PC・機械には触らない。使い方: QT_QPA_PLATFORM=offscreen python tools/CARTO窓の全場面を写す.py 出力フォルダ"""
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
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "模擬_画面"
OUT.mkdir(parents=True, exist_ok=True)
lines = []


def say(s):
    lines.append(str(s)); print(s)


app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
G.apply_font(app, 7)
G.apply_theme(app, "ネイビー・コーポレート")


def pump(n=6):
    for _ in range(n):
        app.processEvents(); QtCore.QThread.msleep(20)


def shot(widget, name):
    pump()
    f = OUT / f"{name}.png"
    widget.grab().save(str(f))
    say(f"{f.name}: {widget.width()}x{widget.height()}")


def make_main():
    st = copy.deepcopy(DEFAULTS)
    st.update(focas_auto_find=False, save_root=str(_tmp / "save"), bs_save_root="", webapp_sync_enabled=False, ui_font_pt=7,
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



def fits(d, name):
    ok = d.width() <= 1280 and d.height() <= 672
    say(f"{name}: 窓 {d.width()}x{d.height()} {'画面に入る' if ok else '★画面からはみ出す'}")
    return ok


def backdrop_with_mini(mini, name):
    """CARTOの画面（見本の灰色）の右下に小さい画面を重ねた絵。"""
    from PySide6 import QtGui
    pump()
    img = QtGui.QImage(1280, 672, QtGui.QImage.Format_RGB32)
    img.fill(QtGui.QColor("#d5dae3"))
    p = QtGui.QPainter(img)
    p.setPen(QtGui.QColor("#8a97a8")); f = p.font(); f.setPointSize(24); f.setBold(True); p.setFont(f)
    p.drawText(QtCore.QRect(0, 0, 1280, 640), QtCore.Qt.AlignCenter, "CARTO の画面（アプリが動かしています）")
    p.drawPixmap(1280 - mini.width() - 8, 672 - mini.height() - 8, mini.grab())
    p.end()
    img.save(str(OUT / f"{name}.png"))
    say(f"{name}.png: 小さい画面 {mini.width()}x{mini.height()}（右下）")


w = make_main()
w.show_carto_run()
d = w._carto_run
d.set_axis("Z")
d.c_loop.setCurrentText("セミクロ")
d.setObjectName("cartoRun")
d.show(); pump()
shot(d, "1a_開いた直後"); fits(d, "1a")
d.fold.set_open(True); pump(); shot(d, "1b_折りたたみを開いた"); fits(d, "1b")
d.fold.set_open(False); pump()

world = World(first=-40.0, points=(35, 11, 35))
wire(d, world, "x")
def real_like_run(work, hands_off=False):
    """本物の _run と同じ見た目の状態（測っている間: 赤い帯・欄を押せない・中止だけ押せる・札が緑）を作ってから同じ糸で回す。"""
    d._stop.clear(); d._busy(True); d.lbl_hands_off.setVisible(bool(hands_off)); d.link.emit(d._chip_text("つながっています"), "ok")
    try:
        work()
    except Exception as e:
        d.said.emit(f"止まりました: {e}"); d.failed.emit(str(e))
        raise
    finally:
        d.link.emit(d._chip_text(""), "none"); d.done.emit()
d._run = real_like_run
d.said.disconnect()                       # wire() の写真撮りは使わない（このスクリプトで場面を決める）
d.said.connect(d.log.appendPlainText); d.said.connect(d._show_if_start); d.said.connect(d._say_boundary)
shots = {}
def on_stage(key, ev, n, tot):
    if key == "wheel" and ev == "points" and n >= 34 and "1c" not in shots:
        shots["1c"] = 1
        shot(d, "1c_測定中_ホイール34点"); fits(d, "1c")
        mini = d._mini_panel(); d._push_mini(); mini.set_hands_off(True); backdrop_with_mini(mini, "6b_右下の小さい画面_測定中")
    if key == "align" and ev == "now" and "align" not in shots:
        shots["align"] = 1; shot(d, "1c2_開始角へ動かし中")
d.stage.connect(on_stage)
def on_said(t):
    if "ウォーム: 保存しました" in t and "worm" not in shots:
        shots["worm"] = 1; shot(d, "1c3_ウォーム保存")
d.said.connect(on_said)
err = run_start(d, world)
shot(d, "1e_全部済")
say(f"通し: {'エラー ' + str(err) if err else '最後まで通りました'} 保存 {len(world.saved)}/{len(d.titles())}")
d.close()

# 失敗して止まった: ウォームで2回続けて失敗（自動の1回でも直らない）
w2 = make_main(); w2.show_carto_run(); d = w2._carto_run; d.set_axis("Z"); d.c_loop.setCurrentText("セミクロ"); d.show(); pump()
world = World(first=-40.0, points=(35, 11, 35))
world.fail_if = lambda x: (x.sent_log.count("measure") == 1 and x.section == 1) or (x.sent_log.count("measure") == 2 and x.section == 0)
wire(d, world, "y")
d.said.disconnect()
d.said.connect(d.log.appendPlainText); d.said.connect(d._show_if_start); d.said.connect(d._say_boundary)
# 試験用の _run は同じ糸で動かすので、止まった時の通知（_run の中の except）を同じように出す
def run_with_fail(work, hands_off=False):
    d._stop.clear(); d._busy(True); d.lbl_hands_off.setVisible(bool(hands_off)); d.link.emit(d._chip_text("つながっています"), "ok")
    try:
        work()
    except Exception as e:
        d.said.emit(f"止まりました: {e}"); d.failed.emit(str(e))
    finally:
        d.link.emit(d._chip_text(""), "none"); d.done.emit()
d._run = run_with_fail
err = run_start(d, world)
say(f"失敗の場面: 保存 {world.saved}")
shot(d, "1d_失敗して止まった"); fits(d, "1d")
d.close(); w.close(); w2.close(); pump()
(OUT / "結果.txt").write_text("\n".join(lines), encoding="utf-8")
os._exit(0)
