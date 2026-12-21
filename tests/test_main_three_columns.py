"""初期画面（主画面）の並べ方（2026-12-21 設計 7-2）: 左=入れる所（製品・測る人・測定条件）／中=グラフ縦2枚／右=結果。
中身の処理は変えていない。ここでは並びと、規格外の札・始める前の一言・選んだ種類の色を見る。"""
import copy
import tempfile
import unittest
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

    def test_two_graphs_are_stacked_wheel_above_worm(self):
        w = self.w
        y_wheel = w.plot_wheel.mapTo(w, w.plot_wheel.rect().topLeft()).y()
        y_worm = w.plot_worm.mapTo(w, w.plot_worm.rect().topLeft()).y()
        self.assertLess(y_wheel, y_worm)
        self.assertGreater(w.plot_wheel.width(), 500)                        # 幅を使い切る（前は 7:3 の横並び）
        self.assertGreater(w.plot_worm.width(), 500)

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


if __name__ == "__main__":
    unittest.main()
