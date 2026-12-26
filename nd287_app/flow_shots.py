# -*- coding: utf-8 -*-
"""はじめてモードを、実際に使う順に、頁を飛ばさず最初から最後まで通して写す（2026-12-13 利用者
「この画像が実際使う順番に流れたの確認できたら問題ないかわかる」）。

起動: `python -m nd287_app --self-shots <出すフォルダ> --flows`
- 流れ1: 受注伝票番号あり・測定条件の登録なし・2軸だが傾斜軸だけ測る → 続けて再現性 → 分割と再現性をセットで登録
- 流れ2: 伝票番号なし・型式だけ・登録なしの2軸・両軸を測る → 最後に登録
- 流れ3: 伝票番号あり・社内の仮モーターを言って、リストから選ぶ（傾斜だけ仮モーター・回転は製品のモーター）→ 測って保存
- 機械は偽物（tests の fake_fwlib／fake_client。実機にはつながない）。機械の操作（電源・つまみ・起動ボタン）は、
  その場面の案内の頁を写して、偽物の機械の状態を変えて進める。
- 種類別の表・設定・控え・保存先は一時フォルダ（本番を書かない）。伝票番号・型式は共有の製品データを読むだけ。
- 出力: 流れ1.png / 流れ2.png（縦長の一覧）・流れ1.pdf / 流れ2.pdf・個別写真・結果.txt
"""
import copy
import os
import shutil
import sys
import tempfile
import traceback
from pathlib import Path


class Stuck(Exception):
    pass


def run(settings, out, say, pump, inside, Poller):
    import time
    from PySide6 import QtCore, QtGui, QtWidgets
    import shiboken6
    from . import easy_flow, easy_mode, nd287
    from . import gui as G
    from . import kind_runtime as KR

    here = Path(__file__).resolve().parent.parent
    tdir = here / "tests"
    if not (tdir / "fake_fwlib.py").exists():
        say("★ tests フォルダの偽物の機械（fake_fwlib.py）がありません。ソースのフォルダから動かしてください")
        return 1
    sys.path.insert(0, str(tdir))
    from fake_client import DirectClient
    from fake_fwlib import FakeFwlib
    from nd287_app import focas_find, focas_ops as O

    I = easy_flow.INDEX
    UNIT = os.environ.get("FLOWS_UNIT") or "31"   # 偽の機械は、31号機（35i-MB）のつもり。FLOWS_UNIT=27 なら27号機（400V）のつもり
    code = [0]
    work = Path(tempfile.mkdtemp())

    def mk_settings():
        st = dict(settings)
        src = KR.resolve_path(settings)
        repo_x = Path(__file__).resolve().parent.parent / "マスタ" / src.name
        if repo_x.exists():                      # 前の撮影の一時フォルダや、同時に動く別の流れが書いている途中の物を写さない（zip の読めない赤い帯が出た）
            src = repo_x
        if src.exists():
            shutil.copy2(str(src), str(work / src.name))
            st["kind_conditions_xlsx"] = str(work / src.name)
            if os.environ.get("FLOWS_REG_CHAIN"):                  # 登録済みの型式（フルもセミも・測る予定つき）にする。道の表の「続けてセミ」用
                from . import kind_conditions as _K
                try:
                    _K.save_model(str(work / src.name), os.environ.get("FLOWS_REG_MODEL") or "RNA-250",
                                  rotary_by_kind={"セミ・モーター": {"歯数": 72, "ホイール刻み": 10},
                                                  "フル・スケール付き": {"スケール名": "A", "ホイール刻み": 5, "ブロック数": 4, "回数": 7, "再現開始": 0, "再現終了": 270}},
                                  plan={"フルで測る": "両方", "セミで測る": "分割だけ", "セミの種類": "セミ・モーター"})
                except Exception as _e:                             # noqa: BLE001
                    say("★ 登録済みの型式を作れませんでした: " + repr(_e))
        bdir = work / "BASIC"
        bdir.mkdir(exist_ok=True)
        for u_ in {UNIT, "11", "27", "29", "81"}:
            shutil.copy2(str(tdir / "fixtures" / "focas_param_31i.DAT"), str(bdir / f"F{u_}BASIC.dat"))
        st.update(param_basic_dir=str(bdir), focas_auto_find=False, save_root=str(work / "保存"), bs_save_root=str(work / "bs"),
                  webapp_sync_enabled=False, focas_backup_dir=str(work / "控え"), focas_write_log_csv=str(work / "log.csv"),
                  focas_families={u_: "31i" for u_ in ("11", "27", "29", "31", "81")}, basic_from_machine_dir=str(work / "取ったBASIC"),
                  focas_registry_csv=str(work / "ledger.csv"), model_standard_csv=str(work / "型式の標準.csv"),
                  param_change_csv=str(work / "db.csv"), param_custom_index_csv=str(work / "idx.csv"),
                  product_list_index=str(work / "一覧索引.json"))
        try:                                                         # 偽の機械の軸容量(X20 Y20 Z40 A80 B80 C160)に、マスタの31号機の行を合わせる(合わないと赤い帯が出る。撮影の仕掛け)
            from . import controllers as _C
            mp = Path("マスタ/制御装置マスタ.csv")                 # （設定に残っている前回の一時フォルダの道は使わない）
            if mp.exists():
                lines = []
                for ln in mp.read_bytes().decode("cp932", errors="replace").splitlines():
                    if ln.startswith(UNIT + ","):
                        c_ = ln.split(",")
                        c_[5:11] = ["20A", "20A", "40A", "80A", "80A", "160A"]
                        ln = ",".join(c_)
                    lines.append(ln)
                (work / "制御装置マスタ.csv").write_bytes(("\r\n".join(lines) + "\r\n").encode("cp932", errors="replace"))
                st["controller_master_csv"] = str(work / "制御装置マスタ.csv")
        except Exception:
            pass
        if os.environ.get("FLOWS_PRODUCT_DIR"):                    # 共有サーバーが見えない所（クラウド）では、手元の製品データの置き場を指す
            st["param_product_dir"] = os.environ["FLOWS_PRODUCT_DIR"]
        return st

    from nd287_app import easy_mode as _EM
    _orig_note = _EM.EasyModeDialog._machine_note if hasattr(_EM, "EasyModeDialog") else None
    if _orig_note is not None:
        def _note(self):                                          # 撮影は練習モードで動かすが、写真に「練習用（つなぎません）」は出さない（つないだ号機を出す）
            r = _orig_note(self)
            return "" if r.startswith("練習用") else r
        _EM.EasyModeDialog._machine_note = _note

    class Scripted:
        """会社の機械の代わり。状態は、写真を撮る側が操作盤を動かしたつもりで変える。"""

        def __init__(self):
            self.vals = {"aut": 1, "run": 0, "emergency": 0, "alarm": 0}
            import threading
            self._paused = threading.Event()
            self.online = False          # つなぐ前は、帯も「つながっていません」
            self.detached = None
            self.backlash = None
            self.st = self._make()

        alarm_list = ()                  # 道の表: 機械にアラームが出ている状態（[{"code":…}]）
        vanish_after = 0                 # 道の表: この回数 state() を読まれたらアラームが消える（0=消えない）
        _reads = 0

        def _make(self):
            al = [dict(a) for a in self.alarm_list]
            return easy_flow.machine_state({"values": dict(self.vals, alarm=1 if al else self.vals.get("alarm", 0))}, al, online=self.online, detached=self.detached, backlash=self.backlash)

        def set(self, **k):
            for a in ("online", "detached", "backlash"):
                if a in k:
                    setattr(self, a, k.pop(a))
            self.vals.update(k)
            self.st = self._make()

        def state(self):
            if self.vanish_after and self.alarm_list:
                self._reads += 1
                if self._reads >= self.vanish_after:
                    self.alarm_list = ()
                    self.st = self._make()
            if self._paused.is_set():                  # 機械に入れる画面が自分でつなぐ間は、本物と同じく帯の見張りは止まって「見えない」扱い
                return dict(easy_flow.machine_state({"values": dict(self.vals)}, [], online=False, detached=self.detached, backlash=self.backlash))
            return dict(self.st)

        def pause(self): self._paused.set()
        def resume(self): self._paused.clear()
        def stop(self): pass

    from .easy_machine import MachinePoller as _MP

    class RealPoller(_MP):
        """道の表（FLOWS_REAL_POLLER=1）: 偽でなく、本物の見張りの糸を動かす。相手は偽の機械（FakeFwlib）。
        set(...) は偽の機械の操作盤・アラームを変える（見張りの糸が読む）。"""

        def __init__(self, st, lib):
            super().__init__(st, lambda s_: DirectClient(lib=lib), port_open=lambda ip, port=8193, timeout=0.3: True, interval=0.2)
            self.lib = lib
            self.alarm_list = ()
            self.vanish_after = 0
            self.online = True

        def state(self):
            if self.vanish_after and self.alarm_list:
                self._reads = getattr(self, "_reads", 0) + 1
                if self._reads >= self.vanish_after:
                    self.alarm_list = ()
                    self.set(alarm_list=())
            return super().state()

        def set(self, **k):
            k.pop("detached", None)
            k.pop("backlash", None)
            k.pop("online", None)
            m = self.lib.m
            for a in ("aut", "run", "emergency", "alarm"):
                if a in k:
                    m.status[a] = k[a]
            if "alarm_list" in k:
                self.alarm_list = k["alarm_list"]
            _ty = {"SW": 0, "PW": 1, "DS": 10}                  # FOCAS の警報の種類（0=SW・1=PW・10=DS。27号機の控えと同じ）
            m.alarms = [(int(a["code"][2:]), _ty.get(a["code"][:2], 0), (1 if a["code"][:2] == "DS" else 0), a["text"]) for a in self.alarm_list] if self.alarm_list else []
            if self.alarm_list:
                m.status["alarm"] = 1

    class Flow:
        """1つの流れ。頁ごとに、写真・番号・何の頁か・何を押したかを覚える。"""

        def __init__(self, tag, title):
            self.tag, self.title = tag, title
            self.cards = []
            self.dir = out / tag
            self.dir.mkdir(parents=True, exist_ok=True)
            self.w = self.d = None
            self.poller = Scripted()
            _sc = {"status": {"emergency": 0}}
            if os.environ.get("FLOWS_WRITE_ALARMS"):               # 道の表: 1815 を書くと DS0300（原点）が出て、直さないまま残る機械
                _sc["write_alarms_if_changed"] = bool(os.environ.get("FLOWS_ALARM_IF_CHANGED"))
                _sc["write_alarms"] = {1815: [[300, 10, int(os.environ["FLOWS_WRITE_ALARMS"]) if os.environ["FLOWS_WRITE_ALARMS"].isdigit() else 1, "APC ALARM: NEED REF RETURN"]]}
            self.lib = FakeFwlib(scenario=_sc)
            if os.environ.get("FLOWS_M1815"):                       # 道の表: 機械の 1815 を、人が #5 を 0 にした形などにしておく
                for _k in range(1, 7):
                    self.lib.m.set_param(1815, f"A{_k}", os.environ["FLOWS_M1815"])

        # ---- 窓
        def open(self, model="", mode="回転分割"):
            for sub in ("保存", "bs", "控え", "取ったBASIC"):          # 流れごとに、保存先は空から（前の流れの保存と名前がぶつからないように）
                shutil.rmtree(str(work / sub), ignore_errors=True)
            for f_ in ("ledger.csv", "型式の標準.csv", "db.csv", "idx.csv", "log.csv"):
                try:
                    (work / f_).unlink()
                except OSError:
                    pass
            st = mk_settings()
            self.settings = st
            self.w = G.MainWindow(nd287.DummyDevice(), 10.0, 0.5, 5.0, 0.0, dict(st))
            w = self.w
            try:
                w.fit_before_show()
            except Exception:
                pass
            w.showMaximized()
            pump(12)
            w.flow_timer.stop() if hasattr(w, "flow_timer") else None
            w.mode_combo.setCurrentText(mode)
            if model:
                w.e_model.setText(model)
                w.on_model_entered()
            w._rz_client_factory = lambda s: DirectClient(lib=self.lib)
            w._rz_port_open = lambda ip, port, timeout=0.3: True
            w._prog_client_factory = lambda s: DirectClient(lib=self.lib)
            w._probe_client_factory = lambda s: DirectClient(lib=self.lib)
            w._probe_port_open = lambda ip, port=8193, timeout=0.3: True
            reg = focas_find.registry_path(st)
            if not os.environ.get("FLOWS_NO_LEDGER"):               # 道の表: 号機が「分からない」状態（台帳に無い機械）
                focas_find.remember(reg, "3C7B5D01-49C1F435-5E28C389-6592C486", ip="127.0.0.1", unit=UNIT)
            O.set_estop_mode(os.environ.get("FLOWS_ESTOP") or "released_only")
            if os.environ.get("FLOWS_REAL_POLLER"):
                self.poller = RealPoller(st, self.lib)
                self.poller.start()
            self.d = easy_mode.EasyModeDialog(w, self.poller)
            d = self.d
            d._timer.stop()                              # 時計は自分で進める（勝手に頁が進まないように）
            d._yesno = lambda text, yes="はい", no="いいえ": (self.note_dialog(text, yes), True)[1]
            d.show()
            pump()
            self.modal_handler = None
            self.mtimer = QtCore.QTimer()
            self.mtimer.setInterval(200)
            self.mtimer.timeout.connect(self._modal_tick)
            self.mtimer.start()

        def _modal_tick(self):
            """窓（確かめの小さい画面）が開いて止まっているとき: 写して、決めておいた答えを押す。"""
            m = QtWidgets.QApplication.activeModalWidget()
            if m is None or m is self.d:
                return
            if self.modal_handler is None:             # 決めていない窓: 写す。「はい」があれば人は「はい」を押す（記録する）。無ければ閉じる
                texts = [x.text() for x in m.findChildren(QtWidgets.QLabel) if x.text()]
                yes = next((b for b in m.findChildren(QtWidgets.QPushButton) if b.text().startswith("はい")), None)
                self.snap(wd=m, tag="_窓", name="確かめの窓: " + (texts[0].splitlines()[0] if texts else m.windowTitle()))
                ow = next((b for b in m.findChildren(QtWidgets.QPushButton) if b.text().startswith("上書きする")), None)
                if ow is not None and yes is None:        # 同じ名前が既にある: 人は「上書きする」を押す（記録する）
                    self.did(f"窓の「上書きする」を押した（{texts[0].splitlines()[0] if texts else ''}）")
                    say(f"　（上書きの窓: {' | '.join(texts)[:300]}）")
                    ow.click()
                    return
                if yes is not None:
                    self.did(f"窓の「はい」を押した（{texts[0].splitlines()[0] if texts else ''}）")
                    say(f"　（窓の全文: {' | '.join(texts)[:400]}）")
                    yes.click()
                else:
                    say(f"★ [{self.tag}] 想定外の窓（{self.page_name()}）: {m.windowTitle()} / {' | '.join(texts)[:300]} → 閉じました")
                    m.reject()
                return
            h, self.modal_handler = self.modal_handler, None
            try:
                h(m)
            except Exception:
                say("★ 確かめの窓の扱いで失敗:\n" + traceback.format_exc())
                m.reject()

        def close(self):
            try:
                self.mtimer.stop()
            except Exception:
                pass
            for x in (self.d, self.w):
                try:
                    if x is self.d:
                        x._timer.stop()
                    else:
                        x.saved = True
                    x.hide()
                    x.deleteLater()
                except Exception:
                    pass
            pump()

        def note_dialog(self, text, yes):
            self.dialogs = getattr(self, "dialogs", [])
            self.dialogs.append(text)
            say(f"　（確かめの窓: {text.splitlines()[0]} → 「{yes}」を押した）")

        # ---- 写す
        @property
        def sid(self):
            return easy_flow.STEPS[self.d.i]["id"]

        def page_name(self):
            d = self.d
            sid = self.sid
            t = easy_flow.STEPS[d.i]["title"]
            w = getattr(d, "_wiz", None)
            if sid == "machine_in" and w is not None and type(w).__name__ == "MachineInPanel":
                try:
                    t += "（中の頁: " + w.lbl_title.text() + "）"
                except Exception:
                    pass
            return t

        def did(self, text):
            """直前に写した頁で、何を押して（したくて）次へ進んだか。"""
            if self.cards:
                c = self.cards[-1]
                c["did"] = (c["did"] + " → " if c["did"] else "") + text
                say(f"　　↳ {text}")

        def snap(self, did="", wd=None, tag="", name=None):
            """いまの頁を写す。did=この頁で何をしたか（次の頁へ進むために押したもの）。"""
            pump(10)
            try:
                self.d._refresh()
            except Exception:
                pass
            pump(6)
            wd = wd or self.d
            n = len(self.cards) + 1
            f = self.dir / f"{n:02d}_{self.sid}{tag}.png"
            if os.environ.get("FLOWS_NOSNAP"):               # 道を全部通す時: 写真は撮らず、通った頁の名前だけ覚える（2026-12-25）
                self.cards.append(dict(n=n, file=f, page=name or (self.page_name() if wd is self.d else tag), did=did, sid=self.sid))
                return self.cards[-1]
            wd.grab().save(str(f))
            card = dict(n=n, file=f, page=name or (self.page_name() if wd is self.d else tag), did=did, sid=self.sid)
            self.cards.append(card)
            say(f"[{self.tag}] {n:02d} {card['page']}: 窓 {wd.width()}x{wd.height()}　画面の中に{inside(wd)}" + (f"　→ {did}" if did else ""))
            try:
                from . import clip_check
                for m_ in clip_check.find(wd)[:12]:
                    say(f"★切れ [{self.tag}] {n:02d} {m_}")
                for m_ in clip_check.hscroll(wd)[:4]:
                    say(f"★横棒 [{self.tag}] {n:02d} {m_}")
            except Exception:
                pass
            if wd is self.d and not tag:                 # 縦に長くて隠れている所があれば、下の方も写す（頁を飛ばさない）
                scs = [sc for sc in [self.d.right_scroll] + self.d.findChildren(QtWidgets.QScrollArea)
                       if sc.isVisible() and sc.verticalScrollBar().maximum() > 40]
                def _scroll_all(to_bottom):
                    # 頁を移す途中で中の札が作り直されて消えることがある（「QScrollArea already deleted」で撮影が止まった 2026-12-15）。消えた札は飛ばす
                    for sc in scs:
                        try:
                            if shiboken6.isValid(sc):
                                sc.verticalScrollBar().setValue(sc.verticalScrollBar().maximum() if to_bottom else 0)
                        except RuntimeError:
                            pass
                if scs:
                    _scroll_all(True)
                    pump(10)
                    n2 = len(self.cards) + 1
                    f2 = self.dir / f"{n2:02d}_{self.sid}_下の方.png"
                    wd.grab().save(str(f2))
                    self.cards.append(dict(n=n2, file=f2, page=card["page"] + "（下の方）", did="", sid=self.sid))
                    say(f"[{self.tag}] {n2:02d} 　（同じ頁の下の方）")
                    _scroll_all(False)
                    pump(4)
            return card

        def tick(self, n=4):
            if os.environ.get("FLOWS_REAL_POLLER"):
                time.sleep(0.45)                       # 本物の見張りの糸が1回りして、画面に届くまで
            for _ in range(n):
                self.d._tick()
                pump(4)

        def press_next(self):
            d = self.d
            b = d.b_next
            if self.sid == "placement" and (b.isHidden() or not b.isEnabled() or os.environ.get("FLOWS_VERTICAL") == "1"):      # 縦置きを頼まれたら、前の答えが先に選んであっても縦置きを押す
                bt = getattr(d, "_choice_btns", {}).get(("vertical", os.environ.get("FLOWS_VERTICAL") == "1"))
                if bt is not None:                        # 置き方は最初何も選ばない（7272a61）: 人が「横置き（ふつう）」を押す（FLOWS_VERTICAL=1 なら縦置き）
                    bt.click()
                    pump(20)
            if os.environ.get("FLOWS_RZ") and self.sid == "cond_reg" and (b.isHidden() or not b.isEnabled()):
                from PySide6 import QtWidgets as _QW      # 登録の頁: 人が「この型式で登録する」を押す（道具の作業場のマスタへ）
                bt = next((x for x in d.findChildren(_QW.QPushButton) if x.isVisible() and x.isEnabled() and "この型式で登録する" in x.text()), None)
                if bt is not None:
                    _i_pre = d.i
                    bt.click()
                    pump(20)
                    return bt.text(), (_i_pre if d.i != _i_pre else d.i)
            if (b.isHidden() or not b.isEnabled()) and os.environ.get("FLOWS_RZ") and self.sid == "rz_plan":
                from PySide6 import QtWidgets as _QW      # 登録の無い型式の続けて測る頁: 人が押す3つのボタンのうち、指定した物を押す
                want = {"once": "rz_once_cancel"}.get(os.environ["FLOWS_RZ"], "rz_register_" + os.environ["FLOWS_RZ"])
                bt = next((x for x in d.findChildren(_QW.QPushButton) if x.objectName() == want and not x.isHidden()), None)
                if bt is None and os.environ["FLOWS_RZ"] != "once":      # 片方は登録した。まだ「次へ」が灰色なら、残りの片方も登録する
                    bt = next((x for x in d.findChildren(_QW.QPushButton) if x.objectName().startswith("rz_register_") and not x.isHidden()), None)
                if bt is not None:
                    _i_pre = d.i
                    bt.click()
                    pump(20)
                    if os.environ["FLOWS_RZ"] == "once" and d.b_next.isEnabled() and not d.b_next.isHidden():
                        i_before = d.i
                        d.b_next.click()                  # 1つ前の頁へ戻ったので、もう一度「次へ」で先へ（続けずに1回だけ測る道）
                        pump(20)
                        return bt.text(), i_before - 1
                    return bt.text(), (_i_pre if d.i != _i_pre else d.i)
            if b.isHidden() or not b.isEnabled():
                raise Stuck(f"「次へ」が押せません（{self.page_name()}／ボタン「{b.text()}」 {'非表示' if b.isHidden() else '押せない状態'}）。画面の知らせ: "
                            f"{(d.lbl_note.text() if hasattr(d, 'lbl_note') else '')}")
            txt = b.text()
            i0 = d.i
            b.click()
            pump(20)
            return txt, i0

        def machine_page(self, did_machine, **state):
            """機械でやる頁: 案内の頁を写す（まだ）→ 機械の状態を変える（人が機械を操作したつもり）→ 読めて進む。"""
            sid0 = self.sid
            self.snap()
            self.poller.set(**state)
            self.tick(5)
            if self.sid != sid0:
                self.did(f"{did_machine} → 機械の様子を読んで、自動で次の頁へ進んだ")
                return
            txt, _i = self.press_next()
            self.did(f"{did_machine} → 「{txt}」を押した")

    # ------------------------------------------------------------------ 共通の動き
    def walk_front(F):
        """ホーム → 「測る」→ 用意するもの → 製品の頁（機械に入れる画面）。実際に押して進む。"""
        d = F.d
        F.snap()
        F.did("「測る」のタイルを押した")
        d._start_flow("measure")
        pump(10)
        while F.sid != "machine_in":
            F.snap()
            if os.environ.get("FLOWS_RZ") and F.sid in ("cond_kind", "cond_tilt") and (F.d.b_next.isHidden() or not F.d.b_next.isEnabled()):
                # 「フルを登録」「セミを登録」で測り方を決める頁へ戻ってきた: 人は「何を測りますか」を選ぶ（分割だけ・傾斜かは道に合わせる）
                F.d._choose("cond_kind", "division") if F.sid == "cond_kind" else F.d._choose("cond_tilt", bool(getattr(F, "tilt_road", False)))
                pump(10)
                F.did("「何を測りますか／回転ですか傾斜ですか」を選んだ（登録のため）")
            if F.sid == "cond_div":
                cond_div_fill(F)
                continue
            if os.environ.get("FLOWS_RZ") and F.sid == "cond_reg" and (F.d.b_next.isHidden() or not F.d.b_next.isEnabled()):
                F.did("「" + click(F, "この型式で登録する") + "」を押した（登録は道具の作業場のマスタへ）")
                pump(20)
            txt, i0 = F.press_next()
            F.did(f"「{txt}」を押した")
            if F.d.i == i0:
                raise Stuck(f"頁が進みません: {F.page_name()}")

    def panel(F):
        p = getattr(F.d, "_wiz", None)
        if p is None or type(p).__name__ != "MachineInPanel":
            raise Stuck("機械に入れる画面が開いていません")
        return p

    def idle(p, limit=60.0):
        import time
        t0 = time.time()
        pump(4)
        while (p._busy or p._writing) and time.time() - t0 < limit:
            pump(6)
        pump(10)
        if p._busy or p._writing:
            raise Stuck(f"機械とのやりとりが終わりません（{p.page}）")

    def click(F, text_part):
        """いま見えているボタンから、文字が合うものを探して押す（本物のボタンを押す）。"""
        d = F.d
        for b in d.findChildren(QtWidgets.QPushButton):
            if b.isVisible() and b.isEnabled() and text_part in b.text():
                t = b.text()
                b.click()
                pump(10)
                return t
        raise Stuck(f"「{text_part}」のボタンが見つかりません（頁: {F.page_name()}）")

    def seiban_in(F, p, no):
        F.snap()
        F.machine_no = no
        if getattr(p, "page", "") == "how":                      # 12-14: 「何で回しますか」が先（伝票番号の欄は次の頁）。選ばれている答えで進む
            p._main()
            pump(10)
        p.e_seiban.setText(no)
        p._search()
        pump(25)
        F.did(f"伝票番号 {no} を入れて「さがす」を押した")

    def finish_wizard(F, p, label, enable_text=None):
        pass

    def drive(F, handlers, stop, limit=60):
        """「次へ」を押して進める頁は押す。特別な動きが要る頁は handlers[頁のid](F) が動く（写真は撮ってから呼ぶ）。"""
        for _ in range(limit):
            sid = F.sid
            if sid in stop:
                return
            F.tick(2)                                  # 機械の見張りが1回りしてから撮る（窓を閉じた直後の「見えていません」を写さない）
            F.snap()
            h = handlers.get(sid)
            if h is not None:
                h(F)
            else:
                txt, i0 = F.press_next()
                F.did(f"「{txt}」を押した")
                if F.d.i == i0:
                    raise Stuck(f"頁が進みません: {F.page_name()}")
        raise Stuck("頁が多すぎます（止まらない）")

    def cond_div_fill(F):
        """傾斜の「分割の条件」: 登録が無いので「どこから・どこまで」は空欄で出る（仮の数字は入れない）。人が入れてから「次へ」。
        撮影用の例の値（0° から 90°）を入れる。"""
        sp = getattr(F.d, "_cond_spins", {}) or {}
        if "wstart" in sp and getattr(F.d, "_cond_pending_range", False):
            sp["wstart"].setValue(0.0)
            sp["wend"].setValue(90.0)
            pump(10)
            F.did("「どこから」に 0、「どこまで」に 90 を入れた（撮影用の例。空欄で出ていた）")
            F.snap()
        txt, i0 = F.press_next()
        F.did(f"「{txt}」を押した")
        if F.d.i == i0:
            raise Stuck(f"頁が進みません: {F.page_name()}")

    def cond_check_chain(F):
        """測り方を確かめる頁で、「フルクロのあと、続けてセミクロも測る」の「モーターで測る」を押し、登録が無ければ「今回だけ手で入れる」を押して進む。"""
        try:
            F.did("「" + click(F, "モーターで測る") + "」を押した（フルのあと続けてセミ）")
        except Stuck:
            pass
        pump(10)
        try:
            F.did("「" + click(F, "今回だけ手で入れる") + "」を押した")
        except Stuck:
            pass
        pump(10)
        txt, i0 = F.press_next()
        F.did(f"「{txt}」を押した")
        if F.d.i == i0:
            raise Stuck(f"頁が進みません: {F.page_name()}")

    def pick_unit(p, unit=UNIT):
        for r in range(p.lst_unit.count()):
            if p.lst_unit.item(r).data(0x0100) == unit:
                p.lst_unit.setCurrentRow(r)
                return unit
        for r in range(p.lst_unit.count()):
            u = p.lst_unit.item(r).data(0x0100)
            if u:
                p.lst_unit.setCurrentRow(r)
                return u
        raise Stuck("号機の一覧が空です: " + p.lbl_title.text() + " / " + p.lbl_text.text() + " / " + str(getattr(p, "page", "")) + " / 制御装置 " + str(len(p.planner.controllers())) + " 件 " + str(p.settings.get("controller_master_csv")) + " " + str(os.path.exists(str(p.settings.get("controller_master_csv")))) + " " + str(getattr(p, "_mpath", "")))

    def wizard_drive(F, both=True, kind="セミ・モーター", limit=40, prog_choice="division", temp=None, how="unit", chain=False):
        """機械に入れる画面（中の頁）を、最後（プログラムを送り終えて、測る準備へ）まで、順に押して進める。"""
        d = F.d
        last = ""
        for _ in range(limit):
            if F.sid != "machine_in" or getattr(d, "_wiz", None) is None:
                return
            p = panel(F)
            pg = p.page
            if pg == last:
                raise Stuck(f"機械に入れる画面の頁「{pg}」から進みません: {p.lbl_title.text()} / {p.lbl_msg.text()}")
            last = pg
            F.snap()
            if pg == "order":
                if p.two_axis() and both and not getattr(p, "connect_both", False) and getattr(p, "measure_btns", None):
                    p._connect_pick(True)
                    pump(10)
                    F.did("「両方つなぐ（2軸）」を押した")
                    F.snap()
                    last = ""
                if not p.b_main.isEnabled() and any(b.isVisible() and b.text() == "モーター" for b in p.findChildren(QtWidgets.QPushButton)):
                    p._cond_pick_kind("セミ・モーター")                  # 続けて回転を測るときは、回転の測定の種類をここで選ぶ
                    pump(10)
                    F.did("「モーター」を押した（回転の測定の種類）")
                    F.snap()
                if not p.b_main.isEnabled() and not p.e_seiban.text().strip() and os.environ.get("FLOWS_SEIBAN_AGAIN", "50013149"):
                    seiban_in(F, p, os.environ.get("FLOWS_SEIBAN_AGAIN", "50013149"))      # 送り直しで伝票番号の欄が空に戻る場面
                if not p.b_main.isEnabled():
                    raise Stuck("製品の頁の「次へ」が押せません: " + p.lbl_text.text())
                t = p.b_main.text()
                p.b_main.click()
                pump(15)
                F.did(f"「{t}」を押した")
            elif pg == "kind":
                F.snap()
                try:
                    p._cond_pick_kind(kind)
                    pump(10)
                    F.did(f"「{kind.replace('セミ・', '')}」を押した（測る種類）")
                except Exception:
                    pass
                F.snap()
                if chain:                                     # 「フルクロのあと、続けてセミクロも測る…」を押す（測り方の画面へ）
                    chain = False
                    F.did("「" + click(F, "続けてセミクロも測る") + "」を押した")
                    pump(20)
                    drive(F, {"cond_div": cond_div_fill, "cond_check": cond_check_chain}, ("machine_in",))
                    last = ""
                    continue
                if any(b.isVisible() and "測り方を決める" in b.text() for b in p.findChildren(QtWidgets.QPushButton)):
                    F.did("「" + click(F, "測り方を決める") + "」を押した")
                    pump(20)
                    F.snap()
                    try:
                        F.did("「" + click(F, "今回だけ手で入れる") + "」を押した（登録が無いので、今回だけ手で入れて測る）")
                    except Stuck:
                        say("　（「今回だけ手で入れる」は出ませんでした）")
                    drive(F, {"cond_div": cond_div_fill}, ("machine_in",))
                    last = ""
                    continue
                if not p.b_main.isEnabled():
                    raise Stuck("測定の種類の頁の「次へ」が押せません: " + p.lbl_title.text() + " ／画面の文: "
                                + " | ".join(x.text().replace("\n", " ")[:70] for x in p.right_w.findChildren(QtWidgets.QLabel) if x.isVisible() and x.text().strip() and "›" not in x.text() and not x.text().startswith("No."))[:700] + " ／押せるボタン: " + " | ".join(b.text()[:24] for b in p.findChildren(QtWidgets.QPushButton) if b.isVisible() and b.isEnabled())[:300])
                t = p.b_main.text()
                p.b_main.click()
                pump(15)
                F.did(f"「{t}」を押した")
            elif pg == "drive":
                F.snap()
                t = p.b_main.text()
                p.b_main.click()
                pump(15)
                F.did(f"「{t}」を押した（駆動装置: つなぐ・書く・送るを飛ばす）")
            elif pg == "how" and temp:
                p._how_pick("temp")
                pump(6)
                F.snap()
                p.b_main.click()
                pump(15)
                F.did("「社内の号機 ＋ 社内の仮モーター」を押した（製品のモーターの代わりに、社内のモーターを付けて回す）")
            elif pg == "motor":
                picked = []
                for kd, lst in p.lst_tm.items():           # 製品ごとのリストから選ぶ（temp に無い軸は「製品のモーターのまま」）
                    want = temp.get(kd, "product")
                    row = next((i for i in range(lst.count()) if lst.item(i).data(0x0100) == want), None)
                    if row is None:
                        raise Stuck(f"仮モーターのリストに {want} がありません（{kd}）")
                    lst.setCurrentRow(row)
                    pump(6)
                    picked.append(f"{kd}: {lst.item(row).text().split('　社内')[0]}")
                F.did("リストから選んだ（" + "／".join(picked) + "）")
                F.snap()
                if not p.b_main.isEnabled():
                    raise Stuck("仮モーターを選んだのに「号機の一覧へ」が押せません: " + p.lbl_tm.text())
                t = p.b_main.text()
                p.b_main.click()
                pump(15)
                F.did(f"「{t}」を押した")
            elif pg == "how":
                p._how_pick(how)
                pump(6)
                F.snap()
                p.b_main.click()
                pump(15)
                F.did(f"「{p._how_btns[how][1]}」を選んで「次へ」を押した")
            elif pg == "unit":
                u = pick_unit(p)
                if u != UNIT:                               # この製品に合う号機が別の番号のとき: 偽の機械を、その号機のつもりにする
                    shutil.copy2(str(tdir / "fixtures" / "focas_param_31i.DAT"), str(work / "BASIC" / f"F{u}BASIC.dat"))
                    focas_find.remember(focas_find.registry_path(F.settings), "3C7B5D01-49C1F435-5E28C389-6592C486", ip="127.0.0.1", unit=u)
                pump(10)
                F.did(f"一覧から {u}号機 を選んだ")
                F.snap()
                t = p.b_main.text()
                p.b_main.click()
                pump(15)
                F.did(f"「{t}」を押した")
            elif pg == "connect":
                if p.rd is None:
                    p._read()
                    idle(p)
                    F.poller.set(online=True)
                    F.tick(3)
                    F.did("「つなぐ」を押した（偽の機械につないで、読むだけ）")
                    F.snap()
                if not p.b_main.isEnabled():
                    raise Stuck("つないだあと「次へ」が押せません: " + p.lbl_title.text() + " / " + p.lbl_text.text())
                t = p.b_main.text()
                p.b_main.click()
                pump(15)
                F.did(f"「{t}」を押した")
            elif pg == "decide":
                chosen = []
                for k, r in enumerate(list(p.rows)):
                    if not r["axis"]:
                        used = {x["axis"] for x in p.rows if x["axis"]}
                        a = next(x for x in ("Z", "A", "B", "C") if x not in used)
                        p._apply_axis(k, a)
                        chosen.append(f"{r.get('kind') or ''}→{a}軸")
                p._render()
                for _k in range(6):                       # 書く中身は、機械の控えを取って作る（少し待つ）
                    idle(p)
                    if p.job is not None or p._job_error:
                        break
                    p._render()
                if chosen:
                    F.did("軸が決まらない製品は、軸を選んだ（" + "・".join(chosen) + "）")
                F.snap()
                if not p.b_main.isEnabled():
                    raise Stuck("「決まったこと」の頁で「書く画面へ」が押せません: " + (p._job_error or "書く中身ができていません"))
                t = p.b_main.text()
                p.b_main.click()
                pump(15)
                F.did(f"「{t}」を押した")
            elif pg == "write":
                F.snap()                                       # 「書けるか確かめる」のボタンは無い（7e9ad2e）。「書く」を押すと、アプリが確かめてから続けて書く
                if os.environ.get("FLOWS_ESTOP") == "estop_only":          # アプリの既定: 人が非常停止を押して書く
                    F.poller.set(emergency=1)
                    for _k in range(30):                          # 機械の見張りが非常停止を読んで、「書く」が押せるようになるまで待つ
                        F.tick(1)
                        pump(5)
                        if p.b_main.isEnabled():
                            break
                    F.did("（人が非常停止を押した）")
                t = p.b_main.text()
                p.b_main.click()
                idle(p)
                F.did(f"「{t}」を押した")
            elif pg == "fssb":                      # フルクロ: 差した口を選ぶ（練習では 1番から順）
                F.snap()
                for port, c in enumerate(list(p.fssb_combos), start=1):
                    p._set_fssb(c, port)
                    pump(10)
                F.did("差した口を選んだ（練習の値）")
                F.snap()
                t = p.b_main.text()
                p.b_main.click()
                idle(p)
                F.did(f"「{t}」を押した")
            elif pg == "power":
                if os.environ.get("FLOWS_ESTOP") == "estop_only" and getattr(F, "mstate", "") != "estop":
                    F.poller.set(emergency=0)                      # 書き終えたら、人が非常停止を戻す
                    F.tick(2)
                    F.did("（人が非常停止を戻した）")
                if os.environ.get("FLOWS_M1815_AFTER"):             # 電源を入れ直す前に、人が機械で 1815 を手で変えて、DS0300 も消した形
                    for _k in range(1, 7):
                        F.lib.m.set_param(1815, f"A{_k}", os.environ["FLOWS_M1815_AFTER"])
                    F.lib.m.alarms = [a for a in F.lib.m.alarms if a[0] != 300]
                    F.did("機械で 1815 を " + os.environ["FLOWS_M1815_AFTER"] + " に手で変え、DS0300 を消した")
                if not p.b_main.isEnabled():
                    raise Stuck("書いたあとの頁で「次へ」が押せません: " + p.lbl_title.text() + " / " + p.lbl_text.text())
                t = p.b_main.text()
                p.b_main.click()
                idle(p)
                F.did(f"「{t}」を押した")
                if os.environ.get("FLOWS_DS_AFTER_POWER"):          # 電源を入れ直したら、測る軸に DS0300 が出ている形（原点が決まっていない）
                    F.lib.m.alarms = [a for a in F.lib.m.alarms if a[0] != 300] + [(300, 10, int(os.environ["FLOWS_DS_AFTER_POWER"]), "APC ALARM: NEED REF RETURN")]
                    F.did("電源を入れ直したあと、機械に DS0300 が出た")
                last = ""
            elif pg == "prog":
                if p.prog_sent:
                    t = p.b_main.text()
                    p.b_main.click()
                    pump(15)
                    F.did(f"「{t}」を押した")
                    continue
                if prog_choice and getattr(p.prog_plan, "get", None) and p.prog_plan.get("choice") != prog_choice:
                    was_choice = p.prog_plan.get("choice")
                    p._prog_choice_changed(prog_choice)
                    pump(15)
                    idle(p)
                    F.did(f"送るプログラムの選びを変えた（{ {'division': '分割だけ', 'repeat': '再現性だけ', 'one': '1本にまとめる'}.get(prog_choice, prog_choice) }。前は {was_choice}）")
                    F.snap()

                def gate(m):
                    F.modal_handler = gate                 # 続けて別の窓が出ることがある（送ったあと終わるまで受ける）
                    if not hasattr(m, "chk"):               # 「機械にある O7900 は消えて…入れ替えますか」などの確かめ
                        texts = [x.text() for x in m.findChildren(QtWidgets.QLabel) if x.text()]
                        btns = [b for b in m.findChildren(QtWidgets.QPushButton)]
                        go = next((b for b in btns if any(k in b.text() for k in ("入れ替える", "はい", "送る", "OK"))), None)
                        F.snap(wd=m, tag="_窓", name="確かめの窓: " + (texts[0].splitlines()[0] if texts else m.windowTitle()))
                        F.did(f"「{go.text() if go else '閉じる'}」を押した（{' '.join(texts)[:60]}）")
                        say(f"　（窓の全文: {' | '.join(texts)[:300]}）")
                        (go.click() if go else m.reject())
                        return
                    F.snap(wd=m, tag="_窓", name="2軸テーブル: 測らない軸の確認（窓）")
                    on = m.chk.isVisible()
                    if on:
                        m.chk.setChecked(True)
                        pump(6)
                        F.snap(wd=m, tag="_窓_チェック後", name="2軸テーブル: 測らない軸の確認（窓。チェックを入れたあと）")
                    F.did(("「" + m.chk.text() + "」にチェックを入れて" if on else "") + f"「{m.b_go.text()}」を押した")
                    m.b_go.click()
                F.modal_handler = gate
                if not p.b_main.isEnabled():
                    raise Stuck("プログラムの頁で「送る」が押せません: " + p.lbl_msg.text())
                t = p.b_main.text()
                F.did(f"「{t}」を押した（偽の機械に送って、読み戻して確かめる）")
                p.b_main.click()
                idle(p, 90)
                F.modal_handler = None
                last = "" if p.page != "prog" or p.prog_sent else last
            elif pg in ("dprog", "mprog") and not os.environ.get("FLOWS_NOSNAP"):                     # 駆動装置・つながない道の最後の頁（見せる頁。ここで写して終わる）
                F.snap(name={"dprog": "駆動装置のプログラムを選ぶ頁", "mprog": "つながない道: プログラムを画面で見て手で打つ頁"}[pg])
                return
            elif pg == "mparams":                       # 機械につながない: 画面のパラメータを手で打つ。「打った」に印を付けて進む
                for cb in p.findChildren(QtWidgets.QCheckBox):
                    if cb.isVisible() and cb.isEnabled() and not cb.isChecked():
                        cb.click()
                pump(6)
                F.snap()
                if not p.b_main.isEnabled():
                    raise Stuck("手で打つパラメータの頁で「全部打ちました」が押せません")
                t = p.b_main.text()
                p.b_main.click()
                pump(15)
                F.did(f"「{t}」を押した")
            elif pg == "mprog":                         # 機械につながない: 動かす軸を選び、プログラムを手で打つ
                if getattr(p, "_mp_axis_btns", None) and not getattr(p, "_prog_axis", ""):
                    next(iter(p._mp_axis_btns.values())).click()
                    pump(10)
                for cb in p.findChildren(QtWidgets.QCheckBox):
                    if cb.isVisible() and cb.isEnabled() and not cb.isChecked():
                        cb.click()
                pump(6)
                F.snap()
                if not p.b_main.isEnabled():
                    raise Stuck("手で打つプログラムの頁で「全部打ちました」が押せません: " + p.lbl_text.text())
                t = p.b_main.text()
                p.b_main.click()
                pump(15)
                F.did(f"「{t}」を押した")
            elif pg == "dprog":                         # 駆動装置: エリア → 入っているプログラムを選ぶ
                bs = [b for b in p.findChildren(QtWidgets.QPushButton) if b.isVisible() and b.isCheckable() and b.isEnabled()]
                if bs and not getattr(p, "_dp_area", ""):
                    bs[0].click()
                    pump(10)
                rbs = [r for r in p.findChildren(QtWidgets.QRadioButton) if r.isVisible() and r.isEnabled()]
                if rbs and not getattr(p, "_dp_program", 0):
                    rbs[0].click()
                    pump(10)
                F.snap()
                if not p.b_main.isEnabled():
                    raise Stuck("駆動装置のプログラムの頁で「測る準備へ」が押せません: " + " | ".join(x.text()[:60] for x in p.right_w.findChildren(QtWidgets.QLabel) if x.isVisible())[:300])
                t = p.b_main.text()
                p.b_main.click()
                pump(15)
                F.did(f"「{t}」を押した")
            else:
                raise Stuck(f"知らない頁: {pg}")
        raise Stuck("機械に入れる画面が終わりません")

    def fill_fields(F):
        d, w = F.d, F.w
        no = getattr(F, "machine_no", "") or "50015213"
        w.e_machine.setText(no)
        w.e_operator.setText("試験")
        w.e_temp.setText("20")
        pump(10)
        d._refresh()
        same = "機番は伝票番号と同じ " if getattr(F, "machine_no", "") else "機番 "
        F.did(f"機番・名前・温度を入れた（{same}{no}／名前 試験／温度 20）")
        txt, _i = F.press_next()
        F.did(f"「{txt}」を押した")

    def machine_h(did, pre=None, **state):
        def h(F):
            if pre:
                F.poller.set(**pre)
            F.did("（機械の案内の頁）")
            F.poller.set(**state)
            sid0, i0 = F.sid, F.d.i
            F.tick(5)
            if F.d.i != i0:
                F.did(f"{did} → 機械の様子を読んで、自動で次の頁へ進んだ")
                return
            bm = getattr(F.d, "b_manual", None)
            if bm is not None and not bm.isVisible():
                F.d._entered_at -= 9999                    # 機械が見えないまま待った体（しばらく待つと、人が押すボタンが出る）
                F.tick(5)
            if bm is not None and bm.isVisible() and bm.isEnabled():
                bm.click()
                pump(8)
                F.did("（機械から読めないので）「終わったら、ここを押してください」を押した")
            txt, _i = F.press_next()
            F.did(f"{did} → 「{txt}」を押した")
        return h

    def press_h(did):
        def h(F):
            F.tick(2)
            txt, _i = F.press_next()
            F.did(f"{did}「{txt}」を押した")
        return h

    def manual_go(F, did):
        """機械につながない道: 機械から読めないので、人が「やりました」を押して進める。"""
        F.did("（機械の案内の頁）")
        F.tick(3)
        bm = getattr(F.d, "b_manual", None)
        if bm is not None and bm.isVisible() and bm.isEnabled():
            bm.click()
            pump(8)
        txt, _i = F.press_next()
        F.did(f"{did} → 「{txt}」を押した（機械につながないので、人が押す）")

    def run_start1(F):
        if not F.poller.online:
            return manual_go(F, "緑の起動ボタンを押した（振り動作）")
        F.did("（機械の案内の頁）")
        F.poller.set(run=3)
        F.tick(3)
        F.poller.set(run=2)                           # 振りが終わって M00 で止まった
        F.tick(5)
        F.did("緑の起動ボタンを押した（振り動作→M00で止まる） → 機械の様子を読んで、自動で次の頁へ進んだ")

    def run_start2(F):
        if not F.poller.online:
            return manual_go(F, "もう一度、緑の起動ボタンを押した")
        F.did("（機械の案内の頁）")
        F.poller.set(run=3)
        F.tick(5)
        F.did("もう一度、緑の起動ボタンを押した（運転が始まった） → 機械の様子を読んで、自動で次の頁へ進んだ")

    def do_measure(F, n_first=12):
        """測っています: 偽の表示器の値を取り込んで、最後まで。終わると結果の頁へ。"""
        w, d = F.w, F.d
        if w.seq is None:
            raise Stuck("取込が始まっていません（測定を始められていません）")
        for _ in range(n_first):
            w.take_manual()
        try:
            w.better.tick()
        except Exception:
            pass
        d._refresh()
        F.snap()
        F.did("（偽の表示器の値が入ってくる）")
        while w.seq is not None and not w.seq.done():
            w.take_manual()
        pump(10)
        F.poller.set(run=0)                           # 測り終わったら、機械の運転も止まる（台本が止め忘れて、帯が「運転中」のまま写っていた）
        F.tick(3)
        d._pending_next = False
        d._after_measuring()
        pump(10)

    def save_h(F):
        t = click(F, "保存する")
        pump(20)
        F.did(f"「{t}」を押した")
        F.snap()
        txt, _i = F.press_next()
        F.did(f"「{txt}」を押した")

    def axis_off_h(F):
        other = list(F.d._axis_gate_other() or [])
        machine_h("測らない軸（" + "・".join(f"{a}軸" for a in other) + "）のスイッチを「取り外し」の向きにした", detached=other)(F)

    def backlash_h(F):
        axes = [str(a).upper()[:1] for a in (F.d._all_ctx().get("ws_axes") or [])]
        F.poller.set(backlash={a: {"1851": 12, "1852": 12} for a in axes})
        F.tick(5)
        F.snap(did="機械を読んだ: 1851・1852 が 0 ではない（12）")
        F.poller.set(backlash={a: {"1851": 0, "1852": 0} for a in axes})
        F.tick(5)
        F.snap(did="（0 を書いて読み戻した体）機械の値が 0 になった")
        txt, _i = F.press_next()
        F.did(f"「{txt}」を押した")

    def post_handlers():
        return {
            "ws_backlash": backlash_h,
            "axis_on": machine_h("操作盤の「軸取り外し」で、使う軸を有効の向きにした（練習の機械は、測らない軸も有効のままです。あとの頁で取り外します）", detached=[]),
            "fields": lambda F: fill_fields(F),
            "dial_mem": machine_h("つまみを「メモリ運転」に合わせた", aut=1),
            "prog_select": press_h("プログラムを①→②→③で呼び出した → "),
            "override": press_h("早送りのつまみを 25% に合わせた → "),
            "axis_off": axis_off_h,
            "start1": run_start1,
            "counter0": press_h("表示器のゼロセットを押して 0 にした → "),
            "start2": run_start2,
            "measuring": lambda F: do_measure(F),
            "result": save_h,
        }

    def register_only(F):
        """保存後の頁の「この測定条件で登録する」を押す（登録した知らせまで写す）。"""
        F.snap()
        t = None
        for key in ("この測定条件で登録", "再現性を、登録に足す"):       # 分割がまだなら「で登録する」、分割は登録済みで再現性だけなら「登録に足す」
            try:
                t = click(F, key)
                break
            except Stuck:
                continue
        if t is None:
            F.did("（登録のボタンは出ていない: 登録済みの測り方のため）")
            return
        pump(20)
        F.did(f"「{t.split('（')[0]}」を押した")

    def register_and_show(F, label="この測定条件で登録", tilt=True):
        """保存後の頁の「この測定条件で登録する」を押す → 登録済みの表示 → 種類別の表（登録されたもの）を写す。"""
        register_only(F)
        F.snap()
        model = F.w.e_model.text().strip()

        def table(m):
            F.snap(wd=m, tag="_表", name=f"種類別の表（{model}）: 登録したあとの中身（窓。{m.tabs.tabText(m.tabs.currentIndex())}の表）")
            other = 1 - m.tabs.currentIndex() if m.tabs.count() == 2 else None
            if other is not None:
                m.tabs.setCurrentIndex(other)
                pump(10)
                F.snap(wd=m, tag="_表2", name=f"種類別の表（{model}）: 登録したあとの中身（窓。{m.tabs.tabText(other)}の表）")
            F.did("（登録した内容が、表に入っている）。窓を閉じた")
            m.reject()
        F.modal_handler = table
        F.did("「種類別にまとめて登録…」を開いて、表を見た")
        F.w.easy_open_kind_conditions(model, tilt=tilt)
        pump(10)

    # ------------------------------------------------------------------ 流れ1
    def flow1():
        F = Flow("流れ1", "受注伝票番号あり・登録なし・2軸の傾斜だけ測る → 再現性も測る → 分割と再現性をセットで登録")
        made.append(F)
        F.open()
        try:
            walk_front(F)
            p = panel(F)
            seiban_in(F, p, os.environ.get("FLOW1_SEIBAN", "50013149"))
            F.snap()
            if p.two_axis():
                p._measure_pick(True)
                pump(10)
                F.did("「傾斜を測る」を押した")
                F.snap()
                p._connect_pick(True)
                pump(10)
                F.did("「両方つなぐ（2軸）」を押した（傾斜だけ測るが、両軸を動かせる状態にする）")
            F.snap()
            wizard_drive(F)
            F.poller.set(aut=0, run=0, emergency=0, detached=[])
            drive(F, post_handlers(), ("finish",))
            F.snap()
            register_only(F)                       # 傾斜の分割の測定条件を登録（ここで登録しておくと、再現性のあとで1組になる）
            F.snap()
            # 続けて再現性も測る（保存後の表の「▶ 次はこれ」）
            F.did("「▶ 次はこれ」（傾斜再現性）を押した（同じ製品で再現性へ。製品・号機は前回のものが選んであり、つないで確かめ直してから再現性のプログラムを送る）")
            click(F, "次はこれ")
            pump(30)
            F.poller.set(aut=0, run=0)
            wizard_drive(F, prog_choice="repeat")
            drive(F, post_handlers(), ("finish",))
            F.snap()
            register_and_show(F)
        finally:
            F.close()
        return F

    def flow3():
        """仮モーター: 伝票番号から入り、社内の仮モーターを言って、リストから選ぶ（2026-12-13 利用者）。"""
        import os
        F = Flow("流れ3", "受注伝票番号あり・2軸の傾斜を測る・製品のモーターの代わりに社内の仮モーターを付けて回す（リストから選ぶ）")
        made.append(F)
        F.open()
        try:
            walk_front(F)
            p = panel(F)
            seiban_in(F, p, os.environ.get("FLOW3_SEIBAN", "50013149"))
            p = panel(F)                                  # 「何で回しますか」から進むと窓の中の画面が作り直されることがある。古い p を触らない（QScrollArea already deleted）
            F.snap()
            if p.two_axis():
                p._measure_pick(True)
                pump(10)
                F.did("「傾斜を測る」を押した")
                F.snap()
                p._connect_pick(True)
                pump(10)
                F.did("「両方つなぐ（2軸）」を押した")
            F.snap()
            no = os.environ.get("FLOW3_MOTOR", "293")
            F.snap()
            wizard_drive(F, temp={"傾斜": no, "回転": no} if not p.two_axis() else {"傾斜": no})
            F.poller.set(aut=0, run=0, emergency=0, detached=[])
            drive(F, post_handlers(), ("finish",))
            F.snap()
        finally:
            F.close()
        return F

    def flowx(name, title, seiban, how="unit", motor="293"):
        F = Flow(name, title)
        made.append(F)
        F.open()
        try:
            walk_front(F)
            p = panel(F)
            seiban_in(F, p, seiban)
            p = panel(F)
            F.snap()
            if p.two_axis():
                p._measure_pick(True)
                pump(10)
                F.did("「傾斜を測る」を押した")
            F.snap()
            F.snap()
            wizard_drive(F, both=False, how=how, temp={"傾斜": motor, "回転": motor} if how == "temp" else None)
            F.poller.set(aut=0, run=0, emergency=0, detached=[])
            drive(F, post_handlers(), ("finish",))
            F.snap()
        finally:
            F.close()
        return F

    def flow4(): return flowx("流れ4", "回転1軸の製品・社内の号機＋製品のモーター（回転だけ測る）", "50099999")
    def flow5(): return flowx("流れ5", "傾斜1軸の製品・社内の号機＋製品のモーター（傾斜の作業標準つき）", "50015114")
    def flow6(): return flowx("流れ6", "回転1軸の製品・駆動装置（社内の号機を使わない）", "50099999", how="drive")
    def flow7(): return flowx("流れ7", "回転1軸の製品・そのほか（機械にもう入っている・客先・ファナック以外。メルダス等）", "50099999", how="other")

    made = []

    # ------------------------------------------------------------------ 道の表（2026-12-25）: 製品×回す物×種類×測る物を、最初の頁から保存まで通して記録する
    def road(tag, seiban, how, kind, prog_choice, tilt, chain=False, mstate=""):
        """1本の道。結果は (ok か, 通った頁の数, 止まった理由, 二度出た頁)。写真は撮らない。"""
        F = Flow(tag, tag)
        F.tilt_road = tilt
        F.mstate = mstate
        reason, ok = "", False
        F.open()
        _al = {"ds0300": ("DS0300", "APC ALARM: NEED ZRN"), "ds0306": ("DS0306", "APC ALARM: BATTERY ZERO"), "sw0100": ("SW0100", "PARAMETER ENABLE SWITCH ON"),
               "vanish": ("DS0300", "APC ALARM: NEED ZRN"), "pw0000": ("PW0000", "POWER MUST BE OFF"), "battery": ("DS0306", "APC ALARM: BATTERY VOLTAGE 0")}.get(mstate)
        if _al:
            F.poller.alarm_list = ({"code": _al[0], "text": _al[1], "type": 0, "no": int(_al[0][2:]), "axis": 1},)
            F.poller.vanish_after = 8 if mstate == "vanish" else 0
            F.poller.set(alarm_list=F.poller.alarm_list)
        if mstate == "estop":
            F.poller.set(emergency=1)
        if mstate:
            F.tick(4)
            try:
                _txt = [F.d.b_alarm.text(), (F.d.st or {}).get("online"), (F.d.st or {}).get("emergency"), [a.get("code") for a in ((F.d.st or {}).get("alarms") or [])]]
            except Exception as _e:                             # noqa: BLE001
                _txt = ["読めない", repr(_e)]
            say(f"　（機械の状態 {mstate}: 画面のアラーム札/つながり/非常停止/アラーム = {_txt}）")
        try:
            walk_front(F)
            p = panel(F)
            seiban_in(F, p, seiban)
            p = panel(F)
            F.snap()
            if p.two_axis():
                if getattr(p, "measure_btns", None):
                    p._measure_pick(bool(tilt))
                    pump(10)
            F.snap()
            temp_ = {"傾斜": "293", "回転": "293"} if how == "temp" else None
            stages = 0
            while True:
                stages += 1
                wizard_drive(F, both=False, how=how, kind=kind, prog_choice=prog_choice, temp=temp_, chain=chain and stages == 1)
                F.poller.set(aut=0, run=0, emergency=(1 if mstate == "estop" else 0), detached=[])
                drive(F, post_handlers(), ("finish", "rz_return"))
                F.snap()
                rz = getattr(F.d, "rz", None)
                if F.sid == "finish" and rz is not None and not rz.is_last and stages < 4:
                    F.did("「" + F.press_next()[0] + "」を押した（つぎの工程へ）")
                    pump(20)
                    continue
                if F.sid == "rz_return" and stages < 5:
                    F.did("「" + click(F, "もどさない") + "」を押した（フルへもどさない）") if False else None
                    try:
                        F.d._rz_return_no()
                    except Exception:
                        F.d._rz_return_yes()
                    pump(20)
                    drive(F, post_handlers(), ("finish",))
                break
            ok = F.sid == "finish"
            if ok and os.environ.get("FLOWS_SECOND"):       # 2台目: 1台目を保存したあと「つぎの1台へ」→ 機番を入れ直して、もう一度終わりまで。前の機番・末尾が残らないかを見る
                h = F.d.host
                first = (h.e_machine.text(), h.suffix_sel.suffix(), F.d.ctx.get("saved_path", ""))
                F.did(f"1台目の機番「{first[0]}」末尾「{first[1]}」保存先「{first[2]}」を保存した。「つぎの1台へ」を押す")
                F.d._rz_next_unit()
                pump(20)
                say(f"　（2台目の始まり: 機番欄「{h.e_machine.text()}」・末尾「{h.suffix_sel.suffix()}」・今の頁 {F.page_name()}）")
                if h.e_machine.text().strip() and h.e_machine.text().strip() == first[0]:
                    raise Stuck("2台目の機番欄に、1台目の機番が残っている: " + first[0])
                drive(F, post_handlers(), ("finish", "rz_return"))
                ok = F.sid == "finish"
                say(f"　（2台目の終わり: 機番欄「{h.e_machine.text()}」・末尾「{h.suffix_sel.suffix()}」・保存先「{F.d.ctx.get('saved_path', '')}」・頁 {F.page_name()}）")
            if not ok:
                reason = "終わりの頁まで届かない: " + F.page_name()
        except Stuck as e:
            reason = "止まった: " + str(e)[:900]
        except Exception as e:                       # noqa: BLE001
            reason = f"落ちた: {type(e).__name__}: {str(e)[:120]}"
        pages = []
        for c in F.cards:                            # 同じ頁を続けて撮ったものは1つに数える（二度聞きは、別の頁を挟んでもう一度出たもの）
            nm = c["page"].replace("製品の設定と測定プログラムを機械に入れる（中の頁: ", "中:").rstrip("）")
            if "（窓" in nm or nm.startswith("確かめの窓"):          # 確かめの小さい窓は頁ではない
                continue
            if not pages or pages[-1] != nm:
                pages.append(nm)
        dup = sorted({n for n in pages if pages.count(n) > 1})
        n_pages = len(pages)
        F.seq = " > ".join(pages)
        try:
            F.close()
        except Exception:
            pass
        road.last_seq = F.seq
        return ok, n_pages, reason, dup

    def matrix():
        rows = []
        prods = (("回転1軸 50099999", "50099999", False), ("傾斜1軸 50015114", "50015114", True),
                 ("2軸・傾斜を測る 50013149", "50013149", True), ("2軸・回転を測る 50013149", "50013149", False))
        n = 0
        for pn, no, tilt in prods:
            for how in ("unit", "temp", "drive", "other"):
                for kind in ("セミ・モーター", "フル・スケール付き"):
                    for pc in ("division", "one", "two"):
                        n += 1
                        rows.append((n, pn, no, how, kind, pc, tilt, False))
        for pn, no, tilt in prods:                          # 続けて測る道（フル→セミ）
            for how in ("unit", "temp", "other"):
                for pc in ("division", "one"):
                    n += 1
                    rows.append((n, pn + "【フル→セミ続け】", no, how, "フル・スケール付き", pc, tilt, True))
        for pn, no, tilt in prods[:2]:                      # 機械の状態（アラームが出たまま・途中で消える・非常停止のまま・号機が分からない）
            for how in ("unit", "temp"):
                for ms in ("ds0300", "ds0306", "sw0100", "vanish", "estop"):
                    n += 1
                    rows.append((n, pn + f"【機械:{ms}】", no, how, "セミ・モーター", "division", tilt, False, ms))
        if os.environ.get("FLOWS_CUSTOM"):                 # 1道だけ: 製品番号:how:種類:測る物:傾斜(0/1):続け(0/1):機械の状態
            a = (os.environ["FLOWS_CUSTOM"].split(":") + [""] * 7)[:7]
            rows = [(901, "試験用 " + a[0], a[0], a[1], a[2], a[3], a[4] == "1", a[5] == "1", a[6])]
        return rows

    def run_matrix():
        sel = os.environ.get("FLOWS_ROADS", "")
        a, b = (sel.split(":") + ["", ""])[:2] if sel else ("", "")
        rows = matrix()
        rows = rows[int(a or 0):int(b or len(rows))]
        res = out / f"道の表_{(a or '0')}-{(b or 'end')}.tsv"
        with open(str(res), "w", encoding="utf-8") as fh:
            for n, pn, no, how, kind, pc, tilt, *ch in rows:
                try:
                    ok, np_, reason, dup = road(f"道{n:03d}", no, how, kind, pc, tilt, bool(ch and ch[0]), (ch[1] if len(ch) > 1 else ""))
                except Exception as e:                # noqa: BLE001
                    ok, np_, reason, dup = False, 0, f"道具が落ちた: {type(e).__name__}: {str(e)[:120]}", []
                line = "\t".join([str(n), pn, how, kind, pc, "通った" if ok else "止まった", str(np_), reason, "／".join(dup), getattr(road, "last_seq", "")])
                fh.write(line + "\n")
                fh.flush()
                say(line)

    def compose(F):
        """番号つきの一覧にまとめる: 1枚ずつ（番号・頁の名前・何を押したか・写真）を縦に並べて、3枚ずつ1ページに。
        <出力>/<流れ名>_一覧_01.png …（順番に見る用）と <流れ名>.pdf（同じものを1つにまとめたもの）。"""
        W, PAD, IMG_W, IMG_MAX_H = 1500, 24, 1452, 760
        per_page = 3
        font_b = QtGui.QFont("Yu Gothic UI", 20)
        font_b.setBold(True)
        font_t = QtGui.QFont("Yu Gothic UI", 15)
        pages = []
        cards = F.cards
        for p0 in range(0, len(cards), per_page):
            chunk = cards[p0:p0 + per_page]
            cells = []
            for c in chunk:
                img = QtGui.QImage(str(c["file"]))
                sc = min(IMG_W / max(1, img.width()), IMG_MAX_H / max(1, img.height()), 1.0 if img.width() < 1200 else 9.9)
                img = img.scaled(int(img.width() * sc), int(img.height() * sc), QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
                did = c["did"] or "（この頁は、見せるだけ。押す所は次の頁で）"
                fm = QtGui.QFontMetrics(font_t)
                r = fm.boundingRect(0, 0, W - 2 * PAD - 20, 2000, QtCore.Qt.TextWordWrap, "▶ " + did)
                head_h = 56 + r.height() + 18
                cells.append((c, img, head_h, r.height()))
            H = sum(hh + im.height() + 28 for _c, im, hh, _rh in cells) + PAD
            page = QtGui.QImage(W, max(H, 400), QtGui.QImage.Format_RGB32)
            page.fill(QtGui.QColor("#FFFFFF"))
            pt = QtGui.QPainter(page)
            pt.setRenderHint(QtGui.QPainter.TextAntialiasing, True)
            y = PAD // 2
            for c, img, hh, rh in cells:
                pt.fillRect(PAD, y, W - 2 * PAD, hh, QtGui.QColor("#EEF2F7"))
                pt.setPen(QtGui.QColor("#0F3D2E"))
                pt.setFont(font_b)
                pt.drawText(PAD + 12, y + 38, f"{F.tag}　No.{c['n']:03d}　{c['page']}")
                pt.setPen(QtGui.QColor("#1F2937"))
                pt.setFont(font_t)
                pt.drawText(QtCore.QRect(PAD + 12, y + 52, W - 2 * PAD - 24, rh + 8), QtCore.Qt.TextWordWrap, "▶ " + (c["did"] or "（この頁は、見せるだけ。押す所は次の頁で）"))
                y += hh
                pt.drawImage(PAD + (IMG_W - img.width()) // 2, y, img)
                pt.setPen(QtGui.QPen(QtGui.QColor("#94A3B8"), 2))
                pt.drawRect(PAD + (IMG_W - img.width()) // 2, y, img.width(), img.height())
                y += img.height() + 28
            pt.end()
            pages.append(page)
        for i, pg in enumerate(pages, 1):
            pg.save(str(out / f"{F.tag}_一覧_{i:02d}.png"))
        # PDF（同じページを順に）
        from PySide6.QtGui import QPdfWriter, QPageSize, QPageLayout
        pdf = QPdfWriter(str(out / f"{F.tag}.pdf"))
        pdf.setResolution(100)
        pdf.setPageSize(QPageSize(QtCore.QSizeF(W / 100 * 25.4, 2300 / 100 * 25.4), QPageSize.Millimeter))
        pdf.setPageMargins(QtCore.QMarginsF(0, 0, 0, 0))
        pt = QtGui.QPainter(pdf)
        for i, pg in enumerate(pages):
            if i:
                pdf.newPage()
            pt.drawImage(0, 0, pg)
        pt.end()
        say(f"[{F.tag}] 一覧: {len(F.cards)} 枚 → {len(pages)} ページ（{F.tag}_一覧_01.png ～ / {F.tag}.pdf）")

    # ------------------------------------------------------------------ 流れ2
    def click_acc(F, acc):
        for b in F.d.findChildren(QtWidgets.QPushButton):
            if b.isVisible() and b.isEnabled() and (b.accessibleName() == acc or (acc.startswith("次に") and acc.endswith("を測る") and b.accessibleName().startswith("次に") and acc[2:-3] in b.accessibleName())):
                t = b.text()
                b.click()
                pump(10)
                return t
        raise Stuck(f"「{acc}」のボタンが見つかりません（頁: {F.page_name()}）")

    def flow2():
        import os
        import time
        F = Flow("流れ2", "伝票番号なし・型式だけ（型式でさがす）・登録なしの2軸・傾斜と回転の両軸を測る → 最後に登録")
        made.append(F)
        F.open()
        try:
            walk_front(F)
            p = panel(F)
            F.snap()
            q = os.environ.get("FLOW2_MODEL", "TWA-160")
            p._render()
            pump()
            if getattr(p, "page", "") == "how":
                p._main()
                pump(10)
            p.e_kata.setText(q)
            p._kata_search()
            t0 = time.time()
            while getattr(p, "_kata_busy", False) and time.time() - t0 < 900:
                pump(4)
            pump(10)
            F.did(f"伝票番号は入れず、型式 {q} を入れて「型式でさがす」を押した")
            F.snap()
            cards = [b for b in p.findChildren(QtWidgets.QPushButton) if b.objectName().startswith("kata") and b.isEnabled()]
            if not cards:
                raise Stuck(f"型式 {q} の候補の札が出ません: " + " / ".join(x.text() for x in p.findChildren(QtWidgets.QLabel) if "型式" in x.text())[:200])
            t = cards[0].text().splitlines()[0]
            cards[0].click()
            pump(30)
            F.did(f"候補の札を押した（{t}）")
            F.snap()
            if p.two_axis():
                p._measure_pick(True)
                pump(10)
                F.did("「傾斜を測る」を押した（まず傾斜から。回転はあとで続けて測る）")
                F.snap()
                p._connect_pick(True)
                pump(10)
                F.did("「両方つなぐ（2軸）」を押した")
            F.snap()
            wizard_drive(F)
            F.poller.set(aut=0, run=0, emergency=0, detached=[])
            drive(F, post_handlers(), ("finish",))
            F.snap()
            register_only(F)
            F.snap()
            F.did("「▶ 次はこれ」（傾斜再現性）を押した（同じ製品・同じ号機で、再現性のプログラムを送り直して測る）")
            click_acc(F, "次に傾斜再現性を測る")
            pump(30)
            F.poller.set(aut=0, run=0)
            wizard_drive(F, prog_choice="repeat")
            drive(F, post_handlers(), ("finish",))
            F.snap()
            register_and_show(F, tilt=False)
        finally:
            F.close()
        return F

    def flow8():
        F = Flow("流れ8", "「測る」でレニショー（CARTO）を選ぶ（傾斜）")
        made.append(F)
        F.open()
        try:
            d = F.d
            F.snap()
            F.did("「測る」のタイルを押した")
            d._start_flow("measure")
            pump(10)
            while F.sid != "meter":
                F.snap()
                txt, i0 = F.press_next()
                F.did(f"「{txt}」を押した")
                if d.i == i0:
                    raise Stuck(f"頁が進みません: {F.page_name()}")
            F.snap()
            F.did("「レニショー（CARTO）で測る」を押した")
            d._pick_meter("carto")
            pump(10)
            p = panel(F)
            seiban_in(F, p, os.environ.get("FLOW1_SEIBAN", "50013149"))
            F.snap()
            if p.two_axis():
                p._measure_pick(True)
                pump(10)
                F.snap()
                p._connect_pick(True)
                pump(10)
            F.snap()
            wizard_drive(F)
            F.poller.set(aut=0, run=0, emergency=0, detached=[])
            drive(F, post_handlers(), ("ws_after",))
            F.snap()
        finally:
            F.close()
        return F

    def flow9():
        F = Flow("流れ9", "センタハイト（いまセミクロから。しくみの説明つき）")
        made.append(F)
        F.open()
        try:
            d = F.d
            F.snap()
            F.did("「センタハイトを測る」のタイルを押した")
            d._start_flow("center")
            pump(10)
            for _ in range(20):
                F.snap()
                if F.sid == "ch_state":
                    F.did("「いまセミクロ」を押した")
                    d._pick_center_state("semi")
                    pump(10)
                    continue
                if F.sid == "ch_restore":
                    break
                txt, i0 = F.press_next()
                F.did(f"「{txt}」を押した")
                if d.i == i0:
                    raise Stuck(f"頁が進みません: {F.page_name()}")
        finally:
            F.close()
        return F

    try:
        only = __import__("os").environ.get("FLOWS_ONLY", "")
        flows_done = []
        if only == "M":
            run_matrix()
            return code[0]
        for fn, key in ((flow1, "1"), (flow2, "2"), (flow3, "3"), (flow4, "4"), (flow5, "5"), (flow6, "6"), (flow7, "7"), (flow8, "8"), (flow9, "9")):
            if only and key not in only.split(","):
                continue
            try:
                flows_done.append(fn())
            except Exception:
                say("★ 途中で止まりました:\n" + traceback.format_exc())
                code[0] = 1
    finally:
        for fl in made:
            try:
                compose(fl)
            except Exception:
                say('★ 一覧の作成で失敗:\n' + traceback.format_exc())
                code[0] = 1
        shutil.rmtree(str(work), ignore_errors=True)
    return code[0]
