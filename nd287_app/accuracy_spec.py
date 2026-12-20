# -*- coding: utf-8 -*-
"""型式ごとの精度規格（品質規格のPDFの「精度規格」の表から作る。2026-12-20 ゆうさん「途中データからでも精度規格を入れるところまで」）。Qt なし。

置き場所: マスタ/精度規格.csv（無ければ今までどおり統一規格: 単一5秒は参考・隣接10秒）。
列: 型式, 測り方（回転／傾斜／空=どちらも）, 項目, 許容値, 出典, 要確認
  項目: 割出精度 / 傾斜角精度 / 再現精度 / 隣接誤差（単位は秒）
  要確認: 空でなければ「仮の値」。判定には使わず、画面と検査アプリに参考として出すだけ（作った値で合否を決めない）。
型式は全角・空白・ハイフンを詰めて同じ物だけ当てる（似た型式・カンマの前だけ同じ型式には当てない）。

結果の行との対応（品質規格の項目 → このアプリの値）:
  割出精度（回転）・傾斜角精度（傾斜） → ホイールの精度PP（CW・CCW の大きい方）
  再現精度 → 再現性 総合
  隣接誤差 → 隣接誤差の規格を型式の値に替える（ホイール・ウォーム全部）
  バックラッシ → 今は使わない（今の判定は合否判定.csv。品質規格の値とどう合わせるかを決めてから）
  2026-12-20 ゆうさん「その当て方でいい」で決まり。変える・増やす時はゆうさんに聞く。
"""
import csv
from pathlib import Path

from .product_search import norm_model

FILE_NAME = "精度規格.csv"
ITEMS = ("割出精度", "傾斜角精度", "再現精度", "隣接誤差")


def default_path():
    from .settings import app_dir
    return app_dir() / "マスタ" / FILE_NAME


def _num(v):
    try:
        return float(str(v).strip().rstrip('"″秒').strip())
    except (TypeError, ValueError):
        return None


def load(path=None):
    """CSV を読む。{正規化した型式: [行 dict, …]}。無い・読めない時は {}。"""
    p = Path(path) if path else default_path()
    out = {}
    try:
        with open(p, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                model = norm_model(r.get("型式"))
                item = str(r.get("項目") or "").strip()
                limit = _num(r.get("許容値"))
                if not model or item not in ITEMS or limit is None:
                    continue
                out.setdefault(model, []).append(dict(
                    mode=str(r.get("測り方") or "").strip(), item=item, limit=limit,
                    source=str(r.get("出典") or "").strip(), check=bool(str(r.get("要確認") or "").strip())))
    except (OSError, csv.Error, UnicodeDecodeError):
        return {}
    return out


def lookup(table, model, tilt):
    """その型式・測り方の規格 {項目: 行}。同じ項目が2つあれば測り方が合う方を使う。無ければ {}。"""
    rows = (table or {}).get(norm_model(model)) or []
    want = "傾斜" if tilt else "回転"
    out = {}
    for r in rows:
        if r["mode"] and r["mode"] != want:
            continue
        if r["item"] in out and not r["mode"]:
            continue                                 # 測り方つきの行を優先
        out[r["item"]] = r
    return out


def adjacent_limit(spec, default):
    """隣接誤差の規格。型式の確定した値があればそれ、無ければ統一規格。"""
    r = (spec or {}).get("隣接誤差")
    return r["limit"] if r and not r["check"] else default


def _judge_row(label, value, r):
    lim = r["limit"]
    if r["check"]:
        return (f"精度規格 {label}（型式の値・要確認 {lim:g}\"）", f'参考 {value:.1f}"')
    return (f"精度規格 {label}（型式の規格 {lim:g}\"）", f'{"OK" if value <= lim else "NG"} {value:.1f}"')


def spec_rows(spec, *, tilt, summary=None, rsum=None):
    """型式の規格で見た結果の行（(項目, 値) の列）。「NG …」の行は判定NGになる（firestore_sync.ng_items）。"""
    if not spec:
        return []
    rows = []
    s = summary or {}
    pp_item = "傾斜角精度" if tilt else "割出精度"
    wheel = [s[k]["pp"] for k in ("wheel_cw", "wheel_ccw") if k in s]
    if pp_item in spec and wheel:
        rows.append(_judge_row(pp_item, max(wheel), spec[pp_item]))
    if "再現精度" in spec and rsum and rsum.get("overall") is not None:
        rows.append(_judge_row("再現精度", float(rsum["overall"]), spec["再現精度"]))
    if rows:
        src = {r["source"] for r in spec.values() if r["source"]}
        if src:
            rows.append(("精度規格 出典", "、".join(sorted(src))))
    return rows
