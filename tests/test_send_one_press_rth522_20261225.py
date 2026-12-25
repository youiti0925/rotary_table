# -*- coding: utf-8 -*-
"""「制御装置へ送る」1回押し（2026-12-25）: RTH-522 の条件で最後まで入るか・送らない時に理由が出るか。偽の機械。実機は未確認。"""
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_focas_prog_dialog as T                       # noqa: E402
from fake_client import DirectClient                     # noqa: E402

RTH522 = dict(rotary=True, include_division=True, include_repeat=True, wheel_pitch=10.0, wheel_start=0.0, wheel_end=360.0,
              worm_pitch=5.0, worm_range=360.0, worm_start=0.0, blocks=[0.0, 90.0, 180.0, 270.0], repeats=7,
              machine="RTH-522", clamp_enabled=True)


class OnePress(T.Base):
    def panel(self, scenario=None, params=None, factory=None):
        import nd287_app.gui as G
        self.client = DirectClient(scenario or {})
        d = G.ProgramDialog(None, self.settings, dict(params or RTH522))
        self.dialogs.append(d)
        p = d.focas_panel
        p._client_factory = factory or (lambda s: self.client)
        p._auto = False
        p._timer.setInterval(600000)
        p.warnings = []
        p._warn = lambda t, x: p.warnings.append((t, x))
        p._confirm = lambda chk: self.fail("確認の窓を出してはいけない")
        p._axis_safety_ok = lambda ask_unread=True: True
        p._range_ok = lambda: True
        d.show()
        d.cmb_send.setCurrentIndex(d.cmb_send.findData("focas"))
        d.regenerate()
        return d, p

    def press(self, d, p, until, secs=40):
        d.b_send.click()
        t0 = time.monotonic()
        while time.monotonic() - t0 < secs and not until():
            self.app.processEvents()
            time.sleep(0.01)

    def writes(self):
        return [c for c in self.client.calls if c in ("prog_write", "prog_delete")]

    def test_rth522_goes_to_the_end_with_readback(self):
        d, p = self.panel()
        self.assertIn("O", d.preview.toPlainText())
        self.press(d, p, lambda: p._result is not None)
        self.assertIsNotNone(p._result, p.txt_result.toPlainText() + str(p.warnings))
        self.assertTrue(p._result["ok"], p.txt_result.toPlainText())
        self.assertIn("送り終わりました", p.txt_result.toPlainText())

    def _refused(self, scenario, word):
        d, p = self.panel(scenario)
        self.press(d, p, lambda: p._result is not None or word in (p.txt_result.toPlainText() + p.lbl_estop.text()), 20)
        shown = p.txt_result.toPlainText() + p.lbl_estop.text() + str(p.warnings)
        self.assertIn(word, shown)
        self.assertIsNone(p._result)
        self.assertFalse(self.writes())

    def test_emergency_stop_is_refused_with_reason(self):
        self._refused({"status": {"emergency": 1}}, "非常停止")

    def test_running_is_refused_with_reason(self):
        self._refused({"status": {"run": 3}}, "運転中")

    def test_alarm_not_allowed_is_refused_with_reason(self):
        self._refused({"alarms": [[300, 10, 3, "APC ALARM: NEED REF RETURN"]]}, "DS0300")

    def test_not_connected_is_refused_with_reason(self):
        d, p = self.panel({"connect_fail_count": 99})
        self.press(d, p, lambda: p._result is not None or p.warnings, 8)
        from PySide6 import QtWidgets
        labels = " | ".join(l.text() for l in p.findChildren(QtWidgets.QLabel) if l.text())
        shown = p.txt_result.toPlainText() + p.lbl_estop.text() + str(p.warnings) + p.bar.format() + p.lbl_backup.text()
        self.assertTrue(p.warnings or "つなが" in labels or "接続" in labels, "理由が出ていない: " + shown)
        self.assertIsNone(p._result)
        self.assertFalse(self.writes())


if __name__ == "__main__":
    unittest.main()

    def _refused_then_cleared(self, scenario, word, clear):
        """止まった理由が出る → 理由をなくして押し直す → そのまま最後まで入る（機械の電源は切らない）。"""
        d, p = self.panel(scenario)
        self.press(d, p, lambda: p._result is not None or word in (p.txt_result.toPlainText() + p.lbl_estop.text()), 20)
        self.assertIsNone(p._result)
        self.assertIn(word, p.txt_result.toPlainText() + p.lbl_estop.text() + str(p.warnings))
        self.assertFalse(self.writes())
        clear(self.client.lib)
        p.warnings.clear()
        self.press(d, p, lambda: p._result is not None, 40)
        self.assertIsNotNone(p._result, p.txt_result.toPlainText() + str(p.warnings))
        self.assertTrue(p._result["ok"], p.txt_result.toPlainText())

    def test_emergency_stop_released_then_goes_on(self):
        self._refused_then_cleared({"status": {"emergency": 1}}, "非常停止", lambda lib: lib.scenario["status"].update(emergency=0))

    def test_running_stopped_then_goes_on(self):
        self._refused_then_cleared({"status": {"run": 3}}, "運転中", lambda lib: lib.scenario["status"].update(run=0))

    def test_alarm_cleared_then_goes_on(self):
        self._refused_then_cleared({"alarms": [[300, 10, 3, "APC ALARM: NEED REF RETURN"]]}, "DS0300", lambda lib: lib.scenario.update(alarms=[]))
