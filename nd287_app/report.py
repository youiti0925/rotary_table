# -*- coding: utf-8 -*-
"""過去データの集計（横断比較・分析用）

保存済みCSVを走査して、1ファイル＝1レコードの指標一覧にまとめる。
分析画面の横断比較テーブル／グラフ／CSV・Excel出力の共通データ源になる。
"""

import csv
import os
import re
from pathlib import Path

from .analysis import repeatability_summary, summarize
from .export import MODE_KEY, load_measurement
from .sequence import SERIES_LABELS

# 横断比較テーブルの先頭（文字列）列
BASE_COLUMNS = ["日付", "型式", "機番", "名前", "モード", "測定温度", "判定"]

# 数値指標の標準的な並び順（存在するものだけ後で抽出する）
METRIC_SUFFIXES = ("精度PP", "単一誤差", "隣接誤差", "傾き")


def _canonical_metrics():
    order = []
    for label in SERIES_LABELS.values():
        for suffix in METRIC_SUFFIXES:
            order.append(f"{label} {suffix}")
    for label in ("ホイール", "ウォーム"):
        order.append(f"{label}BL MIN")
        order.append(f"{label}BL MAX")
    order += ["任意誤差 CW", "任意誤差 CCW"]   # 傾斜分割（精度=H+W）
    order += ["再現性CW", "再現性CCW", "再現性総合"]
    return order


CANONICAL_METRICS = _canonical_metrics()


def _to_float(value):
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def scan_judgement(path):
    """保存CSVの結果サマリから総合判定（NGが1つでもあればNG）を拾う"""
    try:
        text = Path(path).read_text(encoding="cp932", errors="ignore")
    except Exception:
        return ""
    if "NG（" in text or "NG(" in text:
        return "NG"
    if "OK（" in text or "OK(" in text:
        return "OK"
    return ""


def metrics_from_measurement(kind, payload, meta):
    """読み込み済みの測定（kind/payload/meta）から指標 {名前: 数値[秒]} を作る。

    既に load_measurement したデータから計算したいとき（過去データ一覧など）用。
    """
    metrics = {}
    if kind == "repeat":
        points, data = payload
        rsum = repeatability_summary(points, data)
        for key, name in (("cw", "再現性CW"), ("ccw", "再現性CCW"),
                          ("overall", "再現性総合")):
            if rsum.get(key) is not None:
                metrics[name] = float(rsum[key])
        return metrics
    blcorr = _to_float((meta or {}).get("バックラッシ補正[秒]")) or 0.0
    summary, _ = summarize(payload, blcorr)
    for key, label in SERIES_LABELS.items():
        if key in summary:
            s = summary[key]
            metrics[f"{label} 精度PP"] = float(s["pp"])
            metrics[f"{label} 単一誤差"] = float(s["single"])
            metrics[f"{label} 隣接誤差"] = float(s["adjacent"])
            metrics[f"{label} 傾き"] = float(s["slope"])
    for grp, label in (("wheel", "ホイール"), ("worm", "ウォーム")):
        bkey = f"{grp}_backlash"
        if bkey in summary:
            metrics[f"{label}BL MIN"] = float(summary[bkey]["min"])
            metrics[f"{label}BL MAX"] = float(summary[bkey]["max"])
    return metrics


def measurement_record(path):
    """1つの保存CSVを読み、横断比較用のレコード(dict)にする。

    metrics は {指標名: 数値[秒]} 。型式・機番などは文字列。読めない値は欠落。
    """
    meta, kind, payload = load_measurement(str(path))
    return {
        "パス": str(path),
        "ファイル": Path(path).name,
        "日付": meta.get("日付", ""),
        "型式": meta.get("型式", ""),
        "機番": meta.get("機番", Path(path).stem),
        "名前": meta.get("名前", ""),
        "モード": meta.get(MODE_KEY, ""),
        "測定温度": _to_float(meta.get("測定温度[°C]")),
        "判定": scan_judgement(path),
        "metrics": metrics_from_measurement(kind, payload, meta),
    }


def scan_measurements(root, recent=None, model=None):
    """保存先ルート以下のCSVを新しい順に走査してレコード列を返す。

    recent: 最大件数（Noneで全件）。model 指定時はその型式に一致するものだけ。
    再現側ファイル(_再現.csv)は分割の付随ファイルなので除外する。
    """
    root = Path(root)
    files = []
    try:
        for p in root.rglob("*.csv"):
            if p.name.endswith("_再現.csv"):
                continue
            files.append(p)
    except Exception:
        files = []
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    records = []
    for p in files:
        try:
            rec = measurement_record(p)
        except Exception:
            continue
        if model and rec["型式"] != model:
            continue
        records.append(rec)
        if recent and len(records) >= recent:
            break
    return records


def distinct_models(records):
    """レコード列から型式の一覧（出現順）"""
    seen = []
    for r in records:
        m = r.get("型式") or ""
        if m and m not in seen:
            seen.append(m)
    return seen


def available_metrics(records):
    """レコード列に実際に現れる指標名を標準順で返す（グラフ・列選択用）"""
    present = set()
    for r in records:
        present.update(r["metrics"].keys())
    ordered = [m for m in CANONICAL_METRICS if m in present]
    extras = [m for m in present if m not in CANONICAL_METRICS]
    return ordered + sorted(extras)


def _fmt_temp(value):
    return "" if value is None else f"{value:g}"


def build_comparison_table(records, metric_columns=None):
    """レコード列 → (ヘッダ, 行リスト)。数値は小数2桁の文字列にする。"""
    if metric_columns is None:
        metric_columns = available_metrics(records)
    headers = BASE_COLUMNS + list(metric_columns)
    rows = []
    for r in records:
        row = [
            r.get("日付", ""), r.get("型式", ""), r.get("機番", ""),
            r.get("名前", ""), r.get("モード", ""),
            _fmt_temp(r.get("測定温度")), r.get("判定", ""),
        ]
        for name in metric_columns:
            v = r["metrics"].get(name)
            row.append("" if v is None else f"{v:.2f}")
        rows.append(row)
    return headers, rows


XAXIS_FIELDS = ("機番", "日付", "型式")
AGG_FUNCS = {
    "mean": lambda xs: sum(xs) / len(xs),
    "max": max,
    "min": min,
}


def aggregate_series(records, metric, x_field="機番", agg="none"):
    """横断比較グラフ用の (ラベル列, 値列) を作る。

    metric : 対象の指標名（available_metrics の値）
    x_field: 横軸にする項目（"機番" / "日付" / "型式"）
    agg    : 集計方法。
             "none" … 各測定を1点ずつ（x_field で昇順）。推移・個別比較向き。
             "mean"/"max"/"min" … x_field でまとめて集計（1カテゴリ1点）。
    指標値が無い測定は除外する。
    """
    pairs = []
    for r in records:
        v = r["metrics"].get(metric)
        if v is None:
            continue
        pairs.append((str(r.get(x_field, "") or ""), float(v)))
    if not pairs:
        return [], []
    if agg == "none":
        pairs.sort(key=lambda kv: kv[0])
        return [k for k, _ in pairs], [v for _, v in pairs]
    groups = {}
    for k, v in pairs:
        groups.setdefault(k, []).append(v)
    func = AGG_FUNCS[agg]
    labels = sorted(groups)
    return labels, [float(func(groups[k])) for k in labels]


def deviation_table(series_devs):
    """{key:(targets, devs)} を 指令角度×各系列偏差 の表にする。

    1件詳細のExcel/CSV・ネイティブグラフ用。
    返り値: (headers, rows, val_cols)。val_cols は系列偏差列の0始まり番号。
    """
    keys = [k for k in SERIES_LABELS if series_devs.get(k) and len(series_devs[k][0])]
    angles = sorted({round(float(t), 4) for k in keys for t in series_devs[k][0]})
    maps = {
        k: {round(float(t), 4): dv for t, dv in zip(series_devs[k][0], series_devs[k][1])}
        for k in keys
    }
    headers = ["指令角度[°]"] + [SERIES_LABELS[k] for k in keys]
    rows = []
    for a in angles:
        row = [f"{a:g}"]
        for k in keys:
            v = maps[k].get(a)
            row.append("" if v is None else f"{v:.2f}")
        rows.append(row)
    val_cols = list(range(1, len(keys) + 1))
    return headers, rows, val_cols


def _head_lines(path, n):
    """ファイルの先頭 n 行だけ読む（cp932）。データ行を読まない＝高速。"""
    out = []
    with open(path, encoding="cp932", errors="ignore") as f:
        for i, line in enumerate(f):
            if i >= n:
                break
            out.append(line.rstrip("\r\n"))
    return out


def _csv_floats(line, count=None):
    vals = [(_to_float(tok.strip()) if tok.strip() else None)
            for tok in (line or "").split(",")]
    return vals[:count] if count else vals


def _deg(v):
    """DDMMSS パックの整数 → 度の文字（例 300000→30）。読めなければ None。"""
    try:
        from .bs_format import unpack_dms
        return unpack_dms(int(round(float(v))))
    except Exception:       # noqa: BLE001
        return None


def _g(v):
    return "" if v is None else f"{v:g}"


def serial_tail(stem):
    """機番（ファイル名の幹）から、先頭の数字の後ろの文字（末尾）を取り出す。表の意味づけはしない（文字そのまま）。"""
    m = re.match(r"^\d*(.*)$", str(stem or ""))
    return (m.group(1) if m else "").strip()


def _cond_text(parts):
    return " ／ ".join(p for p in parts if p)


def record_from_bs(path):
    """.BS（回転分割）の**ヘッダだけ**読んでレコードを作る（データ行は読まない＝高速）。

    精度=精度2(acc2)・傾き・総合バックラッシ（規格MIN/MAX欄＝旧アプリが書いた総合値）を
    そのまま使う（再計算しない）。
    """
    lines = _head_lines(path, 13)
    if len(lines) < 13:
        raise ValueError("not a .BS header")
    model = lines[0].strip()
    meta = (lines[1] or "").split(",")
    points = _csv_floats(lines[4], 4)
    slopes = _csv_floats(lines[5], 4)
    acc2 = _csv_floats(lines[7], 4)
    line13 = _csv_floats(lines[12])
    spec_min = line13[4] if len(line13) > 5 else None
    spec_max = line13[5] if len(line13) > 5 else None
    metrics = {}
    # HR=ホイールCW, HL=ホイールCCW, WR=ウォームCW, WL=ウォームCCW
    for i, lab in ((0, "ホイール CW"), (3, "ホイール CCW"),
                   (1, "ウォーム CW"), (2, "ウォーム CCW")):
        if i < len(points) and points[i]:  # 測定した系列だけ
            if i < len(acc2) and acc2[i] is not None:
                metrics[f"{lab} 精度PP"] = acc2[i]
            if i < len(slopes) and slopes[i] is not None:
                metrics[f"{lab} 傾き"] = slopes[i]
    if spec_min is not None and spec_max is not None:
        metrics["総合BL MIN"] = spec_min
        metrics["総合BL MAX"] = spec_max
        metrics["総合BL 平均"] = (spec_min + spec_max) / 2.0
        metrics["総合BL 差"] = spec_max - spec_min
    intervals = _csv_floats(lines[2], 4)
    steps = _csv_floats(lines[3], 4)
    parts = []
    for i, lab in ((0, "ホイール"), (1, "ウォーム")):
        if i < len(points) and points[i] and i < len(intervals) and intervals[i]:
            main = _deg(intervals[i])
            n = int(steps[i]) if i < len(steps) and steps[i] else 1
            if main is not None:
                parts.append(f"{lab} 範囲{_g(main * points[i])}° 刻み{_g(main / max(n, 1))}°（{int(points[i] * max(n, 1))}点）")
    return {
        "パス": str(path), "ファイル": Path(path).name,
        "日付": meta[0].strip() if meta else "", "型式": model,
        "機番": Path(path).stem, "末尾": serial_tail(Path(path).stem),
        "条件": _cond_text(parts),
        "名前": meta[1].strip() if len(meta) > 1 else "",
        "モード": "回転分割",
        "測定温度": _to_float(meta[2]) if len(meta) > 2 else None,
        "判定": "", "metrics": metrics,
    }


def record_from_ks(path):
    """.KS（傾斜分割）の**ヘッダだけ**読んでレコードを作る（データ行は読まない）。

    精度(正/逆のH・W)と総合バックラッシ（MAX/MIN行の全範囲値）をそのまま使う。
    """
    lines = _head_lines(path, 14)
    if len(lines) < 14:
        raise ValueError("not a .KS header")
    model = lines[0].strip()
    meta = (lines[1] or "").split(",")
    acc_cw = _csv_floats(lines[5])    # 精度H, 精度W, 精度
    acc_ccw = _csv_floats(lines[6])
    max3 = _csv_floats(lines[9])      # 総合バックラッシ MAX（全範囲/範囲1/範囲2）
    min3 = _csv_floats(lines[10])
    metrics = {}

    def put(key, arr, idx):
        if len(arr) > idx and arr[idx] is not None:
            metrics[key] = arr[idx]
    put("ホイール CW 精度PP", acc_cw, 0)
    put("ウォーム CW 精度PP", acc_cw, 1)
    put("任意誤差 CW", acc_cw, 2)          # 精度=H+W（傾斜分割の任意誤差）
    put("ホイール CCW 精度PP", acc_ccw, 0)
    put("ウォーム CCW 精度PP", acc_ccw, 1)
    put("任意誤差 CCW", acc_ccw, 2)
    mn = min3[0] if min3 else None
    mx = max3[0] if max3 else None
    if mn is not None and mx is not None:
        metrics["総合BL MIN"] = mn
        metrics["総合BL MAX"] = mx
        metrics["総合BL 平均"] = (mn + mx) / 2.0
        metrics["総合BL 差"] = mx - mn
    starts = _csv_floats(lines[2])
    ends = _csv_floats(lines[3])
    ivs = _csv_floats(lines[4])
    counts = _csv_floats(lines[13], 2)
    parts = []
    for i, lab in ((0, "ホイール"), (1, "ウォーム")):
        if i < len(starts) and i < len(ends) and i < len(ivs) and ivs[i] and None not in (starts[i], ends[i]):
            a, b, st = _deg(starts[i]), _deg(ends[i]), _deg(ivs[i])
            if None not in (a, b, st):
                n = f"（{int(counts[i])}点）" if i < len(counts) and counts[i] else ""
                parts.append(f"{lab} {_g(a)}〜{_g(b)}° 刻み{_g(st)}°{n}")
    if len(starts) > 2 and len(ends) > 2 and starts[2] is not None and ends[2] is not None:
        a, b = _deg(starts[2]), _deg(ends[2])
        if a is not None and b is not None and (a or b):
            parts.append(f"評価範囲 {_g(a)}〜{_g(b)}°")
    return {
        "パス": str(path), "ファイル": Path(path).name,
        "日付": meta[0].strip() if meta else "", "型式": model,
        "機番": Path(path).stem, "末尾": serial_tail(Path(path).stem),
        "条件": _cond_text(parts),
        "名前": meta[1].strip() if len(meta) > 1 else "",
        "モード": "傾斜分割", "測定温度": None, "判定": "", "metrics": metrics,
    }


def record_from_rs(path):
    """.RS（回転再現性）/ .RSK（傾斜再現性）の**ヘッダだけ**読んでレコードを作る（データ行は読まない）。

    ファイルに入っているのは 箇所数・回数・総合再現性・総合バックラッシ・ブロックごとの範囲だけ。
    指令角度は入っていないので、条件に角度は出さない（推測しない）。
    """
    head = _head_lines(path, 3)
    if len(head) < 3:
        raise ValueError("not a .RS header")
    mc = (head[0] or "").split(",")
    meta = (head[1] or "").split(",")
    nb = (head[2] or "").split(",")
    nblocks = int(float(nb[0]))
    repeats = int(float(nb[1])) if len(nb) > 1 and nb[1].strip() else 0
    lines = _head_lines(path, 4 + nblocks)
    total = _csv_floats(lines[3], 3)
    metrics = {}
    if total and total[0] is not None:
        metrics["再現性総合"] = total[0]
    if len(total) > 2 and total[1] is not None and total[2] is not None:
        metrics["再現 総合BL MIN"] = total[1]
        metrics["再現 総合BL MAX"] = total[2]
    cws, ccws = [], []
    for ln in lines[4:4 + nblocks]:
        f = _csv_floats(ln, 4)
        if len(f) >= 3 and f[1] is not None and f[2] is not None:
            cws.append(f[1])
            ccws.append(f[2])
    if cws:
        metrics["再現性CW"] = max(cws)
        metrics["再現性CCW"] = max(ccws)
    tilt = Path(path).suffix.lower() == ".rsk"
    stem = Path(path).stem
    return {
        "パス": str(path), "ファイル": Path(path).name,
        "日付": meta[0].strip() if meta else "", "型式": (mc[0] if mc else "").strip(),
        "機番": stem, "末尾": serial_tail(stem),
        "条件": f"{nblocks}か所 × {repeats}回（角度はファイルに無し）",
        "名前": meta[1].strip() if len(meta) > 1 else "",
        "モード": "傾斜再現性" if tilt else "回転再現性",
        "測定温度": None, "判定": "", "metrics": metrics,
    }


_EXT_SPLIT = (".bs", ".ks")
_EXT_REPEAT = (".rs", ".rsk")


def _walk_files(folder, recursive, exts):
    """folder 以下を**1回だけ**歩いて、拡張子が exts のファイルを返す（大文字小文字は区別しない）。
    共有サーバーでは歩く回数がそのまま遅さになるので、拡張子ごとに歩き直さない。"""
    out = []
    stack = [str(folder)]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            if recursive:
                                stack.append(e.path)
                        elif e.name.lower().endswith(exts):
                            out.append(Path(e.path))
                    except OSError:
                        pass
        except OSError:
            pass
    return out


_MODE_ORDER = {"回転分割": 0, "傾斜分割": 0, "回転再現性": 1, "傾斜再現性": 1}


def group_by_machine(records):
    """同じ機番の分割と再現が並ぶように並べ替える（機番の中では 分割 → 再現。機番の順は元の新しい順のまま）。"""
    first = {}
    for i, r in enumerate(records):
        first.setdefault(r.get("機番", ""), i)
    return sorted(
        enumerate(records),
        key=lambda ir: (first[ir[1].get("機番", "")], _MODE_ORDER.get(ir[1].get("モード"), 0), ir[0]))


def search_inspection(root, model="", machine="", limit=None, progress=None, include_repeat=False):
    """.BS/.KS（include_repeat=True なら .RS/.RSK も）の検査表フォルダを型式・機番で検索してレコード列を返す（新しい順）。

    型式があるときは**その頭文字フォルダ（例 RWE）だけ**を走査する（全体を歩かない＝
    ネットワーク共有でも軽い）。各ファイルはヘッダだけ読む。limit で早期打切り。
    include_repeat=True のときは、見つけた機番と同じ機番の再現/分割が上限の外にあれば足し（上限を超えて数える）、
    同じ機番が隣り合うように並べる。
    """
    root = Path(root)
    records = []
    if not root.exists():
        return records
    model_u = (model or "").strip().upper()
    machine_s = (machine or "").strip()
    series = model_u.split("-")[0] if model_u else ""   # 例 RWE-200 → RWE
    has_number = any(c.isdigit() for c in model_u)
    exts = _EXT_SPLIT + (_EXT_REPEAT if include_repeat else ())

    paths = []
    seen = set()

    def collect(folder, recursive):
        for p in _walk_files(folder, recursive, exts):
            if p not in seen:
                seen.add(p)
                paths.append(p)

    def say(where, done=0, total=0):
        if progress:
            try:
                progress(where, done, total)
            except Exception:       # noqa: BLE001
                pass

    say("保存先のフォルダから " + ("検査表（.BS/.KS/.RS/.RSK）" if include_repeat else ".BS/.KS") + " を集めています")
    folders = []
    if series and root.is_dir():
        try:
            folders = [d for d in root.iterdir()
                       if d.is_dir() and series in d.name.upper()]
        except Exception:
            folders = []
    if folders:
        for d in folders:
            collect(d, recursive=True)
        collect(root, recursive=False)   # フォルダ分けせずroot直下に置いた分も拾う
    else:
        collect(root, recursive=True)    # 型式なし/該当フォルダなし → 全体

    if machine_s:
        paths = [p for p in paths if machine_s in p.stem]
    try:
        paths.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    except Exception:
        pass

    def read(p):
        sfx = p.suffix.lower()
        rec = (record_from_bs(p) if sfx == ".bs" else record_from_ks(p) if sfx == ".ks"
               else record_from_rs(p))
        if model_u and has_number and model_u not in (rec["型式"] or "").upper() \
                and series not in p.parent.name.upper():
            return None
        return rec

    done_paths = set()
    for i, p in enumerate(paths):
        if i % 5 == 0:
            say(f"{len(paths):,} 件の見出しを読んでいます", i, len(paths))
        done_paths.add(p)
        try:
            rec = read(p)
        except Exception:
            continue
        if rec is None:
            continue
        records.append(rec)
        if limit and len(records) >= limit:
            break
    if include_repeat:
        stems = {r["機番"] for r in records}
        for p in paths:
            if p in done_paths or p.stem not in stems:
                continue
            try:
                rec = read(p)
            except Exception:
                continue
            if rec is not None:
                records.append(rec)
        records = [r for _i, r in group_by_machine(records)]
    return records


def write_table_csv(path, headers, rows):
    """ヘッダ＋行を Excel で開けるCSV(cp932)で書き出す。"""
    with open(path, "w", newline="", encoding="cp932", errors="replace") as f:
        w = csv.writer(f)
        if headers:
            w.writerow(list(headers))
        for row in rows:
            w.writerow(list(row))
