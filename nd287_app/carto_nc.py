"""CARTO の通し測定で機械を動かすプログラム（サブプロなし・1本・差し分指令）。

2026-12-16 に 27号機で通した形そのまま。
- 測る所: ドウェル 5 秒（CARTO の安定時間 1 秒 + 4 秒。利用者「＋4秒では失敗なし」）
- 行き過ぎ: CARTO のオーバーランと同じ量を行き過ぎて 1 秒待ち、戻って測る
- 測定と測定の間: 長いドウェル（アプリがこれを読んで CARTO を次の条件に替える）
"""
from __future__ import annotations

from . import fanuc

DWELL = 5.0
OVERRUN_DWELL = 1.0
SWITCH_DWELL = 150.0          # 切り替えは停止の検出10秒＋保存＋条件→開始待ち60〜66秒（実測）。120では余裕が少ない


def _num(v):
    text = f"{v:.4f}".rstrip("0")          # 2.5→"2.5"・4.0→"4."（FANUC は小数点が要る）
    return text


def build(sections, *, number, axis="A", comment="CARTO MEASURE", switch_dwell=SWITCH_DWELL, home=None):
    """sections（carto_run.Conditions の並び）→ (プログラムの行, 測る回数)。

    home（傾斜）: 各測定の最初の角度へ機械座標（G53）で動いてから測り、最後に home へ戻る。
    今どこにいても同じ所へ行く（差し分だけだと、始める位置が違うと行き過ぎる）。
    """
    lines = ["%", f"O{number}({comment})", "G91"]
    shots = 0

    def move(v):
        lines.append(f"G00{axis}{_num(v)}")

    def dwell(sec):
        lines.append(f"G04X{_num(sec)}")

    def approach(c, sign):
        """sign=+1 行き（手前に下がってから進んで測る）／-1 戻り。"""
        nonlocal shots
        move(-sign * c.overrun)
        dwell(OVERRUN_DWELL)
        move(sign * c.overrun)
        dwell(DWELL)
        shots += 1

    def step(v):
        nonlocal shots
        move(v)
        dwell(DWELL)
        shots += 1

    for i, c in enumerate(sections):
        if i:
            dwell(switch_dwell)
        if home is not None:
            lines.extend([f"G90G53G00{axis}{_num(c.first)}", "G91"])
            dwell(OVERRUN_DWELL)
        if c.sequence == "pendulum":                 # その位置で連続（CARTO が作る見本と同じ順）
            for t in range(c.targets):
                if t:
                    step(c.interval)
                else:
                    approach(c, +1)
                approach(c, -1)
                for _ in range(c.runs - 1):
                    approach(c, +1)
                    approach(c, -1)
        else:                                        # ぐるぐる（行き全部 → 戻り全部）
            for _ in range(c.runs):
                approach(c, +1)
                for _ in range(c.targets - 1):
                    step(c.interval)
                approach(c, -1)
                for _ in range(c.targets - 1):
                    step(-c.interval)
    if home is not None:
        lines.extend([f"G90G53G00{axis}{_num(home)}", "G91"])
    lines += ["M30", "%"]
    return lines, shots


READ_DWELL = 7.0              # 画面の数値を読むときの停止（待ち2.5秒＋3回読み約2秒＋余裕。利用者「6〜7秒」）
READ_OVERRUN = 1.0            # テストを走らせないので XR20 は追わない。レーザーが届く範囲に小さくする


def build_read(c, *, number, axis="A", comment="CARTO READ", overrun=READ_OVERRUN):
    """画面の数値を読む用（行き全部 → 帰り全部）。(行, 読む回数)。停止は1点ごとに別のブロック。"""
    lines = ["%", f"O{number}({comment})", "G91"]
    lines += [f"G00{axis}{_num(-overrun)}", f"G04X{_num(OVERRUN_DWELL)}", f"G00{axis}{_num(overrun)}",
              f"G04X{_num(READ_DWELL)}"]
    for _ in range(c.targets - 1):
        lines += [f"G00{axis}{_num(c.interval)}", f"G04X{_num(READ_DWELL)}"]
    lines += [f"G00{axis}{_num(overrun)}", f"G04X{_num(OVERRUN_DWELL)}", f"G00{axis}{_num(-overrun)}",
              f"G04X{_num(READ_DWELL)}"]
    for _ in range(c.targets - 1):
        lines += [f"G00{axis}{_num(-c.interval)}", f"G04X{_num(READ_DWELL)}"]
    lines += ["M30", "%"]
    return lines, 2 * c.targets


def nc_bytes(lines):
    return fanuc.nc_bytes("\n".join(lines) + "\n")
