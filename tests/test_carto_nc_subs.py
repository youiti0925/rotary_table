# -*- coding: utf-8 -*-
"""機械につながない時に人が打つ CARTO 用プログラム（サブあり）。2026-12-23。
・RBS-250（ホイール10°・ウォーム10°を10等分）で、担当スレッドの見本（tests/data/rbs250_carto_subs_20261223.txt）と同じ物が出る
・サブを全部ほどいた動き・停止が、carto_nc.build（サブなし）と1つも違わない（いろいろな型式・刻み・向き・軸・番号で）"""
import os
import unittest

from nd287_app import carto_nc, carto_nc_subs as S, carto_run as R

HERE = os.path.dirname(__file__)


def split(lines):
    out, cur = {}, None
    for ln in lines:
        if ln.startswith("O") and "(" in ln:
            cur = ln
            out[cur] = []
        else:
            out[cur].append(ln)
    return out


def segments(events, n_sections, switch=150.0):
    cuts = [i for i, (k, x) in enumerate(events) if k == "dwell" and x == switch]
    out, start = [], 0
    for c in cuts:
        out.append(events[start:c])
        start = c + 1
    out.append(events[start:])
    return out


CASES = {
    "RBS-250 ホイール・ウォーム": [R.wheel(10), R.worm(10, 10)],
    "ホイール5°・ウォーム5°を10等分": [R.wheel(5), R.worm(5, 10)],
    "ホイール2.5°": [R.wheel(2.5)],
    "ホイール+ウォーム+再現4か所7回": [R.wheel(10), R.worm(10, 10), R.repeat(4, 7)],
    "再現だけ 3か所3回": [R.repeat(3, 3)],
    "再現 1か所1回": [R.repeat(1, 1)],
    "ウォーム1°を5等分・再現8か所2回": [R.worm(1, 5), R.repeat(8, 2)],
}


class TestSample(unittest.TestCase):
    def test_same_as_the_sample_for_rbs250(self):
        with open(os.path.join(HERE, "data", "rbs250_carto_subs_20261223.txt"), encoding="utf-8") as f:
            want = [ln.strip() for ln in f if ln.strip()]
        ps = S.build([R.wheel(10), R.worm(10, 10)], comment="RBS250 CARTO")
        got = []
        for p in ps.progs:
            if p.role == "test":
                got += p.all_lines
        # 見本は 試し用2本 → 本体・段だけ → サブ の順。中身（O行ごと）が同じならよい
        sample = split(want)
        mine = split([ln.replace(" ", "") for ln in got + [ln for p in ps.progs if p.role != "test" for ln in p.all_lines]])
        self.assertEqual(sample, mine)

    def test_counts_for_rbs250(self):
        ps = S.build([R.wheel(10), R.worm(10, 10)])
        n, lines, shots = ps.totals()
        self.assertEqual((n, shots), (11, 96))
        self.assertEqual([p.number for p in ps.progs], [7991, 7992, 7901, 7902, 7903, 7904, 7905, 7906, 7920, 7921, 7922])


class TestSameMotion(unittest.TestCase):
    def check(self, sections, **kw):
        lines, shots = carto_nc.build(sections, number=kw.get("number", 7920), axis=kw.get("axis", "A"))
        ps = S.build(sections, **kw)
        ev, depth = S.expand(ps)
        want = S.flat_events(lines, kw.get("axis", "A"))
        if kw.get("reverse"):
            want = [(k, -v if k == "move" else v) for k, v in want]
        self.assertEqual(ev, want)
        self.assertEqual(ps.shots, shots)
        self.assertLessEqual(depth, 3)
        return ps

    def test_every_case_matches_the_flat_program(self):
        for name, secs in CASES.items():
            with self.subTest(name):
                self.check(secs)

    def test_axis_reverse_and_number_shift(self):
        for axis in "ABC":
            for rev in (False, True):
                with self.subTest((axis, rev)):
                    ps = self.check(CASES["ホイール+ウォーム+再現4か所7回"], axis=axis, reverse=rev)
                    self.assertTrue(all(f"{axis}" in l for p in ps.progs for l in p.lines if l.startswith("G0") and "G04" not in l and l not in ("G90",)))
        ps = S.build(CASES["RBS-250 ホイール・ウォーム"], number=7925)
        self.assertEqual(ps.main, 7925)
        self.assertEqual(ps.progs[0].number, 7996)                            # 試し用も同じだけずれる
        self.assertTrue(any(p.number == 7906 for p in ps.progs))

    def test_stage_mains_are_the_stages_only(self):
        secs = CASES["ホイール+ウォーム+再現4か所7回"]
        ps = S.build(secs)
        ev_all, _ = S.expand(ps)
        segs = segments(ev_all, 3)
        self.assertEqual(len(segs), 3)
        for i, n in enumerate(ps.stage_numbers):
            ev, _ = S.expand(ps, n)
            self.assertEqual(ev, segs[i], n)                                  # 段だけの本体は、通しのその段と同じ動き

    def test_stage_main_numbers(self):
        self.assertEqual(S.build(CASES["ホイール+ウォーム+再現4か所7回"]).stage_numbers, [7921, 7922, 7923])

    def test_dwell_settings_flow_through(self):
        secs = CASES["RBS-250 ホイール・ウォーム"]
        lines, _ = carto_nc.build(secs, number=7920, axis="A", dwell_s=3.5, big_dwell_s=5.0, switch_dwell=120.0)
        ps = S.build(secs, dwell_s=3.5, big_dwell_s=5.0, switch_dwell=120.0)
        self.assertEqual(S.expand(ps)[0], S.flat_events(lines))

    def test_nothing_uses_m00_or_protected_numbers(self):
        ps = S.build(CASES["ホイール+ウォーム+再現4か所7回"])
        for p in ps.progs:
            self.assertLess(p.number, 8000)
            self.assertNotIn("M00", p.lines)
        self.assertTrue(all(p.header.isascii() for p in ps.progs))


class TestRefusals(unittest.TestCase):
    def test_read_section_refused(self):
        from dataclasses import replace
        with self.assertRaises(ValueError):
            S.build([replace(R.worm(1, 5), read=True)])

    def test_number_too_big(self):
        with self.assertRaises(ValueError):
            S.build(CASES["RBS-250 ホイール・ウォーム"], number=7990)

    def test_bytes_use_the_machine_eob(self):
        raw = S.build(CASES["RBS-250 ホイール・ウォーム"]).bytes()
        self.assertTrue(raw.startswith(b"%"))
        self.assertIn(b"\r\r", raw)


if __name__ == "__main__":
    unittest.main()
