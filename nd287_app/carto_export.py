"""CARTO Explore から、保存した測定を RTA ファイルに書き出す（画面の部品を読んで押す）。

書き出し先は CARTO が最初に選んでいるフォルダ（ダウンロード・デスクトップ・ドキュメントを探す）。
できたファイルは、書き出す前に無かった .rta を探して確かめる。
"""
from __future__ import annotations

import shutil
import time
from pathlib import Path

from . import carto_uia as U
from .carto_run import CartoError

EXPLORE_TITLE = "CARTO - Explore"
FOLDER_TITLE = "フォルダーの参照"


def export_folders():
    """CARTO が書き出し先に選んでいるかもしれない場所（前に選んだ所を覚えるので、いつも同じとは限らない。
    2026-12-16 はダウンロードとデスクトップの両方になった）。"""
    home = Path.home()
    out = [home / n for n in ("Downloads", "Desktop", "Documents")]
    out += [home / "OneDrive" / n for n in ("Desktop", "Documents", "デスクトップ", "ドキュメント")]
    return [p for p in out if p.is_dir()]


def rta_files(folders):
    return {p for d in folders for p in Path(d).glob("*.rta")}


ARCHIVE_DIR = "CARTO書き出し"


def archive_rta(path, root):
    """アプリが書き出させた RTA を、デスクトップ等から測定データの下へ移す（消さない）。

    移し先: <測定データ>/CARTO書き出し/<日付>_<時分>_<元の名前>.rta（元の名前に機番が入る）。
    同じ名前があれば上書きせず _2, _3 …を付ける。移せなければ元の場所のまま（None を返す）。"""
    src = Path(path)
    try:
        if not src.is_file():
            return None
        folder = Path(root) / ARCHIVE_DIR
        if src.parent.resolve() == folder.resolve():
            return src
        folder.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M", time.localtime(src.stat().st_mtime))
        dest, n = folder / f"{stamp}_{src.name}", 2
        while dest.exists():
            dest = folder / f"{stamp}_{src.stem}_{n}{src.suffix}"
            n += 1
        shutil.move(str(src), str(dest))
        return dest
    except OSError:
        return None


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
        viewer = [e for e in self.w.elements() if e.auto_id == "Test viewer"]
        if viewer:                                  # 開いた直後は最初の画面（2026-12-16 実機）
            viewer[0].press()
            self._wait(self.w, "測定の一覧", auto_id="TestsList")
        if not any(e.auto_id == "TestsList" for e in self.w.elements()):
            self._wait(self.w, "測定の一覧へ戻るボタン", auto_id="MoveToHomeScreen").press()
        self._wait(self.w, "更新ボタン", auto_id="RefreshCommand").press()
        self.sleep(2.0)

    def titles(self):
        """CARTO の一覧に出ている測定の題名（上から順）。手で撮った測定もここから選べる。"""
        self.show_list()
        out = []
        for e in self.w.elements():
            if e.auto_id == "TestNameTextBlock" and e.name and e.name not in out:
                out.append(e.name)
        return out

    def _close_summary(self):
        """前の「エクスポート概要」が開いたままなら閉じる。"""
        for e in self.w.elements():
            if e.name == "OK" and e.control_type == U.BUTTON:
                e.press()
                self.sleep(1.0)

    def export(self, title, folder=None, timeout=30):
        """題名が title の測定（一番新しいもの）を書き出し、できたファイルを返す。"""
        folders = [Path(folder)] if folder else export_folders()
        self.show_list()
        self._close_summary()
        row = self._row(title)
        if row is None:
            raise CartoError("not_saved", f"CARTO の一覧に「{title}」がありません")
        before = rta_files(folders)
        row.click()
        self.sleep(0.8)
        start = time.time()
        self._wait(self.w, "書き出しのメニュー", auto_id="DropDown_Button").press()
        self._wait(self.w, "ファイルへ書き出す", auto_id="ExportToFilesCommand").press()
        self.sleep(2.0)
        dialog = self.open_window(FOLDER_TITLE)
        self._wait(dialog, "OK", name="OK", control_type=U.BUTTON).press()
        for _ in range(int(timeout * 2)):
            new = {p for p in rta_files(folders) if p not in before or p.stat().st_mtime >= start - 2}     # 同じ名前は上書きされる
            if new:
                break
            self.sleep(0.5)
        else:
            raise CartoError("export", "書き出したファイルが見つかりません（CARTO の書き出し先をダウンロードかデスクトップにしてください）")
        self.sleep(1.0)
        self._wait(self.w, "書き出し完了の OK", name="OK", control_type=U.BUTTON).press()
        return max(new, key=lambda p: p.stat().st_mtime)
