# -*- coding: utf-8 -*-
"""偽物の機械で最初から最後まで通した記録を docs/通し試験の記録.md に1行足す（会社PCへ入れる前に必ずやる。2026-12-21 決まり7）。
使い方: python tools/通しの記録を残す.py   （tests/test_carto_whole.py を回し、版・日時・結果を残す。通らなければ「失敗」と残す）"""
import datetime
import os
import subprocess
import sys

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
r = subprocess.run([sys.executable, "-m", "unittest", "tests.test_carto_whole", "tests.test_carto_offline", "tests.test_carto_offline_ui", "tests.test_carto_nc_subs", "tests.test_carto_speed", "tests.test_carto_scenarios", "tests.test_carto_window", "tests.test_carto_stuck_watchdog", "tests.test_single_instance", "tests.test_rotary_full_day", "tests.test_carto_launch_retry", "tests.test_carto_unit_shown", "tests.test_carto_from_easy.TestCartoFromEasy.test_conditions_reach_the_window", "tests.test_carto_m00_switch", "tests.test_prog_slots", "tests.test_slots_whole", "tests.test_swap_whole", "tests.test_stale_copy", "-v"], cwd=root, env=env, capture_output=True, text=True)
tail = (r.stderr or "").strip().splitlines()
ran = next((l for l in tail if l.startswith("Ran ")), "")
ok = r.returncode == 0
rev = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root, capture_output=True, text=True).stdout.strip()
dirty = bool(subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=root, capture_output=True, text=True).stdout.strip())
now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime("%Y-%m-%d %H:%M JST")
cases = [l.split(" ... ")[0].split(" (")[0] for l in (r.stderr or "").splitlines() if " ... " in l]
line = f"| {rev}{'（未コミットの変更あり）' if dirty else ''} | {now} | {'成功' if ok else '失敗'} | {ran} | {'、'.join(cases)} |\n"
path = os.path.join(root, "docs", "通し試験の記録.md")
if not os.path.exists(path):
    with open(path, "w", encoding="utf-8") as f:
        f.write("# 偽物の機械で最初から最後まで通した記録\n\n"
                "会社PCへ入れてよいのは、この表に「成功」の行がある版だけ（2026-12-21）。`python tools/通しの記録を残す.py` で足す。"
                "通すのは `tests/test_carto_whole.py`（窓の「始める」から保存まで・止まった時の立て直し・失敗した段だけのやり直し）。\n\n"
                "| 版 | 日時 | 結果 | 件数 | 通した場面 |\n|---|---|---|---|---|\n")
with open(path, "a", encoding="utf-8") as f:
    f.write(line)
print(line.strip())
sys.exit(0 if ok else 1)
