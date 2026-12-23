# -*- coding: utf-8 -*-
"""はじめてモード「機械につながない」道の頁（2026-12-14 ゆうさん「しないときは、画面にパラメータデータ出して手打ち、
プログラムは画面に出してそれを手打ち、ただサブプロ使う前提」。設計 /mnt/project-files/設計/接続する・しないで流れを分ける_設計_20261214.md 5・6章）。

MachineInPanel に足す頁（mixin）。中身を決める所は manual_enter（Qt なし）。ここは並べるだけで、機械には何も書かない。
  mparams … パラメータを画面で見て、手で打つ（製品データの値。機械の今の値は読んでいない）
  mprog   … プログラム（本体＋サブ）を画面で見て、手で打つ
"""
from __future__ import annotations

import html
import re

from PySide6 import QtCore, QtGui, QtWidgets

from . import drive_program_tables as DPT, drive_programs as DP, easy_art, manual_enter as ME

MONO = "font-family:Consolas,'MS Gothic',monospace;"
CARD = "background:#F4F7FA; border:1px solid #C9D3DD; border-radius:8px;"
NOTE_OTHER = ("ファナックの書き方です。制御装置が違うときは、その制御装置の書き方に直してください。")


def _wrap_radio(rb, width):
    """丸ボタンの文字は自動で折り返さないので、幅を超える所（「・」「／」の後ろ）で改行を入れる。"""
    rb.ensurePolished()
    fm, lines, line = rb.fontMetrics(), [], ""
    for part in re.split(r"(?<=[・／])", rb.text()):
        if line and fm.horizontalAdvance(line + part) > width:
            lines.append(line)
            line = "　　　　" + part
        else:
            line += part
    rb.setText("\n".join(lines + [line]))

class ManualPagesMixin:
    # ---------------------------------------------------------------- 入口・設定
    def _manual_products(self):
        """打つ値のある製品 [(製品, 行)]。2軸で測る方を選んでいれば、その方だけ（_how_kinds）。"""
        out = []
        for p in self._how_kinds():
            rows = ME.param_rows(p.get("values"), temp_motor=bool(self.temp_on))
            if p.get("values") and rows:
                out.append((p, rows))
        return out

    def _manual_start(self):
        """「そのほか」: 機械に書かない。製品の値があれば、画面に出して手で打つ頁へ。無ければプログラムの頁へ。"""
        self._manual_mode = True
        self._mp_from = "mparams" if self._manual_products() else "how"
        self._go("mparams" if self._manual_products() else "mprog")

    def _manual_off(self):
        self._manual_mode = False

    def _prog_settings(self):
        """送る・見せるプログラムを作る設定。手で打つ道は、分割もサブにして、人が選んだ完了信号を使う。"""
        s = dict(self.settings, **(getattr(self, "_prog_custom", None) or {}))
        if getattr(self, "_manual_mode", False):
            s = ME.manual_settings(s, mcode=getattr(self, "_mp_mcode", "") or "")
        return s

    def _mp_print(self, html_text):
        try:
            from PySide6.QtPrintSupport import QPrintDialog, QPrinter
            pr = QPrinter(QPrinter.HighResolution)
            dlg = QPrintDialog(pr, self)
            if dlg.exec() != QtWidgets.QDialog.Accepted:
                return
            doc = QtGui.QTextDocument()
            doc.setHtml(html_text)
            doc.print_(pr)
        except Exception as e:
            self._msg(f"印刷できませんでした: {e}", "color:#B02A20; font-weight:bold;")

    # ---------------------------------------------------------------- パラメータを手で打つ頁
    def _page_mparams(self):
        self._set_bands([])
        prods = self._manual_products()
        self._btn("パラメータは、もう機械に入っている（打たない）▶", self._mp_skip_marks, "fallback")      # モーター付きで来た製品・客先の制御装置は、もう入っている。打ち直させない
        self.lbl_title.setText("パラメータを画面で見て、手で打ってください")
        self.lbl_text.setText("機械には何も書きません（LAN でつながないため）。下の表の値を、機械の操作盤の「パラメータ」画面で1行ずつ打ちます。"
                              "機械の今の値は読んでいません。")
        self.art.set_svg(easy_art.params_manual())
        self._lab("打つ前に、機械で: 非常停止を押す → 操作モードのつまみを MDI に合わせる → パラメータの書込みを「可」にします。",
                  f"background:#FFF3CF; color:#7A5200; border-radius:10px; padding:8px 12px; font-size:{self._fs(14)}px; font-weight:bold;")
        self._lab("ファナックの手順です。制御装置が違うときは、その制御装置の手順・パラメータ番号に読み替えてください。「＊」の桁は、今のままにします。"
                  "分割はバックラッシ補正を 0 にして測る決まりなので、下の「0 にする物」も打ちます。",
                  f"color:#5A6876; font-size:{self._fs(12)}px;")
        self._mp_checks, self._mp_orig_edits = [], {}
        order = 0
        html_parts = []
        for p, rows in prods:
            if len(prods) > 1:
                self._lab(f"{p.get('kind') or ''}の製品 {p.get('name') or ''}", f"font-size:{self._fs(16)}px; font-weight:800;")
            last = None
            grid = None
            has_axis = any(r["label"] for r in rows)
            for r in rows:
                if r["group"] != last:
                    last = r["group"]
                    self._lab(ME.GROUP_TITLE[last], f"font-size:{self._fs(15)}px; font-weight:800; color:#17212B; margin-top:6px;")
                    box = QtWidgets.QWidget()
                    grid = QtWidgets.QGridLayout(box)
                    grid.setContentsMargins(0, 0, 0, 0)
                    grid.setHorizontalSpacing(10)
                    grid.setVerticalSpacing(3)
                    for c, h in enumerate(("番号", "軸" if has_axis else "", "打つ値", "意味", "")):
                        lb = QtWidgets.QLabel(h)
                        lb.setStyleSheet(f"color:#5A6876; font-size:{self._fs(12)}px; font-weight:700;")
                        grid.addWidget(lb, 0, c)
                    grid.setColumnStretch(3, 1)
                    self.extra.addWidget(box)
                    gr = 1
                    html_parts.append(f"<h3>{html.escape(ME.GROUP_TITLE[last])}</h3>")
                no_txt = f"N{r['no']:05d}"
                items = [no_txt, r["label"] or "", (r["bits"] or r["value"]), r["word"]]
                for c, t in enumerate(items):
                    lb = QtWidgets.QLabel(str(t))
                    lb.setWordWrap(c == 3)
                    st = f"font-size:{self._fs(15)}px;"
                    if c in (0, 2):
                        st += MONO + "font-weight:800;"
                    if c == 3:
                        st = f"color:#5A6876; font-size:{self._fs(12)}px;"
                    lb.setStyleSheet(st)
                    grid.addWidget(lb, gr, c)
                if r["group"] == "zero":                           # 今の値を書き写す欄（打ち直しのとき見る）
                    ed = QtWidgets.QLineEdit(self._mp_orig.get(r["no"], "") if hasattr(self, "_mp_orig") else "")
                    ed.setPlaceholderText("今の値")
                    ed.setMaximumWidth(110)
                    ed.setObjectName("fld")
                    ed.editingFinished.connect(lambda n=r["no"], e=ed: self._mp_orig_set(n, e.text()))
                    self._mp_orig_edits[r["no"]] = ed
                    grid.addWidget(ed, gr, 4)
                elif r["group"] != "range":
                    cb = QtWidgets.QCheckBox("打った")
                    cb.setStyleSheet(f"font-size:{self._fs(13)}px;")
                    cb.toggled.connect(lambda _v=False: self._mp_refresh())
                    self._mp_checks.append(cb)
                    grid.addWidget(cb, gr, 4)
                html_parts.append(f"<p><b>{no_txt}</b> {html.escape(r['label'])} 　<b>{html.escape(r['bits'] or r['value'])}</b> 　"
                                  f"<small>{html.escape(r['word'])}</small></p>")
                gr += 1
                order += 1
        total = sum(len(rows) for _p, rows in prods)
        self._lab(ME.param_summary([r for _p, rows in prods for r in rows]) + "。"
                  "打ち終えて PW0000（電源を入れ直す）のアラームが出たら、電源を入れ直してください。",
                  f"color:#5A6876; font-size:{self._fs(13)}px;")
        self._mp_html = "<h2>機械に打つパラメータ</h2>" + "".join(html_parts)
        self._btn("A4 で印刷する", lambda: self._mp_print(self._mp_html), "back")
        self.b_main.setText("全部打ちました ▶")
        self._mp_refresh()

    def _mp_orig_set(self, no, text):
        if not hasattr(self, "_mp_orig"):
            self._mp_orig = {}
        self._mp_orig[int(no)] = str(text).strip()

    def _mp_refresh(self):
        """印が全部付くまで「次」は押せない。付けずに進むときは、下の小さい「印を付けずに進む」。"""
        if self.page != "mparams":
            return
        self.b_main.setEnabled(all(cb.isChecked() for cb in getattr(self, "_mp_checks", [])) and not self._busy)

    def _mp_skip_marks(self):
        from . import easy_machine_pages as MP
        self._go(MP.after("mparams"))

    # ---------------------------------------------------------------- プログラムを手で打つ頁
    # ---------------------------------------------------------------- 駆動装置: エリア → 入っているプログラムを選ぶ
    def _drive_rows(self):
        return DP.load(DP.path(self.settings), builtin=True)

    def _page_dprog(self):
        self._set_bands([])
        self.art.set_svg(easy_art.prog_manual())
        self.lbl_title.setText("駆動装置のプログラムを選びます")
        self.lbl_text.setText("駆動装置の制御装置には、測定プログラムが入っています。エリアを選んで、そのエリアのプログラムを選びます。"
                              "機械には何も送りません。")
        rows = self._drive_rows()
        area = getattr(self, "_dp_area", "")
        row = QtWidgets.QHBoxLayout()
        for a in DP.AREAS:
            b = QtWidgets.QPushButton(("✓ " if a == area else "　") + a)
            b.setCheckable(True)
            b.setChecked(a == area)
            b.setMinimumHeight(44)
            b.setStyleSheet(f"font-size:{self._fs(16)}px; font-weight:bold;")
            b.clicked.connect(lambda _c=False, aa=a: self._dp_pick_area(aa))
            row.addWidget(b)
        self.extra.addLayout(row)
        ok = False
        if not area:
            self._lab("まず、エリアを選んでください。", f"color:#5A6876; font-size:{self._fs(14)}px;")
        else:
            progs = DP.programs_for(rows, area)
            if not progs:
                self._lab(f"{area}のプログラムは、まだ登録がありません。番号と中身が分かったら、下の［表を編集］で入れてください。"
                          "今は、機械の操作盤で、そのエリアのプログラムを呼び出してください。",
                          f"background:#FFF3CF; color:#7A5200; border-radius:10px; padding:8px 12px; font-size:{self._fs(14)}px; font-weight:bold;")
                ok = True
            else:
                self._lab(f"{area}のプログラム（1つ選びます）", f"font-size:{self._fs(15)}px; font-weight:800; margin-top:6px;")
                self._dp_group = QtWidgets.QButtonGroup(self)
                cur = getattr(self, "_dp_program", 0)
                teeth_all = sorted({T for T in (DPT.teeth_of(r["cond"]) for r in progs) if T})
                tsel = getattr(self, "_dp_teeth", 0)
                if tsel not in teeth_all:
                    tsel = 0
                if len(teeth_all) > 1:                       # 歯数で絞る（写真の表のとおり。ホイールの歯数は銘板・TPCワークNo.表で分かる）
                    trow = QtWidgets.QHBoxLayout()
                    tl = QtWidgets.QLabel("ホイール歯数で絞る")
                    tl.setStyleSheet(f"font-size:{self._fs(15)}px;")
                    trow.addWidget(tl)
                    cb = QtWidgets.QComboBox()
                    cb.setObjectName("dp_teeth")
                    cb.setStyleSheet(f"font-size:{self._fs(15)}px;")
                    cb.addItem("全部", 0)
                    for t_ in teeth_all:
                        cb.addItem(str(t_), t_)
                    cb.setCurrentIndex(cb.findData(tsel))
                    cb.currentIndexChanged.connect(lambda _i, c=cb: self._dp_pick_teeth(c.currentData()))
                    trow.addWidget(cb)
                    trow.addStretch(1)
                    self.extra.addLayout(trow)
                    self.cmb_dp_teeth = cb
                if tsel:
                    progs = [r for r in progs if DPT.teeth_of(r["cond"]) == tsel]
                for r in progs:
                    rb = QtWidgets.QRadioButton(f"O{r['number']:04d}　{r['cond']}")
                    rb.setStyleSheet(f"font-size:{self._fs(15)}px;")
                    _wrap_radio(rb, self.right_scroll.viewport().width() - 110)   # 型式の並びが長い行は折り返す（右端が切れていた）
                    rb.setChecked(r["number"] == cur)
                    rb.toggled.connect(lambda on, n=r["number"]: on and self._dp_pick_prog(n))
                    self._dp_group.addButton(rb)
                    self.extra.addWidget(rb)
                ok = bool(cur) and any(r["number"] == cur for r in progs)
                if ok:
                    self._lab(f"機械で O{cur:04d} を呼び出してください（番号を選んで頭出し）。", f"color:#17212B; font-size:{self._fs(14)}px; font-weight:bold;")
        self._btn("表を編集…（エリア・プログラム番号・測定条件）", self._dp_edit, "back")
        self._btn("もう機械に入っている（選ばない）", lambda: self.env["skip_machine"](), "fallback")
        self.b_main.setText("測る準備へ進む ▶")
        self.b_main.setEnabled(ok and not self._busy)

    def _dp_pick_area(self, a):
        self._dp_area, self._dp_program, self._dp_teeth = a, 0, 0
        self._render()

    def _dp_pick_teeth(self, t):
        if getattr(self, "_dp_teeth", 0) != (t or 0):
            self._dp_teeth = t or 0
            self._render()

    def _dp_pick_prog(self, n):
        if getattr(self, "_dp_program", 0) != n:
            self._dp_program = n
            self._render()

    def _dp_edit(self):
        """エリア・番号・測定条件の表を編集する窓を開く（編集画面と同じ窓。直せるのは管理者だけ）。"""
        from .drive_programs_ui import DriveProgramsDialog
        dlg = DriveProgramsDialog(self.settings, None, "", self)
        self._dp_dialog = dlg
        dlg.exec()
        self._render()

    def _carto_manual(self):
        """レニショー（CARTO）で測るとき: 打つのは CARTO 用のサブありプログラム（ファナックの書き方。完了信号 M80 は使わない）。"""
        fn = self.env.get("meter_fn") if isinstance(self.env, dict) else None
        return bool(fn and fn() == "carto" and self.env.get("carto_subs"))

    def _page_mprog_carto(self):
        from . import carto_offline_ui as U
        self._set_bands([])
        try:
            _no = f"O{self.env['carto_subs']('A', False).main}"      # 打つ本体の番号を絵にも出す（O0100 は ND287 用）
        except Exception:
            _no = "O7920"
        self.art.set_svg(easy_art.prog_manual(_no))
        self.lbl_title.setText("プログラムを画面で見て、手で打ってください")
        self.lbl_text.setText("機械には何も送りません。サブプログラム（呼ばれる側）から先に、機械のプログラム編集で1本ずつ打ちます。"
                              "先に無いと、動かした時にアラームになります。書き方はファナックと同じです。")
        axis = ""
        fn = self.env.get("carto_axis_fn")
        if fn:
            axis = str(fn() or "").strip().upper()[:1]
        axis = str(getattr(self, "_prog_axis", "") or axis)[:1]
        self._mp_checks = []
        self._mp_carto = U.CartoProgramPanel(self.env["carto_subs"], self.extra, axis=axis, reverse=bool(self.settings.get("carto_offline_reverse")), fs=self._fs, note=False)
        self._mp_carto.changed.connect(self._mp_prog_refresh)
        self._lab("このあと測る前に、「試し用」で、ゆっくり 2° だけ動かして、軸の文字と向きを確かめます。",
                  f"color:#5A6876; font-size:{self._fs(13)}px;")
        self.b_main.setText("全部打ちました ▶")
        self._btn("もう機械に入っている（打たない）", lambda: self.env["skip_machine"](), "fallback")
        self._mp_prog_refresh()

    def _page_mprog(self):
        self._mp_carto = None
        if self._carto_manual():
            return self._page_mprog_carto()
        self._set_bands([])
        self.art.set_svg(easy_art.prog_manual())
        self.lbl_title.setText("プログラムを画面で見て、手で打ってください")
        self.lbl_text.setText("機械には何も送りません。サブプログラム（呼ばれる側）から先に、機械の「プログラム編集」で1本ずつ打ちます。")
        self._lab(NOTE_OTHER, f"background:#FFF3CF; color:#7A5200; border-radius:10px; padding:6px 12px; font-size:{self._fs(13)}px; font-weight:bold;")
        # 1. 聞く物: 動かす軸・完了信号
        names = self._prog_axis_names()
        cur = str(getattr(self, "_prog_axis", "") or "")
        self._lab("動かす軸（テーブルをつないだ軸の文字）。違う軸が回るとケガをします。", f"font-size:{self._fs(14)}px; font-weight:bold;")
        row = QtWidgets.QHBoxLayout()
        self._mp_axis_btns = {}
        for a in names:
            b = QtWidgets.QPushButton(f"{a}軸")
            b.setCheckable(True)
            b.setChecked(a == cur)
            b.setMinimumSize(70, 38)
            b.setStyleSheet(f"font-size:{self._fs(15)}px; font-weight:bold;")
            b.clicked.connect(lambda _c=False, aa=a: self._mp_pick_axis(aa))
            row.addWidget(b)
            self._mp_axis_btns[a] = b
        row.addStretch(1)
        self.extra.addLayout(row)
        mrow = QtWidgets.QHBoxLayout()
        lb = QtWidgets.QLabel("完了信号の M コード（カウンターへ送る信号）")
        lb.setStyleSheet(f"font-size:{self._fs(14)}px; font-weight:bold;")
        mrow.addWidget(lb)
        self._mp_mcode_edit = QtWidgets.QLineEdit(getattr(self, "_mp_mcode", "") or str(self.settings.get("fanuc_mcode", "M80")))
        self._mp_mcode_edit.setMaximumWidth(90)
        self._mp_mcode_edit.setObjectName("fld")
        self._mp_mcode_edit.editingFinished.connect(self._mp_mcode_changed)
        mrow.addWidget(self._mp_mcode_edit)
        mrow.addStretch(1)
        self.extra.addLayout(mrow)
        if not cur:
            self._lab("動かす軸を選ぶと、打つプログラムが出ます。", f"color:#5A6876; font-size:{self._fs(13)}px;")
            self.b_main.setText("全部打ちました ▶")
            self.b_main.setEnabled(False)
            self._mp_buttons(None)
            return
        if getattr(self, "_mp_key", None) != (cur, getattr(self, "_mp_mcode", ""), self._prog_tilt_now()) or self.prog_plan is None:
            self._mp_key = (cur, getattr(self, "_mp_mcode", ""), self._prog_tilt_now())
            self._prog_make_plan()
        plan = self.prog_plan or {}
        if plan.get("problems"):
            for t in plan["problems"]:
                self._lab(t, "background:#FBE9E7; color:#B02A20; border:2px solid #D43A2F; border-radius:10px; padding:8px 12px;"
                             f" font-size:{self._fs(14)}px; font-weight:bold;")
            self.b_main.setText("全部打ちました ▶")
            self.b_main.setEnabled(False)
            self._mp_buttons(None)
            return
        cards = ME.program_cards(plan)
        self._mp_checks = []
        html_parts = []
        for c in cards:
            title = f"O{c['number']:04d}　" + (c["label"].split("：", 1)[-1].split("（")[0] if c["label"] else ("本体" if c["role"] == "main" else "サブ"))
            self._lab(title + ("（先に打つ）" if c["role"] == "sub" else "（最後に打つ）"),
                      f"font-size:{self._fs(15)}px; font-weight:800; margin-top:8px;")
            body = "\n".join(f"{i:>3}  {l}" for i, l in enumerate(c["lines"], 1))
            tx = QtWidgets.QLabel(body)
            tx.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
            tx.setStyleSheet(MONO + f"font-size:{self._fs(15)}px; {CARD} padding:6px 12px;")
            self.extra.addWidget(tx)
            cb = QtWidgets.QCheckBox("打った")
            cb.setStyleSheet(f"font-size:{self._fs(13)}px;")
            cb.toggled.connect(lambda _v=False: self._mp_prog_refresh())
            self._mp_checks.append(cb)
            self.extra.addWidget(cb)
            html_parts.append(f"<h3>{html.escape(title)}</h3><pre>{html.escape(chr(10).join(c['lines']))}</pre>")
        mcode = getattr(self, "_mp_mcode", "") or str(self.settings.get("fanuc_mcode", "M80"))
        n, lines, pts = ME.program_totals(cards, mcode.upper())
        self._lab(f"打つプログラムは全部で {n} 本・{lines} 行です。測る点は全部で {pts} 点です（完了信号 {mcode.upper()} の数）。"
                  "行の終わりは EOB キーです（画面の「；」）。測りはじめて点の数が合わないときは、アプリが知らせます。",
                  f"color:#5A6876; font-size:{self._fs(13)}px;")
        self._mp_html = "<h2>機械に打つ測定プログラム</h2>" + "".join(html_parts)
        self.b_main.setText("全部打ちました ▶")
        self._mp_buttons(cards)
        self._mp_prog_refresh()

    def _mp_buttons(self, cards):
        if cards:
            self._btn("A4 で印刷する", lambda: self._mp_print(getattr(self, "_mp_html", "")), "back")
        self._btn("もう機械に入っている（打たない）", lambda: self.env["skip_machine"](), "fallback")

    def _mp_prog_refresh(self):
        if self.page != "mprog":
            return
        panel = getattr(self, "_mp_carto", None)
        if panel is not None:
            if panel.axis():
                self._prog_axis = panel.axis()
            self.b_main.setEnabled(panel.all_checked() and not self._busy)
            return
        cbs = getattr(self, "_mp_checks", [])
        self.b_main.setEnabled(bool(cbs) and all(cb.isChecked() for cb in cbs) and not self._busy)

    def _mp_pick_axis(self, letter):
        self._prog_axis = str(letter or "").upper()[:1]
        self._prog_choice = None
        self._prog_reset()
        self.prog_plan = None
        self._render()

    def _mp_mcode_changed(self):
        t = self._mp_mcode_edit.text().strip().upper()
        if ME.mcode_ok(t):
            if t != getattr(self, "_mp_mcode", ""):
                self._mp_mcode = t
                self.prog_plan = None
                self._render()
        else:
            self._msg("完了信号は M のあとに数字（例 M80）で入れてください", "color:#B02A20; font-weight:bold;")
