# -*- coding: utf-8 -*-
"""制御装置マスタ（号機ごとの CNC・電圧・SERVO版・軸ごとの容量/アンプ型式）の読み込みと、
製品の必要容量から「使える制御装置・軸」を絞り込むユーティリティ。

CSV列（マスタ/制御装置マスタ.csv）:
  号機, CNCユニット, Ver, 制御電圧, SERVO, X容量..C容量, Xアンプ..Cアンプ,
  -Bなめらか補正, -D駆動
容量は "20A"/"40A"/"80A"/"160A" の文字列。軸は X/Y/Z/A/B/C（第1〜6軸）。
"""

import csv
import io
import re

AXES = ["X", "Y", "Z", "A", "B", "C"]

# 軸名パラメータ(1020)の値は軸名のASCIIコード。88=X,89=Y,90=Z,65=A,66=B,67=C…
_AXIS_CODE = {88: "X", 89: "Y", 90: "Z", 65: "A", 66: "B", 67: "C",
              85: "U", 86: "V", 87: "W"}
# アンプ最大電流(2165=AMR)→容量。実機(F30/F84)で 25→20A,45→40A,85→80A,165→160A を確認。
_AMR_CAP = {25: "20A", 45: "40A", 85: "80A", 165: "160A"}
_STD_CAP_NUMS = (10, 20, 40, 80, 160, 360)


def amr_to_capacity(amr) -> str:
    """アンプ最大電流(パラメータ2165=AMR)値 → 容量(20A等)。判定不能なら ""。

    確認済み: 25→20A,45→40A,85→80A,165→160A（AMR = 容量+5）。未知値は AMR-5 を
    標準容量(10/20/40/80/160/360)へ寄せる。離れていれば "" としてユーザー確認に回す。
    """
    s = str(amr if amr is not None else "").strip()
    if not s.lstrip("-").isdigit():
        return ""
    n = int(s)
    if n in _AMR_CAP:
        return _AMR_CAP[n]
    cand = n - 5
    for std in _STD_CAP_NUMS:
        if abs(cand - std) <= 2:
            return f"{std}A"
    return ""


def controller_from_basic_text(text, unit):
    """BASIC(.PRM ネイティブ)テキストから Controller を作る。

    軸名は 1020(軸名のASCIIコード)、容量は 2165(アンプ最大電流AMR)、参考に 2020
    (モーターID)を読む。電圧(200/400V)は BASIC からは確実に読めないので空のまま。
    """
    from . import fanuc_param
    vm = {}                                    # {(5桁番号, ラベル): 値} に一度で集約
    for (num, label), v in fanuc_param.values_map(text).items():
        vm[(fanuc_param._norm_num(num), label)] = v

    def g(num, lab):
        return vm.get((fanuc_param._norm_num(num), lab))

    caps, amps = {}, {}
    for i in range(1, 13):                      # 軸スロット A1〜A12
        lab = f"A{i}"
        code = g("1020", lab)
        if code is None or not code.strip().lstrip("-").isdigit():
            continue
        letter = _AXIS_CODE.get(int(code))
        if not letter:
            continue
        amr = g("2165", lab)
        caps[letter] = amr_to_capacity(amr)
        mid = g("2020", lab)
        # 片方しか無い軸で "IDNone/…" のような文字列をマスタへ書かない
        amps[letter] = "/".join(
            p for p in (f"ID{mid}" if mid else "", f"AMR{amr}" if amr else "") if p)
    return Controller(unit, caps=caps, amps=amps)


def scan_basic_folder(folder):
    """BASICフォルダを走査し、各号機の Controller を BASIC から自動抽出する。

    ファイル名 F<号機>BASIC.*（拡張子ゆらぎ可）。同一号機に複数あれば
    basic_file_for_unit と同じ優先順(.prm>.txt>.dat>無)で1つ選ぶ。
    戻り値: [(Controller, BASICファイル名)]（号機番号順）。
    """
    from pathlib import Path
    from . import fanuc_param
    if not folder or not Path(folder).is_dir():
        return []
    units = {}
    for p in sorted(Path(folder).iterdir()):
        if not p.is_file():
            continue
        m = re.match(r"^F(\d+)BASIC", p.name, re.IGNORECASE)
        if m and m.group(1).isdigit():
            units.setdefault(str(int(m.group(1))), []).append(p)
    out = []
    for unit in sorted(units, key=lambda u: int(u)):
        path = basic_file_for_unit(folder, unit)
        if not path:
            continue
        try:
            text = Path(path).read_bytes().decode("cp932", errors="replace")
        except Exception:
            continue
        if not fanuc_param.looks_like_fanuc_prm(text):
            continue
        ctl = controller_from_basic_text(text, unit)
        if ctl.axes():
            out.append((ctl, Path(path).name))
    return out


def _norm_cap(cap) -> str:
    """容量表記を正規化（'40a'/' 40A '/'40' → '40A'）。空なら ''。"""
    s = str(cap or "").strip().upper().replace("Ａ", "A")
    if not s:
        return ""
    if s.endswith("A"):
        s = s[:-1]
    s = s.strip()
    return f"{s}A" if s else ""


class Controller:
    __slots__ = ("unit", "cnc", "ver", "voltage", "servo", "caps", "amps",
                 "b_corr", "d_drive", "bl", "brake", "b_corr_diff", "only")

    def __init__(self, unit, cnc="", ver="", voltage="", servo="",
                 caps=None, amps=None, b_corr="", d_drive="", bl="", brake="", only=""):
        self.unit = str(unit or "").strip()
        self.cnc = str(cnc or "").strip()
        self.ver = str(ver or "").strip()
        self.voltage = str(voltage or "").strip()
        self.servo = str(servo or "").strip()
        self.caps = {a: _norm_cap((caps or {}).get(a)) for a in AXES}
        self.amps = {a: str((amps or {}).get(a) or "").strip() for a in AXES}
        # 「-Bなめらか補正」は SERVO が 90J7 系列かで決まる（ゆうさんの表: なめらか補正 ○ は 32〜35号機＝90J7）。SERVO が分かる号機は自動で決め、
        # マスタに手で入れた ○/× と食い違えば b_corr_diff に手の値を残す（画面・点検で知らせる）。
        hand = str(b_corr or "").strip()
        self.b_corr_diff = ""
        if self.servo:
            auto = "○" if self.servo.upper().startswith("90J7") else "×"
            if hand and (hand[:1] in ("○", "〇", "◯", "O", "o")) != (auto == "○"):
                self.b_corr_diff = hand
            self.b_corr = auto
        else:
            self.b_corr = hand
        self.d_drive = str(d_drive or "").strip()
        self.bl = str(bl or "").strip()                 # バッテリーレス（アブソリュートパルスコーダ）のモーターを回せる号機は ○
        self.only = str(only or "").strip()             # 専用機の型式（例 "RTT-311,312"）。空＝どの型式でも載せてよい。入っていれば、その型式の製品だけ（2026-12-20 ゆうさん「専用機は外す」）
        self.brake = str(brake or "").strip()           # ブレーキ解除の 24V がある（ブレーキ付きモーターを回せる）号機は ○。空＝まだ分からない

    def axes(self):
        """容量が入っている（実装されている）軸の文字 [X,Y,...]。"""
        return [a for a in AXES if self.caps.get(a)]

    def axes_with_capacity(self, cap):
        """指定容量に一致する軸の文字リスト。"""
        c = _norm_cap(cap)
        return [a for a in AXES if self.caps.get(a) == c] if c else []

    def has_capacity(self, cap):
        return bool(self.axes_with_capacity(cap))

    def caps_text(self):
        """'X:20A Y:40A Z:80A A:160A' 形式（実装軸のみ）。"""
        return " ".join(f"{a}:{self.caps[a]}" for a in self.axes())

    def label(self):
        """プルダウン表示用の1行ラベル。"""
        return f"{self.unit}（{self.cnc}） {self.caps_text()}"


_COLMAP = {
    "unit": ("号機", "機番", "unit"),
    "cnc": ("cncユニット", "cnc", "制御", "cncユニット"),
    "ver": ("ver", "バージョン", "version"),
    "voltage": ("制御電圧", "電圧", "voltage"),
    "servo": ("servo", "servo series/edition", "サーボ"),
    "b_corr": ("-bなめらか補正", "なめらか補正", "-b"),
    "d_drive": ("-d駆動", "駆動可否", "-d"),
    "brake": ("ブレーキ解除", "ブレーキ", "brake"),
    "only": ("専用型式", "専用機", "専用"),
    "bl": ("バッテリーレス", "バッテリレス", "ﾊﾞｯﾃﾘｰﾚｽ", "battery-less", "batteryless", "bl"),
}


def _norm_header(name):
    key = (name or "").strip().lower()
    for canon, aliases in _COLMAP.items():
        if key in (a.lower() for a in aliases):
            return canon
    return key


def parse_controllers(text):
    """CSVテキスト → [Controller]。号機が空の行は読み飛ばす。"""
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return []
    header = rows[0]
    idx = {}
    for i, h in enumerate(header):
        idx[_norm_header(h)] = i
        idx[(h or "").strip()] = i  # 容量/アンプ列は元の見出しで引く
    out = []
    for row in rows[1:]:
        def cell(key):
            i = idx.get(key)
            return row[i].strip() if i is not None and i < len(row) else ""
        unit = cell("unit")
        if not unit:
            continue
        caps = {a: cell(f"{a}容量") for a in AXES}
        amps = {a: cell(f"{a}アンプ") for a in AXES}
        out.append(Controller(
            unit, cnc=cell("cnc"), ver=cell("ver"), voltage=cell("voltage"),
            servo=cell("servo"), caps=caps, amps=amps,
            b_corr=cell("b_corr"), d_drive=cell("d_drive"), bl=cell("bl"), brake=cell("brake"), only=cell("only")))
    return out


def b_corr_mismatches(controllers) -> list:
    """マスタの手の「-Bなめらか補正」が、SERVO=90J0 から決めた値と食い違う号機: [(号機, 手の値, 自動の値)]。"""
    return [(c.unit, c.b_corr_diff, c.b_corr) for c in controllers if getattr(c, "b_corr_diff", "")]


def load_controllers(path):
    """制御装置マスタCSVを読む。cp932（Excel/Windows）でもUTF-8でも読めるよう、
    号機が取れたほうの文字コードを採用する。"""
    from pathlib import Path
    if not path or not Path(path).exists():
        return []
    raw = Path(path).read_bytes()
    best = []
    for enc in ("cp932", "utf-8-sig", "utf-8"):
        try:
            ctls = parse_controllers(raw.decode(enc, errors="strict"))
        except Exception:
            continue
        if ctls:
            return ctls
        best = best or ctls
    # どれもダメなら replace で最後の手段
    return parse_controllers(raw.decode("cp932", errors="replace"))


def all_capacities(controllers):
    """マスタに出てくる容量の一覧（数値順）。プルダウンの選択肢用。"""
    seen = set()
    for c in controllers:
        for a in AXES:
            if c.caps.get(a):
                seen.add(c.caps[a])
    def keyfn(cap):
        m = re.match(r"(\d+)", cap)
        return int(m.group(1)) if m else 9999
    return sorted(seen, key=keyfn)


def filter_by_capacity(controllers, cap):
    """指定容量の軸を持つ制御装置だけ返す（容量空なら全件）。"""
    c = _norm_cap(cap)
    if not c:
        return list(controllers)
    return [ctl for ctl in controllers if ctl.has_capacity(c)]


def basic_file_for_unit(folder, unit):
    """BASICの場所フォルダから、号機に対応するBASICファイルのパスを探す。

    ファイル名は `F<号機>BASIC`（拡張子は .PRM/.prm/.DAT/.dat/.txt や無しなど様々）。
    号機番号がちょうど一致するものを返す（'1' が 'F10'/'F100' に誤一致しない）。
    見つからなければ None。

    複数あるときは<b>実機が出したものを優先</b>する。以前は拡張子（.prm を最優先）
    で決めていたため、F23 のように .DAT（実機）と .prm（PC製）が並んでいると
    <u>読み込めなかった方の .prm を掴んでいた</u>。拡張子は出どころを表さない
    （.PRM でも実機のものがあり、.DAT でもPC製がある）ので、中身で決める。
    """
    from pathlib import Path

    from . import first_unit, param_origin
    u = str(unit or "").strip()
    if not u:
        return None
    cands = []
    # BASIC フォルダに無ければ、次に「機械から取ったBASIC」（初めての制御装置の登録先）を見る
    for d in [folder] + [str(x) for x in first_unit.search_dirs(folder)]:
        if not d or not Path(d).is_dir():
            continue
        for p in sorted(Path(d).iterdir()):
            if not p.is_file():
                continue
            m = re.match(r"^F(\d+)BASIC", p.name, re.IGNORECASE)
            if m and u.isdigit() and m.group(1).isdigit() and int(m.group(1)) == int(u):
                cands.append(p)
        if cands:
            break
    if not cands:
        return None

    def origin_rank(p):
        # 判定は先頭だけ読めば足りる（区切りの形はファイル全体で同じ）
        try:
            with p.open("rb") as f:
                head = f.read(65536)
        except Exception:
            return 9
        return {"machine": 0, "converted": 1, "unknown": 2, "pc": 3}.get(
            param_origin.classify(head)["verdict"], 3)

    def rank(p):
        ext = {".prm": 0, ".txt": 1, ".dat": 2, "": 3}.get(p.suffix.lower(), 4)
        return (origin_rank(p), ext)

    cands.sort(key=rank)
    return str(cands[0])


# BASICと号機マスタの容量照合。軸の判定・AMR→容量の換算は、この上にある
# controller_from_basic_text / amr_to_capacity を使う（A1=X のような決め打ちを
# しない。実データに X-Y-Z-A-B-C の6軸機があり、位置で決めると B/C を見落とす）。
AMP_CURRENT_PARAM = "2165"


def check_capacity_match(text, ctl, amp_map=None, param=AMP_CURRENT_PARAM) -> list:
    """BASICから読んだ軸ごとの容量と、号機マスタの容量が合っているかを調べる。

    パラメータのうち「仕様で決まるもの」と「個体で決まるもの」を実データで
    分けた結果、容量と対応していたのが N2165（アンプ最大電流）だった。
    ここが食い違うファイルは、その号機のものではないか、マスタが古い。

    戻り値: 食い違いの説明リスト（空なら一致、照合できない場合も空）。
    """
    if ctl is None:
        return []
    from . import fanuc_param
    found = capacity_from_basic(text, amp_map, param)
    out = []
    for axis, cap in sorted(found.items()):
        cur = (ctl.caps or {}).get(axis)
        if not cur or cap == cur:
            continue
        amr = fanuc_param.get_value(text, param, _label_of_axis(text, axis))
        out.append(f"{axis}軸: マスタは {cur} ですが、ファイルは {cap} です"
                   + (f"（N{fanuc_param._norm_num(param)}={amr}）" if amr else ""))
    # マスタにあるのにファイルに「軸そのものが無い」場合。「重なった軸が合って
    # いれば一致」にすると、2軸機のダンプを4軸の号機の名前で置いても気づけない。
    # ただし「軸はあるが容量が読めない」（AMRが未知の値）は足りないとは言わない。
    declared = axes_in_basic(text)
    if declared:
        missing = [a for a in AXES if (ctl.caps or {}).get(a) and a not in declared]
        if missing:
            out.append("軸が足りません: マスタは "
                       + "・".join(f"{a}({ctl.caps[a]})" for a in missing)
                       + " を持っていますが、ファイルにありません")
    return out


def axes_in_basic(text) -> list:
    """BASICが持っている軸の一覧。1020（軸名のASCIIコード）で決まる。

    容量が読めるかどうかとは別。軸はあるが AMR が未知で容量が読めない、
    という場合を「軸が足りない」と誤って言わないために分けてある。
    """
    from . import fanuc_param
    out = []
    for i in range(1, 13):
        code = fanuc_param.get_value(text, "1020", f"A{i}")
        if code is None or not str(code).strip().lstrip("-").isdigit():
            continue
        letter = _AXIS_CODE.get(int(code))
        if letter and letter not in out:
            out.append(letter)
    return out


def axis_names_in_folder(folder, limit_bytes: int = 65536) -> list:
    """BASICフォルダにある制御装置が実際に持っている軸名を集める（X/Y/Z/A/B/C…）。

    「うちの軸は何か」を人の記憶ではなく<b>制御装置のデータ</b>で答えるため。
    軸名はパラメータ1020（軸名のASCIIコード）で決まり、これは各ファイルの
    先頭付近にあるので、頭だけ読めば足りる（31本×200KB を全部読まない）。
    戻り値は X→Y→Z→A→B→C の順。読めなければ空リスト。
    """
    from pathlib import Path
    base = Path(folder) if folder else None
    if not base or not base.is_dir():
        return []
    found = set()
    try:
        entries = sorted(base.iterdir())
    except OSError:
        return []
    for p in entries:
        if not p.is_file():
            continue
        try:
            with open(p, "rb") as f:
                head = f.read(limit_bytes)
        except OSError:
            continue
        text = head.decode("cp932", errors="replace").replace("\r", "\n")
        found.update(axes_in_basic(text))
    order = {a: i for i, a in enumerate(("X", "Y", "Z", "A", "B", "C",
                                        "U", "V", "W"))}
    return sorted(found, key=lambda a: order.get(a, 99))


def _label_of_axis(text, axis):
    """軸名(X/Y/…)が入っているスロットのラベル(A1..)を返す。無ければ ""。"""
    from . import fanuc_param
    want = {v: k for k, v in _AXIS_CODE.items()}.get(axis)
    if want is None:
        return ""
    for i in range(1, 13):
        lab = f"A{i}"
        code = fanuc_param.get_value(text, "1020", lab)
        if code is not None and str(code).strip().lstrip("-").isdigit() \
                and int(code) == want:
            return lab
    return ""


def capacity_from_basic(text, amp_map=None, param=AMP_CURRENT_PARAM) -> dict:
    """BASICから軸ごとの容量を読む。戻り値: {"X": "20A", ...}（読めた軸だけ）。

    軸の判定は 1020（軸名コード）、容量は 2165（AMR）→ amr_to_capacity。
    amp_map を渡すとその対応を優先する（機種で違うときの逃げ道）。
    """
    caps = controller_from_basic_text(text, "").caps
    out = dict(caps or {})
    if amp_map:
        # 既定の規則(AMR=容量+5)で読めなかった軸も救えるよう、空を捨てる前に当てる
        from . import fanuc_param
        for axis in list(out):
            lab = _label_of_axis(text, axis)
            v = fanuc_param.get_value(text, param, lab) if lab else None
            if v is None:
                continue
            hit = [k for k, x in amp_map.items() if str(x) == str(v).strip()]
            if hit:
                out[axis] = _norm_cap(hit[0])
    return {a: c for a, c in out.items() if c}


def master_fix_rows(folder, ctls, amp_map=None) -> list:
    """BASICに合わせて号機マスタを直すべき箇所を出す。

    戻り値: [(号機, 軸, マスタの値, BASICから読んだ値, ファイル名), ...]
    実機が出したBASICだけを見る（PC製は根拠にしない）。
    """
    from pathlib import Path

    from . import param_origin
    base = Path(folder) if folder else None
    if not base or not base.is_dir():
        return []
    out = []
    for ctl in (ctls or []):
        unit = str(ctl.unit).strip()
        if not unit:
            continue
        # 号機ごとに1本だけを根拠にする。フォルダ内の同じ号機のファイルを
        # 片端から見ると、コピーや別号機のバックアップ（F31BASIC_backup 等）から
        # 矛盾した行が出て、後から書いた方が黙って勝ってしまう。
        # 実際に製品ファイルを作るときと同じ選び方（実機優先）にそろえる。
        path = basic_file_for_unit(base, unit)
        if not path:
            continue
        p = Path(path)
        try:
            data = p.read_bytes()
        except Exception:
            continue
        if param_origin.classify(data)["verdict"] not in ("machine", "converted"):
            continue                      # PC製は根拠にしない
        caps = capacity_from_basic(data.decode("cp932", errors="replace"), amp_map)
        for axis, cap in caps.items():
            cur = (ctl.caps or {}).get(axis) or ""
            if cap != cur:
                out.append((unit, axis, cur, cap, p.name))
    return out


def apply_master_fixes(path, ctls, fixes) -> int:
    """master_fix_rows の結果を号機マスタへ書き戻す。直した号機の数を返す。"""
    by_unit = {str(c.unit).strip(): c for c in (ctls or [])}
    touched = {}
    for unit, axis, _cur, cap, _name in fixes or []:
        ctl = by_unit.get(unit)
        if ctl is None:
            continue
        ctl.caps[axis] = _norm_cap(cap)
        touched[unit] = ctl
    for ctl in touched.values():
        upsert_controller(path, ctl)
    return len(touched)


# 中身が同じでよいかを見るときの「ハード仕様」。Ver や SERVO の版数は
# ソフトの版であって、同じ基本パラメータを共有できないほどの違いではない
# （F27/F28 は SERVO の枝番だけ違う）。ここでは見ない。
SPEC_ATTRS = ("cnc", "voltage")


def same_spec(a, b) -> list:
    """2台のハード仕様の違いを返す（空なら同じ仕様）。

    BASICは「基本パラメータ」なので、仕様が同じ号機は中身も同じになるのが正常。
    中身が一致していること自体は問題ではない。問題になるのは
    「中身は同じなのにハード仕様が違う」場合だけ。
    """
    if a is None or b is None:
        return []
    diff = [k for k in SPEC_ATTRS
            if str(getattr(a, k, "")).strip() != str(getattr(b, k, "")).strip()]
    for axis in AXES:
        if (a.caps or {}).get(axis, "") != (b.caps or {}).get(axis, ""):
            diff.append(f"{axis}容量")
    return diff


def classify_duplicate_groups(groups, ctls) -> list:
    """中身が同じ組を「正常／要確認／判定できない」に分ける。

    戻り値: [(組, 判定, 説明)]
        "same_spec"  … 仕様も同じ。BASICが同じなのは正常
        "diff_spec"  … 仕様が違うのに中身が同じ。どちらかが違う（要確認）
        "unknown"    … 号機マスタに無いので判定できない
    """
    from . import param_origin
    by_unit = {str(c.unit).strip(): c for c in (ctls or [])}
    out = []
    for g in groups or []:
        units = [param_origin.unit_of(n) for n in g]
        known = [by_unit.get(u) for u in units]
        if any(c is None for c in known):
            miss = [f"F{u}" for u, c in zip(units, known) if c is None]
            out.append((g, "unknown", "号機マスタにありません: " + "、".join(miss)))
            continue
        diffs = []
        for i in range(1, len(known)):
            diffs += [d for d in same_spec(known[0], known[i]) if d not in diffs]
        if diffs:
            detail = "／".join(
                f"{d}: " + " ".join(
                    f"F{u}={(c.caps.get(d[:-2]) if d.endswith('容量') else getattr(c, {'CNCユニット':'cnc'}.get(d, d), ''))}"
                    for u, c in zip(units, known))
                for d in diffs)
            out.append((g, "diff_spec", f"仕様が違います（{detail}）"))
        else:
            out.append((g, "same_spec", "仕様も同じです（BASICが同じなのは正常です）"))
    return out


def basic_files_by_unit(folder) -> dict:
    """BASICフォルダを号機ごとにまとめる。{号機: [(ファイル名, 出どころ), ...]}

    出どころは param_origin.classify の verdict（machine / converted / pc / unknown）。
    判定は先頭64KBだけ読む（区切りの形はファイル全体で同じ）。
    """
    from pathlib import Path

    from . import param_origin
    base = Path(folder) if folder else None
    if not base or not base.is_dir():
        return {}
    out = {}
    for p in sorted(base.iterdir()):
        if not p.is_file():
            continue
        m = re.match(r"^F(\d+)BASIC", p.name, re.IGNORECASE)
        if not m:
            continue
        try:
            with p.open("rb") as f:
                verdict = param_origin.classify(f.read(65536))["verdict"]
        except Exception:
            verdict = "unknown"
        out.setdefault(str(int(m.group(1))), []).append((p.name, verdict))
    return out


def basic_coverage(folder, units) -> dict:
    """号機一覧と BASICフォルダを突き合わせて「何が足りないか」を出す。

    製品ファイルは実機が出したBASICを元に作るのが確実なので、
    「実機のBASICがあるか」を基準に3つに分ける。

    戻り値: {
        "ok":      [(号機, ファイル名)],        実機のBASICがある
        "pc_only": [(号機, [ファイル名, ...])], BASICはあるが全部PC製
                                                → 実機からバックアップを取る必要がある
        "missing": [号機, ...],                 BASICが1本も無い
        "extra":   [(号機, [ファイル名, ...])], 号機一覧に無いがBASICはある
    }
    """
    by_unit = basic_files_by_unit(folder)
    want = [str(u).strip() for u in (units or []) if str(u).strip()]
    norm = {str(int(u)) if str(u).isdigit() else str(u) for u in want}
    ok, pc_only, missing = [], [], []
    for u in want:
        key = str(int(u)) if str(u).isdigit() else str(u)
        entries = by_unit.get(key)
        if not entries:
            missing.append(u)
            continue
        machine = [n for n, v in entries if v in ("machine", "converted")]
        if machine:
            ok.append((u, machine[0]))
        else:
            pc_only.append((u, [n for n, _v in entries]))
    extra = [(u, [n for n, _v in v]) for u, v in sorted(
        by_unit.items(), key=lambda kv: int(kv[0])) if u not in norm]
    return {"ok": ok, "pc_only": pc_only, "missing": missing, "extra": extra}


def coverage_summary(cov: dict) -> str:
    """basic_coverage の結果を1〜数行の文にする（画面表示用）。"""
    lines = [f"実機のBASICがある {len(cov['ok'])}台"]
    if cov["pc_only"]:
        lines.append("★実機のバックアップが要る（PC製しか無い） "
                     + "／".join(f"F{u}" for u, _n in cov["pc_only"]))
    if cov["missing"]:
        lines.append("★BASICが1本も無い " + "／".join(f"F{u}" for u in cov["missing"]))
    if cov["extra"]:
        lines.append(f"（号機一覧に無いがBASICはある {len(cov['extra'])}台）")
    return "　".join(lines)


def basic_choice_for_unit(folder, unit) -> tuple:
    """号機に対応するBASICと、その出どころを (パス, info) で返す。

    画面に「どれを選んだか・それは実機のものか」を出すために使う。
    見つからなければ (None, None)。
    """
    from pathlib import Path

    from . import param_origin
    path = basic_file_for_unit(folder, unit)
    if not path:
        return None, None
    try:
        with Path(path).open("rb") as f:
            return path, param_origin.classify(f.read(65536))
    except Exception:
        return path, None


# 制御装置マスタCSVの列順（書き出し・追記で使う）
MASTER_HEADER = ["号機", "CNCユニット", "Ver", "制御電圧", "SERVO",
                 "X容量", "Y容量", "Z容量", "A容量", "B容量", "C容量",
                 "Xアンプ", "Yアンプ", "Zアンプ", "Aアンプ", "Bアンプ", "Cアンプ",
                 "-Bなめらか補正", "-D駆動", "バッテリーレス", "ブレーキ解除", "専用型式"]


def _master_row(ctl) -> list:
    """Controller → マスタCSV 1行（MASTER_HEADER 順）。Controller の持つ値を全部書く。"""
    row = {h: "" for h in MASTER_HEADER}
    row["号機"] = ctl.unit
    row["CNCユニット"] = ctl.cnc
    row["Ver"] = ctl.ver
    row["制御電圧"] = ctl.voltage
    row["SERVO"] = ctl.servo
    row["-Bなめらか補正"] = ctl.b_corr
    row["-D駆動"] = ctl.d_drive
    row["バッテリーレス"] = ctl.bl
    row["ブレーキ解除"] = ctl.brake
    row["専用型式"] = ctl.only
    for a in AXES:
        if ctl.caps.get(a):
            row[f"{a}容量"] = ctl.caps[a]
        if ctl.amps.get(a):
            row[f"{a}アンプ"] = ctl.amps[a]
    return [row[h] for h in MASTER_HEADER]


def _read_master_rows(path):
    """マスタCSVを (ヘッダ有無, [行リスト]) で読む。cp932/UTF-8どちらでも。"""
    from pathlib import Path
    p = Path(path)
    if not p.exists():
        return False, []
    raw = p.read_bytes()
    text = raw.decode("cp932", errors="replace")
    for enc in ("cp932", "utf-8-sig", "utf-8"):
        try:
            text = raw.decode(enc)
            break
        except Exception:
            continue
    rows = list(csv.reader(io.StringIO(text)))
    has_header = bool(rows) and rows[0] and "号機" in rows[0][0]
    return has_header, rows


def _write_master_rows(path, body_rows):
    """ヘッダ＋本文行をマスタCSVへ書き出す（cp932）。"""
    from pathlib import Path
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(MASTER_HEADER)
    for r in body_rows:
        w.writerow(r)
    Path(path).write_bytes(buf.getvalue().encode("cp932", errors="replace"))


def upsert_controller(path, controller) -> str:
    """1台の制御装置を手入力で登録/更新する。号機が既にあれば更新、無ければ追加。

    戻り値: 'added' / 'updated'。他の号機の行はそのまま保持。
    """
    has_header, rows = _read_master_rows(path)
    body = rows[1:] if has_header else rows
    new_row = _master_row(controller)
    u = str(controller.unit).strip()
    updated = False
    for i, r in enumerate(body):
        if r and str(r[0]).strip() == u:
            for _h, _v in (("バッテリーレス", controller.bl), ("ブレーキ解除", controller.brake), ("専用型式", controller.only)):      # 画面の編集で、手で入れた ○・専用型式を消さない
                _k = MASTER_HEADER.index(_h)
                if not _v and len(r) > _k and r[_k].strip():
                    new_row[_k] = r[_k].strip()
            body[i] = new_row
            updated = True
            break
    if not updated:
        body.append(new_row)
    _write_master_rows(path, body)
    return "updated" if updated else "added"


def sync_master_from_seed(path, seed_text=None):
    """このPCの制御装置マスタに、同梱の内容（master_seed）で足りない所だけを足す（手で入れた行・値は消さない）。
    足すもの: ①マスタに無い列（バッテリーレス・ブレーキ解除。その列の ○ は同梱の値で埋める）②マスタに無い号機の行。
    何も足りなければ何もしない（None）。足す前の控え（.bak_日時）を同じフォルダに残す。
    戻り値: {"added_units": [...], "added_cols": [...], "backup": 控えのパス}"""
    import shutil
    import time
    from pathlib import Path
    if seed_text is None:
        from . import master_seed
        seed_text = master_seed.SEED_CSV
    p = Path(path) if path else None
    if not p or not p.exists():
        return None
    has_header, rows = _read_master_rows(p)
    head = [c.strip() for c in rows[0]] if has_header and rows else []
    added_cols = [h for h in MASTER_HEADER if h not in head] if head else []
    local = load_controllers(p)
    seed = parse_controllers(seed_text)
    have = {str(c.unit).strip() for c in local}
    new_units = [c for c in seed if str(c.unit).strip() not in have]
    seed_by = {str(c.unit).strip(): c for c in seed}
    # 電圧が空欄の号機は、同梱の値で埋める（手で入れた値は消さない）
    fill_v = [c for c in local if not str(c.voltage or "").strip() and seed_by.get(str(c.unit).strip()) is not None
              and str(seed_by[str(c.unit).strip()].voltage or "").strip()]
    fix_d = [c for c in local if str(c.unit).strip() == "82" and str(c.d_drive or "").strip() in ("○", "〇", "◯")]   # 82号機は -D 不可（2026-12-20 ゆうさん）
    if not added_cols and not new_units and not fill_v and not fix_d:
        return None
    bak = p.with_name(p.name + ".bak_" + time.strftime("%Y%m%d%H%M%S"))
    shutil.copy2(p, bak)
    for c in local:
        sc = seed_by.get(str(c.unit).strip())
        if sc is None:
            continue
        if c in fill_v:
            c.voltage = sc.voltage
        if c in fix_d:
            c.d_drive = sc.d_drive
        if "バッテリーレス" in added_cols and not c.bl:
            c.bl = sc.bl
        if "ブレーキ解除" in added_cols and not c.brake:
            c.brake = sc.brake
        if "専用型式" in added_cols and not c.only:
            c.only = sc.only
    body = [_master_row(c) for c in local] + [_master_row(c) for c in new_units]
    _write_master_rows(p, body)
    return {"added_units": [str(c.unit) for c in new_units], "added_cols": added_cols, "filled_voltage": [str(c.unit) for c in fill_v], "backup": str(bak)}


def delete_controller(path, unit) -> bool:
    """号機を1台削除する。削除できたら True。"""
    has_header, rows = _read_master_rows(path)
    body = rows[1:] if has_header else rows
    u = str(unit).strip()
    kept = [r for r in body if not (r and str(r[0]).strip() == u)]
    if len(kept) == len(body):
        return False
    _write_master_rows(path, kept)
    return True


def diff_scanned_vs_master(scanned, existing) -> list:
    """BASICから読んだ scanned[(Controller,ファイル名)] と既存マスタ existing を突き合わせる。

    戻り値: [{"unit","caps","file","status","master_caps"}]。
    status: 'new'(マスタ未登録) / 'same'(容量一致) / 'diff'(容量が違う)。
    """
    by_unit = {str(c.unit): c for c in existing}
    out = []
    for ctl, fname in scanned:
        ex = by_unit.get(str(ctl.unit))
        if ex is None:
            status, mcaps = "new", ""
        else:
            mcaps = ex.caps_text()
            status = "same" if mcaps == ctl.caps_text() else "diff"
        out.append({"unit": ctl.unit, "caps": ctl.caps_text(), "file": fname,
                    "status": status, "master_caps": mcaps})
    return out


def append_units_to_master(path, controllers_to_add) -> int:
    """マスタCSVに新規号機の行を追記する（既存行はそのまま）。追記件数を返す。

    既存ファイルが無ければヘッダ付きで新規作成。文字コードは cp932。
    """
    from pathlib import Path
    if not path or not controllers_to_add:
        return 0
    p = Path(path)
    lines = []
    if p.exists():
        raw = p.read_bytes()
        for enc in ("cp932", "utf-8-sig", "utf-8"):
            try:
                text = raw.decode(enc)
                break
            except Exception:
                text = raw.decode("cp932", errors="replace")
        existing_rows = list(csv.reader(io.StringIO(text)))
        has_header = bool(existing_rows) and existing_rows[0] and "号機" in existing_rows[0][0]
    else:
        existing_rows, has_header = [], False
    buf = io.StringIO()
    w = csv.writer(buf)
    if not has_header:
        w.writerow(MASTER_HEADER)
    for row in existing_rows:
        w.writerow(row)
    n = 0
    for ctl in controllers_to_add:
        w.writerow(_master_row(ctl))
        n += 1
    p.write_bytes(buf.getvalue().encode("cp932", errors="replace"))
    return n
