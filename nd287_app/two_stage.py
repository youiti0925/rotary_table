"""モーター番号（2020）を書き換える2段階書込の「1段目」を作る部品（通常画面とはじめてモードで同じものを使う）。

機械の今の 2020 と、plan（param_build.prepare の結果）の 2020 が**違う**ときだけ 1段目になる。
1段目の中身は 2020 と DGPR（settings の motor_zero_param の motor_zero_bit 番）だけ。
機械の控え（raw）の行から、値だけその場で置換して作る（他のビットは機械の今のまま）。
サーボの値（2021〜）は DGPR で機械が標準値に上書きするので、ここでは書かない（電源を入れ直したあとの2段目で書く）。
"""
from . import fanuc_param

MOTOR_ID_PARAM = 2020


def stage1_plan(raw, plan, settings, labels_only=None):
    """1段目か調べる。1段目なら (1段目の plan, 説明) を返す。違えば None。
    labels_only を渡すと、その軸の名前（"A4" など）の 2020 だけを対象にする（ほかの軸の 2020 は書かない）。"""
    if plan.get("fmt") != "fanuc":
        return None
    changed = []
    for (num, lab, old, new) in fanuc_param.diff(raw, plan["newtext"]):
        n = str(num).strip().lstrip("Nn")
        if n.isdigit() and int(n) == MOTOR_ID_PARAM and old is not None and new is not None:
            if labels_only is None or lab in labels_only:
                changed.append((lab, old, new))
    if not changed:
        return None
    zp = str(settings.get("motor_zero_param", "2000"))
    zb = int(settings.get("motor_zero_bit", 1))
    text, rows, labels, cant = raw, [], [], []
    for lab, old, new in changed:
        text, ok = fanuc_param.set_value(text, MOTOR_ID_PARAM, new, lab)
        if not ok:
            cant.append(f"N{MOTOR_ID_PARAM:05d} {lab or '-'}")
            continue
        rows.append((f"{MOTOR_ID_PARAM:05d}", lab, old, new, "製品値", True))
        labels.append(lab)
    for lab in labels:
        cur = fanuc_param.get_value(raw, zp, lab)
        if cur is None:
            cant.append(f"N{int(zp):05d} {lab or '-'}")
            continue
        new = fanuc_param.set_bit_value(cur, zb, False)
        if new != str(cur):
            text, ok = fanuc_param.set_value(text, zp, new, lab)
            if not ok:
                cant.append(f"N{int(zp):05d} {lab or '-'}")
                continue
            rows.append((f"{int(zp):05d}", lab, cur, new, "DGPRを0にする", True))
    p1 = dict(plan)
    p1.update(newtext=text, rows=rows, missing=[], problems=list(plan.get("problems") or []))
    return p1, {"labels": labels, "zero_param": zp, "zero_bit": zb, "cant": cant}
