# -*- coding: utf-8 -*-
"""ND281系の表示器（7ビット・偶数・停止2・4800、値のあとに空行、度.分.秒.小数）を偽物で作り、
つなぐ→CTRL Bで読む→取込（poll_serial）で測る道を最後まで通す。実機の応答の形は説明書の抜き出しからの推定。"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import serial
import test_measure_order as T
from nd287_app import nd287


def dms_line(deg, style=0):
    sign = "-" if deg < 0 else "+"
    a = abs(deg)
    tenths = int(round(a * 3600 * 10))
    d, r = divmod(tenths, 36000)
    m, r = divmod(r, 600)
    body = f"{d:3d}.{m:02d}.{r // 10:02d}.{r % 10}"
    return [f"{sign} {body}", f"{sign}{body}", f"{sign}  {body} ", f"{sign} {body} A", f"{sign}{body}D"][style % 5]


class Nd281Serial:
    """7E2・4800 でだけ動く。CTRL B には値の行＋空行。PRINT/トリガは push() で送る（値の行＋空行）。"""
    inst = []

    def __init__(self, port=None, baudrate=9600, bytesize=8, parity="N", stopbits=1, timeout=1, write_timeout=None, **kw):
        self.port = port
        self.ok = (bytesize == serial.SEVENBITS and parity == serial.PARITY_EVEN
                   and stopbits == serial.STOPBITS_TWO and baudrate == 4800 and port == "COM2")
        self.buf = b""
        self.cur = 0.0
        self.n = 0
        Nd281Serial.inst.append(self)

    def push(self, deg):
        self.buf += (dms_line(deg, self.n) + "\r\n\r\n").encode("ascii")
        self.n += 1

    def reset_input_buffer(self):
        self.buf = b""

    def write(self, data):
        if self.ok and data == b"\x02":
            self.push(self.cur)
        return len(data)

    @property
    def in_waiting(self):
        return len(self.buf)

    def read(self, n=1):
        d, self.buf = self.buf[:n], self.buf[n:]
        return d

    def read_until(self, term=b"\n", size=None):
        i = self.buf.find(term)
        if i < 0:
            d, self.buf = self.buf, b""
            return d
        d, self.buf = self.buf[:i + len(term)], self.buf[i + len(term):]
        return d

    def close(self):
        pass


class TestParse(unittest.TestCase):
    def test_signs_and_edges(self):
        for deg in (0.0, -0.0001, -1.5, 90.0, 179.99, 359.0 + 59 / 60 + 59.9 / 3600, -359.99, 12.3456):
            for st in range(5):
                got = nd287.parse_angle((dms_line(deg, st) + "\r\n").encode())
                self.assertAlmostEqual(got, deg, places=4, msg=(deg, st))

    def test_blank_lines_are_not_points(self):
        buf = b"+  0.00.10.0\r\n\r\n-  1.30.00.0\r\n\r\n"
        got, rest = nd287.extract_angles(buf)
        self.assertEqual(len(got), 2)
        self.assertAlmostEqual(got[1], -1.5, places=6)
        self.assertEqual(rest, b"")


class TestNd281Day(T.TestRemeasureOnScreen):
    locals().update({k: None for k in dir(T.TestRemeasureOnScreen) if k.startswith("test_")})

    def setUp(self):
        Nd281Serial.inst.clear()
        self._p = [mock.patch("serial.Serial", Nd281Serial),
                   mock.patch.object(nd287, "list_serial_ports", lambda: ["COM1", "COM2"])]
        for x in self._p:
            x.start()
        super().setUp()
        self.addCleanup(lambda: [x.stop() for x in self._p])
        self.w.dev = nd287.device_from_settings(dict(port="auto", baudrate=4800, parity="E", bytesize=8, stopbits=1))
        self.w.dev.open()                                     # 8E1 では見つからず、7E2 を自分で見つけてつなぐ

    def test_connect_finds_7e2_and_reads_ctrl_b_repeatedly(self):
        d = self.w.dev
        self.assertEqual((d.port, d.adopted), ("COM2", (7, "E", 2, 4800)))
        for deg in (0.0, -12.5, 359.9999, 0.0, 45.0):
            d.ser.cur = deg
            self.assertAlmostEqual((d.read_angle() - deg + 180) % 360 - 180, 0.0, places=3)

    def test_ctrl_b_survives_late_blank_line(self):
        d = self.w.dev
        d.ser.cur = 10.0
        d.read_angle()
        d.ser.buf = b"\r\n"                    # 前の点の空行が、次の要求のあとに遅れて届いた形
        d.ser.write = lambda data: d.ser.buf.__iadd__(b"") if False else None
        orig = Nd281Serial.write
        d.ser.write = lambda data, s=d.ser: orig(s, data)
        d.ser.reset_input_buffer = lambda: None
        d.ser.cur = 11.0
        self.assertAlmostEqual(d.read_angle(), 11.0, places=4)

    def test_capture_whole_measurement_through_poll_serial(self):
        self.capture_all()

    def test_capture_168_points_5deg_worm_5deg(self):
        self.w.e_wheel.setValue(5.0); self.w.e_worm.setValue(0.5); self.w.e_range.setValue(5.0)
        self.assertGreaterEqual(self.capture_all(wheel_pitch=5.0, worm_pitch=0.5, worm_range=5.0), 160)

    def capture_all(self, **kw):
        w = self.w
        w.start()
        self.assertIsNotNone(w.seq)
        if kw:
            vals = [t + 0.0004 * ((i % 3) - 1) for i, t in enumerate(T.targets(w.current_measure_order(), **kw))]
        else:
            vals = self.machine(w.current_measure_order())
        for i in range(0, len(vals), 3):
            for v in vals[i:i + 3]:
                w.dev.ser.push(v)                   # 値の行＋空行が続けて届く
            w.poll_serial()
        self.assertTrue(w.seq.done())
        total = sum(len(t) for t, _m in w.data.values())
        self.assertEqual(total, len(vals))
        self.assertFalse(w.order_box.isVisible())
        print("取込の点数:", total)
        return total


if __name__ == "__main__":
    unittest.main()
