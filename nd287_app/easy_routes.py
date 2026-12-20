# -*- coding: utf-8 -*-
"""流れ図の元になる「道を回す」部品（Qt なし。2026-12-15 設計 §4）。

流れ図は人が線を引いて作らない。代表の道ごとに選びを決めておき、アプリの本物の関数（easy_flow.first_index / next_index / needed）を
最初から最後まで回して、出てきた手順を並べる。流れを変える直しが入っても図が自動で付いてくる（図だけ古い、が起きない）。
機械は「何もできていない機械」（つながっていない）として回す＝一番長い並びが出る。機械がもうその状態なら出ない手順は pre_done に出す。
「機械に入れる」の中の頁の順は、まだ画面なしで回せない（easy_machine_in_ui の中）ので、ここでは1つの箱として扱う。
"""
from __future__ import annotations

from . import easy_flow as F

# 道の名前 → (画面に出す名前, ctx)。代表の道
ROUTES = {
    "connect": ("つなぐ", {}),
    "manual": ("つながない（手で打つ）", {"params": "manual", "prog": "manual", "skip_machine": True}),
    "drive": ("駆動装置", {"drive_unit": True, "skip_machine": True}),
}

# 道に重ねる切り替え（名前 → (画面に出す名前, ctx に足すもの)）
OPTIONS = {
    "tilt": ("傾斜", {"tilt": True, "ws_on": True, "ws_axes": ["X"]}),
    "vertical": ("縦置き回転", {"vertical": True}),
    "two_axis": ("2軸", {"axis_other": ["Y"], "axis_used": ["X"]}),
    "division": ("分割だけ", {"cond_kind": "division"}),
    "repeat": ("再現性だけ", {"cond_kind": "repeat"}),
    "both": ("分割と再現性", {"cond_kind": "one"}),
    "full": ("フルクロ（検出器）", {"detector": "フル"}),
    "renzoku": ("フルのあとセミ", {"rz_active": True, "rz_can_return": True}),
}


def offline_state():
    """何もできていない機械（つながっていない）。"""
    return F.machine_state(None, None, online=False)


def run(route, options=(), flow="measure", extra=None):
    """道を回して、出る手順の名前の並びを返す。route は ROUTES のキー、options は OPTIONS のキーの並び。"""
    ctx = dict(ROUTES[route][1])
    for o in options:
        ctx.update(OPTIONS[o][1])
    ctx.update(extra or {})
    st = offline_state()
    out, i, guard = [], F.first_index(st, ctx, flow), 0
    while i is not None and guard < len(F.STEPS) + 5:
        out.append(F.STEPS[i]["id"])
        i = F.next_index(i, st, ctx, flow)
        guard += 1
    return out


def diagram(routes=("connect", "manual"), options=(), flow="measure", extra=None):
    """並べて描くための表。返り値: {"routes":[道の名前], "rows":[{"id","in":[道の名前],"all":bool,"ch":章}]}。
    並びは STEPS の並び（どの道も STEPS の部分列なので、順番は食い違わない）。"""
    seqs = {r: run(r, options, flow, extra) for r in routes}
    ids = sorted({s for q in seqs.values() for s in q}, key=lambda x: F.INDEX[x])
    rows = [{"id": s, "in": [r for r in routes if s in seqs[r]], "all": all(s in seqs[r] for r in routes),
             "ch": F.step(s).get("ch")} for s in ids]
    return {"routes": list(routes), "rows": rows}


def chapter_names(flow="measure"):
    return F.FLOWS.get(flow, F.FLOWS["measure"])["chapters"]


def pre_done():
    """機械がもうその状態なら出ない手順（つながっていれば自動で済む所）。「済んでいれば出ません」の印用。"""
    return ("power", "estop", "dial_mdi", "dial_mem", "estop_press", "estop_release")


# 道ごとに出る・出ない手順の「条件の札」（人が書いた表。needed の条件ごとに1つ）。
# 札が無い手順は、どの道でも出る（または機械の状態で変わる）手順。
COND_LABELS = {
    "params_manual": "パラメータを手で打つとき",
    "prog_manual": "プログラムを機械の側で用意するとき",
    "cond_check": "型式が分かっているとき",
    "rz_plan": "フルのあとセミを続けるとき",
    "rz_return": "フルのあとセミを続けたとき",
    "axis_on": "2軸の製品で、測る軸を有効にするとき",
    "axis_off": "2軸の製品のとき",
    "dial_ref": "書いた結果、原点の決め直しが要るとき",
    "jog_origin": "書いた結果、原点の決め直しが要るとき",
    "cycle_power": "電源の入れ直しが要るとき",
    "estop_press": "パラメータを書くとき",
    "estop_release": "パラメータを書いたあと",
    "dial_mdi": "機械のつまみが MDI でないとき",
    "dial_mem": "機械のつまみがメモリ運転でないとき",
    "power": "機械がつながっていないとき",
    "estop": "非常停止がかかっているとき（書く前に解除する設定のとき）",
    "counter0": "表示器を 0 にしてから測るとき",
    "start2": "表示器を 0 にしてから測るとき",
    "cond_div": "分割を測るとき",
    "cond_rep": "再現性を測るとき",
    "placement": "回転を測るとき・出し先に横置き／縦置きを分けるものがあるとき（1つの製品で最初の1回だけ）",
    "ws_backlash": "つながない道では出ません（機械を読めないため）／書いたときは書く表にまとめる",
}
for _s in ("ws_tools", "ws_check", "ws_plate", "ws_base", "ws_runout", "ws_height", "ws_air", "ws_lever", "ws_parallel",
           "ws_counter"):
    COND_LABELS[_s] = "傾斜を測るとき（1つの製品で最初の1回だけ）"
COND_LABELS["ws_record"] = "傾斜を測るとき"
COND_LABELS["ws_after"] = "傾斜を測るとき（続けて測る最後の1回のあと）"
COND_LABELS["machine_in"] = "機械につなぐ道（つながない道は別の頁で手で打つ）"
COND_LABELS["override"] = "駆動装置では出ません（制御装置の側で決まっている）"
COND_LABELS["prog_select"] = "駆動装置では、エリアとプログラムを選ぶ頁に変わります"
COND_LABELS["rz_skip_write"] = "（載せ替えで同じ状態なら書く手順は飛ばす）"


def label_of(step_id):
    """条件の文。名簿の手順は、出し先を直してあればその出し先から作る（元のままなら手で書いた文）。"""
    base = COND_LABELS.get(step_id, "")
    g = F._ASSIGN.get(step_id)
    if step_id in F.ASSIGNABLE and g is not None:
        from . import easy_dest as D
        tail = base[len("傾斜を測るとき"):] if base.startswith("傾斜を測るとき") else ""
        return D.label(g) + tail
    return base


def unlabeled(routes=("connect", "manual", "drive"), option_sets=((), ("tilt",), ("two_axis",), ("tilt", "two_axis"),
                                                                   ("renzoku",), ("division",), ("repeat",))):
    """道・切り替えによって出たり出なかったりするのに、条件の札が無い手順（試験が見る。札を足すべき所）。"""
    varying = set()
    for opts in option_sets:
        d = diagram(routes, opts)
        varying |= {r["id"] for r in d["rows"] if not r["all"]}
    for opts_a in option_sets:
        for opts_b in option_sets:
            a = {s for r in routes for s in run(r, opts_a)}
            b = {s for r in routes for s in run(r, opts_b)}
            varying |= (a ^ b)
    return sorted(s for s in varying if s not in COND_LABELS and s not in pre_done())


# 「機械に入れる」の中の頁の順は、画面と同じ関数（easy_machine_pages）を回して作る（2026-12-15。以前は手で書いた順だった）。
HOW_KEY = {"connect": "unit", "manual": "other", "drive": "drive"}
ROUTE_PAGES = {"connect": "connect", "manual": "manual", "drive": "drive"}
PAGE_COND = {"motor": "仮モーターで回すときだけ", "kind": "測り方を決めていないときだけ", "power": "電源の入れ直しが要るとき・書いたあと",
             "mparams": "パラメータを手で打つとき", "dprog": "駆動装置のプログラムを選ぶとき"}


def pages_for(route):
    """その道で「機械に入れる」の中に出る頁（名前の並び。本物の移り先の関数を回した結果）。
    つなぐ道には、仮モーターのときだけ出る頁（motor）も入れる（PAGE_COND で「仮モーターで回すときだけ」と印を付ける）。"""
    from . import easy_machine_pages as MP
    pages = MP.run(HOW_KEY.get(route, route))
    if route == "connect":
        pages = list(dict.fromkeys(pages[:pages.index("unit")] + [p for p in MP.run("temp") if p == "motor"] + pages[pages.index("unit"):]))
    return pages
