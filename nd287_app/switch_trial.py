# -*- coding: utf-8 -*-
"""フルクロ⇔セミクロの自動の切替の「実機の確かめ」（Qt なし。窓は experiment_dialog.py の「実機の確かめ」。2026-12-22）。

背景: ゆうさん「G10なら全部メモリ運転でできる？」「書込許可はそっちで入り切りできる？」「電源offはそっちから？」。
どれも**この機械で通るかが未確認**なので、機械の前で上から1つずつ人が押して確かめ、結果を**号機ごと（CNC ID）**に残す。
通った号機だけで、自動の切替（switch_auto.py。初めは無効）が使える。

守る事:
  ・機械に書く項目は、控えが取れなければ何もしない。書くのは**今と同じ値**だけ（4・5）。
  ・リセットは「6」（SW0100 を消す試し）と、止められない時の片付けだけ。普通の起動の前には送らない。
  ・電源を切る前に、測定データの保存済み（人の確認）と機械の停止を確かめる。
  ・各項目は1つずつ人が押す。項目どうしは独立（だめな項目があっても、ほかを試せる。結果は全部残す）。
実機は未確認。偽物の機械での試験だけ（tests/test_switch_trial.py）。
"""
import base64
import json
import re
import time
from pathlib import Path

from . import carto_nc, focas_backup, focas_client as C, focas_ops, no_estop
from . import experiment_ops as E
from .focas_helper import HOLD_LEFT_TEXT, label_kind

FOLDER = "切替の確かめ"
VERSION = 1
TEST_NUMBER = 7998              # G10 の試しプログラム（O7600〜O7999 は空きの範囲）
NOP_NUMBER = 7997               # 5秒待つだけのプログラム（6 でリセットのあとに起動できるかを見る。M30だけだと一瞬で終わり、始まったかを見落とす）
SPLIT_NUMBERS = (7993, 7994)    # 待ち方C（段ごとに分けて、終わったらアプリがすぐ次を起動）の試し。5秒待つだけの2本
SAME_PARAM = (20, "")           # 同じ値を書く試しの番号と軸の指し方。0020（入出力チャンネル）は 11-22 に31i実機で書けて戻せた

# (id, 画面の見出し, 機械に書く・動かす項目か)。番号は窓の「詳しい操作」の ①〜⑥ と重ならないよう、丸なしの 1〜7
ITEMS = (
    ("read", "1 信号と状態を読む", False),
    ("m00", "2 M00からの再開", True),
    ("mode", "3 MDI⇄メモリ運転", True),
    ("write_same", "4 非常停止なしで同じ値を書く", True),
    ("g10_same", "5 G10で同じ値を書く", True),
    ("reset_sw0100", "6 リセットでSW0100を消す→起動", True),
    ("bot_power", "7 ボットで電源の入り切り", True),
    ("split", "8 プログラムを分ける形を試す（2本を続けて起動）", True),
    ("numbers", "9 入れ替えの番号を同じ値で1つずつ試す", True),
)
# 項目ごとの説明（確認の窓に出す。何が起きるか）
WHAT = {
    "read": "読むだけです（SW0100・書込許可 8900#0・3116 を含む）。",
    "m00": "控えを取り、軸の動かない約20秒のプログラム(O7999)を送って、起動→M00→再開を2回確かめます。",
    "mode": "モードを MDI→メモリ運転に切り替えます（G0043）。",
    "write_same": "控えを取ってから、0020 に今と同じ値を、非常停止なしで書きます。",
    "g10_same": "控えを取り、O7998 を送り、G10 で 0020 に今と同じ値を書きます（メモリ運転のまま）。",
    "reset_sw0100": "NC をリセットして SW0100 が消えるかを見て、5秒待つだけの O7997 を起動します（軸は動きません）。",
    "bot_power": "制御装置の電源をボットで切って入れ直します。",
    "split": "控えを取り、5秒待つだけのプログラム2本(O7993・O7994)を送ります。1本目をアプリが起動し、終わったらすぐ2本目を起動します（軸は動きません）。",
    "numbers": "控えを取ってから、下の番号に今と同じ値を、非常停止なしで1つずつ書いて読み戻します。1つでも通らなければ止まります。\n"
               "モーターに電気が入ったまま書きます。操作盤で取り外しにできる軸なら、先に取り外しにするのがお勧めです。\n"
               "1815・2000・2020 は、ここでは書きません。電源の入れ直しを求めるアラーム（PW0000）が出ることがあります。",
}
ITEM_IDS = tuple(i for i, _t, _w in ITEMS)
TITLE = {i: t for i, t, _w in ITEMS}
# 自動の切替に要る項目（2・3・4 は自動の流れでは使わないので、通っていなくてよい）
REQUIRED_FOR_AUTO = ("read", "g10_same", "reset_sw0100", "bot_power")


# ------------------------------------------------------------------ 号機ごとの記録
def _safe(text):
    return re.sub(r'[\\/:*?"<>|\s]+', "_", str(text or "").strip()) or "-"


def root_of(settings):
    return focas_backup.resolve_root({"focas_backup_dir": (settings or {}).get("focas_backup_dir", "")})


def record_path(root, cnc_id):
    return Path(root) / FOLDER / f"{_safe(cnc_id)}.json"


def load(path):
    """記録を読む。無い・壊れているときは空の記録（何も通っていない扱い）。"""
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(d, dict) and d.get("v") == VERSION and isinstance(d.get("items"), dict):
            return d
    except Exception:
        pass
    return {"v": VERSION, "cnc_id": "", "items": {}, "history": []}


def save(path, rec):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def mark(path, cnc_id, item, ok, note="", detail=None, now=None):
    """結果を残す。戻り値は新しい記録。通らなかった結果も履歴に残す（消さない）。"""
    rec = load(path)
    rec["cnc_id"] = cnc_id
    when = now or time.strftime("%Y-%m-%d %H:%M:%S")
    rec["items"][item] = {"passed": bool(ok), "when": when, "note": note, "detail": detail or {}}
    rec.setdefault("history", []).append({"item": item, "passed": bool(ok), "when": when, "note": note})
    save(path, rec)
    return rec


def passed(rec, item):
    return bool(((rec or {}).get("items") or {}).get(item, {}).get("passed"))


def can_run(rec, item):
    """押してよいか。**項目どうしは独立**（M00やモードがだめでも G10 は試せる）。
    読むだけの「1」はいつでも、ほかは「1」が通っていれば（機械が読めて、号機が分かる）押せる。
    各項目が本当に要る前提（メモリ運転・SW0100・保存済みの確認など）は、項目の中で見る。"""
    return item == "read" or passed(rec, "read")


def next_item(rec):
    for i in ITEM_IDS:
        if not passed(rec, i):
            return i
    return ""


def auto_allowed(settings, rec, cnc_id=""):
    """この号機で自動の切替を使ってよいか。戻り (使えるか, 使えない理由の文)。設定が無効（既定）なら使えない。"""
    if not (settings or {}).get("g10_switch_enabled"):
        return False, "自動の切替は無効です（設定 g10_switch_enabled。初めは無効）"
    if cnc_id and rec.get("cnc_id") and rec.get("cnc_id") != cnc_id:
        return False, "確かめの記録は別の機械のものです（機械ごとの番号が違います）"
    miss = [TITLE[i].split("（")[0].strip() for i in REQUIRED_FOR_AUTO if not passed(rec, i)]
    if miss:
        return False, "この号機で確かめが通っていない項目があります: " + " / ".join(miss)
    return True, ""


def status_lines(settings, rec, cnc_id=""):
    ok, why = auto_allowed(settings, rec, cnc_id)
    return "自動の切替: 使えます" if ok else "自動の切替: 使えません。" + why


# ------------------------------------------------------------------ 共通の部品
def _vals(client):
    return client.call("status")["values"]


def _alarm_codes(client):
    return [str(a.get("code") or "") for a in client.call("alarms").get("alarms") or []]


def _alarm_texts(client):
    return [f"{a.get('code')} {a.get('text', '')}".strip() for a in client.call("alarms").get("alarms") or []]


def snapshot(client):
    """起動が効かなかった時などの記録: 状態・G7・G8・G43・F0・F3・アラーム。読むだけ。戻り (記録の辞書, 文の一覧)。"""
    try:
        row, lines = E.read_snapshot(client, "")
        alarms = _alarm_texts(client)
        lines = list(lines) + ["アラーム: " + (" / ".join(alarms) if alarms else "なし")]
        return {"pmc": row["pmc"], "status": row["status"].get("values"), "alarms": alarms}, lines
    except Exception as e:
        return {"error": str(getattr(e, "message", e))}, [f"信号を読めませんでした: {getattr(e, 'message', e)}"]


def _fail(lines, msg, **detail):
    return {"ok": False, "lines": list(lines) + [msg], "detail": detail}


def stopped_in_memory(client):
    """メモリ運転・リセット状態・非常停止なし・動いていない。戻り (ok, 理由)。"""
    v = _vals(client)
    why = []
    if v.get("run") != 0 or v.get("motion") != 0:
        why.append("機械がリセット状態ではありません")
    if v.get("aut") != 1:
        why.append("メモリ運転ではありません（「3 MDI⇄メモリ運転」で切り替えるか、つまみをメモリ運転に）")
    if v.get("emergency") != 0:
        why.append("非常停止がかかっています")
    return (not why), "・".join(why)


def wait_finished(client, *, limit=60.0, sleep=time.sleep, clock=time.monotonic):
    """起動のあと、運転が終わってリセット状態に戻るまで待つ。戻り (終わったか, 運転を見たか)。"""
    t0, seen = clock(), False
    while clock() - t0 < limit:
        v = _vals(client)
        running = v.get("run") in (2, 3, 4) or v.get("motion") != 0
        if running:
            seen = True
        elif v.get("run") == 0 and (seen or clock() - t0 > 3.0):
            return True, seen
        sleep(0.3)
    return False, seen


def send_program(client, settings, data, nums, number, *, confirm_overwrite=lambda n: False, say=lambda t: None):
    """控えを取って1本送る（carto_dialog._send_data と同じ手順の Qt なし版）。戻り (成功か, 一言)。控えが取れなければ何も送らない。"""
    ident = client.call("identify")
    folder = settings.get("focas_prog_folder") or focas_ops.DEFAULT_PROG_FOLDER
    try:
        states = focas_ops.inspect_programs(client, data, carto_nc.fanuc.DEFAULT_EOB, folder=folder)
    except Exception:
        states = {}
    if states and all(v == "same" for v in states.values()):
        return True, "もう入っています（送りません）"
    say("機械の控えを取っています")
    res = focas_backup.take_backup(client, root_of(settings), settings, purpose="書込前", host=settings.get("focas_host"),
                                   only_programs=set(nums))
    common = dict(folder=folder, cnc_id=ident.get("cnc_id"), backup_info=focas_backup.load_info(Path(res.folder)),
                  allowed=focas_ops.DEFAULT_ALLOWED_ALARMS)
    plan = focas_ops.check_program_send(client, data, carto_nc.fanuc.DEFAULT_EOB, **common)
    if plan.get("reasons"):
        return False, " / ".join(str(r) for r in plan["reasons"])
    overwrite = False
    if plan.get("overwrite_needed"):
        overwrite = bool(confirm_overwrite(number))
        if not overwrite:
            return False, f"機械にもう O{number} があります。入れ替えませんでした"
    result = focas_ops.run_program_send(client, data, carto_nc.fanuc.DEFAULT_EOB, approved=True, overwrite=overwrite, **common)
    if result.get("ok"):
        return True, "送りました（読み戻しも一致）"
    notes = [str(i.get("note") or "") for i in result.get("items", [])]
    return False, "送れませんでした: " + (" / ".join(n for n in notes if n) or str(result))


def g10_lines(number, entries, comment="G10 TEST"):
    """G10 L52 のプログラム。entries は [(番号, 軸の番号か None, 値の文字)]。G10 は1ブロックだけで書く。
    頭で3秒待つ: 起動の信号を入れている間（最長1秒）に終わってしまうと、続けて入れた信号でもう一度走る（2026-12-23 23号機で3回走った）。"""
    out = ["%", f"O{int(number)}({comment})", "G04X3.", "G10L52"]
    for no, axis, val in entries:
        out.append(f"N{int(no):05d}" + (f"P{int(axis)}" if axis else "") + f"R{val}")
    out += ["G11", "M30", "%"]
    return out


def run_program(client, number, *, say, sleep=time.sleep, clock=time.monotonic, limit=60.0):
    """呼び出して起動し、終わるまで待つ。戻り (ok, 一言)。起動の確認は experiment_ops と同じ。"""
    ok, msg = E.select_program(client, number)
    if not ok:
        return False, msg
    ok, msg = E.start_with_retry(client, expect_program=number, say=say, sleep=sleep)
    if not ok:
        return False, "起動できませんでした: " + msg
    done, seen = wait_finished(client, limit=limit, sleep=sleep, clock=clock)
    if not done:
        return False, "運転が終わりません（機械の状態を見て、止めるなら送り停止→リセット）"
    return True, "運転が終わりました" + ("" if seen else "（運転中の状態は見えませんでした。短いプログラムのときは普通です）")


def split_trial_lines():
    """待ち方Cの試しの2本。軸の指令は1行も無い。"""
    a, b = SPLIT_NUMBERS
    return ["%", f"O{a}(SPLIT TEST 1)", "G04X5.", "M30", f"O{b}(SPLIT TEST 2)", "G04X5.", "M30", "%"]


def split_trial(client, send, say=lambda t: None, sleep=time.sleep, clock=time.monotonic, lines=None):
    """待ち方Cの試し: 1本目を起動 → 終わる（リセット状態）→ すぐ2本目を選んで起動 → 終わる。間の秒数も残す。
    始まったか分からない時・終わらない時は、そこで止めて次を起動しない。"""
    from . import carto_m00
    lines = [] if lines is None else lines
    a, b = SPLIT_NUMBERS
    if E.hold_left(client):                             # 送る前に分かる事は、送る前に言う
        return _fail(lines, "起動しません: " + HOLD_LEFT_TEXT + "。何も送っていません")
    ok, msg = send(carto_nc.nc_bytes(split_trial_lines()), set(SPLIT_NUMBERS), a)
    lines.append("送る: " + msg)
    if not ok:
        return _fail(lines, "試しのプログラムを送れませんでした")
    say(f"1本目 O{a} を起動します")
    ok, msg = run_program(client, a, say=say, sleep=sleep, clock=clock)
    lines.append(f"1本目 O{a}: {msg}")
    if not ok:
        return _fail(lines, "2本目は起動していません")
    t0 = clock()
    say(f"1本目が終わりました。すぐ2本目 O{b} を起動します")
    ok, msg = carto_m00.start_next(client, b, None, say=say, sleep=sleep)
    gap = clock() - t0
    lines.append(f"2本目 O{b}: {msg}")
    if not ok:
        return _fail(lines, "2本目を起動できませんでした", gap=gap)
    lines.append(f"1本目の終わりを見てから、2本目の動き出しを見るまで {gap:.1f} 秒")
    done, _seen = wait_finished(client, limit=60.0, sleep=sleep, clock=clock)
    if not done:
        return _fail(lines, "2本目の運転が終わりません（機械の状態を見て、止めるなら送り停止→リセット）", gap=gap)
    lines.append("2本とも終わりました。この機械は、プログラムを分ける形で続けられます（軸の動かない試しでの結果です）")
    return {"ok": True, "lines": lines, "detail": {"gap": round(gap, 2)}}


# ------------------------------------------------------------------ ① 読む
def read_signals(client, say=lambda t: None):
    row, lines = E.read_snapshot(client, "")
    alarms = [str(a) for a in _alarm_texts(client)]
    codes = _alarm_codes(client)
    lines = list(lines) + ["アラーム: " + (" / ".join(alarms) if alarms else "なし")]
    sw = "SW0100" in codes
    lines.append("SW0100（書込許可が入っているしるし）: " + ("出ています" if sw else "出ていません。書込許可が0か、入れても電源を入れ直すまで出ない機械（21号機）"))
    params = {}
    for no, name in ((8900, "書込許可 PWE（8900#0・0i-F Plus）"), (3116, "3116（PWR・SW0100 をリセットで消すか）")):
        try:
            r = client.call("param_read", {"no": no, "label": ""})
            params[str(no)] = r.get("value")
            lines.append(f"N{no} {name} = {r.get('value')}")
        except Exception as e:
            params[str(no)] = None
            lines.append(f"N{no} {name}: 読めません（{getattr(e, 'message', e)}）。この機種に無い番号かもしれません")
    detail = {"pmc": row["pmc"], "status": row["status"].get("values"), "alarms": alarms, "sw0100": sw, "params": params}
    return {"ok": True, "lines": lines, "detail": detail}


# --- 3 モード
def mode_switch(client, say=lambda t: None, lines=None):
    v = _vals(client)
    lines = [] if lines is None else lines             # 途中で止まっても、呼ぶ側（run_item）に行が残る
    lines += [f"今のモード表示: aut={v.get('aut')}"]
    if v.get("run") != 0 or v.get("motion") != 0:
        return _fail(lines, "機械がリセット状態ではありません。何も書いていません")
    steps = []
    orig = v.get("aut")
    for name, val, want in (("MDI", 0, 0), ("メモリ運転", 1, 1)):
        held, msg = E.set_mode(client, val)
        aut = _vals(client).get("aut")
        lines.append(f"{name}へ（G0043={val}）: {msg}。モード表示 aut={aut}")
        steps.append({"name": name, "held": held, "aut": aut})
        if not held or aut != want:
            if orig in (0, 1) and aut != orig:                 # 途中で止まったら、元のモード（MDI かメモリ）に戻しておく
                try:
                    E.set_mode(client, orig)
                    lines.append(f"元のモード（aut={orig}）に戻しました")
                except Exception as e:
                    lines.append(f"元のモードに戻せませんでした（{getattr(e, 'message', e)}）。つまみで戻してください")
            return _fail(lines, f"{name}になりませんでした。ラダーがつまみの位置で G0043 を書き直している可能性があります。"
                                "つまみを今の位置から動かしてください", steps=steps)
    lines.append("最後はメモリ運転にしてあります")
    return {"ok": True, "lines": lines, "detail": {"steps": steps}}


# ------------------------------------------------------------------ 4 非常停止なしで同じ値をアプリから書く
def write_same(client, settings, say=lambda t: None, lines=None):
    no, label = SAME_PARAM
    ident = client.call("identify")
    cnc_id = ident.get("cnc_id")
    lines = [] if lines is None else lines             # 途中で止まっても、呼ぶ側（run_item）に行が残る
    ok, why = stopped_in_memory(client)
    if not ok and "非常停止" in why:
        return _fail(lines, "非常停止がかかっています。この確かめは非常停止なしでやります。何も書いていません")
    say("控えを取っています（取れなければ何も書きません）")
    try:
        res = focas_backup.take_backup(client, root_of(settings), settings, purpose="確かめ", host=settings.get("focas_host"),
                                       dumps=("param",))
        info = focas_backup.load_info(Path(res.folder))
    except Exception as e:
        return _fail(lines, f"控えが取れませんでした（{getattr(e, 'message', e)}）。何も書いていません")
    if not info or not info.get("complete"):
        return _fail(lines, "控えが完全ではありません。何も書いていません")
    lines.append("控え: 取りました")
    old = focas_ops._ESTOP_MODE
    focas_ops.set_estop_mode("released_only")            # 非常停止なしのときだけ書く
    try:
        reasons, al0 = focas_ops._gate(client, cnc_id=cnc_id, backup_info=info, allowed=focas_ops.DEFAULT_ALLOWED_ALARMS,
                                       pwe_by_alarm=False)
    finally:
        focas_ops.set_estop_mode(old)
    if reasons:
        return _fail(lines, "書ける状態ではありません: " + " ／ ".join(reasons))
    cur, kind = focas_ops._read_value(client, {"no": no, "label": label})
    key = f"{kind}/{label_kind(label)}"
    lines.append(f"N{no:04d} の今の値: {cur}（これと同じ値を書きます）")
    codes0 = [str(a.get("code") or "") for a in al0]
    try:
        client.call("param_write", {"no": no, "label": label, "value": str(cur), "verified": [key]})
    except C.FocasError as e:
        lines.append(f"書けませんでした: {e.message}")
        rc = (getattr(e, "detail", None) or {}).get("rc")
        hint = {7: "書込許可が入っていません（セッティング画面の PARAMETER WRITE を 1 に）",
                12: "モードが合いません（MDI にするか非常停止が要る機械）"}.get(rc, "")
        return _fail(lines, hint or "機械が断りました", rc=rc, kind=e.kind)
    after, _k = focas_ops._read_value(client, {"no": no, "label": label})
    new = [c for c in _alarm_codes(client) if c not in codes0]
    lines.append(f"書いたあとの値: {after}。増えたアラーム: {' / '.join(new) if new else 'なし'}")
    if str(after) != str(cur):
        return _fail(lines, f"値が変わっています（{cur}→{after}）。控えから元に戻してください", before=cur, after=after)
    if new:
        return _fail(lines, "アラームが増えました。確かめて、必要ならリセットしてください", new=new)
    return {"ok": True, "lines": lines + ["非常停止なしで、アプリから書けました"],
            "detail": {"no": no, "value": str(cur), "kind": key}}


# ------------------------------------------------------------------ 9 入れ替えの番号を、非常停止なしで同じ値で1つずつ
def try_numbers(client, settings, axis, numbers, say=lambda t: None, lines=None):
    """axis（機械の軸の名前）の numbers を1つずつ。通った番号だけが「非常停止なしで書く」で書けるようになる（no_estop.py）。"""
    lines = [] if lines is None else lines
    ident = client.call("identify")
    names = [str(n).upper() for n in ident.get("axis_names") or []]
    axis = str(axis or "").strip().upper()
    if axis not in names:
        return _fail(lines, f"軸「{axis}」が機械にありません（機械の軸: {'・'.join(names)}）。何も書いていません")
    label = f"A{names.index(axis) + 1}"
    items, skip = [], []
    for no in numbers:
        it = {"no": int(no), "label": label}
        if no_estop.group_of(dict(it, new="", old="")) != "normal":
            skip.append(f"N{int(no):05d}（同じ値の試しはしない番号）")
            continue
        try:
            cur, kind = focas_ops._read_value(client, it)
        except C.FocasError as e:
            if (getattr(e, "detail", None) or {}).get("rc") != 3:
                raise
            skip.append(f"N{int(no):05d}（この機械に無い番号）")
            continue
        items.append(dict(it, old=cur, new=cur, key=f"{kind}/{label_kind(label)}", problems=[]))
    if skip:
        lines.append("飛ばした番号: " + "、".join(skip))
    if not items:
        return _fail(lines, "試す番号がありません。何も書いていません")
    off = not focas_ops.detach_reasons(focas_ops.read_detach(client, need=[axis]))
    lines.append(f"{axis}軸: " + ("取り外しになっています" if off else "取り外しではありません（モーターに電気が入ったまま書きます）"))
    say("控えを取っています（取れなければ何も書きません）")
    try:
        res = focas_backup.take_backup(client, root_of(settings), settings, purpose="確かめ", host=settings.get("focas_host"),
                                       dumps=("param",))
        info = focas_backup.load_info(Path(res.folder))
    except Exception as e:
        return _fail(lines, f"控えが取れませんでした（{getattr(e, 'message', e)}）。何も書いていません")
    if not info or not info.get("complete"):
        return _fail(lines, "控えが完全ではありません。何も書いていません")
    family = ident.get("family") or ""
    r = no_estop.run_numbers(client, items, cnc_id=ident.get("cnc_id"), backup_info=info, settings=settings, family=family, say=say,
                             on_kind=lambda k: focas_ops.add_verified_kind(settings, family, k))
    detail = {"axis": axis, "detached": off, "done": r["done"], "numbers": [i["no"] for i in items]}
    lines += r["lines"]
    return {"ok": True, "lines": lines + [r["text"]], "detail": detail} if r["ok"] else _fail(lines, r["text"], **detail)


# ------------------------------------------------------------------ 5 G10 で同じ値を書く
def g10_same(client, settings, send, say=lambda t: None, sleep=time.sleep, clock=time.monotonic, lines=None):
    no, label = SAME_PARAM
    lines = [] if lines is None else lines             # 途中で止まっても、呼ぶ側（run_item）に行が残る
    ok, why = stopped_in_memory(client)
    if not ok:
        return _fail(lines, why + "。何も送っていません")
    cur, _kind = focas_ops._read_value(client, {"no": no, "label": label})
    codes0 = _alarm_codes(client)
    lines.append(f"N{no:04d} の今の値: {cur}。書込許可(SW0100): {'出ている' if 'SW0100' in codes0 else '出ていない'}")
    data = carto_nc.nc_bytes(g10_lines(TEST_NUMBER, [(no, None, cur)]))
    ok, msg = send(data, {TEST_NUMBER}, TEST_NUMBER)
    lines.append("送る: " + msg)
    if not ok:
        return _fail(lines, "G10 の試しプログラムを送れませんでした")
    ok, msg = run_program(client, TEST_NUMBER, say=say, sleep=sleep, clock=clock)
    lines.append("運転: " + msg)
    if not ok:
        snap, sl = snapshot(client)
        return _fail(lines + ["そのときの信号:"] + sl, "止まりました。機械の状態とアラームを見てください", signals=snap)
    after, _k = focas_ops._read_value(client, {"no": no, "label": label})
    new = [t for t in _alarm_texts(client) if t.split()[0] not in codes0]
    lines.append(f"書いたあとの値: {after}。増えたアラーム: {' / '.join(new) if new else 'なし'}")
    if str(after) != str(cur):
        return _fail(lines, f"値が変わっています（{cur}→{after}）。元に戻してください（書き直すか控えから）", before=cur, after=after)
    if new:
        return _fail(lines, "G10 の実行でアラームが出ました。番号と文言を記録してください（書込許可・書式・オプションのどれか）", new=new)
    return {"ok": True, "lines": lines + ["G10 で、メモリ運転のまま同じ値を書けました（値は変わらず・アラームなし）"],
            "detail": {"no": no, "value": str(cur), "sw0100_at_start": "SW0100" in codes0}}


# ------------------------------------------------------------------ 6 リセットで SW0100 が消えるか
def write_enabled(client, codes=None):
    """書込許可が入っているか。8900#0 を読む。読めない機械は、SW0100 が出ていれば入っているとみなす。
    表示（SW0100）は CAN+RESET で消せるので、出ていないだけで「許可なし」とは言えない（2026-12-23 23号機）。"""
    v = E.read_pwe(client)
    return v == 1 if v is not None else "SW0100" in (_alarm_codes(client) if codes is None else codes)


def reset_sw0100(client, settings, send, say=lambda t: None, sleep=time.sleep, clock=time.monotonic, lines=None):
    lines = [] if lines is None else lines             # 途中で止まっても、呼ぶ側（run_item）に行が残る
    codes = _alarm_codes(client)
    if not write_enabled(client, codes):
        return _fail(lines, "書込許可が 1 ではありません。1 にしてからやり直してください")
    if "SW0100" in codes:
        lines.append("SW0100 が出ています。リセットします（SW0100 を消す試しだけで送ります）")
        r = client.call("reset", {"approved": True})
        lines.append(f"リセット: {'止まりました' if r.get('reset_done') else '機械が止まった状態になっていません'}")
    else:
        lines.append("書込許可は 1 で、SW0100 の表示はもう消えています（CAN を押しながら RESET で消した形）。リセットは送らず、起動だけ確かめます")
    cleared = "SW0100" not in _alarm_codes(client)
    lines.append("リセットのあとの SW0100: " + ("消えました" if cleared else "まだ出ています（書込許可を 0 に戻してからでないと消えない機械。または 3116 の設定）"))
    ok, why = stopped_in_memory(client)
    if not ok:
        return _fail(lines, "リセットのあと、起動できる状態ではありません: " + why, cleared=cleared)
    data = carto_nc.nc_bytes(["%", f"O{NOP_NUMBER}(NOP)", "G04X5.", "M30", "%"])
    ok, msg = send(data, {NOP_NUMBER}, NOP_NUMBER)
    lines.append("5秒待つだけのプログラムを送る: " + msg)
    if not ok:
        return _fail(lines, "試しのプログラムを送れませんでした", cleared=cleared)
    ok, msg = run_program(client, NOP_NUMBER, say=say, sleep=sleep, clock=clock)
    lines.append("リセットのあとの起動: " + msg)
    detail = {"cleared": cleared, "started": ok}
    if not ok:                      # 12-21 の18号機で、リセットのあとの起動が効かなかった。原因を後で決められるよう、信号を残す
        snap, sl = snapshot(client)
        detail["signals"] = snap
        return _fail(lines + ["そのときの信号:"] + sl, "リセットのあとに起動できませんでした", **detail)
    if not cleared:
        snap, sl = snapshot(client)
        detail["signals"] = snap
        return _fail(lines + ["そのときの信号:"] + sl, "起動はできましたが、SW0100 はリセットだけでは消えませんでした", **detail)
    detail["by_reset"] = "SW0100" in codes                 # リセットだけで消えた機械か（前から消えていたなら、分からない）
    last = "リセットだけで SW0100 が消え、その後に起動できました" if detail["by_reset"] else "書込許可 1 のまま（SW0100 の表示なし）で、アプリから起動できました"
    return {"ok": True, "lines": lines + [last], "detail": detail}


# ------------------------------------------------------------------ 7 ボットで電源の入り切り
def safe_to_cut(client, saved_ok):
    """電源を切る前の確かめ。戻り (ok, 理由の文)。測定データを保存済みと、人が確かめたこと・機械が止まっていること。"""
    why = []
    if not saved_ok:
        why.append("測定データを保存済みと確かめていません（画面のチェックを入れてください）")
    try:
        v = _vals(client)
        if v.get("run") != 0 or v.get("motion") != 0:
            why.append("機械が運転中・動作中です")
    except Exception as e:
        why.append(f"機械の状態が読めません（{getattr(e, 'message', e)}）")
    return (not why), "・".join(why)


def bot_power(client, settings, power_fn, saved_ok, say=lambda t: None):
    """power_fn() -> (成功か, ログ, 人がすること)。電源を切る前に、保存済みと停止を確かめる。"""
    ok, why = safe_to_cut(client, saved_ok)
    if not ok:
        return _fail([], "電源は切りません: " + why)
    from . import switchbot
    roles = switchbot.power_roles(settings)
    miss = [switchbot.role_label(r) for r in dict.fromkeys(roles) if not switchbot.role_configured(settings, r)]
    if miss:
        return _fail([], "電源は切りません: ボットが登録されていません（" + "・".join(miss) + "）。設定の「ほかの用途のボット」に登録してください")
    pwe = E.read_pwe(client)                            # 入れ直しても書込許可が残るかを、前後で比べる
    client.close()                                      # 切る前に、こちらのつなぎを外す
    ok, log, todo = power_fn()
    lines = [f"電源を切る前の書込許可（8900#0）: {E.pwe_text(pwe)}"] + list(log) + ["人がすること: " + t for t in todo]
    return {"ok": bool(ok), "lines": lines + ["電源の入れ直しが通りました" if ok else "電源の入れ直しは通りませんでした（上のログ）"],
            "detail": {"todo": todo, "log": list(log), "pwe_before": pwe, "mode": (settings or {}).get("power_bot_mode", "two")}}


# ------------------------------------------------------------------ 窓から1つ動かす
def run_item(item, client, settings, ctx):
    """項目を1つ動かして、結果を号機ごとの記録に残す。戻り {"ok","lines","detail","rec"}。
    ctx: say / sleep / clock / saved_ok / power_fn / m00（②を呼ぶ関数 client->(ok,msg)） / send（省略なら実機へ送る）。"""
    say = ctx.get("say", lambda t: None)
    sleep, clock = ctx.get("sleep", time.sleep), ctx.get("clock", time.monotonic)
    ident = client.call("identify")
    cnc_id = str(ident.get("cnc_id") or "")
    if not cnc_id:
        return {"ok": False, "lines": ["機械ごとの番号（CNC ID）が読めません。結果を残せないので何もしません"], "detail": {}, "rec": {}}
    path = record_path(root_of(settings), cnc_id)
    rec = load(path)
    if not can_run(rec, item):
        return {"ok": False, "lines": ["先に「1 信号と状態を読む」を通してください（機械が読めて、号機が分かってから）"], "detail": {}, "rec": rec}
    send = ctx.get("send") or (lambda data, nums, number: send_program(client, settings, data, nums, number, say=say))
    if item not in ITEM_IDS:
        raise ValueError(item)
    got = []
    try:
        if item == "read":
            r = read_signals(client, say)
        elif item == "m00":
            ok, msg = ctx["m00"](client)
            r = {"ok": ok, "lines": [msg], "detail": {}}
        elif item == "mode":
            r = mode_switch(client, say, lines=got)
        elif item == "write_same":
            r = write_same(client, settings, say, lines=got)
        elif item == "g10_same":
            r = g10_same(client, settings, send, say, sleep, clock, lines=got)
        elif item == "reset_sw0100":
            r = reset_sw0100(client, settings, send, say, sleep, clock, lines=got)
        elif item == "split":
            r = split_trial(client, send, say, sleep, clock, lines=got)
        elif item == "numbers":
            r = try_numbers(client, settings, ctx.get("axis"), ctx.get("numbers") or no_estop.SWITCH_NUMBERS, say, lines=got)
        elif item == "bot_power":
            r = bot_power(client, settings, ctx["power_fn"], bool(ctx.get("saved_ok")), say)
    except Exception as e:                      # 途中で止まっても、そこまでの行と、そのときの信号を残して「だめ」と記録する
        snap, sl = snapshot(client)
        r = _fail(got + [f"途中で止まりました: {getattr(e, 'message', None) or e}", "そのときの信号:"] + sl,
                  "この項目は通っていません", stopped=str(getattr(e, "message", None) or e), signals=snap)
    rec = mark(path, cnc_id, item, r["ok"], note=r["detail"].get("stopped") or " / ".join(r["lines"][-1:]), detail=r.get("detail"))
    r["rec"] = rec
    return r
