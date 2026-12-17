# -*- coding: utf-8 -*-
"""センタハイト用の ±90° の送り量（傾斜分割の結果から出す）

目的: 傾斜分割のあとの一般精度測定で、+90° と -90° のセンタハイトをテコ式で測るとき、
きれいな 90° に止めたい。90° と指令すると偏差ぶんずれて止まる（例: 約100秒）ので、
傾斜分割の結果（ホイールの偏差）から、真の ±90° に止まる量を出す。

決め事（ゆうさん 2026-12-17、設計書 センタハイト用90度の出し方_直しの設計_20261217.md）:
  * 基準は「0° を CW（角度が増える向き）で寄せた所」。測定プログラムも 0° を CW で寄せて
    カウンタを 0 にするので、結果の 0° はその所。機械の座標の数字には頼らない。
  * 動かす量 = 目標角 -（その点の CW の偏差 - 0° の CW の偏差）。偏差 = 測定値 - 指令値。
    例) 90°で100"手前に止まる（偏差-100"）なら 90° + 100" を動かす。
  * バックラッシが乗るので、使う偏差は全部 CW。順番は
    0°(-10°から CW) → +90°(CW) → -100°まで下げる → -90°(CW) → 0°へ戻る。
    行き過ぎ先が測定範囲の外なら知らせる。-80°から CCW で寄せる形（CCW の偏差）へは、
    人が選んだときだけ切り替える。
  * 目標角の点が測定点に無いときは前後の測定点から直線補間（補間と明示）。前後も無ければ点なし。
"""

_EPS = 1e-6


def _r4(x):
    """小数4桁へ四捨五入（0.5は絶対値が大きい方へ。-89.99625 → -89.9963）"""
    from decimal import ROUND_HALF_UP, Decimal
    return float(Decimal(repr(round(float(x), 9))).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))
TARGETS = (90.0, -90.0)


def _pts(data, key):
    from .analysis import deviation_sec
    t, m = data.get(key, ([], []))
    if not t:
        return []
    return sorted((float(a), float(d)) for a, d in zip(t, deviation_sec(list(t), list(m))))


def _at(points, angle):
    """(偏差["], 補間か) または None"""
    for t, d in points:
        if abs(t - angle) < _EPS:
            return d, False
    lo = [p for p in points if p[0] < angle]
    hi = [p for p in points if p[0] > angle]
    if not lo or not hi:
        return None
    (t0, d0), (t1, d1) = lo[-1], hi[0]
    return d0 + (d1 - d0) * (angle - t0) / (t1 - t0), True


def cw_range(data):
    p = _pts(data, "wheel_cw")
    return (p[0][0], p[-1][0]) if p else None


def overshoot_outside(data, overshoot=10.0):
    """-(90+overshoot)° が測定した範囲の外か（外なら True。結果が無ければ True）"""
    r = cw_range(data)
    return r is None or -(90.0 + overshoot) < r[0] - _EPS


def plan(data, overshoot=10.0, approach=10.0, minus90="cw"):
    """動かす順番と、0°からの量を返す。

    返り値 dict:
      error: 出せない理由（出せるなら ""）
      moves: [{label, pos(0°からの量[°]), stop(止まって測る位置か), note}]
      points: {目標角: {dev, interp, pos}}（表示用。0°・+90°・-90°）
      zero_interp: 0° が補間か
      outside: 行き過ぎ先が測定範囲の外か
    minus90: "cw"（-100°まで行って CW で寄せる。既定）/ "ccw"（-80°から CCW で寄せる）
    """
    out = dict(error="", moves=[], points={}, zero_interp=False,
               outside=overshoot_outside(data, overshoot), minus90=minus90)
    cw = _pts(data, "wheel_cw")
    z = _at(cw, 0.0) if cw else None
    if z is None:
        out["error"] = "0° の点がありません（結果の範囲に 0° が入っていません）"
        return out
    dev0, out["zero_interp"] = z
    out["points"][0.0] = dict(dev=0.0, interp=out["zero_interp"], pos=0.0)
    for a in TARGETS:
        key = "wheel_ccw" if (a == -90.0 and minus90 == "ccw") else "wheel_cw"
        got = _at(_pts(data, key), a)
        if got is None:
            out["error"] = f"{a:+.0f}° の点がありません（前後の測定点が無い）"
            return out
        dev = got[0] - dev0
        out["points"][a] = dict(dev=dev, interp=got[1], pos=_r4(a - dev / 3600.0))
    p90 = out["points"][90.0]["pos"]
    pm = out["points"][-90.0]["pos"]
    mv = [dict(label="0°の手前", pos=-approach, stop=False, note="CWで入るため"),
          dict(label="0° (CWで寄せた所=基準)", pos=0.0, stop=True, note="ここを0°とする"),
          dict(label="+90°の手前", pos=90.0 - approach, stop=False, note=""),
          dict(label="+90°", pos=p90, stop=True, note="CW")]
    if minus90 == "ccw":
        mv += [dict(label="-90°の手前", pos=-(90.0 - approach), stop=False, note="逆向きに入る"),
               dict(label="-90°", pos=pm, stop=True, note="CCW")]
    else:
        mv += [dict(label=f"-{90.0 + overshoot:g}°まで下げる", pos=-(90.0 + overshoot),
                    stop=False, note="行き過ぎ（CWで寄せ直すため）"),
               dict(label="-90°", pos=pm, stop=True, note="CW")]
    mv += [dict(label="0°の手前", pos=-approach, stop=False, note="CWで入るため"),
           dict(label="0°へ戻る", pos=0.0, stop=True, note="")]
    prev = 0.0
    for m in mv:
        m["pos"] = _r4(m["pos"])
        m["step"] = _r4(m["pos"] - prev)
        prev = m["pos"]
    out["moves"] = mv
    return out


def result_rows(data):
    """結果表の (見出し, 値)。CWの行だけ。0°をCWで寄せた所からの量。"""
    pl = plan(data)
    if pl["error"]:
        return [("センタハイト用", pl["error"])]
    rows = []
    for a in TARGETS:
        p = pl["points"][a]
        mark = "（補間）" if p["interp"] else ""
        rows.append((f"{a:+.0f}°（0°をCWで寄せた所から）",
                     f'{p["pos"]:.4f}°（{a:+.0f}°{-p["dev"]:+.1f}"）{mark}'))
    rows.append(("　-90°", "-100°まで行ってCWで寄せる"))
    if pl["outside"]:
        rows.append(("　⚠", "-100°は測定した範囲の外"))
    return rows


def build_program(data, axis="", number=90, overshoot=10.0, approach=10.0, minus90="cw"):
    """G91（今いる0°からの送り）の NC プログラム文字列。軸が空なら出さない。

    機械を 0° に置いた所から始める前提（測定プログラムと同じ）。位置ごとに M00 で止まる。
    送り量を全部足すと 0。渡すときは fanuc.nc_bytes を通す。
    """
    axis = (axis or "").strip().upper()
    if not axis:
        return ""
    pl = plan(data, overshoot, approach, minus90)
    if pl["error"]:
        return ""
    from . import fanuc
    lines, first = [], True
    last_stop = max(i for i, m in enumerate(pl["moves"]) if m["stop"])
    for i, m in enumerate(pl["moves"]):
        code = ("G91G00" if first else "G00") + f"{axis}{fanuc.fmt_num(m['step'])}"
        first = False
        if m["stop"]:
            tag = m["label"].replace("°", "DEG").replace("(", " ").replace(")", " ")
            lines.append(code + f"({_ascii(m['label'])})")
            lines.append("M30" if i == last_stop else "M00")
        else:
            lines.append(code)
    cfg = type("C", (), {"main_number": int(number), "rep_sub_number": int(number) + 1})()
    return fanuc._format_program(cfg, "CENTER HEIGHT 90", lines, None)


def _ascii(label):
    s = label.replace("°", "DEG").replace("+", "P").replace("-", "M").replace("（", " ").replace("）", " ")
    s = "".join(c if (c.isascii() and (c.isalnum() or c == " ")) else " " for c in s)
    return " ".join(s.split())[:20]
