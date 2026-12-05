# -*- coding: utf-8 -*-
"""型式の標準（伝票番号の無い在庫品など。2026-12-05 利用者）。Qt なし。

在庫品は型式ごとにパラメータとモーターが揃うことが多い（変わってもモーター）。そこで、型式で探す一覧から
最初の1回に選んだものを「この型式の標準」として覚え、次からは型式を入れるだけで同じものを入れる。
モーターが違う機械は、今の仮モーターの判定（つないだ軸の 2020 が製品と違う）でそのまま扱う（ここでは何もしない）。

置き場所: マスタ/型式の標準.csv（PCごと。インストールは無いファイルだけ入れるので消えない）。
列: 型式, 出どころ（製品データ／特注パラ／登録(DB)）, 傾斜のファイル, 回転のファイル, もとの伝票, 特注の場所, 特注のシート, 登録の番号, 登録日, メモ
"""
import csv
import datetime as _dt
import os
from pathlib import Path

from . import product_search as PS

FILE_NAME = "型式の標準.csv"
COLS = ("型式", "出どころ", "傾斜のファイル", "回転のファイル", "もとの伝票", "特注の場所", "特注のシート", "登録の番号",
        "登録日", "メモ")


def default_path():
    from .settings import app_dir
    return app_dir() / "マスタ" / FILE_NAME


def looks_like_model(text) -> bool:
    """伝票番号の欄に入った文字が型式か（英字が1つでもあれば型式。数字だけなら伝票番号）。"""
    t = PS.norm_model(text)
    return any(c.isalpha() for c in t)


def load(path=None) -> list:
    p = Path(path or default_path())
    if not p.is_file():
        return []
    try:
        with open(p, newline="", encoding="utf-8-sig") as f:
            return [dict(r) for r in csv.DictReader(f) if (r.get("型式") or "").strip()]
    except (OSError, UnicodeError, csv.Error):
        return []


def save(rows, path=None):
    p = Path(path or default_path())
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = str(p) + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(COLS), extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in COLS})
    os.replace(tmp, p)


def lookup(model, path=None):
    """型式の標準（そのまま同じ → カンマの前が同じ、の順）。無ければ None。"""
    best = None
    for r in load(path):
        lv = PS.match_level(model, r.get("型式"))
        if lv is None or lv > 1:
            continue
        if best is None or lv < best[0]:
            best = (lv, r)
    return best[1] if best else None


def record_of(group, model="", today=None) -> dict:
    """一覧の1行（product_search の形）→ 標準の1行。"""
    item = group.get("item") or {}
    files = group.get("files") or {}
    src = group.get("source") or "製品データ"
    return {"型式": (model or group.get("model") or "").strip(), "出どころ": src,
            "傾斜のファイル": files.get("傾斜", ""), "回転のファイル": files.get("回転", ""),
            "もとの伝票": group.get("seiban", ""),
            "特注の場所": item.get("path", "") if src == "特注パラ" else "",
            "特注のシート": item.get("sheet_name", "") if src == "特注パラ" else "",
            "登録の番号": str(item.get("db_id", "")) if src == "登録(DB)" else "",
            "登録日": (today or _dt.date.today()).isoformat(), "メモ": ""}


def register(group, model="", path=None, today=None) -> dict:
    """この型式の標準にする（同じ型式の前の標準は置き換える）。戻り値は登録した行。"""
    rec = record_of(group, model, today)
    key = PS.norm_model(rec["型式"])
    rows = [r for r in load(path) if PS.norm_model(r.get("型式")) != key]
    rows.append(rec)
    save(rows, path)
    return rec


def remove(model, path=None) -> bool:
    key = PS.norm_model(model)
    rows = load(path)
    kept = [r for r in rows if PS.norm_model(r.get("型式")) != key]
    if len(kept) == len(rows):
        return False
    save(kept, path)
    return True


def label(rec) -> str:
    """画面に出す1行: 「TWA-160 の標準（2026-12-05 に登録・もとの伝票 50012345）」。"""
    bits = [f"{rec.get('登録日')} に登録" if rec.get("登録日") else ""]
    if rec.get("もとの伝票"):
        bits.append(f"もとの伝票 {rec['もとの伝票']}")
    elif rec.get("出どころ") and rec.get("出どころ") != "製品データ":
        bits.append(rec["出どころ"])
    inner = "・".join(b for b in bits if b)
    return f"{rec.get('型式')} の標準" + (f"（{inner}）" if inner else "")
