# -*- coding: utf-8 -*-
"""アプリ自身に、自分の画面を写させる（入れたアプリそのものの見た目を確かめるため。2026-11-26）。

起動: `nd287_bunkatsu.exe --self-shots <出すフォルダ>`
- 練習モードの場所（アプリの隣の `練習`）で動く。本番の設定・マスタ・測定データは書かない。機械にはつながない。
- 表示器は、にせ物。通常の画面と、はじめてモードの「測り方を確かめる → 軸取り外し → 測っています → こういう結果でした → 保存」を
  PNG にして、`結果.txt` に窓の大きさと、画面の中に収まったかを書く。写し終わったら自分で閉じる。
会社PCは、外から画面を操作する許可が出ないので、この方法で確かめる。
"""
import sys
import traceback
from pathlib import Path


def run(out_dir, settings, kata=None, kind=False, tilt_art=False, normal=False, fix=False, scenes=False, flows=False, work_standard=False,
        tilt_center=False, two_units=False, version=False):
    from PySide6 import QtCore, QtGui, QtWidgets
    from . import easy_flow, easy_mode, nd287
    from . import gui as G

    import os as _os
    if _os.environ.get("FLOWS_FONT_PT"):                           # 撮影だけ: 字の大きさを変えて写す（7と12の両方を見る）
        settings = dict(settings, ui_font_pt=int(_os.environ["FLOWS_FONT_PT"]))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    lines = []

    def say(s):
        lines.append(str(s))
        (out / "結果.txt").write_text("\n".join(lines), encoding="utf-8")      # 途中で止まっても、そこまでが残る

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    G.install_japanese_standard_buttons(app)
    G.main_big.FORCE_BIG = True                                     # 本番と同じ（主画面の形は文字の大きさで分けない）
    G.apply_font(app, settings.get("ui_font_pt", G.DEFAULT_FONT_PT))
    G.apply_theme(app, settings.get("ui_theme", G.DEFAULT_THEME))
    if _os.environ.get("FLOWS_FAMILY"):                             # 撮影だけ: 字体を変えて写す（会社PCの字体は幅が違うので、広い字体でも切れないか見る）
        _f = app.font()
        _f.setFamily(_os.environ["FLOWS_FAMILY"])
        app.setFont(_f)
    if _os.environ.get("FLOWS_WIDTH"):                              # 撮影だけ: 字の幅を広げて写す（115 = 会社PCの字体の幅を1.15倍で見積もる）
        _f = app.font()
        _f.setLetterSpacing(QtGui.QFont.PercentageSpacing, float(_os.environ["FLOWS_WIDTH"]))
        app.setFont(_f)
    scr = app.primaryScreen()
    a = scr.availableGeometry()
    say(f"画面: 使える範囲 {a.width()}x{a.height()}　倍率 {scr.devicePixelRatio()}　字 {settings.get('ui_font_pt')}pt　色 {settings.get('ui_theme')}")
    say(f"使っているPython: {sys.executable}")
    if version:
        # 入れた exe 自身に、自分の版を写させる（--self-shots <フォルダ> --version。入れ替えの確かめ用。2026-12-23）
        from .shared_sync import own_build
        b = own_build() or "（ソースから動かしています。版の印なし）"
        lab = QtWidgets.QLabel(f"ND287 分割測定\n\nこのアプリの版: {b}\n\n動いている exe:\n{sys.executable}")
        lab.setMargin(24)
        lab.setWindowTitle("ND287 分割測定　版 " + b)
        lab.show()
        for _ in range(8):
            app.processEvents()
        lab.grab().save(str(out / "版.png"))
        say(f"版: {b}")
        lab.close()
        return 0
    nd287.time.sleep = lambda s: None                               # にせ物の表示器の待ち時間を無くす

    class Poller:
        def __init__(self):
            self.st = easy_flow.machine_state({"values": {"aut": 1, "run": 3, "emergency": 0, "alarm": 0}}, [], online=True)

        def state(self):
            return dict(self.st)

        def pause(self): pass
        def resume(self): pass
        def stop(self): pass

    def pump(n=8):
        for _ in range(n):
            app.processEvents()
            QtCore.QThread.msleep(25)

    def inside(wd):
        if wd.isMaximized():                # 最大にした窓は、枠が画面の外へ数ピクセル出るのがふつう（Windows）。中身の大きさで見る
            ok = wd.width() <= a.width() and wd.height() <= a.height()
        else:
            ok = a.contains(wd.frameGeometry())
        return "収まっています" if ok else "収まっていません ★"

    def one(tag, model, mode, axes, steps, n, main_shot=False):
        w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, dict(settings))
        try:
            w.fit_before_show()
        except Exception:
            pass
        w.showMaximized()
        pump(12)
        w.e_model.setText(model)
        w.on_model_entered()
        if mode:
            w.mode_combo.setCurrentText(mode)
            w.on_model_entered()
        w.e_machine.setText("50014861")
        w.e_operator.setText("試験")
        w.e_temp.setText("20")
        pump()
        if main_shot:
            w.grab().save(str(out / "0通常の画面_測る前.png"))
            say(f"0通常の画面_測る前.png: 窓 {w.width()}x{w.height()}　画面の中に{inside(w)}")
        d = easy_mode.EasyModeDialog(w, Poller())
        d.show()
        pump()

        def snap(name):
            pump()
            d._refresh()
            pump()
            f = out / f"{tag}_{name}.png"
            d.grab().save(str(f))
            say(f"{f.name}: 窓 {d.width()}x{d.height()}　画面の中に{inside(d)}")
            # 中身の切れ（窓は収まっていても、箱の中で字が切れることがある）
            try:
                if d.lbl_plan.isVisible():
                    need, have = d.lbl_plan.heightForWidth(d.lbl_plan.width()), d.lbl_plan.height()
                    say(f"　左の枠: 必要な高さ {need}　実際の高さ {have}" + ("　★ 切れています" if need > have else ""))
                sb = d.right_scroll.verticalScrollBar()
                if d.right_scroll.isVisible() and sb.maximum() > 0:
                    say(f"　右の札: 縦に {sb.maximum()} はみ出しています（動かせば見えます） ★")
            except Exception as e:
                say(f"　（切れの点検はできませんでした: {e}）")

        def goto(sid):
            d.ctx["axes"] = list(axes)
            d.ctx["unit"] = "23"
            d.flow = "measure"
            d.history = [easy_flow.INDEX["home"]]
            d._enter(easy_flow.INDEX[sid])
            pump()

        for sid in steps:
            goto(sid)
            snap(sid)
            if sid == "fields" and hasattr(d, "_chip_clicked"):     # 帯の札を押した窓（案1）
                from PySide6 import QtCore

                def grab_box():
                    box = QtWidgets.QApplication.activeModalWidget()
                    if box is not None and box is not d:
                        f = out / f"{tag}_札を押した窓.png"
                        box.grab().save(str(f))
                        say(f"{f.name}: 窓 {box.width()}x{box.height()}　{box.windowTitle()}　ボタン {[b.text() for b in box.findChildren(QtWidgets.QPushButton)]}")
                        box.reject()
                QtCore.QTimer.singleShot(800, grab_box)
                d.history = [easy_flow.INDEX["home"], easy_flow.INDEX["cond_check"]]   # ふつうの流れ（測り方の頁を通ってきた）
                d._chip_clicked("条件", "会社の一覧から")
        goto("measuring")
        if w.seq is None:
            w.start()
        for _ in range(n):
            w.take_manual()
        try:
            w.better.tick()
        except Exception:
            pass
        snap("measuring")
        v = d.v_measure
        say(f"　測っている画面: 点 {v.graph.points}　{v.lbl_count.text()}　{v.lbl_dev.text()}")
        while w.seq is not None and not w.seq.done():
            w.take_manual()
        pump()
        d._pending_next = False
        d._after_measuring()
        snap("summary")
        say(f"　結果の画面: {d.v_summary.lbl_verdict.text()}　表のセル {len(d.v_summary.cells)}　赤 {sum(1 for _t, r in d.v_summary.cells if r)}")
        try:                                                     # ［原点を押す］（0°合わせ）を押したあとの画面
            if d.v_summary.b_zero.isVisible():
                d.v_summary.b_zero.click()
                snap("summary_origin")
                say(f"　原点を押したあと: {d.v_summary.b_zero.text()}　補正後={w.show_corrected}")
                d.v_summary.b_zero.click()                       # 保存の前に、補正前にもどす（保存の中身を変えない）
                pump()
        except Exception as e:
            say(f"　原点の写真は撮れませんでした: {e}")
        d._next()
        snap("save")
        if tag.startswith("2") and hasattr(w, "_on_kind_button"):  # 種類を選ぶと、終わりの頁に「この測定条件で登録する」の長いボタンが出る
            w._on_kind_button("セミ・モーター")
            pump()
        goto("finish")                                           # 終わりの頁（長いボタンが右へはみ出さないか）
        snap("finish")
        if main_shot:
            d.hide()
            pump()
            w.grab().save(str(out / "0通常の画面_測ったあと.png"))
            say(f"0通常の画面_測ったあと.png: 窓 {w.width()}x{w.height()}　画面の中に{inside(w)}")
        w.saved = True
        try:
            d._timer.stop()
        except Exception:
            pass
        d.hide()
        w.hide()
        d.deleteLater()
        w.deleteLater()
        pump()

    if kata:
        return kata_shots(kata, settings, out, say, pump, inside, Poller)
    if kind:
        return kind_shots(settings, out, say, pump, inside, Poller)
    if tilt_center:
        return tilt_center_shots(settings, out, say, pump, inside)
    if tilt_art:
        return tilt_art_shots(settings, out, say, pump, inside, Poller)
    if fix:
        return fix_shots(settings, out, say, pump, inside, Poller)
    if work_standard:
        return work_standard_shots(settings, out, say, pump, inside, Poller)
    if two_units:
        return two_units_shots(settings, out, say, pump, inside, Poller)
    if flows:
        from . import flow_shots
        return flow_shots.run(settings, out, say, pump, inside, Poller)
    if scenes:
        return scene_shots(settings, out, say, pump, inside, Poller)
    if normal:
        return normal_shots(settings, out, say, pump, inside)
    code = 0
    try:
        one("1分割", "RNA-250R", "", [("回転", "Z")], ["cond_check", "fields", "axis_on", "start1"], 23, main_shot=True)
        one("2再現性_登録なし", "ABC-999", "回転再現性", [("回転", "Z")], ["cond_check"], 30)
        one("3分割と再現_2軸", "RNA-250R", "回転分割+再現", [("回転", "Z"), ("傾斜", "X")], ["cond_check", "axis_on"], 120)
        say("おわり（最後まで写せました）")
    except Exception:
        say("★ 途中で止まりました:\n" + traceback.format_exc())
        code = 1
    return code


def kind_shots(settings, out, say, pump, inside, Poller):
    """測定の種類（モーター／駆動装置／フルクロ）の選び方を写す。種類別の表は一時フォルダの写しを使う（本当の表に書かない）。"""
    import shutil
    import tempfile
    from PySide6 import QtCore
    from . import easy_flow, easy_mode, nd287
    from . import gui as G
    from . import kind_runtime as KR
    tmp = Path(tempfile.mkdtemp())
    st = dict(settings)
    src = KR.resolve_path(settings)
    dst = tmp / src.name
    if src.exists():
        shutil.copy2(str(src), str(dst))
    st["kind_conditions_xlsx"] = str(dst)
    code = 0
    w = d = None
    try:
        w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        try:
            w.fit_before_show()
        except Exception:
            pass
        w.showMaximized()
        pump(12)
        model = "KIND-TEST-1"                               # 種類の登録が無い型式
        w.e_model.setText(model)
        w.on_model_entered()
        w.e_machine.setText("50099999")
        pump()

        def main_snap(name):
            pump()
            w.grab().save(str(out / f"種類_{name}.png"))
            box = w.kind_btn_box
            r = QtCore.QRect(box.mapTo(w, QtCore.QPoint(0, 0)), box.size()).adjusted(-260, -170, 260, 60)
            w.grab(r.intersected(w.rect())).save(str(out / f"種類_{name}_拡大.png"))
            cut = [b.text() for b in list(w._kind_btns.values()) + [w.b_kind_register]
                   if b.isVisible() and b.width() < b.fontMetrics().horizontalAdvance(b.text()) + 8]
            say(f"種類_{name}.png: 窓 {w.width()}x{w.height()}　画面の中に{inside(w)}　選んだ種類 {KR.label(w.chosen_kind()) or 'なし'}"
                f"　末尾 {w.suffix_sel.suffix() or 'なし'}" + (f"　★ 字が切れているボタン {cut}" if cut else ""))

        main_snap("1登録なし_機械なし")
        w._on_loop_read("セミ")                             # 機械の1815がセミ（練習なので読みだけ入れる）
        pump()
        main_snap("2登録なし_機械セミ")
        w._kind_btns["フル・スケール付き"].click()
        main_snap("3フルクロに選び直し")
        ok = w.register_kind_here(ask=False)
        main_snap("4登録した")
        say(f"　登録: {'できました' if ok else '★ できませんでした'}　{w.statusBar().currentMessage()}")
        d = easy_mode.EasyModeDialog(w, Poller())
        d.show()
        pump()
        w.e_model.setText("KIND-TEST-2")
        w.on_model_entered()
        w._on_loop_read("セミ")
        d.ctx["axes"] = [("回転", "Z")]
        d.flow = "measure"
        d.history = [easy_flow.INDEX["home"]]
        d._enter(easy_flow.INDEX["cond_check"])
        pump()
        d._refresh()
        pump()
        d.grab().save(str(out / "種類_5はじめて_登録なし.png"))
        say(f"種類_5はじめて_登録なし.png: 窓 {d.width()}x{d.height()}　画面の中に{inside(d)}　種類のボタン {len(d._kind_btns)}")
        try:
            vp, inner = d.right_scroll.viewport().height(), d.right_scroll.widget().minimumSizeHint().height()
            say(f"　右の札の余り: {vp - inner} px")
        except Exception:
            pass
        sb = d.right_scroll.verticalScrollBar()
        if sb.maximum() > 0:
            say(f"　右の札: 縦に {sb.maximum()} はみ出しています（動かせば見えます） ★")
        w.e_model.setText("RNA-250R")                       # 今までの登録（会社の一覧）はあるが、種類の登録は無い型式
        w.on_model_entered()
        d._enter(easy_flow.INDEX["cond_check"])
        pump()
        d._refresh()
        pump()
        d.grab().save(str(out / "種類_6はじめて_今までの登録あり.png"))
        say(f"種類_6はじめて_今までの登録あり.png: 窓 {d.width()}x{d.height()}　画面の中に{inside(d)}"
            f"　登録ボタン {'あり' if 'kind_register' in d._extra_widgets else '★なし'}")
        sb = d.right_scroll.verticalScrollBar()
        if sb.maximum() > 0:
            say(f"　右の札: 縦に {sb.maximum()} はみ出しています（動かせば見えます） ★")
        say("おわり（最後まで写せました）")
    except Exception:
        say("★ 途中で止まりました:\n" + traceback.format_exc())
        code = 1
    finally:
        for x in (d, w):
            try:
                if x is not None:
                    if x is d:
                        x._timer.stop()
                    else:
                        x.saved = True
                    x.hide()
                    x.deleteLater()
            except Exception:
                pass
        pump()
        shutil.rmtree(str(tmp), ignore_errors=True)
    return code


def kata_shots(query, settings, out, say, pump, inside, Poller):
    """伝票番号が無いとき（修理品など）の「型式でさがす」を、本物の製品データ（共有。読むだけ）で写す（2026-12-05）。
    起動: `nd287_bunkatsu.exe --self-shots <出すフォルダ> --kata RTV-231`。索引は練習の場所に作る（初回は数分）。"""
    import time
    from PySide6 import QtWidgets
    from . import easy_flow, easy_mode, nd287, product_search as PS
    from . import gui as G
    from .product_pick_ui import ProductPickDialog
    code = 0
    try:
        say(f"製品データの場所: {settings.get('param_product_dir')}")
        # ---- かんたん作成の「型式で探す」→ 一覧
        w = G.ParamWizardDialog(None, settings)
        w.show()
        pump()
        dlg = ProductPickDialog(w, **w.product_pick_args(query), auto=False)
        dlg.sync = True
        dlg.show()
        pump()
        t0 = time.time()
        dlg.start()
        pump()
        say(f"型式『{query}』: {time.time() - t0:.1f} 秒　{dlg.lbl.text()}")
        for i, g in enumerate(dlg.groups[:40]):
            say(f"　{i + 1:2d}. " + "／".join(PS.card_lines(g)) + f"　（伝票 {len(g.get('seibans') or [])}件）")
        dlg.grab().save(str(out / "4型式_一覧.png"))
        say(f"4型式_一覧.png: 窓 {dlg.width()}x{dlg.height()}　画面の中に{inside(dlg)}")
        hb = dlg.tbl.horizontalScrollBar()
        if hb.maximum() > 0:
            say(f"　一覧: 横に {hb.maximum()} はみ出しています（動かせば見えます） ★")
        pick = next((i for i, g in enumerate(dlg.groups) if g.get("fanuc", True)), None)
        if pick is not None:
            dlg.tbl.selectRow(pick)
            pump()
            dlg.grab().save(str(out / "4型式_一覧_選んだ.png"))
            dlg._use()
            w.use_product_group(dlg.chosen, register=dlg.make_standard)
            pump(12)
            w.grab().save(str(out / "4型式_かんたん作成に入った.png"))
            say(f"4型式_かんたん作成に入った.png: 伝票欄 {w.e_seiban.text()}　選んだ製品 "
                + "・".join(f"{f['kind']} {f['meta'].get('model')} {f['meta'].get('capacity')}" for f in w._selected_files())
                + f"　使える号機 {[str(c.unit) for c, _a in w._cand]}")
            # 2回目: 伝票番号の欄に型式を入れるだけで、標準が入る（一覧は開かない）
            w2 = G.ParamWizardDialog(None, settings)
            w2.show()
            pump()
            w2.e_seiban.setText(query)
            w2.search()
            pump(12)
            w2.grab().save(str(out / "6標準_かんたん作成.png"))
            say(f"6標準_かんたん作成.png: {w2.lbl_found.text()[:80]}　伝票欄 {w2.e_seiban.text()}")
            w2.hide(); w2.deleteLater()
        dlg.hide(); w.hide()
        dlg.deleteLater(); w.deleteLater()
        pump()
        # ---- はじめてモードの「機械に入れる」→ 型式でさがす → 札 → 号機の一覧
        mw = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, dict(settings))
        try:
            mw.fit_before_show()
        except Exception:
            pass
        mw.showMaximized()
        pump(12)
        d = easy_mode.EasyModeDialog(mw, Poller())
        d.show()
        pump()
        d.flow = "measure"
        d.history = [easy_flow.INDEX["home"]]
        d._enter(easy_flow.INDEX["machine_in"])
        pump(12)
        p = d._wiz
        if p is None or type(p).__name__ != "MachineInPanel":
            say(f"★ はじめてモードの機械に入れる画面が開きませんでした（{type(p).__name__}）")
            return 1
        p.sync = True
        if getattr(p, "page", "") == "how":                         # 12-14: 何で回すかが先。答えのまま次の頁（伝票番号）へ
            p._main()
        p.e_kata.setText(query)
        p._kata_search()
        pump(12)

        def snap(name):
            pump()
            f = out / f"5はじめて_{name}.png"
            d.grab().save(str(f))
            say(f"{f.name}: 窓 {d.width()}x{d.height()}　画面の中に{inside(d)}")
            sb = p.right_scroll.verticalScrollBar()
            if sb.maximum() > 0:
                say(f"　右の札: 縦に {sb.maximum()} 動かせます（札が多いためです。動かせば見えます）")
        snap("型式でさがした")
        cards = [b for b in p.findChildren(QtWidgets.QPushButton) if b.objectName().startswith("kata") and b.isEnabled()]
        if cards:
            cards[0].click()
            pump(12)
            snap("札を選んだ")
            say(f"　選んだ: 伝票 {p.seiban}　製品 {[(x['kind'], x['cap'], x['voltage']) for x in p.products]}　合う号機 {p.cand.get('units')}")
            p._main()
            pump(12)
            snap("号機の一覧")
            p._prev()                                   # 伝票番号の画面へもどって、型式を入れるだけ（標準が入る）
            pump()
            if getattr(p, "page", "") == "how":                         # 12-14: 何で回すかが先。答えのまま次の頁（伝票番号）へ
                p._main()
            p.e_seiban.setText(query)
            p._search()
            pump(12)
            snap("標準から入った")
            say(f"　標準: 一覧 {'なし' if p.kata_res is None else 'あり'}　伝票 {p.seiban}　{p.lbl_msg.text()}")
        d._close_wizard() if hasattr(d, "_close_wizard") else None
        d.hide(); mw.hide()
        mw.saved = True
        pump()
        say("おわり（最後まで写せました）")
    except Exception:
        import traceback
        say("★ 途中で止まりました:\n" + traceback.format_exc())
        code = 1
    return code


def tilt_center_shots(settings, out, say, pump, inside):
    """センタハイト用の窓（±90°へ送る・起動のしかた・控えの案内）を、入れたアプリの本物の画面で写す。
    起動: `nd287_bunkatsu.exe --self-shots <出すフォルダ> --tilt-center`。練習の場所で動く（本番を書かない・機械につながない・試験用の偽の結果）。"""
    from PySide6 import QtWidgets
    from . import tilt_center_ui as U

    def fake(lo=-180.0, hi=180.0, step=6.0, ccw_shift=8.0):
        """試験用の結果: 90°付近で約 -4"（CW）、-90°付近で約 -14"、CCW は +9" ぐらい。実物ではない。"""
        t, n = [], lo
        while n <= hi + 1e-9:
            t.append(n)
            n += step
        def dev(a):
            return (-1.0 - 3.0 * max(0.0, a) / 90.0 - 13.0 * max(0.0, -a) / 90.0) / 3600.0
        cw = (list(t), [a + dev(a) for a in t])
        ccw = (list(reversed(t)), [a + dev(a) + ccw_shift / 3600.0 for a in reversed(t)])
        return {"wheel_cw": cw, "wheel_ccw": ccw, "worm_cw": ([], []), "worm_ccw": ([], [])}

    code = 0
    app = QtWidgets.QApplication.instance()
    st = dict(settings)

    def shot(name, d, note=""):
        d.show()
        pump()
        d.grab().save(str(out / f"{name}.png"))
        say(f"{name}.png: {d.width()}x{d.height()} {inside(d)} {note}")
        d.close()
        d.deleteLater()
        pump()

    try:
        def dlg(data, axis="A"):
            return U.TiltCenterDialog(None, data=data, axis=axis, settings=st)

        def at(n, checked=False, data=None):
            d = dlg(data or fake())
            if checked:
                for x in [d.x_zero] + d.checks:
                    x.setChecked(True)
            d.go_page(n)
            return d

        shot("センタ1_段1_結果なし", dlg(None, ""))
        shot("センタ2_段1_軸が空", dlg(fake(), ""), "軸を選ぶまで次へ進めない")
        shot("センタ3_段1_結果と軸", dlg(fake()))
        shot("センタ4_段1_範囲の外_赤字", dlg(fake(-90.0, 180.0)), "-100°が測定範囲の外")
        d = dlg(fake())
        d.b_more.setChecked(True)
        shot("センタ5_段1_くわしく", d)
        shot("センタ6_段2_0°", at(1))
        shot("センタ7_段3_つないで送る", at(2))
        shot("センタ8_段4_制御装置の前", at(3))
        for name, k, msg in (("センタ9_段5_0°を出す", 0, "つながりました。控えを取りました。押せます"),
                             ("センタ10_段5_＋90°へ", 1, "［0°を出す］止まりました。測ってから、次のボタンを押してください。")):
            d = at(4, True)
            d.runner, d._next = object(), k          # 写すためだけ（機械にはつながない・押さない）
            d._update_buttons()
            d.lbl_run.setText(msg)
            shot(name, d)
        say("おわり（最後まで写せました）")
    except Exception as e:                      # noqa: BLE001 - 途中で止まった理由を残す
        import traceback
        say("止まりました: " + "".join(traceback.format_exception_only(type(e), e)).strip())
        say(traceback.format_exc())
        code = 1
    return code


def tilt_art_shots(settings, out, say, pump, inside, Poller):
    """傾斜と回転の絵（2026-12-08）を、入れたアプリの本物の画面で写す。
    起動: `nd287_bunkatsu.exe --self-shots <出すフォルダ> --tilt-art`。練習の場所で動く（本番を書かない・機械につながない）。"""
    from PySide6 import QtCore, QtGui, QtSvg, QtWidgets
    from . import axis_gate, easy_art, easy_flow, easy_mode, nd287
    from . import gui as G
    code = 0
    app = QtWidgets.QApplication.instance()
    dpr = app.primaryScreen().devicePixelRatio()

    def art(name, svg, w):
        r = QtSvg.QSvgRenderer(QtCore.QByteArray(svg.encode("utf-8")))
        sz = r.defaultSize()
        h = int(w * sz.height() / sz.width())
        img = QtGui.QImage(int(w * dpr), int(h * dpr), QtGui.QImage.Format_ARGB32)
        img.fill(QtGui.QColor("#EEF1F4"))
        p = QtGui.QPainter(img)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        r.render(p, QtCore.QRectF(0, 0, w * dpr, h * dpr))
        p.end()
        img.save(str(out / f"{name}.png"))
        say(f"{name}.png: 絵 {w}x{h}")

    try:
        # ---- 絵そのもの（画面に出る大きさ）
        art("絵_回転か傾斜か_回転", easy_art.choice_tilt(False), 200)
        art("絵_回転か傾斜か_傾斜", easy_art.choice_tilt(True), 200)
        art("絵_見つかった製品_2軸", easy_art.kinds([("傾斜", "X軸"), ("回転", "Y軸")]), 520)
        art("絵_2軸_傾斜を測る", easy_art.two_axis_which(True, "X", "Y"), 520)
        art("絵_2軸_回転を測る", easy_art.two_axis_which(False, "X", "Y"), 520)

        # ---- 通常の画面: 測り方の一覧の絵・2軸の赤い帯の絵
        for mode in ("傾斜分割", "回転分割"):
            w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, dict(settings))
            try:
                w.fit_before_show()
            except Exception:
                pass
            w.showMaximized()
            pump(12)
            w.e_model.setText("TWA-160")
            w.on_model_entered()
            w.mode_combo.setCurrentText(mode)
            w.on_model_entered()
            pump()
            if not w.is_two_axis():                    # 登録も標準も無いとき: 伝票番号で見つかった製品が傾斜と回転の2つだった、と同じにする
                say(f"　{mode}: 登録にも型式の標準にも2軸の情報がありませんでした → 製品を傾斜と回転の2つとして扱います")
                w.note_two_axis("TWA-160", ["傾斜", "回転"])
                pump()
            f = out / f"通常_{mode}.png"
            w.grab().save(str(f))
            say(f"{f.name}: 窓 {w.width()}x{w.height()}　画面の中に{inside(w)}　2軸の帯 {'出ています' if w.axis_box.isVisible() else '出ていません ★'}"
                f"　絵 {w.axis_pic.width()}x{w.axis_pic.height()}")
            if mode == "傾斜分割":
                w.mode_combo.showPopup()
                pump()
                view = w.mode_combo.view()
                top = view.window()
                top.grab().save(str(out / "通常_測り方の一覧.png"))
                say(f"通常_測り方の一覧.png: 一覧 {top.width()}x{top.height()}　絵の大きさ {w.mode_combo.iconSize().width()}x{w.mode_combo.iconSize().height()}")
                w.mode_combo.hidePopup()
                pump()

            # ---- はじめてモード: 軸取り外しの手順（2軸）
            d = easy_mode.EasyModeDialog(w, Poller())
            d.show()
            pump()
            for sid in ("axis_on", "axis_off"):
                d.ctx["axes"] = [("回転", "Y"), ("傾斜", "X")]
                d.ctx["unit"] = "29"
                d.flow = "measure"
                d.history = [easy_flow.INDEX["home"]]
                d._enter(easy_flow.INDEX[sid])
                pump()
                d._refresh()
                pump()
                f = out / f"はじめて_{mode}_{sid}.png"
                d.grab().save(str(f))
                say(f"{f.name}: 窓 {d.width()}x{d.height()}　画面の中に{inside(d)}")
            try:
                d._timer.stop()
            except Exception:
                pass

            # ---- 測る前の確かめの窓（2軸、測らない軸が有効のまま）
            g = {"state": axis_gate.LEFT_ON, "left": ["Y" if mode == "傾斜分割" else "X"], "enabled": ["X", "Y"]}
            for big in (False, True):
                which = (mode == "傾斜分割", "X", "Y") if big else (mode == "傾斜分割", "", "")
                dlg = axis_gate.AxisGateDialog(w, g, None, big=big, which=which)
                dlg.show()
                pump()
                f = out / f"確かめの窓_{mode}_{'はじめて' if big else '通常'}.png"
                dlg.grab().save(str(f))
                say(f"{f.name}: 窓 {dlg.width()}x{dlg.height()}　画面の中に{inside(dlg)}")
                dlg.reject()
                dlg.deleteLater()
            d.hide()
            w.saved = True
            w.hide()
            d.deleteLater()
            w.deleteLater()
            pump()

        # ---- 機械に入れる: 回転か傾斜かの選び（ボタン）
        box = QtWidgets.QWidget()
        lay = QtWidgets.QHBoxLayout(box)
        for val, text in ((False, "回転として作る"), (True, "傾斜として作る")):
            b = easy_mode.ChoiceButton(text, easy_art.choice_tilt(val), compact=True)
            b.setChecked(not val)
            lay.addWidget(b)
        box.resize(640, 90)
        box.show()
        pump()
        box.grab().save(str(out / "機械に入れる_回転か傾斜か.png"))
        say(f"機械に入れる_回転か傾斜か.png: {box.width()}x{box.height()}")
        box.hide()
        say("おわり（最後まで写せました）")
    except Exception:
        say("★ 途中で止まりました:\n" + traceback.format_exc())
        code = 1
    return code


def normal_shots(settings, out, say, pump, inside):
    """通常画面（はじめてモードでない方）の場面を写す（2026-12-12「通常画面も全パターンで整える」）。
    起動: `nd287_bunkatsu.exe --self-shots <出すフォルダ> --normal`。種類別の表・保存先は一時フォルダ（本番を書かない・機械につながない）。"""
    import copy
    import os
    import shutil
    import tempfile
    from unittest import mock
    from PySide6 import QtWidgets
    from . import kind_conditions as K
    from . import nd287
    from . import gui as G
    tmp = Path(tempfile.mkdtemp())
    x = tmp / K.FILE_NAME
    # 登録の表: 本物（この PC の測定条件_種類別.xlsx。クラウドでは環境変数 ND287_SHOT_TABLE）の写しに、写真用の型式の行だけ足す。
    # 写真の TWA-200 は本物の登録のまま（試験用の登録で「違います」の札を作らない。2026-12-12 写真の見直し D2）。
    from . import kind_runtime as KR
    demo = [{"型式": "REG-1", "測定の種類": "セミ・モーター", "ホイール刻み": 10},                  # ウォームは空欄（✓の点検の確かめ）
            {"型式": "REG-1", "測定の種類": "セミ・モーター", "ホイール刻み": 5, K.VARIANT: "客先指定"},
            {"型式": "REG-1", "測定の種類": "フル・スケール付き", "ホイール刻み": 5}]
    base = Path(os.environ.get("ND287_SHOT_TABLE") or str(KR.resolve_path(settings)))
    if base.is_file():
        import openpyxl
        shutil.copy2(str(base), str(x))
        wb = openpyxl.load_workbook(str(x))
        ws = wb[K.SHEET_ROTARY]
        cols = [c.value for c in ws[1]]
        for r in demo:
            ws.append([r.get(c, "") for c in cols])
        wb.save(str(x))
    else:
        K.build_template(x, demo + [{"型式": "TWA-200", "測定の種類": "セミ・モーター", "ホイール刻み": 12,
                                     "ウォーム刻み": 0.6, "ウォーム範囲": 12, "ウォーム開始": 0},
                                    {"型式": "TWA-200", "測定の種類": "セミ・駆動装置", "ホイール刻み": 12,
                                     "ウォーム刻み": 0.6, "ウォーム範囲": 12, "ウォーム開始": 0}])
    # 保存先: 試験の一時フォルダ（長い乱数の名前）を帯に写さない。短い名前の専用フォルダ（終わったら消す）
    save_dir = Path.home() / "ND287_写真用の保存先"
    st = copy.deepcopy(dict(settings))
    st.update(focas_auto_find=False, save_root=str(save_dir), bs_save_root="", webapp_sync_enabled=False,
              kind_conditions_xlsx=str(x), last_kinds={},
              user_rotary_csv=str(tmp / "r.csv"), user_tilt_csv=str(tmp / "t.csv"),
              user_rotary_repeat_csv=str(tmp / "rr.csv"), user_tilt_repeat_csv=str(tmp / "tr.csv"))
    code = 0
    w = None
    cur = {"tag": ""}
    orig_exec = QtWidgets.QDialog.exec

    def shot_dialog(dlg):
        dlg.show()
        pump()
        dlg.grab().save(str(out / f"通常_{cur['tag']}.png"))
        say(f"通常_{cur['tag']}.png: 窓 {dlg.width()}x{dlg.height()}　画面の中に{inside(dlg)}")
        dlg.close()
        return 0

    def snap(name):
        pump()
        try:                                     # 帯と点検は時計で出し直すので、写す前に今の状態で出し直す
            w._refresh_flow()
            w.better.tick()
        except Exception:
            pass
        pump()
        w.grab().save(str(out / f"通常_{name}.png"))
        note = w.lbl_note.text() if not w.band_note.isHidden() else "（知らせなし）"
        btns = [b.text() for b in w._note_btns if not b.isHidden()] if not w.band_note.isHidden() else []
        say(f"通常_{name}.png: 窓 {w.width()}x{w.height()}　画面の中に{inside(w)}　知らせ「{note}」 {btns}")
        # 言っていることが同じかを見るための字（写真の矛盾 原因4）: 上の帯・下の帯・保存する名前・点検の札
        try:
            pre = getattr(getattr(w, "better", None), "pre", None)
            rows = [x.text() for x in pre.panel.findChildren(QtWidgets.QLabel)] if pre is not None and not pre.panel.isHidden() else []
        except Exception:
            rows = []
        if w.axis_box.isVisibleTo(w):
            say(f"　2軸の帯「{w.lbl_axis_caution.text()}」「{w.lbl_axis_state.text()}」")
        say(f"　上の帯「{w.lbl_flow.text()}」　下の帯「{w.statusBar().currentMessage()}」　{w.lbl_save_name.text()}")
        say(f"　種類 {w.chosen_kind() or '未選択'}　点検 {[r for r in rows if r][:6]}")

    def measure_and_save():
        w.e_machine.setText("2612345")
        w.e_operator.setText("写真")
        w.e_temp.setText("20")
        w._suffix_confirmed = True
        with mock.patch.object(QtWidgets.QMessageBox, "question", lambda *a, **k: QtWidgets.QMessageBox.Yes), \
                mock.patch.object(QtWidgets.QMessageBox, "information", lambda *a, **k: QtWidgets.QMessageBox.Ok):
            w.start()
            n = 0
            while w.seq is not None and not w.seq.done() and n < 2000:
                w.take_manual()
                n += 1
            w.save()

    # 写している間に出る確かめの窓（型式マスタが見つかりません 等）で止まらない。出た窓は 結果.txt に書く（窓を作る前に差し替える）
    mb = QtWidgets.QMessageBox
    orig_mb = {n: getattr(mb, n) for n in ("warning", "information", "critical", "question")}

    def _mb(name):
        def f(*a, **k):
            say(f"　（出た窓: {name}「{a[1] if len(a) > 1 else ''}」）")
            return mb.Yes if name == "question" else mb.Ok
        return f
    for n in orig_mb:
        setattr(mb, n, staticmethod(_mb(n)))
    try:
        w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        try:
            w.fit_before_show()
        except Exception:
            pass
        w.showMaximized()
        pump(12)
        QtWidgets.QDialog.exec = lambda self: shot_dialog(self)       # 窓が開いても止まらない（写して閉じる）
        w.e_model.setText("NOREG-1"); w.on_model_entered()
        snap("1登録なし")
        w.e_model.setText("REG-1"); w.on_model_entered()
        snap("2種類ごとに登録あり")
        w._note_btns[0].click()                                 # モーターで測る
        snap("3種類を選んだ")
        w.e_wheel.setValue(2.5)
        snap("4手で変えた")
        if w._note_btns[0].text() == "登録の値に戻す":
            w._note_btns[0].click()
        try:
            w._on_variant("客先指定")
            snap("5条件の名前を選んだ")
            w._on_variant("")
        except Exception:
            say("★ 条件の名前を選べません:\n" + traceback.format_exc())
        w.e_model.setText("TWA-200"); w._on_model_typed()
        snap("5bTWA-200種類を選ぶ前")
        w._on_kind_button("セミ・モーター")
        snap("5b2TWA-200モーター")
        w._on_kind_button("セミ・駆動装置")
        snap("5cTWA-200駆動装置")
        w.e_model.setText("NOREG-2"); w._on_model_typed()
        w._on_kind_button("フル・スケール付き")
        w.e_wheel.setValue(30)
        measure_and_save()
        snap("6フルクロ保存のあと")
        w._note_btns[0].click()                                 # セミクロを測る
        measure_and_save()
        snap("7セミクロ保存のあと")
        for tag, fn in (("8測定条件の種類別登録", lambda: w.show_kind_conditions("REG-1")),
                        ("9機番の末尾", lambda: w._open_suffix_dialog(True))):
            cur["tag"] = tag
            try:
                fn()
            except Exception:
                say(f"★ {tag} を開けません:\n" + traceback.format_exc())
        QtWidgets.QDialog.exec = orig_exec
        d = G.ParamWizardDialog(w, w.settings, normal=True)
        d.show()
        pump()
        d.grab().save(str(out / "通常_10かんたん作成_はじめ.png"))
        say(f"通常_10かんたん作成_はじめ.png: 窓 {d.width()}x{d.height()}　画面の中に{inside(d)}"
            f"　種類のボタン {len(getattr(d, '_wkind_btns', {}))}")
        try:
            d._on_wkind("セミ・駆動装置")
            d._apply_mode()
            pump()
            from PySide6 import QtWidgets as _QW
            p = d.box_use.parentWidget()
            while p is not None and not isinstance(p, _QW.QScrollArea):
                p = p.parentWidget()
            if p is not None:
                p.ensureWidgetVisible(d.box_use)
            pump()
            d.grab().save(str(out / "通常_11かんたん作成_駆動装置.png"))
            say(f"通常_11かんたん作成_駆動装置.png: 駆動装置なら号機へ進まない={not d.b_go_driver.isHidden() or 'ボタンは製品を選んだあと'}")
        except Exception:
            say("★ 駆動装置の場面:\n" + traceback.format_exc())
        d.close()
        say("おわり（最後まで写せました）")
    except Exception:
        say("★ 途中で止まりました:\n" + traceback.format_exc())
        code = 1
    finally:
        QtWidgets.QDialog.exec = orig_exec
        for n, f in orig_mb.items():
            setattr(mb, n, f)
        try:
            if w is not None:
                w.saved = True
                w.hide()
                w.deleteLater()
        except Exception:
            pass
        pump()
        shutil.rmtree(str(tmp), ignore_errors=True)
    return code


def fix_shots(settings, out, say, pump, inside, Poller, seiban="50015213"):
    """画面写真の矛盾の直しを写す（2026-12-12）。種類別の表は一時フォルダの写し（本当の表に書かない）。機械にはつながない。
    伝票番号は共有の製品データを読むだけ。"""
    import shutil
    import tempfile
    from PySide6 import QtCore, QtWidgets
    from . import easy_flow, easy_mode, nd287
    from . import gui as G
    from . import kind_runtime as KR
    tmp = Path(tempfile.mkdtemp())
    st = dict(settings)
    src = KR.resolve_path(settings)
    if src.exists():
        shutil.copy2(str(src), str(tmp / src.name))
        st["kind_conditions_xlsx"] = str(tmp / src.name)
    code = 0
    w = d = None
    n = [0]

    def snap(wd, name, note=""):
        pump()
        n[0] += 1
        f = out / f"直_{n[0]:02d}_{name}.png"
        wd.grab().save(str(f))
        say(f"{f.name}: 窓 {wd.width()}x{wd.height()}　画面の中に{inside(wd)}" + (f"　{note}" if note else ""))

    try:
        w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, st)
        try:
            w.fit_before_show()
        except Exception:
            pass
        w.showMaximized()
        pump(12)
        w.e_model.setText("TWA-200")                     # 前回の製品が残っている状態
        w.on_model_entered()
        w.mode_combo.setCurrentText("回転分割")
        pump()
        d = easy_mode.EasyModeDialog(w, Poller())
        d.show()
        pump()
        d._start_flow("measure")
        pump()
        d._refresh()
        snap(d, "測り始め_帯は前回の製品を今回と言わない")
        d.history = [easy_flow.INDEX["home"]]
        d._enter(easy_flow.INDEX["cond_check"])
        pump()
        d._refresh()
        snap(d, "TWA-200回転_測り方_種類は回転だけ", f"種類のボタン {len(getattr(d, '_kind_btns', {}) or {})}")
        w.e_model.setText("RTV-324,AA")                  # 登録の無い型式
        w.on_model_entered()
        d._enter(easy_flow.INDEX["cond_check"])
        pump()
        d._refresh()
        snap(d, "登録なし_前の製品の値を出さない")
        d._go_home(force=True)
        pump()
        # 伝票番号から（共有の製品データを読むだけ）
        w.e_model.setText("TWA-200")
        w.on_model_entered()
        d._start_flow("measure")
        d.history = [easy_flow.INDEX["home"]]
        d._enter(easy_flow.INDEX["cond_check"])
        pump()
        d._enter(easy_flow.INDEX["machine_in"])
        pump(20)
        p = getattr(d, "_wiz", None)
        if p is not None and type(p).__name__ == "MachineInPanel":
            if getattr(p, "page", "") == "how":                         # 12-14: 何で回すかが先。答えのまま次の頁（伝票番号）へ
                p._main()
            p.e_seiban.setText(seiban)
            p._search()
            pump(20)
            snap(d, "製品の頁_回転は聞き直さない_測る中身", f"次へ {'押せる' if p.b_main.isEnabled() else '押せない（種類を選ぶまで）'}")
            try:
                p._cond_pick_kind("セミ・モーター")
            except Exception:
                pass
            pump(10)
            snap(d, "製品の頁_モーターを選んだ", f"次へ {'押せる' if p.b_main.isEnabled() else '押せない'}")
            try:
                p.unit = "29"
                p._go("unit")
            except Exception as e:
                say(f"　号機の頁へ進めませんでした: {e}")
            pump(20)
            lw = p.findChildren(QtWidgets.QListWidget)
            cur = [x.currentItem().text() for x in lw if x.isVisible() and x.currentItem() is not None]
            snap(d, "号機の一覧_前回の号機の行が見える", f"選んでいる行 {cur or 'なし'}")
            try:
                p._cond_pick_kind("セミ・駆動装置")
                p._go("order")
                pump(10)
                p._main()
            except Exception as e:
                say(f"　駆動装置の頁へ進めませんでした: {e}")
            pump(20)
            snap(d, "駆動装置_号機を使わない")
        else:
            say("★ 機械に入れる画面が開きませんでした")
        # カスタマイズの窓（中身は TWA-200 回転の登録で）
        from .easy_machine_in_ui import ProgCustomizeDialog
        cd = ProgCustomizeDialog(None, False, {"wheel": 12.0, "worm": 0.6, "range": 12.0, "start": 0.0},
                                 {"wheel_pitch": 12.0, "worm_pitch": 0.6, "worm_range": 12.0, "worm_start": 0.0},
                                 {"fanuc_preswing": 10.0, "fanuc_swing_dwell_sec": 1.0, "fanuc_dwell_sec": 1.0, "fanuc_reset_swing": 10.0},
                                 True, True)
        cd.show()
        pump()
        cd._cond_sp["wheel"].setValue(6.0)
        snap(cd, "プログラムを送る頁のカスタマイズ_登録と違う所が出る")
        cd.hide()
        say("おわり（最後まで写せました）")
    except Exception:
        say("★ 途中で止まりました:\n" + traceback.format_exc())
        code = 1
    finally:
        for x in (d, w):
            try:
                if x is not None:
                    if x is d:
                        x._timer.stop()
                    else:
                        x.saved = True
                    x.hide()
                    x.deleteLater()
            except Exception:
                pass
        pump()
        shutil.rmtree(str(tmp), ignore_errors=True)
    return code


def scene_shots(settings, out, say, pump, inside, Poller):
    """はじめてモードの場面 0〜7・登録なし・データなし・駆動装置・フル→セミ・カスタマイズを写す（2026-12-13）。
    伝票番号・型式は共有の製品データを読むだけ。種類別の表は一時フォルダの写し。機械にはつながない（にせ物の様子）。"""
    import shutil
    import tempfile
    import time
    from PySide6 import QtWidgets
    from . import easy_flow, easy_mode, nd287
    from . import gui as G
    from . import kind_runtime as KR
    tmp = Path(tempfile.mkdtemp())
    st = dict(settings)
    src = KR.resolve_path(settings)
    if src.exists():
        shutil.copy2(str(src), str(tmp / src.name))
        st["kind_conditions_xlsx"] = str(tmp / src.name)
    code = 0
    I = easy_flow.INDEX

    seen = {}

    def snap(wd, name, note=""):
        pump(6)
        f = out / f"{name}.png"
        wd.grab().save(str(f))
        say(f"{f.name}: 窓 {wd.width()}x{wd.height()}　画面の中に{inside(wd)}" + (f"　{note}" if note else ""))
        import hashlib
        h = hashlib.sha1(f.read_bytes()).hexdigest()
        if h in seen:                       # 前の写真と1文字も違わない: 見せたい所が写っていない（写真の見直し D1）
            say(f"　★ {seen[h]} と同じ写真です")
            nonlocal code
            code = 1
        seen[h] = f.name

    def fresh(model="", mode="回転分割"):
        w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, dict(st))
        try:
            w.fit_before_show()
        except Exception:
            pass
        w.showMaximized()
        pump(12)
        w.mode_combo.setCurrentText(mode)
        if model:
            w.e_model.setText(model)
            w.on_model_entered()
        pump()
        d = easy_mode.EasyModeDialog(w, Poller())
        d.show()
        pump()
        return w, d

    def close(w, d):
        for x in (d, w):
            try:
                if x is d:
                    x._timer.stop()
                else:
                    x.saved = True
                x.hide()
                x.deleteLater()
            except Exception:
                pass
        pump()

    def enter(d, sid):
        d.history = [I["home"]]
        d._enter(I[sid])
        pump(10)
        d._refresh()
        pump()

    def panel(d):
        enter(d, "machine_in")
        p = getattr(d, "_wiz", None)
        if p is None or type(p).__name__ != "MachineInPanel":
            raise RuntimeError("機械に入れる画面が開きません")
        return p

    def seiban(p, no):
        if getattr(p, "page", "") == "how":                         # 12-14: 何で回すかが先。答えのまま次の頁（伝票番号）へ
            p._main()
        p.e_seiban.setText(no)
        p._search()
        pump(20)

    def kata(p, q, wait=900):
        p._render()
        pump()
        if getattr(p, "page", "") == "how":                         # 12-14: 何で回すかが先。答えのまま次の頁（伝票番号）へ
            p._main()
        p.e_kata.setText(q)
        p._kata_search()
        t0 = time.time()
        while getattr(p, "_kata_busy", False) and time.time() - t0 < wait:
            pump(4)
        pump(10)
        return not getattr(p, "_kata_busy", False)

    def scroll_to(d, bottom):
        pump(20)                            # 押したあとの「見える所へ動かす」タイマー（〜400ms）が終わってから
        for _ in range(4):
            for sc in [d.right_scroll] + d.findChildren(QtWidgets.QScrollArea):
                try:
                    if sc.isVisible():
                        sb = sc.verticalScrollBar()
                        sb.setValue(sb.maximum() if bottom else 0)
                except Exception:
                    pass
            pump(6)

    def scroll_top(d):
        """右の札を一番上へ（製品の頁は、伝票を入れると下の札まで自動で動くので、上の写真は上へ戻してから）。"""
        scroll_to(d, False)

    def scroll_bottom(d):
        """右の札を一番下まで動かす。機械に入れる画面は、自分の中の札（入れ子の QScrollArea）も動かす。"""
        pump(20)                            # 押したあとの「見える所へ動かす」タイマー（〜400ms）が終わってから
        moved = []
        for _ in range(4):
            for sc in [d.right_scroll] + d.findChildren(QtWidgets.QScrollArea):
                try:
                    if sc.isVisible():
                        sb = sc.verticalScrollBar()
                        sb.setValue(sb.maximum())
                except Exception:
                    pass
            pump(6)
        for sc in [d.right_scroll] + d.findChildren(QtWidgets.QScrollArea):
            try:
                if sc.isVisible() and sc.verticalScrollBar().maximum() > 0:
                    moved.append(f"{sc.verticalScrollBar().value()}/{sc.verticalScrollBar().maximum()}")
            except Exception:
                pass
        say("　下まで動かした: " + ("、".join(moved) if moved else "動かせる箇所がありません"))

    def scene(name, fn):
        w = d = None
        try:
            w, d = fn()
        except Exception:
            say(f"★ {name} が途中で止まりました:\n" + traceback.format_exc())
            return False
        finally:
            if w is not None:
                close(w, d)
        return True

    def s0():
        w, d = fresh()
        snap(d, "0-01_ホーム")
        d._start_flow("measure")
        pump()
        snap(d, "0-02_用意するもの")
        enter(d, "choose")
        snap(d, "0-03_どうやって準備するか")
        return w, d

    def s1():
        w, d = fresh("TWA-200", "傾斜分割")
        d._start_flow("measure")
        enter(d, "cond_check")
        snap(d, "1-01_型式が先_TWA-200傾斜_測り方を確かめる")
        p = panel(d)
        seiban(p, "50015213")
        scroll_top(d)
        snap(d, "1-02_製品の頁_傾斜は聞き直さない", f"測る方 {p.measure_tilt}")
        p._cond_pick_kind("セミ・モーター")
        pump(10)
        scroll_bottom(d)
        snap(d, "1-03_製品の頁_下の方_測る中身は傾斜")
        if p.b_main.isEnabled():
            p._main()
            pump(20)
        if getattr(p, "page", "") == "how":                      # 製品のあと「何で回しますか」（案5）→ 社内の号機
            snap(d, "1-03b_何で回しますか")
            p._how_choose("unit")
            pump(20)
        snap(d, "1-04_号機の一覧")
        scroll_bottom(d)
        snap(d, "1-04b_号機の一覧_下の方")
        return w, d

    def s1b():
        w, d = fresh("TWA-200", "回転分割")
        d._start_flow("measure")
        enter(d, "cond_check")
        p = panel(d)
        seiban(p, "50015213")
        p._cond_pick_kind("セミ・駆動装置")
        pump(10)
        snap(d, "1-05_回転_駆動装置を選ぶ")
        if p.b_main.isEnabled():
            p._main()
            pump(20)
        snap(d, "1-06_駆動装置_号機を使わない頁")
        return w, d

    def s2():
        w, d = fresh()
        d._start_flow("measure")
        p = panel(d)
        snap(d, "2-01_型式なしで始める_伝票番号の頁")
        seiban(p, "50014623")
        snap(d, "2-02_伝票が先_RTT-450WA")
        if p.two_axis():
            p._measure_pick(True)
            pump(10)
        snap(d, "2-03_傾斜を測る")
        kinds = [b for b in p.findChildren(QtWidgets.QPushButton) if b.isVisible() and "モーター" in b.text()]
        if kinds:
            kinds[0].click()
            pump(10)
        if p.b_main.isEnabled():
            p._main()
            pump(20)
        if getattr(p, "page", "") == "how":
            p._how_choose("unit")
            pump(20)
        snap(d, "2-04_号機の一覧")
        scroll_bottom(d)
        snap(d, "2-04b_号機の一覧_下の方")
        return w, d

    def s3():
        w, d = fresh()
        d._start_flow("measure")
        p = panel(d)
        seiban(p, "50014984")
        scroll_top(d)
        snap(d, "3-01_フルクロ製品_RTV-510WA")
        scroll_bottom(d)
        snap(d, "3-02_フルクロ製品_下の方")
        return w, d

    def s4():
        w, d = fresh()
        d._start_flow("measure")
        p = panel(d)
        seiban(p, "50015140")
        scroll_top(d)
        snap(d, "4-01_登録なし_RTV-324AA_製品の頁")
        scroll_bottom(d)
        snap(d, "4-02_登録なし_下の方")
        w.e_model.setText("RTV-324,AA")
        w.on_model_entered()
        enter(d, "cond_check")
        snap(d, "4-03_登録なし_測り方を確かめる")
        return w, d

    def s5():
        w, d = fresh()
        d._start_flow("measure")
        p = panel(d)
        ok = kata(p, "TWA-200")
        snap(d, "5-01_型式でさがす_TWA-200", "" if ok else "★ さがし終わりませんでした")
        return w, d

    def s6():
        w, d = fresh()
        d._start_flow("measure")
        p = panel(d)
        ok = kata(p, "ZZZ-99")
        snap(d, "6-01_データなし_ZZZ-99", "" if ok else "★ さがし終わりませんでした")
        p._no_data_go(True)
        pump(10)
        snap(d, "6-02_データなしで傾斜_製品の頁")
        if p.b_main.isEnabled():
            p._main()
            pump(20)
            snap(d, "6-03_データなし_号機")
        return w, d

    def s7():
        w, d = fresh("RTT-112,CA", "回転分割")
        d._start_flow("measure")
        enter(d, "cond_check")
        snap(d, "7-01_型式から_RTT-112CA_測り方を確かめる_種類")
        try:
            btn = (getattr(d, "_kind_btns", {}) or {}).get("フル・スケール付き")
            if btn is not None:
                btn.click()
                pump(10)
                d._refresh()
                pump()
        except Exception:
            pass
        snap(d, "7-02_フルクロを選んだ_条件の名前")
        scroll_bottom(d)
        snap(d, "7-03_フル→セミ_下の方")
        return w, d

    def s8():
        w, d = fresh("TWA-200", "回転分割")
        d._start_flow("measure")
        enter(d, "cond_check")
        p = panel(d)
        seiban(p, "50015213")
        p._cond_pick_kind("セミ・モーター")
        pump(10)
        p.unit = "29"
        p._prog_axis = "Z"
        p._prog_make_plan()
        try:
            p._prog_pick_axis("Z")
        except Exception:
            pass
        p._go("prog")
        pump(20)
        snap(d, "8-01_プログラムを送る頁_カスタマイズのボタン")
        from .easy_machine_in_ui import ProgCustomizeDialog
        cur = w.easy_cond_get()
        cd = ProgCustomizeDialog(d, False, cur, p._prog_reg_params(),
                                 {"fanuc_preswing": 10.0, "fanuc_swing_dwell_sec": 1.0, "fanuc_dwell_sec": 1.0, "fanuc_reset_swing": 10.0},
                                 True, True, count_fn=p._prog_count_fn(w.easy_cond_get, w.easy_cond_set))
        cd.show()
        pump()
        snap(cd, "8-02_カスタマイズの窓_登録どおり")
        cd._cond_sp["wheel"].setValue(6.0)
        snap(cd, "8-03_カスタマイズの窓_刻みを変えた")
        cd.hide()
        return w, d

    try:
        for name, fn in (("場面0", s0), ("場面1", s1), ("場面1b", s1b), ("場面2", s2), ("場面3", s3), ("場面4", s4), ("場面5", s5), ("場面6", s6),
                         ("場面7", s7), ("カスタマイズ", s8)):
            if not scene(name, fn):
                code = 1
        say("おわり（最後まで写せました）" if not code else "おわり（止まった場面があります ★）")
    finally:
        shutil.rmtree(str(tmp), ignore_errors=True)
    return code


def work_standard_shots(settings, out, say, pump, inside, Poller):
    """作業標準（クレードルタイプ傾斜作業手順。2026-12-12）の手順を、入れたアプリの本物のはじめてモードで写す。
    起動: `nd287_bunkatsu.exe --self-shots <出すフォルダ> --work-standard`。練習の場所で動く（本番を書かない・機械につながない）。"""
    from . import easy_flow, easy_mode, nd287
    from . import gui as G
    code = 0
    try:
        w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, dict(settings))
        try:
            w.fit_before_show()
        except Exception:
            pass
        w.showMaximized()
        pump(12)
        scen = "rot" if "--rotation" in sys.argv[1:] else "tilt"        # 回転（縦置き）も同じ作業標準が出るか（2026-12-26）。--rotation を足すと回転で写す
        w.e_model.setText("TWA-160")
        w.on_model_entered()
        w.mode_combo.setCurrentText("回転分割" if scen == "rot" else "傾斜分割")
        w.on_model_entered()
        pump()
        say(f"測り方: {w.current_mode()}　傾斜か: {w.is_tilt()}　場面: {scen}")

        class P(Poller):
            bl = None

            def want_backlash(self, axes):
                pass

            def state(self):
                st = dict(self.st)
                st["backlash"] = self.bl
                return st
        poller = P()
        d = easy_mode.EasyModeDialog(w, poller)
        d.show()
        pump()
        ws = [s["id"] for s in easy_flow.STEPS if s["id"].startswith("ws_")]
        cases = [(sid, None) for sid in ws if sid != "ws_backlash"]
        if scen == "rot":
            cases.insert(0, ("placement", None))
        cases[10:10] = [("ws_backlash", {"B": {"1851": "12", "1852": "12"}}), ("ws_backlash", {"B": {"1851": "0", "1852": "0"}})]
        for n, (sid, bl) in enumerate(cases, start=1):
            poller.bl = bl
            d.ctx["axes"] = [("回転" if scen == "rot" else "傾斜", "B")]
            d.ctx["unit"] = "23"
            if scen == "rot":
                d.ctx["vertical"] = None if sid == "placement" else True
            d.flow = "measure"
            d.history = [easy_flow.INDEX["home"]]
            d._enter(easy_flow.INDEX[sid])
            pump()
            d.st = poller.state()
            d._refresh()
            pump()
            tag = sid + ("" if bl is None else ("_0でない" if bl["B"]["1851"] != "0" else "_0"))
            f = out / f"{scen}_{n:02d}_{tag}.png"
            d.grab().save(str(f))
            say(f"{f.name}: 窓 {d.width()}x{d.height()}　画面の中に{inside(d)}　次へ「{d.b_next.text()}」{'押せる' if d.b_next.isEnabled() else '押せない'}"
                f"　写真 {'あり' if not d.b_photo.isHidden() else 'なし'}")
            try:
                vw = d.right_scroll.viewport().width()
                hb = d.right_scroll.horizontalScrollBar()
                if d.right_scroll.isVisible() and hb.maximum() > 0:
                    say(f"　右の札: 横に {hb.maximum()} はみ出しています ★")
                    for c_ in d.right_w.findChildren(QtWidgets.QWidget):
                        if c_.isVisible() and c_.minimumSizeHint().width() > vw - 60:
                            say(f"　　幅が広い部品: {type(c_).__name__} {c_.objectName()} {c_.minimumSizeHint().width()}")
            except Exception:
                pass
            try:
                sb = d.right_scroll.verticalScrollBar()
                if d.right_scroll.isVisible() and sb.maximum() > 0:
                    say(f"　右の札: 縦に {sb.maximum()} はみ出しています（動かせば見える） ★")
            except Exception as e:
                say(f"　（切れの点検はできませんでした: {e}）")
        try:
            d._timer.stop()
        except Exception:
            pass
        d.hide()
        w.saved = True
        w.hide()
        d.deleteLater()
        w.deleteLater()
        pump()
        say("おわり（最後まで写せました）")
    except Exception:
        say("★ 途中で止まりました:\n" + traceback.format_exc())
        code = 1
    return code


def two_units_shots(settings, out, say, pump, inside, Poller):
    """同じ製品を2台続けて測る流れ（2026-12-19。台数・制御装置1つか2つ・センタハイト）を、入れたアプリの本物のはじめてモードで写す。
    起動: `nd287_bunkatsu.exe --self-shots <出すフォルダ> --two-units`。練習の場所で動く（本番を書かない・機械につながない）。"""
    from PySide6 import QtWidgets
    from . import easy_flow, easy_mode, nd287
    from . import renzoku as RZ
    from . import gui as G
    code = 0
    try:
        w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, dict(settings))
        try:
            w.fit_before_show()
        except Exception:
            pass
        w.showMaximized()
        pump(12)
        w.e_model.setText("RTT-457,WB")
        w.on_model_entered()
        w.mode_combo.setCurrentText("傾斜分割")
        w.on_model_entered()
        pump()
        say(f"測り方: {w.current_mode()}　傾斜か: {w.is_tilt()}")
        poller = Poller()
        d = easy_mode.EasyModeDialog(w, poller)
        d.show()
        pump()
        n = [0]

        def shot(sid, tag=""):
            d._enter(easy_flow.INDEX[sid])
            pump()
            d.st = poller.state()
            d._refresh()
            pump()
            n[0] += 1
            f = out / f"{n[0]:02d}_{sid}{tag}.png"
            d.grab().save(str(f))
            say(f"{f.name}: 窓 {d.width()}x{d.height()}　画面の中に{inside(d)}　次へ「{d.b_next.text()}」"
                f"{'押せる' if d.b_next.isEnabled() else '押せない'}")
            try:
                sb = d.right_scroll.verticalScrollBar()
                if d.right_scroll.isVisible() and sb.maximum() > 0:
                    say(f"　右の札: 縦に {sb.maximum()} はみ出しています（動かせば見える） ★")
            except Exception as e:
                say(f"　（切れの点検はできませんでした: {e}）")

        model = w.e_model.text().strip()
        d._start_flow("measure")
        d.ctx["rz_once"] = {"model": model, "semi_kind": "セミ・モーター"}       # 登録が無くても、今回だけ続けて測る
        d.ctx["unit"] = "23"
        shot("rz_plan", "_1台目")
        d.ctx.update(rz_center=True, rz_ctrl="two")
        shot("rz_plan", "_センタハイトあり_制御装置2つ")
        plan = d._rz_plan()
        say(f"連続測定の予定: {'あり' if plan else 'なし'}")
        if plan:
            d.rz = RZ.Run(plan, RZ.STAGE_FULL, RZ.STAGE_FULL, 1)
            d.rz.advance()                                                        # セミの工程（最後）
            d.rz.mark_machine(RZ.STAGE_SEMI)
            d.ctx.update(rz_planned=True, rz_pos=1, saved=True, saved_path="測定データ\\RTT\\266493TY.csv")
            shot("finish", "_セミの工程のあと_センタハイトへ")
            d.ctx["rz_center_done"] = True
            shot("finish", "_センタハイトのあと_次の号機へ")
            d.ctx.update(rz_center_done=False, rz_center_back=True, ch_state="keep")
            d.flow = "center"
            for sid in ("ch_state", "ch_k32", "ch_height", "ch_white", "ch_top90", "ch_bottom90", "ch_cm90", "ch_run", "ch_diff", "ch_restore"):
                shot(sid)
            d.flow = "measure"
            d.ctx.update(rz_unit=2, rz_planned=False, rz_center_back=False, rz_center_done=False)
            d.rz = None
            shot("rz_plan", "_2台目_制御装置2つ")
            # 登録の無い型式で「フルを登録」「セミを登録」を押して、この頁にもどり、次へ進めるところまで通す（練習の場所の表だけに書く）
            try:
                d.rz = None
                d.ctx.update(rz_unit=1, rz_planned=False, rz_center=False, rz_ctrl="one", rz_once={"model": model, "semi_kind": "セミ・モーター"})
                shot("rz_plan", "_登録前")
                for stg in ("semi", "full"):
                    bt = d.findChild(QtWidgets.QPushButton, "rz_register_" + stg)
                    if bt is None:
                        say(f"★ 「{stg} を登録」のボタンがありません")
                        continue
                    bt.click()
                    pump()
                    for _i in range(12):
                        sid = easy_flow.STEPS[d.i]["id"]
                        if sid == "rz_plan":
                            break
                        n[0] += 1
                        f = out / f"{n[0]:02d}_登録の流れ_{stg}_{sid}.png"
                        d.grab().save(str(f))
                        say(f"{f.name}（{sid}）")
                        if sid == "cond_div" and d.ctx.get("cond_tilt") and d._range_pending():
                            w.easy_cond_set("wstart", -30)          # 本物の画面は、傾斜の範囲を人が入れるまで「次へ」を押せない。ここも入れてから進める
                            w.easy_cond_set("wend", 110)
                            d._enter(d.i)
                            pump()
                            say(f"　傾斜の範囲を入れた: 次へ「{d.b_next.text()}」{'押せる' if d.b_next.isEnabled() else '押せない'}")
                        if sid == "cond_rep":
                            say(f"　再現性の初めの位置: {w.e_rstart.value():g}° 〜 {w.e_rend.value():g}°")
                        if sid == "cond_reg":
                            d._cond_register()
                        else:
                            d._next()
                        pump()
                    say(f"{stg}を登録したあと: いま「{easy_flow.STEPS[d.i]['id']}」")
                shot("rz_plan", "_登録のあと")
                say(f"登録のあと、予定の問題: {(d._rz_plan() or {}).get('problems')}　次へ: {'押せる' if d.b_next.isEnabled() else '押せない'}")
            except Exception:
                say("★ 登録の流れで止まりました:\n" + traceback.format_exc())
        try:
            d._timer.stop()
        except Exception:
            pass
        d.hide()
        w.saved = True
        w.hide()
        d.deleteLater()
        w.deleteLater()
        pump()
        say("おわり（最後まで写せました）")
    except Exception:
        say("★ 途中で止まりました:\n" + traceback.format_exc())
        code = 1
    return code
