# -*- coding: utf-8 -*-
"""非常停止を押さずにパラメータを書くときの決まりと、番号ごとの確かめの記録（Qt なし。2026-12-23）。

効率モード（設定 efficiency_mode。既定は切）の、通常画面の「機械へ直接書く」と、実験の窓の試しだけで使う。
はじめてモードと、切のときの動きは今までどおり（2026-12-23 ゆうさん「はじめてモードは変えなくていいかな」）。
書けるのは、**その号機（CNC ID）・その番号・その軸**で、非常停止なしで今と同じ値を書いて通った物だけ。
  NEVER … 2020 と、2000 の #1（DGPR）を 0 にする・変える書き込み。非常停止なしでは書かない（サーボの初期化）
  FIRST … 1815 と、#1 が変わらない 2000。同じ値の試しをしない（1815 は同じ値でも機械が原点のビットを落とすことがある）。
          ほかの番号が全部通っていて、人が書く画面で印を付けたとき（first_ok）だけ書ける
非常停止が押されていれば、この決まりは使わない（今までどおり書ける）。元に戻す（undo）はいつでもできる。
モーターに電気が入ったまま書いて安全、と書いた資料は見つかっていない。実機で確かめたのは 23号機の 0020 を同じ値で、だけ。
"""
import json
import re
import time
from pathlib import Path

from . import focas_backup

FOLDER = "非常停止なしの確かめ"
MODE = "proven_only"             # focas_ops の設定（ESTOP_MODES）には入れない。Rule を渡した書込だけで使う
MOTOR_NO, DGPR_NO, LOOP_NO = 2020, 2000, 1815
SWITCH_NUMBERS = (1821, 2018, 2023, 2024, 2084, 2085, 2209)      # フル⇔セミの入れ替えで書く番号（1815・2000 は試さない）
FIRST_TEXT = ("試していない番号です。モーターに電気が入ったまま、初めて書きます。"
              "1815 を書くと原点のビットが落ちて、原点の決め直しが要ることがあります。")


def _dgpr(value):
    s = str(value if value is not None else "").strip()
    return s[-2] if re.fullmatch(r"[01]{8}", s) else None


def group_of(it):
    """書く行 → "never" / "first" / "normal"。"""
    no = int(it["no"])
    if no == MOTOR_NO:
        return "never"
    if no == DGPR_NO:
        new, old = _dgpr(it.get("new")), _dgpr(it.get("old"))
        return "first" if new == "1" and old == "1" else "never"
    return "first" if no == LOOP_NO else "normal"


def key_of(it):
    return f"{int(it['no'])}/{it.get('label') or '-'}"


def name_of(it):
    return f"N{int(it['no']):05d} {it.get('label') or ''}".strip()


# ------------------------------------------------------------------ 号機ごとの記録
def path_of(settings, cnc_id):
    root = focas_backup.resolve_root({"focas_backup_dir": (settings or {}).get("focas_backup_dir", "")})
    return Path(root) / FOLDER / (re.sub(r'[\\/:*?"<>|\s]+', "_", str(cnc_id or "").strip()) + ".json")


def load(settings, cnc_id):
    """{番号/軸: {"passed","when",...}}。無い・壊れている・別の機械の物は空（何も通っていない扱い）。"""
    if not cnc_id:
        return {}
    try:
        d = json.loads(path_of(settings, cnc_id).read_text(encoding="utf-8"))
        if d.get("cnc_id") == cnc_id and isinstance(d.get("numbers"), dict):
            return d["numbers"]
    except Exception:
        pass
    return {}


def mark(settings, cnc_id, it, ok, **detail):
    """1つの番号の結果を残す。通らなければ、前に通っていても「通っていない」に戻す。"""
    rec = load(settings, cnc_id)
    rec[key_of(it)] = dict(detail, passed=bool(ok), when=time.strftime("%Y-%m-%d %H:%M:%S"))
    p = path_of(settings, cnc_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps({"cnc_id": cnc_id, "numbers": rec}, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)
    return rec


def passed(rec, it):
    return (rec or {}).get(key_of(it), {}).get("passed") is True


# ------------------------------------------------------------------ 書いてよいか
class Rule:
    """非常停止なしで書くときの決まり。purpose: write（書く）/ trial（同じ値の試し）/ undo（元に戻す）。
    mode: この書込で使う非常停止の扱い。既定は番号ごとの決まり（MODE）。focas_ops の設定より先に効く。"""

    def __init__(self, purpose, rec=None, first_ok=(), mode=MODE):
        self.purpose, self.rec, self.mode = purpose, dict(rec or {}), mode
        self.first_ok = {str(k) for k in first_ok or ()}

    def reasons(self, items):
        if self.purpose == "undo":
            return []
        if not items:
            return ["どの番号を書くのか分からないので、非常停止なしでは書きません"]
        never = [i for i in items if group_of(i) == "never"]
        first = [i for i in items if group_of(i) == "first"]
        out = []
        if never:
            out.append("非常停止なしでは書かない番号があります（" + "、".join(map(name_of, never))
                       + "）。モーター番号とサーボの初期化は、非常停止を押して書いてください")
        if self.purpose == "trial":
            if first:
                out.append("同じ値の試しをしない番号です（" + "、".join(map(name_of, first)) + "）")
            return out
        miss = [i for i in items if group_of(i) == "normal" and not passed(self.rec, i)]
        if miss:
            out.append("この号機で、非常停止なしの試し（同じ値）が通っていない番号があります（" + "、".join(map(name_of, miss))
                       + "）。先に試すか、非常停止を押して書いてください")
        if first and not any(v.get("passed") is True and k.endswith("/" + str(first[0].get("label") or "-"))
                             for k, v in self.rec.items()):
            out.append("この号機のこの軸で通った番号が1つも無いので、" + "、".join(map(name_of, first)) + " は非常停止なしでは書きません")
        ask = [i for i in first if key_of(i) not in self.first_ok]
        if ask:
            out.append("、".join(map(name_of, ask)) + " は" + FIRST_TEXT + "書く時は、画面のその番号に印を付けてください")
        return out


def enabled(settings):
    """効率モードが入っているか（既定は切）。"""
    return bool((settings or {}).get("efficiency_mode"))


def first_items(items):
    return [i for i in items or [] if group_of(i) == "first"]


def trial_items(items, rec):
    """これから試す行（NEVER・FIRST と、もう通った物は除く）。"""
    return [i for i in items or [] if group_of(i) == "normal" and not i.get("problems") and not passed(rec, i)]


# ------------------------------------------------------------------ 同じ値で1つずつ試す
def run_numbers(client, items, *, cnc_id, backup_info, settings, family, ignore_unit=None, ctx=None, log_path=None,
                on_kind=None, say=lambda t: None):
    """items を1つずつ、今と同じ値で書いて読み戻す（人が押したときだけ）。通った番号を号機ごとの記録に残す。
    1つでも通らなければ、値が変わっていれば元へ戻して、そこで止める。戻り {"ok","lines","done","protected","text"}。"""
    from . import focas_ops as O
    lines, done, own = [], 0, False
    aut = ((client.call("status") or {}).get("text") or {}).get("aut") or ""

    def out(ok, text, protected=False):
        return {"ok": ok, "lines": lines, "done": done, "protected": protected, "text": text}
    for it in items:
        say(f"{name_of(it)} を、今と同じ値で書いています")
        try:
            r = O.verify_kind(client, it, cnc_id=cnc_id, backup_info=backup_info, settings=settings, family=family, ctx=ctx,
                              log_path=log_path, pwe_by_alarm=False, ignore_unit=ignore_unit,
                              rule=Rule("trial"), started=own)
        except O.WriteRefused as e:
            return out(False, f"{name_of(it)} は書いていません: " + " ／ ".join(e.reasons))
        codes = [str(a.get("code") or "") for a in r.get("new_alarms") or []]
        mark(settings, cnc_id, it, r["ok"], value=str(r.get("value")), result=r.get("result"), alarms=codes, mode=aut)
        if r["ok"]:
            done += 1
            own = own or bool(codes)
            if on_kind:
                on_kind(r["key"])
            lines.append(f"{name_of(it)}: 通りました（値 {r['value']} のまま"
                         + (f"。{'・'.join(codes)} が出ました。電源の入れ直しが要ります" if codes else "") + "）")
            continue
        text = f"{name_of(it)} が通りませんでした: {r['note']}"
        lines.append(text)
        if r.get("touched") and r.get("changed"):
            back = "元の値に戻せていません。非常停止を押して、控えから戻してください"
            try:
                u = O.run_undo(client, O.verify_undo_result(r, cnc_id), cnc_id=cnc_id, backup_info=backup_info, settings=settings,
                               family=family, ctx=ctx, log_path=log_path, verified_extra=[r["key"]], rule=Rule("undo"))
                if u.state == "done":
                    back = f"元の値（{r['value']}）に戻して、読み戻しも合いました"
            except O.WriteRefused as e:
                back += "（" + " ／ ".join(e.reasons) + "）"
            lines.append(back)
            text += "。" + back
        elif r.get("result") == "unknown":
            text += "。書けたかどうか分かりません。つなぎ直して、値を控えと比べてください"
        return out(False, text + "。ここで止めました", protected=bool(r.get("protected")))
    return out(True, f"{done} 件とも、非常停止なしで今と同じ値を書けました")
