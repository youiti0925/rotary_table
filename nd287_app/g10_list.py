# -*- coding: utf-8 -*-
"""決めた値の一覧を G10 L52 で書く（Qt なし。2026-12-23。TWA-100 の仮モーターの「残りの値」用）。

**危ない番号は G10 では書かない**（アプリの今ある書き方で書く）。安全側の分け方:
  「安全」と言える番号の一覧（SAFE）に載っているものだけ G10。載っていなければ、知らない番号も含めて「危ない側」。
  SAFE は FANUC の資料に裏付けがある番号だけ。広げるときは1か所（SAFE）に、根拠と一緒に足す。
  R に小数点は使えない（説明書）。小数の値は単位の換算が要り、間違えると 1000 倍ずれるので G10 では書かない。

流れ（どの段も失敗したらそこで止まる。値は同じ値でも書かない）:
  0 この号機の確かめ（①読む・⑤G10）が通っている／メモリ運転・止まっている／書込許可(SW0100)が入っている
  1 今の値を読む（読めない番号があれば書かない）→ 書く・もう同じ・危ない側（G10では書かない）に分けて**一覧を出す**
     confirmed=False のときはここまで（書かない）。人が一覧を見て confirmed=True で呼び直す
  2 控え（取れなければ何も書かない）
  3 安全側だけの G10 L52 を送って走らせる
  4 読み戻し: 書いた番号が合う・危ない側の番号は**変わっていない**・ほかのアラームが無い
  5 power_fn があれば電源の入れ直し→つなぎ直して読み戻し（合わなければ止める）
"""
import re
import time
from pathlib import Path

from . import easy_switch as ES, focas_backup, focas_ops
from . import switch_trial as T

PROGRAM_NUMBER = 7995
_NUM = re.compile(r"^-?\d+$")

# G10 で書いてよい番号。**FANUC の資料に G10 で変える物として書いてある番号だけ**（2026-12-23 に絞った）。
#   根拠: FANUC 30i/31i/32i-MODEL B 取扱説明書 18章「PROGRAMMABLE PARAMETER INPUT (G10)」
#   「加工条件に合わせて最大切削送り速度・切削の時定数を変える」のに使う、とある。1622 がその時定数。
#   23号機は 31i-A で、A の説明書そのものは読めていない（B の文）。
SAFE = {1622: "切削送りの加減速の時定数（説明書に G10 で変える用途として書いてある）"}
# 危ない側の番号と理由。ここに無い番号も、SAFE に無ければ危ない側（DEFAULT_REASON）。
_NO_DOC = "G10 で安全に変えられると書いた資料が見つからない"
DANGER = {
    2020: "モーター番号（サーボの初期化。2000の#1と一緒に書き、電源入れ直しが要る）",
    2000: "サーボの初期化のビット（DGPR など）",
    1815: "検出器の種類・原点（フル/セミ）。電源入れ直しが要る",
    1821: "参照カウンタ容量（原点・位置の基準）",
    2018: "別置検出器の設定", 2022: "モーターの回転方向",
    2023: "検出器のパルス数（速度）", 2024: "検出器のパルス数（位置）",
    2084: "フレキシブル送り歯車の比（分子）", 2085: "フレキシブル送り歯車の比（分母）",
    2209: "サーボ機能のビット",
    1825: "サーボのループゲイン（動きが変わる）",
    1828: "移動中の位置偏差の上限", 1829: "停止中の位置偏差の上限",
    1005: "原点復帰の設定", 1006: "軸の種類（直線/回転）", 1020: "軸の名前", 1022: "基本座標系の軸",
    1851: "バックラッシ補正量（説明書: 変えたら手動の原点復帰が要る。しないと位置がずれることがある）",
    1852: "早送りのバックラッシ補正量（同じ注意）",
    1320: "ストロークリミット＋（説明書の例は別の番号 1322。1320 は" + _NO_DOC + "）",
    1321: "ストロークリミット−（同上）",
    1420: "早送り速度（掲示板に使った例はあるが FANUC の資料ではない。小数の値の書き方も例で食い違う）",
    1421: "早送りの F0 の速度（" + _NO_DOC + "）",
    1620: "早送りの時定数（説明書にあるのは切削の時定数だけ）", 1621: "早送りの時定数（同上）",
    1826: "インポジション幅（" + _NO_DOC + "）",
}
DEFAULT_REASON = "資料で安全と言えない番号（G10 では書かない）"


def classify(no):
    """番号 → ("safe", 説明) / ("danger", 理由)。"""
    no = int(no)
    if no in DANGER:
        return "danger", DANGER[no]
    if no in SAFE:
        return "safe", SAFE[no]
    return "danger", DEFAULT_REASON


def _to(v):
    return str(v["to"] if isinstance(v, dict) else v).strip()


def plan(targets, now):
    """targets {番号: 値か {"to"}}・now {番号: 今の値} → 行の一覧。
    各行 {"no","to","now","kind": write/same/danger/bad/unread, "why"}。"""
    rows = []
    for no in sorted(int(n) for n in targets):
        to = _to(targets[no] if no in targets else targets[str(no)])
        got = now.get(no)
        kind, why = classify(no)
        if kind == "safe" and re.fullmatch(r"-?\d+\.\d*", to):
            kind, why = "danger", "小数の値（G10 の R に小数点は使えない。換算を間違えると桁がずれる）"
        row = {"no": no, "to": to, "now": got, "why": why}
        if kind == "danger":
            row["kind"] = "same" if ES.same(no, got, to) else "danger"
        elif got is None:
            row["kind"], row["why"] = "unread", "今の値が読めません"
        elif not _NUM.match(to):
            row["kind"], row["why"] = "bad", f"値 {to} を数値として書けません"
        elif ES.same(no, got, to):
            row["kind"] = "same"
        else:
            row["kind"] = "write"
        rows.append(row)
    return rows


def plan_lines(rows):
    """人に見せる一覧（書く／もう同じ／非常停止中に書く）。"""
    name = {"write": "G10で書く", "same": "もう同じ", "danger": "G10では書かない",
            "bad": "書けない値", "unread": "読めない"}
    return [f"N{r['no']:05d}  {r['now']} → {r['to']}   [{name[r['kind']]}] {r['why']}" for r in rows]


def _read_all(client, nos, axis_no):
    out = {}
    for no in nos:
        try:
            out[int(no)] = client.call("param_read", {"no": int(no), "label": f"A{int(axis_no)}"}).get("value")
        except Exception:
            out[int(no)] = None
    return out


def _log_path(settings, cnc_id, now):
    return Path(T.root_of(settings)) / T.FOLDER / f"G10一覧ログ_{T._safe(cnc_id)}_{now}.json"


def run(client, settings, *, targets, axis_no, ctx, confirmed=False):
    """戻り {"ok","stage","rows","danger","lines","log"}。ctx: send / saved_ok / say / sleep / clock / now、
    省略できる power_fn（電源の入れ直し）と reconnect。"""
    say = ctx.get("say", lambda t: None)
    sleep, clock = ctx.get("sleep", time.sleep), ctx.get("clock", time.monotonic)
    lines, state = [], {"rows": []}

    def finish(ok, stage):
        rows = state["rows"]
        res = {"ok": ok, "stage": stage, "rows": rows, "axis_no": int(axis_no), "lines": lines, "log": "",
               "danger": [r["no"] for r in rows if r["kind"] == "danger"]}
        try:
            p = _log_path(settings, cnc_id, ctx.get("now") or time.strftime("%Y%m%d_%H%M%S"))
            T.save(p, dict(res))
            res["log"] = str(p)
        except Exception:
            pass
        return res

    def stop(stage, msg):
        lines.append(msg)
        say(msg)
        return finish(False, stage)

    cnc_id = str((client.call("identify") or {}).get("cnc_id") or "")
    if not cnc_id:
        return {"ok": False, "stage": "0", "rows": [], "danger": [], "lines": ["機械ごとの番号（CNC ID）が読めません。何もしません"], "log": ""}
    rec = T.load(T.record_path(T.root_of(settings), cnc_id))
    for item in ("read", "g10_same"):
        if not T.passed(rec, item):
            return stop("0", f"この号機では確かめが通っていません（{dict((i, t) for i, t, _w in T.ITEMS)[item]}）。G10 では書きません")
    init = focas_ops.servo_init_reasons(client, [{"no": int(n), "label": f"A{int(axis_no)}", "new": _to(v)} for n, v in targets.items()
                                                 if classify(n)[0] == "safe"])
    if init:
        return stop("0", "始められません: " + "／".join(init))
    ok, why = T.stopped_in_memory(client)
    if not ok:
        return stop("0", "始められません: " + why)
    if "SW0100" not in T._alarm_codes(client):
        return stop("0", "書込許可が入っていません（SW0100 が出ていません）。アプリは触りません")
    # 1 今の値と一覧
    now = _read_all(client, [int(n) for n in targets], axis_no)
    rows = state["rows"] = plan(targets, now)
    lines += plan_lines(rows)
    bad = [r for r in rows if r["kind"] in ("bad", "unread")]
    if bad:
        return stop("1", "書けない行があります: " + "、".join(f"N{r['no']}（{r['why']}）" for r in bad) + "。何も書いていません")
    todo = [r for r in rows if r["kind"] == "write"]
    if not todo:
        lines.append("G10 で書くものはありません" + ("（残りは、機械へ直接書く画面で書いてください）" if any(r["kind"] == "danger" for r in rows) else ""))
        return finish(True, "nothing")
    if not confirmed:
        lines.append(f"一覧です。G10 で書くのは {len(todo)} 件（まだ書いていません）。確かめて「書く」を押してください")
        return finish(True, "plan")
    # 2 控え
    say("控えを取っています（取れなければ何も書きません）")
    try:
        res = focas_backup.take_backup(client, T.root_of(settings), settings, purpose="G10一覧",
                                       host=settings.get("focas_host"))
        info = focas_backup.load_info(Path(res.folder))
    except Exception as e:
        return stop("2", f"控えが取れませんでした（{getattr(e, 'message', e)}）。何も書いていません")
    if not info or not info.get("complete"):
        return stop("2", "控えが完全ではありません。何も書いていません")
    lines.append("控え: 取りました")
    # 3 G10（安全側だけ）
    entries = [(r["no"], int(axis_no), r["to"]) for r in todo]
    data = T.carto_nc.nc_bytes(T.g10_lines(PROGRAM_NUMBER, entries, comment="ND287 G10 LIST"))
    ok, msg = ctx["send"](data, {PROGRAM_NUMBER}, PROGRAM_NUMBER)
    lines.append("G10 のプログラムを送る: " + msg)
    if not ok:
        return stop("3", "送れませんでした。何も書いていません")
    ok, msg = T.run_program(client, PROGRAM_NUMBER, say=say, sleep=sleep, clock=clock)
    lines.append("G10 の運転: " + msg)
    if not ok:
        return stop("3", "止まりました。値は読み戻して確かめてください（控えから戻せます）")
    # 4 読み戻し
    def verify(c, label):
        got = _read_all(c, [r["no"] for r in rows], axis_no)
        wrong = [r["no"] for r in todo if not ES.same(r["no"], got.get(r["no"]), r["to"])]
        moved = [r["no"] for r in rows if r["kind"] == "danger" and not ES.same(r["no"], got.get(r["no"]), r["now"])]
        lines.append(f"{label}: " + ", ".join(f"N{n}={v}" for n, v in got.items()))
        return wrong, moved

    wrong, moved = verify(client, "書いたあとの値")
    if moved:
        return stop("4", "G10 で書かないはずの番号が変わっています: " + "、".join(f"N{n}" for n in moved) + "。止めます。控えから戻してください")
    if wrong:
        return stop("4", "書いた値と合わない番号があります: " + "、".join(f"N{n}" for n in wrong) + "。電源は切りません")
    new = [t for t in T._alarm_texts(client) if t.split()[0] not in ("SW0100", "PW0000", "DS0300")]
    if new:
        return stop("4", "ほかのアラームが出ています: " + " / ".join(new) + "。電源は切りません")
    lines.append(f"G10 で {len(todo)} 件を書き、読み戻しが合いました")
    # 5 電源の入れ直し（渡されたときだけ）
    if ctx.get("power_fn"):
        ok, why = T.safe_to_cut(client, ctx.get("saved_ok"))
        if not ok:
            return stop("5", "電源は切りません: " + why)
        client.close()
        ok, log, todo_h = ctx["power_fn"]()
        lines += [str(x) for x in log] + ["人がすること: " + t for t in todo_h]
        if not ok:
            return stop("5", "電源の入れ直しが通りませんでした。値は書けています")
        c2 = ctx["reconnect"]()
        try:
            wrong, moved = verify(c2, "入れ直したあとの値")
            if wrong or moved:
                return stop("5", "入れ直したあとの値が合いません: " + "、".join(f"N{n}" for n in wrong + moved))
            extra = [t for t in T._alarm_texts(c2) if t.split()[0] not in ("SW0100", "DS0300")]
            if extra:
                return stop("5", "アラームが出ています: " + " / ".join(extra))
        finally:
            try:
                c2.close()
            except Exception:
                pass
    if any(r["kind"] == "danger" for r in rows):
        lines.append("残り（機械へ直接書く画面で書く）: " + "、".join(f"N{r['no']}" for r in rows if r["kind"] == "danger"))
    return finish(True, "done")
