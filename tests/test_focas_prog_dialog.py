# -*- coding: utf-8 -*-
"""FocasProgramSendDialog（測定プログラムを機械へ直接書く）と、ProgramDialog の送り方「機械へ直接（FOCAS）」。

偽物の機械だけ。実機にはつながない。画面サイズの試験は
tests/test_batch_build.TestDialogsFitOnSmallScreen.test_focas_program_send_dialog。
"""

import copy
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
REPO = HERE.parent

from fake_client import DirectClient               # noqa: E402

FOLDER = "//CNC_MEM/USER/PATH1/"


def nc(n):
    from nd287_app import fanuc
    return fanuc.nc_bytes(f"%\nO{n:04d}(TEST)\nG90\nM30\n%\n", fanuc.EOB_PUNCH)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from nd287_app import settings as S
        import nd287_app.gui as G
        cls._tmp = tempfile.mkdtemp()
        cls._orig_path, cls._orig_app_dir = S.settings_path, G.app_dir
        S.settings_path = lambda: Path(cls._tmp) / "settings.json"
        G.app_dir = lambda: Path(cls._tmp)

    @classmethod
    def tearDownClass(cls):
        import shutil
        from nd287_app import settings as S
        import nd287_app.gui as G
        S.settings_path, G.app_dir = cls._orig_path, cls._orig_app_dir
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def setUp(self):
        from PySide6 import QtWidgets
        from nd287_app.settings import DEFAULTS
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.work = Path(tempfile.mkdtemp(dir=self._tmp))
        self.settings = copy.deepcopy(DEFAULTS)
        self.settings.update(focas_host="127.0.0.1", focas_backup_dir=str(self.work / "控え"),
                             focas_prog_folder=FOLDER)
        self.dialogs = []

    def tearDown(self):
        for d in self.dialogs:
            d.close()
            d.deleteLater()
        self.app.processEvents()

    def dialog(self, data, scenario=None, answer=True):
        import nd287_app.gui as G
        from nd287_app import fanuc
        self.client = DirectClient(copy.deepcopy(scenario or {}))
        d = G.FocasProgramSendDialog(None, self.settings, data, fanuc.EOB_PUNCH,
                                     client_factory=lambda s: self.client)
        d._timer.setInterval(600000)
        d.warnings = []
        d._warn = lambda t, x: d.warnings.append((t, x))
        d.confirms = []

        def confirm(chk):
            d.confirms.append((d._confirm_text(chk), chk))
            return answer
        d._confirm = confirm
        d.show()
        self.dialogs.append(d)
        return d

    def wait(self, d, timeout=40):
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            self.app.processEvents()
            if not d._busy:
                self.app.processEvents()
                if not d._busy:
                    return
            time.sleep(0.01)
        self.fail("画面の処理が終わりません")

    def go(self, d):
        d.b_connect.click()
        self.wait(d)
        for _ in range(50):                      # つないだあとの控え（自動）
            self.app.processEvents()
            self.wait(d)
            if d._backup is not None:
                break
            time.sleep(0.01)


class TestDialog(Base):
    def test_creating_touches_no_machine(self):
        d = self.dialog(nc(555))
        for _ in range(5):
            self.app.processEvents()
        self.assertIsNone(d.client)
        self.assertEqual(self.client.calls, [])
        self.assertFalse(d.b_write.isEnabled())

    def test_connect_backup_confirm_write(self):
        d = self.dialog(nc(555))
        self.go(d)
        self.assertTrue(d.b_write.isEnabled(), d.lbl_backup.text())
        d.b_write.click()
        self.wait(d)
        self.wait(d)
        self.assertEqual(len(d.confirms), 1)
        text, chk = d.confirms[0]
        self.assertIn("O555", text)
        self.assertIn("ありません", text)
        self.assertIn(FOLDER + "O555", self.client.machine.programs)
        self.assertIn("読み戻しも一致", d.txt_result.toPlainText())
        self.assertIn("完全に一致", d.txt_result.toPlainText())

    def test_own_ds0300_on_written_axis_does_not_stop_program_send(self):
        """この回のパラメータ書込で 1815 を書いて出た X 軸の DS0300 は、プログラムを送る窓で止めない。ほかの軸・覚えていない時は今までどおり止める。"""
        from nd287_app import focas_ops
        al = {"alarms": [[100, 0, 0, "PARAMETER ENABLE SWITCH ON"], [300, 10, 1, "APC ALARM: NEED REF RETURN"]]}
        cid = "3C7B5D01-49C1F435-5E28C389-6592C486"
        focas_ops.OWN_APC.clear()
        d = self.dialog(nc(555), al)
        self.go(d)
        d.b_write.click()
        self.wait(d); self.wait(d)
        self.assertEqual(len(d.confirms), 0)                                    # 覚えていないので、止まる（今までどおり）
        focas_ops.remember_own_apc(cid, [{"no": 1815, "label": "A1"}], True)
        self.addCleanup(focas_ops.OWN_APC.clear)
        d2 = self.dialog(nc(555), al)
        self.go(d2)
        d2.b_write.click()
        self.wait(d2); self.wait(d2)
        self.assertEqual(len(d2.confirms), 1)                                   # X 軸(1)の DS0300 は止めない
        focas_ops.OWN_APC.clear()
        focas_ops.remember_own_apc(cid, [{"no": 1815, "label": "A2"}], True)     # Y 軸で書いた覚え → X 軸の DS0300 は許さない
        d3 = self.dialog(nc(555), al)
        self.go(d3)
        d3.b_write.click()
        self.wait(d3); self.wait(d3)
        self.assertEqual(len(d3.confirms), 0)

    def test_declined_writes_nothing(self):
        d = self.dialog(nc(555), answer=False)
        self.go(d)
        d.b_write.click()
        self.wait(d)
        self.assertEqual(len(d.confirms), 1)
        self.assertNotIn(FOLDER + "O555", self.client.machine.programs)
        self.assertEqual(self.client.lib.called("cnc_dwnstart4"), 0)
        self.assertIn("何も書いていません", d.txt_result.toPlainText())

    def test_same_number_is_shown_and_overwritten_only_after_approval(self):
        d = self.dialog(nc(901), answer=False)
        self.go(d)
        d.b_write.click()
        self.wait(d)
        text, chk = d.confirms[0]
        self.assertIn("上書き", text)
        self.assertTrue(chk["overwrite_needed"])
        self.assertEqual(self.client.lib.called("cnc_pdf_del"), 0)         # 断ったので消していない
        self.assertIn(FOLDER + "O901", self.client.machine.programs)
        d2 = self.dialog(nc(901), answer=True)
        self.go(d2)
        d2.b_write.click()
        self.wait(d2)
        self.wait(d2)
        self.assertEqual(self.client.lib.called("cnc_pdf_del"), 1)
        self.assertIn("入れ替えました", d2.txt_result.toPlainText())

    def test_running_machine_shows_red_band_and_cannot_write(self):
        d = self.dialog(nc(555), scenario={"status": {"run": 3}})
        d.b_connect.click()
        self.wait(d)
        self.assertTrue(d.lbl_estop.isVisible())
        self.assertIn("今は書けません", d.lbl_estop.text())
        self.assertIn("運転中", d.lbl_estop.text())
        self.assertFalse(d.b_write.isEnabled())
        self.assertEqual(self.client.lib.called("cnc_dwnstart4"), 0)

    def test_emergency_stop_band(self):
        d = self.dialog(nc(555), scenario={"status": {"emergency": 1}})
        d.b_connect.click()
        self.wait(d)
        self.assertIn("非常停止がかかっています", d.lbl_estop.text())
        self.assertFalse(d.b_write.isEnabled())

    def test_backup_starts_by_itself_after_the_emergency_stop_is_released(self):
        """非常停止のままつないだあと、解除したら、つなぎ直さなくても控えが始まる（会社PC 2026-11-25）。"""
        d = self.dialog(nc(555), scenario={"status": {"emergency": 1}})
        d.b_connect.click()
        self.wait(d)
        self.assertTrue(d.lbl_estop.isVisible())
        self.assertIsNone(d._backup)
        self.client.machine.status["emergency"] = 0
        d._poll()
        self.wait(d)
        for _ in range(100):
            self.app.processEvents()
            self.wait(d)
            if d._backup is not None:
                break
            time.sleep(0.01)
        self.assertIsNotNone(d._backup)
        self.assertFalse(d.lbl_estop.isVisible())

    def test_bad_program_text_disables_writing(self):
        d = self.dialog(b"G00 X0.\r\r")
        self.go(d)
        self.assertFalse(d.b_write.isEnabled())


class TestProgramDialogEntry(Base):
    def _dlg(self, settings=None):
        import nd287_app.gui as G
        d = G.ProgramDialog(None, settings if settings is not None else self.settings, {})
        self.dialogs.append(d)
        return d

    def test_connect_band_is_inside_the_window(self):
        """2026-12-25 ゆうさん「制御装置につなぐ所がこの画面に無い」: FOCAS のときは、つなぐ帯が窓の中に最初からある。"""
        d = self._dlg()
        self.assertGreaterEqual(d.cmb_send.findData("folder"), 0)     # 既存の送り方は残る
        self.assertEqual(d.cmb_send.findData("ftp"), -1)              # FTP は隠したまま
        d.show()
        d.cmb_send.setCurrentIndex(d.cmb_send.findData("focas"))
        self.assertTrue(d.focas_scroll.isVisible())
        p = d.focas_panel
        self.assertTrue(p.e_host.isVisible() and p.b_connect.isVisible() and p.lbl_state.isVisible())
        self.assertEqual(d.b_send.text(), "制御装置へ送る")
        self.assertFalse(p.b_write.isVisible())                        # 窓下の「送る」と同じ働きなので二重にしない
        d.cmb_send.setCurrentIndex(d.cmb_send.findData("folder"))
        self.assertFalse(d.focas_scroll.isVisible())

    def test_send_hands_nc_bytes_to_panel_and_connects(self):
        from nd287_app import fanuc
        d = self._dlg()
        calls = []
        d.focas_panel.connect_machine = lambda: calls.append("connect")
        d.cmb_send.setCurrentIndex(d.cmb_send.findData("focas"))
        d.regenerate()
        d.do_send()
        self.assertEqual(d.focas_panel._nc, fanuc.nc_bytes(d.preview.toPlainText(), d._eob()))
        self.assertEqual(calls, ["connect"])                           # つながっていなければ、まずつなぐ
        self.assertTrue(d.focas_panel._check_after_backup)             # 控えが済んだら続けて確認へ（二度押させない）

    def test_empty_folder_defaults_to_focas_box(self):
        d = self._dlg(dict(self.settings, nc_send_method="folder", nc_send_folder=""))
        self.assertEqual(d.cmb_send.currentData(), "focas")

    def test_differs_is_not_overwritten_unless_ticked(self):
        d = self._dlg()
        d.show()
        d.cmb_send.setCurrentIndex(d.cmb_send.findData("focas"))
        d._on_inspected({7900: "differs", 7910: "new"})
        self.assertTrue(d.c_replace.isVisible())
        self.assertEqual(d.focas_panel._overwrite_fn(), ())            # 印が無ければ入れ替えない
        d.c_replace.setChecked(True)
        self.assertEqual(list(d.focas_panel._overwrite_fn()), [7900])
        d._on_inspected({7900: "same"})
        self.assertFalse(d.c_replace.isVisible())

    def test_one_press_creates_connects_backs_up_and_sends(self):
        """「制御装置へ送る」1回で 作る→つなぐ→控え→送る→読み戻し（確認の窓なし）。偽の機械で最初から最後まで。"""
        import nd287_app.gui as G
        from fake_client import DirectClient
        self.client = DirectClient({})
        params = dict(rotary=True, include_division=True, include_repeat=False, wheel_pitch=90.0,
                      wheel_start=0.0, wheel_end=360.0, worm_pitch=1.0, worm_range=2.0, worm_start=0.0,
                      blocks=[], repeats=1, machine="T1")
        d = G.ProgramDialog(None, self.settings, params)
        self.dialogs.append(d)
        p = d.focas_panel
        p._client_factory = lambda s: self.client
        p._auto = False                      # 試験では LAN を探さない
        p._timer.setInterval(600000)
        p.warnings = []
        p._warn = lambda t, x: p.warnings.append((t, x))
        p._confirm = lambda chk: self.fail("確認の窓を出してはいけない")
        asked = []                           # 安全の止め（範囲 1320/1321・測らない軸）は残してある。窓は出さず、聞かれたことだけ数える
        p._range_ok = lambda: asked.append("range") or True
        p._axis_safety_ok = lambda ask_unread=True: asked.append("axis") or True
        d.show()
        d.cmb_send.setCurrentIndex(d.cmb_send.findData("focas"))
        d.regenerate()
        self.assertIn("O", d.preview.toPlainText())
        d.b_send.click()
        t0 = time.monotonic()
        while time.monotonic() - t0 < 40 and p._result is None:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertIsNotNone(p._result, p.txt_result.toPlainText() + str(p.warnings))
        self.assertTrue(p._result["ok"], p.txt_result.toPlainText())
        self.assertIn("送り終わりました", p.txt_result.toPlainText())
        self.assertIn("axis", asked)         # 安全の止めは通っている

    def test_axis_safety_stop_blocks_the_one_press(self):
        """測らない軸が取り外されていない時の安全の窓で「やめる」なら、機械には何も書かない。"""
        import nd287_app.gui as G
        from fake_client import DirectClient
        self.client = DirectClient({})
        params = dict(rotary=True, include_division=True, include_repeat=False, wheel_pitch=90.0,
                      wheel_start=0.0, wheel_end=360.0, worm_pitch=1.0, worm_range=2.0, worm_start=0.0,
                      blocks=[], repeats=1, machine="T1")
        d = G.ProgramDialog(None, self.settings, params)
        self.dialogs.append(d)
        p = d.focas_panel
        p._client_factory = lambda s: self.client
        p._auto = False
        p._timer.setInterval(600000)
        p._axis_safety_ok = lambda ask_unread=True: False       # 窓で「やめる」
        p._range_ok = lambda: True
        d.show()
        d.cmb_send.setCurrentIndex(d.cmb_send.findData("focas"))
        d.regenerate()
        d.b_send.click()
        t0 = time.monotonic()
        while time.monotonic() - t0 < 40 and "やめました" not in p.txt_result.toPlainText():
            self.app.processEvents()
            time.sleep(0.01)
        self.assertIn("やめました", p.txt_result.toPlainText())
        self.assertIsNone(p._result)
        self.assertFalse([c for c in self.client.calls if c in ("prog_write", "prog_delete")])

    def test_send_now_never_writes_by_itself(self):
        """つながっていて控えも済んでいても、send_now は確認の窓の手前（読むだけの点検）までしか進めない。"""
        d = self._dlg()
        d.show()
        d.cmb_send.setCurrentIndex(d.cmb_send.findData("focas"))
        p = d.focas_panel
        started = []
        p.start_check = lambda: started.append(1)
        p._connected = True
        p._backup = ("x", {"complete": True})
        p._programs = [{"number": 7900}]
        p._refresh_enabled()
        p.lbl_estop.setVisible(True)                                   # 非常停止など: 進まない
        p.send_now()
        self.assertEqual(started, [])


class TestJobsDoNotCrossWires(Base):
    def test_quiet_job_result_does_not_go_to_next_job(self):
        """裏の読み取りの最中に「送る」等を始めても、前の仕事の結果が今の仕事の受け取り口に渡らない。"""
        import threading
        d = self.dialog(nc(1))
        gate = threading.Event()
        got = []
        d._run(lambda *a: (gate.wait(5) and "quiet-result"), lambda r: got.append(("quiet", r)), quiet=True)
        later = []
        self.assertFalse(d._run(lambda *a: "real", lambda r: later.append(r)))   # 待ち直しになる（直接は始めない）
        gate.set()
        t0 = time.monotonic()
        while time.monotonic() - t0 < 10 and not later:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertEqual(got, [("quiet", "quiet-result")])
        self.assertEqual(later, ["real"])


if __name__ == "__main__":
    unittest.main()
