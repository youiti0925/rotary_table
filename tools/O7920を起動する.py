# -*- coding: utf-8 -*-
"""通し測定が「機械の起動ボタンを押してください」で待っている時に、アプリの起動と同じ関数で O7920 を1回だけ起動する。

使い方: python tools/O7920を起動する.py 本物のsettings.json [--start [--burst]] [--repeat-only]
--start が無ければ、起動してよい状態かを読むだけ。リセットは送らない。だめな時は起動しない。
"""
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
READY = "オーバーランを待っています"


def _send_tool():
    spec = importlib.util.spec_from_file_location("send7920", ROOT / "tools" / "O7920を送る.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def reasons(client, settings, carto_state, sleep=time.sleep):
    """起動してはいけない理由（無ければ空）。読むだけ。"""
    from nd287_app import carto_dialog as D, carto_nc, carto_reset, focas_ops
    tool, why = _send_tool(), []
    ok, text = D.preflight(client)
    if not ok:
        why.append(text)
    st = client.call("status").get("text") or {}
    print("状態", st)
    if st.get("run") != "リセット" or st.get("alarm") not in ("なし", "電池低下") or st.get("emergency") != "なし":
        why.append(f"機械が起動できる状態ではありません {st}")
    same = focas_ops.inspect_programs(client, tool.make()[0], carto_nc.fanuc.DEFAULT_EOB,
                                      folder=settings.get("focas_prog_folder") or focas_ops.DEFAULT_PROG_FOLDER)
    print("機械の中の中身", same)
    if same != {tool.NUMBER: "same"}:
        why.append("機械の中の O7920 が、送った中身と違います")
    a = carto_reset.read_position(client, tool.AXIS)
    sleep(3.0)
    b = carto_reset.read_position(client, tool.AXIS)
    print("A軸の位置", a, b)
    if a is None or a != b:
        why.append("A軸の位置が読めないか、動いています")
    print("CARTO", carto_state)
    if READY not in (carto_state or ""):
        why.append("CARTO が測定待ち（オーバーランを待っています）ではありません")
    return why


def carto_state():
    from nd287_app import carto_run
    return (carto_run.Capture().status() or {}).get("state", "")      # 読むだけ


def main(argv, client=None, state=None):
    from nd287_app import carto_dialog as D, focas_client
    settings = json.loads(Path(argv[0]).read_text(encoding="utf-8-sig"))
    raw = client or focas_client.make_client(settings)
    raw.start()
    try:
        raw.call("connect", {"host": settings.get("focas_host"), "port": int(settings.get("focas_port", 8193) or 8193),
                             "families": dict(settings.get("focas_families") or {})})
        c = D._UnitByHostClient(raw, settings)
        why = reasons(c, settings, carto_state() if state is None else state)
        if why:
            print("起動しません:", "／".join(why))
            return 1
        print("起動してよい状態です")
        if "--start" not in argv:
            return 0
        if "--burst" in argv:               # 普通の起動が受け付けられなかった時の2回目（ST を1秒間続けて書く。1回だけ）
            from nd287_app import experiment_ops as E
            ok, msg = E.cycle_start(c, expect_program=_send_tool().NUMBER, burst=True)
            if ok:
                ok, why = D.verify_moving(c)
                msg = msg if ok else why
        else:
            ok, msg = D.launcher(c, _send_tool().NUMBER, False)()
        print("起動:" if ok else "★起動できませんでした:", msg)
        return 0 if ok else 1
    finally:
        raw.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
