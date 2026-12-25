# -*- coding: utf-8 -*-
"""はじめてモード（つなぐ道）: 測り終えた分割の結果から、ピッチエラー補正を機械へ入れて、測り直して、前と後を並べる。2026-12-25 ゆうさん

窓は2つ（どちらも、結果の頁のボタンからだけ開く。流れに頁は足さない）:
  PitchDialog   機械を読んで補正を計算（読むだけ）→［補正を機械に入れる］（人が押す1回。控え→書く→読み戻し）→ 電源の入れ直し・原点復帰（人）
                → 機械を読んで自動で「入った」を確かめる → ［同じ条件で測り直す］。［元に戻す］も付ける。
  CompareDialog 測り直したあと、補正の前と後を CW・CCW それぞれ並べる（グラフ＋表。合否は CW・CCW それぞれ）。
計算・書込は pitch_apply（Qt なし）。この窓は呼んで見せるだけ。実機は未確認（偽の機械で通した）。
"""
import copy
import time

from PySide6 import QtCore, QtWidgets

from . import easy_machine_in as M, focas_client, pcorr, pitch_apply as PA
from .easy_backlash_ui import _Worker


class _Base(QtWidgets.QDialog):
    def __init__(self, parent, env):
        super().__init__(parent)
        self.env = env
        self.settings = env["settings"]
        self._busy, self._workers, self._clients, self._alive = False, [], [], True

    def _lab(self, lay, text, css="font-size:13px;"):
        lb = QtWidgets.QLabel(text)
        lb.setWordWrap(True)
        lb.setStyleSheet(css)
        lay.addWidget(lb)
        return lb

    def _spawn(self, fn, done):
        w = _Worker(fn)
        self._workers.append(w)

        def fin(res, ww=w):
            if ww in self._workers:
                self._workers.remove(ww)
            if self._alive:                                  # 窓を閉じたあとに返事が来ても、消えた部品は触らない
                done(res)
        w.done.connect(fin)
        w.start()

    def closeEvent(self, e):
        self._alive = False
        super().closeEvent(e)

    def done(self, r):
        self._alive = False
        for w in list(self._workers):
            w.wait(2000)
        for c in self._clients:
            try:
                c.close()
            except Exception:
                pass
        super().done(r)


def _err(res):
    return isinstance(res, dict) and "__error__" in res


class PitchDialog(_Base):
    """env: settings / factory(settings)->client / host / port / unit / axis(1 始まりの軸番号) / rotary / data（測った結果 dict）/
    interval / unit_deg（補正間隔・単位）/ remeasure(callback(before_data)) / on_written(plan, out)"""

    POLL_MS = 5000

    def __init__(self, parent, env):
        super().__init__(parent, env)
        self.plan = self.state = self.bk = None
        self.written = False
        self.setWindowTitle("ピッチエラー補正を機械に入れて、測り直す")
        self.setMinimumWidth(620)
        self.lay = QtWidgets.QVBoxLayout(self)
        self.lay.setSpacing(6)
        kind = "回転" if env["rotary"] else "傾斜"
        self._lab(self.lay, f"測り終わった{kind}の分割から、ピッチエラー補正を作ります", "font-size:15px; font-weight:bold;")
        self._lab(self.lay, "なぜ: 歯車の誤差（ピッチ誤差）を、機械が角度ごとに打ち消すようにするためです。入れたあと、同じ条件で測り直して効いたか確かめます。"
                  "0°を0に合わせて、CW の値から作ります。回転は1周で閉じる形、傾斜は端のある形です。", "font-size:12px; color:#5A6876;")
        self.lb_rec = self._lab(self.lay, PA.record_text(env.get("record")), "font-size:12px; color:#5A6876;")      # 測る前に読んだ記録
        self.lb_plan = self._lab(self.lay, "機械の今の補正を読んでいます…（読むだけです）")
        self.lb_why = self._lab(self.lay, "", "font-size:13px; color:#B02A20;")
        self.lb_msg = self._lab(self.lay, "", "font-size:13px; color:#8A5A00;")
        row = QtWidgets.QHBoxLayout()
        self.b_write = QtWidgets.QPushButton("補正を機械に入れる")
        self.b_again = QtWidgets.QPushButton("同じ条件で測り直す")
        self.b_undo = QtWidgets.QPushButton("元に戻す")
        self.b_close = QtWidgets.QPushButton("結果の頁にもどる")
        for b in (self.b_write, self.b_again, self.b_undo, self.b_close):
            b.setCursor(QtCore.Qt.PointingHandCursor)
            row.addWidget(b)
        for b in (self.b_write, self.b_again, self.b_undo):
            b.setEnabled(False)
        self.lay.addLayout(row)
        self.b_write.clicked.connect(self._do_write)
        self.b_again.clicked.connect(self._do_again)
        self.b_undo.clicked.connect(self._do_undo)
        self.b_close.clicked.connect(self.accept)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._poll)
        self._spawn(self._work_plan, self._plan_done)

    # ------------------------------------------------------------ 計画（読むだけ）
    def _client(self):
        c = self.env["factory"](self.settings)
        self._clients.append(c)
        c.call("connect", {"host": self.env["host"], "port": self.env["port"], "timeout": focas_client.connect_timeout(self.settings),
                           "families": dict(self.settings.get("focas_families") or {})})
        return c

    def _work_plan(self):
        rows = pcorr.compensation_table(self.env["data"], self.env["interval"], self.env["unit_deg"])
        if not rows:
            return {"rows": [], "why": [pcorr.no_table_reason(self.env["data"])]}
        c = self._client()
        try:
            axis, rotary = self.env["axis"], self.env["rotary"]
            now = PA.read_state(c, axis, rotary=rotary)
            others = PA.used_ranges(c, axis)
        except PA.PitchRefused as e:
            return {"rows": rows, "why": e.reasons}
        finally:
            try:
                c.close()
            except Exception:
                pass
        plan = PA.make_plan(rows, now, self.env.get("state_then"), axis=axis, rotary=rotary, interval_deg=self.env["interval"],
                            unit_deg=self.env["unit_deg"], other_ranges=others)
        return {"rows": rows, "state": now, "plan": plan}

    def _plan_done(self, res):
        if _err(res):
            self.lb_plan.setText("機械を読めませんでした: " + str(res["__error__"]))
            return
        if res.get("why"):
            self.lb_plan.setText("補正を作れません。")
            self.lb_why.setText("理由: " + "／".join(res["why"]) + "\n何も書きません。")
            return
        self.state, self.plan = res["state"], res["plan"]
        self.lb_rec.setText(PA.record_text(self.env.get("record"), self.state))
        p = self.plan
        old = "入っていません" if not PA.configured(self.state) else f"入っています（補正点 {self.state['cfg'].get(3621)}〜{self.state['cfg'].get(3622)} 番）"
        lines = [f"いま機械の補正: {old}", f"計算の土台: {p['basis']}"]
        if p["ok"]:
            big = max(abs(v) for v in p["new_abs"]) if p["new_abs"] else 0
            lines += [f"書く補正: 補正点 {len(p['data'])} 点（番号 {min(n for n, _ in p['data'])}〜{max(n for n, _ in p['data'])}）と、設定 No.3620〜"
                      f"{max(n for n, _ in p['config'])} の {len(p['config'])} 件",
                      f"補正の大きさ: 最大 ±{big * PA.DETECT_UNIT_DEG * 3600:.1f}″（今の補正に、測った分を足した値）"]
            if self.state and PA.configured(self.state):
                lines.append("今の補正は、測った分を足して作り直します（置き換えではありません）")
            lines += [f"注意: {n}" for n in p["notes"]]
            self.lb_plan.setText("\n".join(lines))
            self.lb_msg.setText("まだ書いていません。［補正を機械に入れる］を押すと、控えを取ってから書いて、読み戻します（非常停止を押した状態で）。")
            self.b_write.setEnabled(True)
        else:
            self.lb_plan.setText("\n".join(lines))
            self.lb_why.setText("書けない理由: " + "／".join(p["reasons"]) + "\n何も書きません。")

    # ------------------------------------------------------------ 書く（人が押した時だけ）
    def _do_write(self):
        if self._busy or not (self.plan and self.plan["ok"]):
            return
        self._busy = True
        self.b_write.setEnabled(False)
        self.lb_msg.setText("控えを取って、書いています…（終わるまで機械にさわらないでください）")
        plan, now = self.plan, self.state

        def work():
            c = self._client()
            try:
                bk = M.backup_step(c, self.settings, unit=self.env.get("unit") or "", host=self.env["host"], port=self.env["port"],
                                   extra_dumps=("pitch",))
                state_at_backup = PA.read_state(c, plan["axis"], rotary=plan["rotary"])
                if not PA.same_state(state_at_backup, now):
                    return {"stopped": "控えを取る間に、機械の補正が変わりました。何も書いていません（開き直してください）"}
                out = PA.apply_plan(c, plan, state_at_backup, cnc_id=bk["ident"]["cnc_id"], backup_info=bk["res"].info,
                                    backup_folder=str(bk["folder"]), settings=self.settings, family=bk["ident"].get("family") or "")
                return {"out": out, "folder": str(bk["folder"]), "info": bk["res"].info, "cnc_id": bk["ident"]["cnc_id"],
                        "family": bk["ident"].get("family") or ""}
            except (PA.PitchRefused, M.EasyError) as e:
                return {"stopped": "／".join(getattr(e, "reasons", None) or [str(e)])}
            finally:
                try:
                    c.close()
                except Exception:
                    pass

        def done(res):
            self._busy = False
            if _err(res):
                self.lb_msg.setText("止まりました: " + str(res["__error__"]))
                self.b_write.setEnabled(True)
                return
            if res.get("stopped"):
                self.lb_msg.setText("書きませんでした: " + res["stopped"])
                self.b_write.setEnabled(True)
                return
            self.bk = {k: res[k] for k in ("folder", "info", "cnc_id", "family")}
            out = res["out"]
            self.b_undo.setEnabled(True)
            if out["state"] != "done":
                self.lb_msg.setText(out["text"] + "（［元に戻す］で、書く前に戻せます）")
                return
            self.written = True
            if self.env.get("on_written"):
                try:
                    self.env["on_written"](self.plan, out)
                except Exception:
                    pass
            self.lb_msg.setText(out["text"] + "\n\nなぜ入れ直すか: ピッチ誤差補正は、電源を入れ直して原点復帰をしたあとから効きます。"
                                "電源を入れ直し、原点復帰をしてください。機械が読めるようになったら、アプリが自動で確かめます。")
            self.timer.start(self.POLL_MS)
        self._spawn(work, done)

    # ------------------------------------------------------------ 電源の入れ直しのあと（自動で確かめる）
    def _poll(self):
        if self._busy or not self.written:
            return
        self._busy = True

        def work():
            c = self._client()
            try:
                chk = PA.check_after_power(c, self.plan)
                al = list(c.call("alarms").get("alarms") or [])
                return {"chk": chk, "alarms": al}
            finally:
                try:
                    c.close()
                except Exception:
                    pass

        def done(res):
            self._busy = False
            if _err(res):
                return                                      # まだ電源が入っていない・つながらない: 黙って待つ
            ref = [a for a in res["alarms"] if a.get("code") == "DS0300"]
            chk = res["chk"]
            if not chk["ok"]:
                self.lb_msg.setText("機械は読めましたが、" + chk["text"] + "。［元に戻す］で戻せます")
                self.timer.stop()
                return
            if ref:
                self.lb_msg.setText("書いた補正は残っています。原点復帰が要ります（DS0300 が出ています）。原点復帰をしてください。")
                return
            self.timer.stop()
            self.lb_msg.setText(chk["text"] + "。原点復帰も済んでいます。［同じ条件で測り直す］を押してください（書く・送るは飛ばします）。")
            self.b_again.setEnabled(True)
        self._spawn(work, done)

    def _do_again(self):
        self.accept()
        cb = self.env.get("remeasure")
        if cb:
            cb(copy.deepcopy(self.env["data"]), self.plan)

    # ------------------------------------------------------------ 元に戻す
    def _do_undo(self):
        if self._busy or not self.bk:
            return
        self._busy = True
        self.timer.stop()
        self.lb_msg.setText("書く前の補正に戻しています…")

        def work():
            c = self._client()
            try:
                return PA.undo_plan(c, backup_folder=self.bk["folder"], cnc_id=self.bk["cnc_id"], backup_info=self.bk["info"],
                                    settings=self.settings, family=self.bk["family"])
            except PA.PitchRefused as e:
                return {"state": "stopped", "text": "／".join(e.reasons)}
            finally:
                try:
                    c.close()
                except Exception:
                    pass

        def done(res):
            self._busy = False
            self.lb_msg.setText(res["__error__"] if _err(res) else res["text"])
            if not _err(res) and res["state"] == "done":
                self.written = False
                self.b_again.setEnabled(False)
        self._spawn(work, done)


class CompareDialog(_Base):
    """env: settings / before（測り直す前の結果 dict）/ after（今の結果 dict）/ limit（規格[秒] か None）/ tilt"""

    def __init__(self, parent, env):
        super().__init__(parent, env)
        self.setWindowTitle("ピッチエラー補正の前と後")
        self.setMinimumWidth(640)
        lay = QtWidgets.QVBoxLayout(self)
        res = compare(env["before"], env["after"], env.get("limit"))
        self.result = res
        self._lab(lay, "補正の前と後（0°を0に合わせた偏差）", "font-size:15px; font-weight:bold;")
        try:
            import pyqtgraph as pg
            pw = pg.PlotWidget()
            pw.setMinimumHeight(220)
            pw.showGrid(x=True, y=True)
            for key, col in (("wheel_cw", "#1f5fa8"), ("wheel_ccw", "#c8452c")):
                for tag, style in (("before", QtCore.Qt.DashLine), ("after", QtCore.Qt.SolidLine)):
                    if key in res[tag]["series"]:
                        t, d = res[tag]["series"][key]
                        pw.plot(t, d, pen=pg.mkPen(col, width=2, style=style))
            lay.addWidget(pw)
        except Exception:
            pass
        lines = []
        for lab, key in (("CW", "wheel_cw"), ("CCW", "wheel_ccw")):
            if key in res["rows"]:
                r = res["rows"][key]
                judge = "" if r["ok"] is None else ("　合格" if r["ok"] else "　規格外")
                lines.append(f"{lab}: 補正前 {r['before']:.1f}″ → 補正後 {r['after']:.1f}″（最大−最小）{judge}")
        lim = env.get("limit")
        lines.append(f"規格: {lim:g}″ 以内" if lim else "規格: この型式の登録がありません（合否は出しません）")
        self._lab(lay, "\n".join(lines))
        b = QtWidgets.QPushButton("結果の頁にもどる")
        b.clicked.connect(self.accept)
        lay.addWidget(b)


def compare(before, after, limit):
    """補正の前後（0°合わせ後の CW・CCW の最大−最小）を、CW・CCW それぞれ並べる。合否は CW・CCW それぞれ（規格が無ければ None）。"""
    sb, sa = pcorr.zeroed_wheel_series(before), pcorr.zeroed_wheel_series(after)
    rows = {}
    for key in ("wheel_cw", "wheel_ccw"):
        if key in sb and key in sa:
            pb, pa = max(sb[key][1]) - min(sb[key][1]), max(sa[key][1]) - min(sa[key][1])
            rows[key] = {"before": pb, "after": pa, "ok": None if not limit else pa <= limit + 1e-9}
    return {"rows": rows, "before": {"series": sb}, "after": {"series": sa}}
