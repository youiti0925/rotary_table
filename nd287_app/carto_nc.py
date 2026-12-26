"""CARTO の通し測定で機械を動かすプログラム（サブプロなし・1本・差し分指令）。

2026-12-16 に 27号機で通した形そのまま。
- 測る所: ドウェル 4 秒、30° 以上動いたあとは 6 秒（2026-12-22 利用者。それまでは 5 秒）
- 行き過ぎ: CARTO のオーバーランと同じ量を行き過ぎて 1 秒待ち、戻って測る
- 測定と測定の間: 長いドウェル（アプリがこれを読んで CARTO を次の条件に替える）
"""
from __future__ import annotations

import re

from . import fanuc

DWELL = 4.0                   # 測定点の停止[秒]（2026-12-22 ゆうさん「取得0.5秒でドゥエル4秒」。以前は回転 5.0・傾斜 3.5）
BIG_MOVE_DWELL = 6.0          # 前の点から BIG_MOVE_DEG 以上動いたあとの停止[秒]（再現性の 90° 移動など。ゆうさん「失敗率下がる」）
BIG_MOVE_DEG = 30.0
DWELL_RANGE = (2.2, 8.0)      # 上限: 見張りは 10 秒以上の停止を「切り替え」と読む（carto_flow.LONG_STOP）
OVERRUN_DWELL = 1.0
SWITCH_DWELL = 150.0          # 切り替えは停止の検出10秒＋保存＋条件→開始待ち60〜66秒（実測）。120では余裕が少ない
# 傾斜（2026-12-18 利用者「普通にゼロ度で振ってからゼロ点確認してから-120度いって-110度」）
TILT_FEED = 1000.0            # 傾斜の移動は全部この切削送り[°/分]。早送りでは動かさない
TILT_SWING = 10.0             # 0° の振り量（バックラッシュ消し）
TILT_LEAD = 10.0              # 開始角のこれだけ手前まで行ってから入る（-110° なら -120°）


def _num(v):
    text = f"{v:.4f}".rstrip("0")          # 2.5→"2.5"・4.0→"4."（FANUC は小数点が要る）
    return text


def build(sections, *, number, axis="A", comment="CARTO MEASURE", switch_dwell=SWITCH_DWELL, home=None, switch_mode="dwell",
          dwell_s=DWELL, big_dwell_s=BIG_MOVE_DWELL, big_deg=BIG_MOVE_DEG):
    """sections（carto_run.Conditions の並び）→ (プログラムの行, 測る回数)。

    home（傾斜）: 各測定の最初の角度へ機械座標（G53）で動いてから測り、最後に home へ戻る。
    今どこにいても同じ所へ行く（差し分だけだと、始める位置が違うと行き過ぎる）。
    傾斜は全部 G01（TILT_FEED）で、先頭に「0° で振る → M00（ゼロ点確認）→ 手前 → 開始角 → M00」が付く。
    CARTO の測定は 2 つめの M00 で止まっているあいだに始める（始めた後に大きく動くとレーザーが切れる）。

    switch_mode（段と段のあいだ。2026-12-22 ゆうさん「二つパターン」）:
      "dwell"（既定）= 固定の待ち G04X<switch_dwell>。アプリは CARTO の準備を、この待ちの中に終わらせる。
      "m00" = M00 で止める。アプリが CARTO の準備を終えてから起動信号で再開する（待ちが要らず、準備が間に合わない失敗も無い）。
              M00 のあと起動信号で再開するかは実機未確認（18号機 12-21 は再開しなかったと記録があるが、原因は確定していない）。
    """
    lines = ["%", f"O{number}({comment})", "G91"]
    shots = 0

    tilt = home is not None
    use_m00 = switch_mode == "m00"                 # 画面の数字を読む段も、段と段のあいだは同じ（読み方は段の中の話）
    feed = f"F{_num(TILT_FEED)}" if tilt else ""

    def move(v):
        lines.append(f"G01{axis}{_num(v)}{feed}" if tilt else f"G00{axis}{_num(v)}")

    def to(angle):                                   # 機械座標へ
        lines.extend([f"G90G53G01{axis}{_num(angle)}{feed}", "G91"])

    def dwell(sec):
        lines.append(f"G04X{_num(sec)}")

    def approach(c, sign):
        """sign=+1 行き（手前に下がってから進んで測る）／-1 戻り。"""
        nonlocal shots
        over = READ_OVERRUN if c.read else c.overrun
        move(-sign * over)
        dwell(OVERRUN_DWELL)
        move(sign * over)
        dwell(READ_DWELL if c.read else dwell_s)
        shots += 1

    def step(v):
        nonlocal shots
        move(v)
        dwell(READ_DWELL if c.read else big_dwell_s if abs(v) >= big_deg else dwell_s)   # 大きく動いたあとは長く止まる
        shots += 1

    if tilt:
        lines.insert(2, "G94")
        to(home)
        for v in (-TILT_SWING, TILT_SWING):
            move(v)
            dwell(OVERRUN_DWELL)
        lines.append("M00")                          # ゼロ点の確認（XR20 のリファレンス）
        to(sections[0].first - TILT_LEAD)
        to(sections[0].first)
        dwell(OVERRUN_DWELL)
        lines.append("M00")                          # ここで CARTO の測定を始める
    for i, c in enumerate(sections):
        if i:
            if use_m00:
                lines.append("M00")
            else:
                dwell(switch_dwell)
        if tilt:
            to(c.first)
            dwell(OVERRUN_DWELL)
        if c.sequence == "pendulum":                 # その位置で連続（CARTO が作る見本と同じ順）
            for t in range(c.targets):
                if t:
                    step(c.interval)
                else:
                    approach(c, +1)
                approach(c, -1)
                for _ in range(c.runs - 1):
                    approach(c, +1)
                    approach(c, -1)
        else:                                        # ぐるぐる（行き全部 → 戻り全部）
            for _ in range(c.runs):
                approach(c, +1)
                for _ in range(c.targets - 1):
                    step(c.interval)
                approach(c, -1)
                for _ in range(c.targets - 1):
                    step(-c.interval)
    if tilt:
        to(home)
    elif sections and sections[-1].sequence == "pendulum" and sections[-1].last:
        move(-sections[-1].last)                     # 再現性は最後の位置（270°）で終わる。0° へ戻して終える（2026-12-18 利用者「最後のプログラムは終わりに0°へ戻す」）
    lines += ["M30", "%"]
    return lines, shots


CARTO_FEED = 216.0            # CARTO が作る傾斜の見本の送り[°/分]。速いと光線遮断になる（2026-12-18）
# 測定中の送り。F216 は「今回スピード遅かった、もっと早くて良い」（2026-12-18 利用者）で F360 に。
# 2026-12-18 利用者「もっとはやくてもいい」で F600（10°/秒）。光線遮断の前例は 0°→-110° の大移動の早送りで、短い送りではない。
# 開始角への移動と終わりの 0° 戻しは CARTO_FEED のまま。早送り（G00）は使わない。F360 も F600 も実機は未確認
CARTO_MEASURE_FEED = 600.0
CARTO_MEASURE_FEED_RANGE = (216.0, 1200.0)


def _clamped(value, default, limits):
    """設定の値 → 範囲に収めた値。読めなければ既定。"""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return min(max(v, limits[0]), limits[1]) if v == v else default


def measure_feed_value(value):
    return _clamped(value, CARTO_MEASURE_FEED, CARTO_MEASURE_FEED_RANGE)


def dwell_value(value, default=DWELL):
    return _clamped(value, default, DWELL_RANGE)


def settle_value(value):
    return _clamped(value, CARTO_SETTLE, CARTO_SETTLE_RANGE)


def tolerance_value(value):
    """CARTO の公差[°]の設定。0（と読めない値）は自動（刻みの2割）。入れる時は 0.001〜0.5 の中にする。"""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 0.0
    return min(max(v, CARTO_TOLERANCE_RANGE[0]), CARTO_TOLERANCE_RANGE[1]) if v > 0 else 0.0


def stability_value(value):
    return _clamped(value, CARTO_STABILITY, CARTO_STABILITY_RANGE)


CARTO_MARGIN_RANGE = (1.5, 5.0)
MIN_POINT_DWELL = 2.2          # 見張り（carto_flow.POINT_DWELL = 1.5）が、読みの遅れ0.3秒を引いても測定点と数えられる下限
SWITCH_MODES = ("dwell", "m00", "split")
SWITCH_DWELL_RANGE = (60.0, 300.0)


def switch_mode_value(value):
    """設定の値 → "dwell"（固定の待ち）・"m00"・"split"（段ごとに分ける）。読めなければ "dwell"。"""
    return value if value in SWITCH_MODES else "dwell"



def margin_value(value):
    return _clamped(value, CARTO_SETTLE_MARGIN, CARTO_MARGIN_RANGE)


def switch_dwell_value(value):
    return _clamped(value, SWITCH_DWELL, SWITCH_DWELL_RANGE)


def point_dwell(settle, margin=None):
    """CARTO の安定時間 → プログラムの測定点の停止[秒]（安定時間 + 余裕）。"""
    return round(max(settle_value(settle) + margin_value(margin), MIN_POINT_DWELL), 2)
# CARTO の安定時間（読み取りの時間。RTA の TriggerDwell）。2026-12-18 利用者「読取0.5にしようか」。それまでは 1 秒・停止 4 秒
CARTO_SETTLE = 0.5
CARTO_SETTLE_RANGE = (0.3, 2.0)
CARTO_TOLERANCE_RANGE = (0.001, 0.5)          # 公差を手で決める時の範囲（自動の下限・上限と同じ）
CARTO_STABILITY = 0.001                       # CARTO の安定範囲[°]の今の値（12-16 実機の画面）。変えるまではアプリはこの欄に触らない
CARTO_STABILITY_RANGE = (0.0001, 0.1)
CARTO_SETTLE_MARGIN = 3.0     # 測定点の停止 = 安定時間 + これ。2026-12-21 ゆうさん承認で 3.0 → 2.0 で試す（欠けたら 2.5 → 3.0 に戻す。12-16「取得時間＋3〜4秒」が元の値）
CARTO_DWELL = CARTO_SETTLE + CARTO_SETTLE_MARGIN
CARTO_OVERRUN_DWELL = 0.5     # 行き過ぎて切り返すときの停止（見本は 2 秒。2026-12-18 利用者「0.5秒でいい」）


def build_tilt(sections, *, number, axis="B", comment="CARTO MEASURE", switch_dwell=SWITCH_DWELL, start_at=None,
               return_to=None, measure_feed=CARTO_MEASURE_FEED, settle=CARTO_SETTLE, margin=None,
               dwell_s=None, big_dwell_s=None, big_deg=BIG_MOVE_DEG, switch_mode="dwell"):
    """傾斜: CARTO の見本と同じ形（2026-12-18）。(行, 測る回数)。

    開始角へ G90 でゆっくり行って M00 → 人はそこで XR20 が見える状態にし、CARTO の測定を始めてから起動。
    前の測定の終了位置（最初の区切りは start_at）が次の開始角と同じなら、移動は入れない（2026-12-18 利用者）。
    0° の振り・手前からの入り・早送り・最後の戻りは無い。
    dwell_s: 測定点の停止[秒]（無ければ 安定時間＋余裕）。big_dwell_s: 前の点から big_deg[°] 以上動いたあとの停止（無ければ同じ）。
    switch_mode="m00": 区切りと区切りのあいだも M00 で止める（準備ができたらアプリが再開する）。
    """
    feed = f"F{_num(CARTO_FEED)}"                 # 測定の外の移動
    measure_feed = f"F{_num(measure_feed_value(measure_feed))}"
    lines = ["%", f"O{number}({comment})"]
    shots = 0
    at_point = point_dwell(settle, margin) if dwell_s is None else dwell_s
    at_big = at_point if big_dwell_s is None else big_dwell_s

    def move(v, sec, point=True):
        nonlocal shots
        if point and abs(v) >= big_deg:
            sec = at_big                         # 大きく動いたあとは長く止まる（2026-12-22 ゆうさん「失敗率下がる」）
        f = feed if abs(v) > BIG_MOVE else measure_feed       # 大きな移動は遅くする（再現の 42.5° の頭で光線遮断が出た。2026-12-21 RT-283,F）
        lines.extend([f"G01{axis}{_num(v)}{f}", f"G04X{_num(sec)}"])
        shots += point

    def approach(c, sign):
        move(-sign * c.overrun, CARTO_OVERRUN_DWELL, point=False)
        move(sign * c.overrun, at_point)

    pos = start_at
    for i, c in enumerate(sections):
        there = pos is not None and abs(pos - c.first) < 1e-6
        lines.append("G94" if there else f"G90G94G01{axis}{_num(c.first)}{feed}")
        pos = c.first if c.sequence != "pendulum" else c.last      # この区切りが終わる位置
        lines.append(f"G04X{_num(switch_dwell)}" if i and switch_mode != "m00" else "M00")
        lines.append("G91")
        if c.sequence == "pendulum":                 # その位置で連続
            for t in range(c.targets):
                if t:
                    move(c.positions[t] - c.positions[t - 1] if c.positions else c.interval, at_point)
                else:
                    approach(c, +1)
                approach(c, -1)
                for _ in range(c.runs - 1):
                    approach(c, +1)
                    approach(c, -1)
        else:                                        # 行き全部 → 帰り全部
            for _ in range(c.runs):
                approach(c, +1)
                for _ in range(c.targets - 1):
                    move(c.interval, at_point)
                approach(c, -1)
                for _ in range(c.targets - 1):
                    move(-c.interval, at_point)
    if return_to is not None:                        # 一連の最後のプログラムは 0° に戻して終わる（2026-12-18 利用者）
        lines.append(f"G90G01{axis}{_num(return_to)}{feed}")
    lines += ["G90", "M30", "%"]
    return lines, shots


BIG_MOVE = 20.0               # これより大きい移動は、ゆっくりの送り（CARTO_FEED）で動く[°]
READ_DWELL = 7.0              # 画面の数値を読むときの停止（待ち2.5秒＋3回読み約2秒＋余裕。利用者「6〜7秒」）
READ_OVERRUN = 1.0            # テストを走らせないので XR20 は追わない。レーザーが届く範囲に小さくする


def split_at_start_m00(lines, number2, comment="CARTO MEASURE 2"):
    """傾斜のプログラム（build_tilt。M00 は最初の区切りの前の1つだけ）をその M00 で2本に分ける（2026-12-21 18号機）。
    18号機 12-21 は FOCAS の ST で M00 から再開しなかった（原因は未確定。*SP=0 と書いていたが値の記録は無い。2026-12-22 訂正）。リセットの状態からの ST は通った
    ので、前半は M30 で終わらせ、後半を別番号にして、CARTO の準備のあとにアプリが呼び出して起動する。*SP などは書かない。
    後半は開始角にいる前提（前半が開始角で終わる）で、G94 のあと元の G91 から続ける。戻り (前半, 後半)。M00 が無ければ ValueError。"""
    idx = [i for i, ln in enumerate(lines) if ln == "M00"]
    if not idx:
        raise ValueError("測定を始める M00 がありません")
    cut = idx[0]
    first = lines[:cut] + ["M30", "%"]
    second = ["%", f"O{number2}({comment})", "G94"] + lines[cut + 1:]
    return first, second


def split_sections(lines, number, comment="CARTO MEASURE"):
    """M00 で区切った測定プログラム（switch_mode="m00" の形）を、M00 の所で O{number}・O{number+1}… の別々のプログラムに分ける（2026-12-23）。
    23号機（31i-A）では M00 で止まると機械側が *SP（送り停止の信号）を 0 にし、起動の信号では再開できなかった。*SP は安全の信号なので
    アプリは書かない。そこで各段を M30 で終わらせ、リセット状態から次の番号をアプリが起動する。
    M00 の行のほかは1行も変えない。M30 で送り・差分の指定が戻るので、2本目からは頭で指定し直す。戻り [行の並び, …]。"""
    body = [ln for ln in lines if ln != "%"]
    parts, cur = [], []
    for ln in body[1:]:
        if ln == "M00":
            parts.append(cur)
            cur = []
        else:
            cur.append(ln)
    parts.append([ln for ln in cur if ln != "M30"])
    tilt = any("G94" in ln for ln in lines)
    head = ["G94", "G91"] if tilt else ["G91"]
    out = []
    for i, part in enumerate(parts):
        name = f"O{int(number) + i}({comment}{f' {i + 1}' if i else ''})"
        if i and part[:1] == ["G91"]:
            part = part[1:]
        out.append([name] + (head if i else []) + part + ["M30"])
    return out


def split_for_alignment(lines, number, comment="CARTO MEASURE"):
    """傾斜のプログラム（build_tilt。開始角へ行く行と M00 が1つ）を、ゆうさんの流れ（2026-12-21）の3本に分ける。
    1本目 O{number}: 0° へ行って終わる（人が0°でレーザーを合わせ、そこでリファレンスを取る）
    2本目 O{number+1}: 開始角へゆっくり行って終わる（行く間は XR20 をジョグで追わせてよい）
    3本目 O{number+2}: 測定（M00 より後ろを1行も変えない。開始角にいる前提）
    M00 の止まりは *SP=0 になり ST では再開しなかったので、止めずに終わらせて別の番号で起動する（18号機）。戻り (1本目, 2本目, 3本目)。"""
    import re
    idx = [i for i, ln in enumerate(lines) if ln == "M00"]
    if not idx or idx[0] < 1:
        raise ValueError("測定を始める M00 がありません")
    cut = idx[0]
    move = lines[cut - 1]
    m = re.match(r"^G90G94G01([A-Z])(\S+?)(F[0-9.]+)$", move)
    if not m:
        raise ValueError("開始角へ行く行が見つかりません")
    axis, feed = m.group(1), m.group(3)
    a = ["%", f"O{number}({comment} ZERO)", f"G90G94G01{axis}{_num(0.0)}{feed}", "M30", "%"]
    b = ["%", f"O{number + 1}({comment} START)", move, "M30", "%"]
    c = ["%", f"O{number + 2}({comment})", "G94"] + lines[cut + 1:]
    return a, b, c


def single_program(lines, hold):
    """傾斜のプログラム（build_tilt）を、1本のまま使う形に直す（2026-12-21 ゆうさん「プログラム一つにして」）。
    開始角へゆっくり行く → hold 秒そこで止まる（その間に XR20 をジョグで光に合わせ、CARTO の準備をする）→ 測定。
    パターンAでは M00 は使わない（18号機で ST の再開が通らなかった記録がある。原因は未確定）。M00 より後ろは1行も変えない。機械は 0° にいてレーザーが合っている前提。"""
    idx = [i for i, ln in enumerate(lines) if ln == "M00"]
    if not idx or idx[0] < 1:
        raise ValueError("測定を始める M00 がありません")
    cut = idx[0]
    return lines[:cut] + [f"G04X{_num(float(hold))}", "G94"] + lines[cut + 1:]


def build_read(c, *, number, axis="A", comment="CARTO READ", overrun=READ_OVERRUN):
    """画面の数値を読む用（行き全部 → 帰り全部）。(行, 読む回数)。停止は1点ごとに別のブロック。"""
    lines = ["%", f"O{number}({comment})", "G91"]
    lines += [f"G00{axis}{_num(-overrun)}", f"G04X{_num(OVERRUN_DWELL)}", f"G00{axis}{_num(overrun)}",
              f"G04X{_num(READ_DWELL)}"]
    for _ in range(c.targets - 1):
        lines += [f"G00{axis}{_num(c.interval)}", f"G04X{_num(READ_DWELL)}"]
    lines += [f"G00{axis}{_num(overrun)}", f"G04X{_num(OVERRUN_DWELL)}", f"G00{axis}{_num(-overrun)}",
              f"G04X{_num(READ_DWELL)}"]
    for _ in range(c.targets - 1):
        lines += [f"G00{axis}{_num(-c.interval)}", f"G04X{_num(READ_DWELL)}"]
    lines += ["M30", "%"]
    return lines, 2 * c.targets


RAPID_GUESS = 36.0            # 早送りの見積もり[°/秒]（終わる時刻の目安だけに使う。2026-12-22 35号機の再現性の実績 19点→38点で約2分に合わせた）


def seconds(lines):
    """プログラムが終わるまでのおよその秒数（停止＋動く時間）。終わる時刻の目安用。"""
    total = 0.0
    for ln in lines:
        m = re.search(r"G04X([0-9.]+)", ln)
        if m:
            total += float(m.group(1))
            continue
        m = re.match(r"^(?:G9[0-9]|G53)*G0([01])[A-Z](-?[0-9.]+)(?:F([0-9.]+))?", ln)
        if m:
            speed = float(m.group(3)) / 60.0 if m.group(1) == "1" and m.group(3) else RAPID_GUESS
            total += 0.1 + abs(float(m.group(2))) / speed
    return total


def m00_positions(lines, start=0.0):
    """プログラムの M00 ごとの「止まるはずの角度」。再開の起動を入れる前に、機械の位置と合わせる。start: 始める角度（差で動く行の基準）。"""
    pos, rel, out = float(start), False, []
    for ln in lines:
        if ln == "M00":
            out.append(round(pos, 4))
            continue
        if "G91" in ln:
            rel = True
        elif "G90" in ln:
            rel = False
        m = re.search(r"G0[01][A-Z](-?[0-9.]+)", ln)
        if m:
            v = float(m.group(1))
            pos = pos + v if rel and "G53" not in ln else v
    return out


def m00_test_lines(number):
    """M00 から再開できるかを確かめる短いプログラム。軸の指令が1行も無い（どの角度にいてもよい）。"""
    return ["%", f"O{int(number)}(M00 RESUME TEST)", "G04X2.", "M00", "G04X2.", "M00", "G04X2.", "M30", "%"]


def nc_bytes(lines):
    return fanuc.nc_bytes("\n".join(lines) + "\n")
