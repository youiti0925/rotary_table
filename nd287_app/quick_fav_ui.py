# -*- coding: utf-8 -*-
"""お気に入り（効率モード・quick_send）を、後から変える・複製する窓。2026-12-25 ゆうさん「どっちもうまくカスタマイズできたら」。

変えられるもの: 名前・種類（制御装置つき／パラメータ＋プログラムだけ）・パラメータ（送らない番号・値を変える番号）・
プログラム（分け方・動かし方の4つの数）。保存は設定の quick_favs だけ（機械には何もしない）。
測定条件（刻み・範囲・再現の箇所と回数）・クランプ・待ち時間も、このお気に入りの中だけで変えられる（型式の登録は書き換えない）。
"""
from __future__ import annotations

import re

from PySide6 import QtCore, QtWidgets

from . import quick_send
from .quick_send import MODE_PARAMS, MODE_UNIT

PART_KEYS = ("fanuc_clamp_wheel", "fanuc_clamp_worm", "fanuc_clamp_repeat")
CHOICES = (("", "自動（前回と同じ）"), ("one", "1本"), ("two", "別々に2本"), ("division", "分割だけ"), ("repeat", "再現性だけ"))
PROG_LABELS = (("fanuc_preswing", "前振り（°）", 10.0), ("fanuc_swing_dwell_sec", "振ったあとの待ち（秒）", 1.0),
               ("fanuc_dwell_sec", "測る位置で止まる時間（秒）", 1.0), ("fanuc_reset_swing", "初めのバックラッシ消しの振り（°）", 10.0),
               ("fanuc_clamp_dwell_sec", "クランプのあとの待ち（秒）", 1.0), ("fanuc_unclamp_dwell_sec", "アンクランプのあとの待ち（秒）", 1.0))
# 測定条件（お気に入りの中だけの値。型式の登録は書き換えない）: (キー, 名前, 既定, 小数, 範囲)
COND_LABELS = (("wheel_pitch", "ホイール刻み（°）", 10.0, 4, (0.0001, 360.0)), ("wheel_start", "分割の始め（°）", 0.0, 3, (-720.0, 720.0)),
               ("wheel_end", "分割の終わり（°）", 360.0, 3, (-720.0, 720.0)), ("worm_pitch", "ウォーム刻み（°）", 1.0, 4, (0.0, 360.0)),
               ("worm_range", "ウォーム範囲（°）", 5.0, 3, (0.0, 360.0)), ("rep_n", "再現の箇所数", 4, 0, (1, 100)),
               ("repeats", "再現の回数", 7, 0, (1, 100)), ("rep_start", "再現の始め（°）", 0.0, 3, (-720.0, 720.0)),
               ("rep_end", "再現の終わり（°）", 360.0, 3, (-720.0, 720.0)))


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
        self.lst.setMinimumWidth(160)
        self.lst.setMaximumWidth(260)
        self.lst.currentRowChanged.connect(self._show)
        lay.addWidget(self.lst)
        right = QtWidgets.QVBoxLayout()
        lay.addLayout(right, 1)
        form = QtWidgets.QFormLayout()          # 項目が多いので、右の欄は窓の高さに収まらないとき中で巻き取る（ボタンは下に常に見える）
        self.e_name = QtWidgets.QLineEdit()
        form.addRow("名前", self.e_name)
        self.r_unit = QtWidgets.QRadioButton("制御装置つき")
        self.r_params = QtWidgets.QRadioButton("パラメータ＋プログラムだけ")
        form.addRow("種類", self.r_unit)
        form.addRow("", self.r_params)
        kind_note = QtWidgets.QLabel("制御装置つき＝号機と軸も覚えた物に決めます。パラメータ＋プログラムだけ＝つないだ機械と軸に合わせます"
                                     "（電圧・アンプ容量が合わなければ止めます）。")
        kind_note.setWordWrap(True)
        form.addRow("", kind_note)
        self.e_skip = QtWidgets.QLineEdit()
        self.e_skip.setPlaceholderText("例: 1851, 1852")
        form.addRow("パラメータ: 送らない番号（機械の今の値のまま）", self.e_skip)
        self.e_over = QtWidgets.QLineEdit()
        self.e_over.setPlaceholderText("例: 2084=3")
        form.addRow("パラメータ: 値を変える（製品データにある番号だけ）", self.e_over)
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
        self.c_clamp = QtWidgets.QComboBox()
        for t, v in (("登録のまま", None), ("クランプする", True), ("クランプしない", False)):
            self.c_clamp.addItem(t, v)
        form.addRow("プログラム: クランプ", self.c_clamp)
        self.e_cm = QtWidgets.QLineEdit()
        self.e_cm.setPlaceholderText("例: M41（空＝号機・軸の表のまま）")
        form.addRow("クランプのM番号", self.e_cm)
        self.e_um = QtWidgets.QLineEdit()
        self.e_um.setPlaceholderText("例: M23")
        form.addRow("アンクランプのM番号", self.e_um)
        self.c_parts = QtWidgets.QComboBox()                  # クランプする系列（登録のまま／ホイール・ウォーム・再現の組み合わせ）
        for t, v in (("登録のまま", None), ("ホイール・再現（ウォームはしない）", (True, False, True)),
                     ("ホイールだけ", (True, False, False)), ("ホイール・ウォーム・再現（全部）", (True, True, True)),
                     ("ウォームだけ", (False, True, False))):
            self.c_parts.addItem(t, v)
        form.addRow("クランプする所", self.c_parts)
        self.cp, self.cp_on = {}, {}
        for key, label, d, dec, (lo, hi) in COND_LABELS:
            row = QtWidgets.QHBoxLayout()
            on = QtWidgets.QCheckBox("変える")
            sp = QtWidgets.QDoubleSpinBox()
            sp.setDecimals(dec)
            sp.setRange(lo, hi)
            sp.setValue(d)
            sp.setEnabled(False)
            on.toggled.connect(sp.setEnabled)
            row.addWidget(on)
            row.addWidget(sp, 1)
            form.addRow("測定条件: " + label, row)
            self.cp[key], self.cp_on[key] = sp, on
        self._form_w = QtWidgets.QWidget()
        self._form_w.setLayout(form)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setWidget(self._form_w)
        scroll.setMinimumHeight(120)
        right.addWidget(scroll, 1)
        note = QtWidgets.QLabel("測定条件は、このお気に入りの中だけの値です（型式の登録は書き換えません）。「変える」を付けない欄は登録のままです。")
        note.setWordWrap(True)
        right.addWidget(note)
        self.lbl = QtWidgets.QLabel("")
        self.lbl.setWordWrap(True)
        self.lbl.setStyleSheet("color:#b91c1c; font-weight:bold;")
        right.addWidget(self.lbl)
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
        self.resize(min(max(self.sizeHint().width(), 820), 1100), min(self.sizeHint().height() + 40, 620))
        self._fill()

    def _fill(self, select=0):
        self.lst.blockSignals(True)
        self.lst.clear()
        for f in quick_send.favs(self.settings):
            self.lst.addItem(f["name"])                  # 種類は右の「種類」に出る（左は幅が狭く切れるので名前だけ）
        self.lst.blockSignals(False)
        self._cur = -1
        if self.lst.count():
            self.lst.setCurrentRow(max(0, min(select, self.lst.count() - 1)))
            self._show(self.lst.currentRow())
        else:
            self._enable(False)

    def _enable(self, on):
        for w in (self.e_name, self.r_unit, self.r_params, self.e_skip, self.e_over, self.c_choice, self.c_clamp, self.e_cm, self.e_um,
                  self.b_save, self.b_dup, self.b_del):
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
        self.c_clamp.setCurrentIndex(max(0, self.c_clamp.findData(prog.get("fanuc_clamp_enabled"))))
        self.e_cm.setText(str(prog.get("fanuc_clamp_mcode") or ""))
        _pk = tuple(prog[k] for k in PART_KEYS) if all(k in prog for k in PART_KEYS) else None
        self.c_parts.setCurrentIndex(max(0, self.c_parts.findData(_pk)))
        self.e_um.setText(str(prog.get("fanuc_unclamp_mcode") or ""))
        cond = o.get("cond") or {}
        for key, _l, d, _dec, _r in COND_LABELS:
            self.cp_on[key].setChecked(key in cond)
            self.cp[key].setValue(float(cond.get(key, d)))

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
        if self.c_clamp.currentData() is not None:
            prog["fanuc_clamp_enabled"] = bool(self.c_clamp.currentData())
        if self.c_parts.currentData() is not None:
            for k, v in zip(PART_KEYS, self.c_parts.currentData()):
                prog[k] = bool(v)
        for key, w in (("fanuc_clamp_mcode", self.e_cm), ("fanuc_unclamp_mcode", self.e_um)):
            t = w.text().strip().upper()
            if t:
                if not re.fullmatch(r"M\d{1,3}", t):
                    self.lbl.setText(f"「{t}」は M と数字の形（例 M41）で入れてください")
                    return None
                prog[key] = t
        if prog:
            opts["prog"] = prog
        cond = {k: (int(self.cp[k].value()) if k in ("rep_n", "repeats") else self.cp[k].value())
                for k in self.cp if self.cp_on[k].isChecked()}
        if cond:
            opts["cond"] = cond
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
