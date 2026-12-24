# -*- coding: utf-8 -*-
"""［詳細表示］: いま測っている位置の読みを、測っている途中でも見られる小さい窓（2026-12-05 利用者）。

・再現: その位置（ブロック）の 1回目〜n回目の CW/CCW の読み、再現（最大−最小）、ロストモーション。
・分割: その位置の CW/CCW の偏差とロストモーション。同じホイール/ウォームの位置の一覧も出す。
数字の出し方は新しく作らない:
  再現の範囲・ロストモーション = .RS のブロック行と同じ（rs_format.block_stats: mean(CCW) − mean(CW)）
  分割のロストモーション     = 総合バックラッシと同じ（同じ指令角度の CCW偏差 − CW偏差）
偏差は補正前（生）の値。"""
from PySide6 import QtCore, QtGui, QtWidgets

from .analysis import deviation_sec
from .rs_format import block_stats, data_to_rs_doc

SERIES_NAME = {"wheel_cw": ("ホイール", "CW"), "wheel_ccw": ("ホイール", "CCW"),
               "worm_cw": ("ウォーム", "CW"), "worm_ccw": ("ウォーム", "CCW")}


def last_step(seq):
    """いちばん最後に読んだ位置。{"kind": "rep"|"div", …} か None（まだ読んでいない・seq なし）。"""
    if seq is None:
        return None
    rep = getattr(seq, "repeat", None)
    div = getattr(seq, "division", None)
    if rep is not None and div is not None:            # 分割+再現
        if rep.idx > 0:
            return _rep_step(rep, offset=div.idx, total=len(seq))
        return _div_step(div, total=len(seq)) if div.idx > 0 else None
    if hasattr(seq, "points"):                         # 再現だけ
        return _rep_step(seq, offset=0, total=len(seq)) if seq.idx > 0 else None
    return _div_step(seq, total=len(seq)) if getattr(seq, "idx", 0) > 0 else None


def _rep_step(rep, offset, total):
    dirn, block, r, target, _ = rep.steps[rep.idx - 1]
    return {"kind": "rep", "dirn": dirn, "block": block, "rep": r, "target": float(target),
            "n_blocks": len(rep.points), "repeats": rep.repeats, "no": offset + rep.idx, "total": total}


def _div_step(div, total):
    key, target, _ = div.steps[div.idx - 1]
    return {"kind": "div", "key": key, "target": float(target), "no": div.idx, "total": total}


def rep_block(rep_points, rep_data, block):
    """再現の1ブロック: 角度・CW/CCW の偏差["]の並び・再現（範囲）・ロストモーション。読みが足りない所は None。"""
    doc = data_to_rs_doc(list(rep_points), dict(rep_data or {}), model="")
    cw, ccw = doc["blocks"][block]
    cw_r, ccw_r, lost = block_stats(cw, ccw)
    return {"angle": float(rep_points[block]), "cw": cw, "ccw": ccw,
            "cw_range": cw_r if len(cw) >= 2 else None,
            "ccw_range": ccw_r if len(ccw) >= 2 else None,
            "lost": lost if cw and ccw else None}


def div_rows(data, axis):
    """分割の1軸（"wheel"/"worm"）の位置ごと: [(指令角度, CW偏差, CCW偏差, ロストモーション)]（無い所は None）。"""
    by = {}
    for dirn in ("cw", "ccw"):
        t, m = (data or {}).get(f"{axis}_{dirn}", ([], []))
        for tt, dv in zip(t, deviation_sec(t, m) if len(t) else []):
            by.setdefault(round(float(tt), 6), {})[dirn] = float(dv)
    rows = []
    for t in sorted(by):
        cw, ccw = by[t].get("cw"), by[t].get("ccw")
        rows.append((t, cw, ccw, (ccw - cw) if cw is not None and ccw is not None else None))
    return rows


def fmt(v, sign=False, digits=2):
    if v is None:
        return "—"
    return (f"{v:+.{digits}f}" if sign else f"{v:.{digits}f}") + "″"


def fmt_deg(a):
    from .rs_format import fmt_angle
    return fmt_angle(a)


class DetailDialog(QtWidgets.QDialog):
    """測っている間も開いたままにできる窓。本体の読みのたびに refresh() される。"""

    AUTO = "いまの位置に合わせる（自動）"

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("詳細表示（いまの位置）")
        self.setWindowFlag(QtCore.Qt.Tool, True)                 # 本体の上に浮かせる（本体も操作できる）
        self.setAttribute(QtCore.Qt.WA_ShowWithoutActivating, True)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(6)

        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("見る位置"))
        self.pick = QtWidgets.QComboBox()
        self.pick.currentIndexChanged.connect(lambda _i: self.refresh())
        row.addWidget(self.pick, 1)
        lay.addLayout(row)

        self.head = QtWidgets.QLabel()
        f = self.head.font()
        f.setPointSizeF(f.pointSizeF() * 1.5)
        f.setBold(True)
        self.head.setFont(f)
        lay.addWidget(self.head)
        self.sub = QtWidgets.QLabel()
        self.sub.setWordWrap(True)
        lay.addWidget(self.sub)

        # 大きい数字 3つ（再現: 再現CW・再現CCW・ロストモーション／分割: CW偏差・CCW偏差・ロストモーション）
        boxes = QtWidgets.QHBoxLayout()
        self.big = []
        for _ in range(3):
            fr = QtWidgets.QFrame()
            fr.setFrameShape(QtWidgets.QFrame.StyledPanel)
            v = QtWidgets.QVBoxLayout(fr)
            v.setContentsMargins(8, 4, 8, 4)
            cap = QtWidgets.QLabel()
            val = QtWidgets.QLabel()
            fv = val.font()
            fv.setPointSizeF(fv.pointSizeF() * 2.0)
            fv.setBold(True)
            val.setFont(fv)
            val.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            v.addWidget(cap)
            v.addWidget(val)
            boxes.addWidget(fr, 1)
            self.big.append((cap, val))
        lay.addLayout(boxes)

        self.cap1 = QtWidgets.QLabel()
        lay.addWidget(self.cap1)
        self.table = QtWidgets.QTableWidget(0, 3)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        lay.addWidget(self.table, 2)
        self.cap2 = QtWidgets.QLabel("ブロックごと（再現）")
        lay.addWidget(self.cap2)
        self.table2 = QtWidgets.QTableWidget(0, 4)
        self.table2.setHorizontalHeaderLabels(["位置", "再現 CW", "再現 CCW", "ロストモーション"])
        self.table2.verticalHeader().setVisible(False)
        self.table2.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table2.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        self.table2.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        lay.addWidget(self.table2, 0)
        note = QtWidgets.QLabel("偏差は補正前の値です。ロストモーション＝CCW−CW（再現は平均どうし）。読みのたびに自動で変わります。")
        note.setWordWrap(True)
        note.setStyleSheet("color: gray;")
        lay.addWidget(note)
        self._blocks_sig = None
        self.resize(560, min(700, max(420, QtWidgets.QApplication.primaryScreen().availableGeometry().height() - 40)))   # 画面より高くしない
        self.refresh()

    # ----- 中身 -----
    def _sync_pick(self, points):
        sig = tuple(points or ())
        if sig == self._blocks_sig:
            return
        self._blocks_sig = sig
        keep = self.pick.currentIndex()
        self.pick.blockSignals(True)
        self.pick.clear()
        self.pick.addItem(self.AUTO)
        for i, a in enumerate(points or ()):
            self.pick.addItem(f"再現 ブロック{i + 1}（{fmt_deg(a)}）")
        self.pick.setCurrentIndex(keep if 0 <= keep < self.pick.count() else 0)
        self.pick.blockSignals(False)
        self.pick.setEnabled(self.pick.count() > 1)

    def refresh(self):
        w = self.win
        seq = getattr(w, "seq", None)
        points = getattr(w, "rep_points", None) or []
        rep_data = getattr(w, "rep_data", None) or {}
        self._sync_pick(points)
        last = last_step(seq)
        nxt = seq.guide_text() if seq is not None and not seq.done() else None
        self.sub.setText(("次に測る位置: " + nxt) if nxt else ("測り終わっています" if last else "まだ読みがありません（測り始めると、ここに出ます）"))
        chosen = self.pick.currentIndex() - 1               # -1 = 自動
        if chosen >= 0 and chosen < len(points):
            self._show_rep(points, rep_data, chosen, None)
        elif last and last["kind"] == "rep":
            self._show_rep(points, rep_data, last["block"], last)
        elif last and last["kind"] == "div":
            self._show_div(getattr(w, "data", None), last)
        elif points and rep_data:
            self._show_rep(points, rep_data, 0, None)
        else:
            self.head.setText("—")
            for cap, val in self.big:
                cap.setText("")
                val.setText("")
            self.table.setRowCount(0)
            self.table2.setRowCount(0)
        self._show_blocks(points, rep_data, last)

    def _show_rep(self, points, rep_data, block, last):
        b = rep_block(points, rep_data, block)
        where = f"再現 ブロック{block + 1}/{len(points)}　{fmt_deg(b['angle'])}"
        if last:
            where += f"　（{last['dirn'].upper()} {last['rep'] + 1}/{last['repeats']}回目まで）"
        self.head.setText(where)
        for (cap, val), (c, v, sign) in zip(self.big, (("再現 CW（最大−最小）", b["cw_range"], False),
                                                       ("再現 CCW（最大−最小）", b["ccw_range"], False),
                                                       ("ロストモーション", b["lost"], True))):
            cap.setText(c)
            val.setText(fmt(v, sign, self.win.sec_digits()))
        self.cap1.setText("この位置の読み（偏差）")
        n = max(len(b["cw"]), len(b["ccw"]), (last or {}).get("repeats", 0))
        self.table.setColumnCount(3)
        self.table.setHorizontalHeaderLabels(["回", "CW", "CCW"])
        self.table.setRowCount(n)
        for r in range(n):
            cells = [f"{r + 1}", fmt(b["cw"][r], True) if r < len(b["cw"]) else "",
                     fmt(b["ccw"][r], True) if r < len(b["ccw"]) else ""]
            for c, t in enumerate(cells):
                it = QtWidgets.QTableWidgetItem(t)
                it.setTextAlignment(QtCore.Qt.AlignCenter)
                if last and r == last["rep"] and c == (1 if last["dirn"] == "cw" else 2):
                    it.setBackground(QtGui.QColor("#fff2a8"))      # いま読んだ所
                self.table.setItem(r, c, it)
        if last:
            self.table.scrollToItem(self.table.item(last["rep"], 0))

    def _show_div(self, data, last):
        axis = "wheel" if last["key"].startswith("wheel") else "worm"
        name, d = SERIES_NAME[last["key"]]
        self.head.setText(f"分割 {name} {d}　{fmt_deg(last['target'])}　（{last['no']}/{last['total']}点目）")
        rows = div_rows(data, axis)
        here = next((r for r in rows if abs(r[0] - last["target"]) < 1e-6), (last["target"], None, None, None))
        for (cap, val), (c, v, sign) in zip(self.big, (("CW の偏差", here[1], True), ("CCW の偏差", here[2], True),
                                                       ("ロストモーション", here[3], True))):
            cap.setText(c)
            val.setText(fmt(v, sign, self.win.sec_digits()))
        self.cap1.setText(f"{name}の位置ごと（偏差）")
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["位置", "CW", "CCW", "ロストモーション"])
        self.table.setRowCount(len(rows))
        cur = None
        for i, (t, cw, ccw, lost) in enumerate(rows):
            hit = abs(t - last["target"]) < 1e-6
            for c, txt in enumerate((fmt_deg(t), fmt(cw, True), fmt(ccw, True), fmt(lost, True))):
                it = QtWidgets.QTableWidgetItem(txt)
                it.setTextAlignment(QtCore.Qt.AlignCenter)
                if hit:
                    it.setBackground(QtGui.QColor("#fff2a8"))
                    cur = it
                self.table.setItem(i, c, it)
        if cur is not None:
            self.table.scrollToItem(cur)

    def _show_blocks(self, points, rep_data, last):
        show = bool(points) and bool(rep_data)             # 分割を測っている間（再現の読みがまだ無い）は出さない
        self.cap2.setVisible(show)
        self.table2.setVisible(show)
        if not show:
            return
        self.table2.setRowCount(len(points))
        # 行の数ぶんの高さにする（ブロックは 4〜6 くらい。表の中で動かさずに全部見える）
        h = self.table2.horizontalHeader().height() + 2 * self.table2.frameWidth()
        h += sum(self.table2.rowHeight(i) for i in range(len(points)))
        self.table2.setFixedHeight(min(h + 2, 260))
        cur = last["block"] if last and last["kind"] == "rep" else -1
        for i in range(len(points)):
            b = rep_block(points, rep_data, i)
            for c, txt in enumerate((f"{i + 1}（{fmt_deg(b['angle'])}）", fmt(b["cw_range"]),
                                     fmt(b["ccw_range"]), fmt(b["lost"], True))):
                it = QtWidgets.QTableWidgetItem(txt)
                it.setTextAlignment(QtCore.Qt.AlignCenter)
                if i == cur:
                    it.setBackground(QtGui.QColor("#fff2a8"))
                self.table2.setItem(i, c, it)
