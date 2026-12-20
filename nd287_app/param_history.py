# -*- coding: utf-8 -*-
"""パラメータの履歴（2026-12-20 ゆうさん「FOCASでやる前に吸い取ったデータと、測定成功した時のパラメータを残して、
後で何かあったとき使えるように、わかりやすく見えるようにして、リストにして検索できるように」。Qt なし）。

残すもの（2種類を1つの一覧にまとめる）:
  ① 書く前の控え … 今までどおり focas_backup.take_backup が「機械バックアップ\\<機械>\\<日時>_書込前」に残すもの。
     ここでは中身をコピーせず、そのまま一覧に出す（二重に持たない。共有サーバーへも今までどおり写る）。
  ② 測定保存時のパラメータ … 測定結果を保存したとき、機械から読んだパラメータ全部（読むだけ）を
     「パラメータ履歴\\<機械>\\<日時>_測定保存_<機番>」に残す。履歴.json（誰・どの製品・どの測定・合否）と パラメータ.DAT。
     機械から読めなかったときは、読めなかったことと、使った控えの場所だけを残す（読めたふりをしない）。

決まり:
- 機械には書かない（読むだけ）。測定保存の残しは、保存を止めない（失敗しても保存は進む）。
- 控え（機械バックアップ）の中には作らない。latest_backup が「測定保存」を「書く前の控え」と取り違えないため。
- 共有サーバー: 足すだけ（shared_sync が「パラメータ履歴」を両方向に写す。消さない）。
"""
import json
import re
import time
from pathlib import Path

from . import fanuc_param, focas_backup

HISTORY_DIR = "パラメータ履歴"
INFO = "履歴.json"
PARAM_FILE = "パラメータ.DAT"
K_SUCCESS = "測定保存"      # 測定を保存したとき。合否は「内容」欄（合格／NGあり）。NGも残す
K_BEFORE = "書く前の控え"

_LABEL = {"書込前": K_BEFORE, "手動": "手動の控え", "書込後": "書いた後の姿"}


def history_root(settings=None):
    from . import settings as S
    return S.app_dir() / HISTORY_DIR


def backup_root(settings):
    return focas_backup.resolve_root(settings or {})


def _clean(s):
    return re.sub(r'[\\/:*?"<>|\s]+', "_", str(s or "")).strip("_")[:40] or "x"


class _Skip(Exception):
    """読まない・残さない理由（画面に出せる日本語）。"""


# ------------------------------------------------------------------ 測定保存を残す
def snapshot_success(settings, meta, *, expect_cnc_id="", factory=None, hosts=None, port_open=None, now=None, root=None):
    """機械から全パラメータを読んで、測定保存の履歴を1つ残す。読むだけ。戻り値は残したフォルダ。

    meta: {"serial": 機番, "model": 型式, "seiban": 受注伝票番号, "unit": 号機, "kind": 測定の種類,
           "axis": 傾斜/回転, "file": 保存したCSV名, "judge": 合否の文, "operator": 作業者,
           "pre_backup": 書く前の控えの場所}
    factory: 設定 → クライアント（試験では偽物）。hosts: 声をかける IP（無ければ台帳＋設定から）。
    expect_cnc_id: 測った機械の CNC ID（書く前の控えが覚えている）。読んだ機械の CNC ID と比べ、違えば値は残さない。
    空のとき（駆動装置・CARTOの読み込みなど、このアプリで機械につないで書いていない保存）は機械を読みに行かない
    （たまたまLANでつながっている別の号機の値を、この機番の実績にしないため。2026-12-20）。
    機械が見えない・読めないときも、履歴は残す（params=無し・理由つき）。例外は出さない。
    """
    from . import focas_client, focas_find, wizard_probe
    stamp = now or time.localtime()
    info = {
        "source": "param_history", "kind": K_SUCCESS,
        "taken_at": time.strftime("%Y-%m-%d %H:%M:%S", stamp),
        **{k: str(v) for k, v in (meta or {}).items() if v not in (None, "")},
        "params": "none", "reason": "",
    }
    data, ident = None, {}
    info["expect_cnc_id"] = str(expect_cnc_id or "")
    try:
        if not expect_cnc_id:
            raise _Skip("このアプリで機械につないで書いた記録が無い保存（駆動装置・CARTOの読み込みなど）なので、機械は読みに行きませんでした")
        try:
            port = int(settings.get("focas_port", focas_find.DEFAULT_PORT))
        except (TypeError, ValueError):
            port = focas_find.DEFAULT_PORT
        probe = port_open or focas_find.port_open
        ips = list(hosts) if hosts is not None else wizard_probe.candidate_hosts(
            settings, focas_find.registry_path(settings))
        host = next((ip for ip in ips if probe(ip, port, timeout=0.3)), "")
        if not host:
            info["reason"] = "機械につながっていなかったので、パラメータを読めませんでした"
        else:
            client = (factory or (lambda st: focas_client.make_client(st)))(settings)
            try:
                client.call("connect", {"host": host, "port": port,
                                        "timeout": focas_client.connect_timeout(settings),
                                        "families": dict(settings.get("focas_families") or {})})
                ident = client.call("identify") or {}
                if str(ident.get("cnc_id") or "") != str(expect_cnc_id):
                    info.update(host=host, port=port, cnc_id=ident.get("cnc_id"))
                    ident = {}
                    raise _Skip(f"つながった機械（CNC ID {info.get('cnc_id') or '読めず'}）は、測った機械ではなかったので、値は残しません")
                res = client.call("param_dump", {"kind": "param"})
                data = focas_client.FocasClient.decode_data(res)
                info.update(host=host, port=port, cnc_id=ident.get("cnc_id"),
                            cnc={k: ident.get(k) for k in ("cnc_type", "series", "version", "axis_names", "servo")})
                if not data.rstrip(b"\0").endswith(b"%"):
                    info["reason"] = "パラメータの最後まで読めていません（末尾が % ではありません）"
                    info["params"] = "partial"
                else:
                    info["params"] = "full"
            finally:
                try:
                    close = getattr(client, "close", None)
                    if close:
                        close()
                except Exception:
                    pass
    except _Skip as e:
        info["reason"] = str(e)
    except Exception as e:                       # 保存を止めない。理由を残す
        data = data if info.get("params") != "none" else None
        info["reason"] = info["reason"] or f"読めませんでした（{e.__class__.__name__}: {e}）"
    root = Path(root) if root else history_root(settings)
    mname = focas_backup.machine_dir_name(ident, str(info.get("unit") or "")) if ident else _clean(info.get("unit") or "機械不明")
    base = f"{time.strftime('%Y%m%d_%H%M%S', stamp)}_{K_SUCCESS}_{_clean(info.get('serial'))}"
    folder, n = root / mname / base, 1
    while folder.exists():
        n += 1
        folder = root / mname / f"{base}_{n}"
    folder.mkdir(parents=True)
    if data is not None:
        (folder / PARAM_FILE).write_bytes(data)          # 受け取ったバイトのまま
        import hashlib
        info["sha256"] = hashlib.sha256(data).hexdigest()
    (folder / INFO).write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return folder


# ------------------------------------------------------------------ 一覧
def _entry_success(folder, info):
    return {
        "kind": K_SUCCESS, "taken_at": info.get("taken_at", ""), "unit": info.get("unit", ""),
        "serial": info.get("serial", ""), "model": info.get("model", ""), "seiban": info.get("seiban", ""),
        "cnc_id": info.get("cnc_id", ""), "what": " ".join(x for x in (info.get("axis", ""), info.get("kind", ""), info.get("judge", "")) if x),
        "folder": str(folder), "has_params": (Path(folder) / PARAM_FILE).is_file(),
        "note": info.get("reason", ""), "pre_backup": info.get("pre_backup", ""), "info": info,
    }


def _entry_backup(folder, info):
    purpose = str(info.get("purpose") or "")
    return {
        "kind": _LABEL.get(purpose, f"控え（{purpose}）" if purpose else "控え"),
        "taken_at": info.get("taken_at", ""), "unit": info.get("unit", ""), "serial": "", "model": "", "seiban": "",
        "cnc_id": info.get("cnc_id", ""), "what": "パラメータ" + ("・プログラム" if (info.get("programs") or {}).get("saved") else "") + "全部の控え",
        "folder": str(folder), "has_params": (Path(folder) / PARAM_FILE).is_file(),
        "note": "" if info.get("complete", True) else "不完全", "pre_backup": "", "info": info,
    }


def list_entries(settings, *, hist_root=None, bk_root=None):
    """履歴と控えを1つの一覧にする（新しい順）。壊れたフォルダは飛ばす。"""
    out = []
    hr = Path(hist_root) if hist_root else history_root(settings)
    br = Path(bk_root) if bk_root else backup_root(settings)
    for root, make, source in ((hr, _entry_success, "param_history"), (br, _entry_backup, focas_backup.SOURCE)):
        try:
            if not root.is_dir():
                continue
            for mdir in root.iterdir():
                if not mdir.is_dir():
                    continue
                for b in mdir.iterdir():
                    try:
                        info = json.loads((b / (INFO if source == "param_history" else focas_backup.INFO_NAME)).read_text(encoding="utf-8")) if b.is_dir() else None
                    except (OSError, ValueError):
                        info = None
                    if info and info.get("source") == source:
                        e = make(b, info)
                        e["machine_dir"] = mdir.name
                        out.append(e)
        except OSError:
            continue
    out.sort(key=lambda e: (e["taken_at"], e["folder"]), reverse=True)
    return out


def strength(entry):
    """実績の強さ（設計 3-2）。強い=最後まで読めた＋合格／弱い=最後まで読めた＋NGあり・判定なし／数えるだけ=読めなかった。
    測定保存以外（書く前の控えなど）は ''。「回った」と「精度が出た」を混ぜない。"""
    if entry.get("kind") != K_SUCCESS:
        return ""
    info = entry.get("info") or {}
    if info.get("params") != "full" or not entry.get("has_params"):
        return "数えるだけ"
    return "強い" if info.get("judge_mark") == "pass" or str(info.get("judge", "")).startswith("合格") else "弱い"


def track_record(entries, model, *, unit=None, state=None):
    """同じ型式（「,ZA」等も含めそのまま）の実績。機番（台数）で数え、同じ機番は一番新しい1件だけ。
    戻り値 {"台数", "強い", "最後", "号機": [...]}。state を渡すと状態（モーター/クランプ/種類）も同じものだけ。"""
    best = {}
    for e in entries:
        if e.get("kind") != K_SUCCESS or str(e.get("model", "")).strip() != str(model).strip():
            continue
        if unit and e.get("unit") != unit:
            continue
        if state is not None and (e.get("info") or {}).get("state", "") != state:
            continue
        k = e.get("serial") or e["folder"]
        if k not in best or (e["taken_at"], e["folder"]) > (best[k]["taken_at"], best[k]["folder"]):
            best[k] = e
    es = list(best.values())
    return {"台数": len(es), "強い": sum(1 for e in es if strength(e) == "強い"),
            "最後": max((e["taken_at"] for e in es), default=""), "号機": sorted({e["unit"] for e in es if e["unit"]})}


def norm_unit(u):
    """'23号機' も '23' も同じに見る。"""
    return re.sub(r"号機$", "", str(u or "").strip())


def unit_record_text(entries, models, unit):
    """号機の一覧の1行に足す、同じ型式を回した実績の短い文（無ければ ''）。アプリは薦めない・並べ替えない（見せるだけ）。
    例: '［実績 同じ型式 3台（合格2）・最後 12/18］'。「回った」と「合格」を分けて書く。仮モーター・駆動装置は混ぜない（状態が違えば別の実績）は
    案0の状態で後から絞る。models は型式の一覧（先頭だけ使う）。"""
    ms = [str(m).strip() for m in (models or []) if str(m or "").strip()]
    if not ms:
        return ""
    u = norm_unit(unit)
    r = track_record([e for e in entries if norm_unit(e.get("unit")) == u], ms[0])
    if not r["台数"]:
        return ""
    last = r["最後"][5:10].replace("-", "/") if r["最後"] else ""
    return f"　［実績 同じ型式 {r['台数']}台（合格{r['強い']}）・最後 {last}］"


def record_notes(entries, models, shown_units):
    """号機の一覧の下に出す2つの知らせ（設計 案1）。見せるだけ（アプリは選ばない）。
    戻り値 {"外れたのに実績": [号機...], "初めて": bool}。
    外れたのに実績: 一覧（絞り込みの結果）に無いが、同じ型式を回した実績がある号機＝表のほうが間違っている疑い。
    初めて: 一覧の号機が全部、同じ型式の実績なし（一覧が空のときは言わない）。"""
    ms = [str(m).strip() for m in (models or []) if str(m or "").strip()]
    if not ms:
        return {"外れたのに実績": [], "初めて": False}
    shown = {norm_unit(u) for u in shown_units}
    done = {}
    for e in entries:
        if e.get("kind") == K_SUCCESS and str(e.get("model", "")).strip() == ms[0] and norm_unit(e.get("unit")):
            done.setdefault(norm_unit(e["unit"]), 0)
            done[norm_unit(e["unit"])] += 1
    out = sorted((u for u in done if u not in shown), key=lambda x: (len(x), x))
    return {"外れたのに実績": out, "初めて": bool(shown) and not any(u in done for u in shown)}


_FIELDS = ("kind", "taken_at", "unit", "serial", "model", "seiban", "cnc_id", "what", "note", "machine_dir")


def _norm(s):
    return str(s or "").lower().replace("　", " ")


def params_of(entry):
    """{(番号:int, ラベル): 値}。パラメータ.DAT が無ければ {}。"""
    p = Path(entry["folder"]) / PARAM_FILE
    try:
        text = p.read_bytes().decode("cp932", errors="replace")
    except OSError:
        return {}
    return {(int(n), lab): v for (n, lab), v in fanuc_param.values_map(text).items() if str(n).isdigit()}


_PNO = re.compile(r"^[nN]?(\d{1,5})(?:\s*[=:＝]\s*(\S+))?$")


def search(entries, query, *, kinds=None, load=params_of):
    """入れた文字で絞る。空白で区切った言葉は全部に合うもの（AND）。
    言葉が 1815 や N1815 や 1815=00100000 の形なら、その番号のパラメータを持つ履歴も拾う（=値があれば値も合うもの）。
    それ以外は 日時・号機・機番・型式・受注番号・種類・内容 の一部に合うもの。kinds を渡すと種類で先に絞る。"""
    rows = [e for e in entries if not kinds or e["kind"] in kinds]
    words = [w for w in re.split(r"\s+", _norm(query).strip()) if w]
    if not words:
        return rows
    out = []
    for e in rows:
        hay = " ".join(_norm(e.get(f)) for f in _FIELDS)
        vals = None
        ok = True
        for w in words:
            if w in hay:
                continue
            m = _PNO.match(w)
            if m:
                if vals is None:
                    vals = load(e)
                no, want = int(m.group(1)), m.group(2)
                hit = [v for (n, _l), v in vals.items() if n == no and (want is None or _norm(v) == want)]
                if hit:
                    continue
            ok = False
            break
        if ok:
            out.append(e)
    return out


def _axis_order(no, lab):
    """番号順、軸は A1, A2, … A10 の順（文字の順だと A1, A10, A2 になる）。"""
    return (no, [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", lab)])


def param_rows(entry, query=""):
    """1つの履歴のパラメータ [(番号, ラベル, 値)]（番号順）。query は 番号・値の一部。"""
    q = _norm(query).strip()
    rows = sorted(((n, lab, v) for (n, lab), v in params_of(entry).items()), key=lambda r: _axis_order(r[0], r[1]))
    if q:
        rows = [r for r in rows if q in str(r[0]) or q in _norm(r[1]) or q in _norm(r[2]) or q.lstrip("n") == str(r[0])]
    return rows


def compare(a, b):
    """2つの履歴の違い [(番号, ラベル, aの値, bの値)]。どちらかに無い方は ''。"""
    va, vb = params_of(a), params_of(b)
    out = []
    for k in sorted(set(va) | set(vb), key=lambda k: _axis_order(*k)):
        x, y = va.get(k, ""), vb.get(k, "")
        if x != y:
            out.append((k[0], k[1], x, y))
    return out


def to_csv_rows(entries):
    head = ["日時", "種類", "号機", "機番", "型式", "受注番号", "内容", "パラメータ有り", "メモ", "場所"]
    return [head] + [[e["taken_at"], e["kind"], e["unit"], e["serial"], e["model"], e["seiban"], e["what"],
                      "はい" if e["has_params"] else "いいえ", e["note"], e["folder"]] for e in entries]


# ------------------------------------------------------------------ 製品の値と個体の値（設計 3-5）・前に合格した時との違い（案2）
# 1台ごとに違うのが正しい番号。比べない・見本にしない（決まりの表。実績からの自動判定は件数が溜まってから）。
# 1850〜1852=グリッドシフト・バックラッシ補正、1815=原点の印(#4)を含む位置検出の設定、1320/1321=ソフトリミット、
# 2139・2377〜2381=特注で「書かない」と決めた1台ごとの値（tokuchu.py と同じ）。ピッチ誤差補正は別ファイルなので対象外。
INDIVIDUAL_NUMBERS = frozenset({1850, 1851, 1852, 1815, 1320, 1321, 2139, 2377, 2378, 2379, 2380, 2381})
# 食い違えば止めたい（赤）番号: 2020 モーター番号・2165 アンプ最大電流・1815 のフル/セミの印
CRITICAL_NUMBERS = frozenset({2020, 2165, 1815})


def last_good(entries, model, *, unit=None, state=None, tilt=None):
    """同じ型式・同じ状態で、強い実績の最新1件（同じ号機を先に、無ければ別の号機）。戻り値 (entry, 同じ号機か) か (None, False)。"""
    pool = [e for e in entries if e.get("kind") == K_SUCCESS and strength(e) == "強い"
            and str(e.get("model", "")).strip() == str(model).strip()
            and (state is None or (e.get("info") or {}).get("state", "") == state)
            and (tilt is None or (e.get("info") or {}).get("axis", "") == ("傾斜" if tilt else "回転"))]
    pool.sort(key=lambda e: (e["taken_at"], e["folder"]), reverse=True)
    same = [e for e in pool if unit and norm_unit(e.get("unit")) == norm_unit(unit)]
    if same:
        return same[0], True
    return (pool[0], False) if pool else (None, False)


def diff_with_last_good(planned, entry):
    """これから書く値 planned {(番号, 軸の札): 値} を、前に合格した時の値と比べる（個体の値は比べない）。
    戻り値 {"違う": [(番号, 札, 今回, 前回)], "同じ": 件数, "赤": [違うもののうち 2020・2165・1815]}。
    前回だけにあった番号の知らせ（「前回はこれも変えていました」）は、書込ジョブ.json を読む形で次に足す（未実装）。"""
    prev = params_of(entry)
    diff, same = [], 0
    for k, v in sorted(planned.items()):
        if k[0] in INDIVIDUAL_NUMBERS:
            continue
        if k in prev:
            if str(prev[k]) == str(v):
                same += 1
            else:
                diff.append((k[0], k[1], v, prev[k]))
    red = [d for d in diff if d[0] in CRITICAL_NUMBERS]
    return {"違う": diff, "同じ": same, "赤": red}


def last_good_columns(items, entries, model, unit=""):
    """書く一覧 items（{"no","label","new"}）の各行に出す「前に合格した時の値」の文と、概要の1文。
    戻り値 (行ごとの [(文, 色 '' / 'amber' / 'red')], 概要の文)。実績が無ければ (空の文のリスト, 無しの旨)。モデルが空なら ([], '')。
    見せるだけ（止めない）。個体の値は比べない。通常画面（gui.FocasWriteDialog）と はじめてモードの両方がこの形を使えるようにした。"""
    model = str(model or "").strip()
    if not model:
        return [], ""
    entry, same = last_good(entries, model, unit=unit)
    if entry is None:
        return [("", "") for _ in items], f"前に合格した実績: 無し（{model} は、まだこのアプリで合格まで測った履歴がありません）"
    planned = {(it["no"], it.get("label") or ""): it["new"] for it in items}
    d = diff_with_last_good(planned, entry)
    diffs = {(n, lab): old for n, lab, _new, old in d["違う"]}
    prev = params_of(entry)
    out = []
    for it in items:
        k = (it["no"], it.get("label") or "")
        if it["no"] in INDIVIDUAL_NUMBERS:
            out.append(("（1台ごとの値・比べません）", ""))
        elif k in diffs:
            out.append((f"違う: 前回 {diffs[k]}", "red" if it["no"] in CRITICAL_NUMBERS else "amber"))
        elif k in prev:
            out.append(("同じ", ""))
        else:
            out.append(("（前回の記録に無し）", ""))
    who = f"{entry['taken_at'][:10]} {entry.get('serial') or ''} {entry.get('unit') or ''}" + ("" if same else "（別の号機の実績）")
    red = f"　モーター番号・アンプ容量・原点の印が違います（{len(d['赤'])}件）" if d["赤"] else ""
    return out, f"前に合格した時（{who}）と: 同じ {d['同じ']} 件・違う {len(d['違う'])} 件{red}（止めません。見て進んでください）"


def master_suggestions(entries, controllers):
    """制御装置マスタの空欄・食い違いを、回した実績（機械から読んだ値）で知らせる（案4。見せるだけ。黙って直さない）。
    戻り値 [{"号機", "項目", "実績", "マスタ", "種類"('空欄'|'食い違い'), "日時"}]。号機ごとに最新の、最後まで読めた実績だけ使う。
    実績1回だけで書き換えない（ここは出すだけ。入れるのは人）。"""
    latest = {}
    for e in entries:
        if e.get("kind") != K_SUCCESS or not e.get("has_params"):
            continue
        u = norm_unit(e.get("unit"))
        if u and ((e["taken_at"], e["folder"]) > (latest.get(u, {}).get("taken_at", ""), latest.get(u, {}).get("folder", ""))):
            latest[u] = e
    out = []
    by_unit = {norm_unit(c.unit): c for c in controllers or []}
    for u, e in sorted(latest.items(), key=lambda kv: (len(kv[0]), kv[0])):
        c = by_unit.get(u)
        cnc = (e.get("info") or {}).get("cnc") or {}
        if c is None:
            continue
        for item, got, have in (("サーボ", str(cnc.get("servo") or "").strip(), c.servo),
                                ("版(ver)", str(cnc.get("version") or "").strip(), c.ver)):
            if not got:
                continue
            if not have:
                out.append({"号機": u, "項目": item, "実績": got, "マスタ": "", "種類": "空欄", "日時": e["taken_at"]})
            elif have.replace(" ", "") != got.replace(" ", "") and got.replace(" ", "") not in have.replace(" ", ""):
                out.append({"号機": u, "項目": item, "実績": got, "マスタ": have, "種類": "食い違い", "日時": e["taken_at"]})
    return out


def motor_suggestions(entries, motor_rows, load=None):
    """回した実績の 2020（モーター番号）と 2165（アンプ）の組を、モーター番号表と比べる（案4。見せるだけ）。
    戻り値 master_suggestions と同じ形（種類 '表に無い'|'表と食い違い'）。表の手で足した行（根拠「利用者」）は何も言わない。
    同じ番号で軸ごとに容量が違えば決めつけない。"""
    from . import motor_auto, motor_capacity
    load = load or params_of
    by_no = {str(r.get("モーター番号", "")).lstrip("0"): r for r in motor_rows or [] if r.get("モーター番号")}
    latest = {}
    for e in entries:
        if e.get("kind") != K_SUCCESS or not e.get("has_params"):
            continue
        u = norm_unit(e.get("unit"))
        if u and ((e["taken_at"], e["folder"]) > (latest.get(u, {}).get("taken_at", ""), latest.get(u, {}).get("folder", ""))):
            latest[u] = e
    out = []
    for u, e in sorted(latest.items(), key=lambda kv: (len(kv[0]), kv[0])):
        vals = load(e)
        axes = {}
        for (no, lab), v in vals.items():
            if no in (2020, 2165):
                axes.setdefault(lab, {})["motor_id" if no == 2020 else "amr"] = v
        for p in motor_auto.propose_from_machine(axes, unit=u):
            r = by_no.get(p["モーター番号"])
            if r is None:
                out.append({"号機": u, "項目": f"モーター {p['モーター番号']}", "実績": p["容量"], "マスタ": "", "種類": "表に無い", "日時": e["taken_at"]})
            elif motor_capacity.is_user_row(r):
                continue
            elif r.get("容量") and motor_capacity.norm_cap(r["容量"]) != motor_capacity.norm_cap(p["容量"]):
                out.append({"号機": u, "項目": f"モーター {p['モーター番号']}", "実績": p["容量"], "マスタ": r["容量"], "種類": "表と食い違い", "日時": e["taken_at"]})
    return out
