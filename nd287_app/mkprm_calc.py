# -*- coding: utf-8 -*-
"""受注票 csv（パラメータ表\\csv\\26H50<伝票>.csv）から、フルクロ／セミクロの値を MKPRM と同じ式で出す（Qt なし・純関数）。

根拠（2026-12-25 会社PC側が MKPRM.xlsm の写し（12/14版）のマクロを読んだ結果。読むだけ・マクロは動かしていない）:
  ・フルかセミか: csv の「ﾌﾙｸﾛｰｽﾞ時ｴﾝｺｰﾀﾞ」が空ならセミクロ、入っていればフルクロ。
  ・フル（αAエンコ）と セミの式は下の compute() に1つずつ書いた。
  ・50015080 のセミ（12/23版）と フル（PB 50013490 と同じ値）で一致を確かめた（tests/test_mkprm_calc.py）。
出さないもの（式を確かめていない）: αA以外の検出器（RCN・αiCZ・高分解能など）のフル、設定単位が 0.001 以外、
  総減速比が 1/整数 以外、「特殊パラメータ登録」に行のある型式の 1825・1826・2017 など。→ 「分からない」とし、値は作らない。
会社の csv・.prm・MKPRM の中身は、このファイルにも試験にも入れない（式だけ）。
"""

import csv
from pathlib import Path
from fractions import Fraction

from . import semi_convert

ABSENT = "（行なし）"            # 計算の答えが「この番号の行を出さない」
NUMBERS = (1815, 1821, 2000, 2018, 2022, 2023, 2024, 2084, 2085, 2209)

ENC_KEY = "ﾌﾙｸﾛｰｽﾞ時ｴﾝｺｰﾀﾞ"


class Unknown(Exception):
    """csv から決められない（理由は文）。"""


def _base(name):
    s = str(name or "").strip()
    for pre, tag in (("回転軸", "回転"), ("傾斜軸", "傾斜")):       # 実物の項目名は「回転軸総減速比」の形（12-25 会社PCで確認）
        if s.startswith(pre) and len(s) > len(pre):
            return s[len(pre):], tag
    for suf in ("(回転)", "(傾斜)", "（回転）", "（傾斜）"):
        if s.endswith(suf):
            return s[: -len(suf)], suf[1:3]
    return s, ""


def read_rows(path):
    """csv（Shift-JIS・2列・1行1項目）→ [(名前, 値)]。読めなければ Unknown。"""
    try:
        text = Path(path).read_bytes().decode("cp932", errors="replace")
    except OSError as e:
        raise Unknown(f"csv が読めません（{e.__class__.__name__}）")
    rows = []
    for r in csv.reader(text.splitlines()):
        if r:
            rows.append((r[0].strip(), (r[1] if len(r) > 1 else "").strip()))
    return rows


def spec_from_rows(rows, kind="回転"):
    """項目名 → 値。同じ名前が (回転)(傾斜) と続く物は kind の方を取る（印が無ければ 1つ目=回転・2つ目=傾斜）。"""
    seen, out = {}, {}
    for name, val in rows:
        b, tag = _base(name)
        seen.setdefault(b, []).append((tag, val))
    for b, lst in seen.items():
        pick = None
        for tag, val in lst:
            if tag == kind:
                pick = val
        if pick is None:
            idx = 0 if kind == "回転" else 1
            pick = lst[idx][1] if len(lst) > idx else lst[0][1]
        out[b] = pick
    return out


def is_full(spec):
    """csv がフルクロの製品か（エンコーダ欄に何か入っている）。"""
    return bool(str(spec.get(ENC_KEY, "")).strip())


def _num(spec, key):
    try:
        return Fraction(str(spec.get(key, "")).strip().replace("'", ""))
    except (ValueError, ZeroDivisionError):
        return None


def _gear(spec):
    g = semi_convert.parse_gear(spec.get("総減速比", ""))
    if g is None or g.numerator != 1 or g.denominator < 1:
        raise Unknown("総減速比が 1/整数 の形ではありません")
    return int(g.denominator)


def _bits(s):
    return s


def compute(spec, mode):
    """mode は 'フル' / 'セミ'。戻り値 (values, unknown)。
    values  … {番号: 値 または ABSENT}（出せた物だけ）
    unknown … {番号: 理由}（出さなかった物）。値は作らない。"""
    values, unknown = {}, {}
    try:
        n = _gear(spec)
        u, d = _num(spec, "最小設定単位"), _num(spec, "最小検出単位")
        if u is None or d is None:
            raise Unknown("最小設定単位・最小検出単位が読めません")
        if u != Fraction(1, 1000) or d != Fraction(1, 1000):
            raise Unknown("最小設定単位・最小検出単位が 0.001 ではないため確かめていません")
        rot = str(spec.get("ﾓｰﾀ回転方向", "")).strip().upper()
        opt1 = str(spec.get("ｵﾌﾟｼｮﾝ1", "")).strip().upper()
        dock = str(spec.get("ﾊﾟﾗﾒｰﾀﾄﾞｯｸﾞ", "")).strip()
        if rot not in ("CW", "CCW"):
            raise Unknown("ﾓｰﾀ回転方向が読めません")
        if dock not in ("有", "無"):
            raise Unknown("ﾊﾟﾗﾒｰﾀﾄﾞｯｸﾞが読めません")
    except Unknown as e:
        return {}, {k: str(e) for k in NUMBERS}

    values[2022] = "111" if rot == "CW" else "-111"
    values[2023] = "8192"
    b5 = "1" if dock == "無" else "0"
    if mode == "セミ":
        values[1815] = "'00" + b5 + "0" + "00" + "0" + "0"
        L = Fraction(360 * 1000, n)
        if L.denominator != 1:
            unknown.update({k: f"モーター1回転のパルス数が割り切れません（1/{n}）" for k in (1821, 2084, 2085)})
        else:
            g = L / semi_convert.GEAR_DIV
            values[1821] = str(int(L))
            values[2084], values[2085] = str(g.numerator), str(g.denominator)
        values[2000] = "***0***0"
        values[2018] = ABSENT
        values[2024] = "12500"
        values[2209] = "*0******"
    elif mode == "フル":
        enc = str(spec.get(ENC_KEY, "")).strip()
        if not enc.startswith("αA"):
            why = f"αAエンコ以外の検出器（{enc or '空'}）のフルクロの式は確かめていません"
            for k in NUMBERS:
                if k not in (2022, 2023):
                    unknown[k] = why
            return values, unknown
        ppls = Fraction(12500, n)
        ppls = int(ppls + Fraction(1, 2))                   # 四捨五入
        if ppls > 32767:
            unknown.update({k: "位置パルス数が 32767 を超えます（式を確かめていません）" for k in (2000, 2023, 2024)})
            values.pop(2023, None)
        else:
            values[2024] = str(ppls)
            values[2000] = "***1***0"
        values[1815] = "'00" + b5 + "0" + "00" + "1" + "0"
        values[1821] = str(360000 // 8)                      # ×D（D=1）
        g = Fraction(360 * 1000, semi_convert.GEAR_DIV)      # 360÷設定単位×(CMR÷2) ／ 1,000,000（CMR=2）
        values[2084], values[2085] = str(g.numerator), str(g.denominator)
        values[2018] = "*******" + ("1" if rot == opt1 else "0")
        values[2209] = "*1******"
    else:
        raise ValueError(mode)
    return values, unknown


def compare(calc_values, calc_unknown, prm_values):
    """計算した値と本物の .prm（{番号: 値}）を番号ごとに比べる。
    戻り値 {番号: ('一致'|'不一致'|'分からない', 計算の値, 本物の値)}。"""
    out = {}
    for n in NUMBERS:
        if n in calc_unknown or n not in calc_values:
            out[n] = ("分からない", "", "")
            continue
        mine = calc_values[n]
        act = prm_values.get(n)
        act = None if act is None or str(act).strip() == "" else act
        if mine == ABSENT:
            ok = act is None
        else:
            ok = act is not None and semi_convert._same_value(mine, act)
        out[n] = ("一致" if ok else "不一致", mine, ABSENT if act is None else semi_convert._clean(act))
    return out


def _prm_mode(prm_values):
    from . import fanuc_param
    return fanuc_param.closed_loop_mode(prm_values.get(1815, ""), 1, 1)


def fill_units_from_prm(spec, prm_values):
    """古い csv は最小設定単位・最小検出単位が空。その時だけ、会社の .prm の 1013（設定単位）と 1820（CMR）から補う
    （検出単位 ＝ 設定単位 ÷ (CMR÷2)）。csv に値があればそのまま使う。読めなければ補わない（→ 分からない）。"""
    spec = dict(spec)
    if _num(spec, "最小設定単位") is not None and _num(spec, "最小検出単位") is not None:
        return spec
    u, _why = semi_convert._unit(prm_values.get(1013))
    cmr = semi_convert.to_number(prm_values.get(1820))
    if u is None or cmr is None or cmr <= 0:
        return spec
    spec["最小設定単位"] = str(float(u))
    spec["最小検出単位"] = str(float(u / (cmr / 2)))
    return spec


def derive(spec, prm_values):
    """会社の .prm（片方だけ在る）を土台に、もう片方（フル⇔セミ）の値を出す。

    使ってよい条件（2026-12-25 突き合わせ5,060組の結果から）: .prm と同じ側の計算が、出せた番号の全部で本物と一致した時だけ。
    1つでも不一致・出せない番号があれば、もう片方も作らない（値は作らず理由を返す）。
    戻り値 dict: ok / have（今の .prm の側）/ target（出す側）/ values / unknown / reason。"""
    mode = _prm_mode(prm_values)
    out = {"ok": False, "have": mode, "target": "", "values": {}, "unknown": {}, "reason": ""}
    if mode not in ("フル", "セミ"):
        out["reason"] = "会社の .prm の 1815 から、フルかセミか読めません"
        return out
    spec = fill_units_from_prm(spec, prm_values)
    vals, unk = compute(spec, mode)
    res = compare(vals, unk, prm_values)
    bad = [n for n, (r, _a, _b) in res.items() if r != "一致"]
    if bad:
        why = "・".join(f"{n}{'(不一致)' if res[n][0] == '不一致' else '(計算できない)'}" for n in bad)
        out["reason"] = f"会社の .prm の側（{mode}）の計算が本物と合いません: {why}"
        return out
    target = "セミ" if mode == "フル" else "フル"
    out["target"] = target
    if target == "フル" and not is_full(spec):
        out["reason"] = "csv がフルクロの製品ではありません（エンコーダ欄が空）"
        return out
    v2, u2 = compute(spec, target)
    out.update(ok=bool(v2) and not u2, values=v2, unknown=u2)
    if not out["ok"]:
        out["reason"] = "もう片方の側の一部が計算できません: " + "・".join(str(n) for n in (u2 or NUMBERS))
    return out
