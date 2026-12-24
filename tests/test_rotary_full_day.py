# -*- coding: utf-8 -*-
"""2026-12-22 朝の35号機（RTT-457,WB 266493CRY 回転フルクロ）を、本物の主画面・本物の通しの窓・本物の CARTO 操作（carto_run.Capture）で、
偽の機械と CARTO の模擬につないで、最初から保存・取り込みまで通す。朝に止まった場面を順に入れる。"""
import copy
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets

from nd287_app import carto_app, carto_dialog as D, carto_export, carto_flow as F, carto_nc, carto_read, carto_run as R, carto_uia as U
from nd287_app.settings import DEFAULTS
from tests.carto_sim import SimCarto, SimMachine
from tests.test_carto_import import REPEAT, WHEEL
from tests.test_carto_whole import Clock, patch_time

STEM = "RTT-457,WB_266493CRY_フルクロ_"


class Day:
    """朝の場面の一式。photo(名前, 窓) を渡すと、場面ごとに呼ぶ（写真の道具用）。"""

    def __init__(self, folder, photo=lambda name, widget: None, leftover=True, wait="dwell"):
        from nd287_app import gui, nd287
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.folder, self.photo = Path(folder), photo
        st = copy.deepcopy(DEFAULTS)
        st.update(focas_auto_find=False, save_root=str(self.folder / "save"), bs_save_root="", webapp_sync_enabled=False, ui_font_pt=7,
                  **{k: str(self.folder / f"{k}.csv") for k in ("user_rotary_csv", "user_tilt_csv", "user_rotary_repeat_csv", "user_tilt_repeat_csv")})
        self.main = w = gui.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        w.flow_timer.stop()
        w.resize(1280, 672)
        w.show()
        w.e_model.setText("RTT-457,WB")
        w.e_machine.setText("266493")
        w.show_carto_run()
        self.clk = Clock()
        self.machine = SimMachine(self.clk)
        self.carto = SimCarto(self.machine, leftover=leftover)
        self.sent, self.said, self.failed, self.stages = 0, [], [], []
        d = self.d = w._carto_run
        d.stage.connect(lambda *a: self.stages.append(a))
        d.c_kind.setCurrentText("回転")
        d.c_loop.setCurrentText("フルクロ")
        d.e_machine.setText("266493CRY")
        d.e_axis.setText("A")
        d.s_number.setValue(7920)
        d.s_wheel.setValue(10)
        d.s_span.setValue(0.020)
        d.s_div.setValue(10)
        d.s_points.setValue(4)
        d.s_runs.setValue(7)
        d.x_launch.setChecked(True)
        d.c_switch_mode.setCurrentIndex(d.c_switch_mode.findData(wait))
        d.said.connect(self.said.append)
        d._confirm = lambda text: True
        d._connect = lambda: self.machine
        d._send_data = self._send

        def capture(settle):
            c = R.Capture(window=self.carto, sleep=self.clk.sleep)
            c.settle = settle
            c.popup_log = d.said.emit
            return c
        d._capture = capture

        def run(work, hands_off=False):
            try:
                work()
            except Exception as e:                    # 本物の _run と同じ出し方
                self.failed.append(e)
                d.said.emit(f"止まりました: {e}")
                d.failed.emit(str(e))
        d._run = run

    def _send(self, client, data, nums, number):
        if self.machine.programs.get(number) == data:
            return True, "もう入っています（送りません）"
        self.machine.programs[number] = data
        self.sent += 1
        return True, "送りました（読み戻しも一致）"

    def export(self, title):
        """CARTO の書き出しの代わり: 実物の RTA（ホイール37点・再現4か所7回）を、この題名で置く。CARTO に保存が無ければ失敗。"""
        if title not in self.carto.saved:
            raise R.CartoError("not_saved", f"CARTO の一覧に「{title}」がありません")
        out = self.folder / f"{title}.rta"
        shutil.copy(WHEEL if title.endswith("ホイール") else REPEAT, out)
        return out

    def _watch(self, dlg, client, say):
        w = F.MachineWatch(client, clock=self.clk.monotonic, sleep=self.clk.sleep, say=say)
        w.axis = dlg.e_axis.text().strip().upper()[:1]              # 本物の窓と同じく、回す軸の位置を読む
        return w

    def press(self, **kw):
        self.failed.clear()
        restore = patch_time(self.clk)
        defaults = carto_read.read_stops.__kwdefaults__
        cwd = os.getcwd()
        os.chdir(self.folder)
        none = lambda **k: None      # noqa: E731
        try:
            carto_read.read_stops.__kwdefaults__ = dict(defaults, clock=self.clk.monotonic, sleep=self.clk.sleep)
            with mock.patch.object(carto_app, "open_explore", none), mock.patch.object(carto_app, "open_capture", none), \
                    mock.patch.object(carto_app, "close_all", none), mock.patch.object(U, "type_at", self.carto.type_at), \
                    mock.patch.object(carto_export, "Explore", lambda: self), \
                    mock.patch.object(D.CartoRunDialog, "_watch", lambda s, c, say: self._watch(s, c, say)):
                self.d.start(**kw)
        finally:
            carto_read.read_stops.__kwdefaults__ = defaults
            os.chdir(cwd)
            restore()
        return self.failed[0] if self.failed else None


class TestMorning(unittest.TestCase):
    def test_from_blocked_start_to_import(self):
        with tempfile.TemporaryDirectory() as t:
            day = Day(t)
            m, c, d = day.machine, day.carto, day.d
            self.assertEqual(d.titles(), [STEM + k for k in ("ホイール", "ウォーム", "再現性")])
            self.assertTrue(d.x_read.isChecked())                             # 0.002° は読み取りが自動で選ばれる

            # 送り 0%・シングルブロック・0° でない: CARTO にも機械にも触る前に、何を直すかを言って止まる
            m.override, m.sbk, m.pos = 0, True, 353.86
            why = str(day.press())
            self.assertIn("送りオーバーライドが 0%", why)
            self.assertIn("シングルブロック", why)
            m.override, m.sbk = 100, False
            self.assertIn("353.86", str(day.press()))
            self.assertEqual((c.log, m.starts, day.sent), ([], 0, 0))

            self.assertIn("最初から", str(day.failed[0]))
            m.pos, m.sbk = 0.0, True                                          # やり直しのボタンでも同じ確かめをする
            self.assertIn("シングルブロック", str(day.press(retry="step")))
            m.sbk = False

            # 直して押す。前のテストが CARTO に実行中のまま残っている
            m.pos = 0.0
            self.assertIsNone(day.press(), day.said[-6:])
            self.assertEqual((m.starts, day.sent), (1, 1))                     # 1本を1回の起動で最後まで
            self.assertEqual(c.log[0], "中止")
            self.assertTrue(c.saved[0].startswith("途中停止_"))
            self.assertEqual(c.saved[1:], [STEM + "ホイール", STEM + "再現性"])   # ウォームは CARTO のテストを作らない
            kinds = [(k, f["最初のターゲット"], f["最後のターゲット"], f["間隔"], f["実行回数"]) for k, f in c.runs]
            self.assertEqual(kinds, [("positioning", "0", "360", "10", "1"), ("pendulum", "0", "270", "90", "7")])
            order = [i for i, s in enumerate(day.said) if s.endswith(": 保存しました")]
            self.assertEqual([day.said[i] for i in order], [f"{STEM}{k}: 保存しました" for k in ("ホイール", "ウォーム", "再現性")])

            # ウォーム: 22 回読んで、帰りのロストモーションがそのまま残る
            raw = next((Path(t) / "save").glob("*ウォーム_読んだ値_*.txt")).read_text(encoding="utf-8").split()
            self.assertEqual(len(raw), 22)
            _, data = day.main._carto_run, day.main.data
            self.assertEqual([len(data[k][0]) for k in ("wheel_cw", "wheel_ccw", "worm_cw", "worm_ccw")], [37, 37, 11, 11])
            back = [(v - a) for a, v in zip(*data["worm_ccw"])]
            self.assertTrue(all(abs(x + m.LOST) < 2e-5 for x in back), back)
            self.assertEqual(day.main.e_machine.text(), "266493CRY")
            # 書き出した RTA は置きっぱなしにせず、測定データの下へ移る（消さない・上書きしない）
            self.assertEqual(list(day.folder.glob("*.rta")), [])
            kept = sorted(p.name for p in (day.folder / "save" / "CARTO書き出し").glob("*.rta"))
            self.assertEqual(len(kept), 2, kept)
            self.assertTrue(all(STEM in n for n in kept), kept)
            self.assertTrue([s for s in day.said if "へ移しました" in s])
            m.now()
            self.assertAlmostEqual(m.pos, 0.0, places=6)                       # 最後は 0° へ戻って終わる

            d.close()
            day.main.close()

    def test_carto_left_running_when_machine_refuses_is_ended(self):
        """CARTO の準備のあとに機械が起動を断っても（準備中に送りを 0% にした）、CARTO に実行中のテストを残さない。"""
        with tempfile.TemporaryDirectory() as t:
            day = Day(t, leftover=False)
            with mock.patch.object(D, "preflight", lambda c: (True, "")):
                day.machine.override = 0
                self.assertIn("オーバーライド", str(day.press()))
            self.assertFalse(day.carto.running)
            day.machine.override = 100
            self.assertIsNone(day.press(), day.said[-6:])                      # そのまま、もう一度押すだけで通る
            day.d.close()
            day.main.close()


    def test_measure_from_here_keeps_the_position(self):
        """2026-12-22 ゆうさん「その位置でやって今回は」: 0.893° のまま、戻さずに始めて同じ位置で終わる。"""
        with tempfile.TemporaryDirectory() as t:
            day = Day(t, leftover=False)
            day.machine.pos = 0.893
            err = day.press()
            self.assertEqual(getattr(err, "kind", ""), "not_zero")
            self.assertFalse(day.d.b_fail_here.isHidden())
            self.assertIsNone(day.press(here=True), day.said[-6:])
            self.assertEqual((day.machine.starts, day.sent), (1, 1))            # 0° 戻しの起動は無い
            self.assertEqual(day.carto.saved, [STEM + "ホイール", STEM + "再現性"])
            self.assertFalse([s for s in day.said if "ずれています" in s])       # 位置の見張りも、今の位置を 0° とみなす
            day.machine.now()
            self.assertAlmostEqual(day.machine.pos, 0.893, places=6)
            self.assertIn("0.893", str(day.press()))                             # その回だけ。次はまた止まる
            day.d.close()
            day.main.close()

    def test_send_button_is_shown_when_a_person_starts_the_machine(self):
        with tempfile.TemporaryDirectory() as t:
            day = Day(t, leftover=False)
            self.assertFalse(day.d.stages.rows["send"]["visible"])
            day.d.x_launch.setChecked(False)
            self.assertTrue(day.d.stages.rows["send"]["visible"])
            self.assertTrue(day.d.b_send.isVisibleTo(day.d))
            day.d.close()
            day.main.close()

    def test_eta_of_the_whole_run(self):
        """2026-12-22 ゆうさん「全部の完了時間と後どれぐらいかあった方がいいね」。"""
        import datetime
        with tempfile.TemporaryDirectory() as t:
            day = Day(t, leftover=False)
            d, etas = day.d, []
            show = d._show_eta
            d._show_eta = lambda text: (etas.append(text), show(text))
            self.assertIsNone(day.press(), day.said[-6:])
            real = day.clk.t
            plan = sum(d._plan.values()) + d.IMPORT_SECONDS
            self.assertLess(abs(plan - real), 180, (plan, real))                       # 目安は、模擬で実際にかかった時間と3分以内
            self.assertRegex(etas[0], r"^全部の終わり \d\d:\d\dごろ・あと約\d+分$")
            self.assertEqual(etas[-1], "")                                              # 全部済んだら消える
            now = datetime.datetime(2026, 12, 22, 12, 47)
            d._plan = {"repeat": 360.0}
            self.assertEqual(d.eta_text("repeat", 28, 56, now), "全部の終わり 12:51ごろ・あと約4分")
            d.close()
            day.main.close()

    def test_feed_notice_in_repeat_does_not_stop_the_test(self):
        """2026-12-22 266492CRY: 再現性の動き出しで出た表示を「閉じる」「はい」で消そうとして、CARTO のテストを止めた。"""
        with tempfile.TemporaryDirectory() as t:
            day = Day(t, leftover=False)
            day.carto.feed_notice = True
            self.assertIsNone(day.press(), day.said[-6:])
            self.assertEqual(day.carto.saved, [STEM + "ホイール", STEM + "再現性"])
            self.assertNotIn("中止", day.carto.log)
            self.assertEqual(sum("触らずに測定を続けます" in s for s in day.said), 1)
            self.assertIn((56, 56), [(n, t) for k, e, n, t in day.stages if k == "repeat" and e == "points"])       # 再現性も 56 点で終わる
            day.d.close()
            day.main.close()

    def test_restart_button_returns_to_zero_first(self):
        with tempfile.TemporaryDirectory() as t:
            day = Day(t, leftover=False)
            day.machine.pos = 353.86
            self.assertIsNone(day.press(retry="all"), day.said[-6:])
            self.assertEqual(day.machine.starts, 2)                            # 0° へ戻す1回 ＋ 測定1回
            self.assertEqual(day.carto.saved, [STEM + "ホイール", STEM + "再現性"])
            day.d.close()
            day.main.close()


class TestReadInProgram(unittest.TestCase):
    def test_read_section_has_its_own_stop_and_overrun(self):
        import dataclasses
        lines, shots = carto_nc.build([R.wheel(120), dataclasses.replace(R.worm(0.02, 10), read=True), R.repeat(4, 7)], number=7920)
        self.assertEqual(lines.count("G04X7."), 22)
        self.assertEqual(shots, 8 + 22 + 56)
        self.assertEqual(lines.count("G04X150."), 2)
        self.assertEqual(lines.count("G00A-1."), 2)


if __name__ == "__main__":
    unittest.main()
