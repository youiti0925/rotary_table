# -*- coding: utf-8 -*-
"""23号機のくせを入れた偽物の機械で、フルクロの測定 → セミクロの値へ入れ替え → 電源の入れ直し → セミクロの測定 → 枠を元に戻す、までを
続けて通す（2026-12-23）。通常画面（効率モード・非常停止なし・メモリ運転）と、はじめてモード（非常停止を押して書く）の両方。

本物: 主画面・CARTO の通しの窓・かんたん作成・機械へ直接書く窓・はじめてモードの切替の頁・送る／消す／戻す／控え／書くの処理。
偽物: 機械（tests/machine23.py）・CARTO（tests/carto_sim.py）・時計。実機では未確認。
"""
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets                                            # noqa: E402
from nd287_app import focas_client, focas_ops as O, gui as G, prog_slots as S, swap_go   # noqa: E402
from tests.fake_client import DirectClient                               # noqa: E402
from tests.test_slots_whole import build                                 # noqa: E402
import test_easy_switch as ESW                                           # noqa: E402

DS300_Z, FULL, SEMI = ESW.DS300_Z, ESW.FULL, ESW.SEMI

MODEL, SEIBAN = "RTV-510,WA", "50014984"
SW = (100, 0, 0, "PARAMETER ENABLE SWITCH ON")
PW = [0, 1, 0, "POWER MUST BE OFF"]
YES = QtWidgets.QMessageBox.Yes


class Whole(ESW.PanelFlow):
    # 部品だけ使う（PanelFlow の試験は test_easy_switch で流す）
    locals().update({k: None for k in dir(ESW.PanelFlow) if k.startswith("test_")})

    def setUp(self):
        from unittest import mock as _mk
        from nd287_app.easy_machine_in_ui import MachineInPanel as _MP
        _p = _mk.patch.object(_MP, "origin_pick", "on", create=True)      # この試験は、製品の値どおりに書く道（原点確立ON）を見る。OFF は test_origin_onoff・test_easy_sc27_dlg
        _p.start()
        self.addCleanup(_p.stop)
        import nd287_app.gui as _G
        _q = _mk.patch.object(_G.FocasWriteDialog, "_origin_mode", lambda self: ("on", ""))     # 通常画面の書く窓も、製品の値どおり（ON）
        _q.start()
        self.addCleanup(_q.stop)
        _r = _mk.patch.object(_G, "origin_mode_of", lambda owner: "on")
        _r.start()
        self.addCleanup(_r.stop)
        super().setUp()
        O.set_estop_mode("estop_only")                                   # 会社PCの設定のまま
        (self.work / "day").mkdir()
        self.day = build(str(self.work / "day"), axis="Z")
        self.addCleanup(self.day.main.close)
        self.addCleanup(self.day.d.close)
        m, main, d = self.day.machine, self.day.main, self.day.d
        # パラメータとプログラムが入った、同じ1台の機械にする
        self.lib.m.programs = m.lib.programs
        self.lib.m.remaining = 0
        self.lib.m.alarms = [SW]
        m.back, m.lib = DirectClient(lib=self.lib), self.lib.m
        m.before = {n: m.data(n) for n in m.names()}
        st = main.settings
        st.update({k: self.settings[k] for k in (
            "param_product_dir", "param_basic_dir", "controller_master_csv", "param_change_csv", "param_custom_index_csv", "model_standard_csv",
            "motor_capacity_csv", "focas_write_log_csv", "focas_families", "basic_from_machine_dir", "focas_registry_csv", "prog_log_csv",
            "focas_backup_dir")}, focas_host="127.0.0.1")
        self.assertIs(d.settings, st)
        main.e_model.setText(MODEL)
        d.e_model.setText(MODEL)
        d.e_axis.setText("Z")
        self.saves = []
        main._ask_overwrite = lambda names, x: self.fail(f"同じ名前で保存しようとした: {names}")
        for p in (mock.patch.object(focas_client, "make_client", lambda *a, **k: m),
                  mock.patch("nd287_app.rules.log_path", lambda *a: self.work / "規則の結果記録.csv"),     # アプリの場所に記録を作らない
                  mock.patch.object(G, "save_settings", lambda s: self.saves.append(1)),
                  mock.patch.object(QtWidgets.QMessageBox, "question", lambda *a, **k: YES),
                  mock.patch.object(QtWidgets.QMessageBox, "information", lambda *a, **k: None),
                  mock.patch.object(QtWidgets.QMessageBox, "warning", lambda *a, **k: YES)):
            p.start()
            self.addCleanup(p.stop)

    # --- 人のすること
    def estop(self, on):
        self.lib.m.status["emergency"] = 1 if on else 0
        self.lib.m.status["aut"] = 1                                      # つまみはメモリ運転のまま

    def power_cycle(self, keep=()):
        m = self.day.machine
        m.power_off()
        with self.assertRaises(focas_client.FocasError):
            m.call("status")
        m.power_on()
        m.lib.alarms = [SW, *keep]
        m.selected = 900

    def until(self, ok, what, sec=30):
        end = time.monotonic() + sec
        while not ok():
            self.day.app.processEvents()
            time.sleep(0.005)
            if time.monotonic() > end:
                self.fail("終わりません: " + (what() if callable(what) else what))

    def measure(self, loop):
        d = self.day.d
        self.assertEqual(d.c_loop.currentText(), loop)
        self.assertEqual(d._switch_mode() if hasattr(d, "_switch_mode") else d.c_switch_mode.currentData(), "split")
        for w, v in ((d.s_wheel, 10), (d.s_span, 0.020), (d.s_div, 10), (d.s_points, 4), (d.s_runs, 7), (d.s_start, 0), (d.s_end, 360)):
            w.setValue(v)
        d.e_axis.setText("Z")
        self.assertEqual(d.e_machine.text(), "266493CRY" if loop == "フルクロ" else "266493")   # 前の末尾を引き継がない
        self.day.carto.saved.clear()
        n = len(self.day.machine.started)
        err = self.day.press()
        self.assertIsNone(err, self.day.said[-15:])
        self.assertEqual(self.day.machine.started[n:], [7920, 7921, 7922])      # 3本を順に、1回ずつ
        self.assertEqual(self.day.machine.singles, 0)                            # 拾われない事がある書き方は使わない
        self.assertEqual(self.day.machine.sp, 1)
        self.slots_back()

    def slots_back(self):
        m = self.day.machine
        self.assertEqual({n: m.data(n) for n in m.names()}, m.before)
        self.assertEqual(S.pending(self.day.d.settings), [])

    # --- かんたん作成を、中身は本物のまま、人の代わりに押す
    def wizard(self, act):
        def run(dlg):
            self.opened_dlg = dlg
            dlg.show()
            act(dlg)
            dlg.close()
            return 0
        return mock.patch.object(G.ParamWizardDialog, "exec", run)

    def writer_ready(self, dlg):
        self.until(lambda: dlg._writer is not None and dlg._writer._wplan is not None and not dlg._writer._busy,
                   lambda: f"段{dlg._step}／{dlg.lbl_swap.text()}／{dlg.lbl_now.text()}／{dlg._writer and (dlg._writer.lbl_backup.text(), dlg._writer.lbl_summary.text(), dlg._writer.lbl_state.text())}")
        w = dlg._writer
        w._timer.stop()
        return w

    def put_full(self, dlg):
        """いつもの入れ方: 伝票番号 → 仮モーター → 23号機 → 書く。"""
        dlg._writer_auto = True
        dlg.e_seiban.setText(SEIBAN)
        dlg.search()
        for f in dlg._files:
            f["chk"].setChecked(True)
        dlg.cmb_motor.setCurrentIndex(dlg.cmb_motor.findData("temp"))
        dlg.e_motor_id.setText("290")
        dlg._update_candidates()
        i = next(k for k, (c, _a) in enumerate(dlg._cand) if str(c.unit) == "23")
        dlg.cmb_ctrl.setCurrentIndex(dlg.cmb_ctrl.findData(i))
        dlg._apply_mode()
        dlg._on_next()
        dlg._on_next()
        self.until(lambda: dlg._writer._connected and not dlg._writer._busy, "つなぐ")
        dlg._writer.b_backup.click()                                      # 非常停止を押してある間は、控えは人が押す（今までどおり）
        w = self.writer_ready(dlg)
        self.write(w)

    def write(self, w):
        w._set_connected(True)
        for _ in range(12):                                               # 初めて書く型は、同じ値の確認を先に
            if not (w.cmb_verify.count() and w.b_verify.isEnabled()):
                break
            w.b_verify.click()
            self.until(lambda: not w._busy, "同じ値の確認")
        self.assertTrue(w.b_write.isEnabled(), w.lbl_why.text())
        w.b_write.click()
        self.until(lambda: not w._busy and w._result is not None, "書く")
        self.assertEqual(w._result.state, "done", w.txt_result.toPlainText())


class TestNormal(Whole):
    def setUp(self):
        super().setUp()
        self.day.main.settings["efficiency_mode"] = True

    def full_in(self):
        self.estop(True)
        with self.wizard(self.put_full):
            self.day.main.show_param_dialog()
        self.assertEqual(self.now7(), FULL)
        self.assertEqual(self.opened_dlg.machine_job["axes"], {"回転": "Z"})
        self.estop(False)
        self.power_cycle()
        self.day.main.set_measure_kind("フル・スケール付き")
        self.day.main.show_carto_run()

    def swap(self, dlg):
        """入れ替えの窓: 何も選ばずに、つないで一覧が出る → 番号を試す → 印を付ける → 書く。"""
        w = self.writer_ready(dlg)
        self.assertEqual((dlg._step, dlg._semi_choice()), (3, True))
        self.assertEqual({int(i["no"]) for i in w._wplan["items"]}, set(SEMI))
        self.assertEqual({i["label"] for i in w._wplan["items"]}, {"A3"})
        self.assertEqual(self.now7(), FULL)                               # 開いただけでは何も書かない
        self.assertFalse(w.b_write.isEnabled())
        for _ in range(12):
            if not (w.cmb_verify.count() and w.b_verify.isEnabled()):
                break
            w.b_verify.click()
            self.until(lambda: not w._busy, "同じ値の確認")
        w.b_try_numbers.click()
        self.until(lambda: not w._busy, "番号を試す")
        self.assertFalse(w.b_write.isEnabled())                           # 1815・2000 は、人が印を付けるまで書けない
        w.chk_first.setChecked(True)
        self.write(w)

    def go(self, keep=(), alarms=(PW,)):
        self.full_in()
        self.measure("フルクロ")
        d = self.day.d
        self.assertFalse(d.b_swap.isHidden(), self.day.said[-8:])          # 正式に保存したら、入れ替えのボタンが出る
        self.lib.sc["write_alarms"] = {1815: [list(a) for a in alarms]}    # 実機: 電源の入れ直しを求めるアラームが出る
        with self.wizard(self.swap):
            d.b_swap.click()
        self.lib.sc.pop("write_alarms", None)
        self.assertEqual(self.now7(), SEMI)
        self.assertIn("電源を入れ直してから", self.day.main._after_save["text"])
        self.assertEqual(self.day.main.chosen_kind(), "セミ・モーター")
        self.power_cycle(keep)

    def test_full_swap_power_semi_and_slots(self):
        self.go()
        self.measure("セミクロ")
        self.assertEqual(self.now7(), SEMI)
        self.assertTrue(self.day.d.b_swap.isHidden())
        self.assertEqual(self.lib.m.status["emergency"], 0)

    def test_ds0300_after_the_swap_stops_the_next_run_until_origin(self):
        """入れ替えで原点のアラームが出て電源を入れても残る場合（23号機で出るかは未確認）: 起動せずに理由を出し、原点を決めれば続けられる。"""
        self.go(keep=(DS300_Z,), alarms=(PW, DS300_Z))
        n = len(self.day.machine.started)
        self.assertIsNotNone(self.day.press())
        self.assertIn("DS0300", " ".join(self.day.said) + str(self.day.failed))
        self.assertEqual(len(self.day.machine.started), n)
        self.slots_back()
        self.lib.m.alarms = [SW]
        self.measure("セミクロ")

    def test_ds0300_swap_can_be_undone_at_once(self):
        """入れ替えで原点のアラームが出ても、最後まで書く（半分で止めない）。その場でフルクロの値に戻すこともできる。"""
        self.full_in()
        self.lib.sc["write_alarms"] = {1815: [list(PW), list(DS300_Z)]}

        def act(dlg):
            self.swap(dlg)
            w = dlg._writer
            self.assertEqual(self.now7(), SEMI)
            w.b_undo.click()
            self.until(lambda: not w._busy, "元に戻す")
            self.assertEqual(self.now7(), FULL, w.txt_result.toPlainText())
        with self.wizard(act):
            self.day.main.start_semi_swap()
        self.assertEqual(self.day.main.chosen_kind(), "フル・スケール付き")          # 戻したので、画面もフルクロのまま
        self.assertEqual(self.day.d.c_loop.currentText(), "フルクロ")
        self.assertFalse(self.day.main.settings[swap_go.KEY]["semi"])

    def test_start_before_power_cycle_is_refused(self):
        self.full_in()
        self.measure("フルクロ")
        self.lib.sc["write_alarms"] = {1815: [list(PW)]}
        with self.wizard(self.swap):
            self.day.d.b_swap.click()
        n = len(self.day.machine.started)
        self.assertIsNotNone(self.day.press())                             # 電源を入れ直す前は、測り始めない
        self.assertEqual(len(self.day.machine.started), n)
        self.slots_back()

    def test_other_machine_cannot_be_written(self):
        self.full_in()
        job = dict(self.day.main.settings[swap_go.KEY], cnc_id="別の機械")
        self.day.main.settings[swap_go.KEY] = job

        def look(dlg):
            self.until(lambda: dlg._writer is not None and dlg._writer._connected and not dlg._writer._busy, "つなぐ")
            dlg._writer.b_backup.click()                                   # 違う機械なので、控えは自動では取らない
            w = self.writer_ready(dlg)
            self.assertFalse(w.b_write.isEnabled())
            self.assertIn("違う機械につながっています", w.lbl_why.text())
        with self.wizard(look):
            self.day.main.start_semi_swap()
        self.assertEqual(self.now7(), FULL)

    def test_without_a_record_opens_normally_and_says_why(self):
        for job, word in ((None, "記録がありません"), ({"seiban": "1", "model": "RTT-1", "axes": {"回転": "Z"}}, "違います"),
                          ({"seiban": "1", "model": MODEL, "axes": {"傾斜": "Z"}}, "回転がありません")):
            self.day.main.settings[swap_go.KEY] = job
            with self.wizard(lambda dlg: (self.assertIn(word, dlg.lbl_swap.text()), self.assertEqual(dlg._step, 1))):
                self.day.main.start_semi_swap()

    def test_off_shows_nothing_new(self):
        self.day.main.settings["efficiency_mode"] = False
        self.full_in()
        self.measure("フルクロ")
        self.assertTrue(self.day.d.b_swap.isHidden())
        self.assertNotIn("入れ替える", str([b[0] for b in self.day.main._after_save["buttons"]]))


class TestEasy(Whole):
    """はじめてモード: 書き方は今までどおり（非常停止を押して書く）。測るのは同じ通しの窓。"""

    def panel(self, **extra):
        p = super().panel(**extra)
        p.factory = lambda s: self.day.machine
        return p

    def test_full_swap_power_semi_and_slots(self):
        main = self.day.main
        main._easy_dlg = mock.Mock()
        main.settings["efficiency_mode"] = True                            # 入っていても、はじめてモードは変わらない
        self.estop(True)
        self.first_full()
        self.estop(False)
        self.power_cycle()
        main.set_measure_kind("フル・スケール付き")
        main.easy_carto_stage("フルクロ", False)
        main.easy_open_carto_run("Z")
        self.measure("フルクロ")
        self.assertTrue(self.day.d.b_swap.isHidden())

        p = self.switch_panel("semi", carto_stage=main.easy_carto_stage)
        w = self.writes()
        p._main()                                                          # 控えを取って確かめる
        self.assertEqual(p.page, "write", p._sw_error)
        p._do_trial()
        p._do_write()
        self.assertEqual((self.writes(), self.now7()), (w, FULL))          # 非常停止を押すまで、1件も書かない
        self.estop(True)
        p = self.switch_panel("semi", carto_stage=main.easy_carto_stage, carto_program=main.easy_carto_program)
        p._main()
        self.write_and_read(p)
        self.assertEqual(self.now7(), SEMI)
        self.estop(False)
        self.power_cycle()
        p._main()                                                          # 測定プログラムの頁: 枠が足りないので、ここでは送らない
        self.assertEqual(p.page, "prog", p._outcome)
        self.assertIn("ここでは送らずに進みます", self.texts(p), (p.prog_rd, p._prog_error))
        self.assertIn("送らずに次へ", p.b_main.text())
        ended = []
        p.finished.connect(ended.append)
        p._main()
        self.assertEqual(ended, [1])
        self.slots_back()
        main.set_measure_kind("セミ・モーター")
        main.easy_carto_stage("セミクロ", False)
        main.easy_open_carto_run("Z")
        self.measure("セミクロ")
        self.assertEqual(self.now7(), SEMI)


if __name__ == "__main__":
    unittest.main()
