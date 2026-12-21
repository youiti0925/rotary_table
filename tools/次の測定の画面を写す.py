# -*- coding: utf-8 -*-
"""本物のアプリの画面（1280×672・字7pt＝会社PCの150%の使える範囲）を起動し、偽の機械・偽のCARTOにつないで、
主画面→CARTOの通し窓→条件→「始める」→保存まで画面で流し、段ごとに写真を撮る（2026-12-21 ゆうさん「アプリ開いて？」）。
会社PC・機械には触らない。使い方: QT_QPA_PLATFORM=offscreen python tools/次の測定の画面を写す.py 出力フォルダ"""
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


# A: 主画面 → CARTOの通し窓
w = make_main()
shot(w, "A1_主画面_傾斜の条件")
w.show_carto_run()
d = w._carto_run
d.set_axis("Z")
d.c_loop.setCurrentText("セミクロ")
d.resize(max(d.width(), 1000), min(max(d.height(), 560), 672))
shot(d, "A2_通しの窓_条件")
world = World(first=-40.0, points=(35, 11, 35))
wire(d, world, "A")
err = run_start(d, world)
say(f"A 結果: {'エラー ' + str(err) if err else '最後まで通りました'} 保存 {len(world.saved)}/{len(d.titles())} {world.saved}")
shot(d, "A_終わり")
d.close(); w.close(); pump()

# B: はじめてモード「レニショーで測る」→ 通しの窓
class Poller:
    def __init__(self): self.st = easy_flow.machine_state({"values": {"aut": 1, "run": 3, "emergency": 0, "alarm": 0}}, [], online=True)
    def state(self): return dict(self.st)
    def pause(self): pass
    def resume(self): pass
    def stop(self): pass

w = make_main()
w.kind_by_axis[True] = "セミ・モーター"          # 測り方で「セミクロ」を選んだ状態
e = easy_mode.EasyModeDialog(w, Poller())
e.photo_base = str(_tmp)
e.resize(1000, 640)
e.show(); pump()
e.ctx["axes"] = [("傾斜", "Z")]; e.ctx["unit"] = "18"; e.ctx["meter"] = "carto"
e.flow = "renishaw"
e.history = [easy_flow.INDEX["home"]]
e._enter(easy_flow.INDEX["rn_run"]); pump()
e._refresh(); shot(e, "B1_はじめてモード_通し測定を開く")
e._open_carto_run()
d = w._carto_run
d.resize(max(d.width(), 1000), min(max(d.height(), 560), 672))
shot(d, "B2_はじめてから開いた窓_条件")
say(f"B 条件: 型式={d.e_model.text()} 機番={d.e_machine.text()} 軸={d.e_axis.text()} 範囲={d.s_start.value()}〜{d.s_end.value()} 刻み={d.s_wheel.value()} 箇所={d.s_points.value()} 回={d.s_runs.value()} 末尾={d.current_suffix()} 題名={d.titles()}")
world = World(first=-40.0, points=(35, 11, 35))
wire(d, world, "B")
err = run_start(d, world)
say(f"B 結果: {'エラー ' + str(err) if err else '最後まで通りました'} 保存 {len(world.saved)}/{len(d.titles())}")
shot(d, "B_終わり")
# C: 測定ミス（CARTOが失敗）→ その段だけ自動で1回
w = make_main(); w.kind_by_axis[True] = "セミ・モーター"
w.show_carto_run(); d = w._carto_run; d.set_axis("Z")
d.resize(max(d.width(), 1000), min(max(d.height(), 560), 672))
world = World(first=-40.0, points=(35, 11, 35)); world.fail_state_at_section = 1
wire(d, world, "C")
err = run_start(d, world)
say(f"C 結果(測定ミスを1回自動で測り直し): {'エラー ' + str(err) if err else '最後まで通りました'} 保存 {world.saved}")
shot(d, "C_終わり")
d.close(); w.close(); pump()

# C2: 2回続けて失敗 → 止めて知らせる
w = make_main(); w.kind_by_axis[True] = "セミ・モーター"
w.show_carto_run(); d = w._carto_run; d.set_axis("Z")
d.resize(max(d.width(), 1000), min(max(d.height(), 560), 672))
world = World(first=-40.0, points=(35, 11, 35))
world.fail_if = lambda x: (x.sent_log.count("measure") == 1 and x.section == 1) or (x.sent_log.count("measure") == 2 and x.section == 0)
wire(d, world, "C2")
err = run_start(d, world)
say(f"C2 結果(2回続けて失敗): {'止まった: ' + str(err) if err else '通った'} 保存 {world.saved}")
shot(d, "C2_終わり")
d.close(); w.close(); pump()

# D: 規格から外れた段（ウォーム）だけ1回測り直す
w = make_main(); w.kind_by_axis[True] = "セミ・モーター"
w.show_carto_run(); d = w._carto_run; d.set_axis("Z")
d.resize(max(d.width(), 1000), min(max(d.height(), 560), 672))
world = World(first=-40.0, points=(35, 11, 35))
wire(d, world, "D")
err = run_start(d, world)
d.judge = lambda: {"ウォーム"}
d.ng_hint = True
say(f"D 通し: {'エラー ' + str(err) if err else '最後まで通りました'} 保存 {len(world.saved)}")
d.said.emit("★規格から外れた段: ウォーム。測り直すなら「やり直し: 規格外の段だけ（1回）」を押してください（合格の段は測り直しません）")
shot(d, "D_1_規格外のお知らせ")
restore = patch_time(world.clk)
cwd = os.getcwd(); os.chdir(tempfile.mkdtemp())
with mock.patch.object(carto_app, "open_explore", lambda **k: None), mock.patch.object(carto_app, "open_capture", lambda **k: None), \
        mock.patch.object(carto_app, "close_all", lambda **k: None):
    d.b_retry_ng.click()
    shot(d, "D_4_測り直しのあと")
    say(f"D 規格外だけ測り直し: 保存 {len(world.saved)}（ウォームだけ増えた={world.saved[3:] == [d.titles()[1]]}）")
    d.b_retry_ng.click()                      # 2回目は断る
    shot(d, "D_5_2回目は断る")
    say(f"D 2回目: 保存 {len(world.saved)}（増えない）")
os.chdir(cwd); restore()
(OUT / "結果.txt").write_text("\n".join(lines), encoding="utf-8")
os._exit(0)
