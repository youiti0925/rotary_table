# -*- coding: utf-8 -*-
"""はじめてモード「機械に入れる」の中身（Qt なし。画面なしで試験できる）。

かんたん作成の窓を中に入れる代わりに、短い画面を順に出す（easy_machine_in_ui.py）。
決め方はここ（新しい決め方は作らない。今ある部品を順に呼ぶ）:
  順番       受注伝票番号 → 製品 → 号機（マスタで自動）→ つなぐ → 機械を読んで号機・軸を確かめる → 書く。
             どの制御装置かは製品が決まってから分かるので、つなぐのは号機が決まったあと
             （すでにつながっている機械があれば、先に読んで、その号機を使う＝例外の道）
  つなぐ     読むだけ（identify・各軸の 2020/2165・状態・アラーム）。号機は machine_decide.identify_unit
  決める     軸は machine_decide.choose_axes。モーターは「軸を決めたあと、その軸の 2020 が製品と同じか」
  控え・一覧 focas_backup.take_backup（読むだけ）→ cli_write と同じ plan_writes
  書く       書込の許可は SW0100 では判断しない。先に「書き試し」（今と同じ値を1件書いて読み戻す。人が押す）。
             機械が断ったら（戻り値 7）止める。ほかの点検（非常停止だけ・運転中でない・CNC ID・控え・許したアラーム）は全部残す。
  確かめる   電源の入れ直しのあと、読み戻す（N1815 の APZ は、原点復帰のあと機械が 1 に戻すので、そのときは「合っている」）
機械には、書く画面の「書く」「書き試し」を押したときだけ書く。ここの関数は、呼ばれたとき以外は何もしない。
"""
import re
import time

from . import (controllers, fanuc, focas_backup, focas_client, focas_find, focas_ops, machine_decide, masters, no_estop,
               wizard_probe)
from . import wizard_programs as WP

AXES = controllers.AXES
BATTERY_CODES = {"DS0306": "切れています", "DS0307": "弱っています", "DS0308": "弱っています"}
POWER_TYPE_BIT = 0x40            # 型コードのこの印があれば、書いたあと電源の入れ直しが要る（利用者の指示。実機での意味は未確認）
ORIGIN_NO = 1815                 # 原点の設定（APZ＝bit4。「位置を決めた」印。機械が決めるビット）
APZ_BIT = 4

WRITE_REFUSED_TEXT = ("機械がパラメータ書込を受け付けませんでした。機械のセッティング画面で『パラメータ書込』を 1 にしてください")


class EasyError(Exception):
    """利用者に出す一文（やさしい言葉）。"""


# ------------------------------------------------------------------ アラームの無視
def ignore_list(settings, unit):
    return focas_ops.ignored_codes(settings, unit)


def split_alarms(alarms, settings, unit):
    """(出すアラーム, 無視中のアラーム)。"""
    ign = set(ignore_list(settings, unit))
    shown, hidden = [], []
    for a in alarms or []:
        (hidden if str(a.get("code") or "").upper() in ign else shown).append(a)
    return shown, hidden


def add_ignore(settings, unit, code):
    """［この機械では無視する］。unit が空なら "*"（全部の機械）。もう入っていれば何もしない。"""
    key = str(unit) if str(unit or "").strip() else "*"
    d = dict(settings.get("alarm_ignore") or {})
    cur = [str(c).upper() for c in d.get(key) or []]
    if str(code).upper() not in cur:
        cur.append(str(code).upper())
    d[key] = cur
    settings["alarm_ignore"] = d
    return key


def remove_ignore(settings, unit, code):
    """［無視をやめる］。その号機の分と "*" の分の両方から外す。"""
    d = {k: [c for c in v if str(c).upper() != str(code).upper()]
         for k, v in dict(settings.get("alarm_ignore") or {}).items() if str(k) in (str(unit), "*")}
    full = dict(settings.get("alarm_ignore") or {})
    full.update(d)
    settings["alarm_ignore"] = {k: v for k, v in full.items() if v}
    return settings["alarm_ignore"]


def axis_letter(a):
    """アラームの軸番号（1 から）→ 軸の文字。無ければ ''。"""
    try:
        n = int((a or {}).get("axis") or 0)
    except (TypeError, ValueError):
        return ""
    return AXES[n - 1] if 1 <= n <= len(AXES) else ""


def battery_lines(alarms):
    """電池のアラーム（DS0306〜0308）→ 利用者向けの文。"""
    out = []
    for a in alarms or []:
        code = str(a.get("code") or "").upper()
        if code in BATTERY_CODES:
            ax = axis_letter(a)
            where = f"{ax}軸の位置を覚える電池" if ax else "位置を覚える電池"
            tail = "が切れています。すぐ交換してください" if code == "DS0306" else "が弱っています。早めに交換してください"
            out.append(f"{where}{tail}")
    return out


def other_alarm_lines(alarms):
    """電池以外で出ているアラームの一行。"""
    return [f"{a.get('code')} {a.get('text', '')}".strip() for a in alarms or []
            if str(a.get("code") or "").upper() not in BATTERY_CODES]


# ------------------------------------------------------------------ 製品から号機を決める（機械につなぐ前）
def needs_line(products):
    """「回転 160A・傾斜 80A（200V）」。必要な容量を1行で。"""
    import re as _re
    parts = []
    for p in products:
        cap = str(p.get("cap") or "")
        s = f"{p.get('kind') or ''} {cap or '容量不明'}".strip()
        m = _re.match(r"\s*(\d+(?:\.\d+)?)\s*A", cap)
        if m and "400" in str(p.get("voltage") or ""):
            # 400V品を200Vの号機に付けるときは×2（軸の決め方 11-24）。表示と絞り込みを同じ数字に（2026-12-12 洗い出し A9）
            s += f"（400V → 200V の号機では {float(m.group(1)) * 2:g}A の軸）"
        parts.append(s)
    volts = sorted({str(p.get("voltage") or "") for p in products if p.get("voltage")})
    return "・".join(parts) + (f"（{'・'.join(volts)}）" if volts else "")


def ledger_ip(settings, unit):
    """台帳にある、その号機の機械の IP（いちばん新しいもの）。無ければ ''。"""
    try:
        reg = focas_find.load_registry(focas_find.registry_path(settings))
    except Exception:
        return ""
    rows = sorted((r for r in reg.values() if str(r.get("unit")) == str(unit) and r.get("ip")),
                  key=lambda r: r.get("when", ""), reverse=True)
    return rows[0]["ip"] if rows else ""


def lan_guide(settings, unit):
    """機械側の LAN のつなぎ方（つなぐ画面の案内）。"""
    ip = ledger_ip(settings, unit)
    lines = [f"{unit}号機の電源を入れ（操作盤の緑の「入」）、LAN ケーブルで PC と機械をつないでください。",
             "機械の LAN（イーサネット）の設定は済んでいるものとします。つないだら［つなぐ］を押します（読むだけです。何も書きません）。"]
    if ip:
        lines.append(f"前につないだときの IP: {ip}")
    return lines


def fits_unit(idn, unit):
    """つないだ機械（identify の結果）が、決めた号機か。戻り値 "ok"（決めた号機）・"other"（別の号機）・"unknown"（登録がない）。"""
    if idn.get("unknown"):
        return "unknown"
    return "ok" if str(unit) in [str(u) for u in idn.get("units") or []] else "other"


# ------------------------------------------------------------------ つなぐ（読むだけ）
def _lan_diag(settings, reg, port):
    """つながらない原因（PC側のケーブル抜け等）。診断が失敗しても元の文のまま進む。"""
    try:
        from . import lan_check
        return lan_check.diagnose(wizard_probe.candidate_hosts(settings, reg))
    except Exception:
        return None


def read_machine(settings, client_factory, *, port_open=None, on_client=None):
    """機械を読む（書かない・控えも取らない）。戻り値 {"ok","error","probe","status","alarms","ident"}。
    probe は wizard_probe.read_machine と同じ形（号機は CNC ID が台帳にあるときだけ入る）。"""
    port_open = port_open or focas_find.port_open
    try:
        port = int(settings.get("focas_port", focas_find.DEFAULT_PORT))
    except (TypeError, ValueError):
        port = focas_find.DEFAULT_PORT
    reg = focas_find.registry_path(settings)
    try:
        host = next((ip for ip in wizard_probe.candidate_hosts(settings, reg) if port_open(ip, port, timeout=0.3)), "")
    except Exception as e:
        return {"ok": False, "error": str(e)}
    if not host:
        return {"ok": False, "lan": _lan_diag(settings, reg, port),
                "error": "機械が見つかりません（電源と LAN ケーブルを確かめてください）"}
    client = None
    try:
        client = client_factory(settings)
        if on_client:
            on_client(client)
        client.call("connect", {"host": host, "port": port, "timeout": focas_client.connect_timeout(settings),
                                "families": dict(settings.get("focas_families") or {})})
        ident = client.call("identify")
        names = ident.get("axis_names") or []
        n = max(1, min(len(names) or wizard_probe.MAX_AXES, wizard_probe.MAX_AXES))
        items = []
        for k in range(1, n + 1):
            items += [{"no": wizard_probe.MOTOR_ID_PARAM, "label": f"A{k}"},
                      {"no": wizard_probe.AMR_PARAM, "label": f"A{k}"},
                      {"no": 2084, "label": f"A{k}"}, {"no": 2085, "label": f"A{k}"}]     # ギヤ比（製品の容量が分からないとき、軸の見当に使う。読むだけ）
        res = client.call("param_read_many", {"items": items})
        axes = {k: {"motor_id": "", "amr": ""} for k in range(1, n + 1)}
        names_of = {wizard_probe.MOTOR_ID_PARAM: "motor_id", wizard_probe.AMR_PARAM: "amr", 2084: "g2084", 2085: "g2085"}
        for it in res.get("items", []):
            if not it.get("ok"):
                continue
            k = int(str(it.get("label", "A0"))[1:] or 0)
            key = names_of.get(it.get("no"))
            if k in axes and key:
                axes[k][key] = wizard_probe._clean(it.get("value"))
        status = client.call("status")
        try:
            alarms = list(client.call("alarms").get("alarms") or [])
        except Exception:
            alarms = None
        cnc_id = ident.get("cnc_id") or ""
        unit = focas_find.unit_for(reg, cnc_id) if cnc_id else ""
        probe = {"host": host, "port": port, "unit": unit, "unit_from": "registry" if unit else "", "unit_guess": [],
                 "cnc_type": str(ident.get("cnc_type") or "").strip(), "mt_type": str(ident.get("mt_type") or "").strip(),
                 "cnc_id": cnc_id, "axis_names": list(names), "axes": axes,
                 "detached": wizard_probe.read_detached(client, list(names))}
        return {"ok": True, "probe": probe, "status": status, "alarms": alarms, "ident": ident}
    except Exception as e:
        return {"ok": False, "error": f"機械を読めませんでした（{getattr(e, 'message', None) or e}）"}
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass


def read_loop_state(settings, client_factory, *, port_open=None):
    """機械の今の「位置を読む検出器」がフルかセミかを読む（読むだけ。書かない）。1815 の #1（1＝フル）を全軸で見る。
    戻り値 {"ok","state":"フル"/"セミ"/""（読めない・軸で違う）,"error","values":{軸:値}}。"""
    from . import fanuc_param
    port_open = port_open or focas_find.port_open
    try:
        port = int(settings.get("focas_port", focas_find.DEFAULT_PORT))
    except (TypeError, ValueError):
        port = focas_find.DEFAULT_PORT
    reg = focas_find.registry_path(settings)
    try:
        host = next((ip for ip in wizard_probe.candidate_hosts(settings, reg) if port_open(ip, port, timeout=0.3)), "")
    except Exception as e:
        return {"ok": False, "state": "", "error": str(e), "values": {}}
    if not host:
        return {"ok": False, "state": "", "error": "機械が見つかりません", "values": {}}
    client = None
    try:
        client = client_factory(settings)
        client.call("connect", {"host": host, "port": port, "timeout": focas_client.connect_timeout(settings),
                                "families": dict(settings.get("focas_families") or {})})
        ident = client.call("identify")
        names = ident.get("axis_names") or []
        n = max(1, min(len(names) or wizard_probe.MAX_AXES, wizard_probe.MAX_AXES))
        res = client.call("param_read_many", {"items": [{"no": 1815, "label": f"A{k}"} for k in range(1, n + 1)]})
        vals, modes = {}, set()
        for it in res.get("items", []):
            if it.get("ok"):
                vals[it.get("label")] = wizard_probe._clean(it.get("value"))
                modes.add(fanuc_param.closed_loop_mode(it.get("value"), 1, 1))
        state = next(iter(modes)) if len(modes) == 1 else ""
        return {"ok": True, "state": state, "error": "" if state else "1815 を読めないか、軸ごとに違います", "values": vals}
    except Exception as e:
        return {"ok": False, "state": "", "error": f"機械を読めませんでした（{getattr(e, 'message', None) or e}）", "values": {}}
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass


def identify(probe, controllers_list):
    """号機を決める（machine_decide.identify_unit。IP は使わない）。系列（31i と 35i など）の違う号機は外す。
    戻り値 {"unit","units","how","unknown"}。"""
    idn = dict(machine_decide.identify_unit(probe, controllers_list, (probe or {}).get("unit") or ""))
    if idn["how"] in ("容量", "複数"):
        ty = re.sub(r"\D", "", str((probe or {}).get("cnc_type") or "")) or "0"

        def same_series(u):
            c = next((x for x in controllers_list if str(x.unit) == str(u)), None)
            m = re.match(r"\s*(\d+)", str(c.cnc or "")) if c is not None else None
            return not m or m.group(1).lstrip("0") == ty.lstrip("0")
        units = [u for u in idn["units"] if same_series(u)]
        idn["units"] = units
        idn["unit"] = units[0] if len(units) == 1 else ""
        if not units:
            idn.update(how="無し", unknown=True)
    return idn


def unit_phrase(idn):
    """「21号機」「20号機か21号機（同じ仕様）」。決まらなければ ''。"""
    u = idn.get("units") or []
    if len(u) == 1:
        return f"{u[0]}号機"
    if len(u) > 1:
        return "か".join(f"{x}号機" for x in u) + "（同じ仕様）"
    return ""


def unit_candidates_for_register(idn, controllers_list, probe):
    """登録の欄に先に入れる号機の候補（容量が合うもの）。"""
    caps = machine_decide.machine_caps(probe)
    return [str(c.unit) for c in controllers_list if caps and {a: c.caps[a] for a in c.axes()} == caps]


def controller_of(controllers_list, unit):
    return next((c for c in controllers_list if str(c.unit) == str(unit)), None)


def mismatch_lines(probe, ctl):
    """機械の 2165 とマスタの行の食い違い（赤い帯）。戻り値 {"lines","caps","order"}（直せるのはマスタの行だけ）。"""
    if ctl is None:
        return {"lines": [], "caps": {}, "order": []}
    return wizard_probe.master_diff(ctl, probe, lambda k: AXES[k - 1] if 1 <= k <= len(AXES) else str(k))


def axes_summary(probe):
    """「X 85A／Y 165A…」"""
    caps = machine_decide.machine_caps(probe)
    return "　".join(f"{a} {c}" for a, c in caps.items())


def master_probe(ctl):
    """つなぐ前の見込み用に、制御装置マスタの軸ごとの容量を「機械から読んだ形」（2165）にしたもの。
    決める規則は、つないだあとと同じ choose_axes を使う（別の規則を作らない。2026-12-24 ゆうさん「繋ぐ前に軸選択を」）。"""
    axes = {}
    if ctl is not None:
        for a in ctl.axes():
            m = re.match(r"\s*(\d+)", str(ctl.caps.get(a) or ""))
            if m:
                axes[AXES.index(a) + 1] = {"amr": str(int(m.group(1)) + 5)}
    return {"axes": axes}


def pre_axes(products, ctl, motors=None):
    """つなぐ前に、「この線を何軸につなぐか」を決める（制御装置マスタの容量と製品の必要容量から）。
    戻り値 [{"kind","axis","cands","reason"}]。axis が "" のときは reason に理由（推測の軸は出さない）:
    マスタに容量が無い・製品の容量が分からない・合う軸が無い・同じ容量の軸が複数あり、モーター番号を読まないと決まらない。"""
    motors = list(motors or [])
    motors += [None] * (len(products) - len(motors))
    prods = []
    for p, m in zip(products, motors):
        q = {"cap": p.get("cap") or "", "voltage": p.get("voltage") or "", "motor_id": p.get("motor_id") or "",
             "values": p.get("values") or {}, "temp": m is not None}
        if m is not None:
            q.update(cap=m.get("cap") or "", voltage=m.get("voltage") or "")
        prods.append(q)
    mp = master_probe(ctl)
    mv = re.search(r"(\d+)\s*V", str(getattr(ctl, "voltage", "") or "").upper()) if ctl is not None else None
    chosen = machine_decide.choose_axes(prods, mp, f"{mv.group(1)}V" if mv else "")
    out = []
    for p, q, c in zip(products, prods, chosen):
        need = q["cap"]
        if need and q["voltage"] and mv and q["voltage"] != f"{mv.group(1)}V":
            need = machine_decide.seiban_flow.equivalent_cap(need, q["voltage"], f"{mv.group(1)}V") or need
        row = {"kind": p.get("kind") or "", "axis": "", "cands": list(c["alternatives"]), "reason": "", "need": need}
        if not mp["axes"]:
            row["reason"] = "この号機は、会社の表（マスタ）に軸の容量が入っていません"
        elif not q["cap"]:
            row["reason"] = "容量が分かりません（製品データ・仮モーターに書いていません）"
        elif not c["alternatives"]:
            row["reason"] = "この号機に、必要な容量の軸がありません"
        elif len(c["alternatives"]) > 1:
            row["reason"] = "・".join(c["alternatives"]) + " が同じ容量です。線をつなぐ軸を選んでください"
        else:
            row["axis"] = c["alternatives"][0]
        out.append(row)
    return out


def pre_unsafe(pre, probe, ctl):
    """つなぐ前に決めた軸のうち、機械の読みでは書くと危ない物。[(種類, 軸, 機械の容量, 先に見込んだ容量)]。
    止めるのは、その軸が機械に無い・容量（2165）が違う時だけ。モーター番号の違い（これから書き換える値）では止めない
    （2026-12-24 ゆうさん「電源を落とす手間」。選んだ軸の容量が合っていれば、その選択を守る）。"""
    have = machine_decide.machine_caps(probe)
    out = []
    for r in pre:
        a = r.get("axis")
        if not a:
            continue
        want = str((ctl.caps.get(a) if ctl is not None else "") or "")
        need = str(r.get("need") or "")
        if have.get(a, "") != want or (need and have.get(a, "") != need):
            out.append((r["kind"], a, have.get(a, ""), want))
    return out


def pre_mismatch(pre, rows):
    """つないだあとに機械の読みで決めた軸（rows）が、つなぐ前に決めた軸（pre）と違う所。[(種類, 先の軸, 機械の読みの軸)]。"""
    got = {str(r.get("kind") or ""): r.get("axis") or "" for r in rows or []}
    return [(p["kind"], p["axis"], got[p["kind"]]) for p in pre
            if p.get("axis") and got.get(p["kind"]) and got[p["kind"]] != p["axis"]]


# ------------------------------------------------------------------ 決める
def decide_rows(products, probe, ctl, motors=None, product_said=None):
    """製品ごとの {"kind","axis","alternatives","why","motor","motor_id","pid"}。
    軸は choose_axes（400V×2 もそこ）。モーターは「決めた軸の 2020 が製品の 2020 と同じなら製品、違えば仮（機械のいまの番号）」。
    motors（2026-12-13）: 製品と同じ順の、人が先に言った仮モーター（temp_motor.find の戻り。番号が分からないときは {}）か
    None（製品のモーター）。仮モーターを言った製品は、軸を仮モーターの容量・番号で探し、機械の 2020 が何であっても仮モーター扱い。"""
    motors = list(motors or [])
    motors += [None] * (len(products) - len(motors))
    said = [m is not None for m in motors]
    orig = products
    products = []
    for p, m in zip(orig, motors):                         # 軸を探す元を、仮モーターの容量・電圧・番号にする（製品の値は pid に残す）
        q = dict(p)
        if m is not None:
            q.update(cap=m.get("cap") or "", voltage=m.get("voltage") or "", motor_id=m.get("no") or "",
                     _pid=p.get("motor_id") or "")
        products.append(q)
    # マスタの電圧は「AC200V」、製品は「200V」。choose_axes は文字の一致で見るので、数字＋Vにそろえて渡す
    # （machine_decide のすき間。そろえないと、200V の製品でも読み替えを試して軸が決まらない）
    m = re.search(r"(\d+)\s*V", str(getattr(ctl, "voltage", "") or "").upper()) if ctl is not None else None
    voltage = f"{m.group(1)}V" if m else ""
    prods = [{"cap": p.get("cap") or "", "voltage": p.get("voltage") or "", "motor_id": p.get("motor_id") or "",
              "values": p.get("values") or {}, "gear": p.get("gear") or "",
              "temp": "_pid" in p} for p in products]
    chosen = machine_decide.choose_axes(prods, probe, voltage)
    rows = []
    for p, c in zip(products, chosen):
        rows.append({"kind": p.get("kind") or "", "axis": c["axis"], "alternatives": list(c["alternatives"]),
                     "why": c["why"], "pid": str(p.get("motor_id") or "").strip()})
    said_p = list(product_said) if isinstance(product_said, (list, tuple)) else [bool(product_said)] * len(rows)
    said_p += [False] * (len(rows) - len(said_p))
    for r, s_ in zip(rows, said_p):                        # 人が「製品のモーター」と言った（2026-12-24）: 機械の番号が違っても製品の番号を書く
        r["said_product"] = bool(s_)
    for r, m, p in zip(rows, motors, products):
        if m is not None:                                  # pid は「機械の軸に入っているはずの番号」＝仮モーターの番号（軸を探すため）
            r["said_temp"], r["temp"], r["product_pid"] = True, dict(m), str(p.get("_pid") or "").strip()
            r["said_product"] = False
    # 容量で決めた軸でも、ギヤ比（2084/2085）が製品と違い、ほかの候補の軸と合うなら、合う方にする（2026-12-12 29号機の TWA-200:
    # Z・A とも 40A・モーター 273。容量だけだと傾斜→Z になるが、機械の A は 1/250 で製品の傾斜と同じ）。決めたことは人が確かめる
    gears = [_product_gear(p.get("values") or {}, p.get("gear")) for p in prods]

    def gear_ok(i, a):
        return bool(gears[i] and a and _machine_gear(probe, a) == gears[i])
    for i, ri in enumerate(rows):
        if not ri["axis"] or not gears[i] or gear_ok(i, ri["axis"]):
            continue
        for j, rj in enumerate(rows):
            if j != i and rj["axis"] and gear_ok(i, rj["axis"]) and rj["axis"] in ri["alternatives"] \
                    and ri["axis"] in rj["alternatives"] and not gear_ok(j, rj["axis"]):
                ri["axis"], rj["axis"] = rj["axis"], ri["axis"]
                for k in (i, j):
                    rows[k]["why"] = (rows[k]["why"] + "。" if rows[k]["why"] else "") + \
                        f"ギヤ比（{gears[k][0]}/{gears[k][1]}）が同じ軸にしました" if gears[k] else rows[k]["why"]
                    rows[k]["confirm"] = True
                break
        else:
            taken = {r["axis"] for r in rows if r["axis"]}
            alt = [a for a in ri["alternatives"] if a not in taken and gear_ok(i, a)
                   and (not ri["pid"] or ri.get("said_temp") or _machine_motor(probe, a) == ri["pid"])]
            if alt:
                ri["axis"] = alt[0]
                ri["why"] = (ri["why"] + "。" if ri["why"] else "") + f"ギヤ比（{gears[i][0]}/{gears[i][1]}）が同じ軸にしました"
                ri["confirm"] = True
    # 容量が合う軸が機械に無いとき（仮のモーターを付けている軸など）は、決められないので、残りの軸を選べるようにする
    # 製品の容量が分からないとき（データに書いていない。2026-12-12 推定はやめた）も同じ。推定の容量で軸を決めない。
    # モーター番号（2020）が製品と同じ軸を先に並べて、どれがそうかを書く（決めるのは人）
    used = {r["axis"] for r in rows if r["axis"]}
    free = [a for a in machine_decide.machine_caps(probe) if a not in used]
    # 2026-12-12 利用者「選んだものが今のモーターと合っていれば、そのまま使えて、容量もどの軸か画面に出して、
    # これでいく？にして、それでもこっちで選べる」: モーター番号（2020）が製品と同じ軸を、ギヤ比（2084/2085）も見て仮に決める。
    free0 = list(free)                                     # 選べる軸（入れ替えもできるよう、ほかの製品が仮に取った軸も入れる）
    for p, r in zip(prods, rows):
        if r["axis"]:
            continue
        # 仮モーターの番号は機械の 2020（前のモーターのまま）と比べて軸を決めない（2026-12-23）
        same0 = [a for a in free0 if r["pid"] and not r.get("said_temp") and _machine_motor(probe, a) == r["pid"]]
        r["alternatives"] = same0 + [a for a in free0 if a not in same0]
        same = [a for a in same0 if a in free]
        lead = (("仮モーターの容量が分かりません" if r.get("said_temp") else "製品の容量が分かりません（製品データにありません）")
                if not p["cap"] else f"容量 {p['cap']} の軸が機械にありません")
        if same:
            gear = _product_gear(p.get("values") or {}, p.get("gear"))
            by_gear = [a for a in same if gear and _machine_gear(probe, a) == gear]
            pick = (by_gear or same)[0]
            free.remove(pick)
            r["axis"], r["confirm"] = pick, True
            r["why"] = (f"{lead}。機械のモーター番号が{'選んだ仮モーター' if r.get('said_temp') else '製品'}と同じ（{r['pid']}）"
                        + (f"・ギヤ比も同じ（{gear[0]}/{gear[1]}）" if pick in by_gear else "") + "の軸にしました。違えば変えてください")
        else:
            r["why"] = f"{lead}。モーター番号が同じ軸もありません。使う軸を選んでください（仮モーターなら、付けた軸）"
    # 人はどの軸にも選び直せる（2026-12-12 利用者「それでもこっちで選択もできる」）。合う軸を先に、ほかを後ろに並べる
    all_axes = list(machine_decide.machine_caps(probe)) or [a for a in AXES[:len((probe or {}).get("axes") or {})]]
    for p, r in zip(prods, rows):
        r["alternatives"] = list(r["alternatives"]) + [a for a in all_axes if a not in r["alternatives"]]
        r["need"] = p["cap"]
    set_motors(rows, probe)
    return rows


def file_gear(f):
    """製品データ1つの 2084/2085 を「1/250」の形で（値が読めていればそれ、無ければファイルを読むだけ）。分からなければ ""。"""
    vals = f.get("values") or {}
    g = _product_gear(vals)
    if not g and f.get("path"):
        try:
            from . import prm_format
            with open(f["path"], "rb") as fh:
                raw = fh.read()
            text = raw.decode("cp932", errors="replace")
            got = {r[0].strip(): (r[4] if len(r) > 4 else "") for r in prm_format.parse_prm(text)["rows"] if r}
            g = _product_gear({2084: got.get("2084", ""), 2085: got.get("2085", "")})
        except Exception:
            g = None
    return f"{g[0]}/{g[1]}" if g else ""


def _product_gear(values, text=""):
    """製品のギヤ比 (2084, 2085)。値に無ければ、製品データの見出しの「1/250」から。"""
    g = (str(values.get(2084, values.get("2084", "")) or "").strip("' "), str(values.get(2085, values.get("2085", "")) or "").strip("' "))
    if all(g):
        return g
    m = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*", str(text or "").strip("' "))
    return (m.group(1), m.group(2)) if m else None


def _machine_gear(probe, letter):
    ax = ((probe or {}).get("axes") or {}).get(AXES.index(letter) + 1) or {}
    g = (str(ax.get("g2084") or "").strip(), str(ax.get("g2085") or "").strip())
    return g if all(g) else None


def axis_label(probe, letter):
    """軸を選ぶときに添える、機械から読んだ中身（例「モーター 273・40A」）。読めなければ ""。"""
    if not letter:
        return ""
    mid = _machine_motor(probe, letter)
    cap = machine_decide.machine_caps(probe).get(letter, "")
    return "・".join(x for x in ((f"モーター {mid}" if mid else ""), cap) if x)


def _machine_motor(probe, letter):
    if not letter:
        return ""
    ax = ((probe or {}).get("axes") or {}).get(AXES.index(letter) + 1) or {}
    return str(ax.get("motor_id") or "").strip()


def set_motors(rows, probe):
    for r in rows:
        r["info"] = axis_label(probe, r["axis"])           # 画面に出す「機械: モーター 273・40A」
        mid = _machine_motor(probe, r["axis"])
        if r.get("said_temp"):                             # 人が仮モーターと言った: 機械の番号が何でも仮（2020 は書かない）
            want = str((r.get("temp") or {}).get("no") or "")
            r.update(motor="temp", motor_id=mid, temp_differs=bool(want and mid and want != mid))
        elif r.get("said_product") and r["axis"]:         # 人が製品のモーターと言った: 機械の番号が違う・読めなくても、製品の番号を書く（仮モーターにしない）
            r.update(motor="product", motor_id=mid, motor_unread=False,
                     motor_rewrite=bool(r["pid"] and mid != r["pid"]), motor_cur_unread=not mid or mid == "0")
        elif r["pid"] and mid and r["pid"] == mid:
            r.update(motor="product", motor_id=mid)
        else:
            # 番号が違う → 仮モーター。機械の番号が読めない／製品の番号が分からないときも 2020 は書かない（motor は "temp" のまま）が、
            # 「仮モーター」とは言わない（motor_unread。機番の末尾を I にしない。2026-12-13 流れの写真 No.029・045）
            r.update(motor="temp", motor_id=mid, motor_unread=bool(r["axis"]) and not (mid and r["pid"]))
    return rows


def change_axis(rows, idx, new_axis, probe):
    """［変える］: 機械のどの軸にも替えられる（容量が違えば一言出す）。ほかの製品がその軸なら入れ替える（2つが同じ軸にならない）。"""
    r = rows[idx]
    if new_axis not in r["alternatives"]:
        raise EasyError("その軸は機械にありません")
    out = [dict(x) for x in rows]
    old = out[idx]["axis"]
    for j, o in enumerate(out):
        if j != idx and o["axis"] == new_axis:          # 2つが同じ軸にならないよう入れ替える
            o["axis"] = old
            o["why"] = "入れ替えた軸" + _cap_warn(o, probe, old)
            o.pop("confirm", None)
    out[idx]["axis"] = new_axis
    out[idx]["why"] = "選んだ軸" + _cap_warn(out[idx], probe, new_axis)
    out[idx].pop("confirm", None)
    return set_motors(out, probe)


def _cap_warn(r, probe, letter):
    """選んだ軸の機械の容量（2165）が、製品の容量（分かるときだけ）と違えば、その一言。"""
    need = r.get("need") or ""
    have = machine_decide.machine_caps(probe).get(letter, "") if letter else ""
    if need and have and need != have:
        return f"（機械のこの軸は {have}。製品は {need} です。合っているか確かめてください）"
    return ""


def changeable(rows):
    """［変える］を出すか（ほかに選べる軸があるとき）。"""
    return any(len(r["alternatives"]) > 1 for r in rows)


def card_text(idn, rows):
    """「使う機械：21号機　回転→Y軸　傾斜→X軸　モーター：仮（315）／製品」"""
    parts = [f"使う機械：{unit_phrase(idn) or '（号機がまだ決まっていません）'}"]
    for r in rows:
        parts.append((f"{r['kind']}→{r['axis']}軸" + (f"（{r['info']}）" if r.get("info") else "")) if r["axis"]
                     else f"{r['kind']}→（軸が決まりません）")
    def mot_of(r):
        if r.get("said_temp"):                             # 人が先に言った仮モーター: 選んだ型式を出す（無ければ機械の番号）
            name = str((r.get("temp") or {}).get("model") or "")
            return f"仮（{name or r['motor_id']}）" if (name or r["motor_id"]) else "仮"
        if not r["axis"]:
            return "軸を選ぶと出ます"                      # 軸が決まらないうちは、機械の番号と比べられない（「仮」と言わない）
        if r.get("motor_unread"):
            return "番号が読めません（機械のまま）"
        return f"仮（{r['motor_id']}）" if r["motor"] == "temp" and r["motor_id"] else "仮" if r["motor"] == "temp" else "製品"
    ms = [mot_of(r) for r in rows]
    mot = ms[0] if ms and len(set(ms)) == 1 and len(ms) > 1 and not any(r.get("said_temp") for r in rows) else "／".join(ms)   # 同じ言葉を2回並べない
    parts.append(f"モーター：{mot}")
    return "　".join(parts)


def reason_line(rows):
    """理由を1行（全部の製品で同じなら1つ）。"""
    whys = []
    for r in rows:
        w = f"{r['kind']}は「{r['why']}」"
        whys.append(w)
    return "。".join(whys) if len(rows) > 1 else (rows[0]["why"] if rows else "")


# ------------------------------------------------------------------ 書く前に言うこと
def _bit(s, bit):
    s = str(s or "")
    return s[7 - bit] if len(s) == 8 and 0 <= bit <= 7 else ""


def label_axis(label):
    m = re.fullmatch(r"A(\d+)", str(label or ""))
    if m and 1 <= int(m.group(1)) <= len(AXES):
        return AXES[int(m.group(1)) - 1]
    return ""


def write_needs(items):
    """書いたあとに要ること。戻り値 {"power_cycle","ref_axes","lines"}。
    電源の入れ直し: 型コードの 0x40 の印がある行、または N1815 が変わる。
    原点の決め直し（レファレンス点復帰）: N1815 の APZ（bit4）が変わる軸。"""
    power, refs = False, []
    for it in items or []:
        if int(it.get("type_code") or 0) & POWER_TYPE_BIT or it["no"] == ORIGIN_NO:
            power = True
        if it["no"] == ORIGIN_NO and _bit(it.get("old"), APZ_BIT) != _bit(it.get("new"), APZ_BIT):
            ax = label_axis(it.get("label"))
            if ax not in refs:
                refs.append(ax)
    lines = []
    if power:
        lines.append("書いたあと、電源の入れ直しが要ります")
    # 原点の決め直しは「要ります」と言わない（2026-12-18 利用者: 原点確立は必須でない・任意、基本は決め直さない。2026-12-25 同じ決まりにそろえた）。
    # 決め直す軸は ref_axes に残す（決め直したい人だけの入口・通常画面の知らせ用）
    return {"power_cycle": power, "ref_axes": refs, "lines": lines}


def item_rows(items):
    """書く一覧の表示用 [(番号の文字, 名前, 今, 新)]。"""
    return [(f"N{it['no']:05d}", it.get("label") or "-", it["old"], it["new"]) for it in items]


def trial_count(job):
    """書き試しで書く件数（型の確認が要る型の数。無ければ 1）。"""
    return max(1, len(job.get("verify_keys") or []))


# ------------------------------------------------------------------ 控え → 一覧
class Emit:
    """進み具合の一文（画面の下に出す）。"""

    def __init__(self, sink=None):
        self.sink, self.t0 = sink, time.time()

    def __call__(self, stage, msg):
        if self.sink:
            self.sink(f"{stage}: {msg}")

    def secs(self):
        return int(time.time() - self.t0)


OLD_APP_NUMBERS = (100, 1000, 161, 1610)     # 前の版が測定プログラムに使った番号（settings._migrate_prog_numbers の説明）


def app_numbers(settings):
    """このアプリが測定プログラムに使う番号（いまの設定）と、前の版が使った番号。控えで中身を読むのはこれだけ。"""
    from . import wizard_programs as WP
    main = int(settings.get("fanuc_main_number", 7900))
    sub = int(settings.get("fanuc_rep_sub_number", 7910))
    out = {main, sub, *OLD_APP_NUMBERS}
    try:
        out.add(WP.repeat_number(main, sub))
    except ValueError:
        pass
    return sorted(out)


def backup_step(client, settings, *, unit, host, port, controllers_list=None, progress=None, root=None, extra_dumps=()):
    """読むだけ。つなぐ → 控え。戻り値 {"ident","res","raw","types","folder"}（失敗は EasyError）。"""
    client.call("connect", {"host": host, "port": port, "timeout": focas_client.connect_timeout(settings),
                            "families": dict(settings.get("focas_families") or {})})
    ident = client.call("identify")
    if not ident.get("cnc_id"):
        raise EasyError("機械ごとの番号（CNC ID）が読めないので、この機械には書きません")
    root = root or focas_backup.resolve_root({"focas_backup_dir": settings.get("focas_backup_dir", "")})
    # 控えは パラメータ全部＋上書きするプログラム（このアプリの番号）だけ。ピッチ・マクロ・工具補正・ワーク原点・PMC は取らない（2026-12-25 利用者「そんなにいるが」。
    # 書く物に入る種類は extra_dumps で足す。全部の控えは、FOCAS の控えの画面で人が取る）。
    # パラメータは全部・プログラムは一覧と、このアプリが使う番号の中身だけ（2026-12-12 利用者「控えってこんなにたくさんとる必要あるの？」。
    # アプリが書き換えるのはパラメータと測定プログラムだけ。全部のプログラムの控えは、FOCAS の控えの画面で取れる）
    res = focas_backup.take_backup(client, root, settings, purpose="書込前", unit=str(unit or ""), host=host,
                                   port=port, controllers=controllers_list, progress=progress,
                                   only_programs=app_numbers(settings), dumps=("param",) + tuple(extra_dumps), with_types=True)
    if not res.complete:
        raise EasyError("控えが不完全です（この控えでは書けません）: " + "／".join(res.problems[:3]))
    from pathlib import Path
    folder = Path(res.folder)
    raw = (folder / "パラメータ.DAT").read_bytes().decode("cp932", errors="replace")
    types = focas_ops._backup_values(folder)[1]
    return {"ident": ident, "res": res, "raw": raw, "types": types, "folder": folder}


def semi_basis(r):
    """変換の根拠を短く（semi_convert.convert の結果から）。「同じ型式の組 3組」「計算式」。"""
    if r and r.get("source") == "組":
        m = re.search(r"同じ型式の組\s*(\d+)\s*組", str(r.get("basis") or ""))
        return f"同じ型式の組 {m.group(1)}組" if m else "同じ型式の組"
    return "計算式"


def semi_lines(report):
    """決まったこと・書く画面に出す文（製品ごと）。report は [{"kind","applied","stop","basis"}]（選ばなかった製品は入れない）。"""
    out = []
    for e in report or []:
        if e.get("applied"):
            out.append(f"{e['kind']}：セミクロに変換して書きます（根拠: {e['basis']}）")
        else:
            out.append(f"{e['kind']}：セミクロにはできません（{e['stop']}）。製品の値のまま書きます")
    return out


def plan_step(bk, plan_fn, settings, *, seiban, unit, axes, keep_motor, host, port, semi_name="", product_axes=()):
    """控えと plan_fn（かんたん作成と同じ中身）から、書く一覧を作る。機械には触らない。戻り値は job（cli_write と同じ形）。
    semi_name を渡すと（セミクロに変換したとき）、書いたあとの機械の姿を、その名前（SEMI 入り）で控えのフォルダに残す。"""
    ident, res, raw, types, folder = bk["ident"], bk["res"], bk["raw"], bk["types"], bk["folder"]
    kw = {"keep_motor": True} if keep_motor else {}
    plan = plan_fn(raw, zero_scope="product", axis=None, **kw)
    family = ident.get("family") or ""
    wplan = focas_ops.plan_writes(raw, plan, types, verified=focas_ops.verified_list(settings, family))
    if semi_name:                                   # 変換した値の予定は、客先へ出すものと取り違えない名前で残す
        (folder / semi_name).write_bytes(plan["newtext"].encode("cp932", errors="replace"))
    else:
        focas_ops.save_plan_file(folder, plan["newtext"])
    items = wplan["items"]
    if not items:
        raise EasyError("書くものがありません（機械はすでに同じ値です）")
    # 人が「製品のモーター」と言った軸で、機械の番号（2020）が製品と違うときは2段階（通常画面と同じ部品）:
    # 1段目 = 2020 と DGPR だけ → 電源の入れ直し → つなぎ直して控えを取り直し → 2段目 = 残り
    mine = {f"A{AXES.index(a) + 1}" for a in (product_axes or ()) if a in AXES}
    m_items = [it for it in items if it["no"] == 2020]
    others = [it for it in m_items if it.get("label") not in mine]
    stage1 = None
    if others and not keep_motor:
        raise EasyError("モーター番号が機械と違います。この画面では、仮のモーターにして書きます（通常の画面のかんたん作成なら、製品のモーターも書けます）")
    if len(m_items) > len(others):
        from . import two_stage
        s1 = two_stage.stage1_plan(raw, plan, settings, labels_only=mine)
        if s1 is None:
            raise EasyError("モーター番号（2020）の1段目を作れませんでした")
        if s1[1]["cant"]:
            raise EasyError("機械に無い番号があり、1段目を書けません: " + "、".join(s1[1]["cant"]))
        plan = s1[0]
        wplan = focas_ops.plan_writes(raw, plan, types, verified=focas_ops.verified_list(settings, family))
        items = wplan["items"]
        stage1 = s1[1]
    verify_keys = sorted(wplan["unverified"])
    problems = [b for b in wplan["blockers"] if not (verify_keys and b.startswith("型 ") and "まだ書いたことがありません" in b)]
    if problems:
        raise EasyError("書けない理由があります: " + "／".join(problems[:3]))
    return {"seiban": seiban, "unit": unit, "axes": list(axes), "keep_motor": bool(keep_motor), "host": host, "port": port,
            "family": family, "cnc_id": ident["cnc_id"], "backup_folder": str(folder), "backup_info": res.info,
            "items": items, "expected": wplan["expected"], "unwritable": wplan["unwritable"],
            "verify_keys": verify_keys, "newtext": plan["newtext"], "semi": bool(semi_name), "plan_file": semi_name,
            "made_at": time.strftime("%Y-%m-%d %H:%M:%S"), "stage1": stage1}


# ------------------------------------------------------------------ 書く
NOT_READY_NEXT = "理由をなくしてから、もう一度押してください（機械の電源を切らなくても、押し直せます）"


def ready_reasons(client, job, settings, ignore_unit, extra_allowed=()):
    """いま書けるか。書込の許可（SW0100）では判断しない。ほかの点検は focas_ops.writable_state のまま。
    extra_allowed: このほかに許すアラーム（本番の書込で、自分の書き試しが出した PW0000 だけを許す）。"""
    ident = client.call("identify")
    if ident.get("cnc_id") != job["cnc_id"]:
        return ["別の機械につながっています（機械ごとの番号が、控えを取ったときと違います）"]
    st = client.call("status")
    al = client.call("alarms")["alarms"]
    if job.get("origin") == "off":      # 原点確立 OFF: このアプリがこの回に 1815 を書いて出た、同じ軸の DS0300 だけは、続けて書く時も止めない
        extra_allowed = tuple(extra_allowed) + tuple(focas_ops.own_apc_for(ident.get("cnc_id")))
    w = focas_ops.writable_state(st, al, allowed_alarms=tuple(focas_ops.allowed_codes(settings, ignore_unit)) + tuple(extra_allowed),
                                 backup_info=job["backup_info"], cnc_id=ident.get("cnc_id"), pwe_by_alarm=False,
                                 mode=focas_ops.easy_estop_mode())
    return list(w["reasons"])


def trial_targets(job):
    """書き試しで書く行。型の確認が要る型ごとに1件。要らなければ、問題の無い先頭の1件。"""
    items = job["items"]
    out = []
    for key in job.get("verify_keys") or []:
        it = next((x for x in items if x.get("key") == key and not x["problems"]), None)
        if it is not None:
            out.append(it)
    if not out:
        ok = [x for x in items if not x["problems"]]
        # 型を確かめ済みで、書く許可を見るだけの1件: 電源の入れ直しが要る番号・原点（N1815）は選ばない（無ければ先頭）
        it = next((x for x in ok if not (int(x.get("type_code") or 0) & POWER_TYPE_BIT or x["no"] == ORIGIN_NO)), None) or (ok[0] if ok else None)
        if it is not None:
            out.append(it)
    return out


def run_trial(client, settings, job, *, ignore_unit, save=None, log_path=None):
    focas_ops.USE_OWN_APC = job.get("origin") == "off"
    try:
        return _run_trial(client, settings, job, ignore_unit=ignore_unit, save=save, log_path=log_path)
    finally:
        focas_ops.USE_OWN_APC = False


def _run_trial(client, settings, job, *, ignore_unit, save=None, log_path=None):
    """書き試し（人が押したときだけ）。今と同じ値を書いて読み戻す。戻り値 {"state","text","reasons"}:
    ok / protected（機械が断った）/ not_ready / failed。"""
    reasons = ready_reasons(client, job, settings, ignore_unit)
    if reasons:
        return {"state": "not_ready", "reasons": reasons, "text": "いまは書けません: " + "／".join(reasons[:3]) + "。" + NOT_READY_NEXT}
    ctx = {"unit": job.get("unit") or "", "seiban": job.get("seiban") or ""}
    done = 0
    job.pop("trial_own_power", None)
    job.pop("trial_own_codes", None)
    try:
        before = {a.get("code") for a in client.call("alarms")["alarms"]}
        had_power = focas_ops.POWER_ALARM in before
    except Exception:                                                       # noqa: BLE001（読めなければ、自分が出したとは言わない）
        before, had_power = set(focas_ops.OWN_ALARMS), True
    own_so_far = ()
    for it in trial_targets(job):
        try:
            out = focas_ops.write_trial(client, it, cnc_id=job["cnc_id"], backup_info=job["backup_info"], settings=settings,
                                        family=job["family"], ctx=ctx, log_path=log_path, ignore_unit=ignore_unit,
                                        rule=no_estop.Rule("trial", mode=focas_ops.easy_estop_mode()), extra_ok=own_so_far)
        except focas_ops.WriteRefused as e:
            return {"state": "not_ready", "reasons": e.reasons, "text": "いまは書けません: " + "／".join(e.reasons[:3])}
        if out.get("protected"):
            return {"state": "protected", "text": WRITE_REFUSED_TEXT, "reasons": []}
        if not out["ok"]:
            extra = "（試し書きした1件の値が変わったかもしれません。通常の画面で確かめてください）" if out.get("touched") and out.get("changed") else ""
            return {"state": "failed", "text": f"試し書きが通りませんでした: {out['note']}{extra}", "reasons": []}
        if it.get("key"):
            focas_ops.add_verified_kind(settings, job["family"], it["key"])
            if save:
                save(settings)
        done += 1
        try:                             # 1件目の書き試しが出した PW0000・DS0300 で、2件目を止めない（前からあった物は止める）
            own_so_far = tuple(sorted({a.get("code") for a in client.call("alarms")["alarms"]
                                       if a.get("code") in focas_ops.OWN_ALARMS and a.get("code") not in before}))
        except Exception:                                                   # noqa: BLE001
            own_so_far = ()
    try:                                 # 試しの前に無かった PW0000・DS0300 が、試しのあとに出ていれば、それは自分の書き試しが出したもの（前からあった物・ほかの警報は許さない）
        now = {a.get("code") for a in client.call("alarms")["alarms"]}
        job["trial_own_codes"] = sorted(c for c in now if c in focas_ops.OWN_ALARMS and c not in before)
        if focas_ops.POWER_ALARM in job["trial_own_codes"]:
            job["trial_own_power"] = True
    except Exception:                                                       # noqa: BLE001
        pass
    return {"state": "ok", "n": done, "text": f"書けることを確かめました（今と同じ値を {done} 件書いて、読み戻しも合いました）。製品の値は、まだ書いていません。下の「書く」を押すと書きます。", "reasons": []}


def run_write(client, settings, job, *, ignore_unit, on_item=None, log_path=None, cancel=None):
    focas_ops.USE_OWN_APC = job.get("origin") == "off"
    try:
        return _run_write(client, settings, job, ignore_unit=ignore_unit, on_item=on_item, log_path=log_path, cancel=cancel)
    finally:
        focas_ops.USE_OWN_APC = False


def _run_write(client, settings, job, *, ignore_unit, on_item=None, log_path=None, cancel=None):
    """本番の書込（人が「書く」を押したときだけ）。戻り値 {"state","text","res"}:
    done / protected / stopped / not_ready。power_cycle・ref_return は res から。"""
    own = tuple(job.get("trial_own_codes") or ()) or ((focas_ops.POWER_ALARM,) if job.get("trial_own_power") else ())      # 自分の書き試しが出した PW0000・DS0300 では止めない（電源は書いたあとに入れ直す）
    reasons = ready_reasons(client, job, settings, ignore_unit, extra_allowed=own)
    if reasons:
        return {"state": "not_ready", "text": "いまは書けません: " + "／".join(reasons[:3]) + "。" + NOT_READY_NEXT, "res": None}
    ctx = {"unit": job.get("unit") or "", "seiban": job.get("seiban") or ""}
    try:
        res = focas_ops.run_write(
            client, job["items"], cnc_id=job["cnc_id"], backup_info=job["backup_info"], settings=settings,
            family=job["family"], ctx=ctx, newtext=job["newtext"],
            types=focas_ops._backup_values(job["backup_folder"])[1], on_item=on_item, log_path=log_path,
            job_path=str(__import__("pathlib").Path(job["backup_folder"]) / focas_ops.JOB_NAME), cancel=cancel,
            expected=job["expected"], unwritable=[tuple(x) for x in job["unwritable"]],
            allow_own_power_alarms=True, pwe_by_alarm=False, ignore_unit=ignore_unit,
            dd_once=bool(job.get("dd")), rule=no_estop.Rule("write", mode=focas_ops.easy_estop_mode()),
            trial_own_codes=tuple(job.get("trial_own_codes") or ()))
    except focas_ops.WriteRefused as e:
        return {"state": "not_ready", "text": "書けません: " + "／".join(e.reasons[:3]), "res": None}
    if res.protected:
        return {"state": "protected", "text": WRITE_REFUSED_TEXT, "res": res}
    if res.state == "done":
        return {"state": "done", "text": "", "res": res}
    return {"state": "stopped", "text": res.stop_reason or "途中で止まりました", "res": res}


# ------------------------------------------------------------------ 書いたあとの確かめ
def apz_tolerant_same(it, now):
    """N1815 の APZ（bit4）は、原点復帰のあと機械が 1 に戻す。書いた値と APZ だけ違い、機械の APZ が 1 のときは「合っている」。"""
    if it["no"] != ORIGIN_NO:
        return False
    a, b = str(it["new"]), str(now)
    if len(a) != 8 or len(b) != 8:
        return False
    i = 7 - APZ_BIT
    return a[:i] + a[i + 1:] == b[:i] + b[i + 1:] and b[i] == "1"


def check_readback(client, job):
    """電源を入れ直したあと、書いた件を読み戻す（読むだけ）。戻り値 [{"no","label","want","now","ok","note"}]。"""
    out = []
    for it in job["items"]:
        r = client.call("param_read", {"no": it["no"], "label": it.get("label") or ""})
        now = r.get("value")
        ok = focas_ops.same_value(it.get("kind"), now, it["new"])
        note = ""
        if not ok and apz_tolerant_same(it, now):
            ok = True
            note = "原点を決め直したので、機械が原点のビットを 1 に戻しています（これで正しいです）"
        out.append({"no": it["no"], "label": it.get("label") or "", "want": it["new"], "now": now, "ok": ok, "note": note})
    if job.get("fssb_want"):                      # FSSB 画面で人が入れた口の番号（アプリは書いていない。読むだけ）
        from . import fssb
        out += fssb.read_back(client, job)
    if job.get("newtext") and job.get("axes"):    # セミクロに替えたのに別置の口(M1)が残っている軸: 知らせるだけ（止めない）
        try:
            from . import fssb
            axes = {AXES.index(a) + 1 for a in job["axes"] if a in AXES}
            for a, port in fssb.readback_left(client, job, axes):
                out.append({"no": 1936, "label": f"A{AXES.index(a) + 1}", "m1": a, "ok": True, "want": "", "now": f"口 {port}",
                            "note": fssb.m1_line([(a, port)])})
        except Exception:
            pass
    return out


def check_step(settings, client_factory, job):
    """電源を入れ直したあと、つなぎ直して読み戻す（読むだけ）。戻り値 {"ok","error","rows","alarms"}。"""
    client = None
    try:
        client = client_factory(settings)
        client.call("connect", {"host": job["host"], "port": job["port"], "timeout": focas_client.connect_timeout(settings),
                                "families": dict(settings.get("focas_families") or {})})
        ident = client.call("identify")
        if ident.get("cnc_id") != job["cnc_id"]:
            return {"ok": False, "error": "別の機械につながっています", "rows": [], "alarms": []}
        rows = check_readback(client, job)
        alarms = list(client.call("alarms").get("alarms") or [])
        return {"ok": True, "error": "", "rows": rows, "alarms": alarms}
    except Exception as e:
        return {"ok": False, "error": f"まだ機械につながりません。電源が入ったら、もう一度押してください（{getattr(e, 'message', None) or e}）",
                "rows": [], "alarms": []}
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass


# ------------------------------------------------------------------ 測定プログラムを送る（かんたん作成の段④と同じ中身）
# 作るもの・送り方・安全の決まりは、かんたん作成の段④（wizard_programs / focas_ops.run_programs_send）をそのまま使う。
#   プログラムは非常停止をもどしてから（for_params=False の点検は check_program_send の中）。
#   同じ番号で中身が違うときは、人が「入れ替える」を選んだ番号だけ入れ替える（選ばなければ書かずに飛ばす）。
#   1本ずつ書いて読み戻して比べる（run_program_send）。機械に書くのは、prog_send を呼んだときだけ。

def prog_plan(settings, model, kinds, *, tilt=None, choice=None, numbers=None, masters_dict=None,
              kind="", scale="", kind_table=None, axes=None):
    """送るプログラムを決める（機械には触らない）。製品の種別 kinds が無ければ、回転か傾斜かを人が選べる（plan["ambiguous"]）。"""
    m = masters_dict if masters_dict is not None else masters.load_masters(settings)
    return WP.make_plan(settings, m, model, list(kinds or []), tilt=tilt, choice=choice, numbers=numbers,
                        kind=kind, scale=scale, kind_table=kind_table, axes=axes)


def prog_nc(plan):
    """送る中身（nc）。作れないとき・問題があるときは空。"""
    if not plan or not plan["programs"] or plan["problems"]:
        return b""
    progs = []
    for p in plan["programs"]:
        progs += focas_ops.split_programs(p["nc"], fanuc.DEFAULT_EOB)
    return focas_ops.join_programs(progs, fanuc.DEFAULT_EOB)


def prog_numbers(plan):
    """送る番号の一覧（本体とサブ）。"""
    return [int(n) for p in (plan or {}).get("programs") or [] for n in p["numbers"]]


def prog_labels(plan):
    """番号 → 画面に出す名前。"""
    lines = {}
    for p in (plan or {}).get("programs") or []:
        lines.update(p.get("lines") or {})
    out = {}
    for s in (plan or {}).get("slots") or []:
        out[int(s["number"])] = lines.get(s["number"]) or s["label"]
    return out


def prog_folder(settings):
    return str(settings.get("focas_prog_folder") or focas_ops.DEFAULT_PROG_FOLDER)


def own_apc_allowed(job):
    """この書込で 1815 を書いた軸の、DS0300（原点が決まっていない）は、プログラムを送るときも止めない（自分の書込で出た物）。
    戻り値は writable_state が読む形 "DS0300@軸番号"（ほかの軸・書く前からの DS0300 は今までどおり止める）。"""
    out = []
    for it in (job or {}).get("items") or []:
        if int(it.get("no") or 0) == ORIGIN_NO:
            m = re.fullmatch(r"A(\d+)", str(it.get("label") or ""))
            if m:
                out.append(f"{focas_ops.APC_ALARM}@{int(m.group(1))}")
    if not out and focas_ops.APC_ALARM in ((job or {}).get("trial_own_codes") or ()):      # 書き試しが出した DS0300: 書いた軸（書く行の軸）だけ。前からあった物・ほかの軸は止める
        for it in (job or {}).get("items") or []:
            m = re.fullmatch(r"A(\d+)", str(it.get("label") or ""))
            if m:
                out.append(f"{focas_ops.APC_ALARM}@{int(m.group(1))}")
    return tuple(dict.fromkeys(out))


def prog_allowed(settings, unit):
    """許すアラーム。SW0100 など標準のものと、この機械で「無視する」と人が選んだもの（パラメータを書くときと同じ）。"""
    return focas_ops.allowed_codes(settings, str(unit or ""))


QUICK_BACKUP_SEC = 30 * 60      # 1回目（書く前）の全部の控えを、2回目に使ってよい古さ


def full_backup_for(folder, cnc_id, now=None):
    """この機械（CNC ID）の、全部の控え（一部だけではない・完全）で、30 分以内に取ったものなら、そのフォルダ。無ければ ""。"""
    import json, time
    from pathlib import Path
    if not folder or not cnc_id:
        return ""
    try:
        info = json.loads((Path(folder) / focas_backup.INFO_NAME).read_text(encoding="utf-8"))
        taken = time.mktime(time.strptime(info["taken_at"], "%Y-%m-%d %H:%M:%S"))
    except Exception:
        return ""
    part = info.get("partial") or {}
    if (part and part.get("programs") is None) or not info.get("complete") or info.get("cnc_id") != cnc_id:
        return ""
    if (now if now is not None else time.time()) - taken > QUICK_BACKUP_SEC:
        return ""
    return str(folder)


def prog_read(client, settings, plan, *, host, port, unit="", controllers_list=None, progress=None, root=None, full_folder="", allowed=None):
    """読むだけ。つなぐ → 控え（機械のプログラム一覧ごと）→ 送れるかの点検 → 機械の中の確認。
    戻り値 {"info","cnc_id","chk","states","folder"}。控えが不完全・CNC ID が読めないときは EasyError。
    full_folder: 書く前に取った全部の控え。同じ機械で 30 分以内なら、この控えは「上書きする番号の中身・一覧・
    パラメータ」だけにする（1分→数秒。2026-12-12 利用者「いいよ」）。古いプログラムの片付けは、全部の控えから探す。"""
    nc = prog_nc(plan)
    if not nc:
        raise EasyError("送るプログラムを作れません: " + "／".join((plan or {}).get("problems") or ["中身がありません"]))
    client.call("connect", {"host": host, "port": port, "timeout": focas_client.connect_timeout(settings),
                            "families": dict(settings.get("focas_families") or {})})
    ident = client.call("identify")
    if not ident.get("cnc_id"):
        raise EasyError("機械ごとの番号（CNC ID）が読めないので、この機械には書きません")
    root = root or focas_backup.resolve_root({"focas_backup_dir": settings.get("focas_backup_dir", "")})
    full = full_backup_for(full_folder, ident["cnc_id"])
    # 2回目は、上書きする番号（とアプリの番号）の中身・一覧・パラメータだけ（1回目が無くても同じ。全部は読まない）
    quick = dict(only_programs=sorted(set(prog_numbers(plan)) | set(app_numbers(settings))), dumps=("param",))
    res = focas_backup.take_backup(client, root, settings, purpose="測定プログラム書込前", unit=str(unit or ""), host=host,
                                   port=port, controllers=controllers_list, progress=progress, **quick)
    info = dict(res.info, complete=bool(res.complete))
    if not res.complete:
        raise EasyError("控えが不完全です（この控えでは書けません）: " + "／".join(res.problems[:3]))
    folder = prog_folder(settings)
    chk = focas_ops.check_program_send(client, nc, fanuc.DEFAULT_EOB, folder=folder, cnc_id=ident["cnc_id"], backup_info=info,
                                       allowed=allowed or prog_allowed(settings, unit))
    states = focas_ops.inspect_programs(client, nc, fanuc.DEFAULT_EOB, folder=folder) if not chk["reasons"] else {}
    try:                                                      # 新しく入る本数が、機械の残りの枠より何本多いか（読めなければ 0＝今までどおり送ってみる）
        from . import prog_slots
        short = prog_slots.shortage(client, nc, fanuc.DEFAULT_EOB, folder)["short"]
    except Exception:                                         # noqa: BLE001
        short = 0
    return {"info": info, "cnc_id": ident["cnc_id"], "chk": chk, "states": states, "folder": folder, "short": short,
            "backup_folder": str(res.folder), "full_folder": full or str(res.folder)}


def prog_leftovers(plan, rd):
    """控えから、このアプリが作った古い測定プログラム（いま送る番号以外）を探す（読むだけ）。"""
    if not rd or not rd.get("backup_folder"):
        return []
    return focas_ops.app_leftovers(rd.get("full_folder") or rd["backup_folder"], folder=rd["folder"], keep=prog_numbers(plan))


def prog_cleanup(client, settings, rd, items, *, host, port, prefer=None):
    """選んだ古い測定プログラムを消す（人が［消す］を押して確かめたときだけ呼ぶ）。"""
    client.call("connect", {"host": host, "port": port, "timeout": focas_client.connect_timeout(settings),
                            "families": dict(settings.get("focas_families") or {})})
    return focas_ops.run_leftover_delete(client, items, approved=True, folder=rd["folder"], cnc_id=rd["cnc_id"],
                                         prefer_select=prefer)


def prog_recheck(client, settings, plan, rd, *, host, port, unit="", allowed=None):
    """非常停止をもどしたあとなど、もう一度だけ点検する（読むだけ。控えは取り直さない）。"""
    nc = prog_nc(plan)
    client.call("connect", {"host": host, "port": port, "timeout": focas_client.connect_timeout(settings),
                            "families": dict(settings.get("focas_families") or {})})
    chk = focas_ops.check_program_send(client, nc, fanuc.DEFAULT_EOB, folder=rd["folder"], cnc_id=rd["cnc_id"],
                                       backup_info=rd["info"], allowed=allowed or prog_allowed(settings, unit))
    states = focas_ops.inspect_programs(client, nc, fanuc.DEFAULT_EOB, folder=rd["folder"]) if not chk["reasons"] else {}
    return dict(rd, chk=chk, states=states)


def prog_send(client, settings, plan, rd, *, host, port, unit="", overwrite_numbers=(), progress=None, allowed=None):
    """送る（人が［送る］を押したときだけ）。かんたん作成の段④と同じ run_programs_send。戻り値はその結果 dict。"""
    client.call("connect", {"host": host, "port": port, "timeout": focas_client.connect_timeout(settings),
                            "families": dict(settings.get("focas_families") or {})})
    return focas_ops.run_programs_send(
        client, prog_nc(plan), fanuc.DEFAULT_EOB, approved=True,
        overwrite_numbers={int(n) for n in overwrite_numbers}, groups=WP.groups_of(plan["programs"]),
        folder=rd["folder"], cnc_id=rd["cnc_id"], backup_info=rd["info"], allowed=allowed or prog_allowed(settings, unit),
        progress=progress)


def ensure_program_ready(client, settings, number, *, plan=None, host, port, unit="", progress=None, allowed=None):
    """測る直前に、メインにするプログラム number を用意する（2026-12-20 ゆうさん「プログラムはやる時までに準備して」「アプリとしてできるように」）。
    順: すでに選ばれている → 何もしない／機械に同じ番号がある → 選ぶだけ（書かない）／無い → plan があれば、
    控えを取ってから送って選ぶ（送り方は prog_read→prog_send と同じ。同じ番号に違う中身があれば入れ替えず、理由を返す）。
    運転開始はしない。戻り {"state": already|selected|sent|blocked, "text": 一言}。例外にしない（失敗は blocked＋理由）。"""
    try:
        number = int(number)
        client.call("connect", {"host": host, "port": port, "timeout": focas_client.connect_timeout(settings),
                                "families": dict(settings.get("focas_families") or {})})
        cur = focas_ops.main_program_number(client)
        if cur == number:
            return {"state": "already", "text": f"O{number:04d} はもう選ばれています"}
        folder = prog_folder(settings)
        ex = focas_ops._find_existing(client, folder, number)
        if ex is not None:
            nums = set(prog_numbers(plan)) if plan and not plan.get("problems") else set()
            if number in nums:                                    # アプリが送る番号なら、中身も同じかを見てから選ぶ
                st = focas_ops.inspect_programs(client, prog_nc(plan), fanuc.DEFAULT_EOB, folder=folder)
                if st.get(number) not in ("same", None):
                    return {"state": "blocked", "text": f"機械の O{number:04d} は、アプリが作る中身と違います。入れ替えは、機械に入れる画面で選んでください（選んでいません）"}
            ok, text = focas_ops.select_main(client, number)
            return {"state": "selected" if ok else "blocked", "text": text}
        if not plan or plan.get("problems") or number not in set(prog_numbers(plan)):
            return {"state": "blocked", "text": f"機械に O{number:04d} が無く、アプリが送るプログラムの用意もありません。機械に入れる画面で送ってください"}
        rd = prog_read(client, settings, plan, host=host, port=port, unit=unit, progress=progress, allowed=allowed)
        if rd["chk"]["reasons"]:
            return {"state": "blocked", "text": "送れませんでした: " + "／".join(rd["chk"]["reasons"])}
        res = prog_send(client, settings, plan, rd, host=host, port=port, unit=unit, progress=progress, allowed=allowed)
        if not res.get("ok"):
            return {"state": "blocked", "text": "送りが全部は済んでいません: " + "／".join(focas_ops.describe_program_send(res))}
        if focas_ops.main_program_number(client) != number:       # 送ったあとの選びは先頭の番号。別の番号が要るならここで選ぶ
            ok, text = focas_ops.select_main(client, number)
            if not ok:
                return {"state": "blocked", "text": "送りました。ただし " + text}
        return {"state": "sent", "text": f"O{number:04d} が機械に無かったので、控えを取ってから送って、選びました"}
    except Exception as e:                                       # noqa: BLE001
        return {"state": "blocked", "text": "用意できませんでした: " + str(getattr(e, "message", "") or "／".join(getattr(e, "reasons", []) or []) or e)}


def prog_all_in(plan, states, results):
    """全部の番号が、もう入っている（送った・読み戻しが合った・中身が同じで送らなかった）か。"""
    nums = prog_numbers(plan)
    if not nums:
        return False
    for n in nums:
        it = (results or {}).get(n)
        if it is not None:
            if not (WP.row_status(it)[1] == "ok" or it.get("skip_reason") == "same"):
                return False
        elif (states or {}).get(n) != "same":
            return False
    return not WP.mismatched_numbers(list((results or {}).values()))


# ------------------------------------------------------------------ 範囲（1320/1321）と、書く項目の選び（2026-12-12 利用者）
# 29号機で TWA-200 の客先の範囲（+111／-31）を、選びも無く書いてしまい、測る範囲（-180〜+180）が入らなくなった。
# 範囲は画面で選ぶ（初めは「範囲なし」）。書く項目は 1 件ずつ外せる。外した項目は機械の今の値のまま。
SOFT_CHOICES = (("disable", "範囲なしにする（1320＝-1／1321＝+1。測るときはこれを選びます）"),
                ("skip", "範囲は書かない（機械の今の値のまま）"),
                ("apply", "製品データどおり（客先の範囲を入れる）"))
SOFT_DEFAULT = "disable"


def item_key(it):
    return (int(it["no"]), str(it.get("label") or ""))


def exclude_items(job, excluded):
    """job から、外す項目（(番号, ラベル) の集まり）を抜いた job を作る。元の job は変えない。
    抜いた項目は、書いたあとの姿（newtext）でも機械の今の値に戻す（書いたあとの全行比べで食い違わないように）。"""
    from . import fanuc_param
    excluded = set(excluded or ())
    if not excluded:
        return job
    out = dict(job)
    keep = [it for it in job["items"] if item_key(it) not in excluded]
    gone = [it for it in job["items"] if item_key(it) in excluded]
    text = job["newtext"]
    for it in gone:
        text, _ok = fanuc_param.set_value(text, str(it["no"]), str(it["old"]), it.get("label") or None)
    out["items"] = keep
    out["newtext"] = text
    out["expected"] = max(0, int(job.get("expected") or 0) - len(gone))
    keys = {it.get("key") for it in keep}
    out["verify_keys"] = [k for k in (job.get("verify_keys") or []) if k in keys]
    out["excluded"] = sorted(excluded)
    return out


def _num_or_text(v):
    s = str(v or "").strip().lstrip("'").strip()
    try:
        return float(s.replace("+", ""))
    except ValueError:
        return s


def prm_rows(path):
    """製品データ（.prm）の {番号: (値, 名前)}。読めなければ {}。"""
    out = {}
    try:
        with open(path, "rb") as fh:
            text = fh.read().decode("cp932", errors="replace")
    except OSError:
        return out
    for m in re.finditer(r'^"(\d+)","[^"]*","[^"]*","[^"]*","([^"]*)","?([^"\r\n]*)', text, re.M):
        out.setdefault(int(m.group(1)), (m.group(2), m.group(3).strip()))
    return out


def varying_numbers(index, folder, model, axis_kind, numbers):
    """同じ型式・同じ種別（T/R）の製品データで、値が 2 通り以上ある番号の集まり（読むだけ）。
    index は製品の一覧索引（{ファイル名: {"model","axis",...}}）。数えられなければ空。"""
    import os
    want = re.sub(r"\s", "", str(model or "")).upper()
    numbers = {int(n) for n in numbers}
    if not want or not numbers or not folder:
        return set(), 0
    seen = {n: set() for n in numbers}
    count = 0
    for name, meta in (index or {}).items():
        if re.sub(r"\s", "", str(meta.get("model") or "")).upper() != want or str(meta.get("axis") or "") != axis_kind:
            continue
        rows = prm_rows(os.path.join(folder, name))
        if not rows:
            continue
        count += 1
        for n in numbers:
            if n in rows:
                seen[n].add(_num_or_text(rows[n][0]))
    return {n for n, vals in seen.items() if len(vals) >= 2}, count


def axis_limits(newtext, label):
    """書いたあとの姿での、その軸の範囲（1320 ＋側, 1321 −側, 限られているか）。読めなければ (None, None, False)。
    ＋側が −側より小さい（-1／+1 など）ときは範囲なし（BASIC の出荷時の値）。"""
    from . import fanuc_param
    p, n = fanuc_param.get_value(newtext, "1320", label), fanuc_param.get_value(newtext, "1321", label)
    try:
        pf, nf = float(str(p).replace("+", "")), float(str(n).replace("+", ""))
    except (TypeError, ValueError):
        return None, None, False
    return pf, nf, pf > nf


def range_problem(newtext, label, measure, name=""):
    """測る範囲 measure=(始め, 終わり)（分からなければ None）が、書いたあとの範囲に入るか。入らなければ理由の一文。"""
    plus, minus, limited = axis_limits(newtext, label)
    if not limited:
        return ""
    lim = f"{name or label} の範囲が {minus:+g}°〜{plus:+g}° に限られます"
    if not measure:
        return lim + "。測る範囲が登録に無いので、入るか確かめられません"
    lo, hi = min(measure), max(measure)
    if lo < minus or hi > plus:
        return lim + f"。測る範囲 {lo:+g}°〜{hi:+g}° が入りません（このまま測ると範囲の端で機械が止まります）"
    return ""
