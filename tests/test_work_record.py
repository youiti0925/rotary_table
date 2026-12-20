# -*- coding: utf-8 -*-
"""保存するCSVの後ろに「作業の記録」を足す（2026-12-15 ゆうさん「ありとあらゆるデータ保存しておいて」）。
大事な約束: 足しても、今までの読み方（load_measurement・古いアプリ）は同じ結果になる。"""
import copy
import csv
import os
import shutil
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nd287_app import export, work_record as WR  # noqa: E402


class _Res:
    power_cycle = True
    ref_return = False
    items = [{"no": 1815, "label": "A1", "old": "00110000", "new": "00100000", "status": "ok", "before": "00110000", "after": "00100000"}]


class _Panel:
    seiban = "50015213"
    products = [{"kind": "傾斜", "cap": "40A", "voltage": "200V", "motor_id": "273", "model": "TWA-200", "motor": "αiF4/5000",
                 "name": "T50015213.prm", "path": "", "meta": {"motor_no": "A06B", "amp_model": "SVM1-40", "gear": "1/250"}}]
    _how_pre = "temp"
    unit = "29"
    rd = {"ok": True, "probe": {"host": "192.168.1.1", "port": 8193, "unit": "29", "cnc_type": "0i-F", "mt_type": "", "cnc_id": "ABCD-1",
                                "axis_names": ["X", "Y", "Z", "A"],
                                "axes": {1: {"motor_id": "273", "amr": "20", "g2084": "1", "g2085": "250"}}},
          "status": {"run": 0}, "alarms": []}
    idn = {"how": "台帳"}
    rows = [{"kind": "傾斜", "axis": "Z", "motor": "temp", "why": "容量が同じ"}]
    job_full = {"unit": "29", "backup_folder": "C:/backup/1", "made_at": "2026-12-15 10:00:00",
                "items": [{"no": 1815, "label": "A1", "old": "00110000", "new": "00100000"}], "plan_file": ""}
    job = job_full
    excluded = set()
    soft = "none"
    _outcome = {"state": "done", "text": "", "res": _Res()}
    params_skipped = False
    cycled = True
    ref_axes = ["Z"]
    prog_plan = {"choice": "分割", "programs": [{"numbers": [9001, 9002]}]}
    prog_results = {9001: {"written": True, "match": True}}
    prog_sent = True
    semi_report = []
    measure_tilt = True
    connect_both = False
    _dp_area = "中間分割2"
    _dp_program = 7001
    _mp_orig = {1851: "12", 1852: ""}
    settings = {}

    def two_axis(self):
        return True

    def semi_on(self, i):
        return False

    def temp_line(self):
        return "傾斜: 仮モーター αiF4/5000（273・40A）"


class TestRows(unittest.TestCase):
    def test_machine_in_rows_carry_everything_known(self):
        rows = WR.machine_in_rows(_Panel())
        d = {(s, i): v for s, i, v in rows}
        self.assertEqual(d[(WR.S_ORDER, "受注伝票番号")], "50015213")
        self.assertEqual(d[(WR.S_ORDER, "製品: モーター")], "αiF4/5000")
        self.assertEqual(d[(WR.S_ORDER, "製品: アンプ容量")], "40A")
        self.assertIn("社内の仮モーター", d[(WR.S_HOW, "回し方")])
        self.assertEqual(d[(WR.S_MACHINE, "CNC ID")], "ABCD-1")
        self.assertEqual(d[(WR.S_HOW, "社内の号機")], "29")
        self.assertIn("軸 Z", d[(WR.S_MACHINE, "割り当てた軸: 傾斜")])
        w = d[(WR.S_WRITE, "N01815 A1")]
        self.assertIn("元 00110000 → 新 00100000", w)
        self.assertIn("書いて読み戻しも一致", w)
        self.assertEqual(d[(WR.S_WRITE, "控えを取った場所")], "C:/backup/1")
        self.assertEqual(d[(WR.S_PROG, "プログラム番号")], "O9001／O9002")
        self.assertEqual(d[(WR.S_WRITE, "電源の入れ直しが要った")], "はい")
        self.assertEqual(d[(WR.S_PROG, "駆動装置のエリア")], "中間分割2")
        self.assertEqual(d[(WR.S_PROG, "駆動装置のプログラム番号")], "O7001")
        self.assertEqual(d[(WR.S_FIX, "手で0にする前に書き写したバックラッシ補正 N01851")], "12")
        self.assertNotIn((WR.S_FIX, "手で0にする前に書き写したバックラッシ補正 N01852"), d)

    def test_missing_attributes_never_raise(self):
        class Bare:
            pass
        self.assertEqual(WR.machine_in_rows(Bare()), [])
        self.assertEqual(WR.wizard_rows(Bare()), [])

    def test_empty_values_are_not_written(self):
        r = WR.WorkRecord()
        r.put(WR.S_FIX, "a", "")
        r.put(WR.S_FIX, "b", None)
        r.put(WR.S_FIX, "c", 0)
        self.assertEqual(r.rows(), [(WR.S_FIX, "c", "0")])

    def test_sort_keeps_section_order(self):
        rows = [(WR.S_ENV, "x", "1"), (WR.S_ORDER, "y", "2"), (WR.S_WRITE, "z", "3"), (WR.S_ORDER, "a", "4")]
        self.assertEqual([r[1] for r in WR.sort_rows(rows)], ["y", "a", "z", "x"])


class TestCsv(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def _data(self):
        t = [0.0, 10.0, 20.0]
        return {k: (t, [x + 0.001 for x in t]) if k == "wheel_cw" else ([], []) for k in export.SERIES_KEYS}

    def test_record_is_at_the_very_end_and_old_reader_is_unchanged(self):
        from nd287_app.analysis import summarize
        data = self._data()
        summary, _ = summarize(data, 0.0)
        meta = {export.MODE_KEY: "回転分割", "型式": "RTV-231", "機番": "M1", "コメント": "試し"}
        a, b = self.t / "a.csv", self.t / "b.csv"
        export.save_csv(str(a), data, summary, meta, None)
        rec = [(WR.S_ORDER, "受注伝票番号", "50014861"), (WR.S_WRITE, "N01815 A1", "元 1 → 新 2（書いて読み戻しも一致）")]
        export.save_csv(str(b), data, summary, meta, None, record=rec)
        ra = a.read_bytes().decode("cp932")
        rb = b.read_bytes().decode("cp932")
        self.assertTrue(rb.startswith(ra.rstrip("\r\n")))                   # 今までの中身は1文字も変わらない（後ろに足すだけ）
        ma, ka, pa = export.load_measurement(str(a))
        mb, kb, pb = export.load_measurement(str(b))
        self.assertEqual((ma, ka, pa), (mb, kb, pb))                         # 読み戻しは同じ
        self.assertEqual(export.load_record(str(b)), rec)                    # 足した分は読める
        self.assertEqual(export.load_record(str(a)), [])                     # 古いCSVは空
        self.assertEqual(len(list(csv.reader(rb.splitlines()))[-1]), 3)

    def test_repeat_csv_too(self):
        from nd287_app.analysis import repeatability_summary
        pts = [0.0, 90.0]
        data = {("cw", 0): [0.001, 0.002], ("ccw", 0): [0.0, 0.001], ("cw", 1): [90.0, 90.001], ("ccw", 1): [90.0, 90.002]}
        rsum = repeatability_summary(pts, data)
        p = self.t / "r.csv"
        rec = [(WR.S_ORDER, "コメント", "再現")]
        export.save_repeat_csv(str(p), pts, data, rsum, {export.MODE_KEY: "回転再現性"}, record=rec)
        m, k, (points, d) = export.load_measurement(str(p))
        self.assertEqual(k, "repeat")
        self.assertEqual(points, pts)
        self.assertEqual(export.load_record(str(p)), rec)

    def test_no_record_no_section(self):
        from nd287_app.analysis import summarize
        data = self._data()
        summary, _ = summarize(data, 0.0)
        p = self.t / "n.csv"
        export.save_csv(str(p), data, summary, {export.MODE_KEY: "回転分割"}, None, record=[])
        self.assertNotIn(WR.SECTION, p.read_bytes().decode("cp932"))

    def test_values_with_commas_and_newlines_round_trip(self):
        from nd287_app.analysis import summarize
        data = self._data()
        summary, _ = summarize(data, 0.0)
        p = self.t / "c.csv"
        rec = [(WR.S_ORDER, "コメント", "1行目,カンマ\n2行目 \"引用\"")]
        export.save_csv(str(p), data, summary, {export.MODE_KEY: "回転分割"}, None, record=rec)
        self.assertEqual(export.load_record(str(p)), rec)


class TestMainWindowSave(unittest.TestCase):
    """本物の保存（MainWindow.save）で、CSVの後ろに記録が付き、コメントなどが入る。"""

    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        from nd287_app import settings as S
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls._tmp = tempfile.mkdtemp()
        cls._orig = S.settings_path
        S.settings_path = lambda: Path(cls._tmp) / "settings.json"

    @classmethod
    def tearDownClass(cls):
        from nd287_app import settings as S
        S.settings_path = cls._orig
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def _window(self):
        from nd287_app import gui
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        st = copy.deepcopy(DEFAULTS)
        self.t = Path(tempfile.mkdtemp(dir=self._tmp))
        st.update(focas_auto_find=False, save_root=str(self.t / "save"), bs_save_root=str(self.t / "bs"),
                  webapp_sync_enabled=False, user_rotary_csv=str(self.t / "r.csv"), user_tilt_csv=str(self.t / "t.csv"),
                  user_rotary_repeat_csv=str(self.t / "rr.csv"), user_tilt_repeat_csv=str(self.t / "tr.csv"))
        w = gui.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        w.flow_timer.stop()
        w.blink_timer.stop()
        w.sync_to_webapp = lambda *a, **k: None
        return w

    def _measure(self, w):
        w.e_model.setText("RTV-231"); w.e_machine.setText("M77"); w.e_operator.setText("ゆう"); w.e_temp.setText("21")
        w.e_comment.setText("試験のコメント")
        w.e_wheel.setValue(90); w.e_worm.setValue(1.0); w.e_range.setValue(5)
        w.start()
        n = 0
        while not w.seq.done() and n < 3000:
            w.take_manual()
            n += 1
        w._ask_overwrite = lambda existing, x_name: "overwrite"

    def test_save_writes_record_with_comment_and_machine_in_facts(self):
        w = self._window()
        try:
            self._measure(w)
            w.work_rec.merge_rows(WR.machine_in_rows(_Panel()))
            w.save()
            files = sorted((self.t / "save").rglob("*.csv"))
            self.assertTrue(files)
            rec = export.load_record(str(files[0]))
            d = {(s, i): v for s, i, v in rec}
            self.assertEqual(d[(WR.S_ORDER, "コメント")], "試験のコメント")
            self.assertEqual(d[(WR.S_ORDER, "作業者")], "ゆう")
            self.assertEqual(d[(WR.S_ORDER, "型式")], "RTV-231")
            self.assertEqual(d[(WR.S_ORDER, "受注伝票番号")], "50015213")
            self.assertIn("N01815 A1", [i for _s, i, _v in rec])
            self.assertEqual(d[(WR.S_SAVE, "このCSVのファイル名")], files[0].name)
            self.assertTrue(d[(WR.S_ENV, "PC名")])
            # 読み戻し（ロード）は今までどおり動く
            meta, kind, payload = export.load_measurement(str(files[0]))
            self.assertEqual(meta["コメント"], "試験のコメント")
            self.assertEqual(kind, "indexing")
            sections = [s for s, _i, _v in rec]
            order = {s: n for n, s in enumerate(WR.SECTIONS)}
            self.assertEqual(sections, sorted(sections, key=lambda s: order.get(s, 99)))
        finally:
            w.close()

    def test_viewer_shows_the_saved_record(self):
        from nd287_app.work_record_ui import WorkRecordDialog
        w = self._window()
        try:
            self._measure(w)
            w.work_rec.merge_rows(WR.machine_in_rows(_Panel()))
            w.save()
            path = sorted((self.t / "save").rglob("*.csv"))[0]
            dlg = WorkRecordDialog(w, str(path))
            self.assertGreater(dlg.tbl.rowCount(), 20)
            dlg.e_find.setText("コメント")
            self.assertEqual(dlg.tbl.rowCount(), 1)
            self.assertIn("試験のコメント", dlg.text())
            self.assertIn("<h3>", __import__("nd287_app.work_record_ui", fromlist=["x"]).html_of(dlg.rows))
            old = self.t / "old.csv"
            old.write_bytes(path.read_bytes().split(WR.SECTION.encode("cp932"))[0])   # 区画の無い古いCSV
            dlg.load(str(old))
            self.assertEqual(dlg.tbl.rowCount(), 0)
            self.assertIn("入っていません", dlg.lbl.text())
        finally:
            w.close()

    def test_changing_model_drops_the_old_record(self):
        w = self._window()
        try:
            w.work_rec.merge_rows([(WR.S_ORDER, "受注伝票番号", "111")])
            w.now.set_model("AAA-1")
            w.now.set_model("BBB-2")
            self.assertEqual(len(w.work_rec), 0)
        finally:
            w.close()

    def test_wizard_rows_have_assigned_axes(self):
        class D:
            def _p_axes(self):
                return [("回転", "Z"), ("傾斜", "X")]
        rows = WR.wizard_rows(D())
        self.assertIn((WR.S_MACHINE, "割り当てた軸: 回転", "軸 Z"), rows)
        self.assertIn((WR.S_MACHINE, "割り当てた軸: 傾斜", "軸 X"), rows)


if __name__ == "__main__":
    unittest.main()
