# -*- coding: utf-8 -*-
"""機械につながない CARTO 通しの画面（打つプログラムの札・試し・起動の合図・失敗の窓・通しの窓）を、会社PCと同じ 1280×672・字7pt で写す。
偽の画面だけ。会社PC・機械には触らない。使い方: QT_QPA_PLATFORM=offscreen python tools/つながない通しの画面を写す.py 出力フォルダ"""
import os, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets, QtCore
from nd287_app import settings as S
_tmp = Path(tempfile.mkdtemp())
S.settings_path = lambda: _tmp / "settings.json"
from nd287_app import gui as G, carto_dialog as D, carto_nc_subs as CS, carto_offline_ui as U, carto_run as R
D.fit_size = lambda dlg, w, h, margin=40: (dlg.resize(w, min(h, 612)), (w, h))[1]
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "模擬_画面"
OUT.mkdir(parents=True, exist_ok=True)

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
G.apply_font(app, 7)
G.apply_theme(app, "ネイビー・コーポレート")


def pump(n=6):
    for _ in range(n):
        app.processEvents(); QtCore.QThread.msleep(20)


def shot(w, name):
    pump()
    f = OUT / f"{name}.png"
    w.grab().save(str(f))
    print(f"{f.name}: {w.width()}x{w.height()}")


SECS = [R.wheel(10), R.worm(10, 10)]
make = lambda axis, rev: CS.build(SECS, axis=axis, reverse=rev, comment="RBS250 CARTO")      # noqa: E731

dlg = U.CartoProgramDialog(make, axis="", parent=None)
dlg.resize(1000, 600); dlg.show()
shot(dlg, "01_打つプログラム_軸を選ぶ前")
dlg.panel.set_axis("A")
dlg.resize(1000, 600)
shot(dlg, "02_打つプログラム_A軸_上")
dlg.holder.grab().save(str(OUT / "03_打つプログラム_A軸_全部.png")); print("03 全部", dlg.holder.size())
dlg.close()

t = U.TrialDialog(make("A", False)); t.resize(760, 420); t.show()
shot(t, "04_試し_1つめ_角度が空")
t.e_angle.setText("12.5"); t.b_ok.click()
shot(t, "05_試し_2つめ")
t.b_wrong.click()
shot(t, "06_試し_別の軸が動いた")
t.close()

f = U.FailureDialog(failed_ja="ウォーム", detail="データ途切れ・12点目付近", angle=12.5, saved_ja=["ホイール"], retry_ja="ウォーム", retry_number=7922, retry_kind="data_loss", axis="A")
f.resize(760, 360); f.show(); shot(f, "07_失敗の窓")
f2 = U.FailureDialog(failed_ja="ウォーム", detail="光線遮断", angle=12.5, saved_ja=["ホイール"], retry_ja="ウォーム", retry_number=7922, retry_kind="laser", repeated=True, axis="A")
f2.resize(760, 360); f2.show(); shot(f2, "08_失敗の窓_2回続けて")
f.close(); f2.close()

st = {"carto_wait": "dwell", "ui_font_pt": 7}
d = D.CartoRunDialog(None, st, "RBS-250", "100001")
d.c_kind.setCurrentText("回転"); d.c_loop.setCurrentText("セミクロ"); d.e_axis.setText("A")
d.s_wheel.setValue(10); d.s_span.setValue(10); d.s_div.setValue(10)           # RBS-250 の登録どおり（ホイール 10°・ウォーム 10°を10分割・再現性なし）
d.x_no_repeat.setChecked(True)
d.show(); shot(d, "09_通しの窓_つなぐ")
d.x_offline.setChecked(True)
shot(d, "10_通しの窓_つながない")
d.said.emit("機械の起動ボタンを押してください（プログラムは O7920＝通しの本体）")
shot(d, "11_起動の合図")
d.stages.set_state("wheel", "done"); d.stages.set_state("worm", "fail", detail="データ途切れ")
d.now_band.show_text("ウォームで止まりました: CARTO が失敗しました", "fail")
shot(d, "12_ウォームで失敗")
d.close()
