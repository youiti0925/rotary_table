# -*- coding: utf-8 -*-
"""波E: 各画面で、押せるはずの所（見えていて使えるボタン・選ぶ欄・チェック）が、本物の重なり順で押せるか（2026-12-25 ゆうさん
「『大きく開く』が触れなかった」）。窓の中の点を childAt で引いて、その物（かその中身）が返れば押せる。字7と字12・1280×672。"""
import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PySide6 import QtCore, QtWidgets                      # noqa: E402

KINDS = (QtWidgets.QAbstractButton, QtWidgets.QComboBox, QtWidgets.QAbstractSpinBox)


def covered(window):
    """見えていて使える押す物のうち、中心の点が別の物に覆われている物の名前の一覧。"""
    bad = []
    for w in window.findChildren(QtWidgets.QWidget):
        if not isinstance(w, KINDS) or not w.isVisibleTo(window) or not w.isEnabled():
            continue
        if w.width() < 4 or w.height() < 4:
            continue
        # スクロールの中は、見えている範囲に中心がある物だけ見る
        c = w.rect().center()
        gp = w.mapTo(window, c)
        if not window.rect().contains(gp):
            continue
        clipped = False
        p = w.parentWidget()
        while p is not None and p is not window:
            if not p.rect().contains(w.mapTo(p, c)):
                clipped = True
                break
            p = p.parentWidget()
        if clipped:
            continue
        hit = window.childAt(gp)
        ok = hit is w or (hit is not None and w.isAncestorOf(hit))
        if not ok:
            bad.append((type(w).__name__, w.objectName(), getattr(w, "text", lambda: "")() if hasattr(w, "text") else "",
                        type(hit).__name__ if hit else None, getattr(hit, "text", lambda: "")() if hit is not None and hasattr(hit, "text") else ""))
    return bad


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from nd287_app import settings as S
        import nd287_app.gui as G
        cls._tmp = tempfile.mkdtemp()
        cls._orig = S.settings_path, G.app_dir
        S.settings_path = lambda: Path(cls._tmp) / "settings.json"
        G.app_dir = lambda: Path(cls._tmp)
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    @classmethod
    def tearDownClass(cls):
        from nd287_app import settings as S
        import nd287_app.gui as G
        S.settings_path, G.app_dir = cls._orig
        import shutil
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def settings(self):
        from nd287_app.settings import DEFAULTS
        st = copy.deepcopy(DEFAULTS)
        st.update(focas_auto_find=False, save_root=str(Path(self._tmp) / "save"), bs_save_root="", webapp_sync_enabled=False,
                  focas_host="127.0.0.1", focas_backup_dir=str(Path(self._tmp) / "控え"))
        return st

    def look(self, make, name):
        import nd287_app.gui as G
        for pt in (7, 12):
            G.apply_font(self.app, pt)
            win = make()
            win.resize(1280, 672)
            win.show()
            for _ in range(40):
                self.app.processEvents()
            bad = covered(win)
            win.close()
            win.deleteLater()
            self.app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
            self.assertEqual(bad, [], f"{name} 字{pt}: 覆われて押せない物")


class TestDetector(Base):
    def test_detector_finds_a_covered_button(self):
        """調べる道具自体の確かめ: ボタンの上に別の物を重ねたら、見つかる。"""
        win = QtWidgets.QWidget()
        win.resize(300, 200)
        b = QtWidgets.QPushButton("大きく開く", win)
        b.setGeometry(20, 20, 120, 30)
        cover = QtWidgets.QFrame(win)
        cover.setGeometry(10, 10, 200, 60)
        cover.raise_()
        win.show()
        self.app.processEvents()
        self.assertTrue(covered(win))
        cover.lower()
        self.assertEqual(covered(win), [])
        win.close()


class TestClickable(Base):
    def test_main_window(self):
        import nd287_app.gui as G
        from nd287_app.nd287 import DummyDevice

        def make():
            w = G.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, self.settings())
            w.flow_timer.stop()
            return w
        self.look(make, "主画面")

    def test_program_dialog(self):
        import nd287_app.gui as G
        params = dict(rotary=True, include_division=True, include_repeat=True, wheel_pitch=10.0, wheel_start=0.0, wheel_end=360.0,
                      worm_pitch=5.0, worm_range=360.0, worm_start=0.0, blocks=[0.0, 90.0, 180.0, 270.0], repeats=7, machine="T1")
        self.look(lambda: G.ProgramDialog(None, self.settings(), dict(params)), "測定プログラムを作る窓")

    def test_focas_dialog_with_send_page(self):
        import nd287_app.gui as G
        from nd287_app.nd287 import DummyDevice
        keep = []

        def make():
            st = self.settings()
            w = G.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
            w.flow_timer.stop()
            keep.append(w)
            d = G.FocasDialog(w, st, auto=False)
            d._timer.setInterval(600000)
            return d
        self.look(make, "機械と直接つなぐ")


    def test_param_wizard_dialog_easy_and_full(self):
        import nd287_app.gui as G
        from nd287_app.nd287 import DummyDevice
        keep = []

        def make():
            st = self.settings()
            w = G.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
            w.flow_timer.stop()
            keep.append(w)
            d = G.ParamWizardDialog(w, st, model="RTV-223,SC", probe_machine=False, kind="セミ・モーター", kind_table=w.kind_table,
                                    normal=True, chosen_kind=w.chosen_kind(), which=w._which_for_wizard())
            return d
        self.look(make, "かんたん作成")


if __name__ == "__main__":
    unittest.main()
