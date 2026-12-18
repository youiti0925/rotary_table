# -*- coding: utf-8 -*-
"""はじめてモードの手順の「直した分」を持つ・読む（Qt なし。2026-12-15 設計 §3・§7・§8）。

2枚重ね: ①アプリの元の文（easy_flow.STEPS / WHY。コードのまま）②現場で直した分（マスタ/はじめて手順.csv。直した手順の行だけ）。
画面に出すときは②に行があればそれを、無ければ①を使う（view）。行を消せば元の文にもどる。
CSV にした理由: shared_sync.merge_csv が行ごとに合わせられる（2台が別々の手順を直しても両方残る）。
下書きは別ファイル（この PC だけ・マスタの外）。「みんなに出す」(publish) で初めて共有のファイルに入る。
同じ手順を別の人が先に出していたら、黙って上書きせず conflicts で返す。出すたびに履歴（足すだけ）へ1行ずつ残す。
"""
from __future__ import annotations

import csv
import hashlib
import io
from pathlib import Path

from . import easy_dest as D
from . import easy_flow as F

FILE = "はじめて手順.csv"
DRAFT_FILE = "はじめて手順_下書き.csv"          # この PC だけ。マスタの外に置く
HISTORY_FILE = "はじめて手順_履歴.csv"          # 足すだけで消さない
NLINES, NEXTRA, NPHOTO = 6, 2, 3

FIELDS = (["番号", "題"] + ["文%d" % i for i in range(1, NLINES + 1)] + ["ひとこと%d" % i for i in range(1, NEXTRA + 1)]
          + ["なぜ"] + ["写真%d" % i for i in range(1, NPHOTO + 1)] + ["写真の説明%d" % i for i in range(1, NPHOTO + 1)]
          + ["写真の印%d" % i for i in range(1, NPHOTO + 1)] + ["先に出すもの", "状態", "足した手順の種類", "場所", "出す条件", "直した人", "日時", "PC", "元の文の印"])
DRAFT_FIELDS = FIELDS + ["元の行の日時"]         # 下書きを始めたときに共有にあった行の日時（出すときの食い違い検出用）
HISTORY_HEAD = ("日時", "人", "PC", "番号", "項目", "前", "後")
EDITABLE = (["題"] + ["文%d" % i for i in range(1, NLINES + 1)] + ["ひとこと%d" % i for i in range(1, NEXTRA + 1)] + ["なぜ"]
            + ["写真%d" % i for i in range(1, NPHOTO + 1)] + ["写真の説明%d" % i for i in range(1, NPHOTO + 1)]
            + ["写真の印%d" % i for i in range(1, NPHOTO + 1)] + ["先に出すもの"])

ADDED_COLS = ("足した手順の種類", "場所", "出す条件", "状態")

# 使わないと決めた言葉（略語・内部の言葉）。tests/test_easy_mode.py の一覧と同じ
BAD_WORDS = ("MDI を", "FOCAS", "DGPR", "PWE", "N2165", "BASIC")
MAX_LINE = 80                                    # 1行の字数がこれを超えたら「長い」と知らせる（会社PC 150% の幅の目安）


# ------------------------------------------------------------------ 場所・読み書き
def master_path(settings=None, app_dir=None, name=FILE):
    p = str((settings or {}).get("easy_steps_csv") or "").strip() if name == FILE else ""
    if p:
        return Path(p)
    if app_dir is None:
        from .settings import app_dir as _ad
        app_dir = _ad()
    return Path(app_dir) / "マスタ" / name


def draft_path(settings=None, app_dir=None):
    """下書きはマスタの外（共有されない）。"""
    if app_dir is None:
        from .settings import app_dir as _ad
        app_dir = _ad()
    return Path(app_dir) / DRAFT_FILE


def history_path(settings=None, app_dir=None):
    return master_path(settings, app_dir, HISTORY_FILE)


def _decode(raw):
    for enc in ("utf-8-sig", "cp932"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def load(path):
    """{番号(int): 行(dict)}。無い・読めない・番号が数字でない行は飛ばす。"""
    p = Path(path)
    if not p.exists():
        return {}
    try:
        text = _decode(p.read_bytes())
    except OSError:
        return {}
    out = {}
    for r in csv.DictReader(io.StringIO(text)):
        n = str(r.get("番号", "")).strip().lower().replace("no.", "")
        if n.isdigit():
            out[int(n)] = {k: str(r.get(k, "") or "") for k in DRAFT_FIELDS}
    return out


def save(path, rows, fields=FIELDS):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(fields)
        for n in sorted(rows):
            r = rows[n]
            w.writerow([n if k == "番号" else r.get(k, "") for k in fields])
    tmp.replace(p)


def load_history(path):
    p = Path(path)
    if not p.exists():
        return []
    return [dict(r) for r in csv.DictReader(io.StringIO(_decode(p.read_bytes())))]


def _append_history(path, entries):
    if not entries:
        return
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    new = not p.exists()
    with open(p, "a", encoding="utf-8-sig" if new else "utf-8", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(HISTORY_HEAD)
        for e in entries:
            w.writerow([e[k] for k in HISTORY_HEAD])


# ------------------------------------------------------------------ 元の文・見せる文
# 「機械に入れる」の中の頁（No.301〜）の元の題と「なぜ」。頁の題は機械の様子で変わる（下の題は一番ふつうの形）。
# 直した題は、その頁のどの場合にも使う。文（説明）の場所が無い頁は、ひとことの欄に出る。
PAGE_BASE = {
    "page:order": ("受注伝票番号を入れてください", "伝票番号から、製品（型式・モーター・パラメータ）が決まります。"),
    "page:how": ("今回、テーブルを何で回しますか？", "社内の号機・駆動装置・客先の制御装置で、このあとの手順が変わります。"),
    "page:kind": ("測定の種類と、測り方を決めます", "モーター・駆動装置・フルクローズで、測り方と合否の規格が違うためです。"),
    "page:drive": ("駆動装置で測ります（号機は使いません）", "駆動装置はモーターと制御装置のセットなので、社内の号機は使いません。"),
    "page:motor": ("付けた仮モーターを選んでください", "仮モーターは製品と別の番号です。選んだ番号で、書く値が決まります。"),
    "page:unit": ("使う号機を選んでください", "号機ごとにアンプの容量が違い、製品を動かせない号機があるためです。"),
    "page:connect": ("号機の電源を入れて、LAN をつなぎます", "つながると、PC が機械の中を読んで、選んだ号機と合っているか確かめます。"),
    "page:decide": ("決まったこと", "機械に書く前に、PC が決めた内容（軸・モーター・値）を人が目で確かめるためです。"),
    "page:switch": ("フルクロとセミクロを切り替えます", "前もって用意した値を使うので、非常停止と確認ボタンだけで切り替えられます。"),
    "page:write": ("機械に書きます", "測るために必要な値だけを、書く前の控えを取ってから書きます。"),
    "page:fssb": ("スケールを、どこに差していますか？", "フルクロは別置のスケールで位置を読むので、差した口を FSSB 画面で軸に教えます。"),
    "page:power": ("電源を入れ直してください", "書いた値には、電源を入れ直すと効くものがあります。そのあと読み戻して確かめます。"),
    "page:prog": ("測定プログラムを機械に送ります", "機械に入れたプログラムが、軸を決まった角度ずつ動かして測るためです。"),
    "page:mparams": ("パラメータを手で打ちます", "機械につながないときは、PC が値の一覧を見せ、人が機械で打ちます。"),
    "page:mprog": ("測定プログラムを手で用意します", "機械につながないときは、プログラムも人が機械で入れます。"),
    "page:dprog": ("駆動装置のプログラムを選びます", "駆動装置の制御装置には、エリアごとに測定プログラムが入っています。"),
}


def is_card(step_id):
    from . import easy_words
    return str(step_id).startswith("card:") and step_id[5:] in easy_words.CARDS


def card_overrides(rows):
    """行（{番号: 行}）から、直したカード {カードの名前: {"title","lines"}}。"""
    from . import easy_step_numbers as N
    out = {}
    for n, r in rows.items():
        sid = N.step_of(n)
        if sid and is_card(sid) and r.get("状態", "").strip() != "休み":
            lines = [x for x in _cells(r, "文", NLINES) if x][:3]
            if r.get("題", "").strip() or lines:
                out[sid[5:]] = {"title": r.get("題", "").strip(), "lines": lines}
    return out


# ------------------------------------------------------------------ 型式別の版（2026-12-18 ゆうさん「型式によって写真とか出せる？」）
# 同じ手順の文・写真を、特定の型式のときだけ入れ替える。行は 番号 1001〜・場所=その手順の番号・出す条件=「型式=RTV-231+TWA-160」。
# 画面に出すときは、いまの型式（set_model）が当たる版の、入っている項目だけを元の行に重ねる（無い項目は元のまま）。
_VARIANTS = {}
_MODEL = ""
_GROUPS = ("文", "ひとこと", "写真", "写真の説明", "写真の印")
_SINGLE = ("題", "なぜ", "先に出すもの")


def _t(step_id):
    """型式別の版の名前（override@1001）→ 元の手順の名前。ふつうの名前はそのまま。"""
    return str(step_id).split("@", 1)[0]


def is_variant(step_id):
    return "@" in str(step_id)


def variant_models(row):
    g = D.parse((row or {}).get("出す条件", ""))
    return sorted(g[0].get(D.MODEL, ())) if g and len(g) == 1 else []


def variant_id(n, row):
    """行 → 名前（override@1001）。場所が読めなければ None。"""
    from . import easy_step_numbers as N
    t = str(row.get("場所", "")).replace("No.", "").replace("no.", "").strip()
    an = int(t) if t.isdigit() else None
    sid = N.step_of(an) if an is not None else None
    return "%s@%d" % (sid, n) if sid else None


def variants_of(rows, target):
    """[(番号, 行)] その手順の型式別の版（番号順）。"""
    out = []
    for n, r in sorted(rows.items()):
        if n >= 1001 and r.get("状態", "").strip() != "休み":
            vid = variant_id(n, r)
            if vid and _t(vid) == target:
                out.append((n, r))
    return out


def next_variant_number(*row_sets):
    used = [n for rs in row_sets for n in rs] + [1000]
    return max(1001, max(used) + 1)


def set_model(model):
    global _MODEL
    _MODEL = str(model or "").strip()


def merge_variant(step_id, row):
    """いまの型式に当たる型式別の版があれば、その入っている項目を元の行に重ねた行を返す（無ければ元の行）。"""
    m = _MODEL.upper()
    if not m:
        return row
    for models, vrow in _VARIANTS.get(step_id, ()):
        if any(m.startswith(p) for p in models):
            out = dict(row or {})
            for g in _GROUPS:
                n = NPHOTO if g.startswith("写真") else (NLINES if g == "文" else NEXTRA)
                if any(vrow.get("%s%d" % (g, i), "").strip() for i in range(1, n + 1)):
                    for i in range(1, n + 1):
                        out["%s%d" % (g, i)] = vrow.get("%s%d" % (g, i), "")
            for k in _SINGLE:
                if vrow.get(k, "").strip():
                    out[k] = vrow[k]
            return out
    return row


def base_view(step_id):
    """アプリの元の文。{"title","lines","why","button"}。"""
    step_id = _t(step_id)
    if step_id in PAGE_BASE:
        t, w = PAGE_BASE[step_id]
        return {"title": t, "lines": [], "why": w, "button": ""}
    if is_card(step_id):
        from . import easy_words
        c = easy_words.CARDS[step_id[5:]]
        return {"title": c["title"], "lines": list(c["lines"]), "why": "", "button": ""}
    if step_id not in F.INDEX:                     # まだ並びに入っていない足した手順
        return {"title": "", "lines": [], "why": "", "button": ""}
    s = F.step(step_id)
    return {"title": s["title"], "lines": list(s["lines"]), "why": F.WHY.get(step_id, ""), "button": s.get("button", "")}


def fingerprint(step_id):
    """元の文の印（元の文があとで変わったことに気づくため）。"""
    step_id = _t(step_id)
    b = base_view(step_id)
    return hashlib.sha1("\n".join([b["title"], *b["lines"], b["why"]]).encode("utf-8")).hexdigest()[:8]


def _cells(row, prefix, n):
    return [row.get("%s%d" % (prefix, i), "").strip() for i in range(1, n + 1)]


# 写真の上の印（丸・矢印・番号）。写真には焼き込まず、位置（0〜1の割合）を表に持つ（やり直せるように）。
# 書き方: "o:x,y,r;a:x1,y1,x2,y2;n:番号,x,y"（o=丸 a=矢印 n=番号の丸）
def parse_marks(text):
    out = []
    for part in str(text or "").split(";"):
        kind, _, vals = part.strip().partition(":")
        try:
            v = [float(x) for x in vals.split(",")]
        except ValueError:
            continue
        if kind == "o" and len(v) == 3:
            out.append({"t": "o", "x": v[0], "y": v[1], "r": v[2]})
        elif kind == "a" and len(v) == 4:
            out.append({"t": "a", "x": v[0], "y": v[1], "x2": v[2], "y2": v[3]})
        elif kind == "n" and len(v) == 3:
            out.append({"t": "n", "n": int(v[0]), "x": v[1], "y": v[2]})
    return [m for m in out if all(0.0 <= m[k] <= 1.0 for k in ("x", "y") if k in m)][:20]


def format_marks(marks):
    out = []
    for m in marks or []:
        if m["t"] == "o":
            out.append("o:%.3f,%.3f,%.3f" % (m["x"], m["y"], m["r"]))
        elif m["t"] == "a":
            out.append("a:%.3f,%.3f,%.3f,%.3f" % (m["x"], m["y"], m["x2"], m["y2"]))
        elif m["t"] == "n":
            out.append("n:%d,%.3f,%.3f" % (m["n"], m["x"], m["y"]))
    return ";".join(out)


def view(step_id, row=None):
    """画面に出す中身。row=直した行（無ければ元の文）。
    {"title","lines","extra","why","photos":[(名前,説明)],"photo_first","stale","edited"}。"""
    step_id = _t(step_id)
    b = base_view(step_id)
    row = row or {}
    lines = [x for x in _cells(row, "文", NLINES) if x]
    title = row.get("題", "").strip() or b["title"]
    why = row.get("なぜ", "").strip() or b["why"]
    caps = _cells(row, "写真の説明", NPHOTO)
    photos = [(n, caps[i]) for i, n in enumerate(_cells(row, "写真", NPHOTO)) if n]
    stale = bool(row.get("元の文の印", "").strip()) and row.get("元の文の印", "").strip() != fingerprint(step_id)
    edited = any(row.get(k, "").strip() for k in EDITABLE)
    marks = [parse_marks(x) for x in _cells(row, "写真の印", NPHOTO)]
    pm = [marks[i] for i, n in enumerate(_cells(row, "写真", NPHOTO)) if n]
    return {"photo_marks": pm, "title": title, "lines": lines or b["lines"], "extra": [x for x in _cells(row, "ひとこと", NEXTRA) if x],
            "why": why, "photos": photos, "photo_first": row.get("先に出すもの", "").strip() == "写真",
            "stale": stale and edited, "edited": edited}


def validate(step_id, row):
    """保存の前の確かめ。返り値: 問題の文のリスト（空なら出せる）。字がはみ出すかは画面側（本物の幅で測る）でも確かめる。"""
    var = is_variant(step_id)
    step_id = _t(step_id)
    v = view(step_id, row)
    out = []
    if var:
        if not variant_models(row):
            out.append("出す型式を入れてください（例: RTV-231, TWA-160）")
    if is_card(step_id):                           # ことばのカード: 題と文3行まで（「なぜ」は無い。絵は直せない）
        if len([x for x in _cells(row, "文", NLINES) if x]) > 3:
            out.append("カードの文は3行までです")
        for w in BAD_WORDS:
            if any(w in t for t in [v["title"], *v["lines"]]):
                out.append("使わないと決めた言葉「%s」が入っています" % w.strip())
        return out
    if step_id in F.ASSIGNABLE and not var and str((row or {}).get("出す条件", "")).strip():
        g = D.read_text(row.get("出す条件", ""))
        if g is None:
            out.append("決まっていない出し先が入っています")
        elif D.never_matches(g) and D.format(g) != D.NEVER_WORD:
            out.append("この出し先では、どんなときにも出ません")
    bad = unknown_marks(step_id, [v["title"], *v["lines"], *v["extra"], v["why"]])
    if bad:
        out.append("使えない差し込みの印があります: " + "・".join("{%s}" % b for b in bad)
                   + ("（この手順で使える印: " + "・".join("{%s}" % k for k in TEMPLATED[step_id]) + "）" if step_id in TEMPLATED else "（この手順には差し込みの印はありません）"))
    if step_id.startswith("add"):
        out += validate_added(row, {})
    elif not v["why"].strip():
        out.append("「なぜ」が空です（手順には何のためかを書きます）")
    text = [v["title"], *v["lines"], *v["extra"], v["why"]]
    for w in BAD_WORDS:
        if any(w in t for t in text):
            out.append("使わないと決めた言葉「%s」が入っています" % w.strip())
    own = [row.get(k, "").strip() for k in EDITABLE if k in ("題", "なぜ") or k.startswith(("文", "ひとこと"))]
    for t in own:                                  # 長さは、直した字だけ見る（元の文は今のまま）
        if len(t) > MAX_LINE:
            out.append("1行が長すぎます（%d字。%d字まで）: %s…" % (len(t), MAX_LINE, t[:14]))
            break
    return out


def make_row(step_id, fields, who="", pc="", now=""):
    """編集欄の入力（EDITABLE の項目だけ）から行を作る。元の文と同じ項目は空にして「直していない」とする。"""
    var = is_variant(step_id)
    step_id = _t(step_id)
    b = base_view(step_id)
    row = {k: "" for k in DRAFT_FIELDS}
    for k in EDITABLE:
        row[k] = str(fields.get(k, "") or "").strip()
    if step_id.startswith("add"):                  # 現場で足した手順は、元の文が無い。入力をそのまま持つ
        for k in ADDED_COLS:
            row[k] = str(fields.get(k, "") or "").strip()
        row["直した人"], row["PC"], row["日時"] = who, pc, now
        return row
    if row["題"] == b["title"]:
        row["題"] = ""
    if row["なぜ"] == b["why"]:
        row["なぜ"] = ""
    lines = [row["文%d" % i] for i in range(1, NLINES + 1)]
    if [x for x in lines if x] == b["lines"]:
        for i in range(1, NLINES + 1):
            row["文%d" % i] = ""
    row["元の文の印"] = fingerprint(step_id)
    if var:                                          # 型式別の版: どの手順の・どの型式かを持つ
        row["場所"] = str(fields.get("場所", "") or "").strip()
        row["出す条件"] = str(fields.get("出す条件", "") or "").strip()
    elif step_id in F.ASSIGNABLE:                    # 出し先を変えられる組み込みの手順は「出す条件」も持つ（元と同じなら空）
        c = str(fields.get("出す条件", "") or "").strip()
        g = D.read_text(c) if c else None
        row["出す条件"] = "" if g is None or D.format(g) == D.format(D.parse(F.DEFAULT_DEST)) else D.store_text(g)
    row["直した人"], row["PC"], row["日時"] = who, pc, now
    return row


def is_empty(row):
    return not any(row.get(k, "").strip() for k in EDITABLE) and not row.get("出す条件", "").strip()


# ------------------------------------------------------------------ 管理者
def check_admin(settings, password, name):
    """直せるのは管理者のパスワードを入れた人（名前も要る）。測定値を直す管理者モードと同じ設定を使う。"""
    if not str(name or "").strip():
        return False
    return str(password or "") == str((settings or {}).get("admin_password") or "")


# ------------------------------------------------------------------ 下書き・出す
def save_draft(draft_file, shared_file, numbers_and_rows):
    """下書きに入れる。始めたときの共有の日時を覚える（出すときの食い違い検出に使う）。"""
    drafts = load(draft_file)
    shared = load(shared_file)
    for n, row in numbers_and_rows.items():
        r = dict(row)
        r["元の行の日時"] = drafts[n]["元の行の日時"] if n in drafts else shared.get(n, {}).get("日時", "")
        drafts[n] = r
    save(draft_file, drafts, DRAFT_FIELDS)
    return drafts


def discard_draft(draft_file, numbers=None):
    drafts = load(draft_file)
    for n in (list(drafts) if numbers is None else numbers):
        drafts.pop(n, None)
    save(draft_file, drafts, DRAFT_FIELDS)


def publish(shared_file, history_file, draft_file, who, pc, now, numbers=None, force=()):
    """下書きを「みんなに出す」。numbers=出す番号（無ければ全部）。force=食い違っていても自分のを出す番号。
    返り値: {"published":[番号], "conflicts":[{"no","theirs","theirs_who","theirs_at","mine"}]}。
    共有のファイルは出す直前に読み直す（開いたあとに誰かが出した行を、黙って上書きしない）。"""
    drafts = load(draft_file)
    shared = load(shared_file)
    pick = sorted(drafts) if numbers is None else [n for n in numbers if n in drafts]
    published, conflicts, hist = [], [], []
    for n in pick:
        mine = drafts[n]
        theirs = shared.get(n)
        base_stamp = mine.get("元の行の日時", "")
        if theirs and theirs.get("日時", "") != base_stamp and n not in force:
            conflicts.append({"no": n, "theirs": theirs, "theirs_who": theirs.get("直した人", ""),
                              "theirs_at": theirs.get("日時", ""), "mine": mine})
            continue
        before = theirs or {k: "" for k in FIELDS}
        row = {k: mine.get(k, "") for k in FIELDS}
        row["直した人"], row["PC"], row["日時"] = who, pc, now
        for k in EDITABLE:
            if before.get(k, "") != row.get(k, ""):
                hist.append({"日時": now, "人": who, "PC": pc, "番号": n, "項目": k, "前": before.get(k, ""), "後": row.get(k, "")})
        if is_empty(row):
            shared.pop(n, None)                        # 全部元にもどした → 行を消す
        else:
            shared[n] = row
        published.append(n)
    if published:
        save(shared_file, shared)
        _append_history(history_file, hist)
        left = {n: r for n, r in drafts.items() if n not in published}
        save(draft_file, left, DRAFT_FIELDS)
    return {"published": published, "conflicts": conflicts}


def restore_to_base(shared_file, history_file, number, who, pc, now):
    """「アプリの元の文にもどす」: 行を消す（履歴には、消す前の各項目を残す）。"""
    shared = load(shared_file)
    row = shared.pop(number, None)
    if row is None:
        return False
    _append_history(history_file, [{"日時": now, "人": who, "PC": pc, "番号": number, "項目": k, "前": row.get(k, ""), "後": ""}
                                   for k in EDITABLE if row.get(k, "")])
    save(shared_file, shared)
    return True


def field_history(history_file, number):
    """その手順の履歴（古い順）。「前の文にもどす」の候補になる。"""
    return [h for h in load_history(history_file) if str(h.get("番号", "")).strip() == str(number)]


def effective(step_id, number, shared_rows, draft_rows=None):
    """この手順の今の見せ方。下書きがあれば下書きを優先（編集画面用）、無ければ共有の行。"""
    row = (draft_rows or {}).get(number) or (shared_rows or {}).get(number)
    return view(step_id, row)


def requests_path(settings=None, app_dir=None):
    return master_path(settings, app_dir, "はじめて手順_頼み.csv")


# 「ここを直してほしい」の頼み（管理者でなくても書ける）。先頭3列が 番号・日時・PC＝shared_sync が行ごとに合わせられる
REQ_FIELDS = ("番号", "日時", "PC", "頼んだ人", "頼み", "済")
MAX_REQ = 120


def load_requests(path):
    """[{番号(int), 日時, PC, 頼んだ人, 頼み, 済}] 古い順。無い・読めない行は飛ばす。"""
    p = Path(path)
    if not p.exists():
        return []
    try:
        text = _decode(p.read_bytes())
    except OSError:
        return []
    out = []
    for r in csv.DictReader(io.StringIO(text)):
        n = str(r.get("番号", "")).strip()
        if n.isdigit():
            d = {k: str(r.get(k, "") or "") for k in REQ_FIELDS}
            d["番号"] = int(n)
            out.append(d)
    return out


def _save_requests(path, rows):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(REQ_FIELDS)
        for r in rows:
            w.writerow([r.get(k, "") for k in REQ_FIELDS])
    tmp.replace(p)


def add_request(path, number, text, who, pc, when):
    """頼みを1行足す（消さない）。空・長すぎは ValueError。"""
    text = " ".join(str(text).split())
    if not text:
        raise ValueError("頼みの文が空です")
    if len(text) > MAX_REQ:
        raise ValueError("頼みは%d字までです（今 %d字）" % (MAX_REQ, len(text)))
    rows = load_requests(path)
    rows.append({"番号": int(number), "日時": when, "PC": pc, "頼んだ人": (who or "").strip(), "頼み": text, "済": ""})
    _save_requests(path, rows)
    return rows


def close_request(path, number, when, pc, by):
    """その番号の未済の頼みを全部「済」にする（行は残す）。直した件数を返す。"""
    rows = load_requests(path)
    k = 0
    for r in rows:
        if r["番号"] == int(number) and not r["済"]:
            r["済"] = "%s %s" % (when, by)
            k += 1
    if k:
        _save_requests(path, rows)
    return k


def open_requests(path):
    """{番号: [未済の頼み,…]}"""
    out = {}
    for r in load_requests(path):
        if not r["済"]:
            out.setdefault(r["番号"], []).append(r)
    return out


# ------------------------------------------------------------------ 本番の画面（easy_mode）が使う
# アプリが文をその場で作る手順（設計 §1-3）。題・文は作り直すので直せない。ひとこと・なぜ・写真だけ使う（差し込み式にするのは段5）
APP_MADE = ("axis_on", "axis_off", "jog_origin", "prog_select", "result", "summary", "view_result", "finish", "rz_plan",
            "start1", "start2", "ws_backlash", "cond_done", "ws_record", "measuring")


# アプリが文を作る手順のうち、「{軸}」のような差し込みの印を使って直せるもの（段5）。印の名前 → 説明
TEMPLATED = {
    "axis_on": {"軸": "使う軸（例: X軸・Y軸）"},
    "axis_off": {"測らない軸": "取り外しにする軸（例: Y軸）", "測る軸": "測る軸（例: X軸）"},
    "jog_origin": {"軸": "原点にもどす軸"},
    "prog_select": {"プログラム": "呼び出すプログラムの番号（例: O1000）"},
    "result": {"件数": "規格を超えた項目の件数"},
    "finish": {"保存先": "保存したフォルダとファイル名"},
}


def fill(text, values):
    """文の中の {印} を値に置き換える（印だけを置き換える。それ以外の { } はそのまま）。"""
    for k, v in (values or {}).items():
        text = text.replace("{" + k + "}", str(v))
    return text


def unknown_marks(step_id, texts):
    """使えない印（その手順に無い {…}）のリスト。"""
    import re
    ok = set(TEMPLATED.get(step_id, {}))
    return sorted({m for t in texts for m in re.findall(r"\{([^{}]*)\}", t) if m not in ok})


def overrides(step_id, row):
    """本番の画面に重ねる直した分。直していない項目は None / 空。
    {"title","lines","extra","why","photos","photo_first"}。アプリが作る文の手順では title / lines は使わない（None）。"""
    row = merge_variant(step_id, row) or {}
    own_lines = [x for x in _cells(row, "文", NLINES) if x]
    made = step_id in APP_MADE and step_id not in TEMPLATED          # 差し込み式の手順は、題・文も直せる
    return {"title": (row.get("題", "").strip() or None) if not made else None,
            "lines": (own_lines or None) if not made else None,
            "extra": [x for x in _cells(row, "ひとこと", NEXTRA) if x],
            "why": row.get("なぜ", "").strip() or None,
            "photos": [(n, caps) for n, caps in view(step_id, row)["photos"]],
            "photo_marks": view(step_id, row)["photo_marks"],
            "photo_first": row.get("先に出すもの", "").strip() == "写真"}


def load_for_run(settings=None, app_dir=None):
    """はじめてモードが流れに入るとき1回読む（その1回の作業のあいだは同じ文。測っている途中に変わらない）。
    戻り値: {手順の名前: 行}。読めなければ空（元の文で動く＝止まらない）。休み・番号なしは含めない。"""
    try:
        rows = load(master_path(settings, app_dir))
    except Exception:
        return {}
    from . import easy_step_numbers as N
    try:
        F.set_added_steps(added_specs(rows))           # 足した手順を並びに入れる（ホームにいるとき）
    except Exception:
        F.set_added_steps([])
    global _VARIANTS
    try:                                               # 型式別の版（いまの型式が当たるものを、画面に出すときに重ねる）
        vs = {}
        for n, r in sorted(rows.items()):
            vid = variant_id(n, r) if n >= 1001 and r.get("状態", "").strip() != "休み" else None
            if vid and variant_models(r):
                vs.setdefault(_t(vid), []).append((frozenset(variant_models(r)), r))
        _VARIANTS = vs
    except Exception:
        _VARIANTS = {}
    try:
        F.set_assignments(dest_overrides(rows))        # 作業標準などの出し先（直していなければ元のまま）
    except Exception:
        F.set_assignments({})
    try:
        from . import easy_words
        easy_words.set_overrides(card_overrides(rows))     # 直したカード（題・文）
    except Exception:
        pass
    out = {}
    for n, r in rows.items():
        sid = N.step_of(n)
        if sid and (sid in F.INDEX or sid in PAGE_BASE) and r.get("状態", "").strip() != "休み":
            out[sid] = r
    return out


def photo_file(photo_dir, name):
    """写真の名前 → ファイル（無ければ None）。名前に道（..）は許さない。"""
    if not name or "/" in name or "\\" in name or ".." in name:
        return None
    p = Path(photo_dir) / name
    if p.is_file():
        return p
    b = BUILTIN_PHOTO_DIR / name                      # アプリに入れてある写真（作業標準など）も名前で引ける（使い回し）
    return b if b.is_file() else None


BUILTIN_PHOTO_DIR = Path(__file__).resolve().parent / "help_images"


def builtin_photos():
    """アプリに入れてある作業標準の写真の名前（選ぶ画面に出す）。"""
    try:
        return sorted(p.name for p in BUILTIN_PHOTO_DIR.glob("ws_*") if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
    except OSError:
        return []


def photo_users(rows):
    """{写真の名前: [使っている手順の番号]}。行の写真1〜3と、組み込みの作業標準の手順が元から使う写真（ws_photo）。"""
    from . import easy_step_numbers as N
    out = {}
    for s in F.STEPS:
        ws = s.get("ws_photo")
        n = N.number(s["id"])
        if ws and n:
            for nm in builtin_photos():
                if Path(nm).stem == ws:
                    out.setdefault(nm, []).append(n)
    for n, r in sorted(rows.items()):
        for nm in _cells(r, "写真", NPHOTO):
            if nm:
                out.setdefault(nm, [])
                if n not in out[nm]:
                    out[nm].append(n)
    return out


# ------------------------------------------------------------------ 現場で足した手順（段3）
def parse_place(text):
    """'No.036 の前' → (36, '前')。読めなければ (None, '')。"""
    t = str(text or "").replace("の", " ").replace("No.", "").replace("no.", "").split()
    if len(t) >= 2 and t[0].isdigit() and t[1] in ("前", "後"):
        return int(t[0]), t[1]
    return None, ""


def format_place(number, side):
    return "No.%03d の%s" % (number, side)


def _new_dest(text):
    """新しい書き方（仲間=札）のときだけ組のリスト。今の札の書き方・読めないときは None（今の動き）。"""
    t = str(text or "").strip()
    if "=" in t or t == D.NEVER_WORD:
        return D.parse(t)
    return None


def dest_overrides(rows):
    """{手順の名前: 組のリスト}。名簿（F.ASSIGNABLE）の手順で「出す条件」が読めて、休みでない行だけ。"""
    from . import easy_step_numbers as N
    out = {}
    for n, r in rows.items():
        sid = N.step_of(n)
        if sid in F.ASSIGNABLE and str(r.get("出す条件", "")).strip() and r.get("状態", "").strip() != "休み":
            g = D.read_text(r.get("出す条件", ""))
            if g is not None:
                out[sid] = g
    return out


def added_specs(rows):
    """行（{番号: 行}）から、足した手順の仕様（easy_flow.set_added_steps に渡す）を作る。"""
    from . import easy_step_numbers as N
    out = []
    for n, r in sorted(rows.items()):
        if n < N.FIELD_START or r.get("足した手順の種類", "") not in F.ADDED_KINDS or not r.get("題", "").strip():
            continue
        an, side = parse_place(r.get("場所", ""))
        out.append({"number": n, "kind": r["足した手順の種類"], "anchor": N.step_of(an) if an else None, "side": side,
                    "tags": [t for t in r.get("出す条件", "").replace("、", ",").split(",") if t.strip() in F.ADDED_TAGS and t.strip()],
                    "dest": _new_dest(r.get("出す条件", "")),
                    "title": r["題"].strip(), "lines": [x for x in _cells(r, "文", NLINES) if x], "why": r.get("なぜ", "").strip(),
                    "state": r.get("状態", "").strip()})
    for sp in out:
        sp["tags"] = [t.strip() for t in sp["tags"]]
    return out


def next_added_number(*row_sets):
    from . import easy_step_numbers as N
    used = [n for rs in row_sets for n in rs] + [N.FIELD_START - 1]
    return max(used) + 1


def validate_added(row, rows_all):
    """足す手順の確かめ（出せない理由のリスト）。"""
    out = []
    if row.get("足した手順の種類", "") not in F.ADDED_KINDS:
        out.append("種類（やりました／見るだけ）を選んでください")
    if not row.get("題", "").strip():
        out.append("題が空です")
    if not row.get("なぜ", "").strip():
        out.append("「なぜ」が空です（手順には何のためかを書きます）")
    an, side = parse_place(row.get("場所", ""))
    from . import easy_step_numbers as N
    sid = N.step_of(an) if an else None
    if not side or sid is None or (sid not in F.INDEX and not any(k == an for k in rows_all)):
        out.append("入れる場所（どの手順の前・後か）を選んでください")
    elif sid == "home":
        out.append("ホームの前には入れられません")
    cond = str(row.get("出す条件", "")).strip()
    if "=" in cond or cond == D.NEVER_WORD:           # 新しい書き方（仲間=札）
        g = D.parse(cond)
        if g is None:
            out.append("決まっていない条件が入っています")
        elif D.never_matches(g):
            out.append("この出し先では、どんなときにも出ません")
        elif any("エリア" in x for x in g) and sid in F.INDEX and sid != "home" and F.INDEX[sid] + (0 if side == "前" else 1) <= F.INDEX["machine_in"]:
            out.append("エリアは「機械に入れる」（No.007）で決まります。それより前の手順には、エリアの出し先は付けられません")
        return out
    tags = [t for t in row.get("出す条件", "").replace("、", ",").split(",") if t.strip()]
    if len(tags) > 2:
        out.append("出す条件は2つまでです")
    if any(t.strip() not in F.ADDED_TAGS for t in tags):
        out.append("決まっていない条件が入っています")
    return out
