# -*- coding: utf-8 -*-
"""マスタだけを、共有へ合わせる（測定データ・写真・BASIC・控えには触らない）。アプリを閉じなくてよい。

使い方（会社PCで）:
  python tools\\マスタだけ共有へ送る.py            … 下見（読むだけ。共有にもこのPCにも何も書かない）。送られる行を1行ずつ出す
  python tools\\マスタだけ共有へ送る.py --send     … 下見と同じ中身を、アプリと同じ決まりで実際に送る
  python tools\\マスタだけ共有へ送る.py --only RTV-223,SC [--send]
        … 指定した型式,種類（先頭2列）の「共有に無い行」だけを共有へ足す。ほかの変更は送らない（このPCの控えの印も動かさない）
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
    """共有の今(before) → 送った後(after) で、増えた行・変わった行・消えた行。
    行を丸ごと数えて比べる（先頭3列が同じ行が複数ある表で、行を取り違えない。2026-12-25 下見が222行を「変える」と誤表示した）。
    先頭3列が同じ「消える行」と「足す行」の組は「変える」と見せる。"""
    from collections import Counter
    out = []
    A, Z = rows_of(name, before), rows_of(name, after)
    for sheet in sorted(set(A) | set(Z)):
        a = Counter(tuple(r) for r in A.get(sheet, []))
        z = Counter(tuple(r) for r in Z.get(sheet, []))
        gone, new = list((a - z).elements()), list((z - a).elements())
        tag = f"{name}{' / ' + sheet if sheet else ''}"
        for r in new:
            mate = next((g for g in gone if g[:3] == r[:3]), None)
            if mate is not None:
                gone.remove(mate)
                out.append(f"{tag}: 変える {','.join(mate)}  →  {','.join(r)}")
            else:
                out.append(f"{tag}: 足す  {','.join(r)}")
        for g in gone:
            out.append(f"{tag}: 消える {','.join(g)}")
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


def only_rows(name, S, L, prefixes):
    """共有の今(S)に、このPC(L)の行のうち 型式の列が prefixes に等しい（実際の表は型式の列に「RTV-223,SC」が丸ごと入っている。型式,種類の2列に分けた書き方も同じに扱う）、共有に無い行だけを足した中身。xlsx のみ。"""
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(S))
    Lr = SS._xlsx_rows(L)
    for title, rows in Lr.items():
        if title not in wb.sheetnames:
            continue
        ws = wb[title]
        have = {tuple("" if v is None else str(v) for v in r[:3]) for r in ws.iter_rows(values_only=True)}
        for r in rows[1:]:
            if (r[0] in prefixes or ",".join(r[:2]) in prefixes) and tuple(r[:3]) not in have:
                ws.append([SS._cellval(v) for v in r])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def send_only(app, root, name, prefixes, send):
    local, server = app / SS.MASTER_DIR / name, root / SS.MASTER_DIR / name
    L, S = SS._read(local), SS._read(server)
    if L is None or S is None or not name.lower().endswith(".xlsx"):
        print(f"{name}: このPCか共有に無い、またはxlsxではないので扱えません")
        return 1
    result = only_rows(name, S, L, set(prefixes))
    d = row_diff(name, S, result)
    print("\n送られる物（共有の今 → 送った後）:" if d else "\n送る物はありません（もう共有にあります）")
    for t in d:
        print("  " + t)
    if not send or not d:
        print("\n（下見だけ。何も書いていません。送るには --send）" if not send else "")
        return 0
    lock = SS.Lock(root / SS.MASTER_DIR)
    if not lock.acquire():
        print(f"ほかのPC（{lock.holder()}）が書き込み中です。あとでもう一度")
        return 1
    try:
        SS._backup_server(server, S)                          # 共有の前の中身を 共有の マスタ\控え に残す
        SS._write_atomic(server, result)
    finally:
        lock.release()
    SS.log(app, f"共有へ送った: {name}（{'・'.join(prefixes)} の行だけ。マスタだけを送る道具）")
    print(f"送りました: {len(d)} 行（ほかの変更は送っていません）")
    return 0


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default=str(Path(os.environ.get("LOCALAPPDATA", "")) / "ND287分割測定"))
    ap.add_argument("--root", default="")
    ap.add_argument("--send", action="store_true")
    ap.add_argument("--only", action="append", default=[], help='"型式,種類"（例 RTV-223,SC）。測定条件_種類別.xlsx のその行だけを足す')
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
    if a.only:
        return send_only(app, root, "測定条件_種類別.xlsx", a.only, a.send)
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
