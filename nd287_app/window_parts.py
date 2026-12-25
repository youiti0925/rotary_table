"""窓の見た目の共通の部品（2026-12-21 設計「窓の見た目の設計し直し」2章・3章・7-1）。

中の処理は持たない。窓の大きさ・欄の幅・下の帯・段の一覧・「いま」の帯・折りたたみ・右下の小さい画面だけ。
色の意味は1つ: 緑＝済・つながっている／濃紺＝今・主ボタン／赤＝止まった・危ない操作／灰＝まだ。
"""
from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

SIZE_S, SIZE_M, SIZE_L = 480, 780, 1040          # 窓の幅の3種類（小・中・大）
MAX_H = 612                                      # 高さの上限（会社PC 150% の使える所 672 から）

GREEN, NAVY, RED, GRAY = "#16a34a", "#1e3a8a", "#dc2626", "#94a3b8"
SOFT_NAVY, SOFT_RED = "#e7ecf8", "#fde8e8"

FIELD_W = {"num": 84, "short": 64, "pick": 120, "model": 190}      # 欄は中身の幅（伸ばさない）


def fix_width(widget, kind="num"):
    w = FIELD_W[kind]
    if isinstance(widget, (QtWidgets.QAbstractSpinBox, QtWidgets.QComboBox)):
        w = max(w, widget.minimumSizeHint().width() + 6)           # 字が大きい時(12pt)も、数字・選んだ文字が切れない幅にする
    elif isinstance(widget, QtWidgets.QLineEdit):
        w = max(w, widget.fontMetrics().horizontalAdvance(widget.text() or "") + 20)
    widget.setFixedWidth(w)
    return widget


def fit_size(dialog, want_w, want_h, margin=40):
    """窓の大きさを、中身の見当と、その画面に入る大きさの小さい方にする（大きい画面ではそのまま）。"""
    screen = dialog.screen() or QtWidgets.QApplication.primaryScreen()
    avail = screen.availableGeometry() if screen else QtCore.QRect(0, 0, 1280, 672)
    k = max(1.0, QtWidgets.QApplication.font().pointSizeF() / 8.0)        # 字を大きくした時(12pt)は窓も大きくする（画面を越えない）
    w = max(360, min(int(want_w * k), avail.width() - margin))
    h = max(280, min(int(want_h * k), MAX_H, avail.height() - margin))
    dialog.resize(w, h)
    return w, h


def plain(widget):
    """入れ物の widget を、親の色のまま（テーマが plain QWidget に付ける薄い地色を出さない）にする。"""
    name = widget.objectName() or "wpPlain"
    widget.setObjectName(name)
    widget.setAttribute(QtCore.Qt.WA_StyledBackground, True)
    widget.setStyleSheet(f"#{name}{{background:transparent;}}")
    return widget


def heading(text):
    lab = QtWidgets.QLabel(text)
    f = lab.font()
    f.setBold(True)
    f.setPointSizeF(max(f.pointSizeF(), 1) + 2)
    lab.setFont(f)
    return lab


def pair(*items):
    """「ラベル 欄」の組を1行に並べる（関係の深い2つは1行。欄は伸ばさない）。items: (ラベル文字 or None, ウィジェット)…"""
    row = QtWidgets.QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(6)
    for label, w in items:
        if label:
            row.addWidget(QtWidgets.QLabel(label))
        row.addWidget(w)
    row.addStretch(1)
    return row


class Chip(QtWidgets.QLabel):
    """右上の「● 18号機 つながっています」の札。state: ok(緑)／ng(赤)／none(灰)。"""

    def __init__(self, text="", state="none"):
        super().__init__()
        self.setObjectName("wpChip")
        self.set(text, state)

    def set(self, text, state="none"):
        color = {"ok": GREEN, "ng": RED}.get(state, GRAY)
        self.setText(f'<span style="color:{color}">●</span> {text}')
        self.setStyleSheet("#wpChip{border:1px solid #cbd5e1;border-radius:11px;padding:2px 10px;background:#ffffff;}")


class FoldBox(QtWidgets.QWidget):
    """ふだん変えない欄を折りたたむ。閉じている間は1行の要約だけ出す。"""

    toggled = QtCore.Signal(bool)

    def __init__(self, title, content: QtWidgets.QWidget):
        super().__init__()
        self._title = title
        plain(self)
        self.button = QtWidgets.QPushButton()
        self.button.setFlat(True)
        self.button.setCursor(QtCore.Qt.PointingHandCursor)
        self.button.setStyleSheet(f"QPushButton{{color:{NAVY};font-weight:bold;text-align:left;border:none;padding:2px 0;background:transparent;}}")
        self.summary = QtWidgets.QLabel("")
        self.summary.setStyleSheet(f"color:{GRAY};")
        self.summary.setWordWrap(True)
        self.content = content
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        lay.addWidget(self.button)
        lay.addWidget(self.summary)
        lay.addWidget(content)
        self.button.clicked.connect(lambda: self.set_open(not self.is_open()))
        self.set_open(False)

    def is_open(self):
        return not self.content.isHidden()

    def set_open(self, on):
        self.content.setVisible(bool(on))
        self.summary.setVisible(not on)
        self.button.setText(("▾ " if on else "▸ ") + self._title + ("" if on else "（ふだんは変えない）"))
        self.toggled.emit(bool(on))

    def set_summary(self, text):
        self.summary.setText(text)


STAGE_STATES = ("wait", "now", "done", "fail")


class StageList(QtWidgets.QWidget):
    """進み具合: 段の一覧。済=緑の✓／今=濃紺（点数の棒つき）／失敗=赤／まだ=灰。
    今・失敗の行は、番号から状態の字まで端から端まで塗る。右端の操作ボタン（「送る…」など）の列は塗らない（add_action）。"""

    ACTION_W = 96

    def __init__(self, stages):
        super().__init__()
        self.stages = list(stages)                 # [(key, 名前)]
        self.rows = {}
        col = QtWidgets.QVBoxLayout(self)
        col.setContentsMargins(0, 2, 0, 2)
        col.setSpacing(3)
        self.setObjectName("stWrap")
        self.setStyleSheet("#stWrap{background:transparent;}")      # 入れ物はグループの白のまま。塗るのは行（stRow）だけ
        for r, (key, name) in enumerate(self.stages):
            mark = QtWidgets.QLabel()
            mark.setFixedSize(20, 20)
            mark.setAlignment(QtCore.Qt.AlignCenter)
            title = QtWidgets.QLabel(name)
            detail = QtWidgets.QLabel("")
            detail.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            bar = QtWidgets.QProgressBar()
            bar.setTextVisible(False)
            bar.setFixedHeight(6)
            bar.hide()
            box = QtWidgets.QVBoxLayout()
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(1)
            box.addWidget(title)
            box.addWidget(bar)
            holder = QtWidgets.QWidget()                       # 塗る入れ物（番号・名前・棒・状態の字）。下の行全体の背景
            holder.setObjectName("stRow")
            holder.setAttribute(QtCore.Qt.WA_StyledBackground, True)
            holder.setAutoFillBackground(False)
            hl = QtWidgets.QHBoxLayout(holder)
            hl.setContentsMargins(4, 2, 8, 2)
            hl.setSpacing(6)
            hl.addWidget(mark, 0, QtCore.Qt.AlignVCenter)
            hl.addLayout(box, 1)
            hl.addWidget(detail, 0)
            slot_w = QtWidgets.QWidget()
            slot_w.setFixedWidth(self.ACTION_W)
            sl = QtWidgets.QHBoxLayout(slot_w)
            sl.setContentsMargins(0, 0, 0, 0)
            line = QtWidgets.QHBoxLayout()
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(6)
            line.addWidget(holder, 1)
            line.addWidget(slot_w, 0)
            wrap = QtWidgets.QWidget()
            wrap.setObjectName("stWrap")
            wrap.setLayout(line)
            slot_w.setObjectName("stWrap")
            col.addWidget(wrap)
            self.rows[key] = dict(mark=mark, title=title, detail=detail, bar=bar, holder=holder, wrap=wrap, slot=sl, slot_w=slot_w,
                                  action=None, n=r + 1, state="wait", visible=True, detail_text="")
        self.reset()

    def show_only(self, keys):
        """いま通る段だけ見せ、番号を振り直す。"""
        n = 0
        for key, _ in self.stages:
            row = self.rows[key]
            on = key in keys
            row["visible"] = on
            row["wrap"].setVisible(on)
            if on:
                n += 1
                row["n"] = n
                self.set_state(key, row["state"], row["detail_text"] if row["state"] in ("done", "fail") else "",
                               row["bar"].value(), row["bar"].maximum() if not row["bar"].isHidden() else None)

    def add_action(self, key, button):
        row = self.rows[key]
        row["slot"].addWidget(button)
        row["action"] = button

    def reset(self):
        for key, _ in self.stages:
            self.set_state(key, "wait")

    def state_of(self, key):
        return self.rows[key]["state"]

    def set_state(self, key, state, detail="", done=0, total=None):
        row = self.rows[key]
        row["state"] = state
        color = {"done": GREEN, "now": NAVY, "fail": RED}.get(state, GRAY)
        glyph = {"done": "✓", "fail": "✕"}.get(state, str(row["n"]))
        filled = state in ("done", "now", "fail")
        row["mark"].setText(glyph)
        row["mark"].setStyleSheet(
            f"background:{color if filled else '#ffffff'};color:{'#ffffff' if filled else GRAY};"
            f"border:1px solid {color};border-radius:10px;font-weight:bold;")
        row["title"].setStyleSheet(f"background:transparent;color:{'#1f2933' if state != 'wait' else GRAY};font-weight:{'bold' if state == 'now' else 'normal'};")
        text = detail or {"wait": "まだ", "now": "測っています" if total or done else "進めています", "done": "済", "fail": "止まりました"}[state]
        row["detail_text"] = detail
        row["detail"].setText(text)
        row["detail"].setStyleSheet(f"background:transparent;color:{color};")
        bg = SOFT_RED if state == "fail" else SOFT_NAVY if state == "now" else "transparent"
        row["holder"].setStyleSheet(f"#stRow{{background:{bg};border-radius:3px;}}")
        bar = row["bar"]
        if state == "now" and total:
            bar.setRange(0, int(total))
            bar.setValue(min(int(done), int(total)))
            bar.setStyleSheet(f"QProgressBar{{background:#dbe3f3;border:none;border-radius:3px;}}QProgressBar::chunk{{background:{NAVY};border-radius:3px;}}")
            bar.show()
            row["detail"].setText(f"{int(done)} / {int(total)} 点")
        else:
            bar.hide()

    def current(self):
        """今の段の key（無ければ None）。"""
        for key, _ in self.stages:
            if self.rows[key]["state"] in ("now", "fail"):
                return key
        return None


class CircleSteps(QtWidgets.QWidget):
    """① ─ ② ─ ③ の横並び。丸の印は段の一覧（StageList）と同じ（済=緑の✓／今=濃紺／まだ=灰）。"""

    def __init__(self):
        super().__init__()
        self._text = ""
        self._h = QtWidgets.QHBoxLayout(self)
        self._h.setContentsMargins(0, 3, 0, 3)
        self._h.setSpacing(6)
        self.setMinimumHeight(28)
        plain(self)

    def text(self):
        return self._text

    def minimumSizeHint(self):                 # 字が大きい時は右が切れてよい（窓の最低幅を押し上げない）
        return QtCore.QSize(200, 28)

    def set_steps(self, items):
        """items: [(番号, 名前, 'done'|'now'|'wait'|'skip', 補足)]"""
        while self._h.count():
            it = self._h.takeAt(0)
            wd = it.widget()
            if wd is not None:
                wd.hide()
                wd.setParent(None)
                wd.deleteLater()
        out = []
        for i, (n, name, state, note) in enumerate(items):
            color = {"done": GREEN, "now": NAVY}.get(state, GRAY)
            filled = state in ("done", "now")
            mark = QtWidgets.QLabel("✓" if state == "done" else str(n))
            mark.setFixedSize(20, 20)
            mark.setAlignment(QtCore.Qt.AlignCenter)
            if state == "now":                                 # 今の段だけ濃い青の面に白い字（丸は白）
                mark.setStyleSheet(f"background:#ffffff;color:{NAVY};border:1px solid #ffffff;border-radius:10px;font-weight:bold;")
            else:
                mark.setStyleSheet(f"background:{color if filled else '#ffffff'};color:{'#ffffff' if filled else '#334155'};"
                                   f"border:1px solid {color if filled else '#64748b'};border-radius:10px;font-weight:bold;")
            if note and state in ("wait", "skip"):            # まだ先の段の補足は名前の下に出さず、触ると出す（字が大きい時に右が切れる）
                lab = QtWidgets.QLabel(name)
                lab.setToolTip(f"{name}（{note}）")
            else:
                lab = QtWidgets.QLabel(name + (f"（{note}）" if note else ""))
            if state == "now":
                lab.setStyleSheet("background:transparent;color:#ffffff;font-weight:bold;")
                pill = QtWidgets.QFrame()
                pill.setObjectName("wpNowPill")
                pill.setStyleSheet(f"QFrame#wpNowPill{{background:{NAVY};border-radius:8px;}}")
                _pl = QtWidgets.QHBoxLayout(pill)
                _pl.setContentsMargins(6, 3, 12, 3)
                _pl.setSpacing(6)
                _pl.addWidget(mark)
                _pl.addWidget(lab)
                self._h.addWidget(pill)
            else:
                lab.setStyleSheet(f"background:transparent;color:{'#1f2933' if state == 'done' else '#334155'};font-weight:normal;")
                self._h.addWidget(mark)
                self._h.addWidget(lab)
            if i < len(items) - 1:
                line = QtWidgets.QLabel("─")
                line.setStyleSheet(f"background:transparent;color:{GRAY};")
                self._h.addWidget(line)
            out.append(name + (f"（{note}）" if note else ""))
        self._h.addStretch(1)
        self._text = "　─　".join(out)


class NowBand(QtWidgets.QLabel):
    """「いま: …」の帯。濃紺＝今／赤＝止まった／緑＝全部済／灰＝まだ。"""

    def __init__(self):
        super().__init__("いま: まだ始めていません")
        self.setObjectName("wpNow")
        self.setWordWrap(True)
        pt = QtWidgets.QApplication.font().pointSize()
        self._pt = (pt if pt > 0 else 9) + 2              # 毎回 font() を読むと前の指定を足し込んで大きくなり続ける。最初に1回だけ決める
        self.show_text("まだ始めていません", "idle")

    def show_text(self, text, kind="now"):
        bg = {"now": NAVY, "fail": RED, "done": GREEN}.get(kind, "#cbd5e1")
        fg = "#ffffff" if kind != "idle" else "#334155"
        head = {"fail": "", "done": ""}.get(kind, "いま: ")
        self.setText(head + text)
        self.setStyleSheet(f"#wpNow{{background:{bg};color:{fg};font-weight:bold;padding:6px 10px;border-radius:4px;font-size:{self._pt}pt;}}")
        self.kind = kind


def danger_button(text):
    b = QtWidgets.QPushButton(text)
    b.setStyleSheet(f"QPushButton{{color:{RED};border:1px solid {RED};background:#ffffff;padding:4px 12px;border-radius:4px;}}"
                    f"QPushButton:disabled{{color:{GRAY};border-color:#cbd5e1;}}")
    return b


def primary_button(text):
    b = QtWidgets.QPushButton(text)
    b.setObjectName("primary")
    b.setMinimumWidth(88)
    return b


def menu_button(text, items):
    """「やり直し ▾」のような、ふだん使わない物をまとめるボタン。items: [(文字, 呼ぶ関数)]。メニューの項目を返す。"""
    b = QtWidgets.QPushButton(text + " ▾")
    b.setMinimumWidth(88)
    menu = QtWidgets.QMenu(b)
    actions = []
    for label, fn in items:
        act = menu.addAction(label)
        act.triggered.connect(lambda _=False, f=fn: f())
        actions.append(act)
    b.setMenu(menu)
    b.setStyleSheet("QPushButton::menu-indicator{image:none; width:0px;}")      # 字の ▾ だけにする（矢印が二重に出ない）
    return b, actions


def _esc(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class MiniPanel(QtWidgets.QWidget):
    """CARTO が主役の間、画面の右下に出す小さい画面（340×207・案_6b）。段は丸の1列、今の段だけ棒と点数。
    押せるのは「元の大きさ」と「中止」だけ。人が動かした場所は覚える（settings）。"""

    restore = QtCore.Signal()
    stop = QtCore.Signal()
    reset = QtCore.Signal()

    SIZE = (340, 207)

    def __init__(self, stages, settings=None):
        super().__init__(None, QtCore.Qt.Tool | QtCore.Qt.WindowStaysOnTopHint | QtCore.Qt.FramelessWindowHint)
        self.setAttribute(QtCore.Qt.WA_ShowWithoutActivating, True)            # 出てもCARTOの画面からフォーカスを奪わない
        self.settings = settings if settings is not None else {}
        self.keys = [k for k, _ in stages]
        self.names = dict(stages)
        self.setObjectName("wpMini")
        self.setStyleSheet("#wpMini{background:#eef1f6;border:1px solid #94a3b8;}")
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(5)
        self.hands = QtWidgets.QLabel("CARTOを動かしています。触らないでください")
        self.hands.setStyleSheet(f"background:{RED};color:#ffffff;font-weight:bold;padding:3px 8px;border-radius:3px;")
        self.head = QtWidgets.QLabel("")
        self.head.setStyleSheet("font-weight:bold;")
        self.dots = {}
        dots = QtWidgets.QHBoxLayout()
        dots.setSpacing(4)
        for n, k in enumerate(self.keys, 1):
            d = QtWidgets.QLabel(str(n))
            d.setFixedSize(20, 20)
            d.setAlignment(QtCore.Qt.AlignCenter)
            self.dots[k] = d
            dots.addWidget(d)
        self.bar = QtWidgets.QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar_text = QtWidgets.QLabel("")
        self.bar_text.setStyleSheet(f"color:{NAVY};")
        barrow = QtWidgets.QHBoxLayout()
        self.bar_name = QtWidgets.QLabel("")
        barrow.addWidget(self.bar_name)
        barrow.addWidget(self.bar, 1)
        barrow.addWidget(self.bar_text)
        self.eta = QtWidgets.QLabel("")                                      # 全部の終わりの時刻と残り（2026-12-22 ゆうさん）
        self.eta.setStyleSheet("font-weight:bold;")
        self.now = NowBand()
        self.b_reset = danger_button("リセット")                              # 長い字は 340 幅で端が切れた
        self.b_reset.setToolTip("リセット（機械を止める）")
        self.b_restore = QtWidgets.QPushButton("元の大きさ")
        self.b_stop = QtWidgets.QPushButton("中止")
        btn = QtWidgets.QHBoxLayout()
        btn.addWidget(self.b_reset)
        btn.addStretch(1)
        btn.addWidget(self.b_restore)
        btn.addWidget(self.b_stop)
        for w in (self.hands, self.head):
            lay.addWidget(w)
        lay.addLayout(dots)
        lay.addLayout(barrow)
        lay.addWidget(self.eta)
        lay.addWidget(self.now)
        lay.addLayout(btn)
        self.b_restore.clicked.connect(self.restore)
        self.b_stop.clicked.connect(self.stop)
        self.b_reset.clicked.connect(self.reset)
        self.resize(*self.SIZE)
        self.setMinimumSize(*self.SIZE)
        self.setMaximumWidth(self.SIZE[0])                 # 長い案内でも横に伸ばさない（字は折り返す）
        self.set_state({k: ("wait", "", 0, None) for k in self.keys}, "", "", "idle")

    def set_state(self, states, head, now_text, now_kind):
        """states: {key: (状態, 詳細, 点, 全部)}"""
        cur = None
        for k in self.keys:
            st, _detail, _n, _tot = states.get(k, ("wait", "", 0, None))
            color = {"done": GREEN, "now": NAVY, "fail": RED}.get(st, GRAY)
            filled = st in ("done", "now", "fail")
            self.dots[k].setText({"done": "✓", "fail": "✕"}.get(st, str(self.keys.index(k) + 1)))
            self.dots[k].setStyleSheet(f"background:{color if filled else '#ffffff'};color:{'#ffffff' if filled else GRAY};"
                                       f"border:1px solid {color};border-radius:10px;font-weight:bold;")
            if st in ("now", "fail"):
                cur = k
        self.head.setText(head)
        if cur is not None and states[cur][3] and states[cur][0] == "now":
            _st, _d, n, tot = states[cur]
            self.bar.setRange(0, int(tot))
            self.bar.setValue(min(int(n), int(tot)))
            self.bar.setStyleSheet(f"QProgressBar{{background:#dbe3f3;border:none;border-radius:3px;}}QProgressBar::chunk{{background:{NAVY};border-radius:3px;}}")
            self.bar_name.setText(f"{self.keys.index(cur) + 1} {self.names[cur]}")
            self.bar_text.setText(f"{int(n)} / {int(tot)} 点")
            for w in (self.bar, self.bar_name, self.bar_text):
                w.show()
        else:
            for w in (self.bar, self.bar_name, self.bar_text):
                w.hide()
        if now_text:
            self.now.show_text(now_text, now_kind)

    def set_eta(self, text):
        self.eta.setText(text)
        self.eta.setVisible(bool(text))

    def set_hands_off(self, on):
        self.hands.setVisible(bool(on))

    HANDS_TEXT = "CARTOを動かしています。触らないでください"

    def set_alert(self, text, detail=""):
        """人にしてほしい事・知らせたい事を、赤い帯に大きな字で出す。None で元の文へ。detail は下に小さい字で足す（手順）。
        小さい画面は大きい窓を隠すので、起動待ち・レーザーが弱い時の案内はここに出す（2026-12-24 オークマ）。"""
        self.hands.setWordWrap(True)
        if text:
            self.hands.setTextFormat(QtCore.Qt.RichText)
            html = f"<span style='font-size:16pt'>{_esc(text)}</span>"
            if detail:
                html += f"<br><span style='font-size:11pt;font-weight:normal'>{_esc(detail).replace(chr(10), '<br>')}</span>"
            self.hands.setText(html)
            self.hands.setStyleSheet(f"background:{RED};color:#ffffff;font-weight:bold;padding:6px 8px;border-radius:3px;")
            self.hands.show()
        else:
            self.hands.setTextFormat(QtCore.Qt.PlainText)
            self.hands.setText(self.HANDS_TEXT)
            self.hands.setStyleSheet(f"background:{RED};color:#ffffff;font-weight:bold;padding:3px 8px;border-radius:3px;")

    # --- 置き場所: 右下を初めの場所にし、人が動かしたら覚える。CARTOの画面に重なるなら空いた隅へ（会社PCで見て決める） ---
    def place(self):
        saved = self.settings.get("carto_mini_pos")
        screen = QtWidgets.QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else QtCore.QRect(0, 0, 1280, 672)
        if isinstance(saved, (list, tuple)) and len(saved) == 2:
            x, y = int(saved[0]), int(saved[1])
            if avail.adjusted(-20, -20, 20, 20).contains(QtCore.QPoint(x + 40, y + 40)):
                self.move(x, y)
                return
        self.move(avail.right() - self.width() - 8, avail.bottom() - self.height() - 8)

    def moveEvent(self, e):
        super().moveEvent(e)
        if self.isVisible() and self.settings is not None:
            self.settings["carto_mini_pos"] = [self.x(), self.y()]


def btn_row(*widgets, stretch_left=False):
    """ボタンを字の幅で左寄せに並べる行（全幅に伸ばさない・灰色の帯を付けない）。"""
    row = QtWidgets.QWidget()
    plain(row)
    h = QtWidgets.QHBoxLayout(row)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(6)
    if stretch_left:
        h.addStretch(1)
    for w in widgets:
        if isinstance(w, QtWidgets.QPushButton):
            w.setMinimumWidth(88)
            w.setSizePolicy(QtWidgets.QSizePolicy.Fixed, QtWidgets.QSizePolicy.Fixed)
        h.addWidget(w)
    if not stretch_left:
        h.addStretch(1)
    return row


def connect_band(host_label, e_host, port_label, sp_port, b_connect, b_disconnect, b_setup, lbl_state, extra=(), state_inline=False):
    """「機械につなぐ」の1行の帯（全部の窓で同じ物。2026-12-21 設計 決まり5）:
    IP・ポート・［つなぐ］［切る］［はじめての設定］・右に状態の札。欄は中身の幅で伸ばさない。"""
    band = QtWidgets.QFrame()
    band.setObjectName("connectBand")
    band.setStyleSheet("QFrame#connectBand{background:#ffffff; border:1px solid #cbd5e1; border-radius:8px;}"
                       "QFrame#connectBand QLabel{background:transparent; border:none;}")
    outer = QtWidgets.QVBoxLayout(band)                # 上の行=欄とボタン／下の行=状態の文（長くても切れない）
    outer.setContentsMargins(10, 6, 10, 6)
    outer.setSpacing(2)
    h = QtWidgets.QHBoxLayout()
    h.setSpacing(8)
    outer.addLayout(h)
    fm = e_host.fontMetrics()                       # 字が大きい時(12pt)も、IPと番号が切れない幅にする
    e_host.setFixedWidth(max(120, fm.horizontalAdvance("255.255.255.255") + 20))
    sp_port.setFixedWidth(max(64, sp_port.minimumSizeHint().width() + 6))
    h.addWidget(QtWidgets.QLabel(host_label))
    h.addWidget(e_host)
    h.addWidget(QtWidgets.QLabel(port_label))
    h.addWidget(sp_port)
    for lab, w in extra:                       # 号機の欄など（ラベル, 欄）
        h.addWidget(QtWidgets.QLabel(lab))
        h.addWidget(w)
    for b in (b_connect, b_disconnect, b_setup):
        if b is None:
            continue
        b.setMinimumWidth(max(88, b.sizeHint().width()))
        b.setSizePolicy(QtWidgets.QSizePolicy.Fixed, QtWidgets.QSizePolicy.Fixed)
        h.addWidget(b)
    h.addStretch(1)
    if state_inline:                                   # 新しい見た目: 状態の札は同じ行の右はし（長い文は下の行へ折り返さず、札の中で2行になる）
        lbl_state.setWordWrap(True)
        lbl_state.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        lbl_state.setMinimumWidth(lbl_state.fontMetrics().horizontalAdvance("つながっていません") + 34)       # この一言は折り返さない
        lbl_state.setMaximumWidth(max(260, lbl_state.fontMetrics().horizontalAdvance("つながりました（127.0.0.1:8193）") + 40))
        lbl_state.setContentsMargins(18, 0, 0, 0)
        h.addWidget(lbl_state)
        return band
    lbl_state.setWordWrap(True)                       # 長い知らせ（例: FOCAS 用の Python が見つかりません）を切らずに2行で出す
    lbl_state.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
    lbl_state.setMinimumWidth(max(110, lbl_state.fontMetrics().horizontalAdvance("つながっていません") + 28))
    lbl_state.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Preferred)
    lbl_state.setContentsMargins(18, 0, 0, 0)
    outer.addWidget(lbl_state)
    return band


def step_list_style(lst):
    """左の「段の一覧」の見た目: 角丸の白い面・行の高さ26前後・選んだ行は濃紺に白字。"""
    lst.setStyleSheet(
        "QListWidget{background:#ffffff; border:1px solid #cbd5e1; border-radius:8px; padding:4px; outline:0;}"
        "QListWidget::item{height:26px; padding-left:6px; border-radius:6px; color:#1f2937;}"
        "QListWidget::item:selected{background:#1e3a8a; color:#ffffff;}"
        "QListWidget::item:hover:!selected{background:#e7ecf8;}")
    lst.setFrameShape(QtWidgets.QFrame.NoFrame)
    lst.setFocusPolicy(QtCore.Qt.NoFocus)


class StateLabel(QtWidgets.QLabel):
    """つなぐ帯の右の状態の文。文字はそのまま（text() は変えない）。左に灰・緑・赤の丸を描く
    （「つながりました」「動作中」は緑、「エラー」「できません」「書きません」などは赤、それ以外は灰）。"""

    def __init__(self, text=""):
        super().__init__(text)
        self.setContentsMargins(18, 0, 0, 0)

    def dot_color(self):
        t = self.text()
        if t.startswith(("つながりました", "動作中")) and "ただし" not in t:
            return GREEN
        if any(k in t for k in ("エラー", "できません", "書きません", "失敗", "ただし")):
            return RED
        return GRAY

    def paintEvent(self, ev):
        super().paintEvent(ev)
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor(self.dot_color()))
        r = 4
        p.drawEllipse(QtCore.QPoint(8, self.height() // 2), r, r)
        p.end()


class AutoHideLabel(QtWidgets.QLabel):
    """文が空の間は場所を取らない（空の行で、つなぐ帯と本体の間が空かない）。"""

    def __init__(self, text=""):
        super().__init__(text)
        self.setVisible(bool(text))

    def setText(self, text):
        super().setText(text)
        self.setVisible(bool(text))


# --- 道具の窓の共通の決まり（設計 2章 規則2・3）を、窓が初めて出るときに1回だけ当てる -------------------------------
_TIDY_SKIP = {"SettingsDialog", "FocasDialog", "FocasWriteDialog", "FocasProgramSendDialog", "ProgramDialog", "ParamWizardDialog",
              "PastDataDialog", "CartoRunDialog", "HelpDialog", "GraphZoomDialog", "EasyModeDialog", "DetailDialog"}
_PATHY = ("場所", "フォルダ", "パス", "path", "dir", "ファイル", "\\\\")


def tidy_dialog(dlg):
    """入力欄を窓の幅いっぱいに伸ばさず、中身の幅にする（フォームの1行に1つだけある欄。数の欄は短く）。
    置き場所の欄（フォルダ・ファイルのパス）は伸ばしたまま。表・ボタン・並んだ行には触らない。"""
    if getattr(dlg, "_tidied", False):
        return
    dlg._tidied = True
    big = 16777215
    for tb in dlg.findChildren(QtWidgets.QTableWidget):          # 空の表に一言
        if tb.columnCount() > 0 and tb.property("emptyHint") is None and not tb.isHidden():
            tb.setProperty("emptyHint", True)
            _EmptyHint(tb)
    btns = [b for b in dlg.findChildren(QtWidgets.QPushButton) if b.isVisibleTo(dlg) and b.text()]
    if len(btns) == 1 and btns[0].text() == "閉じる":                  # 閉じるだけの窓は、それが主ボタン
        btns[0].setObjectName("primary")
        btns[0].setMinimumWidth(88)
        btns[0].style().unpolish(btns[0]); btns[0].style().polish(btns[0])
    for form in dlg.findChildren(QtWidgets.QFormLayout):
        for r in range(form.rowCount()):
            it = form.itemAt(r, QtWidgets.QFormLayout.FieldRole)
            wd = it.widget() if it is not None else None
            if wd is None or wd.maximumWidth() < big:
                continue
            if isinstance(wd, (QtWidgets.QSpinBox, QtWidgets.QDoubleSpinBox, QtWidgets.QDateEdit, QtWidgets.QTimeEdit)):
                wd.setMaximumWidth(max(120, wd.minimumSizeHint().width() + 8))
            elif isinstance(wd, QtWidgets.QComboBox):
                wd.setMaximumWidth(max(340, wd.sizeHint().width() + 8))
            elif isinstance(wd, QtWidgets.QLineEdit):
                hint = (wd.placeholderText() or "") + (wd.text() or "") + wd.objectName() + (wd.toolTip() or "")
                if any(k in hint for k in _PATHY) or len(wd.placeholderText() or "") > 28:
                    continue
                wd.setMaximumWidth(320)


class _EmptyHint(QtCore.QObject):
    """空の表の真ん中に「まだありません」と薄く出す（規則6）。表に行が入ると消える。"""

    def __init__(self, table, text="まだありません"):
        super().__init__(table)
        self.t = table
        self.lab = QtWidgets.QLabel(text, table.viewport())
        self.lab.setAlignment(QtCore.Qt.AlignCenter)
        self.lab.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
        self.lab.setStyleSheet("background:transparent;color:#94a3b8;")
        table.viewport().installEventFilter(self)
        m = table.model()
        if m is not None:
            for sig in (m.rowsInserted, m.rowsRemoved, m.modelReset, m.layoutChanged):
                sig.connect(self.sync)
        self.sync()

    def eventFilter(self, obj, ev):
        if ev.type() in (QtCore.QEvent.Resize, QtCore.QEvent.Show):
            self.sync()
        return False

    def sync(self, *_):
        try:
            n = self.t.model().rowCount() if self.t.model() is not None else 0
            self.lab.setGeometry(self.t.viewport().rect())
            self.lab.setVisible(n == 0)
        except RuntimeError:
            pass


def tight_rows(tb):
    """表の行の高さを22〜24に（既定の約30だと、見える行が少ない）。行ごとに高さが決まる表（折り返し）には触らない。"""
    if tb.property("rowsTight") is not None:
        return
    tb.setProperty("rowsTight", True)
    vh = tb.verticalHeader()
    if vh.sectionResizeMode(0) in (QtWidgets.QHeaderView.Fixed, QtWidgets.QHeaderView.Interactive) and vh.defaultSectionSize() > 24:
        vh.setMinimumSectionSize(20)
        vh.setDefaultSectionSize(24)


def grow_to_fit(dlg):
    """折り返す文のある窓が、字が大きい時に文を重ねて切る(高さが足りない)のを防ぐ。足りない高さだけ足す（画面は越えない）。"""
    try:
        lay = dlg.layout()
        if lay is None or not dlg.isVisible() or dlg.isMaximized() or dlg.isFullScreen():
            return
        need = lay.totalHeightForWidth(dlg.width()) if lay.hasHeightForWidth() else lay.sizeHint().height()
        need = max(need, lay.minimumSize().height())
        screen = dlg.screen() or QtWidgets.QApplication.primaryScreen()
        cap = screen.availableGeometry().height() - 40
        want = min(need, cap)
        if want > dlg.height() + 2:
            dlg.resize(dlg.width(), want)
    except Exception:
        pass


class _TidyFilter(QtCore.QObject):
    def eventFilter(self, obj, ev):
        if ev.type() == QtCore.QEvent.Show and isinstance(obj, QtWidgets.QTableView):
            try:
                if type(obj).__module__ != "pyqtgraph" and obj.window() is not None:
                    tight_rows(obj)
            except Exception:
                pass
        if ev.type() == QtCore.QEvent.Show and isinstance(obj, QtWidgets.QDialog):
            if type(obj).__module__.startswith("nd287_app"):
                try:                                           # 表だけ・欄だけの窓は、同じ共通の見た目（上の帯・白い枠・下の帯）にする
                    from . import tool_look
                    tool_look.reskin(obj)
                except Exception:
                    pass
            if type(obj).__name__ not in _TIDY_SKIP and type(obj).__module__.startswith("nd287_app"):
                try:
                    tidy_dialog(obj)
                except Exception:                              # 見た目の整えで窓を開けなくしない
                    pass
                QtCore.QTimer.singleShot(0, lambda d=obj: grow_to_fit(d))
        return False


def install_rules(app):
    """アプリ全体に1回。窓が初めて出るとき tidy_dialog を当てる。"""
    if getattr(app, "_tidy_filter", None) is None:
        app._tidy_filter = _TidyFilter(app)
        app.installEventFilter(app._tidy_filter)


def japanese_error(e, what="読めませんでした"):
    """窓に出す失敗の一言。英語の例外文（[Errno 2] …）はそのまま出さず、日本語にして、元の文は記録（ログ）へ残す。"""
    import logging
    logging.getLogger("nd287").warning("%s: %r", what, e)
    if isinstance(e, FileNotFoundError):
        why = "ファイルが見つかりません"
    elif isinstance(e, PermissionError):
        why = "ファイルを開けません（ほかで使用中か、権限がありません）"
    elif isinstance(e, UnicodeError):
        why = "文字の形式が違うため読めません"
    elif isinstance(e, OSError):
        why = "ファイルの読み書きに失敗しました"
    else:
        why = "中身の形が想定と違います"
    return f"{what}: {why}（くわしい内容は記録に残しました）"


def connect_now_style(btn, connected):
    """つなぐ: つながっていない間は「今押す所」の黄色、つながったら白（黄色は次の主ボタンへ移る）。"""
    want = "tlplain" if connected else "now"
    if btn.objectName() != want:
        btn.setObjectName(want)
        btn.style().unpolish(btn)
        btn.style().polish(btn)
