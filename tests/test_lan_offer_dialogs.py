# -*- coding: utf-8 -*-
"""かんたん作成④（プログラムを送る窓）・書く窓: 機械につながらない時、つなぐ帯の下に「LAN の口に住所を入れる」が出る。
会社の線（共有サーバーにつながる口）は候補にしない。本物の PC の設定は変えない（偽の PowerShell）。2026-12-25。"""
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_wizard_step4 as T                                           # noqa: E402
from test_lan_setup import FakePS, eth                                  # noqa: E402
from nd287_app import focas_client                                      # noqa: E402


class LanOfferInStep4(T.Step4Base):
    def pump(self, ok, what, secs=20):
        t0 = time.monotonic()
        while time.monotonic() - t0 < secs:
            self.app.processEvents()
            if ok():
                return
            time.sleep(0.01)
        self.fail(what)

    def failing(self, ports):
        """つなごうとすると失敗する機械＋偽の PowerShell。"""
        w = self.step4(settle=False)
        d = w._prog_dlg
        self.pump(lambda: d._connected and not d._busy and d._backup is not None, "初めのつなぎ")
        d.disconnect_machine()
        self.pump(lambda: not d._connected and not d._busy, "切る")
        ps = FakePS(ports)
        d.lan_offer.run = ps
        d.e_host.setText("192.168.1.1")
        orig = self.client.call
        state = {"fail": True}

        def call(cmd, args=None):
            if cmd == "connect" and state["fail"]:
                raise focas_client.FocasError("timeout", "機械から返事がありません。", {"kind": "timeout"}, "")
            return orig(cmd, args) if args is not None else orig(cmd)
        self.client.call = call
        return w, d, ps, state

    def test_button_appears_sets_address_and_reconnects(self):
        w, d, ps, state = self.failing([eth(["169.254.7.7/16"], alias="USB LAN")])
        self.assertTrue(d.lan_offer.isHidden())
        d.connect_machine()
        self.pump(lambda: not d._busy and not d.lan_offer.isHidden(), "住所を入れるボタンが出ません")
        self.assertIn("USB LAN", d.lan_offer.btn.text())
        self.assertIn("192.168.1.2", d.lan_offer.btn.text())
        self.assertEqual(ps.calls, [])                                  # 出しただけ。まだ PC の設定は変えていない
        w._tick_now_prog()
        self.assertIn("LAN の口に住所を入れる", w.now_raw)               # 上の帯が、下のボタンを案内する
        state["fail"] = False                                           # 住所が入れば、つながる
        d.lan_offer.btn.click()                                         # 1回押すだけ（アプリの窓・確認は無い）
        self.pump(lambda: d._connected and not d._busy, "住所を入れたあと、つなぎ直しません")
        self.assertEqual(len(ps.calls), 1)
        self.assertIn("'name=USB LAN','static','192.168.1.2','255.255.255.0'", ps.calls[0])
        self.assertTrue(d.lan_offer.btn.isHidden())

    def test_company_port_only_shows_no_button(self):
        company = dict(eth(["10.20.30.40/24"], alias="会社"), gw=["10.20.30.1"])
        w, d, ps, state = self.failing([company])
        d.connect_machine()
        self.pump(lambda: not d._busy and d.lan_offer._job is None and not d.lan_offer._timer.isActive(), "調べ終わりません")
        for _ in range(50):
            self.app.processEvents()
        self.assertTrue(d.lan_offer.isHidden())                         # 会社の線の住所は変えない
        self.assertEqual(ps.calls, [])


if __name__ == "__main__":
    unittest.main()


import test_focas_write_dialog as B                                    # noqa: E402


class LanOfferInWriteDialog(B.WriteDialogBase):
    """書く窓（かんたん作成③の中身）も同じ。"""

    @classmethod
    def setUpClass(cls):
        B.setUpModule()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        B.tearDownModule()

    def test_button_appears_when_connect_fails(self):
        d = self.dialog()
        ps = FakePS([eth(["169.254.7.7/16"], alias="USB LAN")])
        d.lan_offer.run = ps
        d.e_host.setText("192.168.1.1")
        orig = self.client.call
        state = {"fail": True}

        def call(cmd, args=None):
            if cmd == "connect" and state["fail"]:
                raise focas_client.FocasError("timeout", "機械から返事がありません。", {"kind": "timeout"}, "")
            return orig(cmd, args) if args is not None else orig(cmd)
        self.client.call = call
        d.b_connect.click()
        t0 = time.monotonic()
        while time.monotonic() - t0 < 20 and (d._busy or d.lan_offer.isHidden()):
            self.app.processEvents()
            time.sleep(0.01)
        self.assertFalse(d.lan_offer.isHidden())
        self.assertIn("192.168.1.2", d.lan_offer.btn.text())
        state["fail"] = False
        d.lan_offer.btn.click()
        t0 = time.monotonic()
        while time.monotonic() - t0 < 20 and not (d._connected and not d._busy):
            self.app.processEvents()
            time.sleep(0.01)
        self.assertTrue(d._connected)
        self.assertEqual(len(ps.calls), 1)
