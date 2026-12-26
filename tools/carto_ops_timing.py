"""CARTO の操作ごとの秒を測る。測定は始めない・保存しない・機械に触らない。
CARTO を測定の画面（ホーム）にして、ND287 の通しが動いていない時だけ使う。
  python -m tools.carto_ops_timing
やること: 下の段の押し替え／「データ設定→Targets」を開く／欄に別の値を入れて元の値へ戻す（各欄の入れ直しの秒）／押し替えて戻す。
入れた値は最後に必ず元へ戻し、読み戻して一致を確かめる。"""
import sys
import time

from nd287_app import carto_run as R
from nd287_app import carto_uia as U


def timed(label, fn, out):
    t = time.monotonic()
    r = fn()
    out.append((label, time.monotonic() - t))
    return r


def main():
    cap = R.Capture()
    s = cap.status()
    state = s.get("state", "")
    print("状態:", state or "表示なし", "／", s.get("message", ""))
    if any(w in state for w in ("実行中", "測定中", "待っています")) and "テストを" not in state:
        print("CARTO が測定中の可能性があるので、何もしません")
        return 2
    names = [(e.auto_id, e.name) for e in cap.w.elements()]
    if not any(a == "データ設定" for a, _n in names):
        print("CARTO が測定の画面（ホーム）ではないようです。いま見える部品（読むだけ）:")
        for a, n in names:
            print(f"  [{a}] {n}")
        return 4
    out = []
    timed("画面を1回読む", cap.status, out)
    timed("段「データ設定」を押す", lambda: cap.step("データ設定"), out)
    timed("「Targets」を開く", lambda: cap.tab("Targets"), out)
    els = cap.w.elements()
    box = next((e for e in els if e.auto_id == "TestTargetsView_NumberOfRunsTextBox"), None)
    if box is None:
        print("実行回数の欄が見つかりません")
        return 3
    left, _t, right, _b = box.rect()
    x = (left + right) // 2
    for label in ("最初のターゲット", "間隔", "オーバーラン"):
        lab = next((e for e in els if e.name == label and e.control_type == U.TEXT), None)
        if lab is None:
            print("欄が見つかりません:", label)
            continue
        l, t, r, b = lab.rect()
        y = (t + b) // 2
        field = U.field_at(els, x, y)
        old = field.value() if field is not None else None
        if old is None:
            print("値が読めない欄は飛ばします:", label)
            continue
        new = "1" if old.strip() != "1" else "2"
        timed(f"「{label}」に別の値を入れる", lambda: cap._type(x, y, new, field, label), out)
        timed(f"「{label}」を元の値へ戻す", lambda: cap._type(x, y, old, field, label), out)
        back = field.value()
        print(f"{label}: 元 {old!r} → 戻し後 {back!r}", "一致" if U.same_value(old, back) else "★不一致")
    timed("段「データ取得」を押す", lambda: cap.step("データ取得"), out)
    cap.release()
    for label, sec in out:
        print(f"{sec:6.2f} 秒  {label}")
    print(f"合計 {sum(s for _l, s in out):.1f} 秒")
    print(R.ops_summary(12))
    return 0


if __name__ == "__main__":
    sys.exit(main())
