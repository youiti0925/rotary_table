# -*- coding: utf-8 -*-
"""型式ごとの登録を1枚で見る（2026-12-12 操作性の案 11。Qt なし・読むだけ）。

登録が無いことは、流れの途中（測り始めてから）で分かっていた。型式を1つ入れると、回転・傾斜 × 3つの種類の
登録の有無と、測る予定・型式の標準の製品データを、1枚の表にする。「まだ」のますは、押すとその型式の登録へ進める。
"""
from . import kind_conditions as K
from . import kind_runtime as KR

AXES = (("回転", False), ("傾斜", True))


def overview(table, model, standard=None):
    """{"model", "rows":[{"axis","tilt","cells":[{"kind","label","names":[…],"done"}]}], "plan":[文], "standard":文,
        "empty":[(軸, 種類)…]}。names は登録されている条件の名前（標準は「標準」）。"""
    model = str(model or "").strip()
    out = {"model": model, "rows": [], "plan": [], "standard": "", "empty": []}
    if not model:
        return out
    for axis, tilt in AXES:
        cells = []
        for kind in K.KINDS:
            names = []
            if KR.kinds_for(table, model, tilt) and kind in K.kinds_of(table, model, tilt):
                names = [n or "標準" for n in K.variants_of(table, model, tilt, kind)]
            cells.append({"kind": kind, "label": KR.label(kind), "names": names, "done": bool(names)})
            if not names:
                out["empty"].append((axis, kind))
        out["rows"].append({"axis": axis, "tilt": tilt, "cells": cells})
        pl = K.find_plan(table, model, tilt)
        if pl:
            full, semi = pl.get("フルで測る") or "", pl.get("セミで測る") or ""
            sk = pl.get("セミの種類") or ""
            txt = "　".join(x for x in (f"フル: {full}" if full else "", f"セミ: {semi}" + (f"（{KR.label(sk)}）" if sk else "") if semi else "") if x)
            own = any(str(r.get("型式") or "").strip().upper() == model.upper() and str(r.get("回転/傾斜") or "").strip() == axis
                      and (r.get("フルで測る") or r.get("セミで測る")) for r in (table.get("plan") or []))
            out["plan"].append(f"{axis}: {txt}" + ("" if own or not tilt else "（傾斜の予定は空なので、回転と同じ）"))
        else:
            out["plan"].append(f"{axis}: 登録なし（今までどおり1回測ります）")
    if standard:
        out["standard"] = str(standard)
    return out


def summary_line(ov):
    """「回転 3／3・傾斜 1／3 登録済み」のような1行。"""
    parts = []
    for r in ov.get("rows") or []:
        n = sum(1 for c in r["cells"] if c["done"])
        parts.append(f"{r['axis']} {n}／{len(r['cells'])}")
    return "　".join(parts) + " 登録済み" if parts else ""
