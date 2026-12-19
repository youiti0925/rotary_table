# -*- coding: utf-8 -*-
"""はじめてモードの手順番号（Qt なし。2026-12-15 設計 §2）。

手順1つに番号を1つ。**並び順とは無関係で、一度付けたら変えない。消した番号は使い回さない。**
  001〜  組み込みの手順（easy_flow.STEPS。下の NUMBERS）
  301〜  「機械に入れる」の中の頁（easy_machine_in_ui.PAGES。下の PAGE_NUMBERS）
  901〜  「ことばの説明」カード（下の CARD_NUMBERS）
  501〜899 現場で足した手順（easy_steps_store の「足した手順」。番号は表に書く）
新しい手順を STEPS に足したら、NUMBERS に1行足す（足し忘れても止まらない。missing() が知らせ、試験が落ちる）。
"""
from __future__ import annotations

# 手順の名前 → 番号。並び順ではなく、付けた順（既存の54個は今の並び順で 001〜054）
NUMBERS = {
    "home": 1, "intro": 2, "prog_intro": 3, "choose": 4,
    "cond_check": 5, "rz_plan": 6, "machine_in": 7, "power": 8,
    "estop": 9, "dial_mdi": 10, "estop_press": 11, "params_manual": 12,
    "axis_on": 13, "cycle_power": 14, "estop_release": 15, "prog_manual": 16,
    "dial_ref": 17, "jog_origin": 18, "prog_done": 19, "ws_tools": 20,
    "ws_check": 21, "ws_plate": 22, "ws_base": 23, "ws_runout": 24,
    "ws_height": 25, "ws_air": 26, "ws_lever": 27, "ws_parallel": 28,
    "ws_counter": 29, "ws_backlash": 30, "fields": 31, "dial_mem": 32,
    "prog_select": 33, "override": 34, "axis_off": 35, "start1": 36,
    "counter0": 37, "start2": 38, "measuring": 39, "summary": 40,
    "ws_record": 41, "result": 42, "rz_return": 43, "ws_after": 44,
    "finish": 45, "open_past": 46, "view_result": 47, "output": 48,
    "alarm_look": 49, "cond_kind": 50, "cond_div": 51, "cond_rep": 52,
    "cond_reg": 53, "cond_done": 54, "placement": 55,
    "rn_intro": 56, "rn_jig": 57, "rn_xr20": 58, "rn_tripod": 59,
    "rn_laser": 60,                                   # 61〜63（rn_target・rn_align・rn_vertical）は 2026-12-19 の作り直しで消した。使い回さない
    "rn_pc": 64, "rn_status": 65, "rn_run": 66, "rn_done": 67,
    "ch_t1": 68, "ch_t2": 69, "ch_t3": 70, "ch_t4": 71, "ch_t5": 72, "ch_t6": 73, "ch_t7": 74,
    "ch_state": 75, "ch_switch": 76, "ch_origin": 77, "ch_zero": 78, "ch_run": 79, "ch_stop": 80, "ch_restore": 81, "meter": 82,
    "rn_start_angle": 83, "rn_prepare": 84, "rn_hands_off": 85, "rn_rot_start": 86, "rn_settings": 87,
    "rn_layout_t": 88, "rn_layout_r": 89, "rn_shutter_t": 90, "rn_shutter_r": 91, "rn_knobs": 92,
    "rn_interf_t": 93, "rn_interf_r": 94, "rn_face_t": 95, "rn_face_r": 96, "rn_flip_t": 97, "rn_signal": 98, "rn_flip_r": 99, "rn_mount_t": 100, "ch_height": 101, "ch_k32": 102, "ch_white": 103, "ch_top90": 104, "ch_bottom90": 105, "ch_cm90": 106, "ch_diff": 107,
    "rn_prepare_r": 108,                              # レニショー準備頁の回転側。101 は ch_height が先に使っていたので 108（2026-12-19 合流）
}

# 「機械に入れる」の中の頁（easy_machine_in_ui.PAGES）。キーは "page:<名前>"
PAGE_NUMBERS = {
    "page:order": 301, "page:how": 302, "page:kind": 303, "page:drive": 304, "page:motor": 305,
    "page:unit": 306, "page:connect": 307, "page:decide": 308, "page:write": 309, "page:power": 310,
    "page:prog": 311, "page:mparams": 312, "page:mprog": 313, "page:dprog": 314, "page:switch": 315,
    "page:fssb": 316,
}

# 「ことばの説明」カード（easy_words.CARDS）。901〜999。新しいカードを足したら、ここにも1行足す（試験が知らせる）
CARD_NUMBERS = {
    "card:capture": 901, "card:value_in": 902, "card:accuracy": 903,
    "card:graph": 904, "card:pp": 905, "card:single": 906,
    "card:adjacent": 907, "card:tilt": 908, "card:tilt_big": 909,
    "card:main": 910, "card:backlash": 911, "card:repeat": 912,
    "card:verdict": 913, "card:hand_move": 914, "card:saved": 915,
    "card:why_backup": 916, "card:why_estop": 917, "card:why_power": 918,
    "card:why_fields": 919, "card:why_mem": 920, "card:why_counter0": 921,
    "card:why_first": 922, "card:why_no_touch": 923, "card:why_both": 924,
    "card:why_worm": 925, "card:why_detach": 926,
}

# 使い終わった（消した）番号。使い回さない
RETIRED = ()

FIELD_START = 501            # 現場で足した手順の最初の番号
VARIANT_START = 1001         # 型式別の版（同じ手順の文・写真を、特定の型式のときだけ入れ替える）。名前は「手順名@番号」


def number(step_id):
    """手順の名前 → 番号（int）。無ければ None。"""
    if step_id in NUMBERS:
        return NUMBERS[step_id]
    if str(step_id).startswith("add") and str(step_id)[3:].isdigit():      # 現場で足した手順（add501）
        return int(str(step_id)[3:])
    if "@" in str(step_id) and str(step_id).rsplit("@", 1)[1].isdigit():   # 型式別の版（override@1001）
        return int(str(step_id).rsplit("@", 1)[1])
    return PAGE_NUMBERS.get(step_id) or CARD_NUMBERS.get(step_id)


def label(step_id):
    """画面の隅に出す字。例 'No.037'。番号が無ければ '番号なし'。"""
    n = number(step_id)
    return "番号なし" if n is None else "No.%03d" % n


def format_no(n):
    return "No.%03d" % int(n)


def parse(text):
    """'037' 'No.037' 'no37' → 37。読めなければ None。"""
    t = str(text or "").strip().lower().replace("no.", "").replace("no", "").strip()
    return int(t) if t.isdigit() else None


def step_of(n):
    """番号 → 手順の名前（組み込み・頁）。無ければ None。"""
    for d in (NUMBERS, PAGE_NUMBERS, CARD_NUMBERS):
        for k, v in d.items():
            if v == n:
                return k
    if isinstance(n, int) and FIELD_START <= n < 900:
        return "add%d" % n
    return None                                      # 1001〜は型式別の版（名前は行の「場所」から easy_steps_store.variant_id が作る）


def missing(step_ids):
    """番号の無い手順（ほかのスレッドが足したばかりのもの）。"""
    return [s for s in step_ids if number(s) is None]


def problems():
    """表そのものの食い違い（同じ番号が2つ・範囲外・使い終わりの再利用）。空なら正常。"""
    out, seen = [], {}
    for k, v in list(NUMBERS.items()) + list(PAGE_NUMBERS.items()) + list(CARD_NUMBERS.items()):
        if v in seen:
            out.append("番号 %d が %s と %s で重なっています" % (v, seen[v], k))
        seen[v] = k
        if v in RETIRED:
            out.append("番号 %d は使い終わっています（%s）" % (v, k))
    for k, v in NUMBERS.items():
        if not 1 <= v < 301:
            out.append("%s の番号 %d が組み込みの範囲（1〜300）の外です" % (k, v))
    for k, v in CARD_NUMBERS.items():
        if not 901 <= v < 1000:
            out.append("%s の番号 %d がカードの範囲（901〜999）の外です" % (k, v))
    for k, v in PAGE_NUMBERS.items():
        if not 301 <= v < FIELD_START:
            out.append("%s の番号 %d が頁の範囲（301〜500）の外です" % (k, v))
    return out
