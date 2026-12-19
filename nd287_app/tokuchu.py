# -*- coding: utf-8 -*-
"""特注パラメータ(Excel)を「1ファイル＝1製品」として読む（段1）。

xls_param.py はシート単位で {番地:値} を取る土台。ここはその上に
  - シートの役割: 表(提出用) / 調整用 / DD初期設定 / 主軸制御 / 三菱 / 不明
  - シートの軸: 回転 / 傾斜（表の中の「ROT.(回転)/TILT.(傾斜)」欄の R/T が先、無ければシート名）
  - モーター名（A06B- の下の行の Dis60/400 など）
  - ファイル名の印（日付・社内用・提出不可）
  - 型式の一致（そのまま一致だけ自動、「,」の前だけ同じは似た型式）
を付け、1ファイルを1つの dict（product）にまとめる。Qt非依存。
設計: /mnt/project-files/設計/特注パラメータ対応_設計_20261219.md（3-1, 3-2, 3-8）。
実物170本を読んだ点検: /mnt/project-files/特注パラ_資料_20261219/段0_点検結果.md。
"""

import json
import re
from pathlib import Path

from . import xls_param as X

ROLE_TABLE = "表"            # 提出用の表（調整用が無ければ、これを書く）
ROLE_ADJUST = "調整用"
ROLE_DD = "DD初期設定"
ROLE_SPINDLE = "主軸制御"
ROLE_OTHER_MAKER = "FANUC以外"
ROLE_UNKNOWN = "不明"

KIND_ROT = "回転"
KIND_TILT = "傾斜"

INDEX_VERSION = 2
# FANUC でない制御装置（見出しの下の機種名）。選べない側（設計 3-2）。
_NON_FANUC_CNC = re.compile(r"^(CNC\s?70|CNC\s?80|M6\d|M7\d|M8\d|MELDAS)", re.I)


# ---- ファイル名・型式 -------------------------------------------------------
def norm_model(s) -> str:
    """型式の一致キー。全角半角・空白・ハイフン・記号を無視。「,JB」は型式の一部として残す。"""
    t = str(s or "")
    t = t.translate(str.maketrans("０１２３４５６７８９ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺ，－",
                                  "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ,-"))
    t = re.sub(r"[\s\-_/.]", "", t).upper()
    return t


def model_base(s) -> str:
    """「,」の前だけ（RTT-112,JB → RTT112）。似た型式の一覧用。自動では選ばない。"""
    return norm_model(str(s or "").split(",")[0])


def is_old_path(path) -> bool:
    """旧版置き場。OLD / _OLD / 旧 を含むフォルダの下は出さない（今の索引は /OLD/ しか除けなかった）。"""
    parts = [p.upper() for p in re.split(r"[\\/]", str(path))[:-1]]
    return any(p in ("OLD", "_OLD") or p.startswith("OLD") or "旧" in p for p in parts)


def filename_marks(name) -> dict:
    """ファイル名の印: 日付(頭の8桁)・社内用・提出不可。"""
    n = str(name)
    m = re.match(r"^\D{0,3}?(\d{8})[_\s]", re.sub(r"^[【\[].*?[】\]]", "", n))
    if not m:
        m = re.search(r"(?<!\d)(20\d{6})(?!\d)", n)
    internal = any(k in n for k in ("現場駆動用", "社内", "分割検査用", "駆動単体"))
    no_submit = any(k in n for k in ("提出不可", "提出禁止", "客先未提出"))
    return {"date": m.group(1) if m else "", "internal": internal, "no_submit": no_submit}


# ---- シートの見出し（xls_param の _find_meta を補う） -------------------------
def _rows_text(grid, upto=18):
    return [" ".join(str(c) for c in row if str(c).strip() != "") for row in grid[:upto]]


def _right_of(grid, r, c):
    for cc in range(c + 1, len(grid[r])):
        if str(X._cell(grid, r, cc)).strip() != "":
            return str(X._cell(grid, r, cc)).strip(), cc
    return "", -1


def sheet_header(grid) -> dict:
    """シートの見出しから: 表内の軸(R/T)・モーター名(Dis60/400など)・DD初期設定の題・電圧(200V/400V)・MODEL。"""
    out = {"rt": "", "motor_name": "", "dd_title": "", "volt": "", "model_label": ""}
    for r in range(min(len(grid), 18)):
        for c in range(len(grid[r])):
            cell = str(X._cell(grid, r, c)).strip()
            if not cell:
                continue
            u = cell.upper().replace(" ", "")
            if not out["rt"] and u.startswith("ROT.") and "TILT" in u:
                v, _ = _right_of(grid, r, c)
                v = v.strip().upper()
                if v in ("R", "T"):
                    out["rt"] = v
            if not out["motor_name"] and "MOTORMODEL" in u:
                v, cc = _right_of(grid, r, c)
                if v.upper().startswith("A06B") or re.match(r"^\d{2,}", v) or v:
                    # 注文番号の下の行にある名前（Dis60/400・αiF30/4000-B）
                    for rr in (r + 1, r + 2):
                        for c2 in ([cc] if cc >= 0 else []) + list(range(c + 1, min(len(grid[rr]) if rr < len(grid) else 0, c + 4))):
                            t = str(X._cell(grid, rr, c2)).strip()
                            if t and not t.upper().startswith(("A06B", "DETECTOR", "SEPARATE")) and not X.is_addr(t) \
                                    and re.match(r"^(Dis|DIS|α|αi|βi|Ai|AiF|Bi|\d)", t):
                                out["motor_name"] = t
                                break
                        if out["motor_name"]:
                            break
                    if not out["motor_name"] and v and not v.upper().startswith("A06B"):
                        out["motor_name"] = v
            if not out["dd_title"] and re.search(r"モータ初期設定|モーター初期設定|Initializ|DD\s*定数", cell, re.I):
                out["dd_title"] = cell
            if not out["volt"]:
                m = re.search(r"(\d{3})\s*V\b", cell)
                if m and m.group(1) in ("200", "400") and r < 14:
                    out["volt"] = m.group(1)
            if not out["model_label"] and u in ("MODEL", "型式") :
                v, _ = _right_of(grid, r, c)
                out["model_label"] = v
    return out


# ---- 役割・軸 ----------------------------------------------------------------
def classify_role(sheet_name, header, parsed) -> str:
    n = str(sheet_name or "")
    cnc = str(parsed.get("cnc") or "")
    if "MELDAS" in n.upper() or _NON_FANUC_CNC.match(cnc.strip()):
        return ROLE_OTHER_MAKER
    if "調整用" in n and "ドッグ" not in n:
        return ROLE_ADJUST
    if header.get("dd_title") or re.search(r"(?<![A-Za-z])DD(?![A-Za-z])|初期設定|定数パラ|DDモータ定数", n):
        # 表の中に ROT./TILT. 欄があれば「表」（DDの表。FANUC-DD シート）。無ければ初期設定。
        if not header.get("rt") and not re.search(r"FANUC", n.upper()):
            return ROLE_DD
        if header.get("dd_title"):
            return ROLE_DD
    if "主軸" in n or "サーボ軸主軸" in n:
        return ROLE_SPINDLE
    return ROLE_TABLE


def classify_axis(sheet_name, header, meta_axis="") -> str:
    rt = header.get("rt")
    if rt == "R":
        return KIND_ROT
    if rt == "T":
        return KIND_TILT
    n = str(sheet_name or "").upper()
    if re.search(r"TILT|傾斜|PIV", n):
        return KIND_TILT
    if re.search(r"ROT|回転|A-AXIS", n):
        return KIND_ROT
    if re.search(r"ROT|回転|^A-?AXIS", str(meta_axis or "").upper().replace(" ", "")):   # 見出しの AXIS（軸）欄
        return KIND_ROT
    return ""


def _mname_key(s) -> str:
    return re.sub(r"[\s\-_/.]", "", str(s or "")).upper()


# ---- 1ファイル＝1製品 --------------------------------------------------------
def _sheet_record(name, grid) -> dict:
    parsed = X.parse_grid(grid, name)
    header = sheet_header(grid)
    values = parsed["values"]
    role = classify_role(name, header, parsed)
    axis = classify_axis(name, header, parsed.get("axis", ""))
    v2300 = str(values.get("2300", "")).strip()
    dd_bit = bool(v2300) and set(v2300) <= set("01*") and len(v2300) >= 3 and v2300.zfill(8)[-3] == "1"
    mname = header.get("motor_name") or ""
    dd = dd_bit or bool(re.search(r"\bDIS\s*\d", mname.upper() + " ")) or role == ROLE_DD
    rec = {"sheet": name, "role": role, "axis": axis, "n": len(values), "cnc": parsed.get("cnc") or "",
           "model": parsed.get("model") or header.get("model_label") or "", "serial": parsed.get("serial") or "",
           "motor": parsed.get("motor") or "", "motor_name": mname, "gear": parsed.get("gear") or "",
           "dd": dd, "dd_title": header.get("dd_title", ""), "volt": header.get("volt", ""),
           "values": values}
    return rec


def read_product(path) -> dict:
    """Excel 1本 → 製品 dict（ファイル印・型式・軸ごとの 表/調整用/DD初期設定/主軸制御・決まらない物）。"""
    p = Path(path)
    data = p.read_bytes()
    ext = p.suffix.lower()
    try:
        grids = X._grids_from_xlsx(data) if ext == ".xlsx" else X._grids_from_xls(data)
    except Exception as e:                                        # noqa: BLE001
        return {"path": str(p), "name": p.name, "error": repr(e)[:120], "axes": {}, "unresolved": [], "other": []}
    recs = [_sheet_record(nm, g) for nm, g in grids]
    recs = [r for r in recs if r["values"]]
    marks = filename_marks(p.name)
    try:
        st = p.stat()
        mtime, size = int(st.st_mtime), int(st.st_size)
    except Exception:                                             # noqa: BLE001
        mtime, size = 0, 0
    prod = {"v": INDEX_VERSION, "path": str(p), "name": p.name, "mtime": mtime, "size": size,
            "date": marks["date"], "internal": marks["internal"], "no_submit": marks["no_submit"],
            "old": is_old_path(str(p)), "model": "", "axes": {}, "unresolved": [], "other": [], "notes": []}
    # 型式: 表のシートの「型式」を優先（初期設定のシートは MODEL 欄が別表記のことがある）
    for r in recs:
        if r["role"] in (ROLE_TABLE, ROLE_ADJUST) and r["model"]:
            prod["model"] = r["model"]
            break
    if not prod["model"]:
        for r in recs:
            if r["model"]:
                prod["model"] = r["model"]
                break
    if not prod["model"]:                                         # ファイル名から（RTH-904,BA など）
        m = re.search(r"([A-Z]{2,4}-?\d{2,4}[A-Z]?(?:,[A-Z0-9]{1,3})?)", p.stem.upper())
        prod["model"] = m.group(1) if m else ""
        prod["notes"].append("型式はファイル名から")
    table_axes = {r["axis"] for r in recs if r["role"] in (ROLE_TABLE, ROLE_ADJUST) and r["axis"]}
    only_axis = next(iter(table_axes)) if len(table_axes) == 1 else ""
    for r in recs:
        ax = r["axis"]
        if r["role"] == ROLE_OTHER_MAKER:
            prod["other"].append({k: r[k] for k in ("sheet", "role", "n", "cnc")})
            continue
        if r["role"] == ROLE_DD and not ax:
            # 初期設定の軸: シート名で決まらなければ、モーター名が表と同じ軸、無ければ表が1軸ならその軸
            for t in recs:
                if t["role"] in (ROLE_TABLE, ROLE_ADJUST) and t["axis"] and r["motor_name"] \
                        and _mname_key(t["motor_name"]) == _mname_key(r["motor_name"]):
                    ax = t["axis"]
                    break
            if not ax and r["dd_title"]:
                for t in recs:
                    mk = _mname_key(t["motor_name"])
                    if t["role"] in (ROLE_TABLE, ROLE_ADJUST) and t["axis"] and mk and mk in _mname_key(r["dd_title"]):
                        ax = t["axis"]
                        break
            if not ax:
                ax = only_axis
        if not ax and r["role"] == ROLE_SPINDLE and only_axis:     # 「ROT 主軸」「サーボ軸主軸制御」は表の軸の付属
            ax = only_axis
        if not ax and r["role"] in (ROLE_TABLE, ROLE_ADJUST) and only_axis and len(recs) == 1:
            ax = only_axis
        if not ax:
            prod["unresolved"].append({k: r[k] for k in ("sheet", "role", "n", "cnc", "motor_name")})
            continue
        slot = prod["axes"].setdefault(ax, {})
        key = r["role"]
        if key in slot:                                           # 同じ役割が2枚(負荷有無など)は別名で残す
            key = f"{r['role']}#{len([k for k in slot if k.startswith(r['role'])]) + 1}"
            prod["notes"].append(f"{ax}の{r['role']}が複数あります({r['sheet']})")
        slot[key] = r
    # 軸がどこにも決まらないが「表」が1枚だけ（単軸の印刷(FANUC)型）→ 軸は『不明』のまま一覧に出す
    return prod


def product_summary(prod) -> dict:
    """一覧用の短い要約（索引の軽い列）。"""
    axes = sorted(prod.get("axes", {}))
    roles = {ax: sorted(k for k in prod["axes"][ax]) for ax in axes}
    dd = any(s.get("dd") for ax in prod.get("axes", {}).values() for s in ax.values())
    return {"model": prod.get("model", ""), "axes": axes, "roles": roles, "dd": dd,
            "date": prod.get("date", ""), "internal": prod.get("internal", False),
            "no_submit": prod.get("no_submit", False), "unresolved": len(prod.get("unresolved", []))}


# ---- 索引（ファイル1行・JSON。値を持つ。変わったファイルだけ読み直す） --------
def scan_files(custom_dir):
    base = Path(custom_dir)
    if not custom_dir or not base.is_dir():
        return []
    out = []
    for p in sorted(base.rglob("*")):
        if p.is_file() and p.suffix.lower() in (".xls", ".xlsx") and not p.name.startswith("~$"):
            out.append(p)
    return out


def build_index(custom_dir, old_index=None, progress=None) -> dict:
    """フォルダを走査。更新日時・サイズが同じファイルは old_index の物をそのまま使う（読み直さない）。"""
    old = {r["path"]: r for r in (old_index or {}).get("products", [])}
    prods = []
    for p in scan_files(custom_dir):
        try:
            st = p.stat()
            sig = (int(st.st_mtime), int(st.st_size))
        except Exception:                                         # noqa: BLE001
            sig = (0, 0)
        o = old.get(str(p))
        if o and (o.get("mtime"), o.get("size")) == sig and o.get("v") == INDEX_VERSION:
            prods.append(o)
        else:
            prods.append(read_product(p))
        if progress:
            progress(p.name)
    return {"v": INDEX_VERSION, "dir": str(custom_dir), "products": prods}


def write_index(path, index):
    Path(path).write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")


def read_index(path) -> dict:
    p = Path(path) if path else None
    if not p or not p.exists():
        return {"v": INDEX_VERSION, "dir": "", "products": []}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if d.get("v") == INDEX_VERSION else {"v": INDEX_VERSION, "dir": "", "products": []}
    except Exception:                                             # noqa: BLE001
        return {"v": INDEX_VERSION, "dir": "", "products": []}


# ---- 型式で引く（設計 3-2） --------------------------------------------------
def find_products(index, model):
    """型式で引く。戻り値 (一致, 似た型式, 古い版)。

    一致: 型式がそのまま同じ（OLD/旧は除く）。日付の新しい順（社内用は同日付なら先）。
    似た型式: 「,」の前だけ同じ（一覧の下に出すだけ・自動では選ばない）。
    古い版: 一致のうち、OLD/旧の下にある物（押せば選び直せる。既定では出さない）。
    """
    key = norm_model(model)
    if not key:
        return [], [], []
    base = model_base(model)
    exact, similar, old = [], [], []
    for p in index.get("products", []):
        if not p.get("axes"):
            continue
        k = norm_model(p.get("model", ""))
        if not k:
            continue
        if k == key:
            (old if p.get("old") else exact).append(p)
        elif base and model_base(p.get("model", "")) == base and not p.get("old"):
            similar.append(p)
    exact.sort(key=lambda p: (p.get("date", ""), p.get("internal", False)), reverse=True)
    similar.sort(key=lambda p: p.get("date", ""), reverse=True)
    old.sort(key=lambda p: p.get("date", ""), reverse=True)
    return exact, similar, old
