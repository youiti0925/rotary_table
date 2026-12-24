"""CARTO の画面をプログラムから読む・押す（Windows UI Automation を ctypes だけで呼ぶ）。

追加の部品（comtypes など）を入れずに済むように、COM の表を直接呼んでいる。
部品は AutomationId・名前で探す。画面の座標は使わない。
"""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

_INVOKE, _VALUE, _EXPAND, _SELECT_ITEM, _TOGGLE = 10000, 10002, 10005, 10010, 10015
_RANGE = 10003                                        # RangeValue（光の強さのバー）

# 画面の部品の種類（ControlType）
BUTTON, CHECKBOX, COMBOBOX, EDIT, LISTITEM, TEXT, WINDOW = 50000, 50002, 50003, 50004, 50007, 50020, 50032


class UiaError(RuntimeError):
    pass


class _GUID(ctypes.Structure):
    _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD), ("d4", ctypes.c_ubyte * 8)]


def _guid(text):
    g = _GUID()
    ctypes.oledll.ole32.CLSIDFromString(text, ctypes.byref(g))
    return g


def _call(obj, index, argtypes, *args):
    """COM の表の index 番目を呼ぶ。失敗（HRESULT<0）は例外。"""
    table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)(table[index])
    hr = fn(obj, *args)
    if hr < 0:
        raise UiaError(f"画面の操作に失敗しました（{index} / 0x{hr & 0xFFFFFFFF:08X}）")


def _release(obj):
    if obj and obj.value:
        table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(obj)


def _bstr(obj, index):
    p = ctypes.c_void_p()
    _call(obj, index, [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(p))
    if not p.value:
        return ""
    s = ctypes.wstring_at(p.value)
    ctypes.windll.oleaut32.SysFreeString(p)
    return s


def _int(obj, index):
    v = ctypes.c_int()
    _call(obj, index, [ctypes.POINTER(ctypes.c_int)], ctypes.byref(v))
    return v.value


class Element:
    """画面の部品1つ（探した時の種類・名前・ID を持つ）。"""

    hwnd = None                     # この部品がある窓

    def __init__(self, ptr, cached=False):
        self.ptr = ptr
        # 現在の値を1つずつ読むと、1部品ごとに5回 CARTO と通信する（部品が数百ある画面を読むたびに数秒）。
        # cached=True は、探すときにまとめて取った写しを読む（通信なし。2026-12-24 ゆうさん「CARTOの操作が遅い」）。
        if cached:
            self.control_type = _int(ptr, 45)
            self.name = _bstr(ptr, 47)
            self.enabled = bool(_int(ptr, 52))
            self.auto_id = _bstr(ptr, 53)
            self.offscreen = bool(_int(ptr, 62))
        else:
            self.control_type = _int(ptr, 21)
            self.name = _bstr(ptr, 23)
            self.enabled = bool(_int(ptr, 28))
            self.auto_id = _bstr(ptr, 29)
            self.offscreen = bool(_int(ptr, 38))

    def __del__(self):
        try:
            _release(self.ptr)
        except Exception:
            pass

    def __repr__(self):
        return f"<{self.control_type} {self.name!r} {self.auto_id!r}>"

    def current_name(self):
        """いまの名前を読み直す（self.name は探した時の写しで、変わらない。XR20 のカウンターのように値が動く部品はこちらで読む）。"""
        return _bstr(self.ptr, 23)

    def rect(self):
        r = wintypes.RECT()
        _call(self.ptr, 43, [ctypes.POINTER(wintypes.RECT)], ctypes.byref(r))
        return r.left, r.top, r.right, r.bottom

    def _pattern(self, pattern):
        p = ctypes.c_void_p()
        _call(self.ptr, 16, [ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)], pattern, ctypes.byref(p))
        if not p.value:
            raise UiaError(f"この部品では操作できません: {self.name or self.auto_id}")
        return p

    def _do(self, pattern, index, argtypes=(), *args):
        p = self._pattern(pattern)
        try:
            _call(p, index, list(argtypes), *args)
        finally:
            _release(p)

    def invoke(self):
        if not self.enabled:
            raise UiaError(f"ボタンが押せない状態です: {self.name or self.auto_id}")
        self._do(_INVOKE, 3)

    def press(self):
        """押す。部品ごとに受け付ける押し方が違う（下の段の「データ設定」などは切り替えボタン。実機で確認）。"""
        if not self.enabled:
            raise UiaError(f"ボタンが押せない状態です: {self.name or self.auto_id}")
        for pattern, index in ((_INVOKE, 3), (_SELECT_ITEM, 3), (_TOGGLE, 3)):
            try:
                p = self._pattern(pattern)
            except UiaError:
                continue
            try:
                _call(p, index, [])
                return
            finally:
                _release(p)
        raise UiaError(f"押せない部品です: {self.name or self.auto_id}")

    def click(self):
        """部品の真ん中をマウスで押す。切り替えボタンは press() では画面が変わらないため（実機で確認）。
        位置は画面の部品から読むので、窓の場所や大きさには頼らない。窓は前に出しておくこと。"""
        if not self.enabled:
            raise UiaError(f"ボタンが押せない状態です: {self.name or self.auto_id}")
        left, top, right, bottom = self.rect()
        if right <= left or bottom <= top:
            raise UiaError(f"画面に出ていないので押せません: {self.name or self.auto_id}")
        x, y = (left + right) // 2, (top + bottom) // 2
        if self.hwnd:
            for _ in range(10):                      # 別のアプリを押してしまわない（一覧は同じアプリの別の窓）
                over = _window_at(x, y)
                if _pid(over) == _pid(self.hwnd):
                    break
                ctypes.windll.user32.SetForegroundWindow(self.hwnd)
                time.sleep(0.3)
            else:
                title = ctypes.create_unicode_buffer(200)
                ctypes.windll.user32.GetWindowTextW(wintypes.HWND(over), title, 200)
                raise UiaError(f"上に別の窓「{title.value}」があって押せません: {self.name or self.auto_id}")
        click_at(x, y)

    def set_value(self, text):
        oa = ctypes.windll.oleaut32
        oa.SysAllocString.restype = ctypes.c_void_p
        b = ctypes.c_void_p(oa.SysAllocString(ctypes.c_wchar_p(str(text))))
        try:
            self._do(_VALUE, 3, [ctypes.c_void_p], b)
        finally:
            oa.SysFreeString(b)

    def value(self):
        p = self._pattern(_VALUE)
        try:
            return _bstr(p, 4)
        finally:
            _release(p)

    def range_value(self):
        """ProgressBar など RangeValue の今の値（数）。2026-12-24 光の強さ DROView_SignalStrengthBar（ふだん 74〜78。会社PCで読んだ）。
        Windows の実機では未試験の書き方（ValuePattern と同じ並びの 4 番目 = get_CurrentValue）。読めなければ UiaError。"""
        p = self._pattern(_RANGE)
        try:
            v = ctypes.c_double()
            _call(p, 4, [ctypes.POINTER(ctypes.c_double)], ctypes.byref(v))
            return float(v.value)
        finally:
            _release(p)

    def expand(self):
        self._do(_EXPAND, 3)

    def collapse(self):
        self._do(_EXPAND, 4)

    def select(self):
        self._do(_SELECT_ITEM, 3)

    def toggle(self):
        self._do(_TOGGLE, 3)


class Window:
    """タイトルで見つけた窓。elements() は、呼ぶたびに今の画面を読み直す。"""

    def __init__(self, title):
        self.title = title
        u = ctypes.windll.user32
        u.FindWindowW.restype = wintypes.HWND
        self.hwnd = u.FindWindowW(None, title)
        if not self.hwnd:
            raise UiaError(f"{title} が開いていません")
        try:                                      # 部品の位置とマウスの位置を同じ単位にする
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            pass
        ole = ctypes.windll.ole32
        ole.CoInitialize(None)
        self.uia = ctypes.c_void_p()
        ctypes.oledll.ole32.CoCreateInstance(
            ctypes.byref(_guid("{ff48dba4-60ef-4201-aa87-54103eef594e}")), None, 1,
            ctypes.byref(_guid("{30cbe57d-d9d0-452a-ab13-7ac5ac4825ee}")), ctypes.byref(self.uia))

    _top = False                    # front() で手前に固定した状態か（すでに手前なら、待ちを省く）
    cache_ok = True                 # まとめ読みが使えるか（失敗したら以後は今までの1つずつ読み）
    scan_log = None                 # 画面を読むのにかかった秒を渡す先（None なら記録しない）

    def _topmost(self, on):
        self._top = bool(on)
        u = ctypes.windll.user32
        u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
        u.SetWindowPos(self.hwnd, -1 if on else -2, 0, 0, 0, 0, 0x0001 | 0x0002)     # 大きさ・場所は変えない

    def release(self):
        """front() で一番手前に固定したのを戻す。"""
        self._topmost(False)

    def front(self):
        """前に出して一番手前に固定する（「常に手前」の窓が下の段のボタンにかぶると押せない。実機で確認）。"""
        u = ctypes.windll.user32
        if u.IsIconic(self.hwnd):                 # 最小化のときだけ戻す（最大化した窓は小さくしない）
            u.ShowWindow(self.hwnd, 9)
        if self._top and u.GetForegroundWindow() == self.hwnd:
            return                                # すでに手前に固定してあり、いま前にある（別の窓が前に来たときだけ出し直す）
        u.SetForegroundWindow(self.hwnd)
        self._topmost(True)
        time.sleep(0.5)                           # 重なりの順番が変わるのを待つ

    def _cache_request(self):
        if getattr(self, "_creq", None) is None:
            req = ctypes.c_void_p()
            _call(self.uia, 20, [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(req))
            for pid in (30003, 30005, 30010, 30011, 30022):       # 種類・名前・使えるか・自動ID・画面外か
                _call(req, 3, [ctypes.c_int], pid)
            self._creq = req
        return self._creq

    def elements(self, visible_only=True):
        t0 = time.monotonic()
        root, cond, arr = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
        _call(self.uia, 6, [wintypes.HWND, ctypes.POINTER(ctypes.c_void_p)], self.hwnd, ctypes.byref(root))
        _call(self.uia, 21, [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(cond))
        try:
            cached = False
            if self.cache_ok:
                try:
                    _call(root, 8, [ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)],
                          4, cond, self._cache_request(), ctypes.byref(arr))   # 4 = 子孫すべて。値はまとめて持ってくる
                    cached = True
                except UiaError:
                    self.cache_ok = False                # このPCで使えなければ、今までの読み方へ戻る
                    arr = ctypes.c_void_p()
            if not cached:
                _call(root, 6, [ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)],
                      4, cond, ctypes.byref(arr))
            out = []
            for i in range(_int(arr, 3)):
                p = ctypes.c_void_p()
                _call(arr, 4, [ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)], i, ctypes.byref(p))
                try:
                    e = Element(p, cached=cached)
                except UiaError:                      # 読んでいる間に消えた部品
                    continue
                e.hwnd = self.hwnd
                if not (visible_only and e.offscreen):
                    out.append(e)
            if self.scan_log:
                try:
                    self.scan_log(time.monotonic() - t0, len(out), cached)
                except Exception:
                    pass
            return out
        finally:
            for p in (arr, cond, root):
                _release(p)


# --- 文字の入力（値を直接書けない欄は、押してから打つ） ---------------------------

class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t), ("_pad", ctypes.c_ubyte * 8)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("ki", _KEYBDINPUT)]


def _key(vk=0, scan=0, flags=0):
    i = _INPUT(1, _KEYBDINPUT(vk, scan, flags, 0, 0))
    if ctypes.windll.user32.SendInput(1, ctypes.byref(i), ctypes.sizeof(i)) != 1:
        raise UiaError("文字を送れません")
    time.sleep(0.02)


def _set_clipboard(text):
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    k.GlobalAlloc.restype = k.GlobalLock.restype = ctypes.c_void_p
    k.GlobalLock.argtypes = k.GlobalUnlock.argtypes = [ctypes.c_void_p]
    u.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    data = ctypes.create_unicode_buffer(text)
    for _ in range(20):
        if u.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        raise UiaError("クリップボードを開けません")
    try:
        u.EmptyClipboard()
        h = k.GlobalAlloc(2, ctypes.sizeof(data))
        ctypes.memmove(k.GlobalLock(h), data, ctypes.sizeof(data))
        k.GlobalUnlock(h)
        if not u.SetClipboardData(13, h):
            raise UiaError("クリップボードに書けません")
    finally:
        u.CloseClipboard()


def _get_clipboard():
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    k.GlobalLock.restype = ctypes.c_void_p
    k.GlobalLock.argtypes = k.GlobalUnlock.argtypes = [ctypes.c_void_p]
    u.GetClipboardData.restype = ctypes.c_void_p
    for _ in range(20):
        if u.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        raise UiaError("クリップボードを開けません")
    try:
        h = u.GetClipboardData(13)
        if not h:
            return ""
        try:
            return ctypes.wstring_at(k.GlobalLock(h))
        finally:
            k.GlobalUnlock(h)
    finally:
        u.CloseClipboard()


def same_value(wanted, got):
    """欄から読み戻した文字が、入れた値と同じか。数は数として比べる（0.02 と 0.02000°）。"""
    a, b = str(wanted).strip(), str(got).strip()
    try:
        return abs(float(a) - float(b.rstrip("° ").replace(",", ""))) < 1e-9
    except ValueError:
        return a == b


def _ctrl(vk):
    _key(vk=0x11)
    _key(vk=vk)
    _key(vk=vk, flags=2)
    _key(vk=0x11, flags=2)


def read_at(x, y):
    """(x, y) の欄の中身をコピーで読み戻す。欄でない所を押したときは空。"""
    click_at(x, y)
    time.sleep(1.0)
    _set_clipboard("")                 # 貼ったときの文字が残っていると、入っていなくても一致してしまう
    _ctrl(0x41)
    _ctrl(0x43)
    time.sleep(0.3)
    got = _get_clipboard()
    _key(vk=0x09)
    _key(vk=0x09, flags=2)
    time.sleep(0.3)
    return got


def click_at(x, y):
    """画面の (x, y) を左クリックする。SetCursorPos だけだと CARTO が「マウスが来た」と気づかず
    押しても変わらないことがあるので、離れた所から本物の移動の入力で近づいてから押す（実機で確認）。"""
    u = ctypes.windll.user32
    if not u.SetCursorPos(x - 40, y - 40):
        raise UiaError("マウスを動かせません")
    time.sleep(0.1)
    vx, vy = u.GetSystemMetrics(76), u.GetSystemMetrics(77)
    vw, vh = u.GetSystemMetrics(78), u.GetSystemMetrics(79)
    for px, py in ((x - 20, y - 20), (x - 2, y - 2), (x, y)):
        u.mouse_event(0x0001 | 0x8000 | 0x4000, int((px - vx) * 65535 / (vw - 1) + 0.5),
                      int((py - vy) * 65535 / (vh - 1) + 0.5), 0, 0)
        time.sleep(0.08)
    u.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.15)
    u.mouse_event(0x0004, 0, 0, 0, 0)


def press_hold(x, y, seconds, until=None):
    """画面の (x, y) を seconds 秒だけ押し続けて離す（XR20 のジョグの長押し）。click_at と同じ近づき方。"""
    u = ctypes.windll.user32
    if not u.SetCursorPos(x - 40, y - 40):
        raise UiaError("マウスを動かせません")
    time.sleep(0.1)
    vx, vy = u.GetSystemMetrics(76), u.GetSystemMetrics(77)
    vw, vh = u.GetSystemMetrics(78), u.GetSystemMetrics(79)
    for px, py in ((x - 20, y - 20), (x - 2, y - 2), (x, y)):
        u.mouse_event(0x0001 | 0x8000 | 0x4000, int((px - vx) * 65535 / (vw - 1) + 0.5),
                      int((py - vy) * 65535 / (vh - 1) + 0.5), 0, 0)
        time.sleep(0.08)
    u.mouse_event(0x0002, 0, 0, 0, 0)
    try:
        end = time.monotonic() + max(0.0, float(seconds))
        while time.monotonic() < end:
            if until is not None:
                try:
                    if until():                    # 条件が満たされたら、すぐ離す（光が戻ったら止める）
                        break
                except Exception:
                    pass
            time.sleep(min(0.1, max(0.0, end - time.monotonic())))
    finally:
        u.mouse_event(0x0004, 0, 0, 0, 0)          # 何があっても離す


def _window_at(x, y):
    u = ctypes.windll.user32
    u.WindowFromPoint.argtypes, u.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
    u.GetAncestor.argtypes, u.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
    return u.GetAncestor(u.WindowFromPoint(wintypes.POINT(x, y)), 2)


def _pid(hwnd):
    u = ctypes.windll.user32
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    n = wintypes.DWORD()
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(n))
    return n.value


def field_at(els, x, y):
    """部品の一覧から、(x, y) を含む入力欄（EDIT）を返す。無ければ None（無ければ従来どおり押して読み戻す）。"""
    best = None
    for e in els:
        if e.control_type != EDIT:
            continue
        try:
            l, t, r, b = e.rect()
        except UiaError:
            continue
        if l <= x <= r and t <= y <= b and (best is None or (r - l) * (b - t) < best[0]):
            best = ((r - l) * (b - t), e)
    return best[1] if best else None


def type_at(x, y, text, field=None):
    """(x, y) の欄を押して、中身を text に貼り替えて Tab で確定する。
    field（入力欄の部品）があれば、入れたあとの確かめは部品の値で行う（押してコピーする約2秒を省く）。値が読めない・違うときは従来の読み戻しで確かめ直す。"""
    click_at(x, y)
    time.sleep(1.0)                    # 欄が入力できる形になるまで待つ（早いと頭の文字が落ちる。実機で確認）
    _key(vk=0x11)                      # Ctrl+A
    _key(vk=0x41)
    _key(vk=0x41, flags=2)
    _key(vk=0x11, flags=2)
    _set_clipboard(str(text))
    _key(vk=0x11)                      # Ctrl+V（1文字ずつ打つと、欄が打つたびに全部選び直して最後の1文字しか残らない。実機で確認）
    _key(vk=0x56)
    _key(vk=0x56, flags=2)
    _key(vk=0x11, flags=2)
    time.sleep(0.3)
    _key(vk=0x09)                      # Tab
    _key(vk=0x09, flags=2)
    time.sleep(0.3)
    if field is not None:
        try:
            if same_value(text, field.value()):
                return
        except UiaError:
            pass
    got = read_at(x, y)                # 画面の大きさが違う PC で別の場所に打っても、黙って進まない
    if not same_value(text, got):
        raise UiaError(f"CARTO の欄に「{text}」が入ったことを確かめられません（読み戻し: 「{got}」）。"
                       "このPCの画面では入力の場所が合っていない可能性があります")
