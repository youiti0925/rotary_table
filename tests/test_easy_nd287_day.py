# -*- coding: utf-8 -*-
"""明日の形（RTV-223 に近い）: 製品 αiS8/4000（200V・80A・2020=285）、23号機の A軸（80A）には前のモーター（2020=288）。
はじめてモードで「社内の号機＋製品のモーター」→ 伝票番号 → 1回目（2020とDGPR）→ 電源 → 2回目（残り）→ 電源 → 測定プログラムを送る頁
→（表示器 ND287 で測る＝偽の表示器）測定・保存 →「もう片方」（セミクロの値）→ 電源 → 測定・保存。
偽物: 機械（23号機のくせ）・表示器。実機は未確認。通していない所: 操作盤の起動2回（機械の読みで自動で進む所）は、はじめてモードの外側の窓の役目で、この試験では動かしていない。
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import test_swap_whole as W                                              # noqa: E402
import test_rtv223_normal_day as R                                       # noqa: E402
from test_easy_switch import setUpModule, tearDownModule                 # noqa: E402,F401
from test_easy_semi import full_product                                  # noqa: E402
import test_easy_machine_in as EM                                       # noqa: E402
class TestPanel:                                                          # 号機を選ぶ部品だけ借りる。EM.TestPanel をそのまま置くと、その試験（と EM の後片付け）まで一緒に動き、終わりで落ちることがあった（12-24）
    pick = EM.TestPanel.pick

AX, AXN = "A", "A4"
FULL, SEMI = W.FULL, W.SEMI
FOLDER = "//CNC_MEM/USER/PATH1/"


class Day(W.Whole):
    locals().update({k: None for k in dir(W.Whole) if k.startswith("test_")})
    said_product = True
    measure_save = R.TestNormalProductMotor.measure_save
    shot = R.TestNormalProductMotor.shot

    def machine(self, no):
        return self.lib.m.params[(no, AXN)]

    def power_cycle(self, keep=()):
        super().power_cycle(keep)
        v = self.lib.m.params.get((2000, AXN))                          # 電源を入れ直すと、機械は DGPR（2000 の #1）を 1 に戻す
        if self.dgpr_back and v and len(v) == 8 and v[-2] == "0":
            self.lib.m.set_param(2000, AXN, v[:-2] + "1" + v[-1])

    dgpr_back = True

    def panel(self, **extra):
        extra.setdefault("model", W.MODEL)
        extra.setdefault("model_fn", lambda: "RTV-510")
        p = super().panel(**extra)
        p.factory = lambda s: self.day.machine
        return p

    def setUp(self):
        super().setUp()
        self.log = []
        self.lib.m.programs.pop(FOLDER + "O1000", None)                  # 偽の機械にもとからある別の O1000 は使わない
        self.lib.m.remaining = 20                                        # 明日の機械は枠に空きがある（満杯の時は、送らずに赤く止まる）
        txt = (full_product().replace('"2020","A5","","","299"', '"2020","A5","","","285"')
               .replace("Motor Model=αiS8/4000-B", "Motor Model=αiS8/4000").replace("A06B-2215-B000", "A06B-2215-B100"))
        (Path(self.settings["param_product_dir"]) / "R50014984.prm").write_text(txt, encoding="cp932")
        self.lib.m.set_param(2020, AXN, "288")
        cond = self.work / "測定条件.csv"
        cond.write_text("回転,,,,,,,,,,,,傾斜\n型式,クローズ,間隔H,間隔W,1/N_H,1/N_W,分割数1,分割数2,"
                        "測定順HR,測定順WR,測定順WL,測定順HL,\nRTV-510,,100000,3000,1,1,36,10,1,2,3,4,\n", encoding="utf-8-sig")
        rep = self.work / "再現.csv"
        rep.write_text("型式,ブロック数,回数,再現開始,再現終了\nRTV-510,4,5,0,270\n", encoding="utf-8-sig")
        self.settings.update(conditions_csv=str(cond), user_rotary_repeat_csv=str(rep),
                             user_rotary_csv=str(self.work / "none1.csv"), user_tilt_csv=str(self.work / "none2.csv"),
                             user_tilt_repeat_csv=str(self.work / "none3.csv"), judgement_csv=str(self.work / "none4.csv"),
                             fanuc_main_number=100, fanuc_rep_sub_number=1000, prog_log_csv=str(self.work / "proglog.csv"),
                             focas_prog_folder=FOLDER)
        self.day.main._easy_dlg = mock.Mock()
        self.estop(True)

    def decide(self, p):
        p.start()
        p.e_seiban.setText("50014984")
        p._search()
        p._main()
        self.assertEqual(p.page, "how")
        p._how_choose("unit")
        TestPanel.pick(self, p, "23")
        p._main()
        p._read()
        self.assertTrue(p.rd["ok"], p.rd)
        p._main()
        self.assertEqual(p.page, "decide")
        for k, r in enumerate(list(p.rows)):
            if not r["axis"]:
                p._apply_axis(k, AX)
        p._render()
        self.assertEqual((p.rows[0]["axis"], p.rows[0]["need"], p.rows[0]["motor"], p.rows[0]["motor_id"], p.rows[0]["pid"]),
                         (AX, "80A", "product", "288", "285"))

    def stage1(self, p):
        p._main()
        self.assertEqual(p.page, "write", p._job_error)
        self.assertEqual(sorted(it["no"] for it in p.job["items"]), [2000, 2020])
        self.assertTrue({it["label"] for it in p.job["items"]} == {AXN})
        p._do_trial()
        self.assertTrue(p.trial_ok, p._outcome)
        p._do_write()
        self.assertEqual(p.page, "power", p._outcome)
        self.assertEqual(self.machine(2020), "285")
        self.assertEqual(self.machine(2024), "0")                         # 残りは電源の前に書かない
        self.assertEqual(self.lib.m.params[(2020, "A3")], "290")            # ほかの軸（Z）には触らない
        self.estop(False)
        self.power_cycle()
        self.estop(True)

    def test_whole_day(self):
        p = self.panel()
        self.decide(p)
        self.stage1(p)
        p._main()                                                         # 機械を読み直して2回目
        self.assertEqual(p.page, "decide", (p.rd or {}).get("error"))
        p._main()
        self.write_and_read(p)                                            # 2回目を書いて、読み戻し
        self.assertEqual(self.machine(2020), "285")
        self.assertEqual(self.now7(), FULL)
        self.estop(False)
        self.power_cycle()
        p._main()                                                         # 測定プログラムを送る頁
        self.assertEqual(p.page, "prog", p._outcome)
        self.assertEqual(p.prog_plan["problems"], [], p.prog_plan)
        p._prog_do_send()
        self.assertTrue(M_all_in(p), (p.prog_results, p._prog_error))
        ended = []
        p.finished.connect(ended.append)
        p._main()
        self.assertEqual(ended, [1])
        main = self.day.main
        main.set_measure_kind("フル・スケール付き")
        self.measure_save("フル保存")
        q = self.switch_panel("semi", model_fn=lambda: "RTV-510")
        self.estop(True)
        q._main()
        self.write_and_read(q)
        self.assertEqual(self.now7(), SEMI)
        self.estop(False)
        self.power_cycle()
        q._main()
        self.assertEqual(q.page, "prog", q._outcome)
        main.set_measure_kind("セミ・モーター")
        self.measure_save("セミ保存")
        names = [x for lab, files, kind in self.log for x in files]
        self.assertGreaterEqual(len(self.log), 2, self.log)
        for x in self.log:
            print("LOG", x)

    def test_dgpr_not_back_after_power_cycle_stops_visibly(self):
        """電源を入れ直しても 2000 の #1 が 0 のまま: 2回目は黙って先へ進まず、書けない理由が出る。"""
        Day.dgpr_back = False
        self.addCleanup(setattr, Day, "dgpr_back", True)
        p = self.panel()
        self.decide(p)
        self.stage1(p)
        p._main()
        self.assertEqual(p.page, "decide")
        p._main()
        self.assertEqual(p.page, "write")
        p._do_trial()
        self.assertFalse(p.trial_ok)
        self.assertIn("サーボの初期化の途中", p._outcome["text"])
        self.assertEqual(self.machine(2024), "0")                         # 残りは書いていない
        self.assertFalse(p.b_main.isEnabled())


def M_all_in(p):
    from nd287_app import easy_machine_in as M
    return M.prog_all_in(p.prog_plan, p.prog_rd["states"] if p.prog_rd else {}, p.prog_results)


if __name__ == "__main__":
    unittest.main()
