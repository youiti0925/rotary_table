# -*- coding: utf-8 -*-
"""はじめてモードの「プログラムを送る」頁にクランプの欄（2026-12-25 利用者 RTH-522）。登録の条件にクランプがあれば初めから入る・人が直せる・
送ったプログラムを機械から読み戻すと クランプ/アンクランプ が入っている。偽の機械（27号機の形）。実機は未確認。"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import test_easy_sc27_day as D                                            # noqa: E402
import test_easy_nd287_day as ND                                          # noqa: E402
from test_easy_switch import setUpModule, tearDownModule                 # noqa: E402,F401
from nd287_app import kind_conditions as K                               # noqa: E402

RTH = {"歯数": "", "ホイール刻み": "10", "ウォーム刻み": "5", "ウォーム範囲": "360", "ブロック数": "4", "回数": "7",
       "再現開始": "0", "再現終了": "270"}


class ClampPage(D.Day27):
    locals().update({k: None for k in dir(D.Day27) if k.startswith("test_")})

    def register(self, **clamp):
        main = self.day.main
        path = main.settings["kind_conditions_xlsx"]
        K.save_model(path, "RTV-223,SC", rotary_by_kind={"セミ・モーター": dict(RTH, **clamp)}, keep_missing=True)
        main.reload_kind_table()

    def to_prog_page(self):
        p = self.panel()
        self.decide(p)
        self.one_stage(p, "セミ")
        self.estop(False)
        for _ in range(3):
            if p.page != "power":
                break
            p._main()
        if p.page != "prog":
            p._main()
        self.assertEqual(p.page, "prog", p.page)
        return p

    def sent_text(self, p):
        p._prog_do_send()
        self.assertTrue(ND.M_all_in(p), getattr(p, "_prog_error", ""))
        progs = self.lib.m.programs
        keys = [k for k in progs if k.rsplit("/O", 1)[-1].isdigit() and int(k.rsplit("/O", 1)[-1]) == (p.prog_plan["programs"][0]["numbers"][0])]
        self.assertTrue(keys, list(progs)[:10])
        data = progs[keys[0]][0]
        return (data.decode("latin-1") if isinstance(data, bytes) else str(data)).replace("\r", "")

    def test_registered_clamp_is_filled_in_and_sent(self):
        self.register(**{"クランプ": "○", "クランプM": "10", "アンクランプM": "11", "クランプ後ドゥエル": "1.5", "アンクランプ後ドゥエル": "2"})
        p = self.to_prog_page()
        box = p.box_clamp
        self.assertTrue(box.chk.isChecked())
        self.assertEqual((box.e_c.text(), box.e_u.text(), box.s_c.value(), box.s_u.value()), ("M10", "M11", 1.5, 2.0))
        self.assertIn("M10\nG04X1.5\nM80\nM11\nG04X2.\n", self.sent_text(p))        # 機械から読み戻した中身

    def test_user_can_set_clamp_on_the_page_and_it_is_sent(self):
        self.register()                                                           # クランプの無い条件
        p = self.to_prog_page()
        self.assertFalse(p.box_clamp.chk.isChecked())
        p._prog_clamp_edited({"fanuc_clamp_enabled": True, "fanuc_clamp_mcode": "M12", "fanuc_unclamp_mcode": "M13",
                              "fanuc_clamp_dwell_sec": 1.0, "fanuc_unclamp_dwell_sec": 0.5})
        self.assertTrue(p.box_clamp.chk.isChecked())
        self.assertIn("M12\nG04X1.\nM80\nM13\nG04X0.5\n", self.sent_text(p))

    def test_x_axis_numbers_come_from_the_table_and_typed_value_is_learned(self):
        self.register(**{"クランプ": "○"})                                          # 登録にM番号なし → 軸とセミクロから表の番号（どの号機も同じ）
        p = self.to_prog_page()
        self.assertTrue(p.box_clamp.chk.isChecked())
        self.assertEqual((p.box_clamp.e_c.text(), p.box_clamp.e_u.text()), ("M20", "M21"))
        self.assertIn("セミクロ: 締めるだけ", p.box_clamp.lbl_note.text())
        self.assertNotIn("未確認", p.box_clamp.lbl_note.text())
        self.assertFalse(p.prog_plan["clamp_block"])
        self.assertIn("M20\nG04X1.\nM80\nM21\n", self.sent_text(p))
        # 人が番号を直すと、その値で送れて、送れた値が（セミクロとして）覚えられる
        p._prog_clamp_edited(dict(p.box_clamp.values(), fanuc_clamp_mcode="M21", fanuc_unclamp_mcode="M40"))
        self.assertFalse(p.prog_plan["clamp_block"])
        self.assertIn("M21\nG04X1.\nM80\nM40\n", self.sent_text(p))
        self.assertEqual(p.settings.get("clamp_mcodes_learned"), {"27|X|semi": ["M21", "M40"]})

    def test_parts_wheel_and_repeat_by_default_and_worm_can_be_turned_on(self):
        """クランプする所（ホイール・ウォーム・再現）。初めはホイール・再現。窓は増やさず、クランプの欄の中で変える。"""
        self.register(**{"クランプ": "○", "クランプM": "M12", "アンクランプM": "M13"})
        p = self.to_prog_page()
        cp = p.box_clamp.chk_part
        self.assertEqual([cp[k].isChecked() for k in ("fanuc_clamp_wheel", "fanuc_clamp_worm", "fanuc_clamp_repeat")], [True, False, True])
        text = self.sent_text(p)
        worm = text.split("(WORM CW)")[1].split("(--- SAIGEN")[0]
        self.assertNotIn("M12", worm)
        self.assertIn("M12", text.split("(WORM CW)")[0])
        p._prog_clamp_edited(dict(p.box_clamp.values(), fanuc_clamp_worm=True))
        self.assertIn("M12", self.sent_text(p).split("(WORM CW)")[1].split("(--- SAIGEN")[0])

    def test_clamp_off_condition_has_no_clamp(self):
        self.register()
        p = self.to_prog_page()
        self.assertNotIn("M10", self.sent_text(p))

    def test_shots(self):
        """絵を撮る（CLAMP_SHOTS=出力フォルダ のときだけ）。会社PCの画面の大きさ 1280x672・字7と字12。"""
        out = os.environ.get("CLAMP_SHOTS")
        if not out:
            self.skipTest("CLAMP_SHOTS なし")
        import nd287_app.gui as G
        from PySide6 import QtWidgets
        self.register(**{"クランプ": "○", "クランプ後ドゥエル": "1", "アンクランプ後ドゥエル": "1"})     # M番号なし（27号機のX軸は表に無い）
        p = self.to_prog_page()
        app = QtWidgets.QApplication.instance()
        w = p.window()
        for pt in (7, 12):
            G.apply_font(app, pt)
            w.resize(1280, 672)
            w.show()
            for _ in range(60):
                app.processEvents()
            w.grab().save(str(Path(out) / f"はじめてモード_プログラムの頁_クランプ_M未登録_字{pt}.png"))
            self.log.append(("shot", pt, p.box_clamp.geometry().getRect(), p.box_clamp.isVisible()))
        self.assertTrue(p.box_clamp.chk.isChecked())
        # Y軸・23号機（社内のMコード表に M22/M23 がある）: 自動で入る場面
        p.unit = "23"
        for r in p.rows:
            r["axis"] = "Y"
        p._prog_axis = "Y"
        p._prog_clamp_over = None
        p._prog_reset()
        p._prog_make_plan()
        p._render()
        from unittest import mock
        from nd287_app import clamp_mcodes as CM
        for mode, label, want in (("semi", "セミクロ", ("M22", "M23")), ("full", "フルクロ", ("M41", "M23"))):
            with mock.patch.object(CM, "mode_of", return_value=mode):             # 絵のためだけ: この頁の種類を切り替える
                p._prog_clamp_over = None
                p._prog_reset()
                p._prog_make_plan()
                p._render()
                self.assertEqual((p.box_clamp.e_c.text(), p.box_clamp.e_u.text()), want)
                for pt in (7, 12):
                    G.apply_font(app, pt)
                    w.resize(1280, 672)
                    for _ in range(60):
                        app.processEvents()
                    w.grab().save(str(Path(out) / f"はじめてモード_プログラムの頁_クランプ_Y軸_{label}_{want[0]}_{want[1]}_字{pt}.png"))


if __name__ == "__main__":
    unittest.main()
