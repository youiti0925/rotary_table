# -*- coding: utf-8 -*-
"""傾斜分割の画面の任意誤差は、保存（.KS）・印刷と同じ決まり（ホイール=補正なし、ウォーム=傾き補正）。
補正前/後のボタンでは変わらない（2026-12-05 利用者: 画面と保存の数字がずれていた）。"""
import copy
import os
import shutil
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

from nd287_app import gui  # noqa: E402
from nd287_app.ks_format import doc_to_data, parse_ks, tilt_accuracy  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
FIXTURE = Path(__file__).parent / "fixtures" / "261166ITY.ks"


class TestTiltScreenMatchesSaved(unittest.TestCase):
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
        t = Path(self._tmp)
        st.update(focas_auto_find=False, save_root=str(t / "save"), bs_save_root="", webapp_sync_enabled=False,
                  user_rotary_csv=str(t / "r.csv"), user_tilt_csv=str(t / "t.csv"),
                  user_rotary_repeat_csv=str(t / "rr.csv"), user_tilt_repeat_csv=str(t / "tr.csv"))
        self.w = gui.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        self.w.flow_timer.stop()
        self.w.blink_timer.stop()

    def tearDown(self):
        self.w.flow_timer.stop()
        self.w.blink_timer.stop()
        self.w.close()
        self.w.deleteLater()

    def shown(self):
        tbl = self.w.table_series
        out = {}
        for r in range(tbl.rowCount()):
            a, b = tbl.item(r, 0), tbl.item(r, 1)
            if a and b and a.text().startswith("任意誤差"):
                out[a.text()] = b.text()
        return out

    def test_same_numbers_before_and_after_and_as_saved(self):
        w = self.w
        w.mode_combo.setCurrentText("傾斜分割")
        w.data = doc_to_data(parse_ks(FIXTURE.read_text(encoding="utf-8")))
        w.view_kind = "indexing"
        saved = tilt_accuracy(w.data)                               # 保存（.KS）と同じ決まり
        w.set_corrected(False)
        before = self.shown()
        w.set_corrected(True)
        after = self.shown()
        self.assertTrue(before, before)
        self.assertEqual(before, after)
        self.assertEqual(before["任意誤差 正（全範囲）"], f'{saved["cw"]["total"]:.1f}"')
        self.assertEqual(before["任意誤差 逆（全範囲）"], f'{saved["ccw"]["total"]:.1f}"')   # 20.0"（旧アプリと同じ）


if __name__ == "__main__":
    unittest.main()
