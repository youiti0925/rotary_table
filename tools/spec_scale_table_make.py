# -*- coding: utf-8 -*-
"""nd287_app/spec_scale_table.py を作る（品質規格の「精度規格」の条件: スケールフィードバック無し／スケール付き）。

使い方: python -I tools/spec_scale_table_make.py 品質規格_精度規格_全体版.xlsx
全体版 xlsx の「1行ずつ」の「条件」列から、文書番号・軸・種類（割出/再現）ごとに、値のある行がぜんぶ同じ1つの条件に当たる時だけ
  ・スケールフィードバック無し → "セミ"（スケール無し＝セミ・モーター／セミ・駆動装置）
  ・スケール付き／エンコーダ付 → "フル・スケール付き"
を書く。条件の無い行や別の条件が混ざる時は書かない（＝どちらにも当てる）。
文字の読み取りが崩れるので、「スケール…フィードバック」の欠けた形も拾う（「ピッチエラー補正無」は拾わない）。
2026-12-25 RTV-223 のフルクロに「スケール無し」の割出30秒が赤で出た件。"""
import re, sys
from collections import defaultdict
from pathlib import Path

NO_SCALE = re.compile(r"(ス.{0,3}ー|ケー|フ[ィー]?ード|ドック|ドバ|スケ).{0,10}無")
WITH_SCALE = re.compile(r"(スケ|エンコーダ).{0,6}(付|有)|スケール付")


def build(xlsx):
    import openpyxl
    ws = openpyxl.load_workbook(xlsx, read_only=True)["1行ずつ"]
    groups = defaultdict(list)
    for r in ws.iter_rows(min_row=2, values_only=True):
        doc, axis, kind, cond, value = r[1], r[2], r[3], r[5], r[7]
        if kind not in ("割出精度", "再現精度") or value in (None, "") or not doc:
            continue
        c = str(cond or "")
        no, wi = bool(NO_SCALE.search(c)), bool(WITH_SCALE.search(c))
        groups[(str(doc), axis, kind)].append("セミ" if no and not wi else "フル" if wi and not no else "")
    return {k: v[0] for k, v in sorted(groups.items()) if v[0] and len(set(v)) == 1}


if __name__ == "__main__":
    table = build(sys.argv[1])
    out = Path(__file__).resolve().parent.parent / "nd287_app" / "spec_scale_table.py"
    lines = ['# -*- coding: utf-8 -*-',
             '"""品質規格の精度規格の条件（スケール無し=セミ／スケール付き=フル）。tools/spec_scale_table_make.py が作る。手で直さない。',
             '{(品質規格番号, 軸, 種類): "セミ" or "フル"}。精度規格.csv の「測り方」が空の行に、出典の番号で当てる。"""',
             'TABLE = {']
    lines += [f"    {k!r}: {v!r}," for k, v in table.items()]
    lines.append('}')
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(len(table), "件 →", out)
