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
    return t.rstrip(",")                     # 末尾だけのカンマは型式の一部ではない（表の名前が「RTT-112,」でも RTT-112 と同じ 12-20）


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
def blank_items(grid) -> list:
    """表の中で番地はあるのに設定値が空欄の行 → [(番地, 項目名)]。1台ごとに決める値（1850〜1852・2139・2377〜2381など）。
    xls_param._extract_values は値が空の番地を黙って落とすので、ここで別に拾って画面に出す。"""
    out, seen = [], set()
    r, n = 0, len(grid)
    while r < n:
        pairs = X._header_pairs(grid[r])
        if not pairs:
            r += 1
            continue
        dr = r + 1
        while dr < n and not X._header_pairs(grid[dr]):
            rowtxt = " ".join(str(x) for x in grid[dr])
            if "注意" in rowtxt or "CAUTION" in rowtxt.upper():
                break
            for ac, vc in pairs:
                av = X._cell(grid, dr, ac)
                if av == "" or not X.is_addr(av) or X._cell(grid, dr, vc) != "":
                    continue
                a = X.norm_addr(av)
                label = ""
                for cc in range(ac + 1, vc):
                    t = str(X._cell(grid, dr, cc)).strip()
                    if t and t != "---":
                        label = t
                        break
                if a not in seen:
                    seen.add(a)
                    out.append((a, label))
            dr += 1
        r = dr
    return out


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
           "blank": [list(x) for x in blank_items(grid) if x[0] not in values],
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


def index_is_stale(index, custom_dir) -> bool:
    """索引が古いか（ファイルが増えた・消えた・更新日時かサイズが変わった）。フォルダを開かず stat だけで見る。"""
    have = {p["path"]: (p.get("mtime"), p.get("size")) for p in (index or {}).get("products", [])}
    if not have and not custom_dir:
        return False
    now = {}
    for p in scan_files(custom_dir):
        try:
            st = p.stat()
            now[str(p)] = (int(st.st_mtime), int(st.st_size))
        except Exception:                                         # noqa: BLE001
            now[str(p)] = (0, 0)
    return now != have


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


# ---- 重ねる・書く表（段2。設計 3-3） -----------------------------------------
LAYER_DD = "初期設定"
LAYER_ADJUST = "調整用"
LAYER_TABLE = "表"
# 赤で止める「製品そのものを決める番地」。2001 はビット列で普通の調整でも違うので止めない（設計8章）。
GUARD_ADDRS = ("2020", "2022", "2165")
NAMES = {"2020": "モーター番号", "2022": "回る向き", "2165": "アンプの最大電流", "2001": "ビット(検出器など)"}


def _first(slot, role):
    """slot の中の role の最初のシート（'DD初期設定#2' のように番号付きは数えない）。"""
    return slot.get(role)


def plan_axis(prod, axis, choose=None, machine_2165=None) -> dict:
    """1軸ぶんの「書く表」。機械の今の値を土台に、下の順で上に重ねる（後の物が勝つ）:
       1. DD初期設定（ある時だけ・全部）  2. 調整用の表（無ければ 提出用の表）
    提出用は書かない。調整用があるときは「提出用と違う番地」を数えて見せるだけ。
    戻り値: rows[{addr, value, source, others[(source,value)]}]、conflicts（赤で止める）、diffs（見せるだけ）、
            blanks（1台ごとに決める値・書かない）、spindle（主軸として使う時の値・書かない）、warnings、can_write。
    choose: {addr: 'a'|'b'} 食い違いを人が選んだ結果（a=調整用/b=提出用か初期設定）。
    """
    slot = (prod.get("axes") or {}).get(axis)
    out = {"axis": axis, "rows": [], "conflicts": [], "diffs": [], "blanks": [], "spindle": {}, "warnings": [],
           "sources": [], "can_write": False}
    if not slot:
        out["warnings"].append(f"{axis}の表がありません")
        return out
    dd = _first(slot, ROLE_DD)
    adj = _first(slot, ROLE_ADJUST)
    tab = _first(slot, ROLE_TABLE)
    main = adj or tab                                           # 書くのは調整用。無ければ表1枚
    layers = []
    if dd:
        layers.append((LAYER_DD, dd))
    if main:
        layers.append((LAYER_ADJUST if adj else LAYER_TABLE, main))
    if not layers:
        out["warnings"].append("書ける表がありません")
        return out
    merged = {}
    for src, sh in layers:
        for a, v in sh["values"].items():
            merged.setdefault(a, []).append((src, v))
    for a in sorted(merged, key=lambda x: int(x)):
        lst = merged[a]
        src, val = lst[-1]                                      # 後の物が勝つ
        others = [(s2, v2) for s2, v2 in lst[:-1] if v2 != val]
        out["rows"].append({"addr": a, "value": val, "source": src, "others": others})
    out["sources"] = [{"layer": s, "sheet": sh["sheet"], "n": sh["n"]} for s, sh in layers]
    # 提出用との違い（見せるだけ）
    if adj and tab:
        for a in sorted(set(adj["values"]) | set(tab["values"]), key=int):
            va, vt = adj["values"].get(a), tab["values"].get(a)
            if va != vt:
                out["diffs"].append({"addr": a, "adjust": va, "submit": vt, "guard": a in GUARD_ADDRS and a != "2020"})
    # 写し間違いの見張り: 調整用 と 提出用・DD初期設定 とで 2020/2022/2165 が違う
    for a in GUARD_ADDRS:
        vals = {}
        if adj and a in adj["values"]:
            vals["調整用"] = adj["values"][a]
        # 2020(モーター番号): 調整用があれば、提出用と違って当然（制御装置に番号が無いので仮の番号を入れて
        # 細かい値は手で打つため。ゆうさん 12-19）→ 調整用を使い、赤で止めない（違いは diffs に出る）
        if tab and a in tab["values"] and not (a == "2020" and adj):
            vals["提出用"] = tab["values"][a]
        if dd and a in dd["values"]:
            vals["初期設定"] = dd["values"][a]
        if len(set(vals.values())) > 1:
            pick = (choose or {}).get(a)
            out["conflicts"].append({"addr": a, "name": NAMES.get(a, ""), "values": vals, "picked": pick,
                                     "message": f"{a} {NAMES.get(a, '')}: " + " / ".join(f"{k} {v}" for k, v in vals.items())
                                                + "。Excel の写し間違いかもしれません。どれを使うか選ぶまで書きません。"})
    # 人が選んだ値で置き換える（'調整用' など元の層の名前で選ぶ）
    if choose:
        byaddr = {r["addr"]: r for r in out["rows"]}
        for c in out["conflicts"]:
            pk = c["picked"]
            if pk in c["values"] and c["addr"] in byaddr:
                byaddr[c["addr"]]["value"] = c["values"][pk]
                byaddr[c["addr"]]["source"] = pk
    # 空欄（1台ごとに決める値）
    seen = set(merged)
    for sh in [x for x in (dd, adj, tab) if x]:              # 空欄は提出用の表にだけあることも多い
        for a, label in sh.get("blank", []):
            if a not in seen and a not in {b["addr"] for b in out["blanks"]}:
                out["blanks"].append({"addr": a, "name": label})
    for k, sh in slot.items():
        if k.startswith(ROLE_SPINDLE):
            out["spindle"] = dict(sh["values"])
    if machine_2165 is not None and "2165" in {r["addr"] for r in out["rows"]}:
        v = next(r["value"] for r in out["rows"] if r["addr"] == "2165")
        if str(v) != str(machine_2165):
            out["conflicts"].append({"addr": "2165", "name": NAMES["2165"], "values": {"表": v, "機械": str(machine_2165)},
                                     "picked": None, "machine": True,
                                     "message": f"表の 2165={v} と、つないだ機械の軸の 2165={machine_2165} が違います（アンプが合いません）。書きません。"})
    unresolved = [c for c in out["conflicts"] if not c.get("picked") or c.get("machine")]
    out["can_write"] = bool(out["rows"]) and not unresolved
    return out


# ---- 画面へ渡す形（段3の橋。gui.py の _custom_item が受け取る「索引レコード」の形） ----------
AMP_BY_2165 = {"25": "20A", "45": "40A", "85": "80A", "165": "160A", "365": "360A"}


def _is_dis_b(motor) -> bool:
    return bool(re.search(r"DIS[^\n]*?-\s*B\b", str(motor or ""), re.I))


# 型式ごとに、DD駆動の号機が表で決まっている物（ゆうさんの表 生産課FANUC制御装置 2025.12.1 の「D.D.モーター仕様」）。
# 表に載る号機だけに合わせる（82号機は RTT-112 の欄に無い）。ここに無い型式は絞らない。
DD_UNITS_BY_MODEL = {"RTT112": ("18", "22", "23", "31"), "RTT113": ("18", "22", "23", "31")}


def dd_units_for(model):
    """型式（RTT-112,JB など）の表のDD駆動の号機。表に無い型式は None（絞らない）。"""
    return DD_UNITS_BY_MODEL.get(model_base(model))


def _cnc_family(x) -> str:
    """CNCの系統: 30i・31i・32i・35i（-B・Plus 含む）は同じ系統 "30"。0i は "0"（英字の O で書かれても同じ）。分からなければ ""。"""
    t = re.sub(r"[\s\-_]", "", str(x or "")).upper()
    t = re.sub(r"^O(?=I)", "0", t)
    m = re.match(r"^(\d+)I", t)
    if not m:
        return ""
    return "30" if m.group(1) in ("30", "31", "32", "35") else m.group(1)


def cnc_matches(table_cnc, unit_cnc) -> bool:
    """表のCNC名（0i-D・31iM・30i）と、制御装置マスタの号機のCNC名（0i-MD・31i-MA・35i-MB）が同じ系統か。
    系統で見る（30i・31i・32i・35i は同じ。0i は 0i）。表側が空・読めない時は True（絞らない）。
    号機側の CNC が空・読めない時は False（どの系統か分からない号機は、DD の候補に残さない）。"""
    a = _cnc_family(table_cnc)
    if not a:
        return True
    return a == _cnc_family(unit_cnc)


def capacity_from_2165(v) -> str:
    """表の 2165（アンプの最大電流）→ 容量。45→40A 85→80A 165→160A。知らない値は ""（推定しない）。"""
    return AMP_BY_2165.get(str(v).strip().split(".")[0], "")


def axis_record(prod, axis, choose=None, machine_2165=None) -> dict:
    """製品の1軸 → 画面の候補1件（gui の _custom_item に渡す索引レコードの形）。
    values は重ねた結果（plan_axis）。食い違いが残る間は blocked に理由を入れる。"""
    plan = plan_axis(prod, axis, choose=choose, machine_2165=machine_2165)
    slot = (prod.get("axes") or {}).get(axis) or {}
    main = slot.get(ROLE_TABLE) or slot.get(ROLE_ADJUST) or next(iter(slot.values()), {})
    dd_sheet = slot.get(ROLE_DD)
    values = {r["addr"]: r["value"] for r in plan["rows"]}
    cap = capacity_from_2165(values.get("2165", "")) if values.get("2165") else ""
    kinds = []
    if dd_sheet:
        kinds.append(f"DD初期設定{dd_sheet['n']}件")
    adj = slot.get(ROLE_ADJUST)
    kinds.append(f"調整用{adj['n']}件" if adj else f"表{(slot.get(ROLE_TABLE) or {}).get('n', 0)}件")
    bits = ["＋".join(kinds)]
    if plan["diffs"]:
        bits.append(f"提出用と違う番地 {len(plan['diffs'])}件")
    if plan["blanks"]:
        bits.append(f"1台ごとに決める値 {len(plan['blanks'])}件（書きません）")
    if plan["spindle"]:
        bits.append("主軸として使う時の値あり（書きません）")
    name = Path(prod.get("name", "")).stem
    if prod.get("date"):
        name = f"{name}（{prod['date'][:4]}-{prod['date'][4:6]}-{prod['date'][6:]}）"
    return {"model": prod.get("model", ""), "kind": axis, "motor": main.get("motor_name") or main.get("motor", ""),
            "dd": "1" if any(sh.get("dd") for sh in slot.values()) else "", "cnc": main.get("cnc", ""), "volt": main.get("volt", "") or (dd_sheet or {}).get("volt", ""), "gear": main.get("gear", ""),
            "name": name, "sheet": "／".join(bits), "path": prod.get("path", ""),
            "values": values, "capacity_2165": cap,
            "blocked": ([c["message"] for c in plan["conflicts"] if not c.get("picked") or c.get("machine")]
                        + (["DiS-B のモーターに、0i 用の表は使えません（0i-MD の号機では、なめらか補正が入りません）。"
                            "35i の号機には、31iM 用の表を選んでください。（ゆうさん確定 12-19）"]
                           if _is_dis_b(main.get("motor_name") or main.get("motor", "")) and _cnc_family(main.get("cnc", "")) == "0" else [])),
            "tk": {"path": prod.get("path", ""), "axis": axis, "internal": prod.get("internal", False),
                   "no_submit": prod.get("no_submit", False), "conflicts": plan["conflicts"],
                   "sources": {r["addr"]: r["source"] for r in plan["rows"]}, "choose": dict(choose or {})}}
