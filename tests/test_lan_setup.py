# -*- coding: utf-8 -*-
"""機械が見えないとき、PC の LAN の口に住所を入れる（2026-12-12 利用者）。本物の PC の設定は変えない（偽の PowerShell）。"""
import json
import tempfile
import unittest
from pathlib import Path

from nd287_app import lan_setup as L


class FakePS:
    """偽の PowerShell。ports を返し、netsh の命令を覚える。apply=True なら住所が入ったことにする。"""
    def __init__(self, ports, apply=True, err=""):
        self.ports, self.apply, self.err, self.calls = ports, apply, err, []

    def __call__(self, script, timeout=20):
        if "Get-NetAdapter" in script:
            return json.dumps(self.ports, ensure_ascii=False)
        self.calls.append(script)
        if self.err:
            return "err=" + self.err
        if self.apply and "static" in script:
            ip = script.split("'static',")[1].split(",")[0].strip(" '")
            for p in self.ports:
                if f"name={p['alias']}" in script:
                    p["ips"] = [ip + "/24"]
        return "rc=0"


def eth(ips, up=True, alias="イーサネット"):
    return {"alias": alias, "desc": "Intel(R) Ethernet", "up": up, "ips": ips, "dhcp": "Enabled"}


class TestPlan(unittest.TestCase):
    def test_apipa_port_is_fixed_with_dot2(self):
        f = L.plan_fix(L.lan_ports(FakePS([eth(["169.254.167.182/16"])])), "192.168.1.1")
        self.assertEqual((f["alias"], f["ip"], f["mask"]), ("イーサネット", "192.168.1.2", "255.255.255.0"))
        self.assertIn("169.254.167.182", f["why"])

    def test_single_object_json(self):
        run = lambda s, timeout=20: json.dumps(eth([]), ensure_ascii=False)
        self.assertEqual(len(L.lan_ports(run)), 1)

    def test_already_in_the_machine_net(self):
        ps = FakePS([eth(["169.254.1.1/16"]), eth(["192.168.1.2/24"], alias="USB LAN")])
        self.assertIsNone(L.plan_fix(L.lan_ports(ps), "192.168.1.1"))

    def test_cable_not_connected(self):
        self.assertIsNone(L.plan_fix(L.lan_ports(FakePS([eth([], up=False)])), "192.168.1.1"))

    def test_two_candidates_not_decided(self):
        ps = FakePS([eth(["169.254.1.1/16"]), eth([], alias="USB LAN")])
        self.assertIsNone(L.plan_fix(L.lan_ports(ps), "192.168.1.1"))

    def test_company_port_is_never_a_candidate(self):
        """会社の線（共有サーバーにつながる口）の住所は変えない（2026-12-25）。"""
        company = dict(eth(["10.20.30.40/24"], alias="会社"), gw=["10.20.30.1"])
        self.assertIsNone(L.plan_fix(L.lan_ports(FakePS([company])), "192.168.1.1"))                 # 会社の線だけ: 出さない
        lease = eth(["172.16.5.9/24"], alias="会社")                                                  # 外へ出る道が読めなくても、自動でもらった本物の住所があれば会社の線
        self.assertIsNone(L.plan_fix(L.lan_ports(FakePS([lease])), "192.168.1.1"))
        both = [company, eth(["169.254.3.3/16"], alias="USB LAN")]
        f = L.plan_fix(L.lan_ports(FakePS(both)), "192.168.1.1")                                     # 会社＋機械の線: 機械の線の方に決まる
        self.assertEqual(f["alias"], "USB LAN")
        static_old = dict(eth(["192.168.0.5/24"], alias="USB LAN"), dhcp="Disabled")                 # 前の機械用の手入れの住所は、今までどおり直す
        self.assertEqual(L.plan_fix(L.lan_ports(FakePS([static_old])), "192.168.1.1")["alias"], "USB LAN")

    def test_pc_ip(self):
        self.assertEqual(L.pc_ip_for("192.168.1.1"), "192.168.1.2")
        self.assertEqual(L.pc_ip_for("192.168.1.2"), "192.168.1.3")
        self.assertEqual(L.pc_ip_for("10.0.5.20"), "10.0.5.2")

    def test_bad_json(self):
        self.assertEqual(L.lan_ports(lambda s, timeout=20: "oops"), [])


class TestApply(unittest.TestCase):
    def test_set_static_and_verify(self):
        ps = FakePS([eth(["169.254.1.1/16"])])
        fix = L.plan_fix(L.lan_ports(ps), "192.168.1.1")
        ok, msg = L.set_static(fix, ps)
        self.assertTrue(ok, msg)
        self.assertIn("-Verb RunAs", ps.calls[0])
        self.assertIn("'name=イーサネット','static','192.168.1.2','255.255.255.0'", ps.calls[0])

    def test_refused(self):
        ps = FakePS([eth(["169.254.1.1/16"])], err="操作はユーザーによって取り消されました。")
        ok, msg = L.set_static(L.plan_fix(L.lan_ports(ps), "192.168.1.1"), ps)
        self.assertFalse(ok)
        self.assertIn("管理者で動かせませんでした", msg)

    def test_not_applied(self):
        ps = FakePS([eth(["169.254.1.1/16"])], apply=False)
        ok, msg = L.set_static(L.plan_fix(L.lan_ports(ps), "192.168.1.1"), ps)
        self.assertFalse(ok)
        self.assertIn("192.168.1.2", msg)

    def test_dhcp_back(self):
        ps = FakePS([])
        ok, _m = L.set_dhcp("イーサネット", ps)
        self.assertTrue(ok)
        self.assertIn("source=dhcp", ps.calls[0])


class TestMachineIp(unittest.TestCase):
    def test_from_registry_newest(self):
        d = Path(tempfile.mkdtemp())
        p = d / "FOCAS機械台帳.csv"
        p.write_text("CNC ID,号機,IP,最後につないだ日時\nA,23,192.168.5.1,2026-12-05 10:48:36\nB,29,192.168.1.1,2026-11-25 14:13:30\n",
                     encoding="utf-8-sig")
        self.assertEqual(L.machine_ip({}, p), "192.168.5.1")

    def test_settings_then_default(self):
        missing = Path(tempfile.mkdtemp()) / "none.csv"
        self.assertEqual(L.machine_ip({"focas_host": "10.1.1.1"}, missing), "10.1.1.1")
        self.assertEqual(L.machine_ip({"focas_host": ""}, missing), "192.168.1.1")


if __name__ == "__main__":
    unittest.main()
