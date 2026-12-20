"""run_tests.py が1ファイルずつ流す入口。モーター番号表を一時の写しに差し替えてから unittest を流す
（機械から読んだモーターを自動で表へ足す機能が、試験のたびに本物の マスタ/モーター番号表.csv を書き換えていた）。"""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def isolate_motor_table():
    from nd287_app import gui
    src = ROOT / "マスタ" / "モーター番号表.csv"
    tmp = Path(tempfile.mkdtemp()) / "モーター番号表.csv"
    if src.exists():
        shutil.copyfile(src, tmp)
    gui._motor_table_path = lambda settings=None: str(tmp)


if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
    isolate_motor_table()
    unittest.main(module=None, argv=[sys.argv[0]] + sys.argv[1:], verbosity=1)
