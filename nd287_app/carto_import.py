"""レニショー CARTO の回転軸の結果（RTA）を、分割測定のデータにする（Qt なし）。

設計と確かめた根拠: docs/CARTO取り込み_設計_20261216.md

- 偏差の単位はミリラジアン（秒 = 値 × 206.265）。CARTO の画面の値と一致することを確かめた。
- 1回目が行き（指令角度の小さい順）＝CW、2回目が帰り（大きい順）＝CCW。
- CARTO はファイルの中の日本語を ? にするので、型式・機番・ホイール/ウォームは**ファイル名**から読む。
- 符号は CARTO のまま（測定値 = 指令角度 + 偏差）。ND287 で測ったときと同じ向きかは未確認。
"""

import math
import re
from datetime import datetime
from pathlib import Path

from .analysis import deviation_sec, zero_value

SEC_PER_MRAD = 180.0 * 3600.0 / math.pi / 1000.0

_DEV = re.compile(r"^\s*(\d+)\s+(\d+)\s+([-+]?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?)\s*$")
# 書き出しの名前「機械_-_<テストの名前>_20261216_112421CTC.rta」の前後を外す
_FILE_NAME = re.compile(r"^(?:.*?_-_)?(?P<title>.+?)(?:_\d{8}_\d{6}[A-Za-z]*)?$")


def _sections(text):
    out, name = {}, None
    for line in text.splitlines():
        s = line.strip()
        if s.endswith("::"):
            name = s[:-2].strip()
            out[name] = []
        elif name is not None:
            out[name].append(line)
    return out


def _value(lines, key):
    for line in lines:
        head, sep, tail = line.partition(":")
        if sep and head.strip() == key:
            return tail.strip()
    return ""


def name_parts(path):
    """ファイル名 → {"model", "machine", "kind"("wheel"/"worm"/""), "loop", "title"}"""
    m = _FILE_NAME.match(Path(path).stem)
    title = m.group("title") if m else Path(path).stem
    words = title.split("_")
    kind = "wheel" if "ホイール" in title else "worm" if "ウォーム" in title else ""
    return {
        "title": title,
        "model": words[0] if len(words) > 1 else "",
        "machine": words[1] if len(words) > 1 and re.fullmatch(r"[0-9A-Za-z\-]+", words[1]) else "",
        "kind": kind,
        "loop": next((w for w in words if w in ("フルクロ", "セミクロ")), ""),
    }


def read_rta(path):
    """RTA 1本を読む。読めない・分割測定ではない形は、理由を書いた ValueError。"""
    raw = Path(path).read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp932", errors="replace")
    sec = _sections(text)
    head = sec.get("HEADER", [])
    if _value(head, "File type").lower() != "rta" or _value(head, "Owner") != "Angle":
        raise ValueError("回転軸（角度）の RTA ではありません")

    name = name_parts(path)
    repeat = "再現" in name["title"]            # 手で付けた題名は「再現」だけのこともある（2026-12-22 266493CRY）
    if repeat:
        name["kind"] = "repeat"
    name["tilt"] = "傾斜" in name["title"]      # 傾斜軸の結果（ファイル名に「傾斜」。中身の形は回転と同じ）
    if not name["kind"]:
        raise ValueError("ファイル名に「ホイール」か「ウォーム」がありません")

    lines = sec.get("TARGET DATA", [])
    targets = []
    for i, line in enumerate(lines):
        if line.strip() == "Targets :" or line.strip() == "Targets:":
            for row in lines[i + 1:]:
                if not row.strip() or ":" in row:
                    break
                targets.extend(float(v) for v in row.split())
            break
    count = _value(lines, "Target-count")
    if not targets or (count and int(count) != len(targets)):
        raise ValueError("指令角度が読めません")
    if any(b <= a for a, b in zip(targets, targets[1:])):
        raise ValueError("指令角度が小さい順に並んでいません")
    if targets[0] < 0:                          # 回転は 0〜360。マイナスがあれば傾斜（題名に「傾斜」が無くても）
        name["tilt"] = True

    runs = {}
    for line in sec.get("DEVIATIONS", []):
        m = _DEV.match(line)
        if m:
            runs.setdefault(int(m.group(1)), []).append(
                (int(m.group(2)), float(m.group(3)) * SEC_PER_MRAD))
    if not runs:
        raise ValueError("偏差のデータがありません")
    if len(runs) > 2 and not repeat:
        raise ValueError(f"{len(runs)}回まわした結果です。取り込めるのは行きと帰りの1回ずつです")

    series = {}
    values = {}          # 再現性: {("cw"|"ccw", 位置の番号): [測定値, …]}
    for run in sorted(runs):
        rows = runs[run]
        numbers = [n for n, _ in rows]
        if sorted(numbers) != list(range(1, len(targets) + 1)):
            raise ValueError("偏差の点が足りないか、重なっています（途中で止めた結果かもしれません）")
        if len(numbers) > 1:
            direction = "cw" if numbers[0] < numbers[-1] else "ccw"
        else:                                    # 位置が1か所だけ: 行きと帰りが交互（RunSequence: Alternate）
            direction = "cw" if run % 2 else "ccw"
        if repeat:
            for n, dev in rows:
                values.setdefault((direction, n - 1), []).append(targets[n - 1] + dev / 3600.0)
            continue
        if direction in series:
            raise ValueError("行きと帰りの区別がつきません")
        series[direction] = (
            [targets[n - 1] for n in numbers],
            [targets[n - 1] + dev / 3600.0 for n, dev in rows],
        )

    user = sec.get("USER-TEXT", [])
    date = ""
    try:
        date = datetime.strptime(_value(user, "Date"), "%H:%M %b %d %y").strftime("%Y-%m-%d")
    except ValueError:
        iso = re.match(r"\d{4}-\d{2}-\d{2}", _value(user, "Date"))
        date = iso.group(0) if iso else ""
    serials = {}
    for block, rows in sec.items():
        if block.startswith("EQUIPMENT-ITEM"):
            serials[_value(rows, "Model").replace("Renishaw ", "")] = _value(rows, "SerialNumber")

    return {"name": name, "targets": targets, "series": series, "repeat": values, "date": date,
            "equipment": serials, "path": str(path)}


def zero_at_0(data):
    """ホイール・ウォームそれぞれで、CW の 0° の偏差を 0 にする（0° の決め方は analysis.zero_value）。CCW は同じ量だけずらす
    （CW と CCW の差＝バックラッシは残る。精度・単一・隣接も変わらない）。→ (data, {"wheel": ずらした秒, …})
    CARTO は測り始めの点を 0 とするので、-40° から始める傾斜のホイールと 0° から始めるウォームでは基準が違う。
    1つにする前に両方の 0° をそろえる（2026-12-22 ゆうさん「あらかじめ両方ゼロにして統一して合体した方がいい」）。"""
    out, moved = dict(data), {}
    for grp in ("wheel", "worm"):
        t, m = data.get(f"{grp}_cw") or ([], [])
        if not t:
            continue
        shift, _at = zero_value(t, deviation_sec(t, m))
        moved[grp] = -shift
        for key in (f"{grp}_cw", f"{grp}_ccw"):
            tt, mm = data.get(key) or ([], [])
            out[key] = (list(tt), [v - shift / 3600.0 for v in mm])
    return out, moved


def load_files(paths):
    """ホイール・ウォーム・再現性の RTA（1〜3本）→ (info, data)。

    ホイールとウォームは、それぞれ 0° を 0 にそろえてから1つにする（zero_at_0）。
    data は gui の self.data と同じ形 {"wheel_cw": (指令角度, 測定値), ...}。
    再現性があれば info["repeat"] = (位置, {("cw"|"ccw", 位置の番号): [測定値, …]})、無ければ None。
    """
    results = [read_rta(p) for p in paths]
    kinds = [r["name"]["kind"] for r in results]
    if len(set(kinds)) != len(kinds):
        raise ValueError("同じ種類（ホイール／ウォーム／再現性）のファイルが2つ選ばれています")
    if len({bool(r["name"].get("tilt")) for r in results}) > 1:
        raise ValueError("傾斜の結果と回転の結果が混ざっています")
    for key, label in (("model", "型式"), ("machine", "機番"), ("loop", "フルクロ／セミクロ")):
        values = {r["name"][key] for r in results}
        if len(values) > 1:
            raise ValueError(f"2つのファイルの{label}が違います: {' と '.join(sorted(values))}")

    data = {f"{g}_{d}": ([], []) for g in ("wheel", "worm") for d in ("cw", "ccw")}
    rep = None
    for r in results:
        if r["name"]["kind"] == "repeat":
            rep = (list(r["targets"]), r["repeat"])
        for direction, (t, m) in r["series"].items():
            data[f'{r["name"]["kind"]}_{direction}'] = (list(t), list(m))
    data, moved = zero_at_0(data)

    first = results[0]
    note = ["CARTO", first["name"]["loop"]]
    note += [f"{model} {serial}" for model, serial in sorted(first["equipment"].items())]
    if moved:           # 元の値に戻せるように、ずらした量を残す
        note.append("0°合わせ " + " ".join(f'{ {"wheel": "ホイール", "worm": "ウォーム"}[g]}{round(v, 1) + 0.0:+.1f}"' for g, v in moved.items()))
    info = {
        "model": first["name"]["model"],
        "machine": first["name"]["machine"],
        "date": first["date"],
        "comment": " ".join(x for x in note if x),
        "targets": {r["name"]["kind"]: r["targets"] for r in results},
        "repeat": rep,
        "tilt": bool(first["name"].get("tilt")),
    }
    return info, data
