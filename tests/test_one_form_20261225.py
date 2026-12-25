"""主画面の形は文字の大きさで分けない（2026-12-25 ゆうさん「いきなり画面変わって古いやつ」: 設定の文字が7だと古い並び＋「拡大」で開いていた）。

本番（gui.run）は main_big.FORCE_BIG を立てる。ここでも立てて、字7・10・12のどれでも新しい形（札3つ・大きく開く）になること、
設定が無い・読めない時の初めの値が12で、人が選んだ値（7など）はそのまま使うこと、新しい形の題の置き換えを見る。"""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from PySide6 import QtWidgets

from nd287_app import gui as G, main_big, main_big_b, settings as S, themes
from nd287_app.nd287 import DummyDevice


class TestOneForm(unittest.TestCase):
    def setUp(self):
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.tmp = tempfile.TemporaryDirectory()
        self._sp = S.settings_path
        S.settings_path = lambda: Path(self.tmp.name) / "s.json"
        self._font, self._qss, self._force = self.app.font(), self.app.styleSheet(), main_big.FORCE_BIG
        main_big.FORCE_BIG = True

    def tearDown(self):
        main_big.FORCE_BIG = self._force
        self.app.setFont(self._font)
        self.app.setStyleSheet(self._qss)
        S.settings_path = self._sp
        self.tmp.cleanup()

    def _win(self, pt):
        st = copy.deepcopy(S.DEFAULTS)
        st.update(focas_auto_find=False, save_root=self.tmp.name, bs_save_root="", webapp_sync_enabled=False, ui_font_pt=pt)
        G.apply_font(self.app, pt)
        G.apply_theme(self.app, "ネイビー・コーポレート")
        w = G.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        w.flow_timer.stop()
        w.e_model.setText("RTV-223,SC"); w.e_machine.setText("266773C")
        w.resize(1280, 672); w.show()
        for _ in range(8):
            self.app.processEvents()
        return w

    def test_new_form_at_7_10_12(self):
        for pt in (7, 10, 12):
            w = self._win(pt)
            try:
                self.assertTrue(main_big_b.active(w), pt)
                self.assertEqual(w.b_easy.text(), "▶ はじめてモード", pt)              # 古い形の長い文（絵で1つずつ案内）ではない
                self.assertEqual(w._b_open.text(), "大きく開く", pt)
                self.assertFalse(w.info_group.isVisibleTo(w), pt)                      # 元の枠は札に置き換わっている
                for x in (w.e_model, w.e_machine, w.b_suffix_form, w.e_date, w.e_operator, w.e_temp, w.mode_combo):
                    self.assertTrue(x.isVisibleTo(w), (pt, x))
                self.assertLessEqual(w.minimumSizeHint().width(), 1280, pt)
                self.assertLessEqual(w.minimumSizeHint().height(), 640, pt)
            finally:
                w.close()

    def test_old_form_only_when_not_forced(self):
        main_big.FORCE_BIG = False
        self.assertFalse(main_big.is_big_pt(10))
        self.assertTrue(main_big.is_big_pt(11))
        main_big.FORCE_BIG = True
        self.assertTrue(main_big.is_big_pt(7))

    def test_default_font_is_12_and_chosen_value_is_kept(self):
        self.assertEqual(S.DEFAULTS["ui_font_pt"], 12)
        self.assertEqual(themes.DEFAULT_FONT_PT, 12)
        p = Path(self.tmp.name) / "none.json"
        self.assertEqual(S.load_settings(p)["ui_font_pt"], 12)                       # 設定が無い
        p.write_text("{ここは壊れている", encoding="utf-8")
        self.assertEqual(S.load_settings(p)["ui_font_pt"], 12)                       # 読めない
        p.write_text(json.dumps({"ui_font_pt": 9}), encoding="utf-8")
        self.assertEqual(S.load_settings(p)["ui_font_pt"], 9)                        # 人が選んだ値はそのまま

    def test_graph_title_in_new_form(self):
        t = main_big._big_title
        self.assertEqual(t("ホイール"), "ホイール")
        self.assertEqual(t("ウォーム"), "ウォーム")
        self.assertEqual(t("位置決め精度（ISO 230-2 / JIS B 6190-2）"), "位置決め精度")
        self.assertEqual(t("再現性（ブロックごとのばらつき）　○ CW　× CCW"), "再現性")
        self.assertEqual(t(""), "")
        self.assertEqual(t("ホイール（ピッチエラー補正後の見込み・補正は10°ごと）"), "ホイール ピッチエラー補正後（10°ごと）")   # 以前は「再現性」と出ていた


if __name__ == "__main__":
    unittest.main()
