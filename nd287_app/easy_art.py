# -*- coding: utf-8 -*-
"""はじめてモードの絵（SVG の文字列を作るだけ。Qt なし）。

操作盤・つまみ・ボタンは **一般的な形で描いた絵**（FANUC の画像は使わない）。
つまみの並びとボタンの位置は仮で、実物の写真をもらったら描き直す（docs/はじめてモード_決めたやり方.md）。
ただし操作モードのつまみの8つの名前は、試験装置の実物のスイッチを見て書いたもの（help_text に記録）。
光る輪（さわる所）は phase（0〜1）で大きさを変える（画面が 0.5 秒ごとに変えて、点滅して見せる）。
"""

FONT = "Meiryo, Yu Gothic UI, BIZ UDPGothic, sans-serif"
INK = "#20262C"
FG = "#17212B"
# 23号機の操作盤の写真（2026-11-26）の並び。つまみを左下から右回りに回すと、この順に並ぶ（右下が「原点復帰」）
MODES = ("自動測定", "記憶編集", "メモリ運転", "ハンドル", "MDI", "手動早送り", "手動送り", "原点復帰")
MODE_INDEX = {m: i for i, m in enumerate(MODES)}
HERE = "#F0A400"
PANEL = "#C5CAD0"
PANEL_EDGE = "#8D959E"
DARK = "#2B3138"
KEY = "#E9ECEF"
KEY_EDGE = "#9AA2AB"
GREEN = "#27A35A"
RED = "#D43A2F"
YELLOW = "#F2C200"

import math


def _pol(cx, cy, r, deg):
    return (cx + r * math.sin(math.radians(deg)), cy - r * math.cos(math.radians(deg)))


def _ang(i):
    return -116 + i * 232 / 7        # 写真では左下（自動測定）から右下（原点復帰）まで、約230°の扇形


def _t(x, y, size, text, anchor="middle", fill=INK, weight=700):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" fill="{fill}" '
            f'font-weight="{weight}" font-family="{FONT}">{text}</text>')


def _ring(x, y, r, phase=0.0):
    """さわる所を囲む輪。phase で外側の輪が広がって薄くなる（点滅）。"""
    p = max(0.0, min(1.0, phase))
    return (f'<circle cx="{x}" cy="{y}" r="{r}" fill="none" stroke="{HERE}" stroke-width="5"/>'
            f'<circle cx="{x}" cy="{y}" r="{r + 9 * p:.1f}" fill="none" stroke="{HERE}" stroke-width="3" '
            f'stroke-opacity="{1 - p:.2f}"/>')


def _svg(w, h, body, label):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">'
            f'<title>{label}</title>{body}</svg>')


# ------------------------------------------------------------------ 操作盤の全体（どこをさわるか）

PANEL_SPOTS = {
    "power": (62, 262, 34), "dial": (190, 292, 60), "rapid": (318, 282, 34),
    "start": (300, 362, 26), "estop": (452, 300, 44), "keys": (392, 112, 112), "jog": (63, 340, 30),
}


def panel(part, mode_index, phase=0.0):
    keys = "".join(
        f'<rect x="{296 + c * 28}" y="{30 + r * 28}" width="23" height="23" rx="4" fill="{KEY}" stroke="{KEY_EDGE}"/>'
        for r in range(6) for c in range(7))
    ticks = ""
    for i in range(len(MODES)):
        a, b = _pol(190, 292, 40, _ang(i))
        ticks += f'<circle cx="{a:.1f}" cy="{b:.1f}" r="2.5" fill="{INK}"/>'
    px, py = _pol(190, 292, 24, _ang(mode_index))
    spot = PANEL_SPOTS.get(part)
    body = f"""
  <rect x="4" y="4" width="512" height="392" rx="18" fill="#C5CAD0" stroke="{PANEL_EDGE}" stroke-width="3"/>
  <rect x="22" y="22" width="254" height="182" rx="8" fill="{DARK}"/><rect x="34" y="34" width="230" height="158" rx="4" fill="#0F2A3A"/>
  {_t(46, 58, 13, "プログラム　O0100", "start", "#8FE0C0")}
  <rect x="46" y="72" width="150" height="6" fill="#8FE0C0" opacity=".5"/><rect x="46" y="88" width="190" height="6" fill="#8FE0C0" opacity=".5"/>
  {_t(46, 182, 12, MODES[mode_index], "start", "#FFE27A")}
  <rect x="286" y="22" width="212" height="182" rx="8" fill="{DARK}"/>{keys}
  <rect x="22" y="222" width="476" height="160" rx="10" fill="#B4BAC1" stroke="{PANEL_EDGE}"/>
  <circle cx="46" cy="262" r="13" fill="{GREEN}" stroke="{INK}"/><circle cx="80" cy="262" r="13" fill="{RED}" stroke="{INK}"/>{_t(63, 294, 10, "電源 入／切")}
  <circle cx="46" cy="336" r="11" fill="{DARK}" stroke="{INK}"/><circle cx="80" cy="336" r="11" fill="{DARK}" stroke="{INK}"/>{_t(63, 368, 9, "＋送り　－送り")}
  <circle cx="190" cy="292" r="30" fill="{DARK}"/>{ticks}<line x1="190" y1="292" x2="{px:.1f}" y2="{py:.1f}" stroke="#fff" stroke-width="5" stroke-linecap="round"/>{_t(190, 352, 10, "操作モード")}
  <circle cx="318" cy="282" r="20" fill="{DARK}"/><line x1="318" y1="282" x2="318" y2="266" stroke="#fff" stroke-width="4" stroke-linecap="round"/>{_t(318, 246, 10, "早送り")}
  <circle cx="378" cy="282" r="20" fill="{DARK}"/><line x1="378" y1="282" x2="390" y2="272" stroke="#fff" stroke-width="4" stroke-linecap="round"/>{_t(378, 246, 10, "送り")}
  <rect x="284" y="346" width="32" height="32" rx="6" fill="{GREEN}" stroke="{INK}"/><rect x="336" y="346" width="32" height="32" rx="6" fill="#E57B1E" stroke="{INK}"/>{_t(300, 342, 9, "起動")}{_t(352, 342, 9, "一時停止")}
  <circle cx="452" cy="300" r="34" fill="{YELLOW}" stroke="{INK}"/><circle cx="452" cy="300" r="23" fill="{RED}" stroke="#7E1A14" stroke-width="2"/>{_t(452, 356, 10, "非常停止")}
  {_ring(*spot, phase) if spot else ""}"""
    return _svg(520, 400, body, "操作盤の全体。光っている部分が、いまさわる場所です")


# ------------------------------------------------------------------ 拡大の絵（300x300）

def _zoom_frame(body, label, bg="#B4BAC1"):
    return _svg(300, 300, f'<rect width="300" height="300" rx="16" fill="{bg}"/>' + body, label)


def dial(to, current, done, phase=0.0):
    """操作モードのつまみ。to=合わせる位置、current=いまの位置（done のときは to）。
    文字の並びは23号機の操作盤の写真どおり（左下の「自動測定」から右回り。上の2つは、ハンドルが左・MDI が右）。"""
    cur = to                                       # 針は、合わせる位置（名札と同じ所）を指す。今の位置を指すと、名札と針が食い違って見える（12-14 写真の指摘）
    lab = ""
    for i, m in enumerate(MODES):
        a = _ang(i)
        tx, ty = _pol(150, 165, 84, a)
        x, y = _pol(150, 165, 96, a)
        on = i == to
        size = 17 if on else 14
        anchor = "end" if a < 0 else "start"          # 左半分の文字は点の左へ、右半分は点の右へ（上の2つが重ならない）
        w = sum(size * 1.05 if ord(c) > 255 else size * 0.62 for c in m) + 18
        lab += f'<circle cx="{tx:.1f}" cy="{ty:.1f}" r="5" fill="{HERE if on else INK}"/>'
        if on:
            rx = x - w + 6 if anchor == "end" else x - 6
            lab += f'<rect x="{rx:.1f}" y="{y - 14:.1f}" width="{w:.1f}" height="24" rx="12" fill="{HERE}"/>'
        tx_ = (x - 3) if anchor == "end" else (x + 3)
        lab += _t(tx_, y + 2, size, m, anchor, fill="#2A1E00" if on else "#59636E")
    px, py = _pol(150, 165, 52, _ang(cur))
    ring = "" if done else _ring(150, 165, 70, phase)
    knob = (lab + f'<circle cx="150" cy="165" r="66" fill="{DARK}" stroke="#111" stroke-width="3"/>'
            f'<circle cx="150" cy="165" r="20" fill="#454D56"/>'
            f'<line x1="150" y1="165" x2="{px:.1f}" y2="{py:.1f}" stroke="#fff" stroke-width="10" stroke-linecap="round"/>' + ring)
    body = ('<g transform="translate(150 150) scale(.8) translate(-150 -165)">' + knob + "</g>"
            + _t(150, 285, 14, "合いました" if done else "つまみを回して合わせる"))
    return _zoom_frame(body, f"操作モードのつまみを「{MODES[to]}」に合わせる")


def estop(done, phase=0.0):
    r_out = 74 if done else 66
    r_in = 50 if done else 44
    arrow = ""
    if not done:
        arrow = (f'<path d="M92 82 A82 82 0 0 1 222 100" fill="none" stroke="#fff" stroke-width="9" stroke-linecap="round"/>'
                 f'<path d="M228 76 L226 108 L198 96 Z" fill="#fff"/>' + _ring(150, 140, 96, phase))
    body = (f'<circle cx="150" cy="140" r="104" fill="{YELLOW}" stroke="{INK}" stroke-width="3"/>'
            f'<circle cx="150" cy="140" r="{r_out}" fill="{RED}" stroke="#7E1A14" stroke-width="4"/>'
            f'<circle cx="150" cy="140" r="{r_in}" fill="#E2574C"/>' + arrow
            + _t(150, 282, 14, "ボタンが手前に出ました" if done else "矢印の向き（右）に回す"))
    return _zoom_frame(body, "非常停止ボタン。右に回してもどす")


def estop_press(done, phase=0.0):
    """非常停止を押す（パラメータを書くあいだ押したままにする）。押すと、ボタンがへこむ。"""
    r_out = 66 if done else 74
    r_in = 44 if done else 50
    arrow = ""
    if not done:
        arrow = (f'<path d="M150 14 L150 54" stroke="{INK}" stroke-width="10" stroke-linecap="round"/>'
                 f'<path d="M130 42 L150 66 L170 42 Z" fill="{INK}"/>' + _ring(150, 150, 96, phase))
    body = (f'<circle cx="150" cy="150" r="104" fill="{YELLOW}" stroke="{INK}" stroke-width="3"/>'
            f'<circle cx="150" cy="150" r="{r_out}" fill="{RED}" stroke="#7E1A14" stroke-width="4"/>'
            f'<circle cx="150" cy="150" r="{r_in}" fill="#E2574C"/>' + arrow
            + _t(150, 282, 14, "押しこまれました。そのまま" if done else "まっすぐ押しこむ"))
    return _zoom_frame(body, "非常停止ボタンを押す")


def fssb_screen(rows=()):
    """FSSB の軸設定の画面の絵（軸と M1 の番号）。rows は [(軸の字, 口の番号。0＝まだ)]。実際の画面の見た目とは違う。"""
    body = ('<rect x="14" y="34" width="272" height="176" rx="8" fill="#10283E" stroke="#1A2433" stroke-width="4"/>'
            + _t(150, 62, 16, "FSSB ・ 軸設定", fill="#fff") + _t(96, 96, 15, "軸", fill="#9FC3E8") + _t(204, 96, 15, "M1", fill="#9FC3E8"))
    for i, (axis, port) in enumerate(list(rows)[:3]):
        y = 130 + i * 30
        body += (_t(96, y, 18, f"{axis}", fill="#fff")
                 + f'<rect x="174" y="{y - 20}" width="60" height="27" rx="4" fill="#FFD84D"/>' + _t(204, y, 18, str(port or "？")))
    for i, key in enumerate(("SYSTEM", "FSSB", "軸設定", "SETTING")):
        x = 14 + i * 70
        body += f'<rect x="{x}" y="226" width="62" height="34" rx="6" fill="#fff" stroke="#1A2433" stroke-width="2"/>' + _t(x + 31, 248, 11, key)
    return _zoom_frame(body + _t(150, 286, 13, "絵は目安です"), "FSSB の軸設定の画面")


def power(done, cycle=False, phase=0.0):
    ring = "" if done else _ring(212 if cycle else 92, 130, 62, phase)
    note = (_t(212, 216, 15, "① 先に") + _t(92, 216, 15, "② 画面が消えたら")) if cycle else ""
    msg = "電源が入りました" if done else ("切 → 少し待つ → 入" if cycle else "緑の「入」を押す")
    body = (f'<circle cx="92" cy="130" r="56" fill="{GREEN}" stroke="{INK}" stroke-width="3"/>{_t(92, 140, 30, "入", fill="#fff")}'
            f'<circle cx="212" cy="130" r="56" fill="{RED}" stroke="{INK}" stroke-width="3"/>{_t(212, 140, 30, "切", fill="#fff")}'
            + note + ring + _t(150, 278, 14, msg))
    return _zoom_frame(body, "電源のボタン")


def knob(done, phase=0.0):
    t = ""
    # 23号機の写真（2026-11-26）: 「早送りオーバライド(%)」は 5 / 25 / 50 / 100 の4か所。25 がつまみの真上
    for v, a in ((5, -55), (25, 0), (50, 36), (100, 66)):
        x, y = _pol(150, 160, 104, a)
        tx, ty = _pol(150, 160, 78, a)
        on = v == 25                                   # ふだんは 25%（2026-12-12 利用者: 100% は基本ではない）
        t += f'<circle cx="{tx:.1f}" cy="{ty:.1f}" r="5" fill="{HERE if on else INK}"/>'
        if on:
            t += f'<rect x="{x - 30:.1f}" y="{y - 16:.1f}" width="60" height="24" rx="12" fill="{HERE}"/>'
        t += _t(x, y + 2, 14 if on else 12, f"{v}%", fill="#2A1E00" if on else "#59636E")
    px, py = _pol(150, 160, 48, 0)
    body = (t + f'<circle cx="150" cy="160" r="60" fill="{DARK}" stroke="#111" stroke-width="3"/>'
            f'<line x1="150" y1="160" x2="{px:.1f}" y2="{py:.1f}" stroke="#fff" stroke-width="10" stroke-linecap="round"/>'
            + ("" if done else _ring(150, 160, 64, phase)) + _t(150, 36, 15, "早送りのつまみ")
            + _t(150, 282, 14, "25% になりました" if done else "25% に合わせる（100% にしない）"))
    return _zoom_frame(body, "早送りのつまみを 25% に合わせる")


def start(done, again=False, phase=0.0):
    msg = "ランプがつきました" if done else ("もう一度、緑のボタンを押す" if again else "緑のボタンを1回押す")
    body = (f'<rect x="70" y="50" width="160" height="160" rx="26" fill="{GREEN}" stroke="{INK}" stroke-width="3"/>'
            f'<rect x="88" y="68" width="124" height="124" rx="18" fill="{"#7BE0A3" if done else "#39B96D"}"/>'
            f'<path d="M150 96 L184 130 L150 164 L116 130 Z" fill="none" stroke="#fff" stroke-width="8" stroke-linejoin="round"/>'
            + ("" if done else _ring(150, 130, 92, phase))
            + _t(150, 240, 16, "起動（サイクルスタート）") + _t(150, 282, 14, msg))
    return _zoom_frame(body, "緑の起動ボタンを押す")


def keys(done, program="O0100"):
    def key(x, y, w, t, hot):
        return (f'<rect x="{x}" y="{y}" width="{w}" height="46" rx="8" fill="{HERE if hot else KEY}" stroke="{KEY_EDGE}" stroke-width="2"/>'
                + _t(x + w / 2, y + 30, 17, t))
    chars = list(program)[:5]
    body = (_t(26, 40, 14, "① このキー", "start", "#fff") + key(26, 50, 110, "PROG", not done)
            + _t(26, 128, 14, "② 番号を打つ", "start", "#fff")
            + "".join(key(26 + i * 50, 138, 44, c, False) for i, c in enumerate(chars))
            + _t(26, 216, 14, "③ 画面の下のキー", "start", "#fff") + key(26, 226, 130, "O 検索", False)
            + (_t(226, 256, 15, "✓ 出ました", fill="#7BE0A3") if done else ""))
    return _zoom_frame(body, "押すキーの順番", bg=DARK)


def jog(done, phase=0.0, axis="", caption=None):
    """軸選択のつまみ（X〜C 軸。上に R＝回転・T＝傾斜の手書きの印）と、「＋送り」「－送り」のボタン（23号機の操作盤の写真に合わせた。11/26）。
    axis＝アプリが決めた軸の文字。渡すと、つまみがその軸を指し、その字が光る（人に探させない）。"""
    letters = "XYZABC"
    axis = str(axis or "").upper()[:1]
    pick = letters.index(axis) if (axis and axis in letters) else None
    ticks = ""
    for i, a in enumerate(letters):
        x, y = _pol(80, 120, 52, -75 + i * 30)
        tx, ty = _pol(80, 120, 74, -75 + i * 30)
        on = pick == i
        ticks += f'<line x1="80" y1="120" x2="{x:.1f}" y2="{y:.1f}" stroke="{HERE if on else PANEL_EDGE}" stroke-width="{4 if on else 2}"/>'
        if on:
            ticks += f'<circle cx="{tx:.1f}" cy="{ty:.1f}" r="13" fill="{HERE}"/>'
        ticks += _t(tx, ty + 5, 13, a)
    ang = -75 + (pick if pick is not None else 0) * 30
    px, py = _pol(80, 120, 28, ang)
    body = (ticks + f'<circle cx="80" cy="120" r="30" fill="{DARK}"/>'
            + f'<line x1="80" y1="120" x2="{px:.1f}" y2="{py:.1f}" stroke="#fff" stroke-width="5" stroke-linecap="round"/>'
            + _t(80, 182, 13, f"軸選択 →「{axis}軸」" if pick is not None else "軸選択（R/T の印）")
            + f'<circle cx="200" cy="96" r="26" fill="{HERE if not done else DARK}" stroke="{INK}" stroke-width="3"/>' + _t(200, 152, 14, "＋送り")
            + (_ring(200, 96, 36, phase) if not done else "")
            + f'<circle cx="262" cy="96" r="22" fill="{DARK}" stroke="{INK}" stroke-width="3"/>' + _t(262, 152, 14, "－送り")
            + _t(150, 236, 15, caption[0] if caption else "「＋送り」を押し続ける")
            + _t(150, 270, 13, caption[1] if caption else ("原点にもどりました" if done else "止まるまで離さない")))
    return _zoom_frame(body, "軸を選んで、＋送りを押し続けて原点へもどす")


def axis_detach(axis="", done=False, phase=0.0, on_side="下", wide=False, off="", kinds=None, which=None):
    """「軸取り外し」のスイッチの列（X〜C 軸。23号機の操作盤の写真に合わせた。11/26）。
    kinds＝{軸の文字: "傾斜"/"回転"}。渡すと、その軸の列の下に「傾斜」「回転」の札を付ける（2軸テーブルで取り違えないように）。
    which＝(傾斜を測るか, 傾斜の軸の文字, 回転の軸の文字)。渡すと、上に2軸テーブルの絵（動かす軸＝橙の矢印・取り外す軸＝灰色と ✕）を付けた縦長の絵にする。
    axis＝アプリが決めた軸の文字（渡すと、そのスイッチが光り、有効の向きに倒れている。2軸の製品は "ZX" のように2文字）。
    on_side＝有効の向き（"下" か "上"）。"""
    letters = "XYZABC"
    axes = [a for a in str(axis or "").upper() if a in letters]      # 2軸の製品は "ZX" のように2文字
    picks = {letters.index(a) for a in axes}
    offs = [a for a in str(off or "").upper() if a in letters and a not in axes]   # 取り外しにする軸（2軸テーブルの測らない軸）
    off_picks = {letters.index(a) for a in offs}
    sign = 1 if on_side == "下" else -1
    body = (f'<line x1="22" y1="96" x2="278" y2="96" stroke="{INK}" stroke-width="2"/>'
            f'<line x1="22" y1="96" x2="22" y2="104" stroke="{INK}" stroke-width="2"/>'
            f'<line x1="278" y1="96" x2="278" y2="104" stroke="{INK}" stroke-width="2"/>'
            + _t(150, 86, 16, "軸取り外し"))
    for i, a in enumerate(letters):
        x = 38 + i * 45
        on = i in picks
        flip = i in off_picks                           # 取り外しの向きへ倒す軸（光らせる）
        lit = (on and not offs) or flip                 # 光らせるのは、いま動かすスイッチ
        d = sign if on else -sign                       # 選んだ軸だけ、有効の向き
        body += _t(x, 120, 13, f"{a}軸", fill=("#7F1D1D" if flip else "#2A1E00") if lit else INK)
        if lit:
            body += f'<rect x="{x - 21}" y="104" width="42" height="128" rx="10" fill="{RED if flip else HERE}" opacity="{'.30' if flip else '.35'}"/>'
        body += (f'<circle cx="{x}" cy="178" r="14" fill="#DADFE4" stroke="{PANEL_EDGE}" stroke-width="3"/>'
                 f'<line x1="{x}" y1="178" x2="{x}" y2="{178 + d * 28}" stroke="{HERE if on else ("#DC2626" if flip else "#7B848D")}" stroke-width="8" stroke-linecap="round"/>'
                 f'<circle cx="{x}" cy="{178 + d * 30}" r="8" fill="{HERE if on else ("#DC2626" if flip else "#EEF1F4")}" stroke="{INK}" stroke-width="2"/>')
        if lit and not done:
            body += _ring(x, 178 + d * 30, 16, phase)
        kd = str((kinds or {}).get(a) or "")
        if kd:
            tilt_k = kd.startswith("傾斜")
            body += (f'<rect x="{x - 21}" y="234" width="42" height="18" rx="9" fill="{"#7C3AED" if tilt_k else "#1560D4"}"/>'
                     + _t(x, 248, 12, "傾斜" if tilt_k else "回転", fill="#fff"))
    tag = 12 if any((kinds or {}).values()) else 0      # 札を付けたぶん、下の文を下げる
    if offs:
        off_side = "上" if on_side == "下" else "下"
        body += _t(150, 256 + tag, 15, "「" + "・".join(f"{a}軸" for a in offs) + f"」を、{off_side}へ倒す（取り外し）")
        body += _t(150, 280 + tag // 2 + 2 if tag else 280, 12, ("測る " + "・".join(f"{a}軸" for a in axes) + " は、有効のまま") if axes else "測る軸は、有効のまま")
    elif picks:
        names = "・".join(f"{a}軸" for a in axes)
        body += _t(150, 256 + tag, 15, f"「{names}」だけ、{on_side}へ倒す（有効）")
        body += _t(150, 280 + tag // 2 + 2 if tag else 280, 12, "ほかの軸は、そのまま")
    else:
        body += _t(150, 256 + tag, 15, f"測る軸を、{on_side}へ倒す（有効）")
        body += _t(150, 280 + tag // 2 + 2 if tag else 280, 12, "ほかの軸は、そのまま")
    panel = f'<rect width="520" height="240" rx="16" fill="#B4BAC1"/><g transform="translate(110,-58)">{body}</g>'
    if which is not None:                               # 2軸テーブル: 上に「どちらを動かすか」の絵、下にスイッチ
        top = _two_axis_which_body(*which)
        return _svg(520, 500, top + f'<g transform="translate(0,260)">{panel}</g>',
                    "2軸テーブル: 測らない軸を取り外す")
    if wide:                                            # 写真の下に置く、横長の形（上下の空きを詰める）
        return _svg(520, 240, panel,
                    "軸取り外しのスイッチ。使う軸だけ有効にする")
    return _zoom_frame(body, "軸取り外しのスイッチ。使う軸だけ有効にする")


def hand_move():
    """手で軸を動かすとき（ふだんは要らない）: 軸選択のつまみと、＋送り・－送り。"""
    return jog(True, 0.0, caption=("手で動かすときだけ使います", "測定のときは使いません"))


def counter(done, phase=0.0):
    """角度の表示器（HEIDENHAIN ND287）。画面の下の4つのボタンのうち、右はしが「ゼロセット」（会社の実物の写真に合わせた。11/26）。"""
    body = (f'<rect x="16" y="40" width="268" height="168" rx="12" fill="{DARK}"/>'
            f'<rect x="30" y="54" width="240" height="96" rx="6" fill="#DDE6F2"/>'
            + _t(258, 112, 30, "0°00'00.0\"" if done else "0°00'47.5\"", "end", "#1560D4")
            + "".join(f'<rect x="{34 + k * 60}" y="128" width="54" height="18" fill="#C9D3E0"/>' for k in range(4))
            + _t(121, 142, 10, "基準点", fill=FG) + _t(181, 142, 10, "設定", fill=FG) + _t(241, 142, 10, "ゼロセット", fill=FG)
            + "".join(f'<rect x="{40 + k * 60}" y="162" width="42" height="34" rx="6" fill="{HERE if k == 3 else KEY}"/>' for k in range(4))
            + ("" if done else _ring(241, 179, 32, phase)) + _t(150, 236, 15, "角度の表示器（ND287）")
            + _t(150, 276, 14, "0 になりました" if done else "右はしの「ゼロセット」を押す"))
    return _zoom_frame(body, "角度の表示器を0にする", bg="#D9DDE1")


# ------------------------------------------------------------------ 1枚ものの絵（520x300）

def _wide(body, label):
    return _svg(520, 300, body, label)


def scene(phase=0.0):
    body = (f'<rect x="24" y="90" width="150" height="100" rx="8" fill="{DARK}"/><rect x="34" y="100" width="130" height="80" rx="3" fill="#3F7FE0"/>'
            f'<rect x="10" y="194" width="178" height="12" rx="6" fill="{PANEL_EDGE}"/>' + _t(99, 236, 15, "PC", fill=FG)
            + f'<path d="M188 150 C240 150 250 110 316 110" fill="none" stroke="{HERE}" stroke-width="6" stroke-linecap="round" stroke-dasharray="2 12"/>'
            + _t(250, 98, 13, "LAN ケーブル", fill=FG)
            + f'<circle cx="188" cy="150" r="7" fill="#1560D4"/><circle cx="316" cy="110" r="7" fill="#B45309"/>'
            + _t(196, 178, 13, "①PC側の LAN 口", "start", fill="#1560D4") + _t(406, 30, 13, "②制御装置側の LAN 口", fill="#B45309")
            + f'<rect x="316" y="40" width="180" height="150" rx="12" fill="{PANEL}" stroke="{PANEL_EDGE}" stroke-width="3"/>'
            f'<rect x="330" y="54" width="90" height="64" rx="4" fill="#0F2A3A"/><circle cx="460" cy="150" r="16" fill="{RED}"/>'
            f'<circle cx="356" cy="150" r="14" fill="{DARK}"/><circle cx="400" cy="150" r="14" fill="{DARK}"/>' + _t(406, 216, 15, "機械（制御装置）", fill=FG)
            + f'<rect x="210" y="210" width="96" height="50" rx="8" fill="{DARK}"/>' + _t(258, 242, 16, "0.0000", fill="#7CF0A0")
            + _t(258, 284, 13, "角度の表示器", fill=FG)
            + f'<path d="M150 206 C150 240 180 236 210 236" fill="none" stroke="{PANEL_EDGE}" stroke-width="5" stroke-linecap="round"/>')
    return _wide(body, "PC と機械と表示器をつなぐ")


def auto(done, label):
    mid = (f'<circle cx="260" cy="137" r="30" fill="{GREEN}"/><path d="M246 138 L256 149 L276 126" fill="none" stroke="#fff" '
           f'stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>') if done else ""
    body = (f'<rect x="40" y="90" width="140" height="94" rx="8" fill="{DARK}"/><rect x="50" y="100" width="120" height="74" rx="3" fill="#3F7FE0"/>'
            + _t(110, 220, 15, "PC", fill=FG)
            + f'<rect x="340" y="70" width="140" height="130" rx="12" fill="{PANEL}" stroke="{PANEL_EDGE}" stroke-width="3"/>'
            f'<rect x="352" y="82" width="70" height="50" rx="4" fill="#0F2A3A"/><circle cx="448" cy="170" r="13" fill="{RED}"/>'
            + _t(410, 236, 15, "機械", fill=FG)
            + f'<line x1="190" y1="137" x2="330" y2="137" stroke="{GREEN if done else HERE}" stroke-width="7" stroke-linecap="round"'
            + ('' if done else ' stroke-dasharray="3 16"') + '/>' + mid
            + _t(260, 90, 14, label, fill=FG))
    return _wide(body, "PC が自動でやっています")


def product(found):
    ok = (f'<circle cx="400" cy="40" r="26" fill="{GREEN}"/><path d="M388 41 L397 51 L414 30" fill="none" stroke="#fff" '
          f'stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>') if found else ""
    body = (f'<rect x="120" y="20" width="280" height="260" rx="8" fill="#fff" stroke="{PANEL_EDGE}" stroke-width="2"/>'
            f'<rect x="144" y="44" width="110" height="12" fill="{PANEL}"/>' + _t(144, 96, 13, "受注伝票番号", "start", "#59636E")
            + f'<rect x="140" y="106" width="240" height="46" rx="8" fill="#FFF3CF" stroke="{HERE}" stroke-width="3"/>' + _t(260, 138, 26, "50014984")
            + '<rect x="144" y="176" width="232" height="8" fill="#DDE2E7"/><rect x="144" y="196" width="190" height="8" fill="#DDE2E7"/>'
            '<rect x="144" y="216" width="214" height="8" fill="#DDE2E7"/>' + ok)
    return _wide(body, "受注伝票の番号")


def measure(n, total):
    total = max(2, int(total))
    pts = [(40 + i * (440 / (total - 1)), 150 - 28 * math.sin(i / 5.2) - 10 * math.sin(i / 1.7)) for i in range(max(0, min(n, total)))]
    line = ""
    if len(pts) >= 2:
        line = (f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}" fill="none" stroke="#1560D4" '
                f'stroke-width="4" stroke-linejoin="round" stroke-linecap="round"/>')
    dot = f'<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="7" fill="#1560D4"/>' if pts else ""
    body = (f'<rect x="24" y="40" width="472" height="220" rx="10" fill="none" stroke="{PANEL_EDGE}" stroke-width="2"/>'
            f'<line x1="40" y1="150" x2="480" y2="150" stroke="{PANEL_EDGE}" stroke-dasharray="4 6"/>'
            '<line x1="40" y1="96" x2="480" y2="96" stroke="#C8362B" stroke-width="2" stroke-dasharray="8 6"/>'
            '<line x1="40" y1="204" x2="480" y2="204" stroke="#C8362B" stroke-width="2" stroke-dasharray="8 6"/>'
            + _t(476, 88, 12, "この線の中が規格内", "end", "#C8362B") + line + dot
            + _t(260, 290, 14, f"{n} ／ {total} か所", fill=FG))
    return _wide(body, "測っているところ")


def verdict(ok, saved=False):
    """結果の大きな印。ok=True 合格 / False 外れあり / None 規格が画面に無い。"""
    if saved:
        col, mark, msg = GREEN, "M214 132 L246 166 L310 96", "保存しました"
    elif ok is True:
        col, mark, msg = GREEN, "M214 132 L246 166 L310 96", "合格"
    elif ok is False:
        col, mark, msg = "#C8362B", "M222 90 L298 166 M298 90 L222 166", "規格外の項目があります"
    else:
        col, mark, msg = "#5A6876", "M260 84 L260 140 M260 164 L260 168", "値を見て確かめてください"
    body = (f'<circle cx="260" cy="130" r="96" fill="{col}"/><path d="{mark}" fill="none" stroke="#fff" stroke-width="20" '
            f'stroke-linecap="round" stroke-linejoin="round"/>' + _t(260, 276, 26, msg, fill=FG, weight=900))
    return _wide(body, msg)


def table_picture():
    """回転テーブル（1軸の円テーブル）と、回る向きの矢印。"""
    return _wide(_table1(260, 150, 2.0, arrow="on"), "回転テーブル")


def blank():
    return _wide("", "")


# ------------------------------------------------------------------ 入り口のタイルと、ほかの流れの絵

def _tile(w, h, body, label):
    return _svg(w, h, body, label)


def tile_measure():
    body = (f'<rect x="20" y="130" width="260" height="22" rx="6" fill="{PANEL_EDGE}"/>'
            f'<rect x="80" y="62" width="140" height="70" rx="8" fill="{PANEL}" stroke="{PANEL_EDGE}" stroke-width="3"/>'
            f'<ellipse cx="150" cy="64" rx="64" ry="18" fill="{KEY}" stroke="{PANEL_EDGE}" stroke-width="3"/>'
            f'<path d="M96 36 A56 18 0 0 1 204 36" fill="none" stroke="{HERE}" stroke-width="5" stroke-linecap="round"/>'
            f'<path d="M210 32 L198 48 L190 28 Z" fill="{HERE}"/>'
            f'<rect x="224" y="76" width="46" height="36" rx="6" fill="{DARK}"/>' + _t(247, 100, 12, "90.00°", fill="#7CF0A0", weight=900))
    return _tile(300, 165, body, "測る")


def tile_program():
    body = (f'<rect x="24" y="40" width="96" height="70" rx="6" fill="{DARK}"/><rect x="32" y="48" width="80" height="48" rx="3" fill="#3F7FE0"/>'
            f'<rect x="18" y="112" width="108" height="8" rx="4" fill="{PANEL_EDGE}"/>'
            f'<path d="M132 76 L176 76" stroke="{HERE}" stroke-width="6" stroke-linecap="round"/><path d="M174 64 L192 76 L174 88 Z" fill="{HERE}"/>'
            f'<rect x="196" y="30" width="84" height="90" rx="10" fill="{PANEL}" stroke="{PANEL_EDGE}" stroke-width="3"/>'
            f'<rect x="206" y="40" width="42" height="30" rx="3" fill="#0F2A3A"/>'
            f'<rect x="212" y="46" width="28" height="4" fill="#8FE0C0"/><rect x="212" y="56" width="20" height="4" fill="#8FE0C0"/>'
            f'<circle cx="266" cy="100" r="8" fill="{RED}"/>')
    return _tile(300, 165, body, "プログラムを機械に入れる")


def tile_results():
    """保存したグラフを、虫めがねで見る。右上は印刷。"""
    body = (f'<rect x="40" y="14" width="150" height="130" rx="8" fill="#fff" stroke="{PANEL_EDGE}" stroke-width="2"/>'
            f'<polyline points="56,104 82,66 108,86 136,42 170,72" fill="none" stroke="#1560D4" stroke-width="4" stroke-linejoin="round" stroke-linecap="round"/>'
            f'<line x1="56" y1="122" x2="174" y2="122" stroke="{PANEL_EDGE}"/>'
            f'<circle cx="188" cy="92" r="30" fill="#fff" fill-opacity="0.85" stroke="{DARK}" stroke-width="7"/>'
            f'<line x1="210" y1="114" x2="238" y2="142" stroke="{DARK}" stroke-width="11" stroke-linecap="round"/>'
            f'<rect x="232" y="30" width="46" height="30" rx="6" fill="{DARK}"/><rect x="240" y="14" width="30" height="20" rx="2" fill="#fff" stroke="{PANEL_EDGE}" stroke-width="2"/>'
            f'<rect x="240" y="48" width="30" height="18" rx="2" fill="#fff" stroke="{PANEL_EDGE}" stroke-width="2"/>')
    return _tile(300, 165, body, "結果を見る・印刷")


def tile_alarm():
    body = (f'<rect x="60" y="20" width="130" height="104" rx="10" fill="{PANEL}" stroke="{PANEL_EDGE}" stroke-width="3"/>'
            f'<rect x="72" y="32" width="106" height="64" rx="4" fill="#0F2A3A"/>'
            f'<rect x="80" y="74" width="60" height="6" fill="#FF8A80"/><rect x="80" y="84" width="40" height="6" fill="#FF8A80"/>'
            f'<path d="M222 28 L270 112 L174 112 Z" fill="{YELLOW}" stroke="{INK}" stroke-width="4" stroke-linejoin="round"/>'
            f'<rect x="218" y="56" width="8" height="30" rx="3" fill="{INK}"/><circle cx="222" cy="98" r="5" fill="{INK}"/>')
    return _tile(300, 165, body, "アラームを調べる")


def folder():
    """保存した結果（グラフの紙）が、フォルダに入っている。"""
    sheet = lambda x, y: (f'<rect x="{x}" y="{y}" width="96" height="130" rx="6" fill="#fff" stroke="{PANEL_EDGE}" stroke-width="2"/>'
                          f'<polyline points="{x + 12},{y + 72} {x + 32},{y + 44} {x + 52},{y + 58} {x + 76},{y + 28}" fill="none" stroke="#1560D4" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>'
                          f'<rect x="{x + 12}" y="{y + 86}" width="72" height="6" fill="#DDE2E7"/>')
    body = (sheet(100, 24) + sheet(208, 14) + sheet(316, 24)
            + f'<path d="M50 150 L50 262 Q50 272 60 272 L460 272 Q470 272 470 262 L470 160 Q470 150 460 150 L280 150 L260 128 L64 128 Q50 128 50 142 Z" fill="{HERE}" stroke="#B57A00" stroke-width="3" stroke-linejoin="round"/>'
            + _t(260, 224, 26, "保存した結果", fill="#3A2A00", weight=900))
    return _wide(body, "保存した結果")


def printer():
    body = (f'<rect x="150" y="30" width="220" height="90" rx="6" fill="#fff" stroke="{PANEL_EDGE}" stroke-width="3"/>'
            f'<polyline points="170,90 200,60 230,76 270,48 300,70" fill="none" stroke="#1560D4" stroke-width="4"/>'
            f'<rect x="110" y="110" width="300" height="90" rx="14" fill="{DARK}"/><rect x="140" y="170" width="240" height="70" rx="4" fill="#fff" stroke="{PANEL_EDGE}" stroke-width="3"/>'
            f'<circle cx="380" cy="138" r="8" fill="{GREEN}"/>'
            + _t(260, 280, 14, "印刷、またはPDFにします", fill=FG))
    return _wide(body, "印刷とPDF")


def alarm_screen(has_alarm=True, online=True):
    mark = ""
    if not online:                       # 機械につながっていない: 「出ていません」とは言えない（読めていないだけ）
        mark = (f'<circle cx="260" cy="110" r="70" fill="#8A96A3"/><path d="M260 70 L260 118 M260 140 L260 146" fill="none" '
                f'stroke="#fff" stroke-width="14" stroke-linecap="round"/>')
        return _wide(mark + _t(260, 250, 18, "機械につながっていません", fill=FG, weight=900), "アラーム")
    if has_alarm:
        mark = (f'<path d="M260 40 L330 160 L190 160 Z" fill="{YELLOW}" stroke="{INK}" stroke-width="5" stroke-linejoin="round"/>'
                f'<rect x="254" y="80" width="12" height="42" rx="4" fill="{INK}"/><circle cx="260" cy="140" r="7" fill="{INK}"/>')
    else:
        mark = (f'<circle cx="260" cy="110" r="70" fill="{GREEN}"/><path d="M228 112 L252 138 L296 84" fill="none" stroke="#fff" '
                f'stroke-width="14" stroke-linecap="round" stroke-linejoin="round"/>')
    body = (mark + _t(260, 250, 18, "アラームがあります" if has_alarm else "アラームは出ていません", fill=FG, weight=900))
    return _wide(body, "アラーム")


# ------------------------------------------------------------------ はじめに「どうやって準備するか」を選ぶ（分かれ道）

def _pc(x, y, s=1.0):
    return (f'<rect x="{x}" y="{y}" width="{54 * s:.0f}" height="{36 * s:.0f}" rx="4" fill="{DARK}"/>'
            f'<rect x="{x + 4}" y="{y + 4}" width="{46 * s:.0f}" height="{28 * s:.0f}" rx="2" fill="#3F7FE0"/>'
            f'<rect x="{x - 4}" y="{y + 38 * s:.0f}" width="{62 * s:.0f}" height="5" rx="2" fill="{PANEL_EDGE}"/>')


def _cnc(x, y):
    return (f'<rect x="{x}" y="{y}" width="64" height="52" rx="6" fill="{PANEL}" stroke="{PANEL_EDGE}" stroke-width="2"/>'
            f'<rect x="{x + 6}" y="{y + 6}" width="32" height="22" rx="2" fill="#0F2A3A"/><circle cx="{x + 50}" cy="{y + 38}" r="6" fill="{RED}"/>')


def _hand_keys(x, y):
    keys = "".join(f'<rect x="{x + (i % 4) * 14}" y="{y + (i // 4) * 12}" width="11" height="9" rx="2" fill="{KEY}" stroke="{KEY_EDGE}"/>'
                   for i in range(12))
    return (f'<rect x="{x - 6}" y="{y - 6}" width="68" height="46" rx="5" fill="{PANEL}" stroke="{PANEL_EDGE}" stroke-width="2"/>' + keys
            + f'<circle cx="{x + 46}" cy="{y + 18}" r="9" fill="{HERE}" fill-opacity="0.85"/>')


def choice_params(auto):
    """パラメータ: 自動（PC が機械へ入れる）／手（操作盤で打つ）。"""
    if auto:
        body = _pc(14, 18) + _cnc(130, 14) + (f'<path d="M76 38 L120 38" stroke="{HERE}" stroke-width="5" stroke-linecap="round" stroke-dasharray="2 9"/>'
                                               f'<path d="M118 29 L132 38 L118 47 Z" fill="{HERE}"/>')
    else:
        body = _hand_keys(34, 20) + (f'<rect x="130" y="12" width="56" height="62" rx="4" fill="#fff" stroke="{PANEL_EDGE}" stroke-width="2"/>'
                                     + "".join(f'<rect x="138" y="{22 + i * 12}" width="40" height="5" fill="#DDE2E7"/>' for i in range(4)))
    return _svg(200, 86, body, "パラメータ")


def choice_prog(auto):
    """プログラム: 自動（PC が作って入れる）／自分で作る（機械の側で用意する）。"""
    if auto:
        body = _pc(14, 18) + _cnc(130, 14) + (f'<path d="M76 38 L120 38" stroke="{HERE}" stroke-width="5" stroke-linecap="round" stroke-dasharray="2 9"/>'
                                               f'<path d="M118 29 L132 38 L118 47 Z" fill="{HERE}"/>'
                                               + _t(100, 12, 11, "O0100", fill=FG))
    else:
        body = _cnc(18, 14) + (f'<rect x="108" y="12" width="76" height="62" rx="4" fill="#fff" stroke="{PANEL_EDGE}" stroke-width="2"/>'
                               + _t(146, 34, 12, "O0100", fill=FG) + "".join(f'<rect x="116" y="{42 + i * 10}" width="{60 - i * 12}" height="4" fill="#DDE2E7"/>' for i in range(3))
                               + f'<path d="M92 40 L104 40" stroke="{HERE}" stroke-width="4" stroke-linecap="round"/>')
    return _svg(200, 86, body, "測定プログラム")


def flowchart(params, prog):
    """分かれ道を、流れ図で見せる。選んだものは色が付き、まだのものは「？」。"""
    names = {"auto": "自動", "manual": "手で打つ"}
    pnames = {"auto": "自動", "manual": "自分で作る"}

    def box(x, w, head, val, col):
        fill = {"ok": "#E3F5EA", "ask": "#FFF3CF", "plain": "#EEF2F6"}[col]
        edge = {"ok": GREEN, "ask": HERE, "plain": PANEL_EDGE}[col]
        return (f'<rect x="{x}" y="70" width="{w}" height="86" rx="12" fill="{fill}" stroke="{edge}" stroke-width="3"/>'
                + _t(x + w / 2, 100, 15, head, fill=FG) + _t(x + w / 2, 136, 19, val, fill=FG))

    def arrow(x):
        return (f'<path d="M{x} 113 L{x + 20} 113" stroke="{PANEL_EDGE}" stroke-width="4" stroke-linecap="round"/>'
                f'<path d="M{x + 18} 105 L{x + 30} 113 L{x + 18} 121 Z" fill="{PANEL_EDGE}"/>')

    pv = names.get(params) if params else "？"
    gv = pnames.get(prog) if prog else "？"
    body = (box(10, 118, "パラメータ", pv, "ok" if params else "ask") + arrow(130)
            + box(166, 118, "プログラム", gv, "ok" if prog else "ask") + arrow(286)
            + box(322, 86, "測る", "", "plain") + arrow(410)
            + box(446, 86, "保存", "", "plain")
            + _t(270, 36, 16, "分かれ道は、はじめの1回だけです", fill="#59636E"))
    return _svg(540, 200, body, "流れ図")


def params_manual():
    body = (_hand_keys(60, 90) + _t(100, 60, 15, "操作盤で打つ", fill=FG)
            + f'<rect x="250" y="40" width="190" height="200" rx="8" fill="#fff" stroke="{PANEL_EDGE}" stroke-width="2"/>'
            + _t(345, 70, 14, "番号  値", fill=FG)
            + "".join(_t(300, 108 + i * 30, 15, f"{n}", "middle", "#59636E") + f'<rect x="330" y="{94 + i * 30}" width="80" height="6" fill="#DDE2E7"/>'
                      for i, n in enumerate((1815, 2000, 2024, 2084)))
            + f'<path d="M244 140 L212 140" stroke="{HERE}" stroke-width="5" stroke-linecap="round"/><path d="M216 131 L202 140 L216 149 Z" fill="{HERE}"/>')
    return _wide(body, "パラメータを手で打つ")


def backlash(rows=(), back=False):
    """作業標準「分割はバックラッシ補正 0 で測る」: 機械から読んだ 1851・1852 の値。rows=[(軸の文字, 番号, 値 or None)]。
    0 は緑、0 でないものは赤、読めていないものは「―」。"""
    rows = list(rows or [])[:6] or [("", "1851", None), ("", "1852", None)]
    body = (f'<rect x="60" y="30" width="400" height="{70 + 34 * len(rows)}" rx="10" fill="#fff" stroke="{PANEL_EDGE}" stroke-width="2"/>'
            + _t(260, 62, 16, "機械の中の値（PC が読む）", fill=FG))
    for i, (ax, no, v) in enumerate(rows):
        y = 100 + i * 34
        try:
            zero = float(str(v).strip()) == 0
        except (TypeError, ValueError):
            zero = None
        col = "#59636E" if (zero is None or back) else ("#16864C" if zero else "#C8362B")      # back=測り終えたあと: 0 でも 0 でなくても、良し悪しの色は付けない
        val = "―" if v is None else str(v)
        name = {"1851": "バックラッシ補正", "1852": "早送りのとき"}.get(str(no), "")
        body += (_t(110, y, 15, f"{ax + '軸 ' if ax else ''}{no}", "start", FG)
                 + _t(250, y, 13, name, "start", "#59636E")
                 + _t(430, y, 18, val, "end", col))
    return _wide(body, "いまの補正の値（測り終わりました）" if back else "分割は、補正 0 で測る")


def prog_manual(number="O0100"):
    body = (_cnc(70, 80) + _t(102, 170, 14, "機械", fill=FG)
            + f'<rect x="250" y="40" width="190" height="200" rx="8" fill="#fff" stroke="{PANEL_EDGE}" stroke-width="2"/>'
            + _t(345, 76, 20, number, fill=FG)
            + "".join(f'<rect x="274" y="{100 + i * 28}" width="{140 - i * 22}" height="6" fill="#DDE2E7"/>' for i in range(4))
            + f'<path d="M244 140 L160 140" stroke="{HERE}" stroke-width="5" stroke-linecap="round"/><path d="M164 131 L150 140 L164 149 Z" fill="{HERE}"/>')
    return _wide(body, "測定プログラムを機械に用意する")


# ------------------------------------------------------------------ 一旦やめる

def pause_stop(phase=0.0):
    """測っている途中にやめるとき: まず機械の「送り停止」を押す（赤い非常停止はあぶないとき）。"""
    body = (f'<rect x="20" y="30" width="480" height="150" rx="14" fill="{PANEL}" stroke="{PANEL_EDGE}" stroke-width="3"/>'
            f'<rect x="40" y="46" width="130" height="90" rx="6" fill="#0F2A3A"/>'
            + _t(105, 98, 18, "測定中", fill="#7CF0A0")
            + f'<rect x="210" y="60" width="110" height="64" rx="12" fill="{YELLOW}" stroke="{INK}" stroke-width="3"/>'
            + _t(265, 100, 20, "送り停止", fill=INK)
            + _ring(265, 92, 46, phase)
            + f'<circle cx="430" cy="92" r="40" fill="{RED}" stroke="#8E1E17" stroke-width="4"/>'
            + _t(430, 98, 15, "非常停止", fill="#fff")
            + _t(265, 212, 16, "まず ここ", fill=FG) + _t(430, 212, 14, "あぶないとき", fill=FG))
    return _svg(520, 230, body, "まず機械を止める")


def unsaved():
    """まだ保存していない: 結果の紙が、フォルダに入っていない。"""
    body = (f'<rect x="60" y="30" width="150" height="130" rx="8" fill="#fff" stroke="{PANEL_EDGE}" stroke-width="2"/>'
            f'<polyline points="76,124 102,86 128,106 156,62 190,92" fill="none" stroke="#1560D4" stroke-width="4" stroke-linejoin="round" stroke-linecap="round"/>'
            f'<path d="M222 96 L262 96" stroke="{HERE}" stroke-width="6" stroke-linecap="round" stroke-dasharray="3 10"/>'
            f'<path d="M258 84 L278 96 L258 108 Z" fill="{HERE}"/>'
            f'<path d="M290 70 L330 70 L342 84 L430 84 L430 160 L290 160 Z" fill="#E9C46A" stroke="#B88A1B" stroke-width="3" stroke-linejoin="round"/>'
            f'<circle cx="400" cy="46" r="22" fill="{YELLOW}" stroke="{INK}" stroke-width="3"/>' + _t(400, 54, 24, "!", fill=INK, weight=900)
            + _t(360, 194, 15, "まだ入っていません", fill=FG))
    return _svg(480, 210, body, "まだ保存していません")


# ------------------------------------------------------------------ 測り方（測定条件）を決める

def tile_renishaw():
    """三脚の上のレーザーから、回転テーブルの上の XR20 へ、光線が2本。"""
    body = (f'<rect x="20" y="132" width="260" height="20" rx="6" fill="{PANEL_EDGE}"/>'
            f'<rect x="196" y="84" width="70" height="48" rx="8" fill="{PANEL}" stroke="{PANEL_EDGE}" stroke-width="3"/>'
            f'<rect x="214" y="52" width="34" height="34" rx="8" fill="{DARK}" stroke="{PANEL_EDGE}" stroke-width="3"/>'
            f'<circle cx="224" cy="66" r="4" fill="{RED}"/><circle cx="238" cy="66" r="4" fill="{RED}"/>'
            f'<rect x="30" y="56" width="62" height="26" rx="6" fill="{DARK}" stroke="{PANEL_EDGE}" stroke-width="3"/>'
            f'<line x1="61" y1="82" x2="40" y2="132" stroke="{PANEL_EDGE}" stroke-width="5"/><line x1="61" y1="82" x2="82" y2="132" stroke="{PANEL_EDGE}" stroke-width="5"/>'
            f'<line x1="92" y1="64" x2="212" y2="64" stroke="{RED}" stroke-width="3"/>'
            f'<line x1="92" y1="72" x2="212" y2="68" stroke="{HERE}" stroke-width="3"/>')
    return _tile(300, 165, body, "レニショー（CARTO）で測る")


def tile_cond():
    body = (f'<rect x="30" y="20" width="150" height="124" rx="8" fill="#fff" stroke="{PANEL_EDGE}" stroke-width="2"/>'
            + "".join(f'<rect x="44" y="{34 + i * 24}" width="{[90, 60, 100, 70][i]}" height="8" fill="#DDE2E7"/>'
                      f'<rect x="{150}" y="{30 + i * 24}" width="22" height="18" rx="3" fill="#FFF3CF" stroke="{HERE}" stroke-width="2"/>' for i in range(4))
            + f'<circle cx="236" cy="82" r="40" fill="{KEY}" stroke="{PANEL_EDGE}" stroke-width="3"/>'
            + "".join(f'<line x1="{236 + 40 * math.sin(math.radians(a)):.1f}" y1="{82 - 40 * math.cos(math.radians(a)):.1f}" '
                      f'x2="{236 + 31 * math.sin(math.radians(a)):.1f}" y2="{82 - 31 * math.cos(math.radians(a)):.1f}" stroke="{INK}" stroke-width="3"/>'
                      for a in range(0, 360, 30))
            + f'<path d="M236 82 L236 52" stroke="{HERE}" stroke-width="5" stroke-linecap="round"/>')
    return _tile(300, 165, body, "測り方を決める・登録する")


def choice_kind(kind):
    """何を測るか: 分割（等間隔の目盛り）／再現性（止まる所に印）／両方。"""
    def dial(cx, ticks=(), marks=()):
        b = f'<circle cx="{cx}" cy="43" r="30" fill="{KEY}" stroke="{PANEL_EDGE}" stroke-width="3"/>'
        for a in ticks:
            b += (f'<line x1="{cx + 30 * math.sin(math.radians(a)):.1f}" y1="{43 - 30 * math.cos(math.radians(a)):.1f}" '
                  f'x2="{cx + 23 * math.sin(math.radians(a)):.1f}" y2="{43 - 23 * math.cos(math.radians(a)):.1f}" stroke="{INK}" stroke-width="2"/>')
        for a in marks:
            b += f'<circle cx="{cx + 22 * math.sin(math.radians(a)):.1f}" cy="{43 - 22 * math.cos(math.radians(a)):.1f}" r="5" fill="{HERE}"/>'
        return b
    ticks, marks = tuple(range(0, 360, 15)), (0, 90, 180, 270)
    if kind == "division":
        body = dial(100, ticks=ticks)
    elif kind == "repeat":
        body = dial(100, marks=marks)
    else:
        body = dial(60, ticks=ticks) + dial(150, marks=marks)
    return _svg(200, 86, body, "測るもの")


def choice_tilt(tilt):
    """回転（1軸の円テーブルに、回る向きの矢印）か、傾斜（2軸テーブルに、傾く向きの矢印）。"""
    if tilt:
        body = _table2(100, 43, 0.58, tilt="on")
    else:
        body = _table1(100, 43, 0.75, arrow="on")
    return _svg(200, 86, body, "傾斜" if tilt else "回転")


def choice_place(vertical):
    """回転テーブルの置き方: 横置き（円盤が上を向く）か縦置き（円盤が横を向いて立つ）。"""
    if vertical:
        body = (f'<rect x="60" y="68" width="80" height="12" rx="3" fill="{PANEL_EDGE}"/>'
                f'<rect x="92" y="14" width="22" height="56" rx="4" fill="{KEY}" stroke="{PANEL_EDGE}" stroke-width="3"/>'
                f'<ellipse cx="86" cy="42" rx="10" ry="27" fill="{KEY}" stroke="{PANEL_EDGE}" stroke-width="3"/>'
                f'<circle cx="86" cy="42" r="4" fill="{INK}"/>')
    else:
        body = (f'<rect x="60" y="58" width="80" height="14" rx="3" fill="{PANEL_EDGE}"/>'
                f'<rect x="76" y="44" width="48" height="16" rx="3" fill="{KEY}" stroke="{PANEL_EDGE}" stroke-width="3"/>'
                f'<ellipse cx="100" cy="34" rx="40" ry="11" fill="{KEY}" stroke="{PANEL_EDGE}" stroke-width="3"/>'
                f'<circle cx="100" cy="34" r="3" fill="{INK}"/>')
    return _svg(200, 86, body, "縦置き" if vertical else "横置き")


def cond_dial(pitch=10.0, marks=None, hot=None):
    """円盤に目盛り。pitch ごとの目盛りを描く（多すぎるときは間引く）。marks があれば、止まる所の印（橙の丸）を描く。"""
    cx, cy, r = 260, 150, 110
    body = f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{KEY}" stroke="{PANEL_EDGE}" stroke-width="4"/>'
    if marks is None:
        n = max(1, int(round(360 / pitch))) if pitch and pitch > 0 else 1
        step = max(1, math.ceil(n / 72))
        for i in range(0, n, step):
            a = i * 360 / n
            x1, y1 = _pol(cx, cy, r, a)
            x2, y2 = _pol(cx, cy, r - 16, a)
            body += f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{INK}" stroke-width="3"/>'
        body += _t(cx, cy + 10, 30, f"{n} か所", fill=FG)
    else:
        for a in marks:
            x, y = _pol(cx, cy, r - 24, a)
            body += f'<circle cx="{x:.1f}" cy="{y:.1f}" r="12" fill="{HERE}" stroke="{INK}" stroke-width="2"/>' + _t(*_pol(cx, cy, r + 22, a), 14, f"{a:g}°", fill=FG)
        body += _t(cx, cy + 10, 26, f"{len(marks)} か所", fill=FG)
    return _wide(body.replace('font-size="14"', 'font-size="13"'), "測る位置")


def cond_drawer(model="RWE-200"):
    """型式の札が、引き出しに入る。"""
    model = str(model or "RWE-200")[:12]
    body = (f'<rect x="150" y="150" width="240" height="110" rx="10" fill="#E9C46A" stroke="#B88A1B" stroke-width="3"/>'
            f'<rect x="230" y="190" width="80" height="16" rx="6" fill="#B88A1B"/>'
            f'<rect x="190" y="40" width="160" height="90" rx="8" fill="#fff" stroke="{PANEL_EDGE}" stroke-width="3"/>'
            + _t(270, 92, 22, model) + f'<path d="M270 136 L270 150" stroke="{HERE}" stroke-width="6" stroke-linecap="round"/>'
            f'<path d="M258 142 L270 156 L282 142 Z" fill="{HERE}"/>')
    return _wide(body, "この型式で登録する")


# ------------------------------------------------------------------ ことばの説明の絵

def graph():
    """横が角度、縦がずれ。規格の線の中に入っている。"""
    body = (f'<line x1="60" y1="240" x2="480" y2="240" stroke="{INK}" stroke-width="3"/><line x1="60" y1="30" x2="60" y2="240" stroke="{INK}" stroke-width="3"/>'
            f'<line x1="60" y1="70" x2="480" y2="70" stroke="{RED}" stroke-width="2" stroke-dasharray="8 6"/>'
            f'<line x1="60" y1="190" x2="480" y2="190" stroke="{RED}" stroke-width="2" stroke-dasharray="8 6"/>'
            f'<polyline points="60,140 110,110 160,150 210,95 260,160 310,120 360,170 410,105 470,130" fill="none" stroke="#1560D4" stroke-width="4" stroke-linejoin="round"/>'
            + _t(270, 270, 15, "角度 →", fill=FG) + _t(34, 140, 15, "ずれ", fill=FG) + _t(470, 62, 13, "規格", "end", RED) + _t(470, 208, 13, "規格", "end", RED))
    return _wide(body.replace('height="300"', 'height="300"'), "グラフの見方")


def repeat():
    """同じ所に何度も止まる。止まる位置が少しばらつく。"""
    body = f'<line x1="260" y1="40" x2="260" y2="250" stroke="{PANEL_EDGE}" stroke-width="3" stroke-dasharray="6 6"/>'
    pts = ((248, 80), (270, 110), (255, 140), (266, 170), (252, 200), (262, 225))
    for x, y in pts:
        body += f'<circle cx="{x}" cy="{y}" r="9" fill="{HERE}" stroke="{INK}" stroke-width="2"/>'
    body += _t(380, 150, 16, "止まった位置の", fill=FG) + _t(380, 174, 16, "ばらつき", fill=FG) + f'<path d="M320 160 L290 160" stroke="{HERE}" stroke-width="5" stroke-linecap="round"/>'
    return _wide(body, "再現性")


def tile_words():
    body = (f'<rect x="50" y="22" width="130" height="120" rx="8" fill="#fff" stroke="{PANEL_EDGE}" stroke-width="3"/>'
            f'<rect x="62" y="38" width="80" height="8" fill="#DDE2E7"/><rect x="62" y="56" width="104" height="8" fill="#DDE2E7"/><rect x="62" y="74" width="64" height="8" fill="#DDE2E7"/>'
            f'<polyline points="62,126 88,104 112,116 140,92 168,108" fill="none" stroke="#1560D4" stroke-width="3"/>'
            f'<circle cx="218" cy="84" r="44" fill="#E3EEFF" stroke="#1560D4" stroke-width="5"/>' + _t(218, 106, 64, "?", fill="#1560D4", weight=900))
    return _tile(300, 165, body, "使い方・ことばの説明")


def measure_demo():
    """ことばの説明用: 36 か所のうち 10 か所まで入った絵。"""
    return measure(10, 36)


# ------------------------------------------------------------------ 機械に入れる（専用の画面）

def kinds(items, ok=True):
    """見つかった製品の絵。items = [(種別 "回転"/"傾斜", 「80A 200V」など)]。2つなら左右に並べる。"""
    def tick(cx):                                       # 緑のチェックは、その製品の絵の右上に付ける（絵がどれに付いたか分かるように）
        return (f'<circle cx="{cx + 78}" cy="40" r="20" fill="{GREEN}"/><path d="M{cx + 69} 41 L{cx + 76} 49 L{cx + 88} 32" fill="none" '
                f'stroke="#fff" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>')

    def one(cx, kind, sub, two=True):
        if kind == "傾斜":                                # 2軸テーブルに、傾く向きの矢印
            pic = _table2(cx, 120, 0.72 if two else 1.2, tilt="on")
        else:                                            # 1軸の円テーブルに、回る向きの矢印
            pic = _table1(cx, 118, 1.05 if two else 1.4, arrow="on")
        return pic + _t(cx, 214, 26, kind, fill=FG, weight=900) + _t(cx, 244, 16, sub, fill="#59636E")
    items = list(items)[:2] or [("回転", "")]
    xs = [260] if len(items) == 1 else [140, 380]
    body = "".join(one(x, k, s, len(items) > 1) for x, (k, s) in zip(xs, items))
    if ok and not isinstance(ok, bool):                  # ok に種別の集まりを渡すと、その種別の絵にだけチェックを付ける
        body += "".join(tick(x) for x, (k, _s) in zip(xs, items) if k in ok)
    elif ok:
        body += (f'<circle cx="480" cy="34" r="22" fill="{GREEN}"/><path d="M470 35 L477 43 L491 26" fill="none" stroke="#fff" '
                 f'stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>')
    return _wide(body, "見つかった製品")


def plug(done, failed=False):
    """つなぐ: PC と機械。つながったら緑の線とチェック。つながらなかったら赤い ✕（読んでいる絵のままだと、まだ待つのかと思う）。"""
    if failed:
        body = (f'<rect x="40" y="90" width="140" height="94" rx="8" fill="{DARK}"/><rect x="50" y="100" width="120" height="74" rx="3" fill="#3F7FE0"/>'
                + _t(110, 220, 15, "PC", fill=FG)
                + f'<rect x="340" y="70" width="140" height="130" rx="12" fill="{PANEL}" stroke="{PANEL_EDGE}" stroke-width="3"/>'
                f'<rect x="352" y="82" width="70" height="50" rx="4" fill="#0F2A3A"/><circle cx="448" cy="170" r="13" fill="{RED}"/>'
                + _t(410, 236, 15, "機械", fill=FG)
                + '<line x1="190" y1="137" x2="330" y2="137" stroke="#B8C0C8" stroke-width="7" stroke-linecap="round" stroke-dasharray="3 16"/>'
                + f'<circle cx="260" cy="137" r="30" fill="{RED}"/><path d="M247 124 L273 150 M273 124 L247 150" stroke="#fff" '
                  'stroke-width="7" stroke-linecap="round"/>'
                + _t(260, 90, 14, "つながりませんでした", fill=FG))
        return _wide(body, "PC と機械がつながりません")
    return auto(done, "機械とつながりました" if done else "機械を読んでいます")


def _gear(cx, cy, r, teeth=10, fill=KEY, stroke=PANEL_EDGE):
    """歯車（まるに歯を描く）。"""
    pts = ""
    for i in range(teeth * 2):
        rr = r if i % 2 == 0 else r * 0.78
        for a in (i * 180 / teeth - 4, i * 180 / teeth + 4):
            x, y = _pol(cx, cy, rr, a)
            pts += f"{x:.1f},{y:.1f} "
    return (f'<polygon points="{pts.strip()}" fill="{fill}" stroke="{stroke}" stroke-width="2.5" stroke-linejoin="round"/>'
            f'<circle cx="{cx}" cy="{cy}" r="{r * 0.28:.1f}" fill="{PANEL}" stroke="{stroke}" stroke-width="2"/>')


def choice_measure_kind(kind):
    """測定の種類: モーター（モーターと小さな歯車）／駆動装置（歯車がかみ合う箱）／フルクロ（目盛りの円盤と検出器）。"""
    if kind == "セミ・モーター":
        body = (f'<rect x="38" y="26" width="64" height="34" rx="6" fill="{PANEL}" stroke="{PANEL_EDGE}" stroke-width="3"/>'
                f'<rect x="102" y="38" width="18" height="10" fill="{KEY}" stroke="{PANEL_EDGE}" stroke-width="2"/>'
                + _gear(144, 43, 22, 9) + _t(70, 48, 13, "M", fill=FG))
    elif kind == "セミ・駆動装置":
        body = (f'<rect x="40" y="10" width="120" height="66" rx="10" fill="none" stroke="{PANEL_EDGE}" stroke-width="3" stroke-dasharray="6 4"/>'
                + _gear(80, 44, 22, 9, fill=KEY) + _gear(122, 44, 18, 8, fill=PANEL))
    else:
        body = (f'<circle cx="92" cy="43" r="31" fill="{KEY}" stroke="{PANEL_EDGE}" stroke-width="3"/>')
        for a in range(0, 360, 20):
            x1, y1 = _pol(92, 43, 31, a)
            x2, y2 = _pol(92, 43, 24, a)
            body += f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{INK}" stroke-width="2"/>'
        body += (f'<rect x="132" y="30" width="30" height="26" rx="5" fill="{PANEL}" stroke="{HERE}" stroke-width="3"/>'
                 f'<line x1="132" y1="43" x2="118" y2="43" stroke="{HERE}" stroke-width="3"/>')
    return _svg(200, 86, body, "測定の種類")


def renzoku(items, cur=0, back=False):
    """連続測定: 2つの札（フルクロ→セミクロ）を矢印でつなぐ。items=[(名前,何を測る,種類)]、cur=いま何番目（全部済んだら len）。
    済んだ札は緑のチェック・いまの札はオレンジの枠。back=最後にフルへもどす矢印を描く。"""
    n = max(1, min(2, len(items)))
    xs = [30, 290] if n == 2 else [150]
    body = ""
    for i, (name, what, kind) in enumerate(items[:2]):
        x = xs[i]
        done, here = i < cur, i == cur
        edge = GREEN if done else (HERE if here else PANEL_EDGE)
        body += (f'<rect x="{x}" y="46" width="200" height="190" rx="14" fill="#fff" stroke="{edge}" stroke-width="{6 if here else 3}"/>')
        body += f'<g transform="translate({x + 6},{60})">' + choice_measure_kind(kind).split("</title>")[1].rsplit("</svg>", 1)[0] + "</g>"
        body += _t(x + 100, 172, 28, name, fill=FG)
        body += _t(x + 100, 206, 16, what, fill="#59636E", weight=600)
        if done:
            body += (f'<circle cx="{x + 176}" cy="70" r="18" fill="{GREEN}"/><path d="M{x + 167} 70 L{x + 174} 78 L{x + 187} 61" '
                     f'fill="none" stroke="#fff" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>')
        elif here:
            body += _t(x + 100, 36, 15, "いま", fill="#8A6A00")
    if n == 2:
        body += (f'<path d="M232 141 L276 141" stroke="{PANEL_EDGE}" stroke-width="7" stroke-linecap="round"/>'
                 f'<path d="M264 128 L280 141 L264 154" fill="none" stroke="{PANEL_EDGE}" stroke-width="7" '
                 f'stroke-linecap="round" stroke-linejoin="round"/>')
    if back:
        body += (f'<path d="M390 244 C390 282 130 282 130 244" fill="none" stroke="{HERE}" stroke-width="5" stroke-linecap="round" '
                 f'stroke-dasharray="3 10"/><path d="M122 254 L130 240 L142 252" fill="none" stroke="{HERE}" stroke-width="5" '
                 f'stroke-linecap="round" stroke-linejoin="round"/>' + _t(260, 296, 13, "最後に、フルへもどすか選びます", fill="#8A6A00"))
    return _wide(body, "連続して測る")


# ------------------------------------------------------------------ ことばの説明: 中身ごとの絵（11/26。どのカードも同じ折れ線だった）

BLUE = "#1560D4"
_PTS = ((70, 150), (115, 118), (160, 158), (205, 100), (250, 170), (295, 125), (340, 178), (385, 110), (430, 140), (470, 132))


def _axes(x_label="角度 →", y_label="ずれ"):
    return (f'<line x1="60" y1="240" x2="490" y2="240" stroke="{INK}" stroke-width="3"/>'
            f'<line x1="60" y1="30" x2="60" y2="240" stroke="{INK}" stroke-width="3"/>'
            + _t(275, 272, 15, x_label, fill=FG) + _t(30, 140, 15, y_label, fill=FG))


def _line(pts, color=BLUE, w=4, dots=False):
    s = " ".join(f"{x},{y}" for x, y in pts)
    out = f'<polyline points="{s}" fill="none" stroke="{color}" stroke-width="{w}" stroke-linejoin="round"/>'
    if dots:
        out += "".join(f'<circle cx="{x}" cy="{y}" r="5" fill="{color}"/>' for x, y in pts)
    return out


def _arrow2(x1, y1, x2, y2, color=HERE):
    """両はしに矢じりのある線。"""
    a = math.atan2(y2 - y1, x2 - x1)

    def head(x, y, ang):
        p1 = (x - 12 * math.cos(ang - 0.45), y - 12 * math.sin(ang - 0.45))
        p2 = (x - 12 * math.cos(ang + 0.45), y - 12 * math.sin(ang + 0.45))
        return f'<polygon points="{x:.1f},{y:.1f} {p1[0]:.1f},{p1[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}" fill="{color}"/>'
    return (f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="4"/>'
            + head(x2, y2, a) + head(x1, y1, a + math.pi))


def both_dirs():
    """時計回りと反時計回りで、止まる位置が少し違う。その差がバックラッシ。"""
    cw = _PTS
    ccw = tuple((x, y - 38) for x, y in _PTS)
    body = (_axes() + _line(cw, BLUE, dots=True) + _line(ccw, RED, dots=True)
            + _arrow2(340, 178 - 38 + 6, 340, 178 - 6)
            + _t(331, 226, 15, "↑ この差 = バックラッシ", "start", fill=FG)
            + f'<rect x="300" y="24" width="18" height="6" fill="{BLUE}"/>' + _t(324, 32, 14, "時計回り（CW）", "start", fill=FG)
            + f'<rect x="300" y="44" width="18" height="6" fill="{RED}"/>' + _t(324, 52, 14, "反時計回り（CCW）", "start", fill=FG))
    return _wide(body, "両方の向きで測る")


def wheel_worm():
    """ホイールは1周を大きな刻みで、ウォームは短い範囲を細かい刻みで。"""
    cx, cy, r = 140, 140, 92
    body = f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="#F4F6F8" stroke="{PANEL_EDGE}" stroke-width="4"/>'
    for i in range(12):
        x1, y1 = _pol(cx, cy, r - 14, i * 30)
        x2, y2 = _pol(cx, cy, r, i * 30)
        body += f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{INK}" stroke-width="4"/>'
    a, b = _pol(cx, cy, r, 20), _pol(cx, cy, r, 40)
    body += f'<path d="M{a[0]:.1f},{a[1]:.1f} A{r},{r} 0 0 1 {b[0]:.1f},{b[1]:.1f}" fill="none" stroke="{HERE}" stroke-width="9"/>'
    body += _t(cx, 262, 15, "ホイール: 1周を大きな刻み", fill=FG)
    body += f'<rect x="300" y="50" width="190" height="150" rx="10" fill="#FFF7E0" stroke="{HERE}" stroke-width="4"/>'
    body += f'<line x1="320" y1="150" x2="470" y2="150" stroke="{INK}" stroke-width="3"/>'
    for i in range(16):
        x = 320 + i * 10
        h = 26 if i % 5 == 0 else 14
        body += f'<line x1="{x}" y1="150" x2="{x}" y2="{150 - h}" stroke="{INK}" stroke-width="2"/>'
    m = _pol(cx, cy, r, 30)
    body += f'<line x1="{m[0]:.1f}" y1="{m[1]:.1f}" x2="300" y2="90" stroke="{HERE}" stroke-width="3" stroke-dasharray="6 5"/>'
    body += _t(395, 182, 14, "短い範囲を拡大", fill=FG)
    body += _t(395, 262, 15, "ウォーム: 細かい刻み", fill=FG)
    return _wide(body, "ホイールとウォーム")


def accuracy_dial():
    """言った角度（点線）と、本当に回った角度（実線）のずれ。"""
    cx, cy, r = 180, 150, 110
    body = f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="#F4F6F8" stroke="{PANEL_EDGE}" stroke-width="4"/>'
    x1, y1 = _pol(cx, cy, r + 10, 50)
    x2, y2 = _pol(cx, cy, r + 10, 62)
    body += f'<line x1="{cx}" y1="{cy}" x2="{x1:.1f}" y2="{y1:.1f}" stroke="{INK}" stroke-width="4" stroke-dasharray="10 7"/>'
    body += f'<line x1="{cx}" y1="{cy}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{BLUE}" stroke-width="5"/>'
    a1, a2 = _pol(cx, cy, 70, 50), _pol(cx, cy, 70, 62)
    body += f'<path d="M{a1[0]:.1f},{a1[1]:.1f} A70,70 0 0 1 {a2[0]:.1f},{a2[1]:.1f}" fill="none" stroke="{HERE}" stroke-width="7"/>'
    body += f'<circle cx="{cx}" cy="{cy}" r="7" fill="{INK}"/>'
    body += (f'<line x1="330" y1="90" x2="364" y2="90" stroke="{INK}" stroke-width="4" stroke-dasharray="10 7"/>' + _t(372, 96, 15, "言った角度", "start", fill=FG)
             + f'<line x1="330" y1="130" x2="364" y2="130" stroke="{BLUE}" stroke-width="5"/>' + _t(372, 136, 15, "本当に回った角度", "start", fill=FG)
             + f'<rect x="330" y="166" width="34" height="8" fill="{HERE}"/>' + _t(372, 176, 15, "ずれ（精度）", "start", fill=FG))
    return _wide(body, "分割の精度")


def pp_graph():
    """一番大きいずれと一番小さいずれの差。"""
    body = (_axes() + _line(_PTS)
            + f'<line x1="60" y1="100" x2="500" y2="100" stroke="{PANEL_EDGE}" stroke-width="2" stroke-dasharray="5 5"/>'
            + f'<line x1="60" y1="178" x2="500" y2="178" stroke="{PANEL_EDGE}" stroke-width="2" stroke-dasharray="5 5"/>'
            + f'<circle cx="205" cy="100" r="9" fill="{HERE}" stroke="{INK}" stroke-width="2"/>'
            + f'<circle cx="340" cy="178" r="9" fill="{HERE}" stroke="{INK}" stroke-width="2"/>'
            + _arrow2(510, 104, 510, 174) + _t(205, 84, 15, "一番大きい", fill=FG) + _t(340, 206, 15, "一番小さい", fill=FG)
            + _t(522, 145, 18, "PP", "start", fill=FG))
    return _svg(560, 300, body, "精度（PP）")


def single_graph():
    """となりへ1歩動いたときの、ずれの変化。"""
    body = (_axes() + _line(_PTS, dots=True)
            + _line(((205, 100), (250, 170)), HERE, 9)
            + f'<line x1="205" y1="100" x2="205" y2="170" stroke="{PANEL_EDGE}" stroke-width="2" stroke-dasharray="5 5"/>'
            + f'<line x1="205" y1="170" x2="250" y2="170" stroke="{PANEL_EDGE}" stroke-width="2" stroke-dasharray="5 5"/>'
            + _arrow2(190, 106, 190, 164) + _t(186, 214, 15, "1歩ぶんのずれ", fill=FG))
    return _wide(body, "単一誤差")


def adjacent_graph():
    """となり合う2歩が逆向きに重なった『でっぱり』。"""
    body = (_axes() + _line(_PTS, dots=True)
            + _line(((160, 158), (205, 100), (250, 170)), HERE, 9)
            + f'<circle cx="205" cy="100" r="13" fill="none" stroke="{RED}" stroke-width="4"/>'
            + _t(205, 74, 16, "でっぱり", fill=RED))
    return _wide(body, "隣接誤差")


def tilt_graph(big=False):
    """一周して、最初の位置にもどらなかったぶん。"""
    end = 62 if big else 108
    pts = ((70, 150), (115, 135), (160, 150), (205, 125), (250, 138), (295, 118), (340, 125), (385, 100), (430, 108), (470, end))
    col = RED if big else HERE
    body = (_axes("角度 → 一周", "ずれ") + _line(pts, dots=True)
            + f'<line x1="70" y1="150" x2="500" y2="150" stroke="{PANEL_EDGE}" stroke-width="2" stroke-dasharray="5 5"/>'
            + f'<circle cx="70" cy="150" r="9" fill="{GREEN}" stroke="{INK}" stroke-width="2"/>' + _t(84, 180, 14, "最初", "start", fill=FG)
            + f'<circle cx="470" cy="{end}" r="9" fill="{col}" stroke="{INK}" stroke-width="2"/>'
            + _arrow2(500, end + 4, 500, 146, col) + _t(510, (end + 150) // 2 + 6, 15, "傾き", "start", fill=FG)
            + _t(456, end - 14 if end > 70 else end + 30, 14, "最後", "end", fill=FG))
    return _svg(560, 300, body, "傾きが大きい" if big else "傾き")


def tilt_graph_big():
    return tilt_graph(big=True)


def main_points():
    """1/N の主な点だけを使う。"""
    pts = tuple((70 + i * 36, 140 + (24 if i % 3 == 1 else -18 if i % 3 == 2 else 0) + (i % 4) * 6) for i in range(12))
    body = _axes() + _line(pts, "#9DB8E8", 3)
    for i, (x, y) in enumerate(pts):
        if i % 3 == 0:
            body += f'<circle cx="{x}" cy="{y}" r="10" fill="{HERE}" stroke="{INK}" stroke-width="2"/>'
        else:
            body += f'<circle cx="{x}" cy="{y}" r="5" fill="#9DB8E8"/>'
    body += f'<circle cx="250" cy="44" r="10" fill="{HERE}" stroke="{INK}" stroke-width="2"/>' + _t(268, 50, 15, "主な点（1/N）だけで PP", "start", fill=FG)
    return _wide(body, "主点評価")


# ------------------------------------------------------------------ 回転テーブル（1軸）と 2軸テーブル（傾斜）の絵（2026-12-08 利用者）
# 回転＝1軸の円テーブルの絵に、回る向きの矢印。傾斜＝2軸テーブル（回転テーブルを傾ける台に載せたもの）の絵に、傾く向きの矢印。
# 2軸の製品で、いま動かす軸は橙の太い矢印、動かさない（取り外す）軸は灰色の点線の矢印に赤い ✕。取り違えるとケガになるため。

OFF_GREY = "#A3ABB4"


def _head(x, y, dx, dy, size, color):
    """(x, y) を先にして (dx, dy) の向きの三角の矢じり。"""
    n = math.hypot(dx, dy) or 1.0
    ux, uy = dx / n, dy / n
    bx, by = x - ux * size, y - uy * size
    px, py = -uy * size * 0.62, ux * size * 0.62
    return (f'<path d="M{x + ux * size * 0.25:.1f} {y + uy * size * 0.25:.1f} L{bx + px:.1f} {by + py:.1f} '
            f'L{bx - px:.1f} {by - py:.1f} Z" fill="{color}"/>')


def _arc_arrow(cx, cy, rx, ry, t0, t1, color, w=6, both=False, dash=False):
    """楕円 (cx, cy, rx, ry) の上を、角度 t0→t1（度。0＝右、90＝手前（下））へ進む矢印。both＝両方の端に矢じり。"""
    n = 28
    pts = []
    for i in range(n + 1):
        t = math.radians(t0 + (t1 - t0) * i / n)
        pts.append((cx + rx * math.cos(t), cy + ry * math.sin(t)))
    size = w * 2.4
    sgn = 1 if t1 >= t0 else -1

    def tan(tdeg):
        t = math.radians(tdeg)
        return (-rx * math.sin(t) * sgn, ry * math.cos(t) * sgn)
    # 矢じりの分だけ線を短くする（線の端が矢じりから出ないように）
    trim = 2 if not both else 2
    line_pts = pts[:len(pts) - trim] if not both else pts[trim:len(pts) - trim]
    d = " ".join(f"{x:.1f},{y:.1f}" for x, y in line_pts)
    out = (f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="{w}" stroke-linecap="round" '
           f'stroke-linejoin="round"' + (f' stroke-dasharray="{w * 1.2:.1f} {w * 1.4:.1f}"' if dash else "") + '/>')
    ex, ey = pts[-1]
    out += _head(ex, ey, *tan(t1), size, color)
    if both:
        sx, sy = pts[0]
        dx, dy = tan(t0)
        out += _head(sx, sy, -dx, -dy, size, color)
    return out


def _cross(x, y, r=11):
    return (f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r + 3}" fill="#fff" stroke="#DC2626" stroke-width="3"/>'
            f'<path d="M{x - r * .55:.1f} {y - r * .55:.1f} L{x + r * .55:.1f} {y + r * .55:.1f} M{x + r * .55:.1f} {y - r * .55:.1f} '
            f'L{x - r * .55:.1f} {y + r * .55:.1f}" stroke="#DC2626" stroke-width="3.5" stroke-linecap="round"/>')


def _arrow_style(state):
    """矢印の状態 → (色, 点線か)。state: "on"（動かす）／"off"（取り外す）／None（描かない）。"""
    return (HERE, False) if state == "on" else (OFF_GREY, True)


CREAM, CREAM_EDGE, CREAM_DARK = "#EFE8D6", "#A89F88", "#DCD3BC"     # 本体のクリーム色（津田駒・北川の実物の色）
STEEL, STEEL_EDGE = "#CDD2D8", "#8D959E"
DRIVE, DRIVE_EDGE = "#3B3436", "#1E1A1B"                            # 駆動側の箱（濃い茶黒）
MOTOR_RED = "#D6312B"


def _motor(x, y, w, h):
    """1軸の円テーブルの横に付くモーター（黒い箱に赤い帯）。"""
    rw = min(18, w * .25)
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="5" fill="#25292E" stroke="#111" stroke-width="2"/>'
            f'<rect x="{x + w - rw}" y="{y + 3}" width="{rw}" height="{h - 6}" rx="3" fill="{MOTOR_RED}"/>'
            f'<rect x="{x + w * .3:.0f}" y="{y + 6}" width="{w * .3:.0f}" height="{h * .3:.0f}" rx="2" fill="{YELLOW}"/>')


def _faceplate(cx, cy, r):
    """正面を向いた円テーブルの面（外の輪・目盛りの輪・中心の穴）。"""
    b = f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{DARK}"/>'
    for i in range(12):
        a = math.radians(i * 30)
        b += f'<circle cx="{cx + r * .84 * math.cos(a):.1f}" cy="{cy + r * .84 * math.sin(a):.1f}" r="{r * .045:.1f}" fill="#555"/>'
    b += f'<circle cx="{cx}" cy="{cy}" r="{r * .72:.1f}" fill="{STEEL}" stroke="{MOTOR_RED}" stroke-width="1.5"/>'
    for i in range(8):
        a = math.radians(i * 45 + 22)
        b += f'<circle cx="{cx + r * .58 * math.cos(a):.1f}" cy="{cy + r * .58 * math.sin(a):.1f}" r="{r * .04:.1f}" fill="#8A929B"/>'
    b += f'<circle cx="{cx}" cy="{cy}" r="{r * .32:.1f}" fill="#9AA2AB" stroke="{STEEL_EDGE}" stroke-width="2"/>'
    return b


def _table1(ox, oy, k=1.0, arrow="on"):
    """1軸の円テーブルを正面から（実物 津田駒 RWA の形: クリーム色の箱の正面に円板、横にモーター）。回る向きは円板のまわりの矢印。
    原点＝絵のまん中。k=1 で横およそ −72〜72、縦 −52〜52。"""
    b = (f'<rect x="-120" y="78" width="260" height="14" rx="3" fill="#B9C0C7" stroke="{STEEL_EDGE}" stroke-width="2"/>'
         f'<rect x="-95" y="-92" width="170" height="170" rx="8" fill="{CREAM}" stroke="{CREAM_EDGE}" stroke-width="2.5"/>'
         + _motor(75, 10, 58, 50) + _faceplate(-10, -8, 70))
    if arrow:
        col, dash = _arrow_style(arrow)
        b += _arc_arrow(-10, -8, 88, 88, 200, 490, col, 9, dash=dash)
        if arrow == "off":
            b += _cross(-10, -104, 14)
    return f'<g transform="translate({ox},{oy}) scale({k * 0.55:.4f}) translate(-10,0)">{b}</g>'


def _table_top(cx, cy, rx):
    """面が上の円テーブル（正面からは薄い楕円と厚み）。"""
    return (f'<rect x="{cx - rx}" y="{cy}" width="{2 * rx}" height="14" fill="{STEEL}" stroke="{STEEL_EDGE}" stroke-width="2"/>'
            f'<ellipse cx="{cx}" cy="{cy + 14}" rx="{rx}" ry="{rx * .15:.1f}" fill="{STEEL}" stroke="{STEEL_EDGE}" stroke-width="2"/>'
            f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{rx * .15:.1f}" fill="#E3E7EB" stroke="{STEEL_EDGE}" stroke-width="2"/>'
            f'<ellipse cx="{cx}" cy="{cy}" rx="{rx * .3:.1f}" ry="{rx * .05:.1f}" fill="#9AA2AB"/>')


def _trunnion_front(tilt, rot):
    """2軸テーブルを正面から（実物 津田駒 TWA/TWS・北川 TT に合わせた両持ちの形）。
    左＝サポート側（四角い柱・正面に丸いふた）、右＝駆動側（背の高い濃い色の箱）、間＝回転軸のボディ、上に円テーブル。
    傾ける軸は左右に通る一点鎖線。原点＝傾ける軸の中心。横 −232〜230、縦 −96〜93。"""
    b = (f'<rect x="-208" y="80" width="416" height="13" rx="3" fill="#B9C0C7" stroke="{STEEL_EDGE}" stroke-width="2"/>'
         f'<rect x="-192" y="-62" width="74" height="142" rx="7" fill="{CREAM}" stroke="{CREAM_EDGE}" stroke-width="2.5"/>'
         f'<circle cx="-155" cy="0" r="27" fill="{CREAM_DARK}" stroke="{CREAM_EDGE}" stroke-width="2"/>'
         f'<circle cx="-155" cy="0" r="9" fill="#BDB4A0"/><circle cx="-155" cy="52" r="11" fill="{DARK}"/>'
         f'<path d="M112 80 L112 -80 Q112 -94 126 -94 L192 -94 Q206 -94 206 -80 L206 80 Z" fill="{DRIVE}" stroke="{DRIVE_EDGE}" stroke-width="2.5"/>'
         f'<rect x="124" y="-80" width="8" height="40" rx="2" fill="{MOTOR_RED}"/>'
         f'<circle cx="159" cy="0" r="22" fill="none" stroke="#5A5254" stroke-width="2"/>'
         f'<path d="M-118 -30 L112 -30 L112 44 Q112 66 90 66 L-96 66 Q-118 66 -118 44 Z" fill="{CREAM}" stroke="{CREAM_EDGE}" stroke-width="2.5"/>'
         + _table_top(-3, -44, 84)
         + f'<line x1="-232" y1="0" x2="230" y2="0" stroke="#5B6672" stroke-width="2" stroke-dasharray="14 4 3 4"/>')
    if rot:
        col, dash = _arrow_style(rot)
        b += _arc_arrow(-3, -40, 104, 24, 160, 388, col, 8, dash=dash)
        if rot == "off":
            b += _cross(-3, -72, 13)
    if tilt:
        col, dash = _arrow_style(tilt)
        b += _arc_arrow(-218, 0, 14, 50, -80, 240, col, 8, both=True, dash=dash)
        if tilt == "off":
            b += _cross(-218, -66, 13)
    return b


def _trunnion_side(tilt, label=True):
    """横から見た小窓（傾ける軸の向きに見る）: 柱の上でボディが軸のまわりに傾く。原点＝小窓のまん中。横 −75〜75、縦 −85〜85。"""
    col, dash = _arrow_style(tilt or "on")
    b = (f'<rect x="-75" y="-85" width="150" height="170" rx="12" fill="#fff" stroke="#C5CAD0" stroke-width="2.5"/>'
         + (_t(0, -60, 19, "横から見ると", fill="#59636E") if label else "")
         + f'<g transform="translate(0,{22 if label else 8}) scale({0.5 if label else 0.6})">'
           f'<rect x="-90" y="70" width="180" height="14" fill="#B9C0C7"/>'
           f'<rect x="-40" y="-40" width="80" height="110" rx="8" fill="{CREAM}" stroke="{CREAM_EDGE}" stroke-width="3"/>'
           f'<g transform="rotate(-30 0 0)"><rect x="-70" y="-26" width="140" height="44" rx="6" fill="{CREAM_DARK}" stroke="{CREAM_EDGE}" stroke-width="3"/>'
           f'<rect x="-62" y="-40" width="124" height="14" fill="{STEEL}" stroke="{STEEL_EDGE}" stroke-width="2"/></g>'
           f'<circle cx="0" cy="0" r="9" fill="{DARK}"/>'
         + _arc_arrow(0, 0, 120, 120, -70, 2, col, 12, both=True, dash=dash) + '</g>')
    if tilt == "off":
        b += _cross(42, -22, 11)
    return b


def _table2(ox, oy, k=1.0, tilt="on", rot=None, window=True):
    """2軸テーブル: 正面の絵＋横から見た小窓（12/8 ゆうさんが選んだ案D）。
    tilt / rot: "on"（動かす・橙）／"off"（取り外す・灰色の点線と ✕）／None（矢印なし）。
    小さい絵（k が 0.7 より小さい）は、小窓の「横から見ると」の字を出さず、中の絵を大きくする。
    原点＝絵全体のまん中。k=1 で、小窓ありは横 −156〜155・縦 −48〜47、小窓なしは横 −116〜116。"""
    if window:
        b = f'<g transform="translate(-79,0)">{_trunnion_front(tilt, None if rot is None else rot)}</g>' \
            f'<g transform="translate(235,0)">{_trunnion_side(tilt, k >= 0.7)}</g>'
    else:
        b = _trunnion_front(tilt, rot)
    return f'<g transform="translate({ox},{oy}) scale({k * 0.5:.4f})">{b}</g>'


def axis_kind_pic(kind, sub="", two_axis=None):
    """「回転」「傾斜」の絵1枚（520x300）。傾斜は2軸テーブルに傾く向きの矢印、回転は1軸の円テーブルに回る向きの矢印。"""
    tilt = str(kind or "").startswith("傾斜")
    body = _table2(260, 140, 1.5, tilt="on") if tilt else _table1(260, 140, 1.9, arrow="on")
    body += _t(260, 272, 24, "傾斜（傾く）" if tilt else "回転（回る）", fill=FG, weight=900)
    if sub:
        body += _t(260, 296, 14, sub, fill="#59636E")
    return _wide(body, "傾斜" if tilt else "回転")


def two_axis_which(measure_tilt, tilt_axis="", rot_axis="", w=520, h=250):
    """2軸テーブルで、いま動かす（測る）のはどちらか。動かす軸は橙の矢印、取り外す軸は灰色の点線と ✕。"""
    on_lab, off_lab = _which_labels(measure_tilt, tilt_axis, rot_axis)
    return _svg(w, h, _two_axis_which_body(measure_tilt, tilt_axis, rot_axis), f"2軸テーブル: 動かすのは{on_lab}、取り外すのは{off_lab}")


def _which_labels(measure_tilt, tilt_axis="", rot_axis=""):
    t_lab = "傾斜" + (f"（{tilt_axis}軸）" if tilt_axis else "")
    r_lab = "回転" + (f"（{rot_axis}軸）" if rot_axis else "")
    return (t_lab, r_lab) if measure_tilt else (r_lab, t_lab)


def _two_axis_which_body(measure_tilt, tilt_axis="", rot_axis=""):
    on_lab, off_lab = _which_labels(measure_tilt, tilt_axis, rot_axis)
    body = _table2(184, 110, 1.1, tilt="on" if measure_tilt else "off", rot="off" if measure_tilt else "on")
    body += (f'<rect x="372" y="40" width="144" height="62" rx="10" fill="#FFF3CF" stroke="{HERE}" stroke-width="3"/>'
             + _t(444, 64, 12, "動かす（測る）", fill="#7A5600") + _t(444, 90, 19, on_lab, fill=FG, weight=900)
             + f'<rect x="372" y="114" width="144" height="62" rx="10" fill="#FDECEC" stroke="#DC2626" stroke-width="3"/>'
             + _t(444, 138, 12, "取り外す（動かさない）", fill="#991B1B") + _t(444, 164, 19, off_lab, fill=FG, weight=900))
    return body


def kind_icon(tilt):
    """一覧（測り方の選び）に付ける小さい絵。傾斜＝2軸テーブルと傾く矢印、回転＝1軸の円テーブルと回る矢印。余白を詰めた形。字の高さほどに小さく出すので、傾斜も小窓は付けない（正面の絵と巻きつく矢印だけ）。"""
    if tilt:
        return _svg(160, 70, _table2(81, 34, 0.66, tilt="on", window=False), "傾斜")
    return _svg(160, 70, _table1(80, 35, 0.64, arrow="on"), "回転")


def two_axis_icon(measure_tilt):
    """2軸テーブルで、いま動かす軸だけ橙の矢印（もう一方は灰色の点線と ✕）。文字なしの小さい絵。"""
    return _svg(240, 80, _table2(120, 40, 0.69, tilt="on" if measure_tilt else "off", rot="off" if measure_tilt else "on"), "2軸テーブル: 動かす軸")


def center_theory(n):
    """センタハイトの理屈の絵（1頁に1つのことだけ）。"""
    def arc(deg, color, w=5, r=110, dash=""):
        x, y = _pol(150, 200, r, deg)
        d = f' stroke-dasharray="{dash}"' if dash else ""
        return f'<line x1="150" y1="200" x2="{x:.1f}" y2="{y:.1f}" stroke="{color}" stroke-width="{w}" stroke-linecap="round"{d}/>'

    def arrow(x1, y, x2, color):
        s = 1 if x2 > x1 else -1
        return (f'<line x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" stroke="{color}" stroke-width="6"/>'
                f'<path d="M{x2},{y} l{-14 * s},-9 v18 z" fill="{color}"/>')

    base = f'<rect x="60" y="196" width="180" height="14" rx="5" fill="{DARK}"/>'
    if n == 1:
        body = (base + arc(0, GREEN, 4, dash="8 6") + arc(14, RED)
                + _t(98, 90, 14, "本当の90°", fill=GREEN) + _t(218, 80, 14, "止まる所", fill=RED)
                + _t(150, 250, 15, "指令どおりでも、少しずれて止まる") + _t(150, 274, 12, "絵はずれを大きく描いています"))
    elif n == 2:
        body = (f'<line x1="30" y1="150" x2="270" y2="150" stroke="{INK}" stroke-width="3"/>'
                + "".join(f'<line x1="{x}" y1="140" x2="{x}" y2="160" stroke="{INK}" stroke-width="3"/>' for x in (60, 200, 240))
                + _t(60, 182, 14, "0°") + _t(188, 182, 14, "止まる所", fill=RED) + _t(250, 182, 14, "90°", fill=GREEN)
                + arrow(200, 110, 238, BLUE) + _t(219, 96, 13, "足りない分")
                + _t(150, 230, 15, "送る量 ＝ 90° － 偏差") + _t(150, 256, 13, "偏差が－100秒なら 90°＋100秒 送る"))
    elif n == 3:
        body = (base + arrow(70, 120, 140, BLUE) + f'<circle cx="150" cy="120" r="9" fill="{GREEN}"/>'
                + _t(105, 100, 14, "CW", fill=BLUE) + _t(170, 126, 16, "0°") + _t(150, 250, 15, "0°は、測った時と同じ向き（CW）で寄せる"))
    elif n == 4:
        body = (_t(150, 46, 14, "いつも同じ向きから止める")
                + arrow(120, 100, 216, BLUE) + f'<circle cx="224" cy="100" r="8" fill="{GREEN}"/>' + _t(230, 82, 13, "＋90°")
                + arrow(180, 160, 34, BLUE) + _t(40, 146, 13, "－100°")
                + arrow(34, 196, 70, BLUE) + f'<circle cx="78" cy="196" r="8" fill="{GREEN}"/>' + _t(96, 222, 13, "－90°")
                + _t(150, 260, 13, "歯車の遊びが、同じ側に寄ります"))
    elif n == 5:
        body = (f'<rect x="30" y="80" width="110" height="90" rx="10" fill="#E3F5EA" stroke="{GREEN}" stroke-width="4"/>'
                f'<rect x="160" y="80" width="110" height="90" rx="10" fill="#FBE9E7" stroke="{RED}" stroke-width="4"/>'
                + _t(85, 122, 16, "傾斜の軸") + _t(85, 150, 14, "動かす", fill=GREEN)
                + _t(215, 122, 16, "回転の軸") + _t(215, 150, 14, "動かさない", fill=RED)
                + _t(150, 230, 16, "押す前に、テコ式を逃がす") + _t(150, 256, 12, "当てたまま動かすと、壊れます"))
    elif n == 6:
        body = ""
        for i, t in enumerate(("0°", "＋90°", "－100°", "－90°", "0°")):
            x = 36 + i * 57
            body += f'<circle cx="{x}" cy="130" r="22" fill="#fff" stroke="{BLUE}" stroke-width="4"/>' + _t(x, 135, 12, t)
            if i < 4:
                body += _t(x + 28, 135, 11, "▶", fill=BLUE)
        body += _t(150, 80, 15, "PCのボタンで、1つずつ") + _t(150, 200, 14, "1つ動くと、止まって待ちます") + _t(150, 224, 12, "－100°は通り道（測りません）")
    else:
        body = (base + f'<circle cx="150" cy="140" r="52" fill="{PANEL}" stroke="{PANEL_EDGE}" stroke-width="4"/>'
                f'<rect x="196" y="120" width="60" height="40" rx="6" fill="{DARK}"/>' + _t(226, 108, 13, "測定機")
                + _t(150, 250, 15, "測った時と同じ状態で") + _t(150, 274, 12, "重さが変わると、止まり方が変わります"))
    return _zoom_frame(body, "センタハイトのしくみ")


def tile_center():
    """傾いたテーブルと、テコ式の測定器。"""
    body = (f'<rect x="30" y="150" width="240" height="20" rx="6" fill="{PANEL_EDGE}"/>'
            f'<rect x="112" y="30" width="34" height="120" rx="8" fill="{DARK}" stroke="{PANEL_EDGE}" stroke-width="3"/>'
            f'<circle cx="224" cy="72" r="28" fill="#fff" stroke="{PANEL_EDGE}" stroke-width="4"/>'
            f'<line x1="224" y1="72" x2="236" y2="56" stroke="{RED}" stroke-width="3"/>'
            f'<line x1="198" y1="84" x2="148" y2="98" stroke="{PANEL_EDGE}" stroke-width="6"/>')
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 190">{body}</svg>'
