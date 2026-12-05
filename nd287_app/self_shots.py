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


def run(out_dir, settings, kata=None):
    from PySide6 import QtCore, QtWidgets
    from . import easy_flow, easy_mode, nd287
    from . import gui as G

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    lines = []

    def say(s):
        lines.append(str(s))
        (out / "結果.txt").write_text("\n".join(lines), encoding="utf-8")      # 途中で止まっても、そこまでが残る

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    G.install_japanese_standard_buttons(app)
    G.apply_font(app, settings.get("ui_font_pt", G.DEFAULT_FONT_PT))
    G.apply_theme(app, settings.get("ui_theme", G.DEFAULT_THEME))
    scr = app.primaryScreen()
    a = scr.availableGeometry()
    say(f"画面: 使える所 {a.width()}x{a.height()}　倍率 {scr.devicePixelRatio()}　字 {settings.get('ui_font_pt')}pt　色 {settings.get('ui_theme')}")
    say(f"動かしているもの: {sys.executable}")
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
                    say(f"　左の箱: 要る高さ {need}　ある高さ {have}" + ("　★ 切れています" if need > have else ""))
                sb = d.right_scroll.verticalScrollBar()
                if d.right_scroll.isVisible() and sb.maximum() > 0:
                    say(f"　右の札: 縦に {sb.maximum()} はみ出しています（動かせば見える） ★")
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
        say(f"　結果の画面: {d.v_summary.lbl_verdict.text()}　表のます {len(d.v_summary.cells)}　赤 {sum(1 for _t, r in d.v_summary.cells if r)}")
        d._next()
        snap("save")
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
            say(f"　一覧: 横に {hb.maximum()} はみ出しています（動かせば見える） ★")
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
                say(f"　右の札: 縦に {sb.maximum()} 動かせます（札が多いため。動かせば見える）")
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
