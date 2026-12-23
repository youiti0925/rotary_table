# -*- coding: utf-8 -*-
"""電源・モード・起動の実験の中身（Qt なし。画面は experiment_dialog.py）。

2026-12-16 ゆうさん「全て挑戦」。読む関数は誰でも使える。書く関数（set_mode・cycle_start）は
ヘルパーの pmc_set に承認つきで渡すだけで、安全の判断（運転中は断る・STを必ず戻す）はヘルパー側にある。
"""
import socket
import time

from . import focas_client, power_sequence, switchbot
from .focas_helper import CYCLE_START_CONFIRM

# 読むだけの確認で並べる信号 (区分, 番号, 意味の説明＝仕様の知識で実機は未確認)
WATCH = (
    ("G", 7, "サイクルスタート ST は #2"),
    ("G", 8, "送り停止・非常停止の入力 など"),
    ("G", 43, "モード選択 MD1=#0 MD2=#1 MD4=#2、DNCI=#5、ZRN=#7"),
    ("F", 0, "運転中の出力 など"),
    ("F", 3, "いまのモードの出力（モードごとのビットが立つ）"),
)

KNOB_POSITIONS = ("メモリ運転", "MDI", "編集", "ジョグ", "ハンドル", "原点復帰", "DNC（リモート）", "その他")


def bits(value):
    return format(int(value) & 0xFF, "08b")


def read_snapshot(client, knob=""):
    """状態と WATCH の信号を読むだけ。戻り: 1つの記録（辞書）とそれを文にした行の一覧。"""
    st = client.call("status")
    row = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "knob": knob, "status": st, "pmc": {}}
    lines = [f"[{row['time']}] つまみの位置（人が入力）: {knob or '未入力'}"]
    txt = st.get("text") or {}
    lines.append("状態: " + " / ".join(f"{k}={txt.get(k, v)}" for k, v in (st.get("values") or {}).items()
                                       if k in ("aut", "run", "motion", "emergency", "alarm")))
    for area, addr, note in WATCH:
        b = client.call("pmc_read", {"area": area, "start": addr, "end": addr})["bytes"][0]
        row["pmc"][f"{area}{addr:04d}"] = b
        lines.append(f"{area}{addr:04d} = {bits(b)}（7→0）  {note}")
    return row, lines


def set_mode(client, value):
    r = client.call("pmc_set", {"name": "mode", "value": int(value), "approved": True})
    msg = ("書きました" if r.get("changed") else "すでに同じ値でした") + \
          f"。前 {bits(r['before'])} → 後 {bits(r['after'])}"
    if r.get("changed") and not r.get("held"):
        msg += "。※書いた値が保たれませんでした（ラダーが書き戻している可能性）"
    if r.get("changed"):
        msg += f"。モード表示: {r.get('aut_before')}→{r.get('aut_after')}"
    return bool(r.get("held", True)), msg


FLAG_NAMES = {"sbk": "シングルブロック", "dry": "ドライラン", "mlk": "機械ロック", "skip": "ブロックスキップ"}


def run_flags(client):
    """操作盤のシングルブロック等を読む（読むだけ）。戻り (入っているものの名前のリスト, 読めない物があるか, 生の値)。"""
    try:
        r = client.call("run_flags")
    except Exception:
        return [], True, {}
    on = [FLAG_NAMES[k] for k in ("sbk", "dry", "mlk", "skip") if r.get(k)]
    return on, any(r.get(k) is None for k in FLAG_NAMES), r


def flags_text(flags):
    """起動の診断の文に足す一言。"""
    if not flags:
        return ""
    return "　スイッチ: " + "・".join(f"{FLAG_NAMES[k]}={'入' if flags.get(k) else ('不明' if flags.get(k) is None else '切')}" for k in FLAG_NAMES)


# 2026-12-23 23号機(31i-A): SW0100 が出ている間は、アプリでも操作盤のボタンでも運転が見えず、CAN+RESET で表示だけ消した後は同じボタンで
# 始まった（書込許可は 1 のまま）。ただし出ている間の運転を見逃していた疑いが残り、SW0100 が起動を止めるかは**未確定**。だから断らず、知らせるだけ。
# cnc_reset では SW0100 は消えなかった（3116=0）。
# 同じ日の 19:04〜19:07: M00 で止まると *SP(G8.5) が 0 になり、リセットしても 0 のままで、アプリの起動は効かなかった。操作盤の起動ボタンで 1 に戻った。
HOLD_START_HINT = ("送り停止の信号が入ったままです。23号機では、この間はアプリから起動できず、操作盤の起動ボタンを押すと外れました。"
                   "安全の信号なので、アプリは外しません")
PWE_START_HINT = ("「書込可」（SW0100）の表示が出たままです。これが起動を止めているかは確かめていませんが、"
                  "23号機では消した後に起動できました。操作盤で CAN を押しながら RESET を押すと、書込許可は入れたまま表示だけ消えます")


UNSURE_TEXT = ("始まったか確かめられませんでした（一瞬で終わる運転は、読みが遅いと見えないことがあります）。"
               "2度走らせないため、起動は送り直していません。機械の位置と値を見てください")


def is_unsure(msg):
    """起動の結果の文が「始まったか分からない」か。この時は、入れ直しも、別のプログラムでの続行も、自動ではしない。"""
    return UNSURE_TEXT in str(msg or "")


def start_with_retry(client, expect_program=None, say=lambda t: None, sleep=time.sleep, result=None):
    """起動して、始まらなければ（ラダーが ST を打ち消す機械・リセット直後）数秒待って1回だけ入れ直す（どちらも ST を続けて書く形）。
    戻り (ok, 一言)。それでも始まらなければ、呼ぶ側が人に起動ボタンを頼む。
    **入れ直すのは「始まっていない」と確かめられた時だけ。** 始まったか分からない時（UNSURE_TEXT）は入れ直さず、止めて知らせる
    （2026-12-23 23号機: 0.17秒で終わる運転を見逃して入れ直し、同じプログラムが3回走った）。"""
    # 1回目から続けて書く: 23号機 2026-12-23 は、1回だけ書く形が4回中2回効かず（*SP=1・リセット状態）、続けて書く形は2回とも効いた。
    # ラダーが書いた信号をすぐ消すので拾われない事がある、という見方と合う（**未確定**）。動き出しを見たらヘルパーがすぐやめる
    ok, msg = cycle_start(client, expect_program=expect_program, burst=True, require_reset=True, result=result)
    if ok or "運転は始まっていません" not in msg:
        return ok, msg
    say("1回目の起動が受け付けられませんでした: " + msg)               # 理由を後で決められるよう、1回目の信号の値も残す
    say("3秒待って、もう一度だけ試します")
    sleep(3.0)
    return cycle_start(client, expect_program=expect_program, burst=True, require_reset=True, result=result)


def hold_left(client):
    """送り停止の信号が残っている（G8.5=*SP が 0）か。読むだけ。読めなければ False（起動の時にヘルパーがもう一度見る）。"""
    try:
        return not client.call("pmc_read", {"area": "G", "start": 8, "end": 8})["bytes"][0] & 0x20
    except Exception:
        return False


def cycle_start(client, resume_program=None, expect_program=None, burst=False, require_reset=False, result=None):
    """ヘルパーの cycle_start（STを1回入れて戻し、動き出したかを読む）。人が画面で許した後にだけ呼ぶ。
    resume_program: M00 などの止まりからの続き。実行中のプログラムがこの番号のときだけ、止まり中でも起動を許す。"""
    args = {"confirm": CYCLE_START_CONFIRM}
    if require_reset:
        args["require_reset"] = True             # リセット状態のときだけ起動する（止まったままのプログラムを途中から動かさない）
    if expect_program is not None:
        args["expect_program"] = int(expect_program)
    if burst:
        args["burst"] = True                    # ST を数十ms ごとに書き続ける（ラダーが書き直す機械向け。実機未確認）
        args["hold"] = max(float(args.get("hold", 0.5)), 1.0)
    if resume_program is not None:
        args["resume_program"] = int(resume_program)
        args["hold"] = 1.0                      # M00 からの再開は ST を長めに（0.5 秒では足りないかもしれない。18号機 2026-12-21 は未確定）
    try:
        r = client.call("cycle_start", args)
    except focas_client.FocasError as e:           # 起動しなかった理由（0%・非常停止・運転中…）は、そのまま画面の文にする
        if e.kind == "not_ready":
            return False, e.message
        if e.kind in ("timeout", "lost", "st_stuck"):        # 信号を入れた後に返事が切れたかもしれない。動いたかは分からない
            if result is not None:
                result["unsure"] = True
            return False, f"{e.message}。※{UNSURE_TEXT}"
        raise
    if result is not None:
        result.update(r)
    msg = f"{r.get('address')} を立てて戻しました"
    if not r.get("seen_on"):
        msg += "。※立てた信号が読み戻せません（ラダーが上書きしている可能性）"
    msg += ("。起動を確認" if r.get("started") else "。※" + UNSURE_TEXT if r.get("unsure")
            else "。※運転は始まっていません（ラダーが受け付けていない可能性）")
    d = r.get("diag") or {}
    if d and not r.get("started"):          # 受け付けなかったとき: 後から原因を決められるよう、PMC の値を文に残す（G7=ST 等・G8=*SP 等・F0=STL/OP 等）
        def hx(v):
            return " ".join(f"{b:02X}" for b in v) if v else "読めず"
        msg += (f"［診断 G7,G8: 前 {hx(d.get('g_before'))}／書いた直後 {hx(d.get('g_on'))}／保持中 {hx(d.get('g_hold'))}／戻した後 {hx(d.get('g_after'))}"
                f"　F0,F1: 前 {hx(d.get('f_before'))}／後 {hx(d.get('f_after'))}"
                f"　G12(オーバーライド) {hx(d.get('g12'))}・G44 {hx(d.get('g44'))}・G124 {hx(d.get('g124'))}・F110 {hx(d.get('f110'))}・読みの空き {d.get('read_gap', '不明')} 秒"
                f"・番号を選んでから {d.get('since_select', '不明')} 秒・信号 {d.get('hold', '不明')} 秒・変わり目 {d.get('trace', '不明')}］")
    g = d.get("g_before") or []
    if not r.get("started") and len(g) > 1 and not g[1] & 0x20:      # G8.5=*SP が 0（人の送り停止か、M00 の止まりで機械が落とした物）。アプリは書かない
        msg += "。" + HOLD_START_HINT
    if r.get("pwe_shown") and not r.get("started"):
        msg += "。" + PWE_START_HINT
    if not r.get("started"):
        msg += flags_text((r.get("diag") or {}).get("flags"))
    if resume_program is not None and not r.get("started"):
        msg += "　" + resume_failure_reason(r)
    return bool(r.get("started")), msg


def resume_failure_reason(r):
    """M00 などの止まりから起動の信号を入れても再開しなかったとき、PMC の値から考えられる理由を1つ選んで文にする（読むだけ。*SP など安全の信号は書かない）。
    G7.2=ST・G8.5=*SP（0 で送り停止）・F0.4=SPL（送り停止中）・F0.5=STL（起動中）。"""
    d = r.get("diag") or {}
    gb, g_on, fa = d.get("g_before"), d.get("g_on"), d.get("f_after")
    if not r.get("seen_on"):
        return "考えられる理由: 立てたSTがすぐ消えています（ラダーが G7 を操作盤の入力で毎回上書きしている）。アプリからは起動できないので、操作盤のサイクルスタートを押してください。"
    if gb and len(gb) > 1 and not (gb[1] & 0x20):
        return "考えられる理由: *SP（G8.5）が0で、送り停止がかかっています。操作盤の送り停止を解除してから、もう一度押してください（アプリは安全の信号を書き換えません）。"
    if fa and fa[0] & 0x10:
        return "考えられる理由: 送り停止中（F0.4=SPL）です。操作盤の送り停止を解除してから、もう一度押してください。"
    if fa and fa[0] & 0x20:
        return "STは受け付けられ、起動中（F0.5=STL）になっています。動き出すのを待ってください。"
    return "考えられる理由: STは入りましたが受け付けられていません（M00 のあとにSTのほかの条件が要るか、立ち下がりの時間が足りない）。上の［診断］の値を測定スレッドへ送ってください。"


def focas_cycle_start(settings, client_factory=None):
    """設定の接続先につないで、サイクルスタートを1回送る。戻り (起動を確認できたか, 一言)。失敗は例外にしない。"""
    client = None
    try:
        client = (client_factory or focas_client.make_client)(settings)
        client.start()
        client.call("connect", {"host": settings.get("focas_host"), "port": int(settings.get("focas_port", 8193) or 8193),
                                "timeout": focas_client.connect_timeout(settings),
                                "families": dict(settings.get("focas_families") or {})})
        return cycle_start(client)
    except Exception as e:                      # 理由を画面に出す（人が起動ボタンを押せばよい）
        return False, str(getattr(e, "message", "") or e)
    finally:
        if client is not None:
            client.close()


def select_program(client, number):
    r = client.call("prog_select", {"number": int(number), "approved": True})
    b, a = (r.get("before") or {}).get("main"), (r.get("after") or {}).get("main")
    if r.get("selected"):
        return True, f"O{int(number):04d} を呼び出しました（前 O{b}）"
    return False, f"呼び出せていません（呼び出し中 O{a}）。メモリ運転・プログラムの有無を見てください"


def unattended_deps(client, settings=None):
    """無人実行の関数の組。client は FOCAS に接続済み。"""
    def is_running():
        v = client.call("status")["values"]
        return v["run"] == 3 or v["motion"] != 0
    return {"set_mode": lambda v: set_mode(client, v), "select_program": lambda n: select_program(client, n),
            "start": lambda: cycle_start(client), "is_running": is_running,
            "now": time.monotonic, "sleep": time.sleep}


def tcp_up(host, port=8193, timeout=2.0):
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def power_deps(settings, press=None):
    """電源入れ直しに渡す関数の組。press は試験用の差し替え。"""
    host, port = settings.get("focas_host"), settings.get("focas_port", 8193)
    return {
        "press": press or (lambda role: switchbot.press_role(settings, role)),
        "focas_up": lambda: tcp_up(host, port),
        "now": time.monotonic, "sleep": time.sleep,
    }


def power_cycle(settings, press=None):
    return power_sequence.cnc_power_cycle(power_deps(settings, press), one_button=switchbot.power_mode(settings) == "one", on_by_person=switchbot.power_mode(settings) == "off_only")


def save_record(rows, folder):
    """読むだけの記録を1つのファイルに残す（つまみの位置との対応表を作るため）。"""
    import json
    from pathlib import Path
    p = Path(folder)
    p.mkdir(parents=True, exist_ok=True)
    path = p / time.strftime("実験記録_%Y%m%d_%H%M%S.json")
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return str(path)


def read_pwe(client):
    """書込許可（8900 の #0）。1／0、読めなければ None。読むだけ。"""
    try:
        v = str(client.call("param_read", {"no": 8900, "label": ""}).get("value"))
        return int(v[-1]) if v[-1:] in ("0", "1") else None
    except Exception:
        return None


def pwe_text(v):
    return {1: "1（書ける）", 0: "0（書けない）"}.get(v, "読めません")


def restart_check(settings, client_factory, press=None):
    """再起動（電源OFF→待ち→ON→つながるまで）→状態とアラームの確認。戻り (成功か, ログ, 人がすること)。
    client_factory() は FOCAS に接続済みの client を返す（確認のときだけ作る）。"""
    def read_state():
        client = client_factory()
        try:
            st = client.call("status")
            txt = st.get("text") or {}
            alarms = []
            notes = [f"入れ直したあとの書込許可（8900#0）: {pwe_text(read_pwe(client))}"]
            if txt.get("alarm") == "書込許可のみ（SW0100）":     # 書込許可が入ったままなだけ（故障ではない）
                return {"alarm": "なし", "emergency": txt.get("emergency"), "alarms": [],
                        "notes": notes + ["書込可の表示（SW0100）が出ています。故障ではありません"]}
            if txt.get("alarm") not in (None, "", "なし"):
                try:
                    raw = client.call("alarms").get("alarms") or []
                    alarms = [str(a.get("text") or a.get("code") or a) for a in raw]
                except Exception:
                    alarms = []
            return {"alarm": txt.get("alarm"), "emergency": txt.get("emergency"), "alarms": alarms, "notes": notes}
        finally:
            client.close()
    deps = power_deps(settings, press)
    deps["read_state"] = read_state
    return power_sequence.restart_and_check(deps, one_button=switchbot.power_mode(settings) == "one", on_by_person=switchbot.power_mode(settings) == "off_only")
