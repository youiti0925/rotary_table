# -*- coding: utf-8 -*-
"""モーター → アンプ容量の表（マスタ/モーター番号表.csv）の読み書きと引き当て。Qt なし。

2026-12-12 利用者「他のデータも間違ってるでしょ？確認して正しくして。こっちで編集追加もできるように」。
それまでの表の容量は、モーター型式の番手から推定した値だった（αiF4/5000→20A など）。実際は
29号機などで αiF4/5000 は 40A（2165=45）。推定はやめ、根拠のある値だけを入れた（根拠の列に出どころ）:

- 説明書 B-65270JA-11/002（αi-D。PDFの表とモーターIDごとの 2165 を照合済み 175件）
- 説明書 B-65270EN/08（βi はモーターIDがアンプごとに別。例 βiS8/3000: 20A=258, 40A=259）
- 社内の機械のBASIC（各号機の軸の 2020 と 2165 の組。全部そろう、または 3軸以上で8割以上そろうときだけ）
- 利用者（画面で入れた値。表を入れ替えても消さない）

根拠が無いものは容量を空（＝不明）にしている。αiS/αiF（-D の付かない型式）は説明書の表にアンプの欄が無く、
モーターIDも1つなので、番手やIDから容量は決まらない。

列: モーター番号（2020 の値）, モーター型式, 容量, 根拠, 別名, 製品データ件数, メモ
1行目の次に「#版」の行を置き、アプリに入れて配った表の版を残す（`ensure_table` が使う）。
"""
from __future__ import annotations

import csv
import io
import re
import shutil
from datetime import datetime
from pathlib import Path

from . import motor_capacity_data as _data

FIELDS = ["モーター番号", "モーター型式", "容量", "根拠", "別名", "製品データ件数", "メモ"]
CAPS = ["", "4A", "10A", "20A", "40A", "80A", "160A"]
USER_SRC = "利用者"
VERSION_MARK = "#版"
FILE_NAME = "モーター番号表.csv"


def default_path() -> Path:
    from . import settings as _st
    return _st.app_dir() / "マスタ" / FILE_NAME


def norm_cap(cap) -> str:
    """'40'・'40a'・'４０Ａ' → '40A'。空・読めないときは ''。"""
    s = str(cap or "").strip().upper().replace("Ａ", "A")
    s = s.translate(str.maketrans("０１２３４５６７８９", "0123456789"))
    if s.endswith("A"):
        s = s[:-1].strip()
    return f"{s}A" if re.fullmatch(r"\d+(\.\d+)?", s) else ""


def norm_model(m) -> str:
    """型式の照合キー（大文字・空白なし・ギリシャ文字をそろえる）。"""
    s = str(m or "").upper().replace("Α", "A").replace("Β", "B").replace("Ｉ", "I")
    return re.sub(r"\s+", "", s)


def is_user_row(row) -> bool:
    return str(row.get("根拠") or "").strip().startswith(USER_SRC)


# ---------------------------------------------------------------------------
# 読み書き
# ---------------------------------------------------------------------------

def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp932"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("cp932", errors="replace")


def parse(text: str):
    """CSVの文字 → (版, 行のリスト, 根拠の列があったか)。"""
    rd = csv.DictReader(io.StringIO(text))
    has_src = "根拠" in (rd.fieldnames or [])
    version, rows = "", []
    for r in rd:
        no = (r.get("モーター番号") or "").strip()
        if no.startswith(VERSION_MARK):
            version = (r.get("モーター型式") or "").strip()
            continue
        if no.startswith("#"):
            continue
        row = {f: (r.get(f) or "").strip() for f in FIELDS}
        if not has_src and r.get("出典件数"):            # 前の形（根拠の列が無い）
            row["製品データ件数"] = (r.get("出典件数") or "").strip()
        if not row["モーター番号"] and not row["モーター型式"]:
            continue
        row["容量"] = norm_cap(row["容量"])
        rows.append(row)
    return version, rows, has_src


def read(path=None):
    """表を読む → (版, 行のリスト, 根拠の列があったか)。無ければ ("", [], False)。"""
    p = Path(path) if path else default_path()
    if not p.exists():
        return "", [], False
    return parse(_decode(p.read_bytes()))


def to_text(rows, version: str = "") -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS, lineterminator="\r\n")
    w.writeheader()
    if version:
        w.writerow({"モーター番号": VERSION_MARK, "モーター型式": version,
                    "メモ": "アプリに入れて配った表の版（この行は消さないでください）"})
    for r in rows:
        w.writerow({f: r.get(f, "") for f in FIELDS})
    return buf.getvalue()


def write(path, rows, version: str = "", backup: bool = True):
    """表を書く（UTF-8 BOM 付き。Excel でそのまま開ける）。前の中身は .bak に残す。"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if backup and p.exists():
        try:
            shutil.copy2(p, p.with_suffix(p.suffix + ".bak"))
        except OSError:
            pass
    p.write_text(to_text(rows, version), encoding="utf-8-sig", newline="")
    _CACHE.clear()


def bundled():
    """アプリに入れて配った表 → (版, 行のリスト)。"""
    _v, rows, _h = parse(_data.CSV)
    return _data.VERSION, rows


# ---------------------------------------------------------------------------
# 会社PCの表を新しい版にする（利用者の行は残す）
# ---------------------------------------------------------------------------

def merge(bundled_rows, current_rows):
    """配る表に、このPCの利用者の行を重ねる。利用者の行は同じ番号（番号が無ければ同じ型式）の行を置き換える。
    利用者の行でない、配る表に無い番号の行も残す（容量は根拠が無いので空にする）。"""
    out = [dict(r) for r in bundled_rows]
    by_no = {r["モーター番号"]: i for i, r in enumerate(out) if r["モーター番号"]}
    by_model = {norm_model(r["モーター型式"]): i for i, r in enumerate(out) if not r["モーター番号"]}
    for r in current_rows:
        no, mk = r.get("モーター番号", ""), norm_model(r.get("モーター型式", ""))
        i = by_no.get(no) if no else by_model.get(mk)
        if is_user_row(r):
            if i is None:
                out.append(dict(r))
            else:
                out[i] = dict(r)
        elif i is None:
            keep = dict(r)
            if keep.get("容量"):
                keep["メモ"] = "／".join(x for x in (keep.get("メモ", ""), f"前の表は{keep['容量']}（根拠なし）") if x)
                keep["容量"], keep["根拠"] = "", ""
            out.append(keep)
    return out


def ensure_table(path=None) -> str:
    """このPCの表が配った版より古ければ入れ替える。何をしたかの一文を返す（何もしなければ ""）。

    マスタは「無いファイルだけ」入れる決まり（install.py）なので、表を直したときは起動時にここで入れ替える。
    利用者が画面で入れた行（根拠「利用者」）は残す。前の表は「モーター番号表.csv.bak_<日時>」に残す。"""
    p = Path(path) if path else default_path()
    ver, rows = bundled()
    if not p.exists():
        write(p, rows, ver, backup=False)
        return f"モーターのアンプ容量の表を入れました（版 {ver}）"
    cur_ver, cur_rows, _has = read(p)
    if cur_ver and cur_ver >= ver:
        return ""
    try:
        shutil.copy2(p, p.with_name(p.name + ".bak_" + datetime.now().strftime("%Y%m%d_%H%M%S")))
    except OSError:
        pass
    merged = merge(rows, cur_rows)
    write(p, merged, ver, backup=False)
    kept = sum(1 for r in cur_rows if is_user_row(r))
    return (f"モーターのアンプ容量の表を新しい版（{ver}）にしました。前の表には番手から推定した容量が入っていたため、"
            f"根拠のある値だけにしています" + (f"（このPCで入れた {kept} 行はそのまま）" if kept else "") + "。")


# ---------------------------------------------------------------------------
# 引き当て
# ---------------------------------------------------------------------------

class Table:
    def __init__(self, rows):
        self.rows = list(rows)
        self.by_no = {}
        for r in self.rows:
            no = r.get("モーター番号", "").lstrip("0") or ("0" if r.get("モーター番号") else "")
            if no:
                self.by_no[no] = r

    def row_for_id(self, motor_id):
        key = str(motor_id or "").strip().lstrip("0")
        return self.by_no.get(key) if key else None

    def rows_for_model(self, model):
        k = norm_model(model)
        if not k:
            return []
        out = []
        for r in self.rows:
            names = [r.get("モーター型式", "")] + [a for a in (r.get("別名") or "").split("・") if a]
            if any(norm_model(n) == k for n in names):
                out.append(r)
        return out

    def capacity_for(self, motor_id="", model=""):
        """モーター番号（2020）→ 無ければ型式で容量を引く → (容量, 根拠)。分からなければ ("", "")。

        番号の行に容量があれば番号で決める。番号の行が不明・無いときだけ型式で引く。型式で引くときは、合う行の容量が
        1つにそろうときだけ返す（βiS8/3000 は 20A と 40A の2つの番号がある → 不明）。"""
        r = self.row_for_id(motor_id)
        if r is not None and r.get("容量"):
            return r["容量"], r.get("根拠", "")
        hits = [x for x in self.rows_for_model(model) if x.get("容量")]
        caps = {x["容量"] for x in hits}
        if len(caps) == 1:
            x = hits[0]
            return x["容量"], x.get("根拠", "")
        return "", ""


_CACHE = {}


def load(path=None) -> Table:
    """表を読む（ファイルの更新日時が同じなら読み直さない）。"""
    p = Path(path) if path else default_path()
    try:
        mt = p.stat().st_mtime
    except OSError:
        mt = None
    hit = _CACHE.get(str(p))
    if hit and hit[0] == mt:
        return hit[1]
    if mt is None:
        t = Table(bundled()[1])
    else:
        t = Table(read(p)[1])
    _CACHE[str(p)] = (mt, t)
    return t


def capacity_for(motor_id="", model="", path=None):
    """入口: (容量, 根拠)。不明は ("", "")。"""
    return load(path).capacity_for(motor_id, model)


def summary(rows):
    n = len(rows)
    known = sum(1 for r in rows if r.get("容量"))
    return {"全部": n, "容量あり": known, "不明": n - known,
            "利用者": sum(1 for r in rows if is_user_row(r))}
