"""主画面・はじめてモードの自動の末尾: 傾斜は セミ=TY・フル=CTY（2026-12-18 ゆうさん。CARTO の窓と同じ）。回転は今までどおり。"""
import copy, os, tempfile, unittest
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets, QtCore
from nd287_app import gui as G, nd287, serial_suffix as SS
from nd287_app.settings import DEFAULTS

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

# (傾斜か, 種類, モーター, クランプ) -> 末尾
WANT = {
    (False, "セミ・モーター", "normal", False): "", (False, "セミ・モーター", "normal", True): "G",
    (False, "セミ・駆動装置", "driver", False): "K", (False, "セミ・駆動装置", "driver", True): "KG",
    (False, "フル・スケール付き", "normal", False): "C", (False, "フル・スケール付き", "normal", True): "GC",
    (False, "フル・スケール付き", "driver", False): "KC", (False, "フル・スケール付き", "driver", True): "KGC",
    (True, "セミ・モーター", "normal", False): "TY", (True, "セミ・モーター", "normal", True): "GTY",
    (True, "セミ・駆動装置", "driver", False): "KTY", (True, "セミ・駆動装置", "driver", True): "KG",   # 表で KG の完組は斜線
    (True, "フル・スケール付き", "normal", False): "CTY", (True, "フル・スケール付き", "normal", True): "GCTY",
    (True, "フル・スケール付き", "driver", False): "KCTY", (True, "フル・スケール付き", "driver", True): "KGC",
}


class TestSuffixTilt(unittest.TestCase):
    def test_auto_suffix_all_combinations(self):
        tmp = Path(tempfile.mkdtemp())
        st = copy.deepcopy(DEFAULTS)
        st.update(focas_auto_find=False, save_root=str(tmp), bs_save_root=str(tmp), webapp_sync_enabled=False)
        w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        w.flow_timer.stop()
        try:
            for (tilt, kind, motor, clamp), want in WANT.items():
                w.is_tilt = (lambda t=tilt: t)
                w.settings["fanuc_clamp_enabled"] = clamp
                w.suffix_motor = motor
                self.assertEqual(SS.suffix(**w.suffix_auto_args(kind)), want, (tilt, kind, motor, clamp))
        finally:
            w.close(); w.deleteLater()
            app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)


if __name__ == "__main__":
    unittest.main()
