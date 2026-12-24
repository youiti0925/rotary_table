# -*- coding: utf-8 -*-
"""機械につながない CARTO 通しの画面部品（打つプログラムの札・試し・失敗の窓）。2026-12-23。"""
import os
import tempfile
import unittest
from dataclasses import replace
from unittest import mock

from PySide6 import QtWidgets

from nd287_app import carto_app, carto_dialog as D, carto_nc_subs as S, carto_offline_ui as U, carto_run as R
from tests.test_carto_offline import OfflineCarto
from tests.test_carto_whole import Clock, patch_time

SECS = [R.wheel(10), R.worm(10, 10)]


def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def make(axis, reverse):
    return S.build(SECS, axis=axis, reverse=reverse)


def panel(maker, **kw):
    w = QtWidgets.QWidget()
    p = U.CartoProgramPanel(maker, QtWidgets.QVBoxLayout(w), **kw)
    p._holder = w
    return p


class TestPanel(unittest.TestCase):
    def setUp(self):
        app()

    def test_no_axis_shows_nothing_to_type(self):
        p = panel(make)
        self.assertIsNone(p.progset)                       # 軸を選ぶまで、プログラムは出さない（勝手に決めない）
        self.assertFalse(p.all_checked())

    def test_axis_makes_cards_and_all_checked_needs_every_mark(self):
        p = panel(make)
        seen = []
        p.changed.connect(lambda: seen.append(1))
        p.set_axis("b")
        self.assertEqual(p.axis(), "B")
        self.assertEqual(len(p.progset.progs), 11)
        self.assertTrue(all("G00B" in "".join(x.lines) for x in p.progset.progs if x.number == 7901))
        self.assertEqual(len(p._checks), 11)
        self.assertFalse(p.all_checked())
        for cb in p._checks:
            cb.setChecked(True)
        self.assertTrue(p.all_checked())
        p.x_rev.setChecked(True)                           # 向きを変えると札が作り直され、印は消える
        self.assertTrue(p.progset.reverse)
        self.assertFalse(p.all_checked())

    def test_error_is_shown_not_raised(self):
        bad = lambda a, r: S.build([replace(R.worm(1, 5), read=True)], axis=a)          # noqa: E731
        p = panel(bad, axis="A")
        self.assertIsNone(p.progset)

    def test_texts_have_purpose_and_no_internal_words(self):
        p = panel(make, axis="A")
        text = U.counts_text(p.progset) + U.NOTE_TYPING + U.NOTE_BLUE + U.NOTE_TYPO + U.print_html(p.progset)
        self.assertIn("全部で 11 本", text)
        for bad in ("kind", "None", "M00"):
            self.assertNotIn(bad, text)
        self.assertEqual(U.card_title(0, p.progset.progs[0]).split()[0], "①")

    def test_dialog_opens_and_returns_axis(self):
        dlg = U.CartoProgramDialog(make, axis="C")
        self.assertEqual(dlg.panel.axis(), "C")
        dlg.close()


class TestTrial(unittest.TestCase):
    def setUp(self):
        app()
        self.dlg = U.TrialDialog(make("A", False))

    def test_buttons_wait_for_the_angle(self):
        self.assertFalse(self.dlg.b_ok.isEnabled())
        self.dlg.e_angle.setText("12.5")
        self.assertTrue(self.dlg.b_ok.isEnabled())
        self.assertEqual(self.dlg.angle(), 12.5)

    def test_two_steps_then_accept(self):
        self.dlg.e_angle.setText("0")
        self.assertIn("O7991", self.dlg.lbl_head.text())
        self.dlg.b_ok.click()
        self.assertEqual(self.dlg.result(), 0)
        self.assertIn("O7992", self.dlg.lbl_head.text())
        self.assertIn("4°", self.dlg.lbl_head.text())
        self.dlg.b_ok.click()
        self.assertEqual(self.dlg.result(), QtWidgets.QDialog.Accepted)

    def test_wrong_axis_and_no_move_keep_a_way_forward(self):
        self.dlg.e_angle.setText("0")
        self.dlg.b_ok.click()                                # 2つめまで進んでから別の軸が動いたら、1つめからやり直す
        self.assertEqual(self.dlg.step, 2)
        self.dlg.b_wrong.click()
        self.assertEqual(self.dlg.step, 1)
        self.assertIn("軸の文字が違います", self.dlg.lbl_result.text())
        self.assertTrue(self.dlg.b_ok.isEnabled())           # もう一回試せる（行き止まりにしない）
        self.dlg.b_none.click()
        self.assertIn("オーバーライド", self.dlg.lbl_result.text())
        self.assertTrue(self.dlg.b_quit.isEnabled())

    def test_there_is_no_skip_button(self):
        names = [b.text() for b in self.dlg.findChildren(QtWidgets.QPushButton)]
        self.assertFalse([n for n in names if "飛ばす" in n or "省" in n])


class TestFailureDialog(unittest.TestCase):
    def setUp(self):
        app()

    def test_retry_and_quit_codes(self):
        d = U.FailureDialog(failed_ja="ウォーム", detail="データ途切れ", angle=12.0, saved_ja=["ホイール"], retry_ja="ウォーム", retry_number=7922)
        self.assertIn("ホイールは保存してあります", d.findChildren(QtWidgets.QLabel)[2].text())
        self.assertIn("O7922", d.findChildren(QtWidgets.QLabel)[2].text())
        self.assertIn("12°", d.lbl.text())
        d.b_retry.click()
        self.assertEqual(d.result_code, "retry")
        d2 = U.FailureDialog(failed_ja="ウォーム", detail="", angle=None, saved_ja=[], retry_ja="ウォーム", retry_number=7922, repeated=True)
        self.assertIn("2回続けて", d2.findChildren(QtWidgets.QLabel)[0].text())
        self.assertIn("もう一度測り直す", d2.b_retry.text())
        d2.b_quit.click()
        self.assertEqual(d2.result_code, "quit")


class TestRunDialogOffline(unittest.TestCase):
    def make(self, cap):
        app()
        d = D.CartoRunDialog(None, {"carto_wait": "dwell"}, "RBS-250", "100001")
        d.c_kind.setCurrentText("回転")
        d.c_loop.setCurrentText("セミクロ")
        d.e_axis.setText("A")
        d.x_offline.setChecked(True)
        d.said_log = []
        d.said.connect(d.said_log.append)
        d._run = lambda work, hands_off=False: work()
        d._confirm = lambda text: True
        d._capture = lambda settle: cap
        d._export_work = lambda: None
        self.addCleanup(d.close)
        return d

    def go(self, d, clk, **kw):
        restore = patch_time(clk)
        self.addCleanup(restore)
        cwd, tmp = os.getcwd(), tempfile.mkdtemp()
        os.chdir(tmp)
        self.addCleanup(lambda: os.chdir(cwd))
        with mock.patch.object(carto_app, "open_explore", lambda **k: None), mock.patch.object(carto_app, "open_capture", lambda **k: None), \
                mock.patch.object(carto_app, "close_all", lambda **k: None):
            try:
                d.start(**kw)
            except Exception:
                pass
        restore()

    def test_view_button_is_enabled_and_labelled(self):
        d = self.make(OfflineCarto(Clock()))
        self.assertEqual(d.b_send.text(), "見る・印刷…")
        self.assertTrue(d.b_send.isEnabled())
        self.assertIn("見る", d.stages.rows["send"]["title"].text())
        d.x_offline.setChecked(False)
        self.assertEqual(d.b_send.text(), "送る…")
        self.assertEqual(d.stages.rows["send"]["title"].text(), "プログラムを機械へ送る")

    def test_subs_make_follows_the_window_conditions(self):
        d = self.make(OfflineCarto(Clock()))
        ps = d._subs_make("A", False)
        self.assertEqual(ps.main, int(d.s_number.value()))
        self.assertEqual(ps.sections, len(d.sections()))

    def test_start_is_stopped_when_the_trial_is_cancelled(self):
        clk = Clock()
        cap = OfflineCarto(clk)
        d = self.make(cap)
        d._offline_trial = lambda: False
        self.go(d, clk)
        self.assertEqual(cap.saved, [])
        self.assertEqual(cap.reference_n, 0)

    def test_trial_runs_before_a_new_measurement_but_not_before_a_re_measure(self):
        clk = Clock()
        d = self.make(OfflineCarto(clk))
        calls = []
        d._offline_trial = lambda: calls.append(1) or True
        self.go(d, clk)
        self.assertEqual(len(calls), 1)
        clk2 = Clock()
        d2 = self.make(OfflineCarto(clk2))
        calls2 = []
        d2._offline_trial = lambda: calls2.append(1) or True
        d2.c_from.setCurrentIndex(1)
        self.go(d2, clk2, retry="step")
        self.assertEqual(calls2, [])

    def _fake_trial(self, shown):
        class Fake:
            def __init__(self, progset, show_programs=None, parent=None): shown.append(progset.main)
            def exec(self): return QtWidgets.QDialog.Accepted
            def angle(self): return 3.0
        return mock.patch.object(U, "TrialDialog", Fake)

    def test_trial_is_skipped_the_second_time_the_same_day_axis_number_and_direction(self):
        """2026-12-24 ゆうさん: 5台続けて測る。測り直し・2台目以降で、同じ条件の試しを聞き直さない。軸・番号・向き・日が変われば聞く。"""
        shown = []
        d = self.make(OfflineCarto(Clock()))
        with self._fake_trial(shown):
            self.assertTrue(d._offline_trial())
            self.assertEqual(len(shown), 1)
            self.assertTrue(d._offline_trial())                                   # 同じ条件: 聞かない
            self.assertEqual(len(shown), 1)
            self.assertEqual(d._offline_angle, 3.0)
            self.assertTrue(any("試しは飛ばします" in t for t in d.said_log))
            d.e_axis.setText("B")                                                 # 軸が変わった
            d._offline_trial()
            self.assertEqual(len(shown), 2)
            d._offline_trial()
            self.assertEqual(len(shown), 2)
            d.settings["carto_offline_reverse"] = True                            # 向きが変わった
            d._offline_trial()
            self.assertEqual(len(shown), 3)
            d.s_number.setValue(d.s_number.value() - 10)                          # 番号が変わった
            d._offline_trial()
            self.assertEqual(len(shown), 4)
            key = d.settings["carto_trial_ok"]
            key["date"] = "2000-01-01"                                            # 日が変わった
            d._offline_trial()
            self.assertEqual(len(shown), 5)

    def test_measuring_with_points_counts_as_a_passed_trial(self):
        shown = []
        d = self.make(OfflineCarto(Clock()))
        d._offline_angle = 2.0                                                    # 前に通した試しの角度
        d._on_stage("wheel", "points", 5, 74)                                     # 同じプログラムで点が入った
        with self._fake_trial(shown):
            self.assertTrue(d._offline_trial())
        self.assertEqual(shown, [])
        self.assertEqual(d._offline_angle, 2.0)

    def test_whole_run_names_the_main_program_once(self):
        clk = Clock()
        cap = OfflineCarto(clk)
        d = self.make(cap)
        d._offline_trial = lambda: True
        self.go(d, clk)
        asks = [t for t in d.said_log if t.startswith("機械の起動ボタンを押してください")]
        self.assertEqual(len(asks), 1)
        self.assertIn(f"O{int(d.s_number.value())}＝通しの本体", asks[0])
        self.assertTrue(any("機械は 150 秒止まります" in t for t in d.said_log))      # 段のあいだは故障ではないと知らせる

    def test_re_measure_uses_the_stage_only_program_and_asks_each_stage(self):
        clk = Clock()
        cap = OfflineCarto(clk)
        d = self.make(cap)
        d._offline_trial = lambda: True
        d.c_from.setCurrentIndex(1)                                    # ウォームから（ホイールは保存済みの想定）
        self.go(d, clk, retry="step")
        asks = [t for t in d.said_log if t.startswith("機械の起動ボタンを押してください")]
        n = int(d.s_number.value())
        self.assertEqual(len(asks), 2)                                 # ウォーム・再現性を、1つずつ起動する
        self.assertIn(f"O{n + 2}＝ウォームだけ", asks[0])
        self.assertIn(f"O{n + 3}＝再現性だけ", asks[1])
        self.assertEqual(cap.saved, d.titles()[1:])

    def test_failure_window_retry_and_quit(self):
        clk = Clock()
        d = self.make(OfflineCarto(clk))
        d.stages.set_state("wheel", "done")
        d.stages.set_state("worm", "fail")
        started = []
        d.start = lambda **k: started.append(k)
        exported = []
        d.export = lambda: exported.append(d._export_limit)

        def fake(code):
            def _exec(self_):
                self_.result_code = code
                return 1
            return _exec
        with mock.patch.object(U.FailureDialog, "exec", fake("retry")):
            d._offline_failed("worm", "data_loss", {"point": 12})
        self.assertEqual(started, [{"retry": "step"}])
        self.assertEqual(d.c_from.currentIndex(), 1)
        with mock.patch.object(U.FailureDialog, "exec", fake("quit")):
            d._offline_failed("worm", "data_loss", None)
        self.assertEqual(exported, [1])                                # 保存した段（ホイール）だけ取り込む
        self.assertEqual(d._offline_fails[1], 2)                       # 同じ段の2回目は「2回続けて」

    def test_failure_window_not_shown_when_connected(self):
        d = self.make(OfflineCarto(Clock()))
        d.x_offline.setChecked(False)
        shown = []
        d._offline_failed = lambda *a: shown.append(a)
        d.stages.set_state("wheel", "now")
        d._fail_info = ("data_loss", None)
        d._on_failed("x")
        app().processEvents()
        self.assertEqual(shown, [])

    def test_sign_turns_green_only_when_offline(self):
        d = self.make(OfflineCarto(Clock()))
        d._offline_sign("機械の起動ボタンを押してください（プログラムは O7920＝通しの本体）")
        self.assertEqual(d.now_band.kind, "done")
        self.assertTrue(any("早送りのオーバーライド" in t for t in d.log.toPlainText().splitlines()))
        d.x_offline.setChecked(False)
        d.now_band.show_text("x", "now")
        d._offline_sign("機械の起動ボタンを押してください")
        self.assertEqual(d.now_band.kind, "now")


class TestConnectedUnchanged(unittest.TestCase):
    def test_connected_window_has_no_offline_changes(self):
        app()
        d = D.CartoRunDialog(None, {"carto_wait": "dwell"}, "RBS-250", "100001")
        self.addCleanup(d.close)
        self.assertFalse(d.x_offline.isChecked())
        self.assertEqual(d.b_send.text(), "送る…")
        self.assertTrue(d.b_send.isEnabled())



class TestAxisButtonColor(unittest.TestCase):
    def test_selected_axis_button_has_checked_style(self):
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        from nd287_app import carto_nc_subs as CS, carto_run as R
        dlg = U.CartoProgramDialog(lambda a, r: CS.build([R.wheel(10)], axis=a, reverse=r), axis="A", parent=None)
        self.addCleanup(dlg.close)
        b = dlg.panel._axis_btns["A"]
        self.assertTrue(b.isChecked())
        self.assertIn(":checked", b.styleSheet())


if __name__ == "__main__":
    unittest.main()
