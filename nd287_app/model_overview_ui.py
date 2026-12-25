# -*- coding: utf-8 -*-
"""型式ごとの登録を1枚で見る窓（案11）。読むだけ。「まだ」を押すと、その型式の登録の窓が開く。"""
from PySide6 import QtCore, QtWidgets

from . import kind_conditions as K
from . import kind_runtime as KR
from . import model_overview as MO


class ModelOverviewDialog(QtWidgets.QDialog):
    def __init__(self, parent=None, settings=None, model="", open_register=None):
        super().__init__(parent)
        self.settings = settings if settings is not None else {}
        self.open_register = open_register               # open_register(型式) → 登録の窓
        self._tl_nofoot = True                           # 下の帯に置くボタンは無い（登録の札は中身）。上の帯と枠だけ当てる
        self.setWindowTitle("型式ごとの登録（1枚で見る）")
        self.setMinimumSize(640, 380)
        self.resize(780, 360)
        lay = QtWidgets.QVBoxLayout(self)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("型式"))
        self.e_model = QtWidgets.QLineEdit(model)
        self.e_model.editingFinished.connect(self.refresh)
        top.addWidget(self.e_model, 1)
        b = QtWidgets.QPushButton("見る")
        b.clicked.connect(self.refresh)
        top.addWidget(b)
        lay.addLayout(top)
        self.lbl_sum = QtWidgets.QLabel("")
        self.lbl_sum.setStyleSheet("font-weight:900;")
        lay.addWidget(self.lbl_sum)
        self.grid_w = QtWidgets.QWidget()
        self.grid = QtWidgets.QGridLayout(self.grid_w)
        self.grid.setSpacing(6)
        lay.addWidget(self.grid_w)
        self.lbl_plan = QtWidgets.QLabel("")
        self.lbl_plan.setWordWrap(True)
        lay.addWidget(self.lbl_plan)
        self.lbl_std = QtWidgets.QLabel("")
        self.lbl_std.setWordWrap(True)
        lay.addWidget(self.lbl_std)
        lay.addStretch(1)
        self.cells = {}
        self.refresh()

    def _standard(self, model):
        try:
            from . import model_standard as MS
            rec = MS.lookup(model)
            return ("型式の標準の製品データ: " + MS.label(rec)) if rec else "型式の標準の製品データ: まだ登録がありません"
        except Exception:
            return ""

    def refresh(self):
        model = self.e_model.text().strip()
        try:
            table = KR.load_table(self.settings, None, create=False)
        except Exception:
            table = {}
        ov = MO.overview(table, model, standard=self._standard(model) if model else "")
        self.ov = ov
        while self.grid.count():
            it = self.grid.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        self.cells = {}
        if not model:
            self.lbl_sum.setText("型式を入れると、登録の有無が1枚で見えます。")
            self.lbl_plan.setText("")
            self.lbl_std.setText("")
            return
        self.lbl_sum.setText(f"{model}　{MO.summary_line(ov)}")
        for c, kind in enumerate(K.KINDS, start=1):
            h = QtWidgets.QLabel(KR.label(kind))
            h.setStyleSheet("font-weight:700;")
            self.grid.addWidget(h, 0, c)
        for r, row in enumerate(ov["rows"], start=1):
            self.grid.addWidget(QtWidgets.QLabel(row["axis"]), r, 0)
            for c, cell in enumerate(row["cells"], start=1):
                if cell["done"]:
                    w = QtWidgets.QLabel("✓ " + "・".join(cell["names"]))
                    w.setStyleSheet("background:#E3F4EA; color:#16864C; padding:6px; border-radius:6px; font-weight:700;")
                else:
                    w = QtWidgets.QPushButton("まだ（押すと登録）")
                    w.setStyleSheet("background:#FFF3CF; color:#7A5200; padding:6px; border:1px solid #E0B040; border-radius:6px; font-weight:700;")
                    w.clicked.connect(lambda _c=False: self._register())
                self.grid.addWidget(w, r, c)
                self.cells[(row["axis"], cell["kind"])] = w
        self.lbl_plan.setText("測る予定\n" + "\n".join(ov["plan"]))
        self.lbl_std.setText(ov["standard"])

    def _register(self):
        if self.open_register is not None:
            self.open_register(self.e_model.text().strip())
            self.refresh()
