# -*- coding: utf-8 -*-
"""フルクロ⇔セミクロの切替を1本の流れにする（Qt なし・今ある部品をつなぐだけ。2026-12-18）。

機械への書込・送信はここには無い（書くのは focas_ops.run_write、送るのは easy_machine_in.prog_send。
どちらも画面の確認ボタンの後だけ）。ここがするのは、前もって用意した値の記録と、控えから書く一覧を作ること。

記録（控えの置き場所/切替の記録/CNC番号_型式_A軸.json）に持つもの:
  values    {"full": {番号: 値}, "semi": {番号: 値}}    その軸の、フルとセミで違う番号の値
  verified  書いて読み戻しまで合った段の値（次の用意では、こちらを先に使う）
  stage     機械が最後に確かめられた段
  write_state / origin / ds0300_own / to_stage / step / full_backup / programs
記録が壊れている・足りないときは、無いものとして扱う（今までの画面の道）。
"""
import hashlib
import json
import os
import re
import time
from pathlib import Path

from . import easy_machine_in as M
from . import fanuc, fanuc_param, focas_backup, focas_ops

FOLDER = "切替の記録"
STAGES = ("full", "semi")
STAGE_JA = {"full": "フルクロ", "semi": "セミクロ"}
VERSION = 1
LOOP_NO = 1815
LOOP_BIT = 1                 # 1815 の #1（1＝別置検出器＝フルクロ）
DS0300 = "DS0300"


def other(stage):
    return "semi" if stage == "full" else "full"


def root_of(settings, backup_root=None):
    return Path(backup_root) if backup_root else focas_backup.resolve_root(
        {"focas_backup_dir": (settings or {}).get("focas_backup_dir", "")})


def _safe(text):
    return re.sub(r'[\\/:*?"<>|\s]+', "_", str(text or "").strip()) or "-"


def record_path(root, cnc_id, model, axis_no):
    return Path(root) / FOLDER / f"{_safe(cnc_id)}_{_safe(model)}_A{int(axis_no)}.json"


def load(path):
    """記録を読む。無い・壊れている・形が違うときは None。"""
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(d, dict) or d.get("v") != VERSION or not d.get("cnc_id") or not int(d.get("axis_no") or 0):
            return None
        vals = d.get("values")
        if not isinstance(vals, dict):
            return None
        for st in STAGES:
            v = vals.get(st)
            if not isinstance(v, dict) or not v or not all(str(k).isdigit() and isinstance(x, str) for k, x in v.items()):
                return None
        return d
    except Exception:
        return None


def save(path, rec):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(dict(rec, v=VERSION, when=time.strftime("%Y-%m-%d %H:%M:%S")),
                              ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def _bits(v):
    s = str(v or "").strip()
    return s if len(s) == 8 and not set(s) - {"0", "1"} else ""


def same_but_apz(a, b):
    """8桁のビット列で、bit4（APZ）以外が同じ。"""
    a, b = _bits(a), _bits(b)
    i = 7 - M.APZ_BIT
    return bool(a and b) and a[:i] + a[i + 1:] == b[:i] + b[i + 1:]


APC_BIT = 5                  # 1815 の #5（APC＝絶対位置検出器）。原点を決め直さない道で、人が 0 にすることがある（2026-12-25 27号機）


def same_but_apz_apc(a, b):
    """8桁のビット列で、bit4（APZ）と bit5（APC）以外が同じ。"""
    a, b = _bits(a), _bits(b)
    if not (a and b):
        return False
    skip = {7 - M.APZ_BIT, 7 - APC_BIT}
    return all(x == y for i, (x, y) in enumerate(zip(a, b)) if i not in skip)


def apc_differs(a, b):
    a, b = _bits(a), _bits(b)
    return bool(a and b) and a[7 - APC_BIT] != b[7 - APC_BIT]


def apz_zero(v):
    """APZ（bit4）を 0 にする。このアプリは APZ=1 を書かない。"""
    s = _bits(v)
    i = 7 - M.APZ_BIT
    return s[:i] + "0" + s[i + 1:] if s else str(v)


def same(no, a, b):
    if int(no) == LOOP_NO:
        return same_but_apz(a, b)
    if a is None or b is None:
        return False
    return focas_ops.same_value("dword", str(a), str(b))


def loop_of(value):
    """1815 の値 → 'full' / 'semi' / ''。"""
    s = _bits(value)
    return ("full" if s[7 - LOOP_BIT] == "1" else "semi") if s else ""


def is_switch(cur, to):
    """2つの値の組が、本当にフル⇔セミの切替か（1815 の #1 が違う）。"""
    a, b = loop_of(cur.get(LOOP_NO)), loop_of(to.get(LOOP_NO))
    return bool(a and b and a != b)


def ints(d):
    return {int(k): v for k, v in (d or {}).items()}


def targets(rec, to_stage):
    """記録から、to_stage へ切り替えるときの {番号: {"from","to"}}（違う番号だけ。1815 の to は APZ=0）。"""
    a, b = ints((rec.get("values") or {}).get(other(to_stage))), ints((rec.get("values") or {}).get(to_stage))
    out = {}
    for no in sorted(set(a) & set(b)):
        to = apz_zero(b[no]) if no == LOOP_NO else b[no]
        if not same(no, a[no], to):
            out[no] = {"from": a[no], "to": to}
    return out


def ready(rec, to_stage):
    """to_stage への切替の用意が揃っているか。"""
    if not rec or rec.get("stage") == to_stage:
        return False
    t = targets(rec, to_stage)
    return LOOP_NO in t and is_switch({LOOP_NO: t[LOOP_NO]["from"]}, {LOOP_NO: t[LOOP_NO]["to"]})


def find(root, model, to_stage, unit="", *, tilt=None, axis="", seiban=None):
    """型式（と号機）が同じで、to_stage への用意が揃った記録の場所（新しい順）。機械の番号は、つないでから確かめる。
    tilt・axis・seiban を渡すと、今測る方（傾斜か回転か・軸）と今の伝票の記録だけ。軸が1つに決まらないときは [] （自動では選ばない）。"""
    out = []
    try:
        for p in (Path(root) / FOLDER).glob("*.json"):
            rec = load(p)
            if rec and str(rec.get("model") or "") == str(model or "") and ready(rec, to_stage) \
                    and (not unit or str(rec.get("unit") or "") == str(unit)) \
                    and (tilt is None or (str(rec.get("kind") or "") == "傾斜") == bool(tilt)) \
                    and (not axis or str(rec.get("axis") or "") == str(axis)) \
                    and (seiban is None or str(rec.get("seiban") or "") == str(seiban)):
                out.append((str(rec.get("when") or ""), str(p), int(rec["axis_no"])))
    except OSError:
        return []
    if len({n for _w, _p, n in out}) > 1:
        return []
    return [p for _w, p, _n in sorted(out, reverse=True)]


def has_ds0300(alarms):
    return any(str(a.get("code") or "").upper() == DS0300 for a in alarms or [])


def clear_ds0300(root, cnc_id):
    """この機械で DS0300 が出ていないと読めた: 「自分の切替の DS0300」の印を、その機械の記録すべてから下ろす。"""
    try:
        paths = list((Path(root) / FOLDER).glob("*.json"))
    except OSError:
        return
    for p in paths:
        rec = load(p)
        if rec and cnc_id and rec.get("cnc_id") == cnc_id and rec.get("ds0300_own"):
            try:
                save(p, dict(rec, ds0300_own=False))
            except OSError:
                pass


def targets_from_job(items, nums, label):
    """plan_writes の items から、変換が変えた番号（nums）・その軸（label）だけ。{番号: {"from","to"}}。"""
    nums = {int(n) for n in nums or ()}
    out = {}
    for it in items or []:
        no = int(it["no"])
        if no in nums and str(it.get("label") or "") == label:
            out[no] = {"from": it["old"], "to": apz_zero(it["new"]) if no == LOOP_NO else it["new"]}
    return out


def _backup_text(folder):
    return (Path(folder) / "パラメータ.DAT").read_bytes().decode("cp932", errors="replace")


def values_of(text, nums, axis_no):
    """控えの文から {番号: 値}（その軸）。読めない番号があれば EasyError。"""
    out = {}
    for no in sorted({int(n) for n in nums}):
        v = fanuc_param.value_on_axis(text, no, axis_no)
        if v is None:
            raise M.EasyError(f"N{no:05d} の値を読めません")
        out[no] = str(v)
    return out


def targets_from_backup(folder, nums, axis_no, cnc_id):
    """前の控えから同じ番号を読む {番号: 値}。別の機械の控え・不完全な控え・読めない控えは EasyError。"""
    info = focas_backup.load_info(folder) if folder else None
    if not info:
        raise M.EasyError("前の控えを読めません")
    if not cnc_id or info.get("cnc_id") != cnc_id:
        raise M.EasyError("前の控えは別の機械のものです（機械ごとの番号（CNC ID）が違います）")
    if not info.get("complete"):
        raise M.EasyError("前の控えが不完全です")
    try:
        text = _backup_text(folder)
    except OSError:
        raise M.EasyError("前の控えを読めません")
    return values_of(text, nums, axis_no)


def check_from(bk, rec, to_stage):
    """機械の今の値（いま取った控え）が、記録の切替前と合うか。
    戻り値: [] 全部が切替前 ／ ["already"] 全部がもう切替後 ／ ["partial"] 途中まで（どれも前か後のどちらか）／ 違う理由の文。"""
    if bk["ident"].get("cnc_id") != rec.get("cnc_id"):
        return ["別の機械につながっています（機械ごとの番号（CNC ID）が、用意した記録と違います）"]
    t = targets(rec, to_stage)
    if not t:
        return ["切り替える値の用意がありません"]
    n_from = n_to = 0
    bad = []
    for no, v in t.items():
        now = fanuc_param.value_on_axis(bk["raw"], no, int(rec["axis_no"]))
        if same(no, now, v["to"]):
            n_to += 1
        elif same(no, now, v["from"]):
            n_from += 1
        elif no == LOOP_NO and same_but_apz_apc(now, v["from"]):      # 違うのは APC（#5）だけ: 人が 0 にした。書くと用意した値（#5=1）に戻る（画面に出す）
            n_from += 1
        else:
            bad.append(f"N{no:05d} が、用意したときと違います（機械 {now}・用意 {v['from']}）")
    if bad:
        return bad
    if n_to == len(t):
        return ["already"]
    return ["partial"] if n_to else []


def apc_note(bk, rec, to_stage):
    """機械の 1815 が、用意した値と APC（#5）だけ違うとき、画面に出す1行（黙って進めない）。違わなければ ""。"""
    v = targets(rec, to_stage).get(LOOP_NO)
    if not v:
        return ""
    now = fanuc_param.value_on_axis(bk["raw"], LOOP_NO, int(rec["axis_no"]))
    if same(LOOP_NO, now, v["from"]) or same(LOOP_NO, now, v["to"]) or not same_but_apz_apc(now, v["from"]) or not apc_differs(now, v["from"]):
        return ""
    return (f"N01815 の #5（APC）が、用意したときと違います（機械 {now}・用意 {v['from']}）。人が 0 にした形として進みます。"
            "書くと、用意した値の #5 に戻り、DS0300 が出ます。")


def next_step(checked):
    """check_from の戻り値 → 次にする所。write＝書く ／ readback＝読み戻しから ／ stop＝何も書かない。
    （記録の step は信じ切らず、機械の値で決める。）"""
    if checked == ["already"]:
        return "readback"
    if checked in ([], ["partial"]):
        return "write"
    return "stop"


def build_job(bk, t, settings, *, axis_no, seiban, unit, axis, host, port, to_stage, already=False):
    """控えと切替の値から、書く一覧（easy_machine_in.plan_step と同じ形の job）を作る。機械には触らない。
    already=True: 機械はもう切替後。読み戻して確かめるための一覧を、切替前の値を土台にして作る（書かない）。"""
    ident, raw, types, folder = bk["ident"], bk["raw"], bk["types"], bk["folder"]
    n = int(axis_no)
    label = f"A{n}"
    if already:
        for no, v in t.items():
            raw, ok = fanuc_param.set_on_axis(raw, no, v["from"], n)
            if not ok:
                raise M.EasyError(f"N{no:05d} が機械にありません")
    new, rows = raw, []
    for no, v in sorted(t.items()):
        old = fanuc_param.value_on_axis(raw, no, n)
        if old is None:
            raise M.EasyError(f"N{no:05d} が機械にありません")
        to = apz_zero(v["to"]) if no == LOOP_NO else v["to"]
        if same(no, old, to):
            continue
        new, ok = fanuc_param.set_on_axis(new, no, to, n)
        if not ok:
            raise M.EasyError(f"N{no:05d} が機械にありません")
        rows.append((str(no), label, str(old), str(to), "変更", True))
    if not rows:
        raise M.EasyError("書くものがありません（機械はすでに同じ値です）")
    family = ident.get("family") or ""
    wplan = focas_ops.plan_writes(raw, {"fmt": "fanuc", "rows": rows, "newtext": new}, types,
                                  verified=focas_ops.verified_list(settings, family))
    items = wplan["items"]
    if sorted((i["no"], i["label"]) for i in items) != sorted((int(r[0]), r[1]) for r in rows):
        raise M.EasyError("書く一覧が、用意した値と合いません")
    verify_keys = sorted(wplan["unverified"])
    problems = [b for b in wplan["blockers"]
                if not (verify_keys and b.startswith("型 ") and "まだ書いたことがありません" in b)]
    if problems:
        raise M.EasyError("書けない理由があります: " + "／".join(problems[:3]))
    focas_ops.save_plan_file(folder, new)
    return {"seiban": seiban, "unit": unit, "axes": [axis], "keep_motor": True, "host": host, "port": port,
            "family": family, "cnc_id": ident["cnc_id"], "backup_folder": str(folder),
            "backup_info": bk["res"].info, "items": items, "expected": wplan["expected"],
            "unwritable": wplan["unwritable"], "verify_keys": verify_keys, "newtext": new,
            "semi": to_stage == "semi", "plan_file": "", "made_at": time.strftime("%Y-%m-%d %H:%M:%S")}


# ------------------------------------------------------------------ DS0300（自分の切替で出たもの）
def ds0300_print(alarms):
    """いま出ている DS0300 の控え（番号・種類・軸・文言）。機械のアラーム一覧には出た時刻も回数も無いので、これより細かくは見分けられない。"""
    return sorted([str(a.get("code") or "").upper(), int(a.get("type") or 0), int(a.get("axis") or 0),
                   str(a.get("message") or a.get("msg") or a.get("text") or "")]
                  for a in alarms or [] if str(a.get("code") or "").upper() == DS0300)


def ds0300_is_own(rec, cnc_id, alarms, axis_no, loop_now=None, to_stage=""):
    """いま出ている DS0300 が、自分の切替で出たものか。
    ・切替を最後まで書いて（write_state=done）「原点を決め直さない」を選んだ記録がある
      （そのとき ds0300_own を立てる。次の切替を書き始めても残る。原点を決め直せば下ろす）
    ・または、この切替を書いている途中で止まっていて、1815 はもう切替後（半分のまま軸を動かさず、書き終える）
    どちらも、同じ機械で、DS0300 がこの軸のものだけのとき。記録の無い DS0300 は許さない。"""
    if not rec or rec.get("cnc_id") != cnc_id:
        return False
    own = [a for a in alarms or [] if str(a.get("code") or "").upper() == DS0300]
    if any(int(a.get("axis") or 0) != int(axis_no) for a in own):
        return False
    if rec.get("ds0300_own"):
        # 書いた直後に読んだものと同じときだけ。控えが無ければ確かめられないので、自分のものとしない
        return bool(rec.get("ds0300_print")) and ds0300_print(alarms) == [list(x) for x in rec["ds0300_print"]]
    return bool(rec.get("write_state") in ("writing", "stopped") and rec.get("to_stage") == to_stage
                and loop_now == to_stage)


def settings_with_ds0300(settings, unit):
    """DS0300 を「無視」に足した設定の写し（本物の設定は変えない）。"""
    d = dict((settings or {}).get("alarm_ignore") or {})
    key = str(unit) if str(unit or "").strip() else "*"
    d[key] = list(d.get(key) or []) + [DS0300]
    return dict(settings, alarm_ignore=d)


# ------------------------------------------------------------------ 前もって用意するプログラム（CARTO）
def save_program(path, stage, number, data, tilt):
    """記録の隣に、送るプログラムの中身を置く。戻り値は記録に入れる dict。"""
    p = Path(path)
    f = p.with_name(f"{p.stem}_{stage}_O{int(number)}.nc")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(data)
    return {"file": f.name, "sha256": hashlib.sha256(data).hexdigest(), "number": int(number), "tilt": bool(tilt)}


def program_plan(path, rec, stage):
    """用意したプログラム → easy_machine_in.prog_* に渡せる plan。無い・中身が変わっていれば None。"""
    try:
        e = (rec.get("programs") or {})[stage]
        data = (Path(path).parent / Path(e["file"]).name).read_bytes()
        if hashlib.sha256(data).hexdigest() != e["sha256"]:
            return None
        nums = [q["number"] for q in focas_ops.split_programs(data, fanuc.DEFAULT_EOB)]
    except Exception:
        return None
    if not nums:
        return None
    return {"programs": [{"nc": data, "numbers": nums, "lines": {n: f"O{n:04d}　CARTO の測定" for n in nums}}],
            "slots": [], "problems": [], "allowed": [], "choice": "", "ambiguous": False,
            "tilt": bool(e.get("tilt")), "carto": True}
