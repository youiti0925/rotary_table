"""全試験を流す入口（`python tests/run_tests.py [ファイル名の一部]`）。

試験のファイルごとに別のプロセスで流し、同時に数本ずつ進める。
1つのプロセスで全部流すと、前の試験が開いたまま放ったメイン画面が溜まり続け、
後の試験ごとに全部の窓のスタイルが引き直されて全体が約30分かかる（終わりに Qt が落ちることもある）。
窓を試験の間に消す方法は、消した窓を後から触って落ちたので採らなかった。

使い方: python tests/run_tests.py            全部
        python tests/run_tests.py focas       名前に focas を含むファイルだけ
環境変数 NJOBS で同時の数を変えられる（既定 4）。落ちたファイルの出力を最後にまとめて出す。
"""
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def run_one(path):
    env = dict(os.environ)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(HERE), str(ROOT), env.get("PYTHONPATH", "")]))
    t0 = time.time()
    p = subprocess.run([sys.executable, str(HERE / "_run_one.py"), f"tests.{path.stem}"],
                       cwd=ROOT, env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return path.stem, p.returncode, time.time() - t0, p.stdout + p.stderr


def main():
    key = sys.argv[1] if len(sys.argv) > 1 else ""
    files = sorted(f for f in HERE.glob("test_*.py") if key in f.stem)
    jobs = int(os.environ.get("NJOBS", "4"))
    t0 = time.time()
    bad = []
    guard = ROOT / "マスタ" / "モーター番号表.csv"      # 試験（easy_mode など）が機械から読んだモーターを本物の表へ足してしまう。終わりに戻す
    try:
        guard_before = guard.read_bytes()
    except OSError:
        guard_before = None
    with ThreadPoolExecutor(jobs) as ex:
        for name, code, sec, out in ex.map(run_one, files):
            mark = "OK  " if code == 0 else "NG  "
            print(f"{mark}{sec:6.1f}秒 {name}", flush=True)
            if code != 0:
                bad.append((name, out))
    for name, out in bad:
        print(f"\n===== {name} =====\n{out[-3000:]}")
    try:
        if guard_before is not None and guard.read_bytes() != guard_before:
            guard.write_bytes(guard_before)
            print("※試験が マスタ/モーター番号表.csv を書き換えたので、元に戻しました（途中は他の試験が見る＝test_motor_capacity が揺れる原因）")
        for f in guard.parent.glob(guard.name + ".bak"):
            f.unlink()
    except OSError:
        pass
    for f in ("settings.json", "settings.json.bak"):
        try:
            (ROOT / f).unlink()
        except OSError:
            pass
    print(f"\n{len(files)} ファイル・{len(bad)} 件失敗・所要 {time.time() - t0:.0f} 秒")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
