# -*- coding: utf-8 -*-
"""測定結果から FANUC ピッチエラー補正『パラメータ』を作る（閉ループの片側）。

測定→補正表（pcorr.compensation_table）→ここで FANUC 実機が必要とする形へ変換する:
  - 設定パラメータ  No.3620 基準点番号 / 3621 負側端点番号 / 3622 正側端点番号 /
                    3623 補正倍率 / 3624 補正点間隔 / 3625 回転軸1回転あたり移動量
  - 補正点データ    各点の“増分”＝直前の点との差（検出単位）。実機はこれを基準点
                    から積み上げる（累積。2026-12-14 利用者の確認。FANUC は累積・三菱(メルダス)は各点に
                    その点の補正量をそのまま入れる「単一」。三菱用を作るときは単一で作る）。

補正の考え方:
  測定位置 = 指令 + 誤差(θ) なので、これを打ち消す絶対補正 A(θ) = −誤差(θ)。
  基準点(0°)の補正は 0 に正規化する（ピッチ誤差補正は基準位置からの相対量）。
  実機に設定する値は増分  incr[n] = A[n] − A[n-1]  （検出単位）。
  回転軸(rotation type)は1回転で誤差が閉じるはずなので、丸め残差を配分して
  増分の総和を 0 にする（各回転で基準がずれないように）。

※ 番号体系・データ格納先・符号の向きは制御機種で細部が異なる。ここは FANUC
  30i/31i 系の標準的な体系を既定にしている。実機の補正設定済みサンプル .prm を
  もらい次第、番号・符号・格納先を合わせる（すべて引数で変更可能）。
"""

DETECT_UNIT_DEG = 0.001   # 検出単位（回転軸の最小指令単位）。既定 1/1000°


def _abs_comp_units(rows, detect_unit_deg, sign):
    """補正表の行 → 各点の絶対補正量[検出単位・整数]（CW の偏差を打ち消す）。

    rows は pcorr.compensation_table() の出力（no/angle/cw/ccw/…）。cw は秒["]。
    0°（いちばん近い点）の値を引いてから1回だけ丸める（補正表の units と同じ値になる）。
    """
    out = []
    base = min(rows, key=lambda r: abs(float(r["angle"])))["cw"] if rows else 0.0
    for r in rows:
        # A(θ) = −誤差 を検出単位の整数へ。sign は実機の符号違いを吸収する保険。
        # old_det: 機械に補正が入ったまま測った結果のとき、その補正（検出単位）。全体の値＝測った分＋今の補正（pcorr.compensation_table(old=)）
        units = int(round(sign * (-((r["cw"] - base) / 3600.0)) / detect_unit_deg + float(r.get("old_det", 0.0)) * 0.001 / detect_unit_deg))
        out.append((float(r["angle"]), units))
    return out


def build_pitch_params(rows, *, axis=4, interval_deg,
                       detect_unit_deg=DETECT_UNIT_DEG, magnification=1,
                       rotary=True, per_rev_deg=360.0, sign=1,
                       cfg_ref=3620, cfg_neg=3621, cfg_pos=3622,
                       cfg_mag=3623, cfg_interval=3624, cfg_perrev=3625,
                       start_no, prm_data_offset=10000):
    """補正表 rows から FANUC ピッチエラー補正パラメータ一式を作る。

    返り値 dict:
      config: [(番号, 軸, 値, 説明)]              … No.3620〜3625
      data:   [(番号, 増分値, 角度)]               … 補正点データ（検出単位）
      points: [(点番号, 角度, 絶対補正[検出単位], 増分[検出単位])]
      notes:  [str]
    start_no（必須）: この軸の補正点の先頭番号＝No.3621（負側端）。0〜1535（0i-F/30i/31i。FOCAS cnc_rdpitchinfo）。
      **決め打ちしない**。機械から他の軸の使用範囲を読んで choose_start_no で空きを選ぶ（補正の表は軸どうしで共有）。
    prm_data_offset: .PRM ファイルに書き出すときだけ、補正点の行番号に足す数（点番号 + 10000。
      **未確認の推測**。機械へ FOCAS で直接書くときは使わず、点番号そのものを使う）。
    """
    notes = []
    # 回転軸: 補正点の数 × 補正点間隔 ＝ 1回転あたり移動量（No.3625）でなければならない（FANUC 公式
    # 接続説明書 B-64113EN-1 §1.3.1「No.3625: 補正点間隔 × 補正点数 ＝ 1回転の移動量」）。
    # 測定は 0°〜360° の両端を測るので、360°の点は0°と同じ位置＝1回転ぶん余計に数えない（落とす）。
    if rotary and len(rows) >= 2 and abs(
            float(rows[-1]["angle"]) - float(rows[0]["angle"]) - per_rev_deg) < 1e-6:
        rows = list(rows)[:-1]
        notes.append(f"{rows[0]['angle']:g}°と{per_rev_deg + float(rows[0]['angle']):g}°は同じ位置なので、"
                     "後ろの点は補正点に数えていません（補正点数×間隔＝1回転にするため）")
    pts = _abs_comp_units(rows, detect_unit_deg, sign)
    if len(pts) < 2:
        return {"config": [], "data": [], "points": [], "notes": ["補正点が足りません（分割データが必要）"]}

    if rotary:   # 回転軸は基準点（0°に最も近い点）を先頭にして1周ぶん並べる（No.3620＝No.3621）
        r0 = min(range(len(pts)), key=lambda i: abs(pts[i][0]))
        pts = pts[r0:] + pts[:r0]
    # 基準点(最も0°に近い点)の補正を 0 に正規化 ＝ 全点からその値を引く
    ref_i = min(range(len(pts)), key=lambda i: abs(pts[i][0]))
    ref_units = pts[ref_i][1]
    cum = [u - ref_units for (_a, u) in pts]        # 絶対補正（基準=0）
    angles = [a for (a, _u) in pts]

    # 増分 incr[k] = cum[k] − cum[k-1]。先頭は基準からの差（cum[0]−0=cum[0]）
    incr = [cum[0]] + [cum[k] - cum[k - 1] for k in range(1, len(cum))]

    abs_points = list(zip(angles, cum))     # 測った全点の絶対補正（三菱の単一・表の参考欄用）
    n = len(pts)
    if rotary and abs(n * interval_deg - per_rev_deg) > 1e-6:
        notes.append(f"補正点数 {n} × 間隔 {interval_deg:g}° ＝ {n * interval_deg:g}° が、1回転あたり移動量"
                     f" {per_rev_deg:g}° と合いません（実機では補正が効かないことがあります）")
    neg_no = start_no
    if rotary:
        ref_no, pos_no = start_no, start_no + n
    else:
        # 直線軸（公式 接続説明書 §1.3.1 の例: 間隔50・動く範囲 -400〜+800・基準=40 → 負側端 40−400/50+1＝33、正側端 40+800/50＝56）。
        # 番号 基準+k には「k−1番目の位置→k番目の位置」の差が入る。0°の点の差（手前→0°）は基準の番号そのもの。
        # 負側の一番端の位置は積み上げの行き止まりなので番号を持たない。
        ref_no = start_no + max(ref_i - 1, 0)
        pos_no = ref_no + (n - 1 - ref_i)

    config = [
        (cfg_ref, axis, ref_no, "基準位置の補正点番号"),
        (cfg_neg, axis, neg_no, "負側端の補正点番号"),
        (cfg_pos, axis, pos_no, "正側端の補正点番号"),
        (cfg_mag, axis, magnification, "補正倍率"),
        (cfg_interval, axis, int(round(interval_deg / detect_unit_deg)),
         f"補正点間隔（{interval_deg:g}°）"),
    ]
    if rotary:
        config.append(
            (cfg_perrev, axis, int(round(per_rev_deg / detect_unit_deg)),
             f"1回転あたり移動量（{per_rev_deg:g}°）"))

    # データ点: 番号は neg_no+1 .. pos_no（1回転ぶん）。各点に増分を割り当てる
    data = []
    points = []
    if rotary:
        # FANUC 公式（B-64113EN-1 §1.3.1 回転軸の例）: 番号 60=基準(0°)、61〜67=45°〜315°、68=360°（60と同じ位置）。
        # 番号 基準+k が k 番目の間隔の終わりの位置。最後（基準+n）は1周して基準へ戻る点なので、補正は基準と同じ（＝増分の総和が0）。
        for k in range(1, n + 1):
            c_prev = cum[k - 1]
            c_now = cum[k] if k < n else cum[0]
            ang = angles[k] if k < n else angles[0] + per_rev_deg
            point_no = start_no + k
            data.append((point_no, c_now - c_prev, ang))
            points.append((point_no, ang, c_now, c_now - c_prev))
        incr = [pt[3] for pt in points]
    else:
        for k in range(1, n):
            point_no = ref_no + (k - ref_i)
            data.append((point_no, incr[k], angles[k]))
            points.append((point_no, angles[k], cum[k], incr[k]))

        incr = [pt[3] for pt in points]
        if ref_i == 0:
            notes.append("測った範囲に0°より負側がないので、No.3621は基準の番号と同じにしています")

    if any(7 < abs(v) <= 127 for v in incr) and not any(abs(v) > 127 for v in incr):
        notes.append("差が±7検出単位を超える点があります（0i-C など1点±7までの機種では、補正倍率を上げるか間隔を見直してください）")
    if any(abs(v) > 127 for v in incr):
        notes.append("増分が±127検出単位を超える点があります（機種によっては1点の上限を"
                      "超えます。補正倍率や間隔を見直してください）")
    return {"config": config, "data": data, "points": points, "notes": notes,
            "abs_points": abs_points,
            "start_no": start_no, "end_no": pos_no, "prm_data_offset": prm_data_offset}


def choose_start_no(need, used, total=1536, prefer=None):
    """補正点 need 個ぶんの空きの先頭番号を返す（無ければ None）。

    used: 他の軸が使っている範囲 [(負側端, 正側端), …]（機械から読んだ No.3621・3622。両方 0 の軸は未使用）。
    prefer: この軸が今使っている先頭番号。その範囲が収まり、他の軸と重ならなければそれを返す（つなぎ直しで番号を動かさない）。
    """
    taken = sorted((int(a), int(b)) for a, b in used if not (a == 0 and b == 0))

    def free(st):
        en = st + need - 1
        return en < total and all(en < a or st > b for a, b in taken)

    if prefer is not None and free(prefer):
        return prefer
    st = 0
    while st + need <= total:
        hit = [b for a, b in taken if not (st + need - 1 < a or st > b)]
        if not hit:
            return st
        st = max(hit) + 1
    return None


def _line(number, value, axis=None):
    """FANUC ネイティブ .PRM の1行を作る。軸指定ありは A<axis>P、無しは P（番号なし）。"""
    num = str(int(number)).zfill(5)
    if axis is None:
        return f"N{num}Q1P{int(value)}"
    return f"N{num}Q1A{int(axis)}P{int(value)}"


def to_prm_text(params, newline="\n"):
    """パラメータ一式を実機取込用の .PRM テキスト（%…%）にする。

    設定(3620-3625・軸指定)＋補正点データ(番号なしP)。値の捏造はせず、測定から
    決まった値のみを書く。取込は人が PWE=1・電源再投入に注意して実施する。
    """
    lines = ["%"]
    for (number, axis, value, _desc) in params.get("config", []):
        lines.append(_line(number, value, axis))
    for (number, value, _angle) in params.get("data", []):
        lines.append(_line(number + int(params.get("prm_data_offset", 0)), value))
    lines.append("%")
    return newline.join(lines) + newline
