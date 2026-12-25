# -*- coding: utf-8 -*-
"""フルクロにするときの FSSB（別置検出器の口）の案内と確かめ（Qt なし。2026-12-18）。

**アプリはこの番号を書かない。** FANUC の説明書では、FSSB の番号は SYSTEM→FSSB の画面で入れる
（0i-D 接続説明書 B-64303EN-1/02「軸制御」: パラメータ画面や G10 で入れず、FSSB 画面だけで入れる。
  0i-F パラメータ説明書 B-64610EN/01: 24096〜24103 が口の番号。JF101=1〜、使わない口は 0。自動設定では画面の入力で入る）。
アプリは「どこに差したか」を軸ごとに人に聞き、画面で入れてもらい、電源を入れ直したあとに読んで確かめる。
社内の機械は、ふだん別置の口に何もつないでいない（BASIC は 0）。だから機械の今の値を初めの値にしない。

番号の型（社内の BASIC・35号機の控え 2026-12-18 で確かめた）:
  "24096"  N24096（軸型）= 口の番号                                 … 0i-F など
  "1936"   N01905 の #6=1（1台目の検出器ユニット）と N01936 = 口の番号−1 … 0i-D など
実機でこの案内どおりに設定して確かめることは、まだしていない。
"""
from pathlib import Path

from . import easy_machine_in as M
from . import easy_switch as ES
from . import fanuc_param

PORTS = (1, 2, 3, 4)
USE_SDU_BIT = 6                                  # N01905 #6
SCREEN_NUMBERS = (1905, 1936, 1937) + tuple(range(24096, 24104))     # FSSB 画面で入れる番号（アプリは書かない）


def raw_of(job):
    """書く前の控えのパラメータ。読めなければ ""。"""
    try:
        return (Path(job["backup_folder"]) / "パラメータ.DAT").read_bytes().decode("cp932", errors="replace")
    except (OSError, KeyError, TypeError):
        return ""


def style(raw):
    """この機械の口の番号の型。無い（検出器ユニットの番号が控えに無い）なら ""。"""
    if fanuc_param.get_value(raw, 24096, "A1") is not None:
        return "24096"
    if fanuc_param.get_value(raw, 1936, "A1") is not None and fanuc_param.get_value(raw, 1905, "A1") is not None:
        return "1936"
    return ""


def _int(v):
    try:
        return int(str(v).strip())
    except ValueError:
        return 0


def _port(kind, read, n):
    """read(番号, 軸番号) → 値の文字。口の番号（0＝割り当て無し）。"""
    if kind == "24096":
        return _int(read(24096, n))
    bits = str(read(1905, n) or "").strip()
    if len(bits) != 8 or bits[7 - USE_SDU_BIT] != "1":
        return 0
    return _int(read(1936, n)) + 1


def current(raw, kind, n):
    return _port(kind, lambda no, a: fanuc_param.get_value(raw, no, f"A{a}"), n)


def strip(job):
    """書く一覧から、FSSB 画面で入れる番号を外す（製品データが違っていても、アプリは書かない）。元の job は変えない。"""
    keys = {(int(it["no"]), str(it.get("label") or "")) for it in job["items"] if int(it["no"]) in SCREEN_NUMBERS}
    return M.exclude_items(job, keys) if keys else job


def needs(job, raw=None):
    """口を聞く軸 [{"axis","n","now"}]。書いたあとフルクロになる軸で、機械に指定の番号があるものだけ。"""
    raw = raw_of(job) if raw is None else raw
    kind = style(raw)
    if not kind:
        return []
    out = []
    for letter in job.get("axes") or []:
        if letter not in M.AXES:
            continue
        n = M.AXES.index(letter) + 1
        # fssb_axes: 値を書かなくても、フルクロで測る軸（製品データがセミでフルクロに切り替えて測る。2026-12-18）
        if job.get("fssb_skip"):                  # 値を書かない道: 聞くのは、いまフルクロで測る軸だけ
            if letter in (job.get("fssb_axes") or ()):
                out.append({"axis": letter, "n": n, "now": current(raw, kind, n)})
        elif letter in (job.get("fssb_axes") or ()) or ES.loop_of(fanuc_param.value_on_axis(job["newtext"], ES.LOOP_NO, n)) == "full":
            out.append({"axis": letter, "n": n, "now": current(raw, kind, n)})
    return out


def problem(raw, asked, picks):
    """選び方で止める理由（無ければ ""）。picks は {軸番号: 口}。"""
    left = [a["axis"] for a in asked if picks.get(a["n"]) not in PORTS]
    if left:
        return "・".join(f"{x}軸" for x in left) + "の口を選んでください"
    chosen = [picks[a["n"]] for a in asked]
    if len(set(chosen)) != len(chosen):
        return "2つの軸で同じ口は選べません"
    kind, mine = style(raw), {a["n"] for a in asked}
    for a in asked:
        for m in range(1, 33):
            if m not in mine and fanuc_param.get_value(raw, 1815, f"A{m}") is not None \
                    and current(raw, kind, m) == picks[a["n"]]:
                return (f"口 {picks[a['n']]} は、機械では別の軸（A{m}）に割り当ててあります。"
                        f"差した所を確かめてください。合っていれば、FSSB画面で A{m} の番号を 0 にしてから、控えを取り直します")
    return ""


def done_already(asked, picks):
    return bool(asked) and all(a["now"] == picks.get(a["n"]) for a in asked)


def read_back(client, job):
    """電源を入れ直したあと、口の番号を読んで確かめる（読むだけ）。戻り値は check_readback の行と同じ形。"""
    want = job.get("fssb_want") or {}
    kind = style(raw_of(job))
    if not want or not kind:
        return []

    def read(no, n):
        return client.call("param_read", {"no": no, "label": f"A{n}"}).get("value")

    out = []
    for n, port in sorted(want.items()):
        now = _port(kind, read, int(n))
        axis = M.AXES[int(n) - 1]
        ok = now == port
        out.append({"no": 24096 if kind == "24096" else 1936, "label": f"A{n}", "fssb": True, "ok": ok,
                    "want": f"口 {port}", "now": f"口 {now}" if now else "割り当て無し",
                    "note": "" if ok else f"FSSB画面の軸設定で、{axis}軸の M1 を {port} にして［SETTING］、電源を入れ直してください"})
    return out


def semi_leftover(raw, newtext, axes=None):
    """書いたあとセミクロになる軸のうち、機械に別置の口（FSSB の M1）が割り当てたまま残っている軸の文字 [("X", 口)]。
    社内のセミの BASIC は全軸 M1=0。アプリは FSSB の番号を書かないので、人が FSSB 画面で 0 に戻す（案内の1行を出すだけ。止めない）。
    axes: 調べる軸番号（1〜）の集まり。None なら全軸。"""
    kind = style(raw)
    if not kind:
        return []
    out = []
    for n in range(1, 9):
        if axes is not None and n not in axes:
            continue
        new1815 = fanuc_param.value_on_axis(newtext, ES.LOOP_NO, n) if newtext else None
        if ES.loop_of(new1815) != "semi":
            continue
        port = current(raw, kind, n)
        if port:
            out.append((M.AXES[n - 1], port))
    return out


def m1_line(leftover):
    """案内の1行。"""
    return "・".join(f"{a}軸" for a, _p in leftover) + "：FSSBの軸設定で、" + \
        "・".join(f"{a}軸" for a, _p in leftover) + "の M1 を 0 にして［SETTING］。そのあと電源を入れ直します（セミクロでは別置の口を使いません）"


def readback_left(client, job, newtext_axes=None):
    """電源を入れ直したあと、M1 が残っている軸を読む（読むだけ）。戻り値は [("X", 口)]。"""
    raw = raw_of(job)
    kind = style(raw)
    if not kind:
        return []
    left = semi_leftover(raw, job.get("newtext"), newtext_axes)
    out = []

    def read(no, n):
        return client.call("param_read", {"no": no, "label": f"A{n}"}).get("value")

    for a, _p in left:
        n = M.AXES.index(a) + 1
        now = _port(kind, read, n)
        if now:
            out.append((a, now))
    return out
