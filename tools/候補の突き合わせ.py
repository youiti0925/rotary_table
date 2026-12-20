"""号機の候補を、GUI を開かずに出して、社内の表（生産課FANUC制御装置）の「駆動装置」欄と突き合わせる。

gui.py の _update_candidates_body（仮モーターでない場合）と同じ順で、同じ関数を呼ぶ。
読むだけ。機械にもファイルにも書かない。使い方:  python tools/候補の突き合わせ.py [マスタのCSV]
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nd287_app import cautions, controllers, motor_rules, seiban_flow, tokuchu  # noqa: E402


def candidates(ctls, rules, products, kind_rule_models=None):
    """products: [{"model","kind","motor","motor_no","motor_det","capacity","voltage","dd","table_cnc"}]（1〜2製品）。
    戻り値 (号機の一覧[(号機,軸)], 使った規則)。gui.py と同じ順に絞る。"""
    needs = [p.get("capacity") or "" for p in products]
    vs = {p.get("voltage") for p in products if p.get("voltage")}
    voltage = vs.pop() if len(vs) == 1 else ""
    cand = seiban_flow.capable_controllers(ctls, needs, voltage)
    tcnc = {p.get("table_cnc") for p in products if p.get("dd") and p.get("table_cnc")}
    if len(tcnc) == 1 and not any(seiban_flow.is_dis_b(p.get("motor", "")) for p in products):
        tc = tcnc.pop()
        narrowed = [(c, a) for c, a in cand if tokuchu.cnc_matches(tc, getattr(c, "cnc", ""))]
        if narrowed:
            cand = narrowed
    cand, used = motor_rules.apply(cand, [p.get("motor", "") for p in products], rules,
                                   product_models=[p.get("model", "") for p in products], voltage=voltage)
    if any(cautions.battery_less_state(p.get("motor_no", ""), p.get("motor_det", ""))[0] for p in products):
        cand, _ = seiban_flow.only_battery_less(cand, ctls, [p.get("model", "") for p in products],
                                                next((p.get("voltage", "") for p in products if p.get("voltage")), ""))
    if any(cautions.brake_state(p.get("motor_no", ""), p.get("motor", ""))[0] == "yes" for p in products):
        cand, _ = seiban_flow.only_brake_release(cand, ctls)
    if any(seiban_flow.is_dis_b(p.get("motor", "")) for p in products):
        cand = seiban_flow.only_dis_b(cand, next((p.get("voltage", "") for p in products if p.get("voltage")), ""))
    cand = [ca for ca in cand if seiban_flow.only_model_ok(ca[0], [p.get("model", "") for p in products])]
    return [(str(c.unit), "".join(a)) for c, a in cand], used


# 表（生産課FANUC制御装置 2025.12.1 の「D.D.モーター仕様」）の行。駆動装置欄の号機が正解。
# table_cnc は特注Excelの見出しの機種名（未確認の物は空＝絞らない）。
TABLE = [
    ("RTT-112 回転 Dis60/400 40A", dict(model="RTT-112", kind="回転", motor="Dis 60/400", capacity="40A", voltage="200V", dd=True), "18 22 23 31"),
    ("RTT-112 傾斜 Dis150/300 80A", dict(model="RTT-112", kind="傾斜", motor="Dis 150/300", capacity="80A", voltage="200V", dd=True), "18 22 23 31"),
    ("RTT-113 回転 Dis70/300 40A", dict(model="RTT-113", kind="回転", motor="Dis 70/300", capacity="40A", voltage="200V", dd=True), "18 22 23 31"),
    ("RTT-113 傾斜 Dis150/300 80A", dict(model="RTT-113", kind="傾斜", motor="Dis 150/300", capacity="80A", voltage="200V", dd=True), "18 22 23 31"),
    ("RTT-210 回転 TSUDA-01 160A", dict(model="RTT-210", kind="回転", motor="TSUDA-01", capacity="160A", voltage="200V", dd=True), "18 20 21 22 23 31"),
    ("RTT-311 回転 TSUDA-02 40A", dict(model="RTT-311", kind="回転", motor="TSUDA-02", capacity="40A", voltage="200V", dd=True), "18 22 23 29"),
    ("RTT-219 回転 Dis80/400HV-B 400V 40A", dict(model="RTT-219", kind="回転", motor="Dis80/400HV-B", capacity="40A", voltage="400V", dd=True, table_cnc="0i-D"), "27 28 32"),
    ("RTT-219 傾斜 αis12/4000HV-B 400V 80A", dict(model="RTT-219", kind="傾斜", motor="αis12/4000HV-B", capacity="80A", voltage="400V"), "27 28 32"),
    ("RTT-219 傾斜(容量不明)", dict(model="RTT-219", kind="傾斜", motor="αis12/4000HV-B", capacity="", voltage="400V"), "27 28 32"),
    ("RTT-465 回転 Dis200/150 400V 40A", dict(model="RTT-465", kind="回転", motor="Dis200/150", capacity="40A", voltage="400V", dd=True), "27 28 33 34"),
    ("RTT-465 傾斜 Dis1000/200 400V 180A", dict(model="RTT-465", kind="傾斜", motor="Dis1000/200", capacity="180A", voltage="400V", dd=True), "33 34"),
    ("RTT-465 傾斜 Dis1000/200 200V 160A", dict(model="RTT-465", kind="傾斜", motor="Dis1000/200", capacity="160A", voltage="200V", dd=True), "18 20 21 22"),
    ("RTH-428 回転 Dis200/150 400V 40A", dict(model="RTH-428", kind="回転", motor="Dis200/150", capacity="40A", voltage="400V", dd=True), "27 28"),
]


def main(argv):
    path = argv[1] if len(argv) > 1 else str(ROOT / "マスタ" / "制御装置マスタ.csv")
    ctls = controllers.load_controllers(path)
    rules = motor_rules.load_rules(str(ROOT / "マスタ" / "モーター規則.csv"))
    print(f"号機 {len(ctls)}台を読みました: {path}")
    bad = 0
    for name, meta, want in TABLE:
        got, used = candidates(ctls, rules, [meta])
        got_units = sorted({u for u, _a in got}, key=lambda x: int(x))
        want_units = sorted(want.split(), key=int)
        ok = got_units == want_units
        bad += (not ok)
        print(("OK  " if ok else "NG  ") + name)
        if not ok:
            print("     アプリ:", " ".join(got_units) or "(なし)", "／表:", " ".join(want_units),
                  "／足りない:", " ".join(sorted(set(want_units) - set(got_units), key=int)) or "-",
                  "／多い:", " ".join(sorted(set(got_units) - set(want_units), key=int)) or "-")
    print(f"食い違い {bad} / {len(TABLE)}")


if __name__ == "__main__":
    main(sys.argv)
