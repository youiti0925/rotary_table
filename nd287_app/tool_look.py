# -*- coding: utf-8 -*-
"""道具（その他 ▾ の一覧と、その中の窓）の新しい見た目の部品（2026-12-25 絵の担当 Fable の案を実装）。

見た目と並べ方だけ。中の処理・呼ぶ先・押せる/押せないは持たない。
決まり: 青が主（主画面の「色1」と同じ色）／上の帯（名前・一言・札）・白い枠と題の帯・下の帯（右に閉じると主ボタン）／
黄色は「今押す所」1つ／字はアプリの字の大きさのまま（字7でも字12でも同じ並べ方で収まる。文字サイズで画面を分けない）。
色は themes.BIG_STYLE と同じ。
"""
from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

from .themes import BIG_STYLE as S

GROUND, TOP, BAND, LINE = S["ground"], S["bar_bg"], S["band_bg"], S["card_border"]
SOFT, FIELD_LINE, FIELD_BG = "#eef3fc", "#9db0d6", "#f6f8fc"
YEL = S["now_bg"]

# 絵の部品（絵の担当 gen.py の線画と同じ形）
_ICONS = {
    "grid": '<rect x="4" y="4" width="7" height="7" rx="1"/><rect x="13" y="4" width="7" height="7" rx="1"/><rect x="4" y="13" width="7" height="7" rx="1"/><rect x="13" y="13" width="7" height="7" rx="1"/>',
    "table": '<rect x="4" y="5" width="16" height="14" rx="1.5"/><path d="M4 10h16M10 5v14"/>',
    "bars": '<path d="M5 20V10M12 20V4M19 20v-7"/>',
    "link": '<path d="M9 15l6-6"/><path d="M10 6l1-1a4.2 4.2 0 016 6l-1 1M14 18l-1 1a4.2 4.2 0 01-6-6l1-1"/>',
    "laser": '<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1"/>',
    "code": '<path d="M8 8l-4 4 4 4M16 8l4 4-4 4M13.5 5l-3 14"/>',
    "stack": '<path d="M12 4l8 4-8 4-8-4z"/><path d="M4 12l8 4 8-4M4 16l8 4 8-4"/>',
    "angle": '<path d="M4 19h16M4 19L16 6"/><path d="M11 19a7 7 0 00-2-5"/>',
    "wave": '<path d="M3 13c2.5-7 5-7 7.5 0s5 7 7.5 0l3-5"/>',
    "doc": '<path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4M10 12h5M10 16h5"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "book": '<path d="M5 4h11a3 3 0 013 3v13H8a3 3 0 01-3-3z"/><path d="M5 17a3 3 0 013-3h11"/>',
    "bell": '<path d="M6 16V11a6 6 0 0112 0v5l2 2H4z"/><path d="M10 21h4"/>',
    "pdf": '<path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4M9.5 16l2-5 2 5M10 14.5h3"/>',
    "past": '<path d="M4 7h16v12H4z"/><path d="M4 7l2-3h5l2 3M8 12h8"/>',
    "redo": '<path d="M19 12a7 7 0 11-2.5-5.4"/><path d="M19 4v5h-5"/>',
    "power": '<path d="M12 4v8"/><path d="M7 7a7 7 0 1010 0"/>',
    "user": '<circle cx="12" cy="8.5" r="3.5"/><path d="M5 20a7 7 0 0114 0"/>',
    "play": '<path d="M8 5l11 7-11 7z"/>',
    "old": '<path d="M5 5h14v14H5z"/><path d="M9 9h6M9 13h6"/>',
    "list": '<path d="M8 6h12M8 12h12M8 18h12M4 6v.01M4 12v.01M4 18v.01"/>',
    "search": '<circle cx="11" cy="11" r="6"/><path d="M16 16l4 4"/>',
    "folder": '<path d="M3 7h6l2 2h10v10H3z"/>',
    "print": '<path d="M7 9V4h10v5M7 17H4v-7h16v7h-3M7 14h10v6H7z"/>',
    "save": '<path d="M5 4h11l3 3v13H5z"/><path d="M8 4v5h7V4M8 20v-6h8v6"/>',
    "shield": '<path d="M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6z"/>',
    "warn": '<path d="M12 4l9 16H3z"/><path d="M12 10v5M12 17.5v.01"/>',
    "dot": '<circle cx="12" cy="12" r="4"/>',
}
_icon_cache: dict = {}


def icon_pixmap(name, size=18, color=BAND, width=2.1):
    """線画のアイコンを絵にする。QtSvg が無い環境では None（絵が無いだけで、文字は同じに出る）。"""
    key = (name, size, color)
    if key in _icon_cache:
        return _icon_cache[key]
    pm = None
    try:
        from PySide6 import QtSvg
        body = _ICONS.get(name) or _ICONS["dot"]
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
               f'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')
        r = QtSvg.QSvgRenderer(QtCore.QByteArray(svg.encode("utf-8")))
        dpr = 2
        pm = QtGui.QPixmap(size * dpr, size * dpr)
        pm.fill(QtCore.Qt.transparent)
        p = QtGui.QPainter(pm)
        r.render(p)
        p.end()
        pm.setDevicePixelRatio(dpr)
    except Exception:
        pm = None
    _icon_cache[key] = pm
    return pm


def icon_label(name, size=18, color=BAND):
    lab = QtWidgets.QLabel()
    lab.setFixedSize(size, size)
    pm = icon_pixmap(name, size, color)
    if pm is not None:
        lab.setPixmap(pm)
    lab.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
    return lab


# ----------------------------------------------------------------------------- 窓の共通の見た目（QSS）
SKIN = f"""
QDialog#tl {{ background: {GROUND}; }}
QListWidget#tlNav {{ background: #ffffff; border: 1px solid {LINE}; border-radius: 10px; padding: 6px; outline: 0; }}
QListWidget#tlNav::item {{ padding: 8px 12px; border-radius: 7px; color: {S["text"]}; }}
QListWidget#tlNav::item:selected {{ background: {BAND}; color: #ffffff; font-weight: 700; }}
QListWidget#tlNav::item:hover:!selected {{ background: {SOFT}; }}
QDialog#tl QScrollArea {{ background: transparent; border: none; }}
QDialog#tl QScrollArea > QWidget > QWidget {{ background: transparent; }}
QDialog#tl QStackedWidget {{ background: transparent; }}
QFrame#tlHead, QFrame#tlFoot {{ background: {TOP}; border: none; border-radius: 0px; }}
QFrame#tlHead QLabel, QFrame#tlFoot QLabel {{ background: transparent; color: #ffffff; }}
QLabel#tlTitle {{ font-weight: 800; color: #ffffff; }}
QLabel#tlHint {{ color: #d6e4ff; }}
QFrame#tlCard {{ background: #ffffff; border: 1px solid {LINE}; border-radius: 10px; }}
QFrame#tlCard QWidget#tlPlain, QFrame#tlCard QStackedWidget {{ background: transparent; }}
QDialog#tl QWidget#tlPlain {{ background: transparent; }}
QFrame#tlCard QLabel {{ background: transparent; color: {S["text"]}; }}
QFrame#tlCard QCheckBox, QFrame#tlCard QRadioButton {{ background: transparent; color: {S["text"]}; }}
QLabel#tlCardTitle {{ background: {BAND}; color: #ffffff; font-weight: 700; padding: 5px 12px;
    border-top-left-radius: 9px; border-top-right-radius: 9px; }}
QLabel#tlCardNote {{ background: {BAND}; color: #d6e4ff; padding: 5px 12px; border-top-right-radius: 9px; }}
QFrame#tlCard QLineEdit, QFrame#tlCard QComboBox, QFrame#tlCard QAbstractSpinBox {{
    background: {FIELD_BG}; border: 1px solid {FIELD_LINE}; border-radius: 7px; color: {S["text"]}; }}
QFrame#tlCard QLineEdit:focus, QFrame#tlCard QComboBox:focus, QFrame#tlCard QAbstractSpinBox:focus {{ border: 1px solid {BAND}; }}
QFrame#tlCard QPushButton, QFrame#tlFoot QPushButton {{
    background: #ffffff; border: 1px solid {FIELD_LINE}; border-radius: 8px; color: {BAND}; font-weight: 700; padding: 4px 12px; }}
QFrame#tlCard QPushButton:hover, QFrame#tlFoot QPushButton:hover {{ background: {SOFT}; border-color: {BAND}; }}
QFrame#tlCard QPushButton:disabled, QFrame#tlFoot QPushButton:disabled {{
    background: #e6ebf4; border: 1px solid #c5cfdf; color: #64748b; }}
QFrame#tlCard QPushButton#now, QFrame#tlFoot QPushButton#now {{ background: {YEL}; border: 1px solid #b7791f; color: #1f2937; }}
QDialog#tl QPushButton#now {{ background: {YEL}; border: 1px solid #b7791f; color: #1f2937; font-weight: 700; border-radius: 8px; padding: 4px 12px; }}
QDialog#tl QPushButton#now:disabled {{ background: #e6ebf4; border: 1px solid #c5cfdf; color: #64748b; }}
QFrame#tlCard QPushButton#now:hover, QFrame#tlFoot QPushButton#now:hover {{ background: #f5b014; }}
QFrame#tlCard QPushButton#now:disabled, QFrame#tlFoot QPushButton#now:disabled {{ background: #e6ebf4; border: 1px solid #c5cfdf; color: #64748b; }}
QFrame#tlFoot QPushButton#close, QFrame#tlCard QPushButton#close {{ color: {S["text"]}; }}
QFrame#tlFoot QPushButton#danger, QFrame#tlCard QPushButton#danger {{ border: 1.5px solid #dc2626; color: #b91c1c; }}
QFrame#tlCard QTableWidget, QFrame#tlCard QTableView {{ border: 1px solid #c3cfe6; border-radius: 6px; gridline-color: #e7edf8;
    alternate-background-color: #f6f8fc; }}
QDialog#tl QTableWidget, QDialog#tl QTableView {{ selection-background-color: #dbe7fb; selection-color: #1e293b; }}
QDialog#tl QTableView::item:selected {{ background: #dbe7fb; color: #1e293b; font-weight: 700; }}
QFrame#tlCard[bare="true"] {{ background: transparent; border: none; }}
QFrame#tlCard QHeaderView::section {{ background: {SOFT}; color: {BAND}; font-weight: 700; border: none;
    border-right: 1px solid #dbe4f5; border-bottom: 1px solid #c3cfe6; padding: 3px 4px; }}
QDialog#tl QTabBar::tab, QFrame#tlCard QTabBar::tab {{ background: {SOFT}; color: #64748b; padding: 3px 16px; margin-right: 4px; border: 1px solid #c3cfe6;
    border-top-left-radius: 8px; border-top-right-radius: 8px; }}
QDialog#tl QTabBar::tab:selected, QFrame#tlCard QTabBar::tab:selected {{ background: #ffffff; color: {BAND}; font-weight: 700; border-bottom: 2px solid {BAND}; }}
QFrame#tlCard QTabWidget>QWidget>QWidget {{ background: #ffffff; }}
QFrame#tlCard QTabWidget::pane {{ border: none; top: -1px; background: #ffffff; }}
QFrame#tlCard QTableCornerButton::section {{ background: {SOFT}; border: none; }}
QFrame#tlCard QListWidget {{ border: none; background: #ffffff; }}
QDialog#tl QGroupBox {{ background: #ffffff; border: 1px solid {LINE}; border-radius: 10px; margin-top: 0px; padding: 1.9em 8px 6px 8px; color: {S["text"]}; }}
QDialog#tl QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top left; background: {BAND}; color: #ffffff;
    padding: 3px 14px; border-top-left-radius: 9px; border-bottom-right-radius: 9px; font-weight: 700; }}
QDialog#tl QGroupBox QLabel, QDialog#tl QGroupBox QCheckBox {{ background: transparent; color: {S["text"]}; }}
QDialog#tl QGroupBox QLineEdit, QDialog#tl QGroupBox QComboBox, QDialog#tl QGroupBox QAbstractSpinBox {{
    background: {FIELD_BG}; border: 1px solid {FIELD_LINE}; border-radius: 7px; }}
QDialog#tl QGroupBox QPushButton {{ background: #ffffff; border: 1px solid {FIELD_LINE}; border-radius: 8px; color: {BAND}; font-weight: 700; padding: 4px 12px; }}
QDialog#tl QGroupBox QPushButton:hover {{ background: {SOFT}; border-color: {BAND}; }}
QDialog#tl QGroupBox QPushButton:disabled {{ background: #e6ebf4; border: 1px solid #c5cfdf; color: #64748b; }}
QDialog#tl QGroupBox QPushButton#primary {{ background: {YEL}; border: 1px solid #b7791f; color: #1f2937; }}
QDialog#tl QGroupBox QPushButton#primary:disabled {{ background: #e6ebf4; border: 1px solid #c5cfdf; color: #64748b; }}
QDialog#tl QGroupBox QProgressBar {{ border: 1px solid #c3cfe6; border-radius: 6px; background: {FIELD_BG}; color: {S["text"]}; text-align: center; }}
QDialog#tl QGroupBox QProgressBar::chunk {{ background: {BAND}; border-radius: 5px; }}
QDialog#tl QGroupBox QPlainTextEdit {{ background: {FIELD_BG}; border: 1px solid #c3cfe6; border-radius: 6px; }}
QDialog#tl QGroupBox QTableWidget, QDialog#tl QGroupBox QTableView {{ border: 1px solid #c3cfe6; border-radius: 6px; gridline-color: #e7edf8; }}
QDialog#tl QGroupBox QHeaderView::section {{ background: {SOFT}; color: {BAND}; font-weight: 700; border: none;
    border-right: 1px solid #dbe4f5; border-bottom: 1px solid #c3cfe6; padding: 3px 4px; }}
"""


def fix_title_font(lab, extra=2):
    f = lab.font()
    f.setBold(True)
    f.setPointSizeF(max(f.pointSizeF(), 1) + extra)
    lab.setFont(f)


class Head(QtWidgets.QFrame):
    """上の帯: 窓の名前（太字）・一言・右に札（右の部品を足せる）。"""

    def __init__(self, title, hint="", parent=None):
        super().__init__(parent)
        self.setObjectName("tlHead")
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        self.lay = QtWidgets.QHBoxLayout(self)
        self.lay.setContentsMargins(14, 7, 14, 7)
        self.lay.setSpacing(12)
        self.lbl_title = QtWidgets.QLabel(title)
        self.lbl_title.setObjectName("tlTitle")
        fix_title_font(self.lbl_title, 3)
        self.lay.addWidget(self.lbl_title)
        self.lbl_hint = QtWidgets.QLabel(hint)
        self.lbl_hint.setObjectName("tlHint")
        self.lbl_hint.setWordWrap(False)
        self.lay.addWidget(self.lbl_hint, 1)
        self.lbl_hint.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)   # 幅が足りない時は一言が縮む（名前は切れない）
        self.lbl_hint.setVisible(bool(hint))

    def add_right(self, widget):
        widget.setSizePolicy(QtWidgets.QSizePolicy.Maximum, QtWidgets.QSizePolicy.Fixed)      # 札は高さ26ほど（帯の高さまで伸ばさない）
        self.lay.addWidget(widget, 0, QtCore.Qt.AlignVCenter)
        return widget


class Foot(QtWidgets.QFrame):
    """下の帯: 左に危ない/補助、右に 閉じる・主ボタン。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("tlFoot")
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        self.lay = QtWidgets.QHBoxLayout(self)
        self.lay.setContentsMargins(14, 8, 14, 8)
        self.lay.setSpacing(8)
        self._stretched = False

    def left(self, *widgets):
        for w in widgets:
            self.lay.addWidget(w)

    def right(self, *widgets):
        if not self._stretched:
            self.lay.addStretch(1)
            self._stretched = True
        for w in widgets:
            self.lay.addWidget(w)


class Card(QtWidgets.QFrame):
    """白い枠と題の帯。body に中身を入れる（QVBoxLayout）。note は題の帯の右に出す小さい字。"""

    def __init__(self, title="", note="", parent=None):
        super().__init__(parent)
        self.setObjectName("tlCard")
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.lbl_note = None
        if title:
            bar = QtWidgets.QWidget()
            bar.setObjectName("tlCardBar")
            bar.setAttribute(QtCore.Qt.WA_StyledBackground, True)
            bar.setStyleSheet(f"QWidget#tlCardBar{{background:{BAND};border-top-left-radius:9px;border-top-right-radius:9px;}}")
            h = QtWidgets.QHBoxLayout(bar)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(0)
            self.lbl_title = QtWidgets.QLabel(title)
            self.lbl_title.setObjectName("tlCardTitle")
            self.lbl_title.setStyleSheet("QLabel#tlCardTitle{background:transparent;color:#ffffff;font-weight:700;padding:5px 12px;}")
            h.addWidget(self.lbl_title)
            h.addStretch(1)
            if note:
                self.lbl_note = QtWidgets.QLabel(note)
                self.lbl_note.setObjectName("tlCardNote")
                self.lbl_note.setStyleSheet("QLabel#tlCardNote{background:transparent;color:#d6e4ff;padding:5px 12px;}")
                h.addWidget(self.lbl_note)
            self._bar_lay = h
            outer.addWidget(bar)
        self.body = QtWidgets.QVBoxLayout()
        self.body.setContentsMargins(10, 8, 10, 8)
        self.body.setSpacing(6)
        outer.addLayout(self.body, 1)

    def add_right(self, widget):
        """題の帯の右に部品を足す（凡例・件数など）。"""
        widget.setStyleSheet(widget.styleSheet())
        self._bar_lay.addWidget(widget)
        self._bar_lay.addSpacing(8)
        return widget


def skin(dlg, title, hint="", chip=None):
    """窓を新しい見た目の骨組みにする。返す: (head, root) — root は QVBoxLayout（head の下に body、その下に foot を足す）。
    既存の layout があれば呼ぶ前に外してあること。"""
    dlg.setObjectName("tl")
    dlg.setAttribute(QtCore.Qt.WA_StyledBackground, True)
    dlg.setStyleSheet(dlg.styleSheet() + SKIN)
    root = QtWidgets.QVBoxLayout(dlg)
    root.setContentsMargins(0, 0, 0, 0)
    root.setSpacing(0)
    head = Head(title, hint)
    if chip is not None:
        head.add_right(chip)
    root.addWidget(head)
    return head, root


def plain(widget):
    widget.setObjectName("tlPlain")
    widget.setAttribute(QtCore.Qt.WA_StyledBackground, True)
    return widget


def body_box(root, margins=(10, 10, 10, 10), spacing=10, scroll=False):
    """head と foot の間の、青い地の部分。返す: QVBoxLayout。
    scroll=True は、画面より小さくなった時だけ動かし棒が出る入れ物に入れる（中身が必ず収まる。今までの wrap_scrollable と同じ役目）。"""
    w = QtWidgets.QWidget()
    w.setObjectName("tlGround")
    w.setAttribute(QtCore.Qt.WA_StyledBackground, True)
    w.setStyleSheet(f"QWidget#tlGround{{background:{GROUND};}}")
    lay = QtWidgets.QVBoxLayout(w)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    if scroll:
        sa = QtWidgets.QScrollArea()
        sa.setObjectName("tlScroll")
        sa.setWidgetResizable(True)
        sa.setFrameShape(QtWidgets.QFrame.NoFrame)
        sa.setStyleSheet(f"QScrollArea#tlScroll{{background:{GROUND};border:none;}}")
        sa.setWidget(w)
        sa.setMinimumSize(320, 200)
        root.addWidget(sa, 1)
    else:
        root.addWidget(w, 1)
    return lay


def make_primary(btn):
    btn.setObjectName("now")
    return btn


def make_close(btn):
    btn.setObjectName("close")
    return btn


def make_danger(btn):
    btn.setObjectName("danger")
    return btn


def chip_label(text, tone="plain"):
    """札（小さい丸い枠）。tone: ok(緑)/warn(黄)/ng(赤)/idle(灰)/plain"""
    tones = {"ok": ("#e7f6ec", "#9fd6b3", "#166534"), "warn": ("#fff4d6", "#e7c463", "#7a4a06"),
             "ng": ("#fde8e8", "#f3b4b4", "#b91c1c"), "idle": ("#eef1f6", "#c5cfdf", "#475569"),
             "plain": ("#ffffff", "#c3cfe6", S["text"])}
    b, l, c = tones[tone]
    lab = QtWidgets.QLabel(text)
    lab.setStyleSheet(f"QLabel{{background:{b};border:1px solid {l};color:{c};font-weight:700;border-radius:11px;padding:2px 10px;}}")
    return lab


def set_chip(lab, text, tone="plain"):
    tones = {"ok": ("#e7f6ec", "#9fd6b3", "#166534"), "warn": ("#fff4d6", "#e7c463", "#7a4a06"),
             "ng": ("#fde8e8", "#f3b4b4", "#b91c1c"), "idle": ("#eef1f6", "#c5cfdf", "#475569"),
             "plain": ("#ffffff", "#c3cfe6", S["text"])}
    b, l, c = tones[tone]
    lab.setText(text)
    lab.setStyleSheet(f"QLabel{{background:{b};border:1px solid {l};color:{c};font-weight:700;border-radius:11px;padding:2px 10px;}}")


# ----------------------------------------------------------------------------- 「その他 ▾」の一覧の板
_DESC = {
    "測定条件の登録": ("grid", "モーター・駆動装置・フルクロを型式ごとに"),
    "型式ごとの登録を1枚で": ("table", "登録の有無と測る予定を1枚で"),
    "登録の状況": ("bars", "何件登録済みか、次に楽になる登録は"),
    "機械と直接つなぐ": ("link", "機械を読んで控えを取る（書きません）"),
    "CARTOで通し測定": ("laser", "ホイール・ウォーム・再現性を続けて測る"),
    "測定プログラムを作る": ("code", "今の条件から作る・細かい設定"),
    "型式ごとに一括作成": ("stack", "登録済みの型式をまとめて作る"),
    "FTPサーバー": ("link", "制御装置からこのPCのファイルを読めるようにする"),
    "一般精度": ("angle", "センタハイト用。±90°へ1つずつ動かす"),
    "ピッチエラー補正": ("wave", "補正表と補正後グラフ・CSV・印刷"),
    "保存した作業の記録": ("doc", "伝票番号・モーター・書いた値・コメント"),
    "パラメータの履歴": ("clock", "書く前の控えと保存時の値を探す・比べる"),
    "はじめての手順": ("book", "初めての人の手順を1枚で"),
    "今までの登録": ("old", "種類別の登録が無い型式用"),
    "電源・モード・起動の実験": ("power", "人が押した時だけ動く、実験用の操作"),
    "検査アプリ": ("user", "測定の指令を受ける時に"),
    "練習モード": ("play", "本番の設定・データ・機械に触れない"),
    "分析": ("bars", ""), "生データ": ("list", ""), "アラーム": ("bell", ""), "PDF成績書": ("pdf", ""),
    "過去データ": ("past", ""), "部分再測定": ("redo", ""), "ロード": ("folder", ""), "結果を読む": ("doc", ""),
    "元に戻す": ("redo", ""), "印刷": ("print", ""), "自動測定": ("play", ""),
}
_COLUMN = {"登録": 0, "測る・補正": 0, "機械・プログラム": 1, "記録・案内": 2}


_SHORT = {"測定プログラムを作る": "測定プログラムを作る", "一般精度": "一般精度: ±90°へ送る", "パラメータの履歴": "パラメータの履歴",
          "今までの登録": "今までの登録（古い）", "型式ごとの登録を1枚で": "型式ごとの登録を1枚で見る"}


def _short(text):
    t = _clean(text)
    for k, v in _SHORT.items():
        if t.startswith(k):
            return v
    return t


def _lookup(text):
    t = text.rstrip("….").strip()
    for k, v in _DESC.items():
        if t.startswith(k):
            return v
    return ("dot", "")


def _clean(text):
    t = text.rstrip().rstrip("…").rstrip(".").rstrip("…")
    return t


class _Item(QtWidgets.QPushButton):
    def __init__(self, act, name, desc, icon, small=False):
        super().__init__()
        self.act = act
        self.name, self.desc = name, desc
        self.setFlat(True)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setObjectName("tlItem")
        self.setStyleSheet("QPushButton#tlItem{background:transparent;border:none;border-radius:8px;text-align:left;padding:0px;}"
                           f"QPushButton#tlItem:hover{{background:{SOFT};}}"
                           f"QPushButton#tlItem:focus{{background:{SOFT};}}")
        h = QtWidgets.QHBoxLayout(self)
        h.setContentsMargins(8, 3 if small else 4, 8, 3 if small else 4)
        h.setSpacing(10)
        box = QtWidgets.QLabel()
        s = 26 if small else 32
        box.setFixedSize(s, s)
        box.setAlignment(QtCore.Qt.AlignCenter)
        box.setStyleSheet(f"background:#e3ecff;border-radius:8px;")
        pm = icon_pixmap(icon, 17 if small else 19)
        if pm is not None:
            box.setPixmap(pm)
        box.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
        h.addWidget(box, 0, QtCore.Qt.AlignVCenter)
        v = QtWidgets.QVBoxLayout()
        v.setSpacing(0)
        self.l1 = QtWidgets.QLabel(name)
        f = self.l1.font()
        f.setBold(True)
        self.l1.setFont(f)
        self.l1.setStyleSheet(f"background:transparent;color:{S['text']};")
        self.l1.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
        v.addWidget(self.l1)
        self.l2 = None
        if desc:
            self.l2 = QtWidgets.QLabel(desc)
            f2 = self.l2.font()
            f2.setPointSizeF(max(f2.pointSizeF() - 2, f2.pointSizeF() * 0.85, 6.5))      # 一言は名前より少し小さく（字7のままの時は変えない）
            self.l2.setFont(f2)
            self.l2.setStyleSheet(f"background:transparent;color:{S['text_dim']};")
            self.l2.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
            v.addWidget(self.l2)
        h.addLayout(v, 1)
        if act is not None and not act.isEnabled():
            self.setEnabled(False)
            self.l1.setStyleSheet("background:transparent;color:#94a3b8;")
            if self.l2:
                self.l2.setStyleSheet("background:transparent;color:#94a3b8;")


def _layout_hint(self):
    return self.layout().sizeHint()


_Item.sizeHint = _layout_hint
_Item.minimumSizeHint = lambda self: self.layout().minimumSize()


class ToolsPanel(QtWidgets.QFrame):
    """「その他 ▾」を押した所の下に出る板。中身は QMenu の項目をそのまま読んで並べる（項目・呼ぶ先・押せる押せないは QMenu のまま。
    項目を足す側（better_app など）が menu に足せば、ここにも出る）。"""

    def __init__(self, host, menu, flow_action=None):
        super().__init__(host, QtCore.Qt.Popup | QtCore.Qt.FramelessWindowHint)
        self.menu = menu
        self.setObjectName("tlPanel")
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        self.setStyleSheet(f"QFrame#tlPanel{{background:#ffffff;border:1px solid {LINE};border-radius:12px;}}"
                           f"QFrame#tlPanel QLabel{{background:transparent;}}")
        self.items = []
        self.heads = []
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 14)
        outer.setSpacing(8)
        # さがす欄と案内のチェック
        top = QtWidgets.QHBoxLayout()
        top.setSpacing(12)
        self.e_find = QtWidgets.QLineEdit()
        self.e_find.setPlaceholderText("道具をさがす（例: ピッチ、履歴、控え）")
        self.e_find.setClearButtonEnabled(True)
        self.e_find.setMinimumWidth(400)
        self.e_find.setMaximumWidth(440)
        self.e_find.setStyleSheet(f"QLineEdit{{background:{FIELD_BG};border:1px solid {FIELD_LINE};border-radius:8px;padding:5px 10px;color:{S['text']};}}")
        self.e_find.textChanged.connect(self._filter)
        top.addWidget(self.e_find)
        top.addStretch(1)
        self.c_flow = None
        if flow_action is not None and flow_action.isCheckable():
            self.c_flow = QtWidgets.QCheckBox(_clean(flow_action.text()))
            self.c_flow.setChecked(flow_action.isChecked())
            self.c_flow.toggled.connect(flow_action.setChecked)
            top.addWidget(self.c_flow)
        outer.addLayout(top)

        groups = []                    # (見出し, [(action, 小さい?)], 小さい?)
        cur = [None, []]
        extra = []
        for a in menu.actions():
            if a.isSeparator():
                continue
            if flow_action is not None and a is flow_action:
                continue
            sub = a.menu()
            if sub is not None:
                extra.append(("そのほか（古い物・試し用）", [x for x in sub.actions() if not x.isSeparator() and x.isVisible()]))
                continue
            f = a.font()
            if (not a.isEnabled()) and f.bold():
                if cur[1] or cur[0] is not None:
                    groups.append(tuple(cur))
                cur = [a.text(), []]
                continue
            if a.isVisible():
                cur[1].append(a)
        groups.append(tuple(cur))
        for head, acts in extra:
            groups.append((head, acts))
        # 上の段の続き（見出しの無い先頭のかたまり）
        lead = [g for g in groups if g[0] is None]
        groups = [g for g in groups if g[0] is not None]
        self.row_more = None
        if lead and lead[0][1]:
            self.row_more = QtWidgets.QFrame()
            self.row_more.setObjectName("tlMore")
            self.row_more.setStyleSheet(f"QFrame#tlMore{{background:{SOFT};border-radius:8px;}}")
            mh = QtWidgets.QHBoxLayout(self.row_more)
            mh.setContentsMargins(10, 6, 10, 6)
            mh.setSpacing(8)
            lab = QtWidgets.QLabel("上の段の続き")
            fb = lab.font(); fb.setBold(True); lab.setFont(fb)
            lab.setStyleSheet(f"color:{BAND};")
            mh.addWidget(lab)
            for a in lead[0][1]:
                ic, _d = _lookup(a.text())
                b = QtWidgets.QPushButton("  " + _clean(a.text()))
                pm = icon_pixmap(ic, 17)
                if pm is not None:
                    b.setIcon(QtGui.QIcon(pm))
                b.setEnabled(a.isEnabled())
                b.setStyleSheet(f"QPushButton{{background:#ffffff;border:1px solid {FIELD_LINE};border-radius:8px;color:{BAND};font-weight:700;padding:4px 10px;}}"
                                f"QPushButton:hover{{background:{SOFT};}}QPushButton:disabled{{color:#94a3b8;}}")
                b.clicked.connect(lambda _=False, act=a: self._run(act))
                self.items.append((b, _clean(a.text()), ""))
                mh.addWidget(b)
            mh.addStretch(1)
            outer.addWidget(self.row_more)

        cols = [QtWidgets.QVBoxLayout() for _ in range(3)]
        for c in cols:
            c.setSpacing(2)
        for head, acts in groups:
            if not acts:
                continue
            ci = _COLUMN.get(head, 2)
            hl = QtWidgets.QLabel(head)
            fb = hl.font(); fb.setBold(True); hl.setFont(fb)
            hl.setStyleSheet(f"background:{SOFT};color:{BAND};border-radius:6px;padding:3px 8px;")
            small = head.startswith("そのほか")
            sec = [hl]
            if cols[ci].count():
                cols[ci].addSpacing(8)
            cols[ci].addWidget(hl)
            for a in acts:
                ic, d = _lookup(a.text())
                if not d:
                    d = (a.toolTip() or "").split("。")[0]
                it = _Item(a, _short(a.text()), d, ic, small)
                it.clicked.connect(lambda _=False, act=a: self._run(act))
                cols[ci].addWidget(it)
                sec.append(it)
                self.items.append((it, _short(a.text()), d))
            self.heads.append((hl, sec[1:]))
        grid = QtWidgets.QHBoxLayout()
        grid.setSpacing(14)
        for c in cols:
            c.addStretch(1)
            grid.addLayout(c, 1)
        outer.addLayout(grid)
        self.lbl_none = QtWidgets.QLabel("見つかりません")
        self.lbl_none.setStyleSheet(f"color:{S['text_dim']};")
        self.lbl_none.setVisible(False)
        outer.addWidget(self.lbl_none)

    def _run(self, act):
        self.close()
        QtCore.QTimer.singleShot(0, act.trigger)          # 板を閉じてから呼ぶ（呼んだ先が窓を出しても、板が前に残らない）

    def _filter(self, text):
        t = text.strip().lower()
        shown = 0
        for w, name, desc in self.items:
            ok = (not t) or t in name.lower() or t in desc.lower()
            w.setVisible(ok)
            shown += ok
        for hl, its in self.heads:
            hl.setVisible(any(i.isVisible() for i in its) or not t)
        if self.row_more is not None:
            self.row_more.setVisible(not t or any(w.isVisible() for w, _n, _d in self.items if isinstance(w, QtWidgets.QPushButton) and w.parent() is self.row_more))
        self.lbl_none.setVisible(bool(t) and not shown)

    def show_under(self, button):
        screen = button.screen() or QtWidgets.QApplication.primaryScreen()
        avail = screen.availableGeometry()
        self.adjustSize()
        w = min(max(self.sizeHint().width(), 900), 1180, avail.width() - 16)
        self.setFixedWidth(w)
        self.adjustSize()
        h = self.sizeHint().height()
        origin = button.mapToGlobal(QtCore.QPoint(0, button.height() + 2))
        x = max(avail.left() + 8, min(origin.x() - 60, avail.right() - w - 8))
        y = min(origin.y(), max(avail.top() + 4, avail.bottom() - h - 4))
        self.move(x, y)
        self.show()
        self.e_find.setFocus()


class ToolsButton(QtWidgets.QToolButton):
    """「その他 ▾」。押すと一覧の板が出る。menu() は今までどおり QMenu（項目を足す側・試験が使う）。"""

    def __init__(self, win):
        super().__init__()
        self._win = win
        self._menu = QtWidgets.QMenu(self)
        self.clicked.connect(self.open_panel)
        self._panel = None

    def menu(self):
        return self._menu

    def open_panel(self, *_):
        self._menu.aboutToShow.emit()                     # 押せる・押せないを今の状態に合わせる（今までの menu と同じ呼び方）
        p = ToolsPanel(self.window(), self._menu, getattr(self._win, "act_flow", None))
        p.setAttribute(QtCore.Qt.WA_DeleteOnClose, True)
        self._panel = p
        p.show_under(self)


# ----------------------------------------------------------------------------- 表だけ・欄だけの窓に、同じ共通の部品を当てる
_SKIN_SKIP = {"EasyModeDialog", "CartoRunDialog", "ParamWizardDialog", "FocasProgramSendDialog", "FocasWriteDialog", "FocasDialog",
              "DetailDialog", "KindConditionDialog", "PitchCorrectionDialog", "EasyEditorDialog"}


def _direct_buttons(w):
    if isinstance(w, QtWidgets.QPushButton):
        return [w]
    if isinstance(w, QtWidgets.QScrollArea) and w.widget() is not None:       # ボタン列を横の動かし棒つきの入れ物に入れた形（hscroll_buttons）
        w = w.widget()
    return w.findChildren(QtWidgets.QPushButton, options=QtCore.Qt.FindDirectChildrenOnly)


def _find_foot_index(lay):
    """窓の layout の中で、ボタンの行（閉じる・OK など）の位置を返す。一番下にあるのが基本。
    一番下がボタンの行でなくても、その後ろが説明の文と空きだけなら、その行を下の帯にする。見つからなければ -1。"""
    if lay is None or lay.count() < 2:
        return -1
    for idx in range(lay.count() - 1, -1, -1):
        it = lay.itemAt(idx)
        w, sub = it.widget(), it.layout()
        btns = []
        if w is not None:
            btns = _direct_buttons(w)
            if isinstance(w, QtWidgets.QDialogButtonBox):
                btns = [w]
        elif sub is not None:
            btns = [sub.itemAt(i).widget() for i in range(sub.count()) if isinstance(sub.itemAt(i).widget(), QtWidgets.QPushButton)]
        if btns:
            if idx == lay.count() - 1 or any(getattr(b, "text", lambda: "")() in ("閉じる", "キャンセル", "Cancel", "Close") for b in btns):
                return idx
            return -1                                                   # 後ろに文があっても、閉じるが無いボタンの群は、中身の一部（下の帯にしない）
        after = it
        if not (w is not None and isinstance(w, QtWidgets.QLabel)) and after.spacerItem() is None:
            return -1                                                    # 後ろに表や入力欄がある: ボタンの行は下の帯ではない
    return -1


def _find_foot_item(lay):
    i = _find_foot_index(lay)
    return None if i < 0 else lay.itemAt(i)


def skin_wizard(dlg):
    """かんたん作成（ParamWizardDialog）が単独の窓のときだけ、上の帯・青い地・枠の題の帯・下の帯を当てる。
    部品は動かさない（同じ物を入れ物ごと並べ直すだけ）。はじめてモードの中に入っているとき（窓でないとき）は何もしない。"""
    if getattr(dlg, "_tl_done", False) or not dlg.isWindow() or getattr(dlg, "embedded", False):
        return False
    lay = dlg.layout()
    if lay is None or lay.count() < 2:
        return False
    scroll, btns = lay.itemAt(0).widget(), lay.itemAt(lay.count() - 1).widget()
    if not isinstance(scroll, QtWidgets.QScrollArea) or not isinstance(btns, QtWidgets.QScrollArea) or scroll.widget() is None:
        return False
    inner = scroll.widget()
    iv = inner.layout()
    if not isinstance(iv, QtWidgets.QVBoxLayout):
        return False
    dlg._tl_done = True
    dlg._tl_orig_style = dlg.styleSheet()
    dlg.setObjectName("tl")
    dlg.setAttribute(QtCore.Qt.WA_StyledBackground, True)
    dlg.setStyleSheet(dlg._tl_orig_style + SKIN)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    # 上の帯: 窓の名前・一言・右に「全部表示」
    head = Head("受注番号から かんたん作成", "伝票番号から作って、機械へ送ります")
    dlg._tl_head = head
    hrow = iv.itemAt(0).layout() if iv.count() else None
    title_w = hrow.itemAt(0).widget() if hrow is not None and hrow.count() else None
    if title_w is not None:
        title_w.hide()
    if hrow is not None:
        iv.removeItem(hrow)                                   # 空になった題の行の分の空きを無くす
    if getattr(dlg, "b_mode", None) is not None:
        dlg.b_mode.setObjectName("tlplain")
        head.add_right(dlg.b_mode)
    if getattr(dlg, "lbl_conn", None) is not None:                 # 「機械は、まだつながっていません」は上の帯の右の札へ
        pill = QtWidgets.QFrame()
        pill.setObjectName("tlConnPill")
        pill.setStyleSheet("QFrame#tlConnPill{background:#ffffff;border-radius:12px;} QFrame#tlConnPill QLabel{background:transparent;padding:2px 8px;}")
        _pl = QtWidgets.QHBoxLayout(pill)
        _pl.setContentsMargins(4, 0, 4, 0)
        _pl.addWidget(dlg.lbl_conn)
        pill.setVisible(not dlg.lbl_conn.isHidden())
        pill._tl_follow = _FollowFilter(dlg.lbl_conn, pill)
        dlg.lbl_conn.installEventFilter(pill._tl_follow)
        head.lay.insertWidget(head.lay.count() - (1 if getattr(dlg, "b_mode", None) is not None else 0), pill)
        head.lay.setStretch(1, 1)
    lay.insertWidget(0, head)
    # 中: 青い地。段の名前・つながり・決めたこと・次にやることは、1枚の白い枠にまとめる
    scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
    scroll.setObjectName("tlWizScroll")
    scroll.setStyleSheet(f"QScrollArea#tlWizScroll{{background:{GROUND};border:none;}}")
    inner.setObjectName("tlGround")
    inner.setAttribute(QtCore.Qt.WA_StyledBackground, True)
    inner.setStyleSheet(f"QWidget#tlGround{{background:{GROUND};}}")
    iv.setContentsMargins(10, 4, 10, 2)
    iv.setSpacing(2)
    top = Card()
    top.body.setContentsMargins(12, 4, 12, 4)
    top.body.setSpacing(2)
    names = ("lbl_steps", "lbl_auto", "lbl_decided", "lbl_flow", "lbl_guide", "lbl_now")
    ws = [getattr(dlg, n, None) for n in names]
    first = min((iv.indexOf(w) for w in ws if w is not None and iv.indexOf(w) >= 0), default=-1)
    if first >= 0:
        iv.insertWidget(first, top)
        for w in ws:
            if w is not None and iv.indexOf(w) >= 0:
                top.body.addWidget(w)
    top.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Fixed)
    dlg._tl_top = top
    iv.setAlignment(top, QtCore.Qt.AlignTop)
    for _n in ("lbl_decided", "lbl_now", "lbl_steps"):
        _w = getattr(dlg, _n, None)
        if _w is not None:
            _w.setSizePolicy(_w.sizePolicy().horizontalPolicy(), QtWidgets.QSizePolicy.Maximum)
    cardify_groups(inner)
    if getattr(dlg, "lbl_p_intro", None) is not None:                # 段④の説明は、青い地の上に直接ではなく白い面に
        dlg.lbl_p_intro.setStyleSheet("background:#ffffff;border-radius:8px;padding:8px 12px;color:#1e293b;")
    # 下の帯
    lay.removeWidget(btns)
    foot = Foot()
    btns.setObjectName("tlWizBtns")
    btns.setStyleSheet("QScrollArea#tlWizBtns{background:transparent;border:none;} QScrollArea#tlWizBtns > QWidget > QWidget{background:transparent;}")
    btns.viewport().setAutoFillBackground(False)
    foot.lay.addWidget(btns, 1)
    for b in btns.findChildren(QtWidgets.QPushButton):
        if b.text() in ("閉じる", "キャンセル", "Cancel", "Close"):
            b.setObjectName("close")
        elif b.objectName() == "primary":
            b.setObjectName("now")
    lay.addWidget(foot)
    dlg._tl_foot = foot
    if hasattr(dlg, "_fit_height"):
        QtCore.QTimer.singleShot(0, dlg._fit_height)          # 外装で中身の高さが変わったので、窓の高さを合わせ直す
    for w in inner.findChildren(QtWidgets.QWidget):
        if type(w) is QtWidgets.QWidget and not w.styleSheet() and not w.objectName():
            w.setObjectName("tlPlain")
            w.setAttribute(QtCore.Qt.WA_StyledBackground, True)
    _rp = getattr(dlg, "rad_p", None)
    if _rp:                                                     # 分け方の4択は2列に（縦に積むと窓の高さを食う）
        _bl = next(iter(_rp.values())).parentWidget().layout()
        _g = QtWidgets.QGridLayout()
        _g.setHorizontalSpacing(24)
        for _k, _r in enumerate(_rp.values()):
            _bl.removeWidget(_r)
            _g.addWidget(_r, _k // 2, _k % 2)
        _g.setColumnStretch(2, 1)
        _bl.insertLayout(0, _g)
    _p4 = getattr(dlg, "panel4", None)
    if _p4 is not None:                                          # 段④の入れ物（説明と分け方の間の隙間が灰色に抜けていた）
        _p4.setObjectName("tlPlain4")
        _p4.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        _p4.setStyleSheet("QWidget#tlPlain4{background:transparent;}")
    return True


def _lead_hint(body_items):
    """窓の一番上にある説明の文が1行に入る長さなら、上の帯の一言へ移す（新しい文は作らない）。移したら元の文は隠す。"""
    for it in body_items[:1]:
        w = it.widget()
        if isinstance(w, QtWidgets.QLabel) and w.text().strip() and w.pixmap() is None:
            doc = QtGui.QTextDocument()
            doc.setHtml(w.text()) if w.textFormat() != QtCore.Qt.PlainText and "<" in w.text() else doc.setPlainText(w.text())
            txt = " ".join(doc.toPlainText().split())
            if txt and QtGui.QFontMetrics(w.font()).horizontalAdvance(txt) <= 760:
                w._tl_moved_hint = True
                w.hide()
                return txt
    return ""


def reskin(dlg):
    """窓として開く、表だけ・欄だけの窓に、上の帯（窓の名前）・白い枠・下の帯（ボタンの行。閉じると主ボタンは右）を当てる。
    中の部品・つなぎ・ボタンの数は同じ（並べ直すだけ）。当てられない形の窓（一番下がボタンの行でない・layout が縦並びでない）は何もしない。"""
    if getattr(dlg, "_tl_done", False) or dlg.objectName() == "tl" or not dlg.isWindow():
        return False
    if type(dlg).__name__ == "ParamWizardDialog":
        return skin_wizard(dlg)
    if type(dlg).__name__ in _SKIN_SKIP:
        return False
    lay = dlg.layout()
    if not isinstance(lay, QtWidgets.QVBoxLayout):
        return False
    foot_idx = _find_foot_index(lay)
    nofoot = False
    if foot_idx < 0:
        if getattr(dlg, "_tl_nofoot", False) or (lay.count() == 1 and isinstance(lay.itemAt(0).widget(), QtWidgets.QScrollArea)):      # 中が1つの入れ物だけの窓: 上の帯と青い地だけ当てる
            nofoot = True
        else:
            return False
    dlg._tl_done = True
    items = [lay.takeAt(0) for _ in range(lay.count())]
    if nofoot:
        foot_item, body_items = None, items
    else:
        foot_item = items[foot_idx]
        body_items = items[:foot_idx] + items[foot_idx + 1:]
    dlg._tl_orig_style = dlg.styleSheet()
    dlg.setObjectName("tl")
    dlg.setAttribute(QtCore.Qt.WA_StyledBackground, True)
    dlg.setStyleSheet(dlg._tl_orig_style + SKIN)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    title = dlg.windowTitle() or type(dlg).__name__
    head = Head(title, _lead_hint(body_items))
    lay.addWidget(head)
    dlg._tl_head = head
    ground = QtWidgets.QWidget()
    ground.setObjectName("tlGround")
    ground.setAttribute(QtCore.Qt.WA_StyledBackground, True)
    ground.setStyleSheet(f"QWidget#tlGround{{background:{GROUND};}}")
    gl = QtWidgets.QVBoxLayout(ground)
    gl.setContentsMargins(10, 10, 10, 10)
    card = Card()
    card.body.setContentsMargins(10, 8, 10, 8)
    if getattr(dlg, "_tl_bare", False):                      # 中身が自分で枠を持つ窓: 外の白い枠は付けない（枠の中の枠にしない）
        card.setProperty("bare", "true")
        card.body.setContentsMargins(0, 0, 0, 0)
        card.body.setSpacing(10)
    for it in body_items:
        if it.widget() is not None:
            card.body.addWidget(it.widget())
        elif it.layout() is not None:
            card.body.addLayout(it.layout())
        elif it.spacerItem() is not None:
            card.body.addItem(it.spacerItem())
    gl.addWidget(card, 1)
    lay.addWidget(ground, 1)
    foot = Foot()
    fl = foot.lay
    if foot_item is None:
        moved = []
    elif isinstance(foot_item.widget(), QtWidgets.QScrollArea) and foot_item.widget().widget() is not None \
            and foot_item.widget().widget().layout() is not None:
        _sa = foot_item.widget()                              # 横の動かし棒つきのボタン列は、入れ物ごと下の帯に置く（狭い画面でも押せる）
        _sa.setObjectName("tlFootScroll")
        _sa.setStyleSheet("QScrollArea#tlFootScroll{background:transparent;border:none;} QScrollArea#tlFootScroll > QWidget > QWidget{background:transparent;}")
        _sa.viewport().setAutoFillBackground(False)
        for _b in _sa.findChildren(QtWidgets.QPushButton):
            if _b.text() in ("閉じる", "キャンセル", "Cancel", "Close"):
                _b.setObjectName("close")
            elif _b.objectName() == "primary":
                _b.setObjectName("now")
        fl.addWidget(_sa, 1)
        moved = []
    elif foot_item.widget() is not None and isinstance(foot_item.widget(), QtWidgets.QWidget) and foot_item.widget().layout() is not None \
            and not isinstance(foot_item.widget(), QtWidgets.QDialogButtonBox):
        inner = foot_item.widget()
        sub = inner.layout()
        moved = [sub.takeAt(0) for _ in range(sub.count())]
        inner.setParent(None)
        inner.deleteLater()
    elif foot_item.layout() is not None:
        sub = foot_item.layout()
        moved = [sub.takeAt(0) for _ in range(sub.count())]
    else:
        moved = [foot_item]
    for it in moved:
        if it.widget() is not None:
            b = it.widget()
            if isinstance(b, QtWidgets.QPushButton):
                if b.text() in ("閉じる", "キャンセル", "Cancel", "Close"):
                    b.setObjectName("close")                   # 閉じるは必ず白（黄色にしない）
                elif b.objectName() == "primary":
                    b.setObjectName("now")
            fl.addWidget(b)
        elif it.layout() is not None:
            fl.addLayout(it.layout())
        elif it.spacerItem() is not None:
            fl.addItem(it.spacerItem())
    if not nofoot:
        lay.addWidget(foot)
    dlg._tl_foot = foot
    if getattr(dlg, "_tl_bare", False) or getattr(dlg, "_tl_cardify", False):
        cardify_groups(card)
    # 入れ物の plain な QWidget は、白い枠の中で薄い灰色の四角にならないよう透明にする
    for w in card.findChildren(QtWidgets.QWidget):
        if type(w) is QtWidgets.QWidget and not w.styleSheet() and not w.objectName():
            w.setObjectName("tlPlain")
            w.setAttribute(QtCore.Qt.WA_StyledBackground, True)
    return True


class LineLegend(QtWidgets.QWidget):
    """グラフの題の右に出す凡例（線の見本＋名前）。グラフの中には出さない。entries: [(色, 破線?, 名前)]"""

    def __init__(self, entries, parent=None):
        super().__init__(parent)
        self.entries = entries
        fm = self.fontMetrics()
        self._w = sum(34 + fm.horizontalAdvance(t) + 14 for _c, _d, t in entries)
        self.setFixedSize(self._w, fm.height() + 8)

    def paintEvent(self, ev):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        fm = self.fontMetrics()
        x = 0
        y = self.height() // 2
        for color, dashed, text in self.entries:
            pen = QtGui.QPen(QtGui.QColor(color), 2.4)
            if dashed:
                pen.setStyle(QtCore.Qt.DashLine)
            p.setPen(pen)
            p.drawLine(x, y, x + 26, y)
            p.setPen(QtGui.QColor("#ffffff"))
            f = self.font()
            f.setBold(True)
            p.setFont(f)
            p.drawText(x + 32, y + fm.ascent() // 2 - 1, text)
            x += 34 + fm.horizontalAdvance(text) + 14
        p.end()


def cardify_pages(stack):
    """段ごとの QGroupBox（題が小さい札のまま角が出る）を、ほかと同じ「幅いっぱいの題の帯の白い枠」に入れ替える。
    返す: 元に戻すための [(index, groupbox, title, style)]"""
    done = []
    for i in range(stack.count()):
        gb = stack.widget(i)
        if not isinstance(gb, QtWidgets.QGroupBox):
            continue
        title = gb.title()
        style = gb.styleSheet()
        stack.removeWidget(gb)
        card = Card(title)
        gb.setTitle("")
        gb.setStyleSheet("QGroupBox{border:none;background:transparent;margin:0px;padding:0px;}")
        card.body.setContentsMargins(6, 6, 6, 6)
        card.body.addWidget(gb)
        gb.show()                                           # 段の入れ物から外すと隠れる
        stack.insertWidget(i, card)
        done.append((i, gb, title, style))
    return done


def uncardify_pages(stack, done):
    for i, gb, title, style in done:
        card = stack.widget(i)
        if not isinstance(card, Card):
            continue
        stack.removeWidget(card)
        card.body.removeWidget(gb)
        gb.setParent(None)
        gb.setTitle(title)
        gb.setStyleSheet(style)
        stack.insertWidget(i, gb)
        gb.show()
        card.deleteLater()


def tabs_as_list(tabs, width=190):
    """QTabWidget の上の札をやめて、左に縦の一覧を置く（札の名前・順・数・currentIndex はそのまま）。返す: QHBoxLayout。"""
    tabs.tabBar().hide()
    nav = QtWidgets.QListWidget()
    nav.setObjectName("tlNav")
    nav.setFixedWidth(width)
    nav.setFocusPolicy(QtCore.Qt.NoFocus)
    nav.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
    for i in range(tabs.count()):
        nav.addItem(tabs.tabText(i))
    nav.setCurrentRow(tabs.currentIndex())
    nav.currentRowChanged.connect(lambda r: tabs.setCurrentIndex(r) if r >= 0 else None)
    tabs.currentChanged.connect(lambda i: nav.setCurrentRow(i))
    tabs.nav = nav
    tabs.setDocumentMode(True)
    tabs.setStyleSheet("QTabWidget::pane{border:none;background:transparent;} QTabWidget QStackedWidget{background:transparent;}")
    lay = QtWidgets.QHBoxLayout()
    lay.setSpacing(10)
    lay.addWidget(nav)
    lay.addWidget(tabs, 1)
    return lay


class _SqueezeFilter(QtCore.QObject):
    def eventFilter(self, obj, ev):
        if ev.type() == QtCore.QEvent.Resize:
            QtCore.QTimer.singleShot(0, lambda t=obj.parent(): fit_columns(t))
        return False


def squeeze_table(table):
    """列が多い表を、横に動かさず枠の幅へ入れる（見出しは空白で2〜3行に折り、表の字は2つだけ小さく。13px 以上）。
    表を埋め直したあとに fit_columns(table) を呼ぶ。枠の幅が変わると自動で割り付け直す。"""
    f = QtGui.QFont(table.font())
    if f.pointSizeF() >= 10 and not getattr(table, "_tl_squeezed", False):
        f.setPointSizeF(max(10.0, f.pointSizeF() - 2))
        table.setFont(f)
        table.horizontalHeader().setFont(f)
    table._tl_squeezed = True
    table.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
    table.horizontalHeader().setStyleSheet("QHeaderView::section{padding:3px 3px;}")
    table.verticalHeader().setVisible(False)
    table.viewport().installEventFilter(_SqueezeFilter(table.viewport()))


def fit_columns(table, wrap=True):
    n = table.columnCount()
    if n == 0:
        return
    hh = table.horizontalHeader()
    if wrap:
        for c in range(n):
            it = table.horizontalHeaderItem(c)
            if it is not None and " " in it.text():
                it.setText(it.text().replace(" ", "\n"))
    for c in range(n):
        hh.setSectionResizeMode(c, QtWidgets.QHeaderView.Interactive)
    table.resizeColumnsToContents()
    hb = QtGui.QFont(hh.font())
    hb.setBold(True)
    hm = QtGui.QFontMetrics(hb)
    mins = []
    for c in range(n):
        it = table.horizontalHeaderItem(c)
        lines = (it.text() if it else "").split("\n")
        mins.append(max(max(hm.horizontalAdvance(x) for x in lines) + 8, min(table.columnWidth(c), 96)))
    total = max(200, table.viewport().width() - 2)
    nat = [max(table.columnWidth(c), mins[c]) for c in range(n)]
    if sum(nat) > total:
        # 見出しが入る最小幅を守って、余裕のある列から詰める
        extra = [nat[c] - mins[c] for c in range(n)]
        need = sum(nat) - total
        se = sum(extra) or 1
        nat = [nat[c] - int(extra[c] * min(1.0, need / se)) for c in range(n)]
        if sum(nat) > total:                                   # それでも入らない時だけ、全部を同じ割合で詰める
            k = total / sum(nat)
            nat = [max(36, int(w * k)) for w in nat]
    for c in range(n):
        table.setColumnWidth(c, nat[c])
    used = sum(nat)
    if used < total:
        table.setColumnWidth(n - 1, nat[n - 1] + total - used)


class _FollowFilter(QtCore.QObject):
    """中の枠を出し入れ（setVisible）したら、外の Card も一緒に出し入れする。"""

    def __init__(self, gb, card):
        super().__init__(gb)
        self.card = card

    def eventFilter(self, obj, ev):
        if ev.type() in (QtCore.QEvent.ShowToParent, QtCore.QEvent.HideToParent):
            self.card.setVisible(ev.type() == QtCore.QEvent.ShowToParent)
        return False


def cardify_groups(root):
    """root の中の題つき QGroupBox（角の小さい札の題）を、幅いっぱいの題の帯の白い枠（Card）に入れ替える。
    中の部品・つなぎは同じ（QGroupBox を Card の中身にそのまま入れる）。"""
    for gb in list(root.findChildren(QtWidgets.QGroupBox)):
        if not gb.title() or getattr(gb, "_tl_carded", False):
            continue
        par = gb.parentWidget()
        lay = par.layout() if par is not None else None
        if lay is None:
            continue
        card = Card(gb.title())
        was_hidden = gb.isHidden()                  # 中の枠が隠されていた（かんたん表示で出さない枠）なら、題の帯だけ残さない
        gb._tl_title = gb.title()
        gb.setTitle("")
        gb._tl_old_style = gb.styleSheet()
        gb.setStyleSheet("QGroupBox{border:none;background:transparent;margin:0px;padding:0px;}")
        gb.setFlat(True)
        card.setSizePolicy(gb.sizePolicy())
        card.body.setContentsMargins(8, 6, 8, 6)
        if not _replace_in_layout(lay, gb, card):
            gb.setTitle(gb._tl_title)
            gb.setStyleSheet(gb._tl_old_style)
            continue
        card.body.addWidget(gb)
        gb.show()
        gb._tl_carded = True
        if was_hidden:
            card.hide()
        gb._tl_follow = _FollowFilter(gb, card)
        gb.installEventFilter(gb._tl_follow)


def _ancestors(w, stop):
    out = []
    p = w.parentWidget()
    while p is not None and p is not stop:
        out.append(p)
        p = p.parentWidget()
    return out


def _replace_in_layout(lay, old, new):
    for i in range(lay.count()):
        it = lay.itemAt(i)
        if it.widget() is old:
            if isinstance(lay, QtWidgets.QGridLayout):
                r, c, rs, cs = lay.getItemPosition(i)
                lay.removeWidget(old)
                lay.addWidget(new, r, c, rs, cs)
            elif isinstance(lay, QtWidgets.QBoxLayout):
                stretch = lay.stretch(i)
                lay.removeWidget(old)
                lay.insertWidget(i, new, stretch)
            else:
                return False
            return True
        sub = it.layout()
        if sub is not None and _replace_in_layout(sub, old, new):
            return True
    return False
