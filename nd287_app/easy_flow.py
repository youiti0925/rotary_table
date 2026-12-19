# -*- coding: utf-8 -*-
"""はじめてモードの手順（Qt なし。画面なしで試験できる）。

2026-11-24 利用者: 今の画面は「通常」として残す。別に、本当の初心者用を作る。
無駄なボタンを出さず、一方通行（もどる／次へ）で、制御装置の操作は絵で案内し、測定と保存まで進める。

ここで決めること:
  - 手順の並び（STEPS）と、章（CHAPTERS）
  - 機械の状態（読んだ値）から「この手順はもう済んでいる／飛ばす」「できた」を決める（純関数）
  - 画面に出す一行（いまの機械の様子）

機械の状態 st は machine_state() が作る {"online","emergency","aut","run","alarm","pw"}。
読めていない値は None（推測で埋めない。読めないときは「できた」にせず、人が押す小さなボタンを出す）。

実機で確かめたのは「状態の値が読めること（MDI・リセット・アラーム）」まで（docs/FOCAS_実機確認と要件_20261122.md）。
モードの数値の読み（メモリ=1・原点復帰=9 など）は仕様の知識で、実機では未確認。
"""

from . import easy_dest

CHAPTERS = ("用意", "測り方", "製品と号機・機械に入れる", "測る準備", "測る", "結果と保存")
# 2026-12-12 利用者「どの制御装置を使うか分からないのに、最初に LAN と電源を求めるのはおかしい」:
# 製品（伝票番号・型式）→ 動かせる号機の一覧から人が選ぶ → その号機の電源・LAN → 読んで確かめる、の順（11-25 に決めた流れ）。
# 電源・LAN は「機械に入れる」の「つなぐ」の頁で、号機名つきで出す。MDI・非常停止は「書く」の頁で出す。

# 入り口（ホーム）から選ぶ流れ。「測る」以外も、絵と短い言葉で案内する（利用者 2026-11-24「他も全部イラストメインで」）。
# chapters: 画面の上に出す章。steps の fl（流れ名 → 何章目か）で、どの手順がどの流れに入るかを決める。
FLOWS = {
    "measure": dict(title="測る", sub="プログラムを入れるところから、保存まで全部", chapters=CHAPTERS, badge="はじめてはこれ"),
    "program": dict(title="プログラムだけ機械に入れる", sub="測りません。入れるだけ", chapters=("用意", "製品と号機・機械に入れる", "おわり")),
    "results": dict(title="結果を見る・印刷", sub="保存した結果", chapters=("えらぶ", "見る", "出す")),
    "alarm": dict(title="アラームを調べる", sub="意味とやること", chapters=("調べる",)),
    "words": dict(title="使い方・ことばの説明", sub="結果の見方・用語（絵つき）", chapters=("見る",)),
    "renishaw": dict(title="レニショー（CARTO）で測る", sub="レーザーと XR20 の取り付けから、取り込みまで",
                     chapters=("用意", "取り付ける", "合わせる", "測る・取り込む")),
    "center": dict(title="センタハイトを測る", sub="傾斜分割の結果で、本当の±90°に止める",
                   chapters=("しくみ", "準備", "0°を出す", "動かして測る", "もどす")),
    "cond": dict(title="測り方を決める・登録する", sub="分割・再現性。登録すると次から自動で入ります", chapters=("決める", "入れる", "登録")),
}

# 機械の状態の読み（focas_helper.STATUS_TEXT と同じ。実機で見たのは MDI(0) だけ）
AUT_MDI, AUT_MEM, AUT_EDIT, AUT_HANDLE, AUT_JOG, AUT_REF = 0, 1, 3, 4, 5, 9
RUN_RUNNING = 3
WHO = {"machine": "機械で", "pc": "PC で", "auto": "PC が自動で"}


# ------------------------------------------------------------------ 手順
# kind: info=見るだけ / machine=人が機械でやる / pc=人がPCで1回押す / auto=PCが自動 / input=PCに入れる / run=測っている
# art: 絵の名前（easy_mode が easy_art から選ぶ）。zoom=拡大する絵、part=操作盤のどこか。
# detect: 機械の状態から「できた」を決めるときの名前（is_done）。無ければ、人が「やりました」を押す。
STEPS = [
    dict(id="home", ch=None, kind="home", title="何をしますか？", lines=[], art="home"),
    dict(id="intro", ch=0, kind="info", title="用意するもの",
         lines=["受注伝票（無ければ型式）と LAN ケーブル。", "LAN は、使う号機が決まってから差します（どの号機かは、製品から一覧で出ます）。",
                "表示器は PC の USB につなぎます。"],
         art="scene", button="はじめる ▶"),
    dict(id="prog_intro", ch=None, fl={"program": 0}, kind="info", title="プログラムを機械に入れる",
         lines=["測るための動きを作って、機械に入れます。",
                "製品を決めて、使う号機を選んでから、その号機に LAN をつなぎます。"], art="scene", button="はじめる ▶"),
    # 準備の仕方（パラメータ・プログラムを自動か手か）は、製品・種類・号機を決めたあと、機械に入れる画面の号機の頁で聞く。
    # ここの頁は、どの流れにも出さない（11-25 の訂正「製品が先」・12-12 決まりA・11章 E5）
    dict(id="choose", ch=None, kind="choose", title="どうやって準備しますか？",
         lines=["パラメータとプログラムを、それぞれ選びます。", "選んだ流れだけを、順に案内します。"], art="choose"),
    dict(id="meter", ch=1, kind="pc", title="何で角度を測りますか？",
         lines=["分割測定機（表示器 ND287）か、レニショー（レーザーと XR20-W）かを選びます。",
                "レニショーを選ぶと、取り付けから取り込みまでの頁を順に出します。"], art="scene", button="次へ ▶"),
    dict(id="cond_check", ch=1, kind="pc", title="測り方を確かめる",
         lines=["型式を入れると、登録してある測り方が自動で入ります。"], art="cond_kind", button="このまま進む ▶"),
    dict(id="rz_plan", ch=1, kind="pc", title="つづけて測ります",
         lines=["この型式は、フルクロとセミクロを続けて測る予定です。"], art="renzoku", button="次へ ▶"),
    dict(id="machine_in", ch=2, fl={"program": 1}, kind="pc", title="製品の設定と測定プログラムを機械に入れる",
         lines=["受注伝票番号を入れると、PC が、その製品を動かせる号機の一覧を出します。", "選んだ号機の機械につないで、軸は自動で決めます。書く前に、いまの中身を PC に控えます。"],
         art="product", button="受注伝票番号から入れる…", skip_button="もう機械に入っている（飛ばす）"),
    # 機械の操作（電源・非常停止・MDI）は、号機を選んだあと。パラメータを手で打つときだけ出す（12-12 設計の決まりA・11章 E5）
    dict(id="power", ch=2, fl={"program": 1}, kind="machine", title="機械の電源を入れる",
         lines=["操作盤の緑の「入」を押します。"], part="power", zoom="power", detect="online"),
    dict(id="estop", ch=2, fl={"program": 1}, kind="machine", title="非常停止をもどす",
         lines=["赤い大きなボタンを右に回すと、手前に出ます。"], part="estop", zoom="estop", detect="estop_off"),
    dict(id="dial_mdi", ch=2, fl={"program": 1}, kind="machine", title="つまみを MDI に合わせる",
         lines=["操作モードのつまみを回します。"], part="dial", zoom="dial", to="MDI", detect="aut_mdi"),
    dict(id="estop_press", ch=2, fl={"program": 1}, kind="machine", title="非常停止を押す",
         lines=["設定を書くあいだは、押したままにします。"], part="estop", zoom="estop_press", detect="estop_on"),
    dict(id="params_manual", ch=2, kind="machine", title="機械で、パラメータを打つ",
         lines=["操作盤で、番号と値を1つずつ打ちます。", "打つ値の一覧は、下のボタンで見られます。"], art="params_manual",
         button="打つ値の一覧を見る…"),
    dict(id="axis_on", ch=2, kind="machine", title="使う軸の「軸取り外し」を、有効にする",
         lines=["操作盤の「軸取り外し」の列で、測る軸のスイッチを、有効の向きにします。",
                "ほかの軸（測らない軸）は、取り外した状態のままにします。"], art="axis_detach", detect="used_on"),
    dict(id="cycle_power", ch=2, fl={"program": 1}, kind="machine", title="電源を入れ直す",
         lines=["「切」を押して、画面が消えたら「入」を押します。"], part="power", zoom="power_cycle", detect="cycled"),
    dict(id="estop_release", ch=2, fl={"program": 1}, kind="machine", title="非常停止をもどす",
         lines=["書き終わりました。赤いボタンを右に回します。"], part="estop", zoom="estop", detect="estop_off"),
    dict(id="prog_manual", ch=2, kind="machine", title="機械に、測定プログラムを用意する",
         lines=["操作盤で、プログラムを入れます。", "もう入っていれば、そのまま使えます。"], art="prog_manual"),
    dict(id="dial_ref", ch=2, kind="machine", title="つまみを原点復帰に合わせる",
         lines=["電源を入れ直したあとは、原点へもどします。"], part="dial", zoom="dial", to="原点復帰", detect="aut_ref"),
    dict(id="jog_origin", ch=2, kind="machine", title="測る軸を、原点にもどす",
         lines=["軸選択のつまみを、製品をつないだ軸に合わせます。",
                "「＋送り」のボタンを、テーブルが止まるまで押し続けます。"], part="jog", zoom="jog"),
    dict(id="prog_done", ch=None, fl={"program": 2}, kind="info", title="入りました",
         lines=["機械に入れ終わりました。"], art="auto_done", button="ホームへ"),
    # ---- レニショー（CARTO）で測る（2026-12-18 ゆうさん「レニショー用をはじめてモードに追加」。元は社内手順書 K30-099 2版「レニショー測定手順書」の
    # 1.0〜7.0（取り付けと光軸合わせ）。写真は手順書の写真（help_images/rn_*.jpg）。手順書のアプリの操作（8.0〜）は旧アプリ RotaryXL の画面なので、
    # CARTO の操作は「CARTO の通し測定」（carto_dialog）に任せ、ここでは手順書の文を使わない（ゆうさん: CARTO のヘルプが正しく、手順書は社内用）。
    # 2026-12-19 作り直し（ゆうさん「モザイクで何もわからない」「レーザーどうやってどこに合わせるの？干渉計は？XR20 は最初どの角度？」）。
    # 順番と決まりはメーカーの説明書（XR20 user guide F-9950-0400 の XL-80 set-up・XL-80 user guide の光軸合わせ・CARTO Capture user guide）を主にし、
    # 社内手順書（K30-099 2版）は「うちの道具ではここ」を示す写真と、社内のやり方（細い光から・ランプ3個以上・縦型の向き）に使う。
    # 絵は tools/レニショーの図を作る.py が作る（help_images/rn2_*.jpg）。写真はぼかさない・つぶさない。場所は矢印・番号・枠。
    # 傾斜（回る軸が横向き）と回転（回る軸が上向き）で違う頁は、_t（傾斜）と _r（回転）に分けた（needed）。
    dict(id="rn_intro", ch=None, fl={"renishaw": 0}, kind="info", title="レニショーで測る",
         lines=["レーザー（XL-80）と回転割出し器（XR20-W）で、割出精度を測ります。",
                "測りは3回: ホイール精度・ウォーム精度・再現精度。ホイールとウォームは別々に測ります。",
                "まず道具をそろえます。写真の ①②③ が一式です。"],
         art="scene", ws_photo="rn2_kit", button="はじめる ▶"),
    dict(id="rn_jig", ch=None, fl={"renishaw": 0}, kind="machine", title="治具を選んで、測る軸の真ん中に付ける",
         lines=["テーブルに合う治具を選びます（例: φ15mm のインロー）。測る軸の回る中心に置いて、M4 ボルトで固定します。",
                "ダイヤルゲージで治具の振れを見ます。外周は 0.2mm 以内に合わせます。",
                "端面（面）の振れは 0.040mm 以下にします。社内の試験で、精度に大きくひびいたのは端面の振れでした。"],
         art="table", ws_photo="rn2_jig"),
    dict(id="rn_xr20", ch=None, fl={"renishaw": 1}, kind="machine", title="XR20-W を治具にのせて、固定する",
         lines=["溝に合わせてのせ、時計回りに回します。クリップをおろして固定します。",
                "頭（青い面と鏡が付いた所）は、勢いよく回さないでください。こわれます。"],
         art="table", ws_photo="rn2_xr20"),
    dict(id="rn_mount_t", ch=None, fl={"renishaw": 1}, kind="info", title="傾斜は、傾斜軸の回る中心に、横向きに付ける",
         lines=["傾斜を測るときは、治具と XR20-W を、傾斜軸の回る中心に付けます。XR20-W は横向きに突き出します。",
                "このとき、頭（青い面）は縦長になります。あとの頁の並べ方は、この向きで説明します。"],
         art="table", ws_photo="rn2_mount_tilt", button="次へ ▶"),
    dict(id="rn_layout_t", ch=None, fl={"renishaw": 1}, kind="info", title="並べ方を先に見る: レーザー → 干渉計 → XR20-W（傾斜）",
         lines=["レーザーの光が、干渉計（黒い箱）を通って、XR20-W の頭に当たるように、一直線に並べます。",
                "光は、回る軸に直角に、横から当てます。三脚は、XR20-W の頭と同じ高さになる所に立てます。",
                "傾斜は XR20-W が横に寝るので、2本の光は上下に並びます。干渉計も、箱が上下に並ぶ向きに付けます。",
                "干渉計は動かない台に立てます（テーブルと一緒に動く所に置かない）。XR20-W の頭の近くで、テーブルが傾いてもぶつからない所にします。"],
         art="table", ws_photo="rn2_layout_tilt", button="次へ ▶"),
    dict(id="rn_layout_r", ch=None, fl={"renishaw": 1}, kind="info", title="並べ方を先に見る: レーザー → 干渉計 → XR20-W（回転）",
         lines=["レーザーの光が、干渉計（黒い箱）を通って、XR20-W の頭に当たるように、一直線に並べます。",
                "光は、回る軸に直角に、横から当てます。三脚は、XR20-W の頭と同じ高さになる所に立てます。",
                "回転は XR20-W が上を向いて立つので、2本の光は横に並びます。干渉計も、箱が横に並ぶ向きに付けます。",
                "干渉計は動かない台に立てます（テーブルと一緒に回る所に置かない）。XR20-W の頭の近くで、テーブルが回ってもぶつからない所にします。"],
         art="table", ws_photo="rn2_layout_rot", button="次へ ▶"),
    dict(id="rn_tripod", ch=None, fl={"renishaw": 1}, kind="machine", title="レーザーを三脚に付ける",
         lines=["レーザーの底の、引き込み式の円筒を出した状態にして、三脚にクランプします。",
                "円筒をハンドルで締めて固定します。"],
         art="table", ws_photo="rn2_tripod"),
    dict(id="rn_laser", ch=None, fl={"renishaw": 1}, kind="machine", title="レーザーの電源を入れて、水平を出す",
         lines=["電源コードと USB ケーブルをつないで、レーザーの電源を入れます。上のランプが点滅している間は、まだ準備中です（時間がかかります）。",
                "水準器をレーザーの上にのせて、水平を出します。"],
         art="table", ws_photo="rn2_laser"),
    dict(id="rn_shutter_t", ch=None, fl={"renishaw": 2}, kind="machine", title="レーザーの出口の黒い枠を回して、細い光にする（傾斜）",
         lines=["レーザーの出口の黒い枠を回すと、光が「出ない・細い光（3mm）・太い光（6mm）」に変わります。",
                "合わせは細い光で始めます。全部合ったら、太い光に戻して測ります。",
                "傾斜（縦型）は、穴が写真の並びになる所で使います。返ってきた光は、出口の白い所に赤い点で見えます。",
                "光の出口を、のぞき込まないでください。"],
         art="table", ws_photo="rn2_shutter_tilt"),
    dict(id="rn_shutter_r", ch=None, fl={"renishaw": 2}, kind="machine", title="レーザーの出口の黒い枠を回して、細い光にする（回転）",
         lines=["レーザーの出口の黒い枠を回すと、光が「出ない・細い光（3mm）・太い光（6mm）」に変わります。",
                "合わせは細い光で始めます。全部合ったら、太い光に戻して測ります。",
                "穴が写真の並びになる所から始めます。返ってきた光は、出口の白い所（写真の赤丸）に赤い点で見えます。",
                "光の出口を、のぞき込まないでください。"],
         art="table", ws_photo="rn2_shutter_rot"),
    dict(id="rn_knobs", ch=None, fl={"renishaw": 2}, kind="info", title="レーザーの光を動かす つまみを覚える",
         lines=["① 黄色の丸の丸いつまみ（レーザーの後ろ）で、光が上下に動きます。② 赤い丸のつまみ（台の横）で、左右に動きます。",
                "つまみで足りないとき: 高さは三脚のハンドル、左右は三脚ごと動かします。光がななめに入っているときは、三脚の台のつまみで向きを直します。"],
         art="table", ws_photo="rn2_knobs", button="次へ ▶"),
    dict(id="rn_interf_t", ch=None, fl={"renishaw": 2}, kind="machine", title="干渉計に白いふたをはめて、細い光を真ん中に当てる（傾斜）",
         lines=["干渉計（黒い箱が2つ）を、箱が上下に並ぶ向きでスタンドの棒に付け、レーザーと XR20-W の間に置きます。",
                "下の箱の穴に、白いふた（ターゲット）をはめます。",
                "細い光が、白いふたの真ん中に当たるように、レーザーを動かします。レーザーから一直線になるようにします。"],
         art="table", ws_photo="rn2_interf_tilt"),
    dict(id="rn_interf_r", ch=None, fl={"renishaw": 2}, kind="machine", title="干渉計に白いふたをはめて、細い光を真ん中に当てる（回転）",
         lines=["干渉計（黒い箱が2つ）を、箱が横に並ぶ向きでスタンドの棒に付け、レーザーと XR20-W の間に置きます。",
                "写真の左の箱の穴に、白いふた（ターゲット）をはめます。",
                "細い光が、白いふたの真ん中に当たるように、レーザーを動かします。レーザーから一直線になるようにします。"],
         art="table", ws_photo="rn2_interf_rot"),
    dict(id="rn_face_t", ch=None, fl={"renishaw": 2}, kind="machine", title="XR20-W の青い面を、レーザーに正面から向ける（傾斜）",
         lines=["XR20-W の頭は何回でも回ります。最初は、青い面をレーザーに正面から向けます。手でゆっくり回します。",
                "干渉計から白いふたを外します。細い光が2本になって、青い面に当たります。",
                "写真のように、青い面に赤い点が2つ（上と下）見えるように、レーザーを動かします。"],
         art="table", ws_photo="rn2_face_tilt"),
    dict(id="rn_face_r", ch=None, fl={"renishaw": 2}, kind="machine", title="XR20-W の青い面を、レーザーに正面から向ける（回転）",
         lines=["XR20-W の頭は何回でも回ります。最初は、青い面をレーザーに正面から向けます。手でゆっくり回します。",
                "干渉計から白いふたを外します。細い光が2本になって、青い面に当たります。",
                "写真のように、青い面に赤い点が2つ（左と右）見えるように、レーザーを動かします。"],
         art="table", ws_photo="rn2_face_rot"),
    dict(id="rn_flip_t", ch=None, fl={"renishaw": 2}, kind="machine", title="頭を 180° 返して、返りの光を出口の白い所に集める（傾斜）",
         lines=["XR20-W の頭を、手でゆっくり 180° 返します。青い面の裏の鏡が、レーザーを向きます。",
                "細い光のまま、レーザーの出口を見ます。返りの光（赤い点）が、白い所の真ん中に集まれば合っています。",
                "返りの光は2本です。2本が1つに重なるように、レーザーのつまみで少しずつ直します。"],
         art="table", ws_photo="rn2_flip_tilt"),
    dict(id="rn_flip_r", ch=None, fl={"renishaw": 2}, kind="machine", title="頭を 180° 返して、返りの光を出口の白い所に集める（回転）",
         lines=["XR20-W の頭を、手でゆっくり 180° 返します。青い面の裏の鏡が、レーザーを向きます。",
                "細い光のまま、レーザーの出口を見ます。返りの光（赤い点）が、赤丸の白い所の真ん中に集まれば合っています。",
                "返りの光は2本です。2本が1つに重なるように、レーザーのつまみで少しずつ直します。"],
         art="table", ws_photo="rn2_flip_rot"),
    dict(id="rn_pc", ch=None, fl={"renishaw": 3}, kind="machine", title="PC とレーザーをつなぎ、XR20-W を CARTO につなぐ",
         lines=["レーザーの USB ケーブルを PC につなぎます（写真はレーザーの後ろの面）。",
                "XR20-W は電池で動き、PC と Bluetooth でつながります。XR20-W の電源を入れ、PC の Bluetooth をオンにします。",
                "CARTO では「ロータリ」を選び、左の欄の「開いて参照」で出る「XR を参照」の窓で XR20-W の番号を選び、✓「接続」を押します。つながると、XR20-W のランプが青い点灯になります。",
                "あとの画面の「CARTO の通し測定」が、ここまでの CARTO の操作を自動でします。リファレンス未実施なら、自分で取ります。"],
         art="table", ws_photo="rn_09_laser_back"),
    dict(id="rn_signal", ch=None, fl={"renishaw": 3}, kind="machine", title="太い光（6mm）に戻して、信号の強さを見る",
         lines=["レーザーの出口の黒い枠を回して、太い光（6mm）に戻します。測るときは太い光です。",
                "① レーザーの上のランプを見ます。緑が点いていれば信号があります。社内は、5つのうち3つ以上をねらいます。",
                "② CARTO の「アライメント」画面の「信号の強さ」の棒を見ます。緑＝良い、黄＝弱い（精度が下がる）、赤＝光線遮断です。",
                "測る範囲のはしからはしまで、緑のままか見ておきます。"],
         art="table", ws_photo="rn2_signal"),
    dict(id="rn_status", ch=None, fl={"renishaw": 3}, kind="info", title="XR20-W の表示が出たとき",
         lines=["CARTO の左の欄に、XR20-W の状態が出ます（メーカーの説明書の言葉）。",
                "「リファレンス未実施」: つながっているが基準取りがまだ。リファレンスを取ります。",
                "「切断」: 電源が切れているか、電池切れです。「ローバッテリ」: 電池が残りわずかなので充電します。",
                "「省電力」: CARTO の数字の表示（角度）を押すと戻ります。",
                "「サーボ／センサーエラー」: 振動や干渉でリファレンスが外れました。リファレンスを取り直して、測定をやり直します。",
                "「バッファ溢れ」: PC のほかの処理が重いとき。ほかのアプリを全部閉じて、CARTO を開き直します。「センサー故障」: レニショーへ連絡します。"],
         art="table", button="次へ ▶"),
    # ---- 社内の作業標準「クレードルタイプ傾斜作業手順」（K30-099 2版）の準備（2026-12-12 利用者「作業標準も入れて、誰でもできるように」）。
    # 傾斜を測るときだけ出す（needed）。人が機械でやること（機械から読めない）なので「やりました」で進む。写真は作業標準の写真（help_images/ws_tilt_*.jpg）。
    # 1つの製品で最初の1回だけ（分割のあとの再現性・フル→セミの2つ目では出さない。ctx["ws_done"]）。
    dict(id="placement", ch=3, kind="pc", title="テーブルの置き方を選ぶ",
         lines=["回転テーブルが、横置き（ふつう）か縦置きかを選びます。"], art="table", button="このまま進む ▶"),
    dict(id="ws_tools", ch=3, kind="machine", title="傾斜を測る道具をそろえる",
         lines=["縦型の分割測定機・ベース・分割用の面板の組（シャフト・面板・インロー）と締め付けボルト。",
                "ダイヤルゲージ（1目盛り 0.002mm）と長いスタンド・白ブロックゲージ（10mm か 7mm）・スケアブロックゲージ・長いスケアブロックゲージ。",
                "チェックシート: デスクトップの「K32⇔Q20特注機_検査チェックシート」→「RTT(Q20-861)」→「RTT-4XX」。機種専用のシートがあれば、そちらを使います。"],
         art="table", ws_photo="ws_tilt_01_tools"),
    dict(id="ws_check", ch=3, kind="machine", title="仕様を確かめ、テーブルを見る",
         lines=["手配書・品質規格・外観図で、仕様・測る項目・使う角度の範囲を確かめます。",
                "定盤とテーブルをきれいにし、キズ・錆・巣（小さな穴）がないか見ます。あれば職長に知らせます。",
                "制御装置とのケーブルのつなぎ間違いがないか、モーターの電流の値に異常がないかも見ます。"],
         art="table"),
    dict(id="ws_plate", ch=3, kind="machine", title="面板の組を、テール側に仮締めする",
         lines=["シャフト・面板・インローの3つを組み合わせたものを、テール側に仮締めします。",
                "本締めは、このあと振れを合わせてからです。"],
         art="table", ws_photo="ws_tilt_03_plate"),
    dict(id="ws_base", ch=3, kind="machine", title="ベースを置き、その上に分割測定機を置く",
         lines=["シャフトの位置が高く、分割測定機が届かないので、ベースを置きます。",
                "ベースの高さは機種で違います。高さが合うものを使います。"],
         art="table", ws_photo="ws_tilt_04_on_base"),
    dict(id="ws_runout", ch=3, kind="machine", title="シャフトの振れを合わせて、本締めする",
         lines=["ダイヤルゲージをシャフトに当て、使う角度の範囲の中で、振れを 0.005mm 以内に合わせます（範囲は外観図で確かめる）。",
                "合ったら、面板の締め付けボルトを本締めします。"],
         art="table", ws_photo="ws_tilt_05_runout"),
    dict(id="ws_height", ch=3, kind="machine", title="分割測定機の高さを、シャフトに合わせる",
         lines=["分割測定機の側面のハンドルを回して、高さを合わせます。",
                "ダイヤルゲージで見た相互差が ±0 になるようにします。"],
         art="table", ws_photo="ws_tilt_06_height"),
    dict(id="ws_air", ch=3, kind="machine", title="エアーで分割測定機を寄せて、止める",
         lines=["分割測定機にエアーをつなぎます。つまみが上＝動かせる、下＝止まる。",
                "つまみを上にして、シャフトの頭が全部入るくらいまで動かし、つまみを下にもどして止めます。横から見ると、シャフトの先が見えます。"],
         art="table", ws_photo="ws_tilt_07_air"),
    dict(id="ws_lever", ch=3, kind="machine", title="レバーで前に出して、つまみを手で締める",
         lines=["側面のレバーを倒して、写真くらいまで前に出します。分割測定機とシャフトは、くっつけません。",
                "横のつまみを、ゆるまない程度に手で締めます。つまみとイモネジが付いた分割測定機もあるので、そのつど確かめます。"],
         art="table", ws_photo="ws_tilt_08_lever"),
    dict(id="ws_parallel", ch=3, kind="machine", title="回転テーブルの平行を出す",
         lines=["回転テーブルの面を、平行に合わせます。",
                "歯車のすき間（バックラッシ）が効くので、合わせるときに動かす向きに気をつけます。"],
         art="table"),
    dict(id="ws_counter", ch=3, kind="machine", title="表示器をつないで、0 にする",
         lines=["完了信号の線を、制御装置につなぎます。",
                "表示器の線を分割測定機につなぎ、表示器の電源を入れます（電源のスイッチは後ろ）。",
                "表示の＋と－の向きを確かめます。平行を出した位置なので、ここで表示器を 0 にします。"],
         art="counter"),
    dict(id="ws_backlash", ch=3, kind="machine", title="バックラッシ補正が 0 か確かめる",
         lines=["PC が機械から、測る軸のパラメータ 1851（バックラッシ補正量）と 1852（早送りのときのバックラッシ補正量）を読みます。",
                "0 でないときは、組立の人がその値をパラメータ表に書いたか確かめてから、機械で 0 にします。"],
         art="backlash", detect="backlash_zero"),
    dict(id="fields", ch=3, kind="input", title="機番・名前・温度を入れる",
         lines=["型式と測り方は、もう入っています。"], art="table"),
    dict(id="dial_mem", ch=3, kind="machine", title="つまみをメモリ運転に合わせる",
         lines=["測るときは、このモードです。"], part="dial", zoom="dial", to="メモリ運転", detect="aut_mem"),
    dict(id="prog_select", ch=3, kind="machine", title="プログラムを呼び出す",
         lines=["キーを ①→②→③ の順に押します。"], part="keys", zoom="keys", read="prog_called"),
    dict(id="override", ch=3, kind="machine", title="早送りのつまみを 25% に合わせる",
         lines=["ふだんは 25% で測ります。",
                "100% にするのは、製品にオイルが入っていると確かめたときだけです。気をつけます。"], part="rapid", zoom="knob", read="rapid_25"),
    # 2軸テーブル（2026-12-05 利用者: 傾斜と回転を取り違えて動かすとケガになる）。測らない軸を「取り外し」にしてから起動する
    dict(id="axis_off", ch=3, kind="machine", title="測らない軸を「取り外し」にする",
         lines=["操作盤の「軸取り外し」の列で、測らない方の軸のスイッチを、取り外しの向きにします。",
                "測る軸だけ有効にします。"], art="axis_detach_off", detect="other_off"),
    dict(id="start1", ch=4, kind="machine", title="緑の起動ボタンを押す",
         lines=["測定の準備の振り動作です。緑の起動ボタンを押すと、軸が少し行ったり来たり（振り）して、止まります。止まったら準備は終わりです（まだ測りません）。",
                "赤い帯が出ていなければ、PC の取込はもう始まっています。止まったら、自動で次の画面へ進みます。"], part="start", zoom="start", detect="running"),
    dict(id="counter0", ch=4, kind="machine", title="表示器を 0 にする",
         lines=["機械が止まったら、表示器の画面のすぐ下の「ゼロセット」のボタン（4つ並んだ右はし）を押します。",
                "表示が 0°00'00.0\" になれば、できています。"], art="counter", zoom="counter"),
    dict(id="start2", ch=4, kind="machine", title="もう一度、緑の起動ボタンを押す",
         lines=["ここから測りはじめます。押して機械が動きだしたら、自動で測定の画面へ進みます。"], part="start", zoom="start_again", detect="running"),
    dict(id="measuring", ch=4, kind="run", title="測っています",
         lines=["終わるまで、機械と測定器にさわらないでください。"], art="measure"),
    # ---- CARTO で測る前の準備（2026-12-19 ゆうさん「これあなた見て準備できそう？ちゃんとヘルプ見て足りないもの出して」）。
    # 根拠: 12-18 の実測（-110° へ 0° から早送りで動いて光線遮断・リファレンスは2回・CARTO の失敗は機械が止まらない等。プロジェクトのメモ）。
    dict(id="rn_start_angle", ch=None, fl={"renishaw": 3}, kind="machine", title="開始の角度に、ゆっくり寄せて、信号を見る",
         lines=["最初の角度（例: -110°）へは、ゆっくり動かします。0° から早送りで一気に動くと、レーザーが遮られて失敗します。",
                "CARTO の「アライメント」画面で、XR20-W とレーザーが見えて、信号の棒が緑なことを確かめます。",
                "ジョグ（大）は1回 0.5°。長押しは約3秒で速くなり、離したあとも 6〜9° 動きます。角度は画面左のカウンターで読みます。",
                "測りはじめは、機械が最初のターゲット（この開始の角度）にいるときです。開始すると、XR20-W が自動で光学の校正をします（数秒）。そのあいだ動かしません。"],
         art="table", ws_photo="rn_ill_start_tilt"),
    dict(id="rn_rot_start", ch=None, fl={"renishaw": 3}, kind="machine", title="0° から始める。信号が緑か見る",
         lines=["回転は 0° から始めます。CARTO の「アライメント」画面で、信号の棒が緑なことを確かめます。",
                "回転は1周します。一周のどこでも緑のままか見ておきます。黄や赤の所は、レーザーの向きと高さを直します。",
                "ジョグは、リファレンスを取ってから使えます。",
                "測りはじめは、機械が最初のターゲット（0°）にいるときです。開始すると、XR20-W が自動で光学の校正をします（数秒）。そのあいだ動かしません。"],
         art="table", ws_photo="rn2_start_rot"),
    dict(id="rn_settings", ch=None, fl={"renishaw": 3}, kind="info", title="CARTO の条件の意味",
         lines=["メーカーの説明書からです。この値はアプリが CARTO に入れます。人が打ち直す必要はありません。",
                "ターゲット: 測る位置。往復は、各位置に両方向から行きます。オーバーランは、両はしで行き過ぎて戻る距離です。",
                "送り速度の検出は「自動」。機械が最初にオーバーラン移動をして、XR20 が送り速度を計算します。",
                "公差・安定時間・安定範囲: 機械が止まって、安定範囲の中に安定時間だけ入っていれば、その点を取ります。外れると取られません。",
                "クランプ（ブレーキ）の振動で取り込みが失敗するときは「ロック前の待ち（Pre-lock dwell）」を入れます。",
                "CARTO が作る測定プログラムは、はじめは必ず低い速度で確かめます（社内は早送り 25%）。"],
         art="table", button="次へ ▶"),
    dict(id="rn_prepare", ch=None, fl={"renishaw": 3}, kind="info", title="リファレンスと、名前のこと",
         lines=["リファレンス（基準取り）は、測る前に必ず取ります。時期は2回: XR20-W をつないだとき（まだ取っていないとき）と、測りはじめる前の確かめのとき。",
                "テスト名と RTA 名は、アプリが入れます。人は打ちません。",
                "機番の末尾は、傾斜のセミクロ＝TY、フルクロ＝CTY。温度は CARTO に残らないので、アプリの「機番・名前・温度」の値を使います。"],
         art="table", ws_photo="rn_ill_names", button="次へ ▶"),
    # 回転: 名前に「傾斜」は入らない。機番の末尾は回転の決まりを利用者に確かめていないので、ここでは言わない（傾斜の TY/CTY を出さない）。
    dict(id="rn_prepare_r", ch=None, fl={"renishaw": 3}, kind="info", title="リファレンスと、名前のこと",
         lines=["リファレンス（基準取り）は、測る前に必ず取ります。時期は2回: XR20-W をつないだとき（まだ取っていないとき）と、測りはじめる前の確かめのとき。",
                "テスト名と RTA 名は、アプリが入れます。人は打ちません。",
                "温度は CARTO に残らないので、アプリの「機番・名前・温度」の値を使います。"],
         art="table", ws_photo="rn2_names_rot", button="次へ ▶"),
    dict(id="rn_hands_off", ch=None, fl={"renishaw": 3}, kind="info", title="測っている間、さわらないこと",
         lines=["アプリが CARTO を操作します。終わるまで、画面・マウス・キーボードに触らないでください。",
                "レーザーと XR20-W の間に入らないでください。光線遮断で失敗します。",
                "光線が一度切れたあとの開始では、CARTO が「データムを取ってください」と聞くことがあります。アプリが答えます。人は触りません。",
                "失敗（光線遮断・Data loss）が出ても、機械は最後まで動きます。アプリが失敗した所から一度だけ測り直します。"],
         art="table", ws_photo="rn_ill_hands_off", button="次へ ▶"),
    dict(id="rn_run", ch=None, fl={"renishaw": 3}, kind="pc", title="CARTO の通し測定をはじめる",
         lines=["CARTO を起動します。終わるまで、画面・マウスに触らないでください。",
                "ホイール → ウォーム → 再現性を、続けて測ります。機械の起動は、ふつうは人が起動ボタンを押します（通し測定の画面で選ぶと、アプリから起動します）。",
                "続けて測るプログラムは、前の測定が終わった位置から始まります。最後のプログラムは、終わりに 0° へ戻ります。",
                "測り終わったら、結果は保存して、このアプリに取り込みます。"],
         art="table", button="次へ ▶"),
    dict(id="rn_done", ch=None, fl={"renishaw": 3}, kind="info", title="測り終わったら",
         lines=["CARTO は「保存」を押すまでデータを保存しません。アプリが保存を押します。保存したあと、Explore で解析できます。",
                "CARTO で保存した結果は、Explore から RTA で書き出して、このアプリの「ロード」で読み込みます。",
                "型式・機番・ホイールかウォームかは、RTA のファイル名から読みます（RTA の中の日本語は文字化けするため）。",
                "温度は CARTO に残らないので、アプリに入れた値が検査表に出ます。"],      # 末尾（傾斜の TY/CTY）は傾斜の名前の頁だけに書く（回転にも出る頁なので）
         art="folder", button="ホームへ"),
    dict(id="summary", ch=5, kind="pc", title="こういう結果でした",
         lines=[], art="verdict", button="保存へ進む ▶"),
    dict(id="ws_record", ch=5, kind="machine", title="品質規格とチェックシートに書く",
         lines=["分割: 先に、前の画面の［原点を押す］で 0°合わせ（傾きを直して、0°の点を 0 に合わせる）をします。そのあとの精度を書きます。正と逆があるときは、大きい方を精度にします。",
                "再現性: 出た再現精度の値を書きます。"],
         art="verdict"),
    dict(id="result", ch=5, kind="pc", title="名前を決めて、保存する",
         lines=[], art="verdict", button="保存する"),
    dict(id="rz_return", ch=5, kind="pc", title="フルクロにもどしますか？",
         lines=["セミクロで測り終わりました。", "もどす・もどさないは、どちらでも選べます。"], art="renzoku"),
    dict(id="ws_after", ch=5, kind="machine", title="このあと: ほかの検査と、片付け",
         lines=["フルクロでも測るときは、パラメータをフルクロに変えて、同じ手順で分割と再現を測ります。分割測定機と表示器は、つないだままにします。",
                "K32 組立の値（上面振れ・穴振れ・真直度・0°／180°／90°／-90° の平行）をチェックシートに書き写します。",
                "高さ・センターハイト・通りの差を測ります（傾斜 90°・-90° は、表示器の値で合わせる）。",
                "全部が規格の中か確かめ、検査表の Excel に入れて品質規格に書き写します。"
                "測る前にバックラッシ補正（1851・1852）などを書き換えたときは、電源を切る前に、保存後の頁の「機械を元に戻す…」で元の値に戻します（PC に取った控えから戻せます）。"
                "片付けは、制御装置と PC の電源を切り、線を全部外し、手で締めたつまみとイモネジをゆるめてから分割測定機を外します。"],
         art="table"),
    dict(id="finish", ch=5, kind="info", title="おつかれさまでした",
         lines=["保存しました。"], art="verdict_saved", button="ホームへ"),
    # ---- センタハイト（傾斜軸の ±90°。2026-12-18 ゆうさん「はじめてモードに追加してわかりやすく、理屈もね。傾斜分割後にするかもなんだから」）
    dict(id="ch_t1", ch=None, fl={"center": 0}, kind="info", title="指令の90°は、本当の90°ではない",
         lines=["歯車の誤差で、90°と指令しても、少し手前や先で止まります（例: 約100秒）。", "センタハイトは、本当の±90°で測りたいので、この分を直します。"],
         art="ch1", button="次へ ▶"),
    dict(id="ch_t2", ch=None, fl={"center": 0}, kind="info", title="傾斜分割で測った「ずれ」を使って直す",
         lines=["送る量 ＝ 目標の角度 － その角度のずれ（偏差）。", "例: 90°で100秒手前に止まる（偏差 -100秒）なら、90°と100秒を送ります。", "計算はPCがします。結果に±90°の点が無いと、出せません。"],
         art="ch2", button="次へ ▶"),
    dict(id="ch_t3", ch=None, fl={"center": 0}, kind="info", title="0°は、測った時と同じ向き（CW）で寄せる",
         lines=["ずれは「0°をCWで寄せた所」から数えています。", "始める前に、0°をCW（角度が増える向き）で寄せた所に置きます。"],
         art="ch3", button="次へ ▶"),
    dict(id="ch_t4", ch=None, fl={"center": 0}, kind="info", title="いつも同じ向きから止める",
         lines=["歯車には遊びがあるので、来る向きが違うと止まる所が変わります。", "-90°は、いちど-100°まで下げてから、CWで戻って止めます。当たらないか確かめてください。"],
         art="ch4", button="次へ ▶"),
    dict(id="ch_t5", ch=None, fl={"center": 0}, kind="info", title="動かすのは傾斜の軸だけ。押す前にテコ式を逃がす",
         lines=["2軸のテーブルは、回転の軸と取り違えないでください。", "PCのボタンを押すたびに「テコ式を逃がしましたか」と聞きます。"],
         art="ch5", button="次へ ▶"),
    dict(id="ch_t6", ch=None, fl={"center": 0}, kind="info", title="PCのボタンで、1つずつ進む",
         lines=["0°を出す → +90°へ → -90°へ → 0°へ戻る。", "止まるたびに機械の状態を読んで知らせます。止まったと読めるまで、次は押せません。"],
         art="ch6", button="次へ ▶"),
    dict(id="ch_t7", ch=None, fl={"center": 0}, kind="info", title="傾斜分割を測った時と、同じ状態で",
         lines=["分割測定機や面板を付けたまま、同じクランプ・同じ向きで。", "後日や、電源を入れ直したあとでも使えますが、状態が違うと、ずれが合わないことがあります。"],
         art="ch7", button="次へ ▶"),
    dict(id="ch_state", ch=None, fl={"center": 1}, kind="pc", title="いま、機械はどうなっていますか？",
         lines=["選んだ状態に合わせて、要る手順だけを出します。",
                "どれでも、傾斜分割を測った時と同じ状態（測定機・面板を付けたまま）か、確かめてください。"], art="scene", button="次へ ▶"),
    dict(id="ch_switch", ch=None, fl={"center": 1}, kind="machine", title="フルクロに切り替える",
         lines=["センタハイトは、フルクロの傾斜分割の結果を使い、フルクロのまま動かします。",
                "パラメータをフルクロにします（いつもの切り替え方で）。",
                "別置スケールの口を割り当てます: MDI →［SYSTEM］→ 続きキー（▶）→［FSSB］→［軸設定］→ 傾斜の軸の M1 に、差した口の番号（1〜4）→［SETTING］。",
                "電源を入れ直します。「切」→ 画面が消えたら「入」。"], part="power", zoom="power_cycle"),
    dict(id="ch_origin", ch=None, fl={"center": 1}, kind="machine", title="傾斜の軸を、原点にもどす",
         lines=["電源を入れ直したあとは、原点がまだ決まっていません。",
                "つまみを「原点復帰」に合わせ、傾斜の軸を選んで「＋送り」を、止まるまで押し続けます。",
                "原点の位置を決め直す（APZ）ことは、ふつうはしません。"], part="jog", zoom="jog"),
    dict(id="ch_zero", ch=None, fl={"center": 2}, kind="machine", title="傾斜の軸を、0°にCWで寄せて置く",
         lines=["いちど0°より下（たとえば-10°）へ動かしてから、角度が増える向きで0°に止めます。",
                "表示器を使っている場合は、その位置で0になっていることを確かめます。"], art="ch3"),
    dict(id="ch_run", ch=None, fl={"center": 3}, kind="pc", title="結果を選んで、PCのボタンで動かして測る",
         lines=["次のボタンで開く画面が、5つの段で順に案内します。",
                "結果を選ぶ → 0°の確認 → プログラムを送る → 制御装置の前でやること → 1つずつ動かして測る。",
                "レニショーで測った結果は、先にアプリの「ロード」で読み込むと「今の測定結果」で使えます。"],
         art="table", button="次へ ▶"),
    dict(id="ch_stop", ch=None, fl={"center": 3}, kind="info", title="途中で止まった・アラームが出たとき",
         lines=["まず、テコ式を逃がします。",
                "アラームを消して原因を確かめたら、0°をCWで寄せ直して、はじめの「0°を出す」からやり直します。",
                "途中からは続けません（プログラムは、今いる所からの送り量で動くため、ずれます）。"], art="scene", button="次へ ▶"),
    dict(id="ch_restore", ch=None, fl={"center": 4}, kind="machine", title="機械を、始める前の状態にもどす",
         lines=["テコ式を外してから、傾斜の軸を0°にもどします。",
                "フルクロに切り替えて始めたときは、ふつうはパラメータと FSSB（M1 を 0）をもどして、電源を入れ直します。",
                "このままフルクロで使うときは、もどさなくて構いません。"], art="scene", button="ホームへ"),
    dict(id="open_past", ch=None, fl={"results": 0}, kind="pc", title="保存した結果をえらぶ",
         lines=["型式や機番でさがせます。"], art="folder", button="結果をさがす…"),
    dict(id="view_result", ch=None, fl={"results": 1}, kind="info", title="結果",
         lines=[], art="verdict", button="次へ ▶"),
    dict(id="output", ch=None, fl={"results": 2}, kind="pc", title="印刷・PDF",
         lines=["どちらも、検査記録と同じ内容です。"], art="printer", button="ホームへ"),
    dict(id="alarm_look", ch=None, fl={"alarm": 0}, kind="alarm", title="アラームを調べる",
         lines=[], art="alarm", button="ホームへ"),
    # 測り方（測定条件）を決めて登録する。値は通常の画面の欄とつなぐだけ。登録は条件編集と同じ中身（gui.condition_record）
    dict(id="cond_kind", ch=None, fl={"cond": 0}, kind="cond", title="何を測りますか？",
         lines=["測るものと、回転か傾斜かを選びます。"], art="cond_kind"),
    dict(id="cond_div", ch=None, fl={"cond": 1}, kind="cond", title="分割の条件", lines=[], art="cond_div"),
    dict(id="cond_rep", ch=None, fl={"cond": 1}, kind="cond", title="再現性の条件", lines=[], art="cond_rep"),
    dict(id="cond_reg", ch=None, fl={"cond": 2}, kind="cond", title="この型式で登録する",
         lines=["登録すると、次からこの型式を入れただけで、この値が自動で入ります。"], art="cond_reg"),
    dict(id="cond_done", ch=None, fl={"cond": 2}, kind="info", title="できました",
         lines=["次から、この型式を入れると自動で入ります。"], art="auto_done", button="ホームへ"),
]
for _s in STEPS:                      # 各手順が、どの流れの何章目か（測るの章は ch のまま）
    _s.setdefault("fl", {})
    if _s["ch"] is not None:
        _s["fl"]["measure"] = _s["ch"]
    if _s["id"] == "home":
        _s["fl"]["home"] = 0
RN_TILT_ONLY = ("rn_prepare", "rn_mount_t", "rn_layout_t", "rn_shutter_t", "rn_interf_t", "rn_face_t", "rn_flip_t")
RN_ROT_ONLY = ("rn_prepare_r", "rn_layout_r", "rn_shutter_r", "rn_interf_r", "rn_face_r", "rn_flip_r")
RN_CHAPTER = {"rn_start_angle": 4, "rn_rot_start": 4, "rn_settings": 4, "rn_prepare": 4, "rn_prepare_r": 4, "rn_hands_off": 4, "rn_run": 4, "rn_done": 5}
for _s in STEPS:                      # レニショーの頁は「測る」の流れにも入る（出すのは、レニショーを選んだときだけ）
    if _s["id"].startswith("rn_"):
        _s["fl"]["measure"] = RN_CHAPTER.get(_s["id"], 3)
INDEX = {s["id"]: i for i, s in enumerate(STEPS)}
# レニショーで測るときは出さない: 分割測定機の取り付けと、ND287 に取り込む手順
ND287_ONLY = ("ws_tools", "ws_plate", "ws_base", "ws_runout", "ws_height", "ws_air", "ws_lever", "ws_parallel",
              "ws_counter", "prog_select", "start1", "counter0", "start2", "measuring", "summary", "result", "finish", "prog_manual", "rz_plan")


# ------------------------------------------------------------------ 何のためにやるか（各手順に一行。2026-11-26 利用者
# 「何のためか説明できることをしてほしい」）。アプリの決まりと、制御装置の一般的な決まりから書けることだけ。
# 実機で確かめていない所は docs/はじめてモード_測る画面の作り直し_20261126.md に一覧。
WHY = {
    "meter": "どちらで測るかで、このあとの準備と取り込み方が変わります。",
    "ch_switch": "フルクロの傾斜分割の結果は、フルクロで動かさないと合いません。",
    "ch_origin": "電源を入れ直すと原点が分からなくなり、0°の位置が決まりません。",
    "ch_zero": "ずれは「CWで寄せた0°」から数えているので、同じ所から始めます。",
    "ch_restore": "始める前の設定にもどして、次の作業で困らないようにします。",
    "intro": "LAN でつなぐと、PC が製品の設定と測定プログラムを機械に入れ、機械の様子（非常停止・操作モード）を読めます。表示器は、測った角度を PC に送ります。",
    "prog_intro": "測定は、機械に入れたプログラムが、軸を決まった角度ずつ動かして行います。",
    "choose": "ふつうは両方「自動」です。「手」を選ぶのは、機械にもう入っているときや、自分で入れたいときだけです。",
    "power": "電源が入っていないと、PC から機械が見えません。",
    "estop": "非常停止がかかったままでは、機械は動きません。",
    "dial_mdi": "製品の設定（パラメータ）を機械に書く準備です。書くときは、このモードにしておきます。",
    "estop_press": "書いているあいだに機械が動かないようにするためです。設定は、非常停止を押した状態で書く決まりです。",
    "cond_check": "何度ごとに何か所測るか（測り方）は、型式ごとに決まっています。登録してあれば、型式を入れるだけで毎回同じ測り方になります。",
    "rz_plan": "同じ製品を、位置の読み方を変えて2回測るためです。順番を先に決めておくと、機械に書く回数が少なくてすみます。",
    "machine_in": "製品ごとにモーターや減速比が違います。機械の設定をその製品用に書きかえ、測るための動き（測定プログラム）を入れます。",
    "params_manual": "製品に合った設定が機械に入っていないと、指令した角度どおりに動きません。",
    "cycle_power": "書いた設定の中には、電源を入れ直すまで効かないものがあります。",
    "estop_release": "このあと軸を動かすので、非常停止をもどします。",
    "prog_manual": "測定は、機械に入っているプログラムが、軸を決まった角度ずつ動かして行います。",
    "dial_ref": "設定を書いて電源を入れ直したあとは、軸の原点（角度を数える出発点）を決め直します。「原点復帰」は、そのために手で軸を動かすモードです。",
    "axis_on": "「取り外し」（その軸を使わない）のままだと、その軸は使えず、動きません。使う軸だけ、有効にします。",
    "jog_origin": "軸選択のつまみと「＋送り」は、人が手で軸を動かすときだけ使います。この操作盤は6つの軸で「＋送り」を1組だけ共用しているので、"
                  "動かす軸をつまみで選びます。測定が始まると、プログラムが軸を動かすので、どちらも使いません。",
    "placement": "置き方によって、作業標準のうち出す手順が変わります。違うと、要る手順が出ない・要らない手順が出ることがあります。",
    "ws_tools": "途中で取りに行くと、取り付けた分割測定機にさわったり、時間がたって温度が変わったりします。最初に全部そろえます。",
    "ws_check": "使う角度の範囲で、このあとの振れの合わせ方と測る範囲が決まります。キズや汚れは、取り付けと値をくるわせます。",
    "ws_plate": "分割測定機の軸を、傾斜の回る中心にそろえてつなぐための台です。振れを見ながら動かせるよう、まだ仮締めにします。",
    "ws_base": "分割測定機の軸の高さを、テーブルのシャフトの高さに近づけるためです。",
    "ws_runout": "シャフトが傾斜の回る中心からずれていると、分割測定機の軸がふられて、角度の値に誤差が入ります。",
    "ws_height": "分割測定機の軸とシャフトの高さがずれたままつなぐと、無理な力がかかって値がくるいます。",
    "ws_air": "重い分割測定機を、エアーで浮かせて軽く動かすためです。止めないと、測っているあいだに動きます。",
    "ws_lever": "くっつけると、テーブルが動いたときに分割測定機が引っぱられて、値がくるいます。",
    "ws_parallel": "ここが 0° の基準になります。このあと、この位置で表示器を 0 にします。",
    "ws_counter": "完了信号は、機械が止まったことを知らせる合図で、そのときの表示器の値が PC に入ります。＋と－が逆だと、ずれの向きが逆に記録されます。",
    "ws_backlash": "分割はバックラッシ補正を 0 にして測る決まりです。補正が入ったままだと、テーブルそのものではなく、機械が補正したあとの値を測ることになります。",
    "ws_record": "品質規格とチェックシートは、出荷の記録です。PC の保存とは別に、決まった用紙に残します。0°合わせをしてから書くのは、社内の作業標準で「測定終了後に原点を押す」と決まっているからです。",
    "ws_after": "分割測定機と表示器をつないだままにすると、センターハイトを測るときに、傾斜の角度を表示器で正しく合わせられます。",
    "fields": "機番は保存するファイルの名前に、温度はバックラッシの規格を決めるのに、名前はだれが測ったかの記録に使います。",
    "dial_mem": "メモリ運転は、機械に入れたプログラムを動かすモードです。測定プログラムは、このモードで動かします。",
    "prog_select": "機械には、プログラムがいくつも入っています。今回動かす測定プログラムを、番号で選びます。",
    "override": "このつまみは、軸が移動する速さの割合です。ふだんは 25% です。100% は、オイルが入っているのを確かめてからにします。",
    "axis_off": "2軸のテーブルで、測らない方の軸が有効のままだと、まちがえてその軸を動かすことがあります。"
                "傾斜と回転を取り違えて動かすとケガをするので、測る軸だけ有効にします。",
    "start1": "歯車にはすき間（バックラッシ）があり、どちら向きに寄っているかで角度が少し変わります。"
              "測る前に振り動作で片側に寄せておくと、毎回同じ条件で測れます。"
              "PC は取込を始めたあとに来た値だけを受け取るので、PC の用意が先、機械の起動があとです。",
    "counter0": "測るのは、最初の位置から見た角度のずれです。機械が止まったこの位置を 0 にして、基準にします。",
    "start2": "ここから機械が決まった角度ずつ動き、止まるたびに、表示器の値が PC に入ります。",
    "measuring": "測っているのは、1度の 3600 分の1（秒）の小さなずれです。テーブルや測定器にさわると、そのゆれが値に入ります。",
    "summary": "保存する前に、測った結果を見ます。測定が終わったら［原点を押す］（旧アプリの「原点」＝0°合わせ）で、傾きを直し、0°の点を 0 に合わせてから精度を読みます。規格を超えた項目があれば、保存せずに測り直すこともできます。",
    "result": "保存すると、検査の記録として残り、あとから見たり印刷したりできます。名前は「機番＋末尾の記号」です。",
    "rz_return": "このあとフルクロで使う製品なら、機械の設定をフルクロにもどしておきます。",
    "open_past": "保存した結果は、型式や機番でさがして、いつでも見直せます。",
    "rn_intro": "ホイールは歯車そのもの、ウォームは歯車を回す側の精度です。条件が違うので、別々に測ります。",
    "rn_jig": "治具が振れていると、XR20-W の軸がテーブルの中心からずれて、測る角度に誤差が入ります。",
    "rn_xr20": "XR20-W は、テーブルが回った角度をレーザーで読む測定器です。しっかり固定しないと、測っているうちに動きます。",
    "rn_tripod": "レーザーが動かないように、安定した三脚で固定します。",
    "rn_laser": "電源を入れてすぐは照射が安定しません。水平が出ていないと、光線が XR20-W に正しく当たりません。",
    "rn_layout_t": "三脚を立てる前に並べ方を知っておくと、水平を出したあとで動かさずに済みます。",
    "rn_layout_r": "三脚を立てる前に並べ方を知っておくと、水平を出したあとで動かさずに済みます。",
    "rn_shutter_t": "細い光にすると、返ってきた光が白い所のどこに当たったかが、赤い点ではっきり見えます。",
    "rn_shutter_r": "細い光にすると、返ってきた光が白い所のどこに当たったかが、赤い点ではっきり見えます。",
    "rn_knobs": "どのつまみで光がどちらに動くかを先に知っておくと、次の頁からの合わせで迷いません。",
    "rn_interf_t": "干渉計の穴の真ん中を光が通らないと、2本に分かれた光が欠けて、信号が弱くなります。",
    "rn_interf_r": "干渉計の穴の真ん中を光が通らないと、2本に分かれた光が欠けて、信号が弱くなります。",
    "rn_face_t": "頭がななめのまま合わせると、返りの光がずれて、測る途中で光が切れます。",
    "rn_face_r": "頭がななめのまま合わせると、返りの光がずれて、測る途中で光が切れます。",
    "rn_mount_t": "XR20-W の回る中心が、測る軸の中心からずれていると、測る角度に誤差が入ります。",
    "rn_flip_t": "返りの光がレーザーに戻って、はじめて角度が測れます。出口の白い所は、返りの光がどこに戻ったかを見るためのものです。",
    "rn_flip_r": "返りの光がレーザーに戻って、はじめて角度が測れます。出口の白い所は、返りの光がどこに戻ったかを見るためのものです。",
    "rn_signal": "信号が弱い（黄）と精度が下がり、遮られる（赤）と測定は失敗します。測る範囲の全体で緑を保つ決まりです。",
    "rn_pc": "レーザーか XR20-W が PC につながっていないと、CARTO は測り始められません。XR20-W が切れると、測定が途中で失敗します。",
    "rn_status": "表示の意味が分からないまま測ると、途中で失敗して、測り直しになります。",
    "rn_start_angle": "最初の角度で光線が切れていると、測っている途中で失敗して、最初からやり直しになります。",
    "rn_rot_start": "信号が弱い（黄）ままで測ると、精度が下がります。赤だと、その点は取れません。",
    "rn_settings": "条件の意味を知っておくと、CARTO の画面に出る言葉（オーバーラン・安定時間など）で迷いません。",
    "rn_prepare": "リファレンスと名前が合っていないと、測れなかったり、結果が取り込めなかったりします。",
    "rn_prepare_r": "リファレンスと名前が合っていないと、測れなかったり、結果が取り込めなかったりします。",
    "rn_hands_off": "アプリが CARTO を操作している間に人が触ると、操作がずれて測定が失敗します。",
    "rn_run": "CARTO の操作（条件の入力・開始・切り替え）をアプリがするので、人は機械の起動だけに集中できます。",
    "rn_done": "このアプリで読み込むと、ほかの測定と同じ形の結果と検査表が出せます。",
    "cond_kind": "測るもの（分割・再現性）と、回転か傾斜かで、入れる値が変わります。",
    "cond_div": "分割は、テーブルを同じ角度ずつ回して、止まった角度のずれを測ります。刻みで、測る位置の数が決まります。",
    "cond_rep": "再現性は、同じ角度に何回も止めて、止まる位置のばらつきを測ります。",
    "cond_reg": "登録すると、次から同じ型式を入れただけで、この値が自動で入ります（人による違いが出ません）。",
}
for _s in STEPS:
    _s.setdefault("why", WHY.get(_s["id"], ""))

# ------------------------------------------------------------------ 現場で足した手順（2026-12-15 設計 §5。段3）
# 足せるのは「やりました」を押して進む手順（kind=machine・detect なし）と「見るだけ」（kind=info）の2種類だけ。
# 出す条件は札から選ぶ（自由な式は書けない＝出ない手順・行き止まりを現場で作れない）。
ADDED_TAGS = {
    "いつも": lambda c: True,
    "傾斜を測るとき": lambda c: bool(c.get("tilt")),
    "回転を測るとき": lambda c: not c.get("tilt"),
    "2軸のとき": lambda c: bool(c.get("axis_other")),
    "機械につなぐ道": lambda c: not c.get("skip_machine") and not c.get("drive_unit"),
    "つながない道": lambda c: bool(c.get("skip_machine")) and not c.get("drive_unit"),
    "駆動装置のとき": lambda c: bool(c.get("drive_unit")),
    "駆動装置でないとき": lambda c: not c.get("drive_unit"),
    "分割を測るとき": lambda c: (c.get("cond_kind") or "") in ("division", "one", ""),
    "再現性を測るとき": lambda c: (c.get("cond_kind") or "") in ("repeat", "one"),
    "その製品で最初の1回だけ": lambda c: (c.get("rz_unit") or 1) < 2 and not c.get("rz_pos"),
}
# ------------------------------------------------------------------ 出し先（2026-12-15 設計 §2。easy_dest.py）
# 組み込みの手順で出し先を変えられるのは ASSIGNABLE だけ（人が「やりました」で進む作業標準 ws_*。機械を読む ws_backlash は入れない）。
ASSIGNABLE = ("ws_tools", "ws_check", "ws_plate", "ws_base", "ws_runout", "ws_height", "ws_air", "ws_lever",
              "ws_parallel", "ws_counter", "ws_record", "ws_after")
DEFAULT_DEST = "測るもの=傾斜"                      # 元の出し先（今までの「傾斜を測るとき」）
_ASSIGN = {}


def set_assignments(assign):
    """{手順の名前: 組のリスト(easy_dest)}。流れに入るとき1回（set_added_steps と同じ）。名簿に無い手順は無視する。"""
    _ASSIGN.clear()
    for sid, groups in (assign or {}).items():
        if sid in ASSIGNABLE and groups is not None:
            _ASSIGN[sid] = groups


def vertical_asked():
    """出し先に「横置きと縦置きを分ける」ものが1つでもあるか（あるときだけ置き方を聞く。無ければ頁は増えない）。"""
    both = {"横置き回転", "縦置き回転"}
    for groups in _ASSIGN.values():
        for g in groups:
            ls = g.get("測るもの")
            if ls and len(ls & both) == 1:
                return True
    return False


def dest_ok(step_id, ctx):
    """名簿の手順の出し先に、今の状態が当たるか（直していなければ元の出し先＝傾斜を測るとき）。"""
    g = _ASSIGN.get(step_id)
    if g is None:
        return bool((ctx or {}).get("tilt"))
    return easy_dest.evaluate(g, ctx)


def dest_text(step_id):
    """いまの出し先の書き方（元のままなら元の書き方）。"""
    g = _ASSIGN.get(step_id)
    return easy_dest.format(g) if g is not None else DEFAULT_DEST


ADDED_START = 501
ADDED_KINDS = {"やりました": "machine", "見るだけ": "info"}


def added_needed(s, ctx):
    if s.get("dest") is not None:                    # 新しい書き方の出し先（easy_dest）
        return easy_dest.evaluate(s["dest"], ctx)
    return all(ADDED_TAGS[t](ctx or {}) for t in s.get("tags", ()) if t in ADDED_TAGS)


def set_added_steps(specs):
    """現場で足した手順を STEPS の中に入れる（前に入れたものは外す）。流れに入るとき（ホームにいるとき）だけ呼ぶこと。
    spec: {"number","kind"(やりました/見るだけ),"anchor"(手順の名前),"side"(前/後),"tags","title","lines","why","state"}。
    置く場所の手順が無い・ホームより前・休みのものは入れない。番号の順に入れる（足した手順を目印にもできる）。
    STEPS・INDEX は同じ物のまま中身を入れ替える（ほかのファイルが持っている参照を壊さない）。"""
    STEPS[:] = [x for x in STEPS if not x.get("added")]
    for sp in sorted(specs or [], key=lambda x: x["number"]):
        if sp.get("state") == "休み" or sp.get("kind") not in ADDED_KINDS:
            continue
        idx = {x["id"]: i for i, x in enumerate(STEPS)}
        a = sp.get("anchor")
        if a not in idx or a == "home":
            continue
        base = STEPS[idx[a]]
        sid = "add%d" % sp["number"]
        d = dict(id=sid, ch=base.get("ch"), fl=dict(base.get("fl") or {}), kind=ADDED_KINDS[sp["kind"]], added=True, art="scene",
                 title=sp["title"], lines=list(sp.get("lines") or []), why=sp.get("why", ""), tags=tuple(sp.get("tags") or ()), dest=sp.get("dest"))
        if sp["kind"] == "見るだけ":
            d["button"] = "次へ ▶"
        STEPS.insert(idx[a] + (0 if sp.get("side") == "前" else 1), d)
    INDEX.clear()
    INDEX.update({x["id"]: i for i, x in enumerate(STEPS)})


KIND_MARK = {"回転": "R", "傾斜": "T"}      # 操作盤の軸選択のつまみの上の、手書きの印

# 「軸取り外し」のスイッチの、有効（軸を使う）の向き。下向きが有効（利用者が確かめた。2026-11-26 14:05）。
DETACH_ON_SIDE = "下"


def detach_lines(axes=()):
    """「軸取り外し」を有効にする手順の文。axes=[(種別, 軸の文字)]（アプリが決めた軸。分からなければ空）。戻り値 (題, 行)。"""
    axes = [(str(k or ""), str(a or "").upper()) for k, a in (axes or []) if a]
    side = DETACH_ON_SIDE
    if not axes:
        return ("使う軸の「軸取り外し」を、有効にする",
                [f"操作盤の「軸取り外し」の列で、測る軸のスイッチを、{side}向き（有効）にします。",
                 "ほかの軸（測らない軸）は、取り外した状態のままにします。"])
    names = "・".join(f"{a}軸" for _k, a in axes)
    what = "と".join(f"「{a}軸」{('（' + k + '）') if k else ''}" for k, a in axes)
    return (f"{names}の「軸取り外し」を、有効にする",
            [f"操作盤の「軸取り外し」の列の{what}のスイッチを、{side}向き（有効）にします。",
             "軸は、アプリがこの製品に合わせて決めました。ほかの軸（測らない軸）は、取り外した状態のままにします。"])


def origin_axes(axes=(), ref_axes=None):
    """原点にもどす軸 [(種別, 軸の文字)]。決め直しが要ると分かっている軸があれば、その軸だけ。"""
    axes = [(str(k or ""), str(a or "").upper()) for k, a in (axes or []) if a]
    if ref_axes:
        want = {str(a).upper() for a in ref_axes if a}
        hit = [x for x in axes if x[1] in want]
        axes = hit or axes
    return axes


def origin_lines(axes=(), ref_axes=None):
    """原点にもどす手順の文。axes=[(種別, 軸の文字)]（アプリが決めた軸。分からなければ空）。
    ref_axes=原点の決め直しが要ると分かっている軸の文字（None＝分からない → 決めた軸を全部出す）。
    戻り値 (題, 行のリスト)。軸の名前は、アプリが決めたものをそのまま出す（人に探させない）。"""
    axes = origin_axes(axes, ref_axes)
    if not axes:
        return ("測る軸を、原点にもどす",
                ["軸選択のつまみを、製品をつないだ軸に合わせます（つまみの上の手書きの印は、R＝回転・T＝傾斜）。",
                 "「＋送り」のボタンを、テーブルが止まるまで押し続けます。"])
    if len(axes) == 1:
        k, a = axes[0]
        return (f"{a}軸を、原点にもどす",
                [f"軸選択のつまみを「{a}軸」に合わせます（この製品{('（' + k + '）') if k else ''}をつないだ軸。アプリが決めました）。",
                 "「＋送り」のボタンを、テーブルが止まるまで押し続けます。"])
    names = "・".join(f"{a}軸" for _k, a in axes)
    lines = [f"{'①②③④'[i]} 軸選択のつまみを「{a}軸」{('（' + k + '）') if k else ''}に合わせて、「＋送り」を止まるまで押し続けます。"
             for i, (k, a) in enumerate(axes[:4])]
    lines.append("軸は、アプリが決めたものです。1つずつ行います。")
    return (f"{names}を、原点にもどす", lines)


def step(step_id):
    return STEPS[INDEX[step_id]]


# ------------------------------------------------------------------ 機械の状態

def machine_state(status=None, alarms=None, *, online=False, detached=None, backlash=None, prog=None, rapid=None):
    """読んだ値から st を作る。status は cnc_statinfo の {"values":{…}}、alarms は [{"code":…}]。
    読めていないものは None。"""
    vals = (status or {}).get("values") or {}
    codes = [str(a.get("code", "")) for a in (alarms or [])]
    return {
        "online": bool(online and status is not None),
        "emergency": vals.get("emergency"),
        "aut": vals.get("aut"),
        "run": vals.get("run"),
        "alarm": vals.get("alarm"),
        "pw": any(c.startswith("PW") for c in codes),   # PW0000（電源を入れ直してください）など
        # 取り外し中の軸の文字（操作盤のスイッチ＝PMC の G0124/F0110 から）。None=読めていない
        "detached": None if detached is None else [str(a).upper() for a in detached],
        # 軸の文字 → {"1851": 値, "1852": 値}（作業標準の「バックラッシ補正が 0 か」で読むときだけ。None=読んでいない）
        "backlash": None if backlash is None else {str(k).upper(): dict(v or {}) for k, v in backlash.items()},
        # いま呼び出してあるプログラム番号（メイン）と、早送りオーバーライド（%）。None=読めていない／読んでいない
        "prog_main": None if prog is None else prog,
        "rapid": None if rapid is None else rapid,
        "codes": codes,
        # None=読めていない（空の一覧=アラームなし とは別）
        "alarms": None if alarms is None else
        [{"code": str(a.get("code", "")), "text": str(a.get("text", "")),
          "type": a.get("type"), "no": a.get("no"), "axis": a.get("axis")} for a in alarms],
    }


def detached_axes(names, g124, f110):
    """PMC の G0124（取り外しの指令 DTCHx）・F0110（取り外し完了 MDTCHx）から、取り外し中の軸の文字。
    どちらかのビットが立っていれば取り外し中とみる（スイッチを動かした直後の途中も含める）。
    names は軸の名前の並び（1軸目から）。8軸まで。"""
    bits = (int(g124 or 0) | int(f110 or 0)) & 0xFF
    return [str(n).upper() for i, n in enumerate(list(names or [])[:8]) if bits >> i & 1]


def detach_status_line(axes, detached):
    """取り外しの手順に出す、機械を読んだ結果の1行。読めないときは空（人が写真で確かめる）。"""
    if detached is None:
        return ""
    want = [str(a or "").upper() for _k, a in (axes or []) if a]
    if want:
        off = [a for a in want if a in detached]
        if off:
            return "機械から読んだ結果: " + "・".join(f"{a}軸" for a in off) + " は、まだ取り外し中です。"
        return "機械から読んだ結果: " + "・".join(f"{a}軸" for a in want) + " は、有効になっています。"
    if detached:
        return "機械から読んだ結果: いま取り外し中の軸は " + "・".join(f"{a}軸" for a in detached) + " です。"
    return "機械から読んだ結果: 取り外し中の軸はありません。"

RAPID_G = 14                         # 早送りオーバーライドの PMC 信号 G0014（ROV1=bit0・ROV2=bit1）。標準の使い方で、機械ごとのラダーで違うことがある（実機未確認）
RAPID_TEXT = {100: "100%", 50: "50%", 25: "25%", 0: "F0（ゼロ）"}


def rapid_from_g14(byte):
    """G0014 の1バイトから早送りオーバーライド（%）。ROV2 ROV1: 00=100%・01=50%・10=25%・11=F0（FANUC の標準。機械のラダーで違うことがある）。"""
    return {0: 100, 1: 50, 2: 25, 3: 0}[int(byte or 0) & 3]


def rapid_line(rapid, trusted=False):
    """早送りの手順の「機械の様子」の1行 (kind, 文) か None。trusted でないうちは、読んだ値を見せるだけ（人が確かめて押す）。"""
    if rapid is None:
        return None
    name = RAPID_TEXT.get(rapid, f"{rapid}%")
    tail = "" if trusted else "（機械の信号を読んだ値です。つまみの目盛りも目で確かめてから「やりました」を押します）"
    if rapid == 25:
        return ("ok", f"機械を読んだ結果: 早送りは 25% です{tail}")
    if rapid == 100:
        return ("stop", f"機械を読んだ結果: 早送りが 100% です。ふだんは 25% です。100% にするのは、製品にオイルが入っていると確かめたときだけです{tail}")
    return ("wait", f"機械を読んだ結果: 早送りは {name} です。25% に合わせます{tail}")


def prog_line(expected, main):
    """プログラムを呼び出す手順の「機械の様子」の1行 (kind, 文) か None。"""
    if main is None:
        return None
    if expected is None:
        return ("wait", f"機械を読んだ結果: いま呼び出してあるのは O{int(main):04d} です")
    if int(main) == int(expected):
        return ("ok", f"機械を読んだ結果: O{int(expected):04d} が呼び出されています")
    return ("wait", f"機械を読んだ結果: いま呼び出してあるのは O{int(main):04d} です。O{int(expected):04d} を呼び出します")


BACKLASH_PARAMS = ("1851", "1852")      # バックラッシ補正量／早送りのときのバックラッシ補正量（作業標準: 分割は 0 で測る）


def _num(v):
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def backlash_state(axes, backlash):
    """測る軸の 1851・1852 を読んだ結果 → (状態, [(軸, 番号, 値)] 0 でないもの)。
    状態: "zero"（全部 0）/ "nonzero"（0 でないものがある）/ "unknown"（読めていない・測る軸が分からない）。"""
    axes = [str(a or "").upper()[:1] for a in (axes or []) if a]
    if not axes or backlash is None:
        return "unknown", []
    bad, unread = [], False
    for a in axes:
        got = backlash.get(a)
        if not got:
            unread = True
            continue
        for no in BACKLASH_PARAMS:
            v = _num(got.get(no))
            if v is None:
                unread = True
            elif v != 0:
                bad.append((a, no, got.get(no)))
    if bad:
        return "nonzero", bad
    return ("unknown", []) if unread else ("zero", [])


def backlash_rows(axes, backlash):
    """絵に出す [(軸の文字, 番号, 値 or None)]。"""
    axes = [str(a or "").upper()[:1] for a in (axes or []) if a]
    if not axes and backlash:
        axes = sorted(backlash)
    out = []
    for a in axes:
        got = (backlash or {}).get(a) or {}
        for no in BACKLASH_PARAMS:
            out.append((a, no, got.get(no)))
    return out


def backlash_line(axes, backlash):
    """バックラッシ補正の手順の「機械の様子」の1行 (kind, 文)。"""
    state, bad = backlash_state(axes, backlash)
    names = "・".join(f"{str(a).upper()[:1]}軸" for a in (axes or []) if a)
    if not names:
        return ("wait", "測る軸が分かりません。操作盤のパラメータの画面で 1851・1852 を見て、0 なら「やりました」を押します")
    if state == "zero":
        return ("ok", f"機械を読んだ結果: {names}の 1851・1852 は 0 です")
    if state == "nonzero":
        vals = "　".join(f"{a}軸 {no}={v}" for a, no, v in bad)
        return ("stop", f"0 ではありません（{vals}）。パラメータ表に書いてあるか確かめてから、0 にします")
    if backlash is None:
        return ("wait", "機械から読んでいます…")
    return ("wait", f"{names}の 1851・1852 を読めませんでした。操作盤のパラメータの画面で見て、0 なら「やりました」を押します")


OFFLINE = machine_state(None, None, online=False)


def is_done(detect, st, track=None):
    """機械の状態から「できた」か。None=読めない（人が押す）。track は手順に入ってからの記録 {"offline":bool, "ran":bool}。"""
    track = track or {}
    if detect == "online":
        return bool(st["online"])
    if not st["online"]:
        return False
    if detect == "estop_off":
        return st["emergency"] == 0
    if detect == "estop_on":
        return st["emergency"] == 1
    if detect == "aut_mdi":
        return st["aut"] == AUT_MDI
    if detect == "aut_mem":
        return st["aut"] == AUT_MEM
    if detect == "aut_ref":
        return st["aut"] == AUT_REF
    if detect == "running":                          # 一度でも動いたら済み（振りは一瞬で、M00 で止まる。2026-12-12 29号機）
        return st["run"] == RUN_RUNNING or bool(track.get("ran"))
    if detect == "cycled":
        return bool(track.get("offline")) and not st["pw"]
    if detect == "prog_called":                      # 呼び出してあるメインのプログラム番号が、アプリが送った番号（track["prog"]）と同じ
        exp, main = track.get("prog"), st.get("prog_main")
        return exp is not None and main is not None and int(main) == int(exp)
    if detect == "rapid_25":                         # 早送りが 25%（機械の信号 G0014 を信じてよいと設定したときだけ。ふだんは人が押す）
        return bool(track.get("rapid_trusted")) and st.get("rapid") == 25
    if detect == "backlash_zero":                    # 測る軸（track["axes"]）の 1851・1852 が、ぜんぶ 0
        return backlash_state(track.get("axes"), st.get("backlash"))[0] == "zero"
    if detect == "other_off":                        # 測らない軸（track["other"]）が、ぜんぶ取り外し中
        det, other = st.get("detached"), track.get("other") or []
        return det is not None and bool(other) and all(str(a).upper() in det for a in other)
    if detect == "used_on":                          # 使う軸（track["used"]）が、ぜんぶ有効（取り外し中でない）。2026-12-12
        det, used = st.get("detached"), track.get("used") or []
        return det is not None and bool(used) and not any(str(a).upper() in det for a in used)
    return False


def note_run(detect, st, track):
    """起動の手順で、機械が動いたのを覚える（0.5 秒ごと）。動いている（STRT）のが見えたとき、
    または入ったときリセットだった運転の状態が、止まり（STOP・HOLD。M00 で止まった）に変わったとき。"""
    if detect != "running" or not st.get("online") or track is None:
        return
    run = st.get("run")
    if run == RUN_RUNNING or (track.get("run0") == 0 and run in (1, 2)):
        track["ran"] = True


def can_detect(detect, st):
    """この状態で「できた」を機械から読めるか。読めない値のとき、人が押す小さなボタンを出す。"""
    if not st["online"]:
        return detect == "online"
    if detect in ("other_off", "used_on"):
        return st.get("detached") is not None
    if detect == "backlash_zero":                    # つながっていれば、この手順のあいだ PC が読む（測る軸が分からないときは easy_mode が人のボタンを出す）
        return True
    key = {"estop_off": "emergency", "estop_on": "emergency", "aut_mdi": "aut", "aut_mem": "aut", "aut_ref": "aut", "running": "run"}.get(detect)
    if key is None:
        return detect == "cycled"
    return st[key] is not None


PRE_MACHINE = ("power", "estop", "dial_mdi", "estop_press")


# 駆動装置で測るとき、出さない手順（社内の号機の操作盤・NC のプログラム）。起動・表示器を 0・測るは残す
DRIVE_SKIP = ("params_manual", "axis_on", "cycle_power", "estop_release", "prog_manual", "dial_ref", "jog_origin",
              "dial_mem", "prog_select", "override", "axis_off", "ws_backlash")


def needed(step_id, st, ctx):
    """この手順を出すか。もう済んでいるもの・今回は要らないものは出さない（無駄な画面を出さない）。
    ctx: {"powered_on"（電源の手順を出した）,"cycled"（入れ直した）,"cycled_in_wizard","handoff","skip_machine","counter_reset","finished","saved","missing"}。"""
    ctx = ctx or {}
    s = step(step_id)
    if s.get("added"):
        return added_needed(s, ctx)
    d = s.get("detect")
    if step_id in ("home", "prog_intro", "prog_done", "open_past", "view_result", "output", "alarm_look", "choose",
                   "cond_kind", "cond_done"):
        return True
    if step_id == "cond_reg":                        # 「今回だけ手で入れる」（登録しない）ときは、登録の画面を出さない
        return not ctx.get("cond_once_flow")
    if ctx.get("drive_unit") and step_id in DRIVE_SKIP:
        return False                                 # 駆動装置（モーターと制御装置がセット）: 社内の号機の操作盤の手順は出さない（2026-12-12 利用者）
    if step_id == "ch_switch":
        return (ctx.get("ch_state") or "full") == "semi"
    if step_id == "ch_origin":
        return (ctx.get("ch_state") or "full") in ("semi", "off")
    if step_id.startswith("rn_"):
        if step_id == "rn_start_angle":
            return ctx.get("meter") == "carto" and bool(ctx.get("tilt"))      # 傾斜だけ（開始角へゆっくり寄せる）
        if step_id == "rn_rot_start":
            return ctx.get("meter") == "carto" and not ctx.get("tilt")        # 回転だけ
        if step_id in RN_TILT_ONLY:
            return ctx.get("meter") == "carto" and bool(ctx.get("tilt"))      # 傾斜の並べ方（2本の光が上下）
        if step_id in RN_ROT_ONLY:
            return ctx.get("meter") == "carto" and not ctx.get("tilt")        # 回転の並べ方（2本の光が横）
        return ctx.get("meter") == "carto"
    if step_id == "meter":
        return not (ctx.get("rz_return_mode") or ctx.get("rz_pos") or (ctx.get("rz_unit") or 1) >= 2)
    if ctx.get("meter") == "carto" and step_id in ND287_ONLY:
        return False
    ck = ctx.get("cond_kind") or ""
    if step_id == "cond_div":                        # 分割だけ・両方のとき
        return ck in ("division", "one")
    if step_id == "cond_rep":                        # 再現性だけ・両方のとき
        return ck in ("repeat", "one")
    # ---- 連続測定（フル → セミ）。機械に書く手順は、同じ状態のまま載せ替えたときだけ飛ばす（rz_skip_write）
    if step_id == "rz_plan":
        return bool(ctx.get("rz_active")) and not ctx.get("rz_planned")
    if step_id == "rz_return":
        return bool(ctx.get("rz_can_return")) and not ctx.get("rz_return_mode") and not ctx.get("rz_return_done")
    if step_id == "cond_check" and (ctx.get("rz_pos") or (ctx.get("rz_unit") or 1) >= 2 or ctx.get("rz_return_mode")):
        return False
    params0, prog0 = ctx.get("params") or "auto", ctx.get("prog") or "auto"
    if (step_id == "cond_check" and ctx.get("cond_missing") and not (params0 == "manual" and prog0 == "manual")
            and not ctx.get("handoff") and not ctx.get("skip_machine")):
        return False                                  # 型式は、このあと受注伝票番号から入る（先に型式を聞かない。2026-12-05 写真で見つかった）                                  # 型式・種類は最初の1台の最初に決めた。2つ目の工程・載せ替えでは聞き直さない
    if ctx.get("rz_return_mode") and step_id in ("fields", "dial_mem", "prog_select", "override", "start1", "counter0",
                                                  "start2", "measuring", "summary", "result", "prog_manual", "axis_on", "axis_off"):
        return False                                  # フルへもどすだけ（測らない）
    if ctx.get("rz_skip_write") and step_id in ("power", "estop", "dial_mdi", "estop_press", "machine_in", "params_manual",
                                                "cycle_power", "estop_release", "prog_manual", "dial_ref", "jog_origin", "axis_on"):
        return False
    params, prog = ctx.get("params") or "auto", ctx.get("prog") or "auto"
    if step_id in PRE_MACHINE and params != "manual":
        return False                                  # 自動で書くときは、機械に入れる画面の中でその号機について出す。手で打つときだけ、ここで出す
    if step_id == "params_manual":                   # パラメータは手で打つ（アプリは番号と値の一覧を見せるだけ）
        return params == "manual"
    if step_id == "prog_manual":                     # プログラムは機械の側で用意する（アプリは送らず、測るだけ）
        return prog == "manual"
    if step_id == "power":
        return not st["online"]
    mode = ctx.get("param_estop", "estop_only")     # パラメータを書くときの非常停止（focas_ops.estop_mode）
    if step_id == "estop":                           # 先に解除する順（設定が released_only のときだけ）
        return mode == "released_only" and not (st["online"] and st["emergency"] == 0)
    if step_id == "estop_press":                     # パラメータは非常停止がかかっているときだけ書ける（利用者の決定 2026-11-24）
        return mode == "estop_only" and not (st["online"] and st["emergency"] == 1)
    if step_id == "estop_release":                   # 書き終えたあと、まだ非常停止なら解除する（プログラム送信・運転は解除してから）
        return bool(st["online"] and st["emergency"] == 1) and mode != "released_only"
    if step_id in ("dial_mdi", "dial_mem"):
        return not (st["online"] and is_done(d, st))
    if step_id == "machine_in":                      # 製品・号機を決める頁。準備の仕方（両方手でも）はこの中で聞く
        return True
    origin = bool(ctx.get("powered_on") or ctx.get("cycled") or ctx.get("cycled_in_wizard"))
    if step_id == "cycle_power":
        return bool(st["pw"] or ctx.get("cycled_in_wizard")) and not ctx.get("cycled")
    # 原点にもどす（軸選択を合わせて＋送り）は、ふだんは要らない（利用者 2026-11-26）。
    # 出すのは、書いた結果として原点の決め直しが要ると分かっているときだけ（ctx["ref_needed"]。機械に入れる画面が知らせる）。
    # 手で動かすやり方は、「？ことば」のカード（hand_move）で見られる。
    if step_id == "dial_ref":
        return bool(ctx.get("ref_needed")) and origin and not (st["online"] and is_done(d, st))
    if step_id == "jog_origin":
        return bool(ctx.get("ref_needed")) and origin
    if step_id in ("counter0", "start2"):
        return bool(ctx.get("counter_reset", True))
    if step_id == "placement":                       # 置き方（横置き・縦置き）: 区別する出し先があるときの、回転の最初の1回だけ
        return (bool(ctx.get("ws_on", True)) and not ctx.get("tilt") and not ctx.get("rz_return_mode") and not ctx.get("ws_done")
                and not ctx.get("ws_skip") and not ctx.get("vertical_known") and vertical_asked())
    if step_id.startswith("ws_"):                    # 作業標準（傾斜）: 傾斜を測るとき・設定で出すときだけ
        if step_id == "ws_backlash":                 # 分割・再現性はバックラッシ補正を 0 にして測る決まり: 回転でも、2回目（再現性）でも、測る前に機械を読んで確かめる（2026-12-14 利用者の頼み）
            if ctx.get("params_written"):            # つなぐ道でパラメータを書いた: 1850〜1852 は 0 で書いて読み戻し済み（書く表にまとめた。2026-12-14 ゆうさん）
                return False
            return bool(ctx.get("ws_on", True)) and not ctx.get("rz_return_mode") and not ctx.get("skip_machine")   # 機械につながない「そのほか」「駆動装置」では読めないので出さない
        if not (dest_ok(step_id, ctx) and ctx.get("ws_on", True)) or ctx.get("rz_return_mode"):
            return False
        if step_id == "ws_record":
            return True
        if step_id == "ws_after":                    # 続けてもう1つ測るときは、最後の1回のあとだけ
            return bool(ctx.get("ws_last", True))
        if ctx.get("ws_done"):                       # 準備は1つの製品で最初の1回だけ
            return False
        return not ctx.get("ws_skip")
    if step_id == "axis_off":                        # 2軸テーブルで、測らない軸が分かっているとき。もう取り外してあれば出さない
        other = ctx.get("axis_other") or []
        return bool(other) and not is_done("other_off", st, {"other": other})
    if step_id == "finish":
        return True
    return True


def expected_prog(ctx):
    """はじめてモードが機械に送った（呼び出す）測定プログラムの番号。分からなければ None。"""
    progs = (ctx or {}).get("programs") or ()
    try:
        return int(progs[0]) if progs else None
    except (TypeError, ValueError, IndexError):
        return None


def done_now(step_id, st, ctx, track=None):
    """この手順の「次へ」を押せる状態か（自動で決められるものは機械から、決められないものは人が押す）。"""
    ctx = ctx or {}
    s = step(step_id)
    k = s["kind"]
    if k == "info":
        return True
    if k == "machine":
        d = s.get("detect") or s.get("read")      # read=機械から読めるが、読めなくても人が「やりました」で進める手順（detect とは別）
        if d == "other_off":
            track = dict(track or {}, other=ctx.get("axis_other") or [])
        if d == "used_on":
            track = dict(track or {}, used=ctx.get("axis_used") or [])
        if d == "backlash_zero":
            track = dict(track or {}, axes=ctx.get("ws_axes") or [])
        if d == "prog_called":
            track = dict(track or {}, prog=expected_prog(ctx))
        if d == "rapid_25":
            track = dict(track or {}, rapid_trusted=bool(ctx.get("rapid_trusted")))
        return bool(d) and is_done(d, st, track)
    if step_id == "choose":
        return bool(ctx.get("params")) and bool(ctx.get("prog"))
    if step_id == "cond_check":                       # 登録が無い型式は、「登録する」か「今回だけ手で入れる」を済ませてから
        return not ctx.get("cond_missing") and not ctx.get("kind_missing") and not ctx.get("cond_unreg")
    if step_id == "placement":                        # 先に選んである（前の答え・横置き）。人が見て「このまま進む」を押す
        return ctx.get("vertical") is not None
    if step_id == "rz_plan":
        return bool(ctx.get("rz_order")) and not ctx.get("rz_problems")
    if step_id == "rz_return":
        return bool(ctx.get("rz_return_answered"))
    if step_id == "cond_kind":
        return bool(ctx.get("cond_kind")) and ctx.get("cond_tilt") is not None and not ctx.get("cond_missing")
    if step_id in ("cond_div", "cond_rep"):
        return not ctx.get("cond_missing")
    if step_id == "cond_reg":
        return bool(ctx.get("cond_registered"))
    if step_id == "machine_in":
        return bool(ctx.get("handoff") or ctx.get("skip_machine"))
    if step_id == "fields":
        return not ctx.get("missing")
    if step_id == "measuring":
        return bool(ctx.get("finished"))
    if step_id == "summary":
        return True
    if step_id == "result":
        return bool(ctx.get("saved"))
    if step_id == "open_past":
        return bool(ctx.get("has_data"))
    if k in ("alarm",) or step_id in ("output", "view_result"):
        return True
    return False


def in_flow(step_id, flow):
    return flow in step(step_id)["fl"]


def next_index(i, st, ctx, flow="measure"):
    """i の次に出す手順の位置（その流れに入らないもの・要らないものは飛ばす）。最後なら None。"""
    for j in range(i + 1, len(STEPS)):
        if flow in STEPS[j]["fl"] and needed(STEPS[j]["id"], st, ctx):
            return j
    return None


def first_index(st, ctx, flow="measure"):
    """その流れの最初の手順。"""
    for j in range(len(STEPS)):
        if flow in STEPS[j]["fl"] and needed(STEPS[j]["id"], st, ctx):
            return j
    return None


def chapter_progress(i, flow="measure"):
    """章ごとの進み具合（0〜1）。画面上の棒に使う。i=いまの手順の位置。"""
    names = FLOWS.get(flow, FLOWS["measure"])["chapters"]
    cur = STEPS[i]["fl"].get(flow, 0)
    out = []
    for c in range(len(names)):
        ids = [x["id"] for x in STEPS if x["fl"].get(flow) == c]
        if c < cur:
            out.append(1.0)
        elif c > cur:
            out.append(0.0)
        else:
            n = sum(1 for k in ids if INDEX[k] < i)
            out.append(n / max(1, len(ids)))
    return out


def chapter_count(i, flow, shown):
    """下の数字: 「章の名前 2／4」。shown=いま要る手順の位置の並び（i を含む）。

    全部の通し番号（3／15 → 12／18 → 17／17）は、機械の様子や選び方で全体の数が変わり、
    あとどれだけかの目安にならなかった（2026-12-12）。章の中の番号にする。
    章が無い流れ・手順（ホームなど）は ""。"""
    f = flow if flow in FLOWS else "measure"
    names = FLOWS[f]["chapters"]
    if i not in shown or STEPS[i].get("ch") is None and f not in STEPS[i]["fl"]:
        return ""
    if f not in STEPS[i]["fl"]:
        return ""
    ch = STEPS[i]["fl"][f]
    if ch is None or not (0 <= ch < len(names)):
        return ""
    same = [x for x in shown if STEPS[x]["fl"].get(f) == ch]
    if i not in same:
        return ""
    return f"{names[ch]}　{same.index(i) + 1} ／ {len(same)}"


# 機械を読んで「できた」が分かったら、［次へ］を押さなくても進む手順（2026-12-12 利用者「起動後は機械を読んで自動で次の画面へ」を広げた）。
# 起動（running）は easy_mode._auto_start_next が、取込の様子も見て進める。ここには入れない。
AUTO_NEXT_DETECTS = ("online", "estop_off", "estop_on", "aut_mdi", "aut_mem", "aut_ref", "cycled", "other_off", "used_on", "prog_called", "rapid_25")
AUTO_NEXT_TICKS = 3            # 0.5 秒ごとの見張りで、つづけて何回「できた」なら進むか（1.5 秒。✓ を見せてから進む）


def auto_next(step_id, done0, done_ticks):
    """この手順を、機械を読んで自動で進めるか。done0=入ったときもう「できた」だった（そのときは人が確かめて押す）。"""
    s = step(step_id)
    if s.get("kind") != "machine" or (s.get("detect") or s.get("read")) not in AUTO_NEXT_DETECTS:
        return False
    return (not done0) and done_ticks >= AUTO_NEXT_TICKS


# ------------------------------------------------------------------ 画面に出す一行（いまの機械の様子）

def watch_line(step_id, st, ctx=None, track=None):
    """(kind, 文) か None。kind: wait / ok / stop。機械から読めるものだけ。読めなければ None。"""
    s = step(step_id)
    d = s.get("detect") or s.get("read")
    if s["kind"] != "machine" or not d:
        return None
    if not st["online"] and d in ("prog_called", "rapid_25"):
        return None                                  # 読めないときは何も出さない（人が目で確かめて「やりました」）
    if d == "prog_called":
        track = dict(track or {}, prog=expected_prog(ctx))
    if d == "rapid_25":
        track = dict(track or {}, rapid_trusted=bool((ctx or {}).get("rapid_trusted")))
    done = is_done(d, st, track)
    if d == "backlash_zero":
        if not st["online"]:
            return ("wait", "機械が見えません。操作盤のパラメータの画面で 1851・1852 を見て、0 なら「やりました」を押します")
        return backlash_line((ctx or {}).get("ws_axes"), st.get("backlash"))
    if d == "prog_called":
        return prog_line(expected_prog(ctx), st.get("prog_main"))
    if d == "rapid_25":
        return rapid_line(st.get("rapid"), bool((ctx or {}).get("rapid_trusted")))
    if d == "online":
        return ("ok", "機械が見つかりました") if done else ("wait", "機械をさがしています…")
    if not st["online"]:
        if d == "cycled":
            return ("wait", "電源が切れるのを待っています…" if not (track or {}).get("offline") else "電源が入るのを待っています…")
        return ("wait", "機械が見えません。LAN ケーブルと電源を確かめてください。")
    if d == "estop_off":
        return ("ok", "非常停止がもどりました") if done else ("stop", "非常停止がかかっています")
    if d == "estop_on":
        return ("ok", "非常停止がかかりました") if done else ("wait", "いまは解除されています")
    if d in ("aut_mdi", "aut_mem", "aut_ref"):
        want = {"aut_mdi": "MDI", "aut_mem": "メモリ運転", "aut_ref": "原点復帰"}[d]
        if done:
            return ("ok", f"「{want}」になりました")
        if st["aut"] is None:
            return None
        return ("wait", f"機械は「{aut_name(st['aut'])}」と答えています（数字は {st['aut']}）。つまみが合っているのに進まないときは、下の小さいボタンを押します。")
    if d == "running":
        return ("ok", "機械が動き出しました") if done else ("wait", "PC は待っています")
    if d == "cycled":
        if done:
            return ("ok", "機械とまたつながりました")
        if st["pw"] and not (track or {}).get("offline"):
            return ("wait", "機械の画面に「電源を切ってください」(PW0000)が出ています")
        return ("wait", "電源が入るのを待っています…")
    return None


def aut_name(v):
    return {0: "MDI", 1: "メモリ運転", 3: "記憶編集", 4: "ハンドル", 5: "手動送り", 9: "原点復帰", 10: "リモート"}.get(v, f"その他（{v}）")


# ------------------------------------------------------------------ 中に入れたかんたん作成の案内（絵と短い言葉）
# かんたん作成（受注伝票番号→制御装置→機械に入れる→測定プログラム）の長い説明の代わりに、
# 絵1つ・見出し・短い一言だけを出す。長い文は、止まっているとき（stop）だけ小さく添える（理由が要るため）。
# pic: 絵の名前（easy_mode が easy_art から選ぶ）。kind: do / wait / stop / done

WIZ_TITLES = {1: "受注伝票番号を入れる", 2: "機械（号機）を決める", 3: "機械に入れる", 4: "測定プログラムを入れる"}

# (文に含まれる言葉, 短い一言)。上から順に最初に合ったもの。
_MISSING_SHORT = (
    ("受注伝票番号を入れて", "伝票の番号を入れて「探す」を押す"),
    ("『探す』を押して", "「探す」を押す"),
    ("傾斜／回転", "傾斜か回転に ✓ を入れる"),
    ("FANUC 以外", "この製品は作れません"),
    ("モーターを選んで", "付いているモーターを選ぶ"),
    ("セミクロにできません", "セミクロにできません"),
    ("制御装置（号機）を選んで", "号機を選ぶ"),
    ("BASIC が見つかりません", "元の設定ファイルが見つかりません"),
)
_GUIDE_SHORT = (
    ("非常停止にして書きます", "非常停止を押す"),          # パラメータを書くには、押す（社内の手順）
    ("非常停止ボタンを押して", "非常停止を押す"),
    ("非常停止", "非常停止がかかっています。もどす"),      # プログラムを送る・運転するときは、もどす
    ("機械につながりません", "機械につながりません。電源とケーブルを見る"),
    ("機械につないでいます", "機械につないでいます…"),
    ("控えています", "機械の中身を写しています…"),
    ("機械に書いています", "機械に書いています。さわらないでください"),
    ("元の値に戻しています", "元にもどしています…"),
    ("機械と話しています", "機械と話しています…"),
    ("電源を切って", "電源を入れ直す"),
    ("電源を入れ直して", "電源を入れ直す"),
    ("つなぎ直して続ける", "電源を入れ直して、「つなぎ直して続ける」"),
    ("読み戻したら、送ったものと違", "読み戻すと違いました。「LF のみで送り直す」を押す"),
    ("機械に入らなかった", "入らなかったものがあります"),
    ("もう入っています", "もう入っています ✓"),
    ("機械に、同じ番号で中身の違う", "同じ番号で中身が違うものがあります"),
    ("書けませんでした", "書けませんでした"),
    ("書けなかった", "書けなかった項目があります"),
    ("機械には、もう同じ値", "もう同じ値が入っています ✓"),
    ("機械に書けました", "入りました ✓"),
    ("『この", "「機械に書く」を押す"),
    ("『控えを取る』", "「控えを取る」を押す"),
    ("『つなぐ』を押して", "「つなぐ」を押す"),
    ("『送る』を押す", "「送る」を押す"),
    ("測定プログラムを作れません", "測定プログラムを作れません"),
    ("今は機械に書けません", "今は書けません"),
    ("機械の様子を読めて", "機械の様子を読めません"),
)


def wizard_brief(step, kind="", text="", missing=(), done=False):
    """かんたん作成の今の様子 → {"title","say","pic","kind","detail"}。
    step=1〜4。kind/text は③④の帯（長い文）。missing は①②の足りないもの。done=機械に入れ終えた（測定へ進める）。"""
    title = WIZ_TITLES.get(step, "")
    pic = {1: "product", 2: "table", 3: "auto", 4: "auto"}.get(step, "auto")
    if done:
        return dict(title="入りました", say="下の「測定へ進む」を押す", pic="auto_done", kind="done", detail="")
    if step in (1, 2):
        m = list(missing or [])
        if not m:
            return dict(title=title, say="そろいました。「次へ」を押す", pic=pic, kind="done", detail="")
        say = next((s for key, s in _MISSING_SHORT if key in m[0]), "画面の下の説明を見る")
        return dict(title=title, say=say, pic=pic, kind="do", detail="")
    t = text or ""
    say = next((s for key, s in _GUIDE_SHORT if key in t), "")
    if not say:
        say = {"wait": "待っています…", "stop": "止まっています", "done": "できました ✓", "do": "つぎの操作をする"}.get(kind, "")
    if "電源" in say and "入れ直" in say:
        pic = "power"
    elif "ケーブル" in say or "つなが" in say:
        pic = "scene"
    elif "非常停止を押す" in say:
        pic = "estop_press"
    elif "非常停止" in say:
        pic = "estop"
    return dict(title=title, say=say, pic=pic, kind=kind or "wait", detail=(t if kind == "stop" else ""))


def program_axes(nc):
    """測定プログラムで動かす軸の文字（例 ["X"]）。G04（ドゥエル）の行と ( ) の注釈は数えない。"""
    import re
    if isinstance(nc, (bytes, bytearray)):
        nc = bytes(nc).decode("ascii", "replace")
    found = []
    for line in re.split(r"[;\r\n%]+", str(nc or "")):
        line = re.sub(r"\([^)]*\)", "", line).upper()
        if re.search(r"G0*4(?!\d)", line):
            continue
        for a in re.findall(r"(?<![A-Z])([XYZABC])\s*[-+]?[\d.]", line):
            if a not in found:
                found.append(a)
    return found


def axes_left_on(names, detached, used):
    """測らない（プログラムで動かさない）のに、取り外していない軸。detached が None（読めない）なら None。"""
    if detached is None:
        return None
    used = {str(a).upper() for a in (used or [])}
    off = {str(a).upper() for a in detached}
    return [str(n).upper() for n in (names or []) if str(n).upper() not in used and str(n).upper() not in off]
