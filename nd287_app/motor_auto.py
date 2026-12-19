# -*- coding: utf-8 -*-
"""モーターを自動で表（マスタ/モーター番号表.csv）に足す（Qt なし）。ゆうさん 2026-12-19「モーターの追加も自動にしたい」。

足す元は2つ（どちらも根拠つき。推測では足さない）:
  ① つないだ機械の各軸の 2020（モーター番号）と 2165（アンプ）の組 …… 根拠「機械」
  ② 特注Excel（製品データ）の、モーター型式・2020・2165 の組 …… 根拠「特注表」
図番・型式から、世代（αi-B / αi-D）・400V(HV)・ブレーキ・バッテリーレスは決まりで判定して、メモの列に残す（cautions.py と同じ決まり）。

決まり:
- 表に無い番号だけ足す。表に容量があり、機械・製品の値と食い違う時は、直さずに「食い違い」として返す（黙って直さない）。
- 手で足した行（根拠「利用者」）は、自動では一切変えない（食い違いも言わない）。
- 表に番号の行があって容量が空なら、根拠のある容量を入れる。
- DD の仮番号（553・417 など。モーター番号の表に載っていない特注モーターに入れる仮の番号）は足さない（skip_ids と、DD の製品の番号）。
"""
from __future__ import annotations

import re

from . import cautions, motor_capacity, seiban_flow

# 2165（アンプの最大電流）→ 容量。400V は HV の書き方（B-65270JA）。10・185・545 は 400V だけの値
AMP_COMMON = {"25": "20A", "45": "40A", "85": "80A", "365": "360A"}
AMP_200 = {"4": "4A", "165": "160A"}
AMP_400 = {"10": "10A", "185": "180A", "545": "540A"}


def capacity_for_2165(amr) -> str:
    k = str(amr or "").strip().split(".")[0].lstrip("0")
    return AMP_COMMON.get(k) or AMP_200.get(k) or AMP_400.get(k) or ""


def classify(part_no="", model="") -> list:
    """図番・型式から決まりで分かる事の短い文の一覧（メモに残す）。分からない事は書かない。"""
    out = []
    m = str(model or "")
    if re.search(r"HV", m, re.I):
        out.append("400V(HV)")
    if re.search(r"[-ー]\s*D\b", m, re.I) or re.search(r"αi\s*[A-Z]+[\d/]+.*-D\b", m):
        out.append("αi-D")
    elif re.search(r"-\s*B\b", m, re.I):
        out.append("αi-B世代" if not seiban_flow.is_dd_motor(m) else "DiS-B(なめらか補正が要る)")
    bs, _why = cautions.brake_state(part_no, m)
    if bs == "yes":
        out.append("ブレーキ付き")
    bl, _w, _x = cautions.battery_less_state(part_no, m)
    if bl:
        out.append("バッテリーレス")
    return out


def propose_from_machine(axes, unit="", skip_ids=()) -> list:
    """つないだ機械の軸 {名: {"motor_id","amr"}} → 提案の一覧。2020 と 2165 が両方読めた軸だけ。"""
    out, seen = [], {}
    for k, ax in sorted((axes or {}).items()):
        no = str((ax or {}).get("motor_id") or "").strip().lstrip("0")
        cap = capacity_for_2165((ax or {}).get("amr"))
        if not no or not cap or no in set(map(str, skip_ids)):
            continue
        if no in seen and seen[no] != cap:                  # 同じ番号で軸ごとに容量が違う → 決めつけない
            out = [p for p in out if p["モーター番号"] != no]
            seen[no] = None
            continue
        if seen.get(no, "x") is None:
            continue
        seen[no] = cap
        out.append({"モーター番号": no, "モーター型式": "", "容量": cap,
                    "根拠": "機械" + (f"（{unit}号機）" if unit else ""),
                    "メモ": f"軸{k}の 2020={no} と 2165={ax.get('amr')} の組（機械から読んだ）"})
    return out


def propose_from_products(products, skip_ids=()) -> list:
    """特注の索引（tokuchu.build_index の products）→ 提案。DD の製品と、仮番号は足さない。"""
    out, seen = [], {}
    skip = set(map(str, skip_ids))
    for p in products or []:
        if p.get("old"):
            continue
        for axis, slot in (p.get("axes") or {}).items():
            if any(s.get("dd") for s in slot.values()):
                continue
            main = slot.get("表") or slot.get("調整用") or next(iter(slot.values()), {})
            no = str((main.get("values") or {}).get("2020") or "").strip().split(".")[0].lstrip("0")
            amr = next((str(s.get("values", {}).get("2165")) for s in slot.values() if s.get("values", {}).get("2165")), "")
            cap = capacity_for_2165(amr)
            model = main.get("motor_name") or main.get("motor") or ""
            if not no.isdigit() or not cap or no in skip:
                continue
            if seen.get(no, cap) != cap:
                seen[no] = None
                out = [x for x in out if x["モーター番号"] != no]
                continue
            if seen.get(no, "x") is None:
                continue
            seen[no] = cap
            tag = classify("", model)
            out.append({"モーター番号": no, "モーター型式": model, "容量": cap, "根拠": "特注表",
                        "メモ": f"{p.get('model', '')} の {axis}（2020={no}・2165={amr}）" + ("／" + "・".join(tag) if tag else "")})
    return out


def propose_from_product_meta(meta, skip_ids=()) -> list:
    """製品データ（.prm）を読んだ結果 meta（seiban_flow.read_product_meta）→ 提案。
    モーター番号（2020）と 2165 がそろっていて、DD でない時だけ。図番・型式・電圧・検出器はメモに残す。"""
    m = meta or {}
    no = str(m.get("motor_id") or "").strip().split(".")[0].lstrip("0")
    cap = capacity_for_2165(m.get("amr"))
    why = f"2020={no}・2165={m.get('amr')}"
    if not cap and m.get("capacity_src") == "アンプ":          # 2165 が無い製品データは、データに明記のアンプ型式（Servo Amp Model）から
        cap, why = motor_capacity.norm_cap(m.get("capacity")), f"2020={no}・アンプ {m.get('amp_model')}"
    model = str(m.get("motor") or "")
    if not no.isdigit() or not cap or seiban_flow.is_dd_motor(model) or no in set(map(str, skip_ids)):
        return []
    tag = classify(m.get("motor_no", ""), model)
    bits = [f"図番 {m['motor_no']}" if m.get("motor_no") else "", f"検出器 {m['motor_det']}" if m.get("motor_det") else "",
            f"電圧 {m['voltage']}" if m.get("voltage") else "", "・".join(tag)]
    return [{"モーター番号": no, "モーター型式": model, "容量": cap, "根拠": "製品データ",
             "メモ": f"{m.get('model', '')}（{why}）" + "／".join(x for x in [""] + bits if x)}]


def dd_ids(products) -> set:
    """特注の索引で、DD の製品が使っている 2020（仮番号を含む）。表に足さない番号。"""
    ids = set()
    for p in products or []:
        for slot in (p.get("axes") or {}).values():
            if any(s.get("dd") for s in slot.values()):
                main = slot.get("表") or slot.get("調整用") or next(iter(slot.values()), {})
                no = str((main.get("values") or {}).get("2020") or "").strip().split(".")[0].lstrip("0")
                if no.isdigit():
                    ids.add(no)
    return ids


def apply(path, proposals) -> dict:
    """提案を表に足す。戻り値 {"added":[番号], "filled":[番号], "conflicts":[文], "backup": bool}。
    何も変わらなければ書かない（控えも作らない）。"""
    ver, rows, _h = motor_capacity.read(path)
    if not rows:
        ver, rows = motor_capacity.bundled()
    by_no = {}
    for r in rows:
        k = str(r.get("モーター番号", "")).lstrip("0")
        if k:
            by_no[k] = r
    added, filled, conflicts = [], [], []
    for p in proposals or []:
        no = p["モーター番号"]
        r = by_no.get(no)
        if r is None:
            row = {f: p.get(f, "") for f in motor_capacity.FIELDS}
            rows.append(row)
            by_no[no] = row
            added.append(no)
        elif motor_capacity.is_user_row(r):
            continue                                        # 手で入れた行（根拠「利用者」）は、自動では触らない
        elif not r.get("容量"):
            r["容量"], r["根拠"] = p["容量"], p["根拠"]
            r["メモ"] = "／".join(x for x in (r.get("メモ", ""), p.get("メモ", "")) if x)
            filled.append(no)
        elif motor_capacity.norm_cap(r["容量"]) != motor_capacity.norm_cap(p["容量"]):
            conflicts.append(f"モーター番号 {no}: 表は {r['容量']}（{r.get('根拠', '')}）／{p['根拠']}は {p['容量']}。表は直していません")
    if added or filled:
        motor_capacity.write(path, rows, ver, backup=True)
    return {"added": added, "filled": filled, "conflicts": conflicts}


def note(res) -> str:
    """画面に出す一文（何も無ければ ""）。"""
    parts = []
    if res.get("added"):
        parts.append(f"モーター番号表に {len(res['added'])} 件足しました（番号 {'・'.join(res['added'][:6])}）")
    if res.get("filled"):
        parts.append(f"容量が空だった {len(res['filled'])} 件に容量を入れました")
    if res.get("conflicts"):
        parts.append("表と食い違い（直していません）: " + "／".join(res["conflicts"][:3]))
    return "。".join(parts)
