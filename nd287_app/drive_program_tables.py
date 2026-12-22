# -*- coding: utf-8 -*-
"""駆動装置の測定プログラム番号の表（Qt なし。2026-12-20 ゆうさんが写真3枚で教えた表を読み起こしたもの）。
ゆうさん「プログラムはやる時までに準備して・アプリとしてできるように」→ 制御装置に入っているプログラムの番号を、人が表を見て探さず、
アプリがエリアと条件から決める・選び肢に出す。写真: /mnt/project-files/駆動装置_写真_20261220/（読み起こしと読めなかった所は docs/駆動装置プログラム_写真の読み起こし_20261220.md）。

- 中間分割1: 「分割測定 TPCワークNo.表」。型式ごとに A表・B表のワークNo と ホイール歯数。
- 中間分割2: 「分割測定 ワークNo.表」。ホイール歯数・乗数・測定枚数ごとに A・B のワークNo。
- 中間分割縦: 「駆動装置TPC2 プログラム早見表」。ウォーム1条／2条・歯数・全歯測定／2枚毎測定・CW／CCW ごとのプログラム番号。
ワークNo／プログラム番号を同じ番号として扱う（ゆうさんが「エリアごとのプログラム番号」の答えとしてこの3枚を渡した）。**読めない所は入れていない**（推測しない）。
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------- 中間分割縦（写真3）
# ウォーム1条: 歯数 → (全歯CW, 全歯CCW, 2枚毎CW, 2枚毎CCW)
VERT_1 = {40: (100, 110, 200, 210), 45: (101, 111, 201, 211), 60: (102, 112, 202, 212), 72: (103, 113, 203, 213),
          80: (104, 114, 204, 214), 90: (105, 115, 205, 215), 120: (106, 116, 206, 216), 144: (107, 117, 207, 217),
          180: (108, 118, 208, 218)}
VERT_1_EDIT = (500, 510, 600, 610)                 # 「編集用」の行
# ウォーム2条（2枚毎測定は 60・72・90 だけ。「−」は無い）
VERT_2 = {60: (300, 310, 400, 410), 72: (301, 311, 401, 411), 90: (302, 312, 402, 412),
          44: (303, 313, None, None), 45: (304, 314, None, None)}      # 44・45 は写真の字が読みにくい（要確認。docs 参照）
VERT_2_EDIT = (700, 710, 800, 810)
UNSURE_TEETH_2 = (44, 45)       # 写真3のウォーム2条の歯数「44」「45」は字がかすんで読み切れない。画面には「要確認」と出し、自動では選ばない

# ---------------------------------------------------------------- 中間分割2（写真2）: (ホイール歯数, 乗数, 測定枚数) → (A, B)
MID2 = [
    (36, 1, 36, 101, 105), (60, 1, 30, 60, 6), (60, 1, 60, 160, 106), (72, 1, 36, 72, 27), (72, 1, 72, 172, 127),
    (72, 2, 36, 36, 63), (90, 1, 45, 90, 9), (90, 2, 45, 45, 54), (24, 1, 24, 190, 109), (48, 1, 48, 84, 48),
    (108, 1, 108, 431, None), (108, 1, 54, 432, None), (90, 1, "36(12等分)", 12, None), (90, 2, "36(12等分)", 212, None),
]
# 120歯・乗数1・120枚は A・B とも「3000」と手書き（A は線で消した跡）。手書きの 3000 は番号として使わない（12-22 決め）。
# この歯数のプログラムは、中間分割縦の早見表（ウォーム1条 歯数120: 全歯 CW 106／CCW 116）から取る＝上の VERT_1[120]

# ---------------------------------------------------------------- 中間分割1（写真1）: 型式 → (A表, B表, ホイール歯数)
_M72 = (72, 27, 72)
MID1 = {
    "RBA-250": _M72, "RBA-320": _M72, "RBA-400": _M72, "RBA-500": _M72,
    "RC-250": (36, 63, 72), "RC-300": (45, 54, 90), "RC-400": (45, 54, 90), "RC-500": (90, 9, 90),
    "RN-100": (101, 105, 36), "RN-150": _M72, "RN-200": _M72, "RN-250": _M72, "RN-300": _M72,
    "RNA-160": _M72, "RNA-200": _M72, "RNA-250": _M72, "RNA-320": _M72,
    "RNCM-251": _M72, "RNCM-301": _M72, "RNCM-401": _M72, "RNCM-501": _M72, "RNCV-401": _M72,
    "RUA-251": _M72, "RUA-301": _M72, "RUA-400": _M72, "RUA-500": (90, 9, 90),
    "THNC-251": _M72, "THNC-301": _M72,
    "TN-101": (60, 6, 60), "TN-131": (60, 6, 60), "TN-161": (60, 6, 60), "TN-320": _M72, "TTNC-102": (60, 6, 60),
}
MID1_NO_WORK = {"RZ-161": 60, "RZ-201": 72}         # ワークNo が「***」（無い）の型式: ホイール歯数だけ
MID1_EXTRA = [("全歯数検査", 160, 106, 60), ("全歯数検査", 172, 127, 72), ("全歯数検査", 190, 109, 90),
              ("2条ウォームの場合", 36, 63, 72), ("2条ウォームの場合", 45, 54, 90)]

# ---------------------------------------------------------------- 機種別（写真3の下の表。メイン/サブ）
MODEL_MAIN = [("TBS 回転", "W11", ()), ("RT1-432 回転", "W106", ()), ("TBS-160 傾斜", "W600", ("W200", "W210", "W201", "W211")),
              ("RG シリーズ", "W0010", ()), ("RTH-423", "W0004", ())]


def _dir(i):
    return ("全歯測定 CW", "全歯測定 CCW", "2枚毎測定 CW", "2枚毎測定 CCW")[i]


def seed_rows():
    """マスタ/駆動装置プログラム.csv に初めから入れる行 [{"area","number","cond"}]（エリア・番号が同じなら条件の文は後ろを採る）。"""
    out = []
    for teeth, nums in VERT_1.items():
        for i, n in enumerate(nums):
            out.append({"area": "中間分割縦", "number": n, "cond": f"ウォーム1条 歯数{teeth} {_dir(i)}"})
    for i, n in enumerate(VERT_1_EDIT):
        out.append({"area": "中間分割縦", "number": n, "cond": f"ウォーム1条 編集用 {_dir(i)}"})
    for teeth, nums in VERT_2.items():
        for i, n in enumerate(nums):
            if n is not None:
                out.append({"area": "中間分割縦", "number": n,
                            "cond": f"ウォーム2条 歯数{teeth} {_dir(i)}" + ("（歯数 要確認）" if teeth in UNSURE_TEETH_2 else "")})
    for i, n in enumerate(VERT_2_EDIT):
        out.append({"area": "中間分割縦", "number": n, "cond": f"ウォーム2条 編集用 {_dir(i)}"})
    for teeth, mult, cnt, a, b in MID2:
        for tbl, n in (("A", a), ("B", b)):
            if n is not None:
                out.append({"area": "中間分割2", "number": n, "cond": f"歯数{teeth} 乗数{mult} {cnt}枚 {tbl}"})
    groups = {}
    for model, (a, b, teeth) in MID1.items():
        groups.setdefault((a, b, teeth), []).append(model)
    for (a, b, teeth), models in groups.items():
        for tbl, n in (("A", a), ("B", b)):
            out.append({"area": "中間分割1", "number": n, "cond": f"歯数{teeth} {tbl}表（" + "・".join(models) + "）"})
    for name, a, b, teeth in MID1_EXTRA:
        for tbl, n in (("A", a), ("B", b)):
            out.append({"area": "中間分割1", "number": n, "cond": f"歯数{teeth} {tbl}表（{name}）"})
    seen, rows = {}, []
    for r in out:                                           # 同じ（エリア，番号）は条件を「／」でつなぐ（表どうしで番号がかぶる所がある）
        k = (r["area"], r["number"])
        if k in seen:
            if r["cond"] not in seen[k]["cond"]:
                seen[k]["cond"] += "／" + r["cond"]
        else:
            seen[k] = dict(r)
            rows.append(seen[k])
    return rows


def teeth_of(cond):
    """条件の文から「歯数N」のNを取る（無ければ None）。"""
    m = re.search(r"歯数(\d+)", str(cond or ""))
    return int(m.group(1)) if m else None


def vertical(teeth, worm=1, every2=False, direction="CW"):
    """中間分割縦のプログラム番号。無い組み合わせは None（推測しない）。"""
    if int(worm) == 2 and int(teeth) in UNSURE_TEETH_2:       # 写真で読み切れない歯数（ゆうさんの答え待ち）は自動で決めない
        return None
    row = (VERT_1 if int(worm) == 1 else VERT_2).get(int(teeth))
    if not row:
        return None
    return row[(2 if every2 else 0) + (1 if str(direction).upper() == "CCW" else 0)]


def mid2(teeth, mult, count, table="A"):
    """中間分割2のワークNo（A／B）。無ければ None。"""
    for t, m, c, a, b in MID2:
        if (t, m) == (int(teeth), int(mult)) and str(c) == str(count):
            return a if str(table).upper() == "A" else b
    return None


def mid1(model, table="A"):
    """中間分割1のワークNo（型式から。A表／B表）。型式は前方一致（RBA-250 など）。無い・***の型式は None。"""
    m = str(model or "").strip().upper()
    for k, (a, b, _t) in MID1.items():
        if m.startswith(k):
            return a if str(table).upper() == "A" else b
    return None
