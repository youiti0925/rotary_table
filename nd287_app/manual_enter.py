# -*- coding: utf-8 -*-
"""機械につながないとき、画面を見て手で打つための中身（Qt なし。2026-12-14 ゆうさん「画面にパラメータデータ出して手打ち、
プログラムは画面に出してそれを手打ち、ただサブプロ使う前提」。設計 /mnt/project-files/設計/接続する・しないで流れを分ける_設計_20261214.md 5・6章）。

ここは「何を出すか」を決めるだけ。画面（easy_mode）はこの結果を並べるだけにする。
- パラメータ: 製品データの値（{番号: 値}）→ 段つきの行。機械の今の値は読まない（つながないので）。
- プログラム: 測定プログラムの文字列 → 1本ずつの札（サブ → 本体の順。呼ばれる側が先に無いとアラームになるため）。
"""
from __future__ import annotations

import re

from . import fanuc, param_words

ZERO_NUMBERS = (1850, 1851, 1852)        # 測るあいだ 0 にする物（製品の軸ではバックラッシ補正などを 0 にして測る決まり）
RANGE_NUMBERS = (1320, 1321)             # 範囲（ソフトリミット）。初めは打たない
MOTOR_NUMBERS = (2020,)                  # モーター番号。変わるときは 2000 #1=0 → 電源入れ直し → のあと（2段階）
POWER_NUMBERS = (1815,)                  # 打ったあと電源の入れ直しが要る物（確かめてあるのは 1815 だけ。ほかは機械のアラーム PW0000 で分かる）

ZERO_WORDS = {1850: "グリッドシフト量（原点の位置のずらし）", 1851: "バックラッシ補正量（切りかえしの遊びを直す量）",
              1852: "高速送りのバックラッシ補正量"}
GROUP_ORDER = ("motor", "rest", "zero", "range")
GROUP_TITLE = {
    "motor": "モーター番号（モーターが違うときだけ。仮モーターのときは打たない）",
    "rest": "製品の値",
    "zero": "測るあいだ 0 にする物（今の値を右の欄に書き写してから 0 にします）",
    "range": "測れる範囲（初めは打たない）",
}


def _num(key):
    """キー（番号 / (番号, ラベル) / 'N01815'）→ (番号の整数 か None, ラベル)。"""
    label = ""
    if isinstance(key, tuple):
        key, label = key[0], str(key[1] or "")
    return param_words.number(key), label


def bits8(value):
    """ビットで持つ値（先頭に ' が付くことがある）を 8 桁の文字にする。8 桁でなければ ""。"""
    s = str(value or "").strip().lstrip("'")
    return s if re.fullmatch(r"[01*]{8}", s) else ""


def group_of(no):
    if no in ZERO_NUMBERS:
        return "zero"
    if no in RANGE_NUMBERS:
        return "range"
    if no in MOTOR_NUMBERS:
        return "motor"
    return "rest"


def param_rows(values, words=None, *, temp_motor=False):
    """打つ行。values={番号: 値}（製品データ）。戻り値 [{"no","label","value","bits","word","group","power"}]（段の順→番号の順）。
    temp_motor（仮モーター）のときはモーター番号の行を出さない（機械に付いているモーターの番号をそのまま使う）。
    測るあいだ 0 にする物は、製品の値でなく 0 を出す（今の値は人が機械で見て書き写す）。"""
    words = param_words.load() if words is None else words
    rows = []
    for key, val in (values or {}).items():
        no, label = _num(key)
        if no is None:
            continue
        g = group_of(no)
        if g == "motor" and temp_motor:
            continue
        rows.append({"no": no, "label": label, "value": "0" if g == "zero" else str(val).strip().lstrip("'"),
                     "bits": "" if g == "zero" else bits8(val), "word": param_words.word(words, no) or ZERO_WORDS.get(no, ""),
                     "group": g, "power": no in POWER_NUMBERS})
    for z in ZERO_NUMBERS:                                  # 製品データに無くても、0 を確かめる行は出す（機械に入っている補正を消し忘れない）
        if not any(r["no"] == z for r in rows):
            rows.append({"no": z, "label": "", "value": "0", "bits": "", "group": "zero", "power": False,
                         "word": param_words.word(words, z) or ZERO_WORDS[z]})
    rows.sort(key=lambda r: (GROUP_ORDER.index(r["group"]), r["no"], r["label"]))
    return rows


def param_summary(rows):
    """画面の下に出す一行: 全部で何件・段ごとの件数・電源の入れ直し。"""
    n = {g: sum(1 for r in rows if r["group"] == g) for g in GROUP_ORDER}
    out = f"全部で {len(rows)} 件"
    if any(r["power"] for r in rows):
        out += "。1815 を打ったあとは、電源の入れ直しが要ります"
    return out


# ------------------------------------------------------------------ プログラム

def split_programs(text):
    """測定プログラムの文字列 → [{"number","title","lines"}]（書かれた順。% は除く）。lines は EOB を除いた1ブロックずつ。"""
    progs, cur = [], None
    for raw in str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw.strip()
        if not line or line == "%":
            continue
        m = re.match(r"O(\d+)(.*)", line)
        if m:
            cur = {"number": int(m.group(1)), "title": m.group(2).strip("() "), "lines": []}
            progs.append(cur)
            continue
        if cur is not None:
            cur["lines"].append(line)
    return progs


def program_cards(plan):
    """プログラム計画（wizard_programs.make_plan の結果）→ 打つ札。サブ（呼ばれる側）→ 本体の順。
    戻り値 [{"number","title","lines","role","label","text"}]。plan にプログラムが無ければ []。"""
    cards = []
    for p in (plan or {}).get("programs") or []:
        labels = p.get("lines") or {}
        mains = {int(s["number"]) for s in (plan.get("slots") or []) if s.get("role") != "sub"}
        for pr in split_programs(p.get("text") or ""):
            role = "main" if pr["number"] in mains else "sub"
            cards.append(dict(pr, role=role, label=str(labels.get(pr["number"]) or ""),
                              text="\n".join(pr["lines"])))
    cards.sort(key=lambda c: (c["role"] == "main", c["number"]))
    seen, out = set(), []
    for c in cards:                                         # 再現性のサブは本体が2本あっても1回だけ
        if c["number"] in seen:
            continue
        seen.add(c["number"])
        out.append(c)
    return out


def program_totals(cards, mcode="M80"):
    """(本数, 行数, 測る点の数)。測る点の数は、完了信号（M80 など）を数えて、サブの呼び出し（M98 P… L…）を展開した数。"""
    return len(cards), sum(len(c["lines"]) for c in cards), count_points(cards, mcode)


def count_points(cards, mcode="M80"):
    subs = {c["number"]: c["lines"] for c in cards if c["role"] == "sub"}

    def count(lines, depth=0):
        total = 0
        for l in lines:
            m = re.match(r"M98P(\d+)L(\d+)", l.replace(" ", ""))
            if m and depth < 4:
                total += count(subs.get(int(m.group(1)), []), depth + 1) * int(m.group(2))
            elif l.replace(" ", "") == mcode:
                total += 1
        return total
    mains = [c for c in cards if c["role"] == "main"]
    return sum(count(c["lines"]) for c in mains)


def manual_settings(settings, *, axis="", mcode=""):
    """手で打つ形で作るときの設定: 分割もサブにする（軸と完了信号は、人が選んだ物を使う）。"""
    s = dict(settings or {}, fanuc_division_subs=True)
    if axis:
        s["fanuc_axis"] = str(axis).strip().upper()[:1]
    if mcode:
        s["fanuc_mcode"] = str(mcode).strip().upper()
    return s


def mcode_ok(text):
    """完了信号の M コードとして使える書き方か（M と数字）。"""
    return bool(re.fullmatch(r"M\d{1,4}", str(text or "").strip().upper()))
