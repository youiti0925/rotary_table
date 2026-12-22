"""二重起動の防止（2026-12-22）。2つ目は、動いている方を前に出して終わる。本物の別プロセスで確かめる。"""
import os
import subprocess
import sys
import unittest

from PySide6 import QtCore, QtWidgets

from nd287_app import single_instance as SI

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def second(kind):
    code = f"from nd287_app import single_instance as S; print(S.acquire({kind!r}))"
    return subprocess.Popen([sys.executable, "-c", code], cwd=ROOT, stdout=subprocess.PIPE, text=True)


class TestSingleInstance(unittest.TestCase):
    def tearDown(self):
        if SI._lock is not None:
            SI._lock.unlock()
            SI._lock = None

    def test_second_process_quits_and_first_comes_front(self):
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        kind = f"test{os.getpid()}"
        self.assertTrue(SI.acquire(kind))
        self.assertEqual(second(kind).communicate(timeout=30)[0].strip(), "False")     # 窓が出る前（起動の途中）でも2つ目は終わる
        got = []
        server = SI.listen(lambda: got.append(1), kind=kind)
        p = second(kind)
        limit = QtCore.QDeadlineTimer(30000)
        while p.poll() is None and not limit.hasExpired():
            app.processEvents()
        app.processEvents()
        self.assertEqual(p.communicate()[0].strip(), "False")
        self.assertEqual(got, [1])
        server.close()

    def test_crashed_instance_does_not_block(self):
        kind = f"dead{os.getpid()}"
        code = f"import os; from nd287_app import single_instance as S; S.acquire({kind!r}); os._exit(1)"
        subprocess.run([sys.executable, "-c", code], cwd=ROOT, timeout=30)
        self.assertTrue(SI.acquire(kind))

    def test_practice_does_not_block_the_real_one(self):
        self.assertTrue(SI.acquire(f"practice{os.getpid()}"))
        self.assertEqual(second(f"main{os.getpid()}").communicate(timeout=30)[0].strip(), "True")


if __name__ == "__main__":
    unittest.main()
