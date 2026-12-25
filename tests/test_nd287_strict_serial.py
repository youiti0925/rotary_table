# -*- coding: utf-8 -*-
"""7E1/7E2 などを厳しく見る偽の表示器: 設定が合わない時は何も返さない。つなぐ→測る（角度を読む）まで通す。"""
import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import serial
from nd287_app import nd287


class StrictSerial:
    """ND287 の代わり。決めた形式(bits,parity,stop,baud)と全部合った時だけ CTRL B に角度を返す。"""
    WANT = (7, "E", 2, 4800)
    instances = []

    def __init__(self, port=None, baudrate=9600, bytesize=8, parity="N", stopbits=1, timeout=1, write_timeout=None, **kw):
        self.port = port
        bits = 7 if bytesize == serial.SEVENBITS else 8
        par = {serial.PARITY_EVEN: "E", serial.PARITY_ODD: "O", serial.PARITY_NONE: "N"}[parity]
        stop = 2 if stopbits == serial.STOPBITS_TWO else 1
        self.fmt = (bits, par, stop, baudrate)
        self._buf = b""
        StrictSerial.instances.append(self)

    def reset_input_buffer(self):
        self._buf = b""

    def write(self, data):
        if self.port == "COM2" and self.fmt == self.WANT and data == b"\x02":
            self._buf += b" 12.3456\r\n"
        return len(data)

    def read(self, n=1):
        d, self._buf = self._buf[:n], self._buf[n:]
        return d

    def read_until(self, term=b"\n", size=None):
        i = self._buf.find(term)
        if i < 0:
            d, self._buf = self._buf, b""
            return d
        d, self._buf = self._buf[:i + len(term)], self._buf[i + len(term):]
        return d

    def reset_output_buffer(self):
        pass

    @property
    def in_waiting(self):
        return len(self._buf)

    def close(self):
        pass


class TestStrict(unittest.TestCase):
    def setUp(self):
        self.p = [mock.patch("serial.Serial", StrictSerial),
                  mock.patch.object(nd287, "list_serial_ports", lambda: ["COM1", "COM2"])]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def test_8e1_default_finds_nothing_but_variants_adopt_7e2(self):
        dev = nd287.device_from_settings(dict(port="auto", baudrate=4800, parity="E", bytesize=8, stopbits=1))
        dev.open()
        self.assertEqual(dev.port, "COM2")
        self.assertEqual(dev.adopted, (7, "E", 2, 4800))
        self.assertAlmostEqual(dev.read_angle(), 12.3456, places=4)       # つなぐ→読める

    def test_exact_setting_is_used_as_is(self):
        dev = nd287.device_from_settings(dict(port="auto", baudrate=4800, parity="E", bytesize=7, stopbits=2))
        dev.open()
        self.assertIsNone(dev.adopted)
        self.assertAlmostEqual(dev.read_angle(), 12.3456, places=4)

    def test_wrong_baud_is_searched_too_and_progress_is_reported(self):
        dev = nd287.device_from_settings(dict(port="auto", baudrate=9600, parity="E", bytesize=8, stopbits=1))
        said = []
        dev.progress = said.append
        dev.open()
        self.assertEqual(dev.adopted, (7, "E", 2, 4800))
        self.assertTrue(any("4800 bps" in t and "7ビット" in t for t in said))
        self.assertAlmostEqual(dev.read_angle(), 12.3456, places=4)

    def test_nothing_connected_fails_with_reason_and_cancel_stops(self):
        with mock.patch.object(StrictSerial, "WANT", (7, "E", 2, 777)):
            dev = nd287.device_from_settings(dict(port="auto", baudrate=4800, parity="E", bytesize=8, stopbits=1))
            n = []
            def prog(t):
                n.append(t)
                if len(n) == 3:
                    dev.cancel_search()
            dev.progress = prog
            with self.assertRaises(RuntimeError) as c:
                dev.open()
            self.assertIn("止めました", str(c.exception))
            self.assertEqual(len(n), 3)

    def test_search_order_puts_common_formats_first(self):
        o = nd287.search_order((4800, 8, "E", 1))
        self.assertNotIn((4800, 8, "E", 1), o)
        self.assertEqual(o[0], (4800, 7, "E", 2))
        self.assertLess(o.index((9600, 8, "E", 1)), o.index((9600, 7, "O", 1)))
        self.assertEqual(len(o), len(set(o)))

    def test_settings_roundtrip_has_new_keys(self):
        from nd287_app import settings as S
        st = S.load_settings("/nonexistent/x.json")
        self.assertEqual((st["bytesize"], st["stopbits"]), (8, 1))
        self.assertEqual(st["profiles"]["X31"]["stopbits"], 1)

    def test_gui_connect_adopts_and_remembers_setting(self):
        import copy, tempfile, time
        from pathlib import Path
        from PySide6 import QtWidgets
        from nd287_app import gui
        from nd287_app.settings import DEFAULTS
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        t = Path(tempfile.mkdtemp())
        st = copy.deepcopy(DEFAULTS)
        st.update(focas_auto_find=False, save_root=str(t / "s"), bs_save_root="", webapp_sync_enabled=False,
                  user_rotary_csv=str(t / "r.csv"), user_tilt_csv=str(t / "t.csv"),
                  user_rotary_repeat_csv=str(t / "rr.csv"), user_tilt_repeat_csv=str(t / "tr.csv"))
        dev = nd287.device_from_settings(st)
        with mock.patch.object(gui, "save_settings", lambda *_a, **_k: None):
            w = gui.MainWindow(dev, 10.0, 0.5, 5.0, 0.0, st)
            w.connect_device_either()
            end = time.time() + 20
            while time.time() < end and (w._connecting or not w._nd_ok):
                app.processEvents(); time.sleep(0.05)
            self.assertTrue(w._nd_ok)
            self.assertEqual((w.settings["bytesize"], w.settings["parity"], w.settings["stopbits"], w.settings["baudrate"]), (7, "E", 2, 4800))
            self.assertEqual(w.settings["profiles"][w.settings["active_profile"]]["stopbits"], 2)
            self.assertAlmostEqual(w.dev.read_angle(), 12.3456, places=4)
            w.close()


if __name__ == "__main__":
    unittest.main()
