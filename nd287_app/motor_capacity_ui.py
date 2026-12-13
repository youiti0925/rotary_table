# -*- coding: utf-8 -*-
"""モーターのアンプ容量の表（マスタ/モーター番号表.csv）を見る・直す・足す窓。

開く所: 制御装置マスタ →「モーターのアンプ容量…」。ほかの画面から開くときは `open_editor`。
根拠のある値だけ入っている。空は「不明」。利用者が容量を入れた・直した行は根拠が「利用者」になり、
アプリを入れ替えても消えない（motor_capacity.ensure_table）。
"""
from datetime import date
from pathlib import Path

from PySide6 import QtCore, QtWidgets

from . import motor_capacity as MC

COLS = ["モーター番号", "モーター型式", "容量", "根拠", "別名", "製品データ件数", "メモ"]
HEAD = ["番号(2020)", "モーター型式", "容量", "根拠", "別名", "製品データ", "メモ"]
C_NO, C_MODEL, C_CAP, C_SRC, C_ALIAS, C_COUNT, C_MEMO = range(7)
UNKNOWN = "不明"


def _fit(dialog, w, h):
    from .gui import fit_to_screen
    return fit_to_screen(dialog, w, h)


class MotorCapacityDialog(QtWidgets.QDialog):
    def __init__(self, parent=None, path=None, focus_model="", focus_id=""):
        super().__init__(parent)
        self.setWindowTitle("モーターのアンプ容量")
        _fit(self, 1100, 640)
        self.path = Path(path) if path else MC.default_path()
        self._loading = False
        self.changed = False
        v = QtWidgets.QVBoxLayout(self)
        head = QtWidgets.QLabel(
            "モーターの番号（パラメータ2020）ごとに、使うアンプの容量を決める表です。根拠のある値だけ入っています。"
            "容量が「不明」のモーターは、分かったら入れてください（根拠は「利用者」になり、アプリを入れ替えても残ります）。"
            "根拠: 説明書＝FANUCの説明書の表／社内の機械のBASIC＝各号機の軸のモーター番号とアンプ(2165)の組。")
        head.setWordWrap(True)
        v.addWidget(head)

        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("さがす:"))
        self.e_find = QtWidgets.QLineEdit()
        self.e_find.setPlaceholderText("型式か番号（例 αiF4/5000・273）")
        self.e_find.setClearButtonEnabled(True)
        self.e_find.textChanged.connect(self._apply_filter)
        row.addWidget(self.e_find, 1)
        self.chk_unknown = QtWidgets.QCheckBox("不明だけ")
        self.chk_unknown.toggled.connect(self._apply_filter)
        row.addWidget(self.chk_unknown)
        self.chk_used = QtWidgets.QCheckBox("製品データにあるものだけ")
        self.chk_used.setToolTip("過去の製品データ(T/R .prm)に出てくるモーターだけ出します。外すと説明書だけにある番号も出ます")
        self.chk_used.setChecked(True)
        self.chk_used.toggled.connect(self._apply_filter)
        row.addWidget(self.chk_used)
        v.addLayout(row)

        self.tbl = QtWidgets.QTableWidget(0, len(HEAD))
        self.tbl.setHorizontalHeaderLabels(HEAD)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.verticalHeader().setDefaultSectionSize(int(self.fontMetrics().height() * 2.0))
        self.tbl.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.tbl.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        hh = self.tbl.horizontalHeader()
        hh.setStretchLastSection(True)
        self.tbl.itemChanged.connect(self._item_changed)
        v.addWidget(self.tbl, 1)

        self.lbl = QtWidgets.QLabel("")
        self.lbl.setWordWrap(True)
        v.addWidget(self.lbl)

        btns = QtWidgets.QHBoxLayout()
        b_add = QtWidgets.QPushButton("行を足す")
        b_add.setToolTip("表に無いモーターを足します（番号が分からなければ型式だけでも可）")
        b_add.clicked.connect(self.add_row)
        b_del = QtWidgets.QPushButton("選んだ行を消す")
        b_del.setToolTip("自分で足した行（根拠「利用者」）だけ消せます。説明書などの行は容量を「不明」にしてください")
        b_del.clicked.connect(self.delete_row)
        self.b_save = QtWidgets.QPushButton("保存")
        self.b_save.clicked.connect(self.save)
        b_close = QtWidgets.QPushButton("閉じる")
        b_close.clicked.connect(self.reject)
        btns.addWidget(b_add)
        btns.addWidget(b_del)
        btns.addStretch(1)
        btns.addWidget(self.b_save)
        btns.addWidget(b_close)
        v.addLayout(btns)

        self.version, rows, _has = MC.read(self.path)
        if not rows:
            self.version, rows = MC.bundled()
        self._fill(rows)
        if focus_id or focus_model:
            self.chk_used.setChecked(False)
            self.e_find.setText(str(focus_id or focus_model))
        self._apply_filter()

    # -- 表 ------------------------------------------------------------------
    def _cap_combo(self, cap):
        cb = QtWidgets.QComboBox()
        cb.addItems([UNKNOWN] + [c for c in MC.CAPS if c])
        if cap and cb.findText(cap) < 0:
            cb.addItem(cap)
        cb.setCurrentText(cap or UNKNOWN)
        cb.currentTextChanged.connect(lambda _t, w=cb: self._cap_changed(w))
        return cb

    def _add(self, r):
        i = self.tbl.rowCount()
        self.tbl.insertRow(i)
        for j, f in enumerate(COLS):
            if j == C_CAP:
                self.tbl.setCellWidget(i, j, self._cap_combo(r.get(f, "")))
                it = QtWidgets.QTableWidgetItem("")
                it.setFlags(it.flags() & ~QtCore.Qt.ItemIsEditable)
                self.tbl.setItem(i, j, it)
                continue
            it = QtWidgets.QTableWidgetItem(r.get(f, ""))
            if j in (C_SRC, C_ALIAS, C_MEMO) and r.get(f):
                it.setToolTip(r.get(f, ""))            # 列に入りきらない長い文はマウスを乗せると全部出る
            if j in (C_SRC, C_COUNT):
                it.setFlags(it.flags() & ~QtCore.Qt.ItemIsEditable)
            self.tbl.setItem(i, j, it)
        return i

    def _fill(self, rows):
        self._loading = True
        self.tbl.setRowCount(0)
        for r in rows:
            self._add(r)
        self._loading = False
        self.tbl.resizeColumnsToContents()
        for j, w in ((C_SRC, 230), (C_ALIAS, 200), (C_MODEL, 160)):
            if self.tbl.columnWidth(j) > w:
                self.tbl.setColumnWidth(j, w)
        self.tbl.setColumnWidth(C_CAP, max(self.tbl.columnWidth(C_CAP), 80))

    def _row_of(self, widget):
        for i in range(self.tbl.rowCount()):
            if self.tbl.cellWidget(i, C_CAP) is widget:
                return i
        return -1

    def _mark_user(self, i):
        it = self.tbl.item(i, C_SRC)
        if it is not None and not it.text().startswith(MC.USER_SRC):
            prev = it.text()
            it.setText(f"{MC.USER_SRC} {date.today().isoformat()}")
            if prev:
                memo = self.tbl.item(i, C_MEMO)
                old = memo.text() if memo else ""
                note = f"前の根拠: {prev}"
                if memo is not None and note not in old:
                    memo.setText("／".join(x for x in (old, note) if x))
        self.changed = True
        self._update_status()

    def _cap_changed(self, widget):
        if self._loading:
            return
        i = self._row_of(widget)
        if i >= 0:
            self._mark_user(i)

    def _item_changed(self, it):
        if self._loading or it.column() in (C_SRC, C_COUNT, C_CAP, C_MEMO):
            if not self._loading and it.column() == C_MEMO:
                self.changed = True
            return
        self._mark_user(it.row())

    def rows(self):
        out = []
        for i in range(self.tbl.rowCount()):
            r = {}
            for j, f in enumerate(COLS):
                if j == C_CAP:
                    t = self.tbl.cellWidget(i, j).currentText()
                    r[f] = "" if t == UNKNOWN else MC.norm_cap(t)
                else:
                    it = self.tbl.item(i, j)
                    r[f] = it.text().strip() if it else ""
            if r["モーター番号"] or r["モーター型式"]:
                out.append(r)
        return out

    # -- 操作 ----------------------------------------------------------------
    def add_row(self):
        self.e_find.clear()
        self.chk_used.setChecked(False)
        self.chk_unknown.setChecked(False)
        self._loading = True
        i = self._add({"根拠": f"{MC.USER_SRC} {date.today().isoformat()}"})
        self._loading = False
        self.changed = True
        self.tbl.scrollToBottom()
        self.tbl.setCurrentCell(i, C_NO)
        self.tbl.editItem(self.tbl.item(i, C_NO))
        self._update_status()

    def delete_row(self):
        i = self.tbl.currentRow()
        if i < 0:
            QtWidgets.QMessageBox.information(self, "行を消す", "消す行を選んでください。")
            return
        src = self.tbl.item(i, C_SRC).text() if self.tbl.item(i, C_SRC) else ""
        if not src.startswith(MC.USER_SRC):
            QtWidgets.QMessageBox.information(
                self, "行を消す", "説明書や機械から作った行は消せません。違うときは容量を「不明」か正しい値に直してください"
                "（根拠が「利用者」に変わります）。")
            return
        self.tbl.removeRow(i)
        self.changed = True
        self._update_status()

    def save(self):
        rows = self.rows()
        seen, dup = set(), []
        for r in rows:
            no = r["モーター番号"].lstrip("0")
            if no and no in seen:
                dup.append(r["モーター番号"])
            seen.add(no)
        if dup:
            QtWidgets.QMessageBox.warning(self, "保存", "同じ番号の行が2つあります: " + "・".join(dup)
                                          + "\n片方を消すか番号を直してから保存してください。")
            return
        bad = [r["モーター番号"] for r in rows if r["モーター番号"] and not r["モーター番号"].isdigit()]
        if bad:
            QtWidgets.QMessageBox.warning(self, "保存", "番号は数字だけにしてください: " + "・".join(bad))
            return
        try:
            MC.write(self.path, rows, self.version or MC.bundled()[0])
        except OSError as e:
            QtWidgets.QMessageBox.warning(self, "保存", f"保存できませんでした: {e}")
            return
        self.changed = False
        self._update_status(saved=True)
        self.accept()

    def reject(self):
        if self.changed:
            ans = QtWidgets.QMessageBox.question(
                self, "閉じる", "直した内容を保存していません。保存しますか？",
                QtWidgets.QMessageBox.Save | QtWidgets.QMessageBox.Discard | QtWidgets.QMessageBox.Cancel)
            if ans == QtWidgets.QMessageBox.Save:
                self.save()
                return
            if ans == QtWidgets.QMessageBox.Cancel:
                return
        super().reject()

    # -- 絞り込み ------------------------------------------------------------
    def _apply_filter(self, *_a):
        q = MC.norm_model(self.e_find.text())
        only_unknown = self.chk_unknown.isChecked()
        only_used = self.chk_used.isChecked()
        for i in range(self.tbl.rowCount()):
            texts = [MC.norm_model(self.tbl.item(i, j).text()) for j in (C_NO, C_MODEL, C_ALIAS) if self.tbl.item(i, j)]
            hit = (not q) or any(q in t for t in texts)
            if hit and only_unknown:
                hit = self.tbl.cellWidget(i, C_CAP).currentText() == UNKNOWN
            if hit and only_used:
                c = self.tbl.item(i, C_COUNT).text() if self.tbl.item(i, C_COUNT) else ""
                hit = c.isdigit() and int(c) > 0
            self.tbl.setRowHidden(i, not hit)
        self._update_status()

    def _update_status(self, saved=False):
        s = MC.summary(self.rows())
        shown = sum(1 for i in range(self.tbl.rowCount()) if not self.tbl.isRowHidden(i))
        txt = (f"全 {s['全部']} 件（容量あり {s['容量あり']}・不明 {s['不明']}・自分で入れた {s['利用者']}）"
               f"　表示 {shown} 件　{self.path}")
        if self.changed:
            txt = "保存していない変更があります。　" + txt
        elif saved:
            txt = "保存しました。　" + txt
        self.lbl.setText(txt)


def open_editor(parent=None, focus_model="", focus_id="", path=None) -> bool:
    """表の窓を開く。保存したら True。"""
    dlg = MotorCapacityDialog(parent, path=path, focus_model=focus_model, focus_id=focus_id)
    return bool(dlg.exec())
