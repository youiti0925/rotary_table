# -*- coding: utf-8 -*-
"""お気に入り（効率モード・quick_send）を、後から変える・複製する窓。2026-12-25 ゆうさん「どっちもうまくカスタマイズできたら」。

変えられるもの: 名前・種類（制御装置つき／パラメータ＋プログラムだけ）・パラメータ（送らない番号・値を変える番号）・
プログラム（分け方・動かし方の4つの数）。保存は設定の quick_favs だけ（機械には何もしない）。
プログラムの刻み・回数・範囲は、主画面の測定条件（登録）が元なので、ここでは変えない（登録を直す）。
"""
from __future__ import annotations

import re

from PySide6 import QtCore, QtWidgets

from . import quick_send
from .quick_send import MODE_PARAMS, MODE_UNIT

CHOICES = (("", "自動（前回と同じ）"), ("one", "1本"), ("two", "別々に2本"), ("division", "分割だけ"), ("repeat", "再現性だけ"))
PROG_LABELS = (("fanuc_preswing", "前振り（°）", 10.0), ("fanuc_swing_dwell_sec", "振ったあとの待ち（秒）", 1.0),
               ("fanuc_dwell_sec", "測る位置で止まる時間（秒）", 1.0), ("fanuc_reset_swing", "初めのバックラッシ消しの振り（°）", 10.0))


def parse_numbers(text):
    """「1851, 1852」→ [1851, 1852]。数字でない物があれば ValueError。"""
    out = []
    for w in re.split(r"[,\s、，]+", str(text or "").strip()):
        if w:
            if not w.isdigit():
                raise ValueError(w)
            out.append(int(w))
    return out


def parse_over(text):
    """「1851=100, 2084=3」→ {1851: "100", 2084: "3"}。"""
    out = {}
    for w in re.split(r"[,\s、，]+", str(text or "").strip()):
        if w:
            m = re.fullmatch(r"(\d+)=(\S+)", w)
            if not m:
                raise ValueError(w)
            out[int(m.group(1))] = m.group(2)
    return out


class FavoriteEditDialog(QtWidgets.QDialog):
    def __init__(self, parent, settings, save):
        super().__init__(parent)
        self.settings, self._save = settings, save
        self.setWindowTitle("お気に入りを変える・複製")
        self._cur = -1
        lay = QtWidgets.QHBoxLayout(self)
        self.lst = QtWidgets.QListWidget()
        self.lst.setMinimumWidth(240)
        self.lst.currentRowChanged.connect(self._show)
        lay.addWidget(self.lst)
        right = QtWidgets.QVBoxLayout()
        lay.addLayout(right, 1)
        form = QtWidgets.QFormLayout()
        self.e_name = QtWidgets.QLineEdit()
        form.addRow("名前", self.e_name)
        self.r_unit = QtWidgets.QRadioButton("制御装置つき（号機と軸も、覚えたものに決める）")
        self.r_params = QtWidgets.QRadioButton("パラメータ＋プログラムだけ（つないだ機械と軸に合わせる。電圧・アンプ容量が合わなければ止める）")
        form.addRow("種類", self.r_unit)
        form.addRow("", self.r_params)
        self.e_skip = QtWidgets.QLineEdit()
        self.e_skip.setPlaceholderText("例: 1851, 1852（送らない番号。機械の今の値のまま）")
        form.addRow("パラメータ: 送らない番号", self.e_skip)
        self.e_over = QtWidgets.QLineEdit()
        self.e_over.setPlaceholderText("例: 2084=3（製品データにある番号だけ差し替わります）")
        form.addRow("パラメータ: 値を変える", self.e_over)
        self.c_choice = QtWidgets.QComboBox()
        for k, t in CHOICES:
            self.c_choice.addItem(t, k)
        form.addRow("プログラム: 分け方", self.c_choice)
        self.sp, self.sp_on = {}, {}
        for key, label, d in PROG_LABELS:
            row = QtWidgets.QHBoxLayout()
            on = QtWidgets.QCheckBox("変える")
            sp = QtWidgets.QDoubleSpinBox()
            sp.setDecimals(2)
            sp.setRange(0.0, 360.0)
            sp.setValue(d)
            sp.setEnabled(False)
            on.toggled.connect(sp.setEnabled)
            row.addWidget(on)
            row.addWidget(sp, 1)
            form.addRow("プログラム: " + label, row)
            self.sp[key], self.sp_on[key] = sp, on
        right.addLayout(form)
        note = QtWidgets.QLabel("プログラムの刻み・回数・範囲は、主画面の測定条件（型式の登録）が元です。変えるときは登録を直してください。")
        note.setWordWrap(True)
        right.addWidget(note)
        self.lbl = QtWidgets.QLabel("")
        self.lbl.setWordWrap(True)
        self.lbl.setStyleSheet("color:#b91c1c; font-weight:bold;")
        right.addWidget(self.lbl)
        right.addStretch(1)
        bb = QtWidgets.QHBoxLayout()
        self.b_save = QtWidgets.QPushButton("保存")
        self.b_dup = QtWidgets.QPushButton("複製して別名で保存")
        self.b_del = QtWidgets.QPushButton("削除")
        self.b_close = QtWidgets.QPushButton("閉じる")
        for b in (self.b_save, self.b_dup, self.b_del):
            bb.addWidget(b)
        bb.addStretch(1)
        bb.addWidget(self.b_close)
        right.addLayout(bb)
        self.b_save.clicked.connect(self.save_current)
        self.b_dup.clicked.connect(self.duplicate_current)
        self.b_del.clicked.connect(self.delete_current)
        self.b_close.clicked.connect(self.accept)
        self._fill()

    def _fill(self, select=0):
        self.lst.blockSignals(True)
        self.lst.clear()
        for f in quick_send.favs(self.settings):
            self.lst.addItem(f["name"] + ("　［パラ＋プログラムだけ］" if f.get("mode") == MODE_PARAMS else "　［制御装置つき］"))
        self.lst.blockSignals(False)
        self._cur = -1
        if self.lst.count():
            self.lst.setCurrentRow(max(0, min(select, self.lst.count() - 1)))
            self._show(self.lst.currentRow())
        else:
            self._enable(False)

    def _enable(self, on):
        for w in (self.e_name, self.r_unit, self.r_params, self.e_skip, self.e_over, self.c_choice, self.b_save, self.b_dup, self.b_del):
            w.setEnabled(on)

    def _show(self, row):
        fs = quick_send.favs(self.settings)
        self.lbl.setText("")
        if not 0 <= row < len(fs):
            return self._enable(False)
        self._enable(True)
        self._cur = row
        f = fs[row]
        o = f.get("opts") or {}
        self.e_name.setText(f["name"])
        (self.r_params if f.get("mode") == MODE_PARAMS else self.r_unit).setChecked(True)
        self.e_skip.setText(", ".join(str(n) for n in o.get("skip") or []))
        self.e_over.setText(", ".join(f"{k}={v}" for k, v in (o.get("over") or {}).items()))
        self.c_choice.setCurrentIndex(max(0, self.c_choice.findData(o.get("prog_choice") or "")))
        prog = o.get("prog") or {}
        for key, _l, d in PROG_LABELS:
            self.sp_on[key].setChecked(key in prog)
            self.sp[key].setValue(float(prog.get(key, d)))

    def _collect(self):
        try:
            skip = parse_numbers(self.e_skip.text())
            over = parse_over(self.e_over.text())
        except ValueError as e:
            self.lbl.setText(f"「{e}」は読めません。番号は数字で、値を変えるときは 2084=3 の形で入れてください")
            return None
        opts = {}
        if skip:
            opts["skip"] = skip
        if over:
            opts["over"] = over
        if self.c_choice.currentData():
            opts["prog_choice"] = self.c_choice.currentData()
        prog = {k: self.sp[k].value() for k in self.sp if self.sp_on[k].isChecked()}
        if prog:
            opts["prog"] = prog
        return opts

    def save_current(self):
        opts = self._collect()
        if opts is None:
            return False
        ok = quick_send.update_fav(self.settings, self._cur, name=self.e_name.text().strip(),
                                   mode=MODE_PARAMS if self.r_params.isChecked() else MODE_UNIT, opts=opts)
        if not ok:
            self.lbl.setText("同じ名前があるか、名前が空です。名前を変えてください")
            return False
        self._save()
        self._fill(self._cur)
        return True

    def duplicate_current(self):
        opts = self._collect()
        if opts is None:
            return None
        name = self.e_name.text().strip()
        new = name + "（複製）"
        n = 2
        while any(f["name"] == new for f in quick_send.favs(self.settings)):
            new, n = f"{name}（複製{n}）", n + 1
        i = quick_send.duplicate_fav(self.settings, self._cur, new)
        if i is None:
            self.lbl.setText("複製できませんでした")
            return None
        quick_send.update_fav(self.settings, i, mode=MODE_PARAMS if self.r_params.isChecked() else MODE_UNIT, opts=opts)
        self._save()
        self._fill(i)
        self.e_name.selectAll()
        self.e_name.setFocus()            # 複製した物の名前をすぐ付け直せる（付け直して「保存」）
        return i

    def delete_current(self):
        quick_send.remove_fav(self.settings, self._cur)
        self._save()
        self._fill(self._cur)
