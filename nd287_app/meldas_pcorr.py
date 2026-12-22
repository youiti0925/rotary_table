# -*- coding: utf-8 -*-
"""測定結果から三菱（メルダス M800/M80 系）ピッチ誤差補正の設定値を作る。

FANUC（fanuc_pcorr.py）は「累積」＝各点に前の点との差を入れる。三菱は **単一**＝各点にその点の補正量をそのまま入れる
（2026-12-14 ゆうさん確定。三菱の #4000 Pinc=0 絶対量方式）。0°合わせ・符号・丸めは FANUC 用と同じ計算を使う。

出典（公式説明書で確かめた分）
  M800/M80/E80/C80 アラーム/パラメータ説明書 IB-1501279-H §16.17 機械誤差補正パラメータ（印刷頁 634〜635）:
    #4000 Pinc   0=絶対量方式 / 1=増分方式
    #4001 cmpax  補正する基準軸名 / #4002 drcax  補正軸名（ピッチ誤差補正では #4001 と同じ軸名）
    #4003 rdvno  基準位置に対応する補正データ番号（4101〜5124）
    #4004 mdvno  負側の一番端の補正データ番号（4101〜5124。双方向なら偶数）
    #4005 pdvno  正側の一番端の補正データ番号（4101〜5124）
    #4006 sc     補正量の倍率 0〜99（補正量の単位＝出力単位×倍率。1なら出力単位のまま）
    #4007 spcdv  基準軸の分割間隔（M800説明書 0.001〜9999.999。C70説明書は1〜9999999[μm]）
  補正データは #4101〜（補正データ番号）に入れる。
  C70 セットアップ説明書 付録1.15.4（回転軸を基準軸にした例・ManualsLib p.430）:
    回転軸では終点(360°)の補正量は常に0（絶対量方式）／増分方式では補正量の合計が常に0。

未確認（推測）: 回転軸の rdvno・mdvno の置き方（例では rdvno=4122, mdvno=4123, pdvno=4128 と並ぶ。ここでは 0°の点＝rdvno＝mdvno とした）／
  補正量の単位（出力単位＝回転軸は 0.001° のはず）／#4007 の単位（M800 は度、C70 は μm 相当の整数）／機種ごとの #4000 番台の差。
  → 画面にも「未確認」と出し、実機に入れる前に説明書と突き合わせる。
"""

from . import fanuc_pcorr

UNCONFIRMED = [
    "回転軸の rdvno・mdvno の置き方（0°の点を rdvno＝mdvno にしています）",
    "補正量の単位（出力単位×#4006。回転軸は 0.001° のはず）",
    "#4007 の単位（M800 は度の小数、C70 は整数）",
]

AXIS_NAMES = ["X", "Y", "Z", "A", "B", "C", "U", "V", "W"]


def build_pitch_params(rows, *, axis_name="C", interval_deg,
                       detect_unit_deg=fanuc_pcorr.DETECT_UNIT_DEG, scale=1,
                       rotary=True, per_rev_deg=360.0, sign=1, data_base=4101):
    """補正表 rows から三菱ピッチ誤差補正の設定値を作る（単一＝絶対量）。

    返り値 dict:
      config: [(番号, 名前, 値, 説明)]      … #4000〜#4007
      data:   [(補正データ番号, 角度, 補正量[出力単位×倍率])]
      notes:  [str]
    """
    base = fanuc_pcorr.build_pitch_params(
        rows, interval_deg=interval_deg, detect_unit_deg=detect_unit_deg,
        rotary=rotary, per_rev_deg=per_rev_deg, sign=sign, start_no=0)
    pts = base["points"]
    notes = list(base["notes"])
    if not pts:
        return {"config": [], "data": [], "notes": notes}
    if rotary:
        # FANUC 側は「基準+1…基準+n」。三菱は 0°の点から始め、終点(360°)は補正量0（C70説明書 付録1.15.4）
        seq = [(pts[-1][1] - per_rev_deg, 0)] + [(a, c) for (_n, a, c, _i) in pts]
        seq[-1] = (seq[-1][0], 0)
    else:
        seq = list(base["abs_points"])      # 単一は端の点も含めて測った全点に入れる
    sc = max(1, int(scale))
    seq = [(a, int(round(c / sc))) for (a, c) in seq]
    data = [(data_base + k, a, c) for k, (a, c) in enumerate(seq)]
    mdv, pdv = data[0][0], data[-1][0]
    ref_i = min(range(len(seq)), key=lambda i: abs(seq[i][0]))
    rdv = data[ref_i][0]
    if any(abs(c) > 32767 for _n, _a, c in data):
        notes.append("補正量が大きい点があります（機種の上限は未確認。倍率や間隔を見直してください）")
    config = [
        (4000, "Pinc", 0, "補正データの入れ方 0=絶対量（各点にその点の補正量をそのまま入れる）"),
        (4001, "cmpax", axis_name, "補正する基準軸名"),
        (4002, "drcax", axis_name, "補正軸名（#4001と同じ）"),
        (4003, "rdvno", rdv, "基準位置（0°）の補正データ番号"),
        (4004, "mdvno", mdv, "負側の一番端の補正データ番号"),
        (4005, "pdvno", pdv, "正側の一番端の補正データ番号"),
        (4006, "sc", sc, "補正量の倍率（1＝出力単位のまま）"),
        (4007, "spcdv", float(interval_deg), "基準軸の分割間隔[°]（単位は機種で違う・未確認）"),
    ]
    return {"config": config, "data": data, "notes": notes + ["未確認: " + s for s in UNCONFIRMED]}


def to_csv_text(params, *, header=None, newline="\r\n"):
    """設定値と補正データの CSV（人が見て三菱の画面・ツールへ入れる／取り込む形。取込形式は未確認）。"""
    lines = []
    for h in header or []:
        lines.append(",".join(str(x) for x in h))
    lines += ["", "パラメータ,名前,値,説明"]
    for (no, name, val, desc) in params.get("config", []):
        lines.append(f"#{no},{name},{val},{desc}")
    lines += ["", "補正データ番号,角度[°],補正量[出力単位×倍率]"]
    for (no, ang, val) in params.get("data", []):
        lines.append(f"#{no},{ang:g},{val}")
    return newline.join(lines) + newline
