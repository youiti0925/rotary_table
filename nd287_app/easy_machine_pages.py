# -*- coding: utf-8 -*-
"""「機械に入れる」の中の頁の順（Qt なし。2026-12-15）。

頁の移り先の決め方を、画面のコード（easy_machine_in_ui）から外した。画面はここの after() / first() で次の頁を決める。
流れ図（easy_routes）も同じ関数を回して頁の並びを作る＝画面の動きと流れ図が食い違わない（以前は「手で書いた順」だった）。
画面の状態に頼る分かれ目だけ、引数で受ける（temp=仮モーターで回す・set_kind=測り方の登録が使える・has_products=製品が決まっている・
how_first=「何で回しますか」が先・how_touched=先に答えた）。
"""
from __future__ import annotations

PAGES = ("order", "how", "kind", "drive", "motor", "unit", "connect", "decide", "switch", "write", "fssb", "power", "prog", "mparams", "mprog", "dprog")


def first(how_first=True, switch=False):
    """最初の頁。switch=True は、用意した値でのフル⇔セミの切替（伝票番号などを聞かない）。"""
    if switch:
        return "switch"
    return "how" if how_first else "order"


def after(page, *, key=None, temp=False, set_kind=True, has_products=True, how_first=True, how_touched=False, manual_products=True,
          nothing_to_write=False, full=False):
    """page の次の頁。最後（機械に入れる画面が終わる）なら None。
    key: 「何で回しますか」の答え（unit=社内の号機 / temp=仮モーター / drive=駆動装置 / other=そのほか）。"""
    if page == "how":
        if key == "other":
            return "order" if (how_first and not has_products) else ("mparams" if manual_products else "mprog")
        if key == "drive":
            return "drive" if (not how_first or has_products) else "order"
        if not has_products and how_first:
            return "order"
        return "kind" if set_kind else ("motor" if key == "temp" else "unit")
    if page == "order":
        if how_first and how_touched:
            return None if key is None else after("how", key=key, temp=temp, set_kind=set_kind, has_products=True,
                                                 how_first=how_first, manual_products=manual_products)
        return "how"
    if page == "kind":
        return "motor" if temp else "unit"
    if page == "motor":
        return "unit"
    if page == "drive":
        return "dprog"
    if page == "unit":
        return "connect"
    if page == "connect":
        return "decide" if has_products else "order"
    if page == "decide":
        return "prog" if nothing_to_write else "write"
    if page in ("switch", "write"):
        if page == "switch":
            return "write"
        return "fssb" if full else "power"                 # フルクロ: FSSB 画面で別置の口を入れてから、電源の入れ直し
    if page == "fssb":
        return "power"
    if page == "power":
        return "prog"
    if page == "mparams":
        return "mprog"
    return None                                            # prog / mprog / dprog は、機械に入れる画面の終わり


def run(key, *, how_first=True, set_kind=True, manual_products=True, nothing_to_write=False, switch=False, full=False):
    """「何で回しますか」の答え key で、最初から最後まで回したときの頁の並び。
    key: unit / temp / drive / other。製品はもう決まっている（伝票番号の頁を通る）ものとして回す。"""
    out = []
    page = first(how_first, switch)
    guard = 0
    while page and guard < 30:
        out.append(page)
        guard += 1
        if page == "how":
            if how_first and "order" not in out:           # 先に答える: 伝票番号の頁を通ってから、その答えで先へ進む
                page = "order"
                continue
            page = after("how", key=key, set_kind=set_kind, manual_products=manual_products, how_first=False, has_products=True)
        elif page == "order":
            page = "how" if not how_first else after("how", key=key, set_kind=set_kind, manual_products=manual_products,
                                                    how_first=False, has_products=True)
            if page == "how":
                continue
        else:
            page = after(page, key=key, temp=(key == "temp"), set_kind=set_kind, has_products=True, how_first=False,
                         manual_products=manual_products, nothing_to_write=nothing_to_write, full=full)
    return out
