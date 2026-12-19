# -*- coding: utf-8 -*-
"""製品（モーター）が決まった直後から書く前まで出す「間違うと壊れる」注意。Qt を使わない。
設計: /mnt/project-files/設計/壊れるモーターの注意_設計_20261219.md（2026-12-19 ゆうさん「バッテリーレスとか間違うと壊れる」
「ブレーキ付きも」「早い段階で。はじめてモードも普通のも」）。

各注意 {"key","level","title","body","ask","kinds","basis"}。level: "stop"＝壊すおそれ（赤）／"care"＝確かめる事（黄）。
画面の文には確かめた事だけを書く。何が壊れるかが確かめられていない所は、言い切らない（ask に残す）。
"""
import re

from . import seiban_flow

_BRAKE_WORD = re.compile(r"ブレーキ|ﾌﾞﾚｰｷ|brake|BRK", re.I)
# モーター図番 A06B-xxxx-B△○▽（FANUC B-65262 の図番の節）。△: 0テーパ・1ストレート・2キー付き＝ブレーキ無し／3・4・5＝24Vブレーキ付き
_NO = re.compile(r"A06B-(\w{4})-B(\d)(\d)(\d)", re.I)
# 図番の決まりを当てはめてよい世代（機種コードの頭2桁）。02=αi、20〜22=αi-B・βi-B、00=βi、30〜32=αi-D。
# 04=DD(DiS)・01/03=古いα は決まりが別なので当てはめない
_GEN_OK = ("02", "20", "21", "22", "00", "30", "31", "32")


# マスタ/モーター注意.csv（ゆうさんが直せる文）。列: 名前,題,文。空の欄はアプリの文のまま。名前: bl brake brake? dd hv d
OVERRIDES = {}


def load_overrides(path) -> dict:
    """文の直しを読む（読めなければ空）。起動時に1回呼ぶ。"""
    import csv
    out = {}
    try:
        for enc in ("utf-8-sig", "cp932"):
            try:
                with open(path, newline="", encoding=enc) as f:
                    for r in csv.DictReader(f):
                        k = (r.get("名前") or "").strip()
                        if k and not k.startswith("#"):
                            out[k] = {"title": (r.get("題") or "").strip(), "body": (r.get("文") or "").strip()}
                break
            except UnicodeDecodeError:
                continue
    except OSError:
        pass
    OVERRIDES.clear()
    OVERRIDES.update(out)
    return out


def brake_state(motor_no, motor="") -> tuple:
    """(状態, 根拠)。状態: "yes"（ブレーキ付き）/"no"（ブレーキ無し）/"unknown"（図番から読み取れない）。"""
    s = str(motor_no or "").strip()
    m = _NO.search(s)
    if m and m.group(1)[:2] in _GEN_OK and not seiban_flow.is_dd_motor(motor):
        d = int(m.group(2))
        if d in (3, 4, 5):
            return "yes", f"図番 {m.group(0)} の B の次が {d}（3・4・5＝24Vブレーキ付き）"
        return "no", f"図番 {m.group(0)} の B の次が {d}（0・1・2＝ブレーキ無し）"
    if _BRAKE_WORD.search(str(motor)):
        return "yes", "型式に『ブレーキ』の字"
    return "unknown", ("図番が空です" if not s else f"図番 {s} は、ブレーキの有無の決まりが当てはまらない形です")


def is_brake_motor_no(motor_no) -> bool:
    return brake_state(motor_no)[0] == "yes"


def battery_less_state(motor_no, motor_det) -> tuple:
    """(バッテリーレスか, 根拠, 食い違い文)。検出器の欄（数字の直後に BL）か、図番の最後の数字
    （αi-B=22xx で 8／αi-D=30xx・31xx で 1。製品データ全件で突き合わせ済み）。どちらかが言えば バッテリーレス。"""
    by_det = seiban_flow.is_battery_less(motor_det)
    by_no = False
    m = _NO.search(str(motor_no or ""))
    if m:
        gen, last = m.group(1)[:2], int(m.group(4))
        by_no = (gen == "22" and last == 8) or (gen in ("30", "31") and last == 1)
    if by_det or by_no:
        why = f"検出器 {motor_det}" if by_det else f"図番 {m.group(0)}（最後の数字 {m.group(4)}）"
        diff = ""
        if by_det != by_no and m and m.group(1)[:2] in ("22", "30", "31"):
            diff = "検出器の欄と図番の最後の数字で、バッテリーレスかどうかが食い違っています。バッテリーレスとして扱います。モーターの銘板を確かめてください。"
        return True, why, diff
    return False, "", ""


def cautions_for(items, usage="product") -> list:
    """items: 製品の候補（gui の {"kind","meta":{...},"name"} か、かんたんの products）。
    usage: "product"＝製品のモーターで回す／"temp"＝社内の仮モーターで回す（製品のモーターは付かない→灰色の1行）／"drive"＝駆動装置で測る。"""
    found, order = {}, []

    def add(key, level, title, body, ask, kind, basis=""):
        if key not in found:
            found[key] = {"key": key, "level": level, "title": title, "body": body, "ask": ask, "kinds": [], "basis": basis}
            order.append(key)
        if kind and kind not in found[key]["kinds"]:
            found[key]["kinds"].append(kind)

    for it in items or []:
        m = it.get("meta") if isinstance(it.get("meta"), dict) else it
        kind = it.get("kind") or ""
        motor = str(m.get("motor") or "")
        no = str(m.get("motor_no") or "")
        det = str(m.get("motor_det") or "")
        bl, bl_why, bl_diff = battery_less_state(no, det)
        bs, bs_why = brake_state(no, motor)
        if usage == "temp":
            if bl or bs == "yes":
                add("temp_note", "info", "製品のモーターは" + ("・".join(x for x, f in (("ブレーキ付き", bs == "yes"), ("バッテリーレス", bl)) if f)) + "です",
                    "今回は社内の仮モーターで回すので、関係しません（仮モーター自身がそうなら、仮モーターの図番で判定します）。", "", kind)
            continue
        drive = usage == "drive"
        if bl:
            add("bl", "stop", f"バッテリーレスのモーターです（{bl_why}）",
                ("駆動装置のモーターです。社内の号機にはつなぎません。" if drive else
                 "バッテリーレス対応の号機（制御装置マスタの『バッテリーレス』が ○）にしか付けられません。"
                 "対応していない号機につなぐと、モーターが壊れます。号機の一覧は、対応する号機だけに絞ります。")
                + (("\n" + bl_diff) if bl_diff else ""),
                "", kind, bl_why)
        if bs == "yes":
            add("brake", "stop", f"ブレーキ付きのモーターです（{bs_why}）",
                "ブレーキは、解除用の線を制御装置につなぎ合わせないと外れません。つながないまま回すと、壊れます。"
                "解除用の線がつながっているかを確かめてから、回してください。"
                "古い制御装置では、ブレーキを外せません（制御装置マスタの『ブレーキ解除』が ○ の号機が対応です。○ が空の号機は、まだ分かっていません）。"
                "内蔵ブレーキは保持用です。止めるために使わないでください（FANUC の説明書の注意）。",
                "ブレーキ解除に対応した号機の一覧（マスタの『ブレーキ解除』列に ○ を入れる）", kind, bs_why)
        elif bs == "unknown" and not drive:
            add("brake?", "care", "ブレーキの有無を読み取れません",
                bs_why + "。モーターの銘板（A06B-xxxx-B の B の次の数字が 3・4・5 ならブレーキ付き）を見てください。", "", kind, bs_why)
        if seiban_flow.is_dd_motor(motor) or str(m.get("dd") or "") in ("1", "True", "true"):
            add("dd", "care", "DD（直接駆動）モーターです",
                "特注の『DD初期設定』の表を全部、機械に書きます（2000#1 は表のとおりのまま、1回で書きます。2段階にはしません）。"
                "書いたあとの電源の入れ直しは、人がします。号機は、表のCNCの名前・電圧・容量で絞ります。", "", kind)
        if seiban_flow.is_dd_motor(motor) and re.search(r"DIS[^\n]*?-\s*B\b", motor, re.I):
            add("disb", "care", "DiS-B のモーターです（DiS とは別物）",
                "DiS-B は、制御装置の『-Bなめらか補正』が関わります（ゆうさんの話）。制御装置マスタの『-Bなめらか補正』が ○ の号機（今は 31・82・84）が目安です。"
                "ただし、どの号機で回せるかを書いた資料はまだ見つかっていません。号機の絞り込みには使っていません。選んだ号機が ○ か、確かめてください。"
                "特注表では、DiS-B のモーター番号（2020）は 417・418・635、DiS は 423〜563 です（表を数えた結果）。", "", kind)
        if re.search(r"HV", motor, re.I) or str(m.get("voltage") or "").upper().startswith("400"):
            add("hv", "care", "400V（HV）のモーターです",
                "400V の号機（または、読み替えの決まりで選んだ 200V の号機）かを確かめてください。"
                "号機を選ぶと、機械から電圧を読んでマスタと比べます。違えば画面に出します。", "", kind)
        if seiban_flow.is_d_motor(motor):
            add("d", "care", "-D のモーターです",
                "『-D駆動』が ○ の号機で、サーボソフトが決まった版以上（90J0 なら 28.0 以上など）の機械にだけ書けます。"
                "号機の一覧は、それで絞っています。古い版の機械には、アプリが書込を止めます。", "", kind)
    out = []
    for k in order:
        c = found[k]
        ov = OVERRIDES.get(k) or {}
        if ov.get("body"):
            c["body"] = ov["body"]
        c["title"] = ov["title"] if ov.get("title") else c["title"]
        c["title"] = (f"{'・'.join(c['kinds'])}: " if c["kinds"] else "") + c["title"]
        out.append(c)
    out.sort(key=lambda c: {"stop": 0, "care": 1}.get(c["level"], 2))
    return out


NO_DATA_TEXT = ("モーターが分からないので、ブレーキ付き・バッテリーレスの注意を出せません。"
                "モーターの銘板（A06B-xxxx-B の B の次の数字が 3・4・5 ならブレーキ付き）と、検出器の名前（…BL ならバッテリーレス）を見てください。")


def has_stop(cs) -> bool:
    return any(c["level"] == "stop" for c in cs)


def text_of(cs, stop_only=False, short=False) -> str:
    """画面に出す文。short は題だけ（号機の一覧の上など）。"""
    lines = []
    for c in cs:
        if stop_only and c["level"] != "stop":
            continue
        mark = {"stop": "⛔ ", "care": "⚠ "}.get(c["level"], "")
        lines.append(mark + c["title"] + ("" if short else "\n　" + c["body"]))
    return ("\n" if short else "\n\n").join(lines)
