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
from pathlib import Path

from PySide6 import QtCore, QtWidgets

from . import shared_sync as SS
from .settings import app_dir

TICK_MS = 60_000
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
        rep = SS.sync(settings, app_dir(), data=False)
        use_shared_basic(settings, app_dir())
        return rep
    finally:
        if splash is not None:
            splash.close()


def use_shared_basic(settings, folder, save=True):
    """BASIC の場所が空か、もう無い場所のとき、共有から写したこのPCの BASIC（アプリの中）を見るようにする。
    ほかに在る場所を自分で決めている PC はそのまま。変えたら True。"""
    local = Path(folder) / SS.BASIC_DIR
    cur = str(settings.get("param_basic_dir") or "").strip()
    if not local.is_dir() or (cur and Path(cur).is_dir()):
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
        self._n = 0
        self._reload_later = False
        self._shown_notes = set()
        self.lbl = QtWidgets.QLabel("")
        self.lbl.setObjectName("sharedStatus")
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
        text, kind = SS.status_text(rep, pending)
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
        for n, why in rep.pending:
            tip.append(f"送れていない: {n}（{why}）")
        for t in rep.notes:
            tip.append(t)
        self.lbl.setToolTip("\n".join(tip))

    # ----- 合わせる -----

    def soon(self):
        """セーブ・登録のあと: 少し待ってから（書き終わってから）測定データも合わせる。"""
        QtCore.QTimer.singleShot(SS.STABLE_SEC * 1000 + 500, lambda: self.tick(data=True))

    def tick(self, data=None):
        if self._busy:
            return
        self._n += 1
        if data is None:
            data = self._n % DATA_EVERY == 0
        self._busy = True

        def work():
            try:
                rep = SS.sync(self.settings, app_dir(), data=data)
                upd = SS.update_available(self.settings) if rep.connected else ""
            except Exception as e:                       # 共有の失敗でアプリを落とさない
                rep, upd = SS.Report(), ""
                rep.error = f"{type(e).__name__}: {e}"
            self.done.emit((rep, upd))
        threading.Thread(target=work, daemon=True).start()

    def _on_done(self, payload):
        self._busy = False
        rep, upd = payload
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


def attach(win, settings, rep):
    """測定の画面に共有サーバーの表示をつける（run() から。試験で作る画面にはつけない）。"""
    if not SS.enabled(settings):
        return None
    panel = SharedPanel(win, settings, rep)
    win._shared_panel = panel
    return panel
