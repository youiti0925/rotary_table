# -*- coding: utf-8 -*-
"""csv から計算した値(mkprm_calc)と、本物の .prm を番号ごとに比べる。読むだけ（何も書かない・マクロも動かさない）。

使い方（会社PC。共有の場所は読むだけ）:
  python tools/MKPRM計算の突き合わせ.py --csv-dir <パラメータ表\\csv> --data-dir <パラメータ表\\data> [--limit N] [--out 結果.txt]
出すもの: 組ごとの件数（一致・不一致・分からない）と、不一致の「計算の値／本物の値」の組の数。
客先名・ユーザー名・型式・伝票番号は出さない（--show-seiban を付けた時だけ、不一致の伝票番号を出す）。
比べる組: csv と R<伝票>.prm の両方がある伝票。csv の判定（フル/セミ）と .prm の1815の判定ごとに分けて数える。
計算するのは .prm が今そうなっている方（フルの .prm ならフル、セミの .prm ならセミ）。
csv がフルで .prm がセミの伝票は「本命」: セミの値の一致を確かめたうえで、フルの値は参考に出す（本物が無いので比べない）。
"""
import argparse
import os
import re
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from nd287_app import fanuc_param, mkprm_calc, prm_format  # noqa: E402


def prm_values(path, header=None):
    text = open(path, "rb").read().decode("cp932", errors="replace")
    doc = prm_format.parse_prm(text)
    if header is not None:
        header["gear"] = prm_format.header_get(doc, "Gear Rate", "").strip()
    vals = {}
    for num, v, _jp, _en in prm_format.iter_params(doc):
        try:
            vals.setdefault(int(str(num).strip().lstrip("Nn")), v)
        except ValueError:
            pass
    return vals, fanuc_param.closed_loop_mode(prm_format.param_value(doc, 1815), 1, 1)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv-dir", required=True)
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default="")
    ap.add_argument("--show-seiban", action="store_true")
    a = ap.parse_args(argv)
    groups = defaultdict(lambda: defaultdict(Counter))      # 組 → 番号 → 一致/不一致/分からない
    bad = defaultdict(Counter)                              # (組, 番号) → (計算, 本物)
    badseiban = defaultdict(list)
    unk_why = Counter()
    n_pair = 0
    feat = defaultdict(Counter)                             # (組, 番号) → 不一致の組の特徴（客先名なし）
    derive_why = Counter()
    for name in sorted(os.listdir(a.csv_dir)):
        if not name.lower().endswith(".csv"):
            continue
        stem = name[:-4]
        m = re.match(r"^\d\dH\d\d(.+)$", stem)          # 26H50<伝票>。ほかの年・印の csv も読む
        seiban = m.group(1) if m else stem[-8:]
        p = os.path.join(a.data_dir, f"R{seiban}.prm")
        if not os.path.isfile(p):
            continue
        if a.limit and n_pair >= a.limit:
            break
        try:
            spec = mkprm_calc.spec_from_rows(mkprm_calc.read_rows(os.path.join(a.csv_dir, name)), "回転")
            hdr = {}
            pv, pmode = prm_values(p, hdr)
        except Exception as e:                                # 読めない組は数だけ
            groups["読めない"]["-"][e.__class__.__name__] += 1
            continue
        n_pair += 1
        cmode = "csvフル" if mkprm_calc.is_full(spec) else "csvセミ"
        if pmode not in ("フル", "セミ"):
            groups[f"{cmode}/prm不明"]["-"]["件"] += 1
            continue
        g = f"{cmode}/prm{pmode}"
        dv = mkprm_calc.derive(spec, pv)                       # もう片方を出してよいか（本物と同じ側が全部合う時だけ）
        groups[g]["もう片方を出す"]["出せる" if dv["ok"] else "出さない"] += 1
        if not dv["ok"]:
            derive_why[(g, dv["reason"].split(":")[0][:40] + (":" + dv["reason"].split(":", 1)[1].replace("(不一致)", "").replace("(計算できない)", "*") if ":" in dv["reason"] else ""))] += 1
        gear_c = mkprm_calc.semi_convert.parse_gear(spec.get("総減速比", ""))
        gear_p = mkprm_calc.semi_convert.parse_gear(hdr.get("gear", ""))
        gear_state = "減速比 csv=.prm" if gear_c is not None and gear_c == gear_p else ("減速比 csvと.prmで違う" if gear_c is not None and gear_p is not None else "減速比 読めない")
        fe = (name[:5] if re.match(r"^\d\dH\d\d", name) else "名前の形が違う", gear_state, str(spec.get(mkprm_calc.ENC_KEY, ""))[:2],
              spec.get("最小設定単位", "") or "単位なし", spec.get("最小検出単位", "") or "単位なし")
        vals, unk = mkprm_calc.compute(spec, pmode)
        for n, (res, mine, act) in mkprm_calc.compare(vals, unk, pv).items():
            groups[g][n][res] += 1
            if res == "不一致":
                bad[(g, n)][(mine, act)] += 1
                feat[(g, n)][fe] += 1
                badseiban[(g, n)].append(seiban)
            if res == "分からない":
                unk_why[(g, unk.get(n, "式なし"))] += 1
    lines = [f"突き合わせた組: {n_pair} 件"]
    for g in sorted(groups):
        lines.append(f"\n■ {g}")
        for n in sorted(groups[g], key=str):
            c = groups[g][n]
            if n == "もう片方を出す":
                lines.append(f"  {n}: 出せる {c['出せる']} / 出さない {c['出さない']}")
                continue
            lines.append(f"  {n}: 一致 {c['一致']} / 不一致 {c['不一致']} / 分からない {c['分からない']}" + ("" if n != "-" else f" {dict(c)}"))
            if feat.get((g, n)):
                for fe, k in feat[(g, n)].most_common(4):
                    lines.append(f"      不一致の組の特徴 {k}件: csv名の頭={fe[0]} / {fe[1]} / エンコーダ頭={fe[2]} / 設定単位={fe[3]} / 検出単位={fe[4]}")
            for (mine, act), k in bad.get((g, n), Counter()).most_common(5):
                lines.append(f"      不一致 {k}件: 計算 {mine!r} ／ 本物 {act!r}")
            if a.show_seiban and badseiban.get((g, n)):
                lines.append("      伝票: " + " ".join(badseiban[(g, n)][:20]))
    lines.append("\n■ もう片方を出さなかった理由（件数）")
    for (g, w), k in derive_why.most_common(15):
        lines.append(f"  {g}: {w} … {k}")
    lines.append("\n■ 分からない理由（件数）")
    for (g, w), k in unk_why.most_common(15):
        lines.append(f"  {g}: {w} … {k}")
    text = "\n".join(lines)
    print(text)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
