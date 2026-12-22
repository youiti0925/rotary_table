"""つないだ機械が何号機かを、機械を読んで決める（2026-12-22 ゆうさん）。

窓の右上に「18号機 192.168.1.1」と出たが、これは 35号機がつながっているのに、IP と号機を結び付けた古い設定
（focas_unit_by_host）を出していただけだった。IP から号機は決めない。決める道は machine_decide.identify_unit
（各軸の 2165 を制御装置マスタと照らす）で、機械が読めなければ「号機は分かりません」。
"""
from __future__ import annotations

from . import controllers, easy_machine_in, wizard_probe


def read_unit(client, settings, controllers_list=None) -> dict:
    """つながっている client から機械を読み、{"unit","units","how","cnc_id"} を返す。unit は1台に決まった時だけ入る。
    読めなかった時は unit="" ・how="読めません"（呼ぶ側は号機を出さない）。"""
    try:
        ident = client.call("identify") or {}
        names = ident.get("axis_names") or []
        n = max(1, min(len(names) or wizard_probe.MAX_AXES, wizard_probe.MAX_AXES))
        res = client.call("param_read_many", {"items": [{"no": wizard_probe.AMR_PARAM, "label": f"A{k}"} for k in range(1, n + 1)]})
        axes = {k: {"motor_id": "", "amr": ""} for k in range(1, n + 1)}
        for it in res.get("items", []):
            if it.get("ok"):
                k = int(str(it.get("label", "A0"))[1:] or 0)
                if k in axes:
                    axes[k]["amr"] = wizard_probe._clean(it.get("value"))
        probe = {"cnc_type": str(ident.get("cnc_type") or "").strip(), "cnc_id": ident.get("cnc_id") or "",
                 "axis_names": list(names), "axes": axes}
        if controllers_list is None:
            controllers_list = _master(settings)
        idn = easy_machine_in.identify(probe, controllers_list)
        return {"unit": idn.get("unit") or "", "units": list(idn.get("units") or []), "how": idn.get("how") or "",
                "cnc_id": probe["cnc_id"]}
    except Exception as e:
        return {"unit": "", "units": [], "how": "読めません", "cnc_id": "", "error": str(e)}


def _master(settings):
    from pathlib import Path
    from .settings import app_dir
    p = settings.get("controller_master_csv", "") or ""
    if p and not Path(p).is_absolute():
        p = str(app_dir() / p)
    return controllers.load_controllers(p) if p else []
