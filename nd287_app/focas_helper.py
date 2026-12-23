# -*- coding: utf-8 -*-
"""FOCAS ヘルパー（32bit Python の別プロセスで動かす。DLL を呼ぶ唯一の場所）。

設計: docs/設計_FOCAS基本.md §4〜§6。

- アプリ本体（64bit）とは標準入出力に JSON を1行ずつ流してやり取りする。
- 標準ライブラリだけ。**nd287_app のほかのファイルを import しない**
  （exe にしたとき、32bit Python から nd287_app は見えないため）。
- import しただけでは DLL を読まない（試験が普通のモジュールとして読み込む）。
- 書く DLL 関数は **cnc_wrparam（パラメータ1件の書込）と、測定プログラムの書込（prog_write）の
  cnc_dwn*4・cnc_pdf_del だけ**。運転開始・PMC・マクロ書込は ALLOWED_FUNCS に入れていない（一覧に無い名前は Api から
  取り出せない）。cnc_wrparam は「確認済みの型」（verified）の番号にしか使わない。
- 本番のヘルパーに試験用の抜け道（偽物を読む引数）は無い。偽物を差し込むのは
  tests/fake_focas_helper.py だけで、serve(lib=...) を直接呼ぶ。

構造体の大きさとオフセットは、実機で動いた試験スクリプト
（機械バックアップ_20261122/スクリプト/ focas_*.py, param_csv.py, ptype_probe.py）から写した。
"""

import base64
import ctypes
import hashlib
import json
import os
import re
import struct
import sys
import time
import traceback
from decimal import Decimal

PROTO = 1

# 呼べる DLL 関数の一覧。ここに無い名前は取り出せない。
# 書く関数は cnc_wrparam と、プログラム書込の cnc_dwnstart4・cnc_download4・cnc_dwnend4・cnc_pdf_del だけ。
# cnc_start・cnc_search・cnc_wrmacro などは入れない（試験が見張る）。
# pmc_wrpmcrng は「サイクルスタートの信号（ST）を1回だけ入れて戻す」cycle_start と、モードの pmc_set のために入れた
# （2026-12-16 ゆうさん「FOCASでもいいよ」。2026-12-17 センタハイトの1つずつ動かす用。実機は未確認）。
# この2つ以外の命令からは書かない（試験が見張る）。
ALLOWED_FUNCS = (
    "cnc_allclibhndl3", "cnc_freelibhndl",
    "cnc_sysinfo", "cnc_rdcncid", "cnc_rdaxisname",
    "cnc_statinfo", "cnc_rdalmmsg", "cnc_rdblkcount",
    # いま呼び出してあるプログラム番号（実行中・メイン）を読むだけ（はじめてモードの「プログラムを呼び出す」を機械から確かめる。2026-12-15。実機未確認）
    "cnc_rdprgnum",
    # 軸の今の位置を読むだけ（絶対座標・機械座標。CARTO のジョグ追従と「着いたか」の確認用。2026-12-21。動かさない。実機は未確認）
    "cnc_absolute", "cnc_machine",
    # 選んでいる（実行側の）プログラムの名前を読むだけ。18号機(31i-MA 92.0)は cnc_rdprgnum の値が合わない（2026-12-21）ので、こちらを先に使う
    "cnc_exeprgname",
    # ソフトの系列・版数（サーボソフトの版数を読む。読むだけ。2026-11-25 23号機で確認）
    "cnc_rdsyssoft3",
    "cnc_rdproginfo", "cnc_rdpdf_subdir", "cnc_rdpdf_alldir",
    "cnc_upstart4", "cnc_upload4", "cnc_upend4",
    "cnc_rdparainfo", "cnc_rdparam",
    # PMC の信号を読む（軸取り外しのスイッチ G0124・F0110。2026-12-05）
    "pmc_rdpmcrng",
    # PMC への書込は pmc_wrpmcrng だけ。cmd_cycle_start（ST=G0007 #2）と cmd_pmc_set（モード G0043 の下位3ビット）が使う。
    # 画面で人が押したときだけ（2026-12-16 ゆうさん「全て挑戦」）。引数の並びは FOCAS の知識で実機では未確認。
    "pmc_wrpmcrng",
    # プログラムの呼び出し（サーチ）。cmd_prog_select だけが使う。人が画面で押したときだけ・承認つき（2026-12-18 ゆうさん「無人化」）。
    # 引数は cnc_search(FLIBHNDL, short プログラム番号)。FOCAS の説明書の知識で実機は未確認。
    "cnc_search",
    # NC のリセット（cnc_reset）。cmd_reset だけが使う。機械を止める方向の操作（送りが止まりプログラムの先頭へ戻る）。
    # 人が画面で押したときと、測定が途中で失敗したときにアプリが自動で止めるときだけ（2026-12-21 ゆうさん「リセットもそっちで押せるように」）。
    "cnc_reset",
    "cnc_wrparam",
    # ピッチ誤差補正データの読み・書き（FOCAS 関数 cnc_rdpitchinfo / cnc_rdpitchr / cnc_wrpitchr。
    # 出典 https://www.inventcom.net/fanuc-focas-library/ncdata/cnc_wrpitchr 。実機（23号機）では未確認 2026-12-14）
    "cnc_rdpitchinfo", "cnc_rdpitchr", "cnc_wrpitchr",
    # 測定プログラムの書込（2026-11-22 実機で確認した手順: 書込 cnc_dwnstart4/cnc_download4/cnc_dwnend4、
    # 削除 cnc_pdf_del）。削除は prog_write の overwrite=True のときと、prog_delete_app（このアプリが作った
    # 測定プログラムだけ。頭のコメントを機械から読み直して確かめる。2026-12-05 利用者: 増えた古いものを片付ける）。
    "cnc_dwnstart4", "cnc_download4", "cnc_dwnend4", "cnc_pdf_del",
)

# 戻り値の名前。実機で見たのは 0・6・10 だけで、残りは仕様の知識（未確認）。
RC_NAMES = {
    0: "EW_OK", 3: "EW_NUMBER", 4: "EW_ATTRIB", 5: "EW_DATA", 6: "EW_NOOPT",
    7: "EW_PROT", 10: "EW_BUFFER", 12: "EW_MODE", 13: "EW_REJECT",
    15: "EW_ALARM", -1: "EW_BUSY", -8: "EW_HANDLE", -16: "EW_SOCKET",
}
RC_LOST = (-8, -16)
RC_BUFFER = 10
RC_BUSY = -1
# フォルダの読み終わり。実機（31i）の実行記録（2026-11-22 focas_dirs.py）:
#   cnc_rdpdf_alldir は最後のページの後に戻り値 3 を返して終わる。
#   cnc_rdpdf_subdir は戻り値 0・件数 0 で終わる。
# これ以外の戻り値で止まったら「読み切れていない」（不完全）。
ALLDIR_END_RC = 3
SUBDIR_END_RC = 0
DIR_BUSY_TRIES = 5          # 処理中(-1)のとき、短くあけて読み直す回数
PROG_READ_LIMIT = 60        # プログラム1本を読む時間の上限[秒]（クライアントはこれより長く待つ）
PARAM_DUMP_LIMIT = 150
PROG_WRITE_LIMIT = 60       # プログラム1本を書く時間の上限[秒]
PITCH_CHUNK = 200           # ピッチ誤差補正データを1回で読む・書く点数の上限
PITCH_VALUE_RANGE = (-128, 127)   # 31i/30i/0i-F は -128〜127（旧機種は -7〜7。FOCAS 説明書）
PARAM_WRITE_LIMIT = 5       # 書込が EW_BUFFER（待って再送）を返し続けたとき、この秒数で抜ける

DUMP_KINDS = {"param": 2, "pitch": 3, "macro": 4, "tool": 1, "workofs": 5}

STATUS_FIELDS = ("hdck", "tmmode", "aut", "run", "motion", "mstb",
                 "emergency", "alarm", "edit")
# 値の読み。仕様の知識で、実機で見たのは「MDI・リセット・アラーム1」だけ（設計 §6.2）。
STATUS_TEXT = {
    "aut": {0: "MDI", 1: "メモリ", 3: "編集", 4: "ハンドル", 5: "ジョグ",
            9: "原点復帰", 10: "リモート"},
    "run": {0: "リセット", 1: "停止", 2: "一時停止", 3: "運転中", 4: "MSTR"},
    "motion": {0: "なし", 1: "移動中", 2: "ドウェル"},
    "emergency": {0: "なし", 1: "非常停止", 2: "リセット中"},
    "alarm": {0: "なし", 1: "アラーム", 2: "電池低下"},
}
# アラームの種類の番号（仕様の知識。実機で見たのは 種類0・番号100＝SW0100 だけ）
ALARM_PREFIX = {0: "SW", 1: "PW", 2: "IO", 3: "PS", 4: "OT", 5: "OH",
                6: "SV", 7: "SR", 8: "MC", 9: "SP", 10: "DS"}

DEFAULT_FAMILIES = {"31": "31i"}
# PMC に書いてよい信号（これ以外は書けない）。ビットの意味は FOCAS・PMC の説明書の知識で実機では未確認。
# 区分 G・番号・書き換えるビットの印。モードは G0043 の MD1=#0 MD2=#1 MD4=#2。
# 起動（ST=G0007 #2）は cycle_start 命令だけが書く。
PMC_SET_SPECS = {
    "mode": {"addr": 43, "mask": 0b00000111},
}
PWE_ONLY_TEXT = "書込許可のみ（SW0100）"      # 状態の alarm が 1 でも、出ているのが SW0100 だけのときの文（値は 1 のまま）
CYCLE_START_CONFIRM = "CYCLE_START_ST"   # cycle_start を呼ぶ側が付ける確認の印（付けなければ何も書かない）
RUN_FLAG_NAMES = {"sbk": "シングルブロック", "dry": "ドライラン", "mlk": "機械ロック", "skip": "ブロックスキップ"}
PMC_AREAS = {"G": 0, "F": 1, "Y": 2, "X": 3, "T": 6, "K": 7, "C": 8, "D": 9}   # pmc_rdpmcrng の種類の番号（FOCAS の説明書の知識。G F X Y は実機で確認、T K C D は2026-12-17に足した・実機未確認）
START_GAP = 0.12              # 運転中の印の読みがこれより長く空いたら、一瞬の運転を見逃したかもしれない[秒]（実測の一番短い運転は約0.17秒。2026-12-23 23号機）
DLL_NAME = "Fwlib32.dll"
DLL_SEARCH = (r"C:\Program Files (x86)\FANUC SERVO GUIDE", r"C:\Windows\SysWOW64")


class FocasError(Exception):
    """命令の失敗。kind と詳細がそのまま返事の error になる。"""

    def __init__(self, kind, **detail):
        super().__init__(kind)
        self.kind = kind
        self.detail = detail

    def as_dict(self):
        d = {"kind": self.kind}
        d.update(self.detail)
        return d


def rc_name(rc):
    return RC_NAMES.get(rc, "?")


def plausible_prog(n):
    """プログラム番号として読めるか（0＝選んでいない、〜99999999）。"""
    return isinstance(n, int) and 0 <= n <= 99999999


HOLD_LEFT_TEXT = "操作盤の起動ボタンを1回押してください（送り停止が残っています。G8.5 が 0。選ばれているプログラムが動くので、先に番号を確かめてください）"


def parse_exeprgname(raw):
    """cnc_exeprgname の結果（ODBEXEPRG: char name[36]・long o_num）→ プログラム番号。読めなければ None。
    o_num を先に見て、0 や範囲外なら名前の末尾の O＋数字（例 O7920・//CNC_MEM/USER/PATH1/O7920）から取る。名前が空で o_num=0 は 0（選んでいない）。"""
    raw = bytes(raw)
    if len(raw) < 40:
        return None
    name = raw[:36].split(b"\0")[0].decode("ascii", "replace").strip()
    (o_num,) = struct.unpack("<i", raw[36:40])
    m = re.search(r"[Oo](\d{1,8})\s*$", name)
    if m:
        return int(m.group(1))
    if 1 <= o_num <= 99999999:
        return o_num
    return 0 if not name and o_num == 0 else None


def _where_in(data, pos, size):
    """送っているプログラム data の pos〜pos+size バイトのどこかで機械が断った。その塊に入る行（区切りで切ったもの）を返す。
    機械が行ごとに読んで断るので、塊のどの行かは分からないが、「何バイト目あたり・どの行からどの行まで」は分かる（2026-12-21 18号機のデータ不正）。"""
    chunk = bytes(data[pos:pos + size])
    lines = [b.strip(b"\r\n") for b in chunk.replace(b"\r", b"\n").split(b"\n")]
    lines = [b.decode("ascii", "replace") for b in lines if b]
    near = " / ".join(lines[:3] + (["…"] + lines[-2:] if len(lines) > 5 else lines[3:]))
    return {"at": pos, "chunk_end": pos + len(chunk), "total": len(data), "near": near[:300]}


def _fail(func, rc):
    """戻り値が 0 以外のときのエラー。接続が切れた戻り値は lost にする。"""
    kind = "lost" if rc in RC_LOST else "focas"
    return FocasError(kind, func=func, rc=rc, name=rc_name(rc))


# ---------------------------------------------------------------------------
# DLL 関数の窓口
# ---------------------------------------------------------------------------

class Api:
    """ALLOWED_FUNCS の関数だけを取り出せる窓口。全関数に restype=c_short を付ける
    （付けないと成功 0 が大きな数に見える【事実】）。"""

    def __init__(self, lib):
        self._lib = lib
        self._fn = {}
        self.missing = []
        for name in ALLOWED_FUNCS:
            try:
                fn = getattr(lib, name)
            except AttributeError:
                self.missing.append(name)
                continue
            fn.restype = ctypes.c_short
            self._fn[name] = fn

    def __getattr__(self, name):
        if name.startswith("_") or name not in ALLOWED_FUNCS:
            raise AttributeError(f"{name} は呼べる関数の一覧にありません")
        try:
            return self._fn[name]
        except KeyError:
            raise AttributeError(f"{name} はこの DLL にありません") from None


# ---------------------------------------------------------------------------
# 構造体の読み取り（試験が直接呼ぶ）
# ---------------------------------------------------------------------------

def _txt(b):
    return bytes(b).split(b"\0")[0].decode("ascii", "replace").strip()


# cnc_rdsyssoft3（ソフトの系列・版数の一覧）。2026-11-25 23号機（31i-MA）で読んで確かめた形:
#   呼び方 cnc_rdsyssoft3(h, path=0, *件数(入:読みたい数/出:読めた数), *開始番号(1から), buf)
#   1件 12 バイト = [0]種類 [1]区分 [2:7]系列(4文字+NUL) [7:12]版数(4文字+NUL)。
#   区分 1=CNC本体（G103 18.0）、3=サーボ（90E0 0016。制御装置マスタの SERVO 90E0/0016 と一致）。
#   ほかの区分（2=PMC など）は名前を確かめていないので、生のまま返すだけ。
SYSSOFT_ITEM = 12
SYSSOFT_MAX = 32          # 64 を頼むと 23号機は -6 を返した（32 までは 14 件が返る）
SYSSOFT_SERVO = 3


def parse_syssoft3(b, n):
    """cnc_rdsyssoft3 の結果を [{"kind","group","series","version"}] に。"""
    b = bytes(b)
    out = []
    for i in range(max(0, min(int(n), SYSSOFT_MAX))):
        e = b[i * SYSSOFT_ITEM:(i + 1) * SYSSOFT_ITEM]
        if len(e) < SYSSOFT_ITEM:
            break
        out.append({"kind": e[0], "group": e[1], "series": _txt(e[2:7]), "version": _txt(e[7:12])})
    return out


def servo_text(soft):
    """サーボソフトの「系列/版数」（例 90E0/0016。制御装置マスタの SERVO 欄と同じ書き方）。無ければ ""。"""
    for e in soft or ():
        if e.get("group") == SYSSOFT_SERVO and e.get("series"):
            return f"{e['series']}/{e['version']}"
    return ""


def parse_sysinfo(b):
    """cnc_sysinfo の18バイト。[2:4]最大軸数 [4:6]機種 [6:8]M/T [8:12]系列 [12:16]版 [16:18]軸数（文字）"""
    b = bytes(b)
    axes_txt = _txt(b[16:18])
    return {
        "max_axis": struct.unpack("<h", b[2:4])[0],
        "cnc_type": _txt(b[4:6]),
        "mt_type": _txt(b[6:8]),
        "series": _txt(b[8:12]),
        "version": _txt(b[12:16]),
        "axes": int(axes_txt) if axes_txt.isdigit() else None,
        "axes_text": axes_txt,
    }


def parse_statinfo(shorts):
    """cnc_statinfo の short の並び。値は生の数値と日本語の読みを両方返す。"""
    values = {name: int(shorts[i]) for i, name in enumerate(STATUS_FIELDS)}
    text = {}
    for name, table in STATUS_TEXT.items():
        v = values[name]
        text[name] = table.get(v, f"不明({v})")
    return {"values": values, "text": text}


def alarm_code(typ, no):
    prefix = ALARM_PREFIX.get(typ)
    return f"{prefix}{no:04d}" if prefix else f"種類{typ}-{no:04d}"


def parse_alarms(buf, count):
    """cnc_rdalmmsg: 1件44B。[0:4]番号 [4:6]種類 [6:8]軸 [10:12]文字数 [12:44]文言（cp932）"""
    out = []
    raw = bytes(buf)
    for i in range(max(0, min(count, len(raw) // 44))):
        e = raw[i * 44:(i + 1) * 44]
        no = struct.unpack("<i", e[0:4])[0]
        typ = struct.unpack("<h", e[4:6])[0]
        axis = struct.unpack("<h", e[6:8])[0]
        ln = struct.unpack("<h", e[10:12])[0]
        msg = e[12:12 + max(0, min(32, ln))].decode("cp932", "replace")
        out.append({"no": no, "type": typ, "axis": axis, "text": msg,
                    "code": alarm_code(typ, no)})
    return out


def decode_type(code):
    """パラメータの型コード。基本の型は下位2ビットと 0x1000（実数）から決める。
    0x10 0x20 0x40 は意味が未解読なので、付いていることだけ返す（禁止の理由にはしない）。"""
    code = int(code) & 0xFFFF
    base = ("bit", "byte", "word", "dword")[code & 3]
    real = bool(code & 0x1000)
    return {
        "code": code,
        "base": base,
        "kind": "real" if real else base,
        "real": real,
        "axis": bool(code & 0x4),
        "spindle": bool(code & 0x100),
        "unknown_bits": [b for b in (0x10, 0x20, 0x40) if code & b],
    }


DATA_SIZE = {"bit": 1, "byte": 1, "word": 2, "dword": 4, "real": 8}
PARAM_MIN_LENGTH = 8        # cnc_rdparam の長さの下限（実機で通った値）


def fmt_real(prm, dec):
    """値の整数と小数点以下の桁数 → 10進の文字（浮動小数点を使わない）。"""
    dec = max(0, int(dec))
    sign = "-" if prm < 0 else ""
    n = abs(int(prm))
    if dec == 0:
        return f"{sign}{n}"
    s = str(n).rjust(dec + 1, "0")
    return f"{sign}{s[:-dec]}.{s[-dec:]}"


def parse_param_data(kind, buf):
    """cnc_rdparam の返り。[0:2]番号 [2:4]軸 [4:]データ。"""
    b = bytes(buf)
    if kind == "bit":
        return format(b[4], "08b")
    if kind == "byte":
        return str(struct.unpack("<b", b[4:5])[0])        # 符号つき（-49 などが実在する）
    if kind == "word":
        return str(struct.unpack("<h", b[4:6])[0])
    if kind == "dword":
        return str(struct.unpack("<i", b[4:8])[0])
    if kind == "real":
        prm, dec = struct.unpack("<ii", b[4:12])
        return fmt_real(prm, dec)
    raise FocasError("bad_args", message=f"知らない型です: {kind}")


def axis_field(label):
    """ラベル → cnc_rdparam の軸の欄。なし→0、A4→4、S1→1。
    L・T（系統型）の指し方は未確認なので断る（読むときは axis を明示して試す）。"""
    label = (label or "").strip().upper()
    if label in ("", "-"):
        return 0
    if label[0] in "AS" and label[1:].isdigit():
        return int(label[1:])
    raise FocasError("refused", reason="unconfirmed_axis", label=label,
                     message=f"ラベル {label} の軸の指し方はまだ確かめていません")


LABEL_KINDS = ("L", "A", "S", "T")


def label_kind(label):
    """ラベル → ラベルの種類。なし→"none"、L1→"L"、A4→"A"、S1→"S"、T1→"T"。それ以外は "?"。"""
    label = (label or "").strip().upper()
    if label in ("", "-"):
        return "none"
    if label[0] in LABEL_KINDS and label[1:].isdigit():
        return label[0]
    return "?"


def kind_key(type_code, label):
    """「確認済みの型」の表で使う名前。基本の型（bit/byte/word/dword/real）＋ "/" ＋ ラベルの種類。
    例: byte/none（実機で書いたことがあるのはこれだけ【事実】）、real/A、bit/A。"""
    return f"{decode_type(type_code)['kind']}/{label_kind(label)}"


KIND_JA = {"bit": "ビット", "byte": "バイト", "word": "ワード", "dword": "2ワード", "real": "実数"}
LABEL_JA = {"none": "", "A": "軸型", "S": "主軸型", "L": "系統型", "T": "T型"}


def kind_label(key):
    """「確認済みの型」の名前（byte/none など）→ 利用者に見せる日本語。
    byte/none→「バイト」、dword/A→「2ワード・軸型」、bit/A→「ビット・軸型」、byte/S→「バイト・主軸型」。"""
    k, _, lab = str(key or "").partition("/")
    base = KIND_JA.get(k)
    if base is None:
        return str(key or "?")
    extra = LABEL_JA.get(lab, lab)
    return f"{base}・{extra}" if extra else base


def label_type_problem(type_code, label):
    """型コードの軸ビット（0x4）・主軸ビット（0x100）とラベル（A・S・なし）の食い違い。
    食い違いなら断る理由の文、合っていれば None。
    実機の 24,664 行で、A⇔0x4（主軸ビットなし）・S⇔0x104 は例外なく一致している【事実】。
    ラベルなしは軸ビットが付いていないこと。L・T（系統型）は型コードから判定できないので、
    ここでは見ない（ラベルを頼りに、軸の指し方が未確認として別に断る）。"""
    ty = decode_type(type_code)
    lk = label_kind(label)
    ax, sp = ty["axis"], ty["spindle"]
    if lk == "A" and not (ax and not sp):
        why = "軸型（A）のラベルなのに、型コードは軸型ではありません"
    elif lk == "S" and not (ax and sp):
        why = "主軸型（S）のラベルなのに、型コードは主軸型ではありません"
    elif lk == "none" and ax:
        why = "ラベルが無いのに、型コードは軸ごとの値（軸型・主軸型）です"
    else:
        return None
    return f"{why}（型コード 0x{ty['code']:X}・ラベル {label or '-'}）。番号とラベルの組が機械の型と食い違うので書きません"


def real_decimals(text):
    """実数の文字の小数点以下の桁数（"8000.000"→3、"8000"→0）。"""
    t = str(text).strip()
    return len(t.split(".", 1)[1]) if "." in t else 0


def write_decimals(machine_dec, value):
    """実数を書くときの小数点以下の桁数。機械の今の値の桁数と、書く値の桁数の大きい方。
    機械の今の値は "-1.0" のように1桁で出てくる（実機 BASIC は 80,185 個すべて1桁）ので、それだけで決めると
    9999.999 が「書けません」で止まった（2026-12-05 写真）。値は丸めない（書く値をそのままの桁で渡す）。
    機械がその桁を持てずに丸めたときは、書いたあとの読み戻しの比べで食い違いとして止まる。"""
    try:
        m = int(machine_dec)
    except (TypeError, ValueError):
        m = 0
    # 広げるのは小数3桁（0.001）まで。それより細かい値は、今までどおり「丸めて書くことはしません」で断る。
    return max(m, min(real_decimals(value), 3)) if m >= 0 else m


_INT_RE = re.compile(r"[+-]?[0-9]+")
_REAL_RE = re.compile(r"[+-]?[0-9]+([.][0-9]+)?")
INT_RANGE = {"byte": (-128, 127), "word": (-32768, 32767), "dword": (-2147483648, 2147483647)}


def encode_param_value(kind, text, dec=None):
    """書く値の文字 → cnc_wrparam のデータ部（番号と軸の4バイトは含まない）。

    浮動小数点を使わない。実数は「整数 = 値 × 10^桁数」にして、割り切れなければ断る
    （丸めて書かない。調査記録 §14 の 1000 倍ずれの事故と同じ種類の危険）。
    バイト型は読み戻しが符号つき（-128〜127）なので、その範囲だけ。128 以上の扱いは未確認。
    """
    t = str(text).strip()
    if kind == "bit":
        if not re.fullmatch(r"[01]{8}", t):
            raise FocasError("bad_args", message=f"ビット型は 0 と 1 の8桁で指定してください: {t!r}")
        return struct.pack("<B", int(t, 2))
    if kind in INT_RANGE:
        if not _INT_RE.fullmatch(t):
            raise FocasError("bad_args", message=f"整数で指定してください: {t!r}")
        v = int(t)
        lo, hi = INT_RANGE[kind]
        if not lo <= v <= hi:
            extra = "（128 以上の扱いは未確認です）" if kind == "byte" else ""
            raise FocasError("bad_args", message=f"{kind} 型に書ける範囲は {lo}〜{hi} です: {v}{extra}")
        return struct.pack({"byte": "<b", "word": "<h", "dword": "<i"}[kind], v)
    if kind == "real":
        if not _REAL_RE.fullmatch(t):
            raise FocasError("bad_args", message=f"数で指定してください: {t!r}")
        if dec is None:
            raise FocasError("bad_args", message="小数点以下の桁数が分かりません")
        if int(dec) < 0:
            raise FocasError("bad_args", reason="bad_decimals",
                             message=f"小数点以下の桁数が負です（{dec}）。この番号は書きません")
        scaled = Decimal(t) * (Decimal(10) ** int(dec))
        if scaled != scaled.to_integral_value():
            raise FocasError(
                "refused", reason="not_representable",
                message=f"{t} は小数点以下 {dec} 桁では書けません（丸めて書くことはしません）")
        n = int(scaled)
        if not -2147483648 <= n <= 2147483647:
            raise FocasError("bad_args", message=f"値が大きすぎます: {t}")
        return struct.pack("<ii", n, int(dec))
    raise FocasError("bad_args", message=f"知らない型です: {kind}")


_APP_COMMENT = re.compile(r"^(ND287|MEASURE|CARTO MEASURE|CARTO REPEAT|CARTO RETURN ZERO|CENTER HEIGHT)\b|BUNKATSU|SAIGEN")


def app_head_comment(data):
    """プログラムの頭（O番号の行）のコメント。focas_ops.head_comment と同じ（ヘルパーは単独で動くので写しを持つ）。"""
    if isinstance(data, (bytes, bytearray)):
        data = bytes(data).decode("ascii", "replace")
    for line in str(data).replace("\r", "\n").split("\n"):
        line = line.strip()
        if not line or line == "%":
            continue
        m = re.match(r"[Oo]\d+\s*\((.*?)\)", line)
        return m.group(1).strip() if m else ""
    return ""


def is_app_comment(comment):
    return bool(_APP_COMMENT.search(str(comment or "").upper()))


def _check_path(p):
    if not isinstance(p, str) or not p.startswith("//") or len(p) > 200:
        raise FocasError("bad_args", message="プログラムの場所は //CNC_MEM/... の形で指定してください")
    if "\0" in p or ".." in p.split("/") or not p.isascii():
        raise FocasError("bad_args", message="プログラムの場所に使えない文字があります")
    return p


# ---------------------------------------------------------------------------
# 機種ごとの手順
# ---------------------------------------------------------------------------

class Family:
    name = ""
    implemented = False


class Family31i(Family):
    """31i（実機確認済み）。フォルダで管理する。*4 と cnc_rdpdf_* を使う。"""
    name = "31i"
    implemented = True

    def prog_info(self, hp):
        buf = ctypes.create_string_buffer(12)
        hp.check("cnc_rdproginfo", hp.read_rc("cnc_rdproginfo", hp.h, ctypes.c_short(0),
                                              ctypes.c_short(12), buf))
        reg, unreg, used, unused = struct.unpack("<hhii", buf.raw)
        # raw: 生のバイト（16進）。機械によって読み方が合わないことがある（18号機で cnc_rdprgnum が合わなかった）ので、控えに残して後から照らせるようにする
        return {"registered": reg, "remaining": unreg, "used": used, "unused": unused, "raw": buf.raw.hex()}

    def _subdirs(self, hp, path):
        out, start, rc = [], 0, 0
        while True:
            def make():
                num = ctypes.c_short(10)
                req = ctypes.create_string_buffer(
                    path.encode().ljust(212, b"\0")[:212] + struct.pack("<hh", start, 0), 216)
                res = ctypes.create_string_buffer(40 * 10)
                return (hp.h, ctypes.byref(num), req, res), (num, res)
            rc, (num, res) = hp.call_retry("cnc_rdpdf_subdir", make)
            if rc in RC_LOST:
                raise _fail("cnc_rdpdf_subdir", rc)
            if rc != 0 or num.value <= 0:
                return out, rc
            for i in range(min(num.value, 10)):
                e = res.raw[i * 40:(i + 1) * 40]
                out.append(e[4:40].split(b"\0")[0].decode("ascii", "replace"))
            start += num.value
            hp.guard(len(out))

    def _entries(self, hp, path):
        out, start, rc = [], 0, 0
        while True:
            def make():
                num = ctypes.c_short(10)
                req = ctypes.create_string_buffer(
                    path.encode().ljust(212, b"\0")[:212] + struct.pack("<hhhh", start, 1, 0, 0), 220)
                res = ctypes.create_string_buffer(128 * 10)
                return (hp.h, ctypes.byref(num), req, res), (num, res)
            rc, (num, res) = hp.call_retry("cnc_rdpdf_alldir", make)
            if rc in RC_LOST:
                raise _fail("cnc_rdpdf_alldir", rc)
            if rc != 0 or num.value <= 0:
                return out, rc
            for i in range(min(num.value, 10)):
                e = res.raw[i * 128:(i + 1) * 128]
                kind = struct.unpack("<h", e[0:2])[0]
                y, mo, d, hh, mi = struct.unpack("<5h", e[2:12])
                size = struct.unpack("<i", e[20:24])[0]
                out.append({
                    "kind": kind,
                    "name": e[28:64].split(b"\0")[0].decode("ascii", "replace"),
                    "size": size,
                    "date": f"{y:04d}-{mo:02d}-{d:02d} {hh:02d}:{mi:02d}",
                    "comment": e[64:116].split(b"\0")[0].decode("cp932", "replace"),
                })
            start += num.value
            hp.guard(len(out))

    def prog_list(self, hp, path, recursive):
        todo, tree = [path], []
        while todo:
            p = todo.pop(0)
            subs, rs = self._subdirs(hp, p)
            items, ra = self._entries(hp, p)
            tree.append({
                "path": p, "folders": subs,
                "programs": [x for x in items if x["kind"] == 1],
                "rc_sub": rs, "rc_all": ra,
                # 正常な終わり: subdir は 0（件数 0）、alldir は 3。それ以外は読み切れていない
                "ok": rs == SUBDIR_END_RC and ra == ALLDIR_END_RC,
            })
            if not recursive:
                break
            todo += [p + s + "/" for s in subs]
            if len(tree) > 500:
                raise FocasError("refused", message="フォルダが多すぎます（500個で打ち切りました）")
        return tree

    def param_info(self, hp, start, count, emit):
        """型の表を読む。戻り値は (型の並び, 終わり方)。終わり方は
        {"complete", "last_rc", "next_no"}。途中で 0 以外が返ったら complete=False。"""
        types, s, batches = [], int(start), 0
        seen = set()
        last_rc, next_no = 0, 0
        while True:
            n = ctypes.c_ushort(count)
            buf = ctypes.create_string_buffer(6 + 4 * count)
            rc = hp.read_rc("cnc_rdparainfo", hp.h, ctypes.c_short(s), n, buf)
            if rc in RC_LOST or (rc != 0 and batches == 0):
                raise _fail("cnc_rdparainfo", rc)
            if rc != 0:
                last_rc, next_no = rc, s       # s は読もうとして失敗した先頭の番号
                break
            info_no, prev_no, next_no = struct.unpack("<hhh", buf.raw[:6])
            added, last = 0, -1
            for i in range(count):
                no, ty = struct.unpack("<hh", buf.raw[6 + 4 * i:10 + 4 * i])
                # 実際より多く読んだ分は 0 で埋まる。番号が増えない所で打ち切る
                if i > 0 and no <= last:
                    break
                last = no
                if no in seen:
                    continue
                seen.add(no)
                types.append([no, ty & 0xFFFF])
                added += 1
            batches += 1
            if added == 0 or next_no <= 0 or next_no <= s:
                break
            s = next_no
            hp.guard(batches)
            emit({"event": "progress", "done": len(types), "total": 0, "note": "型情報"})
        for no, ty in types:
            hp.types[no] = ty
        return types, {"complete": last_rc == 0, "last_rc": last_rc, "next_no": next_no}

    def type_of(self, hp, no):
        """1番号の型コード。表に無ければ 1件だけ読んで調べる（ptype_probe と同じ呼び方）。"""
        if no in hp.types:
            return hp.types[no]
        n = ctypes.c_ushort(1)
        buf = ctypes.create_string_buffer(10)
        rc = hp.read_rc("cnc_rdparainfo", hp.h, ctypes.c_short(no), n, buf)
        hp.check("cnc_rdparainfo", rc)
        rno, ty = struct.unpack("<hh", buf.raw[6:10])
        if rno != no:
            raise FocasError("focas", func="cnc_rdparainfo", rc=3, name=rc_name(3),
                             message=f"番号 {no} の型が取れませんでした")
        hp.types[no] = ty & 0xFFFF
        return hp.types[no]

    def param_read(self, hp, no, label, axis):
        ty = decode_type(self.type_of(hp, no))
        kind = ty["kind"]
        ax = axis_field(label) if axis is None else int(axis)
        buf = ctypes.create_string_buffer(16)
        # 長さは実機で通った値に合わせる（バイト型を 8 で読んだ呼び方）。4+型の大きさが 8 に
        # 届かない型は 8 にする。5 で通るかは未確認。実数は 12。
        rc = hp.read_rc("cnc_rdparam", hp.h, ctypes.c_short(no), ctypes.c_short(ax),
                        ctypes.c_short(max(4 + DATA_SIZE[kind], PARAM_MIN_LENGTH)), buf)
        hp.check("cnc_rdparam", rc)
        return {"no": no, "label": label or "", "axis": ax, "kind": kind,
                "value": parse_param_data(kind, buf.raw), "type_code": ty["code"]}

    def param_write(self, hp, no, label, value, verified):
        """パラメータ1件を cnc_wrparam で書く。書いたかどうかの確かめ（前後の読み）は呼ぶ側がする。

        - 「確認済みの型」（verified）に無い型は書かずに断る（実機で書いたことがあるのは
          byte/none だけ【事実】）。
        - 系統型・T 型（L1 T1 など）は軸の指し方が未確認なので断る（axis_field）。
        - EW_BUFFER（10）は待って同じ分を送り直す【仕様】。cnc_wrparam では実機で確かめていない
          （未確認）。上限時間で必ず抜ける。
          EW_BUSY（-1）は書込をやり直さない（書けたかどうかは呼ぶ側が読み戻して決める）。
        """
        ty = decode_type(self.type_of(hp, no))
        kind = ty["kind"]
        key = f"{kind}/{label_kind(label)}"
        mis = label_type_problem(ty["code"], label)
        if mis:
            raise FocasError("refused", reason="label_type_mismatch", key=key, message=mis)
        if key not in verified:
            raise FocasError(
                "refused", reason="unverified_kind", key=key,
                message=f"この型（{kind_label(key)}）は、この機種ではまだ書いたことがありません。"
                        "先に『同じ値を書く確認』をしてください")
        ax = axis_field(label)
        dec = None
        if kind == "real":                       # 書く前に読んで、機械の小数点以下の桁数を得る
            buf = ctypes.create_string_buffer(16)
            rc = hp.read_rc("cnc_rdparam", hp.h, ctypes.c_short(no), ctypes.c_short(ax),
                            ctypes.c_short(12), buf)
            hp.check("cnc_rdparam", rc)
            dec = write_decimals(struct.unpack("<ii", buf.raw[4:12])[1], value)
        data = struct.pack("<hh", no, ax) + encode_param_value(kind, value, dec)
        t0 = hp.clock()
        while True:
            rc = hp.api.cnc_wrparam(hp.h, ctypes.c_short(len(data)),
                                    ctypes.create_string_buffer(data, len(data)))
            if rc != RC_BUFFER:
                break
            if hp.clock() - t0 > PARAM_WRITE_LIMIT:
                raise FocasError("timeout", func="cnc_wrparam", seconds=PARAM_WRITE_LIMIT)
            hp.sleep(0.02)                        # 待って同じ分を送り直す【仕様。cnc_wrparam では未確認】
        hp.check("cnc_wrparam", rc)
        return {"no": no, "label": label or "", "axis": ax, "kind": kind, "key": key,
                "value": str(value), "length": len(data), "data_hex": data.hex(), "rc": rc}

    def pitch_info(self, hp):
        """使えるピッチ誤差補正データの点数（cnc_rdpitchinfo）。"""
        n = ctypes.c_short(0)
        hp.check("cnc_rdpitchinfo", hp.read_rc("cnc_rdpitchinfo", hp.h, ctypes.byref(n)))
        return {"use_no": n.value}

    def pitch_read(self, hp, start, end):
        """データ番号 start〜end（0 始まり）の値を cnc_rdpitchr で読む。1回 PITCH_CHUNK 点まで。"""
        if not (0 <= start <= end) or end - start + 1 > PITCH_CHUNK:
            raise FocasError("bad_args", message=f"一度に読めるのは {PITCH_CHUNK} 点までです（番号は 0 以上）")
        length = 6 + (end - start + 1)
        buf = ctypes.create_string_buffer(length + 8)
        hp.check("cnc_rdpitchr", hp.read_rc("cnc_rdpitchr", hp.h, ctypes.c_short(start),
                                            ctypes.c_short(end), ctypes.c_short(length), buf))
        return {"start": start, "end": end, "values": list(struct.unpack(f"<{end - start + 1}b", buf.raw[6:length]))}

    def pitch_write(self, hp, start, values):
        """データ番号 start から values を cnc_wrpitchr で書く。書いたかの確かめ（読み戻し）は呼ぶ側がする。"""
        if not isinstance(values, list) or not values or len(values) > PITCH_CHUNK \
                or not all(isinstance(v, int) and not isinstance(v, bool) for v in values):
            raise FocasError("bad_args", message=f"values は整数の並び（1〜{PITCH_CHUNK} 点）で渡してください")
        lo, hi = PITCH_VALUE_RANGE
        if start < 0 or any(not lo <= v <= hi for v in values):
            raise FocasError("bad_args", reason="pitch_range",
                             message=f"ピッチ誤差補正の値は {lo}〜{hi}（検出単位）の整数です（書きません）")
        end = start + len(values) - 1
        data = struct.pack("<hhh", start, 0, end) + struct.pack(f"<{len(values)}b", *values)
        t0 = hp.clock()
        while True:
            rc = hp.api.cnc_wrpitchr(hp.h, ctypes.c_short(len(data)),
                                     ctypes.create_string_buffer(data, len(data)))
            if rc != RC_BUFFER:
                break
            if hp.clock() - t0 > PARAM_WRITE_LIMIT:
                raise FocasError("timeout", func="cnc_wrpitchr", seconds=PARAM_WRITE_LIMIT)
            hp.sleep(0.02)
        hp.check("cnc_wrpitchr", rc)
        return {"start": start, "end": end, "count": len(values), "length": len(data), "rc": rc}

    def upload(self, hp, code, path, limit, emit, note):
        """cnc_upstart4 / cnc_upload4 / cnc_upend4 で読み切る。末尾 % で終わる。"""
        rc = hp.api.cnc_upstart4(hp.h, ctypes.c_short(code), path.encode("ascii"))
        if rc != 0:
            raise _fail("cnc_upstart4", rc)
        data, last, complete, empties = bytearray(), 0, False, 0
        t0 = hp.clock()
        chunks = 0
        try:
            while True:
                if hp.clock() - t0 > limit:
                    raise FocasError("timeout", func="cnc_upload4", seconds=limit)
                ln = ctypes.c_long(1280)
                buf = ctypes.create_string_buffer(1281)
                last = hp.api.cnc_upload4(hp.h, ctypes.byref(ln), buf)
                if last == RC_BUFFER:                # 待って同じ所を読み直す【事実】
                    hp.sleep(0.02)
                    continue
                if last != 0:
                    break
                chunk = buf.raw[:max(0, min(ln.value, 1280))]
                data += chunk
                chunks += 1
                empties = empties + 1 if not chunk else 0
                if empties > 1000:
                    break
                if len(data) > 1 and chunk.rstrip(b"\0").endswith(b"%"):
                    complete = True
                    break
                if chunks % 20 == 0:
                    emit({"event": "progress", "done": len(data), "total": 0, "note": note})
        finally:
            end_rc = hp.api.cnc_upend4(hp.h)
        if not complete:
            raise _fail("cnc_upload4", last if last != 0 else -99)
        return bytes(data), last, end_rc

    def prog_name_exists(self, hp, folder, number):
        """folder に O<number> があるか。あれば一覧の1件（名前・大きさ・日付）を返す。名前は数字で比べる
        （機械の一覧は O901 のように先頭の 0 を落として出す【事実】）。一覧を最後まで読めなければ例外。"""
        items, rc = self._entries(hp, folder)
        if rc != ALLDIR_END_RC:
            raise FocasError("incomplete", message=f"プログラムの一覧を最後まで読めませんでした（戻り値 {rc}）。"
                                                   "同じ番号があるか確かめられないので書きません")
        for it in items:
            m = re.fullmatch(r"[Oo]0*(\d+)", it["name"])
            if m and int(m.group(1)) == number:
                return it
        return None

    def prog_delete(self, hp, folder, name):
        """cnc_pdf_del で1本だけ消す。名前に / が入っていたら断る。"""
        if not re.fullmatch(r"O\d{1,8}", name or ""):
            raise FocasError("bad_args", message="消すプログラムの名前が正しくありません")
        rc = hp.api.cnc_pdf_del(hp.h, (folder + name).encode("ascii"))
        if rc != 0:
            raise _fail("cnc_pdf_del", rc)

    def download(self, hp, folder, data, limit, emit, note):
        """cnc_dwnstart4 / cnc_download4 / cnc_dwnend4 で data をそのまま送る（1280 バイトずつ）。
        cnc_dwnstart4 が失敗したら cnc_download4 は呼ばない。途中で失敗しても cnc_dwnend4 は呼ぶ。"""
        rc = hp.api.cnc_dwnstart4(hp.h, ctypes.c_short(0), folder.encode("ascii"))
        if rc != 0:
            raise _fail("cnc_dwnstart4", rc)
        pos, t0 = 0, hp.clock()
        try:
            while pos < len(data):
                if hp.clock() - t0 > limit:
                    raise FocasError("timeout", func="cnc_download4", seconds=limit)
                chunk = data[pos:pos + 1280]
                ln = ctypes.c_long(len(chunk))
                rc = hp.api.cnc_download4(hp.h, ctypes.byref(ln),
                                          ctypes.create_string_buffer(chunk, len(chunk)))
                if rc == RC_BUFFER:                  # 待って同じ所を送り直す【仕様。実機では未確認】
                    hp.sleep(0.02)
                    continue
                if rc != 0:
                    err = _fail("cnc_download4", rc)
                    err.detail.update(_where_in(data, pos, len(chunk)))      # 機械が断った所（バイト位置と、その前後の行）を残す
                    raise err
                sent = ln.value if 0 < ln.value <= len(chunk) else len(chunk)
                pos += sent
                emit({"event": "progress", "done": pos, "total": len(data), "note": note})
        finally:
            end_rc = hp.api.cnc_dwnend4(hp.h)
        return end_rc


class Family0iD(Family):
    name = "0i-D"


class Family0iF(Family31i):
    """0i-F（系列 D4F1・D6F1）。FOCAS の命令は 30i 系と同じ並び（FOCAS2 の説明書で 30i/31i と同じ組）。
    2026-12-05 実機（0i-F 版 22.0）: 状態の並びは 31i と同じ値の出方（自動 4・リセット 0・非常停止 1）。
    書込は「確認済みの型」を機種ごとに持つので、0i-F では同じ値を書く確認を通すまで書かない。"""
    name = "0i-F"
    implemented = True

class Family18i(Family):
    name = "18i"


FAMILY_CLASSES = {"31i": Family31i, "0i-D": Family0iD, "0i-F": Family0iF, "18i": Family18i}
ZERO_I_F_SERIES = ("D4F", "D6F", "D4G", "D6G")      # 0i-F（D4F/D6F）と 0i-F Plus（D4G/D6G。2026-12-18 35号機 D4G3 で読みを確かめた）


# ---------------------------------------------------------------------------
# ヘルパー本体
# ---------------------------------------------------------------------------

class Helper:
    """1本のスレッドで動く。機械との接続（ハンドル）は取ったスレッドで使う。"""

    def __init__(self, lib, sleep=time.sleep, clock=time.monotonic, families=None):
        self.api = Api(lib)
        self.sleep = sleep
        self.clock = clock
        self.families = dict(families or DEFAULT_FAMILIES)
        self.h = None
        self.family = None
        self.info = None
        self.types = {}
        self._guard_limit = 100000

    # --- 呼び出しの下請け -------------------------------------------------

    def read_rc(self, name, *args):
        """読む関数の呼び出し。EW_BUSY（処理中）は少し待って1回だけ読み直す。"""
        fn = getattr(self.api, name)
        rc = fn(*args)
        if rc == RC_BUSY:
            self.sleep(0.2)
            rc = fn(*args)
        return rc

    def call_retry(self, name, make_args, tries=DIR_BUSY_TRIES):
        """処理中（-1）なら短くあけて読み直す。読み直すたびに make_args() で引数を作り直す
        （前の呼び出しが書き換えた件数の欄を持ち越さない）。戻り値は (rc, make_args の2つ目)。"""
        fn = getattr(self.api, name)
        for i in range(max(1, tries)):
            args, extra = make_args()
            rc = fn(*args)
            if rc != RC_BUSY or i == tries - 1:
                return rc, extra
            self.sleep(0.2)

    def check(self, func, rc):
        if rc != 0:
            raise _fail(func, rc)

    def guard(self, n):
        if n > self._guard_limit:
            raise FocasError("refused", message="読み取りが終わらないので打ち切りました")

    def need_handle(self):
        if self.h is None:
            raise FocasError("not_connected", message="機械につながっていません")

    def need_family(self):
        self.need_handle()
        if self.family is None or not FAMILY_CLASSES[self.family].implemented:
            t = (self.info or {}).get("cnc_type", "?")
            raise FocasError("unsupported", cnc_type=t,
                             message=f"この機種（{t}i）はまだ対応していません")
        return FAMILY_CLASSES[self.family]()

    def close(self):
        if self.h is not None:
            try:
                self.api.cnc_freelibhndl(self.h)
            except Exception:
                pass
            self.h = None
            self.family = None
            self.info = None
            self.types = {}

    # --- 命令 ------------------------------------------------------------

    def cmd_connect(self, a, emit):
        host = a.get("host")
        if not isinstance(host, str) or not host or not host.isascii() or len(host) > 100:
            raise FocasError("bad_args", message="機械の IP アドレスが正しくありません")
        port = int(a.get("port", 8193))
        timeout = int(a.get("timeout", 10))
        if timeout < 1:                 # 0 以下は既定の 10 秒（アプリ側 focas_client.connect_timeout と同じ）
            timeout = 10
        if a.get("families"):
            self.families = {str(k): str(v) for k, v in a["families"].items()}
        self.close()
        h = ctypes.c_ushort(0)
        rc = self.api.cnc_allclibhndl3(host.encode("ascii"), ctypes.c_ushort(port),
                                       ctypes.c_long(timeout), ctypes.byref(h))
        if rc != 0:
            raise FocasError("connect", func="cnc_allclibhndl3", rc=rc, name=rc_name(rc))
        self.h = h
        try:
            info = self._sysinfo()
        except FocasError:
            self.close()
            raise
        self.info = info
        fam = self.families.get(info["cnc_type"])
        if fam is None and info["cnc_type"] == "0" and str(info.get("series") or "").upper().startswith(ZERO_I_F_SERIES):
            fam = "0i-F"                     # 0i-D とは系列で分ける（設定に無くても 0i-F は系列で決める）
        self.family = fam if fam in FAMILY_CLASSES else None
        return {"connected": True, "cnc_type": info["cnc_type"], "family": self.family,
                "supported": bool(self.family and FAMILY_CLASSES[self.family].implemented)}

    def cmd_disconnect(self, a, emit):
        self.close()
        return {"connected": False}

    def _sysinfo(self):
        buf = ctypes.create_string_buffer(64)
        self.check("cnc_sysinfo", self.read_rc("cnc_sysinfo", self.h, buf))
        return parse_sysinfo(buf.raw[:18])

    def cmd_identify(self, a, emit):
        self.need_handle()
        info = self._sysinfo()
        self.info = info
        out = dict(info)
        cid = (ctypes.c_ulong * 4)()
        rc = self.read_rc("cnc_rdcncid", self.h, cid)
        if rc in RC_LOST:
            raise _fail("cnc_rdcncid", rc)
        out["cnc_id"] = "-".join(f"{int(x) & 0xFFFFFFFF:08X}" for x in cid) if rc == 0 else None
        out["cnc_id_rc"] = rc
        n = ctypes.c_short(32)
        buf = ctypes.create_string_buffer(4 * 32)       # 実機で動いた大きさ（focas_exec.py）
        rc = self.read_rc("cnc_rdaxisname", self.h, ctypes.byref(n), buf)
        names = None
        if rc == 0:
            names = []
            for i in range(max(0, min(n.value, 32))):
                c, s = buf.raw[2 * i], buf.raw[2 * i + 1]
                nm = chr(c) if 32 < c < 127 else "?"
                names.append(nm + (chr(s) if 32 < s < 127 else ""))
        out["axis_names"] = names
        out["axis_names_rc"] = rc
        out["soft"], out["servo"], out["soft_rc"] = self._syssoft()
        out["family"] = self.family
        out["supported"] = bool(self.family and FAMILY_CLASSES[self.family].implemented)
        return out

    def _syssoft(self):
        """(ソフトの一覧, サーボの「系列/版数」, 戻り値)。読めない機械・DLL では ([], "", 戻り値) で、止めない。"""
        try:
            fn_ok = hasattr(self.api, "cnc_rdsyssoft3")
        except Exception:
            fn_ok = False
        if not fn_ok:
            return [], "", None
        num = ctypes.c_short(SYSSOFT_MAX)
        start = ctypes.c_short(1)
        buf = ctypes.create_string_buffer(SYSSOFT_ITEM * SYSSOFT_MAX + 64)
        rc = self.read_rc("cnc_rdsyssoft3", self.h, ctypes.c_short(0), ctypes.byref(num),
                          ctypes.byref(start), buf)
        if rc in RC_LOST:
            raise _fail("cnc_rdsyssoft3", rc)
        if rc != 0:
            return [], "", rc
        soft = parse_syssoft3(buf.raw, num.value)
        return soft, servo_text(soft), rc

    def cmd_status(self, a, emit):
        self.need_handle()
        st = (ctypes.c_short * 16)()
        self.check("cnc_statinfo", self.read_rc("cnc_statinfo", self.h, st))
        out = parse_statinfo(list(st))
        # 数値の読み（MDI・リセット等）は 31i の並びで確かめたもの。ほかの機種では
        # 並びが違うかもしれないので、生の数値だけ返す。
        out["interpreted"] = bool(self.family and FAMILY_CLASSES[self.family].implemented)
        if not out["interpreted"]:
            out["text"] = {}
        elif out["values"]["alarm"] == 1 and not self._alarm_reason(out["values"]):
            out["text"]["alarm"] = PWE_ONLY_TEXT          # 書込許可が入っているだけ。故障のアラームと取り違えて止めない
        blk = ctypes.c_long(0)                     # 実行したブロックの数（停止の区切りを見分ける。読めなければ出さない）
        try:
            if self.read_rc("cnc_rdblkcount", self.h, ctypes.byref(blk)) == 0:
                out["blk"] = int(blk.value)
        except AttributeError:
            pass
        return out

    def cmd_alarms(self, a, emit):
        self.need_handle()
        want = 10
        num = ctypes.c_short(want)
        buf = ctypes.create_string_buffer(44 * want)
        self.check("cnc_rdalmmsg", self.read_rc("cnc_rdalmmsg", self.h, ctypes.c_short(-1),
                                                ctypes.byref(num), buf))
        items = parse_alarms(buf.raw, num.value)
        return {"count": len(items), "alarms": items, "truncated": num.value >= want}

    def cmd_prog_info(self, a, emit):
        return self.need_family().prog_info(self)

    def cmd_prog_list(self, a, emit):
        fam = self.need_family()
        path = _check_path(a.get("path", "//CNC_MEM/"))
        tree = fam.prog_list(self, path, bool(a.get("recursive")))
        return {"tree": tree} if a.get("recursive") else tree[0]

    def cmd_prog_read(self, a, emit):
        fam = self.need_family()
        path = _check_path(a.get("path"))
        data, last, end_rc = fam.upload(self, 0, path, float(a.get("limit", PROG_READ_LIMIT)), emit,
                                        path.rsplit("/", 1)[-1])
        return _data_result(data, last, end_rc)

    def cmd_prog_write(self, a, emit):
        """測定プログラム1本を書く。**同じ番号があれば書かずに exists=True を返す**（人に確認するため）。
        上書きは overwrite=True のときだけ（その1本だけを cnc_pdf_del で消してから書く）。
        data は base64。1バイトも変えずに送る。運転中・動作中・非常停止中は書かない。"""
        fam = self.need_family()
        folder = _check_path(a.get("folder"))
        if not folder.endswith("/") or folder.count("/") < 4:
            raise FocasError("bad_args", message="書き込み先は //CNC_MEM/USER/PATH1/ のようなフォルダで指定してください")
        number = a.get("number")
        if not isinstance(number, int) or isinstance(number, bool) or not 1 <= number <= 99999999:
            raise FocasError("bad_args", message="プログラム番号が正しくありません")
        try:
            data = base64.b64decode(a.get("data") or "", validate=True)
        except ValueError:
            raise FocasError("bad_args", message="data は base64 で渡してください")
        if not data or len(data) > 4 * 1024 * 1024:
            raise FocasError("bad_args", message="書く中身が空か大きすぎます")
        if a.get("sha256") and hashlib.sha256(data).hexdigest() != a["sha256"]:
            raise FocasError("bad_args", message="中身が送る前と一致しません（送る途中で壊れました）")
        overwrite = a.get("overwrite") is True
        name = f"O{number}"
        # 状態の最終確認（アプリ側の確認とは別に、ヘルパーでも見る）
        st = (ctypes.c_short * 16)()
        self.check("cnc_statinfo", self.read_rc("cnc_statinfo", self.h, st))
        v = parse_statinfo(list(st))["values"]
        if v["run"] != 0 or v["motion"] != 0 or v["emergency"] != 0:
            raise FocasError("refused", message="機械が運転中・動作中・非常停止中です。書きません",
                             values=v)
        exist = fam.prog_name_exists(self, folder, number)
        if exist is not None and not overwrite:
            return {"written": False, "exists": True, "name": name, "path": folder + name,
                    "existing": exist}
        deleted = False
        if exist is not None:
            fam.prog_delete(self, folder, exist["name"])
            deleted = True
        end_rc = fam.download(self, folder, data, float(a.get("limit", PROG_WRITE_LIMIT)), emit, name)
        return {"written": True, "exists": exist is not None, "deleted": deleted, "name": name,
                "path": folder + name, "size": len(data), "end_rc": end_rc,
                "sha256": hashlib.sha256(data).hexdigest()}

    def cmd_prog_delete_app(self, a, emit):
        """このアプリが作った測定プログラムを1本だけ消す（2026-12-05 利用者: 機械に増えた古いものを片付ける）。
        消す前に機械から中身を読み直し、頭のコメントがアプリの印（ND287 など）で、アプリが見せたコメント
        （comment）と同じときだけ消す。手で作ったものは消さない。運転中・動作中・非常停止中は消さない。"""
        fam = self.need_family()
        folder = _check_path(a.get("folder"))
        if not folder.endswith("/") or folder.count("/") < 4:
            raise FocasError("bad_args", message="場所は //CNC_MEM/USER/PATH1/ のようなフォルダで指定してください")
        number = a.get("number")
        if not isinstance(number, int) or isinstance(number, bool) or not 1 <= number <= 99999999:
            raise FocasError("bad_args", message="プログラム番号が正しくありません")
        want = str(a.get("comment") or "")
        st = (ctypes.c_short * 16)()
        self.check("cnc_statinfo", self.read_rc("cnc_statinfo", self.h, st))
        v = parse_statinfo(list(st))["values"]
        if v["run"] != 0 or v["motion"] != 0 or v["emergency"] != 0:
            raise FocasError("refused", message="機械が運転中・動作中・非常停止中です。消しません", values=v)
        exist = fam.prog_name_exists(self, folder, number)
        if exist is None:
            return {"deleted": False, "missing": True, "name": f"O{number}"}
        data, _last, _end = fam.upload(self, 0, folder + exist["name"], float(PROG_READ_LIMIT), emit, exist["name"])
        head = app_head_comment(data)
        if not is_app_comment(head) or head != want:
            raise FocasError("refused", message=f"O{number} はこのアプリが作ったものと確かめられないので消しません（先頭のコメント: {head or 'なし'}）")
        fam.prog_delete(self, folder, exist["name"])
        return {"deleted": True, "name": exist["name"], "comment": head}

    def cmd_prog_delete_same(self, a, emit):
        """人が選んだプログラムを1本だけ消す（枠を空けて、後で戻すため。2026-12-23）。機械から読み直した中身が、
        控えの sha256 と同じときだけ消す。O8000 以上・運転中・動作中・非常停止中・選ばれている番号は消さない。"""
        fam = self.need_family()
        folder = _check_path(a.get("folder"))
        if not folder.endswith("/") or folder.count("/") < 4:
            raise FocasError("bad_args", message="場所は //CNC_MEM/USER/PATH1/ のようなフォルダで指定してください")
        number, want = a.get("number"), a.get("sha256")
        if not isinstance(number, int) or isinstance(number, bool) or not 1 <= number < 8000:
            raise FocasError("bad_args", message="消せるのは O1〜O7999 だけです")
        if not isinstance(want, str) or not re.fullmatch(r"[0-9a-f]{64}", want):
            raise FocasError("bad_args", message="控えの中身の印（sha256）を渡してください")
        exist = fam.prog_name_exists(self, folder, number)
        if exist is None:
            return {"deleted": False, "missing": True, "name": f"O{number}"}
        data, _last, _end = fam.upload(self, 0, folder + exist["name"], float(PROG_READ_LIMIT), emit, exist["name"])
        if hashlib.sha256(data).hexdigest() != want:
            raise FocasError("refused", message=f"O{number} の中身が控えと違うので消しません")
        if self.cmd_prog_number({}, emit).get("main") == number:
            raise FocasError("refused", message=f"O{number} はいま選ばれているので消しません")
        st = (ctypes.c_short * 16)()                     # 読むのに時間がかかるので、状態は消す直前に見る
        self.check("cnc_statinfo", self.read_rc("cnc_statinfo", self.h, st))
        v = parse_statinfo(list(st))["values"]
        if v["run"] != 0 or v["motion"] != 0 or v["emergency"] != 0:
            raise FocasError("refused", message="機械が運転中・動作中・非常停止中です。消しません", values=v)
        fam.prog_delete(self, folder, exist["name"])
        return {"deleted": True, "name": exist["name"]}

    def cmd_param_info(self, a, emit):
        fam = self.need_family()
        count = max(1, min(int(a.get("count", 100)), 100))
        types, end = fam.param_info(self, int(a.get("start", 0)), count, emit)
        return {"count": len(types), "types": types, **end}

    def cmd_param_read(self, a, emit):
        fam = self.need_family()
        return fam.param_read(self, int(a["no"]), a.get("label", ""), a.get("axis"))

    def cmd_param_read_many(self, a, emit):
        fam = self.need_family()
        items = a.get("items")
        if not isinstance(items, list) or len(items) > 500:
            raise FocasError("bad_args", message="一度に読めるのは 500 件までです")
        out = []
        for it in items:
            try:
                out.append(dict(ok=True, **fam.param_read(
                    self, int(it["no"]), it.get("label", ""), it.get("axis"))))
            except FocasError as e:
                if e.kind in ("lost", "not_connected", "unsupported"):
                    raise
                out.append({"ok": False, "no": it.get("no"), "label": it.get("label", ""),
                            "error": e.as_dict()})
        return {"items": out}

    def cmd_param_write(self, a, emit):
        fam = self.need_family()
        verified = a.get("verified")
        if not isinstance(verified, list) or not all(isinstance(x, str) for x in verified):
            raise FocasError("bad_args", message="verified（確認済みの型の一覧）を渡してください")
        if not isinstance(a.get("value"), str):
            raise FocasError("bad_args", message="value は文字で渡してください")
        return fam.param_write(self, int(a["no"]), a.get("label", ""), a["value"], verified)

    def cmd_param_dump(self, a, emit):
        fam = self.need_family()
        kind = a.get("kind")
        if kind not in DUMP_KINDS:
            raise FocasError("bad_args", message=f"知らない種別です: {kind}")
        data, last, end_rc = fam.upload(self, DUMP_KINDS[kind], "", float(a.get("limit", PARAM_DUMP_LIMIT)),
                                        emit, kind)
        out = _data_result(data, last, end_rc)
        out["kind"] = kind
        return out

    def cmd_pitch_info(self, a, emit):
        return self.need_family().pitch_info(self)

    def cmd_pitch_read(self, a, emit):
        return self.need_family().pitch_read(self, int(a["start"]), int(a["end"]))

    def cmd_pitch_write(self, a, emit):
        return self.need_family().pitch_write(self, int(a["start"]), a.get("values"))

    def _pmc_range(self, area, s, e):
        """PMC の s〜e バイトを読む（pmc_rdpmcrng・バイト単位）。読むだけ。"""
        n = e - s + 1
        length = 8 + n
        buf = ctypes.create_string_buffer(max(length, 16))
        self.check("pmc_rdpmcrng", self.read_rc(
            "pmc_rdpmcrng", self.h, ctypes.c_short(PMC_AREAS[area]), ctypes.c_short(0),
            ctypes.c_ushort(s), ctypes.c_ushort(e), ctypes.c_ushort(length), buf))
        return list(buf.raw[8:8 + n])

    def cmd_pmc_read(self, a, emit):
        """PMC の信号を読むだけ（pmc_rdpmcrng・バイト単位）。G・F・X・Y・T・K・C・D だけ、1回 32 バイトまで。
        使い道: 軸取り外しの信号（G0124 DTCHx・F0110 MDTCHx）。会社の機械は操作盤のスイッチから
        ラダー経由で外すので、パラメータ 12 だけでは分からない（2026-12-05）。"""
        self.need_handle()
        area = str(a.get("area", "")).upper()
        if area not in PMC_AREAS:
            raise FocasError("bad_args", message="読める PMC の種類は G・F・X・Y・T・K・C・D だけです")
        try:
            s, e = int(a.get("start")), int(a.get("end", a.get("start")))
        except (TypeError, ValueError):
            raise FocasError("bad_args", message="PMC のアドレスが正しくありません")
        if s < 0 or e < s or e - s >= 32 or e > 9999:
            raise FocasError("bad_args", message="PMC は1回に 32 バイトまで読めます")
        return {"area": area, "start": s, "end": e, "bytes": self._pmc_range(area, s, e)}

    def cmd_pmc_dump(self, a, emit):
        """PMC の T・K・C・D（タイマ・キープリレー・カウンタ・データ表）を、先頭から終わりまで読む（控え用。読むだけ）。
        領域の大きさは機械ごとに違うので、読めなくなった所を終わりとする（32 バイトずつ読み、
        失敗したら半分にして、1 バイトでも失敗したところまで）。ラダーのプログラム本体ではない。
        1つも読めなければ count=0 を返す（呼ぶ側が「読めなかった」と扱う）。実機未確認。"""
        self.need_handle()
        area = str(a.get("area", "")).upper()
        if area not in ("T", "K", "C", "D"):
            raise FocasError("bad_args", message="控えに取れるのは T・K・C・D です")
        cap = 10000
        out, pos = [], 0
        while pos < cap:
            n = min(32, cap - pos)
            while n >= 1:
                try:
                    out += self._pmc_range(area, pos, pos + n - 1)
                    pos += n
                    break
                except FocasError as e:
                    if e.kind in ("lost", "timeout", "not_connected"):
                        raise
                    n //= 2
            else:
                break                     # 1 バイトも読めない所が、領域の終わり
        return {"area": area, "count": len(out), "capped": pos >= cap,
                "data": base64.b64encode(bytes(out)).decode("ascii")}

    def _pmc_read_byte(self, byte):
        buf = ctypes.create_string_buffer(16)
        self.check("pmc_rdpmcrng", self.read_rc(
            "pmc_rdpmcrng", self.h, ctypes.c_short(PMC_AREAS["G"]), ctypes.c_short(0),
            ctypes.c_ushort(byte), ctypes.c_ushort(byte), ctypes.c_ushort(9), buf))
        return buf.raw[8]

    def _pmc_write_g_byte(self, byte, value):
        """G 信号の1バイトを書く（pmc_wrpmcrng。cycle_start と pmc_set のモードからだけ呼ぶ）。IODBPMC: 型2つ・開始・終了・データ。"""
        buf = ctypes.create_string_buffer(
            struct.pack("<hhHH", PMC_AREAS["G"], 0, byte, byte) + bytes([value & 0xFF]), 28)
        for _ in range(5):
            rc = self.api.pmc_wrpmcrng(self.h, ctypes.c_ushort(9), buf)
            if rc != RC_BUSY:
                break
            self.sleep(0.1)
        self.check("pmc_wrpmcrng", rc)

    def _alarm_reason(self, v):
        """起動・呼び出しを断るアラームの理由（空なら断らない）。
        書込許可（SW0100）だけの時は断らない: 許可を入れているあいだ、状態の alarm はずっと 1 になる
        （2026-12-23 23号機で確認。これで起動がいつも断られていた）。ほかが1つでもある・読めない・数が合わない時は断る。
        機械そのものが SW0100 のあいだ起動を受け付けるかは、ここでは決めない（受け付けなければ started=false で返る）。"""
        if v["alarm"] != 1:
            return ""
        try:
            r = self.cmd_alarms({}, None)
        except FocasError:
            return "アラームが出ています（中身が読めません）"
        items = r["alarms"]
        other = [str(x["code"]) for x in items if not (x["type"] == 0 and x["no"] == 100)]
        if other:
            return "アラームが出ています（" + "・".join(other) + "）"
        if not items or r["truncated"]:
            return "アラームが出ています（中身を全部は読めません）"
        return ""

    def cmd_cycle_start(self, a, emit):
        """サイクルスタートの信号（ST。既定 G0007.2）を1回だけ入れて戻し、動き出したかを読む。
        cnc_start は使わない（決まり）。ゆうさん 2026-12-16「FOCASでもいいよ」。**実機は未確認**:
        ラダーが操作盤のキーで ST を上書きしている機械では、ここで書いても動かないことがある（その場合は
        seen_on=false・started=false で返し、起動しなかったと分かるようにする）。
        呼ぶ側（アプリ）は、設定で許可したうえで、人が機械の前で押した確認のあとにだけ呼ぶ。
        確認の印（confirm）が違えば何も書かない。"""
        if a.get("confirm") != CYCLE_START_CONFIRM:
            raise FocasError("bad_args", message="確認の印がありません。起動しません")
        try:
            byte, bit = int(a.get("byte", 7)), int(a.get("bit", 2))
            hold, wait = float(a.get("hold", 0.5)), float(a.get("wait", 5.0))
        except (TypeError, ValueError):
            raise FocasError("bad_args", message="起動の信号の指定が正しくありません")
        if not (0 <= byte <= 9999 and 0 <= bit <= 7 and 0.2 <= hold <= 2.0 and 1.0 <= wait <= 15.0):
            raise FocasError("bad_args", message="起動の信号の指定が範囲の外です")
        self.need_handle()
        v = self.cmd_status({}, emit)["values"]
        why = []
        if v["emergency"] != 0:
            why.append("非常停止中です")
        al = self._alarm_reason(v)
        if al:
            why.append(al)
        resume = a.get("resume_program")                # M00 の止まりから続きを始めるとき、実行中のはずのプログラム番号
        if a.get("require_reset") and resume is None and v["run"] != 0:
            why.append("機械がリセット状態ではありません（止まったままのプログラムが途中から動きます）")
        if resume is not None:
            try:
                resume = int(resume)
            except (TypeError, ValueError):
                raise FocasError("bad_args", message="続きから始めるプログラム番号が正しくありません")
            if v["run"] in (3, 4) or v["motion"] != 0:
                why.append("機械が動いています")
            elif v["run"] == 0:                         # リセット状態で起動すると、続きでなく頭から走る
                why.append("機械はリセット状態です（起動すると頭から走ります）")
            elif v["run"] == 2:                         # 送り停止は人が止めたもの。アプリは解かない
                why.append("送り停止中です（人が止めたものはアプリが再開しません）")
            else:                                       # M00 の止まり（STOP）。条件はプログラム番号が合うこと
                try:
                    f0 = self._pmc_read_f_byte(0)
                    g8 = self._pmc_read_byte(8)
                except FocasError:
                    f0 = g8 = None
                if f0 is None:
                    why.append("送り停止の信号（F0・G8）が読めません")
                else:
                    if f0 & 0x10:
                        why.append("送り停止中です（F0.4 SPL）")
                    if not g8 & 0x20:
                        why.append("送り停止の信号が入っています（G8.5 *SP が0）")
                    if g8 & 0x80:
                        why.append("外部リセットの信号が入っています（G8.7 ERS）")
                try:
                    cur = self.cmd_prog_number({}, emit).get("main")
                except FocasError:
                    cur = None
                if cur != resume:
                    why.append(f"実行中のプログラムが O{resume} と確かめられません（{'読めません' if cur is None else f'O{cur}'}）")
        elif v["run"] in (2, 3, 4) or v["motion"] != 0:
            why.append("機械が動いているか、一時停止中です")
        if resume is None and not self._pmc_read_byte(8) & 0x20:     # *SP=0 の間は、23号機では起動の信号が効かなかった（2026-12-23）。*SP はアプリから書かない
            why.append(HOLD_LEFT_TEXT)
        if v["aut"] != 1:
            why.append("モードがメモリ（MEM）ではありません")
        if self._pmc_read_byte(12) == 0xFF:        # G0012（送りオーバーライド。255−％）が 0%: 起動しても動かず、運転中のまま止まる（2026-12-21 18号機）
            why.append("送りオーバーライドが0%です（操作盤のつまみを100%側へ回してください）")
        expect = a.get("expect_program")                  # 起動してよいのは、この番号が選ばれている時だけ（O0002 が選ばれたまま起動しかけた 2026-12-21）
        if expect is not None:
            try:
                cur_main = self.cmd_prog_number({}, emit).get("main")
            except FocasError:
                cur_main = None
            if cur_main is not None and cur_main != int(expect):
                why.append(f"O{int(expect)} が選ばれていません（いま O{cur_main}）")
        flags = self._run_flags()
        for k in ("sbk", "dry", "mlk"):                   # シングルブロック・ドライラン・機械ロックが入っていると、起動しても1行ずつ止まる／動かない（2026-12-21 18号機はシングルブロックだった）
            if flags.get(k):
                why.append(RUN_FLAG_NAMES[k] + "が入っています")
        if why:
            raise FocasError("not_ready", message="起動しません: " + "・".join(why))
        mask = 1 << bit
        blk_before = self.cmd_status({}, emit).get("blk")
        before = self._pmc_read_byte(byte)
        if before & mask:
            raise FocasError("not_ready", message="起動の信号がもう入っています。起動しません")
        seen_on = False
        burst = bool(a.get("burst"))
        burst_n = 0
        # 起動前は消えていた運転中の印（F0.5 STL・F0.7 OP）が立つのを、信号を入れてから見終わるまで細かく読み続ける。
        # M00 の止まりでは OP がもう 1 なので、新しく立った分だけを数える。gap=読みが空いた最長の秒数（空きが長いと、一瞬の運転を見逃す）
        f0_before = self._auto_bits()
        seen = {"ran": False, "last": self.clock(), "gap": 0.0}
        # 1回目の起動が効かない事がある（2026-12-23 23号機 19:03:56・19:11:36、理由は未確定）。後で比べられるよう、変わり目の時刻を残す
        t_on, trace = self.clock(), []
        chosen = getattr(self, "_selected_at", None)

        def mark(what, value):
            if not any(w == what for _, w, _v in trace) or [v for _, w, v in trace if w == what][-1] != value:
                if len(trace) < 60:
                    trace.append([round(self.clock() - t_on, 2), what, value])

        def look():
            bits = self._auto_bits()
            mark("F0", bits)
            if bits is not None and f0_before is not None:
                now = self.clock()
                seen["gap"], seen["last"] = max(seen["gap"], now - seen["last"]), now
                seen["ran"] = seen["ran"] or bool(bits & ~f0_before)
            return seen["ran"]
        diag = {"g_before": self._diag_range("G", 7, 8), "f_before": self._diag_range("F", 0, 1)}
        try:
            self._pmc_write_g_byte(byte, before | mask)
            seen_on = bool(self._pmc_read_byte(byte) & mask)
            look()
            diag["g_on"] = self._diag_range("G", 7, 8)        # 書いた直後（ラダーが上書きしていれば ST が 0 に戻っている）
            t_end = self.clock() + hold
            while not look() and self.clock() < t_end:         # 始まったのを見たら、すぐ信号を戻す（続けて書く形で、短いプログラムが2度走った。2026-12-23 23号機）
                self.sleep(0.02 if burst else min(0.05, hold))
                if burst and not look():                       # ラダーが毎スキャン G7.2 を書き直す機械: CNC が拾うまで何度も書く
                    self._pmc_write_g_byte(byte, before | mask)
                    burst_n += 1
            diag["g_hold"] = self._diag_range("G", 7, 8)
            look()
        finally:
            try:
                cur = self._pmc_read_byte(byte)       # 戻す前に読み直す（ほかのビットは触らない）
                self._pmc_write_g_byte(byte, cur & ~mask)
            except FocasError as e:
                raise FocasError("st_stuck", message="STを戻せませんでした。操作盤の送り停止かリセットで止めてください",
                                 detail=e.as_dict())
        started = False
        blk_moved = False
        t0, asked = self.clock(), None
        while True:
            look()                                        # 信号を戻した時に始まる機械もあるので、戻した後も細かく読む
            if asked is None or seen["ran"] or self.clock() - asked >= 0.2:
                asked = self.clock()
                got = self.cmd_status({}, emit)
                st = got["values"]
                mark("run", st["run"])
                if blk_before is not None and got.get("blk") is not None and got["blk"] != blk_before:
                    blk_moved = True                      # 信号は受け付けられた（すぐまた止まっても分かる）
                if seen["ran"] or st["run"] == 3 or st["motion"] == 1:
                    started = True
                    break
            if self.clock() - t0 >= wait:
                break
            self.sleep(0.05)
        # 始まったのを見ていないが、「始まっていない」とも言い切れない（読みが空いた・印が読めない・ブロックが進んだ跡がある）
        unsure = not started and (blk_moved or f0_before is None or max(seen["gap"], self.clock() - seen["last"]) > START_GAP)
        diag["g_after"] = self._diag_range("G", 7, 8)
        diag["g12"] = self._diag_range("G", 12, 12)               # 送りオーバーライド（255−％）
        diag["g44"] = self._diag_range("G", 44, 44)               # G44.1 マシンロック
        diag["g124"] = self._diag_range("G", 124, 124)            # 軸取り外し（指令）
        diag["f110"] = self._diag_range("F", 110, 110)            # 軸取り外し（完了）
        diag["f_after"] = self._diag_range("F", 0, 1)           # F0.5=STL（起動中ランプ）・F0.7=OP（自動運転中）
        diag["flags"] = flags
        diag["burst_writes"] = burst_n
        diag["since_select"] = None if chosen is None else round(t_on - chosen, 2)      # 番号を選んでから信号を入れるまで
        diag["hold"] = hold
        diag["trace"] = trace                                     # [信号を入れてからの秒, 何が, 変わった後の値]（F0 は STL・OP だけ）
        diag["read_gap"] = round(seen["gap"], 3)
        return {"address": f"G{byte:04d}.{bit}", "seen_on": seen_on, "started": started, "blk_moved": blk_moved,
                "unsure": unsure,                     # True なら、呼ぶ側は起動を自動で送り直さない（同じプログラムが2度走る）
                "pwe_shown": v["alarm"] == 1,         # ここまで来て alarm=1 なら、出ているのは SW0100 だけ
                "status": st, "diag": diag}

    def _auto_bits(self):
        """自動運転の印（F0.5=STL・F0.7=OP）だけを取り出す（読むだけ）。読めなければ None。
        M30だけのプログラムでは STL は見えず OP だけが約0.2秒立った（2026-12-23 23号機 F0=40→C0）。"""
        try:
            return self._pmc_read_f_byte(0) & 0xA0
        except FocasError:
            return None

    def _run_flags(self):
        """運転に効く操作盤のスイッチを PMC から読む（読むだけ）。読めなければ None。
        sbk=シングルブロック(G46.1 または F4.3 MSBK)・dry=ドライラン(G46.7)・mlk=機械ロック(G44.1)・skip=ブロックスキップ(G44.0)。
        オプショナルストップ(M01)の番地は確かめていないので読まない。"""
        out = {}
        try:
            g44, g46, f4 = (self._pmc_read_byte(44), self._pmc_read_byte(46), self._pmc_read_f_byte(4))
        except FocasError:
            return {"sbk": None, "dry": None, "mlk": None, "skip": None}
        out["sbk"] = bool(g46 & 0x02 or f4 & 0x08)
        out["dry"] = bool(g46 & 0x80)
        out["mlk"] = bool(g44 & 0x02)
        out["skip"] = bool(g44 & 0x01)
        return out

    def _pmc_read_f_byte(self, byte):
        return self._pmc_range("F", byte, byte)[0]

    def cmd_run_flags(self, a, emit):
        """シングルブロック・ドライラン・機械ロック・ブロックスキップの今の状態を読む（読むだけ）。"""
        self.need_handle()
        return self._run_flags()

    def _diag_range(self, area, s, e):
        """起動の診断用に PMC を読む（G7〜G8・F0〜F1）。読めなければ None（診断のためだけなので、失敗しても起動の結果は変えない）。"""
        try:
            return self._pmc_range(area, s, e)
        except FocasError:
            return None

    def _stat_values(self):
        st = (ctypes.c_short * 16)()
        self.check("cnc_statinfo", self.read_rc("cnc_statinfo", self.h, st))
        return parse_statinfo(list(st))["values"]

    def cmd_pmc_set(self, a, emit):
        """モードの信号だけ書く。人が画面で押したとき（approved=True）だけ。起動は cycle_start。
        name=mode: G0043 の下位3ビットを value（0〜7）にする。運転中・一時停止・動作中は断る。
        書く前後の値と運転状態を返す。ラダーが書き戻して値が保たれなかったときは held=False。"""
        self.need_handle()
        if a.get("approved") is not True:
            raise FocasError("bad_args", message="人が画面で押したときだけ書けます（approved が必要です）")
        name = a.get("name")
        spec = PMC_SET_SPECS.get(name)
        if spec is None:
            raise FocasError("bad_args", message="書ける信号は mode だけです（起動は cycle_start）")
        mask, addr = spec["mask"], spec["addr"]
        v = self._stat_values()
        if v["motion"] != 0 or v["run"] in (2, 3, 4):
            raise FocasError("refused", message="運転中・一時停止中・動作中は書きません", status=v)
        before = self._pmc_read_byte(addr)
        if name == "mode":
            try:
                value = int(a.get("value"))
            except (TypeError, ValueError):
                raise FocasError("bad_args", message="value（0〜7）が要ります")
            if not 0 <= value <= 7:
                raise FocasError("bad_args", message="value は 0〜7 です")
            new = (before & ~mask & 0xFF) | value
            if new == before:
                return {"name": name, "changed": False, "before": before, "after": before, "held": True,
                        "status": v}
            self._pmc_write_g_byte(addr, new)
            self.sleep(0.5)
            after = self._pmc_read_byte(addr)
            v2 = self._stat_values()
            return {"name": name, "changed": True, "wrote": new, "before": before, "after": after,
                    "held": after == new, "aut_before": v["aut"], "aut_after": v2["aut"], "status": v2}
    def cmd_prog_select(self, a, emit):
        """メモリのプログラムを O番号で呼び出す（cnc_search）。承認つき(approved=True)だけ。
        運転中・一時停止・動作中・非常停止・アラームのときは断る。呼び出したあと cnc_rdprgnum で読み戻し、
        selected=True/False を返す（False なら呼び出せていない）。"""
        self.need_handle()
        if a.get("approved") is not True:
            raise FocasError("bad_args", message="人が画面で押したときだけ呼び出せます（approved が必要です）")
        try:
            no = int(a.get("number"))
        except (TypeError, ValueError):
            raise FocasError("bad_args", message="number（プログラム番号）が要ります")
        if not 1 <= no <= 9999:
            raise FocasError("bad_args", message="プログラム番号は 1〜9999 です")
        v = self._stat_values()
        al = self._alarm_reason(v)
        if v["motion"] != 0 or v["run"] in (2, 3, 4) or v["emergency"] != 0 or al:
            raise FocasError("refused", message="運転中・動作中・非常停止・アラームのときは呼び出しません" + (f"（{al}）" if al else ""), status=v)
        before = self.cmd_prog_number({}, emit)
        self.check("cnc_search", self.read_rc("cnc_search", self.h, ctypes.c_short(no)))
        self._selected_at = self.clock()
        after = self.cmd_prog_number({}, emit)
        for _ in range(3):                     # 選んだ直後は機械の読みが前のままのことがある（2026-12-21 18号機の偽の「選べていない」）。読み直してから判断する
            if after.get("main") is None or after.get("main") == no:
                break
            self.sleep(0.3)
            after = self.cmd_prog_number({}, emit)
        # 読み戻せないとき（main=None）: cnc_search が成功(戻り値0)なので「選べた」とするが、確かめられていない（verified=False）と返す
        readable = after.get("main") is not None
        return {"number": no, "before": before, "after": after,
                "selected": (after.get("main") == no) if readable else True, "verified": readable,
                "aut": v["aut"]}

    def cmd_prog_number(self, a, emit):
        """いま呼び出してあるプログラム番号を読むだけ。**cnc_exeprgname を先に読み**（ODBEXEPRG: char name[36]・long o_num。
        2026-12-21 18号機 FS31i-MA 92.0 で O7920 と返ることを確かめた）、読めなければ cnc_rdprgnum
        （ODBPRO: short dummy[2]・long data（実行中）・long mdata（メイン）。23号機でも並びは未確認）。
        18号機は cnc_rdprgnum の値が合わなかった（生の値 00000000 f01e f01e…）ので、範囲に入らない値は読めなかった扱い（None）にする。
        戻り {"running","main","source"("exeprgname"|"rdprgnum"|"")}。読めないときは main=None。"""
        self.need_handle()
        main, source = None, ""
        try:
            buf = ctypes.create_string_buffer(40)
            rc = self.read_rc("cnc_exeprgname", self.h, buf)
            if rc == 0:
                main = parse_exeprgname(buf.raw)
                source = "exeprgname" if main is not None else ""
        except FocasError:
            raise
        except Exception:
            main = None
        running = None
        buf = ctypes.create_string_buffer(16)
        rc = self.read_rc("cnc_rdprgnum", self.h, buf)
        if rc == 0:
            r, m = struct.unpack("<4xii", buf.raw[:12])
            running = r if plausible_prog(r) else None
            if main is None and plausible_prog(m):
                main, source = m, "rdprgnum"
        elif main is None:
            self.check("cnc_rdprgnum", rc)
        return {"running": running, "main": main, "source": source}

    def cmd_reset(self, a, emit):
        """NC をリセットする（cnc_reset）。運転中でも通す（止めるための操作）。approved=True だけ。
        リセット後に状態を読み直して返す（reset_done = 運転が止まり動作が無い）。"""
        self.need_handle()
        if a.get("approved") is not True:
            raise FocasError("bad_args", message="人が押したとき（またはアプリが止めるとき）だけ使えます（approved が必要です）")
        before = self._stat_values()
        self.check("cnc_reset", self.read_rc("cnc_reset", self.h))
        after = before
        for _ in range(10):
            self.sleep(0.3)
            after = self._stat_values()
            if after["run"] == 0 and after["motion"] == 0:
                break
        return {"before": before, "after": after, "reset_done": after["run"] == 0 and after["motion"] == 0}

    POSITION_FUNCS = {"absolute": "cnc_absolute", "machine": "cnc_machine"}
    ODBAXIS_SIZES = (4 + 4 * 32, 4 + 4 * 8)            # ODBAXIS（short dummy・short type・long data[MAX_AXIS]）。DLL の MAX_AXIS が 32 か 8 かで長さが違う

    def _axis_names_now(self):
        n = ctypes.c_short(32)
        buf = ctypes.create_string_buffer(4 * 32)
        rc = self.read_rc("cnc_rdaxisname", self.h, ctypes.byref(n), buf)
        if rc != 0:
            self.check("cnc_rdaxisname", rc)
        out = []
        for i in range(max(0, min(n.value, 32))):
            c = buf.raw[2 * i]
            out.append(chr(c) if 32 < c < 127 else "?")
        return out

    def cmd_position(self, a, emit):
        """軸の今の位置を読むだけ（動かさない）。kind=absolute（絶対座標）か machine（機械座標）。
        戻り {"kind","axes":["X","Y"..],"raw":[整数..],"value":{"X": 角度または長さ ..}}。raw は最小単位の整数。
        scale（既定 1000＝最小単位 0.001）で割った値を value に入れる。**単位の決め方（最小設定単位 IS-B/IS-C）は機械ごとに違い、実機は未確認**。
        axis（軸の文字）を渡すと、その軸だけ返す。"""
        self.need_handle()
        kind = a.get("kind", "absolute")
        fname = self.POSITION_FUNCS.get(kind)
        if fname is None:
            raise FocasError("bad_args", message="kind は absolute か machine です")
        try:
            scale = float(a.get("scale", 1000.0))
        except (TypeError, ValueError):
            raise FocasError("bad_args", message="scale が正しくありません")
        if scale <= 0:
            raise FocasError("bad_args", message="scale は正の数です")
        names = self._axis_names_now()
        rc = None
        for size in self.ODBAXIS_SIZES:
            buf = ctypes.create_string_buffer(size)
            rc = self.read_rc(fname, self.h, ctypes.c_short(-1), ctypes.c_short(size), buf)
            if rc != 2:                                  # 2 = EW_LENGTH（長さが合わないときだけ別の長さで読み直す）
                break
        if rc != 0:
            self.check(fname, rc)
        raw = list(struct.unpack_from(f"<{len(names)}i", buf.raw, 4))
        axes = names
        want = str(a.get("axis") or "").upper()[:1]
        if want:
            if want not in axes:
                raise FocasError("bad_args", message=f"軸 {want} が機械にありません（{''.join(axes)}）")
            i = axes.index(want)
            axes, raw = [axes[i]], [raw[i]]
        return {"kind": kind, "axes": axes, "raw": raw, "value": {n: v / scale for n, v in zip(axes, raw)}}

    def cmd_quit(self, a, emit):
        self.close()
        return {"bye": True}

    COMMANDS = {
        "pmc_read": cmd_pmc_read, "pmc_dump": cmd_pmc_dump, "cycle_start": cmd_cycle_start, "run_flags": cmd_run_flags,
        "pmc_set": cmd_pmc_set, "prog_select": cmd_prog_select,
        "prog_number": cmd_prog_number, "position": cmd_position, "reset": cmd_reset,
        "connect": cmd_connect, "disconnect": cmd_disconnect, "identify": cmd_identify,
        "status": cmd_status, "alarms": cmd_alarms, "prog_info": cmd_prog_info,
        "prog_list": cmd_prog_list, "prog_read": cmd_prog_read,
        "prog_write": cmd_prog_write,
        "prog_delete_app": cmd_prog_delete_app,
        "prog_delete_same": cmd_prog_delete_same,
        "param_info": cmd_param_info, "param_read": cmd_param_read,
        "param_read_many": cmd_param_read_many, "param_write": cmd_param_write,
        "param_dump": cmd_param_dump,
        "pitch_info": cmd_pitch_info, "pitch_read": cmd_pitch_read, "pitch_write": cmd_pitch_write,
        "quit": cmd_quit,
    }

    @staticmethod
    def _trace(msg):
        """想定外の例外のトレースバックを標準エラーに出す（アプリが focas_helper.log に残す）。
        返事には載せない。命令の中身（args）は書かない。"""
        cmd = msg.get("cmd") if isinstance(msg, dict) else None
        try:
            sys.stderr.write(f"[helper] 想定外の例外 cmd={cmd}\n")
            traceback.print_exc(file=sys.stderr)
            sys.stderr.flush()
        except Exception:
            pass

    def handle(self, msg, write):
        """1つの命令を処理して、返事（dict）を返す。どんな例外でも返事にする。"""
        mid = msg.get("id") if isinstance(msg, dict) else None
        try:
            if not isinstance(msg, dict) or not isinstance(msg.get("cmd"), str):
                raise FocasError("protocol", message="命令の形が正しくありません")
            fn = self.COMMANDS.get(msg["cmd"])
            if fn is None:
                raise FocasError("bad_args", message=f"知らない命令です: {msg['cmd']}")
            args = msg.get("args") or {}
            if not isinstance(args, dict):
                raise FocasError("bad_args", message="args は辞書で渡してください")

            def emit(ev):
                ev = dict(ev)
                ev["id"] = mid
                write(ev)

            return {"id": mid, "ok": True, "result": fn(self, args, emit)}
        except FocasError as e:
            return {"id": mid, "ok": False, "error": e.as_dict()}
        except Exception as e:                      # ヘルパーが黙って死なない
            self._trace(msg)
            return {"id": mid, "ok": False,
                    "error": {"kind": "internal", "message": f"{type(e).__name__}: {e}"}}


def _data_result(data, last_rc, end_rc):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
            "data": base64.b64encode(data).decode("ascii"),
            "last_rc": last_rc, "end_rc": end_rc}


# ---------------------------------------------------------------------------
# 入出力
# ---------------------------------------------------------------------------

def emit_line(out, obj):
    """1行の JSON（ASCII だけ）を出す。"""
    out.write((json.dumps(obj, ensure_ascii=True, separators=(",", ":")) + "\n").encode("ascii"))
    out.flush()


def serve(lib, stdin, stdout, hello=None, families=None, sleep=time.sleep,
          clock=time.monotonic):
    """標準入力から1行ずつ命令を読み、返事を1行ずつ出す。
    lib は「DLL の持ち主」。本番は ctypes.WinDLL、試験は tests/fake_fwlib.py。
    標準入力が閉じたら（アプリが落ちたら）接続を切って終わる。"""
    hp = Helper(lib, sleep=sleep, clock=clock, families=families)

    def write(obj):
        emit_line(stdout, obj)

    if hello is not None:
        write(hello)
    try:
        while True:
            line = stdin.readline()
            if not line:
                break                                # 入力が閉じた
            try:
                msg = json.loads(line.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                write({"id": None, "ok": False,
                       "error": {"kind": "protocol", "message": "JSON ではない行を受け取りました"}})
                continue
            reply = hp.handle(msg, write)
            write(reply)
            if isinstance(msg, dict) and msg.get("cmd") == "quit":
                break
    finally:
        hp.close()
    return 0


def find_dll(dll_dir=""):
    """Fwlib32.dll のフルパス。設定のフォルダ → SERVO GUIDE → SysWOW64 の順。"""
    dirs = ([dll_dir] if dll_dir else []) + list(DLL_SEARCH)
    for d in dirs:
        p = os.path.join(d, DLL_NAME)
        if os.path.isfile(p):
            return p
    return None


def main(argv=None):
    import platform
    argv = list(sys.argv[1:] if argv is None else argv)
    dll_dir = ""
    if "--dll-dir" in argv:
        i = argv.index("--dll-dir")
        dll_dir = argv[i + 1] if i + 1 < len(argv) else ""
    # 本物の標準出力を自分だけで握り、print などが紛れ込まないよう向け直す
    out = sys.stdout.buffer
    sys.stdout = sys.stderr
    hello = {"hello": 1, "proto": PROTO, "bits": struct.calcsize("P") * 8,
             "python": platform.python_version(), "dll": None, "dll_ok": False}
    lib = None
    path = find_dll(dll_dir)
    hello["dll"] = path
    if path is None:
        hello["dll_error"] = f"{DLL_NAME} が見つかりません"
    else:
        # Fwlib32.dll は、つなぐときに fwlibe1.dll などを名前だけで読む。同じフォルダから
        # 見つかるよう PATH の先頭に足す（インストーラで focas フォルダにまとめて入れたとき用）。
        os.environ["PATH"] = os.path.dirname(path) + os.pathsep + os.environ.get("PATH", "")
        try:
            lib = ctypes.WinDLL(path)           # フルパスで読む（試験スクリプトと同じ）
            hello["dll_ok"] = True
        except (OSError, AttributeError) as e:
            hello["dll_error"] = str(e)
    if lib is None:
        emit_line(out, hello)
        return 3
    return serve(lib, sys.stdin.buffer, out, hello=hello)


if __name__ == "__main__":
    sys.exit(main())
