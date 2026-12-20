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


def load(csv_path, builtin=False):
    """[{"area","number","cond"}]。ファイルが無い・読めないときは空。
    builtin=True: 写真の表から読み起こした初めからの行（drive_program_tables）も足す。ファイルにある（エリア・番号）が先（直した分を消さない）。"""
    rows = _load_file(csv_path)
    if not builtin:
        return rows
    from . import drive_program_tables as T
    have = {(r["area"], r["number"]) for r in rows}
    return rows + [r for r in T.seed_rows() if (r["area"], r["number"]) not in have]


def _load_file(csv_path):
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


# ------------------------------------------------------------------ 編集画面から出し入れする（2026-12-15 設計 §5-2。見出しは変えない）
HISTORY_FILE = "駆動装置プログラム_履歴.csv"
HISTORY_HEAD = ("日時", "人", "PC", "エリア", "プログラム番号", "前", "後")


def history_path(settings=None, app_dir=None):
    return path(settings, app_dir).with_name(HISTORY_FILE)


def check(rows):
    """整える前の行の問題を理由つきで返す（今の clean は黙って落とす。画面ではこれを見せる）。返り値: (残る行, [落とす行の理由])。"""
    problems, seen, keep = [], {}, []
    for i, r in enumerate(rows, 1):
        area = str(r.get("area", "")).strip()
        num = str(r.get("number", "")).strip().lstrip("Oo")
        cond = str(r.get("cond", "")).strip()
        if not area and not num and not cond:
            continue                                     # 空の行は無視（理由も出さない）
        if area not in AREAS:
            problems.append("%d行目: エリア「%s」は %s のどれかにしてください" % (i, area, "／".join(AREAS)))
        elif not num.isdigit() or not 1 <= int(num) <= 9999:
            problems.append("%d行目: 番号「%s」は 1〜9999 の数字にしてください" % (i, r.get("number", "")))
        else:
            key = (area, int(num))
            if key in seen:
                problems.append("%d行目: %s の %d は %d行目と同じです（後ろの行を使います）" % (i, area, int(num), seen[key]))
            seen[key] = i
            keep.append({"area": area, "number": int(num), "cond": cond})
    return clean(keep), problems


def parse_paste(text):
    """Excel からの貼り付け（タブ区切り）・CSV（カンマ区切り）→ 行のリスト。見出しの行は飛ばす。"""
    rows = []
    for ln in str(text or "").splitlines():
        if not ln.strip():
            continue
        cells = ln.split("\t") if "\t" in ln else next(csv.reader([ln]))
        cells = [c.strip() for c in cells] + ["", "", ""]
        if cells[0] == HEADER[0]:
            continue
        rows.append({"area": cells[0], "number": cells[1], "cond": cells[2]})
    return rows


def diff(old, new):
    """(足す, 変わる, 消える) の行数と中身。old・new は clean 済みの行。"""
    o = {(r["area"], r["number"]): r["cond"] for r in old}
    n = {(r["area"], r["number"]): r["cond"] for r in new}
    added = [k for k in n if k not in o]
    changed = [k for k in n if k in o and o[k] != n[k]]
    removed = [k for k in o if k not in n]
    return added, changed, removed


def append_history(hist_path, old, new, who, pc, now):
    """変えた行だけ、足すだけの履歴に残す（前と後の測定条件）。"""
    added, changed, removed = diff(old, new)
    if not (added or changed or removed):
        return 0
    o = {(r["area"], r["number"]): r["cond"] for r in old}
    n = {(r["area"], r["number"]): r["cond"] for r in new}
    p = Path(hist_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fresh = not p.exists()
    with open(p, "a", encoding="utf-8-sig" if fresh else "utf-8", newline="") as f:
        w = csv.writer(f)
        if fresh:
            w.writerow(HISTORY_HEAD)
        for k in added + changed + removed:
            w.writerow([now, who, pc, k[0], k[1], o.get(k, ""), n.get(k, "")])
    return len(added) + len(changed) + len(removed)
