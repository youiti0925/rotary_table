# -*- coding: utf-8 -*-
"""枠が足りない機械で、CARTO の通しを最初から最後まで（2026-12-23）。送る・控え・消す・戻すは本物の処理。機械は tests/machine23.py。"""
import tempfile
import unittest
from unittest import mock

from nd287_app import carto_nc, focas_client, prog_slots as S, prog_slots_ui as SU
from tests.machine23 import PATH, Machine23
from tests.test_rotary_full_day import Day


def build(folder, *, remaining=0, answer="free", axis="A", wait="split"):
    """回転フルクロの通し（ホイール→ウォーム→再現性）を、23号機のくせのある機械で。"""
    day = Day(folder, leftover=False, wait=wait)
    m = Machine23(day.clk, axis=axis, remaining=remaining)
    for p in [p for p in m.lib.programs if p.startswith(PATH)]:
        del m.lib.programs[p]
    m.put(900, "%\nO0900(MAIN) \nM98P1000 \nM30 \n%")
    for n in (1000, 2000, 2100, 2200, 2300, 9010):
        m.put(n, f"%\nO{n}(PRG {n}) \nG04X1. \nM99 \n%")
    m.before = {n: m.data(n) for n in m.names()}
    day.machine = day.carto.m = m
    d = day.d
    del d._connect, d._send_data                                   # 本物の「つなぐ・送る」を使う
    d.settings.update(focas_backup_dir=str(day.folder / "backup"), focas_host="192.168.1.1")
    day.asked = []

    def ask(what, box):
        day.asked.append(what)
        dlg = SU.SlotChoice(None, what[0], what[1], can_one=what[2])
        (dlg.b_free if answer == "free" else dlg.b_one if answer == "one" else dlg.b_stop).click()
        box[0][0] = dlg.choice
        box[1].set()
        dlg.close()
    d.ask_slots.disconnect()
    d.ask_slots.connect(ask)
    day.warned = []
    d.slot_alert.disconnect()
    d.slot_alert.connect(day.warned.append)
    return day


class TestSlotsWhole(unittest.TestCase):
    def day(self, **kw):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        day = build(tmp.name, **kw)
        self.addCleanup(day.main.close)
        self.addCleanup(day.d.close)
        return day

    def press(self, day, **kw):
        with mock.patch.object(focas_client, "make_client", lambda s: day.machine), mock.patch("PySide6.QtWidgets.QMessageBox.information"), \
                mock.patch("PySide6.QtWidgets.QMessageBox.warning"), mock.patch("PySide6.QtWidgets.QMessageBox.question"):
            return day.press(**kw)

    def same(self, day):
        m = day.machine
        self.assertEqual({n: m.data(n) for n in m.names()}, m.before, day.said[-12:])
        self.assertEqual(S.pending(day.d.settings), [])

    def test_no_room_free_measure_and_put_back(self):
        day = self.day()
        self.assertIsNone(self.press(day), day.said[-15:])
        self.assertEqual(day.machine.started, [7920, 7921, 7922])
        need, found, can_one = day.asked[0]
        self.assertEqual((need["short"], len(day.asked), can_one), (3, 1, False))
        self.assertEqual([i["number"] for i in found["items"]], [2300, 2200, 2100, 2000])     # 選択中 O900・呼ばれている O1000・O9010 は出ない
        self.assertEqual(len(day.carto.saved), 2)
        self.same(day)
        self.assertEqual(day.machine.selected, 900)
        self.assertEqual(day.warned, [])

    def test_enough_room_asks_nothing(self):
        day = self.day(remaining=30)
        self.assertIsNone(self.press(day), day.said[-15:])
        self.assertEqual(day.asked, [])
        self.assertIn(7922, day.machine.names())

    def test_no_means_nothing_is_deleted(self):
        day = self.day(answer="stop")
        self.assertIsNotNone(self.press(day))
        self.assertEqual(day.machine.started, [])
        self.same(day)

    def test_one_program_instead(self):
        day = self.day(remaining=1, answer="one")
        self.assertIsNone(self.press(day), day.said[-15:])
        self.assertTrue(day.asked[0][2])
        self.assertEqual(day.machine.started, [7920])
        self.assertEqual([n for n in day.machine.names() if n != 7920], sorted(day.machine.before))

    def test_measuring_failure_still_puts_back(self):
        day = self.day()
        day.machine.refuse_from = 1                                    # 2本目からの起動を受け付けない
        self.press(day)
        self.same(day)

    def test_person_stops_still_puts_back(self):
        day = self.day()
        day.machine.cut_when = lambda m, cmd, a: (day.d._stop.set() if len(m.started) == 2 else None) and False
        self.assertIsNotNone(self.press(day))
        self.same(day)

    def test_lan_cut_leaves_the_list_and_the_button_puts_back(self):
        day = self.day()
        m = day.machine
        m.cut_when = lambda m, cmd, a: len(m.started) == 2
        self.assertIsNotNone(self.press(day))
        self.assertEqual(sorted(i["number"] for i in S.pending(day.d.settings)[0]["items"]), [2100, 2200, 2300])
        self.assertTrue(day.warned)
        self.assertIn("まだ戻していません", "".join(day.said))
        m.cut, m.cut_when = False, None                                # LAN をつなぎ直して、機械が止まってから「戻す」
        m.clk.sleep(5000)
        out = []
        self.assertTrue(SU.restore_all(None, day.d.settings, factory=lambda s: m, run=lambda f: f(), tell=out.append), out)
        self.same(day)

    def test_power_off_while_deleting(self):
        """2本消した所でアプリ・機械の電源が落ちる → 起動し直すと赤いボタンで分かり、戻せる。"""
        day = self.day()
        m, n = day.machine, []

        def cut(m, cmd, a):
            n.append(1) if cmd == "prog_delete_same" else None
            return len(n) >= 3
        m.cut_when = cut
        self.assertIsNotNone(self.press(day))
        self.assertEqual(m.started, [])
        bar = SU.PendingBar(day.d.settings, factory=lambda s: m)
        self.assertTrue(bar.isVisibleTo(None) or not bar.isHidden())
        m.cut_when = None
        m.power_off()
        m.power_on()
        self.assertTrue(SU.restore_all(None, day.d.settings, factory=lambda s: m, run=lambda f: f(), tell=lambda t: None))
        self.same(day)
        bar.refresh()
        self.assertTrue(bar.isHidden())
        bar.close()


if __name__ == "__main__":
    unittest.main()
