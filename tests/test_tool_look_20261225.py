# -*- coding: utf-8 -*-
"""道具（その他 ▾ の一覧と、その中の窓）の新しい見た目（2026-12-25）。見た目と並べ方だけで、機能・項目・呼ぶ先は同じこと、
字7・字12の 1280×672 で切れ・はみ出しが無いことを見る。"""
import copy, os, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
_scr = Path(tempfile.mkdtemp()) / "screen.json"             # 会社PCの使える所 1280×672 の画面にする
_scr.write_text('{"screens":[{"name":"s","x":0,"y":0,"width":1280,"height":672,"logicalDpi":96,"logicalBaseDpi":96,"dpr":1}]}')
os.environ["QT_QPA_PLATFORM"] = f"offscreen:configfile={_scr}"
from PySide6 import QtCore, QtWidgets
from nd287_app import settings as S, nd287
_tmp = Path(tempfile.mkdtemp())
S.settings_path = lambda: _tmp / "settings.json"
from nd287_app import gui as G, window_parts as WP, tool_look as TL
from nd287_app.settings import DEFAULTS

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def pump(n=6):
    for _ in range(n):
        app.processEvents()


def st(pt):
    d = copy.deepcopy(DEFAULTS)
    d.update(focas_auto_find=False, save_root=str(_tmp / "save"), bs_save_root="", webapp_sync_enabled=False, ui_font_pt=pt,
             kind_conditions_xlsx=str(_tmp / "kind.xlsx"))
    return d


def main_win(pt):
    G.apply_font(app, pt); G.apply_theme(app, "ネイビー・コーポレート")
    w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, st(pt))
    w.flow_timer.stop(); w.resize(1280, 672); w.show(); pump()
    return w


def flat(menu):
    out = []
    for a in menu.actions():
        if a.menu() is not None:
            out += flat(a.menu())
        elif not a.isSeparator() and a.isVisible() and a.isEnabled() and a.text():
            out.append(a.text())
    return out


class ToolPanel(unittest.TestCase):
    def test_panel_has_every_menu_item_and_runs_it(self):
        for pt in (7, 12):
            w = main_win(pt)
            menu = w.b_tools.menu()
            menu.aboutToShow.emit()
            want = [t for t in flat(menu) if t != w.act_flow.text()]
            w.b_tools.click(); pump()
            p = w.b_tools._panel
            shown = [it.act.text() for it, _n, _d in p.items if hasattr(it, "act")] + \
                    [b.text().strip() for b, _n, _d in p.items if isinstance(b, QtWidgets.QPushButton) and not hasattr(b, "act")]
            for t in want:
                self.assertTrue(any(t.rstrip("…") in s or s.rstrip("…") in t for s in shown), (pt, t, shown))
            self.assertTrue(QtCore.QRect(0, 0, 1280, 672).contains(p.frameGeometry()), (pt, p.frameGeometry()))
            p.close(); w.close()

    def test_search_and_click(self):
        w = main_win(12)
        called = []
        for a in w.b_tools.menu().actions():
            if a.text().startswith("ピッチエラー補正"):
                a.triggered.disconnect()
                a.triggered.connect(lambda *_: called.append(1))
        w.b_tools.click(); pump()
        p = w.b_tools._panel
        p.e_find.setText("ピッチ"); pump()
        self.assertEqual([n for it, n, _d in p.items if it.isVisible()], ["ピッチエラー補正"])
        item = [it for it, n, _d in p.items if n == "ピッチエラー補正"][0]
        item.click(); pump(); QtCore.QThread.msleep(30); pump()
        self.assertEqual(called, [1])
        w.close()

    def test_flow_checkbox_follows_action(self):
        w = main_win(12)
        w.b_tools.click(); pump()
        p = w.b_tools._panel
        self.assertEqual(p.c_flow.isChecked(), w.act_flow.isChecked())
        p.c_flow.setChecked(not p.c_flow.isChecked()); pump()
        self.assertEqual(p.c_flow.isChecked(), w.act_flow.isChecked())
        p.close(); w.close()


def fits(tc, d, name, pt):
    d.show(); pump(10)
    scr = QtCore.QRect(0, 0, 1280, 672)
    tc.assertTrue(scr.contains(d.frameGeometry()), (name, pt, d.frameGeometry()))
    ms = d.minimumSizeHint()
    tc.assertLessEqual(ms.height(), d.height() + 1, (name, pt, ms))
    for lab in d.findChildren(QtWidgets.QLabel):
        if lab.isVisibleTo(d) and lab.text() and lab.pixmap() is None and not lab.wordWrap() and lab.objectName() != "tlHint":
            tc.assertGreaterEqual(lab.width() + 2, lab.fontMetrics().horizontalAdvance(lab.text()) * 0.9, (name, pt, lab.text()))
    for b in d.findChildren(QtWidgets.QPushButton):
        if b.isVisibleTo(d) and b.text():
            tc.assertGreaterEqual(b.width() + 2, b.fontMetrics().horizontalAdvance(b.text()) * 0.9, (name, pt, b.text()))


class ToolWindows(unittest.TestCase):
    def test_pitch_dialog(self):
        for pt in (7, 12):
            w = main_win(pt)
            w.load_bs_file(str(Path(__file__).resolve().parent / "fixtures" / "260976K.bs")); pump(10)
            d = G.PitchCorrectionDialog(w)
            fits(self, d, "pitch", pt)
            rows = d.table.rowCount()
            self.assertGreater(rows, 20)
            visible = d.table.viewport().height() // d.table.verticalHeader().defaultSectionSize()
            self.assertGreaterEqual(visible, 13, (pt, visible))            # 表は13行以上見える
            self.assertGreater(d.plot.height(), 300)                         # グラフが主役
            self.assertEqual({b.text() for b in d.findChildren(QtWidgets.QPushButton)},
                             {"CSV保存", "印刷", "補正パラメータ生成（FANUC・三菱）", "閉じる"})
            d.close(); w.close()

    def test_focas_dialog(self):
        for pt in (7, 12):
            G.apply_font(app, pt); G.apply_theme(app, "ネイビー・コーポレート")
            d = G.FocasDialog(None, st(pt))
            fits(self, d, "focas", pt)
            for k in range(d.steps.count()):               # 段の名前は全部出す（切れない）
                self.assertGreaterEqual(d.steps.width(), d.steps.fontMetrics().horizontalAdvance(d.steps.item(k).text()), (pt, k))
            self.assertEqual(d.steps.count(), 5)
            d.close()

    def test_write_dialog_foot_and_embedded(self):
        for pt in (7, 12):
            G.apply_font(app, pt); G.apply_theme(app, "ネイビー・コーポレート")
            d = G.FocasWriteDialog(None, st(pt), lambda *a, **k: None, subtitle="RT-283,F 傾斜")
            fits(self, d, "write", pt)
            d.steps.setCurrentRow(1); pump()
            # 書く・中止・G10 は下の帯にあり、外側の動かし棒は無い
            foot = d._bbx
            for b in (d.b_write, d.b_stop, d.b_g10):
                self.assertTrue(foot.isAncestorOf(b), b.text())
            self.assertFalse(d._tl_scroll.verticalScrollBar().isVisible(), pt)
            d.close()
        # かんたん作成の中に入れる時は、今までの並べ方へ戻る
        d = G.FocasWriteDialog(None, st(12), lambda *a, **k: None)
        d.arrange_embedded(); d.show(); pump()
        self.assertFalse(d._tl_head.isVisible())
        self.assertEqual(d.objectName(), "")
        self.assertTrue(d._cl_layout.indexOf(d._wr_widget) >= 0)
        d.close()

    def test_kind_dialog_fits_632(self):
        import shutil
        shutil.copy(Path(__file__).resolve().parent.parent / "マスタ" / "測定条件_種類別.xlsx", _tmp / "kind.xlsx")
        from nd287_app import kind_conditions_ui as K
        for pt in (7, 12):
            G.apply_font(app, pt); G.apply_theme(app, "ネイビー・コーポレート")
            d = K.KindConditionDialog(None, st(pt), "RBS-250")
            fits(self, d, "kind", pt)
            self.assertLessEqual(d.height(), 632)
            # 23行ぜんぶが縦の動かし棒なしで見える（左右2つに分けた表）
            for g in d.g_rot.halves:
                self.assertFalse(g.verticalScrollBar().isVisible(), pt)
                self.assertGreaterEqual(g.viewport().height(), g.verticalHeader().length() - 1, (pt, g.viewport().height(), g.verticalHeader().length()))
            self.assertEqual(sum(g.rowCount() for g in d.g_rot.halves), len(K.ROTARY_FIELDS))
            d.close()

    def test_other_windows(self):
        """設定は左の一覧（札と同じ5つ）、分析は下の帯に閉じる、過去データは全部の列が横の棒なし、履歴の右は460、つなぐは黄色。"""
        for pt in (7, 12):
            G.apply_font(app, pt); G.apply_theme(app, "ネイビー・コーポレート")
            d = G.SettingsDialog(None, st(pt)); d.show(); pump()
            self.assertEqual(d.tabs.nav.count(), d.tabs.count())
            for i in range(d.tabs.count()):
                d.tabs.nav.setCurrentRow(i)
                self.assertEqual(d.tabs.currentIndex(), i)
            self.assertFalse(d.tabs.tabBar().isVisible())
            d.close()
            w = main_win(pt)
            a = G.AnalysisDialog(w); a.show(); pump()
            self.assertTrue(any(b.text() == "閉じる" for b in a.findChildren(QtWidgets.QPushButton)))
            self.assertFalse(a.cmp_table.horizontalScrollBar().isVisible(), pt)
            a.close()
            pd = G.PastDataDialog(w); pd.show(); pump()
            self.assertFalse(pd.table.horizontalScrollBar().isVisible(), pt)
            pd.close()
            wd = G.FocasWriteDialog(None, st(pt), lambda *a, **k: None); wd.show(); pump()
            self.assertEqual(wd.b_connect.objectName(), "now")
            wd._connected = True; wd._refresh_enabled()
            self.assertNotEqual(wd.b_connect.objectName(), "now")
            wd.close()
            w.close()
            app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)

    def test_param_history_right_460(self):
        from nd287_app import param_history_ui as PH
        for pt in (7, 12):
            G.apply_font(app, pt); G.apply_theme(app, "ネイビー・コーポレート")
            d = PH.ParamHistoryDialog(None, st(pt), hist_root=str(_tmp / "h"), bk_root=str(_tmp / "b")); d.show(); pump()
            self.assertEqual(d.ptbl.parentWidget().width(), 460)
            d.close()

    def test_wizard_and_program_dialog(self):
        """かんたん作成（単独の窓）は新しい外装、隠している枠の題の帯だけは残さない。測定プログラム作成は動かし棒なしで1250×632。"""
        w = main_win(12)
        w.e_model.setText("RW-250R")
        d = G.ProgramDialog(w, w.settings, dict(rotary=True, include_division=True, include_repeat=False, wheel_pitch=10.0, wheel_start=0.0,
                                                wheel_end=360.0, worm_pitch=0.5, worm_range=5.0, worm_start=0.0, blocks=[], repeats=1,
                                                title="ND287 RW-250R", machine="260976K"))
        d.show(); pump()
        self.assertEqual((d.width(), d.height()), (1250, 632))
        self.assertFalse(d.left_scroll.horizontalScrollBar().isVisible())
        self.assertFalse(d.left_scroll.verticalScrollBar().isVisible())
        d.send_fold.set_open(True); pump()
        self.assertTrue(d._send_pop.isVisible())
        d.send_fold.set_open(False); pump()
        self.assertFalse(d._send_pop.isVisible())
        d.close(); w.close()
        getattr(WP, "install_rules", lambda a: None)(app)
        wz = G.ParamWizardDialog(None, st(12), model="RT-283,F", probe_machine=False)
        wz.show(); pump()
        self.assertEqual(wz.objectName(), "tl")
        for c in wz.findChildren(TL.Card):
            gbs = c.findChildren(QtWidgets.QGroupBox, options=QtCore.Qt.FindDirectChildrenOnly)
            for gb in c.findChildren(QtWidgets.QGroupBox):
                if getattr(gb, "_tl_carded", False) and gb.parentWidget() is c.body.parentWidget() and gb.isHidden():
                    self.assertTrue(c.isHidden())
        wz.close()
        app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)


if __name__ == "__main__":
    unittest.main()
