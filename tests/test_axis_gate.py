# -*- coding: utf-8 -*-
"""2軸テーブル: 測らない軸が有効のままなら測定を始めない（2026-12-05 利用者）。"""
import copy
import os
import shutil
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

from nd287_app import axis_gate as AG  # noqa: E402
from nd287_app import easy_mode, gui  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class TestGate(unittest.TestCase):
    def test_unknown_when_not_read(self):
        self.assertEqual(AG.gate(["X", "A", "C"], None)["state"], AG.UNKNOWN)
        self.assertEqual(AG.gate(None, [])["state"], AG.UNKNOWN)

    def test_used_axis_known(self):
        g = AG.gate(["X", "Y", "Z", "A", "C"], ["X", "Y", "Z"], used=["A"])
        self.assertEqual((g["state"], g["left"]), (AG.LEFT_ON, ["C"]))
        g = AG.gate(["X", "Y", "Z", "A", "C"], ["X", "Y", "Z", "C"], used=["A"])
        self.assertEqual(g["state"], AG.OK)

    def test_used_axis_unknown_two_enabled_is_both_on(self):
        self.assertEqual(AG.gate(["A", "C"], [])["state"], AG.LEFT_ON)
        self.assertEqual(AG.gate(["A", "C"], ["C"])["state"], AG.OK)

    def test_check_label(self):
        self.assertIn("有効のまま", AG.check_label({"state": AG.LEFT_ON}))
        self.assertIn("目で", AG.check_label({"state": AG.UNKNOWN}))

    def test_dialog_go_needs_ok_or_check(self):
        d = AG.AxisGateDialog(None, AG.gate(["A", "C"], []))
        self.assertFalse(d.b_go.isEnabled())
        d.chk.setChecked(True)
        self.assertTrue(d.b_go.isEnabled())
        d._got(AG.gate(["A", "C"], ["C"]))           # 取り外した → 押せる・チェックは消える
        self.assertTrue(d.b_go.isEnabled())
        self.assertFalse(d.chk.isChecked())
        d._go()
        self.assertFalse(d.override)
        d.deleteLater()


class TestMainWindowGate(unittest.TestCase):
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
        self.w.mode_combo.setCurrentText("傾斜分割")

    def tearDown(self):
        self.w.flow_timer.stop()
        self.w.close()
        self.w.deleteLater()

    def test_banner_shown_for_two_axis(self):
        self.assertFalse(self.w.axis_box.isHidden())
        self.w.mode_combo.setCurrentText("回転分割")
        self.w.e_model.setText("")
        self.assertTrue(self.w.axis_box.isHidden())

    def test_auto_read_after_connection_replaces_the_red_warning(self):
        """2026-12-21 18号機: つないだ直後、機械を読む前から「測らない軸を外してください」が赤く出ていた。
        機械が見えていれば、読んでいる旨を灰色で出し、読めたらその結果（Z だけ有効なら緑）を出す。見えない・駆動装置は赤のまま。"""
        import time
        w = self.w
        w.show()
        QtWidgets.QApplication.processEvents()
        w.e_model.setText("RT-283,F")
        w._sync_axis_caution(reset=True)
        self.assertIn("#b91c1c", w.lbl_axis_caution.styleSheet())        # 機械が見えない: 目で確かめる（赤）
        w._focas_watch_host = "192.168.1.1"
        w._axis_reader = lambda: AG.gate(["Z"], ["Z"])
        w._sync_axis_caution(reset=True)
        self.assertNotIn("#b91c1c", w.lbl_axis_caution.styleSheet())
        self.assertIn("読んで", w.lbl_axis_caution.text())
        w._axis_autoread()
        deadline = time.monotonic() + 3
        while w._axis_auto_busy and time.monotonic() < deadline:
            QtWidgets.QApplication.processEvents()
            time.sleep(0.02)
        QtWidgets.QApplication.processEvents()
        self.assertIn("取り外されています", w.lbl_axis_caution.text())
        self.assertIn("#166534", w.lbl_axis_caution.styleSheet())
        # 取込中・はじめてモードを開いている間は読みに行かない
        w._axis_shown = None
        w._axis_auto_busy = False
        w._easy_dlg = object()
        w._axis_autoread()
        self.assertFalse(w._axis_auto_busy)
        w._easy_dlg = None

    def test_two_axis_without_tilt_registration(self):
        """2026-12-08: 傾斜の登録が無い型式を回転分割にしても、製品が傾斜と回転の2つなら赤い帯を出す。"""
        from unittest import mock
        w = self.w
        w.e_model.setText("TWA-999")
        w.mode_combo.setCurrentText("回転分割")
        self.assertFalse(w.is_two_axis())
        self.assertTrue(w.note_two_axis("TWA-999", ["傾斜", "回転"]))
        self.assertTrue(w.is_two_axis())
        self.assertFalse(w.axis_box.isHidden())
        self.assertFalse(w.note_two_axis("RNA-250", ["回転"]))       # 回転だけの製品は覚えない
        w.e_model.setText("RNA-250")
        self.assertFalse(w.is_two_axis())
        # 種類別の表に傾斜の行がある
        w.kind_table = {"rotary": [], "tilt": [{"型式": "TWB-100", "測定の種類": ""}], "plan": [], "problems": []}
        with mock.patch("nd287_app.kind_conditions.norm_model", side_effect=lambda x: str(x).strip().upper()):
            w.e_model.setText("TWB-100")
            self.assertTrue(w.is_two_axis())
        # 型式の標準に傾斜と回転の両方のファイル
        with mock.patch("nd287_app.model_standard.lookup", return_value={"傾斜のファイル": "T1.prm", "回転のファイル": "R1.prm"}):
            w.e_model.setText("TWC-200")
            self.assertTrue(w.is_two_axis())

    def test_dummy_skips(self):
        self.assertFalse(self.w.axis_gate_needed())
        self.assertTrue(self.w._axis_gate_ok())

    def test_both_on_blocks(self):
        self.w._axis_reader = lambda: AG.gate(["A", "C"], [])
        with mock.patch.object(AG.AxisGateDialog, "exec", return_value=QtWidgets.QDialog.Rejected) as ex:
            self.assertFalse(self.w._axis_gate_ok())
        ex.assert_called_once()
        self.assertIn("有効のまま", self.w.lbl_axis_caution.text())

    def test_detached_passes_without_dialog(self):
        self.w._axis_reader = lambda: AG.gate(["A", "C"], ["C"])
        with mock.patch.object(AG.AxisGateDialog, "exec") as ex:
            self.assertTrue(self.w._axis_gate_ok())
        ex.assert_not_called()

    def test_checkbox_lets_through(self):
        self.w._axis_reader = lambda: AG.gate(["A", "C"], [])
        self.w.chk_axis_both.setChecked(True)
        with mock.patch.object(AG.AxisGateDialog, "exec") as ex:
            self.assertTrue(self.w._axis_gate_ok())
        ex.assert_not_called()

    def test_easy_mode_checked_once(self):
        self.w._axis_reader = lambda: AG.gate(["A", "C"], [])
        self.w._axis_gate_pass_once = True
        self.assertTrue(self.w._axis_gate_ok())
        self.assertFalse(self.w._axis_gate_pass_once)

    def test_start_blocked(self):
        self.w._axis_reader = lambda: AG.gate(["A", "C"], [])
        self.w.missing_required_fields = lambda: []
        self.w._confirm_tilt_range = lambda: True
        with mock.patch.object(AG.AxisGateDialog, "exec", return_value=QtWidgets.QDialog.Rejected):
            self.w.start()
        self.assertIsNone(self.w.seq)
        self.assertIn("取込を始めませんでし", self.w.statusBar().currentMessage())


class _Poller:
    def __init__(self, names, detached, online=True):
        self.names, self.detached, self.online = names, detached, online

    def state(self):
        return {"online": self.online, "detached": self.detached}

    def axis_names(self):
        return self.names


class TestEasyModeGate(unittest.TestCase):
    def fake(self, axes, tilt, poller):
        host = types.SimpleNamespace(is_tilt=lambda: tilt, axis_gate_needed=lambda: True)
        f = types.SimpleNamespace(ctx={"axes": axes}, host=host, poller=poller, _notice="", _render=lambda: None,
                                  _hctx=lambda: {})
        for n in ("_axis_gate_need", "_axis_gate_used", "_axis_gate_state", "_axis_gate_ok"):
            setattr(f, n, types.MethodType(getattr(easy_mode.EasyModeDialog, n), f))
        return f

    def test_used_axis_from_kind(self):
        axes = [("回転", "C"), ("傾斜", "A")]
        self.assertEqual(self.fake(axes, True, None)._axis_gate_used(), ["A"])
        self.assertEqual(self.fake(axes, False, None)._axis_gate_used(), ["C"])
        self.assertEqual(self.fake([], True, None)._axis_gate_used(), [])

    def test_left_on_shows_dialog_and_stops(self):
        f = self.fake([("回転", "C"), ("傾斜", "A")], True, _Poller(["X", "A", "C"], ["X"]))
        with mock.patch.object(AG, "AxisGateDialog") as D:
            D.return_value.exec.return_value = QtWidgets.QDialog.Rejected
            self.assertFalse(f._axis_gate_ok())
        D.assert_called_once()
        self.assertEqual(D.call_args[0][1]["left"], ["C"])
        self.assertIn("取り外して", f._notice)

    def test_detached_passes_and_tells_main(self):
        f = self.fake([("回転", "C"), ("傾斜", "A")], True, _Poller(["X", "A", "C"], ["X", "C"]))
        with mock.patch.object(AG.AxisGateDialog, "exec") as ex:
            self.assertTrue(f._axis_gate_ok())
        ex.assert_not_called()
        self.assertTrue(f.host._axis_gate_pass_once)

    def test_other_axis(self):
        f = self.fake([("回転", "C"), ("傾斜", "A")], True, None)
        f._axis_gate_other = types.MethodType(easy_mode.EasyModeDialog._axis_gate_other, f)
        self.assertEqual(f._axis_gate_other(), ["C"])
        f.host.axis_gate_needed = lambda: False                 # 練習用（にせ物の表示器）でも、案内は同じに出す
        self.assertEqual(f._axis_gate_other(), ["C"])
        f.ctx["axes"] = [("回転", "C")]                          # 1軸: 出さない
        self.assertEqual(f._axis_gate_other(), [])

    def test_offline_is_unknown(self):
        f = self.fake([("傾斜", "A")], True, _Poller(None, None, online=False))
        self.assertEqual(f._axis_gate_state()["state"], AG.UNKNOWN)


class TestAxisOffStep(unittest.TestCase):
    """はじめてモード: 起動の前に「測らない軸を取り外しにする」手順（2軸のときだけ）。"""
    def st(self, det):
        from nd287_app import easy_flow
        return easy_flow.machine_state({"values": {"aut": 1, "run": 0, "emergency": 0, "alarm": 0}}, [], online=True, detached=det)

    def test_step_is_before_start(self):
        from nd287_app import easy_flow
        self.assertEqual(easy_flow.INDEX["axis_off"] + 1, easy_flow.INDEX["start1"])

    def test_needed_only_with_other_axis(self):
        from nd287_app import easy_flow
        self.assertFalse(easy_flow.needed("axis_off", self.st(["X"]), {}))
        self.assertTrue(easy_flow.needed("axis_off", self.st(["X"]), {"axis_other": ["C"]}))
        self.assertFalse(easy_flow.needed("axis_off", self.st(["X", "C"]), {"axis_other": ["C"]}))   # もう取り外してある

    def test_done_follows_machine(self):
        from nd287_app import easy_flow
        c = {"axis_other": ["C"]}
        self.assertFalse(easy_flow.done_now("axis_off", self.st(["X"]), c, {}))
        self.assertTrue(easy_flow.done_now("axis_off", self.st(["X", "C"]), c, {}))
        self.assertFalse(easy_flow.done_now("axis_off", self.st(None), c, {}))       # 読めない: 人が押す
        self.assertFalse(easy_flow.can_detect("other_off", self.st(None)))
        self.assertTrue(easy_flow.can_detect("other_off", self.st(["X"])))

    def test_art_shows_switch_to_flip(self):
        from nd287_app import easy_art
        svg = easy_art.axis_detach("A", False, 0.0, on_side="下", off="C")
        self.assertIn("「C軸」を、上へ倒す（取り外し）", svg)
        self.assertIn("測る A軸 は、有効のまま", svg)


if __name__ == "__main__":
    unittest.main()
