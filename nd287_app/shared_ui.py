# -*- coding: utf-8 -*-
"""共有サーバーの画面の部分（shared_sync.py の結果を、測定の画面の下の帯に出す）。

- 下の帯の左: 「共有サーバー: 12月8日 22時10分に最新」（灰色）／
  つながらないとき「共有サーバーにつながっていません（12月8日 22時10分時点のデータで動いています）」（赤）。
  マウスを乗せると、場所・送っていないもの・気になる所が出る。
- 共有の配布セットが新しいとき: 黄色のボタン「新しい版があります ▶ 入れ直す」。押すとアプリを閉じて、共有の exe で入れ直し、開き直す。
- 動いているあいだ: 1分ごとにマスタ、5分ごとに測定データも合わせる（別の糸。画面は止めない）。セーブのあとはすぐ。
  共有から新しいマスタが来たら読み直す（取込中は、終わってから）。
"""
import threading
import time
from pathlib import Path

from PySide6 import QtCore, QtWidgets

from . import outbox as OB
from . import shared_sync as SS
from .settings import app_dir

TICK_MS = 60_000
TICK_BUDGET = 45.0                # 動いているあいだの1回の合わせの枠（秒）。多い時は何回かに分けて写す＝送り待ちが1分ごとに送られる
STARTUP_BUDGET = 8.0               # 起動時に共有と合わせてよい秒数（マスタは先に全部合わせ、写真・BASIC・履歴はこの枠まで。残りは窓が出てから）
DATA_EVERY = 5


def startup(settings, app=None):
    """起動時（画面を作る前）に、共有サーバーのマスタをこのPCへ写す。戻り値 Report か None（使わない設定）。"""
    if not SS.enabled(settings):
        return None
    splash = None
    if app is not None:
        splash = QtWidgets.QLabel("  共有サーバーから最新のデータを写しています…  ")
        splash.setWindowFlags(QtCore.Qt.SplashScreen | QtCore.Qt.FramelessWindowHint)
        splash.setStyleSheet("background:#FFFFFF; color:#1F2937; border:2px solid #1E3A8A; padding:18px; font-size:14pt;")
        splash.show()
        app.processEvents()
    try:
        import time as _t
        t0 = _t.monotonic()
        rep = SS.sync(settings, app_dir(), data=False, budget=STARTUP_BUDGET)
        t1 = _t.monotonic()
        use_shared_basic(settings, app_dir())
        t2 = _t.monotonic()
        SS.log(app_dir(), f"起動時の共有の待ち: 合わせる {t1 - t0:.1f}秒・BASICの場所 {t2 - t1:.1f}秒（{'つながった' if rep.connected else 'つながらない'}）")
        return rep
    finally:
        if splash is not None:
            splash.close()


def use_shared_basic(settings, folder, save=True):
    """BASIC の場所が空か、もう無い場所のとき、共有から写したこのPCの BASIC（アプリの中）を見るようにする。
    ほかに在る場所を自分で決めている PC はそのまま。変えたら True。"""
    local = Path(folder) / SS.BASIC_DIR
    cur = str(settings.get("param_basic_dir") or "").strip()
    if not local.is_dir() or (cur and SS.is_dir_fast(cur)):       # 切れた共有の場所を直に触ると、起動が20秒止まる
        return False
    settings["param_basic_dir"] = str(local)
    if save:
        from .settings import save_settings
        save_settings(settings)
    SS.log(folder, f"BASIC の場所を、共有から写したこのPCの BASIC にしました（前: {cur or '空'}）")
    return True


class SharedPanel(QtCore.QObject):
    done = QtCore.Signal(object)

    def __init__(self, win, settings, rep):
        super().__init__(win)
        self.win, self.settings = win, settings
        self.rep = rep or SS.Report()
        self._busy = False
        self._busy_since = 0.0
        self._stuck_logged = False
        self._n = 0
        self._reload_later = False
        self._shown_notes = set()
        self._unsent = []                 # 送っていない測定データなど（つながっていないとき）
        self._outbox = 0                  # 送り待ち（検査表・Web）の数
        self.lbl = QtWidgets.QLabel("")
        self.lbl.setObjectName("sharedStatus")
        self.lbl.setCursor(QtCore.Qt.PointingHandCursor)            # 押すと、送っていないもの・USB に写す窓
        self.lbl.mousePressEvent = lambda _e: self.open_carry()
        self.btn_update = QtWidgets.QPushButton("新しい版があります ▶ 入れ直す")
        self.btn_update.setStyleSheet("background:#FDE047; color:#1F2937; font-weight:bold;")
        self.btn_update.setVisible(False)
        self.btn_update.clicked.connect(self.on_update)
        sb = win.statusBar()
        sb.insertPermanentWidget(0, self.lbl)
        sb.insertPermanentWidget(1, self.btn_update)
        self.done.connect(self._on_done)
        self.show_report(self.rep)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(TICK_MS)
        QtCore.QTimer.singleShot(1500, lambda: self.tick(data=True))

    # ----- 表示 -----

    def show_report(self, rep):
        pending = SS.pending_local(app_dir()) if not rep.connected else ()
        text, kind = SS.status_text(rep, pending, unsent=len(self._unsent), outbox=self._outbox)
        self.lbl.setText(text)
        self.lbl.setVisible(bool(text))
        # 下の帯の色はテーマで違う（ネイビーでは濃い紺）。どのテーマでも読めるよう、札の地の色も決める
        self.lbl.setStyleSheet("background:#B91C1C; color:#FFFFFF; font-weight:bold; padding:1px 8px; border-radius:3px;"
                               if kind == "warn" else
                               "background:#E5E7EB; color:#1F2937; padding:1px 8px; border-radius:3px;")
        tip = [f"共有サーバーの場所: {SS.root_of(self.settings)}"]
        when = SS.when_text(rep.last_ok)
        tip.append(f"最後に共有サーバーと合わせた時刻: {when or 'まだ合わせていません'}")
        if not rep.connected and rep.error:
            tip.append(f"いまの様子: {rep.error}（このPCに写してあるデータで動いています。つながると自動で合わせます）")
        for n in pending:
            tip.append(f"まだ送っていない: {n}")
        for n in self._unsent[:20]:
            tip.append(f"まだ送っていない: {n}")
        if len(self._unsent) > 20:
            tip.append(f"…ほか {len(self._unsent) - 20} 件")
        try:
            for n in OB.labels(app_dir())[:20]:
                tip.append(f"送り待ち（このPCに預けてあります）: {n}")
        except OSError:
            pass
        for n, why in rep.pending:
            tip.append(f"送れていない: {n}（{why}）")
        for t in rep.notes:
            tip.append(t)
        tip.append("押すと、送っていないものの一覧と「USB などに写す」が出ます")
        self.lbl.setToolTip("\n".join(tip))

    # ----- 合わせる -----

    def soon(self):
        """セーブ・登録のあと: 少し待ってから（書き終わってから）測定データも合わせる。"""
        QtCore.QTimer.singleShot(SS.STABLE_SEC * 1000 + 500, lambda: self.tick(data=True))

    def tick(self, data=None):
        from .settings import background_search_on
        if self._busy:
            if self._busy_since and time.monotonic() - self._busy_since > 180 and not self._stuck_logged:
                self._stuck_logged = True               # 前の合わせが3分たっても終わらない（共有が途中で止まった等）。黙らず記録に残す（2026-12-25 会社PCで1分ごとの合わせが記録に1行も無かった）
                SS.log(app_dir(), f"動いているあいだの合わせが {int(time.monotonic() - self._busy_since)} 秒たっても終わっていません（共有サーバーの途中で止まっている恐れ）。次の合わせは待っています")
            return
        if not background_search_on(self.settings):
            return
        self._n += 1
        if data is None:
            data = self._n % DATA_EVERY == 0
        self._busy = True
        self._busy_since = time.monotonic()
        self._stuck_logged = False

        def work():
            t_work = time.monotonic()
            try:
                rep = SS.sync(self.settings, app_dir(), data=data, budget=TICK_BUDGET)
                if time.monotonic() - t_work > 15:
                    SS.log(app_dir(), f"動いているあいだの合わせ: {time.monotonic() - t_work:.0f}秒{'（枠で切り上げ。残りは次の合わせで）' if rep.cut_short else ''}")
                upd = SS.update_available(self.settings) if rep.connected else ""
            except Exception as e:                       # 共有の失敗でアプリを落とさない
                rep, upd = SS.Report(), ""
                rep.error = f"{type(e).__name__}: {e}"
            sent = 0
            try:                                         # 送り待ち（検査表・Web）を送ってみる。つながっていなければ置いたまま
                sent, left, notes = OB.flush(app_dir(), self.settings, shared_backup=shared_backup(self.settings, rep))
                rep.notes.extend(notes)
                if sent:
                    SS.log(app_dir(), f"送り待ちを送った: {sent} 件（残り {left} 件）")
            except Exception as e:
                left = OB.count(app_dir()) if OB.folder(app_dir()).is_dir() else 0
                SS.log(app_dir(), f"送り待ちを送れませんでした: {type(e).__name__}: {e}")
            try:
                unsent = SS.pending_data(self.settings, app_dir()) if (not rep.connected and SS.enabled(self.settings)) else []
            except Exception:
                unsent = []
            self.done.emit((rep, upd, unsent, left, sent))
        threading.Thread(target=work, daemon=True).start()

    def _on_done(self, payload):
        self._busy = False
        self._busy_since = 0.0
        rep, upd, self._unsent, self._outbox, sent = payload
        if sent:
            self.win.statusBar().showMessage(f"このPCに預けてあった {sent} 件を送りました", 30000)
        if not rep.connected and not rep.last_ok:
            rep.last_ok = self.rep.last_ok
        self.rep = rep
        self.show_report(rep)
        if rep.downloaded or self._reload_later:
            if self._capturing():
                self._reload_later = True
            else:
                self._reload_later = False
                try:
                    self.win.reload_masters()
                except Exception:
                    pass
                self.win.statusBar().showMessage("共有サーバーの新しいマスタを読み込みました: " + "・".join(rep.downloaded), 15000)
        new_notes = [t for t in rep.notes if t not in self._shown_notes]
        if new_notes:
            self._shown_notes.update(new_notes)
            self.win.statusBar().showMessage(new_notes[0], 30000)
        self.btn_update.setVisible(bool(upd))
        if upd:
            self.btn_update.setToolTip(f"共有サーバーに新しい版（{upd}）があります。このアプリの版: {SS.own_build() or '不明'}")

    def _capturing(self):
        try:
            return bool(self.win.is_capturing())
        except Exception:
            return False

    # ----- USB などで持ち運ぶ（carry.py） -----

    def open_carry(self):
        CarryDialog(self.win, self.settings, connected=bool(self.rep.connected)).exec()
        self.tick(data=True)

    # ----- 入れ直す -----

    def on_update(self):
        if self._capturing():
            QtWidgets.QMessageBox.information(self.win, "新しい版", "測定の取込中です。終わって保存してから、もう一度押してください。")
            return
        ans = QtWidgets.QMessageBox.question(
            self.win, "新しい版を入れる",
            "アプリを閉じて、共有サーバーの新しい版を入れます。入れ終わると、アプリがもう一度開きます。\n\n"
            "保存していない測定の結果は消えます。保存してから「はい」を押してください。\n"
            "設定・測定データ・マスタはそのまま残ります。",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No)
        if ans != QtWidgets.QMessageBox.Yes:
            return
        try:
            SS.launch_update(self.settings)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self.win, "新しい版", f"入れ直しを始められませんでした。\n{e}")
            return
        self.win.close()                                   # 表示器のつなぎ・見張りを閉じてから
        QtWidgets.QApplication.instance().quit()


class CarryDialog(QtWidgets.QDialog):
    """送っていないものの一覧と、USB などに写す・USB などから共有へ送る（2026-12-13 ゆうさん）。"""

    def __init__(self, parent, settings, connected=False):
        super().__init__(parent)
        from . import carry
        self.carry, self.settings = carry, settings
        self.setWindowTitle("送っていないもの")
        v = QtWidgets.QVBoxLayout(self)
        what = carry.what_to_carry(settings, app_dir())
        n = carry.count(what)
        head = QtWidgets.QLabel(
            f"このPCで保存して、まだ送っていないもの: {n} 件\n"
            + ("つながっているので、自動で送ります（1分ごと）。" if connected else
               "共有サーバー・検査表のフォルダにつながったら、自動で送ります。\n"
               "ずっとつながらないときは、USB などに写して、つながるPCで「USB などから共有へ送る」を押してください。"))
        head.setWordWrap(True)
        v.addWidget(head)
        lst = QtWidgets.QListWidget()
        for x in what["送り待ち"]:
            lst.addItem(f"検査表など: {x}")
        for tag, rel in what["ファイル"]:
            lst.addItem(f"{tag}: {rel}")
        for x in what["マスタ"]:
            lst.addItem(f"登録（マスタ）: {x}")
        lst.setMinimumSize(560, 220)
        v.addWidget(lst)
        row = QtWidgets.QHBoxLayout()
        self.b_out = QtWidgets.QPushButton("USB などに写す…")
        self.b_out.setEnabled(n > 0)
        self.b_out.setToolTip("写しても、このPCからは消しません。つながれば、このPCからもふだんどおり送ります（同じものは2回入りません）")
        self.b_out.clicked.connect(self.write_out)
        self.b_in = QtWidgets.QPushButton("USB などから共有へ送る…")
        self.b_in.setToolTip("ほかのPCで写した「ND287_持ち出し_…」を、このPCから共有へ送ります（このPCが共有につながっているとき）")
        self.b_in.clicked.connect(self.send_in)
        close = QtWidgets.QPushButton("閉じる")
        close.clicked.connect(self.accept)
        row.addWidget(self.b_out)
        row.addWidget(self.b_in)
        row.addStretch(1)
        row.addWidget(close)
        v.addLayout(row)

    def write_out(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "写す先（USB など）を選んでください")
        if not d:
            return
        try:
            out, what = self.carry.write_out(self.settings, app_dir(), d)
        except (self.carry.CarryError, OSError) as e:
            QtWidgets.QMessageBox.warning(self, "USB などに写す", str(e))
            return
        SS.log(app_dir(), f"送っていないもの {self.carry.count(what)} 件を {out} に写した")
        QtWidgets.QMessageBox.information(
            self, "USB などに写す",
            f"{self.carry.count(what)} 件を写しました:\n{out}\n\n"
            "つながるPCでこのアプリを開き、下の帯の札を押して「USB などから共有へ送る」でこのフォルダを選んでください。\n"
            "このPCのものは消していません（つながれば、このPCからも送ります）。")

    def send_in(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "USB など（ND287_持ち出し_… の入っている場所）を選んでください")
        if not d:
            return
        found = self.carry.find_carried(d)
        if not found:
            QtWidgets.QMessageBox.warning(self, "USB などから送る", f"「{self.carry.PREFIX}…」のフォルダが見つかりません: {d}")
            return
        msgs = []
        for f in found:
            try:
                r = self.carry.send_in(self.settings, app_dir(), f)
            except (self.carry.CarryError, OSError) as e:
                msgs.append(f"{f.name}: {e}")
                continue
            msgs.append(f"{f.name}: 送った {r['送った']} 件・もう入っていた {r['同じ']} 件"
                        + (f"・上書きせず残した {len(r['残した'])} 件" if r["残した"] else ""))
            msgs += r["知らせ"][:10]
        QtWidgets.QMessageBox.information(self, "USB などから送る", "\n".join(msgs))


def shared_backup(settings, rep=None):
    """送り先にもうあった検査表などを残す共有の場所（共有を使い、つながっているときだけ）。"""
    if not SS.enabled(settings) or (rep is not None and not rep.connected):
        return None
    return SS.root_of(settings) / SS.BACKUP_DIR / "検査表"


def attach(win, settings, rep):
    """測定の画面に共有サーバーの表示をつける（run() から。試験で作る画面にはつけない）。
    共有を使わない設定でも付ける（検査表の送り待ちを1分ごとに送るため。2026-12-13）。"""
    rep = rep or SS.sync(settings, app_dir(), data=False)
    panel = SharedPanel(win, settings, rep)
    win._shared_panel = panel
    return panel
