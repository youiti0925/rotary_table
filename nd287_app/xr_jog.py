# -*- coding: utf-8 -*-
"""XR20 を、機械が動いたあとの角度へ、CARTO のジョグで追わせる（Qt・UIA なし。部品は呼ぶ側が渡す）。

2026-12-21 ゆうさん「-40°へ動いたあと XR20 をジョグで光に合わせるのに約10分かかった」→ アプリが自分で速く追う（目標1分以内）。
12-18 に実機で測ったジョグの動き（CARTO のアライメント画面・ジョグ「大」）:
  ・1回押す＝0.5°
  ・長押し: 0.4秒は動かず、そのあと 5°/秒、約3秒で 30〜38°/秒まで急に速くなる
  ・離したあとも 6〜9° 惰性で回る（速いときの値）
このモデルで「何秒押して離すと、あと 2°手前で止まるか」を決め、止まったら画面のカウンターを読み直して足りなければ繰り返し、
最後の 3° 以内は 1回 0.5° のジョグで寄せる。**実機のジョグの部品・向きは未確認**（向きは最初の動きで確かめて、逆なら反転する）。
"""
import time

TAP_STEP = 0.5            # 1回押したときの角度[°]
HOLD_DELAY = 0.4          # 長押しで動き出すまで[秒]
V_START, V_MAX, RAMP = 5.0, 34.0, 2.6     # 動き出しの速さ・最高の速さ[°/秒]・最高に届くまで[秒]
COAST_MAX = 7.5           # 最高の速さで離したときの惰性[°]
FINE_BAND = 3.0           # この角度以内は 0.5° ずつ
TOLERANCE = 0.5


def travel(hold):
    """長押し hold 秒（離すまで）のあいだに進む角度（惰性は含まない）。"""
    if hold <= HOLD_DELAY:
        return 0.0
    t = hold - HOLD_DELAY
    if t <= RAMP:
        return V_START * t + (V_MAX - V_START) * t * t / (2 * RAMP)
    return V_START * RAMP + (V_MAX - V_START) * RAMP / 2 + V_MAX * (t - RAMP)


def speed(hold):
    t = max(0.0, hold - HOLD_DELAY)
    return V_START + (V_MAX - V_START) * min(1.0, t / RAMP) if hold > HOLD_DELAY else 0.0


def coast(hold):
    return COAST_MAX * speed(hold) / V_MAX


def hold_for(distance, margin=2.0):
    """distance[°] 進むために長押しする秒数。惰性を見込んで、margin[°] 手前で止まるようにする。0 なら押さない。"""
    want = distance - margin
    if want <= 0:
        return 0.0
    lo, hi = HOLD_DELAY, 30.0
    for _ in range(40):
        mid = (lo + hi) / 2
        if travel(mid) + coast(mid) < want:
            lo = mid
        else:
            hi = mid
    return round(hi, 2)


def follow(jog, target, *, say=lambda t: None, sleep=time.sleep, clock=time.monotonic, max_seconds=60.0,
           tolerance=TOLERANCE, stop_requested=lambda: False):
    """target[°] へ XR20 を寄せる。jog は read()（カウンター[°]。読めなければ None）・hold(sign, 秒)・tap(sign)・ok()（信号OKか）を持つ。
    戻り (寄せられたか, 最後の差[°], 秒)。寄せ切れなくても例外にはしない（呼ぶ側が手で合わせてもらう）。"""
    t0 = clock()
    sign = 1
    checked = False
    last_err = None
    while clock() - t0 < max_seconds and not stop_requested():
        now = jog.read()
        if now is None:
            sleep(0.3)
            continue
        err = target - now
        last_err = err
        if abs(err) <= tolerance and jog.ok():
            return True, err, clock() - t0
        direction = sign if err > 0 else -sign
        if abs(err) > FINE_BAND:
            hold = hold_for(abs(err))
            if hold <= 0:
                jog.tap(direction)
            else:
                say(f"XR20 を {abs(err):.1f}° 追わせます（長押し {hold:.1f} 秒）")
                jog.hold(direction, hold)
            sleep(0.8)                                   # 惰性が止まってからカウンターを読む
            after = jog.read()
            if after is not None and not checked and abs(after - now) > 1.0:
                checked = True
                if (after - now) * err < 0:              # 逆に動いた → 以後は向きを反転
                    sign = -sign
                    say("ジョグの向きが逆でした。反転して続けます")
        else:
            n = max(1, min(4, int(round(abs(err) / TAP_STEP))))
            for _ in range(n):
                jog.tap(direction)
                sleep(0.25)
            sleep(0.4)
    return False, last_err, clock() - t0
