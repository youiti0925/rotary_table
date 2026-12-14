# -*- coding: utf-8 -*-
"""駆動装置（モーターと制御装置のセット）の測定プログラムの選び（Qt なし。2026-12-14 ゆうさん）。
駆動装置の制御装置には測定プログラムが初めから入っている。エリアが3つあり、エリアごとにプログラムが違う:
中間分割1・中間分割2・中間分割縦。エリアを選び、そのエリアのプログラムを番号で選ぶ。
番号と中身（測定条件）は、あとからゆうさんが教える → 今は空の表を画面で編集して入れる（マスタ/駆動装置プログラム.csv）。"""
from __future__ import annotations

import csv
from pathlib import Path

AREAS = ("中間分割1", "中間分割2", "中間分割縦")
HEADER = ("エリア", "プログラム番号", "測定条件（中身）")
FILE = "駆動装置プログラム.csv"


def path(settings=None, app_dir=None):
    p = str((settings or {}).get("drive_programs_csv") or "").strip()
    if p:
        return Path(p)
    if app_dir is None:
        from .settings import app_dir as _ad
        app_dir = _ad()
    return Path(app_dir) / "マスタ" / FILE


def load(csv_path):
    """[{"area","number","cond"}]。ファイルが無い・読めないときは空。"""
    p = Path(csv_path)
    if not p.exists():
        return []
    text = None
    raw = p.read_bytes()
    for enc in ("utf-8-sig", "cp932"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    out = []
    for i, row in enumerate(csv.reader((text or "").splitlines())):
        if len(row) < 2 or (i == 0 and row[0].strip() == HEADER[0]):
            continue
        area, num = row[0].strip(), row[1].strip().lstrip("Oo")
        if area and num.isdigit():
            out.append({"area": area, "number": int(num), "cond": row[2].strip() if len(row) > 2 else ""})
    return out


def save(csv_path, rows):
    p = Path(csv_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        for r in rows:
            w.writerow([r["area"], r["number"], r.get("cond", "")])


def programs_for(rows, area):
    return sorted((r for r in rows if r["area"] == area), key=lambda r: r["number"])


def clean(rows):
    """画面で編集した行を整える（エリアが3つのどれか・番号が数字の行だけ。同じエリア・番号は後ろを採る）。"""
    seen, out = {}, []
    for r in rows:
        area = str(r.get("area", "")).strip()
        num = str(r.get("number", "")).strip().lstrip("Oo")
        if area in AREAS and num.isdigit() and 1 <= int(num) <= 9999:
            seen[(area, int(num))] = str(r.get("cond", "")).strip()
    for (a, n), c in sorted(seen.items(), key=lambda kv: (AREAS.index(kv[0][0]), kv[0][1])):
        out.append({"area": a, "number": n, "cond": c})
    return out
