# -*- coding: utf-8 -*-
"""測定条件（種類別）の登録画面。1つの型式の、セミ・モーター／セミ・駆動装置／フル・スケール付きの
条件（回転・傾斜、分割・再現性）と、測る予定を、1画面でまとめて保存する。
保存先は専用の Excel（kind_conditions.FILE_NAME）。Excel に直接書いても同じファイルとして読める。"""
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from . import kind_conditions as K
from . import tool_look
from .settings import app_dir

SETTING_KEY = "kind_conditions_xlsx"
DEFAULT_PATH = "マスタ/" + K.FILE_NAME

# 画面に出す欄（型式・測定の種類は画面の外側で決める）
ROTARY_FIELDS = [c for c in K.ROTARY_COLUMNS if c not in ("型式", "測定の種類", K.VARIANT)]
TILT_FIELDS = [c for c in K.TILT_COLUMNS if c not in ("型式", "測定の種類", K.VARIANT)]
STANDARD = "標準"
ADD_NEW = "＋名前を付けて、特殊な条件を足す…"


def resolve_path(settings):
    p = Path(str((settings or {}).get(SETTING_KEY) or DEFAULT_PATH))
    return p if p.is_absolute() else app_dir() / p


def _wrap_name(name):
    """欄の名前の見出し用。長い名前は「…後」のあとで2行にする。"""
    if len(name) >= 8 and "後" in name:
        i = name.index("後") + 1
        return name[:i] + "\n" + name[i:]
    return name


def _split_at(fields):
    """左右の高さが近くなる分け目（長い名前は2行ぶん）。"""
    w = [2 if "\n" in _wrap_name(x) else 1 for x in fields]
    best, k = None, 1
    for i in range(1, len(fields)):
        d = abs(sum(w[:i]) - sum(w[i:]))
        if best is None or d < best:
            best, k = d, i
    return k


class _Grid(QtWidgets.QTableWidget):
    """行=欄、列=3つの種類。空欄のままの種類は保存しない。"""

    def __init__(self, fields):
        super().__init__(len(fields), len(K.KINDS))
        self.fields = fields
        self.setHorizontalHeaderLabels([k.replace("・", "\n").replace("スケール付き", "スケール\n付き") for k in K.KINDS])       # 見出しは2行（セミ／モーター）。種類の名前そのものは K.KINDS のまま
        f = self.font()
        if f.pointSizeF() >= 10:                         # 字が大きい時は、表の中だけ1つ小さくして、23行を高さに収める（見出しの太字は変えない）
            f.setPointSizeF(f.pointSizeF() - 1)
            self.setFont(f)
        self.setVerticalHeaderLabels([_wrap_name(x) for x in fields])      # 長い欄名は2行（クランプ後 / ドゥエル）。欄の名前そのものは fields のまま
        self.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.horizontalHeader().setDefaultAlignment(QtCore.Qt.AlignCenter)
        fh = self.fontMetrics().height()
        self.verticalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Fixed)
        for r, x in enumerate(fields):
            self.setRowHeight(r, fh * (2 if "\n" in _wrap_name(x) else 1) + 4)
        self.horizontalHeader().setFixedHeight(fh * 3 + 8)
        self.setMinimumHeight(60)
        self.setMinimumWidth(240)
        self.setWordWrap(False)
        self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)

    def clear_values(self):
        for r in range(self.rowCount()):
            for c in range(self.columnCount()):
                self.setItem(r, c, QtWidgets.QTableWidgetItem(""))

    def fill(self, table, model, tilt, variant=""):
        self.clear_values()
        # 型式は、全角・小文字・空白・ハイフンの種類が違っても同じ物として読む（2026-12-25。前は大文字小文字だけそろえていて、
        # 全角や空白まじりで打つと、登録があっても表が空のままだった）
        m = K.norm_model(model)
        rows = [r for r in (table.get("tilt" if tilt else "rotary") or []) if K.norm_model(r["型式"]) == m
                and r.get(K.VARIANT, "") == variant]
        for rec in rows:
            kind = rec.get("測定の種類", "")
            if kind not in K.KINDS:
                continue
            c = K.KINDS.index(kind)
            for r, f in enumerate(self.fields):
                self.item(r, c).setText(str(rec.get(f, "")))

    def by_kind(self, variant=""):
        out = {}
        for c, kind in enumerate(K.KINDS):
            out[kind] = {f: (self.item(r, c).text().strip() if self.item(r, c) else "") for r, f in enumerate(self.fields)}
            out[kind][K.VARIANT] = variant
        return out


class _SplitGrid(QtWidgets.QWidget):
    """欄が多い表を、左右2つに分けて全部見せる（高さに収める。2026-12-25 見た目）。_Grid と同じ使い方（fields・item・fill・clear_values・by_kind）。"""

    def __init__(self, fields):
        super().__init__()
        self.fields = fields
        k = _split_at(fields)
        self.halves = (_Grid(fields[:k]), _Grid(fields[k:]))
        self._k = k
        h = QtWidgets.QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        for g in self.halves:
            g.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
            g.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
            h.addWidget(g, 1)

    def item(self, r, c):
        return self.halves[0].item(r, c) if r < self._k else self.halves[1].item(r - self._k, c)

    def clear_values(self):
        for g in self.halves:
            g.clear_values()

    def fill(self, table, model, tilt, variant=""):
        for g in self.halves:
            g.fill(table, model, tilt, variant)

    def by_kind(self, variant=""):
        out = self.halves[0].by_kind(variant)
        b = self.halves[1].by_kind(variant)
        for kind in out:
            out[kind].update(b[kind])
        return out


LIST_HEADS = ["型式", "条件の名前", "回転/傾斜", "登録のある種類", "主な刻み"]
KIND_SHORT = {"セミ・モーター": "モーター", "セミ・駆動装置": "駆動装置", "フル・スケール付き": "フル"}      # 一覧の中の短い呼び名（セミ・モーター／セミ・駆動装置／フル・スケール付き）
LIST_PAD = 16


def _g(v):
    t = str(v if v is not None else "").strip()
    try:
        return f"{float(t):g}"
    except ValueError:
        return t


def _steps(rec, tilt):
    """一覧に出す「主な刻み」の短い文（表の値をそのまま。空の欄は出さない）。"""
    out = []
    if tilt:
        if _g(rec.get("開始角度")) or _g(rec.get("終了角度")):
            out.append(f"{_g(rec.get('開始角度'))}〜{_g(rec.get('終了角度'))}°")
        if _g(rec.get("刻み")):
            out.append(f"{_g(rec.get('刻み'))}°ごと")
    else:
        if _g(rec.get("ホイール刻み")):
            out.append(f"ホイール {_g(rec.get('ホイール刻み'))}°")
        elif _g(rec.get("歯数")):
            out.append(f"歯数 {_g(rec.get('歯数'))}")
    if _g(rec.get("ウォーム刻み")):
        out.append(f"ウォーム {_g(rec.get('ウォーム刻み'))}°")
    return "・".join(out)


def registered_rows(table):
    """登録済みの一覧（Qt なし）。型式・条件の名前・回転/傾斜ごとに1行。
    [{"model","key","variant","tilt","kinds":[…],"steps"}…]。型式の順に並べる。"""
    groups = {}
    for tilt, sheet in ((False, "rotary"), (True, "tilt")):
        for rec in (table or {}).get(sheet) or []:
            model = str(rec.get("型式") or "").strip()
            if not model:
                continue
            k = (K.norm_model(model), rec.get(K.VARIANT, "") or "", tilt)
            g = groups.get(k)
            if g is None:
                g = groups[k] = {"model": model, "key": k[0], "variant": k[1], "tilt": tilt, "kinds": [], "steps": ""}
            kind = rec.get("測定の種類", "")
            if kind and kind not in g["kinds"]:
                g["kinds"].append(kind)
            if not g["steps"]:
                g["steps"] = _steps(rec, tilt)
    out = sorted(groups.values(), key=lambda g: (g["key"], g["tilt"], g["variant"]))
    for g in out:
        g["kinds"] = [x for x in K.KINDS if x in g["kinds"]]
    return out


class KindConditionDialog(QtWidgets.QDialog):
    def __init__(self, parent=None, settings=None, model="", tilt=None):
        super().__init__(parent)
        self.settings = settings if settings is not None else {}
        self.setWindowTitle("測定条件を種類別に登録する")
        _note = "1つの型式の、種類ごとの条件と測る予定を、まとめて保存します。空欄の種類は保存しません。Excel に直接書いても使えます。"
        self._tl_head, _root = tool_look.skin(self, "測定条件を種類別に登録する", "型式ごとの条件と測る予定を、まとめて保存します")
        self._tl_head.lbl_hint.setToolTip(_note)
        lay = tool_look.body_box(_root, scroll=True)
        lay.setSpacing(8)
        _top = tool_look.Card()
        top = QtWidgets.QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(QtWidgets.QLabel("型式"))
        self.e_model = QtWidgets.QLineEdit(model)
        self.e_model.setMinimumWidth(200)
        self.e_model.editingFinished.connect(self.load_model)
        top.addWidget(self.e_model, 2)
        self.b_load = QtWidgets.QPushButton("登録済みを読み込む")
        self.b_load.clicked.connect(self._load_pressed)
        top.addWidget(self.b_load)
        top.addSpacing(16)
        # 登録済みの一覧と検索（2026-12-25 ゆうさん「登録してあるものを表とか検索とかで見れるとこないってことか」）。
        # 型式の欄に打つと絞られる・空なら全部。1行押すと下の表に読み込む。別の窓は出さない。
        self.lst = QtWidgets.QTableWidget(0, len(LIST_HEADS))
        self.lst.setHorizontalHeaderLabels(LIST_HEADS)
        self.lst.verticalHeader().setVisible(False)
        self.lst.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.lst.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.lst.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.lst.setWordWrap(False)
        self.lst.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)       # 4列を枠の幅に割り付ける（横の棒は出さない）
        self.lst.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOn)      # 縦の棒の出入りで、列の幅が変わらないように
        hh = self.lst.horizontalHeader()
        hh.setSectionResizeMode(QtWidgets.QHeaderView.Interactive)
        hh.setStretchLastSection(False)                 # 最後の列は _fit_last で決める（狭い窓では、切らずに横へ動かせるようにする）
        rh = self.lst.fontMetrics().height() + 8
        self.lst.verticalHeader().setDefaultSectionSize(rh)
        self.lst.setMinimumHeight(rh + hh.sizeHint().height() + 4)
        self.lst.setMaximumHeight(rh * 4 + hh.sizeHint().height() + 4)
        self.lst.cellClicked.connect(self._list_clicked)
        self._reg, self._reg_key, self._shown = [], None, []
        self.e_model.textEdited.connect(self._filter_list)
        # 同じ型式・同じ種類の特殊な条件（例: ブレーキ付き・客先指定）。空＝標準（2026-12-12 利用者「別で追加・状況で選ぶ」）
        top.addWidget(QtWidgets.QLabel("条件の名前"))
        self.cmb_variant = QtWidgets.QComboBox()
        self.cmb_variant.setToolTip("ふだんは「標準」です。同じ型式・同じ種類で、別の測り方（特殊な条件）を持つときは、名前を付けて足します。"
                                    "測るときに、測定の画面で名前を選ぶと、その条件が入ります。")
        self.cmb_variant.addItems([STANDARD, ADD_NEW])
        self.cmb_variant.setMinimumWidth(max(180, self.cmb_variant.fontMetrics().horizontalAdvance(ADD_NEW) + 50))
        self.cmb_variant.activated.connect(self._variant_chosen)
        top.addWidget(self.cmb_variant, 2)
        _top.body.addLayout(top)
        lay.addWidget(_top)
        self.tabs = QtWidgets.QTabWidget()
        self.g_rot, self.g_tilt = _SplitGrid(ROTARY_FIELDS), _SplitGrid(TILT_FIELDS)
        self.plan = {}
        self._plan_pages = QtWidgets.QStackedWidget()          # 測る予定は左の枠に（札の 回転／傾斜 と同じ向きを出す）
        for name, grid in (("回転", self.g_rot), ("傾斜", self.g_tilt)):
            self.tabs.addTab(grid, name)
            page = tool_look.plain(QtWidgets.QWidget())
            g = QtWidgets.QGridLayout(page)
            g.setContentsMargins(0, 0, 0, 0)
            g.setHorizontalSpacing(12)
            g.addWidget(QtWidgets.QLabel("フルクロで測るもの"), 0, 0)
            full = QtWidgets.QComboBox()
            full.addItems(K.PLAN_CHOICES)
            g.addWidget(full, 0, 1)
            g.addWidget(QtWidgets.QLabel("セミクロで測るもの"), 1, 0)
            semi = QtWidgets.QComboBox()
            semi.addItems(K.PLAN_CHOICES)
            g.addWidget(semi, 1, 1)
            g.addWidget(QtWidgets.QLabel("セミクロの種類"), 2, 0)
            sk = QtWidgets.QComboBox()
            sk.addItems(["", "セミ・モーター", "セミ・駆動装置"])
            g.addWidget(sk, 2, 1)
            g.setColumnStretch(2, 1)
            if name == "傾斜":
                g.addWidget(QtWidgets.QLabel("（傾斜の予定が空なら、回転と同じです）"), 3, 0, 1, 3)
            g.setRowStretch(4, 1)
            self._plan_pages.addWidget(page)
            self.plan[name] = {"フルで測る": full, "セミで測る": semi, "セミの種類": sk}
        self.cmb_full = self.plan["回転"]["フルで測る"]            # 以前の名前（回転の予定）
        self.cmb_semi = self.plan["回転"]["セミで測る"]
        self.cmb_semi_kind = self.plan["回転"]["セミの種類"]
        if tilt:                                                      # 傾斜を測ったあとに開いたときは、傾斜の札を先に見せる（2026-12-13）
            self.tabs.setCurrentIndex(1)
        self._plan_pages.setCurrentIndex(self.tabs.currentIndex())
        self._card_list = tool_look.Card("登録済み")
        self._card_list.body.addWidget(self.lst)
        self._card_plan = tool_look.Card("回転の測る予定")
        self._card_plan.body.addWidget(self._plan_pages)
        self.tabs.currentChanged.connect(self._tab_changed)
        self._tab_changed(self.tabs.currentIndex())
        left = QtWidgets.QVBoxLayout()
        left.setSpacing(8)
        left.addWidget(self._card_list)
        left.addWidget(self._card_plan)
        left.addStretch(1)
        self._card_kind = tool_look.Card("種類ごとの条件", "空欄の種類は保存しません")
        self._card_kind.body.setContentsMargins(6, 6, 6, 6)
        self._card_kind.body.addWidget(self.tabs, 1)
        from . import window_parts as _WP
        mid = QtWidgets.QHBoxLayout()
        mid.setSpacing(8)
        _lw = QtWidgets.QWidget()
        _lw.setLayout(left)
        _WP.plain(_lw)                                                      # 左の列の後ろに灰色の面を出さない
        _lw.setFixedWidth(440)                                                # 左の列は 440（絵の幅）
        mid.addWidget(_lw)
        mid.addWidget(self._card_kind, 1)
        lay.addLayout(mid, 1)
        self.lbl_msg = _WP.AutoHideLabel("")                      # 青い地の上に出す知らせ（空の間は場所を取らない）
        self.lbl_msg.setWordWrap(True)
        self.lbl_msg.setStyleSheet("color:#ffffff;background:transparent;")
        lay.addWidget(self.lbl_msg)
        foot = tool_look.Foot()
        self.b_save = QtWidgets.QPushButton("この型式をまとめて保存")
        self.b_save.setObjectName("now")
        self.b_save.clicked.connect(self.save)
        b_close = tool_look.make_close(QtWidgets.QPushButton("閉じる"))
        b_close.clicked.connect(self.accept)
        foot.right(b_close, self.b_save)
        _root.addWidget(foot)
        self.g_rot.clear_values()
        self.g_tilt.clear_values()
        if model:
            self.load_model()
        self._refresh_list()

        scr = QtWidgets.QApplication.primaryScreen()               # 開いたときの大きさ（左右2つに分けた表が全部見える広さ）
        g = scr.availableGeometry() if scr is not None else QtCore.QRect(0, 0, 1024, 768)
        self.resize(min(1240, g.width() - 20), min(632, g.height() - 40))      # 画面より高くしない（字12・1280×672 で下の保存・閉じるが画面の外に出た 2026-12-25）。高さは 632 以内

    def _tab_changed(self, i):
        self._plan_pages.setCurrentIndex(i)
        self._card_plan.lbl_title.setText("傾斜の測る予定" if i == 1 else "回転の測る予定")

    def path(self):
        return resolve_path(self.settings)

    def variant(self):
        t = self.cmb_variant.currentText()
        return "" if t in (STANDARD, ADD_NEW) else t

    def _fill_variants(self, table, model, keep=""):
        names = []
        for tilt in (False, True):
            for kind in K.KINDS:
                for v in K.variants_of(table, model, tilt, kind):
                    if v and v not in names:
                        names.append(v)
        if keep and keep not in names:
            names.append(keep)
        self.cmb_variant.blockSignals(True)
        self.cmb_variant.clear()
        self.cmb_variant.addItems([STANDARD] + sorted(names) + [ADD_NEW])
        self.cmb_variant.setCurrentIndex(max(0, self.cmb_variant.findText(keep)) if keep else 0)
        self.cmb_variant.blockSignals(False)

    def _variant_chosen(self, _i):
        if self.cmb_variant.currentText() == ADD_NEW:
            name, ok = QtWidgets.QInputDialog.getText(
                self, "特殊な条件を足す", "条件の名前（例: ブレーキ付き・客先指定 5°）:")
            name = name.strip() if ok else ""
            if not name or name in (STANDARD, ADD_NEW):
                self.cmb_variant.setCurrentIndex(0)
                return
            self._fill_variants(K.load(self.path()), self.e_model.text().strip(), keep=name)
            self.lbl_msg.setText(f"「{name}」の条件を入れて「この型式をまとめて保存」を押してください。標準の条件はそのまま残ります。")
        self._load_grids()

    # ----- 登録済みの一覧と検索 -----
    def _table(self):
        """種類別の表。ファイルが変わっていなければ、前に読んだ物を使う（約2,300行を打つたびに読み直さない）。"""
        p = self.path()
        try:
            st = p.stat()
            key = (str(p), st.st_mtime_ns, st.st_size)
        except OSError:
            key = (str(p), None, None)
        if key != self._reg_key or getattr(self, "_tbl", None) is None:
            self._tbl = K.load(p)
            self._reg = registered_rows(self._tbl)
            self._reg_key = key
            self._col_fit = False
        return self._tbl

    def _refresh_list(self):
        self._table()
        self._filter_list()

    def _filter_list(self, *_):
        """型式の欄の字で絞る（全角・小文字・空白・ハイフンの違いは無視。型式のどこに入っていても当たる）。空なら全部。"""
        self._table()
        q = K.norm_model(self.e_model.text())
        rows = [g for g in self._reg if q in g["key"]] if q else list(self._reg)
        self._shown = rows
        lst = self.lst
        lst.setUpdatesEnabled(False)
        lst.setRowCount(len(rows))
        for i, g in enumerate(rows):
            cells = (g["model"], g["variant"] or STANDARD, "傾斜" if g["tilt"] else "回転",
                     "／".join(KIND_SHORT[k] for k in g["kinds"]) or "（種類なし）", g["steps"])
            for c, t in enumerate(cells):
                it = lst.item(i, c)
                if it is None:
                    lst.setItem(i, c, QtWidgets.QTableWidgetItem(t))
                else:
                    it.setText(t)
        if rows and not self._col_fit:                                # 列の幅は、表を読んだ時に1回だけ決める（中身の一番長い字が入る幅）
            fm = lst.fontMetrics()
            hb = QtGui.QFont(lst.horizontalHeader().font())
            hb.setBold(True)
            hbm = QtGui.QFontMetrics(hb)
            for c in range(len(LIST_HEADS) - 1):
                texts = [LIST_HEADS[c]] + [(g["model"], g["variant"] or STANDARD, "回転/傾斜",
                                           "／".join(KIND_SHORT[k] for k in g["kinds"]))[c] for g in self._reg]
                lst.setColumnWidth(c, min((92, 92, 80, 160)[c], max(hbm.horizontalAdvance(LIST_HEADS[c]), max(fm.horizontalAdvance(t) for t in texts)) + LIST_PAD))      # 左の列は狭いので、長い名前は「…」で省く（行を押すと全部読み込む）
            self._last_need = max(hbm.horizontalAdvance(LIST_HEADS[-1]), max(fm.horizontalAdvance(g["steps"]) for g in self._reg)) + LIST_PAD
            self._col_fit = True
        self._fit_last()
        QtCore.QTimer.singleShot(0, self._fit_last)                   # 縦の棒が出たあとの幅で、もう一度
        lst.setUpdatesEnabled(True)
        lst.clearSelection()
        # 高さ: 探している間は4行ぶん。1つに決まったら（当たりが2行まで）その行ぶんだけにして、下の表を広く見せる
        rh, hd = lst.verticalHeader().defaultSectionSize(), lst.horizontalHeader().sizeHint().height()
        ex = 2     # 下の横の動かし棒ぶん（行が欠けない）
        lst.setMinimumHeight(rh + hd + 4 + ex)                              # 低い画面・大きい字では1行ぶんまで縮む（中は縦に動かせる）
        lst.setMaximumHeight(rh * max(1, min(4, len(rows))) + hd + 4 + ex)
        # 行数は見出しに出す（別の行を足すと、字 22pt で窓が低い画面に入らなかった）。当たりが無い時は、表の中に1行で知らせる
        total = len(self._reg)
        lst.clearSpans()
        self.list_note = ""
        if not rows:
            self.list_note = (f"登録済みはまだありません（{self.path().name}）。" if not total
                              else f"当たる型式はありません（登録済みは全部で {total} 行）。字を消すと全部が出ます。")
            lst.setRowCount(1)
            it = QtWidgets.QTableWidgetItem(self.list_note)
            it.setFlags(QtCore.Qt.NoItemFlags)
            lst.setItem(0, 0, it)
            for c in range(1, len(LIST_HEADS)):
                lst.setItem(0, c, QtWidgets.QTableWidgetItem(""))
            lst.setSpan(0, 0, 1, len(LIST_HEADS))
        head = "型式"                                                 # 件数は枠の題に出す（列を広げない）
        lst.horizontalHeaderItem(0).setText(head)
        self._card_list.lbl_title.setText(f"登録済み（{len(rows)}／{total} 行）" if q else f"登録済み（{total} 行）")
        hf = QtGui.QFont(lst.horizontalHeader().font())
        hf.setBold(True)
        lst.setColumnWidth(0, max(lst.columnWidth(0), QtGui.QFontMetrics(hf).horizontalAdvance(head) + LIST_PAD))
        lst.setToolTip("登録済みの一覧です。型式の欄に字を打つと絞れます（空なら全部）。行を押すと、下の表に読み込みます。")

    def _fit_last(self):
        """最後の列（主な刻み）: 残りの幅いっぱい。中身が入らない狭さなら、中身の幅にして横へ動かせるようにする（字を切らない）。"""
        lst, n = self.lst, len(LIST_HEADS) - 1
        rest = lst.viewport().width() - sum(lst.columnWidth(c) for c in range(n))
        lst.setColumnWidth(n, max(60, rest))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QtCore.QTimer.singleShot(0, self._fit_last)

    def _list_clicked(self, row, _col):
        if not (0 <= row < len(self._shown)):
            return
        g = self._shown[row]
        self.e_model.setText(g["model"])
        self._fill_variants(self._table(), g["model"], keep=g["variant"])
        self.load_model()
        self.tabs.setCurrentIndex(1 if g["tilt"] else 0)
        self._filter_list()
        for i, x in enumerate(self._shown):                          # 押した行を選んだままにする
            if x is g or (x["key"], x["variant"], x["tilt"]) == (g["key"], g["variant"], g["tilt"]):
                self.lst.selectRow(i)
                break

    def _load_pressed(self):
        """「登録済みを読み込む」。型式が空の時は黙らず、一覧に全部を出して、そこから選べると知らせる（前は何も起きなかった）。"""
        self.load_model()
        if not self.e_model.text().strip():
            self.lbl_msg.setText("型式が空です。上の「登録済み」の一覧の行を押すと読み込みます。型式を打つと一覧が絞られます。")
            self.lst.setFocus()

    def _load_grids(self):
        model = self.e_model.text().strip()
        self.g_rot.clear_values()
        self.g_tilt.clear_values()
        if not model:
            return
        t = K.load(self.path())
        self.g_rot.fill(t, model, False, self.variant())
        self.g_tilt.fill(t, model, True, self.variant())

    def load_model(self, *_):
        model = self.e_model.text().strip()
        self.g_rot.clear_values()
        self.g_tilt.clear_values()
        for cs in self.plan.values():
            for c in cs.values():
                c.setCurrentIndex(0)
        if not model:
            self._refresh_list()
            return
        t = self._table()
        self._fill_variants(t, model, keep=self.variant())
        self.g_rot.fill(t, model, False, self.variant())
        self.g_tilt.fill(t, model, True, self.variant())
        for name, tilt in (("回転", False), ("傾斜", True)):
            plan = K.find_plan(t, model, False) if not tilt else self._own_plan(t, model)
            if plan:
                for key, cmb in self.plan[name].items():
                    cmb.setCurrentIndex(max(cmb.findText(plan.get(key, "")), 0))
        probs = t.get("problems", [])
        msg = (f"この表の気になる箇所 {len(probs)} 件:\n" + "".join(f"・{x}\n" for x in probs)) if probs else ""
        m = K.norm_model(model)
        if not any(g["key"] == m for g in self._reg):                 # 登録が無い: 黙って空の表を出さない
            near, via = K.hit_rows(t, model, False)
            near = near or K.hit_rows(t, model, True)[0]
            msg = (f"「{model}」の登録はありません。" + (f"測る時は「{near[0]['型式']}」の登録が使われます。" if near else "")
                   + "上の一覧で近い型式を探せます。新しく入れて保存もできます。\n" + msg)
        self.lbl_msg.setText(msg.strip())

    def _own_plan(self, table, model):
        """傾斜タブに出すのは、傾斜の行そのもの（無ければ空。回転と同じ扱いは読むときだけ）。"""
        m = K.norm_model(model)
        for r in table.get("plan") or []:
            if K.norm_model(r["型式"]) == m and r.get("回転/傾斜") == "傾斜":
                return r
        return None

    def _confirm_delete(self, names):
        r = QtWidgets.QMessageBox.question(
            self, "行を消します", "画面で空にした種類の行を消します。\n\n" + "\n".join(names) + "\n\n消してよいですか？（元の表は「控え」フォルダに残ります）",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No)
        return r == QtWidgets.QMessageBox.Yes

    def save(self):
        model = self.e_model.text().strip()
        if not model:
            self.lbl_msg.setText("型式を入れてください。")
            return False
        plan = {name: {k: c.currentText() for k, c in cs.items()} for name, cs in self.plan.items()}
        try:
            v = self.variant()
            n = K.save_model(self.path(), model, self.g_rot.by_kind(v), self.g_tilt.by_kind(v), plan if not v else None,
                             confirm_delete=self._confirm_delete)
        except Exception as e:                       # 黙らない: 理由を画面に出す
            self.lbl_msg.setText(f"保存できませんでした: {e}")
            return False
        self._refresh_list()
        self.lbl_msg.setText(f"{model}" + (f"（{self.variant()}）" if self.variant() else "") +
                             f" を保存しました（{n}行）。保存先: {self.path()}（直前の内容は「控え」に残しています）")
        return True
