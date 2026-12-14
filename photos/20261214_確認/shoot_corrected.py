import copy, sys, tempfile
from pathlib import Path
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
from PySide6 import QtWidgets, QtCore
from nd287_app import settings as S, nd287
tmp = Path(tempfile.mkdtemp())
S.settings_path = lambda: tmp / "settings.json"
nd287.time.sleep = lambda s: None
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import nd287_app.gui as G
st = copy.deepcopy(S.DEFAULTS)
st.update(focas_auto_find=False, save_root=str(tmp / "s"), bs_save_root=str(tmp / "b"),
          webapp_sync_enabled=False, result_tips_csv=str(tmp / "t.csv"))
w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
w.resize(1500, 950); w.show()
fx = Path(sys.argv[2])
def pump(n=15):
    for _ in range(n):
        app.processEvents(); QtCore.QThread.msleep(40)
def snap(name):
    pump(); w.grab().save(str(out / name)); print("saved", name, flush=True)

w.load_ks_file(str(fx / "261166ITY.ks")); pump(30)
w.set_corrected(False); snap("01_tilt_semi_before.png")
w.set_corrected(True); snap("02_tilt_semi_after.png")
w.load_bs_file(str(fx / "260976K_fragment.bs")); pump(30)
w.set_corrected(False); snap("03_rotary_semi_before.png")
w.set_corrected(True); snap("04_rotary_semi_after.png")
w.is_closed_measure = lambda: True
w.set_corrected(False); snap("05_rotary_closed_before.png")
w.set_corrected(True); snap("06_rotary_closed_after.png")
del w.is_closed_measure
w.load_ks_file(str(fx / "261166ITY.ks")); pump(30)
w.is_closed_measure = lambda: True
w.set_corrected(False); snap("07_tilt_closed_before.png")
w.set_corrected(True); snap("08_tilt_closed_after.png")
del w.is_closed_measure
# P補正（ピッチエラー補正）の画面
for name, f in (("09_pcorr_tilt.png", "261166ITY.ks"), ("10_pcorr_rotary.png", "260976K_fragment.bs")):
    (w.load_ks_file if f.endswith(".ks") else w.load_bs_file)(str(fx / f)); pump(30)
    d = G.PitchCorrectionDialog(w); d.show(); pump(30)
    d.grab().save(str(out / name)); print("saved", name, flush=True)
    d.close()
w.close()
print("done")
