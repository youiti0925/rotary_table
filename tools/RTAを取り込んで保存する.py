# -*- coding: utf-8 -*-
"""CARTO の RTA を、アプリの「ロード」→「セーブ」と同じ道（MainWindow.load_carto / save）で保存し、主画面も写す。画面は出さない。
会社PCがロック中・他の窓が前にあって、アプリの画面を操作できない時に使う（2026-12-22 RT-283,F 117073TY）。
  python tools/RTAを取り込んで保存する.py --app <本物のアプリのフォルダ> --model RT-283,F --machine 117073TY --out <写真と記録のフォルダ> A.rta B.rta C.rta [--save]
--save を付けない時は、保存先と有無だけ見て何も書かない。同じ名前が1つでもあれば書かない。
設定（settings.json）は読むだけ。機械・表示器につながず、検査サーバー（Web）へも送らない。"""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main():
    sys.stdout.reconfigure(errors="replace")            # 会社PCの黒い窓（cp932）に無い字で落ちない
    ap = argparse.ArgumentParser()
    for name in ("--app", "--model", "--machine", "--out"):
        ap.add_argument(name, required=True)
    ap.add_argument("--save", action="store_true")
    ap.add_argument("files", nargs="+")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    log = open(out / "結果.txt", "w", encoding="utf-8")

    def say(s):
        log.write(str(s) + "\n")
        log.flush()
        print(s)

    app_folder = Path(a.app)
    if not (app_folder / "settings.json").is_file():
        say(f"止めました: 設定が見つかりません {app_folder}")
        return 1
    from nd287_app import settings as S
    S.app_dir = lambda: app_folder                      # 下の import より先に替える（保存先・送り待ちを本物のアプリと同じにする）
    S.settings_path = lambda: app_folder / "settings.json"
    from PySide6 import QtCore, QtWidgets
    from nd287_app import gui as G, nd287, sent_cleanup_ui
    st = S.load_settings()
    st.update(webapp_sync_enabled=False, focas_auto_find=False, param_history_on_save=False)
    G.save_settings = S.save_settings = lambda *_a, **_k: None
    sent_cleanup_ui.offer = lambda *_a, **_k: None
    asked = []

    def ask(kind):
        def f(_parent, title, text, *_a, **_k):
            asked.append(f"{kind} {title}: {text}")
            say("窓: " + asked[-1])
            return QtWidgets.QMessageBox.No
        return staticmethod(f)
    for kind in ("question", "warning", "information", "critical"):
        setattr(QtWidgets.QMessageBox, kind, ask(kind))

    app = QtWidgets.QApplication([])
    G.apply_font(app, st.get("ui_font_pt"))
    G.apply_theme(app, st.get("ui_theme") or "ネイビー・コーポレート")
    w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
    w._ask_overwrite = lambda existing, x_name: say(f"同じ名前があります: {existing}") or "cancel"
    w.setAttribute(QtCore.Qt.WA_DontShowOnScreen, True)

    def pump():
        for _ in range(10):
            app.processEvents()
            QtCore.QThread.msleep(20)
    w.resize(1280, 672)
    w.show()
    pump()
    asked.clear()                                       # 起動の時の知らせ（上に書いた）は保存を止めない
    w.load_carto(a.files)
    w.e_model.setText(a.model)
    w.e_machine.setText(a.machine)
    pump()
    no = w.save_file_no()
    say(f"型式 {w.e_model.text()} / 名前 {no} / 日付 {w.e_date.date().toString('yyyy-MM-dd')} / {w.current_mode()}")
    say(f"備考 {w.e_comment.text()}")
    path = G.build_save_path(G.resolve_save_root(st), w.e_model.text(), no, tilt=w.is_tilt())
    root = str(st.get("bs_save_root") or "").strip()
    say(f"PC {path}")
    say(f"サーバー {w.bs_dir(root) if root else '（空）'}")
    ok = bool(w.has_view_data()) and no == a.machine and not asked
    if not root or not Path(root).is_dir():
        say("止めました: 検査表のサーバーにつながりません")
        ok = False
    exist = w.save_existing_files(path, no)
    if exist:
        say(f"止めました: もうあります {[str(p) for p in exist]}")
        ok = False
    for name, kw in (("主画面_補正前", dict(corrected=False)), ("主画面_P補正後", dict(corrected=True, pitch=True))):
        w.set_corrected(**kw)
        pump()
        w.grab().save(str(out / f"{name}.png"))
    say(f"倍率 {w.devicePixelRatioF():g} 窓 {w.width()}x{w.height()}")
    w.set_corrected(False)
    if a.save and ok:
        w.save()
        pump()
        say(w.statusBar().currentMessage())
        ext = (".KS", ".RSK") if w.is_tilt() else (".BS", ".RS")
        for p in [path, path.with_name(f"{path.stem}_再現{path.suffix}")] + [w.bs_dir(root) / (no + e) for e in ext]:
            say(f"{'あり' if p.is_file() else '無し'} {p} {p.stat().st_size if p.is_file() else ''}")
    say("書いていません" if not ok else "終わり" if a.save else "書けます（まだ書いていません）")
    log.close()
    return 0 if ok else 1


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)          # 窓を閉じる時の処理（設定の書き込みなど）をさせない
