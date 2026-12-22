# -*- coding: utf-8 -*-
"""0°合わせを取り込みから補正表・成績書まで通す（2026-12-22 ゆうさん「あらかじめ両方ゼロにして統一して合体した方がいい」）と、
ピッチエラー補正 成績書（グラフ1枚・補正表1枚、社内用／客先用）。"""
import copy
import math
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nd287_app import accuracy_spec, analysis, carto_import, fanuc_pcorr, meldas_pcorr, pcorr, pcorr_print

DIR = Path(__file__).parent / "fixtures" / "carto"
RT283 = sorted(DIR.glob("RT-283*.rta"))


def series(ts, f, ccw=5.0):
    return {"wheel_cw": (list(ts), [t + f(t) / 3600 for t in ts]),
            "wheel_ccw": (list(ts)[::-1], [t + (f(t) + ccw) / 3600 for t in list(ts)[::-1]])}


def rotary(step):
    return series([i * step for i in range(int(360 / step) + 1)], lambda t: 20 * math.sin(math.radians(t)) + 7)


def page(data, interval, **kw):
    kw.setdefault("tilt", False)
    return pcorr_print.page_data(data, interval, 0.001, model="RT-283,F", machine="117073TY", date="2026-12-21", **kw)


class TestZero(unittest.TestCase):
    def test_zero_value(self):
        self.assertEqual(analysis.zero_value([-5, 0, 5], [1, 2, 9]), (2.0, 0.0))
        self.assertEqual(analysis.zero_value([5, -5], [9, 1]), (5.0, 0.0))        # 点が無ければ両隣から（順番は問わない）
        self.assertEqual(analysis.zero_value([0.893, 10.893], [3, 4]), (3.0, 0.893))   # 範囲の外は近い端。角度で分かる
        self.assertEqual(analysis.zero_value([0, 360], [1, 4]), (1.0, 0.0))
        self.assertEqual(analysis.zero_value([], []), (0.0, None))

    def test_import_aligns_wheel_and_worm_before_joining(self):
        info, data = carto_import.load_files(RT283)
        raw = {}
        for p in RT283:
            r = carto_import.read_rta(p)
            raw.update({f'{r["name"]["kind"]}_{d}': v for d, v in r["series"].items()})
        for grp in ("wheel", "worm"):
            dev = {d: analysis.deviation_sec(*data[f"{grp}_{d}"]) for d in ("cw", "ccw")}
            old = {d: analysis.deviation_sec(*raw[f"{grp}_{d}"]) for d in ("cw", "ccw")}
            self.assertAlmostEqual(dev["cw"][list(data[f"{grp}_cw"][0]).index(0.0)], 0.0, places=6)
            self.assertAlmostEqual(analysis.pp(dev["cw"]), analysis.pp(old["cw"]), places=6)
            for a, b in zip(dev["cw"] - old["cw"], dev["ccw"] - old["ccw"]):
                self.assertAlmostEqual(a, b, places=6)          # CW と CCW は同じ量（バックラッシはそのまま）
        self.assertIn('0°合わせ ホイール+73.5" ウォーム+0.0"', info["comment"])

    def test_constant_offset_changes_nothing(self):
        """ホイールに+100″・ウォームに-50″足しても、補正表・補正後・成績書は1つも変わらない。"""
        _info, data = carto_import.load_files(RT283)
        moved = copy.deepcopy(data)
        for k, (t, m) in moved.items():
            moved[k] = (t, [v + (100 if k.startswith("wheel") else -50) / 3600 for v in m])
        a, b = (page(d, 10, tilt=True) for d in (data, moved))
        self.assertEqual([(r["abs"], r["diff"], r["pno"]) for r in a["rows"]], [(r["abs"], r["diff"], r["pno"]) for r in b["rows"]])
        for k in a["after"]:
            for x, y in zip(a["after"][k][1], b["after"][k][1]):
                self.assertAlmostEqual(x, y, places=6)
        za, zb = (analysis.zero_to_cw0(analysis.summarize(d)[1]) for d in (data, moved))
        for k in za:
            for x, y in zip(za[k][1], zb[k][1]):
                self.assertAlmostEqual(x, y, places=6)

    def test_table_zero_is_always_zero(self):
        tilt = series(range(-40, 131, 5), lambda t: 30 - t * 0.7)
        one = {"wheel_cw": tilt["wheel_cw"]}
        for data in (tilt, one, rotary(10)):
            table = pcorr.compensation_table(data, 10, 0.001)
            self.assertEqual([r["units"] for r in table if r["angle"] == 0], [0])
        self.assertEqual(table[-1]["units"], 0)                                  # 360° は 0° と同じ位置
        after = pcorr.apply_compensation(tilt, pcorr.compensation_table(tilt, 10, 0.001))
        self.assertAlmostEqual(after["wheel_cw"][1][8], 0.0, places=6)

    def test_grid_starts_from_zero_and_missing_zero_is_told(self):
        table = pcorr.compensation_table(series(range(-35, 131, 5), lambda t: t), 10, 0.001)
        self.assertEqual([r["angle"] for r in table][:4], [-30, -20, -10, 0])    # 補正点は0°から間隔ごと
        no0 = series(range(-35, 126, 10), lambda t: t)
        self.assertEqual(pcorr.compensation_table(no0, 10, 0.001), [])
        self.assertIn("0°を測っていない", pcorr.no_table_reason(no0))
        self.assertIn("分割データ", pcorr.no_table_reason({}))

    def test_rt283f_numbers_and_machine_tables_agree(self):
        _info, data = carto_import.load_files(RT283)
        d = page(data, 10, tilt=True)
        want = [-20, -18, -16, -4, 0, 3, 5, 7, 9, 11, 12, 13, 13, 12, 12, 10, 9, 6]
        self.assertEqual([r["abs"] for r in d["rows"]], want)
        self.assertAlmostEqual(d["metrics"]["wheel_cw"][1], 16.3, delta=0.05)
        self.assertAlmostEqual(d["metrics"]["wheel_ccw"][1], 36.9, delta=0.05)
        table = pcorr.compensation_table(data, 10, 0.001)
        f = fanuc_pcorr.build_pitch_params(table, interval_deg=10, rotary=False, start_no=0)
        m = meldas_pcorr.build_pitch_params(table, interval_deg=10, rotary=False)
        self.assertEqual([c for _a, c in f["abs_points"]], want)
        self.assertEqual([c for _n, _a, c in m["data"]], want)


class TestPrint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        info, cls.data = carto_import.load_files(RT283)
        cls.spec = accuracy_spec.lookup(accuracy_spec.load(), "RT-283,F", True)
        cls.rep = analysis.repeatability_summary(*info["repeat"])

    def drawn(self, d):
        """刷る字を頁ごとに集める。字が用紙の外（余白10mmの外）に出ないことも見る。"""
        from PySide6 import QtGui
        pages, orig = [], pcorr_print._Pen.text

        def text(pen, x, y, s, *a, **k):
            self.assertTrue(10 <= x <= 287 and 10 <= y <= 200, (s, x, y))
            pages[-1].append(s)
            return orig(pen, x, y, s, *a, **k)
        pcorr_print._Pen.text = text
        try:
            for n in range(1, pcorr_print.page_count(d) + 1):
                pages.append([])
                img = QtGui.QImage(1188, 840, QtGui.QImage.Format_RGB32)
                img.fill(0xFFFFFFFF)
                p = QtGui.QPainter(img)
                pcorr_print.draw(p, 4.0, n, d)
                p.end()
        finally:
            pcorr_print._Pen.text = orig
        return pages

    def test_customer_has_no_internal_items(self):
        kw = dict(tilt=True, spec=self.spec, repeat=self.rep, repeats=7)
        cust = self.drawn(page(self.data, 10, customer=True, **kw))
        inner = self.drawn(page(self.data, 10, customer=False, **kw))
        self.assertEqual((len(cust), len(inner)), (2, 2))                        # グラフ1枚・補正表1枚
        c, i = ("\n".join(sum(x, [])) for x in (cust, inner))
        for word in ("835-KQ", "適用規格", "3620", "設定するパラメータ", "補正点\n"):
            self.assertNotIn(word, c)
            self.assertIn(word, i)
        for word in ("45″ 以内", "8″ 以内", "16.3″", "36.9″", "120.7″", "6.7″", "ピッチエラー補正有り・10°毎"):
            self.assertIn(word, c)
        for text in (cust, inner):                                               # 測る刻みと補正の刻みを分けて書く（両方の頁）
            for one in text:
                self.assertIn("傾斜　−40〜130°　5°ごと", one)
                self.assertEqual(one[one.index("ピッチエラー補正") + 1], "10°ごと")
            self.assertIn("・測定は 5°ごと、補正は 10°ごとです。", text[1])
        for word in ("合　格", "不合格"):                                         # 判定の札は決まるまで刷らない
            self.assertNotIn(word, c + i)
        self.assertEqual([s for s in cust[1] if s in ("1", "18")], ["1", "18"])   # No は 1 から

    def test_shapes(self):
        same = self.drawn(page(rotary(10), 10))
        self.assertFalse([t for t in same[1] if "補正する角度だけ" in t])        # 刻みが同じなら書かない
        for step, pages in ((10, 2), (5, 2), (2.5, 3)):                          # 37・73・145行
            self.assertEqual(len(self.drawn(page(rotary(step), step))), pages, step)
        self.assertEqual(len(self.drawn(page(self.data, 5, tilt=True, customer=False))), 2)      # 35行・規格も再現も無し
        m = page(rotary(10), 10, maker="meldas", customer=False)
        words = "\n".join(sum(self.drawn(m), []))
        self.assertIn("#4003", words)
        self.assertNotIn("前の点との差", words)                                  # 三菱は各点の値をそのまま
        self.assertIsNone(page({}, 10))

    def test_pdf_is_a4_landscape_two_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.pdf"
            self.assertTrue(pcorr_print.save_pdf(path, page(self.data, 10, tilt=True)))
            from PySide6 import QtPdf
            doc = QtPdf.QPdfDocument()
            doc.load(str(path))
            self.assertEqual(doc.pageCount(), 2)
            size = doc.pagePointSize(0)
            self.assertAlmostEqual(size.width(), 842, delta=2)
            self.assertAlmostEqual(size.height(), 595, delta=2)
            doc.close()

    def test_nice_axis(self):
        self.assertEqual(pcorr_print.nice_axis(-46.7, 95.2), (-60, 100, 20))
        for lo, hi in ((0, 0), (-1.2, 0.3), (0, 3333)):
            a, b, s = pcorr_print.nice_axis(lo, hi)
            self.assertTrue(a <= lo and b >= hi and (b - a) / s <= 10.001)


if __name__ == "__main__":
    unittest.main()
