# -*- coding: utf-8 -*-
"""送り待ち（ネットワークが切れていても保存を失わない。Qt なし）。

2026-12-13 ゆうさん「ネットワークが切断された場合、データ保存ができなくなるので、その場合、ローカルに一時保存できるような状態。
そして、ネットワークが再開した時には自動であちらに送るような機能が欲しい」。

このPCの外へ直接書いていたもの（検査表 .BS/.KS/.RS/.RSK＝K: の検査表のフォルダ・Web）を、まずこのPCの
「送り待ち」フォルダに書き、そのあとで送る。つながっていなければ置いたままにして、動いているあいだ1分ごとに送り直す
（shared_ui.SharedPanel）。測定データ・マスタ・BASIC・機械の控えは、もとからこのPCに書いてから共有へ写している（shared_sync.py）。

1件＝送り待ち\\<時刻>_<PC>_<番号>\\ の中に、送るファイルと「中身.json」。中身.json を最後に書くので、
書きかけ（中身.json の無いフォルダ）は送らない。

同時に書かれても壊さない:
- 送り先へは、同じフォルダの一時の名前に書いてから置き換える（読む人が書きかけを見ない）。
- 同じ件を2つの糸・2つのアプリが同時に送らないよう、件ごとに「送っている.lock」を立てる（2分より古い札は取り直す）。
- 切れているあいだに、ほかのPCが同じ名前の検査表を置いていたら、上書きしない（相手のものを残す）。
  このPCのものは共有の「控え\\検査表」と、このPCの「送り待ち\\送り先にもうあったもの」に残して知らせる。
  人が「上書きする」を選んで保存したもの（overwrite）は上書きし、前のものを共有の「控え\\検査表」に残す。
"""
import json
import os
import shutil
import socket
import threading
import time
from pathlib import Path

OUTBOX_DIR = "送り待ち"
MANIFEST = "中身.json"
LOCK = "送っている.lock"
SENT = "送った"                       # 送り終えた印（中身.json を消せなくても、もう一度は送らない）
CONFLICT_DIR = "送り先にもうあったもの"
LOCK_STALE_SEC = 120
INCOMPLETE_SEC = 24 * 3600          # 中身.json の無いフォルダ（書きかけで落ちた）は1日たったら片づける
REACH_TIMEOUT = 3.0

_seq_lock = threading.Lock()
_seq = [0]


def pc_name():
    return (os.environ.get("COMPUTERNAME") or socket.gethostname() or "PC").strip()


def folder(app_dir):
    return Path(app_dir) / OUTBOX_DIR


def _reachable(root, timeout=REACH_TIMEOUT):
    """送り先の置き場所（例 K:\\…\\検査表\\データ）が見えるか。切れた網は長く待たされるので糸で待つ。"""
    if not str(root or "").strip():
        return False
    box = {}

    def probe():
        try:
            p = Path(root)
            # 置き場所がまだ無くても、ドライブ（K:\）・共有（\\サーバー\共有）が見えていれば作れる（前と同じく作る）
            box["ok"] = p.is_dir() or bool(p.anchor and Path(p.anchor).is_dir())
        except OSError:
            box["ok"] = False
    t = threading.Thread(target=probe, daemon=True)
    t.start()
    t.join(timeout)
    return bool(box.get("ok"))


def _new_item(app_dir):
    with _seq_lock:
        _seq[0] += 1
        n = _seq[0]
    name = f"{time.strftime('%Y%m%d_%H%M%S')}_{pc_name()}_{os.getpid()}_{n}"
    d = folder(app_dir) / name
    d.mkdir(parents=True, exist_ok=False)
    return d


def _write_json(p, data):
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def _read_json(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------------------
# 預ける
# ---------------------------------------------------------------------------

def put_file(app_dir, dest, writer, *, root, overwrite=False, label=""):
    """dest（送り先の絶対の場所）に置くファイルを、まず送り待ちに書く。writer(path) がファイルを書く。
    root＝送り先の置き場所の大もと（つながっているかを見る所。例 bs_save_root）。戻り値 item のフォルダ。"""
    d = _new_item(app_dir)
    name = Path(dest).name
    writer(d / name)
    _write_json(d / MANIFEST, {"kind": "file", "file": name, "dest": str(dest), "root": str(root),
                               "overwrite": bool(overwrite), "label": label or name,
                               "made": time.strftime("%Y-%m-%dT%H:%M:%S"), "pc": pc_name()})
    return d


def put_web(app_dir, doc_id, document, *, collection="", label=""):
    """Web（Firestore）へ送れなかった1件を預ける。"""
    d = _new_item(app_dir)
    _write_json(d / MANIFEST, {"kind": "web", "doc_id": doc_id, "collection": collection,
                               "document": document, "label": label or doc_id,
                               "made": time.strftime("%Y-%m-%dT%H:%M:%S"), "pc": pc_name()})
    return d


# ---------------------------------------------------------------------------
# 数える・見る
# ---------------------------------------------------------------------------

def items(app_dir):
    """送り待ちの件（古い順）。[(フォルダ, 中身)]。書きかけは入れない。"""
    out = []
    f = folder(app_dir)
    if not f.is_dir():
        return out
    for d in sorted(f.iterdir()):
        if not d.is_dir() or d.name == CONFLICT_DIR or (d / SENT).exists():
            continue
        m = _read_json(d / MANIFEST)
        if m is None:
            continue
        out.append((d, m))
    return out


def count(app_dir):
    return len(items(app_dir))


def labels(app_dir):
    return [m.get("label") or d.name for d, m in items(app_dir)]


def pending_dests(app_dir):
    """送り待ちにあるファイルの送り先（セーブで「同じ名前がもうある」と聞くため）。"""
    return {str(m.get("dest")) for _d, m in items(app_dir) if m.get("kind") == "file"}


# ---------------------------------------------------------------------------
# 送る
# ---------------------------------------------------------------------------

class _ItemLock:
    def __init__(self, d):
        self.p = Path(d) / LOCK
        self.ok = False

    def __enter__(self):
        for _ in range(2):
            try:
                fd = os.open(str(self.p), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, f"{pc_name()} {os.getpid()} {time.time()}".encode())
                os.close(fd)
                self.ok = True
                break
            except FileExistsError:
                try:
                    if time.time() - self.p.stat().st_mtime > LOCK_STALE_SEC:
                        self.p.unlink()
                        continue
                except OSError:
                    pass
                break
            except OSError:
                break
        return self

    def __exit__(self, *a):
        if self.ok:
            _remove(self.p)


def _remove(path):
    """消す。Windows では、ほかの糸が読んでいる一瞬は消せないので少し待ってやり直す。"""
    for _ in range(20):
        try:
            Path(path).unlink()
            return
        except FileNotFoundError:
            return
        except OSError:
            time.sleep(0.02)


def _replace_into(src, dest):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".{dest.name}.{pc_name()}.{os.getpid()}.tmp")
    shutil.copyfile(src, tmp)
    os.replace(tmp, dest)


def _keep(data, name, shared_backup, local_dir, label):
    """上書きしなかった・上書きされた側を残す（共有の控え と このPCの送り待ち\\送り先にもうあったもの）。"""
    stem, suf = os.path.splitext(name)
    fn = f"{stem}_{time.strftime('%Y%m%d_%H%M%S')}_{label}{suf}"
    kept = []
    for d in (shared_backup, local_dir):
        if not d:
            continue
        try:
            Path(d).mkdir(parents=True, exist_ok=True)
            (Path(d) / fn).write_bytes(data)
            kept.append(str(Path(d) / fn))
        except OSError:
            pass
    return kept


def _send_file(d, m, shared_backup, app_dir, notes):
    src = d / m["file"]
    dest = Path(m["dest"])
    mine = src.read_bytes()
    try:
        old = dest.read_bytes() if dest.exists() else None
    except OSError:
        old = None
    if old is not None and old != mine:
        if m.get("overwrite"):
            _keep(old, dest.name, shared_backup, None, "上書きする前")
        else:
            kept = _keep(mine, dest.name, shared_backup, folder(app_dir) / CONFLICT_DIR, pc_name())
            notes.append(f"{dest.name}: 切れているあいだに、ほかのPCが同じ名前のファイルを保存していました。上書きせず、"
                         f"このPCのものは {kept[0] if kept else '送り待ち'} に残しました")
            return True
    if old != mine:
        _replace_into(src, dest)
    return True


def _send_web(m, settings):
    from .firestore_sync import FirestoreSync
    s = settings or {}
    sync = FirestoreSync(api_key=str(s.get("webapp_api_key") or ""), project_id=str(s.get("webapp_project_id") or ""),
                         app_data_id=str(s.get("webapp_data_id") or ""),
                         collection=str(s.get("webapp_collection") or "rotaryMeasurements"))
    if not sync.configured():
        return False
    ok, _msg = sync.push_document(m["doc_id"], m["document"], collection=m.get("collection") or None)
    return ok


def send_one(d, m, *, app_dir, settings=None, shared_backup=None, notes=None, reach=None):
    """1件を送る。送れたら件のフォルダを消して True。つながっていない・ほかが送っているときは False（置いたまま）。"""
    notes = notes if notes is not None else []
    reach = reach if reach is not None else {}
    with _ItemLock(d) as lk:
        if not lk.ok or not (d / MANIFEST).exists() or (d / SENT).exists():
            return False
        try:
            if m.get("kind") == "file":
                root = m.get("root") or str(Path(m["dest"]).parent)
                if root not in reach:
                    reach[root] = _reachable(root)
                if not reach[root]:
                    return False
                done = _send_file(d, m, shared_backup, app_dir, notes)
            elif m.get("kind") == "web":
                done = _send_web(m, settings)
            else:
                done = False
        except OSError:
            return False
        if not done:
            return False
        try:                                           # 札を外す前に「送った」にする（ほかの糸がもう一度送らないように）
            (d / SENT).write_bytes(b"")
        except OSError:
            pass
        _remove(d / MANIFEST)
    shutil.rmtree(d, ignore_errors=True)
    return True


def flush(app_dir, settings=None, *, shared_backup=None):
    """送り待ちを全部送ってみる。戻り値 (送れた数, 残りの数, 知らせ)。書きかけの古いフォルダも片づける。"""
    sent, notes, reach = 0, [], {}
    f = folder(app_dir)
    if f.is_dir():
        now = time.time()
        for d in f.iterdir():
            if (d / SENT).exists():                    # 送り終えたのに消し残ったもの
                shutil.rmtree(d, ignore_errors=True)
            elif d.is_dir() and d.name != CONFLICT_DIR and not (d / MANIFEST).exists():
                try:
                    if now - d.stat().st_mtime > INCOMPLETE_SEC:
                        shutil.rmtree(d, ignore_errors=True)
                except OSError:
                    pass
    for d, m in items(app_dir):
        if send_one(d, m, app_dir=app_dir, settings=settings, shared_backup=shared_backup, notes=notes, reach=reach):
            sent += 1
    return sent, count(app_dir), notes


def save_file(app_dir, dest, writer, *, root, overwrite=False, shared_backup=None, label=""):
    """検査表などを保存する入口: 預けて、すぐ1回送ってみる。戻り値 (送れたか, 知らせ)。
    送れなければ送り待ちに残り、つながったときに flush で送られる。"""
    d = put_file(app_dir, dest, writer, root=root, overwrite=overwrite, label=label)
    m = _read_json(d / MANIFEST)
    notes = []
    ok = send_one(d, m, app_dir=app_dir, shared_backup=shared_backup, notes=notes)
    return ok, notes


def web_retry(message):
    """Web へ送れなかった理由が、網の切れ・相手の不調（HTTP 5xx）なら True（預けて送り直す）。
    設定の誤り（未設定・HTTP 4xx）は送り直しても通らないので預けない。"""
    m = str(message or "")
    if "未設定" in m:
        return False
    if "HTTP " in m:
        try:
            return int(m.split("HTTP ", 1)[1].split(":")[0].strip()) >= 500
        except ValueError:
            return False
    return m.startswith("送信失敗")
