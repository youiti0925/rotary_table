# -*- coding: utf-8 -*-
"""リセットと 0° 戻し（Qt なし。2026-12-21 ゆうさん「リセットもそっちで押せるように」「何かあった場合や測定ミスで再測定の場合も」）。

- reset: NC をリセットする（FOCAS cnc_reset。承認つきで機械を止める方向だけ）。
- ensure_zero: 位置を読み、0° でなければ「リセット → 0° へ戻す短いプログラムを送って起動 → 0° とリセット状態を確かめ
  → 測定プログラムを送り直す」。送る・起動する安全条件は既存のもの（控え・メモリ運転・アラーム/非常停止なし・オーバーライド0%でない）を使う。
- recover: 途中で止まったとき。リセット → 0° 戻し → 測定プログラムの送り直し。
送る関数（send）は画面側が渡す（控えを取って送る既存の手順）。"""
from __future__ import annotations

import time

from . import carto_nc, experiment_ops

ZERO_TOL = 0.05              # この角度以内なら 0° とみなす[°]
ZERO_FEED = 1000.0           # 0° へ戻す切削送り[°/分]（傾斜の移動と同じ。早送りでは動かさない）


class ResetError(RuntimeError):
    pass


def reset(client, say=lambda text: None):
    """機械をリセットする。戻り (リセット状態になったか, 一言)。失敗は例外にせず False で返す。
    もうリセット状態（運転0・動作0）なら cnc_reset は送らない（2026-12-21 18号機: FOCAS のリセットのあと
    起動の信号が受け付けられなかった。今朝リセットなしで起動できた時と同じ形にする）。"""
    try:
        v = client.call("status")["values"]
        if v.get("run") == 0 and v.get("motion") == 0:
            msg = "リセット状態です（運転 0・動作 0）。リセットは送りません"
            say(msg)
            return True, msg
    except Exception:
        pass
    try:
        r = client.call("reset", {"approved": True})
    except Exception as e:
        msg = f"リセットできませんでした: {getattr(e, 'message', e)}"
        say("★" + msg)
        return False, msg
    ok = bool(r.get("reset_done"))
    b, a = r.get("before") or {}, r.get("after") or {}
    msg = (f"リセットしました（運転 {b.get('run')}→{a.get('run')}・動作 {b.get('motion')}→{a.get('motion')}）" if ok else
           f"リセットを送りましたが、まだ止まっていません（運転 {a.get('run')}・動作 {a.get('motion')}）。機械を確かめてください")
    say(("" if ok else "★") + msg)
    return ok, msg


def read_position(client, axis):
    """軸の今の絶対位置[°]。読めなければ None。"""
    try:
        return float((client.call("position", {"axis": axis, "kind": "absolute"}) or {}).get("value", {}).get(axis))
    except Exception:
        return None


def zero_lines(number, axis, feed=ZERO_FEED):
    """絶対指令で 0° へ戻すだけの短いプログラム。"""
    return ["%", f"O{int(number)}(CARTO RETURN ZERO)", "G90", "G94", f"G01{axis}0.F{carto_nc._num(feed)}", "M30", "%"]


def _wait_stopped(client, timeout, sleep, clock):
    t0 = clock()
    while True:
        try:
            v = client.call("status")["values"]
            if v.get("run") == 0 and v.get("motion") == 0:
                return True
        except Exception:
            pass
        if clock() - t0 >= timeout:
            return False
        sleep(0.5)


def return_to_zero(client, axis, number, say, send, *, wait=180.0, sleep=time.sleep, clock=time.monotonic):
    """リセット → 0° へ戻すプログラム（O{number}）を send で送る → 呼び出して起動 → 着くのを位置で確かめる。
    send(data: bytes) -> (成功か, 一言)。失敗は ResetError。測定プログラムは上書きされる（呼ぶ側が送り直す）。"""
    ok, msg = reset(client, say)
    if not ok:
        raise ResetError(msg)
    pos = read_position(client, axis)
    if pos is not None and abs(pos) <= ZERO_TOL:
        say(f"位置は {pos:g}° です。0° 戻しは要りません")
        return 0.0
    say(f"位置 {'読めません' if pos is None else f'{pos:g}°'}。0° へ戻す短いプログラム O{number} を送ります（控えを取ります）")
    ok, msg = send(carto_nc.nc_bytes(zero_lines(number, axis)))
    if not ok:
        raise ResetError("0° へ戻すプログラムを送れませんでした: " + msg)
    ok, msg = experiment_ops.select_program(client, number)
    if not ok:
        raise ResetError(msg)
    ok, msg = experiment_ops.start_with_retry(client, say=say)
    say(("起動: " if ok else "★起動できませんでした: ") + msg)
    if not ok:
        raise ResetError("0° へ戻すプログラムを起動できませんでした: " + msg)
    if not _wait_stopped(client, wait, sleep, clock):
        raise ResetError("0° へ戻る動きが終わりません。機械を確かめてください")
    pos = read_position(client, axis)
    if pos is None or abs(pos) > ZERO_TOL:
        raise ResetError(f"0° に戻っていません（位置 {'読めません' if pos is None else f'{pos:g}°'}）")
    say(f"0° に戻りました（位置 {pos:g}°・リセット状態）")
    return pos


def _reselect(client, number, say):
    """送り直しで O{number} を消して書くと、別の番号(O0002 など)に選び直されたままになる。測定プログラムを選び直す。"""
    ok, msg = experiment_ops.select_program(client, number)
    say(("選び直しました: " if ok else "★選び直せませんでした: ") + msg)
    if not ok:
        raise ResetError("測定プログラムを選び直せませんでした: " + msg)


def require_zero(client, axis, say):
    """普通に始める時の確認だけ（機械には何も出さない）。作業者は機械を 0° にして XR20 とレーザーを合わせてから押すので、
    0° でなければリセットも 0° 戻しもせず、止まって位置を知らせる。位置が読めない時は進む（読めないと言う）。"""
    pos = read_position(client, axis)
    if pos is None:
        say("機械の位置を読めませんでした（0° の前提で進みます）")
        return
    if abs(pos) > ZERO_TOL:
        raise ResetError(f"機械が 0° にいません（位置 {pos:g}°）。XR20 とレーザーは機械の 0° で合わせる手順なので、"
                         "機械を 0° に戻して合わせ直してから押してください（アプリは動かしません）")
    say(f"機械は 0° にいます（{pos:g}°）")


def ensure_zero(client, axis, number, say, send, send_measure, *, sleep=time.sleep, clock=time.monotonic):
    """通しの最初: 位置を読み、0° でなければ 0° 戻し → 測定プログラムを送り直す。戻り: 戻したか。"""
    pos = read_position(client, axis)
    if pos is not None and abs(pos) <= ZERO_TOL:
        say(f"機械は 0° にいます（{pos:g}°）")
        return False
    say(f"機械は 0° にいません（{'位置が読めません' if pos is None else f'{pos:g}°'}）。リセットして 0° へ戻します")
    return_to_zero(client, axis, number, say, send, sleep=sleep, clock=clock)
    ok, msg = send_measure()
    if not ok:
        raise ResetError("測定プログラムを送り直せませんでした: " + msg)
    say("測定プログラムを送り直しました")
    _reselect(client, number, say)
    return True


def recover(client, axis, number, say, send, send_measure, **kw):
    """途中で止まったあと: リセット → 0° 戻し → 測定プログラムを送り直す。失敗しても例外にせず (成功か, 一言)。"""
    try:
        return_to_zero(client, axis, number, say, send, **kw)
        ok, msg = send_measure()
        if not ok:
            raise ResetError("測定プログラムを送り直せませんでした: " + msg)
        say("測定プログラムを送り直しました。やり直せます")
        _reselect(client, number, say)
        return True, ""
    except Exception as e:
        msg = str(getattr(e, "message", "") or e)
        say("★0° 戻しができませんでした: " + msg)
        return False, msg
