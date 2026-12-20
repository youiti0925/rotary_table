# -*- coding: utf-8 -*-
"""はじめてモードを編集できる画面（流れ図を見る・文／なぜ／ひとこと／写真を直す・下書き・出す・履歴）。2026-12-15 設計 §6。

見るのは誰でも。直すのは管理者のパスワード＋名前を入れた人だけ（easy_steps_store.check_admin）。
流れ図は easy_routes が本物の決め方を回して作る（人が線を引かない）。同じ番号の箱はどの道でも同じ1つの手順を開く
＝1か所直せば、分かれた先の全部に効く。
段1: 直した文はここで下書き・「みんなに出す」まで。本番のはじめてモードの画面に出すのは段2（easy_mode._render）。
"""
from __future__ import annotations

import datetime
import shutil
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from . import easy_dest as D
from . import easy_flow as F
from . import easy_routes as R
from . import easy_step_numbers as N
from . import easy_steps_store as S

PHOTO_DIR = "はじめて写真"
LONG_SIDE = 1600
MIN_PT = 10                                       # 字の下限（11-26 に結果を読む窓で決めた）
ROUTE_NAMES = {k: v[0] for k, v in R.ROUTES.items()}
FLOW_NAMES = (("measure", "測る"), ("program", "プログラムだけ入れる"), ("results", "結果を見る"), ("alarm", "アラーム"),
              ("cond", "測り方を登録"), ("cards", "ことばのカード"))

QSS = """
QDialog#editor { background:#EEF1F4; font-size:%dpt; }
QLabel#h1 { font-size:14pt; font-weight:bold; color:#17212B; }
QLabel#muted { color:#5A6876; }
QLabel#warn { color:#B02A20; font-weight:bold; }
QLabel#ok { color:#16864C; font-weight:bold; }
QPushButton#box { text-align:left; background:#FFFFFF; border:1px solid #C9D1D9; border-radius:6px; padding:3px 8px; }
QPushButton#box:hover { border-color:#1560D4; }
QPushButton#box[picked="true"] { border:2px solid #1560D4; background:#EAF1FD; }
QPushButton#box[branch="true"] { background:#FFFBEF; }
QPushButton#chap { background:#FFFFFF; border:1px solid #C9D1D9; border-radius:6px; padding:3px 10px; }
QPushButton#chap[picked="true"] { background:#1560D4; color:#FFFFFF; border-color:#1560D4; }
QPushButton#primary { background:#1560D4; color:#FFFFFF; font-weight:bold; border-radius:8px; padding:6px 14px; border:0; }
QPushButton#primary:disabled { background:#A9BFE6; }
QPushButton#plain { background:#FFFFFF; border:1px solid #9AA6B2; border-radius:8px; padding:6px 12px; }
QPushButton#plain:disabled { color:#A0A8B0; }
QFrame#panel { background:#FFFFFF; border:1px solid #D5DBE1; border-radius:10px; }
""" % MIN_PT


def _now():
    return datetime.datetime.now().strftime("%Y-%m-%dT%H:%M")


def _ago(stamp):
    return str(stamp).replace("T", " ")[5:16] if stamp else ""


def add_photo(src, dest_dir, number, pc, now=None):
    """写真を足す。長い辺を 1600 に縮め・向きを直して、新しい名前（番号_日時_PC.jpg）で保存する。**同じ名前で上書きしない**。
    返り値: 保存したファイル名。"""
    rd = QtGui.QImageReader(str(src))
    rd.setAutoTransform(True)
    img = rd.read()
    if img.isNull():
        raise ValueError("写真を読めませんでした: %s" % src)
    if max(img.width(), img.height()) > LONG_SIDE:
        img = img.scaled(LONG_SIDE, LONG_SIDE, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.datetime.now()).strftime("%Y%m%d-%H%M%S")
    base = "%03d_%s_%s" % (number, stamp, "".join(c for c in str(pc) if c.isalnum() or c in "-_") or "PC")
    name, k = base + ".jpg", 1
    while (dest_dir / name).exists():
        name = "%s_%d.jpg" % (base, k)
        k += 1
    if not img.save(str(dest_dir / name), "JPG", 88):
        raise ValueError("写真を保存できませんでした")
    return name


class MarkCanvas(QtWidgets.QLabel):
    """写真の上に、丸（押して引っぱる）・矢印（始めから終わりまで引く）・番号（押す）を置く。位置は 0〜1 の割合で持つ。"""

    def __init__(self, image, marks, parent=None):
        super().__init__(parent)
        self.src = image
        self.marks = list(marks)
        self.tool = "o"
        self.drag = None
        self.setCursor(QtCore.Qt.CrossCursor)
        self.setFixedSize(image.size())
        self._paint()

    def _paint(self, extra=None):
        from . import easy_photo_marks
        img = self.src.copy()
        easy_photo_marks.draw(img, self.marks + ([extra] if extra else []))
        self.setPixmap(QtGui.QPixmap.fromImage(img))

    def _pos(self, e):
        p = e.position()
        return min(1.0, max(0.0, p.x() / self.width())), min(1.0, max(0.0, p.y() / self.height()))

    def _build(self, a, b):
        base = max(self.width(), self.height())
        if self.tool == "o":
            r = ((a[0] - b[0]) ** 2 * self.width() ** 2 + (a[1] - b[1]) ** 2 * self.height() ** 2) ** 0.5 / base
            return {"t": "o", "x": a[0], "y": a[1], "r": max(0.02, r)}
        if self.tool == "a":
            return {"t": "a", "x": a[0], "y": a[1], "x2": b[0], "y2": b[1]}
        return {"t": "n", "n": 1 + sum(1 for m in self.marks if m["t"] == "n"), "x": a[0], "y": a[1]}

    def mousePressEvent(self, e):
        self.drag = self._pos(e)
        if self.tool == "n":
            self.marks.append(self._build(self.drag, self.drag))
            self.drag = None
            self._paint()

    def mouseMoveEvent(self, e):
        if self.drag and self.tool in ("o", "a"):
            self._paint(self._build(self.drag, self._pos(e)))

    def mouseReleaseEvent(self, e):
        if self.drag and self.tool in ("o", "a"):
            b = self._pos(e)
            if abs(b[0] - self.drag[0]) + abs(b[1] - self.drag[1]) > 0.01 or self.tool == "o":
                self.marks.append(self._build(self.drag, b if self.tool == "a" or abs(b[0] - self.drag[0]) > 0.005 else (self.drag[0] + 0.06, self.drag[1])))
            self.drag = None
            self._paint()

    def undo(self):
        if self.marks:
            self.marks.pop()
            self._paint()

    def clear_all(self):
        self.marks = []
        self._paint()


class MarkDialog(QtWidgets.QDialog):
    """写真に印をつける（丸・矢印・番号）。写真そのものは変えない。"""

    def __init__(self, photo_path, marks_text, parent=None):
        super().__init__(parent)
        self.setWindowTitle("写真に印をつける")
        img = QtGui.QImage(str(photo_path))
        if img.width() > 760 or img.height() > 440:
            img = img.scaled(760, 440, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
        lay = QtWidgets.QVBoxLayout(self)
        bar = QtWidgets.QHBoxLayout()
        self.canvas = MarkCanvas(img, S.parse_marks(marks_text))
        grp = QtWidgets.QButtonGroup(self)
        for key, name in (("o", "丸（押して引っぱる）"), ("a", "矢印（始めから終わりまで引く）"), ("n", "番号（押す）")):
            r = QtWidgets.QRadioButton(name)
            r.setChecked(key == "o")
            r.toggled.connect(lambda on, k=key: on and setattr(self.canvas, "tool", k))
            grp.addButton(r)
            bar.addWidget(r)
        bar.addStretch(1)
        b1 = QtWidgets.QPushButton("ひとつ消す")
        b1.clicked.connect(self.canvas.undo)
        b2 = QtWidgets.QPushButton("全部消す")
        b2.clicked.connect(self.canvas.clear_all)
        bar.addWidget(b1)
        bar.addWidget(b2)
        lay.addLayout(bar)
        lay.addWidget(self.canvas, 0, QtCore.Qt.AlignCenter)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.button(QtWidgets.QDialogButtonBox.Ok).setText("この印にする")
        bb.button(QtWidgets.QDialogButtonBox.Cancel).setText("やめる")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def marks_text(self):
        return S.format_marks(self.canvas.marks)


class PreviewDialog(QtWidgets.QDialog):
    """この文で見る（はじめてモードの手順の見え方に近い形。機械にはつながない）。"""

    def __init__(self, v, number, photo_dir, parent=None):
        super().__init__(parent)
        self.setWindowTitle("この文で見る（%s）" % N.format_no(number) if number else "この文で見る")
        self.setMinimumWidth(720)
        lay = QtWidgets.QVBoxLayout(self)
        t = QtWidgets.QLabel(v["title"])
        t.setStyleSheet("font-size:26px; font-weight:900; color:#17212B;")
        t.setWordWrap(True)
        lay.addWidget(t)
        for ln in v["lines"] + v["extra"]:
            lb = QtWidgets.QLabel(ln)
            lb.setWordWrap(True)
            lb.setStyleSheet("font-size:17px; color:#17212B;")
            lay.addWidget(lb)
        from . import easy_photo_marks
        pmarks = list(v.get("photo_marks") or []) + [[]] * 3
        for i, (name, cap) in enumerate(v["photos"]):
            p = QtGui.QPixmap(str(easy_photo_marks.marked_path(Path(photo_dir) / name, pmarks[i])))
            if p.isNull():
                lay.addWidget(QtWidgets.QLabel("（写真 %s が見つかりません）" % name))
                continue
            im = QtWidgets.QLabel()
            im.setPixmap(p.scaledToWidth(560, QtCore.Qt.SmoothTransformation))
            lay.addWidget(im)
            if cap:
                lay.addWidget(QtWidgets.QLabel(cap))
        why = QtWidgets.QLabel("なぜ: " + v["why"])
        why.setWordWrap(True)
        why.setStyleSheet("font-size:13px; color:#3D4A57; background:#F1F5FA; border-left:4px solid #1560D4; padding:7px 10px;")
        lay.addWidget(why)
        b = QtWidgets.QPushButton("とじる")
        b.clicked.connect(self.accept)
        lay.addWidget(b)


class AddStepDialog(QtWidgets.QDialog):
    """現場で手順を足す。足せるのは「やりました」を押して進む手順と、「見るだけ」の手順だけ（機械を読んで進む手順は足せない）。"""

    def __init__(self, place, anchor_title, parent=None):
        super().__init__(parent)
        self.setWindowTitle("手順を足す")
        self.setMinimumWidth(560)
        lay = QtWidgets.QFormLayout(self)
        lay.addRow(QtWidgets.QLabel("入れる場所: %s（%s）" % (place, anchor_title)))
        self.kind = QtWidgets.QComboBox()
        self.kind.addItems(list(F.ADDED_KINDS))
        self.t1, self.t2 = QtWidgets.QComboBox(), QtWidgets.QComboBox()
        for c in (self.t1, self.t2):
            c.addItem("（なし）")
            c.addItems(list(F.ADDED_TAGS))
        self.title = QtWidgets.QLineEdit()
        self.lines = QtWidgets.QPlainTextEdit()
        self.lines.setFixedHeight(80)
        self.why = QtWidgets.QPlainTextEdit()
        self.why.setFixedHeight(60)
        self.why.setPlaceholderText("何のためにやるのか（空では足せません）")
        lay.addRow("種類", self.kind)
        lay.addRow("出す条件（2つまで）", self.t1)
        lay.addRow("", self.t2)
        lay.addRow("題", self.title)
        lay.addRow("文（1行が1つ）", self.lines)
        lay.addRow("なぜ", self.why)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.button(QtWidgets.QDialogButtonBox.Ok).setText("足す")
        bb.button(QtWidgets.QDialogButtonBox.Cancel).setText("やめる")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addRow(bb)

    def fields(self):
        f = {"題": self.title.text().strip(), "なぜ": self.why.toPlainText().strip(), "足した手順の種類": self.kind.currentText(),
             "出す条件": ",".join(c.currentText() for c in (self.t1, self.t2) if c.currentIndex() > 0) or "いつも"}
        for i, ln in enumerate([x.strip() for x in self.lines.toPlainText().splitlines() if x.strip()][:S.NLINES], 1):
            f["文%d" % i] = ln
        return f


class PhotoPickDialog(QtWidgets.QDialog):
    """ある写真（はじめて写真フォルダ・アプリに入れてある作業標準の写真）から選ぶ。使っている手順の番号を出す。"""

    def __init__(self, photo_dir, users, parent=None, limit=3):
        super().__init__(parent)
        self.setWindowTitle("ある写真から選ぶ")
        self.resize(760, 520)
        lay = QtWidgets.QVBoxLayout(self)
        lb = QtWidgets.QLabel("使いたい写真を選びます（%d枚まで）。写真のファイルは複製されず、同じ写真を別の手順でも使えます。" % limit)
        lb.setWordWrap(True)
        lay.addWidget(lb)
        self.lw = QtWidgets.QListWidget()
        self.lw.setViewMode(QtWidgets.QListView.IconMode)
        self.lw.setIconSize(QtCore.QSize(150, 110))
        self.lw.setResizeMode(QtWidgets.QListView.Adjust)
        self.lw.setSelectionMode(QtWidgets.QAbstractItemView.MultiSelection)
        self.lw.setGridSize(QtCore.QSize(190, 170))
        self.lw.setWordWrap(True)
        names = []
        try:
            names += sorted(p.name for p in Path(photo_dir).glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
        except OSError:
            pass
        for nm in S.builtin_photos():
            if nm not in names:
                names.append(nm)
        for nm in names:
            f = S.photo_file(photo_dir, nm)
            used = users.get(nm) or []
            it = QtWidgets.QListWidgetItem(QtGui.QIcon(QtGui.QPixmap(str(f)).scaled(150, 110, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation))
                                           if f else QtGui.QIcon(), "%s\n使っている手順: %s" % (nm, "・".join("No.%03d" % n for n in used) if used else "まだ無し"))
            it.setData(QtCore.Qt.UserRole, nm)
            self.lw.addItem(it)
        lay.addWidget(self.lw, 1)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def names(self):
        return [i.data(QtCore.Qt.UserRole) for i in self.lw.selectedItems()]


class EditDialog(QtWidgets.QDialog):
    def __init__(self, settings=None, app_dir=None, parent=None, start_step=None, practice=False):
        super().__init__(parent)
        from . import shared_sync
        self.setObjectName("editor")
        self.setStyleSheet(QSS)
        self.setWindowTitle("はじめてモードの手順を見る・直す")
        self.settings = settings if settings is not None else {}
        if app_dir is None:
            from .settings import app_dir as _ad
            app_dir = _ad()
        self.app_dir = Path(app_dir)
        self.pc = shared_sync.pc_name()
        self.shared_file = S.master_path(self.settings, self.app_dir)
        self.draft_file = S.draft_path(self.settings, self.app_dir)
        self.hist_file = S.history_path(self.settings, self.app_dir)
        self.photo_dir = self.app_dir / PHOTO_DIR
        self.practice = practice
        self.who = ""                                   # 管理者として入った人の名前（空なら見るだけ）
        self.flow = "measure"
        self.routes = ["connect", "manual"]
        self.tilt = False
        self.kind_opt = ""
        self.chapter = None
        self.cur = start_step or "start1"
        self.pending = {}                               # 手順の名前 → 画面で直している最中の行（まだ下書きに入れていない）
        self._loading = False
        self._pmarks = []
        self.shared = S.load(self.shared_file)
        self.drafts = S.load(self.draft_file)
        self.req_file = S.requests_path(self.settings, self.app_dir)
        self.reqs = S.open_requests(self.req_file)
        self._sync_added()
        self._build()
        self._refresh_flow()
        self._open(self.cur)
        self.resize(1240, 600)

    # ------------------------------------------------------------------ 部品
    def _build(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(6)
        top = QtWidgets.QHBoxLayout()
        h = QtWidgets.QLabel("手順を見る・直す")
        h.setObjectName("h1")
        top.addWidget(h)
        top.addWidget(QtWidgets.QLabel("流れ"))
        self.cmb_flow = QtWidgets.QComboBox()
        for k, n in FLOW_NAMES:
            self.cmb_flow.addItem(n, k)
        self.cmb_flow.currentIndexChanged.connect(self._flow_changed)
        top.addWidget(self.cmb_flow)
        top.addStretch(1)
        top_r = QtWidgets.QHBoxLayout()                     # 字が大きいときも 1366/1024 幅に入るよう、道・型式・さがす・管理者は別の段に置く
        top_r.addWidget(QtWidgets.QLabel("道"))
        self.chk_routes = {}
        for k, n in ROUTE_NAMES.items():
            c = QtWidgets.QCheckBox(n)
            c.setChecked(k in self.routes)
            c.toggled.connect(self._routes_changed)
            self.chk_routes[k] = c
            top_r.addWidget(c)
        self.cmb_kind = QtWidgets.QComboBox()
        self.cmb_kind.addItem("回転（横置き）", "")
        self.cmb_kind.addItem("傾斜", "tilt")
        self.cmb_kind.addItem("回転（縦置き）", "vertical")
        self.cmb_kind.currentIndexChanged.connect(self._routes_changed)
        top_r.addWidget(self.cmb_kind)
        self.chk_full = QtWidgets.QCheckBox("フルクロで見る")        # 出し先の「検出器」の札: 流れ図を、フルクロ（スケール付き）のときの形で見る
        self.chk_full.toggled.connect(lambda *_: self._refresh_flow())
        top2 = QtWidgets.QHBoxLayout()
        self.ed_view_model = QtWidgets.QLineEdit()           # 流れ図を、この型式のときの形で見る（出し先に型式を使ったとき）
        self.ed_view_model.setPlaceholderText("型式で見る")
        self.ed_view_model.setFixedWidth(110)
        self.ed_view_model.textChanged.connect(lambda *_: self._refresh_flow())
        top_r.addWidget(self.ed_view_model)
        top_r.addStretch(1)
        top2.addStretch(1)
        self.ed_find = QtWidgets.QLineEdit()
        self.ed_find.setPlaceholderText("番号か言葉でさがす")
        self.ed_find.setFixedWidth(170)
        self.ed_find.returnPressed.connect(self._find)
        top2.addWidget(self.ed_find)
        self.b_admin = QtWidgets.QPushButton("直す（管理者）")
        self.b_admin.setObjectName("plain")
        self.b_admin.clicked.connect(self._admin)
        top2.addWidget(self.b_admin)
        self.b_drive = QtWidgets.QPushButton("駆動装置の表…")
        self.b_drive.setObjectName("plain")
        self.b_drive.clicked.connect(self._drive_table)
        self.b_req = QtWidgets.QPushButton("ここを直してほしい…")
        self.b_req.setObjectName("plain")
        self.b_req.setToolTip("開いている手順について、直してほしい所を一言書いて管理者に伝えます（誰でも書けます）")
        self.b_req.clicked.connect(self._request)
        self.b_req_done = QtWidgets.QPushButton("頼みを済にする")
        self.b_req_done.setObjectName("plain")
        self.b_req_done.clicked.connect(self._request_done)
        root.addLayout(top)
        root.addLayout(top_r)
        root.addLayout(top2)
        tools = QtWidgets.QHBoxLayout()                  # 手順ごとの道具。章のボタンと同じ段に置くと大きい字で窓から出る
        tools.addWidget(self.chk_full)
        for b in (self.b_drive, self.b_req, self.b_req_done):
            tools.addWidget(b)
        tools.addStretch(1)
        root.addLayout(tools)
        self.chap_row = QtWidgets.QHBoxLayout()
        chapw = QtWidgets.QHBoxLayout()                     # 章のボタン（左）と、手順ごとの道具（右）。上の段が長くならないよう2段目に置く
        chapw.addLayout(self.chap_row, 1)
        root.addLayout(chapw)

        mid = QtWidgets.QHBoxLayout()
        root.addLayout(mid, 1)
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        self.scroll.setMinimumWidth(440)
        mid.addWidget(self.scroll, 5)
        self.panel_scroll = QtWidgets.QScrollArea()        # 右の欄は縦に長いので、窓が低いときは中だけ動く
        self.panel_scroll.setWidgetResizable(True)
        self.panel_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.panel_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.panel_scroll.setWidget(self._build_panel())
        mid.addWidget(self.panel_scroll, 4)

    def _build_panel(self):
        fr = QtWidgets.QFrame()
        fr.setObjectName("panel")
        lay = QtWidgets.QVBoxLayout(fr)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(4)
        self.lb_head = QtWidgets.QLabel()
        self.lb_head.setObjectName("h1")
        self.lb_head.setWordWrap(True)
        lay.addWidget(self.lb_head)
        self.lb_routes = QtWidgets.QLabel()
        self.lb_routes.setObjectName("muted")
        self.lb_routes.setWordWrap(True)
        lay.addWidget(self.lb_routes)
        self.lb_stale = QtWidgets.QLabel("アプリの元の文が新しくなりました。下の「元の文にもどす」で見比べて選んでください。")
        self.lb_stale.setObjectName("warn")
        self.lb_stale.setWordWrap(True)
        lay.addWidget(self.lb_stale)
        form = QtWidgets.QFormLayout()
        form.setLabelAlignment(QtCore.Qt.AlignTop)
        self.ed_title = QtWidgets.QLineEdit()
        self.ed_lines = QtWidgets.QPlainTextEdit()
        self.ed_lines.setPlaceholderText("1行が1つの文（6行まで）")
        self.ed_lines.setFixedHeight(104)
        self.ed_extra = QtWidgets.QPlainTextEdit()
        self.ed_extra.setPlaceholderText("元の文の下に足す行（2行まで）")
        self.ed_extra.setFixedHeight(48)
        self.ed_why = QtWidgets.QPlainTextEdit()
        self.ed_why.setFixedHeight(68)
        form.addRow("題", self.ed_title)
        form.addRow("文", self.ed_lines)
        form.addRow("ひとこと", self.ed_extra)
        form.addRow("なぜ", self.ed_why)
        lay.addLayout(form)
        ph = QtWidgets.QHBoxLayout()
        self.lw_photos = QtWidgets.QListWidget()
        self.lw_photos.setFixedHeight(54)
        self.lw_photos.setToolTip("写真のファイル名（| のあとは写真の下に出す説明）。上から順に出ます")
        ph.addWidget(self.lw_photos, 1)
        col = QtWidgets.QVBoxLayout()
        self.b_photo = QtWidgets.QPushButton("写真を足す…")
        self.b_photo.setObjectName("plain")
        self.b_photo.clicked.connect(self._add_photo)
        self.b_photo_del = QtWidgets.QPushButton("写真を外す")
        self.b_photo_del.setObjectName("plain")
        self.b_photo_del.clicked.connect(self._del_photo)
        self.b_pick = QtWidgets.QPushButton("ある写真から選ぶ…")
        self.b_pick.setObjectName("plain")
        self.b_pick.clicked.connect(self._pick_photo)
        self.b_mark = QtWidgets.QPushButton("印をつける…")
        self.b_mark.setObjectName("plain")
        self.b_mark.clicked.connect(self._mark_photo)
        col.addWidget(self.b_photo)
        col.addWidget(self.b_pick)
        col.addWidget(self.b_mark)
        col.addWidget(self.b_photo_del)
        ph.addLayout(col)
        lay.addWidget(QtWidgets.QLabel("写真（3枚まで）"))
        lay.addLayout(ph)
        self.grp_added = QtWidgets.QWidget()               # 現場で足した手順だけ（種類・出す条件・休み）
        ga = QtWidgets.QGridLayout(self.grp_added)
        ga.setContentsMargins(0, 0, 0, 0)
        self.lb_place = QtWidgets.QLabel()
        self.lb_place.setObjectName("muted")
        self.cmb_akind = QtWidgets.QComboBox()
        self.cmb_akind.addItems(list(F.ADDED_KINDS))
        self.cmb_tag1, self.cmb_tag2 = QtWidgets.QComboBox(), QtWidgets.QComboBox()
        for c in (self.cmb_tag1, self.cmb_tag2):
            c.addItem("（なし）")
            c.addItems(list(F.ADDED_TAGS))
        self.chk_rest = QtWidgets.QCheckBox("休み（出さない）")
        ga.addWidget(self.lb_place, 0, 0, 1, 3)
        ga.addWidget(QtWidgets.QLabel("種類"), 1, 0)
        ga.addWidget(self.cmb_akind, 1, 1, 1, 2)
        # 出す条件は下の「出し先」の枠で選ぶ（ここの2つの選びは使わない。画面から外す）
        for w in (self.cmb_tag1, self.cmb_tag2):
            w.hide()
        ga.addWidget(self.chk_rest, 3, 0, 1, 3)
        for w in (self.cmb_akind, self.cmb_tag1, self.cmb_tag2):
            w.currentIndexChanged.connect(self._edited)
        self.chk_rest.toggled.connect(self._edited)
        lay.addWidget(self.grp_added)
        self.grp_var = QtWidgets.QWidget()                  # 型式別の版（同じ手順の文・写真を、特定の型式のときだけ入れ替える）
        gv = QtWidgets.QHBoxLayout(self.grp_var)
        gv.setContentsMargins(0, 0, 0, 0)
        gv.addWidget(QtWidgets.QLabel("型式別の版"))
        self.cmb_var = QtWidgets.QComboBox()
        self.cmb_var.currentIndexChanged.connect(self._var_picked)
        gv.addWidget(self.cmb_var, 1)
        self.lb_vmodels = QtWidgets.QLabel("出す型式")
        self.ed_vmodels = QtWidgets.QLineEdit()
        self.ed_vmodels.setPlaceholderText("例: RTV-231, TWA-160")
        self.ed_vmodels.textEdited.connect(self._edited)
        gv.addWidget(self.lb_vmodels)
        gv.addWidget(self.ed_vmodels, 1)
        lay.addWidget(self.grp_var)
        self.grp_dest = QtWidgets.QGroupBox("出し先（チェックしたときに出ます。何もチェックしない仲間は「どれでも」）")
        gd = QtWidgets.QGridLayout(self.grp_dest)
        gd.setContentsMargins(6, 4, 6, 4)
        gd.setVerticalSpacing(2)
        self.chk_dest = {}
        for r, (fname, labels) in enumerate(D.FACETS):
            gd.addWidget(QtWidgets.QLabel(fname), r, 0)
            hb = QtWidgets.QHBoxLayout()
            hb.setSpacing(26)                              # 項目の間を空ける（四角が前の文字に詰まって、どの文字の四角か読めなかった）
            for lab, _fn in labels:
                c = QtWidgets.QCheckBox(lab)
                c.toggled.connect(self._dest_edited)
                self.chk_dest[(fname, lab)] = c
                hb.addWidget(c)
            hb.addStretch(1)
            gd.addLayout(hb, r, 1)
        self.ed_models = QtWidgets.QLineEdit()
        self.ed_models.setPlaceholderText("例: RTV-231, TWA-160（空ならどの型式でも。前から一致）")
        self.ed_models.textEdited.connect(self._dest_edited)
        gd.addWidget(QtWidgets.QLabel("型式"), len(D.FACETS), 0)
        gd.addWidget(self.ed_models, len(D.FACETS), 1)
        self.chk_never = QtWidgets.QCheckBox("どこにも出さない")
        self.chk_never.toggled.connect(self._dest_edited)
        gd.addWidget(self.chk_never, len(D.FACETS) + 1, 0, 1, 2)
        self.lb_dest = QtWidgets.QLabel()
        self.lb_dest.setObjectName("muted")
        self.lb_dest.setWordWrap(True)
        gd.addWidget(self.lb_dest, len(D.FACETS) + 2, 0, 1, 2)
        self._dest_multi = None
        lay.addWidget(self.grp_dest)
        fl = QtWidgets.QHBoxLayout()
        fl.addWidget(QtWidgets.QLabel("先に出すもの"))
        self.cmb_first = QtWidgets.QComboBox()
        self.cmb_first.addItems(["絵", "写真"])
        fl.addWidget(self.cmb_first)
        fl.addStretch(1)
        lay.addLayout(fl)
        for w in (self.ed_title,):
            w.textEdited.connect(self._edited)
        for w in (self.ed_lines, self.ed_extra, self.ed_why):
            w.textChanged.connect(self._edited)
        self.cmb_first.currentIndexChanged.connect(self._edited)
        self.lb_check = QtWidgets.QLabel()
        self.lb_check.setWordWrap(True)
        lay.addWidget(self.lb_check)
        self.lb_req = QtWidgets.QLabel()
        self.lb_req.setWordWrap(True)
        self.lb_req.setStyleSheet("color:#b45309;")
        lay.addWidget(self.lb_req)
        lay.addStretch(1)
        r1 = QtWidgets.QHBoxLayout()
        self.b_preview = QtWidgets.QPushButton("この文で見る")
        self.b_preview.setObjectName("plain")
        self.b_preview.clicked.connect(self._preview)
        self.b_prev = QtWidgets.QPushButton("前の文にもどす ▾")
        self.b_prev.setObjectName("plain")
        self.b_prev.clicked.connect(self._prev_menu)
        self.b_add = QtWidgets.QPushButton("手順を足す ▾")
        self.b_add.setObjectName("plain")
        self.b_add.clicked.connect(self._add_menu)
        self.b_base = QtWidgets.QPushButton("アプリの元の文にもどす")
        self.b_base.setObjectName("plain")
        self.b_base.clicked.connect(self._to_base)
        for b in (self.b_preview, self.b_prev, self.b_add, self.b_base):
            r1.addWidget(b)
        lay.addLayout(r1)
        r2 = QtWidgets.QHBoxLayout()
        self.b_draft = QtWidgets.QPushButton("下書きに保存")
        self.b_draft.setObjectName("plain")
        self.b_draft.clicked.connect(self._save_draft)
        self.b_pub = QtWidgets.QPushButton("みんなに出す")
        self.b_pub.setObjectName("primary")
        self.b_pub.clicked.connect(self._publish)
        r2.addWidget(self.b_draft)
        r2.addWidget(self.b_pub)
        lay.addLayout(r2)
        self.lb_who = QtWidgets.QLabel()
        self.lb_who.setObjectName("muted")
        self.lb_who.setWordWrap(True)
        lay.addWidget(self.lb_who)
        self._fields = (self.ed_title, self.ed_lines, self.ed_extra, self.ed_why, self.b_photo, self.b_photo_del, self.cmb_first,
                        self.lw_photos, self.b_mark)
        return fr

    def _sd(self, sid):
        """手順（または「機械に入れる」の中の頁）の定義。"""
        if sid in S.PAGE_BASE:
            return {"title": S.PAGE_BASE[sid][0], "fl": {"measure": 2, "program": 1}, "kind": "page"}
        if S.is_variant(sid):                                   # 型式別の版: 元の手順の定義に、型式を足した題
            d = dict(self._sd(S._t(sid)))
            d["title"] = "%s（型式 %s）" % (d["title"], "・".join(S.variant_models(self._row_of(sid))) or "？")
            d["variant"] = True
            return d
        if S.is_card(sid):
            return {"title": S.base_view(sid)["title"], "fl": {"cards": 0}, "kind": "card"}
        return F.step(sid)

    def _known(self, sid):
        sid = S._t(sid)
        return sid in F.INDEX or sid in S.PAGE_BASE or S.is_card(sid)

    # ------------------------------------------------------------------ 流れ図
    def _flow_changed(self):
        self.flow = self.cmb_flow.currentData()
        self.chapter = None
        if self.flow == "cards" and not S.is_card(self.cur):
            self._open(next(iter(N.CARD_NUMBERS)))
            return
        self._refresh_flow()

    def _routes_changed(self):
        self.routes = [k for k, c in self.chk_routes.items() if c.isChecked()] or ["connect"]
        self.tilt = bool(self.cmb_kind.currentData() == "tilt")
        self.kind_opt = self.cmb_kind.currentData() or ""
        self._refresh_flow()

    def _diagram(self):
        opts = (self.kind_opt,) if self.kind_opt else ()
        return R.diagram(tuple(self.routes), opts, self.flow, self._view_extra())

    def _view_extra(self):
        m = self.ed_view_model.text().strip() if hasattr(self, "ed_view_model") else ""
        out = {"model": m} if m else {}
        if hasattr(self, "chk_full") and self.chk_full.isChecked():
            out["detector"] = "フル"
        return out or None

    def _refresh_cards(self):
        while self.chap_row.count():
            it = self.chap_row.takeAt(0)
            w = it.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        lb = QtWidgets.QLabel("ことばの説明のカード（使い方・ことばの説明のタイルと、各手順の「？ことば」に出ます。題と文3行まで。絵は直せません）")
        lb.setObjectName("muted")
        self.chap_row.addWidget(lb)
        host = QtWidgets.QWidget()
        g = QtWidgets.QGridLayout(host)
        g.setSpacing(4)
        self.boxes = {}
        for i, sid in enumerate(N.CARD_NUMBERS):
            b = QtWidgets.QPushButton()
            b.setObjectName("box")
            v = self._view(sid)
            b.setText("%s  %s%s" % (N.label(sid)[3:], v["title"], "\n直してある" if v["edited"] else ""))
            b.setProperty("picked", sid == self.cur)
            b.clicked.connect(lambda _=False, sid=sid: self._open(sid))
            self.boxes[sid] = b
            g.addWidget(b, i // 2, i % 2)
        g.setRowStretch(len(N.CARD_NUMBERS) // 2 + 1, 1)
        self.scroll.setWidget(host)

    def _refresh_flow(self):
        if self.flow == "cards":
            self._refresh_cards()
            return
        d = self._diagram()
        chs = R.chapter_names(self.flow)
        rows = [r for r in d["rows"]]
        for r in rows:
            r["ch"] = F.step(r["id"])["fl"].get(self.flow, r["ch"])
        # 章の行
        while self.chap_row.count():
            it = self.chap_row.takeAt(0)
            w = it.widget()
            if w:
                w.hide()
                w.setParent(None)          # すぐ外す（deleteLater だけだと、消えるまで左上に居座る）
                w.deleteLater()
        self.chap_btns = []
        if self.chapter is None or not (0 <= self.chapter < len(chs)):
            self.chapter = (self._sd(self.cur)["fl"].get(self.flow) if self._known(self.cur) else None) or 0
        for i, n in enumerate(chs):
            b = QtWidgets.QPushButton(n)
            b.setObjectName("chap")
            b.setProperty("picked", i == self.chapter)
            b.clicked.connect(lambda _=False, i=i: self._pick_chapter(i))
            self.chap_row.addWidget(b)
        self.chap_row.addStretch(1)
        # 箱
        host = QtWidgets.QWidget()
        g = QtWidgets.QGridLayout(host)
        g.setSpacing(4)
        g.setContentsMargins(6, 6, 6, 6)
        multi = len(d["routes"]) > 1
        if multi:
            for c, r in enumerate(d["routes"]):
                h = QtWidgets.QLabel(ROUTE_NAMES[r])
                h.setObjectName("h1")
                h.setAlignment(QtCore.Qt.AlignCenter)
                g.addWidget(h, 0, c)
        row = 1
        self.boxes = {}
        for r in rows:
            if r["ch"] != self.chapter:
                continue
            sid = r["id"]
            if r["all"] or not multi:
                g.addWidget(self._box(sid, False), row, 0, 1, max(1, len(d["routes"])))
            else:
                for c, rt in enumerate(d["routes"]):
                    if rt in r["in"]:
                        g.addWidget(self._box(sid, True), row, c)
            row += 1
            if sid == "machine_in":
                g.addWidget(self._pages_box(d["routes"]), row, 0, 1, max(1, len(d["routes"])))
                row += 1
        g.setRowStretch(row, 1)
        self.scroll.setWidget(host)

    def _pages_box(self, routes):
        """「機械に入れる」の中の頁。道ごとに並べる（画面と同じ移り先の関数 easy_machine_pages を回した順）。"""
        w = QtWidgets.QFrame()
        w.setStyleSheet("QFrame{background:#F4F6F8; border:1px dashed #9AA6B2; border-radius:6px;}")
        v = QtWidgets.QVBoxLayout(w)
        v.setContentsMargins(6, 4, 6, 4)
        v.setSpacing(3)
        cap = QtWidgets.QLabel("この箱の中の頁（画面と同じ決め方で並べています。仮モーターの頁は、仮モーターのときだけ出ます）")
        cap.setObjectName("muted")
        cap.setStyleSheet("border:0;")
        v.addWidget(cap)
        cols = QtWidgets.QHBoxLayout()
        for r in routes:
            c = QtWidgets.QVBoxLayout()
            h = QtWidgets.QLabel(ROUTE_NAMES[r])
            h.setStyleSheet("border:0; font-weight:bold;")
            c.addWidget(h)
            for pg in R.pages_for(r):
                sid = "page:" + pg
                cond = R.PAGE_COND.get(pg)
                b = QtWidgets.QPushButton("%s  %s%s" % (N.label(sid)[3:], self._view(sid)["title"], ("　（%s）" % cond) if cond and pg in ("motor", "mparams", "dprog") else ""))
                b.setObjectName("box")
                b.setProperty("picked", sid == self.cur)
                b.setStyleSheet("")
                b.clicked.connect(lambda _=False, sid=sid: self._open(sid))
                c.addWidget(b)
                self.boxes.setdefault(sid, b)
            c.addStretch(1)
            cols.addLayout(c, 1)
        v.addLayout(cols)
        return w

    def _pick_chapter(self, i):
        self.chapter = i
        first = next((x["id"] for x in F.STEPS if x["fl"].get(self.flow) == i and self._known(x["id"])), None)
        if first and not (self._known(self.cur) and self._sd(self.cur)["fl"].get(self.flow) == i):
            self._open(first)          # 章を替えたら右も、その章の最初の手順に変わる
            return
        self._refresh_flow()

    def _marks(self, sid):
        n = N.number(sid)
        marks = []
        v = self._view(sid)
        if v["edited"] or sid in self.pending:
            marks.append("直してある" if sid not in self.pending else "直している最中")
        if v["photos"]:
            marks.append("写真あり")
        nv = len(S.variants_of(self._all_rows(), sid)) if N.number(sid) is not None else 0
        if nv:
            marks.append("型式別の版 %d" % nv)
        if v["stale"]:
            marks.append("元の文が新しくなった")
        s = self._sd(sid)
        if sid in S.PAGE_BASE:
            marks.append("機械に入れる中の頁")
        if s.get("added"):
            marks.append("現場で足した手順")
        if s.get("detect") or s["kind"] in ("auto", "run", "input"):
            marks.append("アプリが決める手順")
        if n is None:
            marks.append("番号なし")
        elif self.reqs.get(n):
            marks.append("頼み%d件" % len(self.reqs[n]))
        return marks

    def _box(self, sid, branch):
        n = N.number(sid)
        b = QtWidgets.QPushButton()
        b.setObjectName("box")
        v = self._view(sid)
        txt = "%s  %s" % ("%03d" % n if n else "---", v["title"])
        m = self._marks(sid)
        if m:
            txt += "\n" + " ・ ".join(m)
        lab = R.label_of(sid)
        if self._sd(sid).get("added"):
            lab = "・".join(self._sd(sid).get("tags") or ()) or "いつも"
        if branch and lab:
            txt += "\n条件: " + lab
        b.setToolTip(lab)
        b.setText(txt)
        b.setProperty("picked", sid == self.cur)
        b.setProperty("branch", branch)
        b.clicked.connect(lambda _=False, sid=sid: self._open(sid))
        self.boxes[sid] = b
        return b

    # ------------------------------------------------------------------ 手順を開く・直す
    def _row_of(self, sid):
        n = N.number(sid)
        if sid in self.pending:
            return self.pending[sid]
        if n is None:
            return None
        return self.drafts.get(n) or self.shared.get(n)

    def _view(self, sid):
        return S.view(sid, self._row_of(sid))

    def _open(self, sid):
        self._stash()
        self.cur = sid
        if self._known(sid):
            ch = self._sd(sid)["fl"].get(self.flow)
            if ch is not None and ch != self.chapter:
                self.chapter = ch
        self._load_panel()
        self._refresh_flow()

    def _load_panel(self):
        sid, n = self.cur, N.number(self.cur)
        var = S.is_variant(sid)
        v = self._view(sid)
        self._loading = True
        self.lb_head.setText("%s  %s" % (N.label(sid), self._sd(sid)["title"]))
        d = R.diagram(tuple(R.ROUTES), (self.kind_opt,) if self.kind_opt else (), self.flow, self._view_extra())
        inn = [ROUTE_NAMES[r] for r in R.ROUTES if any(x["id"] == S._t(sid) and r in x["in"] for x in d["rows"])]
        if S._t(sid) in S.PAGE_BASE:
            inn = [ROUTE_NAMES[r] for r in R.ROUTES if S._t(sid)[5:] in R.pages_for(r)]
        lab = R.label_of(S._t(sid))
        t = "出る道: " + ("・".join(inn) if inn else "（いまの選びでは出ません）")
        if lab:
            t += "\n出る条件: " + lab
        if var:
            t = "この版は、型式 %s のときだけ、元の手順（%s）の代わりに出ます。入れていない項目は、元の手順のままです。" % ("・".join(S.variant_models(self._row_of(sid))) or "？", N.label(S._t(sid)))
        elif S.is_card(sid):
            t = "ことばの説明のカード。出る所: 使い方・ことばの説明のタイルと、各手順の「？ことば」"
        elif S._t(sid) in S.TEMPLATED:
            t += "\nこの手順の文は、機械の様子で変わります。文に入れられる差し込みの印: " + "　".join(
                "{%s}＝%s" % (k, v) for k, v in S.TEMPLATED[S._t(sid)].items())
        elif S._t(sid) in S.APP_MADE:
            t += "\nこの手順の題・文はアプリが状況に合わせて作るので、ここでは直せません。ひとこと・なぜ・写真は直せます。"
        self.lb_routes.setText(t)
        self.lb_stale.setVisible(bool(v["stale"]))
        added = bool(self._sd(sid).get("added"))
        self.grp_added.setVisible(added)
        self.b_base.setText("この手順を消す" if added else "この型式別の版を消す" if var else "アプリの元の文にもどす")
        if added:
            row = self._row_of(sid) or {}
            self.lb_place.setText("入れた場所: " + (row.get("場所", "") or "—"))
            self.cmb_akind.setCurrentText(row.get("足した手順の種類", "やりました") or "やりました")
            self.chk_rest.setChecked(row.get("状態", "") == "休み")
        self._load_dest(sid)
        self._load_var(sid)
        self.ed_title.setText(v["title"])
        self.ed_lines.setPlainText("\n".join(v["lines"]))
        self.ed_extra.setPlainText("\n".join(v["extra"]))
        self.ed_why.setPlainText(v["why"])
        self.lw_photos.clear()
        self._pmarks = [S.format_marks(m) for m in v["photo_marks"]]
        for name, cap in v["photos"]:
            self.lw_photos.addItem("%s | %s" % (name, cap) if cap else name)
        self.cmb_first.setCurrentIndex(1 if v["photo_first"] else 0)
        row = self.shared.get(n, {}) if n else {}
        self.lb_who.setText("直した人: %s %s（%s）" % (row.get("直した人", ""), _ago(row.get("日時", "")), row.get("PC", "")) if row.get("日時") else "まだ直していません（アプリの元の文）")
        self._loading = False
        self._apply_enabled()
        self._check()

    def _load_var(self, sid):
        """型式別の版の欄: 元の手順では「どの型式の版があるか」の選び、版を開いているときは出す型式の入力。"""
        t = S._t(sid)
        var = S.is_variant(sid)
        ok = (not S.is_card(t) and t != "home" and not (self._known(t) and self._sd(t).get("added")) and N.number(t) is not None)
        self.grp_var.setVisible(ok)
        if not ok:
            return
        self.cmb_var.blockSignals(True)
        self.cmb_var.clear()
        self.cmb_var.addItem("標準（どの型式でも）", t)
        pick = 0
        for i, (n, r) in enumerate(S.variants_of(self._all_rows(), t), 1):
            vid = S.variant_id(n, r)
            self.cmb_var.addItem("型式 " + ("・".join(S.variant_models(r)) or "？"), vid)
            if vid == sid:
                pick = i
        for pid, row in self.pending.items():                   # 直している最中の版も出す
            if S.is_variant(pid) and S._t(pid) == t and self.cmb_var.findData(pid) < 0:
                self.cmb_var.addItem("型式 " + ("・".join(S.variant_models(row)) or "？"), pid)
                if pid == sid:
                    pick = self.cmb_var.count() - 1
        self.cmb_var.setCurrentIndex(pick)
        self.cmb_var.blockSignals(False)
        self.ed_vmodels.setVisible(var)
        self.lb_vmodels.setVisible(var)
        if var:
            self.ed_vmodels.setText(", ".join(S.variant_models(self._row_of(sid))))

    def _var_picked(self, *_):
        if self._loading:
            return
        sid = self.cmb_var.currentData()
        if sid and sid != self.cur:
            self._open(sid)

    def _add_variant(self):
        if not self.who:
            QtWidgets.QMessageBox.information(self, "型式別の版", "足すには、先に「直す（管理者）」を押してください。")
            return
        t = S._t(self.cur)
        n0 = N.number(t)
        if n0 is None or S.is_card(t) or t == "home" or (self._known(t) and self._sd(t).get("added")):
            QtWidgets.QMessageBox.information(self, "型式別の版", "この手順には、型式別の版は足せません。")
            return
        text, ok = QtWidgets.QInputDialog.getText(self, "型式別の版", "この版を出す型式（カンマで区切って複数。前から一致）:")
        if not ok:
            return
        g = D.parse("型式=" + text.replace("、", ",").replace(",", "+")) if text.strip() else None
        if not g or not g[0].get(D.MODEL):
            QtWidgets.QMessageBox.warning(self, "型式別の版", "型式を入れてください（例: RTV-231, TWA-160）。")
            return
        self._stash()
        fields = self._collect()
        n = S.next_variant_number(self._all_rows())
        sid = "%s@%d" % (t, n)
        fields["場所"] = "No.%03d" % n0
        fields["出す条件"] = D.format(g)
        row = S.make_row(sid, fields, self.who, self.pc, _now())
        self.drafts = S.save_draft(self.draft_file, self.shared_file, {n: row})
        self.cur = sid
        self._load_panel()
        self._refresh_flow()

    def _load_dest(self, sid):
        """出し先の枠: 組み込みの名簿の手順と、足した手順（足した手順は元の出し先が「いつも」）。"""
        added = bool(self._sd(sid).get("added")) if self._known(sid) else False
        on = sid in F.ASSIGNABLE or added
        self.grp_dest.setVisible(on)
        self._dest_multi = None
        if not on:
            return
        row = self._row_of(sid) or {}
        default = D.parse(F.DEFAULT_DEST) if not added else D.ALWAYS
        txt = str(row.get("出す条件", "")).strip()
        g = D.read_text(txt) if txt else default
        if g is None:
            g = default
        if len(g) > 1:
            self._dest_multi = g
        one = g[0] if len(g) == 1 else {}                  # 「出さない」のときは、他のチェックは全部外れて見える
        for (f, lab), c in self.chk_dest.items():
            c.setChecked(lab in one.get(f, ()))
        self.chk_never.setChecked(not g)
        self.ed_models.setText(", ".join(sorted(one.get(D.MODEL, ()))))
        self.chk_never.setVisible(not added)
        self.lb_dest.setText(("元の出し先: %s。このほか: 1つの製品で最初の1回だけ・傾斜の作業標準を使う設定のとき" % D.label(default)) if not added
                             else "何もチェックしなければ、いつも出ます。休みにすると出ません。")
        if self._dest_multi:
            self.lb_dest.setText(self.lb_dest.text() + "\n組が複数あります（%s）。ここでは直せません。" % D.label(g))

    def _dest_text(self):
        if self._dest_multi is not None:
            return D.format(self._dest_multi)
        if self.chk_never.isChecked():
            return D.NEVER_WORD
        g = {}
        for f, labels in D.FACETS:
            ls = frozenset(l for l, _ in labels if self.chk_dest[(f, l)].isChecked())
            if ls:
                g[f] = ls
        ms = frozenset(x.strip().upper() for x in self.ed_models.text().replace("、", ",").replace("+", ",").replace(";", ",").replace("|", ",").replace("=", ",").split(",") if x.strip())
        if ms:
            g[D.MODEL] = ms
        return D.format([g])

    def _collect(self):
        """画面の入力 → 保存する項目（EDITABLE）。"""
        f = {"題": self.ed_title.text().strip(), "なぜ": self.ed_why.toPlainText().strip()}
        for i, ln in enumerate([x.strip() for x in self.ed_lines.toPlainText().splitlines() if x.strip()][:S.NLINES], 1):
            f["文%d" % i] = ln
        for i, ln in enumerate([x.strip() for x in self.ed_extra.toPlainText().splitlines() if x.strip()][:S.NEXTRA], 1):
            f["ひとこと%d" % i] = ln
        for i in range(self.lw_photos.count()):
            name, _, cap = self.lw_photos.item(i).text().partition("|")
            f["写真%d" % (i + 1)] = name.strip()
            f["写真の説明%d" % (i + 1)] = cap.strip()
            f["写真の印%d" % (i + 1)] = self._pmarks[i] if i < len(self._pmarks) else ""
        f["先に出すもの"] = self.cmb_first.currentText() if self.cmb_first.currentText() == "写真" else ""
        if S.is_variant(self.cur):
            ms = [x.strip().upper() for x in self.ed_vmodels.text().replace("、", ",").replace("+", ",").replace(";", ",").replace("|", ",").replace("=", ",").split(",") if x.strip()]
            f["場所"] = "No.%03d" % N.number(S._t(self.cur))
            f["出す条件"] = ("型式=" + "+".join(sorted(set(ms)))) if ms else ""
        if self.cur in F.ASSIGNABLE:
            f["出す条件"] = self._dest_text()
        if self._sd(self.cur).get("added"):
            row = self._row_of(self.cur) or {}
            g = D.parse(self._dest_text())
            f.update({"足した手順の種類": self.cmb_akind.currentText(), "場所": row.get("場所", ""),
                      "出す条件": D.store_text(g) if g is not None else "",
                      "状態": "休み" if self.chk_rest.isChecked() else ""})
        return f

    def _current_row(self):
        return S.make_row(self.cur, self._collect(), self.who, self.pc, _now())

    def _stash(self):
        """いま開いている手順を、直していれば「直している最中」に覚える（別の箱を押しても消えない）。"""
        if self._loading or not hasattr(self, "ed_title") or not self._known(self.cur) or not self.who or N.number(self.cur) is None:
            return
        row = self._current_row()
        old = self._row_of(self.cur)
        same = (S.view(self.cur, row) == S.view(self.cur, old) and row.get("出す条件", "") == old.get("出す条件", "")) if old is not None else S.is_empty(row)
        if not same and old is not None and self.cur in self.pending and S.is_empty(row) and self.cur not in self.drafts and N.number(self.cur) not in self.shared:
            self.pending.pop(self.cur, None)           # 直しをぜんぶ元にもどした
            return
        if not same:
            self.pending[self.cur] = row

    def _dest_edited(self, *_):
        """出し先を変えたら、流れ図も変える（今の入力を「直している最中」に入れて、本物の needed で描き直す）。"""
        if self._loading:
            return
        if self.sender() is self.chk_never:                  # 「どこにも出さない」を押したら他のチェックは外す／外したら元の出し先にもどす
            self._loading = True
            try:
                if self.chk_never.isChecked():
                    for c in self.chk_dest.values():
                        c.setChecked(False)
                    self.ed_models.clear()
                else:
                    one = (D.parse(F.DEFAULT_DEST) if self.cur in F.ASSIGNABLE else D.ALWAYS)[0]
                    for (f, lab), c in self.chk_dest.items():
                        c.setChecked(lab in one.get(f, ()))
            finally:
                self._loading = False
        self._stash()
        self._sync_added()
        self._refresh_flow()
        self._load_panel()                  # 「出る道」「出る条件」の文も新しい出し先で出し直す

    def _edited(self, *_):
        if self._loading:
            return
        self._check()

    def _check(self):
        if not self.who:
            self.lb_check.setText("見るだけです。直すには「直す（管理者）」を押します。")
            self.lb_check.setObjectName("muted")
        else:
            probs = S.validate(self.cur, self._current_row())
            self.lb_check.setText("\n".join("・" + p for p in probs) if probs else "出せます（問題は見つかりません）")
            self.lb_check.setObjectName("warn" if probs else "ok")
        self.lb_check.style().unpolish(self.lb_check)
        self.lb_check.style().polish(self.lb_check)
        self._apply_enabled()

    def _apply_enabled(self):
        can = bool(self.who) and N.number(self.cur) is not None
        for w in self._fields:
            w.setEnabled(can)
        card = S.is_card(S._t(self.cur))
        fixed = S._t(self.cur) in S.APP_MADE and S._t(self.cur) not in S.TEMPLATED     # アプリが作る文は、題・文を直せない
        for w in (self.ed_title, self.ed_lines):
            w.setReadOnly(not can or fixed)
        for w in (self.ed_extra, self.ed_why):
            w.setReadOnly(not can or card)
        for w in (self.b_photo, self.b_pick, self.b_photo_del, self.b_mark, self.cmb_first, self.lw_photos, self.b_add):
            w.setEnabled(can and not card)
        self.grp_dest.setEnabled(can and self._dest_multi is None)
        self.cmb_var.setEnabled(True)
        self.ed_vmodels.setEnabled(can)
        ok = can and not S.validate(self.cur, self._current_row()) if can else False
        self.b_draft.setEnabled(can)
        self.b_pub.setEnabled(can and ok)
        self.b_base.setEnabled(can)
        self.b_prev.setEnabled(can)
        self.b_admin.setText("直す（%s）" % self.who if self.who else "直す（管理者）")
        self._refresh_req_buttons()

    # ------------------------------------------------------------------ 「ここを直してほしい」の頼み
    def _refresh_req_buttons(self):
        n = N.number(self.cur)
        mine = self.reqs.get(n, []) if n is not None else []
        self.b_req.setEnabled(n is not None)
        self.b_req_done.setVisible(bool(self.who))
        self.b_req_done.setEnabled(bool(mine))
        tip = "\n".join("・%s（%s %s）" % (r["頼み"], r["頼んだ人"] or "名前なし", r["日時"]) for r in mine)
        self.b_req_done.setToolTip(tip or "この手順への頼みはありません")
        self.lb_req.setText(("頼み %d件: " % len(mine) + " / ".join(r["頼み"] for r in mine)) if mine else "")

    def _drive_table(self):
        from .drive_programs_ui import DriveProgramsDialog
        DriveProgramsDialog(self.settings, self.app_dir, self.who, self).exec()

    def _request(self):
        n = N.number(self.cur)
        if n is None:
            return
        name, ok = QtWidgets.QInputDialog.getText(self, "ここを直してほしい", "あなたの名前（空でもよい）:", text=self.who or "")
        if not ok:
            return
        text, ok = QtWidgets.QInputDialog.getText(self, "ここを直してほしい", "No.%03d のどこをどう直してほしいか（%d字まで）:" % (n, S.MAX_REQ))
        if not ok:
            return
        try:
            S.add_request(self.req_file, n, text, name, self.pc, _now())
        except ValueError as e:
            QtWidgets.QMessageBox.warning(self, "ここを直してほしい", str(e))
            return
        self.reqs = S.open_requests(self.req_file)
        self._refresh_req_buttons()
        self._refresh_flow()

    def _request_done(self):
        n = N.number(self.cur)
        if n is None or not self.who:
            return
        S.close_request(self.req_file, n, _now(), self.pc, self.who)
        self.reqs = S.open_requests(self.req_file)
        self._refresh_req_buttons()
        self._refresh_flow()

    # ------------------------------------------------------------------ 手順を足す（段3）
    def _all_rows(self):
        rows = dict(self.shared)
        rows.update(self.drafts)
        for sid, r in self.pending.items():
            if N.number(sid) is not None:
                rows[N.number(sid)] = r
        return rows

    def _sync_added(self):
        """足した手順を並びに入れる（下書き・直している最中のものも含めて、流れ図に見せる）。"""
        try:
            F.set_added_steps(S.added_specs(self._all_rows()))
        except Exception:
            F.set_added_steps([])
        try:
            F.set_assignments(S.dest_overrides(self._all_rows()))
        except Exception:
            F.set_assignments({})

    def _add_menu(self):
        menu = QtWidgets.QMenu(self)
        menu.addAction("この手順の前に足す").triggered.connect(lambda: self._add_step("前"))
        menu.addAction("この手順の後に足す").triggered.connect(lambda: self._add_step("後"))
        menu.addSeparator()
        menu.addAction("この手順を写して、すぐ後ろに足す").triggered.connect(self._copy_step)
        menu.addAction("この手順の型式別の版を足す（型式を決めて、今の文・写真を写す）").triggered.connect(self._add_variant)
        menu.exec(self.b_add.mapToGlobal(QtCore.QPoint(0, self.b_add.height())))

    def _add_step(self, side):
        if not self.who:
            QtWidgets.QMessageBox.information(self, "手順を足す", "足すには、先に「直す（管理者）」を押してください。")
            return
        n0 = N.number(self.cur)
        if n0 is None or self.cur == "home":
            return
        dlg = AddStepDialog(S.format_place(n0, side), self._sd(self.cur)["title"], self)
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        self._stash()
        n = S.next_added_number(self._all_rows())
        sid = "add%d" % n
        fields = dlg.fields()
        fields["場所"] = S.format_place(n0, side)
        row = S.make_row(sid, fields, self.who, self.pc, _now())
        probs = S.validate_added(row, self._all_rows())
        if probs:
            QtWidgets.QMessageBox.warning(self, "手順を足す", "\n".join(probs))
            return
        self.drafts = S.save_draft(self.draft_file, self.shared_file, {n: row})
        self._sync_added()
        self.cur = sid
        self._load_panel()
        self._refresh_flow()

    def _copy_step(self):
        """題・文・なぜ・写真・印を写した手順を、すぐ後ろに足す（出し先は元の手順の今の出し先。あとで出し先・文を直す）。"""
        if not self.who:
            QtWidgets.QMessageBox.information(self, "手順を足す", "足すには、先に「直す（管理者）」を押してください。")
            return
        n0 = N.number(self.cur)
        if n0 is None or self.cur == "home" or S.is_card(self.cur) or self.cur in S.PAGE_BASE:
            QtWidgets.QMessageBox.information(self, "手順を足す", "この手順は写せません（手順の画面から選んでください）。")
            return
        self._stash()
        fields = self._collect()
        if self.cur in S.APP_MADE and self.cur not in S.TEMPLATED:
            fields["題"] = fields["題"] or self._sd(self.cur)["title"]
        v = self._view(self.cur)
        fields["題"] = fields.get("題") or v["title"]
        for i, ln in enumerate(v["lines"][:S.NLINES], 1):
            fields.setdefault("文%d" % i, ln)
        fields["なぜ"] = fields.get("なぜ") or v["why"] or "元の手順を写した手順です。何のためかを書き直してください。"
        for i, (nm, cap) in enumerate(v["photos"][:S.NPHOTO], 1):
            fields["写真%d" % i], fields["写真の説明%d" % i] = nm, cap
        n = S.next_added_number(self._all_rows())
        sid = "add%d" % n
        fields["足した手順の種類"] = "見るだけ" if self._sd(self.cur).get("kind") == "info" else "やりました"
        fields["場所"] = S.format_place(n0, "後")
        cond = ""
        if self.cur in F.ASSIGNABLE:
            cond = self._dest_text()
        elif self._sd(self.cur).get("added"):
            cond = (self._row_of(self.cur) or {}).get("出す条件", "")
        fields["出す条件"] = cond
        row = S.make_row(sid, fields, self.who, self.pc, _now())
        probs = S.validate_added(row, self._all_rows())
        if probs:
            QtWidgets.QMessageBox.warning(self, "手順を足す", "\n".join(probs))
            return
        self.drafts = S.save_draft(self.draft_file, self.shared_file, {n: row})
        self._sync_added()
        self.cur = sid
        self._load_panel()
        self._refresh_flow()

    # ------------------------------------------------------------------ 操作
    def _admin(self):
        name, ok = QtWidgets.QInputDialog.getText(self, "管理者", "名前:")
        if not ok:
            return
        pw, ok = QtWidgets.QInputDialog.getText(self, "管理者", "パスワード:", QtWidgets.QLineEdit.Password)
        if not ok:
            return
        if S.check_admin(self.settings, pw, name):
            self.who = name.strip()
            self._load_panel()
            self._refresh_flow()
        else:
            QtWidgets.QMessageBox.warning(self, "管理者", "名前かパスワードが違います。")

    def _find(self):
        t = self.ed_find.text().strip()
        n = N.parse(t)
        sid = N.step_of(n) if n is not None else None
        if sid is None:
            hit = [s["id"] for s in F.STEPS if t and (t in s["title"] or t in "".join(s["lines"]))]
            sid = hit[0] if hit else None
        if sid and self._known(sid):
            self._open(sid)
        else:
            self.lb_check.setText("見つかりません: %s" % t)

    def _add_photo(self):
        files, _ = QtWidgets.QFileDialog.getOpenFileNames(self, "写真を選ぶ", "", "写真 (*.jpg *.jpeg *.png *.bmp)")
        for f in files:
            if self.lw_photos.count() >= S.NPHOTO:
                break
            try:
                name = add_photo(f, self.photo_dir, N.number(self.cur), self.pc)
            except ValueError as e:
                QtWidgets.QMessageBox.warning(self, "写真", str(e))
                continue
            self.lw_photos.addItem(name)
            self._pmarks.append("")
        self._check()

    def _pick_photo(self):
        dlg = PhotoPickDialog(self.photo_dir, S.photo_users(self._all_rows()), self, S.NPHOTO - self.lw_photos.count())
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        have = {self.lw_photos.item(i).text().partition("|")[0].strip() for i in range(self.lw_photos.count())}
        for nm in dlg.names():
            if self.lw_photos.count() >= S.NPHOTO:
                break
            if nm in have:
                continue
            self.lw_photos.addItem(nm)
            self._pmarks.append("")
        self._check()

    def _mark_photo(self):
        r = self.lw_photos.currentRow()
        if r < 0 and self.lw_photos.count():
            r = 0
        if r < 0:
            QtWidgets.QMessageBox.information(self, "印をつける", "先に写真を足してください。")
            return
        name = self.lw_photos.item(r).text().partition("|")[0].strip()
        f = S.photo_file(self.photo_dir, name)
        if f is None:
            QtWidgets.QMessageBox.warning(self, "印をつける", "写真のファイルが見つかりません: %s" % name)
            return
        while len(self._pmarks) <= r:
            self._pmarks.append("")
        dlg = MarkDialog(f, self._pmarks[r], self)
        if dlg.exec() == QtWidgets.QDialog.Accepted:
            self._pmarks[r] = dlg.marks_text()
            self._check()

    def _del_photo(self):
        r = self.lw_photos.currentRow()
        if r >= 0:
            self.lw_photos.takeItem(r)           # 写真のファイルは消さない（前の版へ戻せるように）
            if r < len(self._pmarks):
                self._pmarks.pop(r)
            self._check()

    def _preview(self):
        PreviewDialog(S.view(self.cur, self._current_row() if self.who else self._row_of(self.cur)), N.number(self.cur),
                      self.photo_dir, self).exec()

    def _to_base(self):
        n = N.number(self.cur)
        self.pending.pop(self.cur, None)
        self.drafts.pop(n, None)
        S.discard_draft(self.draft_file, [n])
        if n in self.shared:
            S.restore_to_base(self.shared_file, self.hist_file, n, self.who, self.pc, _now())
            self.shared = S.load(self.shared_file)
        self._sync_added()
        if not self._known(self.cur):
            self.cur = "start1"
        self._load_panel()
        self._refresh_flow()

    def _prev_menu(self):
        n = N.number(self.cur)
        hist = S.field_history(self.hist_file, n)
        menu = QtWidgets.QMenu(self)
        seen = set()
        for h in reversed(hist):
            key = (h["項目"], h["前"])
            if key in seen or not h["前"]:
                continue
            seen.add(key)
            a = menu.addAction("%s %s の「%s」の前: %s" % (_ago(h["日時"]), h["人"], h["項目"], h["前"][:24]))
            a.triggered.connect(lambda _=False, h=h: self._restore_field(h["項目"], h["前"]))
            if len(seen) >= 10:
                break
        if not seen:
            menu.addAction("前の版はありません").setEnabled(False)
        menu.exec(self.b_prev.mapToGlobal(QtCore.QPoint(0, self.b_prev.height())))

    def _restore_field(self, field, value):
        if field == "題":
            self.ed_title.setText(value)
        elif field == "なぜ":
            self.ed_why.setPlainText(value)
        elif field.startswith("文"):
            lines = self.ed_lines.toPlainText().splitlines()
            i = int(field[1:]) - 1
            while len(lines) <= i:
                lines.append("")
            lines[i] = value
            self.ed_lines.setPlainText("\n".join(lines))
        elif field.startswith("ひとこと"):
            lines = self.ed_extra.toPlainText().splitlines()
            i = int(field[4:]) - 1
            while len(lines) <= i:
                lines.append("")
            lines[i] = value
            self.ed_extra.setPlainText("\n".join(lines))
        self._check()

    def _save_draft(self, quiet=False):
        self._stash_force()
        if not self.pending:
            return True
        rows = {N.number(k): v for k, v in self.pending.items() if N.number(k) is not None}
        self.drafts = S.save_draft(self.draft_file, self.shared_file, rows)
        self.pending.clear()
        self._refresh_flow()
        if not quiet:
            self.lb_who.setText("下書きに保存しました（この PC だけ。まだ誰にも出ていません）")
        return True

    def _stash_force(self):
        if self.who and N.number(self.cur) is not None and not self._loading:
            row = self._current_row()
            old = self._row_of(self.cur)
            if old is None and S.is_empty(row):
                return
            self.pending[self.cur] = row

    def _publish(self):
        self._save_draft(quiet=True)
        if not self.drafts:
            return
        bad = [(k, S.validate(sid, row)) for sid, row in ((N.step_of(k), r) for k, r in self.drafts.items()) if self._known(sid)
               for k in [N.number(sid)] if S.validate(sid, row)]
        if bad:
            QtWidgets.QMessageBox.warning(self, "みんなに出す", "出せない下書きがあります: " + ", ".join(N.format_no(k) for k, _ in bad))
            return
        res = S.publish(self.shared_file, self.hist_file, self.draft_file, self.who, self.pc, _now())
        force = []
        for c in res["conflicts"]:
            m = QtWidgets.QMessageBox(self)
            m.setWindowTitle("みんなに出す")
            m.setText("%s は、%s さんが %s に直しています。\n\n相手の題: %s\nあなたの題: %s" % (
                N.format_no(c["no"]), c["theirs_who"], _ago(c["theirs_at"]), c["theirs"].get("題") or "（元の文）",
                c["mine"].get("題") or "（元の文）"))
            keep = m.addButton("相手のを残す（自分の下書きを捨てる）", QtWidgets.QMessageBox.RejectRole)
            mine = m.addButton("自分のを出す", QtWidgets.QMessageBox.AcceptRole)
            m.addButton("あとで決める", QtWidgets.QMessageBox.NoRole)
            m.exec()
            if m.clickedButton() is mine:
                force.append(c["no"])
            elif m.clickedButton() is keep:
                S.discard_draft(self.draft_file, [c["no"]])
        if force:
            S.publish(self.shared_file, self.hist_file, self.draft_file, self.who, self.pc, _now(), numbers=force, force=force)
        self.shared, self.drafts = S.load(self.shared_file), S.load(self.draft_file)
        self._sync_added()
        self._load_panel()
        self._refresh_flow()
        self.lb_who.setText("みんなに出しました（共有のマスタに入り、次の同期でほかの PC に届きます）")

    def closeEvent(self, e):
        self._stash_force()
        if self.pending and QtWidgets.QMessageBox.question(self, "閉じる", "直している最中の手順を下書きに保存しますか？") == QtWidgets.QMessageBox.Yes:
            self._save_draft(quiet=True)
        super().closeEvent(e)


def open_editor(parent=None, settings=None, app_dir=None, start_step=None):
    dlg = EditDialog(settings, app_dir, parent, start_step)
    dlg.exec()
    return dlg


if __name__ == "__main__":
    import sys
    app = QtWidgets.QApplication(sys.argv)
    d = EditDialog({"admin_password": "x"})
    d.show()
    app.exec()
