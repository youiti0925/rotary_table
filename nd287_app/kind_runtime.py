# -*- coding: utf-8 -*-
"""測定の種類（モーター／駆動装置／フルクロ）を、測定の流れで使うための部品（Qt なし）。

種類別の表（kind_conditions.py の専用 Excel）を、設定 kind_conditions_xlsx の場所から読む。
無ければ、今までの登録を写して1回だけ作る（ある表は絶対に上書きしない）。
セミの種類（モーター・駆動装置）の結果は、検査表（.BS/.KS/.RS）にも Web にも出さず、
ファイル名に種類を付けて別名で保存する。
"""
from pathlib import Path

from . import kind_conditions as K

SETTING_KEY = "kind_conditions_xlsx"
DEFAULT_PATH = "マスタ/" + K.FILE_NAME

LABEL = {"セミ・モーター": "モーター", "セミ・駆動装置": "駆動装置", "フル・スケール付き": "フルクロ"}
HINT = {"セミ・モーター": "歯1枚を10等分で測ります（セミクロ）",
        "セミ・駆動装置": "歯1枚飛ばしで測ります（セミクロ）",
        "フル・スケール付き": "スケールで決めた測り方です（フルクロ）"}
SEMI_KINDS = ("セミ・モーター", "セミ・駆動装置")


def label(kind):
    return LABEL.get(kind, kind or "")


def is_semi(kind):
    return kind in SEMI_KINDS


def resolve_path(settings, app_dir=None):
    p = Path(str((settings or {}).get(SETTING_KEY) or DEFAULT_PATH))
    if p.is_absolute():
        return p
    if app_dir is None:
        from .settings import app_dir as _ad
        app_dir = _ad()
    return Path(app_dir) / p


def ensure_file(path, masters=None):
    """表が無ければ、今までの登録を写して1回だけ作る。戻り値 (作った: bool, 問題の文 or "")。ある表には触らない。"""
    p = Path(path)
    if p.exists():
        return False, ""
    try:
        rot, tilt = K.rows_from_existing(masters or {})
        p.parent.mkdir(parents=True, exist_ok=True)
        K.build_template(p, rot, tilt)
        return True, ""
    except Exception as e:
        if p.is_file():                                   # 別のところが先に作った: そのまま使う（上書きしない）
            return False, ""                               # 作れなくても、今までの登録で続けられる（理由は画面に出す）
        return False, f"測定条件（種類別）の表を作れませんでした: {e}"


def load_table(settings, masters=None, app_dir=None, create=True):
    """種類別の表を読む。{"rotary","tilt","plan","problems",…}。読めない・作れないときの理由は problems に入る。"""
    path = resolve_path(settings, app_dir)
    extra = []
    if create:
        _created, why = ensure_file(path, masters)
        if why:
            extra.append(why)
    table = K.load(path)
    table["problems"] = list(table.get("problems") or []) + extra
    table["path"] = str(path)
    return table


def kinds_for(table, model, tilt):
    if not table or not str(model or "").strip():
        return []
    return K.kinds_of(table, str(model).strip(), bool(tilt))


def pick_kind(kinds, machine_loop=None, last=""):
    """型式を手で入れたとき、登録済みの種類（kinds）から先に選んでおくもの。決まらなければ ""（人が押す）。
    1つだけ → それ。機械の読み（"フル"/"セミ"）があれば、それに合う種類（セミで2つ以上あれば前回、無ければ決めない）。
    機械につながっていなければ前回使った種類。"""
    kinds = list(kinds or [])
    if not kinds:
        return ""
    if len(kinds) == 1:
        return kinds[0]
    if machine_loop in ("フル", "セミ"):
        cand = [k for k in kinds if is_semi(k) == (machine_loop == "セミ")]
        if len(cand) == 1:
            return cand[0]
        if last in cand:
            return last
        return ""
    return last if last in kinds else ""


def kind_of_label(text):
    """画面名（モーター／駆動装置／フルクロ）か種類名 → 種類名。合わなければ ""（保存した CSV を読み戻すとき）。"""
    t = str(text or "").strip()
    for k, v in LABEL.items():
        if t in (k, v):
            return k
    return K.normalize_kind(t)


def kind_from_serial(serial):
    """機番（または機番の末尾の記号）から測定の種類。取り込み側（旧データ）と同じ決め方:
    末尾の英字に C があればフルクロ／K で始まれば駆動装置／ほかの英字ならモーター／英字が無ければ決めない ""。
    NG の印（-X1 など）は見ない。"""
    import re
    import unicodedata
    t = unicodedata.normalize("NFKC", str(serial or "")).strip().upper()     # 全角（Ｋ・Ｘ）も同じに見る（取り込み側と同じ）
    t = re.sub(r"-X\d*$", "", t)                      # NG の印
    m = re.match(r"^\d*[-_ ]?([A-Z][A-Z0-9]*)", t)    # 機番の数字の後（区切り - _ 空白 は1つだけ飛ばす）の、英字で始まるかたまりだけが末尾（K2・KG2）。その後の - や _ の後はメモなので見ない
    tail = re.sub(r"[^A-Z]", "", m.group(1) if m else "")
    if not tail:
        return ""
    if "C" in tail:
        return "フル・スケール付き"
    if tail.startswith("K"):
        return "セミ・駆動装置"
    return "セミ・モーター"


def kind_from_serial_registered(serial, kinds, machine_loop=None):
    """機番から、登録のある種類（kinds）のどれか。末尾の英字があれば kind_from_serial と同じ。英字が無い数字だけの機番は
    「正規（末尾なし）＝モーター」（12-06 の決まり・機番末尾の表）。ただし、登録に無い種類は選ばない・機械がフルクロと読めている時は選ばない。
    決まらなければ ""（人が選ぶ。人が選んだ種類は呼ぶ側が上書きしない）。2026-12-24 RBS-250 261700 で、種類が2つ登録されていて印が付かなかった。"""
    import re
    k = kind_from_serial(serial)
    if not k and re.search(r"\d", str(serial or "")) and not re.search(r"[A-Za-z]", re.sub(r"-X\d*$", "", str(serial or ""), flags=re.I)):
        if machine_loop != "フル":
            k = "セミ・モーター"
    return k if k in list(kinds or []) else ""


def kind_from_loop(machine_loop, last=""):
    """登録の無い型式で、機械の 1815 の読み（"フル"/"セミ"）から先に選んでおく種類。決まらなければ ""。
    フル → フルクロ。セミ → 前回がセミの種類ならそれ、無ければモーター（駆動装置は人が選び直す）。"""
    if machine_loop == "フル":
        return "フル・スケール付き"
    if machine_loop == "セミ":
        return last if last in SEMI_KINDS else "セミ・モーター"
    return ""


def screen_row(tilt, values, division=True, repeat=False, scale=""):
    """その場の測定条件（画面の値）→ 種類別の表の1行の欄（型式・種類・規格は入れない。規格の欄は触らない）。
    values: {"wheel","worm","range","start","wstart","wend","blocks","repeats","rstart","rend"}（easy_cond_get と同じ名前）。
    division=False なら分割の欄、repeat=False なら再現性の欄を入れない（書いてない欄は表の値をそのまま残す）。"""
    def f(v):
        return f"{float(v):g}"
    rec = {}
    if division:
        if tilt:
            rec.update({"開始角度": f(values["wstart"]), "終了角度": f(values["wend"]), "刻み": f(values["wheel"])})
        else:
            rec["ホイール刻み"] = f(values["wheel"])
        rec.update({"ウォーム刻み": f(values["worm"]), "ウォーム範囲": f(values["range"]), "ウォーム開始": f(values["start"])})
    if repeat:
        rec.update({"ブロック数": str(int(values["blocks"])), "回数": str(int(values["repeats"])),
                    "再現開始": f(values["rstart"]), "再現終了": f(values["rend"])})
    if scale:
        rec["スケール名"] = str(scale)
    return rec


def register_one(settings, model, tilt, kind, rec, app_dir=None):
    """1つの型式・種類の行だけを、種類別の表に書く（ほかの種類の行・規格の欄・ほかの型式は触らない）。
    戻り値 (書いた先のパス, 前から行があったか)。"""
    if kind not in K.KINDS:
        raise ValueError(f"測定の種類が分かりません: {kind}")
    if not str(model or "").strip():
        raise ValueError("型式を入れてください")
    path = resolve_path(settings, app_dir)
    existed = False
    if path.exists():
        existed = kind in K.kinds_of(K.load(path), str(model).strip(), bool(tilt))
    by = {kind: dict(rec)}
    K.save_model(path, str(model).strip(), rotary_by_kind=None if tilt else by, tilt_by_kind=by if tilt else None,
                 keep_missing=True)
    return path, existed


def problems_text(table, model=None):
    """画面に出す、種類別の表の問題（無ければ ""）。model を渡すと、その型式に関係するものだけ。"""
    ps = [str(x).replace("rotary:", "回転:").replace("tilt:", "傾斜:") for x in K.problems_for(table, model)]
    if not ps:
        return ""
    head = "種類別の表に問題: "                  # 短く（状態欄で、肝心の「何が」が「…」に隠れないように。11/26）
    return head + " ／ ".join(ps[:3]) + (f" ほか{len(ps) - 3}件" if len(ps) > 3 else "")


def resolve(table, model, tilt, kind, scale=""):
    """型式・種類から、条件の1行を引き、(rec, params, error) を返す。
    kind が空、またはこの型式に種類の登録が無いとき: (None, None, "")（今までどおり）。
    刻みが決まらないとき: error に理由（10° などへ黙って落とさない）。"""
    if not kind or not kinds_for(table, model, tilt):
        return None, None, ""
    rec = K.find(table, str(model).strip(), bool(tilt), kind, scale)
    if rec is not None and rec.get("測定の種類") != K.normalize_kind(kind):   # 種類なしの行へ落ちた: 黙って使わない
        rec = None
    if rec is None:
        return None, None, f"{label(kind)}の測り方が登録されていません"
    p = K.params(rec, bool(tilt))
    if p.get("_bad"):
        return rec, p, f"{label(kind)}の「{'・'.join(p['_bad'])}」が数字として読めません。Excelを直してください"
    if not p.get("_ok"):
        need = "歯数か刻み" if kind == "セミ・モーター" else "刻み"
        return rec, p, f"{label(kind)}の{need}が、登録に入っていないので決められません"
    return rec, p, ""


NAME_NOTE = "名前の区別は仮です（検査表のシステムでの読み方は確認中です）"
