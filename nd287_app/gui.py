# -*- coding: utf-8 -*-
"""測定画面（PySide6 + pyqtgraph）

測定モード（画面左上で切替）:
    回転分割   … ホイール0°→360°（閉じ点込み）CW/CCW ＋ ウォームCW/CCW
    傾斜分割   … 開始角度〜終了角度（例 -30°〜+110°）を刻みで CW/CCW ＋ ウォーム
    回転再現性 … 各ブロック（例 0,90,180,270）で CW×N回 → CCW×N回。
                 各ブロックの最大−最小を出し、全ブロックの最大が再現性の結果
    傾斜再現性 … 同上（ブロックは開始〜終了角度の範囲を刻みで設定）

操作の流れ:
    1. 型式・機番・日付・名前・測定温度を入力し、条件を確認して「取込開始」
       （全部そろっていないと取込は始まらない）
    2. データ受け取り状態になる。テーブルを割り出して静止し、ND287のPRINTキー
       （またはX41トリガ）で値を送ると、順番どおりに箱へ入る。「手動取込」でも可
    3. 箱が全部埋まると結果が自動表示される
    4. 「セーブ」で <保存先>/<型式の系列>/<機番>.csv に保存（例 RWE-200 → RWE/12345.csv)
    5. 「ロード」で過去の測定（どのモードでも）を読み戻して再表示
"""

from pathlib import Path
import json
import re
import threading
import time

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
import pyqtgraph as pg

# グラフは白背景・濃い軸にする。黒背景だと印刷で黒インクを大量に消費するため。
pg.setConfigOption("background", "w")
pg.setConfigOption("foreground", "#222222")
pg.setConfigOption("antialias", True)

from .analysis import (
    adjacent,
    band_for_temp,
    composite_backlash_minmax,
    zero_to_cw0,
    composite_backlash_at_zero,
    adjacent_peak,
    deviation_sec,
    pp,
    rep_unwrap,
    repeatability_summary,
    single,
    slope,
    summarize,
)
from . import iso230
from . import outbox as OB
from . import axis_gate
from .pcorr import apply_compensation, compensation_table, zeroed_wheel_series
from .bs_format import (SECTION_TO_SERIES, data_to_doc, doc_to_data, load_bs,
                        save_bs, unpack_dms)
from . import tilt_center
from .ks_format import (
    data_to_doc as ks_data_to_doc,
    doc_to_data as ks_doc_to_data,
    load_ks,
    save_ks,
    tilt_accuracy,
)
from .masters import (
    condition_params,
    load_conditions,
    find_entry,
    formula_minmax,
    load_masters,
    missing_masters,
)
from . import fanuc
from . import easy_flow
from .fanuc import FanucConfig, generate as generate_fanuc
from .firestore_sync import FirestoreSync, build_measurement_doc, overall_judgement
from .pb_sync import make_web_sync
from .link_panel import LinkPanel
from . import controller_import
from . import motor_rules
from . import servo_req
from . import help_text
from .export import (
    MODE_KEY,
    build_save_path,
    judgement_texts,
    load_measurement,
    model_folder,
    repeat_result_rows,
    sanitize_filename,
    save_csv,
    save_repeat_csv,
    series_rows,
)
from . import excel_export, report
from . import carto_import
from . import data_type
from . import work_record as WR
from .themes import (
    DEFAULT_FONT_PT,
    DEFAULT_THEME,
    THEME_NAMES,
    apply_font,
    apply_theme,
)
from .nd287 import ND287Device, deg_to_dms, scan_report
from .switchbot import (
    EXTRA_ROLES,
    bot_for_role,
    duplicate_macs,
    press_role,
    role_label,
    DEFAULT_PATTERNS,
    bot_configured,
    press_bot,
)
from .sequence import (
    CombinedSequence,
    IndexingSequence,
    RepeatabilitySequence,
    SERIES_KEYS,
    SERIES_LABELS,
    rotary_blocks,
    tilt_blocks,
)
from .experiment_ops import focas_cycle_start
from .settings import (
    PROFILE_LABELS,
    app_dir,
    apply_active_profile,
    resolve_save_root,
    save_settings,
)
from . import fanuc_alarms
from . import nc_param
from . import prm_format
from . import fanuc_param
from . import fanuc_pcorr, meldas_pcorr, pcorr_sheet
from . import param_build
from . import ftpserver
from . import focas_backup, focas_client, focas_ops, focas_find
from . import sent_cleanup_ui, sent_programs
from . import wizard_steps as W
from . import flow_guide
from . import main_top
from . import easy_art
from . import wizard_programs as WP
from . import kind_runtime as KR
from . import model_standard
from . import serial_suffix as SS
from .serial_suffix_ui import SuffixPanel
from . import controllers
from . import wizard_probe
from . import machine_decide
from . import semi_convert
from . import seiban_flow
from . import batch_build
from . import param_origin
from . import param_view
from . import xls_param
from . import tokuchu
from . import cautions

ISO230_MODE = "位置決め精度(ISO230)"
MODES = ("回転分割", "傾斜分割", "回転再現性", "傾斜再現性",
         "回転分割+再現", "傾斜分割+再現", ISO230_MODE)

def set_kind_icons(combo, is_tilt_at):
    """一覧の「回転」「傾斜」に絵を付ける（傾斜＝2軸テーブルと傾く矢印、回転＝1軸の円テーブルと回る矢印。2026-12-08 利用者）。"""
    try:
        h = max(16, int(combo.fontMetrics().height() * 1.3))
        combo.setIconSize(QtCore.QSize(int(round(h * 160 / 100)), h))
        icons = {True: main_top.kind_icon(True, h), False: main_top.kind_icon(False, h)}
        for i in range(combo.count()):
            combo.setItemIcon(i, icons[bool(is_tilt_at(i))])
    except Exception:
        pass


# FANUCのコメントに書ける文字は英数字だけなので、モード名のローマ字表記を持つ
MODE_TAGS = {
    "回転分割": "KAITEN BUNKATSU",
    "傾斜分割": "KEISHA BUNKATSU",
    "回転再現性": "KAITEN SAIGEN",
    "傾斜再現性": "KEISHA SAIGEN",
    "回転分割+再現": "KAITEN BUNKATSU-SAIGEN",
    "傾斜分割+再現": "KEISHA BUNKATSU-SAIGEN",
    ISO230_MODE: "ISO230",
}

CURVE_STYLES = {
    "wheel_cw": dict(pen=pg.mkPen("#1f77b4", width=2), symbol="o", symbolSize=5),
    "wheel_ccw": dict(pen=pg.mkPen("#d62728", width=2), symbol="o", symbolSize=5),
    "worm_cw": dict(
        pen=pg.mkPen("#2ca02c", width=2, style=QtCore.Qt.DashLine), symbol="t", symbolSize=6
    ),
    "worm_ccw": dict(
        pen=pg.mkPen("#ff7f0e", width=2, style=QtCore.Qt.DashLine), symbol="t", symbolSize=6
    ),
}

def _legend_label():
    """グラフの上に出す色つき凡例ラベル（グラフ内に置かずカーブに被らせない）。"""
    lab = QtWidgets.QLabel()
    lab.setTextFormat(QtCore.Qt.RichText)
    lab.setAlignment(QtCore.Qt.AlignCenter)
    lab.setStyleSheet("padding:0 6px;")
    return lab


def _plot_box(legend, plot):
    """[凡例ラベル(上) ＋ グラフ] を縦に積んだ小箱。"""
    box = QtWidgets.QWidget()
    bv = QtWidgets.QVBoxLayout(box)
    bv.setContentsMargins(0, 0, 0, 0)
    bv.setSpacing(0)
    bv.addWidget(legend, 0)
    bv.addWidget(plot, 1)
    return box


def _legend_html(pairs):
    """[(名前, 色)] → 色つき●つきの凡例HTML。"""
    return "　".join(
        f'<span style="color:{c};">●</span> {name}' for name, c in pairs)


def rep_scatter_xy(rep_points, rep_data):
    """再現の読みを、グラフの点 {"cw": (x, y), "ccw": (x, y)} にする（x=指令角度、y=偏差["]）。"""
    xs = {"cw": [], "ccw": []}
    ys = {"cw": [], "ccw": []}
    for (dirn, i), vals in (rep_data or {}).items():
        if rep_points is None or i >= len(rep_points) or dirn not in xs:
            continue
        angle = rep_points[i]
        for v in vals:
            xs[dirn].append(angle)
            ys[dirn].append((rep_unwrap(angle, v) - angle) * 3600.0)
    return {k: (xs[k], ys[k]) for k in xs}


REP_COLORS = {"cw": "#1f77b4", "ccw": "#d62728"}


def report_pages(document, printer=None):
    """文書を印刷したら何枚になるか。QTextDocument.print_ と同じく、紙の印刷できる所に
    上下左右 2cm の余白を取って組む（96dpi 換算）。printer が無いときは A4 横で数える。
    実物の字はプリンタで少し太ることがあるので、高さは少しだけ控えめに見る。"""
    from PySide6.QtPrintSupport import QPrinter
    if printer is None:
        printer = QPrinter(QPrinter.HighResolution)
        printer.setPageSize(QtGui.QPageSize(QtGui.QPageSize.A4))
        printer.setPageOrientation(QtGui.QPageLayout.Landscape)
    dx, dy = max(1, printer.logicalDpiX()), max(1, printer.logicalDpiY())
    w, h = printer.width() * 96.0 / dx, printer.height() * 96.0 / dy
    clone = document.clone()
    margin = int((2 / 2.54) * 96)
    fmt = clone.rootFrame().frameFormat()
    fmt.setLeftMargin(margin); fmt.setRightMargin(margin)
    fmt.setTopMargin(margin); fmt.setBottomMargin(margin)
    clone.rootFrame().setFrameFormat(fmt)
    clone.setPageSize(QtCore.QSizeF(w, h - 12))
    return clone.pageCount()


def common_y_range(devs, keys=("wheel_cw", "wheel_ccw", "worm_cw", "worm_ccw")):
    """ホイールとウォームの縦軸をそろえる範囲 (下, 上)。値が無ければ None。少し余白を付ける。"""
    vals = []
    for k in keys:
        ser = (devs or {}).get(k)
        if ser and len(ser[1]):
            vals.extend(float(v) for v in ser[1] if v is not None and np.isfinite(v))
    if not vals:
        return None
    lo, hi = min(vals), max(vals)
    pad = max((hi - lo) * 0.06, 1.0)
    return lo - pad, hi + pad


def graph_y_ranges(devs, tilt):
    """(ホイールの縦軸, ウォームの縦軸)。回転は2つを同じ数字にそろえる（2026-12-05）。
    傾斜はそれぞれの値に合わせる（2026-12-18 利用者「傾斜のウォームのグラフはウォーム単体で見やすいような倍率にしていい」）。"""
    if not tilt:
        both = common_y_range(devs)
        return both, both
    return (common_y_range(devs, ("wheel_cw", "wheel_ccw")),
            common_y_range(devs, ("worm_cw", "worm_ccw")))


def mark_adjacent_peak(plot, t, d, spec=None, with_label=True):
    """系列(t,d)の「隣接誤差が最大の点」にひし形マーク＋値ラベルを付ける。

    規格(spec)超えなら赤、規格内なら紫。グラフ上で「隣接が外れている場所はここ」
    を示す。戻り値: 追加したプロット要素のリスト（消すときに使う）。
    """
    import numpy as _np
    if spec is None:
        spec = ADJACENT_SPEC
    t = _np.asarray(t, dtype=float)
    d = _np.asarray(d, dtype=float)
    if len(d) < 3:
        return []
    peak = adjacent_peak(d)
    if peak is None:
        return []
    idx, val = peak
    x, y = float(t[idx]), float(d[idx])
    over = spec is not None and val > spec
    color = "#dc2626" if over else "#7c3aed"
    items = [plot.plot([x], [y], pen=None, symbol="d", symbolSize=15,
                       symbolBrush=color, symbolPen=pg.mkPen("k", width=1))]
    if with_label:
        txt = pg.TextItem(f'隣接 {val:.1f}"', color=color, anchor=(0.5, 1.4))
        txt.setPos(x, y)
        plot.addItem(txt)
        items.append(txt)
    return items


BAUDRATES = ["1200", "2400", "4800", "9600", "19200", "38400", "57600", "115200"]

META_KEYS = {
    "wheel_pitch": "ホイール刻み[°]",
    "blocks": "ブロック数",
    "worm_pitch": "ウォーム刻み[°]",
    "worm_range": "ウォーム範囲[°]",
    "worm_start": "ウォーム開始[°]",
    "wheel_start": "開始角度[°]",
    "wheel_end": "終了角度[°]",
    "repeats": "回数",
    "rep_start": "再現開始[°]",
    "rep_end": "再現終了[°]",
    "date": "日付",
    "operator": "名前",
    "temperature": "測定温度[°C]",
    "comment": "コメント",
    "blcorr": "バックラッシ補正[秒]",
}

SERIES_METRIC_HEADERS = ["系列", "精度PP", "単一誤差", "隣接誤差", "傾き"]
# 精度結果は2つの表に分ける（横を狭く・縦を長くしてグラフを広げる）。
# 上＝精度PPと傾き、下＝単一誤差と隣接誤差。
PP_SLOPE_HEADERS = ["系列", "精度PP", "傾き"]
SINGLE_ADJ_HEADERS = ["系列", "単一誤差", "隣接誤差"]

# 統一規格[秒]（全型式共通）。単一誤差≦5、隣接誤差≦10。
SINGLE_SPEC = 5.0
ADJACENT_SPEC = 10.0
REPEAT_HEADERS = ["ブロック", "角度", "CW範囲", "CCW範囲"]


class SettingsDialog(QtWidgets.QDialog):
    """通信（ポート・ボーレート・パリティ）と保存先の設定"""

    def __init__(self, parent, settings):
        super().__init__(parent)
        self.setWindowTitle("設定")
        # 縦に長くなりすぎないよう、左右2列に分ける（左=通信/保存先、右=SwitchBot）
        form = QtWidgets.QFormLayout()

        self.e_port = QtWidgets.QLineEdit(str(settings.get("port", "auto")))
        self.e_port.setToolTip("auto = 自動で探します。COM3 のように直接指定もできます")
        self.e_baud = QtWidgets.QComboBox()
        self.e_baud.addItems(BAUDRATES)
        self.e_baud.setEditable(True)
        self.e_baud.setCurrentText(str(settings.get("baudrate", 9600)))
        self.e_parity = QtWidgets.QComboBox()
        self.e_parity.addItems(["E", "N", "O"])
        self.e_parity.setCurrentText(str(settings.get("parity", "E")))

        self.e_theme = QtWidgets.QComboBox()
        self.e_theme.addItems(THEME_NAMES)
        self.e_theme.setCurrentText(str(settings.get("ui_theme", DEFAULT_THEME)))
        self.e_theme.setToolTip("画面の見た目です。OKを押すとすぐ変わります")
        self.e_font = QtWidgets.QSpinBox()
        self.e_font.setRange(5, 22)
        self.e_font.setSuffix(" pt")
        self.e_font.setValue(int(settings.get("ui_font_pt", DEFAULT_FONT_PT)))
        self.e_font.setToolTip("画面全体の文字サイズです。OKを押すとすぐ変わります")
        self.c_comp_bl = QtWidgets.QCheckBox("ホイール/ウォーム単品のバックラッシも表示")
        self.c_comp_bl.setChecked(bool(settings.get("show_component_backlash", False)))
        self.c_comp_bl.setToolTip("ふだんは総合バックラッシだけ出します。ONにすると単品も参考として出します")

        root_row = QtWidgets.QHBoxLayout()
        self.e_root = QtWidgets.QLineEdit(str(settings.get("save_root", "測定データ")))
        b_browse = QtWidgets.QPushButton("参照...")
        b_browse.clicked.connect(self.browse_root)
        root_row.addWidget(self.e_root)
        root_row.addWidget(b_browse)

        bs_row = QtWidgets.QHBoxLayout()
        self.e_bs_root = QtWidgets.QLineEdit(str(settings.get("bs_save_root", "")))
        self.e_bs_root.setToolTip(
            "旧形式(.BS/.KS)の保存先（検査表システムのデータフォルダ）。空にすると書きません"
        )
        b_bs_browse = QtWidgets.QPushButton("参照...")
        b_bs_browse.clicked.connect(self.browse_bs_root)
        bs_row.addWidget(self.e_bs_root)
        bs_row.addWidget(b_bs_browse)

        # 各種条件CSVの場所（相対ならアプリフォルダ基準）
        self.e_conditions = self._make_file_row(
            settings.get("conditions_csv", r"マスタ/測定条件.csv"), "測定条件CSVを選択"
        )
        self.e_judgement = self._make_file_row(
            settings.get("judgement_csv", r"マスタ/合否判定.csv"), "合否判定CSVを選択"
        )
        self.e_user_rotary = self._make_file_row(
            settings.get("user_rotary_csv", r"マスタ/ユーザー回転条件.csv"),
            "ユーザー回転条件CSVを選択",
        )
        self.e_user_tilt = self._make_file_row(
            settings.get("user_tilt_csv", r"マスタ/ユーザー傾斜条件.csv"),
            "ユーザー傾斜条件CSVを選択",
        )

        # SwitchBot Bot（BLE直結でNCの起動ボタンを物理押し）。クラウド/温度は使わない
        self.e_sb_mac = QtWidgets.QLineEdit(str(settings.get("switchbot_ble_mac", "")))
        self.e_sb_mac.setToolTip("SwitchBot Bot本体のBLE MACアドレスです。"
                                 "「スキャン」で探して選べます")
        self.b_sb_scan = QtWidgets.QPushButton("スキャン")
        self.b_sb_scan.setToolTip("近くのSwitchBotを自動で探します（手入力は要りません）")
        self.b_sb_scan.clicked.connect(self.scan_switchbot)
        mac_row = QtWidgets.QHBoxLayout()
        mac_row.setContentsMargins(0, 0, 0, 0)
        mac_row.addWidget(self.e_sb_mac, 1)
        mac_row.addWidget(self.b_sb_scan)
        self.e_sb_pw = QtWidgets.QLineEdit(str(settings.get("switchbot_ble_password", "")))
        self.e_sb_pw.setEchoMode(QtWidgets.QLineEdit.Password)
        self.e_sb_pw.setToolTip("Botにパスワードを設定している場合だけ入れます")
        self.cmb_sb_pattern = QtWidgets.QComboBox()
        patterns = list((settings.get("switchbot_patterns") or DEFAULT_PATTERNS).keys())
        self.cmb_sb_pattern.addItems(patterns)
        cur_pat = str(settings.get("switchbot_pattern_name") or "1回押し")
        if cur_pat in patterns:
            self.cmb_sb_pattern.setCurrentText(cur_pat)
        self.cmb_sb_pattern.setToolTip("自動測定で機械を起動するときの押し回数・間隔です")
        self.sp_sb_retry = QtWidgets.QSpinBox()
        self.sp_sb_retry.setRange(0, 9)
        self.sp_sb_retry.setValue(int(settings.get("auto_max_retries", 2)))
        self.sp_sb_retry.setSuffix(" 回")
        self.sp_sb_retry.setToolTip("自動測定で傾きNGのとき、自動で測り直す上限回数です")
        self.sp_sb_prec = QtWidgets.QSpinBox()
        self.sp_sb_prec.setRange(0, 9)
        self.sp_sb_prec.setValue(int(settings.get("auto_max_precision_retries", 1)))
        self.sp_sb_prec.setSuffix(" 回")
        self.sp_sb_prec.setToolTip("自動測定で精度NG（隣接>10。単一は参考なので見ません）のとき、測り直す上限回数です")
        self.sp_sb_wait = QtWidgets.QDoubleSpinBox()
        self.sp_sb_wait.setRange(0.0, 60.0)
        self.sp_sb_wait.setDecimals(1)
        self.sp_sb_wait.setValue(float(settings.get("auto_wait_before_press", 1.0)))
        self.sp_sb_wait.setSuffix(" 秒")
        self.sp_sb_wait.setToolTip("取込開始からSwitchBotが押すまでの待ち時間です")
        self.c_sb_dry = QtWidgets.QCheckBox("空打ち（実際には押さずに動作確認）")
        self.c_sb_dry.setChecked(bool(settings.get("switchbot_dry_run", False)))
        self.b_sb_help = QtWidgets.QPushButton("接続方法（ヘルプ）")
        self.b_sb_help.setToolTip("SwitchBotのつなぎ方・使い方を表示します")
        self.b_sb_help.clicked.connect(self.show_switchbot_help)

        sb_group = QtWidgets.QGroupBox("自動測定（SwitchBot Bot・BLE直結）")
        sb_form = QtWidgets.QFormLayout(sb_group)
        self.cmb_start_method = QtWidgets.QComboBox()
        self.cmb_start_method.addItem("SwitchBot（起動ボタンを押す）", "switchbot")
        self.cmb_start_method.addItem("FOCAS（サイクルスタートの信号・実機は未確認）", "focas")
        self.cmb_start_method.setCurrentIndex(max(0, self.cmb_start_method.findData(settings.get("auto_start_method"))))
        sb_form.addRow("起動のしかた", self.cmb_start_method)
        sb_form.addRow("Bot BLE MAC", mac_row)
        sb_form.addRow("BLEパスワード", self.e_sb_pw)
        sb_form.addRow("押し方（押し回数）", self.cmb_sb_pattern)
        sb_form.addRow("傾きNG 再測定上限", self.sp_sb_retry)
        sb_form.addRow("精度NG 再測定上限", self.sp_sb_prec)
        sb_form.addRow("押下までの待ち", self.sp_sb_wait)
        sb_form.addRow(self.c_sb_dry)
        sb_form.addRow(self.b_sb_help)

        # 用途別のボット（電源入・電源切・XR20）。起動ボタン用は上の欄
        self.role_edits = {}
        roles_group = QtWidgets.QGroupBox("ほかの用途のボット（電源の入り切り）")
        roles_form = QtWidgets.QFormLayout(roles_group)
        _roles_cfg = settings.get("switchbot_roles") or {}
        for role, label in EXTRA_ROLES:
            cfg = _roles_cfg.get(role) or {}
            e_mac = QtWidgets.QLineEdit(str(cfg.get("mac", "")))
            e_pw = QtWidgets.QLineEdit(str(cfg.get("password", "")))
            e_pw.setEchoMode(QtWidgets.QLineEdit.Password)
            e_pw.setPlaceholderText("パスワード（無ければ空）")
            b_scan = QtWidgets.QPushButton("スキャン")
            b_scan.clicked.connect(lambda _=False, e=e_mac, b=b_scan: self.scan_switchbot(e, b))
            b_try = QtWidgets.QPushButton("試しに押す")
            b_try.setToolTip("機械の前で、押しても安全なときだけ押してください")
            b_try.clicked.connect(lambda _=False, r=role: self.try_press_role(r))
            row = QtWidgets.QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.addWidget(e_mac, 2)
            row.addWidget(e_pw, 1)
            row.addWidget(b_scan)
            row.addWidget(b_try)
            roles_form.addRow(label, row)
            self.role_edits[role] = (e_mac, e_pw)
        roles_note = QtWidgets.QLabel(
            "同じボットを2つの用途に入れないでください（電源を切るボタンと起動ボタンの取り違えを防ぐため）。"
            "「試しに押す」は空打ちがONなら押しません。")
        roles_note.setWordWrap(True)
        roles_note.setStyleSheet("color:#475569;")
        roles_form.addRow(roles_note)

        form.addRow("ポート", self.e_port)
        form.addRow("ボーレート", self.e_baud)
        form.addRow("パリティ", self.e_parity)
        form.addRow("画面テーマ", self.e_theme)
        form.addRow("文字サイズ", self.e_font)
        form.addRow(self.c_comp_bl)
        form.addRow("測定データ保存先", root_row)
        form.addRow(".BS/.KS保存先（旧形式）", bs_row)
        _cond_note = QtWidgets.QLabel("測定条件を探す順: ①種類別の登録（測定条件_種類別.xlsx。登録は「測定条件の登録」で）"
                                      " → ②今までのユーザー条件CSV（古い） → ③会社の一覧（測定条件CSV・読むだけ）")
        _cond_note.setWordWrap(True)
        _cond_note.setStyleSheet("color:#475569;")
        form.addRow(_cond_note)
        form.addRow("会社の一覧（測定条件CSV）", self.e_conditions.row)
        form.addRow("合否判定CSV", self.e_judgement.row)
        form.addRow("ユーザー回転条件CSV（古い）", self.e_user_rotary.row)
        form.addRow("ユーザー傾斜条件CSV（古い）", self.e_user_tilt.row)

        note = QtWidgets.QLabel(
            "相対パスはアプリのフォルダが基準です。温度別の合否規格（ホイール/ウォーム/総合）は"
            " settings.json の judgement_spec で編集します"
        )
        note.setStyleSheet("color:#666;")
        note.setWordWrap(True)

        # 左列=通信・表示・保存先、右列=SwitchBot。横に並べて縦の長さを抑える
        left = QtWidgets.QWidget()
        left.setLayout(form)
        right = QtWidgets.QVBoxLayout()
        right.addWidget(sb_group)
        right.addWidget(roles_group)
        right.addWidget(note)
        right.addStretch(1)
        right_w = QtWidgets.QWidget()
        right_w.setLayout(right)
        columns = QtWidgets.QHBoxLayout()
        columns.addWidget(left)
        columns.addWidget(right_w)

        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        outer = QtWidgets.QVBoxLayout(self)
        outer.addLayout(columns)
        outer.addWidget(buttons)
        # 文字サイズを大きくすると画面からはみ出し、OK/キャンセルが押せなくなる。
        # ★この画面で文字サイズを変えるので、押せなくなると元に戻せなくなる。
        # 中身をスクロールへ入れ、ボタン列だけ外に残す。
        wrap_long_labels(self)
        wrap_scrollable(self, keep_bottom=1)
        fit_to_screen(self, 900, 640)

    def _make_file_row(self, value, title):
        """CSVファイルパス用の「入力欄＋参照...」行を作る。

        戻り値の QLineEdit に .row（QHBoxLayout）を付けて返す。
        """
        edit = QtWidgets.QLineEdit(str(value or ""))
        btn = QtWidgets.QPushButton("参照...")
        btn.clicked.connect(lambda: self._browse_file(edit, title))
        row = QtWidgets.QHBoxLayout()
        row.addWidget(edit)
        row.addWidget(btn)
        edit.row = row
        return edit

    def _browse_file(self, edit, title):
        # 既存・新規どちらのパスも選べるよう getSaveFileName を使う（上書き確認はしない）
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, title, edit.text(), "CSVファイル (*.csv);;すべて (*)",
            options=QtWidgets.QFileDialog.DontConfirmOverwrite,
        )
        if path:
            edit.setText(path)

    SWITCHBOT_HELP = (
        "SwitchBot Bot をBLE直結（ハブ不要）で使う手順\n"
        "\n"
        "【準備】\n"
        "1. SwitchBotアプリでBotを登録し、モードを「押す（Press）」にします。\n"
        "   （長押し/切替モードだと正しく起動できません）\n"
        "2. Botを機械の「起動」ボタンの上に貼り付けます（アームが届く位置）。\n"
        "3. このPCのBluetoothをONにします。\n"
        "\n"
        "【接続（手入力は不要）】\n"
        "4. この設定欄の「スキャン」を押します。近くのSwitchBotが電波の強い順に\n"
        "   一覧に出ます。自分のBotを選ぶと「Bot BLE MAC」が自動で入ります。\n"
        "5. Bot本体にパスワードを設定している場合だけ「BLEパスワード」を入れます。\n"
        "   設定していなければ空のままでかまいません。\n"
        "6. 「押し方」を選びます（機械が1回押しで起動するなら「1回押し」）。\n"
        "\n"
        "【使い方】\n"
        "7. 型式・機番・温度を入れて本画面の「自動測定」を押すと、\n"
        "   取込開始→Botが起動ボタンを押す→測定→傾き/精度判定→NGなら\n"
        "   設定した回数まで自動で測り直します。\n"
        "8. 「空打ち」をONにすると、実際には押さずに動作確認できます。\n"
        "\n"
        "【うまくいかないとき】\n"
        "・スキャンに出ない：PCのBluetooth ON、Botの電池、距離（数m以内）を確認してください。\n"
        "・「bleak が入っていません」と出る：pip install bleak を実行してください（exe版には入っています）。\n"
        "・押せるが起動しない：Botの位置・アーム長・モード（押す）を見直してください。\n"
        "  SwitchBotアプリで押し込み量を調整するのも有効です。\n"
        "・ハブは要りません（PCのBluetoothから直接つなぎます）。クラウドAPIは使いません。"
    )

    def show_switchbot_help(self):
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("SwitchBot 接続方法")
        dlg.resize(560, 520)
        layout = QtWidgets.QVBoxLayout(dlg)
        text = QtWidgets.QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText(self.SWITCHBOT_HELP)
        layout.addWidget(text)
        b = QtWidgets.QPushButton("閉じる")
        b.clicked.connect(dlg.accept)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        row.addWidget(b)
        layout.addLayout(row)
        dlg.exec()

    def try_press_role(self, role):
        """用途別のボットを試しに1回押す（機械の前で人が押したときだけ）。"""
        settings = dict(getattr(self, "_settings_ref", {}) or {})
        settings.update(self.values())
        if not bot_for_role(settings, role)[0]:
            QtWidgets.QMessageBox.information(self, "試しに押す", f"{role_label(role)}のボットが未設定です")
            return
        dup = duplicate_macs(settings)
        if dup:
            QtWidgets.QMessageBox.warning(
                self, "同じボット",
                "同じボットが2つの用途に入っています。取り違えを防ぐため、先に直してください。")
            return
        if not settings.get("switchbot_dry_run"):
            ans = QtWidgets.QMessageBox.question(
                self, "試しに押す",
                f"「{role_label(role)}」のボットを今1回押します。\n"
                "機械の前にいて、押しても安全ですか？")
            if ans != QtWidgets.QMessageBox.Yes:
                return
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            ok, message = press_role(settings, role)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        (QtWidgets.QMessageBox.information if ok else QtWidgets.QMessageBox.warning)(
            self, "試しに押す", message)

    def scan_switchbot(self, target=None, button=None):
        """BLEスキャンで近くのSwitchBotを自動検出し、選んでMACを入れる（手入力不要）。"""
        from .switchbot import scan_switchbot_ble
        target = target if isinstance(target, QtWidgets.QLineEdit) else self.e_sb_mac
        button = button if isinstance(button, QtWidgets.QPushButton) else self.b_sb_scan
        self.b_sb_scan = button
        self.b_sb_scan.setEnabled(False)
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            ok, devices, message = scan_switchbot_ble()
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
            self.b_sb_scan.setEnabled(True)
        if not ok:
            QtWidgets.QMessageBox.warning(self, "BLEスキャン", message)
            return
        candidates = [d for d in devices if d["switchbot"]] or devices
        if not candidates:
            QtWidgets.QMessageBox.information(
                self, "BLEスキャン", "SwitchBotが見つかりませんでした")
            return
        items = [f'{d["name"] or "(名前なし)"} [{d["model"] or "?"}] '
                 f'RSSI{d["rssi"]}  {d["mac"]}' for d in candidates]
        choice, picked = QtWidgets.QInputDialog.getItem(
            self, "SwitchBotを選択",
            "見つかった機器（SwitchBot優先・電波の強い順）:", items, 0, False)
        if picked and choice:
            target.setText(choice.split()[-1])

    def browse_root(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(
            self, "保存先フォルダを選択", self.e_root.text()
        )
        if path:
            self.e_root.setText(path)

    def browse_bs_root(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(
            self, ".BS保存先フォルダを選択", self.e_bs_root.text()
        )
        if path:
            self.e_bs_root.setText(path)

    def values(self):
        try:
            baud = int(self.e_baud.currentText())
        except ValueError:
            baud = 9600
        return dict(
            port=self.e_port.text().strip() or "auto",
            baudrate=baud,
            parity=self.e_parity.currentText(),
            ui_theme=self.e_theme.currentText(),
            ui_font_pt=self.e_font.value(),
            show_component_backlash=self.c_comp_bl.isChecked(),
            save_root=self.e_root.text().strip() or "測定データ",
            bs_save_root=self.e_bs_root.text().strip(),
            conditions_csv=self.e_conditions.text().strip() or r"マスタ/測定条件.csv",
            judgement_csv=self.e_judgement.text().strip() or r"マスタ/合否判定.csv",
            user_rotary_csv=self.e_user_rotary.text().strip()
            or r"マスタ/ユーザー回転条件.csv",
            user_tilt_csv=self.e_user_tilt.text().strip()
            or r"マスタ/ユーザー傾斜条件.csv",
            switchbot_use_ble=True,  # BLE直結のみ（クラウドは使わない）
            switchbot_ble_mac=self.e_sb_mac.text().strip(),
            switchbot_ble_password=self.e_sb_pw.text(),
            switchbot_roles={r: {"mac": e[0].text().strip(), "password": e[1].text()}
                             for r, e in self.role_edits.items()
                             if e[0].text().strip()},
            switchbot_pattern_name=self.cmb_sb_pattern.currentText(),
            auto_start_method=self.cmb_start_method.currentData(),
            switchbot_dry_run=self.c_sb_dry.isChecked(),
            auto_max_retries=self.sp_sb_retry.value(),
            auto_max_precision_retries=self.sp_sb_prec.value(),
            auto_wait_before_press=self.sp_sb_wait.value(),
        )


class RawDataDialog(QtWidgets.QDialog):
    """生データ（数値）の一覧。Ctrl+Shift+E → 管理者パスワードで編集可能になる"""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.admin = False
        self.entries = []  # 行 → データ書き戻し先
        self.setWindowTitle("生データ")
        fit_to_screen(self, 680, 640)
        layout = QtWidgets.QVBoxLayout(self)
        self.table = QtWidgets.QTableWidget()
        self.table.verticalHeader().setVisible(False)
        layout.addWidget(self.table)
        bottom = QtWidgets.QHBoxLayout()
        self.status = QtWidgets.QLabel("表示のみ")
        self.b_apply = QtWidgets.QPushButton("編集を適用")
        self.b_apply.setVisible(False)
        self.b_apply.clicked.connect(self.apply_edits)
        b_close = QtWidgets.QPushButton("閉じる")
        b_close.clicked.connect(self.accept)
        bottom.addWidget(self.status)
        bottom.addStretch(1)
        bottom.addWidget(self.b_apply)
        bottom.addWidget(b_close)
        layout.addLayout(bottom)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+Shift+E"), self,
                        activated=self.enter_admin)
        self.populate()

    def populate(self):
        self.entries = []
        if self.win.view_kind == "repeat":
            headers = ["ブロック", "方向", "回", "指令角度[°]", "測定値[°]", "偏差[\"]"]
            rows = []
            points = self.win.rep_points or []
            for (dirn, block), values in sorted((self.win.rep_data or {}).items(),
                                                key=lambda kv: (kv[0][1], kv[0][0])):
                angle = points[block] if block < len(points) else 0.0
                for rep, value in enumerate(values):
                    dev = float(deviation_sec([angle], [value])[0])
                    rows.append([f"ブロック{block + 1}", dirn.upper(), rep + 1,
                                 f"{angle:.4f}", f"{value:.6f}", f"{dev:.2f}"])
                    self.entries.append(("repeat", (dirn, block), rep))
            value_column = 4
        else:
            headers = ["系列", "指令角度[°]", "測定値[°]", "測定値(度分秒)", "偏差[\"]"]
            rows = []
            for key in SERIES_LABELS:
                targets, measured = (self.win.data or {}).get(key, ([], []))
                for index, (t, m) in enumerate(zip(targets, measured)):
                    dev = float(deviation_sec([t], [m])[0])
                    rows.append([SERIES_LABELS[key], f"{t:.4f}", f"{m:.6f}",
                                 deg_to_dms(m), f"{dev:.2f}"])
                    self.entries.append(("indexing", key, index))
            value_column = 2
        self.value_column = value_column
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, text in enumerate(row):
                item = QtWidgets.QTableWidgetItem(str(text))
                if not (self.admin and j == value_column):
                    item.setFlags(item.flags() & ~QtCore.Qt.ItemIsEditable)
                self.table.setItem(i, j, item)
        self.table.resizeColumnsToContents()

    def enter_admin(self):
        password, ok = QtWidgets.QInputDialog.getText(
            self, "管理者モード", "パスワード:", QtWidgets.QLineEdit.Password
        )
        expected = str(self.win.settings.get("admin_password") or "")
        if not ok:
            return
        if not expected or password != expected:
            self.status.setText("パスワードが違います")
            return
        self.admin = True
        self.b_apply.setVisible(True)
        self.status.setText("管理者モード: 測定値[°]列を編集できます")
        self.populate()

    def apply_edits(self):
        if not self.admin:
            return
        errors = 0
        for i, entry in enumerate(self.entries):
            item = self.table.item(i, self.value_column)
            try:
                value = float(item.text())
            except (TypeError, ValueError):
                errors += 1
                continue
            if entry[0] == "indexing":
                _, key, index = entry
                self.win.data[key][1][index] = value
            else:
                _, data_key, rep = entry
                self.win.rep_data[data_key][rep] = value
        self.win.redraw()
        if not self.win.b_take.isEnabled():
            self.win.finish()
        self.win.update_counts()
        self.win.statusBar().showMessage("生データを編集しました（管理者モード）")
        self.status.setText(
            "適用しました" + (f"（{errors}件は数値でないため無視しました）" if errors else "")
        )
        self.populate()


def wrap_long_labels(widget, min_chars=30):
    """長い文章のラベルを折り返すようにする。

    折り返さないラベルは「1行に収まる幅」を最小幅として要求するので、
    文字サイズを上げるとダイアログごと横に広がって画面をはみ出す。
    見出しや項目名（短いもの）はそのままにしたいので、長いものだけ。
    """
    n = 0
    for lab in widget.findChildren(QtWidgets.QLabel):
        if not lab.wordWrap() and len(lab.text()) >= min_chars:
            lab.setWordWrap(True)
            n += 1
    # チェックボックスは折り返せない（Qtの仕様）ので、長いものは
    # かっこ書きの説明をツールチップへ送って短くする。放っておくと
    # 1つで 980px を要求し、文字を大きくしたときに画面をはみ出す。
    for box in widget.findChildren(QtWidgets.QAbstractButton):
        if isinstance(box, (QtWidgets.QPushButton, QtWidgets.QToolButton)):
            continue                       # ボタンは横スクロールで面倒を見る
        text = box.text()
        if len(text) < min_chars:
            continue
        head = text
        while len(head) >= min_chars:
            cut = re.sub(r"（[^（）]*）\s*$", "", head).strip()
            if cut == head or not cut:
                break
            head = cut
        if head == text:
            continue
        box.setText(head)
        tip = box.toolTip()
        box.setToolTip(text if not tip else f"{text}\n\n{tip}")
        n += 1
    return n


def hscroll_buttons(row):
    """ボタン列を横スクロールに入れて、幅を要求させないようにする。

    ボタンが多い画面は、文字を大きくすると横に並びきらず、
    ダイアログごと画面をはみ出して端のボタンが押せなくなる。
    """
    box = QtWidgets.QWidget()
    box.setLayout(row)
    scroll = QtWidgets.QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
    scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
    scroll.setWidget(box)
    scroll.setMinimumWidth(280)
    scroll.setFixedHeight(box.sizeHint().height() + 4)
    return scroll


def wrap_scrollable(dialog, keep_bottom=0):
    """ダイアログの中身をスクロールに入れ、画面より小さくできるようにする。

    固定の中身をそのまま入れていると、文字サイズを上げたときに
    「ダイアログの最小サイズ」が画面を超え、下のボタンが押せなくなる。
    中身をスクロールに入れれば、画面が小さくても必ず収まる。

    keep_bottom … 下から数えていくつのレイアウト項目を（ボタン列として）
                  スクロールの外に残すか。0なら全部スクロールへ入れる。
    """
    old = dialog.layout()
    if old is None or old.property("scroll_wrapped"):
        return None
    items = [old.takeAt(0) for _ in range(old.count())]
    keep = items[len(items) - keep_bottom:] if keep_bottom else []
    inner_items = items[:len(items) - keep_bottom] if keep_bottom else items

    inner = QtWidgets.QWidget()
    iv = QtWidgets.QVBoxLayout(inner)
    iv.setContentsMargins(0, 0, 0, 0)
    for it in inner_items:
        if it.widget() is not None:
            iv.addWidget(it.widget())
        elif it.layout() is not None:
            iv.addLayout(it.layout())
        elif it.spacerItem() is not None:
            iv.addItem(it.spacerItem())

    scroll = QtWidgets.QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
    scroll.setWidget(inner)
    # ここが肝。明示的に小さい最小を与えないと、中身の最小が
    # そのままダイアログの最小になり、画面より小さくできない。
    scroll.setMinimumSize(320, 200)
    old.addWidget(scroll, 1)
    for it in keep:
        if it.widget() is not None:
            old.addWidget(it.widget())
        elif it.layout() is not None:
            old.addLayout(it.layout())
    old.setProperty("scroll_wrapped", True)
    return scroll


def unwrap_scrollable(dialog):
    """wrap_scrollable を戻す（中身をスクロールから出す）。かんたん作成の画面の中に入れた窓用:
    外の画面がもうスクロールするので、中にもスクロールがあると二重になり、「送る」の枠が1行しか見えなかった（2026-12-05 洗い出し）。"""
    lay = dialog.layout()
    if lay is None or not lay.property("scroll_wrapped"):
        return False
    for i in range(lay.count()):
        sa = lay.itemAt(i).widget()
        if isinstance(sa, QtWidgets.QScrollArea):
            inner = sa.takeWidget()
            lay.removeWidget(sa)
            sa.deleteLater()
            if inner is not None:
                lay.insertWidget(i, inner, 1)
            lay.setProperty("scroll_wrapped", False)
            return True
    return False


_AXES_CACHE = {}


def _axes_from_basics(settings):
    """BASICの場所にある制御装置が実際に持っている軸名（パラメータ1020から）。

    「うちの軸は X/Y/Z/A/B/C」を、人の記憶ではなく制御装置のデータで示すため。
    1セッションに1回だけ読む（フォルダごとに覚えておく）。
    """
    folder = str((settings or {}).get("param_basic_dir") or "").strip()
    if not folder:
        return []
    if folder not in _AXES_CACHE:
        try:
            _AXES_CACHE[folder] = controllers.axis_names_in_folder(folder)
        except Exception:
            _AXES_CACHE[folder] = []
    return _AXES_CACHE[folder]


def param_out_ext(settings):
    """機械へ渡すパラメータファイルの拡張子（既定 .DAT＝実機が出力する形）。"""
    return str((settings or {}).get("param_out_ext") or ".DAT")


def param_eob(settings):
    """パラメータ/プログラムのブロック区切り（既定は実機と同じ LF CR CR）。"""
    return (settings or {}).get("nc_eob") or fanuc.DEFAULT_EOB


def zero_params_for(settings, checkbox=None):
    """出荷ファイルで0にする番号（グリッドシフト・バックラッシ補正）。OFFなら None。

    機械個体の実測値なので前の機械の値を持ち込まない。
    checkbox を渡すと、その画面のチェックも見る。
    """
    settings = settings or {}
    if not bool(settings.get("zero_individual", True)):
        return None
    if checkbox is not None and not checkbox.isChecked():
        return None
    return tuple(settings.get("zero_individual_params",
                              param_build.ZERO_INDIVIDUAL_PARAMS))


def soft_params_for(settings):
    """ソフトリミットの番号（既定 1320 ＋側 / 1321 −側）。"""
    return tuple((settings or {}).get("soft_limit_params",
                                      param_build.SOFT_LIMIT_PARAMS))


def soft_limit_for(settings, combo=None):
    """客先のソフトリミットをどう扱うか 'apply'/'skip'/'disable'。

    combo（画面の選択）があればそちら、無ければ設定の初期値。
    """
    if combo is not None:
        return param_build.soft_mode(combo.currentData())
    return param_build.soft_mode((settings or {}).get("soft_limit_mode", "apply"))


def make_soft_limit_combo(settings):
    """ソフトリミットの選び方コンボ（作成画面で共通の文言・既定にする）。"""
    nums = "/".join(str(x) for x in soft_params_for(settings))
    cmb = QtWidgets.QComboBox()
    cmb.addItem(f"客先どおり入れる（{nums}）", "apply")
    cmb.addItem("入れない（BASICのまま）", "skip")
    cmb.addItem("無効化する（＋側 -1 / −側 1）", "disable")
    cmb.setToolTip(
        f"客先パラメータのソフトリミット（{nums}）をどうするかを選びます。\n"
        "・入れない … 客先値を書かず、BASICの値をそのまま残します（検査で範囲が邪魔なとき）\n"
        "・無効化 … 作る軸だけ BASIC の出荷時の値（＋側 -1 / −側 +1）を書きます\n"
        "   ※手元のBASIC 31本すべてがこの値でした。完成品を元にするときに使います\n"
        "変わる箇所は、作成前のプレビューに出ます")
    j = cmb.findData(soft_limit_for(settings))
    if j >= 0:
        cmb.setCurrentIndex(j)
    return cmb


MOTOR_ID_PARAM = 2020          # モーター番号（サーボのモーターID）。仮モーターだと製品と違うことがある


def _is_number_in(key, nums):
    num = fanuc_param._split_common_key(key)[0]
    return str(num).strip().lstrip("0") in nums or str(num).strip() in nums


def drop_param_numbers(values, numbers):
    """値の辞書（番号→値、(番号,ラベル)→値、または 軸→{番号→値}）から、指定の番号を除いたものを返す。"""
    nums = {str(int(n)) for n in numbers}
    out = {}
    for k, v in (values or {}).items():
        if isinstance(v, dict):
            out[k] = {kk: vv for kk, vv in v.items() if not _is_number_in(kk, nums)}
        elif not _is_number_in(k, nums):
            out[k] = v
    return out


def _merged_values(axis_values, common=None):
    """軸ごとの値をまとめて1つの dict にする（プレビューの判定用。書き込みには使わない）。"""
    out = dict(common or {})
    for vals in (axis_values or {}).values():
        out.update(vals or {})
    return out


def _label_axis_name(label):
    """'A4' → 'A'（軸名）。軸ラベルでなければそのまま返す。"""
    n = fanuc_param.axis_of_label(label)
    return nc_param.axis_name(n) if n else str(label or "")


def out_param_name(settings, prefix, seiban, ext=None, model="", axes=(), semi=False):
    """出力ファイル名。設定 param_name_detail が真なら 型式・軸・傾斜/回転 も付ける。"""
    return param_build.filename(
        prefix, seiban, ext if ext is not None else param_out_ext(settings),
        model=model, axes=axes, semi=semi,
        detail=bool((settings or {}).get("param_name_detail", True)))


def _motor_table_path(settings) -> str:
    """モーター番号表（モーター→アンプ容量）の場所。設定 motor_table_csv（相対ならアプリの場所から）。"""
    p = (settings or {}).get("motor_table_csv", "マスタ/モーター番号表.csv") or "マスタ/モーター番号表.csv"
    return p if Path(p).is_absolute() else str(app_dir() / p)


def fit_to_screen(dialog, want_w, want_h, margin=60):
    """ダイアログを「その画面に収まる大きさ」で開く。

    固定の大きさで resize すると、小さいノートPCや拡大表示のときに
    画面からはみ出して下のボタンが押せなくなる。実際の作業画面の
    大きさに合わせて縮める（大きい画面ではそのままの大きさ）。
    """
    screen = dialog.screen() or QtWidgets.QApplication.primaryScreen()
    avail = screen.availableGeometry() if screen else QtCore.QRect(0, 0, 1280, 800)
    w = max(360, min(int(want_w), avail.width() - margin))
    h = max(280, min(int(want_h), avail.height() - margin))
    dialog.setMaximumSize(avail.width(), avail.height())
    dialog.resize(w, h)
    return w, h


class ProgramDialog(QtWidgets.QDialog):
    """FANUC測定プログラム生成ダイアログ（設定→プレビュー→保存）"""

    def __init__(self, parent, settings, params):
        super().__init__(parent)
        self.settings = settings
        self.params = params  # 測定条件（rotary, wheel_pitch, blocks 等）
        self.setWindowTitle("FANUC測定プログラム作成")
        root = QtWidgets.QVBoxLayout(self)

        form = QtWidgets.QFormLayout()
        # 幅が狭いときは項目名を入力欄の上へ折り返す（横並びで左が細くなるため）
        form.setRowWrapPolicy(QtWidgets.QFormLayout.WrapLongRows)
        form.setLabelAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.ExpandingFieldsGrow)
        # 機械ごとに変わるので選べるようにする（打ち込みも可）
        self.e_axis = QtWidgets.QComboBox()
        self.e_axis.setEditable(True)
        # この機械の軸は X/Y/Z/A/B/C（号機マスタの容量欄も この6つ）。
        # 制御装置側はパラメータ 1020（軸名のASCIIコード）で決まる。
        self.e_axis.addItems(nc_param.AXIS_NAMES + ["U", "V", "W"])
        self.e_axis.setCurrentText(str(settings.get("fanuc_axis", "Z")))
        self.e_axis.setMaximumWidth(80)
        tip = ("割出軸のアドレスです。機械ごとに違うので、実機のプログラムに合わせます。\n"
               "うちの軸は X/Y/Z/A/B/C（制御装置側はパラメータ1020で決まります）。\n"
               "X も正規の軸名で、G04 X…（ドゥエル）と同じ文字でも問題ありません\n"
               "（FANUCは G04 のブロック内の X を時間として読みます。実物のサブプロも同じ形です）")
        # 「うちの軸は何か」を記憶ではなく制御装置のデータで示す（パラメータ1020）
        found = _axes_from_basics(settings)
        if found:
            tip += "\n\nBASICフォルダの制御装置にある軸: " + "/".join(found)
        self.e_axis.setToolTip(tip)
        self.e_pre = QtWidgets.QDoubleSpinBox()
        self.e_pre.setRange(0.0, 360.0)
        self.e_pre.setDecimals(3)
        self.e_pre.setValue(float(settings.get("fanuc_preswing", 10.0)))
        self.e_pre.setSuffix(" °")
        self.e_reset_sw = QtWidgets.QDoubleSpinBox()
        self.e_reset_sw.setRange(0.0, 360.0)
        self.e_reset_sw.setDecimals(3)
        self.e_reset_sw.setValue(float(settings.get(
            "fanuc_reset_swing", settings.get("fanuc_preswing", 10.0))))
        self.e_reset_sw.setSuffix(" °")
        self.e_swing_dwell = QtWidgets.QDoubleSpinBox()
        self.e_swing_dwell.setRange(0.0, 10.0)
        self.e_swing_dwell.setDecimals(2)
        self.e_swing_dwell.setSingleStep(0.5)
        self.e_swing_dwell.setValue(float(settings.get("fanuc_swing_dwell_sec", 1.0)))
        self.e_swing_dwell.setSuffix(" 秒")
        self.e_swing_dwell.setToolTip(
            "バックラッシ消しで振ったあとのドゥエルです。測定には関係しないので、小さい方が"
            "プログラムが速く終わります（0.5〜1.0が目安）")
        self.e_dwell = QtWidgets.QDoubleSpinBox()
        self.e_dwell.setRange(0.0, 60.0)
        self.e_dwell.setDecimals(2)
        self.e_dwell.setSingleStep(0.5)
        self.e_dwell.setValue(float(settings.get("fanuc_dwell_sec", 1.0)))
        self.e_dwell.setSuffix(" 秒")
        self.e_dwell.setToolTip("測定点で止まってから読み取るまでのドゥエルです。測定に効くので 1.0〜5.0 で調整します")
        self.e_mcode = QtWidgets.QLineEdit(str(settings.get("fanuc_mcode", "M80")))
        self.e_mcode.setMaximumWidth(80)
        # クランプ分割: 測定点でクランプ→読取→アンクランプ
        self.c_clamp = QtWidgets.QCheckBox(
            "クランプ分割（測定点でロックして読む）")
        self.c_clamp.setChecked(bool(settings.get("fanuc_clamp_enabled", False)))
        self.c_clamp.setToolTip(
            "ONにすると各測定点で軸をクランプしてから完了信号を出し、読取後に"
            "アンクランプして次へ動きます。クランプ/アンクランプの信号と待ち時間は下で設定します")
        self.e_clamp_m = QtWidgets.QLineEdit(str(settings.get("fanuc_clamp_mcode", "M10")))
        self.e_clamp_m.setMaximumWidth(80)
        self.e_clamp_m.setToolTip("クランプ信号のMコードです（軸ごとに決まります。例 4軸 M10）")
        self.e_unclamp_m = QtWidgets.QLineEdit(
            str(settings.get("fanuc_unclamp_mcode", "M11")))
        self.e_unclamp_m.setMaximumWidth(80)
        self.e_unclamp_m.setToolTip("アンクランプ信号のMコードです（例 4軸 M11）")
        self.e_clamp_dwell = QtWidgets.QDoubleSpinBox()
        self.e_clamp_dwell.setRange(0.0, 30.0)
        self.e_clamp_dwell.setDecimals(2)
        self.e_clamp_dwell.setSingleStep(0.5)
        self.e_clamp_dwell.setValue(float(settings.get("fanuc_clamp_dwell_sec", 1.0)))
        self.e_clamp_dwell.setSuffix(" 秒")
        self.e_clamp_dwell.setToolTip(
            "クランプ信号後のドゥエルです。信号を出してもすぐには締まらないので、締まるのを待ちます")
        self.e_unclamp_dwell = QtWidgets.QDoubleSpinBox()
        self.e_unclamp_dwell.setRange(0.0, 30.0)
        self.e_unclamp_dwell.setDecimals(2)
        self.e_unclamp_dwell.setSingleStep(0.5)
        self.e_unclamp_dwell.setValue(float(settings.get("fanuc_unclamp_dwell_sec", 1.0)))
        self.e_unclamp_dwell.setSuffix(" 秒")
        self.e_unclamp_dwell.setToolTip("アンクランプ信号後のドゥエルです（次に動く前に、緩むのを待ちます）")
        self.c_sub = QtWidgets.QCheckBox("再現をサブプロにする")
        self.c_sub.setToolTip("チェックを外すと、M98 を使わず1本のプログラムにします")
        self.c_sub.setChecked(bool(settings.get("fanuc_use_subprogram", True)))
        self.c_reset = QtWidgets.QCheckBox("先頭にカウンターリセットを入れる")
        self.c_reset.setToolTip("バックラッシ消しのあとM00で止まるので、そこでカウンターを0にします")
        self.c_reset.setChecked(bool(settings.get("fanuc_counter_reset", True)))
        self.c_return = QtWidgets.QCheckBox("測定後に0°（基準）へ戻す")
        self.c_return.setChecked(bool(settings.get("fanuc_return_to_start", True)))
        self.c_div = QtWidgets.QCheckBox("分割を含める")
        self.c_div.setChecked(params.get("include_division", True))
        self.c_rep = QtWidgets.QCheckBox("再現を含める")
        self.c_rep.setChecked(params.get("include_repeat", True))
        self.e_main = QtWidgets.QSpinBox()
        self.e_main.setRange(1, 9999)
        self.e_main.setValue(int(settings.get("fanuc_main_number", 7900)))
        self.e_sub = QtWidgets.QSpinBox()
        self.e_sub.setRange(1, 9999)
        self.e_sub.setValue(int(settings.get("fanuc_rep_sub_number", 7910)))
        self.e_sub.setToolTip(
            "再現サブプロのO番号です。O8000〜O9999は保護領域（パラメータ3202 NE8/NE9）で、\n"
            "書込禁止だと転送そのものが断られるので、1000番台にしてあります")

        # ブロックの区切り（EOB）。既定は実機が出力したファイルと同じ形式。
        self.cmb_eob = QtWidgets.QComboBox()
        for label, value in fanuc.EOB_STYLES:
            self.cmb_eob.addItem(label, value)
        ei = self.cmb_eob.findData(settings.get("nc_eob") or fanuc.DEFAULT_EOB)
        self.cmb_eob.setCurrentIndex(ei if ei >= 0 else 0)
        self.cmb_eob.setToolTip(
            "ファイルに書く改行の形式です。画面の \";\" は文字ではなく改行そのものなので、\n"
            "ファイルには書き込みません（書くと制御装置が読めません）。\n"
            "既定は実機が出力したファイルと同じ LF CR CR です。読めないときだけ変えます")

        # 機械へ送信の設定ウィジェット（LAN＝共有フォルダ/FTP、またはメモリカード）
        self.cmb_send = QtWidgets.QComboBox()
        self.cmb_send.addItem("フォルダ／メモリカード（LAN共有・カードどちらも）", "folder")
        # FTP は既定で隠す（settings の show_ftp=true で出る）。隠しているときに
        # 前回の設定が ftp でも、選べない方式にはせずフォルダに戻す。
        if settings.get("show_ftp", False):
            self.cmb_send.addItem("FTP（機械のIPへ）", "ftp")
        self.cmb_send.addItem("機械へ直接（FOCAS）", "focas")
        si = self.cmb_send.findData(str(settings.get("nc_send_method", "folder")))
        self.cmb_send.setCurrentIndex(si if si >= 0 else 0)
        self.e_send_folder = QtWidgets.QLineEdit(str(settings.get("nc_send_folder", "")))
        self.e_send_folder.setPlaceholderText(r"LAN共有 \\192.168.0.10\nc / カード E:\ など")
        self.e_ftp_host = QtWidgets.QLineEdit(str(settings.get("nc_ftp_host", "")))
        self.e_ftp_host.setPlaceholderText("機械のIP 例 192.168.0.10")
        self.e_ftp_port = QtWidgets.QSpinBox()
        self.e_ftp_port.setRange(1, 65535)
        self.e_ftp_port.setValue(int(settings.get("nc_ftp_port", 21) or 21))
        self.e_ftp_user = QtWidgets.QLineEdit(str(settings.get("nc_ftp_user", "")))
        self.e_ftp_pw = QtWidgets.QLineEdit(str(settings.get("nc_ftp_password", "")))
        self.e_ftp_pw.setEchoMode(QtWidgets.QLineEdit.Password)
        self.e_ftp_dir = QtWidgets.QLineEdit(str(settings.get("nc_ftp_dir", "")))
        self.e_ftp_dir.setPlaceholderText("空欄＝一番上のフォルダ")
        self.c_ftp_passive = QtWidgets.QCheckBox("パッシブ")
        self.c_ftp_passive.setChecked(bool(settings.get("nc_ftp_passive", True)))

        form.addRow("割出軸", self.e_axis)
        self.e_pre.setToolTip("測定点でバックラッシを消すための行き過ぎ量です")
        form.addRow("前振り量", self.e_pre)
        self.e_reset_sw.setToolTip("先頭のカウンター0設定で振る量です（測定の前振りとは別）")
        form.addRow("リセット振り量", self.e_reset_sw)
        form.addRow("振りドゥエル", self.e_swing_dwell)
        form.addRow("測定ドゥエル", self.e_dwell)
        form.addRow("完了信号Mコード", self.e_mcode)
        form.addRow(self.c_clamp)
        clamp_m_row = QtWidgets.QHBoxLayout()
        clamp_m_row.addWidget(QtWidgets.QLabel("クランプ"))
        clamp_m_row.addWidget(self.e_clamp_m)
        clamp_m_row.addSpacing(12)
        clamp_m_row.addWidget(QtWidgets.QLabel("アンクランプ"))
        clamp_m_row.addWidget(self.e_unclamp_m)
        clamp_m_row.addStretch(1)
        form.addRow("クランプ信号", clamp_m_row)
        clamp_d_row = QtWidgets.QHBoxLayout()
        clamp_d_row.addWidget(QtWidgets.QLabel("クランプ後"))
        clamp_d_row.addWidget(self.e_clamp_dwell)
        clamp_d_row.addSpacing(12)
        clamp_d_row.addWidget(QtWidgets.QLabel("アンクランプ後"))
        clamp_d_row.addWidget(self.e_unclamp_dwell)
        clamp_d_row.addStretch(1)
        form.addRow("クランプ後ドゥエル", clamp_d_row)
        form.addRow("メインO番号", self.e_main)
        form.addRow("再現サブプロO番号", self.e_sub)
        form.addRow("改行(EOB)の形式", self.cmb_eob)
        form.addRow(self.c_reset)
        form.addRow(self.c_sub)
        form.addRow(self.c_return)
        form.addRow(self.c_div)
        form.addRow(self.c_rep)

        # --- 左：設定（縦に長いのでスクロール）／右：プレビュー の横並び ---
        # 縦一列だと画面の下にはみ出してボタンが押せなかったため（実機で指摘あり）
        left = QtWidgets.QWidget()
        lv = QtWidgets.QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addLayout(form)
        lv.addWidget(self._build_send_group())
        lv.addStretch(1)
        self.left_scroll = QtWidgets.QScrollArea()
        self.left_scroll.setWidgetResizable(True)
        self.left_scroll.setWidget(left)
        self.left_scroll.setMinimumWidth(330)
        self.left_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)

        right = QtWidgets.QWidget()
        rv = QtWidgets.QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        self.lbl_warn = QtWidgets.QLabel()
        self.lbl_warn.setWordWrap(True)
        self.lbl_warn.setStyleSheet(
            "color:#b91c1c; background:#fef2f2; border:1px solid #fecaca;"
            "border-radius:6px; padding:4px 7px;")
        self.lbl_warn.hide()
        rv.addWidget(self.lbl_warn)
        self.preview = QtWidgets.QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setStyleSheet("font-family: monospace; font-size: 12px;")
        self.preview.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
        rv.addWidget(self.preview, 1)

        self.split = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        self.split.addWidget(self.left_scroll)
        self.split.addWidget(right)
        self.split.setStretchFactor(0, 0)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([380, 660])
        root.addWidget(self.split, 1)

        buttons = QtWidgets.QHBoxLayout()
        b_refresh = QtWidgets.QPushButton("プレビュー更新")
        self.b_edit = QtWidgets.QPushButton("編集")
        self.b_edit.setCheckable(True)
        self.b_edit.setToolTip("プレビューを手で編集できるようにします"
                               "（編集中は、設定を変えても上書きしません。保存されるのは編集後の内容です）")
        b_save = QtWidgets.QPushButton("保存(.NC)")
        self.b_send = QtWidgets.QPushButton("機械へ送信")
        self.b_send.setToolTip("作ったプログラムをLAN経由で機械へ送ります（カードは要りません）")
        b_sendhelp = QtWidgets.QPushButton("送信の使い方")
        b_close = QtWidgets.QPushButton("閉じる")
        b_refresh.clicked.connect(self.regenerate)
        self.b_edit.toggled.connect(self.toggle_edit)
        b_save.clicked.connect(self.save)
        self.b_send.clicked.connect(self.do_send)
        b_sendhelp.clicked.connect(self.show_send_help)
        b_close.clicked.connect(self.accept)
        buttons.addWidget(b_refresh)
        buttons.addWidget(self.b_edit)
        buttons.addStretch(1)
        buttons.addWidget(b_save)
        buttons.addWidget(self.b_send)
        buttons.addWidget(b_sendhelp)
        buttons.addWidget(b_close)
        root.addWidget(hscroll_buttons(buttons))   # 文字を大きくしても横に収める

        self._fit_to_screen()

        self.e_axis.currentTextChanged.connect(self.refresh)
        for w in (self.e_mcode, self.e_clamp_m, self.e_unclamp_m):
            w.textChanged.connect(self.refresh)
        for w in (self.e_pre, self.e_reset_sw, self.e_swing_dwell, self.e_dwell,
                  self.e_clamp_dwell, self.e_unclamp_dwell):
            w.valueChanged.connect(self.refresh)
        for w in (self.e_main, self.e_sub):
            w.valueChanged.connect(self.refresh)
        for w in (self.c_sub, self.c_reset, self.c_return, self.c_div, self.c_rep,
                  self.c_clamp):
            w.toggled.connect(self.refresh)
        self.cmb_eob.currentIndexChanged.connect(self._check)
        self.preview.textChanged.connect(self._check)
        self.refresh()

    def _fit_to_screen(self):
        """画面からはみ出さない大きさで開く（下のボタンが押せなくなるのを防ぐ）。"""
        screen = self.screen() or QtWidgets.QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else QtCore.QRect(0, 0, 1280, 800)
        w = max(760, min(1150, avail.width() - 80))
        h = max(420, min(760, avail.height() - 80))
        self.setMaximumHeight(avail.height())
        self.resize(w, h)
        self.split.setSizes([int(w * 0.37), w - int(w * 0.37)])

    def _check(self):
        """機械が読めない書き方が残っていないか点検して、赤帯で知らせる。"""
        problems = fanuc.validate(self.preview.toPlainText(), self._config())
        if problems:
            self.lbl_warn.setText("読取エラーになりそうな点:\n・" + "\n・".join(problems[:6]))
            self.lbl_warn.show()
        else:
            self.lbl_warn.hide()
        return problems

    def _eob(self):
        return self.cmb_eob.currentData() or fanuc.DEFAULT_EOB

    def _config(self):
        return FanucConfig(
            axis=self.e_axis.currentText().strip() or "Z",
            preswing=self.e_pre.value(),
            swing_dwell_sec=self.e_swing_dwell.value(),
            dwell_sec=self.e_dwell.value(),
            mcode=self.e_mcode.text().strip() or "M80",
            use_subprogram=self.c_sub.isChecked(),
            main_number=self.e_main.value(),
            rep_sub_number=self.e_sub.value(),
            return_to_start=self.c_return.isChecked(),
            counter_reset=self.c_reset.isChecked(),
            reset_swing=self.e_reset_sw.value(),
            clamp_enabled=self.c_clamp.isChecked(),
            clamp_mcode=self.e_clamp_m.text().strip() or "M10",
            unclamp_mcode=self.e_unclamp_m.text().strip() or "M11",
            clamp_dwell_sec=self.e_clamp_dwell.value(),
            unclamp_dwell_sec=self.e_unclamp_dwell.value(),
        )

    def _fanuc_settings(self):
        """画面のFANUC設定を settings のキーに対応づけて返す（記憶用）。"""
        return dict(
            fanuc_axis=self.e_axis.currentText().strip() or "Z",
            fanuc_preswing=self.e_pre.value(),
            fanuc_reset_swing=self.e_reset_sw.value(),
            fanuc_swing_dwell_sec=self.e_swing_dwell.value(),
            fanuc_dwell_sec=self.e_dwell.value(),
            fanuc_mcode=self.e_mcode.text().strip() or "M80",
            fanuc_use_subprogram=self.c_sub.isChecked(),
            fanuc_main_number=self.e_main.value(),
            fanuc_rep_sub_number=self.e_sub.value(),
            fanuc_return_to_start=self.c_return.isChecked(),
            fanuc_counter_reset=self.c_reset.isChecked(),
            fanuc_clamp_enabled=self.c_clamp.isChecked(),
            fanuc_clamp_mcode=self.e_clamp_m.text().strip() or "M10",
            fanuc_unclamp_mcode=self.e_unclamp_m.text().strip() or "M11",
            fanuc_clamp_dwell_sec=self.e_clamp_dwell.value(),
            fanuc_unclamp_dwell_sec=self.e_unclamp_dwell.value(),
        )

    def _persist(self, extra=None):
        """FANUC設定（＋extra）を settings.json に記憶する。失敗は無視。"""
        self.settings.update(self._fanuc_settings())
        if extra:
            self.settings.update(extra)
        try:
            save_settings(self.settings)
        except Exception:
            pass

    def _generate(self):
        p = self.params
        return generate_fanuc(
            self._config(),
            rotary=p["rotary"], title=p.get("title", "MEASURE"),
            wheel_pitch=p["wheel_pitch"], wheel_start=p["wheel_start"],
            wheel_end=p["wheel_end"], worm_pitch=p["worm_pitch"],
            worm_range=p["worm_range"], worm_start=p["worm_start"],
            blocks=p["blocks"], repeats=p["repeats"],
            include_division=self.c_div.isChecked(),
            include_repeat=self.c_rep.isChecked(),
        )

    def refresh(self):
        # 手編集中は設定変更でプレビューを上書きしない
        if self.b_edit.isChecked():
            return
        try:
            self.preview.setPlainText(self._generate())
        except Exception as e:
            self.preview.setPlainText(f"プログラムを作れませんでした: {e}")

    def regenerate(self):
        """設定から作り直す（手編集は破棄）。「プレビュー更新」用。"""
        self.b_edit.setChecked(False)
        self.preview.setReadOnly(True)
        try:
            self.preview.setPlainText(self._generate())
        except Exception as e:
            self.preview.setPlainText(f"プログラムを作れませんでした: {e}")

    def toggle_edit(self, on):
        self.preview.setReadOnly(not on)
        self.b_edit.setText("編集中…" if on else "編集")
        if on:
            self.preview.setFocus()

    def save(self):
        # 画面のプレビュー（手編集していればその内容）をそのまま保存する
        text = self.preview.toPlainText()
        default = f"{self.params.get('machine') or 'program'}.NC"
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "測定プログラムを保存", default, "NCプログラム (*.NC *.txt)")
        if not path:
            return
        # 機械が読める形（ISOコードの文字だけ・EOBは改行）にしてから書く。
        # 以前は errors="replace" で日本語が "?" になり、";" もそのまま書いていた
        # ため、制御装置が読み込めなかった。
        data = fanuc.nc_bytes(text, self._eob())
        # 保存先（カード）の空き・ファイル数。書けても制御装置の画面に出てこない
        # ことがある（実機で、全部消して1本だけにしたら出てきた）
        card, warns = param_build.folder_status(Path(path).parent, len(data))
        if warns and QtWidgets.QMessageBox.question(
                self, "保存先の確認",
                "⚠ " + "\n⚠ ".join(warns) + "\n\nこのまま保存しますか？",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                QtWidgets.QMessageBox.No) != QtWidgets.QMessageBox.Yes:
            return
        with open(path, "wb") as f:
            f.write(data)
        self._persist({"nc_eob": self._eob()})  # 次回も同じ設定で作れるよう記憶
        problems = self._check()
        note = ("\n\n※点検で気になる点があります:\n・" + "\n・".join(problems[:4])
                if problems else "")
        QtWidgets.QMessageBox.information(
            self, "保存", f"保存しました:\n{path}\n{card}{note}")

    def _build_send_group(self):
        """「機械へ送信」の送信先設定（方式で共有フォルダ/FTPを切替）。"""
        group = QtWidgets.QGroupBox("機械へ送信（カード不要・LAN）")
        v = QtWidgets.QVBoxLayout(group)
        m_row = QtWidgets.QHBoxLayout()
        m_row.addWidget(QtWidgets.QLabel("方式"))
        m_row.addWidget(self.cmb_send)
        m_row.addStretch(1)
        v.addLayout(m_row)

        self.send_stack = QtWidgets.QStackedWidget()
        # ページ0: 共有フォルダ
        fpage = QtWidgets.QWidget()
        fl = QtWidgets.QHBoxLayout(fpage)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.addWidget(QtWidgets.QLabel("フォルダ"))
        fl.addWidget(self.e_send_folder, 1)
        b_browse = QtWidgets.QPushButton("参照...")
        b_browse.clicked.connect(self._browse_send_folder)
        fl.addWidget(b_browse)
        # ページ1: FTP
        ppage = QtWidgets.QWidget()
        pf = QtWidgets.QFormLayout(ppage)
        pf.setContentsMargins(0, 0, 0, 0)
        host_row = QtWidgets.QHBoxLayout()
        host_row.addWidget(self.e_ftp_host, 1)
        host_row.addWidget(QtWidgets.QLabel("ポート"))
        host_row.addWidget(self.e_ftp_port)
        host_row.addWidget(self.c_ftp_passive)
        pf.addRow("ホスト", host_row)
        cred_row = QtWidgets.QHBoxLayout()
        cred_row.addWidget(QtWidgets.QLabel("ユーザ"))
        cred_row.addWidget(self.e_ftp_user, 1)
        cred_row.addWidget(QtWidgets.QLabel("パスワード"))
        cred_row.addWidget(self.e_ftp_pw, 1)
        pf.addRow("認証", cred_row)
        pf.addRow("送信先フォルダ", self.e_ftp_dir)
        # ページ2: 機械へ直接（FOCAS）
        zpage = QtWidgets.QLabel(
            "FOCAS（PC から機械を直接読み書きする FANUC の仕組み）で、機械のメモリへ直接書きます。"
            "「機械へ送信」を押すと、機械につなぐ画面が開きます。書く前に控えを取り、確認の窓で承認したときだけ書きます。")
        zpage.setWordWrap(True)
        zpage.setTextFormat(QtCore.Qt.PlainText)           # 折り返しの長い文は、横幅の最小値を大きくしやすい
        zpage.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.send_stack.addWidget(fpage)
        self.send_stack.addWidget(ppage)
        self.send_stack.addWidget(zpage)
        v.addWidget(self.send_stack)

        def _sync():
            self.send_stack.setCurrentIndex(
                {"ftp": 1, "focas": 2}.get(self.cmb_send.currentData(), 0))
        self.cmb_send.currentIndexChanged.connect(_sync)
        _sync()
        return group

    def _browse_send_folder(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(
            self, "送信先（機械から見えるフォルダ）を選択", self.e_send_folder.text())
        if path:
            self.e_send_folder.setText(path)

    def _send_settings(self):
        return dict(
            nc_send_method=self.cmb_send.currentData() or "folder",
            nc_send_folder=self.e_send_folder.text().strip(),
            nc_ftp_host=self.e_ftp_host.text().strip(),
            nc_ftp_port=self.e_ftp_port.value(),
            nc_ftp_user=self.e_ftp_user.text().strip(),
            nc_ftp_password=self.e_ftp_pw.text(),
            nc_ftp_dir=self.e_ftp_dir.text().strip(),
            nc_ftp_passive=self.c_ftp_passive.isChecked(),
            nc_eob=self._eob(),
        )

    def do_send(self):
        text = self.preview.toPlainText()
        if not text.strip():
            QtWidgets.QMessageBox.warning(self, "送信", "送るプログラムがありません")
            return
        # FANUC設定＋送信先設定を記憶（次回も同じ設定で送れるように）
        self._persist(self._send_settings())
        if self.cmb_send.currentData() == "focas":
            self._send_by_focas()
            return
        from . import ncsend
        machine = self.params.get("machine") or ""
        self.b_send.setEnabled(False)
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            dest = ncsend.send(text, self.settings, machine=machine,
                               main_number=self.e_main.value())
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            self.b_send.setEnabled(True)
            QtWidgets.QMessageBox.warning(
                self, "送信に失敗しました",
                f"{e}\n\n「送信の使い方」を確認してください。")
            return
        QtWidgets.QApplication.restoreOverrideCursor()
        self.b_send.setEnabled(True)
        QtWidgets.QMessageBox.information(
            self, "送信しました",
            f"機械へ送りました:\n{dest}\n\n"
            "機械側でこのプログラムを選んで運転してください"
            "（安全のため起動は機械側で）。")

    def _send_by_focas(self):
        """機械へ直接（FOCAS）。書く中身は fanuc.nc_bytes の出力のまま。書くかどうかは次の窓で人が決める。"""
        eob = self._eob()
        data = fanuc.nc_bytes(self.preview.toPlainText(), eob)
        dlg = FocasProgramSendDialog(self, self.settings, data, eob,
                                     machine=self.params.get("machine") or "", auto=True)
        dlg.exec()

    SEND_HELP = (
        "測定プログラムを機械へ渡す（LAN または メモリカード）\n"
        "\n"
        "どの渡し方も「機械に取り込んで→メモリから運転」する形で、\n"
        "Data Serverは不要です（内蔵イーサネット または カードでOK）。\n"
        "\n"
        "────────────────────────\n"
        "方式1: フォルダ／メモリカード（おすすめ・簡単）\n"
        "────────────────────────\n"
        "● LAN（内蔵イーサネット）で渡す場合:\n"
        "  ・機械から見える共有フォルダを用意します（このPCの共有 または 機械側の共有）。\n"
        "  ・「方式＝フォルダ／メモリカード」を選び、そのパスを入れます。\n"
        "    例 \\\\192.168.0.10\\nc または \\\\<このPCのIP>\\NC\n"
        "● メモリカード（CF/USB）で渡す場合:\n"
        "  ・カードをこのPCに挿し、そのドライブ/フォルダのパスを入れます。例 E:\\\n"
        "  ・「機械へ送信」で <機番>.NC をカードに書き出す → カードを機械へ挿します。\n"
        "→ どちらも、機械側でそのファイルを選び、取り込んで運転します。\n"
        "\n"
        "<<FTP>>"
        "────────────────────────\n"
        "方式2: FTP（機械がFTPサーバのとき）\n"
        "────────────────────────\n"
        "1. 「方式＝FTP」を選びます。\n"
        "2. ホストに機械のIPアドレス、必要ならユーザー名／パスワード、\n"
        "   送信先フォルダを入れます。つながらないときは「パッシブ」を切り替えます。\n"
        "3. 「機械へ送信」を押す → FTPで <機番>.NC を送ります。\n"
        "4. 機械側でそのファイルを選んで運転します。\n"
        "\n"
        "<</FTP>>"
        "【注意】\n"
        "・このアプリは「渡すだけ」です。安全のため、運転開始（サイクル\n"
        "  スタート）は機械側で人が行ってください（自動起動はしません）。\n"
        "・送信先や接続情報は次回も使えるよう保存されます。\n"
        "\n"
        "【うまくいかないとき】\n"
        "・「フォルダが見つかりません」→ そのパス（共有/カードのドライブ）を\n"
        "  このPCのエクスプローラで開けるか確認してください。\n"
        "<<FTP>>・FTPで失敗 → IP・ユーザー名／パスワード・送信先フォルダ・パッシブ設定を確認してください。\n<</FTP>>"
        "・ファイル名は <機番>.NC です（機番が無ければ Oxxxx.NC）。"
    )

    def show_send_help(self):
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("機械へ送信の使い方")
        dlg.resize(580, 560)
        layout = QtWidgets.QVBoxLayout(dlg)
        text = QtWidgets.QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText(send_help_text(self.settings.get("show_ftp", False)))
        layout.addWidget(text)
        b = QtWidgets.QPushButton("閉じる")
        b.clicked.connect(dlg.accept)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        row.addWidget(b)
        layout.addLayout(row)
        dlg.exec()


def send_help_text(show_ftp):
    """「機械へ送信の使い方」の文。FTP を隠しているときは FTP の段落を除く。"""
    text = ProgramDialog.SEND_HELP
    if show_ftp:
        return text.replace("<<FTP>>", "").replace("<</FTP>>", "")
    return re.sub(r"<<FTP>>.*?<</FTP>>", "", text, flags=re.S)


def _log_param_creation(settings, **f):
    """パラメータ作成のたびに作成ログ(追記式)へ1行残す。

    戻り値は失敗した理由（成功なら ""）。<b>黙って捨てない</b>。
    Excelでログを開いたまま作成すると書けないが、画面は「作成しました」と
    出ていた。ヘルプもDB画面もこれを「厳密な履歴」と言っているので、
    書けなかったことは必ず知らせる。
    """
    path = settings.get("param_log_csv", "")
    if not path:
        return ""
    p = Path(path)
    if not p.is_absolute():
        from .settings import app_dir
        p = app_dir() / p
    try:
        nc_param.append_log(p, {
            "日時": QtCore.QDateTime.currentDateTime().toString("yyyy/MM/dd HH:mm"),
            "型式": f.get("model", ""), "種別": f.get("kind", ""),
            "モード": f.get("mode", ""), "モーター": f.get("motor", ""),
            "制御": f.get("controller", ""), "軸": f.get("axis", ""),
            "Seiban": f.get("seiban", ""), "使用BASIC": f.get("basic", ""),
            "出力ファイル": f.get("out", ""), "反映": f.get("applied", ""),
            "件数": f.get("total", ""),
            # 同じ入力から中身の違う2本を作れるので、選択も残す
            "ソフトリミット": f.get("soft", ""), "0化": f.get("zeroed", "")})
        return ""
    except Exception as e:
        return f"作成ログに記録できませんでした（{e}）"


class ParamLogDialog(QtWidgets.QDialog):
    """作成ログ（追記式の履歴）の閲覧。読み取り専用の一覧表示。"""

    def __init__(self, parent, log_path):
        super().__init__(parent)
        self.setWindowTitle("パラメータ作成ログ")
        fit_to_screen(self, 900, 520)
        v = QtWidgets.QVBoxLayout(self)
        rows = nc_param.read_log(log_path)
        if not rows:
            v.addWidget(QtWidgets.QLabel(f"ログがありません:\n{log_path}"))
        else:
            header, body = rows[0], rows[1:]
            body = list(reversed(body))      # 新しい順
            t = QtWidgets.QTableWidget(len(body), len(header))
            t.setHorizontalHeaderLabels(header)
            t.verticalHeader().setVisible(False)
            t.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
            for i, r in enumerate(body):
                for j in range(len(header)):
                    t.setItem(i, j, QtWidgets.QTableWidgetItem(r[j] if j < len(r) else ""))
            t.resizeColumnsToContents()
            t.horizontalHeader().setStretchLastSection(True)
            v.addWidget(t, 1)
            v.addWidget(QtWidgets.QLabel(f"{len(body)} 件　{log_path}"))
        b = QtWidgets.QPushButton("閉じる"); b.clicked.connect(self.accept)
        row = QtWidgets.QHBoxLayout(); row.addStretch(1); row.addWidget(b)
        v.addLayout(row)


# --- BASIC とパラメータの点検（作成画面5経路で共通に使う）------------------
# 以前は ParamDialog のメソッドだったため、かんたん作成とパラメータDBからは
# 一度も呼ばれていなかった（日常の入口はかんたん作成なので、
# 「途中に %」「実機に無い番号」がまったく警告されていなかった）。
_LAST_DROPPED = []      # confirm_prm が除いた番号（呼び側がログに使う）


def reference_backup(settings, master_path=None):
    """番号照合に使う参照を (テキスト, 出どころの説明) で返す。無ければ ("", "")。

    探す順:
      1. 選んだBASIC自体が実機のものなら、それが実機のバックアップそのもの
         （番号は定義上一致するので照合は不要）
      2. 同じ号機の実機ファイルが同じフォルダにあれば それ
         （例: F23BASIC.prm を選んだとき隣の F23BASIC.DAT）
      3. 同じ号機の実機が無い（PC側のBASICしか無い）とき: フォルダにある
         実機BASIC全部の「番号の和集合」。どの実機も持っていない番号だけが
         引っかかるので、号機ごとの差でむやみに警告しない
      4. 設定の「マスタ/バックアップ」
    """
    if master_path:
        try:
            p = Path(master_path)
            raw = p.read_bytes()
            if param_origin.classify(raw)["verdict"] in ("machine", "converted"):
                return "", ""        # 実機そのもの＝照合する相手が要らない
            unit = re.match(r"[A-Za-z]*\d+", p.stem)
            if unit:
                for sib in sorted(p.parent.iterdir()):
                    if sib == p or not sib.is_file():
                        continue
                    if not sib.stem.upper().startswith(unit.group(0).upper()):
                        continue
                    if param_origin.classify(sib.read_bytes())["verdict"] in (
                            "machine", "converted"):
                        return (sib.read_bytes().decode("cp932", errors="replace"),
                                f"同じ号機の実機 {sib.name}")
            # 同じ号機の実機が無い＝PC側しか無い場合
            text = raw.decode("cp932", errors="replace")
            ref, used = param_build.machine_reference(p.parent, like=text,
                                                      exclude=p)
            if ref:
                return ref, (f"フォルダの実機BASIC {len(used)}本の番号を合わせたもの"
                             f"（{', '.join(used[:3])}{' ほか' if len(used) > 3 else ''}）")
        except Exception:
            pass
    path = str((settings or {}).get("param_master_backup") or "").strip()
    if not path:
        return "", ""
    try:
        return (Path(path).read_bytes().decode("cp932", errors="replace"),
                f"設定のマスタ/バックアップ {Path(path).name}")
    except Exception:
        return "", ""

def plan_prepare(owner, raw, *, values=None, axis=None, axis_values=None, common=None,
                 seiban="", master_path="", focas_base=False, zero_scope=None):
    """作成画面の _plan の中身。**作成処理は必ず param_build.prepare を通す**（ここだけが呼ぶ）。

    focas_base=True（土台が FOCAS の控え）のとき:
      ・reference=""  FOCAS の控えには、機械に実在する番号（N09802・N09820〜N09999 など）が入っている。
        BASIC フォルダの「番号の和集合」と比べると、それを「実機に無い番号」と誤って警告してしまうため。
        （出どころを呼ぶ側が知っているので、判定の形を変えずに、ここで渡す）
      ・個体データ（1850〜1852）を0にする範囲は、既定で製品の軸だけ（zero_scope="all" で全軸）。
    それ以外は今までどおり（BASIC を参照し、0にするのは全軸）。
    """
    if focas_base:
        ref, scope = "", (zero_scope or "product")
    else:
        ref, _how = reference_backup(owner.settings, master_path or None)
        scope = zero_scope or "all"
    return param_build.prepare(
        raw, values, axis=axis, axis_values=axis_values, common=common,
        seiban=seiban, zero_params=owner._zero_params(),
        soft_limit=owner._soft_limit(), soft_params=owner._soft_params(),
        eob=param_eob(owner.settings), reference=ref, zero_scope=scope)


def check_basic(parent, settings, master_path):
    """選んだBASICが制御装置向きかを見て、問題があれば確認を取る。

    BASICは元データなので、これ自体を機械へ入れるわけではない。見るのは
    「そこから作る製品ファイルが読めるか」に効く点だけ:
      ・実機が出したものか（PC製は、その制御装置に無い番号が混じることがある）
      ・実機のバックアップと番号がずれていないか
    区切り(EOB)はアプリが出力時に実機の形へそろえるので、ここでは問わない。
    """
    try:
        data = Path(master_path).read_bytes()
    except Exception:
        return True
    info = param_origin.classify(data)
    text = data.decode("cp932", errors="replace")
    problems = []
    # その機械の個体データ（原点・グリッドシフト）が入っていないか。
    # 仕様が同じ号機でも原点は据付けごとに違うので、流用してはいけない。
    # 号機マスタの容量と、ファイルのアンプ最大電流が合っているか。
    # 合わなければ「その号機のファイルではない」か「マスタが古い」。
    unit = param_origin.unit_of(Path(master_path).name)
    # 号機マスタは画面が持っている（持たない画面もあるので getattr で受ける）
    known = getattr(parent, "_controllers", None) or []
    ctl = next((c for c in known
                if str(c.unit).strip() == unit), None) if unit else None
    cap_ng = controllers.check_capacity_match(
        text, ctl, (settings or {}).get("amp_current_map"))
    if cap_ng:
        problems.append("号機マスタの容量と合いません（" + " ／ ".join(cap_ng)
                        + "）。実機のファイルが正しければマスタが古いので、"
                          "制御装置マスタの「BASICに合わせる…」で直せます")
    # 個体データ（原点・グリッドシフト）。作成時に0にする設定なら、
    # そちらで直るものは警告しない（自動で直すものを毎回聞かない）。
    indiv = fanuc_param.individual_data(text)
    getzp = getattr(parent, "_zero_params", None)
    zp = (getzp() if callable(getzp) else zero_params_for(settings)) or ()
    if zp:
        zero_nums = {fanuc_param._norm_num(x) for x in zp}
        indiv = [x for x in indiv
                 if not any(f"N{n}" in x for n in zero_nums)]
    if indiv:
        problems.append(
            "このBASICには機械の個体データが入っています（"
            + " ／ ".join(indiv)
            + "）。別の号機に使うと原点がずれます")
    # 「機械から取ったBASIC」はアプリが FOCAS で機械から直接読んで保存したもの（区切りは LF のみになる）。
    # 中身は実機の値なので「PCで作られた」とは言わない（2026-12-05 23号機で誤って出ていた）
    try:
        from . import first_unit as _fu
        from_machine = (Path(master_path).resolve().parent
                        == _fu.machine_basic_dir(settings).resolve())
    except Exception:
        from_machine = False
    if info["verdict"] == "pc" and not from_machine:
        problems.append(
            f"このBASICはPCで作られたものです（{info['reasons'][0]}）。"
            "実機が出したバックアップを使う方が確実です")
    ref, how = reference_backup(settings, master_path)
    if ref:
        extra = fanuc_param.unknown_numbers(text, ref)
        if extra:
            problems.append(
                f"実機に無い番号が {len(extra)}個 あります"
                f"（N{extra[0]:05d}〜N{extra[-1]:05d}／照合元: {how}）。"
                "作成のときに除くこともできます")
    problems += [p for p in fanuc_param.validate_prm(text)
                 if "実機のバックアップに無い" not in p]
    if not problems:
        return True
    return QtWidgets.QMessageBox.question(
        parent, "BASICの点検",
        f"{Path(master_path).name} に気になる点があります:\n\n・"
        + "\n・".join(problems[:6])
        + "\n\nこのBASICで作成を続けますか？",
        QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
        QtWidgets.QMessageBox.No) == QtWidgets.QMessageBox.Yes

def confirm_prm(parent, settings, text, fmt, fname, master_path=""):
    """書き込む前に点検する。戻り値は「書き出すテキスト」、中止なら None。

    実機に無い番号が見つかったら、その場で除いて作れるようにする。
    実機のバックアップが手元に無く、PC側のBASICしか無くても、
    制御装置が取り込めるファイルを作れるようにするため。
    除くのは「フォルダのどの実機BASICにも無い番号」だけなので、
    その制御装置が持っている番号を落とすことはない。
    """
    if fmt != "fanuc":
        return text
    ref, how = reference_backup(settings, master_path)
    problems = fanuc_param.validate_prm(text, ref)
    if not problems:
        return text
    extra = fanuc_param.unknown_numbers(text, ref) if ref else []
    msg = (f"{fname} に、制御装置が取り込めないおそれのある点があります:\n\n・"
           + "\n・".join(problems[:6]))
    box = QtWidgets.QMessageBox(parent)
    box.setWindowTitle("パラメータの点検")
    box.setIcon(QtWidgets.QMessageBox.Warning)
    if extra:
        box.setText(msg + f"\n\n照合元: {how}")
        b_drop = box.addButton(f"実機に無い{len(extra)}個を除いて作成",
                               QtWidgets.QMessageBox.AcceptRole)
        b_keep = box.addButton("そのまま作成", QtWidgets.QMessageBox.DestructiveRole)
        box.addButton("中止", QtWidgets.QMessageBox.RejectRole)
        box.setDefaultButton(b_drop)
        box.exec()
        if box.clickedButton() is b_drop:
            kept, removed = fanuc_param.drop_numbers(text, extra)
            _LAST_DROPPED[:] = removed
            return kept
        return text if box.clickedButton() is b_keep else None
    box.setText(msg + "\n\nこのまま作成しますか？")
    box.addButton("作成", QtWidgets.QMessageBox.AcceptRole)
    box.addButton("中止", QtWidgets.QMessageBox.RejectRole)
    box.exec()
    return text if box.buttonRole(box.clickedButton()) == \
        QtWidgets.QMessageBox.AcceptRole else None


def _preview_row(r):
    """プレビュー行を (番号, 軸, 旧値, 新値, 区分, 変わるか) にそろえる。

    古い3列・4列の形も受け取れるようにして、呼び側を一度に直さなくてよくする。
    「変わるか」は新値の文字列比較ではなく旗で持つ（文言を変えると壊れるため）。
    """
    if len(r) >= 6:
        return (str(r[0]), r[1], str(r[2]), str(r[3]), r[4], bool(r[5]))
    if len(r) == 4:
        num, axis, old, new = r[0], r[1], str(r[2]), str(r[3])
    else:
        num, axis, old, new = r[0], "", str(r[1]), str(r[2])
    return (str(num), axis, old, new, param_build.KIND_PRODUCT, old != new)


class ParamPreviewDialog(QtWidgets.QDialog):
    """作成前プレビュー: BASIC の旧値 → これから書き込む新値 を一覧で確認する。

    入力ミス防止のため、書き込む前に「番号・旧値→新値」を見せて OK/中止を選ぶ。
    旧値と新値が違う行を強調する。
    """

    def __init__(self, parent, rows, subtitle="", out_dir="", need=0):
        super().__init__(parent)
        self.setWindowTitle("作成前プレビュー（旧値→新値）")
        fit_to_screen(self, 560, 460)
        v = QtWidgets.QVBoxLayout(self)
        # 出力先（カード）の空きとファイル数。書けても制御装置の画面に出てこない
        # ことがあるので、作る前にここで見せる
        note, warns = param_build.folder_status(out_dir, need) if out_dir else ("", [])
        if warns:
            w = QtWidgets.QLabel("⚠ " + "\n⚠ ".join(warns))
            w.setWordWrap(True)
            w.setStyleSheet("background:#fef2f2; color:#b91c1c; padding:6px; "
                            "border:1px solid #fecaca; border-radius:4px;")
            v.addWidget(w)
        # rows は (番号, 旧, 新) / (番号, 軸, 旧, 新) /
        #        (番号, 軸, 旧, 新, 区分, 変わるか)  ← param_build.prepare の形
        norm = [_preview_row(r) for r in rows]
        changed = sum(1 for r in norm if r[5])
        missing = sum(1 for r in norm if r[4] == param_build.KIND_MISSING)
        note2 = ""
        if missing:
            # 「BASICにその番号が無い」は読込失敗の原因になった条件そのもの。
            # ふつうの変更行と同じ見た目で埋もれさせない
            note2 = f"\nうち {missing} 件は BASIC にその番号がありません（要確認）。"
        head = QtWidgets.QLabel(
            (subtitle + "\n" if subtitle else "")
            + f"全 {len(norm)} 件中 {changed} 件が BASIC と変わります。"
              "内容を確認して『作成』を押してください。" + note2
            + ("\n" + note if note else ""))
        head.setWordWrap(True)
        v.addWidget(head)
        cols = ["番号", "軸", "区分", "旧値(BASIC)", "新値"]
        src_map = getattr(parent, "_tk_src_map", None) or {}
        if src_map:
            cols.append("出どころ")
        t = QtWidgets.QTableWidget(len(norm), len(cols))
        t.setHorizontalHeaderLabels(cols)
        t.verticalHeader().setVisible(False)
        t.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        colors = {param_build.KIND_MISSING: "#b91c1c",   # BASICに無い＝いちばん危ない
                  param_build.KIND_ZERO: "#b45309",      # 0にする（個体データの消去）
                  param_build.KIND_SOFT: "#1d4ed8"}      # ソフトリミット
        for i, (num, axis, old, new, kind, is_chg) in enumerate(norm):
            cells = (num, str(axis), kind, old, new) + ((src_map.get(str(num).lstrip("N"), ""),) if src_map else ())
            for j, text in enumerate(cells):
                it = QtWidgets.QTableWidgetItem(text)
                color = colors.get(kind)
                if color and j in (2, 4):
                    it.setForeground(QtGui.QBrush(QtGui.QColor(color)))
                elif not is_chg:
                    it.setForeground(QtGui.QBrush(QtGui.QColor("#9ca3af")))  # 変わらない行
                t.setItem(i, j, it)
        t.resizeColumnsToContents()
        v.addWidget(t, 1)
        legend = QtWidgets.QLabel(
            f"<span style='color:#b91c1c'>■</span> {param_build.KIND_MISSING}"
            f"　<span style='color:#b45309'>■</span> {param_build.KIND_ZERO}"
            f"　<span style='color:#1d4ed8'>■</span> {param_build.KIND_SOFT}"
            f"　<span style='color:#9ca3af'>■</span> 変わらない行")
        legend.setTextFormat(QtCore.Qt.RichText)
        v.addWidget(legend)
        bb = QtWidgets.QDialogButtonBox()
        ok = bb.addButton("作成", QtWidgets.QDialogButtonBox.AcceptRole)
        ok.setObjectName("primary")
        bb.addButton("中止", QtWidgets.QDialogButtonBox.RejectRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)


class FtpServerDialog(QtWidgets.QDialog):
    """このPCをFTPサーバーにして、制御装置に直接ファイルを取りに来させる。

    FANUCの組込みイーサネットの「FTP転送」は、制御装置がPCへ<b>取りに行く</b>
    作りなので、PC側にサーバーが要る。別のソフトを入れなくて済むよう、
    アプリの中で動かす。開いている間だけ動き、閉じると止まる（止め忘れ防止）。
    """

    def __init__(self, parent, settings):
        super().__init__(parent)
        self.settings = settings
        self.server = None
        self.setWindowTitle("FTPサーバー（カード無しで機械へ渡す）")
        fit_to_screen(self, 620, 560)
        v = QtWidgets.QVBoxLayout(self)

        lead = QtWidgets.QLabel(
            "このPCを<b>ファイルを渡す係</b>にして、<b>機械から取り込める</b>ようにします"
            "（メモリカードを持ち歩かなくてよくなります）。<br>"
            "<b>上から順に ① → ② → ③ とやれば終わりです。</b><br>"
            "社内LAN・機械と1対1の配線での利用を想定しています"
            "（FTPは中身を暗号化しません）。")
        lead.setWordWrap(True)
        lead.setTextFormat(QtCore.Qt.RichText)
        v.addWidget(lead)

        box = QtWidgets.QGroupBox("① このPCの設定（ふつうは公開フォルダを選ぶだけ）")
        f = QtWidgets.QFormLayout(box)
        self.e_root = QtWidgets.QLineEdit(str(
            settings.get("ftp_root") or settings.get("param_out_folder")
            or settings.get("nc_send_folder") or ""))
        self.e_root.setPlaceholderText("機械に見せるフォルダ（ここに .NC / .DAT を置きます）")
        f.addRow("公開フォルダ", self._browse_row(self.e_root))
        self.e_user = QtWidgets.QLineEdit(str(settings.get("ftp_user",
                                                           ftpserver.DEFAULT_USER)))
        self.e_pass = QtWidgets.QLineEdit(str(settings.get("ftp_password",
                                                          ftpserver.DEFAULT_PASSWORD)))
        row = QtWidgets.QHBoxLayout(); row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.e_user, 1)
        row.addWidget(QtWidgets.QLabel("パスワード"))
        row.addWidget(self.e_pass, 1)
        f.addRow("ユーザー名", row)
        self.sp_port = QtWidgets.QSpinBox()
        self.sp_port.setRange(1, 65535)
        self.sp_port.setValue(int(settings.get("ftp_port", ftpserver.DEFAULT_PORT)))
        self.sp_port.setToolTip("FTPの決まりの番号は21です。制御装置にも同じ番号を入れます")
        self.cmb_style = QtWidgets.QComboBox()
        self.cmb_style.addItem("UNIX形式（ふつうはこちら）", "unix")
        self.cmb_style.addItem("MS-DOS形式（一覧が出ないとき）", "dos")
        j = self.cmb_style.findData(settings.get("ftp_list_style", "unix"))
        if j >= 0:
            self.cmb_style.setCurrentIndex(j)
        prow = QtWidgets.QHBoxLayout(); prow.setContentsMargins(0, 0, 0, 0)
        prow.addWidget(self.sp_port)
        prow.addWidget(QtWidgets.QLabel("一覧の形"))
        prow.addWidget(self.cmb_style, 1)
        f.addRow("ポート番号", prow)
        v.addWidget(box)

        v.addWidget(QtWidgets.QLabel("② ここを押して、渡す係をはじめる"))
        btns = QtWidgets.QHBoxLayout()
        self.b_start = QtWidgets.QPushButton("開始")
        self.b_start.setObjectName("primary")
        self.b_start.clicked.connect(self.start)
        self.b_stop = QtWidgets.QPushButton("停止")
        self.b_stop.clicked.connect(self.stop)
        self.b_stop.setEnabled(False)
        # 「押したけど合っているのか分からない」を無くす。自分でつないで確かめる
        self.b_test = QtWidgets.QPushButton("つながるか試す")
        self.b_test.setEnabled(False)
        self.b_test.setToolTip(
            "このPCが自分のFTPサーバーにつないで、ファイルを渡せるか確かめます。\n"
            "※ここでOKでも「機械からつながるか」は別です（配線・IP・ファイアウォール）")
        self.b_test.clicked.connect(self.self_test)
        self.b_why = QtWidgets.QPushButton("いまどこで止まっている？")
        self.b_why.setEnabled(False)
        self.b_why.setToolTip(
            "機械とのやり取りの記録から、どこまで進んでいるかを調べて、\n"
            "次に見るところを出します")
        self.b_why.clicked.connect(self.show_diagnosis)
        self.lbl_state = QtWidgets.QLabel("停止中")
        btns.addWidget(self.b_start); btns.addWidget(self.b_stop)
        btns.addWidget(self.b_test); btns.addWidget(self.b_why)
        btns.addWidget(self.lbl_state, 1)
        v.addWidget(hscroll_buttons(btns))

        self.tbl = QtWidgets.QTableWidget(0, 2)
        self.tbl.setHorizontalHeaderLabels(["制御装置の項目", "入れる値"])
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tbl.horizontalHeader().setStretchLastSection(True)
        self.tbl.setMinimumHeight(150)
        hdr = QtWidgets.QHBoxLayout()
        lab = QtWidgets.QLabel(
            "③ 制御装置の <b>FTP転送 → 接続先1</b>"
            "（必ず <b>[内蔵ポート]</b> の画面）に、この値を入れる")
        lab.setWordWrap(True)
        hdr.addWidget(lab, 1)
        b_copy = QtWidgets.QPushButton("文字でコピー")
        b_copy.setToolTip("メモ帳などに貼って、機械の前で見ながら入力できます")
        b_copy.clicked.connect(self._copy_table)
        hdr.addWidget(b_copy)
        v.addLayout(hdr)
        v.addWidget(self.tbl)
        self.lbl_wait = QtWidgets.QLabel("")
        self.lbl_wait.setWordWrap(True)
        v.addWidget(self.lbl_wait)

        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(400)
        self.log.setPlaceholderText("機械から接続があると、ここに出ます")
        v.addWidget(self.log, 1)

        bb = QtWidgets.QDialogButtonBox()
        bb.addButton("閉じる", QtWidgets.QDialogButtonBox.RejectRole)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        wrap_long_labels(self)
        wrap_scrollable(self, keep_bottom=1)
        # 入力を変えたら早見表もすぐ直す（古い値を機械に書き写さないため）
        for w, sig in ((self.e_user, "textChanged"), (self.e_pass, "textChanged"),
                       (self.sp_port, "valueChanged"),
                       (self.cmb_style, "currentIndexChanged"),
                       (self.e_root, "textChanged")):
            getattr(w, sig).connect(lambda *_a: self._refresh_table())
        self._refresh_table()

    def _browse_row(self, line):
        w = QtWidgets.QWidget(); h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(line, 1)
        b = QtWidgets.QPushButton("参照…")
        b.clicked.connect(self._browse)
        h.addWidget(b)
        return w

    def _browse(self):
        p = QtWidgets.QFileDialog.getExistingDirectory(
            self, "機械に見せるフォルダ", self.e_root.text())
        if p:
            self.e_root.setText(p)
            self._refresh_table()

    def _refresh_table(self):
        port = self.server.port if self.server else self.sp_port.value()
        rows = [("ホスト名(IPアドレス)",
                 "／".join(ftpserver.local_ip_addresses()) or "（PCのIPが取れません）"),
                ("ポート番号", str(port)),
                ("ユーザー名", self.e_user.text() or "（空欄）"),
                ("パスワード", self.e_pass.text() or "（空欄）"),
                ("ログインフォルダ", "（空欄のまま）")]
        self.tbl.setRowCount(len(rows))
        for i, (k, val) in enumerate(rows):
            self.tbl.setItem(i, 0, QtWidgets.QTableWidgetItem(k))
            it = QtWidgets.QTableWidgetItem(val)
            it.setFont(QtGui.QFont("monospace"))
            self.tbl.setItem(i, 1, it)
        self.tbl.resizeColumnsToContents()
        self.tbl.horizontalHeader().setStretchLastSection(True)

    def _note_hit(self, line):
        """機械の動きを数えて、表示を出し直す（_append_log から呼ばれる）。"""
        if not line:
            return
        if "接続 " in line and not line.split()[-1].startswith("127."):
            self._hits = getattr(self, "_hits", 0) + 1
            self._last_hit = line.split()[0]
        elif not ("230 Login" in line or "530 Login" in line):
            return                      # 表示が変わる行だけ出し直す
        QtCore.QMetaObject.invokeMethod(self, "_show_waiting",
                                        QtCore.Qt.QueuedConnection)

    def _append_log(self, line):
        self._note_hit(line)
        # 通信スレッドから呼ばれるので、GUIへは必ずキューで渡す
        QtCore.QMetaObject.invokeMethod(
            self.log, "appendPlainText", QtCore.Qt.QueuedConnection,
            QtCore.Q_ARG(str, line))

    def _copy_table(self):
        """早見表を文字にしてコピーする（機械の前で見ながら入力するため）。"""
        rows = [f"{self.tbl.item(i, 0).text()}\t{self.tbl.item(i, 1).text()}"
                for i in range(self.tbl.rowCount())]
        QtWidgets.QApplication.clipboard().setText(
            "制御装置の FTP転送 → 接続先1（[内蔵ポート]の画面）\n" + "\n".join(rows))
        self._append_log("　早見表をコピーしました")

    def self_test(self):
        """自分のFTPサーバーにつないで、ファイルを渡せるか確かめる。

        「開始を押したけど、これで合っているのか分からない」を無くすため。
        """
        if not self.server:
            return
        ips = ftpserver.local_ip_addresses()
        host = ips[0] if ips else "127.0.0.1"
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            ok, lines = ftpserver.self_test(
                host, self.server.port, self.e_user.text().strip(),
                self.e_pass.text(), root=self.e_root.text().strip())
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        for l in lines:
            self._append_log("　" + l)
        if ok:
            QtWidgets.QMessageBox.information(
                self, "つながるか試す",
                "アプリ側は正常です。\n\n" + "\n".join(lines)
                + "\n\n次は機械側です。③の値を制御装置に入れて、"
                  "機械の画面でファイル一覧を出してください。\n"
                  "出てこない場合は ①ファイアウォールの許可 ②機械と同じネットワーク内か"
                  "（ping）③ポート番号が21か を順に見てください。")
        else:
            QtWidgets.QMessageBox.warning(
                self, "つながるか試す",
                "アプリ側で止まっています。\n\n" + "\n".join(lines)
                + "\n\nポート番号を変えて（例 2121）もう一度試すと通ることが"
                  "あります。その場合は制御装置側の『ポート番号』も同じ値に"
                  "してください。")

    def show_diagnosis(self):
        """機械とのやり取りの記録から、どこで止まっているかを言う。"""
        head, todo = ftpserver.diagnose(self.server)
        msg = head + ("\n\n次に見るところ:\n・" + "\n・".join(todo) if todo else "")
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle("いまどこで止まっている？")
        box.setTextFormat(QtCore.Qt.RichText)
        box.setText(msg.replace("\n", "<br>").replace("・", "・"))
        box.setIcon(QtWidgets.QMessageBox.Information if not todo
                    else QtWidgets.QMessageBox.Warning)
        box.exec()
        self._append_log("　診断 " + head.replace("<b>", "").replace("</b>", ""))

    def _check_received(self, path):
        """機械から受け取ったファイルをその場で点検する（バックアップの取りこぼし防止）。

        壊れたバックアップは、取った直後に見ないと気づけない。実データの
        F35BASIC は途中の % で258行が読まれない状態のまま置かれていた。
        """
        note, problems = param_build.check_received(path)
        if note:
            self._append_log("　点検 " + note)
        # ⚠は全部出す（F35の「途中に %」のような本命を消さないため）が、
        # 行単位の細かい指摘は丸める。ログは400行で流れてしまう
        heavy = [p for p in problems if not p.startswith("行")]
        light = [p for p in problems if p.startswith("行")]
        for p in heavy[:12]:
            self._append_log("　⚠ " + p)
        if len(heavy) > 12:
            self._append_log(f"　⚠ ほか {len(heavy) - 12} 件")
        if light:
            self._append_log(f"　⚠ 行ごとの指摘が {len(light)} 件（先頭: {light[0][:40]}）")
        if not problems and note:
            self._append_log("　点検OK")

    def start(self):
        root = self.e_root.text().strip()
        if not root or not Path(root).is_dir():
            QtWidgets.QMessageBox.warning(
                self, "FTPサーバー", "公開フォルダ（存在するフォルダ）を指定してください")
            return
        try:
            self.server = ftpserver.FtpServer(
                root, port=self.sp_port.value(),
                user=self.e_user.text().strip(),
                password=self.e_pass.text(),
                list_style=self.cmb_style.currentData(),
                log_func=self._append_log, on_stored=self._check_received)
            self.server.start()
        except OSError as e:
            self.server = None
            QtWidgets.QMessageBox.warning(
                self, "FTPサーバー",
                f"開始できません:\n{e}\n\n"
                "・同じ番号を他のソフトが使っていないか\n"
                "・Windowsのファイアウォールで許可したか\n"
                "を確認してください（21番が使えなければ 2121 などでも動きます。"
                "その場合は制御装置側の『ポート番号』も同じ値にしてください）")
            return
        self.lbl_state.setText(f"動作中  {self.server.address()}")
        self.lbl_state.setStyleSheet("color:#166534; font-weight:bold;")
        self.b_start.setEnabled(False); self.b_stop.setEnabled(True)
        self.b_test.setEnabled(True); self.b_why.setEnabled(True)
        for w in (self.e_root, self.e_user, self.e_pass, self.sp_port, self.cmb_style):
            w.setEnabled(False)
        self._hits = 0
        self._show_waiting()
        self._refresh_table()
        self._persist()

    def stop(self):
        if self.server:
            self.server.stop()
            self.server = None
        self.lbl_state.setText("停止中")
        self.lbl_state.setStyleSheet("")
        self.b_start.setEnabled(True); self.b_stop.setEnabled(False)
        self.b_test.setEnabled(False); self.b_why.setEnabled(False)
        self.lbl_wait.setText("")
        for w in (self.e_root, self.e_user, self.e_pass, self.sp_port, self.cmb_style):
            w.setEnabled(True)

    @QtCore.Slot()
    def _show_waiting(self):
        """機械から来たかどうかを、ひと目で分かるように出す。"""
        if not self.server:
            self.lbl_wait.setText("")
            return
        amber = ("background:#fffbeb; color:#b45309; padding:6px;"
                 "border:1px solid #f59e0b; border-radius:4px;")
        red = ("background:#fef2f2; color:#b91c1c; padding:6px; font-weight:bold;"
               "border:1px solid #fecaca; border-radius:4px;")
        green = ("background:#dcfce7; color:#166534; padding:6px; font-weight:bold;"
                 "border:1px solid #86efac; border-radius:4px;")
        hits = getattr(self, "_hits", 0)
        if self.server.logged_in:
            # 「つないできた」だけでは成功とは言えない。ログインまで通って初めて
            # ファイルが見える（つないだ直後に断られている例が実機であった）
            self.lbl_wait.setText(
                f"機械からログインできました（{self.server.logged_in}回・最後 "
                f"{getattr(self, '_last_hit', '')}）。うまくいっています")
            self.lbl_wait.setStyleSheet(green)
        elif self.server.login_ng:
            self.lbl_wait.setText(
                "機械からの接続は届いていますが、<b>ログインで断られています</b>。"
                "ユーザー名とパスワードを確かめてください"
                "（制御装置は小文字を送れないので、打った文字に関わらず"
                "大文字で届きます。大文字小文字は区別していないので、"
                "<b>文字そのもの</b>が合っているか見てください）")
            self.lbl_wait.setTextFormat(QtCore.Qt.RichText)
            self.lbl_wait.setStyleSheet(red)
        elif not hits:
            self.lbl_wait.setText(
                "まだ機械から接続がありません（③を入れて、機械の画面で"
                "ファイル一覧を出してください）")
            self.lbl_wait.setStyleSheet(amber)
        else:
            self.lbl_wait.setText(
                f"機械から接続がありました（{hits}回）。ログインの返事を待っています")
            self.lbl_wait.setStyleSheet(amber)

    def _persist(self):
        self.settings["ftp_root"] = self.e_root.text().strip()
        self.settings["ftp_user"] = self.e_user.text().strip()
        self.settings["ftp_password"] = self.e_pass.text()
        self.settings["ftp_port"] = self.sp_port.value()
        self.settings["ftp_list_style"] = self.cmb_style.currentData()
        try:
            save_settings(self.settings)
        except Exception:
            pass

    def closeEvent(self, event):
        self.stop()                     # 閉じたら必ず止める（止め忘れ防止）
        super().closeEvent(event)

    def reject(self):
        self.stop()
        super().reject()


def _focas_pick_host(settings, host, port, progress, *, auto):
    """つなぐ先の IP を決める（別スレッドで呼ぶ）。auto でなければ入れた IP のまま。

    auto のとき: 入れた IP の窓口（ポート 8193）が開いていなければ、台帳の IP と
    同じ LAN の中を探して、見つかった機械の IP を返す（focas_find。FOCAS の命令は送らない）。
    見つからなければ FocasError（connect）。
    """
    if (not auto or not settings.get("focas_auto_find", True)
            or focas_find.port_open(host, port, timeout=1.0)):
        return host
    progress(0, 1, "機械を探しています（同じ LAN の中）")
    reg = focas_find.registry_path(settings)
    try:
        known = focas_find.known_ips(reg)
    except Exception:
        known = []
    found = focas_find.find_machines(
        focas_find.candidate_hosts([host] + known), port, first_only=True)
    if not found:
        raise focas_client.FocasError(
            "connect",
            f"{host} に機械が見つかりません。同じ LAN の中も探しましたが、"
            f"FOCAS のポート（{port}）が開いている機械はありませんでした",
            hint="LAN ケーブル・機械の電源・PC の IP アドレス（機械と同じ 192.168.1.x か）を確かめてください")
    return found[0]


def _focas_registry_unit(settings, ident, host):
    """台帳に IP を残し、人が前に選んだ号機（CNC ID で引く）を返す。台帳が読めなくても止めない。"""
    reg = focas_find.registry_path(settings)
    cid = (ident or {}).get("cnc_id")
    try:
        unit = focas_find.unit_for(reg, cid)
        focas_find.remember(reg, cid, ip=host)
    except Exception:
        return ""
    return unit


def _focas_registry_set_unit(settings, ident, unit, host=""):
    """人が号機を選んだら、CNC ID と組にして台帳に残す（次から CNC ID で引ける）。"""
    cid = (ident or {}).get("cnc_id")
    if not cid or not unit:
        return
    try:
        focas_find.remember(focas_find.registry_path(settings), cid, ip=host or None, unit=unit)
    except Exception:
        pass


def _select_unit(cmb, unit):
    """号機の選択肢から unit を選ぶ。候補に無ければ足して選ぶ（台帳の号機が号機マスタの候補外のとき）。"""
    i = cmb.findData(unit)
    if i < 0:
        cmb.addItem(f"号機{unit}（台帳）", unit)
        i = cmb.count() - 1
    cmb.setCurrentIndex(i)


class _FocasJob(QtCore.QThread):
    """機械への命令を別スレッドで行う（待っている間に画面が固まらないように）。"""

    finished_ok = QtCore.Signal(object)
    failed = QtCore.Signal(object)
    progress = QtCore.Signal(int, int, str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self._fn = fn

    def run(self):
        try:
            res = self._fn(lambda d, t, n: self.progress.emit(int(d), int(t), str(n)))
        except BaseException as e:          # 画面へ渡す（スレッドの中で握りつぶさない）
            self.failed.emit(e)
        else:
            self.finished_ok.emit(res)


class FocasDialog(QtWidgets.QDialog):
    """機械と直接つなぐ（FOCAS）。つなぐ・状態・控え・自己診断。**読むだけで、機械には何も書かない。**

    FOCAS は、PC から機械（制御装置）をネットワークで直接読み書きする FANUC の仕組み。
    32bit Python の別プロセス（ヘルパー）を通して動かす（focas_client / focas_helper）。
    ダイアログを作っただけではヘルパーを起動しない。起動は「つなぐ」を押したとき。
    閉じると必ず切る（握ったままにしない）。
    """

    log_line = QtCore.Signal(str)

    def __init__(self, parent, settings, *, auto=False):
        super().__init__(parent)
        self.settings = settings
        # auto: 開いたら自動でつなぐ・入れた IP に居なければ LAN の中を探す・台帳（CNC ID→号機）を使う。
        # アプリの画面から開くときだけ True（試験では False。勝手に LAN を探さない）
        self._auto = bool(auto)
        self._reg_unit = ""
        self.client = None
        self._job = None
        self._busy = False
        self._busy_quiet = False
        self._on_ok = None
        self._on_err = None
        self._cancel = False
        self._connected = False
        self._ident = None
        self._status = None
        self._alarms = []
        self._last_error = None
        self._session_backup = None      # この回に取った控え (フォルダ, 情報)
        self._last_backup = None         # 前回までの控え (フォルダ, 情報)
        self._controllers = []
        self._report = ""
        self._closed = False             # 閉じた後は、命令を始めない（古いクライアントを起こさない）
        self._state_err = False          # lbl_state が赤いエラーの文になっている
        self._state_err_poll = False     # その赤い文は、2秒ごとの読み直しの失敗によるもの
        self.setWindowTitle("機械と直接つなぐ（FOCAS）")
        fit_to_screen(self, 760, 720)
        v = QtWidgets.QVBoxLayout(self)

        lead = QtWidgets.QLabel(
            "<b>FOCAS</b>（フォーカス）は、PC から機械（制御装置）をネットワークで直接読む FANUC の仕組みです。"
            "この画面は<b>読むだけ</b>で、機械には何も書きません。<br>"
            "<b>上から ① → ② → ③ の順に進めてください。</b>"
            "社内LAN・機械と1対1の配線での利用を想定しています。")
        lead.setWordWrap(True)
        lead.setTextFormat(QtCore.Qt.RichText)
        v.addWidget(lead)

        # ① つなぐ
        box = QtWidgets.QGroupBox("① 機械につなぐ")
        f = QtWidgets.QFormLayout(box)
        self.e_host = QtWidgets.QLineEdit(str(settings.get("focas_host", "192.168.1.1")))
        self.e_host.setPlaceholderText("機械の IP アドレス（例 192.168.1.1）")
        self.sp_port = QtWidgets.QSpinBox()
        self.sp_port.setRange(1, 65535)
        self.sp_port.setValue(int(settings.get("focas_port", 8193)))
        self.sp_port.setToolTip("FOCAS の決まりの番号は 8193 です")
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.e_host, 1)
        row.addWidget(QtWidgets.QLabel("ポート番号"))
        row.addWidget(self.sp_port)
        f.addRow("機械の IP アドレス", row)
        btns = QtWidgets.QHBoxLayout()
        self.b_connect = QtWidgets.QPushButton("つなぐ")
        self.b_connect.setObjectName("primary")
        self.b_connect.clicked.connect(self.connect_machine)
        self.b_disconnect = QtWidgets.QPushButton("切る")
        self.b_disconnect.clicked.connect(self.disconnect_machine)
        self.b_setup = QtWidgets.QPushButton("はじめての設定")
        self.b_setup.setToolTip("FOCAS 用の Python（32bit）と、FANUC のライブラリ（Fwlib32.dll）の場所を選びます")
        self.b_setup.clicked.connect(self.first_setup)
        self.lbl_state = QtWidgets.QLabel("つながっていません")
        self.lbl_state.setWordWrap(True)
        btns.addWidget(self.b_connect)
        btns.addWidget(self.b_disconnect)
        btns.addWidget(self.b_setup)
        btns.addWidget(self.lbl_state, 1)
        f.addRow(hscroll_buttons(btns))
        v.addWidget(box)

        # 機械の今
        now = QtWidgets.QGroupBox("機械のいまの状態")
        nv = QtWidgets.QVBoxLayout(now)
        self.lbl_machine = QtWidgets.QLabel("（つなぐと出ます）")
        self.lbl_unit = QtWidgets.QLabel("")
        self.lbl_status = QtWidgets.QLabel("")
        for w in (self.lbl_machine, self.lbl_unit, self.lbl_status):
            w.setWordWrap(True)
            nv.addWidget(w)
        self.tbl_alarm = QtWidgets.QTableWidget(0, 3)
        self.tbl_alarm.setHorizontalHeaderLabels(["アラーム", "種類・番号・軸", "文言"])
        self.tbl_alarm.verticalHeader().setVisible(False)
        self.tbl_alarm.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tbl_alarm.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.tbl_alarm.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.tbl_alarm.horizontalHeader().setStretchLastSection(True)
        self.tbl_alarm.setMinimumHeight(80)
        nv.addWidget(self.tbl_alarm)
        ar = QtWidgets.QHBoxLayout()
        self.b_alarm_help = QtWidgets.QPushButton("対処を見る")
        self.b_alarm_help.setToolTip("選んだアラームの意味と対処の目安を調べます")
        self.b_alarm_help.clicked.connect(self.show_alarm_help)
        ar.addWidget(self.b_alarm_help)
        ar.addStretch(1)
        nv.addLayout(ar)
        self.lbl_writable = QtWidgets.QLabel("")
        self.lbl_writable.setWordWrap(True)
        self.lbl_writable.setToolTip("この画面は読むだけです。判定だけ出しています。パラメータを書くのは、パラメータ作成画面の『機械へ直接書く…』からです")
        nv.addWidget(self.lbl_writable)
        v.addWidget(now)

        # ② 控えを取る
        bk = QtWidgets.QGroupBox("② 控え（バックアップ）を取る")
        bf = QtWidgets.QFormLayout(bk)
        self.e_backup = QtWidgets.QLineEdit(str(settings.get("focas_backup_dir", "機械バックアップ")))
        self.e_backup.setPlaceholderText("控えを置くフォルダ（BASIC・製品データのフォルダの中には置けません）")
        brow = QtWidgets.QHBoxLayout()
        brow.setContentsMargins(0, 0, 0, 0)
        brow.addWidget(self.e_backup, 1)
        b_br = QtWidgets.QPushButton("参照…")
        b_br.clicked.connect(self._browse_backup)
        brow.addWidget(b_br)
        bf.addRow("控えの置き場所", brow)
        self.cmb_unit = QtWidgets.QComboBox()
        self.cmb_unit.addItem("（号機を決めない）", "")
        self.cmb_unit.setToolTip(
            "号機番号は機械から読めません。号機マスタの候補から、人が選びます（アプリが勝手には決めません）")
        bf.addRow("号機（フォルダ名に付きます）", self.cmb_unit)
        self.cmb_unit.activated.connect(self._unit_chosen)
        bb = QtWidgets.QHBoxLayout()
        self.b_backup = QtWidgets.QPushButton("控えを取る")
        self.b_backup.setObjectName("primary")
        self.b_backup.clicked.connect(self.take_backup)
        self.b_cancel = QtWidgets.QPushButton("中止")
        self.b_cancel.clicked.connect(self._cancel_job)
        self.b_open = QtWidgets.QPushButton("フォルダを開く")
        self.b_open.clicked.connect(self.open_backup_folder)
        bb.addWidget(self.b_backup)
        bb.addWidget(self.b_cancel)
        bb.addWidget(self.b_open)
        bf.addRow(hscroll_buttons(bb))
        self.bar = QtWidgets.QProgressBar()
        self.bar.setRange(0, 1)
        self.bar.setValue(0)
        bf.addRow(self.bar)
        self.lbl_last = QtWidgets.QLabel("前回の控え: なし")
        self.lbl_last.setWordWrap(True)
        self.lbl_check = QtWidgets.QLabel("")
        self.lbl_check.setWordWrap(True)
        bf.addRow(self.lbl_last)
        bf.addRow(self.lbl_check)
        v.addWidget(bk)

        # ③ すること
        st = QtWidgets.QGroupBox("③ 控えを見る")
        sh = QtWidgets.QHBoxLayout()
        self.b_view = QtWidgets.QPushButton("パラメータを見る")
        self.b_view.setToolTip("取った控えのパラメータを、『パラメータを見る／比較』の画面で開きます")
        self.b_view.clicked.connect(self.view_params)
        self.b_progs = QtWidgets.QPushButton("プログラム一覧…")
        self.b_progs.setEnabled(False)
        self.b_progs.setToolTip("この機能はまだありません（プログラムは控えの中に入っています）")
        self.b_write = QtWidgets.QPushButton("パラメータを書く…")
        self.b_write.setEnabled(False)
        self.b_write.setToolTip("この画面は読むだけです。パラメータを書くのは、パラメータ作成画面の『機械へ直接書く…』からです")
        for b in (self.b_view, self.b_progs, self.b_write):
            sh.addWidget(b)
        st_l = QtWidgets.QVBoxLayout(st)
        st_l.addWidget(hscroll_buttons(sh))
        v.addWidget(st)

        # 診断
        dg = QtWidgets.QGroupBox("自己診断（読むだけ）")
        dl = QtWidgets.QVBoxLayout(dg)
        dr = QtWidgets.QHBoxLayout()
        self.b_diag = QtWidgets.QPushButton("自己診断")
        self.b_diag.setToolTip(
            "機種・状態・アラーム・型情報を読み、パラメータを1つずつ読んで控えと見比べます。\n"
            "結果は機械の読み方（符号・小数・軸の欄）を確かめるのに使います")
        self.b_diag.clicked.connect(self.run_self_check)
        self.chk_full = QtWidgets.QCheckBox("全部の番号を読んで比べる（時間がかかります）")
        self.b_copy = QtWidgets.QPushButton("結果をコピー")
        self.b_copy.clicked.connect(self._copy_report)
        self.b_why = QtWidgets.QPushButton("いまどこで止まっている？")
        self.b_why.clicked.connect(self.show_diagnosis)
        for w in (self.b_diag, self.chk_full, self.b_copy, self.b_why):
            dr.addWidget(w)
        dl.addWidget(hscroll_buttons(dr))
        self.diag = QtWidgets.QPlainTextEdit()
        self.diag.setReadOnly(True)
        self.diag.setMinimumHeight(110)
        self.diag.setPlaceholderText("自己診断の結果がここに出ます")
        dl.addWidget(self.diag)
        v.addWidget(dg)

        # やり取りの記録（折りたたみ）
        lg = QtWidgets.QGroupBox("やり取りの記録（命令の名前と結果の番号だけ）")
        lg.setCheckable(True)
        lg.setChecked(False)
        ll = QtWidgets.QVBoxLayout(lg)
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(400)
        self.log.setMinimumHeight(90)
        self.log.setVisible(False)
        lg.toggled.connect(self.log.setVisible)
        ll.addWidget(self.log)
        v.addWidget(lg)
        self.log_line.connect(self.log.appendPlainText)

        bbx = QtWidgets.QDialogButtonBox()
        bbx.addButton("閉じる", QtWidgets.QDialogButtonBox.RejectRole)
        bbx.rejected.connect(self.reject)
        v.addWidget(bbx)
        wrap_long_labels(self)
        wrap_scrollable(self, keep_bottom=1)

        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self._poll)
        self._load_controllers()
        self._refresh_last_backup()
        self._refresh_enabled()
        if self._auto and self.settings.get("focas_auto_connect", True) and self._ready_to_connect():
            QtCore.QTimer.singleShot(0, self.connect_machine)

    # --- 下請け ----------------------------------------------------------------

    def _ready_to_connect(self):
        """32bit Python とヘルパーが見つかるか（見つからなければ自動ではつながない。はじめての設定へ）。"""
        return bool(focas_client.resolve_python32(str(self.settings.get("focas_python32") or ""))
                    and focas_client.resolve_helper(str(self.settings.get("focas_helper_path") or "")))

    def _unit_chosen(self, _i):
        """人が号機を選んだ。つながっていれば CNC ID と組で台帳に残す。"""
        if self._auto and self._connected:
            _focas_registry_set_unit(self.settings, self._ident, self.cmb_unit.currentData() or "",
                                     self.e_host.text().strip())

    def _warn(self, title, text):
        QtWidgets.QMessageBox.warning(self, title, text)

    def _info(self, title, text):
        QtWidgets.QMessageBox.information(self, title, text)

    def _load_controllers(self):
        mpath = self.settings.get("controller_master_csv", "")
        if mpath and not Path(mpath).is_absolute():
            mpath = str(app_dir() / mpath)
        try:
            self._controllers = controllers.load_controllers(mpath) if mpath else []
        except Exception:
            self._controllers = []

    def _root(self):
        return focas_backup.resolve_root({"focas_backup_dir": self.e_backup.text().strip()})

    def _browse_backup(self):
        p = QtWidgets.QFileDialog.getExistingDirectory(
            self, "控えを置くフォルダ", str(self._root()))
        if p:
            self.e_backup.setText(p)
            self._persist()
            self._refresh_last_backup()

    def _persist(self):
        """設定を保存する。控えの置き場所が BASIC・製品データのフォルダと重なるなら断る（1回目の確認）。"""
        root = self.e_backup.text().strip()
        ok = True
        try:
            focas_backup.check_destination(self._root(), self.settings)
            self.settings["focas_backup_dir"] = root
        except focas_backup.BackupError as e:
            ok = False
            self._warn("控えの置き場所", str(e))
            self.e_backup.setText(str(self.settings.get("focas_backup_dir", "機械バックアップ")))
        self.settings["focas_host"] = self.e_host.text().strip()
        self.settings["focas_port"] = self.sp_port.value()
        try:
            save_settings(self.settings)
        except Exception:
            pass
        return ok

    def _log(self, text):
        self.log_line.emit(text)

    def _ensure_client(self):
        if self.client is None:
            self.client = focas_client.make_client(
                self.settings, log_path=str(app_dir() / "focas_helper.log"))
            self.client.on_log = self._log
        return self.client

    # --- 別スレッドで命令する --------------------------------------------------

    def _run(self, fn, on_ok, on_err=None, quiet=False):
        """fn(progress) を別スレッドで実行する。同時に1つだけ。"""
        if self._closed:                # 閉じた後は何も始めない
            return False
        if self._busy:
            if self._busy_quiet:        # 状態の読み直しの最中なら、少し待ってやり直す
                QtCore.QTimer.singleShot(
                    150, lambda: None if self._closed else self._run(fn, on_ok, on_err, quiet))
            return False
        self._busy, self._busy_quiet = True, quiet
        self._on_ok, self._on_err = on_ok, on_err
        if not quiet and self._state_err and self._connected:
            self._set_state(self._connected_text())      # 次の操作を始めたら、前の操作の失敗の文は消す
        job = _FocasJob(fn, self)
        job.finished_ok.connect(self._job_ok)
        job.failed.connect(self._job_failed)
        job.progress.connect(self._job_progress)
        self._job = job
        if not quiet:
            self._refresh_enabled()
        job.start()
        return True

    def _job_done(self):
        job, self._job = self._job, None
        if job is not None:
            job.wait(5000)
            job.deleteLater()
        quiet = self._busy_quiet
        self._busy = False
        self._busy_quiet = False
        if not quiet:
            self._refresh_enabled()

    @QtCore.Slot(object)
    def _job_ok(self, result):
        cb = self._on_ok
        quiet = self._busy_quiet
        self._job_done()
        if cb:
            cb(result)
        # 読み直し（2秒ごと）の一時失敗で赤くなった文は、次の読み直しで接続が戻ったときだけ消す。
        # 利用者が押した操作の失敗の文は、次の操作まで残す（別の操作や読み直しでは消さない）
        if quiet and self._state_err and self._state_err_poll and self._connected:
            self._set_state(self._connected_text())

    def _connected_text(self):
        return f"つながっています（{self.e_host.text().strip()}:{self.sp_port.value()}）"

    def _set_state(self, text, style="", err=False, poll=False):
        self.lbl_state.setText(text)
        self.lbl_state.setStyleSheet(style)
        self._state_err = err
        self._state_err_poll = err and poll

    @QtCore.Slot(object)
    def _job_failed(self, err):
        cb = self._on_err
        quiet = self._busy_quiet
        self._job_done()
        self._handle_error(err, poll=quiet)
        if cb:
            cb(err)

    @QtCore.Slot(int, int, str)
    def _job_progress(self, done, total, note):
        self.bar.setRange(0, max(1, total))
        self.bar.setValue(min(done, max(1, total)))
        self.bar.setFormat(f"{note}  %v / %m")

    def _handle_error(self, err, poll=False):
        if isinstance(err, focas_client.FocasError):
            self._last_error = str(err)
            self._set_state(str(err), "color:#b91c1c; font-weight:bold;", err=True, poll=poll)
            if err.kind in ("lost", "timeout", "connect", "no_python", "no_helper", "not_32bit",
                            "no_dll", "helper_old", "protocol", "not_connected", "aborted"):
                self._set_connected(False)
        elif isinstance(err, focas_backup.BackupError):
            self._last_error = str(err)
            self._warn("控えの置き場所", str(err))
        else:
            self._last_error = f"{type(err).__name__}: {err}"
            self._set_state("想定外のエラー: " + self._last_error,
                            "color:#b91c1c; font-weight:bold;", err=True, poll=poll)

    def _refresh_enabled(self):
        idle = not self._busy
        c = self._connected
        self.b_connect.setEnabled(idle and not c)
        self.b_disconnect.setEnabled(idle and c)
        self.b_setup.setEnabled(idle and not c)
        self.e_host.setEnabled(not c)
        self.sp_port.setEnabled(not c)
        self.b_backup.setEnabled(idle and c)
        self.b_cancel.setEnabled(self._busy and not self._busy_quiet)
        self.b_diag.setEnabled(idle and c)
        self.chk_full.setEnabled(idle and c)
        self.b_view.setEnabled(idle and self._best_backup() is not None)
        self.b_open.setEnabled(self._best_backup() is not None)
        self.b_alarm_help.setEnabled(c)

    def _set_connected(self, ok):
        self._connected = ok
        if ok:
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()
            self._ident = None
            self._status = None
            self._alarms = []
            self.lbl_machine.setText("（つなぐと出ます）")
            self.lbl_unit.setText("")
            self.lbl_status.setText("")
            self.tbl_alarm.setRowCount(0)
            self.lbl_writable.setText("")
            self.lbl_writable.setStyleSheet("")
        self._refresh_enabled()

    # --- ① つなぐ・切る ----------------------------------------------------------

    def connect_machine(self):
        host = self.e_host.text().strip()
        if not host:
            self._warn("つなぐ", "機械の IP アドレスを入れてください")
            return
        self._persist()
        client = self._ensure_client()
        port, timeout = self.sp_port.value(), focas_client.connect_timeout(self.settings)
        families = dict(self.settings.get("focas_families") or {})
        self._set_state("つないでいます…")
        settings, auto = self.settings, self._auto

        def work(progress):
            h = _focas_pick_host(settings, host, port, progress, auto=auto)
            client.call("connect", {"host": h, "port": port, "timeout": timeout,
                                    "families": families})
            ident = client.call("identify")
            unit = _focas_registry_unit(settings, ident, h) if auto else ""
            return (ident, client.call("status"), client.call("alarms"), h, unit)

        self._run(work, self._connected_ok)

    def _connected_ok(self, res):
        ident, status, alarms = res[:3]
        if len(res) > 3 and res[3] and res[3] != self.e_host.text().strip():
            self.e_host.setText(res[3])            # 探して見つかった IP（次回もここから試す）
            self._persist()
        self._reg_unit = res[4] if len(res) > 4 else ""
        self._ident = ident
        self._set_connected(True)
        self._set_state(f"つながりました（{self.e_host.text().strip()}:{self.sp_port.value()}）",
                        "color:#166534; font-weight:bold;")
        axes = " ".join(ident.get("axis_names") or []) or "読めず"
        self.lbl_machine.setText(
            f"機種 {ident['cnc_type']}i {ident['mt_type']}　系列 {ident['series']}　版 {ident['version']}"
            f"　軸 {ident.get('axes')}（{axes}）<br>CNC ID {ident.get('cnc_id')}"
            + ("" if ident.get("supported") else
               "<br><b>この機種はまだ対応していません（状態の確認だけできます）</b>"))
        self.lbl_machine.setTextFormat(QtCore.Qt.RichText)
        cands = focas_backup.unit_candidates(ident, self._controllers)
        self.cmb_unit.clear()
        self.cmb_unit.addItem("（号機を決めない）", "")
        for u in cands:
            self.cmb_unit.addItem(f"号機{u}", u)
        self.lbl_unit.setText(
            ("号機マスタでは " + "・".join(f"号機{u}" for u in cands) + " とみられます"
             "（号機番号は機械から読めないので、合っているか確かめて、②で選んでください）")
            if cands else "号機マスタに当てはまる号機が見つかりません")
        if self._reg_unit:
            _select_unit(self.cmb_unit, self._reg_unit)
            self.lbl_unit.setText(
                f"<b>号機{self._reg_unit}</b>（この機械の CNC ID が台帳にありました。前に人が選んだ号機です。"
                "違っていたら②で選び直してください）")
        self._session_backup = None
        self._refresh_last_backup()
        self._show_state(status, alarms)

    def disconnect_machine(self):
        client = self.client

        def work(progress):
            if client is not None:
                client.call("disconnect")
            return None

        def done(_):
            self._set_connected(False)
            self._set_state("切りました")
        self._run(work, done)

    def _show_state(self, status, alarms):
        self._status = status
        self._alarms = alarms.get("alarms", []) if isinstance(alarms, dict) else list(alarms)
        v, t = status["values"], status.get("text") or {}
        if status.get("interpreted", True) and t:
            self.lbl_status.setText(
                f"モード {t['aut']}（機械の返事の数 {v['aut']}）／運転 {t['run']}（{v['run']}）／"
                f"動作 {t['motion']}（{v['motion']}）／非常停止 {t['emergency']}（{v['emergency']}）／"
                f"アラーム信号 {t['alarm']}（{v['alarm']}）")
        else:
            # 読み方の表は 31i で確かめたもの。この機種では生の数値だけ出す
            self.lbl_status.setText(
                "生の数値（この機種は読み方が未確認です）: "
                + "　".join(f"{k}={val}" for k, val in v.items()))
        self.tbl_alarm.setRowCount(len(self._alarms))
        for i, a in enumerate(self._alarms):
            for j, txt in enumerate((a["code"], f"{a['type']}・{a['no']}・{a['axis']}", a["text"])):
                self.tbl_alarm.setItem(i, j, QtWidgets.QTableWidgetItem(str(txt)))
        self.tbl_alarm.resizeColumnsToContents()
        self.tbl_alarm.horizontalHeader().setStretchLastSection(True)
        self._show_writable()

    def _show_writable(self):
        """「書ける？」の帯。書込の機能はまだ無い。判定だけ出す。"""
        if self._status is None:
            return
        if not self._status.get("interpreted", True) or not (self._ident or {}).get("supported", True):
            # 31i 以外では状態の数値の意味が未確認なので、「書ける」「書けない」の判定は出さない
            self.lbl_writable.setText("書ける？ ― この機種は状態の読み方が未確認なので、判定しません")
            self.lbl_writable.setStyleSheet("")
            return
        info = self._session_backup[1] if self._session_backup else None
        w = focas_ops.writable_state(
            self._status, self._alarms,
            allowed_alarms=tuple(self.settings.get("focas_allowed_alarms") or ("SW0100",)),
            backup_info=info, cnc_id=(self._ident or {}).get("cnc_id"))
        if w["ok"]:
            self.lbl_writable.setText("書ける？ ― いま書けます（この画面は読むだけです。書くのはパラメータ作成画面の『機械へ直接書く…』から）")
            self.lbl_writable.setStyleSheet(
                "background:#dcfce7; color:#166534; padding:6px; font-weight:bold;"
                "border:1px solid #86efac; border-radius:4px;")
        else:
            self.lbl_writable.setText("書ける？ ― 書けません: " + " ／ ".join(w["reasons"]))
            self.lbl_writable.setStyleSheet(
                "background:#fef2f2; color:#b91c1c; padding:6px;"
                "border:1px solid #fecaca; border-radius:4px;")

    def _poll(self):
        """状態を2秒ごとに読み直す（重い処理の間は読まない）。"""
        client = self.client
        if self._busy or not self._connected or client is None:
            return

        def work(progress):
            return (client.call("status"), client.call("alarms"))

        self._run(work, lambda r: self._show_state(*r), quiet=True)

    # --- ② 控え ---------------------------------------------------------------------

    def _best_backup(self):
        return self._session_backup or self._last_backup

    def _refresh_last_backup(self):
        cid = (self._ident or {}).get("cnc_id")
        found = focas_backup.latest_backup(self._root(), cid) if cid else None
        self._last_backup = found
        if found:
            folder, info = found
            self.lbl_last.setText(
                f"前回の控え: {info.get('taken_at')}（{'完全' if info.get('complete') else '不完全'}）"
                f"　{folder}")
        else:
            self.lbl_last.setText("前回の控え: なし" if cid else "前回の控え: （つなぐと探します）")
        self._refresh_enabled()

    def take_backup(self):
        if not self._connected or self.client is None:
            return
        if not self._persist():             # 置き場所が不適切なら、前の場所へ黙って取らずに止める
            return
        try:
            focas_backup.check_destination(self._root(), self.settings)        # 2回目の確認
        except focas_backup.BackupError as e:
            self._warn("控えの置き場所", str(e))
            return
        client, root = self.client, self._root()
        unit = self.cmb_unit.currentData() or ""
        host, port = self.e_host.text().strip(), self.sp_port.value()
        ctls = self._controllers
        self._cancel = False
        self.lbl_check.setText("控えを取っています…（機械は読むだけです）")
        self.lbl_check.setStyleSheet("")

        def work(progress):
            return focas_backup.take_backup(
                client, root, self.settings, purpose="手動", unit=unit, host=host, port=port,
                controllers=ctls, cancel=lambda: self._cancel, progress=progress)

        self._run(work, self._backup_ok, self._backup_failed)

    def _backup_ok(self, res):
        self._session_backup = (res.folder, res.info)
        self.bar.setRange(0, 1)
        self.bar.setValue(1)
        self.bar.setFormat("終わりました")
        warn = list(getattr(res, "warnings", []) or [])
        if res.complete:
            self.lbl_check.setText(f"点検 OK ― 控えは完全です。{res.folder}"
                                   + ("<br>注意（控えは不完全とはしていません）:<br>・" + "<br>・".join(warn[:4])
                                      if warn else ""))
            self.lbl_check.setTextFormat(QtCore.Qt.RichText)
            self.lbl_check.setStyleSheet("color:#166534; font-weight:bold;"
                                         if not warn else "color:#92400e; font-weight:bold;")
        else:
            self.lbl_check.setText("控えの点検で問題が見つかりました（控えは不完全です）:<br>・"
                                   + "<br>・".join(res.problems[:8])
                                   + ("<br>注意:<br>・" + "<br>・".join(warn[:4]) if warn else ""))
            self.lbl_check.setTextFormat(QtCore.Qt.RichText)
            self.lbl_check.setStyleSheet("color:#b91c1c;")
        self._refresh_last_backup()
        self._show_writable()

    def _backup_failed(self, err):
        self.bar.setFormat("止まりました")
        self.lbl_check.setText(f"控えは途中で止まりました: {err}")
        self.lbl_check.setStyleSheet("color:#b91c1c;")
        self._refresh_last_backup()

    def _cancel_job(self):
        self._cancel = True

    def open_backup_folder(self):
        b = self._best_backup()
        folder = b[0] if b else self._root()
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(folder)))

    # --- ③ ----------------------------------------------------------------------------

    def view_params(self):
        b = self._best_backup()
        if not b:
            return
        p = Path(b[0]) / "パラメータ.DAT"
        if not p.is_file():
            self._warn("パラメータを見る", "この控えにパラメータがありません")
            return
        ParamViewerDialog(self, self.settings, file_a=str(p)).exec()

    def show_alarm_help(self):
        # いま機械につないでいる: 読み済みのアラームを渡す（ここで2本目の接続を作らない）
        dlg = AlarmHelpDialog(self, self.settings,
                              machine_alarms=list(self._alarms) if self._connected else None)
        row = self.tbl_alarm.currentRow()
        if 0 <= row < len(self._alarms):
            dlg.e_query.setText(self._alarms[row]["code"])
        dlg.exec()

    # --- 診断 --------------------------------------------------------------------------

    def run_self_check(self):
        if not self._connected or self.client is None:
            return
        client = self.client
        b = self._best_backup()
        folder = b[0] if b and (Path(b[0]) / "パラメータ.DAT").is_file() else None
        full = self.chk_full.isChecked()
        self.diag.setPlainText("自己診断をしています…（読むだけです）")

        def work(progress):
            return focas_ops.self_check(client, folder, full=full, progress=progress)

        self._run(work, self._diag_ok, lambda e: self.diag.setPlainText(f"止まりました: {e}"))

    def _diag_ok(self, lines):
        self._report = focas_ops.format_report(lines)
        self.diag.setPlainText(self._report)
        self.bar.setRange(0, 1)
        self.bar.setValue(1)
        self.bar.setFormat("終わりました")

    def _copy_report(self):
        QtWidgets.QApplication.clipboard().setText(self._report or self.diag.toPlainText())

    def show_diagnosis(self):
        head, todo = focas_ops.diagnose(self.client, self.settings, self._last_error)
        msg = head + ("\n\n次に見るところ:\n・" + "\n・".join(todo) if todo else "")
        self._info("いまどこで止まっている？", msg)

    def first_setup(self):
        """32bit Python と Fwlib32.dll のフォルダを選ぶ（ダイアログを足さずに順に聞く）。"""
        cur = focas_client.resolve_python32(str(self.settings.get("focas_python32") or ""))
        self._info("はじめての設定",
                   "FOCAS には 32bit 版の Python と、FANUC のライブラリ（Fwlib32.dll、"
                   "SERVO GUIDE に付属）が要ります。\n\n"
                   f"いま見つかっている Python: {cur or 'なし'}\n\nこのあと順に場所を聞きます"
                   "（キャンセルすると今のままです）。")
        p, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "32bit 版の python.exe を選ぶ", cur or "", "python.exe (python*.exe);;すべて (*.*)")
        if p:
            self.settings["focas_python32"] = p
        d = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Fwlib32.dll のあるフォルダを選ぶ（空のままなら自動で探します）",
            str(self.settings.get("focas_dll_dir") or r"C:\Program Files (x86)\FANUC SERVO GUIDE"))
        if d:
            self.settings["focas_dll_dir"] = d
        try:
            save_settings(self.settings)
        except Exception:
            pass
        if self.client is not None and not self._connected:
            self.client.close()
            self.client = None

    # --- 閉じる ------------------------------------------------------------------------

    def _shutdown(self):
        """閉じたら必ず切る（握ったままにしない）。命令の最中なら、ヘルパーを止めて待つ。"""
        self._closed = True
        self._timer.stop()
        self._cancel = True
        client = self.client
        if self._job is not None and client is not None:
            client.abort()
            self._job.wait(8000)
        if client is not None:
            client.close()
        self.client = None
        self._connected = False

    def closeEvent(self, event):
        self._shutdown()
        super().closeEvent(event)

    def reject(self):
        self._shutdown()
        super().reject()


class FocasWriteDialog(QtWidgets.QDialog):
    """機械へ直接書く（FOCAS）。確認 → 書込 → 結果 を1つの窓で行う。

    パラメータ作成画面の「機械へ直接書く…」から開く。作成画面はいつもどおり
    param_build.prepare で中身を決める（plan_fn）。この窓は**土台だけを「いまの機械の控え」に替える**。

    流れ（上から順に）: ① 機械につなぐ → ② 控えを取る（必ず・毎回「全部」）→ 確認（番号・今の値・書く値・型）
    → ［この N 件を機械に書く］（確認はこのボタン1回。件数と機械の名前を出す）→ 結果。
    書く前に毎回、書ける状態か（リセット・非常停止なし・アラームは SW0100 だけ・控えが完全・同じ機械）を見る。
    確認済みでない型（実機で書いたことがない型）は書けない。『同じ値を書く確認』を通すと、その型を足せる。
    ダイアログを作っただけではヘルパー（機械と話す小さなプログラム）を起動しない。起動は「つなぐ」を押したとき。
    PW0000（電源の入れ直し）は見つけて案内するだけ。電源を待って自動で確かめる機能は、まだ無い。
    """

    item_done = QtCore.Signal(int, object)
    write_finished = QtCore.Signal(bool)     # 書込が終わった。True=全部書けて読み戻しも合った（かんたん作成の段④への案内用）
    COLS = ["番号", "軸", "区分", "今の機械の値（控え）", "書く値", "型", "確認済み", "結果", "何を決める値か", "前に合格した時の値"]

    def __init__(self, parent, settings, plan_fn, *, subtitle="", seiban="", client_factory=None,
                 basic_text=None, product_axes=(), auto=False, keep_motor=False, motor_id="",
                 expect_unit="", auto_backup=False, semi_note="", rule_ctx=None, undo_only=False):
        super().__init__(parent)
        self.settings = settings
        # 元に戻すだけの窓（測り終えたあと、書く前の値に戻す。2026-12-12 利用者）。書く内容は作らない
        self._undo_only = bool(undo_only)
        self._rule_ctx = dict(rule_ctx or {})     # 規則の結果記録に残す（モーター型式・使った規則）
        # auto: 入れた IP に居なければ LAN の中を探す・台帳（CNC ID→号機）を使う（FocasDialog と同じ）。
        # 書く窓なので、開いただけでは つながない（「つなぐ」は人が押す）
        self._auto = bool(auto)
        self._reg_unit = ""
        self.plan_fn = plan_fn
        self._basic_text = basic_text            # BASIC の中身（前の製品の値が残っていないかの注意用）
        self._product_axes = tuple(product_axes or ())
        self._leftover = []
        self._closing = False                    # 書込・元に戻す の最中に閉じると言われた（1件終わったら止める）
        self._vfy_undo = None                    # 同じ値を書く確認で値が変わった1件（元に戻す用）
        self._undo_partial = False               # 元に戻すが途中で止まった（続きがある）
        self.seiban = seiban
        self._client_factory = client_factory
        self.client = None
        self._job = None
        self._busy = False
        self._busy_quiet = False
        self._mode = ""                  # write / undo / verify / backup / resolve / ""
        self._on_ok = None
        self._on_err = None
        self._cancel = False
        self._closed = False
        self._connected = False
        self._ident = None
        self._status = None
        self._alarms = []
        self._controllers = []
        self._backup = None              # この回に取った控え (フォルダ, 情報)
        self._raw = None
        self._plan = None
        self._types = {}
        self._wplan = None
        self._zero_all = False
        self._keep_motor = bool(keep_motor)
        self._motor_id = str(motor_id or "").strip()
        self._unit_note = ""
        self._expect_unit = str(expect_unit or "").strip()   # かんたん作成で選んだ号機（つないだ機械と照らし合わせる）
        self._auto_backup = bool(auto_backup)               # つないだら、控えを自動で取る（読むだけ）
        self._stage1 = None              # DGPR の1段目（2020 と DGPR だけ書く）のとき、その説明。通常は None
        self._stage1_done = False        # 1段目を書き終えた（電源の入れ直し待ち）
        self._continue_pending = False   # 「つなぎ直して続ける」を押した（つないだら控えを取る）
        self._axis_by_motor = None                         # 機械の 2020 から決めた軸（番号）
        self._result = None              # 直近の書込の WriteResult
        self._undone = False
        self._rewrite_blocked = False    # この控えでは、もう書いた（もう一度書くなら控えを取り直す）
        self._state_err = False
        self._state_err_poll = False
        self.setWindowTitle("機械へ直接書く（FOCAS）")
        fit_to_screen(self, 900, 760)
        v = QtWidgets.QVBoxLayout(self)

        lead = QtWidgets.QLabel(
            "<b>FOCAS</b>（フォーカス）は、PC から機械（制御装置）をネットワークで直接読み書きする FANUC の仕組みです。"
            "この画面は、作成した内容のうち<b>機械の今の値と違う項目だけ</b>を、1件ずつ機械へ書きます。<br>"
            "<b>上から ① → ② → ③ の順に進めてください。</b>書く前に必ず控え（バックアップ）を取り、"
            "書いたあと1件ずつ読み戻して確かめます。"
            + (f"<br>{subtitle}" if subtitle else ""))
        lead.setWordWrap(True)
        lead.setTextFormat(QtCore.Qt.RichText)
        if self._undo_only:                       # 元に戻すだけの窓
            lead.setText("<b>機械を元に戻します。</b>このPCから前に書いたパラメータを、書く前の値（そのとき取った控え）に戻します。<br>"
                         "<b>① つなぐ → ② 控えを取る（自動）→ 下の［前回書いた分を元の値に戻す］</b>。戻す前に、番号ごとに"
                         "『書いた値 → 元の値』の一覧を見せます。書くあいだは非常停止を押しておきます。")
        v.addWidget(lead)
        self.lbl_lead = lead                      # かんたん作成の中に入れるときは、何を書くかの1行だけにする
        self._subtitle = subtitle
        self.lbl_semi_band = QtWidgets.QLabel("")          # セミクロに変換した製品を書くときの帯（確認ボタンは増やさない）
        self.lbl_semi_band.setWordWrap(True)
        self.lbl_semi_band.setTextFormat(QtCore.Qt.PlainText)
        self.lbl_semi_band.setStyleSheet(
            "background:#fff7ed; color:#9a3412; border:1px solid #fdba74; padding:6px; font-weight:bold;")
        self.lbl_semi_band.setVisible(bool(semi_note))
        if semi_note:
            self.lbl_semi_band.setText(str(semi_note))
        v.addWidget(self.lbl_semi_band)
        # サーボソフトの版数（末尾 -D など、必要な版数がある製品のとき）。機械から読めるまでは人が入れる
        self.servo_box = QtWidgets.QWidget()
        sbl = QtWidgets.QVBoxLayout(self.servo_box)
        sbl.setContentsMargins(0, 0, 0, 0)
        lbl_sv = QtWidgets.QLabel(
            "このモーターは、サーボソフトの版数が足りないと動きません。機械の SYSTEM 画面（ソフトウェア構成のページ）の"
            "「SERVO」の行（例 90J0 28.0）を、下に入れてください。入れた版数が足りなければ、書き込みを止めます。")
        lbl_sv.setWordWrap(True)
        self.e_servo_manual = QtWidgets.QLineEdit()
        self.e_servo_manual.setPlaceholderText("例 90J0 28.0（入れないときは、版数の点検はしません）")
        self.e_servo_manual.textChanged.connect(lambda *_: self._refresh_enabled())
        sbl.addWidget(lbl_sv)
        sbl.addWidget(self.e_servo_manual)
        self.servo_box.setVisible(False)
        v.addWidget(self.servo_box)

        self.lbl_target = QtWidgets.QLabel("書き込む相手: まだ機械につながっていません")
        self.lbl_target.setWordWrap(True)
        self.lbl_target.setStyleSheet(
            "background:#fffbeb; color:#92400e; padding:8px; font-weight:bold;"
            "border:2px solid #f59e0b; border-radius:4px;")
        f = self.lbl_target.font()
        if f.pointSizeF() > 0:
            f.setPointSizeF(f.pointSizeF() * 1.25)
            self.lbl_target.setFont(f)
        self.lbl_target.setMinimumHeight(self.lbl_target.fontMetrics().lineSpacing() * 3 + 24)     # 長い機種名・CNC ID の文で、高さが足りず切れた
        v.addWidget(self.lbl_target)

        # ① つなぐ
        box = QtWidgets.QGroupBox("① 機械につなぐ")
        bf = QtWidgets.QFormLayout(box)
        self.e_host = QtWidgets.QLineEdit(str(settings.get("focas_host", "192.168.1.1")))
        self.e_host.setPlaceholderText("機械の IP アドレス（例 192.168.1.1）")
        self.sp_port = QtWidgets.QSpinBox()
        self.sp_port.setRange(1, 65535)
        self.sp_port.setValue(int(settings.get("focas_port", 8193)))
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.e_host, 1)
        row.addWidget(QtWidgets.QLabel("ポート番号"))
        row.addWidget(self.sp_port)
        bf.addRow("機械の IP アドレス", row)
        self.cmb_unit = QtWidgets.QComboBox()
        self.cmb_unit.addItem("（号機を決めない）", "")
        self.cmb_unit.setToolTip("号機番号は機械から読めません。号機マスタの候補から、人が選びます（アプリが勝手には決めません）")
        self.cmb_unit.currentIndexChanged.connect(lambda _i: self._show_target())
        self.cmb_unit.activated.connect(self._unit_chosen)
        bf.addRow("号機（記録に残ります）", self.cmb_unit)
        brow = QtWidgets.QHBoxLayout()
        self.b_connect = QtWidgets.QPushButton("つなぐ")
        self.b_connect.setObjectName("primary")
        self.b_connect.clicked.connect(self.connect_machine)
        self.b_disconnect = QtWidgets.QPushButton("切る")
        self.b_disconnect.clicked.connect(self.disconnect_machine)
        self.lbl_state = QtWidgets.QLabel("つながっていません")
        self.lbl_state.setWordWrap(True)
        brow.addWidget(self.b_connect)
        brow.addWidget(self.b_disconnect)
        brow.addWidget(self.lbl_state, 1)
        bf.addRow(hscroll_buttons(brow))
        self.lbl_estop = QtWidgets.QLabel("")
        self.lbl_estop.setWordWrap(True)
        self.lbl_estop.setStyleSheet(
            "background:#fee2e2; color:#991b1b; font-weight:bold; padding:6px; border:1px solid #b91c1c;")
        self.lbl_estop.setVisible(False)
        bf.addRow(self.lbl_estop)
        self.lbl_status = QtWidgets.QLabel("")
        self.lbl_status.setWordWrap(True)
        bf.addRow(self.lbl_status)
        v.addWidget(box)

        # ② 控え
        bk = QtWidgets.QGroupBox("② 控え（バックアップ）を取る　― 書く前に毎回、全部取ります")
        kl = QtWidgets.QVBoxLayout(bk)
        kr = QtWidgets.QHBoxLayout()
        self.b_backup = QtWidgets.QPushButton("控えを取る")
        self.b_backup.setObjectName("primary")
        self.b_backup.clicked.connect(self.take_backup)
        self.b_cancel_backup = QtWidgets.QPushButton("中止")
        self.b_cancel_backup.clicked.connect(self._cancel_job)
        kr.addWidget(self.b_backup)
        kr.addWidget(self.b_cancel_backup)
        kr.addStretch(1)
        kl.addWidget(hscroll_buttons(kr))
        # 初めての制御装置（台帳にも号機の候補にも無い）: 控えをその号機の BASIC として登録（人が押したときだけ）
        self.box_first = QtWidgets.QWidget()
        fr = QtWidgets.QHBoxLayout(self.box_first)
        fr.setContentsMargins(0, 0, 0, 0)
        self.e_first_unit = QtWidgets.QLineEdit()
        self.e_first_unit.setPlaceholderText("号機（数字）")
        self.e_first_unit.setMaximumWidth(110)
        self.b_first_unit = QtWidgets.QPushButton("初めての制御装置です — この控えを BASIC として登録する")
        self.b_first_unit.setToolTip(
            "BASIC・制御装置マスタ・台帳のどこにも無い機械です。この控え（機械が出したパラメータ）を、"
            "BASIC フォルダとは別の「機械から取ったBASIC」フォルダに F<号機>BASIC.dat として保存し、"
            "制御装置マスタに仮の行（読めない項目は空欄）を足し、台帳に残します。押したときだけ登録します")
        self.b_first_unit.clicked.connect(self._register_first_unit)
        fr.addWidget(QtWidgets.QLabel("号機"))
        fr.addWidget(self.e_first_unit)
        fr.addWidget(self.b_first_unit, 1)
        self.box_first.setVisible(False)
        kl.addWidget(self.box_first)
        self.bar = QtWidgets.QProgressBar()
        self.bar.setRange(0, 1)
        self.bar.setValue(0)
        kl.addWidget(self.bar)
        self.lbl_backup = QtWidgets.QLabel("控え: まだ取っていません（機械は読むだけです）")
        self.lbl_backup.setWordWrap(True)
        kl.addWidget(self.lbl_backup)
        v.addWidget(bk)

        # 確認
        cf = QtWidgets.QGroupBox("③ 元に戻す" if self._undo_only else "③ 確認 → 書く")
        cl = QtWidgets.QVBoxLayout(cf)
        self.lbl_summary = QtWidgets.QLabel("控えを取ると、機械と違う項目の一覧がここに出ます")
        self.lbl_summary.setWordWrap(True)
        self.lbl_summary.setTextFormat(QtCore.Qt.RichText)
        cl.addWidget(self.lbl_summary)
        self.lbl_missing = QtWidgets.QLabel("")
        self.lbl_missing.setWordWrap(True)
        self.lbl_missing.setStyleSheet("color:#b91c1c;")
        cl.addWidget(self.lbl_missing)
        self.lbl_leftover = QtWidgets.QLabel("")
        self.lbl_leftover.setWordWrap(True)
        self.lbl_leftover.setStyleSheet("background:#fffbeb; color:#92400e; padding:6px;"
                                        "border:1px solid #f59e0b; border-radius:4px;")
        self.b_leftover = QtWidgets.QPushButton("その一覧を見る")
        self.b_leftover.clicked.connect(self._show_leftover)
        lo = QtWidgets.QHBoxLayout()
        lo.addWidget(self.lbl_leftover, 1)
        lo.addWidget(self.b_leftover)
        lo.setContentsMargins(0, 0, 0, 0)
        self.leftover_box = QtWidgets.QWidget()
        self.leftover_box.setLayout(lo)
        self.leftover_box.setVisible(False)
        cl.addWidget(self.leftover_box)
        self.chk_zero_all = QtWidgets.QCheckBox(
            "個体データ（1850・1851・1852）を全軸 0 にする（既定は製品の軸だけ）")
        self.chk_zero_all.setToolTip(
            "元にするのが『いまの機械』なので、既定では製品の軸だけ 0 にします。\n"
            "製品でない軸の実測値まで 0 にしたいときだけチェックします")
        self.chk_zero_all.toggled.connect(self._zero_scope_changed)
        cl.addWidget(self.chk_zero_all)
        self.chk_keep_motor = QtWidgets.QCheckBox(
            "モーター番号（N02020）は機械の値のまま書かない（仮モーターなど、製品と違うモーターが付いているとき）")
        self.chk_keep_motor.setToolTip(
            "チェックすると、2020 は書きません（機械の今の値のまま）。\n"
            "製品のモーターに替えるときは、2020 だけでは足りず、DGPR（2000 の #1）を 0 にして電源を入れ直し、\n"
            "サーボの値を入れ直す必要があります（かんたん作成の「DGPRを0にする」）。")
        self.chk_keep_motor.setChecked(self._keep_motor)
        self.chk_keep_motor.toggled.connect(self._keep_motor_changed)
        cl.addWidget(self.chk_keep_motor)
        self.lbl_motor = QtWidgets.QLabel("")
        self.lbl_motor.setWordWrap(True)
        self.lbl_motor.setStyleSheet("color:#92400e;")
        self.lbl_motor.setVisible(False)
        cl.addWidget(self.lbl_motor)
        self.lbl_stage1 = QtWidgets.QLabel("")
        self.lbl_stage1.setWordWrap(True)
        self.lbl_stage1.setStyleSheet("background:#fffbeb; color:#92400e; padding:6px;"
                                      "border:1px solid #f59e0b; border-radius:4px;")
        self.lbl_stage1.setVisible(False)
        cl.addWidget(self.lbl_stage1)
        self.tbl = QtWidgets.QTableWidget(0, len(self.COLS))
        self.tbl.setHorizontalHeaderLabels(self.COLS)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tbl.horizontalHeader().setStretchLastSection(True)
        self.tbl.setMinimumHeight(120)
        cl.addWidget(self.tbl, 1)
        vr = QtWidgets.QHBoxLayout()
        self.cmb_verify = QtWidgets.QComboBox()
        self.cmb_verify.currentIndexChanged.connect(lambda _i: self._refresh_enabled())
        self.b_verify = QtWidgets.QPushButton("同じ値を書く確認")
        self.b_verify.setToolTip(
            "確認済みでない型を、1つ選んで『今と同じ値』を書き、読み戻して、アラームが増えないことを見ます。\n"
            "値は変わりません。ただし機械への書込なので、ボタンを押した時点で書きます")
        self.b_verify.clicked.connect(self.verify_kind)
        vr.addWidget(QtWidgets.QLabel("確認済みでない型:"))
        vr.addWidget(self.cmb_verify, 1)
        vr.addWidget(self.b_verify)
        self._vr_widget = hscroll_buttons(vr)
        cl.addWidget(self._vr_widget)
        self.lbl_why = QtWidgets.QLabel("")
        self.lbl_why.setWordWrap(True)
        cl.addWidget(self.lbl_why)
        wr = QtWidgets.QHBoxLayout()
        self.b_write = QtWidgets.QPushButton("機械に書く")
        self.b_write.setObjectName("primary")
        self.b_write.clicked.connect(self.start_write)
        self.b_stop = QtWidgets.QPushButton("中止")
        self.b_stop.setToolTip("次の1件の前で止まります（いま書いている1件は最後まで書きます）")
        self.b_stop.clicked.connect(self._cancel_job)
        wr.addWidget(self.b_write)
        wr.addWidget(self.b_stop)
        wr.addStretch(1)
        self._cl_layout = cl
        self._wr_widget = hscroll_buttons(wr)
        cl.addWidget(self._wr_widget)
        v.addWidget(cf, 1)
        self._cf_box = cf

        # 結果
        rg = QtWidgets.QGroupBox("結果")
        rl = QtWidgets.QVBoxLayout(rg)
        self.lbl_alert = QtWidgets.QLabel("")
        self.lbl_alert.setWordWrap(True)
        self.lbl_alert.setStyleSheet("background:#fef2f2; color:#b91c1c; padding:10px; font-weight:bold;"
                                     "border:2px solid #ef4444; border-radius:4px;")
        f2 = self.lbl_alert.font()
        if f2.pointSizeF() > 0:
            f2.setPointSizeF(f2.pointSizeF() * 1.3)
            self.lbl_alert.setFont(f2)
        self.lbl_alert.setVisible(False)
        rl.addWidget(self.lbl_alert)
        self.lbl_power = QtWidgets.QLabel("")
        self.lbl_power.setWordWrap(True)
        self.lbl_power.setStyleSheet("background:#fef9c3; color:#854d0e; padding:10px; font-weight:bold;"
                                     "border:2px solid #eab308; border-radius:4px;")
        self.lbl_power.setVisible(False)
        rl.addWidget(self.lbl_power)
        self.txt_result = QtWidgets.QPlainTextEdit()
        self.txt_result.setReadOnly(True)
        self.txt_result.setMinimumHeight(110)
        self.txt_result.setPlaceholderText("書いた結果・照合・増えたアラームがここに出ます")
        rl.addWidget(self.txt_result)
        rr = QtWidgets.QHBoxLayout()
        self.b_undo = QtWidgets.QPushButton("書いた分を元に戻す")
        self.b_undo.clicked.connect(self.start_undo)
        self.b_resolve = QtWidgets.QPushButton("つなぎ直して、書けたか確かめる")
        self.b_resolve.clicked.connect(self.start_resolve)
        self.b_undo_one = QtWidgets.QPushButton("確認した1件を元の値に戻す")
        self.b_undo_one.setToolTip("同じ値を書く確認で値が変わったとき、その1件だけを元の値に戻します")
        self.b_undo_one.clicked.connect(self.start_undo_one)
        self.lbl_undo_why = QtWidgets.QLabel("")
        self.lbl_undo_why.setWordWrap(True)
        self.lbl_undo_why.setStyleSheet("color:#b45309; padding:2px;")
        self.lbl_undo_why.setVisible(False)
        rl.addWidget(self.lbl_undo_why)
        self.b_continue = QtWidgets.QPushButton("つなぎ直して続ける")
        self.b_continue.setToolTip("電源を入れ直したあとに押します。つなぎ直して控えを取り直し、残りの差を一覧にします")
        self.b_continue.clicked.connect(self.continue_after_power)
        self.b_continue.setVisible(False)
        rr.addWidget(self.b_continue)
        rr.addWidget(self.b_undo)
        rr.addWidget(self.b_undo_one)
        rr.addWidget(self.b_resolve)
        rr.addStretch(1)
        rl.addWidget(hscroll_buttons(rr))
        v.addWidget(rg)

        bbx = QtWidgets.QDialogButtonBox()
        bbx.addButton("閉じる", QtWidgets.QDialogButtonBox.RejectRole)
        bbx.rejected.connect(self.reject)
        v.addWidget(bbx)
        self._bbx = bbx
        wrap_long_labels(self)
        wrap_scrollable(self, keep_bottom=1)

        self.item_done.connect(self._on_item_done)
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self._poll)
        self._load_controllers()
        self._refresh_enabled()

    # --- 下請け ----------------------------------------------------------------

    def _warn(self, title, text):
        QtWidgets.QMessageBox.warning(self, title, text)

    def _info(self, title, text):
        QtWidgets.QMessageBox.information(self, title, text)

    def _load_controllers(self):
        mpath = self.settings.get("controller_master_csv", "")
        if mpath and not Path(mpath).is_absolute():
            mpath = str(app_dir() / mpath)
        try:
            self._controllers = controllers.load_controllers(mpath) if mpath else []
        except Exception:
            self._controllers = []

    def _root(self):
        return focas_backup.resolve_root({"focas_backup_dir": self.settings.get("focas_backup_dir", "")})

    def _log_path(self):
        p = str(self.settings.get("focas_write_log_csv") or "").strip()
        if not p:
            return None
        return str(Path(p) if Path(p).is_absolute() else app_dir() / p)

    def _family(self):
        return (self._ident or {}).get("family") or ""

    def _verified(self):
        return focas_ops.verified_list(self.settings, self._family())

    def _ctx(self):
        return {"unit": self.cmb_unit.currentData() or "", "seiban": self.seiban}

    def _unit_chosen(self, _i):
        """人が号機を選んだ。つながっていれば CNC ID と組で台帳に残す。"""
        if self._auto and self._connected:
            _focas_registry_set_unit(self.settings, self._ident, self.cmb_unit.currentData() or "",
                                     self.e_host.text().strip())

    def _persist(self):
        self.settings["focas_host"] = self.e_host.text().strip()
        self.settings["focas_port"] = self.sp_port.value()
        try:
            save_settings(self.settings)
        except Exception:
            pass

    def _ensure_client(self):
        if self.client is None:
            if self._client_factory is not None:
                self.client = self._client_factory(self.settings)
            else:
                self.client = focas_client.make_client(
                    self.settings, log_path=str(app_dir() / "focas_helper.log"))
        return self.client

    def _connected_text(self):
        return f"つながっています（{self.e_host.text().strip()}:{self.sp_port.value()}）"

    def _set_state(self, text, style="", err=False, poll=False):
        self.lbl_state.setText(text)
        self.lbl_state.setStyleSheet(style)
        self._state_err = err
        self._state_err_poll = err and poll

    # --- 別スレッドで命令する --------------------------------------------------

    def _run(self, fn, on_ok, on_err=None, quiet=False, mode=""):
        """fn(progress) を別スレッドで実行する。同時に1つだけ。"""
        if self._closed:
            return False
        if self._busy:
            if self._busy_quiet:
                QtCore.QTimer.singleShot(
                    150, lambda: None if self._closed else self._run(fn, on_ok, on_err, quiet, mode))
            return False
        self._busy, self._busy_quiet, self._mode = True, quiet, ("" if quiet else mode)
        self._on_ok, self._on_err = on_ok, on_err
        if not quiet and self._state_err and self._connected:
            self._set_state(self._connected_text())
        job = _FocasJob(fn, self)
        job.finished_ok.connect(self._job_ok)
        job.failed.connect(self._job_failed)
        job.progress.connect(self._job_progress)
        self._job = job
        if not quiet:
            self._refresh_enabled()
        job.start()
        return True

    def _job_done(self):
        job, self._job = self._job, None
        if job is not None:
            job.wait(5000)
            job.deleteLater()
        quiet = self._busy_quiet
        self._busy = False
        self._busy_quiet = False
        self._mode = ""
        if not quiet:
            self._refresh_enabled()

    @QtCore.Slot(object)
    def _job_ok(self, result):
        cb = self._on_ok
        quiet = self._busy_quiet
        self._job_done()
        if cb:
            cb(result)
        if quiet and self._state_err and self._state_err_poll and self._connected:
            self._set_state(self._connected_text())

    @QtCore.Slot(object)
    def _job_failed(self, err):
        cb = self._on_err
        quiet = self._busy_quiet
        self._job_done()
        self._handle_error(err, poll=quiet)
        if cb:
            cb(err)

    @QtCore.Slot(int, int, str)
    def _job_progress(self, done, total, note):
        self.bar.setRange(0, max(1, total))
        self.bar.setValue(min(done, max(1, total)))
        self.bar.setFormat(f"{note}  %v / %m")

    def _handle_error(self, err, poll=False):
        red = "color:#b91c1c; font-weight:bold;"
        if isinstance(err, focas_client.FocasError):
            self._set_state(str(err), red, err=True, poll=poll)
            if err.kind in ("lost", "timeout", "connect", "no_python", "no_helper", "not_32bit",
                            "no_dll", "helper_old", "protocol", "not_connected", "aborted"):
                self._set_connected(False)
        elif isinstance(err, focas_ops.WriteRefused):
            pass                                       # 結果の欄に出す（各操作の on_err）
        elif isinstance(err, focas_backup.BackupError):
            self._warn("控えの置き場所", str(err))
        else:
            self._set_state(f"想定外のエラー: {type(err).__name__}: {err}", red, err=True, poll=poll)

    def _set_connected(self, ok):
        self._connected = ok
        if ok:
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()
            self._status = None
            self._alarms = []
            self.lbl_status.setText("")
            self.lbl_estop.setVisible(False)
        self._refresh_enabled()

    # --- ① つなぐ・切る ----------------------------------------------------------

    def connect_machine(self):
        host = self.e_host.text().strip()
        if not host:
            self._warn("つなぐ", "機械の IP アドレスを入れてください")
            return
        self._persist()
        client = self._ensure_client()
        port, timeout = self.sp_port.value(), focas_client.connect_timeout(self.settings)
        families = dict(self.settings.get("focas_families") or {})
        self._set_state("つないでいます…")
        settings, auto = self.settings, self._auto

        def work(progress):
            h = _focas_pick_host(settings, host, port, progress, auto=auto)
            client.call("connect", {"host": h, "port": port, "timeout": timeout,
                                    "families": families})
            ident = client.call("identify")
            unit = _focas_registry_unit(settings, ident, h) if auto else ""
            return (ident, client.call("status"), client.call("alarms"), h, unit)

        self._run(work, self._connected_ok, mode="connect")

    def _connected_ok(self, res):
        ident, status, alarms = res[:3]
        if len(res) > 3 and res[3] and res[3] != self.e_host.text().strip():
            self.e_host.setText(res[3])            # 探して見つかった IP
            self._persist()
        reg_unit = res[4] if len(res) > 4 else ""
        self._reg_unit = reg_unit
        old = (self._ident or {}).get("cnc_id")
        self._ident = ident
        self._set_connected(True)
        self._set_state(f"つながりました（{self.e_host.text().strip()}:{self.sp_port.value()}）",
                        "color:#166534; font-weight:bold;")
        cands = focas_backup.unit_candidates(ident, self._controllers)
        self.cmb_unit.blockSignals(True)
        self.cmb_unit.clear()
        self.cmb_unit.addItem("（号機を決めない）", "")
        for u in cands:
            self.cmb_unit.addItem(f"号機{u}", u)
        if reg_unit:                                     # 台帳の号機（前に人が選んだもの）を選んでおく
            _select_unit(self.cmb_unit, reg_unit)
        elif self._expect_unit and self._expect_unit in cands and ident.get("cnc_id"):
            # 台帳に無い機械（初めてつないだ）: かんたん作成で選んだ号機を、この機械の号機として台帳に残す。
            # 人が選んだ号機なので、違っていれば号機の欄で直せる（直すと台帳も直る）
            _select_unit(self.cmb_unit, self._expect_unit)      # 台帳には書かない（書くのは「取って登録する」を押したときだけ）
            self._unit_note = (f"かんたん作成で選んだ {self._expect_unit}号機を、仮に選んであります"
                               "（台帳には残していません。違うときは号機の欄で直してください）")
        self.cmb_unit.blockSignals(False)
        if old != ident.get("cnc_id"):                   # 別の機械につながったら、控えも結果も引き継がない
            self._backup, self._wplan, self._plan, self._raw = None, None, None, None
            self._result, self._undone, self._rewrite_blocked = None, False, False
            self._vfy_undo, self._undo_partial = None, False   # 確認した1件の戻し用も、別の機械には持ち越さない
            self.lbl_alert.setText("")
            self.lbl_alert.setVisible(False)
            self.lbl_backup.setText("控え: まだ取っていません（機械は読むだけです）")
            self.tbl.setRowCount(0)
            self.lbl_summary.setText("控えを取ると、機械と違う項目の一覧がここに出ます")
            self.lbl_missing.setText("")
        self._show_target(cands)
        self._show_state(status, alarms)
        want_backup = self._auto_backup or self._continue_pending
        self._continue_pending = False
        if not ident.get("cnc_id"):
            self._set_state("つながりました。ただし、機械ごとの番号（CNC ID）が読めないので、この機械には書きません"
                            "（どの機械か確かめられないため。読むだけはできます）",
                            "color:#b91c1c; font-weight:bold;")
        elif want_backup and not self._busy and self._backup is None and not self.lbl_estop.isVisible() \
                and not self._unit_mismatch():
            QtCore.QTimer.singleShot(0, self.take_backup)      # 読むだけ。号機の食い違い・非常停止のときは取らない

    def disconnect_machine(self):
        client = self.client

        def work(progress):
            if client is not None:
                client.call("disconnect")
            return None

        def done(_):
            self._set_connected(False)
            self._set_state("切りました")
        self._run(work, done, mode="disconnect")

    def _machine_name(self):
        i = self._ident or {}
        if not i:
            return ""
        unit = self.cmb_unit.currentData() or ""
        return (f"機種 {i.get('cnc_type')}i {i.get('mt_type')}　機械ごとの番号（CNC ID）{i.get('cnc_id') or '読めません'}"
                + (f"　号機{unit}" if unit else ""))

    def _show_target(self, cands=None):
        if not self._ident:
            self.lbl_target.setText("書き込む相手: まだ機械につながっていません")
            return
        extra = ""
        if self._reg_unit and str(self.cmb_unit.currentData() or "") == str(self._reg_unit):
            # 台帳（CNC ID）で号機が分かっている機械には「確かめて選んでください」と言わない（2026-12-05 23号機）
            extra = "　（台帳にある機械です）"
        elif cands:
            extra = ("　（号機マスタでは " + "・".join(f"号機{u}" for u in cands)
                     + " とみられます。合っているか確かめて、選んでください）")
        elif cands is not None:
            extra = "　（号機マスタに当てはまる号機が見つかりません）"
        self.lbl_target.setText("書き込む相手: " + self._machine_name() + extra
                                + (("\n" + self._unit_note) if self._unit_note else ""))
        self._refresh_enabled()

    def _show_state(self, status, alarms):
        self._status = status
        self._alarms = alarms.get("alarms", []) if isinstance(alarms, dict) else list(alarms)
        v, t = status["values"], status.get("text") or {}
        if status.get("interpreted", True) and t:
            self.lbl_status.setText(
                f"モード {t['aut']}（{v['aut']}）／運転 {t['run']}（{v['run']}）／動作 {t['motion']}（{v['motion']}）"
                f"／非常停止 {t['emergency']}（{v['emergency']}）／アラーム "
                + ("なし" if not self._alarms else "・".join(a["code"] for a in self._alarms)))
        else:
            self.lbl_status.setText("生の数値（この機種は読み方が未確認です）: "
                                    + "　".join(f"{k}={val}" for k, val in v.items()))
        self._show_estop(v)
        self._refresh_enabled()

    def _show_estop(self, v):
        """つないだ直後に、機械の状態で書けない理由（非常停止・運転中・許していないアラーム）を赤で最初に出す。"""
        reasons = []
        mode = focas_ops.estop_mode(True)
        if v.get("emergency") not in (None, 0) and mode == "released_only":
            reasons.append("非常停止がかかっています。非常停止を解除して、リセットの状態にしてください。")
        elif v.get("emergency") == 0 and mode == "estop_only":
            reasons.append("パラメータは非常停止にして書きます（社内の手順）。機械の非常停止ボタンを押してください。")
        try:
            st = focas_ops.writable_state(self._status, self._alarms, backup_info=None, cnc_id=None,
                                            allowed_alarms=focas_ops.param_allowed_codes(self.settings))
            for r in st["reasons"]:
                if r.startswith(("非常停止", "パラメータは非常停止")):
                    continue
                if r.startswith(("運転中", "軸が動いて", "許していないアラーム")):
                    reasons.append(r)
        except Exception:
            pass
        if reasons:
            self.lbl_estop.setText("今は書けません。\n" + "\n".join(reasons)
                                   + "\n（LAN ケーブルは、つないだままでかまいません）")
            self.lbl_estop.setVisible(True)
        else:
            self.lbl_estop.setText("")
            self.lbl_estop.setVisible(False)

    def _poll(self):
        client = self.client
        if self._busy or not self._connected or client is None:
            return

        def work(progress):
            return (client.call("status"), client.call("alarms"))

        self._run(work, lambda r: self._show_state(*r), quiet=True)

    # --- ② 控え ---------------------------------------------------------------------

    def take_backup(self):
        if not self._connected or self.client is None:
            return
        try:
            focas_backup.check_destination(self._root(), self.settings)
        except focas_backup.BackupError as e:
            self._warn("控えの置き場所", str(e))
            return
        client, root = self.client, self._root()
        unit = self.cmb_unit.currentData() or ""
        host, port = self.e_host.text().strip(), self.sp_port.value()
        ctls = self._controllers
        self._cancel = False
        self.lbl_backup.setText("控えを取っています…（機械は読むだけです）")
        self.lbl_backup.setStyleSheet("")

        def work(progress):
            return focas_backup.take_backup(
                client, root, self.settings, purpose="書込前", unit=unit, host=host, port=port,
                controllers=ctls, cancel=lambda: self._cancel, progress=progress)

        self._run(work, self._backup_ok, self._backup_failed, mode="backup")

    def _backup_ok(self, res):
        self.bar.setRange(0, 1)
        self.bar.setValue(1)
        self.bar.setFormat("終わりました")
        self._backup = (res.folder, res.info)
        self._result_fresh = False               # 控えを取り直した: 帯は「いまの機械との差」から決め直す
        # 控えを取り直しても、前回の書込結果（元に戻すのに要る）は消さない。元に戻したあとだけ捨てる。
        # 結果が無いときは、書込ジョブ.json から探して戻す（画面を閉じたあとでも元に戻せる）
        self._rewrite_blocked = False
        if self._undone:
            self._result, self._undone = None, False
        if self._result is None:
            try:
                self._result = focas_ops.find_pending_job(
                    self._root(), (self._ident or {}).get("cnc_id"), alarms=self._alarms)
            except Exception:
                self._result = None
        if self._result is not None and self._result.written():
            n = len(self._result.written())
            if self._result.job_kind is not None:
                head = focas_ops.describe_pending_job(self._result)
            else:
                head = (f"{self._result.started_at or '先ほど'} に書いた分のうち {n} 件が、機械に書いたままです"
                        "（元の値には戻っていません）。［書いた分を元に戻す］で戻せます。")
            self.txt_result.setPlainText(
                head + "\n\n" + "\n".join(focas_ops.describe_result(self._result)))
        else:
            self.txt_result.clear()
        if not res.complete:
            self.lbl_backup.setText("控えの点検で問題が見つかりました（控えは不完全です。この控えでは書けません）:<br>・"
                                    + "<br>・".join(res.problems[:8]))
            self.lbl_backup.setTextFormat(QtCore.Qt.RichText)
            self.lbl_backup.setStyleSheet("color:#b91c1c;")
            self._wplan = None
            self._refresh_enabled()
            return
        self.lbl_backup.setText(f"点検 OK ― 控えは完全です（{res.info.get('taken_at')}）。{res.folder}")
        self.lbl_backup.setStyleSheet("color:#166534; font-weight:bold;")
        self._build_plan()

    def _backup_failed(self, err):
        self.bar.setFormat("止まりました")
        self.lbl_backup.setText(f"控えは途中で止まりました: {err}")
        self.lbl_backup.setStyleSheet("color:#b91c1c;")
        self._backup = None
        self._refresh_enabled()

    def arrange_embedded(self):
        """かんたん作成の画面の中に入れたとき: 閉じるを隠し、③確認→書くを対象の行のすぐ下（つなぐ・控えより上）へ出す。"""
        self._bbx.setVisible(False)
        self._cl_layout.removeWidget(self._wr_widget)
        self._cl_layout.insertWidget(0, self._wr_widget)
        self._cl_layout.removeWidget(self._vr_widget)             # 「同じ値を書く確認」も書くボタンの隣（すぐ下）へ
        self._cl_layout.insertWidget(1, self._vr_widget)
        iv = self._cf_box.parentWidget().layout()
        iv.removeWidget(self._cf_box)
        iv.insertWidget(iv.indexOf(self.lbl_target) + 1, self._cf_box)
        unwrap_scrollable(self)                  # 外の画面がスクロールする。中にもあると二重になる

    def _cancel_job(self):
        self._cancel = True

    # --- 確認（書く一覧）--------------------------------------------------------------

    def _zero_scope_changed(self, on):
        if self._rewrite_blocked:        # 書いたあとは変えない（書いた内容と一覧・予定の控えがずれる）
            self.chk_zero_all.blockSignals(True)
            self.chk_zero_all.setChecked(self._zero_all)
            self.chk_zero_all.blockSignals(False)
            return
        self._zero_all = bool(on)
        if self._backup is not None and self._raw is not None and not self._busy:
            self._build_plan()

    def _keep_motor_changed(self, on):
        if self._rewrite_blocked:        # 書いたあとは変えない
            self.chk_keep_motor.blockSignals(True)
            self.chk_keep_motor.setChecked(self._keep_motor)
            self.chk_keep_motor.blockSignals(False)
            return
        self._keep_motor = bool(on)
        if self._backup is not None and self._raw is not None and not self._busy:
            self._build_plan()

    def _axis_from_motor_id(self, raw):
        """仮モーターの番号を入れてあるとき、機械の各軸の 2020 を読んで、同じ番号の軸を使う軸にする。
        ちょうど1軸だけ一致したときだけ決める（0軸・2軸以上なら人が選んだ軸のまま）。"""
        if not (self._keep_motor and self._motor_id) or len(self._product_axes) != 1:
            return None
        hit = [n for n in range(1, 9)
               if str(fanuc_param.get_value(raw, MOTOR_ID_PARAM, f"A{n}") or "").strip() == self._motor_id]
        return hit[0] if len(hit) == 1 else None

    def _show_motor_note(self):
        """機械の 2020 と製品の 2020 が違うことを、はっきり出す（黙って外さない）。"""
        it = next((x for x in (self._wplan or {}).get("items", []) if x["no"] == MOTOR_ID_PARAM), None)
        mach = None
        if self._raw is not None and self._product_axes:
            mach = fanuc_param.value_on_axis(
                self._raw, MOTOR_ID_PARAM,
                self._axis_by_motor if self._axis_by_motor is not None else self._product_axes[0])
        if self._keep_motor:
            txt = "モーター番号（N02020）は書きません。機械のモーターのままです。"
            if self._axis_by_motor is not None:
                txt += (f"\n使う軸は、機械の 2020 が {self._motor_id} になっている {nc_param.axis_name(self._axis_by_motor)} 軸に"
                        "しました。")
            if self._motor_id and mach is not None and str(mach).strip() != self._motor_id:
                txt += (f"\n⚠ 入力した仮モーターの番号 {self._motor_id} と、機械の今の 2020（{mach}）が違います。"
                        "付いているモーターを確かめてください。")
            elif self._motor_id and mach is not None:
                txt += f"（入力した番号 {self._motor_id} は機械の今の 2020 と同じです）"
            self.lbl_motor.setText(txt)
        elif it is not None and not self._stage1:
            self.lbl_motor.setText(
                f"モーターが製品データと違います: 機械の今 {it['old']} ／ 製品 {it['new']}。"
                "仮モーターなどが付いているなら、上のチェックを入れて 2020 を書かないようにしてください。"
                "製品のモーターにするなら、2020 だけでは足りません（DGPR を 0 にして電源を入れ直し、サーボの値を入れ直します）。")
        else:
            self.lbl_motor.setText("")
        self.lbl_motor.setVisible(bool(self.lbl_motor.text()))

    def _build_plan(self):
        """控えのパラメータを土台に、作成画面と同じ prepare で中身を決める（plan_fn）。"""
        folder, info = self._backup
        if self._undo_only or self.plan_fn is None:
            self._raw, self._plan, self._wplan, self._stage1 = None, None, None, None
            res = self._result
            if res is not None and res.written():
                self.lbl_summary.setText("この窓は、前に書いた分を元の値に戻すだけです（新しく書くものはありません）。"
                                         "下の一覧を確かめて、［前回書いた分を元の値に戻す］を押してください。")
            else:
                self.lbl_summary.setText("この機械に、元に戻す書込の記録はありません（もう戻してあるか、このPCから書いていません）。")
            self.tbl.setRowCount(0)
            self._refresh_enabled()
            return
        try:
            raw = (Path(folder) / "パラメータ.DAT").read_bytes().decode("cp932", errors="replace")
            self._types = focas_ops._backup_values(folder)[1]
            kw = {"keep_motor": True} if self._keep_motor else {}
            self._axis_by_motor = self._axis_from_motor_id(raw)
            if self._axis_by_motor is not None:
                kw["axis"] = self._axis_by_motor
            plan = self.plan_fn(raw, zero_scope="all" if self._zero_all else "product", **kw)
            stage1 = self._stage1_plan(raw, plan)
            if stage1 is not None:                # 1段目: 2020 と DGPR だけ（残りは電源を入れ直したあと）
                plan = stage1[0]
            wplan = focas_ops.plan_writes(raw, plan, self._types, verified=self._verified())
            focas_ops.save_plan_file(folder, plan["newtext"])
        except Exception as e:
            self._raw, self._plan, self._wplan = None, None, None
            self._stage1 = None
            self.lbl_summary.setText(f"書く内容を決められませんでした: {type(e).__name__}: {e}")
            self.tbl.setRowCount(0)
            self._refresh_enabled()
            return
        self._raw, self._plan, self._wplan = raw, plan, wplan
        self._stage1 = stage1[1] if stage1 is not None else None
        self._stage1_done = False
        self.lbl_power.setVisible(False)
        self._fill_table()
        self._show_motor_note()
        self._show_stage1_note()
        self._refresh_enabled()

    def _stage1_plan(self, raw, plan):
        """DGPR の2段階書込の1段目か調べる。1段目なら (1段目の plan, 説明) を返す。違えば None。

        1段目になるのは、機械の今の 2020 と、plan（param_build.prepare の結果）の 2020 が**違う**ときだけ。
        仮モーター（keep_motor）のときは 2020 を書かないので対象外。
        1段目の中身は 2020 と DGPR（settings の motor_zero_param の motor_zero_bit 番）だけ。
        機械の控え（raw）の行から、値だけその場で置換して作る（他のビットは機械の今のまま）。
        サーボの値（2021〜）は DGPR で機械が標準値に上書きするので、ここでは書かない
        （電源を入れ直したあとの2段目で書く）。"""
        if self._keep_motor or plan.get("fmt") != "fanuc":
            return None
        changed = []
        for (num, lab, old, new) in fanuc_param.diff(raw, plan["newtext"]):
            n = str(num).strip().lstrip("Nn")
            if n.isdigit() and int(n) == MOTOR_ID_PARAM and old is not None and new is not None:
                changed.append((lab, old, new))
        if not changed:
            return None
        zp = str(self.settings.get("motor_zero_param", "2000"))
        zb = int(self.settings.get("motor_zero_bit", 1))
        text, rows, labels, cant = raw, [], [], []
        for lab, old, new in changed:
            text, ok = fanuc_param.set_value(text, MOTOR_ID_PARAM, new, lab)
            if not ok:
                cant.append(f"N{MOTOR_ID_PARAM:05d} {lab or '-'}")
                continue
            rows.append((f"{MOTOR_ID_PARAM:05d}", lab, old, new, "製品値", True))
            labels.append(lab)
        for lab in labels:
            cur = fanuc_param.get_value(raw, zp, lab)
            if cur is None:
                cant.append(f"N{int(zp):05d} {lab or '-'}")
                continue
            new = fanuc_param.set_bit_value(cur, zb, False)
            if new != str(cur):
                text, ok = fanuc_param.set_value(text, zp, new, lab)
                if not ok:
                    cant.append(f"N{int(zp):05d} {lab or '-'}")
                    continue
                rows.append((f"{int(zp):05d}", lab, cur, new, "DGPRを0にする", True))
        p1 = dict(plan)
        p1.update(newtext=text, rows=rows, missing=[], problems=list(plan.get("problems") or []))
        return p1, {"labels": labels, "zero_param": zp, "zero_bit": zb, "cant": cant}

    def _show_stage1_note(self):
        st = self._stage1
        if not st:
            self.lbl_stage1.setVisible(False)
            return
        self.lbl_stage1.setText(
            "<b>1段目です（2段で書きます）。</b>製品のモーター番号（2020）が機械の今の値と違うので、"
            f"今回は <b>2020 と DGPR（{st['zero_param']} の #{st['zero_bit']} を 0）だけ</b>を書きます。"
            "DGPR を使うと、機械がサーボの値（2021〜）を標準値で上書きするので、製品に合わせたサーボの値は"
            "まだ書きません。<br>書いたあとに<b>電源を入れ直して</b>（この画面では電源を操作しません）、"
            "［つなぎ直して続ける］を押すと、控えを取り直して残りの差（サーボの値など）が一覧に出ます（2段目）。")
        self.lbl_stage1.setTextFormat(QtCore.Qt.RichText)
        self.lbl_stage1.setVisible(True)
        if st["cant"]:
            self.lbl_motor.setText("機械に無い番号があり、1段目を書けません: " + "、".join(st["cant"]))
            self.lbl_motor.setVisible(True)

    def continue_after_power(self):
        """電源を入れ直したあと。つなぎ直して、控えを取り直し、残りの差を一覧にする（2段目）。"""
        if self._busy or self._closed:
            return
        self._continue_pending = True
        self._backup, self._wplan, self._plan, self._raw, self._stage1 = None, None, None, None, None
        self._stage1_done = False
        self.lbl_power.setVisible(False)
        self.lbl_stage1.setVisible(False)
        self.tbl.setRowCount(0)
        self.lbl_backup.setText("控え: まだ取っていません（つなぎ直したら自動で取ります。機械は読むだけです）")
        client = self.client
        if not self._connected or client is None:
            self.connect_machine()
            return

        def work(progress):
            try:
                client.call("disconnect")
            except Exception:
                pass
            return None

        def done(_):
            self._set_connected(False)
            self.connect_machine()
        self._run(work, done, mode="disconnect")

    def _rebuild_wplan(self):
        """確認済みの型が増えたとき、一覧の「確認済み」だけを更新する。"""
        self._wplan = focas_ops.plan_writes(self._raw, self._plan, self._types,
                                            verified=self._verified())
        self._fill_table()

    def _kind_map(self):
        out = {}
        for r in (self._plan or {}).get("rows") or []:
            if not r[5]:
                continue
            try:
                no = int(str(r[0]).split("(")[0])
            except ValueError:
                continue
            out.setdefault(no, r[4])
        return out

    def _fill_last_good(self, items):
        """書く値を、前に合格した時の値と並べる列（見せるだけ。止めない。個体の値は比べない）。戻り値: 概要に足す文。"""
        try:
            from . import param_history as PH
            model = str((self._rule_ctx or {}).get("model") or "").strip()
            if not model:
                return ""
            unit = self.cmb_unit.currentData() or ""
            entry, same_unit = PH.last_good(PH.list_entries(self.settings), model, unit=unit)
            if entry is None:
                return f"<br>前に合格した実績: 無し（{model} は、まだこのアプリで合格まで測った履歴がありません）"
            planned = {(it["no"], it["label"] or ""): it["new"] for it in items}
            d = PH.diff_with_last_good(planned, entry)
            prev = PH.params_of(entry)
            diffs = {(n, lab): old for n, lab, _new, old in d["違う"]}
            for i, it in enumerate(items):
                k = (it["no"], it["label"] or "")
                if it["no"] in PH.INDIVIDUAL_NUMBERS:
                    txt = "（1台ごとの値・比べません）"
                elif k in diffs:
                    txt = f"違う: 前回 {diffs[k]}"
                elif k in prev:
                    txt = "同じ"
                else:
                    txt = "（前回の記録に無し）"
                cell = QtWidgets.QTableWidgetItem(txt)
                if k in diffs:
                    cell.setForeground(QtGui.QBrush(QtGui.QColor("#b91c1c" if it["no"] in PH.CRITICAL_NUMBERS else "#92400e")))
                self.tbl.setItem(i, 9, cell)
            who = f"{entry['taken_at'][:10]} {entry.get('serial') or ''} {entry.get('unit') or ''}" + ("" if same_unit else "（別の号機の実績）")
            red = f"　<span style='color:#b91c1c'>モーター番号・アンプ容量・原点の印が違います（{len(d['赤'])}件）</span>" if d["赤"] else ""
            return f"<br>前に合格した時（{who}）と: 同じ {d['同じ']} 件・違う {len(d['違う'])} 件{red}（止めません。見て進んでください）"
        except Exception:                                  # noqa: BLE001 見せるだけの列。出せなくても書く流れは止めない
            return ""

    def _fit_write_columns(self):
        """右端の「前に合格した時の値」が画面の外へ出て、見出しも切れていた（会社PC 150%・2026-12-20）。
        入りきらないときは「何を決める値か」を狭めて折り返す。右端は見出しの幅より狭くしない。"""
        hh = self.tbl.horizontalHeader()
        hh.setStretchLastSection(False)
        self.tbl.resizeColumnsToContents()
        over = sum(self.tbl.columnWidth(j) for j in range(self.tbl.columnCount())) - self.tbl.viewport().width()
        if over > 0:
            need = hh.sectionSizeHint(8)                      # 見出しは切らない
            self.tbl.setColumnWidth(8, max(need, self.tbl.columnWidth(8) - over))
        else:
            hh.setStretchLastSection(True)
        self.tbl.resizeRowsToContents()

    def _fit_write_columns_later(self):
        """縦のスクロールバーが出ると表の幅が狭くなるので、並び終わってからもう一度合わせる。"""
        if getattr(self, "_fit_timer", None) is None:
            self._fit_timer = QtCore.QTimer(self)            # 窓と一緒に消える
            self._fit_timer.setSingleShot(True)
            self._fit_timer.timeout.connect(self._fit_write_columns)
        self._fit_timer.start(0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if getattr(self, "tbl", None) is not None and self.tbl.rowCount():
            self._fit_write_columns_later()

    def _fill_table(self):
        wp = self._wplan
        info = self._backup[1] if self._backup else {}
        folder = self._backup[0] if self._backup else ""
        items = wp["items"]
        kinds = self._kind_map()
        from . import param_words                      # 番号の意味（マスタ/パラメータの意味.csv で直せる。無い番号は空）
        words = param_words.load(param_words.path(self.settings))
        self.tbl.setRowCount(len(items))
        for i, it in enumerate(items):
            ok = bool(it["verified"]) and not it["problems"]
            kind_txt = focas_ops.kind_label(it["key"]) if it["key"] else "?"
            if it.get("unknown_bits"):
                kind_txt += "　※意味が分かっていない印あり"
            cells = (f"N{it['no']:05d}", it["label"] or "-", kinds.get(it["no"], "製品値"), it["old"], it["new"],
                     kind_txt, "○" if ok else "×（書けません）", "")
            for j, text in enumerate(cells):
                cell = QtWidgets.QTableWidgetItem(str(text))
                if j == 6 and not ok:
                    cell.setForeground(QtGui.QBrush(QtGui.QColor("#b91c1c")))
                if j == 5 and it.get("unknown_bits"):
                    cell.setForeground(QtGui.QBrush(QtGui.QColor("#92400e")))
                    cell.setToolTip("型コードに、意味がまだ分かっていない印（"
                                    + "・".join(f"0x{b:X}" for b in it["unknown_bits"])
                                    + "）が付いています。書けないという意味ではありません")
                self.tbl.setItem(i, j, cell)
            self.tbl.setItem(i, 8, QtWidgets.QTableWidgetItem(param_words.word(words, it["no"])))
            self.tbl.setItem(i, 9, QtWidgets.QTableWidgetItem(""))          # 「前に合格した時の値」（_fill_last_good が埋める）
        prev_note = self._fill_last_good(items)
        self._fit_write_columns()
        self._fit_write_columns_later()
        n_missing = len(wp["missing"])
        self.lbl_summary.setText(
            f"<b>{self._machine_name()}</b><br>控え: {info.get('taken_at')}　{folder}<br>"
            f"機械と違う項目: <b>{len(items)} 件</b>を書きます。"
            f"機械にその番号が無いので一覧から外した件数: {n_missing} 件。"
            "（元にするのは、いま取った機械の控えです）" + prev_note)
        if n_missing:
            ex = "、".join(str(r[0]) for r in wp["missing"][:8])
            self.lbl_missing.setText(f"機械に無い番号（書けません。一覧から外しました）: {ex}"
                                     + (" ほか" if n_missing > 8 else ""))
        else:
            self.lbl_missing.setText("")
        self.cmb_verify.blockSignals(True)
        self.cmb_verify.clear()
        for key, idx in wp["unverified"].items():
            ex = items[idx[0]]
            self.cmb_verify.addItem(
                f"{focas_ops.kind_label(key)}（{len(idx)} 件・例 N{ex['no']:05d} {ex['label'] or '-'}）", key)
        self.cmb_verify.blockSignals(False)
        n_unk = sum(1 for it in items if it.get("unknown_bits"))
        if n_unk:
            self.lbl_missing.setText(
                (self.lbl_missing.text() + "\n" if self.lbl_missing.text() else "")
                + f"型コードに『意味が分かっていない印』が付いている行: {n_unk} 件（表の『型』の欄に出しています。"
                "書けないという意味ではありません）")
        self._fill_leftover()

    def _fill_leftover(self):
        """B-10: 今回は書かない番号のうち、製品の軸で『機械の値と BASIC の値が違う』ものの注意。"""
        self._leftover = []
        if self._basic_text and self._product_axes and self._raw is not None and self._plan is not None:
            try:
                self._leftover = focas_ops.basic_leftovers(
                    self._raw, self._basic_text, self._plan, self._types, self._product_axes)
            except Exception:
                self._leftover = []
        n = len(self._leftover)
        self.leftover_box.setVisible(bool(n))
        if n:
            self.lbl_leftover.setText(
                f"注意: 前の製品の値が残っているかもしれない番号が {n} 件あります。製品の軸で、機械の値と BASIC の値が違うのに、"
                "製品の値が BASIC と同じなので今回は書かない番号です（書く内容は変えません。元にするのは今の機械です）。")

    def _show_leftover(self):
        rows = [f"N{no:05d} {lab}　機械 {m}　BASIC {b}" for no, lab, m, b in self._leftover[:200]]
        if len(self._leftover) > 200:
            rows.append(f"…ほか {len(self._leftover) - 200} 件")
        self._info("今回は書かない番号（機械の値と BASIC の値が違う）", "\n".join(rows) or "なし")

    # --- 書ける？ ----------------------------------------------------------------------

    def _servo_text(self):
        """サーボソフトの版数。機械から読めたもの（ident['servo']）を先に、無ければ人が入れたもの。"""
        got = str((self._ident or {}).get("servo") or "")
        return got or (self.e_servo_manual.text().strip() if hasattr(self, "e_servo_manual") else "")

    def _writable(self):
        """戻り値 (書けるか, 理由の並び)。確認ボタンの条件。理由は全部並べる。"""
        reasons = []
        if not self._connected or self._ident is None:
            return False, ["機械につながっていません"]
        if self._wplan is None:
            return False, ["先に『控えを取る』を押してください（この回の控えが要ります）"]
        if self._rewrite_blocked:
            reasons.append("この控えでは、もう書きました。もう一度書くなら、控えを取り直してください")
        reasons += self._wplan["blockers"]
        mm = self._unit_mismatch()
        if mm:
            reasons.append(mm)
        if not self._wplan["items"]:
            reasons.append("書くものがありません（機械はすでに同じ値です）")
        for req in (self._rule_ctx or {}).get("servo_req", []):
            # サーボソフトの版数（機械から読めたもの、無ければ人が入れたもの）が、このモーターに必要な版数より古ければ書かない
            # （読めていない・入れていないときは止めない）
            ok_sv, msg_sv = servo_req.check(self._servo_text(), req)
            if ok_sv is False:
                reasons.append(msg_sv)
        info = self._backup[1] if self._backup else None
        if self._status is None:
            reasons.append("機械の状態を読めていません")
        else:
            w = focas_ops.writable_state(
                self._status, self._alarms, allowed_alarms=focas_ops.param_allowed_codes(self.settings),
                backup_info=info, cnc_id=(self._ident or {}).get("cnc_id"))
            reasons += w["reasons"]
        return not reasons, reasons

    def guide_state(self):
        """いまの状態と、次に人がやること（かんたん作成の段③の帯に出す。flow_guide.writer_guide）。読むだけ。"""
        res = self._result
        fresh = (res is not None and getattr(self, "_result_fresh", False) and bool(res.items)
                 and not self._undone)        # この控えで、いま書いた結果だけ（前の回・1段目の結果は使わない）
        ok, reasons = self._writable()
        backup_problem = plan_problem = ""
        if self._backup is None and self._connected:
            t = self.lbl_backup.text()
            if t.startswith("控えは途中で止まりました"):
                backup_problem = t
        elif self._backup is not None and self._wplan is None:
            plan_problem = re.sub(r"<[^>]+>", " ", self.lbl_backup.text() if not (self._backup[1] or {}).get("complete")
                                  else self.lbl_summary.text()).strip()
        return flow_guide.writer_guide(
            connected=self._connected, busy_mode=(self._mode if self._busy and not self._busy_quiet else ""),
            state_err=(self.lbl_state.text() if self._state_err and not self._connected else ""),
            estop=(self.lbl_estop.text() if self._connected and self.lbl_estop.text() else ""),
            has_backup=self._backup is not None, backup_problem=backup_problem,
            plan_ready=self._wplan is not None, plan_problem=plan_problem,
            n_items=len(self._wplan["items"]) if self._wplan else 0, reasons=reasons,
            rewrite_blocked=self._rewrite_blocked,
            result_state=(res.state if fresh else ""),
            result_all_ok=bool(fresh and res.state == "done" and all(it["status"] == "ok" for it in res.items)
                               and not self._stage1),
            power_cycle=bool(fresh and res.power_cycle), stage1=bool(self._stage1),
            stage1_done=self._stage1_done, unverified=self.cmb_verify.count(),
            no_cnc_id=bool(self._connected and self._ident is not None and not self._ident.get("cnc_id")))

    def _first_unit_wanted(self):
        """台帳にも無い・号機の候補が空・控えが完全なときだけ、登録ボタンを出す。"""
        b = self._backup
        return bool(self._connected and self._ident and self._ident.get("cnc_id")
                    and not self._reg_unit and self.cmb_unit.count() <= 1
                    and not (self.cmb_unit.currentData() or "")
                    and b and (b[1] or {}).get("complete"))

    def _update_first_unit(self, idle=True):
        want = self._first_unit_wanted()
        self.box_first.setVisible(want)
        self.b_first_unit.setEnabled(want and idle)

    def _register_first_unit(self):
        """人が押したときだけ。控えを BASIC として登録し、マスタの仮行と台帳に残す。"""
        from . import first_unit
        if not self._first_unit_wanted() or self._backup is None:
            return
        folder, info = self._backup
        unit = self.e_first_unit.text()
        try:
            res = first_unit.register_first_unit(self.settings, folder, info, unit, app_dir=app_dir())
        except first_unit.FirstUnitError as e:
            self._warn("初めての制御装置の登録", str(e))
            return
        except OSError as e:
            self._warn("初めての制御装置の登録", f"保存できませんでした: {e}")
            return
        u = res["unit"]
        self._reg_unit = u
        self._load_controllers()
        self.cmb_unit.blockSignals(True)
        self.cmb_unit.addItem(f"号機{u}", u)
        _select_unit(self.cmb_unit, u)
        self.cmb_unit.blockSignals(False)
        msg = (f"号機{u}の BASIC として保存しました:\n{res['file']}\n\n制御装置マスタ: "
               + {"added": "仮の行を足しました（空欄の項目は後で直してください）",
                  "exists": "もうあります（そのままです）",
                  "nopath": "場所が未設定なので足していません"}[res["master"]]
               + ("\n空欄のまま: " + "・".join(res["blank"]) if res["blank"] else "")
               + "\n台帳にも残しました。")
        self._show_target()
        self._info("初めての制御装置の登録", msg)

    def _unit_mismatch(self):
        """かんたん作成で選んだ号機と、つないだ機械の号機（台帳・人が選んだもの）が違うときの文。違わなければ ''。"""
        if not self._expect_unit:
            return ""
        have = str(self.cmb_unit.currentData() or "").strip()
        if have and have != self._expect_unit:
            return (f"号機が違います: かんたん作成では {self._expect_unit}号機を選びましたが、"
                    f"つないだ機械は {have}号機です。つなぎ先か、選んだ号機を確かめてください")
        return ""

    def _gate_only(self):
        """型の確認以外の条件（同じ値を書く確認の条件）。"""
        if not self._connected or self._ident is None or self._wplan is None or self._status is None:
            return False
        w = focas_ops.writable_state(
            self._status, self._alarms, allowed_alarms=focas_ops.param_allowed_codes(self.settings),
            backup_info=self._backup[1] if self._backup else None,
            cnc_id=(self._ident or {}).get("cnc_id"))
        return w["ok"]

    def _refresh_enabled(self):
        idle = not self._busy
        c = self._connected
        self.b_connect.setEnabled(idle and not c)
        self.b_disconnect.setEnabled(idle and c)
        self.e_host.setEnabled(not c)
        self.sp_port.setEnabled(not c)
        self.b_backup.setEnabled(idle and c)
        self.b_cancel_backup.setEnabled(self._busy and not self._busy_quiet and self._mode == "backup")
        self.b_stop.setEnabled(self._busy and not self._busy_quiet and self._mode in ("write", "undo"))
        self.chk_zero_all.setEnabled(idle and not self._rewrite_blocked)
        self.chk_keep_motor.setEnabled(idle and not self._rewrite_blocked)
        self._update_first_unit(idle)
        self.servo_box.setVisible(bool((self._rule_ctx or {}).get("servo_req")) and c
                                  and not (self._ident or {}).get("servo"))
        ok, reasons = self._writable()
        n = len(self._wplan["items"]) if self._wplan else 0
        self.b_write.setText(f"この {n} 件を機械に書く")
        self.b_write.setEnabled(idle and ok and not self._undo_only)
        self.b_write.setVisible(not self._undo_only)
        for w in (self.chk_zero_all, self.chk_keep_motor):     # 元に戻すだけの窓では、書く設定は出さない
            w.setVisible(not self._undo_only)
        if ok:
            self.lbl_why.setText(
                f"書けます。ボタンを1回押すと、{self._machine_name()} に {n} 件を書き込みます"
                "（確認はこのボタンだけです）。")
            self.lbl_why.setStyleSheet("background:#dcfce7; color:#166534; padding:6px; font-weight:bold;"
                                       "border:1px solid #86efac; border-radius:4px;")
        else:
            self.lbl_why.setText("書けません: " + " ／ ".join(reasons))
            self.lbl_why.setStyleSheet("background:#fef2f2; color:#b91c1c; padding:6px;"
                                       "border:1px solid #fecaca; border-radius:4px;")
        has_unver = self.cmb_verify.count() > 0
        self.cmb_verify.setEnabled(idle and has_unver)
        self.b_verify.setEnabled(idle and has_unver and self._gate_only())
        res = self._result
        touched = len(res.written()) if res is not None else 0
        completed = res is not None and res.job_kind == "completed"   # 前回の最後まで成功した書込
        # 前回の最後まで成功した書込も、一覧を見て確かめてから戻せる（測定・保存のあとで戻す。2026-12-05 利用者）
        self.b_undo.setVisible(True)
        base = "前回書いた分を元の値に戻す" if completed else self._undo_name()
        self.b_undo.setText(f"{base}（{touched} 件）" if touched else base)
        have_backup = bool(self._backup)
        self.b_undo.setEnabled(idle and c and have_backup and touched > 0 and not self._undone)
        why = ""
        if touched > 0 and not self._undone:
            if not c:
                why = "元に戻すには、機械につないでください。"
            elif not have_backup:
                why = "元に戻すには、先に［控えを取る］を押してください（この回の控えが要ります）。"
        vu = self._vfy_undo
        reread = vu is not None and vu.items[0].get("after") is None
        if vu is not None:                      # 確認した1件の戻し／読み直しのボタンが押せない理由
            nm = "つなぎ直して今の値を読む" if reread else "確認した1件を元の値に戻す"
            sep = "\n" if why else ""
            if not c:
                why += sep + (
                    f"［{nm}］を押すには、機械につないでください（つなぐと、この確認の記録は残ったまま続けられます）。")
            elif not reread and not have_backup:
                why += sep + (
                    f"［{nm}］を押すには、先に［控えを取る］を押してください（この回の控えが要ります）。")
        self.lbl_undo_why.setText(why)
        self.lbl_undo_why.setVisible(bool(why))
        self.b_undo_one.setVisible(vu is not None)
        self.b_undo_one.setText("つなぎ直して今の値を読む" if reread else "確認した1件を元の値に戻す")
        self.b_undo_one.setEnabled(idle and c and vu is not None and (have_backup or reread))
        unknown = bool(res is not None and any(it["status"] == "unknown" for it in res.items))
        self.b_resolve.setVisible(unknown)
        self.b_resolve.setEnabled(idle and unknown)
        self.b_continue.setVisible(self._stage1_done)
        self.b_continue.setEnabled(idle and self._stage1_done)

    # --- 書く ---------------------------------------------------------------------------

    def start_write(self):
        """このボタンが確認（1回）。件数と機械の名前を出している。押した時点で書き始める。"""
        if self._busy and self._busy_quiet and not self._closed:
            # 裏の読み取りの最中に押された。捨てずに、終わってからもう一度（押したのに書かれない、が出た）
            QtCore.QTimer.singleShot(150, self.start_write)
            return
        ok, reasons = self._writable()
        if self._busy or not ok or self.client is None:
            return
        client = self.client
        folder, info = self._backup
        items = [dict(it) for it in self._wplan["items"]]
        expected, unwritable = self._wplan["expected"], list(self._wplan["unwritable"])
        plan, types = self._plan, self._types
        cnc_id, family = self._ident.get("cnc_id"), self._family()
        ctx, log = self._ctx(), self._log_path()
        self._cancel = False
        self._result = None
        for i in range(self.tbl.rowCount()):
            self.tbl.item(i, 7).setText("")
        self.txt_result.setPlainText("書いています…（1件ずつ、読んで・書いて・読み戻しています）")

        def work(progress):
            return focas_ops.run_write(
                client, items, cnc_id=cnc_id, backup_info=info, settings=self.settings, family=family,
                ctx=ctx, newtext=plan["newtext"], types=types, cancel=lambda: self._cancel,
                progress=progress, on_item=lambda i, it: self.item_done.emit(i, dict(it)),
                log_path=log, job_path=str(Path(folder) / focas_ops.JOB_NAME),
                expected=expected, unwritable=unwritable)

        self._run(work, self._write_ok, self._write_failed, mode="write")

    @QtCore.Slot(int, object)
    def _on_item_done(self, i, it):
        if 0 <= i < self.tbl.rowCount():
            self._set_result_cell(i, it)

    def _set_result_cell(self, i, it):
        text = focas_ops.STATUS_TEXT.get(it["status"], it["status"])
        if it.get("note") and it["status"] != "ok":
            text += "：" + it["note"]
        cell = self.tbl.item(i, 7)
        if cell is None:
            return
        cell.setText(text)
        cell.setForeground(QtGui.QBrush(QtGui.QColor("#166534" if it["status"] == "ok" else "#b91c1c")))
        self.tbl.resizeColumnToContents(7)

    def _show_items(self, res, undo=False):
        by = {(it["no"], it["label"]): it for it in res.items}
        for i in range(self.tbl.rowCount()):
            no = int(self.tbl.item(i, 0).text()[1:])
            lab = self.tbl.item(i, 1).text()
            it = by.get((no, "" if lab == "-" else lab))
            if it is None:
                continue
            if undo and it["status"] == "ok":
                self.tbl.item(i, 7).setText("元に戻した")
                self.tbl.item(i, 7).setForeground(QtGui.QBrush(QtGui.QColor("#166534")))
            else:
                self._set_result_cell(i, it)

    def _write_ok(self, res):
        self._result = res
        self._result_fresh = True
        if res.folder is None and self._backup:
            res.folder = str(self._backup[0])
        self.bar.setRange(0, 1)
        self.bar.setValue(1)
        self.bar.setFormat("終わりました" if res.state == "done" else "止まりました")
        if res.written():
            self._rewrite_blocked = True
            if self._rule_ctx:                  # 使った規則と結果を残す（規則が外れたとき見つけるため）
                from . import rules
                rules.append_result(rules.log_path(app_dir()),
                                    dict(self._rule_ctx, unit=self.cmb_unit.currentData() or "",
                                         servo=self._servo_text(),
                                         seiban=self.seiban), res)
        self._show_items(res)
        self.txt_result.setPlainText("\n".join(focas_ops.describe_result(res)))
        if self._stage1 and res.state == "done" and res.items and all(it["status"] == "ok" for it in res.items):
            self._stage1_done = True
            self.lbl_power.setText(
                "1段目が書けました。電源を入れ直してください。入れ直したら『つなぎ直して続ける』を押してください。"
                "（このアプリは電源は操作しません。サーボの値は、入れ直したあと2段目で書きます）")
            self.lbl_power.setVisible(True)
        self._refresh_enabled()
        self._after_stopped_for_close(res)
        # 2段階（DGPR）の1段目だけでは「成功」にしない（電源の入れ直しと2段目が残っている）
        self.write_finished.emit(bool(res.state == "done" and res.items and not self._stage1
                                      and all(it["status"] == "ok" for it in res.items)))

    def _write_failed(self, err):
        if isinstance(err, focas_ops.WriteRefused):
            self.txt_result.setPlainText(
                "書きませんでした（機械には何も書いていません）:\n・" + "\n・".join(err.reasons))
        else:
            self.txt_result.setPlainText(
                f"途中で止まりました: {err}\n書けたかどうかは、つなぎ直して読み戻さないと分かりません。"
                "この画面では何も自動でやり直しません。")
        self._refresh_enabled()
        self._after_stopped_for_close(None, refused=isinstance(err, focas_ops.WriteRefused))

    def _undo_failed(self, err):
        """元に戻すを断った・止まったときの文。『機械には何も書いていません』は使わない
        （書いた値は機械に残っている）。"""
        if isinstance(err, focas_ops.WriteRefused):
            self.txt_result.setPlainText(
                "元に戻しませんでした。**機械には、書いた値が残っています**（元の値には戻っていません）。\n"
                "戻さなかった理由:\n・" + "\n・".join(err.reasons)
                + "\n原因を取り除いてから、もう一度［元に戻す］を押してください。")
            self.txt_result.setPlainText(self.txt_result.toPlainText().replace("**", ""))
        else:
            self.txt_result.setPlainText(
                f"元に戻す途中で止まりました: {err}\n機械には、書いた値のまま残っている番号があるかもしれません。"
                "つなぎ直して読み戻さないと分かりません。この画面では何も自動でやり直しません。")
        self._refresh_enabled()
        self._after_stopped_for_close(None, undo=True)

    # --- 元に戻す -------------------------------------------------------------------------

    def _undo_name_after(self, back):
        """止めた直後に、次に押すボタンの名前。1件でも戻せていれば（続き）。"""
        return "元に戻す（続き）" if (back > 0 or self._undo_partial) else "書いた分を元に戻す"

    def _undo_name(self):
        """［元に戻す］ボタンの名前（件数を付ける前）。文に出す名前は、ここを使ってボタンと揃える。"""
        return "元に戻す（続き）" if self._undo_partial else "書いた分を元に戻す"

    def start_undo(self):
        res = self._result
        if (self._busy or res is None or not res.written() or self.client is None
                or not self._connected or not self._backup):
            return
        completed = res.job_kind == "completed"
        if completed and not self._confirm_completed_undo(res):   # 前回の最後まで成功した書込は、一覧を見せて確かめる
            return
        if res.job_old and not completed and not self._confirm_old_undo(res):
            return
        client = self.client
        folder, info = self._backup
        cnc_id, family = self._ident.get("cnc_id"), self._family()
        ctx, log = self._ctx(), self._log_path()
        self._cancel = False
        self.txt_result.setPlainText("元に戻しています…（書いた分を、逆の順で書き戻します）")
        # 元に戻した記録は、書いたときの控えのフォルダに置く（あとで『もう戻した』と分かるように）
        jdir = Path(res.folder) if res.folder else Path(folder)

        def work(progress):
            return focas_ops.run_undo(
                client, res, cnc_id=cnc_id, backup_info=info, settings=self.settings, family=family,
                ctx=ctx, cancel=lambda: self._cancel, progress=progress, log_path=log,
                job_path=str(jdir / ("元に戻す_" + focas_ops.JOB_NAME)), allow_completed=completed)

        self._run(work, self._undo_ok, self._undo_failed, mode="undo")

    def _confirm_completed_undo(self, res):
        """前回の、最後まで成功した書込を元の値に戻す前の確認。番号ごとに『書いた値 → 元の値』を並べる。"""
        rows = [f"N{it['no']:05d} {it.get('label') or ''}: {it.get('new')} → {it.get('old')}"
                for it in res.written()]
        more = f"\n…ほか {len(rows) - 30} 件" if len(rows) > 30 else ""
        return QtWidgets.QMessageBox.question(
            self, "前回書いた分を元の値に戻します",
            f"{res.job_time or ''} に書いた {len(rows)} 件を、書く前（控え）の値に戻します。\n\n"
            + "\n".join(rows[:30]) + more
            + "\n\n今の値が『書いた値』でない番号があれば、そこで止めて戻しません（人が機械で変えたかもしれないため）。"
              "\n戻したあとは、電源の入れ直しが要ることがあります。\n\n元に戻しますか？",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            QtWidgets.QMessageBox.No) == QtWidgets.QMessageBox.Yes

    def _confirm_old_undo(self, res):
        """古い（OLD_JOB_DAYS 日以上前の）途中のジョブを元に戻す前の確認（1回）。戻してよければ True。"""
        n = len(res.written())
        return QtWidgets.QMessageBox.question(
            self, "古い記録を元に戻します",
            f"{res.job_time} に書いた {n} 件（{res.job_age_days} 日以上前）を、元の値に戻します。\n"
            "書いたあとに、機械の値が変わっているかもしれません。\n"
            "（今の値が書いた値でも元の値でもない番号は、止めて戻しません）\n\n元に戻しますか？",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            QtWidgets.QMessageBox.No) == QtWidgets.QMessageBox.Yes

    def _undo_ok(self, out):
        self._show_items(out, undo=True)
        if out.state == "done":
            self._undone = True
            self._undone_once = True             # 控えを取り直すと _undone は戻る。窓を閉じたあとの「その前の分も」に使う
            self._undo_partial = False
        elif any(it["status"] == "ok" for it in out.items):
            self._undo_partial = True
        self.txt_result.setPlainText("\n".join(focas_ops.describe_result(out, undo=True)))
        self._refresh_enabled()
        self._after_stopped_for_close(out, undo=True)

    def start_undo_one(self):
        """同じ値を書く確認で値が変わったとき、その1件だけを確認の前の値に戻す。"""
        res = self._vfy_undo
        if self._busy or res is None or self.client is None or not self._connected:
            return
        if res.items[0].get("after") is None:         # 読み戻せていない。先に今の値を読む
            self._start_vfy_reread(res)
            return
        if not self._backup:
            return
        client = self.client
        folder, info = self._backup
        cnc_id, family = self._ident.get("cnc_id"), self._family()
        ctx, log = self._ctx(), self._log_path()
        keys = [it.get("key") for it in res.items]
        self._cancel = False
        self.txt_result.setPlainText("確認した1件を、元の値に戻しています…")

        def work(progress):
            return focas_ops.run_undo(
                client, res, cnc_id=cnc_id, backup_info=info, settings=self.settings, family=family,
                ctx=ctx, cancel=lambda: self._cancel, progress=progress, log_path=log,
                job_path=str(Path(folder) / ("元に戻す_同じ値の確認_" + focas_ops.JOB_NAME)),
                verified_extra=keys)

        def ok(out):
            if out.state == "done":
                self._vfy_undo = None
                self.lbl_alert.setVisible(False)
            self._show_items(out, undo=True)
            self.txt_result.setPlainText("\n".join(focas_ops.describe_result(out, undo=True)))
            self._refresh_enabled()
            self._after_stopped_for_close(out, undo=True)

        self._run(work, ok, self._undo_failed, mode="undo")

    def _start_vfy_reread(self, res):
        """同じ値を書く確認で読み戻せなかった（通信切れ）とき、つなぎ直して今の値を読む。
        今の値が確認の前の値のままなら戻すものは無い。違えば、その値から元に戻せる。"""
        client = self.client
        cnc_id = (self._ident or {}).get("cnc_id")
        args = {"host": self.e_host.text().strip(), "port": self.sp_port.value(),
                "timeout": focas_client.connect_timeout(self.settings),
                "families": dict(self.settings.get("focas_families") or {})}
        it = res.items[0]
        name = f"N{it['no']:05d} {it['label'] or '-'}"
        self.txt_result.setPlainText(f"つなぎ直して、{name} の今の値を読んでいます…")

        def work(progress):
            verdict, cur = focas_ops.reread_verify_undo(client, res, args, cnc_id=cnc_id)
            return verdict, cur, client.call("identify"), client.call("status"), client.call("alarms")

        def ok(r):
            verdict, cur, ident, status, alarms = r
            self._ident = ident
            self._set_connected(True)
            self._set_state(self._connected_text(), "color:#166534; font-weight:bold;")
            self._show_state(status, alarms)
            if verdict == "unchanged":
                self._vfy_undo = None
                self.lbl_alert.setVisible(False)
                self.txt_result.setPlainText(
                    f"{name} は、読み直すと確認の前の値（{cur}）のままでした。戻すものはありません。")
            else:
                self.lbl_alert.setText(
                    f"機械の値が変わっています。{name} の元の値は {it['old']}（いまは {cur}）です。"
                    "［確認した1件を元の値に戻す］を押してください。")
                self.lbl_alert.setVisible(True)
                self.txt_result.setPlainText(
                    f"{name} を読み直しました。いまの値は {cur} で、確認の前の値（{it['old']}）と違います。"
                    "［確認した1件を元の値に戻す］で戻せます。")
            self._refresh_enabled()

        def failed(err):
            msg = "\n".join(err.reasons) if isinstance(err, focas_ops.WriteRefused) else str(err)
            self.txt_result.setPlainText(
                f"今の値を読めませんでした: {msg}\n機械の値は、確認の前の値のままか分かりません。"
                "つなぎ直せたら、もう一度［つなぎ直して今の値を読む］を押してください。")
            self._refresh_enabled()

        self._run(work, ok, failed, mode="resolve")

    # --- つなぎ直して確かめる（書けたか不明のとき）---------------------------------------------

    def start_resolve(self):
        res = self._result
        if self._busy or res is None or self.client is None:
            return
        unknown = [it for it in res.items if it["status"] == "unknown"]
        if not unknown:
            return
        it = unknown[0]
        client = self.client
        cnc_id = (self._ident or {}).get("cnc_id")
        args = {"host": self.e_host.text().strip(), "port": self.sp_port.value(),
                "timeout": focas_client.connect_timeout(self.settings),
                "families": dict(self.settings.get("focas_families") or {})}

        def work(progress):
            verdict, cur = focas_ops.resolve_unknown(client, it, args, cnc_id=cnc_id)
            return verdict, cur, client.call("identify"), client.call("status"), client.call("alarms")

        def ok(r):
            verdict, cur, ident, status, alarms = r
            name = f"N{it['no']:05d} {it['label'] or '-'}"
            if verdict == "written":
                it.update(status="ok", note="", after=cur, touched=True)
                msg = f"{name}: 読み戻すと書く値（{cur}）になっています。書けていました。"
            elif verdict == "not_written":
                it.update(status="failed", note="書けていませんでした", after=cur, touched=False)
                msg = f"{name}: 読み戻すと元の値（{cur}）のままです。書けていませんでした。"
            else:
                it.update(note=f"どちらの値でもありません（{cur}）")
                msg = f"{name}: 読み戻すと {cur} で、書く値でも元の値でもありません。止めて、機械の値を確かめてください。"
            self._ident = ident
            self._set_connected(True)
            self._set_state(self._connected_text(), "color:#166534; font-weight:bold;")
            self._show_state(status, alarms)
            self._show_items(res)
            self.txt_result.setPlainText(
                "\n".join(focas_ops.describe_result(res)) + "\n\nつなぎ直して確かめた結果:\n" + msg)

        self._run(work, ok, self._write_failed, mode="resolve")

    # --- 同じ値を書く確認 -----------------------------------------------------------------------

    def verify_kind(self):
        key = self.cmb_verify.currentData()
        if self._busy or not key or self._wplan is None or self.client is None or not self._gate_only():
            return
        it = next((x for x in self._wplan["items"] if x["key"] == key and not x["problems"]), None)
        if it is None:
            return
        client = self.client
        info = self._backup[1]
        cnc_id, family = self._ident.get("cnc_id"), self._family()
        ctx, log = self._ctx(), self._log_path()
        self.lbl_alert.setVisible(False)
        self._vfy_undo = None
        self.txt_result.setPlainText(
            f"型 {focas_ops.kind_label(key)} を確かめています: N{it['no']:05d} {it['label'] or '-'} に、今と同じ値を書きます…")

        def work(progress):
            return focas_ops.verify_kind(client, it, cnc_id=cnc_id, backup_info=info,
                                         settings=self.settings, family=family, ctx=ctx, log_path=log)

        def ok(out):
            if out["ok"]:
                focas_ops.add_verified_kind(self.settings, family, out["key"])
                try:
                    save_settings(self.settings)
                except Exception:
                    pass
                self._rebuild_wplan()
                self.txt_result.setPlainText(
                    f"同じ値を書く確認が通りました（{out['at']}）。N{out['no']:05d} {out['label'] or '-'} に"
                    f"今と同じ値 {out['value']} を書いて、読み戻せました。アラームも増えていません。\n"
                    f"型 {focas_ops.kind_label(out['key'])} を、この機種で『確認済み』にしました。")
            elif out["result"] == "stale":
                self.txt_result.setPlainText(
                    f"同じ値を書く確認を止めました。機械には何も書いていません:\n{out['note']}\n"
                    f"型 {focas_ops.kind_label(out['key'])} は『確認済み』にしていません。")
            else:
                self.txt_result.setPlainText(
                    f"同じ値を書く確認が通りませんでした（{out['result']}）: {out['note']}\n"
                    f"型 {focas_ops.kind_label(out['key'])} は『確認済み』にしていません。")
                if out.get("touched"):
                    # 値が変わった（かもしれない）。大きく出して、その1件を戻すボタンを出す
                    self._vfy_undo = focas_ops.verify_undo_result(out, cnc_id)
                    name = f"N{out['no']:05d} {out['label'] or '-'}"
                    if out.get("changed"):
                        msg = (f"機械の値が変わりました。{name} の元の値は {out['original']}（いまは {out['now']}）です。"
                               "［確認した1件を元の値に戻す］を押してください。")
                    elif out.get("now") is None:
                        msg = ("機械の値が変わったかもしれません（書いたあとの値を読み戻せませんでした）。"
                               f"{name} の元の値は {out['original']} です。"
                               "［つなぎ直して今の値を読む］を押してください。今の値が元の値と違えば、そのあと戻せます。")
                    else:
                        msg = (f"機械の値が変わったかもしれません。{name} の元の値は {out['original']} です。"
                               "［確認した1件を元の値に戻す］を押してください。")
                    self.lbl_alert.setText(msg)
                    self.lbl_alert.setVisible(True)
            self._refresh_enabled()

        self._run(work, ok, self._write_failed, mode="verify")

    # --- 閉じる ------------------------------------------------------------------------------

    def _confirm_close(self):
        """書込・元に戻すの最中に閉じると言われたときの確認。続けて閉じてよければ True。"""
        if self._mode == "undo":
            title, body = ("元に戻す途中です",
                           "いま元の値に戻している途中です。\n"
                           "閉じると、いま戻している1件が終わったら止めます（残りは戻しません。"
                           "まだ書いたままの番号が機械に残ります）。\n"
                           "あとで［元に戻す（続き）］（まだ1件も戻せていなければ［書いた分を元に戻す］）で"
                           "続きを戻せます。\n\n止めますか？")
        else:
            title, body = ("書込の途中です",
                           "いま機械へ書いている途中です。\n"
                           "閉じると、いま書いている1件が終わったら止めます（残りは書きません）。\n"
                           "書いた分は元に戻せます。\n\n止めますか？")
        return QtWidgets.QMessageBox.question(
            self, title, body,
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            QtWidgets.QMessageBox.No) == QtWidgets.QMessageBox.Yes

    def _ask_close_after_stop(self, text):
        """止まったあと、結果を見せて、閉じてよいか聞く。閉じるなら True（既定は閉じずに結果を見る）。"""
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle("止めました")
        box.setIcon(QtWidgets.QMessageBox.Warning)
        box.setText(text)
        stay = box.addButton("結果を見る（閉じない）", QtWidgets.QMessageBox.RejectRole)
        box.addButton("このまま閉じる", QtWidgets.QMessageBox.AcceptRole)
        box.setDefaultButton(stay)
        box.exec()
        return box.clickedButton() is not stay

    def _request_close(self):
        """閉じてよいなら True。書込・元に戻すの最中は、確認を出して、止めるよう頼むだけにする
        （1件の途中では止めない。止まったら結果と［元に戻す］を見せてから閉じる）。"""
        if self._busy and not self._busy_quiet and self._mode in ("write", "undo"):
            if self._closing:
                self._info("書込の途中です", "いま書いている1件が終わるのを待っています。少しお待ちください")
                return False
            if not self._confirm_close():
                return False
            self._closing = True
            self._cancel = True
            self.txt_result.appendPlainText("\n止めています…（いま書いている1件が終わったら止まります）")
            self._refresh_enabled()
            return False
        return True

    def _after_stopped_for_close(self, res, refused=False, undo=False):
        """閉じると言われて止めたあと、結果が出たところで呼ぶ。
        undo=True は元に戻すの結果（書込とは件数の意味が逆: 戻せた件数 ok が多いほど良い）。"""
        if not self._closing:
            return
        self._closing = False
        if undo:
            if res is not None and getattr(res, "state", "") == "done":
                QtCore.QTimer.singleShot(0, self.reject)   # 全部戻せた。そのまま閉じる
                return
            if res is None:
                text = ("元に戻せませんでした。機械には、書いた値が残っているかもしれません。結果は画面に出しています。"
                        "\nこのまま閉じてもよいですか？")
            else:
                back = sum(1 for it in res.items if it["status"] == "ok")
                left = len(res.items) - back
                text = (f"止めました。元に戻せたのは {back} 件、まだ書いたままの番号が {left} 件あります。"
                        f"結果は画面に出しています。［{self._undo_name_after(back)}］で続きを戻せます。"
                        "\nこのまま閉じてもよいですか？")
            if self._ask_close_after_stop(text):
                QtCore.QTimer.singleShot(0, self.reject)
            return
        n = len(res.written()) if res is not None and hasattr(res, "written") else 0
        if refused or (res is not None and n == 0 and getattr(res, "state", "") in ("done", "cancelled")):
            QtCore.QTimer.singleShot(0, self.reject)      # 何も書いていない。そのまま閉じる
            return
        text = ("止めました。結果は画面に出しています。"
                + (f"機械には {n} 件が書かれています（書いた分は［書いた分を元に戻す］で戻せます）。" if n else "")
                + "\nこのまま閉じてもよいですか？")
        if self._ask_close_after_stop(text):
            QtCore.QTimer.singleShot(0, self.reject)

    def _shutdown(self):
        """閉じたら必ず切る（握ったままにしない）。書込の途中なら、いま書いている1件が終わってから止める。"""
        self._closed = True
        self._timer.stop()
        self._cancel = True
        client = self.client
        if self._job is not None and client is not None:
            if self._mode in ("write", "undo", "verify", "resolve"):
                # 1件の途中では切らない。次の1件の前で止まるのを待つ（長くかかるときだけ止める）
                self._job.wait(60000)
            if self._job is not None and self._job.isRunning():
                client.abort()
                self._job.wait(8000)
        if client is not None:
            client.close()
        self.client = None
        self._connected = False

    def closeEvent(self, event):
        if not self._request_close():
            event.ignore()
            return
        self._shutdown()
        super().closeEvent(event)

    def reject(self):
        if not self._request_close():
            return
        self._shutdown()
        super().reject()


def _focas_read_detached(client, ident):
    """PMC G0124・F0110 から取り外し中の軸。読めなければ None（人が目で確かめる）。"""
    names = (ident or {}).get("axis_names") or []
    if not names:
        return None
    try:
        g = (client.call("pmc_read", {"area": "G", "start": 124, "end": 124}) or {}).get("bytes") or [0]
        f = (client.call("pmc_read", {"area": "F", "start": 110, "end": 110}) or {}).get("bytes") or [0]
    except Exception:
        return None
    return easy_flow.detached_axes(names, g[0], f[0])


class FocasProgramSendDialog(QtWidgets.QDialog):
    """測定プログラムを機械へ直接書く（FOCAS）。測定プログラム作成画面の「機械へ送信」→ 送り方「機械へ直接（FOCAS）」から開く。

    流れ（上から順に）: ① 機械につなぐ → 控え（機械のプログラム一覧ごと）を自動で取る → ［確認して書く…］
    → 確認の窓（機械の名前・号機・プログラム番号・上書きの有無）→［この内容を機械に書く］（人が承認したときだけ書く）
    → 書いたあと機械から読み戻して、送った内容と照合する。
    機械に同じ番号があれば、黙って上書きしない（確認の窓に出す）。運転中・非常停止中・許していないアラーム中は書かない。
    ダイアログを作っただけではヘルパー（機械と話す小さなプログラム）を起動しない。起動は「つなぐ」を押したとき。
    書く中身は fanuc.nc_bytes() の出力のまま（1バイトも変えない）。
    """

    sent = QtCore.Signal(object)          # 送り終わった（かんたん作成の段④が結果を行ごとに出すため）
    inspected = QtCore.Signal(object)     # 機械の中を読んで確かめた {番号: new/same/differs/unknown}

    def __init__(self, parent, settings, nc, eob, *, machine="", client_factory=None, auto=False,
                 wizard=False, auto_connect=False):
        """wizard=True はかんたん作成の段④の中に入れる形。人が押すのは「送る」1回だけ（確認の窓は出さない）。
        同じ番号が機械にあれば書かずに飛ばし（「もうあります」）、上書きは set_job の overwrite_fn が
        返した番号だけ。auto_connect=True は、画面が出たとき自動でつなぐ（つないだら控えも自動）。"""
        super().__init__(parent)
        self._wizard = bool(wizard)
        self._auto_connect = bool(auto_connect)
        self._auto_connect_done = False
        self._overwrite_fn = None
        self._groups = []                  # 必ずセットで送る番号の組（本体とサブ）
        self.settings = settings
        self._nc = bytes(nc or b"")
        self._eob = eob or fanuc.DEFAULT_EOB
        self._auto = bool(auto)
        self._client_factory = client_factory
        self._machine = str(machine or "")
        self.client = None
        self._job = None
        self._busy = False
        self._closed = False
        self._connected = False
        self._ident = None
        self._status = None
        self._alarms = []
        self._backup = None
        self._controllers = []
        self._on_ok = None
        self._on_err = None
        self._result = None
        self._detached = None              # 操作盤で取り外し中の軸（None=読めていない）
        self.setWindowTitle("測定プログラムを機械へ直接書く（FOCAS）")
        fit_to_screen(self, 760, 620)
        v = QtWidgets.QVBoxLayout(self)
        try:
            self._programs = focas_ops.split_programs(self._nc, self._eob)
        except focas_ops.ProgramSplitError as e:
            self._programs = []
            self._split_err = str(e)
        else:
            self._split_err = ""
        names = "・".join(f"O{p['number']}" for p in self._programs) or "（読み取れません）"
        lead = QtWidgets.QLabel(
            "<b>FOCAS</b>（フォーカス）は、PC から機械（制御装置）をネットワークで直接読み書きする FANUC の仕組みです。"
            "この画面は、作った測定プログラムを機械のメモリへ直接書きます。<br>"
            "<b>① 機械につなぐ → ② 確認して書く の順に進めてください。</b>"
            "書く前に機械のプログラム一覧ごと控え（バックアップ）を取り、書いたあと読み戻して確かめます。"
            "<b>起動（スタート）は機械側で押してください。</b>")
        lead.setWordWrap(True)
        lead.setTextFormat(QtCore.Qt.RichText)
        self.lbl_lead = lead
        v.addWidget(lead)
        self.lbl_programs = QtWidgets.QLabel(
            f"書くプログラム: {names}（{len(self._nc)} バイト・区切りは実機と同じ形で、1バイトも変えません）"
            + (f"<br><span style='color:#b91c1c'>{self._split_err}</span>" if self._split_err else ""))
        self.lbl_programs.setTextFormat(QtCore.Qt.RichText)
        self.lbl_programs.setWordWrap(True)
        v.addWidget(self.lbl_programs)
        if self._wizard:                    # 説明と一覧は、かんたん作成の段④の側に出す
            lead.setVisible(False)
            self.lbl_programs.setVisible(False)

        box = QtWidgets.QGroupBox("① 機械につなぐ")
        bf = QtWidgets.QFormLayout(box)
        self.e_host = QtWidgets.QLineEdit(str(settings.get("focas_host", "192.168.1.1")))
        self.e_host.setPlaceholderText("機械の IP アドレス（例 192.168.1.1）")
        self.sp_port = QtWidgets.QSpinBox()
        self.sp_port.setRange(1, 65535)
        self.sp_port.setValue(int(settings.get("focas_port", 8193)))
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.e_host, 1)
        row.addWidget(QtWidgets.QLabel("ポート番号"))
        row.addWidget(self.sp_port)
        bf.addRow("機械の IP アドレス", row)
        self.cmb_unit = QtWidgets.QComboBox()
        self.cmb_unit.addItem("（号機を決めない）", "")
        self.cmb_unit.setToolTip("号機番号は機械から読めません。号機マスタの候補から、人が選びます（アプリが勝手には決めません）")
        self.cmb_unit.activated.connect(self._unit_chosen)
        bf.addRow("号機（記録に残ります）", self.cmb_unit)
        brow = QtWidgets.QHBoxLayout()
        self.b_connect = QtWidgets.QPushButton("つなぐ")
        self.b_connect.setObjectName("primary")
        self.b_connect.clicked.connect(self.connect_machine)
        self.b_disconnect = QtWidgets.QPushButton("切る")
        self.b_disconnect.clicked.connect(self.disconnect_machine)
        self.lbl_state = QtWidgets.QLabel("つながっていません")
        self.lbl_state.setWordWrap(True)
        brow.addWidget(self.b_connect)
        brow.addWidget(self.b_disconnect)
        brow.addWidget(self.lbl_state, 1)
        bf.addRow(hscroll_buttons(brow))
        self.lbl_estop = QtWidgets.QLabel("")
        self.lbl_estop.setWordWrap(True)
        self.lbl_estop.setStyleSheet(
            "background:#fee2e2; color:#991b1b; font-weight:bold; padding:6px; border:1px solid #b91c1c;")
        self.lbl_estop.setVisible(False)
        bf.addRow(self.lbl_estop)
        self.lbl_status = QtWidgets.QLabel("")
        self.lbl_status.setWordWrap(True)
        bf.addRow(self.lbl_status)
        v.addWidget(box)

        box2 = QtWidgets.QGroupBox("② 確認して書く")
        f2 = QtWidgets.QVBoxLayout(box2)
        self.lbl_backup = QtWidgets.QLabel("控え: まだ取っていません（つなぐと自動で取ります。機械は読むだけです）")
        self.lbl_backup.setWordWrap(True)
        f2.addWidget(self.lbl_backup)
        self.bar = QtWidgets.QProgressBar()
        self.bar.setRange(0, 1)
        self.bar.setValue(0)
        f2.addWidget(self.bar)
        self.b_write = QtWidgets.QPushButton("送る" if self._wizard else "確認して書く…")
        self.b_write.setObjectName("primary")
        self.b_write.clicked.connect(self.start_check)
        self.b_cleanup = QtWidgets.QPushButton("古いプログラムを片付ける…")
        self.b_cleanup.setToolTip("前にこのアプリが作った測定プログラムで、いま送る番号ではないものを消します"
                                  "（選んで確かめたものだけ。手で作ったものは出しません）")
        self.b_cleanup.clicked.connect(self.open_cleanup)
        self.b_cleanup.setVisible(self._wizard)
        f2.addWidget(hscroll_buttons(self._row(self.b_write, self.b_cleanup)))
        self.txt_result = QtWidgets.QPlainTextEdit()
        self.txt_result.setReadOnly(True)
        self.txt_result.setPlaceholderText("書いた結果・読み戻しの照合がここに出ます")
        self.txt_result.setMinimumHeight(60)
        f2.addWidget(self.txt_result, 1)
        v.addWidget(box2, 1)

        bbx = QtWidgets.QDialogButtonBox()
        bbx.addButton("閉じる", QtWidgets.QDialogButtonBox.RejectRole)
        bbx.rejected.connect(self.reject)
        v.addWidget(bbx)
        if self._wizard:                    # かんたん作成の中: 「送る」を先頭に出す（下に隠れて見つからなかった）・窓の「閉じる」は二重なので出さない
            v.removeWidget(box2)
            v.insertWidget(0, box2)
            bbx.setVisible(False)
        wrap_long_labels(self)
        wrap_scrollable(self, keep_bottom=1)   # 画面の中に入れるときは、入れる側が外す（unwrap_scrollable）
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self._poll)
        self._load_controllers()
        self._refresh_enabled()

    @staticmethod
    def _row(*widgets):
        r = QtWidgets.QHBoxLayout()
        for w in widgets:
            r.addWidget(w)
        r.addStretch(1)
        return r

    def set_job(self, nc, eob, overwrite_fn=None, groups=(), inspect=True):
        """送る中身を差し替える（かんたん作成の段④で、分け方や番号を変えたとき）。機械には書かない
        （つながっていれば、機械の中を読んで確かめ直す）。"""
        self._groups = [list(g) for g in groups]
        self._nc = bytes(nc or b"")
        self._eob = eob or fanuc.DEFAULT_EOB
        self._overwrite_fn = overwrite_fn
        try:
            self._programs = focas_ops.split_programs(self._nc, self._eob)
            self._split_err = ""
        except focas_ops.ProgramSplitError as e:
            self._programs = []
            self._split_err = str(e)
        names = "・".join(f"O{p['number']}" for p in self._programs) or "（読み取れません）"
        self.lbl_programs.setText(
            f"書くプログラム: {names}（{len(self._nc)} バイト・区切りは実機と同じ形で、1バイトも変えません）"
            + (f"<br><span style='color:#b91c1c'>{self._split_err}</span>" if self._split_err else ""))
        self._refresh_enabled()
        if inspect:
            self.start_inspect()

    def leftovers(self):
        """控えから、このアプリが作った古い測定プログラム（いま送る番号以外）を探す（読むだけ）。"""
        if self._backup is None:
            return []
        return focas_ops.app_leftovers(self._backup[0], folder=self._folder(),
                                       keep=[p["number"] for p in self._programs])

    def open_cleanup(self):
        """古い測定プログラムの片付け（2026-12-05 利用者: 機械に増える一方）。消すのは人が選んで確かめたものだけ。"""
        from .prog_cleanup_ui import LeftoverDialog
        items = self.leftovers()
        if not items or not self._connected or self.client is None:
            self.txt_result.setPlainText("片付ける古いプログラムはありません（前にこのアプリが作ったものは残っていません）。")
            return
        client, folder, cnc_id = self.client, self._folder(), (self._backup[1] or {}).get("cnc_id")

        def run(chosen, done):
            ok = self._run(lambda progress: focas_ops.run_leftover_delete(
                client, chosen, approved=True, folder=folder, cnc_id=cnc_id, progress=progress),
                done, lambda e: done({"__error__": getattr(e, "message", None) or str(e)}))
            if not ok and self._busy:
                done({"__error__": "ほかの操作の途中です。少し待ってから押してください"})
        dlg = LeftoverDialog(self, items, run)
        dlg.exec()
        if dlg.results:
            self.start_inspect()

    def start_inspect(self):
        """機械の中を読んで、プログラムごとに「送ります／もう入っています／中身が違います」を確かめる（読むだけ）。"""
        if (not self._wizard or not self._connected or self.client is None or self._busy
                or not self._programs or self._backup is None):
            return
        client, nc, eob, folder = self.client, self._nc, self._eob, self._folder()

        def work(progress):
            return focas_ops.inspect_programs(client, nc, eob, folder=folder)

        self._run(work, lambda st: self.inspected.emit(st))

    def showEvent(self, event):
        super().showEvent(event)
        if self._auto_connect and not self._auto_connect_done:
            self._auto_connect_done = True
            QtCore.QTimer.singleShot(0, self._auto_connect_now)

    def _auto_connect_now(self):
        if not self._closed and not self._connected and not self._busy and self.e_host.text().strip():
            self.connect_machine()

    # --- 下請け ----------------------------------------------------------------

    def _warn(self, title, text):
        QtWidgets.QMessageBox.warning(self, title, text)

    def _load_controllers(self):
        mpath = self.settings.get("controller_master_csv", "")
        if mpath and not Path(mpath).is_absolute():
            mpath = str(app_dir() / mpath)
        try:
            self._controllers = controllers.load_controllers(mpath) if mpath else []
        except Exception:
            self._controllers = []

    def _root(self):
        return focas_backup.resolve_root({"focas_backup_dir": self.settings.get("focas_backup_dir", "")})

    def _folder(self):
        return str(self.settings.get("focas_prog_folder") or focas_ops.DEFAULT_PROG_FOLDER)

    def _ensure_client(self):
        if self.client is None:
            if self._client_factory is not None:
                self.client = self._client_factory(self.settings)
            else:
                self.client = focas_client.make_client(
                    self.settings, log_path=str(app_dir() / "focas_helper.log"))
        return self.client

    def _unit_chosen(self, _i):
        if self._auto and self._connected:
            _focas_registry_set_unit(self.settings, self._ident, self.cmb_unit.currentData() or "",
                                     self.e_host.text().strip())

    def _persist(self):
        self.settings["focas_host"] = self.e_host.text().strip()
        self.settings["focas_port"] = self.sp_port.value()
        try:
            save_settings(self.settings)
        except Exception:
            pass

    def _machine_name(self):
        i = self._ident or {}
        if not i:
            return ""
        unit = self.cmb_unit.currentData() or ""
        return (f"機種 {i.get('cnc_type')}i {i.get('mt_type')}　機械ごとの番号（CNC ID）{i.get('cnc_id') or '読めません'}"
                + (f"　号機{unit}" if unit else "　号機は決めていません"))

    def _refresh_enabled(self):
        idle = not self._busy
        self.b_connect.setEnabled(idle and not self._connected)
        self.b_disconnect.setEnabled(idle and self._connected)
        self.b_write.setEnabled(idle and self._connected and bool(self._programs)
                                and self._backup is not None and self._backup[1].get("complete") is True
                                and not self.lbl_estop.isVisible())
        if hasattr(self, "b_cleanup"):
            self.b_cleanup.setEnabled(idle and self._connected and self._backup is not None)

    # --- 別スレッドで命令する --------------------------------------------------

    def _run(self, fn, on_ok, on_err=None, quiet=False):
        if self._closed or self._busy:
            return False
        if self._job is not None:
            # 裏の読み取りの最中。結果の受け取り口を上書きすると、前の仕事の結果が今の仕事に渡る
            # （「送る」で TypeError・「書く」を押しても書かれない、が出た）。終わるのを待ってから始める。
            if not quiet:
                QtCore.QTimer.singleShot(
                    150, lambda: None if self._closed else self._run(fn, on_ok, on_err, quiet))
            return False
        self._busy = not quiet
        self._on_ok, self._on_err = on_ok, on_err
        job = _FocasJob(fn, self)
        job.finished_ok.connect(self._job_ok)
        job.failed.connect(self._job_failed)
        job.progress.connect(self._job_progress)
        self._job = job
        self._refresh_enabled()
        job.start()
        return True

    def _job_done(self):
        job, self._job = self._job, None
        if job is not None:
            job.wait(5000)
            job.deleteLater()
        self._busy = False
        self._refresh_enabled()

    @QtCore.Slot(object)
    def _job_ok(self, result):
        cb = self._on_ok
        self._job_done()
        if cb:
            cb(result)

    @QtCore.Slot(object)
    def _job_failed(self, err):
        cb = self._on_err
        self._job_done()
        self._handle_error(err)
        if cb:
            cb(err)

    @QtCore.Slot(int, int, str)
    def _job_progress(self, done, total, note):
        self.bar.setRange(0, max(1, total))
        self.bar.setValue(min(done, max(1, total)))
        self.bar.setFormat(f"{note}  %v / %m")

    def _handle_error(self, err):
        red = "color:#b91c1c; font-weight:bold;"
        if isinstance(err, focas_ops.WriteRefused):
            self.txt_result.setPlainText("書きませんでした。\n・" + "\n・".join(err.reasons))
        elif isinstance(err, focas_client.FocasError):
            self.lbl_state.setText(str(err))
            self.lbl_state.setStyleSheet(red)
            if err.kind in ("lost", "timeout", "connect", "no_python", "no_helper", "not_32bit",
                            "no_dll", "helper_old", "protocol", "not_connected", "aborted"):
                self._set_connected(False)
        elif isinstance(err, focas_backup.BackupError):
            self._warn("控えの置き場所", str(err))
        else:
            self.lbl_state.setText(f"想定外のエラー: {type(err).__name__}: {err}")
            self.lbl_state.setStyleSheet(red)

    def _set_connected(self, ok):
        self._connected = ok
        if ok:
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()
            self._status, self._alarms, self._backup = None, [], None
            self.lbl_status.setText("")
            self.lbl_estop.setVisible(False)
        self._refresh_enabled()

    # --- ① つなぐ ---------------------------------------------------------------

    def connect_machine(self):
        host = self.e_host.text().strip()
        if not host:
            self._warn("つなぐ", "機械の IP アドレスを入れてください")
            return
        self._persist()
        client = self._ensure_client()
        port, timeout = self.sp_port.value(), focas_client.connect_timeout(self.settings)
        families = dict(self.settings.get("focas_families") or {})
        self.lbl_state.setText("つないでいます…")
        self.lbl_state.setStyleSheet("")
        settings, auto = self.settings, self._auto

        def work(progress):
            h = _focas_pick_host(settings, host, port, progress, auto=auto)
            client.call("connect", {"host": h, "port": port, "timeout": timeout, "families": families})
            ident = client.call("identify")
            unit = _focas_registry_unit(settings, ident, h) if auto else ""
            return (ident, client.call("status"), client.call("alarms"), h, unit, _focas_read_detached(client, ident))

        self._run(work, self._connected_ok)

    def _connected_ok(self, res):
        ident, status, alarms, h, reg_unit = res[:5]
        self._detached = res[5] if len(res) > 5 else None
        if h and h != self.e_host.text().strip():
            self.e_host.setText(h)
            self._persist()
        old = (self._ident or {}).get("cnc_id")
        self._ident = ident
        self._set_connected(True)
        self.lbl_state.setText(f"つながりました（{self.e_host.text().strip()}:{self.sp_port.value()}）")
        self.lbl_state.setStyleSheet("color:#166534; font-weight:bold;")
        cands = focas_backup.unit_candidates(ident, self._controllers)
        self.cmb_unit.blockSignals(True)
        self.cmb_unit.clear()
        self.cmb_unit.addItem("（号機を決めない）", "")
        for u in cands:
            self.cmb_unit.addItem(f"号機{u}", u)
        if reg_unit:
            _select_unit(self.cmb_unit, reg_unit)
        self.cmb_unit.blockSignals(False)
        if old != ident.get("cnc_id"):
            self._backup = None
            self.txt_result.clear()
        self._show_state(status, alarms)
        if not ident.get("cnc_id"):
            self.lbl_state.setText("つながりました。ただし、機械ごとの番号（CNC ID）が読めないので、この機械には書きません"
                                   "（どの機械か確かめられないため）")
            self.lbl_state.setStyleSheet("color:#b91c1c; font-weight:bold;")
        elif not self.lbl_estop.isVisible():
            QtCore.QTimer.singleShot(0, self.take_backup)       # 読むだけ

    def disconnect_machine(self):
        client = self.client

        def work(progress):
            if client is not None:
                client.call("disconnect")

        def done(_):
            self._set_connected(False)
            self.lbl_state.setText("接続を切りました")
            self.lbl_state.setStyleSheet("")
        self._run(work, done)

    def _show_state(self, status, alarms):
        self._status = status
        self._alarms = (alarms or {}).get("alarms", []) if isinstance(alarms, dict) else (alarms or [])
        v = (status or {}).get("values") or {}
        t = (status or {}).get("text") or {}
        if t:
            self.lbl_status.setText(
                f"モード {t.get('aut')}／運転 {t.get('run')}／動作 {t.get('motion')}／非常停止 {t.get('emergency')}"
                "／アラーム " + ("なし" if not self._alarms else "・".join(a["code"] for a in self._alarms)))
        was_estop = self.lbl_estop.isVisible()
        self._show_estop(v)
        self._refresh_enabled()
        if was_estop and not self.lbl_estop.isVisible() and self._connected and self._backup is None \
                and not self._busy and (self._ident or {}).get("cnc_id"):
            QtCore.QTimer.singleShot(0, self.take_backup)       # 非常停止を解除したら、控えを始める（つなぎ直さなくても進む。読むだけ）

    def _show_estop(self, v):
        """つないだ直後に、機械の状態で書けない理由（非常停止・運転中・許していないアラーム）を赤で最初に出す。"""
        reasons = []
        if v.get("emergency") not in (None, 0):
            reasons.append("非常停止がかかっています。非常停止を解除して、リセットの状態にしてください。")
        try:
            st = focas_ops.writable_state(self._status, self._alarms, backup_info=None, cnc_id=None,
                                          for_params=False)
            for r in st["reasons"]:
                if r.startswith("非常停止"):
                    continue
                if r.startswith(("運転中", "軸が動いて", "許していないアラーム")):
                    reasons.append(r)
        except Exception:
            pass
        if reasons:
            self.lbl_estop.setText("今は書けません。\n" + "\n".join(reasons)
                                   + "\n（LAN ケーブルは、つないだままでかまいません）")
            self.lbl_estop.setVisible(True)
        else:
            self.lbl_estop.setText("")
            self.lbl_estop.setVisible(False)

    def _poll(self):
        client = self.client
        if self._busy or not self._connected or client is None:
            return

        def work(progress):
            return (client.call("status"), client.call("alarms"))

        self._run(work, lambda r: self._show_state(*r), quiet=True)

    # --- 控え ---------------------------------------------------------------------

    def take_backup(self):
        if not self._connected or self.client is None or self._busy:
            return
        try:
            focas_backup.check_destination(self._root(), self.settings)
        except focas_backup.BackupError as e:
            self._warn("控えの置き場所", str(e))
            return
        client, root = self.client, self._root()
        unit = self.cmb_unit.currentData() or ""
        host, port = self.e_host.text().strip(), self.sp_port.value()
        ctls = self._controllers
        self.lbl_backup.setText("控えを取っています…（機械は読むだけです。機械のプログラム一覧ごと）")
        self.lbl_backup.setStyleSheet("")

        def work(progress):
            return focas_backup.take_backup(
                client, root, self.settings, purpose="測定プログラム書込前", unit=unit, host=host,
                port=port, controllers=ctls, progress=progress)

        self._run(work, self._backup_ok, self._backup_failed)

    def _backup_ok(self, res):
        self.bar.setRange(0, 1)
        self.bar.setValue(1)
        self.bar.setFormat("終わりました")
        self._backup = (res.folder, dict(res.info, complete=bool(res.complete)))
        if res.complete:
            self.lbl_backup.setText(f"控え: 取りました（{res.folder}）")
            self.lbl_backup.setStyleSheet("color:#166534;")
            QtCore.QTimer.singleShot(0, self.start_inspect)
        else:
            self.lbl_backup.setText("控えの点検で問題が見つかりました（控えは不完全です。この控えでは書けません）:<br>・"
                                    + "<br>・".join(res.problems[:8]))
            self.lbl_backup.setTextFormat(QtCore.Qt.RichText)
            self.lbl_backup.setStyleSheet("color:#b91c1c;")
        self._refresh_enabled()

    def _backup_failed(self, err):
        self.bar.setFormat("止まりました")
        self.lbl_backup.setText(f"控えは途中で止まりました: {err}")
        self.lbl_backup.setStyleSheet("color:#b91c1c;")
        self._backup = None
        self._refresh_enabled()

    # --- ② 確認して書く ----------------------------------------------------------------

    def _confirm_text(self, chk):
        rows = []
        for r in chk["programs"]:
            if r["exists"]:
                ex = r["existing"] or {}
                rows.append(f"・{r['name']}　機械に同じ番号が<b>あります</b>（{ex.get('size', '?')} バイト・{ex.get('date', '')}）"
                            "→ <b>上書き</b>します（機械のものは消えます。消す前の中身は控えに入っています）")
            else:
                rows.append(f"・{r['name']}　機械に同じ番号は<b>ありません</b>（新しく入れます）")
        return ("<b>機械に書きます。</b><br>"
                f"機械: {self._machine_name()}（{self.e_host.text().strip()}）<br>"
                f"書き込み先: {chk['folder']}<br>" + "<br>".join(rows)
                + "<br><br>" + self.axis_safety_html()
                + "<br><br>書いたあと機械から読み戻して、送った内容と比べます。起動（スタート）は機械側で押してください。")

    def _confirm(self, chk):
        """確認の窓。人が［この内容を機械に書く］を押したときだけ True。"""
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Warning)
        box.setWindowTitle("機械に書く前の確認")
        box.setTextFormat(QtCore.Qt.RichText)
        box.setText(self._confirm_text(chk))
        b_ok = box.addButton("この内容を機械に書く", QtWidgets.QMessageBox.AcceptRole)
        b_no = box.addButton("やめる", QtWidgets.QMessageBox.RejectRole)
        box.setDefaultButton(b_no)
        box.exec()
        return box.clickedButton() is b_ok

    def start_check(self):
        """書く前の点検（読むだけ）→ 確認の窓 → 人が承認したときだけ書く。"""
        if not self._connected or self.client is None or self._backup is None:
            return
        client, folder = self.client, self._folder()
        cid = (self._ident or {}).get("cnc_id")
        info = self._backup[1]
        nc, eob = self._nc, self._eob
        self.txt_result.clear()

        def work(progress):
            return focas_ops.check_program_send(client, nc, eob, folder=folder, cnc_id=cid, backup_info=info)

        self._run(work, self._checked)

    def axes_left_on(self):
        """書くプログラムで動かさないのに、操作盤で取り外していない軸。None=機械から読めなかった。"""
        names = (self._ident or {}).get("axis_names") or []
        return easy_flow.axes_left_on(names, self._detached, easy_flow.program_axes(self._nc))

    def axis_safety_html(self):
        """確認の窓に出す、測らない軸の取り外しの1行（2軸テーブルの安全）。"""
        used = "・".join(f"{a}軸" for a in easy_flow.program_axes(self._nc)) or "（読み取れません）"
        left = self.axes_left_on()
        if left is None:
            return (f"動かす軸: <b>{used}</b>。<span style='color:#b45309'><b>軸の取り外しの状態は機械から読めません。"
                    "2軸テーブルなら、測らない方の軸を操作盤で取り外したことを目で確かめてから書いてください。</b></span>")
        if left:
            return (f"動かす軸: <b>{used}</b>。<span style='color:#b91c1c'><b>"
                    + "・".join(f"{a}軸" for a in left)
                    + " が取り外されていません。2軸テーブルなら、測らない方の軸を必ず取り外してから書いてください"
                    "（傾斜と回転を取り違えて動かすとケガをします）。</b></span>")
        return f"動かす軸: <b>{used}</b>。ほかの軸は操作盤で取り外されています（機械を読んで確かめました）。"

    def _axis_safety_ok(self, ask_unread=True):
        """2軸テーブルで測らない軸を動かすとケガになる（2026-12-05 利用者）。
        動かさない軸が外れていなければ、人が「確かめた」と押したときだけ先へ進む。"""
        used = easy_flow.program_axes(self._nc)
        left = self.axes_left_on()
        if left == [] or (left is None and not ask_unread):
            return True
        used_t = "・".join(f"{a}軸" for a in used) or "（読み取れません）"
        if left is None:
            msg = ("機械から軸の取り外しの状態が読めませんでした。<br>"
                   f"このプログラムで動かすのは <b>{used_t}</b> だけです。<br>"
                   "2軸テーブルなら、<b>測らない方の軸を操作盤で取り外した</b>ことを目で確かめてください"
                   "（傾斜と回転を取り違えて動かすとケガをします）。")
        else:
            left_t = "・".join(f"{a}軸" for a in left)
            msg = (f"<span style='color:#b91c1c'><b>{left_t} が取り外されていません（有効のまま）。</b></span><br>"
                   f"このプログラムで動かすのは <b>{used_t}</b> だけです。<br>"
                   "2軸テーブルなら、測らない方の軸を操作盤で<b>必ず取り外して</b>から書いてください"
                   "（傾斜と回転を取り違えて動かすとケガをします）。<br>"
                   "何もつながっていない軸だと確かめた場合だけ、先へ進めます。")
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Warning)
        box.setWindowTitle("測らない軸の確認")
        box.setTextFormat(QtCore.Qt.RichText)
        box.setText(msg)
        b_ok = box.addButton("確かめた（先へ進む）", QtWidgets.QMessageBox.AcceptRole)
        b_no = box.addButton("やめる", QtWidgets.QMessageBox.RejectRole)
        box.setDefaultButton(b_no)
        box.exec()
        return box.clickedButton() is b_ok

    def _range_ok(self):
        """動かす軸に範囲（1320/1321）が入っていたら、送る前に止めて人に確かめる（2026-12-12 29号機で客先の範囲のまま測りかけた）。
        控え（機械の今の全部の値）から読む。読めなければ聞かない。"""
        from . import easy_machine_in as EM
        try:
            raw = (Path(self._backup[0]) / "パラメータ.DAT").read_bytes().decode("cp932", errors="replace")
        except Exception:
            return True
        lines = []
        for a in easy_flow.program_axes(self._nc):
            if a in EM.AXES:
                plus, minus, limited = EM.axis_limits(raw, f"A{EM.AXES.index(a) + 1}")
                if limited:
                    lines.append(f"{a}軸: {minus:+g}°〜{plus:+g}°")
        if not lines:
            return True
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Warning)
        box.setWindowTitle("動かす軸の範囲")
        box.setText("動かす軸に、範囲（1320/1321）が入っています。<br><b>" + "<br>".join(lines) + "</b><br>"
                    "測る範囲がこの中に入らないと、範囲の端で機械が止まります。<br>"
                    "入らないときは、かんたん作成で「ソフトリミット：無効化する」にして書き直してください。")
        b_ok = box.addButton("範囲の中で測る（先へ進む）", QtWidgets.QMessageBox.AcceptRole)
        b_no = box.addButton("やめる", QtWidgets.QMessageBox.RejectRole)
        box.setDefaultButton(b_no)
        box.exec()
        return box.clickedButton() is b_ok

    def _checked(self, chk):
        if chk["reasons"]:
            self.txt_result.setPlainText("今は書けません。\n・" + "\n・".join(chk["reasons"]))
            return
        if self._wizard and not self._axis_safety_ok(ask_unread=False):
            self.txt_result.setPlainText("やめました（測らない軸の取り外しを確かめてから、もう一度押してください。機械には何も書いていません）")
            return
        if not self._range_ok():
            self.txt_result.setPlainText("やめました（動かす軸の範囲 1320/1321 を確かめてから、もう一度押してください。機械には何も書いていません）")
            return
        if self._wizard:                     # 「送る」を押したことが承認（確認の窓は出さない）
            self._write(chk)
            return
        if not self._confirm(chk):
            self.txt_result.setPlainText("やめました（機械には何も書いていません）")
            return
        self._write(chk)

    def _write(self, chk):
        client, folder = self.client, chk["folder"]
        cid = (self._ident or {}).get("cnc_id")
        info = self._backup[1]
        nc, eob = self._nc, self._eob
        overwrite = bool(chk["overwrite_needed"])         # 確認の窓で、上書きと分かった上で承認された
        if self._wizard:
            ow = {int(n) for n in (self._overwrite_fn() if self._overwrite_fn else ())}

            groups = [list(g) for g in self._groups]

            def work_wiz(progress):
                return focas_ops.run_programs_send(
                    client, nc, eob, approved=True, overwrite_numbers=ow, groups=groups, folder=folder,
                    cnc_id=cid, backup_info=info, progress=progress)
            self._run(work_wiz, self._written)
            return

        def work(progress):
            res = focas_ops.run_program_send(
                client, nc, eob, approved=True, overwrite=overwrite, folder=folder, cnc_id=cid,
                backup_info=info, progress=progress)
            if res["ok"]:                              # 送ったら、先頭のプログラムを機械で選ぶ（選ぶだけ。運転は始めない）
                progs = focas_ops.split_programs(nc, eob)
                focas_ops.select_after_send(client, res, progs[0]["number"] if progs else None)
            return res

        self._run(work, self._written)

    def _written(self, res):
        self._result = res
        sent_programs.record(self.settings, res, cnc_id=(self._ident or {}).get("cnc_id"), folder=res.get("folder"),
                             unit=self.cmb_unit.currentData() or "", machine=self._machine,
                             host=self.e_host.text().strip(), port=self.sp_port.value())
        if self._wizard:
            head = ("送り終わりました。" if res["ok"] else "書けていないか、読み戻しが一致しません。")
        else:
            head = ("書けました。読み戻しも一致しました。スタートは機械で押してください（プログラムは選んであるか、下の結果で確かめてください）。"
                    if res["ok"] else "書けていないか、読み戻しが一致しません。下の結果を確認してください。")
        self.txt_result.setPlainText(head + "\n" + "\n".join(focas_ops.describe_program_send(res)))
        self.bar.setFormat("終わりました")
        self.sent.emit(res)

    # --- 閉じる ------------------------------------------------------------------------

    def _shutdown(self):
        self._closed = True
        self._timer.stop()
        client = self.client
        if self._job is not None and client is not None:
            self._job.wait(60000)
            if self._job is not None and self._job.isRunning():
                client.abort()
                self._job.wait(8000)
        if client is not None:
            client.close()
        self.client = None
        self._connected = False

    def closeEvent(self, event):
        self._shutdown()
        super().closeEvent(event)

    def reject(self):
        self._shutdown()
        super().reject()


class ControllerEditDialog(QtWidgets.QDialog):
    """制御装置(号機)を手入力で登録/編集する。BASICが無い・新規購入の号機用。

    号機・CNC機種・電圧・各軸の容量を入れる。容量がある軸＝実装軸として扱う。
    アンプ型式は任意（空でOK。必要ならCSVで記入）。OKで Controller を返す。
    """

    CAPS = ["", "10A", "20A", "40A", "80A", "160A"]
    VOLT = ["", "AC200V", "AV400V"]
    YN = ["", "○", "×"]

    def __init__(self, parent, controller=None):
        super().__init__(parent)
        self.setWindowTitle("制御装置の登録／編集（手入力）")
        fit_to_screen(self, 420, 460)
        self.result_controller = None
        self.orig_unit = controller.unit if controller else ""
        v = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        self.e_unit = QtWidgets.QLineEdit(controller.unit if controller else "")
        self.e_unit.setPlaceholderText("号機（例 30）")
        form.addRow("号機", self.e_unit)
        self.e_cnc = QtWidgets.QLineEdit(controller.cnc if controller else "")
        self.e_cnc.setPlaceholderText("CNC機種（例 0i-MF）任意")
        form.addRow("CNCユニット", self.e_cnc)
        self.e_ver = QtWidgets.QLineEdit(controller.ver if controller else "")
        form.addRow("Ver（任意）", self.e_ver)
        self.cmb_volt = QtWidgets.QComboBox(); self.cmb_volt.addItems(self.VOLT)
        if controller:
            i = self.cmb_volt.findText(controller.voltage)
            self.cmb_volt.setCurrentIndex(i if i >= 0 else 0)
        self.cmb_volt.setToolTip("AC200V か AV400V を選びます。400V(HV)機なら AV400V です")
        form.addRow("制御電圧", self.cmb_volt)
        self.e_servo = QtWidgets.QLineEdit(controller.servo if controller else "")
        form.addRow("SERVO版（任意）", self.e_servo)

        # 各軸の容量（容量を入れた軸＝その号機にある軸）
        self.cmb_caps = {}
        for a in controllers.AXES:
            cmb = QtWidgets.QComboBox(); cmb.addItems(self.CAPS)
            if controller and controller.caps.get(a):
                j = cmb.findText(controller.caps[a]); cmb.setCurrentIndex(j if j >= 0 else 0)
            self.cmb_caps[a] = cmb
            form.addRow(f"{a}軸 容量", cmb)
        # アンプ型式（任意）。空のまま保存すると、前に入っていた値が消えるので、今の値を出して残す
        self.e_amps = {}
        for a in controllers.AXES:
            e = QtWidgets.QLineEdit(controller.amps.get(a, "") if controller else "")
            e.setPlaceholderText("例 A06B-6114-H206（任意）")
            self.e_amps[a] = e
            form.addRow(f"{a}軸 アンプ型式", e)
        self.cmb_bcorr = QtWidgets.QComboBox(); self.cmb_bcorr.addItems(self.YN)
        self.cmb_dd = QtWidgets.QComboBox(); self.cmb_dd.addItems(self.YN)
        for cmb, val in ((self.cmb_bcorr, controller.b_corr if controller else ""),
                         (self.cmb_dd, controller.d_drive if controller else "")):
            j = cmb.findText(val); cmb.setCurrentIndex(j if j >= 0 else 0)
        self.cmb_bcorr.setToolTip("この制御装置で -Bなめらか補正 が使えるなら ○ にします")
        self.cmb_dd.setToolTip("この制御装置が末尾 -D（-D駆動）のモーターを動かせるなら ○ にします")
        form.addRow("-Bなめらか補正", self.cmb_bcorr)
        form.addRow("-D駆動", self.cmb_dd)
        holder = QtWidgets.QWidget(); holder.setLayout(form)         # 項目が多いので、縦に収まらないときは中だけ動かす
        sc = QtWidgets.QScrollArea(); sc.setWidgetResizable(True); sc.setWidget(holder)
        sc.setFrameShape(QtWidgets.QFrame.NoFrame)
        sc.setMinimumHeight(160)
        v.addWidget(sc, 1)
        v.addWidget(QtWidgets.QLabel(
            "※ 容量を入れた軸だけ『その号機にある軸』として扱います。\n"
            "　 アンプ型式は空でかまいません（必要ならマスタCSVに書きます）。"))

        bb = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self._accept); bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def _accept(self):
        unit = self.e_unit.text().strip()
        if not unit:
            QtWidgets.QMessageBox.warning(self, "入力", "号機を入れてください")
            return
        caps = {a: self.cmb_caps[a].currentText() for a in controllers.AXES
                if self.cmb_caps[a].currentText()}
        if not caps:
            QtWidgets.QMessageBox.warning(self, "入力", "少なくとも1軸の容量を選んでください")
            return
        self.result_controller = controllers.Controller(
            unit, cnc=self.e_cnc.text().strip(), ver=self.e_ver.text().strip(),
            voltage=self.cmb_volt.currentText(), servo=self.e_servo.text().strip(),
            caps=caps, amps={a: e.text().strip() for a, e in self.e_amps.items() if e.text().strip()},
            b_corr=self.cmb_bcorr.currentText(), d_drive=self.cmb_dd.currentText())
        self.accept()


class BasicScanDialog(QtWidgets.QDialog):
    """BASICフォルダを読み、各号機の軸数・容量を自動抽出して制御装置マスタへ登録する。

    軸名はパラメータ1020、容量はパラメータ2165(アンプ最大電流AMR)から読む。電圧
    (200/400V)はBASICからは確実に出ないので空のまま（後でマスタで記入）。未登録の
    号機だけ追記し、既存行は変更しない（容量が違う号機は警告表示のみ）。
    """

    def __init__(self, parent, basic_dir, master_path):
        super().__init__(parent)
        self.setWindowTitle("BASICから制御装置を取り込む")
        fit_to_screen(self, 720, 520)
        self.master_path = master_path
        v = QtWidgets.QVBoxLayout(self)
        v.addWidget(QtWidgets.QLabel(
            "BASICから各号機の軸数・容量を自動で読み取りました（この値は正確です）。\n"
            "BASICに無い『電圧』だけ各行で選んでください（既定は200V。400V(HV)機は400Vにしてください）。\n"
            "未登録(新規)の号機にチェックを入れて「マスタへ登録」を押してください。"))
        self._scanned = controllers.scan_basic_folder(basic_dir)
        existing = controllers.load_controllers(master_path)
        self._by_unit = {c.unit: c for c, _ in self._scanned}
        diff = controllers.diff_scanned_vs_master(self._scanned, existing)

        self.tbl = QtWidgets.QTableWidget(len(diff), 6)
        self.tbl.setHorizontalHeaderLabels(
            ["登録", "号機", "軸:容量(BASIC)", "電圧", "状態", "BASIC"])
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.horizontalHeader().setStretchLastSection(True)
        self._checks = {}
        self._volts = {}
        STATUS = {"new": "新規（未登録）", "same": "登録済み（一致）",
                  "diff": "登録済み（容量が違う！要確認）"}
        for r, d in enumerate(diff):
            chk = QtWidgets.QCheckBox()
            chk.setEnabled(d["status"] == "new")
            chk.setChecked(d["status"] == "new")
            self._checks[d["unit"]] = chk
            w = QtWidgets.QWidget(); hl = QtWidgets.QHBoxLayout(w)
            hl.setContentsMargins(0, 0, 0, 0); hl.addWidget(chk); hl.setAlignment(QtCore.Qt.AlignCenter)
            self.tbl.setCellWidget(r, 0, w)
            caps = d["caps"]
            if d["status"] == "diff":
                caps += f"  （マスタ: {d['master_caps']}）"
            self.tbl.setItem(r, 1, self._ro(d["unit"]))
            self.tbl.setItem(r, 2, self._ro(caps, d["status"] == "diff"))
            # 電圧コンボ（BASICから出ないのでここで選ぶ。新規行のみ操作可、既定200V）
            cmb = QtWidgets.QComboBox(); cmb.addItems(["AC200V", "AV400V"])
            cmb.setEnabled(d["status"] == "new")
            self._volts[d["unit"]] = cmb
            self.tbl.setCellWidget(r, 3, cmb)
            self.tbl.setItem(r, 4, self._ro(STATUS.get(d["status"], d["status"]),
                                            d["status"] == "diff"))
            self.tbl.setItem(r, 5, self._ro(d["file"]))
        self.tbl.resizeColumnsToContents()
        self.tbl.horizontalHeader().setStretchLastSection(True)
        v.addWidget(self.tbl, 1)

        n_new = sum(1 for d in diff if d["status"] == "new")
        self.lbl = QtWidgets.QLabel(
            f"読み取り {len(diff)} 号機　新規 {n_new}　"
            f"差異 {sum(1 for d in diff if d['status']=='diff')}")
        v.addWidget(self.lbl)

        bb = QtWidgets.QDialogButtonBox()
        ok = bb.addButton("マスタへ登録", QtWidgets.QDialogButtonBox.AcceptRole)
        ok.setObjectName("primary")
        bb.addButton("閉じる", QtWidgets.QDialogButtonBox.RejectRole)
        ok.clicked.connect(self._register)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self._registered = False

    @staticmethod
    def _ro(text, warn=False):
        it = QtWidgets.QTableWidgetItem(text)
        it.setFlags(it.flags() & ~QtCore.Qt.ItemIsEditable)
        if warn:
            it.setForeground(QtGui.QBrush(QtGui.QColor("#dc2626")))
        return it

    def _register(self):
        add = []
        for u, c in self._checks.items():
            if c.isChecked() and c.isEnabled() and u in self._by_unit:
                ctl = self._by_unit[u]
                ctl.voltage = self._volts[u].currentText()   # BASICに無い電圧をここで付与
                add.append(ctl)
        if not add:
            QtWidgets.QMessageBox.information(self, "登録", "登録する号機（新規）が選ばれていません。")
            return
        # 既存マスタを .bak へバックアップしてから追記
        try:
            p = Path(self.master_path)
            if p.exists():
                bak = p.with_suffix(p.suffix + ".bak")
                bak.write_bytes(p.read_bytes())
            n = controllers.append_units_to_master(self.master_path, add)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "登録できませんでした", str(e))
            return
        QtWidgets.QMessageBox.information(
            self, "登録しました",
            f"{n} 号機をマスタへ登録しました（号機 {', '.join(c.unit for c in add)}）。\n"
            "軸数・容量はBASICから、電圧は選んだ値で登録しました。"
            "CNC機種名は空欄です（必要なら『編集』で記入してください）。")
        self._registered = True
        self.accept()


class MotorRulesDialog(QtWidgets.QDialog):
    """モーター型式の末尾（-D・-B など）→ 使える制御装置の規則を編集する（マスタ/モーター規則.csv）。
    行を足す・直す・消す。上の行から順に見て、最初に合った規則だけ使う。根拠が「推測」の規則は、
    機械へ書いたとき規則の結果記録（規則の結果記録.csv）に使った規則が残る。"""

    HEAD = motor_rules.FIELDS

    def __init__(self, parent, path):
        super().__init__(parent)
        self.setWindowTitle("モーター末尾の規則")
        fit_to_screen(self, 760, 420)
        self.path = path
        v = QtWidgets.QVBoxLayout(self)
        lbl_h = QtWidgets.QLabel(
            "モーター型式の末尾によって、使える制御装置を絞る規則です。上の行から順に見て、最初に合った1つだけを使います。\n"
            "末尾: D や B（-D・-B の文字）／見る列: -D駆動・-Bなめらか補正（条件 ○）または CNCユニット（条件は正規表現）／"
            "根拠: 利用者・マスタ・推測")
        lbl_h.setWordWrap(True)
        v.addWidget(lbl_h)
        self.tbl = QtWidgets.QTableWidget(0, len(self.HEAD))
        self.tbl.setHorizontalHeaderLabels(self.HEAD)
        self.tbl.horizontalHeader().setStretchLastSection(True)
        v.addWidget(self.tbl, 1)
        for r in motor_rules.load_rules(path):
            self._add_row(r)
        row = QtWidgets.QHBoxLayout()
        b_add = QtWidgets.QPushButton("行を足す"); b_add.clicked.connect(lambda: self._add_row({}))
        b_del = QtWidgets.QPushButton("選んだ行を消す"); b_del.clicked.connect(self._del_row)
        b_ok = QtWidgets.QPushButton("保存"); b_ok.clicked.connect(self._save)
        b_cl = QtWidgets.QPushButton("閉じる"); b_cl.clicked.connect(self.reject)
        for b in (b_add, b_del):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(b_ok); row.addWidget(b_cl)
        v.addLayout(row)

    def _add_row(self, r):
        i = self.tbl.rowCount()
        self.tbl.insertRow(i)
        for j, h in enumerate(self.HEAD):
            self.tbl.setItem(i, j, QtWidgets.QTableWidgetItem(r.get(h, "")))

    def _del_row(self):
        i = self.tbl.currentRow()
        if i >= 0:
            self.tbl.removeRow(i)

    def rows(self):
        out = []
        for i in range(self.tbl.rowCount()):
            out.append({h: (self.tbl.item(i, j).text() if self.tbl.item(i, j) else "").strip()
                        for j, h in enumerate(self.HEAD)})
        return [r for r in out if r["末尾"]]

    def _save(self):
        rows = self.rows()
        bad = [r["末尾"] for r in rows if r["見る列"] not in
               list(motor_rules.FLAG_COLUMNS) + list(motor_rules.TEXT_COLUMNS)]
        if bad:
            QtWidgets.QMessageBox.warning(
                self, "規則", "「見る列」は -D駆動・-Bなめらか補正・CNCユニット のどれかにしてください（" + "・".join(bad) + "）")
            return
        p = Path(self.path)
        if p.exists():
            try:
                p.with_suffix(p.suffix + ".bak").write_bytes(p.read_bytes())
            except Exception:
                pass
        motor_rules.save_rules(self.path, rows)
        self.accept()


class ControllerMasterDialog(QtWidgets.QDialog):
    """制御装置マスタ（号機の一覧）の管理。手入力で追加/編集/削除、BASICから取り込み。

    マスタ＝最初に画像で渡された『制御装置一覧表』のデジタル版。ここに無い号機は
    かんたん作成の候補に出ないので、無い号機はここで登録する。
    """

    COLS = ["号機", "CNC", "電圧", "容量", "軸数", "-Bなめらか補正", "-D駆動"]

    def __init__(self, parent, master_path, basic_dir="", settings=None):
        super().__init__(parent)
        self.setWindowTitle("制御装置マスタ（登録・編集）")
        fit_to_screen(self, 640, 520)
        self.master_path = master_path
        self.basic_dir = basic_dir
        self.settings = settings if settings is not None else {}
        v = QtWidgets.QVBoxLayout(self)
        lbl_head = QtWidgets.QLabel(
            "登録済みの制御装置(号機)一覧です。無い号機は「手入力で追加」または"
            "「BASICから取り込む」で登録してください（かんたん作成の候補になります）。")
        lbl_head.setWordWrap(True)
        v.addWidget(lbl_head)
        self.tbl = QtWidgets.QTableWidget(0, len(self.COLS))
        self.tbl.setHorizontalHeaderLabels(self.COLS)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.tbl.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.tbl.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tbl.horizontalHeader().setStretchLastSection(True)
        self.tbl.doubleClicked.connect(self.edit)
        v.addWidget(self.tbl, 1)
        self.lbl = QtWidgets.QLabel("")
        self.lbl.setWordWrap(True)
        v.addWidget(self.lbl)

        row = QtWidgets.QHBoxLayout()
        for label, slot, tip in (
            ("手入力で追加…", self.add, "号機・電圧・各軸容量を入れて登録します"),
            ("編集…", self.edit, "選択した号機を編集します"),
            ("削除", self.delete, "選択した号機を削除します"),
        ):
            b = QtWidgets.QPushButton(label); b.setToolTip(tip); b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        row = QtWidgets.QHBoxLayout()            # 字を大きくしても窓に収まるよう段を分ける
        for label, slot, tip in (
            ("BASICから取り込む…", self.import_basic, "BASICフォルダから軸数・容量を自動で登録します"),
            ("Webから取り込む…", self.import_web,
             "product-inspection（Webアプリ/Firestore）の制御装置データを取り込みます"),
        ):
            b = QtWidgets.QPushButton(label); b.setToolTip(tip); b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        row = QtWidgets.QHBoxLayout()            # 2段目: モーターの表（号機の表とは別のファイル）
        for label, slot, tip in (
            ("モーターのアンプ容量…", self.edit_motor_caps,
             "モーターの番号(2020)ごとのアンプ容量の表（根拠つき）を見たり、直したり、足したりできます"),
            ("モーター末尾の規則…", self.edit_rules,
             "モーター型式の末尾（-D・-B など）と、使える制御装置の対応を編集します"),
        ):
            b = QtWidgets.QPushButton(label); b.setToolTip(tip); b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch(1)
        b_close = QtWidgets.QPushButton("閉じる"); b_close.clicked.connect(self.accept)
        row.addWidget(b_close)
        v.addLayout(row)
        self.reload()

    def reload(self):
        self._ctls = controllers.load_controllers(self.master_path)
        self.tbl.setRowCount(len(self._ctls))
        for r, c in enumerate(self._ctls):
            vals = [c.unit, c.cnc, c.voltage, c.caps_text(), str(len(c.axes())), c.b_corr, c.d_drive]
            for col, t in enumerate(vals):
                it = QtWidgets.QTableWidgetItem(t)
                it.setFlags(it.flags() & ~QtCore.Qt.ItemIsEditable)
                self.tbl.setItem(r, col, it)
        self.tbl.resizeColumnsToContents()
        self.tbl.horizontalHeader().setStretchLastSection(True)
        self.lbl.setText(f"{len(self._ctls)} 号機　{self.master_path}")

    def _selected(self):
        r = self.tbl.currentRow()
        return self._ctls[r] if 0 <= r < len(self._ctls) else None

    def _backup(self):
        p = Path(self.master_path)
        if p.exists():
            try:
                p.with_suffix(p.suffix + ".bak").write_bytes(p.read_bytes())
            except Exception:
                pass

    def add(self):
        dlg = ControllerEditDialog(self)
        if dlg.exec() and dlg.result_controller:
            ctl = dlg.result_controller
            if any(c.unit == ctl.unit for c in self._ctls):
                if QtWidgets.QMessageBox.question(
                        self, "確認", f"号機 {ctl.unit} は既にあります。上書きしますか？"
                ) != QtWidgets.QMessageBox.Yes:
                    return
            self._backup()
            controllers.upsert_controller(self.master_path, ctl)
            self.reload()

    def edit(self):
        sel = self._selected()
        if not sel:
            QtWidgets.QMessageBox.warning(self, "編集", "号機を選んでください")
            return
        dlg = ControllerEditDialog(self, controller=sel)
        if dlg.exec() and dlg.result_controller:
            ctl = dlg.result_controller
            self._backup()
            # 号機番号を変えた場合は旧番号を削除してから登録
            if dlg.orig_unit and dlg.orig_unit != ctl.unit:
                controllers.delete_controller(self.master_path, dlg.orig_unit)
            controllers.upsert_controller(self.master_path, ctl)
            self.reload()

    def delete(self):
        sel = self._selected()
        if not sel:
            QtWidgets.QMessageBox.warning(self, "削除", "号機を選んでください")
            return
        if QtWidgets.QMessageBox.question(
                self, "削除の確認", f"号機 {sel.unit} を削除しますか？"
        ) != QtWidgets.QMessageBox.Yes:
            return
        self._backup()
        controllers.delete_controller(self.master_path, sel.unit)
        self.reload()

    def edit_motor_caps(self):
        from . import motor_capacity_ui
        motor_capacity_ui.open_editor(self, path=_motor_table_path(self.settings))

    def edit_rules(self):
        rpath = self.settings.get("motor_rules_csv", "マスタ/モーター規則.csv")
        if rpath and not Path(rpath).is_absolute():
            rpath = str(app_dir() / rpath)
        MotorRulesDialog(self, rpath).exec()

    def import_basic(self):
        if not self.basic_dir or not Path(self.basic_dir).is_dir():
            QtWidgets.QMessageBox.warning(
                self, "BASIC取り込み", "BASICの場所が未設定です（詳細設定で指定してください）。")
            return
        BasicScanDialog(self, self.basic_dir, self.master_path).exec()
        self.reload()

    def import_web(self):
        WebControllerImportDialog(self, self.settings, self.master_path,
                                  backup=self._backup).exec()
        self.reload()


class WebControllerImportDialog(QtWidgets.QDialog):
    """product-inspection（Firestore）の制御装置データを制御装置マスタへ取り込む。

    データベースの公開データ配下からコレクションを選び（どれに制御装置情報が入って
    いるか画面で選べる）、ドキュメントを読み、フィールド名を賢く突き合わせて号機・
    容量・アンプ・電圧・CNC に写す。写せなかったフィールド名も出すので、実データを
    見ながら別名を足せる（＝コードを見なくても構造が分かる）。通信は Firestore REST。
    """

    def __init__(self, parent, settings, master_path, backup=None):
        super().__init__(parent)
        self.settings = settings or {}
        self.master_path = master_path
        self._backup = backup
        self._ctls = []
        self.setWindowTitle("Webから制御装置を取り込む（product-inspection）")
        fit_to_screen(self, 760, 620)
        v = QtWidgets.QVBoxLayout(self)

        self.sync = make_web_sync(self.settings)     # 社内サーバー or Firebase（webapp_backend）
        if not self.sync.configured():
            v.addWidget(QtWidgets.QLabel(
                "Web連携が未設定です。設定（webapp_api_key / webapp_project_id /\n"
                "webapp_data_id）を入れてから使ってください。"))
            b = QtWidgets.QPushButton("閉じる"); b.clicked.connect(self.reject)
            v.addWidget(b)
            return

        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("コレクション"))
        self.cmb = QtWidgets.QComboBox(); self.cmb.setMinimumWidth(240)
        self.cmb.setEditable(True)   # 一覧に出なくても手入力で指定できる
        top.addWidget(self.cmb, 1)
        b_list = QtWidgets.QPushButton("一覧を取得")
        b_list.clicked.connect(self.fetch_collections)
        b_load = QtWidgets.QPushButton("読み込み")
        b_load.clicked.connect(self.load_docs)
        top.addWidget(b_list); top.addWidget(b_load)
        v.addLayout(top)

        self.tbl = QtWidgets.QTableWidget(0, 5)
        self.tbl.setHorizontalHeaderLabels(["号機", "CNC", "電圧", "容量", "軸数"])
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tbl.horizontalHeader().setStretchLastSection(True)
        v.addWidget(self.tbl, 2)

        self.note = QtWidgets.QLabel(""); self.note.setWordWrap(True)
        v.addWidget(self.note)
        self.raw = QtWidgets.QPlainTextEdit(); self.raw.setReadOnly(True)
        self.raw.setMaximumHeight(120)
        self.raw.setStyleSheet("font-family: monospace; font-size:8pt;")
        v.addWidget(self.raw)

        row = QtWidgets.QHBoxLayout()
        self.b_import = QtWidgets.QPushButton("制御装置マスタへ取り込み")
        self.b_import.setEnabled(False)
        self.b_import.clicked.connect(self.do_import)
        b_close = QtWidgets.QPushButton("閉じる"); b_close.clicked.connect(self.accept)
        row.addStretch(1); row.addWidget(self.b_import); row.addWidget(b_close)
        v.addLayout(row)

        # 前回のコレクション名を復元（制御装置用に別キーで覚える）
        last = str(self.settings.get("webapp_controllers_collection") or "")
        if last:
            self.cmb.setEditText(last)
        QtCore.QTimer.singleShot(0, self.fetch_collections)

    def _busy(self, on):
        if on:
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        else:
            QtWidgets.QApplication.restoreOverrideCursor()

    def fetch_collections(self):
        self._busy(True)
        try:
            ids = self.sync.list_collection_ids()
        except Exception as e:
            self._busy(False)
            self.note.setText(f"コレクション一覧を取得できませんでした: {e}")
            return
        self._busy(False)
        cur = self.cmb.currentText()
        self.cmb.clear()
        self.cmb.addItems(ids)
        if cur:
            self.cmb.setEditText(cur)
        # 制御装置っぽい名前があれば選んでおく
        for i, name in enumerate(ids):
            if any(k in name.lower() for k in ("control", "seigyo", "machine", "unit",
                                               "制御", "号機")):
                self.cmb.setCurrentIndex(i); break
        self.note.setText(f"コレクション {len(ids)} 件。制御装置が入っているものを選んで「読み込み」を押してください。")

    def load_docs(self):
        col = self.cmb.currentText().strip()
        if not col:
            self.note.setText("コレクション名を選んでください")
            return
        self._busy(True)
        try:
            docs = self.sync.list_documents(col)
        except Exception as e:
            self._busy(False)
            self.note.setText(f"読み込めませんでした: {e}")
            return
        self._busy(False)
        self._ctls, unmapped = controller_import.map_controllers(docs)
        self.tbl.setRowCount(len(self._ctls))
        for r, c in enumerate(self._ctls):
            vals = [c.unit, c.cnc, c.voltage, c.caps_text(), str(len(c.axes()))]
            for col_i, t in enumerate(vals):
                self.tbl.setItem(r, col_i, QtWidgets.QTableWidgetItem(t))
        self.tbl.resizeColumnsToContents()
        self.tbl.horizontalHeader().setStretchLastSection(True)
        self.b_import.setEnabled(bool(self._ctls))
        msg = f"{len(docs)} 件を読み込み、{len(self._ctls)} 号機に変換しました。"
        if unmapped:
            msg += "　未対応フィールド（マスタに写せなかった項目）: " + "、".join(unmapped[:20])
        self.note.setText(msg)
        # 先頭ドキュメントの生フィールドを見せる（構造確認用）
        if docs:
            import json as _json
            self.raw.setPlainText("先頭の1件の中身:\n" +
                                  _json.dumps(docs[0][1], ensure_ascii=False, indent=1))
        # 選んだコレクション名を覚える
        self.settings["webapp_controllers_collection"] = col
        try:
            save_settings(self.settings)
        except Exception:
            pass

    def do_import(self):
        if not self._ctls:
            return
        skipped = [c for c in self._ctls if not c.axes()]
        target = [c for c in self._ctls if c.axes()]
        if not target:
            QtWidgets.QMessageBox.warning(
                self, "取り込み",
                "軸容量が読めた号機がありません。フィールド名の対応が合っていない可能性が"
                "あります（下の『未対応フィールド』を、このアプリの担当者に"
                "伝えてください）。")
            return
        if QtWidgets.QMessageBox.question(
                self, "取り込みの確認",
                f"{len(target)} 号機を制御装置マスタへ取り込みます"
                f"（同じ号機は上書き）。よろしいですか？"
                + (f"\n※軸容量が空の {len(skipped)} 件は取り込みません。" if skipped else "")
        ) != QtWidgets.QMessageBox.Yes:
            return
        if self._backup:
            self._backup()
        added = updated = 0
        for c in target:
            try:
                result = controllers.upsert_controller(self.master_path, c)
                if result == "added":
                    added += 1
                else:
                    updated += 1
            except Exception:
                pass
        self.note.setText(f"取り込みました: 追加 {added} 件 / 更新 {updated} 件")
        QtWidgets.QMessageBox.information(
            self, "取り込み完了", f"追加 {added} 件 / 更新 {updated} 件")


class ParamViewerDialog(QtWidgets.QDialog):
    """パラメータ閲覧・比較。番地ごとの値を一覧（スクロール）、2ファイルの差分を強調、
    番号範囲(例 1000〜3000)や「差分のみ」で絞り込む。FANUC/ヘッダ+CSV両対応。
    """

    def __init__(self, parent, settings, file_a="", file_b=""):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("パラメータを見る／比較")
        fit_to_screen(self, 900, 640)
        v = QtWidgets.QVBoxLayout(self)

        form = QtWidgets.QFormLayout()
        self.e_a = QtWidgets.QLineEdit(file_a)
        self.e_a.setPlaceholderText("ファイルA（BASIC / 製品データ / 作成した.prm）")
        form.addRow("ファイルA", self._browse_row(self.e_a))
        self.e_b = QtWidgets.QLineEdit(file_b)
        self.e_b.setPlaceholderText("ファイルB（比較する場合だけ。空＝Aだけ表示）")
        form.addRow("ファイルB（任意）", self._browse_row(self.e_b))
        v.addLayout(form)

        # 絞り込み行
        filt = QtWidgets.QHBoxLayout()
        filt.addWidget(QtWidgets.QLabel("番号"))
        self.e_lo = QtWidgets.QLineEdit(); self.e_lo.setPlaceholderText("例 1000")
        self.e_lo.setFixedWidth(80)
        self.e_hi = QtWidgets.QLineEdit(); self.e_hi.setPlaceholderText("例 3000")
        self.e_hi.setFixedWidth(80)
        filt.addWidget(self.e_lo); filt.addWidget(QtWidgets.QLabel("〜")); filt.addWidget(self.e_hi)
        for label, lo, hi in (("全部", "", ""), ("1000〜3000", "1000", "3000"),
                              ("2000番台", "2000", "2999")):
            b = QtWidgets.QPushButton(label)
            b.clicked.connect(lambda _=False, a=lo, z=hi: self._set_range(a, z))
            filt.addWidget(b)
        self.chk_diff = QtWidgets.QCheckBox("差分のみ")
        self.chk_diff.setToolTip("AとBで値が違う番号だけ表示します（Bを指定したとき）")
        self.chk_diff.stateChanged.connect(self.refresh)
        filt.addWidget(self.chk_diff)
        b_show = QtWidgets.QPushButton("表示更新")
        b_show.setObjectName("primary"); b_show.clicked.connect(self.refresh)
        filt.addWidget(b_show)
        filt.addStretch(1)
        v.addLayout(filt)
        self.e_lo.returnPressed.connect(self.refresh)
        self.e_hi.returnPressed.connect(self.refresh)
        self.e_a.editingFinished.connect(self.refresh)
        self.e_b.editingFinished.connect(self.refresh)

        self.tbl = QtWidgets.QTableWidget(0, 5)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tbl.horizontalHeader().setStretchLastSection(True)
        v.addWidget(self.tbl, 1)
        self.lbl = QtWidgets.QLabel("")
        v.addWidget(self.lbl)
        b_close = QtWidgets.QPushButton("閉じる"); b_close.clicked.connect(self.accept)
        rr = QtWidgets.QHBoxLayout(); rr.addStretch(1); rr.addWidget(b_close)
        v.addLayout(rr)
        self.refresh()

    def _browse_row(self, line):
        w = QtWidgets.QWidget(); h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0); h.addWidget(line, 1)
        b = QtWidgets.QPushButton("参照...")
        b.clicked.connect(lambda: self._browse(line))
        h.addWidget(b)
        return w

    def _browse(self, line):
        start = line.text() or self.settings.get("param_basic_dir", "") \
            or self.settings.get("param_product_dir", "")
        p, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "パラメータファイル", start,
            "パラメータ (*.prm *.PRM *.txt *.dat *.DAT);;すべて (*.*)")
        if p:
            line.setText(p); self.refresh()

    def _set_range(self, lo, hi):
        self.e_lo.setText(lo); self.e_hi.setText(hi); self.refresh()

    @staticmethod
    def _read(path):
        from pathlib import Path
        if not path or not Path(path).is_file():
            return None
        try:
            return Path(path).read_bytes().decode("cp932", errors="replace")
        except Exception:
            return None

    def refresh(self, *_):
        lo = int(self.e_lo.text()) if self.e_lo.text().strip().isdigit() else None
        hi = int(self.e_hi.text()) if self.e_hi.text().strip().isdigit() else None
        a_text = self._read(self.e_a.text().strip())
        b_text = self._read(self.e_b.text().strip())
        compare = bool(self.e_b.text().strip())
        self.chk_diff.setEnabled(compare)
        if a_text is None and not compare:
            self.tbl.setRowCount(0); self.lbl.setText("ファイルAを指定してください。")
            return
        if compare:
            rows = param_view.compare(a_text or "", b_text or "")
            rows = param_view.filter_rows(rows, lo, hi, self.chk_diff.isChecked())
            cols = ["番号", "軸", "A の値", "B の値", "説明"]
        else:
            rows = param_view.filter_rows(param_view.read_rows(a_text), lo, hi)
            cols = ["番号", "軸", "値", "説明"]
        self.tbl.setColumnCount(len(cols))
        self.tbl.setHorizontalHeaderLabels(cols)
        self.tbl.setRowCount(len(rows))
        ndiff = 0
        for r, row in enumerate(rows):
            if compare:
                differ = row.get("differ")
                ndiff += 1 if differ else 0
                cells = [row["num"], row["label"],
                         "" if row["a"] is None else row["a"],
                         "" if row["b"] is None else row["b"], row["desc"]]
            else:
                cells = [row["num"], row["label"], row["value"], row["desc"]]
                differ = False
            for c, t in enumerate(cells):
                it = QtWidgets.QTableWidgetItem(str(t))
                it.setFlags(it.flags() & ~QtCore.Qt.ItemIsEditable)
                if differ:
                    it.setBackground(QtGui.QBrush(QtGui.QColor("#fef3c7")))
                    if compare and c in (2, 3):
                        it.setForeground(QtGui.QBrush(QtGui.QColor("#dc2626")))
                self.tbl.setItem(r, c, it)
        self.tbl.resizeColumnsToContents()
        self.tbl.horizontalHeader().setStretchLastSection(True)
        rng = (f"  番号 {lo if lo is not None else '先頭'}〜{hi if hi is not None else '末尾'}"
               if (lo is not None or hi is not None) else "")
        self.lbl.setText((f"{len(rows)} 行" + rng
                          + (f"　差分 {ndiff} 件" if compare else "")))


_PROBE_ORPHANS = []          # 画面を閉じても止まりきらない読み取りスレッド（終わるまで壊さない）


class _ProbeJob(QtCore.QThread):
    """開いたとき1回だけ機械を読む（読むだけ）。結果 dict か None を done_probe で返す。"""
    done_probe = QtCore.Signal(object)

    def __init__(self, settings, factory, port_open=None):
        super().__init__()
        self._settings, self._factory, self._port_open = settings, factory, port_open
        self._client = None

    def abort(self):
        c = self._client
        if c is not None and hasattr(c, "abort"):
            try:
                c.abort()
            except Exception:
                pass

    def run(self):
        res = None
        try:
            res = wizard_probe.read_machine(
                self._settings, self._factory, port_open=self._port_open,
                on_client=lambda c: setattr(self, "_client", c))
        except Exception:
            res = None
        self.done_probe.emit(res)


class _AxisProbeJob(QtCore.QThread):
    """製品の軸を決めるため、機械の各軸の指定番号を読むだけ（書かない・控えも取らない）。"""
    done_axis = QtCore.Signal(object)

    def __init__(self, settings, factory, host, numbers, axes):
        super().__init__()
        self._a = (settings, factory, host, numbers, axes)
        self._client = None

    def abort(self):
        c = self._client
        if c is not None and hasattr(c, "abort"):
            try:
                c.abort()
            except Exception:
                pass

    def run(self):
        res = None
        try:
            st, fac, host, nums, n = self._a
            res = wizard_probe.read_axis_params(st, fac, host, nums, n,
                                                on_client=lambda c: setattr(self, "_client", c))
        except Exception:
            res = None
        self.done_axis.emit(res)


class _RegisterJob(QtCore.QThread):
    """台帳に無い機械の控え（BASIC）を読むだけで取って、号機の BASIC として登録する。機械には書かない。"""
    progress_text = QtCore.Signal(str)
    done_reg = QtCore.Signal(object)

    def __init__(self, settings, factory, host, port, unit, ctls, app_dir_):
        super().__init__()
        self._a = (settings, factory, host, port, unit, list(ctls or []), app_dir_)
        self._client = None
        self._cancel = False

    def abort(self):
        self._cancel = True
        c = self._client
        if c is not None and hasattr(c, "abort"):
            try:
                c.abort()
            except Exception:
                pass

    def run(self):
        from . import first_unit
        st, fac, host, port, unit, ctls, ad = self._a
        out, client = None, None
        try:
            client = fac(st)
            self._client = client
            res = first_unit.register_from_machine(
                st, client, unit, host=host, port=port, controllers_list=ctls, cancel=lambda: self._cancel,
                progress=lambda d, t, note: self.progress_text.emit(f"控えを取っています… {d}/{t} {note}"),
                app_dir=ad)
            out = {"ok": True, "res": res}
        except Exception as e:
            out = {"ok": False, "error": str(e) or type(e).__name__}
        finally:
            if client is not None:
                try:
                    client.close()
                except Exception:
                    pass
        self.done_reg.emit(out)


class ParamWizardDialog(QtWidgets.QDialog):
    """受注番号から かんたん作成（ガイド付き）。

    ① 受注伝票番号(Seiban)を入れて「探す」→ 傾斜(T)/回転(R)の製品データを自動で探す。
    ② 作るもの（両方／必要な方）を選ぶ → 製品データから必要容量を読み、作れる制御装置
       （号機）を絞って一覧に出す。1つ選ぶと使う軸も自動で割り当てる。
    ③ 出力先を確認して「作成」。2軸テーブルなら両軸を1ファイル(TR<Seiban>.prm)にする。
    むずかしい設定（フォルダ・CSV・手動指定）は「詳細設定…」の従来画面で行う。
    """

    _semi_ref_done = QtCore.Signal(int, object)      # 同じ型式のセミクロ実物の探索が終わった（世代, 結果）

    def __init__(self, parent, settings, *, model="", probe_machine=False, kind="", kind_table=None,
                 normal=False, chosen_kind="", which=""):
        super().__init__(parent)
        # 主画面で型式と測り方（回転分割／傾斜分割）を決めてから開いたとき、2軸の製品でも同じことを聞き直さない（2026-12-12 写真の矛盾）
        self._which_pref = which if which in ("tilt", "rotary", "both") else ""
        self._which_model = str(model or "").strip().upper()
        self.settings = settings
        self._kind = kind or ""                      # 測定の種類（モーター／駆動装置／フルクロ。""=今までどおり）
        # 通常の画面から開いたとき（normal=True）だけ、①で「今回使うもの（傾斜だけ／回転だけ／両方）」と
        # 「測定の種類（3つ）」を聞く。はじめてモードの中の部品として使うとき（False）は今までどおり（2026-12-12 利用者）
        self._normal = bool(normal)
        self._wkind = chosen_kind if chosen_kind in KR.K.KINDS else ""     # ①で選んだ測定の種類（登録が無くても選べる）
        self._kind_table = kind_table                # 種類別の表（None なら、使うときに設定の場所から読む）
        self._semi_gen = 0                          # セミクロ実物の探索の世代（古い結果は捨てる）
        self._semi_refs = {}                        # {ファイルの番号: 実物の探索結果}
        self._semi_info = {}
        self._semi_key = None
        self._semi_pending = False
        self._probe_machine = bool(probe_machine)   # 開いたとき、つながる機械を読むだけで見る（本番画面からだけ True）
        self._probe_client_factory = None           # 試験用: 偽クライアントを返す関数
        self._probe_port_open = None                # 試験用: 声かけ（ポート確認）の差し替え
        self._probe_started = False
        self._probe_job = None
        self._reg_job = None                        # 台帳に無い機械の BASIC を取って登録する（読むだけ）
        self._reg_diff = None                       # 号機のマスタ行と機械の食い違い（直せるもの）
        self._diff_lines = []                       # 赤い帯に出す食い違いの文
        self._pick_why = ""                          # 自動で決めた軸の理由（1行）
        self._unit_open = False                     # 人が［号機を変える］を押して、制御装置の一覧を開いた
        self._pick_open = False                     # 人が［変える］を押して、号機・軸の一覧を開いた
        self._auto_sel = None                       # 機械から決めて選んだ制御装置（号機, 軸の並び）
        self._axis_job = None                       # 製品の軸を決めるための読み取り（読むだけ）
        self._axis_jobs = []                        # 2軸テーブルで、製品ごとに順に読むときの全部（途中で壊さない）
        self._probe_closed = False
        self._machine_probe = None                  # {"host","unit","axes":{軸番号:{"motor_id","amr"}},...}
        self._auto_key = None                       # 自動設定をもう済ませた製品データ
        self._motor_by_user = False                 # 人がモーターの欄を触ったら、自動で上書きしない
        self._motor_id_by_user = False
        self._decided_axis = ""           # 機械から決めた（または人が選んだ）製品の軸の文字。書く先の軸はこれを使う
        # 2軸テーブル（傾斜＋回転）: 製品ごと（f["kind"]）に持つ。1製品のときは使わない
        self._decided_axes = {}           # {種別: 軸の文字}。書く先（②の割当）は、2つとも決まったらこれを使う
        self._motor_kind = {}             # {種別: "product"/"temp"}。片方だけ仮モーターのときだけ入る（空なら cmb_motor のまま）
        self._mx = None                   # 2製品の軸の決め方の途中経過（_apply_probe_multi）
        self.setWindowTitle("受注番号から かんたん作成")
        fit_to_screen(self, 1200, 620)    # 縦長を避け、横長(2カラム)で見やすく（150% の画面で横の動かし棒が出ないよう広めに）
        self._files = []          # 見つかった製品ファイル [{kind,prefix,path,name,meta,chk}]
        mpath = settings.get("controller_master_csv", "")
        if mpath and not Path(mpath).is_absolute():
            mpath = str(app_dir() / mpath)
        self._mpath = mpath
        self._controller_master_path = mpath
        self._controllers = controllers.load_controllers(mpath)
        # モーター→容量 対応表（製品データに Servo Amp Model が無いとき容量を引く）
        cpath = settings.get("motor_capacity_csv", "")
        if cpath and not Path(cpath).is_absolute():
            cpath = str(app_dir() / cpath)
        self._motor_caps = seiban_flow.load_motor_caps(cpath)
        mtpath = settings.get("motor_table_csv", "マスタ/モーター番号表.csv")
        if mtpath and not Path(mtpath).is_absolute():
            mtpath = str(app_dir() / mtpath)
        self._motor_table = seiban_flow.load_motor_table(mtpath)   # 2020 の番号 → モーター型式・容量
        # 特注パラ索引（型式で引く。再索引で更新。毎回フォルダを解析しないため）
        ipath = settings.get("param_custom_index_json", "")
        if ipath and not Path(ipath).is_absolute():
            ipath = str(app_dir() / ipath)
        self._cindex_path = ipath
        try:
            cautions.load_overrides(str(app_dir() / "マスタ" / "モーター注意.csv"))
        except Exception:                           # noqa: BLE001
            pass
        self._tk_index = tokuchu.read_index(ipath)          # 1ファイル＝1製品（段1・設計 3-1）
        self._custom_index = self._tk_index["products"]
        # パラメータDB（実機ダンプ由来などの登録済み変更点）。型式/受注番号で候補に混ぜる
        dbpath = settings.get("param_change_csv", "")
        if dbpath and not Path(dbpath).is_absolute():
            dbpath = str(app_dir() / dbpath)
        self._db_path = dbpath
        self._db_entries = nc_param.load_entries(dbpath)
        self._cand = []           # 候補 [(controller, [軸文字,...])]

        v = QtWidgets.QVBoxLayout(self)
        title = QtWidgets.QLabel("受注番号から かんたん作成")
        title.setStyleSheet("font-size:16px; font-weight:bold;")
        hrow = QtWidgets.QHBoxLayout()
        hrow.addWidget(title, 1)
        self.b_mode = QtWidgets.QPushButton("全部表示")
        self.b_mode.setToolTip("全部の項目が見える画面に切り替えます（もう一度押すと、1つずつ進む画面に戻ります）")
        self.b_mode.clicked.connect(self._toggle_mode)
        hrow.addWidget(self.b_mode)
        v.addLayout(hrow)
        self.lbl_steps = QtWidgets.QLabel("")
        self.lbl_steps.setTextFormat(QtCore.Qt.RichText)
        v.addWidget(self.lbl_steps)
        self.lbl_conn = QtWidgets.QLabel("")
        v.addWidget(self.lbl_conn)
        # つないだ機械の値が、マスタ・BASIC と違うとき（つなぐたびに見る。黙って直さない）
        self.band_diff = QtWidgets.QFrame()
        self.band_diff.setStyleSheet("QFrame{background:#fef2f2; border:1px solid #fca5a5; border-radius:4px;}"
                                     "QLabel{border:none; color:#b91c1c; font-weight:bold;}")
        bdv = QtWidgets.QVBoxLayout(self.band_diff)
        bdv.setContentsMargins(8, 6, 8, 6)
        self.lbl_fix = QtWidgets.QLabel("")
        self.lbl_fix.setWordWrap(True)
        bdv.addWidget(self.lbl_fix)
        self.b_fix = QtWidgets.QPushButton("マスタの行を、機械の値に直す")
        self.b_fix.clicked.connect(self._fix_master)
        bdv.addWidget(self.b_fix, 0, QtCore.Qt.AlignLeft)
        v.addWidget(self.band_diff)
        self.band_diff.setVisible(False)
        self.lbl_auto = QtWidgets.QLabel("")           # 機械から読んで自動で決めたことの案内
        self.lbl_auto.setWordWrap(True)
        self.lbl_auto.setStyleSheet("color:#1d4ed8;")
        self.lbl_auto.setVisible(False)
        v.addWidget(self.lbl_auto)
        self.lbl_decided = QtWidgets.QLabel("")
        self.lbl_decided.setStyleSheet("color:#475569;")
        self.lbl_decided.setWordWrap(True)
        v.addWidget(self.lbl_decided)
        flow = self.lbl_flow = QtWidgets.QLabel("① 受注番号で探す → ② 号機を選ぶ → ③ 作成。"
                                "（特注/DD・登録(DB)は『型式で探す』でも出ます）")
        flow.setStyleSheet("color:#475569;")
        v.addWidget(flow)
        # 「次にやること」を常に表示（初心者でも迷わないライブガイド）
        self.lbl_guide = QtWidgets.QLabel("")
        self.lbl_guide.setWordWrap(True)
        v.addWidget(self.lbl_guide)

        # --- 場所（最初に一度だけ。設定済みなら折りたためる） ---
        box0 = self.box0 = QtWidgets.QGroupBox("場所（共有サーバー・最初に一度だけ／クリックで開閉）")
        box0.setCheckable(True)
        b0v = QtWidgets.QVBoxLayout(box0)
        inner0 = QtWidgets.QWidget(); b0v.addWidget(inner0)
        box0.toggled.connect(inner0.setVisible)
        f0 = QtWidgets.QFormLayout(inner0)
        self.e_pdir = QtWidgets.QLineEdit(str(settings.get("param_product_dir", "")))
        self.e_pdir.setPlaceholderText(r"製品データ(R/T〇〇.prm)を置くフォルダ")
        self.e_pdir.editingFinished.connect(self._save_dirs)
        f0.addRow("製品データの場所", self._dir_row(self.e_pdir, "param_product_dir"))
        self.e_bdir = QtWidgets.QLineEdit(str(settings.get("param_basic_dir", "")))
        self.e_bdir.setPlaceholderText(r"BASIC(F〇〇BASIC)を置くフォルダ")
        self.e_bdir.editingFinished.connect(self._save_dirs)
        f0.addRow("BASICの場所", self._dir_row(self.e_bdir, "param_basic_dir"))
        crow = QtWidgets.QWidget(); ch = QtWidgets.QHBoxLayout(crow)
        ch.setContentsMargins(0, 0, 0, 0)
        self.e_cdir = QtWidgets.QLineEdit(str(settings.get("param_custom_dir", "")))
        self.e_cdir.setPlaceholderText(r"特注パラ(Excel)の場所（MKPRMで作れない製品・DDなど。任意）")
        self.e_cdir.editingFinished.connect(self._save_dirs)
        ch.addWidget(self.e_cdir, 1)
        b_cb = QtWidgets.QPushButton("参照..."); b_cb.clicked.connect(
            lambda: self._browse_dir(self.e_cdir, "param_custom_dir"))
        ch.addWidget(b_cb)
        b_reidx = QtWidgets.QPushButton("索引を更新")
        b_reidx.setToolTip("特注パラ(Excel)を全件読み込んで索引に登録します。フォルダの中身が変わったときに押してください（少し時間がかかります）")
        b_reidx.clicked.connect(self._reindex_custom)
        ch.addWidget(b_reidx)
        f0.addRow("特注パラの場所", crow)
        self.lbl_cidx = QtWidgets.QLabel("")
        self.lbl_cidx.setStyleSheet("color:#6b7280; font-size:11px;")
        self.lbl_cidx.setWordWrap(True)
        f0.addRow("", self.lbl_cidx)
        # 製品データ・BASIC が両方設定済みなら畳んでおく（日常は①②③に集中）
        _set = bool(self.e_pdir.text().strip()) and bool(self.e_bdir.text().strip())
        box0.setChecked(not _set)
        inner0.setVisible(not _set)
        v.addWidget(box0)

        # 横長レイアウト: 場所(上・全幅) の下を 左(検索＋結果) / 右(制御装置＋出力) に分割
        mid = QtWidgets.QHBoxLayout()
        col_left = QtWidgets.QVBoxLayout()
        col_right = QtWidgets.QVBoxLayout()
        mid.addLayout(col_left, 3)
        mid.addLayout(col_right, 2)
        self._mid = mid
        v.addLayout(mid, 1)

        # --- ① 受注伝票番号 ---
        box1 = self.box1 = QtWidgets.QGroupBox("① 受注伝票番号を入れて「探す」")
        f1 = QtWidgets.QVBoxLayout(box1)
        srow = QtWidgets.QHBoxLayout()
        self.e_seiban = QtWidgets.QLineEdit()
        self.e_seiban.setPlaceholderText("受注伝票番号（例 50013078）。伝票番号が無い在庫品は型式（例 TWA-160）")
        self.e_seiban.returnPressed.connect(self.search)
        b_search = QtWidgets.QPushButton("探す")
        b_search.setObjectName("primary"); b_search.clicked.connect(self.search)
        srow.addWidget(QtWidgets.QLabel("受注伝票番号")); srow.addWidget(self.e_seiban, 1)
        srow.addWidget(b_search)
        f1.addLayout(srow)
        # 型式でも探せる（特注パラ＝製番が無いので型式で引く）
        mrow = QtWidgets.QHBoxLayout()
        self.e_model = QtWidgets.QLineEdit()
        self.e_model.setPlaceholderText("伝票番号が無いとき（修理品など）: 型式で製品データ・特注パラを探す（例 RTV-231）")
        self.e_model.returnPressed.connect(self.search_by_model)
        b_msearch = QtWidgets.QPushButton("型式で探す")
        b_msearch.clicked.connect(self.search_by_model)
        mrow.addWidget(QtWidgets.QLabel("型式")); mrow.addWidget(self.e_model, 1)
        mrow.addWidget(b_msearch)
        f1.addLayout(mrow)
        self.found_box = QtWidgets.QWidget()
        self.found_lay = QtWidgets.QVBoxLayout(self.found_box)
        self.found_lay.setContentsMargins(0, 0, 0, 0)
        self.found_lay.setAlignment(QtCore.Qt.AlignTop)       # 見つかった製品は上から並べる（下寄せにしない）
        self.lbl_found = QtWidgets.QLabel("製品データの場所から、傾斜(T)・回転(R)を探します。")
        self.lbl_found.setStyleSheet("color:#6b7280;")
        self.found_lay.addWidget(self.lbl_found)
        # 結果一覧は件数が多いとき用にスクロール（左カラムが縦に伸びすぎないように）
        self.found_scroll = QtWidgets.QScrollArea()
        self.found_scroll.setWidgetResizable(True)
        self.found_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.found_scroll.setWidget(self.found_box)
        f1.addWidget(self.found_scroll, 1)
        f1.addStretch(0)                    # かんたん表示: 余った高さは下へ（欄と欄の間が大きく空いた）
        self._f1 = f1
        col_left.addWidget(box1, 1)
        self._build_use_box(col_left)
        self.box_motor = QtWidgets.QGroupBox("機械に付いているモーターは？")
        self.fm = QtWidgets.QFormLayout(self.box_motor)
        col_left.addWidget(self.box_motor)

        # --- ② 制御装置 ---
        box2 = self.box2 = QtWidgets.QGroupBox("② 使える制御装置（号機）を選ぶ")
        f2 = QtWidgets.QFormLayout(box2)
        self.cmb_cap = QtWidgets.QComboBox()
        self.cmb_cap.addItem("（自動：製品データから判定）", "")
        for c in controllers.all_capacities(self._controllers):
            self.cmb_cap.addItem(c, c)
        self.cmb_cap.setToolTip("製品データから容量を自動判定します。判定できないときだけ手で選んでください")
        self.cmb_cap.currentIndexChanged.connect(self._update_candidates)
        f2.addRow("必要容量", self.cmb_cap)
        self.lbl_need = QtWidgets.QLabel("")
        self.lbl_need.setWordWrap(True)
        self.lbl_need.setObjectName("need")                  # 名前で色を当てる: そのまま当てると吹き出し（外した理由）も青字になり、濃い地で読めない
        self.lbl_need.setStyleSheet("QLabel#need{color:#1d4ed8;}")
        f2.addRow("選択 → 必要軸", self.lbl_need)
        self.row_pick = QtWidgets.QWidget()
        hpk = QtWidgets.QHBoxLayout(self.row_pick)
        hpk.setContentsMargins(0, 0, 0, 0)
        self.lbl_pick = QtWidgets.QLabel("")
        self.lbl_pick.setWordWrap(True)
        self.lbl_pick.setStyleSheet("font-weight:bold; color:#1d4ed8;")
        hpk.addWidget(self.lbl_pick, 1)
        self.b_change = QtWidgets.QPushButton("変える")
        self.b_change.setToolTip("同じ容量の軸だけの一覧を出します（軸の状態が悪いときなど）")
        self.b_change.clicked.connect(self._open_pick)
        hpk.addWidget(self.b_change)
        self.b_change_unit = QtWidgets.QPushButton("号機を変える")
        self.b_change_unit.clicked.connect(self._open_unit)
        hpk.addWidget(self.b_change_unit)
        f2.addRow("使う機械・軸", self.row_pick)
        self._f2 = f2
        self.cmb_ctrl = QtWidgets.QComboBox()
        self.cmb_ctrl.setToolTip("製品の必要容量を満たす制御装置だけ出します。選ぶと、使う軸を自動で割り当てます。"
                                 "傾斜＋回転を両方選ぶと2軸とも載る号機、片方なら1軸でよい号機が出ます")
        self.cmb_ctrl.currentIndexChanged.connect(self._on_ctrl_changed)
        self.cmb_ctrl.activated.connect(self._remember_ctrl)        # 人が選んだ号機は覚える（次に開いたとき初めから選ぶ）
        f2.addRow("制御装置", self.cmb_ctrl)
        self.lbl_assign = QtWidgets.QLabel("")
        self.lbl_assign.setWordWrap(True)
        self.lbl_assign.setStyleSheet("color:#374151;")
        f2.addRow("軸の割当", self.lbl_assign)
        b_scan = QtWidgets.QPushButton("制御装置マスタ（登録/編集）…")
        b_scan.setToolTip("号機の一覧を管理します。手入力で追加・編集・削除ができます。BASICから自動で取り込むこともできます")
        b_scan.clicked.connect(self._scan_basics)
        f2.addRow("", b_scan)
        col_right.addWidget(box2)

        # --- 台帳に無い機械の登録（機械から BASIC を取る。人が押したときだけ） ---
        self.box_reg = QtWidgets.QGroupBox("この機械は台帳にありません")
        rv = QtWidgets.QVBoxLayout(self.box_reg)
        self.lbl_reg = QtWidgets.QLabel("")
        self.lbl_reg.setWordWrap(True)
        rv.addWidget(self.lbl_reg)
        rrow = QtWidgets.QHBoxLayout()
        self.cmb_reg_unit = QtWidgets.QComboBox()
        self.cmb_reg_unit.setEditable(True)
        self.cmb_reg_unit.setMinimumWidth(90)
        self.cmb_reg_unit.setToolTip("候補から選ぶか、号機の数字を入れてください")
        rrow.addWidget(self.cmb_reg_unit)
        rrow.addWidget(QtWidgets.QLabel("号機として登録しますか？"))
        self.b_reg = QtWidgets.QPushButton("取って登録する")
        self.b_reg.setObjectName("primary")
        self.b_reg.clicked.connect(self._reg_start)
        rrow.addWidget(self.b_reg)
        rrow.addStretch(1)
        rv.addLayout(rrow)
        self.lbl_reg_msg = QtWidgets.QLabel("")
        self.lbl_reg_msg.setWordWrap(True)
        rv.addWidget(self.lbl_reg_msg)
        col_right.addWidget(self.box_reg)
        self.box_reg.setVisible(False)
        # 登録・マスタを直した、の知らせ。登録の枠は登録が済むと隠れるので、知らせは枠の外に出す（2026-12-05 実機で見えなかった）
        self.lbl_done = QtWidgets.QLabel("")
        self.lbl_done.setWordWrap(True)
        self.lbl_done.setStyleSheet("color:#166534; font-weight:bold;")
        self.lbl_done.setVisible(False)
        col_right.addWidget(self.lbl_done)

        # --- ③ 出力 ---
        box3 = self.box3 = QtWidgets.QGroupBox("③ 出力先を確認して「作成」")
        f3 = QtWidgets.QFormLayout(box3)
        self.e_basic = QtWidgets.QLineEdit()
        self.e_basic.setPlaceholderText("使うBASIC（制御装置を選ぶと自動で入ります）")
        f3.addRow("使うBASIC", self._with_browse(self.e_basic, self._browse_basic))
        self.e_out = QtWidgets.QLineEdit(str(settings.get("param_out_folder", "")
                                            or settings.get("nc_send_folder", "")))
        self.e_out.setPlaceholderText(r"出力先（カード E:\ や LAN共有 \\192.168.0.10\nc）")
        f3.addRow("出力先", self._with_browse(self.e_out, self._browse_out))
        # 作成時オプション（チェック→作成前プレビューで旧→新を確認できる）
        zp = settings.get("motor_zero_param", "2000")
        zb = settings.get("motor_zero_bit", 1)
        self.chk_zero = QtWidgets.QCheckBox(
            f"DGPR（{zp} #{zb}）を0にする（モーター番号変更時のサーボ再初期化）")
        self.chk_zero.setToolTip(
            f"チェックすると作成する軸の {zp} #{zb}(DGPR) を 0 にします（ほかのビットは変えません）。"
            "FANUC: DGPR を 0 にすると、電源を入れ直したときに自動で 1 に戻ります。モーターを変えたときに使います")
        f3.addRow("オプション", self.chk_zero)
        self.cmb_motor = QtWidgets.QComboBox()
        self.cmb_motor.addItem("選んでください（機械へ直接書くときに必要）", "")
        self.cmb_motor.addItem("製品のモーター（製品データどおり）", "product")
        self.cmb_motor.addItem("社内の仮モーター（機械のまま。モーター番号 2020 は書かない）", "temp")
        self.cmb_motor.currentIndexChanged.connect(self._update_candidates)
        self.cmb_motor.activated.connect(lambda _i: (setattr(self, "_motor_by_user", True),
                                                     self._motor_kind.clear()))   # 人が選んだとき（製品ごとの自動判定は捨てる）
        self.cmb_motor.setToolTip(
            "機械に付いているのが製品のモーターか、社内の仮モーターかを選びます。\n"
            "仮モーターなら 2020（モーター番号）は書かず、機械の値のままにします。\n"
            "製品のモーターに替えるなら、DGPR（2000 の #1）を 0 にして電源を入れ直す必要があります。")
        self.fm.addRow("モーター", self.cmb_motor)
        self.e_motor_id = QtWidgets.QLineEdit()
        self.e_motor_id.setPlaceholderText("仮モーターの番号（2020）。空でも進めます")
        self.e_motor_id.setToolTip("機械に付けた仮モーターの番号（パラメータ 2020）。入れると、機械の今の値と照らし合わせて、"
                                   "違えば書く前に警告します（この番号は書きません）")
        self.e_motor_id.setEnabled(False)
        self.e_motor_id.textChanged.connect(self._on_motor_id_changed)
        self.e_motor_id.textEdited.connect(lambda _t: (setattr(self, "_motor_id_by_user", True),
                                                       setattr(self, "_decided_axis", "")))   # 人が打ったとき
        self.cmb_motor.currentIndexChanged.connect(
            lambda _i: self.e_motor_id.setEnabled(self.cmb_motor.currentData() == "temp"))
        self.fm.addRow("仮モーターの番号", self.e_motor_id)
        self.cmb_motor.activated.connect(lambda _i: self._remember_motor())
        self.e_motor_id.editingFinished.connect(self._remember_motor)
        QtCore.QTimer.singleShot(0, self._restore_last_motor)       # 前回選んだモーター（機械から決まれば、そちらが勝つ）
        self.e_motor_id2 = QtWidgets.QLineEdit()         # 2軸テーブルの2つ目の製品の仮モーターの番号
        self.e_motor_id2.setPlaceholderText("仮モーターの番号（2020）。空でも進めます")
        self.e_motor_id2.setToolTip("傾斜＋回転の2製品を選んだとき、2つ目の製品に付けた仮モーターの番号（パラメータ 2020）。"
                                    "1つ目は上の欄です。この番号は書きません")
        self.e_motor_id2.setEnabled(False)
        self.e_motor_id2.textEdited.connect(lambda _t: setattr(self, "_motor_id_by_user", True))
        self.cmb_motor.currentIndexChanged.connect(
            lambda _i: self.e_motor_id2.setEnabled(self.cmb_motor.currentData() == "temp"))
        self.fm.addRow("仮モーターの番号（2つ目）", self.e_motor_id2)
        self._set_row_visible(self.e_motor_id2, False)
        self.b_motor_list = QtWidgets.QPushButton("仮モーターをリストから選ぶ…")       # 2026-12-13 利用者「リストから選択できるように」
        self.b_motor_list.setToolTip("社内の号機の軸に入っているモーター・前に選んだもの・モーター番号表の全部から選べます。\n"
                                     "選ぶと、上の「仮モーターの番号」に入ります。")
        self.b_motor_list.clicked.connect(self._pick_motor_from_list)
        self.fm.addRow("", self.b_motor_list)
        self._set_row_visible(self.b_motor_list, False)
        self.cmb_motor.currentIndexChanged.connect(
            lambda _i: self._set_row_visible(self.b_motor_list, self.cmb_motor.currentData() == "temp"))
        self.cmb_motor_suggest = QtWidgets.QComboBox()
        self.cmb_motor_suggest.setToolTip("仮モーターが決まっていないときは、この製品と同じ容量のモーターの候補から選べます。選ぶと番号が入ります")
        self.cmb_motor_suggest.activated.connect(self._pick_suggested_motor)
        self.fm.addRow("どれを付ける？", self.cmb_motor_suggest)
        self.cmb_axis_pick = QtWidgets.QComboBox()      # 製品の軸が機械から決まらないとき、人が1回だけ選ぶ
        self.cmb_axis_pick.setToolTip("機械を読んでも、製品の軸がどれか決められませんでした。付いている軸を選ぶと、"
                                      "その軸の 2020（モーター番号）が上の欄に入ります")
        self.cmb_axis_pick.activated.connect(self._pick_axis_motor)
        self.fm.addRow("製品の軸は？（機械の各軸の 2020）", self.cmb_axis_pick)
        self.cmb_axis_pick2 = QtWidgets.QComboBox()     # 2軸テーブルの2つ目の製品の軸（決まらないときだけ出る）
        self.cmb_axis_pick2.setToolTip("2つ目の製品の軸が機械から決められませんでした。付いている軸を選んでください")
        self.cmb_axis_pick2.activated.connect(lambda _i: self._pick_axis_multi(1))
        self.fm.addRow("2つ目の製品の軸は？", self.cmb_axis_pick2)
        self._set_axis_pick_visible(False)
        self._set_row_visible(self.cmb_axis_pick2, False)
        self.lbl_motor_info = QtWidgets.QLabel("")
        self.lbl_motor_info.setWordWrap(True)
        self.lbl_motor_info.setStyleSheet("color:#1d4ed8; font-weight:bold;")
        self.fm.addRow("", self.lbl_motor_info)
        # フルクロの製品のときだけ出す: 位置を読む検出器（製品どおり／セミクロにする）。既定は毎回「製品どおり」
        self.cmb_semi = QtWidgets.QComboBox()
        self.cmb_semi.addItem("製品どおり（フルクロ＝テーブル側の検出器で読む）", "")
        self.cmb_semi.addItem("セミクロにする（モーターの中の検出器だけで読む。社内用）", "semi")
        self.cmb_semi.setToolTip(
            "製品がフルクロ（テーブル側に付けた別の検出器で位置を読む）のときだけ出ます。\n"
            "『セミクロにする』を選ぶと、モーターの中の検出器だけで読む値に自動で変えます。\n"
            "変わる番号は下の一覧に出ます。計算で出せない製品は選べません（理由が出ます）。")
        self.cmb_semi.currentIndexChanged.connect(self._on_semi_changed)
        self.fm.addRow("位置を読む検出器", self.cmb_semi)
        self.lbl_semi = QtWidgets.QLabel("")
        self.lbl_semi.setWordWrap(True)
        self.lbl_semi.setTextFormat(QtCore.Qt.PlainText)
        self.fm.addRow("", self.lbl_semi)
        self.txt_semi = QtWidgets.QPlainTextEdit()
        self.txt_semi.setReadOnly(True)
        self.txt_semi.setMaximumHeight(110)
        self.txt_semi.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
        self.fm.addRow("", self.txt_semi)
        self.lbl_semi_ref = QtWidgets.QLabel("")
        self.lbl_semi_ref.setWordWrap(True)
        self.lbl_semi_ref.setTextFormat(QtCore.Qt.PlainText)
        self.lbl_semi_ref.setStyleSheet("color:#1d4ed8;")
        self.fm.addRow("", self.lbl_semi_ref)
        self._semi_ref_done.connect(self._on_semi_ref_done)
        self._set_semi_visible(False)
        op, ob = settings.get("origin_param", "1815"), settings.get("origin_bit", 5)
        self.cmb_origin = QtWidgets.QComboBox()
        self.cmb_origin.addItem("変更しない", "")
        self.cmb_origin.addItem(f"原点を確立する（{op} #{ob} = ON）", "on")
        self.cmb_origin.addItem(f"原点を確立しない（{op} #{ob} = OFF）", "off")
        self.cmb_origin.setToolTip("レファレンス点復帰/原点確立のビットをON/OFFします。"
                                   "既定は1815 #5(APZ)です。違うビットなら設定で変えられます")
        f3.addRow("原点確立", self.cmb_origin)
        zp = "・".join(str(x) for x in settings.get(
            "zero_individual_params", ["1850", "1851", "1852"]))
        self.chk_zero_indiv = QtWidgets.QCheckBox(
            f"グリッドシフト・バックラッシ補正（{zp}）を0にする")
        self.chk_zero_indiv.setChecked(bool(settings.get("zero_individual", True)))
        self.chk_zero_indiv.setToolTip(
            "機械個体の実測値なので、出荷するファイルには前の機械の値を残しません。\n"
            "作る軸だけでなく全軸を0にします（他軸に値が残ったまま出荷されるのを防ぎます）。\n"
            "0にする箇所は、作成前のプレビューに出ます")
        f3.addRow("", self.chk_zero_indiv)
        self.cmb_soft = make_soft_limit_combo(settings)
        f3.addRow("ソフトリミット", self.cmb_soft)
        col_right.addWidget(box3)
        col_right.addStretch(1)             # 右カラムは上詰め

        self.lbl_basic_dir = QtWidgets.QLabel("")
        self.lbl_basic_dir.setStyleSheet("color:#6b7280; font-size:11px;")
        self.lbl_basic_dir.setWordWrap(True)
        v.addWidget(self.lbl_basic_dir)

        row = QtWidgets.QHBoxLayout()
        b_adv = self.b_adv = QtWidgets.QPushButton("詳細設定（フォルダ/CSV/手動）…")
        b_adv.setToolTip("BASICや製品データの場所、変更表CSV、軸の手動指定などの従来の画面を開きます")
        b_adv.clicked.connect(self._open_advanced)
        b_view = self.b_view = QtWidgets.QPushButton("パラメータを見る/比較…")
        b_view.setToolTip("BASIC・製品・作成した.prm の中身を、番号ごとに一覧で見ます。2つ選んで違いを比べることもできます。")
        b_view.clicked.connect(self._open_viewer)
        b_make = self.b_make = QtWidgets.QPushButton("作成 → 出力先")
        b_make.setObjectName("primary"); b_make.clicked.connect(self.create)
        self.b_machine = QtWidgets.QPushButton("機械へ直接書く…")
        self.b_machine.setToolTip(
            "ファイルを出さずに、LANでつないだ機械へ直接書きます（FOCAS）。\n"
            "つなぐ → 全部の控え（バックアップ）→ 機械の今の値と違う項目の一覧 → 確認して書く → 読み戻し の順に進みます。\n"
            "上の ①②③ は「作成 → 出力先」と同じです（出力先は使いません）")
        self.b_machine.clicked.connect(self.write_to_machine)
        b_close = self.b_close = QtWidgets.QPushButton("閉じる"); b_close.clicked.connect(self.accept)
        self.b_back = QtWidgets.QPushButton("← 戻る")
        self.b_back.clicked.connect(self._on_back)
        self.b_file = QtWidgets.QPushButton("ファイルを作る…")
        self.b_file.setToolTip("LAN でつながずに、パラメータのファイル（.prm）を作って出力先へ置きます")
        self.b_file.clicked.connect(self._make_file_simple)
        self.b_next = QtWidgets.QPushButton("次へ ▶")
        self.b_next.setObjectName("primary")
        self.b_next.setMinimumHeight(36)
        self.b_next.clicked.connect(self._on_next)
        self.b_prog = QtWidgets.QPushButton("続けてプログラムを送る ▶")   # 段④への案内（段③の成功後／段②）
        self.b_prog.setObjectName("primary")
        self.b_prog.setMinimumHeight(36)
        self.b_prog.setVisible(False)
        self.b_prog.clicked.connect(self._on_prog)
        row.addWidget(b_adv); row.addWidget(b_view); row.addWidget(self.b_back)
        row.addStretch(1); row.addWidget(self.b_file); row.addWidget(self.b_prog); row.addWidget(self.b_next)
        row.addWidget(b_make); row.addWidget(self.b_machine); row.addWidget(b_close)
        self.b_measure = QtWidgets.QPushButton("測定へ進む ▶")      # 段④で機械に入れ終えたら出す
        self.b_measure.setObjectName("primary")
        self.b_measure.setMinimumHeight(36)
        self.b_measure.setVisible(False)
        self.b_measure.setToolTip("この画面を閉じて、測定の画面に戻ります。型式と測り方は自動で入ります")
        self.b_measure.clicked.connect(self.accept)
        row.insertWidget(row.indexOf(self.b_next), self.b_measure)
        # 駆動装置で測るとき（社内の号機を使わない）: ①から、そのまま測定の画面へ
        self.b_go_driver = QtWidgets.QPushButton("測定へ進む ▶（号機は使いません）")
        self.b_go_driver.setObjectName("primary")
        self.b_go_driver.setMinimumHeight(36)
        self.b_go_driver.setVisible(False)
        self.b_go_driver.setToolTip("駆動装置（モーターと制御装置のセット）で測るので、社内の号機を選ばず、"
                                    "パラメータも測定プログラムも書きません。型式と測り方を測定の画面に入れて閉じます")
        self.b_go_driver.clicked.connect(self._driver_go)
        row.insertWidget(row.indexOf(self.b_next), self.b_go_driver)
        self.handoff = None                        # 測定の画面へ渡すもの（WP.handoff。機械に入れ終えたときだけ）
        self.power_cycled = False                  # 書いたあと、電源の入れ直しが要った（はじめてモードが原点復帰を案内する）
        self.embedded = False                      # はじめてモードの中に入れてある（長い説明は出さない。絵と短い言葉はあちらが出す）
        self.now_kind, self.now_raw = "", ""
        self.lbl_now = QtWidgets.QLabel("")        # 段③: いまの状態と、次に人がやること（1つだけ。大きく）
        self.lbl_now.setWordWrap(True)
        self.lbl_now.setTextFormat(QtCore.Qt.PlainText)
        _f = self.lbl_now.font()
        if _f.pointSizeF() > 0:
            _f.setPointSizeF(_f.pointSizeF() * 1.15)
            self.lbl_now.setFont(_f)
        self.lbl_now.setVisible(False)
        v.addWidget(self.lbl_now)
        self.panel = QtWidgets.QWidget()           # 段③: 機械につないで送る（FocasWriteDialog を入れる）
        QtWidgets.QVBoxLayout(self.panel).setContentsMargins(0, 0, 0, 0)
        self.panel.setVisible(False)
        self._writer = None
        self._params_same = False                  # 段③: 機械にはもう同じ値が入っていた（書くものが無い）
        self._writer_auto = self._probe_machine    # 本番の画面だけ、段③を開いたら自動でつなぐ（読むだけ。試験は False）
        self._now_timer = QtCore.QTimer(self)
        self._now_timer.setInterval(500)
        self._now_timer.timeout.connect(self._tick_now)
        v.addWidget(self.panel, 1)
        self._build_program_panel()
        v.addWidget(self.panel4, 1)
        v.addWidget(hscroll_buttons(row))
        # 文字サイズを上げても画面に収まるよう、中身をスクロールへ入れる
        # （ボタン列だけ外に残して常に押せるようにする）
        wrap_long_labels(self)
        wrap_scrollable(self, keep_bottom=1)

        if model:
            self.e_model.setText(model)   # 本体の型式を「型式で探す」に初期表示
        for w in (self.e_seiban, self.e_basic, self.e_out):
            w.textChanged.connect(self._update_guide)
        self.e_seiban.setFocus()
        if self._probe_machine:                       # 本番の画面だけ: 型式で探すための索引を裏で作っておく（読むだけ。初回は数分）
            try:
                from . import product_search as PS
                a = self.product_pick_args("")
                PS.warm(a["folder"], a["index_path"])
            except Exception:
                pass
        self._refresh_basic_dir_note()
        self._refresh_cidx_note()
        self._step = 1
        self._params_ok = False          # 段③でパラメータを書き終えて、読み戻しも合った
        self._mode = "full" if str(settings.get("wizard_mode", "simple")) == "full" else "simple"
        self._update_guide()
        self._apply_mode()
        if self._probe_machine:
            QtCore.QTimer.singleShot(0, self._start_probe)

    # ----- 今回の測定（通常の画面から開いたときだけ。2026-12-12 利用者）-----
    WHICH = (("tilt", "傾斜だけ", "傾斜の製品データだけを書きます（回転は書きません）。号機は傾斜が載るものだけ出ます"),
             ("rotary", "回転だけ", "回転の製品データだけを書きます（傾斜は書きません）。号機は回転が載るものだけ出ます"),
             ("both", "両方", "傾斜と回転の両方を書きます。号機は2軸とも載るものだけ出ます"))
    DRIVER_KIND = "セミ・駆動装置"
    _BTN_CSS = ("QPushButton{padding:3px 8px;}"
                "QPushButton:checked{background:#16864C; color:white; font-weight:bold; border:1px solid #0E5A32;}")

    def _build_use_box(self, col):
        self.box_use = QtWidgets.QGroupBox("今回の測定")
        g = QtWidgets.QGridLayout(self.box_use)
        g.setContentsMargins(8, 4, 8, 4)
        g.setHorizontalSpacing(6)
        g.setVerticalSpacing(4)
        self.lbl_which = QtWidgets.QLabel("今回使うもの")
        self.lbl_which.setToolTip("2軸の製品（傾斜＋回転）のとき、今回どちらを機械に入れて測るかを選びます。最初はどれも選ばれていません")
        g.addWidget(self.lbl_which, 0, 0)
        wrow = QtWidgets.QHBoxLayout()
        wrow.setSpacing(4)
        self._which_btns = {}
        for key, text, tip in self.WHICH:
            b = QtWidgets.QPushButton(text)
            b.setCheckable(True)
            b.setStyleSheet(self._BTN_CSS)
            b.setToolTip(tip)
            b.clicked.connect(lambda _c=False, k=key: self._on_which(k))
            self._which_btns[key] = b
            wrow.addWidget(b)
        wrow.addStretch(1)
        self.row_which = QtWidgets.QWidget()
        self.row_which.setLayout(wrow)
        wrow.setContentsMargins(0, 0, 0, 0)
        g.addWidget(self.row_which, 0, 1)
        self.lbl_wkind = QtWidgets.QLabel("測定の種類")
        self.lbl_wkind.setToolTip("モーター／駆動装置／フルクロから選びます。登録が無い種類でも選べます（● は測り方の登録があるもの）")
        g.addWidget(self.lbl_wkind, 1, 0)
        krow = QtWidgets.QHBoxLayout()
        krow.setContentsMargins(0, 0, 0, 0)
        krow.setSpacing(4)
        self._wkind_btns = {}
        for k in KR.K.KINDS:
            b = QtWidgets.QPushButton(KR.label(k))
            b.setCheckable(True)
            b.setStyleSheet(self._BTN_CSS)
            b.setToolTip(KR.HINT.get(k, ""))
            b.clicked.connect(lambda _c=False, kk=k: self._on_wkind(kk))
            self._wkind_btns[k] = b
            krow.addWidget(b)
        krow.addStretch(1)
        g.addLayout(krow, 1, 1)
        self.lbl_driver = QtWidgets.QLabel(
            "駆動装置（モーターと制御装置のセット）で測ります。社内の号機は選ばず、つながず、"
            "パラメータも測定プログラムも書きません・送りません。右下の『測定へ進む』で測定の画面へ戻ります。")
        self.lbl_driver.setWordWrap(True)
        self.lbl_driver.setStyleSheet("background:#fef9c3; color:#713f12; border:1px solid #facc15; border-radius:4px; padding:4px;")
        self.lbl_driver.setVisible(False)
        g.addWidget(self.lbl_driver, 2, 0, 1, 2)
        g.setColumnStretch(1, 1)
        col.addWidget(self.box_use)
        self.box_use.setVisible(False)

    def _fanuc_kinds(self):
        """見つかった FANUC の製品の種別の並び（傾斜・回転）。"""
        return [f["kind"] for f in self._files if f["meta"].get("system", "FANUC") == "FANUC"]

    def _two_kinds_found(self):
        k = set(self._fanuc_kinds())
        return "傾斜" in k and "回転" in k

    def _which_now(self):
        """いま選んでいる「今回使うもの」。"tilt"/"rotary"/"both"/""（まだ）。チェックの状態から決める（チェックを手で変えても合う）。"""
        got = {f["kind"] for f in self._selected_files()}
        if got >= {"傾斜", "回転"}:
            return "both"
        if got == {"傾斜"}:
            return "tilt"
        if got == {"回転"}:
            return "rotary"
        return ""

    def _on_which(self, key):
        want = {"tilt": {"傾斜"}, "rotary": {"回転"}, "both": {"傾斜", "回転"}}[key]
        done = set()
        for f in self._files:
            chk = f.get("chk")
            if chk is None:
                continue
            on = f["meta"].get("system", "FANUC") == "FANUC" and f["kind"] in want and f["kind"] not in done
            if on:
                done.add(f["kind"])
            chk.blockSignals(True)
            chk.setChecked(on)
            chk.blockSignals(False)
        self._p_tilt = None
        self._update_candidates()
        self._apply_probe()
        self._update_guide()

    def _on_wkind(self, kind):
        self._wkind = kind
        try:                                        # 種類の登録がこの型式にあれば、プログラムもその種類で作る
            if kind in KR.kinds_for(self._p_kind_table(), self._p_model(), self._which_now() == "tilt"):
                self._kind = kind
            elif self._kind:
                self._kind = ""
        except Exception:
            pass
        self._update_guide()

    def is_driver(self):
        return self._normal and self._wkind == self.DRIVER_KIND

    def _refresh_use_box(self, simple, step):
        if not hasattr(self, "box_use"):
            return
        show = self._normal and (not simple or step == 1)
        self.box_use.setVisible(show)
        if not show:
            return
        two = self._two_kinds_found()
        self.lbl_which.setVisible(two)
        self.row_which.setVisible(two)
        cur = self._which_now()
        for k, b in self._which_btns.items():
            b.setChecked(k == cur)
        try:
            reg = KR.kinds_for(self._p_kind_table(), self._p_model(), cur == "tilt")
        except Exception:
            reg = []
        for k, b in self._wkind_btns.items():
            b.setText(("●" if k in reg else "") + KR.label(k))
            b.setChecked(k == self._wkind)
        self.lbl_driver.setVisible(self.is_driver())

    def _driver_model(self):
        """駆動装置で測るときに使う型式（型式の欄 → 見つけた製品データの型式）。"""
        if not self.is_driver():
            return ""
        return (self._p_model() or "").strip() or next(
            (str((f.get("meta") or {}).get("model") or "").strip() for f in self._files
             if str((f.get("meta") or {}).get("model") or "").strip()), "")

    def _driver_go(self):
        """駆動装置で測る: 号機・つなぐ・書く・送るを飛ばして、型式と測り方だけを測定の画面へ渡す。"""
        sel = self._selected_files()
        model = self._driver_model()
        if not model:
            self.lbl_decided.setText("▶ 次にやること: " + W.DRIVER_NEED_MODEL)
            return
        which = self._which_now()
        if not which:
            kinds = {f["kind"] for f in sel} or set(self._fanuc_kinds())
            which = "tilt" if kinds == {"傾斜"} else "rotary"
        modes = {"tilt": ["傾斜分割"], "rotary": ["回転分割"], "both": ["回転分割", "傾斜分割"]}[which]
        self.handoff = {"model": model, "steps": [{"mode": m, "programs": []} for m in modes], "driver": True}
        self.accept()

    # ----- 機械を読むだけで見て、自動で決める -----
    def _start_probe(self):
        """開いたとき1回だけ、別スレッドで機械を読む（書かない・控えも取らない）。読めなければ静かに諦める。"""
        if self._probe_started or self._probe_closed:
            return
        self._probe_started = True
        factory = self._probe_client_factory or (
            lambda st: focas_client.make_client(st, log_path=str(app_dir() / "focas_helper.log")))
        job = _ProbeJob(self.settings, factory, self._probe_port_open)
        job.done_probe.connect(self._probe_done)
        self._probe_job = job
        job.start()

    @QtCore.Slot(object)
    def _probe_done(self, probe):
        if self._probe_closed or not probe:
            return
        # 号機: 台帳（CNC ID）→ 無ければ 2165 の並びをマスタと照らす（machine_decide.identify_unit。IP は使わない）。
        idn = machine_decide.identify_unit(probe, self._controllers, probe.get("unit") or "")
        if idn["how"] in ("容量", "複数"):
            # machine_decide は系列（31i と 35i など）を見ないので、ここで機械の系列と違う号機を外す
            ty = re.sub(r"\D", "", str(probe.get("cnc_type") or "")) or "0"
            def same_series(u):
                c = next((x for x in self._controllers if str(x.unit) == str(u)), None)
                m = re.match(r"\s*(\d+)", str(c.cnc or "")) if c is not None else None
                return not m or m.group(1).lstrip("0") == ty.lstrip("0")
            units = [u for u in idn["units"] if same_series(u)]
            if units:
                probe["unit_guess"] = units
                probe["unit_from"] = "guess"
                if len(units) == 1:         # 1台に決まった（推定。台帳には書かない。登録で確かめる）
                    probe["unit"] = units[0]
        guess = list(probe.get("unit_guess") or [])
        try:                                 # 機械の 2020・2165 から電圧（400V/200V）を読む。マスタの号機の電圧と違えば知らせる
            probe["voltage"], probe["voltage_why"] = seiban_flow.machine_voltage(probe.get("axes") or {})
            cu = next((x for x in self._controllers if str(x.unit) == str(probe.get("unit") or "")), None)
            mv = seiban_flow.controller_voltage(cu) if cu is not None else ""
            if probe["voltage"] and mv and probe["voltage"] != mv:
                self.warnings = getattr(self, "warnings", []) + [
                    f"機械から読んだ電圧は {probe['voltage']}（{probe['voltage_why']}）ですが、号機{cu.unit}のマスタは {mv} です。確かめてください。"]
        except Exception:                    # noqa: BLE001
            probe["voltage"], probe["voltage_why"] = "", ""
        try:                                 # 機械の 2020＋2165 の組で、モーター番号表に無い番号を自動で足す（根拠「機械」。手で足した行は触らない）
            from . import motor_auto
            _mt = _motor_table_path(self.settings)
            _res = motor_auto.apply(_mt, motor_auto.propose_from_machine(
                probe.get("axes") or {}, str(probe.get("unit") or ""), skip_ids=motor_auto.dd_ids(self._tk_products())))
            _note = motor_auto.note(_res)
            if _note:
                self.warnings = getattr(self, "warnings", []) + [_note]
                if _res.get("added") or _res.get("filled"):
                    self._motor_table = seiban_flow.load_motor_table(_mt)
        except Exception:                    # noqa: BLE001
            pass
        self._machine_probe = probe
        self._conn_cache = None
        self._fill_reg_box()
        self._refresh_conn()
        self._check_mismatch()
        self._apply_probe()
        self._update_candidates()           # 号機（台帳）が分かったので、つながっている機械を先頭にする

    # ----- 台帳に無い機械: 機械から BASIC を取って、号機として登録する（読むだけ。人が押したときだけ） -----
    def _reg_wanted(self):
        pr = self._machine_probe
        return bool(pr and pr.get("cnc_id") and pr.get("unit_from") in ("", "guess"))

    def _fill_reg_box(self):
        pr = self._machine_probe
        if not self._reg_wanted():
            return
        guess = list(pr.get("unit_guess") or [])
        self.cmb_reg_unit.clear()
        for g in guess:
            self.cmb_reg_unit.addItem(g)
        if guess:
            self.cmb_reg_unit.setCurrentIndex(0)
        else:
            self.cmb_reg_unit.setEditText("")
        if len(guess) == 1:
            tail = f"\n容量が合う号機: {guess[0]}号機だけなので、仮に選んであります（推定です。確かめるには登録してください）"
        elif guess:
            tail = f"\n容量が合う号機: {'・'.join(guess)}号機（複数あるので、号機は選んでいません。号機を選んでください）"
        else:
            tail = "\n容量が合う号機は見つかりませんでした。号機の数字を入れてください"
        self.lbl_reg.setText(
            f"この機械は登録がありません（CNC ID {pr['cnc_id']}）。BASIC（パラメータの控え）を機械から取って、"
            "次の号機として登録しますか？（機械には書きません。読むだけです）" + tail)
        self.lbl_reg_msg.setText("")

    def _update_reg_box(self):
        if not hasattr(self, "box_reg"):
            return
        here = self._mode != "simple" or self._step == 2
        show = self._reg_wanted() and not self._probe_closed and here
        self.box_reg.setVisible(bool(show))
        self.b_reg.setEnabled(self._reg_job is None or not self._reg_job.isRunning())
        self.band_diff.setVisible(bool(self._diff_lines) and (self._mode != "simple" or self._step < 3))

    def _jobs_running(self):
        return [j for j in [self._probe_job, self._reg_job, self._axis_job] + list(self._axis_jobs)
                if j is not None and j.isRunning()]

    def _reg_start(self):
        from . import first_unit
        pr = self._machine_probe
        if not self._reg_wanted():
            return
        if self._jobs_running():
            self.lbl_reg_msg.setText("機械を読んでいる途中です。終わってからもう一度押してください")
            return
        try:
            u = first_unit.clean_unit(self.cmb_reg_unit.currentText())
        except first_unit.FirstUnitError as e:
            self.lbl_reg_msg.setText(str(e))
            self.lbl_reg_msg.setStyleSheet("color:#b91c1c;")
            return
        try:
            port = int(self.settings.get("focas_port", focas_find.DEFAULT_PORT))
        except (TypeError, ValueError):
            port = focas_find.DEFAULT_PORT
        factory = self._probe_client_factory or (
            lambda st: focas_client.make_client(st, log_path=str(app_dir() / "focas_helper.log")))
        job = _RegisterJob(self.settings, factory, pr.get("host", ""), port, u, self._controllers, app_dir())
        job.progress_text.connect(self.lbl_reg_msg.setText)
        job.done_reg.connect(self._reg_done)
        self._reg_job = job
        self.lbl_reg_msg.setStyleSheet("")
        self.lbl_reg_msg.setText("機械から控えを取っています…（読むだけです）")
        self.b_reg.setEnabled(False)
        job.start()

    @QtCore.Slot(object)
    def _reg_done(self, out):
        if self._probe_closed:
            return
        self.b_reg.setEnabled(True)
        if not out or not out.get("ok"):
            self.lbl_reg_msg.setStyleSheet("color:#b91c1c;")
            self.lbl_reg_msg.setText("登録できませんでした: " + str((out or {}).get("error") or ""))
            return
        res, pr = out["res"], self._machine_probe
        u = res["unit"]
        pr["unit"], pr["unit_from"], pr["unit_guess"] = u, "registry", []
        try:
            self._controllers = controllers.load_controllers(self._mpath) if self._mpath else self._controllers
        except Exception:
            pass
        self._conn_cache = None
        self._check_mismatch()
        self.lbl_reg_msg.setStyleSheet("")
        self._show_done(
            f"号機{u}として登録しました" + (f"（BASIC は {res['file']} に保存）" if res.get("file")
                                          else f"（号機{u}の BASIC はもうあるので、上書きせず台帳にだけ残しました）")
            + ("\n機械から読んだ事:\n" + "\n".join(res["summary"]) if res.get("summary") else ""))
        self._refresh_conn()
        self._auto_key = None
        self._apply_probe()                 # 号機が決まったので、軸・モーターの自動入力を続ける
        self._update_candidates()
        self._apply_mode()

    def _check_mismatch(self):
        """つないだ機械（台帳で号機が分かるもの）の値が、マスタの行・BASIC と違わないか見る（つなぐたび）。
        違えば赤い帯に全部並べる。直せるのはマスタの行だけ（人が押したときだけ）。BASIC は直さない。"""
        pr = self._machine_probe
        self._reg_diff, lines = None, []
        if pr and pr.get("unit") and pr.get("unit_from") == "registry":
            u = str(pr["unit"])
            c = next((x for x in self._controllers if str(x.unit) == u), None)
            if c is not None:
                d = wizard_probe.master_diff(c, pr, self._axis_letter)
                if d["lines"]:
                    d["unit"] = u
                    self._reg_diff = d
                    lines += d["lines"]
            try:
                bpath = controllers.basic_file_for_unit(self._abs_dir("param_basic_dir"), u)
                if bpath:
                    text = Path(bpath).read_bytes().decode("cp932", errors="replace")
                    lines += wizard_probe.basic_diff(text, u, pr.get("axes"), self._axis_letter)
            except Exception:
                pass
        self._diff_lines = lines
        self.lbl_fix.setText("機械の値が、マスタ／BASIC と違います:\n" + "\n".join(lines) if lines else "")
        self.b_fix.setVisible(bool(self._reg_diff))
        if self._reg_diff:
            self.b_fix.setText(f"マスタの{self._reg_diff['unit']}号機の行を、機械の値に直す")
        self.band_diff.setVisible(bool(lines) and (self._mode != "simple" or self._step < 3))

    def _show_done(self, text):
        """登録・マスタを直した知らせ。登録の枠の中（済むと隠れる）と、枠の外の両方に出す。"""
        self.lbl_reg_msg.setText(text)
        self.lbl_done.setText(text)
        self.lbl_done.setVisible(bool(text))

    def _fix_master(self):
        from . import first_unit
        d = self._reg_diff
        if not d:
            return
        try:
            bak = first_unit.apply_master_fix(self._mpath, d["unit"], d["caps"], "", order=d["order"])
        except Exception as e:
            self.lbl_fix.setText(self.lbl_fix.text() + f"\n直せませんでした: {e}")
            return
        try:
            self._controllers = controllers.load_controllers(self._mpath)
        except Exception:
            pass
        self._check_mismatch()
        self._show_done(f"マスタの{d['unit']}号機の行を直しました。前のマスタは {bak} に残してあります")
        self._update_candidates()
        self._apply_mode()

    def _stop_probe(self):
        self._probe_closed = True
        for job in [self._probe_job, self._reg_job, self._axis_job] + list(self._axis_jobs):
            if job is not None and job.isRunning():
                job.abort()
                job.wait(3000)
                if job.isRunning():
                    _PROBE_ORPHANS.append(job)            # 止まりきらない間は壊さない
                    job.finished.connect(lambda j=job: _PROBE_ORPHANS.remove(j) if j in _PROBE_ORPHANS else None)

    # ----- 製品の軸を、軸別パラメータの一致数で決める（読むだけ） -----
    def _set_row_visible(self, widget, on):
        widget.setVisible(bool(on))
        lab = self.fm.labelForField(widget)
        if lab is not None:
            lab.setVisible(bool(on))

    def _set_axis_pick_visible(self, on):
        # 機械から号機と軸が決まっているときは、人が［変える］を押すまで一覧を出さない
        self._set_row_visible(self.cmb_axis_pick, bool(on) and (self._pick_open or not self._auto_pick()))

    def _auto_pick(self):
        """つないだ機械から号機と軸が決まり、その制御装置が選ばれているとき (号機, 軸の文字リスト)。でなければ None。"""
        pr = self._machine_probe
        guess = [str(u) for u in (pr or {}).get("unit_guess") or []] if (pr or {}).get("unit_from") == "guess" else []
        if self._mode != "simple" or not pr or not (pr.get("unit") or len(guess) > 1):
            return None
        idx = self.cmb_ctrl.currentData()
        if idx is None or idx < 0 or idx >= len(self._cand):
            return None
        c, asg = self._cand[idx]
        sel = self._selected_files()
        kinds = [f["kind"] for f in sel]
        if len(sel) == 2 and all(k in self._decided_axes for k in kinds):
            letters = [self._decided_axes[k] for k in kinds]
        elif len(sel) == 1 and self._decided_axis:
            letters = [self._decided_axis]
        elif self._auto_sel and self._auto_sel[0] == str(c.unit):
            letters = list(self._auto_sel[1])
        else:
            return None
        if pr.get("unit"):
            if str(c.unit) != str(pr["unit"]) or list(asg) != letters:
                return None
            return f"{c.unit}号機", letters
        if str(c.unit) not in guess or list(asg) != letters:
            return None
        return "か".join(f"{u}号機" for u in guess) + "（同じ仕様）", letters

    def _open_pick(self):
        """［変える］: 同じ容量の軸だけの一覧を出す（号機の変更は別。［号機を変える］）。"""
        self._pick_open = True
        self._update_pick_ui()

    def _open_unit(self):
        self._unit_open = True
        self._update_pick_ui()

    def _update_pick_ui(self):
        """② 制御装置: 機械から決まっていれば1行だけ。決まっていなければ候補と「何を選ぶか」の1行。"""
        if not hasattr(self, "row_pick"):
            return
        auto = self._auto_pick()
        simple = self._mode == "simple"
        idx = self.cmb_ctrl.currentData()
        chosen = idx is not None and 0 <= idx < len(self._cand)
        hide_list = bool(auto) and not self._unit_open
        for wd in (self.cmb_ctrl,):
            wd.setVisible(not hide_list)
            lab = self._f2.labelForField(wd)
            if lab is not None:
                lab.setVisible(not hide_list)
        axis_list = any(c.count() > 1 for c in (self.cmb_axis_pick, self.cmb_axis_pick2))
        self.b_change.setVisible(bool(auto) and not self._pick_open and axis_list)
        self.b_change_unit.setVisible(bool(auto) and not self._unit_open)
        if auto:
            pr0 = self._machine_probe or {}
            guessed = pr0.get("unit_from") == "guess" and bool(pr0.get("unit"))
            sel = self._selected_files()
            if len(sel) == 2:
                axtxt = "／".join(f"{f['kind']}: {l}軸" for f, l in zip(sel, auto[1]))
            else:
                axtxt = f"使う軸：{'・'.join(auto[1])}軸"
            self.lbl_pick.setText(f"使う機械：{auto[0]}　{axtxt}　自動で決めました"
                                  + ("（容量から推定）" if guessed else "")
                                  + (f"\n理由: {self._pick_why}" if self._pick_why else ""))
        elif simple and self._cand and not chosen:
            units = {str(c.unit) for c, _a in self._cand}
            multi_axis = len(self._cand) > len(units)
            what = ("使う機械（号機）と軸を" if len(units) > 1 and multi_axis else
                    "使う機械（号機）を" if len(units) > 1 else "使う軸を")
            self.lbl_pick.setText(f"▶ 下の『制御装置』から、{what}1つ選んでください（候補 {len(self._cand)} 通り）")
        else:
            self.lbl_pick.setText("")
        self.row_pick.setVisible(bool(self.lbl_pick.text()))
        lab = self._f2.labelForField(self.row_pick)
        if lab is not None:
            lab.setVisible(bool(self.lbl_pick.text()))
        for cmb in (self.cmb_axis_pick, self.cmb_axis_pick2):       # 軸の一覧は［変える］を押すまで出さない
            if auto and not self._pick_open:
                self._set_row_visible(cmb, False)
            elif auto and self._pick_open:
                self._set_row_visible(cmb, cmb.count() > 1)

    # ----- フルクロ → セミクロ（semi_convert。変換は _gather の中で prepare に渡す前に行う）-----
    def _set_semi_visible(self, on, detail=False):
        for wd in (self.cmb_semi, self.lbl_semi):
            wd.setVisible(bool(on))
        lab = self.fm.labelForField(self.cmb_semi)
        if lab is not None:
            lab.setVisible(bool(on))
        self.txt_semi.setVisible(bool(on and detail))
        self.lbl_semi_ref.setVisible(bool(on and detail and self.lbl_semi_ref.text()))

    def _semi_product_values(self, f, raw):
        """変換の入力にする製品の値（作成と同じ取り方）。読めなければ None。"""
        if f.get("source") in ("db", "custom"):
            vals = dict(f.get("values") or {})
            if not vals and f.get("source") == "custom":
                sh = xls_param.sheet_values(f.get("path", ""), f.get("sheet_name", ""))
                vals = dict(sh.get("values", {})) if sh else {}
            return vals
        try:
            ptext = Path(f["path"]).read_text(encoding="cp932", errors="replace")
        except Exception:
            return None
        return param_build.product_change_values(raw, ptext)

    def _semi_convert_file(self, f, raw, axnum, vals=None):
        """1つの製品ファイルをセミクロにした結果（semi_convert.convert）。設定の closed_loop_* を使う。"""
        meta = f.get("meta") or {}
        if vals is None:
            vals = self._semi_product_values(f, raw)
        if vals is None:
            return None
        return semi_convert.convert(
            vals, rules=f.get("_semi_rules"), raw=raw or "", axis=axnum, gear_header=meta.get("gear", ""),
            gear_db=meta.get("gear_db", ""),
            loop_number=self.settings.get("closed_loop_number", "1815"),
            loop_bit=int(self.settings.get("closed_loop_bit", 1)),
            full_when=int(self.settings.get("closed_loop_full", 1)))

    def _semi_basic(self):
        """表示用に使える BASIC と、選んだ製品ごとの軸番号のリスト（まだ決まっていなければ ""・[]）。
        2軸テーブルは、傾斜・回転それぞれの軸（②の割当）で判定する（片方だけフルクロもあり得る）。"""
        raw, axs = "", []
        mp = self.e_basic.text().strip()
        if mp and Path(mp).is_file():
            try:
                raw = param_build.read_master(mp)
            except Exception:
                raw = ""
        idx = self.cmb_ctrl.currentData()
        if raw and idx is not None and 0 <= idx < len(self._cand):
            axs = [seiban_flow_axis(a) for a in self._cand[idx][1]]
        return raw, axs

    def _semi_results(self):
        """選んだ製品のうち、フルクロのものの変換結果 [(ファイル, 結果)]。"""
        raw, axs = self._semi_basic()
        out = []
        for pos, f in enumerate(self._selected_files()):
            if f["meta"].get("system", "FANUC") != "FANUC":
                continue
            ax = axs[pos] if pos < len(axs) else (axs[0] if axs else None)
            if raw and not ax:
                ax = 1
            r = self._semi_convert_file(f, raw, ax)
            if r is not None and r["mode"] == "フル":
                out.append((f, r))
        return out

    def _semi_stop_text(self):
        """『セミクロにする』を選んだのに変換できないときの理由（段①の「足りないもの」へ出す）。"""
        if not self._semi_choice():
            return ""
        for _f, r in (self._semi_info or {}).get("results") or []:
            if r["stop"]:
                return r["stop"][0]
        return ""

    def _semi_choice(self):
        return self.cmb_semi.currentData() == "semi"

    def _refresh_semi(self):
        """段①の「位置を読む検出器」。フルクロの製品があるときだけ出す。既定は『製品どおり』。"""
        if not hasattr(self, "cmb_semi"):
            return
        res = self._semi_results() if self._selected_files() else []
        key = tuple(sorted((f.get("path") or f.get("name") or "", f["kind"]) for f, _r in res))
        if key != self._semi_key:                           # 選ぶ製品が変わったら、毎回「製品どおり」へ戻す
            self._semi_key = key
            self.cmb_semi.blockSignals(True)
            self.cmb_semi.setCurrentIndex(0)
            self.cmb_semi.blockSignals(False)
            self._semi_refs = {}
            self._semi_gen += 1
            self._semi_pending = False
            self.lbl_semi_ref.setText("")
            for ff in self._files:
                ff.pop("_semi_rules", None)
        self._semi_info = {"results": res}
        if not res:
            self._set_semi_visible(False)
            self.lbl_semi.setText("")
            return
        stops = [(f, r) for f, r in res if r["stop"]]
        item = self.cmb_semi.model().item(1)
        if item is not None:
            item.setEnabled(not stops)                      # 変換できない製品は選べない
        if stops and self._semi_choice():
            self.cmb_semi.blockSignals(True)
            self.cmb_semi.setCurrentIndex(0)
            self.cmb_semi.blockSignals(False)
        self._set_semi_visible(True, self._semi_choice())
        if stops:
            self.lbl_semi.setText("セミクロにはできません: " + " ／ ".join(
                f"{f['kind']}：{r['stop'][0]}" for f, r in stops))
            self.lbl_semi.setStyleSheet("color:#b45309;")
            return
        self.lbl_semi.setStyleSheet("color:#475569;")
        if not self._semi_choice():
            self.lbl_semi.setText("この製品はフルクロです。『セミクロにする』を選ぶと、変わる番号を一覧に出します。")
            return
        lines, basis = [], []
        for f, r in res:
            lines.append(f"【{f['kind']}】根拠: {r['basis']}" if r.get("source") == "組" else
                         f"【{f['kind']}】根拠: 計算式（同じ型式の実物の組は見つかっていません）"
                         + ("。傾斜が回転と同じ規則かは未確認です。変わる番号を確かめてください" if f["kind"] == "傾斜" else ""))
            if r.get("compare"):
                lines.append("  " + r["compare"])
            lines.append(f"  フルクロ → セミクロ で変わるところ（{sum(1 for c in r['changes'] if not c.get('unapplied'))}つ変える・"
                         f"{len(r['skipped'])}つ書かない）")
            for c in r["changes"]:
                lines.append(f"  {c['num']} {c['name']}　{c['full'] or '—'} → {c['semi']}　（{c['note']}）")
            for sk in r["skipped"]:
                lines.append(f"  {sk['num']} {sk['name']}　{sk['full']} → 書かない（{sk['note']}）")
            basis.append(("同じ型式の組から" if r.get("source") == "組" else "計算式") + "：" + r["basis"])
        self.txt_semi.setPlainText("\n".join(lines))
        self.lbl_semi.setText("根拠: " + " ／ ".join(basis))
        self._start_semi_ref(res)
        self._set_semi_visible(True, True)

    def _start_semi_ref(self, res):
        """同じ型式のセミクロ実物を、製品の場所から探す（別スレッド。読むだけ。選んだとき1回だけ）。"""
        pd = self._abs_dir("param_product_dir")
        if not pd or not Path(pd).is_dir() or self._semi_refs:
            self._show_semi_ref()
            return
        if self._semi_pending:                              # 探している最中は、重ねて始めない
            return
        self._semi_pending = True
        self._semi_gen += 1
        gen = self._semi_gen
        self.lbl_semi_ref.setText("同じ型式のセミクロ実物を探しています…")
        loop = (self.settings.get("closed_loop_number", "1815"), int(self.settings.get("closed_loop_bit", 1)),
                int(self.settings.get("closed_loop_full", 1)))
        jobs = [(i, f["kind"], f.get("path", ""), dict(f.get("meta") or {})) for i, (f, _r) in enumerate(res)]

        def work():
            found = {}
            for i, kind, path, meta in jobs:
                try:
                    found[i] = semi_convert.find_pair_rules(
                        pd, model=meta.get("model", ""), gear=meta.get("gear") or meta.get("gear_db", ""),
                        motor_no=meta.get("motor_no", ""), kind=kind, exclude_path=path,
                        loop_number=loop[0], loop_bit=loop[1], full_when=loop[2],
                        cancel=lambda: gen != self._semi_gen,
                        index_path=str(app_dir() / "製品の型式索引.json"))
                except Exception:
                    found[i] = None
            try:
                self._semi_ref_done.emit(gen, found)
            except RuntimeError:
                pass                                        # 画面が先に閉じた

        threading.Thread(target=work, daemon=True).start()

    def _on_semi_ref_done(self, gen, found):
        if gen != self._semi_gen:
            return
        self._semi_pending = False
        self._semi_refs = dict(found or {}) or {-1: None}
        res = (self._semi_info or {}).get("results") or []
        for i, (f, _r) in enumerate(res):
            if self._semi_refs.get(i):
                f["_semi_rules"] = self._semi_refs[i]       # 変換は、見つかった組を第一の根拠にする
        self._refresh_semi()
        self._show_semi_ref()

    def _show_semi_ref(self):
        """組が作れなかったとき、同じ型式のセミクロ実物があれば、計算した値と番号ごとに比べて出す（参考）。"""
        res = (self._semi_info or {}).get("results") or []
        lines = []
        for i, (f, r) in enumerate(res):
            hit = self._semi_refs.get(i)
            if not hit or r.get("source") == "組" or not hit.get("semi_ref"):
                continue
            ref = hit["semi_ref"]
            c = semi_convert.compare_reference(r, ref["values"])
            line = (f"同じ型式のセミクロ実物があります: {ref['name']}（参考。フルクロの実物が無く組にできませんでした）。"
                    f"計算した値と {c['matched']}/{c['total']} 番号が一致しています")
            if c["mismatch"]:
                line += "。違う番号: " + "、".join(f"{n}（計算 {m} ／ 実物 {a}）" for n, m, a in c["mismatch"])
            lines.append(f"{f['kind']}：{line}")
        self.lbl_semi_ref.setText("\n".join(lines))
        self.lbl_semi_ref.setVisible(bool(lines) and self._semi_choice())

    def _on_semi_changed(self, *_):
        self._refresh_semi()
        self._apply_mode()

    def _pick_axis_motor(self, _i):
        if self._mx is not None:
            return self._pick_axis_multi(0)
        mid = self.cmb_axis_pick.currentData()
        if mid:
            self._decided_axis = str(self.cmb_axis_pick.currentText()).strip()[:1]
            self.e_motor_id.setText(str(mid))
            self._pick_why = "人が選びました"
            self._update_candidates()

    def _axis_probe_inputs(self, f, pr):
        """(製品の変更値 {番号:値}, BASICの軸別の値 {番号:[各軸の値]})。BASIC が見つからなければ None。"""
        bd = self._abs_dir("param_basic_dir")
        path = controllers.basic_file_for_unit(bd, pr.get("unit")) if bd and pr.get("unit") else None
        if not path:
            return None
        btext = Path(path).read_text(encoding="cp932", errors="replace")
        if f.get("source") in ("db", "custom"):
            prod = {k: v for k, v in (f.get("values") or {}).items() if not isinstance(k, tuple)}
        else:
            ptext = Path(f["path"]).read_text(encoding="cp932", errors="replace")
            prod = {k: v for k, v in param_build.product_change_values(btext, ptext).items()
                    if not isinstance(k, tuple)}
        basic_axes = {}
        for (num, lab), v in fanuc_param.values_map(btext).items():
            no = wizard_probe.param_int(num)
            if no is not None and fanuc_param.axis_of_label(lab) is not None:
                basic_axes.setdefault(no, []).append(v)
        return prod, basic_axes

    def _axis_cands(self, f, pr, typed_id=""):
        """1つの製品の軸の候補を、①機械の 2165（製品データ自身の 2165、無ければ容量+電圧の読み替え）→
        ②機械の 2020 が仮モーター番号と同じ軸 の順に絞る（読むだけ）。戻り値 ctx {"cands","why","prod","n","inp"}。"""
        axes = pr.get("axes") or {}
        meta = f.get("meta") or {}
        ctrl = next((c for c in self._controllers if str(c.unit) == str(pr.get("unit") or "")), None)
        why = []
        cap = ""
        cands = sorted(k for k in axes)
        inp = None
        try:
            inp = self._axis_probe_inputs(f, pr)
        except Exception:
            inp = None
        prod = inp[0] if inp else {}
        by_amr, amr = [], wizard_probe.product_amr(prod)
        if amr:                                         # ① 製品データ自身の 2165 が最優先
            by_amr = wizard_probe.amr_axes(amr, axes)
            if by_amr:
                why.append(f"製品のアンプ最大電流 {amr} と同じ軸は " + "・".join(self._axis_letter(k) for k in by_amr) + "軸")
        if not by_amr:                                  # ① 製品の容量(+電圧)を機械の電圧に読み替えて、機械の 2165 と比べる
            mach_v = ctrl.voltage if ctrl is not None else wizard_probe.common_voltage(
                self._controllers, pr.get("unit_guess"))     # 台帳に無い機械は、号機の候補の電圧が同じならそれ
            info = wizard_probe.capacity_axes(meta.get("capacity"), meta.get("voltage"), mach_v, axes)
            by_amr = info["axes"]
            cap = info["cap"]
            if by_amr:
                why.append(info["note"] + f" → 機械の 2165 が {info['cap']} の軸は "
                           + "・".join(self._axis_letter(k) for k in by_amr) + "軸")
            else:
                why.append(info["note"] + "（機械の 2165 から容量を調べても、軸を1つに絞れませんでした）")
        if by_amr:
            cands = by_amr
        cands, narrowed = wizard_probe.narrow_by_motor_id(cands, axes, typed_id)
        if narrowed:
            why.append(f"機械の 2020 が入力の仮モーター {str(typed_id).strip()} と同じ軸は "
                       + "・".join(self._axis_letter(k) for k in cands) + "軸")
        return {"cands": cands, "why": why, "prod": prod, "n": 0, "inp": inp, "cap": cap}

    def _start_axis_detect(self, f, pr):
        """製品の軸を決める（読むだけ）。順序: ①機械の各軸の 2165（アンプ最大電流）が、製品データ自身の 2165、
        無ければ製品の容量(+電圧を機械の電圧に読み替え)と同じ軸 → ②機械の 2020 が画面の仮モーター番号と同じ軸
        → ③製品の値と機械の値の一致数 → ④候補だけ人が選ぶ。軸は 2165 で決める（2020 だけでは決めない）。"""
        self._set_axis_pick_visible(False)
        ctx = self._axis_cands(f, pr, self.e_motor_id.text())
        cands, inp = ctx["cands"], ctx.pop("inp")
        if len(cands) == 1:
            self._axis_finish(ctx, cands[0])
            return
        nums = wizard_probe.pick_numbers(*inp) if inp else []
        if not nums or not cands or not pr.get("host"):
            self._axis_finish(ctx, 0)
            return
        ctx["n"] = len(nums)
        factory = self._probe_client_factory or (
            lambda st: focas_client.make_client(st, log_path=str(app_dir() / "focas_helper.log")))
        job = _AxisProbeJob(self.settings, factory, pr["host"], nums, cands)
        job.done_axis.connect(lambda res, c=ctx: self._axis_detected(res, c))
        self._axis_job = job
        job.start()

    def _axis_detected(self, res, ctx):
        """③ 製品の値と機械の各候補軸の値の一致数で決める。決まらなければ ④ へ。"""
        counts = wizard_probe.count_matches(ctx["prod"], res) if res else {}
        ctx["counts"] = counts
        ax = wizard_probe.decide_axis(counts)
        if ax and ax in ctx["cands"]:
            ctx["why"].append(f"製品らしい値 {ctx['n']} 個中 {counts[ax]} 個が一致する軸（2位との差が明確）は "
                              f"{self._axis_letter(ax)}軸")
        self._axis_finish(ctx, ax if ax in ctx["cands"] else 0)

    def _axis_finish(self, ctx, ax):
        """軸を決めて 2020 を仮モーターの番号に入れる。①〜③で決まらなくても人に選ばせず、決めた規則（break_tie）で
        必ず1つ決める。同じ容量の軸が他にもあるときは、［変える］で選び直せるように一覧（cmb_axis_pick）を用意しておく。"""
        pr = self._machine_probe
        if self._probe_closed or not pr or self._motor_id_by_user or self.cmb_motor.currentData() != "temp":
            return
        axes = pr.get("axes") or {}
        sel = self._selected_files()
        usable = [k for k in ctx["cands"] if wizard_probe._clean((axes.get(k) or {}).get("motor_id"))]
        tie = ""
        narrowed = bool(ctx.get("cap")) or len(ctx["cands"]) < len(axes)
        if not (ax and wizard_probe._clean((axes.get(ax) or {}).get("motor_id"))) and not narrowed and sel:
            # 容量で絞れない（製品の容量が分からない）: はじめてモードと同じく、モーター番号（2020）が製品と同じ軸 →
            # ギヤ比も同じ軸。どちらも無ければ若い番号の軸に決めず、人に選んでもらう（2026-12-12 利用者）
            from . import easy_machine_in as EMI
            pid = (wizard_probe.product_motor_ids(sel[:1]) or [""])[0]
            same = [k for k in usable if pid and wizard_probe._clean((axes.get(k) or {}).get("motor_id")) == str(pid)]
            try:
                gear = EMI.file_gear(sel[0])
            except Exception:
                gear = ""
            by_gear = [k for k in same if gear and f"{(axes.get(k) or {}).get('g2084')}/{(axes.get(k) or {}).get('g2085')}" == gear]
            if same:
                ax = (by_gear or same)[0]
                tie = (f"モーター番号が製品と同じ（{pid}）" + (f"・ギヤ比も同じ（{gear}）" if ax in by_gear else "")
                       + f"の {self._axis_letter(ax)} 軸にしました。違えば［変える］で選べます")
            else:
                self._fill_axis_pick(usable, usable[0] if usable else 0)
                self.cmb_axis_pick.setCurrentIndex(0)
                self._set_axis_pick_visible(self.cmb_axis_pick.count() > 1)
                self.lbl_auto.setText("製品の容量が分からず、モーター番号が同じ軸もありません。使う軸を選んでください（仮モーターなら、付けた軸）")
                self.lbl_auto.setVisible(True)
                return
        if not (ax and wizard_probe._clean((axes.get(ax) or {}).get("motor_id"))):
            ax, pool, how = wizard_probe.break_tie(usable, ctx.get("counts"))
            if ax:
                if len(pool) > 1:
                    tie = ("・".join(self._axis_letter(k) for k in pool)
                           + f" が同じ条件だったので {self._axis_letter(ax)} に決めました（{how}）。違えば［変える］で選べます")
                elif len(usable) > 1:
                    tie = f"{self._axis_letter(ax)} に決めました（{how}）。違えば［変える］で選べます"
        mid = wizard_probe._clean((axes.get(ax) or {}).get("motor_id")) if ax else ""
        if ax and mid:
            self._decided_axis = self._axis_letter(ax)
            self.e_motor_id.setText(mid)
            self._pick_why = tie or (ctx["why"][-1] if ctx["why"] else "")
            msg = (" → ".join(ctx["why"]) + (" → " if ctx["why"] else "")
                   + f"{mid} が付いている{self._axis_letter(ax)}軸に決めました（違えば直してください）")
            if tie:
                msg += "\n" + tie
            self.lbl_auto.setText((self.lbl_auto.text() + "\n" if self.lbl_auto.isVisible() and self.lbl_auto.text()
                                   else "") + msg)
            self.lbl_auto.setVisible(True)
            self._fill_axis_pick(usable, ax)
            self._update_candidates()
            self._set_axis_pick_visible(self.cmb_axis_pick.count() > 1)
            return
        self.lbl_auto.setText((self.lbl_auto.text() + "\n" if self.lbl_auto.isVisible() and self.lbl_auto.text()
                               else "") + "軸を決められませんでした（機械の軸の 2020 が読めません）: " + " → ".join(ctx["why"]))
        self.lbl_auto.setVisible(True)

    def _fill_axis_pick(self, usable, ax):
        """［変える］で出す一覧: 同じ容量（これまでの絞り込みで残った）軸だけ。1つしか無ければ空。"""
        self.cmb_axis_pick.blockSignals(True)
        self.cmb_axis_pick.clear()
        if len(usable) > 1:
            axes = (self._machine_probe or {}).get("axes") or {}
            self.cmb_axis_pick.addItem("（軸を変えるときだけ選んでください）", "")
            for text, k, m in wizard_probe.axis_choices(axes, self._axis_letter, only=usable):
                self.cmb_axis_pick.addItem(text, m)
            self.cmb_axis_pick.setCurrentIndex(
                next((n for n in range(self.cmb_axis_pick.count())
                      if self.cmb_axis_pick.itemText(n).startswith(self._axis_letter(ax))), 0))
        self.cmb_axis_pick.blockSignals(False)

    # ----- 2軸テーブル（傾斜＋回転の2製品）: 製品ごとに同じ決め方で軸を決める（読むだけ） -----
    def _motor_edit(self, pos):
        return self.e_motor_id if pos == 0 else self.e_motor_id2

    def _apply_probe_multi(self, sel, pr):
        """2つの製品それぞれについて、軸とモーター（製品／仮）を決める。順序は1製品のときと同じ:
        **まず軸を機械の 2165（容量）で決め**（2020 では決めない）、同じ容量の軸が複数のときだけ値の一致数、
        それでも残れば順に割り当てる。モーター判定は、軸を決めた**あと**、その軸の 2020 が製品の 2020 と同じか。
        2つが同じ軸にならないようにする。"""
        kinds = [f.get("kind") for f in sel]
        if len(sel) != 2 or len(set(kinds)) != 2 or not (pr.get("axes") or {}) or self._motor_id_by_user:
            return
        key = tuple((f.get("path") or f.get("name") or "", f.get("kind")) for f in sel)
        if key == self._auto_key:
            return
        self._auto_key = key
        self._decided_axes, self._motor_kind, self._mx = {}, {}, None
        pids = wizard_probe.product_motor_ids(sel)
        items = []
        for pos, f in enumerate(sel):
            it = {"f": f, "kind": f["kind"], "eff": "", "pid": pids[pos], "axis": 0, "cands": [], "rest": [],
                  "why": [], "prod": {}, "inp": None, "tried": False, "picked": False, "motor_note": "", "cap": ""}
            it.update(self._axis_cands(f, pr, self._motor_edit(pos).text()))
            items.append(it)
        self._mx = {"items": items, "busy": False, "conflict": []}
        self._mx_step()

    def _mx_step(self):
        """同じ軸にならないよう候補を絞り直し、まだ決まらない製品があれば、1製品ずつ値の一致数を読む（読むだけ）。"""
        mx = self._mx
        pr = self._machine_probe
        if mx is None or mx["busy"] or self._probe_closed or not pr:
            return
        items = mx["items"]
        dec, rest, conflict = wizard_probe.resolve_distinct(
            [it["cands"] for it in items], [it["axis"] for it in items])
        for it, a, r in zip(items, dec, rest):
            it["axis"], it["rest"] = a, r
        mx["conflict"] = conflict
        for pos, it in enumerate(items):
            if it["axis"] or len(it["rest"]) < 2 or it["tried"] or pos in conflict:
                continue
            it["tried"] = True
            inp = it.get("inp")
            nums = wizard_probe.pick_numbers(*inp) if inp else []
            if not nums or not pr.get("host"):
                continue
            it["n"] = len(nums)
            mx["busy"] = True
            factory = self._probe_client_factory or (
                lambda st: focas_client.make_client(st, log_path=str(app_dir() / "focas_helper.log")))
            job = _AxisProbeJob(self.settings, factory, pr["host"], nums, list(it["rest"]))
            job.done_axis.connect(lambda res, p=pos: self._mx_detected(res, p))
            self._axis_job = job
            self._axis_jobs.append(job)
            job.start()
            return
        # 値でも決まらないときは、人に選ばせず自動で割り当てる（同じ軸は2回使わない）:
        # 番号が最も小さい（若い）軸から順に仮に決める（違えば［変える］で、同じ容量の軸から選べる）
        used = {it["axis"] for it in items if it["axis"]}
        left = [i for i, it in enumerate(items) if not it["axis"] and i not in conflict and it["rest"]]
        picks = {}
        if left:                                   # 残りは machine_decide.choose_axes と同じ規則（若い順・同じ軸にしない）
            sel = self._selected_files()
            mach_v = wizard_probe.norm_voltage(next((c.voltage for c in self._controllers
                                                     if str(c.unit) == str(pr.get("unit") or "")), "")
                                               or wizard_probe.common_voltage(self._controllers, pr.get("unit_guess")))
            prods = [{"cap": (sel[i].get("meta") or {}).get("capacity", ""),
                      "voltage": wizard_probe.norm_voltage((sel[i].get("meta") or {}).get("voltage")),
                      "motor_id": self._motor_edit(i).text().strip(), "values": items[i].get("prod") or {}} for i in left]
            for i, r in zip(left, machine_decide.choose_axes(prods, pr, mach_v)):
                if r["axis"]:
                    picks[i] = 1 + machine_decide.AXES.index(r["axis"])
        from . import easy_machine_in as EMI
        ax_info = pr.get("axes") or {}

        def mgear(a):
            g = ax_info.get(a) or {}
            return f"{g.get('g2084')}/{g.get('g2085')}" if g.get("g2084") and g.get("g2085") else ""
        for i in left:
            pool = [a for a in items[i]["rest"] if a not in used]
            if not pool:
                continue
            # はじめてモードと同じ決め方（easy_machine_in.decide_rows。2026-12-12 利用者）:
            # 容量で絞れた軸 → モーター番号（2020）が製品と同じ軸 → ギヤ比（2084/2085）も同じ軸。
            # 容量が分からず、モーター番号が同じ軸も無いときは、若い番号の軸に決めない（人が選ぶ）
            pid = str(items[i].get("pid") or "").strip()
            same = [a for a in pool if pid and str((ax_info.get(a) or {}).get("motor_id") or "").strip() == pid]
            try:
                gear = EMI.file_gear(items[i]["f"])
            except Exception:
                gear = ""
            by_gear = [a for a in (same or pool) if gear and mgear(a) == gear]
            narrowed = bool(items[i].get("cap")) or len(items[i]["rest"]) < len(ax_info)
            if same:
                ax = (by_gear or same)[0]
                items[i]["why"].append(f"機械のモーター番号が製品と同じ（{pid}）" + ("・ギヤ比も同じ（" + gear + "）" if ax in by_gear else "")
                                       + "軸にしました")
            elif picks.get(i) in pool and narrowed:
                ax = (by_gear[0] if by_gear and by_gear[0] in pool else picks[i])
                items[i]["why"].append((f"同じ容量の軸が{len(items[i]['rest'])}つ残ったので、番号が最も小さい（若い）軸から割り当てました")
                                       if ax not in by_gear else "ギヤ比が同じ（" + gear + "）軸にしました")
            elif narrowed:
                ax = by_gear[0] if by_gear else min(pool)
                items[i]["why"].append(("ギヤ比が同じ（" + gear + "）軸にしました") if by_gear else
                                       f"同じ容量の軸が{len(items[i]['rest'])}つ残ったので、番号が最も小さい（若い）軸から割り当てました")
            else:
                items[i]["why"].append("製品の容量が分からず、モーター番号が同じ軸もありません。使う軸を選んでください（仮モーターなら、付けた軸）")
                continue
            items[i]["axis"] = ax
            used.add(ax)
        self._mx_apply()

    def _mx_detected(self, res, pos):
        mx = self._mx
        if mx is None or self._probe_closed:
            return
        mx["busy"] = False
        it = mx["items"][pos]
        if not it["axis"]:
            counts = wizard_probe.count_matches(it["prod"], res) if res else {}
            ax = wizard_probe.decide_axis(counts)
            if ax and ax in it["rest"]:
                it["axis"] = ax
                it["why"].append(f"製品らしい値 {it.get('n', 0)} 個中 {counts[ax]} 個が一致する軸（2位との差が明確）は "
                                 f"{self._axis_letter(ax)}軸")
        self._mx_step()

    def _pick_axis_multi(self, pos):
        """決められなかった製品の軸を、人が一覧から1回選んだ。もう片方は、その軸を除いて決め直す。"""
        mx = self._mx
        if mx is None:
            return
        cmb = (self.cmb_axis_pick, self.cmb_axis_pick2)[pos]
        axn = cmb.currentData()
        if not axn:
            return
        it = mx["items"][pos]
        if any(o["axis"] == int(axn) for o in mx["items"] if o is not it):
            return                                       # もう片方の製品が使っている軸は選べない
        it["axis"], it["picked"] = int(axn), True
        it["why"].append("人が選びました")
        it["human"] = True
        if mx["busy"]:
            self._mx_apply()
        else:
            self._mx_step()

    def _mx_apply(self):
        """決まった軸を、書く先（②の割当）・モーターの判定・仮モーターの番号・根拠の表示・選び直しの一覧へ反映する。"""
        mx, pr = self._mx, self._machine_probe
        if mx is None or not pr or self._probe_closed:
            return
        items, axes = mx["items"], pr.get("axes") or {}
        forced = self.cmb_motor.currentData() if self._motor_by_user else ""
        for it in items:                                   # モーター判定: 軸を決めたあと、その軸の 2020 が製品と同じか
            ax = it["axis"]
            mid = wizard_probe._clean((axes.get(ax) or {}).get("motor_id")) if ax else ""
            if ax and mid and it["pid"]:
                it["eff"] = "product" if mid == it["pid"] else "temp"
                it["motor_note"] = (f"{self._axis_letter(ax)}軸の 2020（{mid}）が製品と同じなので製品のモーター"
                                    if it["eff"] == "product" else
                                    f"{self._axis_letter(ax)}軸の 2020 は {mid}・製品は {it['pid']} で違うので社内の仮モーター")
            else:
                it["eff"], it["motor_note"] = "", ""
            if forced:
                it["eff"] = forced
        effs = [it["eff"] for it in items]
        if not self._motor_by_user and all(effs):
            self._motor_kind = {}
            if len(set(effs)) == 1:
                self.cmb_motor.setCurrentIndex(self.cmb_motor.findData(effs[0]))
            else:                                          # 片方だけ仮モーター。画面は「仮モーター」、製品ごとの区別は持つ
                self.cmb_motor.setCurrentIndex(self.cmb_motor.findData("temp"))
                self._motor_kind = {it["kind"]: it["eff"] for it in items}
        self._decided_axes = {}
        parts, picks = [], []
        for pos, it in enumerate(items):
            ax = it["axis"]
            mid = wizard_probe._clean((axes.get(ax) or {}).get("motor_id")) if ax else ""
            if ax:
                self._decided_axes[it["kind"]] = self._axis_letter(ax)
            head = f"{it['kind']}: "
            chain = " → ".join(it["why"])
            if ax:
                parts.append(head + chain + f" → {self._axis_letter(ax)}軸に決めました"
                             + (f"（{it['motor_note']}）" if it["motor_note"] else ""))
                if it["eff"] == "temp" and mid and (it["picked"] or not self._motor_id_by_user):
                    self._motor_edit(pos).setText(mid)
            else:
                parts.append(head + "軸を決められませんでした: " + chain)
                picks.append(pos)
        if mx["conflict"]:
            caps = {it["cap"] for it in items if it["cap"]}
            cap = next(iter(caps)) if len(caps) == 1 else "同じ容量"
            n = len({k for i in mx["conflict"] for k in items[i]["rest"]})
            un = str(pr.get("unit") or "")
            parts.append(f"{un + '号機' if un else 'この機械'}には2軸とも載りません（{cap} の軸が{n}つしかありません）。"
                         "どちらも決めていません")
        text = ("機械から読んで自動で決めました（違えば直してください）: " + "／".join(parts)) if parts else ""
        for pos, cmb in enumerate((self.cmb_axis_pick, self.cmb_axis_pick2)):
            it = items[pos]
            same = list(dict.fromkeys(list(it["cands"]) + ([it["axis"]] if it["axis"] else [])))
            choices = wizard_probe.axis_choices(pr.get("axes"), self._axis_letter, only=same) \
                if (pos not in mx["conflict"] and len(same) > 1) else []
            cmb.blockSignals(True)
            cmb.clear()
            if choices:
                cmb.addItem(f"{it['kind']}の軸を変えるときだけ選んでください" if it["axis"] else
                            f"{it['kind']}の軸を選んでください（機械から決められませんでした）", 0)
                for t, k, _m in choices:
                    cmb.addItem(t, k)
                if it["axis"]:
                    cmb.setCurrentIndex(next((n for n in range(cmb.count()) if cmb.itemData(n) == it["axis"]), 0))
            cmb.blockSignals(False)
            self._set_row_visible(cmb, bool(choices))
            lab = self.fm.labelForField(cmb)
            if lab is not None and choices:
                lab.setText(f"{it['kind']}の軸は？（機械の各軸の 2020）")
        self.lbl_auto.setText(text)
        self.lbl_auto.setVisible(bool(text))
        self._pick_why = "／".join(f"{it['kind']}: {it['why'][-1]}" for it in items if it["axis"] and it["why"])
        self._update_candidates()

    def done(self, r):
        self._stop_probe()
        super().done(r)

    def _axis_letter(self, k):
        names = (self._machine_probe or {}).get("axis_names") or []
        if 1 <= k <= len(names) and names[k - 1]:
            return str(names[k - 1])
        return nc_param.axis_name(k)

    def _refresh_conn(self):
        pr = self._machine_probe
        if pr:
            self.lbl_conn.setText(wizard_probe.conn_text(pr, self._axis_letter))
            self.lbl_conn.setStyleSheet("color:#166534; font-weight:bold;")
            return
        cu = self._connected_unit()
        self.lbl_conn.setText(
            (f"● 機械につながっています: {cu}号機（台帳）" if cu else "○ 機械は、まだつながっていません（③でつなぎます）"))
        self.lbl_conn.setStyleSheet("color:#166534; font-weight:bold;" if cu else "color:#64748b;")

    def _apply_probe(self):
        """製品の 2020 と機械の各軸の 2020 を比べ、モーター（製品／仮）と仮の番号・軸を自動で決める。
        決めるのは選んだ製品データごとに1回だけ。人が触った欄は上書きしない。"""
        pr = self._machine_probe
        sel = self._selected_files()
        if len(sel) != 2 and (self._mx is not None or self._decided_axes or self._motor_kind):
            self._mx, self._decided_axes = None, {}         # 2製品でなくなった: 製品ごとの判定は捨てる
            self._motor_kind = {}
            self._set_row_visible(self.cmb_axis_pick2, False)
        if pr and len(sel) == 2:
            return self._apply_probe_multi(sel, pr)         # 2軸テーブル: 製品ごとに決める
        if not pr or len(sel) != 1:
            return
        key = (sel[0].get("path") or sel[0].get("name") or "", sel[0].get("kind"))
        if key == self._auto_key:
            return
        pid = wizard_probe.product_motor_id(sel)
        if not pid:
            return
        dec = wizard_probe.decide(pr.get("axes") or {}, pid)
        if not dec["kind"]:
            return
        self._auto_key = key
        notes = []
        if not self._motor_by_user:
            self.cmb_motor.setCurrentIndex(self.cmb_motor.findData(dec["kind"]))
            if dec["kind"] == "product":
                ax = "・".join(self._axis_letter(k) for k in dec["axes"])
                notes.append(f"{ax}軸の 2020 が製品と同じ（{pid}）なので「製品のモーター」にしました")
            else:
                notes.append(f"機械のどの軸の 2020 も製品の番号（{pid}）と違うので「社内の仮モーター」にしました")
        if dec["kind"] == "temp" and dec["temp_id"] and not self._motor_id_by_user \
                and self.cmb_motor.currentData() == "temp":
            self.e_motor_id.setText(dec["temp_id"])
            notes.append(f"{self._axis_letter(dec['axis'])}軸の {dec['temp_id']} を仮モーターの番号に入れました")
        self._update_candidates()
        if dec["kind"] == "product" and len(dec["axes"]) == 1 and pr.get("unit"):
            letter = self._axis_letter(dec["axes"][0])
            for i, (c, asg) in enumerate(self._cand):          # 同じ号機・同じ軸の候補があれば選んでおく
                if str(c.unit) == pr["unit"] and [nc_param.axis_name(seiban_flow_axis(a)) for a in asg] == [letter]:
                    self.cmb_ctrl.setCurrentIndex(self.cmb_ctrl.findData(i))
                    self._auto_sel = (str(c.unit), list(asg))
                    break
        if notes:
            self.lbl_auto.setText("機械から読んで自動で決めました（違えば直してください）: " + "／".join(notes))
            self.lbl_auto.setVisible(True)
        if dec["kind"] == "temp" and not dec["temp_id"] and not self._motor_id_by_user \
                and self.cmb_motor.currentData() == "temp":
            self._start_axis_detect(sel[0], pr)             # 番号が決まらない → 容量(2165)→2020→値の一致 で軸を決める（読むだけ）

    # ----- 補助 -----
    def _with_browse(self, line, slot):
        w = QtWidgets.QWidget(); h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(line, 1)
        b = QtWidgets.QPushButton("参照..."); b.clicked.connect(slot)
        h.addWidget(b)
        return w

    def _dir_row(self, line, key):
        """フォルダ入力＋参照ボタン。参照で選んだら即保存する。"""
        w = QtWidgets.QWidget(); h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0); h.addWidget(line, 1)
        b = QtWidgets.QPushButton("参照...")
        b.clicked.connect(lambda: self._browse_dir(line, key))
        h.addWidget(b)
        return w

    def _browse_dir(self, line, key):
        p = QtWidgets.QFileDialog.getExistingDirectory(self, "フォルダを選択", line.text())
        if p:
            line.setText(p); self._save_dirs()

    def _save_dirs(self):
        """ウィザードの場所欄を設定へ保存（詳細設定を開かなくても反映・永続化）。"""
        self.settings["param_product_dir"] = self.e_pdir.text().strip()
        self.settings["param_basic_dir"] = self.e_bdir.text().strip()
        self.settings["param_custom_dir"] = self.e_cdir.text().strip()
        try:
            from .settings import save_settings
            save_settings(self.settings)
        except Exception:
            pass
        self._refresh_basic_dir_note()

    def _abs_dir(self, key):
        # ウィザードの場所欄があればそれを優先（最新の入力値）。無ければ設定値。
        if key == "param_product_dir" and hasattr(self, "e_pdir"):
            return self.e_pdir.text().strip()
        if key == "param_basic_dir" and hasattr(self, "e_bdir"):
            return self.e_bdir.text().strip()
        if key == "param_custom_dir" and hasattr(self, "e_cdir"):
            return self.e_cdir.text().strip()
        return str(self.settings.get(key, "") or "")

    def _refresh_basic_dir_note(self):
        bd = self._abs_dir("param_basic_dir")
        pd = self._abs_dir("param_product_dir")
        miss = []
        if not pd or not Path(pd).is_dir():
            miss.append("製品データの場所")
        if not bd or not Path(bd).is_dir():
            miss.append("BASICの場所")
        if miss:
            self.lbl_basic_dir.setText(
                "※ " + "・".join(miss) + " が未設定か、見つかりません。上の「場所」欄で指定してください。")
        else:
            self.lbl_basic_dir.setText(f"製品データ: {pd}　／　BASIC: {bd}")

    def _update_guide(self, *_):
        """『次にやること』を状態から自動表示（誰でも迷わないライブガイド）。"""
        pd = self._abs_dir("param_product_dir")
        sel = self._selected_files()
        ok = False
        if not (pd and Path(pd).is_dir()):
            msg = "まず『場所』で製品データのフォルダを指定してください（右上の▶で開きます）"
        elif not self._files:
            msg = "受注番号を入れて『探す』を押してください（特注/DDは『型式で探す』）"
        elif not sel:
            msg = "見つかった中から、作るもの（傾斜／回転）にチェックを入れてください"
        elif any(f["meta"].get("system", "FANUC") != "FANUC" for f in sel):
            msg = "⚠ FANUC以外が選ばれています。FANUC製品だけにチェックしてください"
        elif self.cmb_ctrl.currentData() in (None, -1):
            msg = "② 制御装置（号機）を選んでください"
        elif not self.e_basic.text().strip():
            msg = "③ 使うBASIC を指定してください（号機を選ぶと自動で入ります）"
        elif not self.e_out.text().strip():
            msg = "③ 出力先 を指定してください（機械へ直接書くなら、出力先は要りません）"
        elif not self.e_seiban.text().strip():
            msg = "③ 受注伝票番号（出力ファイル名用）を入れてください"
        else:
            msg, ok = ("準備ができました。右下の『作成 → 出力先』（ファイルを作る）か、"
                       "『機械へ直接書く…』（LANでつないだ機械へ書く）を押してください"), True
        self.lbl_guide.setText(("✓ " if ok else "▶ ") + "次にやること： " + msg)
        self.lbl_guide.setStyleSheet(
            "padding:6px; border-radius:4px; "
            + ("background:#dcfce7; color:#166534; font-weight:bold;" if ok
               else "background:#eff6ff; color:#1d4ed8;"))
        if hasattr(self, "_mode"):
            self._apply_mode()

    def _zero_params(self):
        return zero_params_for(self.settings, getattr(self, "chk_zero_indiv", None))

    def _soft_limit(self):
        """客先ソフトリミットの扱い（画面の選択 → 無ければ設定の既定）。"""
        return soft_limit_for(self.settings, getattr(self, "cmb_soft", None))

    def _soft_params(self):
        return soft_params_for(self.settings)

    def _plan(self, raw, *, values=None, axis=None, axis_values=None, common=None,
              seiban="", master_path="", focas_base=False, zero_scope=None):
        """作成の中身を1回だけ決める（プレビューと書き込みで同じものを使う）。

        以前は画面ごとに同じ処理をコピーしていて、片方だけ直す事故が起きた。
        ここを通せば、どの作成画面でも同じ順序・同じ点検になる。
        focas_base=True は、土台が「FOCAS で今取った機械の控え」のとき（機械へ直接書く）。
        """
        return plan_prepare(self, raw, values=values, axis=axis, axis_values=axis_values,
                            common=common, seiban=seiban, master_path=master_path,
                            focas_base=focas_base, zero_scope=zero_scope)

    def _basic_ok(self, master_path):
        """使うBASICの点検（どの作成画面からでも同じ確認をする）。"""
        return check_basic(self, self.settings, master_path)

    def _confirm_out(self, text, fmt, fname, master_path=""):
        """書き込む前の点検（どの作成画面からでも同じ確認をする）。"""
        out = confirm_prm(self, self.settings, text, fmt, fname, master_path)
        self._dropped_numbers = list(_LAST_DROPPED)
        return out

    def _browse_basic(self):
        start = self.e_basic.text() or self._abs_dir("param_basic_dir")
        p, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "使うBASIC .prm", start, "パラメータ (*.prm *.PRM *.DAT *.dat *.txt);;すべて (*.*)")
        if p:
            self.e_basic.setText(p)

    def _browse_out(self):
        p = QtWidgets.QFileDialog.getExistingDirectory(self, "出力先", self.e_out.text())
        if p:
            self.e_out.setText(p)

    def _open_advanced(self):
        self._save_dirs()                       # 現在の場所欄を先に保存して引き継ぐ
        dlg = ParamDialog(self.parent() or self, self.settings)
        dlg.e_seiban.setText(self.e_seiban.text().strip())
        dlg.exec()
        # 詳細画面で場所が変わっていれば、ウィザードの欄へ反映
        self.e_pdir.setText(str(self.settings.get("param_product_dir", "")))
        self.e_bdir.setText(str(self.settings.get("param_basic_dir", "")))
        self._refresh_basic_dir_note()

    def _open_viewer(self):
        """パラメータ閲覧/比較。A=使うBASIC、B=選択中の製品データ を初期値にする。"""
        a = self.e_basic.text().strip()
        sel = self._selected_files() or self._files
        # 特注(Excel)は番地一覧ビューア(製品.prm前提)では開けないので .prm/.txt のものだけ
        b = next((f["path"] for f in sel
                  if f.get("path")
                  and Path(f["path"]).suffix.lower() in (".prm", ".txt")), "")
        ParamViewerDialog(self, self.settings, file_a=a, file_b=b).exec()

    def _scan_basics(self):
        """制御装置マスタの管理（手入力 追加/編集/削除・BASICから取り込み）を開く。"""
        ControllerMasterDialog(self, self._mpath, self._abs_dir("param_basic_dir"),
                               settings=self.settings).exec()
        # マスタが変わったかもしれないので読み直して候補を更新
        self._controllers = controllers.load_controllers(self._mpath)
        self.cmb_cap.blockSignals(True)
        cur = self.cmb_cap.currentData()
        self.cmb_cap.clear(); self.cmb_cap.addItem("（自動：製品データから判定）", "")
        for c in controllers.all_capacities(self._controllers):
            self.cmb_cap.addItem(c, c)
        i = self.cmb_cap.findData(cur)
        if i >= 0:
            self.cmb_cap.setCurrentIndex(i)
        self.cmb_cap.blockSignals(False)
        self._update_candidates()

    # ----- ① 探す -----
    def search(self):
        seiban = self.e_seiban.text().strip()
        if seiban and model_standard.looks_like_model(seiban):      # 伝票番号の欄に型式（在庫品など）→ 型式の標準／型式で探す
            self.search_model_entry(seiban)
            return
        self._clear_found()
        if not seiban:
            self.lbl_found.setText("受注伝票番号を入力してください（型式だけで探すなら下の『型式で探す』）。")
            self._update_candidates(); return
        pd = self._abs_dir("param_product_dir")
        items = []
        models = set()
        # ① 製品データ(.prm) を探す（フォルダ名一致だけ＝速い）。型式が分かる。
        if pd and Path(pd).is_dir():
            items, models = self._load_product_fdicts(seiban_flow.find_seiban_files(pd, seiban))
        # ② 特注パラ＝索引から「製品の型式」で引く（特注は製番が無い）。型式がそのまま同じ物だけ（設計 3-2）
        tk_found = []
        for m in models:
            exact, _sim, _old = self._tk_find(m)
            tk_found += [p for p in exact[:1]]               # 日付が一番新しい版（社内用は同日付なら先）
        recs = tk_found
        for prod in tk_found:
            items += self._tk_axis_items(prod)
        # ③ パラメータDB（実機ダンプ由来など登録済みの変更点）も型式・受注番号で候補に
        db_hits = []
        for m in models:
            db_hits += self._db_by_model(m)
        db_hits += self._db_by_seiban(seiban)
        for e in self._dedup_entries(db_hits):
            items.append(self._db_item(e))
        if not items:
            self.lbl_found.setText(self._not_found_msg(seiban, models))
            self._update_candidates(); return
        extra = []
        if models and recs:
            extra.append(f"特注は型式 {('・'.join(sorted(models)))} とそのまま同じ物（{recs[0].get('name', '')}）を使います")
        if db_hits:
            extra.append("DB＝登録済みの変更点（実機から読み取った値など）")
        note = ("見つかったものにチェックを入れてください（両方／必要な方）"
                + (f"　※{' / '.join(extra)}" if extra else ""))
        self._show_items(items, note)

    def _load_product_fdicts(self, fdicts):
        """製品データのファイル（{kind,prefix,path,name}）を読んで meta を付ける。戻り値 (items, 型式の集合)。
        受注番号で探したときと、型式で探して選んだとき（use_product_group）で同じ読み方にする。"""
        items, models = [], set()
        for fdict in fdicts:
            try:
                text = Path(fdict["path"]).read_text(encoding="cp932", errors="replace")
            except Exception:
                text = ""
            fdict["meta"] = seiban_flow.read_product_meta(
                text, kind=fdict["kind"], motor_caps=self._motor_caps)
            if fdict["meta"].get("model"):
                models.add(fdict["meta"]["model"])
            items.append(fdict)
        try:                                        # 製品に出た新しいモーターを、モーター番号表へ自動で足す（根拠「製品データ」。手の行は触らない）
            from . import motor_auto
            _skip = motor_auto.dd_ids(self._tk_products())
            _props = [p for f in items for p in motor_auto.propose_from_product_meta(f["meta"], _skip)]
            if _props:
                _mt = _motor_table_path(self.settings)
                _res = motor_auto.apply(_mt, _props)
                _note = motor_auto.note(_res)
                if _note:
                    self.warnings = getattr(self, "warnings", []) + [_note]
                    if _res.get("added") or _res.get("filled"):
                        self._motor_table = seiban_flow.load_motor_table(_mt)
        except Exception:                           # noqa: BLE001
            pass
        return items, models

    def _fit_found(self, simple=None):
        """かんたん表示の一覧は高さ150まで。モーターの注意が出ているときは広げる（150だと注意が2行しか見えなかった）。"""
        if simple is not None:
            self._found_simple = simple
        warn = self.found_box.findChild(QtWidgets.QLabel, "motor_cautions") is not None
        low, high = (230, 280) if warn else (0, 150)
        self.found_scroll.setMinimumHeight(low if getattr(self, "_found_simple", False) else 0)
        self.found_scroll.setMaximumHeight(high if getattr(self, "_found_simple", False) else 16777215)

    def _show_items(self, items, note):
        self.lbl_found.setText(note)
        try:                                        # 間違うと壊れるモーター（バッテリーレス・ブレーキ付きなど）は、製品が決まった直後に大きく出す
            cs = cautions.cautions_for(items)
            if cs:
                box = QtWidgets.QLabel(cautions.text_of(cs))
                box.setWordWrap(True)
                box.setObjectName("motor_cautions")
                box.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop)   # 枠が高いときも、文は上から
                box.setSizePolicy(QtWidgets.QSizePolicy.Policy.Preferred, QtWidgets.QSizePolicy.Policy.MinimumExpanding)   # 折り返しの高さを確保（字が上下で欠けた 12-19）
                box.setMinimumHeight(box.fontMetrics().lineSpacing() * (cautions.text_of(cs).count("\n") + 3) + 24)
                red = any(c["level"] == "stop" for c in cs)
                box.setStyleSheet("background:%s; color:%s; border:2px solid %s; border-radius:6px; padding:8px; font-weight:bold;"
                                  % (("#FEF2F2", "#B91C1C", "#DC2626") if red else ("#FFFBEB", "#92400E", "#F59E0B")))
                self.found_lay.addWidget(box)
        except Exception:                           # noqa: BLE001  注意の表示で製品選びを止めない
            pass
        for fdict in items:
            self.found_lay.addWidget(self._make_found_checkbox(fdict))
            self._files.append(fdict)
        self._fit_found()
        if len(items) == 1 and items[0].get("meta", {}).get("system", "FANUC") == "FANUC":
            items[0]["chk"].setChecked(True)           # 1件だけなら、チェックも自動で入れる
        if self._normal and self._two_kinds_found():
            # 2軸の製品: 傾斜も回転も初めは選ばない。「今回使うもの（傾斜だけ／回転だけ／両方）」を人が押してから号機を絞る
            # （2026-12-12 利用者「2軸前提にしない」。黙って両方にすると、2軸とも載る号機しか出なかった）
            for f in self._files:
                if f.get("chk") is not None:
                    f["chk"].blockSignals(True)
                    f["chk"].setChecked(False)
                    f["chk"].blockSignals(False)
            models = {str((f.get("meta") or {}).get("model") or "").strip().upper() for f in self._files}
            if self._which_pref and self._which_model and self._which_model in models:
                self._on_which(self._which_pref)
                self.lbl_which.setToolTip(f"測定の画面の測り方（{'傾斜' if self._which_pref == 'tilt' else '回転'}）に合わせました。変えるときは押し直してください")
                return
        self._update_candidates()
        self._apply_probe()

    # ----- 型式で探して選ぶ（修理品など受注伝票番号が無いとき。2026-12-05 利用者）-----
    def product_pick_rows(self, model):
        """一覧に混ぜる、特注パラ（Excel）・登録(DB)の行（product_search の行と同じ形）。"""
        from . import product_search as PS
        loop = (self.settings.get("closed_loop_number", "1815"), int(self.settings.get("closed_loop_bit", 1)),
                int(self.settings.get("closed_loop_full", 1)))
        rows = self._tk_groups(model, loop)
        rows += [PS.group_from_item(self._db_item(e), "登録(DB)", loop)
                 for e in self._dedup_entries(self._db_by_model(model))]
        return rows

    def product_pick_args(self, model):
        from . import product_search as PS
        return dict(folder=self._abs_dir("param_product_dir") or "", query=model,
                    index_path=str(self.settings.get("product_list_index") or (app_dir() / PS.INDEX_NAME)),
                    motor_caps=self._motor_caps,
                    loop=(self.settings.get("closed_loop_number", "1815"), int(self.settings.get("closed_loop_bit", 1)),
                          int(self.settings.get("closed_loop_full", 1))),
                    extra_rows=self.product_pick_rows)

    # ----- 型式の標準（伝票番号の無い在庫品。2026-12-05 利用者が決定）-----
    def model_standard_path(self):
        return str(self.settings.get("model_standard_csv") or model_standard.default_path())

    def standard_group(self, rec):
        """標準の1行 → 一覧の1行（product_search の形）。もとのファイル・特注・登録が見つからなければ None。"""
        from . import product_search as PS
        if not rec:
            return None
        src = rec.get("出どころ") or "製品データ"
        loop = (self.settings.get("closed_loop_number", "1815"), int(self.settings.get("closed_loop_bit", 1)),
                int(self.settings.get("closed_loop_full", 1)))
        if src == "特注パラ":
            for prod in self._tk_products():
                if prod.get("path", "") == rec.get("特注の場所", ""):
                    return PS.group_from_items(self._tk_axis_items(prod), "特注パラ", loop, self._tk_note(prod))
            return None
        if src == "登録(DB)":
            for e in self._db_entries:
                if str(e.id) == str(rec.get("登録の番号", "")):
                    return PS.group_from_item(self._db_item(e), "登録(DB)", loop)
            return None
        files = {k: rec.get(c, "") for k, c in (("傾斜", "傾斜のファイル"), ("回転", "回転のファイル")) if rec.get(c)}
        if not files or not all(Path(p).is_file() for p in files.values()):
            return None
        return {"model": rec.get("型式", ""), "files": files, "seiban": rec.get("もとの伝票", ""), "seibans": [],
                "count": 1, "two_axis": len(files) >= 2, "fanuc": True, "axes": [], "level": 0}

    def search_model_entry(self, model):
        """型式が入った（伝票番号が無い）: 型式の標準があればそれを入れる。無ければ型式で探す一覧を開く。"""
        rec = model_standard.lookup(model, self.model_standard_path())
        g = self.standard_group(rec)
        self.e_model.setText(model)
        if g is not None:
            self.use_product_group(g, standard=rec)
            return True
        if rec is not None:
            self.lbl_found.setText(f"{model_standard.label(rec)} のデータが見つかりません（消されたか、場所が変わりました）。一覧から選び直してください。")
        self.search_by_model()
        return False

    def use_product_group(self, g, standard=None, register=False):
        """型式で探した一覧から選んだ1行を、受注番号で探したときと同じ形で①に入れる（その先は今までどおり）。
        standard: 型式の標準から入れたとき、その行（文に出す）。register: 選んだものを、この型式の標準にする。"""
        if register:
            try:
                standard = model_standard.register(g, path=self.model_standard_path())
            except OSError as e:
                self.warnings = getattr(self, "warnings", []) + [f"型式の標準を保存できませんでした: {e}"]
        self._clear_found()
        if g.get("item"):                                # 特注パラ・登録(DB)
            items = list(g.get("items") or [g["item"]])
            note = f"型式から選んだ {g.get('source')} の値です（出力名用に受注伝票番号も入れられます）。"
        else:
            fds = [{"kind": k, "prefix": seiban_flow.KIND_PREFIX[k], "path": p, "name": Path(p).name}
                   for k, p in sorted(g["files"].items(), key=lambda kv: ("傾斜", "回転").index(kv[0]))]   # T,R の順（受注番号で探したときと同じ）
            items, _models = self._load_product_fdicts(fds)
            self.e_seiban.setText(str(g.get("seiban") or ""))
            more = f"（同じ中身 {g['count']}件のうち、いちばん新しいもの）" if g.get("count", 1) > 1 else ""
            note = (f"型式から選んだ製品データ: もとの受注伝票 {g.get('seiban')}{more}。"
                    "見つかったものにチェックを入れてください（両方／必要な方）")
        if standard:
            note = (f"{model_standard.label(standard)} を入れました。選び直すときは『型式で探す』を押してください。"
                    "見つかったものにチェックを入れてください（両方／必要な方）")
        if g.get("model"):
            self.e_model.setText(g["model"])
        self._picked_group = g
        self._show_items(items, note)

    def search_by_model(self):
        """型式で製品データ（T/R）・特注パラ・登録(DB)を探して一覧を出し、1つ選ぶ（受注番号が無い修理品など）。"""
        model = self.e_model.text().strip()
        if not model:
            self.lbl_found.setText("型式を入力してください。")
            return
        from .product_pick_ui import ProductPickDialog
        dlg = ProductPickDialog(self, **self.product_pick_args(model))
        if dlg.exec() == QtWidgets.QDialog.Accepted and dlg.chosen:
            self.use_product_group(dlg.chosen, register=dlg.make_standard)

    def _clear_found(self):
        for f in self._files:
            if f.get("row") is not None:
                f["row"].setParent(None)
            elif f.get("chk"):
                f["chk"].setParent(None)
        self._files = []

    @staticmethod
    def _dedup_recs(recs):
        seen, out = set(), []
        for r in recs:
            k = (r.get("path", ""), r.get("sheet", ""))
            if k in seen:
                continue
            seen.add(k); out.append(r)
        return out

    def _not_found_msg(self, seiban, models):
        pd = self._abs_dir("param_product_dir")
        if not pd or not Path(pd).is_dir():
            return ("製品データの場所が未設定です。上の「場所」欄で指定してください。"
                    "（特注パラだけ探すなら『型式で探す』）")
        base = f"受注伝票番号『{seiban}』の製品データ・登録(DB)が見つかりませんでした。"
        if not self._custom_index:
            return base + "\n特注パラを使うなら『索引を更新』を押してから『型式で探す』を押してください。"
        return base + "\n特注パラ・登録(DB)は『型式で探す』で型式から探せます。"

    # ----- 特注パラ（段3。設計 3-1〜3-5。索引は tokuchu.py）-----
    def _tk_products(self):
        return self._tk_index.get("products", [])

    def _tk_rebuild(self, cd, full=False):
        """特注フォルダを読んで索引を作り直す。full でなければ、変わった Excel だけ読み直す。"""
        old = None if full else self._tk_index
        idx = tokuchu.build_index(cd, old_index=old)
        if self._cindex_path:
            p = Path(self._cindex_path)
            if p.parent and not p.parent.exists():
                p.parent.mkdir(parents=True, exist_ok=True)
            tokuchu.write_index(self._cindex_path, idx)
        self._tk_index = idx
        self._custom_index = idx["products"]

    def _tk_refresh_if_stale(self):
        """Excel が増えた・変わったときだけ、その分を読み直す（『索引を更新』の押し忘れで古くならない）。
        共有ドライブが見えない（0本）ときは今の索引のまま使う。"""
        cd = self._abs_dir("param_custom_dir")
        if not cd or not Path(cd).is_dir():
            return
        try:
            if not tokuchu.scan_files(cd):
                return
            if not tokuchu.index_is_stale(self._tk_index, cd):
                return
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            try:
                self._tk_rebuild(cd)
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()
            self._refresh_cidx_note()
        except Exception as e:                                   # noqa: BLE001
            self.warnings = getattr(self, "warnings", []) + [f"特注パラの索引を更新できませんでした（今の索引のまま使います）: {e}"]

    def _tk_find(self, model):
        self._tk_refresh_if_stale()
        return tokuchu.find_products(self._tk_index, model)

    def _tk_axis_items(self, prod, choose=None):
        """1ファイル → 軸ごとの候補（傾斜, 回転の順）。"""
        axes = [a for a in ("傾斜", "回転") if a in (prod.get("axes") or {})]
        return [self._custom_item(tokuchu.axis_record(prod, a, choose=choose)) for a in axes]

    @staticmethod
    def _tk_note(prod):
        bits = []
        if prod.get("internal"):
            bits.append("社内用")
        if prod.get("no_submit"):
            bits.append("提出不可（お客さんには出さない）")
        if len(prod.get("axes") or {}) == 1:
            bits.append(f"この表は{next(iter(prod['axes']))}の分だけ（もう一方の軸は製品データの行を選ぶ）")
        for u in prod.get("unresolved", [])[:1]:
            bits.append(f"軸が決まらないシートあり（{u.get('sheet')}）")
        return "／".join(bits)

    def _tk_groups(self, model, loop):
        """型式で探した一覧に混ぜる特注パラの行。型式がそのまま同じ物 → 似た型式（「,」の前だけ同じ。自動では選ばない）の順。"""
        from . import product_search as PS
        exact, similar, _old = self._tk_find(model)
        rows = []
        for prod in exact:
            rows.append(PS.group_from_items(self._tk_axis_items(prod), "特注パラ", loop, self._tk_note(prod)))
        for prod in similar:
            note = "似た型式（型式が違います。使うなら中身を確かめてください）"
            g = PS.group_from_items(self._tk_axis_items(prod), "特注パラ", loop, note + ("／" + self._tk_note(prod) if self._tk_note(prod) else ""))
            g["similar"] = True
            rows.append(g)
        return rows

    def _tk_resolve(self, sel, title):
        """選んだ特注の中に、2020・2022・2165 の食い違いが残っていれば、どの値を使うか選んでもらう。
        選ばなければ書かない（False）。"""
        for f in sel:
            tk = f.get("tk")
            if f.get("source") != "custom" or not tk or not f.get("blocked"):
                continue
            prod = next((p for p in self._tk_products() if p.get("path") == tk.get("path")), None)
            if prod is None:
                QtWidgets.QMessageBox.warning(self, title, f"{f['kind']}: 特注パラの索引に元のファイルがありません。『索引を更新』を押してください。")
                return False
            choose = dict(tk.get("choose") or {})
            for c in tk.get("conflicts", []):
                if c.get("machine") or c["addr"] in choose:
                    continue
                labels = [f"{k}  {v}" for k, v in c["values"].items()]
                dlg = QtWidgets.QInputDialog(self)
                dlg.setWindowTitle(title)
                dlg.setLabelText(f"{f['kind']}（{f['name']}）\n\n{c['message']}\n\nどの値を使いますか？")
                dlg.setComboBoxItems(labels)
                dlg.setComboBoxEditable(False)
                dlg.setOkButtonText("この値を使う")
                dlg.setCancelButtonText("やめる")
                ok, got = dlg.exec() == QtWidgets.QDialog.Accepted, dlg.textValue()
                if not ok:
                    return False
                choose[c["addr"]] = got.split("  ")[0]
            new = self._custom_item(tokuchu.axis_record(prod, tk["axis"], choose=choose))
            f["values"], f["blocked"], f["tk"] = new["values"], new["blocked"], new["tk"]
            if f["blocked"]:
                QtWidgets.QMessageBox.warning(self, title, "\n".join(f["blocked"]))
                return False
        return True

    def _custom_item(self, rec):
        """特注パラ索引レコード → 検索結果アイテム（値は作成時に1枚だけ読む＝速い）。"""
        motor = rec.get("motor", "")
        cap = seiban_flow.standard_capacity(motor)         # DiSは""→手入力
        src = "標準" if cap else ""
        if not cap and self._motor_caps:
            cap = seiban_flow.capacity_for_motor(self._motor_caps, "", motor)
            src = "対応表" if cap else ""
        if rec.get("capacity_2165"):                       # DD: 表の 2165 が容量（番手からの推定はしない）
            cap, src = rec["capacity_2165"], "特注の表の2165"
        meta = {"model": rec.get("model", ""), "kind": rec.get("kind", "") or "回転",
                "motor": motor, "system": "FANUC", "capacity": cap, "capacity_src": src,
                "voltage": seiban_flow.motor_voltage(motor), "dd": str(rec.get("dd", "")) == "1",
                "gear": str(rec.get("gear", "") or ""), "table_cnc": rec.get("cnc", "")}
        if meta["dd"] and rec.get("volt") in ("200", "400"):   # DD: 電圧はモーター型式から決められないので表の記載
            meta["voltage"] = rec["volt"] + "V"
        nm = rec.get("name", "") + (f"：{rec['sheet']}" if rec.get("sheet") else "")
        return {"kind": meta["kind"], "name": nm, "meta": meta, "source": "custom",
                "path": rec.get("path", ""), "sheet_name": "" if rec.get("tk") else rec.get("sheet", ""),
                "blocked": list(rec.get("blocked") or []), "tk": rec.get("tk"),
                "values": dict(rec.get("values") or {})}   # 索引に取り込んだ数値（フォルダ不要）

    def _db_item(self, e):
        """パラメータDBエントリ → 検索結果アイテム（登録済みの変更点をそのまま使う）。

        実機ダンプ−BASICで起こして登録した変更点（source=="diff"）や手入力登録など。
        値はDBが持っているので、製品データ/特注フォルダが無くても作成できる。
        """
        motor = e.motor or ""
        cap = seiban_flow.standard_capacity(motor)         # DiSは""→手入力
        src = "標準" if cap else ""
        if not cap and self._motor_caps:
            cap = seiban_flow.capacity_for_motor(self._motor_caps, "", motor)
            src = "対応表" if cap else ""
        kind = e.kind or "回転"
        meta = {"model": e.model, "kind": kind, "motor": motor, "system": "FANUC",
                "capacity": cap, "capacity_src": src,
                "voltage": seiban_flow.motor_voltage(motor),
                "dd": xls_param.is_dd(e.values(), motor=motor, gear=e.gear),
                "gear_db": str(e.gear or ""), "motor_no": str(e.motor_no or "")}
        tail = "　".join(b for b in (e.controller, e.axis, e.seiban, e.date) if b)
        nm = "DB" + (f"：{tail}" if tail else f"：{e.model}")
        return {"kind": kind, "name": nm, "meta": meta, "source": "db", "db_id": e.id,
                "values": dict(e.values())}

    def _db_by_model(self, model):
        """パラメータDBを型式（前方一致を含む）で引く。特注索引と同じ照合にする。"""
        nm = xls_param._normmodel(model)
        if not nm:
            return []
        out = []
        for e in self._db_entries:
            em = xls_param._normmodel(e.model)
            if em and (em == nm or em.startswith(nm) or nm.startswith(em)):
                out.append(e)
        return out

    def _db_by_seiban(self, seiban):
        s = (seiban or "").strip()
        return [e for e in self._db_entries if s and (e.seiban or "").strip() == s]

    @staticmethod
    def _dedup_entries(entries):
        seen, out = set(), []
        for e in entries:
            k = e.id or id(e)
            if k in seen:
                continue
            seen.add(k); out.append(e)
        return out

    def _reindex_custom(self):
        """特注パラフォルダを全件読み込んで索引を作り直す（少し時間がかかる）。"""
        cd = self._abs_dir("param_custom_dir")
        if not cd or not Path(cd).is_dir():
            QtWidgets.QMessageBox.warning(self, "索引", "特注パラの場所を指定してください。")
            return
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            self._tk_rebuild(cd, full=True)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self._refresh_cidx_note()
        QtWidgets.QMessageBox.information(
            self, "索引",
            f"特注パラを索引に登録しました（Excel {len(self._custom_index)}本）。\n"
            "1つの Excel を1製品として読みます（回転・傾斜・DD初期設定・調整用をまとめて）。\n"
            "パラメータの数値も索引に取り込んだので、登録後はフォルダが無くても作成できます。\n"
            "※ 起動のあと、変わった Excel だけ自動で読み直します（『型式で探す』を押した時に確かめます）。")

    def _refresh_cidx_note(self):
        n = len(self._custom_index)
        self.lbl_cidx.setText(f"特注パラ索引: Excel {n}本" + ("（『索引を更新』で再作成）" if n
                              else "　← まだ空です。『索引を更新』を押して登録してください"))

    def _make_found_checkbox(self, fdict):
        meta = fdict["meta"]
        is_fanuc = meta.get("system", "FANUC") == "FANUC"
        src = fdict.get("source")
        if src == "custom":
            tag = "FANUC特注" + ("DD" if meta.get("dd") else "")
        elif src == "db":
            tag = "登録(DB)" + ("DD" if meta.get("dd") else "")
        else:
            tag = meta.get("system") or "FANUC"
        parts = [f"型式 {meta.get('model') or '—'}", tag, fdict["kind"]]
        if meta.get("motor"):
            parts.append(meta["motor"])
        if is_fanuc:
            parts.append(f"容量 {meta['capacity']}（{meta.get('capacity_src') or '自動'}）"
                         if meta.get("capacity") else "容量不明→手で選択")
            if meta.get("voltage"):
                parts.append(meta["voltage"])
        else:
            parts.append("⚠ 今は FANUC の製品だけ作れます")
        if fdict.get("blocked"):
            parts.append("⚠ 表の値に食い違いあり→書く前にどれを使うか選びます")
        chk = QtWidgets.QCheckBox()          # 文は右の折り返すラベルへ（QCheckBox の文は折り返せず、150% で右が切れた。2026-12-20）
        text = " / ".join(parts) + f"　（{fdict['name']}）"
        # 同じ種別（傾斜/回転）が既にチェック済みなら2件目以降は外して出す。
        # 製品ファイル＋同型式のDB登録などの重複を「2軸ぶん必要」と誤解釈しないため
        # （必要ならユーザーがチェックを付け替える）。
        covered = {f["kind"] for f in self._files
                   if f.get("chk") and f["chk"].isChecked()}
        chk.setChecked(is_fanuc and fdict["kind"] not in covered)
        if not is_fanuc:
            chk.setStyleSheet("color:#b45309;")
        elif src == "custom":
            chk.setStyleSheet("color:#7c3aed;")    # 特注は紫で区別
        elif src == "db":
            chk.setStyleSheet("color:#0f766e;")    # 登録(DB)は緑で区別
        chk.stateChanged.connect(self._update_candidates)
        fdict["chk"] = chk
        row = QtWidgets.QWidget()
        rl = QtWidgets.QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(4)
        lab = QtWidgets.QLabel(text)
        lab.setWordWrap(True)
        lab.setStyleSheet(chk.styleSheet())
        lab.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Minimum)
        lab.setMinimumWidth(1)
        lab.setMinimumHeight(lab.fontMetrics().lineSpacing())   # 無いと、幅1で折り返した高さ（1行が1200）が一覧の最小の高さになり、注意の枠が画面の外まで伸びた
        lab.mousePressEvent = lambda _e, c=chk: c.toggle()      # 文を押してもチェックが入る
        chk.setText("")
        rl.addWidget(chk, 0, QtCore.Qt.AlignTop)
        rl.addWidget(lab, 1)
        fdict["row"] = row
        fdict["label"] = lab
        return row

    def _selected_files(self):
        return [f for f in self._files if f.get("chk") and f["chk"].isChecked()]

    def _needs(self, sel):
        """選択ファイルごとの必要容量リスト。手動指定があれば不明分を補う。"""
        manual = self.cmb_cap.currentData() or ""
        return [(f["meta"].get("capacity") or manual) for f in sel]

    # ----- ② 候補制御装置 -----
    def _update_candidates(self, *_):
        self._update_candidates_body()
        self._refresh_semi()

    def _sync_multi_rows(self, sel):
        """2軸テーブルのとき、仮モーターの番号を製品ごと（2段）にする。1製品のときは今までどおり1つ。"""
        two = len(sel) == 2
        self._set_row_visible(self.e_motor_id2, two and self.cmb_motor.currentData() == "temp")
        for e, name in ((self.e_motor_id, sel[0]["kind"] if sel else ""), (self.e_motor_id2, sel[1]["kind"] if two else "")):
            lab = self.fm.labelForField(e)
            if lab is not None:
                lab.setText(f"仮モーターの番号（{name}）" if two else "仮モーターの番号")

    def _update_candidates_body(self):
        sel = self._selected_files()
        self._sync_multi_rows(sel)
        prev = None                                   # いま選んでいる号機（作り直しても、あれば選び直す）
        pi = self.cmb_ctrl.currentData()
        if pi is not None and 0 <= pi < len(self._cand):
            prev = (str(self._cand[pi][0].unit), tuple(self._cand[pi][1]))
        self.cmb_ctrl.blockSignals(True)
        self.cmb_ctrl.clear()
        self._cand = []
        if not sel:
            self.cmb_ctrl.addItem("（①で作るものを選んでください）", -1)
            self.lbl_need.setText("")
            self.cmb_ctrl.blockSignals(False)
            self._on_ctrl_changed(); return
        if not self._controllers:
            self.cmb_ctrl.addItem("（制御装置マスタが未設定）", -1)
            self.lbl_need.setText("")
            self.cmb_ctrl.blockSignals(False)
            self._on_ctrl_changed(); return
        needs = self._needs(sel)
        # 製品の電圧（HV→400V）。選択ファイルの電圧で号機を絞る（400V製品は400V号機のみ）
        volts = {f["meta"].get("voltage") for f in sel if f["meta"].get("voltage")}
        voltage = volts.pop() if len(volts) == 1 else ""
        temp = self.cmb_motor.currentData() == "temp"
        if temp:
            # 仮モーターは製品のモーターと別物なので、製品の容量・電圧では号機を外さない。
            # 軸は容量で決められないので、号機×軸の組を全部出して人が選ぶ（つながっている機械が先頭）
            voltage = ""
            by_unit = len(sel) == 1 and bool(self.e_motor_id.text().strip())
            mcap = seiban_flow.motor_info(self._motor_table, self.e_motor_id.text()).get("cap", "") if by_unit else ""
            if by_unit and mcap:
                # 番号表で仮モーターの容量が分かったので、その容量の軸がある号機だけにする（電圧では絞らない）
                self._cand = [(c, a) for c, a in seiban_flow.capable_controllers(self._controllers, [mcap], "")]
            elif by_unit:
                # 仮モーターの番号が入っているので、軸はつないだあと機械の 2020 から決まる。号機だけ選ぶ
                self._cand = [(c, [c.axes()[0]]) for c in self._controllers if c.axes()]
            elif len(sel) == 1:
                self._cand = [(c, [a]) for c in self._controllers for a in c.axes()]
            else:
                self._cand = seiban_flow.capable_controllers(self._controllers, [""] * len(sel), "")
        else:
            self._cand = seiban_flow.capable_controllers(self._controllers, needs, voltage)       # 400V品は400V号機だけ（200V号機に倍の容量で付けない。2026-12-20 ゆうさん「動かせない」）
        if temp and self._decided_axis:
            # 機械から決めた軸（2165 など）が書く先。仮モーターの容量で軸を選び直さない
            un = str((self._machine_probe or {}).get("unit") or "")
            uns = [un] if un else [str(u) for u in self._connected_units()]     # 同じ仕様の号機が複数なら、その全部
            ax = self._decided_axis
            fixed = []
            for c in self._controllers:
                if str(c.unit) in uns and ax in c.axes():
                    fixed.append((c, [ax]))
            if fixed:
                self._cand = fixed + [(c, a) for c, a in self._cand if str(c.unit) not in uns]
        fixed_multi = False
        kinds_sel = [f["kind"] for f in sel]
        if len(sel) == 2 and len(set(kinds_sel)) == 2 and all(k in self._decided_axes for k in kinds_sel):
            # 2軸テーブル: 製品ごとに決めた2つの軸が書く先。容量などで選び直さない（1製品の _decided_axis と同じ考え方）
            un = str((self._machine_probe or {}).get("unit") or "")
            letters = [self._decided_axes[k] for k in kinds_sel]
            fixed = [(c, list(letters)) for c in self._controllers
                     if un and str(c.unit) == un and all(a in c.axes() for a in letters)]
            if fixed and letters[0] != letters[1]:
                fixed += [(c, letters[::-1]) for c, _a in list(fixed)]      # 傾斜と回転の入れ替えは人が選べる
                self._cand = fixed + [(c, a) for c, a in self._cand if str(c.unit) != un]
                fixed_multi = True
        # DDモーターの特注: 表のCNC名（0i-D→0i-MD・31iM→31i-MA）と同じ系統の号機だけ（電圧・容量は上で絞り済み）
        tcnc = {f["meta"].get("table_cnc") for f in sel if f["meta"].get("dd") and f["meta"].get("table_cnc")}
        if len(tcnc) == 1 and not temp and not any(seiban_flow.is_dis_b(f["meta"].get("motor", "")) for f in sel):   # DiS-B は、なめらか補正の号機（90J7）で絞る
            tc = tcnc.pop()
            narrowed = [(c, a) for c, a in self._cand if tokuchu.cnc_matches(tc, getattr(c, "cnc", ""))]
            if narrowed:
                self._cand = narrowed
        if not temp and sel and all(f["meta"].get("dd") for f in sel):   # DD駆動の号機が表で決まっている型式（RTT-112 等）は、表に載る号機だけ
            _dd = [tokuchu.dd_units_for(f["meta"].get("model", "")) for f in sel]
            if all(_dd):
                _ok = set.intersection(*[set(u) for u in _dd])
                self._cand = [(c, a) for c, a in self._cand if str(c.unit) in _ok]
        # 末尾 -D のモーター（仮モーターならその型式、製品のままなら製品のモーター）は -D駆動 ○ の号機だけ
        if temp:
            d_models = [seiban_flow.motor_info(self._motor_table, self.e_motor_id.text()).get("model", "")]
        else:
            d_models = [f["meta"].get("motor", "") for f in sel]
        rpath = self.settings.get("motor_rules_csv", "マスタ/モーター規則.csv")
        if rpath and not Path(rpath).is_absolute():
            rpath = str(app_dir() / rpath)
        self._cand, used_rules = motor_rules.apply(
            self._cand, d_models, motor_rules.load_rules(rpath),
            product_models=[f["meta"].get("model", "") for f in sel], voltage=voltage)
        # バッテリーレス（検出器 …BL、または図番の最後の数字）の製品は、マスタで ○ の号機だけ（○が1台も無ければ一覧は空）
        self._bl_note = ""
        if not temp and any(cautions.battery_less_state(f["meta"].get("motor_no", ""), f["meta"].get("motor_det", ""))[0] for f in sel):
            self._cand, _narrowed = seiban_flow.only_battery_less(
                self._cand, self._controllers, [f["meta"].get("model", "") for f in sel],
                next((f["meta"].get("voltage", "") for f in sel if f["meta"].get("voltage")), ""))
            self._bl_note = ("バッテリーレスのモーターなので、マスタで『バッテリーレス ○』の号機だけに絞りました。" if self._cand
                             else "バッテリーレスのモーターですが、対応の号機がマスタに登録されていません（制御装置マスタの『バッテリーレス』列に ○ を入れてください）。")
        # ブレーキ付きの製品は、マスタで『ブレーキ解除 ○』の号機だけ（○が1台も無い間は絞れない→選んだ後の確かめの帯で守る）
        self._brake_note = ""
        if not temp and any(cautions.brake_state(f["meta"].get("motor_no", ""), f["meta"].get("motor", ""))[0] == "yes" for f in sel):
            self._cand, _bn = seiban_flow.only_brake_release(self._cand, self._controllers)
            self._brake_note = ("ブレーキ付きのモーターなので、マスタで『ブレーキ解除 ○』の号機だけに絞りました。" if _bn else
                                "ブレーキ付きのモーターです。ブレーキ解除に対応した号機が、マスタにまだ登録されていません（絞れません）。古い制御装置ではブレーキを外せないので、選んだ号機が対応か、解除用の線がつながっているかを確かめてから回してください。")
        # DiS-B（DD）は、なめらか補正の入る号機（サーボソフト 90J7 系列）だけ。400V の製品は 400V の号機を先に
        self._disb_note = ""
        if not temp and any(seiban_flow.is_dis_b(f["meta"].get("motor", "")) for f in sel):
            self._cand = seiban_flow.only_dis_b(
                self._cand, next((f["meta"].get("voltage", "") for f in sel if f["meta"].get("voltage")), ""))
            self._disb_note = ("DiS-B のモーターなので、なめらか補正の入る号機（サーボソフト 90J7 系列）だけに絞りました。" if self._cand
                               else "DiS-B のモーターですが、なめらか補正の入る号機（サーボソフト 90J7 系列）が見つかりません（制御装置マスタの SERVO 欄を確かめてください）。")
        # 専用機（マスタの「専用型式」あり）は、その型式の製品だけ
        _pm = [f["meta"].get("model", "") for f in sel]
        self._cand = [ca for ca in self._cand if seiban_flow.only_model_ok(ca[0], _pm)]
        self._need_d_drive = any(r.get("見る列") == "-D駆動" for r in used_rules)
        self._need_ib = any(r.get("見る列") == "CNCユニット" for r in used_rules)
        self._used_servo_reqs = [r.get("必要サーボ", "") for r in used_rules if r.get("必要サーボ")]
        self._used_rule_notes = [re.sub(r"\^\\s\*\(([\d|]+)\)i",        # 正規表現のまま画面に出さない（かんたん作成の通常画面）
                                        lambda m: "・".join(x + "i" for x in m.group(1).split("|")) + " のみ",
                                        f"末尾 -{r.get('末尾')} → {r.get('見る列')} {r.get('条件')}") for r in used_rules]
        conn_unit = self._connected_unit()
        conn_units = self._connected_units()
        if temp and conn_units and len(sel) == 1 and not by_unit and not self._decided_axis:
            # つながっている機械の軸は、機械から読んだ軸（名前と容量）だけを先に出す。マスタの全部の号機×軸は後ろ
            pr0 = self._machine_probe or {}
            letters = [self._axis_letter(k) for k in sorted(pr0.get("axes") or {})]
            mine = [(c, [a]) for u in conn_units for c in self._controllers if str(c.unit) == u
                    for a in c.axes() if not letters or a in letters]
            self._cand = mine + [(c, a) for c, a in self._cand if str(c.unit) not in conn_units]
        if temp and len(conn_units) > 1:
            self._cand = [(c, a) for c, a in self._cand if str(c.unit) in conn_units]    # 同じ条件の号機だけ
        if conn_unit:
            self._cand.sort(key=lambda ca: 0 if str(ca[0].unit) == conn_unit else 1)
        # 選択内容→必要な軸数の要約（両方なら2軸とも載る号機、片方なら1軸でよい号機）
        kinds = "＋".join(f["kind"] for f in sel)
        capstr = "・".join(n or "?" for n in needs)
        vtxt = f"・{voltage}" if voltage else ""
        if temp:
            self.lbl_need.setText(
                f"{kinds}（{len(sel)}軸）仮モーターなので、製品の容量・電圧では絞りません。"
                + (f"仮モーター（容量 {mcap}）に合う号機だけを出しています。" if by_unit and mcap else "")
                + (("つながっている機械を先頭に★で出しています。号機を選んでください（使う軸は、機械の 2020 から自動で決まります）" if conn_unit else
                    "号機を選んでください（使う軸は、つないだあと、機械の 2020 が仮モーターの番号と同じ軸に自動で決まります）")
                   + f" … {len(self._cand)}台" if by_unit else
                   f"号機と軸を選んでください … {len(self._cand)}通り"))
        else:
            self.lbl_need.setText(
                f"{kinds}（{len(sel)}軸／容量 {capstr}{vtxt}）を載せられる号機 … {len(self._cand)}台")
        if self._used_rule_notes:
            self.lbl_need.setText(self.lbl_need.text() + "　モーターの末尾の規則（"
                                  + "／".join(self._used_rule_notes) + "）で号機を絞っています。")
        if getattr(self, "_bl_note", ""):
            self.lbl_need.setText(self.lbl_need.text() + "　" + self._bl_note)
        if getattr(self, "_brake_note", ""):
            self.lbl_need.setText(self.lbl_need.text() + "　" + self._brake_note)
        if getattr(self, "_disb_note", ""):
            self.lbl_need.setText(self.lbl_need.text() + "　" + self._disb_note)
        try:                                        # 号機の一覧の上にも、壊れる注意の題を残す
            _cs = [c for c in cautions.cautions_for(sel, "temp" if temp else "product") if c["level"] == "stop"]
            _nm = {"bl": "バッテリーレス", "brake": "ブレーキ付き"}
            self.setWindowTitle(re.sub(r"　⛔.*$", "", self.windowTitle()) + (("　⛔" + "・".join(_nm.get(c["key"], c["key"]) for c in _cs)) if _cs else ""))   # 小さい赤い札の代わり: 窓の題にずっと残す
            if _cs:
                self.lbl_need.setText(self.lbl_need.text() + "\n" + cautions.text_of(_cs, short=True))
        except Exception:                           # noqa: BLE001
            pass
        try:                                          # 号機ごとの「同じ型式を回した実績」（見せるだけ。薦めない・並べ替えない）
            from . import param_history as _PH
            _hist = _PH.list_entries(self.settings)
            _models = [f.get("model") or (f.get("meta") or {}).get("model") for f in sel]
        except Exception:
            _hist, _models, _PH = [], [], None
        if not self._cand:
            self.cmb_ctrl.addItem(f"（容量 {capstr}{vtxt} を満たす制御装置がありません）", -1)
        else:
            self.cmb_ctrl.addItem("（制御装置を選択）", -1)
            for i, (c, asg) in enumerate(self._cand):
                # どの製品（傾斜・回転）がどの軸に乗るかを書く。同じ号機で軸の割当だけ違う行が並ぶと、
                # 「X:20A Y:20A」と「Y:20A X:20A」では見分けにくい（2026-12-05 29号機 TWA-160）
                amap = "  ".join(
                    (f"{sel[k]['kind']}→" if len(sel) > 1 and k < len(sel) else "")
                    + f"{nc_param.axis_name(seiban_flow_axis(a))}:{c.caps[a]}"
                    for k, a in enumerate(asg))
                if temp and by_unit:
                    amap = "（軸は機械から自動）"
                star = "★つながっている機械  " if conn_unit and str(c.unit) == conn_unit else ""
                rec = ""
                try:
                    rec = _PH.unit_record_text(_hist, _models, c.unit) if _PH is not None else ""
                except Exception:
                    rec = ""
                self.cmb_ctrl.addItem(f"{star}{c.label()}  →  {amap}{rec}", i)
            try:                                      # 外した号機の理由（見せるだけ。絞り込みは変えない）
                self._excluded_why = {}
                if not temp:
                    ex = seiban_flow.excluded_controllers(self._controllers, needs, voltage, convert=True)
                    if ex:
                        self._excluded_why = {str(c.unit): why for c, why in ex}     # はじめてモードの一覧も同じ理由を出す
                        self.lbl_need.setToolTip("一覧から外した号機と理由:\n" + "\n".join(
                            f"{c.unit}号機: {why}" for c, why in ex))
                        self.lbl_need.setText(self.lbl_need.text() + f"\n一覧から外した号機 {len(ex)} 台（文字にマウスを乗せると理由が出ます）。")
                    else:
                        self.lbl_need.setToolTip("")
            except Exception:                          # noqa: BLE001
                pass
            try:                                      # 表との食い違い・初めての組み合わせ（見せるだけ）
                rn = _PH.record_notes(_hist, _models, [c.unit for c, _a in self._cand]) if _PH is not None else {}
                if rn.get("外れたのに実績"):
                    self.lbl_need.setText(self.lbl_need.text() + "\n表では使えない事になっているが、同じ型式を回した実績がある号機: "
                                          + "・".join(f"{u}号機" for u in rn["外れたのに実績"]) + "（表が間違っているかもしれません。選べるのは、いまの一覧の号機だけです）")
                if rn.get("初めて"):
                    who = "この一覧の号機では" if rn.get("外れたのに実績") else "どの号機でも"   # 一覧の外に実績があるのに「どの号機でも無い」と出ていた
                    self.lbl_need.setText(self.lbl_need.text() + f"\nこの型式は、{who}、まだ回した実績がありません（初めての組み合わせです）。")
            except Exception:                          # noqa: BLE001
                pass
            # 号機（制御装置）はアプリが選ばない。つながっている機械は★を付けて先頭に出すだけで、選ぶのは人
            # （docs/はじめてモード_決めたやり方.md「機械に入れる」の順番の訂正・2026-11-25 利用者）。
            # 候補が1つだけのときも同じ（聞かずに選ばない）。人が前に選んだものは、候補にあれば引き継ぐ。
            if prev is not None:
                same = [i for i, (c, a) in enumerate(self._cand)
                        if (str(c.unit), tuple(a)) == prev] or \
                       [i for i, (c, a) in enumerate(self._cand) if str(c.unit) == prev[0]]
                if same:
                    self.cmb_ctrl.setCurrentIndex(self.cmb_ctrl.findData(same[0]))
            cur = self.cmb_ctrl.currentData()
            if (cur is None or cur < 0) and not conn_unit:
                last = (self.settings.get("last_ctrl") or {}) if hasattr(self.settings, "get") else {}
                lu, la = str(last.get("unit") or ""), list(last.get("axes") or [])
                same = [i for i, (c, a) in enumerate(self._cand) if str(c.unit) == lu and list(a) == la] or \
                       [i for i, (c, a) in enumerate(self._cand) if lu and str(c.unit) == lu]
                if same:
                    self.cmb_ctrl.setCurrentIndex(self.cmb_ctrl.findData(same[0]))
                    self.lbl_need.setText(self.lbl_need.text() + f"\n前回選んだ {lu}号機を選んであります（違えば選び直せます）。")
            if conn_unit:
                self.lbl_need.setText(self.lbl_need.text() + "\n" + self._conn_unit_note(conn_unit, conn_units))
        self.cmb_ctrl.blockSignals(False)
        self._on_ctrl_changed()

    def _on_motor_id_changed(self, *_):
        self._show_motor_info()
        self._update_candidates()

    # ----- 選んだことを覚える（次に開いたとき、初めから選ばれている。選び直せる） -----
    def _remember(self, key, value):
        try:
            if self.settings.get(key) != value:
                self.settings[key] = value
                save_settings(self.settings)
        except Exception:
            pass

    def _remember_ctrl(self, *_):
        idx = self.cmb_ctrl.currentData()
        if idx is not None and 0 <= idx < len(self._cand):
            c, a = self._cand[idx]
            self._remember("last_ctrl", {"unit": str(c.unit), "axes": list(a)})

    def _remember_motor(self, *_):
        kind = self.cmb_motor.currentData() or ""
        if kind:
            self._remember("last_motor", {"kind": kind, "id": self.e_motor_id.text().strip() if kind == "temp" else ""})

    def _restore_last_motor(self):
        try:
            last = self.settings.get("last_motor") or {}
            if self.cmb_motor.currentData() or self._motor_by_user or not last.get("kind"):
                return
            i = self.cmb_motor.findData(last["kind"])
            if i < 0:
                return
            self.cmb_motor.setCurrentIndex(i)
            if last["kind"] == "temp" and last.get("id") and not self.e_motor_id.text().strip():
                self.e_motor_id.setText(str(last["id"]))
            self.cmb_motor.setToolTip(self.cmb_motor.toolTip().split("\n（前回")[0] + "\n（前回選んだものを入れてあります。違えば選び直せます）")
        except RuntimeError:
            pass

    def _product_capacity(self):
        sel = self._selected_files()
        caps = {f["meta"].get("capacity") for f in sel if f["meta"].get("capacity")}
        return caps.pop() if len(caps) == 1 else ""

    def _fill_motor_suggestions(self):
        """仮モーターが決まっていないとき: この製品と同じ容量のモーターを、番号表から候補に出す。"""
        cmb = self.cmb_motor_suggest
        cmb.blockSignals(True)
        cmb.clear()
        cap = self._product_capacity()
        temp = self.cmb_motor.currentData() == "temp"
        if temp and not self.e_motor_id.text().strip() and self._motor_table:
            def lab(no, i):
                m = i.get("model") or ""
                return (f"{no}　{m or '（型式の登録なし）'}"
                        + (f"（{seiban_flow.motor_voltage(m)}"
                           + (f"・{i['cap']}" if i.get("cap") else "") + "）" if m else ""))
            sel = self._selected_files()
            volts = {f["meta"].get("voltage") for f in sel if f["meta"].get("voltage")}
            pv = volts.pop() if len(volts) == 1 else ""
            items = self._motor_table.items()
            groups = []       # (見出し, [(番号, 情報)])
            if cap and pv:
                other = "200V" if pv == "400V" else "400V"
                ocap = seiban_flow.equivalent_cap(cap, pv, other)
                def pick(v, c):
                    return sorted(((no, i) for no, i in items if i.get("cap") == c
                                   and seiban_flow.motor_voltage(i.get("model") or "") == v),
                                  key=lambda x: (x[1].get("model", ""), x[0]))
                groups.append((f"{pv}のまま（{cap}）", pick(pv, cap)))
                if ocap:
                    groups.append((f"{other}にするなら（{ocap}）", pick(other, ocap)))
                head = "（製品と同じ容量のモーター。ここから選べます）"
            elif cap:
                groups.append(("同じ容量", sorted(((no, i) for no, i in items if i.get("cap") == cap),
                                                key=lambda x: (x[1].get("model", ""), x[0]))))
                head = f"（この製品と同じ容量 {cap} のモーター。ここから選べます）"
            else:
                groups.append(("全部", sorted(items, key=lambda x: (x[1].get("cap", ""), x[1].get("model", ""), x[0]))))
                head = "（この製品の容量が分からないので、全部のモーター。ここから選べます）"
            cmb.addItem(head, "")
            n = 0
            for title, rows in groups:
                if len(groups) > 1:
                    cmb.addItem(f"── {title}: {len(rows)}種類 ──", "")
                for no, i in rows:
                    cmb.addItem(lab(no, i), no)
                    n += 1
            show = n > 0
        else:
            show = False
        cmb.blockSignals(False)
        self.cmb_motor_suggest.setVisible(show)
        lab = self.fm.labelForField(cmb)
        if lab is not None:
            lab.setVisible(show)

    def _pick_motor_from_list(self):
        """仮モーターを、リストの窓から選ぶ（はじめてモードの頁と同じリスト。temp_motor.py）。2軸は製品ごと。"""
        from . import temp_motor as TM
        from .temp_motor_ui import TempMotorDialog
        sel = self._selected_files()
        two = len(sel) == 2
        edits = [self.e_motor_id, self.e_motor_id2] if two else [self.e_motor_id]
        names = [f.get("kind") or "" for f in sel] if two else [""]
        prefer = [((f.get("meta") or {}).get("capacity") or "", (f.get("meta") or {}).get("voltage") or "") for f in sel][:len(edits)]
        try:
            items = TM.load(_motor_table_path(self.settings))
        except Exception:
            items = TM.load()
        dlg = TempMotorDialog(self, items, self.settings.get(TM.RECENT_KEY) or [], names=names,
                              current=[e.text() for e in edits], prefer=prefer)
        self._motor_list_dlg = dlg
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        for e, no in zip(edits, dlg.chosen()):
            if no:
                self._motor_id_by_user = True
                e.setText(no)
                TM.remember(self.settings, no)
        self._remember_motor()
        self._update_candidates()

    def _pick_suggested_motor(self, _i):
        no = self.cmb_motor_suggest.currentData()
        if no:
            self.e_motor_id.setText(str(no))

    def _show_motor_info(self):
        """入れたモーター番号の名前・容量を、すぐ下に出す（番号表から）。"""
        self._fill_motor_suggestions()
        mid = self.e_motor_id.text().strip()
        if self.cmb_motor.currentData() != "temp" or not mid:
            self.lbl_motor_info.setText("")
            return
        info = seiban_flow.motor_info(self._motor_table, mid)
        if info:
            m = info.get("model") or ""
            self.lbl_motor_info.setText(
                f"モーター {mid} → {m or '（型式の登録なし）'}"
                + (f"　{seiban_flow.motor_voltage(m)}" if m else "")
                + (f"　容量 {info['cap']}" if info.get("cap") else "　（容量の登録なし）"))
        else:
            self.lbl_motor_info.setText(
                f"モーター {mid} は番号表にありません。号機は全部出します（つないだあと、機械から確かめます）")

    def _connected_units(self):
        """機械の号機の候補。台帳／IP で分かれば1つ、台帳に無く容量で推したときは同じ条件の全部（先頭が選ばれた号機）。"""
        pr = getattr(self, "_machine_probe", None)
        if pr and pr.get("unit_from") == "guess":
            g = [str(u) for u in (pr.get("unit_guess") or [])]
            return g or ([str(pr["unit"])] if pr.get("unit") else [])
        u = self._connected_unit()
        return [u] if u else []

    def _conn_unit_note(self, conn_unit, conn_units):
        pr = getattr(self, "_machine_probe", None) or {}
        if pr.get("unit_from") == "guess":
            if len(conn_units) > 1:
                return ("つながっている機械は " + "・".join(f"{u}号機" for u in conn_units)
                        + " のどれかです（各軸の容量が制御装置マスタと同じ）。目の前の号機を選んでください")
            return (f"つながっている機械は {conn_unit}号機 と同じ仕様です"
                    "（各軸の容量が制御装置マスタと一致。台帳に無いので推定です）。目の前の号機を選んでください")
        return f"機械につながっています: {conn_unit}号機（台帳）。★の行を選んでください"

    def _connected_unit(self):
        """いま LAN でつながる機械の号機（台帳の IP に 8193 で声をかけるだけ。台帳に無ければ ''）。10秒は覚えておく。"""
        import time as _t
        pr = getattr(self, "_machine_probe", None)
        # 開いたとき機械を読んで、台帳（CNC ID）・容量から決めた号機だけ。IP から号機は決めない
        return (pr.get("unit") or "") if pr else ""

    def _on_ctrl_changed(self, *_):
        idx = self.cmb_ctrl.currentData()
        sel = self._selected_files()
        if idx is None or idx < 0 or idx >= len(self._cand):
            self.lbl_assign.setText("")
            self._update_guide()
            self._update_pick_ui()
            return
        c, asg = self._cand[idx]
        parts = []
        for f, a in zip(sel, asg):
            parts.append(f"{f['kind']} → {a}軸（第{seiban_flow_axis(a)}軸／{c.caps[a]}）")
        self.lbl_assign.setText("　".join(parts))
        # BASICを号機から自動セット
        bd = self._abs_dir("param_basic_dir")
        path = controllers.basic_file_for_unit(bd, c.unit) if bd else None
        if path:
            self.e_basic.setText(path)
        elif not self.e_basic.text().strip():
            self.lbl_assign.setText(self.lbl_assign.text()
                                    + f"\n※ 号機 {c.unit} のBASICが見つかりません。『使うBASIC』を指定してください。")
        self._update_guide()
        self._update_pick_ui()

    # ----- ③ 作成 -----
    def _gather(self, *, need_out, title="作成"):
        """画面の入力を集めて、作る中身（軸ごとの変更値）を決める。

        「作成 → 出力先」（ファイルを出す）と「機械へ直接書く」で**同じ入口・同じ点検**を使う
        （別々に作ると、片方だけ直す事故が起きる＝CLAUDE.md）。
        need_out=False（機械へ直接書く）のときは出力先を要求しない。
        問題があれば理由を画面に出して None。よければ dict を返す。
        """
        sel = self._selected_files()
        if not sel:
            QtWidgets.QMessageBox.warning(self, title, "①で作るもの（傾斜/回転）を選んでください")
            return None
        # FANUC以外（三菱/安川TPC等）はFANUCのBASICに適用できない＝今は作成不可で弾く
        non_fanuc = [f for f in sel if f["meta"].get("system", "FANUC") != "FANUC"]
        if non_fanuc:
            names = "、".join(f"{f['name']}（{f['meta'].get('system')}系）" for f in non_fanuc)
            QtWidgets.QMessageBox.warning(
                self, title,
                f"次の製品はFANUC制御ではないため、今は作成できません:\n・{names}\n\n"
                "現在パラメータ作成はFANUCのみ対応です（三菱・安川等は後日対応）。"
                "FANUC製品だけを選んで作成してください。")
            return None
        idx = self.cmb_ctrl.currentData()
        if idx is None or idx < 0 or idx >= len(self._cand):
            QtWidgets.QMessageBox.warning(self, title, "②で制御装置を選んでください")
            return None
        ctl, asg = self._cand[idx]
        master = self.e_basic.text().strip()
        out = self.e_out.text().strip()
        seiban = self.e_seiban.text().strip()
        if not seiban:
            # 型式検索（伝票の無い修理品）から来ると未入力。名無しファイルを作らないよう、選んだ製品の型式を伝票番号の代わりにする
            _m = next((str((f.get("meta") or {}).get("model") or "") for f in sel if (f.get("meta") or {}).get("model")), "")
            seiban = re.sub(r'[\\/:*?"<>|\s]+', "_", _m).strip("_")
        if not seiban:
            QtWidgets.QMessageBox.warning(
                self, title, "受注伝票番号を入力してください（出力ファイル名になります）")
            return None
        if not master or not Path(master).is_file():
            QtWidgets.QMessageBox.warning(self, title, "使うBASIC（.prm）を指定してください")
            return None
        if need_out and (not out or not Path(out).is_dir()):
            QtWidgets.QMessageBox.warning(self, title, "出力先（存在するフォルダ）を指定してください")
            return None
        try:
            raw = param_build.read_master(master)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, title, f"BASIC を読めません:\n{e}")
            return None
        # 機械へ直接書くときは、作成時オプション（2000を0／原点確立）は使えない
        # （ビットの基準が BASIC になり、機械の今の値の、ほかのビットを壊すため）。黙って無視しない
        if not need_out and (self.chk_zero.isChecked() or self.cmb_origin.currentData()):
            QtWidgets.QMessageBox.warning(
                self, title,
                "『DGPRを0にする』『原点確立』は、機械へ直接書くときは使えません"
                "（機械の今の値の、ほかのビットを壊さないため）。\n"
                "チェックを外す（原点確立は『変更しない』）か、ファイルを作って入れてください。")
            return None
        if not self._tk_resolve(sel, title):                # 特注の表の食い違いは、選ぶまで書かない
            return None
        _cs = [c for c in cautions.cautions_for(sel, "temp" if self.cmb_motor.currentData() == "temp" else "product")
               if c["level"] == "stop"]
        _key = tuple(c["key"] for c in _cs)
        if _cs and getattr(self, "_caution_ack", None) != _key:      # 書く前の注意: 同じ製品では1回だけ「読んだか」を聞く
            r = QtWidgets.QMessageBox.warning(
                self, title, cautions.text_of(_cs) + "\n\n読んで、確かめましたか？",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No)
            if r != QtWidgets.QMessageBox.Yes:
                return None
            self._caution_ack = _key
        # 各ファイル → 変更値（平坦）→ 割当軸番号
        axis_values, per_meta, semi_used = {}, {}, []
        self._tk_src_map = {}                               # 番号 → 出どころ（特注の表の層）。プレビューに出す
        for f, a in zip(sel, asg):
            axnum = seiban_flow_axis(a)
            for _a, _s in ((f.get("tk") or {}).get("sources") or {}).items():
                self._tk_src_map[str(_a)] = _s
            if f.get("source") == "db":
                vals = dict(f.get("values") or {})         # パラメータDBの登録済み変更点
            elif f.get("source") == "custom":
                vals = dict(f.get("values") or {})         # 索引に取り込んだ数値（フォルダ不要）
                if not vals:                               # 古い索引（値未取込）→元Excelを読む
                    sh = xls_param.sheet_values(f.get("path", ""), f.get("sheet_name", ""))
                    vals = dict(sh.get("values", {})) if sh else {}
            else:
                try:
                    ptext = Path(f["path"]).read_text(encoding="cp932", errors="replace")
                except Exception as e:
                    QtWidgets.QMessageBox.warning(self, title, f"製品データを読めません:\n{e}")
                    return None
                vals = param_build.product_change_values(raw, ptext)
            if not vals:
                QtWidgets.QMessageBox.warning(
                    self, title,
                    f"{f['kind']}（{f['name']}）から変更値を取り出せませんでした。"
                    "BASICと製品/特注データの形式が合っているか確認してください。")
                return None
            # フルクロ → セミクロ（選んだときだけ）。prepare に渡す前、仮モーターの 2020 を外す・DGPR を触るより先
            if self._semi_choice():
                if self._semi_pending:
                    QtWidgets.QMessageBox.warning(
                        self, title, "同じ型式のフルクロ／セミクロの実物を探している途中です。"
                        "探し終わる（『位置を読む検出器』の下の表示が変わる）まで待ってから、もう一度押してください。")
                    return None
                sr = self._semi_convert_file(f, raw, axnum, vals)
                if sr is not None and sr["mode"] == "フル":
                    if sr["stop"]:
                        QtWidgets.QMessageBox.warning(
                            self, title, f"{f['kind']}（{f['name']}）はセミクロにできません:\n{sr['stop'][0]}\n\n"
                            "『位置を読む検出器』を『製品どおり』にするか、製品データを確かめてください。")
                        return None
                    vals = sr["values"]
                    semi_used.append((f, sr))
            # 作成時オプション（2000を0／原点確立 ON/OFF）を反映。旧→新はプレビューで確認
            vals = param_build.with_servo_options(
                raw, axnum, vals,
                zero_motor=self.chk_zero.isChecked(),
                zero_param=self.settings.get("motor_zero_param", "2000"),
                zero_bit=int(self.settings.get("motor_zero_bit", 1)),
                origin=(self.cmb_origin.currentData() or None),
                origin_param=self.settings.get("origin_param", "1815"),
                origin_bit=int(self.settings.get("origin_bit", 5)))
            axis_values[axnum] = vals
            per_meta[axnum] = (f, a)
        return dict(sel=sel, asg=asg, ctl=ctl, master=master, out=out, seiban=seiban, raw=raw,
                    axis_values=axis_values, per_meta=per_meta, semi=semi_used)

    def _temp_kinds(self, sel):
        """片方だけ仮モーターのとき、仮モーターの製品の種別の集合。全部同じ（cmb_motor のまま）なら None。"""
        if self.cmb_motor.currentData() != "temp" or not self._motor_kind:
            return None
        ks = [f["kind"] for f in sel]
        t = {k for k in ks if self._motor_kind.get(k, "temp") == "temp"}
        return None if len(t) == len(ks) else t

    def _machine_job(self):
        """機械へ直接書く窓に渡す (引数のタプル, キーワード引数の辞書)。作れないときは None（理由は画面に出す）。"""
        title = "機械へ直接書く"
        g = self._gather(need_out=False, title=title)
        if g is None:
            return None
        sel, ctl, master, seiban, raw, axis_values = (
            g[k] for k in ("sel", "ctl", "master", "seiban", "raw", "axis_values"))
        if not self._basic_ok(master):
            return None

        def plan_fn(foc_raw, zero_scope="product", keep_motor=False, axis=None):
            # 土台は機械の控え（BASIC ではない）。reference="" と 0にする範囲は plan_prepare が決める
            av = axis_values
            if keep_motor:                                  # 片方だけ仮モーターなら、仮モーターの製品の軸だけ 2020 を外す
                tk = self._temp_kinds(sel)
                if tk is None:
                    av = drop_param_numbers(axis_values, [MOTOR_ID_PARAM])
                else:
                    av = {a: (drop_param_numbers({a: v}, [MOTOR_ID_PARAM])[a]
                              if g["per_meta"][a][0]["kind"] in tk else v) for a, v in axis_values.items()}
            if axis is not None and len(av) == 1:          # 機械の 2020 から決めた軸に付け替える（1軸のときだけ）
                av = {int(axis): next(iter(av.values()))}
            return self._plan(foc_raw, axis_values=av, seiban=seiban, master_path="",
                              focas_base=True, zero_scope=zero_scope)

        motor = self.cmb_motor.currentData()
        if not motor:
            QtWidgets.QMessageBox.warning(
                self, "機械へ直接書く",
                "モーターを選んでください（『製品のモーター』か『社内の仮モーター』）。\n"
                "仮モーターのときは、モーター番号（2020）は書かず、機械の値のままにします。")
            return None
        shown = "＋".join(nc_param.axis_name(ax) for ax in sorted(axis_values))
        kw = dict(
            seiban=seiban, basic_text=raw,
            product_axes=sorted(axis_values), auto=True, keep_motor=(motor == "temp"),
            expect_unit=str(ctl.unit), auto_backup=True,
            motor_id=(self.e_motor_id.text().strip() if motor == "temp" and len(axis_values) == 1 else ""),
            rule_ctx=self._rule_context(motor, g),
            semi_note=(f"セミクロに変換して書きます（製品 {seiban} はフルクロ。モーターの中の検出器だけで位置を読む値に変えています）"
                       if g.get("semi") else ""),
            subtitle=f"{self.e_model.text().strip() or '—'}（{'＋'.join(f['kind'] for f in sel)}・"
                     f"{ctl.label()}・{shown} 軸）／ BASIC {Path(master).name}"
                     " の製品値のうち、機械の今の値と違う項目だけを書きます。")
        return (self.settings, plan_fn), kw

    def _rule_context(self, motor, g):
        """規則の結果記録に残す: モーター型式と、この書込で使った規則の id（nd287_app/rules.py）。"""
        sel = self._selected_files()
        if motor == "temp":
            model = seiban_flow.motor_info(self._motor_table, self.e_motor_id.text()).get("model", "") \
                or self.e_motor_id.text().strip()
        else:
            model = "・".join(f["meta"].get("motor", "") for f in sel)
        used = []
        for note in getattr(self, "_used_rule_notes", []):       # モーター末尾の規則（マスタ/モーター規則.csv）
            used.append("モーター規則[" + note + "]")
        if self._decided_axis or self._decided_axes:
            used.append("AXIS_2165")
        if motor == "temp":
            used.append("TEMP_MOTOR")
        if g.get("semi"):
            used.append("SEMI")
        return {"motor": model, "rules": used, "servo_req": list(getattr(self, "_used_servo_reqs", [])),
                "model": next((str((f.get("meta") or {}).get("model") or f.get("model") or "").strip() for f in sel
                               if (f.get("meta") or {}).get("model") or f.get("model")), "")}

    def write_to_machine(self):
        """機械へ直接書く（FOCAS）。かんたん作成と同じ入力（受注番号・号機・BASIC）から作る中身を決め、
        土台だけを「いま取った機械の控え」に替える。機械には、控えと作成結果の差だけを、
        確認して1件ずつ書く（つなぐ → 控え → 差の一覧 → 確認 → 書く → 読み戻し → アラーム確認）。
        作る中身の決め方は「作成 → 出力先」と同じ（_gather と plan_prepare）。
        """
        job = self._machine_job()
        if job is None:
            return
        (settings, plan_fn), kw = job
        FocasWriteDialog(self, settings, plan_fn, **kw).exec()

    # ----- かんたん表示（1つずつ進む）-----
    def _toggle_mode(self):
        if self._writer is not None and not self._close_writer():
            return
        self._close_prog()
        self._params_ok = False
        self._mode = "full" if self._mode == "simple" else "simple"
        self._step = 1
        self.settings["wizard_mode"] = self._mode
        try:
            from .settings import save_settings
            save_settings(self.settings)
        except Exception:
            pass
        self._apply_mode()

    def _step_inputs(self):
        sel = self._selected_files()
        idx = self.cmb_ctrl.currentData()
        return dict(
            found=bool(self._files), selected=len(sel),
            ask_which=self._normal and self._two_kinds_found(), driver=self.is_driver(), model=self._driver_model(),
            non_fanuc=any(f["meta"].get("system", "FANUC") != "FANUC" for f in sel),
            motor=self.cmb_motor.currentData() or "", seiban=self.e_seiban.text(),
            ctrl_chosen=idx is not None and 0 <= idx < len(self._cand),
            basic_ok=bool(self.e_basic.text().strip() and Path(self.e_basic.text().strip()).is_file()),
            semi_stop=self._semi_stop_text())

    def _fit_columns(self):
        """左右の列は、見せているものがある列だけ幅をもらう（空の列に横幅を取られない）。"""
        if not hasattr(self, "_mid"):
            return
        simple = self._mode == "simple"
        left = any(not w.isHidden() for w in (self.box1, self.box_motor))
        right = any(not w.isHidden() for w in (self.box2, self.box_reg, self.box3))
        self._mid.setStretch(0, (1 if simple else 3) if (left or not simple) else 0)
        self._mid.setStretch(1, (1 if simple else 2) if (right or not simple) else 0)
        # ③④は左右の列が空（中身は下の panel / panel4）。空の列に縦の伸びを渡すと、上に大きな空白ができた（2026-12-05 写真）
        # （中身はあとでスクロールの中へ移されるので、いま mid を持っている並びを探す）
        for v in self.findChildren(QtWidgets.QBoxLayout):
            if v.indexOf(self._mid) >= 0:
                cols = bool(left or right or not simple)
                v.setStretchFactor(self._mid, 1 if cols else 0)
                for pw in (getattr(self, "panel", None), getattr(self, "panel4", None)):
                    if pw is not None and v.indexOf(pw) >= 0:
                        v.setStretchFactor(pw, 0 if cols else 1)      # 列が空のときは、③④の中身が縦を使う
                break

    def _apply_mode(self):
        """表示を、いまのモード・段に合わせる（部品は作り直さない。出し入れするだけ）。"""
        simple = self._mode == "simple"
        step = self._step
        self.b_mode.setText("全部表示" if simple else "かんたん表示")
        self.lbl_conn.setVisible(simple and step < 3)     # ③④は、下の帯が今のつながり方を言う
        if simple:
            self._refresh_conn()
            if self.is_driver():                          # 駆動装置: 社内の機械にはつながない（「③でつなぎます」と言わない）
                self.lbl_conn.setText("○ 駆動装置で測るので、社内の機械にはつなぎません")
                self.lbl_conn.setStyleSheet("color:#64748b;")
        if hasattr(self, "_f1"):
            self._f1.setStretchFactor(self.found_scroll, 1)          # 一覧は伸ばす（かんたん表示は高さ150まで。残りは下の空き）
            self._f1.setStretch(self._f1.count() - 1, 1 if simple else 0)
        self._fit_found(simple)
        for wd in (self.lbl_steps, self.lbl_decided, self.b_back, self.b_next):
            wd.setVisible(simple)
        for wd in (self.b_adv, self.b_view, self.b_make, self.b_machine):
            wd.setVisible(not simple)
        self.panel4.setVisible(simple and step == 4)
        offer, offer_text = (W.program_offer(step, params_ok=self._params_ok or self._params_same)
                             if simple else (False, ""))
        self.lbl_now.setVisible(simple and ((step == 3 and self._writer is not None)
                                            or (step == 4 and self._prog_dlg is not None)))
        self.b_measure.setVisible(simple and step == 4 and self.handoff is not None)
        self._refresh_use_box(simple, step)
        if not simple:
            self.b_go_driver.setVisible(self.is_driver())
        self.b_prog.setVisible(offer)
        if offer:
            self.b_prog.setText(offer_text)
        if not simple:
            self.lbl_flow.setVisible(True)
            for wd in (self.box0, self.box1, self.box2, self.box3, self.lbl_basic_dir):
                wd.setVisible(True)
            self.box_motor.setVisible(True)
            self.panel.setVisible(False)
            self.b_file.setVisible(False)
            self.lbl_guide.setVisible(True)
            self._update_reg_box()
            self._fit_columns()
            return
        st = W.step_state(step, **self._step_inputs())
        self.lbl_flow.setVisible(False)
        self.lbl_guide.setVisible(False)
        self.lbl_basic_dir.setVisible(False)
        places_missing = not (self._abs_dir("param_product_dir") and Path(self._abs_dir("param_product_dir")).is_dir())
        self.box0.setVisible(step == 1 and places_missing)
        self.box1.setVisible(step == 1)
        self.box_motor.setVisible(bool(self._files) and bool(self._selected_files())
                                  and (step == 1 or (step == 2 and self._pick_open)))
        self._show_motor_info()
        self.box2.setVisible(step == 2)
        basic_missing = not self.e_basic.text().strip()
        self.box3.setVisible(step == 2 and basic_missing and self.cmb_ctrl.currentData() not in (None, -1))
        self.panel.setVisible(step == 3)
        self.b_file.setVisible(step == 2)
        self.b_back.setVisible(step > 1)
        self.b_next.setVisible(step < 3 and not (step == 1 and self.is_driver()))
        self.b_go_driver.setVisible(step == 1 and self.is_driver())
        if step == 1 and self.is_driver():
            self.box_motor.setVisible(False)          # 駆動装置: 社内のモーター・号機は使わない
        self.b_next.setEnabled(st["can_next"])
        self.b_next.setText("次へ: 制御装置を選ぶ ▶" if step == 1 else "次へ: 機械につなぐ ▶")
        names = []
        for n in W.STEPS:
            t = W.STEP_TITLES[n]
            if n > 1 and step == 1 and self.is_driver():
                names.append(f"<span style='color:#94a3b8;'>{t}（駆動装置なので使いません）</span>")
            elif n == 3 and step == 4 and not (self._params_ok or self._params_same):
                names.append(f"<span style='color:#94a3b8;'>{t}（送らない）</span>")
            elif n < step:
                names.append(f"<span style='color:#166534;'>✓ {t}</span>")
            elif n == step:
                if n == 1 and self.is_driver():
                    t = "① 型式（受注番号か型式で探す）"
                names.append(f"<b style='color:#1d4ed8;'>▶ {t}</b>")
            else:
                names.append(f"<span style='color:#94a3b8;'>{t}</span>")
        self.lbl_steps.setText("　─　".join(names))
        ctl = ""
        i = self.cmb_ctrl.currentData()
        if i is not None and 0 <= i < len(self._cand):
            ctl = self._cand[i][0].label()
        sel = self._selected_files()
        self.lbl_decided.setText("決めたこと: " + (W.summary(
            seiban=self.e_seiban.text().strip(), model=self.e_model.text().strip(),
            kinds="＋".join(f["kind"] for f in sel), motor=self.cmb_motor.currentData() or "",
            motor_id=self.e_motor_id.text().strip(), ctrl=ctl,
            semi=self._semi_choice() and bool((self._semi_info or {}).get("results"))) or "（まだありません）"))
        if st["missing"] and step < 3:
            self.lbl_decided.setText(self.lbl_decided.text() + "\n▶ 次にやること: " + st["missing"][0])
            self.lbl_decided.setStyleSheet("padding:6px; border-radius:4px; background:#eff6ff; color:#1d4ed8;"
                                           "font-weight:bold;")
        elif step == 1 and self.is_driver():
            self.lbl_decided.setText(self.lbl_decided.text() + "\n✓ 駆動装置で測ります。社内の号機は使いません。右下の『測定へ進む』を押してください。")
            self.lbl_decided.setStyleSheet("padding:6px; border-radius:4px; background:#dcfce7; color:#166534;"
                                           "font-weight:bold;")
        elif step < 3:
            self.lbl_decided.setText(self.lbl_decided.text() + "\n✓ そろいました。右下の『次へ』を押してください。")
            self.lbl_decided.setStyleSheet("padding:6px; border-radius:4px; background:#dcfce7; color:#166534;"
                                           "font-weight:bold;")
        else:
            self.lbl_decided.setStyleSheet("color:#475569;")
        if st.get("warnings") and step < 3:
            self.lbl_decided.setText(self.lbl_decided.text() + "\n⚠ " + "\n⚠ ".join(st["warnings"]))
        self._update_reg_box()
        self._update_pick_ui()
        self._fit_columns()
        if self.embedded:
            self._hide_long_text()

    def guide_brief(self):
        """はじめてモード用: いまの段と、案内の材料（読むだけ）。"""
        st = W.step_state(self._step, **self._step_inputs())
        return dict(step=self._step, kind=self.now_kind, text=self.now_raw, missing=list(st["missing"]),
                    done=self.handoff is not None)

    def _hide_long_text(self):
        for wd in (self.lbl_steps, self.lbl_decided, self.lbl_now, self.lbl_conn):
            wd.setVisible(False)

    def _on_next(self):
        st = W.step_state(self._step, **self._step_inputs())
        if not st["can_next"]:
            return
        if self._step == 2:
            job = self._machine_job()
            if job is None:
                return
            (settings, plan_fn), kw = job
            self._open_writer(settings, plan_fn, kw)
        self._step += 1
        self._apply_mode()

    def _on_back(self):
        if self._step <= 1:
            return
        if self._step == 4:
            self._close_prog()
            self._step = 2                 # ③のパラメータ送信は、②から「次へ」でもう一度できる
            self._apply_mode()
            return
        if self._step == 3 and self._writer is not None and not self._close_writer():
            return
        self._step -= 1
        self._apply_mode()

    def _open_writer(self, settings, plan_fn, kw):
        """段③: 機械へ直接書く窓を、この画面の中に入れる（別の窓を開かない）。"""
        self._close_writer(force=True)
        d = FocasWriteDialog(self, settings, plan_fn, **kw)
        d.setWindowFlags(QtCore.Qt.Widget)
        d.arrange_embedded()
        self.panel.layout().addWidget(d)
        self._params_ok = False
        self._params_same = False
        d.write_finished.connect(self._on_writer_finished)
        d.lbl_lead.setText("書くもの: " + (d._subtitle or "—"))   # 上の帯が案内するので、ここは何を書くかだけ
        d.show()
        self._writer = d
        self._now_timer.start()
        self._tick_now()
        if self._writer_auto:                     # 基本自動: つなぐ → 控え まで（読むだけ）。書くのは人が押したときだけ
            QtCore.QTimer.singleShot(0, lambda: d is self._writer and not d._busy and not d._connected
                                     and d.connect_machine())

    NOW_STYLE = {
        "do": "background:#eff6ff; color:#1d4ed8; border:2px solid #3b82f6;",
        "wait": "background:#f1f5f9; color:#334155; border:2px solid #94a3b8;",
        "stop": "background:#fef2f2; color:#b91c1c; border:2px solid #ef4444;",
        "done": "background:#dcfce7; color:#166534; border:2px solid #22c55e;",
    }

    def _tick_now(self):
        """段③の帯を、入れた窓の状態から書き直す（0.5秒ごと。読むだけ）。"""
        d = self._writer
        if d is None and self._prog_dlg is not None and self._step == 4:
            return self._tick_now_prog()
        if d is None:
            self._now_timer.stop()
            return
        try:
            g = d.guide_state()
        except Exception:
            return
        head = {"do": "▶ 次にやること: ", "wait": "… ", "stop": "■ 止まっています: ", "done": "✓ "}[g["kind"]]
        self._set_now(head + g["text"], g["kind"])
        same = bool(g["next"]) and not self._params_ok
        if same != self._params_same:
            self._params_same = same
            self._apply_mode()

    def _tick_now_prog(self):
        """段④の帯（測定プログラムを送る）。読むだけ。"""
        d, plan = self._prog_dlg, self._p_plan or {}
        results = list(self._p_results.values())
        nums = [n for p in plan.get("programs") or [] for n in p["numbers"]]
        g = flow_guide.program_guide(
            connected=d._connected, busy=d._busy, state_text=d.lbl_state.text(),
            estop=(d.lbl_estop.text() if d._connected else ""), has_backup=d._backup is not None,
            problems=(self.lbl_p_problem.text() if not plan.get("programs") or plan.get("problems") else ""),
            done_text=(self.lbl_p_done.text() if self.handoff is not None else ""),
            mismatch=bool(WP.mismatched_numbers(results)),
            differs=sum(1 for n in nums if self._p_states.get(n) == "differs" and n not in self._p_results),
            sent_bad=any(WP.row_status(self._p_results.get(n))[1] == "bad" for n in nums))
        head = {"do": "▶ 次にやること: ", "wait": "… ", "stop": "■ 止まっています: ", "done": ""}[g["kind"]]
        self._set_now(head + g["text"], g["kind"])

    def _set_now(self, text, kind):
        self.now_kind, self.now_raw = kind, text          # はじめてモードが短い言葉にするために読む
        if self.embedded:
            return
        if text != self.lbl_now.text():
            self.lbl_now.setText(text)
            self.lbl_now.setStyleSheet("padding:8px; border-radius:4px; font-weight:bold;"
                                       + self.NOW_STYLE[kind])
        wd = self.lbl_now.width()
        if wd > 50:                               # 折り返した文が切れない高さにする（幅が変わっても追いかける）
            # 文字そのものの高さから決める。heightForWidth は今の最低の高さを含んで返すので、使うと 0.5 秒ごとに +20 ずつ伸び続けた
            # （会社PC 150% の確認: 30 秒で帯が画面を埋めた）
            fm = self.lbl_now.fontMetrics()
            f = self.lbl_now.font()
            f.setBold(True)
            fm = QtGui.QFontMetrics(f)
            h = fm.boundingRect(0, 0, max(10, wd - 16), 10000, QtCore.Qt.TextWordWrap, self.lbl_now.text()).height() + 20     # 余白 8px×2 と枠
            if h > 20 and h != self.lbl_now.minimumHeight():
                self.lbl_now.setMinimumHeight(h)

    def _close_writer(self, force=False):
        """入れた窓を片づける。書いている最中は、今の窓と同じ確認をする。片づけたら True。"""
        d = self._writer
        if d is None:
            return True
        if not force and d._busy and d._mode in ("write", "undo"):
            if not d._confirm_close():          # 書いている最中だけ、今の窓と同じ確認をする
                return False
        try:
            d._shutdown()
        except Exception:
            pass
        d.setParent(None)
        d.deleteLater()
        self._writer = None
        self._now_timer.stop()
        return True

    def _on_writer_finished(self, ok):
        """段③の書込が終わった。全部書けて読み戻しも合ったときだけ、段④への案内を出す。"""
        self._params_ok = bool(ok)
        w = self._writer
        try:
            if w is not None and ((w._result is not None and w._result.power_cycle) or w._stage1_done):
                self.power_cycled = True
        except Exception:
            pass
        self._apply_mode()

    def reject(self):
        if self._writer is not None and not self._close_writer():
            return
        self._close_prog()
        super().reject()

    def accept(self):
        if self._writer is not None and not self._close_writer():
            return
        self._close_prog()
        super().accept()

    # ----- 段④: 測定プログラムを送る -----
    def _build_program_panel(self):
        """段④の部品。分け方（4択）・番号と結果の一覧・送る窓（FocasProgramSendDialog を入れる）。"""
        self.panel4 = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(self.panel4)
        lay.setContentsMargins(0, 0, 0, 0)
        self.lbl_p_intro = QtWidgets.QLabel(
            "続けて、<b>測定プログラム</b>（回転テーブルを少しずつ回して測るための、機械の動きの手順）を機械に入れます。"
            "製品の型式から測る条件を引いて、自動で作ります。"
            "下の「送る」を押すと、機械のメモリに書いて、書けたか読み戻して確かめます。"
            "<b>機械は動かしません。測定の開始（スタート）は機械側で押してください。</b>")
        self.lbl_p_intro.setTextFormat(QtCore.Qt.RichText)
        self.lbl_p_intro.setWordWrap(True)
        lay.addWidget(self.lbl_p_intro)
        krow = QtWidgets.QHBoxLayout()
        self.lbl_p_kind = QtWidgets.QLabel("")
        self.lbl_p_kind.setWordWrap(True)
        self.cmb_p_kind = QtWidgets.QComboBox()
        if self._normal:                    # 通常の画面: 2軸の製品は、測る方を人が選ぶまで作らない（初めはどちらも選ばない）
            self.cmb_p_kind.addItem("（測るのは回転？傾斜？ 選んでください）", None)
        self.cmb_p_kind.addItem("回転として作る", False)
        self.cmb_p_kind.addItem("傾斜として作る", True)
        set_kind_icons(self.cmb_p_kind, lambda i: bool(self.cmb_p_kind.itemData(i)))
        self.cmb_p_kind.setVisible(False)
        self.cmb_p_kind.activated.connect(self._p_kind_chosen)
        krow.addWidget(self.lbl_p_kind, 1)
        krow.addWidget(self.cmb_p_kind)
        lay.addLayout(krow)
        box = QtWidgets.QGroupBox("分け方")
        bl = QtWidgets.QVBoxLayout(box)
        self.grp_p = QtWidgets.QButtonGroup(self)
        self.rad_p = {}
        for key, label in WP.CHOICES:
            r = QtWidgets.QRadioButton(label)
            self.rad_p[key] = r
            self.grp_p.addButton(r)
            bl.addWidget(r)
            r.toggled.connect(lambda on, k=key: on and self._p_choice_chosen(k))
        self.lbl_p_why = QtWidgets.QLabel("")
        self.lbl_p_why.setWordWrap(True)
        bl.addWidget(self.lbl_p_why)
        lay.addWidget(box)
        self.lbl_p_prev = QtWidgets.QLabel("")
        self.lbl_p_prev.setWordWrap(True)
        self.lbl_p_prev.setStyleSheet("color:#166534; font-weight:bold;")
        self.lbl_p_prev.setVisible(False)
        lay.addWidget(self.lbl_p_prev)
        self.tbl_p = QtWidgets.QTableWidget(0, 4)
        self.tbl_p.setHorizontalHeaderLabels(["機械に入れるもの", "番号", "入れ替える", "いまの機械／結果"])
        self.tbl_p.verticalHeader().setVisible(False)
        self.tbl_p.horizontalHeader().setStretchLastSection(True)
        self.tbl_p.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tbl_p.setMinimumHeight(60)
        self.tbl_p.setMaximumHeight(150)
        lay.addWidget(self.tbl_p)
        self.b_p_detail = QtWidgets.QPushButton("くわしく見る（Gコード）")
        self.b_p_detail.setCheckable(True)
        self.b_p_detail.toggled.connect(lambda on: self.txt_p_code.setVisible(bool(on)))
        lay.addWidget(self.b_p_detail)
        self.txt_p_code = QtWidgets.QPlainTextEdit()
        self.txt_p_code.setReadOnly(True)
        self.txt_p_code.setMaximumHeight(160)
        self.txt_p_code.setVisible(False)
        lay.addWidget(self.txt_p_code)
        self.chk_p_numbers = QtWidgets.QCheckBox("番号を変える（ふつうは変えません）")
        self.chk_p_numbers.toggled.connect(self._p_numbers_toggled)
        lay.addWidget(self.chk_p_numbers)
        self.lbl_p_problem = QtWidgets.QLabel("")
        self.lbl_p_problem.setWordWrap(True)
        self.lbl_p_problem.setStyleSheet("color:#b91c1c; font-weight:bold;")
        self.lbl_p_problem.setVisible(False)
        lay.insertWidget(1, self.lbl_p_problem)          # 困ったこと・登録の道・種類選びは、分け方より上に出す（下に隠れて見つからなかった）
        self.box_p_register = QtWidgets.QWidget()          # 測定条件が無い型式: 行き止まりにせず、その場で登録して先へ進む
        rl = QtWidgets.QHBoxLayout(self.box_p_register)
        rl.setContentsMargins(0, 0, 0, 0)
        self.b_p_reg_kind = QtWidgets.QPushButton("測り方を種類別に登録する…")
        self.b_p_reg_kind.clicked.connect(lambda: self._p_register("kind"))
        self.b_p_reg_cond = QtWidgets.QPushButton("測り方を手で入れる…")
        self.b_p_reg_cond.clicked.connect(lambda: self._p_register("cond"))
        rl.addWidget(self.b_p_reg_kind)
        rl.addWidget(self.b_p_reg_cond)
        rl.addStretch(1)
        self.box_p_register.setVisible(False)
        lay.insertWidget(2, self.box_p_register)
        self.box_p_kinds = QtWidgets.QWidget()              # 登録した種類が複数あって決まらない: どれで作るか選ぶ
        self.box_p_kinds_lay = QtWidgets.QHBoxLayout(self.box_p_kinds)
        self.box_p_kinds_lay.setContentsMargins(0, 0, 0, 0)
        self.box_p_kinds.setVisible(False)
        lay.insertWidget(3, self.box_p_kinds)
        self.lbl_p_done = QtWidgets.QLabel("")
        self.lbl_p_done.setWordWrap(True)
        self.lbl_p_done.setStyleSheet("color:#166534; font-weight:bold;")
        self.lbl_p_done.setVisible(False)
        lay.addWidget(self.lbl_p_done)
        self.b_p_lf = QtWidgets.QPushButton("うまく入らなかったとき: 区切りを LF のみにして送り直す…")
        self.b_p_lf.setToolTip("読み戻しが違った番号だけを、行の区切りを LF（改行だけ）に変えて、もう一度書きます。"
                               "自動ではやりません。押したときだけ書きます。")
        self.b_p_lf.setVisible(False)
        self.b_p_lf.clicked.connect(self._p_resend_lf)
        lay.addWidget(self.b_p_lf)
        lay.addStretch(1)                                # 余った高さは下へ（説明と分け方の間が空いた・2026-12-05）
        self.panel4.setVisible(False)
        self._prog_dlg = None
        self._prog_client_factory = None        # 試験用: 偽クライアントを返す関数
        self._prog_auto = True                  # 本番は True（入れた IP に居なければ探す）。試験は False
        self._p_masters = None
        self._p_plan = None
        self._p_tilt = None                     # None=製品から自動
        self._p_choice = None                   # None=自動
        self._p_results = {}                    # 番号 → 送った結果の1行
        self._p_spins = []
        self._p_over = []
        self._p_filling = False
        self._p_resending = False
        self._p_states = {}                     # 番号 → 機械の中を確かめた結果（new/same/differs/unknown）

    def _p_log_path(self):
        p = str(self.settings.get("prog_log_csv") or "")
        return Path(p) if p else app_dir() / WP.LOG_NAME

    def _p_host(self):
        """測定の画面（MainWindow）。登録の画面を開く先。見つからなければ None。"""
        w = self.parent()
        for _ in range(8):
            if w is None:
                return None
            if hasattr(w, "show_kind_conditions") and hasattr(w, "show_condition_editor"):
                return w
            h = getattr(w, "host", None)
            if h is not None and hasattr(h, "show_kind_conditions"):
                return h
            w = w.parent() if hasattr(w, "parent") else None
        return None

    def _p_fill_kind_choices(self, has_problem):
        lay = self.box_p_kinds_lay
        while lay.count():
            it = lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        host = self._p_host()
        kinds, cur = [], ""
        if has_problem and host is not None:
            try:
                st = host.easy_kind_state()
                kinds, cur = st.get("kinds") or [], st.get("kind") or ""
            except Exception:
                kinds = []
        show = bool(kinds) and not cur and not self._kind
        self.box_p_kinds.setVisible(show)
        if not show:
            return
        lay.addWidget(QtWidgets.QLabel("どの種類で作りますか？"))
        for k in kinds:
            b = QtWidgets.QPushButton(k["label"])
            b.setToolTip(k.get("hint", ""))
            b.clicked.connect(lambda _c=False, kk=k["kind"]: self._p_pick_kind(kk))
            lay.addWidget(b)
        lay.addStretch(1)

    def _p_pick_kind(self, kind):
        host = self._p_host()
        try:
            host.easy_set_kind(kind)
        except Exception:
            pass
        self._kind = kind
        self._kind_table = None
        self._p_results = {}
        self._p_refresh()

    def _p_register(self, which):
        """測り方の登録画面を開き、閉じたら、送るプログラムを作り直す（登録できていれば、そのまま先へ進める）。"""
        host = self._p_host()
        if host is None:
            return
        try:
            if which == "kind":
                host.show_kind_conditions(self._p_model())
            else:
                host.show_condition_editor()
        except Exception as e:
            self.lbl_p_problem.setText(f"登録の画面を開けませんでした: {e}")
            return
        try:
            self._p_masters = load_masters(self.settings)         # 登録した内容を読み直す（前の写しを持ち越さない）
        except Exception:
            self._p_masters = {}
        self._kind_table = None
        try:
            host.refresh_kind_choices()
            k = host.active_kind()
            if k:
                self._kind = k                                    # 登録したら、その種類で作る（選び直しを頼まない）
        except Exception:
            pass
        self._p_results = {}
        self._p_refresh()

    def _p_kind_table(self):
        """種類別の表。種類を選んでいないときも返す（種類が空の行＝型式の標準の登録を、ほかに条件が無いときに使う。
        2026-12-05 洗い出し: 傾斜の登録を種類別の表に入れても、かんたん作成が見なかった）。"""
        if self._kind_table is None:
            try:
                self._kind_table = KR.load_table(self.settings, self._p_masters or None)
            except Exception:
                self._kind_table = {"rotary": [], "tilt": [], "plan": [], "problems": []}
        return self._kind_table

    def _p_model(self):
        model = self.e_model.text().strip()
        if not model:
            for f in self._selected_files():
                model = str((f.get("meta") or {}).get("model") or "").strip()
                if model:
                    break
        return model

    def _on_prog(self):
        """「続けてプログラムを送る」。段③（パラメータの書込）が書き終わっていれば、その窓を片づけて段④へ。"""
        if self._writer is not None and not self._close_writer():
            return
        self._enter_programs()
        self._step = 4
        self._apply_mode()

    def _enter_programs(self):
        self._close_prog()
        try:
            self._p_masters = load_masters(self.settings)
        except Exception:
            self._p_masters = {}
        self._p_tilt, self._p_choice = None, None
        self._p_results, self._p_states = {}, {}
        self.lbl_p_done.setVisible(False)
        self.handoff = None
        self._now_timer.start()
        d = FocasProgramSendDialog(self, self.settings, b"", fanuc.DEFAULT_EOB, wizard=True, auto=self._prog_auto,
                                   client_factory=self._prog_client_factory)
        d.setWindowFlags(QtCore.Qt.Widget)
        unwrap_scrollable(d)                 # 外の画面がスクロールする。中にもあると二重になり「送る」の枠が1行しか見えなかった
        d.sent.connect(self._p_on_sent)
        d.inspected.connect(self._p_on_inspected)
        lay4 = self.panel4.layout()
        pos = lay4.indexOf(self.tbl_p)
        if pos >= 0:                         # 「送る」は表のすぐ下（下に隠れて見つからなかった）
            lay4.insertWidget(pos + 1, d)
        else:
            lay4.addWidget(d)
        self._prog_dlg = d
        self._p_refresh()
        d.show()
        QtCore.QTimer.singleShot(0, d._auto_connect_now)     # 基本自動: 開いたらつなぐ（控えと機械の中の確認も自動。書くのは「送る」を押したときだけ）

    def _close_prog(self):
        d = self._prog_dlg
        if d is None:
            return
        try:
            d._shutdown()
        except Exception:
            pass
        d.setParent(None)
        d.deleteLater()
        self._prog_dlg = None
        self.b_p_lf.setVisible(False)
        if self._writer is None:
            self._now_timer.stop()

    def _p_kind_chosen(self, _i):
        d = self.cmb_p_kind.currentData()
        self._p_tilt = None if d is None else bool(d)
        self._p_results = {}
        self._p_refresh()

    def _p_choice_chosen(self, key):
        if self._p_filling or key == self._p_choice:
            return
        self._p_choice = key
        self._p_results = {}
        self._p_refresh()

    def _p_numbers_toggled(self, on):
        for _role, sp in self._p_spins:
            sp.setEnabled(bool(on))
        if not on:
            self._p_results = {}
            self._p_refresh()

    def _p_axes(self):
        """アプリが決めた製品の軸 [(種別, 軸の文字)]。測定プログラムは、この軸を動かす（設定に残った軸ではなく）。"""
        sel = self._selected_files()
        if self._decided_axes:
            return [(k, a) for k, a in self._decided_axes.items() if a]
        if self._decided_axis and len(sel) == 1:
            return [(sel[0].get("kind") or "", self._decided_axis)]
        # 決めていない（同じ容量の軸が複数など）: パラメータを書く先（②の割当）と同じ軸にする（2026-12-05 洗い出し:
        # 書くのは X、プログラムは設定の Z、で食い違った）
        idx = self.cmb_ctrl.currentData() if hasattr(self, "cmb_ctrl") else None
        if idx is not None and 0 <= idx < len(getattr(self, "_cand", []) or []):
            asg = self._cand[idx][1]
            if len(asg) == len(sel):
                return [(f.get("kind") or "", str(a or "").strip().upper()[:1]) for f, a in zip(sel, asg) if a]
        return []

    def _p_numbers(self):
        if not self.chk_p_numbers.isChecked() or not self._p_spins:
            return None
        return {role: sp.value() for role, sp in self._p_spins}

    def _p_number_edited(self, _v):
        if not self._p_filling:
            self._p_results = {}
            self._p_refresh(rebuild_table=False)

    def _p_refresh(self, rebuild_table=True):
        """分け方・種別・番号から、作るものを決め直して画面と送る窓へ出す。機械には触らない。"""
        self._p_filling = True
        try:
            kinds = [f["kind"] for f in self._selected_files()]
            plan = WP.make_plan(self.settings, self._p_masters or {}, self._p_model(), kinds,
                                tilt=self._p_tilt, choice=self._p_choice, numbers=self._p_numbers(),
                                kind=self._kind, kind_table=self._p_kind_table(), axes=self._p_axes())
            if self._normal and plan.get("ambiguous") and self._p_tilt is None:
                # 2軸で両方を書いたとき: どちらのプログラムかを黙って回転にしない（2026-12-12 利用者・設計 B3/E5）
                plan = dict(plan, programs=[], need_tilt=True,
                            problems=["測るのは回転か傾斜かを、右の欄で選んでください（2軸の製品です。初めはどちらも選ばれていません）"])
            self._p_plan = plan
            ax = plan.get("axis") if not any("軸" in x and "決" in x for x in plan.get("problems") or []) else ""
            self.lbl_p_kind.setText(plan["kind_note"] + (f"　<b>動かす軸: {ax}軸</b>（パラメータを書く軸と同じ）" if ax else ""))
            self.cmb_p_kind.setVisible(plan["ambiguous"])
            want = None if plan.get("need_tilt") else bool(plan["tilt"])
            self.cmb_p_kind.setCurrentIndex(next((i for i in range(self.cmb_p_kind.count())
                                                  if self.cmb_p_kind.itemData(i) == want
                                                  and (want is not None or self.cmb_p_kind.itemData(i) is None)), 0))
            if plan.get("need_tilt"):
                self.lbl_p_kind.setText("回転と傾斜の両方を書きました。<b>今回測るのはどちらですか？</b>右の欄で選ぶと、そのプログラムを作ります。")
            for key, r in self.rad_p.items():
                r.setEnabled(key in plan["allowed"])
                r.setChecked(key == plan["choice"])
            self.lbl_p_why.setText(plan["why"])
            msgs = list(plan["problems"])
            self.lbl_p_problem.setText("\n".join(msgs))
            self.lbl_p_problem.setVisible(bool(msgs))
            self.box_p_register.setVisible(bool(msgs) and not plan.get("need_tilt") and bool(self._p_model())
                                           and self._p_host() is not None)
            self._p_fill_kind_choices(bool(msgs) and not plan.get("need_tilt"))
            if rebuild_table:
                self._p_fill_table(plan)
            self._p_states = {}
            self.lbl_p_done.setVisible(False)
            self.handoff = None
            self.b_measure.setVisible(False)
            self.txt_p_code.setPlainText("\n\n".join(p["text"] for p in plan["programs"]))
            prev = None
            if plan["programs"] and not plan["problems"]:
                prev = WP.same_as_last(WP.read_log(self._p_log_path()), self._p_model(),
                                       WP.fingerprints(plan["programs"]))
            if prev:
                self.lbl_p_prev.setText(f"前回と同じプログラムです（{prev['日時']}・号機{prev['号機'] or '未選択'}"
                                        "で送りました）。")
            self.lbl_p_prev.setVisible(bool(prev))
            self._p_set_job()
        finally:
            self._p_filling = False

    def _p_fill_table(self, plan):
        self._p_spins, self._p_over = [], []
        slots = plan["slots"] if plan["programs"] else []
        lines = {}
        for p in plan["programs"]:
            lines.update(p.get("lines") or {})
        self.tbl_p.setRowCount(len(slots))
        rows_h = self.tbl_p.horizontalHeader().sizeHint().height() + 6 + max(1, len(slots)) * 28
        self.tbl_p.setFixedHeight(max(60, min(150, rows_h)))      # 空の行ぶんの空きを作らない（送るが下に隠れた）
        for i, s in enumerate(slots):
            it0 = QtWidgets.QTableWidgetItem(lines.get(s["number"]) or s["label"])
            it0.setToolTip(s["label"])
            self.tbl_p.setItem(i, 0, it0)
            sp = QtWidgets.QSpinBox()
            sp.setRange(1, 9999)
            sp.setPrefix("O")
            sp.setValue(int(s["number"]))
            sp.setEnabled(self.chk_p_numbers.isChecked())
            sp.valueChanged.connect(self._p_number_edited)
            self.tbl_p.setCellWidget(i, 1, sp)
            self._p_spins.append((s["role"], sp))
            ck = QtWidgets.QCheckBox("入れ替える")
            ck.setToolTip("機械に同じ番号があって中身が違うとき、消して入れ替えます。ふつうはチェックしません"
                          "（チェックが無ければ書かずに飛ばします）。入れ替える前の古い方は、つないだときに取った控え"
                          "（機械のプログラム一覧ごと）に入っています。")
            self.tbl_p.setCellWidget(i, 2, ck)
            self._p_over.append((s, ck))
            self.tbl_p.setItem(i, 3, QtWidgets.QTableWidgetItem(""))
        self.tbl_p.resizeColumnsToContents()
        self._p_show_results()

    def _p_overwrite_numbers(self):
        out = set()
        for (_s, ck), (_r, sp) in zip(self._p_over, self._p_spins):
            if ck.isChecked():
                out.add(sp.value())
        return out

    def _p_nc(self):
        plan = self._p_plan
        if not plan or not plan["programs"] or plan["problems"]:
            return b""
        progs = []
        for p in plan["programs"]:
            progs += focas_ops.split_programs(p["nc"], fanuc.DEFAULT_EOB)
        return focas_ops.join_programs(progs, fanuc.DEFAULT_EOB)

    def _p_set_job(self):
        d = self._prog_dlg
        if d is not None:
            groups = WP.groups_of(self._p_plan["programs"]) if self._p_plan and not self._p_plan["problems"] else []
            d.set_job(self._p_nc(), fanuc.DEFAULT_EOB, overwrite_fn=self._p_overwrite_numbers, groups=groups)

    def _p_show_results(self):
        for i in range(len(self._p_over)):
            num = self._p_spins[i][1].value()
            text, kind = WP.row_status(self._p_results.get(num))
            if kind == "none" and num in self._p_states:       # 送る前: 機械の中を確かめた結果
                text, kind = WP.state_text(self._p_states[num]), \
                    ("ok" if self._p_states[num] == "same" else "skip" if self._p_states[num] != "new" else "none")
            cell = self.tbl_p.item(i, 3)
            if cell is None:
                continue
            cell.setText(text)
            color = {"ok": "#166534", "bad": "#b91c1c", "skip": "#92400e"}.get(kind, "#64748b")
            cell.setForeground(QtGui.QBrush(QtGui.QColor(color)))
        self.tbl_p.resizeColumnsToContents()

    def _p_on_inspected(self, states):
        self._p_states = dict(states)
        for (_s, ck), (_r, sp) in zip(self._p_over, self._p_spins):
            st = self._p_states.get(sp.value())
            if st == "app_old":                 # 前にアプリが作った古いもの → 入れ替える（見えるようにチェック）
                ck.setEnabled(True)
                ck.setChecked(True)
            elif st == "differs":               # 手で作ったものなど → 消さない（2026-12-05 利用者）
                ck.setChecked(False)
                ck.setEnabled(False)
            else:
                ck.setEnabled(True)
        self._p_show_results()
        plan = self._p_plan or {}
        nums = [n for p in plan.get("programs") or [] for n in p["numbers"]]
        if nums and not plan.get("problems") and all(self._p_states.get(n) == "same" for n in nums):
            mains = "・".join(f"O{p['numbers'][0]:04d}" for p in plan["programs"])
            self.lbl_p_done.setText(f"✓ 測定プログラム {mains} は、もう同じ中身で機械に入っています。送るものはありません。"
                                    "右下の『測定へ進む』を押してください（まだ機械は動かしません。"
                                    "測定の画面で『取込開始』を押してから、機械を起動します）。")
            self.lbl_p_done.setVisible(True)
            self.handoff = dict(WP.handoff(self._p_masters or {}, self._p_model(), plan), product_model=self._p_model())
            self.b_measure.setVisible(self._mode == "simple" and self._step == 4)

    def _p_on_sent(self, res):
        for it in res.get("items", []):
            self._p_results[it["number"]] = it
        self._p_show_results()
        plan = self._p_plan or {}
        if plan.get("programs"):                  # 送ったもの（番号・日時・号機・型式）を記録に残す
            try:
                unit = self._prog_dlg.cmb_unit.currentData() if self._prog_dlg is not None else ""
                WP.append_log(self._p_log_path(), self._p_model(), unit or "", plan.get("choice", ""),
                              res.get("items", []), WP.fingerprints(plan["programs"]))
            except Exception:
                pass
        done = bool(plan.get("programs")) and all(
            WP.row_status(self._p_results.get(n))[1] == "ok"
            or (self._p_results.get(n) or {}).get("skip_reason") == "same"
            for p in plan["programs"] for n in p["numbers"]) \
            and not WP.mismatched_numbers(list(self._p_results.values())) and res.get("ok")
        if done:
            mains = "・".join(f"O{p['numbers'][0]:04d}" for p in plan["programs"])
            self.lbl_p_done.setText(f"✓ 測定プログラム {mains} が機械に入りました。次は測定です。"
                                    "右下の『測定へ進む』を押してください（まだ機械は動かしません。"
                                    "測定の画面で『取込開始』を押してから、機械を起動します）。")
            self.handoff = dict(WP.handoff(self._p_masters or {}, self._p_model(), plan), product_model=self._p_model())
        self.lbl_p_done.setVisible(bool(done))
        self.b_measure.setVisible(self._mode == "simple" and self._step == 4 and self.handoff is not None)
        if plan.get("choice"):
            self.settings["wizard_prog_choice"] = plan["choice"]
            try:
                save_settings(self.settings)
            except Exception:
                pass
        bad = WP.mismatched_numbers(list(self._p_results.values()))
        self.b_p_lf.setVisible(bool(bad))
        if self._p_resending:                   # 送り直しが終わったら、窓の中身を ふだんの形に戻す
            self._p_resending = False
            self._p_set_job()

    def _confirm_lf(self, numbers):
        r = QtWidgets.QMessageBox.question(
            self, "LF のみで送り直す",
            "読み戻しが違った " + "・".join(f"O{n}" for n in numbers) + " を、行の区切りを LF（改行だけ）にして、"
            "もう一度書きます。\n機械にある同じ番号は消して入れ替えます。\nよろしいですか？")
        return r == QtWidgets.QMessageBox.Yes

    def _p_resend_lf(self):
        """「うまく入らなかったとき」の補助。自動ではやらない。押したときだけ、読み戻しが違った番号を LF のみで書き直す。"""
        d, plan = self._prog_dlg, self._p_plan
        if d is None or not plan or not plan["programs"]:
            return
        nums = WP.mismatched_numbers(list(self._p_results.values()))
        if not nums or not self._confirm_lf(nums):
            return
        nc = WP.lf_resend_nc(plan["programs"], nums)
        if not nc:
            return
        self._p_resending = True
        d.set_job(nc, fanuc.EOB_LF, overwrite_fn=lambda: set(nums), inspect=False)
        d.start_check()

    def _make_file_simple(self):
        """かんたん表示から「ファイルを作る」。出力先が無ければ、先に選んでもらう。"""
        out = self.e_out.text().strip()
        if not out or not Path(out).is_dir():
            self._browse_out()
            out = self.e_out.text().strip()
            if not out or not Path(out).is_dir():
                return
        self.create()

    def create(self):
        g = self._gather(need_out=True)
        if g is None:
            return
        sel, asg, ctl, master, out, seiban, raw, axis_values, per_meta = (
            g[k] for k in ("sel", "asg", "ctl", "master", "out", "seiban", "raw",
                           "axis_values", "per_meta"))
        semi = bool(g.get("semi"))
        # 頭文字・ファイル名（T+R が選択順で並ぶ。種別不明や重複は "TR"）
        if len(sel) >= 2:
            kinds = {"傾斜": "T", "回転": "R"}
            parts = [kinds.get(f["kind"], "") for f in sel]
            prefix = ("".join(parts) if all(parts) and len(set(parts)) == len(parts)
                      else "TR")
        else:
            prefix = seiban_flow.KIND_PREFIX.get(sel[0]["kind"], "T")
        # ファイル名に 型式・軸・傾斜/回転 を入れる（選択順＝T→R の順で並べる）
        name_axes = [(nc_param.axis_name(seiban_flow_axis(a)), f["kind"])
                     for f, a in zip(sel, asg)]
        fname = out_param_name(self.settings, prefix, seiban,
                               model=self.e_model.text().strip(), axes=name_axes, semi=semi)
        axis_label = "＋".join(f"{nc_param.axis_name(ax)}" for ax in sorted(axis_values))
        # プレビュー（軸つき）
        rows = [(num, nc_param.axis_name(ax) if ax else "共通", old, new)
                for (num, ax, old, new) in param_build.preview_rows_multi(raw, axis_values)]
        zparams = self._zero_params()
        plan = self._plan(raw, axis_values=axis_values, seiban=seiban,
                          master_path=master)
        rows = [(num, nc_param.axis_name(ax) if isinstance(ax, int) and ax
                 else (ax or "共通"), old, new, kind, chg)
                for (num, ax, old, new, kind, chg) in plan["rows"]]
        sub = ("＋".join(f["kind"] for f in sel)
               + f" → {fname}（{ctl.label()}）"
               + ("\n※ フルクロの製品を、セミクロに変換して作ります（名前に SEMI が付きます。客先へ出すものではありません）" if semi else ""))
        if not ParamPreviewDialog(self, rows, subtitle=sub,
                                  out_dir=out, need=plan["need"]).exec():
            return
        try:
            # 書く前の点検（実機に無い番号・途中の % など）。以前はこの経路だけ
            # 一度も通っていなかった＝日常の入口で警告が出ていなかった
            newtext = self._confirm_out(plan["newtext"], plan["fmt"], fname, master)
            if newtext is None:
                return
            out_path = Path(out) / fname
            param_build.write_text(out_path, newtext, plan["fmt"],
                                   self.settings.get("nc_eob"))
            missing, fmt = plan["missing"], plan["fmt"]
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "作成に失敗", str(e))
            return
        controller = nc_param.controller_from_basic(master)
        total = sum(len(v) for v in axis_values.values())
        reg = []
        csv_path = self._db_path      # 読み込みと同じ解決済みパスへ登録（app_dir基準）
        for axnum, vals in axis_values.items():
            f, _a = per_meta[axnum]
            meta = f.get("meta", {})
            mode, _eff = param_build.detect_mode(
                raw, vals, axnum,
                number=self.settings.get("closed_loop_number", "1815"),
                bit=int(self.settings.get("closed_loop_bit", 1)),
                full_when=int(self.settings.get("closed_loop_full", 1)))
            n_miss = sum(1 for (_m, a) in missing if a == axnum)
            _log_ng = _log_param_creation(
                self.settings, model=meta.get("model", ""), kind=f["kind"],
                mode=("セミ（フルから変換）" if semi else mode),
                motor=meta.get("motor", ""), controller=controller,
                axis=nc_param.axis_name(axnum), seiban=seiban,
                basic=Path(master).name, out=fname,
                applied=len(vals) - n_miss, total=len(vals),
                soft=self._soft_limit(),
                zeroed="あり" if self._zero_params() else "なし")
            if csv_path and not semi:          # 変換した値は、製品の履歴(DB)に登録しない（製品の値と取り違えない）
                entry = nc_param.ParamEntry(
                    model=meta.get("model", ""), kind=f["kind"], mode=mode,
                    motor=meta.get("motor", ""), motor_no=meta.get("motor_no", ""),
                    direction=meta.get("direction", ""), gear=meta.get("gear", ""),
                    controller=controller, axis=nc_param.axis_name(axnum), seiban=seiban,
                    date=QtCore.QDate.currentDate().toString("yyyy/MM/dd"),
                    basic=Path(master).name,
                    items=[(n, vv, "") for n, vv in vals.items() if vv != ""])
                try:
                    _, action = nc_param.upsert_entry(csv_path, entry)
                    verb = {"added": "登録", "updated": "更新"}.get(action, "")
                    if verb:
                        reg.append(f"・{f['kind']}（{nc_param.axis_name(axnum)}軸）を履歴に{verb}")
                except Exception:
                    pass
        try:
            from .settings import save_settings
            self.settings["param_out_folder"] = out
            save_settings(self.settings)
        except Exception:
            pass
        msg = (f"作成しました:\n・{out_path.name}\n"
               f"（{Path(master).name} の {axis_label} 軸へ製品値を書き込み）\n"
               f"値の反映: {total - len(missing)} / {total} 件")
        if len(sel) >= 2:
            msg += "\n（2軸テーブル: 傾斜＋回転を1ファイルにまとめました）"
        if missing:
            miss = ", ".join(f"{n}({nc_param.axis_name(a)})" if a else str(n)
                             for n, a in missing[:12])
            msg += f"\n⚠ BASICに無い番号（未反映）: {miss}"
        if reg:
            msg += "\nデータベース履歴:\n" + "\n".join(reg)
        msg += "\n\n機械への入力は人が行います（PWE と電源の入れ直しに注意）。"
        if _log_ng:
            msg += "\n⚠ " + _log_ng

        QtWidgets.QMessageBox.information(self, "作成しました", msg)


def seiban_flow_axis(letter):
    """軸文字(X/Y/Z/A/B/C) → 軸番号(1〜6)。ParamWizardDialog 用の薄いラッパ。"""
    return nc_param.axis_number(letter)


class BasicOriginDialog(QtWidgets.QDialog):
    """BASICフォルダの各ファイルが「実機が出したもの」か「PC製」かの一覧。

    製品ファイルは実機のものを元に作るのが確実。PC側のマスタには、その制御装置が
    持っていない番号が入っていることがあり、書き戻すと取込が止まる。
    """

    HEADERS = ("ファイル", "種類", "出どころ", "区切り(EOB)", "行数", "CNC ID",
               "判定の根拠")

    def __init__(self, parent, rows, folder, cov=None):
        super().__init__(parent)
        self.rows = rows
        self.cov = cov
        self.setWindowTitle("BASICの出どころ判定")
        v = QtWidgets.QVBoxLayout(self)
        head = QtWidgets.QLabel(
            f"<b>{folder}</b><br>{param_origin.summarize(rows)}<br>"
            "拡張子ではなく中身のバイトで判定しています。"
            "実機のパンチ形式は区切りが <code>LF CR CR</code>、PC製は <code>LF</code>／"
            "<code>CRLF</code> です。<b>製品ファイルは「実機」の行を元に作ってください。</b>"
            "<br><span style='color:#b45309'>※分かるのは「実機と同じ形式か」までです。"
            "アプリの出力も同じ形式になるので、<b>このフォルダにアプリで作った"
            "ファイルを置かないでください</b>（実機のものと区別できなくなります）。</span>")
        head.setWordWrap(True)
        v.addWidget(head)

        # 号機マスタと突き合わせた「足りないBASIC」。次に実機から何を取ってくれば
        # よいかが、この一覧を見なくても分かるように先頭へ出す。
        if cov and (cov["pc_only"] or cov["missing"]):
            need = QtWidgets.QLabel(self._coverage_html(cov))
            need.setWordWrap(True)
            need.setTextFormat(QtCore.Qt.RichText)
            need.setStyleSheet(
                "color:#b91c1c; background:#fef2f2; border:1px solid #fecaca;"
                "border-radius:6px; padding:6px 9px;")
            v.addWidget(need)
        elif cov:
            okmsg = QtWidgets.QLabel(
                f"号機マスタの {len(cov['ok'])}台すべてに実機のBASICがあります。"
                "実機から取ってくる必要のあるものはありません。")
            okmsg.setWordWrap(True)
            okmsg.setStyleSheet(
                "color:#15803d; background:#f0fdf4; border:1px solid #bbf7d0;"
                "border-radius:6px; padding:6px 9px;")
            v.addWidget(okmsg)

        # 中身が同じ組。BASICは「基本パラメータ」なので、仕様が同じ号機なら
        # 中身も同じになるのが正常。問題になるのは「仕様が違うのに中身が同じ」
        # 場合だけなので、号機マスタの仕様と突き合わせて分ける。
        groups = param_origin.cross_unit_duplicates(rows)
        ctls = list(getattr(parent_ctls, "_controllers", []) or []) \
            if (parent_ctls := self.parent()) is not None else []
        judged = controllers.classify_duplicate_groups(groups, ctls)
        odd = [(g, why) for g, kind, why in judged if kind != "same_spec"]
        normal = [g for g, kind, _w in judged if kind == "same_spec"]
        if odd:
            lines = ["<b>中身が同じなのに仕様が違う組があります（要確認）</b>"]
            for g, why in odd:
                lines.append("・" + " ＝ ".join(g) + f"　{why}")
            lines.append("仕様が同じなら中身が同じで正常です。ここに出るのは"
                         "仕様が食い違う組なので、どちらが正しいか確認してください。")
            warn = QtWidgets.QLabel("<br>".join(lines))
            warn.setWordWrap(True)
            warn.setTextFormat(QtCore.Qt.RichText)
            warn.setStyleSheet(
                "color:#7c2d12; background:#fff7ed; border:1px solid #fdba74;"
                "border-radius:6px; padding:6px 9px;")
            v.addWidget(warn)
        if normal:
            note = QtWidgets.QLabel(
                "仕様が同じで中身も同じ組（正常）: "
                + "、".join(" ＝ ".join(g) for g in normal))
            note.setWordWrap(True)
            note.setStyleSheet("color:#475569;")
            v.addWidget(note)

        self.table = QtWidgets.QTableWidget(len(rows), len(self.HEADERS))
        self.table.setHorizontalHeaderLabels(self.HEADERS)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        for r, (name, info, p) in enumerate(rows):
            reasons = list(info["reasons"])
            if info.get("individual"):
                reasons.insert(0, "★個体データ入り: " + " ／ ".join(info["individual"]))
            cells = (name, info["kind"], info["label"], info["eob"],
                     str(info["lines"]), info.get("cnc_id", ""),
                     " / ".join(reasons))
            for c, text in enumerate(cells):
                item = QtWidgets.QTableWidgetItem(text)
                if info["verdict"] == "machine":
                    item.setBackground(QtGui.QColor("#dcfce7"))   # 実機＝緑
                elif info["verdict"] == "converted":
                    item.setBackground(QtGui.QColor("#fef9c3"))   # 実機だがPC経由＝黄
                elif info["verdict"] == "pc":
                    item.setBackground(QtGui.QColor("#fee2e2"))   # PC製＝赤
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()
        v.addWidget(self.table, 1)

        buttons = QtWidgets.QHBoxLayout()
        b_fix = QtWidgets.QPushButton("マスタをBASICに合わせる...")
        b_fix.setToolTip(
            "実機が出したBASICのアンプ最大電流(N2165)から軸ごとの容量を読み取り、\n"
            "号機マスタの容量を実機に合わせます。PCで作ったファイルは根拠にしません。")
        b_fix.clicked.connect(self.fix_master)
        b_csv = QtWidgets.QPushButton("CSV出力")
        b_csv.clicked.connect(self.save_csv)
        b_close = QtWidgets.QPushButton("閉じる")
        b_close.clicked.connect(self.accept)
        buttons.addWidget(b_fix)
        buttons.addWidget(b_csv)
        buttons.addStretch(1)
        buttons.addWidget(b_close)
        v.addLayout(buttons)

        screen = self.screen() or QtWidgets.QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else QtCore.QRect(0, 0, 1280, 800)
        self.resize(min(1100, avail.width() - 80), min(640, avail.height() - 80))

    def fix_master(self):
        """実機のBASICに合わせて号機マスタの容量を直す（確認してから書く）。"""
        parent = self.parent()
        ctls = list(getattr(parent, "_controllers", []) or [])
        path = getattr(parent, "_controller_master_path", "")
        if not ctls or not path:
            QtWidgets.QMessageBox.information(
                self, "マスタをBASICに合わせる",
                "制御装置マスタが読み込まれていません（設定の「制御装置マスタ」を確認してください）")
            return
        folder = str(Path(self.rows[0][2]).parent) if self.rows else ""
        fixes = controllers.master_fix_rows(
            folder, ctls, (parent.settings.get("amp_current_map")
                           if hasattr(parent, "settings") else None))
        if not fixes:
            QtWidgets.QMessageBox.information(
                self, "マスタをBASICに合わせる",
                "実機のBASICと号機マスタの容量は一致しています。直すところはありません。")
            return
        lines = [f"F{u}　{ax}軸　{cur or '(空)'} → {cap}　（{name}）"
                 for u, ax, cur, cap, name in fixes]
        ok = QtWidgets.QMessageBox.question(
            self, "マスタをBASICに合わせる",
            f"実機のBASICから読んだ容量に合わせて、号機マスタを{len(lines)}箇所"
            "直します:\n\n" + "\n".join(lines[:20])
            + ("\n…" if len(lines) > 20 else "")
            + f"\n\n書き込み先: {path}\n実行しますか？",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            QtWidgets.QMessageBox.No)
        if ok != QtWidgets.QMessageBox.Yes:
            return
        try:
            n = controllers.apply_master_fixes(path, ctls, fixes)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "マスタをBASICに合わせる",
                                          f"書き込みに失敗しました:\n{e}")
            return
        QtWidgets.QMessageBox.information(
            self, "マスタをBASICに合わせる",
            f"{n}台ぶんを直しました。制御装置の一覧は「更新」で読み直せます。")

    @staticmethod
    def _coverage_html(cov):
        """号機マスタと突き合わせた「足りないBASIC」の文面。"""
        parts = ["<b>実機から取ってくる必要があるBASIC</b>"]
        if cov["pc_only"]:
            items = "、".join(f"<b>F{u}</b>（今あるのは {'・'.join(names)}）"
                              for u, names in cov["pc_only"])
            parts.append(f"・PC製しか無い {len(cov['pc_only'])}台: {items}")
        if cov["missing"]:
            parts.append("・BASICが1本も無い "
                         f"{len(cov['missing'])}台: "
                         + "、".join(f"<b>F{u}</b>" for u in cov["missing"]))
        parts.append(f"（実機のBASICが揃っているのは {len(cov['ok'])}台）")
        return "<br>".join(parts)

    def save_csv(self):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "判定結果を保存", "BASIC出どころ判定.csv", "CSV (*.csv)")
        if not path:
            return
        import csv
        with open(path, "w", encoding="cp932", errors="replace", newline="") as f:
            w = csv.writer(f)
            w.writerow(self.HEADERS)
            for name, info, p in self.rows:
                w.writerow([name, info["kind"], info["label"], info["eob"],
                            info["lines"], info.get("cnc_id", ""),
                            " / ".join(info["reasons"])])
            ctls = list(getattr(self.parent(), "_controllers", []) or []) \
                if self.parent() is not None else []
            judged = controllers.classify_duplicate_groups(
                param_origin.cross_unit_duplicates(self.rows), ctls)
            if judged:
                w.writerow([])
                w.writerow(["中身が同じ組", "判定", "説明"])
                for g, kind, why in judged:
                    w.writerow([" = ".join(g),
                                {"same_spec": "正常", "diff_spec": "要確認",
                                 "unknown": "判定できない"}[kind], why])
            if self.cov:
                w.writerow([])
                w.writerow(["実機から取ってくる必要があるBASIC"])
                for u, names in self.cov["pc_only"]:
                    w.writerow([f"F{u}", "PC製しか無い", " / ".join(names)])
                for u in self.cov["missing"]:
                    w.writerow([f"F{u}", "BASICが1本も無い", ""])
                w.writerow(["実機のBASICが揃っている台数", len(self.cov["ok"])])
        QtWidgets.QMessageBox.information(self, "保存", f"保存しました:\n{path}")


class ParamDialog(QtWidgets.QDialog):
    """製品ごとのパラメータ変更（差分）の確認表・差分ファイルを作る。

    紙の「パラメータ表」をCSV化（型式,番号,軸,変更値,メモ）しておけば、型式を
    選ぶと該当製品の変更だけを確認表と差分ファイルにして、カード/LAN共有へ出力する。
    機械への入力（PWE=1）は安全のため人が機械側で行う。
    """

    WARN = ("⚠ 機械側で PWE=1（パラメータ書込許可）にして、該当する番号だけ入力してください。"
            "一部は電源の入れ直しが必要です。差分ファイルの書式は機種で異なるため、"
            "実機のバックアップ1個で必ず確認してから入れてください（確認前には入れないでください）。")

    def __init__(self, parent, settings, *, model="", machine=""):
        super().__init__(parent)
        self.settings = settings
        self.machine = machine
        self.setWindowTitle("パラメータ変更（差分）の出力")
        fit_to_screen(self, 740, 600)
        # 制御装置マスタ（号機・容量など）。あれば号機一覧＋必要容量で絞り込みに使う
        mpath = settings.get("controller_master_csv", "")
        if mpath and not Path(mpath).is_absolute():
            mpath = str(app_dir() / mpath)
        self._controllers = controllers.load_controllers(mpath)
        # 縦に長い画面なので全体をスクロール可能に（下のボタンは固定で常時表示）
        outer = QtWidgets.QVBoxLayout(self)
        scroll = QtWidgets.QScrollArea(); scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        # 明示的に小さい最小を与えないと、中身の最小がそのまま
        # ダイアログの最小になり、文字を大きくすると画面に収まらなくなる
        scroll.setMinimumSize(320, 200)
        inner = QtWidgets.QWidget(); scroll.setWidget(inner)
        outer.addWidget(scroll, 1)
        v = QtWidgets.QVBoxLayout(inner)
        intro = QtWidgets.QLabel(
            "詳細設定／手動作成の画面です。<b>普段は『かんたん作成』で足ります</b>。"
            "ここはフォルダ設定・手動の軸指定・変更表CSV運用など細かい操作をするときに使います。")
        intro.setTextFormat(QtCore.Qt.RichText)
        intro.setWordWrap(True)
        intro.setStyleSheet("background:#eff6ff; color:#1d4ed8; padding:6px; border-radius:4px;")
        v.addWidget(intro)

        # 画面を3つに分ける: ①場所(共有サーバ・一度だけ) ②今回の作業 ③任意/CSV運用。
        # 各 self.e_* の参照名はそのまま（reload/find_product/make_prm から使うため）。
        form_place = QtWidgets.QFormLayout()
        form_job = QtWidgets.QFormLayout()
        form_csv = QtWidgets.QFormLayout()

        # --- ① 共有サーバの場所（最初に一度だけ設定すればOK） ---
        self.e_basic_dir = QtWidgets.QLineEdit(str(settings.get("param_basic_dir", "")))
        self.e_basic_dir.setPlaceholderText(r"BASIC(.prm)を置く共有フォルダ 例 \\server\param\BASIC")
        self.e_basic_dir.setToolTip("制御装置の基本パラメータ(BASIC)を置くフォルダです。"
                                    "一度入れれば、下の「使うBASIC」を選ぶときの出発点になります。")
        basic_row = self._with_browse(self.e_basic_dir, self._browse_basic_dir)
        b_origin = QtWidgets.QPushButton("出どころ判定...")
        b_origin.setToolTip(
            "フォルダ内のBASICを1つずつ中身で調べ、実機（制御装置）が出したものか\n"
            "PCで作られたものかを判定します。拡張子は当てにならないので中身で見ます。\n"
            "製品ファイルは実機のものを元に作るのが確実です（PC側のものには、実機に無い番号が\n"
            "入っていることがあり、制御装置が読み込めません）")
        b_origin.clicked.connect(self._show_basic_origin)
        basic_row.layout().addWidget(b_origin)
        form_place.addRow("BASICの場所(フォルダ)", basic_row)

        self.e_product_dir = QtWidgets.QLineEdit(str(settings.get("param_product_dir", "")))
        self.e_product_dir.setPlaceholderText(r"受注伝票番号ごとの製品データを置く共有フォルダ 例 \\server\param\製品")
        self.e_product_dir.setToolTip("受注伝票番号ごとの製品データを置くフォルダです。"
                                      "「受注伝票番号で探す」はここから探します。")
        form_place.addRow("製品データの場所(フォルダ)",
                          self._with_browse(self.e_product_dir, self._browse_product_dir))

        # --- ② 今回の作業（受注ごとに入れる） ---
        self.e_seiban = QtWidgets.QLineEdit()
        self.e_seiban.setPlaceholderText("受注伝票番号（ファイル名 <頭文字><受注伝票番号>.prm に使います）")
        form_job.addRow("受注伝票番号", self.e_seiban)

        self.e_master_prm = QtWidgets.QLineEdit(str(settings.get("param_master_prm", "")))
        self.e_master_prm.setPlaceholderText("今回使う制御装置のBASIC .prm（例 F30BASIC.PRM）")
        self.e_master_prm.setToolTip("容量と空き軸で決まった、制御装置の BASIC ファイルです。これを元に作ります。")
        # 必要容量で制御装置を絞り込む（製品の容量に合う軸を持つ号機だけ表示）
        self.cmb_cap = QtWidgets.QComboBox()
        self.cmb_cap.setToolTip("製品に必要な容量です。選ぶと、その容量の軸を持つ制御装置だけが一覧に出ます")
        self.cmb_cap.addItem("（指定なし）", "")
        for c in controllers.all_capacities(self._controllers):
            self.cmb_cap.addItem(c, c)
        self.cmb_cap.currentIndexChanged.connect(self._scan_basic_controllers)
        if self._controllers:
            form_job.addRow("必要容量", self.cmb_cap)
        # 制御装置（号機）を一覧から選ぶ
        brow = QtWidgets.QHBoxLayout()
        brow.setContentsMargins(0, 0, 0, 0)
        self.cmb_basic = QtWidgets.QComboBox()
        self.cmb_basic.setToolTip("制御装置マスタ（号機・容量）または BASICの場所のファイルから一覧を出します。"
                                  "選ぶと『使うBASIC』に自動で入り、必要容量に合う軸を提案します。")
        self.cmb_basic.currentIndexChanged.connect(self._on_basic_selected)
        brow.addWidget(self.cmb_basic, 1)
        b_rescan = QtWidgets.QPushButton("更新")
        b_rescan.setToolTip("制御装置マスタとBASICの場所を読み直して、一覧を更新します")
        b_rescan.clicked.connect(self._scan_basic_controllers)
        brow.addWidget(b_rescan)
        form_job.addRow("制御装置（一覧）", brow)
        form_job.addRow("使うBASIC",
                        self._with_browse(self.e_master_prm, self._browse_master_prm))
        # 選ばれたBASICが実機のものかを、その場に出す（黙って選ばない）
        self.lbl_basic_origin = QtWidgets.QLabel()
        self.lbl_basic_origin.setTextFormat(QtCore.Qt.RichText)
        self.lbl_basic_origin.setWordWrap(True)
        self.lbl_basic_origin.setVisible(False)
        form_job.addRow("", self.lbl_basic_origin)

        prod_w = QtWidgets.QWidget()
        prod_h = QtWidgets.QHBoxLayout(prod_w)
        prod_h.setContentsMargins(0, 0, 0, 0)
        self.e_product = QtWidgets.QLineEdit()
        self.e_product.setPlaceholderText("受注伝票番号に対応する製品データ（空＝変更表CSVを使います）")
        prod_h.addWidget(self.e_product, 1)
        b_find = QtWidgets.QPushButton("受注伝票番号で探す")
        b_find.setToolTip("製品データの場所から、名前に受注伝票番号を含むファイルを探します。")
        b_find.clicked.connect(self.find_product)
        prod_h.addWidget(b_find)
        b_pp = QtWidgets.QPushButton("参照...")
        b_pp.clicked.connect(self._browse_product)
        prod_h.addWidget(b_pp)
        form_job.addRow("製品データ", prod_w)

        axis_row = QtWidgets.QHBoxLayout()
        axis_row.setContentsMargins(0, 0, 0, 0)
        self.cmb_axis = QtWidgets.QComboBox()
        for n in range(1, 7):
            self.cmb_axis.addItem(f"{nc_param.axis_name(n)}（第{n}軸）", n)
        self.cmb_axis.setCurrentIndex(3)  # 既定 第4軸＝A
        self.cmb_axis.setToolTip("容量(20A/40A…)で決まる、その制御装置で使う軸（X/Y/Z/A/B/C）です")
        axis_row.addWidget(self.cmb_axis, 1)
        axis_row.addWidget(QtWidgets.QLabel("頭文字"))
        self.cmb_prefix = QtWidgets.QComboBox()
        self.cmb_prefix.addItem("T（傾斜）", "T")
        self.cmb_prefix.addItem("R（回転）", "R")
        axis_row.addWidget(self.cmb_prefix)
        form_job.addRow("対象軸", axis_row)
        self.cmb_soft = make_soft_limit_combo(settings)
        form_job.addRow("ソフトリミット", self.cmb_soft)

        self.e_out = QtWidgets.QLineEdit(str(settings.get("param_out_folder", "")
                                             or settings.get("nc_send_folder", "")))
        self.e_out.setPlaceholderText(r"出力先（カード E:\ や LAN共有 \\192.168.0.10\nc）")
        form_job.addRow("出力先", self._with_browse(self.e_out, self._browse_out))

        # --- ③ 任意・変更表CSV運用（製品データが無いときに使う） ---
        self.e_model = QtWidgets.QLineEdit(model)
        self.e_model.setPlaceholderText("型式（変更表CSVの『型式』と照合）")
        self.e_model.editingFinished.connect(self.reload)
        form_csv.addRow("型式", self.e_model)

        self.cmb_ctrl = QtWidgets.QComboBox()
        self.cmb_ctrl.setToolTip("MELDAS/FANUC など制御ごとに番号が違うため、ここで切り替えます")
        self.cmb_ctrl.currentIndexChanged.connect(self._on_ctrl_changed)
        form_csv.addRow("制御", self.cmb_ctrl)

        self.e_csv = QtWidgets.QLineEdit(str(settings.get("param_change_csv", "")))
        self.e_csv.setPlaceholderText("製品データの代わりに使う変更表CSV（型式,制御,番号,変更値）")
        form_csv.addRow("変更表CSV", self._with_browse(self.e_csv, self._browse_csv))

        self.e_master = QtWidgets.QLineEdit(str(settings.get("param_master_backup", "")))
        self.e_master.setPlaceholderText("任意: 確認表に『旧値』を出すための実機バックアップ。空でもかまいません")
        self.e_master.setToolTip("確認表に『旧値→新値』を出したいときだけ指定します（任意）。"
                                 ".prm の作成には要りません。")
        form_csv.addRow("旧値バックアップ(任意)",
                        self._with_browse(self.e_master, self._browse_master))

        for title, inner in (
            ("① 共有サーバーの場所（最初に一度だけ設定すればOK）", form_place),
            ("② 今回の作業（受注ごとに入れる）", form_job),
            ("③ 任意・変更表CSV運用（製品データが無いときに使う）", form_csv),
        ):
            box = QtWidgets.QGroupBox(title)
            box.setLayout(inner)
            v.addWidget(box)

        hint = QtWidgets.QLabel(
            "流れ:  受注伝票番号を入れて「受注伝票番号で探す」→ 使うBASIC を選ぶ → 対象軸と頭文字"
            "（傾斜T／回転R）を選ぶ → 出力先を確認 →「FANUC .prm 作成」。\n"
            "・製品データ（完成済み.prm）があれば、それと BASIC の差分を自動で反映します。"
            "無いときだけ ③ の変更表CSV（列: 型式, 制御, 番号, 軸, 変更値, メモ）を使います。\n"
            "・2軸テーブル: 完成済み.prm が傾斜軸と回転軸の両方を変えていれば自動で検知し、"
            "両軸を1つのBASICへ入れて1ファイル（TR<受注伝票番号>.prm）にします。"
            "登録済みエントリから作る場合は「パラメータDB…」→「2軸で作成」を使います。\n"
            "・実機への入力は人が行います（PWE=1 にします。番号によっては電源の入れ直しが必要です）。")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#374151;")
        v.addWidget(hint)

        warn = QtWidgets.QLabel(self.WARN)
        warn.setWordWrap(True)
        warn.setStyleSheet("color:#b45309; background:#fffbeb; padding:6px;"
                           "border:1px solid #f59e0b;")
        v.addWidget(warn)

        self.table = QtWidgets.QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["番号", "軸", "旧値", "新値", "メモ"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        v.addWidget(self.table, 1)

        self.lbl = QtWidgets.QLabel("")
        v.addWidget(self.lbl)

        row = QtWidgets.QHBoxLayout()
        b_reload = QtWidgets.QPushButton("読み込み/更新")
        b_reload.clicked.connect(self.reload)
        b_check = QtWidgets.QPushButton("確認表を保存")
        b_check.clicked.connect(self.save_checklist)
        b_file = QtWidgets.QPushButton("差分ファイルを保存")
        b_file.clicked.connect(self.save_param_file)
        b_both = QtWidgets.QPushButton("出力先へ両方出す")
        b_both.clicked.connect(self.export_both)
        b_prm = QtWidgets.QPushButton("FANUC .prm 作成→出力先")
        b_prm.setObjectName("primary")
        b_prm.setToolTip("マスタ.prm を元に受注伝票番号と一部の値を差し替えて "
                         "<軸><受注伝票番号>.prm を出力先へ作ります（FANUC）。")
        b_prm.clicked.connect(self.make_prm)
        b_focas = QtWidgets.QPushButton("機械へ直接書く…")
        b_focas.setToolTip(
            "FOCAS（PCから機械を直接読み書きするFANUCの仕組み）で、製品値のうち機械の今の値と違う項目だけを書きます。\n"
            "書く前に必ず控え（バックアップ）を取り、確認ボタンを押すと1件ずつ書いて読み戻します。")
        b_focas.clicked.connect(self.write_to_machine)
        b_db = QtWidgets.QPushButton("パラメータDB…")
        b_db.setToolTip("登録済みの変更を検索・絞り込みして、リピート品をすぐ作ります"
                        "（制御装置・軸は変更できます）。セミ/フルも表示します。")
        b_db.clicked.connect(self.open_db)
        b_view = QtWidgets.QPushButton("パラメータを見る/比較…")
        b_view.setToolTip("BASIC・製品・作成した.prm の中身を、番号ごとに一覧で見ます。2つ選んで違いを比べることもできます。")
        b_view.clicked.connect(self._open_viewer)
        b_close = QtWidgets.QPushButton("閉じる")
        b_close.clicked.connect(self.accept)
        # 左＝表示/ツール、右＝出力/作成(主) と分けて見やすく（機能はそのまま）
        for b in (b_reload, b_view, b_db):
            row.addWidget(b)
        row.addStretch(1)
        for b in (b_check, b_file, b_both, b_focas, b_prm, b_close):
            row.addWidget(b)
        # ボタンはスクロール外＝常に見える位置に固定。ただしボタンが8個あるので、
        # 文字を大きくすると横に並びきらずダイアログごと画面をはみ出す。
        # 主画面のツールバーと同じく、横スクロールに入れて幅を要求させない。
        outer.addWidget(hscroll_buttons(row))
        # 長い説明・エラー文のラベルを折り返す。折り返さないと文字を大きくしたとき
        # ダイアログごと横に広がって画面をはみ出す
        wrap_long_labels(self)

        self._all = {}
        self._changes = []
        self.e_basic_dir.editingFinished.connect(self._scan_basic_controllers)
        self._scan_basic_controllers()   # 起動時にBASICの場所から制御装置一覧を作る
        self.reload()

    def showEvent(self, event):
        # あとから setText された長いラベル（エラー文など）にも折り返しを効かせる
        super().showEvent(event)
        wrap_long_labels(self)

    def _scan_basic_controllers(self):
        """制御装置プルダウンを作り直す。マスタがあれば号機一覧（必要容量で絞り込み）、
        無ければ BASICの場所フォルダのファイル名から。"""
        from pathlib import Path
        cur = self.e_master_prm.text().strip()
        cap = self.cmb_cap.currentData() if hasattr(self, "cmb_cap") else ""
        self.cmb_basic.blockSignals(True)
        self.cmb_basic.clear()
        if self._controllers:
            ctls = controllers.filter_by_capacity(self._controllers, cap or "")
            if ctls:
                self.cmb_basic.addItem("（制御装置を選択）", "")
                for c in ctls:
                    self.cmb_basic.addItem(c.label(), c.unit)
            else:
                self.cmb_basic.addItem("（条件に合う制御装置がありません）", "")
        else:
            folder = self.e_basic_dir.text().strip()
            items = []
            if folder and Path(folder).is_dir():
                for p in sorted(Path(folder).iterdir()):
                    if p.is_file() and p.suffix.lower() in seiban_flow.PARAM_EXTS:
                        items.append((nc_param.controller_from_basic(p.name) or p.stem,
                                      str(p)))
            self.cmb_basic.addItem("（制御装置を選択）" if items
                                   else "（BASICの場所にBASICがありません）", "")
            for name, path in items:
                self.cmb_basic.addItem(f"{name}（{Path(path).name}）", path)
            idx = self.cmb_basic.findData(cur) if cur else -1
            if idx >= 0:
                self.cmb_basic.setCurrentIndex(idx)
        self.cmb_basic.blockSignals(False)

    def _on_basic_selected(self, *_):
        """制御装置プルダウンの選択 → 使うBASICへ反映。マスタ運用なら号機からBASICを
        探し、必要容量に合う軸も提案する。"""
        data = self.cmb_basic.currentData()
        if not data:
            return
        if self._controllers:
            ctl = next((c for c in self._controllers if c.unit == data), None)
            path, info = controllers.basic_choice_for_unit(
                self.e_basic_dir.text().strip(), data)
            if path:
                self.e_master_prm.setText(path)
                self._show_basic_origin_hint(path, info)
            else:
                QtWidgets.QMessageBox.information(
                    self, "BASIC",
                    f"号機 {data} のBASICが『BASICの場所』に見つかりません。\n"
                    "『使うBASIC』を手動で指定してください。")
            cap = self.cmb_cap.currentData() or ""
            if ctl and cap:
                axes = ctl.axes_with_capacity(cap)
                if axes:
                    i = self.cmb_axis.findData(nc_param.axis_number(axes[0]))
                    if i >= 0:
                        self.cmb_axis.setCurrentIndex(i)
        else:
            self.e_master_prm.setText(data)
            self._show_basic_origin_hint(data)

    def _browse_master_prm(self):
        start = self.e_master_prm.text() or self.e_basic_dir.text()
        p, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "BASIC .prm（FANUC）", start, "パラメータ (*.prm *.PRM *.DAT *.dat *.txt);;すべて (*.*)")
        if p:
            self.e_master_prm.setText(p)
            self._show_basic_origin_hint(p)

    def _show_basic_origin_hint(self, path, info=None):
        """選ばれたBASICが実機のものかを、その場に出す（黙って選ばない）。

        号機を選べばBASICは自動で決まるが、どれが選ばれてそれが実機のものかは
        画面に出ないと分からない。以前は拡張子で決めていて、F23 のように
        実機の .DAT とPC製の .prm が並んでいると .prm を掴んでいた。
        """
        if info is None:
            try:
                with Path(path).open("rb") as f:
                    info = param_origin.classify(f.read(65536))
            except Exception:
                info = None
        if not info:
            self.lbl_basic_origin.setText("")
            self.lbl_basic_origin.setVisible(False)
            return
        color = {"machine": "#15803d", "converted": "#a16207",
                 "pc": "#b91c1c"}.get(info["verdict"], "#6b7280")
        extra = ("　※実機のバックアップがあるならそちらを使ってください"
                 if info["verdict"] == "pc" else "")
        self.lbl_basic_origin.setText(
            f"<span style='color:{color}'>{Path(path).name} … "
            f"{info['label']}（{info['eob']}）{extra}</span>")
        self.lbl_basic_origin.setVisible(True)

    def _show_basic_origin(self):
        """BASICフォルダの各ファイルが実機のものかPC製かを一覧で出す。"""
        folder = self.e_basic_dir.text().strip()
        if not folder or not Path(folder).is_dir():
            QtWidgets.QMessageBox.warning(
                self, "出どころ判定", "BASICの場所（フォルダ）を指定してください")
            return
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            rows = param_origin.scan_folder(folder)
            # 機械の個体データ（原点・グリッドシフト）が入っているものに印を付ける
            for _name, info, path in rows:
                try:
                    info["individual"] = fanuc_param.individual_data(
                        Path(path).read_bytes().decode("cp932", errors="replace"))
                except Exception:
                    info["individual"] = []
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        if not rows:
            QtWidgets.QMessageBox.information(
                self, "出どころ判定", "フォルダにファイルがありません")
            return
        cov = (controllers.basic_coverage(folder, [c.unit for c in self._controllers])
               if self._controllers else None)
        BasicOriginDialog(self, rows, folder, cov).exec()

    def _browse_basic_dir(self):
        p = QtWidgets.QFileDialog.getExistingDirectory(
            self, "BASICの場所（フォルダ）", self.e_basic_dir.text())
        if p:
            self.e_basic_dir.setText(p)
            self._scan_basic_controllers()   # フォルダを選んだら一覧を作り直す

    def _browse_product_dir(self):
        p = QtWidgets.QFileDialog.getExistingDirectory(
            self, "製品データの場所（フォルダ）", self.e_product_dir.text())
        if p:
            self.e_product_dir.setText(p)

    def _browse_product(self):
        start = self.e_product.text() or self.e_product_dir.text()
        p, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "製品データ", start, "パラメータ/CSV (*.prm *.PRM *.csv *.txt);;すべて (*.*)")
        if p:
            self.e_product.setText(p)

    def find_product(self):
        """製品データの場所から、Seiban を名前に含むファイルを探して設定する。"""
        from pathlib import Path
        folder = self.e_product_dir.text().strip()
        seiban = self.e_seiban.text().strip()
        if not folder or not Path(folder).is_dir():
            QtWidgets.QMessageBox.warning(self, "製品データ", "製品データの場所（フォルダ）を指定してください")
            return
        if not seiban:
            QtWidgets.QMessageBox.warning(self, "製品データ", "受注伝票番号を入力してください")
            return
        hits = [p for p in Path(folder).iterdir()
                if p.is_file() and seiban in p.name]
        if not hits:
            QtWidgets.QMessageBox.warning(
                self, "製品データ", f"『{seiban}』を名前に含むファイルが見つかりません:\n{folder}")
            return
        self.e_product.setText(str(hits[0]))
        if len(hits) > 1:
            QtWidgets.QMessageBox.information(
                self, "製品データ",
                f"{len(hits)}件見つかりました。先頭を使います:\n{hits[0].name}")

    def _with_browse(self, edit, slot):
        w = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(edit, 1)
        b = QtWidgets.QPushButton("参照...")
        b.clicked.connect(slot)
        h.addWidget(b)
        return w

    def _browse_csv(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "変更表CSV", self.e_csv.text(), "CSV (*.csv);;すべて (*.*)")
        if p:
            self.e_csv.setText(p)
            self.reload()

    def _browse_master(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "マスタ/バックアップ", self.e_master.text(), "すべて (*.*)")
        if p:
            self.e_master.setText(p)
            self.reload()

    def _browse_out(self):
        p = QtWidgets.QFileDialog.getExistingDirectory(self, "出力先フォルダ/カード",
                                                       self.e_out.text())
        if p:
            self.e_out.setText(p)

    def _master_table(self):
        path = self.e_master.text().strip()
        if not path:
            return {}
        try:
            with open(path, "r", encoding="cp932", errors="replace") as f:
                return nc_param.parse_param_backup(f.read())
        except Exception:
            return {}

    def _selected_controller(self):
        """制御コンボの選択値（『（すべて）』のときは空文字＝全制御）。"""
        data = self.cmb_ctrl.currentData()
        return data or ""

    def _on_ctrl_changed(self, *_):
        self._apply_filter()

    def reload(self):
        """CSVを読み直し、制御コンボを作り直してから表に反映する。"""
        self._all = {}
        csv_path = self.e_csv.text().strip()
        if csv_path:
            try:
                self._all = nc_param.load_changes(csv_path)
            except Exception as e:
                self.table.setRowCount(0)
                self.lbl.setText(f"変更表CSVを読めません: {e}")
                self._changes = []
                return
        # 型式に対応する制御の一覧でコンボを作り直す（信号は止めて再帰を防ぐ）
        model = self.e_model.text().strip()
        ctrls = nc_param.controllers_for_model(self._all, model) if model else []
        prev = self._selected_controller()
        self.cmb_ctrl.blockSignals(True)
        self.cmb_ctrl.clear()
        self.cmb_ctrl.addItem("（すべて）", "")
        for c in ctrls:
            self.cmb_ctrl.addItem(c, c)
        idx = self.cmb_ctrl.findData(prev)
        self.cmb_ctrl.setCurrentIndex(idx if idx >= 0 else 0)
        self.cmb_ctrl.blockSignals(False)
        self._apply_filter()

    def _apply_filter(self):
        """選択中の型式・制御で変更を絞り、表に表示する。"""
        self._changes = []
        model = self.e_model.text().strip()
        if not model or not self.e_csv.text().strip():
            self.table.setRowCount(0)
            self.lbl.setText("型式と変更表CSVを指定してください。")
            return
        controller = self._selected_controller()
        self._changes = nc_param.changes_for_model(self._all, model, controller or None)
        rows = nc_param.checklist_rows(self._changes, self._master_table())
        self.table.setRowCount(len(rows))
        for i, (num, axis, old, new, note) in enumerate(rows):
            for j, val in enumerate((num, axis, old, new, note)):
                it = QtWidgets.QTableWidgetItem(str(val))
                if j == 3:
                    it.setForeground(QtGui.QBrush(QtGui.QColor("#dc2626")))
                self.table.setItem(i, j, it)
        self.table.resizeColumnsToContents()
        cname = controller or "全制御"
        if self._changes:
            self.lbl.setText(f"型式『{model}』／{cname}の変更点数: {len(self._changes)} 件")
        else:
            self.lbl.setText(f"型式『{model}』／{cname}に一致する変更がCSVにありません。")

    def _basename(self):
        from .ncsend import _safe_component
        ctrl = self._selected_controller()
        name = (self.e_model.text().strip() or self.machine or "param")
        if ctrl:
            name = f"{name}_{ctrl}"
        name = _safe_component(name)
        return name or "param"

    def _checklist_text(self):
        return nc_param.format_checklist(
            self.e_model.text().strip(), self._changes, self._master_table(),
            date=QtCore.QDate.currentDate().toString("yyyy/MM/dd"),
            controller=self._selected_controller())

    def save_checklist(self):
        if not self._ensure_changes():
            return
        p, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "確認表を保存", f"{self._basename()}_パラメータ確認表.txt",
            "テキスト (*.txt)")
        if not p:
            return
        nc_param.save_checklist(p, self._checklist_text())
        QtWidgets.QMessageBox.information(self, "保存", f"確認表を保存しました:\n{p}")

    def save_param_file(self):
        if not self._ensure_changes():
            return
        p, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "差分（参考）を保存", f"{self._basename()}_差分参考.txt",
            "テキスト (*.txt);;すべて (*.*)")
        if not p:
            return
        nc_param.save_param_file(p, self._changes, controller=self._selected_controller())
        QtWidgets.QMessageBox.information(
            self, "保存",
            f"差分（参考・要検証）を保存しました:\n{p}\n\n"
            "※これは汎用形の参考ファイルです。FANUCはマスタ.prmから"
            "「FANUC .prm 作成」で実ファイルを作ってください。")

    def export_both(self):
        """出力先（カード/LAN共有）へ 確認表＋差分ファイル を書き出す。"""
        if not self._ensure_changes():
            return
        out = self.e_out.text().strip()
        if not out:
            QtWidgets.QMessageBox.warning(self, "出力", "出力先フォルダ/カードを指定してください")
            return
        from pathlib import Path
        d = Path(out)
        if not d.is_dir():
            QtWidgets.QMessageBox.warning(
                self, "出力", f"出力先が見つかりません（カードか共有フォルダが見えていないかもしれません）:\n{d}")
            return
        base = self._basename()
        try:
            chk = d / f"{base}_パラメータ確認表.txt"
            prm = d / f"{base}_差分参考.txt"
            nc_param.save_checklist(chk, self._checklist_text())
            nc_param.save_param_file(prm, self._changes,
                                     controller=self._selected_controller())
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "出力に失敗", str(e))
            return
        self._persist()
        QtWidgets.QMessageBox.information(
            self, "出力しました",
            f"出力先に置きました:\n・{chk.name}\n・{prm.name}\n\n"
            "機械側で PWE=1 にして、確認表を見ながら入力してください"
            "（差分ファイルは書式を確かめてから使ってください）。")

    def make_prm(self):
        """FANUC: マスタ.prm を元に Seiban と一部の値を差し替えて出力先へ作成する。

        マスタの構造はそのまま（書式バイト一致）。値はCSVの選択中の変更を反映し、
        ファイル名は <Axis><Seiban>.prm（マスタの Axis＝T等＋入力した Seiban）。
        """
        from pathlib import Path
        master_path = self.e_master_prm.text().strip()
        out = self.e_out.text().strip()
        seiban = self.e_seiban.text().strip()
        if not master_path:
            QtWidgets.QMessageBox.warning(self, "FANUC .prm", "BASIC(.prm) を指定してください")
            return
        d = Path(out)
        if not out or not d.is_dir():
            QtWidgets.QMessageBox.warning(
                self, "FANUC .prm", "出力先フォルダ/カードを指定してください（存在する場所）")
            return
        if not seiban:
            QtWidgets.QMessageBox.warning(self, "FANUC .prm", "受注伝票番号を入力してください")
            return
        try:
            raw = param_build.read_master(master_path)  # CRLFを保持して読む（バイト一致）
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "FANUC .prm", f"BASIC を読めません:\n{e}")
            return
        # 使うBASICそのものを先に点検する（作った後ではなく、選んだ時点で気づけるように）
        if not self._check_basic(master_path):
            return
        # 2軸テーブル自動判定: 完成製品.prm が複数軸を変更していれば、傾斜軸・回転軸の
        # 両方を1つのBASICへ入れて1ファイルにする（片軸ずつ別ファイルだと、もう片方が
        # 読込時にBASIC値へ戻ってしまうため、1ファイルに両軸を入れるのが正しい）。
        split = self._product_axis_split(raw)
        if split and len(split[0]) >= 2:
            self._make_prm_multi(raw, master_path, d, seiban, split)
            return
        try:
            values, source = self._product_values(raw)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "製品データ", f"製品データを読めません:\n{e}")
            return
        if not values:
            QtWidgets.QMessageBox.warning(
                self, "FANUC .prm",
                "適用する製品データがありません（製品データ または 型式・制御・変更表CSV を確認してください）。")
            return
        prefix = self.cmb_prefix.currentData() or "T"
        axis = int(self.cmb_axis.currentData() or 4)
        kind = nc_param.kind_from_prefix(prefix)
        # 作成の中身は param_build.prepare が1回だけ決める。
        # プレビューに出したものと、実際に書くものを必ず一致させるため
        plan = self._plan(raw, values=values, axis=axis, seiban=seiban,
                          master_path=master_path)
        fname = out_param_name(self.settings, prefix, seiban, self._param_ext(),
                               model=self.e_model.text().strip(),
                               axes=[(nc_param.axis_name(axis), kind)])
        if not ParamPreviewDialog(
                self, plan["rows"],
                subtitle=f"{self.e_model.text().strip() or '—'} → {fname}"
                         f"（{nc_param.axis_name(axis)} 軸）",
                out_dir=str(d), need=plan["need"]).exec():
            return
        try:
            newtext, missing, fmt = plan["newtext"], plan["missing"], plan["fmt"]
            self._dropped_numbers = []
            newtext = self._confirm_prm(newtext, fmt, fname)
            if newtext is None:
                return
            out_path = d / fname
            param_build.write_text(out_path, newtext, fmt, self._param_eob())
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "FANUC .prm", f"保存に失敗しました:\n{e}")
            return
        note = (f"BASIC {Path(master_path).name} の {nc_param.axis_name(axis)} 軸を製品値に変更"
                if fmt == "fanuc" else f"{Path(master_path).name} を元に差替え")
        mode, eff = self._detect_mode(raw, values, axis)
        self._persist()
        _log_ng = _log_param_creation(
            self.settings, model=self.e_model.text().strip(),
            kind=nc_param.kind_from_prefix(prefix), mode=mode,
            controller=nc_param.controller_from_basic(master_path),
            axis=nc_param.axis_name(axis), seiban=seiban,
            basic=Path(master_path).name, out=fname,
            applied=plan["applied"], total=plan["total"],
            soft=self._soft_limit(),
            zeroed="あり" if self._zero_params() else "なし")
        # 製品データ（完成済み.prm）から抽出した「変更点」だけをデータベースへ登録し、
        # 次回は同じ型式を製品データ無しでも作れるようにする（source=="diff" のときだけ）。
        reg_msg = ""
        if source == "diff":
            # 製品データ/BASIC がヘッダ＋CSV形式ならヘッダ情報(方向・ギア比・モーター等)も拾う
            hinfo = {}
            ppath = self.e_product.text().strip()
            try:
                if ppath:
                    hinfo = param_build.header_info(
                        Path(ppath).read_text(encoding="cp932", errors="replace"))
                if not hinfo:
                    hinfo = param_build.header_info(raw)
            except Exception:
                hinfo = {}
            reg_msg = self._register_to_db(
                values, mode=mode, seiban=seiban, axis=axis, prefix=prefix,
                basic=Path(master_path).name, header=hinfo)
        msg = (f"FANUC .prm を作成しました:\n・{fname}\n（{note}）"
               f"\n値の反映: {len(values) - len(missing)} / {len(values)} 件")
        if mode:
            msg += f"\nクローズドループ: {mode}クロ（1815={eff}）"
        if missing:
            msg += f"\n⚠ BASICに無い番号（未反映）: {', '.join(missing[:12])}"
            if len(missing) > 12:
                msg += f" 他{len(missing) - 12}件"
        msg += reg_msg
        msg += "\n\n機械への入力は人が行います（PWE と電源の入れ直しに注意）。"
        if _log_ng:
            msg += "\n⚠ " + _log_ng

        QtWidgets.QMessageBox.information(self, "作成しました", msg)

    def write_to_machine(self):
        """機械へ直接書く（FOCAS）。作成の中身は「FANUC .prm 作成」と同じ値の集め方で決め、
        土台だけを「いま取った機械の控え」に替えて、param_build.prepare を通す（plan_prepare）。
        機械には、土台（機械の控え）と作成結果の差だけを、確認して1件ずつ書く。
        """
        master_path = self.e_master_prm.text().strip()
        seiban = self.e_seiban.text().strip()
        if not master_path:
            QtWidgets.QMessageBox.warning(self, "機械へ直接書く", "BASIC(.prm) を指定してください")
            return
        try:
            raw = param_build.read_master(master_path)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "機械へ直接書く", f"BASIC を読めません:\n{e}")
            return
        if not self._check_basic(master_path):
            return
        split = self._product_axis_split(raw)
        if split and len(split[0]) >= 2:
            per_axis, common = split
            inputs = dict(axis_values=per_axis, common=common)
            what = "2軸テーブル（" + "＋".join(nc_param.axis_name(a) for a in sorted(per_axis)) + " 軸）"
        else:
            try:
                values, _source = self._product_values(raw)
            except Exception as e:
                QtWidgets.QMessageBox.warning(self, "製品データ", f"製品データを読めません:\n{e}")
                return
            if not values:
                QtWidgets.QMessageBox.warning(
                    self, "機械へ直接書く",
                    "適用する製品データがありません（製品データ または 型式・制御・変更表CSV を確認してください）。")
                return
            axis = int(self.cmb_axis.currentData() or 4)
            inputs = dict(values=values, axis=axis)
            what = f"{nc_param.axis_name(axis)} 軸"

        def plan_fn(foc_raw, zero_scope="product", keep_motor=False, axis=None):
            # 土台は機械の控え（BASIC ではない）。reference="" と 0にする範囲は plan_prepare が決める
            kw = dict(inputs)
            if axis is not None and "values" in kw:
                kw["axis"] = int(axis)
            if keep_motor:
                for name in ("values", "axis_values", "common"):
                    if kw.get(name):
                        kw[name] = drop_param_numbers(kw[name], [MOTOR_ID_PARAM])
            return self._plan(foc_raw, seiban=seiban, master_path="", focas_base=True,
                              zero_scope=zero_scope, **kw)

        axes_shown = sorted(per_axis) if (split and len(split[0]) >= 2) else [axis]
        FocasWriteDialog(
            self, self.settings, plan_fn, seiban=seiban, basic_text=raw, product_axes=axes_shown,
            auto=True,
            subtitle=f"{self.e_model.text().strip() or '—'}（{what}）／ BASIC {Path(master_path).name}"
                     " の製品値のうち、機械の今の値と違う項目だけを書きます。").exec()

    def _product_axis_split(self, raw):
        """製品データが完成 .prm(FANUC N形式) のとき、BASICとの差分を軸ごとに分けて返す。

        戻り値 (per_axis: {軸番号:{番号:値}}, common:{番号:値})。
        製品データが無い／CSV／ヘッダ＋CSV形式なら None（2軸自動判定の対象外）。
        """
        from pathlib import Path
        path = self.e_product.text().strip()
        if not path or not Path(path).is_file():
            return None
        try:
            text = Path(path).read_text(encoding="cp932", errors="replace")
        except Exception:
            return None
        if not (fanuc_param.looks_like_fanuc_prm(text)
                and fanuc_param.looks_like_fanuc_prm(raw)):
            return None
        return param_build.product_axis_values(raw, text)

    def _make_prm_multi(self, raw, master_path, out_dir, seiban, split):
        """2軸テーブル: 完成製品.prm の差分（複数軸）を 1つのBASICへ入れて1ファイル作る。

        傾斜軸・回転軸の両方を同じ制御装置(BASIC)へ書き込む。作成前プレビューで両軸を
        確認し、作成後は軸ごとに作成ログ＋データベース登録（履歴）を残す。
        """
        from pathlib import Path
        per_axis, common = split
        axes = sorted(per_axis)
        # 出力名は両軸を1ファイルにするので「TR」(傾斜+回転)を既定の頭文字にする
        prefix = "TR"
        # 種別は完成品の差分からは決められない（どちらの軸が傾斜かが書かれていない）ので
        # ファイル名には軸名だけを入れる。頭文字 TR が傾斜+回転を表す。
        fname = out_param_name(self.settings, prefix, seiban, self._param_ext(),
                               model=self.e_model.text().strip(),
                               axes=[(nc_param.axis_name(a), "") for a in axes])
        axis_label = "＋".join(nc_param.axis_name(a) for a in axes)
        plan = self._plan(raw, axis_values=per_axis, common=common, seiban=seiban,
                          master_path=master_path)
        rows = [(num, nc_param.axis_name(ax) if isinstance(ax, int) and ax
                 else (ax or "共通"), old, new, kind, chg)
                for (num, ax, old, new, kind, chg) in plan["rows"]]
        if not ParamPreviewDialog(
                self, rows,
                subtitle=f"2軸テーブル（{axis_label} 軸を1ファイルへ）  "
                         f"{self.e_model.text().strip() or '—'} → {fname}",
                out_dir=str(out_dir), need=plan["need"]).exec():
            return
        try:
            text_multi, missing, fmt = plan["newtext"], plan["missing"], plan["fmt"]
            self._dropped_numbers = []
            text_multi = self._confirm_prm(text_multi, fmt, fname)
            if text_multi is None:
                return
            out_path = Path(out_dir) / fname
            param_build.write_text(out_path, text_multi, fmt, self._param_eob())
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "FANUC .prm", f"保存に失敗しました:\n{e}")
            return
        self._persist()
        controller = nc_param.controller_from_basic(master_path)
        model = self.e_model.text().strip()
        total = sum(len(v) for v in per_axis.values()) + len(common)
        applied = total - len(missing)
        # 軸ごとにモード判定・ログ・DB登録（制御/軸が違えば別エントリ＝履歴になる）
        reg_lines = []
        for ax in axes:
            mode, _eff = self._detect_mode(raw, per_axis[ax], ax)
            n_miss = sum(1 for (_m, a) in missing if a == ax)
            _log_ng = _log_param_creation(
                self.settings, model=model, mode=mode,
                controller=controller, axis=nc_param.axis_name(ax),
                seiban=seiban, basic=Path(master_path).name, out=fname,
                applied=len(per_axis[ax]) - n_miss, total=len(per_axis[ax]),
                soft=self._soft_limit(),
                zeroed="あり" if self._zero_params() else "なし")
            csv_path = self.e_csv.text().strip()
            if model and csv_path:
                entry = nc_param.ParamEntry(
                    model=model, mode=mode, controller=controller,
                    axis=nc_param.axis_name(ax), seiban=seiban,
                    date=QtCore.QDate.currentDate().toString("yyyy/MM/dd"),
                    basic=Path(master_path).name,
                    items=[(n, v, "") for n, v in per_axis[ax].items() if v != ""])
                try:
                    _, action = nc_param.upsert_entry(csv_path, entry)
                    verb = {"added": "登録", "updated": "更新"}.get(action, "")
                    if verb:
                        reg_lines.append(f"・{nc_param.axis_name(ax)}軸を履歴に{verb}"
                                         f"（{mode}クロ）" if mode else
                                         f"・{nc_param.axis_name(ax)}軸を履歴に{verb}")
                except Exception:
                    pass
        msg = (f"2軸テーブルの FANUC .prm を作成しました:\n・{fname}\n"
               f"（{Path(master_path).name} の {axis_label} 軸を1ファイルに書き込み）\n"
               f"値の反映: {applied} / {total} 件")
        if missing:
            miss = ", ".join(f"{n}({nc_param.axis_name(a)})" if a else str(n)
                             for n, a in missing[:12])
            msg += f"\n⚠ BASICに無い番号（未反映）: {miss}"
        if reg_lines:
            msg += "\nデータベース履歴:\n" + "\n".join(reg_lines)
        msg += ("\n\n※ ファイル名の頭文字は『TR』(傾斜+回転)にしています。"
                "運用名が違う場合は、出力後に名前を変えてください。"
                "\n機械への入力は人が行います（PWE と電源の入れ直しに注意）。")
        self.reload()
        if _log_ng:
            msg += "\n⚠ " + _log_ng

        QtWidgets.QMessageBox.information(self, "作成しました", msg)

    def _detect_mode(self, raw, values, axis):
        """設定の番号/ビットでクローズドループ種別を判定（'フル'/'セミ'/''）と実効値。"""
        return param_build.detect_mode(
            raw, values, axis,
            number=self.settings.get("closed_loop_number", "1815"),
            bit=int(self.settings.get("closed_loop_bit", 1)),
            full_when=int(self.settings.get("closed_loop_full", 1)))

    def _register_to_db(self, values: dict, *, mode="", seiban="", axis="",
                        prefix="", basic="", header=None) -> str:
        """抽出した変更をデータベース（変更表CSV）へ1エントリとして登録し、結果文を返す。

        型式が空なら登録しない。制御は『使うBASIC』名から推定（無ければ制御プルダウン）。
        header があれば モーター/方向/ギア比 等のヘッダ情報も保存する。
        """
        model = self.e_model.text().strip()
        csv_path = self.e_csv.text().strip()
        if not model:
            return "\n（型式が空のため、データベースへは登録しませんでした）"
        if not csv_path:
            return "\n（変更表CSVが未指定のため、登録しませんでした）"
        controller = (nc_param.controller_from_basic(basic) if basic
                      else self._selected_controller())
        h = header or {}
        entry = nc_param.ParamEntry(
            model=model, kind=nc_param.kind_from_prefix(prefix), mode=mode,
            controller=controller, axis=nc_param.axis_name(axis) if axis else "",
            seiban=seiban, date=QtCore.QDate.currentDate().toString("yyyy/MM/dd"),
            basic=basic, motor=h.get("motor", ""), motor_no=h.get("motor_no", ""),
            direction=h.get("direction", ""), gear=h.get("gear", ""),
            items=[(num, val, "") for num, val in values.items() if val != ""])
        try:
            eid, action = nc_param.upsert_entry(csv_path, entry)
        except Exception as e:
            return f"\n⚠ データベースへの登録に失敗しました: {e}"
        self.reload()
        modestr = f"／{mode}クロ" if mode else ""
        verb = {"added": "新規登録", "updated": "更新", "unchanged": "変更なし"}.get(action, action)
        return (f"\nデータベースへ{verb}: 型式『{model}』{modestr}（ID {eid}）"
                f"\n（次回は製品データ無しでも型式から作れます）")

    def _product_values(self, basic_text: str) -> tuple:
        """製品データ {番号: 値} と、その取得元を返す。戻り値 (values, source)。

        source: "diff"     完成済み.prm と BASIC の差分＝その製品の「変更点」
                "headercsv" ヘッダ＋CSV形式の値一覧（変更点ではなく全値）
                "csv"       製品データがCSV（型式・制御で絞った変更）
                "changes"   製品データ無し → ③の変更表CSVの選択中の変更
        変更表CSVへ登録してよいのは "diff"（本当の変更点）だけ。
        """
        from pathlib import Path
        path = self.e_product.text().strip()
        if not path:
            vals = {c.number: c.value for c in self._changes if c.number and c.value != ""}
            return vals, "changes"
        text = Path(path).read_text(encoding="cp932", errors="replace")
        if fanuc_param.looks_like_fanuc_prm(text):
            # 完成済み製品ファイル → BASICとの差分が「その製品の変更値」
            vals = {num: newv for (num, _lab, _old, newv) in
                    fanuc_param.diff(basic_text, text) if newv is not None}
            return vals, "diff"
        # ヘッダ＋CSV形式（System Version=… / "番号",…）。これは全値なので登録はしない
        try:
            doc = prm_format.parse_prm(text)
            vals = {num: v for (num, v, _jp, _en) in prm_format.iter_params(doc) if v != ""}
            if vals:
                return vals, "headercsv"
        except Exception:
            pass
        # CSV（型式,制御,番号,変更値）
        changes = nc_param.changes_for_model(
            nc_param.parse_changes(text), self.e_model.text().strip(),
            self._selected_controller() or None)
        vals = {c.number: c.value for c in changes if c.number and c.value != ""}
        return vals, "csv"

    def _ensure_changes(self):
        if not self._changes:
            QtWidgets.QMessageBox.warning(
                self, "パラメータ", "出力する変更がありません（型式・CSVを確認してください）。")
            return False
        return True

    def open_db(self):
        """パラメータ作成データベース（登録済みCSVの検索・リピート作成）を開く。"""
        self._persist()
        ParamDBDialog(self).exec()
        self.reload()  # DB側で登録が増えた場合に表へ反映

    def _open_viewer(self):
        """パラメータ閲覧/比較。A=使うBASIC、B=製品データ を初期値にする。"""
        ParamViewerDialog(self, self.settings,
                          file_a=self.e_master_prm.text().strip(),
                          file_b=self.e_product.text().strip()).exec()

    def _zero_params(self):
        return zero_params_for(self.settings, getattr(self, "chk_zero_indiv", None))

    def _soft_limit(self):
        """客先ソフトリミットの扱い（画面の選択 → 無ければ設定の既定）。"""
        return soft_limit_for(self.settings, getattr(self, "cmb_soft", None))

    def _soft_params(self):
        return soft_params_for(self.settings)

    def _plan(self, raw, *, values=None, axis=None, axis_values=None, common=None,
              seiban="", master_path="", focas_base=False, zero_scope=None):
        """作成の中身を1回だけ決める（プレビューと書き込みで同じものを使う）。

        以前は画面ごとに同じ処理をコピーしていて、片方だけ直す事故が起きた。
        ここを通せば、どの作成画面でも同じ順序・同じ点検になる。
        focas_base=True は、土台が「FOCAS で今取った機械の控え」のとき（機械へ直接書く）。
        """
        return plan_prepare(self, raw, values=values, axis=axis, axis_values=axis_values,
                            common=common, seiban=seiban, master_path=master_path,
                            focas_base=focas_base, zero_scope=zero_scope)

    def _basic_ok(self, master_path):
        """使うBASICの点検（どの作成画面からでも同じ確認をする）。"""
        return check_basic(self, self.settings, master_path)

    def _confirm_out(self, text, fmt, fname, master_path=""):
        """書き込む前の点検（どの作成画面からでも同じ確認をする）。"""
        out = confirm_prm(self, self.settings, text, fmt, fname, master_path)
        self._dropped_numbers = list(_LAST_DROPPED)
        return out

    def _param_ext(self):
        return param_out_ext(self.settings)

    def _param_eob(self):
        return param_eob(self.settings)

    def _reference_backup(self, master_path=None):
        return reference_backup(self.settings, master_path)

    def _check_basic(self, master_path):
        return check_basic(self, self.settings, master_path)

    def _confirm_prm(self, text, fmt, fname):
        text = confirm_prm(self, self.settings, text, fmt, fname,
                           self.e_master_prm.text().strip())
        self._dropped_numbers = list(_LAST_DROPPED)
        return text

    def _persist(self):
        try:
            from .settings import save_settings
            self.settings.update(dict(
                param_change_csv=self.e_csv.text().strip(),
                param_master_backup=self.e_master.text().strip(),
                param_master_prm=self.e_master_prm.text().strip(),
                param_basic_dir=self.e_basic_dir.text().strip(),
                param_product_dir=self.e_product_dir.text().strip(),
                param_out_folder=self.e_out.text().strip(),
            ))
            save_settings(self.settings)
        except Exception:
            pass

    def done(self, result):
        """閉じる/OK/×のどれで閉じても、入力した場所(フォルダ等)を必ず保存する。"""
        self._persist()
        super().done(result)


class ParamEntryEditDialog(QtWidgets.QDialog):
    """データベースのエントリを手入力で新規登録／編集する。

    メタ情報（型式・種別・モード・モーター・制御・軸・Seiban・使用BASIC）を入れ、
    番号と変更値を順に足していくと一覧に出る。問題なければOKで確定（呼び出し側が保存）。
    """

    KINDS = ["", "傾斜", "回転"]
    MODES = ["", "フル", "セミ"]

    def __init__(self, parent, entry=None, defaults=None, existing=None):
        super().__init__(parent)
        self.setWindowTitle("エントリの入力／編集")
        fit_to_screen(self, 580, 620)
        self.result_entry = None
        self._existing = existing or []     # 重複チェック用の既存エントリ
        defaults = defaults or {}
        v = QtWidgets.QVBoxLayout(self)

        form = QtWidgets.QFormLayout()
        self.e_model = QtWidgets.QLineEdit(entry.model if entry else defaults.get("model", ""))
        form.addRow("型式", self.e_model)
        self.cmb_kind = QtWidgets.QComboBox(); self.cmb_kind.addItems(self.KINDS)
        self.cmb_mode = QtWidgets.QComboBox(); self.cmb_mode.addItems(self.MODES)
        self.e_motor = QtWidgets.QLineEdit(entry.motor if entry else "")
        self.e_motor.setPlaceholderText("モーター型式（任意）")
        self.e_motor_no = QtWidgets.QLineEdit(entry.motor_no if entry else "")
        self.e_motor_no.setPlaceholderText("モーター番号（任意）")
        self.e_direction = QtWidgets.QLineEdit(entry.direction if entry else "")
        self.e_direction.setPlaceholderText("方向（任意）")
        self.e_gear = QtWidgets.QLineEdit(entry.gear if entry else "")
        self.e_gear.setPlaceholderText("ギア比（任意 例 1/36）")
        self.e_ctrl = QtWidgets.QLineEdit(entry.controller if entry else defaults.get("controller", ""))
        self.e_ctrl.setPlaceholderText("制御装置（例 F30）")
        self.cmb_axis = QtWidgets.QComboBox()
        self.cmb_axis.addItems([""] + nc_param.AXIS_NAMES)  # X/Y/Z/A/B/C
        self.e_seiban = QtWidgets.QLineEdit(entry.seiban if entry else "")
        self.e_seiban.setPlaceholderText("受注伝票番号（任意）")
        self.e_basic = QtWidgets.QLineEdit(entry.basic if entry else "")
        self.e_basic.setPlaceholderText("使用BASIC名（任意）")
        if entry:
            self._set_combo(self.cmb_kind, entry.kind)
            self._set_combo(self.cmb_mode, entry.mode)
            self._set_combo(self.cmb_axis, entry.axis)
        kr = QtWidgets.QHBoxLayout(); kr.setContentsMargins(0, 0, 0, 0)
        kr.addWidget(self.cmb_kind); kr.addWidget(QtWidgets.QLabel("モード"))
        kr.addWidget(self.cmb_mode); kr.addWidget(QtWidgets.QLabel("軸")); kr.addWidget(self.cmb_axis)
        form.addRow("種別", kr)
        form.addRow("モーター", self.e_motor)
        mr = QtWidgets.QHBoxLayout(); mr.setContentsMargins(0, 0, 0, 0)
        mr.addWidget(self.e_motor_no, 1)
        mr.addWidget(QtWidgets.QLabel("方向")); mr.addWidget(self.e_direction, 1)
        mr.addWidget(QtWidgets.QLabel("ギア比")); mr.addWidget(self.e_gear, 1)
        form.addRow("モーター番号", mr)
        form.addRow("制御装置", self.e_ctrl)
        form.addRow("受注伝票番号", self.e_seiban)
        form.addRow("使用BASIC", self.e_basic)
        v.addLayout(form)

        # 番号・値の入力（指定番地に値を順に登録 → 一覧に追加）
        inrow = QtWidgets.QHBoxLayout()
        self.e_num = QtWidgets.QLineEdit(); self.e_num.setPlaceholderText("番号 例 1815")
        self.e_val = QtWidgets.QLineEdit(); self.e_val.setPlaceholderText("変更値 例 00100000")
        self.e_memo = QtWidgets.QLineEdit(); self.e_memo.setPlaceholderText("メモ（任意）")
        b_add = QtWidgets.QPushButton("追加")
        b_add.clicked.connect(self._add_row)
        self.e_val.returnPressed.connect(self._add_row)
        for w in (QtWidgets.QLabel("番号"), self.e_num, QtWidgets.QLabel("値"),
                  self.e_val, self.e_memo, b_add):
            inrow.addWidget(w)
        v.addLayout(inrow)

        self.tbl = QtWidgets.QTableWidget(0, 3)
        self.tbl.setHorizontalHeaderLabels(["番号", "変更値", "メモ"])
        self.tbl.horizontalHeader().setStretchLastSection(True)
        self.tbl.verticalHeader().setVisible(False)
        v.addWidget(self.tbl, 1)
        b_del = QtWidgets.QPushButton("選択行を削除")
        b_del.clicked.connect(self._del_row)
        v.addWidget(b_del, 0, QtCore.Qt.AlignLeft)
        if entry:
            for (n, val, memo) in entry.items:
                self._append(n, val, memo)

        bb = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self._entry_id = entry.id if entry else ""

    def _set_combo(self, cmb, text):
        i = cmb.findText(text or "")
        cmb.setCurrentIndex(i if i >= 0 else 0)

    def _append(self, num, val, memo=""):
        r = self.tbl.rowCount()
        self.tbl.insertRow(r)
        for c, t in enumerate((num, val, memo)):
            self.tbl.setItem(r, c, QtWidgets.QTableWidgetItem(str(t)))

    def _add_row(self):
        num = self.e_num.text().strip()
        if not num:
            return
        self._append(num, self.e_val.text().strip(), self.e_memo.text().strip())
        self.e_num.clear(); self.e_val.clear(); self.e_memo.clear()
        self.e_num.setFocus()

    def _del_row(self):
        r = self.tbl.currentRow()
        if r >= 0:
            self.tbl.removeRow(r)

    def _accept(self):
        # 入力欄に残った1件も取り込む
        if self.e_num.text().strip():
            self._add_row()
        model = self.e_model.text().strip()
        items = []
        for r in range(self.tbl.rowCount()):
            num = self.tbl.item(r, 0).text().strip() if self.tbl.item(r, 0) else ""
            val = self.tbl.item(r, 1).text().strip() if self.tbl.item(r, 1) else ""
            memo = self.tbl.item(r, 2).text().strip() if self.tbl.item(r, 2) else ""
            if num:
                items.append((num, val, memo))
        if not model:
            QtWidgets.QMessageBox.warning(self, "入力", "型式を入力してください")
            return
        if not items:
            QtWidgets.QMessageBox.warning(self, "入力", "番号と変更値を1件以上入れてください")
            return
        # 形式チェック（番号は数字、値はビット列/数値らしいか）。怪しければ警告して続行可
        bad = []
        for (num, val, _m) in items:
            if not re.fullmatch(r"\d{1,5}", num):
                bad.append(f"番号『{num}』は数字ではありません")
            elif val and not self._looks_value(val):
                bad.append(f"番号 {num} の値『{val}』が数値/ビット列ではありません")
        if bad:
            msg = "次の入力を確認してください:\n・" + "\n・".join(bad[:8])
            if len(bad) > 8:
                msg += f"\n…他{len(bad) - 8}件"
            msg += "\n\nこのまま登録しますか？"
            if QtWidgets.QMessageBox.question(self, "入力チェック", msg) != \
                    QtWidgets.QMessageBox.Yes:
                return
        entry = nc_param.ParamEntry(
            model=model, kind=self.cmb_kind.currentText(),
            mode=self.cmb_mode.currentText(), motor=self.e_motor.text().strip(),
            motor_no=self.e_motor_no.text().strip(),
            direction=self.e_direction.text().strip(), gear=self.e_gear.text().strip(),
            controller=self.e_ctrl.text().strip(), axis=self.cmb_axis.currentText(),
            seiban=self.e_seiban.text().strip(),
            date=QtCore.QDate.currentDate().toString("yyyy/MM/dd"),
            basic=self.e_basic.text().strip(), items=items, id=self._entry_id)
        # 重複（同じ 型式・モード・制御・軸・Seiban）が別IDで既にあれば確認
        dup = next((e for e in self._existing
                    if e.config_key() == entry.config_key() and e.id != self._entry_id), None)
        if dup:
            if QtWidgets.QMessageBox.question(
                    self, "重複の確認",
                    f"同じ構成（型式『{entry.model}』{('／'+entry.mode+'クロ') if entry.mode else ''}"
                    f"／制御 {entry.controller or '—'}／{entry.axis or '—'} 軸"
                    f"／受注伝票番号 {entry.seiban or '—'}）が既に登録されています（ID {dup.id}）。\n"
                    "上書き更新しますか？") != QtWidgets.QMessageBox.Yes:
                return
        self.result_entry = entry
        self.accept()

    @staticmethod
    def _looks_value(v: str) -> bool:
        """値がビット列(0/1) か 符号付き数値 らしいか。先頭の ' は許容。"""
        s = v.lstrip("'").strip()
        if not s:
            return True
        if re.fullmatch(r"[01]{1,8}", s):
            return True
        return bool(re.fullmatch(r"[-+]?\d+(\.\d+)?", s))


class TwoAxisCreateDialog(QtWidgets.QDialog):
    """2軸テーブル: 傾斜エントリ＋回転エントリの2つを選び、両軸を1ファイルに作る。

    1つの制御装置(BASIC)に傾斜軸・回転軸の両方を入れて 1つの .prm を出力する。
    （フルbackupを軸ごとに2ファイル作ると、片方の読込でもう片方がBASIC値に戻るため、
    1ファイルに両軸を入れるのが正しい。）OKで (傾斜軸番号, 回転軸番号, 頭文字) を返す。
    """

    def __init__(self, parent, primary, partner_entries):
        super().__init__(parent)
        self.setWindowTitle("2軸テーブルで作成（傾斜＋回転）")
        fit_to_screen(self, 560, 280)
        self.partner = None
        self._partners = list(partner_entries)
        v = QtWidgets.QVBoxLayout(self)
        v.addWidget(QtWidgets.QLabel(
            "1つの制御装置(BASIC)に2軸ぶんを入れて1ファイルにします。\n"
            "選択中エントリ＝1軸目、相手エントリ＝2軸目。各軸の番号を確認してください。"))
        form = QtWidgets.QFormLayout()
        # 1軸目（選択中エントリ）
        self.lbl_primary = QtWidgets.QLabel(self._entry_label(primary))
        self.lbl_primary.setWordWrap(True)
        form.addRow("1軸目（選択中）", self.lbl_primary)
        self.cmb_axis1 = QtWidgets.QComboBox()
        for n in range(1, 7):
            self.cmb_axis1.addItem(f"{nc_param.axis_name(n)}（第{n}軸）", n)
        self._set_axis(self.cmb_axis1, primary.axis, default=4)
        form.addRow("1軸目の軸", self.cmb_axis1)
        # 2軸目（相手エントリ）
        self.cmb_partner = QtWidgets.QComboBox()
        for e in self._partners:
            self.cmb_partner.addItem(self._entry_label(e), e.id)
        self.cmb_partner.currentIndexChanged.connect(self._on_partner_changed)
        form.addRow("2軸目（相手）", self.cmb_partner)
        self.cmb_axis2 = QtWidgets.QComboBox()
        for n in range(1, 7):
            self.cmb_axis2.addItem(f"{nc_param.axis_name(n)}（第{n}軸）", n)
        form.addRow("2軸目の軸", self.cmb_axis2)
        v.addLayout(form)
        self._primary = primary
        self._on_partner_changed()
        bb = QtWidgets.QDialogButtonBox()
        ok = bb.addButton("この2軸で作成", QtWidgets.QDialogButtonBox.AcceptRole)
        ok.setObjectName("primary")
        bb.addButton("中止", QtWidgets.QDialogButtonBox.RejectRole)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    @staticmethod
    def _entry_label(e):
        bits = [e.model or "—"]
        if e.kind:
            bits.append(e.kind)
        if e.mode:
            bits.append(e.mode + "クロ")
        if e.axis:
            bits.append(e.axis + "軸")
        if e.seiban:
            bits.append("受注伝票番号 " + e.seiban)
        return f"ID {e.id}: " + " / ".join(bits) + f"（{e.count()}件）"

    @staticmethod
    def _set_axis(cmb, axis_name, default=4):
        n = nc_param.axis_number(axis_name) or default
        i = cmb.findData(n)
        cmb.setCurrentIndex(i if i >= 0 else default - 1)

    def _on_partner_changed(self, *_):
        e = self._current_partner()
        if e:
            self._set_axis(self.cmb_axis2, e.axis, default=4)

    def _current_partner(self):
        pid = self.cmb_partner.currentData()
        return next((e for e in self._partners if e.id == pid), None)

    def _accept(self):
        partner = self._current_partner()
        if not partner:
            QtWidgets.QMessageBox.warning(self, "2軸作成", "相手エントリを選んでください")
            return
        a1 = int(self.cmb_axis1.currentData())
        a2 = int(self.cmb_axis2.currentData())
        if a1 == a2:
            QtWidgets.QMessageBox.warning(
                self, "2軸作成", "1軸目と2軸目に同じ軸は指定できません。別の軸にしてください。")
            return
        self.partner = partner
        self.axis1, self.axis2 = a1, a2
        # 頭文字: 種別から T(傾斜)/R(回転) を組み立て、決まらなければ TR
        kinds = {"傾斜": "T", "回転": "R"}
        p1 = kinds.get(self._primary.kind, "")
        p2 = kinds.get(partner.kind, "")
        self.prefix = (p1 + p2) if (p1 and p2 and p1 != p2) else "TR"
        self.accept()


class ParamDBDialog(QtWidgets.QDialog):
    """パラメータ作成データベース（エントリ単位）。

    登録済みのエントリ（型式・種別・モード・モーター・制御・軸・Seiban・日付・使用BASIC
    ＋変更パラメータ）を検索・フィルタし、選んだエントリからリピート品を作成する
    （制御＝BASICや軸を変更可、作成すると履歴として登録）。新規手入力・編集・削除、
    制御装置からの吸い出し差分登録もできる。セミ/フルは 1815 で判定して表示。
    2軸テーブルは傾斜＋回転の2エントリを選んで1ファイルにまとめて作成できる。
    """

    COLS = ["ID", "型式", "種別", "モード", "モーター", "モーター番号", "方向",
            "ギア比", "制御", "軸", "受注伝票番号", "登録日", "件数", "使用BASIC"]

    def _param_ext(self):
        return param_out_ext(self.settings)

    def _param_eob(self):
        return param_eob(self.settings)

    def _zero_params(self):
        return zero_params_for(self.settings, getattr(self, "chk_zero_indiv", None))

    def _soft_limit(self):
        """客先ソフトリミットの扱い（画面の選択 → 無ければ設定の既定）。"""
        return soft_limit_for(self.settings, getattr(self, "cmb_soft", None))

    def _soft_params(self):
        return soft_params_for(self.settings)

    def _plan(self, raw, *, values=None, axis=None, axis_values=None, common=None,
              seiban="", master_path="", focas_base=False, zero_scope=None):
        """作成の中身を1回だけ決める（プレビューと書き込みで同じものを使う）。

        以前は画面ごとに同じ処理をコピーしていて、片方だけ直す事故が起きた。
        ここを通せば、どの作成画面でも同じ順序・同じ点検になる。
        focas_base=True は、土台が「FOCAS で今取った機械の控え」のとき（機械へ直接書く）。
        """
        return plan_prepare(self, raw, values=values, axis=axis, axis_values=axis_values,
                            common=common, seiban=seiban, master_path=master_path,
                            focas_base=focas_base, zero_scope=zero_scope)

    def _basic_ok(self, master_path):
        """使うBASICの点検（どの作成画面からでも同じ確認をする）。"""
        return check_basic(self, self.settings, master_path)

    def _confirm_out(self, text, fmt, fname, master_path=""):
        """書き込む前の点検（どの作成画面からでも同じ確認をする）。"""
        out = confirm_prm(self, self.settings, text, fmt, fname, master_path)
        self._dropped_numbers = list(_LAST_DROPPED)
        return out

    def __init__(self, owner: "ParamDialog"):
        super().__init__(owner)
        self.owner = owner
        self.settings = owner.settings
        self.setWindowTitle("パラメータ作成データベース")
        fit_to_screen(self, 1060, 680)
        self._entries = []
        v = QtWidgets.QVBoxLayout(self)
        intro = QtWidgets.QLabel(
            "登録済みの作成履歴から<b>リピート作成</b>する画面です。"
            "上で<b>検索／絞り込み</b> → 下の表で<b>1件選ぶ</b> → 下のボタンで作成します。"
            "（同じ制御装置なら『前回と同じ…』、別号機なら『制御装置を選んで…』、2軸は『2軸で作成』）")
        intro.setTextFormat(QtCore.Qt.RichText); intro.setWordWrap(True)
        intro.setStyleSheet("background:#eff6ff; color:#1d4ed8; padding:6px; border-radius:4px;")
        v.addWidget(intro)

        # --- 検索・フィルタ ---
        filt = QtWidgets.QHBoxLayout()
        self.e_search = QtWidgets.QLineEdit()
        self.e_search.setPlaceholderText("検索（型式・制御・モーター・受注伝票番号・番号などをまとめて探します）")
        self.e_search.textChanged.connect(self._refresh_table)
        filt.addWidget(self.e_search, 1)
        filt.addWidget(QtWidgets.QLabel("制御"))
        self.cmb_fctrl = QtWidgets.QComboBox()
        self.cmb_fctrl.currentIndexChanged.connect(self._refresh_table)
        filt.addWidget(self.cmb_fctrl)
        filt.addWidget(QtWidgets.QLabel("モード"))
        self.cmb_fmode = QtWidgets.QComboBox()
        self.cmb_fmode.addItem("（すべて）", ""); self.cmb_fmode.addItem("フルクロ", "フル")
        self.cmb_fmode.addItem("セミクロ", "セミ")
        self.cmb_fmode.currentIndexChanged.connect(self._refresh_table)
        filt.addWidget(self.cmb_fmode)
        filt.addWidget(QtWidgets.QLabel("種別"))
        self.cmb_fkind = QtWidgets.QComboBox()
        self.cmb_fkind.addItem("（すべて）", ""); self.cmb_fkind.addItem("傾斜", "傾斜")
        self.cmb_fkind.addItem("回転", "回転")
        self.cmb_fkind.currentIndexChanged.connect(self._refresh_table)
        filt.addWidget(self.cmb_fkind)
        b_reload = QtWidgets.QPushButton("再読込"); b_reload.clicked.connect(self.reload)
        filt.addWidget(b_reload)
        v.addLayout(filt)

        # --- 一覧（左）と選択エントリの中身（右） ---
        split = QtWidgets.QHBoxLayout()
        self.tbl = QtWidgets.QTableWidget(0, len(self.COLS))
        self.tbl.setHorizontalHeaderLabels(self.COLS)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.tbl.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.tbl.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tbl.setSortingEnabled(True)
        self.tbl.itemSelectionChanged.connect(self._on_select)
        split.addWidget(self.tbl, 3)
        self.detail = QtWidgets.QTableWidget(0, 3)
        self.detail.setHorizontalHeaderLabels(["番号", "変更値", "メモ"])
        self.detail.verticalHeader().setVisible(False)
        self.detail.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.detail.horizontalHeader().setStretchLastSection(True)
        split.addWidget(self.detail, 2)
        v.addLayout(split, 1)

        # --- エントリ操作 ---
        erow = QtWidgets.QHBoxLayout()
        for label, slot in (("新規入力…", self.new_entry), ("編集…", self.edit_entry),
                            ("複製…", self.dup_entry), ("削除", self.delete_entry),
                            ("作成ログ…", self.show_log)):
            b = QtWidgets.QPushButton(label); b.clicked.connect(slot)
            erow.addWidget(b)
        erow.addStretch(1)
        v.addLayout(erow)

        # --- リピート作成（制御＝BASIC・軸を変更可。作成すると履歴に登録） ---
        box = QtWidgets.QGroupBox("選択エントリでリピート作成（制御装置(BASIC)・軸は変更可。作成すると履歴に登録）")
        f = QtWidgets.QFormLayout(box)
        self.e_basic = QtWidgets.QLineEdit(str(owner.e_master_prm.text()))
        self.e_basic.setPlaceholderText("使うBASIC .prm（別の制御装置にするときは差し替えてください）")
        # 制御装置を BASICの場所 から一覧化して選ぶ（別の制御装置に変えて作成しやすく）
        self.cmb_basic = QtWidgets.QComboBox()
        self.cmb_basic.setToolTip("BASICの場所フォルダにある制御装置の一覧です。選ぶと使うBASICが変わります。")
        self.cmb_basic.currentIndexChanged.connect(self._on_db_basic_selected)
        f.addRow("制御装置（一覧）", self.cmb_basic)
        f.addRow("使うBASIC", owner._with_browse(self.e_basic, self._browse_basic))
        self._fill_basic_combo()
        axr = QtWidgets.QHBoxLayout(); axr.setContentsMargins(0, 0, 0, 0)
        self.cmb_axis = QtWidgets.QComboBox()
        for n in range(1, 7):
            self.cmb_axis.addItem(f"{nc_param.axis_name(n)}（第{n}軸）", n)
        self.cmb_axis.setCurrentIndex(owner.cmb_axis.currentIndex())
        axr.addWidget(self.cmb_axis, 1)
        axr.addWidget(QtWidgets.QLabel("頭文字"))
        self.cmb_prefix = QtWidgets.QComboBox()
        self.cmb_prefix.addItem("T（傾斜）", "T"); self.cmb_prefix.addItem("R（回転）", "R")
        self.cmb_prefix.setCurrentIndex(owner.cmb_prefix.currentIndex())
        axr.addWidget(self.cmb_prefix)
        f.addRow("対象軸", axr)
        self.cmb_soft = make_soft_limit_combo(self.settings)
        self.cmb_soft.setCurrentIndex(owner.cmb_soft.currentIndex())   # 親画面の選択を引き継ぐ
        f.addRow("ソフトリミット", self.cmb_soft)
        self.e_seiban = QtWidgets.QLineEdit()
        self.e_seiban.setPlaceholderText("新しい受注伝票番号（出力名 <頭文字><受注伝票番号>.prm）")
        f.addRow("受注伝票番号", self.e_seiban)
        self.e_out = QtWidgets.QLineEdit(str(owner.e_out.text()))
        self.e_out.setPlaceholderText(r"出力先（カード E:\ や LAN共有）")
        f.addRow("出力先", owner._with_browse(self.e_out, self._browse_out))
        v.addWidget(box)

        # --- 制御装置から吸い出して差分登録（セミ等で製品データ無し） ---
        dbox = QtWidgets.QGroupBox("制御装置から吸い出して、違う分だけ登録（上の『使うBASIC』と比べます）")
        df = QtWidgets.QFormLayout(dbox)
        self.e_dump = QtWidgets.QLineEdit()
        self.e_dump.setPlaceholderText("機械から吸い出したパラメータファイル（.prm/.txt）")
        df.addRow("吸い出しファイル", owner._with_browse(self.e_dump, self._browse_dump))
        drow = QtWidgets.QHBoxLayout(); drow.setContentsMargins(0, 0, 0, 0)
        self.e_dmodel = QtWidgets.QLineEdit(str(owner.e_model.text()))
        self.e_dmodel.setPlaceholderText("型式")
        self.e_dseiban = QtWidgets.QLineEdit(); self.e_dseiban.setPlaceholderText("受注伝票番号（任意）")
        drow.addWidget(QtWidgets.QLabel("型式")); drow.addWidget(self.e_dmodel, 1)
        drow.addWidget(QtWidgets.QLabel("受注伝票番号")); drow.addWidget(self.e_dseiban, 1)
        df.addRow("登録先", drow)
        v.addWidget(dbox)

        self.lbl = QtWidgets.QLabel("")
        v.addWidget(self.lbl)

        row = QtWidgets.QHBoxLayout()
        b_repeat = QtWidgets.QPushButton("前回と同じで作成")
        b_repeat.setToolTip("選択エントリに登録された制御装置(BASIC)・軸をそのまま使い、"
                            "受注伝票番号だけ変えてすぐ作ります（リピート品のいちばん早い手順です）。")
        b_repeat.clicked.connect(self.repeat_same_controller)
        b_make = QtWidgets.QPushButton("制御装置を選んで作成")
        b_make.setObjectName("primary"); b_make.clicked.connect(self.make_from_entry)
        b_make2 = QtWidgets.QPushButton("2軸で作成…")
        b_make2.setToolTip("2軸テーブル用です。選択中エントリ＋相手エントリの2軸を、"
                           "1つのBASICへ入れて1ファイルにまとめて作成します。")
        b_make2.clicked.connect(self.make_two_axis)
        b_dump = QtWidgets.QPushButton("吸い出し差分を登録")
        b_dump.clicked.connect(self.register_dump)
        b_close = QtWidgets.QPushButton("閉じる"); b_close.clicked.connect(self.accept)
        row.addWidget(b_repeat); row.addWidget(b_make); row.addWidget(b_make2)
        row.addWidget(b_dump)
        row.addStretch(1); row.addWidget(b_close)
        v.addWidget(hscroll_buttons(row))
        wrap_long_labels(self)
        wrap_scrollable(self, keep_bottom=1)   # 文字を大きくしても収まるように

        self.reload()

    # ----- 読み込み・表示 -----
    def _csv_path(self):
        return self.owner.e_csv.text().strip()

    def reload(self):
        path = self._csv_path()
        self._entries = []
        if path:
            try:
                self._entries = nc_param.load_entries(path)
            except Exception as e:
                self.lbl.setText(f"データベースを読めません: {e}")
        prev = self.cmb_fctrl.currentData()
        self.cmb_fctrl.blockSignals(True)
        self.cmb_fctrl.clear(); self.cmb_fctrl.addItem("（すべて）", "")
        for c in sorted({e.controller for e in self._entries if e.controller}):
            self.cmb_fctrl.addItem(c, c)
        i = self.cmb_fctrl.findData(prev)
        self.cmb_fctrl.setCurrentIndex(i if i >= 0 else 0)
        self.cmb_fctrl.blockSignals(False)
        self._refresh_table()

    def _filtered(self):
        return nc_param.search_entries(
            self._entries, self.e_search.text(),
            controller=self.cmb_fctrl.currentData() or "",
            mode=self.cmb_fmode.currentData() or "",
            kind=self.cmb_fkind.currentData() or "")

    def _refresh_table(self):
        self.tbl.setSortingEnabled(False)
        rows = self._filtered()
        self._rows = rows
        self.tbl.setRowCount(len(rows))
        for i, e in enumerate(rows):
            cells = [e.id, e.model, e.kind, e.mode or "—", e.motor, e.motor_no,
                     e.direction, e.gear, e.controller, e.axis, e.seiban, e.date,
                     str(e.count()), e.basic]
            for j, text in enumerate(cells):
                it = QtWidgets.QTableWidgetItem(text)
                if j == 3 and e.mode == "フル":
                    it.setForeground(QtGui.QBrush(QtGui.QColor("#1d4ed8")))
                elif j == 3 and e.mode == "セミ":
                    it.setForeground(QtGui.QBrush(QtGui.QColor("#b45309")))
                self.tbl.setItem(i, j, it)
        self.tbl.resizeColumnsToContents()
        self.tbl.setSortingEnabled(True)
        self.lbl.setText(f"{len(rows)} 件（全 {len(self._entries)} エントリ）")
        self.detail.setRowCount(0)

    def _selected_entry(self):
        r = self.tbl.currentRow()
        if r < 0:
            return None
        idcell = self.tbl.item(r, 0)         # 並べ替えに強いよう ID で引く
        if not idcell:
            return None
        return nc_param.get_entry(self._entries, idcell.text())

    def _on_select(self):
        e = self._selected_entry()
        self.detail.setRowCount(0)
        if not e:
            return
        self.detail.setRowCount(len(e.items))
        for i, (num, val, memo) in enumerate(e.items):
            self.detail.setItem(i, 0, QtWidgets.QTableWidgetItem(num))
            self.detail.setItem(i, 1, QtWidgets.QTableWidgetItem(val))
            self.detail.setItem(i, 2, QtWidgets.QTableWidgetItem(memo))
        self.e_dmodel.setText(e.model)
        # 作成パネルの軸・頭文字をエントリに合わせる（変更は自由）
        num = nc_param.axis_number(e.axis)
        i = self.cmb_axis.findData(num)
        if i >= 0:
            self.cmb_axis.setCurrentIndex(i)
        if e.kind in ("傾斜", "回転"):
            j = self.cmb_prefix.findData("T" if e.kind == "傾斜" else "R")
            if j >= 0:
                self.cmb_prefix.setCurrentIndex(j)

    # ----- 参照 -----
    def _fill_basic_combo(self):
        """BASICの場所（親画面の設定）から制御装置を一覧化してプルダウンに入れる。"""
        from pathlib import Path
        folder = self.owner.e_basic_dir.text().strip()
        cur = self.e_basic.text().strip()
        items = []
        if folder and Path(folder).is_dir():
            for p in sorted(Path(folder).iterdir()):
                if p.is_file() and p.suffix.lower() in seiban_flow.PARAM_EXTS:
                    items.append((nc_param.controller_from_basic(p.name) or p.stem, str(p)))
        self.cmb_basic.blockSignals(True)
        self.cmb_basic.clear()
        self.cmb_basic.addItem("（制御装置を選択）" if items
                               else "（BASICの場所にBASICがありません）", "")
        for name, path in items:
            self.cmb_basic.addItem(f"{name}（{Path(path).name}）", path)
        idx = self.cmb_basic.findData(cur) if cur else -1
        if idx >= 0:
            self.cmb_basic.setCurrentIndex(idx)
        self.cmb_basic.blockSignals(False)

    def _on_db_basic_selected(self, *_):
        path = self.cmb_basic.currentData()
        if path:
            self.e_basic.setText(path)

    def _browse_basic(self):
        start = self.e_basic.text() or self.owner.e_basic_dir.text()
        p, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "使うBASIC .prm", start, "パラメータ (*.prm *.PRM *.DAT *.dat *.txt);;すべて (*.*)")
        if p:
            self.e_basic.setText(p)

    def _browse_out(self):
        p = QtWidgets.QFileDialog.getExistingDirectory(self, "出力先", self.e_out.text())
        if p:
            self.e_out.setText(p)

    def _browse_dump(self):
        start = self.e_dump.text() or self.owner.e_product_dir.text()
        p, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "吸い出しパラメータ", start,
            "パラメータ (*.prm *.PRM *.txt *.csv);;すべて (*.*)")
        if p:
            self.e_dump.setText(p)

    # ----- 新規・編集・複製・削除 -----
    def _require_csv(self):
        if not self._csv_path():
            QtWidgets.QMessageBox.warning(self, "DB", "変更表CSV（保存先）が未指定です")
            return False
        return True

    def _backup_csv(self):
        from pathlib import Path
        import shutil
        p = Path(self._csv_path())
        if p.exists():
            try:
                shutil.copy2(p, p.with_suffix(p.suffix + ".bak"))
            except Exception:
                pass

    def new_entry(self):
        if not self._require_csv():
            return
        dlg = ParamEntryEditDialog(self, defaults={
            "model": self.owner.e_model.text().strip(),
            "controller": self.owner._selected_controller()},
            existing=self._entries)
        if dlg.exec() and dlg.result_entry:
            self._backup_csv()
            eid, action = nc_param.upsert_entry(self._csv_path(), dlg.result_entry)
            self.reload()
            QtWidgets.QMessageBox.information(self, "登録", f"エントリを{('追加' if action=='added' else '更新')}しました（ID {eid}）")

    def edit_entry(self):
        e = self._selected_entry()
        if not e:
            QtWidgets.QMessageBox.warning(self, "編集", "エントリを選んでください")
            return
        dlg = ParamEntryEditDialog(self, entry=e, existing=self._entries)
        if dlg.exec() and dlg.result_entry:
            self._backup_csv()
            nc_param.update_entry(self._csv_path(), dlg.result_entry)
            self.reload()

    def dup_entry(self):
        e = self._selected_entry()
        if not e:
            QtWidgets.QMessageBox.warning(self, "複製", "複製元のエントリを選んでください")
            return
        copy = nc_param.ParamEntry(
            model=e.model, kind=e.kind, mode=e.mode, motor=e.motor,
            motor_no=e.motor_no, direction=e.direction, gear=e.gear,
            controller=e.controller, axis=e.axis, seiban="", basic=e.basic,
            items=list(e.items))      # idは空・Seiban空で新規あつかい
        dlg = ParamEntryEditDialog(self, entry=copy, existing=self._entries)
        if dlg.exec() and dlg.result_entry:
            self._backup_csv()
            nc_param.upsert_entry(self._csv_path(), dlg.result_entry)
            self.reload()

    def delete_entry(self):
        e = self._selected_entry()
        if not e:
            QtWidgets.QMessageBox.warning(self, "削除", "削除するエントリを選んでください")
            return
        if QtWidgets.QMessageBox.question(
                self, "削除の確認",
                f"型式『{e.model}』{('／'+e.mode+'クロ') if e.mode else ''} "
                f"(ID {e.id}, {e.count()}件) を削除しますか？\n"
                "（削除前に .bak バックアップを作成します）"
        ) != QtWidgets.QMessageBox.Yes:
            return
        self._backup_csv()
        nc_param.delete_entry(self._csv_path(), e.id)
        self.reload()

    def show_log(self):
        """作成ログ（追記式の厳密な履歴）を開く。"""
        path = self.settings.get("param_log_csv", "")
        p = Path(path)
        if path and not p.is_absolute():
            from .settings import app_dir
            p = app_dir() / p
        ParamLogDialog(self, str(p)).exec()

    # ----- リピート作成（作成すると履歴に登録） -----
    def repeat_same_controller(self):
        """リピート最短手順: 選択エントリの制御装置(BASIC)・軸をそのまま使い即作成。

        登録された使用BASIC名を『BASICの場所』から解決して使うBASICへ入れ、軸・頭文字も
        エントリの値に合わせてから、通常の作成（make_from_entry）を呼ぶ。"""
        from pathlib import Path
        e = self._selected_entry()
        if not e:
            QtWidgets.QMessageBox.warning(self, "作成", "エントリを選んでください")
            return
        # 使用BASIC名 → BASICの場所 で実ファイルへ解決（無ければ今の『使うBASIC』のまま）
        if e.basic:
            bd = str(self.settings.get("param_basic_dir", "") or "")
            cand = Path(bd, e.basic) if bd else None
            if cand and cand.is_file():
                self.e_basic.setText(str(cand))
            elif not self.e_basic.text().strip():
                QtWidgets.QMessageBox.information(
                    self, "作成",
                    f"登録BASIC『{e.basic}』が『BASICの場所』に見つかりません。\n"
                    "『使うBASIC』を指定してください。")
                return
        # 軸・頭文字をエントリに合わせる
        if e.axis:
            i = self.cmb_axis.findData(nc_param.axis_number(e.axis))
            if i >= 0:
                self.cmb_axis.setCurrentIndex(i)
        pfx = seiban_flow.KIND_PREFIX.get(e.kind, "")
        if pfx:
            j = self.cmb_prefix.findData(pfx)
            if j >= 0:
                self.cmb_prefix.setCurrentIndex(j)
        self.make_from_entry()

    def make_from_entry(self):
        from pathlib import Path
        e = self._selected_entry()
        if not e:
            QtWidgets.QMessageBox.warning(self, "作成", "エントリを選んでください")
            return
        master = self.e_basic.text().strip()
        out = self.e_out.text().strip()
        seiban = self.e_seiban.text().strip()
        if not master:
            QtWidgets.QMessageBox.warning(self, "作成", "使うBASIC を指定してください")
            return
        if not out or not Path(out).is_dir():
            QtWidgets.QMessageBox.warning(self, "作成", "出力先（存在するフォルダ）を指定してください")
            return
        if not seiban:
            QtWidgets.QMessageBox.warning(self, "作成", "受注伝票番号を入力してください")
            return
        values = e.values()
        if not values:
            QtWidgets.QMessageBox.warning(self, "作成", "このエントリに変更値がありません")
            return
        axis = int(self.cmb_axis.currentData() or 4)
        prefix = self.cmb_prefix.currentData() or "T"
        # 作成前プレビュー（旧値→新値）。中止なら作らない
        try:
            raw = param_build.read_master(master)
        except Exception as ex:
            QtWidgets.QMessageBox.warning(self, "作成", f"BASIC を読めません:\n{ex}")
            return
        if not self._basic_ok(master):        # 使うBASICの点検（以前この経路だけ無かった）
            return
        plan = self._plan(raw, values=values, axis=axis, seiban=seiban,
                          master_path=master)
        rows = plan["rows"]
        kind = nc_param.kind_from_prefix(prefix) or e.kind
        fname = out_param_name(self.settings, prefix, seiban, self._param_ext(),
                               model=e.model,
                               axes=[(nc_param.axis_name(axis), kind)])
        if not ParamPreviewDialog(
                self, rows,
                subtitle=f"{e.model} → {fname}（{nc_param.axis_name(axis)} 軸）",
                out_dir=out, need=plan["need"]).exec():
            return
        try:
            newtext = self._confirm_out(plan["newtext"], plan["fmt"], fname, master)
            if newtext is None:
                return
            out_path = Path(out) / fname
            param_build.write_text(out_path, newtext, plan["fmt"], self._param_eob())
            missing, fmt = plan["missing"], plan["fmt"]
        except Exception as ex:
            QtWidgets.QMessageBox.warning(self, "作成に失敗", str(ex))
            return
        _log_ng = _log_param_creation(
            self.settings, model=e.model, kind=nc_param.kind_from_prefix(prefix),
            mode=e.mode, motor=e.motor,
            controller=nc_param.controller_from_basic(master),
            axis=nc_param.axis_name(axis), seiban=seiban, basic=Path(master).name,
            out=out_path.name, applied=plan["applied"], total=plan["total"],
            soft=self._soft_limit(),
            zeroed="あり" if self._zero_params() else "なし")
        # 作成＝履歴登録（制御/軸/Seibanが変われば別エントリとして残る）
        reg = ""
        if self._csv_path():
            hist = nc_param.ParamEntry(
                model=e.model, kind=nc_param.kind_from_prefix(prefix), mode=e.mode,
                motor=e.motor, controller=nc_param.controller_from_basic(master),
                axis=nc_param.axis_name(axis), seiban=seiban,
                date=QtCore.QDate.currentDate().toString("yyyy/MM/dd"),
                basic=Path(master).name, items=list(e.items))
            try:
                _, action = nc_param.upsert_entry(self._csv_path(), hist)
                self.reload()
                reg = f"\n履歴に{('登録' if action=='added' else '更新')}（制御 {hist.controller}／{hist.axis}）"
            except Exception:
                reg = "\n（履歴登録に失敗しました）"
        msg = (f"作成しました:\n・{out_path.name}\n"
               f"（{Path(master).name} の {nc_param.axis_name(axis)} 軸へ {e.model}"
               f"{'／' + e.mode + 'クロ' if e.mode else ''} の設定を適用）\n"
               f"値の反映: {plan['applied']} / {plan['total']} 件{reg}")
        if missing:
            msg += f"\n⚠ BASICに無い番号（未反映）: {', '.join(missing[:12])}"
        msg += "\n\n機械への入力は人が行います（PWE と電源の入れ直しに注意）。"
        if _log_ng:
            msg += "\n⚠ " + _log_ng

        QtWidgets.QMessageBox.information(self, "作成しました", msg)

    def make_two_axis(self):
        """2軸テーブル: 選択エントリ＋相手エントリの2軸を、1つのBASICへ入れて1ファイルに作る。"""
        from pathlib import Path
        e = self._selected_entry()
        if not e:
            QtWidgets.QMessageBox.warning(self, "2軸作成", "1軸目のエントリを選んでください")
            return
        partners = [x for x in self._entries if x.id != e.id and x.values()]
        if not partners:
            QtWidgets.QMessageBox.warning(
                self, "2軸作成",
                "相手（2軸目）にできるエントリがありません。\n"
                "傾斜と回転の両方をデータベースに登録してから実行してください。")
            return
        master = self.e_basic.text().strip()
        out = self.e_out.text().strip()
        seiban = self.e_seiban.text().strip()
        if not master:
            QtWidgets.QMessageBox.warning(self, "2軸作成", "使うBASIC を指定してください")
            return
        if not out or not Path(out).is_dir():
            QtWidgets.QMessageBox.warning(self, "2軸作成", "出力先（存在するフォルダ）を指定してください")
            return
        if not seiban:
            QtWidgets.QMessageBox.warning(self, "2軸作成", "受注伝票番号を入力してください")
            return
        dlg = TwoAxisCreateDialog(self, e, partners)
        if not dlg.exec():
            return
        partner, a1, a2, prefix = dlg.partner, dlg.axis1, dlg.axis2, dlg.prefix
        per_axis = {a1: e.values(), a2: partner.values()}
        try:
            raw = param_build.read_master(master)
        except Exception as ex:
            QtWidgets.QMessageBox.warning(self, "2軸作成", f"BASIC を読めません:\n{ex}")
            return
        fname = out_param_name(self.settings, prefix, seiban, self._param_ext(),
                               model=e.model,
                               axes=[(nc_param.axis_name(a1), e.kind),
                                     (nc_param.axis_name(a2), partner.kind)])
        axis_label = f"{nc_param.axis_name(a1)}＋{nc_param.axis_name(a2)}"
        if not self._basic_ok(master):        # 使うBASICの点検（以前この経路だけ無かった）
            return
        plan = self._plan(raw, axis_values=per_axis, seiban=seiban, master_path=master)
        rows = [(num, nc_param.axis_name(ax) if isinstance(ax, int) and ax
                 else (ax or "共通"), old, new, kind, chg)
                for (num, ax, old, new, kind, chg) in plan["rows"]]
        if not ParamPreviewDialog(
                self, rows,
                subtitle=f"2軸テーブル（{axis_label} 軸を1ファイルへ）  "
                         f"{e.model} ＋ {partner.model} → {fname}",
                out_dir=out, need=plan["need"]).exec():
            return
        try:
            newtext = self._confirm_out(plan["newtext"], plan["fmt"], fname, master)
            if newtext is None:
                return
            out_path = Path(out) / fname
            param_build.write_text(out_path, newtext, plan["fmt"], self._param_eob())
            missing, fmt = plan["missing"], plan["fmt"]
        except Exception as ex:
            QtWidgets.QMessageBox.warning(self, "作成に失敗", str(ex))
            return
        controller = nc_param.controller_from_basic(master)
        total = sum(len(v) for v in per_axis.values())
        # 軸ごとにログ＋履歴登録（制御/軸/Seibanが変われば別エントリ＝履歴）
        reg = []
        for ent, ax in ((e, a1), (partner, a2)):
            n_miss = sum(1 for (_m, a) in missing if a == ax)
            _log_ng = _log_param_creation(
                self.settings, model=ent.model, kind=ent.kind, mode=ent.mode,
                motor=ent.motor, controller=controller,
                axis=nc_param.axis_name(ax), seiban=seiban, basic=Path(master).name,
                out=out_path.name, applied=len(ent.values()) - n_miss,
                total=len(ent.values()))
            if self._csv_path():
                hist = nc_param.ParamEntry(
                    model=ent.model, kind=ent.kind, mode=ent.mode, motor=ent.motor,
                    motor_no=ent.motor_no, direction=ent.direction, gear=ent.gear,
                    controller=controller, axis=nc_param.axis_name(ax), seiban=seiban,
                    date=QtCore.QDate.currentDate().toString("yyyy/MM/dd"),
                    basic=Path(master).name, items=list(ent.items))
                try:
                    _, action = nc_param.upsert_entry(self._csv_path(), hist)
                    verb = {"added": "登録", "updated": "更新"}.get(action, "")
                    if verb:
                        reg.append(f"・{nc_param.axis_name(ax)}軸（{ent.model}）を履歴に{verb}")
                except Exception:
                    pass
        self.reload()
        msg = (f"2軸テーブルの .prm を作成しました:\n・{out_path.name}\n"
               f"（{Path(master).name} の {axis_label} 軸を1ファイルに書き込み）\n"
               f"値の反映: {total - len(missing)} / {total} 件")
        if missing:
            miss = ", ".join(f"{n}({nc_param.axis_name(a)})" if a else str(n)
                             for n, a in missing[:12])
            msg += f"\n⚠ BASICに無い番号（未反映）: {miss}"
        if reg:
            msg += "\nデータベース履歴:\n" + "\n".join(reg)
        msg += "\n\n機械への入力は人が行います（PWE と電源の入れ直しに注意）。"
        if _log_ng:
            msg += "\n⚠ " + _log_ng

        QtWidgets.QMessageBox.information(self, "作成しました", msg)

    # ----- 吸い出し→差分登録 -----
    def register_dump(self):
        from pathlib import Path
        dump = self.e_dump.text().strip()
        master = self.e_basic.text().strip()
        model = self.e_dmodel.text().strip()
        if not dump or not Path(dump).is_file():
            QtWidgets.QMessageBox.warning(self, "登録", "吸い出しファイルを指定してください")
            return
        if not master or not Path(master).is_file():
            QtWidgets.QMessageBox.warning(self, "登録", "比較する『使うBASIC』を指定してください")
            return
        if not model:
            QtWidgets.QMessageBox.warning(self, "登録", "型式を入力してください")
            return
        if not self._require_csv():
            return
        try:
            basic = param_build.read_master(master)
            dumptext = Path(dump).read_bytes().decode("cp932", errors="replace")
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "登録", f"読み込みに失敗しました:\n{e}")
            return
        if not fanuc_param.looks_like_fanuc_prm(dumptext) or \
                not fanuc_param.looks_like_fanuc_prm(basic):
            QtWidgets.QMessageBox.warning(
                self, "登録", "実機そのままの形式（N形式）の吸い出しと BASIC を比べて、違う分を取り出します。"
                "形式が一致しているか確認してください。")
            return
        changed = [(num, newv) for (num, _lab, _old, newv)
                   in fanuc_param.diff(basic, dumptext) if newv is not None]
        if not changed:
            QtWidgets.QMessageBox.information(self, "登録", "BASICとの差分はありませんでした")
            return
        mode = self._dump_mode(dumptext)
        entry = nc_param.ParamEntry(
            model=model, mode=mode,
            controller=nc_param.controller_from_basic(master),
            seiban=self.e_dseiban.text().strip(),
            date=QtCore.QDate.currentDate().toString("yyyy/MM/dd"),
            basic=Path(master).name,
            items=[(num, val, "") for num, val in changed])
        self._backup_csv()
        try:
            eid, action = nc_param.upsert_entry(self._csv_path(), entry)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "登録できませんでした", str(e))
            return
        self.reload()
        QtWidgets.QMessageBox.information(
            self, "登録しました",
            f"型式『{model}』{'／' + mode + 'クロ' if mode else ''} に差分 {len(changed)} 件を"
            f"{('登録' if action=='added' else '更新')}（ID {eid}）。\n"
            f"差分は BASIC {Path(master).name} との比較で自動抽出しました。")

    def _dump_mode(self, dumptext):
        number = self.settings.get("closed_loop_number", "1815")
        bit = int(self.settings.get("closed_loop_bit", 1))
        full = int(self.settings.get("closed_loop_full", 1))
        modes = []
        for ax in ("A1", "A2", "A3", "A4", "L1", None):
            val = fanuc_param.get_value(dumptext, number, ax)
            if val is not None:
                modes.append(fanuc_param.closed_loop_mode(val, bit, full))
        if "フル" in modes:
            return "フル"
        if "セミ" in modes:
            return "セミ"
        return ""


def condition_targets():
    """測定条件の登録先4つ（回転分割・傾斜分割・回転再現・傾斜再現）。条件編集とはじめてモードで共用。"""
    from .masters import (ROTARY_USER_FIELDS, TILT_USER_FIELDS, REPEAT_USER_FIELDS)
    return {
        "回転分割": dict(key="user_rotary_csv", default="マスタ/ユーザー回転条件.csv",
                         fields=ROTARY_USER_FIELDS, tilt=False, repeat=False,
                         note="回転分割の測定条件を型式ごとに登録します（提供CSVより優先）。"),
        "傾斜分割": dict(key="user_tilt_csv", default="マスタ/ユーザー傾斜条件.csv",
                         fields=TILT_USER_FIELDS, tilt=True, repeat=False,
                         note="傾斜分割の測定条件を型式ごとに登録します（回転とは別ファイル）。"),
        "回転再現": dict(key="user_rotary_repeat_csv",
                         default="マスタ/ユーザー回転再現条件.csv",
                         fields=REPEAT_USER_FIELDS, tilt=False, repeat=True,
                         note="回転再現性のブロック数・回数・再現範囲を型式ごとに登録します。"),
        "傾斜再現": dict(key="user_tilt_repeat_csv",
                         default="マスタ/ユーザー傾斜再現条件.csv",
                         fields=REPEAT_USER_FIELDS, tilt=True, repeat=True,
                         note="傾斜再現性のブロック数・回数・再現範囲を型式ごとに登録します。"),
    }


def condition_record(win, spec):
    """画面に入っている値から、登録する1行を作る（条件編集の「現在の画面条件で登録/更新」と同じ）。"""
    w = win
    model = w.e_model.text().strip()
    if not model:
        return None
    if spec["repeat"]:
        return {"型式": model, "ブロック数": f"{w.e_blocks.value():g}",
                "回数": f"{w.e_repeats.value():g}",
                "再現開始": f"{w.e_rstart.value():g}",
                "再現終了": f"{w.e_rend.value():g}"}
    if spec["tilt"]:
        return {
            "型式": model,
            "開始角度": f"{w.e_wstart.value():g}", "終了角度": f"{w.e_wend.value():g}",
            "刻み": f"{w.e_wheel.value():g}", "ウォーム刻み": f"{w.e_worm.value():g}",
            "ウォーム範囲": f"{w.e_range.value():g}", "ウォーム開始": f"{w.e_start.value():g}",
            # 評価範囲はチェックが入っているものだけ登録する（外したものは空＝使わない）
            "評価範囲1開始": f"{w.e_r1s.value():g}" if w.c_r1.isChecked() else "",
            "評価範囲1終了": f"{w.e_r1e.value():g}" if w.c_r1.isChecked() else "",
            "評価範囲2開始": f"{w.e_r2s.value():g}" if w.c_r2.isChecked() else "",
            "評価範囲2終了": f"{w.e_r2e.value():g}" if w.c_r2.isChecked() else "",
        }
    return {
        "型式": model, "ホイール刻み": f"{w.e_wheel.value():g}",
        "ウォーム刻み": f"{w.e_worm.value():g}", "ウォーム範囲": f"{w.e_range.value():g}",
        "ウォーム開始": f"{w.e_start.value():g}",
    }


class ConditionRegistryDialog(QtWidgets.QDialog):
    """測定条件の登録/編集（回転分割・傾斜分割・回転再現・傾斜再現を上の「対象」で切替）。

    回転と傾斜、分割と再現をそれぞれ別ファイルで管理するので条件が混ざらない。
    """

    def __init__(self, win, target="回転分割"):
        super().__init__(win)
        self.win = win
        self.TARGETS = condition_targets()
        self.setWindowTitle("測定条件の登録/編集")
        fit_to_screen(self, 660, 480)
        layout = QtWidgets.QVBoxLayout(self)

        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("対象"))
        self.cmb_target = QtWidgets.QComboBox()
        self.cmb_target.addItems(list(self.TARGETS.keys()))
        if target in self.TARGETS:
            self.cmb_target.setCurrentText(target)
        self.cmb_target.currentTextChanged.connect(self.on_target_changed)
        top.addWidget(self.cmb_target)
        top.addStretch(1)
        layout.addLayout(top)

        self.note = QtWidgets.QLabel("")
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color:#666;")
        layout.addWidget(self.note)

        self.table = QtWidgets.QTableWidget(0, 0)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QtWidgets.QTableWidget.SelectRows)
        self.table.cellDoubleClicked.connect(self.load_selected_to_screen)
        layout.addWidget(self.table)

        buttons = QtWidgets.QHBoxLayout()
        b_reg = QtWidgets.QPushButton("現在の画面条件で登録/更新")
        b_del = QtWidgets.QPushButton("選択を削除")
        b_load = QtWidgets.QPushButton("選択を画面へ")
        b_close = QtWidgets.QPushButton("閉じる")
        b_reg.clicked.connect(self.register_current)
        b_del.clicked.connect(self.delete_selected)
        b_load.clicked.connect(self.load_selected_to_screen)
        b_close.clicked.connect(self.accept)
        buttons.addWidget(b_reg)
        buttons.addWidget(b_del)
        buttons.addWidget(b_load)
        buttons.addStretch(1)
        buttons.addWidget(b_close)
        layout.addLayout(buttons)
        self.on_target_changed()

    @property
    def spec(self):
        return self.TARGETS[self.cmb_target.currentText()]

    @property
    def fields(self):
        return self.spec["fields"]

    def on_target_changed(self, *args):
        self.note.setText(self.spec["note"] + "\n分割と再現性は別々に登録します（上の「対象」を切り替えて、それぞれ押します）。")
        self.table.setColumnCount(len(self.fields))
        self.table.setHorizontalHeaderLabels(self.fields)
        self.reload()

    def _path(self):
        from .masters import _user_path
        return _user_path(self.win.settings, self.spec["key"], self.spec["default"])

    def reload(self):
        from .masters import load_user_conditions
        records = load_user_conditions(self._path(), self.fields)
        rows = sorted(records.values(), key=lambda r: r.get("型式", ""))
        self.table.setRowCount(len(rows))
        for i, rec in enumerate(rows):
            for j, col in enumerate(self.fields):
                self.table.setItem(i, j, QtWidgets.QTableWidgetItem(str(rec.get(col, ""))))
        self.table.resizeColumnsToContents()

    def _current_record(self):
        return condition_record(self.win, self.spec)

    def register_current(self):
        from .masters import upsert_user_condition
        rec = self._current_record()
        if not rec:
            QtWidgets.QMessageBox.warning(self, "登録", "型式を入力してください")
            return
        upsert_user_condition(self._path(), self.fields, rec)
        self.win.reload_masters()
        self.reload()
        self.win.statusBar().showMessage(
            f"{rec['型式']} の{self.cmb_target.currentText()}条件を登録しました")

    def delete_selected(self):
        row = self.table.currentRow()
        if row < 0:
            return
        model = self.table.item(row, 0).text()
        from .masters import delete_user_condition
        if delete_user_condition(self._path(), self.fields, model):
            self.win.reload_masters()
            self.reload()
            self.win.statusBar().showMessage(f"{model} の条件を削除しました")

    def load_selected_to_screen(self, *args):
        row = self.table.currentRow()
        if row < 0:
            return
        rec = {self.fields[j]: (self.table.item(row, j).text()
                                if self.table.item(row, j) else "")
               for j in range(len(self.fields))}
        w = self.win
        w.e_model.setText(rec.get("型式", ""))
        if self.spec["repeat"]:
            def num(field, default):
                try:
                    return float(rec.get(field, "") or default)
                except ValueError:
                    return default
            w.e_blocks.setValue(int(num("ブロック数", w.e_blocks.value())))
            w.e_repeats.setValue(int(num("回数", w.e_repeats.value())))
            w.e_rstart.setValue(num("再現開始", w.e_rstart.value()))
            w.e_rend.setValue(num("再現終了", w.e_rend.value()))
            w.statusBar().showMessage(f"{rec.get('型式', '')} の再現条件を画面へ反映しました")
        else:
            w.on_model_entered()


class PastDataDialog(QtWidgets.QDialog):
    """過去データ検索。.BS/.KS（検査表）フォルダを型式・機番で探し、保存済みの結果を表示。

    型式の頭文字フォルダ（例 RWE）から探す。値は旧アプリが保存した結果をそのまま使う。
    検索はバックグラウンドで行い、画面が固まらないようにする。
    """

    _search_done = QtCore.Signal(int, list)

    RESULT_COLUMNS = [
        ("ホイールCW 精度", "ホイール CW 精度PP"),
        ("ホイールCCW 精度", "ホイール CCW 精度PP"),
        ("ウォームCW 精度", "ウォーム CW 精度PP"),
        ("ウォームCCW 精度", "ウォーム CCW 精度PP"),
        ("総合BL MIN", "総合BL MIN"),
        ("総合BL MAX", "総合BL MAX"),
        ("総合BL 差", "総合BL 差"),
    ]
    COLUMNS = (["日付", "型式", "機番", "名前", "モード"]
               + [c[0] for c in RESULT_COLUMNS] + ["ファイル"])

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("過去データ検索（.BS/.KS）")
        fit_to_screen(self, 1180, 560)
        layout = QtWidgets.QVBoxLayout(self)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("型式"))
        self.e_model = QtWidgets.QLineEdit(self.win.e_model.text().strip())
        self.e_model.setPlaceholderText("例: RWE / RWE-200")
        self.e_model.setMaximumWidth(160)
        self.e_model.returnPressed.connect(self.reload)
        top.addWidget(self.e_model)
        top.addWidget(QtWidgets.QLabel("機番"))
        self.e_machine = QtWidgets.QLineEdit(self.win.e_machine.text().strip())
        self.e_machine.setPlaceholderText("例: 261042")
        self.e_machine.setMaximumWidth(140)
        self.e_machine.returnPressed.connect(self.reload)
        top.addWidget(self.e_machine)
        top.addWidget(QtWidgets.QLabel("上限"))
        self.e_count = QtWidgets.QSpinBox()
        self.e_count.setRange(1, 2000)
        self.e_count.setValue(int(win.settings.get("recent_count") or 5))
        self.e_count.setSuffix(" 件")
        top.addWidget(self.e_count)
        b_search = QtWidgets.QPushButton("検索")
        b_search.clicked.connect(self.reload)
        top.addWidget(b_search)
        top.addStretch(1)
        layout.addLayout(top)

        self.lbl_root = QtWidgets.QLabel("")
        self.lbl_root.setStyleSheet("color:#666;")
        layout.addWidget(self.lbl_root)

        self.table = QtWidgets.QTableWidget(0, len(self.COLUMNS))
        # 見出しは2行にして、列の幅を見出しの字に合わせる（「ｲｰﾙCW 精…」と前後が切れていた。写真の矛盾 C13）
        self.table.setHorizontalHeaderLabels([c.replace(" ", "\n", 1) if " " in c else c for c in self.COLUMNS])
        self.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QtWidgets.QTableWidget.SelectRows)
        self.table.setEditTriggers(QtWidgets.QTableWidget.NoEditTriggers)
        self.table.cellDoubleClicked.connect(self.load_selected)
        layout.addWidget(self.table, 1)

        buttons = QtWidgets.QHBoxLayout()
        b_csv = QtWidgets.QPushButton("CSV出力")
        b_csv.setToolTip("検索結果の一覧表をCSV(Excelで開ける)で保存します")
        b_load = QtWidgets.QPushButton("選択をロード")
        b_close = QtWidgets.QPushButton("閉じる")
        b_csv.clicked.connect(self.export_csv)
        b_load.clicked.connect(self.load_selected)
        b_close.clicked.connect(self.accept)
        buttons.addWidget(b_csv)
        buttons.addStretch(1)
        buttons.addWidget(b_load)
        buttons.addWidget(b_close)
        layout.addLayout(buttons)
        self._records = []
        self._search_gen = 0
        self._search_done.connect(self._on_search_done)
        self.reload()

    def _bs_root(self):
        return str(self.win.settings.get("bs_save_root") or "").strip()

    def reload(self, *args):
        root = self._bs_root()
        if not root:
            self.lbl_root.setText("⚠ 「.BS/.KS保存先」が未設定です（設定画面で指定してください）")
            self.table.setRowCount(0)
            self._records = []
            self.win.statusBar().showMessage(
                "検索できません：設定の「.BS/.KS保存先」が空です")
            return
        if not Path(root).exists():
            self.lbl_root.setText(f"⚠ 保存先が見つかりません: {root}")
            self.table.setRowCount(0)
            self._records = []
            self.win.statusBar().showMessage(
                f"検索できません：保存先フォルダが存在しません（{root}）")
            return
        self.lbl_root.setText(f"検索中… {root}")
        self._search_gen += 1
        gen = self._search_gen
        model = self.e_model.text()
        machine = self.e_machine.text()
        limit = self.e_count.value()

        def work():
            try:
                recs = report.search_inspection(
                    root, model=model, machine=machine, limit=limit)
            except Exception:
                recs = []
            self._search_done.emit(gen, recs)

        threading.Thread(target=work, daemon=True).start()

    def _on_search_done(self, gen, records):
        if gen != self._search_gen:
            return  # 新しい検索が始まっているので古い結果は捨てる
        self._records = records
        self.lbl_root.setText(f"検索先: {self._bs_root()}")
        self.table.setRowCount(len(records))
        for i, rec in enumerate(records):
            cells = ([rec.get("日付", ""), rec.get("型式", ""), rec.get("機番", ""),
                      rec.get("名前", ""), rec.get("モード", "")]
                     + self._result_cells(rec.get("metrics", {}))
                     + [rec.get("ファイル", "")])
            for j, text in enumerate(cells):
                self.table.setItem(i, j, QtWidgets.QTableWidgetItem(str(text)))
        self.table.resizeColumnsToContents()
        self.win.statusBar().showMessage(f"過去データ検索: {len(records)}件")

    @classmethod
    def _result_cells(cls, metrics):
        cells = []
        for _label, key in cls.RESULT_COLUMNS:
            v = metrics.get(key)
            cells.append("" if v is None else f'{v:g}"')
        return cells

    def export_csv(self):
        if self.table.rowCount() == 0:
            self.win.statusBar().showMessage("出力するデータがありません")
            return
        from datetime import datetime
        default = str(resolve_save_root(self.win.settings)
                      / f"過去データ検索_{datetime.now():%Y%m%d_%H%M}.csv")
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "CSVに保存", default, "CSVファイル (*.csv)")
        if not path:
            return
        rows = [[(self.table.item(i, j).text() if self.table.item(i, j) else "")
                 for j in range(self.table.columnCount())]
                for i in range(self.table.rowCount())]
        try:
            report.write_table_csv(path, list(self.COLUMNS), rows)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "CSV出力", f"失敗しました:\n{e}")
            return
        self.win.statusBar().showMessage(f"CSV出力: {path}")

    def load_selected(self, *args):
        row = self.table.currentRow()
        if row < 0 or row >= len(self._records):
            return
        self.win.load_path(self._records[row]["パス"])
        self.accept()


class AnalysisDialog(QtWidgets.QDialog):
    """分析画面。

    「横断比較」タブ … 保存先の過去データを型式/件数で絞り、各精度PP・
        バックラッシ等を一覧表＋棒グラフで比較する。
    「1件詳細」タブ … 現在表示中の測定を大きいグラフ＋全指標で見る。
    どちらも CSV / Excel(.xlsx・グラフ入り) で出力でき、印刷もできる。
    """

    _cmp_done = QtCore.Signal(int, list)   # 検索世代, 結果（過去データと同じ非同期方式）

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("分析")
        fit_to_screen(self, 1040, 720)
        self.records = []
        self.headers = []
        self.rows = []
        self.metric_cols = []
        self.single_result_rows = []
        self.single_series = None
        self._models_loaded = False
        self._cmp_gen = 0
        self._cmp_done.connect(self._on_compare_done)

        tabs = QtWidgets.QTabWidget()
        tabs.addTab(self._build_compare_tab(), "横断比較")
        tabs.addTab(self._build_single_tab(), "1件詳細")
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(tabs)

        self.reload_compare()
        self.load_single()

    # ----- 共通 -----

    def _default_name(self, kind, ext):
        from datetime import datetime
        root = resolve_save_root(self.win.settings)
        return str(Path(root) / f"{kind}_{datetime.now():%Y%m%d_%H%M}.{ext}")

    @staticmethod
    def _fill_table(table, headers, rows):
        table.clear()
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, text in enumerate(row):
                item = QtWidgets.QTableWidgetItem(str(text))
                if headers[j] == "判定" and str(text).startswith("NG"):
                    item.setForeground(QtGui.QBrush(QtGui.QColor("red")))
                table.setItem(i, j, item)
        table.resizeColumnsToContents()

    @staticmethod
    def _fill_kv_table(table, rows):
        table.setColumnCount(2)
        table.setHorizontalHeaderLabels(["項目", "値"])
        table.setRowCount(len(rows))
        for i, (item, value) in enumerate(rows):
            table.setItem(i, 0, QtWidgets.QTableWidgetItem(str(item)))
            cell = QtWidgets.QTableWidgetItem(str(value))
            if str(value).startswith("NG"):
                cell.setForeground(QtGui.QBrush(QtGui.QColor("red")))
            table.setItem(i, 1, cell)
        table.resizeColumnsToContents()

    # ----- 横断比較タブ -----

    def _build_compare_tab(self):
        w = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(w)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("型式"))
        self.e_cmp_model = QtWidgets.QLineEdit(self.win.e_model.text().strip())
        self.e_cmp_model.setPlaceholderText("例: RWE / RWE-200")
        self.e_cmp_model.setMaximumWidth(150)
        self.e_cmp_model.returnPressed.connect(self.reload_compare)
        top.addWidget(self.e_cmp_model)
        top.addWidget(QtWidgets.QLabel("機番"))
        self.e_cmp_machine = QtWidgets.QLineEdit()
        self.e_cmp_machine.setPlaceholderText("例: 261042")
        self.e_cmp_machine.setMaximumWidth(130)
        self.e_cmp_machine.returnPressed.connect(self.reload_compare)
        top.addWidget(self.e_cmp_machine)
        top.addWidget(QtWidgets.QLabel("種別"))
        self.cmb_cmp_mode = QtWidgets.QComboBox()
        self.cmb_cmp_mode.addItem("すべて", "")
        for m in MODES:
            self.cmb_cmp_mode.addItem(m, m)
        self.cmb_cmp_mode.currentIndexChanged.connect(self.reload_compare)
        top.addWidget(self.cmb_cmp_mode)
        top.addWidget(QtWidgets.QLabel("上限"))
        self.sp_count = QtWidgets.QSpinBox()
        self.sp_count.setRange(1, 2000)
        self.sp_count.setValue(int(self.win.settings.get("recent_count") or 5))
        self.sp_count.setSuffix(" 件")
        top.addWidget(self.sp_count)
        b_search = QtWidgets.QPushButton("検索")
        b_search.clicked.connect(self.reload_compare)
        top.addWidget(b_search)
        top.addWidget(QtWidgets.QLabel("グラフ指標"))
        self.cmb_metric = QtWidgets.QComboBox()
        self.cmb_metric.currentIndexChanged.connect(self.update_compare_plot)
        top.addWidget(self.cmb_metric, 1)
        b_refresh = QtWidgets.QPushButton("更新")
        b_refresh.clicked.connect(self.reload_compare)
        top.addWidget(b_refresh)
        v.addLayout(top)

        # 2段目: グラフの横軸・集計・種類の切り替え
        opt = QtWidgets.QHBoxLayout()
        opt.addWidget(QtWidgets.QLabel("横軸"))
        self.cmb_xaxis = QtWidgets.QComboBox()
        for label in report.XAXIS_FIELDS:  # 機番 / 日付 / 型式
            self.cmb_xaxis.addItem(label, label)
        self.cmb_xaxis.currentIndexChanged.connect(self.update_compare_plot)
        opt.addWidget(self.cmb_xaxis)
        opt.addWidget(QtWidgets.QLabel("集計"))
        self.cmb_agg = QtWidgets.QComboBox()
        for label, key in (("個別", "none"), ("平均", "mean"),
                           ("最大", "max"), ("最小", "min")):
            self.cmb_agg.addItem(label, key)
        self.cmb_agg.currentIndexChanged.connect(self.update_compare_plot)
        opt.addWidget(self.cmb_agg)
        opt.addWidget(QtWidgets.QLabel("グラフ"))
        self.cmb_gtype = QtWidgets.QComboBox()
        for label, key in (("棒", "bar"), ("折れ線", "line")):
            self.cmb_gtype.addItem(label, key)
        self.cmb_gtype.currentIndexChanged.connect(self.update_compare_plot)
        opt.addWidget(self.cmb_gtype)
        opt.addStretch(1)
        v.addLayout(opt)

        # 出力ボタンは上に置く（下だと画面に収まらず見えないことがあるため）
        btns = QtWidgets.QHBoxLayout()
        for label, slot in (("CSV出力", self.export_compare_csv),
                            ("Excel出力", self.export_compare_xlsx),
                            ("印刷", self.print_compare)):
            b = QtWidgets.QPushButton(label)
            b.clicked.connect(slot)
            btns.addWidget(b)
        btns.addStretch(1)
        v.addLayout(btns)

        self.cmp_table = QtWidgets.QTableWidget(0, 0)
        self.cmp_table.setEditTriggers(QtWidgets.QTableWidget.NoEditTriggers)
        self.cmp_table.setSelectionBehavior(QtWidgets.QTableWidget.SelectRows)
        v.addWidget(self.cmp_table, 3)

        self.cmp_plot = pg.PlotWidget()
        self.cmp_plot.showGrid(x=True, y=True, alpha=0.3)
        self.cmp_plot.setLabel("left", "値", units='"')
        self.cmp_plot.getAxis("left").enableAutoSIPrefix(False)
        v.addWidget(self.cmp_plot, 2)
        return w

    def reload_compare(self, *args):
        """過去データ検索をバックグラウンドで実行する。

        ネットワーク共有の走査は数秒〜固まりうるので、過去データ画面と同じく
        ワーカースレッド＋世代番号で行う（古い検索結果は捨てる）。
        """
        root = str(self.win.settings.get("bs_save_root") or "").strip()
        self._cmp_gen += 1
        gen = self._cmp_gen
        if not root:
            self.win.statusBar().showMessage(
                "分析できません：設定の「.BS/.KS保存先」が空です")
            self._cmp_done.emit(gen, [])
            return
        if not Path(root).exists():
            self.win.statusBar().showMessage(
                f"分析できません：保存先フォルダが存在しません（{root}）")
            self._cmp_done.emit(gen, [])
            return
        self.win.statusBar().showMessage("過去データを検索中...")
        model = self.e_cmp_model.text()
        machine = self.e_cmp_machine.text()
        limit = self.sp_count.value()

        def work():
            try:
                recs = report.search_inspection(
                    root, model=model, machine=machine, limit=limit)
            except Exception:
                recs = []
            self._cmp_done.emit(gen, recs)

        threading.Thread(target=work, daemon=True).start()

    def _on_compare_done(self, gen, records):
        if gen != self._cmp_gen:
            return                      # 新しい検索が始まっている＝古い結果は捨てる
        self.records = records
        # 種別（回転分割/傾斜分割/再現…）で絞る＝表がごちゃつかない
        sel_mode = self.cmb_cmp_mode.currentData()
        if sel_mode:
            self.records = [r for r in self.records if r.get("モード") == sel_mode]
        self.metric_cols = report.available_metrics(self.records)
        self.headers, self.rows = report.build_comparison_table(
            self.records, self.metric_cols)
        self._fill_table(self.cmp_table, self.headers, self.rows)
        cur = self.cmb_metric.currentText()
        self.cmb_metric.blockSignals(True)
        self.cmb_metric.clear()
        self.cmb_metric.addItems(self.metric_cols)
        idx = self.cmb_metric.findText(cur)
        if idx >= 0:
            self.cmb_metric.setCurrentIndex(idx)
        self.cmb_metric.blockSignals(False)
        self.update_compare_plot()
        if self.records:
            self.win.statusBar().showMessage(f"分析: {len(self.records)}件")

    def _compare_options(self):
        """グラフの選択状態 (指標, 横軸キー, 集計キー, グラフ種別) を返す"""
        return (
            self.cmb_metric.currentText(),
            self.cmb_xaxis.currentData() or "機番",
            self.cmb_agg.currentData() or "none",
            self.cmb_gtype.currentData() or "bar",
        )

    def _compare_series(self):
        """選択中の指標・横軸・集計で (指標, 横軸, グラフ種別, ラベル列, 値列)"""
        metric, x_field, agg, gtype = self._compare_options()
        labels, values = ([], [])
        if metric:
            labels, values = report.aggregate_series(
                self.records, metric, x_field, agg)
        return metric, x_field, gtype, labels, values

    def _draw_compare(self, plot, metric, x_field, gtype, labels, values):
        x = list(range(len(values)))
        if gtype == "line":
            plot.plot(x, values, pen=pg.mkPen("#1f77b4", width=2),
                      symbol="o", symbolSize=6)
        else:
            plot.addItem(pg.BarGraphItem(x=x, height=values, width=0.6,
                                         brush="#1f77b4"))
        plot.getAxis("bottom").setTicks([list(zip(x, labels))])
        plot.setLabel("bottom", x_field)
        plot.setTitle(metric)

    def update_compare_plot(self, *args):
        self.cmp_plot.clear()
        metric, x_field, gtype, labels, values = self._compare_series()
        if not values:
            return
        self._draw_compare(self.cmp_plot, metric, x_field, gtype, labels, values)

    def export_compare_csv(self):
        if not self.rows:
            self.win.statusBar().showMessage("出力するデータがありません")
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "CSVに保存", self._default_name("横断比較", "csv"),
            "CSVファイル (*.csv)")
        if not path:
            return
        try:
            report.write_table_csv(path, self.headers, self.rows)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "CSV出力", f"失敗しました:\n{e}")
            return
        self.win.statusBar().showMessage(f"CSV出力: {path}")

    def export_compare_xlsx(self):
        if not self.rows:
            self.win.statusBar().showMessage("出力するデータがありません")
            return
        if not excel_export.HAVE_OPENPYXL:
            QtWidgets.QMessageBox.warning(
                self, "Excel出力", "openpyxl が見つかりません（pip install openpyxl）")
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Excelに保存", self._default_name("横断比較", "xlsx"),
            "Excelブック (*.xlsx)")
        if not path:
            return
        # 1枚目=全データ表、2枚目=選択中の横軸/集計/種類でのグラフ用データ＋ネイティブグラフ
        sheets = [dict(name="横断比較", headers=self.headers, rows=self.rows)]
        metric, x_field, gtype, labels, values = self._compare_series()
        if labels:
            grows = [[lab, f"{val:.2f}"] for lab, val in zip(labels, values)]
            sheets.append(dict(
                name="グラフ", headers=[x_field, metric], rows=grows,
                chart=dict(type=gtype, title=metric, cat_col=0, val_cols=[1],
                           x_title=x_field, y_title="秒")))
        try:
            excel_export.write_xlsx(path, sheets)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Excel出力", f"失敗しました:\n{e}")
            return
        self.win.statusBar().showMessage(f"Excel出力: {path}")

    def _compare_plot_image(self):
        metric, x_field, gtype, labels, values = self._compare_series()
        if not values:
            return None
        plot = pg.PlotWidget(title=metric)
        plot.resize(1000, 360)
        plot.showGrid(x=True, y=True, alpha=0.3)
        plot.getAxis("left").enableAutoSIPrefix(False)
        self._draw_compare(plot, metric, x_field, gtype, labels, values)
        image = plot.grab().toImage()
        plot.deleteLater()
        return image

    def _compare_html(self, with_image):
        head = "".join(
            f"<th style='border:1px solid #999;padding:1px 4px;'>{h}</th>"
            for h in self.headers)
        body = ""
        for row in self.rows:
            body += "<tr>" + "".join(
                f"<td style='border:1px solid #999;padding:1px 4px;'>{c}</td>"
                for c in row) + "</tr>"
        img = "<p><img src='cmp.png' width='1000'></p>" if with_image else ""
        title = (self.e_cmp_model.text().strip() or "すべて") + (
            f" / 機番 {self.e_cmp_machine.text().strip()}"
            if self.e_cmp_machine.text().strip() else "")
        return (f"<h3>過去データ横断比較（{title}）</h3>{img}"
                f"<table style='font-size:7pt;' cellspacing='0'>"
                f"<tr>{head}</tr>{body}</table>")

    def print_compare(self):
        if not self.rows:
            self.win.statusBar().showMessage("印刷するデータがありません")
            return
        from PySide6.QtPrintSupport import QPrintDialog, QPrinter
        printer = QPrinter(QPrinter.HighResolution)
        printer.setPageOrientation(QtGui.QPageLayout.Landscape)
        dialog = QPrintDialog(printer, self)
        dialog.setWindowTitle("横断比較の印刷")
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return
        document = QtGui.QTextDocument()
        image = self._compare_plot_image()
        if image is not None:
            document.addResource(QtGui.QTextDocument.ImageResource,
                                 QtCore.QUrl("cmp.png"), image)
        document.setHtml(self._compare_html(image is not None))
        document.print_(printer)
        self.win.statusBar().showMessage("印刷しました")

    # ----- 1件詳細タブ -----

    def _build_single_tab(self):
        w = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(w)
        self.single_meta = QtWidgets.QLabel("")
        self.single_meta.setStyleSheet("font-weight:bold;")
        self.single_meta.setWordWrap(True)
        v.addWidget(self.single_meta)
        # 出力ボタンは上に（下だと画面に収まらず見えないことがある）
        btns = QtWidgets.QHBoxLayout()
        for label, slot in (("CSV出力", self.export_single_csv),
                            ("Excel出力", self.export_single_xlsx),
                            ("印刷", self.print_single)):
            b = QtWidgets.QPushButton(label)
            b.clicked.connect(slot)
            btns.addWidget(b)
        btns.addStretch(1)
        v.addLayout(btns)
        # グラフはホイールとウォームに分ける（凡例は各グラフの上＝カーブに被らない）
        self.single_plot_wheel = pg.PlotWidget(title="ホイール")
        self.single_plot_worm = pg.PlotWidget(title="ウォーム")
        for plot in (self.single_plot_wheel, self.single_plot_worm):
            plot.setLabel("bottom", "指令角度", units="°")
            plot.setLabel("left", "偏差", units='"')
            plot.showGrid(x=True, y=True, alpha=0.3)
            for axis in ("left", "bottom"):
                plot.getAxis(axis).enableAutoSIPrefix(False)
        self.single_legend_wheel = _legend_label()
        self.single_legend_worm = _legend_label()
        plots = QtWidgets.QHBoxLayout()
        plots.setContentsMargins(0, 0, 0, 0)
        plots.addWidget(_plot_box(self.single_legend_wheel, self.single_plot_wheel), 7)
        plots.addWidget(_plot_box(self.single_legend_worm, self.single_plot_worm), 3)
        v.addLayout(plots, 3)
        self.single_table = QtWidgets.QTableWidget(0, 2)
        self.single_table.setHorizontalHeaderLabels(["項目", "値"])
        self.single_table.horizontalHeader().setStretchLastSection(True)
        self.single_table.setEditTriggers(QtWidgets.QTableWidget.NoEditTriggers)
        v.addWidget(self.single_table, 2)
        return w

    def load_single(self):
        win = self.win
        self.single_plot_wheel.clear()
        self.single_plot_worm.clear()
        self.single_legend_wheel.setText("")
        self.single_legend_worm.setText("")
        self.single_result_rows = []
        self.single_series = None
        if not win.has_view_data():
            self.single_meta.setText(
                "表示中の測定データがありません（取込またはロード後に開いてください）")
            self.single_table.setRowCount(0)
            return
        meta = [
            ("型式", win.e_model.text()), ("機番", data_type.shown_machine(win.e_machine.text())),
            ("日付", win.e_date.date().toString("yyyy/MM/dd")),
            ("測定者", win.e_operator.text()),
            ("測定温度", f"{win.e_temp.text()} °C"),
            ("モード", win.current_mode()),
        ]
        self.single_meta.setText("　".join(f"{k}: {v}" for k, v in meta))
        self.single_result_rows = win.current_result_rows()
        self.single_result_rows_raw = win.current_result_rows(digits=2)
        self._fill_kv_table(self.single_table, self.single_result_rows)
        series = win.current_series_devs()
        self.single_series = series
        colors = {"wheel_cw": "#1f77b4", "wheel_ccw": "#d62728",
                  "worm_cw": "#2ca02c", "worm_ccw": "#ff7f0e"}
        if series:
            wheel_leg, worm_leg = [], []
            for key, style in CURVE_STYLES.items():
                ser = series.get(key)
                if ser and ser[0]:
                    target = (self.single_plot_wheel if key.startswith("wheel")
                              else self.single_plot_worm)
                    target.plot(ser[0], ser[1], **style)
                    mark_adjacent_peak(target, ser[0], ser[1])  # 隣接最大の位置を表示
                    pair = (SERIES_LABELS.get(key, key), colors.get(key, "#333"))
                    (wheel_leg if key.startswith("wheel") else worm_leg).append(pair)
            self.single_legend_wheel.setText(_legend_html(wheel_leg))
            self.single_legend_worm.setText(_legend_html(worm_leg))
        else:
            # 再現性は系列が分かれないので、ホイール側に1枚で出す（数値は下表）
            self.single_plot_wheel.setTitle("再現性（数値は下表を参照）")

    def export_single_csv(self):
        if not self.single_result_rows:
            self.win.statusBar().showMessage("出力するデータがありません")
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "CSVに保存", self._default_name("1件詳細", "csv"),
            "CSVファイル (*.csv)")
        if not path:
            return
        try:
            report.write_table_csv(path, ["項目", "値"], self.single_result_rows_raw)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "CSV出力", f"失敗しました:\n{e}")
            return
        self.win.statusBar().showMessage(f"CSV出力: {path}")

    def export_single_xlsx(self):
        if not self.single_result_rows:
            self.win.statusBar().showMessage("出力するデータがありません")
            return
        if not excel_export.HAVE_OPENPYXL:
            QtWidgets.QMessageBox.warning(
                self, "Excel出力", "openpyxl が見つかりません（pip install openpyxl）")
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Excelに保存", self._default_name("1件詳細", "xlsx"),
            "Excelブック (*.xlsx)")
        if not path:
            return
        sheets = [dict(name="指標", headers=["項目", "値"],
                       rows=self.single_result_rows)]
        if self.single_series:
            h, r, val_cols = report.deviation_table(self.single_series)
            if r:
                sheets.append(dict(
                    name="偏差", headers=h, rows=r,
                    chart=dict(type="line", title="偏差", cat_col=0,
                               val_cols=val_cols, x_title="指令角度[°]",
                               y_title="秒")))
        try:
            excel_export.write_xlsx(path, sheets)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Excel出力", f"失敗しました:\n{e}")
            return
        self.win.statusBar().showMessage(f"Excel出力: {path}")

    def print_single(self):
        if not self.win.has_view_data():
            self.win.statusBar().showMessage("印刷するデータがありません")
            return
        self.win.print_report()


class PitchCorrectionDialog(QtWidgets.QDialog):
    """ピッチエラー補正（提出用）。補正表＋補正前後グラフを表示し、CSV保存/印刷する。

    補正間隔・補正単位はその場で変更でき、「既定にする」で settings.json にも保存できる。
    """

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("ピッチエラー補正（提出用）")
        fit_to_screen(self, 920, 720)
        self._rows = []
        layout = QtWidgets.QVBoxLayout(self)

        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("補正間隔"))
        self.sp_interval = QtWidgets.QDoubleSpinBox()
        self.sp_interval.setRange(0.001, 360.0)
        self.sp_interval.setDecimals(4)
        self.sp_interval.setSuffix(" °")
        self.sp_interval.setValue(float(win.settings.get("p_interval") or 100000) * 1e-4)
        top.addWidget(self.sp_interval)
        top.addWidget(QtWidgets.QLabel("補正単位"))
        self.sp_unit = QtWidgets.QDoubleSpinBox()
        self.sp_unit.setRange(0.0001, 1.0)
        self.sp_unit.setDecimals(4)
        self.sp_unit.setSuffix(" °")
        self.sp_unit.setValue(float(win.settings.get("p_unit") or 0.001))
        top.addWidget(self.sp_unit)
        self.c_default = QtWidgets.QCheckBox("この間隔/単位を既定にする")
        top.addWidget(self.c_default)
        top.addStretch(1)
        layout.addLayout(top)
        self.sp_interval.valueChanged.connect(self.recompute)
        self.sp_unit.valueChanged.connect(self.recompute)

        self.plot = pg.PlotWidget(title="ホイール偏差（補正前＝破線／補正後＝実線）")
        legend = self.plot.addLegend(offset=(10, 10))
        try:
            legend.setColumnCount(2)        # 凡例を2列にして、波形に重なる面積を減らす
        except Exception:
            pass
        self.plot.setLabel("bottom", "指令角度", units="°")
        self.plot.setLabel("left", "偏差", units='"')
        self.plot.showGrid(x=True, y=True, alpha=0.3)
        for axis in ("left", "bottom"):
            self.plot.getAxis(axis).enableAutoSIPrefix(False)
        layout.addWidget(self.plot, 2)

        self.table = QtWidgets.QTableWidget(0, 6)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(QtWidgets.QTableWidget.NoEditTriggers)
        layout.addWidget(self.table, 3)

        btns = QtWidgets.QHBoxLayout()
        b_csv = QtWidgets.QPushButton("CSV保存")
        b_print = QtWidgets.QPushButton("印刷")
        b_fanuc = QtWidgets.QPushButton("補正パラメータ生成（FANUC・三菱）")
        b_fanuc.setToolTip("この補正表から実機用のピッチエラー補正パラメータ"
                           "（No.3620〜＋補正点データ）を作り、.PRMで保存します")
        b_close = QtWidgets.QPushButton("閉じる")
        b_csv.clicked.connect(self.export_csv)
        b_print.clicked.connect(self.print_table)
        b_fanuc.clicked.connect(self.open_fanuc_params)
        b_close.clicked.connect(self._close)
        btns.addStretch(1)
        btns.addWidget(b_csv)
        btns.addWidget(b_print)
        btns.addWidget(b_fanuc)
        btns.addWidget(b_close)
        layout.addLayout(btns)

        self.recompute()

    def _unit_header(self):
        return f'補正値[{self.sp_unit.value():g}°]'

    def recompute(self, *args):
        interval = self.sp_interval.value()
        unit = self.sp_unit.value()
        self._rows = compensation_table(self.win.data or {}, interval, unit)
        self._fill_table()
        self._draw()

    def _fill_table(self):
        headers = ["No", "角度[°]", "CW偏差[\"]", "CCW偏差[\"]", "平均[\"]", self._unit_header()]
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(len(self._rows))
        for i, row in enumerate(self._rows):
            ccw = "—" if row["ccw"] is None else f'{row["ccw"]:.2f}'
            cells = [row["no"], f'{row["angle"]:g}', f'{row["cw"]:.2f}', ccw,
                     f'{row["mean"]:.2f}', row["units"]]
            for j, text in enumerate(cells):
                self.table.setItem(i, j, QtWidgets.QTableWidgetItem(str(text)))
        self.table.resizeColumnsToContents()

    def _draw(self):
        self.plot.clear()
        data = self.win.data or {}
        before = zeroed_wheel_series(data)      # 0°合わせをかけた補正前（補正後と同じ土台）
        for key, color in (("wheel_cw", "#1f77b4"), ("wheel_ccw", "#d62728")):
            t, m = before.get(key, ([], []))
            if t:
                self.plot.plot(
                    np.asarray(t, dtype=float), np.asarray(m, dtype=float),
                    pen=pg.mkPen(color, width=1, style=QtCore.Qt.DashLine),
                    name=f"{SERIES_LABELS[key]}（前）")
        for key, color in (("wheel_cw", "#1f77b4"), ("wheel_ccw", "#d62728")):
            corrected = apply_compensation(data, self._rows)
            if key in corrected:
                t, d = corrected[key]
                self.plot.plot(t, d, pen=pg.mkPen(color, width=2),
                               symbol="o", symbolSize=4,
                               name=f"{SERIES_LABELS[key]}（後）")

    def _export_rows(self):
        rows = []
        for row in self._rows:
            ccw = "" if row["ccw"] is None else f'{row["ccw"]:.2f}'
            rows.append([row["no"], f'{row["angle"]:g}', f'{row["cw"]:.2f}', ccw,
                         f'{row["mean"]:.2f}', row["units"]])
        return rows

    def export_csv(self):
        if not self._rows:
            self.win.statusBar().showMessage("補正表がありません（分割データが必要です）")
            return
        from datetime import datetime
        machine = self.win.e_machine.text().strip() or "pcorr"
        default = str(resolve_save_root(self.win.settings)
                      / f"{machine}_ピッチエラー補正_{datetime.now():%Y%m%d_%H%M}.csv")
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "CSVに保存", default, "CSVファイル (*.csv)")
        if not path:
            return
        headers = ["No", "角度[°]", "CW偏差[\"]", "CCW偏差[\"]", "平均[\"]", self._unit_header()]
        meta = [
            ["ピッチエラー補正表"],
            ["型式", self.win.e_model.text().strip()],
            ["機番", machine],
            ["補正間隔[°]", f"{self.sp_interval.value():g}"],
            ["補正単位[°]", f"{self.sp_unit.value():g}"],
            [],
            headers,
        ]
        try:
            report.write_table_csv(path, None, meta + self._export_rows())
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "CSV保存", f"失敗しました:\n{e}")
            return
        self.win.statusBar().showMessage(f"CSV保存: {path}")

    def _html(self, with_image):
        head = "".join(
            f"<th style='border:1px solid #999;padding:1px 6px;'>{h}</th>"
            for h in ["No", "角度[°]", "CW偏差[\"]", "CCW偏差[\"]", "平均[\"]", self._unit_header()])
        body = ""
        for row in self._rows:
            ccw = "—" if row["ccw"] is None else f'{row["ccw"]:.2f}'
            cells = [row["no"], f'{row["angle"]:g}', f'{row["cw"]:.2f}', ccw,
                     f'{row["mean"]:.2f}', row["units"]]
            body += "<tr>" + "".join(
                f"<td style='border:1px solid #999;padding:1px 6px;text-align:right;'>{c}</td>"
                for c in cells) + "</tr>"
        img = "<p><img src='pc.png' width='950'></p>" if with_image else ""
        meta = (f"型式 {self.win.e_model.text().strip()}／機番 "
                f"{self.win.e_machine.text().strip()}／補正間隔 {self.sp_interval.value():g}°"
                f"／補正単位 {self.sp_unit.value():g}°")
        return (f"<h3>ピッチエラー補正表（提出用）</h3><p>{meta}</p>{img}"
                f"<table style='font-size:8pt;' cellspacing='0'><tr>{head}</tr>{body}</table>")

    def print_table(self):
        if not self._rows:
            self.win.statusBar().showMessage("補正表がありません（分割データが必要です）")
            return
        from PySide6.QtPrintSupport import QPrintDialog, QPrinter
        printer = QPrinter(QPrinter.HighResolution)
        printer.setPageOrientation(QtGui.QPageLayout.Landscape)
        dialog = QPrintDialog(printer, self)
        dialog.setWindowTitle("ピッチエラー補正の印刷")
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return
        document = QtGui.QTextDocument()
        corrected = apply_compensation(self.win.data or {}, self._rows)
        image = self.win._render_series_plot(
            corrected, "ピッチエラー補正後（シミュレーション）")
        document.addResource(QtGui.QTextDocument.ImageResource,
                             QtCore.QUrl("pc.png"), image)
        document.setHtml(self._html(True))
        document.print_(printer)
        self.win.statusBar().showMessage("印刷しました")

    def open_fanuc_params(self):
        """この補正表からFANUCピッチエラー補正パラメータを生成するダイアログを開く。"""
        if not self._rows:
            self.win.statusBar().showMessage("補正表がありません（分割データが必要です）")
            return
        FanucPitchParamDialog(self, self._rows, self.sp_interval.value()).exec()

    def _close(self):
        if self.c_default.isChecked():
            self.win.settings["p_interval"] = int(round(self.sp_interval.value() * 1e4))
            self.win.settings["p_unit"] = self.sp_unit.value()
            try:
                save_settings(self.win.settings)
                self.win.statusBar().showMessage("補正間隔/単位を既定として保存しました")
            except Exception:
                pass
        self.accept()


class FanucPitchParamDialog(QtWidgets.QDialog):
    """補正表 → FANUC ピッチエラー補正パラメータ（No.3620〜＋補正点データ）を生成。

    実機に入る値なので、機種差を吸収できるよう軸・検出単位・倍率・回転/符号・データ
    先頭番号を画面で変えられる。実機の補正設定済みサンプルが来たら既定を合わせる。
    生成した .PRM は人が PWE=1・電源再投入に注意して取り込む（値の捏造はしない）。
    """

    def __init__(self, parent, rows, interval_deg):
        super().__init__(parent)
        self.parent_dlg = parent
        self.win = parent.win
        self._rows = rows
        self._interval = interval_deg
        self._params = None
        self.setWindowTitle("ピッチエラー補正パラメータ生成（FANUC／三菱メルダス）")
        fit_to_screen(self, 760, 640)
        layout = QtWidgets.QVBoxLayout(self)

        info = QtWidgets.QLabel(
            f"補正間隔 {interval_deg:g}° の補正表（{len(rows)}点）から、実機用の"
            "ピッチエラー補正パラメータを作ります。機種に合わせて下の値を調整してください。")
        info.setWordWrap(True)
        layout.addWidget(info)

        form = QtWidgets.QGridLayout()
        # 制御装置: FANUC＝累積（各点に前の点との差）／三菱メルダス＝単一（各点にその点の補正量。2026-12-14 ゆうさん確定）
        self.cmb_maker = QtWidgets.QComboBox()
        self.cmb_maker.addItems(["FANUC（累積）", "三菱メルダス（単一）"])
        self.cmb_maker.setCurrentIndex(1 if self.win.settings.get("pcorr_maker") == "meldas" else 0)
        self.cmb_axis_name = QtWidgets.QComboBox(); self.cmb_axis_name.addItems(meldas_pcorr.AXIS_NAMES)
        self.cmb_axis_name.setCurrentText(str(self.win.settings.get("pcorr_meldas_axis", "C")))
        self.sp_axis = QtWidgets.QSpinBox(); self.sp_axis.setRange(1, 8)
        self.sp_axis.setValue(int(self.win.settings.get("pcorr_axis", 4)))
        self.sp_detect = QtWidgets.QDoubleSpinBox(); self.sp_detect.setDecimals(5)
        self.sp_detect.setRange(0.00001, 1.0); self.sp_detect.setSuffix(" °")
        self.sp_detect.setValue(float(self.win.settings.get("pcorr_detect", 0.001)))
        self.sp_mag = QtWidgets.QSpinBox(); self.sp_mag.setRange(1, 100)
        self.sp_mag.setValue(int(self.win.settings.get("pcorr_mag", 1)))
        self.c_rotary = QtWidgets.QCheckBox("回転軸（1回転で閉じる）")
        # 回転は1回転で閉じる。傾斜は閉じない（一周しない）ので既定は外す（開くたびにモードで決める。2026-12-14）
        self.c_rotary.setChecked(not self.win.is_tilt())
        if self.win.is_tilt():   # 傾斜は直線軸型で決まり（利用者 2026-12-14）。変えられないようにする
            self.c_rotary.setEnabled(False)
            self.c_rotary.setToolTip("傾斜は直線軸型のピッチ誤差補正で作ります（1回転で閉じる扱いにしません）")
        self.sp_perrev = QtWidgets.QDoubleSpinBox(); self.sp_perrev.setRange(0.1, 3600.0)
        self.sp_perrev.setDecimals(3); self.sp_perrev.setSuffix(" °")
        self.sp_perrev.setValue(float(self.win.settings.get("pcorr_perrev", 360.0)))
        self.cmb_sign = QtWidgets.QComboBox(); self.cmb_sign.addItems(["+（標準）", "−（反転）"])
        self.sp_base = QtWidgets.QSpinBox(); self.sp_base.setRange(0, 99999)
        self.sp_base_fanuc = int(self.win.settings.get("pcorr_start_no", 0))        # FANUC: 補正点の先頭番号 0〜1535（決め打ちしない）
        self.sp_base_meldas = int(self.win.settings.get("pcorr_meldas_base", 4101))
        self.sp_base.setValue(self.sp_base_fanuc)
        r = 0
        for label, w in (("制御装置", self.cmb_maker), ("補正軸 A（FANUC）", self.sp_axis),
                         ("補正軸名（三菱）", self.cmb_axis_name), ("検出単位", self.sp_detect),
                         ("補正倍率", self.sp_mag), ("", self.c_rotary),
                         ("1回転あたり", self.sp_perrev), ("補正値の符号", self.cmb_sign),
                         ("補正点の先頭番号（FANUCは0〜1535）", self.sp_base)):
            if label:
                form.addWidget(QtWidgets.QLabel(label), r // 2, (r % 2) * 2)
            form.addWidget(w, r // 2, (r % 2) * 2 + 1)
            r += 1
        layout.addLayout(form)
        for w in (self.sp_axis, self.sp_detect, self.sp_mag, self.sp_perrev, self.sp_base):
            w.valueChanged.connect(self.recompute)
        self.c_rotary.toggled.connect(self.recompute)
        self.cmb_sign.currentIndexChanged.connect(self.recompute)
        self.cmb_axis_name.currentIndexChanged.connect(self.recompute)
        self.cmb_maker.currentIndexChanged.connect(self._maker_changed)

        self.table = QtWidgets.QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            ["補正点番号", "角度[°]", "絶対補正[検出単位]", "増分[検出単位]"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(QtWidgets.QTableWidget.NoEditTriggers)
        layout.addWidget(self.table, 2)

        self.preview = QtWidgets.QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setStyleSheet("font-family: monospace;")
        layout.addWidget(self.preview, 2)
        self.notes = QtWidgets.QLabel(""); self.notes.setWordWrap(True)
        self.notes.setStyleSheet("color:#b45309;")
        layout.addWidget(self.notes)

        row = QtWidgets.QHBoxLayout()
        self.b_save = b_save = QtWidgets.QPushButton(".PRMで保存")
        b_default = QtWidgets.QPushButton("この設定を既定にする")
        b_print = QtWidgets.QPushButton("客先に渡す表を印刷")
        b_print.setToolTip("客先の制御装置には書かないので、要るパラメータと補正点ごとの補正量を表にしてA4で印刷します")
        b_xlsx = QtWidgets.QPushButton("客先に渡す表（Excel）")
        b_print.clicked.connect(self.print_sheet)
        b_xlsx.clicked.connect(self.save_sheet_xlsx)
        b_close = QtWidgets.QPushButton("閉じる")
        b_save.clicked.connect(self.save_prm)
        b_default.clicked.connect(self.save_defaults)
        b_close.clicked.connect(self.accept)
        row.addStretch(1)
        row.addWidget(b_default)
        row.addWidget(b_print)
        row.addWidget(b_xlsx)
        row.addWidget(b_save)
        row.addWidget(b_close)
        layout.addLayout(row)

        self._maker_changed()

    def is_meldas(self):
        return self.cmb_maker.currentIndex() == 1

    def _maker_changed(self, *args):
        """制御装置を切り替える。データ先頭番号は制御装置ごとに別々に覚える（FANUC は機械の空きから／三菱 4101）。"""
        m = self.is_meldas()
        if getattr(self, "_was_meldas", None) is not None and self._was_meldas != m:
            if self._was_meldas:
                self.sp_base_meldas = self.sp_base.value()
            else:
                self.sp_base_fanuc = self.sp_base.value()
        self._was_meldas = m
        self.sp_base.blockSignals(True)
        self.sp_base.setRange(0, 99999 if m else 1535)       # FANUC の補正点番号は 0〜1535
        self.sp_base.setValue(self.sp_base_meldas if m else self.sp_base_fanuc)
        self.sp_base.blockSignals(False)
        self.sp_axis.setEnabled(not m)
        self.cmb_axis_name.setEnabled(m)
        self.sp_mag.setToolTip("三菱は #4006（補正量の倍率）。1なら出力単位のまま" if m else "")
        self.table.setHorizontalHeaderLabels(
            ["補正データ番号", "角度[°]", "補正量(単一)", ""] if m
            else ["補正点番号", "角度[°]", "絶対補正[検出単位]", "増分[検出単位]"])
        self.b_save.setText("CSVで保存" if m else ".PRMで保存")
        self.recompute()

    def _build_meldas(self):
        return meldas_pcorr.build_pitch_params(
            self._rows, axis_name=self.cmb_axis_name.currentText(), interval_deg=self._interval,
            detect_unit_deg=self.sp_detect.value(), scale=self.sp_mag.value(),
            rotary=self.c_rotary.isChecked(), per_rev_deg=self.sp_perrev.value(),
            sign=1 if self.cmb_sign.currentIndex() == 0 else -1,
            data_base=self.sp_base.value())

    def _build(self):
        if self.is_meldas():
            return self._build_meldas()
        return fanuc_pcorr.build_pitch_params(
            self._rows, axis=self.sp_axis.value(), interval_deg=self._interval,
            detect_unit_deg=self.sp_detect.value(), magnification=self.sp_mag.value(),
            rotary=self.c_rotary.isChecked(), per_rev_deg=self.sp_perrev.value(),
            sign=1 if self.cmb_sign.currentIndex() == 0 else -1,
            start_no=self.sp_base.value())

    def recompute(self, *args):
        self.sp_perrev.setEnabled(self.c_rotary.isChecked())
        self._params = self._build()
        if self.is_meldas():
            pts = self._params["data"]
            self.table.setRowCount(len(pts))
            for i, (no, ang, val) in enumerate(pts):
                for j, text in enumerate((str(no), f"{ang:g}", str(val), "")):
                    self.table.setItem(i, j, QtWidgets.QTableWidgetItem(text))
            self.preview.setPlainText(meldas_pcorr.to_csv_text(self._params, newline="\n"))
        else:
            pts = self._params["points"]
            self.table.setRowCount(len(pts))
            for i, (no, ang, cum, incr) in enumerate(pts):
                for j, text in enumerate((str(no), f"{ang:g}", str(cum), f"{incr:+d}")):
                    self.table.setItem(i, j, QtWidgets.QTableWidgetItem(text))
            self.preview.setPlainText(fanuc_pcorr.to_prm_text(self._params, newline="\n"))
        self.table.resizeColumnsToContents()
        self.notes.setText("　".join(self._params.get("notes", [])))

    def save_defaults(self):
        self.win.settings["pcorr_axis"] = self.sp_axis.value()
        self.win.settings["pcorr_detect"] = self.sp_detect.value()
        self.win.settings["pcorr_mag"] = self.sp_mag.value()
        self.win.settings["pcorr_perrev"] = self.sp_perrev.value()
        if self.is_meldas():
            self.sp_base_meldas = self.sp_base.value()
        else:
            self.sp_base_fanuc = self.sp_base.value()
        self.win.settings["pcorr_start_no"] = self.sp_base_fanuc
        self.win.settings["pcorr_meldas_base"] = self.sp_base_meldas
        self.win.settings["pcorr_maker"] = "meldas" if self.is_meldas() else "fanuc"
        self.win.settings["pcorr_meldas_axis"] = self.cmb_axis_name.currentText()
        try:
            save_settings(self.win.settings)
            self.win.statusBar().showMessage("ピッチエラー補正の生成設定を既定として保存しました")
        except Exception:
            pass

    def save_prm(self):
        if not self._params or not self._params.get("data"):
            self.win.statusBar().showMessage("生成できる補正データがありません")
            return
        machine = self.win.e_machine.text().strip() or "pcorr"
        if self.is_meldas():
            return self._save_meldas(machine)
        ext = str(self.win.settings.get("param_out_ext") or ".DAT")
        default = str(resolve_save_root(self.win.settings)
                      / f"{machine}_ピッチ補正{ext}")
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "FANUCパラメータで保存", default,
            "FANUC (*.DAT *.PRM *.prm)")
        if not path:
            return
        try:
            # 実機が自分で出力するファイルと同じ区切り（既定 LF CR CR）で書く。
            # PCの改行のままだと制御装置が読み込めない（実機で確認）
            text = fanuc_pcorr.to_prm_text(self._params, newline="\n")
            eob = self.win.settings.get("nc_eob") or fanuc.DEFAULT_EOB
            Path(path).write_bytes(fanuc_param.prm_bytes(text, eob))
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "保存", f"失敗しました:\n{e}")
            return
        self.win.statusBar().showMessage(f"FANUCピッチエラー補正パラメータを保存しました: {path}")

    def _sheet(self):
        """客先に渡す表の中身（画面の値のまま）。(sheet_data, meta)"""
        if not self._params or not self._params.get("data"):
            return None, None
        m = self.is_meldas()
        sd = pcorr_sheet.sheet_data(self._params, "meldas" if m else "fanuc",
                                    rotary=self.c_rotary.isChecked(), interval_deg=self._interval)
        meta = [("型式", self.win.e_model.text().strip()),
                ("機番", data_type.shown_machine(self.win.e_machine.text())),
                ("制御装置", "三菱メルダス" if m else "FANUC"),
                ("補正軸", self.cmb_axis_name.currentText() if m else f"{self.sp_axis.value()}軸目")]
        return sd, meta

    def print_sheet(self):
        """A4に印刷。点が多くて縦に収まらないときだけ横向き（向きは表の行数で決め、画面にも出す）。"""
        sd, meta = self._sheet()
        if not sd:
            self.win.statusBar().showMessage("生成できる補正データがありません")
            return
        from PySide6.QtPrintSupport import QPrinter, QPrintDialog
        # 補正後のグラフ（ピッチエラー補正を入れた後の見込み＝測った値から補正量を引いたもの）を付けるかは人が選ぶ
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle("何を印刷しますか")
        box.setText("ピッチエラー補正を入れた後のグラフ（見込み）も印刷しますか？")
        b_both = box.addButton("表とグラフ（グラフは次のページ）", QtWidgets.QMessageBox.AcceptRole)
        b_tbl = box.addButton("表だけ", QtWidgets.QMessageBox.AcceptRole)
        b_gr = box.addButton("グラフだけ", QtWidgets.QMessageBox.AcceptRole)
        box.addButton("やめる", QtWidgets.QMessageBox.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked not in (b_both, b_tbl, b_gr):
            return
        want_table = clicked in (b_both, b_tbl)
        want_graph = clicked in (b_both, b_gr)
        printer = QPrinter(QPrinter.HighResolution)
        printer.setPageSize(QtGui.QPageSize(QtGui.QPageSize.A4))
        land = pcorr_sheet.orientation(len(sd["rows"])) == "landscape" if want_table else True
        printer.setPageOrientation(QtGui.QPageLayout.Landscape if land else QtGui.QPageLayout.Portrait)
        dialog = QPrintDialog(printer, self)
        dialog.setWindowTitle(f"客先に渡す表の印刷（A4・{'横' if land else '縦'}向き）")
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return
        doc = QtGui.QTextDocument()
        html_text = pcorr_sheet.build_html(sd, meta) if want_table else \
            f"<h3>{sd['title']}　補正後のグラフ</h3><p>" + "／".join(f"{k} {v}" for k, v in meta) + "</p>"
        if want_graph:
            corrected = apply_compensation(self.win.data or {}, self.parent_dlg._rows)
            image = self.win._render_series_plot(corrected, "ピッチエラー補正後（見込み）")
            doc.addResource(QtGui.QTextDocument.ImageResource, QtCore.QUrl("pcg.png"), image)
            w = 950 if land else 640
            brk = " style='page-break-before:always;'" if want_table else ""
            html_text += (f"<div{brk}><h3>ピッチエラー補正後のグラフ（見込み）</h3>"
                          "<p style='font-size:9pt;'>測った偏差から補正表の補正量を引いた見込みです（補正点の間は直線補間）。</p>"
                          f"<p><img src='pcg.png' width='{w}'></p></div>")
        doc.setHtml(html_text)
        doc.print_(printer)
        self.win.statusBar().showMessage(f"印刷しました（A4・{'横' if land else '縦'}向き）")

    def save_sheet_xlsx(self):
        sd, meta = self._sheet()
        if not sd:
            self.win.statusBar().showMessage("生成できる補正データがありません")
            return
        machine = self.win.e_machine.text().strip() or "pcorr"
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "客先に渡す表をExcelで保存",
            str(resolve_save_root(self.win.settings) / f"{machine}_ピッチ補正表.xlsx"), "Excelブック (*.xlsx)")
        if not path:
            return
        try:
            excel_export.write_xlsx(path, pcorr_sheet.xlsx_sheets(sd, meta))
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "保存", f"失敗しました:\n{e}")
            return
        self.win.statusBar().showMessage(f"保存しました: {path}")

    def _save_meldas(self, machine):
        """三菱メルダス用: 設定値(#4000〜#4007)と補正データ(単一)をCSVで保存。取込の書式は未確認なので人が見て入れる。"""
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "三菱メルダス用の補正表をCSVで保存",
            str(resolve_save_root(self.win.settings) / f"{machine}_ピッチ補正_三菱.csv"),
            "CSVファイル (*.csv)")
        if not path:
            return
        header = [["三菱メルダス ピッチ誤差補正（単一＝各点にその点の補正量）"],
                  ["型式", self.win.e_model.text().strip()], ["機番", machine],
                  ["補正間隔[°]", f"{self._interval:g}"]]
        try:
            Path(path).write_bytes(
                meldas_pcorr.to_csv_text(self._params, header=header).encode("utf-8-sig"))
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "保存", f"失敗しました:\n{e}")
            return
        self.win.statusBar().showMessage(f"三菱メルダス用ピッチ補正CSVを保存しました: {path}")


class BatchProgramDialog(QtWidgets.QDialog):
    """型式ごとの測定プログラムをまとめて作る。

    測定条件が型式で決まっているので、型式を選べばプログラムは一意に決まる。
    メモリカードのサブフォルダを開けない制御装置があるため、
    「型式ごとのフォルダ」と「1つのフォルダに平置き」を選べるようにしてある。
    """

    def __init__(self, parent, settings):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("型式ごとに測定プログラムを一括作成")
        v = QtWidgets.QVBoxLayout(self)
        intro = QtWidgets.QLabel(
            "測定条件マスタの型式ぶんの測定プログラムをまとめて作ります。"
            "刻みが登録されていない型式は作らず、理由を一覧に出します。")
        intro.setWordWrap(True)      # 折り返さないと文字を大きくしたとき横に伸びる
        v.addWidget(intro)
        self._wrap_labels_later = True

        form = QtWidgets.QFormLayout()
        self.e_out = QtWidgets.QLineEdit(str(settings.get("param_out_folder", "")))
        self.e_out.setPlaceholderText(r"出力先（カード E:\ や 共有 \\server\NC）")
        form.addRow("出力先", self._browse_row(self.e_out))
        self.cmb_layout = QtWidgets.QComboBox()
        for label, value in batch_build.LAYOUTS:
            self.cmb_layout.addItem(label, value)
        self.cmb_layout.setToolTip(
            "メモリカードのサブフォルダを開けない制御装置があります。\n"
            "見えないときは「1つのフォルダに並べる」を選んでください")
        form.addRow("並べ方", self.cmb_layout)
        self.e_filter = QtWidgets.QLineEdit()
        self.e_filter.setPlaceholderText("空＝全型式。例 RTH と入れると RTH… だけ")
        form.addRow("型式で絞る", self.e_filter)
        self.c_over = QtWidgets.QCheckBox("既にあるファイルも上書きする")
        form.addRow("", self.c_over)
        v.addLayout(form)

        self.table = QtWidgets.QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(("型式", "クローズ", "結果", "出力先/理由"))
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        v.addWidget(self.table, 1)
        self.lbl = QtWidgets.QLabel()
        v.addWidget(self.lbl)

        row = QtWidgets.QHBoxLayout()
        b_run = QtWidgets.QPushButton("作成")
        b_run.setObjectName("primary")
        b_run.clicked.connect(self.run)
        b_close = QtWidgets.QPushButton("閉じる")
        b_close.clicked.connect(self.accept)
        row.addWidget(b_run)
        row.addStretch(1)
        row.addWidget(b_close)
        v.addLayout(row)

        screen = self.screen() or QtWidgets.QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else QtCore.QRect(0, 0, 1280, 800)
        self.resize(min(960, avail.width() - 80), min(620, avail.height() - 80))

    def _browse_row(self, line):
        w = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(line, 1)
        b = QtWidgets.QPushButton("参照...")

        def pick():
            d = QtWidgets.QFileDialog.getExistingDirectory(self, "出力先", line.text())
            if d:
                line.setText(d)
        b.clicked.connect(pick)
        h.addWidget(b)
        return w

    def _entries(self):
        path = str(self.settings.get("conditions_csv") or r"マスタ/測定条件.csv")
        if not Path(path).is_absolute():
            path = str(app_dir() / path)
        conds = load_conditions(path)
        want = self.e_filter.text().strip().upper()
        out = [c for c in conds.values()
               if not want or want in str(c.get("model", "")).upper()]
        return sorted(out, key=lambda c: (str(c.get("model", "")),
                                          str(c.get("close", ""))))

    def run(self):
        out = self.e_out.text().strip()
        if not out or not Path(out).is_dir():
            QtWidgets.QMessageBox.warning(
                self, "一括作成", "出力先フォルダを指定してください（存在する場所）")
            return
        entries = self._entries()
        if not entries:
            QtWidgets.QMessageBox.information(self, "一括作成", "対象の型式がありません")
            return
        # いちばん数を作る画面なので、カードの空き・ファイル数をここでも見る
        # （書けても制御装置の画面に出てこないことがある）
        note, warns = param_build.folder_status(out, need=len(entries) * 8 * 1024)
        axis = str(self.settings.get("fanuc_axis") or "Z").upper()
        head = (f"{len(entries)}型式ぶんの測定プログラムを作ります。\n出力先: {out}\n"
                f"⚠ 動かす軸: {axis}軸（設定の軸です。全部の型式が同じ軸になります）。製品ごとの軸は見ていません。\n"
                "　機械に入れる前に、その製品の軸と同じか確かめてください（違う軸が回るとケガをします）。\n"
                + (note + "\n" if note else "")
                + ("\n⚠ " + "\n⚠ ".join(warns) + "\n" if warns else "")
                + "よろしいですか？")
        if QtWidgets.QMessageBox.question(
                self, "一括作成", head,
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                QtWidgets.QMessageBox.No) != QtWidgets.QMessageBox.Yes:
            return
        cfg = FanucConfig.from_settings(self.settings)
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            rep = batch_build.batch_programs(
                entries, cfg, out,
                layout=self.cmb_layout.currentData() or "folder",
                ext=str(self.settings.get("nc_out_ext", ".NC")),
                eob=self.settings.get("nc_eob"),
                overwrite=self.c_over.isChecked())
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QMessageBox.warning(self, "一括作成", f"失敗しました:\n{e}")
            return
        QtWidgets.QApplication.restoreOverrideCursor()
        self.table.setRowCount(len(rep))
        for r, (model, close, state, where) in enumerate(rep):
            for c, text in enumerate((model, close, state, where)):
                item = QtWidgets.QTableWidgetItem(str(text))
                if state == "作れない":
                    item.setBackground(QtGui.QColor("#fee2e2"))
                elif state == "作成":
                    item.setBackground(QtGui.QColor("#dcfce7"))
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()
        axis = str(self.settings.get("fanuc_axis") or "Z").upper()
        self.lbl.setText(batch_build.summarize(rep) + f"　／　動かす軸: {axis}軸（設定の軸です。製品の軸と同じか、入れる前に確かめてください）")


class GraphZoomDialog(QtWidgets.QDialog):
    """グラフを画面いっぱいに拡大表示する（現在の表示データを大きく描く）。"""

    def __init__(self, win):
        super().__init__(win)
        self.setWindowTitle("グラフ拡大")
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)

        def style_plot(plot, title):
            # 凡例はグラフの中に置くと線に被る（2026-12-05 拡大で被った）。グラフの上の色つきラベルで出す
            plot.setTitle(title)
            plot.showGrid(x=True, y=True, alpha=0.3)
            plot.setLabel("bottom", "指令角度", units="°")
            plot.setLabel("left", "偏差", units='"')
            for axis in ("left", "bottom"):
                plot.getAxis(axis).enableAutoSIPrefix(False)

        self.win = win
        self.kind = "repeat" if win.view_kind == "repeat" else "series"
        self._marks = []
        self._curves = {}
        self._rep_curves = {}
        self._zoomed = set()                       # 利用者が手で拡大・移動したグラフ（縦軸を勝手に動かさない）
        if self.kind == "repeat":
            plot = pg.PlotWidget()
            style_plot(plot, "再現性（ブロックごとのばらつき）")
            for k in ("cw", "ccw"):
                self._rep_curves[k] = plot.plot([], [], pen=None, symbol="o", symbolBrush=REP_COLORS[k],
                                                symbolSize=8, name=k.upper())
            leg = _legend_label()
            leg.setText(_legend_html([("CW", REP_COLORS["cw"]), ("CCW", REP_COLORS["ccw"])]))
            layout.addWidget(_plot_box(leg, plot), 1)
            self.wheel = self.worm = self.rp = None
        else:
            self.wheel = wheel = pg.PlotWidget()
            self.worm = worm = pg.PlotWidget()
            style_plot(wheel, "ホイール")
            style_plot(worm, "ウォーム")
            for key, st in CURVE_STYLES.items():
                target = wheel if key.startswith("wheel") else worm
                self._curves[key] = target.plot([], [], name=SERIES_LABELS.get(key, key), **st)
            colors = {"wheel_cw": "#1f77b4", "wheel_ccw": "#d62728",
                      "worm_cw": "#2ca02c", "worm_ccw": "#ff7f0e"}
            leg_wheel, leg_worm = _legend_label(), _legend_label()
            leg_wheel.setText(_legend_html([(SERIES_LABELS[k], colors[k]) for k in ("wheel_cw", "wheel_ccw")]))
            leg_worm.setText(_legend_html([(SERIES_LABELS[k], colors[k]) for k in ("worm_cw", "worm_ccw")]))
            row = QtWidgets.QHBoxLayout()
            row.addWidget(_plot_box(leg_wheel, wheel), 7)
            self.worm_box = _plot_box(leg_worm, worm)
            row.addWidget(self.worm_box, 3)
            self.rp = pg.PlotWidget()
            style_plot(self.rp, "再現")
            for k in ("cw", "ccw"):
                self._rep_curves[k] = self.rp.plot([], [], pen=None, symbol=("o" if k == "cw" else "t"),
                                                   symbolBrush=REP_COLORS[k], symbolSize=8)
            leg_rep = _legend_label()
            leg_rep.setText(_legend_html([("再現 CW", REP_COLORS["cw"]), ("再現 CCW", REP_COLORS["ccw"])]))
            self.rep_box = _plot_box(leg_rep, self.rp)
            row.addWidget(self.rep_box, 3)
            layout.addLayout(row, 1)
            for pl in (wheel, worm):
                pl.getViewBox().sigRangeChangedManually.connect(lambda *_a, _p=pl: self._zoomed.add(_p))
        self.refresh()

        bottom = QtWidgets.QHBoxLayout()
        bottom.addStretch(1)
        b_close = QtWidgets.QPushButton("閉じる")
        b_close.clicked.connect(self.accept)
        bottom.addWidget(b_close)
        layout.addLayout(bottom)

    def refresh(self):
        """今の読みで描き直す。測っている間は読みのたびに呼ばれる（2026-12-05 利用者: 拡大もその場で）。"""
        win = self.win
        if ("repeat" if win.view_kind == "repeat" else "series") != self.kind:
            return                                 # 測り方が変わった（開き直せば新しい形で出る）
        if self.kind == "repeat":
            pts = rep_scatter_xy(win.rep_points, win.rep_data)
            for k, c in self._rep_curves.items():
                c.setData(*pts[k])
            return
        devs = win.display_series_devs() or {}
        for it in self._marks:
            try:
                it.getViewBox().removeItem(it) if it.getViewBox() else None
            except Exception:
                pass
        self._marks = []
        for key, c in self._curves.items():
            ser = devs.get(key)
            if ser and ser[0]:
                c.setData(ser[0], ser[1])
                self._marks += mark_adjacent_peak(self.wheel if key.startswith("wheel") else self.worm,
                                                  ser[0], ser[1])          # 隣接最大の位置を表示
            else:
                c.setData([], [])
        self.worm_box.setVisible(not win.is_tilt() or any(devs.get(k) and devs[k][0]
                                                          for k in ("worm_cw", "worm_ccw")))
        # 回転はホイールとウォームの縦軸を同じ数字に・傾斜はそれぞれ（graph_y_ranges）
        for pl, yr in zip((self.wheel, self.worm), graph_y_ranges(devs, win.is_tilt())):
            if yr and pl not in self._zoomed:
                pl.setYRange(yr[0], yr[1], padding=0)
        show_rep = win.view_kind == "combined" and win.has_repeat_data()
        self.rep_box.setVisible(show_rep)
        if show_rep:
            pts = rep_scatter_xy(win.rep_points, win.rep_data)
            for k, c in self._rep_curves.items():
                c.setData(*pts[k])


class Iso230Dialog(QtWidgets.QDialog):
    """JIS B 6190-2（ISO 230-2）の位置決め精度評価を表示する（読み取り専用）。

    再現性測定のデータから A（双方向位置決め精度）/ R（繰返し性）/ E / M / B を
    計算して一覧にする。既存の再現性の数値・保存・.RS出力には影響しない追加表示。
    """

    def __init__(self, win, stats, meta=None):
        super().__init__(win)
        self.setWindowTitle("JIS B 6190-2（ISO 230-2）評価")
        fit_to_screen(self, 760, 560)
        self._stats = stats
        self._meta = meta or {}
        v = QtWidgets.QVBoxLayout(self)

        intro = QtWidgets.QLabel(
            "再現性測定の読みを JIS B 6190-2（ISO 230-2）の式で評価した結果です。"
            "検査成績書・お客様への提出値に使えます（↑=CW、↓=CCW、単位は秒[\"]）。")
        intro.setWordWrap(True)
        intro.setStyleSheet("background:#eff6ff; color:#1e40af; border:1px solid #bfdbfe;"
                            "border-radius:4px; padding:6px;")
        v.addWidget(intro)

        # 軸まとめ（A/R/E/M/B）
        rows = iso230.axis_rows(stats)
        t1 = QtWidgets.QTableWidget(len(rows), 2)
        t1.setHorizontalHeaderLabels(["項目", "値"])
        t1.verticalHeader().setVisible(False)
        t1.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        for i, (label, val) in enumerate(rows):
            it0 = QtWidgets.QTableWidgetItem(label)
            it1 = QtWidgets.QTableWidgetItem(val)
            if i in (0, 3):                       # A と R は主要値なので太字
                f = it0.font(); f.setBold(True)
                it0.setFont(f); it1.setFont(f)
            t1.setItem(i, 0, it0); t1.setItem(i, 1, it1)
        t1.resizeColumnsToContents()
        t1.horizontalHeader().setStretchLastSection(True)
        v.addWidget(t1, 2)

        # 位置別（x̄i↑/2si↑/Bi/Ri）
        headers = ["角度", "n↑", "x̄i↑", "2si↑", "n↓", "x̄i↓", "2si↓", "Bi", "Ri"]
        prow = iso230.position_rows(stats)
        t2 = QtWidgets.QTableWidget(len(prow), len(headers))
        t2.setHorizontalHeaderLabels(headers)
        t2.verticalHeader().setVisible(False)
        t2.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        for i, row in enumerate(prow):
            for j, text in enumerate(row):
                t2.setItem(i, j, QtWidgets.QTableWidgetItem(text))
        t2.resizeColumnsToContents()
        v.addWidget(t2, 3)

        notes = QtWidgets.QLabel("\n".join(f"※ {n}" for n in stats["notes"]))
        notes.setWordWrap(True)
        notes.setStyleSheet("color:#64748b;")
        v.addWidget(notes)

        bottom = QtWidgets.QHBoxLayout()
        b_csv = QtWidgets.QPushButton("CSVで保存…")
        b_csv.setToolTip("この評価表をCSVに保存します（Excelで開いて成績書に貼れます）")
        b_csv.clicked.connect(self._save_csv)
        bottom.addWidget(b_csv)
        bottom.addStretch(1)
        b_close = QtWidgets.QPushButton("閉じる")
        b_close.clicked.connect(self.accept)
        bottom.addWidget(b_close)
        v.addLayout(bottom)

    def _save_csv(self):
        name = "JIS評価"
        if self._meta.get("機番"):
            name = f"{self._meta['機番']}_JIS評価"
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "JIS評価をCSVで保存", f"{name}.csv", "CSV (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", encoding="cp932", errors="replace", newline="") as f:
                f.write(iso230.to_csv_text(self._stats, self._meta))
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "保存", f"保存に失敗しました:\n{e}")
            return
        self.parent().statusBar().showMessage(f"JIS評価を保存しました: {path}")


class HelpDialog(QtWidgets.QDialog):
    """アプリ全体＋新機能の詳細ヘルプ（左に見出し一覧・右に本文）。"""

    def __init__(self, parent=None, start_title=None):
        super().__init__(parent)
        self.setWindowTitle("詳細ヘルプ")
        fit_to_screen(self, 1180, 640)          # 操作説明の写真が読める大きさ（2026-12-09。画面より大きければ画面に合わせる）
        layout = QtWidgets.QVBoxLayout(self)

        split = QtWidgets.QHBoxLayout()
        self.list = QtWidgets.QListWidget()
        self.list.setMaximumWidth(240)
        self.body = QtWidgets.QTextBrowser()
        self.body.setOpenExternalLinks(False)
        # ヘルプ本文中の <img src="xxx.png"> を nd287_app/help_images から解決する
        self.body.setSearchPaths([str(Path(__file__).resolve().parent / "help_images")])
        for title, _ in help_text.HELP_SECTIONS:
            self.list.addItem(title)
        self.list.currentRowChanged.connect(self._show_row)
        split.addWidget(self.list)
        split.addWidget(self.body, 1)
        layout.addLayout(split, 1)

        bottom = QtWidgets.QHBoxLayout()
        bottom.addStretch(1)
        b_close = QtWidgets.QPushButton("閉じる")
        b_close.clicked.connect(self.accept)
        bottom.addWidget(b_close)
        layout.addLayout(bottom)

        start = 0
        if start_title:
            for i, (title, _) in enumerate(help_text.HELP_SECTIONS):
                if start_title in title:
                    start = i
                    break
        self.list.setCurrentRow(start)

    def _show_row(self, row):
        if 0 <= row < len(help_text.HELP_SECTIONS):
            self.body.setHtml(help_text.HELP_SECTIONS[row][1])


class AlarmHelpDialog(QtWidgets.QDialog):
    """FANUCアラームを番号/キーワードで検索し、意味と対処の目安を表示する。"""

    def __init__(self, parent, settings, machine_alarms=None):
        """machine_alarms: 呼んだ側がもう機械から読んでいるアラーム（あれば、それを出す。
        「機械から読む」は使わない＝同じ機械に2本つながない）。"""
        super().__init__(parent)
        self.setWindowTitle("FANUCアラーム検索")
        fit_to_screen(self, 820, 600)
        csv_path = settings.get("fanuc_alarm_csv") if settings else None
        if csv_path and not Path(csv_path).is_absolute():
            csv_path = str(app_dir() / csv_path)
        self.alarms = fanuc_alarms.load_alarms(csv_path)

        self._settings = settings or {}

        layout = QtWidgets.QVBoxLayout(self)
        note = QtWidgets.QLabel(fanuc_alarms.DISCLAIMER)
        note.setWordWrap(True)
        note.setStyleSheet("color:#b45309;")  # 注意喚起のアンバー
        layout.addWidget(note)

        search_row = QtWidgets.QHBoxLayout()
        search_row.addWidget(QtWidgets.QLabel("検索"))
        self.e_query = QtWidgets.QLineEdit()
        self.e_query.setPlaceholderText("例: 510 / OT / オーバートラベル / 100 / 電池 / 通信")
        self.e_query.textChanged.connect(self._refilter)
        search_row.addWidget(self.e_query, 1)
        self.lbl_count = QtWidgets.QLabel("")
        search_row.addWidget(self.lbl_count)
        layout.addLayout(search_row)

        machine_row = QtWidgets.QHBoxLayout()        # 機械から読む（読むだけ。つないで読んで、すぐ切る）
        self.b_machine = QtWidgets.QPushButton("機械から読む")
        self.b_machine.clicked.connect(self._read_from_machine)
        machine_row.addWidget(self.b_machine)
        self.lbl_machine = QtWidgets.QLabel("")
        self.lbl_machine.setWordWrap(True)
        machine_row.addWidget(self.lbl_machine, 1)
        layout.addLayout(machine_row)
        self._read_res = None
        self._read_timer = QtCore.QTimer(self)
        self._read_timer.setInterval(100)
        self._read_timer.timeout.connect(self._read_poll)

        split = QtWidgets.QHBoxLayout()
        self.list = QtWidgets.QListWidget()
        self.list.setMaximumWidth(280)
        self.list.currentRowChanged.connect(self._show_row)
        self.body = QtWidgets.QTextBrowser()
        split.addWidget(self.list)
        split.addWidget(self.body, 1)
        layout.addLayout(split, 1)

        bottom = QtWidgets.QHBoxLayout()
        bottom.addStretch(1)
        b_close = QtWidgets.QPushButton("閉じる")
        b_close.clicked.connect(self.accept)
        bottom.addWidget(b_close)
        layout.addLayout(bottom)

        self._results = []
        self._refilter()
        if machine_alarms is not None:
            self._alarms_given = True
            self.b_machine.setVisible(False)
            self.b_machine.setEnabled(False)
            self._show_machine_alarms(machine_alarms)

    # --- 機械から読む（読むだけ。アラームは消さない） -----------------------------

    _alarms_given = False
    _client_factory = None          # 試験用。None のとき focas_client.make_client を使う

    def _read_from_machine(self):
        if self._alarms_given:                        # 呼んだ側が読み済み: 2本目の接続は作らない
            return
        host = str(self._settings.get("focas_host") or "").strip()
        if not host:
            self.lbl_machine.setText("機械の IP アドレスが設定にありません（ツール →「機械と直接つなぐ（FOCAS）」で入れてください）")
            return
        if self._read_timer.isActive():
            return
        settings = dict(self._settings)
        try:
            port = int(settings.get("focas_port") or 8193)
        except (TypeError, ValueError):
            port = 8193
        self.b_machine.setEnabled(False)
        self.lbl_machine.setText("機械から読んでいます…")
        self._read_res = None

        def work():
            client = None
            try:
                if self._client_factory is not None:
                    client = self._client_factory(settings)
                else:
                    client = focas_client.make_client(settings, log_path=str(app_dir() / "focas_helper.log"))
                client.call("connect", {"host": host, "port": port,
                                        "timeout": focas_client.connect_timeout(settings),
                                        "families": dict(settings.get("focas_families") or {})})
                res = client.call("alarms")
                self._read_res = ("ok", list((res or {}).get("alarms") or []))
            except Exception as e:
                if isinstance(e, focas_client.FocasError) and str(e):
                    msg = str(e)
                else:                                    # 英語の文だけを出さない
                    msg = f"機械と通信できませんでした（{e.__class__.__name__}）"
                self._read_res = ("err", msg)
            finally:
                if client is not None:                    # 読んだら必ず切る（つないだままにしない）
                    if getattr(client, "alive", True):    # 時間切れで止めたあとは、呼ばない（helper を起こし直さない）
                        try:
                            client.call("disconnect")
                        except Exception:
                            pass
                    try:
                        client.close()
                    except Exception:
                        pass

        threading.Thread(target=work, daemon=True).start()
        self._read_timer.start()

    def _read_poll(self):
        if self._read_res is None:
            return
        self._read_timer.stop()
        kind, val = self._read_res
        self.b_machine.setEnabled(True)
        if kind == "err":
            self.lbl_machine.setText(f"読めませんでした: {val}")
            return
        self._show_machine_alarms(val)

    def _show_machine_alarms(self, items):
        """読んだアラームを、一覧の先頭に出す（番号がぴったり同じものを先。一覧に無いものは機械の文字を出す）。"""
        import html
        from . import alarm_watch
        allowed = focas_ops.allowed_codes(self._settings)
        rows = []
        for a in alarm_watch.normalize(items):
            axis = f"（軸 {html.escape(str(a['axis']))}）" if a.get("axis") else ""
            if alarm_watch.is_normal(a, allowed):
                rows.append(dict(code=a["code"], group="機械から読んだ", title=alarm_watch.NORMAL_NOTE,
                                 cause=f"機械の表示: {html.escape(a['text'])}{axis}", remedy="何もしなくてかまいません。"))
                continue
            res = alarm_watch.lookup(self.alarms, a["code"], a["text"])
            mt = f"機械の表示: {html.escape(a['text'])}{axis}"
            if res["known"]:
                x = dict(res["exact"][0])
                x["group"] = "機械から読んだ／" + str(x.get("group", ""))
                x["cause"] = mt + "<br>" + str(x.get("cause", ""))
                rows.append(x)
            else:
                rows.append(dict(code=a["code"], group="機械から読んだ", title=html.escape(a["text"]) or a["code"],
                                 cause=f"{alarm_watch.UNKNOWN_NOTE}。{mt}",
                                 remedy="機械の画面の文字を見て、機械メーカーの資料で確かめてください。"))
        self.e_query.blockSignals(True)
        self.e_query.setText("")
        self.e_query.blockSignals(False)
        rest = [a for a in self.alarms if a.get("code") not in {r["code"] for r in rows}]
        self._results = rows + rest
        self.list.blockSignals(True)
        self.list.clear()
        for a in self._results:
            self.list.addItem(f'{a.get("code", "")}　{a.get("title", "")}')
        self.list.blockSignals(False)
        self.lbl_count.setText(f"{len(self._results)}件")
        n_bad = sum(1 for a in alarm_watch.normalize(items) if not alarm_watch.is_normal(a, allowed))
        self.lbl_machine.setText(f"機械から読みました: {len(rows)} 件（異常なもの {n_bad} 件）。一覧の先頭に出しています"
                                 if rows else "機械から読みました: いま出ているアラームはありません")
        if rows:
            self.list.setCurrentRow(0)

    def _refilter(self):
        self._results = fanuc_alarms.search_alarms_ranked(self.alarms, self.e_query.text())
        self.list.blockSignals(True)
        self.list.clear()
        for a in self._results:
            self.list.addItem(f'{a.get("code", "")}　{a.get("title", "")}')
        self.list.blockSignals(False)
        self.lbl_count.setText(f"{len(self._results)}件")
        if self._results:
            self.list.setCurrentRow(0)
        else:
            self.body.setHtml("<p>該当するアラームが見つかりません。"
                              "別の番号やキーワードで試すか、機械メーカーの資料を確認してください。</p>")

    def _show_row(self, row):
        if not (0 <= row < len(self._results)):
            return
        a = self._results[row]
        self.body.setHtml(
            f'<h3>{a.get("code", "")}　{a.get("title", "")}</h3>'
            f'<p style="color:#666;">分類: {a.get("group", "")}</p>'
            f'<p><b>原因</b><br>{a.get("cause", "")}</p>'
            f'<p><b>対処</b><br>{a.get("remedy", "")}</p>'
        )


class _NoWheelFilter(QtCore.QObject):
    """フォーカスが無い入力欄のホイールを、値の増減ではなく親のスクロールに回す。

    測定条件をスクロール領域に入れたため、パネルをスクロールしようとしたホイールが
    ポインタ下のスピンボックス/コンボの値を無言で書き換えてしまう（刻み・ブロック数・
    主点評価・バックラッシ補正・さらにはモードそのもの）。測定条件が黙って変わるのは
    測定アプリとして致命的なので、フォーカスが当たっていないときは値を変えず、
    親のスクロール領域へイベントを渡す。クリック/Tabでフォーカスしていれば従来どおり
    ホイールで増減できる。
    """

    def eventFilter(self, obj, event):
        if event.type() != QtCore.QEvent.Wheel or obj.hasFocus():
            return False
        parent = obj.parentWidget()
        while parent is not None:
            if isinstance(parent, QtWidgets.QAbstractScrollArea):
                QtWidgets.QApplication.sendEvent(parent.viewport(), event)
                return True
            parent = parent.parentWidget()
        return True   # スクロール先が無くても値は変えない


class _NoSerial(Exception):
    """機番が空のときの表示用（保存する名前の欄）。"""


def _counts_short_forms(text):
    """「データ数: ホイール CW 15/37　…」を、入る幅に合わせた短い形の一覧にする（長い順）。
    4つの系列は、どの幅でも全部出す（会社PC 150% で4つ目が消えた）。いちばん短い形は「ホCW15 ホCCW15 ウCW37 ウCCW37」
    （今の点数だけ。全文は吹き出し）。"""
    import re
    body = text.replace("データ数:", "").strip()
    a = body.replace("ホイール", "ホ").replace("ウォーム", "ウ")
    b = re.sub(r"\s*(CCW|CW)\s", r"\1", a)            # 「ホ CW 15/37」→「ホCW15/37」
    b = re.sub(r"\s+", " ", b)
    c = re.sub(r"/\d+", "", b)                         # 必要数を省く: 「ホCW15」
    return [a, b, c]


def _guide_short_forms(text):
    """上の帯の取込の案内「[ホイール CW]  +80°00'00.0" へ割り出して静止 → ND287のPRINT（または手動取込）   (9/96)」を、
    入る幅に合わせた短い形の一覧にする（長い順）。角度と何点目かは、どの形でも残す（会社PC 150% で「→ …」と切れた。11/26）。"""
    import re
    m = re.match(r"\[(.+?)\]\s+(\S+)\s+へ割り出して静止\s+→\s+.*?\((\d+/\d+)\)\s*$", str(text or ""))
    if not m:
        return [text]
    series, ang, n = m.groups()
    if series.startswith("ブロック"):                    # 再現性: [ブロック1/12 CW 1/5回目] → [1/12 CW 1/5回]
        sh = series.replace("ブロック", "").replace("回目", "回")
    else:
        sh = series.replace("ホイール", "ホ").replace("ウォーム", "ウ").replace(" ", "")
    return [f"[{series}]  {ang} へ割り出して静止 → PRINT   ({n})",
            f"[{series}] {ang} へ割り出し → PRINT ({n})",
            f"[{sh}] {ang} → PRINT ({n})",
            f"{sh} {ang} ({n})"]


class MainWindow(QtWidgets.QMainWindow):
    # 接続スレッド完了通知（成功か, ステータス文）。スレッドからGUIへ安全に渡す
    _conn_done = QtCore.Signal(bool, str)
    # FOCAS の機械が LAN に見えたか（見えた IP。見えなくなったら ""）
    _focas_seen = QtCore.Signal(str)
    _loop_read = QtCore.Signal(str)
    # 通信診断スレッド完了通知（レポート文字列）
    _diag_done = QtCore.Signal(str)
    # SwitchBot Bot押下の経過通知
    _bot_msg = QtCore.Signal(str)
    # Webモニタからのコマンド（HTTPスレッド→GUIスレッド）
    _remote_cmd = QtCore.Signal(str)
    # Webアプリ（Firestore）送信の完了通知
    _sync_done = QtCore.Signal(str)
    # Webアプリ連動の指令（Firestoreポーリングスレッド→GUIスレッド）
    _command_signal = QtCore.Signal(object)

    def __init__(self, device, wheel_pitch, worm_pitch, worm_range, worm_start, settings):
        super().__init__()
        self.setWindowTitle("ND287 分割測定")
        fit_to_screen(self, 1200, 800)
        self.setStatusBar(main_top.ElidedStatusBar())     # 長い知らせは「…」に省く（右の接続先に重ならない）
        # この窓には大きさの上限を付けない（fit_to_screen は上限を「画面の使える所」にする。ダイアログ用）。
        # 上限があると Windows は「最大」の窓の中身をその大きさ（画面の使える所と同じ高さ）にするので、題名の帯の
        # ぶん（会社PCの 150% 表示で 23）下へはみ出し、一番下の帯が画面の外へ出た（2026-11-25 会社PCで測った:
        # 中身 (0,23,1280x672)・枠込み (0,-7,1280x702)・画面の使える所 1280x672）。
        self.setMaximumSize(16777215, 16777215)
        self.dev = device
        self.settings = settings
        # モーターのアンプ容量の表が古い版（番手からの推定入り）なら入れ替える。利用者が入れた行は残す（motor_capacity）
        self._motor_table_note = ""
        try:
            from . import motor_capacity as _MC
            self._motor_table_note = _MC.ensure_table(_motor_table_path(settings))
        except Exception:
            pass
        if self._motor_table_note:
            QtCore.QTimer.singleShot(1500, lambda: self.statusBar().showMessage(self._motor_table_note, 30000))
        self._connecting = False  # 接続スレッド実行中はシリアルに触らない
        self._conn_dev = None     # 接続を試みているデバイス（切替の取り残し検出用）
        self.auto_mode = False    # 自動測定（SwitchBot起動＋NG自動再測定）中か
        self.auto_retries = 0
        self.auto_tilt_retries = 0      # 傾きNGでの再測定回数
        self.auto_prec_retries = 0      # 精度NGでの再測定回数
        self.web = None           # Webモニタ（起動は__init__末尾で）
        self._web_lock = threading.Lock()
        self._web_state = {}
        self._web_png = b""
        self.seq = None        # 取込中のシーケンス（ロード表示時は None）
        self.data = None       # 分割測定の表示対象データ
        self.rep_points = None  # 再現性測定のブロック角度
        self.rep_data = None    # 再現性測定の表示対象データ
        self.view_kind = "indexing"  # 現在表示中のデータ種別

        # ラベル＋入力をひと組の小箱にして、モードに応じて箱ごと出し入れする
        # （横一列に詰め込まず、左サイドの「測定条件」グループに縦並びにする）
        def field_box(label_text, *widgets, label_width=104):
            box = QtWidgets.QWidget()
            h = QtWidgets.QHBoxLayout(box)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(5)
            lbl = QtWidgets.QLabel(label_text)
            lbl.setMinimumWidth(label_width)
            h.addWidget(lbl)
            for w in widgets:
                h.addWidget(w)
            h.addStretch(1)
            return box, lbl

        # ===== 測定情報グループ（取込開始の必須項目）=====
        self.e_model = QtWidgets.QLineEdit()
        self.e_model.setPlaceholderText("例: RWE-200")
        self.e_machine = QtWidgets.QLineEdit()
        self.e_machine.setPlaceholderText("例: 12345")
        self.e_date = QtWidgets.QDateEdit(QtCore.QDate.currentDate())
        self.e_date.setDisplayFormat("yyyy-MM-dd")
        self.e_date.setCalendarPopup(True)
        self.e_operator = QtWidgets.QLineEdit()
        self.e_operator.setPlaceholderText("測定者")
        self.e_operator.setText(str((settings.get("last_operator") or "") if hasattr(settings, "get") else ""))   # 前回の名前（打ち直せる）
        self.e_operator.editingFinished.connect(self._remember_operator)
        self.e_temp = QtWidgets.QLineEdit()
        self.e_temp.setPlaceholderText("23.5")
        self.e_temp.setValidator(QtGui.QDoubleValidator(-20.0, 60.0, 2))
        # 入力欄は短く（枠が無駄に伸びないように上限を付ける）
        self.e_model.setMaximumWidth(120)
        self.e_machine.setMaximumWidth(120)
        self.e_date.setMaximumWidth(120)
        self.e_date.setMinimumWidth(self.e_date.fontMetrics().horizontalAdvance("2026-11-25") + 40)     # 150% の画面で「2026-11-2」と切れた
        self.e_operator.setMaximumWidth(96)
        self.e_temp.setMaximumWidth(58)

        self.info_group = info_group = QtWidgets.QGroupBox("測定情報")
        info_grid = QtWidgets.QGridLayout(info_group)
        info_grid.setContentsMargins(6, 4, 6, 4)
        info_grid.setHorizontalSpacing(6)
        info_grid.setVerticalSpacing(4)
        info_grid.addWidget(QtWidgets.QLabel("型式"), 0, 0)
        info_grid.addWidget(self.e_model, 0, 1)
        info_grid.addWidget(QtWidgets.QLabel("機番"), 1, 0)
        info_grid.addWidget(self.e_machine, 1, 1)
        # 機番のすぐ下に、機番の末尾（2026-12-05 利用者）。選ぶまで点滅し、表で選ぶか「末尾なし」で止まる
        self._suffix_confirmed = False
        self.b_suffix_form = QtWidgets.QPushButton("末尾 ?　選ぶ…")
        self.b_suffix_form.setObjectName("suffixButton")
        self.b_suffix_form.setToolTip("社内の表から機番の末尾を選びます。末尾が無いときは、表の窓で「末尾なし」を押します。")
        self.b_suffix_form.clicked.connect(lambda: self._open_suffix_dialog(True))
        info_grid.addWidget(QtWidgets.QLabel("末尾"), 2, 0)
        info_grid.addWidget(self.b_suffix_form, 2, 1)
        info_grid.addWidget(QtWidgets.QLabel("日付"), 3, 0)
        info_grid.addWidget(self.e_date, 3, 1)
        # 名前の下に測定温度（測定情報を縦に積んで横幅を詰める）
        info_grid.addWidget(QtWidgets.QLabel("名前"), 4, 0)
        info_grid.addWidget(self.e_operator, 4, 1)
        info_grid.addWidget(QtWidgets.QLabel("温度℃"), 5, 0)
        info_grid.addWidget(self.e_temp, 5, 1)
        # 測定の種類（モーター／駆動装置／フルクロ）。型式に種類の登録があるときだけ出す
        self.l_kind = QtWidgets.QLabel("測定の種類")
        self.cmb_kind = QtWidgets.QComboBox()
        self.cmb_kind.setToolTip("この型式には、種類別（モーター／駆動装置／フルクロ）の測り方が登録されています。")
        self.cmb_kind.currentIndexChanged.connect(self._on_kind_combo)
        info_grid.addWidget(self.l_kind, 6, 0)
        info_grid.addWidget(self.cmb_kind, 6, 1)
        self.l_kind.setVisible(False)
        self.cmb_kind.setVisible(False)
        # 型式の横に、その型式で登録済みの種類をボタンで並べる（押し直せる）。選ぶ本体は cmb_kind と同じ値
        self.kind_btn_box = QtWidgets.QWidget()
        self._kind_btn_lay = QtWidgets.QGridLayout(self.kind_btn_box)
        self._kind_btn_lay.setContentsMargins(0, 0, 0, 0)
        self._kind_btn_lay.setSpacing(4)
        self._kind_btns = {}
        info_grid.addWidget(self.kind_btn_box, 7, 0, 1, 2)
        self.kind_btn_box.setVisible(False)
        self.lbl_kind_source = QtWidgets.QLabel("")
        self.lbl_kind_source.setWordWrap(False)                # 折り返すと窓が高くなる。長いときは切れ、全文は吹き出し
        self.lbl_kind_source.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
        self.lbl_kind_source.setStyleSheet("color:#555;")
        info_grid.addWidget(self.lbl_kind_source, 8, 0, 1, 2)
        self.lbl_kind_source.setVisible(False)
        self._kind_user_none = False      # 人が「今までの登録」を押した（自動で選び直さない）
        self.machine_closed_loop = None   # 機械から読めた "フル"/"セミ"（つながっていなければ None）
        self.suffix_sel = SS.Selection()          # 機番の末尾（社内の表）で選んだもの。画面の表（複数）で共有する
        self._suffix_panels = []
        self.suffix_semi = False                  # かんたん作成で「セミクロにする」を選んだ
        self.suffix_motor = ""                    # モーターの種類: ""=自動（正規）／driver／temp／normal
        from .measure_now import MeasureNow
        self.now = MeasureNow()                       # 今回なにを測るか（1か所だけ。2026-12-12 洗い出しの原因1）
        self.work_rec = WR.WorkRecord()               # 測るまでに分かったこと（伝票・製品・機械・書いたパラメータ…）。保存のCSVの後ろに残す
        self.now.listeners.append(lambda ch: self.work_rec.clear() if "reset" in ch else None)   # 型式が変われば前の製品の記録は捨てる
        self.kind_by_axis = self.now.kind             # 回転／傾斜ごとに選んだ測定の種類（2軸の製品は、別々に選べる）。now と同じ dict
        self.measure_kind = ""        # 今の軸（回転/傾斜）の、選んだ測定の種類（kind_conditions の種類名。""=選ばない）
        self.measure_scale = ""
        self.kind_table = {"rotary": [], "tilt": [], "plan": [], "problems": []}
        info_grid.setColumnStretch(2, 1)  # 右に余白を作って左へ寄せる

        # ===== 測定条件グループ =====
        self.mode_combo = QtWidgets.QComboBox()
        self.mode_combo.addItems(MODES)
        set_kind_icons(self.mode_combo, lambda i: str(self.mode_combo.itemText(i)).startswith("傾斜"))
        self.mode_combo.currentTextChanged.connect(self.on_mode_changed)
        self.blink_timer = QtCore.QTimer(self)
        self.blink_timer.setInterval(600)
        self.blink_timer.timeout.connect(self._blink_tick)
        QtCore.QTimer.singleShot(0, self.blink_timer.start)
        # 人がモードを選び直したら、入っている型式の条件をそのモードの登録から入れ直す（2026-12-05: 回転で型式を入れてから
        # 傾斜分割+再現に変えると、傾斜の登録（TWA-160）ではなく仮の −30〜110 のまま残っていた）。読み込みでモードが変わるときは入れない。
        self.mode_combo.activated.connect(lambda _i: self.e_model.text().strip() and self.on_model_entered())

        # ホイールの開始/終了角度（傾斜分割用）。ラベルと配置は box_ranges 側で行う
        self.e_wstart = QtWidgets.QDoubleSpinBox()
        self.e_wstart.setRange(-360.0, 360.0)
        self.e_wstart.setValue(-30.0)
        self.e_wstart.setSuffix(" °")
        self.e_wend = QtWidgets.QDoubleSpinBox()
        self.e_wend.setRange(-360.0, 720.0)
        self.e_wend.setValue(110.0)
        self.e_wend.setSuffix(" °")
        # −30〜110 は根拠の無い仮の数字（2026-06 に作ったときの初期値）。傾斜の範囲は製品の使い方で決まるので、
        # 型式の表・読み込んだデータ・人の手入力のどれかで決まるまでは「決まっていない」とし、取込開始で確かめる。
        self._tilt_range_ok = False
        for _sp in (self.e_wstart, self.e_wend):
            _sp.valueChanged.connect(self._tilt_range_edited)

        self.e_wheel = QtWidgets.QDoubleSpinBox()
        self.e_wheel.setRange(0.001, 180.0)
        self.e_wheel.setValue(wheel_pitch)
        self.e_wheel.setSuffix(" °/pt")
        self.box_wheel, self.l_wheel = field_box("ホイール刻み", self.e_wheel)

        self.e_worm = QtWidgets.QDoubleSpinBox()
        self.e_worm.setDecimals(4)
        self.e_worm.setRange(0.0001, 90.0)
        self.e_worm.setValue(worm_pitch)
        self.e_worm.setSuffix(" °/pt")
        self.box_worm, self.l_worm = field_box("ウォーム刻み", self.e_worm)
        self.e_range = QtWidgets.QDoubleSpinBox()
        self.e_range.setDecimals(4)
        self.e_range.setRange(0.001, 360.0)
        self.e_range.setValue(worm_range)
        self.e_range.setSuffix(" °")
        self.box_range, self.l_range = field_box("ウォーム範囲", self.e_range)
        for _sp, _sample in ((self.e_wheel, "000.000 °/pt"), (self.e_worm, "00.0000 °/pt"), (self.e_range, "000.0000 °")):
            _sp.setMinimumWidth(_sp.fontMetrics().horizontalAdvance(_sample) + 30)     # 値と単位と上下ボタンが切れない幅
        self.e_start = QtWidgets.QDoubleSpinBox()
        self.e_start.setDecimals(4)
        self.e_start.setRange(0.0, 360.0)
        self.e_start.setValue(worm_start)
        self.e_start.setSuffix(" °")
        self.box_start, self.l_start = field_box("ウォーム開始", self.e_start)

        self.e_blocks = QtWidgets.QSpinBox()
        self.e_blocks.setRange(1, 360)          # 1 = 0°だけの再現性（CARTO の通し測定）
        self.e_blocks.setValue(4)
        self.e_blocks.setSuffix(" 箇所")
        self.box_blocks, self.l_blocks = field_box("ブロック数", self.e_blocks)
        self.e_repeats = QtWidgets.QSpinBox()
        self.e_repeats.setRange(2, 99)
        self.e_repeats.setValue(7)
        self.e_repeats.setSuffix(" 回")
        self.box_repeats, self.l_repeats = field_box("回数", self.e_repeats)
        self.e_rstart = QtWidgets.QDoubleSpinBox()
        self.e_rstart.setRange(-360.0, 720.0)
        self.e_rstart.setValue(0.0)
        self.e_rstart.setSuffix(" °")
        self.box_rstart, self.l_rstart = field_box("再現開始", self.e_rstart)
        self.e_rend = QtWidgets.QDoubleSpinBox()
        self.e_rend.setRange(-360.0, 720.0)
        self.e_rend.setValue(270.0)
        self.e_rend.setSuffix(" °")
        self.box_rend, self.l_rend = field_box("再現終了", self.e_rend)
        # 測定条件の初めの値（はじめてモードで別の型式に替えたとき、登録の無い欄をここへ戻す）
        self._easy_cond_defaults = {k: getattr(self, a).value() for k, a in self._EASY_COND.items()}

        # 主点評価・バックラッシ手動補正（分割系のみ）
        self.e_evald = QtWidgets.QSpinBox()
        self.e_evald.setRange(0, 720)
        self.e_evald.setSpecialValueText("なし")
        self.e_evald.setSuffix(" 等分")
        self.e_evald.setToolTip(
            "主点（1/N）の等分数です。型式を選ぶとマスタの分割数（1/N）から自動で入ります。"
            "値を変えると、グラフの主点マーカーと主点精度がすぐ更新されます。")
        self.e_evald.valueChanged.connect(self.refresh_results)
        self.box_evald, self.l_evald = field_box("主点評価", self.e_evald)
        self.e_blcorr = QtWidgets.QDoubleSpinBox()
        self.e_blcorr.setRange(-999.0, 999.0)
        self.e_blcorr.setDecimals(2)
        self.e_blcorr.setSuffix(' 秒')
        self.e_blcorr.setToolTip(
            "0°位置のバックラッシ量を実測に合わせる補正です（CCWを上下に平行移動します）。\n"
            "回転: 0°位置の実測値を入れます（例 今10\"・実測15\"→「15」と入力）。0 は補正なしです。\n"
            "傾斜: 減らす量を入れます（例 今20\"・実測12\"→「8」と入力＝8\"減）。\n"
            "入れたあと『補正適用』を押します。判定・保存も補正後の値になります。"
        )
        self.b_corr = QtWidgets.QPushButton("補正適用")
        self.b_corr.setEnabled(False)
        self.b_corr.clicked.connect(self.apply_correction)
        self.applied_blcorr = 0.0  # 補正適用ボタンで確定した実シフト量
        self.applied_blcorr_field = 0.0  # そのとき入力欄にあった値（未適用判定用）
        self.box_blcorr, self.l_blcorr = field_box(
            "バックラッシ補正", self.e_blcorr, self.b_corr)

        # 評価範囲1/2（傾斜分割のみ。客先要求の部分抜き出し評価）
        self.c_r1 = QtWidgets.QCheckBox("評価範囲1")
        self.e_r1s = QtWidgets.QDoubleSpinBox()
        self.e_r1e = QtWidgets.QDoubleSpinBox()
        self.c_r2 = QtWidgets.QCheckBox("評価範囲2")
        self.e_r2s = QtWidgets.QDoubleSpinBox()
        self.e_r2e = QtWidgets.QDoubleSpinBox()
        for spin in (self.e_r1s, self.e_r1e, self.e_r2s, self.e_r2e):
            spin.setRange(-360.0, 720.0)
            spin.setSuffix(" °")
        self.e_r1s.setValue(0.0)
        self.e_r1e.setValue(90.0)
        self.e_r2s.setValue(-90.0)
        self.e_r2e.setValue(0.0)
        for spin in (self.e_r1s, self.e_r1e, self.e_r2s, self.e_r2e):
            wdt = max(spin.fontMetrics().horizontalAdvance("-360.00 °") + 34, spin.minimumSizeHint().width() + 6)   # 文字＋上下ボタン。固定の幅では -90.00 ° が切れた（150% の画面）
            spin.setMinimumWidth(wdt)
            spin.setMaximumWidth(wdt + 24)
        # 狭いサイドに収まるよう、チェック行→開始/終了行 で2段に折り返す
        self.box_ranges = QtWidgets.QWidget()
        ranges_h = QtWidgets.QHBoxLayout(self.box_ranges)
        ranges_h.setContentsMargins(0, 0, 0, 0)
        ranges_h.setSpacing(18)

        def range_block(check, e_start, e_end):
            # チェックと開始・終了を1行に並べる（2段にすると1段ぶん高さを取った。2026-12-05）
            box = QtWidgets.QWidget()
            row = QtWidgets.QHBoxLayout(box)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(4)
            # 「開始」「終了」の文字の代わりに「〜」でつなぐ（1行にしても 150% の画面の幅に収まるように）
            row.addWidget(check)
            row.addWidget(e_start)
            row.addWidget(QtWidgets.QLabel("〜"))
            row.addWidget(e_end)
            e_start.setToolTip("評価範囲の開始角度")
            e_end.setToolTip("評価範囲の終了角度")
            return box

        # 評価範囲1・2は横に並べる（縦積みで右に空白を作らない）。
        # ホイールの開始/終了角度は「ホイール」群（刻みの真下）へ移したのでここには置かない。
        ranges_h.addWidget(range_block(self.c_r1, self.e_r1s, self.e_r1e),
                           0, QtCore.Qt.AlignTop)
        ranges_h.addWidget(range_block(self.c_r2, self.e_r2s, self.e_r2e),
                           0, QtCore.Qt.AlignTop)
        ranges_h.addStretch(1)
        for check in (self.c_r1, self.c_r2):
            check.toggled.connect(self.refresh_results)
        for spin in (self.e_r1s, self.e_r1e, self.e_r2s, self.e_r2e):
            spin.valueChanged.connect(self.refresh_results)

        self.e_comment = QtWidgets.QLineEdit()
        self.e_comment.setPlaceholderText("コメント（任意。セーブ時に保存されます）")

        # 入力欄は幅をそろえてサイドをコンパクトに保つ
        for sp in (self.e_wstart, self.e_wend, self.e_wheel, self.e_worm,
                   self.e_range, self.e_start, self.e_rstart, self.e_rend,
                   self.e_blocks, self.e_repeats, self.e_evald, self.e_blcorr):
            sp.setMaximumWidth(118)

        self.cond_group = cond_group = QtWidgets.QGroupBox("測定条件")
        cond_v = QtWidgets.QVBoxLayout(cond_group)
        cond_v.setSpacing(3)
        cond_v.setContentsMargins(6, 4, 6, 4)
        # モードとコメントは同じ行に置く（1行ぶん詰めてグラフに場所を回す）
        mode_row = QtWidgets.QHBoxLayout()
        mode_row.setContentsMargins(0, 0, 0, 0)
        lbl_mode = QtWidgets.QLabel("モード")
        lbl_mode.setMinimumWidth(52)
        mode_row.addWidget(lbl_mode)
        mode_row.addWidget(self.mode_combo, 2)
        # 同じ型式・同じ種類で名前を付けて登録した特殊な条件（2026-12-12 利用者）。名前つきの登録があるときだけ出る（初めは標準）
        self.cmb_variant = QtWidgets.QComboBox()
        self.cmb_variant.setToolTip("同じ型式・同じ種類で、名前を付けて登録した特殊な条件です。選ぶと、その条件が入ります（ふだんは標準です）。")
        self.cmb_variant.activated.connect(lambda _i: self._on_variant(self.cmb_variant.currentData() or ""))
        self.cmb_variant.setVisible(False)
        mode_row.addSpacing(6)
        mode_row.addWidget(self.cmb_variant, 0)
        lbl_comment = QtWidgets.QLabel("コメント")
        mode_row.addSpacing(8)
        mode_row.addWidget(lbl_comment)
        mode_row.addWidget(self.e_comment, 3)
        cond_v.addLayout(mode_row)
        # ホイール／ウォーム／再現 を見出しで分けて並べる（混在させない）
        def cond_header(text):
            h = QtWidgets.QLabel(text)
            hf = h.font()
            hf.setBold(True)
            h.setFont(hf)
            h.setStyleSheet("background:#e3e9f2; padding:2px 6px;")
            return h

        # ホイール群（傾斜は 開始/終了角度 も出す）
        self.wheel_group = QtWidgets.QWidget()
        wg = QtWidgets.QGridLayout(self.wheel_group)
        wg.setContentsMargins(0, 0, 0, 0)
        wg.setHorizontalSpacing(8)
        wg.setVerticalSpacing(3)
        # 傾斜分割では 刻み の真下に 開始/終了角度 を置く（刻みと範囲を近くに）
        wg.addWidget(cond_header("ホイール"), 0, 0, 1, 4)
        wg.addWidget(QtWidgets.QLabel("刻み"), 1, 0)
        wg.addWidget(self.e_wheel, 1, 1)
        self.l_wstart2 = QtWidgets.QLabel("開始角度")
        self.l_wend2 = QtWidgets.QLabel("終了角度")
        wg.addWidget(self.l_wstart2, 2, 0)
        wg.addWidget(self.e_wstart, 2, 1)
        # 終了角度は開始角度の真下（横に並べると、150% の画面で測定条件の枠が左の列より広くなり右が切れた）
        wg.addWidget(self.l_wend2, 3, 0)
        wg.addWidget(self.e_wend, 3, 1)
        wg.setColumnStretch(4, 1)

        # ウォーム群
        self.worm_group = QtWidgets.QWidget()
        wmg = QtWidgets.QGridLayout(self.worm_group)
        wmg.setContentsMargins(0, 0, 0, 0)
        wmg.setHorizontalSpacing(8)
        wmg.setVerticalSpacing(3)
        wmg.addWidget(cond_header("ウォーム"), 0, 0, 1, 4)
        wmg.addWidget(QtWidgets.QLabel("刻み"), 1, 0)
        wmg.addWidget(self.e_worm, 1, 1)
        wmg.addWidget(QtWidgets.QLabel("範囲"), 1, 2)
        wmg.addWidget(self.e_range, 1, 3)
        wmg.addWidget(QtWidgets.QLabel("開始"), 2, 0)
        wmg.addWidget(self.e_start, 2, 1)
        wmg.setColumnStretch(4, 1)

        # 再現群（再現性・合体のみ）
        self.repeat_group = QtWidgets.QWidget()
        rg = QtWidgets.QGridLayout(self.repeat_group)
        rg.setContentsMargins(0, 0, 0, 0)
        rg.setHorizontalSpacing(8)
        rg.setVerticalSpacing(3)
        self._rg = rg
        self._rg_head = cond_header("再現")
        self._rg_fields = [(QtWidgets.QLabel("ブロック数"), self.e_blocks), (QtWidgets.QLabel("回数"), self.e_repeats),
                           (QtWidgets.QLabel("再現開始"), self.e_rstart), (QtWidgets.QLabel("再現終了"), self.e_rend)]
        self._rg_stacked = None
        self._arrange_repeat(False)
        # ISO 230-2 モードのときだけ出す：目標位置に擬似ランダムオフセットを与える
        self.c_iso_offset = QtWidgets.QCheckBox("目標位置に擬似ランダムオフセット（JIS推奨）")
        self.c_iso_offset.setChecked(True)
        self.c_iso_offset.setToolTip(
            "周期的な誤差成分と目標位置が一致するのを避けるため、内側の目標を少し"
            "ずらします（両端は範囲を保つため固定）。同じ設定なら、いつも同じ位置になります。")
        self.c_iso_offset.setVisible(False)
        self._rg_iso = self.c_iso_offset
        self._arrange_repeat(False, force=True)
        rg.setColumnStretch(4, 1)

        # 測定順（分割系）: ホイール/ウォームのCW/CCWを画面で並べ替え・測る/測らないを選ぶ
        self.order_group = QtWidgets.QWidget()
        og = QtWidgets.QGridLayout(self.order_group)
        og.setContentsMargins(0, 0, 0, 0)
        og.setHorizontalSpacing(4)
        og.setVerticalSpacing(3)
        og.addWidget(cond_header("測定順"), 0, 0, 1, 2)
        self.order_list = QtWidgets.QListWidget()
        self.order_list.setToolTip(
            "上から順に測定します。チェックを外すとその系列は測りません。\n"
            "↑↓で並べ替えます。型式マスタに測定順があれば初期値に入ります。")
        self.order_list.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.order_list.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        # 4行ぶんの高さは _populate_order_list が実フォントに合わせて確定させる。
        # 行スパンは使わない（余った行に高さを吸われて末尾が切れるのを避ける）。
        og.addWidget(self.order_list, 1, 0, 2, 1)
        b_up = QtWidgets.QToolButton(); b_up.setText("↑")
        b_up.setToolTip("選んだ系列を上へ動かします（先に測ります）")
        b_up.clicked.connect(lambda: self._move_order(-1))
        b_dn = QtWidgets.QToolButton(); b_dn.setText("↓")
        b_dn.setToolTip("選んだ系列を下へ動かします（後で測ります）")
        b_dn.clicked.connect(lambda: self._move_order(1))
        og.addWidget(b_up, 1, 1, QtCore.Qt.AlignBottom)
        og.addWidget(b_dn, 2, 1, QtCore.Qt.AlignTop)
        self._populate_order_list()

        # 群は2段のグリッドに折り返す。横1列に全部並べると「傾斜分割+再現」で幅が
        # 画面を超え、入力欄が潰れて読めなくなり右の結果欄も見えなくなるため。
        #   1段目: ホイール / ウォーム / 測定順（縦に2段ぶん）
        #   2段目: 再現     / 主点評価・バックラッシ
        # モードで隠れた群の行・列は自動で詰まる（再現系は2段目だけになる）。
        groups_grid = QtWidgets.QGridLayout()
        groups_grid.setContentsMargins(0, 0, 0, 0)
        groups_grid.setHorizontalSpacing(14)
        groups_grid.setVerticalSpacing(6)
        _tl = QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft
        groups_grid.addWidget(self.wheel_group, 0, 0, _tl)
        # ウォームの下に主点評価・バックラッシ補正を積む（2段目に置くと、ホイールの下が空いて1段ぶん高くなった）
        self.worm_eval_col = QtWidgets.QWidget()
        _wec = QtWidgets.QVBoxLayout(self.worm_eval_col)
        _wec.setContentsMargins(0, 0, 0, 0)
        _wec.setSpacing(3)
        _wec.addWidget(self.worm_group)
        groups_grid.addWidget(self.worm_eval_col, 0, 1, _tl)
        # 測定順は4行ぶん縦に高いので2段にまたがらせる（上段に空白を作らない）
        groups_grid.addWidget(self.order_group, 0, 2, 2, 1, _tl)
        groups_grid.addWidget(self.repeat_group, 1, 0, _tl)
        groups_grid.setColumnStretch(3, 1)
        cond_v.addLayout(groups_grid)

        # 主点評価・バックラッシ補正（分割系のみ）
        self.eval_group = QtWidgets.QWidget()
        eg = QtWidgets.QGridLayout(self.eval_group)
        eg.setContentsMargins(0, 0, 0, 0)
        eg.setHorizontalSpacing(8)
        eg.setVerticalSpacing(3)
        eg.addWidget(QtWidgets.QLabel("主点評価"), 0, 0)
        eg.addWidget(self.e_evald, 0, 1)
        eg.addWidget(QtWidgets.QLabel("バックラッシ補正"), 1, 0)
        eg.addWidget(self.e_blcorr, 1, 1)
        eg.addWidget(self.b_corr, 1, 2)
        eg.setColumnStretch(3, 1)
        # 主点評価・バックラッシ補正はウォームの真下（分割系のみ表示）。
        _wec.addWidget(self.eval_group)

        cond_v.addWidget(self.box_ranges)  # 評価範囲（傾斜のみ）は全幅
        # 2軸テーブルの安全（2026-12-05 利用者: 傾斜と回転を取り違えて動かすとケガになる）
        # 測らない軸が有効のままなら取込開始で止める（axis_gate）。やむを得ないときはチェックで通す
        self.axis_box = QtWidgets.QFrame()
        self.axis_box.setObjectName("axisCaution")
        self.axis_box.setStyleSheet(
            "QFrame#axisCaution { background:#fef2f2; border:2px solid #dc2626; border-radius:6px; }")
        _abh = QtWidgets.QHBoxLayout(self.axis_box)
        _abh.setContentsMargins(6, 4, 8, 4)
        _abh.setSpacing(8)
        self.axis_pic = QtWidgets.QLabel()             # 2軸テーブルの絵: いま動かす軸だけ橙の矢印（もう一方は灰色と ✕）
        self.axis_pic.setStyleSheet("background:transparent; border:none;")
        self.axis_pic.setToolTip("2軸テーブル: 橙の矢印が、いま測る（動かす）軸です。灰色の ✕ の軸は取り外してください")
        _abh.addWidget(self.axis_pic, 0, QtCore.Qt.AlignVCenter)
        self.axis_pic_cap = QtWidgets.QLabel()         # 絵の横に「傾斜を測る」（絵が小さくても字で分かる）
        self.axis_pic_cap.setStyleSheet("color:#7A5600; background:#FFF3CF; border:2px solid #F0A400; border-radius:5px; padding:1px 6px;")
        _cf = self.axis_pic_cap.font()
        _cf.setPointSizeF(_cf.pointSizeF() * 1.2)
        _cf.setBold(True)
        self.axis_pic_cap.setFont(_cf)
        _abh.addWidget(self.axis_pic_cap, 0, QtCore.Qt.AlignVCenter)
        _ab = QtWidgets.QVBoxLayout()
        _ab.setContentsMargins(0, 0, 0, 0)
        _ab.setSpacing(2)
        _abh.addLayout(_ab, 1)
        self.lbl_axis_caution = QtWidgets.QLabel(axis_gate.headline({"state": axis_gate.UNKNOWN, "left": [], "enabled": []}).replace("\n", "　"))
        self.lbl_axis_caution.setWordWrap(True)
        _f = self.lbl_axis_caution.font()
        _f.setPointSizeF(_f.pointSizeF() * 1.35)
        _f.setBold(True)
        self.lbl_axis_caution.setFont(_f)
        self.lbl_axis_caution.setStyleSheet("color:#b91c1c; background:transparent; border:none;")
        _ab.addWidget(self.lbl_axis_caution)
        _abr = QtWidgets.QHBoxLayout()
        self.lbl_axis_state = QtWidgets.QLabel("取込開始のときに機械を読んで確かめます。測らない軸が有効のままなら、始めません。")
        self.lbl_axis_state.setWordWrap(True)
        self.lbl_axis_state.setStyleSheet("color:#7f1d1d; background:transparent; border:none;")
        _abr.addWidget(self.lbl_axis_state, 1)
        self.chk_axis_both = QtWidgets.QCheckBox("やむを得ず、両軸有効のまま測る")
        self.chk_axis_both.setStyleSheet("background:transparent;")
        self.chk_axis_both.setToolTip("両軸を有効にしないと測れないときだけチェックを入れます。入れると、機械を読まずに始めます。")
        _abr.addWidget(self.chk_axis_both, 0)
        _ab.addLayout(_abr)
        self.axis_box.setVisible(False)
        # 測定条件のスクロールの中に置くと、低い画面で帯が切れて見えなくなる。左の列に、いつも全部見えるように置く（下で）
        self.e_model.textChanged.connect(lambda _t: self._sync_axis_caution(reset=True))
        # コメントはモード行に同居させたのでここには置かない

        # ===== 操作グループ（取込のメイン操作）=====
        self.b_start = QtWidgets.QPushButton("取込開始")
        self.b_start.setObjectName("primary")
        self.b_auto = QtWidgets.QPushButton("自動測定")
        self.b_auto.setObjectName("primary")
        self.b_auto.setToolTip(
            "取込開始 → SwitchBotで機械を起動 → 終わったら傾きを判定 → NGなら自動で測り直します。"
        )
        self.b_cancel = QtWidgets.QPushButton("中止")
        self.b_cancel.setEnabled(False)
        self.b_take = QtWidgets.QPushButton("手動取込")
        self.b_take.setEnabled(False)
        self.b_undo = QtWidgets.QPushButton("1点戻る")
        self.b_undo.setEnabled(False)
        self.b_partial = QtWidgets.QPushButton("部分再測定")
        self.b_partial.setToolTip("選んだ系列（例 ホイールCWだけ）を測り直します。他のデータはそのままです")
        # 取込中は同じボタンが「中止」になる。中止のあとは「取込開始」に戻り、押すと前のデータを消して測り直す（2026-12-05 利用者）
        self.b_start.clicked.connect(self._on_start_clicked)
        self.b_auto.clicked.connect(self.auto_start)
        self.b_cancel.clicked.connect(self.cancel)
        self.b_take.clicked.connect(self.take_manual)
        self.b_undo.clicked.connect(self.undo)
        self.b_partial.clicked.connect(self.show_partial_remeasure)
        # 取込開始・自動測定は上部ツールバー（セーブの横）へ。
        # ここには取込中の操作（中止・手動取込・1点戻る）だけ置く。
        # 枠の見出し（取込中の操作）の段は高さを取るので、横一列の「取込中:」ラベル＋ボタンにする（2026-12-05 すき間を詰める）
        ops_group = QtWidgets.QWidget()
        ops_group.setObjectName("opsGroup")
        sub_row = QtWidgets.QHBoxLayout(ops_group)
        sub_row.setContentsMargins(0, 0, 0, 0)
        sub_row.setSpacing(4)
        sub_row.addWidget(QtWidgets.QLabel("取込中:"))
        for b in (self.b_cancel, self.b_take, self.b_undo):
            sub_row.addWidget(b, 1)

        # ===== 上部ツールバー（ファイル/データ操作）=====
        self.b_save = QtWidgets.QPushButton("セーブ")
        self.b_save.setEnabled(False)
        self.b_print = QtWidgets.QPushButton("印刷")
        self.b_print.setEnabled(False)
        self.b_pdf = QtWidgets.QPushButton("PDF成績書")
        self.b_pdf.setToolTip("検査記録（印刷と同じ内容）を検査成績書PDFとして保存します")
        self.b_pdf.clicked.connect(self.save_report_pdf)
        self.b_raw = QtWidgets.QPushButton("生データ")
        self.b_raw.clicked.connect(self.show_raw_data)
        self.b_past = QtWidgets.QPushButton("過去データ")
        self.b_past.clicked.connect(self.show_past_data)
        self.b_cond = QtWidgets.QPushButton("測定条件の登録")
        # 登録の入口は種類別の表（測定条件_種類別.xlsx）に1つにする（11-25「専用Excelに型式ごと一括登録」。写真の矛盾 C12）。
        # 今までのユーザー条件CSVの窓は「その他」の中に「今までの登録（古い）」として残す（傾斜の評価範囲など、まだそちらにしか無い欄がある）
        self.b_cond.setToolTip("型式ごと・種類（モーター／駆動装置／フルクロ）ごとの測り方を登録します（測定条件_種類別.xlsx）")
        self.b_cond.clicked.connect(lambda _c=False: self.show_kind_conditions())
        self.b_pcorr = QtWidgets.QPushButton("ピッチエラー補正")
        self.b_pcorr.setToolTip("提出用のピッチエラー補正表＋補正後グラフを表示・CSV保存・印刷します")
        self.b_pcorr.clicked.connect(self.show_pitch_correction)
        # 分析・プログラム作成・パラメータ・アラームは「ツール ▾」メニューへまとめる
        # （下のツールバー組み立てで作る）
        b_load = QtWidgets.QPushButton("ロード")
        b_settings = QtWidgets.QPushButton("設定")
        b_help = QtWidgets.QPushButton("ヘルプ")
        b_help.setToolTip("アプリ全体と新機能（クランプ分割・機械へ送信など）の詳細ヘルプを開きます。")
        self.b_save.clicked.connect(self.save)
        self.b_print.clicked.connect(self.print_report)
        b_load.clicked.connect(self.load)
        b_settings.clicked.connect(self.open_settings)
        b_help.clicked.connect(self.show_help)
        # ロード名・取込手順は最上部ツールバーの「アラーム」の右に出す（場所を取らない）
        self.guide = main_top.ElidedLabel("", short_of=_guide_short_forms)      # 長いときは短い形→それでも入らなければ「…」
        self.guide.setObjectName("guide")
        self.guide.setAlignment(QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft)
        self.guide.setStyleSheet("padding:1px 0px;")
        self.guide.setMaximumHeight(34)          # margin は上下にも付くので、帯の高さを押し広げない
        self.guide.setMargin(10)               # 左右の余白は margin で（省く幅の計算に入る。padding だと「…」がはみ出して隠れた）
        # ===== 1段目: 仕事の順のかたまり（測る／結果を残す／データを見る／機械）。見本は案A（main_top.py） =====
        toolbar = QtWidgets.QToolBar("操作")
        toolbar.setObjectName("topBar")
        toolbar.setMovable(False)
        toolbar.setFloatable(False)
        self.addToolBar(QtCore.Qt.TopToolBarArea, toolbar)
        self.b_start.setObjectName("topMain")       # 取込開始は今までどおり左上。いちばん目立たせる
        self.b_auto.setObjectName("")
        self.b_load = b_load
        self.b_analysis = QtWidgets.QPushButton("分析")
        self.b_analysis.setToolTip("過去データの横断比較・1件詳細をグラフ/表で見て、CSV・Excel出力や印刷ができます")
        self.b_analysis.clicked.connect(self.show_analysis)
        self.b_read = QtWidgets.QPushButton("結果を読む")       # 中身は better_app.py / result_guide_ui.py
        self.b_read.clicked.connect(lambda: __import__("nd287_app.better_app", fromlist=["x"]).open_result(self))
        self.b_to_machine = QtWidgets.QPushButton("機械に入れる")
        self.b_to_machine.setToolTip("受注伝票番号から、製品に合わせた設定と測定プログラムを機械へ入れます")
        self.b_to_machine.clicked.connect(self.show_param_dialog)
        self.b_restore = QtWidgets.QPushButton("元に戻す")
        self.b_restore.setToolTip("測り終えたら押します: 機械に書いたパラメータを、書く前の値（控え）に戻します。"
                                  "つないで控えを取り、一覧を見て確かめてから戻します。")
        self.b_restore.clicked.connect(self.show_restore_machine)
        self.b_alarm = QtWidgets.QPushButton("アラーム")
        self.b_alarm.setToolTip("FANUCのアラーム番号・メッセージから意味と対処の目安を調べます")
        self.b_alarm.clicked.connect(self.show_alarm_help)
        # 2026-12-12 利用者「はじめてモードのボタンを、もっと分かりやすく」: 色を付け、何ができるかを一言そえる
        self.b_easy = QtWidgets.QPushButton("▶ はじめてモード（絵で1つずつ案内）")
        self.b_easy.setObjectName("topEasy")
        self.b_easy.setCursor(QtCore.Qt.PointingHandCursor)
        self.b_easy.setStyleSheet("QPushButton#topEasy{background:#16a34a; color:white; font-weight:bold;"
                                  " border:1px solid #15803d; border-radius:6px; padding:3px 12px;}"
                                  "QPushButton#topEasy:hover{background:#15803d;}")
        self.b_easy.setToolTip("絵で1つずつ案内する、初心者用の画面を開きます（今の画面はそのまま残ります）")
        self.b_easy.clicked.connect(self.show_easy_mode)
        # よく使わないものは「その他 ▾」へまとめる（無くしたボタンは無い）
        self.b_tools = QtWidgets.QToolButton()
        self.b_tools.setText("その他 ▾")
        self.b_tools.setToolTip("測定条件の登録／ピッチエラー補正／測定プログラムを作る など")
        self.b_tools.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        tools_menu = QtWidgets.QMenu(self.b_tools)
        # 画面の幅が足りないとき、右のはしのボタンから順に「その他」の中へ移す（_fit_top。無くなるボタンは無い）
        self._top_overflow = []
        for b in (self.b_analysis, self.b_raw, self.b_alarm, self.b_pdf, self.b_past, self.b_partial, b_load,
                  self.b_read, self.b_restore, self.b_print, self.b_auto):          # 後ろの3つは、字が大きい画面で最後にしまう
            act = tools_menu.addAction(b.text() + "…")
            act.triggered.connect(b.click)
            act.setVisible(False)
            self._top_overflow.append((b, act))
        tools_menu.aboutToShow.connect(
            lambda: [a.setEnabled(b.isEnabled()) for b, a in self._top_overflow])
        self._top_overflow_sep = tools_menu.addSeparator()
        self._top_overflow_sep.setVisible(False)
        for text, slot, tip in (
            ("測定条件の登録（種類別）…", self.show_kind_conditions,
             "1つの型式に、モーター・駆動装置・フルクロの測定条件をまとめて登録します（測定条件_種類別.xlsx。登録はここで行います）"),
            ("型式ごとの登録を1枚で見る…", self.show_model_overview,
             "型式を1つ入れると、回転・傾斜 × モーター・駆動装置・フルクロの登録の有無と、測る予定を1枚で見られます（「まだ」を押すと登録へ）"),
            ("今までの登録（ユーザー条件CSV・古い）…", self.show_condition_editor,
             "前のやり方の登録（ユーザー回転／傾斜条件CSV）を見たり直したりします。種類別の登録が無い型式だけ、こちらの値が入ります"),
            ("一般精度: ±90°へ送る（センタハイト用）…", self.show_tilt_center,
             "保存済みの傾斜分割の結果から、+90°/-90°にきれいに止まる送り量とプログラムを出し、機械へ送って1つずつ動かします"),
            ("ピッチエラー補正…", self.show_pitch_correction,
             "提出用のピッチエラー補正表＋補正後グラフを表示・CSV保存・印刷します"),
            ("保存した作業の記録を見る…", self.show_work_record,
             "保存したCSVに残してある、受注伝票番号・モーター・駆動装置・書いたパラメータ・コメントなどを見ます（読むだけ）"),
            ("パラメータの履歴（書く前の控え・測定保存時）…", self.show_param_history,
             "FOCASで書く前に吸い出したパラメータと、測定を保存したときの機械のパラメータを一覧にして、探す・見る・比べます（読むだけ）"),
            ("測定プログラムを作る（ファイル・細かい設定）…", self.show_program_dialog,
             "現在の測定条件からFANUC測定プログラム(Gコード)を作ります"),
            ("型式ごとに一括作成…", self.show_batch_dialog,
             "測定条件マスタの型式ぶんの測定プログラムをまとめて作ります"
             "（フォルダ分け／1つのフォルダに並べる を選べます）"),
            ("FTPサーバー…", self.show_ftp_server,
             "このPCをFTPサーバーにして、カードを使わずに、制御装置からこのPCのファイルを読めるようにします"),
            ("CARTOで通し測定…", self.show_carto_run,
             "レーザー（CARTO）でホイール・ウォーム・再現性を続けて測ります（機械の起動は人が押します）"),
            ("電源・モード・起動の実験…", self.show_experiment,
             "読むだけの確認と、人が押したときだけ動くモード切替・起動・ボット押し・電源入れ直し（実験用）"),
            ("機械と直接つなぐ（FOCAS）…", self.show_focas,
             "PCから機械を直接読み、控え（バックアップ）を取ります。読むだけで、機械には何も書きません"),
        ):
            # FTP は既定で隠す（settings の show_ftp=true で出る）。機能は残してある。
            if slot == self.show_ftp_server and not self.settings.get("show_ftp", False):
                continue
            act = tools_menu.addAction(text)
            act.setToolTip(tip)
            act.triggered.connect(slot)
        self.b_tools.setMenu(tools_menu)
        left = QtWidgets.QWidget()
        lh = QtWidgets.QHBoxLayout(left)
        lh.setContentsMargins(0, 0, 0, 0)
        lh.setSpacing(0)
        for n, (cap, ws) in enumerate((
                ("測る", (self.b_start, self.b_auto, self.b_partial)),
                ("結果を残す", (self.b_save, self.b_print, self.b_pdf)),
                ("データを見る", (self.b_read, b_load, self.b_past, self.b_raw, self.b_analysis)),
                ("機械", (self.b_to_machine, self.b_restore, self.b_alarm)),
                ("", (self.b_tools,)))):
            if n:
                lh.addWidget(main_top.separator())
            lh.addWidget(main_top.group(cap, ws))
        self.guide.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        lh.addWidget(self.guide, 100)           # ロード名・取込手順（幅が足りないときは、ここから縮む）
        lh.addStretch(1)                        # ロード名を出さないときも、かたまりは左に寄せたまま
        # かたまりは横に長いので、入りきらない幅のときは右のはしを切る（右上の3つは必ず見える）
        self.top_left = left
        self.top_scroll = QtWidgets.QScrollArea()
        self.top_scroll.setWidget(left)
        self.top_scroll.setWidgetResizable(True)
        self.top_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.top_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.top_scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.top_scroll.setMinimumWidth(200)
        self.top_cap_h = left.findChild(QtWidgets.QLabel, "topCap").sizeHint().height()
        self.top_scroll.setFixedHeight(left.sizeHint().height())
        top = QtWidgets.QWidget()
        top.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
        th = QtWidgets.QHBoxLayout(top)
        th.setContentsMargins(0, 0, 0, 0)
        th.setSpacing(0)
        th.addWidget(self.top_scroll, 1)
        th.addWidget(main_top.group("はじめての人・慣れていない人は ▼", (self.b_easy, b_settings, b_help)))
        toolbar.addWidget(top)
        self._build_flow_bar(tools_menu)

        # ===== 受信値・データ数 =====
        # 操作の帯の「受信」「データ数」は入る幅に合わせて省く（長くて帯が右で切れた。会社PC 150%）
        self.live = main_top.ElidedLabel("")
        self.live.setStyleSheet("color:#64748b; padding:2px;")
        self.live.setMinimumWidth(self.live.fontMetrics().horizontalAdvance("受信: -359°59'59.9\"") + 24)   # +12 では 150% で末尾が「…」になった（11/26 会社PC）   # 受信は削らず、データ数だけが縮む
        self.counts = main_top.ElidedLabel(
            "", short_of=_counts_short_forms)
        # 受信点数はグラフ拡大ボタンの右に小さめで出す（例 ホイール CW 3/36）。
        # 4系列で横に長くなるので、フォントは控えめ(9pt)にして場所を取らない。
        self.counts.setStyleSheet(
            "color:#1d4ed8; padding:2px 6px; font-weight:bold; font-size:9pt;")

        # ===== グラフ（分割: 左ホイール/右ウォーム 7:3。再現性: 左のみ）=====
        self.plot_wheel = pg.PlotWidget(title="ホイール")
        self.plot_worm = pg.PlotWidget(title="ウォーム")
        self.plot_rep = pg.PlotWidget(title="再現")          # 分割+再現のときだけ出す（2026-12-05 再現のグラフが無かった）
        self.rep_curves = {}
        for plot in (self.plot_wheel, self.plot_worm, self.plot_rep):
            # 凡例はグラフ内に置くとカーブに被るので addLegend は使わず、各グラフの上に
            # 色つきラベル（_plot_box）で出す。
            plot.setLabel("bottom", "指令角度", units="°")
            plot.setLabel("left", "偏差", units='"')
            plot.showGrid(x=True, y=True, alpha=0.3)
            # pyqtgraphの自動SI接頭辞を無効化。有効のままだと値が大きいとき
            # 単位が「k"」（キロ秒角）等に化けて読み違いのもとになる
            for axis_name in ("left", "bottom"):
                plot.getAxis(axis_name).enableAutoSIPrefix(False)
        self.legend_wheel = _legend_label()
        self.legend_worm = _legend_label()
        self.legend_rep = _legend_label()
        self.legend_rep.setText(_legend_html([("再現 CW", REP_COLORS["cw"]), ("再現 CCW", REP_COLORS["ccw"])]))
        self.curves = {}
        self.main_markers = {}  # 主点（1/N）グリッドの強調マーカー
        plots_widget = QtWidgets.QWidget()
        plots = QtWidgets.QHBoxLayout(plots_widget)
        plots.setContentsMargins(0, 0, 0, 0)
        plots.addWidget(_plot_box(self.legend_wheel, self.plot_wheel), 7)
        plots.addWidget(_plot_box(self.legend_worm, self.plot_worm), 3)
        self.rep_box = _plot_box(self.legend_rep, self.plot_rep)
        plots.addWidget(self.rep_box, 3)
        self.rep_box.setVisible(False)
        self.update_legends()

        # ===== 結果表 =====
        # 精度結果は2つに分ける（横を狭く・縦を長く＝グラフを広げる）:
        #   上＝系列/精度PP/傾き、下＝系列/単一誤差/隣接誤差。さらに下にバックラッシ表。
        def make_metric_table(headers):
            t = QtWidgets.QTableWidget(0, len(headers))
            t.setHorizontalHeaderLabels(headers)
            hh = t.horizontalHeader()
            # 全列を中身ぶんの幅にする（数値セルが無駄に大きくならない）。
            # 表全体の幅は right_col 側を中身に合わせて決めるので余白も出ない。
            for c in range(len(headers)):
                hh.setSectionResizeMode(c, QtWidgets.QHeaderView.ResizeToContents)
            hh.setStretchLastSection(False)
            t.verticalHeader().setVisible(False)
            t.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
            t.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
            t.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
            t.setFocusPolicy(QtCore.Qt.NoFocus)
            return t

        self.table_series = make_metric_table(PP_SLOPE_HEADERS)     # 上: 精度PP・傾き
        self.table_series2 = make_metric_table(SINGLE_ADJ_HEADERS)  # 下: 単一・隣接
        self.table_misc = QtWidgets.QTableWidget(0, 2)
        self.table_misc.setHorizontalHeaderLabels(["項目", "値"])
        _mh = self.table_misc.horizontalHeader()
        _mh.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        _mh.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
        _mh.setVisible(False)  # 行を「項目＋値」の全幅1行で出すので列見出しは隠す
        self.table_misc.verticalHeader().setVisible(False)
        self.table_misc.setWordWrap(True)  # 規格つきの長い値は折返して切らさない
        self.table_misc.setTextElideMode(QtCore.Qt.ElideNone)
        self.table_misc.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.table_misc.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)

        # 補正前（生の偏差）／補正後（傾き補正をかけた偏差。ピッチエラー補正ではない）の切替
        self.show_corrected = False
        self.b_before = QtWidgets.QPushButton("補正前")
        self.b_before.setToolTip("生データ（補正なし）の偏差・精度を表示します")
        self.b_after = QtWidgets.QPushButton("補正後")
        self.b_after.setToolTip("補正後＝①傾きを直す（始点と終点の偏差を一致させ、傾き成分を除く。傾斜のホイールとクローズ（フルクロ）は直しません）＋"
                                "②ゼロに戻す（CWの0°の点が0になるよう、CWとCCWを同じ量だけずらし、ウォームCCWの0°をホイールCCWの0°にそろえる）。"
                                "ピッチエラー補正は含みません")
        for b in (self.b_before, self.b_after):
            b.setCheckable(True)
        self.b_before.setChecked(True)
        corr_group = QtWidgets.QButtonGroup(self)
        corr_group.setExclusive(True)
        corr_group.addButton(self.b_before)
        corr_group.addButton(self.b_after)
        self.b_before.clicked.connect(lambda: self.set_corrected(False))
        self.b_after.clicked.connect(lambda: self.set_corrected(True))
        self.corr_bar = QtWidgets.QWidget()
        corr_row = QtWidgets.QHBoxLayout(self.corr_bar)
        corr_row.setContentsMargins(0, 0, 0, 0)
        corr_row.addWidget(QtWidgets.QLabel("傾き補正"))     # 「補正前/後」はピッチエラー補正ではなく傾き補正（ボタンの意味が分かるように）
        corr_row.addWidget(self.b_before)
        corr_row.addWidget(self.b_after)
        corr_row.addStretch(1)
        self.b_zoom = QtWidgets.QPushButton("グラフ拡大")
        self.b_zoom.setToolTip("グラフを画面いっぱいに拡大表示します")
        self.b_zoom.clicked.connect(self.show_graph_zoom)
        # 隣接誤差が最大の位置をグラフ上にマーク（◆）するトグル
        self.b_adjmark = QtWidgets.QPushButton("隣接位置")
        self.b_adjmark.setCheckable(True)
        self.b_adjmark.setChecked(True)
        self.b_adjmark.setToolTip("各系列の隣接誤差が最大の点をグラフ上に◆で示します")
        self.b_adjmark.toggled.connect(lambda _: self.redraw())
        self._adj_items = []
        # グラフ拡大は corr_bar に入れず、下のバーへ（全モードで常に表示）

        # ===== 全体レイアウト（左＝条件＋グラフ / 右＝精度結果の縦長列）=====
        # 左カラム（広い）: 上に[測定情報＋測定条件（横に広げる）]、その下に操作バー、
        #   さらに下にグラフ（左下で縦に大きく取る。右に表が無いぶん縦長・やや横狭）。
        # 右カラム（縦長）: 精度結果(系列)を上、バックラッシ(項目/値)を下に積む。
        #   窓の高さをいっぱい使うので、縦に長い精度表もグラフに被らず全部出る。
        info_group.setMaximumWidth(210)  # 温度を名前の下にして横幅を詰めた

        # 左上: 測定情報＋測定条件。測定条件は中身ぶんの幅だけ取り（無駄に伸ばさない）、
        # 余った横は右側のあき（クリーンな余白）にする。短い行の横に大きな空白が
        # できないよう、主点評価/バックラッシ補正は群の横帯にまとめてある。
        # 測定条件はスクロール領域に入れる。モード・フォント・画面幅がどうでも
        # 「入力欄が潰れる／末尾が切れる／グラフと右の結果を押し潰す」が起きない。
        # 中身が小さいモードでは中身ぶんの高さしか取らない（_fit_cond_box が調整）。
        self.cond_scroll = QtWidgets.QScrollArea()
        self.cond_scroll.setWidget(cond_group)
        self.cond_scroll.setWidgetResizable(True)
        self.cond_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.cond_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        self.cond_scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        self.cond_scroll.setSizePolicy(QtWidgets.QSizePolicy.Preferred,
                                       QtWidgets.QSizePolicy.Preferred)
        # 最小幅を小さくしておく。こうしないと中身の最小幅がそのまま左カラムの最小幅に
        # なり、狭い画面や大きいフォントで右の測定結果が画面外へ押し出される。
        # 足りないぶんは横スクロールで見る（潰さない）。
        self.cond_scroll.setMinimumWidth(240)
        # スクロール領域の中の入力欄は、フォーカスが無いときホイールで値を変えない
        # （パネルをスクロールしたつもりで測定条件が黙って変わるのを防ぐ）
        self._nowheel = _NoWheelFilter(self)
        for _w in (cond_group.findChildren(QtWidgets.QAbstractSpinBox)
                   + cond_group.findChildren(QtWidgets.QComboBox)):
            _w.setFocusPolicy(QtCore.Qt.StrongFocus)
            _w.installEventFilter(self._nowheel)

        top_left = QtWidgets.QHBoxLayout()
        top_left.setSpacing(8)
        top_left.addWidget(info_group, 0, QtCore.Qt.AlignTop)
        top_left.addWidget(self.cond_scroll, 1)

        # グラフのすぐ上に「取込中の操作・補正前/後・グラフ拡大・データ数」を常時表示。
        # データ数はグラフ拡大ボタンのすぐ右に小さめで置く（左カラム内なので精度結果に被らない）。
        self.counts.setWordWrap(False)
        bar = QtWidgets.QHBoxLayout()
        bar.setContentsMargins(2, 0, 2, 0)
        bar.setSpacing(10)
        self.b_jis = QtWidgets.QPushButton("JIS評価")
        self.b_jis.setToolTip(
            "再現性データを JIS B 6190-2（ISO 230-2）の A/R/E/M/B で評価して表示します"
            "（再現性・分割+再現の測定後／ロード後に使えます）")
        self.b_jis.clicked.connect(self.show_iso230)
        bar.addWidget(ops_group)
        bar.addWidget(self.corr_bar)        # 補正前/後（分割系のみ表示）
        bar.addWidget(self.b_zoom)          # グラフ拡大（全モードで常に表示）
        self.b_detail = QtWidgets.QPushButton("詳細表示")
        self.b_detail.setToolTip("いま測っている位置の読み・再現・ロストモーションを、測っている途中でも見られます")
        self.b_detail.clicked.connect(self.show_detail)
        bar.addWidget(self.b_detail)
        bar.addWidget(self.b_jis)           # JIS B 6190-2 評価（再現データがあるとき）
        bar.addWidget(self.b_adjmark)       # 隣接位置マークの表示トグル
        bar.addWidget(self.counts)          # データ数（グラフ拡大の右・小さめ）
        bar.addWidget(self.live)
        bar.addStretch(1)
        # 操作バーもスクロール領域に入れる。ボタンが並ぶこの帯の最小幅がそのまま
        # 左カラムの最小幅になり、大きいフォント・狭い画面で右の測定結果を画面外へ
        # 押し出してしまうため。入りきらないときは横スクロールで出す（潰さない）。
        bar_widget = QtWidgets.QWidget()
        bar_widget.setLayout(bar)
        self.bar_scroll = QtWidgets.QScrollArea()
        self.bar_scroll.setWidget(bar_widget)
        self.bar_scroll.setWidgetResizable(True)
        self.bar_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.bar_scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.bar_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        self.bar_scroll.setMinimumWidth(240)
        # 横の動かし棒が出ても、ボタンの枠の下が切れない高さ（150% の画面で「取込中の操作」の枠の下が切れた）
        self.bar_scroll.setMinimumHeight(bar_widget.sizeHint().height() + self.bar_scroll.horizontalScrollBar().sizeHint().height() + 4)
        self.plots_widget = plots_widget
        plots_widget.setMinimumHeight(240)      # 低い画面では _fit_cond_box が下げる（窓が画面からはみ出さないように）
        plots_widget.setMinimumWidth(240)

        # 左カラム: 測定情報/条件 → 操作バー(データ数を含む) → グラフ。
        # （ロード名/取込手順のガイドは最上部ツールバーへ移したのでここには置かない）
        left_col = QtWidgets.QWidget()
        lv = QtWidgets.QVBoxLayout(left_col)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(4)
        lv.addLayout(top_left, 0)
        lv.addWidget(self.axis_box, 0)      # 2軸テーブルの赤い帯（測定条件の真下・スクロールの外）
        # 機番の末尾（社内の表）。保存する名前を、いつも見える所で選べる（機番の欄の下）
        self.lbl_save_name = QtWidgets.QLabel("")
        self.lbl_save_name.setStyleSheet("font-weight:bold;")
        # 小さい画面では「機番の末尾」の表を別の窓で開く。そのときは、保存する名前の横のボタンにして1段ぶん詰める
        self.b_suffix = QtWidgets.QPushButton("機番の末尾を選ぶ…")
        self.b_suffix.setToolTip("社内の表から機番の末尾を選びます（別の窓で開きます）")
        self.b_suffix.setVisible(False)
        self.b_suffix.clicked.connect(lambda: self._open_suffix_dialog(True))
        save_row = QtWidgets.QHBoxLayout()
        save_row.setContentsMargins(0, 0, 0, 0)
        save_row.setSpacing(8)
        save_row.addWidget(self.lbl_save_name, 0)
        save_row.addWidget(self.b_suffix, 0)
        save_row.addStretch(1)
        lv.addLayout(save_row, 0)
        self.suffix_panel = self.make_suffix_panel(left_col, tight=True)
        lv.addWidget(self.suffix_panel, 0)
        self._suffix_fit_pending = True      # 開いたままで画面に収まらないときだけ、最初に畳む（_fit_suffix_panel）
        QtCore.QTimer.singleShot(0, self._fit_suffix_panel)
        self.e_machine.textChanged.connect(lambda *_: self.refresh_save_name())
        self.e_machine.editingFinished.connect(lambda: self._kind_from_serial_text(self.e_machine.text()))
        self.apply_auto_suffix()
        lv.addWidget(self.bar_scroll, 0)
        lv.addWidget(plots_widget, 1)       # グラフは左下で縦に大きく

        # 右カラム（縦長）: 精度PP・傾き → 単一・隣接 → バックラッシ を上下に積み、
        # 上へ寄せる。各表は中身ぶんの高さ（_fit_table_height）で全行見える。
        for _t in (self.table_series, self.table_series2, self.table_misc):
            _t.setSizePolicy(QtWidgets.QSizePolicy.Preferred,
                             QtWidgets.QSizePolicy.Fixed)
        self.right_col = right_col = QtWidgets.QWidget()
        rv = QtWidgets.QVBoxLayout(right_col)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(2)  # 3表を近づけて精度結果をコンパクトに
        self.lbl_no_result = QtWidgets.QLabel("測り終わると、ここに精度の表が出ます。")
        self.lbl_no_result.setObjectName("noResult")
        self.lbl_no_result.setWordWrap(True)
        self.lbl_no_result.setAlignment(QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        # 登録との違い・保存のあとの知らせ（出るときだけ）。左に段を足すと低い画面(150%)で窓が下へはみ出すので右の列の上に置く
        rv.addWidget(self._build_note_band(), 0)
        rv.addWidget(self.lbl_no_result, 0)  # まだ結果が無いとき（空の表の枠は出さない）
        self.lbl_type_banner = QtWidgets.QLabel("")       # 傾斜: フルクロ/セミクロ・モーター（2026-12-18 利用者）
        self.lbl_type_banner.setWordWrap(True)
        self.lbl_type_banner.setStyleSheet("font-weight: bold;")
        self.lbl_type_banner.setVisible(False)
        rv.addWidget(self.lbl_type_banner, 0)
        self.e_machine.textChanged.connect(self._update_type_banner)
        self.e_comment.textChanged.connect(self._update_type_banner)
        rv.addWidget(self.table_series, 0)   # 精度PP・傾き
        rv.addWidget(self.table_series2, 0)  # 単一・隣接
        rv.addWidget(self.table_misc, 0)     # バックラッシ
        rv.addStretch(1)                     # 表は上に寄せ、余白は下へ

        # 精度結果は必ずスクロール領域に入れる。フォント/DPI/OSで内容が縦に伸びても
        # 縦スクロールで全行（任意誤差・主点精度・バックラッシ）に必ず到達できる＝
        # どんな環境でも切れない（固定高さの当てずっぽうに依存しない根本対策）。
        self.right_scroll = QtWidgets.QScrollArea()
        self.right_scroll.setWidget(right_col)
        self.right_scroll.setWidgetResizable(True)
        self.right_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.right_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.right_scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)

        # 左（条件＋グラフ）と右（精度結果の縦長列）を横に並べる。右カラムの幅は
        # フォントに合わせて固定し（apply_ui_fonts で設定）、実機のフォントが大きく
        # ても数値やバックラッシ値が切れない。余りはすべて左（グラフ）が使う。
        page = QtWidgets.QWidget()
        ph = QtWidgets.QHBoxLayout(page)
        ph.setContentsMargins(6, 4, 6, 6)
        ph.setSpacing(8)
        ph.addWidget(left_col, 1)           # グラフ側が残り幅をすべて使う
        ph.addWidget(self.right_scroll, 0)  # 右は精度結果（スクロール付き縦長列）
        self.setCentralWidget(page)
        self._fit_spin_widths(page)
        self.apply_ui_fonts()
        # 表示後に各表の高さを中身（行数）に合わせる
        QtCore.QTimer.singleShot(0, self._shrink_result_tables)

        # 接続先プロファイル切替（X32直結 / X31変換器でポート・ボーレートを別管理）
        self.profile_combo = QtWidgets.QComboBox()
        for key, label in PROFILE_LABELS.items():
            self.profile_combo.addItem(label, key)
        index = self.profile_combo.findData(self.settings.get("active_profile", "X32"))
        if index >= 0:
            self.profile_combo.setCurrentIndex(index)
        self.profile_combo.currentIndexChanged.connect(self.on_profile_changed)
        self.statusBar().addPermanentWidget(QtWidgets.QLabel("接続先"))
        self.statusBar().addPermanentWidget(self.profile_combo)
        self.b_diag = QtWidgets.QPushButton("通信診断")
        self.b_diag.clicked.connect(self.run_diagnostics)
        self.statusBar().addPermanentWidget(self.b_diag)
        self.b_conn = QtWidgets.QPushButton("再接続")
        self.b_conn.clicked.connect(self.connect_device)
        self.statusBar().addPermanentWidget(self.b_conn)
        self._conn_done.connect(self.on_connect_done)
        self._diag_done.connect(self.on_diagnostics_done)
        self._bot_msg.connect(self.on_bot_msg)
        self._remote_cmd.connect(self.on_remote_command)
        self._sync_done.connect(lambda m: self.statusBar().showMessage(m))
        self._command_signal.connect(self.on_command)
        # ウィンドウ表示後に接続（ポート探索はバックグラウンドで行うので画面は固まらない）
        QtCore.QTimer.singleShot(100, self.connect_device)

        # FOCAS の機械の見張り（LAN をつないだら知らせる）。見るのは設定と台帳の IP だけ
        # （窓口に声をかけてすぐ切るだけ。LAN 全体を探すのは「つなぐ」を押したときだけ）
        self.b_machine = QtWidgets.QPushButton("")
        self.b_machine.setVisible(False)
        self.b_machine.setStyleSheet("color:#166534; font-weight:bold;")
        self.b_machine.setToolTip("押すと「機械と直接つなぐ（FOCAS）」を開いて、自動でつなぎます")
        self.b_machine.clicked.connect(self.show_focas)
        self.statusBar().addPermanentWidget(self.b_machine)
        self._focas_seen.connect(self._on_focas_seen)
        self._loop_read.connect(self._on_loop_read)
        self._loop_host = ""
        self._focas_watch_busy = False
        self._focas_watch_ips = None
        self._focas_watch_n = 0
        self._focas_watch_host = ""
        if self.settings.get("focas_auto_find", True):
            self.focas_watch_timer = QtCore.QTimer(self)
            self.focas_watch_timer.timeout.connect(self._focas_watch_tick)
            self.focas_watch_timer.start(10000)
            QtCore.QTimer.singleShot(3000, self._focas_watch_tick)

        # ND287側から送られてくるデータの受信ループ
        self.rx_timer = QtCore.QTimer(self)
        self.rx_timer.timeout.connect(self.poll_serial)
        self.rx_timer.start(200)

        # 型式マスタ（測定条件・合否判定）。型式入力で自動適用される
        self.master_cond = None
        self.master_judge = None
        try:
            self.masters = load_masters(self.settings)
        except Exception as ex:
            # except を抜けると e は消えるので、先に文字列にしてから遅延表示する
            # （lambda の中で e を参照すると発火時に必ず NameError になる）
            msg = f"型式マスタの読み込みに失敗しました: {ex}"
            self.masters = None
            QtCore.QTimer.singleShot(0, lambda: self.statusBar().showMessage(msg))
        self.lbl_kind_problem = QtWidgets.QLabel("")
        self.lbl_kind_problem.setStyleSheet("color:#B02A20; font-weight:bold;")
        self.lbl_kind_problem.setVisible(False)
        self.statusBar().addPermanentWidget(self.lbl_kind_problem)
        self.reload_kind_table()
        # 設定ファイルが壊れていて既定値で起動した場合は必ず知らせる。
        # 黙っていると、次に設定を保存した時点で本番の設定が消える。
        err = self.settings.get("_load_error")
        if err:
            QtCore.QTimer.singleShot(0, lambda: QtWidgets.QMessageBox.warning(
                self, "設定ファイル", err))
        # 起動後にマスタの欠落を確認して、見つからなければ画面が出てから警告する
        QtCore.QTimer.singleShot(300, self.warn_missing_masters)
        self.e_model.editingFinished.connect(self._on_model_typed)

        self.on_mode_changed(self.mode_combo.currentText())

        # Webモニタ（離れたPCのブラウザから閲覧・再測定指示）
        if self.settings.get("web_enabled"):
            try:
                from .webmonitor import WebMonitor
                port = int(self.settings.get("web_port") or 8765)
                self.web = WebMonitor(
                    self.web_status, self.web_png,
                    lambda cmd: self._remote_cmd.emit(cmd),
                    port=port, token=self.settings.get("web_token", ""),
                )
                self.web.start()
                self.statusBar().showMessage(
                    f"Webモニタ起動: http://<このPCのIP>:{port}/ "
                    f"{'（合言葉（token）が要ります）' if self.settings.get('web_token') else ''}"
                )
            except Exception as e:
                self.web = None
                self.statusBar().showMessage(f"Webモニタの起動に失敗しました: {e}")
        self.update_web_snapshot()

        # Webアプリ連動（時間取り→測定→時間取り終了）の指令監視
        self.active_work_id = None     # 現在処理中の作業ID（相関ID）
        self.cmd_bus = None
        self.link_panel = None         # 検査アプリ連動の小さな窓（指令を受ける時だけ作る）
        self._handled_commands = set()
        self._cmd_poll_busy = False    # 指令ポーリングの多重起動防止（二重実行対策）
        if (self.settings.get("webapp_commands_enabled")
                and str(self.settings.get("webapp_station") or "").strip()):
            self.cmd_bus = make_web_sync(           # 社内サーバー or Firebase（webapp_backend）
                self.settings,
                str(self.settings.get("webapp_command_collection") or "rotaryCommands"))
            self.cmd_timer = QtCore.QTimer(self)
            self.cmd_timer.timeout.connect(self.poll_commands)
            interval = int(float(self.settings.get("webapp_command_poll_sec") or 3.0) * 1000)
            self.cmd_timer.start(max(interval, 1000))
            self.statusBar().showMessage(
                f"Webアプリ連動 監視中（ステーション {self.settings.get('webapp_station')}）")
            # 検査アプリ連動の小さな窓（YouTube の小さい画面のように右下に浮かぶ。指令が来た時だけ出る。2026-12-20）
            self._link_options = []
            self.link_panel = LinkPanel(self)
            self.link_panel.picked.connect(self._on_link_reason_picked)
            self.link_panel.ui_command.connect(self._on_link_ui_command)
            self._link_insp = None             # 製品検査の rotaryStatus（後ろで読んだ物）
            self._link_insp_busy = False
            self.link_timer = QtCore.QTimer(self)
            self.link_timer.timeout.connect(self._poll_link_status)
            self.link_timer.start(2000)
        from . import better_app
        better_app.attach(self)         # 結果を読む など（読むだけ。測定・保存・機械には触らない）

    # ----- Webアプリ連動（指令の監視と実行） -----

    def poll_commands(self):
        """Firestoreの指令を監視し、自ステーション宛の未処理分を実行する"""
        if self.cmd_bus is None or self._connecting:
            return
        # 前回のワーカーが生きている間は起動しない（list_documents は最長20秒。
        # ポーリング3秒毎に重ねて起動すると、同じ pending 指令を2本のワーカーが
        # 同時に見つけて二重実行＝SwitchBot二度押し・測定作り直しになる）
        if getattr(self, "_cmd_poll_busy", False):
            return
        self._cmd_poll_busy = True
        station = str(self.settings.get("webapp_station") or "").strip()

        def work():
            try:
                try:
                    # 自分のPC宛て・まだの指令だけを読む（社内サーバーはサーバーで絞る。Firebase は全部読んで下で絞る）
                    docs = self.cmd_bus.list_documents(where={"station": station, "status": "pending"})
                except Exception:
                    return
                for doc_id, fields in docs:
                    if (str(fields.get("station") or "") == station
                            and str(fields.get("status") or "") == "pending"
                            and doc_id not in self._handled_commands):
                        # 判定と同時に処理済みへ（判定→後で追加、の隙間を無くす）
                        self._handled_commands.add(doc_id)
                        self._command_signal.emit({"id": doc_id, **fields})
                # 肥大化防止（statusはdoneに更新されるので古いIDは再実行されない）
                if len(self._handled_commands) > 2000:
                    self._handled_commands.clear()
            finally:
                self._cmd_poll_busy = False

        threading.Thread(target=work, daemon=True).start()

    def on_command(self, command):
        """指令をGUIスレッドで実行する"""
        ctype = command.get("type")
        work_id = command.get("workId") or command.get("work_id")
        if ctype == "prepare":
            self.handle_prepare(command, work_id)
        elif ctype == "start_capture":
            self.handle_start_capture(command, work_id)
        # 処理済みにする＋必要なイベントを返す
        self._finish_command(command, work_id, ctype)

    def handle_prepare(self, command, work_id):
        """準備: 前面化＋型式・機番・モードをセットしてマスタ自動適用、取込待ち"""
        self.active_work_id = work_id
        mode = command.get("mode")
        if mode in MODES:
            self.mode_combo.setCurrentText(mode)
        if command.get("model"):
            self.e_model.setText(str(command["model"]))
        if command.get("machine"):
            self.e_machine.setText(str(command["machine"]))
        self.on_model_entered()  # マスタ自動適用
        label = f"{command.get('machine', '')} / {command.get('model', '')}"
        if command.get("mode"):
            label += f" / {command.get('mode')}"
        dlg = getattr(self, "_easy_dlg", None)
        if dlg is not None:                      # はじめてモードを開いている: 本体の欄に入れたので、帯で知らせるだけ（本体を前に出さない）
            try:
                dlg.link_note(f"準備が来ました（{label}）。型式・機番・測り方は入っています。")
                dlg.raise_()
                dlg.activateWindow()
            except Exception:
                pass
        else:
            self.raise_()
            self.activateWindow()
        self.statusBar().showMessage(f"Webアプリ連動: 準備（{label}）")
        if self.link_panel is not None:
            self.link_panel.on_prepare(command)
            self._load_link_options()

    def handle_start_capture(self, command, work_id):
        """測定開始: 自動測定を起動（SwitchBot ON ならNCスタートも）"""
        self.active_work_id = work_id
        dlg = getattr(self, "_easy_dlg", None)
        if dlg is not None:
            # はじめてモード: 取込は「緑の起動ボタンを押す」の頁で始まる。手前の頁なら待つ。機械の起動は人が押す
            #   （書く段・つなぐ段の途中で測定を始めない。2026-12-20）
            try:
                state = dlg.link_start_requested()
            except Exception as e:
                state = "waiting"
                self.statusBar().showMessage(f"Webアプリ連動: はじめてモードに伝えられませんでした: {e}")
            if state == "capturing":
                self.push_event(work_id, "capturing")
                if self.link_panel is not None:
                    self.link_panel.on_capturing(work_id)
            self.statusBar().showMessage("Webアプリ連動: 測定開始（はじめてモード: "
                                         + ("取込中" if state == "capturing" else "測る頁まで進めると始まります") + "）")
            return
        missing = self.missing_required_fields()
        if missing:
            self.push_event(work_id, "error",
                            message="入っていない必須項目: " + "、".join(missing))
            self.statusBar().showMessage(
                "Webアプリ連動: 測定を開始できません（" + "、".join(missing) + "）")
            return
        self.auto_start()
        self.push_event(work_id, "capturing")
        if self.link_panel is not None:
            self.link_panel.on_capturing(work_id)
        self.statusBar().showMessage("Webアプリ連動: 測定開始（自動測定）")

    def _finish_command(self, command, work_id, ctype):
        bus = self.cmd_bus
        if bus is None:
            return
        doc_id = command.get("id")
        event_type = "ready" if ctype == "prepare" else None

        def work():
            try:
                bus.update_fields(doc_id, {"status": "done"})
            except Exception:
                pass
            if event_type:
                self._write_event(work_id, event_type, {})

        threading.Thread(target=work, daemon=True).start()

    def push_event(self, work_id, event_type, **extra):
        """アプリ→Webのイベントをバックグラウンドで送る"""
        if self.cmd_bus is None or not work_id:
            return
        threading.Thread(
            target=self._write_event, args=(work_id, event_type, extra), daemon=True
        ).start()

    def _write_event(self, work_id, event_type, extra):
        import time as _t
        bus = self.cmd_bus
        if bus is None:
            return
        station = str(self.settings.get("webapp_station") or "")
        doc = dict(workId=work_id, station=station, type=event_type,
                   createdAtEpoch=int(_t.time() * 1000), **(extra or {}))
        doc_id = f"{work_id}_{event_type}_{int(_t.time() * 1000)}"
        try:
            bus.push_document(doc_id, doc,
                              collection=str(self.settings.get("webapp_event_collection")
                                             or "rotaryEvents"))
        except Exception:
            pass

    def notify_measurement_done(self):
        """測定完了をWebへ通知（時間取り終了のトリガ）。active_work_idがある時だけ"""
        if self.cmd_bus is None or not self.active_work_id:
            return
        judgement = overall_judgement(self.collect_result_rows())
        self.push_event(self.active_work_id, "done", judgement=judgement,
                        machine=self.e_machine.text().strip(),
                        round=(int(getattr(self, "auto_retries", 0) or 0)
                               if getattr(self, "auto_mode", False) else 0))   # 何回目の測り終わりか（0=1回目・自動の測り直しは1,2…）
        if self.link_panel is not None:
            self.link_panel.on_done(judgement, int(getattr(self, "auto_retries", 0) or 0) if getattr(self, "auto_mode", False) else 0)
        self.last_work_id = self.active_work_id     # このあとのセーブで、結果にどの台かを付ける（_link_extras）
        self.active_work_id = None

    # ----- 型式マスタ -----

    def reload_masters(self, warn=False):
        """マスタCSV（提供＋ユーザー登録）を読み直す。warn=Trueで欠落を警告表示。"""
        try:
            self.masters = load_masters(self.settings)
        except Exception as e:
            self.statusBar().showMessage(f"マスタの再読込に失敗しました: {e}")
            return
        self.reload_kind_table()
        if warn:
            self.warn_missing_masters()

    # ----- 測定の種類（モーター／駆動装置／フルクロ） -----

    def _kind_source_text(self, kind, jr, tilt):
        """使った値の出どころを1行で出す（例: 測り方: この種類の登録／バックラッシの規格: 前の表／傾きの規格: この種類の登録）。"""
        lb = getattr(self, "lbl_kind_source", None)
        if lb is None:
            return
        parts = [f"測り方: {KR.label(kind)}の登録"]
        srcs = []
        for g, name in (("backlash", "バックラッシの規格"), ("slope", "傾きの規格")):
            if tilt and g == "backlash":
                continue
            src = jr['source'].get(g, '未登録')
            srcs.append(src)
            parts.append(f"{name}: {src}")
        full = "／".join(parts).replace("前の表（合否判定.csv）", "会社の一覧（合否判定）")
        same = len(set(srcs)) == 1                       # 規格の出どころが同じなら1つにまとめる（狭い枠で切れない短さに）
        short = f"測り方:{KR.label(kind)}／規格:{srcs[0]}" if same else (
            f"測り方:{KR.label(kind)}／" + "／".join(f"{n}:{x}" for n, x in zip(("バックラッシ", "傾き"), srcs)))
        short = short.replace("前の表（合否判定.csv）", "会社の一覧")
        lb.setText(short)
        lb.setToolTip(full)
        lb.setVisible(True)

    def _show_kind_problems(self):
        """表の気になる所。型式が入っていれば、その型式に関係するものだけ（無ければ表全体）。"""
        model = self.e_model.text().strip() if hasattr(self, "e_model") else ""
        text = KR.problems_text(self.kind_table, model or None)
        lb = getattr(self, "lbl_kind_problem", None)
        if lb is not None:
            lb.setMaximumWidth(680)                              # 長い文で窓の幅・高さを押し広げない（全文は吹き出し）
            lb.setText(lb.fontMetrics().elidedText(text, QtCore.Qt.ElideRight, 660))
            lb.setToolTip("\n".join(KR.K.problems_for(self.kind_table, model or None)))
            lb.setVisible(bool(text))
        return text

    def reload_kind_table(self):
        """種類別の表を読み直す。無ければ、今までの登録を写して1回だけ作る（ある表は上書きしない）。
        読めない行・重なりは、状態欄に赤字で出す（黙らない）。"""
        try:
            self.kind_table = KR.load_table(self.settings, getattr(self, "masters", None))
        except Exception as e:
            self.kind_table = {"rotary": [], "tilt": [], "plan": [], "problems": [f"種類別の表を読めません: {e}"]}
        text = self._show_kind_problems()
        if text:
            self.statusBar().showMessage(text, 20000)
        self.refresh_kind_choices()
        self.apply_auto_suffix()

    # ----- 機番の末尾（社内の表 serial_suffix）。セミ・フルどちらの保存にも付く -----

    def suffix_auto_args(self, kind=None):
        """画面の状態から決まる記号。モーター=駆動装置（種類）／仮（かんたん作成で選んだ）／正規、
        クランプ=設定（クランプ分割）、測る種類=フルクロ→クローズ（C）だけ・セミクロ→なし。単品・完組は人が押したときだけ。"""
        kind = self.chosen_kind() if kind is None else kind          # 登録の無い種類でも、選んだら末尾に効く
        semi = KR.is_semi(kind) or bool(getattr(self, "suffix_semi", False))      # かんたん作成でセミクロにした製品も
        if kind == "セミ・駆動装置":
            motor = "driver"
        else:
            motor = self.suffix_motor if self.suffix_motor in ("driver", "temp", "normal") else "normal"
        clamp = bool(self.settings.get("fanuc_clamp_enabled", False))
        # フルクロと分かったときだけクローズ(C)。種類がまだ決まっていない（今まで）ときは C と決めつけない（2026-12-12 写真の矛盾 C3。
        # 状態で決まる＝11-25）。保存の前に人が末尾を確かめる（_suffix_confirmed）。
        full = kind == "フル・スケール付き" and not semi
        kinds = ["close"] if full else []            # 単品（傾斜T・回転R）・完組は自動では選ばない。人が表で押したときだけ
        return dict(motor=motor, clamp=clamp, kinds=kinds, multi_axis=1, ng=0)

    def apply_auto_suffix(self):
        """自動で決まる記号を選んだ状態にする（人が表で選び直したものは、型式・モード・種類が変わるまで残る）。"""
        try:
            a = self.suffix_auto_args()
            SS.suffix(**a)
        except Exception:
            a = dict(motor="normal", clamp=False, kinds=[], multi_axis=1, ng=0)
        self.suffix_sel.__init__(**a)
        self._suffix_confirmed = False             # 型式・モードが変わったら、末尾はもう一度人が確かめる
        self._suffix_sync_panels()

    def make_suffix_panel(self, parent=None, tight=False):
        """機番末尾の表（SuffixPanel）。画面ごとに作るが、選んだ状態は1つを共有する。
        tight=True（通常画面）: 低い画面でも開いたまま収まるよう、行・見出しを詰める。"""
        p = SuffixPanel(parent, selection=self.suffix_sel, compact=True)
        from .serial_suffix_ui import COLUMNS, ROWS
        tbl = p.picker.tbl
        if tight:
            short = ["駆動K", "駆動KG", "正規", "正規G", "仮I", "仮IG"]     # 全文は吹き出し
            tbl.setVerticalHeaderLabels(short)
            for i, (_m, _c, full) in enumerate(ROWS):
                tbl.verticalHeaderItem(i).setToolTip(full.replace("\n", " "))
            abbr = {"傾斜完組\n慣らし後": "傾完\n慣後", "回転完組\n慣らし後": "回完\n慣後"}
            heads = [abbr.get(h) or (h if ("\n" in h or len(h) <= 2 or h.isascii() or h == "クローズ") else h[:2] + "\n" + h[2:]) for _k, _a, h in COLUMNS]
            tbl.setHorizontalHeaderLabels(heads)
            for i, (_k, _a, h) in enumerate(COLUMNS):
                tbl.horizontalHeaderItem(i).setToolTip(h.replace("\n", ""))
            tbl.horizontalHeader().setMinimumHeight(30)
            tbl.horizontalHeader().setMaximumHeight(34)
            tbl.verticalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Fixed)
            tbl.verticalHeader().setDefaultSectionSize(20)
            for i in range(tbl.rowCount()):
                tbl.setRowHeight(i, 20)
            tbl.verticalHeader().setMinimumWidth(48)
            tbl.horizontalHeader().setStyleSheet("QHeaderView::section{padding:0px;}")
            f = tbl.font(); f.setPointSizeF(max(f.pointSizeF() * 0.8, 6.0)); tbl.setFont(f)
            tbl.setMinimumHeight(34 + 6 * 20 + 4)
            tbl.setMaximumHeight(34 + 6 * 20 + 6)
        else:
            # 見出しは2文字ずつ折り返す（幅が狭くても切れない）
            heads = [(h if ("\n" in h or len(h) <= 3 or h == "クローズ") else h[:2] + "\n" + h[2:]) for _k, _a, h in COLUMNS]
            tbl.setHorizontalHeaderLabels(heads)
            tbl.horizontalHeader().setMinimumHeight(40)
            tbl.setMinimumHeight(235)                 # 行見出し（2行）が切れない高さ
        p.picker.changed.connect(self._suffix_changed)
        self._suffix_panels.append(p)
        return p

    def _fit_spin_widths(self, root):
        """数字の入力欄（開始・終了角度・範囲・刻み）の幅を、値と単位と上下ボタンが切れない広さにする。
        固定の上限（74 など）があると、150% の画面で -90.00 ° や /pt が切れた（会社PC 2026-11-25）。"""
        for sp in root.findChildren(QtWidgets.QAbstractSpinBox):
            need = sp.minimumSizeHint().width() + 22          # 文字の左右の余白ぶんも（hint だけでは「/pt」が切れた）
            if sp.minimumWidth() < need:
                sp.setMinimumWidth(need)
            if 0 < sp.maximumWidth() < 16777215 and sp.maximumWidth() < need:
                sp.setMaximumWidth(need + 8)

    def _fit_suffix_panel(self):
        """表を開いたままで窓の最小の高さが画面に収まらない画面だけ、表を畳む（見出しを押すと開く）。"""
        if not getattr(self, "_suffix_fit_pending", False):
            return
        self._suffix_fit_pending = False
        try:
            scr = QtWidgets.QApplication.primaryScreen()
            if scr is None:
                return
            avail = scr.availableGeometry().height()
            if self.minimumSizeHint().height() > avail:
                self.suffix_panel.setChecked(False)
                self.suffix_panel.as_dialog = True               # これ以後は、押しても表をここには広げない
                self.suffix_panel.setTitle("機番の末尾（ここを押すと表が別の窓で開きます）")
                self.suffix_panel.toggled.connect(self._open_suffix_dialog)     # 開いたままだと窓が画面に収まらないので、別の窓で選ぶ
                # 畳んだ枠も1段ぶん場所を取るので隠し、保存する名前の横のボタンから開く
                self.suffix_panel.setVisible(False)       # 開くのは、機番の下の「末尾」のボタンから
        except Exception:
            pass

    def _open_suffix_dialog(self, on):
        if not on:
            return False
        from .serial_suffix_ui import SuffixDialog
        self.suffix_panel.blockSignals(True)
        self.suffix_panel.setChecked(False)               # 表は窓の中には広げない
        self.suffix_panel.blockSignals(False)
        self.suffix_panel.picker.setVisible(False)
        dlg = SuffixDialog(self, self.e_machine.text().strip(), self.suffix_sel)
        from .serial_suffix_ui import COLUMNS
        tbl = dlg.picker.tbl                              # 別の窓の表は大きく見せる（見出しは2文字ずつ折り返す）
        tbl.setHorizontalHeaderLabels([(h if ("\n" in h or len(h) <= 3 or h == "クローズ") else h[:2] + "\n" + h[2:]) for _k, _a, h in COLUMNS])
        tbl.horizontalHeader().setMinimumHeight(56)
        tbl.setMinimumHeight(300)
        scr = QtWidgets.QApplication.primaryScreen()
        aw = scr.availableGeometry().width() if scr is not None else 1280
        ah = scr.availableGeometry().height() if scr is not None else 700
        dlg.resize(min(1100, aw - 40), min(460, ah - 60))
        dlg.picker.changed.connect(self._suffix_changed)
        before = (self.suffix_sel.motor, self.suffix_sel.clamp, list(self.suffix_sel.kinds),
                  self.suffix_sel.multi_axis, self.suffix_sel.ng)
        ok = dlg.exec() == QtWidgets.QDialog.Accepted
        if ok:
            attached = self.attached_suffix()
            if attached and self.suffix_sel.suffix() != attached:      # 表で選び直した: 機番に付いていた末尾は外す
                text = self.e_machine.text().strip()
                self.e_machine.setText(text[:text.upper().index(attached)])
            self._suffix_confirmed = True
        else:                                             # やめた: 窓の中で押したものは元に戻す
            m, c, k, ma, ng = before
            self.suffix_sel.motor, self.suffix_sel.clamp, self.suffix_sel.kinds = m, c, k
            self.suffix_sel.multi_axis, self.suffix_sel.ng = ma, ng
        self._suffix_sync_panels()
        return ok

    def _suffix_sync_panels(self):
        alive = []
        for p in self._suffix_panels:
            try:
                p.picker.sel = self.suffix_sel
                p.picker.spin_ng.blockSignals(True)
                p.picker.spin_ng.setValue(self.suffix_sel.ng)
                p.picker.spin_ng.blockSignals(False)
                p.picker._refresh()
                alive.append(p)
            except RuntimeError:                  # 閉じた画面の表
                pass
        self._suffix_panels = alive
        self.refresh_save_name()

    def _suffix_changed(self, *_):
        if self.sender() is not None and not isinstance(self.sender().window(), QtWidgets.QDialog):
            self._suffix_confirmed = True                 # 画面に広げた表で押した
        self._suffix_sync_panels()
        try:
            self._kind_from_serial_text(self.suffix_sel.suffix())
        except ValueError:
            pass

    def _kind_from_serial_text(self, text):
        """機番の欄や末尾の表で付けた記号（C／K…）から、まだ種類を選んでいなければ種類を選ぶ（取り込み側と同じ決め方）。
        人が選んだ種類は変えない。末尾の表の選びは消さない（apply_auto_suffix は呼ばない）。"""
        if not hasattr(self, "_kind_btns") or self.chosen_kind() or getattr(self, "_kind_user_none", False):
            return
        if not self.e_model.text().strip():
            return
        k = KR.kind_from_serial(text)
        if not k:
            return
        self.measure_kind = k
        self._kind_model = self.e_model.text().strip()
        self.refresh_kind_choices()
        if self.active_kind():
            self.on_model_entered()                 # 登録のある種類なら、その測り方を入れる
        self.statusBar().showMessage(f"機番の末尾から、測定の種類を「{KR.label(k)}」にしました（違えば押し直してください）", 15000)

    def attached_suffix(self):
        """機番の欄にもう付いている末尾（TY・CTY など）。付いていれば、末尾は重ねず、確かめも聞かない（2026-12-18 利用者）。"""
        e = getattr(self, "e_machine", None)
        return data_type.attached_suffix(e.text()) if e is not None else ""

    def _kind_from_attached(self):
        """開いたデータ: 機番の末尾から種類ボタンを合わせる。画面の条件は入れ替えない（ファイルの値のまま）。"""
        if not hasattr(self, "_kind_btns") or self.chosen_kind() or not self.e_model.text().strip():
            return
        k = KR.kind_from_serial(data_type.known_suffix(self.e_machine.text()))
        if not k:
            return
        self.measure_kind = k
        self._kind_model = self.e_model.text().strip()
        self.refresh_kind_choices()

    def _sync_suffix_button(self):
        b = getattr(self, "b_suffix_form", None)
        if b is None:
            return
        if self.attached_suffix():
            b.setText(f"末尾 {self.attached_suffix()}　選ぶ…")
            return
        try:
            sfx = self.suffix_sel.suffix()
        except ValueError:
            sfx = "?"
        b.setText(f"末尾 {sfx or 'なし'}　選ぶ…" if self._suffix_confirmed else f"末尾 {sfx or 'なし'}？　選ぶ…")

    def needs_input(self):
        """取込開始の前に人が入れる・確かめるもの（点滅させる欄）。"""
        need = [w for name, w in (("型式", self.e_model), ("機番", self.e_machine),
                                  ("名前", self.e_operator), ("測定温度", self.e_temp))
                if name in self.missing_required_fields()]
        if not self._suffix_confirmed and not self.attached_suffix() and hasattr(self, "b_suffix_form"):
            need.append(self.b_suffix_form)
        return need

    BLINK_ON = "background:#fde68a; border:2px solid #f59e0b; border-radius:4px;"
    BLINK_OFF = "border:2px solid #f59e0b; border-radius:4px;"

    def _blink_tick(self):
        """入れてほしい欄を、少し目立つように点滅させる（2026-12-05 利用者）。入れたら止まる。"""
        self._blink_on = not getattr(self, "_blink_on", False)
        need = set(self.needs_input()) if not self.is_capturing() else set()
        for w in (self.e_model, self.e_machine, self.e_operator, self.e_temp, getattr(self, "b_suffix_form", None)):
            if w is None:
                continue
            want = (self.BLINK_ON if self._blink_on else self.BLINK_OFF) if w in need else ""
            if w.styleSheet() != want:
                w.setStyleSheet(want)

    def _ask_suffix_before_start(self):
        """取込開始の前に、末尾をまだ確かめていなければ表の窓を出して聞く（2026-12-05 利用者）。やめたら始めない。"""
        if self._suffix_confirmed or self.attached_suffix():
            return True
        return bool(self._open_suffix_dialog(True))

    def save_file_no(self):
        """保存に使う名前（機番＋末尾）。斜線の組み合わせなどで作れないときは ValueError。"""
        machine = str(self.e_machine.text().strip())
        if self.attached_suffix():
            ng = self.suffix_sel.ng
            return machine + (f"-X{ng}" if ng else "")
        return machine + self.suffix_sel.suffix()

    def refresh_save_name(self):
        self._sync_suffix_button()
        lb = getattr(self, "lbl_save_name", None)
        if lb is None:
            return
        try:
            name = self.save_file_no()
            attached = self.attached_suffix()
            try:
                if self.is_tilt():
                    name += "_傾斜"           # 実際に保存されるCSVの名前の最後に付く（export.build_save_path）。表示と食い違わせない
            except Exception:
                pass
            undecided = not self.chosen_kind() and not getattr(self, "suffix_semi", False) and not getattr(self, "_suffix_confirmed", False)
            tail = "種類を選ぶと決まります" if undecided and not self.suffix_sel.suffix() else (self.suffix_sel.suffix() or 'なし')
            if attached:
                text = f"保存する名前: {name}（末尾 {attached} は機番に付いています）"
            elif not self.e_machine.text().strip():
                text = f"保存する名前: （機番を入れてください。末尾は {tail}）"
                raise _NoSerial(text)
            elif undecided and not self.suffix_sel.suffix():
                text = f"保存する名前: {name}（機番 {self.e_machine.text().strip() or '未入力'} ＋ 末尾は 種類を選ぶと決まります）"
            else:
                text = f"保存する名前: {name}（機番 {self.e_machine.text().strip() or '未入力'} ＋ 末尾 {self.suffix_sel.suffix() or 'なし'}）"
        except _NoSerial as e:
            text = str(e)
        except ValueError as e:
            text = f"保存する名前を作れません: {e}"
        full = text                     # 「名前の区別は仮です…」は作る側の覚え書きなので画面に出さない（写真の矛盾 B16）
        lb.setText(full)
        alive = []
        for x in getattr(self, "_save_name_labels", []):          # ほかの画面（はじめてモード）の名前の表示も同じ文にそろえる
            try:
                x.setText(full)
                alive.append(x)
            except RuntimeError:
                pass
        self._save_name_labels = alive

    def register_save_name_label(self, label):
        """保存する名前を出すラベルを登録する（末尾が変わるたびに、ここで一斉に更新する）。"""
        self._save_name_labels = getattr(self, "_save_name_labels", []) + [label]
        self.refresh_save_name()

    def _axis_tilt(self):
        """いまのモードが傾斜か（画面ができる前は回転）。"""
        try:
            return bool(self.is_tilt())
        except Exception:
            return False

    @property
    def measure_kind(self):
        return self.kind_by_axis.get(self._axis_tilt(), "")

    @measure_kind.setter
    def measure_kind(self, v):
        self.kind_by_axis[self._axis_tilt()] = v or ""
        if hasattr(self, "lbl_axis_state"):            # 駆動装置かどうかで、2軸の帯の文が変わる
            self._sync_axis_caution()

    def active_kind(self, tilt=None):
        """いま使う測定の種類（tilt を渡すと、その軸のもの）。型式に種類の登録が無ければ ""（今までどおり）。"""
        tilt = self._axis_tilt() if tilt is None else bool(tilt)
        k = self.kind_by_axis.get(tilt, "")
        if k and k in KR.kinds_for(getattr(self, "kind_table", None), self.e_model.text().strip(), tilt):
            return k
        return ""

    def is_closed_measure(self):
        """クローズ（フルクロ）で測っているか。作業標準「クローズは自動補正せず、出た値をそのまま使う」（2026-12-14 利用者:
        傾斜も回転も）。保存（.BS/.KS）の精度と画面の任意誤差で、傾き補正をやめる。種類が決まっていないときは補正する（今までどおり）。"""
        try:
            kind = self.chosen_kind()
            semi = KR.is_semi(kind) or bool(getattr(self, "suffix_semi", False))
            return kind == "フル・スケール付き" and not semi
        except Exception:
            return False

    def chosen_kind(self, tilt=None):
        """人が選んだ（または機械の1815で先に選んだ）測定の種類。登録が無い種類でも返す（保存のCSV・機番の末尾に使う）。
        測り方を表から入れるのは active_kind（登録のある種類だけ）。"""
        tilt = self._axis_tilt() if tilt is None else bool(tilt)
        k = self.kind_by_axis.get(tilt, "")
        return k if k in KR.K.KINDS else ""

    def refresh_kind_choices(self):
        """画面の型式・モードに合わせて、種類の選び方（ボタン）を作り直す。型式が入っていれば、3つの種類を必ず出す
        （登録のある種類は ● を付ける）。型式を手で入れたとき、登録が1つだけなら自動で選ぶ。複数なら機械の1815（読めたとき）→前回使ったもの。
        登録が無い型式は、機械の1815（フル→フルクロ／セミ→モーター）で先に選んでおく（人は選び直すだけ）。"""
        if not hasattr(self, "cmb_kind"):
            return
        model = self.e_model.text().strip()
        kinds = KR.kinds_for(self.kind_table, model, self.is_tilt())
        if model != getattr(self, "_kind_model", None):
            if getattr(self, "_kind_model", None) is not None:
                self.measure_scale = ""           # 特殊な条件（条件の名前）も標準に戻す
                # 別の型式に替えた: 前の型式の選びを持ち越さない。回転・傾斜の両方（今の軸だけ消していて、
                # もう片方の軸の「駆動装置」が次の型式に残っていた。2026-12-12 本物の画面）。now が全部「まだ」に戻す
                self.now.set_model(model)
                try:                                # 測り方（回転／傾斜）は主画面の選びのまま。消すと製品の頁で聞き直していた（2026-12-12 写し直し）
                    self.now.set(tilt=self.is_tilt(),
                                 what="repeat" if self.is_repeat() else ("both" if self.is_combined() else "division"))
                except Exception:
                    pass
                for _t in (False, True):
                    self.kind_by_axis[_t] = ""
            else:
                self.now.model = model
            self._kind_model = model
            self._kind_user_none = False
        if not model:
            self.measure_kind = ""
        last = (self.settings.get("last_kinds") or {}).get(model.upper(), "") if hasattr(self.settings, "get") else ""
        if kinds and not self.measure_kind and not self._kind_user_none:
            self.measure_kind = KR.pick_kind(kinds, getattr(self, "machine_closed_loop", None), last)
        if model and not kinds and not self.measure_kind and not self._kind_user_none:
            self.measure_kind = KR.kind_from_loop(getattr(self, "machine_closed_loop", None), last)
        self.cmb_kind.blockSignals(True)
        self.cmb_kind.clear()
        if kinds:
            self.cmb_kind.addItem("（選ばない・今までの登録）", "")
            for k in kinds:
                self.cmb_kind.addItem(KR.label(k), k)
            self.cmb_kind.setCurrentIndex(max(0, self.cmb_kind.findData(self.measure_kind)))
        self.cmb_kind.blockSignals(False)
        self.l_kind.setVisible(False)
        self.cmb_kind.setVisible(False)
        self._rebuild_kind_buttons(kinds if not model else list(KR.K.KINDS), registered=kinds)

    def _rebuild_kind_buttons(self, kinds, registered=None):
        registered = list(kinds if registered is None else registered)
        self._kind_registered = [k for k in kinds if k in registered]     # 知らせの帯が「種類を選んで」と言うため
        lay = self._kind_btn_lay
        while lay.count():
            it = lay.takeAt(0)
            old = it.widget()
            if old is not None:
                old.hide()                               # 消すのは後でも、すぐ見えなくする（古いボタンが重なって見えないように）
                old.deleteLater()
        self._kind_btns = {}
        self.kind_btn_box.setVisible(bool(kinds))
        if not kinds:
            if getattr(self, "cmb_variant", None) is not None:
                self.cmb_variant.setVisible(False)
            return
        loop = getattr(self, "machine_closed_loop", None)
        head = QtWidgets.QLabel("測定の種類" + (f"（機械の今の設定: {loop}クロ）" if loop in ("フル", "セミ") else ""))
        head.setToolTip("機械につながっていれば、パラメータ 1815 を読んで、フルクロ／セミクロを先に選んでおきます。違えば押し直してください。"
                        "● はこの型式・種類の測り方が登録されているものです。")
        lay.addWidget(head, 0, 0, 1, 2)
        # 「今まで」では何のことか分からない→「今の値のまま」（種類を選ばず、画面の今の値・会社の一覧などで測る）
        for key, text in [("", "今の値のまま")] + [(k, ("●" if k in registered else "") + KR.label(k)) for k in kinds]:
            b = QtWidgets.QPushButton(text)
            b.setCheckable(True)
            b.setStyleSheet("QPushButton{padding:2px 4px;}"
                            "QPushButton:checked{background:#16864C; color:white; font-weight:bold; border:1px solid #0E5A32;}")
            b.setMinimumWidth(b.fontMetrics().horizontalAdvance(text) + 16)     # 文字が切れない幅（狭い枠では2段に並ぶ）
            b.setChecked(key == self.measure_kind)
            tip = KR.HINT.get(key) or "種類を選ばず、今までの登録で測ります。"
            if key:
                tip += ("\n● この型式・種類の測り方が登録されています（押すと入ります）。" if key in registered else
                        "\nこの型式・種類の測り方は、まだ登録がありません（今の測り方で測れます。［この型式・種類で登録］で次から入ります）。")
            b.setToolTip("測定の種類: " + tip)
            b.clicked.connect(lambda _c=False, k=key: self._on_kind_button(k))
            self._kind_btns[key] = b
            n = len(self._kind_btns) - 1
            lay.addWidget(b, 1 + n // 2, n % 2)             # 2つずつ並べる（0行目は見出し）
        self.b_kind_register = QtWidgets.QPushButton("この型式・種類で登録")
        self.b_kind_register.setStyleSheet("padding:2px 4px;")
        self.b_kind_register.setToolTip("いま画面に入っている測定条件を、この型式・選んだ種類の測り方として"
                                        "測定条件_種類別.xlsx に登録します（規格の欄・ほかの種類は触りません）")
        self.b_kind_register.clicked.connect(lambda _c=False: self.register_kind_here())
        self.b_kind_register.setVisible(bool(self.chosen_kind()))
        n = len(self._kind_btns)
        lay.addWidget(self.b_kind_register, 1 + n // 2, n % 2, 1, 2 if n % 2 == 0 else 1)
        # 同じ型式・同じ種類の特殊な条件（条件の名前）。名前つきの登録があるときだけ、測定条件の「モード」の横に選ぶ欄を出す
        cmb = getattr(self, "cmb_variant", None)
        if cmb is not None:
            kind = self.chosen_kind()
            names = KR.K.variants_of(self.kind_table, self.e_model.text().strip(), self._axis_tilt(), kind) if kind else []
            cmb.blockSignals(True)
            cmb.clear()
            for v in names:
                cmb.addItem("条件: " + (v or "標準"), v)
            cmb.setCurrentIndex(max(0, cmb.findData(self.measure_scale)))
            cmb.blockSignals(False)
            cmb.setVisible(bool(names) and names != [""])
        lay.setColumnStretch(2, 1)

    def _show_register_button(self, on):
        b = getattr(self, "b_kind_register", None)
        if b is not None:
            try:
                b.setVisible(bool(on) or bool(self.chosen_kind()))
            except RuntimeError:
                pass

    def _remember_operator(self):
        """名前（測定者）を覚える。次に開いたとき初めから入っている（打ち直せる）。"""
        name = self.e_operator.text().strip()
        try:
            if name and self.settings.get("last_operator") != name:
                self.settings["last_operator"] = name
                save_settings(self.settings)
        except Exception:
            pass

    def _on_variant(self, name):
        """特殊な条件（条件の名前）を選んだ: その行の条件を入れる。保存の CSV にも名前を残す。"""
        self.measure_scale = name or ""
        self.on_model_entered()
        self.statusBar().showMessage(f"条件「{name or '標準'}」を入れました", 10000)

    def _on_kind_button(self, kind):
        self._kind_user_none = not kind
        self.measure_scale = ""                       # 種類を替えたら、特殊な条件は標準に戻す
        self.measure_kind = kind or ""
        if kind:
            try:
                lk = dict(self.settings.get("last_kinds") or {})
                lk[self.e_model.text().strip().upper()] = kind
                if self.settings.get("last_kinds") != lk:
                    self.settings["last_kinds"] = lk
                    save_settings(self.settings)            # 次に開いたときも、この型式はこの種類から（選び直せる）
            except Exception:
                pass
        self.refresh_kind_choices()
        self.apply_auto_suffix()
        self.on_model_entered()

    def _on_kind_combo(self, _i):
        self.measure_kind = self.cmb_kind.currentData() or ""
        self.on_model_entered()

    def set_measure_kind(self, kind, tilt=None):
        """はじめてモードなどから、測定の種類を入れる。tilt を渡すと、その軸（回転/傾斜）の種類として入れる
        （2軸の製品で、回転と傾斜の種類が違うことがあるため。今の軸でなければ、入れるだけで画面の値は変えない）。"""
        if tilt is not None and bool(tilt) != self._axis_tilt():
            self.kind_by_axis[bool(tilt)] = kind or ""
            return
        self.measure_kind = kind or ""
        self._kind_model = self.e_model.text().strip()      # この型式での選び（型式が替わった扱いにしない）
        self._kind_user_none = not kind
        self.refresh_kind_choices()
        self.apply_auto_suffix()
        self.on_model_entered()

    def _apply_kind_conditions(self, text):
        """種類を選んでいるとき、その種類の測り方を画面へ入れる。使ったら True（今までの登録は使わない）。
        刻みが決まらないときは、何も入れず理由を出す（黙って 10° などにしない）。"""
        kind = self.active_kind()
        self._kind_vs_list = None
        self._reg_blank = []
        if not kind:
            if getattr(self, "lbl_kind_source", None) is not None:
                self.lbl_kind_source.setVisible(False)
            return False
        tilt = self.is_tilt()
        self._kind_vs_list = None
        self._reg_blank = []
        rec, p, err = KR.resolve(self.kind_table, text, tilt, kind, self.measure_scale)
        if rec is None or err:
            self.statusBar().showMessage(f"{text} {KR.label(kind)}: {err or '測り方が登録されていません'}", 20000)
            self._show_register_button(True)               # 止めた: 登録（または Excel の直し）へ進めるように
            return True
        self._show_register_button(False)
        self._reg_applied = True
        self._reg_blank = []                              # 登録に空欄の所（初めの値で測る）→ 測る前の点検に出す
        if not self.is_repeat() and not p.get("_note"):
            self._reg_blank = [n for c, n in (("ウォーム刻み", "ウォーム刻み"), ("ウォーム範囲", "ウォーム範囲"))
                               if not KR.K._s(rec.get(c))]
        self.master_cond = None
        base_j = find_entry(self.masters["judgement"], text) if (self.masters and not tilt) else None
        # 精度の合否は、まとまりごとに決める（種類の行 → 種類なしの行 → 回転だけ合否判定.csv）。傾斜は回転の値を引き継がない
        jr = KR.K.resolve_judgement(self.kind_table, text, tilt, kind, self.measure_scale, base_j)
        self.master_judge = jr["judge"]
        self._kind_source_text(kind, jr, tilt)
        msgs = [f"{KR.label(kind)}の測り方を適用しました"]
        if jr["via"]:
            msgs.append(jr["via"])
        msgs += jr["problems"]
        if tilt and not self.master_judge:
            msgs.append("傾斜の規格が未登録です（傾斜の合否は出しません）")
        elif not tilt and not self.master_judge:
            msgs.append("規格が登録されていません（合否は出しません）")
        if not self.is_repeat():
            if tilt:
                self.e_wstart.setValue(p["wheel_start"])
                self.e_wend.setValue(p["wheel_end"])
                self._tilt_range_ok = True
            self.e_wheel.setValue(p["wheel_pitch"])
            self.e_worm.setValue(p["worm_pitch"])
            self.e_range.setValue(p["worm_range"])
            self.e_start.setValue(p["worm_start"])
            self._populate_order_list(["wheel_cw", "wheel_ccw"] if p.get("no_worm") else None)     # ウォームを測らない登録
            msgs.append(f"ホイール{p['wheel_pitch']:g}°刻み" + (f"（{p['_note']}）" if p.get("_note") else ""))
            self._kind_vs_list = None if tilt else self._compare_with_list(text, kind, p)
        if self.is_repeat() or self.is_combined():
            r = KR.K.repeat(rec)
            if r:
                self._tilt_rep_guess = False
                self.e_blocks.setValue(r["blocks_n"])
                self.e_repeats.setValue(r["repeats"])
                self.e_rstart.setValue(r["start"])
                self.e_rend.setValue(r["end"])
                msgs.append(f"再現性 {r['blocks_n']}箇所×{r['repeats']}回")
            else:
                msgs.append("この種類の再現性は登録されていません" +
                            ("（傾斜: 位置は分割の範囲の中にしました）" if self._tilt_repeat_from_division() else ""))
        self.statusBar().showMessage(f"{text} " + "・".join(msgs), 15000)
        return True

    def _compare_with_list(self, text, kind, p):
        """種類別の登録で入れた回転の刻みが、同じ型式の会社の一覧（今まで＝ユーザー回転条件 → 測定条件.csv）と違えば、その文。
        どちらが正しいかは決めない（黙ってどちらかにしない。2026-12-12 TWA-200 でウォームが 0〜12°/0.6° と 0〜7.2°/0.36° の2通り出た）。"""
        from .masters import user_condition_params
        try:
            user = (self.masters or {}).get("user_rotary", {}).get(text.upper())
            if user:
                q, src = user_condition_params(user, tilt=False), "ユーザー登録"
            else:
                cond = find_entry((self.masters or {}).get("conditions") or {}, text)
                if not cond:
                    return None
                q, src = condition_params(cond, None), "会社の一覧"
        except Exception:
            return None

        def same(a, b):
            return a is None or b is None or abs(float(a) - float(b)) < 1e-6

        def pts(rng, step):
            try:
                return f"（{int(round(float(rng) / float(step))) + 1}点）"
            except Exception:
                return ""
        parts = []
        if not same(p.get("wheel_pitch"), q.get("wheel_pitch")):
            parts.append(f"ホイール {p['wheel_pitch']:g}°ごと／{q['wheel_pitch']:g}°ごと")
        if not (same(p.get("worm_pitch"), q.get("worm_pitch")) and same(p.get("worm_range"), q.get("worm_range"))):
            parts.append(f"ウォーム 0〜{p['worm_range']:g}°を{p['worm_pitch']:g}°ごと{pts(p['worm_range'], p['worm_pitch'])}"
                         f"／0〜{q.get('worm_range', 0):g}°を{q.get('worm_pitch', 0):g}°ごと{pts(q.get('worm_range'), q.get('worm_pitch'))}")
        if not parts:
            return None
        return (f"{KR.label(kind)}の登録と{src}で測り方が違います: " + "・".join(parts) +
                f"（前が{KR.label(kind)}の登録・後が{src}）。今は{KR.label(kind)}の登録で入れています。過去の測定ファイルで、どちらが合っているか確かめてください。")

    def warn_missing_masters(self):
        """型式マスタ（測定条件/合否判定）が指定の場所に無ければ、はっきり警告する。"""
        missing = missing_masters(self.settings)
        if not missing:
            return
        lines = "\n".join(f"・{label}：{path}" for label, path in missing)
        QtWidgets.QMessageBox.warning(
            self, "型式マスタが見つかりません",
            "次の型式マスタが指定の場所にありません。\n"
            "このままだと型式の自動適用・合否判定ができません。\n"
            "「設定」でCSVの場所を確認してください。\n\n" + lines,
        )

    def show_kind_conditions(self, model=None, tilt=None):
        """測定条件の種類別の登録（kind_conditions_ui.KindConditionDialog）。型式は今の画面の型式を先に入れる。"""
        from .kind_conditions_ui import KindConditionDialog
        if model is None or isinstance(model, bool):
            model = self.e_model.text().strip() if hasattr(self, "e_model") else ""
        KindConditionDialog(self, self.settings, model=model or "", tilt=tilt).exec()
        self.reload_kind_table()          # 登録し直したあとの表を読み直す（問題があれば状態欄に出る）
        if self.active_kind():
            self.on_model_entered()

    def show_model_overview(self, model=None):
        """型式ごとの登録を1枚で見る（model_overview_ui）。「まだ」を押すと、その型式の登録の窓へ。"""
        from .model_overview_ui import ModelOverviewDialog
        if model is None or isinstance(model, bool):
            model = self.e_model.text().strip() if hasattr(self, "e_model") else ""
        ModelOverviewDialog(self, self.settings, model=model, open_register=self.show_kind_conditions).exec()

    def kind_screen_values(self):
        """その場の測定条件（画面の値）を、種類別の表の欄にしたもの。分割・再現性は今のモードで要る分だけ。"""
        tilt = self.is_tilt()
        vals = self.easy_cond_get()
        rep_on = self.is_repeat() or self.is_combined()
        rec = KR.screen_row(tilt, vals, division=not self.is_repeat(), repeat=rep_on)
        model, kind = self.e_model.text().strip(), self.chosen_kind()
        if tilt and model and kind:                       # ウォームを測らない登録: ウォームの欄は比べない・書かない
            cur, _p, _e = KR.resolve(self.kind_table, model, True, kind, self.measure_scale)
            if cur is not None and KR.K.params(cur, True).get("no_worm"):
                for k in ("ウォーム刻み", "ウォーム範囲", "ウォーム開始"):
                    rec.pop(k, None)
        if self.measure_scale:
            rec[KR.K.VARIANT] = self.measure_scale        # 選んでいる特殊な条件の行に書く（標準の行は触らない）
        return rec

    def register_kind_here(self, ask=True):
        """［この型式・種類で登録］: いまの測定条件を、型式＋選んだ種類で 測定条件_種類別.xlsx に登録する。
        同じ型式・種類の行があれば、画面にある欄だけ書き換える（聞いてから）。戻り値: 登録したら True。"""
        model = self.e_model.text().strip()
        kind = self.chosen_kind()
        tilt = self.is_tilt()
        if not model or not kind:
            self.statusBar().showMessage("型式を入れ、測定の種類（モーター／駆動装置／フルクロ）を選んでから登録してください", 15000)
            return False
        rec = self.kind_screen_values()
        lines = "\n".join(f"・{k}: {v}" for k, v in rec.items())
        had = kind in KR.kinds_for(self.kind_table, model, tilt)
        if ask:
            q = (f"{model}（{'傾斜' if tilt else '回転'}）の {KR.label(kind)} の測り方として、いまの条件を登録します。\n\n{lines}\n\n"
                 + ("この型式・種類はもう登録があります。上の項目だけ書き換えます（規格の欄は変えません）。よいですか？" if had else
                    "次から、この型式でこの種類を選ぶだけで、この条件が入ります。よいですか？"))
            r = QtWidgets.QMessageBox.question(self, "この型式・種類で登録", q,
                                               QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                                               QtWidgets.QMessageBox.No if had else QtWidgets.QMessageBox.Yes)
            if r != QtWidgets.QMessageBox.Yes:
                return False
        try:
            path, _existed = KR.register_one(self.settings, model, tilt, kind, rec)
        except Exception as e:
            self.statusBar().showMessage(f"登録できませんでした: {e}", 20000)
            return False
        self.reload_kind_table()
        self.statusBar().showMessage(f"{model} {KR.label(kind)}（{'傾斜' if tilt else '回転'}）を登録しました: {path.name}", 15000)
        return True

    def easy_kind_state(self, tilt=None):
        """はじめてモードの「測り方」の段へ渡す、測定の種類の状態（tilt を渡すとその軸の分。無ければ今の軸）。
        {"model","kind":選んだ種類 or "","error":決まらない理由 or "","problems":表の問題の文,"tilt":bool,
         "kinds":[{"kind","label","hint","semi"}…]}"""
        model = self.e_model.text().strip()
        tilt = self._axis_tilt() if tilt is None else bool(tilt)
        kinds = KR.kinds_for(self.kind_table, model, tilt)
        cur = self.active_kind(tilt)
        err = ""
        if cur:
            _rec, _p, err = KR.resolve(self.kind_table, model, tilt, cur, self.measure_scale)
        return dict(model=model, kind=cur, error=err, problems=KR.problems_text(self.kind_table), tilt=tilt,
                    kinds=[dict(kind=k, label=KR.label(k), hint=KR.HINT.get(k, ""), semi=KR.is_semi(k)) for k in kinds],
                    chosen=self.chosen_kind(tilt),
                    all=[dict(kind=k, label=KR.label(k), hint=KR.HINT.get(k, ""), semi=KR.is_semi(k), registered=k in kinds)
                         for k in KR.K.KINDS])

    def easy_kind_axes(self):
        """種類の登録がある軸ごとの状態 [{"axis":"rotary"/"tilt","label":"回転"/"傾斜","state":easy_kind_state}…]。
        2軸の製品（回転にも傾斜にも登録がある）は2つ。回転・傾斜で別々に選べる。登録が無ければ空。"""
        out = []
        for tilt, axis, label in ((False, "rotary", "回転"), (True, "tilt", "傾斜")):
            st = self.easy_kind_state(tilt)
            if st["kinds"]:
                out.append({"axis": axis, "label": label, "state": st})
        return out

    def easy_set_kind(self, kind, tilt=None):
        self.set_measure_kind(kind, tilt)

    # ----- 連続測定（フルクロ → セミクロ。renzoku.py）。はじめてモードが呼ぶ。機械には書かない -----

    def easy_rz_plan(self):
        """この型式の測る予定。無ければ None。{"stages":[…],"continuous":bool,"problems":[…],"suffix":{工程:末尾}}。
        どの軸（回転・傾斜）にも、予定の種類の測り方が登録されているかと、フルとセミの保存名が同じにならないかも確かめる。"""
        from . import renzoku as RZ
        model = self.e_model.text().strip()
        plan = RZ.make_plan(self.kind_table, model, self.is_tilt())
        if plan is None:
            return None
        plan["suffix"] = {}
        if not plan["stages"]:
            return plan
        axes = [t for t in (False, True) if KR.kinds_for(self.kind_table, model, t)]
        if plan["continuous"] and not axes:
            plan["problems"].append("この型式は、種類別の測り方が未登録です")
        for t in axes:
            for st in plan["stages"]:
                label = "傾斜" if t else "回転"
                if st["kind"] not in KR.kinds_for(self.kind_table, model, t):
                    plan["problems"].append(f"{label}に「{KR.label(st['kind'])}」の測り方が登録されていません")
                else:
                    _r, _p, err = KR.resolve(self.kind_table, model, t, st["kind"], self.measure_scale)
                    if err:
                        plan["problems"].append(f"{label}: {err}")
        for st in plan["stages"]:
            try:
                plan["suffix"][st["stage"]] = SS.suffix(**self.suffix_auto_args(st["kind"]))
            except Exception as e:
                plan["problems"].append(f"{st['label']}の保存名の末尾を作れません: {e}")
        dup = RZ.save_name_conflict(list(plan["suffix"].values()))
        if dup:
            plan["problems"].append("フルとセミで、機番の末尾が同じになります（" + "・".join(f"「{d or 'なし'}」" for d in dup)
                                    + "）。フルの結果を上書きしてしまうので、このままでは測れません")
        plan["problems"] = list(dict.fromkeys(plan["problems"]))
        plan["continuous"] = bool(plan["continuous"] and not plan["problems"])
        plan["blocked"] = bool(plan["problems"])
        return plan

    def easy_rz_apply(self, stage):
        """連続測定の1工程を、測定の画面に入れる。種類は、登録のある軸（回転・傾斜）の両方に入れる。何を測るか（分割・再現性）も入れる。"""
        model = self.e_model.text().strip()
        axes = [t for t in (False, True) if KR.kinds_for(self.kind_table, model, t)]
        for t in axes:
            self.set_measure_kind(stage["kind"], t)
        tilt = self._axis_tilt() if (not axes or self._axis_tilt() in axes) else axes[0]
        self.easy_cond_mode(stage["ck"], tilt)

    def easy_machine_loop(self):
        """機械の今の検出器（フル／セミ）を読む。読むだけ。{"ok","stage":"full"/"semi"/None,"error"}。"""
        from . import easy_machine_in as M, focas_client, renzoku as RZ
        from .settings import app_dir
        factory = getattr(self, "_rz_client_factory", None) or (
            lambda st: focas_client.make_client(st, log_path=str(app_dir() / "focas_helper.log")))
        r = M.read_loop_state(self.settings, factory, port_open=getattr(self, "_rz_port_open", None))
        return {"ok": bool(r.get("ok")), "stage": RZ.stage_of_loop(r.get("state")), "error": r.get("error", "")}

    def easy_rz_discard(self):
        """次の工程のために、測った値を空にする（機番・型式はそのまま。保存したファイルは消さない）。"""
        self.discard_measurement()
        self._flow_saved_path = ""
        self.suffix_sel.ng = 0
        self._suffix_sync_panels()

    def easy_new_unit(self):
        """載せ替えて、次の1台。測った値と機番を空にする（型式・測り方は、そのまま）。"""
        self.discard_measurement()
        self._flow_saved_path = ""
        self.e_machine.setText("")
        self.suffix_sel.ng = 0
        self._suffix_sync_panels()

    def easy_open_kind_conditions(self, model="", tilt=None):
        """はじめてモードの「測り方」の段から、同じ登録画面を開く。"""
        self.show_kind_conditions(model or "", tilt=tilt)

    def show_condition_editor(self):
        """条件登録/編集ダイアログを開く（現在のモードに合った対象を初期選択）"""
        if self.is_repeat() or self.is_combined():
            target = "傾斜再現" if self.is_tilt() else "回転再現"
        else:
            target = "傾斜分割" if self.is_tilt() else "回転分割"
        ConditionRegistryDialog(self, target=target).exec()

    def show_past_data(self):
        PastDataDialog(self).exec()

    def show_analysis(self):
        AnalysisDialog(self).exec()

    def apply_ui_fonts(self):
        """基準フォントサイズに合わせて、強調表示（ガイド・主要ボタン等）を拡大する。

        QSSではなくアプリのフォント(pt)を基準にするので、設定の文字サイズに追従する。
        """
        app = QtWidgets.QApplication.instance()
        base = app.font().pointSize() if app else DEFAULT_FONT_PT
        if base <= 0:
            base = DEFAULT_FONT_PT
        guide_font = QtGui.QFont("monospace")
        guide_font.setPointSize(base + 2)
        guide_font.setBold(True)
        self.guide.setFont(guide_font)
        for button in (self.b_start,):               # 目立たせるのは取込開始だけ（上の段の作り直し 2026-11-25）
            bf = button.font()
            bf.setPointSize(base + 2)
            bf.setBold(True)
            button.setFont(bf)
        if hasattr(self, "top_scroll"):
            self._fit_top()
        if hasattr(self, "cond_scroll"):
            self._fit_cond_box()        # 窓を出す前に、低い画面むけの最低の高さにしておく（出したあとでは窓が縮まない）
        for label in (self.live, self.counts):
            lf = label.font()
            lf.setPointSize(max(base - 1, 8))
            label.setFont(lf)
        # 測定情報・測定条件・精度結果は少し大きめにして読みやすく（+1）。
        # 大きくしすぎると上段が高くなりグラフを圧迫するので控えめにする。
        for w in (self.info_group, self.cond_group, self.table_series,
                  self.table_series2, self.table_misc):
            wf = w.font()
            wf.setPointSize(base + 1)
            w.setFont(wf)
        # フォント変更後に右カラムの幅と各表の高さを実寸へ合わせ直す
        # （幅だけだと、行が新フォントで高くなったとき固定高が足りず最終行が切れる）
        QtCore.QTimer.singleShot(0, self._shrink_result_tables)
        # 測定順リストと測定条件の高さも新フォントの実寸に合わせ直す
        QtCore.QTimer.singleShot(0, self._fit_order_list)
        QtCore.QTimer.singleShot(0, self._fit_cond_box)

    def current_result_rows(self, digits=None):
        """表示中データの (項目, 値) 行（印刷・分析で使う。画面と同じ内容）。

        分割系は系列指標＋総合バックラッシ（画面と同じく総合のみ。真の最大最小・
        総合判定は出さない）＋主点・傾き判定＋（複合なら）再現性。
        再現性単独は各ブロックの範囲。
        """
        if not self.has_view_data():
            return []
        dp = self.sec_digits() if digits is None else digits
        if self.view_kind == "repeat":
            rsum = repeatability_summary(self.rep_points, self.rep_data)
            return list(repeat_result_rows(rsum, dp))
        summary, _ = summarize(self.data, self.applied_blcorr)
        rows = list(series_rows(summary, dp))
        rows.extend(self.compact_misc_rows(summary, dp))
        rows.extend(self.main_grid_rows())
        rows.extend(self.slope_judgement_rows(summary, dp))
        if self.is_tilt():
            rows.extend(self.tilt_accuracy_rows())
        if self.is_combined() and self.rep_data:
            rows.append(("― 再現性 ―", ""))
            rows.extend(repeat_result_rows(
                repeatability_summary(self.rep_points, self.rep_data), dp))
        return rows

    def current_series_devs(self):
        """表示中(分割)データの {系列: (指令角度list, 偏差list)}。

        再現性モードやデータ無しのときは None。
        """
        if not self.has_view_data() or self.view_kind == "repeat":
            return None
        _, devs = summarize(self.data, self.applied_blcorr)
        return {k: (t.tolist(), d.tolist()) for k, (t, d) in devs.items()}

    def refresh_master_refs(self):
        """型式に対応するマスタ参照だけ更新する（入力欄は書き換えない。ロード用）。

        傾斜系は回転マスタを参照しない（判定・測定順の誤用防止）。
        """
        text = self.e_model.text().strip()
        if not self.masters:
            return
        if self.is_tilt():
            self.master_cond = None
            self.master_judge = None
            return
        self.master_cond = find_entry(self.masters["conditions"], text)
        self.master_judge = find_entry(self.masters["judgement"], text)

    def _on_model_typed(self):
        """型式を手で入れ終えた。別の型式に替えたなら、前の型式の測定条件を初めの値にもどしてから登録を入れる
        （登録の無い型式に、前の製品の刻み・主点評価などが残らないように。はじめてモードと同じ。2026-12-12）。"""
        model = self.e_model.text().strip().upper()
        prev = getattr(self, "_model_seen", None)
        if prev is not None and model and model != prev and not self.is_capturing():
            self.easy_reset_conditions()
        self.on_model_entered()

    def on_model_entered(self):
        """型式入力で測定条件を自動適用する（中身は _apply_model_conditions）。そのあと、登録が無い・登録と違う、の知らせを出し直す。"""
        self._reg_applied = False
        self._model_seen = self.e_model.text().strip().upper()
        self._apply_model_conditions()
        try:
            self._snap_registered()
        except Exception:
            pass

    def _apply_model_conditions(self):
        """型式入力で測定条件を自動適用する。

        分割条件（分割系モードのみ）と再現条件（再現/合体モードのみ）を、
        回転・傾斜で別マスタから別々に適用する（条件の誤用を防ぐ）。
        """
        text = self.e_model.text().strip()
        self.refresh_kind_choices()
        self._show_kind_problems()
        self.apply_auto_suffix()                   # 型式・種類から、機番の末尾の自動の記号を選び直す
        if text and self._apply_kind_conditions(text):
            return
        if not self.masters or not text:
            return
        key = text.upper()
        if not self.is_repeat():
            self._apply_division_conditions(key, text)
        if self.is_repeat() or self.is_combined():
            self._apply_repeat_conditions(key)

    # ----- 登録が無い・登録と違う・保存したあと、の知らせ（通常の画面。はじめてモードと同じ決まり。2026-12-12 利用者）-----
    _COND_NAMES = {"wheel": "ホイール刻み", "worm": "ウォーム刻み", "range": "ウォーム範囲", "start": "ウォーム開始",
                   "wstart": "開始角度", "wend": "終了角度", "blocks": "再現の箇所数", "repeats": "再現の回数",
                   "rstart": "再現開始", "rend": "再現終了"}

    def _build_note_band(self):
        self.band_note = QtWidgets.QFrame()
        self.band_note.setObjectName("noteBand")
        h = QtWidgets.QVBoxLayout(self.band_note)
        h.setContentsMargins(6, 4, 6, 6)
        h.setSpacing(4)
        self.lbl_note = QtWidgets.QLabel("")
        self.lbl_note.setWordWrap(True)
        h.addWidget(self.lbl_note, 0)
        self._note_btns = []
        self._note_fns = [None, None, None]
        for _i in range(3):
            b = QtWidgets.QPushButton("")
            b.setStyleSheet("padding:2px 6px;")
            b.setVisible(False)
            b.clicked.connect(lambda _c=False, i=_i: self._note_fns[i] and self._note_fns[i]())
            h.addWidget(b, 0)
            self._note_btns.append(b)
        self.band_note.setVisible(False)
        self._note_key = None
        self._reg_snap = None
        self._reg_ack = None
        self._after_save = None
        return self.band_note

    def _cond_keys(self):
        keys = []
        if not self.is_repeat():
            keys += ["wheel", "worm", "range", "start"] + (["wstart", "wend"] if self.is_tilt() else [])
        if self.is_repeat() or self.is_combined():
            keys += ["blocks", "repeats", "rstart", "rend"]
        return keys

    def _note_state_key(self):
        return (self.e_model.text().strip().upper(), self.current_mode(), self.chosen_kind())

    def _snap_registered(self):
        """型式・測り方・種類で登録の値が入ったら、その値を覚える（手で変えたら知らせるため）。入らなければ None。"""
        if not hasattr(self, "band_note"):
            return
        if not getattr(self, "_note_wired", False):
            self._note_wired = True
            for a in self._EASY_COND.values():
                getattr(self, a).valueChanged.connect(lambda *_: self._refresh_note())
        key = self._note_state_key()
        if self._after_save is not None and self._after_save.get("key") != key:
            self._after_save = None                         # 型式・測り方・種類を替えた: 保存したあとの知らせは片づける
        if getattr(self, "_reg_applied", False):
            got = self.easy_cond_get()
            self._reg_snap = {k: got[k] for k in self._cond_keys()}
        else:
            self._reg_snap = None
        self._note_key = key
        self._refresh_note()
        b = getattr(self, "better", None)                    # 測る前の点検も、型式・種類を入れたすぐあとに出し直す（1秒待たない）
        if b is not None:
            try:
                b.tick()
            except Exception:
                pass

    def _note_show(self, text, color, buttons):
        bg, fg, bd = {"warn": ("#fef9c3", "#713f12", "#facc15"), "info": ("#e0f2fe", "#0c4a6e", "#7dd3fc"),
                      "ok": ("#dcfce7", "#14532d", "#86efac")}[color]
        self.band_note.setStyleSheet(f"QFrame#noteBand{{background:{bg}; border:1px solid {bd}; border-radius:4px;}}"
                                     f"QLabel{{color:{fg}; font-weight:bold; border:none;}}")
        self.lbl_note.setText(text)
        self.lbl_note.setToolTip(text)
        for i, b in enumerate(self._note_btns):
            if i < len(buttons):
                label, fn = buttons[i]
                b.setText(label)
                self._note_fns[i] = fn
                b.setVisible(True)
            else:
                self._note_fns[i] = None
                b.setVisible(False)
        self.band_note.setVisible(True)

    def _note_hide(self):
        if hasattr(self, "band_note"):
            self.band_note.setVisible(False)

    def _axis_mode_text(self):
        return ("傾斜" if self.is_tilt() else "回転") + ("の再現性" if self.is_repeat() else "の分割と再現性" if self.is_combined() else "の分割")

    def _reg_diffs(self):
        if not self._reg_snap:
            return []
        now = self.easy_cond_get()
        return [(k, self._reg_snap[k], now.get(k)) for k in self._reg_snap if abs(float(now.get(k)) - float(self._reg_snap[k])) > 1e-9]

    def _refresh_note(self):
        if not hasattr(self, "band_note"):
            return
        try:
            if self.is_capturing():
                self._note_hide()
                return
        except Exception:
            pass
        model = self.e_model.text().strip()
        if self._after_save is not None:
            a = self._after_save
            self._note_show(a["text"], a.get("color", "ok"), a["buttons"])
            return
        if not model or self._note_key != self._note_state_key():
            self._note_hide()
            return
        if self._reg_snap is None:
            if self._reg_ack == self._note_key:
                self._note_hide()
                return
            regs = [k for k in getattr(self, "_kind_registered", []) if k in getattr(self, "_kind_btns", {})]
            if not self.chosen_kind() and regs:
                # 種類ごとの登録はある。種類を選べば、その測り方が入る（「登録がありません」と言わない）
                self._note_show(f"{model} は、測定の種類ごとに測り方の登録があります。どれで測るか選んでください。",
                                "warn", [(f"{KR.label(k)}で測る", (lambda kk=k: self._on_kind_button(kk))) for k in regs[:3]])
                return
            self._note_show(f"{model}（{self._axis_mode_text()}）は、測り方の登録がありません。",
                            "warn", [("登録する", self._note_register_new), ("今回だけ手で入れる", self._note_manual)])
            return
        ck = self.chosen_kind()
        if self._pick_pending():
            # 種類ごとの登録があるのに、種類を選ばないまま「今までの登録」の値が入っている。どの種類で測るかを聞く
            regs = [k for k in getattr(self, "_kind_registered", []) if k in getattr(self, "_kind_btns", {})]
            self._note_show(f"{model} は、測定の種類ごとに測り方の登録があります。今は、種類を選ばないときの値が入っています。"
                            "どの種類で測るか選んでください。",
                            "warn", [(f"{KR.label(k)}で測る", (lambda kk=k: self._on_kind_button(kk))) for k in regs[:2]]
                            + [("今の値で測る", self._note_pick_ok)])
            return
        if ck and not self.active_kind() and self._reg_ack != ("legacy",) + tuple(self._note_key or ()):
            # 選んだ種類の登録は無く、今までの登録（会社の一覧）の値が入っている。黙って別の種類の値で測らせない（12-06）
            self._note_show(f"{model} の{KR.label(ck)}の測り方は、まだ登録がありません。今は会社の一覧の値が入っています。",
                            "warn", [("登録する", self._note_register_new),
                                     ("今の値で測る", self._note_legacy_ok)])
            return
        diffs = self._reg_diffs()
        if not diffs:
            vs = getattr(self, "_kind_vs_list", None)
            if vs and self._reg_ack != ("vs",) + tuple(self._note_key or ()):
                self._note_show(vs, "warn", [("今までの登録で測る", lambda: self._on_kind_button("")),
                                             ("登録を開いて直す", self._note_register_new),
                                             ("このまま測る", self._note_vs_ok)])
                return
            self._note_hide()
            return
        fmt = lambda v: f"{float(v):g}"                                   # noqa: E731
        text = "登録と違います: " + "・".join(f"{self._COND_NAMES.get(k, k)} {fmt(a)}→{fmt(b)}" for k, a, b in diffs)
        if self.statusBar().currentMessage() != text:
            self.statusBar().showMessage(text, 15000)                    # 下の帯も今の値に（「…10°刻みを適用」のままにしない）
        self._note_show(text, "warn", [("登録の値に戻す", self._note_revert), ("この条件で登録し直す", self._note_register_here)])

    def _pick_pending(self):
        """種類ごとの登録があり、種類をまだ選んでいない（人が「今の値で測る」と言ってもいない）か。"""
        regs = [k for k in getattr(self, "_kind_registered", []) if k in getattr(self, "_kind_btns", {})]
        return bool(regs) and not self.chosen_kind() and self._reg_ack != ("pick",) + tuple(self._note_key or ())

    def _note_pick_ok(self):
        self._reg_ack = ("pick",) + tuple(self._note_key or ())
        self._refresh_note()
        try:
            self.better.tick()
        except Exception:
            pass

    def _note_legacy_ok(self):
        """選んだ種類の登録は無いが、今入っている（今までの登録の）値で測る。"""
        self._reg_ack = ("legacy",) + tuple(self._note_key or ())
        self._note_hide()

    def _note_vs_ok(self):
        """種類別の登録と会社の一覧の違いを見たうえで、このまま（種類別の登録で）測る。"""
        self._reg_ack = ("vs",) + tuple(self._note_key or ())
        self._note_hide()

    def _note_register_new(self):
        """登録が無い: 測定条件の登録（種類別）の窓を、この型式で開く。登録したら、その値を入れる。"""
        self.show_kind_conditions(self.e_model.text().strip())
        self.on_model_entered()

    def _note_manual(self):
        """今回だけ手で入れる（登録しない）。知らせを片づけ、最初の欄へ。保存のあとで登録もできる。"""
        self._reg_ack = self._note_key
        self._note_hide()
        (self.e_wstart if self.is_tilt() and not self.is_repeat() else self.e_blocks if self.is_repeat() else self.e_wheel).setFocus()
        self.statusBar().showMessage("今回だけ手で入れます（登録しません）。保存したあとで「この測定条件で登録」もできます。", 15000)

    def _note_revert(self):
        for k, v in (self._reg_snap or {}).items():
            self.easy_cond_set(k, v)
        self._refresh_note()

    def _note_register_here(self):
        """いまの画面の条件で登録する（はじめてモードの「この測定条件で登録」と同じ easy_cond_register。
        種類を選んでいれば種類別の表にも入る）。登録したら、その値を覚え直す。"""
        tilt = self.is_tilt()
        what = "repeat" if self.is_repeat() else "one" if self.is_combined() else "division"
        vals = self.easy_cond_get()
        lines = "\n".join(f"・{self._COND_NAMES.get(k, k)}: {float(vals[k]):g}" for k in self._cond_keys())
        kind = self.chosen_kind()
        if QtWidgets.QMessageBox.question(
                self, "この測定条件で登録",
                f"{self.e_model.text().strip()}（{self._axis_mode_text()}"
                + (f"・{KR.label(kind)}" if kind else "") + "）の測り方として、いまの条件を登録します。\n\n" + lines
                + "\n\n次から、この型式を入れるとこの条件が入ります。よいですか？",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No) != QtWidgets.QMessageBox.Yes:
            return
        try:
            msgs = self.easy_cond_register(what, tilt)
            self.statusBar().showMessage("登録しました: " + "・".join(msgs), 15000)
        except Exception as e:
            self.statusBar().showMessage(f"登録できませんでした: {e}", 20000)
            return
        if self._after_save is not None:
            self._after_save["buttons"] = [b for b in self._after_save["buttons"] if b[0] != "この測定条件で登録"]
            self._after_save["text"] = self._after_save["text"].replace("登録と違う条件です。", "登録しました。")
            if not self._after_save["buttons"]:
                self._after_save = None
        keep = self._after_save
        self.on_model_entered()
        self._after_save = keep
        self._refresh_note()

    def _note_after_save(self):
        """保存したあと: 登録が無い・違うなら「この測定条件で登録」。フルクロのあとは続けてセミクロ、セミクロのあとはフルクロへ戻すか。"""
        if not hasattr(self, "band_note"):
            return
        model = self.e_model.text().strip()
        kind = self.chosen_kind()
        tilt = self.is_tilt()
        btns, parts, color = [], [], "ok"
        if kind == "フル・スケール付き":
            self._full_done = (model.upper(), tilt)
            parts.append("フルクロを保存しました。続けてセミクロも測れます。")
            btns.append(("セミクロを測る", self._note_go_semi))
        elif KR.is_semi(kind) and getattr(self, "_full_done", None) == (model.upper(), tilt):
            parts.append("セミクロも保存しました。機械をフルクロに戻しますか？")
            btns.append(("機械を元に戻す", self.show_restore_machine))
            color = "info"
        else:
            parts.append("保存しました")
        if self._reg_snap is None or self._reg_diffs():
            parts.append("この型式・種類の登録はまだありません" if self._reg_snap is None else "登録と違う条件です")
            btns.append(("この測定条件で登録", self._note_register_here))
        self._after_save = {"key": self._note_state_key(), "text": "".join(p if p.endswith(("。", "？", "］")) else p + "。" for p in parts),
                            "buttons": btns, "color": color}
        self._refresh_note()

    def _flow_more(self):
        """保存のあとの続き（右の黄色の札に出しているもの）。上の帯が「終わりです」と言わないように短い文で返す。"""
        a = getattr(self, "_after_save", None)
        if not a:
            return ""
        names = [b for b, _f in a.get("buttons") or []]
        if "セミクロを測る" in names:
            return "続けてセミクロも測れます（右の札の『セミクロを測る』）。"
        if "機械を元に戻す" in names:
            return "機械をフルクロに戻すときは、右の札の『機械を元に戻す』を押します。"
        return ""

    def _note_go_semi(self):
        """フルクロのあと続けてセミクロ: 測定の種類をセミクロ（モーター）にする。機械をセミクロにするのは『機械に入れる』で。"""
        self._after_save = None
        self.set_measure_kind("セミ・モーター")
        self._flow_saved = False
        self.statusBar().showMessage("測定の種類をセミクロ（モーター）にしました。機械をセミクロにするときは『機械に入れる』の"
                                     "「位置を読む検出器」で『セミクロにする』を選んで書いてください（駆動装置なら種類を選び直してください）。", 20000)
        self._refresh_note()

    def _apply_repeat_conditions(self, key):
        """型式ごとの再現性条件（回転/傾斜で別ファイル）を画面へ適用する。"""
        master = self.masters.get(
            "user_tilt_repeat" if self.is_tilt() else "user_rotary_repeat", {})
        rec = master.get(key)
        if not rec:
            self.statusBar().showMessage(
                f"型式 {key} の再現条件は未登録です（「測定条件の登録」で登録できます）")
            return

        def num(field, default):
            try:
                return float(rec.get(field, "") or default)
            except ValueError:
                return default
        self._reg_applied = True
        self.e_blocks.setValue(int(num("ブロック数", self.e_blocks.value())))
        self.e_repeats.setValue(int(num("回数", self.e_repeats.value())))
        self.e_rstart.setValue(num("再現開始", self.e_rstart.value()))
        self.e_rend.setValue(num("再現終了", self.e_rend.value()))
        self.statusBar().showMessage(
            f"{key} の再現条件を適用しました: {self.e_blocks.value()}箇所×{self.e_repeats.value()}回")

    def _apply_division_conditions(self, key, text):
        """分割の測定条件・合否判定を適用する（傾斜は傾斜専用マスタのみ参照）。"""
        from .masters import user_condition_params

        if self.is_tilt():
            # ★傾斜：回転の測定条件・規格は絶対に使わない
            self.master_cond = None
            self.master_judge = None
            # 主点評価（1/N）も回転のもの。回転で入った値を残さない（2026-12-12 29号機 TWA-200 傾斜で
            # 回転の 30 等分が残り「測定72等分と割り切れません」と出た。読み込みも回転系のみ＝_apply_loaded_main_grid）
            self.e_evald.setValue(0)
            self._populate_order_list()   # 測定順は既定（画面で変更可）
            rec = self.masters.get("user_tilt", {}).get(key)
            if rec:
                self._reg_applied = True
                p = user_condition_params(rec, tilt=True)
                self.e_wstart.setValue(p["wheel_start"])
                self.e_wend.setValue(p["wheel_end"])
                self._tilt_range_ok = True
                # 登録した評価範囲を入れる（登録が無い範囲はチェックを外す）
                for (chk, es, ee), rng in zip(((self.c_r1, self.e_r1s, self.e_r1e),
                                               (self.c_r2, self.e_r2s, self.e_r2e)),
                                              p.get("eval_ranges") or [None, None]):
                    if rng:
                        es.setValue(rng[0]); ee.setValue(rng[1])
                    chk.setChecked(bool(rng))
                self.e_wheel.setValue(p["wheel_pitch"])
                self.e_worm.setValue(p["worm_pitch"])
                self.e_range.setValue(p["worm_range"])
                self.e_start.setValue(p["worm_start"])
                self.statusBar().showMessage(
                    f"{text} の傾斜条件を適用しました: {p['wheel_start']:g}〜{p['wheel_end']:g}°"
                    f"・刻み{p['wheel_pitch']:g}°")
            else:
                # はじめてモードで人が「どこから」「どこまで」を入れていたら、型式の再読み込み（受注伝票の頁など）で消さない
                self._tilt_range_ok = {"wstart", "wend"} <= set(getattr(self, "_easy_range_set", None) or ())
                self.statusBar().showMessage(
                    f"型式 {text} は傾斜条件マスタに未登録です（手で入れてください。「測定条件の登録」で登録できます）")
            return

        # 回転系・合体：ユーザー回転条件を優先、無ければ提供の測定条件CSV
        user = self.masters.get("user_rotary", {}).get(key)
        if user:
            self._reg_applied = True
            p = user_condition_params(user, tilt=False)
            self.e_wheel.setValue(p["wheel_pitch"])
            self.e_worm.setValue(p["worm_pitch"])
            self.e_range.setValue(p["worm_range"])
            self.e_start.setValue(p["worm_start"])
            self.master_cond = None  # ユーザー登録は測定順なし＝既定順
            self.master_judge = find_entry(self.masters["judgement"], text)
            self._populate_order_list()   # 測定順は既定（画面で変更可）
            self.statusBar().showMessage(f"{text} のユーザー回転条件を適用しました")
            return

        cond = find_entry(self.masters["conditions"], text)
        judge = find_entry(self.masters["judgement"], text)
        self.master_cond = cond
        self.master_judge = judge
        # 測定順の初期値をマスタ（HR/WR/WL/HL）から入れる。無ければ既定順。
        sections = (cond.get("order") if cond else None) or []
        self._populate_order_list(
            [SECTION_TO_SERIES[s] for s in sections if s in SECTION_TO_SERIES] or None)
        if cond is None and judge is None:
            if [k for k in (getattr(self, "_kind_registered", None) or []) if k]:
                self.statusBar().showMessage(f"型式 {text} は、測定の種類ごとに測り方の登録があります。種類を選ぶと入ります。")
            else:
                self.statusBar().showMessage(f"型式 {text} はマスタに見つかりません（手で入れれば測れます）")
            return
        if cond:
            self._reg_applied = True
        message = []
        if cond:
            params = condition_params(cond, judge)
            if "wheel_pitch" in params:
                self.e_wheel.setValue(params["wheel_pitch"])
            if "worm_pitch" in params:
                self.e_worm.setValue(params["worm_pitch"])
            if "worm_range" in params:
                self.e_range.setValue(params["worm_range"])
            self.e_start.setValue(0.0)
            message.append(
                f"測定条件: ホイール{self.e_wheel.value():g}°刻み"
                f"・ウォーム{self.e_worm.value():g}°×{self.e_range.value():g}°"
                f"・測定順{'→'.join(params['order'])}"
            )
        if judge:
            temp = self.parse_temp()
            mm = formula_minmax(judge, temp if temp is not None else 20.0)
            if mm:
                message.append(f"規格 {mm[0]:.1f}〜{mm[1]:.1f}\"")
        # 主点評価は手入力させず、マスタの1/N（分割数1）から自動で入れる
        if cond and int(cond.get("div1") or 0) > 0:
            self.e_evald.setValue(int(cond["div1"]))
            message.append(f"主点 1/N={int(cond['div1'])}等分")
        self.statusBar().showMessage(f"{text} に会社の一覧を適用しました: " + "　".join(message))

    # ----- モード -----

    def current_mode(self):
        return self.mode_combo.currentText()

    def sec_digits(self):
        """画面・印刷・PDF の秒の小数の桁。傾斜は1位まで（2026-12-18 利用者）。保存するデータは丸めない。"""
        return 1 if self.is_tilt() else 2

    def tilt_type_text(self):
        """傾斜の結果の上に出す「どう測ったか」の1行。傾斜でなければ ""。"""
        if not self.is_tilt():
            return ""
        kind = getattr(self, "_data_kind", None)            # 開いたデータは、保存してある種類だけ（画面の選び方は使わない）
        if kind is None:
            kind = self.chosen_kind()
        data = self.data or {}
        return data_type.banner(
            "傾斜", kind, self.e_machine.text(), self.e_comment.text(),
            bool(data.get("wheel_cw", ([], []))[0]), bool(data.get("worm_cw", ([], []))[0]),
            bool(self.is_combined() and self.rep_data))

    def _update_type_banner(self, *_):
        if not hasattr(self, "lbl_type_banner"):
            return
        shown = any(t.rowCount() for t in (self.table_series, self.table_series2, self.table_misc))
        text = self.tilt_type_text() if shown else ""
        self.lbl_type_banner.setText(text)
        self.lbl_type_banner.setVisible(bool(text))

    def is_tilt(self):
        return self.current_mode().startswith("傾斜")

    def is_two_axis(self):
        """2軸テーブル（傾斜を持つ）か。傾斜のモード・型式が傾斜の条件（今までの登録／種類別の表）に登録されている・
        製品（伝票番号で見つかった製品・機械に入れた軸）が傾斜と回転の2つだったと覚えている、のどれか。
        2026-12-08: 傾斜の登録が無い TWA-160 を回転分割にすると赤い帯が出なかった（取り違えでケガにつながる）。登録の有無だけで決めない。"""
        if self.is_tilt():
            return True
        key = self.e_model.text().strip().upper()
        if not key:
            return False
        m = self.masters or {}
        if any(key in (m.get(k) or {}) for k in ("user_tilt", "user_tilt_repeat")):
            return True
        if key in {str(x).strip().upper() for x in (self.settings.get("two_axis_models") or [])}:
            return True
        try:
            if KR.K.hit_rows(getattr(self, "kind_table", None) or {}, key, True)[0]:
                return True
        except Exception:
            pass
        try:                                            # 型式の標準（在庫品）に、傾斜と回転の両方のファイルがある
            from . import model_standard
            rec = model_standard.lookup(key)
            if rec and str(rec.get("傾斜のファイル") or "").strip() and str(rec.get("回転のファイル") or "").strip():
                return True
        except Exception:
            pass
        return False

    def remembered_vertical(self):
        """この型式で前に選んだ置き方。縦置きなら True・横置きなら False・覚えが無ければ None。"""
        key = self.e_model.text().strip().upper()
        if not key:
            return None
        if key in {str(x).strip().upper() for x in (self.settings.get("vertical_models") or [])}:
            return True
        if key in {str(x).strip().upper() for x in (self.settings.get("horizontal_models") or [])}:
            return False
        return None

    def note_vertical(self, vertical):
        """選んだ置き方を型式ごとに覚える（settings の vertical_models / horizontal_models）。"""
        key = self.e_model.text().strip().upper()
        if not key:
            return
        v = [str(x).strip().upper() for x in (self.settings.get("vertical_models") or []) if str(x).strip().upper() != key]
        h = [str(x).strip().upper() for x in (self.settings.get("horizontal_models") or []) if str(x).strip().upper() != key]
        (v if vertical else h).append(key)
        if v != (self.settings.get("vertical_models") or []) or h != (self.settings.get("horizontal_models") or []):
            self.settings["vertical_models"], self.settings["horizontal_models"] = v, h
            try:
                save_settings(self.settings)
            except Exception:
                pass

    def note_two_axis(self, model, kinds):
        """製品の種別（"傾斜"/"回転" の並び）から、2軸テーブルの型式を覚える（次からは登録が無くても赤い帯を出す）。"""
        key = str(model or "").strip().upper()
        ks = {str(k or "") for k in (kinds or [])}
        if not key or not ({"傾斜", "回転"} <= ks):
            return False
        cur = [str(x).strip().upper() for x in (self.settings.get("two_axis_models") or [])]
        if key not in cur:
            self.settings["two_axis_models"] = cur + [key]
            try:
                save_settings(self.settings)
            except Exception:
                pass
        self._sync_axis_caution()
        return True

    def _sync_axis_caution(self, reset=False):
        if hasattr(self, "axis_box"):
            self.axis_box.setVisible(self.is_two_axis())
            if hasattr(self, "axis_pic"):
                self.axis_pic_cap.setText(("傾斜" if self.is_tilt() else "回転") + "を測る")
                h = max(40, int(self.lbl_axis_caution.fontMetrics().height() * 2.8))
                w = int(h * 240 / 80)
                dpr = max(1.0, self.devicePixelRatioF()) * 2
                self.axis_pic.setPixmap(main_top.svg_pixmap(easy_art.two_axis_icon(self.is_tilt()), w, h, dpr))
                self.axis_pic.setFixedSize(w, h)
            if reset:                                  # 型式が変わったら、チェックはやり直し
                self.chk_axis_both.setChecked(False)
                self._axis_shown = None
            if getattr(self, "_axis_shown", None) is None:   # まだ機械を読んでいないときの文（駆動装置は機械を読まない）
                self.lbl_axis_state.setText(self._axis_state_first())
                self.lbl_axis_caution.setText(axis_gate.headline({"state": axis_gate.UNKNOWN, "left": [], "enabled": []}).replace("\n", "　"))
                self.lbl_axis_caution.setStyleSheet("color:#b91c1c; background:transparent; border:none;")
            QtCore.QTimer.singleShot(0, self._fit_cond_box)

    def _axis_state_first(self):
        if self.chosen_kind() == "セミ・駆動装置":
            return ("駆動装置で測るので、機械は読みません。測らない方の軸を外したことを目で確かめてから測ってください"
                    "（取込開始のときに、確かめたかを聞きます）。")
        return "取込開始のときに機械を読んで確かめます。測らない軸が有効のままなら、始めません。"

    _axis_reader = None        # 試験用。None のとき機械を読む（axis_gate.read_machine）

    def _axis_read_fn(self):
        """測らない軸の様子を読む関数（別の糸で呼ぶ）。機械が見えていなければ None。"""
        if self._axis_reader is not None:
            return self._axis_reader
        if self.chosen_kind() == "セミ・駆動装置":   # 駆動装置は社内の号機につながない→機械は読まない（目で確かめる）
            return None
        host = (getattr(self, "_focas_watch_host", "") or str(self.settings.get("focas_host") or "")).strip()
        if not host:
            return None
        settings = dict(self.settings)
        return lambda: axis_gate.gate(*axis_gate.read_machine(settings, host))

    _axis_shown = None

    def _show_axis_state(self, g):
        self._axis_shown = g
        self.lbl_axis_caution.setText(axis_gate.headline(g).replace("\n", "　"))
        ok = g["state"] == axis_gate.OK
        self.lbl_axis_caution.setStyleSheet(("color:#166534;" if ok else "color:#b91c1c;") + " background:transparent; border:none;")
        self.lbl_axis_state.setText(axis_gate.detail(g))
        QtCore.QTimer.singleShot(0, self._fit_cond_box)

    def axis_gate_needed(self):
        """測る前に、測らない軸を確かめるか。2軸テーブルで、本物の表示器で測るとき。
        ダミー（表示器なし）は本物を測らないので確かめない（試験もここを通る。試験は _axis_reader で確かめさせる）。"""
        if not self.is_two_axis():
            return False
        from .nd287 import DummyDevice
        return not isinstance(self.dev, DummyDevice) or self._axis_reader is not None

    def _axis_gate_ok(self):
        """2軸テーブル: 測らない軸が有効のままなら始めない（2026-12-05 利用者）。始めてよければ True。"""
        if not self.axis_gate_needed():
            return True
        if getattr(self, "_axis_gate_pass_once", False):         # はじめてモードが確かめ済み（同じ機械へ2本つながない）
            self._axis_gate_pass_once = False
            return True
        if self.chk_axis_both.isChecked():
            self.statusBar().showMessage("2軸テーブル: チェックが入っているので、測らない軸を確かめずに始めます")
            return True
        read = self._axis_read_fn()
        g = {"state": axis_gate.UNKNOWN, "left": [], "enabled": []}
        if read is not None:
            # 1回読む（1〜数秒）。画面は止めない
            box = {}
            loop = QtCore.QEventLoop()
            rd = axis_gate._Reader()

            def got(res):
                box["g"] = res
                loop.quit()
            rd.done.connect(got)

            def work():
                try:
                    res = read()
                except Exception:
                    res = {"state": axis_gate.UNKNOWN, "left": [], "enabled": []}
                rd.done.emit(res)
            self.statusBar().showMessage("2軸テーブル: 測らない軸が取り外されているか、機械を読んでいます…")
            threading.Thread(target=work, daemon=True).start()
            QtCore.QTimer.singleShot(30000, loop.quit)
            if "g" not in box:
                loop.exec()
            g = box.get("g") or g
            self.statusBar().clearMessage()
        self._show_axis_state(g)
        if g["state"] == axis_gate.OK:
            return True
        dlg = axis_gate.AxisGateDialog(self, g, read, which=(self.is_tilt(), "", ""))
        ok = dlg.exec() == QtWidgets.QDialog.Accepted
        self._show_axis_state(dlg.g)
        if ok and dlg.override:
            self.statusBar().showMessage("2軸テーブル: " + dlg.chk.text() + "（チェックあり）で始めます")
        return ok

    def is_iso(self):
        """ISO 230-2（JIS B 6190-2）位置決め精度の専用測定モードか。

        再現性の測定プラミングをそのまま使う（回転軸・双方向・複数回接近）ので
        is_repeat() にも含める。ISO固有なのは目標位置の作り方と既定値だけ。
        """
        return self.current_mode() == ISO230_MODE

    def is_repeat(self):
        return self.current_mode() in ("回転再現性", "傾斜再現性") or self.is_iso()

    def is_combined(self):
        return "+再現" in self.current_mode()

    def _arrange_repeat(self, stacked, force=False):
        """再現の入力欄の並べ方。横2×縦2（ふつう）／縦4（分割+再現のとき。横が足りない画面で測定条件の枠が
        左の列より広くなり、右が切れた。会社PC 150%）。"""
        if stacked == self._rg_stacked and not force:
            return
        self._rg_stacked = stacked
        rg = self._rg
        for w in [self._rg_head] + [x for pair in self._rg_fields for x in pair] + [getattr(self, "_rg_iso", None)]:
            if w is not None:
                rg.removeWidget(w)
        rg.addWidget(self._rg_head, 0, 0, 1, 4)
        for i, (lab, ed) in enumerate(self._rg_fields):
            r, c = (1 + i, 0) if stacked else (1 + i // 2, 2 * (i % 2))
            rg.addWidget(lab, r, c)
            rg.addWidget(ed, r, c + 1)
        iso = getattr(self, "_rg_iso", None)
        if iso is not None:
            rg.addWidget(iso, 5 if stacked else 3, 0, 1, 4)

    def on_mode_changed(self, mode):
        if hasattr(self, "now"):                    # 今回測る軸・測るものを、1か所の入れ物にも入れる
            self.now.set(tilt=self.is_tilt(),
                         what="repeat" if self.is_repeat() else ("both" if self.is_combined() else "division"))
        if hasattr(self, "cmb_kind"):
            self.refresh_kind_choices()             # 回転と傾斜で選んだ種類が違うことがある: 軸が変わったら、その軸の種類を出す
        if hasattr(self, "suffix_sel"):
            self.apply_auto_suffix()                # 回転／傾斜が変わると、末尾の自動の記号も変わる
        is_tilt, is_repeat, is_combined = self.is_tilt(), self.is_repeat(), self.is_combined()
        self._sync_axis_caution()
        show_division = not is_repeat   # 分割系（単独 or 合体）で分割入力を出す
        show_repeat = is_repeat or is_combined
        # 群ごとにまとめて表示／非表示（ホイールとウォームが混ざらない）
        self.wheel_group.setVisible(show_division)
        self.worm_group.setVisible(show_division)
        self.eval_group.setVisible(show_division)
        self.order_group.setVisible(show_division)   # 測定順（分割系のみ）
        self.repeat_group.setVisible(show_repeat)
        self._arrange_repeat(show_division and show_repeat)     # 分割+再現は縦に並べて幅を詰める
        # ホイールの開始/終了角度は傾斜分割のときだけ（回転は0〜360固定）
        for w in (self.l_wstart2, self.e_wstart, self.l_wend2, self.e_wend):
            w.setVisible(is_tilt)
        self.box_ranges.setVisible(is_tilt and show_division)
        # 単一誤差・隣接誤差の表は分割系のみ（再現性単独では出さない）
        self.table_series2.setVisible(show_division)
        self.corr_bar.setVisible(show_division)  # 補正前/後は分割系のみ
        self.plot_worm.setVisible(show_division)
        self.legend_worm.setVisible(show_division)
        self.update_legends()
        # ISO 230-2 モードの追加UI（目標オフセット）と既定値
        self.c_iso_offset.setVisible(self.is_iso())
        if self.is_iso():
            self._apply_iso_defaults()
        self.plot_wheel.setTitle(
            ("位置決め精度（ISO 230-2 / JIS B 6190-2）" if self.is_iso()
             else "再現性（ブロックごとのばらつき）") if is_repeat else "ホイール")
        # モードを変えたら取込中の測定はキャンセル
        self.view_kind = "repeat" if is_repeat else ("combined" if is_combined else "indexing")
        self.discard_measurement()
        # 群の表示/非表示で測定条件の高さ・右カラムの必要幅が変わるので合わせ直す
        QtCore.QTimer.singleShot(0, self._fit_cond_box)
        QtCore.QTimer.singleShot(0, self._fit_right_col_width)

    def discard_measurement(self):
        """取込中の測定を破棄して初期状態に戻す"""
        self.seq = None
        self._flow_measured = False
        self._flow_saved = False
        self._live_shown = ()   # 逐次表示した完了系列の記録をリセット
        # 表示は補正前に戻す（再描画は下流で行うのでフラグのみ）
        self.show_corrected = False
        self.b_before.setChecked(True)
        self.b_after.setChecked(False)
        if self.view_kind == "repeat":
            self.rep_points = None
            self.rep_data = None
        elif self.view_kind == "combined":
            self.data = None
            self.rep_points = None
            self.rep_data = None
        else:
            self.data = None
        self.rebuild_curves()
        self.table_series.clearSpans()
        self.table_series.setRowCount(0)
        self.table_series2.clearSpans()
        self.table_series2.setRowCount(0)
        self.table_misc.setRowCount(0)
        self._shrink_result_tables()
        self.b_take.setEnabled(False)
        self.b_cancel.setEnabled(False)
        self.b_undo.setEnabled(False)
        self.b_save.setEnabled(False)
        self.b_print.setEnabled(False)
        self.b_corr.setEnabled(False)
        self.guide.setText("")
        self.live.setText("")
        self.counts.setText("")
        self.update_web_snapshot(with_png=True)
        self._sync_start_button()

    def is_capturing(self):
        """取込の途中か（測り終わり・ロード表示・未開始は False）。"""
        return self.seq is not None and not self.seq.done()

    def _on_start_clicked(self):
        """取込開始ボタン: 取込中なら中止、そうでなければ取込開始（前のデータは消して測り直す）。"""
        if self.is_capturing():
            self.cancel()
        elif not self.missing_required_fields() and not self._ask_suffix_before_start():
            pass                                          # 末尾の窓で「やめる」: 始めない
        else:
            self.start()
        self._sync_start_button()

    def _sync_start_button(self):
        """取込開始ボタンの文字を、取込中は「中止」、それ以外は「取込開始」にそろえる。"""
        b = getattr(self, "b_start", None)
        if b is None:
            return
        if self.is_capturing():
            b.setText("中止")
            b.setToolTip("取込を中止します（取り込んだ点は捨てます）。もう一度［取込開始］で最初から測り直せます。")
        else:
            b.setText("取込開始")
            b.setToolTip("測定を始めます。前のデータが画面にあるときは、それを消して最初から測ります。")

    def cancel(self):
        """取込中の測定を中止する（取込済みデータは破棄。自動測定も停止）"""
        if self.seq is None:
            return
        self.auto_mode = False
        taken = self.seq.idx
        self.discard_measurement()
        self.statusBar().showMessage(f"取込を中止しました（{taken}点を捨てました）")

    # ----- Webモニタ -----

    def web_status(self):
        """HTTPスレッドから呼ばれる: スナップショットを返す（プレーンデータのみ）"""
        with self._web_lock:
            return dict(self._web_state)

    def web_png(self):
        with self._web_lock:
            return self._web_png

    def collect_result_rows(self):
        """結果の (項目, 値) 一覧。Webモニタ・Webアプリ送信で共用"""
        if not (self.has_view_data() and not self.b_take.isEnabled()):
            return []
        try:
            if self.view_kind == "repeat":
                rsum = repeatability_summary(self.rep_points, self.rep_data)
                return repeat_result_rows(rsum)
            # 系列＋総合バックラッシ・主点・傾き判定・任意誤差（画面と同じ）
            summary, _ = summarize(self.data, self.applied_blcorr)
            results = series_rows(summary)
            results += self.compact_misc_rows(summary, 2)
            results += self.main_grid_rows()
            results += self.slope_judgement_rows(summary, 2)
            if self.is_tilt():
                results += self.tilt_accuracy_rows()
            if self.is_combined() and self.rep_data:
                results.append(("― 再現性 ―", ""))
                results += repeat_result_rows(
                    repeatability_summary(self.rep_points, self.rep_data))
            return results
        except Exception:
            return []

    def update_web_snapshot(self, with_png=False):
        """GUIスレッドで現在の状態をスナップショット化してWebモニタへ公開する"""
        if self.web is None:
            return
        if self.seq is not None and not self.seq.done():
            state = f"測定中 {self.seq.idx}/{len(self.seq)}"
            if self.auto_mode:
                state += f"（自動測定 再測定{self.auto_retries}回目）" if self.auto_retries else "（自動測定）"
        elif self.has_view_data():
            state = "測定完了"
        else:
            state = "待機中"
        results = self.collect_result_rows()
        snapshot = dict(
            state=state,
            timestamp=QtCore.QDateTime.currentDateTime().toString("HH:mm:ss"),
            meta=dict(
                model=self.e_model.text(), machine=data_type.shown_machine(self.e_machine.text()),
                operator=self.e_operator.text(), temperature=self.e_temp.text(),
                mode=self.current_mode(),
            ),
            counts=self.counts.text(),
            results=[[k, v] for k, v in results],
        )
        with self._web_lock:
            self._web_state = snapshot
        if with_png:
            image = self.plot_wheel.grab().toImage()
            buffer = QtCore.QBuffer()
            buffer.open(QtCore.QIODevice.WriteOnly)
            image.save(buffer, "PNG")
            with self._web_lock:
                self._web_png = bytes(buffer.data())

    def on_remote_command(self, command):
        """Webモニタからの指示（GUIスレッドで実行）"""
        if command == "remeasure":
            self.statusBar().showMessage("Webモニタから再測定の指示を受けました")
            if self.seq is not None and not self.seq.done():
                self.cancel()
            self.auto_start()
            self.update_web_snapshot(with_png=True)

    # ----- 自動測定（SwitchBotで機械起動 + 傾きNG自動再測定） -----

    def show_partial_remeasure(self):
        """部分再測定: 系列を選んで測り直す（他の系列はそのまま残す）。"""
        if self.view_kind not in ("indexing", "combined") or not (
                self.data and any(t for t, _ in self.data.values())):
            self.statusBar().showMessage(
                "部分再測定は、回転/傾斜分割の測定データがあるときに使えます")
            return
        if self.seq is not None and not self.seq.done():
            self.statusBar().showMessage("取込中は部分再測定できません（終わるのを待つか、先に中止してください）")
            return
        present = [k for k in SERIES_KEYS if self.data.get(k) and self.data[k][0]]
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("部分再測定")
        layout = QtWidgets.QVBoxLayout(dlg)
        layout.addWidget(QtWidgets.QLabel(
            "測り直す系列を選んでください（チェックした系列だけ測り直し、\n"
            "他のデータはそのまま残ります）:"))
        checks = {}
        for key in present:
            cb = QtWidgets.QCheckBox(SERIES_LABELS[key])
            checks[key] = cb
            layout.addWidget(cb)
        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.button(QtWidgets.QDialogButtonBox.Ok).setText("再測定開始")
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addWidget(buttons)
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        selected = [k for k in present if checks[k].isChecked()]
        if not selected:
            self.statusBar().showMessage("系列が選ばれていません")
            return
        self.start_partial(selected)

    def start_partial(self, selected):
        """選択系列のみ測り直す。非選択系列は現在のデータを引き継ぐ。"""
        missing = self.missing_required_fields()
        if missing:
            QtWidgets.QMessageBox.warning(
                self, "部分再測定",
                "次の項目を入力してください:\n  " + "、".join(missing))
            return
        old = {k: (list(t), list(m)) for k, (t, m) in self.data.items()}
        seq = IndexingSequence(
            wheel_pitch=self.e_wheel.value(),
            worm_pitch=self.e_worm.value(),
            worm_range=self.e_range.value(),
            worm_start=self.e_start.value(),
            wheel_start=self.e_wstart.value() if self.is_tilt() else 0.0,
            wheel_end=self.e_wend.value() if self.is_tilt() else 360.0,
            order=selected,
        )
        # 非選択系列は元データを引き継ぐ（選択系列は空＝これから測り直す）
        for key in SERIES_KEYS:
            if key not in selected and key in old:
                seq.data[key] = (list(old[key][0]), list(old[key][1]))
        self.seq = seq
        self.data = seq.data
        self.dev.flush_input()
        self.rebuild_curves()
        self.table_series.clearSpans()
        self.table_series.setRowCount(0)
        self.table_series2.clearSpans()
        self.table_series2.setRowCount(0)
        self.table_misc.setRowCount(0)
        self._shrink_result_tables()
        self.applied_blcorr = 0.0
        self.applied_blcorr_field = 0.0
        self.e_blcorr.setValue(0.0)
        self.b_corr.setEnabled(False)
        self.b_take.setEnabled(True)
        self.b_cancel.setEnabled(True)
        self.b_undo.setEnabled(False)
        self.b_save.setEnabled(False)
        self.b_print.setEnabled(False)
        self.redraw()  # 残す系列をすぐ表示
        self.update_counts()
        self.show_guide()
        self.update_web_snapshot(with_png=True)
        self.statusBar().showMessage(
            "部分再測定: " + "・".join(SERIES_LABELS[k] for k in selected)
            + " を測り直します（他はそのまま）")

    def auto_start(self):
        """自動測定: 取込開始→機械起動（SwitchBot か FOCAS）→完了後に傾き/精度判定→NGなら再測定"""
        focas = self.settings.get("auto_start_method") == "focas" and not self.settings.get("switchbot_dry_run")
        if focas and not self._ask_focas_start():
            return
        self.start()
        if self.seq is None or not self.b_take.isEnabled():
            return  # 必須項目の検証で開始できなかった
        self.auto_mode = True
        self.auto_retries = 0
        self.auto_tilt_retries = 0
        self.auto_prec_retries = 0
        if self.settings.get("switchbot_dry_run"):
            self.statusBar().showMessage("自動測定（空打ち: 実際には押しません）")
        elif not focas and not bot_configured(self.settings):
            self.statusBar().showMessage(
                "自動測定（SwitchBot未設定のためボタンは押しません。"
                "機械は手動で起動してください）"
            )
        self.trigger_bot()

    def _ask_focas_start(self):
        """FOCAS で起動する前の確認（測り直しの起動も、この「はい」の中）。"""
        return QtWidgets.QMessageBox.question(
            self, "実行の確認",
            f"FOCAS でサイクルスタートを送ります（{self.settings.get('focas_host') or '接続先が未設定'}）。\n"
            "軸が動きます。NG で測り直すときも、自動で起動します。\n\n"
            "接続先はこの機械で、機械の前にいて、動かしても安全ですか？") == QtWidgets.QMessageBox.Yes

    def trigger_bot(self):
        """機械の起動を、押しパターンに従ってバックグラウンドで行う（SwitchBot か FOCAS）"""
        settings = dict(self.settings)
        patterns = settings.get("switchbot_patterns") or DEFAULT_PATTERNS
        name = settings.get("switchbot_pattern_name") or "1回押し"
        pattern = patterns.get(name) or [0.0]
        wait_before = float(settings.get("auto_wait_before_press") or 0.0)
        dry_run = bool(settings.get("switchbot_dry_run"))
        focas = settings.get("auto_start_method") == "focas"
        configured = bool(settings.get("focas_host")) if focas else bot_configured(settings)
        label = "FOCAS 起動" if focas else "SwitchBot"

        def work():
            if wait_before > 0:
                time.sleep(wait_before)
            total = len(pattern)
            for i, wait_after in enumerate(pattern, start=1):
                if dry_run:
                    self._bot_msg.emit(f"空打ち（リハーサル）: 押さずに進みます {i}/{total}")
                elif not configured:
                    self._bot_msg.emit(f"{label}未設定: 押さずに進みます {i}/{total}")
                else:
                    ok, message = focas_cycle_start(settings) if focas else press_bot(settings)
                    self._bot_msg.emit(
                        f"{label} {i}/{total}: {'OK' if ok else 'NG'} {message}")
                if wait_after > 0:
                    time.sleep(wait_after)

        threading.Thread(target=work, daemon=True).start()

    def on_bot_msg(self, message):
        self.statusBar().showMessage(message)

    def auto_tilt_ok(self):
        """傾き判定: マスタの傾きH/W規格と突き合わせる（無ければOK扱い）"""
        # 分割+再現（combined）も分割データを持つので判定対象にする
        # （indexing 限定だと複合モードでNGでも「OK」と報告してしまう）
        if (self.view_kind not in ("indexing", "combined") or not self.data
                or not self.master_judge):
            return True
        summary, _ = summarize(self.data, self.applied_blcorr)
        for key, limit in (
            ("wheel_cw", self.master_judge.get("slope_h")),
            ("wheel_ccw", self.master_judge.get("slope_h")),
            ("worm_cw", self.master_judge.get("slope_w")),
            ("worm_ccw", self.master_judge.get("slope_w")),
        ):
            if limit and key in summary and abs(summary[key]["slope"]) > limit:
                return False
        return True

    def auto_precision_ok(self):
        """精度判定: 隣接誤差≦10（統一規格）を全系列で満たすか。
        単一誤差は参考なので見ない（2026-12-05 利用者: 隣接 NG を防ぐのが目的。単一は傾斜の偏荷重で乱れる）。"""
        if self.view_kind not in ("indexing", "combined") or not self.data:
            return True
        summary, _ = summarize(self.data, self.applied_blcorr)
        for key in ("wheel_cw", "wheel_ccw", "worm_cw", "worm_ccw"):
            s = summary.get(key)
            if s and s["adjacent"] > ADJACENT_SPEC:
                return False
        return True

    def auto_after_complete(self):
        """測定完了時の自動測定の続き: 傾き/精度OKなら終了、NGなら種類別に自動再測定"""
        if not self.auto_mode:
            return
        tilt_ok = self.auto_tilt_ok()
        prec_ok = self.auto_precision_ok()
        if tilt_ok and prec_ok:
            self.auto_mode = False
            self.statusBar().showMessage("自動測定が終わりました: 傾き・精度OK")
            return
        max_tilt = int(self.settings.get("auto_max_retries") or 0)
        max_prec = int(self.settings.get("auto_max_precision_retries") or 0)
        if not tilt_ok and self.auto_tilt_retries < max_tilt:
            self.auto_tilt_retries += 1
            reason = f"傾きNG → 自動再測定（傾き {self.auto_tilt_retries}/{max_tilt}）"
        elif not prec_ok and self.auto_prec_retries < max_prec:
            self.auto_prec_retries += 1
            reason = f"精度NG → 自動再測定（精度 {self.auto_prec_retries}/{max_prec}）"
        else:
            self.auto_mode = False
            ng = "傾き" if not tilt_ok else "精度"
            self.statusBar().showMessage(
                f"自動測定終了: {ng}NGのまま、再測定の上限回数になりました")
            return
        self.auto_retries += 1
        self.statusBar().showMessage(reason)
        self.start()
        if self.seq is None:
            self.auto_mode = False
            return
        self.auto_mode = True  # start()はauto_modeに触らないが明示
        self._link_remeasure(reason)
        self.trigger_bot()

    def _link_remeasure(self, reason):
        """検査アプリ連動中の自動再測定を知らせる（2026-12-20）。
        1回目の「終わった」で検査アプリの時間取りは止まっている。測り直しの時間も検査アプリの
        「追加測定」に入るよう、同じ台の印（workId）で remeasure を送り、測り終わりにもう一度 done を送る。
        取込を始められた後だけ送る（始められずに送ると、検査アプリの時間取りが止まらなくなる）。"""
        wid = getattr(self, "active_work_id", None) or getattr(self, "last_work_id", None)
        if self.cmd_bus is None or not wid:
            return
        self.active_work_id = wid                 # 測り終わりの notify_measurement_done で done をもう一度送る
        kind = "tilt" if str(reason or "").startswith("傾き") else ("precision" if str(reason or "").startswith("精度") else "")
        rnd = int(getattr(self, "auto_retries", 0) or 0)
        self.push_event(wid, "remeasure", reason=str(reason or ""), kind=kind, round=rnd)
        if self.link_panel is not None:
            self.link_panel.on_remeasure(rnd, kind, list(self._link_options or []))

    def _load_link_options(self):
        """製品検査の不良内容の一覧（settings/config の complaintOptions）を後ろで読む。読めなければ空のまま（作らない）。"""
        bus = self.cmd_bus
        getter = getattr(bus, "get_document", None)
        if getter is None:
            return

        def work():
            try:
                cfg = getter("config", collection="settings") or {}
                opts = [str(o) for o in (cfg.get("complaintOptions") or []) if str(o or "").strip()]
                if opts:
                    self._link_options = opts
            except Exception:
                pass

        threading.Thread(target=work, daemon=True).start()

    def _poll_link_status(self):
        """窓が出ている時だけ、製品検査の今の作業・次の作業（rotaryStatus/<ステーション>）を後ろで読む。"""
        p = self.link_panel
        if p is None:
            return
        if self._link_insp is not None:
            p.on_inspection(self._link_insp)
        if not p.isVisible() or self._link_insp_busy or self.cmd_bus is None:
            return
        getter = getattr(self.cmd_bus, "get_document", None)
        station = str(self.settings.get("webapp_station") or "").strip()
        if getter is None or not station:
            return
        self._link_insp_busy = True

        def work():
            try:
                doc = getter(station, collection="rotaryStatus")
                if doc:
                    self._link_insp = doc
            except Exception:
                pass
            finally:
                self._link_insp_busy = False

        threading.Thread(target=work, daemon=True).start()

    def _on_link_ui_command(self, action):
        """小さな窓の「測定完了」「次へ」: 製品検査へ送る（製品検査が画面と同じ決まりで動かし、結果を窓へ返す）。"""
        wid = (self.link_panel.state.work_id if self.link_panel is not None else None) or self.active_work_id or getattr(self, "last_work_id", None)
        if wid:
            self.push_event(wid, "ui_command", action=str(action))

    def _on_link_reason_picked(self, rnd, reason):
        """小さな窓で不良内容を選んだ: 検査アプリへ返す（検査アプリはその回の修正に入れる）。"""
        wid = (self.link_panel.state.work_id if self.link_panel is not None else None) or self.active_work_id or getattr(self, "last_work_id", None)
        if wid:
            self.push_event(wid, "remeasure_reason", reason=str(reason), round=int(rnd))
            self.statusBar().showMessage(f"検査アプリへ不良内容を送りました: {reason}（測り直し{rnd}回目）")

    def update_legends(self):
        """凡例ラベルの内容をモードに合わせて更新（色はカーブと一致）。"""
        if self.is_repeat():
            self.legend_wheel.setText(_legend_html([("再現性 CW", "#1f77b4"),
                                                    ("再現性 CCW", "#d62728")]))
            self.legend_worm.setText("")
        else:
            self.legend_wheel.setText(_legend_html([
                (SERIES_LABELS["wheel_cw"], "#1f77b4"),
                (SERIES_LABELS["wheel_ccw"], "#d62728")]))
            self.legend_worm.setText(_legend_html([
                (SERIES_LABELS["worm_cw"], "#2ca02c"),
                (SERIES_LABELS["worm_ccw"], "#ff7f0e")]))

    def rebuild_curves(self):
        for plot in (self.plot_wheel, self.plot_worm):
            plot.clear()
            if plot.plotItem.legend is not None:
                plot.plotItem.legend.clear()
        self.plot_rep.clear()
        combined = self.is_combined()
        self.rep_box.setVisible(combined)
        self.rep_curves = {} if not combined else {
            k: self.plot_rep.plot([], [], pen=None, symbol=("o" if k == "cw" else "t"), symbolSize=7,
                                  symbolBrush=REP_COLORS[k])
            for k in ("cw", "ccw")}
        if self.is_repeat():
            self.curves = {
                "rep_cw": self.plot_wheel.plot(
                    [], [], pen=None, symbol="o", symbolSize=7,
                    symbolBrush="#1f77b4", name="CW",
                ),
                "rep_ccw": self.plot_wheel.plot(
                    [], [], pen=None, symbol="t", symbolSize=7,
                    symbolBrush="#d62728", name="CCW",
                ),
            }
            self.main_markers = {}
        else:
            self.curves = {
                key: (self.plot_wheel if key.startswith("wheel") else self.plot_worm).plot(
                    name=SERIES_LABELS[key], **style
                )
                for key, style in CURVE_STYLES.items()
            }
            # 主点（1/N）の点を全カーブの上に大きいオレンジ点で重ねる
            self.main_markers = {
                key: (self.plot_wheel if key.startswith("wheel")
                      else self.plot_worm).plot(
                    [], [], pen=None, symbol="o", symbolSize=11,
                    symbolBrush=(255, 165, 0), symbolPen="k",
                )
                for key in CURVE_STYLES
            }
        self._frame_plots()

    def _frame_plots(self):
        """グラフの表示範囲を自動できれいに合わせる。

        分割系: ホイールのX軸（指令角度）を測定範囲（回転=0〜360°／傾斜=開始〜終了）に
        固定し、目盛りを 10°刻み（補助5°）で出す。Y（偏差["]）はデータに自動追従。
        ウォームは範囲が細かいので両軸とも自動。マウスでの部分拡大はそのまま使える
        （右クリック→View All、またはダブルクリックで自動範囲へ戻せる）。
        """
        if self.view_kind == "repeat":
            for p in (self.plot_wheel, self.plot_worm):
                vb = p.getViewBox()
                vb.setLimits(xMin=None, xMax=None, yMin=None, yMax=None)
                vb.enableAutoRange(x=True, y=True)
                p.getAxis("bottom").setTickSpacing()   # 自動目盛りへ戻す
            return
        # ホイール: X=角度域に固定・10°刻み、Yは自動
        if self.is_tilt():
            lo, hi = self.e_wstart.value(), self.e_wend.value()
        else:
            lo, hi = 0.0, 360.0
        if hi <= lo:
            hi = lo + 1.0
        span = hi - lo
        vb = self.plot_wheel.getViewBox()
        vb.setLimits(xMin=None, xMax=None)     # 先に制限を外してから範囲を決める
        vb.enableAutoRange(x=False, y=True)
        self.plot_wheel.setXRange(lo, hi, padding=0.02)
        # 測定範囲から大きく離れてパンできないよう制限（拡大縮小は自由・余裕は1範囲ぶん）
        vb.setLimits(xMin=lo - span, xMax=hi + span)
        # 主目盛りは範囲に合わせる。-180〜180 で 10° ごとだと数字が重なって読めなかった（2026-12-05 TWA-160）
        major = 30 if span > 200 else (20 if span > 120 else 10)
        self.plot_wheel.getAxis("bottom").setTickSpacing(major, 5 if major <= 10 else 10)
        # ウォーム: 自動（細かいので目盛りも自動）
        vw = self.plot_worm.getViewBox()
        vw.enableAutoRange(x=True, y=True)
        vw.setLimits(xMin=None, xMax=None, yMin=None, yMax=None)
        self.plot_worm.getAxis("bottom").setTickSpacing()

    # ----- 接続 -----

    def connect_device(self):
        """接続（ポート自動探索）をバックグラウンドで実行する。

        探索は1ポートあたり最大1秒前後かかり、Bluetooth仮想COMポート等は
        開くだけで長時間固まることがあるため、GUIスレッドでは実行しない。
        """
        if self.dev.dummy:
            self.dev.open()
            self.statusBar().showMessage("ダミーモード（実機なし）")
            return
        if self._connecting:
            return
        self._connecting = True
        self.b_conn.setEnabled(False)
        self.statusBar().showMessage("ND287を探しています...（画面はそのまま操作できます）")
        dev = self.dev
        self._conn_dev = dev

        def work():
            try:
                dev.close()
                dev.open()
                self._conn_done.emit(True, f"接続: {dev.port}")
            except Exception as e:
                self._conn_done.emit(False, f"接続に失敗しました: {e}")

        threading.Thread(target=work, daemon=True).start()

    def on_connect_done(self, ok, message):
        self._nd_ok = bool(ok)
        self._connecting = False
        self.b_conn.setEnabled(True)
        if self._conn_dev is not None and self._conn_dev is not self.dev:
            # 接続中にプロファイル切替/設定変更で self.dev が差し替わった。
            # 旧デバイスが開いたままだとポートを掴み続け、「接続:」表示なのに
            # 実際は未接続になる。旧を閉じて新しいデバイスで接続し直す
            try:
                self._conn_dev.close()
            except Exception:
                pass
            self._conn_dev = None
            self.connect_device()
            return
        self._conn_dev = None
        self.statusBar().showMessage(message)

    def run_diagnostics(self):
        """全ポート×複数ボーレートでCTRL Bを試す通信診断（バックグラウンド実行）"""
        if self.dev.dummy:
            QtWidgets.QMessageBox.information(
                self, "通信診断", "ダミーモードで起動中のため診断対象がありません"
            )
            return
        if self._connecting:
            self.statusBar().showMessage("接続処理中です。終わってから診断してください")
            return
        self._connecting = True  # 診断中はシリアルを独占する
        self.b_diag.setEnabled(False)
        self.b_conn.setEnabled(False)
        self.statusBar().showMessage("通信診断中...（全ポート×複数ボーレートを試します）")
        dev = self.dev
        baud = self.settings.get("baudrate")
        parity = self.settings.get("parity")

        def work():
            try:
                dev.close()  # 自分で開いているポートも診断対象にするため一旦閉じる
                report = scan_report(baud, parity)
            except Exception as e:
                report = f"診断に失敗しました: {e}"
            self._diag_done.emit(report)

        threading.Thread(target=work, daemon=True).start()

    def on_diagnostics_done(self, report):
        self._connecting = False
        self.b_diag.setEnabled(True)
        self.b_conn.setEnabled(True)
        self.statusBar().showMessage("通信診断が完了しました（接続するには再接続を押してください）")
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("通信診断結果")
        dlg.resize(720, 480)
        v = QtWidgets.QVBoxLayout(dlg)
        text = QtWidgets.QPlainTextEdit(report)
        text.setReadOnly(True)
        text.setStyleSheet("font-family: monospace; font-size: 13px;")
        b_copy = QtWidgets.QPushButton("コピー")
        b_copy.clicked.connect(
            lambda: QtWidgets.QApplication.clipboard().setText(report)
        )
        b_close = QtWidgets.QPushButton("閉じる")
        b_close.clicked.connect(dlg.accept)
        h = QtWidgets.QHBoxLayout()
        h.addStretch(1)
        h.addWidget(b_copy)
        h.addWidget(b_close)
        v.addWidget(text)
        v.addLayout(h)
        dlg.exec()

    def on_profile_changed(self):
        """接続先プロファイル（X32/X31）の切替 → 設定を読み替えて再接続"""
        key = self.profile_combo.currentData()
        if not key or key == self.settings.get("active_profile"):
            return
        self.settings["active_profile"] = key
        apply_active_profile(self.settings)
        try:
            save_settings(self.settings)
        except Exception as e:
            self.statusBar().showMessage(f"設定の保存に失敗しました: {e}")
        if not self.dev.dummy:
            self.dev.close()
            self.dev = ND287Device(
                self.settings["port"], self.settings["baudrate"], self.settings["parity"]
            )
            self.connect_device()
        else:
            self.statusBar().showMessage(
                f"接続先を {PROFILE_LABELS[key]} に切り替えました（ダミーモード中）"
            )

    def show_help(self, start_title=None):
        """アプリ全体＋新機能の詳細ヘルプを開く。start_title があれば、その見出しから開く。"""
        HelpDialog(self, start_title=start_title).exec()

    # ----- 作業の案内（いま何をすればよいかを、1つだけ出す帯。flow_guide.main_flow）-----

    # 2段目の「次にやること」の字の色（青い箱・赤い箱はやめて、字の色と丸だけで知らせる）
    FLOW_STYLE = {
        "do": "",
        "wait": "",
        "stop": "color:#dc2626;",
        "done": "color:#16a34a;",
    }

    def _build_flow_bar(self, tools_menu):
        """1段目のすぐ下に「いまどこ・次にやること・ボタン1つ・つながっている相手」を出す（別の画面は作らない）。"""
        self._flow_machine_done = False     # 機械の準備（パラメータ・測定プログラム）が済んだ／飛ばした
        self._flow_saved = False            # いま画面にある結果を保存した
        self._flow_saved_path = ""
        self._flow_steps = []               # かんたん作成から渡された、測る順番 [{"mode","programs"}]
        self._flow_action = ""
        self._nd_ok = False                 # 表示器（ND287）につながった
        self.addToolBarBreak(QtCore.Qt.TopToolBarArea)
        bar = QtWidgets.QToolBar("作業の案内")
        bar.setObjectName("flowBar")
        bar.setMovable(False)
        bar.setFloatable(False)
        self.flow_bar = bar
        box = QtWidgets.QWidget()
        box.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
        row = QtWidgets.QHBoxLayout(box)
        row.setContentsMargins(6, 2, 6, 2)
        row.setSpacing(12)
        self.flow_steps = main_top.StepStrip(flow_guide.STAGES)
        row.addWidget(self.flow_steps, 0, QtCore.Qt.AlignVCenter)
        self.lbl_flow = QtWidgets.QLabel("")
        self.lbl_flow.setObjectName("flowText")
        self.lbl_flow.setWordWrap(True)
        self.lbl_flow.setTextFormat(QtCore.Qt.PlainText)
        self.lbl_flow.setMinimumWidth(200)
        self.lbl_flow.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
        self.lbl_flow.setFixedHeight(self.lbl_flow.fontMetrics().lineSpacing() * 2)   # 最初は2行ぶん（_fit_flow_text が合わせ直す）
        row.addWidget(self.lbl_flow, 1)
        acts = self._flow_acts = QtWidgets.QBoxLayout(QtWidgets.QBoxLayout.TopToBottom)
        acts.setContentsMargins(0, 0, 0, 0)
        acts.setSpacing(0)
        self.b_flow = QtWidgets.QPushButton("")
        self.b_flow.setObjectName("primary")
        self.b_flow.clicked.connect(self._flow_do)
        acts.addWidget(self.b_flow)
        self.b_flow_skip = QtWidgets.QPushButton("もう入っている（飛ばす）")
        self.b_flow_skip.setObjectName("flowSkip")
        self.b_flow_skip.setCursor(QtCore.Qt.PointingHandCursor)
        self.b_flow_skip.setToolTip("パラメータと測定プログラムが、もう機械に入っているときに押します。測定の準備へ進みます。")
        self.b_flow_skip.clicked.connect(self._flow_skip)
        acts.addWidget(self.b_flow_skip, 0, QtCore.Qt.AlignHCenter)
        row.addLayout(acts)
        row.addWidget(main_top.separator())
        chips = self._flow_chips = QtWidgets.QBoxLayout(QtWidgets.QBoxLayout.TopToBottom)
        chips.setContentsMargins(0, 0, 0, 0)
        chips.setSpacing(2)
        self.chip_machine = main_top.Chip()
        self.chip_machine.setToolTip("機械（制御装置）が LAN で見えているかを表します。押すと「機械と直接つなぐ」を開きます。")
        self.chip_machine.clicked.connect(self.show_focas)
        self.chip_nd = main_top.Chip()
        self.chip_nd.setToolTip("角度を読む表示器（ND287）が PC につながっているかを表します。押すとつなぎ直します。")
        self.chip_nd.clicked.connect(self.connect_device)
        chips.addWidget(self.chip_machine)
        chips.addWidget(self.chip_nd)
        row.addLayout(chips)
        bar.addWidget(box)
        self.addToolBar(QtCore.Qt.TopToolBarArea, bar)
        tools_menu.addSeparator()
        tools_menu.addAction("はじめての手順を見る…",
                             lambda: HelpDialog(self, start_title="はじめての手順").exec())
        tools_menu.addAction("はじめてモード（初心者用）…", self.show_easy_mode)
        tools_menu.addAction("検査アプリ（社内サーバー）にログイン…", self.login_inspection_server)
        self.act_flow = tools_menu.addAction("作業の案内を出す（上の帯）")
        self.act_flow.setCheckable(True)
        self.act_flow.setChecked(bool(self.settings.get("show_flow_guide", True)))
        self.act_flow.toggled.connect(self._flow_toggled)
        bar.setVisible(self.act_flow.isChecked())
        self.flow_timer = QtCore.QTimer(self)
        self.flow_timer.setInterval(700)
        self.flow_timer.timeout.connect(self._refresh_flow)
        self.flow_timer.start()

    def _fit_top(self):
        """上の2段を今の窓の幅に合わせる。1段目: 入りきらないボタンを右から「その他」の中へ。
        2段目: 文の場所が足りなければ、順番の名前を今の所だけにする・文の行数ぶん高さを取る。"""
        avail = self.top_scroll.width() if self.isVisible() else 10 ** 6     # 窓が出る前は幅が決まっていない
        # 全部出したときの幅から、しまうボタンの幅を引いて数える（隠した直後は、入れ物の幅がまだ古いため）
        need = sum(b.sizeHint().width() + 4 for b, _a in self._top_overflow)
        need += sum(w.sizeHint().width() + 4 for w in (self.b_start, self.b_save, self.b_to_machine, self.b_tools))
        need += 5 * 13 + 8                  # かたまりの左右のあき・区切りの線
        if self.isVisible():
            # 上の数え方は目安で、字や環境でボタンの間のあきが違うと足りなくなる（「その他」が右へはみ出す。
            # 2026-12-12 会社PCの試験: 幅1024・字14pt）。全部出したときの実際の幅で、足りない分を足す。
            for b, act in self._top_overflow:
                b.setVisible(True)
            lay = self.top_left.layout()
            if lay is not None:
                lay.invalidate()
                lay.activate()
                real = self.top_left.sizeHint().width()
                gap = real - need
                if gap > 0:
                    need += gap
        moved = False
        for b, act in self._top_overflow:
            hide = need > avail
            b.setVisible(not hide)
            act.setVisible(hide)
            if hide:
                need -= b.sizeHint().width() + 4
                moved = True
        self._top_overflow_sep.setVisible(moved)
        em = self.fontMetrics().horizontalAdvance("あ")
        self.guide.setVisible(avail - need > em * 10)      # ロード名などは、出す場所が十分あるときだけ
        self.top_scroll.setFixedHeight(max(b.sizeHint().height() for b in (self.b_start, self.b_tools))
                                       + self.top_cap_h + 1)
        if hasattr(self, "flow_steps"):
            em = self.lbl_flow.fontMetrics().horizontalAdvance("あ")
            room = (self.flow_bar.width() - self.flow_steps.full_width() - self.b_flow.sizeHint().width()
                    - self.chip_machine.sizeHint().width() - 70)
            # 低い画面（150%表示など）では2段目を1行ぶんに詰める: 順番の名前は今の所だけ・表示は横に並べる
            tight = self._screen_tight()
            if tight != getattr(self, "_flow_tight", None):
                self._flow_tight = tight        # 文の場所を空ける: ボタンと表示の字を短くする（全部の字はマウスを乗せると出る）
                self.b_flow_skip.setText("飛ばす" if tight else "もう入っている（飛ばす）")
                self._flow_key = None
                QtCore.QTimer.singleShot(0, self._refresh_flow)
            side = QtWidgets.QBoxLayout.LeftToRight if tight else QtWidgets.QBoxLayout.TopToBottom
            for lay in (self._flow_acts, self._flow_chips):
                if lay.direction() != side:
                    lay.setDirection(side)
                    lay.setSpacing(6 if tight else (0 if lay is self._flow_acts else 2))
            self.flow_steps.set_compact(tight or room < em * 26)
            QtCore.QTimer.singleShot(0, self._fit_flow_text)

    def _screen_room(self):
        """最大にした窓の中身に使える高さ（画面の使える高さ − 窓の枠・題名の帯）。"""
        scr = self.screen() or QtWidgets.QApplication.primaryScreen()
        avail = scr.availableGeometry().height() if scr else 768
        frame = self.frameGeometry().height() - self.geometry().height() if self.isVisible() else 0
        return avail - max(frame, 32)

    def _screen_tight(self):
        """低い画面か（字の高さの 62 行ぶんに足りない。1920×1080 を 150% 表示にした会社PCがこれ）。"""
        # 字の高さだけで決めると、字が小さく出る環境（試験の画面など）では 640 の画面でも「低くない」になった。
        # 中身に使える高さ 700 未満（1280×672 の会社PC・1366×768 のノート）は、字の大きさによらず低い画面とする。
        return self._screen_room() < max(self.fontMetrics().height() * 62, 700)

    def _fit_flow_text(self, again=2):
        """文の行数ぶんの高さを取る（文が切れないように）。幅が決まり直すことがあるので、少しあとにもう一度見る。"""
        w = self.lbl_flow.width()
        h = self.lbl_flow.heightForWidth(w) if w > 0 else 0
        if h > 0 and h != self.lbl_flow.maximumHeight():
            self.lbl_flow.setFixedHeight(h)     # 高さを決め打つ（決めないと、幅 200 のときの行数ぶんの高さを帯が取ってしまう）
        if again > 0:
            QtCore.QTimer.singleShot(40, lambda: self._fit_flow_text(again - 1))

    def _flow_now_buttons(self, action=""):
        """1段目の「今やる所」のボタンだけ色を変える（帯を隠したら、どれも変えない）。"""
        target = {"open_wizard": self.b_to_machine, "start": self.b_start, "save": self.b_save}.get(action)
        for b in (self.b_to_machine, self.b_start, self.b_save):
            main_top.set_now(b, b is target)

    def _refresh_chips(self):
        host = getattr(self, "_focas_watch_host", "") or ""
        # 号機は出さない（IP から号機は決めない。号機は「機械に入れる」で機械を読んで確かめる）
        short = bool(getattr(self, "_flow_tight", False))
        self.chip_machine.set_state("機械 見えています" if host else "機械 まだつないでいません", bool(host), short=short)
        if getattr(self.dev, "dummy", False):
            self.chip_nd.set_state("表示器 ダミー（実機なし）", True, short=short)
        else:
            self.chip_nd.set_state("表示器 つながっています" if self._nd_ok else "表示器 つながっていません",
                                   self._nd_ok, bad=not self._nd_ok, short=short)

    def _flow_toggled(self, on):
        self.flow_bar.setVisible(bool(on))
        if not on:
            self._flow_now_buttons("")
        else:
            self._flow_key = None
            self._refresh_flow()
        self.settings["show_flow_guide"] = bool(on)
        try:
            save_settings(self.settings)
        except Exception:
            pass

    def _flow_verdict(self):
        """(規格から外れた所の数, 規格と比べた所があるか)。右の表に出ている赤い字・OK/NG を数えるだけ
        （新しい合否の決め方は作らない。画面に出ているものと同じ）。"""
        ng, spec = 0, False
        for tbl in (self.table_series, self.table_series2, self.table_misc):
            if not tbl.isVisibleTo(self):
                continue
            for i in range(tbl.rowCount()):
                for j in range(tbl.columnCount()):
                    it = tbl.item(i, j)
                    if it is None:
                        continue
                    text = it.text()
                    if "≦" in text or "≧" in text or "OK" in text or "NG" in text:
                        spec = True
                    if it.foreground().color().name().lower() == "#dc2626":
                        ng += 1
        return ng, spec

    def _flow_ng_items(self):
        """規格から外れた所（右の表の赤い字）の [(項目名, 値)]。数えるだけの _flow_verdict と同じ見方で、中身も返す。"""
        out = []
        for tbl in (self.table_series, self.table_series2, self.table_misc):
            if not tbl.isVisibleTo(self):
                continue
            heads = [tbl.horizontalHeaderItem(j).text() if tbl.horizontalHeaderItem(j) else "" for j in range(tbl.columnCount())]
            for i in range(tbl.rowCount()):
                first = tbl.item(i, 0).text() if tbl.item(i, 0) is not None else ""
                for j in range(tbl.columnCount()):
                    it = tbl.item(i, j)
                    if it is not None and it.foreground().color().name().lower() == "#dc2626":
                        if j == 0:          # 行の名前そのものが赤い行（総合バックラッシの行など）: 見出し「項目」を名前にしない
                            out.append((it.text() or f"{i + 1}行目", ""))
                            continue
                        name = " ".join(x for x in (first, heads[j]) if x) or first
                        out.append((name or f"{i + 1}行目", it.text()))
        return out

    def _flow_inputs(self):
        capturing = self.seq is not None and not self.seq.done()
        count = (0, 0)
        if capturing:
            try:
                count = (self.seq.idx if hasattr(self.seq, "idx") else 0, len(self.seq))
            except Exception:
                count = (0, 0)
        finished = ((not capturing) and getattr(self, "_flow_measured", False)
                    and self.has_view_data() and self.b_save.isEnabled())   # 読み込んだ過去の結果は数えない
        ng, spec = self._flow_verdict() if finished else (0, False)
        host = getattr(self, "_focas_watch_host", "") or ""
        unit = ""                        # IP から号機は決めない
        steps = self._flow_steps
        mode = self.current_mode()
        cur = next((x for x in steps if x["mode"] == mode), None)
        nxt = ""
        if cur is not None and steps.index(cur) + 1 < len(steps):
            nxt = steps[steps.index(cur) + 1]["mode"]
        model = self.e_model.text().strip()
        unknown = bool(model and not self.is_repeat() and not self.is_tilt() and self.masters
                       and self.master_cond is None
                       and not (self.masters.get("user_rotary") or {}).get(model.upper())
                       and not getattr(self, "_reg_applied", False)                       # 種類別の登録から入った
                       and not [k for k in (getattr(self, "_kind_registered", None) or []) if k])   # 種類ごとの登録がある
        return dict(
            nd_ok=self._nd_ok, nd_dummy=bool(getattr(self.dev, "dummy", False)),
            machine_host=host, machine_unit=unit or "", machine_done=self._flow_machine_done,
            missing=tuple(self.missing_required_fields()), capturing=capturing, count=count,
            finished=finished, ng=ng, has_spec=spec, saved=self._flow_saved,
            saved_path=self._flow_saved_path, programs=tuple(cur["programs"]) if cur else (),
            next_mode=nxt, mode=mode, model_unknown=unknown,
            more=self._flow_more(), driver=self.chosen_kind() == "セミ・駆動装置")

    def _refresh_flow(self):
        if not self.flow_bar.isVisible():
            return
        self._refresh_chips()
        if self.isVisible() and not getattr(self, "_flow_polished", False):
            self._flow_polished = True      # 窓が出る前に付けた「今やる所」の色は効かないので、出たあと1回付け直す
            self._flow_key = None
        try:
            g = flow_guide.main_flow(**self._flow_inputs())
        except Exception:
            return
        key = (g["stage"], g["kind"], g["text"], g["button"], g["skip"])
        if key == getattr(self, "_flow_key", None):
            return
        self._flow_key = key
        self._flow_action = g["action"]
        self.flow_steps.set_stage(g["stage"])
        head = {"do": "次にやること: ", "wait": "", "stop": "", "done": "✓ "}[g["kind"]]
        self.lbl_flow.setText(head + g.get("short", g["text"]))     # 短い文。全部の文はマウスを乗せると出る
        self.lbl_flow.setToolTip(g["text"])
        self.lbl_flow.setStyleSheet("font-weight:bold;" + self.FLOW_STYLE[g["kind"]])
        self._fit_flow_text(0)
        QtCore.QTimer.singleShot(0, self._fit_flow_text)
        self._flow_now_buttons(g["action"])
        self.b_flow.setVisible(bool(g["button"]))
        label = g["button"]
        if getattr(self, "_flow_tight", False) and "（" in label:      # 低い画面では（）の中を省く
            label = label.split("（", 1)[0] + label.rsplit("）", 1)[-1]
        self.b_flow.setText(label)
        self.b_flow_skip.setVisible(bool(g["skip"]))

    def _flow_skip(self):
        self._flow_machine_done = True
        self._refresh_flow()

    def _flow_do(self):
        """帯のボタン。今ある機能を呼ぶだけ（新しい処理は作らない）。"""
        act = self._flow_action
        if act == "open_wizard":
            self.show_param_dialog()
        elif act == "reconnect":
            self.connect_device()
        elif act == "focus":
            for name, wd in (("型式", self.e_model), ("機番", self.e_machine),
                             ("名前", self.e_operator), ("測定温度", self.e_temp)):
                if name in self.missing_required_fields():
                    wd.setFocus()
                    break
        elif act == "start":
            if self.missing_required_fields() or self._ask_suffix_before_start():
                self.start()
        elif act == "save":
            self.save()
        elif act == "next_mode":
            g = self._flow_inputs()
            if g["next_mode"]:
                self.mode_combo.setCurrentText(g["next_mode"])     # 測り方を切り替える（保存済みの結果は画面から消える）
                self.on_model_entered()
        elif act == "new":
            self._flow_machine_done = False
            self._flow_steps = []
            self.discard_measurement()
        self._refresh_flow()

    def show_restore_machine(self):
        """測り終えたあと、機械に書いたパラメータを書く前の値に戻す（今ある「前回書いた分を元の値に戻す」を開くだけ）。
        はじめてモードの「おつかれさまでした」からも呼ぶ。2026-12-12 利用者「パラメータを終わった後に押すボタン。はじめてモード以外でも」。"""
        for _round in range(10):
            d = FocasWriteDialog(self, self.settings, None, undo_only=True, auto=True, auto_backup=True,
                                 subtitle="測り終えたら: 機械に書いたパラメータを、書く前の値に戻します（一覧を見て確かめてから戻します）。"
                                          "1回で戻すのは、いちばん新しい書込の1回分です。")
            d.setWindowTitle("機械を元に戻す（書く前の値に）")
            d.exec()
            more = self._restore_more(d)
            if more is None:
                return
            if QtWidgets.QMessageBox.question(
                    self, "機械を元に戻す",
                    f"その前（{more.job_time or '日時不明'}）に書いた {len(more.written())} 件も、まだ機械に残っています。\n"
                    "続けて戻しますか？", QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                    QtWidgets.QMessageBox.No) != QtWidgets.QMessageBox.Yes:
                return

    @staticmethod
    def _restore_more(d):
        """元に戻す窓で1回分を戻し終えたあと、同じ機械に、その前の書込がまだ残っていれば、その結果。無ければ None。
        （設計の見直し 7: 1回押しただけでは、その前の書込の分が残っていた）"""
        if not getattr(d, "_undone_once", False):
            return None
        try:
            cnc_id = (d._ident or {}).get("cnc_id")
            return focas_ops.find_pending_job(d._root(), cnc_id)
        except Exception:
            return None

    # ----- はじめてモード（初心者用。今の機能を呼ぶだけ。easy_mode.py） -----

    def login_inspection_server(self):
        """検査アプリ（社内サーバー CR0230）にこのPCでログインする。
        社内サーバーの管理の道具が作る device-login.json を選ぶだけ。合言葉は覚えず、札だけ残す（pb_sync.py）。"""
        from .pb_sync import PbSync, NotLoggedIn, PbError
        sync = make_web_sync(self.settings)
        if not isinstance(sync, PbSync):
            QtWidgets.QMessageBox.information(self, "検査アプリにログイン",
                                              "今の送り先は Firebase です（設定 webapp_backend）。ログインは要りません。")
            return
        state = "ログインしています" if sync.logged_in() else "まだログインしていません"
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, f"端末のログインのファイル（device-login.json）を選ぶ — 今は{state}",
            "", "端末のログイン (*.json)")
        if not path:
            return
        try:
            sync.login_with_file(path)
        except (PbError, NotLoggedIn, ValueError, OSError) as e:
            QtWidgets.QMessageBox.warning(self, "検査アプリにログイン", f"ログインできませんでした。\n{e}")
            return
        except Exception as e:                       # 網の切れ・証明書
            QtWidgets.QMessageBox.warning(self, "検査アプリにログイン",
                                          f"社内サーバーにつながりませんでした（{sync.url}）。\n{e}")
            return
        QtWidgets.QMessageBox.information(self, "検査アプリにログイン",
                                          "ログインしました。合言葉はこのPCに残していません。\n"
                                          "選んだファイルは、もう要らなければ消してかまいません。")

    def show_easy_mode(self):
        from . import easy_mode, easy_machine
        poller = easy_machine.MachinePoller(self.settings)
        poller.start()
        dlg = easy_mode.EasyModeDialog(self, poller)
        self._easy_dlg = dlg                      # 検査アプリからの準備・開始を、はじめてモードへ回す（handle_prepare / handle_start_capture）
        panel = getattr(self, "link_panel", None)
        if panel is not None:
            # はじめてモードは他の窓を押せなくする(exec)。小さな窓を本体の子のままにすると、測定完了・次へ・不良内容が押せない。
            #   開いている間だけはじめてモードの子にする（閉じたら本体へ戻す）。2026-12-20
            panel.reparent(dlg)
        try:
            dlg.exec()
        finally:
            self._easy_dlg = None
            if panel is not None:
                panel.reparent(self)
        self._refresh_flow()

    def easy_ctx(self):
        g = self._flow_inputs()
        try:
            counter_reset = FanucConfig.from_settings(self.settings).counter_reset
        except Exception:
            counter_reset = True
        return dict(missing=g["missing"], capturing=g["capturing"], count=g["count"], finished=g["finished"],
                    ng=g["ng"], has_spec=g["has_spec"], saved=g["saved"], saved_path=g["saved_path"],
                    programs=g["programs"], next_mode=g["next_mode"], mode=g["mode"], counter_reset=counter_reset,
                    param_estop=focas_ops.estop_mode(True),
                    has_data=self.has_view_data(), ng_items=self._safe_ng_items(g["ng"]),
                    model=self.e_model.text().strip(), serial=self.e_machine.text().strip(), kind=self._easy_kind_name(),
                    nd_ok=g["nd_ok"], nd_dummy=g["nd_dummy"], now=self._now_snapshot(), **self._easy_view())

    def _now_snapshot(self):
        """「今回の作業」の札に出す、決まったことと出どころ。条件の出どころは、いまの登録を見て決める（読むだけ）。"""
        try:
            tilt = self.is_tilt()
            self.now.set(tilt=tilt, what="repeat" if self.is_repeat() else ("both" if self.is_combined() else "division"))
            st = self.easy_cond_state()
            base = st["rep"] if self.is_repeat() and not self.is_combined() else st["div"]       # 再現性だけを測るときは、再現性の登録を見る（分割の登録を見て「登録から」と出していた）
            src = base if base in ("登録", "会社の一覧") else None
            if src is None and self.now.cond_once and self.now.cond_once == self.e_model.text().strip():
                src = "手(今回だけ)"
            self.now.set(cond_source=(tilt, src))
        except Exception:
            pass
        return self.now.snapshot()

    def easy_plan(self):
        """これから測る中身（はじめてモードが、測る前に見せる。読むだけ。取込は始めない）。
        {"model","mode","kind","rows":[(向き, 点数)],"total","cond":[文],"spec":[文],"usual":文,"programs":[番号]}。
        点数は取込開始と同じ組み立て（build_sequence）、規格は右の表と同じ（_spec_text）、時間は「測定にかかった時間.csv」。"""
        seq = self.build_sequence()
        tilt_names = self.is_tilt() and not self.is_repeat()
        # 傾斜の分割は、行の名前も「傾斜」にする（見出しは傾斜なのに「ホイール CW」と出ていた。2026-12-12 利用者）
        rows = [(str(label).replace("ホイール", "傾斜") if tilt_names else str(label), int(req)) for label, _cur, req in seq.counts()]
        total = len(seq)
        cond, spec = [], []
        rep = self.is_repeat()
        if not rep:
            if self.is_tilt():
                cond.append(f"傾斜: {self.e_wstart.value():g}° から {self.e_wend.value():g}° まで、{self.e_wheel.value():g}° ごと")
            else:
                cond.append(f"ホイール: 1周を {self.e_wheel.value():g}° ごと")
            wn = next((n for label, n in rows if "ウォーム" in label), None)
            from . import masters as _MS
            if wn is not None:                                   # ウォームを測らないときは、条件にも規格にも出さない
                cond.append(_MS.worm_text(self.e_start.value(), self.e_range.value(), self.e_worm.value(), wn))
            for grp, name in (("wheel", "傾斜" if tilt_names else "ホイール"), ("worm", "ウォーム")):
                if grp == "worm" and wn is None:
                    continue
                parts = [f"{label} {self._spec_text(grp, kind)}" for kind, label in
                         (("single", "単一誤差"), ("adjacent", "隣接誤差"), ("slope", "傾き")) if self._spec_limit(grp, kind)]
                if parts:
                    spec.append(f"{name}: " + "　".join(parts))
        if rep or self.is_combined():
            try:
                blocks = list(self.repeat_blocks())
            except Exception:
                blocks = []
            if blocks:
                cond.append("再現性: " + "・".join(f"{b:g}°" for b in blocks) + f" の {len(blocks)} か所に、{self.e_repeats.value()} 回ずつ")
                if self.is_tilt() and getattr(self, "_tilt_rep_guess", False) and not getattr(self, "_easy_rep_set", False):
                    # 傾斜の再現性は、位置は分割の範囲の中（登録 209 型式のうち 152 で同じ）。箇所数は型式で 3〜7 と違う（5 が 88・4 が 72・6 が 35）。
                    # 登録が無いときの箇所数は決めつけない（2026-12-13 コーディネーター経由の指摘・利用者 12-05「箇所数は再現データから分かる」）
                    cond.append(f"（箇所数 {len(blocks)}・回数 {self.e_repeats.value()} は画面の初めの値です。登録が無いので、過去の再現データと違えば直してください）")
        usual = ""
        try:
            from . import live_guide as LG, live_guide_ui
            sec, n = LG.usual_seconds(LG.load_times(live_guide_ui.time_path(self.settings)), self.e_model.text(),
                                      self.current_mode(), total)
            usual = f"前は {LG.minutes_text(sec)} でした（{n} 回の記録）" if sec else "時間の記録は、まだありません（測り終わると残ります）"
        except Exception:
            usual = ""
        g = self._flow_inputs()
        return dict(model=self.e_model.text().strip(), mode=self.current_mode(), kind=self._easy_kind_name(),
                    kind_registered=bool(self.active_kind()),          # kind は選んだ種類（登録が無くても）。測り方を表から入れたかはこちら
                    rows=rows, total=total, cond=cond, spec=spec, usual=usual, programs=list(g.get("programs") or ()))

    def _easy_kind_name(self):
        """いま選ばれている測定の種類の名前（セミ・モーター など）。種類の登録が無い型式は ""。はじめてモードの上の帯に出すだけ。"""
        try:
            k = self.chosen_kind()
            return str(k or "") if isinstance(k, str) else str(getattr(k, "name", "") or "")
        except Exception:
            return ""

    def _safe_ng_items(self, ng):
        try:
            return self._flow_ng_items() if ng else []
        except Exception:
            return []

    def _easy_view(self):
        """画面に出ている結果の、規格から外れた所の数（画面の赤い字を数えるだけ）。"""
        try:
            ng, spec = self._flow_verdict() if self.has_view_data() else (0, False)
        except Exception:
            ng, spec = 0, False
        try:
            items = self._flow_ng_items() if (self.has_view_data() and ng) else []
        except Exception:
            items = []
        return dict(view_ng=ng, view_spec=spec, view_ng_items=items)

    def easy_open_past(self):
        """保存した結果をえらぶ（通常の「過去データ」と同じ画面）。"""
        PastDataDialog(self).exec()

    def easy_open_carto_run(self):
        """はじめてモード「レニショーで測る」から、CARTO の通し測定の窓を開く。"""
        self.show_carto_run()

    def easy_load_rta(self):
        """はじめてモード「レニショーで測る」から、CARTO の結果（RTA）を読み込む（ロードと同じ）。"""
        self.load()

    def easy_print(self):
        self.print_report()

    def easy_pdf(self):
        self.save_report_pdf()

    def easy_alarm_info(self, query):
        """番号やことばでアラームを探す。[(番号, 題名, 原因, やること)] を返す（アラーム検索と同じ中身）。"""
        from . import fanuc_alarms
        rows = fanuc_alarms.search_alarms_ranked(fanuc_alarms.load_alarms(self.settings.get("fanuc_alarm_csv")), query)
        return [(a.get("code", ""), a.get("title", ""), a.get("cause", ""), a.get("remedy", "")) for a in rows[:5]]

    def easy_start_capture(self):
        """取込開始（測定の画面の「取込開始」と同じ）。入っていない欄があれば、理由を投げる。"""
        missing = self.missing_required_fields()
        if missing:
            raise RuntimeError("入れていない欄があります: " + "、".join(missing))
        self.start()
        if self.seq is None:
            raise RuntimeError(getattr(self, "_start_refused", "") or
                               "理由が分かりません。主画面の下の帯に出ている文を見てください")
        if getattr(self, "active_work_id", None):          # 検査アプリから開始が来ていた: 取込が始まったと返す
            self.push_event(self.active_work_id, "capturing")

    def easy_recent_state(self):
        """最近の作業に残す、いまの設定（型式・測り方・種類・軸）。"""
        tilt = self.is_tilt()
        return {"model": self.e_model.text().strip(), "mode": self.current_mode(), "kind": self.chosen_kind(tilt), "tilt": tilt}

    def easy_apply_recent(self, rec):
        """最近の作業の設定を入れる（型式・測り方・種類。機械・測定には触らない）。"""
        self.e_model.setText(str(rec.get("model") or ""))
        self.easy_reset_conditions()
        self.on_model_entered()
        if rec.get("mode"):
            self.mode_combo.setCurrentText(str(rec["mode"]))
            self.on_model_entered()
        if rec.get("kind"):
            self.set_measure_kind(rec["kind"], bool(rec.get("tilt")))

    def easy_save(self):
        """セーブ（測定の画面の「セーブ」と同じ。上書きの確認などは、今までどおり出る）。"""
        self._easy_saving = True                    # 「送ったプログラムを消しますか」は、はじめてモードの最後の頁で出す
        try:
            self.save()
        finally:
            self._easy_saving = False

    def easy_undo(self):
        """1か所もどす（通常の画面の「1点戻る」と同じ）。"""
        self.undo()

    def easy_cancel(self):
        """取込を中止する（通常の画面の「中止」と同じ。測った値は消える。確かめるのは、はじめてモード側）。"""
        self.cancel()

    def easy_open_folder(self):
        """保存した場所（フォルダ）を開く。"""
        path = getattr(self, "_flow_saved_path", "") or ""
        if not path:
            raise RuntimeError("まだ保存していません")
        from PySide6 import QtGui, QtCore
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(Path(path).parent)))

    # ----- はじめてモード: 測定条件の入れ方・登録 -----
    _EASY_COND = {"wheel": "e_wheel", "worm": "e_worm", "range": "e_range", "start": "e_start",
                  "wstart": "e_wstart", "wend": "e_wend", "blocks": "e_blocks", "repeats": "e_repeats",
                  "rstart": "e_rstart", "rend": "e_rend"}

    def easy_reset_conditions(self):
        """はじめてモードで型式・製品が替わったとき: 測定条件を初めの値にもどす（そのあと新しい型式の登録が入る）。
        登録の無い型式に、前の製品の条件が残って「これから測る中身」に出ていた（2026-12-12 本物の画面）。"""
        for k, v in (getattr(self, "_easy_cond_defaults", None) or {}).items():
            try:
                self.easy_cond_set(k, v)
            except Exception:
                pass
        try:                                        # 主点評価（1/N）も前の製品のものを残さない（残ると「測定12等分と割り切れません」と出る）
            self.e_evald.setValue(0)
        except Exception:
            pass
        self._easy_range_set = set()               # 初めの値を入れ直しただけで、人の入力ではない
        self._easy_rep_set = False
        self._easy_blocks_set = False
        self._tilt_rep_guess = False
        self._tilt_range_ok = False

    def easy_cond_get(self):
        return {k: getattr(self, a).value() for k, a in self._EASY_COND.items()}

    def easy_cond_set(self, key, val):
        w = getattr(self, self._EASY_COND[key])
        w.setValue(int(val) if key in ("blocks", "repeats") else float(val))
        if key in ("wstart", "wend"):             # 傾斜の範囲は、人が「どこから」「どこまで」の両方を入れたときに決まる（仮の数字では決まらない）
            got = getattr(self, "_easy_range_set", None)
            if got is None:
                got = self._easy_range_set = set()
            got.add(key)
            if {"wstart", "wend"} <= got:
                self._tilt_range_ok = True
                self._tilt_repeat_from_division()
        if key in ("rstart", "rend"):                # 人が再現性の位置を入れた: 分割の範囲で置き換えない
            self._easy_rep_set = True
        if key == "blocks":                          # 人が箇所数を入れた: 傾斜の初めの5か所で置き換えない
            self._easy_blocks_set = True

    def _tilt_repeat_from_division(self):
        """傾斜の再現性の位置は、分割で測った範囲の中（2026-12-05 利用者「傾斜軸は分割で測った範囲」）。
        登録も人の入力も無いのに、回転の初めの値 0・90・180・270° のまま出ていた（2026-12-13 流れの写真: 傾斜 0〜90° なのに 180°・270°）。"""
        if not self.is_tilt() or getattr(self, "_easy_rep_set", False) or not getattr(self, "_tilt_range_ok", False):
            return False
        lo, hi = sorted((self.e_wstart.value(), self.e_wend.value()))
        if hi <= lo:
            return False
        self.e_rstart.setValue(lo)
        self.e_rend.setValue(hi)
        if not getattr(self, "_easy_blocks_set", False):
            # 過去の傾斜の再現性ファイル(.RSK 500件・会社PC 12-20)の箇所数は 5か所 195件・6か所 164件・4か所 89件・3か所 37件（回数はほぼ7）。
            # ファイルに角度は入っていない（箇所数と回数だけ）ので、範囲を等分する。初めの箇所数は一番多い5。登録・人の入力があればそちら。
            self.e_blocks.setValue(5)
        self._tilt_rep_guess = True                  # 箇所数・回数は登録でも人の入力でもない（画面の初めの値）。画面にそう出す
        return True

    def easy_tilt_range_pending(self):
        """傾斜の測る範囲がまだ決まっていない（登録も、人の入力も無い）か。はじめてモードの「分割の条件」が、仮の数字を見せず空欄にする。"""
        return bool(self.is_tilt() and not self._tilt_range_ok)

    def easy_cond_mode(self, kind, tilt):
        """何を測るか（division／repeat／one）と回転か傾斜かを、測定の画面のモードに入れる。
        そのあと型式の登録を読み直す（登録があれば、その値が入る）。"""
        from .wizard_programs import MODE_FOR
        self._easy_range_set = set()               # 傾斜の範囲を入れ直す（前の入力は引き継がない）
        self.mode_combo.setCurrentText(MODE_FOR[kind][1 if tilt else 0])
        self.on_model_entered()

    def easy_cond_state(self):
        """画面の型式・モードと、その型式の条件が どこにあるか。
        {"model","mode","tilt","div":"登録"/"会社の一覧"/"なし","rep":"登録"/"なし","div_same_master":bool,
         "blocks":[角度…]}"""
        from .masters import find_entry, condition_params
        text = self.e_model.text().strip()
        key = text.upper()
        tilt = self.is_tilt()
        m = self.masters or {}
        rep = "登録" if key and m.get("user_tilt_repeat" if tilt else "user_rotary_repeat", {}).get(key) else "なし"
        if tilt:
            div = "登録" if key and m.get("user_tilt", {}).get(key) else "なし"
        elif key and m.get("user_rotary", {}).get(key):
            div = "登録"
        elif text and find_entry(m.get("conditions", {}), text):
            div = "会社の一覧"
        else:
            div = "なし"
        try:                                                # 種類別の登録（測定条件_種類別.xlsx）に、選んだ種類があれば、分割は「登録」
            ck = self.chosen_kind()
            if div == "なし" and text and ck and ck in KR.kinds_for(self.kind_table, text, tilt):
                div = "登録"
        except Exception:
            pass
        same = False
        if div == "会社の一覧":
            try:
                p = condition_params(find_entry(m["conditions"], text), find_entry(m["judgement"], text))
                same = (abs(p.get("wheel_pitch", -1) - self.e_wheel.value()) < 1e-9
                        and abs(p.get("worm_pitch", -1) - self.e_worm.value()) < 1e-9
                        and abs(p.get("worm_range", -1) - self.e_range.value()) < 1e-9)
            except Exception:
                same = False
        try:
            blocks = list(self.repeat_blocks())
        except Exception:
            blocks = []
        return dict(model=text, mode=self.current_mode(), tilt=tilt, div=div, rep=rep,
                    div_same_master=same, blocks=blocks)

    def easy_cond_register(self, kind, tilt):
        """要る分（分割・再現性）を、画面の値で登録する。会社の一覧と同じ値のときは、分割を登録しない。
        戻り値: 文のリスト（何を登録した／しなかった）。"""
        from .masters import upsert_user_condition, _user_path
        text = self.e_model.text().strip()
        if not text:
            raise RuntimeError("型式を入れてください")
        st = self.easy_cond_state()
        targets = condition_targets()
        out = []
        want = []
        if kind in ("division", "one"):
            want.append("傾斜分割" if tilt else "回転分割")
        if kind in ("repeat", "one"):
            want.append("傾斜再現" if tilt else "回転再現")
        for name in want:
            spec = targets[name]
            if not spec["repeat"] and not tilt and st["div"] == "会社の一覧" and st["div_same_master"]:
                out.append("分割: もう会社の一覧に登録されています（そのまま使います）")
                continue
            rec = condition_record(self, spec)
            upsert_user_condition(_user_path(self.settings, spec["key"], spec["default"]), spec["fields"], rec)
            out.append(f"{name[2:]}: 登録しました")
        self.reload_masters()
        mk = self.chosen_kind(tilt)
        if mk and want:                       # 種類を選んでいれば、種類別の表にも同じ値を入れる（次から種類を選ぶだけで入る）
            try:
                vals = self.easy_cond_get()
                rec = KR.screen_row(tilt, vals, division=kind in ("division", "one"), repeat=kind in ("repeat", "one"))
                if self.measure_scale:
                    rec[KR.K.VARIANT] = self.measure_scale
                KR.register_one(self.settings, text, tilt, mk, rec)
                out.append(f"{KR.label(mk)}の測り方としても登録しました（測定条件_種類別.xlsx）")
                self.reload_kind_table()
            except Exception as e:
                out.append(f"{KR.label(mk)}の測り方としては登録できませんでした: {e}")
        return out

    def easy_once_masters(self, base):
        """「今回だけ手で入れる」: 型式の測り方を、主画面の値にした写し（登録はしない）。機械に送るプログラムを作るのに使う。"""
        model = self.e_model.text().strip()
        m = dict(base or {})
        if not model:
            return m
        m["_once"] = True                       # 手で入れた値で作る印（種類別の登録に再現性が無くても、画面の再現性の値で作る）
        keys = {"回転分割": "user_rotary", "傾斜分割": "user_tilt",
                "回転再現": "user_rotary_repeat", "傾斜再現": "user_tilt_repeat"}
        for name, spec in condition_targets().items():
            try:
                rec = condition_record(self, spec)
            except Exception:
                rec = None
            if rec:
                k = keys[name]
                m[k] = dict(m.get(k) or {})
                m[k][model.upper()] = rec
        return m

    def easy_register_state(self):
        """保存後の画面の「この測定条件で登録する」用。いまの型式・種類・軸の登録が、画面の条件と同じか。
        {"ok","why","model","kind","label","tilt","had","same","axes":{"傾斜":bool,"回転":bool}}"""
        model = self.e_model.text().strip()
        kind = self.chosen_kind()
        tilt = self.is_tilt()
        if not model:
            return {"ok": False, "why": "型式が入っていないので登録できません"}
        if not kind:
            return {"ok": False, "why": "種類を選ぶと登録できます"}
        rec = self.kind_screen_values()
        cur, _p, _e = KR.resolve(self.kind_table, model, tilt, kind, self.measure_scale)

        def same(a, b):
            try:
                return abs(float(a) - float(b)) < 1e-9
            except (TypeError, ValueError):
                return str(a or "").strip() == str(b or "").strip()
        is_same = cur is not None and all(same(cur.get(k), v) for k, v in rec.items())
        axes = {name: kind in KR.kinds_for(self.kind_table, model, t) for name, t in (("傾斜", True), ("回転", False))}
        return {"ok": True, "why": "", "model": model, "kind": kind, "label": KR.label(kind), "tilt": tilt,
                "had": cur is not None, "same": is_same, "axes": axes,
                "what": "再現性" if self.is_repeat() else ("分割＋再現性" if self.is_combined() else "分割")}

    def easy_plan_diff(self):
        """主画面の条件が、型式・種類の登録と違う欄 [(欄, 登録の値, 画面の値)]。種類の登録を使っていないときは []。
        2026-12-12 利用者: 主画面で手で変えた値で、黙って測らない。"""
        model = self.e_model.text().strip()
        kind = self.active_kind()
        if not model or not kind:
            return []
        tilt = self.is_tilt()
        cur, _p, _e = KR.resolve(self.kind_table, model, tilt, kind, self.measure_scale)
        if cur is None:
            return []
        out = []
        for k, v in self.kind_screen_values().items():
            r = cur.get(k)
            if r is None or str(r).strip() == "":
                continue                                   # 登録が空の欄（歯数から決める等）は比べない
            try:
                same = abs(float(r) - float(v)) < 1e-9
            except (TypeError, ValueError):
                same = str(r).strip() == str(v).strip()
            if not same:
                out.append((k, f"{r}", f"{v}"))
        return out

    def easy_reset_to_registered(self):
        """「登録どおりにもどす」: 型式・種類の登録をもう一度入れる（型式を入れたときと同じ読み込み）。"""
        self.on_model_entered()

    def easy_repeat_mode(self):
        """いまが分割なら、同じ軸の再現性のモード名（"傾斜再現性" など）。再現性・まとめて測るときは ""。"""
        if self.is_repeat() or self.is_combined():
            return ""
        name = "傾斜再現性" if self.is_tilt() else "回転再現性"
        return name if name in MODES else ""

    def easy_set_mode_tilt(self, tilt):
        """測る軸だけを替える（分割／再現性の別はそのまま）。同じなら何もしない。"""
        if self.is_tilt() == bool(tilt):
            return
        cur = self.current_mode()
        new = cur.replace("回転", "傾斜") if tilt else cur.replace("傾斜", "回転")
        if new in MODES and new != cur:
            self.mode_combo.setCurrentText(new)
            self.on_model_entered()

    def easy_next_mode(self, mode):
        self.mode_combo.setCurrentText(mode)
        self.on_model_entered()
        self._flow_saved = False

    def easy_make_wizard(self, parent):
        """かんたん作成を作る（はじめてモードが、自分の画面の中に入れる）。"""
        return ParamWizardDialog(parent, self.settings, model=self.e_model.text().strip(), probe_machine=True,
                                 kind=self.active_kind(), kind_table=self.kind_table)

    def easy_machine_in_env(self):
        """はじめてモードの「機械に入れる」専用画面に渡すもの（easy_machine_in_ui）。"""
        def set_model(m):
            if self.e_model.text().strip() != m:
                self.e_model.setText(m)
                self.easy_reset_conditions()      # 前の製品の条件を残さない（登録があれば、このあと入る）
                self.on_model_entered()
        return {"carto_program": self.easy_carto_program,   # フル⇔セミの切替: 用意する CARTO のプログラムと、切替後の条件
                "carto_stage": self.easy_carto_stage,
                "how_first": True,                          # 「何で回しますか」を伝票番号の前に聞く（2026-12-14 ゆうさん）
                "settings": self.settings, "set_model": set_model, "save_settings": self.easy_save_settings,
                "client_factory": getattr(self, "_rz_client_factory", None), "port_open": getattr(self, "_rz_port_open", None),
                "model_fn": lambda: self.e_model.text().strip(),
                "serial_fn": lambda: self.e_machine.text().strip(),
                "kind_fn": lambda tilt=None: (self.active_kind(tilt), self.measure_scale),
                "chosen_kind_fn": self.chosen_kind,
                "now": self.now,                            # 今回なにを測るか（1か所）
                "plan_fn": self.easy_plan,                  # 製品の頁で、測る中身（点数・条件・規格）を見せる
                "set_mode_tilt": self.easy_set_mode_tilt,   # 製品の頁で測る軸を選んだ: 主画面の測り方も同じ軸に
                "kind_table_fn": lambda: self.kind_table,
                "register_kind": lambda: (self.show_kind_conditions(self.e_model.text().strip()), self.refresh_kind_choices()),     # 測定条件が無い型式は、その場で登録して先へ進む
                "register_cond": self.show_condition_editor,
                "kinds_fn": lambda tilt=None: (self.easy_kind_state(tilt).get("kinds") or [], self.active_kind(tilt)),     # 登録した種類が複数で、決まらないとき、選んでもらう
                "set_kind": self.easy_set_kind,
                # 型式でさがす の候補に、その型式の登録してある測り方（モーター／駆動装置…）を出す（写真の見直し E8）
                "kinds_of_model": lambda model, tilt: [KR.label(k) for k in KR.kinds_for(self.kind_table, model, bool(tilt))],
                # 製品の容量が不明のとき、その場で容量の表を開く（motor_capacity_ui。別スレッドの窓を開くだけ）
                "open_motor_capacity": lambda parent, model="", motor_id="": __import__(
                    "nd287_app.motor_capacity_ui", fromlist=["x"]).open_editor(
                    parent, focus_model=model, focus_id=motor_id, path=_motor_table_path(self.settings))}

    def easy_carto_program(self, loop_text, tilt, axis=""):
        """CARTO の画面をこの回に使っていれば、その条件で段だけ変えた (番号, 中身)。使っていなければ None。"""
        dlg = getattr(self, "_carto_run", None)
        if dlg is None:
            return None
        from .carto_dialog import program_for
        return program_for(dlg, loop_text, tilt, axis)

    def easy_carto_stage(self, loop_text, tilt):
        """切替の後: CARTO の条件をその段にする（画面をまだ開いていなければ、開くときに入れる）。"""
        self._carto_stage = (loop_text, bool(tilt))
        dlg = getattr(self, "_carto_run", None)
        if dlg is not None:
            dlg.set_stage(loop_text, tilt)

    def easy_apply_handoff(self, h):
        """専用画面で測定プログラムを送り終えた: 型式と測り方（モード）を、送ったプログラムに合わせて入れる。"""
        self._apply_wizard_handoff(h)

    def easy_save_settings(self):
        """無視するアラーム・確かめた型など、設定に残すものを保存する。"""
        from . import settings as S
        S.save_settings(self.settings)

    def easy_param_list(self):
        """パラメータを手で打つ人に、番号と値の一覧を見せる（かんたん作成の「全部表示」。設定の表示方法は変えない）。"""
        w = ParamWizardDialog(self, self.settings, model=self.e_model.text().strip())
        try:
            w._mode = "full"
            w._apply_mode()
        except Exception:
            pass
        w.exec()

    def easy_wizard_result(self, dlg):
        """中のかんたん作成が終わった。測定の画面に型式と測り方を入れて、結果を返す。
        {"handoff": 機械に入れ終えた, "cycled": 電源の入れ直しが要った}"""
        h = getattr(dlg, "handoff", None)
        self._take_wizard_rows(dlg)
        self._take_wizard_motor(dlg)
        self._apply_wizard_handoff(h)
        return {"handoff": bool(h and h.get("steps")), "cycled": bool(getattr(dlg, "power_cycled", False))}

    def _take_wizard_rows(self, dlg):
        """かんたん作成（通常画面の窓）で決めた・書いた内容を、保存するCSVの「作業の記録」に貯める。"""
        try:
            self.work_rec.merge_rows(WR.wizard_rows(dlg))
        except Exception:
            pass

    def _take_wizard_motor(self, dlg):
        """かんたん作成で「社内の仮モーター」を選んでいたら、機番の末尾の自動の記号を「仮」にする。"""
        try:
            temp = (dlg.cmb_motor.currentData() == "temp") or ("temp" in set((getattr(dlg, "_motor_kind", {}) or {}).values()))
        except Exception:
            return
        try:
            semi = dlg.cmb_semi.currentData() == "semi"
        except Exception:
            semi = False
        self.set_suffix_motor(temp, semi)

    def set_suffix_motor(self, temp, semi):
        """機番の末尾の自動の記号を、機械に入れたモーター（仮）・セミクロに合わせる。通常画面とはじめてモードの両方がここを通る。"""
        self.suffix_motor = "temp" if temp else ""
        self.suffix_semi = bool(semi)
        self.apply_auto_suffix()

    def _apply_wizard_handoff(self, h):
        """かんたん作成で機械に入れ終えたあと: 型式と測り方（モード）を、送ったプログラムに合わせて入れる。"""
        if not h or not h.get("steps"):
            return
        self._flow_machine_done = True
        self._flow_steps = list(h["steps"])
        notes = []
        model = h.get("model") or ""
        if not model and not self.e_model.text().strip():
            # 今までの登録（測定条件.csv・ユーザー条件）に型式が無い（種類別の登録だけ・登録なし）: 製品の型式を入れる
            # （入れないと型式が空のまま「型式を入れてください」で測れなかった。2026-12-12 通常画面の傾斜だけ）
            model = str(h.get("product_model") or "").strip()
        current = self.e_model.text().strip()
        if model and "," in current and current.split(",")[0].strip().upper() == model.upper():
            model = current                   # 「,WB」は型式の一部。古い一覧の短い名前で上書きしない（種類の選びも消えていた。2026-12-18）
        if model and model != current:
            self.e_model.setText(model)
            notes.append(f"型式を {model} にしました")
        modes = [str(st.get("mode") or "") for st in self._flow_steps]
        if any(md.startswith("傾斜") for md in modes) and any(md.startswith("回転") for md in modes):
            self.note_two_axis(h.get("model") or self.e_model.text(), ["傾斜", "回転"])
        first = self._flow_steps[0]["mode"]
        if first != self.current_mode():
            self.mode_combo.setCurrentText(first)
            notes.append(f"測り方を「{first}」にしました")
        self.on_model_entered()
        if notes:
            self.statusBar().showMessage("機械に入れたものに合わせて、" + "・".join(notes) + "（違えば直せます）", 15000)
        self._refresh_flow()

    def show_batch_dialog(self):
        """型式ごとの測定プログラムを一括作成する画面を開く。"""
        BatchProgramDialog(self, self.settings).exec()

    def show_alarm_help(self):
        """FANUCアラームの番号/メッセージから意味・対処を調べる。"""
        AlarmHelpDialog(self, self.settings).exec()

    def show_ftp_server(self):
        """このPCをFTPサーバーにして、制御装置に直接ファイルを取りに来させる。"""
        FtpServerDialog(self, self.settings).exec()

    def _focas_watch_tick(self):
        """10秒ごと。PC の LAN の口が変わったとき（LAN をつないだ等）と、30秒ごとに、機械を見る。"""
        if self._focas_watch_busy:
            return
        ips = tuple(focas_find.local_ipv4s())
        self._focas_watch_n += 1
        changed = ips != self._focas_watch_ips
        self._focas_watch_ips = ips
        if not (changed or self._focas_watch_n % 3 == 0):
            return
        settings = self.settings
        hosts = [str(settings.get("focas_host") or "")]
        try:
            hosts += focas_find.known_ips(focas_find.registry_path(settings))[:4]
        except Exception:
            pass
        port = int(settings.get("focas_port", 8193) or 8193)
        self._focas_watch_busy = True

        def work():
            try:
                found = focas_find.find_machines([h for h in hosts if h], port, timeout=0.5)
                self._focas_seen.emit(found[0] if found else "")
            except Exception:
                self._focas_seen.emit("")
            finally:
                self._focas_watch_busy = False
        threading.Thread(target=work, daemon=True).start()

    @QtCore.Slot(str)
    def _on_focas_seen(self, host):
        if host == self._focas_watch_host:
            return
        self._focas_watch_host = host
        if not host:
            self.b_machine.setVisible(False)
            return
        self.b_machine.setText(f"機械が見えます {host} ▶ つなぐ")
        self.b_machine.setVisible(True)
        self._read_machine_loop(host)
        self.statusBar().showMessage(
            f"LAN に機械が見えました（{host}）。右下のボタンで FOCAS につなげます。", 8000)

    def _read_machine_loop(self, host):
        """機械が見えたら、1815（セミ／フル）を読むだけ読む（書かない・アラームも触らない）。
        各軸の読みが全部同じときだけ「フル」「セミ」。軸で違う・読めないときは決めない（人がボタンで選ぶ）。"""
        if host == self._loop_host:
            return
        self._loop_host = host
        settings = dict(self.settings)
        number = int(settings.get("closed_loop_number", "1815") or 1815)
        bit = int(settings.get("closed_loop_bit", 1))
        full = int(settings.get("closed_loop_full", 1))
        try:
            port = int(settings.get("focas_port") or 8193)
        except (TypeError, ValueError):
            port = 8193

        def work():
            client, mode = None, ""
            try:
                client = focas_client.make_client(settings, log_path=str(app_dir() / "focas_helper.log"))
                client.call("connect", {"host": host, "port": port, "timeout": focas_client.connect_timeout(settings),
                                        "families": dict(settings.get("focas_families") or {})})
                res = client.call("param_read_many", {"items": [{"no": number, "label": f"A{i}"} for i in range(1, 5)]})
                modes = {fanuc_param.closed_loop_mode(r.get("value"), bit, full)
                         for r in (res or {}).get("items", []) if r.get("ok")}
                modes.discard("")
                mode = modes.pop() if len(modes) == 1 else ""
            except Exception:
                mode = ""
            finally:
                if client is not None:
                    try:
                        if getattr(client, "alive", True):
                            client.call("disconnect")
                    except Exception:
                        pass
                    try:
                        client.close()
                    except Exception:
                        pass
            self._loop_read.emit(mode)
        threading.Thread(target=work, daemon=True).start()

    @QtCore.Slot(str)
    def _on_loop_read(self, mode):
        self.machine_closed_loop = mode or None
        if hasattr(self, "e_model") and self.e_model.text().strip():
            self.on_model_entered()

    def show_focas(self):
        """PCから機械を直接読む（FOCAS）。つなぐ・状態・控え・自己診断。"""
        FocasDialog(self, self.settings, auto=True).exec()

    def open_settings(self):
        dlg = SettingsDialog(self, self.settings)
        dlg.setWindowTitle(
            f"設定（接続先: {PROFILE_LABELS[self.settings['active_profile']]}）"
        )
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        values = dlg.values()
        self.settings.update(values)
        # 接続設定は現在アクティブなプロファイルにも保存する
        self.settings["profiles"][self.settings["active_profile"]].update(
            {k: values[k] for k in ("port", "baudrate", "parity")}
        )
        try:
            save_settings(self.settings)
        except Exception as e:
            self.statusBar().showMessage(f"設定の保存に失敗しました: {e}")
            return
        # 条件CSVの場所が変わった可能性があるので読み直す（欠落は警告）
        self.reload_masters(warn=True)
        # テーマ・文字サイズを即時反映
        app = QtWidgets.QApplication.instance()
        apply_font(app, self.settings.get("ui_font_pt"))
        apply_theme(app, self.settings.get("ui_theme"))
        self.apply_ui_fonts()
        self.refresh_results()  # バックラッシ表示切替などを即反映
        if not self.dev.dummy:
            self.dev.close()
            self.dev = ND287Device(
                self.settings["port"], self.settings["baudrate"], self.settings["parity"]
            )
            self.connect_device()

    # ----- 取込 -----

    def parse_temp(self):
        """測定温度欄の値[°C]。未入力・不正なら None"""
        try:
            return float(self.e_temp.text().strip())
        except ValueError:
            return None

    def missing_required_fields(self):
        """取込開始に必要な未入力項目のリスト"""
        missing = []
        if not self.e_model.text().strip():
            missing.append("型式")
        if not self.e_machine.text().strip():
            missing.append("機番")
        if not self.e_operator.text().strip():
            missing.append("名前")
        if self.parse_temp() is None:
            missing.append("測定温度")
        return missing

    def _apply_iso_defaults(self):
        """ISO 230-2 モードに入ったとき、規格推奨のサイクルを既定値として入れる。

        JIS B 6190-2：各方向5回接近、360°軸で 0/90/180/270°を含む8点以上。
        既定 8点・5回・0〜315°（等間隔8点＝0/45/…/315、擬似ランダムオフセット併用）。
        ロード時は setCurrentText の直後に meta 値で上書きされるので影響しない。
        """
        self.e_blocks.setValue(8)
        self.e_repeats.setValue(5)
        self.e_rstart.setValue(0.0)
        self.e_rend.setValue(315.0)

    def repeat_blocks(self):
        """現在の設定での再現ブロック角度リスト。

        再現開始・再現終了・ブロック数で「両端を含む等間隔」を作る。
        例: 開始0・終了270・4箇所 → 0,90,180,270

        ISO 230-2 モードでオフセットが有効なときは、JIS推奨に沿って内側の目標を
        擬似ランダムにずらす（analysis 等の既存モードには影響しない）。
        """
        base = tilt_blocks(self.e_rstart.value(), self.e_rend.value(),
                           self.e_blocks.value())
        if self.is_iso() and self.c_iso_offset.isChecked():
            return iso230.recommended_targets(
                base, self.e_rstart.value(), self.e_rend.value())
        return base

    def _populate_order_list(self, order=None):
        """測定順リストを（順番の系列キー列で）作り直す。順に無い系列は末尾・未チェック。"""
        order = [k for k in (order or SERIES_KEYS) if k in SERIES_KEYS]
        rest = [k for k in SERIES_KEYS if k not in order]
        self.order_list.clear()
        for key in order + rest:
            it = QtWidgets.QListWidgetItem(SERIES_LABELS[key])
            it.setData(QtCore.Qt.UserRole, key)
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(QtCore.Qt.Checked if key in order else QtCore.Qt.Unchecked)
            self.order_list.addItem(it)
        self._fit_order_list()

    def _fit_order_list(self):
        """測定順リストを「4行が必ず全部見える」大きさに確定させる。

        行の高さ・文字幅は実フォントから測る（フォント設定を変えても切れない）。
        余白を多めに取り、スクロールバーは出さない（全行が常に見える）。
        """
        lst = getattr(self, "order_list", None)
        if lst is None or lst.count() == 0:
            return
        fm = lst.fontMetrics()
        rows = [lst.sizeHintForRow(i) for i in range(lst.count())]
        row_h = max(max(rows), fm.height() + 6, 16)
        frame = 2 * lst.frameWidth()
        lst.setFixedHeight(row_h * lst.count() + frame + 6)
        text_w = max(fm.horizontalAdvance(SERIES_LABELS[k]) for k in SERIES_KEYS)
        lst.setFixedWidth(text_w + 52 + frame)   # チェックボックス＋余白ぶん

    def _move_order(self, delta):
        row = self.order_list.currentRow()
        if row < 0:
            return
        new = row + delta
        if not (0 <= new < self.order_list.count()):
            return
        self.order_list.insertItem(new, self.order_list.takeItem(row))
        self.order_list.setCurrentRow(new)

    def current_measure_order(self):
        """画面の測定順のうちチェックされた系列キー列（分割系）。空なら既定順。"""
        order = []
        for i in range(self.order_list.count()):
            it = self.order_list.item(i)
            if it.checkState() == QtCore.Qt.Checked:
                order.append(it.data(QtCore.Qt.UserRole))
        return order or list(SERIES_KEYS)

    def _tilt_range_edited(self, _value=None):
        """傾斜の開始・終了を人が画面で変えた（フォーカスがある欄の変化だけ。表や読み込みからの変化は数えない）。"""
        if self.e_wstart.hasFocus() or self.e_wend.hasFocus():
            self._tilt_range_ok = True

    def tilt_range_unconfirmed(self):
        """傾斜の分割を測るのに、測る範囲がまだ決まっていない（仮の数字のまま）か。"""
        return self.is_tilt() and not self.is_repeat() and not self._tilt_range_ok

    def _confirm_tilt_range(self):
        """傾斜の範囲が決まっていないとき、仮の数字で測るかを人に聞く。いいえが初めの選択。"""
        if not self.tilt_range_unconfirmed():
            return True
        model = self.e_model.text().strip() or "（型式なし）"
        ans = QtWidgets.QMessageBox.question(
            self, "傾斜の範囲",
            f"型式 {model} の傾斜の測る範囲が、測定条件の表に登録されていません。\n"
            f"画面の {self.e_wstart.value():g}° 〜 {self.e_wend.value():g}° は、仮に入っている数字です。\n\n"
            "測る範囲は製品の使い方（客先の仕様）で決まり、機械のパラメータの範囲と同じとは限りません。\n"
            "この範囲で測りますか？（違うときは［いいえ］を押して、画面の「開始角度」「終了角度」を入れ直してください。"
            "はじめてモードでは、測り方を決める頁の「どこから」「どこまで」で入れます）",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No)
        if ans != QtWidgets.QMessageBox.Yes:
            return False
        self._tilt_range_ok = True
        return True

    def build_division_sequence(self):
        wheel_start = self.e_wstart.value() if self.is_tilt() else 0.0
        wheel_end = self.e_wend.value() if self.is_tilt() else 360.0
        # 測定順は画面の並び（測る/測らない含む）に従う。初期値はマスタから入れている。
        return IndexingSequence(
            self.e_wheel.value(),
            self.e_worm.value(),
            self.e_range.value(),
            self.e_start.value(),
            wheel_start,
            wheel_end,
            order=self.current_measure_order(),
        )

    def build_sequence(self):
        if self.is_repeat():
            return RepeatabilitySequence(self.repeat_blocks(), self.e_repeats.value())
        if self.is_combined():
            # 分割→再現（再現はCW/CCW1サイクルずつ交互＝FANUC合体プログラムと同順）
            division = self.build_division_sequence()
            repeat = RepeatabilitySequence(self.repeat_blocks(), self.e_repeats.value(),
                                           interleave=True)
            return CombinedSequence(division, repeat)
        return self.build_division_sequence()

    def start(self):
        self._after_save = None                  # 前の測定の「保存しました」の知らせは片づける
        self._start_refused = ""                          # 始めなかった理由（はじめてモードが、理由と次の手を出す）
        missing = self.missing_required_fields()
        if missing:
            self._start_refused = "入れていない欄があります: " + "、".join(missing)
            QtWidgets.QMessageBox.warning(
                self,
                "取込開始",
                "次の項目を入力してから取込を開始してください:\n  " + "、".join(missing),
            )
            return
        if self.is_tilt() and self.e_wend.value() <= self.e_wstart.value():
            self._start_refused = (f"傾斜の終了角度（{self.e_wend.value():g}°）が開始角度（{self.e_wstart.value():g}°）より大きくありません。"
                                   "主画面の開始・終了角度を直してから、もう一度やり直してください")
            QtWidgets.QMessageBox.warning(
                self, "取込開始", "終了角度は開始角度より大きくしてください"
            )
            return
        if not self._confirm_tilt_range():
            self._start_refused = "傾斜の測る範囲の確認で［いいえ］を押しました。主画面の開始・終了角度を直してから、もう一度やり直してください"
            return
        if not self._axis_gate_ok():                      # 2軸テーブル: 測らない軸が有効のままなら始めない
            self._start_refused = "測らない方の軸が有効のままか、機械から読めませんでした。操作盤で測らない軸を取り外してから、もう一度やり直してください"
            self.statusBar().showMessage("取込を始めませんでした（測らない軸を取り外してから、もう一度押してください）")
            return
        self._data_kind = None                  # これから測るデータは、いま選んでいる種類
        self.seq = self.build_sequence()
        if self.is_repeat():
            self.rep_points = self.seq.points
            self.rep_data = self.seq.data
        elif self.is_combined():
            self.data = self.seq.data
            self.rep_points = self.seq.rep_points
            self.rep_data = self.seq.rep_data
        else:
            self.data = self.seq.data
        self.dev.flush_input()  # 取込開始前に届いていた古いデータは捨てる
        self._flow_saved = False
        self.rebuild_curves()
        self.table_series.clearSpans()
        self.table_series.setRowCount(0)
        self.table_series2.clearSpans()
        self.table_series2.setRowCount(0)
        self.table_misc.setRowCount(0)
        self._shrink_result_tables()
        self.applied_blcorr = 0.0
        self.applied_blcorr_field = 0.0
        self.e_blcorr.setValue(0.0)
        self.b_corr.setEnabled(False)
        self.b_take.setEnabled(True)
        self.b_cancel.setEnabled(True)
        self.b_undo.setEnabled(False)
        self.b_save.setEnabled(False)
        self.b_print.setEnabled(False)
        self.update_counts()
        self.show_guide()
        self.update_web_snapshot(with_png=True)

    def show_guide(self):
        text = self.seq.guide_text()
        if text is not None:
            self.guide.setText(text)

    def update_counts(self):
        """系列ごとの「現在のデータ数/必要数」を表示する（例 ホイール CW 5/37）"""
        if self.seq is not None:
            parts = [f"{label} {cur}/{req}" for label, cur, req in self.seq.counts()]
        elif self.view_kind == "indexing" and self.data:
            parts = [
                f"{SERIES_LABELS[key]} {len(t)}/{len(t)}"
                for key, (t, _) in self.data.items()
                if t
            ]
        elif self.view_kind == "repeat" and self.rep_data:
            totals = {"cw": 0, "ccw": 0}
            for (dirn, _), vals in self.rep_data.items():
                totals[dirn] += len(vals)
            parts = [f"CW {totals['cw']}/{totals['cw']}", f"CCW {totals['ccw']}/{totals['ccw']}"]
        else:
            self.counts.setText("")
            self._sync_start_button()
            return
        try:
            if self.is_tilt():                       # 傾斜の分割は、行の名前も「傾斜」にそろえる（測る前の「測る中身」と同じ。ウォームはそのまま）
                parts = [x.replace("ホイール", "傾斜") for x in parts]
        except Exception:
            pass
        self.counts.setText("データ数:  " + "　".join(parts))
        self._sync_start_button()

    def poll_serial(self):
        """ND287側から送信された値を受け取り、順番どおりに箱へ入れる"""
        if self._connecting:
            return
        if self.seq is None or self.seq.done():
            # 取込中でなくても受信値はモニタ表示する（記録はしない）。
            # 配線確認: ND287のPRINTキーを押してここに値が出れば受信経路はOK
            try:
                angles = self.dev.poll_received()
            except Exception:
                return
            if angles:
                self.live.setText(f"受信しました（取込中ではないので記録しません）: {deg_to_dms(angles[-1])}")
            return
        try:
            angles = self.dev.poll_received()
        except Exception as e:
            # 取込中の受信エラーは見えるようにする（USB抜け・ポート消失など）
            self.statusBar().showMessage(f"受信エラー: {e} → ケーブルとポートを確認して、再接続してください")
            return
        for angle in angles:
            if self.seq.done():
                break
            self.accept_point(angle)

    def take_manual(self):
        """PC側からCTRL Bで現在値を要求して1点取り込む"""
        if self._connecting:
            self.statusBar().showMessage("接続処理中です。少し待ってください")
            return
        cur = self.seq.current() if self.seq else None
        if cur is None:
            return
        _, target, direction = cur
        self.dev.prepare_point(target, direction)
        try:
            angle = self.dev.read_angle()
        except Exception as e:
            self.statusBar().showMessage(f"読取エラー: {e}")
            return
        if angle is None:
            self.statusBar().showMessage("受信した内容を読み取れません（本体の出力設定を確認してください）")
            return
        self.accept_point(angle)

    def accept_point(self, angle):
        self.live.setText(f"受信: {deg_to_dms(angle)}")
        self.seq.record(angle)
        self.b_undo.setEnabled(True)
        self.update_counts()
        self.redraw()
        if self.seq.done():
            self.guide.setText("測定が完了しました。セーブで保存してください。")
            self.finish()
            self._sync_start_button()   # 測り終わったら「中止」から「取込開始」に戻す
            self._flow_measured = True
            self._flow_saved = False
            self.update_web_snapshot(with_png=True)
            self.notify_measurement_done()
            self.auto_after_complete()
        else:
            self.render_live_series()   # 測り終わった系列だけ即結果表示
            self.show_guide()
            self.update_web_snapshot(with_png=(self.seq.idx % 5 == 0))

    def undo(self):
        if self.seq and self.seq.undo():
            for t in (self.table_series, self.table_series2, self.table_misc):
                t.clearSpans()
                t.setRowCount(0)
            self._shrink_result_tables()
            self.b_save.setEnabled(False)
            self.b_print.setEnabled(False)
            self.b_corr.setEnabled(False)
            self.b_take.setEnabled(True)
            self.b_undo.setEnabled(self.seq.idx > 0)
            self.update_counts()
            self.redraw()
            self.show_guide()

    def apply_correction(self):
        """バックラッシ手動補正を確定し、結果と合否判定を再計算する。

        補正欄の意味はモードで異なる（旧アプリ準拠）:
          回転 … 入力＝0°位置の実測バックラッシ量。0°位置がその値になるよう全体をシフト
                 （シフト量 = 入力 − 現在の0°位置バックラッシ）。0入力＝補正なし。
          傾斜 … 入力＝減らす量。全体をその分だけ下げる（シフト量 = −入力）。
        いずれも CCW を上下に平行移動するのと同じで、確定後は applied_blcorr に
        「実シフト量」を入れて以降の計算（summarize・総合BL・保存）で共通に足す。
        """
        field = self.e_blcorr.value()
        self.applied_blcorr_field = field                      # 未適用判定は入力欄値で
        if not field:
            self.applied_blcorr = 0.0
        elif self.is_tilt():
            self.applied_blcorr = -field                       # 傾斜: 入れた分だけ減らす
        else:
            b0 = composite_backlash_at_zero(self.data)         # 回転: 0°位置を実測値へ
            self.applied_blcorr = field - b0 if b0 is not None else field
        self.finish()
        if field:
            mode = "傾斜（減算）" if self.is_tilt() else "回転（0°位置を実測値に）"
            self.statusBar().showMessage(
                f"バックラッシ補正 {mode}: 入力{field:+.2f}\" → "
                f"シフト{self.applied_blcorr:+.2f}\" を適用しました"
            )
        else:
            self.statusBar().showMessage("バックラッシ補正を解除しました（補正0）")

    # ----- 表示 -----

    def set_corrected(self, corrected):
        """補正前(生)／補正後(傾き補正)の表示を切り替えて、グラフと精度表を更新する。ピッチエラー補正(P補正)ではない。"""
        self.show_corrected = bool(corrected)
        self.b_before.setChecked(not self.show_corrected)
        self.b_after.setChecked(self.show_corrected)
        if self.view_kind in ("indexing", "combined") and self.has_view_data():
            self.redraw()
            self.finish_indexing()

    def display_series_devs(self):
        """現在の表示モードでの {系列: (指令角度list, 偏差list)}。

        補正後 = 「傾きを直す」＋「ゼロに戻す」（CWの0°を0に・ウォームCCWの0°をホイールCCWにそろえる）。補正前は生の偏差。
        傾きを直すのは、回転(セミクロ)は4系列、傾斜(セミクロ)はウォームだけ（ホイールは直さない。12/5の決まり）、
        クローズ（フルクロ）は直さない。ゼロに戻すのはクローズも行う（見やすいため。2026-12-14 利用者）。
        ※ピッチエラー補正(P補正)はここには入れない（明示操作のときだけ）。
        """
        devs = {}
        data = self.data or {}                 # 測定前(None)に呼ばれても落ちない
        closed = self.is_closed_measure()
        tilt = bool(self.is_tilt())
        for key in SERIES_KEYS:
            targets, measured = data.get(key, ([], []))
            if not targets:
                continue
            dev = list(deviation_sec(targets, measured))
            if self.show_corrected and not closed and not (tilt and key.startswith("wheel")):
                dev = self._detrend(dev)               # 傾きを直す
            devs[key] = (list(targets), dev)
        if self.show_corrected:
            devs = zero_to_cw0(devs)                   # ゼロに戻す（旧アプリの「原点」）
        return devs

    @staticmethod
    def _detrend(dev):
        """始点と終点の偏差を一致させる（始終点を結ぶ直線＝傾き成分を除く）。"""
        n = len(dev)
        if n < 2:
            return list(dev)
        d = np.asarray(dev, dtype=float)
        return list(d - (d[-1] - d[0]) * np.arange(n) / (n - 1))

    def redraw(self):
        self._redraw_main()
        for name in ("_zoom_dlg", "_detail_dlg"):          # 開いている拡大・詳細表示も読みのたびに描き直す
            dlg = getattr(self, name, None)
            if dlg is not None and dlg.isVisible():
                try:
                    dlg.refresh()
                except Exception:
                    pass

    def _redraw_main(self):
        if self.view_kind == "repeat":
            xs = {"cw": [], "ccw": []}
            ys = {"cw": [], "ccw": []}
            for (dirn, i), vals in (self.rep_data or {}).items():
                angle = self.rep_points[i]
                for v in vals:
                    xs[dirn].append(angle)
                    ys[dirn].append((rep_unwrap(angle, v) - angle) * 3600.0)
            self.curves["rep_cw"].setData(xs["cw"], ys["cw"])
            self.curves["rep_ccw"].setData(xs["ccw"], ys["ccw"])
            return
        devs = self.display_series_devs()
        for key, curve in self.curves.items():
            if key in devs:
                t, d = devs[key]
                curve.setData(np.asarray(t, dtype=float), np.asarray(d, dtype=float))
            else:
                curve.setData([], [])
        self._update_main_markers(devs)
        self._update_adjacent_markers(devs)
        if self.rep_curves:
            pts = rep_scatter_xy(self.rep_points, self.rep_data)
            for k, c in self.rep_curves.items():
                c.setData(*pts[k])
            # 横の目盛りは再現の位置（0・90・180・270° など）だけにし、両端の点が枠にかからないよう少し空ける
            xs = sorted({float(x) for k in pts for x in pts[k][0]})
            if xs:
                pad = max(10.0, (xs[-1] - xs[0]) * 0.08)
                self.plot_rep.getAxis("bottom").setTicks([[(x, f"{x:g}") for x in xs], []])
                self.plot_rep.setXRange(xs[0] - pad, xs[-1] + pad, padding=0)

    def _update_adjacent_markers(self, devs):
        """各系列の隣接誤差が最大の点を◆でマーク（トグルON時）。本画面は値ラベル無し。"""
        for plot, it in getattr(self, "_adj_items", []):
            try:
                plot.removeItem(it)
            except Exception:
                pass
        self._adj_items = []
        if not self.b_adjmark.isChecked():
            return
        for key, ser in (devs or {}).items():
            if not ser or len(ser[0]) < 3:
                continue
            plot = self.plot_wheel if key.startswith("wheel") else self.plot_worm
            for it in mark_adjacent_peak(plot, ser[0], ser[1], with_label=False):
                self._adj_items.append((plot, it))

    def _update_main_markers(self, devs):
        """主点（1/N）の点だけを大きいマーカーで重ねる。主点評価Nに追従。"""
        n = self.e_evald.value()
        for key, marker in getattr(self, "main_markers", {}).items():
            ser = devs.get(key)
            if not ser or not ser[0] or n <= 0:
                marker.setData([], [])
                continue
            t = np.asarray(ser[0], dtype=float)
            d = np.asarray(ser[1], dtype=float)
            intervals = len(t) - 1
            if intervals <= 0 or n > intervals or intervals % n != 0:
                marker.setData([], [])
                continue
            step = intervals // n
            marker.setData(t[::step], d[::step])

    def refresh_results(self):
        """評価範囲・主点評価の変更で結果表とグラフを再計算する（測定完了後のみ）"""
        if (self.view_kind in ("indexing", "combined") and self.data
                and not self.b_take.isEnabled()):
            if any(t for t, _ in self.data.values()):
                self.finish_indexing()
                self.redraw()  # 主点マーカーなどグラフも追従

    def current_judgements(self, summary):
        """温度別合否判定文。型式マスタの温度式を優先し、無ければ規格帯設定を使う

        傾斜分割はバックラッシの合否判定をしない（旧アプリと同じ）。
        """
        if self.is_tilt():
            return {}
        temp = self.parse_temp()
        mm = formula_minmax(self.master_judge, temp)
        if mm is None:
            return judgement_texts(summary, temp, self.settings.get("judgement_spec"))
        spec_min, spec_max = mm
        texts = {}
        for key in ("wheel_backlash", "worm_backlash"):
            if key in summary:
                ok = spec_min <= summary[key]["min"] and summary[key]["max"] <= spec_max
                texts[key] = (
                    f'{"OK" if ok else "NG"}'
                    f'（規格 {spec_min:.1f}〜{spec_max:.1f}" @ {temp:g}°C）'
                )
        return texts

    def slope_judgement_rows(self, summary, digits=None):
        """型式マスタの傾きH/W規格との突き合わせ（|傾き| ≦ 規格）"""
        rows = []
        if not self.master_judge:
            return rows
        for key, label, limit in (
            ("wheel_cw", "ホイールCW", self.master_judge.get("slope_h")),
            ("wheel_ccw", "ホイールCCW", self.master_judge.get("slope_h")),
            ("worm_cw", "ウォームCW", self.master_judge.get("slope_w")),
            ("worm_ccw", "ウォームCCW", self.master_judge.get("slope_w")),
        ):
            if limit and key in summary:
                slope_val = summary[key]["slope"]  # 関数 slope() を隠さないよう別名
                ok = abs(slope_val) <= limit
                rows.append(
                    (f"{label} 傾き 判定",
                     f'{"OK" if ok else "NG"}（|{slope_val:+.{self.sec_digits() if digits is None else digits}f}"| ≦ {limit:g}"）')
                )
        return rows

    def finish(self):
        self._flow_measured = False     # 測り終えたときだけ、呼んだ側（accept_point）が True にする
        self.b_take.setEnabled(False)
        self.b_cancel.setEnabled(False)
        self.b_save.setEnabled(True)
        self.b_print.setEnabled(True)
        if self.view_kind == "repeat":
            self.finish_repeat()
        else:
            self.finish_indexing()
        self._frame_plots()   # ロード/測定完了時に表示範囲をきれいに合わせ直す

    def _spec_limit(self, grp, kind):
        """規格の上限[秒]。単一/隣接は統一規格、傾きは合否判定.csv。無ければ None。

        精度PPの規格は型式.csv（規格値）を取り込んだら入れる（今は未設定）。
        """
        if kind == "single":
            return SINGLE_SPEC
        if kind == "adjacent":
            return ADJACENT_SPEC
        if kind == "slope":
            return (self.master_judge or {}).get(
                "slope_h" if grp == "wheel" else "slope_w")
        return None

    def _spec_text(self, grp, kind):
        limit = self._spec_limit(grp, kind)
        if limit and kind == "single":
            return f'≦{limit:g}"（参考）'      # 単一誤差は NG にしない（合否は隣接誤差で見る）
        return f'≦{limit:g}"' if limit else "—"

    def _render_metric_table(self, table, headers, rows):
        """精度の表を描く共通処理。rows = (cells, is_spec, span, col_limits) の並び。

        span=None  …通常行（全列に値）。col_limits[j] を超える値は赤字。
        span="head"…見出し行（ラベルを全列に結合。空セルの枠を出さない）。
        span="one" …単一値の行（系列名＋値。値を右端まで結合して空セルを出さない）。
        """
        ncol = len(headers)
        table.clearSpans()
        table.setColumnCount(ncol)
        table.setHorizontalHeaderLabels(headers)
        table.setRowCount(len(rows))
        for i, (cells, is_spec, span, limits) in enumerate(rows):
            if span == "head":
                item = QtWidgets.QTableWidgetItem(cells[0])
                item.setTextAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
                font = item.font(); font.setBold(True); item.setFont(font)
                item.setBackground(QtGui.QColor("#eaeef5"))
                table.setItem(i, 0, item)
                table.setSpan(i, 0, 1, ncol)
                continue
            if span == "one":
                # 単一値の行（主点精度・任意誤差）: 系列名＝0列、値＝精度PP列。
                # 値は傾き列まで結合して空セルの枠を出さない（数値列は広げない）。
                lab = QtWidgets.QTableWidgetItem(cells[0])
                lab.setTextAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
                lab.setToolTip(cells[0])
                table.setItem(i, 0, lab)
                val = QtWidgets.QTableWidgetItem(cells[1])
                val.setTextAlignment(QtCore.Qt.AlignHCenter | QtCore.Qt.AlignVCenter)
                table.setItem(i, 1, val)
                table.setSpan(i, 1, 1, ncol - 1)
                continue
            for j, text in enumerate(cells):
                item = QtWidgets.QTableWidgetItem(text)
                item.setTextAlignment(
                    (QtCore.Qt.AlignLeft if j == 0 else QtCore.Qt.AlignHCenter)
                    | QtCore.Qt.AlignVCenter)
                if is_spec:
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                    item.setBackground(QtGui.QColor("#eaeef5"))
                elif limits[j] is not None:
                    lim = limits[j]
                    ref = isinstance(lim, tuple)          # ("ref", 値): 参考の規格。超えても NG（赤）にしない
                    try:
                        if abs(float(text.replace('"', ''))) > (lim[1] if ref else lim):
                            if ref:
                                # 単一誤差は参考（2026-12-05 利用者: 傾斜は偏荷重で波形が乱れる。回転も単一外れで出すことが多い。
                                # NG にするのは隣接誤差）。赤（#dc2626）にしないので、外れた所の数・NG の一覧にも入らない
                                item.setForeground(QtGui.QBrush(QtGui.QColor("#b45309")))
                                item.setToolTip("単一誤差は参考です（NG にはしません）。合否は隣接誤差で見ます。")
                            else:
                                item.setForeground(QtGui.QBrush(QtGui.QColor("#dc2626")))
                    except ValueError:
                        pass
                table.setItem(i, j, item)
        self._fit_table_height(table)

    def _render_accuracy_tables(self, devs, allowed=None, extra=None):
        """精度PP＋傾き表・単一＋隣接表を描く共通処理。

        allowed を渡すとその系列キーだけを描く（測定中の逐次表示用）。extra は上の表の
        末尾に足す (見出し, [(項目,値)]) の並び（主点精度・任意誤差など）。
        """
        judge = self.master_judge or {}
        groups = []  # (glabel, slope_limit, specs[4], series[(label,pp,single,adj,slope)])
        _t = bool(self.is_tilt())          # 傾斜の結果は、進みの行・凡例と同じ「傾斜」の名前で出す（ホイールのままだと回転の用語に見えた）
        _tn = (lambda t: t.replace("ホイール", "傾斜")) if _t else (lambda t: t)
        for grp, glabel in (("wheel", _tn("ホイール")), ("worm", "ウォーム")):
            keys = [k for k in (f"{grp}_cw", f"{grp}_ccw")
                    if k in devs and (allowed is None or k in allowed)]
            if not keys:
                continue
            slope_limit = judge.get(f"slope_{'h' if grp == 'wheel' else 'w'}")
            specs = (self._spec_text(grp, "pp"), self._spec_text(grp, "single"),
                     self._spec_text(grp, "adjacent"), self._spec_text(grp, "slope"))
            series = []
            for key in keys:
                d = np.asarray(devs[key][1], dtype=float)
                series.append((_tn(SERIES_LABELS[key]), f'{pp(d):.1f}"', f'{single(d):.1f}"',
                               f'{adjacent(d):.1f}"', f'{slope(d):+.1f}"'))
            groups.append((glabel, slope_limit, specs, series))

        # 指標の並び: 0=精度PP, 1=単一, 2=隣接, 3=傾き。規格の上限（傾きはグループ毎）
        fixed_limit = {0: None, 1: ("ref", SINGLE_SPEC), 2: ADJACENT_SPEC, 3: None}   # 単一は参考（NG にしない）

        def build(idx_a, idx_b, extra=None):
            rows = []
            for glabel, slope_limit, specs, series in groups:
                rows.append(([f"規格（{glabel}）", specs[idx_a], specs[idx_b]],
                             True, None, [None, None, None]))
                lim_a = slope_limit if idx_a == 3 else fixed_limit[idx_a]
                lim_b = slope_limit if idx_b == 3 else fixed_limit[idx_b]
                for s in series:
                    rows.append(([s[0], s[1 + idx_a], s[1 + idx_b]],
                                 False, None, [None, lim_a, lim_b]))
            for head, items in (extra or []):
                if not items:
                    continue
                rows.append(([head, "", ""], True, "head", [None, None, None]))
                for label, value in items:
                    rows.append(([label, value, ""], False, "one", [None, None, None]))
            return rows

        self._render_metric_table(self.table_series, PP_SLOPE_HEADERS, build(0, 3, extra))
        self._render_metric_table(self.table_series2, SINGLE_ADJ_HEADERS, build(1, 2))

    def render_live_series(self):
        """測定中、測り終わった系列だけ精度PP/単一/隣接/傾きを即表示する（分割系）。

        全系列そろう前に「ホイールCWの結果」などをその場で出す。完了系列が変わった
        ときだけ描き直す（毎点は描かない）。最後の1系列は finish 側で全体表として出る。
        """
        if self.view_kind != "indexing" or self.seq is None:
            return
        required = {}
        for step in getattr(self.seq, "steps", []):
            required[step[0]] = required.get(step[0], 0) + 1
        completed = tuple(
            k for k in SERIES_KEYS
            if required.get(k) and len(self.data.get(k, ([], []))[0]) >= required[k])
        if completed == getattr(self, "_live_shown", ()):
            return
        self._live_shown = completed
        if not completed:
            return
        devs = {k: (list(self.data[k][0]), list(deviation_sec(*self.data[k])))
                for k in completed}
        self._render_accuracy_tables(devs, allowed=set(completed))

    def finish_indexing(self):
        self.b_corr.setEnabled(True)
        summary, _ = summarize(self.data, self.applied_blcorr)
        devs = self.display_series_devs()
        # 上の表＝精度PP＋傾き。単一値の主点精度・任意誤差もこちら（精度なので）
        extra = [("― 主点精度（1/N）―", self.main_grid_rows())]
        if self.is_tilt():
            # 画面の任意誤差は、保存（.KS）・印刷と同じ決まり（ホイール=補正なし、ウォーム=傾き補正）で出す。
            # 補正前/後のボタンでは変えない（2026-12-05 利用者: 画面と保存の数字がずれていた。
            # 決まりは 2026-06-11 に 261166ITY の旧アプリの画面の数字 12 個と合わせたもの）
            extra.append(("― 任意誤差（精度=H+W・保存と同じ）―", self.tilt_accuracy_rows()))
            # センタハイト（テコ式）用: 0°をCWで寄せた所からの、±90°の量（CWの行だけ）
            extra.append(("― センタハイト用 ±90° ―", tilt_center.result_rows(self.data)))
        self._render_accuracy_tables(devs, extra=extra)

        # バックラッシ表（主点精度・任意誤差は上の精度表へ）
        rows = self.compact_misc_rows(summary)
        if self.is_combined() and self.rep_data:
            rows.append(("― 再現性 ―", ""))
            rows.extend(repeat_result_rows(
                repeatability_summary(self.rep_points, self.rep_data), self.sec_digits()))
        self.fill_misc_table(rows)

    def compact_misc_rows(self, summary, digits=None):
        """総合バックラッシ（MIN/MAX/平均/差）だけを出す。

        真の最大最小・総合判定は出さない（不要）。ホイール／ウォーム単品は
        設定 show_component_backlash が True のときだけ追加で出す。
        """
        rows = []
        if "backlash_correction" in summary:
            rows.append(("バックラッシ手動補正",
                         f'{summary["backlash_correction"]:+.{self.sec_digits() if digits is None else digits}f}"'))
        temp = self.parse_temp()
        mm = None if self.is_tilt() else formula_minmax(self.master_judge, temp)
        comp = composite_backlash_minmax(self.data)
        if comp is not None:
            cmin = comp[0] + self.applied_blcorr
            cmax = comp[1] + self.applied_blcorr
            cavg = (cmin + cmax) / 2.0
            cdiff = cmax - cmin
            if mm:
                smin, smax = mm
                savg = (smin + smax) / 2.0
                rows.append(("総合バックラッシ MIN",
                             f'{cmin:.1f}"　規格 ≧{smin:.1f}"'
                             f'　{"OK" if cmin >= smin else "NG"}'))
                rows.append(("総合バックラッシ MAX",
                             f'{cmax:.1f}"　規格 ≦{smax:.1f}"'
                             f'　{"OK" if cmax <= smax else "NG"}'))
                rows.append(("総合バックラッシ 平均",
                             f'{cavg:.1f}"　規格 ≦{savg:.1f}"'
                             f'　{"OK" if cavg <= savg else "NG"}'))
            else:
                rows.append(("総合バックラッシ MIN", f'{cmin:.1f}"'))
                rows.append(("総合バックラッシ MAX", f'{cmax:.1f}"'))
                rows.append(("総合バックラッシ 平均", f'{cavg:.1f}"'))
            rows.append(("総合バックラッシ 差", f'{cdiff:.1f}"'))
        # 任意: ホイール/ウォーム単品バックラッシ（設定で表示ONのときだけ）
        if self.settings.get("show_component_backlash"):
            for grp, label in (("wheel", "ホイール"), ("worm", "ウォーム")):
                key = f"{grp}_backlash"
                if key in summary:
                    rows.append((f"（参考）{label} バックラッシ",
                                 f'{summary[key]["min"]:.1f}〜{summary[key]["max"]:.1f}"'))
        return rows

    def main_grid_rows(self):
        """主点評価（1/N）: いま選んでいる等分（主点評価欄＝マスタ1/Nから自動）で
        主点精度を出す。等分を変えれば都度この値が変わる。
        """
        divisions = self.e_evald.value()
        if divisions <= 0:
            return []
        targets = sorted(self.data.get("wheel_cw", ([], []))[0])
        intervals = len(targets) - 1
        if intervals <= 0:
            return []
        if intervals % divisions != 0 or divisions > intervals:
            return [(f"主点評価（{divisions}等分）",
                     f"測定{intervals}等分と割り切れません")]
        step = intervals // divisions
        rows = []
        for key, label in (("wheel_cw", "ホイールCW"), ("wheel_ccw", "ホイールCCW")):
            t, m = self.data.get(key, ([], []))
            pairs = sorted(zip(t, m))
            devs = deviation_sec([p[0] for p in pairs], [p[1] for p in pairs])
            rows.append((f"主点精度 {label}",
                         f'{pp(devs[::step]):.1f}"'))
        return rows

    def tilt_accuracy_entries(self, corrected=None):
        """任意誤差の中身 [(範囲名, "正"/"逆", {"h","w","total"})]。合計が出る向きだけ。決まりは tilt_accuracy_rows と同じ。"""
        if corrected is None:
            dh, dw = False, not self.is_closed_measure()       # 旧アプリ・.KS 互換（固定）。クローズ（フルクロ）は補正しない
        else:
            dh = dw = bool(corrected)  # 画面の補正前/後トグルに連動
        specs = [("全範囲", None)]
        if self.c_r1.isChecked():
            specs.append(("範囲1", (self.e_r1s.value(), self.e_r1e.value())))
        if self.c_r2.isChecked():
            specs.append(("範囲2", (self.e_r2s.value(), self.e_r2e.value())))
        out = []
        for label, range_ in specs:
            acc = tilt_accuracy(self.data, range_=range_, detrend_h=dh, detrend_w=dw)
            for dirn, jp in (("cw", "正"), ("ccw", "逆")):
                entry = acc.get(dirn, {})
                if "total" in entry:
                    out.append((label, jp, entry))
        return out

    def tilt_accuracy_html(self):
        """成績表の「任意誤差（ホイール＋ウォーム）」の表。合計が出ないとき（ウォーム無し等）は ""。
        2026-12-18 利用者「ホイールとウォームを足した感じの結果の方が見やすい」。値は .KS と同じ決まりのまま。"""
        entries = self.tilt_accuracy_entries()
        if not entries:
            return ""
        td = "style='border:1px solid #999; padding:1px 5px;'"
        worm = "ウォーム" if self.is_closed_measure() else "ウォーム（傾き補正後）"
        head = "".join(f"<th {td}>{h}</th>" for h in ("任意誤差", "ホイール", f"＋ {worm}", "＝ 合計"))
        body = "".join(
            f"<tr><td {td}>{jp}（{label}）</td><td {td}>{e['h']:.1f}\"</td><td {td}>{e['w']:.1f}\"</td>"
            f"<td {td}><b>{e['total']:.1f}\"</b></td></tr>"
            for label, jp, e in entries)
        return f"<table style='font-size:7pt;' cellspacing='0'><tr>{head}</tr>{body}</table>"

    def tilt_accuracy_rows(self, corrected=None):
        """傾斜分割の任意誤差評価（精度 = ホイール精度 + ウォーム精度）。

        corrected=None: 旧アプリ・.KS と同じ固定式（素H＋傾き補正W）。印刷・保存・記録用。
        corrected=False: 画面の補正前（素H＋素W）。
        corrected=True : 画面の補正後（傾き補正H＋傾き補正W）。
        画面の補正前/後トグルに合わせると、ホイール/ウォームPPと同じ基準になる。
        """
        return [(f"任意誤差 {jp}（{label}）", f'{e["total"]:.1f}"')
                for label, jp, e in self.tilt_accuracy_entries(corrected)]

    def finish_repeat(self):
        rsum = repeatability_summary(self.rep_points, self.rep_data)
        self.table_series.clearSpans()  # 分割表示の結合が残らないように
        self.table_series.setColumnCount(len(REPEAT_HEADERS))
        self.table_series.setHorizontalHeaderLabels(REPEAT_HEADERS)
        # 全列を中身ぶんの幅に（分割→再現で列数が変わるので毎回設定）。右カラム幅は
        # _fit_right_col_width が中身合計に合わせる
        _hh = self.table_series.horizontalHeader()
        for _c in range(len(REPEAT_HEADERS)):
            _hh.setSectionResizeMode(_c, QtWidgets.QHeaderView.ResizeToContents)
        self.table_series.setRowCount(len(rsum["blocks"]))
        for i, b in enumerate(rsum["blocks"]):
            cells = [
                f"ブロック{i + 1}",
                f'{b["angle"]:g}°',
                f'{b["cw"]:.1f}"' if b["cw"] is not None else "―",
                f'{b["ccw"]:.1f}"' if b["ccw"] is not None else "―",
            ]
            for j, text in enumerate(cells):
                self.table_series.setItem(i, j, QtWidgets.QTableWidgetItem(text))
        self._fit_table_height(self.table_series)
        rows = []
        for key, label in (
            ("cw", "再現性 CW（全ブロック最大）"),
            ("ccw", "再現性 CCW（全ブロック最大）"),
            ("overall", "再現性 総合"),
        ):
            if rsum.get(key) is not None:
                rows.append((label, f'{rsum[key]:.1f}"'))
        # ISO 230-2 モードは規格の主要値も一覧に出す（詳細は「JIS評価」ボタン）
        if self.is_iso():
            axis = iso230.iso_stats(self.rep_points, self.rep_data)["axis"]
            rows.append(("― JIS B 6190-2 ―", ""))
            for k, label in (("A", "A 双方向位置決め精度"), ("R", "R 双方向繰返し性"),
                             ("E", "E 双方向系統誤差"), ("M", "M 平均双方向誤差"),
                             ("B", "B 反転値")):
                v = axis.get(k)
                rows.append((label, f'{v:.{self.sec_digits()}f}"' if v is not None else "―"))
        self.fill_misc_table(rows)
        if self.is_iso():
            self.statusBar().showMessage(
                "測定完了：ISO 230-2 の主要値を表示しています。「JIS評価」で位置別の詳細と"
                "CSV保存（成績書提出値）ができます。")

    def _fit_table_height(self, table):
        """全行が確実に見える高さに固定する（空でもヘッダ分だけ＝場所を食わない）。

        各行の高さを明示設定してから、その合計を固定高にする。こうすると OS や
        フォント（実機の游ゴシック等）で行が測定時より高く描画されても、描画高＝
        計算高となり、縦スクロールバー無しの表でも最終行が切れない。
        """
        if hasattr(self, "lbl_no_result"):
            self.lbl_no_result.setVisible(not any(
                t.rowCount() for t in (self.table_series, self.table_series2, self.table_misc)))
        self._update_type_banner()
        if table.rowCount() == 0:
            table.setFixedHeight(0)          # 空の表は見出しだけの枠を出さない（右上に小さい空き欄が並んで見えた）
            return
        table.resizeRowsToContents()
        # 縦ヘッダの最小セクションを小さくして、明示した行高がスタイルに押し上げ
        # られない（＝描画高＞計算高で末尾が切れる）ようにしておく
        table.verticalHeader().setMinimumSectionSize(1)
        fm = table.fontMetrics()
        floor = fm.height() + 6  # 文字が収まる最低限＋わずかな余白（詰めすぎない）
        header_h = 0 if table.horizontalHeader().isHidden() else max(table.horizontalHeader().sizeHint().height(), floor)
        height = header_h + 2 * table.frameWidth() + 4
        for r in range(table.rowCount()):
            rh = max(table.rowHeight(r), floor)
            if rh < 2 * fm.height():         # 1行に収まる行だけ詰める（折り返した行は触らない）。右下の表が下で切れた（150%で縦の送りが70残った）
                rh = floor + 2
            table.setRowHeight(r, rh)  # 明示設定＝描画もこの高さ。測定との食い違い防止
            height += rh
        table.setFixedHeight(height)

    def _shrink_result_tables(self):
        """結果表を内容（行数）に合わせた高さにする。空ならヘッダ分だけ。"""
        self._fit_table_height(self.table_series)
        self._fit_table_height(self.table_series2)
        self._fit_table_height(self.table_misc)
        self._fit_right_col_width()

    def _fit_cond_box(self):
        """測定条件スクロールの高さを決める。

        中身が収まるモード（再現性など）は中身ぶんだけ＝余白を作らない。
        収まらないモード（傾斜分割+再現など）は画面高さの一定割合で頭打ちにし、
        あふれた分はスクロールで見る。こうするとグラフと右の結果の場所を必ず残せる。
        """
        sc = getattr(self, "cond_scroll", None)
        if sc is None:
            return
        need = self.cond_group.sizeHint().height() + 4
        if sc.horizontalScrollBar().isVisible():
            need += sc.horizontalScrollBar().sizeHint().height()
        # 測定条件はグラフを優先して控えめに（画面高さの約28%で頭打ち）。
        # あふれた分はスクロールで読む。
        cap = max(130, int(self.height() * 0.28))
        h = min(need, cap)
        # 低い画面（2026-11-25 会社PC: 150%表示で使える高さ 672、窓の最低の高さが 924 で下がはみ出した）:
        # 画面に入る分から、上の2段・下の帯・操作の帯を引いた残りを「測定条件」と「グラフ」で分ける。
        # グラフの最低の高さは 240 を目安にし、足りなければ測定条件を測定情報の高さまで詰め、
        # それでも足りなければグラフの最低の高さを下げる（窓が画面からはみ出すよりよい）。
        if getattr(self, "_suffix_fit_pending", False):
            # 機番の末尾の表を畳むかどうか（_fit_suffix_panel）は、詰める前の最低の高さで決める。
            # 先に詰めると「開いたままで入る」ことになり、表がグラフの場所を取ってしまう。決まってから詰める。
            QtCore.QTimer.singleShot(30, self._fit_cond_box)
        elif hasattr(self, "plots_widget"):
            fixed = sum(t.sizeHint().height() for t in self.findChildren(QtWidgets.QToolBar)
                        if not t.isHidden())
            fixed += self.statusBar().sizeHint().height() + 26        # 26 = 上下のあき・すき間
            bsw = getattr(self, "bar_scroll", None)
            if bsw is not None:
                fixed += bsw.widget().sizeHint().height() + 2
            sp = getattr(self, "suffix_panel", None)
            if sp is not None and not sp.isHidden():
                fixed += sp.sizeHint().height() + 4
            ab = getattr(self, "axis_box", None)
            if ab is not None and not ab.isHidden():
                fixed += ab.sizeHint().height() + 4
            room = self._screen_room() - fixed
            info_h = self.info_group.sizeHint().height()
            if self._screen_tight():
                # 低い画面: 測定条件を全部見せてもグラフに 170 残るなら、全部見せる（28% の頭打ちはしない。
                # 会社PCの 150% 表示で、バックラッシ補正の行が半分切れて見えた）。残らなければ測定情報の高さまで詰める。
                h = need if room - need >= 170 else min(need, max(min(need, info_h), room - 170))
            else:
                h = min(h, max(min(need, info_h), room - 240))
            plot_min = max(110, min(240, room - max(h, info_h)) - getattr(self, "_plot_min_fix", 0))
            if self.plots_widget.minimumHeight() != plot_min:
                self.plots_widget.setMinimumHeight(plot_min)
            QtCore.QTimer.singleShot(0, self._fit_window_height)
        # 最小・最大を同じ値にする。maximumHeight は「上限」であってウィジェットを
        # 伸ばす力が無く、左カラムの余りは stretch のグラフが全部持っていくため、
        # 最小を上げないと QScrollArea は sizeHint（Qtが内部で頭打ちする値）で止まり、
        # 場所が空いているのに評価範囲などが隠れてスクロール送りになってしまう。
        sc.setMinimumHeight(h)
        sc.setMaximumHeight(h)
        # 操作バーは中身1行ぶんの高さに固定（縦に伸びてグラフを削らない）
        bs = getattr(self, "bar_scroll", None)
        if bs is not None:
            bh = bs.widget().sizeHint().height()
            if bs.horizontalScrollBar().isVisible():
                bh += bs.horizontalScrollBar().sizeHint().height()
            bs.setFixedHeight(bh + 2)

    def fit_before_show(self):
        """窓を出す前に、最低の高さを画面に入る高さまで下げておく（最大にする前に呼ぶ）。

        2026-11-25 会社PC（150%表示・使える所 1280×672）で測った: 出す前の最低の高さが 834 で、そのまま最大にすると
        Windows が窓を 1200×870 で出す（画面より大きい窓は、ちゃんと最大にならない）。0.4秒後に詰めてから最大に
        し直すと、中身が 1280×672（題名の帯のぶん 23 下にずれる）になり、一番下の帯が画面の外へ出た。
        先に詰めておけば、最初の「最大にする」がふつうに効く。ここでは最低の高さを下げるだけ（上げない）。"""
        try:
            scr = QtWidgets.QApplication.primaryScreen()
            if scr is None or self.isVisible():
                return
            avail = scr.availableGeometry()
            for _ in range(4):
                self.resize(avail.width(), max(200, avail.height() - 32))
                self.layout().activate()
                self._fit_suffix_panel()
                self._fit_top()
                self._fit_flow_text(0)
                self._fit_cond_box()
                self._fit_window_height(before_show=True)
                QtWidgets.QApplication.processEvents()
                for w in self.findChildren(QtWidgets.QWidget):       # 出す前の窓は、最低の高さを数え直してくれない
                    w.updateGeometry()
                for lay in self.findChildren(QtWidgets.QLayout):
                    lay.invalidate()
                self.layout().invalidate()
                self.layout().activate()
            self.resize(avail.width(), max(200, avail.height() - 32))
        except Exception:
            pass                            # 詰められなくても、今までどおり出す

    def _fit_window_height(self, before_show=False):
        """上の見積もりで足りなかった分（ほかの作業が足した帯など）を、実際の窓の最低の高さで測って、
        グラフの最低の高さから引く。窓の最低の高さが、画面に入る高さを超えないようにする。"""
        if not self.isVisible() and not before_show:
            return
        over = self.minimumSizeHint().height() - self._screen_room()
        if over > 0 and self.plots_widget.minimumHeight() > 110:
            self._plot_min_fix = getattr(self, "_plot_min_fix", 0) + over
            self.plots_widget.setMinimumHeight(max(110, self.plots_widget.minimumHeight() - over))
        if before_show:
            return
        scr = self.screen()
        # 比べるのは窓の中身の高さ（Windows では、最大にした窓の枠は画面より少し外まであるのが普通）
        if (scr is not None and self.isMaximized() and not getattr(self, "_remaximized", False)
                and self.height() > scr.availableGeometry().height() + 2):
            self._remaximized = True        # 最低の高さが大きいうちに広がった窓は自分では縮まないので、1回だけ最大にし直す
            QtCore.QTimer.singleShot(50, self._remaximize)

    def _remaximize(self):
        if self.minimumSizeHint().height() <= self._screen_room() + 32:
            self.showNormal()
            self.showMaximized()

    def resizeEvent(self, event):
        if hasattr(self, "top_scroll") and hasattr(self, "chip_machine"):
            QtCore.QTimer.singleShot(0, self._fit_top)
        super().resizeEvent(event)
        # 窓の大きさが変わったら測定条件の頭打ち高さ・右カラムの頭打ち幅を合わせ直す
        self._fit_cond_box()
        self._fit_right_col_width()

    def _fit_right_col_width(self):
        """右スクロール領域の幅を精度表（系列＋数値2列）の中身ぶんに合わせる。

        全列 ResizeToContents なので各列は中身ぶんの幅。その合計＋縦スクロールバー幅を
        スクロール領域に与えると、数値セルが無駄に大きくならず、縦スクロールバーが
        出ても表が隠れない。バックラッシ表は全幅1行なので幅決定には使わない。
        """
        sc = getattr(self, "right_scroll", None)
        if sc is None:
            return
        need = 0
        for t in (self.table_series, self.table_series2):
            if not t.isVisible():
                continue
            t.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeToContents)
            # 短い見出し（「傾き」）の列が、見出しの字ぎりぎりの幅にならないように、列の最小の幅を決める
            # （見出しは太字・大きめで、中身ぶんの計算より広い。会社PC 150% で縁に付いていた。2026-11-26）
            _hh = t.horizontalHeader()
            _hf = QtGui.QFont(_hh.font())
            _hf.setBold(True)
            _hh.setMinimumSectionSize(QtGui.QFontMetrics(_hf).horizontalAdvance("傾き") + 30)
            t.resizeColumnsToContents()  # 全列を中身ぶんに確定させてから合計
            s = 2 * t.frameWidth() + 10
            for c in range(t.columnCount()):
                s += t.columnWidth(c)
            need = max(need, s)
        if need > 0:
            sbw = sc.verticalScrollBar().sizeHint().width() or 16
            want = max(220, min(need, 480)) + sbw + 2
            # 画面幅の一定割合で頭打ちにする。大きいフォント・狭い画面で右カラムが
            # 画面外へはみ出して「結果が見えない」状態になるのを防ぐ。
            sc.setFixedWidth(min(want, max(240, int(self.width() * 0.34))))
        # 幅を決めたあと、左の「系列」の列だけ残りの幅まで伸ばす（表の右に白い空き欄を作らない。数値の列は中身ぶんのまま）
        for t in (self.table_series, self.table_series2):
            if t.isVisible():
                t.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)

    def fill_misc_table(self, rows):
        # バックラッシ表は「項目＋値」を1行まるごと（全列結合）で表示する。
        # こうすると項目名と値が列幅を取り合わず、狭い右カラムでも切れない。
        self.table_misc.clearSpans()
        self.table_misc.setRowCount(len(rows))
        ncol = self.table_misc.columnCount()
        for i, (item, value) in enumerate(rows):
            value = value or ""
            text = f"{item}　{value}" if value else item
            text = text.replace("　", " ")      # 全角の空白は幅を取り、右の列で2行に折れて最終行が切れた（会社PC150%）
            cell = QtWidgets.QTableWidgetItem(text)
            cell.setTextAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
            cell.setToolTip(text)
            if "NG" in value:
                cell.setForeground(QtGui.QBrush(QtGui.QColor("#dc2626")))
            elif "OK" in value:
                cell.setForeground(QtGui.QBrush(QtGui.QColor("#16a34a")))
            self.table_misc.setItem(i, 0, cell)
            self.table_misc.setSpan(i, 0, 1, ncol)
        self._fit_right_col_width()  # 結果が入った後の実寸で右カラム幅を合わせる
        self._fit_table_height(self.table_misc)

    # ----- セーブ・ロード -----

    def has_view_data(self):
        if self.view_kind == "repeat":
            return bool(self.rep_data)
        return bool(self.data) and any(t for t, _ in self.data.values())

    def has_repeat_data(self):
        return bool(self.rep_data)

    def build_meta(self):
        meta = {
            MODE_KEY: self.current_mode(),
            "型式": self.e_model.text().strip(),
            "機番": self.e_machine.text().strip(),
            META_KEYS["date"]: self.e_date.date().toString("yyyy-MM-dd"),
            META_KEYS["operator"]: self.e_operator.text().strip(),
            META_KEYS["temperature"]: self.e_temp.text().strip(),
        }
        if self.is_tilt():
            meta[META_KEYS["wheel_start"]] = self.e_wstart.value()
            meta[META_KEYS["wheel_end"]] = self.e_wend.value()
        if self.is_repeat() or self.is_combined():
            meta[META_KEYS["blocks"]] = self.e_blocks.value()
            meta[META_KEYS["repeats"]] = self.e_repeats.value()
            meta[META_KEYS["rep_start"]] = self.e_rstart.value()
            meta[META_KEYS["rep_end"]] = self.e_rend.value()
        if not self.is_repeat():
            meta[META_KEYS["wheel_pitch"]] = self.e_wheel.value()
            meta[META_KEYS["worm_pitch"]] = self.e_worm.value()
            meta[META_KEYS["worm_range"]] = self.e_range.value()
            meta[META_KEYS["worm_start"]] = self.e_start.value()
            meta[META_KEYS["blcorr"]] = self.applied_blcorr
        meta[META_KEYS["comment"]] = self.e_comment.text().strip()
        return meta

    def build_record(self, kind, path, file_no):
        """保存するCSVの後ろに足す「作業の記録」（work_record.py）。読めなかった項目は入れない。作れなくても保存は止めない。"""
        try:
            extra = []
            if kind:
                extra.append((WR.S_COND, "測定の種類", KR.label(kind)))
            try:
                tilt = self.is_tilt()
                ext = (".KS" if tilt else ".BS") if self.view_kind in ("indexing", "combined") else ""
                rep = (".RSK" if tilt else ".RS") if (self.view_kind == "repeat" or (self.view_kind == "combined" and self.has_repeat_data())) else ""
                stem = sanitize_filename(file_no)
                extra.append((WR.S_SAVE, "検査表に出すファイル名", "・".join(stem + e for e in (ext, rep) if e)))
            except Exception:
                pass
            extra.append((WR.S_SAVE, "このCSVのファイル名", Path(path).name))
            extra.append((WR.S_SAVE, "上書きした", bool(getattr(self, "_save_overwrite", False))))
            return WR.collect(self, extra)
        except Exception:
            return []

    def _suffix_with_ng(self, n):
        sel = self.suffix_sel
        if self.attached_suffix():
            return f"-X{int(n)}" if n else ""
        return SS.suffix(sel.motor, sel.clamp, sel.kinds, sel.multi_axis, n)

    def bs_dir(self, bs_root):
        """サーバーの検査表の置き場所: 保存先 \\ 型式の系列（例 TWA-160 → データ\\TWA）。
        今までの検査表も系列ごとのフォルダに入っている（2026-12-05 利用者: 直下に入っていた）。"""
        return Path(bs_root) / model_folder(self.e_model.text())

    def save_existing_files(self, csv_path, file_no):
        """このセーブで書くファイルのうち、もう有るもの（上書きになるもの）。CSV・再現性CSV・検査表(.BS/.KS/.RS/.RSK)。"""
        out = []
        csv_path = Path(csv_path)
        names = [csv_path]
        if self.view_kind == "combined" and self.has_repeat_data():
            names.append(csv_path.with_name(f"{csv_path.stem}_再現{csv_path.suffix}"))
        bs_root = str(self.settings.get("bs_save_root") or "").strip()
        if bs_root:
            stem = sanitize_filename(file_no)
            if self.view_kind in ("indexing", "combined"):
                names.append(self.bs_dir(bs_root) / (stem + (".KS" if self.is_tilt() else ".BS")))
            if self.view_kind == "repeat" or (self.view_kind == "combined" and self.has_repeat_data()):
                names.append(self.bs_dir(bs_root) / (stem + (".RSK" if self.is_tilt() else ".RS")))
        waiting = OB.pending_dests(app_dir())          # このPCに預けてあって、まだ送っていない検査表
        bs_ok = None
        for p_ in names:
            if p_ in out:
                continue
            if bs_root and str(p_).startswith(str(self.bs_dir(bs_root))):
                if str(p_) in waiting:
                    out.append(p_)
                    continue
                if bs_ok is None:                       # 切れた網で長く待たないよう、つながっているかを先に見る
                    bs_ok = OB._reachable(bs_root)
                if not bs_ok:
                    continue
            if p_.exists():
                out.append(p_)
        return out

    def _ask_overwrite(self, existing, x_name):
        """同じ名前が有るとき聞く。戻り値 "overwrite"（上書き）／"x"（-X +1 の名前で保存）／"cancel"（名前を変える）。
        既定は cancel（上書きしない）。試験ではこの関数を差し替える。"""
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle("セーブ")
        box.setIcon(QtWidgets.QMessageBox.Warning)
        box.setText("・".join(existing) + " が既にあります。上書きしますか？（いいえ＝名前を変える）")
        box.setInformativeText(f"精度NGの測り直しなら、「{x_name}」で保存できます。")
        b_x = box.addButton(f"精度NG: {x_name} で保存", QtWidgets.QMessageBox.AcceptRole)
        b_ow = box.addButton("上書きする", QtWidgets.QMessageBox.DestructiveRole)
        b_no = box.addButton("いいえ（名前を変える）", QtWidgets.QMessageBox.RejectRole)
        box.setDefaultButton(b_no)
        box.setEscapeButton(b_no)
        box.exec()
        c = box.clickedButton()
        return "x" if c is b_x else ("overwrite" if c is b_ow else "cancel")

    def save(self):
        if not self.has_view_data():
            return
        machine_no = self.e_machine.text().strip()
        if not machine_no:
            QtWidgets.QMessageBox.warning(self, "セーブ", "機番を入力してください")
            return
        # 「未適用」は入力欄と“適用時の入力欄値”の比較で判定する。applied_blcorr は
        # 変換後の実シフト量（回転: 入力−0°実測、傾斜: −入力）なので、入力欄と
        # 直接比較すると適用済みでも毎回この確認が出てしまう
        if not self.is_repeat() and self.e_blcorr.value() != self.applied_blcorr_field:
            answer = QtWidgets.QMessageBox.question(
                self,
                "セーブ",
                f"バックラッシ補正 {self.e_blcorr.value():+.2f}\" が未適用です。"
                "適用してからセーブしますか？",
            )
            if answer == QtWidgets.QMessageBox.Yes:
                self.apply_correction()
        root = resolve_save_root(self.settings)
        kind = self.chosen_kind()                 # 登録の無い種類でも、選んでいれば CSV に残す（旧形式 BS/KS/RS/RSK の中身は変えない）
        # セミクロの結果も、フルクロと同じく検査表(.BS/.KS/.RS/.RSK)・Webに出す。
        # 名前は 機番＋末尾（社内の表。画面の表で選ぶ）。セミとフルは末尾が違うので、フルの結果を上書きしない。
        try:
            file_no = self.save_file_no()
        except ValueError as e:
            QtWidgets.QMessageBox.warning(self, "セーブ", f"機番の末尾が作れません: {e}")
            return
        path = build_save_path(root, self.e_model.text(), file_no, tilt=self.is_tilt())
        if self.view_kind == "repeat" and path.exists():
            # 同じ機番の分割を先に保存してある（分割→続けて再現性）: 再現性の結果で分割のCSVを上書きしない。
            # 合体測定と同じ名前（機番_再現.csv）に保存する（2026-12-13 流れの写真で見つかった行き止まり）
            try:
                _kind_old = load_measurement(str(path))[1]
            except Exception:
                _kind_old = ""
            if _kind_old and _kind_old != "repeat":
                path = path.with_name(f"{path.stem}_再現{path.suffix}")
        self._save_overwrite = False
        # 同じ名前のファイル（CSV・再現性CSV・検査表 .BS/.KS/.RS/.RSK）が1つでもあれば、必ず聞く（黙って上書きしない）。
        # 既定は「上書きしない」。精度NGの測り直しなら、-X の数字を +1 した名前も同じ画面で選べる。
        for _guard in range(120):
            existing = self.save_existing_files(path, file_no)
            if not existing:
                break
            n = self.suffix_sel.ng + 1
            while n < 99 and self.save_existing_files(
                    build_save_path(root, self.e_model.text(), machine_no + self._suffix_with_ng(n), tilt=self.is_tilt()),
                    machine_no + self._suffix_with_ng(n)):
                n += 1
            x_name = machine_no + self._suffix_with_ng(n)
            choice = self._ask_overwrite([p_.name for p_ in existing], x_name)
            if choice == "x":
                self.suffix_sel.ng = n
                self._suffix_sync_panels()
                file_no = self.save_file_no()
                path = build_save_path(root, self.e_model.text(), file_no, tilt=self.is_tilt())
                continue
            if choice != "overwrite":
                self.statusBar().showMessage("セーブを中止しました（上書きしていません。機番か末尾を変えて、もう一度セーブしてください）")
                return
            self._save_overwrite = True                  # 人が上書きを選んだ（送り待ちで送るときも上書きしてよい）
            break
        meta = self.build_meta()
        if kind:
            meta["測定の種類"] = KR.label(kind)
            if self.measure_scale:
                meta["測定条件の名前"] = self.measure_scale     # 特殊な条件で測ったとき
        record = self.build_record(kind, path, file_no)               # 受注伝票番号・モーター・駆動装置・コメントなど、CSVの後ろに全部残す
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if self.view_kind == "repeat":
                rsum = repeatability_summary(self.rep_points, self.rep_data)
                save_repeat_csv(path, self.rep_points, self.rep_data, rsum, meta, record=record)
            else:
                summary, _ = summarize(self.data, self.applied_blcorr)
                save_csv(path, self.data, summary, meta, self.current_judgements(summary), record=record)
                # 合体測定は再現性も別CSV（機番_再現.csv）に保存
                if self.view_kind == "combined" and self.has_repeat_data():
                    rep_path = path.with_name(f"{path.stem}_再現{path.suffix}")
                    rsum = repeatability_summary(self.rep_points, self.rep_data)
                    save_repeat_csv(rep_path, self.rep_points, self.rep_data, rsum, meta, record=record)
            self.statusBar().showMessage(f"保存しました: {path}")
            self._flow_saved, self._flow_saved_path = True, str(path)
            self._param_history_after_save(kind, path, file_no)
            if getattr(self, "_shared_panel", None) is not None:      # 共有サーバーへも写す（つながっていなければ、つながったとき）
                self._shared_panel.soon()
        except Exception as e:
            self.statusBar().showMessage(f"保存できませんでした: {e}")
            return
        if self.view_kind in ("indexing", "combined"):
            if self.is_tilt():
                self.save_ks_file(file_no)
            else:
                self.save_bs_file(file_no, summary)
        # 再現性は旧形式 .RS（回転）/ .RSK（傾斜）でも保存する
        if self.view_kind == "repeat" or (
                self.view_kind == "combined" and self.has_repeat_data()):
            self.save_rs_file(file_no)
        self.sync_to_webapp(file_no, saved_files=[str(path)])            # Web の名前も、末尾つき
        self.suffix_sel.ng = 0                                           # 次の測定は、-X なしから
        self._suffix_sync_panels()
        if not getattr(self, "_easy_saving", False):
            try:                                    # このアプリが送った測定プログラムが残っていれば、消すか聞く
                self._sent_box = sent_cleanup_ui.offer(self, self.settings)
            except Exception:
                pass
        try:
            self._note_after_save()
        except Exception:
            pass

    def _link_extras(self):
        """検査アプリへ送る結果に足す欄（2026-12-20）。アプリが持っている値だけ。無い欄は入れない（作らない）。"""
        out = {}
        try:
            seiban = str(getattr(getattr(self, "now", None), "seiban", "") or "").strip()
            if seiban:
                out["seiban"] = seiban                     # 受注伝票番号
        except Exception:
            pass
        try:
            for _s, item, value in list(self.work_rec.rows() or []):
                if item in ("書いた号機", "号機（台帳で当たったもの）") and value:
                    out["unit"] = str(value)                # 号機（つないだ制御装置）
        except Exception:
            pass
        try:
            out["axisKind"] = "傾斜" if self.is_tilt() else "回転"
        except Exception:
            pass
        try:
            kind = self.chosen_kind()
            if kind:
                out["kind"] = KR.label(kind)                # セミクロ・モーター／駆動装置／フルクロ
        except Exception:
            pass
        wid = getattr(self, "active_work_id", None) or getattr(self, "last_work_id", None)
        if wid:
            out["workId"] = str(wid)                        # 検査アプリの「どのロットのどの台か」（準備の指令で受け取った印）
        return out

    def sync_to_webapp(self, machine_no, saved_files=None):
        """product-inspection（Firestore）へ測定結果を送信する（セーブ時）"""
        if not self.settings.get("webapp_sync_enabled"):
            return
        sync = make_web_sync(self.settings)          # 社内サーバー or Firebase（webapp_backend）
        if not sync.configured():
            self.statusBar().showMessage("Web連携が未設定です（settings.jsonのwebapp_*）")
            return
        plot_png = None
        if self.settings.get("webapp_send_png"):
            image = self.plot_wheel.grab().toImage()
            buffer = QtCore.QBuffer()
            buffer.open(QtCore.QIODevice.WriteOnly)
            image.save(buffer, "PNG")
            plot_png = bytes(buffer.data())
        document = build_measurement_doc(
            model=self.e_model.text().strip(),
            machine=machine_no,
            operator=self.e_operator.text().strip(),
            date=self.e_date.date().toString("yyyy-MM-dd"),
            temperature=self.e_temp.text().strip(),
            mode=self.current_mode(),
            results=self.collect_result_rows(),
            comment=self.e_comment.text().strip(),
            plot_png=plot_png,
            saved_files=saved_files,
        )
        document.update(self._link_extras())     # 受注伝票番号・号機・回転/傾斜・測定の種類・どの台か（あるものだけ）
        doc_id = (f"{sanitize_filename(machine_no)}_"
                  f"{QtCore.QDateTime.currentDateTime().toString('yyyyMMdd-HHmmss')}")

        def work():
            ok, message = sync.push_document(doc_id, document)
            if not ok and OB.web_retry(message):            # 網が切れていた: 預けて、つながったら送る
                try:
                    OB.put_web(app_dir(), doc_id, document, label=f"Web {doc_id}")
                    message += "（このPCに預けました。つながったら自動で送ります）"
                except OSError:
                    pass
            self._sync_done.emit(message)

        threading.Thread(target=work, daemon=True).start()

    def _put_legacy(self, path, writer, bs_root, ext):
        """検査表（.BS/.KS/.RS/.RSK）を、まずこのPCの送り待ちに書いてから検査表のフォルダへ送る（outbox.py）。
        つながっていなければ預けたままにして、つながったら自動で送る（2026-12-13 ゆうさん）。"""
        from . import shared_ui
        # 共有の控え（控え\\検査表）に書くのは、run() が共有の帯を付けた本物の画面だけ。試験で作る画面は帯が無いので
        # 共有に触らない（2026-12-13 試験が既定の共有の場所へ M100_…_上書きする前.BS を書いていた）。
        panel = getattr(self, "_shared_panel", None)
        backup = shared_ui.shared_backup(self.settings, panel.rep) if panel is not None else None
        ok, notes = OB.save_file(app_dir(), path, writer, root=bs_root,
                                 overwrite=bool(getattr(self, "_save_overwrite", False)),
                                 shared_backup=backup, label=Path(path).name)
        if ok:
            self.statusBar().showMessage(f"{self.statusBar().currentMessage()} ／ {ext}も保存しました: {path}")
        else:
            self.statusBar().showMessage(                     # 短く（右の札に隠れないように。場所は札の吹き出しに出る）
                f"保存しました（{ext}は検査表のフォルダにつながらないので、このPCに預けました。つながったら自動で送ります）")
        for t in notes:
            QtWidgets.QMessageBox.information(self, "セーブ", t)
        if getattr(self, "_shared_panel", None) is not None:
            self._shared_panel.soon()

    def save_bs_file(self, machine_no, summary):
        """旧形式(.BS)を併せて保存する（検査表システム互換、分割測定のみ）"""
        bs_root = str(self.settings.get("bs_save_root") or "").strip()
        if not bs_root:
            return
        try:
            mm = formula_minmax(self.master_judge, self.parse_temp())
            if mm is None:
                band = band_for_temp(
                    (self.settings.get("judgement_spec") or {}).get("wheel_backlash"),
                    self.parse_temp() or 0.0,
                )
                mm = (band["min"], band["max"]) if band else (0.0, 0.0)
            doc = data_to_doc(
                self.data,
                summary,
                model=self.e_model.text().strip(),
                date=self.e_date.date().toString("yyyy/MM/dd"),
                operator=self.e_operator.text().strip(),
                temperature=self.e_temp.text().strip(),
                spec_min=mm[0],
                spec_max=mm[1],
                # 精度1の主点グリッドはマスタの1/N（例 RWE-200は30°主点=3おき）
                wheel_n=self.master_cond["n_h"] if self.master_cond else 1,
                worm_n=self.master_cond["n_w"] if self.master_cond else 1,
                closed=self.is_closed_measure(),
            )
            bs_path = self.bs_dir(bs_root) / f"{sanitize_filename(machine_no)}.BS"
            self._put_legacy(bs_path, lambda p: save_bs(p, doc), bs_root, ".BS")
        except Exception as e:
            QtWidgets.QMessageBox.warning(
                self, "セーブ", f".BS（旧形式）の保存に失敗しました（CSVは保存済み）:\n{e}"
            )

    def save_rs_file(self, machine_no):
        """再現性の旧形式を保存する（回転再現性=.RS / 傾斜再現性=.RSK）。"""
        bs_root = str(self.settings.get("bs_save_root") or "").strip()
        if not bs_root or not self.rep_points or not self.rep_data:
            return
        ext = ".RSK" if self.is_tilt() else ".RS"
        try:
            from .rs_format import data_to_rs_doc, save_rs
            close = ""
            if self.masters:
                entry = find_entry(self.masters.get("judgement", {}),
                                   self.e_model.text().strip())
                if entry:
                    close = entry.get("close", "") or ""
            doc = data_to_rs_doc(
                self.rep_points, self.rep_data,
                model=self.e_model.text().strip(),
                close=close,
                date=self.e_date.date().toString("yyyy/MM/dd"),
                operator=self.e_operator.text().strip(),
            )
            rs_path = self.bs_dir(bs_root) / f"{sanitize_filename(machine_no)}{ext}"
            self._put_legacy(rs_path, lambda p: save_rs(p, doc), bs_root, ext)
        except Exception as e:
            QtWidgets.QMessageBox.warning(
                self, "セーブ",
                f"{ext}（旧形式）の保存に失敗しました（CSVは保存済み）:\n{e}")

    def _reset_eval_state(self):
        """ロード時に前回の評価条件（主点評価・評価範囲・補正・コメント）をリセットする。"""
        self.e_evald.setValue(0)
        self.c_r1.setChecked(False)
        self.c_r2.setChecked(False)
        self.applied_blcorr = 0.0
        self.applied_blcorr_field = 0.0
        self.e_blcorr.setValue(0.0)
        self.e_comment.clear()

    def _apply_loaded_main_grid(self):
        """ロードした型式のマスタ1/N（分割数1）を主点評価に入れる（回転系のみ）。"""
        if not self.is_tilt() and self.master_cond:
            self.e_evald.setValue(int(self.master_cond.get("div1") or 0))

    def show_param_history(self):
        """書く前の控えと測定保存時のパラメータの一覧（param_history.py）。読むだけ。"""
        from .param_history_ui import ParamHistoryDialog
        ParamHistoryDialog(self, self.settings).exec()

    def _param_history_after_save(self, kind, path, file_no):
        """測定を保存したら、機械のパラメータ全部を読んで履歴に残す（読むだけ・別の流れで。保存は止めない）。練習モードは残さない。"""
        try:
            import os
            from . import param_history, practice
            if practice.active() or os.environ.get("QT_QPA_PLATFORM") == "offscreen" or not self.settings.get("param_history_on_save", True):
                return                                   # 練習モード・試験（画面なし）・設定で切った時は残さない
            now = self.now
            rows = list(self.work_rec.rows() or [])
            pre = ""
            for s_, i_, v_ in rows:
                if i_ in ("控えを取った場所", "書く前の控えの場所") and v_:
                    pre = str(v_).split("／")[-1].strip()          # 最後に取った控え
            bk = {}
            try:                                                   # 控えが覚えている「測った機械の CNC ID」と号機
                bk = json.loads((Path(pre) / "控え_情報.json").read_text(encoding="utf-8")) if pre else {}
            except (OSError, ValueError):
                bk = {}
            unit = str(bk.get("unit") or "")
            if not unit:
                for s_, i_, v_ in rows:
                    if i_ in ("書いた号機", "号機（台帳で当たったもの）") and v_:
                        unit = str(v_)
            judge = ""
            mark = ""
            try:                                          # 画面の判定行（OK/NG）を数える。判定の行が無ければ「判定なし」
                vals = [str(v) for _k, v in self.current_result_rows() if str(v).startswith(("OK", "NG"))]
                ng = sum(1 for v in vals if v.startswith("NG"))
                judge = ("判定なし" if not vals else (f"NGあり（NG {ng}・OK {len(vals) - ng}）" if ng else f"合格（OK {len(vals)}項目）"))
                mark = "none" if not vals else ("ng" if ng else "pass")
            except Exception:
                judge = ""
            sel = getattr(self, "suffix_sel", None)
            state = ""
            try:
                state = f"モーター={sel.motor}／クランプ={sel.clamp}／種類={list(sel.kinds)}／軸数={sel.multi_axis}" if sel is not None else ""
            except Exception:
                pass
            axes = "／".join(f"{i_.split(': ', 1)[-1]}: {v_}" for s_, i_, v_ in rows if str(i_).startswith("割り当てた軸"))
            meta = {
                "serial": file_no, "model": self.e_model.text().strip(), "seiban": getattr(now, "seiban", ""),
                "unit": unit, "axis": "傾斜" if self.is_tilt() else "回転",
                "kind": KR.label(kind) if kind else "", "file": Path(path).name, "operator": self.e_operator.text().strip(),
                "judge": judge, "judge_mark": mark, "state": state, "axes": axes, "pre_backup": pre,
                "write_job": str(Path(pre) / "書込ジョブ.json") if pre and (Path(pre) / "書込ジョブ.json").exists() else "",
            }
            expect = str(bk.get("cnc_id") or "")
            settings = self.settings
            threading.Thread(target=lambda: param_history.snapshot_success(settings, meta, expect_cnc_id=expect), daemon=True).start()
        except Exception:
            pass

    def show_work_record(self, path=None):
        """保存したCSVの「作業の記録」を見る。path が無ければ、いま保存した／ロードしたCSV。無ければ選ぶ。"""
        from .work_record_ui import WorkRecordDialog
        path = path or getattr(self, "_flow_saved_path", "") or getattr(self, "_loaded_csv", "")
        if not path or not Path(path).exists():
            root = resolve_save_root(self.settings)
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "保存したCSVを開く", str(root), "CSV (*.csv)")
            if not path:
                return
        WorkRecordDialog(self, path).exec()

    def load(self):
        root = resolve_save_root(self.settings)
        paths, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self, "測定データを開く", str(root),
            "測定データ (*.csv *.bs *.BS *.ks *.KS *.rta);;CSV (*.csv);;"
            "旧形式 回転 (*.bs *.BS);;旧形式 傾斜 (*.ks *.KS);;CARTO (*.rta)",
        )
        if not paths:
            return
        if all(p.lower().endswith(".rta") for p in paths):
            self.load_carto(paths)          # ホイールとウォームは2つ一緒に選べる
        elif len(paths) == 1:
            self.load_path(paths[0])
        else:
            QtWidgets.QMessageBox.information(
                self, "ロード", "2つ一緒に選べるのは CARTO のファイル（ホイールとウォーム）だけです")

    def show_experiment(self):
        """電源・モード・起動の実験の画面（書く・押すボタンは画面の中のチェックを入れるまで押せない）"""
        from .experiment_dialog import ExperimentDialog
        if getattr(self, "_experiment", None) is None:
            self._experiment = ExperimentDialog(self, self.settings)
        self._experiment.show()
        self._experiment.raise_()

    def show_carto_run(self):
        """CARTO の通し測定の画面（測っているあいだ開いたままにできる）"""
        from .carto_dialog import CartoRunDialog
        if getattr(self, "_carto_run", None) is None:
            self._carto_run = CartoRunDialog(self, self.settings, self.e_model.text(), self.e_machine.text())
            self._carto_run.remember = lambda: save_settings(self.settings)
            if getattr(self, "_carto_stage", None):
                self._carto_run.set_stage(*self._carto_stage)
        self._carto_run.show()
        self._carto_run.raise_()

    def load_carto(self, paths):
        """レニショー CARTO の RTA を読み込む（結果・検査表はこのアプリの形で出す）"""
        try:
            info, data = carto_import.load_files(paths)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "ロード", f"読み込めませんでした:\n{e}")
            return
        rep = info["repeat"]
        indexing = any(t for t, _ in data.values())
        axis_word = "傾斜" if info.get("tilt") else "回転"
        mode = (f"{axis_word}分割+再現" if rep and indexing else
                f"{axis_word}再現性" if rep else f"{axis_word}分割")
        meta = {
            MODE_KEY: mode,
            "型式": info["model"],
            "機番": info["machine"],
            META_KEYS["date"]: info["date"],
            META_KEYS["comment"]: info["comment"],
            META_KEYS["operator"]: self.e_operator.text(),   # ファイルに無いので今の名前を残す
        }
        wheel = info["targets"].get("wheel")
        if wheel and len(wheel) > 1:
            meta[META_KEYS["wheel_pitch"]] = f"{wheel[1] - wheel[0]:g}"
            if info.get("tilt"):
                meta[META_KEYS["wheel_start"]] = f"{wheel[0]:g}"
                meta[META_KEYS["wheel_end"]] = f"{wheel[-1]:g}"
        worm = info["targets"].get("worm")
        if worm and len(worm) > 1:
            meta[META_KEYS["worm_pitch"]] = f"{worm[1] - worm[0]:.4f}"
            meta[META_KEYS["worm_range"]] = f"{worm[-1] - worm[0]:.4f}"
            meta[META_KEYS["worm_start"]] = f"{worm[0]:.4f}"
        if rep:
            points, values = rep
            meta[META_KEYS["blocks"]] = str(len(points))
            meta[META_KEYS["rep_start"]] = f"{points[0]:g}"
            meta[META_KEYS["rep_end"]] = f"{points[-1]:g}"
            meta[META_KEYS["repeats"]] = str(max(len(v) for v in values.values()))
        if rep and not indexing:
            self._show_loaded(meta, "repeat", rep, paths[0])
        else:
            self._show_loaded(meta, "indexing", data, paths[0], rep=rep)
        self._loaded_csv = ""               # 作業の記録は CSV にだけ入っている


    def load_path(self, path):
        """拡張子で判別して測定データを読み込む（過去データ閲覧などから呼ぶ）"""
        if path.lower().endswith(".bs"):
            self.load_bs_file(path)
            return
        if path.lower().endswith(".ks"):
            self.load_ks_file(path)
            return
        if path.lower().endswith(".rta"):
            self.load_carto([path])
            return
        try:
            meta, kind, payload = load_measurement(path)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "ロード", f"読み込みに失敗しました:\n{e}")
            return
        self._loaded_csv = path                            # 「保存した作業の記録を見る」が開くファイル
        self._show_loaded(meta, kind, payload, path)

    def _show_loaded(self, meta, kind, payload, path, rep=None):
        """読み込んだ中身（CSV・CARTO で同じ形）を画面に出す"""

        # モードを合わせる（on_mode_changed が状態をリセットする）
        mode = meta.get(MODE_KEY)
        if mode not in MODES:
            mode = "回転再現性" if kind == "repeat" else "回転分割"
        self.mode_combo.setCurrentText(mode)

        if kind == "repeat":
            points, data = payload
            if not data:
                QtWidgets.QMessageBox.warning(self, "ロード", "測定データが入っていないファイルです")
                return
            self.rep_points, self.rep_data = points, data
        else:
            if not any(t for t, _ in payload.values()):
                QtWidgets.QMessageBox.warning(self, "ロード", "測定データが入っていないファイルです")
                return
            self.data = payload
            # 合体測定（分割+再現）は再現性が別CSV（<機番>_再現.csv）に入っている。
            # 一緒に読み戻さないと、モードは「+再現」なのに再現性の結果だけ
            # 静かに消えてしまう（画面・印刷・Web同期から欠落）
            if rep:                                         # 一緒に渡された再現性（CARTO）
                self.rep_points, self.rep_data = rep
            elif "+再現" in mode:
                p = Path(path)
                rep_path = p.with_name(f"{p.stem}_再現{p.suffix}")
                loaded_rep = False
                if rep_path.exists():
                    try:
                        _m, rkind, rpayload = load_measurement(str(rep_path))
                        if rkind == "repeat" and rpayload[1]:
                            self.rep_points, self.rep_data = rpayload
                            loaded_rep = True
                    except Exception:
                        pass
                if not loaded_rep:
                    self.statusBar().showMessage(
                        f"注意: 再現性データ（{rep_path.name}）が見つからず、分割のみ読み込みました")

        self.seq = None  # 取込中状態は解除
        self._reset_eval_state()  # 前回の評価条件を残さない
        self.e_model.setText(meta.get("型式", ""))
        k_saved = KR.kind_of_label(meta.get("測定の種類", ""))       # 保存したときの測定の種類を画面へ戻す（無い古いCSVは選ばない）
        self.measure_kind = k_saved
        self._data_kind = k_saved
        self._kind_model = self.e_model.text().strip()
        self._kind_user_none = not k_saved
        try:
            self.refresh_kind_choices()
            self.apply_auto_suffix()
        except Exception:
            pass
        self.e_machine.setText(data_type.name_from_file(meta.get("機番", ""), Path(path).stem))
        self.e_operator.setText(meta.get(META_KEYS["operator"], ""))
        self.e_temp.setText(meta.get(META_KEYS["temperature"], ""))
        self.e_comment.setText(meta.get(META_KEYS["comment"], ""))
        date = QtCore.QDate.fromString(meta.get(META_KEYS["date"], ""), "yyyy-MM-dd")
        if date.isValid():
            self.e_date.setDate(date)
        for spin, key in [
            (self.e_wheel, META_KEYS["wheel_pitch"]),
            (self.e_blocks, META_KEYS["blocks"]),
            (self.e_worm, META_KEYS["worm_pitch"]),
            (self.e_range, META_KEYS["worm_range"]),
            (self.e_start, META_KEYS["worm_start"]),
            (self.e_wstart, META_KEYS["wheel_start"]),
            (self.e_wend, META_KEYS["wheel_end"]),
            (self.e_repeats, META_KEYS["repeats"]),
            (self.e_rstart, META_KEYS["rep_start"]),
            (self.e_rend, META_KEYS["rep_end"]),
        ]:
            if key in meta and spin in (self.e_wstart, self.e_wend):
                self._tilt_range_ok = True
            if key in meta:
                try:
                    value = float(meta[key])
                    spin.setValue(int(value) if isinstance(spin, QtWidgets.QSpinBox) else value)
                except ValueError:
                    pass
        try:
            self.applied_blcorr = float(meta.get(META_KEYS["blcorr"], 0.0))
        except ValueError:
            self.applied_blcorr = 0.0
        # 入力欄は「入力の意味」（回転=0°位置の実測値、傾斜=減らす量）に逆変換して
        # 復元する。実シフト量をそのまま入れると、ロード後に補正適用を押した際
        # 別の補正として再解釈され、値が黙って変わってしまう
        if not self.applied_blcorr:
            field = 0.0
        elif self.is_tilt():
            field = -self.applied_blcorr
        else:
            b0 = composite_backlash_at_zero(self.data)
            field = (self.applied_blcorr + b0 if b0 is not None
                     else self.applied_blcorr)
        self.e_blcorr.setValue(field)
        self.applied_blcorr_field = self.e_blcorr.value()  # スピンの丸め後の値で一致させる
        self.b_undo.setEnabled(False)
        self.live.setText("")
        self.refresh_master_refs()
        self._apply_loaded_main_grid()
        self.update_counts()
        self.redraw()
        self._kind_from_attached()
        self.finish()
        self.guide.setText(f"ロード: {Path(path).name}")
        self.statusBar().showMessage(f"ロードしました: {path}")
        self.update_web_snapshot(with_png=True)

    def load_bs_file(self, path):
        """旧形式(.BS)を読み戻す。機番はファイル名から取る"""
        try:
            doc = load_bs(path)
            data = doc_to_data(doc)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "ロード", f".BSの読み込みに失敗しました:\n{e}")
            return
        if not any(t for t, _ in data.values()):
            QtWidgets.QMessageBox.warning(self, "ロード", "測定データが入っていないファイルです")
            return
        self.mode_combo.setCurrentText("回転分割")
        self._data_kind = ""
        self.seq = None
        self.data = data
        self._reset_eval_state()  # 前回の評価条件を残さない
        self.e_model.setText(doc["model"])
        self.e_machine.setText(Path(path).stem)
        self.e_operator.setText(doc["operator"])
        self.e_temp.setText(doc["temperature"])
        date = QtCore.QDate.fromString(doc["date"], "yyyy/MM/dd")
        if date.isValid():
            self.e_date.setDate(date)
        wheel_targets = data["wheel_cw"][0]
        if len(wheel_targets) >= 2:
            self.e_wheel.setValue(abs(wheel_targets[1] - wheel_targets[0]))
        worm_targets = data["worm_cw"][0]
        if len(worm_targets) >= 2:
            self.e_worm.setValue(abs(worm_targets[1] - worm_targets[0]))
            self.e_range.setValue(worm_targets[-1] - worm_targets[0])
            self.e_start.setValue(worm_targets[0])
        self.b_undo.setEnabled(False)
        self.live.setText("")
        self.refresh_master_refs()
        self._apply_loaded_main_grid()  # 主点評価を読み込んだ型式の1/Nに
        self.update_counts()
        self.redraw()
        self._kind_from_attached()
        self.finish()
        self.guide.setText(f"ロード(.BS): {Path(path).name}")
        self.statusBar().showMessage(f"ロードしました: {path}")
        self.update_web_snapshot(with_png=True)

    def save_ks_file(self, machine_no):
        """旧形式（傾斜分割 .KS）を併せて保存する（検査表システム互換）"""
        bs_root = str(self.settings.get("bs_save_root") or "").strip()
        if not bs_root:
            return
        try:
            range1 = ((self.e_r1s.value(), self.e_r1e.value())
                      if self.c_r1.isChecked() else None)
            range2 = ((self.e_r2s.value(), self.e_r2e.value())
                      if self.c_r2.isChecked() else None)
            order = [1, 2, 3, 4]
            if self.master_cond:
                # 測定順（HR,WR,WL,HLの順番号）をマスタから
                sections = self.master_cond.get("order") or []
                positions = {s: i + 1 for i, s in enumerate(sections)}
                order = [positions.get(s, 0) for s in ("HR", "WR", "WL", "HL")]
            doc = ks_data_to_doc(
                self.data,
                model=self.e_model.text().strip(),
                date=self.e_date.date().toString("yyyy/MM/dd"),
                operator=self.e_operator.text().strip(),
                range1=range1,
                range2=range2,
                b_corr=self.applied_blcorr,
                order=order,
                closed=self.is_closed_measure(),
            )
            ks_path = self.bs_dir(bs_root) / f"{sanitize_filename(machine_no)}.KS"
            self._put_legacy(ks_path, lambda p: save_ks(p, doc), bs_root, ".KS")
        except Exception as e:
            QtWidgets.QMessageBox.warning(
                self, "セーブ", f".KS（旧形式）の保存に失敗しました（CSVは保存済み）:\n{e}"
            )

    def load_ks_file(self, path):
        """旧形式（傾斜分割 .KS）を読み戻す。機番はファイル名から取る"""
        try:
            doc = load_ks(path)
            data = ks_doc_to_data(doc)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "ロード", f".KSの読み込みに失敗しました:\n{e}")
            return
        if not any(t for t, _ in data.values()):
            QtWidgets.QMessageBox.warning(self, "ロード", "測定データが入っていないファイルです")
            return
        self.mode_combo.setCurrentText("傾斜分割")
        self._data_kind = ""
        self.seq = None
        self.data = data
        self._reset_eval_state()  # 前回の評価条件を残さない（評価範囲は下でファイルから復元）
        self.e_model.setText(doc["model"])
        self.e_machine.setText(Path(path).stem)
        self.e_operator.setText(doc["operator"])
        date = QtCore.QDate.fromString(doc["date"], "yyyy/MM/dd")
        if date.isValid():
            self.e_date.setDate(date)
        wheel_targets = data["wheel_cw"][0]
        if len(wheel_targets) >= 2:
            self.e_wstart.setValue(wheel_targets[0])
            self.e_wend.setValue(wheel_targets[-1])
            self._tilt_range_ok = True
            self.e_wheel.setValue(abs(wheel_targets[1] - wheel_targets[0]))
        worm_targets = data["worm_cw"][0]
        if len(worm_targets) >= 2:
            self.e_worm.setValue(abs(worm_targets[1] - worm_targets[0]))
            self.e_range.setValue(worm_targets[-1] - worm_targets[0])
            self.e_start.setValue(worm_targets[0])
        # 評価範囲1/2をヘッダから復元（保存と同じ DDMMSS パック。22.5°=223000）
        if doc.get("range1_start") is not None and doc.get("range1_end") is not None:
            self.e_r1s.setValue(unpack_dms(doc["range1_start"]))
            self.e_r1e.setValue(unpack_dms(doc["range1_end"]))
            self.c_r1.setChecked(True)
        if doc.get("range2_start") is not None and doc.get("range2_end") is not None:
            self.e_r2s.setValue(unpack_dms(doc["range2_start"]))
            self.e_r2e.setValue(unpack_dms(doc["range2_end"]))
            self.c_r2.setChecked(True)
        else:
            self.c_r2.setChecked(False)
        self.applied_blcorr = 0.0
        self.applied_blcorr_field = 0.0
        self.e_blcorr.setValue(0.0)
        self.b_undo.setEnabled(False)
        self.live.setText("")
        self.refresh_master_refs()
        self.update_counts()
        self.redraw()
        self._kind_from_attached()
        self.finish()
        self.guide.setText(f"ロード(.KS): {Path(path).name}")
        self.statusBar().showMessage(f"ロードしました: {path}")
        self.update_web_snapshot(with_png=True)

    # ----- 生データ・温度取得 -----

    def show_raw_data(self):
        """生データ（数値）の一覧を表示する（Ctrl+Shift+Eで管理者編集）"""
        if not self.has_view_data():
            self.statusBar().showMessage("表示する生データがありません")
            return
        RawDataDialog(self).exec()

    def show_graph_zoom(self):
        """グラフを画面いっぱいに拡大表示する"""
        if not self.has_view_data() and not self.is_capturing():
            self.statusBar().showMessage("拡大するグラフがありません")
            return
        old = getattr(self, "_zoom_dlg", None)
        if old is not None:
            old.close()
            old.deleteLater()
        # 開いたままでも本体を使える（中止も押せる）ように、閉じるまで待たない窓にする。
        # 測っている間は読みのたびに描き直す（2026-12-05 利用者）
        dlg = GraphZoomDialog(self)
        self._zoom_dlg = dlg
        dlg.setWindowState(QtCore.Qt.WindowMaximized)
        dlg.show()

    def show_detail(self):
        """［詳細表示］いまの位置の読み・再現・ロストモーションの窓。開いたままでも本体を使え、読みのたびに変わる。"""
        from .detail_view import DetailDialog
        dlg = getattr(self, "_detail_dlg", None)
        if dlg is None:
            dlg = self._detail_dlg = DetailDialog(self)
        dlg.refresh()
        dlg.show()
        dlg.raise_()

    def show_iso230(self):
        """再現性データを JIS B 6190-2（ISO 230-2）で評価して表示する"""
        if not self.has_repeat_data():
            self.statusBar().showMessage(
                "JIS評価には再現性データが必要です（回転/傾斜再現性、または分割+再現を測るか読み込んだあとで使えます）")
            return
        stats = iso230.iso_stats(self.rep_points, self.rep_data)
        meta = {"型式": self.e_model.text().strip(),
                "機番": self.e_machine.text().strip(),
                "測定日": self.e_date.date().toString("yyyy/MM/dd"),
                "測定者": self.e_operator.text().strip(),
                "温度": self.e_temp.text().strip()}
        Iso230Dialog(self, stats, meta).exec()

    def show_tilt_center(self, data=None):
        """data: 使う傾斜分割の結果を渡すとき（はじめてモードの連続測定で、直前に測ったセミの結果）。無ければ画面の今の結果。"""
        from .tilt_center_ui import TiltCenterDialog
        if data is None:
            data = self.data if (self.is_tilt() and self.data.get("wheel_cw")) else None
        # 傾斜の軸: 機械につないで決まっているときだけ初期値にする（決まっていなければ空）
        axes = getattr(self, "_decided_axes", {}) or {}
        axis = next((v for k, v in axes.items() if "傾斜" in str(k)), "")
        TiltCenterDialog(self, data=data, axis=axis, settings=self.settings).exec()

    def show_pitch_correction(self):
        """ピッチエラー補正（提出用）ダイアログを開く（分割のホイールデータが必要）"""
        if self.view_kind not in ("indexing", "combined") or not (
                self.data and self.data.get("wheel_cw", ([], []))[0]):
            self.statusBar().showMessage(
                "ピッチエラー補正には回転/傾斜分割のホイール測定データが必要です")
            return
        PitchCorrectionDialog(self).exec()

    def show_program_dialog(self):
        """現在の測定条件からFANUC測定プログラムを作成するダイアログを開く"""
        if self.is_repeat():
            rotary = not self.is_tilt()
            wheel_start, wheel_end = (
                (self.e_wstart.value(), self.e_wend.value()) if self.is_tilt()
                else (0.0, 360.0))
            params = dict(
                rotary=rotary, include_division=False, include_repeat=True,
                wheel_pitch=self.e_wheel.value() if self.e_wheel.value() else 10.0,
                wheel_start=wheel_start, wheel_end=wheel_end,
                worm_pitch=self.e_worm.value(), worm_range=self.e_range.value(),
                worm_start=self.e_start.value(),
                blocks=self.repeat_blocks(), repeats=self.e_repeats.value(),
            )
        else:
            rotary = not self.is_tilt()
            wheel_start, wheel_end = (
                (self.e_wstart.value(), self.e_wend.value()) if self.is_tilt()
                else (0.0, 360.0))
            params = dict(
                rotary=rotary,
                include_division=True,
                include_repeat=self.is_combined(),
                wheel_pitch=self.e_wheel.value(),
                wheel_start=wheel_start, wheel_end=wheel_end,
                worm_pitch=self.e_worm.value(), worm_range=self.e_range.value(),
                worm_start=self.e_start.value(),
                blocks=self.repeat_blocks() if self.is_combined() else [],
                repeats=self.e_repeats.value(),
            )
        model = self.e_model.text().strip()
        # FANUCのコメントは英数字のみ。モード名はローマ字にしておく
        # （日本語のまま渡すと消えるか "?" になり、読取エラーの原因になる）
        # 2026-12-05 利用者: アプリが作ったと一目でわかるよう ND287 で始める（片付けの目印にもなる）
        params["title"] = " ".join(x for x in ("ND287", model, MODE_TAGS.get(self.current_mode(), "")) if x)
        params["machine"] = self.e_machine.text().strip()
        ProgramDialog(self, self.settings, params).exec()

    def _which_for_wizard(self):
        """主画面で型式を入れて測り方を決めていれば、その軸（回転だけ／傾斜だけ）。型式が空なら聞く（""）。"""
        if not self.e_model.text().strip():
            return ""
        return "tilt" if self.is_tilt() else "rotary"

    def show_param_dialog(self):
        """受注番号から かんたん作成（ガイド付き）。詳細は中の「詳細設定…」から。"""
        dlg = ParamWizardDialog(self, self.settings,
                                model=self.e_model.text().strip(), probe_machine=True,
                                kind=self.active_kind(), kind_table=self.kind_table,
                                normal=True, chosen_kind=self.chosen_kind(), which=self._which_for_wizard())
        dlg.exec()
        self._take_wizard_rows(dlg)
        self._take_wizard_motor(dlg)
        if hasattr(self, "flow_bar"):
            self._apply_wizard_handoff(getattr(dlg, "handoff", None))
        self._take_wizard_kind(dlg)

    def _take_wizard_kind(self, dlg):
        """かんたん作成の①で選んだ測定の種類（モーター／駆動装置／フルクロ）を、測定の画面にも入れる（同じ1つの値にする）。"""
        k = getattr(dlg, "_wkind", "") or ""
        if not k or k == self.chosen_kind():
            return
        self._kind_model = self.e_model.text().strip()
        other = not self._axis_tilt()
        if not self.kind_by_axis.get(other):          # 2軸の製品: もう片方の軸も、まだ選んでいなければ同じ種類にする
            self.kind_by_axis[other] = k
        self.set_measure_kind(k)
        if getattr(dlg, "handoff", None) and dlg.handoff.get("driver"):
            self.statusBar().showMessage("駆動装置で測ります（社内の号機には何も書いていません）。測定の種類を「駆動装置」にしました。", 15000)

    # ----- 印刷 -----

    def print_report(self):
        """A4一枚の検査記録を印刷する。ピッチエラー補正ページは明示選択時のみ。"""
        if not self.has_view_data():
            return
        from PySide6.QtPrintSupport import QPrintDialog, QPrinter

        # ピッチエラー補正は自動では入れない。対象があるときだけ確認して付ける
        self.include_pcorr = False
        if self.view_kind in ("indexing", "combined") and not self.is_tilt():
            interval = float(self.settings.get("p_interval") or 100000) * 1e-4
            unit = float(self.settings.get("p_unit") or 0.001)
            if compensation_table(self.data, interval, unit):
                answer = QtWidgets.QMessageBox.question(
                    self, "印刷",
                    "ピッチエラー補正（提出用）のページも付けますか？",
                    QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                    QtWidgets.QMessageBox.No,
                )
                self.include_pcorr = answer == QtWidgets.QMessageBox.Yes

        printer = QPrinter(QPrinter.HighResolution)
        printer.setPageSize(QtGui.QPageSize(QtGui.QPageSize.A4))
        printer.setPageOrientation(QtGui.QPageLayout.Landscape)
        dialog = QPrintDialog(printer, self)
        dialog.setWindowTitle("検査記録の印刷")
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return
        # Windows の印刷の画面は、プリンタの初めの設定（縦）に戻すことがある（2026-12-05 縦で出た）。
        # 検査記録は必ず横で刷るので、画面を閉じたあとでもう一度横にする。
        printer.setPageOrientation(QtGui.QPageLayout.Landscape)
        document = self.build_report_document(printer)
        document.print_(printer)
        self.statusBar().showMessage(
            f"{printer.printerName()} へ送りました（横）。プリンタ側で失敗と出たときは、Windows の印刷待ちを見てください。")

    def save_report_pdf(self):
        """検査記録（印刷と同じ内容）を検査成績書PDFとして保存する。

        印刷と同じ build_report_document を PDF 出力に流すだけなので、レイアウトは
        既存の印刷と完全に一致する（新しい体裁を作らない＝崩れない）。
        """
        if not self.has_view_data():
            self.statusBar().showMessage("PDFにする測定データがありません")
            return
        from PySide6.QtPrintSupport import QPrinter

        # 印刷と同じく、対象があるときだけピッチエラー補正ページを付けるか確認
        self.include_pcorr = False
        if self.view_kind in ("indexing", "combined") and not self.is_tilt():
            interval = float(self.settings.get("p_interval") or 100000) * 1e-4
            unit = float(self.settings.get("p_unit") or 0.001)
            if compensation_table(self.data, interval, unit):
                answer = QtWidgets.QMessageBox.question(
                    self, "PDF成績書",
                    "ピッチエラー補正（提出用）のページも付けますか？",
                    QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                    QtWidgets.QMessageBox.No,
                )
                self.include_pcorr = answer == QtWidgets.QMessageBox.Yes

        model = self.e_model.text().strip() or "検査成績書"
        machine = self.e_machine.text().strip()
        stem = f"{model}_{machine}" if machine else model
        default = str(resolve_save_root(self.settings) / f"{stem}_検査成績書.pdf")
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "検査成績書PDFの保存", default, "PDF (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        try:
            printer = QPrinter(QPrinter.HighResolution)
            printer.setOutputFormat(QPrinter.PdfFormat)
            printer.setOutputFileName(path)
            printer.setPageSize(QtGui.QPageSize(QtGui.QPageSize.A4))
            printer.setPageOrientation(QtGui.QPageLayout.Landscape)
            document = self.build_report_document(printer)
            document.print_(printer)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "PDF成績書", f"保存に失敗しました:\n{e}")
            return
        self.statusBar().showMessage(f"検査成績書PDFを保存しました: {path}")

    def _plot_image(self, plot, size=None, yrange=None):
        """グラフを画像にする。size=(幅, 高さ) のときは、その大きさに描き直してから写す（成績書用）。
        画面のグラフは横に細長いので、そのまま写すと成績書で波形が潰れて見えない（2026-12-05）。
        yrange=(下, 上) のときは縦軸をその範囲にして写し、写したあと画面は自動に戻す。"""
        if not size and not yrange:
            return plot.grab().toImage()
        old = plot.size()
        vb = plot.getViewBox()
        try:
            if yrange:
                vb.setYRange(yrange[0], yrange[1], padding=0)
            if size:
                plot.resize(int(size[0]), int(size[1]))
            QtWidgets.QApplication.sendPostedEvents(plot)
            return plot.grab().toImage()
        finally:
            if yrange:
                vb.enableAutoRange(axis="y")
            plot.resize(old)
            if plot.parentWidget() is not None and plot.parentWidget().layout() is not None:
                plot.parentWidget().layout().invalidate()

    def _render_series_plot(self, series, title):
        """印刷用に系列をオフスクリーン描画して画像にする"""
        plot = pg.PlotWidget(title=title)
        plot.resize(880, 360)
        plot.addLegend(offset=(10, 10))
        plot.setLabel("bottom", "指令角度", units="°")
        plot.setLabel("left", "偏差", units='"')
        plot.showGrid(x=True, y=True, alpha=0.3)
        for axis in ("left", "bottom"):
            plot.getAxis(axis).enableAutoSIPrefix(False)
        colors = {"wheel_cw": "#1f77b4", "wheel_ccw": "#d62728"}
        for key, (t, dev) in series.items():
            plot.plot(t, dev, pen=pg.mkPen(colors.get(key, "#2ca02c"), width=2),
                      symbol="o", symbolSize=4,
                      name=SERIES_LABELS.get(key, key))
        image = plot.grab().toImage()
        plot.deleteLater()
        return image

    def _meta_html(self):
        items = [
            ("型式", self.e_model.text()), ("機番", data_type.shown_machine(self.e_machine.text())),
            ("測定日", self.e_date.date().toString("yyyy/MM/dd")),
            ("測定者", self.e_operator.text()),
            ("測定温度", f"{self.e_temp.text()} °C"),
            ("モード", self.current_mode()),
        ]
        if self.is_tilt():
            items.append(("測定範囲",
                          f"{self.e_wstart.value():g}〜{self.e_wend.value():g}°"))
        items.append(("刻み", f"{self.e_wheel.value():g}°"))
        if self.view_kind != "repeat" and any(self.data.get(k, ([], []))[0] for k in ("worm_cw", "worm_ccw")):
            items.append(("ウォーム", f"{self.e_worm.value():g}°×{self.e_range.value():g}°"))   # 測っていなければ出さない
        if self.applied_blcorr:
            items.append(("バックラッシ手動補正", f"{self.applied_blcorr:+.{self.sec_digits()}f}\""))
        cells = "".join(
            f"<td style='border:1px solid #999; padding:1px 6px;'>"
            f"<b>{k}</b>: {v}</td>" for k, v in items
        )
        comment = self.e_comment.text().strip()
        comment_html = (f"<p style='margin:2px;'>コメント: {comment}</p>"
                        if comment else "")
        kind_text = self.tilt_type_text()
        kind_html = f"<p style='margin:2px; font-size:11pt;'><b>{kind_text}</b></p>" if kind_text else ""
        return (kind_html + f"<table style='font-size:7pt;' cellspacing='0'><tr>{cells}</tr></table>"
                + comment_html)

    def _results_html(self, summary, stacked=False):
        """結果の表。stacked=True は2つの表を縦に積む（分割+再現でグラフの右に置くとき）。"""
        head = "".join(f"<th style='border:1px solid #999; padding:1px 5px;'>{h}</th>"
                       for h in SERIES_METRIC_HEADERS)
        body = ""
        for key in SERIES_LABELS:
            if key not in summary:
                continue
            s = summary[key]
            dp = self.sec_digits()
            cells = [SERIES_LABELS[key], f'{s["pp"]:.{dp}f}"', f'{s["single"]:.{dp}f}"',
                     f'{s["adjacent"]:.{dp}f}"', f'{s["slope"]:+.{dp}f}"']
            body += "<tr>" + "".join(
                f"<td style='border:1px solid #999; padding:1px 5px;'>{c}</td>"
                for c in cells) + "</tr>"
        series_table = (f"<table style='font-size:7pt;' cellspacing='0'>"
                        f"<tr>{head}</tr>{body}</table>")

        rows = self.compact_misc_rows(summary)
        rows.extend(self.main_grid_rows())
        rows.extend(self.slope_judgement_rows(summary))
        # 傾斜の任意誤差は、系列の表のすぐ下に「ホイール＋ウォーム＝合計」の表で出す
        accuracy_table = self.tilt_accuracy_html() if self.is_tilt() else ""
        series_table += accuracy_table
        if self.is_combined() and self.rep_data:
            rows.append(("― 再現性 ―", ""))
            rows.extend(repeat_result_rows(
                repeatability_summary(self.rep_points, self.rep_data), self.sec_digits()))
        misc = "".join(
            "<tr>"
            f"<td style='border:1px solid #999; padding:1px 5px;'>{item}</td>"
            f"<td style='border:1px solid #999; padding:1px 5px;"
            f"{' color:red;' if str(value).startswith('NG') else ''}'>{value}</td></tr>"
            for item, value in rows
        )
        misc_table = (f"<table style='font-size:7pt;' cellspacing='0'>{misc}</table>")
        if stacked:
            # 狭い所に置くので、名前が1字ずつ折り返さないようにする
            both = series_table + "<p style='margin:3px 0;'></p>" + misc_table
            return both.replace("padding:1px 5px;", "padding:0px 4px; white-space:nowrap;")
        return (f"<table width='100%'><tr><td valign='top'>{series_table}</td>"
                f"<td valign='top'>{misc_table}</td></tr></table>")

    def _pcorr_html(self, document):
        """P補正表＋補正後グラフのページ（印刷時に明示選択したときだけ出す）"""
        if not getattr(self, "include_pcorr", False):
            return ""
        interval = float(self.settings.get("p_interval") or 100000) * 1e-4
        unit = float(self.settings.get("p_unit") or 0.001)
        table = compensation_table(self.data, interval, unit)
        if not table:
            return ""
        corrected = apply_compensation(self.data, table)
        image = self._render_series_plot(corrected, "ピッチエラー補正後（シミュレーション）")
        document.addResource(QtGui.QTextDocument.ImageResource,
                             QtCore.QUrl("pcorr.png"), image)
        head = "".join(
            f"<th style='border:1px solid #999; padding:1px 5px;'>{h}</th>"
            for h in ("No", "角度[°]", "CW偏差[\"]", "CCW偏差[\"]",
                      "平均[\"]", f"補正値[{unit:g}°]")
        )
        body = ""
        dp = self.sec_digits()
        for row in table:
            ccw = "―" if row["ccw"] is None else f'{row["ccw"]:.{dp}f}'
            body += "<tr>" + "".join(
                f"<td style='border:1px solid #999; padding:1px 5px;"
                f" text-align:right;'>{c}</td>"
                for c in (row["no"], f'{row["angle"]:g}', f'{row["cw"]:.{dp}f}',
                          ccw, f'{row["mean"]:.{dp}f}', row["units"])
            ) + "</tr>"
        return (
            "<div style='page-break-before:always;'></div>"
            "<h3 style='margin:2px;'>ピッチエラー補正表"
            f"（間隔 {interval:g}°・単位 {unit:g}°）</h3>"
            "<p style='font-size:7pt; margin:2px;'>補正値はCW/CCW平均偏差を"
            "打ち消す向きです。客先の書式は、見本と合わせて確認してください。</p>"
            f"<table style='font-size:7pt;' cellspacing='0'>"
            f"<tr>{head}</tr>{body}</table>"
            "<p><img src='pcorr.png' width='900'></p>"
        )

    # 成績書のグラフの大きさ（文書の画素。A4 横の幅がおよそ 960）。
    # ホイールは紙の幅いっぱい・高さも取って波形が見えるように、ウォームは下の段で表と並べる。
    REPORT_WHEEL_SIZE = (930, 330)
    REPORT_WORM_SIZE = (360, 230)
    # 分割+再現は1枚に収める（2026-12-05 利用者: 再現性の値が2枚目に回っていた）。
    # 左にグラフ（上にホイール、下にウォームと再現を並べる）、右に結果の表（再現性の値も入る）。
    REPORT_COMBINED_WHEEL_SIZE = (640, 270)
    REPORT_SIDE_SIZE = (316, 230)     # 分割+再現: ウォームと再現を下の段に2つ並べる大きさ

    def _combined_on_one_page(self):
        return self.view_kind == "combined" and self.has_repeat_data()

    def build_report_document(self, printer=None):
        document = QtGui.QTextDocument()

        ww, wh = self.REPORT_COMBINED_WHEEL_SIZE if self._combined_on_one_page() else self.REPORT_WHEEL_SIZE
        # 回転はホイールとウォームの縦軸を同じ数字に（2026-12-05）・傾斜はそれぞれ（2026-12-18）。再現性だけのときはそろえない
        yr, worm_yr = (graph_y_ranges(self.display_series_devs(), self.is_tilt())
                       if self.view_kind != "repeat" else (None, None))
        wheel_img = self._plot_image(self.plot_wheel, (ww * 1.3, wh * 1.3), yr)
        document.addResource(QtGui.QTextDocument.ImageResource,
                             QtCore.QUrl("wheel.png"), wheel_img)
        has_worm = (self.view_kind in ("indexing", "combined")
                    and bool(self.data.get("worm_cw", ([], []))[0]))
        worm_html = ""
        if has_worm:
            mw, mh = self.REPORT_WORM_SIZE
            worm_img = self._plot_image(self.plot_worm, (mw * 1.3, mh * 1.3), worm_yr)
            document.addResource(QtGui.QTextDocument.ImageResource,
                                 QtCore.QUrl("worm.png"), worm_img)
            worm_html = f"<img src='worm.png' width='{mw}' height='{mh}'>"
        # 上の段: ホイールを紙の幅いっぱい。下の段: ウォーム（あれば）と結果の表を横に並べる
        graphs = f"<p style='margin:2px 0;'><img src='wheel.png' width='{ww}' height='{wh}'></p>"
        if self.view_kind == "repeat":
            rsum = repeatability_summary(self.rep_points, self.rep_data)

            def _sec(v):
                # 片方向しか読みが無い等で None のときは「―」（finish_repeatと同じ）
                return f'{v:.{self.sec_digits()}f}"' if v is not None else "―"

            rows = [(f"ブロック{i + 1} ({b['angle']:g}°)",
                     f'CW {_sec(b["cw"])} / CCW {_sec(b["ccw"])}')
                    for i, b in enumerate(rsum["blocks"])
                    if b["cw"] is not None or b["ccw"] is not None]
            rows += [("再現性 CW（全ブロック最大）", _sec(rsum["cw"])),
                     ("再現性 CCW（全ブロック最大）", _sec(rsum["ccw"])),
                     ("再現性 総合", _sec(rsum["overall"]))]
            # ISO 230-2 モードは成績書提出値（A/R/E/M/B）も載せる
            if self.is_iso():
                axis = iso230.iso_stats(self.rep_points, self.rep_data)["axis"]
                rows.append(("― JIS B 6190-2（ISO 230-2）―", ""))
                for k, label in (("A", "A 双方向位置決め精度"), ("R", "R 双方向繰返し性"),
                                 ("E", "E 双方向系統誤差"), ("M", "M 平均双方向誤差"),
                                 ("B", "B 反転値")):
                    v = axis.get(k)
                    rows.append((label, f'{v:.{self.sec_digits()}f}"' if v is not None else "―"))
            results = "<table style='font-size:7pt;' cellspacing='0'>" + "".join(
                f"<tr><td style='border:1px solid #999; padding:1px 5px;'>{k}</td>"
                f"<td style='border:1px solid #999; padding:1px 5px;'>{v}</td></tr>"
                for k, v in rows) + "</table>"
            pcorr = ""
        else:
            summary, _ = summarize(self.data, self.applied_blcorr)
            results = self._results_html(summary)
            pcorr = self._pcorr_html(document)
        if self._combined_on_one_page():
            # 分割+再現: 1枚に収める。左にグラフ（上にホイール、下にウォームと再現）、右に結果の表（再現性の値も入る）
            rw, rh = self.REPORT_SIDE_SIZE
            rep_img = self._plot_image(self.plot_rep, (rw * 1.3, rh * 1.3))
            document.addResource(QtGui.QTextDocument.ImageResource, QtCore.QUrl("rep.png"), rep_img)
            if has_worm:
                worm_img = self._plot_image(self.plot_worm, (rw * 1.3, rh * 1.3), worm_yr)
                document.addResource(QtGui.QTextDocument.ImageResource, QtCore.QUrl("worm.png"), worm_img)
            table = self._results_html(summarize(self.data, self.applied_blcorr)[0], stacked=True)
            head = f"<h2 style='margin:2px;'>{self.current_mode()} 検査記録</h2>" + self._meta_html()

            def page(k, pt):
                # k: グラフの縮め方、pt: 右の表の字の大きさ。表の行が多いときだけ小さくして1枚に収める
                def img(name, w, h):
                    return f"<img src='{name}' width='{int(w * k)}' height='{int(h * k)}'>"
                cells = f"<td valign='top'>{img('worm.png', rw, rh)}</td>" if has_worm else ""
                cells += f"<td valign='top' style='padding-left:8px;'>{img('rep.png', rw, rh)}</td>"
                left = (f"<p style='margin:2px 0;'>{img('wheel.png', ww, wh)}</p>"
                        f"<table cellspacing='0'><tr>{cells}</tr></table>")
                return (head + f"<table cellspacing='0'><tr><td valign='top'>{left}</td>"
                        f"<td valign='top' style='padding-left:8px;'>"
                        f"{table.replace('font-size:7pt', f'font-size:{pt}pt')}</td></tr></table>")

            for k, pt in ((1.0, 7), (0.95, 6.5), (0.9, 6), (0.85, 5.5), (0.8, 5), (0.72, 4.5), (0.64, 4), (0.56, 3.5)):
                document.setHtml(page(k, pt))
                if report_pages(document, printer) <= 1:
                    break
            document.setHtml(page(k, pt) + pcorr)     # ピッチエラー補正のページは選んだときだけ、2枚目に付く
            return document
        elif worm_html:
            results = (f"<table width='100%' cellspacing='0'><tr><td valign='top'>{worm_html}</td>"
                       f"<td valign='top' style='padding-left:8px;'>{results}</td></tr></table>")
        html = (
            f"<h2 style='margin:2px;'>{self.current_mode()} 検査記録</h2>"
            + self._meta_html() + graphs + results + pcorr
        )
        document.setHtml(html)
        return document

    def unsaved_reason(self):
        """閉じる前に確かめること（無ければ ""）。測っている途中・測り終えて保存していない結果。"""
        if getattr(self, "saved", False):
            return ""
        try:
            if self.is_capturing():
                return "まだ測っている途中です。"
            if getattr(self, "_flow_measured", False) and not getattr(self, "_flow_saved", False) and self.has_view_data():
                return "測った結果を、まだ保存していません。"
        except Exception:
            return ""
        return ""

    def closeEvent(self, event):
        # 画面の無い試験（offscreen）では聞かない（聞くと試験が止まる）。本物の画面だけ確かめる
        why = self.unsaved_reason() if (self.isVisible() and QtWidgets.QApplication.platformName() != "offscreen") else ""
        if why and QtWidgets.QMessageBox.question(
                self, "閉じる", why + "\n保存せずに閉じると、この結果は残りません。閉じますか？",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                QtWidgets.QMessageBox.No) != QtWidgets.QMessageBox.Yes:
            event.ignore()                     # 設計 G5: はじめてモードと同じく、保存していない結果があれば確かめる
            return
        self.rx_timer.stop()
        if getattr(self, "cmd_timer", None) is not None:
            self.cmd_timer.stop()
        if getattr(self, "web", None) is not None:
            self.web.stop()
        if getattr(self, "focas_watch_timer", None) is not None:
            self.focas_watch_timer.stop()
        self.dev.close()
        super().closeEvent(event)


def install_japanese_standard_buttons(app):
    """「OK / Cancel / Yes / No」などの標準ボタンを日本語にする（Qt 付属の日本語の訳を読み込む）。無ければ何もしない。"""
    try:
        tr = QtCore.QTranslator(app)
        path = QtCore.QLibraryInfo.path(QtCore.QLibraryInfo.TranslationsPath)
        if tr.load("qtbase_ja", path):
            app.installTranslator(tr)
            app._ja_translator = tr
            return True
    except Exception:
        pass
    return False


def run(device, wheel_pitch, worm_pitch, worm_range, worm_start, settings):
    import sys

    app = QtWidgets.QApplication(sys.argv)
    install_japanese_standard_buttons(app)
    apply_font(app, settings.get("ui_font_pt", DEFAULT_FONT_PT))
    apply_theme(app, settings.get("ui_theme", DEFAULT_THEME))
    from . import shared_ui                  # 共有サーバーの最新マスタを、画面を作る前に写す（つながらなければ前の写しで動く）
    shared_rep = shared_ui.startup(settings, app)
    try:                                     # このPCの制御装置マスタに、同梱の新しい号機・列（バッテリーレス・ブレーキ解除）を足す（足す前の控えを残す）
        _mp = settings.get("controller_master_csv", "")
        if _mp:
            _mp = str(_mp if Path(_mp).is_absolute() else app_dir() / _mp)
            controllers.sync_master_from_seed(_mp)
    except Exception:                        # noqa: BLE001
        pass
    win = MainWindow(device, wheel_pitch, worm_pitch, worm_range, worm_start, settings)
    shared_ui.attach(win, settings, shared_rep)
    win.fit_before_show()  # 低い画面では、最大にする前に最低の高さを画面に入る高さまで下げる
    win.showMaximized()  # 画面いっぱいで開く（グラフに十分な高さを確保）
    sys.exit(app.exec())
