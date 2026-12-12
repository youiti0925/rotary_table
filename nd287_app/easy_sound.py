# -*- coding: utf-8 -*-
"""音で知らせる（2026-12-12 利用者「操作性・見やすさ」）。

測っている間、作業者は機械の前にいて PC の画面を見ていない。画面を見なくても
「進んだ・止まった・終わった・値が来ない」が分かるように、場面ごとに違う音を出す。

ここで決めること（Qt なし・画面なしで試験できる）:
  - どの場面で、どの音か（PATTERNS）
  - いま鳴らすか（Watcher: 同じ知らせで鳴りつづけない・値が来ないの決め方）
鳴らす所（play）は Windows の winsound。無ければ Qt のベル。鳴らせなくてもアプリは止めない。
設定 easy_sound=False で全部切れる。測定・保存・機械には触らない。
"""
import threading

# 場面 → [(高さ Hz, 長さ ms), …]。0 Hz は間。場面ごとに「回数と高さ」を変えて、聞き分けられるようにする
PATTERNS = {
    "next": [(880, 90)],                                        # 機械を読んで、次の画面へ進んだ（小さく1回）
    "done": [(660, 160), (880, 160), (1100, 320)],              # 測り終わった（上がる3音）
    "stop": [(440, 350), (0, 120), (440, 350), (0, 120), (440, 350)],   # 止まった・赤い知らせ（低い3回）
    "stall": [(700, 150), (0, 100), (700, 150)],                # 次の値が来ない（中くらい2回）
}
WORDS = {"next": "次の画面へ進んだ", "done": "測り終わった", "stop": "止まった・赤い知らせ", "stall": "次の値が来ない"}

STALL_MIN_SEC = 30.0          # これより短い待ちでは鳴らさない
STALL_TIMES = 3.0             # いつもの間隔の何倍待ったら「来ない」とするか


def enabled(settings):
    try:
        return bool((settings or {}).get("easy_sound", True))
    except Exception:
        return True


def _beep_thread(seq):
    try:
        import winsound
        import time
        for hz, ms in seq:
            if hz <= 0:
                time.sleep(ms / 1000.0)
            else:
                winsound.Beep(int(hz), int(ms))
    except Exception:
        pass


def play(kind, settings=None, _log=None):
    """場面の音を鳴らす。鳴らそうとしたら True。画面を止めないよう、別の糸で鳴らす。"""
    seq = PATTERNS.get(kind)
    if not seq or not enabled(settings):
        return False
    if _log is not None:                       # 試験用: 鳴らさずに記録だけ
        _log.append(kind)
        return True
    try:
        import winsound  # noqa: F401
    except Exception:
        try:
            from PySide6 import QtWidgets
            QtWidgets.QApplication.beep()
        except Exception:
            pass
        return True
    threading.Thread(target=_beep_thread, args=(seq,), daemon=True).start()
    return True


def median(xs):
    xs = sorted(xs)
    if not xs:
        return None
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0


def stall_limit(intervals):
    """「値が来ない」とする秒数。いつもの間隔（今回ここまでの中央値）の3倍。短くても 30 秒。"""
    m = median([x for x in intervals if x > 0])
    return max(STALL_MIN_SEC, (m or 0) * STALL_TIMES)


class Watcher:
    """いま鳴らす音を決める。0.5 秒ごとに feed() を呼ぶ。返すのは鳴らす場面の名前か None。

    - 赤い知らせ: 文が変わったときに1回（同じ文が出つづけても鳴りつづけない）
    - 測り終わり: 済んだときに1回
    - 値が来ない: 測っている間、点の数が増えないまま stall_limit を超えたら1回。値が来たら、また見張る
      （1点も入っていない間は、始めてからの時間で見る）
    """

    def __init__(self):
        self.stop_text = ""
        self.finished = False
        self.count = None
        self.last_at = None
        self.intervals = []
        self.stalled = False

    def reset_measure(self, now):
        self.finished = False
        self.count = None
        self.last_at = now
        self.intervals = []
        self.stalled = False

    def feed(self, now, *, stop_text="", measuring=False, count=0, finished=False):
        out = None
        stop_text = stop_text or ""
        if stop_text and stop_text != self.stop_text:
            out = "stop"
        self.stop_text = stop_text
        if not measuring:
            self.count = None
            return out
        if self.count is None:                       # 測る画面に入った
            self.reset_measure(now)
            self.count = count
        if finished:
            if not self.finished:
                self.finished = True
                return "done"
            return out
        if count != self.count:
            if count > self.count and self.last_at is not None and self.count > 0:
                self.intervals.append((now - self.last_at) / max(1, count - self.count))
                self.intervals = self.intervals[-40:]
            self.count, self.last_at, self.stalled = count, now, False
            return out
        if not self.stalled and self.last_at is not None and now - self.last_at > stall_limit(self.intervals):
            self.stalled = True
            return out or "stall"
        return out
