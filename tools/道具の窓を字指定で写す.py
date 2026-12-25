# -*- coding: utf-8 -*-
"""道具の窓（設定・機械と直接つなぐ・過去データなど。2026-12-21 設計「窓の見た目の設計し直し」4章）を本物のアプリの窓で開き、
字は環境変数 PT（既定12）。画面は QT_QPA_PLATFORM="offscreen:configfile=…"（1280×672）で決める。偽の機械・一時フォルダだけ。会社PC・機械には触らない。
使い方: QT_QPA_PLATFORM=offscreen python tools/道具の窓を写す.py 出力フォルダ [名前の一部 …]"""
import copy, os, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets, QtCore
from nd287_app import settings as S, nd287
_tmp = Path(tempfile.mkdtemp())
S.settings_path = lambda: _tmp / "settings.json"
nd287.time.sleep = lambda s: None
from nd287_app import gui as G, window_parts as WP
from nd287_app.settings import DEFAULTS

PT = int(os.environ.get("PT", "12"))
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "模擬_画面"
ONLY = sys.argv[2:]
OUT.mkdir(parents=True, exist_ok=True)
lines = []
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
G.apply_font(app, PT)
G.apply_theme(app, "ネイビー・コーポレート")
getattr(WP, "install_rules", lambda a: None)(app)


def say(s):
    lines.append(str(s)); print(s)


def pump(n=6):
    for _ in range(n):
        app.processEvents(); QtCore.QThread.msleep(20)


def st():
    d = copy.deepcopy(DEFAULTS)
    d.update(focas_auto_find=False, save_root=str(_tmp / "save"), bs_save_root="", webapp_sync_enabled=False, ui_font_pt=PT)
    return d


def snap(name, make, after=None):
    if ONLY and not any(o in name for o in ONLY):
        return
    try:
        d = make()
    except Exception as e:                                   # 1枚の失敗で全部を止めない
        say(f"{name}: 開けませんでした {type(e).__name__}: {e}"); return
    d.show(); pump()
    if after:
        after(d); pump()
    f = OUT / f"{name}.png"
    d.grab().save(str(f))
    bars = [sa for sa in d.findChildren(QtWidgets.QScrollArea) if sa.verticalScrollBar().isVisible()]
    hb = [sa for sa in d.findChildren(QtWidgets.QScrollArea) if sa.horizontalScrollBar().isVisible()]
    say(f"{name}: {d.width()}x{d.height()} 縦の動かし棒 {len(bars)}か所 横 {len(hb)}か所 (最低 {d.minimumSizeHint().width()}x{d.minimumSizeHint().height()})")
    d.close(); d.deleteLater()
    app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)


def tab(i):
    return lambda d: d.tabs.setCurrentIndex(i)


snap("01_設定_表示・通信", lambda: G.SettingsDialog(None, st()))
snap("01_設定_保存先・一覧", lambda: G.SettingsDialog(None, st()), tab(1))
snap("01_設定_自動測定のボット", lambda: G.SettingsDialog(None, st()), tab(2))
snap("01_設定_電源のボット", lambda: G.SettingsDialog(None, st()), tab(3))
def step(i):
    return lambda d: d.steps.setCurrentRow(i)


snap("15_FOCAS_機械の状態", lambda: G.FocasDialog(None, st()))
snap("15_FOCAS_控えを取る", lambda: G.FocasDialog(None, st()), step(1))
snap("15_FOCAS_自己診断", lambda: G.FocasDialog(None, st()), step(3))
import shutil, time as _t


def main_win(bs_root=""):
    d = st(); d["bs_save_root"] = bs_root
    w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, d)
    w.flow_timer.stop(); w.resize(1280, 672); w.show(); pump(); return w


def past(root, model="RW", machine=""):
    w = main_win(str(root))
    w.e_model.setText(model); w.e_machine.setText(machine)
    dlg = G.PastDataDialog(w)
    _t.sleep(1.0); pump(20)
    dlg._keep = w
    return dlg


_fx = ROOT / "tests" / "fixtures"
_bs = _tmp / "bs"; (_bs / "RW").mkdir(parents=True, exist_ok=True); shutil.copy(_fx / "260976K.bs", _bs / "RW" / "260976K.bs")
(_bs / "TWA").mkdir(exist_ok=True); shutil.copy(_fx / "261166ITY.ks", _bs / "TWA" / "261166ITY.ks")
snap("20_過去データ_1件", lambda: past(_bs, "RW"), lambda d: (pump(12), d.table.selectRow(0), pump(6)))
snap("20_過去データ_空", lambda: past(_tmp / "none_here", "RW"))
def stepw(i):
    return lambda d: d.steps.setCurrentRow(i)


snap("29_機械へ書く_控え", lambda: G.FocasWriteDialog(None, st(), lambda *a, **k: None, subtitle="RT-283,F 傾斜"))
snap("29_機械へ書く_確認と書く", lambda: G.FocasWriteDialog(None, st(), lambda *a, **k: None, subtitle="RT-283,F 傾斜"), stepw(1))
snap("29_機械へ書く_結果", lambda: G.FocasWriteDialog(None, st(), lambda *a, **k: None), stepw(2))
snap("24_元に戻す_確認", lambda: G.FocasWriteDialog(None, st(), None, undo_only=True), stepw(1))
snap("30_プログラムを機械へ送る", lambda: G.FocasProgramSendDialog(None, st(), __import__("nd287_app.fanuc", fromlist=["x"]).nc_bytes("%\nO1234 (TEST)\nG04 X1.\nM30\n%\n"), None, machine="18号機"))


# --- 偽の機械につないだ後の姿（控えが済んだ②・書いた後の③・元に戻す）---
sys.path.insert(0, str(ROOT / "tests"))
import time as _tt
try:
    from fake_client import DirectClient
    from nd287_app import param_build as _PB, focas_ops as _FO
    _FO.set_estop_mode("released_only")
except Exception as _e:
    DirectClient = None


def _wait(d, timeout=40):
    t0 = _tt.monotonic()
    while _tt.monotonic() - t0 < timeout:
        app.processEvents()
        if not d._busy:
            app.processEvents(); return
        _tt.sleep(0.01)


def machine_run():
    if DirectClient is None or (ONLY and not any(o in "29_機械へ書く_つないだ後 24_元に戻す_つないだ後" for o in ONLY)):
        return
    work = Path(tempfile.mkdtemp(dir=_tmp))
    sett = st()
    sett.update(focas_host="127.0.0.1", focas_backup_dir=str(work / "控え"), focas_write_log_csv=str(work / "書込ログ.csv"),
                focas_registry_csv=str(work / "台帳.csv"), controller_master_csv=str(ROOT / "マスタ" / "制御装置マスタ.csv"))
    client = DirectClient({"alarms": [[100, 0, 0, "ﾊﾟﾗﾒｰﾀ書き込み可能です"]]})
    values = {"20": "4", "21": "1"}

    def plan_fn(raw, zero_scope="product", keep_motor=False, axis=None):
        return _PB.prepare(raw, values, axis=axis or 4, reference="", zero_params=("1850", "1851", "1852"), zero_scope=zero_scope)

    def mk(**kw):
        d = G.FocasWriteDialog(None, sett, plan_fn if not kw.get("undo_only") else None, client_factory=lambda s_: client, **kw)
        d._timer.setInterval(600000)
        d._warn = lambda *a: None; d._info = lambda *a: None
        d.show(); pump(); return d
    d = mk(subtitle="RT-283,F 傾斜")
    d.b_connect.click(); _wait(d); d.b_backup.click(); _wait(d); pump()
    def save(dlg, name):
        dlg.grab().save(str(OUT / f"{name}.png"))
        bars = [sa for sa in dlg.findChildren(QtWidgets.QScrollArea) if sa.horizontalScrollBar().isVisible()]
        tb = [t for t in dlg.findChildren(QtWidgets.QTableWidget) if t.isVisible() and t.horizontalScrollBar().isVisible()]
        vb = [sa for sa in dlg.findChildren(QtWidgets.QScrollArea) if sa.verticalScrollBar().isVisible()]
        for sa in vb:
            say(f"     縦の棒の持ち主: 中身 {sa.widget().size()} 見える {sa.viewport().size()} 中身の最低 {sa.widget().minimumSizeHint()} {sa.widget().layout().sizeHint() if sa.widget().layout() else ''}")
        say(f"{name}: {dlg.width()}x{dlg.height()} 外側の横の棒 {len(bars)} 縦の棒 {len(vb)} 表の横の棒 {len(tb)}")
    save(d, "29_機械へ書く_つないだ後_控えが済んだ②")
    d.b_write.click(); _wait(d); pump(); d.steps.setCurrentRow(2); pump(30)
    save(d, "29_機械へ書く_つないだ後_書いた後③")
    cw = d.stack.currentWidget()
    say(f"   ③の中身 hint {cw.sizeHint()} min {cw.minimumSizeHint()} 窓の最低 {d.minimumSizeHint()}")
    for ch in cw.findChildren(QtWidgets.QWidget):
        if ch.isVisibleTo(cw) and ch.minimumSizeHint().height() > 40:
            say(f"      {type(ch).__name__} {ch.objectName()} min高さ {ch.minimumSizeHint().height()} {getattr(ch,'text',lambda:'')()[:20] if hasattr(ch,'text') else ''}")
    d.steps.setCurrentRow(1); pump(); save(d, "29_機械へ書く_つないだ後_書いた後の②")
    d.close()
    u = mk(undo_only=True, auto_backup=True)
    u.b_connect.click(); _wait(u); u.b_backup.click(); _wait(u); pump(); u.steps.setCurrentRow(1); pump()
    save(u, "24_元に戻す_つないだ後②")
    u.close()


machine_run()


def prog_dialog():
    w = main_win()
    w.e_model.setText("RW-250R")
    d = G.ProgramDialog(w, w.settings, dict(rotary=True, include_division=True, include_repeat=False, wheel_pitch=10.0, wheel_start=0.0,
                                            wheel_end=360.0, worm_pitch=0.5, worm_range=5.0, worm_start=0.0, blocks=[], repeats=1,
                                            title="ND287 RW-250R", machine="260976K"))
    d._keep = w
    return d


def wizard():
    w = main_win()
    d = G.ParamWizardDialog(w, w.settings, model="RT-283,F", probe_machine=False)
    d._keep = w
    return d


snap("12_測定プログラムを作る", prog_dialog)
snap("12_測定プログラムを作る_送信の設定を開いた", prog_dialog, lambda d: d.send_fold.set_open(True))
snap("23_機械に入れる_かんたん作成", wizard)


def wizard_stages():
    """かんたん作成を ①探す → ②制御装置 → ③機械につないで送る（偽の機械）→ ④測定プログラム と進めて写す。場所は設定済み（畳まれる）。"""
    if DirectClient is None or (ONLY and not any(o in "23_かんたん作成_段" for o in ONLY)):
        return
    import shutil
    from test_wizard_machine_write import PRODUCT, HERE as TH
    work = Path(tempfile.mkdtemp(dir=_tmp))
    prod = work / "data"; prod.mkdir()
    (prod / "R50014984.prm").write_text(PRODUCT, encoding="cp932")
    basic = work / "BASIC"; basic.mkdir()
    shutil.copy(TH / "fixtures" / "focas_param_31i.DAT", basic / "F23BASIC.dat")
    sett = st()
    sett.update(param_product_dir=str(prod), param_basic_dir=str(basic), controller_master_csv=str(ROOT / "マスタ" / "制御装置マスタ.csv"),
                param_change_csv=str(work / "db.csv"), param_custom_index_csv=str(work / "idx.csv"), model_standard_csv=str(work / "型式の標準.csv"),
                motor_capacity_csv=str(TH / "fixtures" / "モーター容量_試験用.csv"), focas_host="127.0.0.1",
                focas_backup_dir=str(work / "控え"), focas_write_log_csv=str(work / "書込ログ.csv"), focas_registry_csv=str(work / "台帳.csv"))
    w = G.ParamWizardDialog(None, sett)
    w.warnings = []
    w.show(); pump()

    def shot(name):
        pump(12); w.grab().save(str(OUT / f"{name}.png"))
        bars = [sa for sa in w.findChildren(QtWidgets.QScrollArea) if sa.verticalScrollBar().isVisible() or sa.horizontalScrollBar().isVisible()]
        say(f"{name}: {w.width()}x{w.height()} 動かし棒 {len(bars)}か所")
    shot("23_かんたん作成_段1a_入れる前")
    w.e_seiban.setText("50014984"); w.search()
    for f in w._files:
        f["chk"].setChecked(True)
    w._update_candidates(); pump()
    shot("23_かんたん作成_段1b_探した後")
    i = next((k for k, (c, _a) in enumerate(w._cand) if str(c.unit) == "23"), None)
    if i is not None:
        w.cmb_ctrl.setCurrentIndex(w.cmb_ctrl.findData(i))
    pump(); w._on_next(); pump(); w._step = 2; w._apply_mode(); pump()
    shot("23_かんたん作成_段2_制御装置")
    client = DirectClient({"alarms": [[100, 0, 0, "ﾊﾟﾗﾒｰﾀ書き込み可能です"]]})
    values = {"20": "4", "21": "1"}

    def plan_fn(raw, zero_scope="product", keep_motor=False, axis=None):
        return _PB.prepare(raw, values, axis=axis or 4, reference="", zero_params=("1850", "1851", "1852"), zero_scope=zero_scope)
    try:
        w._step = 3
        w._open_writer(sett, plan_fn, dict(client_factory=lambda s_: client, subtitle="RT-283,F 傾斜"))
        w._apply_mode(); pump()
        d = w._writer
        d._timer.setInterval(600000); d._warn = lambda *a: None; d._info = lambda *a: None
        d.b_connect.click(); _wait(d); d.b_backup.click(); _wait(d); pump()
        w._tick_now(); pump(10); w._tick_now(); pump(10)          # 0.5秒ごとの帯の高さ合わせを2回回してから写す
        shot("23_かんたん作成_段3_機械につないで送る")
        w._step = 4; w._apply_mode(); pump()
        shot("23_かんたん作成_段4_測定プログラムを送る")
    except Exception as e:
        say(f"23 段3・4: 写せませんでした {type(e).__name__}: {e}")
    w.close()


wizard_stages()


def menu_shot():
    if ONLY and not any(o in "00_その他メニュー" for o in ONLY):
        return
    w = main_win()
    m = w.b_tools.menu()
    m.popup(QtCore.QPoint(50, 50)); pump(10)
    m.grab().save(str(OUT / "00_その他メニュー.png"))
    say(f"00_その他メニュー: {m.width()}x{m.height()}")
    m.hide(); w.close()


menu_shot()


def stage3():
    """第3段: 表の窓・小さな窓（共通の決まり: 欄は中身の幅・数の欄は短く）。使える窓だけ写し、開けない窓は結果.txt に書く。"""
    if ONLY and not any(o in "31_第3段" for o in ONLY):
        return
    from nd287_app import easy_edit_ui, kind_conditions_ui, model_overview_ui, param_history_ui, serial_suffix_ui, motor_capacity_ui, experiment_dialog
    from nd287_app import work_record_ui, tilt_center_ui, temp_motor_ui
    import nd287_app.gui as G2
    w = main_win(str(_bs))
    s = st()
    td = _tmp / "s3"; td.mkdir(exist_ok=True)
    try:                                              # 「今」を撮った時と同じ試験用データ（260976K.BS）を主画面に読み込む
        w.load_bs_file(str(ROOT / "tests" / "fixtures" / "260976K.bs")); pump(10)
    except Exception as e:
        say(f"データ読み込み: {type(e).__name__}: {e}")
    try:                                              # 登録のある型式を1つ（一時フォルダの写し。本物のマスタは書き換えない）
        import shutil, openpyxl
        xl = td / "kind.xlsx"; shutil.copy(ROOT / "マスタ" / "測定条件_種類別.xlsx", xl)
        wb = openpyxl.load_workbook(xl); ws = wb["回転"]
        ws.append(["RBS-250", "セミ・モーター", None, 144, 10, 1, 5, 0, 1, 1, 0, 360, None, None, None, None, None, None, None, "標準"])
        ws.append(["RBS-250", "フル・スケール付き", "RON255", None, 10, 1, 5, 0, 1, 1, 0, 360, None, None, None, None, None, None, None, "標準"])
        wb.save(xl); s["kind_conditions_xlsx"] = str(xl)
    except Exception as e:
        say(f"登録の用意: {type(e).__name__}: {e}")
    from nd287_app import nc_param as _ncp
    for _i in range(3):                                    # アプリ自身の書き方（cp932）で本物の作成ログを作る
        _ncp.append_log(str(td / "log.csv"), {"日時": f"2026-12-25 1{_i}:30", "型式": "RT-283,F", "種別": "傾斜", "モード": "かんたん", "モーター": "αiF8",
                                              "制御": "31i", "軸": "Z", "Seiban": f"5001498{_i}", "使用BASIC": "F23BASIC.dat",
                                              "出力ファイル": f"R5001498{_i}.prm", "反映": "機械へ書込", "件数": "2"})
    def _hist_root():
        r = td / "hist"
        if not r.exists():                            # 測定を保存した履歴を2件つくる（偽の機械から全パラメータを読む）
            r.mkdir()
            from nd287_app import param_history as H
            from tests.fake_client import DirectClient as DC
            st2 = dict(s); st2["focas_backup_dir"] = str(td / "bk")
            for k, serial in enumerate(("260976K", "260977K")):
                H.snapshot_success(st2, {"serial": serial, "model": "RW-250R", "seiban": "50014861", "unit": "23号機", "axis": "回転",
                                         "kind": "セミクロ", "judge": "合格", "file": f"{serial}.BS",
                                         "what": "測定を保存（回転・セミクロ・分割・再現性）。測定条件: ホイール10°刻み・ウォーム1°刻み・クランプなし・合格"},
                                   factory=lambda s_: DC(), hosts=["127.0.0.1"], port_open=lambda *a, **kw: True, root=r,
                                   expect_cnc_id="3C7B5D01-49C1F435-5E28C389-6592C486", now=_t.localtime(_t.time() - 3600 * k))
        return r

    def _condreg():
        d = G2.ConditionRegistryDialog(w)
        try:
            w.e_model.setText("RW-250R"); d.register_current()
        except Exception:
            pass
        return d

    def _analysis():
        d = G2.AnalysisDialog(w)
        d.e_cmp_model.setText("RW")
        d.show(); d.reload_compare(); _t.sleep(1.5); pump(40)
        return d
    def _cp(name):                                   # 本物のマスタの写しで開く（本物を書き換えない）
        import shutil
        dst = td / name
        shutil.copy(ROOT / "マスタ" / name, dst)
        return dst
    # データを入れた姿（0件の空ではなく、行が出る・切れない事を見る）
    rec = td / "rec.csv"
    import csv as _csv
    with open(rec, "w", newline="", encoding="cp932") as f:
        wr = _csv.writer(f)
        wr.writerow(["作業の記録"]); wr.writerow(["区分", "項目", "値"])
        for k in range(18):
            wr.writerow(["受注", f"項目{k}", "値の文が長い場合は折り返すか切れるかを見る。" * (1 + k % 3)])
    basic_dir = td / "BASIC"; basic_dir.mkdir(exist_ok=True)
    shutil.copy(ROOT / "tests" / "fixtures" / "focas_param_31i.DAT", basic_dir / "F23BASIC.dat")
    plog = _cp("パラメータ作成ログ.csv")
    items = {
        "51_データ入り_保存した作業の記録": lambda: work_record_ui.WorkRecordDialog(w, str(rec)),
        "51_データ入り_BASICから取り込み": lambda: G2.BasicScanDialog(w, str(basic_dir), str(_cp("制御装置マスタ.csv"))),
        "51_データ入り_パラメータを見る": lambda: G2.ParamViewerDialog(w, s, str(ROOT / "tests" / "fixtures" / "focas_param_31i.DAT")),
        "51_データ入り_作成ログ": lambda: G2.ParamLogDialog(w, str(plog)),
        "51_データ入り_測定条件の登録": lambda: _condreg(),
        "51_データ入り_一括作成": lambda: G2.BatchProgramDialog(w, s),
        "31_ばらつき_バッチ作成": lambda: G2.BatchProgramDialog(w, s),
        "32_FTPサーバー": lambda: G2.FtpServerDialog(w, s),
        "33_パラメータ作成_詳細": lambda: G2.ParamDialog(w, s),
        "34_制御装置マスタ": lambda: G2.ControllerMasterDialog(w, str(_cp("制御装置マスタ.csv"))),
        "35_モーター規則": lambda: G2.MotorRulesDialog(w, str(_cp("モーター規則.csv"))),
        "36_モーター容量": lambda: motor_capacity_ui.MotorCapacityDialog(w, path=str(_cp("モーター番号表.csv"))),
        "37_測定条件の登録": lambda: G2.ConditionRegistryDialog(w),
        "39_電源モード起動の実験": lambda: experiment_dialog.ExperimentDialog(w, dict(s)),
        "40_種類別の条件": lambda: kind_conditions_ui.KindConditionDialog(w, s, "RBS-250"),
        "41_型式ごとの登録": lambda: model_overview_ui.ModelOverviewDialog(w, s, "RBS-250"),
        "42_パラメータの履歴": lambda: param_history_ui.ParamHistoryDialog(w, s, hist_root=str(_hist_root()), bk_root=str(td)),
        "43_アラーム検索": lambda: G2.AlarmHelpDialog(w, s),
        "44_ピッチエラー補正": lambda: G2.PitchCorrectionDialog(w),
        "45_生データ": lambda: G2.RawDataDialog(w),
        "46_分析": lambda: _analysis(),
        "47_作成ログ": lambda: G2.ParamLogDialog(w, str(td / "log.csv")),
        "48_パラメータを見る": lambda: G2.ParamViewerDialog(w, s),
        "49_保存した作業の記録": lambda: work_record_ui.WorkRecordDialog(w, str(td / "rec.csv")),
        "50_BASICから取り込み": lambda: G2.BasicScanDialog(w, str(td), str(td / "m.csv")),
    }
    sel = [o for o in ONLY if o != "31_第3段"]
    ONLY.clear()
    for name, mk in items.items():
        if sel and not any(o in name for o in sel):
            continue
        snap(name, mk, (lambda d: (d.tbl.selectRow(0), d._on_select())) if name.startswith("42_") else None)
    w.close()


def flow_windows():
    """保存や測定の流れで開く窓を、アプリの入口と同じ呼び方で写す（機番の末尾・送っていないもの・片付け・仮モーター・製品を選ぶ・測らない軸）。"""
    if ONLY and not any(o in "35_流れの窓" for o in ONLY):
        return
    ONLY.clear()
    from nd287_app import shared_ui, prog_cleanup_ui, temp_motor_ui, product_pick_ui, axis_gate
    w = main_win()
    # 機番の末尾: 主画面の入口 _open_suffix_dialog をそのまま呼び、exec だけ写真に差し替える
    w.e_machine.setText("123456")
    orig = QtWidgets.QDialog.exec

    def grab_exec(self):
        self.show(); pump(); self.grab().save(str(OUT / "35_流れ_機番の末尾.png"))
        bars = [sa for sa in self.findChildren(QtWidgets.QAbstractScrollArea) if sa.horizontalScrollBar().isVisible()]
        say(f"35_流れ_機番の末尾: {self.width()}x{self.height()} 横の棒 {len(bars)} 表の幅 {self.picker.tbl.width()} 必要 {self.picker.tbl.horizontalHeader().length()}")
        return QtWidgets.QDialog.Rejected
    QtWidgets.QDialog.exec = grab_exec
    try:
        w._open_suffix_dialog(True)
    except Exception as e:
        say(f"機番の末尾: {type(e).__name__}: {e}")
    QtWidgets.QDialog.exec = orig
    def _pick():
        g = {"model": "RTV-231,AA", "two_axis": True, "fanuc": True, "seiban": "50014861", "seibans": ["50014861"], "count": 3, "files": {},
             "axes": [{"kind": "傾斜", "motor": "αiF8/3000-B", "system": "FANUC", "capacity": "40A", "voltage": "200V", "mode": "フル", "encoder": "HEIDENHAIN RCN8380", "gear": "1/90"},
                      {"kind": "回転", "motor": "αiF12/4000HV-B", "system": "FANUC", "capacity": "20A", "voltage": "400V", "mode": "セミ", "encoder": "", "gear": "1/180"}]}
        d = product_pick_ui.ProductPickDialog(w, folder="", query="RTV-231", auto=False)
        d.set_groups([g] * 6, {"n_files": 18, "n_index": 15741}, "RTV-231")
        return d
    items = {
        "35_流れ_送っていないもの": lambda: shared_ui.CarryDialog(w, st(), False),
        "35_流れ_片付け": lambda: prog_cleanup_ui.LeftoverDialog(w, [{"number": 1234, "comment": "ND287 RW-250R"}, {"number": 1235, "comment": "ND287 RT-283F"}], lambda *a: None),
        "35_流れ_仮モーター": lambda: temp_motor_ui.TempMotorDialog(w, __import__("nd287_app.temp_motor", fromlist=["x"]).load(), ["273"], names=["傾斜", "回転"]),
        "35_流れ_製品を選ぶ": lambda: _pick(),
        "35_流れ_測らない軸の確かめ": lambda: axis_gate.AxisGateDialog(w, {"state": "left_on", "left": ["X"], "enabled": ["X", "A"]}, which=(True, "X", "A")),
    }
    for name, mk in items.items():
        snap(name, mk)
    w.close()


flow_windows()
stage3()
(OUT / "結果.txt").write_text("\n".join(lines), encoding="utf-8")
import subprocess
subprocess.run(["git", "checkout", "--", "マスタ"], cwd=str(ROOT))      # 主画面を開くとマスタ（モーター番号表）を書き直すので、元に戻す
os._exit(0)
