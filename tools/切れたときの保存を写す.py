"""ネットワークが切れているときのセーブと、つながり直したときの自動の送りを、本物の画面で通して写す（2026-12-13）。

使い方（会社PCで）:  .venv\\Scripts\\python tools\\切れたときの保存を写す.py
- 本番の設定・マスタ・共有サーバー・K: の検査表のフォルダには触らない。アプリの場所・共有・検査表のフォルダは全部一時フォルダ。
  機械・表示器にはつながない（にせの表示器で、手で取り込んで測り終える）。
- 流れ: ①切れている（共有も検査表のフォルダも無い場所）で測ってセーブ → 下の帯に「送っていないもの ◯ 件」
        ②つながる（空いているドライブの文字を subst で一時フォルダにつなぐ）→ 1分を待たずに見直しを1回 → 検査表が届き、帯が灰色に戻る
結果: このファイルの隣の「切れたときの保存_写真」と「切れたときの保存_結果.txt」。
"""
import copy
import shutil
import string
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from PySide6 import QtWidgets  # noqa: E402

from nd287_app import settings as S  # noqa: E402

(HERE / "_一時").mkdir(exist_ok=True)
TMP = Path(tempfile.mkdtemp(prefix="offline_", dir=HERE / "_一時"))   # subst でつなぐので %TEMP% ではなく、ふつうの場所
S.app_dir = lambda: TMP
S.settings_path = lambda: TMP / "settings.json"
from nd287_app import gui as G, outbox as OB, shared_sync as SS, shared_ui as SU  # noqa: E402
from nd287_app.nd287 import DummyDevice  # noqa: E402

G.app_dir = lambda: TMP
SU.app_dir = lambda: TMP
OUT = HERE / "切れたときの保存_写真"
OUT.mkdir(exist_ok=True)
lines = []


def say(s):
    lines.append(s)
    print(s)


app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
G.apply_font(app, 7)
G.apply_theme(app, "ネイビー・コーポレート")

free = [c for c in "QRSTUVWXYZ" if not Path(f"{c}:\\").exists()][0]
CUT_K = f"{free}:\\検査表\\データ"                 # つながっていないドライブ（K: が切れたのと同じ）
SHARE = TMP / "共有の代わり"

st = copy.deepcopy(S.DEFAULTS)
st.update(focas_auto_find=False, save_root="測定データ", bs_save_root=CUT_K, webapp_sync_enabled=False,
          ui_font_pt=7, shared_enabled=True, shared_root=str(SHARE))     # SHARE はまだ無い＝切れている


def wait(ms):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


def shot(win, tag):
    win.grab().save(str(OUT / f"{tag}_全体.png"))
    win.statusBar().grab().save(str(OUT / f"{tag}_下の帯.png"))
    p = win._shared_panel
    say(f"[{tag}] 帯「{p.lbl.text()}」")
    say(f"  吹き出し: {p.lbl.toolTip()}")
    say(f"  左の知らせ: {win.statusBar().currentMessage()}")


shutil.copytree(HERE.parent / "マスタ", TMP / "マスタ")    # 前に共有から写してあったマスタの代わり（切れていても、これで動く）
rep = SU.startup(st, app)
say(f"起動: 共有につながり={rep.connected}（切断状態として扱う）・検査表のフォルダ={CUT_K}")
win = G.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
win.sync_to_webapp = lambda *a, **k: None
panel = SU.attach(win, st, rep)
panel.timer.stop()                                 # 写すあいだは、自分で見直す
win.fit_before_show()
win.showMaximized()
wait(4000)

# 測る（にせの表示器で、手で取り込む）
win.mode_combo.setCurrentText("回転分割")
win.e_model.setText("RWE-200"); win.e_machine.setText("50099999"); win.e_operator.setText("試し"); win.e_temp.setText("20")
win.e_wheel.setValue(30); win.e_worm.setValue(1.0); win.e_range.setValue(5)
win.start()
n = 0
while not win.seq.done() and n < 3000:
    win.take_manual()
    n += 1
    if n % 20 == 0:
        app.processEvents()
say(f"測り終えた: {win.seq.done()}（{n} 点）")
win._ask_overwrite = lambda existing, x_name: "cancel"
t0 = time.time()
win.save()
say(f"保存: {time.time() - t0:.1f} 秒（切断中のネットワークで待たされていないか）")
csvs = list((TMP / "測定データ").rglob("*.csv"))
say(f"このPCの測定データ: {[p.name for p in csvs]}")
say(f"送り待ち: {OB.labels(TMP)}")
panel.tick(data=True)
while panel._busy:
    wait(100)
wait(800)
shot(win, "1_切れているあいだにセーブ")

# ずっと切れているとき: 帯の札を押した窓（送っていないものの一覧・USB に写す）
dlg = SU.CarryDialog(win, st, connected=False)
dlg.show()
wait(1500)
dlg.grab().save(str(OUT / "1b_札を押した窓.png"))
from nd287_app import carry  # noqa: E402
USB = TMP / "USBの代わり"
USB.mkdir()
out, what = carry.write_out(st, TMP, USB)
say(f"USB に写した: {out.name}・{carry.count(what)} 件（{sorted(str(p.relative_to(out)) for p in out.rglob('*') if p.is_file())}）")
dlg.close()
wait(300)

# つながる: 空いているドライブの文字を、一時フォルダに subst でつなぐ（K: がつながり直したのと同じ。預けた送り先は変えない）
import subprocess  # noqa: E402
SHARE.mkdir(parents=True)
KROOT = TMP / "検査表の代わり"
KROOT.mkdir()
subprocess.run(["subst", f"{free}:", str(KROOT)], check=True)
wait(SS.STABLE_SEC * 1000 + 1000)                 # 保存したばかりのファイルは、書き終わるまで送らない決まり（3秒）
# USB から取り込む: このPCが送る前に、別のPC（PC2）が USB の中身を共有へ送る
PC2 = TMP / "別のPC"
(PC2 / "マスタ").mkdir(parents=True)
r = carry.send_in(st, PC2, out)
K0 = KROOT / "検査表" / "データ"
say(f"USB から送った: 送った {r['送った']} 件・同じ {r['同じ']} 件・残した {len(r['残した'])} 件")
say(f"USB から届いた検査表: {sorted(str(p.relative_to(K0)) for p in K0.rglob('*') if p.is_file())}")
say(f"USB から届いた測定データ: {sorted(str(p.relative_to(SHARE / '測定データ')) for p in (SHARE / '測定データ').rglob('*') if p.is_file())}")
box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Information, "USB などから送る",
                            f"{out.name}: 送った {r['送った']} 件・もう入っていた {r['同じ']} 件", parent=win)
box.show()
wait(800)
box.grab().save(str(OUT / "1c_USBから送った知らせ.png"))
box.close()
panel.tick(data=True)
while panel._busy:
    wait(100)
wait(800)
shot(win, "2_つながったら送った")
K = KROOT / "検査表" / "データ"
sent = sorted(str(p.relative_to(K)) for p in K.rglob("*") if p.is_file())
up = sorted(str(p.relative_to(SHARE / "測定データ")) for p in (SHARE / "測定データ").rglob("*") if p.is_file())
say(f"検査表のフォルダに届いた: {sent}")
say(f"共有の測定データに届いた: {up}")
say(f"送り待ちの残り: {OB.count(TMP)} 件")
win.close()
wait(300)
subprocess.run(["subst", f"{free}:", "/d"])
(HERE / "切れたときの保存_結果.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
shutil.rmtree(TMP, ignore_errors=True)
