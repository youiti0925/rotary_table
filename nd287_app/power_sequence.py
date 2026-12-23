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


def cnc_power_cycle(deps, times=None, one_button=False, on_by_person=False):
    """制御装置の電源を切って入れ直し、FOCASでつながるまで待つ。
    one_button=True: 切るも入れるも同じ1つのスイッチ（用途 cnc_power）を押す（押すたびに入/切が替わる機械。2026-12-22）。
    戻り: (成功か, ログの一覧)。電源を入れたあとの非常停止の解除・原点復帰は人（自動にしない）。"""
    t = dict(DEFAULT_TIMES, **(times or {}))
    log = []
    off_role, on_role = ("cnc_power", "cnc_power") if one_button else ("cnc_off", "cnc_on")

    def step(ok, msg):
        log.append(("OK " if ok else "NG ") + msg)
        return ok

    ok, msg = deps["press"](off_role)
    if not step(ok, msg):
        return False, log
    if not step(_wait_for(deps, False, t["down_wait"], t["poll"]), "LANから消えるのを待つ"):
        log.append("止まります: 電源が切れた形跡がありません（ボットの位置か押す力を見てください）")
        return False, log
    deps["sleep"](t["off_pause"])
    if on_by_person:
        # 切るだけボットが付いている機械: 入れるボタンは押さない（切る用のボットを入れる用に押さない）。人が押すのを待つ
        log.append("OK 電源を入れるのは人です（入れるボタンを押してください。ボットは押しません）")
    else:
        ok, msg = deps["press"](on_role)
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


def run_program_unattended(deps, number, mode_value=None, finish_wait=3600.0, poll=3.0):
    """測定プログラムを機械で無人で回す順番: モード→プログラム呼び出し→起動→終わるまで待つ。
    deps: set_mode(v) / select_program(n) / start() / is_running()（True=運転中） / now / sleep。
    どの段も (成功か, 一言)。失敗したらそこで止まり、後の段（特に起動）には進まない。
    戻り: (成功か, ログ)。終わりを待つのは「運転が始まったあと、止まるまで」。始まらなければ失敗。"""
    log = []

    def run(label, fn, *a):
        ok, msg = fn(*a)
        log.append(("OK " if ok else "NG ") + label + ": " + msg)
        return ok

    if mode_value is not None and not run("モード", deps["set_mode"], mode_value):
        return False, log
    if not run("プログラム呼び出し", deps["select_program"], number):
        return False, log
    if not run("起動", deps["start"]):
        return False, log
    t0 = deps["now"]()
    seen_running = False
    while deps["now"]() - t0 < finish_wait:
        running = bool(deps["is_running"]())
        if running:
            seen_running = True
        elif seen_running:
            log.append("OK 運転が終わりました")
            return True, log
        elif deps["now"]() - t0 > 30:
            log.append("NG 起動したのに30秒たっても運転が始まりません")
            return False, log
        deps["sleep"](poll)
    log.append("NG 待ち時間内に運転が終わりません（機械の状態を見てください）")
    return False, log


def restart_and_check(deps, times=None, one_button=False, on_by_person=False):
    """セミ⇔フルの切替などの後の再起動: 電源OFF→待ち→ON→FOCASでつながるまで→状態とアラームを読んで確かめる。
    deps に cnc_power_cycle の関数に加えて read_state()（FOCAS接続して {"alarm": 文, "emergency": 文, "alarms": [文...]} を返す）。
    電源が入った直後は非常停止が出ているのがふつうなので、それは失敗にせず「人が解除する」と知らせる。
    戻り: (成功か, ログ, 人がすること(文の一覧))。アラームがあればログに出して成功にしない。"""
    ok, log = cnc_power_cycle(deps, times, one_button=one_button, on_by_person=on_by_person)
    todo = []
    if not ok:
        return False, log, todo
    try:
        st = deps["read_state"]()
    except Exception as e:                      # つながったのに読めない
        log.append(f"NG つながったあとに状態を読めません: {e}")
        return False, log, todo
    log += [str(n) for n in st.get("notes") or []]
    emergency = st.get("emergency") not in (None, "", "なし")
    alarms = list(st.get("alarms") or [])
    if emergency:
        log.append("OK 非常停止の状態です（電源を入れた直後はふつうです）")
        todo.append("非常停止を解除する（人）")
    if st.get("alarm") not in (None, "", "なし") or alarms:
        log.append("NG アラームがあります: " + (" / ".join(alarms) or str(st.get("alarm"))))
        return False, log, todo
    log.append("OK アラームはありません")
    return True, log, todo
