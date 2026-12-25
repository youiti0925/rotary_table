"""測る前の点検の札（測定の画面の右の列。まだ結果が無く、測ってもいないときだけ出る）。読むだけ。"""
from __future__ import annotations

import threading
import time
from pathlib import Path

from PySide6 import QtCore, QtWidgets
from . import thread_relay

from . import growth as GR
from . import precheck as PC

COLOR = {"ok": "#15803d", "todo": "#b91c1c", "note": "#334155"}


class PrePanel(QtWidgets.QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("prePanel")
        self.setStyleSheet("QFrame#prePanel { background:white; border:1px solid #c8d0db; border-radius:8px; }"
                           "QFrame#prePanel QLabel { background:transparent; }")
        self.v = QtWidgets.QVBoxLayout(self)
        self.v.setContentsMargins(10, 8, 10, 8)
        self.v.setSpacing(4)
        cap = QtWidgets.QLabel("測る前の点検")
        cap.setStyleSheet("color:#64748b;")
        self.v.addWidget(cap)
        self.lbl_head = QtWidgets.QLabel("")
        self.lbl_head.setWordWrap(True)
        self.lbl_head.setMinimumWidth(10)
        f = self.lbl_head.font()
        f.setBold(True)
        self.lbl_head.setFont(f)
        self.v.addWidget(self.lbl_head)
        self.lbl_rows = QtWidgets.QLabel("")
        self.lbl_rows.setWordWrap(True)
        self.lbl_rows.setMinimumWidth(10)
        self.lbl_rows.setTextFormat(QtCore.Qt.RichText)
        self.v.addWidget(self.lbl_rows)
        self._key = None

    def show_rows(self, rows):
        key = tuple((r["level"], r["text"]) for r in rows)
        if key == self._key:
            return
        self._key = key
        head, todo = PC.summary(rows)
        from . import main_big
        if main_big.is_big():                 # 字が大きいとき: 見出しは無くし、やることだけを短く出す（ほかの行は吹き出しに）
            self.setToolTip("\n".join(PC.MARK[r["level"]] + " " + str(r["text"]) for r in rows))
            todos = [r for r in rows if r["level"] == "todo"]
            self.lbl_head.setVisible(False)
            self.lbl_rows.setText("".join(
                f'<p style="margin:0 0 3px 0; color:{COLOR["todo"]};"><b>{PC.MARK["todo"]}</b> '
                f'{str(main_big.short_check(r["text"])).replace("&", "&amp;").replace("<", "&lt;")}</p>' for r in todos)
                or f'<p style="margin:0; color:{COLOR["ok"]};"><b>✓</b> 用意できています</p>')
            return
        self.lbl_head.setVisible(True)
        self.setToolTip("")
        self.lbl_head.setText(head)
        self.lbl_head.setStyleSheet(f"color:{COLOR['todo'] if todo else COLOR['ok']};")
        esc = lambda t: str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")   # noqa: E731
        self.lbl_rows.setText("".join(
            f'<p style="margin:0 0 5px 0; color:{COLOR[r["level"]]};"><b>{PC.MARK[r["level"]]}</b> {esc(r["text"])}</p>'
            for r in rows))


class PreWatch(QtCore.QObject):
    """測定の画面の状態を読んで、点検の札を出し入れする。"""

    _saved_ready = QtCore.Signal(object, object)

    def __init__(self, win, search=None, threaded=True):
        super().__init__(win)
        thread_relay.make_safe(self, "_saved_ready")      # 裏のスレッドからの emit を、窓が消える途中でも落ちない形にする
        self.win = win
        self.search = search
        self.threaded = threaded
        self.panel = PrePanel()
        self.panel.hide()
        col = getattr(win, "right_col", None)
        if col is not None and col.layout() is not None:
            col.layout().insertWidget(0, self.panel)
        self._saved_key = None
        self._saved = (None, "")
        self._files = None
        self._files_at = 0
        self._saved_ready.connect(self._on_saved)

    def state(self):
        from . import live_guide as LG, live_guide_ui, result_guide as RG, result_guide_ui
        w = self.win
        g = w._flow_inputs()
        model = w.e_model.text().strip()
        self._tick_n = getattr(self, "_tick_n", 0) + 1
        if self._files is None or self._tick_n - self._files_at >= 15:      # 記録のファイルは 15 秒ごとに読み直す
            self._files_at = self._tick_n
            try:
                self._files = (RG.load_fixes(result_guide_ui.fix_path(w.settings)),
                               LG.load_times(live_guide_ui.time_path(w.settings)))
            except Exception:
                self._files = ([], [])
        fixes, times = self._files
        self._want_saved(model, w.e_machine.text().strip())
        missing = list(w.missing_required_fields())
        try:      # 末尾がまだ決まっていないとき（欄が黄色く点滅し、取込開始で聞かれる）は、点検でも「用意できた」と言わない
            if getattr(w, "b_suffix_form", None) is not None and w.b_suffix_form in w.needs_input():
                missing.append("機番の末尾（無ければ「末尾なし」）")
        except Exception:
            pass
        return dict(nd_ok=bool(g.get("nd_ok")), nd_dummy=bool(g.get("nd_dummy")),
                    missing=missing, model=model,
                    has_conditions=(bool(model) and not g.get("model_unknown") and self._has_conditions(model)),
                    same_saved=self._saved[0], last_saved_date=self._saved[1],
                    fix_rows=GR.rows_for_model(fixes, model), time_rows=times, mode=g.get("mode", ""))

    def _has_conditions(self, model):
        w = self.win
        regs = [k for k in (getattr(w, "_kind_registered", None) or []) if k]
        try:
            if regs and not w.chosen_kind() and (getattr(w, "_reg_snap", None) is None or w._pick_pending()):
                return "choose"                                  # 種類ごとの登録はあるが、まだ種類を選んでいない
        except Exception:
            pass
        try:
            if regs and w.chosen_kind() and w.chosen_kind() not in regs:
                return "list"                                    # 選んだ種類の登録は無い→今までの値（会社の一覧）で入っている
        except Exception:
            pass
        try:
            if getattr(w, "_reg_snap", None) is not None and w._reg_diffs():
                return "changed"                                 # 登録から手で変えてある（「登録から入りました」と言わない）
        except Exception:
            pass
        if getattr(w, "_reg_snap", None) is not None:          # 登録（種類別・今までの登録・会社の一覧）の値が入った
            try:
                if w._reg_diffs():
                    return "changed"                             # 手で変えた→「登録から入りました」とは言わない
                blank = list(getattr(w, "_reg_blank", None) or [])
                if blank:
                    return "partial:" + "・".join(blank)         # 登録に空欄の所は、初めの値で入っている
            except Exception:
                pass
            return True
        if getattr(w, "master_cond", None) is not None:
            return True
        try:
            from . import kind_conditions as K
            t = getattr(w, "kind_table", None)
            if t and (K.hit_rows(t, model, False)[0] or K.hit_rows(t, model, True)[0]):
                return True
        except Exception:
            pass
        m = getattr(w, "masters", None) or {}
        return any((m.get(k) or {}).get(model.upper()) for k in ("user_rotary", "user_tilt", "user_rotary_repeat",
                                                                 "user_tilt_repeat"))

    def _want_saved(self, model, machine):
        """同じ型式・機番の保存した結果があるかを、ファイル検索で調べる。
        2026-12-21 会社PCで通しの入力中にアプリが落ちた（Windows fatal exception: access violation。画面のタイマー poll_serial の最中に、
        別の糸で search_inspection が走っていた）。型式・機番を1文字打つたびに糸を起こして共有フォルダを歩いていたので、
        ①検索は同時に1本だけ ②入力が1秒止まってから ③存在の確認も糸の中 にした。"""
        key = (model.upper(), machine.upper())
        if key != getattr(self, "_want_key", None):
            self._want_key = key
            self._want_args = (model, machine)
            self._want_time = time.monotonic()
            self._saved = (None, "")
        self._pump()

    def _pump(self):
        key = getattr(self, "_want_key", None)
        from .settings import background_search_on
        if key is None or key == self._saved_key or getattr(self, "_busy", False) or not background_search_on(self.win.settings):
            return
        if self.threaded and time.monotonic() - self._want_time < 1.0:       # 入力の途中は調べない（次の tick で、また見る）
            return
        model, machine = self._want_args
        self._saved_key = key
        self._saved = (None, "")
        if not model or not machine:
            return
        root = str(self.win.settings.get("bs_save_root") or "").strip()
        if not root:
            return

        def work():
            from . import report, result_guide as RG
            from .result_guide_ui import _same_model
            res = (None, "")
            try:
                if Path(root).exists():
                    recs = (self.search or report.search_inspection)(root, model, "", 400)
                    hit = [r for r in recs if _same_model(r.get("型式"), model) and RG._same_machine(r.get("機番"), machine)]
                    res = (len(hit), str(hit[0].get("日付") or "") if hit else "")
            except Exception:
                res = (None, "")
            self._saved_ready.emit(key, res)

        self._busy = True
        if self.threaded:
            threading.Thread(target=work, daemon=True).start()
        else:
            work()

    def _on_saved(self, key, res):
        self._busy = False
        if key == self._saved_key:
            self._saved = res
        self._pump()                  # 調べている間に型式・機番が変わっていたら、最新のものを調べ直す

    def tick(self):
        w = self.win
        try:
            idle = getattr(w, "seq", None) is None and not w.has_view_data()
        except Exception:
            idle = False
        if not idle:
            self.panel.hide()
            return
        self.panel.show_rows(PC.checks(**self.state()))
        self.panel.show()
