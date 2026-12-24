# -*- coding: utf-8 -*-
"""測定の保存のあとの「送ったプログラムを消しますか」（2026-12-18）。

一覧・チェック・確認の窓は、今までの片付けの窓（prog_cleanup_ui.LeftoverDialog）をそのまま使う。
"""
from __future__ import annotations

from PySide6 import QtCore, QtWidgets

from . import sent_programs as SP
from .prog_cleanup_ui import LeftoverDialog

TITLE = "送ったプログラムを消しますか"
INTRO = ("このアプリが機械へ送った測定プログラムです。測定が終わって要らないものにチェックして［消す］を押します。\n"
         "非常停止を戻してから消してください（非常停止中・運転中は消しません）。まだ続けて測るときは［閉じる］。\n"
         "消す前の中身は、いま取った控えに入っています。")


def _numbers(rows):
    return "・".join(f"O{int(r['number']):04d}" for r in rows)


class _Work(QtCore.QThread):
    def __init__(self, fn):
        super().__init__()
        self.fn, self.out = fn, None

    def run(self):
        try:
            self.out = self.fn()
        except Exception as e:                              # 理由を画面に出すため、まとめて受ける
            self.out = {"__error__": str(getattr(e, "message", None) or e)}


def _wait(fn):
    """fn を裏で動かして、画面を固めずに終わりを待つ。"""
    th, loop = _Work(fn), QtCore.QEventLoop()
    th.finished.connect(loop.quit)
    th.start()
    loop.exec()
    th.wait()
    return th.out


_open = False                                     # 片付けの途中（どの入口から押しても、二重には始めない）


def open_cleanup(parent, settings, *, factory=None, run=_wait, show=None):
    """控えを取って一覧を出す。消すのは、一覧の窓で人が［消す］を押して確かめたものだけ。戻り値は窓（出さなければ None）。"""
    global _open
    if _open:
        return None
    _open = True
    try:
        return _open_cleanup(parent, settings, factory, run, show)
    finally:
        _open = False


def _open_cleanup(parent, settings, factory, run, show):
    rows = SP.pending(settings)
    if not rows:
        return None

    def prepare():
        return SP.prepare(settings, rows, factory=factory)
    try:
        ready = run(prepare)
    except Exception as e:
        ready = {"__error__": str(e)}
    if "__error__" in ready:
        QtWidgets.QMessageBox.warning(parent, TITLE, ready["__error__"] + "\n機械からは何も消していません。")
        return None
    if not ready["items"]:
        QtWidgets.QMessageBox.information(parent, TITLE, "送ったプログラムは、もう機械にありません。")
        return None

    def delete(chosen, done):
        try:
            done(run(lambda: SP.delete(settings, ready, chosen, factory=factory)))
        except Exception as e:
            done({"__error__": str(e)})
    dlg = LeftoverDialog(parent, ready["items"], delete)
    dlg.setWindowTitle(TITLE)
    intro = dlg.findChild(QtWidgets.QLabel)
    if intro is not None:
        intro.setText(INTRO)
    (show or (lambda d: d.exec()))(dlg)
    return dlg


def offer(parent, settings, *, factory=None):
    """保存が終わった所で聞く（窓は固めない）。送った記録が無ければ何も出さない。戻り値は聞く窓か None。"""
    if settings.get("carto_offline"):
        return None                           # つながない通し: 機械へ送っていないので聞かない（2026-12-24 取り込みの直後に一瞬出た）
    rows = SP.pending(settings)
    if not rows:
        return None
    box = QtWidgets.QMessageBox(parent)
    box.setWindowTitle(TITLE)
    box.setText(f"{TITLE}（{_numbers(rows)}）。\n消すときは、非常停止を戻してから「消す」を押してください。")
    yes = box.addButton("消す（一覧を出す）", QtWidgets.QMessageBox.AcceptRole)
    no = box.addButton("あとで", QtWidgets.QMessageBox.RejectRole)
    box.setDefaultButton(no)
    box.setWindowModality(QtCore.Qt.NonModal)
    yes.clicked.connect(lambda: QtCore.QTimer.singleShot(0, lambda: open_cleanup(parent, settings, factory=factory)))
    box.show()
    return box
