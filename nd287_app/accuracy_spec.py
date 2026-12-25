# -*- coding: utf-8 -*-
"""型式ごとの精度規格（品質規格のPDFの「精度規格」の表から作る。2026-12-20 ゆうさん「途中データからでも精度規格を入れるところまで」）。Qt なし。

置き場所: マスタ/精度規格.csv（無ければ今までどおり統一規格: 単一5秒は参考・隣接10秒）。
列: 型式, 測り方, 項目, 許容値, 出典, 要確認
  項目: 割出精度 / 傾斜角精度 / 再現精度 / 隣接誤差（単位は秒）。「割出精度（回転）」「再現精度（傾斜）」のように
        軸を（）で付けてもよい（品質規格の読み取りの表 精度規格_845・855.csv はこの形）。
  測り方: 回転／傾斜（軸）か、セミ／フル・スケール付き（検出器）か、空。
  要確認: 空でなければ「仮の値」。判定には使わず、画面と検査アプリに参考として出すだけ（作った値で合否を決めない）。
  次の値も判定に使わず参考にする（当て方がまだ決まっていない・どれか1つに決められないため）:
    ・±付きの値（±12.5 を幅25秒として見るかは未決。2026-12-21 時点）
    ・同じ型式・軸・項目に、要確認でない値が2つ以上あって食い違う（セミとフルで違う時も。測っている物がどちらか分からない）
型式は全角・空白・ハイフンを詰めて同じ物だけ当てる（似た型式・カンマの前だけ同じ型式には当てない）。
例外: 品質規格の型式が「RTH-106,**」「RTT-133,※※」のように、カンマの後ろが * ※ ✻ だけの物は、
      その型式のどの枝番にも当てる（RTH-106・RTH-106,AA など）。同じ型式そのものの行があればそちらを使う。
先頭の ' （表計算ソフトの名残）は無視する。

結果の行との対応（品質規格の項目 → このアプリの値）:
  割出精度（回転）・傾斜角精度（傾斜） → ホイールの精度PP（CW・CCW の大きい方）
  再現精度 → 再現性 総合
  隣接誤差 → 隣接誤差の規格を型式の値に替える（ホイール・ウォーム全部）
  バックラッシ → 今は使わない（今の判定は合否判定.csv。品質規格の値とどう合わせるかを決めてから）
  2026-12-20 ゆうさん「その当て方でいい」で決まり。変える・増やす時はゆうさんに聞く。
"""
import csv
import re
from pathlib import Path

from .product_search import norm_model
from .spec_scale_table import TABLE as SCALE_OF_DOC

FILE_NAME = "精度規格.csv"
ITEMS = ("割出精度", "傾斜角精度", "再現精度", "隣接誤差")
_AXIS_IN_ITEM = re.compile(r"^(.+?)[（(]\s*(回転|傾斜)\s*[）)]$")
_WILD = re.compile(r",\s*[*＊※✻]+\s*$")
_SCALE = {"セミ": "セミ", "フル": "フル", "フル・スケール付き": "フル", "フルスケール付き": "フル", "スケール付き": "フル"}


def default_path():
    from .settings import app_dir
    return app_dir() / "マスタ" / FILE_NAME


def _num(v):
    """許容値の数と ± 付きか。読めなければ (None, False)。"""
    t = str(v if v is not None else "").strip().rstrip('"″秒').strip()
    pm = t.startswith(("±", "+-", "＋－"))
    t = t.lstrip("±+-＋－ ").strip()
    try:
        return float(t), pm
    except ValueError:
        return None, False


def _short_source(raw):
    """出典は文書番号とページだけ（「845-KQ-126-02 p1 845-KQ\\…pdf」→「845-KQ-126-02 p1」）。"""
    parts = str(raw or "").split()
    if len(parts) >= 2 and re.fullmatch(r"p\d+", parts[1]):
        return " ".join(parts[:2])
    return " ".join(parts)


def _model_key(raw):
    """(型式の鍵, 枝番どれでもか)。"""
    t = str(raw or "").strip().lstrip("'’")
    if _WILD.search(t):
        return norm_model(_WILD.sub("", t)), True
    return norm_model(t), False


def load(path=None):
    """CSV を読む。{正規化した型式: [行 dict, …]}。枝番どれでもの行は「型式,*」の鍵。無い・読めない時は {}。"""
    p = Path(path) if path else default_path()
    out = {}
    try:
        with open(p, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                model, wild = _model_key(r.get("型式"))
                item = str(r.get("項目") or "").strip()
                axis = ""
                m = _AXIS_IN_ITEM.match(item)
                if m:
                    item, axis = m.group(1).strip(), m.group(2)
                how = str(r.get("測り方") or "").strip()
                scale = ""
                if how in ("回転", "傾斜"):
                    axis = axis or how
                elif how:
                    scale = _SCALE.get(how, how)
                limit, pm = _num(r.get("許容値"))
                why = str(r.get("要確認") or "").strip()
                if not model or item not in ITEMS or limit is None:
                    continue
                if not scale and axis:       # 測り方が空でも、規格書の条件が「スケール無し」「スケール付き」の物は、その種類だけに当てる
                    parts = str(r.get("出典") or "").split()
                    scale = SCALE_OF_DOC.get((parts[0] if parts else "", axis,
                                              "再現精度" if item == "再現精度" else "割出精度"), "")
                out.setdefault(model + (",*" if wild else ""), []).append(dict(
                    mode=axis, scale=scale, item=item, limit=limit, pm=pm,
                    source=_short_source(r.get("出典")), check=bool(why),
                    # 「ピッチエラー補正を入れた後の値で見る規格」は、補正前の値で合否を出さず、理由を画面と成績書に出す
                    note=why if why.startswith("ピッチエラー補正有り") else ""))
    except (OSError, csv.Error, UnicodeDecodeError):
        return {}
    return out


def _resolve(rows):
    """同じ項目の行から1つ選ぶ。判定に使えない時は check=True と理由（note）を付けた行。"""
    usable = [r for r in rows if not r["check"]]
    if not usable:
        return dict(rows[0])
    kinds = {(r["limit"], r["pm"], r["scale"]) for r in usable}
    if len(kinds) > 1:
        r = dict(usable[0])
        vals = "・".join(sorted({("±" if k[1] else "") + f"{k[0]:g}" + (f"（{k[2]}）" if k[2] else "") for k in kinds}))
        r.update(check=True, note=f"値が複数 {vals}")
        return r
    r = dict(usable[0])
    if r["pm"]:
        r.update(check=True, note="±の当て方は未決")
    return r


def lookup(table, model, tilt, scale=""):
    """その型式・測り方の規格 {項目: 行}。無ければ {}。
    scale: "フル"／"セミ"／""（種類が決まっていない）。規格書の条件が別の方（例: 「スケールフィードバック無し」＝セミ・駆動装置）
    だけの行は当てない。条件の無い行（測り方が空）はどちらにも当てる。2026-12-25 RTV-223 のフルクロ（スケール付き）に
    「スケール無し」の規格 30秒が赤で出た。"""
    table = table or {}
    key = norm_model(model)
    base = key.split(",")[0]
    want = "傾斜" if tilt else "回転"
    out = {}
    for rows in (table.get(key) or [], table.get(base + ",*") or []):
        by_item = {}
        for r in rows:
            if r["mode"] and r["mode"] != want:
                continue
            if scale and r["scale"] and r["scale"] != scale:
                continue
            by_item.setdefault(r["item"], []).append(r)
        for item, rs in by_item.items():
            if item in out:
                continue                                 # 型式そのものの行を、枝番どれでもの行より先に
            axis_rows = [r for r in rs if r["mode"]]     # 軸つきの行を優先
            out[item] = _resolve(axis_rows or rs)
    return out


# フルクロ（スケール付き）は測定交差が実測値＝規格なしで、統一規格の隣接10秒も当てない型式（ゆうさんが言った物だけ）。
# 2026-12-25 ゆうさん「223のフルクロって測定交差って実測値やから規格ないようなもん」。ほかの型式のフルで統一規格をやめるかは未決（広げる時はここへ足す）。
FULL_NO_JUDGE_MODELS = frozenset({"RTV223"})


def full_no_judge(model):
    """型式（枝番は無視）が FULL_NO_JUDGE_MODELS に入っているか。"""
    return norm_model(model).split(",")[0] in FULL_NO_JUDGE_MODELS


def scale_excluded(table, model, tilt, scale):
    """型式の規格は登録されているが、規格書の条件が今の種類（scale）と違う物だけで、当てる規格が1つも無い時 True。
    この時は数値だけ出し、合否・赤・NG件数は出さない（統一規格の隣接10秒も当てない）。
    型式の登録が無い・種類が決まっていない時は False（今までどおり統一規格）。"""
    if not scale:
        return False
    return bool(lookup(table, model, tilt)) and not lookup(table, model, tilt, scale)


def adjacent_limit(spec, default):
    """隣接誤差の規格。型式の確定した値があればそれ、無ければ統一規格。"""
    r = (spec or {}).get("隣接誤差")
    return r["limit"] if r and not r["check"] else default


def _limit_text(r):
    return ("±" if r.get("pm") else "") + f'{r["limit"]:g}"'


def _judge_row(label, value, r):
    if r["check"]:
        note = r.get("note") or "要確認"
        what = note if note.startswith("値が複数") else f"{_limit_text(r)}・{note}"
        return (f"精度規格 {label}（型式の値 {what}）", f'参考 {value:.1f}"')
    return (f"精度規格 {label}（型式の規格 {_limit_text(r)}）", f'{"OK" if value <= r["limit"] else "NG"} {value:.1f}"')


def spec_rows(spec, *, tilt, summary=None, rsum=None, pitch=None):
    """型式の規格で見た結果の行（(項目, 値) の列）。「NG …」の行は判定NGになる（firestore_sync.ng_items）。
    pitch: ピッチエラー補正後の見込み ({"CW": 精度, "CCW": 精度}, 補正間隔[°])。主画面が［P補正後］の時だけ渡す。
        「ピッチエラー補正有り」の規格は、これで CW・CCW それぞれ合否を出す（2026-12-22 ゆうさん「判定はそれぞれね」）。
        規格の間隔（◯°毎）と違う間隔で見ている時は、合否を出さず参考にする。"""
    if not spec:
        return []
    rows = []
    s = summary or {}
    pp_item = "傾斜角精度" if tilt else "割出精度"
    wheel = [s[k]["pp"] for k in ("wheel_cw", "wheel_ccw") if k in s]
    if pp_item in spec and wheel:
        by_pitch = str(spec[pp_item].get("note") or "").startswith("ピッチエラー補正有り")
        if by_pitch and pitch:
            r, (values, interval) = spec[pp_item], pitch
            m = re.search(r"(\d+(?:\.\d+)?)°毎", r["note"])
            same = not m or abs(float(m.group(1)) - interval) < 1e-6
            for name, v in values.items():
                word = ("OK" if v <= r["limit"] else "NG") if same else "参考"
                why = "" if same else f"（規格は{m.group(1)}°毎）"
                rows.append((f"精度規格 {pp_item} {name}（補正後の見込み・規格 {_limit_text(r)}）", f'{word} {v:.1f}"{why}'))
        else:
            label, value = _judge_row(pp_item, max(wheel), spec[pp_item])
            rows.append((label, value + ("（補正前）" if by_pitch else "")))     # 補正前の値では合否を出さない
    if "再現精度" in spec and rsum and rsum.get("overall") is not None:
        rows.append(_judge_row("再現精度", float(rsum["overall"]), spec["再現精度"]))
    if rows:
        src = {r["source"] for r in spec.values() if r["source"]}
        if src:
            rows.append(("精度規格 出典", "、".join(sorted(src))))
    return rows
