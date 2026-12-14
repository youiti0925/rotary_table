# -*- coding: utf-8 -*-
"""はじめてモード: 分割を測り終えたあと、機械にバックラッシ補正（パラメータ 1851・1852）を入れ直す（Qt なし）。

なぜ要るか: 作業標準では分割はバックラッシ補正 0 で測る。アプリが製品の値を書くとき、個体データ（1850〜1852）は
0 にして書く（param_build.ZERO_INDIVIDUAL_PARAMS）。測り終えたら、機械に本来の補正量を入れ直す。
決め方（2026-12-14。ゆうさんの依頼を、この読み方で作った。違えば直す）:
- 入れる値は人が決める。アプリは出どころを並べて見せるだけで、初めは何も選ばない:
    ① 測る前の機械の値（作業標準の手順で、機械から読んだ 0 でない値／書く前の控えの値）
    ② 組立の人がパラメータ表に書いた値（手で入れる）
  今回測った総合バックラッシは「参考」に出すだけ。検出単位への換算（秒→パルス）は確かめていないので、自動では入れない。
- 機械に書く中身は今ある部品のまま（控え→一覧 plan_writes→書込 focas_ops.run_write→読み戻し）。
  非常停止中・運転中でない・CNC ID・控え・許したアラームの点検は run_write の中で全部かかる。
  書くのは、画面の［書く］を押したときだけ。ここの関数は、呼ばれたとき以外は機械に触らない。
- 差分だけ書く（今の値と同じ番号は書かない）。
"""
import re
import time
from pathlib import Path

from . import easy_flow, easy_machine_in as M, fanuc_param, focas_ops, param_build

NUMBERS = easy_flow.BACKLASH_PARAMS          # ("1851", "1852")
NAMES = {"1851": "バックラッシ補正量", "1852": "早送りのときのバックラッシ補正量"}
LIMIT = 9999                                  # 1851・1852 の範囲（検出単位）。範囲外は書かない
SOURCES = ("seen", "backup", "table")
SOURCE_TEXT = {"seen": "測る前に機械から読んだ値", "backup": "書く前の控えの値", "table": "パラメータ表の値（手で入れる）"}


def axis_label(names, axis):
    """軸の文字 → ラベル（A1〜）。軸の名前の並びが分からなければ None。"""
    names = [str(n).upper()[:1] for n in (names or [])]
    a = str(axis or "").upper()[:1]
    return f"A{names.index(a) + 1}" if a in names else None


def _num(v):
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def candidates(axes, names, *, seen=None, folders=()):
    """軸ごと・番号ごとの「元の値」の候補。戻り値 {軸: {番号: [{"source","value","from"}…]}}（0 のものは入れない。0 は「補正なし」で、
    入れ直す意味がないため）。folders は古い順の控えのフォルダ（このセッションで書く前に取ったもの）。"""
    out = {}
    texts = []
    for f in folders or ():
        try:
            texts.append((Path(f), (Path(f) / "パラメータ.DAT").read_bytes().decode("cp932", errors="replace")))
        except OSError:
            continue
    for a in [str(x).upper()[:1] for x in axes or [] if x]:
        out[a] = {}
        for no in NUMBERS:
            lst = []
            sv = ((seen or {}).get(a) or {}).get(no)
            if _num(sv) not in (None, 0.0):
                lst.append({"source": "seen", "value": str(sv).strip(), "from": "作業標準の手順で、機械から読んだ値"})
            lab = axis_label(names, a)
            if lab:
                for folder, text in texts:
                    v = fanuc_param.get_value(text, no, lab)
                    if _num(v) not in (None, 0.0):
                        lst.append({"source": "backup", "value": str(v).strip(), "from": f"控え {folder.name}"})
                        break                   # いちばん古い控え（このセッションで書く前の機械の姿）
            out[a][no] = lst
    return out


def default_choice(cands):
    """初めから選んでおく出どころ。機械から読んだ値と控えの値が同じなら、それ。違えば選ばない（人が決める）。"""
    vals = {c["value"] for c in cands or []}
    if cands and len(vals) == 1:
        return {"source": cands[0]["source"], "value": cands[0]["value"]}
    return None


def check_value(text):
    """手で入れた値の点検。戻り値 (正規の文字 or None, 理由)。整数・-9999〜9999。"""
    s = str(text or "").strip()
    if not re.fullmatch(r"[+-]?\d+", s):
        return None, "整数で入れてください（例 12）"
    v = int(s)
    if abs(v) > LIMIT:
        return None, f"{-LIMIT}〜{LIMIT} の範囲で入れてください"
    return str(v), ""


def measured_rows(rows):
    """画面に参考で出す、今回測った総合バックラッシの行。rows=[(項目, 値)]。"""
    return [(str(k), str(v)) for k, v in (rows or []) if "総合バックラッシ" in str(k)]


def plan_job(bk, settings, wanted, names, *, unit="", seiban="", host="", port=None):
    """機械には触らない。bk=M.backup_step の結果（いまの機械の控え）、wanted={軸: {番号: 値の文字}} → 書く一覧（job）。
    今の値と同じ番号は書かない。1件も無ければ EasyError。"""
    raw = bk["raw"]
    newtext, rows, bad = raw, [], []
    for a, nos in (wanted or {}).items():
        lab = axis_label(names, a)
        if not lab:
            bad.append(f"{a}軸が、機械の軸の中に見つかりません")
            continue
        for no, val in nos.items():
            v, why = check_value(val)
            if v is None:
                bad.append(f"{a}軸 {no}: {why}")
                continue
            old = fanuc_param.get_value(raw, no, lab)
            if old is None:
                bad.append(f"{a}軸 {no}: 機械の控えに、この番号がありません")
                continue
            newtext, ok = fanuc_param.set_value(newtext, no, v, lab)
            if not ok:
                bad.append(f"{a}軸 {no}: 値を置き換えられませんでした")
    if bad:
        raise M.EasyError("入れられない値があります: " + "／".join(bad[:3]))
    diff = fanuc_param.diff(raw, newtext)
    if not diff:
        raise M.EasyError("機械は、もうその値です（書くものがありません）")
    rows = [(str(n), l, o, nv, "", True) for (n, l, o, nv) in diff]
    plan = {"fmt": "fanuc", "newtext": newtext, "rows": rows}
    ident, res, folder, types = bk["ident"], bk["res"], bk["folder"], bk["types"]
    family = ident.get("family") or ""
    wplan = focas_ops.plan_writes(raw, plan, types, verified=focas_ops.verified_list(settings, family))
    focas_ops.save_plan_file(folder, newtext)
    verify_keys = sorted(wplan["unverified"])
    problems = [b for b in wplan["blockers"] if not (verify_keys and b.startswith("型 ") and "まだ書いたことがありません" in b)]
    if problems:
        raise M.EasyError("書けない理由があります: " + "／".join(problems[:3]))
    return {"seiban": seiban, "unit": unit, "axes": [a for a in (wanted or {})], "keep_motor": True, "host": host, "port": port,
            "family": family, "cnc_id": ident["cnc_id"], "backup_folder": str(folder), "backup_info": res.info,
            "items": wplan["items"], "expected": wplan["expected"], "unwritable": wplan["unwritable"],
            "verify_keys": verify_keys, "newtext": newtext, "semi": False, "plan_file": "",
            "made_at": time.strftime("%Y-%m-%d %H:%M:%S")}


def read_current(client, axes, names):
    """いまの機械の 1851・1852（読むだけ）。{軸: {番号: 値 or None}}。"""
    out = {}
    nm = [str(n).upper()[:1] for n in names or []]
    for a in [str(x).upper()[:1] for x in axes or [] if x]:
        if a not in nm:
            continue
        got = {}
        for no in NUMBERS:
            try:
                got[no] = (client.call("param_read", {"no": int(no), "label": f"A{nm.index(a) + 1}"}) or {}).get("value")
            except Exception:
                got[no] = None
        out[a] = got
    return out


def item_text(it):
    """書く一覧の1行（画面用）。例: 'B軸 1851 バックラッシ補正量  0 → 12'"""
    return f"N{it['no']:05d} {it.get('label') or '-'}  {it['old']} → {it['new']}"
