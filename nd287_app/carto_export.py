"""CARTO Explore から、保存した測定を RTA ファイルに書き出す（画面の部品を読んで押す）。

書き出し先は CARTO が最初に選んでいるフォルダ（このPCではダウンロード）。
できたファイルは、書き出す前に無かった .rta を探して確かめる。
"""
from __future__ import annotations

import time
from pathlib import Path

from . import carto_uia as U
from .carto_run import CartoError

EXPLORE_TITLE = "CARTO - Explore"
FOLDER_TITLE = "フォルダーの参照"


def downloads():
    return Path.home() / "Downloads"


class Explore:
    def __init__(self, window=None, sleep=time.sleep, open_window=U.Window):
        self.w = window or open_window(EXPLORE_TITLE)
        self.open_window, self.sleep = open_window, sleep

    def _wait(self, window, what, timeout=20, **want):
        for _ in range(int(timeout * 2)):
            for e in window.elements():
                if all(getattr(e, k) == v for k, v in want.items()):
                    return e
            self.sleep(0.5)
        raise CartoError("screen", f"CARTO Explore の画面に「{what}」が出ません")

    def _row(self, title):
        for e in self.w.elements():
            if e.auto_id == "TestNameTextBlock" and e.name == title:
                return e
        return None

    def show_list(self):
        self.w.front()
        if not any(e.auto_id == "TestsList" for e in self.w.elements()):
            self._wait(self.w, "測定の一覧へ戻るボタン", auto_id="MoveToHomeScreen").press()
        self._wait(self.w, "更新ボタン", auto_id="RefreshCommand").press()
        self.sleep(2.0)

    def export(self, title, folder=None, timeout=30):
        """題名が title の測定（一番新しいもの）を書き出し、できたファイルを返す。"""
        folder = Path(folder or downloads())
        self.show_list()
        row = self._row(title)
        if row is None:
            raise CartoError("not_saved", f"CARTO の一覧に「{title}」がありません")
        before = set(folder.glob("*.rta"))
        row.click()
        self.sleep(0.8)
        start = time.time()
        self._wait(self.w, "書き出しのメニュー", auto_id="DropDown_Button").press()
        self._wait(self.w, "ファイルへ書き出す", auto_id="ExportToFilesCommand").press()
        self.sleep(2.0)
        dialog = self.open_window(FOLDER_TITLE)
        self._wait(dialog, "OK", name="OK", control_type=U.BUTTON).press()
        for _ in range(int(timeout * 2)):
            new = {p for p in folder.glob("*.rta") if p not in before or p.stat().st_mtime >= start - 2}     # 同じ名前は上書きされる
            if new:
                break
            self.sleep(0.5)
        else:
            raise CartoError("export", f"書き出したファイルが {folder} にありません")
        self.sleep(1.0)
        self._wait(self.w, "書き出し完了の OK", name="OK", control_type=U.BUTTON).press()
        return max(new, key=lambda p: p.stat().st_mtime)
