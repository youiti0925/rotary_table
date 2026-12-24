# -*- coding: utf-8 -*-
"""共有マスタを「合わせる前」に、何が起きるかだけを出す（読むだけ。どちらのファイルも・状態も書き換えない）。

使い方（会社PCで）: python tools\共有マスタ合わせの下見.py [アプリの場所] [共有の場所]
- アプリの場所の既定: %LOCALAPPDATA%\\ND287分割測定（settings.json があれば共有の場所もそこから読む）
- 1ファイルごとに、shared_sync と同じ決まりで 次のどれになるかを出す:
    変更なし / 共有の新しい物がこのPCへ来る / このPCの直しが共有へ行く /
    両方で直した→行ごとに合わせる（同じ欄を両方で直していれば、その行を出す）/ 合わせられない→共有を正にしてこのPCの物は共有の控えへ
- 共有の物が新しい登録を持っていて、このPCの古い物で上書きされる欄が無いかを見るためのもの（shared_enabled を戻す前に走らせる）。
"""
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from nd287_app import shared_sync as SS  # noqa: E402


def main(argv):
    app = Path(argv[1]) if len(argv) > 1 else Path(os.environ.get("LOCALAPPDATA", "")) / "ND287分割測定"
    st = {}
    try:
        st = json.loads((app / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    root = Path(argv[2]) if len(argv) > 2 else SS.root_of(st) if st else None
    if root is None:
        print("共有の場所が分かりません。第2引数で渡してください")
        return 2
    local, server = app / SS.MASTER_DIR, Path(root) / SS.MASTER_DIR
    base = local / SS.BASE_DIR_NAME
    state = SS.load_state(app)
    known = state.get("masters", {})
    print(f"アプリ: {app}\n共有: {server}\n（読むだけ。何も書きません）\n")
    if not server.is_dir():
        print("共有のマスタの場所に届きません")
        return 1
    risky = 0
    for n in sorted(SS._list_files(local) | SS._list_files(server)):
        L, B, S = SS._read(local / n), SS._read(base / n), SS._read(server / n)
        sst = SS._stat(server / n)
        if S is None:
            print(f"- {n}: 共有に無い" + ("（このPCの物を送る）" if L is not None else ""))
            continue
        if B is None:
            same = "同じ" if L == S else "違う（共有を正にして、このPCの物は マスタ\\控え へ）"
            print(f"- {n}: このPCで初めて合わせる。共有と {same}")
            risky += 0 if L == S or L is None else 1
            continue
        local_changed = L is not None and L != B
        server_changed = known.get(n) != sst
        if not local_changed:
            print(f"- {n}: " + ("共有の新しい物がこのPCへ来る" if (L is None or server_changed) and S != L else "変更なし"))
            continue
        if S == B:
            print(f"- {n}: このPCの直しが共有へ行く（共有は前のまま）")
            continue
        if S == L:
            print(f"- {n}: 同じ中身（印だけ更新）")
            continue
        try:
            _res, notes = SS.merge(n, B, L, S)
            print(f"- {n}: 両方で直した → 行ごとに合わせる" + ("" if not notes else f"（気になる所 {len(notes)} 件）"))
            for t in notes:
                print(f"    ! {t}")
            risky += len(notes)
        except SS.MergeError as e:
            print(f"- {n}: 合わせられない（{e}）→ 共有を正にして、このPCの物は共有の控えへ")
            risky += 1
    print(f"\n気になる所: {risky} 件" + ("（0件なら、新しい登録が古い物で上書きされる所はありません）" if not risky else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
