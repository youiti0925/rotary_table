# -*- coding: utf-8 -*-
"""効率モード「過去の実績ですぐ送る」（2026-12-25 ゆうさん）。Qt なし。

型式（と測る軸・セミ/フル）が、前に機械へ入れた物（swap_go.memo の控え）と同じなら、通常画面に
「過去にデータがあります」と出し、1回押すだけで 機械につなぐ → 控え → パラメータを書く → プログラムを送る を続けて進める。

新しい書き方は作らない（かんたん作成の部品をそのまま使う）。ここがするのは、
  ・型式ごとに「最後に機械へ入れた物」を覚える（remember）・探す（find）
  ・書く前に「前に合格した時の値と全部同じか」を確かめる（gate）。1つでも違えば自動では書かず、理由を出して人に渡す。
機械の違い（CNC ID）・軸の容量・電圧は、かんたん作成の書く窓がもともと止める（_unit_mismatch / _cap_mismatch）。
"""
from __future__ import annotations

KEY = "quick_jobs"
MAX_PER_MODEL = 6


def offered(settings):
    from . import no_estop
    return no_estop.enabled(settings)


def short(model):
    """型式の比べ方。「,ZA」等の後ろも型式の一部（規格が変わる。12-05 ゆうさん）なので、削らない。"""
    return "".join(str(model or "").split()).upper()


def remember(settings, memo):
    """機械に入れ終えた物の控え memo（swap_go.memo）を、型式ごとに残す。同じ軸・同じセミ/フルは新しい物に置き換える。"""
    key = short(memo.get("main_model") or memo.get("model")) if isinstance(memo, dict) else ""
    if not key or not memo.get("seiban"):
        return
    jobs = settings.setdefault(KEY, {})
    cur = [m for m in jobs.get(key, []) if not _same_slot(m, memo)]
    cur.insert(0, dict(memo))
    jobs[key] = cur[:MAX_PER_MODEL]


def _same_slot(a, b):
    return sorted((a.get("axes") or {})) == sorted((b.get("axes") or {})) and bool(a.get("semi")) == bool(b.get("semi"))


FAV_KEY = "quick_favs"
MODE_UNIT = "with_unit"          # 制御装置＋パラメータ＋プログラム（号機・軸を覚えた物に決める）
MODE_PARAMS = "params_prog"      # パラメータ＋プログラムだけ（号機・軸は、つないだ機械に合わせる。電圧・容量が合わなければ止める）
PROG_KEYS = ("fanuc_preswing", "fanuc_swing_dwell_sec", "fanuc_dwell_sec", "fanuc_reset_swing",
             "fanuc_clamp_dwell_sec", "fanuc_unclamp_dwell_sec")
# 測定条件（刻み・範囲・再現の箇所と回数）をお気に入りの中だけで変える物: opts["cond"]（wizard_programs.COND_OVER_KEYS）。
# クランプの有無は opts["prog"]["fanuc_clamp_enabled"]（True/False）。型式の登録（マスタ）は書き換えない。


def favs(settings):
    return [f for f in (settings or {}).get(FAV_KEY, []) if isinstance(f, dict) and f.get("name") and isinstance(f.get("memo"), dict)]


def add_fav(settings, name, model, kind, tilt, memo, mode=MODE_UNIT, opts=None):
    """お気に入りに入れる。同じ名前は置き換える。memo は機械へ入れ終えた物の控え（swap_go.memo）。
    opts（後から変える所。無ければ前のまま）: {"skip": [送らないパラメータ番号], "over": {番号: 値}, "prog_choice": 分け方, "prog": {PROG_KEYS: 値}}"""
    cur = [f for f in favs(settings) if f["name"] != name]
    cur.append({"name": name, "model": str(model or "").strip(), "kind": kind or "", "tilt": bool(tilt), "memo": dict(memo),
                "mode": mode if mode in (MODE_UNIT, MODE_PARAMS) else MODE_UNIT, "opts": dict(opts or {})})
    settings[FAV_KEY] = cur


def update_fav(settings, index, **changes):
    """お気に入りの名前・種類・後から変える所を直す。同じ名前が他にあれば断る（False）。"""
    cur = favs(settings)
    if not 0 <= index < len(cur):
        return False
    new = dict(cur[index], **{k: v for k, v in changes.items() if k in ("name", "mode", "opts")})
    if any(i != index and f["name"] == new["name"] for i, f in enumerate(cur)) or not str(new["name"]).strip():
        return False
    cur[index] = new
    settings[FAV_KEY] = cur
    return True


def duplicate_fav(settings, index, new_name):
    """複製して別名で保存（同じ名前があれば断る＝None）。戻り値: 新しい番号。"""
    cur = favs(settings)
    if not 0 <= index < len(cur) or not str(new_name).strip() or any(f["name"] == new_name for f in cur):
        return None
    import copy
    cur.append(dict(copy.deepcopy(cur[index]), name=new_name))
    settings[FAV_KEY] = cur
    return len(cur) - 1


def remove_fav(settings, index):
    cur = favs(settings)
    if 0 <= index < len(cur):
        del cur[index]
    settings[FAV_KEY] = cur


def find(settings, model, tilt, semi=None):
    """今の型式・測る軸と同じ、前に機械へ入れた物。戻り値 memo か None。semi=None は問わない（新しい方）。"""
    kind = "傾斜" if tilt else "回転"
    for m in (settings or {}).get(KEY, {}).get(short(model), []) if model else []:
        if kind in (m.get("axes") or {}) and (semi is None or bool(m.get("semi")) == bool(semi)):
            return m
    return None


def describe(memo):
    axes = "・".join(f"{k}{v}軸" for k, v in (memo.get("axes") or {}).items())
    return (f"{memo.get('model') or ''} は、{memo.get('when') or '前'}に {memo.get('unit')}号機 {axes} へ"
            f"{'セミクロ' if memo.get('semi') else '製品どおり'}の値で入れた実績があります（伝票 {memo.get('seiban')}）")


def gate(items, entries, model, unit):
    """これから書く一覧 items（{"no","label","new"}）が、同じ号機で前に合格した時の値と全部同じか。
    戻り値 (自動で書いてよいか, 理由の並び)。個体の値（param_history.INDIVIDUAL_NUMBERS）は比べない。
    実績が無い・別の号機の実績しかない・違う番号がある・前回の記録に無い番号がある → 自動では書かない。"""
    from . import param_history as PH
    model = str(model or "").strip()
    if not items:
        return True, []
    entry, same = PH.last_good(entries, model, unit=unit)
    if entry is None:
        return False, [f"{model} は、まだこのアプリで合格まで測った実績が無いので、一覧を見て押してください"]
    if not same:
        return False, [f"{unit or '（号機未選択）'}号機での合格実績が無い（別の号機の実績だけ）ので、一覧を見て押してください"]
    planned = {(it["no"], it.get("label") or ""): it["new"] for it in items}
    d = PH.diff_with_last_good(planned, entry)
    prev = PH.params_of(entry)
    reasons = [f"前に合格した時と違う: N{n}{'/' + lab if lab else ''} 今回 {new} ・前回 {old}" for n, lab, new, old in d["違う"]]
    reasons += [f"前回の記録に無い番号: N{no}{'/' + lab if lab else ''}"
                for (no, lab) in sorted(planned) if no not in PH.INDIVIDUAL_NUMBERS and (no, lab) not in prev]
    from . import easy_switch as ES
    for (no, lab), new in sorted(planned.items()):             # 1815 は1台ごとの値として飛ばされるが、フル／セミ（#1）は必ず合わせる
        old = prev.get((no, lab))
        if no == ES.LOOP_NO and old is not None and ES.loop_of(old) != ES.loop_of(new):
            reasons.append(f"フルクロ／セミクロが前に合格した時と違う: N1815{'/' + lab if lab else ''} 今回 {new} ・前回 {old}")
    return not reasons, reasons
