# -*- coding: utf-8 -*-
"""はじめてモードの見た目の部品（2026-12-26。ゆうさんが決めた絵。色は「青が主」のまま）。

決まり: 黄色は「今押す所」1つだけ（右下のボタンか、頁の中のボタンのどちらか片方）。緑・赤・橙は知らせだけでボタンに使わない。
右下がまだ押せない時は点線の枠。下のボタンは「もどる」だけ白で、ほかは枠だけ。字は 13px より小さくしない。
流れ・頁・押す回数・窓は増やさない（ここにあるのは出し方だけ）。"""
from PySide6 import QtCore, QtGui, QtWidgets

BG, TOP, HEAD, LINE, INK, MUTE, YEL = "#2a4fa3", "#0f2466", "#1f3f96", "#173a8a", "#0f172a", "#475569", "#fbbf24"

# 窓全体の書式（easy_mode.QSS の後ろに足して、同じ名前の決まりを上書きする）
QSS = f"""
QPushButton#next, QPushButton#next[go="true"] {{ background:{YEL}; color:#1f2937; font-size:18px; font-weight:800; border:1px solid #b7791f; border-radius:10px; padding:8px 22px; min-height:28px; }}
QPushButton#next:disabled {{ background:#3b5cab; color:#d6e4ff; font-size:16px; font-weight:700; border:1px dashed #8ea6de; }}
QPushButton#act {{ background:{YEL}; color:#1f2937; font-size:18px; font-weight:800; border:1px solid #b7791f; border-radius:10px; padding:11px 22px; }}
QPushButton#act[quiet="true"] {{ background:#ffffff; color:{HEAD}; border:1px solid {LINE}; font-size:16px; font-weight:700; }}
QPushButton#act:disabled {{ background:#f1f5f9; color:#94a3b8; border:1px solid #c3cfe6; }}
QPushButton#back {{ background:#ffffff; color:{INK}; border:1px solid {LINE}; border-radius:8px; }}
QPushButton#fallback {{ background:#ffffff; color:{HEAD}; border:1px solid {LINE}; border-radius:8px; }}
QLabel#why {{ font-size:14px; color:#334155; background:#eef3fc; border:0; border-radius:8px; padding:8px 12px; }}
"""


def quiet_button(extra=""):
    """下の段の静かなボタン（枠だけ）の書式。"""
    return ("QPushButton{background:transparent;color:#ffffff;font-size:14px;font-weight:700;border:1px solid #8ea6de;"
            "border-radius:8px;padding:6px 14px;min-height:24px;text-decoration:none;" + extra + "}QPushButton:hover{background:#3b5cab;}")


# 表の行の名前の「？」: 枠の無い小さい字（押した時の動きは同じ）
QHEAD = ("QPushButton{border:0;background:transparent;padding:0 1px;min-height:0;font-size:13px;font-weight:700;color:#1f3f96;"
         "text-align:left;text-decoration:none;}QPushButton:hover{color:#2a4fa3;text-decoration:underline;}")


def settle_primary(box, primary):
    """頁の中の大きいボタン（act）の色を決める。右下が押せる時は白（黄色は1つだけ）、右下が押せない時は黄色。"""
    if box is None or primary is None:
        return
    quiet = primary.isEnabled() and not primary.isHidden()
    for b in box.findChildren(QtWidgets.QPushButton, "act"):
        if bool(b.property("quiet")) != quiet:
            b.setProperty("quiet", quiet)
            b.style().unpolish(b)
            b.style().polish(b)


def art_tag(kind_machine):
    """左の枠の上の札「機械で」「PC で」。"""
    lb = QtWidgets.QLabel("機械で" if kind_machine else "PC で")
    set_tag(lb, kind_machine)
    lb.setSizePolicy(QtWidgets.QSizePolicy.Maximum, QtWidgets.QSizePolicy.Fixed)
    return lb


def set_tag(lb, kind_machine):
    lb.setText("機械で" if kind_machine else "PC で")
    css = (f"background:{TOP}; color:#ffffff;" if kind_machine else f"background:#e3ecff; color:{HEAD}; border:1px solid #9db4ea;")
    lb.setStyleSheet(css + " border-radius:12px; padding:0 10px; font-size:13px; font-weight:700;")
    lb.setFixedHeight(24)


class Summary(QtWidgets.QWidget):
    """左の枠の下の「ここまでに決まったこと」。今ある値を出し直すだけ（新しい読み取り・判定はしない）。"""

    KEYS = ("製品", "モーター", "号機", "つなぐ軸", "書く値")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("decided")
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        self.setStyleSheet("QWidget#decided{background:#ffffff;}")
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(4, 0, 4, 0)
        v.setSpacing(0)
        head = QtWidgets.QLabel("ここまでに決まったこと")
        head.setStyleSheet(f"font-size:14px; font-weight:800; color:{HEAD}; padding-bottom:4px; background:transparent;")
        v.addWidget(head)
        self.rows = {}
        for key in self.KEYS:
            row = QtWidgets.QFrame()
            row.setObjectName("sumrow")
            row.setStyleSheet("QFrame#sumrow{background:#ffffff; border:0; border-top:1px solid #e2e8f3; border-radius:0;}")
            row.setMinimumHeight(30)
            h = QtWidgets.QHBoxLayout(row)
            h.setContentsMargins(0, 3, 0, 3)
            h.setSpacing(8)
            mark = QtWidgets.QLabel("")
            mark.setFixedSize(18, 18)
            mark.setAlignment(QtCore.Qt.AlignCenter)
            name = QtWidgets.QLabel(key)
            name.setFixedWidth(70)
            name.setStyleSheet(f"font-size:14px; font-weight:600; color:{MUTE}; background:transparent;")
            val = QtWidgets.QLabel("")
            val.setWordWrap(True)
            val.setMinimumWidth(10)
            h.addWidget(mark)
            h.addWidget(name)
            h.addWidget(val, 1)
            v.addWidget(row)
            self.rows[key] = (mark, val)
        self._shown = None

    def set_rows(self, rows):
        """rows = {見出し: (文, 決まったか)}。"""
        if rows == self._shown:
            return
        self._shown = dict(rows)
        for key, (mark, val) in self.rows.items():
            text, ok = rows.get(key, ("", False))
            val.setText(text)
            val.setStyleSheet(f"font-size:15px; background:transparent; font-weight:{700 if ok else 500}; color:{INK if ok else '#64748b'};")
            mark.setText("✓" if ok else "")
            mark.setStyleSheet("background:#22c55e; color:#ffffff; border-radius:9px; font-size:13px; font-weight:900;" if ok else
                               "background:transparent; border:1px dashed #94a3b8; border-radius:9px;")


# ------------------------------------------------------------------ 号機の一覧（表の形）
UNIT_ROLE = QtCore.Qt.UserRole + 1     # {"unit","cnc","caps":[(軸,容量,合うか)],"notes":[文],"star":bool}
COL_UNIT, COL_CNC = 34, 134            # 行の左からの位置（丸・号機・制御装置）


class UnitDelegate(QtWidgets.QStyledItemDelegate):
    """号機の一覧の1行を「丸｜号機｜制御装置｜軸と容量の札」で描く。合う容量の軸は緑の札。
    行の文字（item.text()）は前のまま（実績・外した理由・前回・★ はその下の行に出す）。"""

    def __init__(self, px, parent=None):
        super().__init__(parent)
        self.px = max(13, int(px))

    def _font(self, base, px, bold=False):
        f = QtGui.QFont(base)
        f.setPixelSize(int(px))
        f.setBold(bold)
        return f

    def _layout(self, opt, d, width):
        """札の場所と、下に足す文。(札[(x, y, 幅, 文, 合う)], 文, 高さ)。"""
        fm = QtGui.QFontMetrics(self._font(opt.font, self.px - 2, True))
        x0 = COL_CNC + max(86, fm.horizontalAdvance("31i-MODEL "))
        x, y, chips = x0, 4, []
        for ax, cap, fit in d["caps"]:
            w = max(48, fm.horizontalAdvance(f"{ax} {cap}") + 14)
            if x + w > width - 6 and x > x0:
                x, y = x0, y + 27
            chips.append((x, y, w, f"{ax} {cap}", fit))
            x += w + 6
        h = y + 28
        note = "　".join(d["notes"])
        note_rect = None
        if note:
            fm2 = QtGui.QFontMetrics(self._font(opt.font, 13))
            r = fm2.boundingRect(QtCore.QRect(0, 0, max(100, width - COL_UNIT - 8), 2000), QtCore.Qt.TextWordWrap, note)
            note_rect = (COL_UNIT, h - 1, max(100, width - COL_UNIT - 8), r.height())
            h += r.height() + 2
        return chips, (note, note_rect), max(h, 34)

    def _width(self, opt):
        w = opt.widget.viewport().width() if opt.widget is not None else opt.rect.width()
        return max(360, w)

    def sizeHint(self, opt, index):
        d = index.data(UNIT_ROLE)
        if not d:
            return QtCore.QSize(100, 30)                      # 区切りの見出し
        return QtCore.QSize(100, self._layout(opt, d, self._width(opt))[2])

    def paint(self, p, opt, index):
        d = index.data(UNIT_ROLE)
        p.save()
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        r = opt.rect
        if not d:
            p.fillRect(r, QtGui.QColor("#eef3fc"))
            p.setFont(self._font(opt.font, 13, True))
            p.setPen(QtGui.QColor(MUTE))
            p.drawText(r.adjusted(10, 0, -4, 0), QtCore.Qt.AlignVCenter, str(index.data(QtCore.Qt.DisplayRole) or ""))
            p.restore()
            return
        sel = bool(opt.state & QtWidgets.QStyle.State_Selected)
        p.fillRect(r, QtGui.QColor("#e3ecff" if sel else "#ffffff"))
        p.setPen(QtGui.QColor("#e2e8f3"))
        p.drawLine(r.bottomLeft(), r.bottomRight())
        chips, (note, note_rect), _h = self._layout(opt, d, r.width())
        cy = r.top() + 17
        if sel:
            p.setPen(QtGui.QPen(QtGui.QColor(HEAD), 2))
            p.setBrush(QtCore.Qt.NoBrush)
            p.drawRect(r.adjusted(1, 1, -1, -2))
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(QtGui.QColor(HEAD))
            p.drawEllipse(QtCore.QPointF(r.left() + 18, cy), 10, 10)
            p.setPen(QtGui.QPen(QtGui.QColor("#ffffff"), 2.4, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
            p.drawPolyline([QtCore.QPointF(r.left() + 13, cy), QtCore.QPointF(r.left() + 16.5, cy + 4), QtCore.QPointF(r.left() + 23, cy - 4)])
        else:
            p.setPen(QtGui.QPen(QtGui.QColor("#94a3b8"), 1.5))
            p.setBrush(QtCore.Qt.NoBrush)
            p.drawEllipse(QtCore.QPointF(r.left() + 18, cy), 9, 9)
        p.setFont(self._font(opt.font, self.px + 1, True))
        p.setPen(QtGui.QColor(INK))
        p.drawText(QtCore.QRect(r.left() + COL_UNIT, r.top(), COL_CNC - COL_UNIT, 34), QtCore.Qt.AlignVCenter,
                   ("★ " if d["star"] else "") + f"{d['unit']}号機")
        p.setFont(self._font(opt.font, self.px - 2))
        p.setPen(QtGui.QColor("#334155"))
        p.drawText(QtCore.QRect(r.left() + COL_CNC, r.top(), 130, 34), QtCore.Qt.AlignVCenter, d["cnc"])
        for x, y, w, text, fit in chips:
            box = QtCore.QRectF(r.left() + x, r.top() + y + 1, w, 24)
            p.setPen(QtGui.QPen(QtGui.QColor("#86c79f" if fit else "#e2e8f0"), 1))
            p.setBrush(QtGui.QColor("#dcfce7" if fit else "#f1f5f9"))
            p.drawRoundedRect(box, 5, 5)
            p.setFont(self._font(opt.font, self.px - 2, fit))
            p.setPen(QtGui.QColor("#166534" if fit else MUTE))
            p.drawText(box, QtCore.Qt.AlignCenter, text)
        if note:
            x, y, w, h = note_rect
            p.setFont(self._font(opt.font, 13))
            p.setPen(QtGui.QColor(MUTE))
            p.drawText(QtCore.QRect(r.left() + x, r.top() + y, w, h), QtCore.Qt.TextWordWrap, note)
        p.restore()


# ------------------------------------------------------------------ 小さいボタンを折り返して並べる段
class FlowRow(QtWidgets.QLayout):
    """横に並べて、入りきらない分は下の段へ（「やりたい時だけ押します」の段）。"""

    def __init__(self, gap=8, parent=None):
        super().__init__(parent)
        self._items = []
        self._gap = gap
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return QtCore.Qt.Orientations(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._place(QtCore.QRect(0, 0, width, 0), False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._place(rect, True)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QtCore.QSize()
        for it in self._items:
            size = size.expandedTo(it.minimumSize())
        return size

    def _place(self, rect, apply):
        x, y, line = rect.x(), rect.y(), 0
        for it in self._items:
            hint = it.sizeHint()
            w = min(hint.width(), rect.width())
            if x > rect.x() and x + w > rect.right() + 1:
                x, y, line = rect.x(), y + line + self._gap, 0
            if apply:
                it.setGeometry(QtCore.QRect(x, y, w, hint.height()))
            x += w + self._gap
            line = max(line, hint.height())
        return y + line - rect.y()


SMALL_CSS = ("QPushButton{background:#ffffff;color:#1f3f96;font-size:14px;font-weight:700;border:1px solid #173a8a;"
             "border-radius:8px;padding:7px 12px;text-decoration:none;}QPushButton:hover{background:#eef3fc;}"
             "QPushButton:disabled{color:#94a3b8;border-color:#c3cfe6;background:#f1f5f9;}")


# ------------------------------------------------------------------ 「何で回しますか」の1つの枠
class OptionCard(QtWidgets.QPushButton):
    """丸＋見出し＋説明を1つの枠に。選んだ物は青い枠。text() は見出し（前のまま）で、描くのは中のラベル。"""

    def __init__(self, head_px, sub_px, sub, parent=None):
        super().__init__(parent)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.on = False
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(46, 6, 12, 7)
        v.setSpacing(1)
        self.head = QtWidgets.QLabel("")
        self.sub = QtWidgets.QLabel(sub)
        for lb, css in ((self.head, f"font-size:{int(head_px)}px; font-weight:800; color:{INK};"),
                        (self.sub, f"font-size:{max(13, int(sub_px))}px; color:{MUTE};")):
            lb.setWordWrap(True)
            lb.setStyleSheet(css + " background:transparent;")
            lb.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
            v.addWidget(lb)
        sp = QtWidgets.QSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Fixed)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)

    def set_state(self, on, head):
        self.on = on
        self.setText(("✓ " if on else "　") + head)
        self.head.setText(head)
        self.update()

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self.layout().totalHeightForWidth(w)

    def sizeHint(self):
        w = self.width() if self.width() > 100 else 600
        return QtCore.QSize(300, self.heightForWidth(w))

    def minimumSizeHint(self):
        return QtCore.QSize(300, self.heightForWidth(self.width() if self.width() > 100 else 600))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        h = self.heightForWidth(self.width())
        if self.minimumHeight() != h:
            self.setMinimumHeight(h)

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        r = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QtGui.QPen(QtGui.QColor(HEAD if self.on else "#9db4ea"), 2 if self.on else 1))
        p.setBrush(QtGui.QColor("#eaf0ff" if self.on else "#ffffff"))
        p.drawRoundedRect(r, 9, 9)
        c = QtCore.QPointF(24, r.center().y())
        p.setPen(QtGui.QPen(QtGui.QColor(HEAD if self.on else "#94a3b8"), 2))
        p.setBrush(QtGui.QColor("#ffffff"))
        p.drawEllipse(c, 11, 11)
        if self.on:
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(QtGui.QColor(HEAD))
            p.drawEllipse(c, 6, 6)


# ------------------------------------------------------------------ 保存の頁の左「いま保存する結果」
TONES = {"stop": ("#fdecec", "#e58a8a", "#b91c1c"), "ok": ("#e8f6ee", "#86c79f", "#166534"),
         "warn": ("#fff4e0", "#e9b866", "#8a4b00")}


class ResultCard(QtWidgets.QWidget):
    """これから保存する結果のまとめ（結果の頁と同じ判定と値を出し直すだけ）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("resultcard")
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(4, 0, 4, 0)
        v.setSpacing(8)
        head = QtWidgets.QLabel("いま保存する結果")
        head.setStyleSheet(f"font-size:14px; font-weight:800; color:{HEAD};")
        v.addWidget(head)
        self.box = QtWidgets.QFrame()
        self.box.setObjectName("verdictbox")
        bv = QtWidgets.QVBoxLayout(self.box)
        bv.setContentsMargins(10, 8, 10, 8)
        bv.setSpacing(2)
        self.title = QtWidgets.QLabel("")
        self.title.setWordWrap(True)
        bv.addWidget(self.title)
        self.rows = QtWidgets.QLabel("")
        self.rows.setTextFormat(QtCore.Qt.RichText)
        bv.addWidget(self.rows)
        v.addWidget(self.box)
        v.addStretch(1)
        self.facts = QtWidgets.QLabel("")
        self.facts.setTextFormat(QtCore.Qt.RichText)
        self.facts.setWordWrap(True)
        v.addWidget(self.facts)
        self._shown = None

    def show_result(self, tone, title, items, facts):
        """tone = stop/ok/warn、items = [(項目, 値)]、facts = [(見出し, 値)]。"""
        key = (tone, title, tuple(items), tuple(facts))
        if key == self._shown:
            return
        self._shown = key
        bg, line, ink = TONES.get(tone, TONES["warn"])
        self.box.setStyleSheet(f"QFrame#verdictbox{{background:{bg}; border:1px solid {line}; border-radius:9px;}}"
                               " QLabel{background:transparent; border:0;}")
        self.title.setText(title)
        self.title.setStyleSheet(f"font-size:16px; font-weight:800; color:{ink};")
        rows = "".join(f"<tr><td style='padding:2px 0;'><b>{n}</b></td><td align='right' style='padding:2px 0;'><b>{val}</b></td></tr>"
                       for n, val in items[:6])
        if len(items) > 6:
            rows += f"<tr><td colspan='2'>ほか {len(items) - 6} 件</td></tr>"
        self.rows.setText(f"<table width='100%' style='color:{ink}; font-size:14px;'>{rows}</table>" if rows else "")
        self.rows.setVisible(bool(rows))
        self.facts.setText("<table>" + "".join(
            f"<tr><td style='padding:3px 8px 3px 0; color:{MUTE}; font-size:14px;'>{k}</td>"
            f"<td style='padding:3px 0; font-size:15px; font-weight:700; color:{INK};'>{val}</td></tr>"
            for k, val in facts) + "</table>")
