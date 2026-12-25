# -*- coding: utf-8 -*-
"""アプリが機械へ送った測定プログラムを、測定のあとに消す（sent_programs）。偽物の機械につなぐ（実機には触らない）。"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets                                   # noqa: E402
from fake_client import DirectClient                            # noqa: E402
from fake_fwlib import FakeFwlib, FakeMachine                   # noqa: E402

from nd287_app import fanuc, focas_ops                          # noqa: E402
from nd287_app import sent_cleanup_ui as UI                     # noqa: E402
from nd287_app import sent_programs as SP                       # noqa: E402

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
FOLDER = focas_ops.DEFAULT_PROG_FOLDER
COMMENTS = {7900: "ND287 RTV BUNKATSU", 7901: "CARTO MEASURE", 7910: "CENTER HEIGHT +90", 1234: "TE DE TSUKUTTA"}


def nc(*numbers):
    return fanuc.nc_bytes("\n".join(["%"] + [f"O{n}({COMMENTS[n]});\nG04X1.;\nM30;" for n in numbers] + ["%"]),
                          fanuc.DEFAULT_EOB)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.lib = FakeFwlib(FakeMachine())
        self.settings = {"focas_backup_dir": str(self.work / "控え"), "focas_host": "127.0.0.1", "focas_port": 8193}

    def factory(self, _settings=None):
        return DirectClient(lib=self.lib)

    def send(self, *numbers, record=True):
        """偽物の機械へ、アプリの送り道で送る（控えは消すときと同じ形で取る）。"""
        from nd287_app import focas_backup
        c = self.factory()
        c.call("connect", {"host": "127.0.0.1", "port": 8193, "families": {}})
        cnc = c.call("identify")["cnc_id"]
        res = focas_backup.take_backup(c, self.work / "控え", self.settings, purpose="書込前", host="127.0.0.1",
                                       only_programs=set(numbers), dumps=("param",))
        data = nc(*numbers)
        out = focas_ops.run_program_send(c, data, fanuc.DEFAULT_EOB, approved=True, overwrite=True, cnc_id=cnc,
                                         backup_info=focas_backup.load_info(res.folder))
        self.assertTrue(out["ok"], out)
        if record:
            SP.record(self.settings, out, cnc_id=cnc, folder=FOLDER, unit="23", machine="A-1", host="127.0.0.1", port=8193)
        return cnc

    def on_machine(self, n):
        c = self.factory()
        c.call("connect", {"host": "127.0.0.1", "port": 8193, "families": {}})
        return focas_ops._find_existing(c, FOLDER, n) is not None

    def recorded(self):
        return sorted(r["number"] for r in SP.load(self.settings))


class TestSent(Base):
    def test_record_keeps_machine_unit_cnc_folder_and_time(self):
        cnc = self.send(7900, 7901, 7910)
        rows = SP.pending(self.settings)
        self.assertEqual([r["number"] for r in rows], [7900, 7901, 7910])
        r = rows[0]
        self.assertEqual((r["cnc_id"], r["folder"], r["unit"], r["machine"]), (cnc, FOLDER, "23", "A-1"))
        self.assertTrue(r["at"])

    def test_failed_item_is_not_recorded(self):
        res = {"items": [{"number": 7900, "written": False, "match": None}, {"number": 7901, "written": True, "match": False}]}
        self.assertEqual(SP.record(self.settings, res, cnc_id="x", folder=FOLDER), [])

    def test_only_recorded_app_programs_are_listed_and_deleted(self):
        self.send(7900, 7901, 7910)
        self.send(1234, record=False)                               # 記録に無いものは出さない
        ready = SP.prepare(self.settings, SP.pending(self.settings), factory=self.factory)
        self.assertEqual([i["number"] for i in ready["items"]], [7900, 7901, 7910])
        out = SP.delete(self.settings, ready, ready["items"][:2], factory=self.factory)
        self.assertTrue(all(r["ok"] for r in out), out)
        self.assertEqual([self.on_machine(n) for n in (7900, 7901, 7910, 1234)], [False, False, True, True])
        self.assertEqual(self.recorded(), [7910])

    def test_number_already_gone_is_dropped_from_the_record(self):
        self.send(7900, 7901)
        c = self.factory()
        c.call("connect", {"host": "127.0.0.1", "port": 8193, "families": {}})
        c.call("prog_delete_app", {"folder": FOLDER, "number": 7900, "comment": COMMENTS[7900]})
        ready = SP.prepare(self.settings, SP.pending(self.settings), factory=self.factory)
        self.assertEqual([i["number"] for i in ready["items"]], [7901])
        self.assertEqual(self.recorded(), [7901])

    def test_other_cnc_does_nothing(self):
        self.send(7900)
        self.lib.m.cnc_id = [1, 2, 3, 4]
        with self.assertRaises(SP.CleanupError):
            SP.prepare(self.settings, SP.pending(self.settings), factory=self.factory)
        self.assertTrue(self.on_machine(7900))
        self.assertEqual(self.recorded(), [7900])

    def test_incomplete_backup_does_nothing(self):
        self.send(7900)
        self.lib.sc["force_rc"] = {"cnc_upstart4": 1}
        with self.assertRaises(SP.CleanupError):
            SP.prepare(self.settings, SP.pending(self.settings), factory=self.factory)
        self.lib.sc.pop("force_rc")
        self.assertTrue(self.on_machine(7900))
        self.assertEqual(self.recorded(), [7900])

    def test_emergency_stop_refuses(self):
        self.send(7900)
        ready = SP.prepare(self.settings, SP.pending(self.settings), factory=self.factory)
        self.lib.m.status["emergency"] = 1
        out = SP.delete(self.settings, ready, ready["items"], factory=self.factory)
        self.assertFalse(out[0]["ok"])
        self.lib.m.status["emergency"] = 0
        self.assertTrue(self.on_machine(7900))
        self.assertEqual(self.recorded(), [7900])

    def test_dialog_deletes_only_after_confirm(self):
        self.send(7900)
        seen = {}

        def show(dlg):
            seen["intro"] = dlg.findChild(QtWidgets.QLabel).text()
            dlg._confirm = lambda items: False
            dlg.delete_checked()
            seen["after_no"] = self.on_machine(7900)
            dlg._confirm = lambda items: True
            dlg.delete_checked()
        UI.open_cleanup(None, self.settings, factory=self.factory, run=lambda fn: fn(), show=show)
        self.assertIn("非常停止を戻して", seen["intro"])
        self.assertTrue(seen["after_no"])
        self.assertFalse(self.on_machine(7900))
        self.assertEqual(self.recorded(), [])

    def test_offer_only_when_something_was_sent_and_does_nothing_by_itself(self):
        self.assertIsNone(UI.offer(None, self.settings, factory=self.factory))
        self.send(7900)
        box = UI.offer(None, self.settings, factory=self.factory)
        self.addCleanup(box.close)
        self.assertIn("O7900", box.text())
        self.assertTrue(self.on_machine(7900))

    def test_offline_carto_never_asks(self):
        """2026-12-24 オークマ: 機械へ送っていないのに、取り込みの直後に一瞬出た。つながない通しでは聞かない。"""
        self.send(7900)
        self.settings["carto_offline"] = True
        self.assertIsNone(UI.offer(None, self.settings, factory=self.factory))
        self.settings["carto_offline"] = False
        box = UI.offer(None, self.settings, factory=self.factory)
        self.addCleanup(box.close)
        self.assertIsNotNone(box)

    def test_broken_record_file_is_ignored(self):
        self.send(7900)
        SP.path(self.settings).write_text("{こわれた", encoding="utf-8")
        self.assertEqual(SP.pending(self.settings), [])


class TestHooks(Base):
    """送る所（FocasProgramSendDialog・CARTO）の記録と、保存の後の出し方。"""

    def test_send_dialog_records_what_it_sent(self):
        from nd287_app.gui import FocasProgramSendDialog
        d = FocasProgramSendDialog(None, self.settings, nc(7910), fanuc.DEFAULT_EOB, machine="A-1",
                                   client_factory=self.factory)
        self.addCleanup(d.deleteLater)
        d._ident = {"cnc_id": "abc"}
        d._written({"ok": True, "folder": FOLDER, "items": [
            {"number": 7910, "name": "O7910", "written": True, "match": True, "match_text": "一致", "deleted": False}]})
        r = SP.pending(self.settings)[0]
        self.assertEqual((r["number"], r["cnc_id"], r["machine"], r["folder"]), (7910, "abc", "A-1", FOLDER))

    def test_carto_asks_after_taking_in_the_results(self):
        from nd287_app.carto_dialog import CartoRunDialog

        class Parent(QtWidgets.QWidget):
            def load_carto(self, files):
                self.files = files
        parent = Parent()
        self.addCleanup(parent.deleteLater)
        d = CartoRunDialog(parent, self.settings, "RTV", "A-1")
        d._load(["x.rta"])
        self.assertIsNone(d._sent_box)                             # 送った記録が無ければ聞かない
        self.send(7901)
        d._load(["x.rta"])
        self.assertIn("送ったプログラムを消しますか", d._sent_box.text())
        d._sent_box.close()
        self.assertTrue(self.on_machine(7901))

    def test_cleanup_cannot_start_twice(self):
        """5: 片付けの途中（控えを取っている間）は、もう一度始められない。"""
        from nd287_app.easy_mode import EasyModeDialog as Easy
        self.send(7900)
        seen = []

        def run(fn):
            seen.append(UI.open_cleanup(None, self.settings, factory=self.factory, run=lambda f: f(),
                                        show=lambda d: seen.append("二重")))
            return fn()
        UI.open_cleanup(None, self.settings, factory=self.factory, run=run, show=lambda d: None)
        self.assertEqual(seen, [None])
        button = QtWidgets.QPushButton()
        calls = []
        x = type("X", (), {})()
        x._extra_widgets = {"sent_cleanup": button}
        x._enter = lambda i: None
        x.i = 0
        original = UI.open_cleanup

        def fake(parent, settings, **kw):
            calls.append(button.isEnabled())
            Easy._open_sent_cleanup(x, settings)                  # 途中でもう一度押す
        UI.open_cleanup = fake
        try:
            Easy._open_sent_cleanup(x, self.settings)
        finally:
            UI.open_cleanup = original
        self.assertEqual(calls, [False])

    def test_other_machines_lists_programs_left_on_the_previous_controller(self):
        """制御装置が2つ: 前の号機に送ったプログラムの記録が、次の号機の分と分けて分かる。"""
        SP.record(self.settings, {"items": [{"number": 7900, "written": True, "match": True}]}, cnc_id="AAAA", folder=FOLDER, unit="23")
        self.assertEqual(SP.other_machines(self.settings), [])
        SP.record(self.settings, {"items": [{"number": 7900, "written": True, "match": True}]}, cnc_id="BBBB", folder=FOLDER, unit="24")
        others = SP.other_machines(self.settings)
        self.assertEqual([(g["cnc_id"], g["numbers"], g["unit"]) for g in others], [("AAAA", [7900], "23")])
        self.assertEqual({r["cnc_id"] for r in SP.pending(self.settings)}, {"BBBB"})       # 消す一覧は、いまの号機の分だけ

    def test_leaving_a_controller_asks_to_delete_first(self):
        """制御装置が2つで次の号機へ移る前: 送ったプログラムが残っていれば聞く。消さずに移るも選べる。"""
        from nd287_app.easy_renzoku import RenzokuMixin
        SP.record(self.settings, {"items": [{"number": 7900, "written": True, "match": True}]}, cnc_id="AAAA", folder=FOLDER, unit="23")
        asked, opened = [], []
        x = type("X", (), {})()
        x.host = type("H", (), {"settings": self.settings})()
        x._notice = ""
        x._render = lambda: None
        x._open_sent_cleanup = lambda settings: opened.append(1)
        x._yesno = lambda text, yes="はい", no="いいえ": asked.append(text) or False
        self.assertTrue(RenzokuMixin._rz_leave_unit_ok(x))                 # 消さずに移る
        self.assertIn("O7900", asked[0])
        self.assertEqual(opened, [])
        x._yesno = lambda text, yes="はい", no="いいえ": True
        self.assertFalse(RenzokuMixin._rz_leave_unit_ok(x))                # 消す窓を開いたが、まだ残っている: 移らない
        self.assertEqual(opened, [1])
        self.assertIn("まだ残っています", x._notice)
        x._open_sent_cleanup = lambda settings: SP.forget(self.settings, "AAAA", FOLDER, [7900])
        self.assertTrue(RenzokuMixin._rz_leave_unit_ok(x))                 # 消し終えたら移れる
        x._yesno = lambda *a, **k: self.fail("残りが無いときは聞かない")
        self.assertTrue(RenzokuMixin._rz_leave_unit_ok(x))

    def test_easy_finish_page_offers_a_button(self):
        from nd287_app.easy_mode import EasyModeDialog as Easy
        made = []
        x = type("X", (), {})()
        x.host = type("H", (), {"settings": self.settings})()
        x._extra_widgets = {}
        x._act_button = lambda text, slot: made.append(text) or QtWidgets.QPushButton(text)
        x._finish_sent_offer = lambda settings: None
        Easy._finish_sent_cleanup(x)
        self.assertEqual(made, [])
        self.send(7900)
        Easy._finish_sent_cleanup(x)
        self.assertIn("送ったプログラムを消しますか", made[0])

    def _offer_x(self, *, rz_last):
        x = QtWidgets.QWidget()
        x.rz = None if rz_last is None else type("RZ", (), {"is_last": rz_last})()
        x.ctx = {"saved_path": "A.BS"}
        return x

    def test_finish_page_asks_once_after_the_last_stage(self):
        """セミクロの後（最後の工程）・ふつうの測定の最後の頁では、送ったプログラムを消すか1回だけ聞く。途中の工程（このあとセミ）では聞かない。"""
        from nd287_app.easy_mode import EasyModeDialog as Easy
        self.send(7900)
        x = self._offer_x(rz_last=False)
        Easy._finish_sent_offer(x, self.settings)                          # フルの後・続けてセミ: 聞かない
        self.assertIsNone(getattr(x, "_sent_box", None))
        for rz_last in (True, None):                                       # セミ(最後)・ふつうの1回測定
            x = self._offer_x(rz_last=rz_last)
            Easy._finish_sent_offer(x, self.settings)
            self.assertIn("O7900", x._sent_box.text())
            x._sent_box.close()
            x._sent_box = None
            Easy._finish_sent_offer(x, self.settings)                      # 描き直しでは二度出さない
            self.assertIsNone(x._sent_box)

    def test_menu_entry_opens_cleanup_later(self):
        """保存のあとに出なかったときも、「その他 ▾」の入口から消せる（記録が残っている限り）。"""
        import inspect
        from nd287_app import gui
        src = inspect.getsource(gui.MainWindow)
        self.assertIn("送ったプログラムを消す…", src)
        self.assertIn("def _open_sent_cleanup_menu", src)


if __name__ == "__main__":
    unittest.main()
