# -*- coding: utf-8 -*-
"""FOCAS で機械から取った「控え（バックアップ）」。Qt 非依存。

設計: docs/設計_FOCAS基本.md §6.3。

決まり:
1. BASIC フォルダ（param_basic_dir）・製品データのフォルダ（param_product_dir）と同じ場所・
   その中には置かない（断る）。設定を保存するときと、控えを書く直前の2回見る。
2. ファイル名を `F<数字>BASIC…` にしない（controllers.basic_file_for_unit が拾わないように）。
3. 受け取ったバイトを変えない（LF のまま保存。LF CR CR に直さない）。
4. 出どころは中身の形ではなく 控え_情報.json（"source": "focas"）で持つ。
5. 取った直後に点検する。指摘があれば「不完全」にして、書込に進ませない。
6. 号機番号は機械から読めない。号機マスタで候補を出すだけで、決め打ちしない。
"""

import base64
import csv
import hashlib
import json
import os
import re
import time
from pathlib import Path

from . import fanuc_param

SOURCE = "focas"
INFO_NAME = "控え_情報.json"
TABLE_NAME = "控え表.txt"
TYPES_NAME = "型情報.csv"
PROGRAM_DIR = "プログラム"
SUBDIR_END_RC = 0       # フォルダ一覧の正常な終わり（実機 31i の記録）
ALLDIR_END_RC = 3       # プログラム一覧の正常な終わり

# (命令の種別, 保存するファイル名, 必須か)。ワーク原点オフセットは戻り値 6 で読めなかった【事実】
DUMPS = (
    ("param", "パラメータ.DAT", True),
    ("pitch", "ピッチ誤差補正.DAT", True),
    ("macro", "カスタムマクロ変数.DAT", True),
    ("tool", "工具補正.DAT", True),
    ("workofs", "ワーク原点オフセット.DAT", False),
)


# PMC のタイマ・カウンタ・キープリレー・データ表（読むだけ。ラダーのプログラム本体ではない。2026-12-17 ゆうさん「必ず控え」）
PMC_AREAS = (("T", "タイマ"), ("K", "キープリレー"), ("C", "カウンタ"), ("D", "データ表"))


class BackupError(Exception):
    """控えを取れない（取らない）理由。message は画面に出せる日本語。"""


def _norm(p):
    s = os.path.normcase(os.path.abspath(os.path.expanduser(str(p))))
    return s.rstrip("\\/") or s


def _variants(p):
    """同じ場所の別の書き方（書いたまま・realpath で本当の場所に直したもの）。
    割当ドライブ・subst・ジャンクション・シンボリックリンク・短い名前（PROGRA~1）は
    realpath が本当の場所に直す。割当ドライブは UNC（\\\\サーバー\\共有）の形に直ることがある。"""
    raw = os.path.expanduser(str(p))
    out = [_norm(raw)]
    try:
        out.append(_norm(os.path.realpath(raw)))
    except (OSError, ValueError):
        pass
    return out


def _inside(child, parent):
    """child が parent と同じ場所か、その中か。名前の比べ・realpath・samefile の3通りで見る。
    UNC と割当ドライブは、realpath が同じ形に直せた範囲で一致する（直せなければ別の場所と見る）。"""
    for c in _variants(child):
        for p in _variants(parent):
            if c == p or c.startswith(p + os.sep):
                return True
    # 実在するなら、ファイルシステムが「同じ場所」と言うかで見る（名前の書き方によらない）
    try:
        if os.path.exists(parent):
            cur = Path(os.path.abspath(os.path.expanduser(str(child))))
            for a in (cur, *cur.parents):
                try:
                    if a.exists() and os.path.samefile(a, parent):
                        return True
                except OSError:
                    continue
    except (OSError, ValueError):
        pass
    return False


def resolve_root(settings):
    """控えの置き場所。相対ならアプリのフォルダ基準（save_root と同じ決まり）。"""
    from . import settings as S
    root = str(settings.get("focas_backup_dir") or "機械バックアップ")
    p = Path(root)
    return p if p.is_absolute() else S.app_dir() / p


def _forbidden_dirs(settings):
    from . import settings as S
    out = []
    for key in ("param_basic_dir", "param_product_dir"):
        v = str(settings.get(key) or "").strip()
        if v:
            p = Path(v)
            out.append((key, p if p.is_absolute() else S.app_dir() / p))
    return out


LABELS = {"param_basic_dir": "BASIC フォルダ", "param_product_dir": "製品データのフォルダ"}


def check_destination(root, settings):
    """控えの置き場所が BASIC・製品データのフォルダと重なっていたら断る。"""
    if not str(root).strip():
        raise BackupError("控えを置くフォルダが決まっていません")
    for key, p in _forbidden_dirs(settings):
        if _inside(root, p):
            raise BackupError(
                f"控えの置き場所が{LABELS[key]}（{p}）と同じか、その中です。"
                "機械から取った控えをここに置くと、実機にある番号の判定が狂うので、"
                "別のフォルダを選んでください")
    return Path(root)


def _clean(name):
    return re.sub(r'[\\/:*?"<>|\s]+', "_", str(name)).strip("_") or "x"


def machine_dir_name(ident, unit=""):
    """<CNC ID の先頭8桁>_<機種>[_号機NN]。例 3C7B5D01_31i_号機23"""
    cid = (ident.get("cnc_id") or "").split("-")[0] or "UNKNOWN"
    typ = ident.get("cnc_type") or "?"
    name = f"{cid}_{typ}i"
    if unit:
        name += f"_号機{unit}"
    return _clean(name)


def unit_candidates(ident, controllers):
    """機種・版・軸数で号機マスタを引く。号機番号は機械から読めないので候補だけ（決め打ちしない）。"""
    typ = str(ident.get("cnc_type") or "").strip()
    mt = str(ident.get("mt_type") or "").strip()
    ver = str(ident.get("version") or "").strip()
    axes = ident.get("axes")
    out = []
    for c in controllers or []:
        # 制御装置マスタの「Oi-MD」は 0 が英字の O で書かれている（27・28号機ほか）。同じ 0i として見る
        m = re.match(r"^\s*([0-9Oo]+)i\s*-?\s*([A-Za-z]*)", str(c.cnc))
        if not m or m.group(1).replace("O", "0").replace("o", "0") != typ:
            continue
        if mt and m.group(2) and mt.upper() not in m.group(2).upper():
            continue
        if ver and str(c.ver).strip() and str(c.ver).strip() != ver:
            continue
        if axes and len(c.axes()) != axes:
            continue
        out.append(str(c.unit))
    return out


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _safe_rel(path):
    """機械のパス（//CNC_MEM/USER/PATH1/O901）→ 控えの中の相対パス。"""
    parts = [p for p in str(path).split("/") if p]
    return Path(PROGRAM_DIR, *[_clean(p) if not re.match(r"^[A-Za-z0-9_.\-]+$", p) else p
                               for p in parts])


class BackupResult:
    def __init__(self, folder, complete, problems, info, warnings=()):
        self.warnings = list(warnings)
        self.folder = folder
        self.complete = complete
        self.problems = problems
        self.info = info


def take_backup(client, root, settings, *, purpose="手動", unit="", host="", port=None,
                controllers=None, cancel=None, progress=None, now=None, only_programs=None, dumps=None, with_types=False):
    """機械から控えを取って root の下に保存する。

    only_programs（番号の集まり）を渡すと、プログラムは一覧を全部読んだうえで、その番号の中身だけを読む。
    dumps（"param" など）を渡すと、その種類だけを読む（型情報も読まない。with_types=True なら型情報は読む）。測定プログラムを送る前の
    2回目の控え用（2026-12-12 利用者「いいよ」: 全部の控えは書く前の1回目で取る。2回目は上書きする番号と一覧だけ）。

    読むだけ（書込の命令は呼ばない）。戻り値は BackupResult。
    接続が切れたとき（lost）は例外のまま上へ出す（途中までの控えは「不完全」として残す）。
    """
    from . import focas_client as C
    prog = progress or (lambda done, total, note: None)
    stop = cancel or (lambda: False)
    check_destination(root, settings)

    ident = client.call("identify")
    stamp = (now or time.localtime())
    mdir = Path(root) / machine_dir_name(ident, unit)
    base = f"{time.strftime('%Y%m%d_%H%M%S', stamp)}_{_clean(purpose)}"
    folder, n = mdir / base, 1
    while folder.exists():
        n += 1
        folder = mdir / f"{base}_{n}"
    check_destination(folder, settings)            # 書く直前にもう一度（2回目）
    folder.mkdir(parents=True)

    files, unread, problems, warnings = {}, {}, [], []
    info = {
        "source": SOURCE, "purpose": purpose,
        "taken_at": time.strftime("%Y-%m-%d %H:%M:%S", stamp),
        "host": host, "port": port,
        "cnc": {k: ident.get(k) for k in ("cnc_type", "mt_type", "series", "version", "axes",
                                          "max_axis", "axis_names", "servo", "soft", "family")},
        "cnc_id": ident.get("cnc_id"), "unit": unit,
        "unit_candidates": unit_candidates(ident, controllers),
    }

    def save(rel, data):
        p = folder / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)                         # 受け取ったバイトのまま
        files[str(Path(rel).as_posix())] = {"size": len(data), "sha256": _sha(data)}

    use_dumps = [d for d in DUMPS if dumps is None or d[0] in set(dumps)]
    only = None if only_programs is None else {int(n) for n in only_programs}
    if only is not None or dumps is not None:
        info["partial"] = {"programs": sorted(only) if only is not None else None,
                           "dumps": [d[0] for d in use_dumps]}
    use_pmc = dumps is None          # 全部の控えのとき PMC の T・K・C・D も取る（2回目の部分控えは取らない）
    total_steps = 2 + len(use_dumps) + (len(PMC_AREAS) if use_pmc else 0)
    step = 0

    def tick(note):
        nonlocal step
        step += 1
        prog(step, total_steps, note)

    cancelled = False
    try:
        info["program_info"] = client.call("prog_info")
        tick("プログラムの登録数")
        pinfo = client.call("param_info") if (dumps is None or with_types) else {"types": []}
        types = pinfo["types"]
        if pinfo.get("complete") is False:
            problems.append(
                f"型情報を最後まで読めませんでした（最後の戻り値 {pinfo.get('last_rc')}、"
                f"次の番号 {pinfo.get('next_no')}）")
            info["types_end"] = {"last_rc": pinfo.get("last_rc"), "next_no": pinfo.get("next_no")}
        with open(folder / TYPES_NAME, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["番号", "型コード"])
            w.writerows(types)
        files[TYPES_NAME] = {"size": (folder / TYPES_NAME).stat().st_size,
                             "sha256": _sha((folder / TYPES_NAME).read_bytes())}
        info["types_count"] = len(types)
        tick("型情報")

        texts = {}
        for kind, fname, required in use_dumps:
            if stop():
                cancelled = True
                break
            try:
                res = client.call("param_dump", {"kind": kind})
                data = C.FocasClient.decode_data(res)
            except C.FocasError as e:
                if e.kind in ("lost", "not_connected", "timeout"):
                    raise
                unread[fname] = e.message
                if required:
                    problems.append(f"{fname} を読めませんでした: {e.message}")
                tick(fname)
                continue
            save(fname, data)
            texts[kind] = data
            if not data.rstrip(b"\0").endswith(b"%"):
                problems.append(f"{fname} の末尾が % ではありません（最後まで読めていません）")
            tick(fname)

        if use_pmc and not cancelled:
            info["pmc"] = {}
            for area, label in PMC_AREAS:
                if stop():
                    cancelled = True
                    break
                fname = f"PMC_{area}_{label}.bin"
                try:
                    res = client.call("pmc_dump", {"area": area})
                except C.FocasError as e:
                    if e.kind in ("lost", "not_connected", "timeout"):
                        raise
                    unread[fname] = e.message
                    problems.append(f"PMC の {area}（{label}）を読めませんでした: {e.message}")
                    tick(fname)
                    continue
                data = base64.b64decode(res.get("data", ""))
                if not data:
                    unread[fname] = "1 バイトも読めませんでした"
                    problems.append(f"PMC の {area}（{label}）を読めませんでした（1 バイトも読めません）")
                else:
                    save(fname, data)
                    info["pmc"][area] = {"bytes": len(data), "capped": bool(res.get("capped"))}
                    if res.get("capped"):
                        warnings.append(f"PMC の {area} は上限（{len(data)} バイト）まで読みました。終わりを確かめられていません")
                tick(fname)

        if "param" in texts:
            text = texts["param"].decode("cp932", errors="replace")
            nums = fanuc_param.numbers_in(text)
            info["numbers"] = len(nums)
            for p in fanuc_param.validate_prm(text):
                problems.append(f"パラメータ: {p}")
            if not nums:
                problems.append("パラメータの番号が1つも読めません")

        listed, saved, n_folders, list_rcs, comments = [], 0, 0, [], {}
        if not cancelled:
            tree = client.call("prog_list", {"path": "//CNC_MEM/", "recursive": True})["tree"]
            for t in tree:
                for pr in t["programs"]:
                    listed.append(t["path"] + pr["name"])
                    comments[t["path"] + pr["name"]] = str(pr.get("comment") or "")
                n_folders += len(t.get("folders") or [])
                rs, ra = t.get("rc_sub"), t.get("rc_all")
                list_rcs.append({"path": t["path"], "rc_sub": rs, "rc_all": ra})
                # 正常な終わりは subdir が 0（件数 0）・alldir が 3 だけ（実機の記録）
                if rs != SUBDIR_END_RC or ra != ALLDIR_END_RC:
                    problems.append(
                        f"プログラムの一覧を最後まで読めませんでした: {t['path']}"
                        f"（フォルダ一覧の戻り値 {rs}・プログラム一覧の戻り値 {ra}。"
                        f"正常な終わりは {SUBDIR_END_RC} と {ALLDIR_END_RC}）")
            to_read = listed
            if only is not None:                     # 上書きする番号だけ（一覧は全部残す）
                from .focas_ops import is_app_made   # アプリが前に作った測定プログラムも読む（片付けの候補を探せるように）
                to_read = [pth for pth in listed if ((m := re.fullmatch(r"[Oo]0*(\d+)", pth.rsplit("/", 1)[-1]))
                                                     and int(m.group(1)) in only) or is_app_made(comments.get(pth))]
            for i, path in enumerate(to_read):
                if stop():
                    cancelled = True
                    break
                try:
                    res = client.call("prog_read", {"path": path})
                    data = C.FocasClient.decode_data(res)
                except C.FocasError as e:
                    if e.kind in ("lost", "not_connected", "timeout"):
                        raise
                    unread[path] = e.message
                    problems.append(f"プログラム {path} を読めませんでした: {e.message}")
                    prog(step, total_steps + len(to_read), path)
                    continue
                if not data.rstrip(b"\0").endswith(b"%"):
                    problems.append(f"プログラム {path} の末尾が % ではありません")
                save(_safe_rel(path), data)
                saved += 1
                prog(total_steps + i + 1, total_steps + len(to_read), path)
        info["programs"] = {"listed": len(listed), "saved": saved, "paths": listed,
                            "folders": n_folders, "list_rcs": list_rcs}
        reg = (info.get("program_info") or {}).get("registered")
        if not cancelled and isinstance(reg, int) and reg != len(listed) + n_folders:
            warnings.append(
                f"登録本数 {reg} と、たどった数（プログラム {len(listed)} 本 + フォルダ "
                f"{n_folders} 個 = {len(listed) + n_folders}）が合いません。"
                "登録本数はプログラムとフォルダを合わせた数のようです（目安なので、控えは不完全とはしていません）。"
                "読み漏れが無いか確かめてください")
        if not cancelled and saved != len(to_read):
            problems.append(f"プログラムの本数が合いません（読む予定 {len(to_read)} 本・保存 {saved} 本）")
    except C.FocasError as e:
        problems.append(f"途中で止まりました: {e.message}")
        info["aborted"] = e.message
        if e.kind not in ("lost", "timeout", "not_connected"):
            info["aborted_kind"] = e.kind
        _finish(folder, info, files, unread, problems, False, warnings)
        raise
    if cancelled:
        problems.append("途中で中止しました")
    complete = not problems
    _finish(folder, info, files, unread, problems, complete, warnings)
    return BackupResult(folder, complete, problems, info, warnings)


def _finish(folder, info, files, unread, problems, complete, warnings=()):
    info["files"] = files
    info["warnings"] = list(warnings)
    info["unread"] = unread
    info["problems"] = problems
    info["complete"] = bool(complete)
    (folder / INFO_NAME).write_text(json.dumps(info, ensure_ascii=False, indent=2),
                                    encoding="utf-8")
    (folder / TABLE_NAME).write_text(table_text(info), encoding="utf-8")


def table_text(info):
    """人が読む一覧（控え表.txt）。"""
    c = info.get("cnc") or {}
    lines = [
        "機械から FOCAS で取った控え",
        f"取った日時: {info.get('taken_at')}",
        f"接続先: {info.get('host')}:{info.get('port')}",
        f"機種: {c.get('cnc_type')}i {c.get('mt_type')}  系列 {c.get('series')}  版 {c.get('version')}"
        f"  軸数 {c.get('axes')}",
        f"CNC ID: {info.get('cnc_id')}",
        f"号機: {info.get('unit') or '（決めていません）'}"
        f"  候補: {', '.join(info.get('unit_candidates') or []) or 'なし'}",
        f"目的: {info.get('purpose')}",
        f"プログラム: 一覧 {(info.get('programs') or {}).get('listed')} 本"
        f" / 保存 {(info.get('programs') or {}).get('saved')} 本",
        f"結果: {'完全' if info.get('complete') else '不完全'}",
        "",
    ]
    if info.get("problems"):
        lines.append("点検の指摘:")
        lines += [f"  ・{p}" for p in info["problems"]]
        lines.append("")
    if info.get("warnings"):
        lines.append("注意（控えは不完全とはしていません）:")
        lines += [f"  ・{p}" for p in info["warnings"]]
        lines.append("")
    if info.get("unread"):
        lines.append("読めなかったもの:")
        lines += [f"  ・{k}: {v}" for k, v in info["unread"].items()]
        lines.append("")
    lines.append("ファイル:")
    for k, v in (info.get("files") or {}).items():
        lines.append(f"  {k}  {v['size']:,} バイト  {v['sha256'][:12]}…")
    return "\n".join(lines) + "\n"


def load_info(folder):
    try:
        return json.loads((Path(folder) / INFO_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def latest_backup(root, cnc_id=None):
    """root の下の最新の控え（フォルダ, 情報）。cnc_id を渡すとその機械のものだけ。無ければ None。"""
    root = Path(root)
    if not root.is_dir():
        return None
    best = None
    for mdir in root.iterdir():
        if not mdir.is_dir():
            continue
        for b in mdir.iterdir():
            info = load_info(b) if b.is_dir() else None
            if not info or info.get("source") != SOURCE:
                continue
            if cnc_id and info.get("cnc_id") != cnc_id:
                continue
            key = (info.get("taken_at") or "", b.name)
            if best is None or key > best[0]:
                best = (key, b, info)
    return (best[1], best[2]) if best else None
