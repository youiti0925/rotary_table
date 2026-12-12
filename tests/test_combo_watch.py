# -*- coding: utf-8 -*-
"""全部の組み合わせを自動で通して、決まりを見張る（2026-12-12 操作性の案 2）。

今まで人が写真で1通りずつ通して見つけていた「止まる頁」「前の頁と食い違う頁」「選ぶ所が見えない頁」を、
版を作るたびに機械で見つける。新しい指摘が出たら、下の RULES に1つ足せば、次から全部の組み合わせで見張る。
機械は偽物。実機の確認ではない。
"""
import itertools
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from nd287_app import easy_flow as F                       # noqa: E402
from tests.test_easy_mode import FakeHost, FakePoller, S   # noqa: E402

MACHINES = {"ok": lambda: S(aut=0, emergency=1), "offline": lambda: F.OFFLINE, "running": lambda: S(aut=1, run=3)}
CHOICES = [("auto", "auto"), ("manual", "auto"), ("auto", "manual"), ("manual", "manual")]
KINDS = ["セミ・モーター", "セミ・駆動装置", "フルクロ・スケール付き"]
MAX_STEPS = 40


class Host(FakeHost):
    def __init__(self, kind):
        super().__init__()
        self._kind = kind

    def chosen_kind(self):
        return self._kind


def visible_in_view(dlg, w):
    """押す・選ぶボタンが、送らなくても見えているか（右の札の見える枠の中に全部入っているか）。"""
    from PySide6 import QtCore
    if not w.isVisible():
        return True
    sa = dlg.right_scroll
    if not sa.isAncestorOf(w):
        return True
    vp = sa.viewport()
    r = QtCore.QRect(w.mapTo(vp, QtCore.QPoint(0, 0)), w.size())
    return vp.rect().adjusted(-1, -1, 1, 1).contains(r)


class Walk:
    """1つの組み合わせで、最後まで「次へ」で歩く。"""

    def __init__(self, app, st, params, prog, kind, skip_machine):
        from nd287_app import easy_mode
        self.dlg = d = easy_mode.EasyModeDialog(Host(kind), FakePoller(st))
        d._lan_run = lambda script, timeout=20: "[]"
        d.photo_base = __import__("tempfile").mkdtemp()
        d.resize(1260, 632)                  # 会社PC（1920×1080・150%）で使える所
        d.show()
        app.processEvents()
        d._start_flow("measure")
        app.processEvents()
        d.ctx["params"], d.ctx["prog"] = params, prog
        d.ctx["skip_machine"] = skip_machine
        d.host.e_machine.setText("1234")
        d.host.e_operator.setText("x")
        d.host.e_temp.setText("20")
        self.app = app
        self.kind = kind
        self.skip_machine = skip_machine
        self.pages = []                      # (手順の id, 問題の一覧)
        self.problems = []

    def sid(self):
        return F.STEPS[self.dlg.i]["id"]

    def check_page(self):
        d, sid = self.dlg, self.sid()
        found = []
        for rule in RULES:
            msg = rule(self, d, sid)
            if msg:
                found.append(msg)
        self.pages.append(sid)
        self.problems += [f"{sid}: {m}" for m in found]

    def run(self):
        d = self.dlg
        for _ in range(MAX_STEPS):
            self.app.processEvents()
            d._refresh()
            self.check_page()
            if self.sid() in ("finish", "home"):
                break
            before = d.i
            d._next()
            self.app.processEvents()
            if d.i == before:
                break
        d.host.capturing, d.host.saved = False, True     # 閉じるときの確かめ窓で止まらないように
        d.done(0)
        return self


# ------------------------------------------------------------------ 決まり（今日の指摘をそのまま）
def rule_no_machine_pages_for_drive_unit(w, d, sid):
    """駆動装置は、モーターと制御装置のセット。社内の号機を選ぶ・書く・送る画面を開かない・操作盤の手順を出さない。"""
    if w.skip_machine and w.kind == "セミ・駆動装置":
        if getattr(d, "_wiz", None) is not None:
            return "駆動装置なのに「機械に入れる」の画面（号機の一覧）が開いている"
        if sid in F.DRIVE_SKIP:
            return "駆動装置なのに社内の号機の操作盤の手順が出ている"


def rule_choice_buttons_visible(w, d, sid):
    """選ぶボタンは、送らないと見えない場所に置かない。"""
    bad = []
    for name in ("_choice_btns", "_kind_btns"):
        v = getattr(d, name, None) or {}
        for key, b in (v.items() if isinstance(v, dict) else []):
            if hasattr(b, "isVisible") and not visible_in_view(d, b):
                bad.append(str(key))
    if bad:
        return "選ぶボタンが見える枠の外: " + ",".join(bad)


def rule_all_buttons_visible(w, d, sid):
    """押すボタン・選ぶ欄は、右の札を送らなくても見える所にある（案7）。"""
    from PySide6 import QtWidgets
    bad = []
    for b in d.right_w.findChildren(QtWidgets.QAbstractButton) + d.right_w.findChildren(QtWidgets.QComboBox):
        if b.isVisible() and b.isEnabled() and not visible_in_view(d, b):
            bad.append((b.text() if hasattr(b, "text") else "")[:12] or b.objectName())
    if bad:
        return "送らないと見えないボタン: " + ",".join(bad[:4])


def rule_page_has_a_way_forward(w, d, sid):
    """止まる頁には「今できること」のボタンが1つ以上ある（行き止まりを作らない）。"""
    if sid in ("save", "end", "done", "measuring", "finish", "home"):
        return None
    for b in (d.b_next, d.b_skip, d.b_back):
        if b.isVisible() and b.isEnabled():
            return None
    if getattr(d, "_wiz", None) is not None:
        return None
    return "進むボタンも戻るボタンも使えない"


def rule_font_floor(w, d, sid):
    """字が下限（7pt）より小さくない。"""
    from PySide6 import QtWidgets
    small = []
    for lab in d.findChildren(QtWidgets.QLabel):
        if lab.isVisible() and lab.text().strip():
            pt = lab.font().pointSizeF()
            if 0 < pt < 7:
                small.append(f"{lab.text()[:10]}({pt}pt)")
    if small:
        return "字が小さすぎる: " + ",".join(small[:3])


def rule_model_not_empty(w, d, sid):
    """前の頁で決めた型式が、次の頁で空にならない。"""
    if not d.host.e_model.text().strip():
        return "型式が空になっている"


RULES = [rule_no_machine_pages_for_drive_unit, rule_choice_buttons_visible, rule_all_buttons_visible, rule_page_has_a_way_forward,
         rule_font_floor, rule_model_not_empty]


class TestComboWatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_every_combination(self):
        bad = {}
        n = 0
        for (m, mk), (pa, pr), kind, skip in itertools.product(MACHINES.items(), CHOICES, KINDS, (False, True)):
            n += 1
            w = Walk(self.app, mk(), pa, pr, kind, skip).run()
            if w.problems:
                bad[f"機械={m} パラメータ={pa} プログラム={pr} 種類={kind} 飛ばす={skip}"] = w.problems
        self.assertGreater(n, 50)
        if bad:
            lines = []
            for k, v in list(bad.items())[:12]:
                lines.append(k + "\n   " + "\n   ".join(sorted(set(v))[:4]))
            self.fail(f"{len(bad)} / {n} 通りに問題\n" + "\n".join(lines))

    def test_walk_ends_for_each_combination(self):
        for (pa, pr), skip in itertools.product(CHOICES, (False, True)):
            w = Walk(self.app, S(aut=0, emergency=1), pa, pr, KINDS[0], skip).run()
            self.assertLess(len(w.pages), MAX_STEPS, f"{pa}/{pr}/{skip}: 終わらない {w.pages[-5:]}")


if __name__ == "__main__":
    unittest.main()
