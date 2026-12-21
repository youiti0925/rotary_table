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
MARGIN = 5.0              # 目標の手前で止めるつもりの余裕[°]（惰性は 6〜9°・実測の行き過ぎ約 2°。2026-12-21 光が通る良い所を行き過ぎたので広げた）
FINE_BAND = 6.0           # この角度以内は長押しせず 0.5° ずつ
TOLERANCE = 0.5
OK_WAIT = 1.0             # 目標に着いてから光が戻るのを待つ秒数（来なければ向きが逆とみなす）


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


def follow(jog, target, *, say=lambda t: None, sleep=time.sleep, clock=time.monotonic, max_seconds=60.0,
           tolerance=TOLERANCE, stop_requested=lambda: False):
    """target[°] へ XR20 を寄せる。jog は read()（カウンター[°]。読めなければ None）・hold(sign, 秒)・tap(sign)・ok()（信号OKか）を持つ。
    light()（光の量。大きいほど強い）があれば使う（無ければ ok() を 1／0 の光の量とみなす）。
    毎回、角度と光の量を記録して、光が一番強かった角度を覚える。光が戻った（ok）ら、角度に関わらずそこで止まる。
    通り過ぎて光が弱くなったら、その角度へ戻る。目標に着いても光が通らないときは、符号を逆（-target）にして、すぐ逆向きへ追う
    （2026-12-21 ゆうさん「40度言って逆だなってわかったら逆に動け」「角度と光の量を見てればわかる」「逆向きは長押し多めに」）。
    戻り (寄せられたか, 最後の差[°], 秒)。寄せ切れなくても例外にはしない（呼ぶ側が手で合わせてもらう）。"""
    t0 = clock()
    sign = 1                   # ジョグ＋が、カウンターを増やす向きか（-1 なら反対）
    probed = False
    flipped_target = False
    k = K_START
    tap_deg = TAP_STEP         # 小ジョグ1回で実際に動く量（測って直す）
    last_err = None
    arrived_at = None
    best_v, best_a = 0.0, None             # 光が一番強かった（量, 角度）
    returning = False
    light = getattr(jog, "light", None)

    def level():
        try:
            if light is not None:
                v = light()
                if v is not None:
                    return float(v)
        except Exception:
            pass
        return 1.0 if jog.ok() else 0.0

    while clock() - t0 < max_seconds and not stop_requested():
        now = jog.read()
        if now is None:
            sleep(0.3)
            continue
        v = level()
        if v > best_v:
            best_v, best_a = v, now
        err = target - now
        last_err = err
        if jog.ok():                                          # 光が戻ったら、角度に関わらずそこで止める（光が通る良い所を行き過ぎない）
            return True, err, clock() - t0
        if best_a is not None and best_v > 0 and v < best_v * 0.5 and abs(now - best_a) > tolerance and not returning:
            returning = True                                   # 通り過ぎた: 光が一番強かった角度へ戻る
            target = best_a
            err = target - now
            say(f"光が一番強かった {best_a:.2f}° を通り過ぎました。そこへ戻ります")
        if abs(err) <= tolerance:
            arrived_at = arrived_at if arrived_at is not None else clock()
            if clock() - arrived_at >= OK_WAIT and not flipped_target:
                flipped_target = True                       # 着いたのに光が来ない: 向きが逆。すぐ逆向きへ追う
                target, arrived_at, returning = -target, None, False
                best_v, best_a = 0.0, None
                say("目標に着いても光が通りません。向きが逆だったので、逆向きの角度へ追います")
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
            if after is not None and abs(after - now) >= 0.3:
                tap_deg = max(0.2, abs(after - now) / 2.0)   # 小ジョグ1回の量を測る
                if tap_deg > 2.0:
                    say(f"★小ジョグ1回で約 {tap_deg:.1f}° 動いています（想定 0.5°）。細かい合わせは長押しの短さで調べてください")
                if abs(target - after) > abs(err) + 0.2:     # 遠ざかった → ジョグの向きを反転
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
            if hold > 0 and after is not None and abs(after - now) > 1.0:
                k = 0.5 * k + 0.5 * (abs(after - now) / (hold * hold))     # 実測で k を直す
        else:
            n = max(1, min(4, int(round(abs(err) / max(tap_deg, 0.2)))))
            for _ in range(n):
                jog.tap(direction)
                sleep(0.25)
                if jog.ok():                                  # 1回ごとに光を見る
                    break
            sleep(0.4)
    return False, last_err, clock() - t0
