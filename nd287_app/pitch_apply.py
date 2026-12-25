# -*- coding: utf-8 -*-
"""ピッチエラー補正を、測定結果から機械へ入れる（FANUC・FOCAS。Qt なし）。2026-12-25 ゆうさん「機械に自動で入れて測定するモードまでつなげて」

流れ（はじめてモードの「つなぐ道」。画面は easy_pitch_ui）:
  読む（read_state）→ 計画（make_plan。書けない理由はここで全部出す）→ 書く（apply_plan。人が押した時だけ）
  → 電源入れ直し・原点復帰（人）→ 読み戻し（check_after_power）→ 同じ条件で測り直す → 前と後を並べる。元に戻す（undo_plan）。

決まり（ゆうさんの言葉・メモ）:
  - 0°合わせをしてから CW の値で作る（平均は使わない）。回転は回転軸型（1回転で閉じる）・傾斜は直線軸型。値は pcorr.compensation_table と
    fanuc_pcorr.build_pitch_params のものを使う（ここに計算を2つ目に作らない）。
  - FANUC は累積（各番号に「前の点との差」を入れる）。三菱は別（meldas_pcorr。機械へは入れない）。
  - 書く前に控え（パラメータ・補正点の全部）を取り、取れなければ書かない。書いたら読み戻して一致を見る。元に戻す道を付ける。
  - **機械に前の補正が入ったまま測った結果**から作る表は、補正が二重になる。測った結果は「前の補正がかかった値」なので、
    新しい補正 ＝ 今の補正 ＋ 測った結果から作った補正（置き換えではなく足す）。今の補正は測る前に読んだ物と同じと確かめる。
  - 補正点の番号の範囲は cnc_rdpitchinfo で読む。**番号 10000 は補正点番号ではない**（.PRM ファイルで補正データを 10000＋番号 の行に書く、というだけ。
    FOCAS で書く番号は 0〜点数-1。fanuc_pcorr の prm_data_offset は .PRM を作る時だけ使う）。
  - 実機は未確認。補正の符号（測った偏差を打ち消す向き）は analysis と同じ前提（fanuc_pcorr の sign 引数が保険）。
"""

import json
from pathlib import Path

import numpy as np

from . import fanuc_pcorr, focas_client as C, focas_ops, no_estop, param_build, pcorr

CFG_NOS = (3620, 3621, 3622, 3623, 3624, 3625)         # 基準点・負側端・正側端・倍率・点間隔・1回転あたり移動量
SAVE_NAME = "ピッチ補正の書込.json"
DETECT_UNIT_DEG = fanuc_pcorr.DETECT_UNIT_DEG
CHUNK = 200                                             # focas_helper.PITCH_CHUNK と同じ
VALUE_RANGE = (-128, 127)


class PitchRefused(Exception):
    """書かない（書けない）理由。reasons は画面に出せる日本語の並び。"""

    def __init__(self, reasons):
        self.reasons = [reasons] if isinstance(reasons, str) else list(reasons)
        super().__init__("／".join(self.reasons))


# ------------------------------------------------------------------ 読む
def _label(axis):
    return f"A{int(axis)}"


def read_state(client, axis, *, rotary, full=True):
    """機械の今のピッチ誤差補正（読むだけ）。戻り値 {"axis","rotary","use_no","cfg":{3620…},"data":[…]}。
    オプションが無い・読めない機械は PitchRefused（理由つき）。"""
    try:
        use_no = int(client.call("pitch_info")["use_no"])
    except C.FocasError as e:
        if e.detail.get("rc") == 6:
            raise PitchRefused("この機械にはピッチ誤差補正のオプションが無いようです（読む命令が「オプションなし」と答えました）") from e
        raise PitchRefused(f"ピッチ誤差補正の点数を読めませんでした: {e.message}") from e
    cfg = {}
    for no in CFG_NOS:
        if no == 3625 and not rotary:
            continue
        try:
            cfg[no] = int(float(client.call("param_read", {"no": no, "label": _label(axis)})["value"]))
        except C.FocasError as e:
            raise PitchRefused(f"No.{no} を読めませんでした（この機械・この軸では使えない可能性があります）: {e.message}") from e
    data = []
    if full:
        for s in range(0, use_no, CHUNK):
            e = min(use_no - 1, s + CHUNK - 1)
            try:
                data += list(client.call("pitch_read", {"start": s, "end": e})["values"])
            except C.FocasError as ex:
                raise PitchRefused(f"補正点 {s}〜{e} を読めませんでした: {ex.message}") from ex
    return {"axis": int(axis), "rotary": bool(rotary), "use_no": use_no, "cfg": cfg, "data": data}


def same_state(a, b):
    """機械の補正が同じか（設定と、この軸の使う範囲の補正点）。"""
    if a is None or b is None or a["cfg"] != b["cfg"] or a["use_no"] != b["use_no"]:
        return False
    return a["data"] == b["data"]


def configured(state):
    c = state["cfg"]
    return bool(c.get(3624)) and (c.get(3621, 0) != 0 or c.get(3622, 0) != 0 or c.get(3620, 0) != 0)


# ------------------------------------------------------------------ 今入っている補正（絶対量）
def old_curve(state):
    """今機械に入っている補正を (角度[°]の並び, 絶対補正[検出単位]の並び) にする。入っていなければ None。
    FANUC は累積: 番号 m のデータは「ひとつ前の点→この点」の差。基準点（0°）の補正は 0。"""
    c, data = state["cfg"], state["data"]
    if not configured(state):
        return None
    ref, neg, pos, inter = c[3620], c[3621], c[3622], c[3624] * DETECT_UNIT_DEG
    mag = c.get(3623, 1) or 1
    if inter <= 0 or not (0 <= neg <= pos < len(data)):
        raise PitchRefused("今の補正の設定（No.3620〜3624）が読み取れない値です。今入っている補正を数えられないので書きません")

    def d(m):
        return int(data[m]) * mag
    if state["rotary"]:
        per = c.get(3625, 0) * DETECT_UNIT_DEG
        n = pos - neg
        if n <= 0 or abs(n * inter - per) > 1e-6 or ref != neg:
            raise PitchRefused("今の補正が回転軸の形（点数×間隔＝1回転）になっていません。今の補正を数えられないので書きません")
        ang, val, acc = [0.0], [0], 0
        for k in range(1, n + 1):
            acc += d(neg + k)
            ang.append(k * inter)
            val.append(acc)
        return ang, val                                   # 最後（360°）の値は 0 のはず（回転軸は1周で閉じる）
    ang, val = [0.0], [0]
    acc = 0
    for m in range(ref + 1, pos + 1):                     # 正の側
        acc += d(m)
        ang.append((m - ref) * inter)
        val.append(acc)
    acc = 0
    if neg < ref:                                         # 負の側: abs[a(m-1)] = abs[a(m)] - data[m]（m は基準から負側端まで）
        for m in range(ref, neg - 1, -1):
            acc -= d(m)
            ang.insert(0, (m - 1 - ref) * inter)
            val.insert(0, acc)
    return ang, val


def _old_at(curve, angles, rotary):
    if curve is None:
        return [0.0] * len(angles)
    ang, val = curve
    if rotary:
        return list(np.interp(np.asarray(angles, dtype=float) % 360.0, ang, val, period=360.0))
    return list(np.interp(np.asarray(angles, dtype=float), ang, val))


# ------------------------------------------------------------------ 計画
def used_ranges(client, axis, max_axes=8):
    """他の軸が使っている補正点の範囲（No.3621・3622）。この軸は含めない。"""
    out = []
    for a in range(1, max_axes + 1):
        if a == axis:
            continue
        try:
            lo = int(float(client.call("param_read", {"no": 3621, "label": _label(a)})["value"]))
            hi = int(float(client.call("param_read", {"no": 3622, "label": _label(a)})["value"]))
        except C.FocasError:
            continue
        out.append((lo, hi))
    return out


def make_plan(rows, state_now, state_then, *, axis, rotary, interval_deg, unit_deg, other_ranges=(),
              magnification=1, per_rev_deg=360.0, sign=1):
    """補正表 rows（pcorr.compensation_table の結果。0°合わせ・CW）から、機械へ書く物を作る（読むだけ・書かない）。

    state_now: 今の機械（read_state）。state_then: 測る前に読んだ機械（無ければ None。そのときは「今の補正が測ったときも効いていた」と見なす）。
    戻り値 dict: ok（書ける）・reasons（書けない理由）・notes・config [(番号,値)]・data [(番号,値)]・old_abs・new_abs・basis。"""
    reasons, notes = [], []
    if not rows:
        return _bad(["補正表がありません（0°を測った分割の結果が要ります）"])
    if state_then is not None and not same_state(state_now, state_then):
        reasons.append("測る前に読んだ補正と、いま機械に入っている補正が違います。測った結果にどの補正がかかっていたか分からなくなるので、"
                       "書きません（測り直してから作ってください）")
    basis = "測る前に読んだ補正" if state_then is not None else "いま読んだ補正（測る前の読みは無いので、測ったときも同じだったとして）"
    if unit_deg <= 0 or interval_deg <= 0:
        reasons.append("補正間隔・補正単位が正しくありません")
    try:
        curve = old_curve(state_then or state_now)
    except PitchRefused as e:
        return _bad(reasons + e.reasons)
    angles = [float(r["angle"]) for r in rows]
    if curve is not None and not rotary:
        lo, hi = min(curve[0]), max(curve[0])
        edge = _old_at(curve, [min(angles), max(angles)], False)
        if (min(angles) < lo - 1e-6 and abs(edge[0]) > 0.5) or (max(angles) > hi + 1e-6 and abs(edge[1]) > 0.5):
            reasons.append("今入っている補正の範囲が、測った範囲より狭いです。範囲の外で機械がどう補正するか分からないので、書きません")
    old = _old_at(curve, angles, rotary)
    if abs(unit_deg - DETECT_UNIT_DEG) > 1e-12:
        notes.append(f"補正単位 {unit_deg:g}° は検出単位 {DETECT_UNIT_DEG:g}° の倍数に直して書きます")
    new_abs = [int(round(o + float(r["units"]) * unit_deg / DETECT_UNIT_DEG)) for o, r in zip(old, rows)]
    syn = [dict(r, cw=-(u * DETECT_UNIT_DEG * 3600.0)) for r, u in zip(rows, new_abs)]   # build_pitch_params が同じ整数に戻せる形
    kw = dict(axis=axis, interval_deg=interval_deg, detect_unit_deg=DETECT_UNIT_DEG, magnification=magnification,
              rotary=rotary, per_rev_deg=per_rev_deg, sign=sign)
    trial = fanuc_pcorr.build_pitch_params(syn, start_no=0, **kw)
    if not trial["config"]:
        return _bad(reasons + trial["notes"])
    span = trial["end_no"] - trial["start_no"] + 1
    prefer = state_now["cfg"].get(3621) if configured(state_now) else None
    start = fanuc_pcorr.choose_start_no(span, other_ranges, total=state_now["use_no"], prefer=prefer)
    if start is None:
        return _bad(reasons + [f"補正点の空きがありません（{span} 点必要・この機械は {state_now['use_no']} 点・他の軸が使っている範囲を除くと足りません）"])
    plan = fanuc_pcorr.build_pitch_params(syn, start_no=start, **kw)
    notes += plan["notes"]
    if not rotary:
        notes.append("機械が動く範囲が補正点の範囲より広いと、範囲の外では補正が効きません（FANUC の説明に「範囲を超えると補正量は 0」とある。実機では未確認）")
    if plan["end_no"] >= state_now["use_no"]:
        reasons.append("補正点の番号が機械の点数を超えます")
    lo, hi = VALUE_RANGE
    big = [(n, v) for n, v, _a in plan["data"] if not lo <= v <= hi]
    if big:
        reasons.append(f"1点の差が {lo}〜{hi}（検出単位）を超える点があります（例 番号 {big[0][0]} が {big[0][1]}）。補正倍率や間隔を見直してください")
    cfg = [(no, val) for no, _ax, val, _t in plan["config"]]
    if not rotary:
        cfg = [x for x in cfg if x[0] != 3625]
    return {"ok": not reasons, "reasons": reasons, "notes": notes, "config": cfg,
            "data": [(n, v) for n, v, _a in plan["data"]], "start_no": start, "end_no": plan["end_no"],
            "angles": angles, "old_abs": old, "new_abs": new_abs, "basis": basis, "axis": int(axis), "rotary": bool(rotary),
            "points": plan["points"]}


def _bad(reasons):
    return {"ok": False, "reasons": list(reasons), "notes": [], "config": [], "data": [], "angles": [], "old_abs": [],
            "new_abs": [], "basis": "", "points": []}


# ------------------------------------------------------------------ 書く（人が押した時だけ）
def _pitch_set(client, start, values):
    for s in range(0, len(values), CHUNK):
        part = values[s:s + CHUNK]
        client.call("pitch_write", {"start": start + s, "values": part})


def _pitch_get(client, start, count):
    out = []
    for s in range(0, count, CHUNK):
        e = min(count - 1, s + CHUNK - 1)
        out += list(client.call("pitch_read", {"start": start + s, "end": start + e})["values"])
    return out


def _write_cfg(client, cfg, *, axis, folder, cnc_id, backup_info, settings, family, current):
    """No.3620〜3625 を、パラメータの書込と同じ道（prepare → plan_writes → run_write）で書く。
    current: いま機械に入っている値 {番号: 値}。控えは取った時点の値なので、土台はこの値に直してから差を取る（元に戻す時も同じ）。"""
    raw = (Path(folder) / "パラメータ.DAT").read_bytes().decode("cp932", errors="replace")
    types = focas_ops._backup_values(folder)[1]
    raw = param_build.prepare(raw, dict(current), axis=axis, reference="", zero_scope="product")["newtext"]
    plan = param_build.prepare(raw, dict(cfg), axis=axis, reference="", zero_scope="product")
    w = focas_ops.plan_writes(raw, plan, types, verified=focas_ops.verified_list(settings, family))
    if w["unverified"]:                              # この型を書いたことが無い機種: 今と同じ値を1件書いて読み戻す（値は変わらない。「押す」は1回のまま）
        for key, idx in list(w["unverified"].items()):
            it = w["items"][idx[0]]
            out = focas_ops.write_trial(client, it, cnc_id=cnc_id, backup_info=backup_info, settings=settings, family=family,
                                        rule=no_estop.Rule("trial", mode=focas_ops.easy_estop_mode()))
            if not out["ok"]:
                raise PitchRefused([f"No.{it['no']} の型を、今と同じ値で試し書きしましたが通りませんでした: {out['note']}"])
            focas_ops.add_verified_kind(settings, family, key)
        w = focas_ops.plan_writes(raw, plan, types, verified=focas_ops.verified_list(settings, family))
    if w["blockers"]:
        raise PitchRefused(["補正の設定（No.3620〜3625）を書けません: " + "／".join(w["blockers"][:3])])
    if not w["items"]:
        return None                                   # もう同じ値
    return focas_ops.run_write(client, w["items"], cnc_id=cnc_id, backup_info=backup_info, settings=settings, family=family,
                               newtext=plan["newtext"], types=types, expected=w["expected"], unwritable=w["unwritable"],
                               allow_own_power_alarms=True, pwe_by_alarm=False,
                               job_path=str(Path(folder) / SAVE_NAME.replace(".json", "_設定.json")),
                               rule=no_estop.Rule("write", mode=focas_ops.easy_estop_mode()))


def apply_plan(client, plan, state_now, *, cnc_id, backup_info, backup_folder, settings, family):
    """補正を機械へ書く。戻り値 {"state": done/stopped, "text", "power_cycle": True}。
    順: 書ける状態か（控え・CNC ID・非常停止・アラーム）→ 今の補正を控えの JSON に保存 → 補正点 → 読み戻し → 設定（3620〜）→ 読み戻し。
    1つでも合わなければ止める（残りは書かない）。止めたら、保存した「書く前の補正」から元に戻せる（undo_plan）。"""
    if not plan.get("ok"):
        raise PitchRefused(plan.get("reasons") or ["書ける形になっていません"])
    if not backup_folder or not Path(backup_folder, "パラメータ.DAT").exists():
        raise PitchRefused(["控えが取れていません。控えが無いので書きません"])
    items = [{"no": no} for no in CFG_NOS]
    reasons, _al = focas_ops._gate(client, cnc_id=cnc_id, backup_info=backup_info,
                                   allowed=focas_ops.param_allowed_codes(settings), pwe_by_alarm=False, items=items,
                                   rule=no_estop.Rule("write", mode=focas_ops.easy_estop_mode()))
    if reasons:
        raise PitchRefused(["いまは書けません: " + "／".join(reasons[:3])])
    n_before = state_now["use_no"]
    first = min(n for n, _v in plan["data"])
    last = max(n for n, _v in plan["data"])
    lo = min(first, state_now["cfg"].get(3621, first) or first)
    hi = max(last, state_now["cfg"].get(3622, 0))
    save = {"axis": plan["axis"], "rotary": plan["rotary"], "cfg_before": state_now["cfg"],
            "data_start": lo, "data_before": state_now["data"][lo:hi + 1], "state": "writing"}
    spath = Path(backup_folder) / SAVE_NAME
    spath.write_text(json.dumps(save, ensure_ascii=False), encoding="utf-8")
    if n_before != len(state_now["data"]):
        raise PitchRefused(["補正点の数が読んだ数と合いません"])
    vals = _dense(plan, first)
    try:
        cur = _pitch_get(client, first, 1)                  # この型の書込をまだ試していない機械でも、先に1点を今と同じ値で書いて読み戻す（値は変わらない）
        _pitch_set(client, first, cur)
        if _pitch_get(client, first, 1) != cur:
            return {"state": "stopped", "text": "補正点を今と同じ値で試し書きしましたが、読み戻しが違います。何も変えていません", "power_cycle": False}
        _pitch_set(client, first, vals)
        back = _pitch_get(client, first, len(vals))
    except C.FocasError as e:
        save["state"] = "stopped"
        spath.write_text(json.dumps(save, ensure_ascii=False), encoding="utf-8")
        return {"state": "stopped", "text": f"補正点を書いている途中で止まりました（{e.message}）。元に戻す道があります", "power_cycle": False}
    if back != vals:
        save["state"] = "stopped"
        spath.write_text(json.dumps(save, ensure_ascii=False), encoding="utf-8")
        bad = next(i for i, (a, b) in enumerate(zip(back, vals)) if a != b)
        return {"state": "stopped", "text": f"補正点の読み戻しが書いた値と違います（番号 {first + bad}: 書いた {vals[bad]}・読み戻し {back[bad]}）。"
                "設定（No.3620〜）は書いていません。元に戻せます", "power_cycle": False}
    res = _write_cfg(client, plan["config"], axis=plan["axis"], folder=backup_folder, cnc_id=cnc_id, backup_info=backup_info,
                     settings=settings, family=family, current=state_now["cfg"])
    if res is not None and res.state != "done":
        save["state"] = "stopped"
        spath.write_text(json.dumps(save, ensure_ascii=False), encoding="utf-8")
        return {"state": "stopped", "text": f"設定の書込が止まりました: {res.stop_reason}。元に戻せます", "power_cycle": False}
    save["state"] = "done"
    save["plan"] = {"config": plan["config"], "start": first, "values": vals}
    spath.write_text(json.dumps(save, ensure_ascii=False), encoding="utf-8")
    return {"state": "done", "text": f"補正点 {len(vals)} 点と設定 {len(plan['config'])} 件を書いて、読み戻しも合いました。"
            "電源を入れ直し、原点復帰をしてから測り直してください", "power_cycle": True, "res": res}


def _dense(plan, first):
    """first から end_no までの値を並べる（plan["data"] に無い番号＝基準より手前の端などは 0 でなく、今の値を変えないために別扱い）。"""
    want = {n: v for n, v in plan["data"]}
    last = max(want)
    return [int(want.get(n, 0)) for n in range(first, last + 1)]


def check_after_power(client, plan):
    """電源を入れ直したあと、書いた補正点と設定を読み戻す（読むだけ）。戻り値 {"ok","rows":[…],"text"}。"""
    st = read_state(client, plan["axis"], rotary=plan["rotary"])
    rows = []
    for no, v in plan["config"]:
        rows.append({"no": no, "want": v, "now": st["cfg"].get(no), "ok": st["cfg"].get(no) == v})
    for n, v in plan["data"]:
        now = st["data"][n] if n < len(st["data"]) else None
        rows.append({"no": f"点{n}", "want": v, "now": now, "ok": now == v})
    bad = [r for r in rows if not r["ok"]]
    return {"ok": not bad, "rows": rows,
            "text": "電源を入れ直したあとも、書いた補正が全部残っています" if not bad else f"{len(bad)} 件が書いた値と違います（例 {bad[0]['no']}: 書いた {bad[0]['want']}・今 {bad[0]['now']}）"}


def undo_plan(client, *, backup_folder, cnc_id, backup_info, settings, family):
    """書く前の補正（保存した JSON）へ戻す。補正点を戻して読み戻し、設定を戻す。"""
    spath = Path(backup_folder) / SAVE_NAME
    if not spath.exists():
        raise PitchRefused(["戻す元（書く前の補正）の記録がありません"])
    save = json.loads(spath.read_text(encoding="utf-8"))
    items = [{"no": no} for no in CFG_NOS]
    reasons, _al = focas_ops._gate(client, cnc_id=cnc_id, backup_info=backup_info,
                                   allowed=focas_ops.param_allowed_codes(settings), pwe_by_alarm=False, items=items,
                                   rule=no_estop.Rule("undo", mode=focas_ops.easy_estop_mode()))
    if reasons:
        raise PitchRefused(["いまは戻せません: " + "／".join(reasons[:3])])
    start, vals = int(save["data_start"]), [int(v) for v in save["data_before"]]
    if vals:
        _pitch_set(client, start, vals)
        if _pitch_get(client, start, len(vals)) != vals:
            return {"state": "stopped", "text": "補正点を戻した読み戻しが合いません"}
    cfg = [(int(k), v) for k, v in save["cfg_before"].items()]
    now = read_state(client, save["axis"], rotary=save["rotary"], full=False)["cfg"]
    res = _write_cfg(client, cfg, axis=save["axis"], folder=backup_folder, cnc_id=cnc_id, backup_info=backup_info,
                     settings=settings, family=family, current=now)
    if res is not None and res.state != "done":
        return {"state": "stopped", "text": f"設定を戻せませんでした: {res.stop_reason}"}
    save["state"] = "undone"
    spath.write_text(json.dumps(save, ensure_ascii=False), encoding="utf-8")
    return {"state": "done", "text": "書く前の補正に戻しました（読み戻しも合いました）。電源を入れ直し、原点復帰をしてください", "power_cycle": True}


# ---------- 測る前の機械の補正の記録（読むだけ。2026-12-25）----------

def record_now(client, axis, *, rotary):
    """測り始めに、機械に入っている補正を読んで記録にする（読むだけ・書かない）。読めなくても例外を出さない。
    戻り値 {"ok","empty","old","state","reason","at"}。old={"angles","units","rotary"}（pcorr.compensation_table(old=) に渡す形）。
    empty=補正が入っていない（設定が 0 のまま）。ok=False は読めなかった（reason に理由）。"""
    import time
    rec = {"ok": False, "empty": False, "old": None, "state": None, "reason": "", "at": time.time()}
    try:
        st = read_state(client, axis, rotary=rotary)
        rec["state"] = st
        cur = old_curve(st)
    except PitchRefused as e:
        rec["reason"] = " ".join(e.reasons) if getattr(e, "reasons", None) else str(e)
        return rec
    except Exception as e:                                   # 通信が切れた等。測定は止めない
        rec["reason"] = getattr(e, "message", None) or str(e)
        return rec
    rec["ok"] = True
    if cur is None or not any(cur[1]):
        rec["empty"] = True
    else:
        rec["old"] = {"angles": [float(a) for a in cur[0]], "units": [float(v) for v in cur[1]], "rotary": bool(rotary)}
    return rec


def record_text(rec, now_state=None):
    """記録の一文（窓・画面に出す）。now_state があれば、今の値と比べる。"""
    if not rec:
        return "測る前の機械の補正は読んでいません（分かりません）。機械に補正が入ったまま測った結果だと、補正の表・「補正後（見込み）」は足りません。"
    if not rec.get("ok"):
        return f"測る前の機械の補正を読めませんでした（{rec.get('reason') or '理由不明'}）。測定は続けました。補正が入ったまま測っていたら、表は足りません。"
    base = "測る前に読んだ機械の補正: " + ("入っていませんでした" if rec.get("empty") else "入っていました（今の補正を足した全体の表を出します）")
    if now_state is not None and rec.get("state") is not None:
        base += "。いまの機械の補正は、それと" + ("同じです" if same_state(rec["state"], now_state) else "違います（測ったあとに変わっています）")
    return base


def make_probe_plan(state_now, *, axis, rotary, interval_deg, angle_deg, units=10, lo=None, hi=None):
    """実機で「符号の向き」と「番号の合い方」を確かめるための、1点だけの小さな補正（書かない・作るだけ）。
    今の補正はそのまま、angle_deg の1点だけに units（検出単位。既定 +10 = 0.010° = 36″）を足す。
    FANUC は差を累積するので、データは「その点に +units、次の点に −units」の2つになる（ほかの点は動かない）。
    回転は 0°〜360°。傾斜は lo〜hi を指定する（angle_deg は両端以外）。作った計画は apply_plan にそのまま渡せる。"""
    if rotary:
        lo, hi = 0.0, 360.0
    if lo is None or hi is None or not (lo < angle_deg < hi):
        return _bad(["確かめる点の角度は、補正する範囲の両端以外にしてください"])
    n = int(round((hi - lo) / interval_deg))
    ang = [lo + k * interval_deg for k in range(n + 1)]
    if not any(abs(a - angle_deg) < 1e-6 for a in ang):
        return _bad([f"確かめる点 {angle_deg:g}° が補正間隔 {interval_deg:g}° の格子に乗っていません"])
    rows = [dict(no=i + 1, angle=a, cw=0.0, ccw=0.0, units=(units if abs(a - angle_deg) < 1e-6 else 0), comp_sec=0.0)
            for i, a in enumerate(ang)]
    p = make_plan(rows, state_now, None, axis=axis, rotary=rotary, interval_deg=interval_deg, unit_deg=DETECT_UNIT_DEG)
    if p["ok"]:
        p["notes"] = [f"確かめ用: {angle_deg:g}° の1点だけに {units:+d}（検出単位）を足します。次の点で {-units:+d} に戻るので、ほかの角度は動きません"] + p["notes"]
    return p
