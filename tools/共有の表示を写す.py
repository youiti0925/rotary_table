"""共有サーバーの表示（測定の画面の下の帯）を、本物の画面で写して、切れを数字で出す（2026-12-08）。

使い方（会社PCで）:  .venv\\Scripts\\python tools\\共有の表示を写す.py
- 本番の設定・本番のマスタは触らない（アプリの場所を一時フォルダにする）。機械・表示器にはつながない。
- 写すもの: ①つながっている ②つながっていない（送っていない登録 1 件）③新しい版がある
  ①は本物の共有サーバーを読むだけ（一時フォルダは空なので、共有へ送るものは無い）。
  ②は共有の場所を、無いフォルダ（分割測定管理_つながらない試し）にして、つながらない様子を作る。
  ③は共有の代わりの一時フォルダに 版.txt を置く。
結果: このファイルの隣の「共有の表示_写真」と「共有の表示_結果.txt」。
"""
import copy
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from PySide6 import QtCore, QtWidgets  # noqa: E402

from nd287_app import settings as S  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="nd287_shared_shots_"))
S.app_dir = lambda: TMP
S.settings_path = lambda: TMP / "settings.json"
from nd287_app import gui as G, shared_sync as SS, shared_ui as SU  # noqa: E402
from nd287_app.nd287 import DummyDevice  # noqa: E402

SU.app_dir = lambda: TMP
OUT = HERE / "共有の表示_写真"
OUT.mkdir(exist_ok=True)
lines = []


def say(s):
    lines.append(s)
    print(s)


app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
G.apply_font(app, 7)
G.apply_theme(app, "ネイビー・コーポレート")
REAL = SS.DEFAULT_ROOT


def make_settings(root):
    st = copy.deepcopy(S.DEFAULTS)
    st.update(focas_auto_find=False, save_root="測定データ", bs_save_root="", webapp_sync_enabled=False,
              ui_font_pt=7, shared_enabled=True, shared_root=root)
    return st


def wait(ms):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


def shot(tag, st, rep):
    win = G.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
    panel = SU.attach(win, st, rep)
    win.fit_before_show()
    win.showMaximized()
    wait(7000)                                     # 最初の見直し（1.5 秒後）が終わるまで
    win.grab().save(str(OUT / f"{tag}_全体.png"))
    sb = win.statusBar()
    sb.grab().save(str(OUT / f"{tag}_下の帯.png"))
    scr = app.primaryScreen()
    say(f"[{tag}] 画面 {scr.size().width()}x{scr.size().height()} 倍率 {scr.devicePixelRatio()} 窓 {win.width()}x{win.height()}")
    for w in (panel.lbl, panel.btn_update):
        if w.isVisible():
            need = w.sizeHint().width()
            say(f"  {type(w).__name__}「{w.text()}」 幅 {w.width()} 必要 {need} {'← 切れている' if w.width() + 2 < need else 'OK'}")
            gp = w.mapTo(win, QtCore.QPoint(0, 0))
            say(f"    場所 x={gp.x()} 右端={gp.x() + w.width()}（窓の幅 {win.width()}）"
                f"{' ← 窓からはみ出し' if gp.x() + w.width() > win.width() or gp.x() < 0 else ''}")
        else:
            say(f"  {type(w).__name__} は出ていない")
    say(f"  吹き出し: {panel.lbl.toolTip()}")
    panel.timer.stop()                             # 次の場面で、前の場面の共有の場所へ送らない
    while panel._busy:
        wait(100)
    win.close()
    wait(300)
    return win


# ① つながっている（本物の共有を読むだけ）
st1 = make_settings(REAL)
rep1 = SU.startup(st1, app)
say(f"① 起動時: つながり={rep1.connected} 写した={rep1.downloaded} 送った={rep1.uploaded} 送れない={rep1.pending}")
shot("1_つながっている", st1, rep1)

# ② つながっていない（無い場所にする）＋ このPCで登録した 1 件
mp = TMP / "マスタ" / "ユーザー傾斜条件.csv"
if mp.exists():
    mp.write_bytes(mp.read_bytes() + "ZZ-TEST,0,90,10,,,,,,,\r\n".encode("utf-8-sig")[3:])
st2 = make_settings(REAL + "_つながらない試し")
t0 = time.time()
rep2 = SU.startup(st2, app)
say(f"② 起動時: つながり={rep2.connected}（{time.time() - t0:.1f} 秒であきらめた）最後に合わせた={rep2.last_ok}")
shot("2_つながっていない", st2, rep2)

# ③ 新しい版がある（共有の代わりの一時フォルダ）
fake = TMP / "共有の代わり"
shutil.copytree(TMP / "マスタ", fake / "マスタ", ignore=shutil.ignore_patterns(".*", "控え"))
(fake / "配布" / "ND287分割測定").mkdir(parents=True)
(fake / "配布" / "ND287分割測定" / "版.txt").write_text("29991231-2359\n", encoding="utf-8")
SS.own_build = lambda: "20261208-0000"
st3 = make_settings(str(fake))
rep3 = SU.startup(st3, app)
shot("3_新しい版がある", st3, rep3)

(HERE / "共有の表示_結果.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
shutil.rmtree(TMP, ignore_errors=True)
