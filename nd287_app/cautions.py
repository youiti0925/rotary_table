# -*- coding: utf-8 -*-
"""製品（モーター）が決まった直後に出す「間違うと壊れる」注意。Qt を使わない（画面は gui.py / easy_machine_in_ui.py が出す）。

2026-12-19 ゆうさん「バッテリーレスとか間違うと壊れる」「ブレーキ付きモーターも注意を出さないと壊れる」
「そういう注意は早い段階で出す。はじめてモードも普通の画面も」。
各注意は {"key","level","title","body","ask"}。level: "stop"＝壊すおそれ（赤・大きく）／"care"＝確かめる事（黄）。
ask は「まだ確かめられていない所」。推測を本文に書かない。
"""
import re

from . import seiban_flow

_BRAKE = re.compile(r"ブレーキ|ﾌﾞﾚｰｷ|brake|BRK", re.I)
# モーター図番 A06B-xxxx-Bnnn の B の次の数字が 3・4・5 ならブレーキ付き（B-65262 で確認。製品データ全件で696件。2026-12-19）
_BRAKE_NO = re.compile(r"A06B-\w{4}-B([345])\d\d", re.I)


def is_brake_motor_no(motor_no) -> bool:
    return bool(_BRAKE_NO.search(str(motor_no or "")))


def _is_hv(motor):
    return bool(re.search(r"HV", str(motor or ""), re.I))


def _is_d(motor):
    return seiban_flow.is_d_motor(motor)


def cautions_for(items) -> list:
    """items: 製品の候補（gui の {"kind","meta":{motor,motor_det,voltage,dd,model},"name"} か、かんたんの products
    {"kind","motor","motor_det","voltage","model","name"}）。同じ注意は1つにまとめ、どの軸かを書く。"""
    found = {}
    order = []

    def add(key, level, title, body, ask, kind):
        if key not in found:
            found[key] = {"key": key, "level": level, "title": title, "body": body, "ask": ask, "kinds": []}
            order.append(key)
        if kind and kind not in found[key]["kinds"]:
            found[key]["kinds"].append(kind)

    for it in items or []:
        m = it.get("meta") if isinstance(it.get("meta"), dict) else it
        kind = it.get("kind") or ""
        motor = str(m.get("motor") or "")
        det = str(m.get("motor_det") or "")
        name = str(it.get("name") or "") + " " + str(m.get("name") or "")
        if seiban_flow.is_battery_less(det):
            add("bl", "stop", "バッテリーレスのモーターです（検出器 " + det + "）",
                "バッテリーレス対応の号機（制御装置マスタの『バッテリーレス』が ○）にしか付けられません。"
                "対応していない号機に付けると壊れます。号機の一覧は、対応する号機だけに絞ります。"
                "一覧に出ない・○が足りない時は、号機を無理に選ばず、ゆうさんに確かめてください。",
                "何が壊れるか（モーターか、制御装置か）と、書くパラメータにバッテリーレス用の設定があるか", kind)
        if is_brake_motor_no(m.get("motor_no")) or _BRAKE.search(motor) or _BRAKE.search(name):
            add("brake", "stop", "ブレーキ付きのモーターです（図番 " + str(m.get("motor_no") or "—") + "）",
                "ブレーキ付きモーターは、ブレーキを外す・つなぐ手順を間違えると壊れます。"
                "測る前に、ブレーキの扱い（解除の信号・電源）を確かめてから進めてください。",
                "何を間違うと何が壊れるか／ブレーキを外す手順（図番での見分けは B-65262 で確認済み）", kind)
        if _is_hv(motor) or str(m.get("voltage") or "").upper().startswith("400"):
            add("hv", "care", "400V（HV）のモーターです",
                "電圧の合う制御装置（400V）か、読み替えの決まりで選んだ号機かを確かめてください。"
                "号機を選ぶと、機械から電圧を読んでマスタと比べます。違えば画面に出します。",
                "", kind)
        if _is_d(motor):
            add("d", "care", "-D のモーターです",
                "『-D駆動』が ○ の号機で、サーボソフトが決まった版以上（90J0 なら 28.0 以上など）の機械にだけ書けます。"
                "号機の一覧は、それで絞っています。古い版の機械には、アプリが書込を止めます。", "", kind)
        if seiban_flow.is_dd_motor(motor) or str(m.get("dd") or "") in ("1", "True", "true"):
            add("dd", "care", "DD（直接駆動）モーターです",
                "特注の『DD初期設定』の表を全部、機械に書きます（2000#1 は表のとおりのまま、1回で書きます。2段階にはしません）。"
                "書いたあとの電源の入れ直しは、人がします。号機は、表のCNCの名前・電圧・容量で絞ります。", "", kind)
    out = []
    for k in order:
        c = found[k]
        c["title"] = (f"{'・'.join(c['kinds'])}: " if c["kinds"] else "") + c["title"]
        out.append(c)
    out.sort(key=lambda c: 0 if c["level"] == "stop" else 1)
    return out


def text_of(cs, stop_only=False) -> str:
    """画面に出す文（赤い帯・確認ダイアログ共通）。"""
    lines = []
    for c in cs:
        if stop_only and c["level"] != "stop":
            continue
        lines.append(("⛔ " if c["level"] == "stop" else "⚠ ") + c["title"] + "\n　" + c["body"])
    return "\n\n".join(lines)
