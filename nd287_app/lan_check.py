"""機械につながらないとき、原因を「PC側のLANケーブルが抜けている」「PC側は生きていて機械側が怪しい」に分けて言う（Qt なし・読むだけ）。

2026-12-21 会社PCで USB-LAN(192.168.1.2) のケーブルが抜けていて 18号機につながらなかったのに、画面は
「機械が見つかりません（電源と LAN ケーブルを確かめてください）」だけで、PC側が原因と分からなかった（ゆうさん）。
Windows の GetAdaptersAddresses（ctypes・PowerShell を使わない）でアダプターの状態と IPv4 を読む。
"""
from __future__ import annotations

import ipaddress
import subprocess
import sys

OPER_UP = 1


def adapters():
    """[{"name","up","ips"}]（Ethernet・無線のみ。読めなければ None＝見分けられない）。Windows 以外は None。"""
    if not sys.platform.startswith("win"):
        return None
    try:
        import ctypes
        from ctypes import wintypes
        iphlpapi = ctypes.WinDLL("iphlpapi")
        size = wintypes.ULONG(0)
        flags = 0x10 | 0x20 | 0x8           # SKIP_ANYCAST・SKIP_MULTICAST・SKIP_DNS_SERVER（UNICAST は含める）
        iphlpapi.GetAdaptersAddresses(2, flags, None, None, ctypes.byref(size))
        buf = ctypes.create_string_buffer(size.value)
        if iphlpapi.GetAdaptersAddresses(2, flags, None, buf, ctypes.byref(size)) != 0:
            return None
        return _parse(ctypes, wintypes, buf)
    except Exception:
        return None


def _parse(ctypes, wintypes, buf):
    class SockAddr(ctypes.Structure):
        _fields_ = [("family", ctypes.c_ushort), ("data", ctypes.c_ubyte * 14)]

    class SockAddrLH(ctypes.Structure):
        _fields_ = [("addr", ctypes.POINTER(SockAddr)), ("len", ctypes.c_int)]

    class Unicast(ctypes.Structure):
        pass
    Unicast._fields_ = [("length", wintypes.ULONG), ("flags", wintypes.DWORD),
                        ("next", ctypes.POINTER(Unicast)), ("address", SockAddrLH)]

    class Adapter(ctypes.Structure):
        pass
    Adapter._fields_ = [
        ("length", wintypes.ULONG), ("ifindex", wintypes.DWORD),
        ("next", ctypes.POINTER(Adapter)), ("adapter_name", ctypes.c_char_p),
        ("first_unicast", ctypes.POINTER(Unicast)), ("first_anycast", ctypes.c_void_p),
        ("first_multicast", ctypes.c_void_p), ("first_dns", ctypes.c_void_p),
        ("dns_suffix", ctypes.c_wchar_p), ("description", ctypes.c_wchar_p), ("friendly_name", ctypes.c_wchar_p),
        ("phys", ctypes.c_ubyte * 8), ("phys_len", wintypes.DWORD), ("flags", wintypes.DWORD),
        ("mtu", wintypes.DWORD), ("iftype", wintypes.DWORD), ("oper", ctypes.c_int)]
    out = []
    p = ctypes.cast(buf, ctypes.POINTER(Adapter))
    while p:
        a = p.contents
        if a.iftype in (6, 71):                      # Ethernet・IEEE 802.11
            ips, u = [], a.first_unicast
            while u:
                sa = u.contents.address.addr
                if sa and sa.contents.family == 2:
                    d = sa.contents.data
                    ips.append(".".join(str(d[i]) for i in range(2, 6)))
                u = u.contents.next
            out.append({"name": a.friendly_name or a.description or "", "up": a.oper == OPER_UP, "ips": ips})
        p = a.next
    return out


def ping(host, timeout_ms=1000):
    """ping が通るか（Windows の ping.exe を1回）。使えなければ None。"""
    if not sys.platform.startswith("win"):
        return None
    try:
        r = subprocess.run(["ping", "-n", "1", "-w", str(int(timeout_ms)), host], capture_output=True,
                           timeout=timeout_ms / 1000 + 3, creationflags=0x08000000)
        return r.returncode == 0 and b"TTL=" in r.stdout.upper()
    except Exception:
        return None


def _same_net(ip, host):
    try:
        return ipaddress.ip_address(ip) in ipaddress.ip_network(f"{host}/24", strict=False)
    except ValueError:
        return False


def diagnose(hosts, *, adapter_list=None, ping_fn=ping):
    """つながらなかったとき。戻り {"kind","title","lines"}。kind: pc_cable（PC側のケーブル未接続）/ pc_net（PCにその網が無い）/
    no_ping（PC側は生きているが機械が答えない）/ no_port（ping は通るが FOCAS の窓口が開かない）/ unknown（見分けられない）。"""
    hosts = [h for h in hosts if h]
    ads = adapters() if adapter_list is None else adapter_list
    if ads is None or not hosts:
        return {"kind": "unknown", "title": "機械につながりません",
                "lines": ["機械の電源・LAN ケーブル（PC側と制御装置側の両方）・IP アドレスを確かめてください。"]}
    live = [a for a in ads if a["up"] and any(_same_net(ip, h) for ip in a["ips"] for h in hosts)]
    if not live:
        down = [a for a in ads if not a["up"]]
        mine = [a for a in down if any(_same_net(ip, h) for ip in a["ips"] for h in hosts)] or \
               [a for a in down if "usb" in a["name"].lower() or "lan" in a["name"].lower()]
        if mine:
            names = "・".join(a["name"] for a in mine if a["name"]) or "LAN アダプター"
            return {"kind": "pc_cable", "title": "LAN ケーブルが抜けています",
                    "lines": [f"PC の「{names}」が『ケーブル未接続』です。",
                              "PC 側: LAN ケーブル（USB-LAN アダプター）が PC と機械に差さっているか見てください。",
                              "制御装置側: 制御装置のイーサネットの差し口にケーブルが差さっているか、ランプが点いているか見てください。"]}
        return {"kind": "pc_net", "title": "PC に機械と同じ LAN がありません",
                "lines": [f"機械（{hosts[0]}）と同じ網（{hosts[0].rsplit('.', 1)[0]}.x）の LAN が、この PC にありません。",
                          "USB-LAN アダプターが差さっているか、IP アドレス（192.168.1.2 など）が入っているか見てください。"]}
    ok = [ping_fn(h) for h in hosts]
    if any(ok):
        return {"kind": "no_port", "title": "機械には届いていますが、FOCAS につながりません",
                "lines": ["ping は通ります。制御装置のイーサネットの設定（FOCAS・ポート 8193）が有効か見てください。"]}
    return {"kind": "no_ping", "title": "機械から返事がありません",
            "lines": ["PC 側の LAN はつながっています。",
                      "制御装置側: 電源が入っているか、LAN ケーブルが差さっているか（ランプ）、IP アドレスが合っているか見てください。"]}
