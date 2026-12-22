# -*- coding: utf-8 -*-
"""保存するCSVに残す「作業の記録」（2026-12-15 ゆうさん。Qt なし）。

ゆうさん「元アプリで保存できなかったデータ（受注伝票番号・モーター・駆動装置・コメントなど）を、ありとあらゆる全部、
今のアプリの保存に残して」。測るまでにアプリが知っていたことを、保存のたびに CSV の**いちばん後ろ**へ足す。

形（既存の読み方を壊さない）:
  今までの CSV:  ND287…／保存日時／メタ（型式・機番…）／空行／生データ／空行／項目,値／結果の行…
  足す所:        いちばん後ろに  空行／「作業の記録」／区分,項目,値／行…
  export.load_measurement は最初の「系列」「ブロック」「項目」の行までしかメタを読まず、生データも「項目」で止めるので、
  後ろの足しは古いアプリ・今のアプリのどちらにも見えない（壊れない）。読むときは read_section()。

集め方（2か所）:
  ① 出来事で貯める（WorkRecord）: 機械に入れる画面・はじめてモード・バックラッシ補正の書込が、終わったときに put/merge する。
     型式が変わったら捨てる（前の製品の記録を次に持ち越さない）。
  ② 保存のとき、画面と主画面のいまの値を読む（collect）。コメントなど画面にあるものはここで読む。
読めないものは行を作らない（空の行を並べない）。確かめていないことを事実のように書かない（「未確認」「読めず」と書く）。
"""
import os
import socket
from datetime import datetime

SECTION = "作業の記録"
HEAD = ("区分", "項目", "値")

# 区分の並び（CSV の中の順番）
S_ORDER = "受注・製品"
S_HOW = "何で回したか"
S_MACHINE = "機械から読んだ値"
S_WRITE = "機械に書いたパラメータ"
S_PROG = "測定プログラム"
S_COND = "測定条件"
S_FIX = "補正"
S_SAVE = "保存"
S_ENV = "アプリ・PC"
SECTIONS = (S_ORDER, S_HOW, S_MACHINE, S_WRITE, S_PROG, S_COND, S_FIX, S_SAVE, S_ENV)


def text(v):
    """CSV に入れる文字にする。None・空は ''。真偽は 有り/無し でなく はい/いいえ。"""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "はい" if v else "いいえ"
    if isinstance(v, (list, tuple, set)):
        return "／".join(text(x) for x in v if text(x) != "")
    if isinstance(v, dict):
        return "／".join(f"{k}={text(x)}" for k, x in v.items() if text(x) != "")
    s = str(v).replace("\r\n", "\n").strip()
    return s


class WorkRecord:
    """出来事で貯める入れ物。主画面が1つ持つ（host.work_rec）。"""

    def __init__(self):
        self._d = {}                                   # (区分, 項目) → 値（入れた順）

    def clear(self):
        self._d.clear()

    def put(self, section, item, value):
        v = text(value)
        if v == "":
            return
        self._d[(section, str(item))] = v

    def put_all(self, section, pairs):
        for k, v in pairs:
            self.put(section, k, v)

    def merge_rows(self, rows):
        """[(区分, 項目, 値)] を入れる（同じ区分・項目は新しい値で置き換える）。"""
        for sec, item, v in rows or ():
            self.put(sec, item, v)

    def drop_section(self, section):
        for k in [k for k in self._d if k[0] == section]:
            del self._d[k]

    def rows(self):
        return [(s, i, v) for (s, i), v in self._d.items()]

    def __len__(self):
        return len(self._d)


def sort_rows(rows):
    """区分の決まった順に並べる（同じ区分の中は、入れた順）。知らない区分は最後。"""
    order = {s: n for n, s in enumerate(SECTIONS)}
    idx = {r: n for n, r in enumerate(rows)}
    return sorted(rows, key=lambda r: (order.get(r[0], len(order)), idx[r]))


# ------------------------------------------------------------------ 製品・機械に入れる画面の記録
def product_pairs(p, n=None):
    """製品データ1件（easy_machine_in_ui の products の1つ、または かんたん作成の _files の1つ）→ [(項目, 値)]。
    製品データのファイルの先頭の「キー=値」も、読めれば全部入れる（Model・Motor Model・Gear Rate…）。"""
    pre = f"製品{n}: " if n else "製品: "
    m = dict(p.get("meta") or {})
    pairs = [
        (pre + "種別", p.get("kind")),
        (pre + "型式", p.get("model") or m.get("model")),
        (pre + "モーター", p.get("motor") or m.get("motor")),
        (pre + "モーター番号(Motor Number)", m.get("motor_no")),
        (pre + "モーター型式ID(2020)", p.get("motor_id") or m.get("motor_id")),
        (pre + "アンプ型式", m.get("amp_model")),
        (pre + "アンプ容量", p.get("cap") or m.get("capacity")),
        (pre + "容量の出どころ", m.get("capacity_src")),
        (pre + "電圧", p.get("voltage") or m.get("voltage")),
        (pre + "ギヤ比", p.get("gear") or m.get("gear")),
        (pre + "方向", m.get("direction")),
        (pre + "別置検出器", m.get("sep_detector")),
        (pre + "フル/セミの見当", m.get("mode_hint")),
        (pre + "製品データのファイル", p.get("name")),
        (pre + "製品データの場所", p.get("path")),
    ]
    path = p.get("path") or ""
    if path:
        try:
            from pathlib import Path as _P
            from . import prm_format
            doc = prm_format.parse_prm(_P(path).read_text(encoding="cp932", errors="replace"))
            for e in doc.get("header", []):
                k = str(e.get("key") or "").strip()
                v = str(e.get("value") or "").strip()
                if k and v:
                    pairs.append((pre + "ヘッダ " + k, v))
        except Exception:
            pass
    return pairs


def machine_in_rows(panel):
    """はじめてモードの「機械に入れる」画面（MachineInPanel）→ 行。panel は属性が無くても落ちない読み方をする。"""
    g = lambda name, default=None: getattr(panel, name, default)
    out = []

    def add(sec, item, value):
        v = text(value)
        if v != "":
            out.append((sec, item, v))

    prods = list(g("products_all") or g("products") or [])
    add(S_ORDER, "受注伝票番号", g("seiban") or _call(lambda: panel.e_seiban.text().strip()))
    for n, p in enumerate(prods, 1):
        for k, v in product_pairs(p, n if len(prods) > 1 else None):
            add(S_ORDER, k, v)
    how = g("_how_pre")
    add(S_HOW, "回し方", {"unit": "社内の号機＋製品のモーター", "temp": "社内の号機＋社内の仮モーター",
                          "drive": "駆動装置（モーターと制御装置のセット）", "other": "そのほか（機械にもう入っている・客先・FANUC以外）"}.get(how, how))
    add(S_HOW, "社内の仮モーター", _call(lambda: panel.temp_line()))
    add(S_HOW, "社内の号機", g("unit"))
    semi = _call(lambda: [bool(panel.semi_on(i)) for i in range(len(prods))]) or []
    add(S_HOW, "セミクロにして書いた", any(semi) if prods else None)
    for e in list(g("semi_report") or []):
        add(S_HOW, f"セミクロ変換: {e.get('kind')}", ("変換して書いた（根拠: %s）" % e.get("basis")) if e.get("applied")
            else ("変換できず（%s）" % e.get("stop")))
    if g("two_axis") is not None and _call(lambda: panel.two_axis()):
        mt = g("measure_tilt")
        add(S_HOW, "2軸のうち今回測る方", "傾斜" if mt else ("回転" if mt is not None else ""))
        add(S_HOW, "傾斜と回転の両方をつないだ", g("connect_both"))

    rd = g("rd") or {}
    probe = rd.get("probe") if isinstance(rd, dict) else None
    if probe:
        add(S_MACHINE, "制御装置の種類(CNC)", probe.get("cnc_type"))
        add(S_MACHINE, "機種(MT)", probe.get("mt_type"))
        add(S_MACHINE, "CNC ID", probe.get("cnc_id"))
        add(S_MACHINE, "つないだIPアドレス", probe.get("host"))
        add(S_MACHINE, "ポート", probe.get("port"))
        add(S_MACHINE, "号機（台帳で当たったもの）", probe.get("unit"))
        add(S_MACHINE, "軸の名前", probe.get("axis_names"))
        names = list(probe.get("axis_names") or [])
        for k, a in sorted((probe.get("axes") or {}).items()):
            nm = str(names[k - 1]) if 0 < k <= len(names) else f"A{k}"
            add(S_MACHINE, f"軸{nm}: モーター番号(2020)/アンプ最大電流(2165)/ギヤ比(2084・2085)",
                f"{a.get('motor_id', '')}／{a.get('amr', '')}／{a.get('g2084', '')}・{a.get('g2085', '')}")
    if isinstance(rd, dict):
        st = rd.get("status") or {}
        if st:
            add(S_MACHINE, "読んだときの機械の状態", st)
        al = rd.get("alarms")
        if al is not None:
            add(S_MACHINE, "読んだときのアラーム", [a.get("code") for a in al] or "なし")
    idn = g("idn") or {}
    add(S_MACHINE, "号機の確かめ方", idn.get("how") if isinstance(idn, dict) else "")
    for r in list(g("rows") or []):
        add(S_MACHINE, f"割り当てた軸: {r.get('kind')}",
            f"軸 {r.get('axis')}／モーター {r.get('motor')}／理由 {r.get('why')}")

    job = g("job_full") or g("job")
    ex = g("excluded") or set()
    if job:
        add(S_WRITE, "書いた号機", job.get("unit"))
        add(S_WRITE, "控えを取った場所", job.get("backup_folder"))
        add(S_WRITE, "書く一覧を作った時刻", job.get("made_at"))
        add(S_WRITE, "書く予定の件数", len([it for it in job.get("items") or [] if _item_key(it) not in set(ex)]))
        add(S_WRITE, "書かなかった(外した)項目", [f"N{k[0]:05d}" if isinstance(k, tuple) and isinstance(k[0], int) else k for k in ex])
        add(S_WRITE, "範囲(1320/1321)の選び", g("soft"))
        add(S_WRITE, "書く予定のセミクロ計画ファイル", job.get("plan_file"))
    out_ = g("_outcome") or {}
    res = out_.get("res") if isinstance(out_, dict) else None
    if res is not None:
        add(S_WRITE, "書いた結果", f"{out_.get('state')} {out_.get('text') or ''}".strip())
        add(S_WRITE, "電源の入れ直しが要った", getattr(res, "power_cycle", None))
        add(S_WRITE, "原点復帰が要った", getattr(res, "ref_return", None))
        for it in list(getattr(res, "items", None) or []):
            _write_item(out, it)
    elif job:
        ex_keys = set(ex)
        for it in job.get("items") or []:
            if _item_key(it) in ex_keys:
                continue
            add(S_WRITE, f"N{it.get('no', 0):05d} {it.get('label', '')}",
                f"元 {it.get('old')} → 予定 {it.get('new')}（まだ書いていない）")
    add(S_WRITE, "パラメータは書かなかった(プログラムだけ)", g("params_skipped"))
    add(S_WRITE, "書いたあと電源を入れ直した", g("cycled"))
    add(S_WRITE, "原点を決め直す軸", g("ref_axes"))

    plan = g("prog_plan") or {}
    if plan:
        add(S_PROG, "選んだプログラムの組", plan.get("choice"))
        add(S_PROG, "プログラム番号", _call(lambda: [f"O{n}" for x in plan.get("programs") or [] for n in x.get("numbers") or []]))
    pr = g("prog_results") or {}
    for no, it in pr.items():
        add(S_PROG, f"O{no} 送った結果",
            ("書いた" if it.get("written") else "書かなかった（機械に同じ中身が入っていた等）")
            + ("・読み戻し一致" if it.get("match") else ("・読み戻しが違う" if it.get("match") is False else "")))
    add(S_PROG, "測定プログラムを機械に送った", g("prog_sent"))
    area = g("_dp_area")
    if area:                                    # 駆動装置: 制御装置に初めから入っている測定プログラムを、エリア→番号で選んだ
        no = int(g("_dp_program") or 0)
        add(S_PROG, "駆動装置のエリア", area)
        add(S_PROG, "駆動装置のプログラム番号", f"O{no}" if no else "")
        cond = ""
        try:
            from . import drive_programs as DP
            cond = next((r["cond"] for r in DP.load(DP.path(g("settings") or {}), builtin=True) if r["area"] == area and r["number"] == no), "")
        except Exception:
            pass
        add(S_PROG, "駆動装置のプログラムの測定条件(登録の中身)", cond)
    orig = g("_mp_orig") or {}
    for k, v in sorted((int(k), v) for k, v in orig.items() if v):
        add(S_FIX, f"手で0にする前に書き写したバックラッシ補正 N{k:05d}", v)
    return out


def _item_key(it):
    return (it.get("no"), it.get("label") or "")


def _write_item(out, it):
    st = it.get("status")
    label = {"ok": "書いて読み戻しも一致", "pending": "まだ書いていない", "stale": "機械の値が土台と違い書かずに止めた",
             "failed": "機械が断った", "mismatch": "読み戻しが違った", "unknown": "書けたか不明",
             "refused": "書ける状態でなかった"}.get(st, st)
    out.append((S_WRITE, f"N{int(it.get('no', 0)):05d} {it.get('label', '')}",
                f"元 {it.get('before') if it.get('before') is not None else it.get('old')} → "
                f"新 {it.get('new')}（{label}）" + (f" 読み戻し {it.get('after')}" if it.get("after") is not None else "")))


def _call(fn):
    try:
        return fn()
    except Exception:
        return None


def wizard_rows(dlg):
    """通常画面のかんたん作成（ParamWizardDialog）→ 行。読めるものだけ。"""
    out = []

    def add(sec, item, value):
        v = text(value)
        if v != "":
            out.append((sec, item, v))
    add(S_ORDER, "受注伝票番号", _call(lambda: dlg.e_seiban.text().strip()))
    files = [f for f in (getattr(dlg, "_files", None) or []) if f.get("chk") is None or _call(f["chk"].isChecked)]
    for n, f in enumerate(files, 1):
        for k, v in product_pairs(f, n if len(files) > 1 else None):
            add(S_ORDER, k, v)
    add(S_HOW, "社内の号機", _call(lambda: dlg.cmb_unit.currentData()))
    add(S_HOW, "モーター", _call(lambda: dlg.cmb_motor.currentText()))
    add(S_HOW, "セミクロ", _call(lambda: dlg.cmb_semi.currentText()))
    for kind, letter in list(_call(lambda: dlg._p_axes()) or []):          # アプリが決めた製品の軸（パラメータ履歴が軸ごとに引くため）
        add(S_MACHINE, f"割り当てた軸: {kind or '製品'}", f"軸 {letter}")
    add(S_WRITE, "書いたあと電源を入れ直した", getattr(dlg, "power_cycled", None))
    w = getattr(dlg, "_writer", None)
    if w is not None:
        add(S_WRITE, "控えを取った場所", _call(lambda: str(w.backup_folder)) or _call(lambda: str(w.job["backup_folder"])))
    return out


# ------------------------------------------------------------------ 保存のとき、いまの画面から読む
def collect(host, extra=()):
    """主画面（MainWindow）のいまの値＋貯めた記録＋extra → [(区分, 項目, 値)]。読めなかったものは入れない。"""
    out = []

    def add(sec, item, value):
        v = text(value)
        if v != "":
            out.append((sec, item, v))

    rec = getattr(host, "work_rec", None)
    if rec is not None:
        out.extend(rec.rows())
    out.extend(extra or ())

    now = getattr(host, "now", None)
    have = {(s, i) for s, i, _ in out}

    def add_new(sec, item, value):
        if (sec, item) not in have:
            add(sec, item, value)
            have.add((sec, item))

    add_new(S_ORDER, "受注伝票番号", getattr(now, "seiban", ""))
    model = _call(lambda: host.e_model.text().strip())
    add_new(S_ORDER, "型式", model)
    add_new(S_ORDER, "機番", _call(lambda: host.e_machine.text().strip()))
    # コメント・作業者・日付・温度は主画面の欄（メタにも入るが、作業の記録にも1か所にまとめる）
    add_new(S_ORDER, "コメント", _call(lambda: host.e_comment.text().strip()))
    add_new(S_ORDER, "作業者", _call(lambda: host.e_operator.text().strip()))
    add_new(S_ORDER, "測定温度[°C]", _call(lambda: host.e_temp.text().strip()))
    add_new(S_ORDER, "測定日", _call(lambda: host.e_date.date().toString("yyyy-MM-dd")))
    tilt = _call(lambda: host.is_tilt())
    add(S_COND, "測る軸", "傾斜" if tilt else ("回転" if tilt is not None else ""))
    add(S_COND, "測定モード", _call(lambda: host.current_mode()))
    add(S_COND, "測定の種類(選んだもの)", _call(lambda: host.chosen_kind()))
    add(S_COND, "測定条件の名前", getattr(host, "measure_scale", ""))
    if now is not None:
        add(S_COND, "測定条件の出どころ", _call(lambda: now.cond_source.get(bool(tilt))))
        add(S_HOW, "選んだ号機(今回の作業)", getattr(now, "unit", ""))
    sel = getattr(host, "suffix_sel", None)
    if sel is not None:
        add(S_SAVE, "機番の末尾の選び", f"モーター={sel.motor}／クランプ={sel.clamp}／種類={list(sel.kinds)}／軸数={sel.multi_axis}／NG回数={sel.ng}")
        add(S_SAVE, "機番の末尾", _call(lambda: sel.suffix()))
    add(S_SAVE, "保存名(機番＋末尾)", _call(lambda: host.save_file_no()))
    add(S_SAVE, "保存先", _call(lambda: str(host.settings.get("save_dir") or "")))
    add(S_SAVE, "検査表の保存先", _call(lambda: str(host.settings.get("bs_save_root") or "")))
    # 補正
    add(S_FIX, "バックラッシ補正 入力欄[秒]", _call(lambda: host.e_blcorr.value()))
    add(S_FIX, "バックラッシ補正 適用したシフト量[秒]", getattr(host, "applied_blcorr", None))
    sc = getattr(host, "show_corrected", None)
    add(S_FIX, "保存したときの表示", None if sc is None else ("P補正後（ピッチエラー補正の見込み）" if getattr(host, "show_pitch", False) is True
                                              else "補正後（傾きを直す＋0°合わせ）" if sc else "補正前（生の値）"))
    # アプリ・PC
    out.extend(env_rows())
    return sort_rows(_dedup(out))


def _dedup(rows):
    seen, out = {}, []
    for r in rows:
        k = (r[0], r[1])
        if k in seen:
            out[seen[k]] = r                           # 後から来た値（画面のいま）を採る
            continue
        seen[k] = len(out)
        out.append(r)
    return out


def env_rows():
    out = []
    try:
        from . import __version__
        out.append((S_ENV, "アプリの版", __version__))
    except Exception:
        pass
    try:
        from .shared_sync import own_build
        b = own_build()
        out.append((S_ENV, "アプリを作った日時(ビルド)", b or "ソースから実行"))
    except Exception:
        pass
    out.append((S_ENV, "PC名", os.environ.get("COMPUTERNAME") or _call(socket.gethostname) or ""))
    out.append((S_ENV, "Windowsのユーザー", os.environ.get("USERNAME") or os.environ.get("USER") or ""))
    out.append((S_ENV, "記録を作った日時", datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    return [r for r in out if text(r[2]) != ""]


# ------------------------------------------------------------------ CSV の後ろの区画
def write_section(writer, rows):
    """csv.writer に、空行＋「作業の記録」＋見出し＋行 を書く。rows が空なら何も書かない。"""
    rows = [(s, i, text(v)) for s, i, v in (rows or ()) if text(v) != ""]
    if not rows:
        return
    writer.writerow([])
    writer.writerow([SECTION])
    writer.writerow(list(HEAD))
    for s, i, v in rows:
        writer.writerow([s, i, v])


def read_section(csv_rows):
    """csv.reader の行リスト → [(区分, 項目, 値)]。区画が無い古い CSV は []。"""
    out, on = [], False
    for row in csv_rows:
        if not row:
            continue
        if not on:
            if row[0] == SECTION:
                on = True
            continue
        if tuple(row[:3]) == HEAD:
            continue
        if len(row) >= 3:
            out.append((row[0], row[1], row[2]))
    return out
