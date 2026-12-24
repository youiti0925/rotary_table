"""字を大きくしても画面が崩れない（2026-12-24 現場「字が小さくて見えない」→字12ptにしたら欄・ボタン・帯が切れた）。

起動時の字(7pt)から、設定と同じ手順で12ptへ変えた形で確かめる（寸法を起動時に1回だけ測っていたのが原因の1つ）。"""
import copy
import tempfile
import unittest
from pathlib import Path

from PySide6 import QtWidgets

from nd287_app import gui as G, settings as S
from nd287_app.nd287 import DummyDevice
from nd287_app.settings import DEFAULTS


class TestFontFit(unittest.TestCase):
    def setUp(self):
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.tmp = tempfile.TemporaryDirectory()
        self._sp = S.settings_path
        S.settings_path = lambda: Path(self.tmp.name) / "s.json"
        self._font = self.app.font()
        st = copy.deepcopy(DEFAULTS)
        st.update(focas_auto_find=False, save_root=self.tmp.name, bs_save_root="", webapp_sync_enabled=False, ui_font_pt=7)
        G.apply_font(self.app, 7)
        G.apply_theme(self.app, "ネイビー・コーポレート")
        self.w = G.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        self.w.flow_timer.stop()
        self.w.show()

    def tearDown(self):
        self.w.close()
        self.app.setFont(self._font)
        S.settings_path = self._sp
        self.tmp.cleanup()

    def change_font(self, pt):
        G.apply_font(self.app, pt)
        G.apply_theme(self.app, "ネイビー・コーポレート")
        self.w.apply_ui_fonts()
        for _ in range(5):
            self.app.processEvents()

    def test_12pt_after_change_fits_1280(self):
        w = self.w
        w.e_model.setText("TEST-1"); w.e_machine.setText("266492CRYK")
        self.change_font(12)
        for i in range(w.mode_combo.count()):
            w.mode_combo.setCurrentIndex(i)
            for _ in range(5):
                self.app.processEvents()
            name = w.mode_combo.currentText()
            self.assertLessEqual(w.minimumSizeHint().width(), 1280, name)
            self.assertLessEqual(w.minimumSizeHint().height(), 640, name)
            for sp in w.cond_group.findChildren(QtWidgets.QAbstractSpinBox):
                if sp.isVisibleTo(w):
                    self.assertGreaterEqual(sp.maximumWidth(), sp.fontMetrics().horizontalAdvance(sp.text()) + 17, (name, sp.text()))      # 字と上下ボタンが入る幅
            self.assertGreaterEqual(w.e_temp.minimumWidth(), w.e_temp.fontMetrics().horizontalAdvance("23.5") + 20)
            self.assertGreaterEqual(w.top_scroll.height(), w.top_left.minimumSizeHint().height(), name)

    def test_group_title_clears_content(self):
        self.change_font(12)
        qss = self.app.styleSheet()
        import re
        m = re.search(r"margin-top: (\d+)px; padding: (\d+)px", qss)
        self.assertIsNotNone(m)
        fh = self.app.fontMetrics().height()
        self.assertGreaterEqual(int(m.group(1)) + int(m.group(2)), fh)      # 題の高さぶん、中身は下から始まる


if __name__ == "__main__":
    unittest.main()


class BigDesignTest(unittest.TestCase):
    """字11pt以上の主画面（Fable設計）: 受信・点検の札が重ならず、10pt以下は今までどおり。"""

    def _win(self, pt):
        import copy, tempfile
        from pathlib import Path
        from PySide6 import QtWidgets
        from nd287_app import settings as S, gui as G
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        t = tempfile.mkdtemp(); S.settings_path = lambda: Path(t) / "s.json"
        G.apply_font(app, pt)
        st = copy.deepcopy(DEFAULTS); st.update(focas_auto_find=False, save_root=t, bs_save_root="", webapp_sync_enabled=False, ui_font_pt=pt)
        w = G.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st); w.flow_timer.stop()
        w.resize(1280, 672); w.show(); app.processEvents()
        return w


    def test_big_keeps_same_behavior_blink_precheck_partial(self):
        """字を大きくしても、要る欄の点滅・点検の札・部分再測定の押せる条件は10pt以下と同じ。"""
        from PySide6 import QtWidgets
        res = {}
        for pt in (9, 12):
            w = self._win(pt)
            app = QtWidgets.QApplication.instance()
            w.better.pre.tick(); w._blink_tick(); app.processEvents()
            need0 = [x.objectName() or type(x).__name__ for x in w.needs_input()]
            marked0 = [bool(x.styleSheet()) for x in (w.e_model, w.e_machine, w.e_operator, w.e_temp)]
            pre0 = [r for r in w.better.pre.panel.findChildren(QtWidgets.QLabel) if r.isVisibleTo(w)]
            w.e_model.setText("RT-283,F"); w.e_machine.setText("117073"); w.e_operator.setText("shimizu"); w.e_temp.setText("23.5")
            w._suffix_confirmed = True                          # 末尾も決めた（未決の間は点検が「未入力」を出す）
            w.better.pre.tick(); w._blink_tick(); app.processEvents()
            marked1 = [bool(x.styleSheet()) for x in (w.e_model, w.e_machine, w.e_operator, w.e_temp)]
            txt1 = " ".join(r.text() for r in w.better.pre.panel.findChildren(QtWidgets.QLabel) if r.isVisibleTo(w))
            res[pt] = (marked0, marked1, w.b_partial.isEnabled(), "未入力" in txt1)
            self.assertTrue(all(marked0[:3]), pt)              # 空の欄は枠が付く（点滅）
            self.assertFalse(any(marked1[:3]), pt)             # 入れたら止まる
            self.assertFalse("未入力" in txt1, pt)             # 点検の札も「未入力」を消す
            w.close()
        self.assertEqual(res[9], res[12])

    def test_big_axis_caution_not_cut_when_right_column_shown(self):
        w = self._win(12)
        w.mode_combo.setCurrentText("傾斜分割")
        from PySide6 import QtWidgets
        QtWidgets.QApplication.instance().processEvents()
        w.table_series.setRowCount(1)                                    # 右の列を出す
        for _ in range(3):
            w._fit_table_height(w.table_series); QtWidgets.QApplication.instance().processEvents()
        lab = w.lbl_axis_caution
        self.assertTrue(w.right_scroll.isVisible())
        self.assertGreaterEqual(lab.width(), lab.sizeHint().width(), "安全の文が切れている")
        w.close()


    def test_b_left_column_cards_and_panel(self):
        """案B: 左の列は幅316・動かし棒なし・札が全部のモードで切れず、板は窓の中に入り、入力欄が1つも無くならない。"""
        from PySide6 import QtWidgets, QtCore
        from nd287_app import main_big_b
        w = self._win(12)
        app = QtWidgets.QApplication.instance()
        self.assertTrue(main_big_b.active(w))
        w.e_model.setText("RT-283,F"); w.e_machine.setText("117073"); w.e_operator.setText("shimizu"); w.e_temp.setText("23.5")
        for mode in ("回転分割", "傾斜分割", "回転再現性", "傾斜再現性", "回転分割+再現", "傾斜分割+再現", [m for m in [w.mode_combo.itemText(i) for i in range(w.mode_combo.count())] if "ISO" in m][0]):
            w.mode_combo.setCurrentText(mode)
            for _ in range(6): app.processEvents()
            main_big_b.refresh(w)
            self.assertEqual(w.side_col.width(), 316, mode)
            self.assertFalse(any(b.isVisible() for b in w.side_col.findChildren(QtWidgets.QScrollBar)), mode)
            self.assertLessEqual(w._b_col.sizeHint().height(), w.side_col.height(), mode)
            for key, tag in w._b_tags.items():          # 札の字が切れない・重ならない
                if tag.isVisible():
                    for c in (tag.c1, tag.c2):
                        self.assertGreaterEqual(c.width() - 12, c.val.sizeHint().width() - 1, (mode, key, c.val.text()))
            main_big_b.open_panel(w)
            for _ in range(4): app.processEvents()
            p = w._b_panel
            self.assertTrue(p.isVisible(), mode)
            self.assertTrue(w.centralWidget().rect().contains(p.geometry()), (mode, p.geometry()))     # 板が窓からはみ出さない
            need = [w.e_wheel, w.e_worm, w.e_range, w.e_start, w.e_blcorr, w.b_corr, w.order_list, w.e_comment]
            if w.is_tilt():
                need += [w.e_wstart, w.e_wend]
            if w.is_repeat() or w.is_combined():
                need += [w.e_blocks, w.e_repeats, w.e_rstart, w.e_rend]
            for x in need:
                if x.isVisibleTo(w.cond_group):
                    self.assertTrue(x.isVisibleTo(w), (mode, x))      # 板の中で見える
            main_big_b.close_panel(w)
            self.assertFalse(p.isVisible())
        # 欄・ボタンは無くならない
        for x in (w.e_model, w.e_machine, w.b_suffix_form, w.e_date, w.e_operator, w.e_temp, w.mode_combo):
            self.assertTrue(x.isVisibleTo(w), x)
        w.close()

    def test_b_off_restores_small_font(self):
        from nd287_app import main_big_b
        w = self._win(12)
        self.assertTrue(main_big_b.active(w))
        import nd287_app.main_big as MB
        from nd287_app import gui as G
        from PySide6 import QtWidgets
        G.apply_font(QtWidgets.QApplication.instance(), 9)
        w.apply_ui_fonts() if hasattr(w, "apply_ui_fonts") else None
        QtWidgets.QApplication.instance().processEvents()
        self.assertFalse(main_big_b.active(w))
        self.assertTrue(w.info_group.isVisibleTo(w))
        self.assertIs(w.mode_combo.window(), w)
        self.assertTrue(w.cond_scroll.isVisibleTo(w))
        self.assertIs(w.cond_scroll.widget(), w.cond_group)
        w.close()


    def test_b_changed_value_mark_and_other_settings(self):
        from PySide6 import QtWidgets
        from nd287_app import main_big_b
        w = self._win(12)
        w.mode_combo.setCurrentText("傾斜分割+再現")
        QtWidgets.QApplication.instance().processEvents()
        w._reg_snap = dict(w.easy_cond_get())
        main_big_b.refresh(w)
        self.assertFalse(w._b_tags["worm"].c2.chg.isVisibleTo(w))
        w.e_range.setValue(4.0); w.e_start.setValue(0.5)
        main_big_b.refresh(w)
        self.assertTrue(w._b_tags["worm"].c2.chg.isVisibleTo(w))        # 登録と違うます→「変更」札
        self.assertIn("ウォーム開始", w._b_other.toolTip())              # ウォーム開始が0でない時は必ず出す
        w.close()


    def test_b_right_results_merged_rows_and_panel_rows(self):
        """任意誤差は「全範囲／範囲1」の行に 正・逆 を横に。板は2列・1行1項目・名前の列136。"""
        from PySide6 import QtWidgets
        from nd287_app import main_big_b
        w = self._win(12)
        app = QtWidgets.QApplication.instance()
        w.load_ks_file("tests/fixtures/261166ITY.ks")
        for _ in range(20):
            app.processEvents()
            main_big_b.__dict__  # noqa
        import nd287_app.main_big as MB
        MB.tidy_tables(w)
        t = w.table_series
        names = [t.item(r, 0).text() if t.item(r, 0) else "" for r in range(t.rowCount())]
        self.assertIn("全範囲", names)
        r = names.index("全範囲")
        self.assertTrue(t.item(r, 1).text() and t.item(r, 2).text())
        self.assertFalse(any(n.startswith("正（") or n.startswith("逆（") for n in names))
        main_big_b.open_panel(w)
        for _ in range(4): app.processEvents()
        rows = [r_ for r_ in w._b_rows_p if r_.w.isVisible()]
        self.assertTrue(rows)
        for r_ in rows:
            self.assertEqual(r_.lab.width(), 136)
            self.assertEqual(r_.w.height(), r_.w.maximumHeight())
        xs = {r_.items[0].mapTo(w._b_panel, r_.items[0].rect().topLeft()).x() for r_ in rows if r_.w.parent() is not None and r_.items and r_.w.parentWidget() is not None
              and r_.w.mapTo(w._b_panel, r_.w.rect().topLeft()).x() < 300}
        self.assertEqual(len(xs), 1, xs)                     # 左の列の入力欄は同じ左端
        w.close()

    def test_big_hides_right_column_before_measure_and_small_unchanged(self):
        w = self._win(12)
        self.assertTrue(w._big_on)
        self.assertFalse(w.right_scroll.isVisible())
        self.assertFalse(w.who_group.isVisible())          # 測る人は製品の枠へ
        w.close()
        w = self._win(9)
        self.assertFalse(w._big_on)
        self.assertTrue(w.right_scroll.isVisible())
        self.assertTrue(w.who_group.isVisible())
        w.close()

    def test_big_left_column_fits_without_vertical_scroll(self):
        """字12・1280×672 で、どのモードでも測定条件が縦・横の動かし棒なしで入る（Fable設計 見比べ1回目 1）。"""
        from PySide6 import QtWidgets, QtCore
        w = self._win(12)
        app = QtWidgets.QApplication.instance()
        try:
            for mode in ("回転分割", "回転分割+再現", "回転再現性", "傾斜分割", "傾斜分割+再現", "傾斜再現性"):
                w.mode_combo.setCurrentText(mode)
                for _ in range(15):
                    app.processEvents(); QtCore.QThread.msleep(20)
                sc = w.cond_scroll
                self.assertLessEqual(w.cond_group.sizeHint().height(), sc.viewport().height() + 1, mode)
                self.assertFalse(sc.verticalScrollBar().isVisible(), mode)
                self.assertFalse(sc.horizontalScrollBar().isVisible(), mode)
                self.assertLessEqual(w.side_col.width(), 420, mode)
        finally:
            w.close()

    def test_big_top_two_rows_are_low(self):
        from PySide6 import QtWidgets
        w = self._win(12)
        try:
            top = w.findChildren(QtWidgets.QToolBar)[0].height() + w.flow_bar.height()
            self.assertLessEqual(top, 92)            # 設計は 42 + 44
        finally:
            w.close()
