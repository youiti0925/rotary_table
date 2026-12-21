# -*- coding: utf-8 -*-
"""次の RT-283,F（18号機 Z・117073TY・セミクロ -40〜130° 5°・ホイール→ウォーム 0.5°→再現 5か所×7回）の測定を、
偽の機械・偽の CARTO・偽の XR20 で最初から最後まで通し、アプリが出す文を偽の時計の時刻つきで docs/次の測定_模擬_RT-283F.md に書く。
使い方: python tools/次の測定の模擬.py"""
import os
import sys
import tempfile
import unittest
from unittest import mock

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, root)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.test_carto_whole import Base, World  # noqa: E402
from nd287_app import carto_app  # noqa: E402


class Sim(Base):
    def runTest(self):
        w = World(first=-40.0, points=(35, 11, 35))
        d = self.make(w)
        d.e_machine.setText("117073")
        d.s_start.setValue(-40)
        d.s_end.setValue(130)
        d.s_wheel.setValue(5)
        d.s_span.setValue(5)
        d.s_div.setValue(10)
        d.s_points.setValue(5)
        d.s_runs.setValue(7)
        log = []
        d.said.connect(lambda t: log.append((w.clk.t, t)))
        err = self.start(d, w)
        self.log, self.w, self.d, self.err = log, w, d, err


def fmt(sec):
    return f"{int(sec // 60):02d}:{int(sec % 60):02d}"


if __name__ == "__main__":
    s = Sim()
    s.setUp() if hasattr(s, "setUp") else None
    s.runTest()
    w, d = s.w, s.d
    lines = ["# 次の測定の模擬（RT-283,F・18号機 Z・117073TY・セミクロ -40〜130° 5°）\n",
             "偽の機械・偽の CARTO・偽の XR20 で、窓の「② 通し測定を始める」を最初から最後まで通した記録です（偽の時計。実機の時間ではありません）。",
             f"結果: {'エラー ' + str(s.err) if s.err else '最後まで通りました'}／保存した段: {len(w.saved)}／{len(d.titles())}（{' / '.join(t.split('_')[-1] for t in w.saved)}）\n",
             "## アプリが出した文（開始からの時間 mm:ss）\n", "| 時間 | アプリの表示 |", "|---|---|"]
    for t, text in s.log:
        lines.append(f"| {fmt(t)} | {text.replace('|', '/')} |")
    path = os.path.join(root, "docs", "次の測定_模擬_RT-283F_生ログ.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(path, len(s.log), "行", "エラー" if s.err else "OK")
