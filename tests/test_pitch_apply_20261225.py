# -*- coding: utf-8 -*-
"""ピッチエラー補正を機械へ入れる（pitch_apply）を、偽の機械で最初から最後まで通す。実機にはつながない。2026-12-25

確かめる事: 今入っている補正は「足す」（置き換えると二重・消える）／回転は1周で閉じる・傾斜は直線軸型／書く前の控え・
書いたあとの読み戻し・元に戻す／オプションなし・範囲外・他軸と重なる・測る前と違う補正の機械は書かずに理由を出す／
測り直すと補正前の誤差が消える。"""
import copy
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nd287_app import fanuc_pcorr, focas_backup as B, focas_ops as O, pcorr, pitch_apply as PA   # noqa: E402
from nd287_app.settings import DEFAULTS                                                          # noqa: E402
from fake_client import DirectClient                                                             # noqa: E402

PWE = [100, 0, 0, "ﾊﾟﾗﾒｰﾀ書き込み可能です"]
CNC_ID = "3C7B5D01-49C1F435-5E28C389-6592C486"
AX = 4
UNIT = 0.001


def setUpModule():
    O.set_estop_mode("released_only")


def tearDownModule():
    O.set_estop_mode("estop_only")


def add_param(m, no, code, vals):
    """偽の機械に軸型のパラメータを足す（vals={軸番号: 値の文字}）。"""
    m.types[no] = code
    line = f"N{no:05d}Q1" + "".join(f"A{a}P{vals.get(a, '0')}" for a in range(1, 13))
    txt = m.param_dat.decode("latin-1")
    i = txt.rindex("%")
    m.param_dat = (txt[:i] + line + "\n" + txt[i:]).encode("latin-1")
    for a in range(1, 13):
        m.params[(no, f"A{a}")] = str(vals.get(a, "0"))


class Base(unittest.TestCase):
    scenario = {"alarms": [PWE]}

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.settings = copy.deepcopy(DEFAULTS)
        self.client = DirectClient(copy.deepcopy(self.scenario)).connect()
        self.m = self.client.machine
        for no in PA.CFG_NOS:
            add_param(self.m, no, 7 if no in (3624, 3625) else 6, {})

    def tearDown(self):
        self._tmp.cleanup()

    def backup(self):
        res = B.take_backup(self.client, self.tmp / "控え", self.settings)
        self.assertTrue(res.complete, res.problems)
        return res

    def set_cfg(self, d):
        for no, v in d.items():
            self.m.set_param(no, f"A{AX}", str(v))

    def raw_series(self, angles, amp=30.0):
        """機械本来の誤差[秒]（補正なし）。"""
        import math
        return [amp * math.sin(math.radians(a) * 2) + 0.05 * a for a in angles]

    def measure(self, angles, raw, applied):
        """補正 applied[角度→検出単位] がかかった状態で測った CW・CCW（偏差[秒]を角度に直した値）。"""
        cw = [a + (r + applied(a) * UNIT * 3600.0) / 3600.0 for a, r in zip(angles, raw)]
        ccw = [x + 12 / 3600.0 for x in cw]
        return {"wheel_cw": (list(angles), cw), "wheel_ccw": (list(angles), ccw)}


class TestRotary(Base):
    ANGLES = [float(a) for a in range(0, 361, 10)]

    def test_clean_machine_then_remeasure_is_flat(self):
        raw = self.raw_series(self.ANGLES)
        data = self.measure(self.ANGLES, raw, lambda a: 0)
        rows = pcorr.compensation_table(data, 10.0, UNIT)
        now = PA.read_state(self.client, AX, rotary=True)
        plan = PA.make_plan(rows, now, now, axis=AX, rotary=True, interval_deg=10.0, unit_deg=UNIT)
        self.assertTrue(plan["ok"], plan["reasons"])
        self.assertEqual(plan["basis"], "測る前に読んだ補正")
        bk = self.backup()
        out = PA.apply_plan(self.client, plan, now, cnc_id=CNC_ID, backup_info=bk.info, backup_folder=bk.folder,
                            settings=self.settings, family="31i")
        self.assertEqual(out["state"], "done", out["text"])
        chk = PA.check_after_power(self.client, plan)
        self.assertTrue(chk["ok"], chk["text"])
        after = PA.read_state(self.client, AX, rotary=True)
        curve = PA.old_curve(after)                              # 書いた補正を、もう一度「絶対量」に直せる（書き方と読み方が逆になっている）
        got = dict(zip(*[[round(x, 6) for x in curve[0]], curve[1]]))
        want = dict(zip([a for a in plan["angles"]], plan["new_abs"]))
        for a, v in want.items():
            if a < 360:
                self.assertEqual(got[round(a, 6)], v, a)
        self.assertEqual(curve[1][-1], 0)                        # 1周で閉じる
        # 測り直す: 補正のかかった状態で測ると、補正前の誤差がほぼ消える（丸め 1 検出単位 ≒ 3.6″ 以内）
        cur = {round(a, 6): v for a, v in zip(*curve)}
        data2 = self.measure(self.ANGLES, raw, lambda a: cur[round(a % 360, 6)])
        rows2 = pcorr.compensation_table(data2, 10.0, UNIT)
        self.assertLessEqual(max(abs(r["units"]) for r in rows2), 1)

    def test_existing_compensation_is_added_not_replaced(self):
        raw = self.raw_series(self.ANGLES)
        # 機械に前の補正が入っている: 前の補正 = 前に測って作った補正の半分
        rows0 = pcorr.compensation_table(self.measure(self.ANGLES, raw, lambda a: 0), 10.0, UNIT)
        half = {r["angle"]: int(round(r["units"] / 2)) for r in rows0}
        half[360.0] = 0
        plan0 = None
        now0 = PA.read_state(self.client, AX, rotary=True)
        syn = [dict(r, cw=-(half[r["angle"]] * UNIT * 3600.0)) for r in rows0]
        built = fanuc_pcorr.build_pitch_params(syn, axis=AX, interval_deg=10.0, rotary=True, start_no=100)
        self.m.pitch_data[100 + 1:100 + 1 + len(built["data"])] = [v for _n, v, _a in built["data"]]
        self.m.pitch_data[built["data"][0][0]:built["data"][-1][0] + 1] = [v for _n, v, _a in built["data"]]
        self.set_cfg({n: v for n, _ax, v, _t in built["config"]})
        then = PA.read_state(self.client, AX, rotary=True)
        old = PA.old_curve(then)
        self.assertEqual(dict(zip([round(x) for x in old[0]], old[1]))[90], half[90.0])
        # 前の補正がかかった状態で測る
        cur = lambda a: half[float(a % 360) if a % 360 else 0.0]
        data = self.measure(self.ANGLES, raw, cur)
        rows = pcorr.compensation_table(data, 10.0, UNIT)
        plan = PA.make_plan(rows, then, then, axis=AX, rotary=True, interval_deg=10.0, unit_deg=UNIT,
                            other_ranges=[])
        self.assertTrue(plan["ok"], plan["reasons"])
        # 正しい新しい補正 ＝ 機械本来の誤差を打ち消す量（置き換えだと、前の補正の分だけずれる）
        for a, nv in zip(plan["angles"], plan["new_abs"]):
            if a >= 360:
                continue
            truth = -raw[int(a // 10)] / (UNIT * 3600.0) + raw[0] / (UNIT * 3600.0)
            self.assertAlmostEqual(nv, truth, delta=1.6, msg=a)
        replaced = [r["units"] for r in rows]
        self.assertNotEqual(replaced, plan["new_abs"])                # 置き換えとは別の値になっている

    def test_changed_since_measure_is_refused(self):
        raw = self.raw_series(self.ANGLES)
        rows = pcorr.compensation_table(self.measure(self.ANGLES, raw, lambda a: 0), 10.0, UNIT)
        then = PA.read_state(self.client, AX, rotary=True)
        self.m.pitch_data[5] = 3                                     # 測ったあとに、誰かが補正を変えた
        now = PA.read_state(self.client, AX, rotary=True)
        plan = PA.make_plan(rows, now, then, axis=AX, rotary=True, interval_deg=10.0, unit_deg=UNIT)
        self.assertFalse(plan["ok"])
        self.assertIn("違います", plan["reasons"][0])

    def test_overlap_with_other_axis_moves_to_free_numbers(self):
        raw = self.raw_series(self.ANGLES)
        rows = pcorr.compensation_table(self.measure(self.ANGLES, raw, lambda a: 0), 10.0, UNIT)
        now = PA.read_state(self.client, AX, rotary=True)
        plan = PA.make_plan(rows, now, now, axis=AX, rotary=True, interval_deg=10.0, unit_deg=UNIT, other_ranges=[(0, 50)])
        self.assertTrue(plan["ok"], plan["reasons"])
        self.assertGreaterEqual(plan["start_no"], 51)
        full = PA.make_plan(rows, now, now, axis=AX, rotary=True, interval_deg=10.0, unit_deg=UNIT, other_ranges=[(0, 1535)])
        self.assertFalse(full["ok"])
        self.assertIn("空きがありません", full["reasons"][0])

    def test_no_option_is_refused_with_reason(self):
        self.client.close()
        self.client = DirectClient({"alarms": [PWE], "no_pitch_option": True}).connect()
        for no in PA.CFG_NOS:
            add_param(self.client.machine, no, 7 if no in (3624, 3625) else 6, {})
        with self.assertRaises(PA.PitchRefused) as c:
            PA.read_state(self.client, AX, rotary=True)
        self.assertIn("オプション", c.exception.reasons[0])

    def test_value_out_of_range_is_not_written(self):
        raw = self.raw_series(self.ANGLES, amp=3000.0)
        rows = pcorr.compensation_table(self.measure(self.ANGLES, raw, lambda a: 0), 10.0, UNIT)
        now = PA.read_state(self.client, AX, rotary=True)
        plan = PA.make_plan(rows, now, now, axis=AX, rotary=True, interval_deg=10.0, unit_deg=UNIT)
        self.assertFalse(plan["ok"])
        self.assertEqual(self.m.pitch_writes, [])

    def test_no_backup_no_write(self):
        raw = self.raw_series(self.ANGLES)
        rows = pcorr.compensation_table(self.measure(self.ANGLES, raw, lambda a: 0), 10.0, UNIT)
        now = PA.read_state(self.client, AX, rotary=True)
        plan = PA.make_plan(rows, now, now, axis=AX, rotary=True, interval_deg=10.0, unit_deg=UNIT)
        bk = self.backup()
        with self.assertRaises(PA.PitchRefused):
            PA.apply_plan(self.client, plan, now, cnc_id=CNC_ID, backup_info=bk.info, backup_folder=self.tmp / "無い",
                          settings=self.settings, family="31i")
        self.assertEqual(self.m.pitch_writes, [])

    def test_readback_mismatch_stops_and_undo_restores(self):
        self.client.close()
        self.client = DirectClient({"alarms": [PWE], "pitch_write_store": {105: 9}}).connect()
        self.m = self.client.machine
        for no in PA.CFG_NOS:
            add_param(self.m, no, 7 if no in (3624, 3625) else 6, {})
        raw = self.raw_series(self.ANGLES)
        rows = pcorr.compensation_table(self.measure(self.ANGLES, raw, lambda a: 0), 10.0, UNIT)
        now = PA.read_state(self.client, AX, rotary=True)
        plan = PA.make_plan(rows, now, now, axis=AX, rotary=True, interval_deg=10.0, unit_deg=UNIT)
        plan["config"] = plan["config"]
        bk = self.backup()
        # 105 番に別の値が入る機械: 読み戻しが違うので設定は書かずに止まる
        self.client.lib.sc["pitch_write_store"] = {plan["data"][4][0]: 99}
        out = PA.apply_plan(self.client, plan, now, cnc_id=CNC_ID, backup_info=bk.info, backup_folder=bk.folder,
                            settings=self.settings, family="31i")
        self.assertEqual(out["state"], "stopped")
        self.assertEqual(self.m.writes, [])                         # 設定（No.3620〜）は書いていない
        self.client.lib.sc.pop("pitch_write_store")
        u = PA.undo_plan(self.client, backup_folder=bk.folder, cnc_id=CNC_ID, backup_info=bk.info, settings=self.settings, family="31i")
        self.assertEqual(u["state"], "done")
        self.assertEqual(self.m.pitch_data, [0] * len(self.m.pitch_data))


class TestTilt(Base):
    ANGLES = [float(a) for a in range(-40, 131, 10)]

    def test_linear_axis_write_undo_and_roundtrip(self):
        raw = self.raw_series(self.ANGLES)
        rows = pcorr.compensation_table(self.measure(self.ANGLES, raw, lambda a: 0), 10.0, UNIT)
        now = PA.read_state(self.client, AX, rotary=False)
        plan = PA.make_plan(rows, now, now, axis=AX, rotary=False, interval_deg=10.0, unit_deg=UNIT)
        self.assertTrue(plan["ok"], plan["reasons"])
        self.assertNotIn(3625, [n for n, _v in plan["config"]])      # 傾斜（直線軸型）に1回転あたり移動量は無い
        bk = self.backup()
        out = PA.apply_plan(self.client, plan, now, cnc_id=CNC_ID, backup_info=bk.info, backup_folder=bk.folder,
                            settings=self.settings, family="31i")
        self.assertEqual(out["state"], "done", out["text"])
        after = PA.read_state(self.client, AX, rotary=False)
        curve = PA.old_curve(after)
        got = {round(a, 6): v for a, v in zip(*curve)}
        for a, v in zip(plan["angles"], plan["new_abs"]):
            self.assertEqual(got[round(a, 6)], v, a)                  # 傾斜でも、書いた補正を読んで同じ絶対量に戻る（番号の1つずれが無い）
        data2 = self.measure(self.ANGLES, raw, lambda a: got[round(a, 6)])
        self.assertLessEqual(max(abs(r["units"]) for r in pcorr.compensation_table(data2, 10.0, UNIT)), 1)
        u = PA.undo_plan(self.client, backup_folder=bk.folder, cnc_id=CNC_ID, backup_info=bk.info, settings=self.settings, family="31i")
        self.assertEqual(u["state"], "done", u["text"])
        self.assertEqual(self.m.pitch_data, [0] * len(self.m.pitch_data))
        self.assertEqual(PA.read_state(self.client, AX, rotary=False)["cfg"], now["cfg"])

    def test_existing_range_narrower_than_measure_is_refused(self):
        add_cfg = {3620: 100, 3621: 98, 3622: 102, 3623: 1, 3624: 10000}
        self.set_cfg(add_cfg)
        self.m.pitch_data[100] = 20
        then = PA.read_state(self.client, AX, rotary=False)
        raw = self.raw_series(self.ANGLES)
        rows = pcorr.compensation_table(self.measure(self.ANGLES, raw, lambda a: 0), 10.0, UNIT)
        plan = PA.make_plan(rows, then, then, axis=AX, rotary=False, interval_deg=10.0, unit_deg=UNIT)
        self.assertFalse(plan["ok"])
        self.assertIn("範囲", " ".join(plan["reasons"]))


class TestProbe(Base):
    """実機で符号と番号を確かめる1点だけの補正（make_probe_plan）。"""

    def _run(self, rotary, angle, lo=None, hi=None):
        now = PA.read_state(self.client, AX, rotary=rotary)
        plan = PA.make_probe_plan(now, axis=AX, rotary=rotary, interval_deg=10.0, angle_deg=angle, lo=lo, hi=hi)
        self.assertTrue(plan["ok"], plan["reasons"])
        vals = sorted(v for _n, v in plan["data"])
        self.assertEqual([v for v in vals if v], [-10, 10])               # 「その点に +10・次の点に −10」の2つだけ
        bk = self.backup()
        out = PA.apply_plan(self.client, plan, now, cnc_id=CNC_ID, backup_info=bk.info, backup_folder=bk.folder,
                            settings=self.settings, family="31i")
        self.assertEqual(out["state"], "done", out["text"])
        curve = PA.old_curve(PA.read_state(self.client, AX, rotary=rotary))
        moved = {round(a, 6): v for a, v in zip(*curve) if v}
        self.assertEqual(moved, {round(angle, 6): 10})                   # 動くのは確かめる1点だけ
        u = PA.undo_plan(self.client, backup_folder=bk.folder, cnc_id=CNC_ID, backup_info=bk.info, settings=self.settings, family="31i")
        self.assertEqual(u["state"], "done", u["text"])
        self.assertEqual(self.m.pitch_data, [0] * len(self.m.pitch_data))

    def test_rotary_one_point(self):
        self._run(True, 90.0)

    def test_tilt_one_point(self):
        self._run(False, 50.0, lo=-40.0, hi=130.0)

    def test_refuses_edges_and_off_grid(self):
        now = PA.read_state(self.client, AX, rotary=True)
        for a in (0.0, 360.0, 95.0):
            self.assertFalse(PA.make_probe_plan(now, axis=AX, rotary=True, interval_deg=10.0, angle_deg=a)["ok"], a)


if __name__ == "__main__":
    unittest.main()
