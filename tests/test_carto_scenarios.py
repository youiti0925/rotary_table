# -*- coding: utf-8 -*-
"""2026-12-21 に18号機で出た不具合を、偽の機械の通し（tests/test_carto_whole.py の World）で1件ずつ起こす。
各件: 「直す前の動き」に戻すと落ちる（再現した）→ 直した版では通る。直す前に戻すのは、その直しだけを元の動きにする差し替え。"""
import contextlib
import subprocess
import types
import unittest
from unittest import mock

from nd287_app import carto_dialog as D, carto_flow as F, carto_reset, carto_run as R, experiment_ops as E, focas_client, xr_jog
from tests.test_carto_whole import Base, Err, FakeCap, FakeClient, World, wrap


class Scenario(Base):
    def run_case(self, world, broken=None, setup=None, **kw):
        d = self.make(world)
        if setup:
            setup(d, world)
        ctx = broken() if broken else contextlib.nullcontext()
        with ctx:
            err = self.start(d, world, **kw)
        return d, err

    def complete(self, d, w):
        return w.saved == d.titles()


# ---- 1 起動の待ち5秒で切れる ----------------------------------------------------------------
class TimeoutClient(FakeClient):
    """本物のクライアントと同じに、命令の所要時間が打ち切り（DEFAULT_TIMEOUTS）を超えたら時間切れにする。"""
    def call(self, cmd, args=None, **kw):
        w = self.w
        r = w.call(cmd, args)
        if cmd == "cycle_start":
            hold = float((args or {}).get("hold", 0.5))
            took = hold + (0.3 if r.get("started") else 5.0)         # ヘルパーは動き出さなければ最大5秒見る
            limit = focas_client.DEFAULT_TIMEOUTS.get(cmd, focas_client.DEFAULT_TIMEOUTS["default"])
            if took > limit:
                raise Err("timeout", f"{cmd} が {limit} 秒で切れました")
        return r


class T1StartTimeout(Scenario):
    def go(self, broken):
        w = World()
        w.st_refused = 1                                      # 1回目は受け付けられない（5秒待つ）
        d = self.make(w)
        d._connect = lambda: TimeoutClient(w)
        ctx = mock.patch.dict(focas_client.DEFAULT_TIMEOUTS, {"cycle_start": 5}) if broken else contextlib.nullcontext()
        with ctx:
            self.start(d, w)
        return d, w

    def test_before_fix_times_out(self):
        d, w = self.go(True)
        self.assertFalse(self.complete(d, w))

    def test_after_fix_goes_through(self):
        d, w = self.go(False)
        self.assertTrue(self.complete(d, w), d.said_log[-4:])


# ---- 2 シングルブロック等が入ったまま起動 -------------------------------------------------
class T2SingleBlock(Scenario):
    def go(self, broken):
        w = World()
        w.sbk = True
        orig = World.call

        def call(cmd, args=None, **kw):
            if cmd == "cycle_start" and w.sbk:
                w.started_with_sbk = True
            return orig(w, cmd, args, **kw)
        w.call = call
        w.started_with_sbk = False
        ctx = mock.patch.object(E, "run_flags", lambda client: ([], False, {})) if broken else contextlib.nullcontext()
        d = self.make(w)
        with ctx:
            err = self.start(d, w)
        return d, w, err

    def test_before_fix_starts_in_single_block(self):
        d, w, err = self.go(True)
        self.assertTrue(w.started_with_sbk)

    def test_after_fix_does_not_start_and_says_why(self):
        d, w, err = self.go(False)
        self.assertFalse(w.started_with_sbk)
        self.assertIn("シングルブロック", str(err))


# ---- 3 普通に始める時のリセット（と準備の止まりでのリセット） -------------------------------
class T3NoResetOnNormalStart(Scenario):
    def test_before_fix_reset_and_moved_machine(self):
        w = World()
        w.pos0 = -40.0
        d = self.make(w)

        def old_require_zero(client, axis, say):
            carto_reset.ensure_zero(client, axis, 7920, say, lambda data: (w.sent.__setitem__(7920, data) or True, "ok"), lambda: (True, "ok"))
        def old_reset(client, say=lambda t: None):                  # 直す前: リセット状態でも必ず cnc_reset を送っていた
            client.call("reset", {"approved": True})
            return True, "リセットしました"
        with mock.patch.object(carto_reset, "require_zero", old_require_zero), mock.patch.object(carto_reset, "reset", old_reset):
            self.start(d, w)
        self.assertIn("reset", w.calls)

    def test_after_fix_no_reset_no_start_when_not_at_zero(self):
        w = World()
        w.pos0 = -40.0
        d = self.make(w)
        self.start(d, w)
        self.assertNotIn("reset", w.calls)
        self.assertNotIn("cycle_start", w.calls)

    def test_after_fix_no_reset_when_stopped_during_preparation(self):
        w = World()
        d = self.make(w)
        with mock.patch.object(FakeCap, "recover_home", side_effect=R.CartoError("screen", "CARTO が始められる画面ではありません")):
            self.start(d, w)
        self.assertNotIn("reset", w.calls)
        self.assertNotIn("cycle_start", w.calls)

    def test_after_fix_normal_run_never_resets(self):
        w = World()
        d = self.make(w)
        self.start(d, w)
        self.assertTrue(self.complete(d, w))
        self.assertNotIn("reset", w.calls)


# ---- 5 XR20 カウンターの古い値でジョグが一周 / 6 光量低下を光OKと読む --------------------------
class JogWorld(World):
    """本物の CaptureJog（ボタンの押し分け・カウンターの読み方）をつなぐ。光は 1.5° 以内で OK・4° 以内は光量低下。"""
    stale_counter = False

    def cap_status(self):
        e = abs(wrap(self.counter - self.base0 - self.angle()))
        laser = "OK" if e < 1.5 else "光量低下" if e < 4.0 else "光線遮断"
        return {"message": "", "state": self.state, "xr20": self.xr20, "laser": laser}


class JogCap(FakeCap):
    def start(self, timeout=180):
        super().start(timeout)
        if not self.w.light_ok():
            self.w.bad_start = True                          # 光が弱いまま測り始めた

    def align_jog(self, dump_path=None):
        w = self.w
        stale = w.stale_counter
        frozen = f"{w.counter:.2f}°"

        class Counter:
            name = frozen                                  # 探した時の写し
            def current_name(s):
                return f"{w.counter:.2f}°"
        if stale:
            Counter.current_name = None                     # 直す前: 写しの名前を読む

        class Btn:
            def __init__(s, sign, ident):
                s.sign, s.auto_id = sign, ident
            def click(s):
                w.counter += 0.5 * s.sign
                w.clk.sleep(0.25)
            def rect(s):
                return (0, 0, 10, 10) if s.sign > 0 else (20, 0, 30, 10)
        cj = R.CaptureJog(self, Btn(1, "CW"), Btn(-1, "CCW"), Counter(), Btn(1, "sCW"), Btn(-1, "sCCW"))
        if stale:
            cj.counter = types.SimpleNamespace(name=frozen)
        return cj


class T5T6Jog(Scenario):
    def go(self, stale=False, weak_ok=False):
        w = JogWorld()
        w.stale_counter = stale
        w.bad_start = False
        d = self.make(w)
        d._capture = lambda settle: JogCap(w)

        def press_hold(x, y, seconds, until=None, **kw):
            sign = 1 if x < 15 else -1
            amount, cur = 0.5 * xr_jog.K_START * seconds * seconds, 0.0         # 実機は思ったより回らない（読みが古いと追い切れない）
            while cur < amount:
                step = min(0.3, amount - cur)
                w.counter += sign * step
                cur += step
                if until and until():
                    break
            w.clk.sleep(seconds)
        patches = [mock.patch.object(R.U, "press_hold", press_hold)]
        if weak_ok:                                          # 直す前: 光量低下を光 OK と読む
            patches.append(mock.patch.object(R, "light_good", lambda laser: "遮断" not in str(laser or "")))
        restore = [p.start() for p in patches]
        self.addCleanup(lambda: [p.stop() for p in patches])
        w.counter = w.base0 + 0.0                           # 0° で光が合っている。ここから開始角（-40°）の分だけ動かす
        self.start(d, w)
        for p in patches:
            p.stop()
        return d, w

    def test_5_before_fix_stale_counter_keeps_turning_or_stops_without_finishing(self):
        d, w = self.go(stale=True)
        self.assertFalse(self.complete(d, w))
        self.assertLess(abs(w.counter - w.base0), 360.0)       # 一周はしない（止まる）

    def test_5_after_fix_follows_the_live_counter_and_finishes(self):
        d, w = self.go()
        self.assertTrue(self.complete(d, w), d.said_log[-5:])
        self.assertFalse(w.bad_start)

    def test_6_before_fix_weak_light_counts_as_ok_and_starts_weak(self):
        d, w = self.go(weak_ok=True)
        self.assertTrue(w.bad_start)

    def test_6_after_fix_waits_for_real_light(self):
        d, w = self.go()
        self.assertFalse(w.bad_start)


# ---- 8 条件が足りないまま始める・窓に機番と末尾 ------------------------------------------------
class T8Names(Scenario):
    def test_before_fix_goes_on_to_carto_without_names(self):
        w = World()
        d = self.make(w)
        d.c_loop.setCurrentIndex(0)                           # 指定なし
        d.missing_names = lambda: []                          # 直す前: 点検が無い
        self.start(d, w)
        self.assertGreaterEqual(w.section, 0)                 # CARTO に条件を入れ始めた

    def test_after_fix_does_not_touch_carto_or_machine(self):
        w = World()
        d = self.make(w)
        d.c_loop.setCurrentIndex(0)
        self.start(d, w)
        self.assertEqual(w.section, -1)
        self.assertNotIn("cycle_start", w.calls)
        self.assertTrue(any("始めません" in s for s in d.said_log))

    def test_window_shows_machine_and_tail(self):
        w = World()
        d = self.make(w)
        self.assertEqual(d.e_machine.text(), "266492")
        self.assertIn("TY", d.lbl_suffix.text())
        self.assertTrue(d.titles()[0].startswith("RT-283,F_266492TY"))


# ---- 9 XR20 の表示が Ok でもリファレンスを必ず取る ----------------------------------------------
class T9Reference(Scenario):
    def go(self, broken):
        w = World()
        d = self.make(w)
        if broken:                                            # 直す前: force を渡さない＝表示が Ok ならリファレンスを飛ばす
            orig = FakeCap.reference

            def old(self_, force=False, **kw):
                if not force and "リファレンス" not in self_.w.cap_status().get("xr20", ""):
                    return False
                return orig(self_, **kw)
            ctx = mock.patch.object(FakeCap, "reference", lambda self_, **kw: old(self_, force=False))
        else:
            ctx = contextlib.nullcontext()
        with ctx:
            self.start(d, w)
        return d, w

    def test_before_fix_skips_reference_when_display_is_ok(self):
        d, w = self.go(True)
        self.assertEqual(w.referenced, 0)

    def test_after_fix_reference_is_always_taken(self):
        d, w = self.go(False)
        self.assertGreaterEqual(w.referenced, 1)


# ---- 10 開始角の長い待ちを切り替えと読み違える ---------------------------------------------------
class T10LongDwell(Scenario):
    def go(self, old_watch):
        w = World()
        w.arm_times = []
        d = self.make(w)
        orig_set = FakeCap.set_targets

        def set_targets(self_, c):
            w.arm_times.append((w.clk.t, w.start_t))
            return orig_set(self_, c)
        FakeCap.set_targets = set_targets
        self.addCleanup(lambda: setattr(FakeCap, "set_targets", orig_set))
        if old_watch:
            src = subprocess.run(["git", "show", "005934c^:nd287_app/carto_flow.py"], capture_output=True, text=True,
                                 cwd=__file__.rsplit("/tests/", 1)[0]).stdout
            mod = types.ModuleType("nd287_app.carto_flow_old")
            mod.__package__ = "nd287_app"
            exec(compile(src, "carto_flow_old", "exec"), mod.__dict__)

            def watch(client, say):
                wt = mod.MachineWatch(client, clock=w.clk.monotonic, sleep=w.clk.sleep, say=say)
                wt.axis = "Z"
                return wt
            d._watch = watch
        self.start(d, w)
        return d, w

    def second_armed_after_hold(self, w):
        if len(w.arm_times) < 2 or w.arm_times[1][1] is None:
            return False
        t, t0 = w.arm_times[1]
        return t - t0 >= World.HOLD

    def test_before_fix_treats_the_start_angle_wait_as_a_switch(self):
        d, w = self.go(True)
        self.assertFalse(self.second_armed_after_hold(w) and self.complete(d, w))

    def test_after_fix_waits_for_the_points(self):
        d, w = self.go(False)
        self.assertTrue(self.second_armed_after_hold(w))
        self.assertTrue(self.complete(d, w), d.said_log[-4:])


# ---- 途中で止めて失敗段だけ / 0° 戻しをアプリが自分で -----------------------------------------------
class TestAngleOnlyJudgement(unittest.TestCase):
    """ゆうさん 2026-12-21「角度さえ見てればいい・リファレンスしたら0になる」。"""

    def test_angle_matches(self):
        from nd287_app.carto_dialog import angle_matches
        self.assertTrue(angle_matches(-40.3, -40.0))
        self.assertTrue(angle_matches(320.2, -40.0))        # 360° の違いは同じ角度
        self.assertFalse(angle_matches(-35.0, -40.0))
        self.assertFalse(angle_matches(None, -40.0))

    def test_weak_light_text_but_angle_ok_goes_on(self):
        """光の表示が「光量低下」のままでも、カウンターが機械の角度（リファレンス後 0 基準）に合っていれば先へ進む。"""
        from nd287_app import carto_dialog as D

        from unittest import mock
        from nd287_app import experiment_ops as E

        class Cap:
            def reference(s, force=False): return True
            def status(s): return {"laser": "光量低下", "xr20": "接続"}
            def align_jog(s, dump_path=None):
                class J:
                    def read(j): return -40.2
                return J()
        log = []
        with mock.patch.object(E, "select_program", lambda c, n: (True, "")), \
                mock.patch.object(E, "start_with_retry", lambda *a, **k: (True, "")), \
                mock.patch.object(D, "wait_reset", lambda c, **k: (True, "")):
            D.align_to_start(None, Cap(), 7921, -40.0, log.append, sleep=lambda s: None,
                             jog_follow=lambda j, t, **k: (True, 0.2, 5.0))
        self.assertTrue(any("カウンターが機械の角度に合って" in str(x) for x in log))


if __name__ == "__main__":
    unittest.main()


class TestPreparedSkip(Scenario):
    """プログラムが機械にもう入っているとき（2026-12-21 ゆうさん「用意されてたらスキップする機能あるの？」）。窓の「始める」から保存まで、偽の機械で。"""

    def run_with(self, states):
        from unittest import mock
        w = World()
        d = self.make(w)
        sent_by_fake = d._send_data                  # 本物の _send_data を使う。送りに進んだら（控えを取りに行ったら）偽の送りへ
        real = D.CartoRunDialog._send_data

        class WentToSend(Exception):
            pass

        def send(client, data, nums, number):
            with mock.patch.object(D.focas_ops, "inspect_programs", lambda *a, **k: dict(states)), \
                    mock.patch.object(D.focas_backup, "take_backup", side_effect=WentToSend()):
                try:
                    return real(d, client, data, nums, number)
                except WentToSend:
                    return sent_by_fake(client, data, nums, number)
        d._send_data = send
        err = self.start(d, w)
        return w, d, err

    def test_same_content_is_skipped_and_run_goes_through(self):
        w, d, err = self.run_with({7920: "same"})
        self.assertIsNone(err, d.said_log[-5:])
        self.assertEqual(w.sent_log.count("measure"), 0)             # 測定プログラムは送っていない
        self.assertTrue(any("送りません" in t for t in d.said_log))
        self.assertEqual(len(w.saved), len(d.titles()))              # それでも最後まで測って保存した

    def test_partly_different_is_sent(self):
        w, d, err = self.run_with({7920: "same", 7921: "app_old"})
        self.assertIsNone(err, d.said_log[-5:])
        self.assertEqual(w.sent_log.count("measure"), 1)
        self.assertFalse(any("送りません" in t for t in d.said_log))
        self.assertEqual(len(w.saved), len(d.titles()))

    def test_all_different_is_sent(self):
        w, d, err = self.run_with({7920: "app_old"})
        self.assertIsNone(err, d.said_log[-5:])
        self.assertEqual(w.sent_log.count("measure"), 1)


class TestAutoRetryOnce(Scenario):
    """測定ミス（CARTO の失敗）はその段だけ自動で1回測り直す。保存済みの段は測り直さない。2回目も失敗なら止めて知らせる（2026-12-21 ゆうさん「再測定は1回だけ・失敗した項目だけ」）。"""

    def test_one_failure_is_remeasured_once_and_only_that_section(self):
        w = World()
        w.fail_state_at_section = 1                      # ウォームで失敗（最初の1回だけ起きる）
        d = self.make(w)
        err = self.start(d, w)
        self.assertIsNone(err, d.said_log[-5:])
        self.assertEqual(w.saved, d.titles())              # 全部保存。ホイールは1回だけ（測り直していない）
        self.assertEqual(len(w.saved), len(set(w.saved)))
        self.assertTrue(any("自動で1回測り直します" in t for t in d.said_log))
        self.assertEqual(w.sent_log.count("measure"), 2)    # 残りだけのプログラムを送り直した（全部ではない）
        self.assertEqual(sum(1 for t in d.said_log if "自動で1回測り直します" in t), 1)

    def test_second_failure_stops_and_does_not_repeat(self):
        w = World()
        w.fail_if = lambda x: (x.sent_log.count("measure") == 1 and x.section == 1) or (x.sent_log.count("measure") == 2 and x.section == 0)
        d = self.make(w)
        err = self.start(d, w)
        self.assertIsNotNone(err)
        self.assertEqual(w.saved, [d.titles()[0]])
        self.assertEqual(sum(1 for t in d.said_log if "自動で1回測り直します" in t), 1)     # 3回目はしない
        self.assertTrue(any("これ以上は繰り返さず止めます" in t for t in d.said_log))

    def test_stopped_by_person_is_not_retried(self):
        w = World()
        w.fail_state_at_section = 1
        d = self.make(w)
        d._stop.set()
        err = self.start(d, w)
        self.assertFalse(any("自動で1回測り直します" in t for t in d.said_log))


class TestRemeasureOnlyOutOfSpec(Scenario):
    """規格から外れた段だけ、1回だけ測り直す。合格の段は測り直さない（2026-12-21 ゆうさん）。"""

    def full_run(self):
        w = World()
        d = self.make(w)
        self.assertIsNone(self.start(d, w), d.said_log[-4:])
        self.assertEqual(len(w.saved), 3)
        return w, d

    def retry(self, w, d):
        restore = R_patch(w)
        try:
            import os, tempfile
            cwd = os.getcwd(); os.chdir(tempfile.mkdtemp())
            from unittest import mock
            from nd287_app import carto_app
            with mock.patch.object(carto_app, "open_explore", lambda **k: None), mock.patch.object(carto_app, "open_capture", lambda **k: None), \
                    mock.patch.object(carto_app, "close_all", lambda **k: None):
                d.retry_ng()
            os.chdir(cwd)
        finally:
            restore()

    def test_only_the_out_of_spec_section_is_remeasured_once(self):
        w, d = self.full_run()
        d.judge = lambda: {"ウォーム"}
        self.retry(w, d)
        self.assertEqual(w.saved[3:], [d.titles()[1]])             # ウォームだけ増えた（ホイール・再現性は測り直さない）
        self.assertTrue(any("規格から外れた段だけ測り直します: ウォーム" in t for t in d.said_log))
        n = len(w.saved)
        self.retry(w, d)                                           # まだ外れている: 2回目は繰り返さず知らせる
        self.assertEqual(len(w.saved), n)
        self.assertTrue(any("すでに1回測り直しました" in t for t in d.said_log))

    def test_nothing_out_of_spec_measures_nothing(self):
        w, d = self.full_run()
        d.judge = lambda: set()
        self.retry(w, d)
        self.assertEqual(len(w.saved), 3)
        self.assertTrue(any("測り直しは要りません" in t for t in d.said_log))

    def test_not_judged_yet_measures_nothing(self):
        w, d = self.full_run()
        d.judge = None
        self.retry(w, d)
        self.assertEqual(len(w.saved), 3)
        self.assertTrue(any("まだ判定できません" in t for t in d.said_log))


def R_patch(w):
    from tests.test_carto_whole import patch_time
    return patch_time(w.clk)


class TestWindowShowsMachineRow(unittest.TestCase):
    """窓を開いたとき、機番の入力欄と「末尾…」ボタンが本当に見える（2026-12-21: 2列に並べ直す処理が、横並びの行を落として、機番も末尾ボタンも出ていなかった）。"""

    def test_machine_field_and_suffix_button_are_visible(self):
        from PySide6 import QtWidgets
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        d = D.CartoRunDialog(None, {}, "RT-283,F", "117073")
        try:
            d.resize(1120, 560)
            d.show()
            QtWidgets.QApplication.instance().processEvents()
            for name in ("e_machine", "b_suffix", "lbl_suffix"):
                w = getattr(d, name)
                self.assertTrue(w.isVisible(), name)
                self.assertGreater(w.width(), 4, name)
        finally:
            d.close()
            d.deleteLater()
