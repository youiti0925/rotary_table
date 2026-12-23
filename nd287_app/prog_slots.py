# -*- coding: utf-8 -*-
"""機械のプログラムの枠（登録できる本数）が足りないとき、人が「はい」と言った分だけ消し、測り終わったら元へ戻す（Qt なし。2026-12-23）。

2026-12-23 ゆうさん「プログラム空いてなかったら、枠開くまで消してから、終わったら復活できる？」。
順番: 控えを取る → 消す候補を出す（足りない本数だけ選んでおく。決めるのは人）→ このPCに中身と「戻していない一覧」を書く
      → 1本ずつ、機械の中身が控えと1バイトも違わないと確かめて消す → 測る → 測定用のプログラムを消す → 1本ずつ戻して読み戻す。
消す前に一覧を書くので、途中でアプリや電源が落ちても、LAN が切れても、何を戻していないかが残る（号機＝CNC ID ごと）。
候補に出さない物: O8000 以上・測定に使う番号・いま選ばれている物・ほかのプログラムから呼ばれている物・中身を読めない物。
呼び先を調べ切れないとき（読めないプログラムがある・P が変数の呼び出しがある）は、このアプリが作った測定プログラムだけを候補にする。
消す・書く・読む・選ぶは、今ある focas_ops とヘルパーの命令を使う（運転中・動作中・非常停止中はヘルパーが断る）。
"""
import base64
import hashlib
import json
import os
import re
import time
from pathlib import Path

from . import focas_backup as B
from . import focas_client as C
from . import focas_ops as F
from . import sent_programs

FOLDER = "消して戻すプログラム"
NUMBER_LIMIT = 8000              # これ以上の番号（保護・メーカーの範囲）は候補に出さない
IDLE_WAIT = 180.0                # 戻す前に、機械が止まるのを待つ時間[秒]
_COMMENT = re.compile(r"\([^)]*\)")
_CALL = re.compile(r"(?:M98|M198|G65|G66(?:\.1)?)(?![\d.])")


class SlotError(Exception):
    """人に見せる文だけを持つ。"""


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _text(e):
    return str(getattr(e, "message", None) or e)


def _name(n):
    return f"O{int(n):04d}"


def names(items):
    return "・".join(_name(i["number"] if isinstance(i, dict) else i) for i in items)


# ------------------------------------------------------------------ 戻していない一覧（CNC ID ごと）
def _dir(settings, cnc_id):
    root = B.resolve_root({"focas_backup_dir": (settings or {}).get("focas_backup_dir", "")})
    return Path(root) / FOLDER / (re.sub(r'[\\/:*?"<>|\s]+', "_", str(cnc_id or "").strip()) or "不明")


def _write(path, data):
    """書いて、読み直して同じことを確かめる。違えば例外（そのときは機械から何も消さない）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    if path.read_bytes() != data:
        raise SlotError(f"このPCに書いた控えが読み戻せません: {path}")


def _save(settings, rec):
    path = _dir(settings, rec["cnc_id"]) / "一覧.json"
    _write(path, json.dumps(rec, ensure_ascii=False, indent=1).encode("utf-8"))


def load(settings, cnc_id):
    """その機械の一覧。無ければ None。壊れていて読めなければ SlotError。"""
    path = _dir(settings, cnc_id) / "一覧.json"
    if not path.is_file():
        return None
    try:
        rec = json.loads(path.read_text(encoding="utf-8"))
        assert rec["cnc_id"] == cnc_id and all(int(i["number"]) and i["sha256"] for i in rec["items"])
        return rec
    except Exception:
        raise SlotError(f"前に消したプログラムの一覧が読めません。中身の控えは残っています: {path.parent}")


def pending(settings):
    """まだ戻していない機械の一覧 [rec, …]。読めない物は {"broken": 文} で出す（黙って無かった事にしない）。"""
    root = _dir(settings, "x").parent
    out = []
    try:
        dirs = sorted(p for p in root.iterdir() if (p / "一覧.json").is_file())
    except OSError:
        return []
    for d in dirs:
        try:
            cnc = json.loads((d / "一覧.json").read_text(encoding="utf-8")).get("cnc_id")
            rec = load(settings, cnc)
            if rec and rec["items"]:
                out.append(rec)
        except Exception:
            out.append({"broken": f"前に消したプログラムの一覧が読めません。中身の控えは残っています: {d}", "items": []})
    return out


def _close_record(settings, rec):
    d = _dir(settings, rec["cnc_id"])
    os.replace(d / "一覧.json", d / f"戻し終わり_{time.strftime('%Y%m%d_%H%M%S')}.json")


# ------------------------------------------------------------------ 候補を選ぶ
def shortage(client, data, eob, folder):
    """data を入れるのに枠が何本足りないか。{"new": [番号], "left": 残り, "short": 足りない本数}。読めなければ例外。"""
    states = F.inspect_programs(client, data, eob, folder=folder)
    new = sorted(n for n, v in states.items() if v == "new")
    left = int(client.call("prog_info")["remaining"])
    return {"new": new, "left": left, "short": max(0, len(new) - left)}


def calls_of(text):
    """プログラムの中の呼び出し。戻り ({呼んでいる番号}, 番号を決められない呼び出しがあるか)。"""
    out, unknown = set(), False
    for line in _COMMENT.sub("", text).upper().replace("\r", "\n").split("\n"):
        line = line.replace(" ", "")
        if not _CALL.search(line):
            continue
        got = re.findall(r"P(\d+)(?![\d.])", line)
        if not got or re.search(r"P[^\d]", line):
            unknown = True
        for p in got:
            out.add(int(p))
            if len(p) > 4:                       # P0031234 の形（前が回数・後ろ4桁が番号）
                out.add(int(p[-4:]))
    return out, unknown


def candidates(backup_dir, info, folder, *, keep=(), main=None):
    """控え（機械の全部のプログラム）から、消してよい候補を出す（読むだけ）。
    戻り {"items": [{number,name,comment,size,sha256,file,app}], "notes": [文]}。先に、このアプリが作った古い測定プログラム。"""
    backup_dir = Path(backup_dir)
    listing = (info or {}).get("programs") or {}
    paths, ends = list(listing.get("paths") or []), listing.get("list_rcs") or []
    if not paths or not ends or (info or {}).get("aborted") or any(
            r.get("rc_sub") != B.SUBDIR_END_RC or r.get("rc_all") != B.ALLDIR_END_RC for r in ends):
        raise SlotError("機械のプログラムの一覧を最後まで読めていないので、何も消しません")
    if main is None:
        raise SlotError("いま選ばれているプログラムの番号を読めないので、何も消しません")
    progs, called, vague = {}, set(), []
    for path in paths:
        try:
            data = (backup_dir / B._safe_rel(path)).read_bytes()
        except OSError:
            vague.append(path.rsplit("/", 1)[-1])
            continue
        got, unknown = calls_of(data.decode("ascii", "replace"))
        own = re.fullmatch(r"[Oo]0*(\d+)", path.rsplit("/", 1)[-1])
        called |= got - ({int(own.group(1))} if own else set())
        if unknown:
            vague.append(path.rsplit("/", 1)[-1])
        if own and path == folder + path.rsplit("/", 1)[-1]:
            progs[int(own.group(1))] = (path, data)
    keep = {int(n) for n in keep} | {int(main)}
    items = []
    for n, (path, data) in progs.items():
        heads = re.findall(rb"(?:^|\n)\s*[Oo]0*(\d+)", data.replace(b"\r", b"\n"))
        if n >= NUMBER_LIMIT or n in keep or n in called or [int(h) for h in heads] != [n] or not data.startswith(b"%"):
            continue
        comment = F.head_comment(data)
        app = F.is_app_made(comment)
        if vague and not app:
            continue
        items.append({"number": n, "name": path.rsplit("/", 1)[-1], "comment": comment, "size": len(data), "sha256": _sha(data),
                      "file": str(backup_dir / B._safe_rel(path)), "app": app})
    items.sort(key=lambda i: (not i["app"], -i["number"]))
    notes = []
    if vague:
        notes.append("呼び出し先を調べ切れないプログラム（" + "・".join(sorted(set(vague))[:5]) + (" など" if len(set(vague)) > 5 else "")
                     + "）があるので、このアプリが作った測定プログラムだけを出しています")
    return {"items": items, "notes": notes}


# ------------------------------------------------------------------ 消す
def _same_machine(client, cnc_id):
    now = client.call("identify").get("cnc_id")
    if not cnc_id or now != cnc_id:
        raise SlotError("控えを取った機械と、いまつながっている機械が違います。何もしません")


def free(client, settings, items, *, cnc_id, folder, temp, approved, host="", port=None, unit="", say=lambda t: None):
    """人が「はい」と言った items を1本ずつ消す。戻り 消した番号の一覧。
    1本でもできなければ SlotError（それまでに消した物は一覧に残っているので、呼ぶ側が restore する）。
    temp: 測るために新しく入れる番号（戻す前に消してよい番号）。"""
    if approved is not True:
        raise SlotError("人の返事がないので、何も消しません")
    if not items:
        raise SlotError("消すプログラムが選ばれていません")
    _same_machine(client, cnc_id)
    rec = load(settings, cnc_id) or {"cnc_id": cnc_id, "folder": folder, "items": [], "temp": []}
    if rec["folder"] != folder:
        raise SlotError("前に消したプログラムを、まだ別の場所へ戻していません。先に戻してください")
    known = {i["number"] for i in rec["items"]}
    if known & {int(i["number"]) for i in items}:
        raise SlotError("前に消して、まだ戻していない番号です。先に戻してください")
    added = []
    for it in items:                                        # 中身を、控えとは別にもう1つこのPCへ残す（控えは後で片付けることがある）
        data = Path(it["file"]).read_bytes()
        if _sha(data) != it["sha256"] or int(it["number"]) >= NUMBER_LIMIT:
            raise SlotError(f"{_name(it['number'])} の控えが読み直すと違います。何も消しません")
        path = _dir(settings, cnc_id) / f"{_name(it['number'])}_{it['sha256'][:12]}.nc"
        _write(path, data)
        added.append({"number": int(it["number"]), "name": it["name"], "comment": it.get("comment", ""), "sha256": it["sha256"],
                      "file": str(path), "backup": it["file"], "state": "planned"})
    rec.update(host=host, port=port, unit=unit, main=F.main_program_number(client), when=time.strftime("%Y-%m-%d %H:%M"))
    rec["items"] += added
    rec["temp"] = sorted(set(rec["temp"]) | {int(n) for n in temp})
    _save(settings, rec)                                    # ここまで書けてから、初めて機械に触る
    gone = []
    for it in added:
        say(f"{_name(it['number'])} の中身が控えと同じか確かめて、消します")
        if F.main_program_number(client) in (None, it["number"]):
            raise SlotError(f"{_name(it['number'])} がいま選ばれているか、選ばれている番号を読めないので、消しません")
        try:
            client.call("prog_delete_same", {"folder": folder, "number": it["number"], "sha256": it["sha256"]})
            if F._find_existing(client, folder, it["number"]) is not None:
                raise SlotError(f"{_name(it['number'])} を消したはずですが、まだ機械にあります")
        except (C.FocasError, F.WriteRefused) as e:
            raise SlotError(f"{_name(it['number'])} を消せませんでした: {_text(e)}")
        it["state"] = "deleted"
        _save(settings, rec)
        gone.append(it["number"])
        say(f"{_name(it['number'])} を消しました（中身はこのPCに残してあります）")
    return gone


# ------------------------------------------------------------------ 戻す
def _wait_idle(client, wait, sleep, clock, say):
    t0, told = clock(), False
    while True:
        v = client.call("status")["values"]
        if v["run"] == 0 and v["motion"] == 0 and v["emergency"] == 0:
            return
        if clock() - t0 >= wait:
            raise SlotError("機械が止まっていない（運転中・動作中・非常停止中）ので、まだ戻していません")
        if not told:
            told = True
            say("機械が止まるのを待って、消したプログラムを戻します")
        sleep(1.0)


def _content(it):
    for p in (it.get("file"), it.get("backup")):
        try:
            data = Path(p).read_bytes()
        except (OSError, TypeError):
            continue
        if _sha(data) == it["sha256"]:
            return data
    return None


def restore(client, settings, cnc_id, *, say=lambda t: None, wait=IDLE_WAIT, sleep=time.sleep, clock=time.monotonic):
    """測定用に入れたプログラムを消し、消したプログラムを1本ずつ戻して読み戻す。
    戻り {"ok", "restored": [番号], "left": [番号], "lines": [文]}。戻せなかった物は一覧に残る（もう一度呼べば続きから）。
    つながりが切れたら、そこまでを一覧に残して ok=False で返る（例外にしない）。"""
    out = {"ok": True, "restored": [], "left": [], "lines": []}

    def tell(text):
        out["lines"].append(text)
        say(text)

    rec = load(settings, cnc_id)
    if not rec:
        return out
    folder = rec["folder"]
    try:
        _same_machine(client, cnc_id)
        _wait_idle(client, wait, sleep, clock, say)
        keep = {i["number"] for i in rec["items"]}
        for n in [n for n in rec["temp"] if n not in keep]:
            text = _drop_temp(client, settings, cnc_id, folder, n, rec.get("main"))
            if text:
                tell(text)
            else:
                rec["temp"].remove(n)
                _save(settings, rec)
        for it in list(rec["items"]):
            ok, text = _put_back(client, folder, it, lambda: _save(settings, rec))
            tell(text)
            if ok:
                rec["items"].remove(it)
                out["restored"].append(it["number"])
                _save(settings, rec)
    except (C.FocasError, F.WriteRefused, SlotError, OSError) as e:
        tell("★戻す途中で止まりました: " + _text(e))
    out["left"] = [i["number"] for i in rec["items"]]
    out["ok"] = not out["left"]
    if out["ok"]:
        _close_record(settings, rec)
        if out["restored"]:
            tell("消したプログラムを全部戻しました（読み戻して、中身が同じことを確かめました）")
    else:
        tell(f"★まだ戻していません: {names(out['left'])}。中身はこのPCに残してあります。「消したプログラムを戻す」を押すと、続きから戻します")
    return out


def _drop_temp(client, settings, cnc_id, folder, number, prefer):
    """測るために入れた番号を消す。消せたら ""、消さなかったら理由。アプリが作った物と確かめられないものは消さない。"""
    ex = F._find_existing(client, folder, number)
    if ex is not None:
        head = F.head_comment(C.FocasClient.decode_data(client.call("prog_read", {"path": folder + ex["name"]})))
        if not F.is_app_made(head):
            return f"{_name(number)} は、このアプリの測定プログラムと確かめられないので消しません"
        r = F.run_leftover_delete(client, [{"number": number, "comment": head}], approved=True, folder=folder, cnc_id=cnc_id,
                                  prefer_select=prefer)[0]
        if not r["ok"]:
            return f"{_name(number)}: {r['text']}"
    sent_programs.forget(settings, cnc_id, folder, [number])
    return ""


def _part_of(now, data):
    """機械にある物が、戻す途中で切れた書きかけか（控えの頭と同じで、短い）。"""
    a, b = (re.sub(rb"[ \r\n\0]", b"", x).strip(b"%") for x in (now, data))
    return len(a) < len(b) and b.startswith(a)


def _put_back(client, folder, it, save):
    """1本戻す。戻り (機械の中が控えと同じになったか, 文)。同じ番号に違う中身があれば、上書きしない。"""
    n, name = it["number"], _name(it["number"])
    ex, again = F._find_existing(client, folder, n), False
    if ex is not None:
        now = C.FocasClient.decode_data(client.call("prog_read", {"path": folder + ex["name"]}))
        if _sha(now) == it["sha256"]:
            return True, f"{name} は機械にあります（控えと同じ中身です）"
        data = _content(it)
        if data is not None and F.compare_readback(data, now)[0] != "differs":
            return True, f"{name} は機械にあります（控えと同じ中身です）"
        again = data is not None and it.get("state") == "writing" and _part_of(now, data)      # 前に戻す途中で切れた書きかけ
        if not again:
            return False, f"★{name} は、機械に違う中身の物があります。上書きしていません"
    data = _content(it)
    if data is None:
        return False, f"★{name} は、このPCの控えが読めないので戻せません: {it.get('file')}"
    wire = data.rstrip(b"\0")[1:]                          # 機械から読んだ形は「% ＋ 送る形」（focas_ops.split_programs）
    it["state"] = "writing"
    save()
    try:
        client.call("prog_write", {"folder": folder, "number": n, "overwrite": again,
                                   "data": base64.b64encode(wire).decode("ascii"), "sha256": _sha(wire)})
    except C.FocasError as e:
        if e.kind in ("lost", "timeout", "not_connected"):
            raise
        return False, f"★{name} を戻せませんでした: {_text(e)}"
    ex = F._find_existing(client, folder, n)
    if ex is None:
        return False, f"★{name} を戻しましたが、機械の一覧にありません"
    kind, text = F.compare_readback(data.rstrip(b"\0"), C.FocasClient.decode_data(client.call("prog_read", {"path": folder + ex["name"]})).rstrip(b"\0"))
    if kind == "differs":
        return False, f"★{name} を戻しましたが、読み戻しが控えと{text}"
    return True, f"{name} を戻しました（読み戻し: {text}）"
