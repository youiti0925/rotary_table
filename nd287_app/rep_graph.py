# -*- coding: utf-8 -*-
"""再現性のグラフの部品（1つだけ）。通常画面・拡大・印刷・はじめてモード（測っている途中・結果）が同じ物を使う。

今までのソフト（IK220回転再現精度）と同じ表示（2026-12-23 ゆうさん「同じ表示にできるように直して」「印刷も含め」）:
横=測った順の通し番号、CW ○・CCW ×、上にその区切りの角度、区切りごとに縦の点線。
2026-12-25 ゆうさん「前再現のグラフ変更してって言ったやつ更新されてないね」: はじめてモードだけ、横が角度の古い形が残っていた。
再現のグラフを足す時は、ここの rep_scatter_xy・rep_curve_style・rep_axis を使う（別の形を作らない）。
"""
import pyqtgraph as pg
from . import pg_axis_fix  # noqa: F401  軸に倍率(x0.001)を付けない
from PySide6 import QtCore, QtGui

from .analysis import rep_unwrap
from .rs_format import fmt_angle

REP_COLORS = {"cw": "#1f77b4", "ccw": "#d62728"}


def rep_per_block(rep_data):
    """再現の1か所あたりの回数（読みが一番多い所の数。測っている途中は今までに取れた数）。"""
    return max([len(v) for v in (rep_data or {}).values()] or [0])


def rep_scatter_xy(rep_points, rep_data, per=None):
    """再現の読みを、グラフの点 {"cw": (x, y), "ccw": (x, y)} にする（x=測った順の通し番号 1〜、y=偏差["]）。

    今までのソフト（IK220回転再現精度）と同じ表示（2026-12-23 ゆうさん「同じ表示にできるように直して」「印刷も含め」）:
    横は 1か所目の1〜7回目が 1〜7、2か所目が 8〜14 …（4か所×7回なら 1〜28）。CW と CCW は同じ番号に並ぶ。
    前は横が角度で、同じ角度の7点が縦に重なり、1回ごとの動きが見えなかった。"""
    xs = {"cw": [], "ccw": []}
    ys = {"cw": [], "ccw": []}
    per = per or rep_per_block(rep_data)             # per: 1か所の回数が先に分かっている時（測っている途中に、点の横の位置が動かない）
    for (dirn, i), vals in (rep_data or {}).items():
        if rep_points is None or i >= len(rep_points) or dirn not in xs:
            continue
        angle = rep_points[i]
        for j, v in enumerate(vals):
            xs[dirn].append(i * per + j + 1)
            ys[dirn].append((rep_unwrap(angle, v) - angle) * 3600.0)
    return {k: (xs[k], ys[k]) for k in xs}


def rep_curve_style(k, size=8):
    """再現のグラフの点（今までのソフトと同じ形）: CW=○（中は空）、CCW=×（赤）。"""
    if k == "cw":
        return dict(pen=None, symbol="o", symbolSize=size, symbolBrush=None, symbolPen=pg.mkPen(REP_COLORS["cw"], width=1.6))
    return dict(pen=None, symbol="x", symbolSize=size, symbolBrush=REP_COLORS["ccw"], symbolPen=pg.mkPen(REP_COLORS["ccw"], width=1.0))


REP_LEGEND = [("○ CW", "#1f77b4"), ("× CCW", "#d62728")]


def rep_axis(plot, rep_points, rep_data, per=None):
    """再現のグラフの横軸を「回数」（測った順の通し番号）にする。下=回数の番号、上=その区切りの角度（0°・90° …）、
    区切りごとに縦の線。番号は幅に入るだけ出す（細い目盛りと方眼は1回ごと）。大きさが変わったら出し直す（印刷の時も）。"""
    plot._rep_axis_args = (rep_points, rep_data, per)
    per = per or rep_per_block(rep_data)
    blocks = len(rep_points) if rep_points is not None else 0
    if not getattr(plot, "_rep_axis_hooked", False):
        plot._rep_axis_hooked = True
        plot.getViewBox().sigResized.connect(
            lambda *_a, _p=plot: rep_axis(_p, *_p._rep_axis_args) if getattr(_p, "_rep_axis_args", None) else None)
    for it in getattr(plot, "_rep_lines", []):
        try:
            plot.removeItem(it)
        except Exception:
            pass
    plot._rep_lines = []
    bottom = plot.getAxis("bottom")
    plot.setLabel("bottom", "回数", units=None)
    if not per or not blocks:
        bottom.setTicks(None)
        plot.showAxis("top", False)
        return
    n = per * blocks
    fm = QtGui.QFontMetrics(bottom.style.get("tickFont") or plot.font())
    room = max(1, plot.getViewBox().width())
    step = 1
    while step < n and ((n + 1) / step) * (fm.horizontalAdvance(str(n)) + 5) > room:
        step += 1
    # 番号は最後の回（例 28）から step おきにそろえて出す（区切りは上の角度と点線で分かる）
    major = [(x, str(x)) for x in range(1, n + 1) if (n - x) % step == 0]
    bottom.setTicks([major, [(x, "") for x in range(1, n + 1)]])
    top = plot.getAxis("top")
    plot.showAxis("top", True)
    top.setStyle(tickLength=0)
    top.setTicks([[(i * per + (per + 1) / 2.0, fmt_angle(rep_points[i])) for i in range(blocks)], []])
    for i in range(1, blocks):
        ln = pg.InfiniteLine(pos=i * per + 0.5, angle=90, movable=False,
                             pen=pg.mkPen("#64748b", width=1, style=QtCore.Qt.DashLine))
        plot.addItem(ln, ignoreBounds=True)
        plot._rep_lines.append(ln)
    plot.setXRange(0.0, n + 1.0, padding=0)             # 両端の点が枠にかからないよう、1回ぶん空ける


def rep_axis_off(plot):
    """再現の横軸（回数）をやめて、ふつうの角度の軸へ戻す。"""
    plot._rep_axis_args = None
    for it in getattr(plot, "_rep_lines", []):
        try:
            plot.removeItem(it)
        except Exception:
            pass
    plot._rep_lines = []
    plot.showAxis("top", False)
    plot.getAxis("bottom").setTicks(None)
    plot.setLabel("bottom", "指令角度", units="°")
