# -*- coding: utf-8 -*-
"""CARTO の通し測定（回転）のプログラムを、通しの窓と同じ送り方（控え→送る→読み戻し）で送る。機械は起動しない・動かさない。

「アプリが機械を起動する」のチェックを外した回転の測定では、窓に「送る…」が出ないため（2026-12-22）。
使い方: python tools/O7920を送る.py 本物のsettings.json 控えの置き場所 [--send] [--repeat-only]
--send が無ければ、今の機械の中身が同じか・送れるかを読むだけ。
"""
import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

NUMBER, AXIS = 7920, "A"


def make(first=None):
    """RTT-457,WB 回転フルクロ: ホイール10°・ウォーム0.020°10分割（画面の読み取り）・再現4か所7回。
    first: 窓の「どこから測るか」と同じ（0=ホイールから・1=ウォームから・2=再現性だけ）。"""
    first = (2 if "--repeat-only" in sys.argv else 0) if first is None else first
    from dataclasses import replace

    from nd287_app import carto_nc, carto_run as R
    lines, shots = carto_nc.build([R.wheel(10), replace(R.worm(0.020, 10), read=True), R.repeat(4, 7)][first:], number=NUMBER, axis=AXIS)
    return carto_nc.nc_bytes(lines), shots


def choose(client):
    """起動ボタンで動くのがこの番号になるように、機械で呼び出しておく（動かさない）。呼び出し中の番号を読んで確かめる。"""
    from nd287_app import experiment_ops as E
    ok, msg = E.select_program(client, NUMBER)
    now = client.call("prog_number").get("main")
    print("呼び出し:", msg, "いまの番号", now, "操作盤の指摘", E.run_flags(client)[0], "状態", client.call("status").get("text"))
    return 0 if ok and int(now or 0) == NUMBER else 1


def main(argv, client=None):
    from nd287_app import carto_dialog as D, carto_nc, focas_backup, focas_client, focas_ops
    settings = json.loads(Path(argv[0]).read_text(encoding="utf-8-sig"))
    data, shots = make()
    print(f"O{NUMBER} 軸{AXIS} 測る回数 {shots} SHA256 {hashlib.sha256(data).hexdigest()}")
    eob = carto_nc.fanuc.DEFAULT_EOB
    folder = settings.get("focas_prog_folder") or focas_ops.DEFAULT_PROG_FOLDER
    raw = client or focas_client.make_client(settings)
    raw.start()
    try:
        raw.call("connect", {"host": settings.get("focas_host"), "port": int(settings.get("focas_port", 8193) or 8193),
                             "families": dict(settings.get("focas_families") or {})})
        c = D._UnitByHostClient(raw, settings)
        cnc_id = c.call("identify").get("cnc_id")
        run = (c.call("status").get("text") or {}).get("run")
        same = focas_ops.inspect_programs(c, data, eob, folder=folder)
        print("CNC ID", cnc_id, "運転", run, "機械の中の中身", same)
        if same and all(v == "same" for v in same.values()):
            print("もう同じ中身が入っています。送りません")
            return choose(c) if "--send" in argv and run == "リセット" else 0
        if "--send" not in argv:
            return 0
        if run != "リセット":
            print("機械がリセット状態ではないので送りません")
            return 1
        res = focas_backup.take_backup(c, Path(argv[1]), settings, purpose="書込前", host=settings.get("focas_host"), only_programs={NUMBER})
        print("控え", res.folder)
        common = dict(folder=folder, cnc_id=cnc_id, backup_info=focas_backup.load_info(Path(res.folder)), allowed=focas_ops.DEFAULT_ALLOWED_ALARMS)
        plan = focas_ops.check_program_send(c, data, eob, **common)
        if plan.get("reasons"):
            print("送れません:", " / ".join(map(str, plan["reasons"])))
            return 1
        out = focas_ops.run_program_send(c, data, eob, approved=True, overwrite=bool(plan.get("overwrite_needed")), **common)
        after = focas_ops.inspect_programs(c, data, eob, folder=folder)
        ok = bool(out.get("ok")) and bool(after) and all(v == "same" for v in after.values())
        print("送りました。読み戻しも一致" if ok else "★送れていません", D.send_message(out, NUMBER), after)
        return choose(c) if ok else 1
    finally:
        raw.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
