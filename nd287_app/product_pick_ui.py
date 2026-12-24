# -*- coding: utf-8 -*-
"""型式で製品データを探して選ぶ一覧（かんたん作成の「型式で探す」から開く。中身の探し方は product_search）。

選んだら閉じて、かんたん作成の①に、受注番号で探したときと同じ形で製品が入る（ParamWizardDialog.use_product_group）。
その先（使える制御装置のリスト → 人が選ぶ → つなぐ → 軸は自動）は今までのまま。
"""
import threading

from PySide6 import QtCore, QtWidgets
from . import thread_relay

from . import product_search as PS
from . import search_wait

COLS = ("型式", "軸", "モーター", "メーカー", "容量", "フルクロ／セミクロ", "フルクロの検出器", "減速比", "もとのデータ")


def _cell(g, col):
    axes = g.get("axes") or []
    two = g.get("two_axis")

    def per_axis(fn):
        vals = [fn(a) for a in axes]
        if two:
            return "\n".join(f"{a['kind']}: {v}" for a, v in zip(axes, vals))
        return vals[0] if vals else "—"
    if col == 0:
        return g.get("model") or "—"
    if col == 1:
        return PS.axes_text(g)
    if col == 2:
        return per_axis(lambda a: a.get("motor") or "不明")
    if col == 3:
        s = {PS.system_text(a) for a in axes}
        return "・".join(sorted(s)) if s else "—"
    if col == 4:
        return per_axis(PS.capacity_text)
    if col == 5:
        return per_axis(PS.loop_text)
    if col == 6:
        return per_axis(PS.encoder_text)
    if col == 7:
        return per_axis(lambda a: a.get("gear") or "—")
    return PS.source_text(g)


def progress_text(n, total):
    """探している途中の1行（初めての索引づくりは数分かかるので、件数と残りの時間を出す）。"""
    if n >= 0:
        eta = PS.eta_text(PS.STATE["done"], PS.STATE["total"], PS.STATE["started"]) if PS.STATE["busy"] else ""
        return (f"製品データの見出しを読んでいます {n:,} / {total:,} 件" + (f"（{eta}）" if eta else "")
                + "。初めての時だけ時間がかかります（読むだけです）。2回目からは数秒です。")
    return f"型式が合ったものの中身を読んでいます {(-1 - n):,} / {total:,} 件"


class ProductPickDialog(QtWidgets.QDialog):
    """型式 → 使える可能性のある製品データの一覧 → 1つ選ぶ。読むだけ（共有の製品データにも機械にも書かない）。"""
    _done = QtCore.Signal(int, object)
    _prog = QtCore.Signal(int, str)

    def __init__(self, parent, *, folder, query="", index_path="", motor_caps=None, loop=("1815", 1, 1),
                 extra_rows=None, auto=True):
        super().__init__(parent)
        thread_relay.make_safe(self, "_done", "_prog")      # 裏のスレッドからの emit を、窓が消える途中でも落ちない形にする
        self.setWindowTitle("型式で製品データを探す（伝票番号が無いとき）")
        self.folder, self.index_path, self.motor_caps, self.loop = folder, index_path, motor_caps, loop
        self.extra_rows = extra_rows or (lambda q: [])
        self.groups, self.chosen, self.make_standard = [], None, False
        self._gen = 0
        v = QtWidgets.QVBoxLayout(self)
        lead = QtWidgets.QLabel(
            "修理品など受注伝票番号が無いときに使います。型式で共有の製品データを探し、使えそうなものを並べます。"
            "中身（パラメータ）が同じものは1行にまとめ、いちばん新しい伝票のデータを使います。")
        lead.setWordWrap(True)
        v.addWidget(lead)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("型式"))
        self.e_query = QtWidgets.QLineEdit(query)
        self.e_query.setPlaceholderText("例 RTV-231（一部だけでも探せます）")
        self.e_query.returnPressed.connect(self.start)
        row.addWidget(self.e_query, 1)
        self.b_go = QtWidgets.QPushButton("探す")
        self.b_go.setObjectName("primary")
        self.b_go.clicked.connect(self.start)
        row.addWidget(self.b_go)
        v.addLayout(row)
        self.lbl = QtWidgets.QLabel("")
        self.lbl.setWordWrap(True)
        v.addWidget(self.lbl)
        self.bar = QtWidgets.QProgressBar()           # 初めての索引づくり（数分）で、止まっていないと分かるように
        self.bar.setVisible(False)
        v.addWidget(self.bar)
        self.tbl = QtWidgets.QTableWidget(0, len(COLS))
        self.tbl.setHorizontalHeaderLabels(list(COLS))
        self.tbl.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tbl.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.tbl.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.tbl.setWordWrap(True)
        self.tbl.verticalHeader().setVisible(False)
        hh = self.tbl.horizontalHeader()
        hh.setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        hh.setStretchLastSection(True)
        self.tbl.itemSelectionChanged.connect(self._on_sel)
        self.tbl.itemDoubleClicked.connect(lambda *_: self._use())
        self.tbl.setMinimumHeight(120)
        v.addWidget(self.tbl, 1)
        self.lbl_sel = QtWidgets.QLabel("")
        self.lbl_sel.setWordWrap(True)
        v.addWidget(self.lbl_sel)
        self.chk_std = QtWidgets.QCheckBox("この型式の標準にする（次から型式だけで入る）")
        self.chk_std.setToolTip("在庫品など伝票番号が無いものは、次から伝票番号の欄に型式を入れるだけで、ここで選んだものが入ります")
        self.chk_std.setChecked(True)               # 在庫品は型式ごとにパラメータが揃うことが多い（2026-12-05 利用者）
        v.addWidget(self.chk_std)
        foot = QtWidgets.QHBoxLayout()
        foot.addStretch(1)
        self.b_cancel = QtWidgets.QPushButton("やめる")
        self.b_cancel.clicked.connect(self.reject)
        foot.addWidget(self.b_cancel)
        self.b_use = QtWidgets.QPushButton("これを使う ▶")
        self.b_use.setObjectName("primary")
        self.b_use.setEnabled(False)
        self.b_use.clicked.connect(self._use)
        foot.addWidget(self.b_use)
        v.addLayout(foot)
        self._done.connect(self._on_done)
        self._prog.connect(self._on_prog)
        try:
            from .gui import fit_to_screen
            fit_to_screen(self, 1250, 600)
        except Exception:
            self.resize(1100, 560)
        try:                                            # アプリの字が 7pt でも、この窓は読める大きさに（新しい窓は下限 10pt。2026-11-26 会社PC）
            from .result_guide_ui import lift_fonts
            lift_fonts(self)
        except Exception:
            pass
        if auto and query.strip():
            QtCore.QTimer.singleShot(0, self.start)

    # ----- 探す（裏で。画面は固めない）-----
    def start(self):
        q = self.e_query.text().strip()
        if not q:
            self.lbl.setText("型式を入れてください。")
            return
        self._gen += 1
        gen = self._gen
        self.b_go.setEnabled(False)
        self.tbl.setRowCount(0)
        self.b_use.setEnabled(False)
        self._wait = getattr(self, "_wait", None) or search_wait.SearchWait(self.lbl, "product_pick")
        self._wait.start("製品データの場所を調べています（読むだけです）")
        folder, ip, mc, loop = self.folder, self.index_path, self.motor_caps, self.loop

        def prog(n, total):
            try:
                self._prog.emit(gen, progress_text(n, total))
            except RuntimeError:
                pass

        def work():
            try:
                res = PS.search(folder, q, index_path=ip, motor_caps=mc, loop=loop,
                                cancel=lambda: gen != self._gen, progress=prog)
            except Exception as e:
                res = {"error": str(e)}
            try:
                self._done.emit(gen, res)
            except RuntimeError:
                pass                                    # 画面が先に閉じた
        if getattr(self, "sync", False):                # 試験用: その場で
            res = PS.search(folder, q, index_path=ip, motor_caps=mc, loop=loop)
            self._on_done(gen, res)
            return
        threading.Thread(target=work, daemon=True).start()

    def _on_prog(self, gen, text):
        if gen == self._gen:
            n, total = PS.STATE["done"], PS.STATE["total"]
            if text.startswith("型式が合った"):
                self._wait.set_progress(where=text.rstrip("。"), done=0, total=0)
            else:
                self._wait.set_progress(where="製品データの見出しを読んでいます" + ("（初めての時だけ長くかかります。2回目からは数秒）" if PS.STATE["busy"] else ""), done=n, total=total)
            if PS.STATE["busy"] and total:
                self.bar.setVisible(True)
                self.bar.setMaximum(total)
                self.bar.setValue(n)
            else:
                self.bar.setVisible(False)

    def _on_done(self, gen, res):
        if gen != self._gen:
            return
        self.b_go.setEnabled(True)
        self.bar.setVisible(False)
        if getattr(self, "_wait", None):
            self._wait.finish()
        q = self.e_query.text().strip()
        if res is None:
            return
        if res.get("error"):
            self.lbl.setText(f"製品データを読めませんでした: {res['error']}")
            res = {"groups": [], "n_files": 0, "n_index": 0, "too_many": False}
        extra = []
        try:
            extra = list(self.extra_rows(q) or [])
        except Exception:
            extra = []
        self.set_groups(list(res.get("groups") or []) + extra, res, q)

    def set_groups(self, groups, res, q):
        self.groups = groups
        self.tbl.setRowCount(len(groups))
        for r, g in enumerate(groups):
            for c in range(len(COLS)):
                it = QtWidgets.QTableWidgetItem(_cell(g, c))
                if not g.get("fanuc", True):
                    it.setForeground(QtCore.Qt.darkYellow)
                elif g.get("source"):
                    it.setForeground(QtCore.Qt.darkMagenta)
                self.tbl.setItem(r, c, it)
        self.tbl.resizeColumnsToContents()
        last = len(COLS) - 1                       # 一番右の「もとのデータ」は長い。窓の残りの幅に収めて折り返す（横の動かし棒を出さない。150% 表示で切れていた 2026-12-20）
        rest = self.tbl.viewport().width() - sum(self.tbl.columnWidth(c) for c in range(last))
        self.tbl.setColumnWidth(last, max(260, min(self.tbl.columnWidth(last), rest - 4)))
        self.tbl.resizeRowsToContents()
        n_prod = sum(1 for g in groups if not g.get("source"))
        if not groups:
            msg = f"型式『{q}』の製品データは見つかりませんでした（製品データ {res.get('n_index', 0):,} 件の中）。"
            if not self.folder:
                msg = "製品データの場所が設定されていません（かんたん作成の「場所」欄）。"
            self.lbl.setText(msg)
        else:
            parts = [f"型式『{q}』: 製品データ {res.get('n_files', 0)} 件 → 中身の違うもの {n_prod} 行"]
            if len(groups) > n_prod:
                parts.append(f"特注パラメータ・登録 {len(groups) - n_prod} 行")
            msg = "／".join(parts) + "。上ほど型式が近く、件数の多いものです。1行選んで「これを使う」を押してください。"
            if res.get("too_many"):
                msg += f"　※ 合うものが多いので、新しい伝票から {PS.MAX_DETAIL} 件だけ中身を読みました。型式をもう少し詳しく入れると全部出ます。"
            self.lbl.setText(msg)
            if len(groups) == 1:
                self.tbl.selectRow(0)

    def _sel_group(self):
        rows = self.tbl.selectionModel().selectedRows() if self.tbl.selectionModel() else []
        if not rows:
            return None
        r = rows[0].row()
        return self.groups[r] if 0 <= r < len(self.groups) else None

    def _on_sel(self):
        g = self._sel_group()
        if g is None:
            self.b_use.setEnabled(False)
            self.lbl_sel.setText("")
            return
        if not g.get("fanuc", True):
            self.b_use.setEnabled(False)
            self.lbl_sel.setText("ファナック以外の製品です。ここでは機械に入れられません（パラメータ表を見て機械で打ってください）。")
            return
        self.b_use.setEnabled(True)
        if g.get("source"):
            self.lbl_sel.setText(f"{PS.source_text(g)} の値を使います。")
        else:
            more = (f"（同じ中身の伝票: {'・'.join(g['seibans'][:8])}{' ほか' if len(g['seibans']) > 8 else ''}）"
                    if g.get("count", 1) > 1 else "")
            self.lbl_sel.setText(f"受注伝票 {g['seiban']} の製品データを使います{more}。"
                                 "このあとは伝票番号で探したときと同じです（使える制御装置を選ぶ → つなぐ → 軸は自動）。")

    def _use(self):
        g = self._sel_group()
        if g is None or not g.get("fanuc", True):
            return
        self.chosen = g
        self.make_standard = self.chk_std.isChecked()
        self.accept()

    def reject(self):
        self._gen += 1                                  # 探している途中なら止める
        super().reject()
