# -*- coding: utf-8 -*-
"""はじめてモード（レニショー）の準備頁の絵を作る（2026-12-19 作り直し）。

決まり: 写真はぼかさない・つぶさない（元の写真をそのまま大きく出す）。場所は矢印・番号・枠で示す。図の方が分かる所は図で描く。
元の写真: nd287_app/help_images/rn_0*.jpg（社内手順書 K30-099 2版の写真）と tools/rn_src/（同じ手順書から切り出した細部）。
出す先: nd287_app/help_images/rn2_*.jpg
使い方: python tools/レニショーの図を作る.py   （Pillow と日本語の字体が要る）
"""
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
IMG = ROOT / "nd287_app" / "help_images"
SRC = Path(__file__).resolve().parent / "rn_src"
W, H = 1400, 860
S = 2                                    # 2倍で描いて縮める（線をなめらかに）

FONTS = [r"C:\Windows\Fonts\meiryob.ttc", r"C:\Windows\Fonts\YuGothB.ttc", r"C:\Windows\Fonts\msgothic.ttc",
         "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf", "/usr/share/fonts/truetype/fonts-japanese-gothic.ttf"]
FONT = next((f for f in FONTS if Path(f).is_file()), None)
if FONT is None:
    sys.exit("日本語の字体が見つかりません")
THIN = FONT.endswith("ipag.ttf") or FONT.endswith("gothic.ttf")      # 細い字体は、ふちを足して太く見せる

NAVY = (20, 40, 80)
RED = (225, 30, 40)
ORANGE = (240, 150, 0)
YELLOW = (250, 215, 0)
GREEN = (30, 160, 70)
GRAY = (120, 128, 140)
LIGHT = (238, 242, 247)
WHITE = (255, 255, 255)
BLUE = (30, 150, 200)


def font(px):
    return ImageFont.truetype(FONT, px * S)


class Fig:
    def __init__(self, bg=WHITE):
        self.im = Image.new("RGB", (W * S, H * S), bg)
        self.d = ImageDraw.Draw(self.im)

    # ---- 字
    def text(self, x, y, s, px=34, fill=NAVY, anchor="la", bold=True):
        sw = (max(1, round(px * S / 44)) if THIN else 0) if bold else 0
        self.d.multiline_text((x * S, y * S), s, font=font(px), fill=fill, anchor=anchor, stroke_width=sw, stroke_fill=fill,
                              spacing=px * S * 0.28)

    def size(self, s, px):
        b = self.d.multiline_textbbox((0, 0), s, font=font(px), spacing=px * S * 0.28)
        return (b[2] - b[0]) / S, (b[3] - b[1]) / S

    def label(self, x, y, s, px=32, fg=WHITE, bg=NAVY, pad=10, anchor="l"):
        """色つきの札。(x, y) は札の左上（anchor='l'）か中央（'c'）か右上（'r'）。札の四隅を返す。"""
        tw, th = self.size(s, px)
        w, h = tw + pad * 2, th + pad * 2 + px * 0.18
        if anchor == "c":
            x -= w / 2
        elif anchor == "r":
            x -= w
        self.d.rounded_rectangle([x * S, y * S, (x + w) * S, (y + h) * S], radius=10 * S, fill=bg)
        self.text(x + pad, y + pad, s, px, fg)
        return x, y, x + w, y + h

    def badge(self, x, y, n, r=26, bg=ORANGE, fg=WHITE):
        self.d.ellipse([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S], fill=bg, outline=WHITE, width=3 * S)
        self.text(x, y, str(n), int(r * 1.25), fg, anchor="mm")

    # ---- 線
    def line(self, pts, fill=NAVY, w=5, dash=None):
        pts = [(x * S, y * S) for x, y in pts]
        if not dash:
            self.d.line(pts, fill=fill, width=w * S, joint="curve")
            return
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            n = max(1, int(math.hypot(x2 - x1, y2 - y1) / (dash * S * 2)))
            for i in range(n):
                a, b = i / n, (i + 0.5) / n
                self.d.line([(x1 + (x2 - x1) * a, y1 + (y2 - y1) * a), (x1 + (x2 - x1) * b, y1 + (y2 - y1) * b)], fill=fill, width=w * S)

    def arrow(self, x1, y1, x2, y2, fill=RED, w=7, head=22, both=False, outline=True):
        if outline:
            self._arrow(x1, y1, x2, y2, WHITE, w + 6, head + 5, both)
        self._arrow(x1, y1, x2, y2, fill, w, head, both)

    def _arrow(self, x1, y1, x2, y2, fill, w, head, both):
        ang = math.atan2(y2 - y1, x2 - x1)
        bx, by = x2 - head * 0.8 * math.cos(ang), y2 - head * 0.8 * math.sin(ang)
        ax, ay = (x1 + head * 0.8 * math.cos(ang), y1 + head * 0.8 * math.sin(ang)) if both else (x1, y1)
        self.d.line([(ax * S, ay * S), (bx * S, by * S)], fill=fill, width=w * S)
        ends = [(x2, y2, ang)] + ([(x1, y1, ang + math.pi)] if both else [])
        for ex, ey, a in ends:
            p = [(ex, ey), (ex - head * math.cos(a - 0.45), ey - head * math.sin(a - 0.45)),
                 (ex - head * math.cos(a + 0.45), ey - head * math.sin(a + 0.45))]
            self.d.polygon([(x * S, y * S) for x, y in p], fill=fill)

    def ring(self, x, y, r, fill=RED, w=7, ry=None):
        ry = ry or r
        self.d.ellipse([(x - r - 3) * S, (y - ry - 3) * S, (x + r + 3) * S, (y + ry + 3) * S], outline=WHITE, width=(w + 6) * S)
        self.d.ellipse([(x - r) * S, (y - ry) * S, (x + r) * S, (y + ry) * S], outline=fill, width=w * S)

    def box(self, x1, y1, x2, y2, fill=None, outline=NAVY, w=4, r=0):
        self.d.rounded_rectangle([x1 * S, y1 * S, x2 * S, y2 * S], radius=r * S, fill=fill, outline=outline, width=w * S if outline else 0)

    def circle(self, x, y, r, fill=None, outline=NAVY, w=4):
        self.d.ellipse([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S], fill=fill, outline=outline, width=w * S if outline else 0)

    def poly(self, pts, fill=None, outline=None, w=4):
        self.d.polygon([(x * S, y * S) for x, y in pts], fill=fill, outline=outline, width=w * S if outline else 0)

    # ---- 写真（そのまま。大きくするだけ）
    def photo(self, src, x, y, w=None, h=None, crop=None, frame=True):
        im = src if isinstance(src, Image.Image) else Image.open(src)
        im = im.convert("RGB")
        if crop:
            im = im.crop(crop)
        k = min((w or 1e9) / im.width, (h or 1e9) / im.height)
        nw, nh = int(im.width * k), int(im.height * k)
        im = im.resize((nw * S, nh * S), Image.LANCZOS)
        self.im.paste(im, (int(x * S), int(y * S)))
        if frame:
            self.box(x, y, x + nw, y + nh, outline=NAVY, w=3)
        return x, y, nw, nh, k

    def save(self, name):
        out = self.im.resize((W, H), Image.LANCZOS)
        out.save(IMG / (name + ".jpg"), quality=93)
        print(name)


def title(f, s, sub=None):
    f.box(0, 0, W, 74, fill=NAVY, outline=None)
    f.text(24, 16, s, 40, WHITE)
    if sub:
        f.text(W - 24, 26, sub, 26, (200, 215, 240), anchor="ra", bold=False)


# ============================================================ 1. 全体の並べ方（図）
def beam(f, pts, w=6):
    f.line(pts, fill=(255, 190, 190), w=w + 8)
    f.line(pts, fill=RED, w=w)


def draw_laser(f, x, y):
    """横から見たレーザーと三脚。(x, y) はレーザーの出口（右はしの真ん中）。"""
    f.box(x - 250, y - 48, x, y + 48, fill=(200, 205, 212), outline=NAVY, r=10)
    f.box(x - 250, y - 48, x, y - 22, fill=(40, 44, 52), outline=NAVY, r=8)
    f.box(x - 18, y - 40, x + 6, y + 40, fill=(30, 30, 34), outline=NAVY, r=4)          # 出口の黒い枠
    f.box(x - 170, y + 48, x - 80, y + 74, fill=GRAY, outline=NAVY)                       # 台（左右・向きのつまみ）
    f.line([(x - 125, y + 74), (x - 125, y + 190)], fill=(60, 60, 66), w=16)
    for dx in (-110, 0, 110):
        f.line([(x - 125, y + 190), (x - 125 + dx, y + 330)], fill=(60, 60, 66), w=10)


def draw_interf(f, x, y, vertical):
    """干渉計（黒い箱）とスタンド。(x, y) は箱の中心。vertical=True は穴が上下に並ぶ向き。"""
    if vertical:
        f.line([(x + 34, y - 150), (x + 34, y + 250)], fill=(150, 155, 165), w=12)
        f.box(x - 6, y + 250, x + 74, y + 300, fill=(40, 44, 70), outline=NAVY)
        f.box(x - 34, y - 78, x + 34, y + 78, fill=(30, 30, 34), outline=NAVY, r=6)
        f.line([(x - 34, y), (x + 34, y)], fill=(90, 90, 98), w=3)
    else:
        f.line([(x, y + 34), (x, y + 250)], fill=(150, 155, 165), w=12)
        f.box(x - 40, y + 250, x + 40, y + 300, fill=(40, 44, 70), outline=NAVY)
        f.box(x - 38, y - 38, x + 38, y + 38, fill=(30, 30, 34), outline=NAVY, r=6)


def fig_layout(tilt):
    f = Fig()
    title(f, "並べ方: レーザー → 干渉計 → XR20-W", "傾斜を測るとき" if tilt else "回転を測るとき")
    by = 330                                              # 光の高さ
    lx = 330                                              # レーザーの出口
    draw_laser(f, lx, by)
    f.line([(40, 662), (1360, 662)], fill=GRAY, w=4)      # 床
    ix = 800
    if tilt:
        f.text(24, 90, "軸の正面から見た図", 30, GRAY)
        # 傾斜の面（立っている。手前から見ると丸い）と、その真ん中に付いた XR20（手前に突き出している）
        cx = 1140
        f.circle(cx, by + 60, 220, fill=(215, 205, 180), outline=NAVY) if False else f.circle(cx, by, 200, fill=(215, 205, 180), outline=NAVY)
        f.box(cx - 150, 610, cx + 150, 662, fill=(190, 180, 160), outline=NAVY)
        f.circle(cx, by, 78, fill=(190, 195, 205), outline=NAVY)                 # 治具
        f.circle(cx, by, 56, fill=(50, 54, 62), outline=NAVY)                    # XR20 本体（手前から見ると丸）
        f.box(cx - 20, by - 84, cx + 20, by + 84, fill=(200, 205, 212), outline=NAVY, r=14)   # 頭（縦長）
        f.line([(cx - 20, by - 70), (cx - 20, by + 70)], fill=BLUE, w=12)        # 青い面（レーザー側）
        f.circle(cx, by, 7, fill=NAVY, outline=None)
        f.text(cx + 215, by - 40, "● 回る軸\n（手前から\n奥へ）", 24, NAVY) if False else None
        f.text(cx + 40, by - 150, "真ん中の点＝回る軸", 24, NAVY)
        f.line([(cx + 60, by - 118), (cx + 8, by - 10)], fill=NAVY, w=3)
        draw_interf(f, ix, by, True)
        beam(f, [(lx + 6, by + 40), (ix - 34, by + 40)])
        beam(f, [(ix + 34, by + 40), (cx - 26, by + 40)])
        beam(f, [(ix + 34, by - 40), (cx - 26, by - 40)])
        f.label(940, 478, "2本の光は 上と下", 28, bg=RED, anchor="c")
        f.arrow(920, 476, 900, by + 56, fill=RED, w=5, head=16)
    else:
        f.text(24, 90, "横から見た図", 30, GRAY)
        f.box(960, 520, 1320, 600, fill=(215, 205, 180), outline=NAVY, r=6)        # 回転テーブル
        f.box(1000, 600, 1280, 662, fill=(190, 180, 160), outline=NAVY)
        f.box(1085, 480, 1195, 520, fill=(190, 195, 205), outline=NAVY)            # 治具
        f.box(1090, 380, 1190, 480, fill=(50, 54, 62), outline=NAVY, r=8)
        f.text(1140, 430, "XR20-W", 24, WHITE, anchor="mm", bold=False)
        f.box(1085, by - 30, 1195, by + 30, fill=(200, 205, 212), outline=NAVY, r=14)   # 頭
        f.line([(1085, by - 22), (1085, by + 22)], fill=BLUE, w=12)                # 青い面（レーザー側）
        f.line([(1140, 130), (1140, 380)], fill=NAVY, w=3, dash=10)
        f.text(1160, 120, "回る軸（上向き）", 26, NAVY)
        draw_interf(f, ix, by, False)
        beam(f, [(lx + 6, by), (ix - 38, by)])
        beam(f, [(ix + 38, by), (1079, by)])
    # 番号と札
    f.badge(60, 245, 1)
    f.label(92, 220, "レーザー（三脚の上で水平）", 28)
    f.badge(400 if tilt else 470, 130, 2)
    f.label(432 if tilt else 502, 104, "干渉計（黒い箱）。動かない台に、\nマグネットスタンドで立てる", 28)
    f.arrow(750, 194, ix - 14, by - (88 if tilt else 46), fill=NAVY, w=5, head=16)
    if tilt:
        f.badge(1010, 590, 3)
        f.label(1042, 566, "XR20 の頭（青い面）", 28, anchor="l")
        f.arrow(1150, 564, 1142, by + 92, fill=NAVY, w=5, head=16)
    else:
        f.badge(1010, 245, 3)
        f.label(1042, 220, "XR20 の頭（青い面）", 28, anchor="l")
        f.arrow(1100, 274, 1100, by - 36, fill=NAVY, w=5, head=16)
    f.box(24, 684, W - 24, 846, fill=LIGHT, outline=None, r=12)
    if tilt:
        f.text(44, 696, "光は、回る軸に直角に、横から当てます。三脚は XR20 の頭と同じ高さに立てます。", 29)
        f.text(44, 742, "傾斜は XR20 が横に寝るので、頭は縦長です。2本の光は上下に並びます。", 29)
        f.text(44, 788, "干渉計は XR20 の頭の近く。ただし、テーブルが傾いてもぶつからない所に置きます。", 29)
    else:
        f.text(44, 696, "光は、回る軸に直角に、横から当てます。三脚は XR20 の頭と同じ高さに立てます。", 29)
        f.text(44, 742, "回転は XR20 が立つので、頭は横長です。2本の光は横に並びます（この図では重なって1本）。", 29)
        f.text(44, 788, "干渉計は XR20 の頭の近く。ただし、テーブルが回ってもぶつからない所に置きます。", 29)
    f.save("rn2_layout_tilt" if tilt else "rn2_layout_rot")


# ============================================================ 写真＋右に説明の形
def photo_page(name, ttl, src, notes, marks=None, crop=None, sub=None, pw=640):
    """左に写真（そのまま）、右に番号つきの説明。marks: [(番号, x, y)]（写真の中の割合 0〜1）。"""
    f = Fig()
    title(f, ttl, sub)
    x, y, nw, nh, k = f.photo(src, 24, 92, w=pw, h=H - 110, crop=crop)
    for n, mx, my in marks or []:
        f.badge(x + mx * nw, y + my * nh, n, r=28)
    tx = x + nw + 36
    ty = 100
    for n, s in notes:
        if n:
            f.badge(tx + 26, ty + 26, n, r=26)
        f.text(tx + (66 if n else 0), ty + 4, s, 32)
        ty += f.size(s, 32)[1] + 46
    f.save(name)
    return f


# ============================================================ 2. レーザーの出口（黒い枠）
def fig_shutter(tilt):
    f = Fig()
    title(f, "レーザーの出口: 黒い枠を回して、光を切り替える", "傾斜を測るとき" if tilt else "回転を測るとき")
    if tilt:
        src = Image.open(IMG / "rn_07_align.jpg").crop((20, 60, 465, 420))
        cap = "縦型（傾斜）で使うときの穴の並び（社内手順書の写真）"
    else:
        src = Image.open(SRC / "shutter_start.png")
        cap = "この穴の並びから始めます（社内手順書の写真）"
    x, y, nw, nh, k = f.photo(src, 24, 92, w=700, h=520)
    f.label(24, y + nh + 8, cap, 26, bg=GRAY)
    if tilt:
        f.ring(x + 0.50 * nw, y + 0.56 * nh, 0.295 * nw, fill=ORANGE, w=8)
        f.arrow(x + 0.95 * nw, y + 0.80 * nh, x + 0.82 * nw, y + 0.70 * nh, fill=ORANGE)
        f.label(x + 0.60 * nw, y + nh - 62, "黒い枠（ここを回す）", 28, bg=ORANGE)
        f.ring(x + 0.50 * nw, y + 0.325 * nh, 0.052 * nw, fill=RED, w=6)
        f.ring(x + 0.64 * nw, y + 0.655 * nh, 0.052 * nw, fill=RED, w=6)
        f.label(x + 0.02 * nw, y + 0.04 * nh, "白い所（赤丸の2つ）", 28, bg=RED)
    else:
        f.ring(x + 0.56 * nw, y + 0.515 * nh, 0.232 * nw, fill=ORANGE, w=8)
        f.arrow(x + 0.90 * nw, y + 0.17 * nh, x + 0.735 * nw, y + 0.30 * nh, fill=ORANGE)
        f.label(x + 0.60 * nw, y + 0.04 * nh, "黒い枠（ここを回す）", 28, bg=ORANGE)
        f.ring(x + 0.545 * nw, y + 0.75 * nh, 0.045 * nw, fill=RED, w=6)
        f.arrow(x + 0.22 * nw, y + 0.86 * nh, x + 0.485 * nw, y + 0.77 * nh, fill=RED)
        f.label(x + 0.02 * nw, y + nh - 62, "出口の白い所（返りの光を見る）", 28, bg=RED)
    tx = 760
    f.text(tx, 96, "黒い枠を回すと、光が変わります", 32)
    rows = [("出ない", "しまう時・運ぶ時", None, 0),
            ("細い光（3mm）", "合わせる時", RED, 5),
            ("太い光（6mm）", "測る時", RED, 12)]
    yy = 150
    for i, (a, b, col, bw) in enumerate(rows):
        f.box(tx, yy, W - 24, yy + 120, fill=LIGHT, outline=None, r=12)
        if col:
            f.line([(tx + 30, yy + 60), (tx + 190, yy + 60)], fill=(255, 190, 190), w=bw + 8)
            f.line([(tx + 30, yy + 60), (tx + 190, yy + 60)], fill=col, w=bw)
        else:
            f.line([(tx + 80, yy + 30), (tx + 140, yy + 90)], fill=GRAY, w=8)
            f.line([(tx + 140, yy + 30), (tx + 80, yy + 90)], fill=GRAY, w=8)
        f.text(tx + 215, yy + 16, a, 36, RED if col else NAVY)
        f.text(tx + 215, yy + 66, b, 30, NAVY, bold=False)
        yy += 132
    f.label(tx, yy + 4, "光の出口を、のぞき込まない", 30, bg=RED)
    f.box(24, 700, W - 24, 846, fill=(255, 244, 214), outline=None, r=12)
    f.text(44, 712, "合わせは細い光で始めます。全部合ったら、太い光に戻して測ります。", 30)
    if tilt:
        f.text(44, 758, "傾斜（縦型）は、黒い枠を回して、穴が上の写真の並びになる所で使います。", 30)
        f.text(44, 804, "返りの光は、白い所に赤い点で見えます。", 30)
    else:
        f.text(44, 758, "黒い枠を回して、穴が上の写真の並びになる所から始めます。", 30)
        f.text(44, 804, "返りの光は、赤丸の白い所に赤い点で見えます。", 30)
    f.save("rn2_shutter_tilt" if tilt else "rn2_shutter_rot")


# ============================================================ 3. レーザーの動かし方
def fig_knobs():
    f = Fig()
    title(f, "レーザーの光を動かす つまみ", "写真はレーザーの後ろ")
    x, y, nw, nh, k = f.photo(IMG / "rn_09_laser_back.jpg", 24, 92, h=H - 110, crop=(0, 150, 485, 639))

    def P(px, py):
        return x + px / 485 * nw, y + (py - 150) / 489 * nh
    cx, cy = P(276, 290)                                  # 後ろの丸いつまみ（社内手順書の黄色の丸）
    f.ring(cx, cy, 40, fill=YELLOW, w=8)
    ax, ay = P(345, 250)
    f.arrow(ax, ay - 70, ax, ay + 90, fill=YELLOW, w=9, head=24, both=True)
    f.badge(cx - 4, cy - 76, 1, bg=(200, 160, 0))
    rx, ry = P(72, 380)                                   # 台の横のつまみ（社内手順書の赤い丸）
    f.ring(rx, ry, 38, fill=RED, w=8)
    f.arrow(rx + 50, ry + 6, rx + 330, ry + 6, fill=RED, w=9, head=24, both=True)
    f.badge(rx - 6, ry + 78, 2, bg=RED)
    tx = x + nw + 36
    f.badge(tx + 26, 130, 1, bg=(200, 160, 0))
    f.text(tx + 66, 106, "黄色の丸の 丸いつまみ\n光が 上下 に動く", 36)
    f.badge(tx + 26, 290, 2, bg=RED)
    f.text(tx + 66, 266, "赤い丸の つまみ（台の横）\n光が 左右 に動く", 36)
    f.box(tx, 420, W - 24, 846, fill=LIGHT, outline=None, r=12)
    f.text(tx + 20, 436, "つまみで足りない時", 30, GRAY)
    f.text(tx + 20, 484, "高さが合わない\n → 三脚のハンドルで上げ下げ\n左右に大きくずれている\n → 三脚ごと動かす\n光がななめに入っている\n → 三脚の台のつまみで向きを直す", 31)
    f.text(tx + 20, 790, "印の場所は社内手順書と同じです。", 24, GRAY, bold=False)
    f.save("rn2_knobs")


# ============================================================ 4. 干渉計
def fig_interf(tilt):
    f = Fig()
    title(f, "干渉計に白いふた（ターゲット）をはめて、光を当てる", "傾斜を測るとき" if tilt else "回転を測るとき")
    if tilt:
        x, y, nw, nh, k = f.photo(SRC / "interf_vertical.png", 24, 92, h=H - 110, crop=(60, 20, 485, 639))

        def P(px, py):
            return x + (px - 60) / 425 * nw, y + (py - 20) / 619 * nh
        a = P(273, 316)
        f.ring(a[0], a[1], 34, fill=RED, w=7)
        f.badge(a[0] - 62, a[1] + 52, 2)
        b = P(240, 300)
        f.badge(b[0] - 105, b[1] - 60, 1)
        c = P(405, 225)
        f.ring(c[0], c[1], 30, fill=BLUE, w=7, ry=48)
        f.badge(c[0] - 10, c[1] - 84, 3, bg=BLUE)
        notes = [(1, "干渉計（黒い箱が2つ）。\n傾斜は、箱が上下に並ぶ\n向きで棒に付ける"),
                 (2, "下の箱の穴に、白いふた\n（ターゲット）をはめる。\n細い光を、ふたの真ん中に\n当てる"),
                 (3, "XR20 の頭（青い面）。\n干渉計はこの近くに置く")]
    else:
        x, y, nw, nh, k = f.photo(IMG / "rn_06_target.jpg", 24, 92, w=820, crop=(60, 60, 800, 639))

        def P(px, py):
            return x + (px - 60) / 740 * nw, y + (py - 60) / 579 * nh
        f.box(P(215, 315)[0], P(215, 315)[1], P(500, 455)[0], P(500, 455)[1], outline=ORANGE, w=6, r=6)
        f.badge(P(205, 300)[0], P(205, 300)[1], 1)
        a = P(345, 408)
        f.ring(a[0], a[1], 34, fill=RED, w=7)
        f.badge(a[0] - 20, a[1] + 78, 2)
        c = P(410, 170)
        f.ring(c[0], c[1], 62, fill=BLUE, w=7, ry=40)
        f.badge(c[0] + 88, c[1] - 30, 3, bg=BLUE)
        notes = [(1, "干渉計（黒い箱が2つ）。\n回転は、箱が横に並ぶ\n向きで棒に付ける"),
                 (2, "左の箱の穴に、白いふた\n（ターゲット）をはめる。\n細い光を、ふたの真ん中に\n当てる"),
                 (3, "XR20 の頭（青い面）。\n干渉計はこの近くに置く")]
    tx = x + nw + 30
    ty = 100
    for n, s in notes:
        f.badge(tx + 26, ty + 26, n, bg=BLUE if n == 3 else ORANGE)
        f.text(tx + 64, ty + 4, s, 29)
        ty += f.size(s, 29)[1] + 36
    hh = 290 if tilt else 190
    gx, gy, gw, gh, _ = f.photo(SRC / "target_glow.png", tx, min(max(ty, 470), H - hh - 50), h=hh, crop=(0, 20, 470, 370))
    f.label(tx, gy + gh + 6, "白いふたに光が当たった所", 24, bg=GRAY)
    f.ring(gx + 0.44 * gw, gy + 0.27 * gh, 0.11 * gw, fill=RED, w=5)
    f.save("rn2_interf_tilt" if tilt else "rn2_interf_rot")


# ============================================================ 5. XR20 の最初の向き
def draw_top_xr20(f, cx, cy, ang, r=70):
    """軸の方向から見た XR20 の頭。ang=0 で青い面が左（レーザー側）。"""
    f.circle(cx, cy, r + 26, fill=(60, 64, 72), outline=NAVY)
    a = math.radians(ang)
    ux, uy = math.cos(a), math.sin(a)
    vx, vy = -uy, ux
    hw, hd = r, 22
    pts = [(cx - ux * hd + vx * hw, cy - uy * hd + vy * hw), (cx + ux * hd + vx * hw, cy + uy * hd + vy * hw),
           (cx + ux * hd - vx * hw, cy + uy * hd - vy * hw), (cx - ux * hd - vx * hw, cy - uy * hd - vy * hw)]
    f.poly(pts, fill=(200, 205, 212), outline=NAVY)
    f.line([(cx - ux * hd + vx * hw, cy - uy * hd + vy * hw), (cx - ux * hd - vx * hw, cy - uy * hd - vy * hw)], fill=BLUE, w=12)
    f.line([(cx + ux * hd + vx * hw, cy + uy * hd + vy * hw), (cx + ux * hd - vx * hw, cy + uy * hd - vy * hw)], fill=(20, 20, 24), w=12)


def fig_face(tilt):
    f = Fig()
    title(f, "XR20 の最初の向き: 青い面を、レーザーに正面から向ける", "傾斜を測るとき" if tilt else "回転を測るとき")
    if tilt:
        x, y, nw, nh, k = f.photo(IMG / "rn_08_vertical.jpg", 24, 92, h=470, crop=(300, 130, 700, 400))

        def P(px, py):
            return x + (px - 300) / 400 * nw, y + (py - 130) / 270 * nh
        c = P(397, 265)
        f.ring(c[0], c[1], 62, fill=ORANGE, w=7, ry=105)
        for px, py in ((405, 232), (405, 297)):
            q = P(px, py)
            f.ring(q[0], q[1], 17, fill=RED, w=5)
        f.arrow(P(330, 170)[0], P(330, 170)[1], P(392, 224)[0], P(392, 224)[1], fill=RED)
        f.label(P(305, 135)[0], P(305, 135)[1], "赤い点が2つ（上と下）", 28, bg=RED)
    else:
        x, y, nw, nh, k = f.photo(IMG / "rn_06_target.jpg", 24, 92, h=470, crop=(250, 100, 600, 330))

        def P(px, py):
            return x + (px - 250) / 350 * nw, y + (py - 100) / 230 * nh
        c = P(410, 168)
        f.ring(c[0], c[1], 112, fill=ORANGE, w=7, ry=64)
        for px, py in ((384, 167), (431, 166)):
            q = P(px, py)
            f.ring(q[0], q[1], 17, fill=RED, w=5)
        f.arrow(P(300, 120)[0], P(300, 120)[1], P(376, 160)[0], P(376, 160)[1], fill=RED)
        f.label(P(255, 104)[0], P(255, 104)[1], "赤い点が2つ（左と右）", 28, bg=RED)
    f.label(24, y + nh + 8, "社内手順書の写真: 青い面に光（赤い点）が2つ", 24, bg=GRAY)
    tx = x + nw + 40
    f.text(tx, 92, "回る軸の方向から見た図", 26, GRAY)
    for i, (ang, ok) in enumerate(((0, True), (28, False))):
        yy = 225 + i * 205
        beam(f, [(tx, yy - 14), (tx + 250, yy - 14)], w=4)
        beam(f, [(tx, yy + 14), (tx + 250, yy + 14)], w=4)
        draw_top_xr20(f, tx + 330, yy, ang, r=62)
        if ok:
            f.label(tx + 440, yy - 60, "○ 正面", 32, bg=GREEN)
            f.text(tx + 440, yy + 6, "青い面が光に\nまっすぐ向く", 28, bold=False)
        else:
            f.label(tx + 440, yy - 60, "× ななめ", 32, bg=RED)
            f.text(tx + 440, yy + 6, "返りの光が\nずれる", 28, bold=False)
    f.text(tx, 548, "青い線＝青い面  黒い線＝裏の鏡", 28, NAVY, bold=False)
    f.box(24, 640, W - 24, 846, fill=LIGHT, outline=None, r=12)
    f.text(44, 656, "① 頭を手でゆっくり回して、青い面をレーザーに正面から向ける（勢いよく回さない）", 30)
    f.text(44, 716, "② 干渉計から白いふたを外す → 細い光が2本になって、青い面に当たる", 30)
    f.text(44, 776, "③ 青い面に赤い点が2つ見えるように、レーザーを動かす", 30)
    f.save("rn2_face_tilt" if tilt else "rn2_face_rot")


# ============================================================ 6. 180° 返して、返りを白い所に集める
def fig_flip(tilt):
    f = Fig()
    title(f, "頭を 180° 返して、返りの光を 出口の白い所に集める", "傾斜を測るとき" if tilt else "回転を測るとき")
    f.text(24, 92, "XR20 の頭（青い線＝青い面 / 黒い線＝裏の鏡）", 26, GRAY)
    for i, (ang, cap) in enumerate(((0, "① 今\n青い面がレーザー側"), (180, "② 手でゆっくり 180° 返す\n裏の鏡がレーザー側"))):
        cx = 180 + i * 360
        beam(f, [(cx - 170, 250 - 14), (cx - 96, 250 - 14)], w=4)
        beam(f, [(cx - 170, 250 + 14), (cx - 96, 250 + 14)], w=4)
        draw_top_xr20(f, cx, 250, ang, r=62)
        f.text(cx, 352, cap, 26, anchor="ma")
    f.arrow(318, 250, 372, 250, fill=ORANGE, w=10, head=26)
    by = 560
    f.box(24, 450, 720, 846, fill=LIGHT, outline=None, r=12)
    f.text(44, 462, "鏡が正面を向くと、光が同じ道を戻ってきます", 28)
    f.box(60, by - 40, 220, by + 40, fill=(200, 205, 212), outline=NAVY, r=8)
    f.text(140, by, "レーザー", 24, anchor="mm")
    f.box(390, by - 30, 450, by + 30, fill=(30, 30, 34), outline=NAVY, r=4)
    f.text(420, by + 44, "干渉計", 22, anchor="ma")
    f.box(640, by - 44, 664, by + 44, fill=(20, 20, 24), outline=NAVY)
    f.text(652, by + 56, "鏡", 22, anchor="ma")
    beam(f, [(220, by - 10), (390, by - 10)], w=4)
    beam(f, [(450, by - 16), (640, by - 16)], w=4)
    beam(f, [(450, by + 16), (640, by + 16)], w=4)
    f.arrow(380, by + 14, 232, by + 14, fill=RED, w=5, head=18, outline=False)
    f.text(306, by + 34, "返りの光", 24, RED, anchor="ma")
    f.text(44, 672, "返りの光は2本です。2本が1つに重なって、\n白い所の真ん中に来れば合っています。\nずれる時は、レーザーのつまみで少しずつ直します。", 28)
    if tilt:
        x, y, nw, nh, k = f.photo(Image.open(IMG / "rn_07_align.jpg").crop((20, 60, 465, 420)), 750, 92, w=560)
        f.ring(x + 0.50 * nw, y + 0.325 * nh, 0.055 * nw, fill=RED, w=7)
        f.ring(x + 0.64 * nw, y + 0.655 * nh, 0.055 * nw, fill=RED, w=7)
        f.label(750, y + nh + 8, "レーザーの出口（社内手順書の写真）。赤丸＝白い所", 24, bg=GRAY)
        yy = y + nh + 60
    else:
        x, y, nw, nh, k = f.photo(SRC / "shutter_start.png", 750, 92, w=626)
        f.ring(x + 0.545 * nw, y + 0.75 * nh, 0.048 * nw, fill=RED, w=7)
        f.arrow(x + 0.22 * nw, y + 0.88 * nh, x + 0.485 * nw, y + 0.775 * nh, fill=RED)
        f.label(750, y + nh + 8, "レーザーの出口（社内手順書の写真）。赤丸＝白い所", 24, bg=GRAY)
        yy = 560
    f.box(750, yy, W - 24, 846, fill=(255, 244, 214), outline=None, r=12)
    f.text(770, yy + 14, "③ 細い光のまま、出口を見る", 30)
    f.text(770, yy + 62, "返りの光（赤い点）が、赤丸の白い所の\n真ん中に集まるか見る", 28)
    f.save("rn2_flip_tilt" if tilt else "rn2_flip_rot")


# ============================================================ 7. 太い光に戻して、信号を見る
def fig_signal():
    f = Fig()
    title(f, "太い光（6mm）に戻して、信号の強さを見る")
    x, y, nw, nh, k = f.photo(SRC / "led.png", 24, 92, w=620, crop=(10, 20, 620, 380))
    f.box(x + 0.26 * nw, y + 0.36 * nh, x + 0.66 * nw, y + 0.56 * nh, outline=ORANGE, w=7, r=10)
    f.badge(x + 0.22 * nw, y + 0.34 * nh, 1)
    f.label(24, y + nh + 8, "社内手順書の写真（5つのうち3つ点灯。写真では黄緑に見えます）", 24, bg=GRAY)
    tx = 720
    f.badge(tx + 26, 122, 1)
    f.text(tx + 64, 98, "レーザーの上のランプ", 34)
    rows = [((60, 200, 60), "緑が1〜5個", "信号あり。社内は3個以上をねらう"),
            ((240, 150, 0), "だいだい", "弱い。光が切れそう。合わせ直す"),
            ((225, 30, 40), "赤", "光が切れた。測れない")]
    yy = 160
    for col, a, b in rows:
        f.circle(tx + 30, yy + 28, 18, fill=col, outline=NAVY, w=3)
        f.text(tx + 64, yy, a, 30)
        f.text(tx + 64, yy + 40, b, 25, bold=False)
        yy += 92
    f.box(24, 540, W - 24, 846, fill=LIGHT, outline=None, r=12)
    f.badge(64, 580, 2)
    f.text(104, 556, "CARTO の画面の「信号の強さ」の棒", 34)
    bx = 60
    for i, (col, a, b) in enumerate((((60, 190, 80), "緑", "良い。このまま測れる"), ((240, 190, 0), "黄", "弱い。精度が下がる"), ((225, 30, 40), "赤", "光線遮断。測れない"))):
        xx = bx + i * 440
        f.box(xx, 620, xx + 400, 660, fill=(60, 64, 72), outline=NAVY, r=6)
        f.box(xx + 4, 624, xx + (360, 190, 50)[i], 656, fill=col, outline=None, r=4)
        f.text(xx, 672, a + "＝" + b, 28)
    f.text(60, 730, "測る範囲の はしからはしまで 緑のままか、見ておきます。", 28)
    f.text(60, 776, "黄や赤になる角度があれば、その角度で止めて、もう一度 光を合わせ直します。", 28)
    f.save("rn2_signal")


# ============================================================ 取り付けの写真（そのまま＋番号）
def fig_mount():
    photo_page("rn2_kit", "道具をそろえる", IMG / "rn_01_kit.jpg",
               [(1, "トランクケース（大）\nレーザー・干渉計・\nスタンド・白いふた\n（ターゲット）・水準器"), (2, "トランクケース（小）\nXR20-W・治具"), (3, "三脚"),
                (0, "ほかに: ダイヤルゲージ\n（治具の振れを見る）・\nPC")],
               marks=[(1, 0.33, 0.30), (2, 0.25, 0.68), (3, 0.80, 0.25)], pw=880)
    photo_page("rn2_jig", "治具を、測る軸の真ん中に付ける", IMG / "rn_02_jig.jpg",
               [(1, "治具（取り付けの輪）を\n回る中心に置く"), (2, "M4 ボルトで固定する"),
                (0, "ダイヤルゲージで\n振れを見る\n外周 0.2mm 以内\n端面 0.040mm 以下")],
               marks=[(1, 0.53, 0.42), (2, 0.36, 0.22)])
    photo_page("rn2_xr20", "XR20-W を治具にのせる", IMG / "rn_03_xr20.jpg",
               [(1, "XR20-W を、治具の溝に\n合わせてのせる"), (2, "治具。XR20-W を時計回りに\n回して、クリップをおろして\n固定する"), (3, "頭（青い面と鏡）。\n勢いよく回さない")],
               marks=[(1, 0.50, 0.42), (2, 0.46, 0.72), (3, 0.58, 0.16)])
    photo_page("rn2_tripod", "レーザーを三脚に付ける", IMG / "rn_04_tripod.jpg",
               [(1, "レーザーの底。黒いレバーの\n所の円筒を、出した状態に\nする"), (0, "三脚の台にのせて\nクランプする"),
                (0, "円筒をハンドルで締めて\n固定する")],
               marks=[(1, 0.60, 0.50)])
    f = Fig()
    title(f, "傾斜は、傾斜軸の回る中心に、横向きに付ける", "傾斜を測るとき")
    x, y, nw, nh, k = f.photo(IMG / "rn_08_vertical.jpg", 24, 92, w=900, crop=(150, 40, 871, 520))

    def P(px, py):
        return x + (px - 150) / 721 * nw, y + (py - 40) / 480 * nh
    q = P(690, 250); f.badge(q[0], q[1], 1)
    q = P(530, 320); f.badge(q[0], q[1], 2)
    q = P(397, 265); f.ring(q[0], q[1], 46, fill=ORANGE, w=7, ry=80); f.badge(q[0] - 70, q[1] - 70, 3)
    f.label(24, y + nh + 8, "社内手順書の写真（縦型で使ったとき）", 24, bg=GRAY)
    tx = x + nw + 30
    ty = 100
    for n, s in ((1, "回る面（立っている）の\n真ん中に治具を付ける"), (2, "XR20-W は横向きに\n突き出す"), (3, "頭（青い面）は\n縦長になる")):
        f.badge(tx + 26, ty + 26, n)
        f.text(tx + 64, ty + 4, s, 30)
        ty += f.size(s, 30)[1] + 44
    f.save("rn2_mount_tilt")
    f = Fig()
    title(f, "レーザーの電源を入れて、水平を出す")
    x, y, nw, nh, k = f.photo(IMG / "rn_05_laser.jpg", 24, 92, h=H - 110)
    f.badge(x + 0.45 * nw, y + 0.42 * nh, 3)
    f.ring(x + 0.56 * nw, y + 0.425 * nh, 34, fill=ORANGE, w=7)
    tx = x + nw + 36
    f.badge(tx + 26, 126, 1)
    f.text(tx + 66, 102, "レーザーの後ろに、\n電源コードと USB ケーブルを\nつなぐ", 30)
    f.badge(tx + 26, 296, 2)
    f.text(tx + 66, 272, "後ろの電源を入れる。\n上のランプが点滅している間は\n準備中（時間がかかる）", 30)
    f.badge(tx + 26, 466, 3)
    f.text(tx + 66, 442, "水準器をレーザーの上に\nのせて、水平にする", 30)
    gx, gy, gw, gh, _ = f.photo(SRC / "level.png", tx + 66, 560, h=230)
    f.label(tx + 66 + gw + 10, gy + 10, "水準器\n（泡が真ん中）", 24, bg=GRAY)
    f.save("rn2_laser")


# ============================================================ 回転: 0° から。一周のどこでも緑
def fig_start_rot():
    f = Fig()
    title(f, "回転: 0° から始める。一周のどこでも信号が「緑」")
    cx, cy, r = 360, 470, 250
    f.circle(cx, cy, r, fill=LIGHT, outline=NAVY, w=7)
    for ang, s in ((0, "0°"), (90, "90°"), (180, "180°"), (270, "270°")):
        a = math.radians(ang - 90)
        f.line([(cx + (r - 18) * math.cos(a), cy + (r - 18) * math.sin(a)), (cx + (r + 18) * math.cos(a), cy + (r + 18) * math.sin(a))], w=6)
        f.text(cx + (r + 58) * math.cos(a), cy + (r + 46) * math.sin(a), s, 30, anchor="mm")
    pts = [(cx + 170 * math.cos(math.radians(t - 90)), cy + 170 * math.sin(math.radians(t - 90))) for t in range(25, 331, 5)]
    f.line(pts, fill=ORANGE, w=9)
    f.arrow(pts[-2][0], pts[-2][1], pts[-1][0] - 6, pts[-1][1] - 16, fill=ORANGE, w=9, head=30, outline=False)
    f.text(cx, cy, "1周する", 34, anchor="mm")
    f.circle(cx, cy - r, 30, fill=ORANGE, outline=NAVY, w=4)
    f.text(cx, cy - r, "XR", 24, WHITE, anchor="mm")
    tx = 730
    f.text(tx, 110, "CARTO の「信号の強さ」の棒", 34)
    yy = 170
    for col, a in (((30, 140, 60), "緑 ＝ 良い。このまま測れる"), ((235, 160, 0), "黄 ＝ 弱い。精度が下がる"), ((215, 35, 45), "赤 ＝ 光線が遮られた。測れない")):
        f.box(tx, yy, tx + 630, yy + 76, fill=col, outline=None, r=10)
        f.text(tx + 24, yy + 20, a, 32, WHITE)
        yy += 96
    f.text(tx, 480, "黄・赤になる角度があったら、\nその角度で止めて、\nレーザーの向きと高さを直す", 32)
    f.box(tx, 650, tx + 630, 800, fill=LIGHT, outline=None, r=12)
    f.text(tx + 20, 668, "ジョグ（0.5°／0.1°）は、\nリファレンスを取ってから使えます", 30)
    f.save("rn2_start_rot")


# ============================================================ 回転: 名前とリファレンス
def fig_names_rot():
    f = Fig()
    title(f, "名前は、アプリが入れます（人は打ちません）")
    f.box(60, 110, W - 60, 300, fill=WHITE, outline=NAVY, w=5, r=14)
    f.text(90, 126, "CARTO のテスト名・RTA 名（回転）", 28, GRAY, bold=False)
    f.text(90, 176, "型式 _ 機番 _ ホイール", 44)
    f.text(90, 240, "フルクロのときは  型式 _ 機番 _ フルクロ _ ホイール   （ウォーム・再現性も同じ形）", 26, bold=False)
    f.text(60, 340, "リファレンス（基準取り）は、測る前に必ず取る", 38)
    f.badge(100, 430, 1)
    f.text(144, 408, "XR20-W をつないだ直後（まだ取っていないとき）", 34)
    f.badge(100, 520, 2)
    f.text(144, 498, "測りはじめる前の、状態の確かめのとき", 34)
    f.box(60, 610, W - 60, 800, fill=LIGHT, outline=None, r=14)
    f.text(90, 632, "温度は CARTO の記録に残りません", 36, RED)
    f.arrow(100, 730, 150, 730, fill=NAVY, w=6, head=18, outline=False)
    f.text(170, 708, "アプリの「機番・名前・温度」に入れた値が使われます", 34)
    f.save("rn2_names_rot")


if __name__ == "__main__":
    fig_start_rot()
    fig_names_rot()
    fig_layout(False)
    fig_layout(True)
    fig_shutter(False)
    fig_shutter(True)
    fig_knobs()
    fig_interf(False)
    fig_interf(True)
    fig_face(False)
    fig_face(True)
    fig_flip(False)
    fig_flip(True)
    fig_signal()
    fig_mount()
