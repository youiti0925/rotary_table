# -*- coding: utf-8 -*-
"""クランプ/アンクランプのMコードは、号機と軸ごとに違う（2026-12-25 ゆうさん「軸によって違うだろ」）。Qt なし。

M10・M11 は「4軸目の例」の値で、ほかの軸には黙って入れない。決め方（強い順）:
  ① 画面で人が入れた値（overrides）  ② 登録の条件（測定条件_種類別.xlsx の クランプM/アンクランプM）
  ③ その号機・軸で、前に送れた値（設定 clamp_mcodes_learned。送れたら自動で覚える）
  ④ 社内のMコード表（下の表）。【12-25 10:10 ゆうさん「フルクロだとサーボオフで セミクロだとサーボオン」】
     フルクロ=「締めてサーボオフ」(Y M41/M23)・セミクロ=「締めるだけ」(Y M22/M23)。測る種類が分からなければ空
  どれも無ければ空（不明）。空のままではクランプ付きのプログラムは送れない。
最初に控えのプログラム4153本から読んだ表（Y=M41/M23 だけ）は、フルクロの組だけで、セミクロの番号が抜けていた（12-25 原文で補った）。35号機・根拠の無い所は不明。"""

# 23号機Mコード機能一覧表.xls「Mコードリスト（現場用）」の「クランプ・アンクランプのMコード」（社内共有の原文。12-25）。
# 軸 -> (クランプだけ, アンクランプ, クランプしてサーボOFF)。
TABLE_23 = {"X": ("M20", "M21", "M40"), "Y": ("M22", "M23", "M41"), "Z": ("M24", "M25", "M42"),
            "A": ("M26", "M27", "M43"), "B": ("M16", "M17", "M44"), "C": ("M18", "M19", "M45")}
# 23号機以外: 控えのプログラムで「動く前の番号」が23号機の表のアンクランプと合った軸だけ、同じ番号を入れる（根拠なしは空）
OTHER_UNITS = {"Y": ("21", "29"), "A": ("21", "27")}
TABLE_NOTE = "社内のMコード表から"
BACKUP_NOTE = "23号機の表から。未確認"
MODE_NOTE = {"full": "フルクロ: 締めてサーボオフ", "semi": "セミクロ: 締めるだけ"}
FROM_BACKUP = TABLE_23                               # 古い名前（試験・他のコードが見ている）


def mode_of(kind="", semi=False):
    """測る種類 → "full"（フルクロ）/ "semi"（セミクロ・モーター／駆動装置）/ ""（分からない）。かんたん作成で「セミクロにする」なら semi。"""
    if semi:
        return "semi"
    k = str(kind or "").strip()
    if k.startswith("フル"):
        return "full"
    if k.startswith("セミ"):
        return "semi"
    return ""


def _norm_unit(unit):
    t = "".join(str(unit or "").split()).replace("号機", "")
    return t.lstrip("0") or ""


def from_table(unit, axis, mode=""):
    """(クランプ, アンクランプ, 出どころの1行)。フルクロはサーボOFFの番号、セミクロはクランプだけの番号。23号機は社内のMコード表、
    ほかの号機は控えのプログラムと合う軸だけ同じ番号を「23号機の表から。未確認」で入れる。35号機・根拠の無い所・種類が分からない時は ("", "", "")。"""
    ax = str(axis or "").strip().upper()[:1]
    row = TABLE_23.get(ax)
    u = _norm_unit(unit)
    if not row or not u or mode not in MODE_NOTE:
        return "", "", ""
    clamp = row[2] if mode == "full" else row[0]
    if u == "23":
        return clamp, row[1], TABLE_NOTE
    if u in OTHER_UNITS.get(ax, ()):
        return clamp, row[1], BACKUP_NOTE
    return "", "", ""


def from_backup(unit, axis, mode="semi"):
    c, u, _src = from_table(unit, axis, mode)
    return c, u


def key(unit, axis, mode=""):
    return f"{_norm_unit(unit)}|{str(axis or '').strip().upper()[:1]}|{mode}"


def learned(settings, unit, axis, mode=""):
    """前に送れた値。フルクロとセミクロは別々に覚える（片方の番号がもう片方に出ない）。"""
    if mode not in MODE_NOTE:
        return "", ""
    v = ((settings or {}).get("clamp_mcodes_learned") or {}).get(key(unit, axis, mode))
    return (str(v[0]), str(v[1])) if v and len(v) == 2 and v[0] and v[1] else ("", "")


def remember(settings, unit, axis, clamp, unclamp, mode=""):
    """送れた値を、その号機・軸・種類の値として覚える（呼ぶ側が設定を保存する）。号機・軸・種類が分からなければ覚えない。"""
    if not _norm_unit(unit) or not str(axis or "").strip() or not clamp or not unclamp or mode not in MODE_NOTE:
        return False
    d = dict(settings.get("clamp_mcodes_learned") or {})
    d[key(unit, axis, mode)] = [clamp, unclamp]
    settings["clamp_mcodes_learned"] = d
    return True


def resolve(unit, axis, *, overrides=None, registry=None, settings=None, mode=""):
    """(クランプ, アンクランプ, 出どころの1行)。決まらない方は ""。出どころは決まった時だけ。
    画面・登録で入れた番号はそのまま使う。表と「前に送れた値」は種類（mode）が分からなければ使わない（フルとセミで番号が違うため）。"""
    out, src = {}, {}
    for name, label, d in (("override", "画面で入れた値", overrides), ("registry", "登録の条件の値", registry)):
        for k, which in (("fanuc_clamp_mcode", "c"), ("fanuc_unclamp_mcode", "u")):
            v = str((d or {}).get(k) or "").strip()
            if v and which not in out:
                out[which], src[which] = v, label
    lc, lu = learned(settings, unit, axis, mode)
    bc, bu, bsrc = from_table(unit, axis, mode)
    for which, lv, bv in (("c", lc, bc), ("u", lu, bu)):
        if which in out:
            continue
        if lv:
            out[which], src[which] = lv, "この号機・軸で前に送れた値"
        elif bv:
            out[which], src[which] = bv, bsrc
    c, u = out.get("c", ""), out.get("u", "")
    labels = sorted(set(src.values()))
    return c, u, (("／".join(labels) + ("　" + MODE_NOTE[mode] if mode in MODE_NOTE else "")) if c and u else "")


def missing_text(axis, unit="", mode=""):
    ax = str(axis or "").strip().upper()[:1] or "この"
    if mode not in MODE_NOTE:
        return ("測る種類（フルクロか、セミクロのモーター・駆動装置か）が決まっていないので、クランプのM番号を決められません"
                "（フルとセミで番号が違います）。種類を選ぶと送れます")
    return f"{ax}軸のクランプ/アンクランプのM番号が未登録です（M10・M11 は4軸目の例の値なので、入れていません）。番号を入れると送れます"
