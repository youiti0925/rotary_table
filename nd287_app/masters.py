# -*- coding: utf-8 -*-
"""型式マスタ（測定条件.csv / 合否判定.csv）の読み込みと適用

測定条件.csv（1行目=回転/傾斜の見出し、2行目=列名、3行目以降データ）:
    型式, クローズ, 間隔H, 間隔W, 1/N_H, 1/N_W, 分割数1, 分割数2,
    測定順HR, 測定順WR, 測定順WL, 測定順HL
    - 間隔は「度.分秒」を1万倍した数（例 300000=30°00′00″=30°、3600=0°36′00″=0.6°、111500=11°15′=11.25°）。
      実測ピッチ = 度に直した間隔/N（2026-12-12 まで小数の度で読んでいた。635行中583行でウォーム刻みが違っていた）
    - 測定順は1〜4で取込の順番。0や空欄はその系列を測らない

合否判定.csv（1行目=列名、2行目以降データ）:
    型式, クローズ, 多軸, MINA, MINB, MAXA, MAXB, 歯数, …, 傾きH, 傾きW, コメント, 表示名
    - バックラッシ規格: MIN = MINA×温度 + MINB、MAX = MAXA×温度 + MAXB（A空欄=0）
    - 歯数があればウォーム1回転 = 360/歯数[°]（例 72 → 5°）
    - 傾きH/W: 傾きの規格[秒]（ホイール/ウォーム）

照合キーは「型式＋クローズ（＋多軸）」を連結した文字列（例 RB-250Ri, RN-100N）。
"""

import csv
import io
import re
from pathlib import Path

from .settings import app_dir

CONDITION_ORDER_SECTIONS = ("HR", "WR", "WL", "HL")


def _read_text(path):
    raw = Path(path).read_bytes()
    for encoding in ("utf-8-sig", "cp932"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("cp932", errors="replace")


def _num(row, index):
    try:
        text = row[index].strip()
    except IndexError:
        return None
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _key(*parts):
    return "".join(p.strip() for p in parts if p and p.strip()).upper()


def load_conditions(path) -> dict:
    """測定条件.csv → {照合キー: 条件dict}"""
    rows = list(csv.reader(io.StringIO(_read_text(path))))
    entries = {}
    for row in rows[2:]:
        if not row or not row[0].strip():
            continue
        model = row[0].strip()
        close = row[1].strip() if len(row) > 1 else ""
        order_positions = []
        for offset, section in enumerate(CONDITION_ORDER_SECTIONS):
            position = _num(row, 8 + offset)
            order_positions.append((section, int(position) if position else 0))
        entry = dict(
            model=model,
            close=close,
            interval_h=_num(row, 2),
            interval_w=_num(row, 3),
            n_h=int(_num(row, 4) or 1),
            n_w=int(_num(row, 5) or 1),
            div1=int(_num(row, 6) or 0),
            div2=int(_num(row, 7) or 0),
            order=[s for s, p in sorted(order_positions, key=lambda x: x[1]) if p > 0],
        )
        entries[_key(model, close)] = entry
    return entries


def load_judgement(path) -> dict:
    """合否判定.csv → {照合キー: 規格dict}"""
    rows = list(csv.reader(io.StringIO(_read_text(path))))
    entries = {}
    for row in rows[1:]:
        if not row or not row[0].strip():
            continue
        model = row[0].strip()
        close = row[1].strip() if len(row) > 1 else ""
        multi = row[2].strip() if len(row) > 2 else ""
        display = row[15].strip() if len(row) > 15 and row[15].strip() else ""
        entry = dict(
            model=model,
            close=close,
            multi=multi,
            min_a=_num(row, 3),
            min_b=_num(row, 4),
            max_a=_num(row, 5),
            max_b=_num(row, 6),
            teeth=_num(row, 7),
            slope_h=_num(row, 12),
            slope_w=_num(row, 13),
        )
        entries[_key(model, close, multi)] = entry
        if display:
            entries.setdefault(display.upper(), entry)
    return entries


def resolve_master_path(settings, key, default):
    """設定のマスタパスを解決する（相対ならアプリフォルダ基準）。"""
    path = Path(str((settings or {}).get(key) or default))
    if not path.is_absolute():
        path = app_dir() / path
    return path


# 提供マスタ（測定条件・合否判定）の (設定キー, 既定パス, 表示名)
PROVIDED_MASTERS = (
    ("conditions_csv", "マスタ/測定条件.csv", "測定条件CSV"),
    ("judgement_csv", "マスタ/合否判定.csv", "合否判定CSV"),
)


def missing_masters(settings):
    """設定された提供マスタのうち、ファイルが存在しないものを返す。

    返り値: [(表示名, 解決後パス), …]。ユーザー登録CSVは未作成でも正常なので対象外。
    """
    out = []
    for key, default, label in PROVIDED_MASTERS:
        path = resolve_master_path(settings, key, default)
        if not path.exists():
            out.append((label, str(path)))
    return out


def load_masters(settings) -> dict:
    """settings のパス設定から両マスタを読む。

    1つのマスタが欠けても全体を落とさない（欠けたものは空 dict）。欠けているかは
    missing_masters() で別途チェックして警告する。
    """

    def resolve(key, default):
        return resolve_master_path(settings, key, default)

    def safe(loader, path, *args):
        try:
            return loader(path, *args)
        except Exception:
            return {}

    return dict(
        conditions=safe(load_conditions, resolve("conditions_csv", "マスタ/測定条件.csv")),
        judgement=safe(load_judgement, resolve("judgement_csv", "マスタ/合否判定.csv")),
        user_rotary=load_user_conditions(
            resolve("user_rotary_csv", "マスタ/ユーザー回転条件.csv"),
            ROTARY_USER_FIELDS),
        user_tilt=load_user_conditions(
            resolve("user_tilt_csv", "マスタ/ユーザー傾斜条件.csv"),
            TILT_USER_FIELDS),
        user_rotary_repeat=load_user_conditions(
            resolve("user_rotary_repeat_csv", "マスタ/ユーザー回転再現条件.csv"),
            REPEAT_USER_FIELDS),
        user_tilt_repeat=load_user_conditions(
            resolve("user_tilt_repeat_csv", "マスタ/ユーザー傾斜再現条件.csv"),
            REPEAT_USER_FIELDS),
    )


def find_entry(entries: dict, model_text: str):
    """入力された型式（例 RWE-200, RB-250Ri）でマスタを引く。

    完全一致が無ければ、末尾の英字（クローズ記号）を外したベース型式でも引く
    （例 RW-250R → RW-250、RB-250Ri → RB-250）。クローズ専用の行があれば
    そちらが優先される（完全一致が先）。
    """
    if not model_text:
        return None
    key = model_text.strip().upper()
    if key in entries:
        return entries[key]
    base = re.sub(r"(\d)[A-Za-z]+$", r"\1", key)
    if base != key and base in entries:
        return entries[base]
    return None


def dms_to_deg(v) -> float:
    """会社の一覧の角度（度.分秒×10000。例 111500 → 11°15′00″ → 11.25°）を度に直す。"""
    f = float(v)
    if abs(f - round(f)) > 1e-9:
        # 小数で書いてある行（「3.6」「7.2」など。RNCV の RE ほか13行）は、度で書いたものとして読む（0.00036°にしない）
        return f
    n = int(round(abs(f)))
    d, rest = divmod(n, 10000)
    m, s = divmod(rest, 100)
    deg = d + m / 60.0 + s / 3600.0
    return -deg if float(v) < 0 else deg


def condition_params(cond: dict, judge: dict = None) -> dict:
    """測定条件エントリ → アプリの設定値（ホイール刻み・ウォーム刻み等）

    ウォームの刻み・範囲も測定条件（間隔W・分割数2）から決める。
    合否判定マスタの歯数はP補正用のデータで、測定条件には使わない。
    """
    params = {}
    if cond.get("interval_h") and cond.get("div1"):
        params["wheel_pitch"] = dms_to_deg(cond["interval_h"]) / cond["n_h"]
    if cond.get("interval_w") and cond.get("div2"):
        pitch = dms_to_deg(cond["interval_w"]) / cond["n_w"]
        params["worm_pitch"] = pitch
        params["worm_range"] = pitch * cond["div2"] * cond["n_w"]
    params["order"] = cond.get("order") or list(CONDITION_ORDER_SECTIONS)
    return params


def formula_minmax(judge: dict, temp_c: float):
    """温度式によるバックラッシ規格: MIN=MINA×温度+MINB, MAX=MAXA×温度+MAXB

    MAXB が無い型式は規格なし（None）。
    """
    if not judge or temp_c is None or judge.get("max_b") is None:
        return None
    spec_min = (judge.get("min_a") or 0.0) * temp_c + (judge.get("min_b") or 0.0)
    spec_max = (judge.get("max_a") or 0.0) * temp_c + judge["max_b"]
    return (spec_min, spec_max)


# ──────────────────────────────────────────────
#  ユーザー登録条件（提供CSVとは別。アプリから登録/編集する）
#  回転と傾斜を別ファイルに分離 → 傾斜で回転の条件を誤用しない
# ──────────────────────────────────────────────

import csv as _csv

ROTARY_USER_FIELDS = ["型式", "ホイール刻み", "ウォーム刻み", "ウォーム範囲", "ウォーム開始"]
TILT_USER_FIELDS = ["型式", "開始角度", "終了角度", "刻み",
                    "ウォーム刻み", "ウォーム範囲", "ウォーム開始",
                    # 評価範囲（客先要求の部分抜き出し）。空なら使わない（2026-12-05 TWA-160: 0〜90 と -30〜90）
                    "評価範囲1開始", "評価範囲1終了", "評価範囲2開始", "評価範囲2終了"]
# 再現性の条件（回転・傾斜とも同じ項目。ファイルは分けて保存する）
REPEAT_USER_FIELDS = ["型式", "ブロック数", "回数", "再現開始", "再現終了"]


def _user_path(settings, key, default):
    path = Path(str((settings or {}).get(key) or default))
    if not path.is_absolute():
        path = app_dir() / path
    return path


def load_user_conditions(path, fields) -> dict:
    """ユーザー条件CSV → {型式(大文字): {列名: 値}}。無ければ空。"""
    path = Path(path)
    if not path.exists():
        return {}
    rows = list(_csv.reader(io.StringIO(_read_text(path))))
    if not rows:
        return {}
    header = [h.strip() for h in rows[0]]
    out = {}
    for row in rows[1:]:
        if not row or not row[0].strip():
            continue
        rec = {}
        for i, col in enumerate(header):
            rec[col] = row[i].strip() if i < len(row) else ""
        out[rec["型式"].upper()] = rec
    return out


def save_user_conditions(path, fields, records: dict):
    """records（{型式大文字: {列: 値}}）をCSVに書き出す（utf-8-sig, Excel可）。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = _csv.writer(f)
        w.writerow(fields)
        for rec in sorted(records.values(), key=lambda r: r.get("型式", "")):
            w.writerow([rec.get(col, "") for col in fields])


def upsert_user_condition(path, fields, record: dict):
    """1型式の条件を登録/更新する。"""
    records = load_user_conditions(path, fields)
    records[str(record["型式"]).upper()] = {col: str(record.get(col, "")) for col in fields}
    save_user_conditions(path, fields, records)


def delete_user_condition(path, fields, model: str):
    records = load_user_conditions(path, fields)
    if str(model).upper() in records:
        del records[str(model).upper()]
        save_user_conditions(path, fields, records)
        return True
    return False


def user_condition_params(rec: dict, tilt: bool) -> dict:
    """ユーザー条件レコード → アプリ設定値（数値）。"""
    def num(key, default=0.0):
        try:
            return float(rec.get(key, "") or default)
        except ValueError:
            return default

    params = {
        "wheel_pitch": num("刻み" if tilt else "ホイール刻み", 10.0),
        "worm_pitch": num("ウォーム刻み", 0.5),
        "worm_range": num("ウォーム範囲", 5.0),
        "worm_start": num("ウォーム開始", 0.0),
    }
    if tilt:
        params["wheel_start"] = num("開始角度", -30.0)
        params["wheel_end"] = num("終了角度", 110.0)
        ranges = []
        for i in (1, 2):
            a, b = str(rec.get(f"評価範囲{i}開始", "") or "").strip(), str(rec.get(f"評価範囲{i}終了", "") or "").strip()
            try:
                ranges.append((float(a), float(b)) if a and b else None)
            except ValueError:
                ranges.append(None)
        params["eval_ranges"] = ranges
    return params


TINY_DEG = 0.1          # これより狭いウォームの範囲は、度でなく秒で見せる（0.0194° では何を測るか分からない）


def _sec_text(deg) -> str:
    s = abs(float(deg)) * 3600.0
    v = round(s) if s >= 10 else round(s, 1)
    return f"{'-' if float(deg) < 0 else ''}{v:g}″"


def worm_text(start, rng, step, n=None) -> str:
    """ウォームの測り方の1行（はじめて・通常・登録の窓で同じ文にする）。値はそのまま、見せ方だけ変える。
    範囲が 0.1° より狭い（フルクロの細かい刻み。過去の測定どおり）ときは秒で出す: 「0〜70″ を 6.8″ごと 11点」。"""
    start, rng, step = float(start), float(rng), float(step)
    if 0 < abs(rng) < TINY_DEG:
        pts = f" {int(n)}点" if n else ""
        return (f"ウォーム: {_sec_text(start) if start else '0'}〜{_sec_text(rng)} を {_sec_text(step)}ごと{pts}"
                "（細かい刻み・過去の測定どおり）")
    return f"ウォーム: {start:g}° から {rng:g}° の範囲を、{step:g}° ごと"
