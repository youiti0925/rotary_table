# -*- coding: utf-8 -*-
"""はじめてモードの本番の画面に、直した文・写真・No. が出るところと、編集画面を、会社PC（1920x1080・150%）の大きさで写す。
使い方: QT_SCALE_FACTOR=1.5 QT_QPA_PLATFORM=offscreen python tools/編集画面の本番表示を写す.py 出力フォルダ
一時フォルダだけを使う（本番の設定・マスタは触らない）。"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtGui, QtWidgets

app = QtWidgets.QApplication([])
from nd287_app import easy_edit_ui, easy_flow as F, easy_mode, easy_step_numbers as N, easy_steps_store as S
from test_easy_mode import FakeHost, FakePoller, S as MS

out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp())
out.mkdir(parents=True, exist_ok=True)
base = Path(tempfile.mkdtemp())
(base / "はじめて写真").mkdir()
img = QtGui.QImage(1200, 800, QtGui.QImage.Format_RGB32)
img.fill(0xD8E4F0)
p = QtGui.QPainter(img)
p.setPen(QtGui.QColor("#1560D4"))
p.setFont(QtGui.QFont("IPAPGothic", 60))
p.drawText(img.rect(), 0x84, "現場で撮った写真（見本）")
p.end()
img.save(str(base / "はじめて写真" / "036_sample.jpg"))
S.save(S.master_path(None, base), {
    N.number("override"): S.make_row("override", {"題": "早送りのつまみを 25% に合わせる", "文1": "つまみを「25」に合わせます。",
                                                 "ひとこと1": "100% にするのは、製品にオイルが入っていると確かめたときだけです。",
                                                 "なぜ": "速すぎると、機械やテーブルを傷めるおそれがあるためです。",
                                                 "写真1": "036_sample.jpg", "写真の説明1": "つまみは操作盤の右下です", "先に出すもの": "写真"},
                                    "清水", "PC1", "2026-12-15T09:00")})


def shoot(dlg, name):
    app.processEvents()
    dlg.grab().save(str(out / name))


host, poller = FakeHost(), FakePoller(MS(aut=0, emergency=0))
dlg = easy_mode.EasyModeDialog(host, poller)
dlg._lan_run = lambda script, timeout=20: "[]"
dlg.photo_base = base
dlg.resize(1280, 672)
dlg.show()
shoot(dlg, "1_ホーム_手順を直す入口.png")
dlg._start_flow("measure")
dlg.step_rows = dlg._load_step_rows()
dlg._enter(F.INDEX["dial_mem"])
shoot(dlg, "2_直していない手順_右上にNo.png")
dlg._enter(F.INDEX["override"])
shoot(dlg, "3_直した文と写真が出る.png")
ed = easy_edit_ui.EditDialog({"admin_password": "x"}, base, start_step="override")
ed.who = "清水"
ed._load_panel()
ed._refresh_flow()
ed.resize(1280, 672 - 40)
ed.show()
shoot(ed, "4_編集画面_直した手順.png")
for ch in range(len(F.FLOWS["measure"]["chapters"])):
    ed._pick_chapter(ch)
    shoot(ed, "5_編集画面_章%d.png" % ch)
# 段3〜5
ed2 = easy_edit_ui.EditDialog({"admin_password": "x"}, base, start_step="machine_in")
ed2.who = "清水"
S.save(S.draft_path(None, base), {})
row = S.make_row("add501", {"題": "エアーの元栓を開ける", "文1": "壁の元栓を開けます。", "なぜ": "エアーが無いと、機械が動かないためです。",
                            "足した手順の種類": "やりました", "場所": S.format_place(N.number("start1"), "前"), "出す条件": "傾斜を測るとき"},
                 "清水", "PC1", "2026-12-15T09:00")
ed2.drafts = S.save_draft(ed2.draft_file, ed2.shared_file, {501: row})
ed2._sync_added()
ed2.resize(1280, 672 - 40)
ed2.show()
ed2._refresh_flow()
ed2._open("page:order")
shoot(ed2, "6_編集画面_機械に入れる中の頁.png")
ed2.cmb_kind.setCurrentIndex(1)
ed2._open("add501")
shoot(ed2, "7_編集画面_足した手順.png")
ed2.cmb_flow.setCurrentIndex([k for k, _ in easy_edit_ui.FLOW_NAMES].index("cards"))
shoot(ed2, "8_編集画面_ことばのカード.png")
ed2._open("axis_on")
ed2.cmb_flow.setCurrentIndex(0)
ed2._open("axis_on")
shoot(ed2, "9_編集画面_差し込み式の手順.png")
print(out)
