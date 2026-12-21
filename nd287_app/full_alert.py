"""プログラムの登録数がいっぱいのとき、大きな赤い窓で知らせる（はじめてモード・通常画面・CARTOの窓で共通）。

2026-12-21 18号機: 登録 72 本・残り 0 で、機械は「データ不正」と断った。消すのは人が選ぶ（ここは知らせるだけ）。
"""
from __future__ import annotations

from PySide6 import QtCore, QtWidgets

from . import focas_ops

TITLE = "プログラムが送れません"


def full_reason(reasons):
    """点検の理由の中の「登録数がいっぱい」の文（無ければ ""）。"""
    return next((str(r) for r in (reasons or []) if focas_ops.FULL_TEXT in str(r)), "")


def result_text(res):
    """送った結果が「データ不正→登録数がいっぱい」なら、その文（無ければ ""）。"""
    if not isinstance(res, dict) or not res.get("full"):
        return ""
    return next((str(i.get("note")) for i in res.get("items", []) if i.get("note")), focas_ops.FULL_TEXT)


def show(parent, text):
    """大きく出す。text が空なら何もしない。"""
    if not text:
        return
    box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Critical, TITLE, focas_ops.FULL_TEXT, QtWidgets.QMessageBox.Ok, parent)
    box.setInformativeText(text)
    box.setStyleSheet("QLabel{font-size:18pt;font-weight:bold;color:#b71c1c;}")
    box.setAttribute(QtCore.Qt.WA_DeleteOnClose)
    box.open()                         # 画面を固めない（窓の上に出る。人が［OK］を押すまで残る）
    return box
