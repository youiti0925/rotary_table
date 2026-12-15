# -*- coding: utf-8 -*-
"""写真の上の印（橙の丸・矢印・番号）を描く（2026-12-15。設計 §3-3）。印は写真に焼き込まない: 位置は表（easy_steps_store の「写真の印」）に持ち、
見せるときにここで重ねる。元の写真のファイルは変えない。"""
from __future__ import annotations

import hashlib
import math
import tempfile
from pathlib import Path

from PySide6 import QtCore, QtGui

ORANGE = QtGui.QColor("#F0A400")
DARK = QtGui.QColor("#2A1E00")


def draw(img, marks):
    """QImage / QPixmap の上に印を描く（その場で描き込む）。"""
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    w, h = img.width(), img.height()
    base = max(w, h)
    lw = max(3, base // 160)
    for m in marks or []:
        pen = QtGui.QPen(ORANGE, lw)
        pen.setCapStyle(QtCore.Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(QtCore.Qt.NoBrush)
        if m["t"] == "o":
            r = m["r"] * base
            p.drawEllipse(QtCore.QPointF(m["x"] * w, m["y"] * h), r, r)
        elif m["t"] == "a":
            x1, y1, x2, y2 = m["x"] * w, m["y"] * h, m["x2"] * w, m["y2"] * h
            p.drawLine(QtCore.QPointF(x1, y1), QtCore.QPointF(x2, y2))
            ang = math.atan2(y2 - y1, x2 - x1)
            hl = max(14, base // 40)
            for da in (math.radians(150), math.radians(-150)):
                p.drawLine(QtCore.QPointF(x2, y2), QtCore.QPointF(x2 + hl * math.cos(ang + da), y2 + hl * math.sin(ang + da)))
        elif m["t"] == "n":
            r = max(14, base // 40)
            c = QtCore.QPointF(m["x"] * w, m["y"] * h)
            p.setBrush(ORANGE)
            p.setPen(QtCore.Qt.NoPen)
            p.drawEllipse(c, r, r)
            p.setPen(DARK)
            f = p.font()
            f.setBold(True)
            f.setPixelSize(int(r * 1.3))
            p.setFont(f)
            p.drawText(QtCore.QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r), QtCore.Qt.AlignCenter, str(m["n"]))
    p.end()
    return img


def marked_image(path, marks):
    img = QtGui.QImage(str(path))
    if img.isNull() or not marks:
        return img
    img = img.convertToFormat(QtGui.QImage.Format_RGB32)
    return draw(img, marks)


def marked_path(path, marks):
    """印を重ねた写真の一時ファイル（元は変えない）。印が無ければ元のパスのまま。"""
    if not marks:
        return Path(path)
    from . import easy_steps_store as S
    p = Path(path)
    try:
        key = hashlib.sha1(("%s|%s|%s" % (p, p.stat().st_mtime_ns, S.format_marks(marks))).encode("utf-8")).hexdigest()[:16]
    except OSError:
        return p
    out = Path(tempfile.gettempdir()) / "nd287_marked" / (key + ".png")
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        img = marked_image(p, marks)
        if img.isNull() or not img.save(str(out), "PNG"):
            return p
    return out
