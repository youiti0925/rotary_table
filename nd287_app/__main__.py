# -*- coding: utf-8 -*-
"""エントリポイント

通信・保存先の設定は settings.json（設定画面から変更可）。
コマンドライン引数を指定した場合はそちらが優先される（settings.jsonは書き換えない）。

実行例:
    python -m nd287_app                    # 実機接続（設定: 既定はCOM自動検出、9600 8E1）
    python -m nd287_app --dummy            # 実機なしで画面確認
    python -m nd287_app --port COM3 --baud 19200 --parity N
    nd287_bunkatsu.exe --install [--quiet]  # このPCに入れる（配布セットの インストール.bat から）
    nd287_bunkatsu.exe --self-shots <フォルダ>   # 自分の画面を写して閉じる（練習の場所。self_shots.py）
    nd287_bunkatsu.exe --self-shots <フォルダ> --kata RTV-231   # 型式でさがす画面だけ写す（共有の製品データを読むだけ）
    nd287_bunkatsu.exe --self-shots <フォルダ> --kind   # 測定の種類（モーター／駆動装置／フルクロ）の選び方だけ写す
    nd287_bunkatsu.exe --self-shots <フォルダ> --tilt-art      # 傾斜と回転の絵の画面だけ写す
    nd287_bunkatsu.exe --self-shots <フォルダ> --normal        # 通常画面の知らせ・種類・かんたん作成（駆動装置）を写す
    nd287_bunkatsu.exe --self-shots <フォルダ> --work-standard # 作業標準（傾斜）の手順だけ写す
    nd287_bunkatsu.exe --self-shots <フォルダ> --tilt-center   # センタハイト用（±90°へ送る・起動のしかた・控え）の窓だけ写す
    nd287_bunkatsu.exe --self-shots <フォルダ> --version       # 入っている版だけ写す（版.png と 結果.txt。入れ替えの確かめ）
    nd287_bunkatsu.exe --self-shots <フォルダ> --two-units     # 同じ製品2台を続けて測る流れ（台数・制御装置・センタハイト）だけ写す
    nd287_bunkatsu.exe --cli-write plan|write|check|status ...   # 機械へ書く（画面なし。cli_write.py）
"""

import argparse
import sys

from .nd287 import ND287Device, DummyDevice
from .settings import load_settings


def main():
    # 配布セットの「インストール.bat」から: このPCに入れる（install.py。PowerShell は使わない）
    if "--install" in sys.argv[1:]:
        from .install import main as install_main
        sys.exit(install_main(sys.argv[1:]))
    # 機械へ書く、画面なしの固定の入口（cli_write.py。進み具合を1行ずつ出す）
    if "--cli-write" in sys.argv[1:]:
        from .cli_write import main as cli_main
        rest = [a for a in sys.argv[1:] if a != "--cli-write"]
        sys.exit(cli_main(rest))
    # 入れたアプリ自身に、自分の画面を写させる（self_shots.py。練習の場所で動く。本番を書かない・機械につながない）
    if "--self-shots" in sys.argv[1:]:
        i = sys.argv.index("--self-shots")
        out = sys.argv[i + 1] if len(sys.argv) > i + 1 else "画面の写真"
        from .practice import prepare
        from .settings import app_dir as _real_dir
        prepare(_real_dir())
        from .self_shots import run as shots_run
        kata = sys.argv[sys.argv.index("--kata") + 1] if "--kata" in sys.argv[1:-1] else None    # 型式でさがす画面だけ（本物の製品データを読むだけ）
        sys.exit(shots_run(out, load_settings(), kata=kata, kind="--kind" in sys.argv[1:], tilt_art="--tilt-art" in sys.argv[1:],
                           normal="--normal" in sys.argv[1:],
                           fix="--fix" in sys.argv[1:], scenes="--scenes" in sys.argv[1:], flows="--flows" in sys.argv[1:],
                           work_standard="--work-standard" in sys.argv[1:],
                           tilt_center="--tilt-center" in sys.argv[1:], two_units="--two-units" in sys.argv[1:],
                           version="--version" in sys.argv[1:]))
    practice = "--practice" in sys.argv[1:]
    if practice:                    # 練習モード: 本番の設定・マスタ・測定データ・機械を汚さない（practice.py）
        sys.argv = [a for a in sys.argv if a != "--practice"]
        from .practice import prepare
        from .settings import app_dir as _real_dir
        prepare(_real_dir())
    from . import crash_log         # 落ちたとき、どこで落ちたかを「記録\落ちた記録.txt」に残す
    crash_log.install()
    ap = argparse.ArgumentParser(description="ND287 分割測定アプリ")
    ap.add_argument(
        "--port",
        default=None,
        help="シリアルポート（auto=自動検出、COM3等で明示指定。省略時はsettings.json）",
    )
    ap.add_argument("--baud", type=int, default=None, help="ボーレート（省略時はsettings.json）")
    ap.add_argument(
        "--parity", default=None, choices=["N", "E", "O"], help="パリティ（省略時はsettings.json）"
    )
    ap.add_argument("--dummy", action="store_true", help="実機なしの疑似デバイスで起動")
    ap.add_argument("--wheel-pitch", type=float, default=10.0, help="ホイール: 何度ごとに取るか")
    ap.add_argument("--worm-pitch", type=float, default=0.5, help="ウォーム: 何度ごとに評価するか")
    ap.add_argument("--worm-range", type=float, default=5.0, help="ウォーム1回転ぶんの角度")
    ap.add_argument("--worm-start", type=float, default=0.0, help="ウォーム測定の開始角度")
    args = ap.parse_args()

    settings = load_settings()
    port = args.port or settings["port"]
    baud = args.baud or settings["baudrate"]
    parity = args.parity or settings["parity"]

    # 古い写し（Packages\…\LocalCache の下）から開いたときは、機械につながず知らせて終わる（stale_copy.py）
    from . import stale_copy
    stale = stale_copy.check()
    if stale:
        from .gui import show_stale_copy
        show_stale_copy(stale)
        sys.exit(2)

    device = DummyDevice() if (args.dummy or practice) else ND287Device(port, baud, parity, bytesize=settings.get("bytesize"), stopbits=settings.get("stopbits") or 1)

    from . import single_instance
    kind = "practice" if practice else ("dummy" if args.dummy else "main")
    if not single_instance.acquire(kind):             # もう動いている（起動の途中も含む）: その窓を前に出して、自分は終わる
        sys.exit(0)

    from .gui import run

    run(device, args.wheel_pitch, args.worm_pitch, args.worm_range, args.worm_start, settings)


if __name__ == "__main__":
    main()
