# -*- coding: utf-8 -*-
"""社内の仮モーターを「リストから選ぶ」ための中身（Qt なし）。

2026-12-13 利用者「仮モーターってどこで言うの？ 伝票番号と型式のどっちでも仮モーターになる。リストから選択できるように」。
それまでは、はじめてモードに言う所が無く、つないだあと機械の 2020 が製品と違えば黙って仮モーター扱いにしていた。

リストの元は、根拠つきの表（マスタ/モーター番号表.csv。`motor_capacity`）。容量は表の値だけを出し、無ければ「容量不明」
（番手からの推定はしない。2026-12-12 の決まり）。並べる順:
  1. 前に選んだ仮モーター（設定 `temp_motors_used`）
  2. 社内の号機の軸に入っているモーター（表のメモ「社内の機械: 40A:23号機Z/…」＝各号機の BASIC の 2020 と 2165）
  3. そのほか（表の全部）

設計: docs/仮モーターを選ぶ_設計_20261213.md
"""
from __future__ import annotations

import re

from . import motor_capacity, motor_rules, seiban_flow

RECENT_KEY = "temp_motors_used"
RECENT_MAX = 8
UNKNOWN_NO = "?"                # 「リストに無い・分からない」（つないで、機械の今の番号のまま測る）
HOUSE_MARK = "社内の機械:"


def _no(v) -> str:
    s = str(v or "").strip()
    return (s.lstrip("0") or "0") if s else ""


def house_axes(memo: str) -> list:
    """表のメモ「社内の機械: 40A:23号機Z/29号機A・20A:85号機X ／ …」→ ["23号機Z", "29号機A", "85号機X"]。無ければ []。"""
    s = str(memo or "")
    i = s.find(HOUSE_MARK)
    if i < 0:
        return []
    body = s[i + len(HOUSE_MARK):].split("／")[0]
    return re.findall(r"\d+号機[A-Z]", body)


def entry(row) -> dict:
    """表の1行 → リストの1件。"""
    model = row.get("モーター型式", "")
    return {"no": _no(row.get("モーター番号")), "model": model, "cap": row.get("容量", ""),
            "basis": row.get("根拠", ""), "voltage": seiban_flow.motor_voltage(model),
            "house": house_axes(row.get("メモ", "")), "alias": row.get("別名", "")}


def entries(rows) -> list:
    """表の行 → 番号のある件だけ（番号の若い順）。"""
    out = [entry(r) for r in rows if _no(r.get("モーター番号"))]
    return sorted(out, key=lambda e: (int(e["no"]) if e["no"].isdigit() else 10 ** 9, e["model"]))


def load(path=None) -> list:
    return entries(motor_capacity.load(path).rows)


def find(items, no) -> dict:
    """番号 → 1件。表に無い番号は、番号だけの件（型式・容量は不明）。UNKNOWN_NO・空は {}。"""
    k = _no(no)
    if not k or k == UNKNOWN_NO:
        return {}
    for e in items:
        if e["no"] == k:
            return dict(e)
    return {"no": k, "model": "", "cap": "", "basis": "", "voltage": "", "house": [], "alias": ""}


def label(e) -> str:
    """リストの1行「273　αiF4/5000　40A（200V）　社内: 23号機Z・29号機A ほか」。容量は表にあるものだけ。"""
    if not e:
        return ""
    cap = e.get("cap") or "容量不明"
    v = f"（{e['voltage']}）" if e.get("voltage") else ""
    house = e.get("house") or []
    tail = ""
    if house:
        tail = "　社内: " + "・".join(house[:3]) + (f" ほか{len(house) - 3}軸" if len(house) > 3 else "")
    return f"{e['no']}　{e.get('model') or '（型式の登録なし）'}　{cap}{v}{tail}"


def short(e) -> str:
    """帯や一文に入れる短い名前「αiF4/5000（273・40A）」。分からないときは「番号は機械のまま」。"""
    if not e:
        return "番号は機械のまま"
    bits = "・".join(x for x in (e.get("no"), e.get("cap")) if x)
    return f"{e.get('model') or 'モーター'}（{bits}）" if bits else (e.get("model") or "")


def _match(e, query) -> bool:
    q = motor_capacity.norm_model(query)
    if not q:
        return True
    hay = [motor_capacity.norm_model(e.get("model")), e.get("no", "")]
    hay += [motor_capacity.norm_model(a) for a in str(e.get("alias") or "").split("・") if a]
    hay += [h.upper() for h in e.get("house") or []]
    raw = str(query or "").strip().upper()
    return any(q in h for h in hay if h) or any(raw in h for h in (e.get("house") or []))


def sections(items, recent=(), query="", prefer_cap="", prefer_voltage="") -> list:
    """リストを段に分ける → [(見出し, [件…])]。空の段は出さない。
    prefer_cap（製品のモーターの容量。分かるときだけ）と同じ容量の件を、各段の中で先に並べる。"""
    items = [e for e in items if _match(e, query)]
    rec_nos = [_no(n) for n in (recent or [])]
    rec = [e for n in rec_nos for e in items if e["no"] == n]
    seen = {e["no"] for e in rec}
    house = [e for e in items if e["house"] and e["no"] not in seen]
    house.sort(key=lambda e: -len(e["house"]))             # 社内でよく入っているモーターを先に（273・293・255 など）
    seen |= {e["no"] for e in house}
    rest = [e for e in items if e["no"] not in seen]

    def order(lst):
        if not prefer_cap:
            return lst
        return sorted(lst, key=lambda e: (0 if e.get("cap") == prefer_cap and (not prefer_voltage or e.get("voltage") == prefer_voltage)
                                          else 1 if e.get("cap") == prefer_cap else 2))
    out = []
    if rec:
        out.append(("前に選んだ仮モーター", rec))
    if house:
        out.append(("社内の号機の軸に入っているモーター", order(house)))
    if rest:
        out.append(("そのほか（モーター番号表の全部）", order(rest)))
    return out


def remember(settings, no):
    """選んだ仮モーターを覚える（次は先頭の段に出る）。"""
    k = _no(no)
    if not k or k == UNKNOWN_NO:
        return
    try:
        cur = [_no(x) for x in (settings.get(RECENT_KEY) or []) if _no(x) and _no(x) != k]
        settings[RECENT_KEY] = ([k] + cur)[:RECENT_MAX]
    except Exception:
        pass


# ------------------------------------------------------------------ 号機の一覧（仮モーターを言ったとき）
def needs(products, motors) -> list:
    """製品ごとの「号機を絞る元」[{"kind","cap","voltage","model","temp"}]。
    motors は製品と同じ順の、選んだ仮モーター（find の戻り）か None（製品のモーターのまま）。
    仮モーターを言った製品は、仮モーターの容量・電圧・型式で絞る（容量不明なら絞らない）。"""
    out = []
    for i, p in enumerate(products):
        m = motors[i] if motors and i < len(motors) else None
        if m is None:
            out.append({"kind": p.get("kind") or "", "cap": p.get("cap") or "", "voltage": p.get("voltage") or "",
                        "model": p.get("motor") or "", "temp": False})
        else:
            out.append({"kind": p.get("kind") or "", "cap": m.get("cap") or "", "voltage": m.get("voltage") or "",
                        "model": m.get("model") or "", "temp": True})
    return out


def capable_units(controllers_list, need_list, rules=None) -> dict:
    """need_list を全部載せられる号機 → {"units": [号機…], "assign": {号機: [軸…]}, "notes": [規則の説明…]}。
    電圧が違う号機は容量を読み替える（400V 40A ＝ 200V の号機では 80A の軸）。容量が不明の製品は、空いている軸のどれでも。"""
    cands = []
    for c in controllers_list:
        cv = seiban_flow.controller_voltage(c)
        use, ok = [], True
        for n in need_list:
            cap, v = n.get("cap") or "", n.get("voltage") or ""
            if cap and v and cv and v != cv:
                eq = seiban_flow.equivalent_cap(cap, v, cv)
                if not eq:
                    ok = False
                    break
                cap = eq
            use.append(cap)
        if not ok:
            continue
        asg = seiban_flow.assign_axes(c, use)
        if asg is not None:
            cands.append((c, asg))
    used = []
    if rules is None:
        rules = motor_rules.load_rules(None)
    cands, used = motor_rules.apply(cands, [n.get("model") or "" for n in need_list], rules)
    units, assign = [], {}
    for c, axes in cands:
        u = str(c.unit)
        if u and u not in assign:
            units.append(u)
            assign[u] = list(axes)
    return {"units": units, "assign": assign, "notes": [str(r.get("説明") or "") for r in used if r.get("説明")]}


def needs_line(need_list) -> str:
    """一覧の上に出す1行「傾斜 仮モーター 40A・回転 製品のモーター 40A」。"""
    parts = []
    for n in need_list:
        who = "仮モーター" if n["temp"] else "製品のモーター"
        cap = n["cap"] or "容量不明"
        v = f"（{n['voltage']}）" if n.get("voltage") and n["cap"] else ""
        parts.append(f"{n['kind']} {who} {cap}{v}".strip())
    return "・".join(parts)
