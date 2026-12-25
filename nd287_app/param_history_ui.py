# -*- coding: utf-8 -*-
"""パラメータの履歴の窓（2026-12-20 ゆうさん）。書く前の控えと測定を保存したときのパラメータを1つの一覧にして、探す・見る・比べる。
読むだけ（機械にもファイルにも書かない）。会社PC 150%表示（使える所 1280×672）に収まる大きさ。"""
import csv
import os
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from . import param_history as H

COLS = ("日時", "種類", "号機", "機番", "型式", "受注番号", "内容")
KEYS = ("taken_at", "kind", "unit", "serial", "model", "seiban", "what")
COLORS = {H.K_SUCCESS: "#E6F4EA", H.K_BEFORE: "#FFF4DD"}


class ParamHistoryDialog(QtWidgets.QDialog):
    def __init__(self, parent, settings, *, hist_root=None, bk_root=None):
        super().__init__(parent)
        self.settings, self._hr, self._br = settings, hist_root, bk_root
        self.setWindowTitle("パラメータの履歴（書く前の控え・測定保存時）")
        try:
            from .gui import fit_to_screen
            fit_to_screen(self, 1040, 560, margin=40)
        except Exception:
            self.resize(1040, 560)
        self.all, self.shown = [], []
        self._carried = ""                    # 上の欄から下の欄へ自動で入れた番号
        from . import tool_look as TL
        _head, _root = TL.skin(self, "パラメータの履歴（書く前の控え・測定保存時）", "書く前の控えと、測定を保存したときのパラメータを探す・見る・比べる（読むだけ）")
        _body = TL.body_box(_root, margins=(10, 10, 10, 10), spacing=10)
        self.lbl = QtWidgets.QLabel("")
        self.lbl.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
        # 左の列: さがす枠 + 記録の一覧の枠 ／ 右の列: 選んだ1件の枠（窓の上から下まで）
        c_find = TL.Card("さがす")
        self.e_find = QtWidgets.QLineEdit()
        self.e_find.setPlaceholderText("機番・型式・受注番号・号機・日付、パラメータ番号（例 1815）")
        self.e_find.textChanged.connect(self._fill)
        self.e_find.textChanged.connect(self._carry_number)
        c_find.body.addWidget(self.e_find)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(self.lbl, 1)
        self.cmb = QtWidgets.QComboBox()
        self.cmb.addItems(["全部", H.K_SUCCESS, H.K_BEFORE])
        self.cmb.currentIndexChanged.connect(self._fill)
        top.addWidget(self.cmb)
        b = QtWidgets.QPushButton("読み直す")
        b.clicked.connect(self.reload)
        top.addWidget(b)
        c_find.body.addLayout(top)
        self.tbl = QtWidgets.QTableWidget(0, len(COLS))
        self.tbl.setHorizontalHeaderLabels(list(COLS))
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tbl.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.tbl.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        h = self.tbl.horizontalHeader()
        for i in range(len(COLS) - 1):
            h.setSectionResizeMode(i, QtWidgets.QHeaderView.ResizeToContents)
        h.setStretchLastSection(True)
        self.tbl.itemSelectionChanged.connect(self._on_select)
        c_list = TL.Card("記録の一覧")
        _leg = QtWidgets.QWidget()
        _leg.setObjectName("tlPlain")
        _ll = QtWidgets.QHBoxLayout(_leg)
        _ll.setContentsMargins(0, 0, 0, 0)
        _ll.setSpacing(6)
        for _kind, _txt in ((H.K_SUCCESS, "測定を保存したとき"), (H.K_BEFORE, "書く前の控え")):
            _sw = QtWidgets.QLabel()
            _sw.setFixedSize(26, 16)
            _sw.setStyleSheet(f"background:{COLORS[_kind]};border:1px solid #7a8fb8;border-radius:3px;")      # 面の色は一覧と同じ。薄い枠線で白地でも見える
            _t = QtWidgets.QLabel(_txt)
            _t.setStyleSheet("color:#ffffff;background:transparent;")
            _ll.addWidget(_sw)
            _ll.addWidget(_t)
            _ll.addSpacing(8)
        c_list.add_right(_leg)
        c_list.body.addWidget(self.tbl, 1)
        left = QtWidgets.QVBoxLayout()
        left.setSpacing(10)
        left.addWidget(c_find)
        left.addWidget(c_list, 1)
        c_sel = TL.Card("選んだ1件")
        c_sel.setFixedWidth(460)
        self.lbl_cnt = QtWidgets.QLabel("")
        self.lbl_cnt.setStyleSheet("color:#ffffff;background:transparent;font-weight:700;")
        c_sel.add_right(self.lbl_cnt)
        self.lbl_sel = QtWidgets.QLabel("左の一覧から1つ選ぶと、そのときのパラメータが出ます（2つ選ぶと違いが出ます）")
        self.lbl_sel.setWordWrap(False)
        self.lbl_sel.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
        c_sel.body.addWidget(self.lbl_sel)
        self.e_pfind = QtWidgets.QLineEdit()
        self.e_pfind.setPlaceholderText("このパラメータの中を探す（番号・軸・値。例: 1815、A2、00100000）")
        self.e_pfind.textChanged.connect(self._on_select)
        c_sel.body.addWidget(self.e_pfind)
        self.ptbl = QtWidgets.QTableWidget(0, 4)
        self.ptbl.verticalHeader().setVisible(False)
        self.ptbl.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.ptbl.horizontalHeader().setStretchLastSection(True)
        self.ptbl.verticalHeader().setDefaultSectionSize(21)
        ph = self.ptbl.horizontalHeader()
        ph.setMinimumSectionSize(100)
        for i in range(3):                     # 違いを出すと見出しが日時になる。切れない幅にする
            ph.setSectionResizeMode(i, QtWidgets.QHeaderView.ResizeToContents)
        c_sel.body.addWidget(self.ptbl, 1)
        mid = QtWidgets.QHBoxLayout()
        mid.setSpacing(10)
        mid.addLayout(left, 1)
        mid.addWidget(c_sel)
        _body.addLayout(mid, 1)
        foot = TL.Foot()
        _lb = []
        for text, slot in (("場所を開く", self._open_folder), ("マスタとの食い違い…", self._master_notes), ("一覧をCSVに書き出す…", self._export),
                           ("パラメータをコピー", self._copy)):
            b = QtWidgets.QPushButton(text)
            b.clicked.connect(slot)
            _lb.append(b)
        foot.left(*_lb)
        b = TL.make_close(QtWidgets.QPushButton("閉じる"))
        b.clicked.connect(self.accept)
        foot.right(b)
        _root.addWidget(foot)
        self.reload()

    # -- 一覧
    def reload(self):
        self.all = H.list_entries(self.settings, hist_root=self._hr, bk_root=self._br)
        self._fill()

    def _fill(self, *_):
        kind = self.cmb.currentText()
        self.shown = H.search(self.all, self.e_find.text(), kinds=None if kind == "全部" else [kind])
        n_ok = sum(1 for e in self.all if e["kind"] == H.K_SUCCESS)
        self.lbl.setText(f"全部で {len(self.all)} 件（測定保存 {n_ok}・書く前の控えなど {len(self.all) - n_ok}）　いま {len(self.shown)} 件")
        if not self.all:
            self.lbl.setText("まだ記録がありません（測定を保存したとき・機械へ書く前に、ここへ自動で残ります）")
        self.tbl.setRowCount(len(self.shown))
        for r, e in enumerate(self.shown):
            for c, k in enumerate(KEYS):
                t = str(e.get(k) or "")
                if k == "what" and not e["has_params"]:
                    t += "　（パラメータ無し: " + (e["note"] or "読めず") + "）"
                it = QtWidgets.QTableWidgetItem(t)
                col = COLORS.get(e["kind"])
                if col:
                    it.setBackground(QtGui.QBrush(QtGui.QColor(col)))
                self.tbl.setItem(r, c, it)
        self._on_select()

    def _carry_number(self, text):
        """上の欄に 1815 や N1815=… があれば、下の表の探す欄にも番号を入れる（もう一度入れ直さなくてよい）。
        号機（23）は番号とみなさない（3桁以上か N・= 付き）。番号でなくなったら（機番 246739 を打ち進めた等）、自動で入れた分は消す。"""
        import re
        no = ""
        for w in str(text).split():
            m = re.match(r"^([nN]?)(\d{1,5})([=:＝]\S*)?$", w)
            if m and (m.group(1) or m.group(3) or len(m.group(2)) >= 3):
                no = str(int(m.group(2)))
                break
        if self.e_pfind.text() not in ("", self._carried):
            return                             # 下の欄に手で打った値があれば、そのまま
        if no:
            self.e_pfind.setText(no)
        elif self._carried:
            self.e_pfind.setText("")          # 手で打ち直した分は消さない
        self._carried = no

    def _selected(self):
        return [self.shown[i.row()] for i in self.tbl.selectionModel().selectedRows() if i.row() < len(self.shown)] \
            if self.tbl.selectionModel() else []

    # -- 下: パラメータ / 違い
    def _on_select(self, *_):
        sel = self._selected()
        q = self.e_pfind.text()
        if len(sel) == 2 and all(e["has_params"] for e in sel):
            a, b = sel
            diffs = H.compare(a, b)
            self.lbl_sel.setText(f"違い {len(diffs)} 件　（左: {a['taken_at']} {a['kind']} → 右: {b['taken_at']} {b['kind']}）")
            heads = ["番号", "軸", a["taken_at"], b["taken_at"]]
            rows = [(n, lab, x, y) for n, lab, x, y in diffs if not q.strip() or q.strip().lower() in f"{n} {lab} {x} {y}".lower()]
        elif len(sel) == 1:
            e = sel[0]
            if not e["has_params"]:
                self.lbl_sel.setText((f"内容: {e.get('what')}\n" if e.get("what") else "")
                                     + f"この履歴にはパラメータが入っていません: {e['note'] or '機械から読めませんでした'}　{e['folder']}")
                heads, rows = ["番号", "軸", "値", ""], []
            else:
                rows = [(n, lab, v, "") for n, lab, v in H.param_rows(e, q)]
                heads = ["番号", "軸", "値", ""]
                extra = f"　書く前の控え: {e['pre_backup']}" if e.get("pre_backup") else ""
                what = f"内容: {e.get('what')}\n" if e.get("what") else ""           # 一覧で切れる長い文は、ここに全文を出す
                self.lbl_sel.setText(f"{what}{e['taken_at']} {e['kind']} {e['unit']} {e['serial']}")
                self.lbl_cnt.setText(f"{len(rows)} 件")
        else:
            self.lbl_sel.setText("左の一覧から1つ選ぶと、そのときのパラメータが出ます（2つ選ぶと違いが出ます）")
            heads, rows = ["番号", "軸", "値", ""], []
        if not (len(sel) == 1 and sel[0]["has_params"]):
            self.lbl_cnt.setText(f"{len(rows)} 件" if rows else "")
        self.ptbl.setColumnCount(4)
        self.ptbl.setHorizontalHeaderLabels(heads)
        self.ptbl.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, t in enumerate(row):
                self.ptbl.setItem(r, c, QtWidgets.QTableWidgetItem(f"{t:05d}" if c == 0 else str(t)))
        self._prows = rows
        self._pheads = heads

    def _open_folder(self):
        sel = self._selected()
        if sel:
            try:
                os.startfile(sel[0]["folder"])           # Windows
            except (AttributeError, OSError):
                QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(sel[0]["folder"]))

    def _export(self):
        p, _ = QtWidgets.QFileDialog.getSaveFileName(self, "一覧をCSVに書き出す", "パラメータ履歴一覧.csv", "CSV (*.csv)")
        if not p:
            return
        with open(p, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows(H.to_csv_rows(self.shown))

    def _copy(self):
        QtWidgets.QApplication.clipboard().setText(
            "\n".join("\t".join(map(str, r)) for r in [self._pheads] + list(getattr(self, "_prows", []))))

    def _master_notes(self):
        """回した実績で読めた値と、制御装置マスタの食い違い・空欄（見せるだけ。マスタは書き換えない）。"""
        from pathlib import Path
        from . import controllers, settings as S
        m = str(self.settings.get("controller_master_csv") or "")
        path = Path(m) if Path(m).is_absolute() else S.app_dir() / m
        try:
            sug = H.master_suggestions(self.all, controllers.load_controllers(str(path)))
            try:                                         # モーター番号表との比べ（2020と2165の組）
                from . import motor_capacity
                mt = Path(str(self.settings.get("motor_table_csv") or "マスタ/モーター番号表.csv"))
                mt = mt if mt.is_absolute() else S.app_dir() / mt
                sug += H.motor_suggestions(self.all, motor_capacity.read(str(mt))[1])
            except Exception:                            # noqa: BLE001
                pass
        except Exception as e:                           # noqa: BLE001
            QtWidgets.QMessageBox.information(self, "マスタとの食い違い", f"調べられませんでした: {e}")
            return
        if not sug:
            QtWidgets.QMessageBox.information(self, "マスタとの食い違い", "実績で読めた値と、制御装置マスタの食い違い・空欄は見つかりませんでした。")
            return
        self._notes_dialog(sug).exec()

    def _notes_dialog(self, sug):
        """食い違いの一覧の窓。件数が多くても画面に収まり、全部スクロールで見られる（メッセージ画面は150%ではみ出した）。"""
        d = QtWidgets.QDialog(self)
        d.setWindowTitle(f"マスタとの食い違い（{len(sug)} 件）")
        v = QtWidgets.QVBoxLayout(d)
        lb = QtWidgets.QLabel("回した実績で機械から読めた値と、制御装置マスタ・モーター番号表の違いです（どちらも書き換えていません）。\n"
                              "直すときは、号機の行は制御装置マスタ、モーターの行はモーター番号表を、人が直してください。")
        lb.setWordWrap(True)
        v.addWidget(lb)
        heads = ("号機", "項目", "実績（機械）", "マスタ", "種類", "読んだ日")
        t = QtWidgets.QTableWidget(len(sug), len(heads))
        t.setHorizontalHeaderLabels(list(heads))
        t.verticalHeader().setVisible(False)
        t.verticalHeader().setDefaultSectionSize(26)
        t.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        for r, x in enumerate(sug):
            for c, val in enumerate((x["号機"], x["項目"], x["実績"], x["マスタ"] or "（空欄）", x["種類"], x["日時"][:10])):
                t.setItem(r, c, QtWidgets.QTableWidgetItem(str(val)))
        h = t.horizontalHeader()
        h.setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        h.setSectionResizeMode(3, QtWidgets.QHeaderView.Stretch)
        v.addWidget(t, 1)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        b = QtWidgets.QPushButton("閉じる")
        b.clicked.connect(d.accept)
        row.addWidget(b)
        v.addLayout(row)
        try:
            from .gui import fit_to_screen
            fit_to_screen(d, 900, min(600, 190 + 26 * len(sug)))
        except Exception:
            d.resize(900, 560)
        return d
