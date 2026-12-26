# -*- coding: utf-8 -*-
"""アプリ設定の保存・読み込み（settings.json）

設定ファイルはアプリ本体と同じフォルダに置く（exe化時はexeの隣）。
"""

import copy
import json
import os
import threading
import time
import sys
from pathlib import Path

DEFAULTS = dict(
    port="auto",       # "auto" = COMポート自動検出、または "COM3" 等の明示指定
    baudrate=4800,
    parity="E",        # N / E / O
    bytesize=8,        # データビット 7 / 8
    stopbits=1,        # 停止ビット 1 / 2
    # 接続プロファイル: X32(USB直結) と X31(変換器経由) で別の設定を保持し、
    # 画面の接続先プルダウンで切り替える。X31/X32 は同じND287に別配線で繋ぐので、
    # ND287本体の出力(INSTALLATION SETUP)に合わせた 4800 8E1 を初期値にする
    # （実機確認済み。ポートはautoで自動検出、7bit偶数パリティは受信側で吸収する）。
    active_profile="X32",
    profiles=dict(
        X32=dict(port="auto", baudrate=4800, parity="E", bytesize=8, stopbits=1),
        X31=dict(port="auto", baudrate=4800, parity="E", bytesize=8, stopbits=1),
    ),
    save_root="測定データ",  # セーブ先ルート（相対ならアプリフォルダ基準）
    # 旧形式(.BS)の保存先。空にすると.BSを書かない。
    # 検査表システムが読むフォルダに <機番>.BS で保存される
    bs_save_root=r"K:\工機部内\共用\システム\検査表\データ",
    # 型式マスタ（相対ならアプリフォルダ基準）
    conditions_csv=r"マスタ/測定条件.csv",
    judgement_csv=r"マスタ/合否判定.csv",
    # ユーザー登録の測定条件（アプリから登録/編集。回転と傾斜を別ファイルに分離）
    user_rotary_csv=r"マスタ/ユーザー回転条件.csv",
    user_tilt_csv=r"マスタ/ユーザー傾斜条件.csv",
    # 再現性の条件（型式ごと。回転・傾斜を別ファイルに分離）
    user_rotary_repeat_csv=r"マスタ/ユーザー回転再現条件.csv",
    user_tilt_repeat_csv=r"マスタ/ユーザー傾斜再現条件.csv",
    # 過去データ閲覧・分析の既定件数（重いので少なめ。必要なら画面で増やす）
    recent_count=5,
    easy_rapid_g14_trusted=False,   # はじめてモード: 早送りを PMC の G0014 から読んで自動で次へ進めてよいか。実機（23号機）でつまみ 25%・100% の値を確かめるまで False（見せるだけ）
    easy_sound=True,            # はじめてモード: 音で知らせる（測り終わり・止まった・値が来ない・自動で次へ）。False で切る
    # 画面のテーマ（見た目）。themes.THEME_NAMES の名前。"システム"=OS既定
    ui_theme="ネイビー・コーポレート",
    # 画面の基準文字サイズ[pt]（5〜22）。初めの値は12（設定が無い・読めない時だけ。選んだ値はそのまま使う）
    ui_font_pt=12,
    # 結果表に ホイール/ウォーム単品のバックラッシも出すか（既定は総合のみ）
    show_component_backlash=False,
    # P補正（ピッチエラー補正表）の既定値
    p_interval=100000,   # 補正間隔（0.0001°単位。100000=10°）
    p_unit=0.001,        # 補正単位[°]
    # SwitchBot（測定温度の自動取得＝温湿度計のID / 自動測定＝Botで機械の
    # 起動ボタンを物理押し）。トークン等はSwitchBotアプリの開発者向け
    # オプションから取得して設定する
    switchbot_token="",
    switchbot_secret="",
    switchbot_device="",        # 温湿度計 or Bot のデバイスID（クラウドAPI用）
    switchbot_use_ble=False,    # True: PCのBluetoothからBotを直接操作（ハブ不要）
    switchbot_ble_mac="",
    switchbot_ble_password="",
    switchbot_patterns={
        "1回押し": [0.0],
        "2回押し（5秒間隔）": [5.0, 0.0],
        "2回押し（3秒間隔）": [3.0, 0.0],
        "3回押し（3秒間隔）": [3.0, 3.0, 0.0],
    },
    switchbot_roles={},          # 用途別のボット {"cnc_on": {"mac":..,"password":..}, "cnc_off":.., "xr20_on":..}
    switchbot_pattern_name="1回押し",
    power_bot_mode="two",        # 電源の入れ直しのボット: "two"=切る用と入れる用の2個 / "one"=入り切り兼用の1個（用途 cnc_power）
    g10_switch_enabled=False,    # G10でフル⇔セミを自動で切り替える流れ。初めは無効。「実機の確かめ」が通った号機だけで使える（switch_trial.auto_allowed）
    auto_start_method="switchbot",   # 自動測定の起動: "switchbot"（ボットがボタンを押す）/ "focas"（サイクルスタートの信号・実機未確認）
    switchbot_dry_run=False,     # True: 空打ち（実際には押さずにリハーサル）
    # 自動測定（XR20監視ツールの状態機械を移植）:
    # 取込開始→SwitchBotで機械起動→完了→傾き/精度判定→NGなら自動で再測定
    auto_max_retries=2,            # 傾きNG時の自動再測定の上限回数
    auto_max_precision_retries=1,  # 精度NG（単一/隣接規格超え）時の上限回数
    auto_wait_before_press=1.0,  # 取込開始からSwitchBot押下までの待ち[秒]
    # 生データ編集（管理者モード）のパスワード
    admin_password="0925",
    # FANUC測定プログラム生成
    # 割出軸のアドレス。うちの軸は X/Y/Z/A/B/C（制御装置側はパラメータ1020で決まる）。
    # 現在の実機はZ。Xも正規の軸名で、G04 X…（ドゥエル）と同じ文字でも問題ない
    # （FANUCは G04 のブロック内の X を時間として読む。現場の実物サブプロも同じ形）。
    fanuc_axis="Z",
    fanuc_preswing=10.0,        # 測定点の前振り量[°]（バックラッシュ消し）
    fanuc_reset_swing=10.0,     # カウンターリセットの振り量[°]（前振りとは別に設定可）
    fanuc_swing_dwell_sec=1.0,  # 振り後のドゥエル[秒]（バックラッシュ消し後・測定無関係＝小さめ）
    fanuc_dwell_sec=1.0,        # 測定ドゥエル[秒]（測定点で静止・読取前。G04 X… 1.0〜5.0）
    fanuc_mcode="M80",          # 完了信号Mコード（カウンターへ送る）
    fanuc_use_subprogram=True,  # True: 再現をサブプロ / False: 1本に展開
    # 測定プログラムの番号はアプリ専用の O7900 番台（2026-12-05 利用者が決めた）。
    # O0100・O1000 は手で作ったプログラムに使っている機械が多い。O8000〜O9999 は保護領域で転送が弾かれることがある。
    # O7600〜O7999 は 21・23・29号機で空いていた。設定で変えられる
    fanuc_main_number=7900,       # 分割（1本にまとめるときはその1本）。再現は次の番号 7901
    fanuc_rep_sub_number=7910,    # 再現のサブ
    wizard_prog_choice="one",   # かんたん作成 段④の前回の分け方（one/two/division/repeat）
    fanuc_return_to_start=True,
    fanuc_counter_reset=True,   # 先頭にカウンターリセット（M00）を入れる
    easy_work_standard=True,    # はじめてモード: 傾斜を測るとき、社内の作業標準（クレードルタイプ傾斜作業手順）の準備・記入・片付けの手順を出す
    # クランプ分割: 各測定点でクランプ→読取→アンクランプ（軸ロックして測る）
    fanuc_clamp_enabled=False,
    fanuc_clamp_mcode="M10",      # クランプ信号Mコード（軸ごとに決まる。例 4軸 M10）
    fanuc_unclamp_mcode="M11",    # アンクランプ信号Mコード（例 4軸 M11）
    fanuc_clamp_dwell_sec=1.0,    # クランプ信号後のドゥエル[秒]（すぐ締まらないので待つ）
    fanuc_unclamp_dwell_sec=1.0,  # アンクランプ信号後のドゥエル[秒]（次の動き前の緩み待ち）
    # 測定プログラムの機械への送信（カード不要・LAN）。"folder"=共有フォルダ / "ftp"
    nc_send_method="folder",
    nc_eob="\n\r\r",             # ブロック区切り。既定は実機の出力と同じ LF CR CR
    nc_send_folder="",   # 共有フォルダのパス（例 \\<機械IP>\nc や Z:\NC）
    nc_ftp_host="",      # 機械のIPアドレス（FTP方式）
    nc_ftp_port=21,
    nc_ftp_user="",
    nc_ftp_password="",
    nc_ftp_dir="",       # アップロード先ディレクトリ（空=ルート）
    nc_ftp_passive=True,
    # FANUCパラメータの製品ごとの変更（差分）。紙のパラメータ表をCSV化したもの
    # （列: 型式,番号,軸,変更値,メモ）。型式を選ぶと該当製品の変更だけを出力する。
    param_change_csv=r"マスタ/パラメータ変更表.csv",
    param_master_backup="",   # 任意: マスタ/バックアップ（旧値表示用、機種のバックアップ）
    param_master_prm="",      # FANUC: 直接指定するBASIC .prm（フォルダ運用なら空でOK）
    # 共有サーバ運用: BASIC(制御装置の基本パラメータ)と、Seiban対応の製品データの置き場所
    param_basic_dir="",       # BASIC(.PRM)を置くフォルダ（例 \\server\param\BASIC）
    # Seibanごとの製品データ（T/R<受注伝票番号>.prm）の置き場所。会社の共有サーバ（2026-11-24 利用者から）。
    # \\svn03\… の形で入れる（PC によって K: などの割り当てが違っても届く）
    param_product_dir=r"\\svn03\文書共有\工機部内\共用\システム\パラメータ表\data",
    param_custom_dir="",      # 特注パラ(Excel)の置き場（MKPRMで作れない=DD等。系列別フォルダ）
    param_custom_index_csv=r"マスタ/特注パラ索引.csv",  # 旧い索引（読まない。残すだけ）
    param_custom_index_json=r"マスタ/特注パラ索引2.json",  # 特注パラの索引（1ファイル＝1製品。起動後に変わったファイルだけ読み直す）
    param_out_folder="",      # 確認表・差分ファイルの出力先（カードのドライブ or LAN共有）
    # 機械へ渡すパラメータファイルの拡張子。実機が自分で出力するのが .DAT で、
    # そちらは読み込めることを確認済み（.prm は読めなかった）。
    param_out_ext=".DAT",
    # 一括作成で出す測定プログラムの拡張子
    nc_out_ext=".NC",
    # 制御装置マスタ（号機・CNC・軸ごとの容量等）。必要容量で制御装置を絞り込むのに使う
    controller_master_csv=r"マスタ/制御装置マスタ.csv",
    kind_conditions_xlsx=r"マスタ/測定条件_種類別.xlsx",   # 測定条件の種類別（セミ・モーター／セミ・駆動装置／フル）と測る予定
    motor_rules_csv=r"マスタ/モーター規則.csv",
    # 共有サーバー（2026-12-08 利用者の決定。shared_sync.py）: 配布セット・みんなのマスタ・測定データの置き場所。
    # マスタは共有が正（起動時と1分ごとに写す）。このPCで直したものは、つながったときに送る。新しい版があれば下に「入れ直す」
    shared_enabled=True,
    shared_root=r"\\svn03\文書共有\工機部内\作業\生産\4344清水\分割測定管理",
    last_param_job=None,              # かんたん作成で最後に機械へ入れた製品（swap_go.py。フルクロのあとの入れ替えに使う）
    efficiency_mode=False,            # 効率モード: 非常停止なしで書く事などを通常画面に出す（no_estop.py）。はじめてモードには出さない
    param_write_detach_axes="",       # param_write_estop=detached_only のとき、取り外しでなければ書けない軸の文字（例 "X"。複数はカンマ）
    param_write_estop="estop_only",   # パラメータを書くときの非常停止: estop_only（既定。社内の手順）/ released_only / either / detached_only
    # モーター→容量 対応表（例外の上書き用）。通常は容量をモーター型式の番手から標準組合せで
    # 自動判定する（αiS2/4→20A, 8/12→40A, 22/30→80A, 40/50→160A）。標準と違うアンプを
    # 使う場合だけ、この表に型式/番号/2020を書いて容量を上書きする。
    motor_capacity_csv=r"マスタ/モーター容量マスタ.csv",
    # クローズドループ判定（DB表示用）。既定は FANUC 1815 #1(OPTx=別置検出器)=1 → フルクロ、
    # 0 → セミクロ。機種でビット/番号が違うことがあるので変更可（生値表示と併用し人が確認）。
    closed_loop_number="1815",
    closed_loop_bit=1,
    closed_loop_full=1,
    # 作成時オプション: モーター番号変更時にデジタルサーボを再初期化するための
    # DGPRビット（FANUC: 2000 #1 を 0 にする→電源再投入で自動的に1へ）と、
    # 「原点確立」ON/OFF するパラメータ・ビット（既定 1815 の #5 APZ=原点確立済み）。
    # ★機種でビットが違う場合があるので変更可。作成前プレビューで旧→新を必ず確認する。
    motor_zero_param="2000",
    motor_zero_bit=1,            # DGPR（B-65270 で確認）
    origin_param="1815",
    origin_bit=5,
    # 出荷するファイルで0にしておく項目（実機で「ゼロで大丈夫」と確認）。
    # 1850 グリッドシフト / 1851 バックラッシ補正量 / 1852 早送り時バックラッシ。
    # いずれも機械個体の実測値なので、前の機械の値を持ち込まない。
    zero_individual=True,
    zero_individual_params=["1850", "1851", "1852"],
    # 客先パラメータのソフトリミット（1320 ＋側 / 1321 −側）をどうするか。
    # 検査では入れたくないことがあるので作成画面で選ぶ。ここは画面の初期値。
    #   apply=客先どおり入れる / skip=入れない(BASICのまま) / disable=無効化(-1/+1)
    soft_limit_mode="apply",
    soft_limit_params=["1320", "1321"],
    # 出力ファイル名に 型式・軸・傾斜/回転 を付ける（T50013078_RTT-135_Z-TILT.DAT）。
    # 制御装置側で名前が長すぎて困るときは false で <頭文字><Seiban> だけに戻せる。
    param_name_detail=True,
    # サーボアンプ容量 → N2165(アンプ最大電流) の対応（BASICと号機マスタの照合用）
    amp_current_map={"20A": "25", "40A": "45", "80A": "85", "160A": "165"},
    # パラメータ作成ログ（追記式の厳密な履歴）。作成のたびに1行追記する。
    param_log_csv=r"マスタ/パラメータ作成ログ.csv",
    # FANUCアラーム検索: 内蔵辞書に追加で読むユーザー/メーカー固有CSV（任意）
    fanuc_alarm_csv=r"マスタ/FANUCアラーム.csv",
    # アプリ内FTPサーバー（カード無しで制御装置にファイルを取りに来させる）。
    # FANUCの組込みイーサネットの「FTP転送」は制御装置がPCへ取りに行く作りなので、
    # PC側にサーバーが要る。ダイアログを開いている間だけ動く（閉じると止まる）。
    # FTP（機械へのFTP送信・アプリ内FTPサーバー）を画面に出すか。
    # 機械とのやり取りは FOCAS に決めたので既定は隠す（2026-11-23 利用者の決定）。
    # 機能は消していないので、true にすれば元どおり出る。
    show_ftp=False,
    ftp_root="",                 # 機械に見せるフォルダ（空なら出力先を初期値に使う）
    ftp_user="cnc",
    ftp_password="cnc",
    ftp_port=21,
    ftp_list_style="unix",       # 一覧の形。出ないときは "dos"
    # FOCAS（PCから機械を直接読み書きする FANUC の仕組み）。32bit Python の別プロセス
    # （ヘルパー）で動かす。段1〜3では読む・控えるだけ。書込に関する値は段4以降で使う。
    focas_python32="",           # 32bit Python の場所（空なら既定の場所を探す）
    focas_dll_dir="",            # Fwlib32.dll のフォルダ（空なら SERVO GUIDE → SysWOW64）
    focas_helper_path="",        # focas_helper.py の場所（空なら exe の隣 → パッケージのフォルダ）
    # 自動でつなぐ（focas_find）。auto_connect: FOCAS の画面を開いたら自動でつなぐ。
    # auto_find: 入れた IP に居なければ同じ LAN の中を探す／アプリの下に「機械が見えます」を出す。
    focas_auto_connect=True,
    focas_auto_find=True,
    # 台帳: 機械ごとの番号（CNC ID）→ 人が選んだ号機・最後の IP。次から号機を CNC ID で引く
    focas_registry_csv=r"マスタ/FOCAS機械台帳.csv",
    focas_host="192.168.1.1",
    focas_unit_by_host={},       # CNC ID が読めない機械だけ。人が決めた {"IP": "号機"}（例 {"192.168.1.1": "18"}）。この IP なら CNC ID の代わりに「号機N@IP」で機械を確かめる
    focas_port=8193,
    focas_timeout=10,            # 接続の時間切れ[秒]
    param_history_on_save=True,  # 測定を保存したとき、機械のパラメータ全部を読んで「パラメータ履歴」に残す（読むだけ）
    focas_backup_dir="機械バックアップ",  # 控えの置き場所（BASIC・製品データのフォルダの中は不可）
    carto_measure_feed=600.0,              # CARTOで通し測定: 傾斜の測定中の送り[°/分]（216〜1200）
    background_search=True,                # 起動中に裏で共有サーバー・検査記録・製品データを調べる（False か環境変数 ND287_NO_BACKGROUND=1 で止める）。12-21 会社PCで裏の検索3本が重なって落ちた
    carto_jog_wait=300.0,                  # ジョグで XR20 を光に合わせる待ち上限[秒]。ゆうさん 12-21「ジョグの記録が溜まって効率よく合わせられるまで300秒は要る」
    carto_dwell=4.0,                       # 同: 測定点の停止[秒]（2.2〜8）。ゆうさん 12-22「取得0.5秒でドゥエル4秒」
    carto_big_dwell=6.0,                   # 同: 前の点から carto_big_deg 以上動いた後の停止[秒]。ゆうさん 12-22「失敗率下がる」
    carto_big_deg=30.0,                    # 同: 「大きく動いた」と見る角度[°]
    carto_wait="split",                    # 同: 段の間の待ち方 "split"=プログラムを分ける(C・既定。2026-12-23 ゆうさん)／"dwell"=決めた秒数待つ(A)。
                                           # 前の名前 carto_switch_mode は読まない（人が選んだ A か、既定のまま残った A か見分けられないため）
    carto_m00_result={},                   # 同: 号機(CNC ID)ごとの「Bが効いたか」
    carto_jog_memory={},                   # 同: XR20 のジョグの向きと動く量（直近）。次に最初に使う
    carto_switch_dwell=150.0,              # 同: 区切り（ホイール→ウォーム→再現）の切り替えの停止[秒]（60〜300）。実測は 条件入れ→開始待ち 60〜66 秒＋停止の検出 10 秒＋保存
    carto_settle=0.5,                      # 同: CARTO の安定時間[秒]（0.3〜2.0）。測定点の停止はこれ+3秒
    carto_tolerance=0.0,                   # 同: CARTO の公差[°]。0 は自動（刻みの2割。0.001〜0.5）
    carto_stability=0.001,                 # 同: CARTO の安定範囲[°]（0.0001〜0.1）
    carto_stability_changed=False,         # 同: 安定範囲を一度でも変えたら True（以後は毎回入れる。0.001 に戻した時も CARTO が戻る）
    focas_prog_folder="//CNC_MEM/USER/PATH1/",
    focas_allowed_alarms=["SW0100"],       # これだけなら書けるアラーム（SW0100＝PWE が ON）
    alarm_ignore={},                       # 無視するアラーム {"21": ["DS0307"], "*": []}（号機ごと・"*"は全部の機械）。赤い帯と書込の点検に出さない
    focas_verified_kinds={"31i": ["byte/none"]},   # 同値書込が済んだ型（実機で確かめたもの）
    focas_families={"31": "31i"},          # 機種(cnc_type) → 手順の割り当て
    focas_write_log_csv=r"マスタ/FOCAS書込ログ.csv",
    # Webモニタ（離れたPCのブラウザから閲覧・再測定指示）。社内LAN内での利用前提
    web_enabled=False,
    web_port=8765,
    web_token="",   # 設定すると ?token=… 付きアクセスのみ許可
    # product-inspection（Firebase）連携: セーブ時に測定結果を
    # rotaryMeasurements コレクションへ送信する
    webapp_sync_enabled=False,
    webapp_api_key="AIzaSyDiIS-TDH6MgXaLvG9T2VRioFDomQ_zQ9E",  # product-inspectionと同じ
    webapp_project_id="inspection-time-c4fd3",
    webapp_data_id="product-inspection-v1",
    webapp_collection="rotaryMeasurements",
    webapp_send_png=True,  # グラフ画像も送る（1通あたり約20〜30KB）
    # 送り先（2026-12-20 ゆうさん: 製品検査は 12/21 から社内サーバー CR0230 で動く）。
    # "pocketbase"=社内サーバー（pb_sync.py）/ "firestore"=今までの Firebase（戻し用・読むだけで残す方針）
    webapp_backend="pocketbase",
    webapp_pb_url="https://192.168.66.1:8441",   # 製品検査の入口（/api/ が社内サーバー）
    webapp_pb_ca="",                             # 社内の証明書 ca.crt の場所（空なら Windows の証明書の置き場で確かめる）
    # Webアプリ連動（時間取り→測定→時間取り終了）。Firestoreを指令バスにする
    webapp_commands_enabled=False,   # 指令の監視を有効化
    webapp_station="",               # このPCのステーションID（例 "PC-3" や機械名）
    webapp_command_collection="rotaryCommands",  # Web→アプリの指令
    webapp_event_collection="rotaryEvents",      # アプリ→Webのイベント
    webapp_command_poll_sec=3.0,
    # 温度別の合否規格 [秒]。ホイールが合金製のため熱膨張で、ホイール・
    # ウォーム・総合（真の最大最小）のいずれも温度で変わり、温度帯ごとに
    # 規格が異なる。規格が空の項目は判定しない。
    # ※下記は仮の値。実際の規格に合わせて settings.json で書き換えること。
    judgement_spec=dict(
        wheel_backlash=[
            dict(temp_min=0.0, temp_max=15.0, min=0.0, max=30.0),
            dict(temp_min=15.0, temp_max=25.0, min=0.0, max=25.0),
            dict(temp_min=25.0, temp_max=40.0, min=0.0, max=20.0),
        ],
        worm_backlash=[
            dict(temp_min=0.0, temp_max=15.0, min=0.0, max=20.0),
            dict(temp_min=15.0, temp_max=25.0, min=0.0, max=15.0),
            dict(temp_min=25.0, temp_max=40.0, min=0.0, max=12.0),
        ],
        true=[
            dict(temp_min=0.0, temp_max=15.0, min=-30.0, max=30.0),
            dict(temp_min=15.0, temp_max=25.0, min=-25.0, max=25.0),
            dict(temp_min=25.0, temp_max=40.0, min=-20.0, max=20.0),
        ],
    ),
)


def app_dir() -> Path:
    import os
    if os.environ.get("ND287_PRACTICE_DIR"):          # 練習モード: アプリの隣の「練習」を、アプリの場所として使う（practice.py）
        return Path(os.environ["ND287_PRACTICE_DIR"])
    if getattr(sys, "frozen", False):  # PyInstaller製exe
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def settings_path() -> Path:
    return app_dir() / "settings.json"


PROFILE_LABELS = {"X32": "X32（USB直結）", "X31": "X31（変換器経由）"}

CONN_KEYS = ("port", "baudrate", "parity", "bytesize", "stopbits")


def apply_active_profile(settings: dict):
    """アクティブなプロファイルの接続設定をトップレベルに反映する。

    既存コードは settings["port"] 等を直接読むため、切り替え時はこれを呼ぶ。
    """
    profile = settings["profiles"][settings["active_profile"]]
    for key in CONN_KEYS:
        settings[key] = profile[key]


def load_settings(path=None) -> dict:
    p = Path(path) if path else settings_path()
    settings = copy.deepcopy(DEFAULTS)
    raw = {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        settings.update(raw)
    except FileNotFoundError:
        pass
    except Exception as e:
        # 壊れたファイルでも既定値で起動できるようにする。ただし
        # <b>黙って既定値に戻してはいけない</b>。次の保存で本番の設定
        # （保存先のK:ドライブ・BASICの場所・FTPのパスワード等）が
        # 上書きで消える。壊れたファイルは名前を変えて残し、
        # 画面に知らせるための印を付ける。
        try:
            broken = p.with_name(p.name + ".broken-"
                                 + time.strftime("%Y%m%d%H%M%S"))
            p.replace(broken)
            settings["_load_error"] = f"設定ファイルを読めませんでした（{e}）。" \
                                      f"壊れたファイルは {broken.name} に残しました。" \
                                      "設定を確認してください"
        except OSError:
            settings["_load_error"] = f"設定ファイルを読めませんでした（{e}）。" \
                                      "設定を確認してください"

    # プロファイルの補完（欠けたキーは既定値で埋める）
    profiles = settings.get("profiles") or {}
    for key in ("X32", "X31"):
        merged = dict(DEFAULTS["profiles"][key])
        merged.update(profiles.get(key) or {})
        profiles[key] = merged
    settings["profiles"] = profiles
    if settings.get("active_profile") not in PROFILE_LABELS:
        settings["active_profile"] = "X32"
    # 旧形式（プロファイル無しでトップレベルにport等だけある）からの移行
    if "profiles" not in raw and any(k in raw for k in CONN_KEYS):
        profiles[settings["active_profile"]].update(
            {k: raw[k] for k in CONN_KEYS if k in raw}
        )
    _migrate_fanuc(settings, raw)
    _migrate_prog_numbers(settings, raw)
    apply_active_profile(settings)
    return settings


def _migrate_fanuc(settings: dict, raw: dict):
    """古い設定に残っている、機械が受け付けない値を1度だけ直す。

    ・fanuc_rep_sub_number が O8000〜O9999: 保護プログラム領域（パラメータ3202の
      NE8/NE9）で、書込禁止だと転送そのものが弾かれる。
    1度だけ（fanuc_migrated を立てて、以後の手動設定は尊重する）。

    ※以前ここで fanuc_axis の "X" を "Z" へ書き換えていたが<b>取りやめた</b>。
      この機械の軸は X/Y/Z/A/B/C で、<b>X も正規の軸名</b>。現場の実物サブプロも
      割出軸 X と `G04 X…`（ドゥエル）を同じプログラムで使っている
      （tests/test_fanuc.py の実物照合がその形）。選んだ軸を勝手に変えない。
    """
    if not raw or settings.get("fanuc_migrated"):
        return  # 新規（既定値のまま）は直すものが無い
    try:
        if 8000 <= int(raw.get("fanuc_rep_sub_number", 0)) <= 9999:
            settings["fanuc_rep_sub_number"] = 7910
    except (TypeError, ValueError):
        pass
    settings["fanuc_migrated"] = True


def _migrate_prog_numbers(settings: dict, raw: dict):
    """1度だけ、測定プログラムの番号を O7900・O7910 にする（2026-12-05 利用者「O7900でいいよ」）。
    それまでの番号（O0100・O1000、29号機で手のプログラムを避けた O0161・O1610 など）は
    決める前の仮の番号なので全部移す。以後は設定で変えた番号をそのまま使う（prog_numbers_7900_all を立てる。前の版の prog_numbers_7900 は 100・1000 だけ移していたので使わない）。"""
    if not raw or settings.get("prog_numbers_7900_all"):
        return
    settings["fanuc_main_number"] = 7900
    settings["fanuc_rep_sub_number"] = 7910
    settings["prog_numbers_7900_all"] = True


_SAVE_LOCK = threading.Lock()


def save_settings(settings: dict, path=None):
    """設定を保存する。書きかけで壊さないよう、別名に書いてから置き換える。

    直前の内容は .bak に1世代残す。settings.json は .gitignore なので
    壊れると Git からも戻せない（保存先・BASICの場所・パスワード等が入っている）。
    """
    p = Path(path) if path else settings_path()
    data = {k: v for k, v in settings.items() if not str(k).startswith("_")}
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    # 別名は呼び出しごとに変える。固定の名前だと、通しの糸と画面の糸（または同じ場所で動く別の process）が同時に保存して、
    # 片方が置き換えたあとにもう片方の置き換えが「ファイルが無い」で落ちる（2026-12-23 test_slots_whole の1回落ち）
    tmp = p.with_name(f"{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    with _SAVE_LOCK:
        try:
            tmp.write_text(text, encoding="utf-8")
            if p.exists():
                try:
                    p.replace(p.with_name(p.name + ".bak"))   # 直前の1世代を残す
                except OSError:
                    pass
            tmp.replace(p)
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass


def resolve_save_root(settings: dict) -> Path:
    root = Path(settings.get("save_root") or DEFAULTS["save_root"])
    if not root.is_absolute():
        root = app_dir() / root
    return root


def background_search_on(settings=None) -> bool:
    """裏の検索（共有の合わせ・検査記録の検索・製品データの索引）を動かしてよいか。環境変数 ND287_NO_BACKGROUND=1 か設定 background_search=false で止める。"""
    import os
    if str(os.environ.get("ND287_NO_BACKGROUND", "")).strip() not in ("", "0"):
        return False
    try:
        return bool((settings or {}).get("background_search", True))
    except Exception:
        return True
