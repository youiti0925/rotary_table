# -*- coding: utf-8 -*-
"""成績表の上に出す「どう測ったか」の1行（2026-12-18 利用者「セミクロとかフルクロとかモーターとかわからんね」）。

出どころは保存した測定の種類・機番の末尾（社内の表 serial_suffix）・コメントの「フルクロ／セミクロ」だけ。
どれからも分からなければ「不明」、食い違えば「不明（記録が食い違い）」。推測しない。
"""
import re

UNKNOWN = "不明"
CONFLICT = "不明（記録が食い違い）"
_KINDS = {"セミ・モーター": ("セミクロ", "モーター"), "セミ・駆動装置": ("セミクロ", "駆動装置"),
          "フル・スケール付き": ("フルクロ", None)}
# 機番（数字）＋末尾。後ろの日付と NG の -X1 は見ない
_MACHINE = re.compile(r"^\d+(?P<motor>[KI])?G?(?P<kinds>(?:TT|RR|DTY|DRY|TY|RY|[TRMFSUEC234])*)"
                      r"(?:_\d{8})?(?:-X\d+)?$")


# 機番の数字のすぐ後ろの英字で始まるかたまり（区切りは - _ 空白）。表に無い記号でも、付いていれば末尾
_ATTACHED = re.compile(r"^\d+([A-Z][A-Z0-9]*)(?=$|[-_ ])")


def attached_suffix(machine):
    """機番にもう付いている末尾（"266492CTY_20261218" → "CTY"）。無ければ ""。"""
    m = _ATTACHED.match((machine or "").strip().upper())
    return m.group(1) if m else ""


def known_suffix(machine):
    """付いている末尾が社内の表の形なら、その末尾。違えば ""（測り方は決めない）。"""
    return attached_suffix(machine) if _MACHINE.match((machine or "").strip().upper()) else ""


def name_from_file(machine, stem):
    """保存したCSVの機番の欄は末尾なしで、末尾はファイル名にある（"266492" と "266492TY_傾斜"）。
    ファイル名が「機番＋表の末尾」なら、その名前を返す。違えば機番のまま。"""
    machine = (machine or "").strip()
    name = re.sub(r"(_傾斜)?(_再現)?$", "", stem or "")
    if (machine and name.upper().startswith(machine.upper()) and name != machine
            and not attached_suffix(machine) and known_suffix(name)
            and name.upper()[len(machine):][:1].isalpha()):
        return name
    return machine


def _one(values):
    found = set(v for v in values if v)
    if not found:
        return UNKNOWN
    return found.pop() if len(found) == 1 else CONFLICT


def shown_machine(text):
    """紙や画面に出す機番。同じ名前を避けるための日付（_20261218）はファイル名だけの物なので外す。
    保存の名前と、保存ファイルの中の機番は変えない（開き直して保存しても、同じ名前になるように）。"""
    return re.sub(r"_\d{8}(?=(?:-X\d+)?$)", "", str(text or "").strip())


def loop_and_motor(kind, machine, comment):
    """(フルクロ/セミクロ, モーター/正規モーター/仮モーター/駆動装置)。"""
    k_loop, k_motor = _KINDS.get(kind or "", (None, None))
    m = _MACHINE.match((machine or "").strip().upper())
    s_loop = s_motor = None
    if m:
        letter, kinds = m.group("motor") or "", m.group("kinds")
        if letter or kinds or "G" in m.group(0):      # 末尾がある: C ならフルクロ、無ければセミクロ（社内の表）
            s_loop = "フルクロ" if "C" in kinds else "セミクロ"
            s_motor = {"K": "駆動装置", "I": "仮モーター"}.get(letter, "正規モーター")
    words = [w for w in ("フルクロ", "セミクロ") if w in (comment or "")]
    loop = _one([k_loop, s_loop, words[0] if len(words) == 1 else None])
    if k_motor == "モーター" and s_motor in ("正規モーター", "仮モーター"):
        k_motor = None                         # 末尾のほうが詳しい
    return loop, _one([k_motor, s_motor])


def banner(axis, kind, machine, comment, has_wheel, has_worm, has_repeat):
    loop, motor = loop_and_motor(kind, machine, comment)
    parts = " ・ ".join(f"{name}{'あり' if on else 'なし'}" for name, on in
                        (("ホイール", has_wheel), ("ウォーム", has_worm), ("再現", has_repeat)))
    if motor in (UNKNOWN, CONFLICT):
        motor = f"モーター：{motor}"
    return f"【{axis}】　{loop}　／　{motor}　／　{parts}"
