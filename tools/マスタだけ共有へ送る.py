# -*- coding: utf-8 -*-
"""マスタだけを、共有へ合わせる（測定データ・写真・BASIC・控えには触らない）。アプリを閉じなくてよい。

使い方（会社PCで）:
  python tools\\マスタだけ共有へ送る.py            … 下見（読むだけ。共有にもこのPCにも何も書かない）。送られる行を1行ずつ出す
  python tools\\マスタだけ共有へ送る.py --send     … 下見と同じ中身を、アプリと同じ決まりで実際に送る
オプション: --app <アプリの場所>（既定 %LOCALAPPDATA%\\ND287分割測定） --root <共有の場所>
送る時の決まりはアプリと同じ（札 → 共有の前の中身を 共有の マスタ\\控え に残す → このPCで変えた行・欄だけを共有の今のファイルへ）。
"""
import argparse
import io
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nd287_app import shared_sync as SS  # noqa: E402


def rows_of(name, data):
    """{シート名: 行の並び}。csv は {"": 行の並び}"""
    if data is None:
        return {}
    if name.lower().endswith(".xlsx"):
        return SS._xlsx_rows(data)
    import csv
    for enc in ("utf-8-sig", "cp932"):
        try:
            return {"": [list(r) for r in csv.reader(io.StringIO(data.decode(enc)))]}
        except UnicodeDecodeError:
            continue
    return {}


def row_diff(name, before, after):
    """共有の今(before) → 送った後(after) で、増えた行・変わった行・消えた行（先頭3列で見分ける）。"""
    out = []
    A, Z = rows_of(name, before), rows_of(name, after)
    for sheet in sorted(set(A) | set(Z)):
        a = [tuple(r) for r in A.get(sheet, [])]
        z = [tuple(r) for r in Z.get(sheet, [])]
        key = lambda r: r[:3]
        amap, zmap = {key(r): r for r in a}, {key(r): r for r in z}
        tag = f"{name}{' / ' + sheet if sheet else ''}"
        for r in z:
            if key(r) not in amap:
                out.append(f"{tag}: 足す  {','.join(r)}")
            elif amap[key(r)] != r:
                out.append(f"{tag}: 変える {','.join(amap[key(r)])}  →  {','.join(r)}")
        for r in a:
            if key(r) not in zmap:
                out.append(f"{tag}: 消える {','.join(r)}")
    return out


def preview(app, root):
    local, server = app / SS.MASTER_DIR, root / SS.MASTER_DIR
    base = local / SS.BASE_DIR_NAME
    known = SS.load_state(app).get("masters", {})
    lines = []
    for n in sorted(SS._list_files(local) | SS._list_files(server)):
        L, B, S = SS._read(local / n), SS._read(base / n), SS._read(server / n)
        if S is None:
            lines.append(f"{n}: 共有に無い" + ("（このPCの物を丸ごと送る）" if L is not None else ""))
            continue
        if B is None or L is None or L == B:
            continue                                            # このPCの直しは無い（共有から来る物は送る側ではない）
        if S == L:
            continue
        if S == B:
            result = L
        else:
            try:
                result, _ = SS.merge(n, B, L, S)
            except SS.MergeError as e:
                lines.append(f"{n}: 合わせられない（{e}）→ 共有を正にしてこのPCの物は共有の控えへ")
                continue
        d = row_diff(n, S, result)
        lines += d or [f"{n}: 行の違いは見つからない（書式だけ？）"]
    return lines


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default=str(Path(os.environ.get("LOCALAPPDATA", "")) / "ND287分割測定"))
    ap.add_argument("--root", default="")
    ap.add_argument("--send", action="store_true")
    a = ap.parse_args(argv[1:])
    app = Path(a.app)
    try:
        st = json.loads((app / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    root = Path(a.root) if a.root else SS.root_of(st)
    print(f"アプリ: {app}\n共有: {root}")
    if not SS.reachable(root, 5):
        print("共有につながりません")
        return 1
    state = SS.load_state(app)
    print("共有サーバーの状態.json の最後に合わせた時刻:", state.get("last_ok", "（無い）"))
    lines = preview(app, root)
    print("\n送られる物（共有の今 → 送った後）:" if lines else "\n送る物はありません")
    for t in lines:
        print("  " + t)
    if not a.send:
        print("\n（下見だけ。何も書いていません。送るには --send）")
        return 0
    rep = SS.Report()
    rep.connected = True
    SS.sync_masters(app / SS.MASTER_DIR, root / SS.MASTER_DIR, state, rep, app_dir=app)
    SS.save_state(app, state)
    for n in rep.uploaded:
        SS.log(app, f"共有へ送った: {n}（マスタだけを送る道具）")
    for n, why in rep.pending:
        SS.log(app, f"送れていない: {n}（{why}）")
    print("\n送った:", "・".join(rep.uploaded) or "なし")
    for n, why in rep.pending:
        print(f"送れていない: {n}（{why}）")
    for t in rep.notes:
        print("気になる所:", t)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
