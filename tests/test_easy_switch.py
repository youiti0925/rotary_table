# -*- coding: utf-8 -*-
"""フル⇔セミの切替を1本の流れにする（easy_switch / easy_switch_ui）。偽物の機械につなぐ（実機には触らない）。"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nd287_app import easy_machine_in as M                      # noqa: E402
from nd287_app import easy_switch as ES                         # noqa: E402
from nd287_app import focas_ops as O                            # noqa: E402
from test_easy_semi import SemiBase, full_product               # noqa: E402

# 偽物の機械に無いパラメータ（番号: (型コード, フルの機械の今の値)）。A3（Z軸）に入れる
# 2000 の #1（DGPR）は、ふだんの機械では 1（0 はサーボの初期化の途中。残りは書けない）
EXTRA = {1820: (6, "2"), 2000: (4, "00000010"), 2018: (4, "00000000"), 2023: (6, "0"), 2024: (6, "0"),
         2084: (6, "0"), 2085: (6, "0"), 2209: (4, "00000000")}


def setUpModule():
    O.set_estop_mode("released_only")


def tearDownModule():
    O.set_estop_mode("estop_only")


class SwitchBase(SemiBase):
    def setUp(self):
        super().setUp()
        m = self.lib.m
        lines = m.param_dat.decode("latin-1").split("\n")
        have = {int(x[1:x.index("Q")]) for x in lines if x.startswith("N") and "Q" in x}
        end = max(i for i, x in enumerate(lines) if x.strip() == "%")
        for no, (ty, v) in EXTRA.items():
            if no in have:
                continue
            m.types[no] = ty
            for k in range(1, 13):
                m.params[(no, f"A{k}")] = v
            lines.insert(end, f"N{no:05d}Q1" + "".join(f"A{k}P{v}" for k in range(1, 13)) + " ")
            end += 1
        m.param_dat = "\n".join(lines).encode("latin-1")

from PySide6 import QtWidgets

DS300_Z = (300, 10, 3, "APC ALARM: NEED REF RETURN")        # Z軸（3軸目）の DS0300
FULL = {1815: "00100010", 1821: "45000", 2000: "00010010", 2024: "69", 2084: "9", 2085: "25", 2209: "01000000"}
SEMI = {1815: "00100000", 1821: "2000", 2000: "00000010", 2024: "12500", 2084: "1", 2085: "500", 2209: "00000000"}


class PanelFlow(SwitchBase):
    def setUp(self):
        super().setUp()
        self.settings["prog_log_csv"] = str(self.work / "proglog.csv")     # アプリの場所に記録を作らない

    def machine(self, no):
        return self.lib.m.params[(no, "A3")]

    def now7(self):
        return {no: self.machine(no) for no in FULL}

    def writes(self):
        return self.lib.calls.count("cnc_wrparam")

    def records(self, to="semi"):
        return ES.find(ES.root_of(self.settings, self.work / "控え"), "RTV-510,WA", to)

    def record(self):
        files = list((self.work / "控え" / ES.FOLDER).glob("*.json"))
        self.assertEqual(len(files), 1)
        return ES.load(files[0])

    def write_and_read(self, p, ds0300=False):
        """書く頁: 書き試し → 書く → 読み戻し。"""
        self.assertEqual(p.page, "write", p._sw_error)
        p._do_trial()
        self.assertTrue(p.trial_ok, p._outcome)
        if ds0300:                                                 # 実機: 1815 の #1 を変えると DS0300 が出る
            self.lib.sc["write_alarms"] = {1815: [list(DS300_Z)]}
        p._do_write()
        self.lib.sc.pop("write_alarms", None)
        self.assertEqual(p.page, "power", p._outcome)
        p._main()
        self.assertTrue(p._checked["all_ok"], p._checked)

    def first_full(self, **extra):
        """今までの道でフルの製品を書いて、読み戻す（ここで、セミの値が用意される）。"""
        p = self.panel(**extra)
        self.to_decide(p, choose=False)
        p._main()
        self.write_and_read(p)
        self.assertEqual(self.now7(), FULL)
        return p

    def panel(self, **extra):
        p = super().panel(**extra)
        self.asked = []
        p._sw_ask = lambda text: self.asked.append(text) or True
        return p

    def kept_full_to_semi(self):
        """フル→セミに切り替えて「決め直さない」で進んだ状態（DS0300 は出たまま）。"""
        self.first_full()
        p = self.switch_panel("semi")
        p._main()
        self.write_and_read(p, ds0300=True)
        p._main()
        self.assertTrue(self.record()["ds0300_own"])
        self.assertTrue(self.record()["ds0300_print"])

    def assert_back_is_stopped(self, word):
        w = self.writes()
        q = self.switch_panel("full")
        q._main()
        self.assertEqual(q.page, "switch")
        self.assertIn(word, q._sw_error)
        self.assertEqual(self.writes(), w)

    def test_same_alarm_is_own_after_the_person_confirms(self):
        self.kept_full_to_semi()
        q = self.switch_panel("full")
        q._main()
        self.assertEqual(q.page, "write", q._sw_error)
        self.assertEqual(len(self.asked), 1)

    def test_same_axis_from_another_cause_is_not_own(self):
        self.kept_full_to_semi()
        self.lib.m.alarms = [(300, 10, 3, "APC ALARM: ANOTHER CAUSE")]
        self.assert_back_is_stopped("別のアラーム")

    def test_same_alarm_but_the_person_says_no(self):
        self.kept_full_to_semi()
        real = type(self).panel

        def no(**extra):
            p = real(self, **extra)
            p._sw_ask = lambda text: False
            return p
        self.panel = no
        self.assert_back_is_stopped("別のアラーム")

    def test_another_axis_joining_is_not_own(self):
        self.kept_full_to_semi()
        self.lib.m.alarms = [DS300_Z, (300, 10, 1, "APC ALARM: NEED REF RETURN")]
        self.assert_back_is_stopped("別のアラーム")

    def test_no_record_of_the_alarm_cannot_be_confirmed(self):
        self.kept_full_to_semi()
        path = next((self.work / "控え" / ES.FOLDER).glob("*.json"))
        ES.save(path, dict(ES.load(path), ds0300_print=[]))
        self.assert_back_is_stopped("確かめられません")

    def switch_panel(self, to="semi", **extra):
        paths = self.records(to)
        self.assertTrue(paths, f"{to} の用意がありません")
        p = self.panel(switch={"to": to, "paths": paths}, **extra)
        p.start()
        self.assertEqual(p.page, "switch")
        return p


class TestSwitchFlow(PanelFlow):
    def test_prepared_after_the_full_write(self):
        p = self.first_full()
        rec = self.record()
        self.assertEqual({int(k): v for k, v in rec["values"]["semi"].items()}, SEMI)
        self.assertEqual({int(k): v for k, v in rec["values"]["full"].items()}, FULL)
        self.assertEqual(rec["review"], [2000])
        self.assertIn("切り替え", p._sw_ready_note)

    def test_round_trip_restores_the_seven_values_and_keeps_the_origin(self):
        self.first_full()
        writes0 = self.writes()
        p = self.switch_panel("semi")
        self.assertEqual(self.writes(), writes0)                       # 切替の頁では何も書かない
        self.assertIn("要確認", self.texts(p))
        p._main()
        self.assertEqual(self.writes(), writes0)                       # 控えを取っても、［書く］までは書かない
        self.write_and_read(p, ds0300=True)
        self.assertEqual(self.now7(), SEMI)
        self.assertIn("決め直さないで進む", p.b_main.text())
        self.assertIn("DS0300", self.texts(p))
        p._main()                                                      # 決め直さない（既定）
        self.assertEqual(p.page, "prog")
        rec = self.record()
        self.assertEqual((rec["stage"], rec["write_state"], rec["origin"], rec["ds0300_own"]), ("semi", "done", "keep", True))
        out = p.result()
        self.assertEqual((out["switch_to"], out["switch_done"], out["semi_written"], out["ref_needed"], out["motor_temp"]),
                         ("semi", True, True, False, True))
        self.assertNotIn("DS0300", str(self.settings.get("alarm_ignore") or {}))     # 本物の設定は汚さない

        # セミ → フル（DS0300 は出たまま。自分の切替の記録があるので通る）
        q = self.switch_panel("full")
        q._main()
        self.write_and_read(q)
        self.assertEqual(self.now7(), FULL)
        self.assertFalse(q.result()["semi_written"])
        self.assertEqual(self.record()["stage"], "full")

    def test_redo_the_origin_waits_until_ds0300_is_gone(self):
        self.first_full()
        p = self.switch_panel()
        p._main()
        self.write_and_read(p, ds0300=True)
        p._sw_origin_redo()
        self.assertIn("原点復帰", self.texts(p))
        p._sw_origin_check()
        self.assertEqual(p.page, "power")                               # まだ DS0300
        self.lib.m.alarms = []
        p._sw_origin_check()
        self.assertEqual(p.page, "prog")
        rec = self.record()
        self.assertEqual((rec["origin"], rec["ds0300_own"]), ("redo", False))

    def test_keep_is_refused_when_another_axis_has_ds0300(self):
        """2: 読み戻しの道（もう切替後）でも、別の軸の DS0300 は無視にしない。"""
        self.first_full()
        for no, v in SEMI.items():
            self.lib.m.set_param(no, "A3", v)
        self.lib.m.alarms = [(300, 10, 1, "APC ALARM: NEED REF RETURN")]      # X軸
        p = self.switch_panel()
        p._main()
        self.assertEqual(p.page, "power")
        p._main()
        self.assertTrue(p._checked["all_ok"])
        self.assertFalse(p.b_main.isEnabled())
        p._main()
        self.assertEqual(p.page, "power")
        self.assertFalse(p._sw_ds0300)
        self.assertIs(p._msettings(), p.settings)

    def test_keep_is_refused_for_ds0300_after_writing_when_another_axis_joins(self):
        self.first_full()
        p = self.switch_panel()
        p._main()
        p._do_trial()
        self.lib.sc["write_alarms"] = {1815: [list(DS300_Z), [300, 10, 1, "APC ALARM: NEED REF RETURN"]]}
        p._do_write()
        self.assertEqual(p.page, "power", p._outcome)
        p._main()
        p._main()
        self.assertEqual(p.page, "power")
        self.assertFalse(self.record()["ds0300_own"])

    def test_own_flag_is_dropped_once_no_ds0300_is_read(self):
        """3: アラームを読んで DS0300 が無ければ、印を下ろす（次の伝票の用意へ持ち越さない）。"""
        self.first_full()
        path = Path(self.records()[0])
        ES.save(path, dict(ES.load(path), ds0300_own=True))
        self.first_full_again = self.panel()
        self.first_full_again._sw_note_alarms(ES.load(path)["cnc_id"], None)       # 読めなかった: そのまま
        self.assertTrue(ES.load(path)["ds0300_own"])
        self.first_full_again._sw_note_alarms(ES.load(path)["cnc_id"], [{"code": "DS0300", "axis": 3}])
        self.assertTrue(ES.load(path)["ds0300_own"])
        p = self.panel()                                                        # ふつうの道で機械を読む
        self.to_decide(p, choose=False)
        self.assertFalse(ES.load(path)["ds0300_own"])

    def test_full_values_from_previous_product_are_not_prepared(self):
        """1: セミを先に書くとき、前の製品のフルの値が機械に残っていても、それを用意しない。"""
        prev = dict(FULL)
        prev.update({1821: "36000", 2024: "55", 2084: "7", 2085: "13"})
        for no, v in prev.items():
            self.lib.m.set_param(no, "A3", v)
        p = self.panel()
        self.to_decide(p)
        p._main()
        self.write_and_read(p)
        self.assertEqual(self.records("full"), [])
        self.assertEqual(list((self.work / "控え" / ES.FOLDER).glob("*.json")), [])
        for text in ("食い違います", "N01821", "36000", "45000"):
            self.assertIn(text, self.texts(p))

    def test_full_values_come_from_the_product_when_there_is_no_full_backup(self):
        for no, v in SEMI.items():                                    # 機械は前からセミ: フルの控えが無い
            self.lib.m.set_param(no, "A3", v)
        p = self.panel()
        self.to_decide(p)
        p._main()
        self.write_and_read(p)
        rec = self.record()
        for no, v in rec["values"]["full"].items():
            self.assertEqual(v, FULL[int(no)], no)
        self.assertEqual(rec["full_backup"], "")

    def test_ds0300_of_another_axis_is_not_own(self):
        al = [{"code": "DS0300", "axis": 3}, {"code": "DS0300", "axis": 1}]
        rec = {"cnc_id": "a", "ds0300_own": True, "ds0300_print": ES.ds0300_print(al[:1])}
        self.assertFalse(ES.ds0300_is_own(rec, "a", al, 3))
        self.assertTrue(ES.ds0300_is_own(rec, "a", al[:1], 3))
        self.assertFalse(ES.ds0300_is_own(rec, "b", al[:1], 3))

    def test_bot_restart_only_after_yes_then_reads_back(self):
        from unittest import mock
        from nd287_app import experiment_ops
        self.first_full()
        p = self.switch_panel()
        p._main()
        p._do_trial()
        p._do_write()
        self.assertEqual(p.page, "power", p._outcome)
        self.assertNotIn("ボットで電源を入れ直す", [b.text() for b in p.findChildren(QtWidgets.QPushButton)])
        calls = []

        def fake(settings, factory, press=None):
            client = factory()                       # 同じ CNC ID の機械につながること
            client.close()
            calls.append(settings["focas_host"])
            return True, ["OK アラームはありません"], []

        with mock.patch.object(experiment_ops, "restart_check", fake):
            p._sw_ask = lambda text: False
            p._sw_restart()
            self.assertEqual((calls, p._checked), ([], None))       # いいえ: 何も押さない
            p._sw_ask = lambda text: True
            p._sw_restart()
        self.assertEqual(calls, [p.job["host"]])
        self.assertTrue(p._checked["all_ok"], p._checked)

    def test_bot_restart_button_needs_both_bots(self):
        self.first_full()
        self.settings["switchbot_roles"] = {"cnc_on": {"mac": "AA:BB:CC:DD:EE:01"}, "cnc_off": {"mac": "AA:BB:CC:DD:EE:02"}}
        p = self.switch_panel()
        p._main()
        p._do_trial()
        p._do_write()
        self.assertIn("ボットで電源を入れ直す", [b.text() for b in p.findChildren(QtWidgets.QPushButton)])

    def test_record_without_own_ds0300_is_stopped_as_before(self):
        self.first_full()
        self.lib.m.alarms = [DS300_Z]                                  # この切替で出たのではない DS0300
        w = self.writes()
        p = self.switch_panel()
        p._main()
        self.assertEqual(p.page, "switch")
        self.assertIn("DS0300", p._sw_error)
        self.assertEqual(self.writes(), w)

    def test_apc_bit_zeroed_by_hand_is_accepted_and_shown(self):
        """原点を決め直さない道で、人が 1815 の #5（APC）を 0 にした機械でも、切替は止まらない（2026-12-25 27号機 No.315）。"""
        self.first_full()
        self.lib.m.set_param(1815, "A3", "00000010")                   # フルの値 00100010 から #5 だけ 0
        w = self.writes()
        p = self.switch_panel()
        p._main()
        self.assertEqual(p.page, "write", p._sw_error)
        self.assertEqual(self.writes(), w)
        self.assertIn("#5（APC）", p._sw_apc_note)
        self.assertIn("#5（APC）", self.texts(p))
        self.write_and_read(p, ds0300=True)
        self.assertEqual(self.now7(), SEMI)

    def test_other_bits_of_1815_still_stop(self):
        self.first_full()
        self.lib.m.set_param(1815, "A3", "00100110")                   # #2 も違う
        p = self.switch_panel()
        p._main()
        self.assertEqual(p.page, "switch")
        self.assertIn("N01815", p._sw_error)

    def test_changed_machine_value_writes_nothing(self):
        self.first_full()
        self.lib.m.set_param(2024, "A3", "70")
        w = self.writes()
        p = self.switch_panel()
        p._main()
        self.assertEqual(p.page, "switch")
        self.assertIn("N02024", p._sw_error)
        self.assertEqual(self.writes(), w)

    def test_without_emergency_stop_writes_nothing(self):
        self.first_full()
        w = self.writes()
        p = self.switch_panel()
        p._main()
        self.lib.m.status["emergency"] = 0
        p._do_trial()
        self.assertFalse(p.trial_ok)
        p._do_write()
        self.assertEqual(self.writes(), w)
        self.assertEqual(self.now7(), FULL)

    def test_incomplete_backup_writes_nothing(self):
        self.first_full()
        w = self.writes()
        p = self.switch_panel()
        self.lib.sc["force_rc"] = {"cnc_upstart4": 1}
        p._main()
        self.assertEqual(p.page, "switch")
        self.assertIn("控え", p._sw_error)
        self.assertEqual(self.writes(), w)

    def test_other_cnc_id_writes_nothing(self):
        self.first_full()
        w = self.writes()
        p = self.switch_panel()
        self.lib.m.cnc_id = [1, 2, 3, 4]
        p._main()
        self.assertEqual(p.page, "switch")
        self.assertIn("CNC ID", p._sw_error)
        self.assertEqual(self.writes(), w)

    def test_stopped_in_the_middle_then_resumed(self):
        self.first_full()
        p = self.switch_panel()
        p._main()
        p._do_trial()
        self.lib.sc["write_alarms"] = {1815: [list(DS300_Z)]}
        self.lib.sc["write_rc_at"] = {self.lib.write_n + 3: 5}         # 3件目の書込を機械が断る
        p._do_write()
        self.assertEqual(p._outcome["state"], "stopped")
        self.assertIn("控えを取り直して", self.texts(p))
        self.assertEqual(self.record()["write_state"], "stopped")
        self.assertEqual(self.machine(1815), SEMI[1815])
        self.assertEqual(self.machine(2209), FULL[2209])
        self.lib.sc.pop("write_rc_at")
        q = self.switch_panel()                                        # 開き直す
        q._main()
        self.assertTrue(q._sw_partial)
        self.assertNotIn(1815, [it["no"] for it in q.job["items"]])    # 残りだけ
        self.write_and_read(q)
        self.assertEqual(self.now7(), SEMI)

    def test_already_written_goes_to_read_back_without_writing(self):
        self.first_full()
        p = self.switch_panel()
        for no, v in SEMI.items():
            self.lib.m.set_param(no, "A3", v)
        w = self.writes()
        p._main()
        self.assertEqual(p.page, "power")
        p._main()
        self.assertTrue(p._checked["all_ok"])
        self.assertEqual(self.writes(), w)
        self.assertEqual(self.record()["stage"], "semi")

    def test_fallback_button_goes_to_the_normal_screens(self):
        self.first_full()
        p = self.switch_panel()
        p._sw_fallback()
        self.assertIsNone(p.switch)
        self.assertEqual(p.page, "order")
        self.assertIsNone(p.job)

    def test_broken_record_is_ignored(self):
        self.first_full()
        paths = self.records()
        Path(paths[0]).write_text("{こわれた", encoding="utf-8")
        self.assertEqual(self.records(), [])
        p = self.panel(switch={"to": "semi", "paths": paths})
        p.start()
        self.assertEqual(p.page, "order")
        self.assertIsNone(p.switch)

    def test_semi_product_has_no_shortcut(self):
        self.write_product(full_product(v1815="00100000"))
        p = self.panel()
        self.to_decide(p, choose=False)
        p._main()
        self.write_and_read(p)
        self.assertEqual(self.records(), [])
        self.assertEqual(p._sw_ready_note, "")

    def test_semi_written_first_prepares_full_from_the_full_backup(self):
        for no, v in FULL.items():
            self.lib.m.set_param(no, "A3", v)
        p = self.panel()
        self.to_decide(p)                                             # 「セミクロにする」
        p._main()
        self.write_and_read(p)
        rec = self.record()
        self.assertEqual(rec["stage"], "semi")
        self.assertTrue(rec["full_backup"])
        self.assertEqual(rec["values"]["full"]["1815"], FULL[1815])
        self.assertEqual(rec["values"]["full"]["2024"], FULL[2024])
        self.assertTrue(self.records("full"))

    def test_apz_is_never_written_as_one(self):
        rec = {"values": {"full": {"1815": "00110010"}, "semi": {"1815": "00110000"}}}
        self.assertEqual(ES.targets(rec, "semi")[1815]["to"], "00100000")
        self.assertEqual(ES.targets(rec, "full")[1815]["to"], "00100010")
        self.assertTrue(ES.same_but_apz("00110010", "00100010"))
        self.assertFalse(ES.same_but_apz("00110010", "00100000"))


class TestSwitchFlowRealBasic(TestSwitchFlow):
    """本物の27号機の BASIC（セミの値のまま）でも、フル→セミの切替の書く7件が出る・書いた後がセミの7件になる（2026-12-25）。"""
    locals().update({k: None for k in dir(TestSwitchFlow) if k.startswith("test_")})

    def setUp(self):
        super().setUp()
        for f in Path(self.settings["param_basic_dir"]).glob("F23BASIC*"):
            f.write_bytes((Path(__file__).resolve().parent / "fixtures" / "F27BASIC_real.PRM").read_bytes())

    test_prepared_after_the_full_write = TestSwitchFlow.test_prepared_after_the_full_write
    test_round_trip_restores_the_seven_values_and_keeps_the_origin = TestSwitchFlow.test_round_trip_restores_the_seven_values_and_keeps_the_origin


class TestCarto(PanelFlow):
    def carto(self, loop, tilt, axis=""):
        from nd287_app.carto_dialog import CartoRunDialog, program_for
        if not hasattr(self, "dlg"):
            self.dlg = CartoRunDialog(None, dict(self.settings), "RTV-510,WA", "1")
            self.addCleanup(self.dlg.deleteLater)
        return program_for(self.dlg, loop, tilt, axis)

    def test_prepared_carto_program_is_sent_and_stage_is_set(self):
        stages = []
        extra = {"carto_program": self.carto, "carto_stage": lambda loop, tilt: stages.append((loop, tilt))}
        self.first_full(**extra)
        rec_path = self.records()[0]
        rec = ES.load(rec_path)
        plan = ES.program_plan(rec_path, rec, "semi")
        self.assertIsNotNone(plan)
        number, data = self.carto("セミクロ", False, "Z")
        self.assertEqual(plan["programs"][0]["nc"], data)
        nums = [number, number + 1, number + 2]                      # プログラムを分ける形（ホイール・ウォーム・再現性で1本ずつ）
        self.assertEqual(plan["programs"][0]["numbers"], nums)
        p = self.switch_panel(**extra)
        p._main()
        self.write_and_read(p, ds0300=True)
        self.assertEqual(stages, [("セミクロ", False)])
        self.lib.m.status["emergency"] = 0
        p._main()
        self.assertEqual(p.page, "prog")
        self.assertIn("CARTO", self.texts(p))
        self.assertEqual(M.prog_numbers(p.prog_plan), nums)
        down = self.lib.calls.count("cnc_download4")
        self.assertEqual(down, 0)                                     # ［送る］の前は送らない
        p._main()
        self.assertTrue(p._prog_is_all_in(), (p._prog_error, p.prog_results))
        self.assertGreater(self.lib.calls.count("cnc_download4"), 0)
        self.assertNotIn("program_handoff", p.result())
        from nd287_app import sent_programs as SP                    # 送った番号は記録に残る（測定のあとに消す）
        self.assertEqual([r["number"] for r in SP.pending(self.settings)], nums)

    def test_changed_program_file_is_not_used(self):
        self.first_full(carto_program=self.carto)
        path = self.records()[0]
        rec = ES.load(path)
        (Path(path).parent / rec["programs"]["semi"]["file"]).write_bytes(b"%\nO1\n%\n")
        self.assertIsNone(ES.program_plan(path, rec, "semi"))

    def test_set_stage_only_selects(self):
        self.carto("フルクロ", False)
        self.dlg.set_stage("セミクロ", True)
        self.assertEqual((self.dlg.c_kind.currentText(), self.dlg.c_loop.currentText()), ("傾斜", "セミクロ"))


class TestRenzokuHook(PanelFlow):
    def mixin(self, **ctx):
        from nd287_app.easy_renzoku import RenzokuMixin
        from nd287_app import renzoku as RZ
        x = RenzokuMixin()
        x.host = type("H", (), {})()
        x.host.settings = dict(self.settings, focas_backup_dir=str(self.work / "控え"))
        x.host.e_model = type("E", (), {"text": lambda s: "RTV-510,WA"})()
        x.host.is_tilt = lambda: False
        stages = [{"stage": RZ.STAGE_FULL, "kind": "", "what": "", "ck": "division", "label": "フル"},
                  {"stage": RZ.STAGE_SEMI, "kind": "", "what": "", "ck": "division", "label": "セミ"}]
        x.rz = RZ.Run({"stages": stages}, "full", "full")
        x.ctx = dict(dict(unit="23", rz_seiban="50014984"), **ctx)
        return x

    def test_switch_is_offered_only_when_ready(self):
        x = self.mixin()
        self.assertIsNone(x._rz_switch(stage="semi"))                  # 用意が無い
        self.assertIn("機械を切り替えます", "".join(x._rz_finish_lines()[1]))
        self.first_full()
        x = self.mixin()
        self.assertEqual(x._rz_switch(stage="semi")["to"], "semi")
        self.assertIn("確認ボタンを押すだけ", "".join(x._rz_finish_lines()[1]))
        self.assertIsNone(x._rz_switch())                              # いまの工程は、機械と同じ（切り替えない）
        x.rz.advance()
        self.assertEqual(x._rz_switch()["to"], "semi")
        self.assertIsNone(self.mixin(connect_both=True)._rz_switch(stage="semi"))

    def test_only_the_measured_axis_and_the_current_order(self):
        """4: 2軸の製品で、測らない軸の記録・別の伝票の記録は拾わない。決められないときは自動で選ばない。"""
        self.first_full()
        rot = self.record()
        rot_path = Path(self.records()[0])
        tilt_path = rot_path.with_name(rot_path.stem[:-1] + "4.json")
        ES.save(tilt_path, dict(rot, kind="傾斜", axis="C", axis_no=4))          # 傾斜の軸の記録も置く
        x = self.mixin()
        self.assertEqual(x._rz_switch(stage="semi")["paths"], [str(rot_path)])
        x.host.is_tilt = lambda: True
        self.assertEqual(x._rz_switch(stage="semi")["paths"], [str(tilt_path)])
        self.assertIsNone(self.mixin(rz_seiban="50099999")._rz_switch(stage="semi"))   # 別の伝票
        self.assertIsNone(self.mixin(rz_seiban="")._rz_switch(stage="semi"))           # 伝票が分からない
        ES.save(tilt_path, dict(rot, axis="C", axis_no=4))                             # 回転の記録が2軸分: 決められない
        self.assertIsNone(self.mixin()._rz_switch(stage="semi"))
        self.assertEqual(self.mixin(axes=[("回転", "Z")])._rz_switch(stage="semi")["paths"], [str(rot_path)])


if __name__ == "__main__":
    unittest.main()
