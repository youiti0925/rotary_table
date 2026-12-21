# -*- coding: utf-8 -*-
"""アプリが機械へ送った測定プログラムの記録と、測定のあとの片付け（Qt なし。2026-12-18）。

記録は控えの置き場所の「送ったプログラム.json」。消し方は今までの片付けと同じ
（focas_ops.app_leftovers で控えの中から探し、focas_ops.run_leftover_delete で消す。ここでは新しい消し方を作らない）。
消すのは記録にある番号だけ。控えが取れないとき・送った機械（CNC ID）と違うときは、何もしない。
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from . import focas_backup, focas_client, focas_ops

FILE = "送ったプログラム.json"


class CleanupError(Exception):
    """何も消さずにやめる理由（画面にそのまま出す）。"""


def path(settings):
    return focas_backup.resolve_root({"focas_backup_dir": settings.get("focas_backup_dir", "")}) / FILE


def load(settings):
    """記録の一覧。無い・壊れているときは []（壊れた記録からは何も消さない）。"""
    try:
        data = json.loads(path(settings).read_text(encoding="utf-8"))
        return [r for r in data["programs"] if int(r["number"]) > 0 and r["cnc_id"] and r["folder"]]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def _save(settings, rows):
    p = path(settings)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps({"programs": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def record(settings, result, *, cnc_id, folder, unit="", machine="", host="", port=None):
    """送りの結果（run_program_send / run_programs_send）のうち、書けて読み戻しも合った番号を残す。
    記録できなくても、送りの結果は変えない。戻り値は残した番号。"""
    try:
        numbers = [int(it["number"]) for it in (result or {}).get("items") or []
                   if it.get("written") and it.get("match") is not False]
        if not numbers or not cnc_id or not folder:
            return []
        rows = [r for r in load(settings)
                if not (r["cnc_id"] == cnc_id and r["folder"] == folder and int(r["number"]) in numbers)]
        at = time.strftime("%Y-%m-%d %H:%M:%S")
        rows += [{"number": n, "cnc_id": cnc_id, "folder": folder, "unit": str(unit or ""), "machine": str(machine or ""),
                  "host": str(host or ""), "port": port, "at": at} for n in numbers]
        _save(settings, rows)
        return numbers
    except (OSError, ValueError, KeyError, TypeError):
        return []


def is_ours(settings, cnc_id, folder, number):
    """この機械（CNC ID・置き場所）へ、このアプリが前に送って記録した番号か。"""
    return any(r["cnc_id"] == cnc_id and r["folder"] == folder and int(r["number"]) == int(number) for r in load(settings))


def forget(settings, cnc_id, folder, numbers):
    numbers = {int(n) for n in numbers}
    if not numbers:
        return
    _save(settings, [r for r in load(settings)
                     if not (r["cnc_id"] == cnc_id and r["folder"] == folder and int(r["number"]) in numbers)])


def pending(settings):
    """いちばん新しく送った機械（と場所）の記録。無ければ []。"""
    rows = load(settings)
    if not rows:
        return []
    last = rows[-1]
    return [r for r in rows if r["cnc_id"] == last["cnc_id"] and r["folder"] == last["folder"]]


def other_machines(settings):
    """いちばん新しく送った機械のほかに、送ったプログラムが残っている機械の記録（制御装置が2つのとき、前の号機の分）。
    戻り値は [{"cnc_id","folder","unit","numbers"}]。無ければ []。"""
    rows = load(settings)
    if not rows:
        return []
    last = rows[-1]
    groups = {}
    for r in rows:
        if r["cnc_id"] == last["cnc_id"] and r["folder"] == last["folder"]:
            continue
        g = groups.setdefault((r["cnc_id"], r["folder"]), {"cnc_id": r["cnc_id"], "folder": r["folder"],
                                                            "unit": r.get("unit") or "", "numbers": []})
        g["numbers"].append(int(r["number"]))
    return list(groups.values())


def _connect(settings, factory, host, port):
    client = (factory or focas_client.make_client)(settings)
    start = getattr(client, "start", None)
    if start:
        start()
    client.call("connect", {"host": host, "port": port, "timeout": focas_client.connect_timeout(settings),
                            "families": dict(settings.get("focas_families") or {})})
    return client


def _close(client):
    try:
        if client is not None:
            client.close()
    except Exception:
        pass


def prepare(settings, rows, *, factory=None):
    """つなぐ → 機械の確かめ → 控え → 記録にあって、まだ機械にあるアプリ製の番号を出す（読むだけ）。
    rows は pending() の戻り値。戻り値 {"cnc_id","folder","host","port","items"}。"""
    if not rows:
        raise CleanupError("送ったプログラムの記録がありません")
    last = rows[-1]
    host = last.get("host") or settings.get("focas_host")
    port = int(last.get("port") or settings.get("focas_port", 8193) or 8193)
    cnc_id, folder = last["cnc_id"], last["folder"]
    client = None
    try:
        client = _connect(settings, factory, host, port)
        if client.call("identify").get("cnc_id") != cnc_id:
            raise CleanupError("プログラムを送った機械と、いまつながっている機械が違います（何も消しません）")
        numbers = sorted({int(r["number"]) for r in rows})
        root = focas_backup.resolve_root({"focas_backup_dir": settings.get("focas_backup_dir", "")})
        res = focas_backup.take_backup(client, root, settings, purpose="プログラム削除前", unit=last.get("unit") or "",
                                       host=host, port=port, only_programs=set(numbers), dumps=("param",))
        if not res.complete:
            raise CleanupError("控えが取れないので、何も消しません: " + "／".join(res.problems[:3]))
        items = [it for it in focas_ops.app_leftovers(res.folder, folder=folder) if it["number"] in numbers]
    finally:
        _close(client)
    # 控えは揃っているのに出てこない番号: もう無い（か、アプリ製でないものに替わった）。記録から外す
    forget(settings, cnc_id, folder, set(numbers) - {it["number"] for it in items})
    return {"cnc_id": cnc_id, "folder": folder, "host": host, "port": port, "items": items}


def delete(settings, ready, chosen, *, factory=None):
    """人が確認ボタンを押した後だけ呼ぶ。消えた番号は記録から外す。"""
    client = None
    try:
        client = _connect(settings, factory, ready["host"], ready["port"])
        results = focas_ops.run_leftover_delete(client, chosen, approved=True, folder=ready["folder"],
                                                cnc_id=ready["cnc_id"])
    finally:
        _close(client)
    forget(settings, ready["cnc_id"], ready["folder"], [r["number"] for r in results if r["ok"]])
    return results
