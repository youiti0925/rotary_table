# -*- coding: utf-8 -*-
"""はじめてモードの「作業標準（傾斜）」の手順。機械は偽物。実機の確認ではない。

2026-12-12 利用者: 社内の作業標準「クレードルタイプ傾斜作業手順」（K30-099 2版）を、はじめてモードに入れる。
「カウンタリセットして測定開始とか入れれば、誰でもできるようになる」。
"""
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from nd287_app import easy_flow as F, easy_machine, easy_photo   # noqa: E402

PREP = ["ws_tools", "ws_check", "ws_plate", "ws_base", "ws_runout", "ws_height", "ws_air", "ws_lever",
        "ws_parallel", "ws_counter", "ws_backlash"]


def S(backlash=None, online=True):
    return F.machine_state({"values": {"aut": 1, "run": 0, "emergency": 0, "alarm": 0}}, [], online=online, backlash=backlash)


def ids(ctx, st=None):
    st = st or S()
    return [s["id"] for s in F.STEPS if "measure" in s["fl"] and F.needed(s["id"], st, ctx)]


class TestWorkStandardSteps(unittest.TestCase):
    def test_only_when_measuring_tilt(self):
        got = ids(dict(tilt=True))
        for sid in PREP + ["ws_record", "ws_after"]:
            self.assertIn(sid, got)
        rot = ids(dict(tilt=False))
        self.assertEqual([x for x in rot if x.startswith("ws_")], ["ws_backlash"])     # 回転は、バックラッシ補正の確かめだけ
        off = ids(dict(tilt=True, ws_on=False))                 # 設定で出さない
        self.assertFalse([x for x in off if x.startswith("ws_")])

    def test_vertical_rotation_gets_it_too_but_not_carto(self):
        """2026-12-26 ゆうさん「回転も結局ほぼ一緒」: 縦置きの回転にも傾斜と同じ作業標準を出す。横置きの回転には出さない。レニショーの回転は3つだけ出す。"""
        got = ids(dict(tilt=False, vertical=True))
        for sid in PREP + ["ws_record", "ws_after"]:
            self.assertIn(sid, got)
        self.assertEqual([x for x in ids(dict(tilt=False, vertical=False)) if x.startswith("ws_")], ["ws_backlash"])
        for v in (True, False):                                  # レニショーの回転は置き方に関係なく、分割測定機を使わない3つだけ
            self.assertEqual([x for x in ids(dict(tilt=False, vertical=v, meter="carto")) if x.startswith("ws_")],
                             ["ws_check", "ws_record", "ws_after"])

    def test_order_follows_the_standard(self):
        """作業標準の順: 準備（道具→確かめ→面板→ベース→振れ→高さ→エアー→レバー→平行→表示器→1851/1852）→ 機番・温度 → 測る → 結果 → 記入 → 保存 → 片付け。"""
        got = ids(dict(tilt=True))
        pos = [got.index(x) for x in PREP]
        self.assertEqual(pos, sorted(pos))
        self.assertLess(got.index("machine_in"), got.index("ws_tools"))   # 製品の設定を入れて、テーブルが動くようになってから取り付ける
        self.assertLess(got.index("ws_backlash"), got.index("fields"))
        self.assertLess(got.index("counter0"), got.index("start2"))        # 振ったあと表示器を 0 にしてから測りはじめる（今まで通り）
        self.assertLess(got.index("summary"), got.index("ws_record"))
        self.assertLess(got.index("ws_record"), got.index("result"))
        self.assertLess(got.index("result"), got.index("ws_after"))
        self.assertLess(got.index("ws_after"), got.index("finish"))

    def test_prep_only_once_per_product(self):
        got = ids(dict(tilt=True, ws_done=True))                  # 分割のあとの再現性・フル→セミの2つ目
        self.assertEqual([x for x in PREP if x in got], ["ws_backlash"])      # 取り付けなどの準備は最初の1回だけ。バックラッシ補正の確かめは、再現性の前にも出す（2026-12-14）
        self.assertIn("ws_record", got)

    def test_skip_mounting_keeps_the_machine_check(self):
        got = ids(dict(tilt=True, ws_skip=True))
        self.assertEqual([x for x in PREP if x in got], ["ws_backlash"])

    def test_after_only_at_the_last_measurement(self):
        self.assertNotIn("ws_after", ids(dict(tilt=True, ws_last=False)))
        self.assertIn("ws_after", ids(dict(tilt=True, ws_last=True)))

    def test_not_when_only_returning_to_full_closed(self):
        self.assertFalse([x for x in ids(dict(tilt=True, rz_return_mode=True)) if x.startswith("ws_")])

    def test_every_step_says_why(self):
        """利用者: 手順の文には必ず「何のためか」を書く。"""
        for s in F.STEPS:
            if s["id"].startswith("ws_"):
                self.assertTrue(s["why"], s["id"])
                self.assertTrue(s["lines"], s["id"])

    def test_people_press_done_except_backlash(self):
        for s in F.STEPS:
            if s["id"].startswith("ws_"):
                self.assertEqual(s["kind"], "machine", s["id"])
                self.assertEqual(bool(s.get("detect")), s["id"] == "ws_backlash", s["id"])


class TestBacklash(unittest.TestCase):
    def test_state(self):
        self.assertEqual(F.backlash_state(["B"], {"B": {"1851": "0", "1852": "0"}}), ("zero", []))
        self.assertEqual(F.backlash_state(["B"], {"B": {"1851": "12", "1852": "0"}}), ("nonzero", [("B", "1851", "12")]))
        self.assertEqual(F.backlash_state(["B"], None)[0], "unknown")
        self.assertEqual(F.backlash_state([], {"B": {"1851": "0", "1852": "0"}})[0], "unknown")       # 測る軸が分からない
        self.assertEqual(F.backlash_state(["B"], {"B": {"1851": None, "1852": "0"}})[0], "unknown")   # 読めなかった
        self.assertEqual(F.backlash_state(["B"], {"B": {"1851": "0.000", "1852": "0"}})[0], "zero")

    def test_done_only_when_zero(self):
        ctx = dict(tilt=True, ws_axes=["B"])
        self.assertTrue(F.done_now("ws_backlash", S({"B": {"1851": "0", "1852": "0"}}), ctx))
        self.assertFalse(F.done_now("ws_backlash", S({"B": {"1851": "5", "1852": "0"}}), ctx))
        self.assertFalse(F.done_now("ws_backlash", S(None), ctx))
        self.assertFalse(F.done_now("ws_backlash", S({"B": {"1851": "0", "1852": "0"}}), dict(tilt=True, ws_axes=[])))

    def test_watch_line(self):
        ctx = dict(ws_axes=["B"])
        k, t = F.watch_line("ws_backlash", S({"B": {"1851": "7", "1852": "0"}}), ctx)
        self.assertEqual(k, "stop")
        self.assertIn("1851=7", t)
        self.assertEqual(F.watch_line("ws_backlash", S({"B": {"1851": "0", "1852": "0"}}), ctx)[0], "ok")
        self.assertEqual(F.watch_line("ws_backlash", S(None), ctx)[0], "wait")
        self.assertEqual(F.watch_line("ws_backlash", S(None, online=False), ctx)[0], "wait")

    def test_poller_reads_only_when_asked(self):
        calls = []

        class C:
            def call(self, cmd, args=None, **k):
                calls.append((cmd, args))
                if cmd == "identify":
                    return {"axis_names": ["X", "Y", "Z", "B"]}
                if cmd == "status":
                    return {"values": {"aut": 1, "run": 0, "emergency": 0, "alarm": 0}}
                if cmd == "param_read":
                    return {"value": "3" if args["no"] == 1851 else "0"}
                if cmd == "pmc_read":
                    return {"bytes": [0]}
                return {}

            def close(self):
                pass
        p = easy_machine.MachinePoller({"focas_host": "127.0.0.1"}, lambda st: C(), port_open=lambda *a, **k: True)
        self.assertIsNone(p.poll_once()["backlash"])
        self.assertFalse([c for c in calls if c[0] == "param_read"])
        p.want_backlash(["B"])
        st = p.poll_once()
        self.assertEqual(st["backlash"], {"B": {"1851": "3", "1852": "0"}})
        self.assertEqual({c[1]["label"] for c in calls if c[0] == "param_read"}, {"A4"})      # B は 4軸目
        p.want_backlash(None)
        self.assertIsNone(p.poll_once()["backlash"])


class TestPhotos(unittest.TestCase):
    def test_builtin_photos_exist_and_user_photo_wins(self):
        with tempfile.TemporaryDirectory() as d:
            for s in F.STEPS:
                if s.get("ws_photo"):
                    got = easy_photo.step_photo(s, d)
                    self.assertIsNotNone(got, s["id"])
                    self.assertEqual(got.parent.name, "help_images")
            s = F.step("ws_runout")
            (Path(d) / "写真").mkdir()
            mine = Path(d) / "写真" / (s["ws_photo"] + ".jpg")
            mine.write_bytes(b"x")
            self.assertEqual(easy_photo.step_photo(s, d), mine)        # 撮り直した写真を置けば、そちらが出る


class TestWorkStandardDialog(unittest.TestCase):
    """本物のはじめてモードの画面で、傾斜を測るときに作業標準の手順が出て、写真・「なぜ」・飛ばすが動く。"""

    @classmethod
    def setUpClass(cls):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def make(self, tilt=True):
        from test_easy_mode import FakeHost, FakePoller
        from nd287_app import easy_mode

        class Host(FakeHost):
            settings = {}

            def is_tilt(self):
                return tilt

        class Poller(FakePoller):
            want = "unset"

            def want_backlash(self, axes):
                self.want = axes
        host, poller = Host(), Poller(S())
        dlg = easy_mode.EasyModeDialog(host, poller)
        dlg.photo_base = tempfile.mkdtemp()
        dlg.show()
        self.app.processEvents()
        dlg._start_flow("measure")
        self.app.processEvents()
        return dlg, host, poller

    def sid(self, dlg):
        return F.STEPS[dlg.i]["id"]

    def test_steps_show_photo_and_why_and_can_be_skipped(self):
        dlg, host, poller = self.make()
        dlg.ctx["axes"] = [("傾斜", "B")]
        dlg._enter(F.INDEX["ws_runout"])
        self.app.processEvents()
        self.assertEqual(dlg.lbl_title.text(), "シャフトの振れを合わせて、本締めする")
        self.assertIn("0.005mm", dlg.lbl_lines.text())
        self.assertTrue(dlg.lbl_why.text().startswith("なぜ: "))
        self.assertFalse(dlg.b_photo.isHidden())                   # 作業標準の写真が出る（絵と切り替えられる）
        self.assertEqual(dlg.b_next.text(), "やりました ▶")
        self.assertTrue(dlg.b_next.isEnabled())
        dlg._extra_widgets["ws_skip"].click()                      # 取り付けは済んでいる
        self.app.processEvents()
        self.assertEqual(self.sid(dlg), "ws_backlash")             # 機械から読める確かめだけは残る
        self.assertEqual(poller.want, ["B"])                       # この手順の間だけ、測る軸の 1851・1852 を読む
        self.assertFalse(dlg.b_next.isEnabled())
        poller.st = S({"B": {"1851": "4", "1852": "4"}})
        dlg._tick()
        self.assertFalse(dlg.b_next.isEnabled())
        self.assertIn("0 ではありません", dlg.lbl_watch.text())
        poller.st = S({"B": {"1851": "0", "1852": "0"}})
        dlg._tick()
        self.assertTrue(dlg.b_next.isEnabled())
        dlg._next()
        self.assertEqual(self.sid(dlg), "fields")
        self.assertIsNone(poller.want)                             # ほかの手順では読まない
        self.assertTrue(dlg.ctx.get("ws_done"))
        dlg.close()

    def test_rotary_has_no_work_standard_steps(self):
        dlg, host, poller = self.make(tilt=False)
        c = dlg._all_ctx()
        self.assertEqual([s["id"] for s in F.STEPS if s["id"].startswith("ws_") and F.needed(s["id"], dlg.st, c)], ["ws_backlash"])
        dlg.close()

    def test_fits_small_screens(self):
        dlg, host, poller = self.make()
        for s in F.STEPS:
            if s["id"].startswith("ws_"):
                dlg._enter(F.INDEX[s["id"]])
                self.app.processEvents()
                m = dlg.minimumSizeHint()
                self.assertLessEqual(m.width(), 1024, s["id"])
                self.assertLessEqual(m.height(), 730, s["id"])
        dlg.close()


if __name__ == "__main__":
    unittest.main()
