# -*- coding: utf-8 -*-
"""クランプ/アンクランプのMコードは、号機と軸ごとに違う（2026-12-25 ゆうさん「軸によって違うだろ」）。Qt なし。

M10・M11 は「4軸目の例」の値で、ほかの軸には黙って入れない。決め方（強い順）:
  ① 画面で人が入れた値（overrides）  ② 登録の条件（測定条件_種類別.xlsx の クランプM/アンクランプM）
  ③ その号機・軸で、前に送れた値（設定 clamp_mcodes_learned。送れたら自動で覚える）
  ④ 控えのプログラムから読んだ値（下の表。コメントもラダーも無いので「動く前の番号=アンクランプ、動いた後の番号=クランプ」と読んだもの。未確認）
  どれも無ければ空（不明）。空のままではクランプ付きのプログラムは送れない。
最初に控えのプログラム4153本から読んだ表は、クランプ側に「クランプ後サーボOFF」の番号を入れていた（誤り。12-25 原文で訂正）。35号機・根拠の無い所は不明。"""

# 23号機Mコード機能一覧表.xls「Mコードリスト（現場用）」の「クランプ・アンクランプのMコード」（社内共有の原文。12-25）。
# 軸 -> (クランプ, アンクランプ, クランプ後サーボOFF)。サーボOFFの番号を使うかはゆうさんに確認中（今は使わない）。
TABLE_23 = {"X": ("M20", "M21", "M40"), "Y": ("M22", "M23", "M41"), "Z": ("M24", "M25", "M42"),
            "A": ("M26", "M27", "M43"), "B": ("M16", "M17", "M44"), "C": ("M18", "M19", "M45")}
# 23号機以外: 控えのプログラムで「動く前の番号」が23号機の表のアンクランプと合った軸だけ、同じ番号を入れる（根拠なしは空）
OTHER_UNITS = {"Y": ("21", "29"), "A": ("21", "27")}
TABLE_NOTE = "社内のMコード表から"
BACKUP_NOTE = "23号機の表から。未確認"
FROM_BACKUP = TABLE_23                               # 古い名前（試験・他のコードが見ている）


def _norm_unit(unit):
    t = "".join(str(unit or "").split()).replace("号機", "")
    return t.lstrip("0") or ""


def from_table(unit, axis):
    """(クランプ, アンクランプ, 出どころの一行)。23号機は社内のMコード表。ほかの号機は、控えのプログラムと合う軸だけ同じ番号を
    「23号機の表から。未確認」として入れる。35号機と根拠の無い所は ("", "", "")。"""
    ax = str(axis or "").strip().upper()[:1]
    row = TABLE_23.get(ax)
    u = _norm_unit(unit)
    if not row or not u:
        return "", "", ""
    if u == "23":
        return row[0], row[1], TABLE_NOTE
    if u in OTHER_UNITS.get(ax, ()):
        return row[0], row[1], BACKUP_NOTE
    return "", "", ""


def from_backup(unit, axis):
    c, u, _src = from_table(unit, axis)
    return c, u


def key(unit, axis):
    return f"{_norm_unit(unit)}|{str(axis or '').strip().upper()[:1]}"


def learned(settings, unit, axis):
    v = ((settings or {}).get("clamp_mcodes_learned") or {}).get(key(unit, axis))
    return (str(v[0]), str(v[1])) if v and len(v) == 2 and v[0] and v[1] else ("", "")


def remember(settings, unit, axis, clamp, unclamp):
    """送れた値を、その号機・軸の値として覚える（呼ぶ側が設定を保存する）。号機か軸が分からなければ覚えない。"""
    if not _norm_unit(unit) or not str(axis or "").strip() or not clamp or not unclamp:
        return False
    d = dict(settings.get("clamp_mcodes_learned") or {})
    d[key(unit, axis)] = [clamp, unclamp]
    settings["clamp_mcodes_learned"] = d
    return True


def resolve(unit, axis, *, overrides=None, registry=None, settings=None):
    """(クランプ, アンクランプ, 出どころの1行)。決まらない方は ""。出どころは決まった時だけ。"""
    out, src = {}, {}
    for name, label, d in (("override", "画面で入れた値", overrides), ("registry", "登録の条件の値", registry)):
        for k, which in (("fanuc_clamp_mcode", "c"), ("fanuc_unclamp_mcode", "u")):
            v = str((d or {}).get(k) or "").strip()
            if v and which not in out:
                out[which], src[which] = v, label
    lc, lu = learned(settings, unit, axis)
    bc, bu, bsrc = from_table(unit, axis)
    for which, lv, bv in (("c", lc, bc), ("u", lu, bu)):
        if which in out:
            continue
        if lv:
            out[which], src[which] = lv, "この号機・軸で前に送れた値"
        elif bv:
            out[which], src[which] = bv, bsrc
    c, u = out.get("c", ""), out.get("u", "")
    labels = sorted(set(src.values()))
    return c, u, ("／".join(labels) if c and u else "")


def missing_text(axis, unit=""):
    ax = str(axis or "").strip().upper()[:1] or "この"
    return f"{ax}軸のクランプ/アンクランプのM番号が未登録です（M10・M11 は4軸目の例の値なので、入れていません）。番号を入れると送れます"
