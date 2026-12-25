"""軸に「(x0.001)」の倍率が付かない（機番 260976 のような大きい数の軸）。"""
import os
import unittest
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets
import pyqtgraph as pg
from nd287_app import gui  # noqa: F401


class T(unittest.TestCase):
    def test_no_si_scale(self):
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        pw = pg.PlotWidget()
        pw.setLabel("bottom", "機番")
        pw.plot([260976.0, 260977.0, 261042.0], [1, 2, 3])
        pw.resize(400, 300); pw.show(); app.processEvents()
        ax = pw.getAxis("bottom")
        ax.setStyle(); ax.labelText
        self.assertFalse(ax.autoSIPrefix)
        self.assertNotIn("x0.001", ax.labelString())
        pw.close(); pw.deleteLater()


if __name__ == "__main__":
    unittest.main()
