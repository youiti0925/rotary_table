# -*- coding: utf-8 -*-
"""電源の入れ直し・自動起動の順番（Qt なし。機械にさわる関数は全部呼ぶ側から渡す）。

2026-12-16 ゆうさん「電源の入り切りとサイクル起動ができれば自動化は完了」「全て挑戦」。
ここは順番と待ち方だけを持つ。ボットを押す・機械につなぐ・モードを替える・起動する、は呼ぶ側の関数。
各段は次の形を返す: (成功か, 一言)。失敗したらそこで止め、後の段は進めない（黙って先へ進まない）。

使う関数（deps の辞書。試験では偽物を渡す）:
  press(role)          ボットを1回押す。role は "cnc_off" "cnc_on" "xr20_on" "start"
  focas_up()           制御装置にFOCASでつながるか（True/False）
  set_mode(value)      モードを替える（pmc_set name=mode）。(成功, 一言)
  start()              サイクルスタート（pmc_set name=cycle_start）。(成功, 一言)
  sleep(sec) / now()   待ち（試験では差し替え）
"""

DEFAULT_TIMES = {
    "down_wait": 60.0,    # 電源を切ってからLANから消えるまでの上限（秒）
    "up_wait": 240.0,     # 電源を入れてからFOCASでつながるまでの上限（秒）
    "poll": 3.0,          # つながるかを見る間隔（秒）
    "off_pause": 5.0,     # 完全に切れてから入れ直すまでの待ち（秒）
}


def _wait_for(deps, want_up, limit, poll):
    t0 = deps["now"]()
    while deps["now"]() - t0 < limit:
        if bool(deps["focas_up"]()) == want_up:
            return True
        deps["sleep"](poll)
    return False


def cnc_power_cycle(deps, times=None):
    """制御装置の電源を切って入れ直し、FOCASでつながるまで待つ。
    戻り: (成功か, ログの一覧)。電源を入れたあとの非常停止の解除・原点復帰は人（自動にしない）。"""
    t = dict(DEFAULT_TIMES, **(times or {}))
    log = []

    def step(ok, msg):
        log.append(("OK " if ok else "NG ") + msg)
        return ok

    ok, msg = deps["press"]("cnc_off")
    if not step(ok, msg):
        return False, log
    if not step(_wait_for(deps, False, t["down_wait"], t["poll"]), "LANから消えるのを待つ"):
        log.append("止まります: 電源が切れた形跡がありません（ボットの位置か押す力を見てください）")
        return False, log
    deps["sleep"](t["off_pause"])
    ok, msg = deps["press"]("cnc_on")
    if not step(ok, msg):
        return False, log
    if not step(_wait_for(deps, True, t["up_wait"], t["poll"]), "FOCASでつながるのを待つ"):
        log.append("止まります: 電源を入れたのにつながりません（ボット・LAN・起動時間を見てください）")
        return False, log
    return True, log


def start_measurement(deps, mode_value=None, use_focas_start=True):
    """測定の起動。モードを替える（mode_value があれば）→起動。
    use_focas_start=False のときは起動ボタン用のボット(role=start)で押す。"""
    log = []
    if mode_value is not None:
        ok, msg = deps["set_mode"](mode_value)
        log.append(("OK " if ok else "NG ") + "モード: " + msg)
        if not ok:
            return False, log
    ok, msg = deps["start"]() if use_focas_start else deps["press"]("start")
    log.append(("OK " if ok else "NG ") + "起動: " + msg)
    return ok, log
