"""グラフの軸に「(x0.001)」などの倍率が勝手に付かないようにする（2026-12-25）。
pyqtgraph は、軸の数値が大きい（機番 260976 など）と、単位が無くても倍率を付けて目盛を縮める。機番・回数・日付に倍率は要らない。
軸を作るとき、いつも自動の倍率を切る（単位のある軸は元から単位そのままで出す）。"""
import pyqtgraph as pg

_done = False


def install():
    global _done
    if _done:
        return
    _done = True
    _orig = pg.AxisItem.__init__

    def _init(self, *a, **k):
        _orig(self, *a, **k)
        self.enableAutoSIPrefix(False)

    pg.AxisItem.__init__ = _init


install()
