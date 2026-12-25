"""測る順番と「ここだけ測り直す」（2026-12-23 ゆうさん「これ測定順わかる？」「測り直しでそこだけ測りたいってどうやってできる？わかりづら」）。

確かめた事実（直す前）: アプリが作る測定プログラムはいつも ホイールCW→ホイールCCW→ウォームCW→ウォームCCW で、画面の測定順も
部分再測定で選んだ系列もプログラムに渡っていなかった。取り込みは届いた値を待っている順に箱へ入れるだけ。
→ プログラムを画面の順・選んだ系列だけで作れるようにし、機械の動きが待っている順と合わなければ取り込みを止める。"""
import copy
import tempfile
import unittest
from pathlib import Path

from PySide6 import QtCore, QtWidgets

from nd287_app import fanuc, batch_build
from nd287_app.sequence import IndexingSequence
from tests import nc_walk

DEFAULT = ["wheel_cw", "wheel_ccw", "worm_cw", "worm_ccw"]
KW = dict(rotary=True, include_division=True, include_repeat=False,
          wheel_pitch=90.0, worm_pitch=0.5, worm_range=2.0, worm_start=0.0)


def targets(order, **kw):
    a = dict(wheel_pitch=90.0, worm_pitch=0.5, worm_range=2.0, worm_start=0.0)
    a.update(kw)
    return [t for _k, t, _d in IndexingSequence(order=order, **a).steps]


class TestProgramFollowsOrder(unittest.TestCase):
    """作ったプログラムを偽物の機械でたどった位置が、アプリが待つ位置（IndexingSequence）と1点ずつ同じ。"""

    def walk(self, cfg=None, **kw):
        cfg = cfg or fanuc.FanucConfig()
        a = dict(KW)
        a.update(kw)
        return nc_walk.positions(fanuc.generate(cfg, **a), axis=cfg.axis, mcode=cfg.mcode)

    def near(self, got, want):
        self.assertEqual(len(got), len(want))
        for g, w in zip(got, want):
            self.assertAlmostEqual((g - w + 180) % 360 - 180, 0.0, places=6)

    def test_default_program_is_unchanged_byte_for_byte(self):
        cfg = fanuc.FanucConfig()
        self.assertEqual(fanuc.generate(cfg, **KW), fanuc.generate(cfg, order=list(DEFAULT), **KW))
        self.assertEqual(fanuc.generate(cfg, **KW), fanuc.generate(cfg, order=None, **KW))

    def test_default_order_matches_what_the_app_waits_for(self):
        self.near(self.walk(), targets(DEFAULT))

    def test_master_order_hr_wr_wl_hl(self):
        order = ["wheel_cw", "worm_cw", "worm_ccw", "wheel_ccw"]
        self.near(self.walk(order=order), targets(order))
        for cfg in (fanuc.FanucConfig(division_subs=True), fanuc.FanucConfig(clamp_enabled=True)):
            self.near(self.walk(cfg, order=order), targets(order))

    def test_every_single_series_and_pair(self):
        import itertools
        for n in (1, 2, 3, 4):
            for order in itertools.permutations(DEFAULT, n):
                with self.subTest(order=order):
                    self.near(self.walk(order=list(order)), targets(list(order)))

    def test_tilt_single_series(self):
        kw = dict(rotary=False, wheel_pitch=10.0, wheel_start=-30.0, wheel_end=110.0, worm_start=2.0)
        for order in (["worm_ccw"], ["wheel_ccw"], ["worm_cw", "wheel_cw"]):
            with self.subTest(order=order):
                got = self.walk(order=order, **kw)
                want = targets(order, wheel_pitch=10.0, wheel_start=-30.0, wheel_end=110.0, worm_start=2.0)
                self.assertEqual(len(got), len(want))
                # 傾斜のプログラムは「今の位置」から始める。最初の点の位置を合わせ、あとは動いた量を比べる
                for (g0, g1), (w0, w1) in zip(zip(got, got[1:]), zip(want, want[1:])):
                    self.assertAlmostEqual(g1 - g0, w1 - w0, places=6)

    def test_no_series_is_refused(self):
        with self.assertRaises(ValueError):
            fanuc.generate(fanuc.FanucConfig(), order=[], **KW)

    def test_master_sections_to_order(self):
        self.assertEqual(batch_build.cond_order({"order": ["HR", "WR", "WL", "HL"]}),
                         ["wheel_cw", "worm_cw", "worm_ccw", "wheel_ccw"])
        self.assertIsNone(batch_build.cond_order({}))


class FeedDevice:
    """表示器の代わり。偽物の機械が M80 を出すたびに、その位置（＋小さい誤差）を送ってくる。"""
    def __new__(cls):
        from nd287_app import nd287

        class _D(nd287.DummyDevice):
            def __init__(self):
                super().__init__()
                self.q = []

            def poll_received(self):
                out, self.q = self.q, []
                return out

            def flush_input(self):
                self.q = []
        return _D()


class TestRemeasureOnScreen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from nd287_app import settings as S, nd287
        cls.tmp = Path(tempfile.mkdtemp())
        cls._orig = S.settings_path
        S.settings_path = lambda: cls.tmp / "settings.json"
        cls._sleep = nd287.time.sleep
        nd287.time.sleep = lambda s: None
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    @classmethod
    def tearDownClass(cls):
        from nd287_app import settings as S, nd287
        S.settings_path = cls._orig
        nd287.time.sleep = cls._sleep

    def setUp(self):
        import nd287_app.gui as G
        from nd287_app import settings as S
        self.G = G
        st = copy.deepcopy(S.DEFAULTS)
        st.update(focas_auto_find=False, save_root=str(self.tmp / "s"), bs_save_root=str(self.tmp / "b"),
                  webapp_sync_enabled=False, result_tips_csv=str(self.tmp / "t.csv"))
        self.dev = FeedDevice()
        w = self.w = G.MainWindow(self.dev, 90.0, 0.5, 2.0, 0.0, st)
        w.flow_timer.stop()
        w.show()
        w.e_model.setText("TK-1"); w.e_machine.setText("M100"); w.e_operator.setText("shimizu"); w.e_temp.setText("23.5")
        w.e_wheel.setValue(90.0); w.e_worm.setValue(0.5); w.e_range.setValue(2.0)
        self._warn = QtWidgets.QMessageBox.warning
        QtWidgets.QMessageBox.warning = staticmethod(lambda *a, **k: self.fail("警告の窓が出た: " + str(a[1:])))
        self.addCleanup(self.cleanup)

    def cleanup(self):
        QtWidgets.QMessageBox.warning = self._warn
        self.w.close()
        self.w.deleteLater()
        self.app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)

    def machine(self, order, err=0.0005, offset=0.0):
        """偽物の機械で、その順のプログラムを流した時に表示器が送る値。"""
        w = self.w
        text = fanuc.generate(fanuc.FanucConfig(), **dict(KW, order=order))
        return [p + err * ((i % 3) - 1) + offset for i, p in enumerate(nc_walk.positions(text))]

    def feed(self, values, chunk=3):
        for i in range(0, len(values), chunk):
            self.dev.q = list(values[i:i + chunk])
            self.w.poll_serial()

    def measure_all(self):
        w = self.w
        w.start()
        self.assertIsNotNone(w.seq)
        self.feed(self.machine(w.current_measure_order()))
        self.assertTrue(w.seq.done())
        self.app.processEvents()

    # ---- 測定順の番号
    def test_order_list_shows_numbers(self):
        w = self.w
        texts = [w.order_list.item(i).text() for i in range(4)]
        self.assertEqual([t[0] for t in texts], list("①②③④"))
        w.order_list.item(1).setCheckState(QtCore.Qt.Unchecked)
        texts = [w.order_list.item(i).text() for i in range(4)]
        self.assertEqual([t[0] for t in texts], ["①", "－", "②", "③"])
        w.order_list.setCurrentRow(3)
        w._move_order(-1)
        self.assertTrue(w.order_list.item(2).text().startswith("②"))
        self.assertEqual(len(w.current_measure_order()), 3)
        fm = QtWidgets.QApplication.fontMetrics() if False else w.order_list.fontMetrics()
        for i in range(4):
            it = w.order_list.item(i)
            self.assertGreaterEqual(w.order_list.visualItemRect(it).width(), fm.horizontalAdvance(it.text()) + 20)   # チェックの四角ぶん

    def test_program_dialog_gets_the_screen_order(self):
        w = self.w
        w.order_list.setCurrentRow(1)
        w._move_order(+1)
        w._move_order(+1)                       # 2番目の系列を最後へ
        order = w.current_measure_order()
        got = {}
        orig = self.G.ProgramDialog

        class Spy:
            def __init__(self, parent, settings, params, host=None, clamp=None):
                got.update(params)

            def exec(self):
                return 0
        self.G.ProgramDialog = Spy
        try:
            w.show_program_dialog()
        finally:
            self.G.ProgramDialog = orig
        self.assertEqual(got.get("order"), order)

    # ---- 通し: 全部測る → 1系列だけ測り直す → 保存
    def test_remeasure_one_series_to_the_end_with_fake_machine(self):
        w = self.w
        self.measure_all()
        before = {k: (list(t), list(m)) for k, (t, m) in w.data.items()}
        self.assertTrue(w.b_remeasure_here.isVisible())          # 結果の場所に入口が出る
        # 測り直しの窓: プログラムを確かめたと言うまで始められない
        dlg = self.G.PartialRemeasureDialog(w, ["worm_ccw"])
        self.assertEqual(dlg.selected(), ["worm_ccw"])
        self.assertFalse(dlg.b_ok.isEnabled())
        dlg.c_ready.setChecked(True)
        self.assertTrue(dlg.b_ok.isEnabled())
        dlg.checks["wheel_cw"].setChecked(True)                   # 選ぶ系列を変えたら、確かめはやり直し
        self.assertFalse(dlg.c_ready.isChecked())
        self.assertFalse(dlg.b_ok.isEnabled())
        dlg.checks["wheel_cw"].setChecked(False)
        self.assertIn("① ウォーム CCW", dlg.lbl_order.text())
        # 窓の「この系列だけのプログラム」と同じ条件で作ったプログラムを偽物の機械で流す
        p = w.partial_program_params(dlg.selected())
        self.assertEqual(p["order"], ["worm_ccw"])
        self.assertFalse(p["include_repeat"])
        dlg.close()
        w.start_partial(["worm_ccw"])
        vals = self.machine(["worm_ccw"], err=0.0002)
        self.feed(vals)
        self.assertTrue(w.seq.done())
        self.assertFalse(w.order_box.isVisible())
        for k in ("wheel_cw", "wheel_ccw", "worm_cw"):
            self.assertEqual(w.data[k][1], before[k][1], k)       # ほかの系列は1つも変わらない
        self.assertEqual(len(w.data["worm_ccw"][1]), len(before["worm_ccw"][1]))
        for got, want in zip(w.data["worm_ccw"][1], vals):
            self.assertAlmostEqual(got, want, places=9)
        self.assertGreater(w.table_series.rowCount(), 0)          # 結果が出し直される
        calls = []
        w.save_bs_file = lambda no, *a, **k: calls.append(no)
        w.sync_to_webapp = lambda *a, **k: None
        w.save()
        self.assertTrue(list((self.tmp / "s").rglob("M100*.csv")))
        self.assertEqual(calls[:1], ["M100"])

    # ---- 合わないプログラムを流した時
    def test_full_program_during_single_series_remeasure_is_stopped(self):
        w = self.w
        self.measure_all()
        before = {k: (list(t), list(m)) for k, (t, m) in w.data.items()}
        w.start_partial(["worm_ccw"])
        self.feed(self.machine(DEFAULT))          # 機械は「全部を測る」プログラムのまま
        self.assertTrue(w.order_box.isVisible())
        self.assertIn("ウォーム CCW", w.lbl_order_stop.text())
        self.assertEqual(len(w.data["worm_ccw"][1]), 0)           # 違う系列の値を1つも入れていない（最初の点は、前に測った値と比べる）
        self.dev.q = [123.0]
        w.poll_serial()                           # 答えを待つ間は取り込まない
        self.assertEqual(len(w.data["worm_ccw"][1]), 0)
        w.b_order_abort.click()
        self.assertFalse(w.order_box.isVisible())
        self.assertEqual({k: v[1] for k, v in w.data.items()}, {k: v[1] for k, v in before.items()})   # 前のデータへ戻る
        self.assertGreater(w.table_series.rowCount(), 0)

    def test_wrong_order_in_full_measurement_is_stopped_and_can_continue(self):
        w = self.w
        w.start()
        self.assertEqual(w.current_measure_order(), DEFAULT)
        vals = self.machine(["wheel_cw", "worm_cw", "worm_ccw", "wheel_ccw"])     # 機械は別の順
        self.feed(vals)
        self.assertTrue(w.order_box.isVisible())
        n = w.seq.idx
        self.assertEqual(n, 5 + 1)                # ホイールCW 5点＋次の1点（ここまでは同じ動き）で止まる
        w.b_order_go.click()                      # 人が「合っている」と言えば、預かった値から続ける
        self.assertFalse(w.order_box.isVisible())
        self.assertGreater(w.seq.idx, n)

    def test_counter_zero_offset_does_not_stop(self):
        w = self.w
        w.start()
        self.feed(self.machine(DEFAULT, offset=0.3))      # 0合わせが 0.3° ずれていても、動いた量は同じ
        self.assertTrue(w.seq.done())
        self.assertFalse(w.order_box.isVisible())

    def test_cancel_partial_restores_previous_data(self):
        w = self.w
        self.measure_all()
        before = {k: list(v[1]) for k, v in w.data.items()}
        w.start_partial(["wheel_ccw"])
        self.feed(self.machine(["wheel_ccw"])[:2])
        w.cancel()
        self.assertIsNotNone(w.data)
        self.assertEqual({k: list(v[1]) for k, v in w.data.items()}, before)

    def test_repeat_file_of_a_combined_measurement_opens_alone(self):
        """分割+再現で保存した「機番_再現.csv」だけを開いても落ちず、再現性だけの表示になる（2026-12-23 会社PCで落ちた）。"""
        w = self.w
        w.e_machine.setText("M200")                       # ほかの試験と同じ名前にしない（上書きの確かめの窓が出て止まる）
        w.mode_combo.setCurrentText("回転分割+再現")
        w.e_blocks.setValue(4); w.e_repeats.setValue(3)
        w.start()
        n = 0
        while not w.seq.done() and n < 2000:
            w.take_manual(); n += 1
        w.save_bs_file = lambda *a, **k: None
        w.sync_to_webapp = lambda *a, **k: None
        w.save()
        rep = list((self.tmp / "s").rglob("M200*_再現.csv"))
        self.assertTrue(rep)
        w.load_path(str(rep[0]))
        self.assertEqual(w.mode_combo.currentText(), "回転再現性")
        self.assertEqual(w.table_series.rowCount(), 4)
        self.assertEqual(w.table_series.horizontalHeaderItem(4).text(), "LM")
        self.assertEqual(w.e_machine.cursorPosition(), 0)          # 長い機番は頭から見せる（会社PCで頭が切れて出た）
        fm = w.e_temp.fontMetrics()                                # 薄い字「23.5」が「2…」にならない幅（会社PCで +22 では足りなかった）
        self.assertGreaterEqual(w.e_temp.minimumWidth(), fm.horizontalAdvance("23.5") + 28)

    def test_tilt_combined_tight_layout_hides_no_field(self):
        """傾斜の分割+再現で縦に入りきらない時の、いちばん詰めた並べ方（会社PCの字で縦の動かし棒が出て評価範囲2が隠れた）。
        欄は1つも隠さない。主点評価はホイール刻みの右へ移るだけ。ほかのモードへ変えると元に戻る。"""
        w = self.w
        w.mode_combo.setCurrentText("傾斜分割+再現")
        self.app.processEvents()
        w._arrange_repeat(False, compact=True)
        before = w.cond_group.sizeHint().height()
        w._arrange_tight(1)
        self.app.processEvents()
        one = w.cond_group.sizeHint().height()
        self.assertLess(one, before - 15)                       # 1行と見出しのぶん低くなる（試験の字で 25）
        self.assertIs(w.e_evald.parentWidget(), w.evald_inline)
        for sp in (w.e_evald, w.e_blcorr, w.e_wheel, w.e_wstart, w.e_wend, w.e_worm, w.e_range, w.e_start,
                   w.e_blocks, w.e_repeats, w.e_rstart, w.e_rend, w.e_r1s, w.e_r1e, w.e_r2s, w.e_r2e, w.e_comment):
            self.assertTrue(sp.isVisibleTo(w), sp.objectName() or type(sp).__name__)
        self.assertFalse(w._rg_head.isVisibleTo(w))
        w._arrange_tight(2)
        self.app.processEvents()
        self.assertLess(w.cond_group.sizeHint().height(), one)
        w.mode_combo.setCurrentText("回転分割+再現")              # ほかのモードでは、今までの並べ方
        self.app.processEvents()
        self.assertEqual(w._cond_tight, 0)
        self.assertIsNot(w.e_evald.parentWidget(), w.evald_inline)
        self.assertTrue(w.l_evald_row.isVisibleTo(w))
        self.assertTrue(w._rg_head.isVisibleTo(w))
        w._fit_side_width()
        self.app.processEvents()
        self.assertEqual(w._cond_tight, 0)                       # 回転は詰めた並べ方にしない

    def test_work_pc_findings_20261223(self):
        """会社PCの字で描いた画面で見つかった3つ: 末尾つきの機番が切れる・保存する名前が2行に折れる・数字の欄が要る高さより低い。"""
        w = self.w
        w.e_machine.setText("266492CRY")
        self.app.processEvents()
        fm = w.e_machine.fontMetrics()
        self.assertGreaterEqual(w.e_machine.minimumWidth(), fm.horizontalAdvance("266492CRY") + 12)
        self.assertEqual(w.lbl_save_name.text(), "保存する名前: 266492CRY（末尾 CRY 付き）")
        w._fit_side_width()
        for sp in w.cond_group.findChildren(QtWidgets.QAbstractSpinBox):
            self.assertGreaterEqual(sp.minimumHeight(), sp.sizeHint().height())
        w.mode_combo.setCurrentText("回転再現性")
        self.assertIn("再現性", w._plot_hints[0].text())

    def test_combined_conditions_fold_to_two_columns_when_too_tall(self):
        """分割+再現の測定条件が縦に入りきらない時は、再現の4つの欄を横2×縦2にして、縦の動かし棒を出さない
        （会社PCの字で 39 足りず、測定順の③④が隠れた。2026-12-23）。"""
        w = self.w
        w.resize(1280, 630)
        w.mode_combo.setCurrentText("回転分割+再現")
        for _ in range(30):
            self.app.processEvents()
        if w.cond_group.sizeHint().height() > w.cond_scroll.height() and w._rg_stacked:
            self.fail("縦に入りきらないのに、再現の欄が縦4のまま")
        self.assertFalse(w._rg_stacked)
        for ed in (w.e_blocks, w.e_repeats, w.e_rstart, w.e_rend):
            self.assertTrue(ed.isVisibleTo(w))
            self.assertEqual(ed.width(), max(70, w._spin_w[0] - 20))      # 字で測った幅（字が大きいと広い）
        self.assertLessEqual(w.side_col.width(), 330)
        self.assertEqual(w.plot_rep.getAxis("bottom").labelText, "回数")

    def test_ng_series_are_read_from_red_cells(self):
        w = self.w
        self.measure_all()
        self.assertEqual(w._ng_series(), [])
        from PySide6 import QtGui
        t = w.table_series
        row = next(i for i in range(t.rowCount()) if t.item(i, 0) and t.item(i, 0).text().strip() == "ウォーム CCW")
        t.item(row, 1).setForeground(QtGui.QColor("#dc2626"))
        self.assertEqual(w._ng_series(), ["worm_ccw"])
        dlg = self.G.PartialRemeasureDialog(w)
        self.assertEqual(dlg.selected(), ["worm_ccw"])            # 規格から外れた系列に、先に印が付く
        dlg.close()


class TestRepeatGraphLikeOldSoftware(unittest.TestCase):
    """再現性のグラフは今までのソフトと同じ表示（2026-12-23 ゆうさん「同じ表示にできるように直して」「印刷も含め」）:
    横=測った順の通し番号（4か所×7回 → 1〜28）、CW=○・CCW=×。前は横が角度で、同じ角度の7点が縦に重なった。"""

    def test_x_is_the_running_count(self):
        import nd287_app.gui as G
        pts = [0.0, 90.0, 180.0, 270.0]
        data = {(d, i): [a + (j + 1) / 3600.0 for j in range(7)] for i, a in enumerate(pts) for d in ("cw", "ccw")}
        xy = G.rep_scatter_xy(pts, data)
        self.assertEqual(sorted(xy["cw"][0]), list(range(1, 29)))
        self.assertEqual(sorted(xy["ccw"][0]), list(range(1, 29)))
        got = dict(zip(xy["cw"][0], xy["cw"][1]))
        self.assertAlmostEqual(got[1], 1.0, places=6)
        self.assertAlmostEqual(got[7], 7.0, places=6)
        self.assertAlmostEqual(got[22], 1.0, places=6)             # 22回目 = 4か所目（270°）の1回目
        self.assertEqual(G.rep_curve_style("cw")["symbol"], "o")
        self.assertIsNone(G.rep_curve_style("cw")["symbolBrush"])  # ○（中は空）
        self.assertEqual(G.rep_curve_style("ccw")["symbol"], "x")

    def test_lm_min_max_are_the_same_numbers_as_the_rs_file(self):
        """位置ごとの LM と MIN・MAX は .RS（今までのソフトの表）と同じ計算。"""
        import random
        from nd287_app.analysis import repeatability_summary
        from nd287_app import rs_format
        rnd = random.Random(3)
        pts = [0.0, 90.0, 180.0, 270.0]
        data = {(d, i): [(a + rnd.uniform(-5, 5) / 3600.0) % 360.0 for _ in range(7)]
                for i, a in enumerate(pts) for d in ("cw", "ccw")}
        rsum = repeatability_summary(pts, data)
        lines = rs_format.format_rs(rs_format.data_to_rs_doc(pts, data, model="X")).split("\r\n")
        total, bl_min, bl_max = lines[3].split(",")
        self.assertEqual(rs_format._f1(rsum["overall"]), total)
        self.assertEqual(rs_format._f1(rsum["bl_min"]), bl_min)
        self.assertEqual(rs_format._f1(rsum["bl_max"]), bl_max)
        for i, b in enumerate(rsum["blocks"]):
            self.assertEqual(rs_format._f1(b["lm"]), lines[4 + i].split(",")[3])

    def test_axis_shows_count_and_block_angles(self):
        import pyqtgraph as pg
        import nd287_app.gui as G
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        plot = pg.PlotWidget()
        plot.resize(900, 300)
        plot.show()
        app.processEvents()
        pts = [0.0, 90.0, 180.0, 270.0]
        data = {(d, i): [a] * 7 for i, a in enumerate(pts) for d in ("cw", "ccw")}
        G.rep_axis(plot, pts, data)
        self.assertEqual(plot.getAxis("bottom").labelText, "回数")
        major = plot.getAxis("bottom")._tickLevels[0]
        self.assertEqual([lab for _x, lab in major], [str(i) for i in range(1, 29)])     # 幅があれば 1〜28 を全部
        self.assertEqual([lab for _x, lab in plot.getAxis("top")._tickLevels[0]], ["0°", "90°", "180°", "270°"])
        self.assertEqual([ln.value() for ln in plot._rep_lines], [7.5, 14.5, 21.5])      # 区切りの線
        plot.resize(260, 200)
        app.processEvents()
        G.rep_axis(plot, pts, data)
        labs = [lab for _x, lab in plot.getAxis("bottom")._tickLevels[0]]
        self.assertLess(len(labs), 28)
        self.assertEqual(labs[-1], "28")                           # 狭くても最後の回の番号は出る
        nums = [int(x) for x in labs]
        self.assertEqual(len({b - a for a, b in zip(nums, nums[1:])}), 1)      # 番号は同じ間隔でそろう
        lo, hi = plot.getViewBox().viewRange()[0]
        self.assertLessEqual(lo, 0.01)
        self.assertGreaterEqual(hi, 28.99)                         # 両端の点が枠にかからない
        G.rep_axis_off(plot)
        self.assertEqual(plot.getAxis("bottom").labelText, "指令角度")
        self.assertEqual(plot._rep_lines, [])
        plot.close()
        plot.deleteLater()
        app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)


if __name__ == "__main__":
    unittest.main()
