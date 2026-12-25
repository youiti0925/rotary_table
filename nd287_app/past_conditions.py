# -*- coding: utf-8 -*-
"""過去データの「どんな条件で測ったか」を、残っている物から読む（2026-12-25。Qt なし）。

出どころは3つ。どれも**あるものだけ**出し、分からない物は空にする（推測で埋めない）:
  ① 同じ機番のCSVの「作業の記録」（work_record.py）… アプリが保存した時の、測定の種類・末尾の選び・プログラムの扱い。
  ② 機番の末尾（serial_suffix.py＝社内の表）… 文字からの読み。「末尾から」と分けて出す。
  ③ 回転の再現が4か所 … 0・90・180・270°（2026-12-05 ゆうさんの決まり。gui.load_rs_file と同じ）。
末尾に G が無いことを「クランプなし」とは書かない（G を付けずにクランプで測ることがあるかもしれないため）。
CSV を探す検索は、検索のあと見えている行だけで行う（共有の検索を遅くしない）。
"""
import csv
import re
from pathlib import Path

from . import serial_suffix as SS
from . import work_record as WR
from .export import TILT_MARK, model_folder, sanitize_filename

MOTOR_LABEL = {"driver": "駆動装置", "normal": "正規モーター", "temp": "仮モーター"}
_MARKS = sorted(set(SS.COLUMN_MARK.values()), key=len, reverse=True)
_KIND_BY_MARK = {}
for _k, _m in SS.COLUMN_MARK.items():
    _KIND_BY_MARK.setdefault(_m, []).append(_k)
# TY/RY は表では「完組」。12-18 ゆうさん「傾斜セミクロ=TY」とも使うので、表の名前だけで言い切らない
_AMBIGUOUS = {"tilt_set": "傾斜（TY: 表では完組。傾斜セミクロにも使う）",
              "rotary_set": "回転（RY: 表では完組）"}


def split_tail(tail):
    """末尾から -X1 を外す → (本体, NG回数の文字)。"""
    m = re.match(r"^(.*?)(-X\d+)?$", str(tail or "").strip())
    return (m.group(1), m.group(2) or "")


def decode_tail(tail):
    """末尾（例 KCT・GR・IC）→ 社内の表で読める組み合わせの一覧 [(motor, clamp, [kinds])]。無ければ []。
    複数の読みが残るなら、そのまま複数返す（呼ぶ側が「候補が複数」と出す）。"""
    body, _ng = split_tail(tail)
    if not body:
        return []
    out = []
    for (motor, clamp), row in SS.TABLE.items():
        prefix = SS.ROW_PREFIX[(motor, clamp)]
        for first, cell in row.items():
            cells = cell if isinstance(cell, list) else [cell]
            for c in cells:
                if not c or not body.startswith(c):
                    continue
                rest = body[len(c):]
                kinds = [first] if first != "semi" else []
                # 残りを、列の記号の並びとして読む
                for combo in _marks_split(rest):
                    ks = kinds + combo
                    if first == "semi" and not combo:
                        ks = []
                    out.append((motor, clamp, ks))
    uniq = []
    for x in out:
        if x not in uniq:
            uniq.append(x)
    return uniq


def _marks_split(rest):
    if rest == "":
        return [[]]
    res = []
    for m in _MARKS:
        if rest.startswith(m):
            for kind in _KIND_BY_MARK[m]:
                for tailpart in _marks_split(rest[len(m):]):
                    res.append([kind] + tailpart)
    return res


def _kind_text(k):
    return _AMBIGUOUS.get(k) or SS.KIND_LABEL.get(k, k)


def tail_facts(tail):
    """末尾だけから言えること → [(項目, 文)]。文は必ず「末尾から」と分かる形にする。"""
    reads = decode_tail(tail)
    if not reads:
        return []
    if len(reads) > 1:
        motors = {r[0] for r in reads}
        out = [("末尾から", f"{tail} は表で複数の読みがあり決められません")]
        if len(motors) == 1:
            out.append(("モーター", f"{MOTOR_LABEL[next(iter(motors))]}（末尾から）"))
        return out
    motor, clamp, kinds = reads[0]
    out = [("モーター", f"{MOTOR_LABEL[motor]}（末尾 {tail} から）")]
    if clamp:
        out.append(("クランプ", "あり（末尾の G から）"))
    ktxt = "・".join(_kind_text(k) for k in kinds) if kinds else "セミクロ（表の「セミクロ」の記号）"
    out.append(("種類", f"{ktxt}（末尾から）"))
    return out


# ---- ① CSV の作業の記録 ----

def csv_candidates(save_root, model, stem, tilt):
    base = Path(save_root) / model_folder(model)
    name = sanitize_filename(stem) + (TILT_MARK if tilt else "")
    return [base / (name + ".csv"), base / (name + "_再現.csv")]


def read_work_rows(path, max_bytes=20_000_000):
    """CSV の「作業の記録」の行 [(区分, 項目, 値)]。読めない・無いなら []。"""
    try:
        p = Path(path)
        if not p.is_file() or p.stat().st_size > max_bytes:
            return []
        with open(p, encoding="cp932", errors="replace", newline="") as f:
            return WR.read_section(list(csv.reader(f)))
    except Exception:       # noqa: BLE001
        return []


def find_work_rows(save_root, rec):
    if not save_root:
        return []
    tilt = str(rec.get("モード", "")).startswith("傾斜")
    for p in csv_candidates(save_root, rec.get("型式", ""), rec.get("機番", ""), tilt):
        rows = read_work_rows(p)
        if rows:
            return rows
    return []


def record_facts(rows):
    """作業の記録 → [(項目, 文)]（あるものだけ）。"""
    d = {(s, i): v for s, i, v in rows}
    out = []
    kind = d.get((WR.S_COND, "測定の種類(選んだもの)")) or d.get((WR.S_COND, "測定の種類"))
    if kind:
        out.append(("種類", f"{kind}（作業の記録）"))
    name = d.get((WR.S_COND, "測定条件の名前"))
    if name:
        out.append(("条件名", f"{name}（作業の記録）"))
    sel = d.get((WR.S_SAVE, "機番の末尾の選び"))
    if sel:
        m = re.search(r"モーター=(\w+)", sel)
        c = re.search(r"クランプ=(\w+)", sel)
        k = re.search(r"種類=\[(.*?)\]", sel)
        parts = []
        if m:
            parts.append("モーター=" + MOTOR_LABEL.get(m.group(1), m.group(1)))
        if c:
            parts.append("クランプの選び=" + {"True": "はい", "False": "いいえ"}.get(c.group(1), c.group(1)))
        if k and k.group(1).strip():
            ks = [x.strip().strip("'\"") for x in k.group(1).split(",")]
            parts.append("種類=" + "・".join(SS.KIND_LABEL.get(x, x) for x in ks if x))
        if parts:
            out.append(("末尾の選び", "／".join(parts) + "（作業の記録）"))
    for item in ("測定プログラムの扱い", "選んだプログラムの組"):
        v = d.get((WR.S_PROG, item))
        if v:
            out.append(("プログラム", f"{item}: {v}（作業の記録）"))
    pw = d.get((WR.S_WRITE, "パラメータの扱い"))
    if pw:
        out.append(("パラメータ", f"{pw}（作業の記録）"))
    unit = d.get((WR.S_HOW, "社内の号機")) or d.get((WR.S_HOW, "選んだ号機(今回の作業)"))
    if unit:
        out.append(("号機", f"{unit}（作業の記録）"))
    return out


def repeat_angle_fact(rec):
    """回転再現で4か所なら 0・90・180・270°（決まり）。それ以外は空。"""
    if rec.get("モード") != "回転再現性":
        return []
    m = re.match(r"^(\d+)か所", str(rec.get("条件", "")))
    if m and int(m.group(1)) == 4:
        return [("再現の角度", "0・90・180・270°（4か所の決まり。ファイルには角度なし）")]
    return []


def facts(rec, rows=None):
    """1件の「分かる条件」[(項目, 文)]。作業の記録を先に、無い項目だけ末尾から足す。"""
    out = list(record_facts(rows or []))
    have = {k for k, _ in out}
    for k, v in tail_facts(rec.get("末尾", "")):
        if k == "種類" and "種類" in have:
            continue
        if k not in have:
            out.append((k, v))
    out += repeat_angle_fact(rec)
    return out


def facts_text(rec, rows=None, sep="／"):
    return sep.join(f"{k}: {v}" for k, v in facts(rec, rows))
