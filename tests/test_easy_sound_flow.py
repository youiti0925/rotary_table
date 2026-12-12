# -*- coding: utf-8 -*-
"""音で知らせる・手順の数え方・機械を読んで自動で次へ（2026-12-12 操作性の案 8・9・4）。Qt なし。"""
import unittest

from nd287_app import easy_flow, easy_sound


class TestSound(unittest.TestCase):
    def test_play_logs_only_and_respects_setting(self):
        log = []
        self.assertTrue(easy_sound.play("done", {"easy_sound": True}, log))
        self.assertEqual(log, ["done"])
        self.assertFalse(easy_sound.play("done", {"easy_sound": False}, log))
        self.assertFalse(easy_sound.play("nope", None, log))
        self.assertEqual(log, ["done"])

    def test_patterns_are_distinct(self):
        seqs = [tuple(v) for v in easy_sound.PATTERNS.values()]
        self.assertEqual(len(seqs), len(set(seqs)))

    def test_stop_rings_once_per_text(self):
        w = easy_sound.Watcher()
        self.assertEqual(w.feed(0, stop_text="赤い"), "stop")
        self.assertIsNone(w.feed(1, stop_text="赤い"))
        self.assertEqual(w.feed(2, stop_text="別の赤い"), "stop")

    def test_done_once(self):
        w = easy_sound.Watcher()
        w.feed(0, measuring=True, count=0)
        self.assertEqual(w.feed(5, measuring=True, count=10, finished=True), "done")
        self.assertIsNone(w.feed(6, measuring=True, count=10, finished=True))

    def test_stall_after_limit_once_and_rearms(self):
        w = easy_sound.Watcher()
        w.feed(0, measuring=True, count=0)
        self.assertIsNone(w.feed(10, measuring=True, count=0))
        self.assertEqual(w.feed(31, measuring=True, count=0), "stall")
        self.assertIsNone(w.feed(60, measuring=True, count=0))     # 鳴りつづけない
        self.assertIsNone(w.feed(61, measuring=True, count=1))     # 値が来た
        self.assertEqual(w.feed(100, measuring=True, count=1), "stall")

    def test_stall_limit_is_three_times_median_but_at_least_30(self):
        self.assertEqual(easy_sound.stall_limit([]), 30.0)
        self.assertEqual(easy_sound.stall_limit([20, 20, 20]), 60.0)


class TestChapterCount(unittest.TestCase):
    def test_count_is_inside_the_chapter(self):
        ids = [i for i, s in enumerate(easy_flow.STEPS) if "measure" in s["fl"]]
        shown = ids
        seen = {}
        for i in shown:
            t = easy_flow.chapter_count(i, "measure", shown)
            if t:
                name, nums = t.split("　")
                a, b = [int(x) for x in nums.replace("／", " ").split()]
                self.assertTrue(1 <= a <= b)
                seen.setdefault(name, []).append(a)
        self.assertTrue(seen)
        for v in seen.values():
            self.assertEqual(v, list(range(1, len(v) + 1)))

    def test_hidden_steps_do_not_change_other_numbers(self):
        ids = [i for i, s in enumerate(easy_flow.STEPS) if "measure" in s["fl"]]
        self.assertEqual(easy_flow.chapter_count(ids[0], "measure", []), "")


class TestAutoNext(unittest.TestCase):
    def test_used_on(self):
        det = {"X"}
        st = {"online": True, "detached": det}
        self.assertFalse(easy_flow.is_done("used_on", st, {"used": ["X"]}))
        self.assertTrue(easy_flow.is_done("used_on", st, {"used": ["Y"]}))
        self.assertFalse(easy_flow.is_done("used_on", {"online": True, "detached": None}, {"used": ["Y"]}))
        self.assertFalse(easy_flow.is_done("used_on", st, {"used": []}))

    def test_auto_next_rules(self):
        self.assertFalse(easy_flow.auto_next("axis_on", True, 99))     # 入ったときもう「できた」→人が確かめる
        self.assertFalse(easy_flow.auto_next("axis_on", False, easy_flow.AUTO_NEXT_TICKS - 1))
        self.assertTrue(easy_flow.auto_next("axis_on", False, easy_flow.AUTO_NEXT_TICKS))
        self.assertFalse(easy_flow.auto_next("choose", False, 99))     # 機械の手順でない


if __name__ == "__main__":
    unittest.main()


class TestNowChips(unittest.TestCase):
    def test_not_decided_yet_is_yellow_and_source_shown(self):
        from nd287_app import easy_live, measure_now
        n = measure_now.MeasureNow()
        self.assertEqual(easy_live.now_chips(n.snapshot())[0][2], "wait")
        self.assertEqual(easy_live.now_chips(n.snapshot(), shown={"測り方"}), [])      # 帯に測り方があれば2度出さない
        n.set(tilt=True, what="division")
        n.set(kind=(True, "セミ・モーター"), cond_source=(True, "登録"))
        ch = dict((h, (v, t)) for h, v, t in easy_live.now_chips(n.snapshot()))
        self.assertEqual(ch["条件"], ("登録から", "plain"))
        self.assertNotIn("種類", ch)
        n.set(cond_source=(True, "手(今回だけ)"))
        ch = dict((h, (v, t)) for h, v, t in easy_live.now_chips(n.snapshot()))
        self.assertEqual(ch["条件"][1], "wait")
        n.set(kind=(True, ""))
        ch = dict((h, (v, t)) for h, v, t in easy_live.now_chips(n.snapshot()))
        self.assertEqual(ch["種類"], ("まだ", "wait"))

    def test_drive_unit_and_new_model_clears(self):
        from nd287_app import easy_live, measure_now
        n = measure_now.MeasureNow()
        n.set_model("TWA-200")
        n.set(tilt=False, what="repeat", unit="23")
        n.set(kind=(False, "セミ・駆動装置"))
        ch = dict((h, v) for h, v, t in easy_live.now_chips(n.snapshot(), kind_shown=True))
        self.assertIn("駆動装置", ch["回すもの"])
        n.set_model("RTV-231")
        self.assertEqual(easy_live.now_chips(n.snapshot())[0][0], "測るもの")
