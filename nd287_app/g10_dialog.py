# -*- coding: utf-8 -*-
"""「プログラム（G10）で書く」の小さい窓（2026-12-23）。機械へ直接書く窓の一覧を受け取り、g10_list で分けて見せ、人が押したら書く。

開いただけ・「一覧を作る」では何も書かない。つながりは親の窓の物を使う（親の見張りは、開いているあいだ親が止める）。
"""
import re
import threading

from PySide6 import QtCore, QtGui, QtWidgets
from . import thread_relay

from . import g10_list as G
from . import nc_param, switch_trial as T
from . import window_parts as WP

NOTE = ("非常停止を押さず、メモリ運転のまま、プログラムでパラメータを書きます。書くのは、FANUC の説明書に裏付けがある番号だけです"
        f"（いまは {'・'.join(f'N{n:05d}' for n in sorted(G.SAFE))}）。残りは「機械に書く」で書いてください。"
        "この機械で「実機の確かめ」の 1 と 5 が通っていないと書けません。")
KIND = {"write": ("G10で書く", "#166534"), "same": ("もう同じ", "#475569"), "danger": ("G10では書かない", "#b91c1c"),
        "bad": ("書けない値", "#b91c1c"), "unread": ("読めない", "#b91c1c")}


def split_axes(items):
    """書く一覧（focas_ops.plan_writes の items）→ {軸番号: {番号: 値}}。軸の無い番号は G10 では扱わない（別に数を返す）。"""
    axes, other = {}, 0
    for it in items or []:
        m = re.fullmatch(r"A(\d+)", str(it.get("label") or ""))
        if m:
            axes.setdefault(int(m.group(1)), {})[int(it["no"])] = str(it["new"])
        else:
            other += 1
    return axes, other


class G10ListDialog(QtWidgets.QDialog):
    said = QtCore.Signal(str)
    done = QtCore.Signal(object)

    def __init__(self, parent, settings, items, client):
        super().__init__(parent)
        thread_relay.make_safe(self, "said", "done")      # 裏のスレッドからの emit を、窓が消える途中でも落ちない形にする
        self.settings, self.client = settings, client
        self.axes, self.other = split_axes(items)
        self.touched = False                      # 機械に書いた（かもしれない）。親は控えを取り直す
        self._busy = False
        self._planned = None                      # 一覧を見せた軸（軸を変えたら、見直すまで書けない）
        self.setWindowTitle("プログラム（G10）で書く")
        v = QtWidgets.QVBoxLayout(self)
        note = QtWidgets.QLabel(NOTE)
        note.setWordWrap(True)
        v.addWidget(note)
        self.cmb_axis = QtWidgets.QComboBox()
        for ax in sorted(self.axes):
            self.cmb_axis.addItem(f"{nc_param.axis_name(ax)} 軸（{ax}番目・{len(self.axes[ax])} 件）", ax)
        self.cmb_axis.currentIndexChanged.connect(self._axis_changed)
        self.b_plan = QtWidgets.QPushButton("一覧を作る")
        self.b_plan.clicked.connect(lambda: self._start(False))
        row = WP.btn_row(self.cmb_axis, self.b_plan)
        v.addWidget(row)
        self.tbl = QtWidgets.QTableWidget(0, 5)
        self.tbl.setHorizontalHeaderLabels(["番号", "今の値", "書く値", "分け方", "理由"])
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tbl.setWordWrap(True)
        h = self.tbl.horizontalHeader()
        h.setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        h.setSectionResizeMode(4, QtWidgets.QHeaderView.Stretch)
        self.tbl.setMinimumHeight(120)
        v.addWidget(self.tbl, 3)
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(60)
        self.log.setPlaceholderText("「一覧を作る」を押すと、機械の今の値を読んで、G10 で書く番号と書かない番号に分けます（まだ書きません）")
        v.addWidget(self.log, 2)
        self.b_close = QtWidgets.QPushButton("閉じる")
        self.b_close.clicked.connect(self.reject)
        self.b_write = WP.primary_button("G10で書く")
        self.b_write.clicked.connect(self._ask)
        v.addWidget(WP.btn_row(self.b_close, self.b_write, stretch_left=True))
        self.said.connect(self.log.appendPlainText)
        self.done.connect(self._finished)
        if self.other:
            self.log.appendPlainText(f"軸の無い番号が {self.other} 件あります。G10 では書きません（「機械に書く」で書いてください）")
        self.resize(820, 480)
        self._enable()

    # --- 下請け ---
    def _n_write(self):
        return sum(1 for r in (self._planned or {}).get("rows", []) if r["kind"] == "write")

    def _enable(self):
        n = self._n_write()
        self.b_write.setText(f"この {n} 件を G10 で書く" if n else "G10で書く")
        self.b_write.setEnabled(not self._busy and n > 0)
        self.b_plan.setEnabled(not self._busy and bool(self.axes))
        self.cmb_axis.setEnabled(not self._busy and len(self.axes) > 1)
        self.b_close.setEnabled(not self._busy)

    def _axis_changed(self, _i):
        self._planned = None
        self.tbl.setRowCount(0)
        self._enable()

    def _show_rows(self, rows):
        self.tbl.setRowCount(len(rows))
        for i, r in enumerate(rows):
            name, color = KIND[r["kind"]]
            for j, t in enumerate((f"N{r['no']:05d}", "—" if r["now"] is None else str(r["now"]), r["to"], name, r["why"])):
                c = QtWidgets.QTableWidgetItem(t)
                if j == 3:
                    c.setForeground(QtGui.QBrush(QtGui.QColor(color)))
                self.tbl.setItem(i, j, c)
        self.tbl.resizeRowsToContents()

    def _question(self, text):
        return QtWidgets.QMessageBox.question(self, "G10で書く", text) == QtWidgets.QMessageBox.Yes

    def _ask(self):
        n = self._n_write()
        if self._busy or not n:
            return
        rows = "\n".join(f"N{r['no']:05d}  {r['now']} → {r['to']}" for r in self._planned["rows"] if r["kind"] == "write")
        if self._question(f"{self.cmb_axis.currentText()} に、次の {n} 件を書きます。\n{rows}\n\n"
                          f"控えを取ってから、プログラム O{G.PROGRAM_NUMBER} を送って走らせます（軸は動かしません）。\n"
                          f"機械に O{G.PROGRAM_NUMBER} があれば、控えを取って入れ替えます。\n\n書きますか？"):
            self._start(True)

    def _start(self, confirmed):
        if self._busy or self.cmb_axis.currentData() is None:
            return
        ax = int(self.cmb_axis.currentData())
        self._busy = True
        self._enable()
        self.log.appendPlainText("── 書いています ──" if confirmed else "── 機械の今の値を読んでいます（書きません）──")
        client, settings, targets = self.client, self.settings, dict(self.axes[ax])

        def send(data, nums, number):
            return T.send_program(client, settings, data, nums, number, say=self.said.emit,
                                  confirm_overwrite=lambda _n: True)       # 入れ替えは、書く前の確認の文で聞いてある

        def body():
            try:
                res = G.run(client, settings, targets=targets, axis_no=ax, confirmed=confirmed,
                            ctx={"send": send, "say": self.said.emit})
            except Exception as e:                                         # noqa: BLE001 途中で切れた等。書けたかは分からない
                res = {"ok": False, "stage": "error", "rows": [], "lines": [f"止まりました: {getattr(e, 'message', e)}"]}
            res["confirmed"] = confirmed
            self.done.emit(res)
        threading.Thread(target=body, daemon=True).start()

    def _finished(self, res):
        self._busy = False
        if res["rows"]:
            self._show_rows(res["rows"])
        self.log.appendPlainText("\n".join(l for l in res["lines"] if not re.match(r"N\d{5}  ", l)))
        if res["confirmed"]:
            self.touched = self.touched or res["stage"] in ("3", "4", "5", "done", "error")
            self._planned = None                                          # もう一度書くなら、一覧から
            self.log.appendPlainText("書けました（読み戻しも合っています）" if res["ok"] and res["stage"] == "done"
                                     else "★書けていません。上の理由を見てください")
        else:
            self._planned = res if res["ok"] and res["stage"] == "plan" else None
        self._enable()

    def reject(self):
        if not self._busy:                                                 # 書いている途中では閉じない
            super().reject()

    def closeEvent(self, e):
        if self._busy:
            e.ignore()
        else:
            super().closeEvent(e)
