# -*- coding: utf-8 -*-
"""2026-12-12 29号機: はじめてモードが TWA-200 の客先の範囲（1320=+111／1321=-31）を選びも無く書き、
測る範囲（-180〜+180）が入らなくなった。範囲を選ぶ・項目を外す・狭ければ止める、の試験。"""
import unittest

from nd287_app import easy_machine_in as M
from nd287_app import fanuc_param

from tests.test_easy_machine_in import PanelBase

RAW = ("%\nN01320Q1A1P-1.0A2P-1.0A3P-1.0A4P111.0\nN01321Q1A1P1.0A2P1.0A3P1.0A4P-31.0\n"
       "N02021Q1A1P0A2P0A3P512A4P384\n%\n")


class TestHelpers(unittest.TestCase):
    def test_limits_read_from_the_text(self):
        self.assertEqual(M.axis_limits(RAW, "A4"), (111.0, -31.0, True))
        self.assertEqual(M.axis_limits(RAW, "A3"), (-1.0, 1.0, False))        # -1/+1 は範囲なし

    def test_range_problem_when_measure_does_not_fit(self):
        msg = M.range_problem(RAW, "A4", (-180.0, 180.0), name="傾斜（A軸）")
        self.assertIn("傾斜（A軸）", msg)
        self.assertIn("入りません", msg)
        self.assertEqual(M.range_problem(RAW, "A4", (-30.0, 110.0)), "")
        self.assertEqual(M.range_problem(RAW, "A3", (0.0, 360.0)), "")
        self.assertIn("確かめられません", M.range_problem(RAW, "A4", None))

    def test_exclude_items_keeps_the_machine_value(self):
        job = {"items": [{"no": 2021, "label": "A3", "old": "0", "new": "512", "key": "word/A"},
                         {"no": 2021, "label": "A4", "old": "0", "new": "384", "key": "word/A"},
                         {"no": 1320, "label": "A4", "old": "-1.0", "new": "111.0", "key": "real/A"}],
               "expected": 3, "verify_keys": ["word/A", "real/A"], "newtext": RAW}
        out = M.exclude_items(job, {(2021, "A3"), (2021, "A4")})
        self.assertEqual([it["no"] for it in out["items"]], [1320])
        self.assertEqual(out["expected"], 1)
        self.assertEqual(out["verify_keys"], ["real/A"])
        self.assertEqual(fanuc_param.get_value(out["newtext"], "2021", "A3"), "0")
        self.assertEqual(fanuc_param.get_value(out["newtext"], "2021", "A4"), "0")
        self.assertEqual(len(job["items"]), 3)                                 # 元は変えない

    def test_varying_numbers_counts_same_model_only(self):
        import tempfile, os
        d = tempfile.mkdtemp()
        rows = {"a.prm": "384", "b.prm": "0", "c.prm": "384"}
        for name, v in rows.items():
            with open(os.path.join(d, name), "w", encoding="cp932") as fh:
                fh.write(f'"2021","---","","","{v}","x"\n"1425","---","","","\'229.000","y"\n')
        index = {"a.prm": {"model": "TWA-200", "axis": "T"}, "b.prm": {"model": "TWA-200", "axis": "T"},
                 "c.prm": {"model": "TWA-100", "axis": "T"}}
        vary, n = M.varying_numbers(index, d, "TWA-200", "T", [2021, 1425])
        self.assertEqual(vary, {2021})
        self.assertEqual(n, 2)


class TestPanelChoices(PanelBase):
    def walk_to_decide(self, p):
        self.connected(p)
        p._main()
        self.assertEqual(p.page, "decide")
        self.choose_undecided(p)
        self.assertIsNotNone(p.job, p.lbl_text.text())

    def test_range_choice_starts_at_no_range_and_items_can_be_left_out(self):
        p = self.panel()
        self.walk_to_decide(p)
        self.assertEqual(p.cmb_soft.currentData(), "disable")                 # 初めは範囲なし
        self.assertTrue(p.item_checks)
        n = len(p.job["items"])
        key = next(iter(p.item_checks))
        p.item_checks[key].setChecked(False)
        self.assertEqual(len(p.job["items"]), n - 1)
        self.assertNotIn(key, [M.item_key(it) for it in p.job["items"]])
        self.assertEqual(len(p.job_full["items"]), n)
        p.item_checks[key].setChecked(True)
        self.assertEqual(len(p.job["items"]), n)

    def test_from_seiban_writes_as_the_slip_at_first(self):
        p = self.panel()
        self.walk_to_decide(p)
        self.assertEqual(p.excluded, set())                                   # 伝票番号から: 初めは伝票どおり（設計 I4）

    def test_all_items_left_out_goes_to_programs_not_dead_end(self):
        p = self.panel()
        self.walk_to_decide(p)
        for ch in list(p.item_checks.values()):
            ch.setChecked(False)
        self.assertEqual(p.job["items"], [])
        self.assertTrue(p.b_main.isEnabled())
        self.assertIn("プログラム", p.b_main.text())
        p._main()
        self.assertEqual(p.page, "prog")
        self.assertTrue(p.params_skipped)

    def test_narrow_range_stops_before_writing(self):
        p = self.panel()
        self.walk_to_decide(p)
        r = p._measured_row()
        label = f"A{M.AXES.index(r['axis']) + 1}"
        text, _ = fanuc_param.set_value(p.job["newtext"], "1320", "111.0", label)
        text, _ = fanuc_param.set_value(text, "1321", "-31.0", label)
        p.job = dict(p.job, newtext=text)
        p.meas = {r["kind"]: (-180.0, 180.0)}
        self.assertIn("入りません", p.range_message())
        p._render()
        self.assertFalse(p.b_main.isEnabled())


if __name__ == "__main__":
    unittest.main()


class TestOtherAxis(PanelBase):
    """2軸の製品: 1つ目を保存したあと、もう片方を測る道（設計 F12。2026-12-12 見直しの 2）。"""

    def test_preset_fills_the_slip_and_the_axis_to_measure(self):
        p = self.panel(preset={"query": "50014984", "measure_tilt": False})
        real = p.planner.search

        def two(sb):
            prods = real(sb)
            one = prods[0]
            return [dict(one, kind="傾斜", cap="80A", voltage="200V"), dict(one, kind="回転", cap="160A", voltage="200V")]
        p.planner.search = two
        p.start()
        self.assertEqual(p.e_seiban.text(), "50014984")
        self.assertTrue(p.two_axis())
        self.assertIs(p.measure_tilt, False)                                  # 前に測らなかった方（回転）が選んである
        self.assertEqual(p.result()["query"], "50014984")

    def test_finish_offers_the_other_axis_above_restore(self):
        from PySide6 import QtWidgets
        from test_easy_mode import FakeHost, FakePoller, S
        from nd287_app import easy_mode
        from nd287_app.easy_flow import INDEX

        class MachineInPanel(QtWidgets.QWidget):
            def result(self):
                return {"handoff": True, "cycled": False, "unit": "29", "program_manual": False, "panel": True,
                        "measure_kind": "傾斜", "query": "50015213", "kinds": ["傾斜", "回転"]}

            def reject(self):
                pass

        host = FakeHost()
        host.show_restore_machine = lambda: None
        dlg = easy_mode.EasyModeDialog(host, FakePoller(S(aut=0, emergency=0)))
        self.addCleanup(dlg.close)
        dlg._start_flow("measure")
        dlg._wiz = MachineInPanel(dlg.embed)
        dlg._wizard_finished(1)
        self.assertEqual(dlg._other_axis_kind(), "回転")
        dlg._enter(INDEX["finish"])
        btns = [b for b in dlg.findChildren(QtWidgets.QPushButton) if b.accessibleName().startswith("次に回転を測る")]
        self.assertEqual(len(btns), 1)
        lay = dlg.extra
        i_table = next(i for i in range(lay.count()) if lay.itemAt(i).widget() is dlg._extra_widgets["plan_table"])
        i_restore = next(i for i in range(lay.count()) if lay.itemAt(i).layout() is not None
                         and lay.itemAt(i).layout().indexOf(dlg._extra_widgets["restore"]) >= 0)
        self.assertLess(i_table, i_restore)       # 元に戻すより上（戻すと書き直しになる）。次に測る表の下に小さく並べる
        entered = []
        dlg._enter = lambda i: entered.append(i)
        btns[0].click()
        self.assertEqual(entered, [INDEX["machine_in"]])
        self.assertEqual(dlg.ctx["other_preset"], {"query": "50015213", "measure_tilt": False})
        self.assertNotIn("handoff", dlg.ctx)


class TestRestoreMore(unittest.TestCase):
    """元に戻すで1回分を戻したあと、その前の書込が残っていれば知らせる（見直し 7）。"""

    def test_more_only_after_an_undo(self):
        from unittest import mock
        from nd287_app import gui
        d = mock.Mock(_undone_once=False)
        self.assertIsNone(gui.MainWindow._restore_more(d))
        older = mock.Mock()
        d = mock.Mock(_undone_once=True, _ident={"cnc_id": "X"})
        d._root.return_value = "R"
        with mock.patch.object(gui.focas_ops, "find_pending_job", return_value=older) as f:
            self.assertIs(gui.MainWindow._restore_more(d), older)
            f.assert_called_once_with("R", "X")


class TestWriteEstop(PanelBase):
    """書く画面: 非常停止を読んで、押されるまで「書けるか確かめる」を押せなくし、押されたら緑にする（見直し 10）。"""

    def test_trial_waits_for_the_estop(self):
        from unittest import mock
        from tests.test_easy_machine_in import TestPanel
        from nd287_app import focas_ops
        p = self.panel()
        with mock.patch.object(focas_ops, "estop_mode", return_value="estop_only"):
            TestPanel.walk_to_write(self, p)
            from PySide6 import QtWidgets
            ws = lambda: [p.extra.itemAt(i).widget() for i in range(p.extra.count()) if p.extra.itemAt(i).widget()]
            trial = lambda: p.b_main                                         # 確かめのボタンは無い。「書く」が、非常停止が合ったときだけ押せる
            # 非常停止の行は枠の中に入っているので、中の字まで見る（2026-12-26）
            self.labels = lambda p_: [x.text() for w in ws() for x in [w] + w.findChildren(QtWidgets.QLabel) if isinstance(x, QtWidgets.QLabel)]
            p._estop_read({"emergency": 0})
            self.assertFalse(trial().isEnabled())
            self.assertTrue(any("まだ押されていません" in t for t in self.labels(p)))
            p._estop_read({"emergency": 1})
            self.assertTrue(trial().isEnabled())
            self.assertTrue(any("押されています" in t for t in self.labels(p)))
            p._estop_read({"__error__": "x"})                              # 読めないときは止めない
            self.assertTrue(trial().isEnabled())


class TestStartLatch(unittest.TestCase):
    """緑の起動: 振りは一瞬で M00 で止まるので、一度動いたら「済み」のままにする（2026-12-12 29号機）。"""

    def test_running_is_latched(self):
        from nd287_app import easy_flow as F
        tr = {"offline": False, "run0": 0}
        on = lambda run: {"online": True, "run": run}
        self.assertFalse(F.is_done("running", on(0), tr))
        F.note_run("running", on(3), tr)                       # 一瞬動いた
        self.assertTrue(F.is_done("running", on(1), tr))       # M00 で止まっても済み
        tr2 = {"offline": False, "run0": 0}
        F.note_run("running", on(1), tr2)                      # 動いた所は見えなかったが、リセット→止まりに変わった
        self.assertTrue(F.is_done("running", on(1), tr2))
        tr3 = {"offline": False, "run0": 1}
        F.note_run("running", on(1), tr3)                      # 入ったときから止まり: まだ押していない
        self.assertFalse(F.is_done("running", on(1), tr3))


class TestRemeasureFromFinish(PanelBase):
    """保存のあと（おつかれさま）からも、同じ条件でもう一度測れる。書く・送るは飛ばしてプログラムの呼び出しへ。"""

    def test_finish_has_remeasure(self):
        from PySide6 import QtWidgets
        from test_easy_mode import FakeHost, FakePoller, S
        from nd287_app import easy_mode
        from nd287_app.easy_flow import INDEX
        host = FakeHost()
        dlg = easy_mode.EasyModeDialog(host, FakePoller(S(aut=0, emergency=0)))
        self.addCleanup(dlg.close)
        dlg._start_flow("measure")
        dlg._enter(INDEX["finish"])
        b = [w for w in dlg.findChildren(QtWidgets.QPushButton) if w.text().startswith("同じ条件でもう一度測る")]
        self.assertEqual(len(b), 1)
        entered = []
        dlg._enter = lambda i: entered.append(i)
        dlg._unsaved = lambda: False
        b[0].click()
        self.assertEqual(entered, [INDEX["prog_select"]])


class TestWaitBox(PanelBase):
    def test_wait_box_shows_progress_big(self):
        p = self.panel()
        lb = p._wait_box("機械の今の中身を控えています")
        p._on_progress("控え 12/167 //CNC_MEM/USER/PATH1/O1610")
        self.assertIn("お待ちください", lb.text())
        self.assertIn("控え 12/167", lb.text())
        self.assertNotIn("CNC_MEM", lb.text())
        self.assertIn("font-size:22px", lb.styleSheet())


class TestQuickProgramBackup(unittest.TestCase):
    """プログラムを送る前の2回目の控え: 上書きする番号の中身・一覧・パラメータだけ（2026-12-12 利用者「いいよ」）。"""

    def test_partial_backup_and_full_lookup(self):
        import copy, json, tempfile, time, sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from fake_client import DirectClient
        from nd287_app import focas_backup as B, easy_machine_in as EM
        from nd287_app.settings import DEFAULTS
        tmp = Path(tempfile.mkdtemp())
        st = copy.deepcopy(DEFAULTS)
        st["focas_backup_dir"] = str(tmp)
        full = B.take_backup(DirectClient().connect(), tmp, st)
        self.assertTrue(full.complete)
        part = B.take_backup(DirectClient().connect(), tmp, st, only_programs={901}, dumps=("param",))
        self.assertTrue(part.complete, part.problems)
        self.assertTrue((part.folder / "パラメータ.DAT").is_file())
        self.assertFalse((part.folder / "ピッチ誤差補正.DAT").exists())
        self.assertTrue((part.folder / "プログラム/CNC_MEM/USER/PATH1/O901").is_file())
        self.assertFalse((part.folder / "プログラム/CNC_MEM/USER/LIBRARY/O9001").exists())
        info = json.loads((part.folder / B.INFO_NAME).read_text(encoding="utf-8"))
        self.assertGreater(info["programs"]["listed"], 1)                     # 一覧は全部
        cid = info["cnc_id"]
        self.assertEqual(EM.full_backup_for(full.folder, cid), str(full.folder))
        self.assertEqual(EM.full_backup_for(part.folder, cid), str(part.folder))   # 1回目もプログラムは一部だけ（2026-12-12）。一覧はある
        self.assertEqual(EM.full_backup_for(full.folder, "other"), "")         # 別の機械
        self.assertEqual(EM.full_backup_for(full.folder, cid, now=time.time() + 31 * 60), "")   # 古い


class TestCondOnProductPage(PanelBase):
    """製品が決まった頁で、測り方の登録の有無を先に出す（2026-12-12 利用者「登録が無かったらどうなるの？」）。"""

    def test_missing_registration_is_told_on_the_product_page(self):
        reg = []
        p = self.panel(register_cond=lambda: reg.append(1))
        p.start()
        p.e_seiban.setText("50014984")
        p._search()
        p._masters = lambda: {}                                                  # 登録なし
        p._render()
        p._go("kind")
        labs = [p.extra.itemAt(i).widget().text() for i in range(p.extra.count())
                if p.extra.itemAt(i).widget() is not None and hasattr(p.extra.itemAt(i).widget(), "text")]
        self.assertTrue(any("測り方が登録されていません" in t for t in labs), labs)
        btn = next(p.extra.itemAt(i).widget() for i in range(p.extra.count())
                   if type(p.extra.itemAt(i).widget()).__name__ == "QPushButton" and p.extra.itemAt(i).widget().text().startswith("いま登録する"))
        btn.click()
        self.assertEqual(reg, [1])


class TestNoProductData(PanelBase):
    """製品データが無い型式: 型式でさがして 0 件でも、測る軸を選んで、パラメータは書かずにプログラムの頁へ進める（設計 A6）。"""

    def test_no_data_path_reaches_the_program_page(self):
        p = self.panel()
        p.start()
        p.kata_query = "ZZZ-999"
        p._no_data_go(True)
        self.assertEqual([x["kind"] for x in p.products], ["傾斜"])
        self.assertEqual(self.models[-1:], ["ZZZ-999"])
        p._main()
        self.assertEqual(p.page, "how")            # 案5: 何で回しますか（1回だけ聞く）
        p._how_choose("unit")
        self.assertEqual(p.page, "unit")
        p._apply_unit("23")
        p._main()
        self.assertEqual(p.page, "connect")
        p._read()
        self.assertTrue(p.rd["ok"], p.rd)
        p._main()
        self.assertEqual(p.page, "decide")
        self.assertIsNone(p.job)                                              # 書く内容は作らない
        self.assertEqual(p.b_main.text(), "プログラムを送る画面へ ▶")
        p._main()
        self.assertEqual(p.page, "prog")
        self.assertTrue(p.params_skipped)


class TestCondKindForMeasuredAxis(PanelBase):
    """製品の頁で選んだ種類は、測る軸（2軸なら選んだ方）の種類として入る（2026-12-12 本物の画面で回転の方に入っていた）。"""

    def test_pick_kind_goes_to_the_measured_axis(self):
        got = []
        p = self.panel(set_kind=lambda k, tilt=None: got.append((k, tilt)))
        p.start()
        p.products = [{"kind": k, "model": "X", "cap": "", "voltage": "", "motor_id": "", "motor": "", "name": "", "values": {}, "gear": None, "path": ""} for k in ("傾斜", "回転")]
        p.measure_tilt = True
        p._cond_state = lambda: {"tilt": True, "kinds": ["セミ・モーター", "セミ・駆動装置"], "kind": "", "div": {}}
        p._cond_pick_kind("セミ・モーター")
        self.assertEqual(got[-1], ("セミ・モーター", True))


class TestAutoNextAfterStart(PanelBase):
    """緑の起動を押したのが分かったら、［次へ］を押さなくても次の画面へ（2026-12-12 利用者）。"""

    def test_start1_and_start2_go_on_by_themselves(self):
        from test_easy_mode import FakeHost, FakePoller, S
        from nd287_app import easy_mode
        from nd287_app.easy_flow import INDEX
        host = FakeHost()
        poller = FakePoller(S(aut=1, emergency=0))
        dlg = easy_mode.EasyModeDialog(host, poller)
        self.addCleanup(dlg.close)
        dlg._start_flow("measure")
        dlg._hctx = lambda: {"capturing": True}
        gone = []
        sid = lambda: easy_mode.STEPS[dlg.i]["id"]
        dlg._next = lambda: gone.append(1)
        dlg._enter(INDEX["start1"])
        dlg.track["run0"] = 0
        poller.st = dict(S(aut=1, emergency=0), run=3); dlg._tick()          # 振りが動いている: まだ
        self.assertEqual(gone, [])
        poller.st = dict(S(aut=1, emergency=0), run=1); dlg._tick()          # M00 で止まった → 次へ
        self.app.processEvents()
        self.assertEqual(gone, [1])
        dlg._enter(INDEX["start2"])
        dlg._tick()
        self.app.processEvents()
        self.assertEqual(gone, [1])                                            # 止まったまま: まだ
        poller.st = dict(S(aut=1, emergency=0), run=3); dlg._tick()
        self.app.processEvents()
        self.assertEqual(gone, [1, 1])

    def test_no_auto_when_capture_did_not_start(self):
        from test_easy_mode import FakeHost, FakePoller, S
        from nd287_app import easy_mode
        from nd287_app.easy_flow import INDEX
        poller = FakePoller(S(aut=1, emergency=0))
        dlg = easy_mode.EasyModeDialog(FakeHost(), poller)
        self.addCleanup(dlg.close)
        dlg._start_flow("measure")
        dlg._hctx = lambda: {"capturing": False}
        gone = []
        dlg._next = lambda: gone.append(1)
        dlg._enter(INDEX["start2"])
        poller.st = dict(S(aut=1, emergency=0), run=3); dlg._tick()
        self.app.processEvents()
        self.assertEqual(gone, [])


class TestKataPrefilled(PanelBase):
    """測り方の頁で決めた型式を、伝票番号の頁の「型式でさがす」に初めから入れておく（2026-12-12 利用者）。"""

    def test_model_is_prefilled(self):
        p = self.panel(model_fn=lambda: "TWA-200")
        p.start()
        self.assertEqual(p.e_kata.text(), "TWA-200")


class TestFinishRegister(PanelBase):
    """保存後の画面: この測定条件で登録する（同じ物は登録済みと出す）・次に再現性を測る（2026-12-12 利用者）。"""

    def _dlg(self, state, repeat="傾斜再現性"):
        from test_easy_mode import FakeHost, FakePoller, S
        from nd287_app import easy_mode
        from nd287_app.easy_flow import INDEX
        host = FakeHost()
        host.easy_register_state = lambda: state
        host.easy_repeat_mode = lambda: repeat
        host.registered = []
        host.register_kind_here = lambda ask=True: host.registered.append(ask) or True
        dlg = easy_mode.EasyModeDialog(host, FakePoller(S(aut=0, emergency=0)))
        self.addCleanup(dlg.close)
        dlg._start_flow("measure")
        dlg._enter(INDEX["finish"])
        return dlg, host

    def test_register_button_and_already_registered(self):
        st = {"ok": True, "model": "TWA-200", "kind": "セミ・モーター", "label": "モーター", "tilt": True,
              "had": False, "same": False, "axes": {"傾斜": False, "回転": True}, "what": "分割"}
        dlg, host = self._dlg(st)
        b = dlg._extra_widgets["reg"]
        self.assertIn("この測定条件で登録する", b.text())
        b.click()
        self.assertEqual(host.registered, [False])
        dlg2, _h = self._dlg(dict(st, had=True, same=True))
        self.assertIn("登録済み", dlg2._extra_widgets["reg_done"].text())
        self.assertNotIn("reg", dlg2._extra_widgets)

    def test_next_repeat_goes_to_machine_in_with_repeat_program(self):
        from PySide6 import QtWidgets
        from nd287_app.easy_flow import INDEX
        st = {"ok": False, "why": ""}
        dlg, host = self._dlg(st)
        modes = []
        host.easy_next_mode = lambda m: modes.append(m)
        b = [w for w in dlg.findChildren(QtWidgets.QPushButton) if w.accessibleName().startswith("次に傾斜再現性を測る")]
        self.assertEqual(len(b), 1)
        entered = []
        dlg._enter = lambda i: entered.append(i)
        dlg._unsaved = lambda: False
        b[0].click()
        self.assertEqual(modes, ["傾斜再現性"])
        self.assertEqual(entered, [INDEX["machine_in"]])
        self.assertEqual(dlg.ctx["choice_pref"], "repeat")
        self.assertTrue(dlg.ctx["other_preset"]["measure_tilt"])

    def test_next_other_axis_button_passes_the_axis(self):
        """「次に傾斜を測る」を押すと、傾斜を測る（押したときの checked=False が軸に入っていた）。"""
        from PySide6 import QtWidgets
        from test_easy_mode import FakeHost, FakePoller, S
        from nd287_app import easy_mode
        from nd287_app.easy_flow import INDEX
        host = FakeHost()
        dlg = easy_mode.EasyModeDialog(host, FakePoller(S(aut=0, emergency=0)))
        self.addCleanup(dlg.close)
        dlg._start_flow("measure")
        dlg._other_axis_kind = lambda: "傾斜"
        dlg._enter(INDEX["finish"])
        b = [w for w in dlg.findChildren(QtWidgets.QPushButton) if w.accessibleName().startswith("次に傾斜を測る")]
        dlg._enter = lambda i: None
        dlg._unsaved = lambda: False
        b[0].click()
        self.assertTrue(dlg.ctx["other_preset"]["measure_tilt"])


class TestConnectOneAxis(PanelBase):
    """2軸の製品: 今回つなぐのは測る軸だけ（初め）。号機は1軸で絞り、一覧の上に前提を出す（2026-12-12 利用者）。"""

    def test_one_axis_by_default_and_both_on_request(self):
        p = self.panel()
        p.start()
        p.e_seiban.setText("50014984")
        p._search()
        one = p.products[0]
        two = [dict(one, kind="傾斜", cap="40A"), dict(one, kind="回転", cap="40A")]
        p._set_products(two)
        p._render()
        p.measure_btns[True].click()
        self.assertEqual([x["kind"] for x in p.products], ["傾斜"])
        self.assertTrue(p.two_axis())
        self.assertIn("傾斜だけ（40A×1軸）", p.connect_line())
        p.connect_btns[True].click()
        self.assertEqual([x["kind"] for x in p.products], ["傾斜", "回転"])
        self.assertIn("両方", p.connect_line())
        self.assertEqual(p.result()["kinds"], ["傾斜", "回転"])


class TestCondFlowFromProductPage(PanelBase):
    """型式が空で始めた流れでも、登録が無ければ「測り方を確かめる」頁（登録する／今回だけ）へ（2026-12-12 決まり）。"""

    def _labs(self, p):
        return [p.extra.itemAt(i).widget() for i in range(p.extra.count()) if p.extra.itemAt(i).widget() is not None]

    def test_product_page_sends_to_the_same_page(self):
        went = []
        p = self.panel(cond_flow=lambda q, t: went.append((q, t)), cond_once_fn=lambda: False)
        p.start()
        p.e_seiban.setText("50014984")
        p._search()
        p._masters = lambda: {}
        p._render()
        p._go("kind")
        btn = next(w for w in self._labs(p) if type(w).__name__ == "QPushButton" and w.text().startswith("測り方を決める"))
        btn.click()
        self.assertEqual(went[0][0], "50014984")

    def test_once_chosen_is_not_asked_again(self):
        p = self.panel(cond_flow=lambda q, t: None, cond_once_fn=lambda: True)
        p.start()
        p.e_seiban.setText("50014984")
        p._search()
        p._masters = lambda: {}
        p._render()
        p._go("kind")
        texts = [w.text() for w in self._labs(p) if hasattr(w, "text")]
        self.assertTrue(any("今回だけ、手で入れた値で測ります" in t for t in texts), texts)
        self.assertFalse(any(t.startswith("測り方を決める") for t in texts))

    def test_dialog_goes_to_cond_check_and_back_with_preset(self):
        from test_easy_mode import FakeHost, FakePoller, S
        from nd287_app import easy_mode
        from nd287_app.easy_flow import INDEX
        from PySide6 import QtCore
        dlg = easy_mode.EasyModeDialog(FakeHost(), FakePoller(S(aut=0, emergency=0)))
        self.addCleanup(dlg.close)
        dlg._start_flow("measure")
        entered = []
        dlg._enter = lambda i: entered.append(i)
        dlg._cond_from_panel("50015213", True)
        QtCore.QCoreApplication.processEvents()
        self.assertEqual(entered[-1], INDEX["cond_check"])
        self.assertEqual(dlg.ctx["other_preset"], {"query": "50015213", "measure_tilt": True})


class TestBackFromConditions(PanelBase):
    """「測り方を決める」からもどったら、伝票番号と「何で回すか」の頁をもう一度通らせない（2026-12-18）。"""

    def test_lands_past_the_answered_pages(self):
        p = self.panel(preset={"query": "50014984", "measure_tilt": True, "how": "unit"}, from_cond=True)
        p.start()
        self.assertNotIn(p.page, ("order", "how"))


class TestPatternWalkFixes(PanelBase):
    """2026-12-12 全場面を本物の画面で通して見つけた所。"""

    def test_once_builds_program_from_screen_values(self):
        seen = []
        p = self.panel(cond_once_fn=lambda: True, once_masters=lambda base: seen.append(1) or dict(base, user_rotary={"X": {}}))
        m = p._masters()
        self.assertEqual(seen, [1])
        self.assertIn("user_rotary", m)

    def test_not_once_uses_registration(self):
        p = self.panel(cond_once_fn=lambda: False, once_masters=lambda base: 1 / 0)
        self.assertIsInstance(p._masters(), dict)

    def test_connect_failure_has_other_ways(self):
        from PySide6 import QtWidgets
        went = []
        from tests.test_easy_machine_in import TestPanel
        p = self.panel(skip_machine=lambda: went.append("skip"))
        TestPanel.to_connect(self, p, "23")
        p.rd = {"ok": False, "error": "機械が見つかりません"}
        p._rd_unit = p.unit
        p._render()
        texts = [b.text() for b in p.findChildren(QtWidgets.QPushButton) if b.isVisibleTo(p)]
        self.assertIn("号機を選び直す", texts)
        self.assertIn("機械に入れずに進む（もう入っている）", texts)

    def test_once_default_kind_follows_main_mode(self):
        from test_easy_mode import FakeHost, FakePoller, S
        from nd287_app import easy_mode
        host = FakeHost()
        host.current_mode = lambda: "回転分割"
        dlg = easy_mode.EasyModeDialog(host, FakePoller(S(aut=0, emergency=0)))
        self.addCleanup(dlg.close)
        self.assertEqual(dlg._default_cond_kind(), "division")
        host.current_mode = lambda: "傾斜再現性"
        self.assertEqual(dlg._default_cond_kind(), "repeat")


class TestPatternWalkFixes2(PanelBase):
    def test_new_kata_search_drops_old_product(self):
        p = self.panel()
        p.start()
        p.e_seiban.setText("50014984")
        p._search()
        self.assertTrue(p.products)
        p.e_kata.setText("ZZZ-99")
        p.planner.search_model = lambda q, cancel=None, progress=None: {"groups": []}
        p._kata_search()
        self.assertEqual(p.products, [])
        self.assertFalse(p.b_main.isEnabled())

    def test_no_data_comes_back_to_the_same_place(self):
        went = []
        p = self.panel(cond_flow=lambda q, t: went.append(q), cond_once_fn=lambda: False)
        p.start()
        p.kata_query = "ZZZ-99"
        p._no_data_go(True)
        p._cond_flow_go()
        self.assertEqual(went, [{"no_data": True, "model": "ZZZ-99"}])
        p2 = self.panel(preset={"no_data": True, "model": "ZZZ-99"})
        p2.start()
        self.assertTrue(p2._no_data)
        self.assertEqual(p2.products[0]["kind"], "傾斜")


class TestPatternWalkFixes3(PanelBase):
    def test_connect_failure_art_says_failed(self):
        from nd287_app import easy_art
        self.assertIn("つながりませんでした", easy_art.plug(False, failed=True))
        self.assertIn("機械を読んでいます", easy_art.plug(False))

    def test_seiban_search_drops_old_kata_result(self):
        p = self.panel()
        p.start()
        p.kata_res = {"groups": []}
        p.e_seiban.setText("50014984")
        p._search()
        self.assertIsNone(p.kata_res)


class TestSkipKeepsChoice(unittest.TestCase):
    def test_keep_wiz_choice_sets_tilt_mode(self):
        from nd287_app.easy_mode import EasyModeDialog

        class Combo:
            def __init__(s):
                s.t = "回転分割"

            def setCurrentText(s, t):
                s.t = t

        class Edit:
            def __init__(s, t):
                s.t = t

            def text(s):
                return s.t

            def setText(s, t):
                s.t = t

        class Host:
            mode_combo = Combo()
            e_model = Edit("")

            reloaded = 0

            def current_mode(s):
                return s.mode_combo.t

            def on_model_entered(s):
                Host.reloaded += 1

        d = EasyModeDialog.__new__(EasyModeDialog)
        d.host = Host()
        d.ctx = {}
        d._keep_wiz_choice({"model": "TWA-200", "measure_kind": "傾斜", "kinds": ["傾斜", "回転"], "query": "50015213"})
        self.assertEqual(d.host.mode_combo.t, "傾斜分割")
        self.assertEqual(d.host.e_model.t, "TWA-200")
        self.assertEqual(d.ctx["two_axis_done"], ["傾斜"])
        self.assertEqual(Host.reloaded, 1)          # 傾斜に変えたら、傾斜の登録を読み直す


class TestDetectorDecidesKind(PanelBase):
    """フルクロの製品は、位置を読む検出器で選んだ方（製品どおり＝フルクロ／セミクロにする＝セミ）を測り方に出す（2026-12-12）。"""

    def _panel(self):
        st = {"kind": {False: "セミ・モーター", True: ""}}
        sets = []

        def kind_fn(tilt=None):
            return st["kind"].get(bool(tilt), ""), ""

        def set_kind(k, tilt=None):
            sets.append((k, tilt))
            st["kind"][bool(tilt)] = k

        p = self.panel(kind_fn=kind_fn, set_kind=set_kind)
        p.start()
        p.e_seiban.setText("50014984")
        p._search()
        p.semi_opts = [{"kind": p.products[0]["kind"], "full": True, "stop": "", "basis": ""}]
        p.semi = [False]
        return p, sets

    def test_product_as_is_means_full(self):
        p, sets = self._panel()
        tilt = p.products[0]["kind"] == "傾斜"
        p._forced_kind = {}
        cs = p._cond_state()
        self.assertEqual(cs["detector"], "full")
        self.assertIn(("フル・スケール付き", tilt), sets)
        self.assertNotIn("セミ・モーター", cs["kinds"])

    def test_semi_choice_means_semi(self):
        p, sets = self._panel()
        p.semi = [True]
        p._forced_kind = {}
        cs = p._cond_state()
        self.assertEqual(cs["detector"], "semi")
        self.assertNotIn("フル・スケール付き", cs["kinds"])


class TestChosenKindUnregistered(unittest.TestCase):
    def test_axis_with_unregistered_choice_is_treated_as_no_registration(self):
        from nd287_app.easy_mode import EasyModeDialog
        d = EasyModeDialog.__new__(EasyModeDialog)
        d._kind_axes = lambda: [{"axis": "rotary", "label": "回転",
                                 "state": {"kinds": ["セミ・モーター", "セミ・駆動装置"], "chosen": "フル・スケール付き"}},
                                {"axis": "tilt", "label": "傾斜",
                                 "state": {"kinds": ["セミ・モーター"], "chosen": "セミ・モーター"}}]
        self.assertEqual([a["axis"] for a in d._kind_axes_eff()], ["tilt"])


class TestDriveUnitSkipsMachineSteps(unittest.TestCase):
    def test_drive_skips_panel_steps(self):
        from nd287_app import easy_flow as F
        for sid in ("axis_on", "prog_select", "override", "dial_mem", "jog_origin"):
            self.assertFalse(F.needed(sid, F.OFFLINE, {"drive_unit": True, "skip_machine": True}), sid)


class TestNextNeedsKind(PanelBase):
    """種類（モーター／駆動装置／フルクロ）を選ぶまで「次へ」は押せない（2026-12-12 洗い出し B12）。"""

    def test_next_waits_for_kind(self):
        st = {False: "", True: ""}

        def kind_fn(tilt=None):
            return st.get(bool(tilt), ""), ""

        def set_kind(k, tilt=None):
            st[bool(tilt)] = k

        p = self.panel(kind_fn=kind_fn, set_kind=set_kind)
        p.env["chosen_kind_fn"] = lambda tilt=None: st.get(bool(tilt), "")
        p.start()
        p.e_seiban.setText("50014984")
        p._search()
        p.semi_opts = [{"kind": p.products[0]["kind"], "full": True, "stop": "", "basis": ""}]
        p.semi = [True]                                 # セミクロにする → セミの種類から選ぶ
        p._forced_kind = {}
        p._render()
        p._go("kind")
        if p._cond_state().get("chosen"):
            self.skipTest("登録が1つで自動で選ばれた")
        self.assertTrue(p._kind_missing())
        self.assertFalse(p.b_main.isEnabled())
        p._cond_pick_kind("セミ・駆動装置")
        self.assertFalse(p._kind_missing())
        self.assertTrue(p.b_main.isEnabled())


class TestDataFolderNotSeen(PanelBase):
    """製品データの置き場所が見えないとき、「見つかりません」と言わない（洗い出し A3）。"""

    def test_folder_not_seen(self):
        p = self.panel()
        p.start()
        p.planner.other_systems = []
        p.planner.data_folder_seen = lambda: False
        p._set_products([])
        self.assertIn("見えません", p.lbl_msg.text())
        p.planner.data_folder_seen = lambda: True
        p._set_products([])
        self.assertIn("見つかりません", p.lbl_msg.text())


class TestRewriteOnlyMismatch(PanelBase):
    """読み戻しで違った所だけを書き直す道（洗い出し D10）。"""

    def test_rewrite_only(self):
        p = self.panel()
        p.start()
        p.job = {"items": [{"no": 1815, "value": 1}, {"no": 2084, "value": 2}], "host": "x", "port": 8193}
        p._go = lambda page: setattr(p, "_went", page)
        p._rewrite_only([2084])
        self.assertEqual([it["no"] for it in p.job["items"]], [2084])
        self.assertEqual(p._went, "write")
        self.assertIsNone(p._checked)


class TestProgCustomize(PanelBase):
    """プログラムを送る頁の「カスタマイズ」（2026-12-12 利用者）。"""

    def test_dialog_marks_diff_from_registration(self):
        from nd287_app.easy_machine_in_ui import ProgCustomizeDialog
        d = ProgCustomizeDialog(None, False, {"wheel": 10.0, "worm": 0.5, "range": 5.0, "start": 0.0},
                                {"wheel_pitch": 10.0, "worm_pitch": 0.5, "worm_range": 5.0, "worm_start": 0.0},
                                {"fanuc_preswing": 10.0}, True, True)
        self.assertEqual(d.diff_names(), [])
        d._cond_sp["wheel"].setValue(5.0)
        self.assertEqual(len(d.diff_names()), 1)
        self.assertIn("登録 10 と違う", d._marks["wheel"].text())
        vals, prog, m00, reg = d.values()
        self.assertEqual(vals["wheel"], 5.0)
        self.assertTrue(m00)
        self.assertFalse(reg)

    def test_customize_applies_values_and_once(self):
        from nd287_app import easy_machine_in_ui as UI
        got, once = {}, []
        p = self.panel()
        p.env.update(cond_get=lambda: {"wheel": 10.0, "worm": 0.5, "range": 5.0, "start": 0.0},
                     cond_set=lambda k, v: got.__setitem__(k, v), set_cond_once=lambda: once.append(1))
        p.start()
        p.e_seiban.setText("50014984")
        p._search()

        class FakeDlg:
            def __init__(self, *a, **k):
                pass
            def exec(self):
                return UI.QtWidgets.QDialog.Accepted
            def values(self):
                return {"wheel": 5.0}, {"fanuc_dwell_sec": 3.0}, False, False
            def diff_names(self):
                return ["何度ごとに測るか（°） 10→5"]
            def prog_names(self):
                return []
        old = UI.ProgCustomizeDialog
        UI.ProgCustomizeDialog = FakeDlg
        try:
            p._prog_customize()
        finally:
            UI.ProgCustomizeDialog = old
        self.assertEqual(got, {"wheel": 5.0})
        self.assertEqual(once, [1])
        self.assertEqual(p._prog_custom["fanuc_dwell_sec"], 3.0)
        self.assertFalse(p._prog_custom["fanuc_counter_reset"])
        self.assertTrue(any("登録と違います" in l for l in p._prog_custom_lines()))


class TestPanelSyncsHostTilt(PanelBase):
    """製品の頁で傾斜を選んだら、主画面の測り方も傾斜にする（測る中身が回転のまま出ていた。2026-12-13 写真）。"""

    def test_measure_pick_calls_set_mode_tilt(self):
        got = []
        p = self.panel()
        p.env["set_mode_tilt"] = got.append
        p._measure_pick(True)
        self.assertEqual(got[-1], True)
        p._measure_pick(False)
        self.assertEqual(got[-1], False)


class TestPhotoReview11(unittest.TestCase):
    """写真の見直し 11章（2026-12-13）: 帯・極小ウォーム・カスタマイズの点数。"""

    def test_band_mode_wait_and_machine_note(self):
        from nd287_app import easy_live
        ch = easy_live.status_chips({"mode": "回転分割", "mode_wait": True}, {"online": True}, {"machine_note": "練習用（つなぎません）"})
        d = {h: v for h, v, _t in ch}
        self.assertEqual(d["測り方"], "まだ決まっていません")
        self.assertEqual(d["機械"], "練習用（つなぎません）")
        ch = easy_live.status_chips({"mode": "回転分割"}, {"online": True}, {})
        self.assertEqual({h: v for h, v, _t in ch}["測り方"], "回転分割")

    def test_tiny_worm_in_seconds(self):
        from nd287_app import masters
        s = masters.worm_text(0, 0.0194, 0.0019, 11)
        for part in ("70″", "6.8″", "11点", "過去の測定どおり"):
            self.assertIn(part, s)
        self.assertEqual(masters.worm_text(0, 0.7, 0.07), "ウォーム: 0° から 0.7° の範囲を、0.07° ごと")

    def test_customize_dialog_shows_total(self):
        from PySide6 import QtWidgets
        _a = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])  # noqa: F841
        from nd287_app.easy_machine_in_ui import ProgCustomizeDialog
        d = ProgCustomizeDialog(None, False, {"wheel": 12.0, "worm": 0.6, "range": 12.0, "start": 0.0}, {},
                                {"fanuc_preswing": 10.0, "fanuc_swing_dwell_sec": 1.0, "fanuc_dwell_sec": 1.0, "fanuc_reset_swing": 10.0},
                                True, False, count_fn=lambda v: int(360 / v["wheel"]) + 1)
        self.assertIn("31", d.lbl_count.text())
        d._cond_sp["wheel"].setValue(6.0)
        self.assertIn("61", d.lbl_count.text())


class TestPrepAfterUnit(PanelBase):
    """準備の仕方（パラメータ・プログラムを自動か手か）は、号機を選んだあとに号機の頁で聞く（11章 E5）。"""

    def make(self, params="auto", prog="auto"):
        self.prep = {"params": params, "prog": prog}
        self.manual_calls = []
        return self.panel(prep=lambda: (self.prep["params"], self.prep["prog"]),
                          set_prep=lambda k, v: self.prep.__setitem__(k, v),
                          params_manual=lambda: self.manual_calls.append(1))

    def test_unit_page_asks_prep_after_the_unit(self):
        p = self.make()
        self.to_unit(p)
        self.pick(p, "23")
        from PySide6 import QtWidgets
        for _ in range(5):
            QtWidgets.QApplication.processEvents()
        self.assertIn(("params", "auto"), p.prep_btns)
        self.assertTrue(p.prep_btns[("params", "auto")].isChecked())
        p.prep_btns[("params", "manual")].click()
        self.assertEqual(self.prep["params"], "manual")

    def test_both_manual_leaves_without_connecting(self):
        p = self.make("manual", "manual")
        self.to_unit(p)
        self.pick(p, "23")
        p._main()
        self.assertEqual(self.manual_calls, [1])
        self.assertEqual(p.page, "unit")

    def test_params_manual_skips_writing(self):
        p = self.make("manual", "auto")
        self.connected(p)
        p._main()
        if p.page == "decide":
            self.choose_undecided(p)
            p._main()
        self.assertTrue(p.params_skipped)
        self.assertEqual(p.page, "prog")

    def test_prog_manual_finishes_instead_of_sending(self):
        p = self.make("auto", "manual")
        done = []
        p.finished.connect(lambda *_a: done.append(1))
        p._enter_prog()
        self.assertEqual(done, [1])
        self.assertFalse(p.prog_sent)
