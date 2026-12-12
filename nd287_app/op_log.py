# -*- coding: utf-8 -*-
"""操作の記録（2026-12-12 操作性の案 3）。

取込が始まらなかった原因が、あとから分からなかった（止まる所が4か所あり、どこで止まったかが残らなかった）。
画面の写真をスマホで撮って送る手間もあった。そこで、次を残す:
  - いつも: 頁の移り・押したボタン・出した赤い文や黄色い文・機械の状態（1行ずつ、日付ごとのファイル）
  - 「この画面を記録する」: いまの画面の写真＋直前の記録＋機械の状態を、1つのフォルダにまとめる
  - 赤い文が新しく出たとき: 押さなくても自動で1回まとめる
置き場所: アプリの場所の「記録\\操作の記録\\YYYYMMDD.log」と「記録\\画面の記録\\日時_理由\\」。
測った値・機械・測定には触らない。書けなければ何もしない（アプリは止めない）。Qt なし（写真は呼ぶ側が保存する）。
"""
import datetime
import re
import sys
import threading
from pathlib import Path

_lock = threading.Lock()
_tail = []                  # 直前の記録（メモリ。最後の MAX_TAIL 行）
MAX_TAIL = 300
KEEP_BUNDLES = 60           # 画面の記録は、新しい方から これだけ残す


def _base(base=None):
    if base is not None:
        return Path(base)
    if "unittest" in sys.modules:                  # 試験のときは、場所を言われない限りアプリの場所に書かない
        raise OSError("試験中は書かない")
    from .settings import app_dir
    return Path(app_dir()) / "記録"


def _now():
    return datetime.datetime.now()


def log(kind, text="", base=None, now=None):
    """1行書き足す。kind: 頁／押した／赤／黄／機械／記録 など。書けなくても例外は出さない。"""
    t = now or _now()
    line = f"{t:%H:%M:%S} [{kind}] {str(text).replace(chr(10), ' ')[:300]}"
    try:
        with _lock:
            _tail.append(line)
            del _tail[:-MAX_TAIL]
            d = _base(base) / "操作の記録"
            d.mkdir(parents=True, exist_ok=True)
            with open(d / f"{t:%Y%m%d}.log", "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        return line
    except Exception:
        return None


def tail(n=60):
    with _lock:
        return list(_tail[-n:])


def machine_line(st):
    """機械の状態を1行に（読めない値は「?」）。"""
    st = st or {}

    def v(k):
        x = st.get(k)
        return "?" if x is None else str(x)
    return (f"オンライン={v('online')} モード={v('aut')} 運転={v('run')} 非常停止={v('emergency')} "
            f"アラーム={v('alarm')}")


def _slug(s):
    s = re.sub(r"[\\/:*?\"<>|\s]+", "_", str(s or "")).strip("_")
    return s[:30] or "記録"


def bundle(reason, st=None, save_shot=None, extra="", base=None, now=None):
    """いまの画面の記録を、1つのフォルダにまとめる。save_shot(path) で写真を保存する（呼ぶ側が Qt で）。
    戻り値: フォルダの Path（書けなければ None）。"""
    t = now or _now()
    try:
        d = _base(base) / "画面の記録" / f"{t:%Y%m%d_%H%M%S}_{_slug(reason)}"
        d.mkdir(parents=True, exist_ok=True)
        shot = ""
        if save_shot is not None:
            try:
                save_shot(str(d / "画面.png"))
                shot = "画面.png"
            except Exception as e:
                shot = f"（写真は保存できませんでした: {e}）"
        body = [f"理由: {reason}", f"日時: {t:%Y-%m-%d %H:%M:%S}", f"機械の状態: {machine_line(st)}"]
        if extra:
            body.append(str(extra))
        body += [f"写真: {shot}", "", "---- 直前の記録 ----"] + tail(80)
        (d / "記録.txt").write_text("\n".join(body) + "\n", encoding="utf-8")
        log("記録", f"画面を記録しました: {d.name}", base=base, now=t)
        _prune(d.parent)
        return d
    except Exception:
        return None


def _prune(parent):
    try:
        ds = sorted([p for p in Path(parent).iterdir() if p.is_dir()], key=lambda p: p.name)
        for p in ds[:-KEEP_BUNDLES]:
            for f in p.iterdir():
                f.unlink()
            p.rmdir()
    except Exception:
        pass


def short_status(d):
    return f"記録しました（{d.name}）" if d else "記録できませんでした"
