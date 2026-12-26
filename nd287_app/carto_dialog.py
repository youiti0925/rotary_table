"""「CARTOで通し測定」の画面。①プログラムを機械へ送る ②通し測定を始める（起動は人が押す）。"""
from __future__ import annotations

import re
import threading
import time
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

from PySide6 import QtCore, QtWidgets
from . import thread_relay

from . import prog_slots, prog_slots_ui, sent_cleanup_ui, sent_programs, swap_go
from . import carto_reset
from . import serial_suffix as SS
from . import carto_app, carto_m00, carto_unit, carto_export, carto_flow, carto_nc, carto_nc_subs, carto_offline_ui, carto_read, carto_run, fanuc, focas_backup, focas_client, focas_ops
from . import window_parts as WP
from .window_parts import (Chip, FoldBox, NowBand, StageList, danger_button, fit_size, fix_width, heading, menu_button,
                           pair, primary_button)


_TYPED_TAIL = re.compile(r"(?<=\d)[A-Za-z]+(?:-X\d+)?$")


def bare_machine(machine):
    """機番から末尾（CRY など）を外す。フルクロ⇔セミクロで続けて測るとき、前の末尾のまま保存しないため。"""
    return _TYPED_TAIL.sub("", (machine or "").strip())


def with_tail(machine, tail, picked=False):
    """窓の機番 + 末尾。人が機番に末尾まで入れていれば（266493CRY）、そのまま使って足さない（2026-12-22 保存名が CRY にならなかった）。
    picked: 人が末尾の表で選んだとき。入っている末尾を、選んだものに入れ替える。"""
    machine = (machine or "").strip()
    if _TYPED_TAIL.search(machine):
        if not picked:
            return machine
        machine = _TYPED_TAIL.sub("", machine)
    return machine + (tail or "") if machine else machine


def send_message(result, number):
    """送った結果を、人が次に何をするか分かる文にする。"""
    if result.get("ok"):
        return "送りました（読み戻しも一致）"
    notes = [str(i.get("note") or "") for i in result.get("items", [])]
    if result.get("full"):
        return "送れませんでした: " + focas_ops.FULL_TEXT + "（" + " / ".join(n for n in notes if n) + "）"
    if any("EW_REJECT" in n for n in notes) and any(i.get("existed") for i in result.get("items", [])):
        return (f"送れませんでした: 機械が O{number} の入れ替えを断りました（機械で呼び出している番号は入れ替えられません）。\n"
                f"「プログラム番号」を {number + 1} に変えて①をもう一度押すか、機械で別のプログラムを呼び出してから①を押してください。")
    return "送れませんでした: " + (" / ".join(n for n in notes if n) or str(result))


def second_number(number):
    """傾斜の後半のプログラム番号（前半の次。送った番号から自動で決める）。"""
    return int(number) + 1


STATUS_TIMEOUT = 15.0


def wait_reset(client, *, timeout=60.0, sleep=time.sleep, clock=time.monotonic):
    """前半（M30 で終わる）が終わってリセット状態（run=0・動作なし）になるのを機械から読んで待つ。戻り (なったか, 一言)。読むだけ。"""
    t0, last = clock(), None
    retried = False
    while True:
        try:
            try:
                v = client.call("status", timeout=STATUS_TIMEOUT)["values"]       # 5秒の既定では18号機で間に合わないことがある
            except TypeError:
                v = client.call("status")["values"]                                # 引数を受けない読み手（試験用）
        except Exception as e:
            kind = getattr(e, "kind", "")
            if kind in ("timeout", "lost") and not retried and hasattr(client, "reconnect"):
                retried = True                                                      # 時間切れ→つなぎ直して1回だけ読み直す
                try:
                    client.reconnect()
                    continue
                except Exception as e2:
                    e = e2
            return False, f"機械の状態が読めません: {getattr(e, 'message', e)}"
        last = v
        if v.get("run") == 0 and v.get("motion") == 0:
            return True, ""
        if clock() - t0 >= timeout:
            return False, ("前半のプログラムが終わってリセット状態になっていません"
                           f"（運転状態 {v.get('run')}・動作 {v.get('motion')}）。終わるまで待ってから、もう一度押してください")
        sleep(0.5)


def preflight(client):
    """CARTO を進める前に、機械が動ける状態かを読む（読むだけ）。戻り (ok, 理由)。
    2026-12-22 回転フルクロ: 送り 0%・シングルブロック ON で、CARTO だけが先に進んだ。
    止めるのは、どの機械でも測れないと言い切れる物だけ（インターロック等はラダーで割り当てが違うので、ここでは止めない）。読めない物は止めない。"""
    from . import experiment_ops as E
    from . import stall_check
    why = []
    try:
        if (client.call("status").get("text") or {}).get("run") == "運転中":
            why.append("機械がもう運転中です。止まってから始めてください")
    except Exception:
        pass
    bad = [n for n in E.run_flags(client)[0] if n != "ブロックスキップ"]
    if bad:
        why.append("操作盤の " + "・".join(bad) + " を切ってください")
    try:
        g12 = stall_check.read_signals(client).get("g12")
    except Exception:
        g12 = None
    if g12 is not None and stall_check.override_percent(g12) == 0:
        why.append("送りオーバーライドが 0% です。つまみを 100% 側へ回してください")
    return (False, "始めません（CARTO も機械も動かしていません）: " + "／".join(why)) if why else (True, "")


def verify_moving(client, wait=10.0, sleep=time.sleep, clock=time.monotonic):
    """起動のあと、プログラムが本当に進んでいるか（実行中のブロックが変わる）を見る。進まなければ (False, 理由)。読めなければ止めない。"""
    t0, first = clock(), None
    while clock() - t0 < wait:
        try:
            got = client.call("status")
        except Exception:
            return True, ""
        blk = got.get("blk")
        if blk is None or (got.get("text") or {}).get("motion") in ("ドウェル", "ドゥエル"):
            return True, ""
        if first is None:
            first = blk
        elif blk != first:
            return True, ""
        sleep(0.5)
    from . import stall_check
    try:
        why = stall_check.explain(client)
    except Exception:
        why = ""
    return False, "起動は受け付けられましたが、プログラムが進みません。" + (why or "操作盤の送りオーバーライド・シングルブロック・送り停止を確かめてください")


def launcher(client, number, paused, second=None):
    """CARTO の準備のあとに機械を起動する関数。
    second があるとき（傾斜）: 前半が終わってリセット状態になったのを読んでから、後半を選んで起動する
    （2026-12-21 18号機は ST で M00 から再開しなかった。原因は未確定）。
    paused=True・second なしは M00 で止まった続き（呼び出さずに起動だけ。ST が効く機械だけ）。"""
    def go():
        res = _go()                          # 送り 0%・シングルブロック等は cycle_start（ヘルパー）も起動の直前に読んで断る
        if not res[0]:
            return res
        ok, why = verify_moving(client)
        return (True, res[1]) if ok else (False, why)

    def _go():
        from . import experiment_ops as E
        if second is not None:
            ok, why = wait_reset(client)
            if not ok:
                return False, why
            ok, msg = E.select_program(client, second)
            if not ok:
                return False, msg
            return E.cycle_start(client, expect_program=second, burst=True)
        if not paused:
            ok, msg = E.select_program(client, number)
            if not ok:
                return False, msg
        if paused:
            return E.cycle_start(client, resume_program=number, expect_program=number)
        return E.start_with_retry(client, expect_program=number)            # 受け付けられなければ、続けて書く形で1回だけ（傾斜・0° 戻しと同じ）
    return go


HOLD_EXTRA = 90.0                      # 開始角で止まる時間に足す、CARTO の準備（条件入れ・開始）の余裕[秒]
def align_to_start(client, capture, number, first, say, *, axis="", stop_requested=lambda: False, jog_follow=None,
                   dump_path=None, wait_laser=60.0, jog_wait=300.0, sleep=time.sleep, clock=time.monotonic):
    """0° でレーザーを合わせた人の次の段（2026-12-21 ゆうさん）: ① 0° でリファレンス → ② 開始角へゆっくり動く（O{number}）
    → ③ XR20 をジョグで光に合わせる（自分で追う。部品が見つからなければ手で）→ 信号が出るのを確かめる。
    戻りは無い。失敗は carto_run.CartoError。"""
    say("0° でリファレンスを取ります（機械が 0°・レーザーが合っている前提）")
    took = capture.reference(force=True)
    say("リファレンスを取りました" if took else "★リファレンスを取れませんでした（ボタンが見つからない）")
    ok, why = wait_reset(client)
    if not ok:
        raise carto_run.CartoError("machine", why)
    from . import experiment_ops as E
    ok, msg = E.select_program(client, number)
    if not ok:
        raise carto_run.CartoError("launch", msg)
    say(f"開始角 {first:g}° へゆっくり動きます（O{number}）")
    ok, msg = E.start_with_retry(client, expect_program=number, say=say, sleep=sleep)
    say(("起動: " if ok else "★起動できませんでした: ") + msg)
    if not ok:
        raise carto_flow.start_error("launch", "アプリが機械を起動できませんでした: ", msg)
    ok, why = wait_reset(client, timeout=120.0)
    if not ok:
        raise carto_run.CartoError("machine", why)
    target = float(first)
    if axis:                                          # 着いたかを機械の今の位置で確かめ、その角度へ XR20 を寄せる（読めなければ開始角のまま）
        try:
            pos = float((client.call("position", {"axis": axis, "kind": "absolute"}) or {}).get("value", {}).get(axis))
        except Exception:
            pos = None
        if pos is not None:
            if abs(pos - first) > 0.5:
                raise carto_run.CartoError("machine", f"機械は {pos:g}° で止まりました（開始角は {first:g}°）。機械を確かめてください")
            target = pos
            say(f"機械の位置 {pos:g}°（読み取り）")
    say(f"機械は {first:g}° に着きました。XR20 を光に合わせます")
    jog = capture.align_jog(dump_path=dump_path)
    if jog is not None:
        from . import xr_jog
        follow = jog_follow or xr_jog.follow
        done, err, sec = follow(jog, target, say=say, stop_requested=stop_requested, max_seconds=float(jog_wait))
        say(f"XR20 を {sec:.0f} 秒で寄せました（差 {err:+.2f}°）" if done else "XR20 を寄せきれませんでした。手でジョグを合わせてください")
    else:
        say("★ジョグの部品が見つかりません（部品の一覧を保存しました）。CARTO のジョグで XR20 を光に合わせてください")
    angle_target = float(target)
    end = clock() + wait_laser
    while not stop_requested():
        st = capture.status()
        if carto_run.light_good(st.get("laser")) and st.get("xr20") and "切断" not in st.get("xr20", ""):
            return
        if jog is not None and hasattr(jog, "read") and angle_matches(jog.read(), angle_target):      # 光は角度が合っていればよい（ゆうさん「角度さえ見てればいい」）
            say("XR20 のカウンターが機械の角度に合っています（光の表示は見ません）")
            return
        if clock() > end:
            raise carto_run.CartoError("laser", "レーザーが返っていません（光線遮断）。XR20 のジョグで合わせ直してください")
        sleep(1.0)


MANUAL_START_WAIT = 180.0          # アプリの起動が受け付けられない機械で、人が起動ボタンを押すのを待つ[秒]


def wait_started(client, timeout, stop_requested=lambda: False, sleep=time.sleep, clock=time.monotonic):
    """機械が動き出す（運転中 run=3 か 動作あり）のを待つ。読めない時は待ち続ける。"""
    t0 = clock()
    while not stop_requested() and clock() - t0 < timeout:
        try:
            v = client.call("status")["values"]
            if v.get("run") == 3 or v.get("motion") not in (0, None):
                return True
        except Exception:
            pass
        sleep(0.5)
    return False


def jog_memory(memory):
    """ジョグの覚え書き（向き・動く量）を follow へ渡す形にする。無ければ何も足さない。"""
    return {} if memory is None else {"memory": memory, "log_path": "XR20ジョグの記録.csv"}


def align_single(client, capture, number, first, say, *, axis="", stop_requested=lambda: False, jog_follow=None,
                 dump_path=None, jog_wait=300.0, sleep=time.sleep, clock=time.monotonic, on_start=None, memory=None, patient=False):
    """1本のプログラムの通し（2026-12-21 ゆうさん）。機械は 0°・レーザーは 0° で合っている前提。
    ① 0° でリファレンス → ② O{number} を起動（開始角へゆっくり → 止まって待つ → 測定）→ ③ 機械が開始角に着くのを位置で見て、
    XR20 をジョグで光に合わせる（最大 jog_wait 秒）→ 信号OK。そのあと呼ぶ側が CARTO の準備をして、測定が始まる。
    patient: 機械が続きの起動を待っている形（B・C）。急ぐ理由が無いので、光か角度が合うまで待つ（時間切れで失敗にしない・勝手に始めない）。"""
    from . import experiment_ops as E
    if hasattr(capture, "recover_home"):
        say("CARTO の画面を確かめています（前の測定が残っていればやめます）")
        capture.recover_home(say)
    on, unknown, raw = E.run_flags(client)
    bad = [n for n in on if n != "ブロックスキップ"]
    if bad:
        raise carto_run.CartoError("machine", "★操作盤で " + "・".join(bad) + " が入っています。切ってからもう一度押してください"
                                   "（シングルブロックだと1行ごとに止まり、測れません）")
    if "ブロックスキップ" in on:
        say("★ブロックスキップが入っています（測定プログラムに / の行があれば飛ばされます）")
    if unknown:
        say("操作盤のシングルブロック等を読めませんでした（確かめずに進みます）")
    dump = getattr(capture, "dump_parts", None)          # 画面の部品を全部書いておく（光の強さのバーの部品名を決める材料。読むだけ）
    if dump:
        dump("CARTOの画面の部品.txt")
    say("0° でリファレンスを取ります（機械が 0°・レーザーが合っている前提）")
    took = capture.reference(force=True)
    say("リファレンスを取りました" if took else "★リファレンスを取れませんでした（ボタンが見つからない）")
    base = None                                       # 0° で光が合っている時の XR20 のカウンター（ここから機械の角度だけずらす）
    try:
        j0 = capture.align_jog(dump_path=dump_path)
        base = j0.read() if j0 is not None else None
    except Exception:
        base = None
    if base is not None and min(base % 360.0, 360.0 - base % 360.0) > ANGLE_BASE_MAX:        # リファレンスを取ると XR20 のカウンターは 0 になる（2026-12-21 ゆうさん）
        say(f"★リファレンスのあとなのに XR20 のカウンターが {base:.2f}° です（0° のはず）。この値を基準にします")
    if base is not None:
        say(f"0° の XR20 のカウンター {base:.2f}°（ここから開始角の分だけずらします）")
    ok, why = wait_reset(client)
    if not ok:
        raise carto_run.CartoError("machine", why)
    ok, msg = E.select_program(client, number)
    if not ok:
        raise carto_run.CartoError("launch", msg)
    ok, msg = E.start_with_retry(client, expect_program=number, say=say, sleep=sleep)
    say(("起動: " if ok else "★起動できませんでした: ") + msg)
    if not ok and "運転は始まっていません" in msg:      # 機械が ST を受け付けない（18号機 2026-12-21）: 人が起動ボタンを押すのを待つ
        say(f"★機械の起動ボタン（サイクルスタート）を押してください。O{number} が選ばれています（最大 {MANUAL_START_WAIT:.0f} 秒待ちます）")
        ok = wait_started(client, MANUAL_START_WAIT, stop_requested, sleep, clock)
        say("起動を確認しました（人が押した）" if ok else "★起動ボタンが押されませんでした")
    if not ok:
        raise carto_flow.start_error("launch", "アプリが機械を起動できませんでした: ", msg)
    if on_start:
        on_start()                                     # ここから先は機械が動いている（止まったら止める・0° へ戻す対象）
    early = None
    try:                                              # 先回り: 機械が開始角へ動いているあいだに、XR20 も同じ角度へ回し始める（光は着いてから見る）
        early = capture.align_jog(dump_path=dump_path)
    except Exception:
        early = None
    if early is not None and base is not None:
        from . import xr_jog
        (jog_follow or xr_jog.follow)(early, float(first), say=say, stop_requested=stop_requested, max_seconds=float(jog_wait),
                                      base=base, approach_only=True, **jog_memory(memory))
    target = float(first)
    t0 = clock()
    pos = None
    while axis and clock() - t0 < 120.0 and not stop_requested():          # 開始角に着くのを位置で待つ
        try:
            pos = float((client.call("position", {"axis": axis, "kind": "absolute"}) or {}).get("value", {}).get(axis))
        except Exception:
            pos = None
        if pos is not None and abs(pos - first) <= 0.5:
            break
        sleep(1.0)
    if pos is not None:
        if abs(pos - first) > 0.5:
            raise carto_run.CartoError("machine", f"機械は {pos:g}° で止まりました（開始角は {first:g}°）。機械を確かめてください")
        target = pos
        say(f"機械が {pos:g}° に着きました（読み取り）。XR20 を光に合わせます（最大 {jog_wait:.0f} 秒）")
    jog = capture.align_jog(dump_path=dump_path)
    if jog is not None:
        from . import xr_jog
        follow = jog_follow or xr_jog.follow
        done, err, sec = follow(jog, target, say=say, stop_requested=stop_requested, max_seconds=float(jog_wait), base=base,
                                **jog_memory(memory))
        say(f"XR20 を {sec:.0f} 秒で寄せました（差 {err:+.2f}°）" if done else "XR20 を寄せきれませんでした。手でジョグを合わせてください")
    else:
        say("★ジョグの部品が見つかりません（部品の一覧を保存しました）。CARTO のジョグで XR20 を光に合わせてください")
    angle_target = (base if base is not None else 0.0) + float(target)
    tell = clock()
    end = clock() + float(jog_wait)          # 光が戻るのを待つ（ジョグの待ちの範囲。手で寄せている間も待つ）
    while not stop_requested():
        st = capture.status()
        if carto_run.light_good(st.get("laser")) and st.get("xr20") and "切断" not in st.get("xr20", ""):
            return
        if jog is not None and hasattr(jog, "read") and angle_matches(jog.read(), angle_target):      # 光は角度が合っていればよい（ゆうさん「角度さえ見てればいい」）
            say("XR20 のカウンターが機械の角度に合っています（光の表示は見ません）")
            return
        if patient and clock() >= tell:
            tell = clock() + PATIENT_TELL
            say("★光が合うのを待っています。CARTO のジョグで XR20 を合わせてください。急がなくて大丈夫です（合うまで、機械は止まって待ちます）")
        if not patient and clock() > end:
            raise carto_run.CartoError("laser", "レーザーが返っていません（光線遮断）。XR20 のジョグで合わせ直してください")
        sleep(1.0)


PATIENT_TELL = 60.0                    # 光が合うのを待っている間、画面に出し直す間隔[秒]
ANGLE_BASE_MAX = 1.0
ANGLE_OK = 1.0


def angle_matches(reading, target, tol=ANGLE_OK):
    """XR20 のカウンター reading が目標 target[°] に合っているか（360° の違いは同じ角度）。読めなければ False。"""
    if reading is None:
        return False
    d = (float(target) - float(reading)) % 360.0
    return min(d, 360.0 - d) <= tol


def program_for(dialog, loop_text, tilt, axis=""):
    """開いている画面の条件のまま、段（フルクロ／セミクロ）だけ変えたときの (プログラム番号, 中身)。画面は触らない。"""
    copy = CartoRunDialog(None, dict(dialog.settings), dialog.e_model.text(), dialog.e_machine.text())
    try:
        copy._from_main, copy._axis_set, copy._worm_from_main = dialog._from_main, dialog._axis_set, dialog._worm_from_main
        copy.e_rpos.setText(dialog.e_rpos.text())
        copy.set_stage("指定なし", tilt)
        for name in ("s_wheel", "s_span", "s_div", "s_points", "s_runs", "s_number", "s_start", "s_end", "s_feed", "s_settle", "s_dwell", "s_big_dwell",
                     "s_big_deg", "s_switch", "s_jog_wait"):
            getattr(copy, name).setValue(getattr(dialog, name).value())
        copy.e_axis.setText(axis or dialog.e_axis.text())
        copy.c_switch_mode.setCurrentIndex(dialog.c_switch_mode.currentIndex())
        copy.x_launch.setChecked(dialog.x_launch.isChecked())
        copy.set_stage(loop_text, tilt)
        data, _shots = copy.program()
        return int(copy.s_number.value()), data
    finally:
        copy.deleteLater()


HANDS_OFF_TEXT = "CARTOを起動します。終わるまで、画面・マウス・キーボードに触らないでください（触ると、測定が失敗します）"


READ_ONLY_RETRY = ("status", "position", "identify", "alarms", "prog_list", "prog_info", "prog_read")   # 読むだけ: やり直しても機械は何もしない
RETRY_TIMEOUT = 20.0


class _OfflineClient:
    """機械につながない通し用の「何も読めない」相手。呼ぶとすべて失敗する（呼ぶ側は、読めない時の道へ進む）。"""

    def call(self, name, *a, **kw):
        raise focas_client.FocasError("offline", "機械につながない設定です")

    def close(self):
        pass


class _UnitByHostClient:
    """CNC ID が読めない機械（18号機）の取り違え防止。人が「この IP は号機N」と決めた機械（設定 focas_unit_by_host）だけ、
    CNC ID の代わりに「号機N@IP」を使う（2026-12-21 ゆうさん「CNC IDが読めない18号機は、号機を選んでIPが合えば書いていい」）。
    CNC ID が読める機械には何もしない。IP が決めた物と違う・決めていないときは今までどおり書かない。"""

    def __init__(self, client, settings, unit=None, units=None):
        self._c = client
        self._settings = settings
        self._host = str(settings.get("focas_host") or "").strip()
        by_host = (settings.get("focas_unit_by_host") or {}).get(self._host)
        if unit is None:                                  # 機械を読んでいない呼び方（今までどおり）
            self._unit = by_host
        elif unit:                                        # 機械を読んで1台に決まった: IP の設定ではなくこちら
            self._unit = unit
        else:                                             # 決まらない: 読んで候補に入っている時だけ、人が決めた号機を使う（IP だけでは決めない）
            self._unit = by_host if by_host and str(by_host) in [str(u) for u in (units or [])] else None

    def call(self, name, *a, **kw):
        try:
            r = self._c.call(name, *a, **kw)
        except focas_client.FocasError as e:
            # 「機械につながっていません」: ヘルパーが作り直された・つなぎが切れた。何も実行されていないので、つなぎ直して1回だけやり直す
            # （新しい版を入れた直後など。2026-12-21 実機でリセットと0°戻しが止まった）
            kind = getattr(e, "kind", "")
            if name in ("connect", "disconnect"):
                raise
            if kind == "not_connected":
                self.reconnect()
                r = self._c.call(name, *a, **kw)
            elif kind in ("timeout", "lost") and name in READ_ONLY_RETRY:
                # 読むだけの命令が5秒で返事なし（プログラム送信の直後など。2026-12-21 18号機）→ つなぎ直して、長めに待って1回だけ読み直す
                self.reconnect()
                kw2 = dict(kw)
                kw2["timeout"] = max(float(kw.get("timeout") or 0), RETRY_TIMEOUT)
                r = self._c.call(name, *a, **kw2)
            else:
                raise
        if name == "identify" and self._unit and isinstance(r, dict) and not r.get("cnc_id"):
            r = dict(r, cnc_id=f"号機{self._unit}@{self._host}", cnc_id_by_unit=True)
        return r

    def reconnect(self):
        """時間切れでヘルパーを止めたあと、同じ機械へつなぎ直す（読み直し用）。"""
        s = self._settings
        self._c.call("connect", {"host": s.get("focas_host"),
                                 "port": int(s.get("focas_port", 8193) or 8193),
                                 "families": dict(s.get("focas_families") or {})})

    def __getattr__(self, k):
        return getattr(self._c, k)


AUTO_RETRY_KINDS = ("data_loss", "failed", "laser", "short_program", "late")     # 人が何も直さなくても測り直せる測定ミス


class CartoRunDialog(QtWidgets.QDialog):
    said = QtCore.Signal(str)
    done = QtCore.Signal()
    exported = QtCore.Signal(list)          # 書き出した RTA（アプリの画面へ読み込む）
    resume_at = QtCore.Signal(int)          # 測り直しを始める所

    def __init__(self, parent, settings, model="", machine=""):
        super().__init__(parent)
        thread_relay.make_safe(self, "said", "done", "exported", "resume_at", "stage", "failed", "link", "m00_tested", "pick_titles", "ask_user", "ask_slots", "slot_alert", "alert")      # 裏のスレッドからの emit を、窓が消える途中でも落ちない形にする
        self.settings = settings
        self.setWindowTitle("CARTOで通し測定")
        self._stop = threading.Event()
        self._repeat_c = None
        self._eta = ""
        self._plan = {}                           # 測る段 -> およその秒数（全部の終わりの時刻の目安）
        self._thread = None
        self.e_model, self.e_machine = QtWidgets.QLineEdit(model), QtWidgets.QLineEdit(machine)
        self.suffix_sel = SS.Selection()
        self._suffix_user = False                 # 人が表で選んだら True（条件が変わっても勝手に選び直さない）
        self.suffix_args = None                   # 主画面の条件から末尾の素（motor・clamp）を返す関数（gui が付ける）
        self.b_suffix = QtWidgets.QPushButton("末尾…")
        self.b_suffix.setToolTip("機番の末尾（社内の表）を選びます。条件（傾斜・セミクロ/フルクロなど）から先に選んであります")
        self.b_suffix.clicked.connect(self.pick_suffix)
        self.lbl_suffix = QtWidgets.QLabel("")

        def spin(value, low, high, decimals=0):
            w = QtWidgets.QDoubleSpinBox()
            w.setDecimals(decimals)
            w.setRange(low, high)
            w.setValue(value)
            return w

        self.s_wheel = spin(2.5, 0.001, 180, 3)
        self.s_span = spin(2.5, 0.001, 360, 3)
        self.s_div = spin(10, 1, 100)
        self.s_points = spin(4, 1, 36)
        self.s_runs = spin(7, 1, 20)
        self.s_number = spin(7920, 1, 9999)
        self.e_axis = QtWidgets.QLineEdit("A")
        self._axis_set = False             # 主画面・つないだ機械で軸が決まったら True（傾斜にしても B に戻さない）
        self._worm_from_main = False
        self._from_main = False            # 主画面の条件を入れたら True（切り替えの既定で上書きしない）
        self.e_rpos = QtWidgets.QLineEdit()
        self.e_rpos.setPlaceholderText("空なら等分（例: -40, 0, 45, 90, 130）")
        self.c_kind = QtWidgets.QComboBox()
        self.c_kind.addItems(["回転", "傾斜"])
        self.c_loop = QtWidgets.QComboBox()
        self.c_loop.addItems(["指定なし", "フルクロ", "セミクロ"])
        self.s_start, self.s_end = spin(-110, -360, 360, 3), spin(110, -360, 360, 3)
        self.s_start.setEnabled(False)
        self.s_end.setEnabled(False)
        low, high = carto_nc.CARTO_MEASURE_FEED_RANGE
        self._feed_raised = False
        if float(settings.get("carto_measure_feed") or 0) and float(settings.get("carto_measure_feed")) < carto_nc.CARTO_MEASURE_FEED \
                and not settings.get("carto_feed_600_applied"):
            # 12-18 の F360 が設定に残っていた（2026-12-21 の O7920 は F360）。ゆうさん「もっとはやくてもいい」の F600 にする（1回だけ。あとは窓で変えられる）
            settings["carto_measure_feed"] = carto_nc.CARTO_MEASURE_FEED
            self._feed_raised = True
        settings["carto_feed_600_applied"] = True
        self.s_feed = spin(carto_nc.measure_feed_value(settings.get("carto_measure_feed")), low, high)
        self.s_feed.setEnabled(False)
        self.s_feed.valueChanged.connect(lambda v: self.settings.__setitem__("carto_measure_feed", float(v)))
        low, high = carto_nc.CARTO_SETTLE_RANGE
        self.s_settle = spin(carto_nc.settle_value(settings.get("carto_settle")), low, high, 2)
        self.s_settle.valueChanged.connect(lambda v: self.settings.__setitem__("carto_settle", float(v)))
        self.s_tol = spin(carto_nc.tolerance_value(settings.get("carto_tolerance")), 0.0, carto_nc.CARTO_TOLERANCE_RANGE[1], 3)
        self.s_tol.setSpecialValueText("自動")
        self.s_tol.setSingleStep(0.01)
        self.s_tol.setToolTip("自動は刻みの2割（0.001〜0.5°）です。数字を入れると、ホイール・ウォーム・再現性の全部にその値を入れます")
        self.s_tol.valueChanged.connect(lambda v: self.settings.__setitem__("carto_tolerance", carto_nc.tolerance_value(v)))
        low, high = carto_nc.CARTO_STABILITY_RANGE
        self.s_stab = spin(carto_nc.stability_value(settings.get("carto_stability")), low, high, 4)
        self.s_stab.setSingleStep(0.001)
        self.s_stab.valueChanged.connect(self._stability_changed)
        low, high = carto_nc.DWELL_RANGE
        self.s_dwell = spin(carto_nc.dwell_value(settings.get("carto_dwell")), low, high, 1)
        self.s_dwell.valueChanged.connect(lambda v: self.settings.__setitem__("carto_dwell", float(v)))
        self.s_big_dwell = spin(carto_nc.dwell_value(settings.get("carto_big_dwell"), carto_nc.BIG_MOVE_DWELL), low, high, 1)
        self.s_big_dwell.valueChanged.connect(lambda v: self.settings.__setitem__("carto_big_dwell", float(v)))
        self.s_big_deg = spin(float(settings.get("carto_big_deg") or carto_nc.BIG_MOVE_DEG), 5, 180)
        self.s_big_deg.valueChanged.connect(lambda v: self.settings.__setitem__("carto_big_deg", float(v)))
        self.c_switch_mode = QtWidgets.QComboBox()
        # 選べるのは2つ（2026-12-23 ゆうさん）。M00 で止める形（"m00"）は選ぶ所から外した。前の設定が m00 なら「決めた秒数待つ」
        self.c_switch_mode.addItem("プログラムを分ける（基本）", "split")
        self.c_switch_mode.addItem("決めた秒数待つ", "dwell")
        self.c_switch_mode.setCurrentIndex(0 if settings.get("carto_wait", "split") != "dwell" else 1)
        self.c_switch_mode.setToolTip("プログラムを分ける: 段ごとに別のプログラム（続き番号）にします。1つ終わるたびに、CARTO の準備ができしだい、アプリが次を起動します。\n"
                                      "決めた秒数待つ: 1本のプログラムです。機械は決めた秒数が過ぎたら、自分で次へ進みます。")
        self.c_switch_mode.currentIndexChanged.connect(self._switch_changed)
        self.lbl_m00 = QtWidgets.QLabel("")
        self.lbl_m00.setWordWrap(True)
        self.lbl_m00.setStyleSheet("color:#64748b;")
        self.b_m00_test = QtWidgets.QPushButton("この機械でBを試す")
        self.b_m00_test.setToolTip("軸が1つも動かない約20秒のプログラムで、M00 からアプリが再開できるかを確かめます")
        self.b_m00_test.clicked.connect(self.test_m00)
        self._m00_cnc = ""                    # つないで読んだ機械の固有番号（結果の表示に使う）
        low, high = carto_nc.SWITCH_DWELL_RANGE
        self.s_switch = spin(carto_nc.switch_dwell_value(settings.get("carto_switch_dwell")), low, high)
        self.s_switch.valueChanged.connect(lambda v: self.settings.__setitem__("carto_switch_dwell", float(v)))
        self.s_jog_wait = spin(float(settings.get("carto_jog_wait") or 300.0), 30, 900)
        self.s_jog_wait.valueChanged.connect(lambda v: self.settings.__setitem__("carto_jog_wait", float(v)))
        if self._feed_raised:
            QtCore.QTimer.singleShot(0, lambda: self.said.emit(
                f"傾斜の測定中の送りを F{carto_nc.CARTO_MEASURE_FEED:g} に上げました（前の設定は遅い値でした。窓で変えられます）"))
        self.remember = lambda: None          # 設定の保存（主画面が入れる）
        self.pull_main = lambda: None         # 主画面の測定条件を、いま窓へ受け取る（主画面が入れる。窓で入れ直させない）
        self.c_kind.currentTextChanged.connect(self._kind_changed)
        self.c_loop.currentTextChanged.connect(self._loop_changed)
        self.c_from = QtWidgets.QComboBox()
        self.c_from.addItems(["ホイールから（全部）", "ウォームから", "再現性だけ"])
        self.x_read = QtWidgets.QCheckBox("ウォームは、CARTO の取得でなく画面の角度を読む（0.002°刻みなど）")
        self.x_launch = QtWidgets.QCheckBox("CARTOの準備後、アプリが機械を起動する")
        self.x_launch.setToolTip("機械はメモリ運転・非常停止なし。チェックが無いときは、人が機械の起動ボタンを押します\n"
                                 "（「プログラムを分ける」は、アプリが起動するときだけ使えます）")
        self.x_launch.setChecked(self.c_switch_mode.currentData() == "split")      # 分ける形はアプリの起動が要る。前に使った条件があれば、下でその印に戻す
        self.x_offline = QtWidgets.QCheckBox("機械につながない（人が機械を起動する。オークマ・ブラザー等）")
        self.x_offline.setToolTip("機械を読めない・プログラムを送れない制御装置用です。プログラムは人が機械に打ち込み、起動ボタンも人が押します。\n"
                                  "アプリは CARTO だけを動かし、段の終わりは CARTO の「テストを完了しました」で決めます。回転だけ使えます。\n"
                                  "ホイール→ウォーム→再現のあいだは、機械のプログラムがドゥエルで待ってください（その間にアプリが次の条件を入れます）")
        self.x_offline.setChecked(bool(settings.get("carto_offline")))
        self.x_no_repeat = QtWidgets.QCheckBox("再現性は測らない（RBS など再現性の無い型式）")
        self.x_no_repeat.setToolTip("入れると、ホイール→ウォームだけを測って保存します。再現性の位置・回数は使いません")
        # 前回の印は引き継がない（RBS の次に再現性のある型式を測るとき、黙って再現性を飛ばさない）。登録に再現が無ければ自動で付く
        self.x_no_repeat.toggled.connect(self._no_repeat_changed)
        self.s_span.valueChanged.connect(self._auto_read)
        self.s_div.valueChanged.connect(self._auto_read)
        self.x_each = QtWidgets.QCheckBox("段ごとに起動する（ホイールは O7921、準備ができたら合図で O7922…）")
        self.x_each.setChecked(bool(self.settings.get("carto_offline_each")))
        self.x_each.setVisible(False)
        self.b_send = QtWidgets.QPushButton("送る…")
        self.b_start = primary_button("通し測定を始める")
        self.b_stop = QtWidgets.QPushButton("中止")
        self.b_stop.setEnabled(False)
        self.b_export = QtWidgets.QPushButton("取り込む")
        self.b_reset = danger_button("リセット（機械を止める）")
        self.b_reset.setToolTip("機械をリセットして止めます（動いている途中でも押せます）。0°へ戻すのは「やり直し」です")
        self.b_retry_step = QtWidgets.QPushButton("やり直し: 失敗した段だけ")
        self.b_retry_all = QtWidgets.QPushButton("やり直し: 最初から")
        self.b_retry_ng = QtWidgets.QPushButton("やり直し: 規格外の段だけ（1回）")
        self.b_retry_ng.setToolTip("取り込んだ結果が規格から外れていた段だけ、1回だけ測り直します（合格の段・取れた段は測り直しません）")
        self.only, self.judge, self._ng_done = None, None, set()       # judge: () -> 規格外だった段の名前の一覧（"ホイール" "ウォーム" "再現性"）／判定できなければ None
        for b in (self.b_retry_step, self.b_retry_all):
            b.setToolTip("リセット → 0°へ戻す → 測定プログラムを送り直し → 光合わせ → 測り直し、までアプリがします")
        self.b_pick = QtWidgets.QPushButton("CARTOの一覧から選んで取り込む")
        self.b_pick.setToolTip("手で撮った測定など、題名が違うものを CARTO の一覧から選んで書き出して取り込みます")
        self.b_check = QtWidgets.QPushButton("このPCのCARTOを確かめる")
        self.b_check.setToolTip("このPCのCARTOの画面を、アプリが操作できるか確かめます")
        self.b_start.setToolTip("これ1つで全部します: プログラムを送る→つなぐ→（機械が0°でなければ止まって知らせます）→0°でリファレンス→起動→XR20を光に合わせる→ホイール→ウォーム→再現→保存→書き出して取り込む")
        self._send_tip = "プログラムだけを個別に送りたいとき用です（「通し測定を始める」でも自動で送ります）"
        self.b_send.setToolTip(self._send_tip)
        self.b_export.setToolTip("取り込みだけを個別にやりたいとき用です（通し測定の最後でも自動でします）")
        self.b_check.clicked.connect(self.check_pc)
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(70)
        self.lbl_hands_off = QtWidgets.QLabel(HANDS_OFF_TEXT)
        self.lbl_hands_off.setObjectName("handsOff")
        self.lbl_hands_off.setWordWrap(True)
        self.lbl_hands_off.setAlignment(QtCore.Qt.AlignCenter)
        self.lbl_hands_off.setStyleSheet("#handsOff{background:#c62828;color:white;font-weight:bold;font-size:%dpt;padding:6px;border-radius:6px;}"
                                         % (self.font().pointSize() + 2 if self.font().pointSize() > 0 else 10))
        self.lbl_hands_off.hide()
        self._build_layout()
        self.b_send.clicked.connect(self.send)
        self.b_start.clicked.connect(self.start)
        self.b_stop.clicked.connect(self._stop.set)
        self.b_reset.clicked.connect(self.reset_now)
        self.b_retry_step.clicked.connect(lambda: self.start(retry="step"))
        self.b_retry_all.clicked.connect(lambda: self.start(retry="all"))
        self.b_retry_ng.clicked.connect(self.retry_ng)
        self.b_export.clicked.connect(self.export)
        self.b_pick.clicked.connect(self.export_pick)
        self.pick_titles.connect(self._on_pick)
        self.exported.connect(self._load)
        self.resume_at.connect(self.c_from.setCurrentIndex)
        self._conditions_restore()               # 前回の条件（範囲・刻み・箇所・回数・番号・軸など）を覚えておく。主画面の条件はこのあと上書きする
        self.ask_user.connect(self._on_ask)
        self.ask_slots.connect(self._on_ask_slots)
        self.slot_alert.connect(lambda text: prog_slots_ui.warn(self, text))
        self.alert.connect(self._on_alert)
        self.said.connect(self._log_stamped)
        self.said.connect(self._show_if_start)
        self.said.connect(self._offline_sign)
        self.said.connect(self._say_boundary)
        self.said.connect(self._say_phase)
        self.stage.connect(self._on_stage)
        self.failed.connect(self._on_failed)
        self.link.connect(self.chip.set)
        self.done.connect(lambda: self._busy(False))
        self.m00_tested.connect(self._on_m00_tested)
        self._switch_changed()
        self._wire_header()
        self._refresh_header()

    # --- 見た目（設計 窓の見た目の設計し直し 2・3章。中の処理は変えない） ---------------------------------
    STAGES = (("send", "プログラムを機械へ送る"), ("ref", "0°でリファレンス"), ("align", "開始角へ動かし、XR20を合わせる"),
              ("wheel", "ホイール（分割）"), ("worm", "ウォーム"), ("repeat", "再現性"), ("import", "書き出して取り込む"))
    NOW_TEXT = {"send": "測定プログラムを機械へ送っています", "ref": "0° でリファレンスを取っています",
                "align": "開始角へ動かし、XR20 を光に合わせています（機械が動きます）",
                "wheel": "ホイールを測っています（機械が動きます）", "worm": "ウォームを測っています（機械が動きます）",
                "repeat": "再現性を測っています（機械が動きます）", "import": "CARTO から書き出して、アプリへ取り込んでいます"}

    def _build_layout(self):
        field = lambda w, kind="num": fix_width(w, kind)
        # 上の1行: 題（型式・機番＋末尾）・条件の要約・つながりの札
        self.lbl_title = heading("")
        self.lbl_cond = QtWidgets.QLabel("")
        self.lbl_cond.setStyleSheet("color:#64748b;")
        self.chip = Chip(self._chip_text(""), "none")
        top = QtWidgets.QHBoxLayout()
        top.addWidget(self.lbl_title)
        top.addWidget(self.lbl_cond, 1)
        top.addWidget(self.chip)
        # 左: 製品・測る範囲・機械・折りたたみ
        g_product = QtWidgets.QGroupBox("製品")
        f1 = QtWidgets.QFormLayout(g_product)
        field(self.e_model, "model")
        mrow = pair((None, field(self.e_machine)), (None, self.b_suffix), (None, self.lbl_suffix))
        f1.addRow("型式", self.e_model)
        f1.addRow("機番", mrow)
        f1.addRow("種類", pair((None, field(self.c_kind, "short")), (None, field(self.c_loop, "pick"))))
        g_range = QtWidgets.QGroupBox("測る範囲")
        f2 = QtWidgets.QFormLayout(g_range)
        self._tilt_row = pair((None, field(self.s_start)), ("〜", field(self.s_end)))
        self._f2 = f2
        f2.addRow("傾斜の角度 [°]", self._tilt_row)
        f2.addRow("ホイールの刻み [°]", pair((None, field(self.s_wheel))))
        f2.addRow("ウォーム", pair(("範囲 [°]", field(self.s_span)), ("分割", field(self.s_div, "short"))))
        self._rep_rows = [pair(("位置の数", field(self.s_points, "short")), ("回数", field(self.s_runs, "short"))), self.e_rpos]
        f2.addRow("再現性", self._rep_rows[0])
        f2.addRow("再現性の位置 [°]", self._rep_rows[1])
        g_machine = QtWidgets.QGroupBox("機械")
        f3 = QtWidgets.QFormLayout(g_machine)
        f3.addRow("回す軸", pair((None, field(self.e_axis, "short")), ("プログラム番号", field(self.s_number))))
        self._feed_row = pair((None, field(self.s_feed)))
        self._f3 = f3
        f3.addRow("測定中の送り [°/分]", self._feed_row)
        f3.addRow("どこから測るか", pair((None, field(self.c_from, "model"))))
        f3.addRow("", self.x_launch)
        f3.addRow("", self.x_offline)
        f3.addRow("", self.x_each)
        f3.addRow("", self.x_no_repeat)
        inner = QtWidgets.QGroupBox()                  # 開いた中身も、上の3かたまりと同じ枠・同じ字下げ
        f4 = QtWidgets.QFormLayout(inner)
        f4.addRow("次の測定への進み方", pair((None, field(self.c_switch_mode, "model"))))
        f4.addRow("", self.lbl_m00)
        f4.addRow("切り替えの待ち [秒]", field(self.s_switch))            # 「決めた秒数待つ」の時だけ出す
        self._switch_row = (f4, f4.rowCount() - 1)
        f4.addRow("ジョグの待ち [秒]", field(self.s_jog_wait))
        f4.addRow("測定点の停止 [秒]", pair((None, field(self.s_dwell)), ("CARTOの安定時間 [秒]", field(self.s_settle))))
        f4.addRow("CARTOの公差 [°]", pair((None, field(self.s_tol)), ("CARTOの安定範囲 [°]", field(self.s_stab))))
        f4.addRow("大きく動いた後 [秒]", pair((None, field(self.s_big_dwell)), ("大きいと見る角度 [°]", field(self.s_big_deg))))
        f4.addRow("", self.x_read)
        for f in (f1, f2, f3, f4):
            f.setVerticalSpacing(3)                    # 縦を詰める（折りたたみを開いても 612 に入れる）
            f.setContentsMargins(8, 4, 8, 2)
        labels = [f.itemAt(r, QtWidgets.QFormLayout.LabelRole).widget() for f in (f1, f2, f3, f4) for r in range(f.rowCount())
                  if f.itemAt(r, QtWidgets.QFormLayout.LabelRole) is not None and f.itemAt(r, QtWidgets.QFormLayout.LabelRole).widget() is not None]
        wide = max(lab.sizeHint().width() for lab in labels)            # ラベルの幅は全かたまりでそろえる（欄の左端がそろう）
        for lab in labels:
            lab.setMinimumWidth(wide)
        self.g_product, self.g_range, self.g_machine = g_product, g_range, g_machine
        self.fold = FoldBox("待ち時間・測り方", inner)
        left = QtWidgets.QVBoxLayout()
        left.setSpacing(2)
        for w in (g_product, g_range, g_machine, self.fold):
            left.addWidget(w)
        left.addStretch(1)
        # 右: 進み具合（段の一覧）・いまの帯・止まった時の2ボタン・記録
        self.stages = StageList(self.STAGES)
        self.stages.add_action("send", self.b_send)
        self.stages.add_action("import", self.b_export)
        self.now_band = NowBand()
        self.b_fail_step = primary_button("失敗した段だけやり直す")
        self.b_fail_all = QtWidgets.QPushButton("最初から")
        self.b_fail_here = QtWidgets.QPushButton("今の位置から測る")
        self.b_fail_here.setToolTip("機械を 0° へ戻さず、今いる位置を測定の 0° として始めます（プログラムは差で動き、最後は同じ位置へ戻ります。回転だけ）")
        self.b_fail_here.clicked.connect(lambda: self.start(here=True))
        self.b_fail_step.clicked.connect(self.b_retry_step.click)
        self.b_fail_all.clicked.connect(self.b_retry_all.click)
        self.fail_row = WP.plain(QtWidgets.QWidget())
        fr = QtWidgets.QHBoxLayout(self.fail_row)
        fr.setContentsMargins(0, 0, 0, 0)
        fr.addWidget(self.b_fail_step)
        fr.addWidget(self.b_fail_all)
        fr.addWidget(self.b_fail_here)
        self.b_fail_here.hide()
        fr.addStretch(1)
        self.fail_row.hide()
        g_prog = self.g_prog = QtWidgets.QGroupBox("進み具合")
        pv = QtWidgets.QVBoxLayout(g_prog)
        pv.addWidget(self.stages)
        pv.addWidget(self.now_band)
        pv.addWidget(self.fail_row)
        pv.addWidget(QtWidgets.QLabel("記録"))
        pv.addWidget(self.log, 1)
        body = QtWidgets.QHBoxLayout()
        left_w = WP.plain(QtWidgets.QWidget())
        left_w.setLayout(left)
        left.setContentsMargins(0, 0, 0, 0)
        # 左の列の幅は、折りたたみを開いても閉じても同じ（開いた中身の幅も数えて決める。右の「進み具合」が動かない）
        left_w.setFixedWidth(max(w.sizeHint().width() for w in (g_product, g_range, g_machine, inner, self.fold.button)) + 2)
        # 左の列だけ縦に送れるようにする。折りたたみを開いても窓は伸びず、下のボタン列が画面の外へ出ない（12-22 会社PC 150%: 開くと 666＋題の帯で 672 を超えた）
        self.left_scroll = WP.plain(QtWidgets.QScrollArea())
        self.left_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.left_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.left_scroll.setWidgetResizable(True)
        self.left_scroll.setWidget(left_w)
        WP.plain(self.left_scroll.viewport())
        bar = self.left_scroll.style().pixelMetric(QtWidgets.QStyle.PM_ScrollBarExtent)
        self.left_scroll.setFixedWidth(left_w.width() + bar + 2)      # 送りの棒の分も先に空ける（開閉で右の「進み具合」が動かない）
        body.addWidget(self.left_scroll, 0)
        body.addWidget(g_prog, 1)
        # 下の帯: 左=危ない操作／中=ふだん使わない物は ▾／右=中止と主ボタン
        for b in (self.b_retry_step, self.b_retry_all, self.b_retry_ng, self.b_pick):
            b.hide()                                  # 本体は隠しておき、下の ▾ のメニューと止まった時の帯から押す（試験・他の窓からは今までどおり click() できる）
            b.setParent(self)
        self.b_retry_menu, acts = menu_button("やり直し", [("失敗した段だけ", self.b_retry_step.click), ("最初から", self.b_retry_all.click),
                                                       ("規格外の段だけ（1回）", self.b_retry_ng.click)])
        self.b_import_menu, acts2 = menu_button("取り込み", [("CARTOの一覧から選んで取り込む", self.b_pick.click)])
        self._menu_actions = [(self.b_retry_step, acts[0]), (self.b_retry_all, acts[1]), (self.b_retry_ng, acts[2]), (self.b_pick, acts2[0])]
        bottom = QtWidgets.QHBoxLayout()
        bottom.addWidget(self.b_reset)
        self.lbl_reset_hint = QtWidgets.QLabel("止める時は機械のリセット")
        self.lbl_reset_hint.setToolTip("つながない時、アプリからは機械を止められません。止める時は、機械の操作盤のリセットを押してください")
        self.lbl_reset_hint.setStyleSheet("color:#64748b;")
        self.lbl_reset_hint.hide()
        bottom.addWidget(self.lbl_reset_hint)
        bottom.addStretch(1)
        for b in (self.b_retry_menu, self.b_import_menu, self.b_check, self.b_stop, self.b_start):
            bottom.addWidget(b)
        line = QtWidgets.QFrame()
        line.setFrameShape(QtWidgets.QFrame.HLine)
        line.setStyleSheet("color:#cbd5e1;")
        box = QtWidgets.QVBoxLayout(self)
        self.b_slots = prog_slots_ui.PendingBar(self.settings, self)
        self.b_slots.busy = lambda: not self.b_start.isEnabled()      # 測っている間は出さない（終わったらアプリが戻す）
        box.addWidget(self.lbl_hands_off)
        box.addWidget(self.b_slots)
        self.b_swap = QtWidgets.QPushButton("続けてセミクロの値に入れ替える ▶")   # 効率モードで、フルクロを正式に保存したあとだけ出す（swap_go）
        self.b_swap.setObjectName("primary")
        self.b_swap.setVisible(False)
        self.b_swap.clicked.connect(self._go_swap)
        box.addWidget(self.b_swap)
        box.addLayout(top)
        box.addLayout(body, 1)
        box.addWidget(line)
        box.addLayout(bottom)
        self.fold.toggled.connect(self._fold_toggled)
        self.stages.set_state("send", "wait")
        self._mini = None
        self._want_mini = False
        self._mini_was_shown = False
        self._mini_pref = True                          # 測っている間は右下の小さい画面へ（「元の大きさ」で戻せる）
        self.fit_size = lambda: fit_size(self, 820, 579)
        self.fit_size()

    def _chip_text(self, tail):
        """右上の表示。号機は「つないだ時に機械を読んで決めた物」だけ。IP からは決めない（2026-12-22）。"""
        host = str(self.settings.get("focas_host") or "").strip()
        unit = getattr(self, "_machine_unit", "")
        if getattr(self, "x_offline", None) is not None and self.x_offline.isChecked():
            return "つながない（人が起動）"
        base = f"{unit}号機 {host}" if unit and host else host or "機械が決まっていません"
        return f"{base} {tail}".strip()

    def _fold_toggled(self, on):
        """開くと左の列が長くなる。窓の高さは上限(612)まで。入りきらない分は左の列を送って、開いた中身を見せる。"""
        want = 640 if on else 579
        fit_size(self, 820, want)
        if on:
            bar = self.left_scroll.verticalScrollBar()
            QtCore.QTimer.singleShot(0, lambda: bar.setValue(bar.maximum()))

    def _wire_header(self):
        for w in (self.e_model, self.e_machine, self.e_axis):
            w.textChanged.connect(self._refresh_header)
        for w in (self.c_kind, self.c_loop):
            w.currentTextChanged.connect(self._refresh_header)
        for w in (self.s_start, self.s_end, self.s_wheel, self.s_number, self.s_settle, self.s_dwell, self.s_big_dwell,
                  self.s_tol, self.s_stab, self.s_switch, self.s_jog_wait):
            w.valueChanged.connect(self._refresh_header)
        self.c_from.currentIndexChanged.connect(self._refresh_header)

    def _refresh_header(self, *_):
        """上の題・条件の要約・折りたたみの要約・段の一覧に出す段（回転・フルクロはウォーム無し）を、いまの入力に合わせる。"""
        machine = self.e_machine.text().strip()
        try:
            tail = self.current_suffix()
        except Exception:
            tail = ""
        machine = with_tail(machine, tail, self._suffix_user)
        self.lbl_title.setText(f"{self.e_model.text().strip() or '型式未入力'}　{machine or '機番未入力'}")
        kind, loop = self.c_kind.currentText(), self.c_loop.currentText()
        parts = [kind + ("" if loop == "指定なし" else "・" + loop)]
        if self._tilt():
            parts.append(f"{self.s_start.value():g}〜{self.s_end.value():g}°")
        parts += [f"{self.s_wheel.value():g}°刻み", f"軸 {self.e_axis.text().strip() or '?'}", f"O{int(self.s_number.value())}"]
        self.lbl_cond.setText("　".join(parts))
        switch = {"m00": "M00で再開", "split": "プログラムを分ける"}.get(self._switch_mode() if self.x_launch.isChecked() else "dwell") or f"切り替え{self.s_switch.value():g}秒"
        self.fold.set_summary(f"安定{self.s_settle.value():g}秒・停止{self.s_dwell.value():g}秒（大{self.s_big_dwell.value():g}秒）・{switch}・"
                              f"ジョグ{self.s_jog_wait.value():g}秒・{['ホイール', 'ウォーム', '再現性'][min(self.c_from.currentIndex(), 2)]}から"
                              + (f"・公差{self.s_tol.value():g}°" if self.s_tol.value() else "")
                              + (f"・安定範囲{self.s_stab.value():g}°" if abs(self.s_stab.value() - carto_nc.CARTO_STABILITY) > 1e-9 else ""))
        self._sync_stage_rows()

    def _sync_rows(self):
        """回転の時は「傾斜の角度」「測定中の送り」を隠す。再現性は測らない時に隠す。"""
        if getattr(self, "_f2", None) is None or getattr(self, "_f3", None) is None:
            return
        tilt = self._tilt()
        self._f2.setRowVisible(self._tilt_row, tilt)
        self._f3.setRowVisible(self._feed_row, tilt)
        rep = not self.x_no_repeat.isChecked()
        for w in self._rep_rows:
            self._f2.setRowVisible(w, rep)

    def _no_repeat_changed(self, on):
        self.settings["carto_no_repeat"] = bool(on)
        if on and self.c_from.currentIndex() > 1:
            self.c_from.setCurrentIndex(0)
        self.e_rpos.setEnabled(not on)
        self.s_points.setEnabled(not on)
        self.s_runs.setEnabled(not on)
        self._sync_rows()
        self._sync_stage_rows()
        self._refresh_header()

    def set_registered_repeat(self, has_repeat, reason="登録に再現性が無い型式なので"):
        """登録（測定条件_種類別）に再現性があるかを受け取る。無ければ「再現性は測らない」に印を付ける（2026-12-23 ゆうさん「RBS は再現性なし」）。
        印を付けたのがこの自動のときだけ、登録に再現性がある型式へ変えた時に外す（人が付けた印・外した印は触らない）。測っている最中は触らない。"""
        if self.b_stop.isEnabled():
            return
        if not has_repeat and not self.x_no_repeat.isChecked():
            self.x_no_repeat.setChecked(True)
            self._no_repeat_auto = True
            self.said.emit(reason + "、「再現性は測らない」に印を付けました（要るなら外してください）")
        elif has_repeat and self.x_no_repeat.isChecked() and getattr(self, "_no_repeat_auto", False):
            self.x_no_repeat.setChecked(False)
            self._no_repeat_auto = False

    def _offline(self):
        """機械につながない通し（回転だけ）。"""
        return self.x_offline.isChecked() and not self._tilt()

    # --- 機械につながない通しの画面（carto_offline_ui。通常画面もはじめてモードも同じ物） ---
    def _subs_make(self, axis, reverse):
        """人が打つサブありプログラム（回す軸と向きは、画面の札で選んだ物）。作れなければ ValueError。"""
        if self._tilt():
            raise ValueError("機械につながない通しは、回転だけです（傾斜は、まだ作っていません）")
        comment = fanuc.sanitize_comment(self.e_model.text()) or "CARTO"
        return carto_nc_subs.build(self.sections(), number=int(self.s_number.value()), axis=axis, reverse=reverse,
                                   switch_dwell=self.s_switch.value(), comment=comment, **self._dwell_args())

    def _axis_letter(self):
        t = self.e_axis.text().strip().upper()
        return t[:1] if len(t) == 1 and t.isalpha() else ""

    def _show_programs(self, *_):
        """窓の「見る・印刷…」: 機械に打つプログラムを札で出す。選んだ軸は窓の「回す軸」へ戻す。"""
        self.pull_main()
        dlg = carto_offline_ui.CartoProgramDialog(self._subs_make, axis=self._axis_letter(),
                                                  reverse=bool(self.settings.get("carto_offline_reverse")), parent=self)
        self._program_dialog = dlg
        dlg.exec()
        axis = dlg.panel.axis()
        if axis and axis != self._axis_letter():
            self.e_axis.setText(axis)
        self.settings["carto_offline_reverse"] = dlg.panel.reverse()

    def _offline_notes_for(self, first, count):
        """つながない通しで、段ごとに合図へ添える文と、段ごとに起動するか。first=最初に測る段の番号（0=ホイール）。"""
        progset = self._subs_make(self._axis_letter() or "A", bool(self.settings.get("carto_offline_reverse")))
        names = carto_nc_subs.STAGE_JA
        if first == 0 and count == len(self.kinds()) and not self.x_each.isChecked():
            return [f"（プログラムは O{progset.main}＝通しの本体）"] + [""] * (count - 1), False
        notes = []
        for i in range(count):
            k = first + i
            n = progset.stage_numbers[k] if k < len(progset.stage_numbers) else progset.main
            notes.append(f"（プログラムは O{n}＝{names[k] if k < 3 else str(k + 1) + '段目'}だけ）")
        return notes, True

    def _offline_sign(self, text):
        """「機械の起動ボタンを押してください」が出た時（つながない通し）: 緑の帯・音・押す前に見る事。"""
        if not self.x_offline.isChecked() or not text.startswith("機械の起動ボタンを押してください"):
            return
        self.now_band.show_text("CARTO の準備ができました。" + text, "done")
        QtWidgets.QApplication.beep()
        for line in ("押す前に見る事: 1. 機械の画面のプログラムが、いま言った番号か",
                     "　2. テーブルのまわりに人と物が無いか（テーブルは1周より多く回ります）",
                     "　3. XR20 とレーザーのケーブルが、回っても巻き付かないか",
                     "　4. 早送りのオーバーライド（早送りの速さのつまみ）が 25% か。100% にするのは、オイルが入っているのを確かめた時だけです"):
            self._log_stamped(line)
        self._push_mini()

    def _laser_report(self):
        """測っている間にレーザーが弱くなった所（時刻・角度）を、結果と一緒に出す。その角度の点が前後から飛んでいないかも見る
        （飛びの目安は、全体の隣り合う点の差の中央値の3倍。結果が画面に出ている時だけ）。"""
        evs = [e for e in (getattr(self, "_run_events", None) or []) if e.get("kind") == "laser_weak"]
        if not evs:
            return
        main = self.parent()
        data = getattr(main, "data", None) or {}
        try:
            from .analysis import deviation_sec
        except Exception:
            deviation_sec = None
        for e in evs:
            ang = e.get("angle")
            head = f"レーザーが弱くなった所: {e.get('at', '')}・{ang:g}° 付近・{e.get('seconds', 0):.0f}秒" if ang is not None \
                else f"レーザーが弱くなった所: {e.get('at', '')}・角度は読めませんでした・{e.get('seconds', 0):.0f}秒"
            lines = []
            if ang is not None and deviation_sec is not None:
                for key, val in data.items():
                    try:
                        t, m = val
                        r = carto_flow.jump_at(list(t), list(deviation_sec(t, m)), ang)
                    except Exception:
                        r = None
                    if r is not None and r[3]:
                        lines.append(f"{key} の {r[0]:g}° の点が、前後から {r[1]:.1f} 秒飛んでいます（目安 {r[2]:.1f} 秒）")
            if lines:
                self.said.emit("★" + head + "。" + "／".join(lines) + "。この点を測り直すか、グラフで確かめてください")
            else:
                self.said.emit(head + "。前後から飛んだ点は見つかりませんでした（グラフでも確かめてください）")

    def _close_failure_dialog(self):
        """「測定が失敗しました」の窓が残っていれば閉じる（やり直しが始まった・成功した後まで一覧に残らないように）。"""
        dlg = getattr(self, "_failure_dialog", None)
        if dlg is not None and dlg.isVisible():
            dlg.result_code = "closed"
            dlg.accept()

    def _offline_failed(self, key, kind, event):
        """つながない通しが途中で失敗した時の窓（機械は動き続けるので、人が止めて戻し、失敗した段だけ測り直す）。"""
        names = ("wheel", "worm", "repeat")
        idx = names.index(key) if key in names else self.c_from.currentIndex()
        ja = carto_nc_subs.STAGE_JA
        saved = [ja[names.index(k)] for k in names if self.stages.rows[k]["visible"] and self.stages.state_of(k) == "done"]
        try:
            number = self._subs_make(self._axis_letter() or "A", bool(self.settings.get("carto_offline_reverse"))).stage_numbers[idx]
        except (ValueError, IndexError):
            number = int(self.s_number.value()) + 1 + idx
        fails = self.__dict__.setdefault("_offline_fails", {})
        fails[idx] = fails.get(idx, 0) + 1
        point = f"{event['point']}点目付近" if event and event.get("point") else ""
        detail = self.KIND_SHORT.get(kind, "") + (f"・{point}" if point else "")
        dlg = carto_offline_ui.FailureDialog(failed_ja=ja[idx], detail=detail, angle=getattr(self, "_offline_angle", None), saved_ja=saved,
                                             retry_ja=ja[idx], retry_number=number, retry_kind=kind, repeated=fails[idx] >= 2, axis=self._axis_letter(), parent=self)
        self._failure_dialog = dlg
        dlg.exec()
        self._failure_dialog = None
        dlg.deleteLater()
        if dlg.result_code == "closed":                 # 測り直しが別の道（窓のボタン）で始まった・成功した。この窓は用済み
            return
        if dlg.result_code == "retry":
            self.c_from.setCurrentIndex(idx)
            self.start(retry="step")
        elif saved:
            self._export_limit = len(saved)
            self.export()
        else:
            self.said.emit("保存した段がないので、取り込むものはありません")

    def _offline_changed(self, *_):
        on = self.x_offline.isChecked()
        self.settings["carto_offline"] = on
        self.x_each.setVisible(on and not self._tilt())
        self.x_each.setToolTip("チェックを入れると、段ごとに別のプログラム（ホイールだけ O7921、ウォームだけ O7922）を、準備ができた合図のあとに起動します。\n"
                               "機械の段のあいだのドゥエル（待ち）は要りません。")
        if on:
            self.x_launch.setChecked(False)                 # 起動は人
            self.c_switch_mode.setCurrentIndex(1)           # 「決めた秒数待つ」（機械のプログラムが自分で待つ）
        self.x_launch.setEnabled(not on)
        self.c_switch_mode.setEnabled(not on)
        self.b_send.setText("見る・印刷…" if on else "送る…")
        self.b_send.setToolTip("機械に人が打つプログラムを画面に出します（印刷もできます）" if on else self._send_tip)
        self.b_m00_test.setEnabled(not on)
        self.b_reset.setVisible(not on)                     # つながない時は、アプリから機械を止められない。押しても何も起きないボタンは出さない
        self.lbl_reset_hint.setVisible(on)
        self.chip.set(self._chip_text(""), "none")
        self._sync_stage_rows()
        self._refresh_header()

    def _switch_mode(self):
        """窓で選んでいる待ち方（実際に使うかは、機械につないでから carto_m00.effective_mode で決める）。"""
        return carto_nc.switch_mode_value(self.c_switch_mode.currentData())

    def _switch_changed(self, *_):
        self.settings["carto_wait"] = self._switch_mode()
        fixed = self._switch_mode() == "dwell" or not self.x_launch.isChecked()
        self.s_switch.setEnabled(fixed)
        self._switch_row[0].setRowVisible(self._switch_row[1], fixed)
        self._show_m00_result()
        self._refresh_header()

    def _show_m00_result(self):
        entry = carto_m00.result_of(self.settings, self._m00_cnc)
        text = ("この機械: " + carto_m00.result_text(entry)) if self._m00_cnc and self._switch_mode() == "m00" else ""
        if self._switch_mode() == "split" and not self.x_launch.isChecked():
            text = "「CARTOの準備後、アプリが機械を起動する」に印が無いので、いまは決めた秒数待つ形で測ります。印を付けると、プログラムを分けて測ります"
        self.lbl_m00.setText(text)
        self.lbl_m00.setVisible(bool(text))

    def _sync_stage_rows(self):
        """いまの条件で実際に通る段だけ見せて、番号を振り直す（回転は ①②③ が無い／フルクロの傾斜はウォームが無い）。"""
        names = {0: "wheel", 1: "worm", 2: "repeat"}
        keys = [names[i] for i, _ in self.kinds()] + ["import"]
        if self._tilt():
            keys = ["send", "ref", "align"] + keys
        elif not self.x_launch.isChecked() or self.x_offline.isChecked():                      # 起動のチェックが無い回転は、アプリが自動では送らない。「送る…」を見せる（2026-12-22 送れずに困った）。つながない時は「見る・印刷…」
            keys = ["send"] + keys
        self.stages.rows["send"]["title"].setText("機械に打つプログラムを見る（人が打つ）" if self.x_offline.isChecked() else dict(self.STAGES)["send"])
        self.stages.show_only(keys)

    IMPORT_SECONDS = 60.0                              # 書き出して取り込む時間の目安

    M00_SWITCH_SECONDS = 65.0                          # B の切り替えの目安（CARTO の条件入れ→開始待ちの実績）

    def _make_plan(self, sections, names):
        """段 -> およその秒数。前の段からの切り替えの停止もその段に入れる。"""
        self._plan = {}
        for i, (c, name) in enumerate(zip(sections, names)):
            if self._tilt():
                lines = carto_nc.build_tilt([c], number=1, start_at=c.first, measure_feed=self.s_feed.value(),
                                            settle=self.s_settle.value(), **self._dwell_args())[0]
            else:
                lines = carto_nc.build([c], number=1, **self._dwell_args())[0]
            wait = 0.0 if i == 0 else self.M00_SWITCH_SECONDS if self._switch_mode() != "dwell" and self.x_launch.isChecked() else self.s_switch.value()
            self._plan[name] = carto_nc.seconds(lines) + wait

    def eta_text(self, key, n, total, now=None):
        """「全部の終わり 12:55ごろ・あと約8分」。測っている段の残り＋後の段＋取り込み。目安が無ければ ""。"""
        names = list(self._plan)
        if key == "import":
            left = self.IMPORT_SECONDS
        elif key in names:
            done = min(1.0, n / total) if total else 0.0
            left = self._plan[key] * (1.0 - done) + sum(self._plan[k] for k in names[names.index(key) + 1:]) + self.IMPORT_SECONDS
        else:
            return ""
        end = (now or datetime.now()) + timedelta(seconds=left)
        return f"全部の終わり {end:%H:%M}ごろ・あと約{max(1, round(left / 60))}分"

    def _show_eta(self, text):
        self.g_prog.setTitle("進み具合" + (f"　{text}" if text else ""))
        if self._mini is not None:
            self._mini.set_eta(text)

    # 窓の外（流れ）から段の進みを受ける。裏の糸から出すので Signal を通す
    stage = QtCore.Signal(str, str, int, int)          # 段の key, "now"|"points"|"done", 点数, 全部の点数（無ければ -1）
    failed = QtCore.Signal(str)
    link = QtCore.Signal(str, str)

    def _on_stage(self, key, event, n, total):
        total = None if total is None or total < 0 else total
        if key in ("wheel", "worm", "repeat"):                       # 測り始めたら、準備の段は済
            for k in ("send", "ref", "align"):
                if self.stages.state_of(k) in ("now", "wait") and self.stages.rows[k]["visible"]:
                    self.stages.set_state(k, "done")
        self.fail_row.hide()
        if event == "done" or (n and event == "points"):
            self._close_failure_dialog()
        if event == "done":
            self.stages.set_state(key, "done")
            self.now_band.show_text("次の段へ進んでいます" if key != "import" else "全部済みました。元の画面で結果を見てください",
                                    "now" if key != "import" else "done")
        else:
            self.stages.set_state(key, "now", done=n, total=total)
            where = carto_flow.repeat_place(self._repeat_c, n) if key == "repeat" else ""
            if key in ("wheel", "worm", "repeat") and not n and event != "points":
                name = dict(self.STAGES).get(key, "")
                self.now_band.show_text(f"{name}: CARTO の準備中です（条件を入れてから測り始めます）", "now")
            else:
                self.now_band.show_text(f"再現性 {where}" if where else self.NOW_TEXT.get(key, "測っています"), "now")
            if self._mini is not None and n:
                self._mini.set_alert(None)                  # 点が入った＝起動された。大きな案内を戻す
        self._eta = "" if (key, event) == ("import", "done") else self.eta_text(key, n, total) if event != "done" else self._eta
        self._show_eta(self._eta)
        self._push_mini()

    def _log_stamped(self, text):
        """窓の記録は、1行ごとに時刻（時:分:秒）を付ける（どこに時間がかかったか後で数えるため。2026-12-22）。"""
        self.log.appendPlainText(f"{time.strftime('%H:%M:%S')} {text}")

    PHASE_FILE = "CARTO通しの記録.txt"

    def _say_phase(self, text):
        """言葉から「いま何を待っているか」を、帯と小さい画面に別の文で出す。起動待ちは大きな字と音で知らせる。
        通しの言葉は時刻つきでファイルにも残す（小さい画面で窓が隠れても後で読める）。"""
        try:
            with open(self.PHASE_FILE, "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
        except OSError:
            pass
        alert, detail = None, ""
        if "機械の起動ボタン" in text and "押してください" in text and "★" not in text:
            alert = "機械の起動ボタンを押してください"
            detail = text.split("押してください", 1)[1].strip("（） ")          # 段ごとの起動: 「プログラムは O7922＝ウォームだけ」
            self.now_band.show_text("CARTO の準備ができました。" + alert + (f"（{detail}）" if detail else ""), "fail")
        elif text.startswith("★動き出しの向きが逆です"):
            alert = "行き過ぎの向きが逆です"
            detail = "この段の頭の呼び出し（M98P7901 のはずが M98P7902 になっていないか）を、機械の画面で見てください"
            self.now_band.show_text(alert + "。" + detail, "fail")
        elif text.startswith("★レーザーの光が弱くなりました"):
            alert = "レーザーの光が弱くなりました"
            detail = "一瞬で戻れば、そのまま続けてよい。何もしないでください。光が戻ったら自動で消えます"
            self.now_band.show_text(alert, "fail")
        elif text.startswith("★レーザーの光が戻りません"):
            alert = "光が戻りません。機械を止めてください"
            detail = ("1. 機械を止める（リセット）\n2. テーブルを始めた角度へ戻す\n3. レーザーを合わせ直す\n"
                      "4.「失敗した段だけやり直す」で、この段を測り直す")
            self.now_band.show_text("光が戻りません。機械を止めてください", "fail")
        elif text.startswith("光が戻りました"):
            self.now_band.show_text("光が戻りました。測定を続けています", "now")
            if self._mini is not None:
                self._mini.set_alert(None)
            self._push_mini()
            return
        elif text.startswith("★準備が間に合いません"):
            alert = "準備が間に合いません。機械を送り停止にしてください"
            self.now_band.show_text(alert, "fail")
        elif text.startswith("準備ができました。機械の送り停止を解除"):
            self.now_band.show_text("準備ができました。機械の送り停止を解除してください", "done")
        elif text.startswith("★XR20 の角度が"):
            alert = "角度がずれています。機械を動かす前に合わせてください"
            self.now_band.show_text(alert, "fail")
        elif text.startswith("★まだ点が取れていません"):
            alert = "点が取れていません。起動したか・レーザーが戻っているか見てください"
            self.now_band.show_text(alert, "fail")
        elif "CARTO に条件を入れています" in text:
            self.now_band.show_text("CARTO に条件を入れています。画面に触らないでください", "now")
        elif "リファレンスを取りました" in text:
            self.now_band.show_text("リファレンスが済みました。CARTO の準備を待っています", "now")
        elif "CARTO の準備ができました。アプリが機械を起動します" in text:
            self.now_band.show_text("機械を起動しています", "now")
        else:
            return
        if self._mini is not None:
            self._mini.set_alert(alert, detail)
        if alert:
            QtWidgets.QApplication.beep()
        self._push_mini()

    def _say_boundary(self, text):
        """リファレンスを取り終えた所から「開始角へ動かし…」の段（align_single の中の言葉。ここだけ文から見分ける）。"""
        if self.stages.state_of("ref") == "now" and "リファレンスを取りました" in text:
            self._on_stage("ref", "done", 0, -1)
            self._on_stage("align", "now", 0, -1)

    KIND_SHORT = {"data_loss": "データ途切れ", "failed": "テスト失敗", "laser": "光線遮断", "xr20": "XR20が切れた",
                  "machine": "機械が止まった", "not_zero": "0°にいない", "launch": "起動できない", "send": "送れなかった", "late": "準備が間に合わず",
                  "short_program": "プログラムが途中で終わった", "not_started": "機械が起動されない", "not_saved": "保存されない",
                  "screen": "CARTOの画面が読めない", "reference": "リファレンス失敗", "export": "書き出し失敗", "timeout": "時間切れ",
                  "stopped": "中止した", "points": "点が足りない", "resume": "次を起動できない", "unsure": "始まったか不明"}

    def _set_start_primary(self, on):
        """止まっている間は、濃紺の主ボタンを「失敗した段だけやり直す」に譲る（窓に主ボタンは1つ）。"""
        self.b_start.setObjectName("primary" if on else "")
        self.b_start.style().unpolish(self.b_start)
        self.b_start.style().polish(self.b_start)

    def _on_failed(self, text):
        kind, event = getattr(self, "_fail_info", None) or ("", None)
        self.b_fail_here.setVisible(kind == "not_zero")                 # 0° でなくて始めなかった時だけ出す
        self._fail_info = None
        key = self.stages.current()
        name = dict(self.STAGES).get(key, "") if key else ""
        point = f"{event['point']}点目付近" if event and event.get("point") and key in ("wheel", "worm", "repeat") else ""
        short = self.KIND_SHORT.get(kind, "止まりました") + (f"（{point}）" if point else "")
        if key is not None:
            self.stages.set_state(key, "fail", detail=short)
        self.now_band.show_text((f"{name}で止まりました: " if name else "") + text + (f"（{point}）" if point else ""), "fail")
        self._set_start_primary(False)
        self._eta = ""
        self._show_eta("")                                              # 止まったら、終わりの時刻は出さない
        self.fail_row.show()
        self._leave_mini()                                              # 止まったら元の大きさへ戻し、次に押す物を見せる
        self._push_mini()
        if self.x_offline.isChecked() and kind != "stopped":            # つながない時: 機械は止められないので、止め方と測り直しの窓を出す
            QtCore.QTimer.singleShot(0, lambda: self._offline_failed(key, kind, event))

    def _stage_reset(self, retry, first):
        """始める時の段の初期化。最初から＝全部まだ／途中から＝済んだ段は済のまま。"""
        self.stages.reset()
        self.fail_row.hide()
        self._set_start_primary(True)
        names = ("wheel", "worm", "repeat")
        if first and retry != "all":
            for i, _ in self.kinds():
                if i < first:
                    self.stages.set_state(names[i], "done", detail="済（前に測りました）")
        self.now_band.show_text("始めています", "now")

    def _stage_key(self, idx):
        return ("wheel", "worm", "repeat")[idx]

    # --- 右下の小さい画面（CARTO を動かしている間。設計 7-1） ---
    def _mini_panel(self):
        if self._mini is None:
            from .window_parts import MiniPanel
            self._mini = MiniPanel([(k, n) for k, n in self.STAGES], self.settings)
            self._mini.restore.connect(self._mini_restore)
            self._mini.stop.connect(self._stop.set)
            self._mini.reset.connect(self.b_reset.click)
        return self._mini

    def _enter_mini(self):
        if not self._mini_pref or self.settings.get("carto_mini") is False:
            return
        mini = self._mini_panel()
        self._push_mini()
        mini.set_hands_off(True)
        mini.set_alert(None)
        mini.set_eta(self._eta)
        mini.place()
        mini.show()
        self.hide()

    def _leave_mini(self):
        if self._mini is not None and self._mini.isVisible():
            self._mini.hide()
            self.show()
            self.raise_()

    def _mini_restore(self):
        self._mini_pref = False                                         # この測定の間は元の大きさのまま
        self._leave_mini()

    def _push_mini(self):
        if self._mini is None:
            return
        rows = self.stages.rows
        states = {}
        for key, _ in self.STAGES:
            r = rows[key]
            total = r["bar"].maximum() if not r["bar"].isHidden() else None
            states[key] = (r["state"], "", r["bar"].value() if total else 0, total)
        self._mini.set_state({k: v for k, v in states.items() if rows[k]["visible"]} | {k: ("wait", "", 0, None) for k in states if not rows[k]["visible"]},
                             self.lbl_title.text(), self.now_band.text().removeprefix("いま: "), self.now_band.kind)

    def _show_if_start(self, text):
        """起動してほしい時だけ前に出る。ずっと最前面だと CARTO のボタンを隠し、ほかの窓も押せなくなる（2026-12-18 実機）。"""
        if self._mini is not None and self._mini.isVisible():
            return                                   # 右下の小さい画面に同じ文が出ている。CARTO の画面を隠さない（2026-12-22 ゆうさん「始めるときCarto画面にしておいて」）
        if "起動ボタンを押してください" in text:
            self.raise_()
            self.activateWindow()

    def set_stage(self, loop_text, tilt):
        """切替の後: 回転／傾斜とフルクロ／セミクロを、その段にする（選ぶだけ。何も送らない）。"""
        changed = (self.c_kind.currentText() != ("傾斜" if tilt else "回転")) or self.c_loop.currentText() != loop_text
        self.c_kind.setCurrentText("傾斜" if tilt else "回転")
        self.c_loop.setCurrentText(loop_text)
        if changed and not self.b_stop.isEnabled():
            # 段が変わったら、前の段の「済」・赤い帯・記録を残さない（フル→セミで前の済と記録が残っていた。2026-12-24）
            try:
                self.stages.reset()
                self.fail_row.hide()
                self.log.clear()
                self.now_band.show_text("切り替えました。始める前です", "now")
                self._set_start_primary(True)
                if self._mini is not None:
                    self._mini.hide()
            except Exception:
                pass

    # --- 前回の条件を覚える（入れ替え・起動し直しのたびに入れ直さない。2026-12-21 ゆうさん「測定条件入れてるのにまたCARTOで入れるの？」） ---
    _SPINS = ("s_start", "s_end", "s_wheel", "s_span", "s_div", "s_points", "s_runs", "s_number")

    def _conditions_save(self, *_):
        if getattr(self, "_restoring", False):
            return
        d = {n: getattr(self, n).value() for n in self._SPINS}
        d.update(kind=self.c_kind.currentText(), loop=self.c_loop.currentText(), axis=self.e_axis.text().strip(),
                 rpos=self.e_rpos.text(), launch=self.x_launch.isChecked(), model=self.e_model.text().strip(),
                 machine=self.e_machine.text().strip())
        self.settings["carto_conditions"] = d
        try:
            self.remember()
        except Exception:
            pass

    def _conditions_restore(self):
        d = self.settings.get("carto_conditions")
        if isinstance(d, dict):
            self._restoring = True
            try:
                if d.get("kind") in ("回転", "傾斜"):
                    self.c_kind.setCurrentText(d["kind"])
                if d.get("loop"):
                    self.c_loop.setCurrentText(d["loop"])
                for n in self._SPINS:
                    if isinstance(d.get(n), (int, float)):
                        getattr(self, n).setValue(d[n])
                if d.get("axis"):
                    self.e_axis.setText(d["axis"])
                    self._axis_set = True
                self.e_rpos.setText(d.get("rpos") or "")
                self.x_launch.setChecked(bool(d.get("launch")))
                if self._tilt():
                    self._from_main = self._worm_from_main = True        # 覚えた刻み・ウォームを、切り替えの既定で上書きしない
            finally:
                self._restoring = False
        for n in self._SPINS:
            getattr(self, n).valueChanged.connect(self._conditions_save)
        self.c_kind.currentTextChanged.connect(self._conditions_save)
        self.c_loop.currentTextChanged.connect(self._conditions_save)
        self.e_axis.editingFinished.connect(self._conditions_save)
        self.e_rpos.editingFinished.connect(self._conditions_save)
        self.x_launch.toggled.connect(self._conditions_save)
        self.x_launch.toggled.connect(lambda _on: self._sync_stage_rows())
        self.x_launch.toggled.connect(self._switch_changed)
        self.x_offline.toggled.connect(self._offline_changed)
        self.x_each.toggled.connect(lambda on: self.settings.__setitem__("carto_offline_each", bool(on)))
        self._offline_changed()
        self._sync_rows()
        self._no_repeat_changed(self.x_no_repeat.isChecked())
        for n in ("s_tol", "s_stab", "s_feed", "s_settle", "s_dwell", "s_big_dwell", "s_big_deg", "s_switch", "s_jog_wait"):
            getattr(self, n).valueChanged.connect(lambda *_: self.remember())     # 秒数の設定も、変えたらすぐ保存

    def _lock_main_fields(self):
        """主画面から受け取った項目は、窓では直せない表示にする（同じ項目を2か所に入れさせない。2026-12-21 ゆうさん）。"""
        tip = "主画面の測定条件の値です。直すときは主画面で直してください（CARTO にもアプリがこの値を入れます）"
        for n in ("s_start", "s_end", "s_wheel", "s_span", "s_div", "s_points", "s_runs", "e_rpos"):
            w = getattr(self, n)
            w.setEnabled(False)
            w.setToolTip(tip)
        self._main_locked = True

    def set_axis(self, letter):
        """機械で決まった軸（回す軸）を入れる。"""
        letter = str(letter or "").strip().upper()[:1]
        if letter:
            self._axis_set = True
            self.e_axis.setText(letter)

    def apply_tilt_conditions(self, start, end, pitch, points, runs, *, worm_range=None, worm_pitch=None, positions=None):
        """主画面の傾斜の条件を入れる（傾斜にして、刻み・箇所数・回数・ウォーム・再現の位置まで）。"""
        self._from_main = True
        if not self._tilt():
            self.c_kind.setCurrentText("傾斜")
        self.s_start.setValue(start)
        self.s_end.setValue(end)
        self.s_wheel.setValue(pitch)
        self.s_points.setValue(points)
        self.s_runs.setValue(runs)
        if worm_range and worm_pitch and worm_pitch > 0:
            self._worm_from_main = True
            self.s_span.setValue(worm_range)
            self.s_div.setValue(max(1, int(round(worm_range / worm_pitch))))
        if positions is not None:
            self.e_rpos.setText(", ".join(f"{v:g}" for v in positions))
        self._lock_main_fields()

    def positions(self):
        """窓に入れた再現性の位置（小さい順）。空欄は None（等分）。読めなければ ValueError。"""
        text = self.e_rpos.text().replace("，", ",").replace("、", ",").replace("−", "-").replace("ー", "-").strip()
        if not text:
            return None
        try:
            vals = [float(t) for t in text.replace(",", " ").split()]
        except ValueError:
            raise ValueError("再現性の位置は、数字を , か空白で区切って入れてください（例: -40, 0, 45, 90, 130）")
        if len(vals) < 2:
            raise ValueError("再現性の位置は2か所以上入れてください")
        if any(b <= a for a, b in zip(vals, vals[1:])):
            raise ValueError("再現性の位置は、小さい順に・同じ位置を重ねずに入れてください")
        return vals

    def _tilt(self):
        return self.c_kind.currentText() == "傾斜"

    def _kind_changed(self, _text):
        tilt = self._tilt()
        self.s_start.setEnabled(tilt)
        self.s_end.setEnabled(tilt)
        self.s_feed.setEnabled(tilt)
        self._sync_rows()                                  # 回転では傾斜の角度・送りの欄は隠す（使えない欄を見せない）
        self.s_points.setValue(5 if tilt else 4)
        if not self._axis_set:
            self.e_axis.setText("B" if tilt else "A")
        self._loop_changed("")

    def _loop_changed(self, _text):
        """傾斜の刻みは登録（測定条件_種類別）のとおり: フルクロ 10°・セミクロ 5°。"""
        try:
            self._show_suffix()
        except Exception:
            pass
        if self._tilt():
            if not self._from_main:                        # 主画面の条件を入れたあとは、その刻みのまま
                self.s_wheel.setValue({"フルクロ": 10, "セミクロ": 5}.get(self.c_loop.currentText(), 5))
            if self.c_loop.currentText() == "セミクロ" and not self._worm_from_main:   # ウォーム 0.5°×5°（2026-12-18 利用者）
                self.s_span.setValue(5)
                self.s_div.setValue(10)

    def _auto_read(self):
        """刻みが 0.002° 以下は CARTO の取得では帰りが取れないので、読み取りを選んでおく。"""
        self.x_read.setChecked(self.s_span.value() / max(1, int(self.s_div.value())) <= 0.002 + 1e-9)

    def worm_conditions(self):
        return self._with_capture_values(carto_run.worm(self.s_span.value(), int(self.s_div.value())))

    def _with_capture_values(self, c):
        """窓の公差・安定範囲を条件に入れる。安定範囲は、一度も変えていなければ CARTO の欄に触らない。"""
        stab = carto_nc.stability_value(self.s_stab.value())
        touch = bool(self.settings.get("carto_stability_changed")) or abs(stab - carto_nc.CARTO_STABILITY) > 1e-9
        return replace(c, fixed_tolerance=carto_nc.tolerance_value(self.s_tol.value()), stability=stab if touch else None)

    def _stability_changed(self, v):
        self.settings["carto_stability"] = float(v)
        self.settings["carto_stability_changed"] = True

    # --- 条件 ------------------------------------------------------------------
    def sections(self):
        points, runs = int(self.s_points.value()), int(self.s_runs.value())
        worm = carto_run.worm(self.s_span.value(), int(self.s_div.value()))
        if self._tilt():
            start, end = self.s_start.value(), self.s_end.value()
            all_ = (carto_run.tilt_wheel(start, end, self.s_wheel.value()), worm,
                    carto_run.tilt_repeat(start, end, points, runs, positions=self.positions()))
        else:                                             # 読み取りのウォームも、ホイール・再現性と同じ1本で続けて測る（2026-12-22）
            all_ = (carto_run.wheel(self.s_wheel.value()), replace(worm, read=self.x_read.isChecked()), carto_run.repeat(points, runs))
        return [self._with_capture_values(all_[i]) for i, _ in self.kinds()]

    def kinds(self):
        """sections() と同じ並びの (何番目の区切りか, 名前)。今回の傾斜フルクロは特別なスケールでウォームを測らない
        （2026-12-18 利用者）。"""
        all_ = [(0, "ホイール"), (1, "ウォーム"), (2, "再現性")]
        if self.x_no_repeat.isChecked():                              # 再現性の無い型式（RBS。2026-12-23 ゆうさん）
            all_ = all_[:2]
        if self._tilt() and self.c_loop.currentText() == "フルクロ":
            return [k for k in all_ if k[0] != 1]
        return all_

    def chosen(self):
        """「どこから測るか」から後ろの (条件, 題名)。規格外の段だけ測り直すとき（self.only）は、その段だけ。"""
        first = self.c_from.currentIndex()
        only = getattr(self, "only", None)
        picked = [(c, t) for (i, _), c, t in zip(self.kinds(), self.sections(), self.titles())
                  if i >= first and (only is None or i in only)]
        return [c for c, _ in picked], [t for _, t in picked]

    def auto_suffix_args(self):
        """条件から決まる末尾の素。傾斜セミクロ=TY・フルクロ=CTY（2026-12-18 ゆうさん）。駆動装置・クランプは主画面の条件から。"""
        base = {}
        try:
            base = dict(self.suffix_args() or {}) if self.suffix_args else {}
        except Exception:
            base = {}
        motor = base.get("motor") if base.get("motor") in ("driver", "temp", "normal") else "normal"
        kinds = []
        if self.c_loop.currentText() == "フルクロ":
            kinds.append("close")
        if self._tilt():
            kinds.append("tilt_set")
        elif "close" in kinds:                              # 回転のフルクロは CRY（クローズ＋回転完組。2026-12-22 ゆうさん「266493CRY」）
            kinds.append("rotary_set")
        extra = ["tilt_set"] if self._tilt() else (["rotary_set"] if "rotary_set" in kinds else [])
        try:
            SS.suffix(motor, bool(base.get("clamp")), kinds)
        except ValueError:
            motor, kinds = "normal", (["close"] if "close" in kinds else []) + extra
        return dict(motor=motor, clamp=bool(base.get("clamp")), kinds=kinds, multi_axis=1, ng=0)

    def current_suffix(self):
        """窓の機番に付ける末尾。人が表で選んでいればそれ、無ければ条件から。"""
        if not self._suffix_user:
            self.suffix_sel.__init__(**self.auto_suffix_args())
        try:
            return self.suffix_sel.suffix()
        except ValueError:
            return ""

    def _show_suffix(self):
        tail = self.current_suffix()
        self.lbl_suffix.setText(f"→ 末尾 {tail or 'なし'}")

    def pick_suffix(self):
        from .serial_suffix_ui import SuffixDialog
        self.current_suffix()
        dlg = SuffixDialog(self, self.e_machine.text().strip(), self.suffix_sel)
        if dlg.exec() == QtWidgets.QDialog.Accepted:
            self._suffix_user = True
        self._show_suffix()

    def titles(self):
        machine = self.e_machine.text().strip()
        tail = self.current_suffix()
        machine = with_tail(machine, tail, self._suffix_user)                              # 機番の末尾（社内の表）。もう付いていれば重ねない
        head = f"{self.e_model.text().strip()}_{machine}"
        if self._tilt():
            head += "_傾斜"
        if self.c_loop.currentIndex():
            head += f"_{self.c_loop.currentText()}"
        return [f"{head}_{name}" for _, name in self.kinds()]

    def numbers(self):
        """送るプログラム番号。C（段ごとに分ける）は段の数だけ続き番号、ほかは1本。"""
        n = int(self.s_number.value())
        return [n + i for i in range(1 + len(self.build_program()[2]))] if self._switch_mode() == "split" else [n]

    def hold_seconds(self):
        """開始角で止まる秒数＝ジョグで合わせる待ち＋CARTO の準備の余裕。"""
        return float(self.settings.get("carto_jog_wait") or 300.0) + HOLD_EXTRA

    def _dwell_args(self):
        return dict(dwell_s=self.s_dwell.value(), big_dwell_s=self.s_big_dwell.value(), big_deg=self.s_big_deg.value())

    def build_program(self, mode=None):
        """(プログラムの中身, 測る回数, M00 ごとの止まるはずの角度)。mode: "dwell"（A）・"m00"（B）・"split"（C）。無ければ窓の選び方。"""
        mode = mode or self._switch_mode()
        if not self.x_launch.isChecked():
            mode = "dwell"
        if self.x_read.isChecked() and self._tilt():
            lines, shots = carto_nc.build_read(self.worm_conditions(), number=int(self.s_number.value()),
                                               axis=self.e_axis.text().strip().upper() or "A")
            return carto_nc.nc_bytes(lines), shots, []
        axis = self.e_axis.text().strip().upper() or "A"
        common = dict(number=int(self.s_number.value()), axis=axis, switch_dwell=self.s_switch.value(),
                      switch_mode="m00" if mode == "split" else mode,          # C は B の形を作ってから、M00 の所で分ける
                      **self._dwell_args())
        if self._tilt():
            lines, shots = carto_nc.build_tilt(self.chosen()[0], return_to=0.0, measure_feed=self.s_feed.value(),
                                               settle=self.s_settle.value(), **common)
            if mode == "dwell":
                lines = carto_nc.single_program(lines, self.hold_seconds())   # 1本: 開始角へ → ジョグで合わせる待ち → 測定
        else:
            lines, shots = carto_nc.build(self.chosen()[0], **common)
        stops = carto_nc.m00_positions(lines) if mode != "dwell" else []
        if mode == "split":
            parts = carto_nc.split_sections(lines, int(self.s_number.value()))
            lines = ["%"] + [ln for part in parts for ln in part] + ["%"]
        return carto_nc.nc_bytes(lines), shots, stops

    def program(self):
        data, shots, _stops = self.build_program()
        return data, shots

    # --- 実行 ------------------------------------------------------------------
    def _go_swap(self):
        self.b_swap.setVisible(False)
        self.parent().start_semi_swap()

    def _busy(self, on):
        if on:
            self.b_swap.setVisible(False)
        self.b_send.setEnabled(not on)
        self.b_start.setEnabled(not on)
        self.b_export.setEnabled(not on)
        self.b_pick.setEnabled(not on)
        self.b_check.setEnabled(not on)
        self.b_m00_test.setEnabled(not on)
        self.c_from.setEnabled(not on)
        self.b_stop.setEnabled(on)
        self.b_retry_step.setEnabled(not on)
        self.b_retry_all.setEnabled(not on)
        self.b_retry_ng.setEnabled(not on)
        for b, act in getattr(self, "_menu_actions", ()):
            act.setEnabled(not on)
        self.b_retry_menu.setEnabled(not on)
        self.b_import_menu.setEnabled(not on)
        for g in (self.g_product, self.g_range, self.g_machine, self.fold.content):
            g.setEnabled(not on)                           # 測っている間は左の欄を押せなくする
        self.b_fail_step.setEnabled(not on)
        self.b_fail_all.setEnabled(not on)
        self.b_fail_here.setEnabled(not on)
        if not on:
            self.lbl_hands_off.hide()
            if self._mini is not None:
                self._mini.hide()
            if self.isHidden() and self._mini_was_shown:
                self.show()
                self.raise_()
            self._mini_pref = True
            self._mini_was_shown = False

    def _run(self, work, hands_off=False):
        self._stop.clear()
        self._busy(True)
        self.lbl_hands_off.setVisible(bool(hands_off))    # アプリが CARTO を動かす間は、触らないよう大きく出す
        mini, self._want_mini = self._want_mini, False
        if hands_off and mini:
            self._mini_was_shown = self._mini_pref and self.isVisible()
            if self._mini_was_shown:
                self._enter_mini()                        # 右下の小さい画面へ（CARTO の画面を隠さない）

        def body():
            try:
                work()
            except Exception as e:                # 画面に理由を出す（黙って止まらない）
                self.said.emit(f"止まりました: {e}")
                self.failed.emit(str(e))
            finally:
                self.link.emit(self._chip_text(""), "none")
                self.done.emit()

        self._thread = threading.Thread(target=body, daemon=True)
        self._thread.start()
        if hands_off:                                     # 同じ所で止まり続けたら、窓に「どこで」を出す（2026-12-22 条件入れで3分以上、何も出ずに止まった）
            carto_run.WHERE.update(text="", since=0.0)
            threading.Thread(target=self._watchdog, args=(self._thread,), daemon=True).start()

    STUCK_AFTER = 45.0
    STUCK_AGAIN = 60.0

    def _watchdog(self, thread, sleep=time.sleep, clock=time.monotonic):
        told = 0.0
        while thread.is_alive():
            sleep(5.0)
            where, since = carto_run.WHERE["text"], carto_run.WHERE["since"]
            if not where or not since:
                continue
            now = clock()
            if now - since >= self.STUCK_AFTER and now - told >= self.STUCK_AGAIN:
                told = now
                self.said.emit(f"★{int(now - since)}秒、同じ所で止まっています: {where}。CARTO の画面に窓（警告・確認）が出ていないか、"
                               "XR20 とレーザーの状態を見てください。出ていれば閉じると進みます")

    def _connect(self):
        client = focas_client.make_client(self.settings)
        client.start()
        self._machine_unit = ""
        self.link.emit(self._chip_text("つながっています"), "ok")
        client.call("connect", {"host": self.settings.get("focas_host"),
                                "port": int(self.settings.get("focas_port", 8193) or 8193),
                                "families": dict(self.settings.get("focas_families") or {})})
        got = carto_unit.read_unit(client, self.settings)           # 機械を読んで号機を決める（IP からは決めない）
        self._machine_unit = got["unit"]
        self._read_units = got["units"]
        if got["unit"]:
            self.said.emit(f"つないだ機械は {got['unit']}号機 です（各軸のアンプ容量 2165 をマスタと照らして決めました）")
        else:
            self.said.emit("つないだ機械が何号機かは、機械を読んでも決まりませんでした（号機は表示しません）")
        self.link.emit(self._chip_text("つながっています"), "ok")
        return _UnitByHostClient(client, self.settings, unit=got["unit"], units=got["units"])

    def missing_names(self):
        """通しを始める前に入っていなければならない名前の条件。足りない物の名前のリスト（2026-12-21 18号機:
        機番の末尾もセミ/フルも無いまま CARTO へ進め、保存の名前が違うものになりかけた）。"""
        out = []
        if not self.e_model.text().strip():
            out.append("型式")
        if not self.e_machine.text().strip():
            out.append("機番")
        if self.c_loop.currentIndex() == 0:
            out.append("フルクロ/セミクロ（「指定なし」のまま）")
        if self._tilt() and self.e_machine.text().strip() and not self.current_suffix() \
                and not any(ch.isalpha() for ch in self.e_machine.text().strip()):
            out.append("機番の末尾（傾斜は T・TY・CTY など）")
        return out

    def _conditions_ok(self):
        """窓の条件が使えるか。読めない位置の入力は理由を出して False。"""
        try:
            self.sections()
        except ValueError as e:
            self.said.emit(str(e))
            return False
        return True

    def send(self):
        self.pull_main()
        if self.x_offline.isChecked():
            return self._show_programs()                     # つながない時は送らない。人が打つプログラムを画面に出す
        if not self._conditions_ok():
            return
        data, shots = self.program()
        number = int(self.s_number.value())
        nums = self.numbers()
        names = "・".join(f"O{n}" for n in nums) + ("（段ごとに分けたプログラムです）" if len(nums) > 1 else "")
        ask = (f"機械（{self.settings.get('focas_host')}）に {names} を送ります。\n"
               f"回す軸: {self.e_axis.text().upper()}　測る回数: {shots}\n（{self.c_from.currentText()}）")
        if QtWidgets.QMessageBox.question(self, "プログラムを送る", ask) != QtWidgets.QMessageBox.Yes:
            return
        self.remember()

        def work():
            client = self._connect()
            try:
                ident = client.call("identify")
                self.said.emit("機械の控えを取っています")
                root = focas_backup.resolve_root({"focas_backup_dir": self.settings.get("focas_backup_dir", "")})
                res = focas_backup.take_backup(client, root, self.settings, purpose="書込前",
                                               host=self.settings.get("focas_host"), only_programs=set(nums))
                common = dict(folder=self.settings.get("focas_prog_folder") or focas_ops.DEFAULT_PROG_FOLDER,
                              cnc_id=ident.get("cnc_id"), backup_info=focas_backup.load_info(Path(res.folder)),
                              allowed=focas_ops.DEFAULT_ALLOWED_ALARMS)
                plan = focas_ops.check_program_send(client, data, carto_nc.fanuc.DEFAULT_EOB, **common)
                if any(focas_ops.FULL_TEXT in r for r in plan.get("reasons") or []):
                    g = focas_ops.capacity_guidance(client)
                    self.said.emit("送れません: " + (g["text"] or focas_ops.FULL_TEXT))
                    self.alert.emit(g["text"] or focas_ops.FULL_TEXT)
                    return
                overwrite = False
                if plan.get("overwrite_needed") and not plan.get("reasons"):
                    existing = [p["number"] for p in plan["programs"] if p["exists"]]
                    ident_id = common["cnc_id"]
                    if existing and all(sent_programs.is_ours(self.settings, ident_id, common["folder"], n) for n in existing):
                        overwrite = True                 # このアプリが前に送ったものだけは、確認なしで入れ替える（控えは上で取り済み。2026-12-21 ゆうさん）
                        self.said.emit("機械にある " + "・".join(f"O{n}" for n in existing)
                                       + " は、このアプリが前に送ったものなので、控えを取ったうえで自動で入れ替えます")
                    else:
                        others = "・".join(f"O{n}" for n in existing if not sent_programs.is_ours(self.settings, common["cnc_id"], common["folder"], n))
                        overwrite = self._confirm(f"機械にはもう {others or f'O{number}'} があります（このアプリが送ったものではありません）。入れ替えますか？")
                    if not overwrite:
                        self.said.emit("送るのをやめました")
                        return
                result = focas_ops.run_program_send(client, data, carto_nc.fanuc.DEFAULT_EOB,
                                                    approved=True, overwrite=overwrite, **common)
                sent_programs.record(self.settings, result, cnc_id=ident.get("cnc_id"), folder=common["folder"],
                                     machine=self.e_machine.text(), host=self.settings.get("focas_host"),
                                     port=int(self.settings.get("focas_port", 8193) or 8193))
                self.said.emit(send_message(result, number))
                if result.get("full"):                      # 「データ不正」と断られた: 登録数がいっぱい
                    self.alert.emit(next((str(i.get("note")) for i in result.get("items", []) if i.get("note")), focas_ops.FULL_TEXT))
            finally:
                client.close()

        self._run(work)

    def _send_data(self, client, data, nums, number):
        """控えを取って1本送る（①と同じ手順。確認の窓は出さない: このアプリが前に送った番号は自動で入れ替え、他は人に聞く）。戻り (成功か, 一言)。"""
        ident = client.call("identify")
        try:                                     # 機械の中が送る中身と全部同じなら送らない（違う時だけ送り直す）
            states = focas_ops.inspect_programs(client, data, carto_nc.fanuc.DEFAULT_EOB,
                                                folder=self.settings.get("focas_prog_folder") or focas_ops.DEFAULT_PROG_FOLDER)
        except Exception:
            states = {}
        if states and all(v == "same" for v in states.values()):
            self.said.emit("機械の中の " + "・".join(f"O{n}" for n in sorted(states)) + " は送る中身と同じです。送りません")
            return True, "もう入っています（送りません）"
        self.said.emit("機械の控えを取っています")
        root = focas_backup.resolve_root({"focas_backup_dir": self.settings.get("focas_backup_dir", "")})
        res = focas_backup.take_backup(client, root, self.settings, purpose="書込前",
                                       host=self.settings.get("focas_host"), only_programs=set(nums))
        common = dict(folder=self.settings.get("focas_prog_folder") or focas_ops.DEFAULT_PROG_FOLDER,
                      cnc_id=ident.get("cnc_id"), backup_info=focas_backup.load_info(Path(res.folder)),
                      allowed=focas_ops.DEFAULT_ALLOWED_ALARMS)
        plan = focas_ops.check_program_send(client, data, carto_nc.fanuc.DEFAULT_EOB, **common)
        if plan.get("reasons"):
            return False, " / ".join(str(r) for r in plan["reasons"])
        overwrite = False
        if plan.get("overwrite_needed"):
            existing = [p["number"] for p in plan["programs"] if p["exists"]]
            overwrite = bool(existing) and all(sent_programs.is_ours(self.settings, common["cnc_id"], common["folder"], n) for n in existing)
            if not overwrite:
                others = "・".join(f"O{n}" for n in existing if not sent_programs.is_ours(self.settings, common["cnc_id"], common["folder"], n))
                overwrite = self._confirm(f"機械にはもう {others or f'O{number}'} があります（このアプリが送ったものではありません）。入れ替えますか？")
            if not overwrite:
                return False, "送るのをやめました"
        result = focas_ops.run_program_send(client, data, carto_nc.fanuc.DEFAULT_EOB,
                                            approved=True, overwrite=overwrite, **common)
        sent_programs.record(self.settings, result, cnc_id=ident.get("cnc_id"), folder=common["folder"],
                             machine=self.e_machine.text(), host=self.settings.get("focas_host"),
                             port=int(self.settings.get("focas_port", 8193) or 8193))
        msg = send_message(result, number)
        return bool(result.get("ok")), msg

    def _make_room(self, client, holder, use, number, nums, freed):
        """枠（登録できる本数）が足りなければ、消して後で戻すか・1本の形で測るか・やめるかを人に聞く。戻り (送ってよいか, 理由)。
        「はい」が押されるまで何も消さない（2026-12-23 ゆうさん。中身は prog_slots.py）。"""
        folder = self.settings.get("focas_prog_folder") or focas_ops.DEFAULT_PROG_FOLDER
        eob = carto_nc.fanuc.DEFAULT_EOB
        try:
            need = prog_slots.shortage(client, holder["data"], eob, folder)
        except Exception as e:                            # 読めなければ、今までどおり送る時の点検に任せる
            self.said.emit(f"プログラムの空きを読めませんでした（送る時にもう一度確かめます）: {getattr(e, 'message', e)}")
            return True, ""
        if not need["short"]:
            return True, ""
        self.said.emit(f"機械に入れられるプログラムは、あと {need['left']} 本です。新しく {len(need['new'])} 本入れるので、{need['short']} 本分足りません")
        found, cnc_id, main = {"items": [], "notes": []}, "", None
        try:
            cnc_id, main = client.call("identify").get("cnc_id"), focas_ops.main_program_number(client)
            self.said.emit("機械のプログラムを全部読んで、控えを取っています（消してよい物を調べます）")
            root = focas_backup.resolve_root({"focas_backup_dir": self.settings.get("focas_backup_dir", "")})
            res = focas_backup.take_backup(client, root, self.settings, purpose="枠を空ける前", host=self.settings.get("focas_host"), dumps=())
            found = prog_slots.candidates(res.folder, res.info, folder, keep=nums, main=main)
        except Exception as e:
            found["notes"].append(f"控えか、消してよい物の確かめができませんでした: {getattr(e, 'message', e)}")
        can_one = False
        if holder["mode"] == "split" and holder["forms"]:
            try:
                can_one = not prog_slots.shortage(client, holder["forms"]["dwell"][0], eob, folder)["short"]
            except Exception:
                pass
        kind, items = self._ask_slots(need, found, can_one)
        if kind == "one":
            use("dwell")
            self.said.emit("消さずに、1本のプログラム（決めた秒数待つ形）で測ります")
            return True, ""
        if kind != "free":
            return False, "プログラムを入れる場所が足りないので、やめました（何も消していません）"
        freed.append(1)                                   # 途中で止まっても戻す
        try:
            prog_slots.free(client, self.settings, items, cnc_id=cnc_id, folder=folder, temp=need["new"], approved=True,
                            host=self.settings.get("focas_host"), port=int(self.settings.get("focas_port", 8193) or 8193),
                            unit=self._machine_unit, say=self.said.emit)
        except Exception as e:
            return False, f"プログラムを消す所で止めました: {getattr(e, 'message', e)}"
        return True, ""

    def _ask_slots(self, need, found, can_one):
        answer, ready = [("stop", [])], threading.Event()
        self.ask_slots.emit((need, found, can_one), (answer, ready))
        ready.wait()
        return answer[0]

    def _on_ask_slots(self, what, box):
        answer, ready = box
        try:
            unit = f"{self._machine_unit}号機" if getattr(self, "_machine_unit", "") else ""
            dlg = prog_slots_ui.SlotChoice(self, what[0], what[1], can_one=what[2], unit=unit)
            dlg.exec()
            answer[0] = dlg.choice
        finally:
            ready.set()

    def _restore_before(self, client, cnc_id):
        """測り始める前: この機械に、前に消してまだ戻していない物があれば、先に戻すか聞く。"""
        rec = prog_slots.load(self.settings, cnc_id) if cnc_id else None
        if rec and rec["items"]:
            what = prog_slots.names(rec["items"])
            self.said.emit(f"★前に消した {what} を、まだこの機械に戻していません")
            if self._confirm(f"前に測るために消した {what} を、まだこの機械に戻していません。\n測る前に戻しますか？（「いいえ」なら、戻さずに測ります。一覧は残ります）"):
                prog_slots.restore(client, self.settings, cnc_id, say=self.said.emit, wait=0)

    def _restore_slots(self, client):
        """測り終わり・失敗・中止のあと: 測定用のプログラムを消して、消した物を戻す。切れていたら1回だけつなぎ直す。"""
        again = None
        try:
            try:
                cnc_id = client.call("identify").get("cnc_id")
            except Exception:
                self.said.emit("機械とのつながりが切れているので、つなぎ直して、消したプログラムを戻します")
                client = again = self._connect()
                cnc_id = client.call("identify").get("cnc_id")
            res = prog_slots.restore(client, self.settings, cnc_id, say=self.said.emit)
            if not res["ok"]:
                self.slot_alert.emit("消したプログラムを、まだ全部は戻していません。\n" + "\n".join(res["lines"][-3:]))
        except Exception as e:
            self.said.emit(f"★消したプログラムを、まだ戻していません: {getattr(e, 'message', e)}")
            self.slot_alert.emit("消したプログラムを、まだ機械に戻していません。\n機械とつながったら、下の「消したプログラムを、まだ機械に戻していません ▶ 戻す」を押してください。")
        finally:
            if again is not None:
                again.close()

    def reset_now(self):
        """リセットボタン。測定の最中でも押せる（別につないで機械をリセットする。止めるだけで、0°へは戻さない）。"""
        if self.x_offline.isChecked():                       # 小さい画面のリセットから来た時
            self.said.emit("機械につながっていないので、アプリからは止められません。機械の操作盤でリセットを押してください")
            return

        def run():
            try:
                client = self._connect()
                try:
                    carto_reset.reset(client, self.said.emit)
                finally:
                    client.close()
            except Exception as e:
                self.said.emit(f"★リセットできませんでした: {e}")
        self.said.emit("機械をリセットします")
        threading.Thread(target=run, daemon=True).start()

    def test_m00(self):
        """「この機械でBを試す」: 軸が動かない約20秒のプログラムで、M00 からアプリが再開できるかを確かめる。"""
        number = int(self.s_number.value())
        if not self._confirm(f"約20秒の試しをします。軸は1つも動きません。\n機械（{self.settings.get('focas_host')}）に O{number} を送り"
                             "（控えを取ります）、起動 → M00 で止まる → アプリが再開、を2回確かめます。\n機械はメモリ運転で、リセット状態ですか？"):
            return
        self.remember()

        def work():
            client = self._connect()
            try:
                cnc_id = str((client.call("identify") or {}).get("cnc_id") or "")
                self._m00_cnc = cnc_id
                ok, why = preflight(client)
                if not ok:
                    self.said.emit(why)
                    return
                ok, msg = carto_m00.test_resume(
                    client, number, lambda data: self._send_data(client, data, {number}, number), say=self.said.emit,
                    settings=self.settings, cnc_id=cnc_id, remember=self.remember, stop_requested=self._stop.is_set)
                self.said.emit(("OK: " if ok else "★") + msg)
                self.m00_tested.emit(ok)
            finally:
                client.close()

        self._run(work)

    m00_tested = QtCore.Signal(bool)

    def _on_m00_tested(self, ok):
        if ok:
            self.c_switch_mode.setCurrentIndex(max(self.c_switch_mode.currentIndex(), self.c_switch_mode.findData("m00")))       # 窓に B は無い（あるのは試験だけ）
        self._show_m00_result()

    def _xr20_to_zero(self, capture, say):
        """やり直しのとき: XR20 を CARTO のジョグで 0° へ寄せる（そのあと 0° でリファレンスが取れる）。部品が無ければ手で。"""
        if hasattr(capture, "recover_home"):
            capture.recover_home(say)
        jog = capture.align_jog(dump_path="CARTOジョグの部品.txt")
        if jog is None:
            say("★ジョグの部品が見つかりません。CARTO のジョグで XR20 を 0° の光に合わせてください")
            return
        from . import xr_jog
        done, err, sec = xr_jog.follow(jog, 0.0, say=say, stop_requested=self._stop.is_set,
                                       max_seconds=float(self.settings.get("carto_jog_wait") or 300.0))
        say(f"XR20 を 0° へ {sec:.0f} 秒で寄せました（差 {err:+.2f}°）" if done else "XR20 を 0° へ寄せきれませんでした。手でジョグを合わせてください")

    def check_pc(self):
        """新しいPC・違う画面で最初に押す。条件を入れて読み戻すだけ（測定は始めない・機械も XR20 も要らない）。"""
        c = self.sections()[0]
        settle = self.s_settle.value()

        def work():
            self.said.emit("CARTO に試しの条件を入れます。終わるまでマウスとキーに触らないでください")
            carto_app.open_capture(say=self.said.emit, need_xr20=False)
            capture = carto_run.Capture()
            capture.settle = settle
            try:
                capture.set_targets(c)
                self.said.emit("ターゲットの欄: 入りました")
                capture.set_tolerance(c)
                self.said.emit("公差・安定時間・安定範囲の欄: 入りました")
            finally:
                capture.release()
            self.said.emit("このPCで条件の入力ができます（テスト名の欄は、実際の保存のときに確かめます）")
            carto_app.close_all(say=self.said.emit)

        self._run(work, hands_off=True)

    def _offline_watch(self, capture, say):
        """機械につながない通し: 機械は読まず、CARTO の「テストを完了しました」で段の終わりを決める。"""
        watch = carto_flow.NoMachineWatch(capture, say=say)
        watch.axis = self.e_axis.text().strip().upper()[:1]
        notes = list(getattr(self, "_offline_notes", []) or [])
        watch.ask_each = bool(getattr(self, "_offline_each", False))
        watch.start_note = lambda i: notes[i] if i < len(notes) else ""
        return watch

    def _watch(self, client, say):
        """機械の見張り。運転中なのに軸が動かないときは、PMC の信号から理由を画面に出す（読むだけ）。"""
        from . import stall_check
        try:
            names = (client.call("identify") or {}).get("axis_names") or []
        except Exception:
            names = []
        axis = self.e_axis.text().strip().upper()
        watch = carto_flow.MachineWatch(client, stall=lambda: stall_check.explain(client, names, axis), say=say)
        watch.axis = axis[:1]
        return watch

    def _capture(self, settle):
        capture = carto_run.Capture()
        capture.settle = settle
        capture.popup_log = self.said.emit
        return capture

    def start_read(self):
        """CARTO の取得は使わず、停止のたびに画面の角度を読んでウォームの結果を作る。"""
        c = self.worm_conditions()
        name = f"{self.titles()[1]}.rta"
        self.said.emit("始めます。合図が出てから機械の起動を押してください")

        def work():
            client = self._connect()              # 読むだけ
            try:
                carto_app.open_capture(say=self.said.emit)
                capture = carto_run.Capture()
                capture.recover_home(self.said.emit)     # 前のテストが実行中のまま残っていれば終わらせる
                capture.reference()
                if carto_read.parse_angle(capture.angle_text()) is None:
                    raise carto_run.CartoError("screen", "CARTO の角度の表示が出ていません（XR20 とレーザーを確かめてください）")
                capture.release()
                self.said.emit("機械の起動ボタンを押してください")
                values = carto_read.read_stops(
                    client, lambda: carto_read.parse_angle(capture.angle_text()), 2 * c.targets,
                    say=self.said.emit, stop_requested=self._stop.is_set)
            finally:
                client.close()
            folder = Path(self.settings.get("save_root") or "測定データ")
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / name
            raw = folder / (Path(name).stem + "_読んだ値.txt")      # 計算の前の値も残す
            raw.write_text("\n".join(f"{v:.5f}" for v in values) + "\n", encoding="utf-8")
            path.write_text(carto_read.to_rta(c, values), encoding="utf-8")
            self.exported.emit([str(path)])
            carto_app.close_all(say=self.said.emit)

        self._want_mini = True                            # 通しの本体だけ、右下の小さい画面へ（リセット・確かめ等の短い操作では出さない）
        self._run(work, hands_off=True)

    def _read_path(self, title):
        return Path(self.settings.get("save_root") or "測定データ") / f"{title}.rta"

    def _read_section(self, client, capture, i, c, title, say, on_count, start_machine, waiting=True):
        """通しの中の、画面の角度を読んで測る段（0.002°刻みのウォーム）。読んだ値はその場でファイルに残す。"""
        read = lambda: carto_read.parse_angle(capture.angle_text())      # noqa: E731
        if read() is None:
            raise carto_run.CartoError("screen", "CARTO の角度の表示が出ていません（XR20 とレーザーを確かめてください）")
        say(f"{title}: 止まるたびに画面の角度を読みます（{2 * c.targets} 回）")
        start_machine()
        values = carto_read.read_stops(client, read, 2 * c.targets, say=say, stop_requested=self._stop.is_set,
                                       skip_current=i > 0 and waiting, on_count=on_count)
        path = self._read_path(title)
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = path.with_name(f"{path.stem}_読んだ値_{time.strftime('%Y%m%d_%H%M%S')}.txt")      # 計算の前の値も残す
        raw.write_text("\n".join(f"{v:.5f}" for v in values) + "\n", encoding="utf-8")
        path.write_text(carto_read.to_rta(c, values), encoding="utf-8")

    def start(self, checked=False, retry=None, here=False):
        """retry: None=通常 / "step"=失敗した段だけ / "all"=最初から（リセット・0°戻し・光合わせまでアプリが通す）。
        ②1つで、プログラムを送る（被ったら控えを取って自動で入れ替え）→ つなぐ → 0° でなければリセットして戻す → リファレンス → 起動 → 測定 → 書き出して取り込む、まで進める。
        here（回転だけ。その回だけ有効）: 0° へ戻さず、今の位置を測定の 0° として始める（2026-12-22 ゆうさん「その位置でやって今回は」）。"""
        self.pull_main()                                  # 主画面の測定条件を受け取り直す（窓で入れ直させない）
        self._close_failure_dialog()
        if retry in (None, "all"):
            self._ng_done = set()                         # 新しい測定: 規格外の測り直しの数え直し
        if retry == "all":
            self.c_from.setCurrentIndex(0)
        if self.x_read.isChecked() and self._tilt():      # 傾斜の読み取りは、ウォームだけの別の測り方のまま
            return self.start_read()
        lack = self.missing_names()
        if lack:
            self.said.emit("始めません。次が入っていません: " + "・".join(lack) + "。主画面か、この窓で入れてから押してください")
            return
        if not self._conditions_ok():
            return
        first = self.c_from.currentIndex()
        sections, titles = self.chosen()
        if any(not c.uniform for c in sections):
            self.said.emit("再現性の位置が等間隔ではありません。CARTO の窓には「最初・最後・間隔」しか入れられないので、"
                           "①でプログラムだけ送り、CARTO のターゲットは手で入れてください（アプリの自動測定は始めません）")
            return
        settle = self.s_settle.value()
        self.remember()
        if self._tilt() and retry:
            if not self._confirm("やり直します。アプリが 機械をリセット → 0° へ戻す → プログラムを送り直す → XR20 を 0° の光に寄せる "
                                 "→ 0° でリファレンス → 測定、まで進めます。\n（レーザー本体が 0° の位置に合ったままであること）\nよいですか？"):
                return
        elif self._tilt():
            angle = f"{sections[0].first:g}"
            m00_note = ("\n\n待ち方はB: 機械は M00 で止まります。CARTO の準備ができるたびに、アプリが起動信号を入れて続きを動かします。"
                        if self._switch_mode() == "m00" else
                        "\n\n段ごとに別のプログラム（" + "・".join(f"O{n}" for n in self.numbers()) + "）です。"
                        "CARTO の準備ができるたびに、アプリが次を起動します。" if self._switch_mode() == "split" else "")
            if not self._confirm(f"XR20 とレーザーを、機械の 0° で合わせ終わりましたか？\n\n"
                                 f"「はい」のあとは、アプリが 測定プログラムを送る（同じ番号は控えを取って入れ替え）→ 機械が 0° でなければ止めて知らせます（アプリは動かしません） → "
                                 f"0° でリファレンス → 起動（{angle}° へゆっくり動く）→ XR20 を光に合わせる → 測定 → 書き出して取り込む、"
                                 f"まで自動で進めます。{m00_note}"):
                return
        elif retry == "all" and self.x_launch.isChecked():
            if not self._confirm(f"最初から測ります。{self.e_axis.text().strip().upper()[:1]}軸が 0° でなければ、アプリが機械を動かして 0° へ戻してから測ります。\n"
                                 "テーブルのまわりに人や物がなく、レーザーが 0° の位置に合っていますか？"):
                return
        elif self._switch_mode() != "dwell" and self.x_launch.isChecked():
            how = ("段ごとに別のプログラム（" + "・".join(f"O{n}" for n in self.numbers()) + "）です。1つ終わって、"
                   if self._switch_mode() == "split" else "待ち方はB: 機械は段と段のあいだを M00 で止まります。")
            if not self._confirm(how + "CARTO の準備ができるたびに、アプリが起動信号を入れて"
                                 "続きを動かします。\nテーブルのまわりに人や物がありませんか？"):
                return
        launch_on, number = self.x_launch.isChecked(), int(self.s_number.value())
        offline = self.x_offline.isChecked()
        if offline and self._tilt():
            self.said.emit("機械につながない通しは回転だけです（傾斜は、アプリが 0° でリファレンスして起動する流れが要ります）")
            return
        if offline:
            launch_on = False
            # 「全速の前の試し」は無い（2026-12-24 ゆうさん「いらない機能は消せ」）。始める時に試しの窓は出さない
            try:
                self._offline_notes, self._offline_each = self._offline_notes_for(first, len(sections))
            except ValueError as e:
                self.said.emit("始めません: " + str(e))
                return
            # 確認の窓は出さない（2026-12-24 ゆうさん「ここ1週間ずっと俺の時間を奪っとる」）。アプリは機械を動かさず、起動は人が押すので、
            # 「プログラムを打った・0°で合わせた」は始めるボタンを押したことで足りる。5台続けても毎回聞かない。窓の記録には残す
            if retry != "step":
                self.said.emit("始めます。前提: 機械のプログラム（%s）は打ち込み済み・XR20とレーザーは 0° で合わせ済み。"
                               "アプリが「機械の起動ボタンを押してください」と出したら人が起動します（測定の起動は1回）。"
                               "ホイール→ウォーム→再現のあいだは、機械がドゥエルで待ちます" % (self._offline_notes[0].strip("（）").replace("プログラムは ", "") if self._offline_notes else f"O{number}"))
        paused = False
        second = self._tilt()      # 傾斜は1本のプログラム。アプリが 0° でリファレンス → 起動 → ジョグで合わせる → CARTO の準備、の順に進める
        if second and not launch_on:
            self.said.emit("傾斜は、アプリが機械を起動する設定（起動のチェック）で使います")
            return
        self._stage_reset(retry, first)
        self._repeat_c = next((c for c in sections if c.sequence == "pendulum"), None)      # 右下の画面に「どの角度の何回目」を出す材料
        names_all = [self._stage_key(i) for i, _ in self.kinds() if i >= first and (self.only is None or i in self.only)]
        self._make_plan(sections, names_all)
        self._eta = self.eta_text(names_all[0], 0, None) if names_all else ""
        self._show_eta(self._eta)
        names_now = {"v": names_all}                                  # いま測っている区切りの段の名前（自動の測り直しで残りだけになる）

        def progress(i, event, n, total):                              # 流れ（carto_flow.run_all）から窓へ: どの段が始まった・済んだ・何点目
            self.stage.emit(names_now["v"][i], "now" if event == "start" else event, n, -1 if total is None else int(total))

        self.said.emit("始めます。" + ("機械の起動はアプリがします" if launch_on else "機械の起動は、合図が出てから押してください"))
        axis0 = self.e_axis.text().strip().upper()[:1]
        wanted = self._switch_mode()
        both = lambda: {m: self.build_program(m)[::2] for m in carto_nc.SWITCH_MODES}     # 待ち方ごとの (中身, M00 の角度)  # noqa: E731
        whole = both() if second or launch_on else None                 # 送る測定プログラム（画面の値はここで読む）
        progs = {}                                                    # 測り直すとき、残りの段だけのプログラムを送り直す（画面の値はここで読んでおく）
        keep = self.c_from.currentIndex()
        try:
            for k in [i for i, _ in self.kinds() if i > first]:
                self.c_from.setCurrentIndex(k)
                if whole and self.chosen()[0]:
                    progs[k] = both()
        finally:
            self.c_from.setCurrentIndex(keep)
        holder = {"mode": "dwell", "forms": whole, "data": whole["dwell"][0] if whole else None, "stops": []}

        def use(mode, forms=None):
            """今回の待ち方と送るプログラムを決める。"""
            holder["forms"] = forms or holder["forms"]
            holder["mode"] = mode
            if holder["forms"]:
                holder["data"], holder["stops"] = holder["forms"][mode]

        def work():
            client = _OfflineClient() if offline else self._connect()              # 読むだけ（つながない時は、何も読めない物）
            saved = []
            moved = []                            # 機械が動き出したか（動いていなければ、止まってもリセットも 0° 戻しもしない）
            freed = []                            # 枠を空けるために消した番号。終わったら（失敗・中止でも）必ず戻す
            events = []                           # 測っている間に CARTO が出した表示（光線遮断・Data loss・失敗）。出た段とその点
            self._run_events = events
            send0 = lambda data: self._send_data(client, data, {number}, number)

            def send_measure():                       # C は段の数だけ続き番号を使う
                nums = {number + i for i in range(1 + len(holder["stops"]))} if holder["mode"] == "split" else {number}
                if holder["data"] is not None:
                    go, why = self._make_room(client, holder, use, number, nums, freed)
                    if not go:
                        return False, why
                    nums = {number + i for i in range(1 + len(holder["stops"]))} if holder["mode"] == "split" else {number}
                return self._send_data(client, holder["data"], nums, number)

            try:
                cnc_id = str((client.call("identify") or {}).get("cnc_id") or "")
            except Exception:
                cnc_id = ""
            self._m00_cnc = cnc_id
            if not offline:
                self._restore_before(client, cnc_id)
            mode0, why0 = carto_m00.effective_mode(wanted, self.settings, cnc_id, launch_on=launch_on)
            if why0:
                self.said.emit(why0)
            use(mode0)

            def resumer(origin):
                if holder["mode"] == "dwell":
                    return None
                if holder["mode"] == "split":
                    done = []                              # 起動した続きの数。次の番号 = 先頭 + 1 + これ

                    def go_next(angle):
                        res = carto_m00.start_next(client, number + 1 + len(done), angle, axis=axis0, origin=origin or 0.0, say=say,
                                                   stop_requested=self._stop.is_set)
                        if res[0]:
                            done.append(1)
                        return res
                    return go_next
                return lambda angle: carto_m00.resume(
                    client, number, angle, axis=axis0, origin=origin or 0.0, say=say, stop_requested=self._stop.is_set,
                    settings=self.settings, cnc_id=cnc_id, remember=self.remember, alert=self.alert.emit)

            def say(text):
                self.said.emit(text)
                if text.endswith(": 保存しました"):
                    saved.append(text)
                    if offline and not getattr(self, "_offline_each", False) and len(saved) < len(sections):
                        self.said.emit(f"機械は {self.s_switch.value():g} 秒止まります（故障ではありません）。その間に、アプリが CARTO を次の条件に替えています")

            def attempt(retry, sections, titles):
                if not retry:                                     # 前のプログラムが M00 や送り停止で残っていると、途中から動く
                    try:
                        left = (client.call("status").get("text") or {}).get("run")
                    except Exception:
                        left = None
                    if left in ("停止", "一時停止"):
                        raise carto_run.CartoError("machine", "始めません: 前のプログラムが途中で止まったままです（" + left + "）。"
                                                   "この窓の「リセット」か、操作盤でリセットしてから始めてください")
                if launch_on and not (retry and second):           # CARTO を進める前に、機械が動ける状態か読む（送り 0%・シングルブロック等）
                    okp, whyp = preflight(client)
                    if not okp:
                        raise carto_run.CartoError("machine", whyp)
                if launch_on and not second:                      # 回転: 0° にいるか確かめ、窓の条件のプログラムを送る（同じ中身なら送らない）
                    if retry == "all":                            # 「最初から」: 0° でなければアプリが戻す（始める前に人が許した）
                        carto_reset.return_to_zero(client, axis0, number, say, send0)
                    else:
                        pos = carto_reset.read_position(client, axis0)
                        off = pos is not None and abs(pos) > carto_reset.ZERO_TOL
                        if off and not here:
                            raise carto_run.CartoError("not_zero", f"始めません（CARTO も機械も動かしていません）: {axis0}軸が 0° にいません（位置 {pos:g}°）。"
                                                       "「最初から」を押すと、アプリが 0° へ戻してから測ります。「今の位置から測る」を押すと、この位置を 0° として測ります")
                        say("機械の位置を読めませんでした（0° の前提で進みます）" if pos is None else
                            f"今の位置（機械の {pos:g}°）を、測定の 0° として測ります。最後はこの位置へ戻ります" if off else f"機械は 0° にいます（{pos:g}°）")
                    say("測定プログラムを確かめて、違えば送ります")
                    ok, msg = send_measure()
                    say(("機械のプログラム: " if ok else "★送れませんでした: ") + msg)
                    if not ok:
                        raise carto_run.CartoError("send", "測定プログラムを送れませんでした: " + msg)
                origin = carto_reset.read_position(client, axis0) if not second and (here or not launch_on) else None
                carto_app.open_explore(say=self.said.emit)        # 書き出しで使う。先に開けておく
                carto_app.open_capture(say=self.said.emit)
                if second:
                    self.stage.emit("send", "now", 0, -1)
                    if not retry:                 # ② 1つで済ませる: まず測定プログラムを機械へ送る（同じ番号は控えを取って自動で入れ替え）
                        say("測定プログラムを機械へ送ります")
                        ok, msg = send_measure()
                        say(("送りました: " if ok else "★送れませんでした: ") + msg)
                        if not ok:
                            raise carto_run.CartoError("send", "測定プログラムを送れませんでした: " + msg)
                    cap0 = self._capture(settle)
                    try:
                        if not retry:
                            self.stage.emit("send", "done", 0, -1)
                        if retry:           # リセット → 0° 戻し → 送り直し → XR20 を 0° の光へ（失敗が起きた直後の状態から）
                            ok, why = carto_reset.recover(client, axis0, number, say, send0, send_measure)
                            if not ok:
                                raise carto_run.CartoError("machine", why)
                            self.stage.emit("send", "done", 0, -1)
                            self._xr20_to_zero(cap0, say)
                        else:               # 0° でなければ、リセット → 0° 戻し → 測定プログラムの送り直し
                            carto_reset.require_zero(client, axis0, say)      # 普通に始める時は、リセットも 0° 戻しもしない（0° でなければ止まって知らせる）
                        self.stage.emit("ref", "now", 0, -1)
                        align_single(client, cap0, number, sections[0].first, say,
                                       axis=self.e_axis.text().strip().upper()[:1], stop_requested=self._stop.is_set, dump_path="CARTOジョグの部品.txt",
                                       jog_wait=float(self.settings.get("carto_jog_wait") or 300.0),
                                       on_start=lambda: moved.append(1), memory=self.settings.setdefault("carto_jog_memory", {}),
                                       patient=holder["mode"] != "dwell")
                    finally:
                        cap0.release()
                cap = self._capture(settle)
                watch = self._offline_watch(cap, say) if offline else self._watch(client, say)
                watch.origin = origin or 0.0
                watch.split = holder["mode"] == "split"
                launch = None
                if launch_on and not second:
                    go = launcher(client, number, paused)

                    def launch():
                        res = go()
                        if res[0]:
                            moved.append(1)
                        return res
                carto_flow.run_all(cap, watch, sections,
                                   titles, say=say, stop_requested=self._stop.is_set, launch=launch,
                                   guard=bool(second), events=events, progress=progress,
                                   switch_s=self.s_switch.value() if offline and holder["mode"] == "dwell" else None,
                                   resume=resumer(origin), stops=holder["stops"],
                                   read_section=lambda i, c, title, on_count, start_: self._read_section(
                                       client, cap, i, c, title, say, on_count, start_, waiting=holder["mode"] == "dwell"))

            tries = 0
            try:
                cur_retry, cur_sections, cur_titles = retry, sections, titles
                while True:
                    try:
                        attempt(cur_retry, cur_sections, cur_titles)
                        break
                    except Exception as exc0:
                        # 測定ミス（光線遮断・Data loss・取得失敗など）は、その段から1回だけ自動で測り直す（2026-12-21 ゆうさん「再測定は外れた/失敗した項目だけ」）。
                        # 保存済みの段は測り直さない。止めた・機械が動いていない・同じ段で2回目は自動で繰り返さない
                        kind0 = getattr(exc0, "kind", "")
                        fallback = kind0 == "resume"                  # M00 から再開できない: 秒数待ち（A）に切り替えて残りを測る（回転も）
                        if not (moved and tries < 1 and not self._stop.is_set() and (fallback or second and kind0 in AUTO_RETRY_KINDS)):
                            raise
                        tries += 1
                        self.said.emit(f"★{kind0}: {exc0}")
                        if fallback:
                            self.said.emit("次のプログラムを起動できなかったので、残りは1本のプログラム（決めた秒数待つ形）に変えて測ります（保存済みの段は測り直しません）")
                            if not second:
                                ok0, why1 = carto_reset.reset(client, say)
                                if not ok0:
                                    raise carto_run.CartoError("machine", why1)
                        else:
                            self.said.emit("測定ミスなので、保存していない段だけ、自動で1回測り直します（保存済みの段は測り直しません）")
                        cur_retry, cur_sections, cur_titles = True, sections[len(saved):], titles[len(saved):]
                        if not cur_sections:
                            raise
                        names_now["v"] = names_all[len(saved):]
                        order0 = [i for i, _ in self.kinds() if i >= first]
                        nk = order0[min(len(saved), len(order0) - 1)]
                        use("dwell" if fallback else holder["mode"], progs.get(nk))       # 保存した段は測らない（残りだけのプログラムを送り直す）
                        self.resume_at.emit(nk)
            except Exception as exc:
                last = events[-1] if events else None
                self._fail_info = (getattr(exc, "kind", ""), last)              # 止まった時の帯に「何が・何点目付近」を出す材料（新しい判定ではない。今ある種類と CARTO の表示の記録）
                if tries:
                    self.said.emit("★自動で1回測り直しましたが、まだ失敗しました。これ以上は繰り返さず止めます（原因を確かめてください）")
                if getattr(exc, "kind", "") == "unsure":      # 起動が始まったか分からない: 止めるだけ。別のプログラムでの続行も 0° 戻しも、自動ではしない
                    self.said.emit("★機械が動いたか分からないので、リセットで止めます。続きは自動で起動しません。機械の位置を見てから、やり直してください")
                    carto_reset.reset(client, self.said.emit)
                elif second and moved:      # 機械が動き出したあとに止まったら、アプリが自動でリセットして機械を止め、0° へ戻す（2026-12-21 ゆうさん）
                    self.said.emit("止まったので、機械をリセットして 0° へ戻します")
                    carto_reset.recover(client, axis0, number, say, send0, send_measure)
                elif second:
                    self.said.emit("機械はまだ動かしていないので、リセットも 0° 戻しもしません")
                elif moved and holder["mode"] != "dwell":       # 回転のB: M00 で止まったまま残さない（次の M00 まで勝手に走らせない）。0° へは動かさない
                    self.said.emit("止まったので、機械をリセットします（0° へは動かしません）")
                    carto_reset.reset(client, self.said.emit)
                if getattr(exc, "kind", "") in ("data_loss", "failed", "short_program", "points"):
                    self.said.emit("点が欠けたようなら、窓の「測定点の停止」を長くして測り直してください")
                order = [i for i, _ in self.kinds() if i >= first]
                self.resume_at.emit(order[min(len(saved), len(order) - 1)])
                self.said.emit("原因を直してから、「失敗した段だけやり直す」か「最初から」を押してください"
                               + ("（リセット・0° 戻し・光合わせ・測り直しまでアプリがします）" if second else ""))
                raise
            finally:
                if freed:
                    self._restore_slots(client)
                client.close()
                if events:
                    try:
                        with open("CARTOの表示の記録.txt", "a", encoding="utf-8") as f:
                            for e in events:
                                f.write(f"{e['at']}\t{e['title']}\t{e['point']}点目付近\t{e['kind']}\t{e['text']}\n")
                        self.said.emit(f"CARTO の表示の記録を {len(events)} 件、CARTOの表示の記録.txt に残しました")
                    except OSError:
                        pass
            self.resume_at.emit(0)
            self.said.emit("保存できました。書き出して取り込みます")
            self._auto_finish = list(self.sections())        # 通しの最後だけ: 取り込んだら、正式な保存と判定まで自動でする
            self._export_work()

        self._want_mini = True                            # 通しの本体だけ、右下の小さい画面へ（リセット・確かめ等の短い操作では出さない）
        self._run(work, hands_off=True)

    # --- 書き出して取り込む ------------------------------------------------------
    def _export_work(self):
        self.stage.emit("import", "now", 0, -1)
        carto_app.open_explore(say=self.said.emit)
        explore = carto_export.Explore()
        files = []
        limit, self._export_limit = getattr(self, "_export_limit", None), None          # 失敗してやめた時は、保存した段だけ取り込む
        for c, title in list(zip(self.sections(), self.titles()))[:limit]:
            if c.read:                                   # 画面を読んで測った段は CARTO には無い。アプリが残したファイルを使う
                path = self._read_path(title)
                if path.is_file():
                    files.append(str(path))
                else:
                    self.said.emit(f"★{title}: 読み取りの結果がありません（まだ測っていません）")
                continue
            self.said.emit(f"{title}: 書き出しています")
            try:
                path = explore.export(title)
            except Exception:
                self._archive_rta(files, False)              # 途中で失敗: ここまでに書き出した物は置きっぱなしにしない
                raise
            self._app_rta.add(str(path))
            files.append(str(path))
        self.exported.emit(files)
        self.stage.emit("import", "done", 0, -1)
        carto_app.close_all(say=self.said.emit)          # 終わったら CARTO を閉じる（元から開いていた場合も）

    def export(self):
        self._run(self._export_work, hands_off=True)

    def export_pick(self):
        """CARTO の一覧を読んで、人が選んだ測定を書き出して取り込む（題名が違う・手で撮った測定用）。"""
        def work():
            carto_app.open_explore(say=self.said.emit)
            explore = carto_export.Explore()
            titles = explore.titles()
            if not titles:
                raise carto_run.CartoError("not_saved", "CARTO の一覧に測定がありません")
            answer, ready = [], threading.Event()
            self.pick_titles.emit(titles, (answer, ready))
            ready.wait()
            if not answer:
                self.said.emit("選ばれなかったので、取り込みません")
                carto_app.close_all(say=self.said.emit)
                return
            files = []
            for title in answer:
                self.said.emit(f"{title}: 書き出しています")
                try:
                    path = explore.export(title)
                except Exception:
                    self._archive_rta(files, False)
                    raise
                self._app_rta.add(str(path))
                files.append(str(path))
            self.exported.emit(files)
            carto_app.close_all(say=self.said.emit)
        self._run(work, hands_off=True)

    def _on_pick(self, titles, box):
        answer, ready = box
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("取り込む測定を選ぶ")
        lay = QtWidgets.QVBoxLayout(dlg)
        lay.addWidget(QtWidgets.QLabel("CARTO の一覧です（上が新しい）。取り込むものを選んでください（複数可）"))
        lst = QtWidgets.QListWidget()
        lst.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        lst.addItems(titles)
        lay.addWidget(lst)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if dlg.exec() == QtWidgets.QDialog.Accepted:
            answer.extend(i.text() for i in lst.selectedItems())
        ready.set()

    def ng_kinds(self):
        """取り込んだ結果で規格から外れた段（kinds() の番号）。判定の手段が無い・読めないときは None。"""
        if self.judge is None:
            return None
        try:
            names = self.judge()
        except Exception:
            return None
        if names is None:
            return None
        return [i for i, n in self.kinds() if n in names]

    def retry_ng(self, checked=False):
        """規格から外れた段だけ、1回だけ測り直す（2026-12-21 ゆうさん「再測定は外れたやつや失敗した項目だけ・一回だけ」）。"""
        ng = self.ng_kinds()
        if ng is None:
            self.said.emit("規格から外れた段を、まだ判定できません（先に結果を取り込んでください）")
            return
        if not ng:
            self.said.emit("規格から外れた段はありません。測り直しは要りません")
            return
        again = [i for i in ng if i in self._ng_done]
        if again:
            names = "・".join(n for i, n in self.kinds() if i in again)
            self.said.emit(f"★{names} は、すでに1回測り直しました。まだ規格から外れています。これ以上は自動で繰り返しません（原因を確かめてください）")
            ng = [i for i in ng if i not in self._ng_done]
            if not ng:
                return
        self._ng_done.update(ng)
        self.said.emit("規格から外れた段だけ測り直します: " + "・".join(n for i, n in self.kinds() if i in ng) + "（合格の段は測り直しません）")
        self.only = set(ng)
        self.c_from.setCurrentIndex(min(ng))
        try:
            self.start(retry="step")
        finally:
            self.only = None

    def _load(self, files):
        try:
            from . import carto_check
            for line in carto_check.check_files(files):          # 点のずれ（1段ぶんの飛び）があれば、取り込む前に知らせる
                self.said.emit(line)
        except Exception:
            pass
        finish, self._auto_finish = getattr(self, "_auto_finish", None), None
        loaded = self.parent().load_carto(files)
        self.said.emit("取り込みました。元の画面で結果を見てください")
        self._laser_report()
        ng = self.ng_kinds()
        if ng:
            self.said.emit("★規格から外れた段: " + "・".join(n for i, n in self.kinds() if i in ng)
                           + "。測り直すなら「やり直し ▾」の「規格外の段だけ（1回）」を押してください（合格の段は測り直しません）")
        if finish is not None:
            self._finish_save(files, finish)
        self._archive_rta(files, loaded is not False)
        self._sent_box = sent_cleanup_ui.offer(self, self.settings)        # 送ったプログラムを消すか聞く

    @property
    def _app_rta(self):
        if not hasattr(self, "_app_rta_set"):
            self._app_rta_set = set()
        return self._app_rta_set

    def _archive_rta(self, files, ok):
        """アプリが CARTO に書き出させた RTA を、デスクトップ等から測定データの下へ移す（消さない）。
        取り込みに失敗した時も移し、場所を1行で出す。人が自分で選んだ RTA・アプリが測定データに残した物は動かさない。"""
        root = Path(self.settings.get("save_root") or "測定データ")
        moved = []
        for f in files:
            if f in self._app_rta:
                self._app_rta.discard(f)
                dest = carto_export.archive_rta(f, root)
                if dest is not None and str(dest) != f:
                    moved.append(dest)
        if moved:
            where = moved[0].parent
            self.said.emit(("書き出した RTA を " if ok else "★取り込めませんでした。書き出した RTA は消さずに ")
                           + f"{where} へ移しました（{len(moved)}件）")

    def finish_problems(self, files, sections):
        """正式な保存をしてはいけない理由の一覧（点が足りない・点のずれ・段が無い）。無ければ []。"""
        from . import carto_check, carto_import
        out = []
        if len(files) != len(sections):
            out.append(f"取り込めた段が足りません（{len(files)}/{len(sections)}）")
        for c, path in zip(sections, files):
            try:
                r = carto_import.read_rta(path)
            except Exception as e:
                out.append(f"{Path(path).name} が読めません（{e}）")
                continue
            got = (sum(len(m) for _t, m in r["series"].values()) if r["series"]
                   else sum(len(v) for v in (r.get("repeat") or {}).values()))
            want = carto_flow.point_total(c)
            if want and got != want:
                out.append(f"{r['name']['title']} の点の数が合いません（{got}点。{want}点のはず）")
        out.extend(line.lstrip("★") for line in carto_check.check_files(files))
        return out

    def _finish_save(self, files, sections):
        """通しの最後: 今ある「セーブ」で正式な名前（機番＋末尾）に保存し、画面に出ている判定を窓に出す。
        合否の決め方は足さない（主画面の表の字をそのまま数える）。同じ名前があればセーブが聞く。"""
        main = self.parent()
        problems = self.finish_problems(files, sections)
        if not problems and not main.has_view_data():
            problems = ["主画面に結果が出ていません"]
        if problems:
            for p in problems:
                self.said.emit("★" + p)
            self.said.emit("★正式な保存はしていません。上の理由を確かめてください（測ったデータは CARTO と書き出しファイルに残っています）")
            self.now_band.show_text("保存していません: " + problems[0], "fail")
            return
        main._flow_saved, main._easy_saving = False, True
        try:
            main.save()
        finally:
            main._easy_saving = False
        if not main._flow_saved:
            self.said.emit("★正式な保存はしていません: " + main.statusBar().currentMessage())
            self.now_band.show_text("保存していません。主画面の「セーブ」で保存してください", "fail")
            return
        self.said.emit("正式に保存しました: " + main.statusBar().currentMessage().replace("保存しました: ", ""))
        note = main.no_server_note()
        if note:
            self.said.emit(note)
        ng, spec = main._flow_verdict()
        if ng:
            items = "・".join(f"{n} {v}" for n, v in main._flow_ng_items()[:6])
            text = f"判定: NG（規格から外れた所 {ng} か所: {items}）。データは保存しました（末尾の -X は付けていません）"
            self.said.emit("★" + text)
        elif spec:
            text = "判定: 合格（画面の規格の中です）"
            self.said.emit(text)
        else:
            text = "判定: 規格なし・判定していません"
            self.said.emit(text)
        self.now_band.show_text("保存しました。" + text, "fail" if ng else "done")
        if self.c_loop.currentText() == "フルクロ" and not ng and swap_go.offered(self.settings) and getattr(main, "_easy_dlg", None) is None:
            self.b_swap.setVisible(True)

    # --- 裏の糸から人に聞く ------------------------------------------------------
    pick_titles = QtCore.Signal(list, object)
    ask_user = QtCore.Signal(str, object)
    ask_slots = QtCore.Signal(object, object)
    slot_alert = QtCore.Signal(str)
    alert = QtCore.Signal(str)

    def _on_alert(self, text):
        """大きく知らせる（登録数がいっぱい）。消すのは人が選ぶ。送った記録があれば消す窓も出す。"""
        from . import full_alert
        full_alert.show(self, text)
        try:
            self._sent_box = sent_cleanup_ui.offer(self, self.settings)
        except Exception:
            pass

    def _confirm(self, text):
        answer, ready = [False], threading.Event()
        self.ask_user.emit(text, (answer, ready))
        ready.wait()
        return answer[0]

    def _on_ask(self, text, box):
        answer, ready = box
        answer[0] = QtWidgets.QMessageBox.question(self, "確認", text) == QtWidgets.QMessageBox.Yes
        ready.set()
