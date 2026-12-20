# -*- coding: utf-8 -*-
"""機械に増えた古い測定プログラムの片付け（2026-12-05 利用者: 増える一方なので、アプリが作ったものは消せるように）。

一覧は、つないだときに取った控えから作る（読むだけ）。消すのは、人がチェックして［消す］を押し、
確かめの窓で［消す］を選んだときだけ。1本ずつ、ヘルパーが頭を機械から読み直してアプリが作ったものと確かめてから消す。
手で作ったものは一覧に出さないし、頼まれても消さない。
"""
from PySide6 import QtCore, QtWidgets


class LeftoverDialog(QtWidgets.QDialog):
    """items: [{"number","name","comment"}]。run(items, done): 機械で消す下請け（裏で動かして done(結果) を呼ぶ）。"""

    def __init__(self, parent, items, run, *, confirm=None):
        super().__init__(parent)
        self.setWindowTitle("古い測定プログラムの片付け")
        self._items = list(items)
        self._run = run
        self._confirm = confirm or self._ask
        self.results = None
        v = QtWidgets.QVBoxLayout(self)
        intro = QtWidgets.QLabel(
            "前にこのアプリが作った測定プログラムが、機械に残っています。\n（いま送る番号のものは出していません）\n"
            "消すものにチェックして［消す］を押してください。手で作ったプログラムは、ここには出ません。\n"
            "消すプログラムが機械で選ばれているときは、先に別のプログラムを選んでから消します。\n"
            "消す前の中身は、つないだときに取った控え（機械のプログラム一覧ごと）に入っています。")
        intro.setWordWrap(True)
        v.addWidget(intro)
        self.checks = []
        for it in self._items:
            ck = QtWidgets.QCheckBox(f"O{int(it['number']):04d}（{it.get('comment') or ''}）")
            ck.setChecked(True)
            v.addWidget(ck)
            self.checks.append((it, ck))
        if not self._items:
            v.addWidget(QtWidgets.QLabel("片付けるものはありません。"))
        self.lbl = QtWidgets.QLabel("")
        self.lbl.setWordWrap(True)
        v.addWidget(self.lbl)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        self.b_delete = QtWidgets.QPushButton("消す")
        self.b_delete.setEnabled(bool(self._items))
        self.b_delete.clicked.connect(self.delete_checked)
        self.b_close = QtWidgets.QPushButton("閉じる")
        self.b_close.clicked.connect(self.accept)
        row.addWidget(self.b_delete)
        row.addWidget(self.b_close)
        v.addLayout(row)

    def chosen(self):
        return [it for it, ck in self.checks if ck.isChecked()]

    def _ask(self, items):
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Warning)
        box.setWindowTitle("プログラムを消す")
        box.setText("機械の " + "・".join(f"O{int(i['number']):04d}" for i in items) + " を消します。\n"
                    "消す前の中身は控えに入っています。よろしいですか？")
        yes = box.addButton("消す", QtWidgets.QMessageBox.AcceptRole)
        no = box.addButton("やめる", QtWidgets.QMessageBox.RejectRole)
        box.setDefaultButton(no)
        box.exec()
        return box.clickedButton() is yes

    def delete_checked(self):
        items = self.chosen()
        if not items:
            self.lbl.setText("消すものにチェックがありません。")
            return
        if not self._confirm(items):
            self.lbl.setText("やめました（何も消していません）。")
            return
        self.b_delete.setEnabled(False)
        self.lbl.setText("消しています…（機械は動かしません）")
        self._run(items, self._done)

    @QtCore.Slot(object)
    def _done(self, res):
        if isinstance(res, dict) and res.get("__error__"):
            self.lbl.setText("消せませんでした: " + str(res["__error__"]))
            self.b_delete.setEnabled(True)
            return
        self.results = list(res or [])
        lines = [("✓ " if r["ok"] else "✗ ") + f"O{int(r['number']):04d} {r['text']}" for r in self.results]
        self.lbl.setText("\n".join(lines))
        gone = {r["number"] for r in self.results if r["ok"]}
        for it, ck in self.checks:
            if it["number"] in gone:
                ck.setChecked(False)
                ck.setEnabled(False)
        self.b_delete.setEnabled(any(ck.isEnabled() for _it, ck in self.checks))
