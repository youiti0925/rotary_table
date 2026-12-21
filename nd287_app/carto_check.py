# -*- coding: utf-8 -*-
"""取り込んだ CARTO の結果に、点のずれ（1段ぶんの飛び）が無いかを調べる（Qt なし・読むだけ。2026-12-21 ゆうさん）。

ウォーム往路の最初の6点を CARTO が 0.5° ずれて拾った件のように、並んだ測定点のあいだで偏差が「指令の1段ぶん」近く飛んだら、
点が1段ずれて取られた疑いとして知らせる。本物の偏差は数秒角〜数十秒角なので、1段ぶんの4割より大きく飛ぶことは普通に無い。
"""
from . import carto_import

JUMP_RATIO = 0.4          # 隣の点との偏差の差が、指令の間隔のこの割合を超えたら飛びとみなす
SEC_PER_DEG = 3600.0


def find_jumps(targets, measured):
    """targets（指令角[°]の並び）と measured（測定値[°]）から、飛びの一覧 [(番号(0始まり), 指令角, 飛び[秒角])]。"""
    n = min(len(targets), len(measured))
    if n < 3:
        return []
    devs = [(measured[i] - targets[i]) * SEC_PER_DEG for i in range(n)]
    gaps = sorted(abs(targets[i + 1] - targets[i]) for i in range(n - 1))
    pitch = gaps[len(gaps) // 2] * SEC_PER_DEG                     # 指令の間隔（中央値）
    out = []
    for i in range(1, n):
        jump = devs[i] - devs[i - 1]
        if abs(jump) > pitch * JUMP_RATIO:
            out.append((i, targets[i], jump))
    return out


def check_files(paths):
    """RTA の一覧を読んで、飛びがあれば人に見せる文の一覧を返す。読めないものは飛ばす（取り込みの邪魔をしない）。"""
    lines = []
    for p in paths:
        try:
            r = carto_import.read_rta(p)
        except Exception:
            continue
        title = r["name"]["title"]
        for direction, (t, m) in r["series"].items():
            for i, target, jump in find_jumps(t, m):
                lines.append(f"★{title}（{'行き' if direction == 'cw' else '帰り'}）{i + 1} 点目（指令 {target:g}°）で、"
                             f"偏差が {jump:+.0f} 秒角飛んでいます。点が1段ずれて取られたかもしれません。測り直しを考えてください")
    return lines
