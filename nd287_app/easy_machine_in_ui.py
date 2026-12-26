# -*- coding: utf-8 -*-
"""はじめてモード「機械に入れる」の画面（絵が主役・やさしい言葉）。決め方は easy_machine_in（Qt なし）。

画面の順: ① 伝票番号（製品）→ ② 号機（合う一覧から人が選ぶ）→ ③ つなぐ → ④ 決まったこと（機械を読んで軸を決める）
         → ⑤ 書く → 電源を入れ直す → 確かめる。どの制御装置かは製品が決まってから分かるので、つなぐのは号機が決まったあと。
号機は、合うものの一覧から人が選ぶ（アプリは決めない）。つながっている機械の号機が分かれば、一覧の先頭に ★ で出すだけ。
機械に書くのは、⑤ の「書けるか確かめる」「書く」を人が押したときだけ。それ以外は読むだけ（登録は手元のファイルに書く）。
かんたん作成の窓は、書く中身を作るためだけに、見えない形で使う（Planner）。
"""
import atexit
import threading
import time
import weakref
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from . import controllers, easy_art, easy_look, easy_photo, easy_machine_in as M, easy_machine_pages as MP, first_unit, focas_client, focas_find, focas_ops
from . import fssb as F
from . import temp_motor as TM
from . import wizard_programs as WP
from .easy_manual_ui import ManualPagesMixin
from .easy_switch_ui import SwitchMixin
from . import sent_programs

PAGES = ("order", "how", "kind", "drive", "motor", "unit", "connect", "decide", "switch", "write", "fssb", "power", "prog", "mparams", "mprog", "dprog")
STAGES = ("伝票番号", "号機", "つなぐ", "決まったこと", "書く", "プログラム")            # ふつうの順
STAGE_OF = {"order": "伝票番号", "how": "号機", "kind": "号機", "drive": "号機", "motor": "号機", "unit": "号機", "connect": "つなぐ", "decide": "決まったこと", "switch": "決まったこと",
            "write": "書く", "fssb": "書く", "power": "書く", "prog": "プログラム", "mparams": "書く", "mprog": "プログラム", "dprog": "プログラム"}
BACK = {"how": "order", "kind": "how", "drive": "how", "motor": "kind", "unit": "kind", "connect": "unit", "decide": "connect", "write": "decide", "mparams": "how", "mprog": "mparams", "dprog": "drive"}                 # ひとつ前
RED = "background:#FBE9E7; color:#B02A20; border:2px solid #D43A2F; border-radius:10px; padding:8px 12px; font-size:15px; font-weight:bold;"
AMBER = "background:#FFF3CF; color:#7A5200; border-radius:10px; padding:8px 12px; font-size:14px; font-weight:bold;"
GREY = "color:#475569; font-size:14px;"
GREENB = "background:#E3F4EA; color:#16864C; border-radius:10px; padding:8px 12px; font-size:15px; font-weight:bold;"


def _practice_on():
    """練習モードか（練習の機械を「いまつながっている機械」と言わない。2026-12-13 流れの写真）。"""
    try:
        from . import practice
        return bool(practice.active())
    except Exception:
        return False


from .easy_fit import FIT_QSS as _FIT_QSS


def easy_fit_qss():
    return _FIT_QSS


class _WrapLabel(QtWidgets.QLabel):
    """折り返す字の札。幅が決まったら、その幅で要る高さを確保する（黄色の枠の上下が欠けた 12-19）。"""

    def resizeEvent(self, e):                              # noqa: N802
        super().resizeEvent(e)
        if self.wordWrap() and self.width() > 0:
            h = self.heightForWidth(self.width())
            if h > 0 and self.minimumHeight() != h:
                self.setMinimumHeight(h)


def _drop_window(w):
    def go(*_a):
        try:
            w.close()
            w.deleteLater()
        except RuntimeError:                  # もう消えている
            pass
    return go


class PlanError(Exception):
    pass


class Planner:
    """かんたん作成の窓を、見えない形で使って、製品を探し、書く中身（plan_fn）を作る（cli_write.build_plan_fn と同じ入口）。"""

    def __init__(self, settings):
        from . import gui
        self.settings = settings
        self.w = gui.ParamWizardDialog(None, settings)
        self._pairs = {}                 # {(製品の場所か名前, 種別): 同じ型式のフル/セミの組（find_pair_rules の結果）}
        self.last_semi = []              # 直近の build で、セミクロを選んだ製品ごとの結果 [{"kind","applied","stop","basis"}]
        self.last_semi_note = ""

    def controllers(self):
        return self.w._controllers

    def master_path(self):
        return self.w._mpath

    def reload_controllers(self):
        self.w._controllers = controllers.load_controllers(self.w._mpath)
        return self.w._controllers

    def motor_table_path(self):
        """モーター番号表（根拠つきの容量の表）の場所。"""
        from pathlib import Path
        from .settings import app_dir
        p = self.settings.get("motor_table_csv", "マスタ/モーター番号表.csv") or "マスタ/モーター番号表.csv"
        return str(p if Path(p).is_absolute() else app_dir() / p)

    def motor_rules(self):
        """モーター末尾の規則（-D は -D駆動の号機だけ、など）。"""
        from pathlib import Path
        from . import motor_rules
        from .settings import app_dir
        p = self.settings.get("motor_rules_csv", "マスタ/モーター規則.csv")
        if p and not Path(p).is_absolute():
            p = str(app_dir() / p)
        return motor_rules.load_rules(p)

    def basic_path(self, unit):
        bd = self.w._abs_dir("param_basic_dir")
        return controllers.basic_file_for_unit(bd, unit) if bd else None

    def data_folder_seen(self):
        """製品データの置き場所（共有サーバーなど）が見えているか。見えないときは「無い」のではなく「見えない」（洗い出し A3）。"""
        try:
            from pathlib import Path
            pd = self.w._abs_dir("param_product_dir")
            return bool(pd) and Path(pd).is_dir()
        except Exception:
            return True

    def search(self, seiban):
        """見つかった FANUC の製品（種別ごとに1つ）。戻り値 [{"kind","cap","voltage","motor_id","model","motor","name","values"}]。"""
        w = self.w
        w.e_seiban.setText(str(seiban))
        w.search()
        return self._products()

    def search_model(self, model, cancel=None, progress=None):
        """型式で製品データ・特注パラ・登録(DB)を探した一覧（product_search。かんたん作成の「型式で探す」と同じ）。読むだけ。"""
        from . import product_search as PS
        a = self.w.product_pick_args(model)
        res = PS.search(a["folder"], model, index_path=a["index_path"], motor_caps=a["motor_caps"], loop=a["loop"],
                        cancel=cancel, progress=progress)
        if res is None:
            return None
        res = dict(res)
        res["groups"] = list(res["groups"]) + list(a["extra_rows"](model) or [])
        return res

    def standard(self, model):
        """型式の標準（かんたん作成と同じ）。戻り値 (標準の行 か None, 一覧の1行 か None)。"""
        from . import model_standard
        rec = model_standard.lookup(model, self.w.model_standard_path())
        return rec, self.w.standard_group(rec)

    def register_standard(self, g):
        from . import model_standard
        return model_standard.register(g, path=self.w.model_standard_path())

    def use_kinds(self, kinds):
        """つなぐ製品を種別で絞る（2軸の製品で、今回つなぐのは傾斜だけ・回転だけ）。kinds=None で全部にもどす。
        かんたん作成の製品のチェックを付け外しする（書く中身・号機の候補・軸の決め方がみな、このチェックに従う）。"""
        for f in self.w._files:
            if f.get("chk") is None:
                continue
            on = kinds is None or f.get("kind") in kinds
            if f.get("_all_on") is None:
                f["_all_on"] = f["chk"].isChecked()
            f["chk"].setChecked(bool(f["_all_on"]) and on)
        return self._products()

    def use_group(self, g):
        """一覧から選んだ1行を、伝票番号で探したときと同じ形で使う（かんたん作成の use_product_group）。"""
        self.w.use_product_group(g)
        return self._products()

    def _products(self):
        from . import wizard_probe
        w = self.w
        self._pairs = {}
        out = []
        # FANUC 以外（三菱 MELDAS など）の製品は、ここでは作れない。見つかったことは伝える（「見つからない」と言わない）
        self.other_systems = sorted({str((f.get("meta") or {}).get("system") or "") for f in w._files
                                     if (f.get("meta") or {}).get("system", "FANUC") != "FANUC"} - {""})
        for f in w._files:
            if not (f.get("chk") and f["chk"].isChecked()):
                continue
            m = f.get("meta") or {}
            out.append({"kind": f["kind"], "cap": m.get("capacity") or "", "voltage": m.get("voltage") or "",
                        "motor_id": wizard_probe.file_motor_id(f), "model": m.get("model") or "",
                        "motor": m.get("motor") or "", "motor_det": m.get("motor_det") or "", "motor_no": m.get("motor_no") or "", "dd": m.get("dd") or "", "name": f.get("name") or "", "values": f.get("values") or {},
                        "gear": M.file_gear(f), "path": f.get("path") or ""})                             # 2084/2085（軸の見当に使う。読むだけ）
        return out

    # ----- フルクロ → セミクロ（semi_convert。かんたん作成と同じ関数を呼ぶ。計算式も規則も、ここでは作り直さない）-----
    def _sel(self):
        return [f for f in self.w._files if f.get("chk") and f["chk"].isChecked()]

    @staticmethod
    def _pkey(f):
        return (f.get("path") or f.get("name") or "", f.get("kind") or "")

    def _apply_pairs(self, sel):
        for f in sel:
            hit = self._pairs.get(self._pkey(f))
            if hit:
                f["_semi_rules"] = hit           # かんたん作成の _on_semi_ref_done と同じ（見つかった組を第一の根拠にする）
            else:
                f.pop("_semi_rules", None)

    def _basic_raw(self, unit):
        from . import param_build
        bp = self.basic_path(unit) if unit else None
        if not bp:
            return ""
        try:
            return param_build.read_master(bp)
        except Exception:
            return ""

    def semi_options(self, unit="", axes=None):
        """選んだ製品ごと（products と同じ順）の、フルクロかどうかと変換の見込み。[{"kind","full","stop","basis"}]。
        unit と axes（軸の文字）が分かれば、その号機の BASIC と軸で判定する（分からなければ製品だけで見る）。
        1815 の見方・変換は、かんたん作成の _semi_convert_file そのまま。"""
        from . import gui
        w = self.w
        sel = self._sel()
        self._apply_pairs(sel)
        raw = self._basic_raw(unit)
        axes = list(axes or [])
        out = []
        for i, f in enumerate(sel):
            letter = axes[i] if i < len(axes) else None
            ax = gui.seiban_flow_axis(letter) if letter else (1 if raw else None)
            e = {"kind": f["kind"], "full": False, "stop": "", "basis": ""}
            try:
                r = w._semi_convert_file(f, raw, ax)
            except Exception as ex:
                r = None
                e["stop"] = str(ex)
            if r is not None and r["mode"] == "フル":
                e.update(full=True, stop=(r["stop"][0] if r["stop"] else ""), basis="" if r["stop"] else M.semi_basis(r))
            out.append(e)
        return out

    def find_pairs(self, idx):
        """製品 idx（products の順）と同じ型式のフル/セミの組を、製品の場所から探す（読むだけ。時間がかかるので別スレッドで）。
        かんたん作成の _start_semi_ref と同じ呼び方。戻り値は find_pair_rules の結果（無ければ None）。"""
        from . import semi_convert
        from .settings import app_dir
        w = self.w
        f = self._sel()[idx]
        pd = w._abs_dir("param_product_dir")
        if not pd or not Path(pd).is_dir():
            return None
        meta = dict(f.get("meta") or {})
        return semi_convert.find_pair_rules(
            pd, model=meta.get("model", ""), gear=meta.get("gear") or meta.get("gear_db", ""),
            motor_no=meta.get("motor_no", ""), kind=f["kind"], exclude_path=f.get("path", ""),
            loop_number=self.settings.get("closed_loop_number", "1815"),
            loop_bit=int(self.settings.get("closed_loop_bit", 1)),
            full_when=int(self.settings.get("closed_loop_full", 1)),
            index_path=str(app_dir() / "製品の型式索引.json"))

    def set_pairs(self, idx, hit):
        f = self._sel()[idx]
        if hit:
            self._pairs[self._pkey(f)] = hit
        else:
            self._pairs.pop(self._pkey(f), None)

    def plan_file_name(self, seiban, rows):
        """セミクロに変換した予定の名前（かんたん作成の「作成」と同じ付け方。SEMI が入る）。"""
        from . import gui, nc_param, seiban_flow
        sel = self._sel()
        if len(sel) >= 2:
            kinds = {"傾斜": "T", "回転": "R"}
            parts = [kinds.get(f["kind"], "") for f in sel]
            prefix = "".join(parts) if all(parts) and len(set(parts)) == len(parts) else "TR"
        else:
            prefix = seiban_flow.KIND_PREFIX.get(sel[0]["kind"], "T")
        axes = [(nc_param.axis_name(gui.seiban_flow_axis(r["axis"])), f["kind"]) for f, r in zip(sel, rows)]
        return gui.out_param_name(self.settings, prefix, seiban, model=self.w.e_model.text().strip(), axes=axes, semi=True)

    def _machine_job_with_semi(self, sel, semi):
        """かんたん作成の _machine_job（→ _gather）を、製品ごとのセミクロ選択つきで呼ぶ。
        _gather は「セミクロにするか」を1つしか持たないので、製品ごとの選択は _semi_convert_file の入口で振り分ける
        （選んでいない製品・変換できない製品は None を返す＝値を変えない。変換そのものは元の関数）。"""
        w = self.w
        self.last_semi = []
        chosen = [bool(semi[i]) if i < len(semi) else False for i in range(len(sel))]
        self._apply_pairs(sel)
        if not any(chosen):
            return w._machine_job()
        orig = w._semi_convert_file
        report = {}

        def conv(f, raw, axnum, vals=None):
            i = next((k for k, x in enumerate(sel) if x is f), -1)
            if i < 0 or not chosen[i]:
                return None
            r = orig(f, raw, axnum, vals)
            e = {"kind": f["kind"], "applied": False, "stop": "", "basis": ""}
            report[i] = e
            if r is None or r["mode"] != "フル":
                e["stop"] = "製品がフルクロと読めません（1815 が読めません）"
                return None
            if r["stop"]:
                e["stop"] = r["stop"][0]                   # 変換できない: 値は変えない
                return None
            done = [c for c in r.get("changes") or [] if not c.get("unapplied")]      # 変えた番号（切替の用意に使う）
            e.update(applied=True, basis=M.semi_basis(r), nums=[int(c["num"]) for c in done],
                     review=[int(c["num"]) for c in done if c.get("review")],
                     full={int(c["num"]): str(c.get("full") or "") for c in done})      # 製品のフルの値があるか
            return r
        w._semi_convert_file = conv
        w._semi_choice = lambda: True
        w._semi_pending = False
        try:
            return w._machine_job()
        finally:
            w.__dict__.pop("_semi_convert_file", None)
            w.__dict__.pop("_semi_choice", None)
            self.last_semi = [report[i] for i in sorted(report)]

    def candidates(self):
        """見つけた製品を載せられる号機（かんたん作成の候補と同じ計算: 容量・電圧（400V 品は 200V 機なら×2）・
        モーター末尾の規則 -D など。つながっている機械は見ない）。戻り値 {"units","assign","notes"}。"""
        from PySide6 import QtWidgets as W
        w = self.w
        mb = W.QMessageBox
        saved = {n: getattr(mb, n) for n in ("question", "warning", "information", "critical")}
        for n in saved:
            setattr(mb, n, staticmethod(lambda *a, **k: W.QMessageBox.Yes))
        try:
            w.cmb_motor.setCurrentIndex(w.cmb_motor.findData("product"))
            w._update_candidates()
        finally:
            for n, f in saved.items():
                setattr(mb, n, f)
        units, assign = [], {}
        for c, axes in w._cand:
            u = str(c.unit)
            if u not in assign:
                units.append(u)
                assign[u] = list(axes)
        import re

        def plain(n):                                      # 正規表現のまま出さない（^\s*(30|31)i → 30i・31i）
            return re.sub(r"\^\\s\*\(([\d|]+)\)i", lambda m: "・".join(x + "i" for x in m.group(1).split("|")) + " のみ", n)
        return {"units": units, "assign": assign, "notes": [plain(n) for n in getattr(w, "_used_rule_notes", []) or []]}

    def build(self, seiban, unit, rows, semi=(), soft=None, origin="off"):
        """決めた軸・モーターで、書く中身 plan_fn を作る。作れなければ PlanError（やさしい一文）。
        semi は製品ごと（products と同じ順）の「セミクロにする」。変換の順番は、かんたん作成の _gather のまま
        （セミクロ変換 → 作成時オプション → 仮モーターなら 2020 を外す → DGPR → prepare）。変換できない製品は、製品の値のまま。"""
        from PySide6 import QtWidgets as W
        w = self.w
        w.origin_mode = "on" if origin == "on" else "off"          # 原点確立（書く頁の選び）。OFF は 1005 の ZRN を 1 にして書く
        sel = [f for f in w._files if f.get("chk") and f["chk"].isChecked()]
        if len(sel) != len(rows) or not rows:
            raise PlanError("製品の数と、決めた軸の数が合いません")
        ctl = M.controller_of(w._controllers, unit)
        if ctl is None:
            raise PlanError(f"マスタに {unit}号機がありません")
        letters = [r["axis"] for r in rows]
        if any(not a for a in letters):
            raise PlanError("使う軸が決まっていません")
        miss = [a for a in letters if a not in ctl.caps or not ctl.caps[a]]
        if miss:
            raise PlanError(f"マスタの {unit}号機に {'・'.join(miss)}軸の容量がありません（上の赤い帯の「マスタを直す」を押してください）")
        temp = [r for r in rows if r["motor"] == "temp"]
        cmb_soft = getattr(w, "cmb_soft", None)              # 範囲（1320/1321）の選び。画面で選んだもの（初めは範囲なし）
        if cmb_soft is not None:
            j = cmb_soft.findData(soft or M.SOFT_DEFAULT)
            if j >= 0:
                cmb_soft.setCurrentIndex(j)
        w.cmb_motor.setCurrentIndex(w.cmb_motor.findData("temp" if temp else "product"))
        if len(rows) == 1 and temp:
            w.e_motor_id.setText(str(temp[0]["motor_id"]))
        if len(rows) == 2:
            w._motor_kind = {r["kind"]: r["motor"] for r in rows} if temp and len(temp) != 2 else {}
        said = []

        def say(*a, **k):
            said.append(str(a[2]) if len(a) > 2 else "")
            return W.QMessageBox.Yes
        mb = W.QMessageBox
        saved = {n: getattr(mb, n) for n in ("question", "warning", "information", "critical")}
        for n in saved:
            setattr(mb, n, staticmethod(say))
        try:
            w.e_seiban.setText(str(seiban))
            w._update_candidates()
            w._cand = [(ctl, letters)]
            w.cmb_ctrl.blockSignals(True)
            w.cmb_ctrl.clear()
            w.cmb_ctrl.addItem("x", 0)
            w.cmb_ctrl.setCurrentIndex(0)
            w.cmb_ctrl.blockSignals(False)
            w._on_ctrl_changed()
            job = self._machine_job_with_semi(sel, list(semi))
            if job is None:
                raise PlanError("書く中身を作れませんでした: " + "／".join(x for x in said if x)[:200])
            (_s, plan_fn), kw = job
            self.last_semi_note = kw.get("semi_note", "")
            return plan_fn
        finally:
            for n, f in saved.items():
                setattr(mb, n, f)


_LIVE_WORKERS = weakref.WeakSet()
LIMIT_SCALE = 1.0          # 裏の作業の時間切れの倍率（試験だけが小さくする）


def _wait_workers_at_exit():
    """終わるとき、まだ動いている裏の読み取りを待つ（動いたまま QThread が消えると「Destroyed while thread is still running」で落ちる。
    会社PCの試験の終わりに落ちる件の対策。Windows でしか起きず、作業場では再現しない＝効いたかは会社PCで確かめる）。"""
    for wk in list(_LIVE_WORKERS):
        try:
            if wk.isRunning():
                wk.wait(3000)
        except Exception:                                  # noqa: BLE001（もう片づいている）
            pass


atexit.register(_wait_workers_at_exit)


class _Worker(QtCore.QThread):
    done = QtCore.Signal(object)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        _LIVE_WORKERS.add(self)

    def run(self):
        try:
            res = self.fn()
        except Exception as e:
            res = {"__error__": getattr(e, "message", None) or str(e), "__exc__": e}
        self.done.emit(res)


WAIT_BLUE = "background:#E3EDFB; color:#1e3a8a; border-radius:10px; padding:8px 12px; font-size:14px; font-weight:bold;"


class _MsgLabel:
    """search_wait の表示を、はじめてモードの上の帯（_msg）に出す入れ物。"""

    def __init__(self, panel):
        self.p = panel

    def setText(self, text):
        try:
            self.p._msg(text, WAIT_BLUE)
        except (RuntimeError, AttributeError):
            pass


SELECTED_QSS = ("QPushButton{border:2px solid #16864C; background:#E8F6EE; color:#0E5A33; font-weight:bold;"
                " border-radius:8px; padding:4px 12px;}")


# 左の枠が幅400の決まった形になる頁（絵を大きく使う別の作りの頁は、今のまま）
LOOK_PAGES = ("order", "how", "kind", "motor", "unit", "connect", "decide", "write", "power", "prog")
LOOK_MACHINE_PAGES = ("connect", "write", "power")
LOOK_SUMMARY_PAGES = ("order", "how", "kind", "motor", "unit", "decide")


class _StageBar(QtWidgets.QWidget):
    """題の帯の「伝票番号 › 号機 › つなぐ …」。今の段は左右8pxの余白と丸みのある白い札（高さ22〜24。Fable 2026-12-24）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("stagebar")
        self._lay = QtWidgets.QHBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(6)
        self._names = []

    def set_stages(self, names, i):
        while self._lay.count():
            it = self._lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self._names = list(names)
        for k, n in enumerate(names):
            if k:
                sep = QtWidgets.QLabel("›")
                sep.setStyleSheet("color:#7F9BD8; font-size:14px; background:transparent;")
                self._lay.addWidget(sep)
            lb = QtWidgets.QLabel(n)
            if k == i:
                lb.setStyleSheet("background:#FFFFFF; color:#1F3F96; font-size:14px; font-weight:700; border-radius:11px; padding:1px 8px;")
                lb.setFixedHeight(23)
            else:
                lb.setStyleSheet("color:#D6E4FF; font-size:14px; background:transparent;")
            self._lay.addWidget(lb)
        self._lay.addStretch(1)

    def text(self):
        return " › ".join(self._names)


class MachineInPanel(ManualPagesMixin, SwitchMixin, QtWidgets.QWidget):
    """「機械に入れる」の画面一式。終わると finished(1) を出し、result() に結果を入れる。"""
    finished = QtCore.Signal(int)
    progress_sig = QtCore.Signal(str)
    page_changed = QtCore.Signal()      # 頁を描き直した（見せている側が上の「いまの様子」の帯を合わせる。帯の見張りはこの画面のあいだ止まっている）

    def __init__(self, env, parent=None):
        super().__init__(parent)
        self.setObjectName("mipanel")
        from .easy_mode import SvgView
        self.env = env
        self.settings = env["settings"]
        self.sync = bool(env.get("sync"))
        from .settings import app_dir
        self.factory = env.get("client_factory") or (
            lambda st: focas_client.make_client(st, log_path=str(app_dir() / "focas_helper.log")))
        self.port_open = env.get("port_open")
        self.planner = env.get("planner") or Planner(self.settings)
        if not env.get("planner"):          # この画面が作った見えない窓（親なし）は、画面が消えたら一緒に消す（頁の行き来のたびに残って増えていた。12-24 早回しで確認）
            self.destroyed.connect(_drop_window(self.planner.w))
        self.page = "order"
        self.known_units = []        # 入ったとき読んで分かった、つながっている機械の号機（一覧の先頭に ★ を付けるだけ）
        self.cand = {"units": [], "assign": {}, "notes": []}      # 製品に合う号機（マスタ＋モーターの規則）
        self.temp_on = False         # 人が「社内の仮モーターで回す」と言った（2026-12-13。「何で回しますか」の頁）
        self.product_said = False    # 人が「社内の号機 ＋ 製品のモーター」と言った（2026-12-24。機械の番号が違っても製品の番号を書く）
        self._stage2_wait = False    # モーター番号を書いた1段目のあと、電源を入れ直して、機械を読み直して2段目へ進む途中
        self._stage2 = False         # いま2段目（残りを書く）
        self.temp_by_kind = {}       # {種別: 選んだ仮モーター（TM.find の戻り。番号が分からないときは {}）}。無い種別は製品のモーター
        self._tm_items = None        # 仮モーターのリスト（モーター番号表から。初めて使うときに読む）
        self._tm_query = ""
        self._rd_unit = ""           # いま読んだ機械を確かめた号機
        self.rd = None               # つないで読んだもの
        self.idn = {"units": [], "unit": "", "how": "無し", "unknown": True}
        self.unit = ""
        self.products, self.rows, self.job, self.seiban = [], [], None, ""
        self.semi = []               # 製品ごと（products と同じ順）の「セミクロにする」。毎回「製品どおり」から（伝票番号を探すたびに戻す）
        self.semi_opts = []          # 製品ごとの {"kind","full","stop","basis"}（フルクロの製品だけ選べる）
        self._forced_kind = {}       # 検出器の選びから入れた種類（軸ごと。同じものを何度も入れない）
        self.semi_report = []        # 書く中身を作ったときの、セミクロを選んだ製品ごとの結果
        self._semi_busy = False      # 同じ型式のフル/セミの組を探している最中
        self._semi_searched = set()
        self._semi_forced = set()    # 連続測定で「セミクロにする」を初めから選んだ製品（人が選び直したあとは、もう押し付けない）
        self.trial_ok = False
        self._job_error = ""
        self.soft = M.SOFT_DEFAULT    # 範囲（1320/1321）の選び。初めは「範囲なし」（2026-12-12 29号機で客先の範囲を書いて測れなくなった）
        self.job_full = None          # 作った書く一覧（全部）。self.job は、外した項目を抜いたもの
        self._fssb_pick = {}          # フルクロ: 軸番号 → 別置の口
        self.excluded = None          # 外した項目 {(番号, ラベル)}。None は「まだ初めの選びを当てていない」
        self.varying = {}             # {ラベル: 同じ型式で値が 2 通り以上ある番号の集まり}
        self.vary_count = {}          # {ラベル: 数えた製品データの本数}
        self.meas = {}                # {種別: (測る範囲の始め, 終わり)}（登録から。無ければ入れない）
        self.names = {}               # {ラベル: {番号: 名前}}（製品データの名前の欄）
        self._bk, self._bk_key = None, None    # 機械の控え（範囲の選びを替えたとき、取り直さない）
        self._writing = False
        self._busy = False
        self._workers = []
        self._abandoned = []          # 時間切れで見切った裏の糸（終わるまで持っておく。結果は捨てる）
        self._clients = []            # 裏の糸が開いた機械との通信（時間切れのとき止める）
        self._busy_what, self._busy_since = "", 0.0
        self._phase = 0
        self.power_needed, self.ref_axes, self.cycled = False, [], False
        self._outcome = {}
        self._checked = None
        self._k = 1.0                          # 画面が大きいときの文字の倍率
        self.params_skipped = False           # パラメータは書かない（プログラムだけ送る）
        self._skip_for_full = False           # 書かないがフルクロ: 「決まったこと」のあと FSSB の頁へ
        self.prog_plan, self.prog_rd = None, None
        self.prog_results, self.prog_sent = {}, False
        self.prog_select = None
        self._prog_tilt, self._prog_choice = None, None
        self.measure_tilt = None              # 2軸の製品で、今回測るのは傾斜か（True）回転か（False）。初めはどちらでもない（2026-12-12）
        self._prog_error = ""
        self._prog_checks = {}
        self._sw_init()
        self._build(SvgView)
        self.progress_sig.connect(self._on_progress)
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    # ---------------------------------------------------------------- 組み立て
    def _build(self, SvgView):
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)
        self.lbl_stage = _StageBar()                         # 「伝票番号 › 号機 › つなぐ …」は、右の枠の題の帯の中へ（縦を詰める。2026-12-24 設計）
        self.badge = QtWidgets.QLabel("")                    # 壊れる注意が出ている間、ずっと見える小さい赤い札
        self.badge.setStyleSheet("background:#DC2626; color:white; border-radius:8px; padding:2px 10px; font-weight:bold; font-size:13px;")
        self.badge.setVisible(False)
        root.addWidget(self.badge, 0, QtCore.Qt.AlignLeft)
        self.bands = QtWidgets.QVBoxLayout()
        self.bands.setSpacing(6)
        root.addLayout(self.bands)
        body = QtWidgets.QHBoxLayout()
        body.setSpacing(18)
        self.art = SvgView()
        self.art.setMinimumSize(260, 200)
        frame = QtWidgets.QFrame()
        frame.setObjectName("art")
        fl = QtWidgets.QVBoxLayout(frame)
        fl.setContentsMargins(1, 8, 1, 1)
        fl.setSpacing(4)
        self.tag = easy_look.art_tag(False)
        tag_row = QtWidgets.QHBoxLayout()
        tag_row.setContentsMargins(10, 0, 10, 0)
        tag_row.addWidget(self.tag)
        tag_row.addStretch(1)
        fl.addLayout(tag_row)
        art_row = QtWidgets.QVBoxLayout()
        art_row.setContentsMargins(10, 0, 10, 8)
        art_row.addWidget(self.art)
        fl.addLayout(art_row, 1)
        self.decided = easy_look.Summary()
        self.decided.setContentsMargins(10, 0, 10, 8)
        fl.addWidget(self.decided)
        self.lbl_cap = QtWidgets.QLabel("")                  # 絵の下の紺の帯（機械をさわる頁の一言）
        self.lbl_cap.setAlignment(QtCore.Qt.AlignCenter)
        self.lbl_cap.setWordWrap(True)
        self.lbl_cap.setStyleSheet("background:#1F3F96; color:#FFFFFF; font-size:17px; font-weight:700; padding:9px 12px;"
                                   " border-bottom-left-radius:9px; border-bottom-right-radius:9px;")
        self.lbl_cap.setVisible(False)
        fl.addWidget(self.lbl_cap)
        body.addWidget(frame, 5)
        self._body, self._art_frame = body, frame
        right_w = QtWidgets.QWidget()
        self.right_w = right_w
        right_w.setMinimumWidth(470)
        outer = QtWidgets.QVBoxLayout(right_w)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QtWidgets.QFrame()                    # 白い札にまとめて、上下まん中に置く
        card.setObjectName("rightcard")
        outer.addWidget(card, 1)
        cv = QtWidgets.QVBoxLayout(card)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(0)
        hdr = QtWidgets.QFrame()                            # 枠の題の帯（高さ32・青）。段の名前と頁の番号
        hdr.setObjectName("cardhead")
        hdr.setFixedHeight(32)
        hdr.setStyleSheet("QFrame#cardhead{background:#1F3F96; border-top-left-radius:9px; border-top-right-radius:9px; border:0;}")
        hh = QtWidgets.QHBoxLayout(hdr)
        hh.setContentsMargins(12, 0, 12, 0)
        hh.addWidget(self.lbl_stage, 1)
        self.lbl_pageno = QtWidgets.QLabel("")              # 頁の番号（口で伝えられる。2026-12-15）
        self.lbl_pageno.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        self.lbl_pageno.setStyleSheet("color:#D6E4FF; font-size:13px; background:transparent;")
        hh.addWidget(self.lbl_pageno, 0)
        cv.addWidget(hdr)
        self._card_head = hdr
        cbody = QtWidgets.QWidget()
        cbody.setObjectName("cbody")
        cbody.setStyleSheet("QWidget#cbody{background:transparent;}")
        cv.addWidget(cbody, 1)
        right = QtWidgets.QVBoxLayout(cbody)
        right.setContentsMargins(22, 12, 22, 14)
        right.setSpacing(6)
        self.lbl_title = QtWidgets.QLabel("")
        self.lbl_title.setObjectName("title")
        self.lbl_title.setWordWrap(True)
        right.addWidget(self.lbl_title)
        self.lbl_text = QtWidgets.QLabel("")
        self.lbl_text.setObjectName("line")
        self.lbl_text.setWordWrap(True)
        right.addWidget(self.lbl_text)
        self.extra = QtWidgets.QVBoxLayout()
        self.extra.setSpacing(8)
        right.addLayout(self.extra)
        self.lbl_msg = QtWidgets.QLabel("")
        self.lbl_msg.setWordWrap(True)
        self.lbl_msg.setVisible(False)
        right.addWidget(self.lbl_msg)
        right.addStretch(1)                                  # 枠が縦に広がっても、中の文の間をあけない（上に詰める）
        right_sc = QtWidgets.QScrollArea()           # 右の札が窓より高くても、中の文を潰さない（足りない分は縦に動かす）
        right_sc.setWidgetResizable(True)
        right_sc.setFrameShape(QtWidgets.QFrame.NoFrame)
        right_sc.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        right_sc.setStyleSheet("QScrollArea{background:transparent;} QScrollArea > QWidget > QWidget{background:transparent;}")
        right_sc.setWidget(right_w)
        self.right_scroll = right_sc
        body.addWidget(right_sc, 6)
        root.addLayout(body, 1)
        foot = QtWidgets.QHBoxLayout()
        self.foot_lay = foot                               # はじめてモードの窓に埋め込む時、ここの「ひとつ前・次へ」を窓の下のボタンの段へ移す（1段にする。2026-12-24）
        self.b_prev = QtWidgets.QPushButton("◀ ひとつ前")
        self.b_prev.setObjectName("back")
        self.b_prev.clicked.connect(self._prev)
        foot.addWidget(self.b_prev)
        self.lbl_prog = QtWidgets.QLabel("")
        self.lbl_prog.setStyleSheet(GREY)
        foot.addWidget(self.lbl_prog, 1)
        self.b_main = QtWidgets.QPushButton("次へ ▶")
        self.b_main.setObjectName("next")
        self.b_main.clicked.connect(self._main)
        foot.addWidget(self.b_main)
        root.addLayout(foot)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._frame_width()
        k = round(max(1.0, min(1.4, min(self.width() / 950.0, self.height() / 540.0))), 2)
        if k != self._k:
            self._k = k
            if self.rd is not None or self.products:
                self._render()

    def _clear(self, lay):
        while lay.count():
            it = lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
            elif it.layout() is not None:
                self._clear(it.layout())

    def _btn(self, text, slot, style="act"):
        b = QtWidgets.QPushButton(text)
        b.setObjectName(style)
        b.setCursor(QtCore.Qt.PointingHandCursor)
        b.clicked.connect(lambda _c=False: slot())
        if style == "act":
            b.setMinimumWidth(220)
        self.extra.addWidget(b, 0, QtCore.Qt.AlignLeft)        # ボタンは中身の幅（全幅に伸ばさない。2026-12-26 の絵）
        from .easy_fit import fit_text
        fit_text(b)                                    # 幅の広い字体でも字が切れない（2026-12-24）
        return b

    def _btn_row(self, items):
        """静かなボタンを横1行に並べる（[(文字, 動き, 書式)]）。縦を使わない。"""
        box = QtWidgets.QWidget()
        box.setObjectName("btnrow")
        box.setStyleSheet("QWidget#btnrow{background:transparent;}")
        h = QtWidgets.QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        from .easy_fit import fit_text
        for text, slot, style in items:
            b = QtWidgets.QPushButton(text)
            b.setObjectName(style)
            b.setCursor(QtCore.Qt.PointingHandCursor)
            b.clicked.connect(lambda _c=False, f=slot: f())
            h.addWidget(b)
            fit_text(b)
        h.addStretch(1)
        self.extra.addWidget(box)

    WAIT_STYLE = ("color:#5A3B00; background:#FFF1C9; border:2px solid #E0A800; border-radius:8px;"
                  " padding:12px; font-size:22px; font-weight:bold;")

    def _wait_box(self, text):
        """待ってもらう間の大きい札（2026-12-12 利用者: 読み込み中は大きい字で「お待ちください」）。
        何を読んでいるかと進み具合（控え 12/167 など）を、下の小さい字ではなく、ここに出す。"""
        lb = self._lab("", self.WAIT_STYLE)
        lb.setAlignment(QtCore.Qt.AlignCenter)
        self._wait_head = "お待ちください\n" + text
        self._wait_lab = lb
        self._wait_update()
        for ms in (30, 200):                           # 画面の下にはみ出さないよう、札が見える所まで送る（2026-12-12 半分しか見えなかった）
            QtCore.QTimer.singleShot(ms, lambda w_=lb: self._show_widget(w_))
        return lb

    def _show_widget(self, w):
        try:
            self.right_w.layout().activate()
            self.right_scroll.ensureWidgetVisible(w, 0, 20)
        except (RuntimeError, AttributeError):
            pass

    def _wait_update(self):
        lb = getattr(self, "_wait_lab", None)
        if lb is None:
            return
        prog = str(getattr(self, "_wait_prog", "") or "").split(" //")[0].strip()      # 「控え 12/167 //CNC_MEM/…」の前だけ
        try:
            lb.setText(self._wait_head + (f"\n{prog}" if prog else ""))
        except RuntimeError:
            self._wait_lab = None                      # 画面が描き直されて、札はもう無い

    def _lab(self, text, style="", lay=None):
        lb = _WrapLabel(text)
        lb.setWordWrap(True)
        if style:
            lb.setStyleSheet(style)
        (lay or self.extra).addWidget(lb)
        return lb

    # ---------------------------------------------------------------- 裏で動かす
    def _new_client(self, tag=""):
        """裏の糸が機械と話すための通信を作る。時間切れで止められるように覚えておく。"""
        c = self.factory(self.settings)
        self._clients = [x for x in self._clients if getattr(x[1], "alive", True)][-20:]
        self._clients.append((tag, c))
        return c

    def _abort_clients(self, only=None):
        """機械の返事を待ったままの通信を止める（呼び出し中の命令は失敗で戻る。これ以降その通信は何も送らない）。"""
        keep = []
        for tag, c in self._clients:
            if only is not None and tag != only:
                keep.append((tag, c))
                continue
            try:
                getattr(c, "abort", lambda: None)()
            except Exception:                                # noqa: BLE001
                pass
        self._clients = keep

    def _spawn(self, fn, cb, limit=0, what=""):
        """裏で動かす。limit（秒）を決めた物は、それを過ぎても返事が無ければ、機械との通信を止めて、失敗として cb に渡す
        （押した画面が「書いています」のまま戻らなくならないように。2026-12-25 27号機）。what は、押されて断るとき・描き直しのとき画面に出す文。"""
        if self.sync:                                  # 試験用: 同じ場所で動かす（失敗は、裏で動かすときと同じ形で渡す）
            try:
                res = fn()
            except Exception as e:
                res = {"__error__": getattr(e, "message", None) or str(e), "__exc__": e}
            cb(res)
            return
        wk = _Worker(fn)
        self._workers.append(wk)
        if what:
            self._busy_what, self._busy_since = what, time.time()
        tm = None
        if limit:
            tm = QtCore.QTimer(self)
            tm.setSingleShot(True)

            def fire(w=wk, t=tm):
                if w not in self._workers:
                    return
                self._workers.remove(w)
                self._abandoned.append(w)
                self._busy_what = ""
                self._abort_clients()
                self._worker_cb(cb, {"__error__": f"機械から {int(limit)} 秒たっても返事がありません（制御装置の電源・LAN・画面の状態を確かめてください）。"
                                                  "制御装置の電源を切らなくても、もう一度押せます", "__timeout__": True})
            tm.timeout.connect(fire)
            tm.start(max(1, int(limit * 1000 * LIMIT_SCALE)))
        wk.done.connect(lambda res, w=wk, t=tm: self._worker_done(w, cb, res, t))
        wk.start()

    def _worker_cb(self, cb, res):
        try:
            cb(res)
        except RuntimeError as e:                          # 読み終わる前に画面を閉じた（落ちた記録 17:43〜17:45）: 片づけ済みの部品には触らない
            if "already deleted" not in str(e):
                raise
        except Exception as e:                             # noqa: BLE001（終わりの処理が失敗しても、押せない・黙ったままにしない）
            self._busy = self._writing = False
            self._busy_what = ""
            try:
                self._render()
                self._msg("画面の処理で失敗しました（もう一度押せます）: " + str(e), RED)
            except RuntimeError:
                pass

    def _worker_done(self, wk, cb, res, tm=None):
        if tm is not None:
            tm.stop()
        if wk in self._abandoned:                          # 時間切れで見切った糸が、あとで終わった: 結果は使わない
            self._abandoned.remove(wk)
            return
        if wk in self._workers:
            self._workers.remove(wk)
        self._busy_what = ""
        self._worker_cb(cb, res)

    def _busy_say(self):
        """押したのに、まだ前の操作が終わっていない。黙らずに、何をしているかと経過を出す（動かす物は無い）。
        裏の糸がもう居ないのに印だけ残っているときは、印を下ろして、もう一度押せるようにする。"""
        if not self.sync and not self._workers:
            self._busy = self._writing = False
            self._busy_what = ""
            self._render()
            self._msg("前の操作は終わっていました。もう一度押してください。", AMBER)
            return
        what = self._busy_what or "機械とやり取りしている"
        secs = int(time.time() - self._busy_since) if self._busy_since else 0
        self._msg(f"いま{what}最中です（{secs} 秒）。終わるまで待ってください。", AMBER)

    def _on_progress(self, text):
        if text.startswith("seiban:"):                     # 伝票番号でさがす途中（search_wait の文に流す）
            try:
                g, wh, d, t = text[7:].split("\t")
                if int(g) == getattr(self, "_sb_gen", -1) and getattr(self, "_sb_wait", None) is not None:
                    self._sb_wait.set_progress(where=wh, done=int(d), total=int(t))
            except (ValueError, RuntimeError):
                pass
            return
        if text.startswith("kata:"):                   # 型式でさがす途中: 札の上の帯と棒に出す（下の小さい字だけだと固まったように見える）
            self._kata_prog_text = text[5:]
            self._kata_prog_update()
            return
        self.lbl_prog.setText(text)
        self._wait_prog = text
        self._wait_update()

    def _kata_prog_update(self):
        from . import product_search as PS
        try:
            lab, bar = getattr(self, "_kata_lab", None), getattr(self, "_kata_bar", None)
            if lab is not None and getattr(self, "_kata_prog_text", ""):
                lab.setText(self._kata_prog_text)
            if bar is not None:
                on = bool(PS.STATE["busy"] and PS.STATE["total"])
                bar.setVisible(on)
                if on:
                    bar.setMaximum(PS.STATE["total"])
                    bar.setValue(PS.STATE["done"])
        except RuntimeError:
            pass                                       # 画面が描き直されて、帯はもう無い

    # ---------------------------------------------------------------- 外から使うもの
    @property
    def _writer(self):
        return self if self._writing else None

    def _close_writer(self, force=False):
        self.lbl_prog.setText("書いている最中です。終わるまで待ってください")
        return False

    def start(self):
        """「何で回しますか」から始める（how_first。2026-12-14 ゆうさん）。伝票番号は、その答えに合わせて要る物だけ出す。
        すでにつながっている機械があれば、こっそり読んで（読むだけ）、号機の一覧の ★ にだけ使う。
        env["switch"]（前もって用意した値がある）なら、切替の頁から始める。"""
        if self.env.get("switch") and self._sw_start():
            return
        pre0 = self.env.get("preset") or {}
        self._how_first_on = bool(self.env.get("how_first")) and not (pre0.get("query") or pre0.get("no_data") is not None)
        self._go(MP.first(self._how_first_on))
        if not self.sync:                                 # 型式でさがすための索引を、裏で作っておく（読むだけ。初回は数分）
            try:
                from . import product_search as PS
                a = self.planner.w.product_pick_args("")
                PS.warm(a["folder"], a["index_path"])
            except Exception:
                pass
        self._spawn(lambda: M.read_machine(self.settings, self.factory, port_open=self.port_open), self._on_probe)
        pre = self.env.get("preset") or {}
        if pre.get("no_data") is not None:               # 製品データなしで進んでいた所へもどる
            try:
                self.kata_query = str(pre.get("model") or "")
                if getattr(self, "e_kata", None) is not None:
                    self.e_kata.setText(self.kata_query)
                self._no_data_go(bool(pre["no_data"]))
            except Exception:
                pass
        elif pre.get("query"):                              # 2軸のもう片方を測る: 同じ伝票番号（型式）と、測る方を初めから入れる
            try:
                self.e_seiban.setText(str(pre["query"]))
                self._search()

                def after_search():
                    if pre.get("how") in ("unit", "temp", "drive", "other"):     # 前に「何で回しますか」で選んだ物（_search で言い直しになるので入れ直す）
                        self._how_pre, self._how_touched = pre["how"], True
                    if pre.get("measure_tilt") is not None and self.two_axis():
                        self._measure_pick(bool(pre["measure_tilt"]))
                        if pre.get("connect_both"):             # 「両方つなぐ（2軸）」を選んでいた: もどっても残す（2026-12-13 写真 No.018）
                            self._connect_pick(True)
                    if self.env.get("rz_skip") and self.products:
                        self._rz_skip_pages()
                        return
                    # 「測り方を決める」からもどった: 選びは残っているので、同じ頁を2回通らせない（種類の頁へもどる）
                    if (self.env.get("from_cond") and getattr(self, "_how_touched", False) and self.page == "order" and self.products
                            and not (self.two_axis() and self.measure_tilt is None) and not self._semi_busy):
                        self._how_choose(getattr(self, "_how_pre", "unit"))
                if self.products or self.sync:
                    after_search()
                else:
                    # 本物の画面は裏で探す（数秒）。見つかる前にここを通ると、伝票番号の頁で止まり、
                    # 「次へ」で「何で回しますか」をもう一度聞いていた（2026-12-25）。見つかってから続きをする
                    self._preset_after = (str(pre["query"]).strip(), after_search)
            except Exception:
                pass

    def result(self):
        out = {"handoff": True, "cycled": bool(self.cycled), "model": self.env.get("model", ""),
               "unit": self.unit, "program_manual": not self.prog_sent, "panel": True,
               "semi_written": any(self.semi_on(i) for i in range(len(self.products))),       # 連続測定: 実際にセミクロの値で書いたか
               "has_full_product": any(o.get("full") for o in self.semi_opts)}
        if self.switch:                                       # 用意した値での切替
            to = self.switch["to"]
            out.update(switch_to=to, switch_done=bool(self.switch_done), has_full_product=True,
                       semi_written=bool(self.switch_done and to == "semi"))
        try:                                                  # 書く前の控えの場所（測り終えたあと、バックラッシ補正の元の値を読む）
            if self._bk and self._bk.get("folder"):
                out["backup_folder"] = str(self._bk["folder"])
        except Exception:
            pass
        if self.seiban:
            out["seiban"] = str(self.seiban)
        if getattr(self, "_how_touched", False):            # 2軸の2回目（_how_first_on でない）も、引き継いだ答えを返す
            out["how_choice"] = getattr(self, "_how_pre", "")
        out["offline_manual"] = bool(getattr(self, "_manual_mode", False))      # 「つながない（機械にもう入っている・客先の制御装置…）」の道で来た
        if getattr(self, "_dp_area", ""):
            out["drive_area"], out["drive_program"] = self._dp_area, int(getattr(self, "_dp_program", 0) or 0)
        out["params_written"] = bool(self._outcome.get("state") == "done" and self.job is not None and not self.params_skipped)   # 書いて読み戻しまで済んだ（1850〜1852 は 0 で書いた＝補正の確かめの頁は要らない）
        out["manual_orig"] = {int(k): v for k, v in (getattr(self, "_mp_orig", None) or {}).items() if v}   # 手で 0 にする前に書き写した補正の元の値（あとしまつで打ち直す）
        out["kinds"] = [str(p.get("kind") or "") for p in (getattr(self, "products_all", None) or self.products or [])]   # 製品としての種別（1軸だけつないでも2軸の製品と覚える）
        try:
            out["query"] = self.e_seiban.text().strip() or str(self.seiban or "")       # 2軸のもう片方を測るとき、同じものを入れ直す（型式でさがして選んだときは、見つかった伝票番号）
        except (AttributeError, RuntimeError):
            out["query"] = self.seiban or ""
        if self.two_axis() and self.measure_tilt is not None:   # 2軸: 今回測る方（測り方の回転／傾斜を、これに合わせる）
            out["measure_kind"] = "傾斜" if self.measure_tilt else "回転"
            out["connect_both"] = bool(self.connect_both)
        try:                                                  # 機番の末尾（I=仮モーター）を、通常画面と同じに決めるため
            out["motor_temp"] = (any(r.get("motor") == "temp" and not r.get("motor_unread") for r in (self.rows or []))
                                 or bool(self.temp_on and any(m is not None for m in (self.motors() or []))))
            out["temp_motors"] = self.temp_line()
        except Exception:
            out["motor_temp"] = False
        try:                                                  # アプリが決めた軸（種別, 軸の文字）。はじめてモードの「原点にもどす」と上の帯が、そのまま出す
            out["axes"] = [(str(r.get("kind") or ""), str(r.get("axis") or "")) for r in (self.rows or []) if r.get("axis")]
            out["ref_axes"] = [a for a in (self.ref_axes or []) if a]
            out["ref_needed"] = bool(self.ref_axes)             # 書いた結果として、原点の決め直しが要る（APZ が変わる／DS0300 が出た）
        except Exception:
            pass
        try:                                                  # 保存するCSVの後ろに残す記録（伝票・製品・何で回したか・読んだ値・書いたパラメータ・プログラム）
            from . import work_record
            out["record"] = work_record.machine_in_rows(self)
        except Exception:
            out["record"] = []
        if self.prog_sent and self.prog_plan and not self.prog_plan.get("carto"):   # 送ったプログラムに合わせて、測定の画面の型式・測り方を入れる
            out["program_handoff"] = WP.handoff(self._masters(), self._model(), self.prog_plan)
        return out

    def reject(self):
        self._timer.stop()
        for wk in list(self._workers):
            try:
                wk.wait(2000)
            except Exception:
                pass

    def stages(self):
        return STAGES

    def stage_index(self):
        return self.stages().index(STAGE_OF[self.page])

    # ---------------------------------------------------------------- 画面の切り替え
    def _go(self, page):
        if page == "connect":
            self._skip_for_full = False
        self.page = page
        self._render()

    def _prev(self):
        if self._busy or self._writing:
            return self._busy_say()
        if self.page == "power":
            return
        if self.switch and self.page in ("switch", "write"):    # 切替の道: 書く頁のひとつ前は、切替の頁
            if self.page == "write":
                self._go(MP.first(False, switch=True))
            return
        if self.page == "prog":                      # パラメータを書いたあとは、もどれない（書き終わっている）
            if self.params_skipped and not self.prog_sent:
                self.params_skipped = False
                self._go("connect")
            return
        if self.page == "fssb" and (self.job or {}).get("fssb_skip"):      # 書かない道: 書く頁は通っていない
            self.job, self.job_full, self._job_error = None, None, ""
            self._go("decide")
            return
        back = BACK.get(self.page)
        if getattr(self, "_how_first_on", False):               # 先に聞く流れ: 「何で回しますか」は伝票番号の前
            if self.page == "how":
                return
            if self.page == "order":
                self._go("how")
                return
        if self.page == "mprog" and getattr(self, "_mp_from", "") in ("drive", "how"):
            back = "drive" if self._mp_from == "drive" else "how"
        if self.page == "unit" and self.temp_on:        # 仮モーターを選んでから来た: ひとつ前は、仮モーターを選ぶ頁
            back = "motor"
        if back == "kind" and not (self.env.get("set_kind") and self.env.get("chosen_kind_fn")):
            back = "how"
        if back == "how" and getattr(self, "_how_first_on", False):
            back = "order"
        if back:
            self._go(back)

    def _main(self):
        if self._busy or self._writing:
            return self._busy_say()
        if self.page == "order":
            if self._semi_busy or (self.two_axis() and self.measure_tilt is None):   # 2軸は、測る方を選んでから
                return
            self._after_order()
        elif self.page == "how":
            if getattr(self, "_how_first_on", False) and not self.products:
                self._how_touched = True                         # 先に答えた。伝票番号（製品）が決まったら、その答えで先へ進む
                self._go("order")
                return
            self._how_choose(getattr(self, "_how_pre", "unit"))
        elif self.page == "kind":
            if self._semi_busy or self._kind_missing():
                return
            self._go(MP.after("kind", temp=self.temp_on))
        elif self.page == "motor":
            if not self._motor_ready():
                return
            for m in self.temp_by_kind.values():           # 選んだ仮モーターを覚える（次はリストの先頭の段）
                if m:
                    TM.remember(self.settings, m.get("no"))
            try:
                save = self.env.get("save_settings")
                if save:
                    save()
            except Exception:
                pass
            if self.unit and self.unit not in self.cand["units"]:
                self.unit = ""
                self.rd, self._rd_unit = None, ""
            self._go(MP.after("motor"))
        elif self.page == "drive":
            self._go(MP.after("drive"))                                    # 駆動装置: 制御装置にプログラムは入っている。エリア→プログラムを選ぶ（2026-12-14 ゆうさん）
        elif self.page == "unit":
            pa, pr = self._prep()
            if pa == "manual" and pr == "manual" and self.env.get("params_manual"):
                self.env["params_manual"]()                  # 両方手で: 機械には書かない。号機・製品は残して次の手順へ
                return
            self._go(MP.after("unit"))
        elif self.page == "connect":
            if self.rd and self.rd.get("ok") and self._rd_unit == self.unit:
                self._go("order" if not self.products else "decide")
            else:
                self._read()
        elif self.page == "decide":
            if getattr(self, "_skip_for_full", False):     # 「パラメータは書かない」でフルクロ: FSSB の頁へ
                self._skip_params()
                return
            if self._prep()[0] == "manual":                 # パラメータは手で打つ: 書かずにプログラムへ
                self._skip_params()
                return
            if getattr(self, "_no_data", False):            # 製品データが無い: パラメータは書かない
                self._skip_params()
                return
            if (self.job is not None and not self.job["items"]) or (
                    self.job is None and str(self._job_error).startswith("書くものがありません")):
                self._skip_params()                          # 書くものが無い: パラメータは書かずにプログラムへ
                return
            if self.range_message():                         # 測る範囲が入らない範囲を書かない
                self._render()
                return
            self._go("write")
        elif self.page == "switch":
            self._do_switch_backup()
        elif self.page == "write":
            self._do_write()
        elif self.page == "fssb":
            asked, why = self._fssb_state()
            if why:
                return
            want = {a["n"]: self._fssb_pick[a["n"]] for a in asked}
            self.job = dict(self.job, fssb_want=want)
            if not F.done_already(asked, want):
                self.power_needed = True                  # FSSB の設定は、電源を入れ直すと効く
            self._go(MP.after("fssb"))
        elif self.page == "power":
            if (self.job or {}).get("stage1"):
                self._stage2_begin()
                return
            if self._checked and self._checked["all_ok"]:
                if self.switch:
                    self._sw_origin_keep()
                else:
                    self._enter_prog()
            else:
                self._do_check()
        elif self.page == "mparams":
            self._go(MP.after("mparams"))
        elif self.page in ("mprog", "dprog"):
            self.env["skip_machine"]()                           # 機械に書かない・送らない道の終わり（そのほか・駆動装置と同じ入口）
        elif self.page == "prog":
            if self.prog_sent and M.prog_all_in(self.prog_plan, self.prog_rd["states"] if self.prog_rd else {}, self.prog_results):
                self._finish()
            elif self._prog_later():
                self._prog_skip()
            else:
                self._prog_do_send()

    def _finish(self):
        self._timer.stop()
        self.finished.emit(1)

    def _tick(self):
        self._phase += 1
        self._apply_look()
        if self.page == "power" and (self._checked is None or not self._checked["ok"]):
            self.art.set_svg(easy_art.power(False, True, (self._phase % 2) * 0.9))
        if (self.page == "write" and not self.trial_ok and not self._busy and not self.sync
                and not getattr(self, "_estop_reading", False) and self._phase % 4 == 0):
            self._estop_poll()
        if (self.page == "write" and self._outcome.get("state") == "not_ready" and not self._busy and not self.sync
                and not getattr(self, "_estop_reading", False) and self._phase % 4 == 2):
            self._estop_poll()                           # 書けない理由（アラーム）が消えたら、自分で気づいて文を消す
        if (self.page == "prog" and not self.prog_sent and not self._busy and not self.sync and self.prog_rd is not None
                and (self.prog_rd.get("chk") or {}).get("reasons") and self._phase % 6 == 0
                and not getattr(self, "_prog_auto_busy", False)):
            self._prog_autocheck()                       # アラームを消した・非常停止をもどしたら、「ひとつ前」「次へ」を押さなくても送れるように

    def _prog_autocheck(self):
        """送れない理由が出ている間、数秒ごとに点検し直す（読むだけ。控えは取り直さない）。理由が変わった時だけ画面を描き直す。"""
        host, port = self._prog_host()
        plan, rd = self.prog_plan, self.prog_rd
        if not plan or not host:
            return
        self._prog_auto_busy = True
        before = tuple((rd.get("chk") or {}).get("reasons") or ())

        def done(res):
            self._prog_auto_busy = False
            if self.page != "prog" or self.prog_sent or self._busy or not isinstance(res, dict) or "__error__" in res:
                return
            if tuple((res.get("chk") or {}).get("reasons") or ()) != before:
                self.prog_rd = res
                self._render()
        allowed = M.prog_allowed(self._msettings(), self.unit) + self._own_allowed()
        self._spawn(self._prog_client_work(lambda c: M.prog_recheck(c, self.settings, plan, rd, host=host, port=port, unit=self.unit,
                                                                    allowed=allowed)), done)

    def _estop_poll(self):
        """書く画面: 機械の非常停止を読む（読むだけ）。押された／もどされたら、画面をすぐ変える（見直し 10:
        押していないと「書けるか確かめる」で止まって初めて分かった）。"""
        job = self.job or {}
        if not job.get("host"):
            return
        self._estop_reading = True

        def work():
            client = self._new_client("poll")
            try:
                client.call("connect", {"host": job["host"], "port": job["port"],
                                        "timeout": focas_client.connect_timeout(self.settings),
                                        "families": dict(self.settings.get("focas_families") or {})})
                vals = (client.call("status") or {}).get("values") or {}
                out = {"emergency": vals.get("emergency"), "aut": vals.get("aut")}
                try:
                    out["alarms"] = [str(a.get("code")) for a in ((client.call("alarms") or {}).get("alarms") or [])]
                except Exception:
                    out["alarms"] = None
                return out
            finally:
                try:
                    client.close()
                except Exception:
                    pass

        self._spawn(work, self._estop_read, limit=40)

    def _estop_read(self, res):
        self._estop_reading = False
        v = res.get("emergency") if isinstance(res, dict) and "__error__" not in res else None
        aut = res.get("aut") if isinstance(res, dict) and "__error__" not in res else None
        if v != getattr(self, "_estop_now", None) or aut != getattr(self, "_aut_now", None):
            self._estop_now, self._aut_now = v, aut
            if self.page == "write" and not self._busy:
                self._render()
        codes = res.get("alarms") if isinstance(res, dict) and "__error__" not in res else None
        if codes is not None and self.page == "write" and not self._busy and self._outcome.get("state") == "not_ready" \
                and "アラーム" in str(self._outcome.get("text") or ""):
            allowed = set(focas_ops.allowed_codes(self.settings, self.unit))          # 書く前の点検と同じ許し方（PW0000 は、自分の書き試しが出した物だけ）
            if (self.job or {}).get("trial_own_power"):
                allowed.add(focas_ops.POWER_ALARM)
            if not [c for c in codes if c not in allowed]:     # 許していないアラームが消えた: 「いまは書けません」の文を下げる
                self._outcome = {}
                self._render()

    def _set_bands(self, items):
        """items: [(文, 色, [(ボタン文, 押したとき)])]。"""
        try:
            names = []
            for c in self._stop_cautions():
                names.append({"bl": "バッテリーレス", "brake": "ブレーキ付き"}.get(c["key"], c["key"]))
            self.badge.setText("⛔ " + "・".join(names) if names else "")
            self.badge.setVisible(bool(names))
        except Exception:                                  # noqa: BLE001
            pass
        self._clear(self.bands)
        for text, style, buttons in items:
            row = QtWidgets.QHBoxLayout()
            lb = QtWidgets.QLabel(text)
            lb.setWordWrap(True)
            lb.setStyleSheet(style)
            row.addWidget(lb, 1)
            for t, slot in buttons:
                b = QtWidgets.QPushButton(t)
                b.setObjectName("back")
                b.setCursor(QtCore.Qt.PointingHandCursor)
                b.clicked.connect(lambda _c=False, s=slot: s())
                row.addWidget(b)
            self.bands.addLayout(row)

    def _state_row(self, title, value, ok):
        """「やること」の1行: ok=True 緑の✓／False 橙の!／None 読めない（灰）。出すだけ（押せる条件は変えない）。"""
        bg, line, fg, mk = {True: ("#e7f6ec", "#9fd6b3", "#166534", "✓"), False: ("#fff4d6", "#f0d48a", "#854d0e", "!"),
                            None: ("#f1f5f9", "#cbd5e1", "#475569", "－")}[ok]
        row = QtWidgets.QFrame()
        row.setObjectName("staterow")
        row.setStyleSheet(f"QFrame#staterow{{background:{bg}; border:1px solid {line}; border-radius:8px;}} QLabel{{background:transparent; border:0;}}")
        h = QtWidgets.QHBoxLayout(row)
        h.setContentsMargins(12, 6, 12, 6)
        h.setSpacing(10)
        m = QtWidgets.QLabel(mk)
        m.setFixedSize(22, 22)
        m.setAlignment(QtCore.Qt.AlignCenter)
        m.setStyleSheet(f"background:{ {True: '#22c55e', False: '#f59e0b', None: '#94a3b8'}[ok] }; color:#ffffff; border-radius:11px; font-size:14px; font-weight:900;")
        t = QtWidgets.QLabel(title)
        t.setWordWrap(True)
        t.setStyleSheet(f"font-size:{self._fs(16)}px; font-weight:700; color:#0f172a;")
        v = QtWidgets.QLabel(value)
        v.setStyleSheet(f"font-size:{self._fs(15)}px; font-weight:700; color:{fg};")
        h.addWidget(m)
        h.addWidget(t, 1)
        h.addWidget(v)
        self.extra.addWidget(row)

    def _msg(self, text, style=""):
        self.lbl_msg.setText(text)
        self.lbl_msg.setStyleSheet(style)
        self.lbl_msg.setVisible(bool(text))

    def _fs(self, px):
        return int(px * self._k)

    def _render(self):
        same = getattr(self, "_last_page", None) == self.page
        pos = None
        if same:                        # 同じ頁を描き直すときは、見ていた所のまま（裏の読み終わりで一番上に戻っていた。2026-12-12 本物の画面）
            try:
                pos = self.right_scroll.verticalScrollBar().value()
            except (RuntimeError, AttributeError):
                pos = None
        self._last_page = self.page
        self._render_page()
        if pos:
            for ms in (0, 30, 200):
                QtCore.QTimer.singleShot(ms, lambda p_=pos: self._keep_scroll(p_))
        self._apply_look()
        try:
            self.page_changed.emit()
        except RuntimeError:            # 閉じたあと
            pass

    def _art_small(self, small):
        try:
            fixed = self.page in LOOK_PAGES
            self._body.setStretch(0, 0 if fixed else (2 if small else 5))
            self._body.setStretch(1, 6)
            self.art.setMinimumSize(*((170, 120) if (small or fixed) else (260, 200)))
            self.right_w.setMinimumWidth(560 if small and not fixed else 470)
            self._frame_width()
        except (AttributeError, RuntimeError):
            pass

    def _frame_width(self):
        """決まった形の頁: 左の枠は幅400（窓が狭いときは、右が潰れないように細くする）。"""
        if self.page in LOOK_PAGES:
            self._art_frame.setFixedWidth(max(250, min(400, int(self.width() * 0.33))) if self.width() < 1200 else 400)
        else:
            self._art_frame.setMinimumWidth(0)
            self._art_frame.setMaximumWidth(16777215)

    def _apply_look(self):
        """頁の出し方（左の札・帯・決まったこと・大きいボタンの色）。流れや押せる条件は変えない。"""
        try:
            fixed = self.page in LOOK_PAGES
            easy_look.set_tag(self.tag, self.page in LOOK_MACHINE_PAGES)
            self.tag.setVisible(fixed)
            self.decided.setVisible(self.page in LOOK_SUMMARY_PAGES)
            if self.decided.isVisibleTo(self):
                self.decided.set_rows(self._decided_rows())
            cap = self._art_caption()
            self.lbl_cap.setText(cap)
            self.lbl_cap.setVisible(bool(cap))
            easy_look.settle_primary(self.right_w, self.b_main)
        except RuntimeError:            # 閉じたあと
            pass

    def _art_caption(self):
        if self.page == "prog" and not self.prog_sent:
            return "PC が送ります。機械にはさわりません"
        return ""

    def _decided_rows(self):
        """「ここまでに決まったこと」の5行。今持っている値だけを出す。"""
        none = not self.products
        nod = bool(getattr(self, "_no_data", False))
        model = "" if none else self._model()
        if not model:                                # 上の帯の「製品」と同じ物を出す（主画面に入っている型式・機番）
            model = str(getattr(self, "shown_product", "") or "")
        rows = {"製品": (model, True) if model else ("まだです", False)}
        if none or nod:
            rows["モーター"] = ("製品データなし" if nod else "製品が決まると出ます", False)
        else:
            temp = [m for m in (self.motors() or []) if m is not None]
            if temp:
                rows["モーター"] = ("仮モーター " + "・".join(str(m.get("model") or m.get("no") or "番号は不明") for m in temp), True)
            else:
                rows["モーター"] = ("・".join(" ".join(x for x in (str(p.get("motor") or ""), str(p.get("cap") or "")) if x) or "不明"
                                            for p in self.products), True)
        rows["号機"] = (f"{self.unit}号機", True) if self.unit else ("次の画面で選びます" if self.page == "order" else "まだです", False)
        axes = [r.get("axis") for r in (self.rows or [])]
        if axes and all(axes):
            rows["つなぐ軸"] = ("・".join(f"{a}軸" for a in axes), True)
        elif self.unit and self.cand["assign"].get(self.unit):
            rows["つなぐ軸"] = ("・".join(f"{a}軸" for a in self.cand["assign"][self.unit]) + "（つないで確かめます）", False)
        else:
            rows["つなぐ軸"] = ("つないだあと自動で", False)
        items = (self.job or {}).get("items")
        if self.params_skipped:
            rows["書く値"] = ("書きません（プログラムだけ）", False)
        elif self.page in ("power", "prog") and self.job is not None:
            rows["書く値"] = (f"{len(items or [])} 件を書きました", True)
        elif items is not None:
            rows["書く値"] = (f"{len(items)} 件", False)
        else:
            rows["書く値"] = ("つないだあと自動で", False)
        return rows

    def _render_page(self):
        k = self._k
        self.right_w.setStyleSheet(
            f"QLabel#title{{font-size:{self._fs(26)}px;}} QLabel#line{{font-size:{self._fs(17)}px;}}"
            f"QPushButton#act{{font-size:{self._fs(19)}px;}} QPushButton#fallback{{font-size:{self._fs(15)}px;}}"
            f"QPushButton#back{{font-size:{self._fs(15)}px;}}" + easy_fit_qss())
        self._clear(self.extra)
        self.extra.setSpacing(8)
        self._msg("")
        if getattr(self, "_sb_err", "") and self.page == "order":      # 探せなかった理由は、別の読み終わりで描き直されても残す
            self._msg(self._sb_err, RED)
        self.lbl_text.setStyleSheet("")
        self._art_small(self.page in ("order", "how", "kind", "unit", "motor", "mparams", "mprog", "dprog"))         # 案7: 選ぶ頁は絵を小さくして、選ぶ所を広く（送らないと選べない頁を作らない）
        i = self.stage_index()
        self.lbl_stage.set_stages(self.stages(), i)
        self.lbl_stage.setVisible(self.page not in ("drive", "mparams", "mprog", "dprog")
                                  and not (getattr(self, "_how_first_on", False)
                                           and (self.page == "how" or (self.page == "order" and getattr(self, "_how_pre", "") in ("drive", "other")))))         # 駆動装置では号機・つなぐ・書くを使わない（使わない段を出さない。洗い出し B14）
        self.b_prev.setVisible((self.page == "write" and bool(self.switch)) or (self.page in BACK and not (self.page == "how" and getattr(self, "_how_first_on", False)))
                               or (self.page == "order" and getattr(self, "_how_first_on", False))
                               or (self.page == "prog" and self.params_skipped and not self.prog_sent))
        self.lbl_text.setVisible(True)
        getattr(self, "_page_" + self.page)()
        self._apply_page_text()
        if self._busy and self._busy_what and not self.sync:   # 裏で機械とやり取り中に描き直されても、古い文と押せる「書く」に戻さない（2026-12-25）
            self.b_main.setEnabled(False)
            self._msg(f"{self._busy_what}…", AMBER)

    def _apply_page_text(self):
        """現場で直した題・文・ひとこと・なぜ・写真を重ねる（2026-12-15。No.301〜）。読めない・無いときは何もしない（止まらない）。"""
        try:
            from . import easy_step_numbers, easy_steps_store as SS
            from .settings import app_dir
            sid = "page:" + self.page
            n = easy_step_numbers.number(sid)
            self.lbl_pageno.setText(easy_step_numbers.format_no(n) if n else "")
            rows = getattr(self, "_page_rows", None)
            if rows is None:
                rows = self._page_rows = SS.load(SS.master_path(self.settings, app_dir()))       # この頁の画面を作ったとき1回読む
            r = rows.get(n)
            if not r or r.get("状態", "").strip() == "休み":
                return
            ov = SS.overrides(sid, r)
            if ov["title"]:
                self.lbl_title.setText(ov["title"])
            if ov["lines"]:
                self.lbl_text.setText("\n".join(ov["lines"]))
                self.lbl_text.setVisible(True)
            add = list(ov["extra"])
            if add:
                self.lbl_text.setText((self.lbl_text.text() + "\n" + "\n".join(add)).strip())
                self.lbl_text.setVisible(True)
            if ov["why"]:
                w = QtWidgets.QLabel("なぜ: " + ov["why"])
                w.setWordWrap(True)
                w.setObjectName("why")
                self.extra.insertWidget(0, w)
            from . import easy_photo_marks
            marks = list(ov.get("photo_marks") or []) + [[]] * 3
            for i, (name, cap) in enumerate(ov["photos"]):
                f = SS.photo_file(Path(app_dir()) / "はじめて写真", name)
                pm = QtGui.QPixmap(str(easy_photo_marks.marked_path(f, marks[i]))) if f else QtGui.QPixmap()
                if not pm.isNull():
                    im = QtWidgets.QLabel()
                    im.setPixmap(pm.scaledToWidth(360, QtCore.Qt.SmoothTransformation))
                    self.extra.addWidget(im)
                    if cap:
                        self.extra.addWidget(QtWidgets.QLabel(cap))
        except Exception:
            pass

    # ---------------------------------------------------------------- ③ つなぐ（④ 機械を読んで確かめる）
    def _on_probe(self, res):
        """入ったときの、こっそり読み。つながっていなくても何も言わない。分かった号機は、一覧の ★ にだけ使う。"""
        if not isinstance(res, dict) or not res.get("ok"):
            return
        self._sw_note_alarms((res.get("probe") or {}).get("cnc_id"), res.get("alarms"))
        try:
            self.planner.reload_controllers()
            self.known_units = [str(u) for u in M.identify(res["probe"], self.planner.controllers())["units"]]
        except Exception:
            self.known_units = []
        if self.page in ("order", "unit"):
            self._render()

    # ---------------------------------------------------------------- PC の LAN の口に住所を入れる（2026-12-12 利用者）
    def _lan_offer(self):
        """つながらないとき: PC の有線の口に、機械と話せる住所が無ければ、入れるボタンを出す。"""
        from . import lan_setup
        st = getattr(self, "_lan_state", None)
        if st is None:                                       # 調べる（読むだけ・1秒ほど）
            self._lan_state = {"busy": True}
            run = self.env.get("lan_run")
            self._spawn(lambda: {"fix": lan_setup.suggest(self.settings, run)}, self._lan_checked)
            st = self._lan_state
        if st.get("msg"):
            self._lab(st["msg"], GREENB if st.get("ok") else RED)
        fix = st.get("fix")
        if fix and not st.get("ok"):
            self._lab(fix["why"] + " 下のボタンで、この口に住所を入れられます（PC の設定を変えます。機械には何もしません）。", AMBER)
            self._btn(f"このPCの LAN の口（{fix['alias']}）に {fix['ip']} を入れる", self._lan_apply)

    def _lan_checked(self, res):
        self._lan_state = {"fix": (res or {}).get("fix")}
        if self.page == "connect":
            QtCore.QTimer.singleShot(0, self._render)        # 描いている途中に呼ばれることがある（試験の同期のとき）

    def _lan_apply(self):
        from . import lan_setup
        fix = (getattr(self, "_lan_state", None) or {}).get("fix")
        if not fix or self._busy:
            return self._busy_say()
        self._busy = True
        self._render()
        run = self.env.get("lan_run")
        self._spawn(lambda: lan_setup.set_static(fix, run), lambda res, f=fix: self._lan_applied(f, res))

    def _lan_applied(self, fix, res):
        self._busy = False
        if isinstance(res, dict):                            # 失敗（_spawn の形）
            ok, msg = False, "住所を入れられませんでした: " + str(res.get("__error__"))
        else:
            ok, msg = res
        self._lan_state = {"fix": fix, "ok": ok, "msg": msg}
        if ok:
            self._read()                                     # 入った: すぐ機械をさがし直す
        else:
            self._render()

    def _read(self):
        self._busy = True
        self.page = "connect"
        self._render()
        self._spawn(lambda: M.read_machine(self.settings, self.factory, port_open=self.port_open), self._on_read,
                    limit=180, what="機械につないで読んでいる")

    def _on_read(self, res):
        self._busy = False
        self.rd = res if isinstance(res, dict) and "ok" in res else {"ok": False, "error": str((res or {}).get("__error__"))}
        if self.rd.get("ok"):
            self._sw_note_alarms((self.rd.get("probe") or {}).get("cnc_id"), self.rd.get("alarms"))
        if self.rd["ok"]:
            self.planner.reload_controllers()
            self.idn = M.identify(self.rd["probe"], self.planner.controllers())
            if getattr(self, "_unlisted", False) and not self.unit and self.idn.get("units"):
                self._apply_unit(str(self.idn["units"][0]), keep_rd=True)   # 一覧に無いつもりでも、台帳で当たった号機
            self._rd_unit = self.unit
        if self._stage2_wait and self.rd.get("ok"):          # 2回目: つなげたら、そのまま「決まったこと」へ（押す物を増やさない）
            self._stage2_wait = False
            self.page = "decide"
        self._render()

    def _page_connect(self):
        rd = self.rd
        self.b_main.setText("次へ ▶" if rd is not None and rd.get("ok") and not self._busy else "つないだら進めます")
        if rd is None or self._busy:
            self._set_bands([])
            self.art.set_svg(easy_art.plug(False))
            if self._busy:
                self.lbl_title.setText("機械につないでいます")
                self.lbl_text.setText("機械を読んでいます（読むだけです。何も書きません）")
                self.b_main.setEnabled(False)
                return
            self.art.set_svg(easy_art.power(False))                 # 電源と LAN は、号機が決まったここで初めて求める（2026-12-12）
            if not self.unit:                                       # 一覧に無い制御装置: 号機なしでつなぐ
                self.lbl_title.setText("目の前の制御装置の電源を入れて、LAN をつなぎます")
                self.lbl_text.setText("つないだら［つなぐ］を押します。機械を読んで（読むだけ）、登録が無ければ、その場で登録します。")
                self._btn("つなぐ", self._read)
                self._btn("号機の一覧にもどる", lambda: self._go("unit"), "back")
                self.b_main.setEnabled(False)
                return
            self.lbl_title.setText(f"{self.unit}号機の電源を入れて、LAN をつなぎます")
            self.lbl_text.setText(M.lan_guide(self.settings, self.unit)[0])
            for line in M.lan_guide(self.settings, self.unit)[1:]:
                self._lab(line, f"color:#5A6876; font-size:{self._fs(14)}px;")
            self._btn("つなぐ", self._read)
            self.b_main.setEnabled(False)
            return
        self.art.set_svg(easy_art.plug(bool(rd["ok"]), failed=not rd["ok"]))
        if not rd["ok"]:
            self._set_bands([])
            lan = rd.get("lan") or {}
            self.lbl_title.setText(lan.get("title") or "機械につながりません")       # 原因が分かれば大きく言う（12-21 ケーブル抜け）
            self.lbl_text.setText("\n".join(lan["lines"]) if lan.get("lines") and lan.get("kind") != "unknown" else rd["error"])
            for line in M.lan_guide(self.settings, self.unit)[:1]:
                self._lab(line, f"color:#5A6876; font-size:{self._fs(14)}px;")
            self._lan_offer()
            self._btn("もう一度つなぐ", self._read)
            # 行き止まりにしない（設計 C10・決まりB）: 号機を選び直す・機械に入れずに進む
            self._lab("ほかの方法: 号機が違うなら選び直します。パラメータもプログラムも機械に入っているなら、つながずに進めます。", GREY)
            self._btn("号機を選び直す", lambda: self._go("unit"), "back")
            if self.env.get("skip_machine"):
                self._btn("機械に入れずに進む（もう入っている）", self.env["skip_machine"], "back")
            # どうしてもつながらない: LAN でつながずに手で打つ道へ（洗い出し C10。2026-12-14 画面にパラメータとプログラムを出して手で打つ）
            self._btn("つながずに、画面を見て手で打つ（パラメータとプログラム）", self._manual_start, "back")
            self.b_main.setEnabled(False)
            return
        probe, alarms = rd["probe"], rd["alarms"]
        bands = []
        # 人が選んだ号機の行と、機械の値を比べる（台帳で当たったときだけでなく、マスタが違って当たらなかったときも。2026-12-12 設計 C7）
        ctl = M.controller_of(self.planner.controllers(), self.unit) if (
            self.unit and M.fits_unit(self.idn, self.unit) != "other") else None
        mm = M.mismatch_lines(probe, ctl)
        if mm["lines"]:
            bands.append(("機械の値が、マスタと違います:\n" + "\n".join(mm["lines"]), RED,
                          [(f"マスタの{self.unit}号機の行を直す", lambda mm=mm: self._fix_master(mm))]))
        fit = M.fits_unit(self.idn, self.unit)
        if fit == "other":
            bands += self._other_unit_bands()
        shown, hidden = M.split_alarms(alarms or [], self.settings, self.unit)
        bands += self._battery_bands(shown)
        others = M.other_alarm_lines([a for a in shown if not focas_ops_allowed(self.settings, self.unit, a)])
        if others:
            bands.append(("いま出ているアラーム（書く前に直してください）: " + "、".join(others), AMBER, []))
        if alarms is None:
            bands.append(("アラームを読めませんでした", AMBER, []))
        for a in hidden:
            code = a.get("code")
            bands.append((f"無視中: {code}", GREY, [("無視をやめる", lambda c=code: self._unignore(c))]))
        self._set_bands(bands)
        if fit == "unknown":
            self.lbl_title.setText("この機械は、登録がありません")
            self.lbl_text.setText(f"軸の容量: {M.axes_summary(probe) or '読めません'}")
            self._reg_box()
            self.b_main.setEnabled(False)
            return
        if fit == "other":
            self.lbl_title.setText(f"この機械は、{M.unit_phrase(self.idn)}です")
            self.lbl_text.setText(f"決めた号機は {self.unit}号機です。軸の容量: {M.axes_summary(probe)}")
            self._btn("もう一度つなぐ", self._read, "back")
            self._btn("号機を選び直す", lambda: self._go("unit"), "back")
            self.b_main.setEnabled(False)
            return
        self.lbl_title.setText(f"{self.unit}号機とつながりました")
        self.lbl_text.setText(f"軸の容量: {M.axes_summary(probe)}")
        if mm["lines"]:                                   # 赤い帯と緑の文が食い違って見えないように、何が合って何が違うかを分けて言う（2026-12-13）
            self._lab(f"機械の番号は、{self.unit}号機と合いました。上の赤い所は、会社の表（マスタ）の数字が機械と違うという知らせです。"
                      "このまま続けられます（軸は、機械から読んだ値で決めます）。", GREENB)
        else:
            self._lab(f"{self.unit}号機の機械です。この機械で、続けます。", GREENB)
        self._btn("パラメータは書かない（測定プログラムだけ送る）", self._skip_params, "fallback")
        self.b_main.setEnabled(True)

    def _other_unit_bands(self):
        """つないだ機械が、決めた号機ではなかったとき（赤い帯）。製品に合う別の号機なら、その号機で続けられる。"""
        us = [str(u) for u in self.idn.get("units") or []]
        mine = [u for u in us if u in self.cand["units"]]
        text = (f"つないだ機械は {M.unit_phrase(self.idn)} で、決めた {self.unit}号機ではありません。")
        if mine:
            return [(text + f"（{'・'.join(m + '号機' for m in mine)}は、この製品にも合います）", RED,
                     [(f"{mine[0]}号機として続ける", lambda u=mine[0]: self._use_machine_unit(u))])]
        if us:                                            # 候補の外でも、この機械で続けられる（軸は「決まったこと」で機械の値から選ぶ。仮モーターの扱い）
            return [(text + "この製品のモーターに合う号機ではありません。つなぎ直すか、この機械で続けます（軸は機械の値から選びます）", RED,
                     [(f"{us[0]}号機で続ける", lambda u=us[0]: self._use_machine_unit(u))])]
        return [(text + "この製品に合う号機ではありません。決めた号機の機械につなぎ直してください", RED, [])]

    def _use_machine_unit(self, unit):
        self._apply_unit(unit, keep_rd=True)
        self._rd_unit = unit
        self._render()

    def _reg_box(self):
        probe = self.rd["probe"]
        cands = M.unit_candidates_for_register(self.idn, self.planner.controllers(), probe)
        self._lab("BASIC（パラメータの控え）を機械から取って、何号機として登録しますか？（機械には書きません。読むだけです）", "font-size:15px;")
        first = self.unit if (self.unit in cands or not cands) else cands[0]
        e = QtWidgets.QLineEdit(first)
        e.setObjectName("fld")
        e.setMaximumWidth(200)
        e.setPlaceholderText("号機の数字")
        self.extra.addWidget(e)
        self.e_unit = e
        if cands:
            self._lab("容量が合う号機: " + "・".join(cands), GREY)
        self._btn("BASICを取って登録する", self._register)

    def _register(self):
        try:
            u = first_unit.clean_unit(self.e_unit.text())
        except first_unit.FirstUnitError as e:
            self._msg(str(e), RED)
            return
        probe = self.rd["probe"]
        self._busy = True
        self._msg("機械から控えを取っています…（読むだけです）", AMBER)

        def work():
            client = self.factory(self.settings)
            try:
                return first_unit.register_from_machine(
                    self.settings, client, u, host=probe["host"], port=probe["port"],
                    controllers_list=self.planner.controllers(),
                    progress=lambda d, t, n: self.progress_sig.emit(f"{n}"))
            finally:
                try:
                    client.close()
                except Exception:
                    pass
        self._spawn(work, self._on_registered)

    def _on_registered(self, res):
        self._busy = False
        if not isinstance(res, dict) or "__error__" in res:
            self._render()
            self._msg("登録できませんでした: " + str((res or {}).get("__error__") or ""), RED)
            return
        probe = self.rd["probe"]
        probe["unit"], probe["unit_from"] = res["unit"], "registry"
        self.planner.reload_controllers()
        self.idn = M.identify(probe, self.planner.controllers())
        if not self.unit:
            self.unit = self.idn["units"][0] if self.idn["units"] else res["unit"]
        self._rd_unit = self.unit
        self._render()
        self._msg(f"{res['unit']}号機として登録しました", GREENB)

    def _fix_master(self, mm):
        try:
            bak = first_unit.apply_master_fix(self.planner.master_path(), self.unit, mm["caps"], "", order=mm["order"])
        except Exception as e:
            self._msg(f"直せませんでした: {e}", RED)
            return
        self.planner.reload_controllers()
        self._render()
        self._msg(f"マスタの{self.unit}号機の行を直しました（前のものは {bak} に残してあります）", GREENB)

    def _battery_bands(self, alarms):
        """電池のアラームの赤い帯。帯ごとに［この機械では無視する］（押したときだけ。設定の alarm_ignore に残す）。"""
        out = []
        for a in alarms or []:
            lines = M.battery_lines([a])
            if lines:
                code = str(a.get("code") or "").upper()
                out.append((lines[0], RED, [("この機械では無視する", lambda c=code: self._ignore(c))]))
        return out

    def _ignore(self, code):
        M.add_ignore(self.settings, self.unit, code)
        cb = self.env.get("save_settings")
        if cb:
            cb()
        self._render()

    def _unignore(self, code):
        M.remove_ignore(self.settings, self.unit, code)
        cb = self.env.get("save_settings")
        if cb:
            cb()
        self._render()

    # ---------------------------------------------------------------- ② 伝票番号
    def _page_order(self):
        self._set_bands(self._keep_bands())
        if self._busy:                                     # 入ったとき、すでにつながっている機械があるか読んでいる
            self.lbl_title.setText("機械を確かめています")
            self.lbl_text.setText("すでにつながっている機械があるか、読んで確かめています（読むだけです。何も書きません）")
            self.art.set_svg(easy_art.plug(False))
            self.b_main.setEnabled(False)
            return
        self.lbl_title.setText("受注伝票番号を入れてください")
        self.extra.setSpacing(4)                           # この頁は縦を詰める（1280×672 で縦の棒を出さない。2026-12-24 Fable）
        how = getattr(self, "_how_pre", "") if getattr(self, "_how_first_on", False) else ""
        self.lbl_text.setText({"drive": "型式を決めるために使います（測り方と規格を引くため）。パラメータは PC からは書きません。伝票番号が無ければ、下の「型式でさがす」で型式を入れてください。",
                               "other": "型式を決めるために使います（測り方と規格を引くため）。パラメータは PC からは書きません。伝票番号が無ければ、下の「型式でさがす」で型式を入れてください。"}.get(
                                  how, "型式・モーター・機械に書く値は、製品のデータから自動で入ります。"))
        self.lbl_text.setStyleSheet(f"font-size:{self._fs(15)}px; color:#475569;")
        e = QtWidgets.QLineEdit(self.seiban or (self.env.get("seiban") or (lambda: ""))())
        e.setObjectName("fld")
        e.setFixedWidth(340)
        e.setMinimumHeight(42)
        e.setPlaceholderText("例 50014984 ／ RTV-510")
        e.returnPressed.connect(self._search)
        self.e_seiban = e
        row0 = QtWidgets.QHBoxLayout()                     # 伝票番号の欄と「さがす」は1行（欄の下に別の行にしない）
        row0.setSpacing(8)
        row0.addWidget(e)
        b0 = self._btn("さがす", self._search)
        self.extra.removeWidget(b0)
        b0.setFixedHeight(42)
        b0.setStyleSheet("QPushButton{padding:4px 26px;}")
        row0.addWidget(b0)
        row0.addStretch(1)
        self.extra.addLayout(row0)
        self._kata_box()
        if self.products:
            self._show_products()
            nod = bool(getattr(self, "_no_data", False))  # 製品データなし: 見つかったように緑の ✓ を出さない（洗い出し B15）
            self.art.set_svg(easy_art.kinds([(p["kind"], "製品データなし" if nod else f"{p['cap'] or '容量不明'} {p['voltage']}".strip())
                                             for p in self.products], ok=(False if nod else (self._measured_kinds() if self.measure_tilt is not None else True))))
        else:
            self.art.set_svg(easy_art.product(False))
        self.b_main.setText("次へ ▶")
        if self.products and self.two_axis():
            self._measure_choice()
        self.b_main.setEnabled(bool(self.products) and not self._semi_busy
                               and not (self.two_axis() and self.measure_tilt is None))

    def _kind_missing(self):
        """測定の種類（モーター／駆動装置／フルクロ）をまだ選んでいない。選ぶまで「次へ」は押せない（種類で保存の名前・条件が変わる。洗い出し B12）。"""
        if not (self.env.get("set_kind") and self.env.get("chosen_kind_fn")):
            return False                                # 種類を選べない（覚える所が無い）ところでは止めない
        try:
            cs = self._cond_state()
        except Exception:
            return False
        if not cs or cs.get("detector") == "full":
            return False
        return bool(cs.get("choices")) and not (cs.get("chosen") or cs.get("kind"))

    def _cond_state(self):
        """製品が決まった時点の、測り方の登録の様子。{"tilt","kinds":[種類…],"kind":選んだ種類,"div":division_conditions の結果}。
        2026-12-12 利用者「登録が無かったらどうなるの？」: 今までは、書いて電源を入れ直したあとのプログラムの頁で初めて分かった。"""
        from . import kind_conditions as KC
        from . import kind_runtime as KR
        tilt = bool(self.measure_tilt) if self.two_axis() else bool(WP.decide_kind([p["kind"] for p in self.products])[0])
        kind, scale, table = self._kind_args(tilt)
        kinds = KC.kinds_of(table, self._model(), tilt) if table else []
        detector = self._detector_kind(tilt)
        if detector:
            # フルクロの製品: 「位置を読む検出器」で選んだ方を測り方に出す（製品どおり → フルクロ／セミクロにする → セミの種類）
            # （決めたやり方 2026-11-24 フルクロ → セミクロ変換。2026-12-12 本物の画面で、フルクロの製品に「セミ・モーター」と出ていた）
            allowed = ("フル・スケール付き",) if detector == "full" else tuple(KR.SEMI_KINDS)
            kinds = [k for k in kinds if k in allowed]
            if kind and kind not in allowed:
                kind = ""
            want = "フル・スケール付き" if detector == "full" else (kinds[0] if len(kinds) == 1 else "")
            if self.env.get("set_kind") and self._forced_kind.get(tilt) != (detector, want):
                self._forced_kind[tilt] = (detector, want)
                try:
                    self._prog_set_kind(want, tilt)            # 登録が無い種類でも、選んだ種類として入れる（保存・機番の末尾に効く）
                    k2, scale, table = self._kind_args(tilt)
                    kind = k2 if k2 in allowed else ""
                except Exception:
                    pass
        if len(kinds) == 1 and not kind and self.env.get("set_kind"):
            # その軸に登録した種類が 1 つだけなら、それを使う（プログラムの頁と同じ。聞いても答えは 1 つ）
            try:
                self._prog_set_kind(kinds[0], tilt)
                kind, scale, table = self._kind_args(tilt)
            except Exception:
                pass
        try:
            div = WP.division_conditions(self._masters(), self._model(), tilt, kind=kind, scale=scale, kind_table=table)
        except Exception as e:
            div = {"params": None, "error": str(e)}
        # 選べる種類は、登録の有無に関係なく3つとも（2026-12-12 利用者「フルクロが選択肢として一切出てこない」）。登録のある種類に ● を付ける
        choices = list(KC.KINDS)
        if detector == "semi":
            choices = [k for k in choices if k in KR.SEMI_KINDS]
        unused = bool(kinds) and "セミ・駆動装置" not in kinds and kind != "セミ・駆動装置"     # 登録のある型式は、登録に無い駆動装置を出さない
        if getattr(self, "_how_pre", "") != "drive" and (unused or (getattr(self, "_how_touched", False)
                and getattr(self, "_how_pre", "") in ("unit", "temp"))):
            choices = [k for k in choices if k != "セミ・駆動装置"]     # 駆動装置は最初の問いだけで決める
        chosen = kind
        fn = self.env.get("chosen_kind_fn")
        if fn is not None:
            try:
                chosen = fn(tilt) or kind
            except Exception:
                pass
        return {"tilt": tilt, "kinds": kinds, "kind": kind, "div": div, "detector": detector,
                "choices": choices, "chosen": chosen}

    def _plan_lines(self):
        """測る中身（条件・点数・規格）を、製品の頁にも出す。測る軸を替えたら、ここも替わる（黙って変わっていた。2026-12-12 利用者）。"""
        fn = self.env.get("plan_fn")
        if fn is None:
            return
        try:
            pl = fn() or {}
        except Exception:
            return
        lines = [f"{pl.get('mode') or ''}　全部で {pl.get('total', 0)} 点"]
        lines += list(pl.get("cond") or [])
        lines += ["規格 " + s for s in (pl.get("spec") or [])]
        lb = self._lab("\n".join(x for x in lines if x), f"color:#17212B; background:#F4F7FA; border-radius:8px; padding:6px 10px; font-size:{self._fs(13)}px;")
        lb.setObjectName("plan_lines")

    def _detector_kind(self, tilt):
        """測る軸の製品がフルクロなら、位置を読む検出器の選び（"full"＝製品どおり／"semi"＝セミクロにする）。違えば ""。"""
        axis = "傾斜" if tilt else "回転"
        for i, o in enumerate(self.semi_opts or []):
            if o.get("full") and o.get("kind") == axis:
                return "semi" if self.semi_on(i) else "full"
        return ""

    def _cond_box(self):
        """製品の頁: 測り方（登録）を先に見せる。種類を選ぶ・変える。登録が無ければ、いま登録できる（あとでプログラムの所でも）。"""
        from . import kind_runtime as KR
        try:
            cs = self._cond_state()
        except Exception as e:
            self._lab(f"測り方の登録を確かめられませんでした: {e}", GREY)
            return
        axis = "傾斜" if cs["tilt"] else "回転"
        if cs.get("detector") == "full":
            self._lab(f"測定の種類: フルクロ（{axis}）　位置を読む検出器が「製品どおり」なので、フルクロで測ります",
                      "color:#17212B; font-size:15px; font-weight:bold;")
        elif cs.get("detector") == "semi" and not cs["kinds"]:
            self._lab(f"位置を読む検出器が「セミクロにする」なので、セミクロ（モーター・駆動装置）で測ります（{axis}）",
                      "color:#17212B; font-size:15px; font-weight:bold;")
        choices = cs.get("choices") or cs["kinds"]
        chosen = cs.get("chosen") or cs["kind"]
        if choices and cs.get("detector") != "full":
            if chosen:
                self._lab(f"測定の種類: {KR.label(chosen)}（{axis}）" + ("" if chosen in cs["kinds"] else ("　この種類の登録はまだありません（今回だけ手で入れた値で測ります）" if self._cond_once() else "　この種類の登録はまだありません（今は会社の一覧の値で測ります）" if not cs["tilt"] else "　この種類の登録はまだありません（測る範囲は、次の頁で入れます）")),
                          "color:#17212B; font-size:15px; font-weight:bold;")
            else:
                self._lab(f"測定の種類を選んでください（{axis}）" + ("　● は登録がある種類です" if cs["kinds"] else ""), AMBER)
            if True:
                row = QtWidgets.QHBoxLayout()
                for k in choices:
                    on = k == chosen
                    b = QtWidgets.QPushButton(("✓ " if on else ("● " if k in cs["kinds"] else "")) + KR.label(k))
                    b.setObjectName("back")
                    b.setMinimumHeight(36)
                    if on:
                        b.setStyleSheet(SELECTED_QSS)
                    b.clicked.connect(lambda _c=False, kk=k: self._cond_pick_kind(kk))
                    row.addWidget(b)
                row.addStretch(1)
                self.extra.addLayout(row)
                self._lab("モーター・駆動装置＝セミクロ（スケールなし）、フルクロ＝スケール付き。",      # 150%で収まるよう1行（以前は2行の説明）
                          "color:#5A6876; font-size:13px;")
        if chosen == "フル・スケール付き" and not cs.get("detector") and self.semi_opts and not getattr(self, "_semi_busy", False):
            # 製品データ（伝票番号の .prm）がセミクロ: フルクロのパラメータ（スケール）は入っていない。測り方は型式から引けるが、機械に書く値は無い
            # 作れないと言うだけでなく、どうなるか・今できることを書く（洗い出し B13）
            self._lab("この製品データはセミクロ（スケールの設定なし）なので、フルクロのパラメータは作れません。"
                      "フルクロで測るときは、機械がフルクロになっていれば、機械とつながった画面で"
                      "「パラメータは書かない（測定プログラムだけ送る）」を選びます。"
                      "フルクロの製品データ（別の伝票番号）があれば、上でその番号を入れ直します。", AMBER)
            self._lab("フルクロは、別置のスケールを差した口を、機械の FSSB 画面で軸に割り当てておく必要があります（回転軸・傾斜軸とも）。"
                      "MDI にして［SYSTEM］→ 続きキー（▶）→［FSSB］→ 軸設定の M1 に、差した口の番号（1〜4）を入れます。"
                      "入れたら［SETTING］を押して、電源を入れ直します。", "color:#5A6876; font-size:13px;")
        axis_ja = "傾斜" if cs["tilt"] else "回転"
        no_semi = any(o.get("full") and o.get("kind") == axis_ja and o.get("stop") for o in (self.semi_opts or []))   # セミクロにできない製品
        if (chosen == "フル・スケール付き" or cs.get("detector") == "full") and self.env.get("cond_flow") and not no_semi:
            # フルクロを測り終えたら続けてセミクロも測る（2026-12-12 利用者）: 測り方の頁で選ぶ（型式から入ったときと同じ所）
            if self.env.get("rz_on"):                    # もう決めてある: 同じ事を聞くボタンを出さない（押すと測り方の頁へ戻り、聞き直しになっていた。2026-12-25）
                self._lab("フルクロのあと、続けてセミクロも測ります（測り方の頁で選んであります）。", GREY)
            else:
                self._btn("フルクロのあと、続けてセミクロも測る…（測り方の画面で選びます）", self._cond_flow_go, "back")
        div = cs["div"] or {}
        if div.get("params"):
            if self._cond_once():
                self._lab("測り方: 今回だけ手で入れた値で測ります（登録していません）", AMBER)
            else:
                self._lab("測り方: " + (div.get("source") or "登録あり"), GREY)
            self._plan_lines()
            return
        if cs["kinds"] and not chosen:
            return                                       # 種類を選べば決まる
        once = False
        try:
            once = bool(self.env.get("cond_once_fn") and self.env["cond_once_fn"]())
        except Exception:
            pass
        if once:
            self._lab("今回だけ、手で入れた値で測ります（登録していません）。", AMBER)
            return
        self._lab(f"この型式（{self._model() or '型式なし'}）の{axis}の測り方が登録されていません。"
                  + (("このまま［次へ］で進むと、測る範囲は次の頁で入れます。" if cs["tilt"] else "このまま［次へ］で進むと、会社の一覧（今まで）の値で測ります。") if chosen else "")
                  + (f"（{div.get('error')}）" if div.get("error") else ""), AMBER if chosen else RED)
        if self.env.get("cond_flow"):                    # 型式を先に入れたときと同じ頁（登録する／今回だけ手で入れる）へ（2026-12-12）
            btn = self._btn("測り方を決める（登録する／今回だけ手で入れる・選んだらこの頁にもどります）", self._cond_flow_go)   # 説明の行を足さず、ボタンに入れる（150%で縦が足りない）
            return
        self._lab("いま登録すると、このまま先へ進めます。あとで、プログラムを送る画面でも登録できます。", GREY)
        if self.env.get("register_kind"):
            self._btn("いま登録する（種類別）…", lambda: self._cond_register("register_kind"), "back")
        if self.env.get("register_cond"):
            self._btn("いま登録する（今までの登録画面）…", lambda: self._cond_register("register_cond"), "back")

    def _cond_flow_go(self):
        """はじめてモードの「測り方を確かめる」頁へ。もどったら、同じ伝票番号・測る軸で、この頁から続ける。"""
        try:
            q = self.e_seiban.text().strip()
        except Exception:
            q = ""
        # 種類の頁から押した時は、伝票番号の欄がもう無い（消えている）。番号が空になると、もどった時に最初の頁
        # （何で回しますか → 伝票番号）からやり直しになっていた（2026-12-25 ゆうさん「ループする」）
        q = q or str(self.seiban or "")
        if getattr(self, "_no_data", False) and self.products:      # 製品データなしで進んでいた: もどったら同じ所（型式・測る軸）から
            q = {"no_data": self.products[0].get("kind") == "傾斜", "model": self._model()}
        try:
            tilt = bool(self._cond_state()["tilt"])         # 測る軸（1軸の製品・データなしでも）。測り方の頁を、この軸で開く
        except Exception:
            tilt = self.measure_tilt
        self.env["cond_flow"](q, tilt)

    def _cond_pick_kind(self, kind):
        try:
            # 製品の頁で測る軸（2軸なら選んだ方）の種類として入れる（2026-12-12 本物の画面: 回転の方に入って、傾斜は選んでいないままだった）
            self._prog_set_kind(kind, self._cond_state()["tilt"])
        except Exception as e:
            self._msg(f"種類を変えられませんでした: {e}", RED)
        self._render_keep()

    def _cond_register(self, key):
        try:
            self.env[key]()
        except Exception as e:
            self._msg(f"登録の画面を開けませんでした: {e}", RED)
        self._masters_cache = None
        self._render_keep()

    connect_both = False
    _filtered = False
    products_all = ()

    def two_axis(self):
        """製品が傾斜と回転の2つ（2軸テーブル）。つなぐ軸を絞っても、製品としては2軸。"""
        prods = (self.products_all if getattr(self, "_filtered", False) else self.products) or []
        return {str(p.get("kind") or "") for p in prods} >= {"傾斜", "回転"}

    def _apply_connect(self):
        """2軸の製品: 今回つなぐ軸（測る軸だけ／両方）で、製品と号機の候補を絞り直す（2026-12-12 利用者
        「傾斜だけとか回転だけならもっと制御装置増える。前提条件を最初に聞かないとだめ」）。"""
        if not self.two_axis() or self.measure_tilt is None:
            return
        if not getattr(self, "_filtered", False):
            self.products_all = list(self.products)
        kinds = None if self.connect_both else {"傾斜" if self.measure_tilt else "回転"}
        try:
            prods = self.planner.use_kinds(kinds)
        except Exception:
            return
        if kinds is None:
            self.products, self._filtered = list(self.products_all), False
        else:
            # 製品の札は、製品の頁で決めたもの（products_all）から種別で選ぶ（かんたん作成のチェックも上で同じに付け外し済み）
            self.products, self._filtered = [x for x in self.products_all if x.get("kind") in kinds], True
        self.job, self.rows, self._job_error = None, [], ""
        self.excluded, self.job_full = None, None
        self.semi, self.semi_report, self._semi_searched, self._semi_busy = [False] * len(self.products), [], set(), False
        self._semi_forced = set()
        self.cand = self._candidates()
        if self.unit not in self.cand["units"]:
            self.unit = ""
            self.rd, self._rd_unit = None, ""
        self._refresh_semi()

    # ---------------------------------------------------------------- 仮モーター（人が先に言う。2026-12-13）
    def product_said_list(self):
        """製品と同じ順の「製品のモーターと言った」。仮モーターの選びの中で、仮にしなかった製品も製品のモーター。"""
        if self.temp_on:
            return [m is None for m in (self.motors() or [])]
        return [bool(self.product_said)] * len(self.products)

    def motors(self):
        """製品と同じ順の、言ってある仮モーター（製品のモーターのままの製品は None）。仮モーターを言っていなければ None。"""
        if not self.temp_on:
            return None
        return [self.temp_by_kind.get(p.get("kind")) for p in self.products]

    def _candidates(self):
        """製品を載せられる号機。仮モーターを言った製品は、仮モーターの容量・電圧・型式（-D など）で絞る。"""
        if not self.products:
            return {"units": [], "assign": {}, "notes": []}
        ms = self.motors()
        if not ms or all(m is None for m in ms):
            return self.planner.candidates()
        try:
            rules = self.planner.motor_rules()
        except Exception:
            rules = None
        return TM.capable_units(self.planner.controllers(), TM.needs(self.products, ms), rules)

    def tm_items(self):
        if self._tm_items is None:
            try:
                self._tm_items = TM.load(self.planner.motor_table_path())
            except Exception:
                try:
                    self._tm_items = TM.load()
                except Exception:
                    self._tm_items = []
        return self._tm_items

    def temp_line(self):
        """帯や頁に出す「傾斜: 仮モーター αiF4/5000（273・40A）／回転: 製品のモーター」。言っていなければ ""。"""
        ms = self.motors()
        if not ms or all(m is None for m in ms):
            return ""
        parts = []
        for p, m in zip(self.products, ms):
            parts.append(f"{p.get('kind')}: " + ("製品のモーター" if m is None else "仮モーター " + TM.short(m)))
        return "／".join(parts)

    def connect_line(self):
        """号機の一覧の上に出す前提の一行。2軸でなければ ""。"""
        if not self.two_axis() or self.measure_tilt is None:
            return ""
        if self.connect_both:
            return "傾斜と回転の両方（2軸）をつなぐ前提で絞っています"
        k = "傾斜" if self.measure_tilt else "回転"
        p = next((x for x in self.products if x.get("kind") == k), {})
        return f"{k}だけ（{p.get('cap') or '容量不明'}×1軸）をつなぐ前提で絞っています"

    def _connect_pick(self, both):
        self.connect_both = bool(both)
        self._apply_connect()
        self._render_keep()

    def _measure_choice(self):
        """2軸: 今回測るのは傾斜か回転か。初めはどちらも選ばない（取り違えると、測る軸・取り外す軸・プログラム・保存の名前が全部違う）。"""
        from .easy_mode import ChoiceButton
        self._lab("今回測るのは、どちらですか（2軸の製品です）", "color:#17212B; font-size:15px; font-weight:bold;")
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(10)
        self.measure_btns = {}
        for val, text in ((True, "傾斜を測る"), (False, "回転を測る")):
            b = ChoiceButton(text, easy_art.choice_tilt(val), compact=True, row=True)
            b.setChecked(self.measure_tilt is val)
            b.clicked.connect(lambda _c=False, v=val: self._measure_pick(v))
            row.addWidget(b)
            self.measure_btns[val] = b
        self.extra.addLayout(row)
        if self.measure_tilt is None:
            g_ = self._lab("選ぶと「次へ」が押せます。両方測るときは、1つ目を測って保存したあとに、もう片方を測ります。", AMBER + " padding:3px 12px;")
            g_.setMinimumHeight(30)
            return
        if self._drive_kind():                         # 駆動装置は制御装置につながない（写真の見直し E3）
            return
        k = "傾斜" if self.measure_tilt else "回転"
        self._lab("今回、制御装置につなぐのは（号機の一覧は、これで絞ります）", "color:#17212B; font-size:15px; font-weight:bold;")
        row = QtWidgets.QHBoxLayout()
        self.connect_btns = {}
        for both, text in ((False, f"{k}だけつなぐ（1軸）"), (True, "両方つなぐ（2軸）")):
            on = bool(self.connect_both) is both
            b = QtWidgets.QPushButton(("✓ " if on else "") + text)
            b.setObjectName("back")
            b.setMinimumHeight(38)
            b.setCheckable(True)
            b.setChecked(on)
            if on:                                     # 選んでいる方は緑（灰色だと押せないように見えた。2026-12-12 本物の画面）
                b.setStyleSheet(SELECTED_QSS)
            b.clicked.connect(lambda _c=False, bb=both: self._connect_pick(bb))
            row.addWidget(b)
            self.connect_btns[both] = b
        row.addStretch(1)
        self.extra.addLayout(row)

    def _measure_pick(self, v):
        self.measure_tilt = bool(v)
        now = self.env.get("now") if isinstance(self.env, dict) else None
        if now is not None:                            # 1か所の入れ物にも書く（帯・測り方の頁はここを読む）
            now.set(tilt=bool(v))
        self._sync_host_tilt(bool(v))
        self._apply_connect()
        self._render_keep()                            # 押した所のまま（2026-12-12 本物の画面で一番上に戻っていた）
        for ms in (260, 400):                          # 下に出た「今回、制御装置につなぐのは」が見えるように
            QtCore.QTimer.singleShot(ms, self._reveal_choice)

    def _keep_bands(self):
        return []

    def _sync_host_tilt(self, tilt):
        """測る軸（回転／傾斜）を、主画面の測り方にも合わせる。製品の頁の「測る中身」は主画面の条件から出すので、
        傾斜を選んでも「回転分割・1周を10°ごと」と出ていた（2026-12-13 写真）。"""
        fn = self.env.get("set_mode_tilt") if isinstance(self.env, dict) else None
        if fn is None:
            return
        try:
            fn(bool(tilt))
        except Exception:
            pass

    # ---------------------------------------------------------------- 伝票番号が無いとき（修理品など）: 型式でさがす
    KATA_MAX = 30                                  # 札を並べる上限（多いときは型式を詳しく入れてもらう）

    def _kata_box(self):
        """型式で製品データを探して、使える可能性のあるものを札で並べる。札を押すと、それを使う（その先は伝票番号のときと同じ）。"""
        from . import product_search as PS
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(8)
        hd = QtWidgets.QLabel("伝票番号が無い時（修理品など）")      # 長い説明は、欄とボタンにマウスを乗せた時に出す（縦を詰める。2026-12-24 Fable）
        hd.setStyleSheet("font-size:14px; color:#475569; background:transparent;")
        row.addWidget(hd)
        # 測り方の頁で決めた型式を、初めから入れておく（2026-12-12 利用者「型式ぐらい入力されててもいいかな」。伝票番号が分かればそちらが先）
        e = QtWidgets.QLineEdit(getattr(self, "kata_query", "") or self._env_model())
        e.setObjectName("fld")
        e.setFixedWidth(220)
        e.setMinimumHeight(42)
        e.setToolTip("伝票番号が無いとき（修理品など）は、型式でさがせます。共有の製品データから、使えそうなものを並べます（読むだけです）。")
        e.setPlaceholderText("型式 例 RTV-231")
        e.returnPressed.connect(self._kata_search)
        row.addWidget(e)
        b = QtWidgets.QPushButton("型式でさがす")
        b.setObjectName("back")
        b.setFixedHeight(42)
        b.setToolTip(e.toolTip())
        b.setCursor(QtCore.Qt.PointingHandCursor)
        b.clicked.connect(lambda _c=False: self._kata_search())
        row.addWidget(b)
        row.addStretch(1)
        self.extra.addLayout(row)
        self.e_kata = e
        if getattr(self, "_kata_busy", False):
            b.setEnabled(False)
            self._kata_lab = self._lab(getattr(self, "_kata_prog_text", "") or "さがしています…（読むだけです）", AMBER)
            bar = QtWidgets.QProgressBar()
            bar.setVisible(False)
            self.extra.addWidget(bar)
            self._kata_bar = bar
            self._kata_prog_update()
            for ms in (30, 200):
                QtCore.QTimer.singleShot(ms, lambda w_=bar: self._kata_reveal(w_))
            return
        chk = QtWidgets.QCheckBox("選んだものを、この型式の標準にする（次から型式を入れるだけで入ります）")
        chk.setChecked(getattr(self, "kata_make_std", False))
        chk.toggled.connect(lambda on: setattr(self, "kata_make_std", bool(on)))
        chk.setStyleSheet(f"font-size:{self._fs(13)}px;")
        self.extra.addWidget(chk)
        res = getattr(self, "kata_res", None)
        picked = getattr(self, "kata_pick", None)
        if res is None and picked is not None and getattr(self, "kata_std_rec", None):     # 標準から入れた（一覧はまだ出していない）
            from . import model_standard
            lines = PS.card_lines(picked) if picked.get("axes") else [model_standard.label(self.kata_std_rec)]
            bt = QtWidgets.QPushButton("✓ " + "\n".join([model_standard.label(self.kata_std_rec)] + lines[1:]))
            bt.setObjectName("kata_std")
            bt.setStyleSheet("QPushButton{text-align:left; padding:8px 10px; border-radius:6px; "
                             f"font-size:{self._fs(14)}px; background:#DCFCE7; border:2px solid #16A34A; color:#1F2937;}}")
            self.extra.addWidget(bt)
            b2 = QtWidgets.QPushButton("選び直す（型式でさがした一覧を出す）")
            b2.setObjectName("back")
            b2.setCursor(QtCore.Qt.PointingHandCursor)
            b2.clicked.connect(lambda _c=False: self._kata_search())
            self.extra.addWidget(b2)
            return
        if res is None:
            return
        groups = res.get("groups") or []
        if not groups:
            self._lab(f"型式『{self.kata_query}』の製品データは見つかりませんでした", AMBER)
            # 行き止まりにしない（設計 A6）: 型式はこのまま、号機と測る軸を選んで、パラメータは書かずに進む
            self._lab("製品データなしで進むこともできます（パラメータは書かず、機械の今の設定のまま測ります）。測るのは:", GREY)
            row = QtWidgets.QHBoxLayout()
            for tilt, text in ((True, "傾斜を測る（データなし）"), (False, "回転を測る（データなし）")):
                b = QtWidgets.QPushButton(text)
                b.setObjectName("back")
                b.setMinimumHeight(40)
                if getattr(self, "_no_data", False) and self.products and bool(self._cond_state().get("tilt")) == tilt:
                    b.setStyleSheet(SELECTED_QSS)              # 押した方を選んだ色に（洗い出し B15）
                b.clicked.connect(lambda _c=False, tt=tilt: self._no_data_go(tt))
                row.addWidget(b)
            row.addStretch(1)
            self.extra.addLayout(row)
            return
        n_prod = sum(1 for g in groups if not g.get("source"))
        _nf = res.get("n_files", 0)
        self._lab(f"型式『{self.kata_query}』: {len(groups)} 通り"
                  + (f"（製品データ {_nf} 件を、中身の同じものでまとめました）" if _nf else "（特注パラメータの表から探しました）")
                  + "。使うものを押してください。上ほど型式が近く、件数の多いものです", GREY)
        if res.get("too_many"):
            self._lab(f"合うものが多いので、新しい伝票から {PS.MAX_DETAIL} 件だけ中身を読みました。型式を詳しく入れると全部出ます", AMBER)
        if picked is not None and not getattr(self, "_kata_all", False):     # 選んだあとは、選んだ札だけ（ほかは押すと出る）
            shown = [(groups.index(picked) if picked in groups else 0, picked)]
        else:
            shown = list(enumerate(groups[:self.KATA_MAX]))
        first = None
        for i, g in shown:
            lines = PS.card_lines(g)
            kl = self._kinds_line(g)
            if kl:
                lines.insert(len(lines) - 1, kl)
            if not g.get("fanuc", True):
                lines.append("ファナック以外なので、ここでは機械に入れられません")
            on = picked is g
            bt = QtWidgets.QPushButton(("✓ " if on else "") + "\n".join(lines))
            bt.setObjectName(f"kata{i}")
            bt.setCursor(QtCore.Qt.PointingHandCursor)
            bt.setEnabled(bool(g.get("fanuc", True)))
            bt.setStyleSheet("QPushButton{text-align:left; padding:8px 10px; border-radius:6px; "
                             f"font-size:{self._fs(14)}px; background:{'#DCFCE7' if on else '#FFFFFF'}; "
                             f"border:{'2px solid #16A34A' if on else '1px solid #CBD5E1'}; color:#1F2937;}}"
                             "QPushButton:disabled{color:#92400E; background:#FEF3C7;}")
            bt.clicked.connect(lambda _c=False, k=g: self._kata_use(k))
            self.extra.addWidget(bt)
            first = first or bt
        if len(shown) == 1 and picked is not None and len(groups) > 1 and not getattr(self, "_kata_all", False):
            b2 = QtWidgets.QPushButton(f"ほかの候補も見る（{len(groups) - 1} 通り）")
            b2.setObjectName("back")
            b2.setCursor(QtCore.Qt.PointingHandCursor)
            b2.clicked.connect(lambda _c=False: self._kata_show_all())
            self.extra.addWidget(b2)
        elif len(groups) > self.KATA_MAX and len(shown) > 1:
            self._lab(f"ほか {len(groups) - self.KATA_MAX} 通り。型式を詳しく入れると絞れます", GREY)
        if first is not None and getattr(self, "_kata_scroll", False):      # 探したら・選んだら、札が見える所まで右の札を動かす
            self._kata_scroll = False
            for ms in (30, 200, 600):                  # 会社PCは並べるのに時間がかかる（30ms だけでは動かなかった）
                QtCore.QTimer.singleShot(ms, lambda b=first: self._kata_reveal(b))

    def _kata_reveal(self, b):
        """札の上の説明（何通りか）から見えるように、右の札を縦に動かす（並べ終わって大きさが決まってから）。"""
        try:
            if not self.right_w.isAncestorOf(b):          # 画面がもう描き直された（札は片づけ済み）
                return
            self.right_w.layout().activate()
            y = b.mapTo(self.right_w, QtCore.QPoint(0, 0)).y()
            sb = self.right_scroll.verticalScrollBar()
            sb.setValue(max(0, min(sb.maximum(), y - 70)))
        except RuntimeError:
            pass

    def _kata_show_all(self):
        self._kata_all = True
        self._kata_scroll = True
        self._render()

    def _kata_search(self):
        q = self.e_kata.text().strip() if getattr(self, "e_kata", None) is not None else ""
        if not q:
            self._msg("型式を入れてください", AMBER)
            return
        self.kata_query, self.kata_res, self._kata_busy = q, None, True
        self._kata_prog_text = ""
        if self.products:                                  # 前に決めた製品を残さない（2026-12-12 本物の画面: ZZZ-99 で見つからないのに TWA-200 のまま次へ進めた）
            self.products, self.products_all, self._filtered = [], [], False
            self.measure_tilt, self.connect_both = None, False
            self.cand = {"units": [], "assign": {}, "notes": []}
            self.unit = ""
            self.job, self.rows = None, []
        self._kata_gen = getattr(self, "_kata_gen", 0) + 1
        gen = self._kata_gen
        self._render()

        def prog(n, total):
            from .product_pick_ui import progress_text
            try:
                self.progress_sig.emit("kata:" + progress_text(n, total))
            except RuntimeError:
                pass

        def work():
            return self.planner.search_model(q, cancel=lambda: gen != self._kata_gen, progress=prog)

        def done(res):
            if gen != self._kata_gen:
                return
            self._kata_busy = False
            self.lbl_prog.setText("")
            if not isinstance(res, dict) or "__error__" in res:
                self.kata_res = {"groups": []}
                self._render()
                self._msg("製品データを読めませんでした: " + str((res or {}).get("__error__") if isinstance(res, dict) else ""), RED)
                return
            self.kata_res = res
            self._kata_all, self._kata_scroll = False, True
            self._render()
            if not (res.get("groups") or []):             # 見つからない: 下の「データなしで進む」が見えるように
                self._reveal_later()
        self._spawn(work, done)

    def _model_entry(self, model):
        from . import model_standard
        self.kata_query = model
        rec, g = self.planner.standard(model)
        if g is not None:
            self.kata_res, self.kata_std_rec = None, rec
            self._kata_use(g, from_std=True)
            self._msg(f"{model_standard.label(rec)} を入れました。ちがうときは「選び直す」を押してください", GREENB)
            return
        self.kata_std_rec = None
        self._render()
        if getattr(self, "e_kata", None) is not None:
            self.e_kata.setText(model)
        if rec is not None:
            self._msg(f"{model_standard.label(rec)} のデータが見つかりません。一覧から選び直してください", AMBER)
        self._kata_search()

    def _env_model(self):
        """測り方の頁で決めた型式（主画面の型式）。無ければ ""。"""
        try:
            m = self.env.get("model") or (self.env["model_fn"]() if self.env.get("model_fn") else "")
        except Exception:
            m = ""
        return str(m or "").strip()

    def _no_data_go(self, tilt):
        """製品データなしで進む: 型式は入れたもの、種別は人が選んだもの。号機は一覧のほかの号機から選ぶ。"""
        model = str(getattr(self, "kata_query", "") or "").strip()
        prod = {"kind": "傾斜" if tilt else "回転", "cap": "", "voltage": "", "motor_id": "", "model": model,
                "motor": "", "name": "", "values": {}, "gear": None, "path": ""}
        self.kata_pick, self.seiban = None, ""
        self._from_model = True
        self._set_products([prod])
        self._no_data = True
        self.cand = {"units": [], "assign": {}, "notes": ["製品データが無いので、容量で号機を絞っていません"]}
        if model and self.env.get("set_model"):
            self.env["model"] = model
            self.env["set_model"](model)
        self._render()

    def _kata_use(self, g, from_std=False):
        """選んだ1行を使う。伝票番号で探したときと同じところから先へ（合う号機の一覧 → 人が選ぶ → つなぐ → 軸は自動）。"""
        self.kata_pick = g
        self._from_model = True                            # 型式から選んだ: 同じ型式で値が分かれる番号は、初めは書かない（設計 I3）
        self._kata_all, self._kata_scroll = False, True
        if not from_std:
            self.kata_std_rec = None
            if getattr(self, "kata_make_std", False):       # この型式の標準にする（既定は外す 2026-12-12 利用者: 1回押しただけで標準にしない）
                try:
                    self.kata_std_rec = self.planner.register_standard(g)
                except OSError:
                    self.kata_std_rec = None
        self.seiban = str(g.get("seiban") or "")
        self._set_products(self.planner.use_group(g))
        if self.products and not g.get("source"):
            self._msg(f"もとの受注伝票 {self.seiban} の製品データを使います"
                      + (f"（同じ中身 {g['count']}件のうち、いちばん新しいもの）" if g.get("count", 1) > 1 else ""), GREENB)
        elif self.products:
            from . import product_search as PS
            self._msg(f"{PS.source_text(g)} の値を使います", GREENB)

    def _kinds_line(self, g):
        """候補の札の1行: この型式に登録してある測り方（種類）。モーターか駆動装置かは製品データに無いので、登録から出す。"""
        fn = self.env.get("kinds_of_model") if isinstance(self.env, dict) else None
        model = str(g.get("model") or "").strip()
        if fn is None or not model:
            return ""
        parts = []
        kinds = {str(a.get("kind") or "") for a in (g.get("axes") or [])} or {"回転"}
        for k in ("傾斜", "回転"):
            if k not in kinds:
                continue
            try:
                ks = fn(model, k == "傾斜")
            except Exception:
                ks = []
            parts.append(f"{k} " + ("・".join(ks) if ks else "登録なし"))
        return "測り方の登録: " + "／".join(parts) if parts else ""

    def _show_products(self):
        nod = bool(getattr(self, "_no_data", False))
        for p in self.products:
            if nod:                                    # 製品データなし: 「入りました」の緑にしない（写真の見直し E7）
                self._lab(f"{p['kind']}　製品データなし", "background:#EEF1F4; color:#5A6876; border-radius:10px; padding:8px 12px; font-size:15px; font-weight:bold;")
                continue
            g_ = self._lab(f"● {p['kind']}　{p['cap'] or '容量不明'}　{p['voltage']}　{p['name']}", GREENB + " padding:3px 12px;")
            g_.setFixedHeight(34)
        try:                                           # 間違うと壊れるモーター（バッテリーレス・ブレーキ付きなど）は、製品が決まった直後に大きく出す
            from . import cautions
            if nod:                                    # 製品データが無い: モーターが分からないので、黄で1行（黙らない）
                self._lab("⚠ " + cautions.NO_DATA_TEXT, AMBER)
            ms_ = self.motors() if hasattr(self, "motors") else None
            usage_ = "temp" if (ms_ and any(m is not None for m in ms_)) else ("drive" if self._drive_kind() else "product")
            for c in cautions.cautions_for([] if nod else self.products, usage_):
                self._lab(("⛔ " if c["level"] == "stop" else "⚠ ") + c["title"] + "\n" + c["body"], RED if c["level"] == "stop" else AMBER)
        except Exception:                              # noqa: BLE001
            pass
        models = sorted({p["model"] for p in self.products if p["model"]})
        if models:
            tip_ = "型式: " + "・".join(models) + ("（手で入れた型式です。製品データはありません）" if getattr(self, "_no_data", False) else "（製品のデータから入れました）")
            try:                                       # 型式は欄にもう出ている。同じ文は欄にマウスを乗せた時に出す（縦を詰める。2026-12-24 Fable）
                self.e_kata.setToolTip(tip_ + "\n" + self.e_kata.toolTip())
            except (AttributeError, RuntimeError):
                self._lab(tip_, GREY)
        self._semi_choices()

    # ---------------------------------------------------------------- 位置を読む検出器（フルクロの製品だけ）
    def _axes_hint(self):
        """いま分かっている軸の文字（決めた軸 → 号機の割り当て → 無ければ空）。"""
        if self.rows and all(r["axis"] for r in self.rows):
            return [r["axis"] for r in self.rows]
        return list(self.cand["assign"].get(self.unit) or []) if self.unit else []

    def _refresh_semi(self):
        """製品ごとのフルクロ判定と変換の見込みを取り直す（号機・軸が分かっていれば、その BASIC と軸で）。"""
        try:
            self.semi_opts = self.planner.semi_options(self.unit, self._axes_hint()) if self.products else []
        except Exception:
            self.semi_opts = []
        if len(self.semi) != len(self.products):
            self.semi = [False] * len(self.products)
        self._pref_semi()

    def _pref_semi(self):
        """連続測定がセミクロの工程を測るとき（env["semi_pref"]）: フルクロの製品の「位置を読む検出器」を、初めから
        「セミクロにする」にしておく（選ぶのは今までと同じ画面。人が「製品どおり」に直すことはできる）。1製品に1回だけ。"""
        if not (self.env.get("semi_pref") or self._chose_semi_kind()):
            return
        for i, o in enumerate(list(self.semi_opts)):
            if i in self._semi_forced or not o.get("full"):
                continue
            self._semi_forced.add(i)
            if not o.get("stop"):
                self._set_semi(i, True)

    def _chose_semi_kind(self):
        """測り方の頁（「測り方を確かめる」）でセミクロの種類を選んで来たとき。フルクロの製品でも、検出器を「セミクロにする」にしておく
        （しないと、機械はフルクロの値のまま・測り方の頁がフルに揺れた。2026-12-25）。"""
        fn = self.env.get("chosen_kind_fn")
        if fn is None or not self.products:
            return False
        from . import kind_runtime as KR
        try:
            tilt = bool(self.measure_tilt) if self.two_axis() else bool(WP.decide_kind([p["kind"] for p in self.products])[0])
            return (fn(tilt) or "") in KR.SEMI_KINDS
        except Exception:
            return False

    def semi_on(self, i):
        """製品 i を、実際にセミクロにするか（選んでいて、変換できるとき）。"""
        return bool(i < len(self.semi) and self.semi[i] and i < len(self.semi_opts)
                    and self.semi_opts[i]["full"] and not self.semi_opts[i]["stop"])

    def _semi_choices(self):
        """フルクロの製品ごとに「位置を読む検出器」の選び。既定は製品どおり。フルクロでない製品には出さない。"""
        if not any(o["full"] for o in self.semi_opts):
            return
        for i, o in enumerate(self.semi_opts):
            if not o["full"]:
                continue
            row = QtWidgets.QHBoxLayout()
            lb = QtWidgets.QLabel(f"{o['kind']}　位置を読む検出器")
            lb.setStyleSheet(f"font-size:{self._fs(15)}px; font-weight:bold;")
            cmb = QtWidgets.QComboBox()
            cmb.setObjectName(f"semi{i}")
            cmb.addItem("製品どおり", False)
            cmb.addItem("セミクロにする（社内用）", True)
            cmb.setCurrentIndex(1 if self.semi[i] else 0)
            cmb.setStyleSheet(f"font-size:{self._fs(15)}px; padding:2px 8px;")    # 小さい字で読めなかった（2026-12-12 本物の画面）
            cmb.setMinimumHeight(34)
            if o["stop"]:
                cmb.model().item(1).setEnabled(False)            # 変換できない製品は、セミクロを選べない
            cmb.currentIndexChanged.connect(lambda _i, k=i, c=cmb: self._set_semi(k, bool(c.currentData())))
            row.addWidget(lb)
            row.addWidget(cmb)
            row.addStretch(1)
            self.extra.addLayout(row)
            if o["stop"]:
                self._lab(f"セミクロにはできません: {o['stop']}。製品どおりで書きます", AMBER)
            elif self.semi[i] and self._semi_busy:
                self._lab("同じ型式のフルクロ・セミクロの製品データを探しています…（読むだけです）", GREY)
            elif self.semi[i]:
                self._lab(f"セミクロに変換して書きます（根拠: {o['basis']}）。客先へ出すものではありません", GREY)

    def _rz_skip_pages(self):
        """連続測定の2回目: 1回目に答えた 伝票番号・何で回すか は聞き直さない（頁を飛ばす。「ひとつ前」で戻れる）。
        同じ型式のフル/セミの組を探している最中は、終わってから飛ばす。"""
        if self._semi_busy:
            self._rz_skip_pending = True
            return
        self._rz_skip_pending = False
        if self.page == "order" and not (self.two_axis() and self.measure_tilt is None):
            self._how_touched = True
            self._how_choose(getattr(self, "_how_pre", "unit"))
            if self.page == "kind" and self.b_main.isEnabled():      # 測り方（種類）は、連続測定の予定で決まっている
                self._main()

    def _set_semi(self, i, on):
        if i >= len(self.semi) or self.semi[i] == on:
            return
        if on and i < len(self.semi_opts) and self.semi_opts[i]["stop"]:     # 変換できない製品は、選びを受けない
            self._render()
            return
        self.semi[i] = on
        self.job, self._job_error, self.semi_report = None, "", []                    # 選びを替えたら、書く中身は作り直し
        if on and i not in self._semi_searched:
            self._semi_searched.add(i)
            self._semi_busy = True
            self._render()

            def work():
                return self.planner.find_pairs(i)

            def done(hit):
                self._semi_busy = False
                if isinstance(hit, dict) and "__error__" not in hit:
                    self.planner.set_pairs(i, hit)
                self._refresh_semi()
                self._render()
                if getattr(self, "_rz_skip_pending", False):
                    self._rz_skip_pages()
            self._spawn(work, done)
            return
        self._refresh_semi()
        self._render()

    def _semi_notes(self, lay=None):
        """決まったこと・書く画面に出す、セミクロの文。選んだ製品ごと。"""
        lines = M.semi_lines(self.semi_report)
        for ln in lines:
            self._lab(ln, GREENB if "変換して書きます" in ln else AMBER, lay)
        return lines

    def _search(self):
        if getattr(self, "e_seiban", None) is None or self.page != "order":      # 伝票番号の欄は「次の頁」。先に「何で回しますか」にいるときに呼ばれても落とさない
            if self.page == "how":
                self._main()
            if getattr(self, "e_seiban", None) is None:
                return
        sb = self.e_seiban.text().strip()
        if not sb:
            self._msg("受注伝票番号を入れてください", AMBER)
            return
        from . import model_standard
        if model_standard.looks_like_model(sb):            # 伝票番号の無い在庫品: 型式の標準 → 無ければ型式でさがす
            self._model_entry(sb)
            return
        self.seiban = sb
        self.kata_pick = None
        self.kata_res = None                               # 前の「型式でさがす」の結果（見つからない・札）を残さない（2026-12-12 本物の画面）
        self._from_model = False                           # 伝票番号から: 初めは伝票どおり全部書く（設計 I4）
        if self.sync:                                      # 試験用: その場で
            self._set_products(self.planner.search(sb))
            return
        # 共有フォルダを読むので数秒かかる → 裏で読み、「検索中なのでお待ちください」と どこを・何件目・経過・あと何秒 を出す。画面は止めない
        from . import search_wait
        self._sb_err = ""
        self._sb_gen = getattr(self, "_sb_gen", 0) + 1      # 押し直し・番号の書き換え・窓を閉じた時、古い結果は入れない
        gen = self._sb_gen
        if getattr(self, "_sb_wait", None) is None:
            self._sb_wait = search_wait.SearchWait(_MsgLabel(self), "seiban_search", parent=self)
        elif self._sb_wait.running:
            self._sb_wait.finish(remember=False)
        self._sb_wait.start(f"受注伝票番号『{sb}』の製品データの場所を調べています")
        w = self.planner.w
        pd, cd = w._abs_dir("param_product_dir"), w._abs_dir("param_custom_dir")

        relay = search_wait.make_relay()                   # 窓が先に閉じても裏から安全に知らせられる受け口
        relay.prog.connect(lambda g, wh, d, t: self._on_progress(f"seiban:{g}\t{wh}\t{d}\t{t}"))

        def work():
            try:
                w.prefetch_seiban(sb, pd, cd, lambda wh, d, t: relay.prog.emit(gen, wh, d, t))
            finally:
                relay.done.emit(gen, sb, "")               # 受け口を片づける
            return None

        def done(res):
            if gen != self._sb_gen or sb != self.seiban:
                return                                     # 押し直された／番号が変わった: 古い結果は捨てる
            self._sb_wait.finish()
            self._msg("", "")
            if isinstance(res, dict) and res.get("__error__"):
                self._sb_err = f"探せませんでした: {res['__error__']}"
                self._render()
                self._msg(self._sb_err, RED)
                return
            try:
                w._refresh_cidx_note()
            except Exception:
                pass
            self._set_products(self.planner.search(sb))
            pa, self._preset_after = getattr(self, "_preset_after", None), None
            if pa and pa[0] == sb:                         # もどって来た時の続き（選びを入れ直し、種類の頁へ）
                try:
                    pa[1]()
                except Exception:
                    pass
        self._spawn(work, done)

    def _set_products(self, products):
        """製品が決まった（伝票番号で探した／型式で選んだ）。合う号機の候補を出し直す。"""
        self._forced_kind = {}
        self._sb_err = ""
        self._no_data = False
        self.products = products
        if getattr(self, "seiban", "") and not getattr(self, "_from_model", False) and self.env.get("note_product"):    # 型式で選んだ時の番号は、もとのデータの番号
            self.env["note_product"]((products[0].get("model") if products else ""), self.seiban)
        self.temp_on, self.temp_by_kind = False, {}        # 製品が変わったら、仮モーターは言い直す
        self.products_all = list(products)                 # 2軸の製品の両方（つなぐ軸を絞っても、こちらは残す）
        self.connect_both = False                          # 2軸の製品で、今回つなぐのは測る軸だけ（初め）。両方なら True
        self._filtered = False
        self.measure_tilt = None                           # 製品が変わったら、測る方は選び直す
        self.job, self.rows, self._job_error = None, [], ""
        self.excluded, self.job_full, self.soft = None, None, M.SOFT_DEFAULT
        self.semi, self.semi_report, self._semi_searched, self._semi_busy = [False] * len(self.products), [], set(), False
        self._semi_forced = set()
        self.cand = self._candidates()
        if self.unit not in self.cand["units"]:             # 製品を替えて、選んでいた号機が合わなくなった
            self.unit = ""
            self.rd, self._rd_unit = None, ""
        now = self.env.get("now") if isinstance(self.env, dict) else None
        mt = now.tilt if (now is not None and now.model and now.tilt is not None) else (self.env.get("mode_tilt") if isinstance(self.env, dict) else None)
        if self.products and not self.two_axis():          # 1軸の製品: 製品の軸で測る。主画面の測り方も合わせる
            try:
                self._sync_host_tilt(bool(WP.decide_kind([p["kind"] for p in self.products])[0]))
            except Exception:
                pass
        if mt is not None and self.products and self.two_axis():
            # 測り方の頁で回転分割／傾斜分割を決めてから来た: その方を使い、聞き直さない（2026-12-12 利用者）
            self.measure_tilt = bool(mt)
            try:
                self._apply_connect()
            except Exception:
                pass
        self._refresh_semi()
        if not self.products:
            self._render()
            other = list(getattr(self.planner, "other_systems", []) or [])
            if other:
                self._msg(f"この番号の製品は {'・'.join(other)} 用です。ここ（FANUC の製品だけ）では機械に入れられません。"
                          "下の「型式でさがす」→「製品データなしで進む」で型式を入れると、測り方・規格は引けます。"
                          "パラメータは、パラメータ表（紙）を見ながら機械で打ちます。", AMBER)
                if self.env.get("params_manual"):        # 言うだけでなく、切り替えるボタンを出す（洗い出し A7）
                    self._btn("パラメータは手で打つ（この画面を閉じて進む）", self.env["params_manual"], "back")
            elif not getattr(self.planner, "data_folder_seen", lambda: True)():
                # 置き場所が見えない: 「無い」と言わない（無いのか見えないのか分からなくなる）
                self._msg("製品データの置き場所（共有サーバー）が見えません。LAN ケーブル・K: ドライブがつながっているか確かめて、"
                          "もう一度「さがす」を押してください。つながらないときは、下の「型式でさがす」→「製品データなしで進む」で進めます", RED)
            else:
                self._msg("この番号の製品データが見つかりません（FANUC の製品だけ、ここでは使えます）。"
                          "番号を確かめるか、下の「型式でさがす」で型式から選んでください", RED)        # 行き止まりにしない（見直し 12）
            return
        models = [p["model"] for p in self.products if p["model"]]
        if models and self.env.get("set_model"):
            self.env["model"] = models[0]
            self.env["set_model"](models[0])
        self._render()
        self._reveal_later()                               # さがした下の「今回測るのは」・測り方の札まで送る（2026-12-12 隠れていて次へが押せない訳が見えなかった）

    def _reveal_later(self):
        for ms in (60, 250, 800):                          # 型式でさがすの札を見せる送り（600ms まで）より後にも
            QtCore.QTimer.singleShot(ms, self._reveal_choice)

    def _reveal_choice(self):
        """製品の頁で、いま人が選ぶ所が見えるように送る。2軸で測る方がまだなら、その札。それ以外は下の端（つなぐ軸・種類・測り方）まで。"""
        try:
            if self.page != "order":
                return
            self.right_w.layout().activate()
            mb = getattr(self, "measure_btns", {}) or {}
            w = None
            if self.two_axis() and self.measure_tilt is None and mb.get(True) is not None:
                w = mb[True]
            # 測る方を選んだあとは下の端へ（つなぐ軸・測定の種類まで見える。つなぐ軸で止めると、種類を選ぶ所が隠れていた）
            if w is not None and self.right_w.isAncestorOf(w):
                self.right_scroll.ensureWidgetVisible(w, 0, 60)
            else:
                sb = self.right_scroll.verticalScrollBar()
                if sb.maximum() > 48:                      # はみ出しがわずかなときは動かさない（上の見出しが半分切れていた）
                    sb.setValue(sb.maximum())
        except (RuntimeError, AttributeError):
            pass

    def _show_current_unit(self, lst):
        try:
            it = lst.currentItem()
            if it is not None:
                lst.scrollToItem(it, QtWidgets.QAbstractItemView.PositionAtCenter)
                par = lst.parentWidget()                   # 一覧が外の枠の下に隠れているときは、外の枠も一覧が見える所まで動かす（小さい画面）
                while par is not None and not isinstance(par, QtWidgets.QScrollArea):
                    par = par.parentWidget()
                if par is not None:
                    par.ensureWidgetVisible(lst, 0, 0)
        except RuntimeError:
            pass

    def _after_order(self):
        """製品が決まった。合う号機の一覧を出す（選ぶのは人）。駆動装置で測るときは、号機を使わない頁へ。
        先に「何で回しますか」に答えてあれば（how_first）、その答えで先へ進む。"""
        if getattr(self, "_how_first_on", False) and getattr(self, "_how_touched", False):
            self._how_choose(getattr(self, "_how_pre", "unit"))
            return
        self._go(MP.after("order", how_first=False))

    # ---------------------------------------------------------------- ② 何で回しますか（社内の号機／駆動装置／そのほか。案5）
    def _how_kinds(self):
        """左の絵に出す製品: 2軸で測る方を選んでいるときは、その1つだけ（測らない方に印を付けない）。"""
        ps = list(self.products)
        try:
            if self.two_axis() and self.measure_tilt is not None and not self.connect_both:
                one = [p for p in ps if (p["kind"] == "傾斜") == bool(self.measure_tilt)]
                if one:
                    return one
        except Exception:
            pass
        return ps

    def _measured_kinds(self):
        """緑のチェックを付ける種別: 2軸で、測る方だけつなぐなら、その方だけ。"""
        try:
            if self.two_axis() and self.measure_tilt is not None and not self.connect_both:
                return {"傾斜" if self.measure_tilt else "回転"}
        except Exception:
            pass
        return {str(p.get("kind") or "") for p in self.products}

    def _page_how(self):
        """製品が決まったあと、1回だけ聞く。4つの道を同じ形で並べ、選んだものに ✓ を付ける。下の「次へ」で進む
        （選ぶだけでは進まない）。各道の下に、つなぐ・書く・送るをするかを1行で書く。"""
        self._set_bands([])
        pre = "drive" if self._drive_kind() else ("temp" if self.temp_on else "unit")
        if getattr(self, "_how_pre", None) in ("unit", "temp", "drive", "other") and getattr(self, "_how_touched", False):
            pre = self._how_pre
        self._how_pre = pre
        self.art.set_svg(easy_art.kinds([(p["kind"], "") for p in self._how_kinds()], ok=False))
        self.b_main.setText("次へ ▶")
        self.b_main.setEnabled(not self._busy)
        self.lbl_title.setText("今回、テーブルを何で回しますか？")
        self.lbl_text.setText("1つ選んで「次へ」を押します。選んだものに合わせて、このあとの手順が変わります。")
        self.lbl_text.setVisible(True)
        pm = "・".join(dict.fromkeys(str(p.get("motor") or "") for p in self.products if p.get("motor")))
        opts = (("unit", "社内の号機 ＋ 製品のモーター",
                 "つなぐ → パラメータを書く → プログラムを送る。" + (f"モーターは製品のもの（{pm}）。" if pm else "")),
                ("temp", "社内の号機 ＋ 社内の仮モーター",
                 "つなぐ → 書く → 送る。モーターは社内のものを付けて回す（次の頁でリストから選ぶ。機番の末尾は I）。"),
                ("drive", "駆動装置（モーターと制御装置のセット）",
                 "つなぐ・書く・送るはしません。セットなので、社内の号機は使いません。"),
                ("other", "つながない制御装置（オークマ・ブラザー・メルダス・客先）・機械にもう入っている",
                 "つなぐ・書く・送るはしません。プログラムは画面に出します。操作盤で打ってください。書き方はファナックと同じです。"))
        self._how_btns = {}
        for key, head, sub in opts:
            box = easy_look.OptionCard(self._fs(15), self._fs(12), sub)
            box.setToolTip(sub)
            box.clicked.connect(lambda _c=False, k=key: self._how_pick(k))
            self.extra.addWidget(box)
            self._how_btns[key] = (box, head)
        self._how_style()

    def _how_style(self):
        for key, (box, head) in self._how_btns.items():
            box.set_state(key == self._how_pre, head)

    def _how_pick(self, key):
        if self._busy or self._writing:
            return
        self._how_pre, self._how_touched = key, True
        self._how_style()

    def _how_choose(self, key):
        if self._busy or self._writing:
            return
        if key == "other":
            self._manual_start()                                 # 機械に書かない・送らない。画面を見て手で打つ頁へ（2026-12-14）
            return
        self._manual_off()
        was = self.temp_on
        self.temp_on = key == "temp"
        self.product_said = key == "unit"
        if was != self.temp_on:                                # 号機の候補・決めた軸は、モーターが変われば作り直す
            self._motor_changed()
        want = "セミ・駆動装置" if key == "drive" else None
        if key == "drive" and not self._drive_kind():
            try:
                self._prog_set_kind(want, self._prog_tilt_now())
            except Exception:
                pass
        elif key in ("unit", "temp") and self._drive_kind():   # 駆動装置を選んでいたが、社内の号機で測る: モーターに選び直す
            try:
                self._prog_set_kind("セミ・モーター", self._prog_tilt_now())
            except Exception:
                pass
        # 次の頁は easy_machine_pages が決める（流れ図と同じ関数）。社内の号機は、次に測定の種類と測り方を決める。
        # 種類を選べない所（覚える先が無い）では、その頁は飛ばす
        self._go(MP.after("how", key=key, set_kind=bool(self.env.get("set_kind") and self.env.get("chosen_kind_fn")),
                          has_products=True, how_first=False))

    def _page_kind(self):
        """何で回すかを決めたあと: 測定の種類（モーター／フルクロ等）と測り方（登録）を決める。決めると「次へ」が押せる。"""
        self._set_bands([])
        self.art.set_svg(easy_art.kinds([(p["kind"], "") for p in self._how_kinds()], ok=False))
        self.lbl_title.setText("測定の種類と、測り方を決めます")
        self.lbl_text.setText("")
        self.lbl_text.setVisible(False)
        self.b_main.setText("次へ ▶")
        self._cond_box()
        self.b_main.setEnabled(bool(self.products) and not self._semi_busy and not self._kind_missing() and not self._busy)

    def _motor_changed(self):
        """製品のモーター／仮モーターの選びが変わった。号機の候補と、決めた軸・書く中身を作り直す（選んだ号機は、合えば残す）。"""
        self.job, self.rows, self._job_error = None, [], ""
        self.excluded, self.job_full = None, None
        self.cand = self._candidates()

    # ---------------------------------------------------------------- ② 仮モーターをリストから選ぶ（2026-12-13）
    def _page_motor(self):
        """付けた仮モーターを、製品ごと（2軸なら傾斜・回転それぞれ）にリストから選ぶ。
        リスト: 前に選んだもの → 社内の号機の軸に入っているモーター → モーター番号表の全部。容量は表にあるものだけ（無ければ容量不明）。"""
        self._set_bands([])
        self.art.set_svg(easy_art.kinds([(p["kind"], "仮モーター" if self.temp_by_kind.get(p["kind"]) is not None else "")
                                         for p in self.products], ok=self._motor_ready()))
        self.lbl_title.setText("付けた仮モーターを選んでください")
        self.lbl_text.setText("製品のモーターの代わりに付けた、社内のモーターです。モーターの銘板の型式（例 αiF4/5000）で探せます。"
                              "選んだモーターの容量で、使える号機を絞ります。")
        self._lab("なぜ: モーターが違うと、合うアンプ（号機の軸）が変わります。機械のモーター番号（2020）は、機械に入っている値のまま使い、製品の番号は書きません。",
                  f"color:#5A6876; font-size:{self._fs(13)}px;")
        e = QtWidgets.QLineEdit(self._tm_query)
        e.setObjectName("fld")
        e.setPlaceholderText("型式か番号で絞る（例 4/5000・273）")
        e.setClearButtonEnabled(True)
        e.textEdited.connect(self._motor_filter)
        self.extra.addWidget(e)
        self.e_tm = e
        self.lst_tm = {}
        recent = (self.settings.get(TM.RECENT_KEY) or []) if hasattr(self.settings, "get") else []
        two = len(self.products) > 1
        for p in self.products:
            kind = p["kind"]
            cur = self.temp_by_kind.get(kind, "none")
            pm = str(p.get("motor") or "")
            self._lab(f"{kind}に付けたモーター" + (f"（製品のモーターは {pm}" + (f"・{p['cap']}" if p.get("cap") else "") + "）" if pm else ""),
                      f"color:#17212B; font-size:{self._fs(15)}px; font-weight:bold;")
            lst = QtWidgets.QListWidget()
            lst.setObjectName("temp_motors")
            lst.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
            lst.setStyleSheet(f"QListWidget{{font-size:{self._fs(16)}px; border:1px solid #D5DBE1; border-radius:8px;}}"
                              f"QListWidget::item{{padding:5px 10px;}} QListWidget::item:selected{{background:#DCEBFF; color:#16324F;}}")

            def add(text, data, sel=False, lst=lst):
                it = QtWidgets.QListWidgetItem(text)
                if data is None:
                    it.setFlags(QtCore.Qt.NoItemFlags)
                else:
                    it.setData(QtCore.Qt.UserRole, data)
                lst.addItem(it)
                if sel:
                    lst.setCurrentItem(it)
            if two:                                            # 2軸: 片方だけ仮モーターのことがある
                add("製品のモーターのまま（この軸は仮モーターではありません）", "product", cur is None)
            for head, items in TM.sections(self.tm_items(), recent, self._tm_query, prefer_cap=str(p.get("cap") or ""),
                                           prefer_voltage=str(p.get("voltage") or "")):
                add(f"── {head} ──", None)
                for m in items:
                    add(TM.label(m), m["no"], isinstance(cur, dict) and cur.get("no") == m["no"])
            add("── リストに無いとき ──", None)
            add("リストに無い・分からない（つないで、機械に入っているモーター番号のまま測ります）", TM.UNKNOWN_NO,
                isinstance(cur, dict) and not cur)
            rows = min(max(lst.count(), 3), 6 if two else 9)
            lst.setFixedHeight(rows * int(self._fs(34)) + 12)
            lst.currentItemChanged.connect(lambda c, _p, k=kind: self._motor_pick(k, c.data(QtCore.Qt.UserRole)) if c is not None else None)
            self.extra.addWidget(lst)
            self.lst_tm[kind] = lst
            if lst.currentItem() is not None:
                for ms in (0, 60):
                    QtCore.QTimer.singleShot(ms, lambda l_=lst: self._show_current_unit(l_))
        self.lbl_tm = self._lab(self._motor_summary(), AMBER)
        self.b_main.setText("号機の一覧へ ▶")
        self.b_main.setEnabled(self._motor_ready() and not self._busy)

    def _motor_ready(self):
        """製品ごとに選んであり、少なくとも1つは仮モーターか。"""
        ks = [p["kind"] for p in self.products]
        return bool(ks) and all(k in self.temp_by_kind for k in ks) and any(self.temp_by_kind[k] is not None for k in ks)

    def _motor_summary(self):
        ks = [p["kind"] for p in self.products]
        if not all(k in self.temp_by_kind for k in ks):
            return "リストから、付けた仮モーターを選んでください" + ("（傾斜・回転のそれぞれ）" if len(ks) > 1 else "")
        if not any(self.temp_by_kind[k] is not None for k in ks):
            return "どの軸も「製品のモーターのまま」です。仮モーターを使わないときは、ひとつ前で「社内の号機 ＋ 製品のモーター」を選んでください"
        line = self.temp_line()
        unknown = [p["kind"] for p in self.products if isinstance(self.temp_by_kind.get(p["kind"]), dict)
                   and not (self.temp_by_kind[p["kind"]] or {}).get("cap")]
        return ("選んだもの　" + line
                + ("　※ " + "・".join(unknown) + "の仮モーターは容量が分からないので、号機は容量で絞りません（全部の号機から選びます）" if unknown else ""))

    def _motor_pick(self, kind, data):
        if data is None:
            return
        self.temp_by_kind[kind] = None if data == "product" else TM.find(self.tm_items(), data)
        self._motor_changed()
        try:
            self.lbl_tm.setText(self._motor_summary())
            self.b_main.setEnabled(self._motor_ready() and not self._busy)
        except (RuntimeError, AttributeError):
            pass

    def _motor_filter(self, text):
        self._tm_query = str(text or "")
        self._render_keep()
        try:
            self.e_tm.setFocus()
            self.e_tm.setCursorPosition(len(self._tm_query))
        except (RuntimeError, AttributeError):
            pass

    def _drive_kind(self):
        """測る軸の種類が「駆動装置」か。駆動装置はモーターと制御装置がセットなので、社内の号機は使わない（2026-12-12 利用者）。"""
        fn = self.env.get("chosen_kind_fn") if isinstance(self.env, dict) else None
        if fn is None or not self.products:
            return False
        try:
            tilt = bool(self.measure_tilt) if self.two_axis() else bool(WP.decide_kind([p["kind"] for p in self.products])[0])
            return fn(tilt) == "セミ・駆動装置"
        except Exception:
            return False

    # ---------------------------------------------------------------- ② 駆動装置で測る（号機を使わない）
    def _page_drive(self):
        self._set_bands([])
        self.art.set_svg(easy_art.kinds([(p["kind"], "駆動装置") for p in self.products], ok=True))
        self.lbl_title.setText("駆動装置で測ります（号機は使いません）")
        self.lbl_text.setText("駆動装置は、モーターと制御装置がセットになっています。社内の号機の制御装置にはつなぎません。"
                              "号機を選ぶ・つなぐ・パラメータを書く・プログラムを送る手順は、飛ばします。")
        _sc = self._stop_cautions()
        if _sc:
            from . import cautions
            self._lab(cautions.text_of(_sc), RED)
        self._lab("テーブルは、駆動装置の制御装置で回します。駆動装置の操作は、駆動装置の取扱説明書のとおりに行ってください。", AMBER)
        self._lab("号機で測るときは、もどって「どの種類で測りますか」をモーターかフルクロに選び直してください。",
                  f"color:#5A6876; font-size:{self._fs(13)}px;")
        self.b_main.setText("測る準備へ進む ▶")
        self.b_main.setEnabled(True)

    # ---------------------------------------------------------------- ② 号機（合う一覧から人が選ぶ）
    def _stop_cautions(self):
        """いま選んでいる製品の、壊すおそれのある注意（赤）。仮モーターで回す時は製品のモーターの物は含めない。"""
        from . import cautions
        try:
            ms = self.motors()
            usage = "temp" if (ms and any(m is not None for m in ms)) else ("drive" if self._drive_kind() else "product")
            return [c for c in cautions.cautions_for(self.products, usage) if c["level"] == "stop"]
        except Exception:                                  # noqa: BLE001
            return []

    def _page_unit(self):
        """号機の一覧（2026-12-12 作り直し）。上: この製品のモーターを動かせる号機。下: ほかの号機（仮モーターで測るとき）。
        一覧に無い制御装置は「一覧に無い制御装置を使う」→ つないで読んで、登録の箱（BASIC を取って登録）。行き止まりにしない。"""
        cand = self.cand
        self._set_bands([])
        _sc = self._stop_cautions()                          # 壊れる注意は、号機を選ぶ所にも残す（題だけ）
        if _sc:
            from . import cautions
            _tail = ""
            _gw = getattr(self.planner, "w", None)
            _bn = str(getattr(_gw, "_brake_note", "") or "")
            _bln = str(getattr(_gw, "_bl_note", "") or "")
            if any(c["key"] == "bl" for c in _sc) and _bln.startswith("バッテリーレスのモーターなので"):
                _tail = "\n対応していない号機は、一覧から外してあります。"
            if any(c["key"] == "brake" for c in _sc):
                _tail += ("\nブレーキ解除に対応した号機だけに絞ってあります。" if _bn.startswith("ブレーキ付きのモーターなので") else
                          "\nブレーキに対応した号機は、まだ分かっていないので、一覧は絞れていません。選んだ号機で、解除用の線がつながっているかを必ず確かめてください。")
            self._lab(cautions.text_of(_sc, short=True) + _tail, RED)
        # 絵の下は、製品の容量・電圧のまま（号機名に入れ替わっていた。2026-12-12 利用者）。号機は横に足す
        self.art.set_svg(easy_art.kinds([(p["kind"], (f"{p.get('cap') or '容量不明'} {p.get('voltage') or ''}".strip()
                                                      + (f"　{self.unit}号機" if self.unit else ""))) for p in self.products],
                                        ok=self._measured_kinds() if self.unit else False))
        self.b_main.setText("つなぐ画面へ ▶")
        self.b_main.setEnabled(bool(self.unit) and not self._busy)
        units = [u for u in cand["units"] if u in self.known_units] + [u for u in cand["units"] if u not in self.known_units]
        ms = self.motors()
        temp = bool(ms) and any(m is not None for m in ms)       # 仮モーターを言ってある: 仮モーターの容量で絞っている
        need = TM.needs(self.products, ms)
        unknown_cap = any(not n.get("cap") for n in need)
        why = ("必要な容量: " + (TM.needs_line(need) if temp else M.needs_line(self.products))
               + (("　" + "／".join(cand["notes"])) if cand["notes"] else ""))
        all_units = [str(c.unit) for c in self.planner.controllers() if str(c.unit)]
        others = [u for u in all_units if u not in units]
        show_others = bool(getattr(self, "_show_other_units", False)) or not units or (self.unit and self.unit in others)
        nodata = bool(getattr(self, "_no_data", False))
        if not units and nodata:                           # 製品データなし: 合わないのではなく、絞る元が無い
            self.lbl_title.setText("使う号機を、全部の号機から選んでください")
            self.lbl_text.setText("製品データが無いので、容量では絞れません。目の前の機械の号機を選んでください。"
                                  "つないだあと、機械の軸を見て、動かす軸を選びます。")
        elif not units:
            self.lbl_title.setText("選んだ仮モーターに合う号機が、マスタにありません" if temp else "この製品のモーターに合う号機が、マスタにありません")
            self.lbl_text.setText(why)
            self._lab("容量・電圧・モーターの条件で、全部の号機が外れました。"
                      + ("仮モーターを選び直すときは「ひとつ前」を押してください。" if temp else
                         "仮モーターで測るときは、ひとつ前の頁で「社内の号機 ＋ 社内の仮モーター」を選ぶと、仮モーターに合う号機が出ます。")
                      + "目の前の制御装置が一覧に無いときは「一覧に無い制御装置を使う」を押してください。", AMBER)
        else:
            self.lbl_title.setText("使う号機を選んでください")
            unk = "・".join(f"{n['kind']}の{'仮モーター' if n['temp'] else '製品のモーター'}" for n in need if not n.get("cap"))
            head = ((f"{unk}の容量が分からないので、その軸は容量で絞っていません（{len(units)} 台）。" if temp else
                     f"製品の容量が分からないので、容量では絞っていません（{len(units)} 台）。") if unknown_cap   # 動かせるかは分からない（洗い出し A10）
                    else f"選んだ仮モーターを動かせる号機は {len(units)} 台です。" if temp
                    else f"この製品を動かせる号機は {len(units)} 台です。")
            self.lbl_text.setText(head + "目の前の機械の号機を選んでください。"
                                  "無ければ、一覧を見て探してください" + (("（★ は練習用のにせ物の機械）" if _practice_on() else "（★ はいまつながっている機械）") if self.known_units and any(u in self.known_units for u in units) else ""))
            self._lab(why, f"color:#5A6876; font-size:{self._fs(13)}px;")
        if self.connect_line() and not unknown_cap:            # 前提（何軸つなぐか）を一覧の上に出す。違えば「ひとつ前」で製品の頁へ
            self._lab(self.connect_line(), AMBER)              # 容量が不明なら絞っていないので出さない（写真の見直し E6・E15）
        if unknown_cap and not nodata:
            self._lab("つないだあと、機械のモーター番号で軸を確かめます。",
                      f"color:#5A6876; font-size:{self._fs(13)}px;")
            if self.env.get("open_motor_capacity"):
                self._btn("このモーターの容量を登録する", self._open_motor_capacity, "fallback")
        last = str((self.settings.get("last_ctrl") or {}).get("unit") or "") if hasattr(self.settings, "get") else ""
        lst = QtWidgets.QListWidget()
        lst.setObjectName("units")
        lst.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        lst.setStyleSheet(f"QListWidget{{font-size:{self._fs(17)}px; border:1px solid #9db0d6; border-radius:0;}}")
        lst.setItemDelegate(easy_look.UnitDelegate(self._fs(17), lst))
        lst.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)

        try:                                              # 号機ごとの「同じ型式を回した実績」（見せるだけ。アプリは薦めない・並べ替えない）
            from . import param_history as _PH
            _hist = _PH.list_entries(self.settings)
            _models = [p.get("model") or (p.get("meta") or {}).get("model") for p in self.products]
        except Exception:
            _hist, _models, _PH = [], [], None

        font = QtGui.QFont(lst.font())
        font.setPixelSize(int(self._fs(17)))
        fm = QtGui.QFontMetrics(font)
        room = self.right_scroll.viewport().width() - 100      # 札の左右の余白・一覧の内側の余白・縦の送りの幅を引いた、1行に使える幅

        from . import seiban_flow

        def add_row(u, use):
            ctl = M.controller_of(self.planner.controllers(), u)
            star = "★ " if u in self.known_units else ""
            caps = ("　" + ctl.caps_text()) if ctl is not None else ""
            mark = "　（前回）" if u == last else ""
            head = f"{star}{u}号機　{(ctl.cnc if ctl is not None else '')}{caps}　{use}"      # 「（前回）」は mark で後ろに付ける（head にも入れると2つ並んだ。2026-12-24）
            try:                                          # 実績は、横に収まるときは同じ行・収まらないときだけ次の行
                rec = _PH.unit_record_text(_hist, _models, u) if _PH is not None else ""
                if rec:                                   # 全部を2行にすると5台目が画面の下に隠れた（会社PC 150%・2026-12-20）
                    one = head.rstrip() + mark + "　" + rec.strip()
                    mark += "　" + rec.strip() if fm.horizontalAdvance(one) <= room else "\n　　" + rec.strip()
            except Exception:
                pass
            why = ""
            try:                                          # 一覧から外した号機の理由（かんたん作成と同じ。見せるだけ）
                why = str((getattr(getattr(self.planner, "w", None), "_excluded_why", None) or {}).get(str(u)) or "")
            except Exception:
                why = ""
            if why:
                mark += "\n　　外した理由: " + why
            it = QtWidgets.QListWidgetItem(head.rstrip() + mark)
            if why:
                it.setToolTip("一覧から外した理由: " + why)
            it.setData(QtCore.Qt.UserRole, u)
            fit_axes = set()
            if ctl is not None:                           # 緑の札: この製品（仮モーター）の容量に合う軸。号機を絞るのと同じ読み替え
                cv = seiban_flow.controller_voltage(ctl)
                for n_ in need:
                    cap, volt = n_.get("cap") or "", n_.get("voltage") or ""
                    if cap and volt and cv and volt != cv:
                        cap = seiban_flow.equivalent_cap(cap, volt, cv) or ""
                    fit_axes.update(ctl.axes_with_capacity(cap))
            notes = []
            if u == last:
                notes.append("（前回）")
            rec_ = mark.replace("　（前回）", "").strip()
            if rec_:
                notes.append(" ".join(rec_.split()))
            it.setData(easy_look.UNIT_ROLE, {"unit": u, "cnc": (ctl.cnc if ctl is not None else ""), "star": u in self.known_units,
                                             "caps": [(a, ctl.caps[a], a in fit_axes) for a in ctl.axes()] if ctl is not None else [],
                                             "notes": notes})
            lst.addItem(it)
            if u == self.unit:
                lst.setCurrentItem(it)

        def add_head(text):
            it = QtWidgets.QListWidgetItem(text)
            it.setFlags(QtCore.Qt.NoItemFlags)
            lst.addItem(it)

        for u in units:
            # 容量が分からない製品は、軸の見当を一覧に出さない（つないで機械のモーター番号で決める。推定の X・Y を見せない）
            # 軸の見当は一覧に出さない: 容量だけの見当は、ギヤ比・モーター番号で変わる（29号機の TWA-200 で傾斜→Z と出ていた）
            add_row(u, "")
        if show_others and others:
            add_head("── 全部の号機 ──" if nodata and not units else
                     "── ほかの号機（選んだ仮モーターとは容量などが違います）──" if temp else
                     "── ほかの号機（この製品のモーターとは容量などが違います。仮モーターで測るとき用）──")
            for u in others:
                add_row(u, "")
        # 高さは行の実際の高さで決める（実績・外した理由で2行になる行があり、1行40pxで数えると5台目が隠れた。会社PC 150%・2026-12-20）
        _h = sum(max(lst.sizeHintForRow(i), 0) or int(self._fs(40)) for i in range(lst.count()))
        lst.setFixedHeight(min(max(_h, int(self._fs(40))), int(self._fs(36)) * 5 + 8) + 4)
        lst.currentItemChanged.connect(lambda cur, _prev: self._pick_unit(cur.data(QtCore.Qt.UserRole))
                                       if cur and cur.data(QtCore.Qt.UserRole) else None)
        if not self.unit and last in units and not self.known_units:
            self._apply_unit(last, render=True)                    # 前回選んだ号機を、初めから選んでおく（選び直せる）
            for i in range(lst.count()):
                if lst.item(i).data(QtCore.Qt.UserRole) == last:
                    lst.blockSignals(True)
                    lst.setCurrentRow(i)
                    lst.blockSignals(False)
            self._lab(f"前回選んだ {last}号機を選んであります。目の前の機械と違えば、選び直してください。", f"color:#5A6876; font-size:{self._fs(13)}px;")
        head_row = QtWidgets.QWidget()                     # 表の見出し（号機｜制御装置｜軸と容量）
        head_row.setFixedHeight(24)
        head_row.setObjectName("unithead")
        head_row.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        head_row.setStyleSheet("QWidget#unithead{background:#eef3fc;} QLabel{color:#475569; font-size:13px; font-weight:700; background:transparent;}")
        hl = QtWidgets.QHBoxLayout(head_row)
        hl.setContentsMargins(easy_look.COL_UNIT, 0, 6, 0)
        hl.setSpacing(0)
        for text_, w_ in (("号機", easy_look.COL_CNC - easy_look.COL_UNIT), ("制御装置", 96), ("軸とアンプ容量（緑 = この製品に合う軸）", 0)):
            lb_ = QtWidgets.QLabel(text_)
            if w_:
                lb_.setFixedWidth(w_)
            hl.addWidget(lb_, 0 if w_ else 1)
        more = QtWidgets.QLabel("")                        # 「下に続きます（あと N 台）」
        more.setAlignment(QtCore.Qt.AlignCenter)
        more.setStyleSheet("background:#eef3fc; color:#1F3F96; font-size:13px; font-weight:700; padding:1px;")
        tbl = QtWidgets.QVBoxLayout()
        tbl.setContentsMargins(0, 0, 0, 0)
        tbl.setSpacing(0)
        tbl.addWidget(head_row)
        tbl.addWidget(lst)
        tbl.addWidget(more)
        self.extra.addLayout(tbl)
        self.lst_unit = lst

        def count_more(*_a, lst=lst, more=more):
            try:
                bottom_ = lst.viewport().height()
                left_ = sum(1 for i in range(lst.count()) if lst.item(i).data(easy_look.UNIT_ROLE)
                            and lst.visualItemRect(lst.item(i)).bottom() > bottom_ + 2)
                more.setText(f"▼ 下に続きます（あと {left_} 台）" if left_ else "")
                more.setVisible(bool(left_))
            except RuntimeError:
                pass
        lst.verticalScrollBar().valueChanged.connect(count_more)
        for ms in (0, 80, 300):
            QtCore.QTimer.singleShot(ms, count_more)
        if lst.currentItem() is not None:               # 選んである号機（前回など）の行が見えるように（2026-12-12 利用者: 29号機が隠れていた）
            for ms in (0, 60, 250):
                QtCore.QTimer.singleShot(ms, lambda l_=lst: self._show_current_unit(l_))
        row_ = []
        if others and not show_others:
            row_.append((f"ほかの号機も出す（容量などが合わない号機。{len(others)} 台）" if temp else
                         f"ほかの号機も出す（仮モーターで測るとき用。{len(others)} 台）", self._show_others, "fallback"))
        row_.append(("一覧に無い制御装置を使う（つないで読んで、登録します）", self._use_unlisted, "fallback"))
        self._btn_row(row_)
        if self.unit:
            self._pre_axes_box()
            self._prep_choice()
        self._lab("軸は、号機を選ぶと下に「この線を○軸につなぐ」と出ます（違えば［変える］）。つないだあとは、機械を読んで合うかを確かめるだけで、合わなければ「決まったこと」の画面で赤く知らせます。", f"color:#5A6876; font-size:{self._fs(13)}px;")

    # ---- つなぐ前の軸（2026-12-24 ゆうさん「繋いだ後だと、動力線をつなぐ時に制御装置の電源を落とす時間がかかる」）
    def pre_rows(self):
        """号機を選んだ時点の「この線を何軸につなぐか」（マスタの容量と製品の必要容量。つないだあとと同じ決め方）。人が［変える］で選んだ軸を優先。"""
        if not self.unit or getattr(self, "_no_data", False) or not self.products:
            return []
        ctl = M.controller_of(self.planner.controllers(), self.unit)
        try:
            rows = M.pre_axes(self.products, ctl, motors=self.motors())
        except Exception:
            return []
        ov = getattr(self, "pre_override", None) or {}
        for r in rows:
            a = ov.get(r["kind"])
            if a and a in M.AXES:
                r.update(axis=a, reason="", chosen=True)
        return rows

    def _pre_axes_box(self):
        rows = self.pre_rows()
        if not rows:
            return
        fs = f"font-size:{self._fs(15)}px;"
        ctl = M.controller_of(self.planner.controllers(), self.unit)
        lines = []
        for r in rows:
            if r["axis"]:
                cap = (ctl.caps.get(r["axis"]) if ctl is not None else "") or ""
                lines.append(f"{r['kind']}: この線を {r['axis']}軸（{cap}）につなぐ" + ("（選んだ軸）" if r.get("chosen") else ""))
            elif len(r["cands"]) > 1:
                cap = (ctl.caps.get(r["cands"][0]) if ctl is not None else "") or ""
                lines.append(f"{r['kind']}: {'軸か'.join(r['cands'])}軸（どちらも{cap}）。線をつなぐ方を押してください")
            else:
                lines.append(f"{r['kind']}: この号機はつないでから決まります（{r['reason']}）")
        head = self._lab(f"{self.unit}号機の線のつなぎ先（つなぐ前の見込み。電源を入れる前に線をつなげます）\n" + "\n".join(lines)
                         + "\nつないだあと、機械を読んで、この軸と合うか確かめます。", f"color:#17212B; font-weight:bold; {fs}")
        if any(not r["axis"] and len(r["cands"]) > 1 for r in rows):
            # 押して選ぶ軸があるときは、号機の一覧の下に隠れて見えない（会社PC 1280×672 では下へ動かさないと出ない）ので、ここまで動かす
            for ms in (30, 200, 600):
                QtCore.QTimer.singleShot(ms, lambda w=head: self._kata_reveal(w))
        for r in rows:                                         # 同じ容量の軸が複数: 線をつなぐ方を1回押して選ぶ
            if not r["axis"] and len(r["cands"]) > 1:
                for a_ in r["cands"]:
                    self._btn(f"{r['kind']}: {a_}軸につなぐ", lambda k=r["kind"], ax_=a_: self._pre_press(k, ax_), "back")
        if getattr(self, "_pre_changing", False):
            ax = list(M.machine_decide.machine_caps(M.master_probe(M.controller_of(self.planner.controllers(), self.unit))))
            for r in rows:
                cmb = QtWidgets.QComboBox()
                cmb.addItem(f"{r['kind']} → つないでから決める", "")
                for a in ax:
                    cmb.addItem(f"{r['kind']} → {a}軸（{ctl.caps.get(a)}）", a)
                cmb.setCurrentIndex(max(0, cmb.findData(r["axis"] if r.get("chosen") else "")))
                cmb.currentIndexChanged.connect(lambda _i, k=r["kind"], c=cmb: self._pre_pick(k, c.currentData()))
                cmb.setStyleSheet(f"QComboBox {{ font-size:{self._fs(15)}px; padding:5px 8px; }}")
                self.extra.addWidget(cmb)
        self._btn("決める" if getattr(self, "_pre_changing", False) else "変える", self._pre_toggle, "back")

    def _pre_press(self, kind, axis):
        self._pre_pick(kind, axis)
        self._render()

    def _pre_toggle(self):
        self._pre_changing = not getattr(self, "_pre_changing", False)
        self._render()

    def _pre_pick(self, kind, axis):
        ov = dict(getattr(self, "pre_override", None) or {})
        if axis:
            for k in [k for k, a in ov.items() if a == axis and k != kind]:
                ov.pop(k)                                      # 2つの線が同じ軸にならない
            ov[kind] = axis
        else:
            ov.pop(kind, None)
        self.pre_override = ov

    def _prep_shown(self):
        try:
            return bool(self.prep_btns)
        except (AttributeError, RuntimeError):
            return False

    def _prep(self):
        fn = self.env.get("prep") if isinstance(self.env, dict) else None
        try:
            a, b = fn() if fn else ("auto", "auto")
        except Exception:
            a, b = "auto", "auto"
        return (a or "auto"), (b or "auto")

    def _prep_choice(self):
        """準備の仕方（11-25 の分かれ道）。製品・種類・号機が決まったあとに聞く（11章 E5）。初めは両方「自動」。"""
        if not (isinstance(self.env, dict) and self.env.get("set_prep")):
            return
        cur = dict(zip(("params", "prog"), self._prep()))
        open_now = bool(getattr(self, "_prep_open", False)) or cur["params"] != "auto" or cur["prog"] != "auto"
        tg = QtWidgets.QPushButton(("▼ " if open_now else "▶ ") + "この号機で一部だけ手で打つとき（ふつうは触らず、両方「自動」のままで進みます）")
        tg.setObjectName("back")
        tg.setCursor(QtCore.Qt.PointingHandCursor)
        tg.clicked.connect(self._prep_toggle)
        self.extra.addWidget(tg)
        self.prep_toggle = tg
        box = QtWidgets.QWidget()
        bl = QtWidgets.QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        self.prep_box = box
        box.setVisible(open_now)
        self.extra.addWidget(box)
        self.prep_btns = {}
        for key, head, opts in (("params", "パラメータ", (("auto", "自動で入れる"), ("manual", "手で打つ"))),
                                ("prog", "測定プログラム", (("auto", "自動で作って入れる"), ("manual", "自分で作る")))):
            row = QtWidgets.QHBoxLayout()
            lb = QtWidgets.QLabel(head)
            lb.setMinimumWidth(int(self._fs(120)))
            row.addWidget(lb)
            for val, text in opts:
                on = cur[key] == val
                b = QtWidgets.QPushButton(("✓ " if on else "") + text)
                b.setObjectName("back")
                b.setCheckable(True)
                b.setChecked(on)
                if on:
                    b.setStyleSheet(SELECTED_QSS)
                b.clicked.connect(lambda _c=False, k=key, v=val: self._prep_pick(k, v))
                row.addWidget(b)
                self.prep_btns[(key, val)] = b
            row.addStretch(1)
            bl.addLayout(row)
        if cur["params"] == "manual" and cur["prog"] == "manual":
            self._prep_lab(bl, "両方とも手で行うとき: この画面を閉じて、機械で打つ・作る手順へ進みます（PC は機械に書きません）。", AMBER)
        elif cur["params"] == "manual":
            self._prep_lab(bl, "パラメータは書きません。つないで、測定プログラムだけ送ります。打つ値の一覧は、このあとの手順で出ます。", AMBER)
        elif cur["prog"] == "manual":
            self._prep_lab(bl, "パラメータを書いたあと、測定プログラムは送らずに進みます（機械で用意します）。", AMBER)


    def _prep_lab(self, lay, text, qss=""):
        lb = QtWidgets.QLabel(text)
        lb.setWordWrap(True)
        if qss:
            lb.setStyleSheet(qss)
        lay.addWidget(lb)
        return lb

    def _prep_toggle(self):
        self._prep_open = not getattr(self, "_prep_open", False)
        self._render_keep()

    def _prep_pick(self, key, val):
        try:
            self.env["set_prep"](key, val)
        except Exception:
            pass
        self._render_keep()

    def _show_others(self):
        self._show_other_units = True
        self._render()
        for ms in (0, 60, 250):      # 足した行は一覧の下の方で、押しても画面が変わらないように見えた（会社PC 150%・2026-12-20）
            QtCore.QTimer.singleShot(ms, self, self._show_other_head)

    def _show_other_head(self):
        """一覧を画面に入れて、足した「ほかの号機」の見出しを一覧のいちばん上にする。"""
        try:
            lst = self.lst_unit
            it = next((lst.item(i) for i in range(lst.count()) if lst.item(i).text().startswith("── ")), None)
            if it is None:
                return
            par = lst.parentWidget()
            while par is not None and not isinstance(par, QtWidgets.QScrollArea):
                par = par.parentWidget()
            if par is not None:
                self.right_w.layout().activate()
                par.ensureWidgetVisible(lst, 0, 0)
            lst.scrollToItem(it, QtWidgets.QAbstractItemView.PositionAtTop)
        except (RuntimeError, AttributeError):
            pass

    def _use_unlisted(self):
        """号機を決めないまま「つなぐ」へ。読んで台帳で当たればその号機、登録が無ければ登録の箱（今ある BASIC 取得 → 登録）。"""
        self.unit, self.job, self._job_error, self.rows = "", None, "", []
        self.rd, self._rd_unit = None, ""
        self._unlisted = True
        self._go("connect")

    def _open_motor_capacity(self):
        try:
            unk = next((p for p in self.products if not p.get("cap")), {})
            self.env["open_motor_capacity"](self, unk.get("motor") or "", unk.get("motor_id") or "")
        except Exception as e:
            self._msg(f"容量の画面を開けませんでした: {e}", RED)
            return
        if self.seiban:                                    # 容量が入ったので、製品を読み直す（号機の一覧も作り直す）
            try:
                self._set_products(self.planner.search(self.seiban))
            except Exception:
                pass
        self._render()

    # ---------------------------------------------------------------- ④ 決まったこと
    def _page_decide(self):
        if getattr(self, "_no_data", False):
            self._set_bands([])
            self.lbl_title.setText("決まったこと")
            self.lbl_text.setText(f"使う機械: {self.unit}号機　型式 {self._model()}（製品データなし）")
            self._lab("製品データが無いので、パラメータは書きません（機械の今の設定のまま測ります）。"
                      "動かす軸は、次のプログラムの画面で選びます。", AMBER)
            self.b_main.setText("プログラムを送る画面へ ▶")
            self.b_main.setEnabled(True)
            return
        if not self.rows:
            ctl = M.controller_of(self.planner.controllers(), self.unit)
            self.rows = M.decide_rows(self.products, self.rd["probe"], ctl, motors=self.motors(),
                                      product_said=self.product_said_list())
            self._pre_check()                                   # 機械の読みで決めた軸を覚える（つなぐ前の軸と比べる）
            self._keep_last_axes()
            self._refresh_semi()
        self._set_bands([])
        self.lbl_title.setText("決まったこと")
        self.lbl_text.setText(M.card_text({"units": [self.unit]}, self.rows))
        self.lbl_text.setStyleSheet(f"font-size:{self._fs(20)}px; font-weight:bold; background:#FFFFFF; border:1px solid #D5DBE1; border-radius:12px; padding:14px;")
        bad = [r for r in self.rows if not r["axis"]]
        self.art.set_svg(easy_art.kinds([(r["kind"], f"{r['axis']}軸" if r["axis"] else "未定") for r in self.rows],
                                        ok=({str(r.get("kind") or "") for r in self.rows if r.get("axis")} if not bad else False)))
        if not any(not r["axis"] for r in self.rows):     # 軸が決まらないときは、下の黄色が同じ理由を言う（2回出していた。2026-12-13）
            self._lab(M.reason_line(self.rows), f"color:#5A6876; font-size:{self._fs(13)}px;")
        self._semi_notes()
        probe = (self.rd or {}).get("probe") or {}
        table = "／".join(f"{a} {M.axis_label(probe, a)}" for a in [M.AXES[i - 1] for i in sorted((probe.get("axes") or {})) if 0 < i <= len(M.AXES)] if M.axis_label(probe, a))
        if table:                                              # 機械の軸の表（軸・モーター番号・容量）。選ぶときの手がかり
            self._lab("機械の軸: " + table, f"color:#17212B; font-size:{self._fs(14)}px;")
        for r in self.rows:                                    # 製品のモーターと言った: 機械の番号が違えば、製品の番号を書く
            if r.get("axis") and r.get("said_product") and r.get("motor") == "product" and r.get("motor_rewrite"):
                cur = "読めませんでした" if r.get("motor_cur_unread") else f"{r.get('motor_id')}"
                self._lab(f"{r['kind']}: 製品のモーターで測ります。機械の {r['axis']}軸のモーター番号は{'' if r.get('motor_cur_unread') else ' '}{cur}、"
                          f"製品は {r.get('pid')} なので、製品の番号に書き換えます。電源の入れ直しが1回増えます"
                          "（1回目はモーター番号だけ書き、入れ直したあとに残りを書きます）。", AMBER)
        if getattr(self, "_stage2", False):
            self._lab("2回目です。モーター番号は書けました。残りの値を書きます。", GREENB)
        for r in self.rows:                                    # モーター番号が違う（仮モーター）: 両方を並べて出す（設計 D2）
            if not (r.get("axis") and r.get("motor") == "temp"):
                continue
            mid = r.get("motor_id") or "?"
            if r.get("said_temp"):                             # 人が先に仮モーターと言った（2026-12-13）
                tm = r.get("temp") or {}
                if not tm:
                    self._lab(f"{r['kind']}: 仮モーターで測ります。機械の {r['axis']}軸に入っているモーター番号 {mid} のまま使います"
                              "（モーター番号は書きません）。", AMBER)
                elif r.get("temp_differs"):
                    self._lab(f"{r['kind']}: 選んだ仮モーターは {TM.short(tm)} ですが、機械の {r['axis']}軸に入っているモーター番号は {mid} です。"
                              "付けたモーターと機械の設定が合っていないかもしれません。軸が違えば［変える］で選び直し、"
                              "仮モーターが違えば「ひとつ前」から選び直してください。このまま進むと、機械の番号 "
                              f"{mid} のまま測ります（モーター番号は書きません）。", RED)
                elif not r.get("motor_id"):
                    self._lab(f"{r['kind']}: 仮モーター {TM.short(tm)} で測ります。機械の {r['axis']}軸のモーター番号は読めなかったので、"
                              "選んだ仮モーターと同じかは確かめられていません（モーター番号は書きません）。", AMBER)
                else:
                    self._lab(f"{r['kind']}: 仮モーター {TM.short(tm)} で測ります。機械の {r['axis']}軸のモーター番号も {mid} で同じです"
                              "（モーター番号は書きません）。", GREENB)
                continue
            if r.get("motor_unread"):                          # 読めないだけ: 仮モーターと決めつけない
                self._lab(f"{r['kind']}: 機械の {r['axis']}軸のモーター番号が読めませんでした。製品のモーターか仮モーターか、"
                          "アプリには分かりません。モーター番号は書かず、機械に入っている値のまま測ります。"
                          "仮モーターを付けているときは「ひとつ前」から「社内の号機 ＋ 社内の仮モーター」を選んでください"
                          "（機番の末尾が I になります）。", AMBER)
                continue
            self._lab(f"{r['kind']}: 機械の {r['axis']}軸のモーターは {mid}、製品のモーターは {r.get('pid') or '?'}。"
                      "番号が違うので、仮モーターとして測ります（モーター番号は書きません。機番の末尾は I になります）。"
                      "製品のモーターが付いているときは、通常の画面のかんたん作成で書きます（この画面ではまだ書けません）。", AMBER)
        if bad:
            lines = []
            for b in bad:                                    # 同じ文を2回言わない・決まらない製品ごとに1行（2026-12-13 写真の見直し）
                why = b.get("why") or "合う軸が、機械にありません"
                lines.append(f"{b['kind']}: " + (why if "選んでください" in why else f"使う軸を選んでください（{why}）"))
            self._lab("\n".join(lines), AMBER)
            self._change(render=False)
        elif any(r.get("confirm") for r in self.rows):
            # 容量が分からず、モーター番号（とギヤ比）で軸を仮に決めた: これでいくかを人に聞く（2026-12-12 利用者）
            self._lab("この軸でいいですか？ 違えば［変える］で選び直してください", AMBER)
            self._btn("変える", self._change, "back")
        elif M.changeable(self.rows):
            self._btn("変える", self._change, "back")
        self._pre_band()
        self.b_main.setText("書く画面へ ▶")
        self.b_main.setEnabled(self.job is not None and not self._busy and not self._pre_block())
        if not self.planner.basic_path(self.unit):
            self._lab(f"{self.unit}号機の BASIC がありません。BASIC を取って登録すると、書く内容を作れます（この画面の先へは進めます）", AMBER)
            self._reg_inline()
        elif self.job is None and not bad and not self._busy and not self._job_error and not self._pre_block():
            self._make_job()
            return
        if self._job_error and self._job_error.startswith("書くものがありません"):
            # 2 回目に来たとき（もう書いてある）: 行き止まりにしない。プログラムを送る画面へ（設計の見直し 1）
            self._lab("機械はもう製品データと同じ値です。書くものはありません。パラメータは書かずに、プログラムを送る画面へ進めます。", GREENB)
            self.b_main.setText("プログラムを送る画面へ ▶")
            self.b_main.setEnabled(not self._busy)
        if self._skip_for_full:
            self._lab("パラメータは書きません。フルクロなので、次に FSSB の口を確かめます（上の書く内容は、機械に書きません）。", AMBER)
            self.b_main.setText("次へ ▶")
            self.b_main.setEnabled(not self._busy and (self.job is not None or bool(self._job_error)
                                                       or not self.planner.basic_path(self.unit)))
        elif self._job_error:
            self._lab(self._job_error, RED)
            self._btn("もう一度作る", self._retry_job, "back")
        if self._busy:
            self._wait_box("機械の今の中身を控えています（読むだけです。1分ほどかかります）")
        if self.job is not None:
            self._choices_box()

    def _pre_check(self):
        """機械を読んで決めた軸（自動）を覚える。つなぐ前に決めた軸の容量が機械と合っていれば、その軸を守る
        （モーター番号の違いでは止めない。違いは下の文で知らせる）。"""
        self._pre_auto = {str(r.get("kind") or ""): r.get("axis") or "" for r in self.rows}
        probe = (self.rd or {}).get("probe")
        ctl = M.controller_of(self.planner.controllers(), self.unit)
        bad = {k for k, *_ in M.pre_unsafe(self.pre_rows(), probe, ctl)}
        for pr in self.pre_rows():
            if not pr.get("axis") or pr["kind"] in bad:
                continue
            for k, r in enumerate(self.rows):
                if r.get("kind") == pr["kind"] and r.get("axis") != pr["axis"] and pr["axis"] in r.get("alternatives", []):
                    try:
                        self.rows = M.change_axis(self.rows, k, pr["axis"], probe)
                        self.rows[k]["why"] = f"つなぐ前に決めた {pr['axis']}軸（容量は機械の読みと合っています）"
                    except Exception:
                        pass

    def _pre_diffs(self):
        probe = (self.rd or {}).get("probe")
        ctl = M.controller_of(self.planner.controllers(), self.unit)
        return M.pre_unsafe(self.pre_rows(), probe, ctl)

    def _pre_block(self):
        return bool(self._pre_diffs()) if self.page == "decide" else False

    def _pre_band(self):
        d = self._pre_diffs()
        if not d:
            return
        auto = getattr(self, "_pre_auto", None) or {}
        lines = [f"{k}: つなぐ前は {a}軸（{want}）と決めましたが、機械の {a}軸は " + (have or "読めません（軸がありません）")
                 + (f"。機械を読むと {auto[k]}軸が合います" if auto.get(k) else "") for k, a, have, want in d]
        self._lab("つなぐ前に決めた軸の容量が、機械の読みと合いません。このままでは機械に書きません。\n" + "\n".join(lines)
                  + "\n動力線を機械の読みどおりの軸につなぎ直したら、下の［つなぎ直した］を押してください。", RED)
        self._btn("つなぎ直した（機械の読みの軸にする）", self._pre_ack, "back")

    def _pre_ack(self):
        ov = dict(getattr(self, "pre_override", None) or {})
        for k, _a, _h, _w in self._pre_diffs():
            if (getattr(self, "_pre_auto", None) or {}).get(k):
                ov[k] = self._pre_auto[k]
            else:
                ov.pop(k, None)
        self.pre_override = ov
        self.rows = []
        self.job = None
        self._render()

    def _retry_job(self):
        self._job_error = ""
        self._render()

    def _reg_inline(self):
        e = QtWidgets.QLineEdit(self.unit)
        e.setObjectName("fld")
        e.setMaximumWidth(160)
        self.extra.addWidget(e)
        self.e_unit = e
        self._btn("BASICを取って登録する", self._register_here, "back")

    def _register_here(self):
        self._register()

    def _change(self, render=True):
        if render:
            self._clear(self.extra)
        for k, r in enumerate(self.rows):
            if len(r["alternatives"]) > 1 or not r["axis"]:
                cmb = QtWidgets.QComboBox()
                if not r["axis"]:
                    cmb.addItem(f"{r['kind']} → 選んでください", "")
                for a in r["alternatives"]:
                    info = M.axis_label((self.rd or {}).get("probe"), a)       # 機械から読んだモーター番号・容量を添える
                    cmb.addItem(f"{r['kind']} → {a}軸" + (f"（機械: {info}）" if info else ""), a)
                cmb.setCurrentIndex(cmb.findData(r["axis"]))
                cmb.currentIndexChanged.connect(lambda _i, k=k, c=cmb: self._apply_axis(k, c.currentData()))
                cmb.setStyleSheet(f"QComboBox {{ font-size:{self._fs(15)}px; padding:5px 8px; }}")   # 字が小さくて読めなかった（2026-12-13 写真の見直し）
                self.extra.addWidget(cmb)
        self._btn("決める", self._render, "back")
        if render is False:
            return

    def _keep_last_axes(self):
        """同じ号機で続けて測るとき（再現性・もう片方）、前の回に決めた軸をそのまま使う。
        2回目に軸が決まらず、1回目と違う軸（傾斜も回転も Z軸など）を選べてしまっていた（2026-12-13 流れ2の写真）。"""
        last = self.env.get("last_axes") or {}
        if not last or str(last.get("unit") or "") != str(self.unit or ""):
            return
        want = {str(k): str(a) for k, a in (last.get("axes") or []) if a}
        for k, r in enumerate(list(self.rows or [])):
            a = want.get(str(r.get("kind") or ""))
            if a and r.get("axis") != a:
                try:
                    self.rows = M.change_axis(self.rows, k, a, self.rd["probe"])
                except Exception:
                    continue
                self.rows[k]["why"] = f"前の回と同じ {a}軸（同じ号機で続けて測るため）"
                self.rows[k]["confirm"] = False

    def _apply_axis(self, k, axis):
        if not axis:
            return
        try:
            self.rows = M.change_axis(self.rows, k, axis, self.rd["probe"])
        except M.EasyError as e:
            self._msg(str(e), RED)
            return
        self.job, self._job_error = None, ""

    def _pick_unit(self, unit):
        """人が号機を選んだ。覚えておく（次に開いたとき、初めから選ばれている）。"""
        first = not self._prep_shown()
        self._apply_unit(unit, render=True)
        if unit and self.page == "unit" and (self.pre_rows() or (first and isinstance(self.env, dict) and self.env.get("set_prep"))):
            QtCore.QTimer.singleShot(0, self._render_keep)    # 号機が決まったので、準備の仕方（11章 E5）と、つなぐ前の軸（12-24）を下に出す
        try:
            if unit and (self.settings.get("last_ctrl") or {}).get("unit") != str(unit):
                self.settings["last_ctrl"] = {"unit": str(unit), "axes": []}
                save = self.env.get("save_settings")
                if save:
                    save()
        except Exception:
            pass

    def _apply_unit(self, unit, keep_rd=False, render=False):
        """号機を替える。つないで確かめた機械は、号機が違えば確かめ直し（keep_rd は、同じ仕様の別の号機に替えるとき）。"""
        if not unit:
            return
        if unit != self.unit:
            self.pre_override, self._pre_changing, self._pre_auto = {}, False, {}     # つなぐ前に決めた軸は、号機ごと
        self.unit = unit
        self._estop_now = None                         # 機械が替われば、非常停止は読み直す
        self.job, self._job_error = None, ""
        self.excluded, self.job_full = None, None
        self.rows = []
        self._refresh_semi()
        if not keep_rd and self._rd_unit != unit:
            self.rd, self._rd_unit = None, ""
        if render:
            self.b_main.setEnabled(True)

    def _own_allowed(self):
        """プログラムを送る点検で止めない DS0300（この回に 1815 を書いた軸）。この画面の覚えと、アプリ全体の覚え（画面を作り直しても残る）。"""
        cnc = (self.job or {}).get("cnc_id") or (getattr(self, "rd", None) or {}).get("cnc_id") or ""
        out = tuple(getattr(self, "_own_apc", ())) + tuple(focas_ops.own_apc_for(cnc))
        try:                                    # 原点確立OFF: 測る軸の DS0300 は、1815 を書いたかに関わらず（機械が既に用意した値で、書く一覧に無くても）止めない
            if self._origin_now()[0] == "off":
                out += tuple(f"{focas_ops.APC_ALARM}@{M.AXES.index(r['axis']) + 1}" for r in (self.rows or []) if r.get("axis") in M.AXES)
        except Exception:                        # noqa: BLE001
            pass
        return out

    def _origin_box(self, mode, why):
        """書く頁の「原点確立」ON/OFF（新しい頁は足さない）。OFF=決め直さない: 1005 の #0(ZRN) を 1 にして書き、原点復帰なしで自動運転できる。"""
        ck = QtWidgets.QCheckBox("原点確立する（書いたあと、原点復帰で原点を決め直します）")
        ck.setChecked(mode == "on")
        ck.setStyleSheet(f"font-size:{self._fs(13)}px;")
        ck.toggled.connect(self._origin_toggled)
        self.extra.addWidget(ck)
        self.chk_origin = ck
        if why:
            self._lab(why, AMBER)
        elif mode == "off":
            self._lab("原点確立しない: 1005 の ZRN を 1 にして書くので、原点復帰をしなくても自動運転できます（測り終わって控えから戻せば、1005 も元に戻ります）。", GREY)

    def _origin_toggled(self, on):
        self.origin_pick = "on" if on else "off"
        self._make_job()

    def _origin_now(self):
        """原点確立 ON/OFF と、その理由（1行・ON の時だけ）。人が選んだ物（self.origin_pick）が先。無ければ: DD モーター・ピッチエラー補正を書く時は ON、ほかは OFF。"""
        pick = getattr(self, "origin_pick", None)
        dd = bool(self.products) and any(str(p.get("dd") or "") in ("1", "True", "true") for p in self.products)
        pitch = any(it["no"] in (3620, 3621, 3622, 3623, 3624) for it in ((self.job_full or {}).get("items") or []))
        if pick in ("on", "off"):
            return pick, ""
        if dd:
            return "on", "DDモーターは、原点を決め直す前提で、初めは ON にしています（根拠は確認中。OFF にもできます）。"
        if pitch:
            return "on", "ピッチエラー補正を入れるので、原点復帰が必須です。ON にしています。"
        return "off", ""

    def _make_job(self):
        """書く内容を作る（かんたん作成と同じ中身）。控えを取る所は裏で、一覧は表で作る。"""
        if getattr(self, "_no_data", False):
            return
        try:
            self._origin_planned = self._origin_now()[0]
            plan_fn = self.planner.build(self.seiban, self.unit, self.rows, semi=list(self.semi), soft=self.soft,
                                         origin=self._origin_planned)
        except PlanError as e:
            self._job_error = str(e)
            self._render()
            return
        self.semi_report = list(self.planner.last_semi)
        semi_name = ""
        if any(e["applied"] for e in self.semi_report):
            try:
                semi_name = self.planner.plan_file_name(self.seiban, self.rows)
            except Exception:
                semi_name = "SEMI.DAT"
        probe = self.rd["probe"]
        keep = any(r["motor"] == "temp" for r in self.rows)
        self._busy = True
        self.job = None
        self.trial_ok = False
        self._outcome = {}
        self._job_error = ""
        self._render()

        key = (self.unit, id(self.rd))
        cached = self._bk if self._bk_key == key else None
        rows_now = [dict(r) for r in self.rows]
        prods = [dict(p, model=p.get("model") or self._model()) for p in self.products]
        ktable = self._kind_args()[2]                              # 種類別の表（測る範囲を引く。プログラムの頁と同じ表）
        if ktable is None:
            try:
                from . import kind_runtime
                ktable = kind_runtime.load_table(self.settings, create=False)
            except Exception:
                ktable = None

        def work():
            info = self._side_info(rows_now, prods, ktable)               # 同じ型式で値が分かれる番号・測る範囲・名前（読むだけ）
            if cached is not None:
                return dict(cached, _info=info)
            client = self.factory(self.settings)
            try:
                bk = M.backup_step(client, self.settings, unit=self.unit, host=probe["host"], port=probe["port"],
                                   controllers_list=self.planner.controllers(),
                                   progress=lambda d, t, n: self.progress_sig.emit(f"元の値の控え {d}/{t}: {n}"),
                                   root=self.env.get("backup_root"))
                return dict(bk, _info=info) if isinstance(bk, dict) else bk
            finally:
                try:
                    client.close()
                except Exception:
                    pass

        def done(bk):
            self._busy = False
            if not isinstance(bk, dict) or "__error__" in bk:
                self._job_error = "控えを取れませんでした: " + str((bk or {}).get("__error__") or "")
                self._render()
                return
            info = bk.pop("_info", None) or {}
            self._bk, self._bk_key = bk, key
            self.varying, self.vary_count = info.get("varying", {}), info.get("count", {})
            self.meas, self.names = info.get("meas", {}), info.get("names", {})
            try:
                self.job_full = M.plan_step(bk, plan_fn, self.settings, seiban=self.seiban, unit=self.unit,
                                            axes=[r["axis"] for r in self.rows], keep_motor=keep, host=probe["host"],
                                            port=probe["port"], semi_name=semi_name,
                                            product_axes=[r["axis"] for r in rows_now
                                                          if r.get("said_product") and r.get("motor") == "product"])
                self.job_full["origin"] = self._origin_planned
                self.job_full["dd"] = bool(prods) and all(str(p.get("dd") or "") in ("1", "True", "true") for p in prods)   # 特注の DD初期設定は1回で書く
                self.job_full = F.strip(self.job_full)          # FSSB の番号は画面で入れる（アプリは書かない）
                if self.excluded is None and not getattr(self, "_from_model", False):
                    self.excluded = set()                   # 伝票番号から: 初めは伝票どおり（外したいものは人が外す）
                if self.excluded is None:                   # 型式から: 同じ型式で値が分かれる番号は書かない（範囲は上の選びで決める）
                    self.excluded = {M.item_key(it) for it in self.job_full["items"]
                                     if it["no"] not in (1320, 1321)
                                     and it["no"] in self.varying.get(it.get("label") or "", set())}
                else:
                    self.excluded = {k for k in self.excluded if k in {M.item_key(it) for it in self.job_full["items"]}}
                self.job = M.exclude_items(self.job_full, self.excluded)
            except Exception as e:
                self._job_error = str(e)
            self._render()
        self._spawn(work, done, limit=900, what="機械から控えを取っている")

    def _side_info(self, rows, prods, ktable=None):
        """書く一覧の横に出す手がかり（読むだけ）。失敗しても空で返す（書く中身は変えない）。"""
        import json
        out = {"varying": {}, "count": {}, "meas": {}, "names": {}}
        try:
            folder = self.planner.w._abs_dir("param_product_dir") or ""
        except Exception:
            folder = ""
        try:
            from .settings import app_dir
            ip = self.settings.get("product_list_index") or str(app_dir() / "製品の一覧索引.json")
            with open(ip, encoding="utf-8") as fh:
                index = (json.load(fh) or {}).get("f") or {}
        except Exception:
            index = {}
        for r, p in zip(rows, prods):
            if not r.get("axis"):
                continue
            label = f"A{M.AXES.index(r['axis']) + 1}"
            rows_p = M.prm_rows(p.get("path") or "") if p.get("path") else {}
            out["names"][label] = {n: v[1] for n, v in rows_p.items()}
            try:
                kind_ch = "T" if r["kind"] == "傾斜" else "R"
                out["varying"][label], out["count"][label] = M.varying_numbers(
                    index, folder, p.get("model") or "", kind_ch, rows_p.keys())
            except Exception:
                pass
        try:
            from . import kind_conditions as KC
            table = ktable or {}
            model = next((p.get("model") for p in prods if p.get("model")), "")
            hit, _via = KC.hit_rows(table, model, True)
            st = [KC._num(h.get("開始角度")) for h in hit]
            en = [KC._num(h.get("終了角度")) for h in hit]
            st, en = [x for x in st if x is not None], [x for x in en if x is not None]
            if st and en:
                out["meas"]["傾斜"] = (min(st), max(en))
        except Exception:
            pass
        out["meas"].setdefault("回転", (0.0, 360.0))
        return out

    def _measured_row(self):
        """今回測る軸の行（2軸なら製品の頁で選んだ方。1軸ならその行）。"""
        if len(self.rows) == 1:
            return self.rows[0]
        want = {True: "傾斜", False: "回転"}.get(getattr(self, "measure_tilt", None))
        return next((r for r in self.rows if r["kind"] == want), None)

    def range_message(self):
        """書いたあとの範囲（1320/1321）に、測る範囲が入らなければ理由の一文。入れば ""。"""
        r = self._measured_row()
        if self.job is None or r is None or not r.get("axis"):
            return ""
        label = f"A{M.AXES.index(r['axis']) + 1}"
        return M.range_problem(self.job["newtext"], label, self.meas.get(r["kind"]),
                               name=f"{r['kind']}（{r['axis']}軸）")

    def _choices_box(self):
        """書く前に見せて選ぶもの: 使う製品データ（開く）・範囲（1320/1321）・書く項目 1 件ずつ（2026-12-12 利用者）。"""
        import os
        for p, r in zip(self.products, self.rows):
            if p.get("path"):
                row = QtWidgets.QHBoxLayout()
                lb = self._lab(f"使う製品データ（{r['kind']}）: {p.get('name') or os.path.basename(p['path'])}",
                               f"font-size:{self._fs(13)}px;", lay=row)
                lb.setWordWrap(True)                           # 長い名前は折り返す（右で切れて読めなかった: 2026-12-19 写真 A-09）
                lb.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
                lb.setToolTip(p["path"])
                b = QtWidgets.QPushButton("開く")
                b.setObjectName("back")
                b.clicked.connect(lambda _c=False, path=p["path"]: self._open_file(path))
                row.addWidget(b)
                row.setStretch(0, 1)
                self.extra.addLayout(row)
        row = QtWidgets.QHBoxLayout()
        self._lab("範囲（1320・1321）:", f"font-size:{self._fs(14)}px; font-weight:bold;", lay=row)
        cmb = QtWidgets.QComboBox()
        for data, text in M.SOFT_CHOICES:
            cmb.addItem(text, data)
        cmb.setCurrentIndex(max(0, cmb.findData(self.soft)))
        cmb.currentIndexChanged.connect(lambda _i, c=cmb: self._set_soft(c.currentData()))
        cmb.setEnabled(not self._busy)
        cmb.setStyleSheet(f"font-size:{self._fs(14)}px; padding:4px;")
        self.cmb_soft = cmb
        row.addWidget(cmb, 1)
        self.extra.addLayout(row)
        items = (self.job_full or {}).get("items") or []
        excl = self.excluded or set()
        self._lab(f"書く項目 {len(items) - len([1 for it in items if M.item_key(it) in excl])}／{len(items)} 件"
                  "（チェックを外すと書きません。外した項目は機械の今の値のままです）"
                  + ("同じ型式で値が分かれる番号は、初めは外してあります。" if excl else ""),
                  f"font-size:{self._fs(13)}px;")
        box = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(box)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setSpacing(2)
        self.item_checks = {}
        for it in items:
            k = M.item_key(it)
            label = it.get("label") or ""
            name = (self.names.get(label) or {}).get(int(it["no"]), "")
            vary = int(it["no"]) in self.varying.get(label, set())
            ax = next((r for r in self.rows if r.get("axis") and f"A{M.AXES.index(r['axis']) + 1}" == label), None)
            where = f"{ax['kind']}・{ax['axis']}軸" if ax else (label or "-")
            text = (f"N{it['no']:05d}  {where}  {name}　{it['old']} → {it['new']}"
                    + (f"　（値が分かれる: {self.vary_count.get(label, 0)} 本中）" if vary else ""))
            ch = QtWidgets.QCheckBox(text)
            ch.setChecked(k not in excl)
            ch.setStyleSheet(f"font-size:{self._fs(13)}px;")
            ch.toggled.connect(lambda on, k=k: self._toggle_item(k, on))
            lay.addWidget(ch)
            self.item_checks[k] = ch
        if not items:
            lay.addWidget(QtWidgets.QLabel("書く項目はありません（機械は製品データと同じ値です）"))
        sc = QtWidgets.QScrollArea()
        sc.setWidgetResizable(True)
        sc.setMaximumHeight(int(190 * self._k))
        sc.setWidget(box)
        self.extra.addWidget(sc)
        msg = self.range_message()
        if msg:
            self._lab(msg + "。範囲を「範囲なしにする」にしてください。", RED)
            self.b_main.setEnabled(False)
        if self.job is not None and not self.job["items"] and not msg:
            self._lab("書く項目はありません（全部外したか、機械がもう同じ値です）。パラメータは書かずに、プログラムを送る画面へ進めます。", GREENB)
            self.b_main.setText("プログラムを送る画面へ ▶")

    def _open_file(self, path):
        import os
        try:
            os.startfile(path)                                   # 読むだけ（メモ帳など、いつものアプリで開く）
        except Exception as e:
            self._msg(f"開けませんでした: {e}", RED)

    def _set_soft(self, mode):
        if not mode or mode == self.soft:
            return
        self.soft = mode
        self.job, self.job_full, self._job_error = None, None, ""     # 書く中身を作り直す（控えは取り直さない）
        self.page = "decide"
        self._render()

    def _toggle_item(self, key, on):
        if self.job_full is None:
            return
        ex = set(self.excluded or ())
        (ex.discard if on else ex.add)(key)
        self.excluded = ex
        self.job = M.exclude_items(self.job_full, ex)
        self.trial_ok = False
        self._render_keep()

    def _render_keep(self):
        """描き直しても、見ていた所のまま（上に戻さない）。札の大きさが決まってから戻す（型式でさがすの _kata_reveal と同じ間）。"""
        try:
            pos = self.right_scroll.verticalScrollBar().value()
        except RuntimeError:                           # 窓の中の画面が作り直されて、この画面が消えたあと（押せる画面は残っていないので何もしない）
            return
        self._render()
        for ms in (0, 30, 200):
            QtCore.QTimer.singleShot(ms, lambda: self._keep_scroll(pos))

    def _keep_scroll(self, pos):
        try:
            self.right_w.layout().activate()
            sb = self.right_scroll.verticalScrollBar()
            sb.setValue(min(sb.maximum(), pos))
        except RuntimeError:
            pass

    def _list_box(self):
        rows = M.item_rows(self.job["items"])
        cols, note = [], ""
        try:                                              # 前に合格した時の値と並べる（見せるだけ。止めない。個体の値は比べない）
            from . import param_history as _PH
            model = next((str(p.get("model") or (p.get("meta") or {}).get("model") or "").strip() for p in self.products
                          if p.get("model") or (p.get("meta") or {}).get("model")), "")
            cols, note = _PH.last_good_columns(self.job["items"], _PH.list_entries(self.settings), model, self.unit)
        except Exception:
            cols, note = [], ""
        color = {"red": "#b91c1c", "amber": "#92400e", "": "#5A6876"}
        cols = cols if len(cols) == len(rows) else [("", "")] * len(rows)
        html = "<table cellspacing='4'>" + "".join(
            f"<tr><td>{n}</td><td>{lb}</td><td align='right'>{o}</td><td>→</td><td><b>{v}</b></td>"
            f"<td style='color:{color.get(c[1], '#5A6876')}'>{c[0]}</td></tr>"
            for (n, lb, o, v), c in zip(rows, cols)) + "</table>"
        sc = QtWidgets.QScrollArea()
        sc.setWidgetResizable(True)
        sc.setMaximumHeight(170)
        lb = QtWidgets.QLabel(f"書く内容 {len(rows)} 件（番号・今→新）" + (f"<br>{note}" if note else "") + "<br>" + html)
        lb.setWordWrap(True)
        lb.setStyleSheet("font-size:13px; padding:6px;")
        sc.setWidget(lb)
        self.extra.addWidget(sc)

    # ---------------------------------------------------------------- フルクロ: FSSB（別置の口）は画面で入れてもらう
    def _full_axes(self):
        """いま測る軸のうち、測定の種類がフルクロの軸の文字（製品データの値がセミでも、FSSB の頁は出す）。"""
        fn = self.env.get("chosen_kind_fn")
        if fn is None:
            return []
        out = []
        for r in self.rows or []:
            tilt = str(r.get("kind") or "") == "傾斜"
            if self.two_axis() and self.measure_tilt is not None and tilt != self.measure_tilt:
                continue
            try:
                if r.get("axis") and fn(tilt) == "フル・スケール付き":
                    out.append(r["axis"])
            except Exception:
                pass
        return out

    def _full_picked(self):
        """号機を決める前（軸の行がまだ無い）でも分かる、フルクロで測るかどうか。"""
        fn = self.env.get("chosen_kind_fn")
        if fn is None:
            return False
        tilts = [self.measure_tilt] if self.two_axis() and self.measure_tilt is not None \
            else [p.get("kind") == "傾斜" for p in (self.products or [])]
        try:
            return any(fn(bool(t)) == "フル・スケール付き" for t in tilts)
        except Exception:
            return False

    def _after_write(self):
        if self.job is not None and self.job.get("stage1"):
            return "power"                            # 1回目（モーター番号だけ）: 電源の入れ直し → 機械を読み直して2回目
        if self.job is not None:
            self.job = dict(self.job, fssb_axes=self._full_axes())
        job = self.job
        full = job is not None and not job.get("fssb_want") and bool(F.needs(job))
        if full:
            self._fssb_pick = {}                      # 前の測定の選びは使わない（毎回、差した所を聞く）
        return MP.after("write", full=full)

    def _m1_leftover(self):
        """書いたあとセミクロになる軸で、機械の控えに別置の口(M1)が残っている軸 [("X", 口)]。無ければ []。"""
        try:
            job = self.job or {}
            if not job.get("newtext") or job.get("stage1"):
                return []
            axes = {M.AXES.index(a) + 1 for a in job.get("axes") or [] if a in M.AXES}
            return F.semi_leftover(F.raw_of(job), job["newtext"], axes)
        except Exception:
            return []

    def _fssb_state(self):
        raw = F.raw_of(self.job)
        asked = F.needs(self.job, raw)
        return asked, F.problem(raw, asked, self._fssb_pick)

    def _page_fssb(self):
        self._set_bands([])
        asked, why = self._fssb_state()
        self.lbl_title.setText("スケールを、どこに差していますか？")
        self.lbl_text.setText("フルクロは、テーブルに付けた別置のスケールで位置を読みます。差した口の番号を、機械の FSSB 画面で軸に教えます"
                              "（ふだんの機械は、何も割り当てていません）。")
        # FANUC 0i-MD の実物の写真（押すキーを丸と番号で示す。2026-12-25 ゆうさんの写真）。写真が無ければ今までの絵
        shot = easy_photo.builtin("fssb_keys_0iMD")
        if not (shot and self.art.set_photo(shot)):
            self.art.set_svg(easy_art.fssb_screen([(a["axis"], self._fssb_pick.get(a["n"], 0)) for a in asked]))
        self.fssb_combos = {}
        for a in asked:
            row = QtWidgets.QHBoxLayout()
            self._lab(f"{a['axis']}軸のスケール:", f"font-size:{self._fs(17)}px; font-weight:bold;", lay=row)
            cmb = QtWidgets.QComboBox()
            cmb.addItem("選んでください", 0)
            for port in F.PORTS:
                cmb.addItem(f"{port} 番（JF10{port}）", port)
            cmb.setCurrentIndex(max(0, cmb.findData(self._fssb_pick.get(a["n"], 0))))
            cmb.currentIndexChanged.connect(lambda _i, c=cmb, n=a["n"]: self._set_fssb(n, c.currentData()))
            cmb.setStyleSheet(f"font-size:{self._fs(17)}px; padding:4px;")
            self.fssb_combos[a["n"]] = cmb
            row.addWidget(cmb, 1)
            self.extra.addLayout(row)
            if a["now"]:
                self._lab(f"参考: 機械の今の値は {a['now']} 番です。差した所を見て選んでください。", GREY)
        if why:
            self._lab(why, RED)
        elif F.done_already(asked, self._fssb_pick):
            self._lab("機械は、もうこの番号になっています。FSSB 画面の操作は要りません。", GREENB)
        else:
            steps = ["操作モードのつまみを MDI に合わせます（FANUC 0i-MD の画面。31i など他の機種は、キーの名前や場所が違うことがあります）",
                     "［SYSTEM］キー → 続きキー［▶］（写真1）→［FSSB］（写真2）",
                     "［軸］（写真3）。0i-MD ではこの名前です"]
            steps += [f"{a['axis']}軸の行の M1（写真5）に {self._fssb_pick[a['n']]} を入れます。入れ方は［(操作)］（写真4）から。"
                      "入れ終わりに［SETTING］（設定）を押します（この部分は写真がまだありません）" for a in asked]
            steps += ["次の頁で、電源を入れ直します"]
            self._lab("\n".join(f"{i}. {t}" for i, t in enumerate(steps, 1)), f"font-size:{self._fs(16)}px;")
            self._lab("口の番号は、写真6の JF101=1・JF102=2・JF103=3・JF104=4 です。"
                      "この番号は、パラメータの画面や G10 では入れません（FSSB 画面だけで入れます）。", AMBER)
        self._lab("測り終わって機械を元に戻すときは、同じ画面で M1 を 0 に戻します。", GREY)
        self.b_main.setText("画面で入れました。次へ ▶")
        self.b_main.setEnabled(not why)

    def _set_fssb(self, n, port):
        self._fssb_pick = {**self._fssb_pick, n: port}
        self._render_keep()

    # ---------------------------------------------------------------- ④ 書く
    def _page_write(self):
        job = self.job
        if job is None:                                          # 書く内容を作り直している間（原点確立を切り替えた時）
            self._set_bands([])
            self.lbl_title.setText("機械に書きます")
            self.lbl_text.setText("書く内容を作り直しています…")
            return
        needs = M.write_needs(job["items"])
        self.power_needed, self.ref_axes = needs["power_cycle"], (needs["ref_axes"] if self.switch else [])      # 原点の頁は出さない（決め直しは任意。切替の道だけ、読み戻しのあとで選ぶ）
        _om, _why = self._origin_now()
        if hasattr(self, "_origin_planned") and _om != self._origin_planned:        # 書く物を見て ON が決まった（ピッチエラー補正）: ON で作り直す
            self._make_job()
            return
        if _om == "on":                                          # ON のときだけ、原点復帰の頁を出す
            self.ref_axes = list(needs["ref_axes"]) or [""]
        self._set_bands([])
        self.lbl_title.setText("機械に書きます")
        self.lbl_text.setText(f"{len(job['items'])} 件を書きます。書く前に、機械の今の中身は控えてあります。")
        try:                                                 # 特注の表から来た値は、どの表（層）の値かを数えて出す
            smap = getattr(self.planner.w, "_tk_src_map", None) or {}
            cnt = {}
            for it in job["items"]:
                lay = smap.get(str(int(it["no"])))
                if lay:
                    cnt[lay] = cnt.get(lay, 0) + 1
            if cnt:
                self._lab("書く値の出どころ（特注の表）: " + "・".join(f"{k} {v}件" for k, v in cnt.items())
                          + "。残りは、製品データと標準の値です。", GREY)
        except Exception:                                    # noqa: BLE001
            pass
        if job.get("stage1"):
            self.power_needed = True
            self.lbl_title.setText("機械に書きます（1回目: モーター番号だけ）")
            self.lbl_text.setText(f"{len(job['items'])} 件を書きます（モーター番号 2020 と、サーボの初期化 2000）。"
                                  "書く前に、機械の今の中身は控えてあります。残りの値は、電源を入れ直したあと（2回目）に書きます。")
        _sc = self._stop_cautions()                          # 書く前にも、壊れる注意を全文で出す（書くボタンを押すとき、読んだかを1回聞く）
        if _sc:
            from . import cautions
            self._lab(cautions.text_of(_sc), RED)
        self._semi_notes()
        for line in (needs["lines"][:1] if self.switch else needs["lines"]):
            self._lab(line, AMBER)
        if self.switch and needs["ref_axes"]:
            self._lab("原点のビット（N1815 の APZ）は 0 になります。決め直すかは、読み戻しのあとで選びます（基本は決め直さない）。", AMBER)
        elif needs["ref_axes"] and _om == "on":
            self._lab("原点のビット（N1815 の APZ）が変わります。原点確立が ON なので、書いたあとに原点復帰で原点を決め直します。", AMBER)
        elif needs["ref_axes"]:
            self._lab("原点のビット（N1815 の APZ）が変わります。原点は決め直さなくて構いません（原点のアラーム DS0300 が出ても、測定プログラムは送れます）。"
                      "機械が起動を受け付けない時だけ、操作盤の原点復帰で決め直します。", GREY)
        self._origin_box(_om, _why)
        _mine = M.focas_ops.own_apc_for(job.get("cnc_id")) if _om == "off" else ()
        if _mine:
            self._lab("この回に 1815 を書いた軸の原点のアラーム（DS0300）が残っています。原点確立なしなので、止めずに続けて書きます。", GREY)
        zl = "" if self.switch else self._zero_lines(job["items"])
        if zl:
            self._lab(zl, GREY)
        from . import focas_ops
        emode = focas_ops.easy_estop_mode()                       # 非常停止を押して書く（estop_only）／もどして書く（released_only）／どちらでも
        want = {"estop_only": 1, "released_only": 0}.get(emode)
        now = getattr(self, "_estop_now", None)
        ready = want is None or now is None or now == want          # 読めないときは止めない（確かめるで分かる）
        aut = getattr(self, "_aut_now", None)
        if emode == "released_only":
            self.art.set_svg(easy_art.estop(False))
        elif emode == "estop_only":
            self.art.set_svg(easy_art.estop_press(False))
        else:
            self.art.set_svg(easy_art.dial(easy_art.MODE_INDEX["MDI"], easy_art.MODE_INDEX["メモリ運転"], False))
        self._lab(f"書く前に、{self.unit}号機でやること（機械を読んで、分かる所は印が付きます）",
                  f"color:#1F3F96; font-size:14px; font-weight:800;")
        if want is not None:
            title = "非常停止を押す（書くあいだは押したまま）" if want == 1 else "非常停止をもどす（この機械は、もどした状態で書く設定です）"
            if now is None:
                self._state_row(title, "目で確かめてください", None)
            elif now == want:
                self._state_row(title, "押されています" if want == 1 else "もどしてあります", True)
            else:
                self._state_row(title, "まだ押されていません" if want == 1 else "押されたままです", False)
        from .easy_mode import AUT_TO_DIAL
        dial_now = AUT_TO_DIAL.get(aut)
        if aut is None or dial_now is None:
            self._state_row("操作モードのつまみを MDI に合わせる", "目で確かめてください", None)
        elif dial_now == easy_art.MODE_INDEX["MDI"]:
            self._state_row("操作モードのつまみを MDI に合わせる", "MDI です", True)
        else:
            self._state_row("操作モードのつまみを MDI に合わせる", f"いまは「{easy_art.MODES[dial_now]}」です", False)
        if emode == "estop_only":
            self._lab("この機械は、非常停止を押した状態で書く設定です。押していないと、書く前の確かめで止まります。", GREY)
        # 「書けるか確かめる」のボタンは無い（2026-12-25 ゆうさん「意味ないよね」）。「書く」を押すと、同じ値を1件書いて確かめてから、続けて本番を書く
        # （確かめが通らなければ、そこで止めて理由を出す。型を確かめ済みの機械でも、書く許可の確認として1件は書く）
        self.b_main.setText(f"書く（{len(job['items'])} 件）")
        self.b_main.setEnabled(ready and not self._outcome.get("state") == "done")
        if self._outcome.get("text"):
            self._msg(self._outcome["text"], RED if self._outcome.get("state") in ("protected", "failed", "stopped", "not_ready") else
                      GREENB if self._outcome.get("state") in ("ok", "done") else AMBER)
        if self._outcome.get("state") == "stopped":
            # 書いている途中で止まった: 次の手を出す（洗い出し D9）。同じ値を書き直すので、書き終わった所はそのまま
            self._lab("途中で止まりました。機械とつながっているか（LAN・電源）を確かめて、もう一度「書く」を押してください。"
                      "全部を書き直します（書き終わった項目は同じ値なので変わりません）。"
                      "元に戻したいときは、書く前の控えから戻せます。", AMBER)
        if self.switch and self._outcome.get("state") == "stopped":   # 切替: 控えを取り直して、残りだけ書く
            self._btn("控えを取り直して、残りを書く", lambda: self._go(MP.first(False, switch=True)), "back")

    @staticmethod
    def _zero_lines(items):
        """書く表の「測るあいだ 0 にする物」（1850・1851・1852）。分割はバックラッシ補正を 0 にして測る決まりなので、書くときにまとめて 0 にする
        （専用の確かめの頁は出さない。2026-12-14 ゆうさん）。0 になる行だけ「今の値 → 0」を出す。"""
        rows = [it for it in items or [] if int(it["no"]) in (1850, 1851, 1852)]
        if not rows:
            return "測るあいだ 0 にする物（1850・1851・1852）: 機械の値がもう 0 なので、書きません。"
        return "測るあいだ 0 にする物も、いっしょに書きます: " + "　".join(
            f"N{int(it['no']):05d} {it.get('label') or ''} {it['old']} → {it['new']}" for it in rows)

    def _log_path(self):
        return self.settings.get("focas_write_log_csv") or None

    def _do_trial(self):
        if self._busy or self._writing:
            return self._busy_say()
        self._abort_clients(only="poll")                 # 非常停止を読んでいる通信があれば止める（機械に同時につながない）
        self._busy = True
        self._msg("書けるか確かめています…", AMBER)
        st = self._msettings()

        def work():
            client = self._new_client("op")
            try:
                client.call("connect", {"host": self.job["host"], "port": self.job["port"],
                                        "timeout": focas_client.connect_timeout(self.settings),
                                        "families": dict(self.settings.get("focas_families") or {})})
                return M.run_trial(client, st, self.job, ignore_unit=self.unit, save=self._sw_save_verified,
                                   log_path=self._log_path())
            finally:
                try:
                    client.close()
                except Exception:
                    pass

        def done(res):
            self._busy = False
            if not isinstance(res, dict) or "__error__" in res:
                res = {"state": "failed", "text": "試し書きができませんでした: " + str((res or {}).get("__error__"))}
            self._outcome = res
            self.trial_ok = res["state"] == "ok"
            self._render()
        self._spawn(work, done, limit=120, what="機械に書けるか確かめている")

    def _do_write(self):
        if self._busy or self._writing:
            return self._busy_say()
        _sc = self._stop_cautions()
        if _sc and getattr(self, "_caution_ack", None) != tuple(c["key"] for c in _sc):
            from . import cautions
            r = QtWidgets.QMessageBox.warning(
                self, "書く前の注意（間違うと壊れます）", cautions.text_of(_sc) + "\n\n読んで、確かめましたか？",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No)
            if r != QtWidgets.QMessageBox.Yes:
                return
            self._caution_ack = tuple(c["key"] for c in _sc)            # 同じ製品では1回だけ聞く
        # 型がまだ確かめられていない番号があるときだけ、同じ値を1件書いて確かめてから、続けて本番を書く（機械の書き込み口は、確かめていない型を書かない作り）。
        # 型が全部確かめ済み（設定に残る）なら、確かめは無し。本番の1件目を書いて読み戻し、合わなければ1件目で止める（書く許可が無ければ、断られて1件も変わらない）
        need_trial = not self.trial_ok and bool((self.job or {}).get("verify_keys"))
        self._abort_clients(only="poll")
        self._busy = self._writing = True
        self.b_main.setEnabled(False)
        self._msg(("書けるか確かめてから、" if need_trial else "") + "書いています…（終わるまで機械にさわらないでください）", AMBER)
        self._sw_write_started()
        st = self._msettings()

        def work():
            client = self._new_client("op")
            try:
                client.call("connect", {"host": self.job["host"], "port": self.job["port"],
                                        "timeout": focas_client.connect_timeout(self.settings),
                                        "families": dict(self.settings.get("focas_families") or {})})
                if need_trial:
                    tr = M.run_trial(client, st, self.job, ignore_unit=self.unit, save=self._sw_save_verified,
                                     log_path=self._log_path())
                    if tr.get("state") != "ok":
                        return {"__trial__": tr}               # 確かめが通らない: 本番は1件も書かない
                    self.trial_ok = True
                return M.run_write(client, st, self.job, ignore_unit=self.unit, log_path=self._log_path(),
                                   on_item=lambda i, it: self.progress_sig.emit(f"{i + 1}/{len(self.job['items'])} N{it['no']:05d}"))
            finally:
                try:
                    client.close()
                except Exception:
                    pass

        def done(res):
            self._busy = self._writing = False
            if isinstance(res, dict) and "__trial__" in res:
                res = res["__trial__"]
                self.trial_ok = False
                self._outcome = res
                self._sw_write_ended(res.get("state") or "")
                self._render()
                return
            if not isinstance(res, dict) or "__error__" in res:
                res = {"state": "stopped", "text": "書込が止まりました: " + str((res or {}).get("__error__")), "res": None}
            self._outcome = res
            self._sw_write_ended(res["state"])
            if res["state"] == "protected":
                self.trial_ok = False
            if res["state"] == "done":
                r = res["res"]
                self.power_needed = self.power_needed or r.power_cycle
                self._own_apc = M.own_apc_allowed(self.job)         # 1815 を書いた軸の DS0300 は、出た時期（書いた直後・電源の入れ直しのあと）に関わらず、プログラムを送る時も止めない
                focas_ops.remember_own_apc(self.job.get("cnc_id"), self.job["items"], True)      # 画面が作り直されても、続けて書く・送る点検で使う
                if r.ref_return and not self.ref_axes and (self.switch or self._origin_now()[0] == "on"):
                    self.ref_axes = [""]
                self._go(self._after_write())
                return
            self._render()
        self._spawn(work, done, limit=(120 if need_trial else 0) + 90 + 15 * len((self.job or {}).get("items") or []),
                    what="機械に書いている")

    # ---------------------------------------------------------------- 電源を入れ直す → 確かめる
    def _stage2_begin(self):
        """1回目（モーター番号だけ）を書いて電源を入れ直した。機械を読み直して、控えを取り直し、残りの差を書く一覧にする（2回目）。"""
        if self._busy:
            return self._busy_say()
        self._stage2_wait, self._stage2 = True, True
        self.job = self.job_full = None
        self._job_error = ""
        self.excluded = None
        self.rows = []
        self.rd, self._rd_unit = None, ""
        self._bk, self._bk_key = None, None
        self.trial_ok = False
        self._checked, self._outcome = None, {}
        self.power_needed, self.ref_axes = False, []
        self._read()

    def _page_power(self):
        self._set_bands([])
        if (self.job or {}).get("stage1"):
            self.cycled = True
            self.lbl_title.setText("電源を入れ直してください（モーター番号を書きました）")
            self.lbl_text.setText("機械の電源の「切」を押して、画面が消えたら「入」を押します。入れ直したら下のボタンを押すと、"
                                  "機械を読み直して、残りの値を書く一覧を作ります。")
            self.art.set_svg(easy_art.power(False, True, 0.0))
            self.b_main.setText("入れ直しました。残りの値へ")
            self.b_main.setEnabled(not self._busy)
            if self._outcome.get("text"):
                self._msg(self._outcome["text"], AMBER)
            return
        self.cycled = self.power_needed
        if self._checked is None:
            self.lbl_title.setText("電源を入れ直してください" if self.power_needed else
                                   "読み戻して確かめます" if self.job.get("fssb_skip") else "書けました。読み戻して確かめます")
            self.lbl_text.setText("機械の電源の「切」を押して、画面が消えたら「入」を押します。" if self.power_needed
                                  else "下のボタンで、書いた値を読み戻します。")
            self.art.set_svg(easy_art.power(False, True, 0.0))
            for line in M.write_needs(self.job["items"])["lines"][1:]:
                self._lab(line + "（このあとの手順で行います）", AMBER)
            left = self._m1_leftover()
            if left:
                self._lab(F.m1_line(left), AMBER)
            self.b_main.setText("入れ直しました。確かめる" if self.power_needed else "確かめる")
            self.b_main.setEnabled(True)
            if self._outcome.get("text"):
                self._msg(self._outcome["text"], AMBER)
            if self.switch and self.power_needed:
                self._sw_restart_extra()
            return
        ck = self._checked
        if not ck["ok"]:
            self.lbl_title.setText("まだ確かめられません")
            self.lbl_text.setText(ck["error"])
            self.art.set_svg(easy_art.power(False, True, 0.0))
            self.b_main.setText("もう一度確かめる")
            self.b_main.setEnabled(True)
            return
        self.art.set_svg(easy_art.auto(ck["all_ok"], "確かめました" if ck["all_ok"] else "違う項目があります"))
        self.lbl_title.setText(("FSSB の口を確かめました" if (self.job or {}).get("fssb_skip") else "書いた値を確かめました")
                              if ck["all_ok"] else "違う項目があります")
        self.lbl_text.setText("")
        for r in ck["rows"]:
            if r.get("m1"):                         # セミクロなのに M1 が残っている軸: 1行で知らせるだけ（止めない）
                self._lab(r["note"], AMBER)
                continue
            mark = "✓" if r["ok"] else "✗"
            self._lab(f"{mark} N{r['no']:05d} {r['label'] or '-'}　機械 {r['now']}／{'選んだ番号' if r.get('fssb') else '書いた値'} {r['want']}"
                      + (f"　（{r['note']}）" if r["note"] else ""), "font-size:13px; color:#16864C;" if r["ok"] else "font-size:13px; color:#B02A20; font-weight:bold;")
        self._set_bands(self._battery_bands(M.split_alarms(ck["alarms"], self.settings, self.unit)[0]))
        self.b_main.setText("次へ ▶" if ck["all_ok"] else "もう一度確かめる")
        self.b_main.setEnabled(True)
        if ck["all_ok"] and self.switch:
            self._sw_power_extra(ck)
        elif ck["all_ok"] and self._sw_ready_note:
            self._lab(self._sw_ready_note, GREENB)
        elif ck["all_ok"] and self._sw_ready_warn:
            self._lab(self._sw_ready_warn, AMBER)
        bad = [r["no"] for r in ck["rows"] if not r["ok"] and not r.get("fssb")]
        if bad:                                          # 読み戻しが違う: 違う所だけ書き直す道（洗い出し D10）
            self._btn(f"違う項目だけ、もう一度書く（{len(bad)} 件）", lambda: self._rewrite_only(bad), "back")
        if any(r.get("fssb") and not r["ok"] for r in ck["rows"]):
            self._btn("FSSB画面の案内にもどる", self._fssb_again, "back")

    def _fssb_again(self):
        self.job = {k: v for k, v in self.job.items() if k != "fssb_want"}
        self._checked, self._outcome = None, {}
        self._go("fssb")

    def _rewrite_only(self, nos):
        """読み戻しで違った番号だけを、書く頁でもう一度書く（書くのは、書く頁で［書く］を押したとき）。"""
        want = set(nos)
        items = [it for it in (self.job or {}).get("items") or [] if it.get("no") in want]
        if not items:
            return
        self.job = dict(self.job, items=items)
        self._checked, self._outcome = None, {}
        self._go("write")

    def _do_check(self):
        if self._busy:
            return self._busy_say()
        self._busy = True
        self.b_main.setEnabled(False)
        self._msg("機械につないで、読み戻しています…", AMBER)

        def done(res):
            self._busy = False
            if not isinstance(res, dict) or "__error__" in res:
                res = {"ok": False, "error": str((res or {}).get("__error__")), "rows": [], "alarms": []}
            res["all_ok"] = bool(res["ok"] and res["rows"] and all(r["ok"] for r in res["rows"]))
            self._checked = res
            if res["ok"]:
                self._sw_note_alarms((self.job or {}).get("cnc_id"), res.get("alarms"))
            if res["all_ok"]:
                if self.switch:
                    self._sw_checked_ok(res["rows"])
                elif not (self.job or {}).get("fssb_skip"):
                    self._prepare_switch()
            self._render()
        self._spawn(lambda: M.check_step(self.settings, lambda st: self._new_client("op"), self.job), done,
                    limit=120 + 5 * len((self.job or {}).get("items") or []), what="機械から読み戻している")

    # ---------------------------------------------------------------- 測定プログラムを送る
    # かんたん作成の段④と同じ中身（easy_machine_in.prog_*）。読むだけで状況を出し、［送る］を押したときだけ書く。
    def _masters(self):
        if getattr(self, "_masters_cache", None) is None:
            try:
                from . import masters
                self._masters_cache = masters.load_masters(self.settings)
            except Exception:
                self._masters_cache = {}
        if self._cond_once():                              # 「今回だけ手で入れる」: 主画面の値で作る（登録はしない。2026-12-12 送る頁で作れなかった）
            try:
                return self.env["once_masters"](self._masters_cache)
            except Exception:
                pass
        return self._masters_cache

    def _cond_once(self):
        try:
            return bool(self.env.get("once_masters") and self.env.get("cond_once_fn") and self.env["cond_once_fn"]())
        except Exception:
            return False

    def _model(self):
        m = str(self.env.get("model") or "").strip()
        if not m and self.env.get("model_fn"):
            try:
                m = str(self.env["model_fn"]() or "").strip()
            except Exception:
                m = ""
        if not m:
            # 画面の型式の欄が空のとき（はじめてモードは製品データから入る）: 測る製品の型式を使う。
            # 2026-12-12 29号機で、欄が空のまま「この型式の測定条件が見つかりません」と出た
            m = next((str(p.get("model") or "").strip() for p in (self.products or []) if str(p.get("model") or "").strip()), "")
        return m

    def _kind_args(self, tilt=None):
        """測り方の段で選んだ測定の種類（モーター／駆動装置／フルクロ）と、種類別の表。選んでいなければ ("", "", None)。
        tilt（これから作るプログラムが傾斜か）を渡すと、その軸（回転/傾斜）で選んだ種類を使う。"""
        try:
            kind, scale = (self.env["kind_fn"](tilt) if tilt is not None else self.env["kind_fn"]()) if self.env.get("kind_fn") else ("", "")
            # 表は種類を選んでいなくても渡す（種類が空の行＝型式の標準の登録を、最後の頼りに使う。2026-12-05 洗い出し）
            table = self.env["kind_table_fn"]() if self.env.get("kind_table_fn") else None
        except Exception:
            return "", "", None
        return (kind or ""), (scale or ""), table

    def _skip_params(self):
        """［パラメータは書かない］: 書き込みも電源の入れ直しもしないで、測定プログラムだけ送る。"""
        if self._busy:
            return self._busy_say()
        self.params_skipped = True
        if self._full_picked():
            # 値は書かなくても、フルクロなら FSSB の口は人が画面で入れる（2026-12-18）。軸と控えは「決まったこと」の頁で取る
            if self.job is None and not self._job_error and self.page != "decide":
                self._skip_for_full = True
                self._go("decide")
                return
            if self.job is not None and not self.job.get("fssb_skip"):
                job = dict(self.job, items=[], fssb_axes=self._full_axes(), fssb_skip=True)
                job.pop("fssb_want", None)
                if F.needs(job):
                    self.job, self._fssb_pick = job, {}
                    self.power_needed, self.ref_axes = False, []
                    self._checked, self._outcome = None, {}
                    self._go("fssb")
                    return
        self._skip_for_full = False
        self._enter_prog()

    def _enter_prog(self):
        if self._prep()[1] == "manual":                     # 測定プログラムは自分で作る: 送らずに終える（機械で用意する手順へ）
            self.prog_sent = False
            self._finish()
            return
        self.prog_rd, self.prog_results, self.prog_sent = None, {}, False
        self._prog_error, self._prog_checks = "", {}
        self._prog_tilt, self._prog_choice = self.measure_tilt if self.two_axis() else None, None   # 製品の頁で選んだもの（聞き直さない）
        self._prog_axis = ""                     # パラメータを書かなかったとき、人が選んだ動かす軸
        self._prog_make_plan()
        self._go(MP.after("power"))

    def _prog_axes(self):
        """測定プログラムで動かす軸の候補 [(種別, 軸の文字)]。書いた軸（rows）。書いていなければ、人が選んだ軸。"""
        axes = [(str(r.get("kind") or ""), str(r.get("axis") or "")) for r in (self.rows or []) if r.get("axis")]
        if not axes and getattr(self, "_prog_axis", ""):
            kinds = [p.get("kind") or "" for p in (self.products or [])]
            axes = [(kinds[0] if len(kinds) == 1 else "", self._prog_axis)]
        return axes

    def _prog_axis_names(self):
        try:
            names = [str(n).upper() for n in ((self.rd or {}).get("probe") or {}).get("axis_names") or [] if n]
        except Exception:
            names = []
        return names or ["X", "Y", "Z", "A", "B", "C"]

    def _prog_pick_axis(self, letter):
        self._prog_axis = str(letter or "").upper()[:1]
        self._prog_choice = None
        self._prog_reset()
        self._prog_make_plan()
        self._render()

    def _prog_make_plan(self):
        ready = self._sw_prog_plan()                     # 切替: 前もって用意した CARTO のプログラム
        if ready is not None:
            self.prog_plan = ready
            return
        try:
            kinds_of_products = [p["kind"] for p in self.products]
            tilt_now = self._prog_tilt if self._prog_tilt is not None else WP.decide_kind(kinds_of_products)[0]
            kind, scale, table = self._kind_args(tilt_now)          # 回転と傾斜で種類が違うときは、作る軸の種類で
            if not kind and table and self.env.get("set_kind"):
                # その軸に登録した種類が 1 つだけなら、それを使う（聞いても答えは 1 つ。2026-12-12 TWA-200 傾斜はセミ・モーターだけ）
                from . import kind_conditions as KC
                only = KC.kinds_of(table, self._model(), bool(tilt_now))
                if len(only) == 1:
                    try:
                        self._prog_set_kind(only[0], bool(tilt_now))
                        kind, scale, table = self._kind_args(tilt_now)
                    except Exception:
                        pass
                elif only:
                    # 種類の登録が複数あるのに選んでいない: 黙って別の登録（種類なし）で作らない（設計 B5b）
                    self.prog_plan = {"problems": ["測定の種類を選んでください（この型式には種類ごとの登録があります）"],
                                      "programs": [], "slots": [], "allowed": [], "choice": "", "ambiguous": False,
                                      "tilt": bool(tilt_now)}
                    return
            self.prog_plan = M.prog_plan(self._prog_settings(),
                                         self._model(), [p["kind"] for p in self.products],
                                         tilt=self._prog_tilt, choice=self._prog_choice or self.env.get("choice_pref") or None,
                                         masters_dict=self._masters(),
                                         kind=kind, scale=scale, kind_table=table,
                                         axes=self._prog_axes(), overrides=getattr(self, "_prog_clamp_over", None), unit=self.unit)
            if (self.env.get("choice_auto") and not self._prog_choice and self.prog_plan.get("has_repeat")
                    and self.prog_plan.get("choice") == "division" and "one" in (self.prog_plan.get("allowed") or [])):
                # 登録に再現性があるのに、分割だけで始まっていた（2026-12-25 ゆうさん）: 最初は「分割＋再現」。人が選び直した物は変えない
                self.prog_plan = M.prog_plan(self._prog_settings(),
                                             self._model(), [p["kind"] for p in self.products],
                                             tilt=self._prog_tilt, choice="one",
                                             masters_dict=self._masters(),
                                             kind=kind, scale=scale, kind_table=table,
                                             axes=self._prog_axes(), overrides=getattr(self, "_prog_clamp_over", None), unit=self.unit)
        except Exception as e:
            self.prog_plan = {"problems": [f"測定プログラムを作れませんでした: {e}"], "programs": [], "slots": [], "allowed": [],
                              "choice": "", "ambiguous": False, "tilt": False}

    # ---- カスタマイズ（送る前に、作るプログラムの中身を変える）
    COND_KEYS = (("wheel", "wheel_pitch"), ("worm", "worm_pitch"), ("range", "worm_range"), ("start", "worm_start"),
                 ("wstart", "wheel_start"), ("wend", "wheel_end"))
    PROG_KEYS = (("fanuc_preswing", "前振り（°）", 10.0), ("fanuc_swing_dwell_sec", "振ったあとの待ち（秒）", 1.0),
                 ("fanuc_dwell_sec", "測る位置で止まる時間（秒）", 1.0), ("fanuc_reset_swing", "初めのバックラッシ消しの振り（°）", 10.0))

    def _prog_reg_params(self):
        """登録どおりの測り方（今回だけの手の値を混ぜない）。比べる元。"""
        try:
            tilt = self._prog_tilt_now()
            kind, scale, table = self._kind_args(tilt)
            if getattr(self, "_masters_cache", None) is None:
                self._masters()
            d = WP.division_conditions(self._masters_cache or {}, self._model(), tilt, kind=kind, scale=scale, kind_table=table)
            return dict(d.get("params") or {})
        except Exception:
            return {}

    def _prog_custom_lines(self):
        """変えた所（登録と違う所）を出す。"""
        out = []
        ch = getattr(self, "_prog_custom_diff", None) or []
        if ch:
            out.append("変えた項目（登録と違います）: " + "、".join(ch))
        return out

    def _prog_customize(self):
        get, put = self.env.get("cond_get"), self.env.get("cond_set")
        if not get or not put:
            self._msg("この画面では、中身を変えられません", RED)
            return
        tilt = self._prog_tilt_now()
        reg = self._prog_reg_params()
        cur = dict(get() or {})
        s = dict(self.settings, **(getattr(self, "_prog_custom", None) or {}))
        dlg = ProgCustomizeDialog(self, tilt, cur, reg, {k: float(s.get(k, d) if k != "fanuc_reset_swing" else s.get(k, s.get("fanuc_preswing", d)))
                                                         for k, _l, d in self.PROG_KEYS},
                                  bool(s.get("fanuc_counter_reset", True)), bool(self.env.get("cond_register")),
                                  count_fn=self._prog_count_fn(get, put))
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        vals, prog, m00, register = dlg.values()
        for k, v in vals.items():
            try:
                put(k, v)
            except Exception:
                pass
        if self.env.get("set_cond_once"):
            self.env["set_cond_once"]()                   # 主画面の値で作る（今回だけ。登録はしない）
        self._prog_custom = dict(prog, fanuc_counter_reset=m00)
        self._prog_custom_diff = dlg.diff_names()
        msg = ""
        if register:
            try:
                msgs = self.env["cond_register"](tilt)
                msg = "登録しました: " + "　".join(msgs or [])
                self._masters_cache = None
                self._prog_custom_diff = [n for n in self._prog_custom_diff if n in dlg.prog_names()]
            except Exception as e:
                msg = f"登録できませんでした: {e}"
        self._prog_make_plan()
        self._render_keep()
        if msg:
            self._msg(msg, GREENB if msg.startswith("登録しました") else RED)

    def _prog_count_fn(self, get, put):
        """窓の中で「全部で◯点」を出す関数。点数は主画面と同じ数え方（plan_fn）で、値を入れて数えたら元に戻す。"""
        plan = self.env.get("plan_fn")
        if plan is None:
            return None

        def count(vals):
            before = dict(get() or {})
            try:
                for k, v in vals.items():
                    put(k, v)
                p = plan() or {}
                return int(p.get("total") or 0) or None
            except Exception:
                return None
            finally:
                for k, v in before.items():
                    try:
                        put(k, v)
                    except Exception:
                        pass
        return count

    def _prog_tilt_now(self):
        """これから作るプログラムが傾斜か（製品の頁で選んだもの。無ければ製品の種別から）。"""
        if self._prog_tilt is not None:
            return bool(self._prog_tilt)
        return bool(WP.decide_kind([p["kind"] for p in self.products])[0])

    def _prog_kinds(self):
        """作るプログラムの軸（回転/傾斜）で登録した種類と、選んだ種類。主画面の軸ではなく、測る軸で引く（2026-12-12
        29号機: 傾斜を測るのに回転の種類を聞き、選んでも「測定条件が見つかりません」になった）。"""
        fn = self.env.get("kinds_fn")
        if not fn:
            return [], ""
        try:
            try:
                return fn(self._prog_tilt_now())
            except TypeError:
                return fn()
        except Exception:
            return [], ""

    def _prog_set_kind(self, kind, tilt=None):
        fn = self.env["set_kind"]
        try:
            fn(kind, self._prog_tilt_now() if tilt is None else bool(tilt))
        except TypeError:
            fn(kind)

    def _prog_pick_kind(self, kind):
        try:
            self._prog_set_kind(kind)
        except Exception as e:
            self._prog_error = f"種類を入れられませんでした: {e}"
        self._masters_cache = None
        self._prog_clamp_over = None                         # 条件を選び直したら、登録のクランプに戻す
        self._prog_reset()
        self._prog_make_plan()
        self._render()

    def _prog_register(self, key):
        """測り方の登録画面を開き、閉じたら送るプログラムを作り直す（登録できていれば、そのまま先へ進める）。"""
        try:
            self.env[key]()
        except Exception as e:
            self._prog_error = f"登録の画面を開けませんでした: {e}"
        self._masters_cache = None                           # 登録した内容を読み直す（前の写しのままだと、エラーが消えない）
        self._prog_reset()
        self._prog_make_plan()
        self._render()

    def _clamp_learn(self, plan, res):
        """クランプ付きが全部読み戻しまで合って送れたら、その号機・軸のM番号として覚える（次から自動で入る）。"""
        try:
            cfg = (plan or {}).get("clamp_cfg") or {}
            items = res.get("items") or []
            if (not cfg.get("fanuc_clamp_enabled") or (plan or {}).get("clamp_block") or not items
                    or not all(it.get("written") and it.get("match") is True for it in items)):
                return
            from . import clamp_mcodes as CM
            if CM.remember(self.settings, self.unit, plan.get("axis"), cfg["fanuc_clamp_mcode"], cfg["fanuc_unclamp_mcode"], plan.get("clamp_mode", "")):
                cb = self.env.get("save_settings")
                if cb:
                    cb()
        except Exception:
            pass

    def _prog_clamp_edited(self, vals):
        self._prog_clamp_over = dict(vals)
        self._prog_reset()
        self._prog_make_plan()
        self._render_keep()

    def _prog_reset(self):
        self.prog_rd, self.prog_results, self.prog_sent, self._prog_error = None, {}, False, ""

    def _prog_kind_changed(self, v):
        self._prog_tilt = bool(v)
        self._prog_choice = None
        self._prog_reset()
        self._prog_make_plan()
        self._render()

    def _prog_choice_changed(self, key):
        if key == (self.prog_plan or {}).get("choice"):
            return
        self._prog_choice = key
        self._prog_reset()
        self._prog_make_plan()
        self._render()

    def _prog_host(self):
        if self.job:
            return self.job["host"], self.job["port"]
        pr = (self.rd or {}).get("probe") or {}
        return pr.get("host"), pr.get("port")

    def _prog_client_work(self, fn):
        def work():
            client = self._new_client("op")
            try:
                return fn(client)
            finally:
                try:
                    client.close()
                except Exception:
                    pass
        return work

    def _prog_read(self):
        """機械の中を読む（読むだけ）。つなぐ → 控え → 点検 → 機械の中の確認。"""
        host, port = self._prog_host()
        plan = self.prog_plan
        self._busy = True
        self._prog_error = ""
        self._render()
        st = self._msettings()
        allowed = M.prog_allowed(st, self.unit) + self._own_allowed()

        def done(res):
            self._busy = False
            if not isinstance(res, dict) or "__error__" in res:
                self._prog_error = str((res or {}).get("__error__") or "機械を読めませんでした")
                self.prog_rd = None
            else:
                self.prog_rd = res
            self._render()
            self._alert_full(((res or {}).get("chk") or {}).get("reasons") if isinstance(res, dict) else None)
        self._spawn(self._prog_client_work(lambda c: M.prog_read(
            c, self.settings, plan, host=host, port=port, unit=self.unit, controllers_list=self.planner.controllers(), allowed=allowed,
            progress=lambda d, t, n: self.progress_sig.emit(f"元の値の控え {d}/{t}: {n}"), root=self.env.get("backup_root"),
            full_folder=str(((self.job_full or self.job or {}).get("backup_folder")) or ""))), done,
            limit=600, what="機械の中を読んでいる")

    def _prog_reread(self):
        """もう一度確かめる（非常停止をもどしたあとなど）。控えは、取ったものをそのまま使う。"""
        if self._busy:
            return self._busy_say()
        if self.prog_rd is None or self.prog_sent:
            self._prog_reset()
            self._render()
            return
        host, port = self._prog_host()
        plan, rd = self.prog_plan, self.prog_rd
        self._busy = True
        self._render()

        def done(res):
            self._busy = False
            if not isinstance(res, dict) or "__error__" in res:
                self._prog_error = str((res or {}).get("__error__") or "機械を読めませんでした")
            else:
                self.prog_rd = res
            self._render()
            self._alert_full(((res or {}).get("chk") or {}).get("reasons") if isinstance(res, dict) else None)
        allowed = M.prog_allowed(self._msettings(), self.unit) + self._own_allowed()
        self._spawn(self._prog_client_work(lambda c: M.prog_recheck(c, self.settings, plan, rd, host=host, port=port, unit=self.unit,
                                                                    allowed=allowed)), done,
                    limit=300, what="機械の中を読み直している")

    def _prog_open_cleanup(self, items):
        """古い測定プログラムの片付け（消すのは人が選んで確かめたものだけ）。"""
        from .prog_cleanup_ui import LeftoverDialog
        host, port = self._prog_host()
        rd = self.prog_rd

        def run(chosen, done):
            self._spawn(self._prog_client_work(
                lambda c: M.prog_cleanup(c, self.settings, rd, chosen, host=host, port=port,
                                          prefer=(M.prog_numbers(self.prog_plan) or [None])[0])), done)
        dlg = LeftoverDialog(self, items, run)
        self._cleanup_dlg = dlg
        dlg.exec()
        if dlg.results:                          # 消したら、機械の中を読み直す（控えも取り直す）
            self._prog_reread()

    def _prog_skip(self):
        if self._busy:
            return self._busy_say()
        self._finish()

    def _confirm_overwrite(self, numbers):
        """同じ番号を入れ替えてよいか（人が［入れ替える］を選んだとき、送る直前に確かめる）。試験では差しかえる。"""
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Warning)
        box.setWindowTitle("プログラムの入れ替え")
        box.setText("機械にある " + "・".join(f"O{n}" for n in numbers) + " は消えて、新しいものに入れ替わります。\n"
                    "消す前の中身は、いま取った控え（機械のプログラム一覧ごと）に入っています。\nよろしいですか？")
        yes = box.addButton("入れ替える", QtWidgets.QMessageBox.AcceptRole)
        no = box.addButton("やめる", QtWidgets.QMessageBox.RejectRole)
        box.setDefaultButton(no)
        box.exec()
        return box.clickedButton() is yes

    def _prog_which(self):
        """2軸の製品で、送るプログラムが動かすのはどちらか (傾斜か, 傾斜の軸の文字, 回転の軸の文字)。分からなければ None（絵を出さない）。"""
        kinds = {}
        for r in (self.rows or []):
            k, a = str(r.get("kind") or ""), str(r.get("axis") or "").upper()[:1]
            if a and k in ("傾斜", "回転"):
                kinds.setdefault(k, a)
        if "傾斜" not in kinds or "回転" not in kinds or not self.prog_plan:
            return None
        return (bool(self.prog_plan.get("tilt")), kinds["傾斜"], kinds["回転"])

    def _prog_axis_read(self):
        """送るプログラムで動かさない軸が、操作盤で取り外されているか（機械を読む。書かない）。axis_gate.gate の形。"""
        from . import axis_gate, easy_flow
        host, port = self._prog_host()
        used = easy_flow.program_axes(M.prog_nc(self.prog_plan))
        st = dict(self.settings, focas_port=port) if port else self.settings
        names, det = axis_gate.read_machine(st, host, self.factory)
        g = axis_gate.gate(names, det, used or None)
        care = {str(r.get("axis") or "").upper()[:1] for r in (self.rows or []) if r.get("axis")}
        if len(care) >= 2 and g.get("state") == axis_gate.LEFT_ON:
            # 製品の軸（傾斜・回転）が分かっている: 知らせるのは製品の「測らない方の軸」だけ。製品に関係ない軸
            # （X・Y・B・C など）まで「取り外してください」と並べない（2026-12-13 流れの写真 No.041）
            left = [a for a in g["left"] if a in care]
            g = dict(g, left=left, state=axis_gate.LEFT_ON if left else axis_gate.OK, care=sorted(care))
        return g

    def _prog_axis_ok(self, g):
        """測らない軸が有効のまま・読めないときは、大きい窓で止める（通常の画面の送る前の確かめと同じ。2026-12-05 写真で見つかった）。"""
        from . import axis_gate
        if g.get("state") == axis_gate.OK:
            return True
        ask = self.env.get("axis_gate_ask")             # 試験用: 窓の代わりに答える
        if ask is not None:
            return bool(ask(g))
        dlg = axis_gate.AxisGateDialog(self, g, self._prog_axis_read, interval_ms=1500, big=True,
                                       go_text="送る", verb="送る", which=self._prog_which())
        return dlg.exec() == QtWidgets.QDialog.Accepted

    def _prog_range_message(self):
        """送る前の控え（機械の今の全部の値）で、動かす軸の範囲（1320/1321）に、測る範囲が入るか。入らなければ理由の一文。"""
        rd, plan = self.prog_rd or {}, self.prog_plan or {}
        folder = rd.get("backup_folder")
        if not folder:
            return ""
        try:
            from pathlib import Path
            raw = (Path(folder) / "パラメータ.DAT").read_bytes().decode("cp932", errors="replace")
        except OSError:
            return ""
        tilt = bool(plan.get("tilt"))
        kind = "傾斜" if tilt else "回転"
        r = next((x for x in (self.rows or []) if x.get("kind") == kind and x.get("axis")), None)
        letter = (r or {}).get("axis") or (self._prog_axis or "")
        if not letter and len(self.rows or []) == 1:
            letter = self.rows[0].get("axis") or ""
        if not letter or letter not in M.AXES:
            return ""
        meas = plan.get("div_range") or (self.meas or {}).get(kind)
        return M.range_problem(raw, f"A{M.AXES.index(letter) + 1}", meas, name=f"{kind}（{letter}軸）")

    def _prog_do_send(self):
        """［送る］。1回だけ。機械に書くのは、ここだけ。"""
        plan, rd = self.prog_plan, self.prog_rd
        if self._busy:
            return self._busy_say()
        if self.prog_sent:
            return
        if rd is None or rd["chk"]["reasons"] or not plan or plan["problems"]:       # 黙って何も起きないのをやめる（理由を出す）
            why = (list(rd["chk"]["reasons"]) if rd is not None else ["機械の中身を、まだ読めていません"]) + (list(plan["problems"]) if plan else [])
            self._msg("いまは送れません: " + "／".join(why or ["もう一度確かめてください"]), RED)
            return
        if plan.get("clamp_block"):                     # クランプのM番号が未登録: M10・M11 を黙って入れて送らない
            self._msg("送っていません: " + plan["clamp_block"], RED)
            return
        msg = self._prog_range_message()
        if msg:                                        # 機械の今の範囲（1320/1321）に、測る範囲が入らない（書いた・書かないに関係なく見る）
            self._msg(msg + "。前の画面（決まったこと）で範囲を「範囲なしにする」にして書き直してください。送っていません。", RED)
            return
        ow = sorted(n for n, ck in self._prog_checks.items() if ck.isChecked())
        if ow and not self._confirm_overwrite(ow):
            return
        # 送る前に、測らない軸の取り外しを機械から読んで確かめる（読むだけ）
        self._busy = True
        self._msg("測らない軸が取り外されているか、機械を読んでいます…", AMBER)

        def checked(g):
            self._busy = False
            if not isinstance(g, dict) or "state" not in g:
                from . import axis_gate
                g = {"state": axis_gate.UNKNOWN, "left": [], "enabled": []}
            if not self._prog_axis_ok(g):
                self._msg("やめました（測らない軸を操作盤で取り外してから、もう一度［送る］を押してください。機械には何も書いていません）", RED)
                return
            self._prog_send_now(plan, rd, ow)
        self._spawn(self._prog_axis_read, checked)

    def _alert_full(self, reasons, res=None):
        """プログラムの登録数がいっぱいなら、大きな赤い窓で知らせる（消すのは人が選ぶ）。窓は描き直しのあとに出す。"""
        from . import full_alert
        if self._prog_later():                               # CARTO: ここでは送らずに進める（測る時に、通しの窓が聞く）
            return
        text = full_alert.full_reason(reasons) or full_alert.result_text(res)
        if text:
            QtCore.QTimer.singleShot(0, lambda: full_alert.show(self, text))

    def _prog_send_now(self, plan, rd, ow):
        host, port = self._prog_host()
        self._busy = self.prog_sent = True
        self._msg("送っています…（終わるまで機械にさわらないでください）", AMBER)
        self.b_main.setEnabled(False)

        def done(res):
            self._busy = False
            if not isinstance(res, dict) or "__error__" in res:
                e = (res or {}).get("__exc__")
                why = "／".join(getattr(e, "reasons", None) or [str((res or {}).get("__error__") or "")])
                self.prog_results = {}
                self._prog_error = "送れませんでした: " + why
                self._render()
                return
            self.prog_results = {it["number"]: it for it in res["items"]}
            self._clamp_learn(plan, res)
            self.prog_select = res.get("select")
            self._alert_full(None, res)
            self._prog_log(res)
            sent_programs.record(self.settings, res, cnc_id=rd["cnc_id"], folder=rd["folder"], unit=self.unit,
                                 machine=(self.env.get("serial_fn") or (lambda: ""))(), host=host, port=port)
            self._render()
        allowed = M.prog_allowed(self._msettings(), self.unit) + self._own_allowed()
        self._spawn(self._prog_client_work(lambda c: M.prog_send(
            c, self.settings, plan, rd, host=host, port=port, unit=self.unit, overwrite_numbers=ow, allowed=allowed,
            progress=lambda i, t, n: self.progress_sig.emit(f"{i}/{t} {n}"))), done,
            limit=240 + 150 * max(1, len((plan or {}).get("items") or (plan or {}).get("programs") or [])), what="機械にプログラムを送っている")

    def _prog_log(self, res):
        plan = self.prog_plan or {}
        try:
            from .settings import app_dir
            path = self.settings.get("prog_log_csv") or str(app_dir() / WP.LOG_NAME)
            WP.append_log(path, self._model(), self.unit or "", plan.get("choice", ""), res.get("items", []),
                          WP.fingerprints(plan["programs"]))
        except Exception:
            pass
        if plan.get("choice"):
            self.settings["wizard_prog_choice"] = plan["choice"]
            cb = self.env.get("save_settings")
            if cb:
                try:
                    cb()
                except Exception:
                    pass

    def _prog_is_all_in(self):
        rd = self.prog_rd
        return bool(self.prog_sent and not self._busy
                    and M.prog_all_in(self.prog_plan, rd["states"] if rd else {}, self.prog_results))

    def _prog_later(self):
        """CARTO のプログラムで枠が足りない: ここでは送らない。通しの窓が、消して後で戻す物を聞いてから送る（prog_slots）。"""
        rd = self.prog_rd or {}
        return bool((self.prog_plan or {}).get("carto") and rd.get("short") and not self.prog_sent
                    and all(r.startswith(focas_ops.FULL_TEXT) for r in rd["chk"]["reasons"]))        # ほかの理由（非常停止など）があれば、先にそれを出す

    def _page_prog(self):
        plan = self.prog_plan
        rd = self.prog_rd
        self._set_bands([])
        self.lbl_title.setText("測定プログラムを機械に送ります")
        self.art.set_svg(easy_art.auto(False, "プログラムを送ります"))
        self.b_main.setText("送る")
        self.b_main.setEnabled(False)
        self.extra.setSpacing(5)                     # この頁は1画面に収める
        again_row = False
        if rd is not None:
            rmsg = self._prog_range_message()
            if rmsg:
                self._lab(rmsg + "。このままでは送れません。前の画面で範囲を「範囲なしにする」にして書き直してください。", RED)
        nums = M.prog_numbers(plan)
        if plan["problems"]:
            self.lbl_text.setText("送るプログラムを作れません。")
            for t in plan["problems"]:
                self._lab(t, RED)
            if any("動かす軸が決まっていません" in t for t in plan["problems"]):     # パラメータを書かなかった: 測る軸を人が選ぶ（Z に落とさない）
                self._lab("パラメータを書かなかったので、動かす軸が分かりません。つないだテーブルの軸を選んでください（違う軸が回るとケガをします）。",
                          AMBER)
                row = QtWidgets.QHBoxLayout()
                for a in self._prog_axis_names():
                    b = QtWidgets.QPushButton(f"{a}軸")
                    b.setObjectName("back")
                    b.setMinimumSize(80, 40)
                    b.setStyleSheet("font-size:16px; font-weight:bold;")
                    b.clicked.connect(lambda _c=False, aa=a: self._prog_pick_axis(aa))
                    row.addWidget(b)
                row.addStretch(1)
                self.extra.addLayout(row)
            kinds, cur = self._prog_kinds()
            if kinds and not cur and self.env.get("set_kind"):          # 登録した種類が複数で、機械の読みでも決まらない: 選んでもらう
                self._lab("どの種類で作りますか？", GREY)
                for k in kinds:
                    self._btn(k["label"], lambda kk=k["kind"]: self._prog_pick_kind(kk), "back")
            if self._model() and (self.env.get("register_kind") or self.env.get("register_cond")):
                self._lab("この型式の測り方が登録されていないときは、ここで登録すると、そのまま先へ進めます。", GREY)
                if self.env.get("register_kind"):
                    self._btn("測り方を種類別に登録する…", lambda: self._prog_register("register_kind"), "back")
                if self.env.get("register_cond"):
                    self._btn("測り方を手で入れる（今までの登録画面）…", lambda: self._prog_register("register_cond"), "back")
            elif not self._model():                                      # 型式が本当に無いときだけ（型式があるのに出ていた）
                self._lab("型式が入っていないときは、通常の画面で型式を入れてから、もう一度この画面を開いてください。", GREY)
            self._btn("プログラムは機械で用意する（送らない）", self._prog_skip, "fallback")
            return
        self.lbl_text.setText("送るのは " + "・".join(f"O{n:04d}" for n in nums) + "（型式 " + (self._model() or "-") + "）。"
                              "書く前に、機械の今の中身は控えます。")
        if plan.get("carto") and not self.prog_sent:
            self._lab("前もって用意した CARTO の測定プログラムを送ります。", GREENB)
            self._btn("今までの測定プログラムを送る", self._sw_use_normal_prog, "back")
        for line in self._prog_custom_lines():
            self._lab(line, AMBER)
        if plan["ambiguous"] and self.two_axis() and self.measure_tilt is not None:   # 2軸: 製品の頁で選んだ（聞き直さない）
            self._lab("今回測るのは " + ("傾斜" if self.measure_tilt else "回転") + "（製品の画面で選んだもの）。違うときは、伝票番号の画面にもどって選び直します。",
                      "color:#17212B; font-size:15px; font-weight:bold;")
        elif plan["ambiguous"]:                                # 製品が無い・2軸: 回転か傾斜かを選ぶ
            # 大きい選びのボタン（小さい選び枠はつぶれて、押せるか分からなかった。2026-12-05 洗い出し）
            from .easy_mode import ChoiceButton
            self._lab("どちらのプログラムを作りますか", "color:#17212B; font-size:15px; font-weight:bold;")
            row = QtWidgets.QHBoxLayout()
            row.setSpacing(10)
            self.prog_kind_btns = {}
            for val, text in ((False, "回転として作る"), (True, "傾斜として作る")):
                b = ChoiceButton(text, easy_art.choice_tilt(val), compact=True)
                b.setChecked(bool(plan["tilt"]) == val)
                b.clicked.connect(lambda _c=False, v=val: self._prog_kind_changed(v))
                row.addWidget(b)
                self.prog_kind_btns[val] = b
            self.extra.addLayout(row)
            self._lab(plan["kind_note"], GREY)
        axis_text = ""
        if plan.get("axis"):
            picked = bool(getattr(self, "_prog_axis", "")) and not any(r.get("axis") for r in (self.rows or []))
            axis_text = f"動かす軸: {plan['axis']}軸" + ("（選んだ軸）" if picked else ("（機械に入っている軸と同じ）" if self.params_skipped else "（パラメータを書いた軸と同じ）"))
        self._prog_table(plan, rd, axis_text)                 # 送る物の表（番号｜中身）
        if plan.get("axis") and picked and not self.prog_sent:
            self._btn("動かす軸を選び直す", lambda: self._prog_pick_axis(""), "back")
        row_how = QtWidgets.QHBoxLayout()                     # まとめ方とカスタマイズは1行
        row_how.setSpacing(10)
        if len(plan["allowed"]) > 1:
            cc = QtWidgets.QComboBox()
            cc.setMinimumHeight(34)                            # 低い窓でもつぶれない高さ
            cc.setStyleSheet("font-size:14px;")
            for key, label in WP.CHOICES:
                if key in plan["allowed"]:
                    cc.addItem(label, key)
            cc.setCurrentIndex(max(0, cc.findData(plan["choice"])))
            cc.activated.connect(lambda _i, c=cc: self._prog_choice_changed(c.currentData()))
            how = QtWidgets.QLabel("まとめ方")
            how.setStyleSheet("font-size:15px; font-weight:700; color:#0f172a;")
            cc.setMinimumWidth(280)
            row_how.addWidget(how)
            row_how.addWidget(cc)
        if not self.prog_sent and not plan.get("carto"):     # 送る前に中身をその場で変える（2026-12-12 利用者）
            cz = QtWidgets.QPushButton("カスタマイズ…")
            cz.setObjectName("back")
            cz.setMinimumHeight(34)
            cz.setCursor(QtCore.Qt.PointingHandCursor)
            cz.setToolTip("範囲・刻み・振り・待ち時間・途中の一時停止 M00 を変える")
            cz.clicked.connect(lambda _c=False: self._prog_customize())
            hint = QtWidgets.QLabel("範囲・刻み・振り・待ち時間・M00")
            hint.setStyleSheet("font-size:13px; color:#475569;")
            row_how.addWidget(cz)
            row_how.addWidget(hint)
        row_how.addStretch(1)
        if row_how.count() > 1:
            self.extra.addLayout(row_how)
        else:
            row_how.deleteLater()
        if plan.get("div_source"):                       # どの登録で作ったか（設計 B5b: 黙って別の登録を使わない）
            self._lab("測り方: " + ("今回だけ手で入れた値（登録していません）" if self._cond_once() else str(plan["div_source"])), GREY)
        if not self.prog_sent and not plan.get("carto") and plan.get("clamp_cfg") is not None:
            from .clamp_ui import ClampBox            # 窓は出さず、頁の中で選ぶ。登録の条件にクランプがあれば初めから入っている
            self.box_clamp = ClampBox(plan["clamp_cfg"], compact=True)
            self.box_clamp.edited.connect(self._prog_clamp_edited)
            self.extra.addWidget(self.box_clamp)
        if self._prog_error:
            self._lab(self._prog_error, RED)
            self._btn("もう一度確かめる", self._prog_reread, "back")
        elif self._busy and not self.prog_sent:
            self._wait_box("機械の今の中身を控えています（読むだけです）")
        elif rd is None and not self._busy:
            self._prog_read()
            return
        elif rd is not None and not self.prog_sent:
            reasons = rd["chk"]["reasons"]
            if reasons and not self._prog_later():
                tail = "\nプログラムは、非常停止をもどしてから送ります。" if any("非常停止" in r for r in reasons) else ""
                self._lab("いまは送れません:\n・" + "\n・".join(reasons) + tail, RED)
                again_row = True
            elif self._prog_later():
                self._lab(f"機械にプログラムを入れる場所が、あと {rd['short']} 本分足りません。ここでは送らずに進みます。"
                          "測る時に CARTO の窓が、一度消して後で戻すプログラムを聞いてから、自分で送ります。", AMBER)
                self.b_main.setText("送らずに次へ ▶")
                self.b_main.setEnabled(not self._busy)
            else:
                self._lab("プログラムは、非常停止をもどした状態で送ります（機械の運転はしません）。", GREY)
                if any(str(a.get("code") or "").upper() == "DS0300" for a in ((rd.get("chk") or {}).get("alarms") or []) if isinstance(a, dict)):
                    self._lab("いま機械に DS0300（APC アラーム: 原点復帰が要る）が出ています。原点確立しない設定なので、プログラムは送れます。"
                              "このアラームが出たまま起動して動くかは、まだ確かめていません。", AMBER)
                self.b_main.setEnabled(not self._busy)
            left = [] if plan.get("carto") else M.prog_leftovers(self.prog_plan, rd)
            if left:                             # 機械に増えた古いもの（2026-12-05 利用者）
                self._btn(f"前にアプリが作った古いプログラムを片付ける（{len(left)}本）…",
                          lambda: self._prog_open_cleanup(left), "fallback")
        if self.prog_sent and not self._busy and not self._prog_error:
            if self._prog_is_all_in():
                self._lab("測定プログラムが機械に入りました。", GREENB)
                self.art.set_svg(easy_art.auto(True, "入りました"))
                self.b_main.setText("次へ ▶")
                self.b_main.setEnabled(True)
            elif self.prog_results:
                held = [it for it in self.prog_results.values() if str(it.get("skip_reason") or "").startswith("hold")]
                if held:
                    self._lab("機械に同じ番号で中身が違うものがあるので、送っていません（本体とサブは、セットで送ります）。"
                              "入れ替えるときは、［入れ替える］にチェックを入れて、もう一度確かめてから送ります。", RED)
                else:
                    self._lab("入っていない、または読み戻しが違うものがあります。", RED)
                self._btn("もう一度確かめる", self._prog_reread, "back")
            sel = self.prog_select
            if self.prog_results and sel:        # 送ったあと機械で選んだか（選べなかったことも黙らせない。2026-12-20）
                self._lab(("" if sel["ok"] else "※選んでいません: ") + sel["text"],
                          f"font-size:{self._fs(16)}px; font-weight:bold; color:" + ("#16864C;" if sel["ok"] else "#B02A20;"))
        last_row = [("もう一度確かめる", self._prog_reread, "back")] if again_row else []
        if not self._prog_is_all_in():
            last_row.append(("プログラムは機械で用意する（送らない）", self._prog_skip, "fallback"))
        if last_row:
            self._btn_row(last_row)
        if self.b_main.text() == "送る" and not self.b_main.isEnabled():
            self.b_main.setText("送れるようになるまで待ちます")

    def _prog_table(self, plan, rd, axis_text):
        box = QtWidgets.QFrame()
        box.setObjectName("progtbl")
        box.setStyleSheet("QFrame#progtbl{border:1px solid #9db0d6; border-radius:8px;} QLabel{background:transparent; border:0;}")
        v = QtWidgets.QVBoxLayout(box)
        v.setContentsMargins(1, 1, 1, 4)
        v.setSpacing(2)
        head = QtWidgets.QLabel("番号と中身" + (f"（{axis_text}）" if axis_text else ""))
        head.setWordWrap(True)
        head.setStyleSheet("background:#eef3fc; color:#475569; font-size:13px; font-weight:700; padding:3px 10px;")
        v.addWidget(head)
        inner = QtWidgets.QVBoxLayout()
        inner.setContentsMargins(10, 0, 10, 0)
        inner.setSpacing(3)
        v.addLayout(inner)
        self._prog_rows(plan, rd, inner)
        self.extra.addWidget(box)

    def _prog_rows(self, plan, rd, lay):
        """番号ごとに1行: 名前・いまの機械・結果。同じ番号で中身が違うものには［入れ替える］（選ばなければ書かない）。"""
        labels = M.prog_labels(plan)
        states = (rd or {}).get("states") or {}
        self._prog_checks = {}
        for n in M.prog_numbers(plan):
            lab = labels.get(n, "")
            name = lab if lab.startswith(f"O{n:04d}") else f"O{n:04d}　{lab}".strip()   # 名前が番号から始まるときは、番号を2度出さない
            it = self.prog_results.get(n)
            if it is not None:
                text, kind = WP.row_status(it)
                mark = {"ok": "✓", "bad": "✗", "skip": "－"}.get(kind, "")
                color = {"ok": "#16864C", "bad": "#B02A20", "skip": "#92400E"}.get(kind, "#5A6876")
                if it.get("skip_reason") == "same":
                    mark, color = "✓", "#16864C"
                self._lab(f"{mark} {name}　{text}", f"font-size:{self._fs(15)}px; font-weight:bold; color:{color};", lay)
                continue
            st = states.get(n)
            if rd is None or st is None:
                self._lab(f"・{name}", f"font-size:{self._fs(15)}px;", lay)
                continue
            self._lab(f"・{name}　{WP.state_text(st)}",
                      f"font-size:{self._fs(15)}px; color:" + ("#16864C" if st == "same" else "#92400E" if st != "new" else "#17212B") + ";", lay)
            if st in ("unknown", "app_old") and not self.prog_sent:
                ck = QtWidgets.QCheckBox(f"O{n:04d} を入れ替える（機械の O{n:04d} は消えます。消す前の中身は控えに入っています）")
                ck.setStyleSheet("font-size:13px;")
                ck.setChecked(st == "app_old")      # 前にアプリが作った古いものは初めから入れ替える（2026-12-05 利用者）
                lay.addWidget(ck)
                self._prog_checks[n] = ck


def focas_ops_allowed(settings, unit, alarm):
    """異常ではない（許したアラーム）か。SW0100 など。"""
    return str(alarm.get("code") or "").upper() in focas_ops.allowed_codes(settings, unit)


class ProgCustomizeDialog(QtWidgets.QDialog):
    """送る前に、作るプログラムの中身を変える窓（2026-12-12 利用者「プログラム送る時にカスタマイズできるボタン」）。
    測る中身（範囲・刻み）は主画面の値に入れて「今回だけ」で作る。振り・待ち時間・M00 はこの測定だけに効かせる。
    登録と違う所は、欄の横に「登録 ◯」と出す。「この条件で登録」を選べば、測る中身を型式の登録にする。"""

    COND_LABELS = (("wheel", "何度ごとに測るか（°）"), ("wstart", "どこから（°）"), ("wend", "どこまで（°）"),
                   ("worm", "細かく測る刻み（°）"), ("range", "細かく測る範囲（°）"), ("start", "細かく測り始める角度（°）"))

    def __init__(self, parent, tilt, cur, reg, prog, m00, can_register, count_fn=None):
        super().__init__(parent)
        self._count_fn = count_fn
        self.setWindowTitle("プログラムのカスタマイズ")
        self._reg = reg or {}
        self._regkey = dict(MachineInPanel.COND_KEYS)
        self._cond_sp, self._prog_sp, self._marks = {}, {}, {}
        lay = QtWidgets.QVBoxLayout(self)
        head = QtWidgets.QLabel("送る前に、作るプログラムの中身を変えます。変えた項目には「登録と違います」と出ます（この測定だけ。登録は変わりません）。")
        head.setWordWrap(True)
        lay.addWidget(head)
        g = QtWidgets.QGridLayout()
        r = 0
        g.addWidget(QtWidgets.QLabel("<b>測る中身</b>"), r, 0, 1, 3)
        r += 1
        for key, label in self.COND_LABELS:
            if key in ("wstart", "wend") and not tilt:
                continue
            if key not in cur:
                continue
            sp = QtWidgets.QDoubleSpinBox()
            sp.setDecimals(4)
            sp.setRange(-360.0, 360.0)
            sp.setValue(float(cur[key]))
            sp.valueChanged.connect(self._update_marks)
            mk = QtWidgets.QLabel("")
            g.addWidget(QtWidgets.QLabel(label), r, 0)
            g.addWidget(sp, r, 1)
            g.addWidget(mk, r, 2)
            self._cond_sp[key], self._marks[key] = sp, mk
            r += 1
        g.addWidget(QtWidgets.QLabel("<b>動かし方</b>"), r, 0, 1, 3)
        r += 1
        for key, label, _d in MachineInPanel.PROG_KEYS:
            sp = QtWidgets.QDoubleSpinBox()
            sp.setDecimals(2)
            sp.setRange(0.0, 360.0)
            sp.setValue(float(prog.get(key, _d)))
            g.addWidget(QtWidgets.QLabel(label), r, 0)
            g.addWidget(sp, r, 1)
            self._prog_sp[key] = sp
            r += 1
        self.lbl_count = QtWidgets.QLabel("")              # 全部で◯点（変えるとその場で変わる。写真の見直し E13）
        self.lbl_count.setObjectName("custom_count")
        g.addWidget(self.lbl_count, r, 0, 1, 3)
        r += 1
        self.c_m00 = QtWidgets.QCheckBox("初めにバックラッシを消して、一時停止（M00）で止める（カウンターを 0 にします）")
        self.c_m00.setChecked(bool(m00))
        g.addWidget(self.c_m00, r, 0, 1, 3)
        lay.addLayout(g)
        self.c_reg = QtWidgets.QCheckBox("この測る中身を、型式の登録にする（次から自動で入ります）")
        self.c_reg.setVisible(bool(can_register))
        lay.addWidget(self.c_reg)
        bb = QtWidgets.QDialogButtonBox()
        ok = bb.addButton("この中身で作る", QtWidgets.QDialogButtonBox.AcceptRole)
        ok.setObjectName("custom_ok")
        bb.addButton("やめる", QtWidgets.QDialogButtonBox.RejectRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._update_marks()

    def _reg_of(self, key):
        v = self._reg.get(self._regkey.get(key))
        return None if v is None else float(v)

    def _update_marks(self, *_a):
        if self._count_fn is not None and hasattr(self, "lbl_count"):
            n = self._count_fn({k: sp.value() for k, sp in self._cond_sp.items()})
            self.lbl_count.setText(f"<b>全部で {n} 点</b>" if n else "")
        for key, sp in self._cond_sp.items():
            rv = self._reg_of(key)
            if rv is None:
                self._marks[key].setText("（登録なし）")
                self._marks[key].setStyleSheet("color:#7A5200;")
            elif abs(sp.value() - rv) > 1e-9:
                self._marks[key].setText(f"登録 {rv:g} と違う")
                self._marks[key].setStyleSheet("color:#B02A20; font-weight:bold;")
            else:
                self._marks[key].setText("登録どおり")
                self._marks[key].setStyleSheet("color:#16864C;")

    def diff_names(self):
        names = dict(self.COND_LABELS)
        out = []
        for key, sp in self._cond_sp.items():
            rv = self._reg_of(key)
            if rv is not None and abs(sp.value() - rv) > 1e-9:
                out.append(f"{names[key]} {rv:g}→{sp.value():g}")
        return out

    def prog_names(self):
        return []

    def values(self):
        return ({k: sp.value() for k, sp in self._cond_sp.items()},
                {k: sp.value() for k, sp in self._prog_sp.items()},
                self.c_m00.isChecked(), self.c_reg.isChecked())
