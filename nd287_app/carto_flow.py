"""通し測定の進行（CARTO の条件入れ→開始→起動の合図→機械の停止を読んで次へ）。画面は作らない。

機械の起動は、既定では人が押す。launch を渡したとき（画面でチェックを入れたときだけ）は、CARTO の準備が終わったあとにアプリが起動する。
"""
from __future__ import annotations

import time

from .carto_run import CartoError, classify, light_good

LONG_STOP = 10.0              # これ以上のドウェルは「切り替えの停止」（ふだんは最長 5 秒）
DONE_TEXT = "テストを完了しました"
POINT_DWELL = 1.5             # これ以上のドウェルは測定点（行き過ぎの 0.5〜1 秒は数えない。測定点は 2.2 秒以上）
STALL_AFTER = 8.0             # 運転中で同じブロックのまま、これだけ経ったら「動かない理由」を機械の信号から探す
STALL_AGAIN = 30.0            # 理由を言ったあと、また言うまでの間隔
CHECK_AFTER = 3               # 測定点の停止がこの回数来たら、CARTO の表に値が入ったかを見る
M00_TOL = 0.05                # M00 で止まっているはずの角度と、機械の位置の差の許す範囲[°]
STOP_TELL = 20.0              # 区切りでない止まりを画面に出すまで（と、出し直すまで）の秒数
STOP_POINTS_LOST = 30.0       # M00 の角度で止まったのに CARTO が測り終えないのを、点の欠けとみなすまでの秒数
STOP_CONFIRM = 2              # 停止がこの回数続けて読めたら区切り（ブロックの合間の一瞬の読みを除く）


def at_angle(pos, expect, tol=M00_TOL):
    """機械の位置が、止まるはずの角度と合っているか（360° の違いは同じ角度）。読めなければ False。"""
    if pos is None or expect is None:
        return False
    d = (float(pos) - float(expect)) % 360.0
    return min(d, 360.0 - d) <= tol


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

    stop_at = None               # M00 のプログラム: この区切りの後の M00 で止まるはずの角度[°]。あれば「停止」が区切り（長い停止は見ない）

    split = False                # 段ごとに別のプログラム: 区切りは「停止」でなく、プログラムの終わり（リセット）。stop_at の角度で終わったときだけ

    def wait(self, *, stop_requested=lambda: False, start_limit=3600.0, skip_current=False,
             on_points=None, first=None, on_tick=None, done=None):
        """戻り値 "switch"（長い停止・M00 に入った）／"end"（プログラムが終わった）。
        done: CARTO が測り終えたかを返す関数（M00 のプログラムだけ）。偽のあいだは区切りにしない。"""
        began = self.clock()
        dwell_from, ran = None, False
        old = skip_current          # 前の区切りの停止は数えない（その停止の中で次の条件を入れるため）
        stops, stop_from, told_stop = 0, None, None
        m00 = self.stop_at is not None
        if not old and not m00:                 # 見張りを始めた時に、もう開始角で待っている（1本のプログラムを先に起動した通し）なら、その待ちは数えない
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
                stops, stop_from = 0, None
                if s.get("motion") in ("ドウェル", "ドゥエル"):
                    if not old:
                        dwell_from = dwell_from if dwell_from is not None else now
                        if on_points and not counted and now - dwell_from >= POINT_DWELL:
                            points, counted = points + 1, True
                            if points == 1 and first is not None:
                                self._check_first(first)
                            if points == CHECK_AFTER:
                                on_points()
                        if not m00 and now - dwell_from >= LONG_STOP:      # M00 のプログラムに長い停止は無い（読みがつながって見えても区切りにしない）
                            return "switch"
                else:
                    dwell_from, old, counted = None, False, False
            elif ran and s.get("run") == "リセット":
                if not self.split or not m00:
                    return "end"
                # 段のプログラムが終わった。人のリセットと取り違えないよう、着くはずの角度にいて、CARTO が測り終えている時だけ次へ進む
                if not at_angle(self.machine_position(), self.stop_at):
                    raise CartoError("machine", "機械のプログラムが、段の終わりの角度でない所で終わりました（リセットされたようです）。次の段は起動しません")
                stops += 1
                stop_from = now if stop_from is None else stop_from
                if stops >= STOP_CONFIRM and (done is None or done()):
                    return "switch"
                if now - stop_from >= STOP_POINTS_LOST:
                    raise CartoError("points", "機械はこの段を終えましたが、CARTO が測り終えていません（点が欠けたようです）")
            elif m00 and s.get("run") in ("停止", "一時停止"):
                if not self.split and s.get("run") == "停止" and at_angle(self.machine_position(), self.stop_at):
                    stops += 1
                    stop_from = now if stop_from is None else stop_from
                    if stops >= STOP_CONFIRM and (done is None or done()):
                        return "switch"
                    if now - stop_from >= STOP_POINTS_LOST:
                        raise CartoError("points", "機械は次の段の手前（M00）で止まりましたが、CARTO が測り終えていません（点が欠けたようです）")
                else:                                   # 送り停止・途中の止まり。アプリは起動の信号を入れない
                    stops, stop_from = 0, None
                    if told_stop is None or now - told_stop >= STOP_TELL:
                        told_stop = now
                        if self.say:
                            self.say(f"★機械が測定の途中で止まっています（{s.get('run')}）。送り停止・シングルブロックを確かめて、"
                                     "機械の起動ボタンを押してください（アプリは起動の信号を入れません）")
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


LATE_LEAD = 45.0          # 準備が間に合わない知らせを出す、ドゥエルの終わりより前の秒数（ドゥエルの始まりが保存の終わりより約19秒早い分＋余裕）


class NoMachineWatch:
    """機械につながない通し（オークマ・ブラザー等。2026-12-23 ゆうさん「ブラザーとかオークマだとプログラム送れない」）。
    機械の状態は読めないので、段の終わりは CARTO の表示「テストを完了しました」で決める。人が機械を起動し、
    ホイール→ウォーム→再現の間は機械がドゥエルで待つ（そのあいだにアプリが次の条件を CARTO へ入れる）。
    MachineWatch と同じ口（wait・in_dwell・machine_position・属性）だけを持つ。"""

    axis = ""
    origin = 0.0
    stop_at = None
    split = False
    first_tolerance = 0.3
    overrun_deg = None               # 窓の行き過ぎの量（_measure が入れる）。最初の動きがこれより小さければ向きを判断しない
    expect_negative_first = None     # 最初の動き（行き過ぎ）が - 側のはずか。_measure が段の条件から決める（None は見ない）
    ask_each = False              # True: 段ごとに「起動ボタンを押してください」を出す（段だけの本体で1つずつ測り直す時）
    start_note = None             # 段の番号 -> 合図に添える文（例「（プログラムは O7922 のウォームだけ）」）

    def __init__(self, capture, clock=time.monotonic, sleep=time.sleep, say=None):
        self.capture, self.clock, self.sleep, self.say = capture, clock, sleep, say

    def in_dwell(self):
        return None, None

    def machine_position(self):
        return None

    def _read_angle(self):
        """大きい角度の表示（pos）。キャリブレーション中などに、機械が止まったままでも飛ぶ。向きの判断には使わず、記録だけに使う。"""
        try:
            from . import carto_read
            return carto_read.parse_angle(self.capture.angle_text())
        except Exception:
            return None

    def _read_xr(self):
        """XR20 の読み。機械が実際に動くと追って変わる。符号は、機械が + へ1°進むと xr が約 -1°（3台目 13:28:31 の実測）。読めなければ None。"""
        try:
            from . import carto_read
            return carto_read.parse_angle(self.capture.xr_text())
        except Exception:
            return None

    def _check_angle(self, first):
        """準備が済んだ時点で、XR20 の角度が最初のターゲットから 0.1° 以上ずれていたら、機械が動く前に知らせる
        （動きは相対なので、ずれたまま始まると最初の点を外す。2026-12-24 ウォーム「最初のターゲットを外しました」。ずれが原因かは未確認）。"""
        if first is None or not self.say:
            return
        try:
            from . import carto_read
            ang = carto_read.parse_angle(self.capture.angle_text())
        except Exception:
            return
        if ang is not None and abs(ang - float(first)) > 0.1:
            self.say(f"★XR20 の角度が {ang:g}° です。最初のターゲット {float(first):g}° から {abs(ang - float(first)):.3f}° ずれています。"
                     "このまま動かすと最初の点を外す恐れがあります。機械を動かす前に、手で 0° 付近（±0.05°）に合わせてください")

    def _table(self):
        try:
            return self.capture.table()
        except Exception:
            return None

    def wait(self, *, stop_requested=lambda: False, start_limit=3600.0, skip_current=False,
             on_points=None, first=None, on_tick=None, done=None):
        """戻り値は常に "switch"（CARTO が測り終えた）。機械が起動されない・測れない時は、start_limit 秒で CartoError。"""
        began = self.clock()
        told = None
        self._check_angle(first)
        a0 = self._read_xr()                                  # 向きの判断は XR20 の読みで（pos は止まった機械でも飛ぶ）
        p0 = self._read_angle()
        t_prev = self.clock()
        dir_done = False
        trail, trail_told = [] if a0 is None else [(0.0, a0, p0)], False      # 動き出しの角度の読み（記録に1行だけ残す。2026-12-24 261700 の見間違いの調べ用）
        base = self._table()                 # 点が入る前の CARTO の表。変われば点が取れている（状態の文では分からない。2026-12-24 オークマ）
        while True:
            if stop_requested():
                raise CartoError("stopped", "中止しました")
            st = ""
            try:
                st = (self.capture.status() or {}).get("state") or ""
            except Exception:
                pass
            if DONE_TEXT in st:
                return "switch"
            try:
                bad = classify(**(self.capture.status() or {}))
            except Exception:
                bad = None
            if bad and bad[0] in ("failed", "data_loss"):
                return "switch"           # CARTO が失敗した: 機械は読めないので終わりが来ない。呼んだ側の wait_state が失敗として止める
            if not dir_done and a0 is not None and self.say:
                a = self._read_xr()
                p_now = self._read_angle()
                t_now = self.clock()
                gap, t_prev = t_now - t_prev, t_now
                if a is not None and not trail_told:
                    trail.append((t_now - began, a, p_now))
                if a is not None and abs(a - a0) > 1.0:
                    dir_done = True
                    first_move = -(a - a0)                            # 機械の向きに直す（xr は機械と逆符号）
                    expect_negative = getattr(self, "expect_negative_first", None)
                    # 見間違い防止（2026-12-24 261700 のウォーム: 読む間隔が空いて最初の -4° を見逃し、次の +1 の点を「逆向き」と出した）。
                    # 前の読みから 1.6 秒より空いた時は、その間の動きを見ていないので判断しない。動きが行き過ぎの量の 7 割より小さい時は
                    # 点から点への普通の動きなので判断しない。
                    over = getattr(self, "overrun_deg", None)
                    reliable = gap <= 1.6 and (over is None or abs(first_move) >= 0.7 * float(over))
                    if reliable and expect_negative is not None and (first_move < 0) != bool(expect_negative):
                        self.say("★動き出しの向きが逆です（最初の動きが " + ("+" if first_move > 0 else "-") + f"側、{abs(first_move):.1f}°。XR20 の読み {a0:+.2f}°→{a:+.2f}°）。"
                                 "行き過ぎ（オーバーラン）の向きが、CARTO の待つ向きと逆です。この段の頭の呼び出し"
                                 "（M98P7901 のはずが M98P7902 になっていないか）を、機械の画面で見てください")
            if self.say and trail and not trail_told and (dir_done or self.clock() - began >= 20.0):
                trail_told = True
                self.say("動き出しの角度の読み（起動を待ち始めてからの秒:XR20の読み/大きい角度の表示。1行だけ記録）: "
                         + " ".join(f"{t:.0f}s:{v:+.2f}/" + ("-.--" if q is None else f"{q:+.2f}") for t, v, q in trail[-20:]))
            tab = self._table()
            n_tab = table_points(tab)
            changed = tab is not None and tab != base
            if changed and not n_tab and not getattr(self, "_told_table", False) and self.say:
                self._told_table = True                  # 点は入ったのに数えられない: 表の並びを記録に残す（読み方を直す材料。2026-12-24）
                self.say("表の読み方が合っていません。表の文字: " + " | ".join(str(c) for c in list(tab)[:80]))
            if on_tick is not None:
                on_tick(n_tab or _count_in(st))
            now = self.clock()
            if now - began > start_limit:
                raise CartoError("not_started", "CARTO が測り終えません（機械が起動されていないか、点が取れていません）")
            if self.say and (told is None or now - told >= 60.0) and now - began >= 60.0 and "オーバーラン" in st and not changed:
                told = now
                self.say("★まだ点が取れていません。機械の起動ボタンを押したか、レーザーが戻っているかを見てください")
            self.sleep(1.0)


def table_points(cells):
    """CARTO の測定の表（文字の並び）から、取れた点の数。「ターゲット番号」の行の番号のうち、下の「CTC」の行に値がある最後のもの。
    表は右へ自動で送られるので、見えている分の最後の番号を使う。読めなければ 0（進みの目安だけ。止める判断には使わない）。
    実機の並び順は未確認: 行ごとに並んでいる前提（2026-12-24 の画面写真の表の形から）。"""
    if not cells:
        return 0
    import re
    t = [str(c).strip() for c in cells]
    # 実機の表（2026-12-24 会社PCで読んだ事実）: 列＝1点ずつ。1点は4つの文字「実行番号・ターゲット番号・ターゲット(°)・CTC」の順。
    # 例 '1','22','210.00000','-67.9'。CTC が空の列は3つだけ。見えている列だけが返る。点の番号の最大（CTC のある列）を数にする
    best = 0
    for i in range(len(t) - 2):
        if re.fullmatch(r"\d+", t[i]) and re.fullmatch(r"\d+", t[i + 1]) and re.fullmatch(r"-?\d+\.\d{5}", t[i + 2]) \
                and i + 3 < len(t) and re.fullmatch(r"-?\d+\.\d+", t[i + 3]):
            best = max(best, int(t[i + 1]))
    if best:
        return best
    try:
        i = next(k for k, c in enumerate(t) if c.startswith("ターゲット番号"))
        j = next(k for k, c in enumerate(t) if c.startswith("CTC"))
    except StopIteration:
        return 0
    nums = []
    for c in t[i + 1:]:
        if re.fullmatch(r"\d+", c):
            nums.append(int(c))
        else:
            break
    vals = []
    for c in t[j + 1:]:
        if re.fullmatch(r"-?\d+(\.\d+)?", c):
            vals.append(c)
        else:
            break
    if not nums or not vals:
        return 0
    return nums[min(len(vals), len(nums)) - 1]


def _count_in(state):
    """CARTO の状態表示に「12/40」のような数があれば、その前の数（点数）。無ければ 0（実機の表示は未確認なので進みの目安だけ）。"""
    import re
    m = re.search(r"(\d+)\s*/\s*\d+", state or "")
    return int(m.group(1)) if m else 0


def _trouble(s):
    """止めるべき状態を言葉で返す。無ければ ""。「電池低下」は警告、「書込許可のみ」は故障ではないので止めない。"""
    bad = [v for v, ok in ((s.get("alarm"), ("なし", "電池低下", "書込許可のみ（SW0100）")), (s.get("emergency"), ("なし",)))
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
            launch=None, guard=False, events=None, progress=None, read_section=None, resume=None, stops=None, switch_s=None):
    """sections を順に測って保存する。戻り値は保存した題名の一覧。

    失敗は CartoError（kind と人への案内）。そこまでに保存した分は CARTO に残る。
    read_section(i, c, title, on_count, start): 条件の read が立っている段（0.002°のウォーム）を、CARTO の取得を使わず画面の角度を
    読んで測り、保存する関数。start() は、最初の段のときに機械を起動する（後の段では何もしない）。
    resume(角度) -> (成功か, 一言): 切り替えが M00 のプログラム。CARTO の準備のあと、M00 で止まっている機械を再開する。
    stops: M00 ごとの止まるはずの角度（carto_nc.m00_positions）。傾斜（guard）は開始角の M00 が先頭にある。
    """
    stops = list(stops or []) if resume is not None else []
    lead = 1 if guard and stops else 0                # 傾斜: 1段目の前の M00

    def restart(i):
        """i 段目の前の M00 から再開する（M00 の無い段は None）。"""
        k = i - 1 + lead
        if resume is None or not 0 <= k < len(stops):
            return None
        return lambda: _resume(resume, stops[k], say)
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
            if resume is not None and watch is not None:
                watch.stop_at = None                      # 読み取りの段は、停止の長さで読む（区切りは次の M00）
            read_section(i, c, title, lambda n, i=i, c=c: note(i, "points", n, point_total(c)),
                         restart(i) or ((lambda: _launch(launch, say)) if i == 0 else (lambda: None)))
            t_done = time.monotonic()
            saved.append(title)
            note(i, "done", 0, None)
            say(f"{title}: 保存しました")
            continue
        say(f"{title}: CARTO に条件を入れています")
        if i == 0 and not guard and hasattr(capture, "recover_home"):                         # 前に止めたテストが実行中のまま残っていると条件が入らない（傾斜は align_single で済み）
            capture.recover_home(say)
        told_late = []
        try:
            from . import carto_run as _cr
            del _cr.OPS[:]                               # この準備の内訳だけを数える
        except Exception:
            _cr = None

        def late():
            """機械がドゥエルで待つ形（つながない通し）: 前の段の保存の終わりから、ドゥエルの終わりまでが近いのに準備が終わっていなければ、機械が動く前に知らせる。
            ドゥエルの始まりは保存の終わりより約19秒早い（2026-12-24 11:31 の記録から）ので、その分と余裕を引いて知らせる。"""
            if switch_s and t_done is not None and not told_late and time.monotonic() - t_done > float(switch_s) - LATE_LEAD:
                told_late.append(1)
                say("★準備が間に合いません。機械がもうすぐ動き出します。機械を送り停止（フィードホールド）にして、アプリの準備が終わるのを待ってください")
        try:
            late()
            capture.set_targets(c)
            late()
            capture.set_tolerance(c)
            late()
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
        if told_late:
            say("準備ができました。機械の送り停止を解除してください")
        if guard:
            _guard_armed_before_motion(watch, title, say)
        k = i + lead                                      # この段の後の M00。最後の段の後には無い（リセットで終わる）
        if watch is not None:
            watch.stop_at = None if resume is None or not stops else (stops[k] if k < len(stops) else stops[-1])
            if watch.stop_at is not None and k >= len(stops) and getattr(watch, "split", False):
                watch.stop_at = None                         # 段ごとに分けた形の最後の段: ふつうの終わり（リセット）を待つ
        if t_done is not None:                           # 前の区切りが終わってから、次の準備ができるまで（切り替えの待ち 150 秒を詰める材料）
            say(f"{title}: 切り替えの準備にかかった時間 {time.monotonic() - t_done:.0f} 秒（機械の停止はこの間に終わらせる）")
            try:
                line = _cr.ops_summary() if _cr is not None else ""
                if line:
                    say(f"{title}: 準備の内訳 {line}")
            except Exception:
                pass
        try:
            got = _measure(capture, watch, i, title, say, stop_requested, empty, c,
                           launch=launch if i == 0 else None, events=events, started=guard,
                           restart=restart(i), m00=resume is not None,
                           on_count=lambda n, i=i, c=c: note(i, "points", n, point_total(c)))
        except Exception as e:                           # 機械との通信の失敗なども含めて、CARTO に実行中のテストを残さない
            if getattr(e, "kind", "") != "machine" or DONE_TEXT not in (capture.status() or {}).get("state", ""):
                try:
                    capture.abort()                      # 起動待ちのまま残すと、次の開始が押せない
                except Exception as e2:
                    say(f"★CARTO の測定を終わらせられませんでした（{e2}）。次に始めるとき、アプリがもう一度終わらせます")
                try:                                     # 止めた測定が未保存のままだと、次に条件の欄が押せない（2026-12-24）。名前を分けて保存しておく
                    if hasattr(capture, "keep_stopped_data") and capture.keep_stopped_data():
                        say("止めた測定は、名前を分けて CARTO に保存しました（途中停止_…）")
                except Exception as e3:
                    say(f"★止めた測定を保存できませんでした（{e3}）。次に始めるとき、アプリがもう一度保存します")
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


def start_error(kind, text, msg):
    """起動できなかった時の CartoError。始まったか分からない時は kind="unsure"（呼ぶ側は、自動で続けず、止めて知らせる）。"""
    from . import experiment_ops
    return CartoError("unsure" if experiment_ops.is_unsure(msg) else kind, text + msg)


def _launch(launch, say):
    """機械を起動する（launch が無ければ、人に起動ボタンを頼む）。起動できなければ CartoError。"""
    if launch is None:
        say("機械の起動ボタンを押してください")
        return
    say("準備ができました。アプリが機械を起動します")
    ok, msg = launch()
    say(("起動: " if ok else "★起動できませんでした: ") + msg)
    if not ok:
        raise start_error("launch", "アプリが機械を起動できませんでした: ", msg)


def _resume(resume, angle, say):
    say("CARTO の準備ができました。止まって待っている機械の続きを、アプリが起動します")
    ok, msg = resume(angle)
    say(("再開: " if ok else "★再開できませんでした: ") + msg)
    if not ok:
        raise start_error("resume", "段と段のあいだで、機械の続きを起動できませんでした: ", msg)


LASER_HOLD_S = 10.0        # 光が弱いままこの秒数たったら「止める手順」を出す（一瞬で戻る間は、そのまま続けてよい）


class LaserWeak:
    """測定中にレーザーの光が弱くなった・戻ったを見て、人への案内を say で出し、時刻・角度・点を events に残す
    （2026-12-24 ゆうさん「レーザーが一瞬弱くて画面赤。赤くなったらどうした方がいいか画面に出して」）。
    窓は出さない。案内の文は、アプリが失敗した時に出している手順（機械を止める→始めた角度へ戻す→レーザーを合わせ直す→失敗した段から測り直す）と同じ。"""

    def __init__(self, capture, title, say, events):
        self.capture, self.title, self.say, self.events = capture, title, say, events
        self.since = None
        self.angle = None
        self.point = 0
        self.rec = None
        self.hold_told = False

    def _angle(self):
        try:
            from . import carto_read
            return carto_read.parse_angle(self.capture.angle_text())
        except Exception:
            return None

    @staticmethod
    def _deg(a):
        return f"{a:g}°付近" if a is not None else "角度は読めませんでした"

    LOW_RATIO = 0.6            # 光の強さが、ふだんの値のこの割合より下がったら「弱い」（弱い時の値はまだ実機で取れていない。仮の目安）
    BASE_MIN = 8               # ふだんの値を決めるのに要る読みの数

    def _strength(self):
        try:
            v = self.capture.signal_strength()
            return None if v is None else float(v)
        except Exception:
            return None

    def update(self, st, points, now):
        laser = (st or {}).get("laser", "")
        weak = bool(laser) and not light_good(laser)
        s = self._strength()
        base = None
        if s is not None:
            hist = self.__dict__.setdefault("_hist", [])
            if len(hist) >= self.BASE_MIN:
                base = sorted(hist)[len(hist) // 2]
                if s < base * self.LOW_RATIO:
                    weak = True
                    laser = laser if laser and not light_good(laser) else f"光の強さ {s:g}（ふだん {base:g}）"
            if not weak:
                hist.append(s)
                del hist[:-30]
        if weak and self.since is None:
            self.since, self.angle, self.point, self.hold_told = now, self._angle(), points, False
            self.rec = {"title": self.title, "point": points, "kind": "laser_weak", "text": laser, "angle": self.angle,
                        "at": time.strftime("%H:%M:%S"), "seconds": 0.0}
            if self.events is not None:
                self.events.append(self.rec)
            self.say(f"★レーザーの光が弱くなりました（{laser}）。{self._deg(self.angle)}・{points}点目付近・{self.rec['at']}。"
                     "一瞬で戻れば、そのまま続けてよい（何もしないでください）")
        elif weak:
            self.rec["seconds"] = now - self.since
            if not self.hold_told and now - self.since >= LASER_HOLD_S:
                self.hold_told = True
                self.say(f"★レーザーの光が戻りません（{self._deg(self.angle)}）。1. 機械を止める（リセット）　2. テーブルを始めた角度へ戻す　"
                         f"3. レーザーを合わせ直す　4.「失敗した段だけやり直す」で、{self.title.rsplit('_', 1)[-1]}を測り直す（保存済みの段は測り直しません）")
        elif self.since is not None:
            secs = now - self.since
            self.rec["seconds"] = secs
            self.since = None
            if self.hold_told:
                self.say(f"光が戻りました（{secs:.0f}秒）。ただし、{self._deg(self.angle)}の点は取れていない恐れがあります。結果を見て判断します")
            else:
                self.say(f"光が戻りました（{secs:.0f}秒）。そのまま続けてよい。{self._deg(self.angle)}の点は、測り終わってから前後と比べて確かめます")


def jump_at(targets, devs, angle, window=1):
    """レーザーが弱くなった角度の点が、前後の点から飛んでいないか。戻り (点の角度, 飛び[秒], 目安[秒], 飛んでいるか)。比べられなければ None。
    飛び＝その点の偏差と、前後の点の偏差の平均との差。目安＝全体の隣り合う点の差の中央値の3倍（下限1秒）。"""
    try:
        import numpy as np
        t = np.asarray(targets, dtype=float)
        d = np.asarray(devs, dtype=float)
    except Exception:
        return None
    if len(t) < 5 or len(t) != len(d) or angle is None:
        return None
    diff = (t - angle + 180.0) % 360.0 - 180.0
    i = int(np.argmin(np.abs(diff)))
    if i - window < 0 or i + window >= len(t):
        return None
    jump = abs(float(d[i] - (d[i - window] + d[i + window]) / 2.0))
    step = np.abs(np.diff(d))
    ref = max(3.0 * float(np.median(step)), 1.0)
    return float(t[i]), jump, ref, bool(jump > ref)


def _measure(capture, watch, i, title, say, stop_requested, empty=None, c=None, launch=None, events=None, started=False, on_count=None,
             restart=None, m00=False):
    """launch: CARTO の準備（条件入れ・開始・解除）が終わったあとに機械を起動する関数 () -> (成功か, 一言)。
    失敗したら起動待ちには進まない（機械が起動していないので待っても来ない）。無ければ今までどおり人が押す。"""
    if restart is not None:                               # 切り替えが M00: 準備ができたので続きを始める
        restart()
    elif i == 0 and launch is not None:
        say("CARTO の準備ができました。アプリが機械を起動します")
        ok, msg = launch()
        say(("起動: " if ok else "★起動できませんでした: ") + msg)
        if not ok:
            raise start_error("launch", "アプリが機械を起動できませんでした: ", msg)
    else:
        if i == 0 and started:
            say("機械は先に起動してあります。CARTO の測定の合図を待っています")
        else:
            ask = i == 0 or getattr(watch, "ask_each", False)         # つながない測り直しは、段ごとに人が起動する
            note = getattr(watch, "start_note", None)
            say(("機械の起動ボタンを押してください" + (note(i) if note else "")) if ask else f"{title}: 測っています")

    def on_points():
        if empty and _table(capture) == empty:
            say(f"★{title}: CARTO の表に点が入っていないようです。公差（今 {c.tolerance:g}°）とレーザーを CARTO の画面で確かめてください")

    seen, last = set(), [0.0]
    lw = LaserWeak(capture, title, say, events)

    def on_tick(points):
        """測っているあいだ、1秒ごとに CARTO の表示を読む。光が弱くなった・戻ったを記録して知らせる（毎秒）。
        光線遮断・Data loss・失敗は2秒ごとに、出た段とその点を記録する（止めはしない）。"""
        if on_count is not None:
            on_count(points)
        now = time.monotonic()
        if now - last[0] < 1.0:
            return
        last[0] = now
        try:
            st = capture.status()
        except Exception:
            return
        try:
            bad = classify(**st)
        except Exception:
            bad = None
        if bad and (bad[0], title) not in seen:
            seen.add((bad[0], title))
            if events is not None:
                events.append({"title": title, "point": points, "kind": bad[0], "text": bad[1], "at": time.strftime("%H:%M:%S")})
            say(f"★{title}: {points} 点目の付近で CARTO が「{bad[1]}」と表示しました（記録しました）")
        lw.update(st, points, now)

    if hasattr(watch, "expect_negative_first") and c is not None:
        watch.expect_negative_first = c.last >= c.first          # 行き過ぎは最初のターゲットの手前（- 側）から入る
        watch.overrun_deg = abs(float(getattr(c, "overrun", 0) or 0)) or None
    extra = {"done": lambda: DONE_TEXT in ((capture.status() or {}).get("state") or "")} if m00 else {}
    got = watch.wait(stop_requested=stop_requested, skip_current=i > 0 and not m00, on_points=on_points, on_tick=on_tick, **extra,
                     first=(c.first if c is not None and c.sequence != "pendulum" else None))
    capture.wait_state(DONE_TEXT, timeout=30)            # 点が取れていなければここで失敗が分かる
    return got
