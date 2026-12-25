# -*- coding: utf-8 -*-
"""クランプ分割の欄（頁の中に置く部品。窓・確認は出さない。2026-12-25 利用者 RTH-522「初めてモードでもクランププログラムできない」）。

登録の条件にクランプがあれば、初めからその値が入った状態で出る（wizard_programs.make_plan の plan["clamp_cfg"]）。
人が変えたら values() を make_plan(overrides=) へ渡す（お気に入り・登録・設定より後に重なる）。"""
from PySide6 import QtCore, QtWidgets

PART_KEYS = (("ホイール", "fanuc_clamp_wheel"), ("ウォーム", "fanuc_clamp_worm"), ("再現", "fanuc_clamp_repeat"))
KEYS = ("fanuc_clamp_enabled", "fanuc_clamp_mcode", "fanuc_unclamp_mcode", "fanuc_clamp_dwell_sec", "fanuc_unclamp_dwell_sec") + tuple(k for _n, k in PART_KEYS)
DEFAULTS = {"fanuc_clamp_enabled": False, "fanuc_clamp_mcode": "", "fanuc_unclamp_mcode": "",
            "fanuc_clamp_dwell_sec": 1.0, "fanuc_unclamp_dwell_sec": 1.0,
            "fanuc_clamp_wheel": True, "fanuc_clamp_worm": False, "fanuc_clamp_repeat": True}      # 初めはホイール・再現（ウォームはしない）


def normalize_m(text, default):
    """入れた字 → 'M41'。空・読めない字は default（M番号は号機・軸ごと。M10 などを黙って入れない）。"""
    t = "".join(str(text or "").upper().split())
    if t.isdigit():
        t = "M" + t
    return t if (t[:1] == "M" and t[1:].isdigit()) else default


class ClampBox(QtWidgets.QGroupBox):
    """［クランプ分割］のチェック＋クランプ/アンクランプのM番号＋それぞれのあとの待ち（秒）。変えたら edited(dict) を出す。"""
    edited = QtCore.Signal(dict)

    def __init__(self, cfg=None, parent=None, compact=False):
        super().__init__("" if compact else "クランプ分割（各測定点で クランプ → 読取 → アンクランプ）", parent)
        self.setStyleSheet("QGroupBox{font-size:15px; font-weight:bold;} QLabel,QCheckBox,QLineEdit,QDoubleSpinBox{font-size:16px; font-weight:normal;}")
        lay = QtWidgets.QGridLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setHorizontalSpacing(8)
        self.chk = QtWidgets.QCheckBox("クランプ分割にする")
        self.e_c = QtWidgets.QLineEdit()
        self.e_u = QtWidgets.QLineEdit()
        for e in (self.e_c, self.e_u):
            e.setMaximumWidth(70)
        self.s_c = QtWidgets.QDoubleSpinBox()
        self.s_u = QtWidgets.QDoubleSpinBox()
        for s in (self.s_c, self.s_u):
            s.setRange(0.0, 30.0)
            s.setDecimals(2)
            s.setSingleStep(0.5)
            s.setSuffix(" 秒")
        self.lbl_note = QtWidgets.QLabel("")              # 欄の横の一行: 番号の出どころ／未登録（窓は出さない）
        self.lbl_note.setWordWrap(True)
        self.chk_part = {}
        for name, key in PART_KEYS:
            self.chk_part[key] = QtWidgets.QCheckBox(name)
        if compact:                                       # はじめてモードの送る頁: 3行にまとめる（1画面に収める。2026-12-26 の絵）
            self.chk.setText("クランプ分割にする（各測定点で クランプ → 読取 → アンクランプ）")
            self.setStyleSheet("QGroupBox{border:1px solid #c3cfe6; border-radius:8px; margin:0; padding:0;}"
                               " QLabel,QCheckBox,QLineEdit,QDoubleSpinBox{font-size:15px; font-weight:normal;}")
            lay.setVerticalSpacing(3)
            lay.addWidget(self.chk, 0, 0, 1, 9)
            for col, w in enumerate((QtWidgets.QLabel("クランプ"), self.e_c, QtWidgets.QLabel("待ち"), self.s_c,
                                     QtWidgets.QLabel("アンクランプ"), self.e_u, QtWidgets.QLabel("待ち"), self.s_u)):
                lay.addWidget(w, 1, col)
            row = QtWidgets.QHBoxLayout()
            row.setSpacing(16)
            row.addWidget(QtWidgets.QLabel("クランプする所"))
            for cb in self.chk_part.values():
                row.addWidget(cb)
            row.addStretch(1)
            lay.addLayout(row, 2, 0, 1, 9)
            lay.addWidget(self.lbl_note, 3, 0, 1, 9)
            lay.setColumnStretch(8, 1)
        else:
            lay.addWidget(self.chk, 0, 0, 1, 6)
            lay.addWidget(QtWidgets.QLabel("クランプ"), 1, 0)
            lay.addWidget(self.e_c, 1, 1)
            lay.addWidget(QtWidgets.QLabel("のあと待つ"), 1, 2)
            lay.addWidget(self.s_c, 1, 3)
            lay.addWidget(QtWidgets.QLabel("アンクランプ"), 2, 0)
            lay.addWidget(self.e_u, 2, 1)
            lay.addWidget(QtWidgets.QLabel("のあと待つ"), 2, 2)
            lay.addWidget(self.s_u, 2, 3)
            lay.addWidget(QtWidgets.QLabel("クランプする所"), 3, 0)
            for i, cb in enumerate(self.chk_part.values()):
                lay.addWidget(cb, 3, 1 + i)
            lay.addWidget(self.lbl_note, 4, 0, 1, 6)
            lay.setColumnStretch(5, 1)
        self.set_values(cfg or DEFAULTS)
        self.chk.toggled.connect(self._changed)
        for e in (self.e_c, self.e_u):
            e.editingFinished.connect(self._changed)
        for s in (self.s_c, self.s_u):
            s.editingFinished.connect(self._changed)
        for cb in self.chk_part.values():
            cb.toggled.connect(self._changed)

    def set_values(self, cfg):
        c = dict(DEFAULTS, **(cfg or {}))
        for w in (self.chk, self.e_c, self.e_u, self.s_c, self.s_u, *self.chk_part.values()):
            w.blockSignals(True)
        self.chk.setChecked(bool(c["fanuc_clamp_enabled"]))
        self.e_c.setText(str(c["fanuc_clamp_mcode"]))
        self.e_u.setText(str(c["fanuc_unclamp_mcode"]))
        self.s_c.setValue(float(c["fanuc_clamp_dwell_sec"]))
        self.s_u.setValue(float(c["fanuc_unclamp_dwell_sec"]))
        for key, cb in self.chk_part.items():
            cb.setChecked(bool(c[key]))
        for w in (self.chk, self.e_c, self.e_u, self.s_c, self.s_u, *self.chk_part.values()):
            w.blockSignals(False)
        src, block = str(c.get("_source") or ""), str(c.get("_block") or "")
        if block:
            self.lbl_note.setText("⚠ " + block)
            self.lbl_note.setStyleSheet("color:#b91c1c; font-weight:bold; font-size:15px;")
        else:
            self.lbl_note.setText(src)
            self.lbl_note.setStyleSheet("color:#92400e; font-size:14px;")
        self.lbl_note.setVisible(bool(src or block))
        self.e_c.setPlaceholderText("未登録" if not c["fanuc_clamp_mcode"] else "")
        self.e_u.setPlaceholderText("未登録" if not c["fanuc_unclamp_mcode"] else "")

    def values(self):
        return {"fanuc_clamp_enabled": self.chk.isChecked(),
                "fanuc_clamp_mcode": normalize_m(self.e_c.text(), DEFAULTS["fanuc_clamp_mcode"]),
                "fanuc_unclamp_mcode": normalize_m(self.e_u.text(), DEFAULTS["fanuc_unclamp_mcode"]),
                "fanuc_clamp_dwell_sec": self.s_c.value(), "fanuc_unclamp_dwell_sec": self.s_u.value(),
                **{k: cb.isChecked() for k, cb in self.chk_part.items()}}

    def _changed(self, *_a):
        self.edited.emit(self.values())
