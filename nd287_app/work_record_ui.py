# -*- coding: utf-8 -*-
"""保存したCSVの「作業の記録」を見る窓（2026-12-15 ゆうさん「保存した記録を画面で見る所も」）。
開くのは 保存したCSV（ロードで開いているもの・いま保存したもの・選んだもの）。読むだけで、ファイルは書き換えない。
区分ごとに色を分けた表。探す欄・コピー・印刷がある。"""
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from . import export, work_record as WR

HEAD_BG = "#E8EEF5"


def html_of(rows, title=""):
    """印刷用の HTML（区分ごとの見出し＋表）。"""
    out = [f"<h2>{_esc(title) or '作業の記録'}</h2>"]
    cur = None
    for s, i, v in rows:
        if s != cur:
            if cur is not None:
                out.append("</table>")
            out.append(f"<h3>{_esc(s)}</h3><table border='1' cellspacing='0' cellpadding='3' width='100%'>")
            cur = s
        out.append(f"<tr><td width='34%'>{_esc(i)}</td><td>{_esc(v).replace(chr(10), '<br>')}</td></tr>")
    if cur is not None:
        out.append("</table>")
    return "".join(out)


def _esc(t):
    return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class WorkRecordDialog(QtWidgets.QDialog):
    def __init__(self, parent, path):
        super().__init__(parent)
        self.path = str(path)
        self.setWindowTitle("保存した作業の記録")
        try:
            from .gui import fit_to_screen
            fit_to_screen(self, 900, 560)
        except Exception:
            self.resize(900, 560)
        self.rows = []
        v = QtWidgets.QVBoxLayout(self)
        self.lbl = QtWidgets.QLabel("")
        self.lbl.setWordWrap(True)
        v.addWidget(self.lbl)
        top = QtWidgets.QHBoxLayout()
        self.e_find = QtWidgets.QLineEdit()
        self.e_find.setPlaceholderText("探す（項目・値の一部。例: モーター、1815、コメント）")
        self.e_find.textChanged.connect(self._fill)
        top.addWidget(self.e_find, 1)
        b_open = QtWidgets.QPushButton("別のファイルを開く…")
        b_open.clicked.connect(self._open_other)
        top.addWidget(b_open)
        v.addLayout(top)
        self.tbl = QtWidgets.QTableWidget(0, 3)
        self.tbl.setHorizontalHeaderLabels(list(WR.HEAD))
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tbl.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.tbl.setWordWrap(True)
        h = self.tbl.horizontalHeader()
        h.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeToContents)
        h.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
        h.setStretchLastSection(True)
        v.addWidget(self.tbl, 1)
        row = QtWidgets.QHBoxLayout()
        b_copy = QtWidgets.QPushButton("全部コピー")
        b_copy.clicked.connect(self._copy)
        b_print = QtWidgets.QPushButton("印刷…")
        b_print.clicked.connect(self._print)
        b_close = QtWidgets.QPushButton("閉じる")
        b_close.clicked.connect(self.accept)
        for b in (b_copy, b_print):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(b_close)
        v.addLayout(row)
        self.load(self.path)

    def load(self, path):
        self.path = str(path)
        try:
            self.rows = export.load_record(self.path)
            err = ""
        except Exception as e:
            from . import window_parts as _WPe
            self.rows, err = [], _WPe.japanese_error(e)
        if err:
            self.lbl.setText(err)
        elif not self.rows:
            self.lbl.setText(f"{Path(self.path).name}: 作業の記録が入っていません（このアプリの前の版で保存したファイルです）。")
        else:
            n = len({s for s, _i, _v in self.rows})
            self.lbl.setText(f"{Path(self.path).name}　{len(self.rows)} 項目（{n} 区分）　{self.path}")
        self._fill()

    def _shown(self):
        q = self.e_find.text().strip().lower()
        return [r for r in self.rows if not q or q in (r[1] + " " + r[2] + " " + r[0]).lower()]

    def _fill(self):
        rows = self._shown()
        self.tbl.setRowCount(len(rows))
        prev = None
        for n, (s, i, v) in enumerate(rows):
            for c, t in enumerate((s if s != prev else "", i, v)):
                it = QtWidgets.QTableWidgetItem(t)
                if s != prev:
                    it.setBackground(QtGui.QBrush(QtGui.QColor(HEAD_BG)))
                self.tbl.setItem(n, c, it)
            prev = s
        self.tbl.resizeRowsToContents()

    def _open_other(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "保存したCSVを開く", str(Path(self.path).parent), "CSV (*.csv)")
        if p:
            self.load(p)

    def text(self):
        return "\n".join(f"{s}\t{i}\t{v}" for s, i, v in self._shown())

    def _copy(self):
        QtWidgets.QApplication.clipboard().setText(self.text())

    def _print(self):
        try:
            from PySide6 import QtPrintSupport
            pr = QtPrintSupport.QPrinter()
            if QtPrintSupport.QPrintDialog(pr, self).exec() != QtWidgets.QDialog.Accepted:
                return
            doc = QtGui.QTextDocument()
            doc.setHtml(html_of(self._shown(), Path(self.path).stem))
            doc.print_(pr)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "印刷", f"印刷できませんでした: {e}")
