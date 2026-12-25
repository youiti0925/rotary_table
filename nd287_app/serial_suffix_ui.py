# -*- coding: utf-8 -*-
"""機番末尾の表（社内の表そのまま）。マスを押すと、その記号が機番の末尾に付く。
自動で決まった記号は最初から選ばれた状態で、押して選び直せる。複数は表の左から順に並べる。精度NGは -X の数字。"""
from PySide6 import QtCore, QtGui, QtWidgets

from . import serial_suffix as S

ROWS = [("driver", False, "駆動装置[K]\nアンクランプ"), ("driver", True, "駆動装置[K]\nクランプ[G]"),
        ("normal", False, "正規モータ\nアンクランプ"), ("normal", True, "正規モータ\nクランプ[G]"),
        ("temp", False, "仮モータ[I]\nアンクランプ"), ("temp", True, "仮モータ[I]\nクランプ[G]")]
# 列: (種類, 多軸の軸, 見出し)
COLUMNS = [("semi", 1, "セミクロ"), ("tilt", 1, "傾斜単品"), ("rotary", 1, "回転単品"),
           ("multi", 1, "多軸M"), ("multi", 2, "多軸2"), ("multi", 3, "多軸3"), ("multi", 4, "多軸4"),
           ("fixed", 1, "対向固定"), ("move", 1, "対向移動"), ("repair_in", 1, "修理受入"), ("repair_out", 1, "修理後"),
           ("close", 1, "クローズ"), ("tilt_set", 1, "傾斜完組"), ("rotary_set", 1, "回転完組"),
           ("tilt_set_after", 1, "傾斜完組\n慣らし後"), ("rotary_set_after", 1, "回転完組\n慣らし後")]
ON_STYLE = "background:#f2c200;color:#000;font-weight:bold;"
NA_STYLE = "background:#ddd;color:#999;"


class SuffixPicker(QtWidgets.QWidget):
    """表＋精度NGの数字。changed(末尾の文字列) を出す。"""
    changed = QtCore.Signal(str)
    decided = QtCore.Signal()          # one_click のとき、マスを1回押した（押せるマス）

    def __init__(self, parent=None, selection=None):
        super().__init__(parent)
        self.one_click = False         # True（別窓）: 押したマスで決定。すでに選ばれているマスは切り替えずそのまま決定
        self.sel = selection or S.Selection()
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.tbl = QtWidgets.QTableWidget(len(ROWS), len(COLUMNS))
        self.tbl.setHorizontalHeaderLabels([c[2] for c in COLUMNS])
        self.tbl.setVerticalHeaderLabels([r[2] for r in ROWS])
        self.tbl.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tbl.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        # 今のマス（キーボードの位置）の色を出さない。選んだマスだけ黄色（左上の K が選ばれたように見えた。写真の矛盾 C9）
        self.tbl.setFocusPolicy(QtCore.Qt.NoFocus)
        self.tbl.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.tbl.verticalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.tbl.cellClicked.connect(self._clicked)
        lay.addWidget(self.tbl, 1)
        bottom = QtWidgets.QHBoxLayout()
        self.lbl = QtWidgets.QLabel("")
        bottom.addWidget(self.lbl, 1)
        bottom.addWidget(QtWidgets.QLabel("精度NG（測り直した回数）"))
        self.spin_ng = QtWidgets.QSpinBox()
        self.spin_ng.setRange(0, 99)
        self.spin_ng.setValue(self.sel.ng)
        self.spin_ng.valueChanged.connect(self._ng)
        bottom.addWidget(self.spin_ng)
        lay.addLayout(bottom)
        self._fill()
        self._refresh()

    # ----- 字を列の幅に合わせる（はじめてモードの機番の頁。2026-12-25 ゆうさん「見えない」:
    #       列が 28px しか無く、見出し・マスの字が切れ、右の2列は横に動かさないと見えなかった）-----
    def enable_fit(self, max_pt=10.0, min_pt=5.0):
        """全部の列をいつも見える幅に並べ（横の棒は出さない）、字は列に入る一番大きい大きさにする。"""
        self._fit_range = (float(max_pt), float(min_pt))
        hh = self.tbl.horizontalHeader()
        hh.setMinimumSectionSize(8)
        hh.setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.tbl.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.tbl.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.tbl.verticalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.tbl.setWordWrap(False)
        self.tbl.setTextElideMode(QtCore.Qt.ElideNone)
        hh.setTextElideMode(QtCore.Qt.ElideNone)
        self.tbl.verticalHeader().setTextElideMode(QtCore.Qt.ElideNone)
        self.tbl.installEventFilter(self)
        self.fit_text()

    def eventFilter(self, obj, ev):
        if obj is self.tbl and ev.type() in (QtCore.QEvent.Resize, QtCore.QEvent.Show):
            QtCore.QTimer.singleShot(0, self.fit_text)
        return super().eventFilter(obj, ev)

    def _fit_texts(self):
        heads = [ln for c in range(self.tbl.columnCount()) for ln in self.tbl.horizontalHeaderItem(c).text().split("\n")]
        cells = [self.tbl.item(r, c).text() for r in range(self.tbl.rowCount()) for c in range(self.tbl.columnCount())]
        rows = [ln for r in range(self.tbl.rowCount()) for ln in self.tbl.verticalHeaderItem(r).text().split("\n")]
        return heads, cells, rows

    def fit_text(self):
        rng = getattr(self, "_fit_range", None)
        if rng is None:
            return
        try:
            tbl = self.tbl
            heads, cells, rows = self._fit_texts()
            n = tbl.columnCount()
            total = tbl.width() - 2 * tbl.frameWidth()
            pt = rng[0]
            while True:
                f = QtGui.QFont(tbl.font())
                f.setPointSizeF(pt)
                f.setBold(True)                                  # 見出し・選んだマスは太字。太字で入る大きさにする
                fm = QtGui.QFontMetricsF(f)
                vw = max(fm.horizontalAdvance(t) for t in rows) + 12
                need = max(fm.horizontalAdvance(t) for t in heads + cells) + 8
                if need * n + vw <= total or pt <= rng[1]:
                    break
                pt -= 0.5
            key = (pt, total)
            if key == getattr(self, "_fit_key", None):
                return
            self._fit_key = key
            f.setBold(False)
            tbl.setFont(f)
            tbl.horizontalHeader().setFont(f)
            tbl.verticalHeader().setFont(f)
            tbl.horizontalHeader().setStyleSheet("QHeaderView::section{padding:0px;}")
            tbl.verticalHeader().setStyleSheet("QHeaderView::section{padding:0px 2px;}")
            tbl.verticalHeader().setFixedWidth(int(vw))
            lh = fm.lineSpacing()
            nh = max(t.count("\n") + 1 for t in [tbl.horizontalHeaderItem(c).text() for c in range(n)])
            tbl.horizontalHeader().setFixedHeight(int(nh * lh + 8))
            tbl.setMinimumHeight(int(nh * lh + 8 + tbl.rowCount() * (2 * lh + 6) + 2 * tbl.frameWidth() + 2))
            lf = QtGui.QFont(self.lbl.font())
            lf.setPointSizeF(max(pt, lf.pointSizeF()))
            lf.setBold(True)
            self.lbl.setFont(lf)
            self.fit_pt = pt
            self.fit_cut = bool(need * n + vw > total)           # True: 一番小さい字でも入らない（撮影・試験で見る）
        except RuntimeError:
            pass

    def _fill(self):
        for r, (motor, clamp, _l) in enumerate(ROWS):
            for c, (kind, axis, _h) in enumerate(COLUMNS):
                try:
                    text = S.cell(motor, clamp, kind, axis)
                except ValueError:
                    text = ""
                item = QtWidgets.QTableWidgetItem(text if text else "（なし）")
                item.setTextAlignment(QtCore.Qt.AlignCenter)
                if not text and kind != "semi":
                    item.setFlags(QtCore.Qt.NoItemFlags)           # 斜線（該当なし）は押せない
                self.tbl.setItem(r, c, item)

    def _refresh(self):
        for r, (motor, clamp, _l) in enumerate(ROWS):
            for c, (kind, axis, _h) in enumerate(COLUMNS):
                it = self.tbl.item(r, c)
                if it.flags() == QtCore.Qt.NoItemFlags:
                    it.setBackground(QtCore.Qt.lightGray)
                    continue
                on = self.sel.is_on(motor, clamp, kind, axis)
                it.setBackground(QtCore.Qt.yellow if on else QtCore.Qt.white)
                it.setForeground(QtCore.Qt.black)
        self.lbl.setText(f"末尾: {self.sel.suffix() or '（なし）'}")

    def _clicked(self, r, c):
        motor, clamp, _l = ROWS[r]
        kind, axis, _h = COLUMNS[c]
        try:
            if self.one_click and self.sel.is_on(motor, clamp, kind, axis):
                S.cell(motor, clamp, kind, axis)           # 押せないマスならここで ValueError
            else:
                self.sel.press(motor, clamp, kind, axis)
        except ValueError:
            return
        self._refresh()
        self.changed.emit(self.sel.suffix())
        if self.one_click:
            self.decided.emit()

    def _ng(self, n):
        self.sel.ng = int(n)
        self._refresh()
        self.changed.emit(self.sel.suffix())

    def suffix(self):
        return self.sel.suffix()

    def set_auto(self, motor="normal", clamp=False, kinds=(), multi_axis=1, ng=0):
        """自動で決まった記号を、最初から選ばれた状態にする。"""
        self.sel = S.Selection(motor, clamp, kinds, multi_axis, ng)
        self.spin_ng.blockSignals(True)
        self.spin_ng.setValue(self.sel.ng)
        self.spin_ng.blockSignals(False)
        self._refresh()


class SuffixDialog(QtWidgets.QDialog):
    """機番末尾を選ぶ画面（保存のとき、機番の横から開く）。"""

    def __init__(self, parent=None, serial="", selection=None):
        super().__init__(parent)
        self.setWindowTitle("機番の末尾を選ぶ")
        lay = QtWidgets.QVBoxLayout(self)
        self.lbl_serial = QtWidgets.QLabel("")
        self.lbl_serial.setWordWrap(True)
        lay.addWidget(self.lbl_serial)
        self.picker = SuffixPicker(self, selection)
        self.picker.changed.connect(lambda *_: self._show())
        self.picker.one_click = True                      # マスを1回押したら、その末尾で決定（2026-12-24 ゆうさん）
        self.picker.decided.connect(self.accept)
        lay.addWidget(self.picker, 1)
        self.serial = str(serial)
        b = QtWidgets.QHBoxLayout()
        # 末尾が付かない品物（2026-12-05 利用者: 末尾が無いなら「なし」を選んで終わりにしたい）
        self.b_none = QtWidgets.QPushButton("末尾なし")
        self.b_none.setToolTip("機番に何も付けずに保存します")
        self.b_none.clicked.connect(self._choose_none)
        self.b_none.setMinimumSize(120, 36)               # ほかのボタンと同じ見やすい大きさ（小さいと言われた）
        b.addWidget(self.b_none)
        b.addStretch(1)
        ok = QtWidgets.QPushButton("この末尾にする")
        ok.clicked.connect(self.accept)
        ng = QtWidgets.QPushButton("やめる")
        ng.clicked.connect(self.reject)
        ok.setObjectName("primary")
        for x in (ok, ng):
            x.setMinimumSize(120, 36)
        b.addWidget(ng)                      # 順は やめる → 主ボタン
        b.addWidget(ok)
        lay.addLayout(b)
        self.setMinimumSize(0, 0)
        self._show()
        # 開いた時から全部の列が見える大きさに（会社PC 1280×672 の中。前は 394×305 で横に動かさないと列が見えなかった。2026-12-24）
        scr = QtGui.QGuiApplication.primaryScreen()
        av = scr.availableGeometry() if scr is not None else None
        w, h = (min(900, av.width() - 40), min(520, av.height() - 60)) if av is not None else (900, 520)
        self.resize(max(394, w), max(305, h))

    def _show(self):
        self.lbl_serial.setText(f"保存する名前: {self.serial}{self.picker.suffix()}　（マスを1回押すとその末尾に決まります）")

    def _choose_none(self):
        sel = self.picker.sel
        sel.motor, sel.clamp, sel.kinds, sel.multi_axis, sel.ng = "normal", False, [], 1, 0
        self.picker._refresh()
        self._show()
        self.accept()

    def result_name(self):
        return f"{self.serial}{self.picker.suffix()}"


class SuffixPanel(QtWidgets.QGroupBox):
    """保存の画面の機番欄の横に、表そのものを常に見える形で置く部品。狭いときだけ、見出しのチェックで折りたためる。
    使い方: panel.picker.changed でファイル名の末尾を更新、panel.picker.set_auto(...) で自動の記号を選んでおく。"""

    def __init__(self, parent=None, selection=None, compact=True):
        super().__init__("機番の末尾（表を押して選ぶ）", parent)
        self.setCheckable(True)
        self.setChecked(True)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.picker = SuffixPicker(self, selection)
        if compact:
            f = self.picker.tbl.font()
            f.setPointSizeF(max(f.pointSizeF() * 0.85, 6.0))
            self.picker.tbl.setFont(f)
            self.picker.tbl.setMinimumHeight(190)
            self.picker.tbl.verticalHeader().setMinimumWidth(80)
        lay.addWidget(self.picker)
        self.as_dialog = False                     # True: 押しても表をここには広げない（別の窓で開く。窓の最低の高さが一瞬上がって窓が伸びるのを防ぐ）
        self.toggled.connect(self._on_toggled)

    def _on_toggled(self, on):
        if not self.as_dialog:
            self.picker.setVisible(on)

    def suffix(self):
        return self.picker.suffix()
