# -*- coding: utf-8 -*-
"""XR20 を、機械が動いたあとの角度へ、CARTO のジョグで追わせる（Qt・UIA なし。部品は呼ぶ側が渡す）。

2026-12-21 ゆうさん「-40°へ動いたあと XR20 をジョグで光に合わせるのに約10分かかった」→ アプリが自分で速く追う（目標1分以内）。
実機で測ったジョグの動き（CARTO のアライメント画面・ジョグ「大」）:
  ・1回押す＝0.5°（12-18）
  ・長押し: 0.4秒は動かず、そのあと 5°/秒、約3秒で 30〜38°/秒まで急に速くなる。離したあと 6〜9° 惰性（12-18）
  ・2026-12-21 実測: 3秒の長押しで -28.25° → -42.09°（動いた量 13.84°。惰性を含む。目標 -40° を約2°行き過ぎた）
動いた量は、長押しの秒数の2乗にほぼ比例する（k×秒²。k は 13.84÷3² ＝ 1.54）と置き、毎回の実測で k を直す。
長押しは 3 秒までにして（それ以上の動きは未測定）、足りなければ読み直して繰り返す。最後の 3° 以内は 1回 0.5° のジョグで寄せる。
**向きは決めつけない**（2026-12-21 ゆうさん「逆方向のある可能性」）:
  ① 最初に短く2回押して、カウンターが目標へ近づくか見る。遠ざかればジョグの向きを反転する。
  ② カウンターが目標に着いても信号が戻らないときは、カウンターが機械の角度と逆向きかもしれない→目標の符号を反転して1回だけやり直す。
**実機のジョグの部品は未確認**。
"""
import time

TAP_STEP = 0.5            # 1回押したときの角度[°]
HOLD_MAX = 3.0            # 長押しの上限[秒]（これ以上の動きは未測定）
HOLD_MIN = 0.8
K_START = 13.84 / 3.0 ** 2   # 動いた量[°] ≒ k × 秒²（2026-12-21 実測: 3秒で 13.84°）
MARGIN = 5.0              # 目標の手前で止めるつもりの余裕[°]（惰性は 6〜9°・実測の行き過ぎ約 2°。2026-12-21 光が通る所を行き過ぎたので広げた）
FINE_BAND = 6.0           # この角度以内は長押しせず 0.5° ずつ
TOLERANCE = 0.5
OK_WAIT = 3.0             # 着いてから信号が戻るのを待つ秒数


def wrap(err):
    """角度の差を -180〜180 に直す（XR20 のカウンターは 1周を超えて 458° などと数える。2026-12-21 18号機）。"""
    return (err + 180.0) % 360.0 - 180.0


def hold_for(distance, k=K_START, margin=MARGIN):
    """distance[°] 動くために長押しする秒数（惰性を含む実測のモデル）。足りなければ 0（押さない）。上限 HOLD_MAX。"""
    want = distance - margin
    if want <= 0:
        return 0.0
    h = (want / k) ** 0.5
    if h < HOLD_MIN:
        return 0.0
    return round(min(h, HOLD_MAX), 2)


def moved(hold, k=K_START):
    """長押し hold 秒で動く量[°]（モデル）。"""
    return k * hold * hold


SCAN = (0.5, -1.0, 1.5, -2.0, 2.5, -3.0)   # 着いても光が無いとき、目標のまわりを 0.5° ずつ左右に探す（相対の押す数）


OVER_TURN = 30.0          # 回した合計が「最初の差＋これ」を超えたら止める（2026-12-21 に2回、一周した）
OK_HOLD = 1.0             # 光がこの秒数続けて合っていたら終わり


def _log_hold(path, before, seconds, after, ok):
    if not path:
        return
    try:
        import csv
        import os
        new = not os.path.exists(path)
        with open(path, "a", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["時刻", "前のカウンター", "押した秒", "後のカウンター", "光"])
            w.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), f"{before:.2f}", f"{seconds:g}", "" if after is None else f"{after:.2f}",
                        "OK" if ok else ""])
    except OSError:
        pass


def follow(jog, target, *, say=lambda t: None, sleep=time.sleep, clock=time.monotonic, max_seconds=60.0,
           tolerance=TOLERANCE, stop_requested=lambda: False, base=None, approach_only=False, memory=None, log_path=""):
    """target[°] へ XR20 を寄せる。jog は read()（カウンター[°]。読めなければ None）・hold(sign, 秒)・tap(sign)・ok()（信号OKか）を持つ。
    approach_only: 機械がまだ動いているあいだの先回り（光は見ない。目標の近くまで行ったら戻る）。
    memory: 覚え書き（dict）。sign=ジョグの向き・ks=動く量の係数（直近5回）。うまくいった向きを次に最初に使う。
    戻り (寄せられたか, 最後の差[°], 秒)。寄せ切れなくても例外にはしない（呼ぶ側が手で合わせてもらう）。"""
    t0 = clock()
    if base is not None:                 # 0° で光が合った時のカウンターから、機械が動いた分だけずらす（2026-12-21 ゆうさん「40度カウンタ見て終わり、そこから光見て微調整」）
        target = float(base) + float(target)
    scanned = False
    mem = memory if memory is not None else {}
    sign = -1 if mem.get("sign") == -1 else 1          # ジョグ＋が、カウンターを増やす向きか（-1 なら反対）
    probed = mem.get("sign") in (1, -1)                # 覚えがあれば、確かめの2回押しは省く（違えば長押しのあとで反転する）
    flipped_target = False
    ks = sorted(float(v) for v in (mem.get("ks") or [])[-5:] if v)
    k = ks[len(ks) // 2] if ks else K_START
    turned, limit, previous = 0.0, None, None
    last_err = None
    arrived_at = None
    still = 0                  # 長押ししたのにカウンターが動かなかった回数（読みが更新されていない時）
    while clock() - t0 < max_seconds and not stop_requested():
        now = jog.read()
        if now is None:
            sleep(0.3)
            continue
        err = wrap(target - now)                             # カウンターは 360° を超えて数える → いちばん近い同じ向きへ
        last_err = err
        if limit is None:
            limit = abs(err) + OVER_TURN
        if previous is not None:
            turned += abs(wrap(now - previous))
        previous = now
        if turned > limit:
            say(f"★XR20 を {turned:.0f}° 回しても合いません（最初の差より回しすぎ）。止めます。手でジョグを合わせてください")
            return False, err, clock() - t0
        if approach_only:
            if abs(err) <= FINE_BAND:
                return False, err, clock() - t0
        elif jog.ok():                                       # 光が戻ったら、どこでもその場で止める（2026-12-21 ゆうさん「角度と光の量みてれば」）
            sleep(OK_HOLD)                                   # ただし通り過ぎる一瞬の光では終わらない（1秒続けて合っていること）
            if jog.ok():
                again = jog.read()
                mem["sign"] = sign
                return True, wrap(target - (now if again is None else again)), clock() - t0
        if abs(err) <= tolerance:
            arrived_at = arrived_at if arrived_at is not None else clock()
            if not scanned and clock() - arrived_at >= 1.0:   # 光を見ながら目標のまわりを少しずつ探す
                scanned = True
                say("目標の角度に着きました。光を見ながら少しずつ合わせます")
                for step in SCAN:
                    for _ in range(int(round(abs(step) / TAP_STEP))):
                        jog.tap(1 if step > 0 else -1)
                        sleep(0.3)
                        if jog.ok():
                            now2 = jog.read()
                            return True, (target - now2) if now2 is not None else 0.0, clock() - t0
                    if stop_requested():
                        break
                arrived_at = None
                continue
            if clock() - arrived_at >= OK_WAIT and not flipped_target:
                flipped_target = True                       # 着いたのに信号が戻らない: カウンターが機械と逆向きかもしれない
                target = (2 * float(base) - target) if base is not None else -target
                arrived_at, scanned = None, False
                limit = turned + abs(wrap(target - now)) + OVER_TURN      # 狙いが変わったので、回してよい量も数え直す
                say("カウンターが目標に着いても信号が戻りません。カウンターが逆向きかもしれないので、目標の符号を反転します")
            sleep(0.4)
            continue
        arrived_at = None
        direction = sign if err > 0 else -sign
        if not probed:                                       # ① 短く2回押して、近づくか確かめる（長押しの前に向きを決める）
            for _ in range(2):
                jog.tap(direction)
                sleep(0.25)
            sleep(0.4)
            after = jog.read()
            probed = True
            if after is not None and abs(after - now) >= 0.4:
                if abs(wrap(target - after)) > abs(err) + 0.2:     # 遠ざかった → ジョグの向きを反転
                    sign = -sign
                    say("ジョグの向きが逆でした。反転して続けます")
            continue
        if abs(err) > FINE_BAND:
            hold = hold_for(abs(err), k)
            if hold <= 0:
                jog.tap(direction)
            else:
                say(f"XR20 を {abs(err):.1f}° 追わせます（長押し {hold:.1f} 秒）")
                jog.hold(direction, hold)
            sleep(0.8)                                       # 惰性が止まってからカウンターを読む
            after = jog.read()
            if hold > 0:
                _log_hold(log_path, now, hold, after, jog.ok())
            if hold > 0 and after is not None and abs(wrap(after - now)) < 0.2:
                still += 1
                if still >= 3:                               # 回しても読みが変わらない: 読みが古いか、動いていない。回し続けて何周もしない
                    say("XR20 のカウンターが動きません（3回続けて変わらない）。止めます。画面のカウンターを確かめてください")
                    return False, last_err, clock() - t0
            else:
                still = 0
            if hold > 0 and after is not None and abs(after - now) > 1.0:
                k = 0.5 * k + 0.5 * (abs(after - now) / (hold * hold))     # 実測で k を直す
                mem["ks"] = (list(mem.get("ks") or []) + [round(abs(after - now) / (hold * hold), 3)])[-5:]
                moved = after - now
                if (moved > 0) != (err > 0) and abs(wrap(target - after)) > abs(wrap(target - now)) + 0.5:
                    sign = -sign                             # 長押しのあと目標から遠ざかった: 向きを反転（2026-12-21 18号機で 40° を通り過ぎて回り続けた）
                    say("ジョグで目標から遠ざかりました。向きを反転します")
        else:
            n = max(1, min(4, int(round(abs(err) / TAP_STEP))))
            for _ in range(n):
                jog.tap(direction)
                sleep(0.25)
                if jog.ok():                                  # 1回ごとに光を見る
                    break
            sleep(0.4)
    return False, last_err, clock() - t0
