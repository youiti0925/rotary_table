# -*- coding: utf-8 -*-
"""ピッチエラー補正 成績書（A4横・1枚目グラフ／2枚目補正表）を QPainter で描く。

設計: /mnt/project-files/設計/客先向けピッチエラー補正の印刷_設計_20261222.md（2026-12-22 ゆうさん「客先向けだから綺麗さを」
「社内用でこれ使いたいからのこしておいて」「客先だと社内の規格番号と他のパラメータはいらない」）。
配置の数字は全部 mm（用紙の左上が原点）。画面のグラフを写した絵は使わない（線がぼけない・字の大きさを決められる）。

  page_data(...)   … 測ったデータ → 描く中身（辞書1つ。Qt なし）
  draw(paint_device_painter, mm, page, pages, d) … 1頁を描く
  print_to(printer, d) / save_pdf(path, d)
"""
import math

from . import fanuc_pcorr, meldas_pcorr
from .analysis import pp
from .pcorr import apply_compensation, compensation_table, zeroed_wheel_series

NAVY, INK, SUB, GRID = "#1e3a8a", "#1a1a1a", "#555555", "#d9dce1"
CW, CCW, TINT, FRAME = "#1f5fa8", "#c8452c", "#eef2fa", "#9aa0a8"
ROWS_ONE = 40          # これを超えたら表を左右2列
ROWS_PAGE = 80         # これを超えたら次の頁へ


# ---------- 中身（Qt なし） ----------

def comp_rows(data, interval, unit, params, maker="fanuc", old=None):
    """補正表の行: angle, cw, ccw, abs(0°基準), diff(前の点との差), pno(補正点番号), acw, accw。
    番号・補正量・差は、機械用のパラメータ（fanuc_pcorr／meldas_pcorr）と同じ値。"""
    table = compensation_table(data, interval, unit, old=old)
    if not table:
        return [], {}
    after = apply_compensation(data, table)
    look = {k: {round(a, 6): v for a, v in zip(*after[k])} for k in after}
    if maker == "meldas":
        by_angle = {round(a, 6): (no, v, None) for no, a, v in params.get("data", [])}
    else:
        by_angle = {round(a, 6): (None, c, None) for a, c in params.get("abs_points", [])}
        ref_no = next((v for n, _ax, v, _d in params.get("config", []) if n == 3620), None)
        by_angle[0.0] = (ref_no, 0, None)                 # 0° から測った時の基準点（差は無い）
        by_angle.update({round(a, 6): (no, c, inc) for no, a, c, inc in params.get("points", [])})
    out = []
    for r in table:
        a = round(r["angle"], 6)
        no, units, inc = by_angle.get(a, (None, r["units"], None))
        out.append(dict(angle=r["angle"], cw=r["cw"], ccw=r["ccw"], abs=units, diff=inc, pno=no,
                        acw=look.get("wheel_cw", {}).get(a), accw=look.get("wheel_ccw", {}).get(a)))
    return out, after


def page_data(data, interval, unit, *, model="", machine="", date="", tilt=False, params=None, maker="fanuc",
              spec=None, repeat=None, repeats=0, customer=True, badge=False, old=None):
    """描く中身。params=機械用のパラメータ（無ければ番号は初めの値で作る）。spec=accuracy_spec の {項目: 行}。
    badge: 判定の札を刷るか（CW・CCW それぞれで見る。2026-12-22 ゆうさん「客先の紙に「合格」の札を刷らない」）。"""
    table = compensation_table(data, interval, unit, old=old)
    if not table:
        return None
    if params is None:
        kw = dict(interval_deg=interval, detect_unit_deg=unit, rotary=not tilt)
        params = (meldas_pcorr.build_pitch_params(table, **kw) if maker == "meldas" else
                  fanuc_pcorr.build_pitch_params(table, start_no=0, **kw))
    rows, after = comp_rows(data, interval, unit, params, maker, old=old)
    before = zeroed_wheel_series(data)
    t = before["wheel_cw"][0]
    step = t[1] - t[0] if len(t) > 1 else interval
    item = "傾斜角精度" if tilt else "割出精度"
    spec = spec or {}

    def limit(name):
        r = spec.get(name)
        note = (r or {}).get("note") or ""
        if not r or r.get("pm") or (r.get("check") and not note.startswith("ピッチエラー補正")):
            return None
        return dict(limit=r["limit"], note=note, source=str(r.get("source") or "").split(" ")[0])

    lim, rlim = limit(item), limit("再現精度")
    met = {k: (pp(before[k][1]), pp(after[k][1])) for k in ("wheel_cw", "wheel_ccw") if k in before and k in after}
    if maker == "meldas":
        cfg = [(f"#{n}", _MELDAS_NAMES.get(n, name), str(v)) for n, name, v, _d in params["config"]]
    else:
        cfg = [(f"No.{n}", _FANUC_NAMES.get(n, d), str(v)) for n, _ax, v, d in params["config"]]
    return dict(model=model, machine=machine, date=date, tilt=tilt, item=item, interval=interval, unit=unit,
                content=f"{'傾斜' if tilt else '回転'}　{_num(t[0])}〜{_num(t[-1])}°　{step:g}°ごと", step=step,
                rows=rows, before=before, after=after, metrics=met, limit=lim, rep_limit=rlim,
                repeat=repeat if repeat and repeat.get("overall") is not None else None, repeats=repeats,
                source=next((x["source"] for x in (lim, rlim) if x and x["source"]), ""),
                maker=maker, config=cfg, customer=bool(customer), badge=bool(badge), with_old=bool(old))


_FANUC_NAMES = {3620: "基準位置の補正点番号", 3621: "負側端の補正点番号", 3622: "正側端の補正点番号",
                3623: "補正倍率", 3624: "補正点の間隔", 3625: "1回転の移動量"}


_MELDAS_NAMES = {4000: "入れ方（0=絶対量）", 4001: "基準軸名", 4002: "補正軸名", 4003: "基準位置の番号",
                 4004: "負側端の番号", 4005: "正側端の番号", 4006: "補正量の倍率", 4007: "分割間隔"}


def page_count(d):
    return 1 + max(1, math.ceil(len(d["rows"]) / ROWS_PAGE))


def _num(v):
    return f"{v:g}".replace("-", "−")


def _f1(v):
    if v is None:
        return "―"
    s = f"{v:.1f}"
    return "0.0" if s == "-0.0" else s.replace("-", "−")


def _sgn(v):
    return "―" if v is None else "0" if not v else ("+" if v > 0 else "−") + str(abs(int(v)))


def nice_axis(lo, hi, most=10):
    """範囲と目盛りの刻み（1・2・5 の並び。線が全部入る刻みの倍数）。"""
    span = max(hi - lo, 1e-6)
    mag = 10.0 ** math.floor(math.log10(span / most))
    for m in (1, 2, 5, 10, 20, 50):
        step = m * mag
        a, b = math.floor(lo / step + 1e-9) * step, math.ceil(hi / step - 1e-9) * step
        if (b - a) / step <= most + 1e-9 and b > a:
            return a, b, step
    return lo, hi, span


# ---------- 描く ----------

class _Pen:
    """mm で描く薄い包み。1mm = k 画素。"""

    def __init__(self, painter, k):
        from PySide6 import QtCore, QtGui
        self.p, self.k, self.QtCore, self.QtGui = painter, k, QtCore, QtGui

    def text(self, x, y, s, pt=9.0, color=INK, anchor="start", bold=False, rotate=0, width=None):
        """y は字の下の線（ベースライン）。width を超える時は字を縮めて入れる。"""
        QtGui = self.QtGui
        f = QtGui.QFont()
        f.setFamilies(["Yu Gothic UI", "Meiryo", "IPAPGothic", "Noto Sans CJK JP"])
        f.setBold(bold)
        f.setPixelSize(max(1, round(pt * 25.4 / 72 * self.k)))
        w = QtGui.QFontMetricsF(f, self.p.device()).horizontalAdvance(s)
        if width and w > width * self.k:
            f.setPixelSize(max(1, int(f.pixelSize() * width * self.k / w)))
            w = QtGui.QFontMetricsF(f, self.p.device()).horizontalAdvance(s)
        dx = {"start": 0.0, "middle": -w / 2, "end": -w}[anchor]
        self.p.save()
        self.p.setFont(f)
        self.p.setPen(QtGui.QColor(color))
        self.p.translate(x * self.k, y * self.k)
        if rotate:
            self.p.rotate(rotate)
        self.p.drawText(self.QtCore.QPointF(dx, 0), s)
        self.p.restore()

    def _pen(self, color, w, dash=None):
        QtGui, Qt = self.QtGui, self.QtCore.Qt
        pen = QtGui.QPen(QtGui.QColor(color), w * self.k)
        pen.setCapStyle(Qt.FlatCap if dash else Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        if dash:
            pen.setDashPattern([v / w for v in dash])
        return pen

    def line(self, x1, y1, x2, y2, color=INK, w=0.2):
        self.p.setPen(self._pen(color, w))
        self.p.drawLine(self.QtCore.QPointF(x1 * self.k, y1 * self.k), self.QtCore.QPointF(x2 * self.k, y2 * self.k))

    def rect(self, x, y, w, h, fill=None, stroke=None, sw=0.2, r=0.0):
        self.p.setPen(self._pen(stroke, sw) if stroke else self.QtCore.Qt.NoPen)
        self.p.setBrush(self.QtGui.QColor(fill) if fill else self.QtCore.Qt.NoBrush)
        box = self.QtCore.QRectF(x * self.k, y * self.k, w * self.k, h * self.k)
        self.p.drawRoundedRect(box, r * self.k, r * self.k) if r else self.p.drawRect(box)
        self.p.setBrush(self.QtCore.Qt.NoBrush)

    def poly(self, pts, color, w, dash=None):
        self.p.setPen(self._pen(color, w, dash))
        self.p.drawPolyline([self.QtCore.QPointF(x * self.k, y * self.k) for x, y in pts])

    def mark(self, x, y, kind, color, size=1.0):
        Pt = self.QtCore.QPointF
        self.p.setPen(self._pen("#ffffff", 0.25))
        self.p.setBrush(self.QtGui.QColor(color))
        k = self.k
        if kind == "o":
            self.p.drawEllipse(Pt(x * k, y * k), 0.85 * size * k, 0.85 * size * k)
        else:
            up = -1 if kind == "t" else 1
            tri = [(0, 1.15 * up), (1.05, -0.75 * up), (-1.05, -0.75 * up)]
            if kind == "v":
                self.p.setPen(self.QtCore.Qt.NoPen)
            self.p.drawPolygon([Pt((x + a * size) * k, (y + b * size) * k) for a, b in tri])
        self.p.setBrush(self.QtCore.Qt.NoBrush)

    def titled_box(self, x, y, w, h, title, pt):
        self.rect(x, y, w, h, "#ffffff", GRID, 0.3, 1.5)
        self.rect(x, y, w, 9, NAVY, None, 0, 1.5)
        self.rect(x, y + 4, w, 5, NAVY)
        self.text(x + 4, y + 6.3, title, pt, "#ffffff", bold=True, width=w - 8)


def _header(g, d, title, page, pages):
    g.text(12, 19.5, title, 17, NAVY, bold=True)
    g.text(285, 19.5, f"{page} / {pages}", 9, SUB, "end")
    g.line(12, 23, 285, 23, NAVY, 0.7)
    # 測る刻みと補正の刻みは違うことがある（RT-283,F は測定5°・補正10°）ので、欄を分ける（2026-12-22 ゆうさん「これわかりづらい」）
    cells = [("型式", d["model"], 34), ("機番", d["machine"], 32), ("測定日", d["date"].replace("-", "/"), 30),
             ("測定した角度", d["content"], 66), ("ピッチエラー補正", f"{d['interval']:g}°ごと", 32)]
    if not d["customer"] and d["source"]:
        cells.append(("適用規格", d["source"], 42))         # 社内の規格番号は客先に出さない
    x = 12
    for lab, val, w in cells:
        g.text(x, 29.5, lab, 7.5, SUB)
        g.text(x, 35.5, val or "―", 11.5, INK, bold=True, width=w + 3)
        x += w + 7
    g.line(12, 39, 285, 39, GRID, 0.3)


def _footer(g, note):
    g.line(12, 193, 285, 193, GRID, 0.3)
    g.text(12, 197.5, note, 7.5, SUB, width=273)


def _graph_page(g, d, pages):
    _header(g, d, f"ピッチエラー補正 成績書　― {d['item']}のグラフ", 1, pages)
    x0, x1, y0, y1 = 26, 198, 56, 176
    t = d["before"]["wheel_cw"][0]
    allv = [v for s in (d["before"], d["after"]) for k in s for v in s[k][1]]
    ymin, ymax, ystep = nice_axis(min(allv + [0]), max(allv + [0]))
    xmin, xmax = min(t), max(t)

    def X(v):
        return x0 + (v - xmin) / ((xmax - xmin) or 1) * (x1 - x0)

    def Y(v):
        return y1 - (v - ymin) / (ymax - ymin) * (y1 - y0)

    g.text(12, 47, f"{d['item']}（補正前 → 補正後）", 11, INK, bold=True)
    lx = 92
    for off, color, dash, lab, mk in ((0, CW, None, "CW 補正後", "o"), (30, CCW, None, "CCW 補正後", "t"),
                                      (62, CW, (1.4, 1), "CW 補正前（測定値）", ""), (106, CCW, (1.4, 1), "CCW 補正前（測定値）", "")):
        if color == CCW and "wheel_ccw" not in d["before"]:
            continue
        g.poly([(lx + off, 46), (lx + off + 9, 46)], color, 0.35 if dash else 0.7, dash)
        if mk:
            g.mark(lx + off + 4.5, 46, mk, color)
        g.text(lx + off + 10.5, 47.1, lab, 8.5, INK)
    xstep = d["interval"]
    while (xmax - xmin) / xstep > 19:
        xstep *= 2 if (xmax - xmin) / (xstep * 2) <= 19 else 3
    v = xmin
    while v <= xmax + 1e-6:
        g.line(X(v), y0, X(v), y1, GRID, 0.15)
        g.text(X(v), y1 + 4.6, _num(round(v, 4)), 8.5, SUB, "middle")
        v += xstep
    for i in range(int(round((ymax - ymin) / ystep)) + 1):
        v = ymin + i * ystep
        zero = abs(v) < ystep * 1e-6
        g.line(x0, Y(v), x1, Y(v), FRAME if zero else GRID, 0.3 if zero else 0.15)
        g.text(x0 - 1.8, Y(v) + 1.1, "0" if zero else _num(round(v, 6)), 8.5, SUB, "end")
    g.rect(x0, y0, x1 - x0, y1 - y0, None, FRAME, 0.25)
    for r in d["rows"]:
        g.mark(X(r["angle"]), y1 - 1.0, "v", NAVY, 0.75)
    g.text((x0 + x1) / 2, y1 + 10.5, "指令角度 [°]", 9, SUB, "middle")
    g.text(15.5, (y0 + y1) / 2, "誤差 [″]", 9, SUB, "middle", rotate=-90)
    g.mark(x0 + 2, y1 + 9.4, "v", NAVY, 0.75)
    g.text(x0 + 4, y1 + 10.5, f"補正点（{d['interval']:g}°ごと）", 7.5, SUB)
    for k, c in (("wheel_cw", CW), ("wheel_ccw", CCW)):
        if k in d["before"]:
            g.poly([(X(a), Y(b)) for a, b in zip(*d["before"][k])], c, 0.35, (1.4, 1))
    for k, c, mk in (("wheel_cw", CW, "o"), ("wheel_ccw", CCW, "t")):
        if k in d["after"]:
            pts = [(X(a), Y(b)) for a, b in zip(*d["after"][k])]
            g.poly(pts, c, 0.7)
            for a, b in pts:
                g.mark(a, b, mk, c, 0.95 if len(pts) <= 40 else 0.7)
    _result_box(g, d)
    _footer(g, "補正後の値は、測定値に 2 枚目の補正量を加えて計算した見込みです（補正点の間は直線補間）。"
               "補正を入れて測り直した値ではありません。")


def _result_box(g, d):
    x, w = 206, 79
    g.titled_box(x, 52, w, 124, "測定結果", 10.5)

    def spec_lines(y, lim, ok):
        g.text(x + 4, y, "規格", 8.5, SUB)
        g.text(x + w - 5, y, f"{lim['limit']:g}″ 以内", 11, INK, "end", True)
        if lim["note"]:
            y += 4.6
            g.text(x + w - 5, y, lim["note"], 7.5, SUB, "end")
        if d["badge"]:
            y += 4.2
            c = NAVY if ok else CCW
            g.text(x + 4, y + 5.2, "判定", 8.5, SUB)
            g.rect(x + w - 27, y, 22, 7.5, "#ffffff", c, 0.5, 1)
            g.text(x + w - 16, y + 5.4, "合　格" if ok else "不合格", 10.5, c, "middle", True)
            y += 7.5
        return y

    y = 68
    g.text(x + 4, y, d["item"], 10, INK, bold=True)
    g.text(x + w - 4, y, "（最大−最小）", 7.5, SUB, "end")
    y += 6.5
    g.text(x + 38, y, "補正前", 8, SUB, "end")
    g.text(x + w - 5, y, "補正後（見込み）", 8, SUB, "end")
    g.line(x + 4, y + 1.8, x + w - 4, y + 1.8, GRID, 0.3)
    for lab, k, c, mk in (("CW", "wheel_cw", CW, "o"), ("CCW", "wheel_ccw", CCW, "t")):
        if k not in d["metrics"]:
            continue
        b, a = d["metrics"][k]
        y += 10
        g.mark(x + 5.5, y - 1.4, mk, c, 1.2)
        g.text(x + 8.5, y, lab, 10)
        g.text(x + 38, y, _f1(b) + "″", 11, SUB, "end")
        g.text(x + 46, y - 0.2, "→", 9, SUB, "middle")
        g.text(x + w - 5, y, _f1(a) + "″", 15, INK, "end", True)
    if d["limit"]:
        y += 4
        g.line(x + 4, y, x + w - 4, y, GRID, 0.3)
        y = spec_lines(y + 6.5, d["limit"], all(a <= d["limit"]["limit"] for _b, a in d["metrics"].values()))
    rep = d["repeat"]
    if rep:
        y += 4.5
        g.line(x + 4, y, x + w - 4, y, GRID, 0.3)
        y += 6
        g.text(x + 4, y, "傾斜再現精度" if d["tilt"] else "再現精度", 10, INK, bold=True)
        g.text(x + w - 4, y, f"（{d['repeats']}回・{len(rep['blocks'])}か所）", 7.5, SUB, "end")
        y += 8
        for lab, key, xa, xb in (("CW", "cw", x + 8.5, x + 34), ("CCW", "ccw", x + 46, x + w - 5)):
            if rep.get(key) is not None:
                g.text(xa, y, lab, 10)
                g.text(xb, y, _f1(rep[key]) + "″", 13, INK, "end", True)
        if d["rep_limit"]:
            spec_lines(y + 7.5, d["rep_limit"], rep["overall"] <= d["rep_limit"]["limit"])


def _table_block(g, d, rows, first_no, x, widths, rh, pt, short):
    """表の1かたまり。short: 2列に分ける時の短い見出し。"""
    top, cust = 44, d["customer"]
    diff = d["maker"] != "meldas"
    names = [("No", "") if cust else (("番号", "") if short else ("補正点", "番号")), ("角度", "[°]"),
             "CW", "CCW", "0°基準", "差" if short else "前の点との差", "CW", "CCW"]
    keep = [0, 1, 2, 3, 4] + ([5] if diff else []) + [6, 7]
    xs = [x]
    for i in keep:
        xs.append(xs[-1] + widths[i])
    pos = {i: (xs[n], xs[n + 1]) for n, i in enumerate(keep)}
    w = xs[-1] - x
    g.rect(x, top, w, 13, NAVY)
    hpt = 7.5 if short else 8.5
    for a, b, lab in ((2, 3, "補正前" if short else "補正前（測定値）"), (4, 5 if diff else 4, "補正量"),
                      (6, 7, "補正後" if short else "補正後（見込み）")):
        l, r = pos[a][0], pos[b][1]
        g.text((l + r) / 2, top + 4.4, lab, hpt, "#ffffff", "middle", True)
        g.line(l + 1.5, top + 5.8, r - 1.5, top + 5.8, "#8fa2d6", 0.2)
    for i in keep:
        l, r = pos[i]
        m = (l + r) / 2
        if i < 2:
            g.text(m, top + 5.4, names[i][0], hpt, "#ffffff", "middle", True)
            g.text(m, top + 10.4, names[i][1], hpt, "#ffffff", "middle", True)
        else:
            unit = "" if short or i == 5 else f" [{d['unit']:g}°]" if i == 4 else " [″]"
            g.text(m, top + 10.6, names[i] + unit, hpt if short else 8, "#ffffff", "middle", width=r - l - 1)
    y = top + 13
    g.rect(pos[4][0], y, widths[4], rh * len(rows), TINT)
    pad = 1.6 if short else 4.5
    zero = None
    for n, r in enumerate(rows):
        base = y + rh * n
        ty = base + rh / 2 + pt * 0.3528 * 0.36
        g.line(x, base + rh, x + w, base + rh, GRID, 0.2)
        no = str(first_no + n) if cust else "―" if r["pno"] is None else str(r["pno"])
        vals = [no, _num(round(r["angle"], 4)), _f1(r["cw"]), _f1(r["ccw"]), _sgn(r["abs"]), _sgn(r["diff"]),
                _f1(r["acw"]), _f1(r["accw"])]
        for i in keep:
            l, rr = pos[i]
            if i == 0:
                g.text((l + rr) / 2, ty, vals[i], pt, INK, "middle")
            else:
                g.text(rr - pad, ty, vals[i], pt + (1 if i == 4 else 0), INK, "end", i == 4)
        if abs(r["angle"]) < 1e-9:
            zero = base
    for i in (2, 4, 6):
        g.line(pos[i][0], y, pos[i][0], y + rh * len(rows), "#b9bfc9", 0.25)
    g.rect(x, top, w, 13 + rh * len(rows), None, FRAME, 0.3)
    if zero is not None:
        g.rect(x, zero, w, rh, None, NAVY, 0.45)
        if not short:
            g.text(x + w + 2, zero + rh / 2 + 1, "← 基準（0°）", 8, NAVY, bold=True)


def _table_page(g, d, page, pages):
    _header(g, d, "ピッチエラー補正 成績書　― 補正表", page, pages)
    first = (page - 2) * ROWS_PAGE
    rows = d["rows"][first:first + ROWS_PAGE]
    n = len(rows)
    two = len(d["rows"]) > ROWS_ONE
    per = math.ceil(n / 2) if two else n
    rh = min(6.6, 131 / max(per, 1))
    pt = 9.5 if rh >= 5.2 else 8.5 if rh >= 4.2 else 7.5
    if two:
        w = [9, 12, 12, 12, 13, 10, 12, 12]
        for c in range(2):
            part = rows[c * per:(c + 1) * per]
            if part:
                _table_block(g, d, part, first + c * per + 1, 12 + c * (sum(w) + 4), w, rh, min(pt, 8.5), True)
        x, w = 218, 67
    else:
        _table_block(g, d, rows, first + 1, 12, [16, 18, 22, 22, 27, 24, 22, 22], rh, pt, False)
        x, w = 214, 71
    _side_notes(g, d, x, w)
    _footer(g, "補正後（見込み）は、測定値に補正量を加えて計算した値です（補正点の間は直線補間）。補正を入れて測り直した値ではありません。"
               + (" 測る前に機械へ入っていた補正を含めた、全体の補正量です。" if d.get("with_old") else ""))


def _side_notes(g, d, x, w):
    meldas = d["maker"] == "meldas"
    notes = ["・補正量は 0°を基準（0）とし、CW の誤差を", f"　打ち消す量です。単位は {d['unit']:g}°。"]
    notes += (["・三菱には「0°基準」の値をそのまま入力します。"] if meldas else
              ["・FANUC には「前の点との差」を補正点番号の", "　順に入力します（機械が 0°から積み上げます）。"])
    if d["step"] < d["interval"] - 1e-9:
        notes += [f"・測定は {d['step']:g}°ごと、補正は {d['interval']:g}°ごとです。", "　この表には、補正する角度だけを載せています。"]
    if d["customer"]:
        y = 62
        g.text(x, y - 6, "補正量について", 9.5, INK, bold=True)
    else:
        y = 62
        if d["config"]:
            h = 15 + 8.2 * len(d["config"])
            g.titled_box(x, y, w, h, f"設定するパラメータ（{'三菱' if meldas else 'FANUC'}）", 9.5)
            yy = y + 15
            for no, name, val in d["config"]:
                g.text(x + 4, yy, no, 9, INK, bold=True)
                g.text(x + 20, yy, name, 8, SUB, width=w - 40)
                g.text(x + w - 4, yy, val, 10.5, INK, "end", True)
                g.line(x + 4, yy + 2.4, x + w - 4, yy + 2.4, GRID, 0.2)
                yy += 8.2
            y += h + 8
        if not meldas:
            notes += ["・補正点番号は先頭を機械の空き番号に合わせ、", "　3620〜3622 と同じ数だけずらしてください。"]
            if any(r["diff"] is not None and abs(r["diff"]) > 7 for r in d["rows"]):
                notes += ["・差が ±7 を超える点があります。1 点 7 までの", "　機種では補正倍率（3623）を上げてください。"]
    for s in notes:
        g.text(x, y, s, 7.8, SUB, width=w)
        y += 4.6


def draw(painter, k, page, d):
    """page（1〜page_count）を描く。k = 1mm の画素数。"""
    g = _Pen(painter, k)
    pages = page_count(d)
    _graph_page(g, d, pages) if page == 1 else _table_page(g, d, page, pages)


def set_a4_landscape(printer):
    from PySide6 import QtCore, QtGui
    printer.setPageSize(QtGui.QPageSize(QtGui.QPageSize.A4))
    printer.setPageOrientation(QtGui.QPageLayout.Landscape)
    printer.setFullPage(True)                    # 用紙の左上を原点にする（余白 12mm は配置に入っている）
    printer.setPageMargins(QtCore.QMarginsF(0, 0, 0, 0))


def print_to(printer, d):
    """A4横で全部の頁を刷る。始められなければ False。"""
    from PySide6 import QtGui
    set_a4_landscape(printer)
    painter = QtGui.QPainter()
    if not painter.begin(printer):
        return False
    try:
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        for page in range(1, page_count(d) + 1):
            if page > 1:
                printer.newPage()
            draw(painter, printer.resolution() / 25.4, page, d)
    finally:
        painter.end()
    return True


def save_pdf(path, d):
    from PySide6.QtPrintSupport import QPrinter
    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setOutputFileName(str(path))
    return print_to(printer, d)
