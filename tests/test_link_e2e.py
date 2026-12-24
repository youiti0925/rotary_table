# -*- coding: utf-8 -*-
"""検査アプリ（社内サーバー）との連動を、偽の社内サーバーで最初から最後まで通す試験（2026-12-24 点検）。

本物の MainWindow（偽の機械）に、検査アプリ役が指令（準備・測定開始）を置き、アプリが
 準備 → 開始 → 測り終わり(done) → 保存(測定結果) → 切れても測定は止まらず、つながったら送る
を通る事を見る。実機・本物のサーバーの確認ではない。
"""
import copy
import os
import shutil
import sys
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6 import QtWidgets  # noqa: E402

from nd287_app import gui, pb_sync as P, settings as S  # noqa: E402
from nd287_app import outbox as OB  # noqa: E402
from tests.test_pb_sync import FakePB  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
NS = "product-inspection-v1"
URL = "https://192.168.66.1:8441"


def pump(sec=0.3, cond=None):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        app.processEvents()
        if cond and cond():
            return True
        time.sleep(0.01)
    app.processEvents()
    return bool(cond()) if cond else True


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        t = Path(self.tmp)
        self._orig_path = S.settings_path
        S.settings_path = lambda: t / "settings.json"
        self.fake = FakePB()
        self.fake.tokens.add("tokA")
        self.offline = False
        self.sess = t / P.SESSION_FILE
        P.write_session(self.sess, token="tokA", url=URL)

        def opener(req, timeout):
            if self.offline:
                raise urllib.error.URLError("offline")
            return self.fake(req, timeout)

        def mk(settings, collection=None, **kw):
            col = collection or str(settings.get("webapp_collection") or "rotaryMeasurements")
            return P.PbSync(settings["webapp_pb_url"], NS, col, session_path=self.sess, owner="nd287:t", opener=opener)

        self.insp = P.PbSync(URL, NS, "rotaryCommands", session_path=self.sess, owner="insp", opener=opener)
        self.patches = [mock.patch.object(gui, "make_web_sync", mk), mock.patch.object(P, "make_web_sync", mk),
                        mock.patch.object(gui, "app_dir", lambda: t)]
        for p in self.patches:
            p.start()
        self.qmb = {n: getattr(QtWidgets.QMessageBox, n) for n in ("warning", "information", "critical", "question")}
        for n in ("warning", "information", "critical"):
            setattr(QtWidgets.QMessageBox, n, staticmethod(lambda *a, **k: QtWidgets.QMessageBox.Ok))
        QtWidgets.QMessageBox.question = staticmethod(lambda *a, **k: QtWidgets.QMessageBox.Yes)
        self.w = None

    def make(self, **over):
        from nd287_app.nd287 import DummyDevice
        t = Path(self.tmp)
        st = copy.deepcopy(S.DEFAULTS)
        st.update(focas_auto_find=False, save_root=str(t / "save"), bs_save_root="", webapp_sync_enabled=True,
                  webapp_commands_enabled=True, webapp_station="CR0579", webapp_pb_url=URL, webapp_data_id=NS,
                  switchbot_dry_run=True, user_rotary_csv=str(t / "r.csv"), user_tilt_csv=str(t / "t.csv"),
                  user_rotary_repeat_csv=str(t / "rr.csv"), user_tilt_repeat_csv=str(t / "tr.csv"))
        st.update(over)
        w = gui.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        w.flow_timer.stop()
        w._cmd_first_poll = False                 # アプリを開いたあとに来た指令（開く前の古い指令は別の試験）
        w.e_operator.setText("試験")
        w.e_temp.setText("20.0")
        self.w = w
        return w

    def tearDown(self):
        if self.w is not None:
            self.w.flow_timer.stop()
            self.w.close()
            self.w.deleteLater()
        for p in self.patches:
            p.stop()
        for n, f in self.qmb.items():
            setattr(QtWidgets.QMessageBox, n, f)
        S.settings_path = self._orig_path
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ----- 検査アプリ役 -----
    def cmd(self, cid, **data):
        d = dict(station="CR0579", status="pending")
        d.update(data)
        self.insp.push_document(cid, d, collection="rotaryCommands")

    def docs(self, col):
        return [(r["docId"], r["data"]) for r in self.fake.docs.values() if r["col"] == col]

    def events(self):
        return sorted((d for _, d in self.docs("rotaryEvents")), key=lambda d: d["createdAtEpoch"])

    def types(self):
        return [d["type"] for d in self.events()]

    def prepare(self, wid, model, machine, mode):
        self.cmd("p_" + wid, type="prepare", workId=wid, model=model, machine=machine, mode=mode)
        self.w.poll_commands()
        self.assertTrue(pump(3, lambda: self.w.active_work_id == wid), "準備が入らない")
        self.assertTrue(pump(3, lambda: "ready" in self.types()), "ready が返らない")

    def start(self, wid):
        self.cmd("s_" + wid, type="start_capture", workId=wid)
        self.w.poll_commands()
        self.assertTrue(pump(3, lambda: self.w.seq is not None and not self.w.seq.done()), "取込が始まらない")

    def measure(self):
        w, n = self.w, 0
        while w.seq is not None and not w.seq.done() and n < 5000:
            cur = getattr(w.seq, "division", w.seq).current()
            w.accept_point(cur[1])
            n += 1
        pump(1.5)
        return n


class TestFlow(Base):
    def test_rotary_prepare_start_done_save(self):
        w = self.make()
        self.prepare("LOT_u0", "RTV-223", "266493", "回転分割")
        self.assertEqual((w.e_model.text(), w.e_machine.text(), w.current_mode()), ("RTV-223", "266493", "回転分割"))
        self.start("LOT_u0")
        self.assertIn("capturing", self.types())
        self.assertGreater(self.measure(), 0)
        done = [d for d in self.events() if d["type"] == "done"]
        self.assertEqual(len(done), 1)
        self.assertEqual((done[0]["workId"], done[0]["round"], done[0]["machine"]), ("LOT_u0", 0, "266493"))
        self.assertTrue(done[0]["values"])
        self.assertIn(done[0]["judgement"], ("OK", "NG"))
        self.assertTrue(pump(2, lambda: self.docs("rotaryGraphs")), "グラフが届かない")
        self.assertEqual({r["data"]["status"] for r in self.fake.docs.values() if r["col"] == "rotaryCommands"}, {"done"})
        w.save()
        pump(2, lambda: self.docs("rotaryMeasurements"))
        (doc_id, doc), = self.docs("rotaryMeasurements")
        self.assertEqual((doc["workId"], doc["machine"], doc["axisKind"], doc["model"]), ("LOT_u0", "266493", "回転", "RTV-223"))
        self.assertTrue(doc_id.startswith("266493_"))

    def test_tilt_and_abort(self):
        w = self.make()
        self.prepare("LOT_t0", "RTT-457,WB", "266492", "傾斜分割")
        self.assertTrue(w.is_tilt())
        self.start("LOT_t0")
        w.cancel()
        self.assertTrue(pump(2, lambda: "abort" in self.types()))
        ab = [d for d in self.events() if d["type"] == "abort"][0]
        self.assertEqual((ab["workId"], ab["round"]), ("LOT_t0", 1))
        self.assertEqual(w.active_work_id, "LOT_t0")            # 測り終わりはまた同じ台へ返す

    def test_auto_remeasure_sends_remeasure_and_second_done(self):
        w = self.make(auto_max_retries=1)
        self.prepare("LOT_r0", "RTV-223", "266493", "回転分割")
        with mock.patch.object(w, "auto_tilt_ok", side_effect=[False, True, True, True]):
            self.start("LOT_r0")
            self.measure()                                       # 1回目: 傾きNG → 自動で測り直しに入る
            self.assertTrue(pump(2, lambda: "remeasure" in self.types()))
            self.assertIsNotNone(w.seq)
            self.measure()                                       # 2回目
        rem = [d for d in self.events() if d["type"] == "remeasure"]
        self.assertEqual([(d["kind"], d["round"]) for d in rem], [("tilt", 1)])
        done = [d for d in self.events() if d["type"] == "done"]
        self.assertEqual([d["round"] for d in done], [0, 1])

    def test_same_machine_twice_keeps_both(self):
        w = self.make()
        asked = []
        w._ask_overwrite = lambda existing, x_name: (asked.append((existing, x_name)), "x")[1]   # 同じ名前が既にある: 「精度NG: -X で保存」
        for wid in ("LOT_a", "LOT_b"):
            self.prepare(wid, "RTV-223", "266493", "回転分割")
            self.start(wid)
            self.measure()
            w.save()
            pump(1.2)
            time.sleep(1.1)                                      # 保存の名前は秒まで
        docs = self.docs("rotaryMeasurements")
        self.assertEqual(sorted(d["workId"] for _, d in docs), ["LOT_a", "LOT_b"])
        self.assertEqual(len({k for k, _ in docs}), 2)
        self.assertEqual(len(asked), 1)                           # 2回目だけ、既にある事を聞かれる（黙って上書きしない）

    def test_save_with_sync_off_tells_instead_of_silence(self):
        """結果を送らない設定（webapp_sync_enabled=false）で検査アプリの台を保存したら、黙らず知らせる（送りはしない）。"""
        w = self.make(webapp_sync_enabled=False)
        self.prepare("LOT_s0", "RTV-223", "266493", "回転分割")
        self.start("LOT_s0")
        self.measure()
        w.save()
        pump(1.5)
        self.assertEqual(self.docs("rotaryMeasurements"), [])
        self.assertIn("結果を送らない設定", w.statusBar().currentMessage() + w.link_panel.lbl_msg.text())

    def test_no_work_id_without_command(self):
        """検査アプリの指令なしに測った結果には、台の印を付けない（連動していない測定）。"""
        w = self.make()
        w.e_model.setText("RTV-223")
        w.e_machine.setText("266493")
        w.mode_combo.setCurrentText("回転分割")
        w.start()
        self.measure()
        w.save()
        pump(2, lambda: self.docs("rotaryMeasurements"))
        (_, doc), = self.docs("rotaryMeasurements")
        self.assertNotIn("workId", doc)
        self.assertEqual([d for d in self.events() if d["type"] == "done"], [])


class TestOffline(Base):
    def test_cut_during_measure_then_resend(self):
        """測っている途中で社内サーバーが切れても測定は止まらず、測り終わり・結果は預かり、つながったら送る。"""
        w = self.make()
        self.prepare("LOT_u0", "RTV-223", "266493", "回転分割")
        self.start("LOT_u0")
        self.offline = True
        self.assertGreater(self.measure(), 0)
        self.assertTrue(w.seq.done())
        self.assertNotIn("done", self.types())
        w.save()
        pump(2)
        left = [m.get("label") for _, m in OB.items(Path(self.tmp))]
        self.assertTrue(any("done" in x for x in left), left)
        self.assertTrue(any(x.startswith("Web ") for x in left), left)
        self.offline = False
        sent, remain, _ = OB.flush(Path(self.tmp), w.settings)
        self.assertEqual(remain, 0)
        self.assertGreaterEqual(sent, 3)
        self.assertIn("done", self.types())
        self.assertEqual(len(self.docs("rotaryMeasurements")), 1)
        self.assertTrue(self.docs("rotaryGraphs"))

    def test_poll_when_cut_does_not_break(self):
        w = self.make()
        self.offline = True
        w.poll_commands()
        pump(1)
        self.assertFalse(w._cmd_poll_busy)
        self.assertTrue(w.lbl_link_health.isVisibleTo(w), "指令を読めないのに札が出ない")
        self.assertIn("つながりません", w.lbl_link_health.text())
        self.offline = False
        self.prepare("LOT_x", "RTV-223", "266493", "回転分割")        # つながれば、また受ける
        self.assertFalse(w.lbl_link_health.isVisibleTo(w))

    def test_logged_out_shows_login_hint(self):
        w = self.make()
        self.sess.unlink()                                       # 札が無い（ログインしていない・札が切れた）
        w.cmd_bus._session = None
        w.poll_commands()
        pump(1)
        self.assertIn("ログインが切れています", w.lbl_link_health.text())


class TestFullThenSemi(Base):
    def test_only_full_returns_done_and_files_stay_apart(self):
        """連続測定（フル→セミ・明日の形: RTV-223 を1台）: 製品検査に返すのはフルの測り終わりだけ。結果の名前は別（上書きしない）。"""
        from types import SimpleNamespace
        w = self.make()
        asked = []
        w._ask_overwrite = lambda existing, x_name: (asked.append(x_name), "x")[1]
        self.prepare("LOT_rz", "RTV-223", "266493", "回転分割")
        self.start("LOT_rz")
        self.measure()
        w.save()
        pump(1.5)
        time.sleep(1.1)
        self.assertEqual([d["round"] for d in self.events() if d["type"] == "done"], [0])
        n_events = len(self.events())
        # 続けてセミを測る（はじめてモードの連続測定のセミ）
        from nd287_app import renzoku as RZ
        rz = SimpleNamespace(stages=[{"stage": RZ.STAGE_FULL}, {"stage": RZ.STAGE_SEMI}], current={"stage": RZ.STAGE_SEMI})
        w._easy_dlg = SimpleNamespace(rz=rz, ctx={"rz_return_mode": False}, link_note=lambda *a: None)
        w.start()
        self.measure()
        w.save()
        pump(1.5)
        w._easy_dlg = None
        self.assertEqual([d["type"] for d in self.events()][n_events:].count("done"), 0)      # セミの done は返さない
        self.assertEqual([d["type"] for d in self.events()].count("remeasure"), 0)           # セミの取込開始は「測り直し」にしない
        docs = self.docs("rotaryMeasurements")
        self.assertEqual(len(docs), 2)
        self.assertEqual(len({k for k, _ in docs}), 2)
        self.assertEqual({d["workId"] for _, d in docs}, {"LOT_rz"})

    def test_semi_first_does_not_stop_or_move_inspection(self):
        """セミを先に測る順（明日もある）: セミの測り終わり・段・中止・測り直しは製品検査へ送らない。フルを測り終わった時に初めて done が1回返る。"""
        from types import SimpleNamespace
        from nd287_app import renzoku as RZ
        w = self.make()
        w._ask_overwrite = lambda existing, x_name: "x"
        self.prepare("LOT_sf", "RTV-223", "266493", "回転分割")
        rz = SimpleNamespace(stages=[{"stage": RZ.STAGE_SEMI}, {"stage": RZ.STAGE_FULL}], current={"stage": RZ.STAGE_SEMI})
        w._easy_dlg = SimpleNamespace(rz=rz, ctx={"rz_return_mode": False}, link_note=lambda *a: None,
                                      link_start_requested=lambda: "capturing")
        self.cmd("s_sf", type="start_capture", workId="LOT_sf")
        w.poll_commands()
        pump(2)
        w.start()                                                  # セミの取込
        before = [d["type"] for d in self.events()]
        w._link_local_stage("measure")
        w._link_local_stage("result")
        w._link_abort()
        w._link_remeasure("傾きNG → 測り直し")
        self.measure()
        pump(1)
        after = [d["type"] for d in self.events()]
        self.assertEqual(after.count("done"), 0)
        self.assertEqual(after.count("abort") + after.count("remeasure"), 0)
        self.assertEqual(after.count("stage"), before.count("stage"))          # セミの段は送らない
        self.assertEqual(w.active_work_id, "LOT_sf")               # 台の印は残す（フルの測り終わりで返す）
        rz.current = {"stage": RZ.STAGE_FULL}                      # 次はフル
        w.start()
        self.measure()
        pump(1)
        self.assertEqual([d["type"] for d in self.events()].count("done"), 1)


class TestEasyMode(Base):
    def test_start_before_start_page_waits_then_captures(self):
        """はじめてモード: 「開始」が手前の頁で来たら取込を始めず待つ。「緑の起動ボタンを押す」の頁に入ったら取込が始まり capturing が返る。"""
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import test_easy_mode as TE
        from nd287_app import easy_mode, easy_flow as F
        w = self.make()
        dlg = easy_mode.EasyModeDialog(w, TE.FakePoller(TE.S(aut=1, emergency=0)))
        self.addCleanup(lambda: (dlg._timer.stop(), setattr(dlg, "host_saved", True), dlg.hide(), dlg.deleteLater(),
                                 setattr(w, "_easy_dlg", None)))
        dlg.show()
        app.processEvents()
        dlg._start_flow("measure")
        w._easy_dlg = dlg
        self.prepare("LOT_e0", "RTV-223", "266493", "回転分割")
        self.assertEqual(w.e_model.text(), "RTV-223")
        self.cmd("s_e0", type="start_capture", workId="LOT_e0")
        w.poll_commands()
        pump(2)
        self.assertNotIn("capturing", self.types())               # 手前の頁: まだ始めない
        self.assertIsNone(w.seq)
        self.assertTrue(dlg.lbl_link.isVisibleTo(dlg))
        dlg._enter(F.INDEX["start1"])                              # 「緑の起動ボタンを押す」の頁へ
        app.processEvents()
        self.assertTrue(pump(2, lambda: "capturing" in self.types()))
        self.assertIsNotNone(w.seq)


if __name__ == "__main__":
    unittest.main()
