# -*- coding: utf-8 -*-
"""最近の作業（2026-12-12 操作性の案 10。Qt なし）。

同じ型式の2台目・3台目でも、型式・測るもの・種類・号機を初めから選び直していた。保存まで済んだ作業を5件まで覚え、
入口に並べる。押すと、その設定を全部入れる（機械がそのままかは、画面で1回だけ聞く）。
置き場所: アプリの場所の「最近の作業.json」。書けなければ何もしない。測定データ・機械には触らない。
"""
import datetime
import json
import sys
from pathlib import Path

FILE = "最近の作業.json"
KEEP = 5
KEYS = ("model", "mode", "kind", "tilt", "unit", "date")


def _path(base=None):
    if base is not None:
        return Path(base) / FILE
    if "unittest" in sys.modules:
        raise OSError("試験中は書かない")
    from .settings import app_dir
    return Path(app_dir()) / FILE


def load(base=None):
    try:
        data = json.loads(_path(base).read_text(encoding="utf-8"))
        return [r for r in data if isinstance(r, dict) and r.get("model")][:KEEP]
    except Exception:
        return []


def same(a, b):
    return all(str(a.get(k) or "") == str(b.get(k) or "") for k in ("model", "mode", "kind", "unit"))


def add(rec, base=None, now=None):
    """保存まで済んだ作業を先頭に入れる（同じ設定は日付だけ更新して先頭へ）。書けたら新しい一覧、書けなければ None。"""
    if not str((rec or {}).get("model") or "").strip():
        return None
    r = {k: rec.get(k) for k in KEYS if k != "date"}
    r["model"] = str(r["model"]).strip()
    r["date"] = (now or datetime.datetime.now()).strftime("%Y-%m-%d %H:%M")
    try:
        rows = [x for x in load(base) if not same(x, r)]
        rows.insert(0, r)
        rows = rows[:KEEP]
        p = _path(base)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        return rows
    except Exception:
        return None


def label(rec):
    """ボタンの文字: 「TWA-200　傾斜分割　モーター　23号機」。"""
    from . import kind_runtime as KR
    bits = [str(rec.get("model") or ""), str(rec.get("mode") or ""), KR.label(rec.get("kind") or "")]
    u = str(rec.get("unit") or "").strip()
    if u:
        bits.append(f"{u}号機")
    return "　".join(b for b in bits if b)
