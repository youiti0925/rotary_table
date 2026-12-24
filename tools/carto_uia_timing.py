"""CARTO の画面を読む速さを測る（読むだけ。押さない・打たない・機械に触らない）。会社PCの CARTO を開いたまま、
  python -m tools.carto_uia_timing
まとめ読み（新）と1つずつ読み（旧）で、同じ画面を5回ずつ読み、秒と部品数、中身が一致するかを出す。"""
import sys
import time

from nd287_app import carto_uia as U
from nd287_app.carto_run import CAPTURE_TITLE


def main():
    w = U.Window(CAPTURE_TITLE)
    res = {}
    for label, ok in (("まとめ読み", True), ("1つずつ", False)):
        w.cache_ok = ok
        times, last = [], None
        for _ in range(5):
            t = time.monotonic()
            els = w.elements()
            times.append(time.monotonic() - t)
            last = sorted((e.auto_id, e.name, e.control_type, e.enabled) for e in els)
        res[label] = last
        print(f"{label}: 部品 {len(last)} 個  秒 {' '.join(f'{x:.2f}' for x in times)}  平均 {sum(times)/len(times):.2f}")
    same = res["まとめ読み"] == res["1つずつ"]
    print("中身は同じ" if same else "中身が違います（まとめ読みは使わないでください）")
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
