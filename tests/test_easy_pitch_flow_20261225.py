# -*- coding: utf-8 -*-
"""はじめてモード（つなぐ道）の「補正を機械に入れて測り直す」を、偽の機械で最初から最後まで通す。実機・会社PC・共有には触らない。2026-12-25
測る → 補正を計算（機械の今の補正を読む）→ 入れる（控え→書く→読み戻し）→ 電源入れ直しのあと自動で確かめる → 測り直し → 前と後を並べる。"""
import copy
import math
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6 import QtWidgets                                                # noqa: E402

from nd287_app import focas_ops as O, pcorr, pitch_apply as PA               # noqa: E402
from nd287_app import easy_pitch_ui as UI                                    # noqa: E402
from nd287_app.settings import DEFAULTS                                      # noqa: E402
from fake_client import DirectClient                                         # noqa: E402
from test_pitch_apply_20261225 import add_param, PWE                         # noqa: E402

AX, UNIT = 4, 0.001
ANGLES = [float(a) for a in range(0, 361, 10)]


def setUpModule():
    O.set_estop_mode("released_only")


def tearDownModule():
    O.set_estop_mode("estop_only")


def wait(app, cond, secs=15):
    t0 = time.time()
    while time.time() - t0 < secs:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


class TestFlow(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self._tmp = tempfile.TemporaryDirectory()
        self.settings = copy.deepcopy(DEFAULTS)
        self.settings["focas_backup_dir"] = self._tmp.name
        self.base = DirectClient({"alarms": [PWE]}).connect()
        for no in PA.CFG_NOS:
            add_param(self.base.machine, no, 7 if no in (3624, 3625) else 6, {})
        self.m = self.base.machine
        self.raw = [30 * math.sin(math.radians(a) * 2) for a in ANGLES]

    def tearDown(self):
        self._tmp.cleanup()

    def measure(self, applied):
        cw = [a + (r + applied(a) * UNIT * 3600) / 3600.0 for a, r in zip(ANGLES, self.raw)]
        ccw = [x + 12 / 3600.0 for x in cw]
        return {"wheel_cw": (list(ANGLES), cw), "wheel_ccw": (list(ANGLES), ccw)}

    def env(self, data, **kw):
        lib = self.base.lib
        return dict(settings=self.settings, factory=lambda st: DirectClient(lib=lib), host="192.168.1.1", port=8193, unit="23",
                    axis=AX, rotary=True, data=data, interval=10.0, unit_deg=UNIT, **kw)

    def test_whole_flow(self):
        before = self.measure(lambda a: 0)
        got = {}
        d = UI.PitchDialog(None, self.env(before, remeasure=lambda b, p: got.update(before=b, plan=p)))
        self.assertTrue(wait(self.app, lambda: d.plan is not None), d.lb_plan.text() + d.lb_why.text())
        self.assertTrue(d.plan["ok"], d.plan["reasons"])
        self.assertTrue(d.b_write.isEnabled())
        self.assertEqual(self.m.pitch_writes, [])                    # 押すまでは1バイトも書かない
        self.assertIn("まだ書いていません", d.lb_msg.text())
        d.b_write.click()
        self.assertTrue(wait(self.app, lambda: d.written), d.lb_msg.text())
        self.assertGreater(len(self.m.pitch_writes), 1)              # 試し書き（同じ値）と本番
        self.assertTrue(d.b_undo.isEnabled())
        self.assertIn("電源を入れ直し", d.lb_msg.text())
        self.assertIn("原点復帰", d.lb_msg.text())
        self.assertTrue(list(Path(d.bk["folder"]).glob("ピッチ誤差補正.DAT")))     # 補正点の控えも取っている
        d._poll()                                                    # 電源を入れ直したあと、機械を読んで自動で確かめる
        self.assertTrue(wait(self.app, lambda: d.b_again.isEnabled()), d.lb_msg.text())
        self.assertIn("原点復帰も済んでいます", d.lb_msg.text())
        d.b_again.click()
        self.assertIn("before", got)
        # 測り直す: 機械に入った補正をかけた状態
        cur = dict(zip(*[[round(x, 6) for x in c] for c in PA.old_curve(PA.read_state(DirectClient(lib=self.base.lib).connect(), AX, rotary=True))]))
        after = self.measure(lambda a: cur[round(a % 360, 6)])
        res = UI.compare(got["before"], after, limit=20.0)
        self.assertGreater(res["rows"]["wheel_cw"]["before"], 40)
        self.assertLess(res["rows"]["wheel_cw"]["after"], 8)
        self.assertFalse(res["rows"]["wheel_ccw"]["ok"] is None)
        cd = UI.CompareDialog(None, dict(settings=self.settings, before=got["before"], after=after, limit=20.0, tilt=False))
        self.assertIn("CW", cd.findChildren(QtWidgets.QLabel)[1].text())
        self.assertIn("20″ 以内", cd.findChildren(QtWidgets.QLabel)[1].text())

    def test_origin_not_done_waits(self):
        d = UI.PitchDialog(None, self.env(self.measure(lambda a: 0), remeasure=lambda b, p: None))
        wait(self.app, lambda: d.plan is not None)
        d.b_write.click()
        wait(self.app, lambda: d.written)
        self.m.alarms.append((300, 10, AX, "REFERENCE RETURN REQUIRED"))        # DS0300（原点復帰が要る）
        d._poll()
        wait(self.app, lambda: "原点復帰が要ります" in d.lb_msg.text())
        self.assertFalse(d.b_again.isEnabled())
        self.m.alarms.pop()
        d._poll()
        self.assertTrue(wait(self.app, lambda: d.b_again.isEnabled()), d.lb_msg.text())

    def test_undo_button_restores(self):
        d = UI.PitchDialog(None, self.env(self.measure(lambda a: 0), remeasure=lambda b, p: None))
        wait(self.app, lambda: d.plan is not None)
        d.b_write.click()
        wait(self.app, lambda: d.written)
        self.assertTrue(any(self.m.pitch_data))
        d.b_undo.click()
        self.assertTrue(wait(self.app, lambda: "書く前の補正に戻しました" in d.lb_msg.text()), d.lb_msg.text())
        self.assertEqual(self.m.pitch_data, [0] * len(self.m.pitch_data))

    def test_blocked_machine_writes_nothing_and_says_why(self):
        self.base.lib.sc["no_pitch_option"] = True
        d = UI.PitchDialog(None, self.env(self.measure(lambda a: 0), remeasure=lambda b, p: None))
        wait(self.app, lambda: bool(d.lb_why.text()))
        self.assertIn("オプション", d.lb_why.text())
        self.assertFalse(d.b_write.isEnabled())
        self.assertEqual(self.m.pitch_writes, [])
        self.assertEqual(self.m.writes, [])


if __name__ == "__main__":
    unittest.main()


class TestFinishButton(unittest.TestCase):
    """結果の頁（おつかれさまでした）に、つなぐ道だけ「補正を機械に入れて測り直す」が出て、窓へ正しい軸・結果が渡る。"""

    @classmethod
    def setUpClass(cls):
        import tempfile
        from nd287_app import gui as G, nd287, settings as S
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.tmp = Path(tempfile.mkdtemp())
        cls.patches = [mock.patch.object(S, "settings_path", lambda: cls.tmp / "settings.json"),
                       mock.patch.object(nd287.time, "sleep", lambda s: None), mock.patch.object(G, "save_settings")]
        for p in cls.patches:
            p.start()
        st = copy.deepcopy(S.DEFAULTS)
        st.update(focas_auto_find=False, save_root=str(cls.tmp / "s"), bs_save_root=str(cls.tmp / "b"),
                  webapp_sync_enabled=False, result_tips_csv=str(cls.tmp / "t.csv"))
        cls.w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        cls.w.load_carto([str(p) for p in sorted((Path(__file__).parent / "fixtures" / "carto").glob("RT-283*.rta"))])

    @classmethod
    def tearDownClass(cls):
        cls.w.close()
        for p in cls.patches:
            p.stop()

    def dialog(self, **ctx):
        from nd287_app import easy_mode

        from test_easy_mode import FakePoller
        from nd287_app import easy_flow

        class Poller(FakePoller):
            def host(self): return "192.168.1.1"
        poller = Poller(easy_flow.machine_state({"values": {"aut": 1, "run": 0, "emergency": 0, "alarm": 0}}, [], online=True))
        dlg = easy_mode.EasyModeDialog(self.w, poller)
        dlg._lan_run = lambda script, timeout=20: "[]"
        dlg.photo_base = __import__("tempfile").mkdtemp()
        dlg.show()
        dlg._start_flow("measure")
        self.app.processEvents()
        dlg.ctx.update(ctx)
        dlg._enter(easy_mode.INDEX["finish"])
        self.app.processEvents()
        return dlg

    def texts(self, dlg):
        return [b.text() for b in dlg.findChildren(QtWidgets.QPushButton)]

    def test_button_only_on_connect_path(self):
        d1 = self.dialog(skip_machine=False, drive_unit=False, axes=[("傾斜", "B")])
        self.assertTrue(any("ピッチエラー補正を機械に入れて" in t for t in self.texts(d1)), self.texts(d1))
        self.assertNotIn("補正の前と後を並べて見る…", self.texts(d1))
        d2 = self.dialog(skip_machine=True, drive_unit=False, axes=[("傾斜", "B")])
        self.assertFalse(any("ピッチエラー補正を機械に入れて" in t for t in self.texts(d2)))
        self.assertTrue(any("客先に渡すピッチ補正表" in t for t in self.texts(d2)))            # つながない道は今までどおり（印刷のみ）

    def test_open_passes_axis_data_and_compare_button_appears(self):
        d = self.dialog(skip_machine=False, drive_unit=False, axes=[("回転", "A"), ("傾斜", "B")])
        seen = {}

        class Fake(QtWidgets.QDialog):
            def __init__(self, parent, env):
                super().__init__(parent)
                seen.update(env)
        with mock.patch("nd287_app.easy_pitch_ui.PitchDialog", Fake):
            d._pitch_open()
        self.assertEqual(seen["axis"], 5)                       # B 軸 = 5番目
        self.assertFalse(seen["rotary"])
        self.assertTrue(seen["data"]["wheel_cw"][0])
        self.assertEqual(seen["host"], "192.168.1.1")
        seen["remeasure"](seen["data"], None)                   # 測り直しへ進む（前の結果を覚える）
        self.assertIsNotNone(d.ctx["pitch_before"])
        d._enter(__import__("nd287_app.easy_mode", fromlist=["INDEX"]).INDEX["finish"])
        self.assertIn("補正の前と後を並べて見る…", self.texts(d))


class TestFit(unittest.TestCase):
    """新しい窓は 1366x768 と 1024x768 に収まる（文字 7〜22pt。CLAUDE.md の決まり）。"""
    SCREENS = ((1366, 730), (1024, 730))

    def test_dialogs_fit(self):
        import tempfile
        from PySide6 import QtCore
        from nd287_app import themes
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        raw = [30 * math.sin(math.radians(a) * 2) for a in ANGLES]
        data = {"wheel_cw": (ANGLES, [a + r / 3600 for a, r in zip(ANGLES, raw)]),
                "wheel_ccw": (ANGLES, [a + (r + 12) / 3600 for a, r in zip(ANGLES, raw)])}
        bad = []
        for pt in (7, 12, 16, 22):
            themes.apply_font(app, pt)
            themes.apply_theme(app, themes.DEFAULT_THEME)
            env = dict(settings=copy.deepcopy(DEFAULTS), factory=lambda st: None, host="x", port=1, unit="", axis=4, rotary=True,
                       data=data, interval=10.0, unit_deg=UNIT, before=data, after=data, limit=20.0, tilt=False)
            for make in (lambda: UI.PitchDialog(None, env), lambda: UI.CompareDialog(None, env)):
                try:
                    dlg = make()
                except Exception as e:                       # 窓を作れない（機械を読む糸が factory=None で失敗する）のは窓の大きさと無関係
                    bad.append(f"{pt}pt 作れません {e}")
                    continue
                dlg.show()
                app.processEvents()
                m = dlg.minimumSizeHint()
                if any(m.width() > w or m.height() > h for (w, h) in self.SCREENS):
                    bad.append(f"{type(dlg).__name__} {pt}pt {m.width()}x{m.height()}")
                dlg.close()
                dlg.deleteLater()
                app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        themes.apply_font(app, 7)
        self.assertEqual(bad, [])
