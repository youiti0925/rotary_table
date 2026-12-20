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


# ------------------------------------------------------------------ 測定保存を残す
def snapshot_success(settings, meta, *, factory=None, hosts=None, port_open=None, now=None, root=None):
    """機械から全パラメータを読んで、測定保存の履歴を1つ残す。読むだけ。戻り値は残したフォルダ。

    meta: {"serial": 機番, "model": 型式, "seiban": 受注伝票番号, "unit": 号機, "kind": 測定の種類,
           "axis": 傾斜/回転, "file": 保存したCSV名, "judge": 合否の文, "operator": 作業者,
           "pre_backup": 書く前の控えの場所}
    factory: 設定 → クライアント（試験では偽物）。hosts: 声をかける IP（無ければ台帳＋設定から）。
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
    try:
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
