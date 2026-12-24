# -*- coding: utf-8 -*-
"""受注伝票番号(Seiban)起点の「かんたん作成」ロジック（GUI非依存・単体試験可）。

流れ:
  1. Seiban から製品データフォルダの傾斜(T)・回転(R)ファイルを探す。
  2. 見つかった製品.prm の中身から、型式・必要容量・モーター等を読む。
  3. 必要容量から「作れる制御装置（号機）」を絞り、各軸の割り当てを提案する。
これを ParamWizardDialog から呼んで、Seiban→何を作るか→どの制御装置か→作成、を導く。
"""

import csv
import io
import os
import re
from pathlib import Path

from . import prm_format, fanuc_param

# 頭文字 → 種別（出力ファイル名と同じ規則: T=傾斜, R=回転）
# パラメータファイルの拡張子。機械へ渡すのは .DAT（実機が出力する形式）だが、
# 従来の .prm / .txt も引き続き探せるようにする。
PARAM_EXTS = (".prm", ".txt", ".dat")

PREFIX_KIND = {"T": "傾斜", "R": "回転"}
KIND_PREFIX = {"傾斜": "T", "回転": "R"}
_CAP_NUMS = ("20", "40", "80", "160")


def find_seiban_files(folder, seiban) -> list:
    """製品データフォルダから Seiban に対応する傾斜(T)/回転(R)ファイルを探す。

    ファイル名の頭文字 T/R＋Seiban で判別する（出力名 <頭文字><Seiban>.prm と同じ規則）。
    戻り値: [{"kind": 傾斜/回転, "prefix": T/R, "path": str, "name": str}, ...]（T,Rの順）。
    """
    s = str(seiban or "").strip()
    if not s or not folder or not Path(folder).is_dir():
        return []
    # 共有サーバのフォルダは1万件を超える（15,741件・2026-11-24）。1件ずつ stat して調べると
    # 約29秒かかるので、名前だけで先に絞る（os.scandir は名前を一覧と一緒に返す）。
    # 絞る条件は従来と同じ: 頭文字 T/R の「直後」に Seiban が続く名前・拡張子が PARAM_EXTS。
    want = s.upper()
    cands = []
    with os.scandir(folder) as it:
        for e in it:
            name = e.name
            stem, dot, ext = name.rpartition(".")
            if not dot:
                stem, ext = name, ""
            stem_u = stem.upper()
            if ("." + ext.lower()) not in PARAM_EXTS:
                continue
            if stem_u[:1] not in ("T", "R") or not stem_u[1:].startswith(want):
                continue
            cands.append((name, e))
    found = {}
    for name, e in sorted(cands, key=lambda t: t[0]):
        # 名前が合うものだけ、ファイルか確かめる（フォルダ名が .prm のとき等）
        try:
            if not e.is_file():
                continue
        except OSError:
            continue
        prefix = name[:1].upper()
        if prefix not in found:
            found[prefix] = {"kind": PREFIX_KIND[prefix], "prefix": prefix,
                             "path": str(Path(folder) / name), "name": name}
    return [found[k] for k in ("T", "R") if k in found]


def derive_capacity(amp_model: str = "", motor_model: str = "") -> str:
    """アンプ型式（必要ならモーター型式）から必要容量(20A/40A/80A/160A)を推定する。

    確実に読めたときだけ容量を返す（読めなければ "" ＝ 手で選ぶフォールバック）。
    例: 'αiSV 40' / 'βiSV 80' / 'SVM 160' / 単独の '160' → 容量。
    """
    for src in (amp_model, motor_model):
        s = str(src or "")
        if not s:
            continue
        # 単独トークンの 20/40/80/160（語境界）を最優先で拾う
        for n in sorted(_CAP_NUMS, key=len, reverse=True):
            if re.search(rf"(?<!\d){n}(?!\d)", s):
                return f"{n}A"
    return ""


def _normkey(s) -> str:
    """対応表の照合キー正規化（大文字・記号/空白除去）。"""
    return re.sub(r"[\s\-_/.]", "", str(s or "")).upper()


_MCAP_ALIASES = {
    "model": ("モーター型式", "モータ型式", "モーター", "モータ", "motor model", "motor"),
    "number": ("モーター番号", "モータ番号", "motor number", "motor no", "number"),
    "motor_id": ("モーターid", "モータid", "2020", "motor id", "id"),
    "capacity": ("容量", "アンプ容量", "必要容量", "capacity", "amp"),
}


def _mcap_header(name):
    key = (name or "").strip().lower()
    for canon, aliases in _MCAP_ALIASES.items():
        if key in (a.lower() for a in aliases):
            return canon
    return key


def parse_motor_caps(text: str) -> dict:
    """モーター→容量 対応表CSV → {"by_no":{}, "by_model":{}, "by_id":{}}（正規化キー）。

    列: モーター型式 / モーター番号 / モーターID(2020) / 容量。空容量の行は無視。
    """
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return {"by_no": {}, "by_model": {}, "by_id": {}}
    header = [_mcap_header(c) for c in rows[0]]
    idx = {n: header.index(n) for n in set(header) if n in _MCAP_ALIASES}
    out = {"by_no": {}, "by_model": {}, "by_id": {}}

    def cell(row, name):
        i = idx.get(name)
        return row[i].strip() if i is not None and i < len(row) else ""

    for row in rows[1:]:
        if not any(c.strip() for c in row):
            continue
        cap = _norm_cap_text(cell(row, "capacity"))
        if not cap:
            continue
        if cell(row, "number"):
            out["by_no"][_normkey(cell(row, "number"))] = cap
        if cell(row, "model"):
            out["by_model"][_normkey(cell(row, "model"))] = cap
        if cell(row, "motor_id"):
            out["by_id"][_normkey(cell(row, "motor_id"))] = cap
    return out


def _norm_cap_text(cap) -> str:
    s = str(cap or "").strip().upper().replace("Ａ", "A")
    if not s:
        return ""
    if s.endswith("A"):
        s = s[:-1]
    s = s.strip()
    return f"{s}A" if s else ""


def load_motor_caps(path) -> dict:
    """モーター→容量 対応表を読む（cp932/UTF-8両対応）。無ければ空の辞書。"""
    if not path or not Path(path).exists():
        return {"by_no": {}, "by_model": {}, "by_id": {}}
    raw = Path(path).read_bytes()
    for enc in ("cp932", "utf-8-sig", "utf-8"):
        try:
            t = parse_motor_caps(raw.decode(enc, errors="strict"))
        except Exception:
            continue
        if any(t.values()):
            return t
    return parse_motor_caps(raw.decode("cp932", errors="replace"))


def load_motor_table(path) -> dict:
    """モーター番号表（マスタ/モーター番号表.csv）→ {番号(2020の値): {"model","cap","alias"}}。無ければ空。

    列: モーター番号,モーター型式,容量,別名,出典件数（製品データから作った表。人が直してよい）。
    """
    out = {}
    if not path or not Path(path).exists():
        return out
    raw = Path(path).read_bytes()
    text = None
    for enc in ("utf-8-sig", "cp932"):
        try:
            text = raw.decode(enc, errors="strict")
            break
        except Exception:
            continue
    if text is None:
        return out
    for row in csv.DictReader(io.StringIO(text)):
        no = (row.get("モーター番号") or "").strip()
        if not no or no.startswith("#"):
            continue
        out[no.lstrip("0") or "0"] = {
            "model": (row.get("モーター型式") or "").strip(),
            "cap": _norm_cap_text((row.get("容量") or "").strip()) if (row.get("容量") or "").strip() else "",
            "alias": (row.get("別名") or "").strip()}
    _overlay_alpha_id(out, Path(path).with_name(ALPHA_ID_CSV))
    return out


ALPHA_ID_CSV = "αiD_モーターID_2165.csv"            # サーボ説明書 B-65270JA（p.12〜58）のモーターごとの標準 2165
_AMP_BY_2165 = {"10": "10A", "25": "20A", "45": "40A", "85": "80A", "165": "160A"}   # 設定 amp_current_map の逆（10 はデータ）


# 2165（アンプの最大電流）の値のうち、400V の表にだけ / 200V の表にだけ出る物（B-65270JA で数えた。25・45・85・365 は両方にある）
_ONLY_400V_2165 = {"10", "185", "545"}
_ONLY_200V_2165 = {"4", "165"}


def machine_voltage(axes, csv_path=None):
    """機械から読んだ軸ごとの 2020（モーター番号）・2165 から、アンプ・モーターの電圧（200V/400V）を決める。
    戻り値 (電圧 '' / '200V' / '400V', 理由の文)。決められない・食い違うときは ''。
    根拠は2つ: ①2020 が αi-D の表（B-65270JA）で1つの電圧にだけ当たる ②2165 が 400V専用(10・185・545)／200V専用(4・165)。
    25・45・85 だけの機械は、2165 では分からない（2020 だけが頼り）。2020 の番号の意味は -D 世代のサーボソフトの時だけ表どおり。"""
    by_id = {}
    try:
        path = Path(csv_path) if csv_path else _default_alpha_d_csv()
        with open(path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                no = (r.get("モーターID(2020)") or "").strip().lstrip("0")
                v = (r.get("電圧") or "").strip().upper()
                if no and v:
                    by_id.setdefault(no, set()).add(v)
    except Exception:
        by_id = {}
    votes, notes = set(), []
    for k, ax in sorted((axes or {}).items()):
        mid = str((ax or {}).get("motor_id") or "").strip().lstrip("0")
        amr = str((ax or {}).get("amr") or "").strip().split(".")[0]
        if mid and mid != "0" and len(by_id.get(mid, ())) == 1:
            v = next(iter(by_id[mid]))
            votes.add(v)
            notes.append(f"軸{k}: モーター番号{mid}→{v}")
        if amr in _ONLY_400V_2165:
            votes.add("400V"); notes.append(f"軸{k}: 2165={amr}→400V")
        elif amr in _ONLY_200V_2165:
            votes.add("200V"); notes.append(f"軸{k}: 2165={amr}→200V")
    if len(votes) == 1:
        return next(iter(votes)), "／".join(notes)
    if len(votes) > 1:
        return "", "電圧が混ざっています: " + "／".join(notes)
    return "", ""


def _model_key(m):
    return re.sub(r"[\s\-_]", "", str(m or "")).upper().replace("Α", "A")


def _overlay_alpha_id(table, path):
    """αi-D のモーターの容量を、サーボ説明書の標準 2165 で直す（番号表の容量が説明書と食い違う -D が74型式あった）。
    ・同じ番号で型式が一致する行: 容量を説明書の 2165 から決める（"cap_src" に出どころを入れる）。
    ・番号表に無い番号: 説明書の行を足す。番号が重なる（古いモーターと同じ番号）行は、番号表の型式を優先して触らない。
    2165 が 10・25・45・85・165 以外（例 4・365）の行は容量にしない。"""
    try:
        if not Path(path).exists():
            return
        with open(path, newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
    except Exception:
        return
    for r in rows:
        no = (r.get("モーターID(2020)") or "").strip().lstrip("0")
        cap = _AMP_BY_2165.get((r.get("2165") or "").strip(), "")
        if not no:
            continue
        cur = table.get(no)
        if cur is None:
            table[no] = {"model": (r.get("型式") or "").strip(), "cap": cap, "alias": "", "cap_src": "B-65270JA"}
        elif _model_key(cur.get("model")) == _model_key(r.get("型式")) and cap:
            cur["cap"] = cap
            cur["cap_src"] = "B-65270JA"


def motor_info(table: dict, motor_id) -> dict:
    """モーター番号（2020 の値）→ {"model","cap","alias"}。表に無ければ {}。"""
    key = str(motor_id or "").strip()
    return dict((table or {}).get(key.lstrip("0") or "0") or {}) if key else {}


def capacity_for_motor(table: dict, motor_no="", motor_model="", motor_id="") -> str:
    """モーター→容量 対応表から容量を引く（番号→ID→型式の順で照合）。無ければ ""。"""
    if not table:
        return ""
    for key, val in (("by_no", motor_no), ("by_id", motor_id), ("by_model", motor_model)):
        if val:
            cap = table.get(key, {}).get(_normkey(val))
            if cap:
                return cap
    return ""


def is_hv(motor_model: str) -> bool:
    """モーター型式に HV（High Voltage＝400V）の記載があれば True。"""
    return "HV" in str(motor_model or "").upper()


def is_d_motor(motor_model: str) -> bool:
    """型式の末尾が -D（-D駆動のモーター。例 αiF12/4000-D・αiF8/3000 HV-D）なら True。
    DD(DiS)モーターは別物なので False。2026-11-24 利用者「-D付はD駆動の事」。"""
    s = str(motor_model or "").strip()
    return bool(re.search(r"-\s*D$", s, re.I)) and not is_dd_motor(s)


def is_b_motor(motor_model: str) -> bool:
    """型式の末尾が -B（αi-B世代のモーター。HV-B 含む）なら True。-Dは別（is_d_motor）。
    番号表では -B は無印と同じ番号の別名だが、型式に -B と**明示**されたときだけ判定する。"""
    return bool(re.search(r"-\s*B$", str(motor_model or "").strip(), re.I))


def only_ib_generation(cands: list) -> list:
    """CNCユニットが 30i/31i/32i/35i 系（31i-MA・35i-MB など）の号機だけに絞る。
    0i-MD・18i は入らない。2026-11-24 利用者「-Bは31iとか決まってる」。"""
    pat = re.compile(r"^\s*(30|31|32|35)i", re.I)
    return [ca for ca in cands if pat.search(str(getattr(ca[0], "cnc", "") or ""))]


def is_battery_less(motor_det: str) -> bool:
    """製品データの「Motor Detector」が バッテリーレス（αiA4000BL・αiA4000BL-D など、BL が付く）なら True。"""
    return bool(re.search(r"\d\s*BL(\b|-|$)", str(motor_det or "").strip(), re.I))


def battery_less_ok(cell, models=(), voltage="") -> bool:
    """マスタの「バッテリーレス」欄で、この製品を載せてよいか。
    欄が ○ で始まれば対応。「○ RTT-215,AB専用」のように「専用」が付くときは、その型式の製品だけ（型式は , や / で並べてよい）。
    「○ 400V専用」は 400V の製品だけ。"""
    c = str(cell or "").strip()
    if not c or c[0] not in "○〇◯Oo":
        return False
    mark = "専用" if "専用" in c else ("のみ" if "のみ" in c else "")
    if not mark:
        return True
    cond = c.split(mark)[0].lstrip("○〇◯Oo").strip()
    if re.fullmatch(r"\d{3}V", cond.upper()):
        return str(voltage or "").upper() == cond.upper()
    norm = lambda x: re.sub(r"[\s\-_]", "", str(x or "")).upper()
    names = [n for n in re.split(r"[／/、]|\s+(?=RT|RW|RH|TW)", cond) if n.strip()]
    out = []
    for n in names:                                   # 「RTT-311,312」→ RTT-311 と RTT-312（カンマの後ろが数字だけなら別の型式）
        m2 = re.fullmatch(r"\s*([A-Za-z]+-)(\d+),(\d+)\s*", n)
        out += [m2.group(1) + m2.group(2), m2.group(1) + m2.group(3)] if m2 else [n]
    return any(norm(m).startswith(norm(n)) for n in out for m in models if norm(m))


def only_battery_less(cands: list, all_controllers: list, models=(), voltage="") -> tuple:
    """バッテリーレスの製品は、マスタの「バッテリーレス」欄が ○ の号機だけに絞る（「専用」の条件つきは型式・電圧を見る）。
    マスタに ○ の号機が1台も無くても絞る（一覧は空になり、画面が「対応の号機が登録されていません」と出す）。
    戻り値 (候補, 絞ったか)。"""
    return [ca for ca in cands if battery_less_ok(getattr(ca[0], "bl", ""), models, voltage)], True


def only_brake_release(cands: list, all_controllers: list) -> tuple:
    """ブレーキ付きのモーターは、マスタの「ブレーキ解除」が ○ の号機だけに絞る。
    ○ が1台も無い間（まだ分かっていない）は絞れない → (候補, False)。号機を選んだ時の確かめの帯で守る。"""
    yes = ("○", "〇", "◯", "O", "o")
    if not any(str(getattr(c, "brake", "") or "").strip()[:1] in yes and str(getattr(c, "brake", "") or "").strip()
               for c in all_controllers):
        return cands, False
    return [ca for ca in cands if str(getattr(ca[0], "brake", "") or "").strip()[:1] in yes
            and str(getattr(ca[0], "brake", "") or "").strip()], True


def is_dis_b(motor_model: str) -> bool:
    """DD モーターの DiS-B（末尾が -B の DiS）なら True。DiS（-B なし）は False。"""
    return is_dd_motor(motor_model) and bool(re.search(r"DIS[^\n]*?-\s*B\b", str(motor_model or ""), re.I))


SMOOTH_SERIES = ("90J7",)      # なめらか補正（DiS-B に要る）が入るサーボソフトの系列。根拠: 生産課FANUC制御装置の表（なめらか補正 ○ は 32〜35号機＝90J7）


def servo_has_smooth(servo: str) -> bool:
    """SERVO 欄が、なめらか補正の入る系列（90J7）か。"""
    t = str(servo or "").strip().upper()
    return any(t.startswith(x) for x in SMOOTH_SERIES)


servo_is_90j0 = servo_has_smooth      # 古い名前（呼び出しが残っていても動くように）


def only_dis_b(cands: list, voltage: str = "") -> list:
    """DiS-B の製品は、なめらか補正の入る号機（SERVO が 90J7 系列）だけに絞る。voltage（製品の電圧 "400V" 等）と
    同じ電圧の号機を先に並べる（400V の DiS-B は 400V の号機が先。cands は [(controller, 軸...)]）。"""
    keep = [ca for ca in cands if servo_has_smooth(getattr(ca[0], "servo", ""))]
    v = re.sub(r"\D", "", str(voltage or ""))
    if v:
        keep.sort(key=lambda ca: 0 if re.sub(r"\D", "", str(getattr(ca[0], "voltage", ""))) == v else 1)
    return keep


def only_model_ok(ctl, models=()) -> bool:
    """専用機（マスタの「専用型式」に型式が入っている号機）は、その型式の製品だけ載せてよい。欄が空ならどの型式でも True。
    型式は , や / で並べてよい（「RTT-311,312」→ RTT-311 と RTT-312）。製品の型式が分からない（空）ときは外す（専用機に別の製品を載せない）。"""
    cell = str(getattr(ctl, "only", "") or "").strip()
    if not cell:
        return True
    return battery_less_ok("○ " + cell + "専用", models, "")


def only_d_drive(cands: list) -> list:
    """制御装置マスタの「-D駆動」が ○ の号機だけに絞る（cands は [(controller, 軸...)]）。"""
    return [ca for ca in cands if str(getattr(ca[0], "d_drive", "") or "").strip()[:1] in ("○", "〇", "◯", "O", "o")]


def is_dd_motor(motor_model: str) -> bool:
    """DDモーター(直駆動 DiS系)なら True。番手＝トルクで αiS の出力番手とは別物。"""
    norm = re.sub(r"[\s\-_]", "", str(motor_model or "")).upper()
    return "DIS" in norm or norm.startswith("DD")


def detect_system(text: str, motor: str = "", amp: str = "") -> str:
    """製品データの制御系統を推定する: 'FANUC' / '三菱' / '安川/TPC' / '不明'。

    モーター型式・アンプ型式・パラメータ番号から判定。今はFANUCだけ作成対応なので、
    非FANUCを早めに弾く（FANUCのBASICへ適用しないため）の判定に使う。
    """
    t = text or ""
    if not motor:
        mm = re.search(r"^Motor Model=(.*)$", t, re.M)
        motor = mm.group(1).strip() if mm else ""
    if not amp:
        am = re.search(r"^Servo Amp Model=(.*)$", t, re.M)
        amp = am.group(1).strip() if am else ""
    mu = str(motor or "").upper()
    au = str(amp or "").upper()
    # 三菱(MELDAS): アンプ MDS〜 / モーター HG・HF・HC・HA〜
    if au.startswith("MDS") or mu.startswith(("HG", "HF", "HC", "HA")):
        return "三菱"
    # 安川/TPC: モーター SGM〜・TPC / Pナンバー(P100/P110等)パラメータ
    if mu.startswith("SGM") or "TPC" in mu or re.search(r'"P1[0-9]0"', t):
        return "安川/TPC"
    # FANUC: αi/α モーター、または代表パラメータ番号(1815/2020/2165)を持つ
    if ("α" in str(motor or "")) or re.search(r'"0?(?:1815|2020|2165|1825)"', t):
        return "FANUC"
    # 補助: ヘッダ PrintForm（1/5=FANUC, 20=三菱, 33/34=安川TPC）
    pf = re.search(r"^PrintForm=(\d+)", t, re.M)
    if pf:
        n = int(pf.group(1))
        if n == 20:
            return "三菱"
        if n in (33, 34):
            return "安川/TPC"
        if n in (1, 5):
            return "FANUC"
    return "不明"


def is_fanuc_product(text: str, motor: str = "", amp: str = "") -> bool:
    return detect_system(text, motor, amp) == "FANUC"


def motor_voltage(motor_model: str) -> str:
    """モーター型式から電源電圧を返す。HV記載→'400V'、型式があれば'200V'、無ければ''。"""
    s = str(motor_model or "").strip()
    if not s:
        return ""
    return "400V" if is_hv(s) else "200V"




_ALPHA_D_CAPS = None


def alpha_d_capacity(motor_model: str, csv_path=None):
    """末尾 -D のモーター型式 → サーボ説明書（B-65270JA）の標準 2165 から出したアンプ容量。
    「(40A)」などアンプ区分の付いた行は除き、標準の行の 2165 が1つに決まらないとき・載っていないときは None（呼び出し側が従来の番手の表を使う）。"""
    global _ALPHA_D_CAPS
    if csv_path is not None or _ALPHA_D_CAPS is None:
        caps = {}
        try:
            path = Path(csv_path) if csv_path else _default_alpha_d_csv()
            with open(path, newline="", encoding="utf-8-sig") as f:
                for r in csv.DictReader(f):
                    if (r.get("アンプ区分") or "").strip():     # 「(40A)」などの付いた行は、別のアンプ用の番号。標準の行だけ使う
                        continue
                    k = _model_key(r.get("型式"))
                    c = _AMP_BY_2165.get((r.get("2165") or "").strip(), "")
                    caps.setdefault(k, set()).add(c)
        except Exception:
            caps = {}
        if csv_path is not None:
            return _alpha_d_lookup(caps, motor_model)
        _ALPHA_D_CAPS = caps
    return _alpha_d_lookup(_ALPHA_D_CAPS, motor_model)


def _alpha_d_lookup(caps, motor_model):
    got = caps.get(_model_key(motor_model))
    if got and len(got) == 1 and "" not in got:
        return next(iter(got))
    return None


def _default_alpha_d_csv():
    from . import settings as _st
    p = _st.app_dir() / "マスタ" / ALPHA_ID_CSV
    return p if p.exists() else Path(__file__).resolve().parent.parent / "マスタ" / ALPHA_ID_CSV


def standard_capacity(motor_model: str) -> str:
    """モーター型式 → アンプ容量（資料に載っているものだけ）。分からなければ ""（画面は「容量不明」）。

    載っているもの: 末尾 -D のモーター（サーボ説明書 B-65270JA の標準 2165。`alpha_d_capacity`）。
    2026-12-12 利用者: 番手から決める推定（αiS/αiF の 2,4→20A など）はやめる。αiF4/5000 を 20A と出したが、
    29号機の 2165 は 45（40A）だった。推定で容量を出し、その容量で軸を選ぶと、書く軸を間違える。
    「分からないなら分からないで正直に」。容量は製品データのアンプ・モーター容量マスタ・機械の 2165 で決める。
    """
    s = str(motor_model or "")
    if is_dd_motor(s):
        return ""
    if is_d_motor(s):
        return alpha_d_capacity(s) or ""
    return ""


def product_capacity(amp_model="", motor="", motor_no="", motor_id="", motor_caps=None):
    """製品の必要容量と、その出どころ（アンプ／対応表／標準／''）。
    決め方（優先順）: ①Servo Amp Model（データに明記）→ ②モーター→容量 対応表
    （ユーザー上書き・例外用）→ ③モーター型式の番手から標準組合せで自動判定。
    受注番号で探すとき（read_product_meta）と型式で探すとき（product_search）で同じ決め方にする。"""
    cap = derive_capacity(amp_model)
    if cap:
        return cap, "アンプ"
    if motor_caps:
        cap = capacity_for_motor(motor_caps, motor_no, motor, motor_id)
        if cap:
            return cap, "対応表"
    cap = standard_capacity(motor)
    if cap:
        return cap, "標準"
    try:                                           # 容量の表（根拠のある値・利用者が足した値。motor_capacity）
        from . import motor_capacity
        cap, _why = motor_capacity.capacity_for(motor_id, motor)
    except Exception:
        cap = ""
    return (cap, "容量表") if cap else ("", "")


def read_product_meta(text: str, *, kind="", motor_caps=None) -> dict:
    """製品データ(.prm)の付加情報を読む。ヘッダ＋CSV形式（System Version=…）専用。

    戻り値 dict: model, kind(傾斜/回転), capacity(推定), amp_model, motor, motor_no,
    gear, direction, sep_detector, mode_hint(フル/セミ/'')。
    N形式（実機ネイティブ）はヘッダが無いので最小限（kind は引数のものを使う）。
    """
    meta = {"model": "", "kind": kind, "capacity": "", "capacity_src": "",
            "voltage": "", "system": "", "amp_model": "", "motor": "", "motor_no": "",
            "motor_id": "", "gear": "", "direction": "", "sep_detector": "", "motor_det": "",
            "mode_hint": ""}
    if not text:
        return meta
    if fanuc_param.looks_like_fanuc_prm(text):
        # N#####Q1…はFANUC実機ネイティブ形式そのもの。ヘッダが無く型式・モーター
        # は不明だが、系統は FANUC として扱う（""のままだと かんたん作成が
        # 「FANUC以外」と誤ブロックしてしまう）。容量は空＝手動選択になる。
        meta["system"] = "FANUC"
        return meta
    try:
        doc = prm_format.parse_prm(text)
    except Exception:
        return meta
    g = lambda k: prm_format.header_get(doc, k, "").strip()
    meta["model"] = g("Model")
    axis = g("Axis").upper()
    if axis in PREFIX_KIND:
        meta["kind"] = PREFIX_KIND[axis]      # 中身の Axis 欄を優先
    meta["amp_model"] = g("Servo Amp Model")
    meta["motor"] = g("Motor Model")
    meta["motor_no"] = g("Motor Number")
    meta["gear"] = g("Gear Rate").lstrip("'")
    meta["direction"] = g("Direction")
    meta["sep_detector"] = g("Separate Detector")
    meta["motor_det"] = g("Motor Detector")
    try:                                       # パラメータ2020＝モーター型式ID
        meta["motor_id"] = (prm_format.param_value(doc, "2020") or "").strip()
    except Exception:
        meta["motor_id"] = ""
    try:                                       # パラメータ2165＝アンプの最大電流（モーター番号表への自動追加に使う）
        meta["amr"] = (prm_format.param_value(doc, "2165") or "").strip()
    except Exception:
        meta["amr"] = ""
    meta["capacity"], meta["capacity_src"] = product_capacity(
        meta["amp_model"], meta["motor"], meta["motor_no"], meta["motor_id"], motor_caps)
    meta["voltage"] = motor_voltage(meta["motor"])    # HV記載→400V
    meta["system"] = detect_system(text, meta["motor"], meta["amp_model"])
    # 別置検出器が入っていればフルクロの手がかり（最終判定は 1815）
    meta["mode_hint"] = "フル" if meta["sep_detector"] else ""
    return meta


def assign_axes(controller, needs: list):
    """1つの制御装置で needs（容量のリスト）に軸を割り当てられるか試す。

    needs: 作りたい軸ぶんの容量文字列 ["160A","160A"] 等（不明は ""）。
    戻り値: 割り当て [軸文字, ...]（needs と同順）。割り当て不可なら None。
    容量指定のある need を先に確定し、残り（"")は空いている軸へ。
    """
    avail = list(controller.axes())          # 実装されている軸 [X,Y,...]
    order = sorted(range(len(needs)), key=lambda i: 0 if needs[i] else 1)
    out = [None] * len(needs)
    for i in order:
        cap = needs[i]
        pick = None
        for a in avail:
            if (not cap) or controller.caps.get(a) == cap:
                pick = a
                break
        if pick is None:
            return None
        out[i] = pick
        avail.remove(pick)
    return out


def controller_voltage(controller) -> str:
    """制御装置マスタの電圧表記を正規化（'AV400V'→'400V', 'AC200V'→'200V'）。不明は ''。"""
    v = str(getattr(controller, "voltage", "") or "").upper()
    if "400" in v:
        return "400V"
    if "200" in v:
        return "200V"
    return ""


def capable_controllers(controllers, needs: list, voltage: str = "", convert: bool = False) -> list:
    """needs（作りたい軸ぶんの容量）を満たせる制御装置と軸割り当てを返す。

    voltage を指定すると、電圧の合う号機だけに絞る（400V製品は400V号機のみ等）。
    号機の電圧が不明（空欄）なら除外しない。戻り値 [(controller,[軸文字,...]),...]。
    needs が空なら（電圧フィルタは効かせつつ）全件。
    convert=True のときは、電圧が違う号機も外さず、容量を読み替えて探す
    （400V 40A の製品は 200V 号機では 80A の軸。`equivalent_cap`）。読み替えられない号機だけ外す。
    """
    pool = controllers
    if voltage and not convert:
        pool = [c for c in controllers
                if controller_voltage(c) in ("", voltage)]
    if not needs:
        return [(c, []) for c in pool]
    out = []
    for c in pool:
        cv = controller_voltage(c)
        if voltage == "200V" and cv == "400V":
            continue                                    # 200V のモーターは 400V の号機に付けない（付けると壊れる）。逆（400V品→200V機）だけ読み替える
        use = needs
        if convert and voltage and cv and cv != voltage:
            use = [equivalent_cap(n, voltage, cv) if n else "" for n in needs]
            if any(n == "" and o for n, o in zip(use, needs)):
                continue
        asg = assign_axes(c, use)
        if asg is not None:
            out.append((c, asg))
    return out



def expand_axis_ties(cands):
    """同じ容量の軸が複数ある号機は、軸の割り当て違いを別々の候補に分ける（1つに決まる号機はそのまま・増やさない）。
    人が「つなぐ軸」を1回選べるようにするため。今までは黙って若い番号の軸にしていた（2026-12-24 ゆうさん「繋ぐ前に軸選択」）。
    最初に出すのは今までの割り当て（若い順）。2つの製品が同じ軸にならない。"""
    import itertools
    out, seen = [], set()
    for c, asg in cands:
        opts = []
        for a in asg:
            cap = c.caps.get(a)
            same = [x for x in c.axes() if c.caps.get(x) == cap] if cap else [a]
            opts.append([a] + [x for x in same if x != a])
        for combo in itertools.product(*opts):
            if len(set(combo)) != len(combo):
                continue
            key = (id(c), combo)
            if key not in seen:
                seen.add(key)
                out.append((c, list(combo)))
    return out


def excluded_controllers(controllers, needs: list, voltage: str = "", convert: bool = False) -> list:
    """`capable_controllers` が外した号機と、外した理由。戻り値 [(controller, 理由の1行), ...]。

    判定は `capable_controllers` と同じ決め方（理由を足すだけ。絞り込みの結果は変えない）。
    """
    kept = {id(c) for c, _a in capable_controllers(controllers, needs, voltage, convert)}
    out = []
    for c in controllers:
        if id(c) in kept:
            continue
        cv = controller_voltage(c)
        if voltage and not convert and cv not in ("", voltage):
            out.append((c, f"電圧が違います（製品 {voltage}・号機 {cv}）"))
        elif voltage == "200V" and cv == "400V":
            out.append((c, "200Vのモーターは400Vの号機に付けると壊れます"))
        elif convert and voltage and cv and cv != voltage and any(
                (not equivalent_cap(n, voltage, cv)) and n for n in needs):
            out.append((c, f"容量を{cv}に読み替えられません（{voltage}→{cv}）"))
        else:
            use = needs
            if convert and voltage and cv and cv != voltage:
                use = [equivalent_cap(n, voltage, cv) if n else "" for n in needs]
            have = "・".join(f"{a}:{c.caps.get(a, '')}" for a in c.axes()) or "軸の容量が空欄"
            out.append((c, f"必要な容量 {'・'.join(u for u in use if u) or '—'} の軸がありません（この号機は {have}）"))
    return out


def equivalent_cap(cap: str, from_v: str, to_v: str) -> str:
    """電力が同じ400V⇔200Vのアンプ容量の読み替え（400Vの電流は約半分: 40A(400V)＝80A(200V)）。変えられなければ ''。"""
    import re
    m = re.fullmatch(r"\s*(\d+)\s*A\s*", str(cap or ""), re.I)
    if not m or from_v == to_v:
        return str(cap or "") if from_v == to_v else ""
    n = int(m.group(1))
    if from_v == "400V" and to_v == "200V":
        return f"{n * 2}A"
    if from_v == "200V" and to_v == "400V":
        return f"{n // 2}A" if n % 2 == 0 else ""
    return ""
