# -*- coding: utf-8 -*-
"""USB などで持ち運ぶ（ネットワークがずっと使えないとき。Qt なし）。

2026-12-13 ゆうさん「ネットワークずっとダメな場合はデータをusbに移動する可能性も考えて」。

1. 写す（このPC。つながっていなくてよい）: write_out(settings, app_dir, 写す先のフォルダ)
   写す先（USB など）に「ND287_持ち出し_<PC>_<時刻>」を作り、まだ送っていないものを全部写す。
     送り待ち\\   … 検査表（.BS/.KS/.RS/.RSK）・Web（outbox.py の件をそのまま）
     測定データ\\ 機械から取ったBASIC\\ BASIC\\ 機械バックアップ\\ … 共有へまだ送っていないファイル
     マスタ\\     … このPCで直してまだ送っていないマスタと、前に合わせたときの中身（マスタ\\.共有の元\\。行ごとに合わせるのに要る）
     持ち出し.json … 何を写したか
   **このPCからは消さない**。このPCがつながれば、ふだんどおり送る（同じものを2回送っても、同じ中身なら何も変わらない）。
2. 送る（共有につながる別のPC）: send_in(settings, app_dir, 持ち出しのフォルダ)
   送り待ちの件はそのPCの送り待ちに入れて送る。ファイルは共有に無ければ置き、同じなら何もしない、違えば共有のものを残して
   持ってきたものを共有の 控え\\持ち出し\\ に置く（上書きしない）。マスタは、ふだんと同じく行ごとに合わせて共有に当てる。
"""
import json
import shutil
import time
from pathlib import Path

from . import outbox as OB
from . import shared_sync as SS

PREFIX = "ND287_持ち出し_"
SUMMARY = "持ち出し.json"


class CarryError(Exception):
    pass


def _folders(settings, app_dir):
    """(持ち出しの中の名前, このPCの場所, 共有の中の名前, 状態の名前)"""
    app_dir = Path(app_dir)
    out = [("測定データ", SS.data_folder(settings, app_dir), SS.DATA_DIR, "data")]
    out += [(d, app_dir / d, d, f"basic:{d}") for d in (SS.BASIC_DIR, SS.MACHINE_BASIC_DIR)]
    out.append(("機械バックアップ", SS.backup_folder(settings, app_dir), SS.MACHINE_BACKUP_DIR, "backup"))
    return [x for x in out if x[1] is not None]


def what_to_carry(settings, app_dir):
    """まだ送っていないもの: {"送り待ち": [名前], "ファイル": [(持ち出しの中の名前, 相対の場所)], "マスタ": [名前]}"""
    app_dir = Path(app_dir)
    state = SS.load_state(app_dir)
    files = []
    for tag, local, _srv, key in _folders(settings, app_dir):
        known = state.get(key) or {}
        for rel, st in SS._walk(local).items():
            if (known.get(rel) or {}).get("l") != st:
                files.append((tag, rel))
    return {"送り待ち": OB.labels(app_dir), "ファイル": files, "マスタ": SS.pending_local(app_dir)}


def count(what):
    return len(what["送り待ち"]) + len(what["ファイル"]) + len(what["マスタ"])


def write_out(settings, app_dir, dest):
    """dest（USB など）に持ち出しのフォルダを作って写す。戻り値 (フォルダ, 何を写したか)。"""
    app_dir, dest = Path(app_dir), Path(dest)
    if not dest.is_dir():
        raise CarryError(f"写す先が見つかりません: {dest}")
    what = what_to_carry(settings, app_dir)
    if not count(what):
        raise CarryError("まだ送っていないものはありません（写すものがありません）")
    out = dest / f"{PREFIX}{OB.pc_name()}_{time.strftime('%Y%m%d_%H%M%S')}"
    tmp = out.with_name(out.name + "_写している途中")
    tmp.mkdir()
    for d, _m in OB.items(app_dir):
        shutil.copytree(d, tmp / OB.OUTBOX_DIR / d.name, ignore=shutil.ignore_patterns(OB.LOCK))
    locals_ = {tag: local for tag, local, _s, _k in _folders(settings, app_dir)}
    for tag, rel in what["ファイル"]:
        p = tmp / tag / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(locals_[tag] / rel, p)
    mdir = app_dir / SS.MASTER_DIR
    for n in what["マスタ"]:
        (tmp / "マスタ" / SS.BASE_DIR_NAME).mkdir(parents=True, exist_ok=True)
        shutil.copy2(mdir / n, tmp / "マスタ" / n)
        shutil.copy2(mdir / SS.BASE_DIR_NAME / n, tmp / "マスタ" / SS.BASE_DIR_NAME / n)
    summary = {"PC": OB.pc_name(), "写した時刻": time.strftime("%Y-%m-%d %H:%M:%S"),
               "送り待ち": what["送り待ち"], "ファイル": [f"{t}/{r}" for t, r in what["ファイル"]],
               "マスタ": what["マスタ"]}
    (tmp / SUMMARY).write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.rename(out)                       # 全部写し終わってから名前を付ける（途中で抜いたものを送らない）
    return out, what


def find_carried(folder):
    """フォルダの中（USB の一番上など）の持ち出しのフォルダ。そのフォルダ自身が持ち出しならそれだけ。"""
    folder = Path(folder)
    if (folder / SUMMARY).is_file():
        return [folder]
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if p.is_dir() and p.name.startswith(PREFIX)
                  and not p.name.endswith("_写している途中") and (p / SUMMARY).is_file())


def send_in(settings, app_dir, src):
    """持ち出しのフォルダ src の中身を、このPCから共有へ送る。戻り値 {"送った": n, "同じ": n, "残した": [..], "知らせ": [..]}。"""
    app_dir, src = Path(app_dir), Path(src)
    if not (src / SUMMARY).is_file():
        raise CarryError(f"持ち出しのフォルダではありません（{SUMMARY} がありません）: {src}")
    root = SS.root_of(settings)
    if not SS.enabled(settings) or not SS.reachable(root):
        raise CarryError("このPCも共有サーバーにつながっていません。つながるPCで送ってください。")
    res = {"送った": 0, "同じ": 0, "残した": [], "知らせ": []}
    # 1. 送り待ち（検査表・Web）: このPCの送り待ちに入れて送る
    ob = src / OB.OUTBOX_DIR
    if ob.is_dir():
        for d in sorted(ob.iterdir()):
            if not (d / OB.MANIFEST).is_file():
                continue
            mine = OB.folder(app_dir) / f"{d.name}_持ち込み"
            if not mine.exists():
                shutil.copytree(d, mine)
        sent, left, notes = OB.flush(app_dir, settings, shared_backup=root / SS.BACKUP_DIR / "検査表")
        res["送った"] += sent
        res["知らせ"] += notes
        if left:
            res["知らせ"].append(f"送り待ち {left} 件は、送り先（検査表のフォルダなど）が見えないので、このPCに預けました（つながったら自動で送ります）")
    # 2. ファイル（測定データ・BASIC・機械の控え）: 無ければ置く・同じなら何もしない・違えば上書きせず控えへ
    for tag, srv in (("測定データ", SS.DATA_DIR), (SS.BASIC_DIR, SS.BASIC_DIR),
                     (SS.MACHINE_BASIC_DIR, SS.MACHINE_BASIC_DIR), ("機械バックアップ", SS.MACHINE_BACKUP_DIR)):
        for rel in SS._walk(src / tag):
            s, d = src / tag / rel, root / srv / rel
            data = s.read_bytes()
            if not d.exists():
                SS._copy(s, d)
                res["送った"] += 1
            elif d.read_bytes() == data:
                res["同じ"] += 1
            else:
                kept = root / SS.BACKUP_DIR / "持ち出し" / srv / rel
                kept = kept.with_name(f"{kept.stem}_{time.strftime('%Y%m%d_%H%M%S')}_{src.name}{kept.suffix}")
                kept.parent.mkdir(parents=True, exist_ok=True)
                kept.write_bytes(data)
                res["残した"].append(str(kept))
                res["知らせ"].append(f"{srv}/{rel}: 共有にちがう中身があったので上書きせず、持ってきたものを {kept} に残しました")
    # 3. マスタ: 前に合わせたときの中身と比べて、変えた行・欄だけを共有に当てる（ふだんと同じ）
    md = src / "マスタ"
    names = [p.name for p in md.iterdir() if p.is_file()] if md.is_dir() else []
    if names:
        server = root / SS.MASTER_DIR
        lock = SS.Lock(server)
        if not lock.acquire():
            raise CarryError(f"ほかのPCが共有のマスタを書いています（{lock.holder()}）。少し待ってから、もう一度送ってください。")
        try:
            for n in names:
                L, B, S = (md / n).read_bytes(), SS._read(md / SS.BASE_DIR_NAME / n), SS._read(server / n)
                if S is None:
                    result, notes = L, []
                elif S == L or L == B:
                    res["同じ"] += 1
                    continue
                elif S == B:
                    result, notes = L, []
                else:
                    try:
                        result, notes = SS.merge(n, B, L, S)
                    except SS.MergeError as e:
                        kept = SS._backup_server(server / n, L, label="持ち出しで合わせられなかったもの")
                        res["残した"].append(str(kept))
                        res["知らせ"].append(f"{n}: ほかのPCでも直されていて合わせられませんでした（{e}）。共有のものはそのままで、"
                                           f"持ってきたものを {kept} に残しました")
                        continue
                if S is not None:
                    SS._backup_server(server / n, S)
                SS._write_atomic(server / n, result)
                res["送った"] += 1
                res["知らせ"] += [f"{n}: {x}" for x in notes]
        finally:
            lock.release()
    SS.log(app_dir, f"USB などで持ってきたもの {src.name} を共有へ送った: 送った {res['送った']} 件・同じ {res['同じ']} 件・"
                    f"残した {len(res['残した'])} 件")
    return res
