# -*- coding: utf-8 -*-
"""仮モーターをリストから選ぶ窓（通常の画面のかんたん作成から開く。中身は temp_motor.py。はじめてモードは頁の中に同じリストを出す）。"""
from PySide6 import QtCore, QtWidgets

from . import temp_motor as TM


class TempMotorDialog(QtWidgets.QDialog):
    """names（製品ごとの名前。1つか2つ）ごとにリストを出し、選んだ番号を返す（選ばなかった所は ""）。"""

    def __init__(self, parent, items, recent=(), names=("",), current=(), prefer=()):
        super().__init__(parent)
        self.setWindowTitle("仮モーターをリストから選ぶ")
        self.items, self.recent = list(items), list(recent or [])
        self.names = list(names) or [""]
        self.current = [str(x or "").strip() for x in current] + [""] * len(self.names)
        self.prefer = list(prefer) + [("", "")] * len(self.names)
        lay = QtWidgets.QVBoxLayout(self)
        head = QtWidgets.QLabel("製品のモーターの代わりに付けた、社内のモーターを選びます。モーターの銘板の型式（例 αiF4/5000）で探せます。\n"
                                "容量は、根拠のある表（モーター番号表）にあるものだけ出します。無いものは「容量不明」です。")
        head.setWordWrap(True)
        lay.addWidget(head)
        self.e_query = QtWidgets.QLineEdit()
        self.e_query.setPlaceholderText("型式か番号で絞る（例 4/5000・273）")
        self.e_query.setClearButtonEnabled(True)
        self.e_query.textChanged.connect(self._fill)
        lay.addWidget(self.e_query)
        self.lists = []
        for n in self.names:
            if n:
                lb = QtWidgets.QLabel(f"{n}に付けたモーター")
                lb.setStyleSheet("font-weight:bold;")
                lay.addWidget(lb)
            lst = QtWidgets.QListWidget()
            lst.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
            lst.itemDoubleClicked.connect(lambda _it: self.accept())
            lay.addWidget(lst, 1)
            self.lists.append(lst)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.button(QtWidgets.QDialogButtonBox.Ok).setText("この仮モーターにする")
        bb.button(QtWidgets.QDialogButtonBox.Cancel).setText("やめる")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._fill()
        self.resize(640, 420 if len(self.names) == 1 else 520)

    def _fill(self, *_a):
        q = self.e_query.text()
        for k, lst in enumerate(self.lists):
            keep = self._picked(k) or self.current[k]
            lst.blockSignals(True)
            lst.clear()
            cap, volt = self.prefer[k]
            for h, rows in TM.sections(self.items, self.recent, q, prefer_cap=cap, prefer_voltage=volt):
                it = QtWidgets.QListWidgetItem(f"── {h} ──")
                it.setFlags(QtCore.Qt.NoItemFlags)
                lst.addItem(it)
                for e in rows:
                    it = QtWidgets.QListWidgetItem(TM.label(e))
                    it.setData(QtCore.Qt.UserRole, e["no"])
                    lst.addItem(it)
                    if keep and e["no"] == keep:
                        lst.setCurrentItem(it)
            lst.blockSignals(False)
            if lst.currentItem() is not None:
                lst.scrollToItem(lst.currentItem(), QtWidgets.QAbstractItemView.PositionAtCenter)

    def _picked(self, k):
        it = self.lists[k].currentItem()
        return str(it.data(QtCore.Qt.UserRole) or "") if it is not None else ""

    def chosen(self):
        return [self._picked(k) for k in range(len(self.lists))]
