# -*- coding: utf-8 -*-
"""機械につながない通し（オークマ・ブラザー等。2026-12-23 ゆうさん）。
アプリは機械を一切読まない・送らない・起動しない。人が機械を起動し、段の終わりは CARTO の「テストを完了しました」で決める。
回転のホイール→ウォーム→再現を、偽の CARTO（時計で進む）で最後まで通す。"""
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from PySide6 import QtWidgets

from nd287_app import carto_app, carto_dialog as D, carto_flow as F, carto_run as R
from tests.test_carto_whole import Clock, patch_time


class OfflineCarto:
    """人が機械を起動する（start から HUMAN 秒後）。起動後 RUN 秒で CARTO が完了する。"""
    HUMAN, RUN = 20.0, 120.0

    def __init__(self, clk, fail_section=None):
        self.clk, self.sleep = clk, clk.sleep
        self.t_start, self.section, self.saved, self.fail_section = None, -1, [], fail_section
        self.sets, self.reference_n = [], 0

    def release(self): pass
    def reference(self, **kw): self.reference_n += 1
    def set_targets(self, c): self.section += 1; self.sets.append(c)
    def set_tolerance(self, c): pass
    def table(self): return None
    def abort(self): return False
    def recover_home(self, say=lambda t: None): pass
    def start(self, timeout=180): self.t_start = self.clk.t
    def save(self, title): self.saved.append(title); self.t_start = None

    def status(self):
        st = ""
        if self.t_start is not None:
            dt = self.clk.t - self.t_start
            st = "オーバーランを待っています" if dt < self.HUMAN else "ターゲットに移動しています" if dt < self.HUMAN + self.RUN else "テストを完了しました"
            if self.fail_section == self.section and dt >= self.HUMAN + 10:
                st = "テストが失敗しました"
        return {"message": "", "state": st, "xr20": "接続", "laser": "OK"}

    def wait_state(self, text, timeout):
        if "失敗" in self.status()["state"]:
            raise R.CartoError("failed", "CARTO が失敗しました")
        return text


class TestOffline(unittest.TestCase):
    def make(self, cap, clk):
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        d = D.CartoRunDialog(None, {"carto_wait": "dwell"}, "RBS-250", "100001")
        d.c_kind.setCurrentText("回転")
        d.c_loop.setCurrentText("セミクロ")
        d.e_axis.setText("A")
        d.x_offline.setChecked(True)
        d.said_log = []
        d.said.connect(d.said_log.append)
        d._run = lambda work, hands_off=False: work()
        d._confirm = lambda text: True
        d._offline_failed = lambda *a: None                          # 失敗の窓も同じ
        d._connect = mock.Mock(side_effect=AssertionError("機械につながない通しで機械へつないだ"))
        d._capture = lambda settle: cap
        d._export_work = lambda: None
        d._send_data = mock.Mock(side_effect=AssertionError("機械へ送った"))
        self.addCleanup(d.close)
        return d

    def go(self, d, clk):
        restore = patch_time(clk)
        self.addCleanup(restore)
        cwd, tmp = os.getcwd(), tempfile.mkdtemp()
        os.chdir(tmp)
        self.addCleanup(lambda: os.chdir(cwd))
        with mock.patch.object(carto_app, "open_explore", lambda **k: None), mock.patch.object(carto_app, "open_capture", lambda **k: None), \
                mock.patch.object(carto_app, "close_all", lambda **k: None):
            try:
                d.start()
                err = None
            except Exception as e:
                err = e
        restore()
        return err

    def test_checkbox_forces_human_start_and_dwell(self):
        clk = Clock()
        d = self.make(OfflineCarto(clk), clk)
        self.assertFalse(d.x_launch.isChecked())
        self.assertFalse(d.x_launch.isEnabled())
        self.assertTrue(d.b_send.isEnabled())                       # つながない時は「見る・印刷…」になる
        self.assertEqual(d.b_send.text(), "見る・印刷…")
        self.assertEqual(d._switch_mode(), "dwell")
        self.assertTrue(d.settings["carto_offline"])

    def test_whole_run_without_machine(self):
        clk = Clock()
        cap = OfflineCarto(clk)
        d = self.make(cap, clk)
        err = self.go(d, clk)
        self.assertIsNone(err, d.said_log[-6:])
        self.assertEqual(cap.saved, d.titles())                     # ホイール→ウォーム→再現 が全部保存された
        d._connect.assert_not_called()
        d._send_data.assert_not_called()
        self.assertTrue(any("起動ボタンを押してください" in t for t in d.said_log))

    def test_small_panel_and_file_show_each_waiting_phase(self):
        """2026-12-24 オークマ: 小さい表示が「測っています」のままで、起動待ちが見えなかった。段階ごとに別の文・起動待ちは大きな字・時刻つきの記録。"""
        clk = Clock()
        cap = OfflineCarto(clk)
        d = self.make(cap, clk)
        d._mini_panel()
        shown = []
        orig = d._push_mini

        def push():
            orig()
            shown.append((d._mini.now.text(), d._mini.hands.text()))
        d._push_mini = push
        with mock.patch.object(QtWidgets.QApplication, "beep") as beep:
            err = self.go(d, clk)
            with open(D.CartoRunDialog.PHASE_FILE, encoding="utf-8") as f:
                log = f.read()
        self.assertIsNone(err, d.said_log[-6:])
        texts = [a for a, _ in shown]
        self.assertTrue(any("条件を入れています" in t for t in texts), texts)
        self.assertTrue(any("機械の起動ボタンを押してください" in t for t in texts), texts)
        self.assertTrue(any("機械の起動ボタンを押してください" in h for _, h in shown))     # 小さい画面の赤い帯
        self.assertTrue(any("CARTO の準備中" in t for t in texts))
        self.assertGreaterEqual(beep.call_count, 1)
        self.assertIn("起動ボタンを押してください", log)
        self.assertRegex(log, r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d ")

    def test_late_preparation_is_announced_before_the_machine_moves(self):
        """2026-12-24 ウォーム: 条件入れに約2分かかり、150秒のドゥエルに間に合わなかった。動き出す前に知らせ、準備が済んだら解除を頼む。"""
        clk = Clock()
        cap = OfflineCarto(clk)
        orig = cap.set_tolerance
        cap.set_tolerance = lambda c: (clk.sleep(120.0) if cap.section >= 1 else None, orig(c))[1]       # 2段目の準備が遅い
        d = self.make(cap, clk)
        d.x_no_repeat.setChecked(True)
        err = self.go(d, clk)
        self.assertIsNone(err, d.said_log[-6:])
        late = [t for t in d.said_log if t.startswith("★準備が間に合いません")]
        self.assertEqual(len(late), 1, d.said_log)
        self.assertTrue(any(t.startswith("準備ができました。機械の送り停止を解除") for t in d.said_log))
        i_late = next(i for i, t in enumerate(d.said_log) if t.startswith("★準備が間に合いません"))
        i_start = max(i for i, t in enumerate(d.said_log) if t.startswith("機械の起動ボタンを押してください") or "測っています" in t)
        self.assertLess(i_late, i_start)

    def test_a_normal_preparation_says_nothing_about_being_late(self):
        clk = Clock()
        d = self.make(OfflineCarto(clk), clk)
        d.x_no_repeat.setChecked(True)
        self.go(d, clk)
        self.assertFalse(any("準備が間に合いません" in t for t in d.said_log))

    def test_angle_off_the_first_target_is_announced_before_the_machine_moves(self):
        import types
        clk = Clock()
        said = []
        cap = types.SimpleNamespace(status=lambda: {"state": "テストを完了しました"}, angle_text=lambda: "0.15255°", table=lambda: None)
        w = F.NoMachineWatch(cap, clock=clk.monotonic, sleep=clk.sleep, say=said.append)
        w.wait(first=0.0)
        self.assertTrue(said and said[0].startswith("★XR20 の角度が 0.15255°"), said)
        said.clear()
        cap.angle_text = lambda: "0.02000°"
        F.NoMachineWatch(cap, clock=clk.monotonic, sleep=clk.sleep, say=said.append).wait(first=0.0)
        self.assertEqual(said, [])

    def test_each_stage_start_asks_for_the_start_with_the_program_number(self):
        """2026-12-24: 段ごとに起動する（O7921 → 準備 → O7922）。各段で「機械の起動ボタンを押してください（プログラムは …）」と大きく出す。"""
        clk = Clock()
        cap = OfflineCarto(clk)
        d = self.make(cap, clk)
        d.x_no_repeat.setChecked(True)
        d.x_each.setChecked(True)
        d._mini_panel()
        shown = []
        orig = d._push_mini
        d._push_mini = lambda: (orig(), shown.append(d._mini.hands.text()))
        err = self.go(d, clk)
        self.assertIsNone(err, d.said_log[-6:])
        asks = [t for t in d.said_log if t.startswith("機械の起動ボタンを押してください")]
        self.assertEqual(len(asks), 2, d.said_log)
        self.assertIn("O7921", asks[0])
        self.assertIn("O7922", asks[1])
        self.assertTrue(any("O7922" in h and "機械の起動ボタン" in h for h in shown), shown)
        self.assertFalse(any("機械は 150 秒止まります" in t for t in d.said_log))       # 段のあいだのドゥエルは無い

    def test_wrong_overrun_direction_is_announced(self):
        """動き出しの最初の動きが + 側なら、機械の画面で見る所を出す（O7920 の頭が M98P7902 の可能性。2026-12-24）。窓は出さない。"""
        import types
        clk = Clock()
        said = []
        angles = iter(["0.00000°"] + ["0.00000°"] * 2 + ["-5.51000°"] * 3)
        cap = types.SimpleNamespace(status=lambda: {"state": "トリガー中"}, xr_text=lambda: next(angles), table=lambda: None)
        w = F.NoMachineWatch(cap, clock=clk.monotonic, sleep=clk.sleep, say=said.append)
        w.expect_negative_first = True
        with self.assertRaises(R.CartoError):
            w.wait(start_limit=5.0, first=None)
        self.assertTrue(any(t.startswith("★動き出しの向きが逆です") for t in said), said)
        said.clear()
        angles = iter(["0.00000°"] * 3 + ["3.90000°"] * 3)
        cap.xr_text = lambda: next(angles)
        w2 = F.NoMachineWatch(cap, clock=clk.monotonic, sleep=clk.sleep, say=said.append)
        w2.expect_negative_first = True
        with self.assertRaises(R.CartoError):
            w2.wait(start_limit=5.0)
        self.assertFalse(any("向きが逆" in t for t in said), said)

    def test_direction_warning_not_given_when_the_overrun_was_missed(self):
        """2026-12-24 261700 のウォーム: 読む間隔が空いて最初の -4° を見逃し、次の点（+1.7°）を「逆向き」と出した。見間違いは出さない。"""
        import types
        clk = Clock()
        said = []
        seq = iter(["0.00000°"] + ["0.00000°"] * 2 + ["-1.70000°"] * 4)
        def slow_status():
            clk.sleep(2.5)                                       # 画面を読むのに時間がかかり、1周が 3 秒以上
            return {"state": "トリガー中"}
        cap = types.SimpleNamespace(status=slow_status, xr_text=lambda: next(seq), table=lambda: None)
        w = F.NoMachineWatch(cap, clock=clk.monotonic, sleep=clk.sleep, say=said.append)
        w.expect_negative_first = True
        w.overrun_deg = 4.0
        with self.assertRaises(R.CartoError):
            w.wait(start_limit=30.0)
        self.assertFalse(any("向きが逆" in t for t in said), said)
        # 間隔が細かくても、行き過ぎ（4°）より小さい普通の点の動き（+1.7°）は判断しない
        said.clear()
        seq2 = iter(["0.00000°"] * 3 + ["-1.70000°"] * 4)
        cap2 = types.SimpleNamespace(status=lambda: {"state": "トリガー中"}, xr_text=lambda: next(seq2), table=lambda: None)
        w2 = F.NoMachineWatch(cap2, clock=clk.monotonic, sleep=clk.sleep, say=said.append)
        w2.expect_negative_first = True
        w2.overrun_deg = 4.0
        with self.assertRaises(R.CartoError):
            w2.wait(start_limit=6.0)
        self.assertFalse(any("向きが逆" in t for t in said), said)
        # 本当に逆（行き過ぎの大きさで +側）で、間隔も細かければ出す
        said.clear()
        seq3 = iter(["0.00000°"] * 3 + ["-5.51000°"] * 4)
        cap3 = types.SimpleNamespace(status=lambda: {"state": "トリガー中"}, xr_text=lambda: next(seq3), table=lambda: None)
        w3 = F.NoMachineWatch(cap3, clock=clk.monotonic, sleep=clk.sleep, say=said.append)
        w3.expect_negative_first = True
        w3.overrun_deg = 4.0
        with self.assertRaises(R.CartoError):
            w3.wait(start_limit=6.0)
        self.assertTrue(any("向きが逆" in t for t in said), said)

    def test_big_angle_display_jump_alone_is_not_a_direction(self):
        """2026-12-24 261700（会社PCの記録）: 大きい角度の表示は +4.57° と飛んだが、XR20 の読みは 0.00002° のまま＝機械は動いていない。向きの知らせは出さない。"""
        import types
        clk = Clock()
        said = []
        pos = iter(["0.00000°"] + ["+0.00004°"] * 2 + ["4.57485°"] * 3 + ["-0.10599°"] * 30)
        cap = types.SimpleNamespace(status=lambda: {"state": "トリガー中"}, angle_text=lambda: next(pos),
                                    xr_text=lambda: "0.00002°", table=lambda: None)
        w = F.NoMachineWatch(cap, clock=clk.monotonic, sleep=clk.sleep, say=said.append)
        w.expect_negative_first = True
        w.overrun_deg = 4.0
        with self.assertRaises(R.CartoError):
            w.wait(start_limit=20.0)
        self.assertFalse(any("向きが逆" in t for t in said), said)
        said.clear()                                              # XR20 の読みが読めない時は、判断しない（pos だけでは決めない）
        cap2 = types.SimpleNamespace(status=lambda: {"state": "トリガー中"}, angle_text=lambda: "4.57485°", xr_text=lambda: "", table=lambda: None)
        w2 = F.NoMachineWatch(cap2, clock=clk.monotonic, sleep=clk.sleep, say=said.append)
        w2.expect_negative_first = True
        w2.overrun_deg = 4.0
        with self.assertRaises(R.CartoError):
            w2.wait(start_limit=5.0)
        self.assertFalse(any("向きが逆" in t for t in said), said)

    def test_start_angle_trail_is_logged_once(self):
        """動き出しの角度の読みを、後で見間違いを調べられるよう1行だけ記録に出す（2026-12-24）。"""
        import types
        clk = Clock()
        said = []
        seq = iter(["0.00000°"] * 2 + ["3.95000°"] * 2 + ["-0.02000°"] * 40)
        cap = types.SimpleNamespace(status=lambda: {"state": "トリガー中"}, xr_text=lambda: next(seq), table=lambda: None)
        w = F.NoMachineWatch(cap, clock=clk.monotonic, sleep=clk.sleep, say=said.append)
        w.expect_negative_first = True
        w.overrun_deg = 4.0
        with self.assertRaises(R.CartoError):
            w.wait(start_limit=30.0)
        lines = [t for t in said if t.startswith("動き出しの角度の読み")]
        self.assertEqual(len(lines), 1, said)
        self.assertIn("+3.95", lines[0])
        self.assertFalse(any("向きが逆" in t for t in said), said)

    def test_no_repeat_machineless_wheel_and_worm_only(self):
        """RBS は再現性が無い（2026-12-23 ゆうさん）。機械につながず、ホイール→ウォームだけ測って保存する。"""
        clk = Clock()
        cap = OfflineCarto(clk)
        d = self.make(cap, clk)
        d.x_no_repeat.setChecked(True)
        d.s_wheel.setValue(10); d.s_span.setValue(10); d.s_div.setValue(10)
        self.assertEqual([n for _, n in d.kinds()], ["ホイール", "ウォーム"])
        self.assertEqual(len(d.titles()), 2)
        self.assertEqual(sum(F.point_total(c) for c in d.sections()), 96)          # 74 + 22
        self.assertNotIn("repeat", [d._stage_key(i) for i, _ in d.kinds()])
        err = self.go(d, clk)
        self.assertIsNone(err, d.said_log[-6:])
        self.assertEqual(cap.saved, d.titles())
        self.assertEqual(len(cap.saved), 2)
        d._connect.assert_not_called()
        d._send_data.assert_not_called()
        self.assertFalse(d.e_rpos.isEnabled())
        self.assertTrue(d.settings["carto_no_repeat"])

    def test_failure_stops_and_keeps_saved(self):
        clk = Clock()
        cap = OfflineCarto(clk, fail_section=1)
        d = self.make(cap, clk)
        err = self.go(d, clk)
        self.assertEqual(cap.saved, d.titles()[:1])                  # ホイールは保存済み、ウォームで止まる
        d._connect.assert_not_called()

    def test_tilt_is_refused(self):
        clk = Clock()
        d = self.make(OfflineCarto(clk), clk)
        d.c_kind.setCurrentText("傾斜")
        d.x_offline.setChecked(True)
        err = self.go(d, clk)
        self.assertTrue(any("回転だけ" in t for t in d.said_log), d.said_log)
        d._connect.assert_not_called()

    def test_carto_failure_ends_the_wait_instead_of_waiting_an_hour(self):
        clk = Clock()
        w = F.NoMachineWatch(types_status("テストが失敗しました"), clock=clk.monotonic, sleep=clk.sleep)
        self.assertEqual(w.wait(start_limit=3600.0), "switch")
        self.assertLess(clk.t, 5.0)
        w = F.NoMachineWatch(types_status("Data loss"), clock=clk.monotonic, sleep=clk.sleep)
        self.assertEqual(w.wait(start_limit=3600.0), "switch")

    def test_no_start_in_limit_raises(self):
        clk = Clock()
        w = F.NoMachineWatch(types_status("オーバーランを待っています"), clock=clk.monotonic, sleep=clk.sleep)
        with self.assertRaises(R.CartoError) as cm:
            w.wait(start_limit=100.0)
        self.assertEqual(cm.exception.kind, "not_started")

    def test_table_points_reads_last_target_with_a_value(self):
        """2026-12-24 オークマ: 画面は 61 点まで取れていたのに、アプリは 0/74 のまま。CARTO の表から数える。"""
        cells = ["実行番号 (1 回中)", "1", "1", "1", "1", "1", "1", "ターゲット番号 (74 個中)", "57", "58", "59", "60", "61", "62",
                 "方向", "ターゲット (°)", "170.00000", "160.00000", "CTC (μrad)", "-627.8", "-642.8", "-669.4", "-707.5", "-762.2"]
        self.assertEqual(F.table_points(cells), 61)
        self.assertEqual(F.table_points(None), 0)
        self.assertEqual(F.table_points(["何か", "別の表"]), 0)

    def test_table_points_reads_the_real_column_layout(self):
        """2026-12-24 会社PCで読んだ実際の並び: ヘッダーの行名4つのあと、点ごとに 実行番号・ターゲット番号・ターゲット・CTC の4つ。"""
        cells = ["実行番号 (1 回中)", "方向", "ターゲット (°)", "CTC (µrad)",
                 "1", "20", "190.00000", "-71.8", "1", "21", "200.00000", "-69.0", "1", "22", "210.00000", "-67.9",
                 "1", "23", "220.00000"]                                   # 23 番目はまだ CTC が無い
        self.assertEqual(F.table_points(cells), 22)
        self.assertEqual(F.table_points(["実行番号", "1", "3", "30.00000", "-25.9"]), 3)

    def _watch_with_table(self, tables):
        import types
        clk = Clock()
        said, it = [], iter(tables)
        cur = [tables[0]]
        cap = types.SimpleNamespace(status=lambda: {"state": "オーバーランを待っています"},
                                    table=lambda: cur[0])
        w = F.NoMachineWatch(cap, clock=clk.monotonic, sleep=clk.sleep, say=said.append)
        counts = []

        def tick(n):
            counts.append(n)
            if clk.t > 130:
                cur[0] = tables[-1]
        return w, clk, said, counts, tick, cur

    def test_no_false_alarm_when_the_table_has_points(self):
        base = ("ターゲット番号", "1", "CTC", "")
        got = ("ターゲット番号", "1", "2", "CTC", "-1.0", "-2.0")
        w, clk, said, counts, tick, cur = self._watch_with_table([base, got])
        cur[0] = got                       # 始まる前の表と違う＝点が入った、のあとで比べる
        w._table = lambda: cur[0]
        first = [True]
        orig = w._table

        def table():
            if first[0]:
                first[0] = False
                return base
            return got
        w._table = table
        with self.assertRaises(R.CartoError):
            w.wait(start_limit=200.0, on_tick=lambda n: counts.append(n))
        self.assertEqual(said, [])         # 点が入っているのに「まだ点が取れていません」と言わない
        self.assertIn(2, counts)

    def test_table_that_cannot_be_counted_is_written_to_the_log_once(self):
        import types
        clk = Clock()
        said = []
        seq = [("a",), ("x", "y", "z")]
        cap = types.SimpleNamespace(status=lambda: {"state": "ターゲットに移動しています"}, table=lambda: seq[0 if clk.t < 5 else 1])
        w = F.NoMachineWatch(cap, clock=clk.monotonic, sleep=clk.sleep, say=said.append)
        with self.assertRaises(R.CartoError):
            w.wait(start_limit=30.0)
        self.assertEqual(len([t for t in said if "表の読み方が合っていません" in t]), 1)
        self.assertIn("x | y | z", said[0])

    def test_alarm_when_the_table_never_changes(self):
        w, clk, said, counts, tick, cur = self._watch_with_table([("a",), ("a",)])
        with self.assertRaises(R.CartoError):
            w.wait(start_limit=200.0)
        self.assertTrue(said and "まだ点が取れていません" in said[0])


def types_status(text):
    import types
    return types.SimpleNamespace(status=lambda: {"state": text})



class TestNoRepeatImport(unittest.TestCase):
    def test_wheel_and_worm_only_loads_as_rotary_division_without_repeat(self):
        """再現性の無い型式（RBS）: ホイールとウォームの2本だけ取り込んで、分割として画面に出る（再現性の欄は空）。"""
        import copy
        import shutil
        from nd287_app import gui
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        from tests.test_carto_import import WHEEL, WORM_OLD
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            st = copy.deepcopy(DEFAULTS)
            st.update(focas_auto_find=False, save_root=str(t / "save"), bs_save_root="", webapp_sync_enabled=False,
                      user_rotary_csv=str(t / "r.csv"), user_tilt_csv=str(t / "t.csv"),
                      user_rotary_repeat_csv=str(t / "rr.csv"), user_tilt_repeat_csv=str(t / "tr.csv"))
            win = gui.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
            try:
                worm = t / WHEEL.name.replace("ホイール", "ウォーム")
                shutil.copy(WORM_OLD, worm)
                with mock.patch.object(QtWidgets.QMessageBox, "warning", side_effect=AssertionError("取り込めなかった")):
                    win.load_carto([str(WHEEL), str(worm)])
                self.assertEqual(win.mode_combo.currentText(), "回転分割")
                self.assertEqual(len(win.data["wheel_ccw"][0]), 37)
                self.assertEqual(len(win.data["worm_cw"][0]), 11)
                self.assertTrue(win.has_view_data())
            finally:
                win.close()
                app.sendPostedEvents(None, __import__("PySide6.QtCore", fromlist=["QEvent"]).QEvent.Type.DeferredDelete)


class TestAutoNoRepeat(unittest.TestCase):
    """登録に再現性が無い型式（RBS）は、通しの窓の「再現性は測らない」に自動で印が付く（人が付けた・外した印は触らない）。"""

    def make_main(self, t):
        import copy
        from nd287_app import gui
        from nd287_app.nd287 import DummyDevice
        from nd287_app.settings import DEFAULTS
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        st = copy.deepcopy(DEFAULTS)
        st.update(focas_auto_find=False, save_root=str(t / "save"), bs_save_root="", webapp_sync_enabled=False,
                  user_rotary_csv=str(t / "r.csv"), user_tilt_csv=str(t / "t.csv"),
                  user_rotary_repeat_csv=str(t / "rr.csv"), user_tilt_repeat_csv=str(t / "tr.csv"))
        win = gui.MainWindow(DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        self.addCleanup(win.close)
        win.e_model.setText("RBS-250")
        return win

    def test_registration_without_repeat_ticks_and_with_repeat_unticks(self):
        from nd287_app import kind_runtime as KR
        with tempfile.TemporaryDirectory() as d:
            win = self.make_main(Path(d))
            win.e_model.setText("XYZ-100")                                # RBS は型式で決まる（下の試験）。ここは登録で決まる型式
            win.show_carto_run()
            dlg = win._carto_run
            self.assertFalse(dlg.x_no_repeat.isChecked())
            no = {"測定の種類": "セミ・モーター", "ホイール刻み": 10}
            yes = dict(no, ブロック数=4, 回数=7, 再現開始=0, 再現終了=270)
            with mock.patch.object(KR, "resolve", lambda *a, **k: (no, {}, "")):
                win._carto_pull_main()
            self.assertTrue(dlg.x_no_repeat.isChecked())
            with mock.patch.object(KR, "resolve", lambda *a, **k: (yes, {}, "")):
                win._carto_pull_main()                                    # 自動で付けた印は、再現のある型式へ変えると外れる
            self.assertFalse(dlg.x_no_repeat.isChecked())
            dlg.x_no_repeat.setChecked(True)                              # 人が付けた印は、登録に再現があっても外さない
            with mock.patch.object(KR, "resolve", lambda *a, **k: (yes, {}, "")):
                win._carto_pull_main()
            self.assertTrue(dlg.x_no_repeat.isChecked())
            with mock.patch.object(KR, "resolve", lambda *a, **k: (None, None, "")):
                win._carto_pull_main()                                    # 登録が無い・決まらない: 触らない
            self.assertTrue(dlg.x_no_repeat.isChecked())


    def test_rbs_is_no_repeat_even_if_registration_has_repeat(self):
        """2026-12-24 会社PC: RBS-250 の登録に 再現4か所×7回 が残っていて、印が付かず再現性の段が出ていた。型式 RBS は登録に関わらず付ける。"""
        from nd287_app import gui
        from nd287_app import kind_runtime as KR
        self.assertTrue(gui.no_repeat_model("RBS-250"))
        self.assertTrue(gui.no_repeat_model(" rbs-160K,H"))
        self.assertFalse(gui.no_repeat_model("RTT-457,WB"))
        self.assertFalse(gui.no_repeat_model(""))
        with tempfile.TemporaryDirectory() as d:
            win = self.make_main(Path(d))
            win.show_carto_run()
            dlg = win._carto_run
            yes = {"測定の種類": "セミ・モーター", "ホイール刻み": 10, "ブロック数": 4, "回数": 7, "再現開始": 0, "再現終了": 270}
            with mock.patch.object(KR, "resolve", lambda *a, **k: (yes, {}, "")):
                win._carto_pull_main()
            self.assertTrue(dlg.x_no_repeat.isChecked())
            self.assertEqual([n for _, n in dlg.kinds()], ["ホイール", "ウォーム"])
            with mock.patch.object(KR, "resolve", lambda *a, **k: (None, None, "")):
                win._carto_pull_main()                                    # 登録が無くても RBS は付いたまま
            self.assertTrue(dlg.x_no_repeat.isChecked())


from pathlib import Path   # noqa: E402

class TestOfflineScreen(unittest.TestCase):
    """つながない時の窓の見え方（2026-12-23 絵の見直し）: 回転では傾斜の欄を出さない・右上は「つながない」・押しても何も起きないリセットは出さない。"""

    def make(self):
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        d = D.CartoRunDialog(None, {"carto_wait": "dwell"}, "RBS-250", "100001")
        self.addCleanup(d.close)
        d.c_kind.setCurrentText("回転")
        d.show()
        return d

    def test_rotation_hides_tilt_rows(self):
        d = self.make()
        self.assertTrue(d._f2.isRowVisible(d._tilt_row) is False)
        self.assertFalse(d._f3.isRowVisible(d._feed_row))
        d.c_kind.setCurrentText("傾斜")
        self.assertTrue(d._f2.isRowVisible(d._tilt_row))
        self.assertTrue(d._f3.isRowVisible(d._feed_row))

    def test_no_repeat_hides_repeat_rows(self):
        d = self.make()
        self.assertTrue(d._f2.isRowVisible(d._rep_rows[0]))
        d.x_no_repeat.setChecked(True)
        self.assertFalse(d._f2.isRowVisible(d._rep_rows[0]))
        self.assertFalse(d._f2.isRowVisible(d._rep_rows[1]))

    def test_offline_chip_and_reset(self):
        d = self.make()
        self.assertFalse(d.b_reset.isHidden())
        d.x_offline.setChecked(True)
        self.assertTrue(d.b_reset.isHidden())
        self.assertFalse(d.lbl_reset_hint.isHidden())
        self.assertIn("つながない", d._chip_text(""))
        said = []
        d.said.connect(said.append)
        d.reset_now()                                           # 小さい画面のリセットから来ても、機械には触らない
        self.assertTrue(any("操作盤でリセット" in t for t in said))
        d.x_offline.setChecked(False)
        self.assertFalse(d.b_reset.isHidden())
        self.assertTrue(d.lbl_reset_hint.isHidden())


if __name__ == "__main__":
    unittest.main()
