"""通し測定の進行（CARTO の条件入れ→開始→起動の合図→機械の停止を読んで次へ）。画面は作らない。

機械の起動は、既定では人が押す。launch を渡したとき（画面でチェックを入れたときだけ）は、CARTO の準備が終わったあとにアプリが起動する。
"""
from __future__ import annotations

import time

from .carto_run import CartoError, classify

LONG_STOP = 10.0              # これ以上のドウェルは「切り替えの停止」（ふだんは最長 5 秒）
DONE_TEXT = "テストを完了しました"
POINT_DWELL = 1.5             # これ以上のドウェルは測定点（行き過ぎの 0.5〜1 秒は数えない。測定点は 2.2 秒以上）
STALL_AFTER = 8.0             # 運転中で同じブロックのまま、これだけ経ったら「動かない理由」を機械の信号から探す
STALL_AGAIN = 30.0            # 理由を言ったあと、また言うまでの間隔
CHECK_AFTER = 3               # 測定点の停止がこの回数来たら、CARTO の表に値が入ったかを見る


class MachineWatch:
    """FOCAS の状態を読み、長い停止・プログラムの終わり・アラームを返す。"""

    def __init__(self, client, clock=time.monotonic, sleep=time.sleep, stall=None, say=None):
        self.client, self.clock, self.sleep = client, clock, sleep
        self.stall, self.say = stall, say        # stall: 「運転中なのに動かない」の理由を返す関数 () -> 文（無ければ ""）。say: 画面に出す

    axis = ""                       # 傾斜・回転の軸の文字。あれば最初の測定点で機械の位置を読んで確かめる
    origin = 0.0                    # 測定の 0° にした機械の位置[°]（「今の位置から測る」のとき。ふだんは 0）
    first_tolerance = 0.3           # 最初の測定点で、機械の位置と CARTO の最初のターゲットの差がこれより大きければ知らせる[°]

    def in_dwell(self):
        """機械が運転中でドウェル（G04）の最中か。(運転中か, ドウェルか)。読めなければ (None, None)。"""
        try:
            s = self.client.call("status").get("text", {})
        except Exception:
            return None, None
        running = s.get("run") == "運転中"
        return running, running and s.get("motion") in ("ドウェル", "ドゥエル")

    def machine_position(self):
        if not self.axis:
            return None
        try:
            v = (self.client.call("position", {"axis": self.axis, "kind": "absolute"}) or {}).get("value", {}).get(self.axis)
            return None if v is None else float(v) - self.origin
        except Exception:
            return None

    def wait(self, *, stop_requested=lambda: False, start_limit=3600.0, skip_current=False,
             on_points=None, first=None, on_tick=None):
        """戻り値 "switch"（長い停止に入った）／"end"（プログラムが終わった）。"""
        began = self.clock()
        dwell_from, ran = None, False
        old = skip_current          # 前の区切りの停止は数えない（その停止の中で次の条件を入れるため）
        if not old:                 # 見張りを始めた時に、もう開始角で待っている（1本のプログラムを先に起動した通し）なら、その待ちは数えない
            try:                    # （2026-12-21 18号機: 開始角の長い待ちを「切り替え」と読んで、1点も取らずに止まった）
                t0 = self.client.call("status").get("text", {})
                old = t0.get("run") == "運転中" and t0.get("motion") in ("ドウェル", "ドゥエル")
            except Exception:
                pass
        points, counted = 0, False
        block = None
        still_since, told = None, None           # ブロックが進まない間の始まり／最後に理由を言った時刻
        while True:
            if stop_requested():
                raise CartoError("stopped", "中止しました")
            got = self.client.call("status")
            s = got.get("text", {})
            if on_tick is not None:
                on_tick(points)
            # ブロックが変わったら別の停止。0.5°などの短い移動は読みと読みのあいだに終わり、
            # ドウェルが続いているように見える（2026-12-18: ウォームを途中で「切り替え」と読んで止めた）
            blk = got.get("blk")
            if blk != block:
                if block is not None:            # 短い移動は読みの間に終わる。ブロックが進んだら、もう前の区切りの停止ではない（再現性の点が2つ少なく数えられた）
                    old = False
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
                            if points == 1 and first is not None:
                                self._check_first(first)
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


    def _check_first(self, first):
        """最初の測定点の停止で、機械の位置が CARTO の最初のターゲットと合っているかを見る（0.5° ずれたまま始まった件。2026-12-21 RT-283,F）。"""
        pos = self.machine_position()
        if pos is None or self.say is None:
            return
        if abs(pos - float(first)) > self.first_tolerance:
            self.say(f"★最初の測定点で、機械は {pos:g}° です（CARTO の最初のターゲットは {first:g}°）。"
                     f"{abs(pos - float(first)):.2f}° ずれています。CARTO の最初の点を確かめてください")
        else:
            self.say(f"最初の測定点: 機械 {pos:g}°（ターゲット {first:g}°）で合っています")


def _trouble(s):
    """止めるべき状態を言葉で返す。無ければ ""。「電池低下」は警告なので止めない。"""
    bad = [v for v, ok in ((s.get("alarm"), ("なし", "電池低下")), (s.get("emergency"), ("なし",)))
           if v not in (None, "") + ok]
    return "・".join(bad)


def point_total(c):
    """1つの段で取る点の数。往復で ターゲット数×2×回数（再現性も同じ: 1か所で 行き・戻り を回数ぶん。画面で進みが分かるように 2026-12-22 ゆうさん）。"""
    if c is None or not getattr(c, "targets", 0):
        return None
    return 2 * int(c.targets) * int(getattr(c, "runs", 1) or 1)


def repeat_place(c, n):
    """再現性の n 点目は、どの角度の何回目か。例「90° の 5/7回目」。まだ・再現性でないときは ""。"""
    if c is None or getattr(c, "sequence", "") != "pendulum" or n < 1:
        return ""
    i, k = divmod(min(n, point_total(c)) - 1, 2 * c.runs)
    angle = c.positions[i] if c.positions else c.first + i * c.interval
    return f"{angle:g}° の {k // 2 + 1}/{c.runs}回目"


def run_all(capture, watch, sections, titles, *, say=lambda text: None, stop_requested=lambda: False,
            launch=None, guard=False, events=None, progress=None, read_section=None):
    """sections を順に測って保存する。戻り値は保存した題名の一覧。

    失敗は CartoError（kind と人への案内）。そこまでに保存した分は CARTO に残る。
    read_section(i, c, title, on_count, start): 条件の read が立っている段（0.002°のウォーム）を、CARTO の取得を使わず画面の角度を
    読んで測り、保存する関数。start() は、最初の段のときに機械を起動する（後の段では何もしない）。
    """
    saved = []
    t_done = None
    note = progress or (lambda *a: None)          # 窓へ段の進みを知らせる口: note(段の番号, "start"|"points"|"done", 点数, 全部の点数 or None)
    for i, (c, title) in enumerate(zip(sections, titles)):
        note(i, "start", 0, point_total(c))
        if c.read:
            if i == 0 and hasattr(capture, "recover_home"):
                capture.recover_home(say)
            if i == 0:
                capture.reference()
            read_section(i, c, title, lambda n, i=i, c=c: note(i, "points", n, point_total(c)),
                         (lambda: _launch(launch, say)) if i == 0 else (lambda: None))
            t_done = time.monotonic()
            saved.append(title)
            note(i, "done", 0, None)
            say(f"{title}: 保存しました")
            continue
        say(f"{title}: CARTO に条件を入れています")
        if i == 0 and not guard and hasattr(capture, "recover_home"):                         # 前に止めたテストが実行中のまま残っていると条件が入らない（傾斜は align_single で済み）
            capture.recover_home(say)
        try:
            capture.set_targets(c)
            capture.set_tolerance(c)
            capture.start()
        except Exception:
            try:
                capture.abort()                          # 準備の途中で止まっても、実行中のテストを残さない
            except Exception:
                pass
            raise
        if (capture.status() or {}).get("xr20") == "ローバッテリ":
            say("XR20 の電池が少なくなっています。途中で切れると測り直しです")
        empty = _table(capture)                          # 値が入る前の CARTO の表
        capture.release()
        if hasattr(capture, "show"):
            capture.show()                               # 機械が動き出す時は CARTO の画面が前に見えている
        if guard:
            _guard_armed_before_motion(watch, title, say)
        if t_done is not None:                           # 前の区切りが終わってから、次の準備ができるまで（切り替えの待ち 150 秒を詰める材料）
            say(f"{title}: 切り替えの準備にかかった時間 {time.monotonic() - t_done:.0f} 秒（機械の停止はこの間に終わらせる）")
        try:
            got = _measure(capture, watch, i, title, say, stop_requested, empty, c,
                           launch=launch if i == 0 else None, events=events, started=guard,
                           on_count=lambda n, i=i, c=c: note(i, "points", n, point_total(c)))
        except Exception as e:                           # 機械との通信の失敗なども含めて、CARTO に実行中のテストを残さない
            if getattr(e, "kind", "") != "machine" or DONE_TEXT not in (capture.status() or {}).get("state", ""):
                try:
                    capture.abort()                      # 起動待ちのまま残すと、次の開始が押せない
                except Exception as e2:
                    say(f"★CARTO の測定を終わらせられませんでした（{e2}）。次に始めるとき、アプリがもう一度終わらせます")
                raise
            # 点は全部取れている（2026-12-18: 70点そろったあとにアラームの扱いになり、保存されずに止まった）
            say(f"★{title}: 測り終わったあとに機械がアラームか非常停止になりました。結果は保存します")
            capture.save(title)
            capture.release()
            saved.append(title)
            note(i, "done", 0, None)
            say(f"{title}: 保存しました")
            if i + 1 < len(sections):
                raise
            return saved
        t_done = time.monotonic()
        capture.save(title)
        capture.release()
        saved.append(title)
        note(i, "done", 0, None)
        say(f"{title}: 保存しました")
        if got == "end" and i + 1 < len(sections):
            raise CartoError("short_program", "機械のプログラムが途中で終わりました")
    return saved


def _guard_armed_before_motion(watch, title, say):
    """CARTO が「オーバーランを待っています」になった時点で、機械はまだ待ちのドウェルの中にいること。
    すでに動き出していたら、最初の点を CARTO が取りそこなう（ウォーム往路の最初の6点が 0.5° ずれた件）ので、測り直しにする。
    機械がまだ起動前（リセット）なら何もしない（人／アプリが CARTO の準備のあとに起動する）。"""
    check = getattr(watch, "in_dwell", None)
    if check is None:
        return
    running, dwell = check()
    if running and not dwell:
        raise CartoError("late", f"{title}: CARTO の準備が間に合わず、機械が先に動き出しました。"
                                 "測り直してください（切り替えの待ちを長くすると間に合います）")
    if running:
        say(f"{title}: CARTO が測定待ちになりました（機械はまだ待っています）")


def _table(capture):
    try:
        return capture.table()
    except Exception:                                    # 読めないときは点の見張りをしないだけ
        return None


def _launch(launch, say):
    """機械を起動する（launch が無ければ、人に起動ボタンを頼む）。起動できなければ CartoError。"""
    if launch is None:
        say("機械の起動ボタンを押してください")
        return
    say("準備ができました。アプリが機械を起動します")
    ok, msg = launch()
    say(("起動: " if ok else "★起動できませんでした: ") + msg)
    if not ok:
        raise CartoError("launch", "アプリが機械を起動できませんでした: " + msg)


def _measure(capture, watch, i, title, say, stop_requested, empty=None, c=None, launch=None, events=None, started=False, on_count=None):
    """launch: CARTO の準備（条件入れ・開始・解除）が終わったあとに機械を起動する関数 () -> (成功か, 一言)。
    失敗したら起動待ちには進まない（機械が起動していないので待っても来ない）。無ければ今までどおり人が押す。"""
    if i == 0 and launch is not None:
        say("CARTO の準備ができました。アプリが機械を起動します")
        ok, msg = launch()
        say(("起動: " if ok else "★起動できませんでした: ") + msg)
        if not ok:
            raise CartoError("launch", "アプリが機械を起動できませんでした: " + msg)
    else:
        if i == 0 and started:
            say("機械は先に起動してあります。CARTO の測定の合図を待っています")
        else:
            say("機械の起動ボタンを押してください" if i == 0 else f"{title}: 測っています")

    def on_points():
        if empty and _table(capture) == empty:
            say(f"★{title}: CARTO の表に点が入っていないようです。公差（今 {c.tolerance:g}°）とレーザーを CARTO の画面で確かめてください")

    seen, last = set(), [0.0]

    def on_tick(points):
        """測っているあいだ、2秒ごとに CARTO の表示（光線遮断・Data loss・失敗）を読み、出た段とその点を記録する（止めはしない）。"""
        if on_count is not None:
            on_count(points)
        now = time.monotonic()
        if now - last[0] < 2.0:
            return
        last[0] = now
        try:
            bad = classify(**capture.status())
        except Exception:
            return
        if bad and (bad[0], title) not in seen:
            seen.add((bad[0], title))
            if events is not None:
                events.append({"title": title, "point": points, "kind": bad[0], "text": bad[1], "at": time.strftime("%H:%M:%S")})
            say(f"★{title}: {points} 点目の付近で CARTO が「{bad[1]}」と表示しました（記録しました）")

    got = watch.wait(stop_requested=stop_requested, skip_current=i > 0, on_points=on_points, on_tick=on_tick,
                     first=(c.first if c is not None and c.sequence != "pendulum" else None))
    capture.wait_state(DONE_TEXT, timeout=30)            # 点が取れていなければここで失敗が分かる
    return got
