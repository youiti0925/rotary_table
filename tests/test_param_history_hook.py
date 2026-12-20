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


class TestParamHistoryHook(unittest.TestCase):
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

    def run_hook(self, rows):
        """保存のあとの履歴の呼び出しを、機械を読む所だけ差し替えて動かす（練習・試験の止めも外す）。戻り値 (meta, expect)。"""
        import json
        from nd287_app import param_history
        got = {}
        orig = param_history.snapshot_success
        param_history.snapshot_success = lambda st, meta, **kw: got.update(meta=meta, **kw)
        old = os.environ.pop("QT_QPA_PLATFORM")
        try:
            for r in rows:
                self.w.work_rec.put(*r)
            self.w.e_model.setText("RTT-457")
            self.w._param_history_after_save("", Path(self._tmp) / "x.csv", "A1")
            import time
            for _ in range(50):
                if got:
                    break
                time.sleep(0.05)
        finally:
            os.environ["QT_QPA_PLATFORM"] = old
            param_history.snapshot_success = orig
        return got

    def test_unit_and_cnc_id_come_from_backup(self):
        import json
        bk = Path(self._tmp) / "bk"
        bk.mkdir(exist_ok=True)
        (bk / "控え_情報.json").write_text(json.dumps({"unit": "35号機", "cnc_id": "ABC-1"}), encoding="utf-8")
        got = self.run_hook([("機械に書いたパラメータ", "控えを取った場所", str(bk))])
        self.assertEqual(got["meta"]["unit"], "35号機")
        self.assertEqual(got["expect_cnc_id"], "ABC-1")
        self.assertEqual(got["meta"]["pre_backup"], str(bk))

    def test_no_backup_means_no_machine_read(self):
        got = self.run_hook([])
        self.assertEqual(got["expect_cnc_id"], "")
        self.assertEqual(got["meta"]["unit"], "")


if __name__ == "__main__":
    unittest.main()
