"""CARTO通しの窓の新しい見た目（設計 窓の見た目の設計し直し 2・3・7-1章）。
中の処理は変えていない（通しの試験は test_carto_whole）。ここでは、流れから窓へ段の進みが届くこと・段の一覧と帯の出方・大きさ・小さい画面を見る。"""
import unittest

from PySide6 import QtGui, QtWidgets

from nd287_app import carto_dialog as D
from nd287_app import carto_flow as F
from nd287_app import carto_run
from nd287_app import window_parts as WP
from tests.test_carto_whole import Base, FakeCap, World


class TestProgressHook(unittest.TestCase):
    def test_point_total_and_place_of_repeat(self):
        self.assertEqual(F.point_total(carto_run.tilt_wheel(-40, 130, 5)), 70)       # 35 ターゲット × 往復
        c = carto_run.repeat(4, 7)                                                   # 4か所 × 7回 × 往復（2026-12-22 ゆうさん「どこまで進んでるのかわからない」）
        self.assertEqual(F.point_total(c), 56)
        self.assertEqual([F.repeat_place(c, n) for n in (0, 1, 2, 3, 14, 15, 56)],
                         ["", "0° の 1/7回目", "0° の 1/7回目", "0° の 2/7回目", "0° の 7/7回目", "90° の 1/7回目", "270° の 7/7回目"])
        self.assertEqual(F.repeat_place(carto_run.wheel(10), 3), "")
        self.assertIsNone(F.point_total(None))


class TestWindowFollowsRun(Base):
    def run_through(self, w=None):
        w = w or World()
        d = self.make(w)
        events = []
        d.stage.connect(lambda *a: events.append(a))
        err = self.start(d, w)
        return d, w, events, err

    def test_stages_go_now_then_done_in_order_and_all_end_done(self):
        d, w, events, err = self.run_through()
        self.assertIsNone(err, d.said_log[-5:])
        keys_now = [k for k, ev, n, t in events if ev == "now"]
        self.assertEqual(keys_now[:2], ["send", "ref"])
        for k in ("wheel", "worm", "repeat"):
            self.assertIn(k, keys_now)
        self.assertLess(keys_now.index("wheel"), keys_now.index("worm"))
        self.assertLess(keys_now.index("worm"), keys_now.index("repeat"))
        for k in ("send", "ref", "align", "wheel", "worm", "repeat"):
            self.assertEqual(d.stages.state_of(k), "done", k)

    def test_wheel_points_are_counted_with_total(self):
        d, w, events, err = self.run_through()
        points = [(n, t) for k, ev, n, t in events if k == "wheel" and ev == "points"]
        self.assertTrue(points)
        self.assertTrue(all(t == F.point_total(d.chosen()[0][0]) for _n, t in points))
        self.assertGreater(max(n for n, _ in points), 1)

    def test_failure_marks_the_stage_red_and_shows_the_two_buttons(self):
        w = World()
        w.fail_if = lambda x: (x.sent_log.count("measure") == 1 and x.section == 1) or (x.sent_log.count("measure") == 2 and x.section == 0)
        d = self.make(w)
        err = self.start(d, w)
        self.assertIsNotNone(err)
        d._on_failed(str(err))               # 本番では _run の except が出す
        self.assertEqual(d.stages.state_of("worm"), "fail")
        self.assertEqual(d.stages.state_of("wheel"), "done")
        self.assertFalse(d.fail_row.isHidden())
        self.assertTrue(d.now_band.text().startswith("ウォームで止まりました"), d.now_band.text())      # どの段で何が起きたか
        self.assertNotEqual(d.stages.rows["worm"]["detail"].text(), "止まりました")                    # 段の行には短い種類
        self.assertNotEqual(d.b_start.objectName(), "primary")                                         # 止まっている間の主ボタンは「失敗した段だけやり直す」だけ
        self.assertEqual(d.now_band.kind, "fail")
        # 押すと今までの「失敗した段だけ」「最初から」と同じ物が動く
        called = []
        d.start = lambda checked=False, retry=None: called.append(retry)
        d.b_retry_step.clicked.disconnect()
        d.b_retry_step.clicked.connect(lambda: d.start(retry="step"))
        d.b_fail_step.click()
        self.assertEqual(called, ["step"])


class TestBusy(Base):
    def test_left_groups_cannot_be_touched_while_running_and_start_is_primary_again_after_restart(self):
        w = World()
        d = self.make(w)
        d._busy(True)
        for g in (d.g_product, d.g_range, d.g_machine, d.fold.content):
            self.assertFalse(g.isEnabled())
        self.assertTrue(d.b_stop.isEnabled())
        self.assertFalse(d.b_start.isEnabled())
        d._busy(False)
        self.assertTrue(d.g_product.isEnabled())
        d._set_start_primary(False)
        d._stage_reset(None, 0)
        self.assertEqual(d.b_start.objectName(), "primary")


class TestToleranceAndStability(Base):
    """公差と安定範囲の欄（12-16 ゆうさん「後から条件によって変更できたらいい」）。偽の CARTO の欄に何を入れたかを、通しの最初から最後まで記録する。"""

    def run_through(self, set_values=None):
        put = []

        class Puts(FakeCap):
            settle = 0.5

            def set_tolerance(self, c):
                class Probe(carto_run.Capture):
                    def __init__(p):
                        p.settle = 0.5

                    def tab(p, node): pass

                    def _need(p, *a, **k):
                        return type("E", (), {"rect": lambda s: (100, 0, 200, 20)})()

                    def _put(p, label, value, x):
                        put.append((label, value))
                Probe().set_tolerance(c)

        w = World()
        d = self.make(w)
        d._capture = lambda settle: Puts(w)
        if set_values:
            set_values(d)
        err = self.start(d, w)
        self.assertIsNone(err, d.said_log[-5:])
        self.assertEqual(len(w.saved), len(d.titles()))
        return d, put

    def test_unchanged_puts_the_same_as_before(self):
        d, put = self.run_through()
        auto = [f"{c.tolerance:g}" for c in d.chosen()[0]]
        self.assertEqual([v for k, v in put if k == "公差"], auto)
        self.assertEqual([k for k, _ in put], ["公差", "安定時間"] * len(auto))       # 安定範囲の欄には触らない
        self.assertEqual((d.s_tol.text(), d.s_stab.value()), ("自動", 0.001))
        self.assertNotIn("公差", d.fold.summary.text())

    def test_hand_set_values_go_to_every_stage_and_are_kept(self):
        def set_values(d):
            d.s_tol.setValue(0.02)
            d.s_stab.setValue(0.002)
        d, put = self.run_through(set_values)
        n = len(d.titles())
        self.assertEqual(put, [("公差", "0.02"), ("安定時間", "0.5"), ("安定範囲", "0.002")] * n)
        self.assertIn("公差0.02°", d.fold.summary.text())
        self.assertIn("安定範囲0.002°", d.fold.summary.text())
        again = D.CartoRunDialog(None, dict(d.settings), "RT-283,F", "117073")        # 次に開いた時も同じ値
        self.addCleanup(again.close)
        self.assertEqual((again.s_tol.value(), again.s_stab.value()), (0.02, 0.002))

    def test_stability_put_back_after_returning_to_the_first_value(self):
        def set_values(d):
            d.s_stab.setValue(0.005)
            d.s_stab.setValue(0.001)
        _d, put = self.run_through(set_values)
        self.assertEqual({v for k, v in put if k == "安定範囲"}, {"0.001"})           # CARTO に残った 0.005 を戻す


class TestLayout(unittest.TestCase):
    def make(self, tilt=True, loop="セミクロ"):
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        d = D.CartoRunDialog(None, {}, "RT-283,F", "117073")
        d.c_kind.setCurrentText("傾斜" if tilt else "回転")
        d.c_loop.setCurrentText(loop)
        self.addCleanup(d.close)
        return d

    def test_size_fits_work_pc_usable_area(self):
        d = self.make()
        self.assertLessEqual(d.minimumSizeHint().height(), WP.MAX_H)
        self.assertLessEqual(d.minimumSizeHint().width(), 1280)

    def test_only_one_primary_button_shown(self):
        d = self.make()
        shown = [b for b in d.findChildren(QtWidgets.QPushButton) if b.objectName() == "primary" and b.isVisibleTo(d)]
        self.assertEqual(shown, [d.b_start])

    def test_conditions_fold_hides_the_waits_by_default_and_shows_a_summary(self):
        d = self.make()
        self.assertFalse(d.fold.is_open())
        self.assertTrue(d.s_settle.isHidden() or not d.s_settle.isVisibleTo(d))
        self.assertIn("安定", d.fold.summary.text())
        d.fold.set_open(True)
        self.assertTrue(d.s_settle.isVisibleTo(d))

    def test_stage_rows_follow_the_conditions(self):
        d = self.make(tilt=True, loop="セミクロ")
        self.assertEqual([k for k, _ in d.stages.stages if d.stages.rows[k]["visible"]],
                         ["send", "ref", "align", "wheel", "worm", "repeat", "import"])
        d.c_loop.setCurrentText("フルクロ")                       # フルクロの傾斜はウォームを測らない
        self.assertFalse(d.stages.rows["worm"]["visible"])
        self.assertEqual(d.stages.rows["repeat"]["n"], 5)          # 番号は振り直す
        d.c_kind.setCurrentText("回転")
        d.x_launch.setChecked(True)
        self.assertFalse(d.stages.rows["send"]["visible"])         # アプリが起動する時は、送るのも自動
        d.x_launch.setChecked(False)
        self.assertTrue(d.stages.rows["send"]["visible"])          # 人が起動する時は「送る…」を見せる
        self.assertTrue(d.stages.rows["wheel"]["visible"])

    def test_open_fold_does_not_push_the_buttons_off_the_screen(self):
        """12-22 会社PC 150%: 開くと窓が 666 に伸び、題の帯を足すと使える高さ 672 を超えた。"""
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        before = app.font()
        self.addCleanup(app.setFont, before)
        big = QtGui.QFont(before)
        big.setPointSize(11)                       # 欄が高くなる字でも、開いた時に窓が伸びないこと
        app.setFont(big)
        d = self.make()
        d.show()
        d.fold.set_open(True)
        QtWidgets.QApplication.processEvents()
        self.assertLessEqual(d.minimumSizeHint().height(), WP.MAX_H)
        self.assertLessEqual(d.height(), WP.MAX_H)

    def test_left_column_width_is_the_same_open_or_closed(self):
        d = self.make()
        d.show()
        QtWidgets.QApplication.processEvents()
        closed = d.g_product.width()
        right_closed = d.stages.mapTo(d, d.stages.rect().topLeft()).x()
        d.fold.set_open(True)
        QtWidgets.QApplication.processEvents()
        self.assertEqual(d.g_product.width(), closed)
        self.assertEqual(d.stages.mapTo(d, d.stages.rect().topLeft()).x(), right_closed)

    def test_header_shows_model_machine_and_tail(self):
        d = self.make()
        self.assertIn("RT-283,F", d.lbl_title.text())
        self.assertIn("117073TY", d.lbl_title.text())
        self.assertIn("傾斜", d.lbl_cond.text())

    def test_now_band_font_does_not_grow_every_time(self):
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        band = WP.NowBand()
        band.show_text("a", "now")
        h = band.sizeHint()
        for _ in range(10):
            band.show_text("a", "now")
        self.assertEqual(band.sizeHint(), h)                       # 12-21: font() を読み足して 1回ごとに大きくなった


class TestMiniPanel(unittest.TestCase):
    def test_mini_is_small_and_shows_bar_only_for_the_current_stage(self):
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        stages = D.CartoRunDialog.STAGES
        m = WP.MiniPanel(stages, {})
        self.addCleanup(m.close)
        self.assertEqual((m.width(), m.height()), WP.MiniPanel.SIZE)
        states = {k: ("done", "", 0, None) for k, _ in stages[:3]}
        states["wheel"] = ("now", "", 34, 70)
        m.set_state(states, "RT-283,F", "ホイールを測っています", "now")
        self.assertEqual(m.bar_text.text(), "34 / 70 点")
        self.assertFalse(m.bar.isHidden())
        m.set_state({k: ("done", "", 0, None) for k, _ in stages}, "", "終わり", "done")
        self.assertTrue(m.bar.isHidden())

    def test_carto_stays_in_front_while_mini_is_shown(self):
        """2026-12-22 ゆうさん「始めるときCarto画面にしておいて」: 起動待ちの文でアプリの窓が CARTO を隠さない。"""
        import types
        for shown, want in ((True, 0), (False, 1)):
            raised = []
            me = types.SimpleNamespace(_mini=types.SimpleNamespace(isVisible=lambda: shown), raise_=lambda: raised.append(1), activateWindow=lambda: None)
            D.CartoRunDialog._show_if_start(me, "機械の起動ボタンを押してください")
            self.assertEqual(len(raised), want)

    def test_position_is_remembered(self):
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        st = {}
        m = WP.MiniPanel(D.CartoRunDialog.STAGES, st)
        self.addCleanup(m.close)
        m.place(); m.show(); m.move(30, 40)
        self.assertEqual(st["carto_mini_pos"], [30, 40])


if __name__ == "__main__":
    unittest.main()


class TestStageSwitchClearsOldRun(Base):
    def test_switch_full_to_semi_clears_done_and_log(self):
        w = World()
        d = self.make(w)
        err = self.start(d, w)
        self.assertIsNone(err, d.said_log[-5:])
        self.assertEqual(d.stages.state_of("wheel"), "done")
        d.log.appendPlainText("前の記録")
        d.set_stage("セミクロ" if d.c_loop.currentText() != "セミクロ" else "フルクロ", d.c_kind.currentText() == "傾斜")
        self.assertNotEqual(d.stages.state_of("wheel"), "done")
        self.assertEqual(d.log.toPlainText(), "")
