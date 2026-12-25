# -*- coding: utf-8 -*-
"""測定結果のCSV保存・読み込み（Excelで開ける Shift-JIS / cp932）

保存パスの規則:
    <保存先ルート>/<型式の系列フォルダ>/<機番>.csv
    例: 型式「RWE-200」機番「12345」 → 測定データ/RWE/12345.csv
"""

import csv
import re
from datetime import datetime
from pathlib import Path

from .analysis import deviation_sec, judge_minmax, rep_unwrap
from .rs_format import UnknownAngle, UnknownAngles, fmt_angle
from .sequence import SERIES_KEYS, SERIES_LABELS

RESULT_LABELS = {
    "wheel_cw": "ホイールCW",
    "wheel_ccw": "ホイールCCW",
    "worm_cw": "ウォームCW",
    "worm_ccw": "ウォームCCW",
}

MODE_KEY = "測定モード"

_INVALID_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|]')


def sanitize_filename(name: str) -> str:
    """Windowsで使えない文字を置き換える"""
    cleaned = _INVALID_FILENAME_CHARS.sub("_", (name or "").strip())
    return cleaned or "無題"


def model_folder(model: str) -> str:
    """型式から保存フォルダ名を作る（ハイフン前の系列記号）。例 RWE-200 → RWE"""
    m = (model or "").strip()
    head = m.split("-")[0].strip()
    return sanitize_filename(head or m or "その他")


TILT_MARK = "_傾斜"


def build_save_path(root, model: str, machine_no: str, tilt: bool = False) -> Path:
    """保存先ルート＋型式＋機番 → 保存ファイルパス。
    傾斜の結果は名前の最後に「_傾斜」を付ける（2軸で傾斜と回転を両方測ったとき、同じ名前のCSVが
    もう一方を上書きしないため。社内の機番末尾の記号は変えない。回転の名前は今までどおり。
    今までの傾斜CSV（印なし）もそのまま読める＝読む側は中身（モード）で見分けていて、名前は使っていない）。"""
    return Path(root) / model_folder(model) / f"{sanitize_filename(machine_no)}{TILT_MARK if tilt else ''}.csv"


def judgement_texts(summary, temp_c, spec_map):
    """測定温度に応じた合否判定文を項目ごとに作る。

    spec_map: settings.json の judgement_spec
              （wheel_backlash / worm_backlash / true の3項目、空なら判定しない）
    返り値: {"wheel_backlash": "OK（…）", "worm_backlash": …, "true": …}
    """
    out = {}
    if temp_c is None or not spec_map:
        return out

    def fmt(ok, band):
        if ok is None:
            return f"判定不可（{temp_c:g}°Cの規格が未設定）"
        verdict = "OK" if ok else "NG"
        return f'{verdict}（規格 {band["min"]:g}〜{band["max"]:g}" @ {temp_c:g}°C）'

    for key in ("wheel_backlash", "worm_backlash"):
        if key in summary and spec_map.get(key):
            ok, band = judge_minmax(
                summary[key]["min"], summary[key]["max"], temp_c, spec_map[key]
            )
            out[key] = fmt(ok, band)
    true = summary.get("true") or {}
    if true and spec_map.get("true"):
        # CW/CCW合わせた最悪値（真の最小の最小・真の最大の最大）で総合判定
        tmin = min(v["true_min"] for v in true.values())
        tmax = max(v["true_max"] for v in true.values())
        ok, band = judge_minmax(tmin, tmax, temp_c, spec_map["true"])
        out["true"] = fmt(ok, band)
    return out


def series_rows(summary, digits=2):
    """系列ごとの結果 → (項目, 値) 行リスト"""
    rows = []
    for key, label in RESULT_LABELS.items():
        if key in summary:
            s = summary[key]
            rows.append((f"{label} 精度PP", f'{s["pp"]:.{digits}f}"'))
            rows.append((f"{label} 単一誤差", f'{s["single"]:.{digits}f}"'))
            rows.append((f"{label} 隣接誤差", f'{s["adjacent"]:.{digits}f}"'))
            rows.append((f"{label} 傾き", f'{s["slope"]:+.{digits}f}"'))
    return rows


def misc_rows(summary, judgements=None):
    """バックラッシ・合否判定・真の最大最小 → (項目, 値) 行リスト

    judgements: judgement_texts() の返り値
    """
    judgements = judgements or {}
    rows = []
    if "backlash_correction" in summary:
        rows.append(("バックラッシ手動補正", f'{summary["backlash_correction"]:+.2f}"'))
    for grp, label in (("wheel", "ホイール"), ("worm", "ウォーム")):
        key = f"{grp}_backlash"
        if key in summary:
            rows.append((f"{label} バックラッシ MIN", f'{summary[key]["min"]:.2f}"'))
            rows.append((f"{label} バックラッシ MAX", f'{summary[key]["max"]:.2f}"'))
            if key in judgements:
                rows.append((f"{label} バックラッシ 判定", judgements[key]))
    for dirn, label in (("cw", "CW"), ("ccw", "CCW")):
        if dirn in summary.get("true", {}):
            rows.append((f"真の最大 ({label})", f'{summary["true"][dirn]["true_max"]:.2f}"'))
            rows.append((f"真の最小 ({label})", f'{summary["true"][dirn]["true_min"]:.2f}"'))
    if "true" in judgements:
        rows.append(("総合（真の最大最小） 判定", judgements["true"]))
    return rows


def result_rows(summary, judgements=None):
    """結果サマリ全体 → 表示・保存用の (項目, 値) 行リスト"""
    return series_rows(summary) + misc_rows(summary, judgements)


def write_record_section(writer, record):
    """いちばん後ろに「作業の記録」を足す。record が空なら何も足さない。書けなくても保存は止めない。"""
    if not record:
        return
    try:
        from . import work_record
        work_record.write_section(writer, record)
    except Exception:
        pass


def load_record(path):
    """保存したCSVの「作業の記録」を [(区分, 項目, 値)] で返す。区画の無い古いCSVは []。"""
    from . import work_record
    return work_record.read_section(_read_rows(path))


def save_csv(path, data, summary, meta=None, judgements=None, record=None):
    """測定生データと結果サマリを1つのCSVに保存する。

    meta: 型式・機番・日付・名前・測定温度・測定条件などの dict（ロード時に復元される）
    judgements: judgement_texts() の返り値（結果サマリに含めて保存）
    record: work_record.collect() の返り値。ファイルのいちばん後ろに「作業の記録」の区画として足す
            （読み戻しは「項目」の行で止まるので、足しても今までの読み方は壊れない）
    """
    with open(path, "w", newline="", encoding="cp932", errors="replace") as f:
        w = csv.writer(f)
        w.writerow(["ND287 分割測定結果"])
        w.writerow(["保存日時", datetime.now().strftime("%Y-%m-%d %H:%M:%S")])
        for key, value in (meta or {}).items():
            w.writerow([key, value])
        w.writerow([])
        w.writerow(["系列", "指令角度[°]", "測定値[°]", "偏差[\"]"])
        for key in SERIES_KEYS:
            targets, measured = data[key]
            if not targets:
                continue
            devs = deviation_sec(targets, measured)
            for t, m, d in zip(targets, measured, devs):
                w.writerow([SERIES_LABELS[key], f"{t:.4f}", f"{m:.6f}", f"{d:.2f}"])
        w.writerow([])
        w.writerow(["項目", "値"])
        for item, value in result_rows(summary, judgements):
            w.writerow([item, value])
        write_record_section(w, record)


def repeat_result_rows(rsum, digits=2):
    """再現性測定の結果サマリ → (項目, 値) 行リスト

    rsum: analysis.repeatability_summary() の返り値
    """
    rows = []
    for i, b in enumerate(rsum["blocks"]):
        for dirn, label in (("cw", "CW"), ("ccw", "CCW")):
            if b[dirn] is not None:
                rows.append((f"ブロック{i + 1} ({fmt_angle(b['angle'])}) {label}範囲", f'{b[dirn]:.{digits}f}"'))
        if b.get("lm") is not None:
            rows.append((f"ブロック{i + 1} ({fmt_angle(b['angle'])}) LM", f'{b["lm"]:+.{digits}f}"'))
    for key, label in (
        ("cw", "再現性 CW（全ブロック最大）"),
        ("ccw", "再現性 CCW（全ブロック最大）"),
        ("overall", "再現性 総合"),
    ):
        if rsum.get(key) is not None:
            rows.append((label, f'{rsum[key]:.{digits}f}"'))
    # 今までのソフトの MIN・MAX（1回ごとの CCW − CW の一番小さい値・大きい値）
    for key, label in (("bl_min", "再現 バックラッシ MIN"), ("bl_max", "再現 バックラッシ MAX")):
        if rsum.get(key) is not None:
            rows.append((label, f'{rsum[key]:+.{digits}f}"'))
    return rows


def save_repeat_csv(path, points, data, rsum, meta=None, record=None):
    """再現性測定の生データと結果サマリをCSVに保存する。

    points/data: RepeatabilitySequence の points / data
    """
    with open(path, "w", newline="", encoding="cp932", errors="replace") as f:
        w = csv.writer(f)
        w.writerow(["ND287 再現性測定結果"])
        w.writerow(["保存日時", datetime.now().strftime("%Y-%m-%d %H:%M:%S")])
        for key, value in (meta or {}).items():
            w.writerow([key, value])
        w.writerow([])
        w.writerow(["ブロック", "指令角度[°]", "方向", "回", "測定値[°]", "偏差[\"]"])
        for i, angle in enumerate(points):
            for dirn, label in (("cw", "CW"), ("ccw", "CCW")):
                for r, v in enumerate(data.get((dirn, i), []), start=1):
                    dev = (rep_unwrap(angle, v) - angle) * 3600.0  # 0/360またぎ対策
                    if isinstance(angle, UnknownAngle):
                        # 角度がファイルに入っていない（.RS/.RSK）: 仮の角度を本物として書かない。偏差だけ書く
                        w.writerow([i + 1, "不明", label, r, "不明", f"{dev:.2f}"])
                        continue
                    w.writerow(
                        [i + 1, f"{angle:.4f}", label, r, f"{v:.6f}", f"{dev:.2f}"]
                    )
        w.writerow([])
        w.writerow(["項目", "値"])
        for item, value in repeat_result_rows(rsum):
            w.writerow([item, value])
        write_record_section(w, record)


def _read_rows(path):
    with open(path, encoding="cp932") as f:
        return list(csv.reader(f))


def _parse_indexing(rows):
    label_to_key = {v: k for k, v in SERIES_LABELS.items()}
    data = {k: ([], []) for k in SERIES_KEYS}
    in_data = False
    for row in rows:
        if not row or not row[0]:
            continue
        if row[0] == "系列":
            in_data = True
            continue
        if row[0] == "項目":
            break
        if in_data and row[0] in label_to_key and len(row) >= 3:
            key = label_to_key[row[0]]
            data[key][0].append(float(row[1]))
            data[key][1].append(float(row[2]))
    return data


def _parse_repeat(rows):
    angles = {}  # ブロック番号(0始まり) -> 指令角度
    data = {}
    in_data = False
    for row in rows:
        if not row or not row[0]:
            continue
        if row[0] == "ブロック":
            in_data = True
            continue
        if row[0] == "項目":
            break
        if in_data and len(row) >= 5:
            block = int(row[0]) - 1
            dirn = "cw" if row[2].upper() == "CW" else "ccw"
            if row[1] == "不明":                          # 角度が分からない保存（.RS/.RSK から）: 偏差から戻す
                angles[block] = UnknownAngle(block)
                data.setdefault((dirn, block), []).append(float(row[5]) / 3600.0)
                continue
            angles[block] = float(row[1])
            data.setdefault((dirn, block), []).append(float(row[4]))
    points = [angles[i] for i in sorted(angles)]
    if points and all(isinstance(p, UnknownAngle) for p in points):
        points = UnknownAngles(len(points))
    return points, data


def load_measurement(path):
    """保存済みCSVを測定モードを判別して読み戻す。

    返り値: (meta, kind, payload)
      kind="indexing" → payload は系列データ dict
      kind="repeat"   → payload は (points, data)
    """
    rows = _read_rows(path)
    meta = {}
    header = None
    for row in rows:
        if not row or not row[0]:
            continue
        if row[0] in ("系列", "ブロック", "項目"):
            header = row[0]
            break
        if not row[0].startswith("ND287") and len(row) >= 2:
            meta[row[0]] = row[1]
    is_repeat = "再現性" in meta.get(MODE_KEY, "") or header == "ブロック"
    if is_repeat:
        return meta, "repeat", _parse_repeat(rows)
    return meta, "indexing", _parse_indexing(rows)


def load_csv(path):
    """save_csv が書いた分割測定CSVを読み戻す。(meta, data) を返す。

    結果サマリ行は読まない（ロード後に生データから再計算する）。
    """
    meta, kind, payload = load_measurement(path)
    if kind != "indexing":
        raise ValueError("分割測定のファイルではありません")
    return meta, payload
