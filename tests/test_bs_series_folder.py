# -*- coding: utf-8 -*-
"""サーバーの検査表 (.KS/.RSK など) は型式の系列フォルダ（例 データ\\TWA）に入れる。
2026-12-05 TWA-160 の傾斜分割+再現で、.KS と .RSK が データ 直下に入っていた（利用者が見つけた）。"""
import copy
import os
import shutil
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

from nd287_app import gui  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class TestBsSeriesFolder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from nd287_app import settings as S
        cls._tmp = tempfile.mkdtemp()
        cls._orig_path = S.settings_path
        S.settings_path = lambda: Path(cls._tmp) / "settings.json"

    @classmethod
    def tearDownClass(cls):
        from nd287_app import settings as S
        S.settings_path = cls._orig_path
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def setUp(self):
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        st = copy.deepcopy(DEFAULTS)
        self.t = Path(tempfile.mkdtemp(dir=self._tmp))
        t = self.t
        st.update(focas_auto_find=False, save_root=str(t / "save"), bs_save_root=str(t / "bs"),
                  webapp_sync_enabled=False,
                  user_rotary_csv=str(t / "r.csv"), user_tilt_csv=str(t / "t.csv"),
                  user_rotary_repeat_csv=str(t / "rr.csv"), user_tilt_repeat_csv=str(t / "tr.csv"))
        self.w = gui.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        self.w.flow_timer.stop()
        self.w.blink_timer.stop()
        self.w.sync_to_webapp = lambda *a, **k: None

    def tearDown(self):
        self.w.flow_timer.stop()
        self.w.blink_timer.stop()
        self.w.close()
        self.w.deleteLater()

    def test_tilt_with_repeat_goes_into_the_series_folder(self):
        w = self.w
        w.mode_combo.setCurrentText("傾斜分割+再現")
        w.e_model.setText("TWA-160"); w.e_machine.setText("M1"); w.e_operator.setText("a"); w.e_temp.setText("20")
        w.e_wheel.setValue(30); w.e_worm.setValue(1.0); w.e_range.setValue(5)
        w.e_blocks.setValue(3); w.e_repeats.setValue(2)
        w._tilt_range_ok = True                                   # 範囲は決めた扱い（聞く窓を出さない）
        w.start()
        n = 0
        while not w.seq.done() and n < 3000:
            w.take_manual()
            n += 1
        self.assertTrue(w.seq.done())
        w._ask_overwrite = lambda existing, x_name: "overwrite"
        w.save()
        bs = self.t / "bs"
        files = sorted(str(p.relative_to(bs)).replace("\\", "/") for p in bs.rglob("*") if p.is_file())
        self.assertTrue(files, files)
        self.assertTrue(all(f.startswith("TWA/") for f in files), files)   # 直下には置かない
        self.assertTrue(any(f.upper().endswith(".KS") for f in files), files)
        self.assertTrue(any(f.upper().endswith(".RSK") for f in files), files)

    def test_overwrite_check_looks_in_the_series_folder(self):
        w = self.w
        w.e_model.setText("TWA-160")
        self.assertEqual(w.bs_dir(str(self.t / "bs")), self.t / "bs" / "TWA")


if __name__ == "__main__":
    unittest.main()
