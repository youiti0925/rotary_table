# -*- coding: utf-8 -*-
"""つなぐ帯のすぐ下に出す「このPCの LAN の口に住所を入れる」（通常の書く窓・プログラムを送る窓・かんたん作成③④）。

機械につながらなかった時だけ、PC の有線の口を読み（読むだけ）、機械と話せる住所が無い口が1つに決まれば、ボタンを出す。
会社の線（共有サーバーにつながる口）は候補にしない（lan_setup.in_use_elsewhere）。窓・確認は足さない
（管理者の許しを聞く Windows 自身の窓だけは出る。はじめてモードの同じボタンと同じ）。機械には何もしない。
2026-12-25 ゆうさん: かんたん作成で機械が見つからず、住所を入れるボタンが、はじめてモードにしか無かった。
"""
import sys
import threading

from PySide6 import QtCore, QtWidgets

from . import lan_setup


class LanOfferBox(QtWidgets.QWidget):
    fixed = QtCore.Signal()                       # 住所が入った（呼ぶ側がつなぎ直す）

    def __init__(self, parent, settings, run=None):
        super().__init__(parent)
        self.settings, self.run = settings, run
        self.fix, self._job, self._host = None, None, ""
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.lbl = QtWidgets.QLabel("")
        self.lbl.setWordWrap(True)
        self.btn = QtWidgets.QPushButton("")
        self.btn.clicked.connect(self.apply)
        lay.addWidget(self.lbl)
        lay.addWidget(self.btn)
        self._timer = QtCore.QTimer(self)        # 裏で調べた結果は、画面の側から見に行く（閉じた窓へ裏から知らせない）
        self._timer.setInterval(150)
        self._timer.timeout.connect(self._look)
        self.setVisible(False)

    def _can_run(self):
        return self.run is not None or sys.platform == "win32"

    def _start(self, kind, fn):
        job = {"kind": kind}

        def work():
            try:
                job["res"] = fn()
            except Exception as e:                # 読めない・動かせない: ボタンは出さない
                job["err"] = str(e)
            job["done"] = True
        self._job = job
        threading.Thread(target=work, daemon=True).start()
        self._timer.start()

    def check(self, host):
        """つながらなかった時に呼ぶ。読むだけ（1秒ほど）。直せる口が1つに決まれば、ボタンを出す。"""
        if not self._can_run() or (self._job and not self._job.get("done")):
            return
        self._host = str(host or "")
        settings, run = self.settings, self.run
        self._start("check", lambda: lan_setup.suggest_for(self._host, settings, run))

    def clear(self):
        """つながった・切った: たたむ。"""
        self.fix = None
        self.setVisible(False)

    def apply(self):
        fix = self.fix
        if not fix or (self._job and not self._job.get("done")):
            return
        self.btn.setEnabled(False)
        run = self.run
        self._start("apply", lambda: lan_setup.set_static(fix, run))

    def _look(self):
        job = self._job
        if not job or not job.get("done"):
            return
        self._timer.stop()
        self._job = None
        if job["kind"] == "check":
            self.fix = job.get("res")
            if self.fix:
                self.lbl.setStyleSheet("color:#92400e;")
                self.lbl.setText(self.fix["why"] + " 下のボタンで、この口に住所を入れられます（PC の設定を変えます。機械には何もしません）。")
                self.btn.setText(f"このPCの LAN の口（{self.fix['alias']}）に {self.fix['ip']} を入れる")
                self.btn.setEnabled(True)
                self.btn.setVisible(True)
            self.setVisible(bool(self.fix))
            return
        ok, msg = job.get("res") or (False, "住所を入れられませんでした: " + str(job.get("err")))
        self.lbl.setStyleSheet("color:#166534; font-weight:bold;" if ok else "color:#b91c1c; font-weight:bold;")
        self.lbl.setText(msg)
        self.btn.setEnabled(not ok)
        self.btn.setVisible(not ok)
        if ok:
            self.fix = None
            self.fixed.emit()
