# -*- coding: utf-8 -*-
"""2026-12-22 朝の35号機の場面を、本物のアプリ＋偽の機械＋CARTO の模擬で最初から通し、場面ごとに写真を撮る。会社PC・機械には触らない。
使い方: QT_QPA_PLATFORM=offscreen python tools/回転フルクロの一日を写す.py 出力フォルダ"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtWidgets

from nd287_app import gui as G
from tests.test_rotary_full_day import Day

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
log = []
app = QtWidgets.QApplication([])
G.apply_font(app, 7)
G.apply_theme(app, "ネイビー・コーポレート")


def shot(widget, name):
    for _ in range(6):
        app.processEvents()
        QtCore.QThread.msleep(20)
    widget.grab().save(str(OUT / f"{name}.png"))


def note(text):
    log.append(text)
    print(text)


with tempfile.TemporaryDirectory() as t:
    day = Day(t)
    d, m, c = day.d, day.machine, day.carto
    d.resize(max(d.width(), 1000), min(max(d.height(), 560), 672))
    shot(d, "01_条件_266493CRY")
    note(f"題名: {d.titles()}")
    KEY = {"残っていたので": "05_前のテストを終わらせる", "フルクロ_ホイール: 保存しました": "06_ホイール保存", "読みました 11/22": "07_ウォーム読み取り中",
           "ウォーム: 保存しました": "08_ウォーム保存", "再現性: 保存しました": "09_再現性保存"}

    def on(text):
        for k, name in KEY.items():
            if k in text:
                shot(d, name)
    d.said.connect(on)
    for name, over, sbk, pos in (("02_送り0%", 0, False, 0.0), ("03_シングルブロック", 100, True, 0.0), ("04_0度でない", 100, False, 353.86)):
        m.override, m.sbk, m.pos = over, sbk, pos
        err = day.press()
        shot(d, name)
        note(f"{name}: 止まった「{err}」 CARTO操作 {len(c.log)}回・機械の起動 {m.starts}回")
    m.override, m.sbk, m.pos = 100, False, 0.0
    t0 = day.clk.t
    err = day.press()
    note(f"通し: {'エラー ' + str(err) if err else '最後まで通りました'}。CARTO に保存 {c.saved}。機械の起動 {m.starts}回。模擬の時計で {(day.clk.t - t0) / 60:.1f} 分")
    shot(d, "10_窓_終わり")
    day.main._refresh_flow() if hasattr(day.main, "_refresh_flow") else None
    shot(day.main, "11_主画面_取り込んだ結果")
    note(f"主画面: 型式 {day.main.e_model.text()}・機番 {day.main.e_machine.text()}・点数 { {k: len(v[0]) for k, v in day.main.data.items()} }")
    # はじめてモード: 「レニショーで測る（もう入っている）」の次に、製品・パラメータの頁が出ない
    from nd287_app import easy_flow, easy_mode

    class Poller:
        st = easy_flow.machine_state({"values": {"aut": 1, "run": 0, "emergency": 0, "alarm": 0}}, [], online=True)
        def state(self): return dict(self.st)
        def __getattr__(self, name): return lambda *a, **k: None
    e = easy_mode.EasyModeDialog(day.main, Poller())
    e.resize(1000, 640)
    e.show()
    for _ in range(20):                       # 開いてすぐホームを出し直すので、落ち着いてから進む
        app.processEvents()
        QtCore.QThread.msleep(20)
    e._start_flow("measure")
    e._enter(easy_flow.INDEX["meter"])
    e._refresh()
    shot(e, "12_はじめて_何で測るか")
    e._pick_meter("carto", params_in=True)
    ids = []
    while len(ids) < 40:
        sid = easy_flow.STEPS[e.i]["id"]
        if ids and sid == ids[-1]:
            break
        ids.append(sid)
        if len(ids) == 1:
            shot(e, "13_はじめて_その次の頁")
        if sid == "rn_run":
            break
        e._next()
    note("はじめてモードの頁の順: " + " → ".join(easy_flow.STEPS[easy_flow.INDEX[i]]["title"] for i in ids))
    (OUT / "窓の記録.txt").write_text("\n".join(day.said), encoding="utf-8")
(OUT / "結果.txt").write_text("\n".join(log), encoding="utf-8")
os._exit(0)
