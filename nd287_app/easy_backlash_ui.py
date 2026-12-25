# -*- coding: utf-8 -*-
"""はじめてモード: 分割を測り終えたあとの「バックラッシ補正を機械に入れる」窓（中身は easy_backlash.py）。

開くと機械を読むだけ。［機械を読んで一覧を作る］で控えを取って、書く一覧を作る（まだ書かない）。
［書く］を押したときだけ書く。書いたあと、読み戻してアラームを見る。
"""
import time

from PySide6 import QtCore, QtWidgets

from . import easy_backlash as B, easy_machine_in as M, focas_client


LIMIT_SCALE = 1.0          # 裏の作業の時間切れの倍率（試験だけが小さくする）

class _Worker(QtCore.QThread):
    done = QtCore.Signal(object)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            res = self.fn()
        except Exception as e:
            res = {"__error__": getattr(e, "message", None) or str(e)}
        self.done.emit(res)


class BacklashDialog(QtWidgets.QDialog):
    """env: settings / factory(settings)->client / axes / names / unit / seiban / host / port / seen / folders / measured / kind_text"""

    def __init__(self, parent, env):
        super().__init__(parent)
        self.env = env
        self.settings = env["settings"]
        self.axes = [str(a).upper()[:1] for a in env.get("axes") or [] if a]
        self.names = list(env.get("names") or [])
        self.unit = str(env.get("unit") or "")
        self.zero = env.get("mode") == "zero"          # 測る前: 今の値を控えて記録し、0 にする
        self.job, self.trial_ok, self._busy, self._workers = None, False, False, []
        self._abandoned, self._clients, self._busy_what, self._busy_since = [], [], "", 0.0
        self._table_diff = []
        self.cand = B.candidates(self.axes, self.names, seen=env.get("seen"), folders=env.get("folders") or ())
        self.now = {}
        self.rows = []                       # [(軸, 番号, QComboBox, QLineEdit, 今の値のラベル)]
        self.setWindowTitle("バックラッシ補正を 0 にする" if self.zero else "バックラッシ補正を機械に入れる")
        self.setMinimumWidth(640)
        self._build()
        self._spawn(self._work_read, self._read_done)

    # ------------------------------------------------------------ 組み立て
    def _lab(self, text, css="font-size:13px;"):
        lb = QtWidgets.QLabel(text)
        lb.setWordWrap(True)
        lb.setStyleSheet(css)
        self.lay.addWidget(lb)
        return lb

    def _build(self):
        self.lay = QtWidgets.QVBoxLayout(self)
        self.lay.setSpacing(6)
        kind = self.env.get("kind_text") or ""
        if self.zero:
            self._lab("分割は、バックラッシ補正を 0 にして測ります", "font-size:15px; font-weight:bold;")
            self._lab("PC が機械の今の値を読んで、控えに記録してから 0 を書きます。元の値に戻したいときは、終わりの頁の「機械を元に戻す…」で、この控えから戻せます（そのときは、控えを取った全部の値が戻ります）。"
                      "パラメータ表の値を右の欄に入れると、機械の値と照らして、違えば知らせます（空でもかまいません）。")
        else:
            self._lab(f"測り終わりました{('（' + kind + '）') if kind else ''}。分割は補正を 0 にして測ったので、機械に本来の補正量を入れ直します。",
                      "font-size:15px; font-weight:bold;")
            self._lab("なぜ: 補正が 0 のままだと、出荷した機械の歯車のすき間が補われません。入れる値は人が決めます（アプリは出どころを並べるだけです）。")
        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(8)
        for c, t in enumerate(("軸・番号", "いまの機械", "書く値" if self.zero else "入れる値の出どころ",
                               "パラメータ表の値（照らすだけ・任意）" if self.zero else "パラメータ表の値")):
            h = QtWidgets.QLabel(t)
            h.setStyleSheet("font-size:12px; color:#5A6876;")
            grid.addWidget(h, 0, c)
        r = 1
        for a in self.axes:
            for no in B.NUMBERS:
                grid.addWidget(QtWidgets.QLabel(f"{a}軸 {no}\n{B.NAMES[no]}"), r, 0)
                now = QtWidgets.QLabel("読んでいます…")
                grid.addWidget(now, r, 1)
                cb = QtWidgets.QComboBox()
                ed = QtWidgets.QLineEdit()
                ed.setPlaceholderText("整数 例 12")
                if self.zero:
                    cb.addItem("0 にする", {"source": "zero", "value": "0"})
                    ed.setEnabled(True)
                else:
                    cb.addItem("入れない（いまのまま）", None)
                    for c in self.cand.get(a, {}).get(no, []):
                        cb.addItem(f"{B.SOURCE_TEXT[c['source']]}: {c['value']}", c)
                    cb.addItem(B.SOURCE_TEXT["table"], {"source": "table"})
                    ed.setEnabled(False)
                dc = None if self.zero else B.default_choice(self.cand.get(a, {}).get(no, []))
                if dc:
                    for i in range(cb.count()):
                        d = cb.itemData(i)
                        if d and d.get("source") == dc["source"] and d.get("value") == dc["value"]:
                            cb.setCurrentIndex(i)
                            break
                cb.currentIndexChanged.connect(lambda _i, c=cb, e=ed: self._pick(c, e))
                grid.addWidget(cb, r, 2)
                grid.addWidget(ed, r, 3)
                self.rows.append((a, no, cb, ed, now))
                r += 1
        self.lay.addLayout(grid)
        meas = B.measured_rows(self.env.get("measured"))
        if meas:
            self._lab("参考（今回測った結果）: " + "　".join(f"{k} {v}" for k, v in meas[:4])
                      + "\n※ 測った値は秒、機械に入れるのは検出単位です。換算は確かめていないので、自動では入れません。",
                      "font-size:12px; color:#5A6876;")
        self._lab("機械に書くのは、非常停止を押した状態です。読むだけの確かめは、いつでもできます。", "font-size:12px; color:#5A6876;")
        self.lb_msg = self._lab("", "font-size:13px; color:#8A5A00;")
        self.lb_list = self._lab("", "font-size:13px;")
        row = QtWidgets.QHBoxLayout()
        self.b_plan = QtWidgets.QPushButton("機械を読んで、書く一覧を作る")
        self.b_main = QtWidgets.QPushButton("書く")
        self.b_main.setEnabled(False)
        self.b_close = QtWidgets.QPushButton("いまは入れない（閉じる）")
        for b in (self.b_plan, self.b_main, self.b_close):
            b.setCursor(QtCore.Qt.PointingHandCursor)
            row.addWidget(b)
        self.lay.addLayout(row)
        self.b_plan.clicked.connect(self._do_plan)
        self.b_main.clicked.connect(self._do_main)
        self.b_close.clicked.connect(self.accept)
        for _a, _n, cb, ed, _l in self.rows:
            self._pick(cb, ed)

    def _pick(self, cb, ed):
        d = cb.currentData()
        ed.setEnabled(self.zero or bool(d and d.get("source") == "table"))
        self.job, self.trial_ok = None, False                  # 選びを変えたら、作った一覧は捨てる
        if hasattr(self, "b_main"):
            self.b_main.setEnabled(False)
            self.b_main.setText("書く")
            self.lb_list.setText("")

    def _wanted(self):
        out = {}
        for a, no, cb, ed, _l in self.rows:
            d = cb.currentData()
            if not d:
                continue
            v = ed.text() if d["source"] == "table" else d["value"]      # zero: d["value"] = "0"（表の欄は照らすだけ）
            out.setdefault(a, {})[no] = v
        return out

    # ------------------------------------------------------------ 仕事（別スレッド）
    def _spawn(self, fn, done, limit=0, what=""):
        """limit（秒）を過ぎても機械から返事が無ければ、通信を止めて失敗として done に渡す（押したまま戻らなくならない。2026-12-25）。"""
        w = _Worker(fn)
        self._workers.append(w)
        if what:
            self._busy_what, self._busy_since = what, time.time()
        tm = None
        if limit:
            tm = QtCore.QTimer(self)
            tm.setSingleShot(True)

            def fire(ww=w):
                if ww not in self._workers:
                    return
                self._workers.remove(ww)
                self._abandoned.append(ww)
                for c in list(self._clients):
                    try:
                        getattr(c, "abort", lambda: None)()
                    except Exception:                          # noqa: BLE001
                        pass
                done({"__error__": f"機械から {int(limit)} 秒たっても返事がありません（制御装置の電源・LAN を確かめてください）。"
                                   "電源を切らなくても、もう一度押せます"})
            tm.timeout.connect(fire)
            tm.start(max(1, int(limit * 1000 * LIMIT_SCALE)))

        def fin(res, ww=w, t=tm):
            if t is not None:
                t.stop()
            if ww in self._abandoned:
                self._abandoned.remove(ww)
                return
            if ww in self._workers:
                self._workers.remove(ww)
            done(res)
        w.done.connect(fin)
        w.start()

    def _busy_say(self):
        if not self._workers:                                  # 糸が居ないのに印だけ残っている: 下ろす
            self._busy = False
            self._msg("前の操作は終わっていました。もう一度押してください。")
            return
        secs = int(time.time() - self._busy_since) if self._busy_since else 0
        self._msg(f"いま{self._busy_what or '機械とやり取りしている'}最中です（{secs} 秒）。終わるまで待ってください。")

    def _client(self):
        client = self.env["factory"](self.settings)
        self._clients.append(client)
        client.call("connect", {"host": self.env["host"], "port": self.env["port"],
                                "timeout": focas_client.connect_timeout(self.settings),
                                "families": dict(self.settings.get("focas_families") or {})})
        return client

    @staticmethod
    def _close(client):
        try:
            client.close()
        except Exception:
            pass

    def _work_read(self):
        client = self._client()
        try:
            return B.read_current(client, self.axes, self.names)
        finally:
            self._close(client)

    def _read_done(self, res):
        if not isinstance(res, dict) or "__error__" in res:
            self.lb_msg.setText("機械を読めませんでした: " + str((res or {}).get("__error__")) + "。LAN と電源を確かめて、［機械を読んで、書く一覧を作る］を押してください。")
            for *_x, now in self.rows:
                now.setText("読めません")
            return
        self.now = res
        for a, no, _cb, _ed, now in self.rows:
            v = (res.get(a) or {}).get(no)
            now.setText("読めません" if v is None else str(v))

    def _msg(self, text, css="font-size:13px; color:#8A5A00;"):
        self.lb_msg.setStyleSheet(css)
        self.lb_msg.setText(text)

    def _do_plan(self):
        if self._busy:
            return self._busy_say()
        wanted = self._wanted()
        if not wanted:
            self._msg("入れる値が選ばれていません。「入れる値の出どころ」を選ぶか、パラメータ表の値を入れてください。")
            return
        if self.zero:                                          # 表の値と機械の値を照らす（違っても止めない。知らせるだけ）
            diffs = []
            for a, no, _cb, ed, _l in self.rows:
                t = ed.text().strip()
                if t:
                    got, why = B.check_value(t)
                    nowv = (self.now.get(a) or {}).get(no)
                    if got is None:
                        self._msg(f"{a}軸 {no} の表の値: {why}")
                        return
                    try:
                        same = nowv is not None and float(str(nowv)) == float(got)
                    except ValueError:
                        same = False
                    if not same:
                        diffs.append(f"{a}軸 {no}: 表 {got} ／ 機械 {nowv}")
            self._table_diff = diffs
        for a, nos in wanted.items():                          # 書く前に値の形を点検（機械に触らない）
            for no, v in nos.items():
                got, why = B.check_value(v)
                if got is None:
                    self._msg(f"{a}軸 {no}: {why}")
                    return
        self._busy = True
        self._msg("機械を読んで、控えを取っています…（読むだけです）")

        def work():
            client = self.env["factory"](self.settings)
            self._clients.append(client)
            try:
                bk = M.backup_step(client, self.settings, unit=self.unit, host=self.env["host"], port=self.env["port"])
                return B.plan_job(bk, self.settings, wanted, self.names, unit=self.unit, seiban=self.env.get("seiban") or "",
                                  host=self.env["host"], port=self.env["port"])
            finally:
                self._close(client)

        def done(res):
            self._busy = False
            if not isinstance(res, dict) or "__error__" in res:
                self._msg("一覧を作れませんでした: " + str((res or {}).get("__error__")))
                return
            self.job = res
            if self.zero and self._table_diff:
                self.lb_list.setStyleSheet("font-size:13px; color:#B02A20;")
            self.lb_list.setText(("パラメータ表の値と、機械の値が違います: " + "／".join(self._table_diff) + "\n表を確かめてから書いてください。\n" if self.zero and self._table_diff else "")
                                 + "書くもの（今の値 → 入れる値）:\n" + "\n".join("　" + B.item_text(it) for it in res["items"])
                                 + f"\n控え: {res['backup_folder']}")
            need_trial = bool(res["verify_keys"])
            self.b_main.setText("書き試し（今と同じ値を書いて読み戻す）" if need_trial else "書く")
            self.b_main.setEnabled(True)
            self._msg("一覧ができました。まだ書いていません。" + ("控えは、書く前の機械の値の記録になります。" if self.zero else "") + ("先に書き試しをします。" if need_trial else "非常停止を押してから［書く］を押します。"),
                      "font-size:13px; color:#16864C;")
        self._spawn(work, done, limit=180, what="機械から控えを取っている")

    def _do_main(self):
        if self._busy:
            return self._busy_say()
        if not self.job:
            return
        trial = bool(self.job["verify_keys"]) and not self.trial_ok
        self._busy = True
        self.b_main.setEnabled(False)
        self._msg("書き試しをしています…" if trial else "書いています…（終わるまで機械にさわらないでください）")

        def work():
            client = self._client()
            try:
                if trial:
                    return M.run_trial(client, self.settings, self.job, ignore_unit=self.unit)
                out = M.run_write(client, self.settings, self.job, ignore_unit=self.unit)
            finally:
                self._close(client)
            if out["state"] == "done":
                out["check"] = M.check_step(self.settings, self.env["factory"], self.job)
            return out

        def done(res):
            self._busy = False
            if not isinstance(res, dict) or "__error__" in res:
                self._msg("止まりました: " + str((res or {}).get("__error__")), "font-size:13px; color:#B02A20;")
                self.b_main.setEnabled(True)
                return
            if trial:
                self.trial_ok = res["state"] == "ok"
                self._msg(res["text"], "font-size:13px; color:#16864C;" if self.trial_ok else "font-size:13px; color:#B02A20;")
                self.b_main.setText("書く")
                self.b_main.setEnabled(True)
                return
            if res["state"] != "done":
                self._msg(res["text"], "font-size:13px; color:#B02A20;")
                self.b_main.setEnabled(True)
                return
            ck = res.get("check") or {}
            lines = []
            for r in ck.get("rows") or []:
                lines.append(f"{'✓' if r['ok'] else '✗'} N{r['no']:05d} {r['label']}　機械 {r['now']}／入れた値 {r['want']}")
            al = ck.get("alarms") or []
            ok = bool(ck.get("ok") and ck.get("rows") and all(r["ok"] for r in ck["rows"]))
            extra = "\n" + "\n".join(f"アラーム {a.get('code')}" for a in al) if al else ""
            if res["res"].power_cycle:
                extra += "\n電源の入れ直しが要ります。"
            self.lb_list.setText("\n".join(lines) + extra)
            self._msg("入れました。読み戻しも合いました。" if ok else "読み戻しを確かめてください（違う項目があるか、読めませんでした）。",
                      "font-size:13px; color:#16864C;" if ok else "font-size:13px; color:#B02A20;")
            self.b_plan.setEnabled(False)
            self.b_close.setText("閉じる")
            if self.env.get("on_written"):                    # 保存するCSVの「作業の記録」に、書いた補正の値を残す
                try:
                    self.env["on_written"](self.job, res, ok, self.zero)
                except Exception:
                    pass
            if self.zero and ok and self.env.get("on_zero"):
                self.env["on_zero"](self.now, self.job["backup_folder"])           # 書く前の値を、測り終えたあとの入れ直しの元の値として残す
        self._spawn(work, done, limit=60 if trial else 150, what="機械に書き試しをしている" if trial else "機械に書いている")

    def done(self, r):
        for w in list(self._workers):
            w.wait(3000)
        super().done(r)
