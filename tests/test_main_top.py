# -*- coding: utf-8 -*-
"""測定の画面の上の2段（2026-11-25 作り直し・案A。nd287_app/main_top.py）。

利用者: 「上のあたりは後から無理やり足した感じで見づらい」。作り直す前は、幅 1366 の画面で
「設定」「ヘルプ」が右にはみ出して見えなかった。ここで見ているのは:
- 右上の3つ（はじめてモード・設定・ヘルプ）が、狭い幅・大きい字でも必ず窓の中にあること
- 入りきらないボタンは「その他」の中へ移り、無くならないこと
- 帯の文は短い文（short）で、長い文（text）は残っていること
"""
import copy
import os
import shutil
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nd287_app import flow_guide


class TestShortText(unittest.TestCase):
    def test_every_case_has_short_and_full_text(self):
        cases = [
            dict(),
            dict(machine_host="192.168.1.1"),
            dict(machine_done=True),
            dict(machine_done=True, nd_ok=True, missing=("型式", "機番")),
            dict(machine_done=True, nd_ok=True, mode="回転分割", programs=(100,)),
            dict(capturing=True, count=(3, 96)),
            dict(finished=True, ng=5, has_spec=True),
            dict(finished=True, has_spec=True),
            dict(finished=True),
            dict(finished=True, saved=True, next_mode="回転再現性"),
            dict(finished=True, saved=True, saved_path="x.BS"),
        ]
        for kw in cases:
            g = flow_guide.main_flow(**kw)
            self.assertTrue(g["short"], kw)
            self.assertTrue(g["text"], kw)
            self.assertLessEqual(len(g["short"]), len(g["text"]) + 5, kw)
            self.assertLessEqual(len(g["short"]), 80, kw)

    def test_short_keeps_the_numbers(self):
        g = flow_guide.main_flow(capturing=True, count=(3, 96), programs=(100,))
        self.assertIn("3／96", g["short"])
        self.assertIn("O0100", g["short"])
        g = flow_guide.main_flow(finished=True, ng=5, has_spec=True)
        self.assertIn("5 件", g["short"])


class TestTopRows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.mkdtemp()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def _window(self, width, pt=None):
        from PySide6 import QtWidgets
        from nd287_app import gui as G
        from nd287_app import themes
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self._font = self.app.font()
        self._qss = self.app.styleSheet()
        themes.apply_font(self.app, pt or 7)
        themes.apply_theme(self.app, themes.DEFAULT_THEME)
        st = copy.deepcopy(DEFAULTS)
        st.update(focas_auto_find=False, save_root=str(Path(self._tmp) / "save"), bs_save_root="",
                  webapp_sync_enabled=False)
        w = G.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        w.flow_timer.stop()
        w.resize(width, 700)
        w.show()
        for _ in range(5):
            self.app.processEvents()
        w._fit_top()
        for _ in range(5):
            self.app.processEvents()
        self.addCleanup(self._close, w)
        return w

    def _close(self, w):
        w.flow_timer.stop()
        w.close()
        w.deleteLater()
        self.app.setFont(self._font)
        self.app.setStyleSheet(self._qss)
        self.app.processEvents()

    def _right_edge(self, w, button):
        return button.mapTo(w, button.rect().topRight()).x()

    def test_groups_are_in_work_order(self):
        w = self._window(1366)
        xs = [self._right_edge(w, b) for b in (w.b_start, w.b_save, w.b_load, w.b_to_machine, w.b_tools, w.b_easy)]
        self.assertEqual(xs, sorted(xs))
        for b in (w.b_start, w.b_auto, w.b_partial, w.b_save, w.b_print, w.b_pdf, w.b_load, w.b_past, w.b_raw,
                  w.b_analysis, w.b_to_machine, w.b_alarm, w.b_tools, w.b_easy):
            self.assertTrue(b.isVisibleTo(w), b.text())

    def test_right_three_stay_inside_the_window(self):
        for width, pt in ((1366, None), (1024, None), (1366, 11), (1024, 14)):
            w = self._window(width, pt)
            for b in w.b_easy.parentWidget().findChildren(type(w.b_easy)):
                self.assertTrue(b.isVisibleTo(w), (width, pt, b.text()))
                self.assertLessEqual(self._right_edge(w, b), w.width(), (width, pt, b.text()))
            self.assertLessEqual(self._right_edge(w, w.b_tools), self._right_edge(w, w.b_easy), (width, pt))
            self._close(w)

    def test_left_buttons_fit_inside_the_scroll_area(self):
        """2026-12-12: 数えた幅が足りず、「その他」が窓の中の入れ物からはみ出していた（1366・11pt で 40 はみ出し。
        会社PCの試験では 幅1024・14pt で その他▾ とはじめてモードが重なった）。実際の並びの幅が入れ物に入ること。"""
        for width, pt in ((1366, None), (1366, 11), (1024, None)):      # 幅1024・14pt は、しまえないボタンだけでも入らない（それでも右上の3つは窓の中）
            w = self._window(width, pt)
            w.top_left.layout().activate()
            self.assertLessEqual(w.top_left.sizeHint().width(), w.top_scroll.width(), (width, pt))
            self._close(w)

    def test_buttons_that_do_not_fit_move_into_the_menu(self):
        w = self._window(1024, 14)
        hidden = [b for b, _a in w._top_overflow if not b.isVisibleTo(w)]
        self.assertTrue(hidden)
        for b, act in w._top_overflow:
            self.assertEqual(act.isVisible(), not b.isVisibleTo(w), b.text())
        texts = [a.text() for a in w.b_tools.menu().actions() if a.isVisible()]
        for b in hidden:
            self.assertIn(b.text() + "…", texts)
        # いつも外に出しておくもの
        for b in (w.b_start, w.b_save, w.b_to_machine, w.b_tools):
            self.assertTrue(b.isVisibleTo(w), b.text())

    def test_menu_keeps_what_left_the_bar(self):
        w = self._window(1366)
        def flat(m):
            out = []
            for a in m.actions():
                out.append(a.text())
                if a.menu() is not None:
                    out += flat(a.menu())
            return out
        texts = flat(w.b_tools.menu())
        for t in ("測定条件の登録（種類別）…", "今までの登録（ユーザー条件CSV・古い）…", "ピッチエラー補正…", "型式ごとに一括作成…",
                  "機械と直接つなぐ（FOCAS）…", "はじめての手順を見る…", "作業の案内を出す（上の帯）"):
            self.assertIn(t, texts)

    def test_now_button_follows_the_guide(self):
        w = self._window(1366)
        w._flow_key = None
        w._refresh_flow()
        self.assertTrue(w.b_to_machine.property("now"))
        self.assertFalse(w.b_start.property("now"))
        self.assertEqual(w.flow_steps.stage(), 0)
        w._flow_skip()
        w.e_model.setText("RWE-200"); w.e_machine.setText("T1"); w.e_operator.setText("A"); w.e_temp.setText("23.5")
        w._refresh_flow()
        self.assertTrue(w.b_start.property("now"))
        self.assertFalse(w.b_to_machine.property("now"))
        self.assertEqual(w.lbl_flow.toolTip(), flow_guide.main_flow(**w._flow_inputs())["text"])
        w.act_flow.setChecked(False)                 # 帯を隠したら、色も付けない
        self.assertFalse(w.b_start.property("now"))

    def test_chips_do_not_name_a_unit_from_the_ip(self):
        w = self._window(1366)
        w._focas_watch_host = "192.168.1.1"
        w._refresh_chips()
        self.assertIn("見えています", w.chip_machine.text())
        self.assertNotIn("号機", w.chip_machine.text())
        w._focas_watch_host = ""
        w._refresh_chips()
        self.assertIn("まだ", w.chip_machine.text())


if __name__ == "__main__":
    unittest.main()


class TestLowScreen(TestTopRows):
    """会社PC（1920×1080 を 150% 表示。使える画面 1280×672）で、窓の最低の高さが 924 になり下がはみ出した
    （2026-11-25 実機の画面写真で分かった）。低い画面では、上の2段目を1行ぶんに詰め、測定条件とグラフの
    最低の高さを下げて、窓の最低の高さを画面に入る高さまでにする。"""

    def _low(self, room=640):
        w = self._window(1280)
        w._suffix_fit_pending = False
        if w.suffix_panel.isChecked():
            w.suffix_panel.setChecked(False)      # 低い画面では _fit_suffix_panel が畳む
        w._screen_room = lambda: room
        w._fit_top()
        w._fit_cond_box()
        for _ in range(8):
            self.app.processEvents()
        w._fit_cond_box()
        w._fit_window_height()
        for _ in range(8):
            self.app.processEvents()
        return w

    def test_groups_are_in_work_order(self):
        pass                                       # 親の試験は繰り返さない

    test_right_three_stay_inside_the_window = test_buttons_that_do_not_fit_move_into_the_menu = \
        test_menu_keeps_what_left_the_bar = test_now_button_follows_the_guide = \
        test_chips_do_not_name_a_unit_from_the_ip = test_groups_are_in_work_order

    def test_minimum_height_fits_a_low_screen(self):
        w = self._low(640)
        self.assertLessEqual(w.minimumSizeHint().height(), 640)
        self.assertLess(w.plots_widget.minimumHeight(), 241)
        self.assertGreaterEqual(w.plots_widget.minimumHeight(), 110)

    def test_second_row_is_one_line_high_on_a_low_screen(self):
        w = self._low(640)
        self.assertTrue(w._flow_tight)
        self.assertEqual(w.chip_machine.text(), "機械")
        self.assertIn("つない", w.chip_machine.toolTip())          # 全部の字はマウスを乗せると出る
        self.assertEqual(w.b_flow_skip.text(), "飛ばす")
        w._refresh_flow()
        self.assertNotIn("（", w.b_flow.text())
        self.assertLessEqual(w.flow_bar.sizeHint().height(), w.b_flow.sizeHint().height() * 3)

    def test_tall_screen_keeps_the_usual_sizes(self):
        w = self._low(1000)
        self.assertFalse(w._flow_tight)
        self.assertEqual(w.plots_widget.minimumHeight(), 220)          # 3列の初期画面（2026-12-21）: グラフ縦2枚で合わせて 220
        self.assertIn("まだつないでいません", w.chip_machine.text())

    def test_empty_result_tables_do_not_leave_small_boxes(self):
        w = self._low(1000)
        w._shrink_result_tables()
        self.assertEqual(w.table_series.rowCount(), 0)
        self.assertEqual(w.table_series.height(), 0)
        self.assertTrue(w.lbl_no_result.isVisibleTo(w))
        w.fill_misc_table([("総合バックラッシ MIN", '-0.9"')])
        self.assertFalse(w.lbl_no_result.isVisibleTo(w))
        self.assertGreater(w.table_misc.height(), 0)

    def test_minimum_height_is_lowered_before_the_window_is_shown(self):
        # 2026-11-25 会社PCで測った: 出す前の最低の高さ 834 のまま最大にすると、Windows が窓を 1200×870 で出し、
        # あとで最大にし直しても中身が画面と同じ高さ（題名の帯のぶん下へずれる）になって、一番下の帯が画面の外へ出た。
        # 出す前に、最低の高さを画面に入る高さまで下げておく（run() が showMaximized の前に呼ぶ）。
        import inspect
        from PySide6 import QtWidgets
        from nd287_app import gui as G
        from nd287_app import themes
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self._font = self.app.font()
        self._qss = self.app.styleSheet()
        themes.apply_font(self.app, 7)                    # 会社PC 150% の字7pt（初めの値が12になっても、この試験は7ptの場合を見る）
        themes.apply_theme(self.app, themes.DEFAULT_THEME)
        st = copy.deepcopy(DEFAULTS)
        st.update(focas_auto_find=False, save_root=str(Path(self._tmp) / "save"), bs_save_root="",
                  webapp_sync_enabled=False)
        w = G.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        w.flow_timer.stop()
        self.addCleanup(self._close, w)
        w._screen_room = lambda: 560
        before = w.minimumSizeHint().height()
        self.assertGreater(before, 560)           # 3列の初期画面（2026-12-21）は最低の高さが 600 前後に下がった
        w.fit_before_show()
        self.assertFalse(w.isVisible())
        self.assertLessEqual(w.minimumSizeHint().height(), 560)
        self.assertLessEqual(w.minimumHeight(), 560)
        self.assertFalse(w.suffix_panel.isChecked())
        src = inspect.getsource(G.run)
        self.assertLess(src.index("fit_before_show()"), src.index("showMaximized()"))

    def test_main_window_has_no_maximum_size(self):
        # 上限が「画面の使える所」だと、Windows の最大の窓が題名の帯のぶん下へはみ出す（会社PCで 23）
        w = self._window(1280)
        self.assertEqual(w.maximumHeight(), 16777215)
        self.assertEqual(w.maximumWidth(), 16777215)

    def test_tilt_conditions_are_not_much_wider_than_rotary(self):
        # 2026-11-25 会社PC 150%: 傾斜の測定条件の必要幅 865 が見える幅 825 を超え、右（コメント・測定順・範囲）が切れた。
        # 開始角度・終了角度は縦に並べ、分割+再現の再現欄も縦に並べて、横幅を詰める。
        w = self._window(1280)
        w.mode_combo.setCurrentText("回転分割")
        self.app.processEvents()
        rot = w.cond_group.minimumSizeHint().width()
        for mode in ("傾斜分割", "傾斜分割+再現", "回転分割+再現"):
            w.mode_combo.setCurrentText(mode)
            self.app.processEvents()
            self.assertLessEqual(w.cond_group.minimumSizeHint().width(), rot + 60, mode)
        w.mode_combo.setCurrentText("回転再現性")
        self.app.processEvents()
        self.assertTrue(w._rg_stacked)                        # 左の列は細いので、再現の欄はいつも縦（2026-12-21 初期画面）
        w.mode_combo.setCurrentText("傾斜分割+再現")
        self.app.processEvents()
        # 縦に入りきらない時だけ、再現の欄は横2×縦2（欄を細くして幅は増やさない。2026-12-23 会社PCで縦の動かし棒が出た）
        self.assertLessEqual(w.cond_group.minimumSizeHint().width(), rot + 60)
        for ed in (w.e_blocks, w.e_repeats, w.e_rstart, w.e_rend):
            self.assertTrue(ed.isVisibleTo(w), ed)

    def test_counts_and_live_labels_shrink_instead_of_widening_the_bar(self):
        # 2026-11-25 会社PC 150%: 「データ数…」「受信…」の文字が長く、操作の帯が見える幅を 239 超えた
        w = self._window(1280)
        full = "データ数:  ホイール CW 37/37　ホイール CCW 37/37　ウォーム CW 11/11　ウォーム CCW 11/11"
        w.counts.setText(full)
        w.live.setText("受信: 123°45'67\"")
        self.assertEqual(w.counts.text(), full)               # 全文はいつも読める（Web 表示・保存はこれを使う）
        self.assertEqual(w.counts.minimumSizeHint().width(), 0)
        w.counts.resize(150, w.counts.height())
        w.counts._apply()
        self.assertLessEqual(w.counts.fontMetrics().horizontalAdvance(QtCore_text(w.counts)), 150)
        self.assertEqual(w.counts.toolTip(), full)
        w.counts.resize(2000, w.counts.height())
        w.counts._apply()
        self.assertEqual(QtCore_text(w.counts), full)
        bs = w.bar_scroll
        self.assertLessEqual(bs.widget().minimumSizeHint().width(), bs.viewport().width())

    def test_counts_keep_all_four_series_when_narrow(self):
        # 2026-11-25 会社PC 150%: 使える幅 225 で、4つ目の「ウォーム CCW」が消えた。どの幅でも4つ全部を出す（今の点数だけでも）
        from nd287_app import gui as G
        w = self._window(1280)
        full = "データ数:  ホイール CW 15/37　ホイール CCW 15/37　ウォーム CW 37/37　ウォーム CCW 37/37"
        forms = G._counts_short_forms(full)
        self.assertEqual(forms[-1], "ホCW15 ホCCW15 ウCW37 ウCCW37")
        w.counts.setText(full)
        fm = w.counts.fontMetrics()
        w.counts.setMinimumWidth(0)
        w.counts.resize(fm.horizontalAdvance(forms[-1]) + 8, w.counts.height())
        w.counts._apply()
        shown = QtCore_text(w.counts)
        self.assertEqual(shown, forms[-1])
        self.assertIn("ウCCW37", shown)
        self.assertEqual(w.counts.toolTip(), full)
        self.assertEqual(w.counts.text(), full)

    def test_long_status_message_is_elided_and_does_not_reach_the_right_widgets(self):
        # 2026-11-25 会社PC: 保存先の長い文字（幅 1940）が省かれず、右の「接続先」に重なった
        w = self._window(1280)
        sb = w.statusBar()
        long = "保存しました: " + "C:\\Users\\AA4344\\AppData\\Local\\ND287分割測定\\測定データ\\" * 6 + "T-001.csv"
        sb.showMessage(long)
        for _ in range(5):
            self.app.processEvents()
        shown = sb.currentMessage()
        self.assertIn("…", shown)
        self.assertEqual(sb.toolTip(), long)
        self.assertLess(sb.fontMetrics().horizontalAdvance(shown), sb.width())
        left_of_permanent = min(c.geometry().left() for c in sb.children()
                                if isinstance(c, type(w.b_diag)) and not c.isHidden())
        self.assertLessEqual(sb.fontMetrics().horizontalAdvance(shown) + 8, left_of_permanent)
        sb.showMessage("短い知らせ")
        self.assertEqual(sb.currentMessage(), "短い知らせ")
        sb.clearMessage()
        self.assertEqual(sb.toolTip(), "")


def QtCore_text(label):
    from PySide6 import QtWidgets
    return QtWidgets.QLabel.text(label)
