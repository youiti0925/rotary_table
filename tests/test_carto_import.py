# -*- coding: utf-8 -*-
"""CARTO の RTA の取り込み（実物のファイルで確かめる）"""
import os
import shutil
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nd287_app import analysis, carto_import

DIR = Path(__file__).parent / "fixtures" / "carto"
WHEEL = DIR / "機械_-_RTH-911,EB_266712_フルクロ_ホイール_20261216_20261216_112421CTC.rta"
WORM_OLD = DIR / "RTT-465_246740_回転分割_ウォーム_10等分.rta"


REPEAT = DIR / "RTT-465_246740_再現性.rta"


class TestServerNote(unittest.TestCase):
    def test_empty_server_folder_is_told(self):
        """2026-12-22: 保存先が空のまま PC だけに保存して、黙っていた。"""
        import types
        from nd287_app import gui
        win = next(c for c in vars(gui).values() if isinstance(c, type) and "no_server_note" in vars(c))
        note = lambda root: win.no_server_note(types.SimpleNamespace(settings={"bs_save_root": root}))
        self.assertIn("サーバーには入っていません", note(""))
        self.assertEqual(note("K:/x"), "")


class TestReadRta(unittest.TestCase):
    def test_values_match_carto_screen(self):
        # 2026-12-16 の CARTO Explore（JIS B 6192）の画面の値
        info, data = carto_import.load_files([WHEEL])
        _, devs = analysis.summarize(data)
        t_cw, cw = devs["wheel_cw"]
        t_ccw, ccw = devs["wheel_ccw"]
        self.assertEqual(len(cw), 37)
        self.assertEqual(list(t_ccw[:2]), [360.0, 350.0])            # 帰りは取った順のまま
        self.assertAlmostEqual(analysis.pp(cw), 3.1, delta=0.05)
        self.assertAlmostEqual(analysis.pp(ccw), 3.1, delta=0.05)
        both = list(cw) + list(ccw)
        self.assertAlmostEqual(max(both) - min(both), 4.4, delta=0.05)
        bmin, bmax = analysis.backlash(t_cw, cw, t_ccw, ccw)
        self.assertAlmostEqual(max(abs(bmin), abs(bmax)), 3.3, delta=0.05)

    def test_name_and_date_come_from_the_file(self):
        info, _ = carto_import.load_files([WHEEL])
        self.assertEqual((info["model"], info["machine"], info["date"]),
                         ("RTH-911,EB", "266712", "2026-12-16"))
        self.assertIn("フルクロ", info["comment"])
        self.assertIn("XL-80 86H443", info["comment"])

    def test_old_rotaryxl_worm_file(self):
        r = carto_import.read_rta(WORM_OLD)
        self.assertEqual(r["name"]["kind"], "worm")
        self.assertEqual(len(r["series"]["cw"][0]), 11)
        self.assertEqual(len(r["series"]["ccw"][0]), 11)

    def test_wheel_and_worm_together(self):
        with tempfile.TemporaryDirectory() as d:
            worm = Path(d) / "RTH-911,EB_266712_フルクロ_ウォーム_20261216.rta"
            shutil.copy(WORM_OLD, worm)
            _, data = carto_import.load_files([WHEEL, worm])
            self.assertEqual([len(data[k][0]) for k in data], [37, 37, 11, 11])
            other = Path(d) / "RTH-911,EB_999999_フルクロ_ウォーム_20261216.rta"
            shutil.copy(WORM_OLD, other)
            with self.assertRaisesRegex(ValueError, "機番"):
                carto_import.load_files([WHEEL, other])

    def test_repeatability_file(self):
        info, data = carto_import.load_files([REPEAT])
        points, values = info["repeat"]
        self.assertEqual(points, [0.0, 90.0, 180.0, 270.0])
        self.assertEqual(sorted({len(v) for v in values.values()}), [7])
        self.assertEqual(len(values), 8)
        self.assertFalse(any(t for t, _ in data.values()))
        rsum = analysis.repeatability_summary(points, values)
        self.assertLess(rsum["overall"], 2.0)      # ファイルの偏差は全部 0.0095mrad（約2秒）以内

    def test_hand_typed_title_with_short_repeat_word(self):
        """2026-12-22 266493CRY: 手で付けた題名「…_再現」が「ホイールかウォームがありません」で断られた。"""
        with tempfile.TemporaryDirectory() as d:
            short = Path(d) / "機械_-_RTT-457,WB_266493CRY_フルクロ_再現_20261222_104135CTC.rta"
            shutil.copy(REPEAT, short)
            info, _ = carto_import.load_files([short])
            self.assertEqual((info["machine"], info["repeat"][0]), ("266493CRY", [0.0, 90.0, 180.0, 270.0]))

    def test_refuses_what_it_cannot_read(self):
        with self.assertRaisesRegex(ValueError, "同じ種類"):
            carto_import.load_files([WHEEL, WHEEL])
        with tempfile.TemporaryDirectory() as d:
            cut = Path(d) / "A_1_フルクロ_ホイール.rta"
            text = WHEEL.read_bytes().decode("utf-8-sig")
            cut.write_bytes(text.split("2   10 ")[0].encode("utf-8"))   # 途中で切れた形
            with self.assertRaises(ValueError):
                carto_import.read_rta(cut)


class TestTiltRta(unittest.TestCase):
    def test_tilt_name_is_read_and_feeds_center_height(self):
        from nd287_app import tilt_center
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "RTT-457,WB_35_傾斜分割_フルクロ_ホイール.rta"
            shutil.copy(WHEEL, f)
            info, data = carto_import.load_files([f])
        self.assertTrue(info["tilt"])
        self.assertEqual(info["model"], "RTT-457,WB")
        self.assertFalse(carto_import.load_files([WHEEL])[0]["tilt"])
        r = tilt_center.plan(data)           # 0°・±90° が測った範囲なら出る（範囲外なら理由つきの error）
        self.assertTrue("error" in r or r["points"])

    def test_tilt_and_rotary_cannot_be_mixed(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "RTT-465_1_傾斜分割_ウォーム.rta"
            shutil.copy(WHEEL, f)
            with self.assertRaisesRegex(ValueError, "混ざ"):
                carto_import.load_files([WHEEL, f])


class TestLoadOnScreen(unittest.TestCase):
    def test_load_button_shows_the_result(self):
        import copy
        from PySide6 import QtCore, QtWidgets
        from nd287_app import gui
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            st = copy.deepcopy(DEFAULTS)
            st.update(focas_auto_find=False, save_root=str(t / "save"), bs_save_root="",
                      webapp_sync_enabled=False,
                      user_rotary_csv=str(t / "r.csv"), user_tilt_csv=str(t / "t.csv"),
                      user_rotary_repeat_csv=str(t / "rr.csv"), user_tilt_repeat_csv=str(t / "tr.csv"))
            win = gui.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
            try:
                win.load_carto([str(REPEAT)])
                self.assertEqual(win.mode_combo.currentText(), "回転再現性")
                self.assertEqual(len(win.rep_data), 8)
                both = t / "RTT-465_246740_回転分割_ウォーム.rta"
                shutil.copy(WORM_OLD, both)
                win.load_carto([str(both), str(REPEAT)])
                self.assertEqual(win.mode_combo.currentText(), "回転分割+再現")
                self.assertEqual(len(win.rep_data), 8)
                self.assertEqual(len(win.data["worm_cw"][0]), 11)
                win.load_path(str(WHEEL))
                self.assertEqual(win.mode_combo.currentText(), "回転分割")
                self.assertEqual(win.e_model.text(), "RTH-911,EB")
                self.assertEqual(win.e_machine.text(), "266712")
                self.assertEqual(win.e_wheel.value(), 10.0)
                self.assertEqual(len(win.data["wheel_ccw"][0]), 37)
                shot = os.environ.get("CARTO_SHOT")
                if shot:
                    win.resize(1366, 768)
                    win.show()
                    app.processEvents()
                    win.grab().save(shot)
            finally:
                win.close()
                win.deleteLater()
                app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)


if __name__ == "__main__":
    unittest.main()
