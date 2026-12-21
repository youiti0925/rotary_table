"""「運転中なのに軸が動かない」の理由を、PMC の信号から言う（Qt なし・読むだけ）。

2026-12-21 18号機: FOCAS で起動して運転中になったのに、Z が 0° のまま動かなかった。
信号の番地は FANUC の標準（31i・M系）。機械メーカーのラダーで変えてあれば合わない（理由の文は「考えられる」と言い切らない）。
  G0007.1 STLK（スタートロック）・G0008.0 *IT（全軸インターロック）・G0008.4 *ESP・G0008.5 *SP（送り停止）
  G0012 送りオーバーライド（*FV0〜7。255−％。0xFF＝0%）・G0044.1 MLK（マシンロック）・G0130 *ITx（軸ごとのインターロック）
  G0124 DTCHx・F0110 MDTCHx（軸の取り外し）・F0.4 SPL（送り停止ランプ）
"""
from __future__ import annotations

from . import easy_flow


def read_signals(client):
    """PMC を読む。戻り {"g7","g8","g12","g44","g130","g124","f0","f110"}（読めない所は None）。"""
    def one(area, start, end=None):
        try:
            return list((client.call("pmc_read", {"area": area, "start": start, "end": end if end is not None else start}) or {}).get("bytes") or [])
        except Exception:
            return None
    g = one("G", 7, 12)                       # G7〜G12
    sig = {"g7": g[0] if g else None, "g8": g[1] if g and len(g) > 1 else None, "g12": g[5] if g and len(g) > 5 else None}
    for key, area, no in (("g44", "G", 44), ("g130", "G", 130), ("g124", "G", 124), ("f0", "F", 0), ("f110", "F", 110)):
        b = one(area, no)
        sig[key] = b[0] if b else None
    return sig


def override_percent(g12):
    """G0012 から送りオーバーライド[%]（255−値。標準の割り当てのとき）。"""
    return None if g12 is None else max(0, 255 - int(g12))


def causes(sig, axis_names=None, axis=""):
    """動かない原因の候補（文の並び）。見つからなければ []。"""
    out = []
    bit = lambda v, n: None if v is None else bool(int(v) >> n & 1)    # noqa: E731
    if sig.get("g12") is not None and int(sig["g12"]) == 0xFF:
        out.append("送りオーバーライドが 0% です（G0012）。操作盤の送りオーバーライドのつまみを 100% 側へ回してください")
    if bit(sig.get("g8"), 5) is False:
        out.append("送り停止の信号（*SP・G0008.5）が効いています。操作盤の送り停止の状態（ランプ）を確かめてください")
    elif bit(sig.get("f0"), 4):
        out.append("送り停止のランプ（SPL・F0.4）が点いています。操作盤の「送り停止」を戻してください")
    if bit(sig.get("g8"), 4) is False:
        out.append("非常停止の信号（*ESP・G0008.4）が入っています")
    if bit(sig.get("g8"), 0) is False:
        out.append("全軸インターロック（*IT・G0008.0）が効いています。扉や油圧などの条件を確かめてください")
    if bit(sig.get("g7"), 1):
        out.append("スタートロック（STLK・G0007.1）が入っています")
    if bit(sig.get("g44"), 1):
        out.append("マシンロック（MLK・G0044.1）が入っています。画面の座標だけが動き、軸は動きません。操作盤のマシンロックを切ってください")
    names = [str(n).upper() for n in (axis_names or [])]
    letter = str(axis or "").upper()[:1]
    if letter and letter in [n[:1] for n in names]:
        i = [n[:1] for n in names].index(letter)
        if bit(sig.get("g130"), i) is False and i < 8:
            out.append(f"{letter}軸のインターロック（*ITx・G0130 のビット{i}）が効いています")
        det = easy_flow.detached_axes(names, sig.get("g124"), sig.get("f110"))
        if letter in det:
            out.append(f"{letter}軸が「軸取り外し」になっています（G0124/F0110）。運転は進みますが、その軸は動きません。"
                       "操作盤のスイッチで有効に戻してください")
    return out


def explain(client, axis_names=None, axis=""):
    """読んで、原因の候補を文にする。見つからなければ ""。読めなければ ""（言い当てられないときは黙る）。"""
    sig = read_signals(client)
    if all(v is None for v in sig.values()):
        return ""
    found = causes(sig, axis_names, axis)
    return "運転中なのに軸が動いていません。考えられる理由: " + "／".join(found) if found else ""
