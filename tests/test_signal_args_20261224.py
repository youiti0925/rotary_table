# -*- coding: utf-8 -*-
"""ボタンの信号(clicked/triggered)の値が、既定値のある引数に入る型の不具合の再発防止（2026-12-24）。
Qt の clicked は bool(checked) を渡す。connect(self.メソッド) でそのメソッドの第1引数が既定値付きの別の意味の引数だと、
False が入る（部分再測定は preselect=False で落ち、駆動装置の表の保存は confirm=False で確認が抜けた）。"""
import ast
import glob
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SAFE_FIRST = {"checked", "_checked", "_c", "_", "on", "_i"}          # 信号の値を受けるための引数名
# 信号の bool を受けても害が無いと確かめた物（既定値 False と同じ／中で bool を除く）
GUARDED = {"_save_draft", "show_help", "show_param_dialog", "scan_switchbot"}


class TestNoSignalValueInDefaultArg(unittest.TestCase):
    def test_no_direct_connect_to_method_with_default_first_arg(self):
        bad = []
        for f in sorted(glob.glob(str(ROOT / "nd287_app" / "*.py"))):
            tree = ast.parse(Path(f).read_text(encoding="utf-8"))
            defs = {}
            for c in ast.walk(tree):
                if isinstance(c, ast.FunctionDef):
                    a = c.args
                    names = [x.arg for x in a.args]
                    if names and names[0] == "self":
                        names = names[1:]
                    defs.setdefault(c.name, []).append((names, len(a.defaults), a.vararg is not None))
            for c in ast.walk(tree):
                if not (isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "connect"
                        and isinstance(c.func.value, ast.Attribute) and c.func.value.attr in ("clicked", "triggered")):
                    continue
                t = c.args[0] if c.args else None
                name = t.attr if isinstance(t, ast.Attribute) else (t.id if isinstance(t, ast.Name) else None)
                if not name or name in GUARDED:
                    continue
                for names, nd, va in defs.get(name, []):
                    if names and nd >= len(names) and not va and names[0] not in SAFE_FIRST:      # 全部が既定値付き＝信号の bool が第1引数に入る
                        bad.append(f"{os.path.basename(f)}:{c.lineno} {name}({', '.join(names)})")
        self.assertEqual(bad, [], "信号の値が入る接続: " + " / ".join(bad))

    def test_no_lambda_default_first_arg_that_takes_the_signal(self):
        bad = []
        for f in sorted(glob.glob(str(ROOT / "nd287_app" / "*.py"))):
            tree = ast.parse(Path(f).read_text(encoding="utf-8"))
            for c in ast.walk(tree):
                if (isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "connect"
                        and isinstance(c.func.value, ast.Attribute) and c.func.value.attr in ("clicked", "triggered")
                        and c.args and isinstance(c.args[0], ast.Lambda)):
                    a = c.args[0].args
                    if a.args and len(a.args) == len(a.defaults) and not a.args[0].arg.startswith("_"):
                        bad.append(f"{os.path.basename(f)}:{c.lineno}")
        self.assertEqual(bad, [])


class TestButtons(unittest.TestCase):
    def test_drive_save_button_still_asks(self):
        from nd287_app import drive_programs_ui as U, drive_programs as DP
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        asked = []
        orig = QtWidgets.QMessageBox.question
        QtWidgets.QMessageBox.question = staticmethod(lambda *a, **k: (asked.append(1), QtWidgets.QMessageBox.No)[1])
        try:
            with tempfile.TemporaryDirectory() as d:
                dlg = U.DriveProgramsDialog({}, app_dir=d, who="管理")
                dlg.file = str(Path(d) / "t.csv")
                dlg.tb.setRowCount(1)
                for j, v in enumerate(("中間分割1", "9001", "10度")):
                    dlg.tb.setItem(0, j, QtWidgets.QTableWidgetItem(v))
                dlg.b_save.click()                     # 本当にボタンを押す
        finally:
            QtWidgets.QMessageBox.question = orig
        self.assertEqual(asked, [1], "保存ボタンで確認が出ていない")


if __name__ == "__main__":
    unittest.main()
