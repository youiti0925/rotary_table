"""「CARTOで通し測定」の画面。①プログラムを機械へ送る ②通し測定を始める（起動は人が押す）。"""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6 import QtCore, QtWidgets

from . import carto_flow, carto_nc, carto_run, focas_backup, focas_client, focas_ops


class CartoRunDialog(QtWidgets.QDialog):
    said = QtCore.Signal(str)
    done = QtCore.Signal()

    def __init__(self, parent, settings, model="", machine=""):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("CARTOで通し測定")
        self._stop = threading.Event()
        self._thread = None
        form = QtWidgets.QFormLayout()
        self.e_model, self.e_machine = QtWidgets.QLineEdit(model), QtWidgets.QLineEdit(machine)
        form.addRow("型式", self.e_model)
        form.addRow("機番", self.e_machine)

        def spin(value, low, high, decimals=0):
            w = QtWidgets.QDoubleSpinBox()
            w.setDecimals(decimals)
            w.setRange(low, high)
            w.setValue(value)
            return w

        self.s_wheel = spin(2.5, 0.001, 180, 3)
        self.s_span = spin(2.5, 0.001, 360, 3)
        self.s_div = spin(10, 1, 100)
        self.s_points = spin(4, 1, 36)
        self.s_runs = spin(7, 1, 20)
        self.s_number = spin(7920, 1, 9999)
        self.e_axis = QtWidgets.QLineEdit("A")
        for label, w in (("ホイールの刻み [°]", self.s_wheel), ("ウォームの範囲 [°]", self.s_span),
                         ("ウォームの分割数", self.s_div), ("再現性の位置の数", self.s_points),
                         ("再現性の回数", self.s_runs), ("回す軸", self.e_axis), ("プログラム番号", self.s_number)):
            form.addRow(label, w)
        self.b_send = QtWidgets.QPushButton("① プログラムを機械へ送る…")
        self.b_start = QtWidgets.QPushButton("② 通し測定を始める")
        self.b_stop = QtWidgets.QPushButton("中止")
        self.b_stop.setEnabled(False)
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(140)
        row = QtWidgets.QHBoxLayout()
        for b in (self.b_send, self.b_start, self.b_stop):
            row.addWidget(b)
        box = QtWidgets.QVBoxLayout(self)
        box.addLayout(form)
        box.addLayout(row)
        box.addWidget(self.log)
        self.b_send.clicked.connect(self.send)
        self.b_start.clicked.connect(self.start)
        self.b_stop.clicked.connect(self._stop.set)
        self.said.connect(self.log.appendPlainText)
        self.done.connect(lambda: self._busy(False))

    # --- 条件 ------------------------------------------------------------------
    def sections(self):
        return [carto_run.wheel(self.s_wheel.value()),
                carto_run.worm(self.s_span.value(), int(self.s_div.value())),
                carto_run.repeat(int(self.s_points.value()), int(self.s_runs.value()))]

    def titles(self):
        head = f"{self.e_model.text().strip()}_{self.e_machine.text().strip()}"
        return [f"{head}_{k}" for k in ("ホイール", "ウォーム", "再現性")]

    def program(self):
        lines, shots = carto_nc.build(self.sections(), number=int(self.s_number.value()),
                                      axis=self.e_axis.text().strip().upper() or "A")
        return carto_nc.nc_bytes(lines), shots

    # --- 実行 ------------------------------------------------------------------
    def _busy(self, on):
        self.b_send.setEnabled(not on)
        self.b_start.setEnabled(not on)
        self.b_stop.setEnabled(on)

    def _run(self, work):
        self._stop.clear()
        self._busy(True)

        def body():
            try:
                work()
            except Exception as e:                # 画面に理由を出す（黙って止まらない）
                self.said.emit(f"止まりました: {e}")
            finally:
                self.done.emit()

        self._thread = threading.Thread(target=body, daemon=True)
        self._thread.start()

    def _connect(self):
        client = focas_client.make_client(self.settings)
        client.start()
        client.call("connect", {"host": self.settings.get("focas_host"),
                                "port": int(self.settings.get("focas_port", 8193) or 8193),
                                "families": dict(self.settings.get("focas_families") or {})})
        return client

    def send(self):
        data, shots = self.program()
        number = int(self.s_number.value())
        ask = (f"機械（{self.settings.get('focas_host')}）に O{number} を送ります。\n"
               f"回す軸: {self.e_axis.text().upper()}　測る回数: {shots}\n同じ番号があるときは書きません。")
        if QtWidgets.QMessageBox.question(self, "プログラムを送る", ask) != QtWidgets.QMessageBox.Yes:
            return

        def work():
            client = self._connect()
            try:
                ident = client.call("identify")
                self.said.emit("機械の控えを取っています")
                root = focas_backup.resolve_root({"focas_backup_dir": self.settings.get("focas_backup_dir", "")})
                res = focas_backup.take_backup(client, root, self.settings, purpose="書込前",
                                               host=self.settings.get("focas_host"), only_programs={number})
                result = focas_ops.run_program_send(
                    client, data, carto_nc.fanuc.DEFAULT_EOB, approved=True, overwrite=False,
                    folder=self.settings.get("focas_prog_folder"), cnc_id=ident.get("cnc_id"),
                    backup_info=focas_backup.load_info(Path(res.folder)),
                    allowed=focas_ops.DEFAULT_ALLOWED_ALARMS)
                self.said.emit("送りました（読み戻しも一致）" if result.get("ok") else f"送れませんでした: {result}")
            finally:
                client.close()

        self._run(work)

    def start(self):
        sections, titles = self.sections(), self.titles()
        self.said.emit("始めます。機械の起動は、合図が出てから押してください")

        def work():
            client = self._connect()              # 読むだけ
            try:
                saved = carto_flow.run_all(carto_run.Capture(), carto_flow.MachineWatch(client), sections,
                                           titles, say=self.said.emit, stop_requested=self._stop.is_set)
                self.said.emit(f"3つとも保存しました: {', '.join(saved)}\nCARTO Explore から書き出して「ロード」で読み込めます")
            finally:
                client.close()

        self._run(work)
