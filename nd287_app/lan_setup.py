# -*- coding: utf-8 -*-
"""機械が見えないとき、PC の LAN の口に、機械と話せる住所（IP）を入れる（2026-12-12 利用者）。

会社PCの本体の LAN の口は、ふだん住所を自動でもらう設定（DHCP）。機械（23号機など 192.168.1.1）に
直接つなぐと住所がもらえず、169.254.… の仮の住所のままになり、アプリから機械が見えない。
前は USB の LAN アダプターに 192.168.1.2 を入れて使っていた（そのアダプターが無いと止まった）。

ここでやること
・PC の口を調べる（読むだけ）: 線がつながっている有線の口と、その住所。
・直す口を決める: 線がつながっていて、機械と同じ網（/24）の住所が無い口。ほかの口がもう同じ網なら直さない。
・住所を入れる: 管理者で netsh を動かす（Windows の確認の窓が出る PC もある）。入れたあと、読み直して確かめる。
・もどす: その口を、住所を自動でもらう設定（DHCP）にもどす。

Wi-Fi・仮想の口（VPN など）は触らない。機械には何もしない。"""
import ipaddress
import json
import subprocess
import sys

CREATE_NO_WINDOW = 0x08000000


def _run_ps(script, timeout=20):
    """PowerShell を窓なしで動かして、出力（文字）を返す。"""
    kw = {}
    if sys.platform == "win32":
        kw["creationflags"] = CREATE_NO_WINDOW
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
                       capture_output=True, timeout=timeout, **kw)
    out = r.stdout or b""
    for enc in ("utf-8", "cp932"):
        try:
            return out.decode(enc)
        except UnicodeDecodeError:
            continue
    return out.decode("utf-8", "replace")


PORTS_PS = (
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
    "$a=@(Get-NetAdapter -Physical -ErrorAction SilentlyContinue | Where-Object { $_.MediaType -ne 'Native 802.11' "
    "-and $_.PhysicalMediaType -notmatch '802.11|Wireless' });"
    "$o=foreach($x in $a){ $ip=@(Get-NetIPAddress -InterfaceIndex $x.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue"
    " | ForEach-Object { $_.IPAddress + '/' + $_.PrefixLength });"
    " $d=(Get-NetIPInterface -InterfaceIndex $x.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue).Dhcp;"
    " $g=@(Get-NetRoute -InterfaceIndex $x.ifIndex -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue"
    " | ForEach-Object { [string]$_.NextHop });"
    " [pscustomobject]@{alias=$x.Name; desc=$x.InterfaceDescription; up=($x.Status -eq 'Up'); ips=$ip; dhcp=[string]$d; gw=$g} };"
    "ConvertTo-Json -Compress -Depth 3 @($o)"
)


def lan_ports(run=None):
    """有線の口の一覧 [{"alias","desc","up","ips":["a.b.c.d/24",…],"dhcp"}]。読めなければ []。"""
    run = run or _run_ps
    try:
        txt = (run(PORTS_PS) or "").strip()
        data = json.loads(txt) if txt else []
    except Exception:
        return []
    if isinstance(data, dict):
        data = [data]
    out = []
    for d in data or []:
        ips = d.get("ips") or []
        if isinstance(ips, str):
            ips = [ips]
        gw = d.get("gw") or []
        if isinstance(gw, str):
            gw = [gw]
        out.append({"alias": str(d.get("alias") or ""), "desc": str(d.get("desc") or ""), "up": bool(d.get("up")),
                    "ips": [str(i) for i in ips if i], "dhcp": str(d.get("dhcp") or ""),
                    "gw": [str(g) for g in gw if g and str(g) != "0.0.0.0"]})
    return [p for p in out if p["alias"]]


def _in_net(ip_with_prefix, net):
    try:
        return ipaddress.ip_address(str(ip_with_prefix).split("/")[0]) in net
    except ValueError:
        return False


def pc_ip_for(machine_ip):
    """機械と同じ網で PC に入れる住所。機械が .1 なら .2（前に使っていた住所と同じ）。機械が .2 なら .3。"""
    m = ipaddress.ip_address(machine_ip)
    net = ipaddress.ip_network(f"{machine_ip}/24", strict=False)
    for last in (2, 3, 10, 100):
        cand = ipaddress.ip_address(int(net.network_address) + last)
        if cand != m:
            return str(cand)
    return ""


def in_use_elsewhere(p):
    """その口が、会社の線（共有サーバー・インターネット）に使われているか。使われている口の住所は変えない。
    見分け: 外へ出る道（デフォルトゲートウェイ）がある、または、自動でもらった本物の住所（169.254 以外）がある。
    （2026-12-25: 会社の線だけがつながっていると、会社の口が「住所を入れる」の候補になっていた）"""
    if p.get("gw"):
        return True
    if str(p.get("dhcp") or "").strip().lower() in ("enabled", "1", "true"):
        for ip in p.get("ips") or []:
            try:
                a = ipaddress.ip_address(str(ip).split("/")[0])
            except ValueError:
                continue
            if a.version == 4 and not a.is_link_local and not a.is_loopback:
                return True
    return False


def plan_fix(ports, machine_ip):
    """直す口と入れる住所。{"alias","ip","mask","why"} か None（直すものが無い・決められない）。
    ・ほかの口がもう機械と同じ網の住所を持っていれば None（住所は合っている。電源か線を見る）。
    ・線がつながった有線の口で、同じ網の住所が無いものが1つだけのときに直す（2つ以上なら決めない）。"""
    try:
        net = ipaddress.ip_network(f"{machine_ip}/24", strict=False)
    except ValueError:
        return None
    if any(_in_net(ip, net) for p in ports for ip in p["ips"]):
        return None
    cands = [p for p in ports if p["up"] and not any(_in_net(ip, net) for ip in p["ips"]) and not in_use_elsewhere(p)]
    if len(cands) != 1:
        return None
    p = cands[0]
    ip = pc_ip_for(machine_ip)
    if not ip:
        return None
    now = "・".join(i.split("/")[0] for i in p["ips"]) or "なし"
    return {"alias": p["alias"], "desc": p["desc"], "ip": ip, "mask": "255.255.255.0",
            "why": f"「{p['alias']}」は線がつながっていますが、機械（{machine_ip}）と話せる住所がありません（今: {now}）。"}


def _elevated_netsh(args, run=None):
    """netsh を管理者で動かして終わるまで待つ。Windows の確認の窓で「いいえ」なら失敗。"""
    run = run or _run_ps
    quoted = ",".join("'" + str(a).replace("'", "''") + "'" for a in args)
    script = ("try { $p=Start-Process -FilePath netsh -ArgumentList @(" + quoted + ") -Verb RunAs -WindowStyle Hidden "
              "-Wait -PassThru; Write-Output ('rc=' + $p.ExitCode) } catch { Write-Output ('err=' + $_.Exception.Message) }")
    return (run(script, timeout=60) or "").strip()


def set_static(fix, run=None, ports=None):
    """fix（plan_fix の戻り）の口に住所を入れる。(ok, 文)。入れたあと読み直して確かめる。"""
    alias = fix["alias"]
    out = _elevated_netsh(["interface", "ipv4", "set", "address", f"name={alias}", "static", fix["ip"], fix["mask"]], run)
    after = (ports or lan_ports)(run)                     # 読み直して、本当に入ったか確かめる
    got = any(fix["ip"] == i.split("/")[0] for p in after if p["alias"] == alias for i in p["ips"])
    if got:
        return True, f"「{alias}」に {fix['ip']} を入れました。機械をさがし直します。"
    if "err=" in out:
        return False, ("住所を入れられませんでした（管理者で動かせませんでした: " + out.split("err=", 1)[1][:120] + "）。"
                       "PC の管理をしている人に、この口へ " + fix["ip"] + " を入れてもらってください。")
    return False, (f"住所を入れられませんでした（{out or '応答なし'}）。"
                   f"PC の管理をしている人に、「{alias}」へ {fix['ip']}（255.255.255.0）を入れてもらってください。")


def set_dhcp(alias, run=None):
    """その口を、住所を自動でもらう設定（DHCP）にもどす。(ok, 文)。"""
    out = _elevated_netsh(["interface", "ipv4", "set", "address", f"name={alias}", "source=dhcp"], run)
    if "err=" in out:
        return False, "もどせませんでした: " + out.split("err=", 1)[1][:120]
    return True, f"「{alias}」を、住所を自動でもらう設定にもどしました。"


def machine_ip(settings, registry_path=None):
    """機械の住所の見込み: 台帳でいちばん新しく使った IP → 設定の IP → 192.168.1.1。"""
    from . import focas_find
    try:
        reg = focas_find.load_registry(registry_path or focas_find.registry_path(settings))
        rows = sorted(reg.values(), key=lambda r: str(r.get("when") or ""), reverse=True)
        for r in rows:
            ip = str(r.get("ip") or "").strip()
            if ip and _lan_ip(ip):
                return ip
    except Exception:
        pass
    ip = str((settings or {}).get("focas_host") or "").strip()
    return ip if _lan_ip(ip) else "192.168.1.1"


def _lan_ip(ip):
    """LAN の機械の住所として使えるか（127.…（この PC の中）・169.254.…（仮の住所）は使わない）。"""
    try:
        a = ipaddress.ip_address(str(ip).strip())
    except ValueError:
        return False
    return a.version == 4 and not a.is_loopback and not a.is_link_local and not a.is_unspecified


def suggest_for(host, settings, run=None, registry_path=None):
    """つなぐ帯に入っている IP（host）に向けて、いまの PC で直すもの。host が LAN の住所でなければ、いつもの見込みの住所で。読むだけ。"""
    ip = str(host or "").strip()
    return plan_fix(lan_ports(run), ip if _lan_ip(ip) else machine_ip(settings, registry_path))


def suggest(settings, run=None, registry_path=None):
    """いまの PC で直すもの（plan_fix の戻り）か None。読むだけ。"""
    return plan_fix(lan_ports(run), machine_ip(settings, registry_path))
