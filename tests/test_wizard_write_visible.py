# -*- coding: utf-8 -*-
"""かんたん作成の段③（機械につないで送る）: 1280×672 の使える所（窓の高さ 612）で、
中の書く窓の「② 確認→書く」を選んだとき、［この N 件を機械に書く］が外の画面の中に見えている。
選んだ段（左の一覧＝上の横並び）と、右に出ている中身がずれていない（2026-12-21 写真で見つけた作りのずれ）。"""
import shutil
import tempfile
import unittest
from pathlib import Path

from tests.test_wizard_machine_write import WizardBase


class TestWizardWriteVisible(WizardBase):
    def test_write_button_visible_and_step_matches_page(self):
        import time
        from PySide6 import QtWidgets
        import nd287_app.gui as G
        from nd287_app import param_build as PB, focas_ops as FO
        from tests.fake_client import DirectClient
        FO.set_estop_mode("released_only")
        self.settings.update(focas_host="127.0.0.1", focas_backup_dir=str(self.work / "控え"),
                             focas_write_log_csv=str(self.work / "書込ログ.csv"), focas_registry_csv=str(self.work / "台帳.csv"))
        w = self.wizard()
        w.resize(1200, 612)
        w.show(); self.app.processEvents()
        client = DirectClient({"alarms": [[100, 0, 0, "ﾊﾟﾗﾒｰﾀ書き込み可能です"]]})
        values = {"20": "4", "21": "1"}

        def plan_fn(raw, zero_scope="product", keep_motor=False, axis=None):
            return PB.prepare(raw, values, axis=axis or 4, reference="", zero_params=("1850", "1851", "1852"), zero_scope=zero_scope)
        w._step = 3
        w._open_writer(self.settings, plan_fn, dict(client_factory=lambda s_: client, subtitle="RT-283,F"))
        w._apply_mode()
        d = w._writer
        d._timer.setInterval(600000); d._warn = lambda *a: None; d._info = lambda *a: None
        d.b_connect.click()
        for b in (d.b_backup,):
            t0 = time.monotonic()
            while d._busy and time.monotonic() - t0 < 30:
                self.app.processEvents(); time.sleep(0.01)
            b.click()
            while d._busy and time.monotonic() - t0 < 60:
                self.app.processEvents(); time.sleep(0.01)
        for _ in range(10):
            self.app.processEvents()
        self.assertEqual(d.steps.currentRow(), d.stack.currentIndex())
        self.assertEqual(d.stack.currentIndex(), 1)
        self.assertTrue(d.b_write.isVisible())
        sa = max((a for a in w.findChildren(QtWidgets.QScrollArea) if a.widget() is not None and a.widget().isAncestorOf(d)),
                 key=lambda a: a.widget().height())
        y = d.b_write.mapTo(sa.viewport(), d.b_write.rect().bottomLeft()).y()
        self.assertLessEqual(y, sa.viewport().height(), "［機械に書く］が外の画面の下に隠れている")
        self.assertGreaterEqual(d.b_write.mapTo(sa.viewport(), d.b_write.rect().topLeft()).y(), 0)
        w._close_writer(force=True)
        w.close()


if __name__ == "__main__":
    unittest.main()
