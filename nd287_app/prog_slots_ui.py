# -*- coding: utf-8 -*-
"""枠が足りない時に「消して後で戻す」を人に聞く窓と、戻していない物を知らせて戻すボタン（2026-12-23）。中身は prog_slots.py。"""
from __future__ import annotations

from PySide6 import QtCore, QtWidgets

from . import focas_client, prog_slots as S
from .sent_cleanup_ui import _wait

TITLE = "プログラムを入れる場所が足りません"


class SlotChoice(QtWidgets.QDialog):
    """消す物を選んで「はい」を押すまで、何も消えない。choice: ("free", items) / ("one", []) / ("stop", [])。"""

    def __init__(self, parent, need, found, *, can_one, unit=""):
        super().__init__(parent)
        self.setWindowTitle(TITLE)
        self.choice = ("stop", [])
        self.short = int(need["short"])
        v = QtWidgets.QVBoxLayout(self)
        head = QtWidgets.QLabel(f"{unit + 'の' if unit else ''}機械に入れられるプログラムは、あと {need['left']} 本です。"
                                f"測るには、新しく {len(need['new'])} 本入れます。あと {self.short} 本分、足りません。")
        head.setWordWrap(True)
        head.setStyleSheet("font-weight:bold;")
        v.addWidget(head)
        self.checks = []
        if len(found["items"]) >= self.short:
            t = QtWidgets.QLabel("下で印を付けたプログラムを一度消して、測り終わったら元へ戻します（途中で失敗しても、中止しても戻します）。\n"
                                 "消す前に、中身をこのPCに残します。残した中身が機械と同じだと確かめてから消します。")
            t.setWordWrap(True)
            v.addWidget(t)
            inner = QtWidgets.QWidget()
            iv = QtWidgets.QVBoxLayout(inner)
            iv.setContentsMargins(4, 4, 4, 4)
            for i, it in enumerate(found["items"]):
                own = "このアプリが前に作った測定プログラム" if it["app"] else it["comment"] or "題名なし"
                ck = QtWidgets.QCheckBox(f"O{it['number']:04d}　{own}")
                ck.setChecked(i < self.short)
                ck.toggled.connect(self._count)
                iv.addWidget(ck)
                self.checks.append((it, ck))
            iv.addStretch(1)
            area = QtWidgets.QScrollArea()
            area.setWidgetResizable(True)
            area.setWidget(inner)
            area.setMinimumHeight(120)
            v.addWidget(area, 1)
        else:
            t = QtWidgets.QLabel("消してよいと確かめられるプログラムが足りないので、アプリからは消しません。\n"
                                 "（いま選ばれている物・ほかのプログラムから呼ばれている物・O8000 以上は、消す候補にしません）")
            t.setWordWrap(True)
            v.addWidget(t)
        for n in found.get("notes") or []:
            note = QtWidgets.QLabel(n)
            note.setWordWrap(True)
            note.setStyleSheet("color:#64748b;")
            v.addWidget(note)
        self.lbl = QtWidgets.QLabel("")
        v.addWidget(self.lbl)
        self.b_free = QtWidgets.QPushButton("はい、消して測る（後で戻す）")
        self.b_free.setVisible(bool(self.checks))
        self.b_one = QtWidgets.QPushButton("消さずに測る（決めた秒数待つ形）")
        self.b_one.setVisible(bool(can_one))
        self.b_stop = QtWidgets.QPushButton("やめる")
        self.b_free.clicked.connect(lambda: self._end("free"))
        self.b_one.clicked.connect(lambda: self._end("one"))
        self.b_stop.clicked.connect(self.reject)
        row = QtWidgets.QHBoxLayout()
        for b in (self.b_free, self.b_one):
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        last = QtWidgets.QHBoxLayout()                    # 字を大きくしても 1024 の画面に収まるよう、「やめる」は下の段
        last.addStretch(1)
        last.addWidget(self.b_stop)
        v.addLayout(last)
        for b in (self.b_free, self.b_one):
            b.setAutoDefault(False)
        self.b_stop.setDefault(True)                          # うっかり Enter で消さない
        self.resize(560, 360)
        self._count()

    def chosen(self):
        return [it for it, ck in self.checks if ck.isChecked()]

    def _count(self, *_):
        n = len(self.chosen())
        self.b_free.setEnabled(n == self.short)
        self.lbl.setText("" if not self.checks or n == self.short else f"消すのは {self.short} 本です（いま {n} 本に印があります）")

    def _end(self, kind):
        self.choice = (kind, self.chosen() if kind == "free" else [])
        self.accept()


# ------------------------------------------------------------------ 戻していない物
def pending_text(settings):
    """「まだ戻していない」の1行。無ければ ""。"""
    out = []
    for r in S.pending(settings):
        out.append(r["broken"] if r.get("broken") else
                   f"{r['unit'] + '号機' if r.get('unit') else r.get('host') or '前の機械'}: {S.names(r['items'])}（{r.get('when', '')} に消した物）")
    return "　".join(out)


def _restore(settings, rec, factory=None):
    client = (factory or focas_client.make_client)(settings)
    try:
        start = getattr(client, "start", None)
        if start:
            start()
        client.call("connect", {"host": rec.get("host") or settings.get("focas_host"), "port": int(rec.get("port") or settings.get("focas_port", 8193) or 8193),
                                "timeout": focas_client.connect_timeout(settings), "families": dict(settings.get("focas_families") or {})})
        # CNC ID が読めない機械（18号機）は、消した時と同じ見分け方（機械を読んで決めた号機＠IP）で確かめる
        from .carto_dialog import _UnitByHostClient
        from .carto_unit import read_unit
        got = read_unit(client, settings)
        host = dict(settings, focas_host=rec.get("host") or settings.get("focas_host"))
        return S.restore(_UnitByHostClient(client, host, unit=got["unit"], units=got["units"]), settings, rec["cnc_id"], wait=0)
    finally:
        client.close()


def restore_all(parent, settings, *, factory=None, run=_wait, tell=None):
    """人がボタンを押した後だけ呼ぶ。つないで、戻していない物を戻す。結果の文を出す。戻り 全部戻ったか。"""
    lines = []
    for rec in S.pending(settings):
        if rec.get("broken"):
            lines.append(rec["broken"])
            continue
        res = run(lambda r=rec: _restore(settings, r, factory))
        lines += ["★機械とつなげませんでした: " + res["__error__"] + "。戻していない一覧は残っています"] if "__error__" in res else res["lines"]
    text = "\n".join(lines) or "戻すプログラムはありません"
    (tell or (lambda t: QtWidgets.QMessageBox.information(parent, "消したプログラムを戻す", t)))(text)
    return not S.pending(settings)


class PendingBar(QtWidgets.QPushButton):
    """戻していない物があるときだけ見える赤いボタン。押すと戻す。5秒ごとに見直す。"""

    def __init__(self, settings, parent=None, *, factory=None):
        super().__init__(parent)
        self.settings, self.factory, self.busy = settings, factory, lambda: False
        self.setStyleSheet("color:#b91c1c; font-weight:bold;")
        self.setAutoDefault(False)
        self.clicked.connect(self._press)
        self.setVisible(False)
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self._timer.start(5000)
        self.refresh()

    def refresh(self):
        text = pending_text(self.settings)
        self.setText("消したプログラムを、まだ機械に戻していません ▶ 戻す")
        self.setToolTip(text + "\n押すと、機械につないで戻します（機械が止まっているときだけ）")
        self.setVisible(bool(text) and not self.busy())

    def _press(self):
        if self.busy() or not self.isEnabled():
            return
        text = pending_text(self.settings)
        if QtWidgets.QMessageBox.question(self.window(), "消したプログラムを戻す",
                                          text + "\n\n機械につないで、元のプログラムを戻します。機械は止まっていますか？") != QtWidgets.QMessageBox.Yes:
            return
        self.setEnabled(False)
        try:
            restore_all(self.window(), self.settings, factory=self.factory)
        finally:
            self.setEnabled(True)
            self.refresh()


def warn(parent, text):
    """戻せなかったことを知らせる（画面を固めない。［OK］を押すまで残る）。"""
    box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Warning, "消したプログラムを戻す", text, QtWidgets.QMessageBox.Ok, parent)
    box.setAttribute(QtCore.Qt.WA_DeleteOnClose)
    box.open()
    return box


def tell_at_start(win, settings):
    """アプリを開いたとき、戻していない物があれば知らせる（前にアプリや電源が落ちた・LAN が切れた）。窓は固めない。"""
    text = pending_text(settings)
    if not text:
        return None
    box = QtWidgets.QMessageBox(win)
    box.setIcon(QtWidgets.QMessageBox.Warning)
    box.setWindowTitle("消したプログラムを戻す")
    box.setText("測るために消したプログラムを、まだ機械に戻していません。\n" + text + "\n\n機械につないで、機械が止まっているときに「戻す」を押してください。")
    yes = box.addButton("戻す", QtWidgets.QMessageBox.AcceptRole)
    no = box.addButton("あとで", QtWidgets.QMessageBox.RejectRole)
    box.setDefaultButton(no)
    box.setWindowModality(QtCore.Qt.NonModal)
    yes.clicked.connect(lambda: QtCore.QTimer.singleShot(0, lambda: restore_all(win, settings)))
    box.show()
    return box
