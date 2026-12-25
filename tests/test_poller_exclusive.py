# -*- coding: utf-8 -*-
"""見張り（MachinePoller）の糸が動いている本物の形で、run_exclusive が作った接続を落とされないこと。
（2026-12-25 1135 の本物: 「O7900 を呼び出す」の自動選択が 'NoneType' object has no attribute 'call' で失敗。偽の見張りでは通っていた）"""
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_client import DirectClient                      # noqa: E402
from nd287_app import easy_machine                         # noqa: E402


class TestRunExclusive(unittest.TestCase):
    def test_connection_survives_while_the_watch_thread_runs(self):
        p = easy_machine.MachinePoller({"focas_host": "127.0.0.1"}, lambda st: DirectClient(), port_open=lambda *a, **k: True, interval=0.05)
        p.start()
        self.addCleanup(p.stop)
        time.sleep(0.3)
        bad = []
        for _ in range(30):
            def fn(cl, host, port):
                time.sleep(0.35)                           # 見張りの糸が止まったまま 0.2 秒ごとに回る間、つないだままでいる
                return cl.call("status")
            try:
                r = p.run_exclusive(fn)
                if not r:
                    bad.append(r)
            except Exception as e:                         # noqa: BLE001
                bad.append(repr(e))
            time.sleep(0.01)
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
