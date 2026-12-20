"""製品データ（共有の T/R .prm）を型式ごとに1件ずつ読み、アプリが出す号機の候補を一覧にする。読むだけ。

使い方（会社PC）:
  python tools/候補_製品データ全件.py <製品データのフォルダ> <出力CSV> [マスタのCSV]
  例: python tools\\候補_製品データ全件.py \\\\svn03\\文書共有\\工機部内\\共用\\システム\\パラメータ表\\data C:\\Users\\AA4344\\Documents\\候補一覧.csv
2軸の組（T と R）は、ここでは1製品ずつ（傾斜だけ・回転だけ）で見る。DDの特注Excel（tokuchu）は含めない。
"""
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from nd287_app import cautions, controllers, motor_rules, product_search, seiban_flow  # noqa: E402
import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("kouho", str(Path(__file__).resolve().parent / "候補の突き合わせ.py"))
kouho = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(kouho)


def category(meta):
    m = meta.get("motor", "")
    tags = []
    if seiban_flow.is_dd_motor(m):
        tags.append("DD")
    if seiban_flow.is_dis_b(m):
        tags.append("DiS-B")
    if seiban_flow.is_d_motor(m):
        tags.append("-D")
    if seiban_flow.is_b_motor(m) and not seiban_flow.is_dis_b(m):
        tags.append("-B")
    if meta.get("voltage") == "400V":
        tags.append("400V")
    if cautions.battery_less_state(meta.get("motor_no", ""), meta.get("motor_det", ""))[0]:
        tags.append("BL")
    if cautions.brake_state(meta.get("motor_no", ""), m)[0] == "yes":
        tags.append("ブレーキ")
    if not meta.get("capacity"):
        tags.append("容量不明")
    return tags


def main(argv):
    folder = Path(argv[1])
    out = Path(argv[2])
    master = argv[3] if len(argv) > 3 else str(ROOT / "マスタ" / "制御装置マスタ.csv")
    ctls = controllers.load_controllers(master)
    rules = motor_rules.load_rules(str(ROOT / "マスタ" / "モーター規則.csv"))
    caps = None
    try:
        caps = seiban_flow.load_motor_caps(str(ROOT / "マスタ" / "モーター容量マスタ.csv"))
    except Exception:
        pass
    seen = {}
    n = 0
    for p in folder.rglob("*"):
        if p.suffix.lower() not in product_search.EXTS or not p.is_file():
            continue
        n += 1
        try:
            h = product_search.read_head(p)
        except Exception:
            continue
        kind_ch = p.name[:1].upper()
        key = (h.get("model"), kind_ch, h.get("motor"), h.get("motor_no"), h.get("motor_det"), h.get("amp"))
        if key in seen:
            continue
        seen[key] = p
    print(f"{n}件を見て、型式×モーターの組 {len(seen)}通りを読みます")
    rows = []
    for key, p in seen.items():
        try:
            text = p.read_bytes().decode("cp932", errors="replace")
            kind = {"T": "傾斜", "R": "回転"}.get(p.name[:1].upper(), "")
            meta = seiban_flow.read_product_meta(text, kind=kind, motor_caps=caps)
        except Exception as e:
            rows.append([key[0], p.name, "読めない", str(e)])
            continue
        if meta.get("system") != "FANUC":
            continue
        meta["model"] = meta.get("model") or key[0]
        cand, used = kouho.candidates(ctls, rules, [meta])
        units = sorted({u for u, _a in cand}, key=int)
        tags = category(meta)
        flag = ""
        if not units:
            flag = "候補なし"
        elif len(units) >= 20:
            flag = "多すぎ(20台以上)"
        elif meta.get("voltage") == "200V" and any(
                seiban_flow.controller_voltage(c) == "400V" for c in ctls if str(c.unit) in units):
            flag = "200V品に400V号機"
        rows.append([meta.get("model"), p.name, meta.get("kind"), meta.get("motor"), meta.get("motor_no"),
                     meta.get("motor_det"), meta.get("capacity"), meta.get("capacity_src"), meta.get("voltage"),
                     "・".join(tags), len(units), " ".join(units), flag])
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["型式", "ファイル", "種類", "モーター", "図番", "検出器", "容量", "容量の出どころ", "電圧",
                    "分類", "候補の数", "候補の号機", "気になる所"])
        w.writerows(rows)
    print(f"書きました: {out}（{len(rows)}行）")
    from collections import Counter
    c = Counter(r[-1] for r in rows if len(r) == 13)
    print("気になる所の数:", dict(c))


if __name__ == "__main__":
    main(sys.argv)
