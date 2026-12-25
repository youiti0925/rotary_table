# -*- coding: utf-8 -*-
"""ピッチエラー補正（P補正）

測定結果から客先（FANUC・キタムラ等）へ提出する補正表を作る。
- 補正間隔ごとのホイールの CW の偏差を打ち消す補正値を（平均では作らない。2026-12-22 ゆうさん「平均はまずない」）、
  補正単位[°]の整数倍に量子化して出す
- 補正後の偏差（機械が補正点間を直線補間する想定）も計算できる

※補正値の符号・表の体裁は客先フォーマットの
  見本が来たら合わせること。
"""

import numpy as np

from .analysis import deviation_sec, zero_value

DETECT = 0.001      # 検出単位[°]（fanuc_pcorr.DETECT_UNIT_DEG と同じ）


def old_units_at(old, angles):
    """機械に入っている補正（old。{"angles","units","rotary"}）を、angles での値[検出単位]にする。無ければ 0。"""
    if not old or not old.get("angles"):
        return [0.0] * len(angles)
    a = np.asarray(angles, dtype=float)
    if old.get("rotary"):
        return list(np.interp(a % 360.0, old["angles"], old["units"], period=360.0))
    return list(np.interp(a, old["angles"], old["units"]))


def _wheel_devs(data, key):
    targets, measured = data.get(key, ([], []))
    pairs = sorted(zip(targets, measured))
    if not pairs:
        return [], []
    t = [p[0] for p in pairs]
    return t, list(deviation_sec(t, [p[1] for p in pairs]))


def _wheel_devs_zeroed(data):
    """ホイールCW・CCWの偏差に「0°合わせ」をかける（CWの0°が0になるよう、CWとCCWを同じ量だけずらす。決め方は analysis.zero_value。
    フルクロもセミクロも。2026-12-14 利用者）。傾き補正はしない（P補正はその傾きも含めて補正値にするため）。
    返り値: (t_cw, dev_cw, t_ccw, dev_ccw)"""
    t_cw, dev_cw = _wheel_devs(data, "wheel_cw")
    t_ccw, dev_ccw = _wheel_devs(data, "wheel_ccw")
    if t_cw:
        shift = zero_value(t_cw, dev_cw)[0]
        dev_cw = [d - shift for d in dev_cw]
        dev_ccw = [d - shift for d in dev_ccw]
    return t_cw, dev_cw, t_ccw, dev_ccw


def zeroed_wheel_series(data):
    """0°合わせをかけたホイールの偏差（補正前）: {"wheel_cw": (角度列, 偏差列), "wheel_ccw": …}。
    補正表・補正後と同じ土台で「補正前」を描くための関数（前後で0°合わせの分がずれて見えないように）。"""
    t_cw, dev_cw, t_ccw, dev_ccw = _wheel_devs_zeroed(data)
    out = {}
    if t_cw:
        out["wheel_cw"] = (list(t_cw), list(dev_cw))
    if t_ccw:
        out["wheel_ccw"] = (list(t_ccw), list(dev_ccw))
    return out


def compensation_table(data, interval_deg, unit_deg, old=None):
    """補正表の行リストを返す。

    行: dict(no, angle, cw, ccw, units, comp_sec)
        units = 補正単位の整数倍で表した補正値。0° の補正は必ず 0（機械は基準点の補正が 0）。
                CW の偏差（0° が 0）を打ち消す値を1回だけ丸める。CCW にも同じ補正が入る
        comp_sec = units × unit_deg × 3600 [秒]

    old（機械に入っている補正。None=入っていない／分からない。今までと1つも変わらない）: {"angles","units","rotary"}（units は検出単位 0.001°）。
        測った値には、その補正がかかっている。機械に入れる全体の表は「今の補正 ＋ 測った値から作った補正」（置き換えではない）。
        units = その全体（機械へ入れる値）、add = 測った値から作った分（補正後の見込みは、測った値にこの add を足して出す）。

    補正点は 0° から補正間隔ごと。測った範囲の途中に 0° があるのに 0° の点を測っていなければ、基準が無いので作らない
    （空のリスト。理由は no_table_reason）。0° が範囲の外なら、いちばん近い点を基準にする。
    """
    t_cw, dev_cw, t_ccw, dev_ccw = _wheel_devs_zeroed(data)
    if not t_cw or interval_deg <= 0 or unit_deg <= 0:
        return []
    start = min(t_cw, key=abs)
    if abs(start) > 1e-6 and t_cw[0] < 0 < t_cw[-1]:
        return []
    ccw_by_t = {round(t, 6): d for t, d in zip(t_ccw, dev_ccw)}
    rows = []
    for t, d_cw in zip(t_cw, dev_cw):
        offset = (t - start) / interval_deg
        if abs(offset - round(offset)) > 1e-6:
            continue  # 補正間隔の格子に乗っていない点は対象外
        d_ccw = ccw_by_t.get(round(t, 6))
        rows.append(dict(
            no=len(rows) + 1, angle=float(t), cw=float(d_cw),
            ccw=None if d_ccw is None else float(d_ccw)))
    base = min(rows, key=lambda r: abs(r["angle"]))["cw"]
    olds = old_units_at(old, [r["angle"] for r in rows]) if old else None
    if olds is None:                    # 機械に補正が入っていない（記録が無い）: 今までと1つも変わらない
        for r in rows:
            r["units"] = int(round(-((r["cw"] - base) / 3600.0) / unit_deg))
            if abs(r["angle"] - start) > 1e-6 and abs(abs(r["angle"] - start) - 360.0) < 1e-6:
                r["units"] = 0          # 1周した点は基準と同じ位置。機械の補正も基準と同じ 0
            r["comp_sec"] = r["units"] * unit_deg * 3600.0
        return rows
    for i, r in enumerate(rows):
        r["add"] = int(round(-((r["cw"] - base) / 3600.0) / unit_deg))
        wrap = abs(r["angle"] - start) > 1e-6 and abs(abs(r["angle"] - start) - 360.0) < 1e-6
        if wrap:
            r["add"] = 0
        r["add_sec"] = r["add"] * unit_deg * 3600.0
        r["old_det"] = 0.0 if wrap else float(olds[i])                    # 検出単位。fanuc_pcorr が足して全体にする
        r["units"] = 0 if wrap else int(round(r["add"] + r["old_det"] * DETECT / unit_deg))
        r["comp_sec"] = r["units"] * unit_deg * 3600.0
    return rows


def no_table_reason(data):
    """補正表が作れない理由（人に見せる文）。"""
    t = _wheel_devs(data, "wheel_cw")[0]
    if t and t[0] < 0 < t[-1] and min(abs(x) for x in t) > 1e-6:
        return "0°を測っていないので補正表を作れません（0°が測定点になる範囲と等分で測ってください）"
    return "補正表がありません（分割データが必要です）"


def apply_compensation(data, table):
    """補正後の偏差を返す: {"wheel_cw": (角度列, 補正後偏差列), "wheel_ccw": …}

    補正点の間は直線補間（機械側の挙動の一般的な想定）。
    0° の補正は 0 なので、補正後も CW の 0° は 0 のまま（バックラッシは残る）。
    """
    if not table:
        return {}
    comp_t = np.array([row["angle"] for row in table])
    comp_v = np.array([row.get("add_sec", row["comp_sec"]) for row in table])
    out = {}
    t_cw, dev_cw, t_ccw, dev_ccw = _wheel_devs_zeroed(data)
    for key, t, dev in (("wheel_cw", t_cw, dev_cw), ("wheel_ccw", t_ccw, dev_ccw)):
        if not t:
            continue
        comp = np.interp(np.asarray(t, dtype=float), comp_t, comp_v)
        out[key] = (list(t), list(np.asarray(dev) + comp))
    return out
