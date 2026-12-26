# -*- coding: utf-8 -*-
"""2台目の保存（2026-12-26）: 1台目を保存 →「つぎの1台へ」(easy_new_unit) → 2台目の機番を入れて保存。
保存の名前と検査アプリへ送る番号が2台目になり、1台目のファイルは上書きされない。表・保存先はすべて一時フォルダ。"""
import copy
import os
import shutil
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class TestSecondUnitSave(unittest.TestCase):
    def setUp(self):
        from PySide6 import QtWidgets
        from nd287_app import gui as G
        from nd287_app import settings as S
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.t = Path(tempfile.mkdtemp())
        self._orig = S.settings_path
        S.settings_path = lambda: self.t / "settings.json"
        st = copy.deepcopy(DEFAULTS)
        st.update(focas_auto_find=False, save_root=str(self.t / "save"), bs_save_root=str(self.t / "bs"), webapp_sync_enabled=False,
                  user_rotary_csv=str(self.t / "r.csv"), user_tilt_csv=str(self.t / "t.csv"),
                  user_rotary_repeat_csv=str(self.t / "rr.csv"), user_tilt_repeat_csv=str(self.t / "tr.csv"))
        self.w = G.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        self.w.flow_timer.stop()

    def tearDown(self):
        from PySide6 import QtCore
        from nd287_app import settings as S
        self.w.flow_timer.stop()
        self.w.close()
        self.w.deleteLater()
        self.app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        S.settings_path = self._orig
        shutil.rmtree(self.t, ignore_errors=True)

    def fill(self, shift):
        from nd287_app.export import SERIES_KEYS
        pts = [i * 10.0 for i in range(37)]
        self.w.data = {k: (list(pts), [p + shift for p in pts]) for k in SERIES_KEYS}
        self.w.view_kind = "indexing"

    def files(self):
        return {str(p.relative_to(self.t)): p.read_bytes() for p in (self.t / "save").rglob("*") if p.is_file()} | \
               {str(p.relative_to(self.t)): p.read_bytes() for p in (self.t / "bs").rglob("*") if p.is_file()}

    def test_second_unit_gets_its_own_name_and_number(self):
        w = self.w
        sent = []
        w.sync_to_webapp = lambda machine_no, saved_files=None, **k: sent.append((machine_no, list(saved_files or [])))
        w.e_model.setText("NO-KINDS")
        w.on_model_entered()
        w.e_machine.setText("266001")
        self.fill(0.0)
        w.save()
        first = self.files()
        self.assertTrue(first, "1台目が保存されていない")
        self.assertTrue(all("266001" in n for n in first), sorted(first))
        self.assertEqual(len(sent), 1)
        self.assertEqual(str(sent[0][0]), "266001")

        w.easy_new_unit()                                   # 「つぎの1台へ」
        self.assertEqual(w.e_machine.text(), "")            # 前の機番は残らない
        w.e_machine.setText("266002")
        self.fill(1.5)                                      # 2台目は別の値
        w.save()
        both = self.files()
        new = sorted(set(both) - set(first))
        self.assertTrue(new, "2台目のファイルが増えていない")
        self.assertTrue(all("266002" in n and "266001" not in n for n in new), new)
        for n, b in first.items():                          # 1台目のファイルは中身も含めてそのまま
            self.assertEqual(both[n], b, n)
        self.assertEqual(len(sent), 2)
        self.assertEqual(str(sent[1][0]), "266002")          # 検査アプリへ送る番号は2台目
        self.assertTrue(all("266002" in str(f) for f in sent[1][1]), sent[1])


if __name__ == "__main__":
    unittest.main()
