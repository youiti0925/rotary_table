# -*- coding: utf-8 -*-
"""連続測定（フル→セミ）と検査アプリ連動（2026-12-21 点検）: 製品検査に返すのはフルの測り終わりだけ。"""
import os, sys, types, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    import nd287_app.gui as G
except Exception as e:  # PySide6 が無い所では飛ばす
    G = None
from nd287_app import renzoku as RZ


@unittest.skipIf(G is None, "gui を読めない")
class TestLinkRzSemi(unittest.TestCase):
    def win(self, stage, ret=False, stages=("full", "semi")):
        rz = types.SimpleNamespace(stages=[{"stage": s} for s in stages], current={"stage": stage})
        W = types.SimpleNamespace(_easy_dlg=types.SimpleNamespace(rz=rz, ctx={"rz_return_mode": ret}))
        for n in ("_link_rz_side_stage", "_link_own_measure_start", "notify_measurement_done", "_link_manual_remeasure_reason"):
            setattr(W, n, types.MethodType(getattr(G.MainWindow, n), W))
        return W

    def test_side_stage(self):
        self.assertFalse(self.win(RZ.STAGE_FULL)._link_rz_side_stage())
        self.assertTrue(self.win(RZ.STAGE_SEMI)._link_rz_side_stage())
        self.assertFalse(self.win(RZ.STAGE_SEMI, ret=True)._link_rz_side_stage())       # セミのあとフルへ戻る測り
        self.assertFalse(self.win(RZ.STAGE_SEMI, stages=("semi",))._link_rz_side_stage())  # セミだけの予定は今までどおり
        W = types.SimpleNamespace(_easy_dlg=None)
        W._link_rz_side_stage = types.MethodType(G.MainWindow._link_rz_side_stage, W)
        self.assertFalse(W._link_rz_side_stage())

    def test_semi_done_is_not_sent(self):
        W = self.win(RZ.STAGE_SEMI)
        sent = []
        W.cmd_bus = object(); W.active_work_id = "LOT_u0"
        W.push_event = lambda *a, **k: sent.append(a)
        W.statusBar = lambda: types.SimpleNamespace(showMessage=lambda m: None)
        W.notify_measurement_done()
        self.assertEqual(sent, [])
        self.assertEqual(W.active_work_id, "LOT_u0")          # フルの測り終わりで返すので残す

    def test_semi_start_is_not_remeasure(self):
        W = self.win(RZ.STAGE_SEMI)
        W.cmd_bus = object(); W.auto_mode = False; W.active_work_id = None
        W.last_work_id = "LOT_u0"; W._link_last_judgement = "NG"; W._link_last_machine = "M1"
        W.e_machine = types.SimpleNamespace(text=lambda: "M1")
        self.assertEqual(W._link_manual_remeasure_reason(), "")
        W.link_panel = types.SimpleNamespace(state=types.SimpleNamespace(work_id="LOT_u0", machine="M1", phase=""))
        W._link_own_measure_start()
        self.assertIsNone(W.active_work_id)


if __name__ == "__main__":
    unittest.main()
