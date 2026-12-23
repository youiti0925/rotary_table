# -*- coding: utf-8 -*-
"""機械につながない CARTO 通しの画面部品（2026-12-23 ゆうさん。設計 /mnt/project-files/設計/つながない制御装置でCARTOを測る流れ_設計_20261223.md 3章）。

通常画面（CARTO の通しの窓）とはじめてモードが、同じ部品を使う（二つ作らない）。機械には何も送らない・読まない。
  CartoProgramPanel  … 打つプログラムの札（軸の選び・向き・サブ→本体の順・青い数字・A4印刷）
  CartoProgramDialog … 上の部品を窓に入れたもの（窓の「打つプログラムを見る」）
  TrialDialog        … W2 試し（全速の前に必ず。向き → 1点だけ）
  FailureDialog      … W3 途中で失敗した時（機械は動き続けるので、人が止めて戻し、失敗した段だけ測り直す）
文の決まり: 手順には「何のためか」を書く。内部の言葉（kind 名・M00 など）は出さない。
"""
from __future__ import annotations

import html

from PySide6 import QtCore, QtGui, QtWidgets

from . import carto_nc_subs as S

MONO = "font-family:Consolas,'MS Gothic',monospace;"
CARD = "background:#F4F7FA; border:1px solid #C9D3DD; border-radius:8px;"
CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
AXIS_LETTERS = ("A", "B", "C")

NOTE_TYPING = ("機械には何も送りません。機械の「プログラム編集」で、上から順に1本ずつ打ちます。"
               "呼ばれる側（サブ）が先に無いと、動かした時にアラームになります。")
NOTE_BLUE = "青い数字は、測り方で変わる所です。型式が変われば、ここだけ直せば使えます。"
NOTE_TYPO = ("小数点を落とさないでください（4. を 4 と打たない）。O（オー）は行の頭の1字だけで、ほかは 0（ゼロ）です。"
             "行の終わりは EOB キーです（画面の「；」）。")


def counts_text(progset):
    n, lines, shots = progset.totals()
    return f"打つのは全部で {n} 本・{lines} 行です。測る点は全部で {shots} 点です。"


def card_title(i, p):
    kind = {"test": "試し用", "sub": "サブ", "main": "本体", "stage": "段だけの本体"}[p.role]
    mark = CIRCLED[i] if i < len(CIRCLED) else f"{i + 1}."
    return f"{mark} {kind}　O{p.number}（{len(p.all_lines)}行）　{p.ja}"


def print_html(progset):
    parts = ["<h2>機械に打つ CARTO 用プログラム</h2>", f"<p>{html.escape(counts_text(progset))}</p>"]
    for i, p in enumerate(progset.progs):
        parts.append(f"<h3>{html.escape(card_title(i, p))}</h3><pre>{html.escape(chr(10).join(p.all_lines))}</pre>")
    return "".join(parts)


def print_dialog(parent, html_text):
    """A4 で印刷する。失敗は文で返す（出せなければ ""）。"""
    try:
        from PySide6.QtPrintSupport import QPrintDialog, QPrinter
        pr = QPrinter(QPrinter.HighResolution)
        dlg = QPrintDialog(pr, parent)
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return ""
        doc = QtGui.QTextDocument()
        doc.setHtml(html_text)
        doc.print_(pr)
        return ""
    except Exception as e:                      # noqa: BLE001
        return f"印刷できませんでした: {e}"


class CartoProgramPanel(QtCore.QObject):
    """打つプログラムの札。make(axis, reverse) -> SubSet（作れなければ ValueError）。
    自分の窓は持たず、渡された縦の並び（layout）の中に札を並べる（入れ物の中に入れ子の窓を作ると、はじめてモードの右の欄で縦に潰れた）。"""

    changed = QtCore.Signal()                   # 軸・向き・「打った」の印が変わった

    def __init__(self, make, layout, *, axis="", reverse=False, fs=None, note=True):
        super().__init__(layout)
        self.make = make
        self._axis = str(axis or "").strip().upper()[:1]
        self._reverse = bool(reverse)
        self.fs = fs or (lambda px: px)
        self._note = bool(note)                 # 打ち方の説明（頁の上に同じ文がある時は出さない）
        self.progset = None
        self._checks = []
        self._axis_btns = {}
        self._owner = layout.parentWidget()
        self._top = QtWidgets.QVBoxLayout()
        self._top.setSpacing(6)
        layout.addLayout(self._top)
        self._body = QtWidgets.QVBoxLayout()
        self._body.setSpacing(4)
        layout.addLayout(self._body)
        self._build_top()
        self.refresh()

    # ---------------------------------------------------------------- 上: 軸と向き
    def _lab(self, text, style="", layout=None):
        lb = QtWidgets.QLabel(text)
        lb.setWordWrap(True)
        lb.setStyleSheet(style or f"color:#17212B; font-size:{self.fs(14)}px;")
        (layout or self._body).addWidget(lb)
        return lb

    def _build_top(self):
        self._lab("動かす軸（テーブルをつないだ軸の文字）。違う軸が回るとケガをします。",
                  f"font-size:{self.fs(14)}px; font-weight:bold;", self._top)
        row = QtWidgets.QHBoxLayout()
        for a in AXIS_LETTERS:
            b = QtWidgets.QPushButton(f"{a}軸")
            b.setCheckable(True)
            b.setMinimumSize(64, 34)
            b.setStyleSheet(f"QPushButton{{font-size:{self.fs(15)}px; font-weight:bold;}}"
                            "QPushButton:checked{background:#1E3A8A; color:#FFFFFF; border:2px solid #0F2A6B;}")
            b.clicked.connect(lambda _c=False, aa=a: self.set_axis(aa))
            row.addWidget(b)
            self._axis_btns[a] = b
        self.e_other = QtWidgets.QLineEdit()
        self.e_other.setPlaceholderText("ほかの字")
        self.e_other.setMaximumWidth(90)
        self.e_other.setMaxLength(1)
        self.e_other.editingFinished.connect(lambda: self.e_other.text().strip() and self.set_axis(self.e_other.text()))
        row.addWidget(self.e_other)
        row.addStretch(1)
        self._top.addLayout(row)
        self.x_rev = QtWidgets.QCheckBox("向きを逆にする（試しで、見た目と逆に回った時だけ）")
        self.x_rev.setChecked(self._reverse)
        self.x_rev.toggled.connect(self._rev_changed)
        self._top.addWidget(self.x_rev)
        self._sync_axis_buttons()

    def _sync_axis_buttons(self):
        for a, b in self._axis_btns.items():
            b.setChecked(a == self._axis)
        if self._axis and self._axis not in AXIS_LETTERS:
            self.e_other.setText(self._axis)

    def axis(self):
        return self._axis

    def reverse(self):
        return self._reverse

    def set_axis(self, letter):
        letter = str(letter or "").strip().upper()[:1]
        if letter == self._axis:
            self._sync_axis_buttons()
            return
        self._axis = letter
        self._sync_axis_buttons()
        self.refresh()
        self.changed.emit()

    def _rev_changed(self, on):
        self._reverse = bool(on)
        self.refresh()
        self.changed.emit()

    # ---------------------------------------------------------------- 中: 札
    def _clear(self):
        while self._body.count():
            it = self._body.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self._checks = []

    def refresh(self):
        """札を作り直す（軸・向き・条件が変わった時）。「打った」の印は消える。"""
        self._clear()
        self.progset = None
        if not self._axis:
            self._lab("動かす軸を選ぶと、打つプログラムが出ます。", f"color:#5A6876; font-size:{self.fs(13)}px;")
            return
        try:
            self.progset = self.make(self._axis, self._reverse)
        except ValueError as e:
            self._lab(str(e), f"background:#FBE9E7; color:#B02A20; border:2px solid #D43A2F; border-radius:10px; padding:8px 12px; "
                              f"font-size:{self.fs(14)}px; font-weight:bold;")
            return
        if self._note:
            self._lab(NOTE_TYPING, f"color:#5A6876; font-size:{self.fs(13)}px;")
        for i, p in enumerate(self.progset.progs):
            self._lab(card_title(i, p), f"font-size:{self.fs(15)}px; font-weight:800; margin-top:6px;")
            body = "\n".join(f"<span style='color:#8A96A3'>{n:>2}</span>  " + S.html_line(ln) for n, ln in enumerate(p.all_lines, 1))
            tx = QtWidgets.QLabel(f"<div style=\"white-space:pre; {MONO}\">{body}</div>")
            tx.setTextFormat(QtCore.Qt.RichText)
            tx.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
            tx.setStyleSheet(f"font-size:{self.fs(15)}px; {CARD} padding:6px 12px;")
            self._body.addWidget(tx)
            cb = QtWidgets.QCheckBox("打った")
            cb.setStyleSheet(f"font-size:{self.fs(13)}px;")
            cb.toggled.connect(lambda _v=False: self.changed.emit())
            self._checks.append(cb)
            self._body.addWidget(cb)
        self._lab(counts_text(self.progset), f"color:#17212B; font-size:{self.fs(14)}px; font-weight:bold; margin-top:6px;")
        self._lab(NOTE_BLUE, f"color:#1F5FBF; font-size:{self.fs(13)}px; font-weight:bold;")
        self._lab(NOTE_TYPO, f"color:#5A6876; font-size:{self.fs(13)}px;")
        b = QtWidgets.QPushButton("A4 で印刷する")
        b.clicked.connect(self._print)
        self._body.addWidget(b, 0, QtCore.Qt.AlignLeft)

    def all_checked(self):
        return bool(self._checks) and all(cb.isChecked() for cb in self._checks)

    def _print(self):
        if self.progset is None:
            return
        err = print_dialog(self._owner, print_html(self.progset))
        if err:
            QtWidgets.QMessageBox.warning(self._owner, "印刷", err)


class CartoProgramDialog(QtWidgets.QDialog):
    """窓の「打つプログラムを見る」。同じ札を、窓に入れて出す。"""

    def __init__(self, make, *, axis="", reverse=False, parent=None):
        super().__init__(parent)
        self.setWindowTitle("機械に打つプログラム")
        self.resize(780, 600)
        lay = QtWidgets.QVBoxLayout(self)
        sc = QtWidgets.QScrollArea()
        sc.setWidgetResizable(True)
        holder = QtWidgets.QWidget()
        hl = QtWidgets.QVBoxLayout(holder)
        hl.setContentsMargins(8, 4, 8, 4)
        self.panel = CartoProgramPanel(make, hl, axis=axis, reverse=reverse)
        hl.addStretch(1)
        self.holder = holder
        sc.setWidget(holder)
        lay.addWidget(sc, 1)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        b = QtWidgets.QPushButton("閉じる")
        b.setObjectName("primary")
        b.clicked.connect(self.accept)
        row.addWidget(b)
        lay.addLayout(row)


# ====================================================================== W2 試し

TRIAL_FIRST = ("先に、試し用の1つめ（O{n1}）を動かします。テーブルが、ゆっくり {deg:g}°動いて、{dw:g} 秒止まり、元へ戻ります。")
TRIAL_SECOND = ("次は、試し用の2つめ（O{n2}）を呼び出して、起動ボタンを押してください。"
                "測定と同じ速さで、{ov:g}° 下がって、戻って、{dw:g} 秒止まります。")
TRIAL_WHY_ANGLE = "途中で止めた時に、この角度へ戻すためです。プログラムは全部「今の位置から」動きます。"
TRIAL_OK_FIRST = "軸は合っています。"
TRIAL_WRONG_AXIS = ("すぐ止めてください。軸の文字が違います。止めた後、動いた軸を手動で元の位置へ戻してください。"
                    "戻したら、「打つプログラムを見る」で軸を選び直して打ち直し、もう一回試します。")
TRIAL_NO_MOVE = ("メモリ運転になっているか・試し用を呼び出したか・送りのオーバーライド（送りの速さのつまみ）が 0% でないかを見てください。"
                 "アラームが出たら、番号と文を控えて、打ったプログラムを見直してください。")


class TrialDialog(QtWidgets.QDialog):
    """全速の前に、小さい動きで軸と向きを確かめる。通ったら accept()・書き写した角度は angle()。やめたら reject()。
    試しを飛ばすボタンは作らない（まわりに物が無いかを見るため。同じ機械の2台目からも載せ替えのたびに通す）。"""

    def __init__(self, progset, show_programs=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("全速の前の試し")
        self.progset = progset
        self.show_programs = show_programs
        self.step = 1
        nums = {p.number: p for p in progset.progs}
        tests = [p for p in progset.progs if p.role == "test"]
        self.n1, self.n2 = tests[0].number, tests[1].number
        self.axis_name = progset.axis
        lay = QtWidgets.QVBoxLayout(self)
        self.lbl_head = QtWidgets.QLabel()
        self.lbl_head.setWordWrap(True)
        self.lbl_head.setStyleSheet("background:#FFF3CF; color:#7A5200; border-radius:10px; padding:8px 12px; font-weight:bold;")
        lay.addWidget(self.lbl_head)
        why = QtWidgets.QLabel("何のため: 全速で回す前に、違う軸が動かないか・打った数字が合っているかを、小さい動きで確かめます。"
                               "違う軸が回るとケガをします。")
        why.setWordWrap(True)
        why.setStyleSheet("color:#5A6876;")
        lay.addWidget(why)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel(f"1. 機械の画面に出ている {self.axis_name}軸の今の角度を、書き写します。"))
        self.e_angle = QtWidgets.QLineEdit()
        self.e_angle.setObjectName("trialAngle")
        self.e_angle.setMaximumWidth(110)
        self.e_angle.textChanged.connect(self._sync)
        row.addWidget(self.e_angle)
        row.addWidget(QtWidgets.QLabel("°"))
        row.addStretch(1)
        lay.addLayout(row)
        w = QtWidgets.QLabel("　　何のため: " + TRIAL_WHY_ANGLE)
        w.setWordWrap(True)
        w.setStyleSheet("color:#5A6876;")
        lay.addWidget(w)
        self.lbl_steps = QtWidgets.QLabel()
        self.lbl_steps.setWordWrap(True)
        lay.addWidget(self.lbl_steps)
        self.lbl_result = QtWidgets.QLabel()
        self.lbl_result.setWordWrap(True)
        self.lbl_result.setObjectName("trialResult")
        lay.addWidget(self.lbl_result)
        q = QtWidgets.QLabel("どうなりましたか？")
        q.setStyleSheet("font-weight:bold;")
        lay.addWidget(q)
        brow = QtWidgets.QHBoxLayout()
        self.b_ok = QtWidgets.QPushButton()
        self.b_ok.setObjectName("primary")
        self.b_wrong = QtWidgets.QPushButton("別の軸が動いた")
        self.b_none = QtWidgets.QPushButton("動かなかった・アラームが出た")
        for b in (self.b_ok, self.b_wrong, self.b_none):
            brow.addWidget(b)
        lay.addLayout(brow)
        self.b_ok.clicked.connect(self._ok)
        self.b_wrong.clicked.connect(lambda: self._bad(TRIAL_WRONG_AXIS))
        self.b_none.clicked.connect(lambda: self._bad(TRIAL_NO_MOVE))
        frow = QtWidgets.QHBoxLayout()
        if show_programs is not None:
            b = QtWidgets.QPushButton("打つプログラムを見る…")
            b.clicked.connect(show_programs)
            frow.addWidget(b)
        frow.addStretch(1)
        self.b_quit = QtWidgets.QPushButton("やめる")
        self.b_quit.clicked.connect(self.reject)
        frow.addWidget(self.b_quit)
        lay.addLayout(frow)
        self._render()

    # 文
    def _ov(self):
        p = [p for p in self.progset.progs if p.number == self.n2][0]
        import re
        for ln in p.lines:
            m = re.match(r"G00[A-Z](-?[0-9.]+)$", ln)
            if m:
                return abs(float(m.group(1)))
        return 0.0

    def _dwell2(self):
        p = [p for p in self.progset.progs if p.number == self.n2][0]
        d = [ln for ln in p.lines if ln.startswith("G04")]
        return float(d[-1][4:]) if d else 0.0

    def _render(self):
        if self.step == 1:
            self.lbl_head.setText(TRIAL_FIRST.format(n1=self.n1, deg=S.TEST_DEG, dw=S.TEST_DWELL))
            self.lbl_steps.setText("2. テーブルのまわりに、人と物が無いことを見ます。\n"
                                   f"3. 試し用（O{self.n1}）を呼び出します。\n"
                                   "4. 手を非常停止の近くに置いて、起動ボタンを押します。")
            self.b_ok.setText("テーブルが少し動いて、元へ戻った ▶")
        else:
            self.lbl_head.setText(TRIAL_OK_FIRST + TRIAL_SECOND.format(n2=self.n2, ov=self._ov(), dw=self._dwell2()))
            self.lbl_steps.setText(f"3. 試し用（O{self.n2}）を呼び出します。\n4. 手を非常停止の近くに置いて、起動ボタンを押します。")
            self.b_ok.setText("動いて、元へ戻って、止まった ▶")
        self._sync()

    def _sync(self, *_):
        ok = self.angle() is not None
        for b in (self.b_ok, self.b_wrong, self.b_none):
            b.setEnabled(ok)                           # 角度の欄が空のままでは押せない

    def angle(self):
        t = self.e_angle.text().strip().replace("°", "")
        try:
            return float(t) if t else None
        except ValueError:
            return None

    def _ok(self):
        self.lbl_result.setText("")
        if self.step == 1:
            self.step = 2
            self._render()
            self.lbl_result.setStyleSheet("color:#1B7A3D; font-weight:bold;")
        else:
            self.accept()

    def _bad(self, text):
        if text is TRIAL_WRONG_AXIS:                    # 軸を直して打ち直すので、試しは1つめからやり直す
            self.step = 1
            self._render()
        self.lbl_result.setStyleSheet("color:#B02A20; font-weight:bold;")
        self.lbl_result.setText(text)


# ====================================================================== W3 失敗

FAIL_HINT = {"laser": "光を合わせ直してから、", "failed": "打ったプログラムと、軸の向きを見直してから、", "points": "打ったプログラムと、軸の向きを見直してから、",
             "not_started": "打ったプログラムと、軸の向きを見直してから、"}


class FailureDialog(QtWidgets.QDialog):
    """途中で失敗した時（機械は動き続けるので、アプリからは止められない）。結果は result_code: "retry" / "quit"。"""

    def __init__(self, *, failed_ja, detail, angle, saved_ja, retry_ja, retry_number, retry_kind="", repeated=False, axis="", parent=None):
        super().__init__(parent)
        self.setWindowTitle("測定が失敗しました")
        self.result_code = "quit"
        lay = QtWidgets.QVBoxLayout(self)
        head = QtWidgets.QLabel(("2回続けて " if repeated else "") + f"{failed_ja}の測定が失敗しました" + (f"（{detail}）" if detail else ""))
        head.setWordWrap(True)
        head.setObjectName("failHead")
        head.setStyleSheet("background:#FBE9E7; color:#B02A20; border:2px solid #D43A2F; border-radius:10px; padding:8px 12px; "
                           "font-weight:bold; font-size:15px;")
        lay.addWidget(head)
        ang = f"{angle:g}°" if angle is not None else "始める前に書き写した角度"
        txt = ("機械が動いている間は、アプリからは止められません。\n"
               "1. 動いていたら、機械のリセットを押して、止めてください。\n"
               f"2. 手動で、テーブルを始めた角度へ戻してください。機械の画面の {axis}軸が {ang} になる所です（始める前に書き写した角度）。\n"
               "　　何のため: 測り直しは、最初と同じ所から始めるためです。戻した後、アプリがリファレンスを取り直します。")
        self.lbl = QtWidgets.QLabel(txt)
        self.lbl.setWordWrap(True)
        lay.addWidget(self.lbl)
        saved = "・".join(saved_ja) if saved_ja else ""
        keep = f"{saved}は保存してあります。" if saved else ""
        again = QtWidgets.QLabel(f"{keep}測り直すのは、{retry_ja}です。1つずつ測ります。"
                                 f"打ち足す物はありません（{retry_ja}だけの O{retry_number} を使います）。\n"
                                 + FAIL_HINT.get(retry_kind, "") + ("原因を見てから、" if not FAIL_HINT.get(retry_kind) else "") + "押してください。")
        again.setWordWrap(True)
        lay.addWidget(again)
        row = QtWidgets.QHBoxLayout()
        self.b_retry = QtWidgets.QPushButton(("もう一度測り直す" if repeated else f"止めて、戻した。{retry_ja}から測り直す") + " ▶")
        self.b_retry.setObjectName("primary")
        self.b_quit = QtWidgets.QPushButton("今日はここでやめる（保存した分だけ取り込む）" if saved_ja else "今日はここでやめる")
        self.b_retry.clicked.connect(lambda: self._done("retry"))
        self.b_quit.clicked.connect(lambda: self._done("quit"))
        row.addWidget(self.b_retry)
        row.addWidget(self.b_quit)
        lay.addLayout(row)

    def _done(self, code):
        self.result_code = code
        self.accept()
