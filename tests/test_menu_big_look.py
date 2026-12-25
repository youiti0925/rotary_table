# -*- coding: utf-8 -*-
"""字12ptの主画面で、上の帯の「その他 ▾」のメニューが黒地にならないこと（2026-12-25 別PCの写真）。
窓の規則「QToolBar#topBar QWidget は透明」がアプリ全体のメニューの規則に勝って、地が塗られなかった。"""
import copy, os, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtWidgets
from nd287_app import settings as S, nd287
S.settings_path = lambda: Path(tempfile.mkdtemp()) / "settings.json"
from nd287_app import gui as G
from nd287_app.settings import DEFAULTS


class MenuBigLook(unittest.TestCase):
    def test_tools_menu_is_light_at_12pt(self):
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        G.apply_font(app, 12); G.apply_theme(app, "ネイビー・コーポレート")
        st = copy.deepcopy(DEFAULTS)
        st.update(focas_auto_find=False, webapp_sync_enabled=False, ui_font_pt=12)
        w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        w.flow_timer.stop(); w.resize(1280, 800); w.show()
        for _ in range(5):
            app.processEvents()
        m = w.b_tools.menu()
        m.popup(w.b_tools.mapToGlobal(QtCore.QPoint(0, 30))); app.processEvents()
        img = m.grab().toImage()
        px = img.pixelColor(img.width() - 6, img.height() // 2)
        self.assertGreater(px.lightness(), 200, "メニューの地が暗い: " + px.name())
        m.close(); w.close()


if __name__ == "__main__":
    unittest.main()
