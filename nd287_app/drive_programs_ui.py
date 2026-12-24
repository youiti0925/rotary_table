# -*- coding: utf-8 -*-
"""駆動装置のプログラム表を編集する窓（2026-12-15 設計 §5-2）。はじめてモードの「機械に入れる」の頁と編集画面の両方から同じ窓を開く。
直せるのは管理者（名前＋パスワード）だけ。見るのは誰でも。貼り付け・CSV の取り込み・書き出し。保存の前に「足す・変わる・消える」を見せ、
落とす行は理由つきで知らせる（黙って落とさない）。変えた行は履歴（足すだけ）に残す。"""
from __future__ import annotations

import csv
import datetime

from PySide6 import QtWidgets

from . import drive_programs as DP
from . import easy_steps_store as S
from . import shared_sync


def _now():
    return datetime.datetime.now().strftime("%Y-%m-%dT%H:%M")


class DriveProgramsDialog(QtWidgets.QDialog):
    def __init__(self, settings, app_dir=None, who="", parent=None):
        super().__init__(parent)
        self.settings, self.app_dir, self.who = settings or {}, app_dir, (who or "").strip()
        self.pc = shared_sync.pc_name()
        self.file = DP.path(self.settings, app_dir)
        self.setWindowTitle("駆動装置のプログラム表")
        lay = QtWidgets.QVBoxLayout(self)
        self.lb = QtWidgets.QLabel()
        self.lb.setWordWrap(True)
        lay.addWidget(self.lb)
        self.tb = QtWidgets.QTableWidget(0, 3)
        self.tb.setHorizontalHeaderLabels(list(DP.HEADER))
        self.tb.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(self.tb, 1)
        self.lb_msg = QtWidgets.QLabel()
        self.lb_msg.setWordWrap(True)
        lay.addWidget(self.lb_msg)
        row = QtWidgets.QHBoxLayout()
        self.b_admin = QtWidgets.QPushButton("直す（管理者）")
        self.b_admin.clicked.connect(self.ask_admin)
        self.b_paste = QtWidgets.QPushButton("貼り付け（Excel）")
        self.b_paste.clicked.connect(self.paste_clipboard)
        self.b_import = QtWidgets.QPushButton("CSVを取り込む…")
        self.b_import.clicked.connect(self.import_csv)
        self.b_export = QtWidgets.QPushButton("書き出す…")
        self.b_export.clicked.connect(self.export_csv)
        self.b_save = QtWidgets.QPushButton("保存")
        self.b_save.clicked.connect(lambda: self.save())      # 信号の bool を confirm に入れない（入れると確認が抜ける）
        self.b_close = QtWidgets.QPushButton("閉じる")
        self.b_close.clicked.connect(self.reject)
        row2 = QtWidgets.QHBoxLayout()                  # 大きい字でも 1024 幅に入るよう2段に分ける
        for b in (self.b_admin, self.b_paste):
            row.addWidget(b)
        row.addStretch(1)
        for b in (self.b_import, self.b_export):
            row2.addWidget(b)
        row2.addStretch(1)
        row2.addWidget(self.b_save)
        row2.addWidget(self.b_close)
        lay.addLayout(row)
        lay.addLayout(row2)
        self.resize(680, 460)
        self.old = DP.load(self.file, builtin=True)
        self.fill(self.old)
        self._apply_enabled()

    def fill(self, rows):
        n = max(len(rows) + 5, 8)
        self.tb.setRowCount(n)
        for i in range(n):
            vals = (rows[i]["area"], str(rows[i]["number"]), rows[i]["cond"]) if i < len(rows) else ("", "", "")
            for c, v in enumerate(vals):
                self.tb.setItem(i, c, QtWidgets.QTableWidgetItem(v))

    def table_rows(self):
        out = []
        for i in range(self.tb.rowCount()):
            g = lambda c: (self.tb.item(i, c).text() if self.tb.item(i, c) else "")
            out.append({"area": g(0), "number": g(1), "cond": g(2)})
        return out

    def _apply_enabled(self):
        can = bool(self.who)
        self.tb.setEditTriggers(QtWidgets.QAbstractItemView.AllEditTriggers if can else QtWidgets.QAbstractItemView.NoEditTriggers)
        for b in (self.b_paste, self.b_import, self.b_save):
            b.setEnabled(can)
        self.b_admin.setVisible(not can)
        self.lb.setText(("エリアは %s のどれか。番号は数字（例 9001）。直せるのは管理者だけです。" % "／".join(DP.AREAS))
                        + ("" if not can else "（直す人: %s）" % self.who))

    def ask_admin(self):
        name, ok = QtWidgets.QInputDialog.getText(self, "管理者", "名前:")
        if not ok:
            return False
        pw, ok = QtWidgets.QInputDialog.getText(self, "管理者", "パスワード:", QtWidgets.QLineEdit.Password)
        if not ok:
            return False
        if S.check_admin(self.settings, pw, name):
            self.who = name.strip()
            self._apply_enabled()
            return True
        QtWidgets.QMessageBox.warning(self, "管理者", "名前かパスワードが違います。")
        return False

    # ------------------------------------------------------------------ 出し入れ
    def paste_clipboard(self):
        self.load_text(QtWidgets.QApplication.clipboard().text())

    def load_text(self, text):
        rows = DP.parse_paste(text)
        if not rows:
            self.lb_msg.setText("貼り付ける中身がありません（エリア・番号・測定条件を、Excel でコピーしてください）。")
            return
        self.fill(rows)
        self.lb_msg.setText("%d 行を表に入れました。まだ保存していません。" % len(rows))

    def import_csv(self):
        f, _ = QtWidgets.QFileDialog.getOpenFileName(self, "CSVを取り込む", "", "CSV (*.csv *.txt)")
        if f:
            raw = open(f, "rb").read()
            for enc in ("utf-8-sig", "cp932"):
                try:
                    self.load_text(raw.decode(enc))
                    return
                except UnicodeDecodeError:
                    continue

    def export_csv(self):
        f, _ = QtWidgets.QFileDialog.getSaveFileName(self, "書き出す", DP.FILE, "CSV (*.csv)")
        if f:
            DP.save(f, DP.clean(self.table_rows()))

    def plan(self):
        """(整えた行, 落とす理由, 足す, 変わる, 消える)"""
        new, problems = DP.check(self.table_rows())
        added, changed, removed = DP.diff(self.old, new)
        return new, problems, added, changed, removed

    def save(self, confirm=True):
        if not self.who:
            return False
        new, problems, added, changed, removed = self.plan()
        if not (added or changed or removed) and not problems:
            self.lb_msg.setText("変えた所はありません。")
            return False
        if confirm:
            msg = "足す %d 行・変わる %d 行・消える %d 行です。保存しますか？" % (len(added), len(changed), len(removed))
            if problems:
                msg += "\n\n次の行は入れません:\n" + "\n".join(problems)
            if QtWidgets.QMessageBox.question(self, "保存", msg) != QtWidgets.QMessageBox.Yes:
                return False
        try:
            DP.save(self.file, new)
            DP.append_history(DP.history_path(self.settings, self.app_dir), self.old, new, self.who, self.pc, _now())
        except OSError as e:
            self.lb_msg.setText("保存できませんでした: %s" % e)
            return False
        self.old = new
        self.fill(new)
        self.lb_msg.setText("保存しました（足す %d・変わる %d・消える %d）。" % (len(added), len(changed), len(removed)))
        return True
