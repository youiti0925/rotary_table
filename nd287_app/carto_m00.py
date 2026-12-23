# -*- coding: utf-8 -*-
"""M00 で止まっている機械を、CARTO の準備ができた瞬間にアプリが起動信号（ST）で再開する（通し測定のパターンB。Qt なし）。
2026-12-22 ゆうさん「M00との2パターン切り替えて」。設計: プロジェクトの 設計/CARTO通し_M00再開とジョグ_設計_20261222.md。

**M00 のあと起動信号で再開できるかは号機ごとに未確認。** 書くのは起動の信号（G7.2）だけ。*SP などの安全の信号は書かない。
信号を入れるのは、機械が「停止」で、止まるはずの角度にいて、実行中のプログラムが送った番号のときだけ（ヘルパーもう一度確かめる）。
送り停止（一時停止）は人が止めたものなので、アプリは再開しない。
"""
from __future__ import annotations

import csv
import time
from datetime import datetime
from pathlib import Path

from . import carto_nc, carto_reset, experiment_ops as E
from .carto_flow import M00_TOL, at_angle

STOP_WAIT = 60.0             # 機械が M00 で止まるのを待つ[秒]
RETRY_AFTER = 3.0            # 受け付けられなかったとき、入れ直すまで[秒]
MANUAL_WAIT = 180.0          # それでも動かないとき、操作盤の起動ボタンを待つ[秒]
RESULT_KEY = "carto_m00_result"
LOG_NAME = "M00再開の記録.csv"


# --- 号機ごとの結果（住所でなく CNC ID で覚える） ------------------------------------
def result_of(settings, cnc_id):
    return dict((settings.get(RESULT_KEY) or {}).get(str(cnc_id or "")) or {})


def record_result(settings, cnc_id, ok, *, burst=False, why="", remember=lambda: None):
    if not cnc_id:
        return
    all_ = dict(settings.get(RESULT_KEY) or {})
    all_[str(cnc_id)] = {"result": "ok" if ok else "ng", "burst": bool(burst), "date": datetime.now().strftime("%Y-%m-%d %H:%M"), "why": why}
    settings[RESULT_KEY] = all_
    try:
        remember()
    except Exception:
        pass


def result_text(entry):
    if not entry:
        return "まだ確かめていません"
    day = str(entry.get("date") or "")[:10]
    return f"{day} に確かめ済み" if entry.get("result") == "ok" else f"{day} 効きませんでした"


def effective_mode(wanted, settings, cnc_id, *, launch_on=True):
    """窓で選んだ待ち方 → 今回実際に使う待ち方と、変えたときの理由。"""
    wanted = carto_nc.switch_mode_value(wanted)
    if wanted == "dwell":
        return "dwell", ""
    if not launch_on:
        return "dwell", "「アプリが機械を起動する」に印が無いので、1本のプログラム（決めた秒数待つ形）で測ります"
    if wanted == "split":
        return "split", ""
    entry = result_of(settings, cnc_id)
    if entry.get("result") == "ng":
        return "split", (f"この機械は {str(entry.get('date'))[:10]} に M00 から再開できなかったので、段ごとにプログラムを分ける形（C）で測ります"
                         "（窓の「この機械でBを試す」で通れば戻ります）")
    return "m00", ""


def log(path, row):
    """1行足す。書けなくても測定は止めない。"""
    try:
        new = not Path(path).exists()
        with open(path, "a", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["時刻", "CNC ID", "何回目", "運転状態", "動作", "ブロック", "位置", "結果", "内容"])
            w.writerow([datetime.now().strftime("%Y-%m-%d %H:%M:%S"), *row])
    except OSError:
        pass


def _read(client):
    got = client.call("status")
    v = got.get("values") or {}
    return v.get("run"), v.get("motion"), got.get("blk")


def wait_m00(client, *, stop_requested=lambda: False, timeout=STOP_WAIT, say=lambda t: None, sleep=time.sleep, clock=time.monotonic):
    """機械が「停止」(run=1)・動作なしを2回続けて読めるまで待つ。戻り (止まった, ブロック, 理由)。"""
    t0, hits, held, last = clock(), 0, False, None
    while not stop_requested():
        try:
            run, motion, blk = _read(client)
        except Exception as e:
            return False, None, f"機械の状態が読めません: {getattr(e, 'message', e)}"
        last = run
        if run == 1 and motion == 0:
            hits += 1
            if hits >= 2:
                return True, blk, ""
        else:
            hits = 0
            if run == 2 and not held:
                held = True
                say("★送り停止中です。解除して起動ボタンを押すと続きます（アプリは起動の信号を入れません）")
        if clock() - t0 >= timeout:
            break
        sleep(0.5)
    if stop_requested():
        return False, None, "中止しました"
    return False, None, {0: "機械がリセット状態になっています（続きがありません）", 2: "送り停止中です",
                         3: "機械が動いたままで、M00 で止まりません"}.get(last, "機械が M00 で止まりません")


def resume(client, number, angle, *, axis="", origin=0.0, say=lambda t: None, stop_requested=lambda: False, settings=None,
           cnc_id="", remember=lambda: None, alert=lambda t: None, manual_wait=MANUAL_WAIT, log_path=LOG_NAME,
           sleep=time.sleep, clock=time.monotonic):
    """M00 で止まっている O{number} を再開する。angle: 止まるはずの角度（None は軸を動かさない試しのときだけ）。
    戻り (動き出したか, 一言)。起動信号は1つの M00 で2回まで。"""
    settings = settings if settings is not None else {}
    stopped, blk, why = wait_m00(client, stop_requested=stop_requested, say=say, sleep=sleep, clock=clock)
    if not stopped:
        return False, why
    pos = None
    if angle is not None:
        raw = carto_reset.read_position(client, axis)
        pos = None if raw is None else raw - origin
        if not at_angle(pos, angle):
            where = "位置が読めません" if pos is None else f"{pos:g}°"
            return False, f"機械が止まるはずの角度にいません（{where}。はずは {angle:g}°。許す差 {M00_TOL}°）。起動の信号は入れていません"
    first_burst = bool(result_of(settings, cnc_id).get("burst"))
    tries = [first_burst, True]
    msg = ""
    for n, burst in enumerate(tries):
        if n:
            say("起動が受け付けられませんでした。3秒待って、ST を続けて書く形で1回だけ入れ直します")
            sleep(RETRY_AFTER)
        if stop_requested():
            return False, "中止しました"
        run, motion, now_blk = _read(client)
        if run != 1 or motion != 0 or now_blk != blk:
            return False, "確かめているあいだに機械の状態が変わりました。起動の信号は入れていません"
        r = {}
        ok, msg = E.cycle_start(client, resume_program=number, expect_program=number, burst=burst, result=r)
        log(log_path, [cnc_id, n + 1, run, motion, blk, "" if pos is None else f"{pos:g}",
                       "再開" if ok else "受け付けられたが止まった" if r.get("blk_moved") else "動かない", msg])
        if ok:
            record_result(settings, cnc_id, True, burst=burst, remember=remember)
            return True, msg
        if not r:                                      # ヘルパーが断った（何も書いていない）
            return False, msg
        if r.get("unsure") and not r.get("blk_moved"):   # 始まったか分からない: 2度目は入れない
            return False, msg
        if r.get("blk_moved"):                         # 受け付けられたが1行で止まった（シングルブロックの形）: 入れ直さない
            return False, "起動は受け付けられましたが、1行でまた止まりました。" + msg
    record_result(settings, cnc_id, False, why=msg, remember=remember)
    if manual_wait > 0:
        text = (f"操作盤の起動ボタンを押してください。O{number} が M00 で止まっています。"
                f"{manual_wait:.0f} 秒で押されなければ、秒数待ちに切り替えて残りを測ります")
        say("★" + text)
        alert(text)
        t0 = clock()
        while not stop_requested() and clock() - t0 < manual_wait:
            try:
                run, motion, _ = _read(client)
                if run == 3 or motion not in (0, None):
                    log(log_path, [cnc_id, "人", run, motion, "", "", "再開", "人が起動ボタンを押した"])
                    return True, "起動を確認しました（人が押した）。この機械は次から秒数待ち（A）にします"
            except Exception:
                pass
            sleep(0.5)
    return False, "起動の信号を入れても動きません。" + msg


def start_next(client, number, angle, *, axis="", origin=0.0, say=lambda t: None, stop_requested=lambda: False,
               sleep=time.sleep):
    """段ごとに分けた形（C）: 前の段のプログラムが M30 で終わったリセット状態から、次の段の O{number} を選んで起動する（2026-12-23）。
    リセット状態で、前の段が終わるはずの角度にいる時だけ起動する（angle=None は軸を動かさない試しの時だけ）。書くのは起動の信号（G7.2）だけ。戻り (動き出したか, 一言)。"""
    if stop_requested():
        return False, "中止しました"
    run, motion, _ = _read(client)
    if run != 0 or motion != 0:
        return False, "前の段のプログラムが終わっていません（リセット状態ではありません）。起動の信号は入れていません"
    raw = None if angle is None else carto_reset.read_position(client, axis)
    pos = None if raw is None else raw - origin
    if angle is not None and not at_angle(pos, angle):
        where = "位置が読めません" if pos is None else f"{pos:g}°"
        return False, f"機械が、前の段の終わりの角度にいません（{where}。はずは {angle:g}°。許す差 {M00_TOL}°）。起動の信号は入れていません"
    ok, msg = E.select_program(client, number)
    if not ok:
        return False, msg
    if stop_requested():
        return False, "中止しました"
    return E.start_with_retry(client, expect_program=number, say=say, sleep=sleep)


def test_resume(client, number, send, *, say=lambda t: None, settings=None, cnc_id="", remember=lambda: None,
                stop_requested=lambda: False, log_path=LOG_NAME, sleep=time.sleep, clock=time.monotonic):
    """「この機械でBを試す」: 軸の指令が無いプログラムを送り、起動 → M00 → 再開 → M00 → 再開、までアプリがする。
    戻り (通ったか, 一言)。通らなければリセットして片付ける。send(data) -> (成功か, 一言)。"""
    settings = settings if settings is not None else {}
    try:
        run, motion, blk = _read(client)
    except Exception as e:
        return False, f"機械の状態が読めません: {getattr(e, 'message', e)}"
    say(f"今の状態: 運転 {run}・動作 {motion}")
    if run != 0 or motion != 0:
        return False, "機械がリセット状態ではありません。前のプログラムを終わらせてから試してください（何も書いていません）"
    ok, msg = send(carto_nc.nc_bytes(carto_nc.m00_test_lines(number)))
    if not ok:
        return False, "試しのプログラムを送れませんでした: " + msg
    ok, msg = E.select_program(client, number)
    if not ok:
        return False, msg
    ok, msg = E.start_with_retry(client, expect_program=number, say=say, sleep=sleep)
    say(("起動: " if ok else "★起動できませんでした: ") + msg)
    if not ok:                                         # M00 以前の話（普通の起動が効かない）。M00 の結果にはしない
        return False, "リセット状態からの普通の起動が効きません（M00 の試しは、ここで終わりです）: " + msg
    passed, why = True, ""
    for n in (1, 2):
        say(f"{n} つめの M00 を待っています")
        ok, msg = resume(client, number, None, say=say, stop_requested=stop_requested, settings=settings, cnc_id=cnc_id,
                         remember=remember, manual_wait=0, log_path=log_path, sleep=sleep, clock=clock)
        say(("再開できました: " if ok else "★再開できませんでした: ") + msg)
        if not ok:
            passed, why = False, msg
            break
    if passed:
        t0 = clock()
        while clock() - t0 < 30.0:
            run, motion, _ = _read(client)
            if run == 0 and motion == 0:
                return True, "この機械は M00 から再開できました。パターンBが使えます"
            sleep(0.5)
        passed, why = False, "最後まで走ってもリセット状態になりません"
    carto_reset.reset(client, say)
    record_result(settings, cnc_id, False, why=why, remember=remember)
    return False, "この機械はパターンBが使えません。Bを選んでいても、段ごとに分ける形（C）で測ります。" + why
