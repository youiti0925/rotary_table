# -*- coding: utf-8 -*-
"""駆動装置で測った同じ機番との「バックラッシ MIN の差」を出す（2026-12-24 ゆうさん。Qt なし）。

ゆうさん: RBS-250 のモーター付きは、特別な駆動装置で測った物と今回測った物の「バックラッシのミニマム」の差が10秒以内、という規格がある。
- 「バックラッシのミニマム」＝画面の「総合バックラッシ MIN」（composite_backlash_minmax の最小。規格 MINB5/MAXB15 と同じ物）。
- 駆動装置の測定＝同じ機番に末尾 K（駆動装置・セミクロ。KG・KR 等も可。傾斜 KT…は回転の比べには使わない）を付けて保存した検査表(.BS)。
- どの型式に付けるかは `マスタ/駆動装置比較.csv`（型式,差の上限(秒)）。コードにも RBS-250=10 を入れてあり、CSV は足す・変えるだけ。
- 比べる測定が見つからない時は、合格にせず「比べる測定が無い」と出す。
"""
import csv
import io
import re
import time
from pathlib import Path

from .analysis import composite_backlash_minmax

FILE_NAME = "駆動装置比較.csv"
DEFAULT_LIMITS = {"RBS-250": 10.0}
# 機番の数字 ＋ K（駆動装置）＋ 回転の記号だけ（G=クランプ、R=回転単品、RY=回転完組…）＋日付・NG
_DRIVE_STEM = re.compile(r"^(?P<num>\d+)K(?:G)?(?:R|RY|C)?(?:_\d{8})?(?:-X\d+)?$", re.I)


def default_path():
    from .settings import app_dir
    return app_dir() / "マスタ" / FILE_NAME


def _key(model):
    return str(model or "").strip().upper()


def load_limits(path=None):
    """{型式(大文字): 差の上限[秒]}。コードの既定に、CSV（あれば）を重ねる。読めない行は黙って飛ばさず無視（既定は残る）。"""
    out = {_key(k): float(v) for k, v in DEFAULT_LIMITS.items()}
    p = Path(path) if path else default_path()
    try:
        raw = p.read_bytes()
    except OSError:
        return out
    text = None
    for enc in ("utf-8-sig", "cp932"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        return out
    for row in list(csv.reader(io.StringIO(text)))[1:]:
        if len(row) < 2 or not row[0].strip():
            continue
        try:
            v = float(str(row[1]).strip().rstrip('"″秒'))
        except ValueError:
            continue
        out[_key(row[0])] = v
    return out


def serial_digits(machine):
    """機番の数字の部分（"261398" "261398I" "261398K_20261224" → "261398"）。無ければ ""。"""
    m = re.match(r"\s*(\d+)", str(machine or ""))
    return m.group(1) if m else ""


def is_drive_name(machine):
    """入れた機番がもう駆動装置の末尾 K 付きなら True（それ自身が駆動装置の測定なので比べない）。"""
    return bool(_DRIVE_STEM.match(str(machine or "").strip())) and "K" in str(machine).upper()


def find_drive_files(bs_dir, machine):
    """同じ機番の駆動装置の検査表(.BS)。新しい順。フォルダが無い・読めなければ []。"""
    num = serial_digits(machine)
    if not num:
        return []
    try:
        found = []
        for p in Path(bs_dir).iterdir():
            if p.suffix.upper() != ".BS":
                continue
            m = _DRIVE_STEM.match(p.stem)
            if m and m.group("num") == num:
                found.append(p)
        return sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return []


def backlash_min_of_file(path):
    """検査表(.BS)の総合バックラッシ MIN[秒]。計算できなければ None。"""
    from .bs_format import doc_to_data, load_bs
    mm = composite_backlash_minmax(doc_to_data(load_bs(path)))
    return None if mm is None else float(mm[0])


def compare(model, machine, cur_min, bs_dir, *, limits=None, loader=backlash_min_of_file):
    """結果の dict: status は
      "na"   この型式は比べる決まりが無い（何も出さない）
      "none" 比べる測定が無い（合格にしない）
      "ok" / "ng"  差が上限以内 / 超え
      "error" 読めなかった
    """
    limits = load_limits() if limits is None else limits
    limit = limits.get(_key(model))
    if limit is None or is_drive_name(machine) or cur_min is None:
        return dict(status="na")
    files = find_drive_files(bs_dir, machine) if bs_dir else []
    if not files:
        return dict(status="none", limit=limit, text="比べる測定が無い（同じ機番の駆動装置 K の検査表が見つかりません）")
    last_err = ""
    for f in files:
        try:
            dmin = loader(f)
        except Exception as e:                       # 壊れた1本で止めず、次に新しい物を見る
            last_err = f"{f.name}: {e}"
            continue
        if dmin is None:
            last_err = f"{f.name}: バックラッシが計算できません"
            continue
        diff = abs(float(cur_min) - dmin)
        ok = diff <= limit + 1e-9
        return dict(status="ok" if ok else "ng", limit=limit, diff=diff, drive_min=dmin, cur_min=float(cur_min),
                    file=str(f), text=(f'今回 {cur_min:.1f}"／駆動装置 {dmin:.1f}"（{f.name}）　差 {diff:.1f}"　規格 ≦{limit:g}"　'
                                       f'{"OK" if ok else "NG"}'))
    return dict(status="error", limit=limit, text=f"比べる測定を読めません（{last_err}）")


_cache = {}


def cached_compare(model, machine, cur_min, bs_dir, *, ttl=60.0, **kw):
    """画面の表の更新ごとに共有フォルダを読まないよう、60秒だけ覚える（今回の値が変われば読み直す）。"""
    k = (_key(model), str(machine).strip(), None if cur_min is None else round(float(cur_min), 3), str(bs_dir))
    now = time.time()
    hit = _cache.get(k)
    if hit and now - hit[0] < ttl:
        return hit[1]
    res = compare(model, machine, cur_min, bs_dir, **kw)
    _cache[k] = (now, res)
    return res


def row(res):
    """画面の表の1行 (名前, 文)。出さない時は None。"""
    if not res or res.get("status") == "na":
        return None
    return ("駆動装置との差 MIN", res["text"])
