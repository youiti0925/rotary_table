"""CARTO の画面の実測値を、機械が止まっているあいだに読んで記録する（Qt なし）。

2026-12-16 利用者: フルクロのウォーム 0.002°刻みは、公差 0.001° でも CCW がロストモーションで取れない。
CARTO の取得（公差の中に入ったら記録）を使わず、右上の角度の表示を読む。公差に関係なく行きも帰りも残る。

機械は読むだけ。起動は人が押す。CARTO の画面の数値が実際の角度に追従することは、実機で確かめること。
"""
from __future__ import annotations

import math
import re
import time
from datetime import datetime

from .carto_run import CartoError

READ_AFTER = 2.5          # 停止してからこの秒数は待つ（プログラムの停止は 7 秒）
SPREAD = 0.0001           # 3回の読みの差がこれ以下なら落ち着いた（度。約 0.4″）
MRAD_PER_DEG = math.pi / 180.0 * 1000.0

_ANGLE = re.compile(r"^\s*([-+]?\d+(?:\.\d+)?)\s*°?\s*$")


def parse_angle(text):
    """「2.50464°」→ 2.50464。表示が無い（-.-----°）ときは None。"""
    m = _ANGLE.match((text or "").replace("−", "-"))
    return float(m.group(1)) if m else None


def targets_in_order(c):
    """プログラムで測る順の指令角度（行き全部 → 帰り全部）。"""
    up = [round(c.first + i * c.interval, 6) for i in range(c.targets)]
    return up, up[::-1]


def read_stops(client, read_angle, count, *, say=lambda t: None, stop_requested=lambda: False,
               start_limit=3600.0, clock=time.monotonic, sleep=time.sleep, skip_current=False, on_count=None):
    """停止のたびに1回読む。行き過ぎの短い停止は読まない。count 個そろったら返す。

    停止の区切りは FOCAS のブロックの数（blk）で見分ける（0.002° の移動は一瞬で、「移動中」を見逃すため）。
    skip_current: 今の停止（前の段からの切り替えの待ち）は測る点ではないので読まない。
    """
    values, began, ran = [], clock(), False
    block, since, taken, samples = None, None, False, []
    if skip_current:
        s = client.call("status")
        if s.get("text", {}).get("run") == "運転中":
            block, taken = s.get("blk"), True
    while len(values) < count:
        if stop_requested():
            raise CartoError("stopped", "中止しました")
        s = client.call("status")
        text = s.get("text", {})
        now = clock()
        if text.get("alarm") not in (None, "", "なし", "書込許可のみ（SW0100）") or text.get("emergency") not in (None, "", "なし"):
            raise CartoError("machine", "機械がアラームか非常停止です")
        if text.get("run") == "運転中":
            ran = True
            if text.get("motion") in ("ドウェル", "ドゥエル"):
                if "blk" not in s:
                    raise CartoError("machine", "機械の実行中のブロックが読めないので、止まった所を区切れません")
                if s["blk"] != block:
                    if since is not None and not taken and now - since >= READ_AFTER:
                        raise CartoError("data_loss", f"{len(values) + 1}点目は、停止中に表示が落ち着かず読めませんでした")
                    block, since, taken, samples = s["blk"], now, False, []
                if not taken and now - since >= READ_AFTER:
                    v = read_angle()
                    if v is None:
                        raise CartoError("screen", "CARTO の角度の表示が読めません（XR20 の接続とレーザーを確かめてください）")
                    samples = (samples + [v])[-3:]
                    if len(samples) == 3 and max(samples) - min(samples) <= SPREAD:
                        values.append(sorted(samples)[1])
                        taken = True
                        say(f"読みました {len(values)}/{count}: {values[-1]:.5f}°")
                        if on_count is not None:
                            on_count(len(values))
        elif ran and text.get("run") == "リセット":
            raise CartoError("short_program", f"プログラムが途中で終わりました（{len(values)}/{count} 点）")
        elif not ran and now - began > start_limit:
            raise CartoError("not_started", "機械が起動されません")
        sleep(0.5)
    return values


def deviations(c, values):
    """読んだ角度（行き→帰りの順）→ (行きの偏差, 帰りの偏差)。単位は度。行きの最初の点を 0 にする。"""
    up, down = targets_in_order(c)
    n = c.targets
    if len(values) != 2 * n:
        raise CartoError("data_loss", f"点が足りません（{len(values)}/{2 * n}）")
    zero = values[0]
    moved = [v - zero for v in values]
    sign = -1.0 if moved[n - 1] * (up[-1] - up[0]) < 0 else 1.0     # 表示の向きが逆のとき
    out = [sign * m - (t - up[0]) for m, t in zip(moved, up + down)]
    if max(abs(d) for d in out) > max(abs(c.interval) * 3, 0.02):
        raise CartoError("data_loss", "読んだ角度が指令と合いません（表示が追従していないか、別の場所を読んでいます）")
    return out[:n], out[n:]


def to_rta(c, values, date=None):
    """既存の「ロード」で読める形（回転軸の RTA と同じ欄だけ）にする。"""
    up, _down = targets_in_order(c)
    cw, ccw = deviations(c, values)
    n = c.targets
    lines = ["HEADER::", "File type: RTA", "Owner: Angle", "", "USER-TEXT::",
             f"Date: {(date or datetime.now()).strftime('%Y-%m-%d')}", "", "TARGET DATA::",
             f"Target-count: {n}", "Targets:"] + [f"{t:g}" for t in up] + ["", "DEVIATIONS::", "Run Target Data:"]
    lines += [f"1 {i + 1} {d * MRAD_PER_DEG:.9f}" for i, d in enumerate(cw)]
    lines += [f"2 {n - i} {d * MRAD_PER_DEG:.9f}" for i, d in enumerate(ccw)]
    return "\n".join(lines) + "\n"
