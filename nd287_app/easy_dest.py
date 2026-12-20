# -*- coding: utf-8 -*-
"""手順を「どれに出すか」（出し先）の部品（Qt なし・easy_flow を読まない。2026-12-15 設計 §2）。

札を「仲間」に分け、仲間の中でチェックした札は「または」・仲間どうしは「かつ」。組を「または」で MAX_GROUPS まで。
自由な式・「でないとき」は作らない（仲間は閉じているので、残りの札にチェックすれば同じ）。
書き方（マスタ/はじめて手順.csv の「出す条件」列）: `測るもの=傾斜+縦置き回転;道=つなぐ+つながない | 軸の数=2軸`
  `;`=かつ・`+`=または・`|`=組の区切り・`出さない`=どこにも出さない・空/`いつも`=いつも。
今の札（easy_flow.ADDED_TAGS）の書き方（`傾斜を測るとき,機械につなぐ道`）は easy_flow 側で今までどおり読む。
"""
from __future__ import annotations

MAX_GROUPS = 3
ALWAYS = [{}]          # 組が1つで中身が空＝いつも
NEVER = []             # 組が無い＝どこにも出さない
NEVER_WORD = "出さない"
ALWAYS_WORD = "いつも"


def _tilt(c):
    return bool(c.get("tilt"))


def _vertical(c):
    return not _tilt(c) and bool(c.get("vertical"))


def _kind(c):
    return c.get("cond_kind") or ""


# 仲間 = (キー名, [(札, 当たる式)])。1つの作業は「測るもの」「軸の数」「道」「回」でちょうど1つの札に当たる（試験が見る）。
# 「測り方」だけ、両方を測るとき（one）は2つに当たる。
FACETS = [
    ("測るもの", [("傾斜", _tilt),
                  ("横置き回転", lambda c: not _tilt(c) and not c.get("vertical")),
                  ("縦置き回転", _vertical)]),
    ("軸の数", [("1軸", lambda c: not c.get("axis_other")),
                ("2軸", lambda c: bool(c.get("axis_other")))]),
    ("道", [("つなぐ", lambda c: not c.get("skip_machine") and not c.get("drive_unit")),
            ("つながない", lambda c: bool(c.get("skip_machine")) and not c.get("drive_unit")),
            ("駆動装置", lambda c: bool(c.get("drive_unit")))]),
    ("測り方", [("分割", lambda c: _kind(c) in ("division", "one", "")),
                ("再現性", lambda c: _kind(c) in ("repeat", "one"))]),
    # 駆動装置のエリア: 「機械に入れる」(No.007)で決まる＝それより前の手順には付けられない（validate が知らせる）。駆動装置でないときはどれにも当たらない
    ("エリア", [("中間分割1", lambda c: c.get("drive_area") == "中間分割1"),
                ("中間分割2", lambda c: c.get("drive_area") == "中間分割2"),
                ("中間分割縦", lambda c: c.get("drive_area") == "中間分割縦")]),
    # 検出器: ctx["detector"]（easy_mode が host.chosen_kind() から入れる。「フル…」ならフル・それ以外（未選択も）はセミ）
    ("検出器", [("セミ", lambda c: c.get("detector") != "フル"),
                ("フル", lambda c: c.get("detector") == "フル")]),
    ("回", [("最初の1回", lambda c: (c.get("rz_unit") or 1) < 2 and not c.get("rz_pos")),
            ("2回目以降", lambda c: not ((c.get("rz_unit") or 1) < 2 and not c.get("rz_pos")))]),
]
FACET_NAMES = [f for f, _ in FACETS]
MODEL = "型式"          # 閉じていない仲間: 札は人が打つ型式（前から一致・大文字小文字は区別しない）。ctx["model"] と比べる
_BY = {f: dict(labels) for f, labels in FACETS}

# 今の札（easy_flow.ADDED_TAGS）→ （仲間, 札の集まり）。試験が全部の ctx で今の式と同じ答えか見る
OLD_TAGS = {
    "傾斜を測るとき": ("測るもの", frozenset({"傾斜"})),
    "回転を測るとき": ("測るもの", frozenset({"横置き回転", "縦置き回転"})),
    "2軸のとき": ("軸の数", frozenset({"2軸"})),
    "機械につなぐ道": ("道", frozenset({"つなぐ"})),
    "つながない道": ("道", frozenset({"つながない"})),
    "駆動装置のとき": ("道", frozenset({"駆動装置"})),
    "駆動装置でないとき": ("道", frozenset({"つなぐ", "つながない"})),
    "分割を測るとき": ("測り方", frozenset({"分割"})),
    "再現性を測るとき": ("測り方", frozenset({"再現性"})),
    "その製品で最初の1回だけ": ("回", frozenset({"最初の1回"})),
}


def labels_of(facet):
    return [l for l, _ in dict(FACETS)[facet]]


def parse(text):
    """書き方 → 組のリスト。ALWAYS/NEVER も返す。読めない（知らない仲間・札・組が多すぎ）は None。"""
    t = str(text or "").strip()
    if not t or t == ALWAYS_WORD:
        return [dict()]
    if t == NEVER_WORD:
        return []
    if "=" not in t:
        return None
    groups = []
    for part in t.split("|"):
        g = {}
        for item in part.split(";"):
            item = item.strip()
            if not item:
                continue
            if "=" not in item:
                return None
            f, v = item.split("=", 1)
            f = f.strip()
            if f == MODEL and f not in g:
                ms = frozenset(x.strip().upper() for x in v.split("+") if x.strip())
                if not ms:
                    return None
                g[f] = ms
                continue
            if f not in _BY or f in g:
                return None
            ls = frozenset(x.strip() for x in v.split("+") if x.strip())
            if not ls or any(x not in _BY[f] for x in ls):
                return None
            if ls != frozenset(_BY[f]):            # 全部にチェック＝どれでも＝仲間を書かないのと同じ
                g[f] = ls
        groups.append(g)
    if not groups or len(groups) > MAX_GROUPS:
        return None
    return groups


def format(groups):
    """組のリスト → 書き方（parse の逆。仲間の並びは FACETS の順・札も FACETS の順）。"""
    if groups is None:
        return ""
    if not groups:
        return NEVER_WORD
    parts = []
    for g in groups:
        items = []
        for f, labels in FACETS:
            if f in g and g[f]:
                items.append("%s=%s" % (f, "+".join(l for l, _ in labels if l in g[f])))
        if g.get(MODEL):
            items.append("%s=%s" % (MODEL, "+".join(sorted(g[MODEL]))))
        parts.append(";".join(items))
    if all(not p for p in parts):
        return ALWAYS_WORD
    return " | ".join(p for p in parts if p) if all(parts) else ALWAYS_WORD


def _match(f, ls, c):
    if f == MODEL:
        m = str(c.get("model") or "").strip().upper()
        return bool(m) and any(m.startswith(p) for p in ls)
    return any(_BY[f][l](c) for l in ls)


def evaluate(groups, ctx):
    c = ctx or {}
    for g in groups or []:
        if all(_match(f, ls, c) for f, ls in g.items()):
            return True
    return False


def never_matches(groups):
    """どの ctx でも出ない（組が無い・または全部の組が同じ仲間で札が重ならないなど）。仲間の全部の札の組み合わせで確かめる。"""
    import itertools
    if not groups:
        return True
    keys = [f for f, _ in FACETS]
    for combo in itertools.product(*[[l for l, _ in labels] for _, labels in FACETS]):
        pick = dict(zip(keys, combo))
        for g in groups:
            if all(pick[f] in ls for f, ls in g.items() if f != MODEL):
                return False
    return True


def label(groups):
    """画面に出す文（流れ図の箱・編集画面）。"""
    if not groups:
        return "どこにも出さない"
    outs = []
    for g in groups:
        items = []
        for f, labels in FACETS:
            if f in g:
                items.append("・".join(l for l, _ in labels if l in g[f]))
        if g.get(MODEL):
            items.append("型式 " + "・".join(sorted(g[MODEL])))
        outs.append("かつ".join(items) if items else "いつも")
    if "いつも" in outs:
        return "いつも"
    return "／または ".join(outs)


def from_old_tags(tags):
    """今の札（1〜2つ）→ 組のリスト。知らない札があれば None。同じ仲間の札が2つなら重ねる（かつ＝共通部分。今の動きと同じ）。"""
    g = {}
    for t in tags:
        t = t.strip()
        if not t or t == ALWAYS_WORD:
            continue
        if t not in OLD_TAGS:
            return None
        f, ls = OLD_TAGS[t]
        g[f] = (g[f] & ls) if f in g else ls
        if not g[f]:
            return []
    return [g]


def to_old_tags(groups):
    """組のリスト → 今の札の書き方（今の版でも同じに読める形）。2つまでで言い換えられなければ None。"""
    if groups is None or len(groups) != 1:
        return None
    g = groups[0]
    if not g:
        return []
    if MODEL in g:
        return None
    tags = []
    for f, ls in g.items():
        hit = [t for t, (ff, l2) in OLD_TAGS.items() if ff == f and l2 == ls]
        if not hit:
            return None
        tags.append(hit[0])
    return tags if len(tags) <= 2 else None


def store_text(groups):
    """CSV に書く文字。今の札で言える物は今の書き方（古い版でも読める）、それ以外は新しい書き方。"""
    old = to_old_tags(groups)
    if old is not None:
        return ",".join(old) if old else ALWAYS_WORD
    return format(groups)


def read_text(text):
    """CSV の「出す条件」→ 組のリスト（新旧どちらの書き方も読む）。読めなければ None。"""
    t = str(text or "").strip()
    if "=" in t or t in (NEVER_WORD,):
        return parse(t)
    return from_old_tags([x for x in t.replace("、", ",").split(",") if x.strip()])
