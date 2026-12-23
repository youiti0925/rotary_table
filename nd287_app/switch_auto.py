# -*- coding: utf-8 -*-
"""フルクロ⇔セミクロを G10 で自動に切り替える流れ（Qt なし。2026-12-22）。**初めは無効**（設定 g10_switch_enabled=False）。

使えるのは、switch_trial の「実機の確かめ」（読む・G10・リセット・ボットの電源）が**その号機で通った**ときだけ
（switch_trial.auto_allowed）。まだ画面（easy_switch_ui）には繋いでいない。呼ぶ側が関数を渡す形（ctx）。

流れ（どの段も失敗したらそこで止まり、後の段へ進まない）:
  0 使ってよいか（設定・この号機の確かめ）／メモリ運転・リセット状態・非常停止なし／測定データ保存済み／書込許可が 1（8900#0）。SW0100 の表示の有無は問わない
  1 機械の今の値が、切替前か切替後のどちらかと合うか（どちらでもなければ書かない）
  2 控えを取る（取れなければ何も書かない）
  3 G10 L52 のプログラムを作って送り、起動して終わるまで待つ（書くのはこれだけ。FOCAS の書込はしない）
  4 読み戻して、切替後の値と全部合うか（合わなければ電源を切らずに止める。戻すのは控えから、人が）
  5 電源の入れ直し（ボット2個か1個）。切る前に保存済みと停止を確かめる
  6 つながり直したら、値をもう一度読む。SW0100 が出ていればリセットで消し、消えなければ人の手（CAN+RESET）を知らせる
原点（DS0300）は決め直さない（12-18 のゆうさんの決定: 任意）。出ていれば知らせるだけ。
"""
import json
import re
import time
from pathlib import Path

from . import easy_switch as ES, focas_backup, focas_ops
from . import switch_trial as T

PROGRAM_NUMBER = 7996
BIT_NUMBERS = (1815, 2000, 2209)          # ビット型（R に 8桁の 0/1 を並べる）。ほかは数値
_NUM = re.compile(r"^-?\d+$")            # R に小数点は使えない（FANUC 30i-B 取扱説明書 18章）


class AutoSwitchError(Exception):
    pass


def build_entries(targets, axis_no):
    """{番号: {"from","to"}} → [(番号, 軸の番号, R の文字)]。形が分からない値は書かない（ValueError）。"""
    out = []
    for no in sorted(targets):
        to = str(targets[no]["to"]).strip()
        if int(no) in BIT_NUMBERS:
            if not re.fullmatch(r"[01]{8}", to):
                raise ValueError(f"N{int(no):05d} の値 {to} を8桁の0/1にできません（* などが入っています）")
        elif not _NUM.match(to):
            raise ValueError(f"N{int(no):05d} の値 {to} を数値として書けません")
        out.append((int(no), int(axis_no), to))
    if not out:
        raise ValueError("書くものがありません")
    return out


def _read_all(client, targets, axis_no):
    out = {}
    for no in targets:
        r = client.call("param_read", {"no": int(no), "label": f"A{int(axis_no)}"})
        out[int(no)] = r.get("value")
    return out


def _classify(now, targets):
    """機械の今の値 → "before"（全部切替前）/ "after"（全部切替後）/ "mixed"（途中）/ "other"（どちらでもない）。"""
    n_from = n_to = 0
    for no, v in targets.items():
        got = now.get(int(no))
        if ES.same(no, got, v["to"]):
            n_to += 1
        elif ES.same(no, got, v["from"]):
            n_from += 1
        else:
            return "other"
    if n_to == len(targets):
        return "after"
    return "before" if n_from == len(targets) else "mixed"


def _log_path(settings, cnc_id, now):
    return Path(T.root_of(settings)) / T.FOLDER / f"自動切替ログ_{T._safe(cnc_id)}_{now}.json"


def run(client, settings, *, targets, axis_no, to_stage, ctx):
    """戻り {"ok","stage","lines","log"}。ctx: send / saved_ok / power_fn / reconnect / say / sleep / clock / now。"""
    say = ctx.get("say", lambda t: None)
    sleep, clock = ctx.get("sleep", time.sleep), ctx.get("clock", time.monotonic)
    lines = []

    def stop(stage, msg):
        lines.append(msg)
        say(msg)
        return finish(False, stage)

    def finish(ok, stage):
        res = {"ok": ok, "stage": stage, "lines": lines, "to_stage": to_stage, "axis_no": int(axis_no),
               "log": ""}
        try:
            p = _log_path(settings, cnc_id, ctx.get("now") or time.strftime("%Y%m%d_%H%M%S"))
            T.save(p, dict(res))
            res["log"] = str(p)
        except Exception:
            pass
        return res

    cnc_id = str((client.call("identify") or {}).get("cnc_id") or "")
    if not cnc_id:
        return {"ok": False, "stage": "0", "lines": ["機械ごとの番号（CNC ID）が読めません。何もしません"], "log": ""}
    rec = T.load(T.record_path(T.root_of(settings), cnc_id))
    ok, why = T.auto_allowed(settings, rec, cnc_id)
    if not ok:
        return stop("0", why)
    try:
        entries = build_entries(targets, axis_no)
    except ValueError as e:
        return stop("0", f"G10 で書けない値があります: {e}")
    init = focas_ops.servo_init_reasons(client, [{"no": n, "label": f"A{int(axis_no)}", "new": v["to"]} for n, v in targets.items()])
    if init:
        return stop("0", "始められません: " + "／".join(init))
    ok, why = T.stopped_in_memory(client)
    if not ok:
        return stop("0", "始められません: " + why)
    ok, why = T.safe_to_cut(client, ctx.get("saved_ok"))
    if not ok:
        return stop("0", "始められません（あとで電源を切るため）: " + why)
    if not T.write_enabled(client):
        return stop("0", "書込許可が入っていません。セッティング画面の PARAMETER WRITE を 1 にして、CAN を押しながら RESET を押してください。アプリは触りません")
    if "SW0100" in T._alarm_codes(client):            # 出ている間に起動できるかは未確定（23号機）。断らず、書いておく。起動しなければ 3 で止まる
        lines.append("書込許可の表示（SW0100）が出ています。このまま進めます")
    # 1 今の値
    now = _read_all(client, targets, axis_no)
    state = _classify(now, targets)
    lines.append("機械の今の値: " + ", ".join(f"N{n}={v}" for n, v in now.items()) + f"（{state}）")
    if state == "other":
        return stop("1", "切替前の値とも切替後の値とも違います。書きません（機械か用意した値を確かめてください）")
    if state == "after":
        return stop("1", "もう切替後の値です。書くものはありません")
    # 2 控え
    say("控えを取っています（取れなければ何も書きません）")
    try:
        res = focas_backup.take_backup(client, T.root_of(settings), settings, purpose="切替前",
                                       host=settings.get("focas_host"))
        info = focas_backup.load_info(Path(res.folder))
    except Exception as e:
        return stop("2", f"控えが取れませんでした（{getattr(e, 'message', e)}）。何も書いていません")
    if not info or not info.get("complete"):
        return stop("2", "控えが完全ではありません。何も書いていません")
    lines.append("控え: 取りました")
    # 3 G10 を送って走らせる
    data = T.carto_nc.nc_bytes(T.g10_lines(PROGRAM_NUMBER, entries, comment="ND287 SWITCH"))
    ok, msg = ctx["send"](data, {PROGRAM_NUMBER}, PROGRAM_NUMBER)
    lines.append("G10 のプログラムを送る: " + msg)
    if not ok:
        return stop("3", "送れませんでした。何も書いていません")
    ok, msg = T.run_program(client, PROGRAM_NUMBER, say=say, sleep=sleep, clock=clock)
    lines.append("G10 の運転: " + msg)
    if not ok:
        return stop("3", "止まりました。機械の値は読み戻して確かめてください（控えから戻せます）")
    # 4 読み戻し
    now = _read_all(client, targets, axis_no)
    state = _classify(now, targets)
    lines.append("書いたあとの値: " + ", ".join(f"N{n}={v}" for n, v in now.items()) + f"（{state}）")
    if state != "after":
        return stop("4", "切替後の値と合いません。電源は切りません。控えから戻すか、状態を確かめてください（自動では戻しません）")
    new = [t for t in T._alarm_texts(client) if t.split()[0] not in ("SW0100", "PW0000", "DS0300")]
    if new:
        return stop("4", "ほかのアラームが出ています: " + " / ".join(new) + "。電源は切りません")
    # 5 電源の入れ直し
    ok, why = T.safe_to_cut(client, ctx.get("saved_ok"))
    if not ok:
        return stop("5", "電源は切りません: " + why)
    client.close()
    ok, log, todo = ctx["power_fn"]()
    lines += [str(x) for x in log] + ["人がすること: " + t for t in todo]
    if not ok:
        return stop("5", "電源の入れ直しが通りませんでした。値は書けています。機械の状態を確かめてください")
    # 6 つながり直して確かめる
    client = ctx["reconnect"]()
    try:
        now = _read_all(client, targets, axis_no)
        state = _classify(now, targets)
        lines.append("入れ直したあとの値: " + ", ".join(f"N{n}={v}" for n, v in now.items()) + f"（{state}）")
        if state != "after":
            return stop("6", "入れ直したあとの値が切替後と合いません")
        codes = T._alarm_codes(client)
        if "DS0300" in codes:
            lines.append("DS0300（原点が要る）が出ています。決め直さない選び方のときは、このまま測れるか確かめてください")
        if "SW0100" in codes:
            client.call("reset", {"approved": True})
            if "SW0100" in T._alarm_codes(client):   # このままだと次の測定をアプリが起動できない。切替は済んでいるので、残りの人の手を言う
                lines.append("人がすること: " + T.E.PWE_START_HINT)
            else:
                lines.append("SW0100: リセットで消えました")
        extra = [t for t in T._alarm_texts(client) if t.split()[0] not in ("SW0100", "DS0300")]
        if extra:
            return stop("6", "アラームが出ています: " + " / ".join(extra))
    finally:
        try:
            client.close()
        except Exception:
            pass
    lines.append("切替が終わりました。次は原点（任意）と、測定プログラムの送り")
    return finish(True, "done")
