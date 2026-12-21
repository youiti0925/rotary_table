"""通し測定の進行（CARTO の条件入れ→開始→起動の合図→機械の停止を読んで次へ）。画面は作らない。

機械の起動は、既定では人が押す。launch を渡したとき（画面でチェックを入れたときだけ）は、CARTO の準備が終わったあとにアプリが起動する。
"""
from __future__ import annotations

import time

from .carto_run import CartoError

LONG_STOP = 10.0              # これ以上のドウェルは「切り替えの停止」（ふだんは最長 5 秒）
DONE_TEXT = "テストを完了しました"
POINT_DWELL = 2.0             # これ以上のドウェルは測定点（行き過ぎの 0.5〜1 秒は数えない。測定点は 3.3 秒以上）
STALL_AFTER = 8.0             # 運転中で同じブロックのまま、これだけ経ったら「動かない理由」を機械の信号から探す
STALL_AGAIN = 30.0            # 理由を言ったあと、また言うまでの間隔
CHECK_AFTER = 3               # 測定点の停止がこの回数来たら、CARTO の表に値が入ったかを見る


class MachineWatch:
    """FOCAS の状態を読み、長い停止・プログラムの終わり・アラームを返す。"""

    def __init__(self, client, clock=time.monotonic, sleep=time.sleep, stall=None, say=None):
        self.client, self.clock, self.sleep = client, clock, sleep
        self.stall, self.say = stall, say        # stall: 「運転中なのに動かない」の理由を返す関数 () -> 文（無ければ ""）。say: 画面に出す

    def wait(self, *, stop_requested=lambda: False, start_limit=3600.0, skip_current=False,
             on_points=None):
        """戻り値 "switch"（長い停止に入った）／"end"（プログラムが終わった）。"""
        began = self.clock()
        dwell_from, ran = None, False
        old = skip_current          # 前の区切りの停止は数えない（その停止の中で次の条件を入れるため）
        points, counted = 0, False
        block = None
        still_since, told = None, None           # ブロックが進まない間の始まり／最後に理由を言った時刻
        while True:
            if stop_requested():
                raise CartoError("stopped", "中止しました")
            got = self.client.call("status")
            s = got.get("text", {})
            # ブロックが変わったら別の停止。0.5°などの短い移動は読みと読みのあいだに終わり、
            # ドウェルが続いているように見える（2026-12-18: ウォームを途中で「切り替え」と読んで止めた）
            blk = got.get("blk")
            if blk != block:
                block, dwell_from, counted = blk, None, False
                still_since = None
            now = self.clock()
            if self.stall and s.get("run") == "運転中" and s.get("motion") not in ("ドウェル", "ドゥエル"):
                still_since = still_since if still_since is not None else now
                if now - still_since >= STALL_AFTER and (told is None or now - told >= STALL_AGAIN):
                    told = now
                    try:
                        why = self.stall()
                    except Exception:
                        why = ""
                    if why and self.say:
                        self.say("★" + why)
            else:
                still_since = None
            if _trouble(s):
                # 1 回の読みだけでは止めない（2026-12-18: 機械にアラームが無いのに止まった）。何と出たかも言う
                self.sleep(0.5)
                s = self.client.call("status").get("text", {})
                if _trouble(s):
                    raise CartoError("machine", "機械がアラームか非常停止です（%s）" % _trouble(s))
                continue
            if s.get("run") == "運転中":
                ran = True
                if s.get("motion") in ("ドウェル", "ドゥエル"):
                    if not old:
                        dwell_from = dwell_from if dwell_from is not None else now
                        if on_points and not counted and now - dwell_from >= POINT_DWELL:
                            points, counted = points + 1, True
                            if points == CHECK_AFTER:
                                on_points()
                        if now - dwell_from >= LONG_STOP:
                            return "switch"
                else:
                    dwell_from, old, counted = None, False, False
            elif ran and s.get("run") == "リセット":
                return "end"
            elif not ran and now - began > start_limit:
                raise CartoError("not_started", "機械が起動されません")
            self.sleep(0.5)


def _trouble(s):
    """止めるべき状態を言葉で返す。無ければ ""。「電池低下」は警告なので止めない。"""
    bad = [v for v, ok in ((s.get("alarm"), ("なし", "電池低下")), (s.get("emergency"), ("なし",)))
           if v not in (None, "") + ok]
    return "・".join(bad)


def run_all(capture, watch, sections, titles, *, say=lambda text: None, stop_requested=lambda: False,
            launch=None):
    """sections を順に測って保存する。戻り値は保存した題名の一覧。

    失敗は CartoError（kind と人への案内）。そこまでに保存した分は CARTO に残る。
    """
    saved = []
    t_done = None
    for i, (c, title) in enumerate(zip(sections, titles)):
        say(f"{title}: CARTO に条件を入れています")
        capture.set_targets(c)
        capture.set_tolerance(c)
        capture.start()
        if (capture.status() or {}).get("xr20") == "ローバッテリ":
            say("XR20 の電池が少なくなっています。途中で切れると測り直しです")
        empty = _table(capture)                          # 値が入る前の CARTO の表
        capture.release()
        if t_done is not None:                           # 前の区切りが終わってから、次の準備ができるまで（切り替えの待ち 150 秒を詰める材料）
            say(f"{title}: 切り替えの準備にかかった時間 {time.monotonic() - t_done:.0f} 秒（機械の停止はこの間に終わらせる）")
        try:
            got = _measure(capture, watch, i, title, say, stop_requested, empty, c,
                           launch=launch if i == 0 else None)
        except CartoError as e:
            if e.kind != "machine" or DONE_TEXT not in (capture.status() or {}).get("state", ""):
                capture.abort()                          # 起動待ちのまま残すと、次の開始が押せない
                raise
            # 点は全部取れている（2026-12-18: 70点そろったあとにアラームの扱いになり、保存されずに止まった）
            say(f"★{title}: 測り終わったあとに機械がアラームか非常停止になりました。結果は保存します")
            capture.save(title)
            capture.release()
            saved.append(title)
            say(f"{title}: 保存しました")
            if i + 1 < len(sections):
                raise
            return saved
        t_done = time.monotonic()
        capture.save(title)
        capture.release()
        saved.append(title)
        say(f"{title}: 保存しました")
        if got == "end" and i + 1 < len(sections):
            raise CartoError("short_program", "機械のプログラムが途中で終わりました")
    return saved


def _table(capture):
    try:
        return capture.table()
    except Exception:                                    # 読めないときは点の見張りをしないだけ
        return None


def _measure(capture, watch, i, title, say, stop_requested, empty=None, c=None, launch=None):
    """launch: CARTO の準備（条件入れ・開始・解除）が終わったあとに機械を起動する関数 () -> (成功か, 一言)。
    失敗したら起動待ちには進まない（機械が起動していないので待っても来ない）。無ければ今までどおり人が押す。"""
    if i == 0 and launch is not None:
        say("CARTO の準備ができました。アプリが機械を起動します")
        ok, msg = launch()
        say(("起動: " if ok else "★起動できませんでした: ") + msg)
        if not ok:
            raise CartoError("launch", "アプリが機械を起動できませんでした: " + msg)
    else:
        say("機械の起動ボタンを押してください" if i == 0 else f"{title}: 測っています")

    def on_points():
        if empty and _table(capture) == empty:
            say(f"★{title}: CARTO の表に点が入っていないようです。公差（今 {c.tolerance:g}°）とレーザーを CARTO の画面で確かめてください")

    got = watch.wait(stop_requested=stop_requested, skip_current=i > 0, on_points=on_points)
    capture.wait_state(DONE_TEXT, timeout=30)            # 点が取れていなければここで失敗が分かる
    return got
