"""初期画面（主画面）の並べ方（2026-12-21 設計 7-2）: 左=入れる所（製品・測る人・測定条件）／中=グラフ縦2枚／右=結果。
中身の処理は変えていない。ここでは並びと、規格外の札・始める前の一言・選んだ種類の色を見る。"""
import copy
import tempfile
import unittest
from PySide6 import QtCore, QtWidgets
from pathlib import Path


def make_window(tmp):
    import nd287_app.gui as G
    from nd287_app import nd287, settings as S
    st = copy.deepcopy(S.DEFAULTS)
    st.update(focas_auto_find=False, save_root=str(tmp / "s"), bs_save_root=str(tmp / "b"),
              webapp_sync_enabled=False, result_tips_csv=str(tmp / "t.csv"))
    w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
    w.flow_timer.stop()
    w.fit_before_show()
    w.resize(1280, 672)
    w.show()
    for _ in range(6):
        QApp.processEvents()
    return w


class TestThreeColumns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        from nd287_app import settings as S, nd287
        global QApp
        cls.tmp = Path(tempfile.mkdtemp())
        cls._orig = S.settings_path
        S.settings_path = lambda: cls.tmp / "settings.json"
        cls._sleep = nd287.time.sleep
        nd287.time.sleep = lambda s: None
        cls.app = QApp = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        from nd287_app import themes
        cls._font, cls._qss = cls.app.font(), cls.app.styleSheet()
        themes.apply_font(cls.app, 7)                        # 会社PC 150% の使える所 1280×672・字 7pt と同じ条件
        themes.apply_theme(cls.app, themes.DEFAULT_THEME)
        cls.fx = Path(__file__).parent / "fixtures"

    @classmethod
    def tearDownClass(cls):
        from nd287_app import settings as S, nd287
        cls.app.setFont(cls._font)
        cls.app.setStyleSheet(cls._qss)
        S.settings_path = cls._orig
        nd287.time.sleep = cls._sleep

    def setUp(self):
        self.w = make_window(self.tmp)                      # 試験ごとに新しい窓（前の試験の測定データを持ち越さない）
        self.addCleanup(self.w.close)

    def x(self, widget):
        return widget.mapTo(self.w, widget.rect().topLeft()).x()

    def test_order_left_to_right_is_input_graphs_result(self):
        w = self.w
        self.assertLess(self.x(w.info_group), self.x(w.plots_widget))
        self.assertLess(self.x(w.plots_widget), self.x(w.right_scroll))
        self.assertEqual(self.x(w.info_group), self.x(w.who_group))
        self.assertEqual(self.x(w.info_group), self.x(w.cond_scroll))        # 左の列は製品・測る人・測定条件が同じ左端

    def test_two_graphs_are_side_by_side_wheel_7_worm_3(self):
        """2026-12-22 ゆうさん: 縦に積むと低くて波形が分からない → ホイール(左)7 : ウォーム(右)3 の横並び。"""
        w = self.w
        tl = lambda p: p.mapTo(w, p.rect().topLeft())
        self.assertEqual(tl(w.plot_wheel).y(), tl(w.plot_worm).y())           # 上端がそろう
        self.assertLess(tl(w.plot_wheel).x(), tl(w.plot_worm).x())            # ホイールが左
        self.assertEqual(w.plot_wheel.height(), w.plot_worm.height())
        ratio = w.plot_wheel.width() / (w.plot_wheel.width() + w.plot_worm.width())
        self.assertAlmostEqual(ratio, 0.7, delta=0.02)
        self.assertGreater(w.plot_wheel.height(), 300)                        # 縦2枚のとき（約 280 と 190）より高い

    def test_repeat_graph_goes_under_and_repeat_only_uses_full_width(self):
        w = self.w
        w.mode_combo.setCurrentText("回転再現性")
        for _ in range(5):
            self.app.processEvents()
        self.assertTrue(w.plot_worm.isHidden())
        self.assertGreater(w.plot_wheel.width(), w.plots_widget.width() - 8)  # ウォームの列を空けたままにしない

    def test_left_column_is_only_as_wide_as_its_contents(self):
        """2026-12-22 ゆうさん「左の測定条件も無駄に横に広い」: 決め打ちの 330 をやめ、中身の最低の幅に合わせる。"""
        w = self.w
        for mode in ("回転分割", "傾斜分割", "回転分割+再現", "傾斜分割+再現"):
            w.mode_combo.setCurrentText(mode)
            for _ in range(5):
                self.app.processEvents()
            w._fit_cond_box()
            for _ in range(5):
                self.app.processEvents()
            self.assertLessEqual(w.side_col.width(), 320, mode)               # 前は 330
            self.assertGreaterEqual(w.cond_scroll.viewport().width(), w.cond_group.minimumSizeHint().width(), mode)   # 欄は切れない
            self.assertFalse(w.cond_scroll.horizontalScrollBar().isVisible(), mode)

    def test_left_column_2026_12_23(self):
        """2026-12-23 ゆうさん「左側おかしい」: 機番の字と欄の間が空く・末尾が枠いっぱい・測定条件が横に長い。"""
        w = self.w
        x = lambda wd: wd.mapTo(w, wd.rect().topLeft()).x()
        lay = w.info_group.layout()
        lab = next(lay.itemAt(i).widget() for i in range(lay.count())
                   if isinstance(lay.itemAt(i).widget(), QtWidgets.QLabel) and lay.itemAt(i).widget().text() == "機番")
        self.assertLessEqual(x(w.e_machine) - (x(lab) + lab.sizeHint().width()), 12)       # 字のすぐ右に欄（前は字の列を伸ばしていて大きく空いた）
        self.assertLessEqual(w.b_suffix_form.width(), w.b_suffix_form.sizeHint().width() + 2)    # 末尾のボタンは字の幅（枠いっぱいに伸ばさない）
        self.assertLess(w.b_suffix_form.width(), w.info_group.width() * 0.6)
        # 回転分割: 範囲と開始は別の行・測定順は名前の下 → 左の列が細い
        w.mode_combo.setCurrentText("回転分割")
        for _ in range(5):
            self.app.processEvents()
        w._fit_cond_box()
        for _ in range(5):
            self.app.processEvents()
        self.assertLess(w.e_range.mapTo(w, QtCore.QPoint(0, 0)).y(), w.e_start.mapTo(w, QtCore.QPoint(0, 0)).y())
        self.assertEqual(x(w.e_range), x(w.e_start))
        self.assertLessEqual(w.side_col.width(), 280)                                      # 前は 304
        self.assertFalse(w.cond_scroll.verticalScrollBar().isVisible())                    # 細くしても縦には入る
        # 傾斜・分割+再現は行が多いので、今までどおり1行（縦に入りきらなくなるため）
        for mode in ("傾斜分割", "回転分割+再現"):
            w.mode_combo.setCurrentText(mode)
            for _ in range(5):
                self.app.processEvents()
            self.assertEqual(w.e_range.mapTo(w, QtCore.QPoint(0, 0)).y(), w.e_start.mapTo(w, QtCore.QPoint(0, 0)).y(), mode)
            self.assertLessEqual(w.side_col.width(), 304, mode)

    def test_order_list_names_are_not_cut_and_font_matches(self):
        w = self.w
        lst = w.order_list
        self.assertEqual(lst.font(), w.e_wheel.font())                                     # 一覧だけ字が大きくならない
        fm = lst.fontMetrics()
        for i in range(lst.count()):
            r = lst.visualRect(lst.model().index(i, 0))
            self.assertGreaterEqual(r.width(), fm.horizontalAdvance(lst.item(i).text()) + 30, lst.item(i).text())   # 四角＋名前が入る（「…」にならない）
            self.assertTrue(lst.viewport().rect().contains(r), lst.item(i).text())

    def test_live_reading_is_not_in_the_button_bar(self):
        """「受信」を上のボタンの帯に置くと、帯が中の列より広くなって横の動かし棒が出た。"""
        w = self.w
        self.assertIs(w.live.parentWidget(), w.worm_leg)
        self.assertFalse(w.bar_scroll.horizontalScrollBar().isVisible())
        w.mode_combo.setCurrentText("回転再現性")
        for _ in range(5):
            self.app.processEvents()
        self.assertIsNot(w.live.parentWidget(), w.worm_leg)                                # ウォームのグラフが無い時は、ホイールの凡例の行へ
        self.assertTrue(w.live.isVisibleTo(w))

    def test_nothing_is_cut_at_the_bottom_or_side(self):
        w = self.w
        for wd in (w.info_group, w.who_group, w.plots_widget, w.right_scroll, w.cond_scroll):
            r = wd.mapTo(w, wd.rect().bottomRight())
            self.assertLessEqual(r.x(), w.width(), wd)
            self.assertLessEqual(r.y(), w.height(), wd)
        self.assertFalse(w.cond_scroll.horizontalScrollBar().isVisible())    # 左の列に横の動かし棒を出さない

    def test_product_and_who_are_separate_groups(self):
        w = self.w
        self.assertEqual(w.info_group.title(), "製品")
        self.assertEqual(w.who_group.title(), "測る人")
        self.assertIs(w.e_model.parent(), w.info_group)
        self.assertIs(w.e_date.parent(), w.who_group)
        self.assertIs(w.e_operator.parent(), w.who_group)
        self.assertIs(w.e_temp.parent(), w.who_group)

    def test_before_measuring_graphs_say_what_will_appear_and_no_verdict_card(self):
        w = self.w
        w._refresh_verdict()
        self.assertTrue(w.lbl_verdict.isHidden())
        hints = [h.label for h in (w.plot_wheel._hint, w.plot_worm._hint)]
        self.assertTrue(all(not h.isHidden() for h in hints))
        self.assertIn("ホイール", hints[0].text())

    def test_after_measuring_card_counts_red_numbers_and_hints_go_away(self):
        w = self.w
        w.load_bs_file(str(self.fx / "260976K_fragment.bs"))
        w._flow_measured = True
        w.b_save.setEnabled(True)
        w._refresh_verdict()
        ng, spec = w._flow_verdict()
        self.assertEqual(w.lbl_verdict.isHidden(), not spec)
        if spec:
            self.assertEqual(w.lbl_verdict.text(), f"規格から外れた所 {ng} か所")      # 数えるだけ。新しい合否の決め方は無い
        self.assertTrue(all(h.isHidden() for h in w._plot_hints))
        w._flow_measured = False
        w._refresh_verdict()
        self.assertTrue(w.lbl_verdict.isHidden())                                  # 読み込んだだけの結果は「測り終わり」と言わない

    def test_counts_move_to_the_legend_row_and_bar_is_not_cut_by_scrollbar(self):
        w = self.w
        self.assertIsNot(w.counts.parent(), w.bar_scroll.widget())
        self.assertGreaterEqual(w.bar_scroll.height(), w.bar_scroll.widget().sizeHint().height())

    def test_selected_kind_button_is_navy_not_green(self):
        import inspect
        from nd287_app import gui as G
        src = inspect.getsource(G.MainWindow._rebuild_kind_buttons)
        self.assertIn("#1e3a8a", src)
        self.assertNotIn("#16864C", src)

    def _tilt_division(self):
        w = self.w
        w.e_model.setText("RT-283,F")
        w.e_machine.setText("117073")
        w.easy_cond_mode("division", True)
        for _ in range(8):
            QApp.processEvents()

    def test_conditions_fit_without_vertical_scrollbar_rotary_division(self):
        w = self.w
        w.mode_combo.setCurrentText(w.mode_combo.itemText(0))
        for _ in range(6):
            QApp.processEvents()
        self.assertFalse(w.is_tilt())
        need, room = w.cond_group.sizeHint().height(), w.cond_scroll.viewport().height()
        self.assertLessEqual(need, room, f"回転の分割: 測定条件が {need - room}px 足りない")
        self.assertFalse(w.cond_scroll.verticalScrollBar().isVisible())
        self.assertFalse(w.cond_scroll.horizontalScrollBar().isVisible())

    def test_conditions_fit_without_vertical_scrollbar_tilt_division(self):
        self._tilt_division()
        w = self.w
        self.assertTrue(w.is_tilt())
        need, room = w.cond_group.sizeHint().height(), w.cond_scroll.viewport().height()
        self.assertLessEqual(need, room, f"傾斜の分割: 測定条件が {need - room}px 足りない")
        self.assertFalse(w.cond_scroll.verticalScrollBar().isVisible())
        self.assertFalse(w.cond_scroll.horizontalScrollBar().isVisible())

    def test_kind_is_one_row_segmented_switch_navy_when_selected(self):
        w = self.w
        w.e_model.setText("TWA-200")
        from nd287_app import gui as G
        w._rebuild_kind_buttons(list(G.KR.K.KINDS), registered=[])
        for _ in range(4):
            QApp.processEvents()
        ks = [k for k in w._kind_btns if k]
        ys = {w._kind_btns[k].mapTo(w, w._kind_btns[k].rect().topLeft()).y() for k in ks}
        self.assertEqual(len(ys), 1, "種類のボタンが1行に並んでいない")
        self.assertIn("", w._kind_btns)                       # 「今の値のまま」は小さな札として残る（機能は消さない）
        nb = w._kind_btns[""]                                 # 選んだ時（太字）でも字が切れない幅（会社PCの本物の絵で「今の値のま」と切れた）
        bf = G.QtGui.QFont(nb.font()); bf.setBold(True)
        self.assertGreaterEqual(nb.width(), G.QtGui.QFontMetrics(bf).horizontalAdvance("今の値のまま") + 20)

    def test_toolbar_has_no_horizontal_scrollbar_and_short_labels(self):
        self._tilt_division()
        w = self.w
        self.assertFalse(w.bar_scroll.horizontalScrollBar().isVisible())
        self.assertLessEqual(w.bar_scroll.widget().minimumSizeHint().width(), w.bar_scroll.viewport().width())
        self.assertEqual((w.b_zoom.text(), w.b_detail.text()), ("拡大", "詳細"))
        for b in (w.b_zoom, w.b_detail, w.b_jis, w.b_adjmark, w.b_before, w.b_after):
            self.assertGreaterEqual(b.width(), 56)

    def test_right_column_is_at_most_300_and_counts_use_short_form_for_tilt(self):
        from nd287_app import gui as G
        w = self.w
        w.load_ks_file(str(self.fx / "261166ITY.ks"))
        for _ in range(8):
            QApp.processEvents()
        self.assertLessEqual(w.right_scroll.width(), 290)       # 傾斜は「任意誤差 正（全範囲）」と数字が入る幅まで（256 だと精度PPが右の外へ出た）
        forms = G._counts_short_forms("データ数:  傾斜 CW 73/73　傾斜 CCW 73/73　ウォーム CW 11/11　ウォーム CCW 11/11")
        self.assertEqual(forms[-1], "傾CW73 傾CCW73 ウCW11 ウCCW11")
        self.assertFalse(w.counts.text() and "…" in w.counts.text())

    def test_save_name_row_does_not_overlap_conditions_frame(self):
        w = self.w
        bottom = w.cond_scroll.mapTo(w, w.cond_scroll.rect().bottomLeft()).y()
        top = w.lbl_save_name.mapTo(w, w.lbl_save_name.rect().topLeft()).y()
        self.assertGreater(top, bottom)


if __name__ == "__main__":
    unittest.main()
