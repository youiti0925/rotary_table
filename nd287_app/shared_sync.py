# -*- coding: utf-8 -*-
"""共有サーバーとのやり取り（2026-12-08 利用者の決定。Qt なし）。

共有サーバーの場所（設定 shared_root。既定は下の DEFAULT_ROOT）:
    配布\\ND287分割測定\\   … 配布セット（各PCはここの「インストール.bat」で入れる）。版.txt に作った日時
    マスタ\\               … みんなで使うマスタ（制御装置マスタ・測定条件_種類別.xlsx など）。ここが正
    マスタ\\控え\\          … 共有のマスタを書き換える前の控え（ファイルごとに新しい 30 個）
    測定データ\\            … みんなの測定データ（アプリの「測定データ」と同じ並び）
    控え\\測定データ\\       … 測定データを上書きする前の控え

決めたこと:
- 読むデータ（マスタ）は共有サーバーが正。起動時と、動いているあいだ1分ごとに、新しくなったものだけこのPCへ写す。
  つながらないときは、前に写したもので動く（画面の下に赤い字で「つながっていません（◯月◯日時点のデータ）」）。
- このPCで直したマスタ（登録など）は、まずこのPCに保存し、つながったときに共有サーバーへ送る（切れていても失わない）。
  送るときは共有サーバーに「書き込み中」の札（書き込み中.lock）を立て、ほかのPCと同時に書かない。
  前に写したもの（マスタ\\.共有の元\\）と比べて、このPCで変えた行だけを、共有サーバーの今のファイルに当てる
  （ほかのPCが足した行は消えない）。同じ行を両方で直したときは、このPCの値にする（共有の前のものは控えに残る）。
- 測定データは、このPCに保存したあと共有サーバーへ写す。ほかのPCの測定データはこのPCへ写す（どちらも消さない）。
- 練習モードでは、共有サーバーに一切触らない。
"""

import csv
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path

DEFAULT_ROOT = r"\\svn03\文書共有\工機部内\作業\生産\4344清水\分割測定管理"
DIST_DIR = "配布"
BUNDLE_NAME = "ND287分割測定"
MASTER_DIR = "マスタ"
DATA_DIR = "測定データ"
BASIC_DIR = "BASIC"                 # 号機ごとの基本パラメータ（F10BASIC.dat など）
MACHINE_BASIC_DIR = "機械から取ったBASIC"
PHOTO_DIR = "はじめて写真"             # はじめてモードの手順の写真（足すだけ。同じ名前で上書きしない）
HISTORY_DIR = "パラメータ履歴"          # 測定保存時のパラメータ（足すだけ）
MACHINE_BACKUP_DIR = "機械バックアップ"   # 機械から取った控え（初めての制御装置の登録・書き込む前）
BACKUP_DIR = "控え"
VERSION_FILE = "版.txt"
VERSION_ASCII = "version.txt"      # インストール.bat が読む（英数字だけ）
LOCK_NAME = "書き込み中.lock"
BASE_DIR_NAME = ".共有の元"          # このPCのマスタの中: 前に共有サーバーと合わせたときの中身
STATE_NAME = "共有サーバーの状態.json"
LOG_NAME = "共有サーバーとのやり取り.txt"
SERVER_BACKUP_KEEP = 30
LOCK_STALE_SEC = 120                 # これより古い札は、止まったPCの残りとみなして取り直す
STABLE_SEC = 3                       # 書いている途中のファイルを送らない（最後に書いてからこの秒数待つ）
REACH_TIMEOUT = 3.0          # つながらない起動で待つ上限（outbox と同じ。以前は5秒）


# ---------------------------------------------------------------------------
# 場所
# ---------------------------------------------------------------------------

def pc_name():
    return os.environ.get("COMPUTERNAME") or socket.gethostname() or "PC"


def enabled(settings):
    """共有サーバーを使うか（練習モードでは使わない）。"""
    from . import practice
    if practice.active():
        return False
    return bool((settings or {}).get("shared_enabled", True)) and bool(str((settings or {}).get("shared_root") or "").strip())


def root_of(settings):
    return Path(str((settings or {}).get("shared_root") or DEFAULT_ROOT))


def reachable(root, timeout=REACH_TIMEOUT):
    """共有サーバーが読めるか。つながらないと Windows は 20 秒以上待つことがあるので、別の糸で待ち、timeout で諦める。"""
    out = {}

    def probe():
        try:
            out["ok"] = Path(root).is_dir()
        except OSError:
            out["ok"] = False
    t = threading.Thread(target=probe, daemon=True)
    t.start()
    t.join(timeout)
    return bool(out.get("ok"))


def is_dir_fast(path, timeout=2.0):
    """is_dir の、待たされない版。切れた共有（\\\\サーバー や K:）を触ると Windows は20秒以上待つことがあるので、別の糸で待ち、timeout で「無い」とみなす。"""
    out = {}

    def probe():
        try:
            out["ok"] = Path(path).is_dir()
        except OSError:
            out["ok"] = False
    t = threading.Thread(target=probe, daemon=True)
    t.start()
    t.join(timeout)
    return bool(out.get("ok"))


def _stat(p):
    try:
        st = os.stat(p)
        return [st.st_size, st.st_mtime_ns]
    except OSError:
        return None


def _read(p):
    try:
        return Path(p).read_bytes()
    except FileNotFoundError:
        return None


def _write_atomic(p, data, tag=""):
    """別名に書いてから置き換える（書きかけを読ませない）。"""
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{tag or pc_name()}.tmp")
    tmp.write_bytes(data)
    try:
        os.replace(tmp, p)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _stamp(now=None):
    return time.strftime("%Y%m%d_%H%M%S", time.localtime(now or time.time()))


def _backup_server(path, data, keep=SERVER_BACKUP_KEEP, label=""):
    """共有サーバーのファイルを書き換える前に、同じ所の 控え\\ に残す（ファイルごとに新しい keep 個）。"""
    path = Path(path)
    d = path.parent / BACKUP_DIR
    d.mkdir(parents=True, exist_ok=True)
    name = f"{path.stem}_{_stamp()}_{pc_name()}{('_' + label) if label else ''}{path.suffix}"
    dst = d / name
    n = 1
    while dst.exists():
        n += 1
        dst = d / f"{path.stem}_{_stamp()}_{pc_name()}_{n}{path.suffix}"
    dst.write_bytes(data)
    olds = sorted(d.glob(f"{path.stem}_2*{path.suffix}"), key=lambda x: x.name)
    for old in olds[:-keep]:
        try:
            old.unlink()
        except OSError:
            pass
    return dst


def is_master_file(name):
    """共有するマスタのファイルか（控え・書きかけ・Excel の一時ファイルは除く）。"""
    n = str(name)
    low = n.lower()
    if n.startswith((".", "~$")) or ".bak" in low or low.endswith((".tmp", ".lock")):
        return False
    return True


def _list_files(folder):
    try:
        return {p.name for p in Path(folder).iterdir() if p.is_file() and is_master_file(p.name)}
    except OSError:
        return set()


# ---------------------------------------------------------------------------
# 状態（前に共有サーバーと合わせた時刻・共有のファイルの大きさと日時）
# ---------------------------------------------------------------------------

def load_state(app_dir):
    try:
        return json.loads((Path(app_dir) / STATE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(app_dir, state):
    try:
        _write_atomic(Path(app_dir) / STATE_NAME, (json.dumps(state, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    except OSError:
        pass


def log(app_dir, text):
    try:
        d = Path(app_dir) / "記録"
        d.mkdir(parents=True, exist_ok=True)
        with open(d / LOG_NAME, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------------------
# 書き込み中の札（共有サーバーのマスタに、同時に2台が書かない）
# ---------------------------------------------------------------------------

class Lock:
    def __init__(self, folder, stale=LOCK_STALE_SEC):
        self.path = Path(folder) / LOCK_NAME
        self.stale = stale
        self.held = False

    def acquire(self):
        for _ in range(2):
            try:
                fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(f"{pc_name()} {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
                self.held = True
                return True
            except FileExistsError:
                st = _stat(self.path)
                if st and time.time() - st[1] / 1e9 > self.stale:
                    try:
                        self.path.unlink()            # 止まったPCが残した札
                    except OSError:
                        return False
                    continue
                return False
            except OSError:
                return False
        return False

    def release(self):
        if self.held:
            try:
                self.path.unlink()
            except OSError:
                pass
            self.held = False

    def holder(self):
        try:
            return self.path.read_text(encoding="utf-8").strip()
        except OSError:
            return ""


# ---------------------------------------------------------------------------
# 行ごとに合わせる（前に合わせたもの B・このPC L・共有の今 S）
# ---------------------------------------------------------------------------

class MergeError(Exception):
    pass


def _decode(data):
    for enc in ("utf-8-sig", "cp932"):
        try:
            text = data.decode(enc)
            if enc == "utf-8-sig":
                enc = "utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8"
            return text, enc
        except UnicodeDecodeError:
            continue
    raise MergeError("文字コードが合わないので読めません")


def _pick_key(tables, width):
    """行を見分ける列の数（先頭から k 列）。3つの表のどれでも重ならない一番少ない k。無ければ None（行全体で見分ける）。"""
    for k in range(1, min(3, width) + 1):
        ok = True
        for rows in tables:
            keys = [tuple(r[:k]) for r in rows]
            if any(not any(x.strip() for x in key) for key in keys) or len(set(keys)) != len(keys):
                ok = False
                break
        if ok:
            return k
    return None


def _merge_rows(B, L, S, width, cell=lambda r, i: r[i] if i < len(r) else ""):
    """行の並び B・L・S（どれも文字の list の list）を合わせる。戻り値 (行の並び, 気になる所の文の並び)。
    このPCで足した行・直した欄・消した行を、S に当てる。"""
    notes = []
    k = _pick_key((B, L, S), width)
    if k is None:                                   # 行全体で見分ける（記録のように、足すだけの表）
        added = Counter(map(tuple, L)) - Counter(map(tuple, B))
        removed = Counter(map(tuple, B)) - Counter(map(tuple, L))
        out = []
        for r in S:
            t = tuple(r)
            if removed.get(t):
                removed[t] -= 1
                continue
            out.append(list(r))
        have = Counter(map(tuple, out))
        for r in L:                                 # このPCの順のまま足す（共有にもう同じ行があれば足さない）
            t = tuple(r)
            if added.get(t):
                added[t] -= 1
                if have.get(t):
                    have[t] -= 1
                    continue
                out.append(list(r))
        return out, notes
    key = lambda r: tuple(r[:k])
    bmap = {key(r): r for r in B}
    lmap = {key(r): r for r in L}
    smap = {key(r): r for r in S}
    out = []
    for r in S:
        kk = key(r)
        if kk in bmap and kk not in lmap:           # このPCで消した行
            if list(r) == list(bmap[kk]):
                continue
            notes.append(f"{' '.join(kk)}: このPCでは消しましたが、ほかのPCで直されていたので残しました")
            out.append(list(r))
            continue
        if kk in lmap and lmap[kk] != bmap.get(kk):  # このPCで直した・足した行 → 変えた欄だけ当てる
            lrow, brow = lmap[kk], bmap.get(kk)
            new = list(r) + [""] * max(0, width - len(r))
            for i in range(width):
                lv = cell(lrow, i)
                if brow is None or lv != cell(brow, i):
                    if cell(r, i) != (cell(brow, i) if brow is not None else cell(r, i)) and cell(r, i) != lv:
                        notes.append(f"{' '.join(kk)}: 同じ欄をほかのPCでも直していました（このPCの値にしました）")
                    new[i] = lv
            out.append(new)
            continue
        out.append(list(r))
    for r in L:                                     # このPCで足した行で、共有にまだ無いもの
        kk = key(r)
        if kk not in smap and lmap[kk] != bmap.get(kk):
            out.append(list(r))
    return out, notes


def merge_csv(b, l, s, head=1):
    """CSV を行ごとに合わせる。戻り値 (bytes, notes)。見出しが違うときは MergeError。"""
    tb, _ = _decode(b)
    tl, _ = _decode(l)
    ts, enc = _decode(s)
    rb, rl, rs = (list(csv.reader(io.StringIO(t))) for t in (tb, tl, ts))
    if rb[:head] != rl[:head] or rs[:head] != rl[:head]:
        raise MergeError("見出しの行が違います")
    width = max([len(r) for r in rb + rl + rs] or [1])
    body, notes = _merge_rows([r for r in rb[head:] if r], [r for r in rl[head:] if r], [r for r in rs[head:] if r], width)
    crlf = b"\r\n" in s or b"\r\n" in l or not s
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n" if crlf else "\n")
    for r in rs[:head] + body:
        w.writerow(r)
    return buf.getvalue().encode(enc), notes


def _xlsx_rows(data):
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(data))
    out = {}
    for ws in wb.worksheets:
        rows = [["" if v is None else str(v) for v in r] for r in ws.iter_rows(values_only=True)]
        out[ws.title] = rows
    return out


def merge_xlsx(b, l, s):
    """Excel（.xlsx）を、シートごと・行ごとに合わせる。書くのは共有の今のファイル（色・幅・入力の決まりは残る）。"""
    import openpyxl
    B, L = _xlsx_rows(b), _xlsx_rows(l)
    wb = openpyxl.load_workbook(io.BytesIO(s))
    notes = []
    for title, lrows in L.items():
        brows = B.get(title, [])
        if lrows == brows:
            continue
        if title not in wb.sheetnames:
            ws = wb.create_sheet(title)
            for r in lrows:
                ws.append([_cellval(v) for v in r])
            continue
        ws = wb[title]
        srows = [["" if v is None else str(v) for v in r] for r in ws.iter_rows(values_only=True)]
        lhead = lrows[0] if lrows else []
        shead = srows[0] if srows else []
        bhead = brows[0] if brows else []
        # 見出しを名前で合わせる（このPCで足した列は、共有の右に足す）
        for h in lhead:
            if h and h not in shead:
                ws.cell(1, len(shead) + 1).value = h
                shead = shead + [h]
        cols = [h for h in shead]

        def by_name(rows, head):
            idx = {h: i for i, h in enumerate(head) if h}
            return [[(r[idx[h]] if h in idx and idx[h] < len(r) else "") for h in cols] for r in rows[1:]]
        width = len(cols)
        Bn, Ln = by_name(brows, bhead) if brows else [], by_name(lrows, lhead)
        Sn = by_name(srows, shead)
        strip = lambda rows: [r for r in rows if any(x.strip() for x in r)]
        merged, nt = _merge_rows(strip(Bn), strip(Ln), strip(Sn), width)
        notes += [f"{title}: {x}" for x in nt]
        # 共有のシートの2行目から下を、合わせた行で書き直す（同じ行は値を変えないので、書式はそのまま）
        old = Sn
        n_old = len(old)
        for i, r in enumerate(merged):
            row = i + 2
            if i < n_old and old[i] == r:
                continue
            for j, v in enumerate(r):
                c = ws.cell(row, j + 1)
                nv = _cellval(v)
                if ("" if c.value is None else str(c.value)) != v:
                    c.value = nv
        if len(merged) < n_old:
            ws.delete_rows(len(merged) + 2, n_old - len(merged))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), notes


def _cellval(v):
    """文字に戻した値を、元の形（数・式・字）へ戻す。"""
    if v == "":
        return None
    if v.startswith("="):
        return v
    try:
        if v.strip() == v and v.lower() not in ("nan", "inf", "-inf", "infinity"):
            f = float(v)
            return int(f) if f.is_integer() and "." not in v and "e" not in v.lower() else f
    except ValueError:
        pass
    return v


def merge(name, b, l, s):
    low = str(name).lower()
    if low.endswith(".csv"):
        return merge_csv(b, l, s, head=2 if name == "測定条件.csv" else 1)
    if low.endswith(".xlsx"):
        return merge_xlsx(b, l, s)
    raise MergeError("行ごとに合わせられない種類のファイルです")


# ---------------------------------------------------------------------------
# マスタ
# ---------------------------------------------------------------------------

class Report:
    def __init__(self):
        self.connected = False
        self.downloaded = []      # 共有から写したマスタの名前
        self.uploaded = []        # 共有へ送ったマスタの名前
        self.pending = []         # (名前, 理由) まだ送れていないもの
        self.notes = []           # 知らせたいこと（合わせ方・重なり）
        self.data_up = 0
        self.data_down = 0
        self.photo_up = 0
        self.photo_down = 0
        self.basic_up = 0
        self.basic_down = 0
        self.backup_up = 0
        self.backup_down = 0
        self.last_ok = ""         # 最後に共有サーバーと合わせた時刻（ISO）
        self.error = ""
        self.cut_short = False    # 起動時の時間の枠で切り上げた（残りは窓が出てから、動いているあいだの合わせで写す）

    def as_dict(self):
        return dict(self.__dict__)


def _stable(p, now=None):
    st = _stat(p)
    return st is not None and (now or time.time()) - st[1] / 1e9 >= STABLE_SEC


def sync_masters(local, server, state, rep, *, app_dir=None):
    """マスタを合わせる。local・server はマスタのフォルダ。state["masters"] を更新する。"""
    local, server = Path(local), Path(server)
    base = local / BASE_DIR_NAME
    base.mkdir(parents=True, exist_ok=True)
    server.mkdir(parents=True, exist_ok=True)
    known = state.setdefault("masters", {})
    names = sorted(_list_files(local) | _list_files(server))
    changed = {}
    for n in names:
        L, B = _read(local / n), _read(base / n)
        changed[n] = L is not None and B is not None and L != B or (L is not None and B is None and not (server / n).exists())
    lock = Lock(server)
    try:
        if any(changed.values()) and not lock.acquire():
            who = lock.holder()
            for n, c in changed.items():
                if c:
                    rep.pending.append((n, f"ほかのPC（{who}）が書き込み中"))
        for n in names:
            try:
                _sync_one(n, local, server, base, known, changed[n] and lock.held, rep, app_dir)
            except PermissionError:
                rep.pending.append((n, "ファイルが開かれています（Excel などを閉じると、次に送ります）"))
            except OSError as e:
                rep.pending.append((n, f"読み書きできません（{e.__class__.__name__}）"))
    finally:
        lock.release()


def _sync_one(n, local, server, base, known, may_upload, rep, app_dir):
    lp, sp, bp = local / n, server / n, base / n
    L, B = _read(lp), _read(bp)
    sst = _stat(sp)
    if sst is None:                                            # 共有にまだ無い
        if L is not None and may_upload:
            if not _stable(lp):
                rep.pending.append((n, "書いている途中"))
                return
            _write_atomic(sp, L)
            _write_atomic(bp, L)
            known[n] = _stat(sp)
            rep.uploaded.append(n)
        return
    if B is None:                                              # このPCで初めて合わせる: 共有が正
        S = _read(sp)
        if L != S:
            if L is not None:
                d = local / BACKUP_DIR
                d.mkdir(exist_ok=True)
                (d / f"{Path(n).stem}_共有に合わせる前_{_stamp()}{Path(n).suffix}").write_bytes(L)
                rep.notes.append(f"{n}: このPCのものを共有サーバーのものに合わせました（前のものは マスタ\\控え に残しました）")
            _write_atomic(lp, S)
            rep.downloaded.append(n)
        _write_atomic(bp, S)
        known[n] = sst
        return
    local_changed = L is not None and L != B
    server_changed = known.get(n) != sst
    if not local_changed:
        if L is None or server_changed:
            S = _read(sp)
            if S != L:
                _write_atomic(lp, S)
                rep.downloaded.append(n)
            if S != B:
                _write_atomic(bp, S)
        known[n] = sst
        return
    if not may_upload:                                         # 札が取れなかった（pending は呼ぶ側で入れた）
        return
    if not _stable(lp):
        rep.pending.append((n, "書いている途中"))
        return
    S = _read(sp)
    if S == B:
        result, notes = L, []
    elif S == L:
        _write_atomic(bp, L)
        known[n] = sst
        return
    else:
        try:
            result, notes = merge(n, B, L, S)
        except MergeError as e:
            # 合わせられない: 共有のものを正にして、このPCのものは共有の控えに残す（消さない）
            kept = _backup_server(sp, L, label="合わせられなかったこのPCのもの")
            _write_atomic(lp, S)
            _write_atomic(bp, S)
            known[n] = sst
            rep.downloaded.append(n)
            rep.notes.append(f"{n}: ほかのPCでも直されていて合わせられませんでした（{e}）。共有のものにしました。"
                             f"このPCで直したものは {kept} に残しています")
            return
        rep.notes += [f"{n}: {x}" for x in notes]
    if S is not None:
        _backup_server(sp, S)
    _write_atomic(sp, result)
    if _read(lp) == L:                                         # 合わせているあいだに、このPCで書き換えていなければ
        if result != L:
            _write_atomic(lp, result)
        _write_atomic(bp, result)
    else:
        _write_atomic(bp, S if S is not None else b"")
    known[n] = _stat(sp)
    rep.uploaded.append(n)


# ---------------------------------------------------------------------------
# 測定データ（ファイルごと。消さない）
# ---------------------------------------------------------------------------

def _walk(folder):
    out = {}
    folder = Path(folder)
    if not folder.is_dir():
        return out
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d != BACKUP_DIR]
        for f in files:
            if f.startswith((".", "~$")) or f.lower().endswith(".tmp"):
                continue
            p = Path(root) / f
            st = _stat(p)
            if st:
                out[p.relative_to(folder).as_posix()] = st
    return out


def sync_data(local, server, state, rep, *, now=None, key="data", kind=DATA_DIR, count="data", deadline=None):
    """測定データ（と BASIC）を両方へ写す（どちらにも無いものだけ・変わったものだけ）。消さない。
    key: 状態に覚える名前、kind: 共有の控えの中の置き場所、count: rep の数える欄（data / basic）。"""
    local, server = Path(local), Path(server)
    server.mkdir(parents=True, exist_ok=True)
    known = state.setdefault(key, {})

    def add(way):
        setattr(rep, f"{count}_{way}", getattr(rep, f"{count}_{way}") + 1)
    lf, sf = _walk(local), _walk(server)
    now = now or time.time()
    for rel in sorted(set(lf) | set(sf)):
        if deadline is not None and time.monotonic() > deadline:
            rep.cut_short = True                              # 時間の枠が来た。残りは次の合わせで（消さない・飛ばした物は覚えていないので、次にまた見る）
            break
        l, s = lf.get(rel), sf.get(rel)
        k = known.get(rel) or {}
        lp, sp = local / rel, server / rel
        try:
            if l and now - l[1] / 1e9 < STABLE_SEC:
                continue                                     # 保存している途中
            if l and not s:
                _copy(lp, sp)
                known[rel] = {"l": l, "s": _stat(sp)}
                add("up")
            elif s and not l:
                _copy(sp, lp)
                known[rel] = {"l": _stat(lp), "s": s}
                add("down")
            else:
                lc, sc = l != k.get("l"), s != k.get("s")
                if not lc and not sc:
                    continue
                if not k:                                    # 前の記録が無い: 中身が同じなら覚えるだけ
                    if _read(lp) == _read(sp):
                        known[rel] = {"l": l, "s": s}
                        continue
                    lc, sc = l[1] > s[1], l[1] <= s[1]        # 新しい方を正にする（古い方は控えへ）
                if lc and not sc:
                    _backup_data(server, rel, _read(sp), kind=kind)
                    _copy(lp, sp)
                    known[rel] = {"l": l, "s": _stat(sp)}
                    add("up")
                elif sc and not lc:
                    _copy(sp, lp)
                    known[rel] = {"l": _stat(lp), "s": s}
                    add("down")
                else:                                        # 両方で変わった: 新しい方を正に、古い方を共有の控えへ
                    if _read(lp) != _read(sp):
                        if l[1] >= s[1]:
                            _backup_data(server, rel, _read(sp), kind=kind)
                            _copy(lp, sp)
                        else:
                            _backup_data(server, rel, _read(lp), label=pc_name(), kind=kind)
                            _copy(sp, lp)
                        rep.notes.append(f"{kind} {rel}: このPCとほかのPCの両方で書き換えられていました（新しい方にし、古い方は共有の控えに残しました）")
                    known[rel] = {"l": _stat(lp), "s": _stat(sp)}
        except PermissionError:
            rep.pending.append((rel, "ファイルが開かれています"))
        except OSError as e:
            rep.pending.append((rel, f"読み書きできません（{e.__class__.__name__}）"))


def _copy(src, dst):
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.name}.{pc_name()}.tmp")
    shutil.copy2(src, tmp)
    os.replace(tmp, dst)


def _backup_data(server_data, rel, data, label="", kind=DATA_DIR):
    if data is None:
        return
    p = Path(server_data).parent / BACKUP_DIR / kind / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p = p.with_name(f"{p.stem}_{_stamp()}{('_' + label) if label else ''}{p.suffix}")
    p.write_bytes(data)


# ---------------------------------------------------------------------------
# まとめて（起動時・1分ごと）
# ---------------------------------------------------------------------------

def data_folder(settings, app_dir):
    """このPCの測定データの置き場所。アプリの中（既定の「測定データ」など相対の場所）のときだけ共有する。"""
    root = str((settings or {}).get("save_root") or "測定データ")
    if Path(root).is_absolute():
        return None
    return Path(app_dir) / root


def backup_folder(settings, app_dir):
    """このPCの機械の控えの置き場所。アプリの中（既定の「機械バックアップ」など相対の場所）のときだけ共有する。"""
    root = str((settings or {}).get("focas_backup_dir") or MACHINE_BACKUP_DIR)
    if Path(root).is_absolute():
        return None
    return Path(app_dir) / root


def sync(settings, app_dir, *, data=True, timeout=REACH_TIMEOUT, budget=None):
    """共有サーバーと合わせる。戻り値 Report（つながらなければ connected=False で、前の時刻を last_ok に入れる）。
    budget: 秒。マスタのあと、写真・BASIC・履歴などはこの時間で切り上げる（起動時用。窓が出るのを待たせない。残りは動いているあいだの合わせで写す。
    2026-12-25 会社PC: 共有を入れ直した最初の起動で、窓が出るまで約3分半かかった）。"""
    rep = Report()
    deadline = (time.monotonic() + float(budget)) if budget else None
    app_dir = Path(app_dir)
    state = load_state(app_dir)
    rep.last_ok = state.get("last_ok", "")
    if not enabled(settings):
        rep.error = "使わない設定"
        return rep
    root = root_of(settings)
    if not reachable(root, timeout):
        rep.error = "つながりません"
        if state.get("last_status") != "offline":          # 切れたときに1回だけ記録に書く（1分ごとに増やさない）
            log(app_dir, f"共有サーバーにつながりません: {root}（前の写しで動きます）")
            state["last_status"] = "offline"
            save_state(app_dir, state)
        return rep
    rep.connected = True
    try:
        sync_masters(app_dir / MASTER_DIR, root / MASTER_DIR, state, rep, app_dir=app_dir)
        if data:
            local_data = data_folder(settings, app_dir)
            if local_data is not None:
                sync_data(local_data, root / DATA_DIR, state, rep, deadline=deadline)
        sync_data(app_dir / PHOTO_DIR, root / PHOTO_DIR, state, rep, key="photos", kind=PHOTO_DIR, count="photo", deadline=deadline)   # はじめての写真
        for d in (BASIC_DIR, MACHINE_BASIC_DIR):
            if deadline is not None and time.monotonic() > deadline:
                rep.cut_short = True
                break            # BASIC も（どちらの向きも。消さない）
            sync_data(app_dir / d, root / d, state, rep, key=f"basic:{d}", kind=d, count="basic", deadline=deadline)
        sync_data(app_dir / HISTORY_DIR, root / HISTORY_DIR, state, rep, key="history", kind=HISTORY_DIR, count="backup", deadline=deadline)   # 測定保存のパラメータ
        if data:
            local_bk = backup_folder(settings, app_dir)       # 機械の控え（足すだけ。どのPCで取ったものも見られる）
            if local_bk is not None:
                sync_data(local_bk, root / MACHINE_BACKUP_DIR, state, rep, key="backup", kind=MACHINE_BACKUP_DIR, count="backup", deadline=deadline)
    except OSError as e:                                     # 途中で切れた
        rep.connected = False
        rep.error = f"途中で切れました（{e.__class__.__name__}）"
    if rep.connected and any("読み書きできません" in why for _n, why in rep.pending) and not reachable(root, 2.0):
        rep.connected = False
        rep.error = "途中で切れました"
    if rep.connected:
        if state.get("last_status") == "offline":
            log(app_dir, "共有サーバーにつながりました")
        state["last_status"] = "online"
        state["last_ok"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        rep.last_ok = state["last_ok"]
    save_state(app_dir, state)
    for n in rep.downloaded:
        log(app_dir, f"共有から写した: {n}")
    for n in rep.uploaded:
        log(app_dir, f"共有へ送った: {n}")
    for n, why in rep.pending:
        log(app_dir, f"送れていない: {n}（{why}）")
    for t in rep.notes:
        log(app_dir, t)
    if rep.data_up or rep.data_down:
        log(app_dir, f"測定データ: 送った {rep.data_up} 件・写した {rep.data_down} 件")
    if rep.photo_up or rep.photo_down:
        log(app_dir, f"はじめての写真: 送った {rep.photo_up} 件・写した {rep.photo_down} 件")
    if rep.basic_up or rep.basic_down:
        log(app_dir, f"BASIC: 送った {rep.basic_up} 件・写した {rep.basic_down} 件")
    if rep.backup_up or rep.backup_down:
        log(app_dir, f"機械の控え: 送った {rep.backup_up} 件・写した {rep.backup_down} 件")
    if rep.cut_short:
        log(app_dir, f"起動時の時間の枠（{budget}秒）で切り上げました。残りは窓が出てから、動いているあいだの合わせで写します")
    if not rep.connected:
        log(app_dir, f"共有サーバー: {rep.error}")
    return rep


def pending_local(app_dir):
    """このPCで直して、まだ共有へ送れていないマスタの名前（つながっていないときの表示用。共有には触らない）。"""
    local = Path(app_dir) / MASTER_DIR
    base = local / BASE_DIR_NAME
    out = []
    if not base.is_dir():
        return out
    for n in sorted(_list_files(local)):
        b = _read(base / n)
        if b is not None and _read(local / n) != b:
            out.append(n)
    return out


def pending_data(settings, app_dir):
    """このPCで保存して、まだ共有へ送れていない測定データ・機械から取ったBASIC・機械の控えの名前（共有には触らない）。
    前に共有と合わせたときの記録（共有サーバーの状態.json）と、今のファイルの大きさ・時刻を比べる。"""
    app_dir = Path(app_dir)
    state = load_state(app_dir)
    out = []
    pairs = [(data_folder(settings, app_dir), "data")]
    pairs += [(app_dir / d, f"basic:{d}") for d in (BASIC_DIR, MACHINE_BASIC_DIR)]
    pairs.append((app_dir / PHOTO_DIR, "photos"))
    pairs.append((backup_folder(settings, app_dir), "backup"))
    for local, key in pairs:
        if local is None:
            continue
        known = state.get(key) or {}
        for rel, st in _walk(local).items():
            k = known.get(rel) or {}
            if k.get("l") != st:
                out.append(rel)
    return out


def when_text(iso):
    """'2026-12-08T22:10:05' → '12月8日 22時10分'。無ければ '前の写し'。"""
    try:
        t = time.strptime(iso, "%Y-%m-%dT%H:%M:%S")
        return f"{t.tm_mon}月{t.tm_mday}日 {t.tm_hour}時{t.tm_min:02d}分"
    except (TypeError, ValueError):
        return ""


def status_text(rep, pending=(), unsent=0, outbox=0):
    """画面の下に出す文（短い文, 色 'ok'/'warn'）。
    pending＝送っていない登録（マスタ）の名前、unsent＝送っていない測定データなどの数、
    outbox＝送り待ち（検査表・Web。outbox.py）の数。どれも、つながったら自動で送る。"""
    n_wait = len(pending) + int(unsent or 0) + int(outbox or 0)
    wait = f"送っていないもの {n_wait} 件（つながったら自動で送ります）" if n_wait else ""
    if rep.error == "使わない設定":
        return (f"送り待ち {outbox} 件（つながったら自動で送ります）", "warn") if outbox else ("", "ok")
    if not rep.connected:
        when = when_text(rep.last_ok)
        t = (f"共有サーバーにつながっていません（{when}時点のデータで動いています）" if when
             else "共有サーバーにつながっていません（このPCのデータで動いています）")
        if wait:
            t += "・" + wait
        return t, "warn"
    n_now = len(rep.pending) + int(outbox or 0)
    if n_now:
        return f"共有サーバー: 送れていないもの {n_now} 件（次に送ります）", "warn"
    when = when_text(rep.last_ok)
    return (f"共有サーバー: {when}に最新" if when else "共有サーバー: つながっています"), "ok"


# ---------------------------------------------------------------------------
# 版（共有の配布セットが新しければ、入れ直しを勧める）
# ---------------------------------------------------------------------------

def own_build():
    """この exe を作った日時（'20261208-2215' の形）。ソースから動かしているときは ''。"""
    try:
        from ._build_info import BUILD
        return str(BUILD)
    except Exception:
        return ""


def server_build(root):
    """共有の配布セットの版（version.txt の1行目。無ければ 版.txt）。"""
    d = Path(root) / DIST_DIR / BUNDLE_NAME
    for name in (VERSION_ASCII, VERSION_FILE):
        try:
            text = (d / name).read_text(encoding="utf-8")
            if text.strip():
                return text.strip().splitlines()[0].split()[0]
        except (OSError, IndexError):
            continue
    return ""


def update_available(settings, own=None):
    """共有の配布セットの版がこの exe より新しければ、その版の文字。無ければ ''。"""
    own = own_build() if own is None else own
    if not own or not enabled(settings):
        return ""
    sv = server_build(root_of(settings))
    return sv if sv and sv > own else ""


def installer_exe(settings):
    """共有の、いまの版の exe（app_<版>\。無ければ以前の形の app\）。"""
    d = root_of(settings) / DIST_DIR / BUNDLE_NAME
    build = server_build(root_of(settings))
    exe = d / f"app_{build}" / "nd287_bunkatsu.exe"
    return exe if build and exe.is_file() else d / "app" / "nd287_bunkatsu.exe"


def update_command(settings, pid=None):
    """「入れ直す」で動かす物: (コマンド, 作業フォルダ, フラグ)。
    共有に インストール.bat があれば、それを黒い窓で動かす（押した直後から「入れています・順番・終わりました」が日本語で見える。
    2026-12-25 US2788: 押すと窓が閉じ、共有から本体を読む数分のあいだ何も出ず、ループして見えた）。無ければ今までどおり exe を直接動かす。"""
    exe = installer_exe(settings)
    if not exe.is_file():
        raise FileNotFoundError(str(exe))
    pid = pid or os.getpid()
    bat = root_of(settings) / DIST_DIR / BUNDLE_NAME / "インストール.bat"
    if sys.platform == "win32" and bat.is_file():
        cmd = f'cmd.exe /c ""{bat}" --wait-pid {pid} --start"'      # 外側の引用符で全体を囲む（cmd /c の決まり）
        return cmd, os.environ.get("TEMP") or os.environ.get("TMP") or None, 0x00000010   # CREATE_NEW_CONSOLE
    args = [str(exe), "--install", "--wait-pid", str(pid), "--start"]
    flags = 0x00000008 | 0x00000200 if sys.platform == "win32" else 0     # DETACHED_PROCESS | NEW_PROCESS_GROUP
    return args, str(exe.parent), flags


def launch_update(settings, pid=None):
    """共有の配布セットで入れ直す（このアプリが閉じるのを待ってから入れ、入れたら起動し直す）。"""
    cmd, cwd, flags = update_command(settings, pid)
    return subprocess.Popen(cmd, cwd=cwd, creationflags=flags, close_fds=True, env=child_env())


def child_env():
    """別の exe を開くときの環境（この exe の一時フォルダを引き継がせない。練習モードの印も渡さない）。"""
    env = {k: v for k, v in os.environ.items() if k != "ND287_PRACTICE_DIR" and not k.startswith("_PYI") and k != "_MEIPASS2"}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


# ---------------------------------------------------------------------------
# 配布セットを共有へ置く（家・会社で exe を作ったあと。deploy.py から）
# ---------------------------------------------------------------------------

def publish_bundle(bundle_dir, root, build, keep=3):
    """作った配布セット（フォルダ）を 共有\\配布\\ND287分割測定 に置く。報告の行。

    共有の exe は、ほかのPCが入れている途中・ウイルス対策の検査などで開かれたままのことがあり、上書きできない
    （2026-12-08 CR0579 で実際に「アクセスが拒否されました」）。なので版ごとに新しいフォルダ app_<版> に置き、
    最後に version.txt（インストール.bat が読む）と 版.txt を書き換える。古い版のフォルダは新しい keep 個を残して消す（開かれていれば残す）。"""
    bundle_dir, root = Path(bundle_dir), Path(root)
    dst = root / DIST_DIR / BUNDLE_NAME
    dst.mkdir(parents=True, exist_ok=True)
    app_dst = dst / f"app_{build}"
    n = 0
    for rootd, _dirs, files in os.walk(bundle_dir):
        rel = Path(rootd).relative_to(bundle_dir)
        if rel.parts and rel.parts[0] == "app":
            to_dir = app_dst.joinpath(*rel.parts[1:])
        else:
            to_dir = dst / rel
        to_dir.mkdir(parents=True, exist_ok=True)
        for f in files:
            src, to = Path(rootd) / f, to_dir / f
            if to.exists() and _stat(to) and _stat(to)[0] == _stat(src)[0] and _read(to) == _read(src):
                continue
            _copy(src, to)
            n += 1
    _write_atomic(dst / VERSION_ASCII, f"{build}\r\n".encode("ascii"))
    _write_atomic(dst / VERSION_FILE, f"{build}\n作ったPC: {pc_name()}\n".encode("utf-8"))
    removed = []
    olds = sorted((p for p in dst.iterdir() if p.is_dir() and p.name.startswith("app_") and p != app_dst), key=lambda p: p.name)
    for old in olds[:-(keep - 1)] if keep > 1 else olds:
        try:
            shutil.rmtree(old)
            removed.append(old.name)
        except OSError:
            pass
    if (dst / "app").is_dir():                               # 以前の形（版の無い app\）も、消せれば消す
        try:
            shutil.rmtree(dst / "app")
            removed.append("app")
        except OSError:
            pass
    return [f"共有サーバーに置きました: {app_dst}（書いたファイル {n} 個・版 {build}）"] + (
        [f"古い版を片付けました: {'・'.join(removed)}"] if removed else [])
