# -*- coding: utf-8 -*-
"""画面の見た目（テーマ）と文字サイズ

Qtの Fusion スタイルをベースに、QSS（Qtのスタイルシート）で配色を変える。
追加ライブラリは不要で、exe化してもそのまま動く。文字サイズはアプリの
フォント（ポイント）で制御するので、QSSでは font-size を固定しない。

使い方:
    from .themes import apply_theme, apply_font
    apply_theme(app, "ライト・ブルー")
    apply_font(app, 11)
"""

from PySide6 import QtGui

# 候補テーマの一覧（設定のプルダウンに出す順）
THEME_NAMES = [
    "ライト・ブルー",
    "ネイビー・コーポレート",
    "ティール・フラット",
    "ダーク・スレート",
    "システム",
]

DEFAULT_THEME = "ネイビー・コーポレート"
DEFAULT_FONT_PT = 12      # 設定が無い・読めない時だけの初めの値（人が選んだ値はそのまま使う）


def _mix(a, b, t):
    """色 a に色 b を t（0〜1）だけ混ぜる（"#rrggbb"）。上の段の枠・見出しの色をテーマから作る。"""
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(pa, pb))


def _check_image(fill="#ffffff"):
    """チェックの印（白いレ点）の SVG を一時フォルダに置き、QSS の url() に使える道（/ 区切り）を返す。
    2026-12-12 会社PC 150%: 入っている四角が紺に塗られるだけで印が無く、色でしか分からなかった。"""
    import os
    import tempfile
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">'
           f'<path d="M3.2 8.4 L6.6 11.6 L12.8 4.4" fill="none" stroke="{fill}" stroke-width="2.4" '
           'stroke-linecap="round" stroke-linejoin="round"/></svg>')
    path = os.path.join(tempfile.gettempdir(), "nd287_check_white.svg")
    try:
        old = ""
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                old = f.read()
        if old != svg:
            with open(path, "w", encoding="utf-8") as f:
                f.write(svg)
    except OSError:
        return ""
    return path.replace("\\", "/")


def _arrow_image(direction, color):
    """選ぶ欄(▾)・数の欄(▲▼)の矢印の SVG を一時フォルダに置く（QSS の枠線で作る三角は四角になって出ないため）。
    2026-12-24 全動作確認: 枠のある欄は矢印が出ず、プルダウン・数の増減が見分けにくかった。"""
    import os
    import tempfile
    pts = "3,5.5 13,5.5 8,11" if direction == "down" else "3,10.5 13,10.5 8,5"
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><polygon points="{pts}" fill="{color}"/></svg>'
    path = os.path.join(tempfile.gettempdir(), f"nd287_arrow_{direction}_{color.lstrip('#')}.svg")
    try:
        if not os.path.isfile(path) or open(path, encoding="utf-8").read() != svg:
            with open(path, "w", encoding="utf-8") as f:
                f.write(svg)
    except OSError:
        return ""
    return path.replace("\\", "/")


def _light(accent, accent_hover, accent_press, bg, panel, border,
           header_bg, header_fg, text, muted, primary_fg="#ffffff",
           pad="2px 8px", btn_pad="4px 11px"):
    """pad は入力欄、btn_pad はボタンの内側余白。

    上下の余白は文字の高さに対して控えめにする。ここが大きいと、測定情報の
    テキストボックスや測定条件のスピンボックスが1つ1つ背高になり、画面の縦を
    無駄に食ってグラフが小さくなる（実機で指摘あり）。
    """
    sel_fg = "#ffffff"
    tb_line = _mix(header_bg, header_fg, 0.32)     # 上の段のボタンの枠・区切り
    tb_cap = _mix(header_bg, header_fg, 0.68)      # かたまりの見出し（小さい字）
    tb_off = _mix(header_bg, header_fg, 0.38)      # 押せないボタンの字
    check = _check_image()                         # 入っているチェックの四角に、白いレ点を描く
    return f"""
QMainWindow, QDialog, QWidget {{ background: {bg}; color: {text}; }}
QLabel, QCheckBox, QRadioButton {{ background: transparent; color: {text}; }}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QPlainTextEdit,
QTextEdit, QAbstractSpinBox {{
    background: {panel}; border: 1px solid {border}; border-radius: 6px;
    padding: {pad}; color: {text};
    selection-background-color: {accent}; selection-color: {sel_fg};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QDateEdit:focus, QAbstractSpinBox:focus {{ border: 1px solid {accent}; }}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox::down-arrow {{ image: url({_arrow_image("down", muted)}); width: 12px; height: 12px; margin-right: 4px; }}
QSpinBox, QDoubleSpinBox, QDateEdit {{ padding-right: 0px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button, QDateEdit::up-button {{ subcontrol-origin: border; subcontrol-position: top right; width: 8px; border: none; }}
QSpinBox::down-button, QDoubleSpinBox::down-button, QDateEdit::down-button {{ subcontrol-origin: border; subcontrol-position: bottom right; width: 8px; border: none; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow, QDateEdit::up-arrow {{ image: url({_arrow_image("up", muted)}); width: 8px; height: 8px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QDateEdit::down-arrow {{ image: url({_arrow_image("down", muted)}); width: 8px; height: 8px; }}
QComboBox QAbstractItemView {{
    background: {panel}; border: 1px solid {border}; outline: none;
    selection-background-color: {accent}; selection-color: {sel_fg};
}}

QPushButton {{
    background: {panel}; border: 1px solid {border}; border-radius: 6px;
    padding: {btn_pad}; color: {text};
}}
QPushButton:hover {{ background: {accent_hover}; border-color: {accent}; }}
QPushButton:pressed {{ background: {accent_press}; }}
QPushButton:disabled {{ color: {muted}; background: {bg}; border-color: {border}; }}

/* 主要アクション（取込開始・自動測定）は塗りつぶしで目立たせる */
QPushButton#primary {{
    background: {accent}; color: {primary_fg}; border: none; border-radius: 7px;
    padding: 5px 13px; font-weight: bold;
}}
QPushButton#primary:hover {{ background: {accent_press}; }}
QPushButton#primary:disabled {{ background: {border}; color: {muted}; }}

/* チェックの四角・丸ボタンの丸は、選んでいないときも枠が見えるようにする（会社PC 150% で、枠が無く文字だけに見えた） */
QCheckBox::indicator, QGroupBox::indicator, QListView::indicator {{ width: 13px; height: 13px; border: 1px solid {muted};
    border-radius: 3px; background: #ffffff; }}
QCheckBox::indicator:checked, QGroupBox::indicator:checked, QListView::indicator:checked {{ background: {accent}; border-color: {accent};
    image: url("{check}"); }}
QCheckBox::indicator:disabled, QGroupBox::indicator:disabled {{ background: {bg}; border-color: {border}; }}
QRadioButton::indicator {{ width: 13px; height: 13px; border: 1px solid {muted}; border-radius: 7px; background: #ffffff; }}
QRadioButton::indicator:checked {{ border-color: {accent};
    background: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5, stop:0 {accent}, stop:0.5 {accent}, stop:0.55 #ffffff, stop:1 #ffffff); }}
QRadioButton::indicator:disabled {{ background: {bg}; border-color: {border}; }}

QGroupBox {{
    background: {panel}; border: 1px solid {border}; border-radius: 8px;
    margin-top: 9px; padding: 5px 7px 4px 7px;
}}
QGroupBox::title {{
    subcontrol-origin: margin; subcontrol-position: top left;
    left: 10px; padding: 1px 7px; color: {accent}; font-weight: bold;
}}

QToolBar {{ background: {header_bg}; border: none; spacing: 3px; padding: 2px 6px; }}
QToolBar::separator {{ background: {border}; width: 1px; margin: 3px 5px; }}
QToolBar QPushButton, QToolBar QToolButton {{ background: transparent;
    border: 1px solid transparent; border-radius: 6px; padding: 3px 10px;
    color: {header_fg}; }}
QToolBar QToolButton:hover {{ background: {accent_hover}; border-color: {accent};
    color: {text}; }}
QToolBar QPushButton:hover {{ background: {accent_hover}; border-color: {accent};
    color: {text}; }}
QToolBar QPushButton:pressed {{ background: {accent_press}; }}
QToolBar QLabel {{ color: {header_fg}; }}
QToolBar QComboBox {{ color: {text}; }}

/* 測定の画面の上の2段（main_top.py。見本は案A）。1段目 #topBar ＝仕事の順のかたまり、2段目 #flowBar ＝案内 */
QToolBar#topBar {{ padding: 3px 4px 5px 4px; spacing: 0px; }}
QToolBar#topBar QWidget {{ background: transparent; }}
/* 上の段のボタンのメニューは、上の「透明」を受けると背景が塗られず黒地に黒字になる（2026-12-18 会社PC） */
QToolBar#topBar QMenu {{ background: {panel}; color: {text}; }}
QToolBar#topBar QLabel#topCap {{ color: {tb_cap}; font-weight: bold; padding: 0px 1px; }}
QToolBar#topBar QFrame#topSep {{ background: {tb_line}; margin: 3px 0px; }}
QToolBar#topBar QPushButton, QToolBar#topBar QToolButton {{ background: transparent;
    border: 1px solid {tb_line}; border-radius: 5px; padding: 3px 7px; color: {header_fg}; }}
QToolBar#topBar QPushButton:hover, QToolBar#topBar QToolButton:hover {{ background: {accent_hover};
    border-color: {accent}; color: {text}; }}
QToolBar#topBar QPushButton:disabled {{ color: {tb_off}; border-color: {tb_off}; background: transparent; }}
QToolBar#topBar QToolButton::menu-indicator {{ image: none; }}
QToolBar#topBar QPushButton#topMain {{ background: {header_fg}; color: {header_bg};
    border-color: {header_fg}; font-weight: bold; padding: 3px 12px; }}
QToolBar#topBar QPushButton#topMain:hover {{ background: {accent_hover}; color: {text}; }}
QToolBar#topBar QPushButton#topMain:disabled {{ background: transparent; color: {tb_off};
    border-color: {tb_off}; }}
QToolBar#topBar QPushButton#topMode {{ border-radius: 11px; padding: 3px 12px; }}
QToolBar#topBar QPushButton[now="true"] {{ background: #ffd95a; border-color: #ffd95a;
    color: #1b2550; font-weight: bold; }}
QToolBar#topBar QPushButton[now="true"]:disabled {{ background: transparent; color: {tb_off};
    border-color: {tb_off}; }}
QLabel#noResult {{ color: {muted}; padding: 6px 4px; }}
QToolBar#flowBar {{ background: {panel}; border: none; border-bottom: 1px solid {border};
    padding: 2px 4px; }}
QToolBar#flowBar QWidget {{ background: transparent; color: {text}; }}
QToolBar#flowBar QLabel {{ color: {text}; }}
QToolBar#flowBar StepStrip {{ qproperty-accent: "{accent}"; qproperty-onAccent: "{primary_fg}"; }}
QToolBar#flowBar QFrame#topSep {{ background: {border}; margin: 2px 0px; }}
QToolBar#flowBar QPushButton#primary {{ background: {accent}; color: {primary_fg}; border: none;
    border-radius: 6px; padding: 5px 14px; font-weight: bold; }}
QToolBar#flowBar QPushButton#primary:hover {{ background: {accent_press}; color: {primary_fg}; }}
QToolBar#flowBar QPushButton#flowSkip {{ background: transparent; border: none; color: {accent};
    text-decoration: underline; padding: 1px 4px; }}
QToolBar#flowBar QPushButton#flowSkip:hover {{ color: {accent_press}; }}
QToolBar#flowBar QPushButton#chip {{ background: {bg}; border: 1px solid {border};
    border-radius: 9px; padding: 1px 9px; color: {text}; text-align: left; }}
QToolBar#flowBar QPushButton#chip:hover {{ border-color: {accent}; }}

QTabWidget::pane {{ border: 1px solid {border}; border-radius: 8px; top: -1px;
    background: {panel}; }}
QTabBar::tab {{ background: {bg}; color: {muted}; padding: 7px 18px;
    margin-right: 3px; border-top-left-radius: 7px; border-top-right-radius: 7px; }}
QTabBar::tab:selected {{ background: {panel}; color: {accent}; font-weight: bold;
    border: 1px solid {border}; border-bottom: 2px solid {accent}; }}

QTableWidget, QTableView {{
    background: {panel}; alternate-background-color: {bg};
    gridline-color: {border}; border: 1px solid {border}; border-radius: 8px;
}}
QTableWidget::item:selected, QTableView::item:selected {{
    background: {accent}; color: {sel_fg}; }}
QHeaderView::section {{
    background: {header_bg}; color: {header_fg}; padding: 3px 5px; border: none;
    border-right: 1px solid {border}; border-bottom: 1px solid {border};
    font-weight: bold;
}}
QTableCornerButton::section {{ background: {header_bg}; border: none; }}

QStatusBar {{ background: {header_bg}; color: {header_fg}; }}
QStatusBar QLabel {{ color: {header_fg}; background: transparent; }}
QStatusBar QPushButton {{ padding: 3px 10px; }}
QToolTip {{ background: {text}; color: {bg}; border: none; padding: 5px 7px; }}
QMenu {{ background: {panel}; border: 1px solid {border}; }}
QMenu::item:selected {{ background: {accent}; color: {sel_fg}; }}
QScrollArea {{ background: transparent; border: none; }}

QScrollBar:vertical {{ background: transparent; width: 12px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {border}; border-radius: 6px; min-height: 28px; }}
QScrollBar::handle:vertical:hover {{ background: {accent}; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: {border}; border-radius: 6px; min-width: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
"""


THEMES = {
    "システム": "",
    "ライト・ブルー": _light(
        accent="#2563eb", accent_hover="#eef2ff", accent_press="#1d4ed8",
        bg="#eef1f6", panel="#ffffff", border="#d4dae3",
        header_bg="#ffffff", header_fg="#334155", text="#1f2933", muted="#94a3b8"),
    "ネイビー・コーポレート": _light(
        accent="#1e3a8a", accent_hover="#e6ebf5", accent_press="#172e6e",
        bg="#e9edf2", panel="#ffffff", border="#c8d0db",
        header_bg="#1e3a8a", header_fg="#ffffff", text="#1f2933", muted="#8a97a8"),
    "ティール・フラット": _light(
        accent="#0d9488", accent_hover="#e3f4f1", accent_press="#0b7d72",
        bg="#eef6f4", panel="#ffffff", border="#c5d8d4",
        header_bg="#ffffff", header_fg="#14302b", text="#14302b", muted="#7d9b95",
        pad="3px 10px", btn_pad="5px 12px"),
    "ダーク・スレート": _light(
        accent="#38bdf8", accent_hover="#1e3a52", accent_press="#0ea5e9",
        bg="#0f172a", panel="#1e293b", border="#334155",
        header_bg="#172033", header_fg="#cbd5e1", text="#e2e8f0", muted="#7c8aa0",
        primary_fg="#0b1220"),
}


def apply_theme(app, name):
    """アプリ全体にテーマを適用する。未知の名前は「システム」扱い。"""
    try:
        app.setStyle("Fusion")
    except Exception:
        pass
    app.setStyleSheet(_scale_for_font(THEMES.get(name, ""), app.font()))
    return name in THEMES


def _scale_for_font(qss, font):
    """字を大きくしたとき、枠の題（QGroupBox）が枠や中の字に重ならないよう、題の場所を字の高さから決める。
    7pt の見た目は今までと同じ（余白は下限）。チェック・丸ボタンの四角も字に合わせて大きくする。"""
    try:
        from PySide6 import QtGui
        from .main_big import is_big_pt
        if not is_big_pt(font.pointSize()):
            return qss                                  # 10pt以下は今までの見た目のまま（本番は FORCE_BIG でどの字でも新しい見た目）
        f = QtGui.QFont(font)
        f.setPointSizeF(f.pointSizeF() + 1)           # 枠の題は基準+1の字（gui.apply_ui_fonts）
        t = QtGui.QFontMetrics(f).height() + 2        # 題の高さ（上下1pxの余白つき）
        margin = max(9, t // 2)
        pad_top = max(5, t - margin + 1)
        box = max(13, min(18, int(QtGui.QFontMetrics(font).height() * 0.8)))
    except Exception:
        return qss
    qss = qss.replace("margin-top: 9px; padding: 5px 7px 4px 7px;",
                      f"margin-top: {margin}px; padding: {pad_top}px 7px 4px 7px;")
    qss = qss.replace("width: 13px; height: 13px; border: 1px solid", f"width: {box}px; height: {box}px; border: 1px solid")
    qss = qss.replace("border-radius: 7px; background: #ffffff; }", f"border-radius: {max(7, box // 2)}px; background: #ffffff; }}")
    return qss


def apply_font(app, point_size):
    """アプリ全体の基準文字サイズ[pt]を変える（フォント書体はそのまま）。"""
    try:
        pt = int(point_size)
    except (TypeError, ValueError):
        pt = DEFAULT_FONT_PT
    pt = max(5, min(pt, 22))
    font = app.font()
    font.setPointSize(pt)
    app.setFont(font)
    return pt


# 字11pt以上の画面（左の列の案B）の色・線・角の丸み。見た目を替える時はここだけを直す（2026-12-24 設計の頼み）。
# 値は main_big_b.py の各部品が、この表から作った文字列で使う。
BIG_STYLE = {
    "accent": "#0f2466",          # 題・帯の紺
    "accent_text": "#ffffff",
    "text": "#0f172a",
    "text_sub": "#334155",
    "text_dim": "#475569",        # 15px 以上・これより薄くしない（2026-12-24 設計）
    "text_faint": "#475569",
    "text_unit": "#475569",
    "card_bg": "#ffffff",
    "card_border": "#173a8a",     # エリアの枠の線
    "line": "#d5def0",            # 札の行の間・案内の帯の下
    "name_bg": "#e9f0ff",
    "changed": "#c2570a",         # 登録と違う値の数字・名前
    "changed_text": "#92400e",
    "badge_bg": "#fff1dc",
    "badge_border": "#f6c98a",
    "tag_wheel": "#1f77b4",
    "tag_worm": "#2ca02c",
    "tag_rep": "#8b5cf6",
    "radius_card": "10px",
    "radius_tag": "6px",
    "radius_small": "4px",
    # ---- 色1「仕切りをはっきり」（2026-12-24 ゆうさん決定）----
    "ground": "#2a4fa3",          # 地
    "band_bg": "#1f3f96",         # 枠の題の帯
    "band_text": "#ffffff",
    "band_sub": "#d6e4ff",        # 帯の中の日付
    "gband_bg": "#dbe6fb",        # グラフの題の帯
    "gband_text": "#0f2466",
    "bar_bg": "#0f2466",          # 上のボタンの帯・一番下の帯
    "bar_text": "#e8eefc",
    "bar_status_text": "#dbe4f5",
    "now_bg": "#fbbf24",          # 今やる所
    "now_text": "#1f2937",
    "easy_border": "#6ee7a8",
    "easy_text": "#a7f3c8",
    "flow_bg": "#e9f0ff",
    "flow_line": "#d5def0",
    "step_done_bg": "#d9f2e3",
    "step_done_text": "#15803d",
    "blue": "#1d4ed8",
    "input_bg": "#f3f6fc",
    "input_line": "#c3cfe6",
    "need_bg": "#fff7d6",
    "need_line": "#f0b429",
    "seg_bg": "#e3eaf7",
    "row_line": "#e7edf8",
    "on_ground": "#ffffff",       # 地の上にじかに載る字
    "ng": "#dc2626",
    "ng_text": "#b91c1c",
    "ok": "#16a34a",
    "ok_text": "#15803d",
    "warn_bg": "#fef3c7",
    "warn_text": "#92400e",
}
