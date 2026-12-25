"""再現性の結果が右で切れない（2026-12-25 ゆうさん「測定結果の右側が切れる」「おかしくない？」）。
・5列の表(No/角度/CW/CCW/LM)は右の列の幅に必ず入る（横に動かす形にしない）
・大きい形で再現性だけのとき、隠したウォームの列は幅を取らない（グラフが細く寄らない）
・大きい形では ● を付けない（登録ありの印が、選んだ札と紛らわしい）"""
import copy
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets

from nd287_app import gui as G
from nd287_app import main_big_look as ML
from nd287_app import nd287, settings as S
from nd287_app.settings import DEFAULTS


def _app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _win(pt):
    app = _app()
    S.settings_path = lambda: Path(tempfile.mkdtemp()) / "settings.json"
    G.apply_font(app, pt)
    G.apply_theme(app, "ネイビー・コーポレート")
    st = copy.deepcopy(DEFAULTS)
    st.update(focas_auto_find=False, save_root=tempfile.mkdtemp(), bs_save_root="", webapp_sync_enabled=False, ui_font_pt=pt)
    w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
    w.flow_timer.stop()
    w.resize(1280, 672)
    w.show()
    w.e_model.setText("RTT-457,WB"); w.e_machine.setText("266773C"); w.e_operator.setText("shimizu"); w.e_temp.setText("23.5")
    w.mode_combo.setCurrentText("回転再現性")
    w.e_blocks.setValue(4); w.e_repeats.setValue(7)
    w.start()
    n = 0
    while not w.seq.done() and n < 5000:
        w.take_manual(); n += 1
    for _ in range(6):
        app.processEvents()
    return w


class TestRepRightFit(unittest.TestCase):
    def test_rep5_fits_right_column(self):
        for pt in (7, 9, 10):
            w = _win(pt)
            t = w.table_series
            self.assertEqual(t.columnCount(), 5)
            total = sum(t.columnWidth(c) for c in range(5))
            self.assertLessEqual(total, t.viewport().width() + 1, f"{pt}pt: 列の合計 {total} が表の幅 {t.viewport().width()} を超えた")
            w.close()

    def test_hidden_worm_takes_no_stretch_in_big_look(self):
        w = _win(12)
        ML.apply(w, False); ML.apply(w, True)
        self.assertTrue(w.plot_worm.isHidden())
        self.assertEqual(w.plots_grid.columnStretch(1), 0)
        w.close()


if __name__ == "__main__":
    unittest.main()
