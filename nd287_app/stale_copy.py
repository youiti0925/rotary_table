# -*- coding: utf-8 -*-
"""古い写しから開いてしまうのを防ぐ（2026-12-23）。

会社PCの裏側（遠隔の作業場）からアプリを開くと、Windows が書き込みを
`...\\Packages\\Claude_pzs8sxrjxfjjc\\LocalCache\\Local\\ND287分割測定` の写しへ回すことがあり、
本物ではなく古い写しの exe が動いて新しい版と取り違えた。自分の exe の本当の場所が
`Packages\\…\\LocalCache` の下なら、機械につながず「古い写しです」と大きく出して終わる。

道の読み方: 見かけの道（sys.executable / sys.argv[0]）だけでは、写しへ回されたときに本当の場所が分からない。
開いたファイルの本当の道（GetFinalPathNameByHandleW）を先に見て、読めなければ見かけの道・realpath を見る。
Qt なし（判定だけ。窓は __main__ が出す）。
"""
import os
import sys

MESSAGE = ("これは古い写しです。\n\n"
           "デスクトップのアイコンから開いてください。\n"
           "（この窓は、機械につながずに閉じます）")


def real_path(path):
    """ファイルの本当の道。Windows は開いたファイルの最終の道（回された先）。読めなければ realpath。"""
    path = str(path or "")
    if not path:
        return ""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CreateFileW.restype = wintypes.HANDLE
            k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
            k32.GetFinalPathNameByHandleW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
            h = k32.CreateFileW(path, 0, 7, None, 3, 0x02000000, None)      # 読む権利なし・共有全部・既存・バックアップ用
            if h not in (None, wintypes.HANDLE(-1).value, -1):
                try:
                    buf = ctypes.create_unicode_buffer(1024)
                    n = k32.GetFinalPathNameByHandleW(h, buf, 1024, 0)
                    if 0 < n < 1024:
                        out = buf.value
                        return out[4:] if out.startswith("\\\\?\\") and not out.startswith("\\\\?\\UNC") else out
                finally:
                    k32.CloseHandle(h)
        except Exception:
            pass
    try:
        return os.path.realpath(path)
    except OSError:
        return path


def is_stale_path(path):
    """本当の道が `Packages\\…\\LocalCache` の下か（大文字小文字・区切りの違いを無視）。"""
    p = str(path or "").replace("/", "\\").lower()
    parts = [x for x in p.split("\\") if x]
    for i, x in enumerate(parts):
        if x == "packages" and "localcache" in parts[i + 1:]:
            return True
    return False


def own_candidates():
    """自分の exe を指す道の候補（見かけの道を全部）。"""
    out = []
    for p in (getattr(sys, "executable", ""), sys.argv[0] if sys.argv else "", getattr(sys, "_MEIPASS", "")):
        if p and p not in out:
            out.append(p)
    return out


def check(candidates=None, resolver=None):
    """古い写しなら、その本当の道。そうでなければ ''。見かけの道と本当の道のどちらかが写しなら古い写し。"""
    resolver = resolver or real_path
    for c in (own_candidates() if candidates is None else candidates):
        for p in (c, resolver(c)):
            if is_stale_path(p):
                return resolver(c) or c
    return ""
