import os, unittest
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets
from tests.test_easy_mode import FakeHost, FakePoller, S
from nd287_app import easy_mode as EM
from nd287_app.easy_mode import INDEX
import sys

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)


class T(unittest.TestCase):
    def mk(self):
        h = FakeHost()
        d = EM.EasyModeDialog(h, FakePoller(S()))
        d.show()
        app.processEvents()
        return d

    def test_back_to_cond_check_before_writing(self):
        d = self.mk()
        d.history = [INDEX["home"], INDEX["cond_check"]]
        d._enter(INDEX["fields"])
        k, why = d._chip_back_target()
        self.assertEqual(k, 1)
        self.assertTrue(d._chip_go_back())
        self.assertEqual(d.i, INDEX["cond_check"])
        self.assertNotIn(INDEX["cond_check"], d.history)
        d.host.capturing, d.host.saved = False, True
        d.done(0)

    def test_not_after_machine_in(self):
        d = self.mk()
        d.history = [INDEX["cond_check"], INDEX["machine_in"]]
        d._enter(INDEX["fields"])
        k, why = d._chip_back_target()
        self.assertIsNone(k)
        self.assertIn("機械にもう書いた", why)
        self.assertFalse(d._chip_go_back())
        d.host.capturing, d.host.saved = False, True
        d.done(0)
