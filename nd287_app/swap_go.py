# -*- coding: utf-8 -*-
"""効率モード: フルクロを保存したあと、そのままセミクロの値への入れ替えへ進む（2026-12-23。通常画面だけ）。

新しい書き方は作らない。かんたん作成で機械に入れた製品を覚えておき（memo）、同じ製品・号機・軸・モーターで
「セミクロにする」を選んだかんたん作成を、機械につなぐ段まで進めて開くだけ（prefill）。
書くのは今までどおり、一覧を見た人が「機械に書く」を押したときだけ。覚えた物と少しでも違えば進めず、理由を出す。
"""
from __future__ import annotations

import time

from PySide6 import QtCore

from . import nc_param, no_estop

KEY = "last_param_job"
WAIT_S = 300              # 同じ型式の実物を探すのを待つ上限（初回は共有で約220秒）


def _short(model):
    return str(model or "").split(",")[0].strip().upper()


def _fkey(f):
    return [str(f.get("kind") or ""), str(f.get("name") or ""), str(f.get("source") or "")]


def memo(wiz):
    """かんたん作成で機械に入れた（または同じ値と確かめた）物の控え。伝票番号から選んでいない等、もう一度同じに出せないときは None。"""
    w = wiz._writer
    sel = wiz._selected_files()
    i = wiz.cmb_ctrl.currentData()
    seiban = wiz.e_seiban.text().strip()
    if w is None or not sel or not seiban or i is None or not 0 <= i < len(wiz._cand):
        return None
    ctl, asg = wiz._cand[i]
    axes = {f["kind"]: nc_param.axis_name(nc_param_axis(a)) for f, a in zip(sel, asg)}
    if len(sel) == 1 and w._axis_by_motor:                    # 仮モーター: 機械の 2020 から決めた軸（実際に書いた軸）
        axes[sel[0]["kind"]] = nc_param.axis_name(int(w._axis_by_motor))
    temp = wiz._temp_kinds(sel)
    motor = wiz.cmb_motor.currentData() or ""
    return {"seiban": seiban, "model": next((str((f.get("meta") or {}).get("model") or "") for f in sel
                                             if (f.get("meta") or {}).get("model")), "") or wiz.e_model.text().strip(),
            "files": [_fkey(f) for f in sel], "unit": str(ctl.unit), "axes": axes,
            "motor": {f["kind"]: ("temp" if (f["kind"] in temp if temp is not None else motor == "temp") else "product")
                      for f in sel},
            "cnc_id": str((w._ident or {}).get("cnc_id") or ""), "basic": wiz.e_basic.text().strip(),
            "semi": bool(wiz._semi_choice()), "when": time.strftime("%Y-%m-%d %H:%M")}


def nc_param_axis(letter):
    from .gui import seiban_flow_axis
    return seiban_flow_axis(letter)


def find(settings, model, tilt):
    """今測った製品と同じ、フルクロで入れた控え。戻り値 (memo か None, 使えない理由)。"""
    m = (settings or {}).get(KEY)
    kind = "傾斜" if tilt else "回転"
    if not isinstance(m, dict) or not m.get("seiban"):
        return None, "このアプリで機械に入れた製品の記録がありません"
    if _short(m.get("model")) != _short(model):
        return None, f"最後に機械へ入れた製品は {m.get('model') or m['seiban']} で、今測った {model or '（型式なし）'} と違います"
    if kind not in (m.get("axes") or {}):
        return None, f"最後に機械へ入れた製品に、{kind}がありません"
    if m.get("semi"):
        return None, "最後に機械へ入れたのは、セミクロの値です"
    return m, ""


def offered(settings):
    return no_estop.enabled(settings)


def prefill(wiz, m, tilt, tell, semi=True, free=False):
    """覚えた製品で、かんたん作成を「セミクロにする」＋機械につなぐ段まで進める。
    進めないときは tell(理由) を出して、その段で止める（人が続きを選べる）。機械には何も書かない。
    free=True は「パラメータ＋プログラムだけ」のお気に入り: 号機・軸は覚えた物を使わず、つないだ機械（機械から読んだ号機）に合わせる。
    電圧・容量が合わない／号機が決まらない時は、理由を出してその段で止める。
    semi=False は効率モードの「過去の実績ですぐ送る」（quick_send）: セミクロにせず、前に入れた形（製品どおり）のまま、つなぐ段まで。"""
    kind = "傾斜" if tilt else "回転"
    wiz._probe_machine = bool(free)                 # 号機・軸は覚えた物を使う（開いた時の自動の決め直しで変えない）。free はつないだ機械に合わせる
    wiz._writer_auto = True                         # 段③では、つなぐ → 控え まで自動（読むだけ）
    wiz._mode, wiz._step = "simple", 1
    wiz.e_seiban.setText(m["seiban"])
    wiz.search()
    want = next((k for k in m["files"] if k[0] == kind), None)
    hits = [f for f in wiz._files if want and _fkey(f) == list(want)]
    if len(hits) != 1:
        return tell(f"伝票番号 {m['seiban']} の{kind}の製品データが、前と同じ形で見つかりません。製品を選び直してください")
    for f in wiz._files:
        f["chk"].setChecked(f is hits[0])
    motor = (m.get("motor") or {}).get(kind) or ""
    wiz.cmb_motor.setCurrentIndex(max(0, wiz.cmb_motor.findData(motor)))
    if wiz.cmb_motor.currentData() != motor:
        return tell("前に選んだモーターを選べません。モーターを選んでください")
    wiz.e_motor_id.setText("")                      # 軸は覚えた軸に決まっている（番号から決め直さない）
    wiz._update_candidates()
    if free:
        return _wait_connected(wiz, m, tilt, tell, semi)
    ctl = next((c for c in wiz._controllers if str(c.unit) == str(m["unit"])), None)
    axis = m["axes"][kind]
    if ctl is None or axis not in ctl.axes():
        return tell(f"{m['unit']}号機の {axis}軸が、制御装置の表にありません。制御装置を選んでください")
    wiz._cand = [(ctl, [axis])]
    wiz.cmb_ctrl.clear()
    wiz.cmb_ctrl.addItem(f"{ctl.label()}  →  {axis}軸（フルクロを入れた時と同じ）", 0)
    wiz.cmb_ctrl.setCurrentIndex(0)
    wiz._on_ctrl_changed()
    return _finish(wiz, m, tilt, tell, semi)


PROBE_WAIT_S = 60


def _wait_connected(wiz, m, tilt, tell, semi):
    """「パラメータ＋プログラムだけ」: つないだ機械を読み終えるのを待ち、その機械（号機）と軸に合わせる。"""
    end = time.monotonic() + PROBE_WAIT_S
    grace = [6]                                      # 読み終えた知らせが届くまでの猶予（0.2秒×6）
    m = dict(m, basic="", cnc_id="")                 # BASIC は号機から自動・CNC ID は覚えた機械に縛らない（合わせるのは、つないだ機械）
    tell("つないだ機械を読んでいます。読めたら、機械と軸に合わせて進みます")

    def poll():
        if wiz._probe_closed or wiz._step != 1:
            return
        pr = wiz._machine_probe
        job = getattr(wiz, "_probe_job", None)
        if pr is None:
            if time.monotonic() < end and (job is None or not job.isFinished() or grace[0] > 0):
                if job is not None and job.isFinished():
                    grace[0] -= 1
                return QtCore.QTimer.singleShot(200, poll)
            return tell("機械につながっていません（LANと電源を確かめて、もう一度押してください）。つながるまで先へは進みません")
        conn = wiz._connected_unit()
        units = wiz._connected_units()
        if not conn or len(units) != 1:
            return tell("つないだ機械の号機が1つに決まりません（"
                        + ("、".join(units) if units else "台帳にも容量の表にも無い機械") + "）。制御装置を選んでください")
        idx = [i for i, (c, _a) in enumerate(wiz._cand) if str(c.unit) == conn]
        if not idx:
            return tell(f"つないだ機械（{conn}号機）は、この製品の電圧・アンプ容量に合いません。止めました。号機を選び直してください")
        if len(idx) > 1:
            return tell(f"つないだ機械（{conn}号機）は、使える軸が2つ以上あります。軸を1つ選んでください")
        i = idx[0]
        k = wiz.cmb_ctrl.findData(i)
        wiz.cmb_ctrl.setCurrentIndex(k)
        wiz._on_ctrl_changed()
        q = getattr(wiz, "_quick", None)
        if q is not None:
            q["unit"] = conn                         # 書く前の「前に合格した時と同じか」は、この号機の実績と比べる
        _finish(wiz, m, tilt, tell, semi)
    poll()


def _finish(wiz, m, tilt, tell, semi):
    if m.get("basic"):
        wiz.e_basic.setText(m["basic"])
    if semi:
        res = (wiz._semi_info or {}).get("results") or []
        stop = next((r["stop"][0] for _f, r in res if r["stop"]), "" if res else "フルクロの製品ではありません")
        if stop:
            return tell("この製品はセミクロの値を作れません: " + stop)
        wiz.cmb_semi.setCurrentIndex(wiz.cmb_semi.findData("semi"))
        tell("同じ型式のセミクロの実物を探しています。終わったら、そのまま機械につなぎます")
    else:
        wiz.cmb_semi.setCurrentIndex(0)
    wiz._apply_mode()
    end = time.monotonic() + WAIT_S

    def go():
        if wiz._probe_closed or wiz._step != 1 or (semi and not wiz._semi_choice()):
            return                                  # 閉じた・人が触った: 勝手に進めない
        if semi and wiz._semi_pending:
            if time.monotonic() > end:
                return tell("同じ型式の実物を探すのが終わりません。下の「次へ」で、ご自分で進めてください")
            QtCore.QTimer.singleShot(200, go)
            return
        wiz._expect_cnc = str(m.get("cnc_id") or "")
        wiz._step = 2
        wiz._on_next()
        if wiz._step != 3:
            wiz._apply_mode()
            return tell("機械につなぐ所へ進めませんでした。画面の赤い字を見て、足りない所を入れてください")
        tell("")
    QtCore.QTimer.singleShot(0, go)
