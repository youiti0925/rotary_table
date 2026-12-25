# -*- coding: utf-8 -*-
"""はじめてモードの「連続測定（フルクロ → セミクロ）」の画面側（EasyModeDialog に混ぜて使う）。

決まりごとは renzoku.py（Qt なし）。ここは、帯の画面・押したときの動きだけ。
機械に書くのは、今までの「機械に入れる」画面（人が確かめて押す）だけ。ここからは書かない。
流れ（1台ぶん）:
  測る予定 → 先にどちらか選ぶ → 〔機械に入れる → 電源・原点〕 → 測る → 保存
  → 次の工程の案内（切り替える） → … → 最後に、フルへもどすか選ぶ → 次の1台（載せ替え）
"""
import re

from PySide6 import QtCore, QtWidgets

from . import easy_art, easy_flow, easy_switch as ES, sent_programs
from . import renzoku as RZ
from .easy_flow import STEPS, INDEX

RZ_CTX_RESET = dict(rz_once={}, rz_how="", rz_planned=False, rz_unit=1, rz_pos=0, rz_skip_write=False, rz_return_mode=False, rz_return_done=False, rz_seiban="",
                    rz_return_answered=False, rz_first=None, rz_first_user=False, rz_semi=False, rz_choice=None,
                    rz_machine=None, rz_machine_note="", rz_prev_model="", rz_center=False, rz_center_done=False, rz_center_back=False, rz_ctrl="one")
SWITCH_TEXT = "書く → 電源の入れ直し → 原点 → プログラムを送る"
READY_TEXT = "切り替えの用意ができています。非常停止を押して、確認ボタンを押すだけです（途中で電源の入れ直しがあります）。"


def _short_rz(text):
    """札に出す短い形。どの工程も同じ中身（…）なら、それは「測り方」の札にもう出ているので省く（全文は札に乗せると出る）。"""
    ins = re.findall(r"（[^（）]*）", text)
    if len(ins) > 1 and len(set(ins)) == 1 and len(ins) == text.count("→") + 1:
        text = text.replace(ins[0], "")
    return text.replace("つづけて測る　", "")


class RenzokuMixin:
    # ------------------------------------------------------------ 前もって用意した切替
    def _rz_switch(self, env=None, stage=None):
        """stage（無ければ今の工程）への切替の用意が揃っていれば {"to","paths"}。無ければ None（今までの道）。
        env が無いときは案内の文のため（設定だけ見る）。"""
        try:
            if self.rz is None or self.ctx.get("connect_both") or (self.ctx.get("params") or "auto") != "auto" \
                    or self.ctx.get("other_preset"):
                return None
            if stage is None:
                if self.ctx.get("rz_return_mode"):
                    stage = RZ.STAGE_FULL
                elif self.rz.relation() == "switch":
                    stage = self.rz.current["stage"]
                else:
                    return None
            env = env or {}
            settings = env.get("settings") or self.host.settings
            root = ES.root_of(settings, env.get("switch_root") or env.get("backup_root"))
            model = self.host.e_model.text().strip()
            seiban = str(self.ctx.get("rz_seiban") or "")              # この1台で「機械に入れる」に入れた伝票番号
            if not model or not seiban:
                return None
            tilt = bool(self.host.is_tilt())                           # 今測る方（2軸: 測らない軸の記録は拾わない）
            axes = {a for k, a in (self.ctx.get("axes") or []) if (k == "傾斜") == tilt and a}
            paths = ES.find(root, model, stage, str(self.ctx.get("unit") or ""), tilt=tilt,
                            axis=axes.pop() if len(axes) == 1 else "", seiban=seiban)
            return {"to": stage, "paths": paths} if paths else None
        except Exception:
            return None

    # ------------------------------------------------------------ 状態
    def _rz_init(self):
        self.rz = None                 # いまの1台の進み具合（renzoku.Run）
        self._rz_semi_data = None      # 直前に測ったセミの傾斜分割の結果（センタハイトに使う）
        self.rz_last_machine = None    # 前の1台が終わったときの、機械の状態（順番の目安にだけ使う。飛ばす根拠にはしない）
        self.ctx.update(RZ_CTX_RESET)

    def _rz_plan(self):
        if self.flow != "measure":
            return None
        try:
            plan = self.host.easy_rz_plan()
        except Exception:
            return None
        once = self.ctx.get("rz_once") or {}
        model = self.host.e_model.text().strip() if hasattr(self.host, "e_model") else ""
        if plan is None and once.get("model") and once["model"] == model:
            # 予定の登録が無くても、今回だけ「フルクロのあと続けてセミクロ」（2026-12-12 利用者「フルクロ終わったらセミクロやるかもしれない」）
            # 予定の1行を、読んだ表の写しに足して、登録があるときと同じ決め方・確かめ方で作る（表のファイルには書かない）
            tbl = getattr(self.host, "kind_table", None) or {}
            tmp = dict(tbl)
            tmp["plan"] = list(tbl.get("plan") or []) + [{"型式": model, "回転/傾斜": "", "フルで測る": "両方",
                                                          "セミで測る": "両方", "セミの種類": once.get("semi_kind") or ""}]
            try:
                self.host.kind_table = tmp
                plan = self.host.easy_rz_plan()
            except Exception:
                plan = None
            finally:
                self.host.kind_table = tbl
            if plan is not None:
                plan["once"] = True
        return plan

    def _rz_once_fill(self):
        lay = getattr(self, "_rz_once_lay", None)
        if lay is None:
            return
        try:
            while lay.count():
                it = lay.takeAt(0)
                w = it.widget()
                if w is not None:
                    w.setParent(None)
                    w.deleteLater()
        except RuntimeError:
            return
        self._rz_once_row(lay)

    def _rz_once_row(self, lay):
        """測り方を確かめる頁: フルクロを選んだとき「このあと続けてセミクロも測る（今回だけ）」を選ぶ1行。予定の登録がある型式は出さない。"""
        try:
            if self.host.chosen_kind() != RZ.KIND_FULL:
                return
            if self.host.easy_rz_plan() is not None:
                return
        except Exception:
            return
        model = self.host.e_model.text().strip()
        cur = (self.ctx.get("rz_once") or {})
        cur_k = cur.get("semi_kind") if cur.get("model") == model else ""
        holder = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        head = QtWidgets.QLabel("フルクロのあと、続けてセミクロも測りますか？")
        head.setObjectName("rz_once_head")
        head.setStyleSheet("color:#17212B; font-size:14px; font-weight:700;")
        lay.addWidget(head)                                 # 見出しは上の行に（横にはみ出していた。2026-12-12 本物の画面）
        for label, k in (("測らない", ""), ("モーターで測る", "セミ・モーター"), ("駆動装置で測る", "セミ・駆動装置")):
            b = QtWidgets.QPushButton(("✓ " if k == cur_k else "") + label)
            b.setObjectName("rz_once_" + (k or "none"))
            b.setCursor(QtCore.Qt.PointingHandCursor)
            b.setStyleSheet("padding:4px 10px; font-size:13px;" + (" background:#E3F4EA; border:2px solid #16864C; font-weight:700;" if k == cur_k else ""))
            b.clicked.connect(lambda _c=False, kk=k: self._rz_once_pick(kk))
            row.addWidget(b)
        row.addStretch(1)
        lay.addWidget(holder)

    def _rz_once_pick(self, semi_kind):
        model = self.host.e_model.text().strip()
        self.ctx["rz_once"] = {"model": model, "semi_kind": semi_kind} if semi_kind else {}
        self.ctx.update(rz_planned=False, rz_first=None, rz_first_user=False)
        self._rz_once_fill()
        self._refresh()

    def _rz_register_semi(self, kind, ck=None):
        """登録の無い型式で続けてセミも測るとき: セミの種類で測り方を登録する流れへ。終わったらこの頁にもどり、予定を作り直す。"""
        try:
            self.host.easy_set_kind(kind)
        except Exception:
            pass
        self._cond_from_check(once=False)
        if ck:                                                # 予定が「分割＋再現性」なら、再現性の条件も登録する（初めの選びを予定に合わせる）
            self.ctx["cond_kind"] = ck
            self._enter(self.i)

    def _rz_once_cancel(self):
        self.ctx["rz_once"] = {}
        self.ctx.update(rz_planned=False, rz_first=None, rz_first_user=False)
        self._back()

    def _rz_ctx(self, c):
        """_all_ctx から呼ぶ: 連続測定に関わる値を足す。"""
        plan = self._rz_plan()
        active = bool(plan) and (len(plan["stages"]) == 2 or bool(plan["problems"]))
        c["rz_active"] = active
        c["rz_problems"] = list(plan["problems"]) if (plan and active) else []
        c["rz_order"] = self.ctx.get("rz_first") if active else None
        c["rz_pos"] = self.rz.pos if self.rz is not None else 0
        c["rz_can_return"] = bool(self.rz is not None and self.rz.can_return())
        if active:
            c["kind_missing"] = False        # 種類は、予定から自動で入れる（ここで選ばせない）
        return c

    def _rz_band(self, sid):
        """画面の上の帯: つづけて測るあいだ、いま何番目の工程かを出す。"""
        lb = getattr(self, "lbl_rz", None)
        if lb is None:
            return
        rz = self.rz
        show = rz is not None and self.flow == "measure" and sid not in ("rz_plan", "home")
        if show:
            if self.ctx.get("rz_return_mode"):
                text = "つづけて測る　最後の仕上げ：フルクロにもどしています"
            else:
                cur = rz.pos + (1 if sid in ("finish", "rz_return") else 0)           # 保存が済んだ画面では、いまの工程も済んだ印
                parts = [("✓ " if i < cur else ("● " if i == cur else "○ ")) + s["label"] for i, s in enumerate(rz.stages)]
                text = (f"{rz.unit}台目　" if rz.unit >= 2 else "つづけて測る　") + " → ".join(parts)
            lb.setToolTip(text)
            lb.setText(_short_rz(text))
            li = getattr(self, "lbl_rz_in", None)
            if li is not None:
                li.setText(text)
        # 上の「いまの様子」の札の1つとして出す（帯で1行使わない。2026-12-26 の絵）。機械に入れる画面の間も、同じ札が見える
        lb.setStyleSheet("background:#FFF4D6; color:#854D0E; border:1px solid #F0D48A; border-radius:6px; padding:2px 8px;"
                         " font-size:14px; font-weight:700;")
        lb.setVisible(bool(show))
        li = getattr(self, "lbl_rz_in", None)
        if li is not None:
            li.setVisible(False)
        if show:
            self.status.setVisible(True)
        self._pack_chips()

    def _rz_stage_label(self, st):
        return RZ.STAGE_JA[st["stage"]] if st else ""

    # ------------------------------------------------------------ 「つづけて測る予定」の画面
    def _rz_enter_plan(self):
        """この画面に入ったとき: 機械がいまフルかセミかを読む（読むだけ）。読めたら、そのまま測れる方を先の既定にする。"""
        if self.ctx.get("rz_first_user"):
            return
        self._rz_read(first_time=True)

    def _rz_read(self, first_time=False):
        plan = self._rz_plan()
        if not plan or len(plan["stages"]) < 2:
            return
        machine, note = None, ""
        if (self.ctx.get("rz_unit") or 1) >= 2 and self._rz_two_ctrl():      # つながっているのは前の号機。次の号機の状態は、つないでから読む
            note = "次の号機は未接続（検出器は読んでいません）。"
        elif self.st.get("online"):
            if self.poller is not None:
                self.poller.pause()
            try:
                r = self.host.easy_machine_loop()
            except Exception as e:
                r = {"ok": False, "stage": None, "error": str(e)}
            finally:
                if self.poller is not None:
                    self.poller.resume()
            machine = r.get("stage")
            note = "" if machine else ("機械の検出器の状態を読めませんでした" + (f"（{r.get('error')}）。" if r.get("error") else "。"))
        else:
            note = "機械に未接続（検出器は読んでいません）。"
        self.ctx["rz_machine"], self.ctx["rz_machine_note"] = machine, note
        if not self.ctx.get("rz_first_user"):
            self.ctx["rz_first"] = RZ.default_first(plan["stages"], machine or self.rz_last_machine)

    def _build_rz_plan(self):
        plan = self._rz_plan()
        if not plan:
            return
        stages = plan["stages"]
        if plan["problems"]:
            band = QtWidgets.QLabel("\n".join(plan["problems"]))
            band.setObjectName("kind_problem")
            band.setWordWrap(True)
            band.setStyleSheet("background:#FBE9E7; color:#B02A20; border:2px solid #D43A2F; border-radius:10px;"
                               " padding:8px 12px; font-size:14px; font-weight:700;")
            self.extra.addWidget(band)
        if plan["problems"] and plan.get("once"):               # 今回だけ続ける道が組めないとき: 行き止まりにせず、1回だけ測る道へ戻れる
            from . import kind_runtime as KR
            mdl = self.host.e_model.text().strip()
            have = set()
            for t in (False, True):
                have |= set(KR.kinds_for(self.host.kind_table, mdl, t))
            hold = QtWidgets.QWidget()
            hl = QtWidgets.QHBoxLayout(hold)                     # 1行にまとめる（縦に3つ並べると、下の質問が見えなくなった）
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(8)
            sty = "padding:4px 10px; font-size:13px; font-weight:700;"
            for st in stages:                                   # 登録の無い工程ごとに、その種類で測り方を登録する入口
                if st["kind"] in have:
                    continue
                rb = QtWidgets.QPushButton(f"{RZ.STAGE_SHORT[st['stage']]}を登録")
                rb.setObjectName("rz_register_" + st["stage"])
                rb.setToolTip(f"{st['kind']}の測り方を、この型式に登録します。終わるとこの頁にもどります。")
                rb.setCursor(QtCore.Qt.PointingHandCursor)
                rb.setStyleSheet(sty)
                rb.clicked.connect(lambda _c=False, k=st["kind"], c=st.get("ck"): self._rz_register_semi(k, c))
                hl.addWidget(rb)
            ob = QtWidgets.QPushButton("続けず1回だけ")
            ob.setObjectName("rz_once_cancel")
            ob.setToolTip("測り方の頁へもどります")
            ob.setCursor(QtCore.Qt.PointingHandCursor)
            ob.setStyleSheet(sty)
            ob.clicked.connect(self._rz_once_cancel)
            hl.addWidget(ob)
            hl.addStretch(1)
            self.extra.addWidget(hold)
            regs = [f"「{b.text()}」" for b in hold.findChildren(QtWidgets.QPushButton) if b.objectName().startswith("rz_register_")]
            hint = ("「次へ」を押せるようにするには、下の" + ("・".join(regs) + "で登録するか、" if regs else "") + "「続けず1回だけ」を押してください。")
            band.setText(band.text() + "\n" + hint)             # 「次へ」が灰色の理由と、押せば進むボタンを、赤い帯の中に書く（窓・押す回数は増やさない）
        if len(stages) < 2:
            return
        head = QtWidgets.QLabel(RZ.plan_line(stages))
        head.setObjectName("rz_line")
        head.setWordWrap(True)
        head.setStyleSheet("color:#17212B; font-size:14px; font-weight:700;")
        sfx = plan.get("suffix") or {}
        if sfx:                                                 # 保存名の末尾は、予定の一行に乗せると出る（画面を縦に使わない）
            head.setToolTip("保存の名前の末尾（社内の表）: " + "　".join(
                f"{RZ.STAGE_SHORT[s['stage']]}＝{sfx.get(s['stage']) or 'なし'}" for s in stages) + "（工程ごとに別の名前で保存します）")
        self.extra.addWidget(head)
        self._rz_ctrl_row()           # 大きな選び札より上に置く（150% の画面で、下に隠れて見えなかった）
        self._rz_center_row()
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(8)
        ql = QtWidgets.QLabel("先に測る方は？")                  # 絵は左に出ている。ここは字のボタンにして縦を詰める（150%の画面で収めるため）
        ql.setStyleSheet("color:#17212B; font-size:14px; font-weight:700;")
        row.addWidget(ql)
        self._rz_btns = {}
        for st in stages:
            b = QtWidgets.QPushButton(self._rz_stage_label(st) + "から")
            b.setObjectName("rz_first_" + st["stage"])
            b.setCheckable(True)
            b.setCursor(QtCore.Qt.PointingHandCursor)
            on = self.ctx.get("rz_first") == st["stage"]
            b.setChecked(on)
            b.setStyleSheet("padding:4px 10px; font-size:13px;" + (" background:#E3F4EA; border:2px solid #16864C; font-weight:700;" if on else ""))
            b.clicked.connect(lambda _c=False, k=st["stage"]: self._rz_pick_first(k))
            row.addWidget(b)
            self._rz_btns[st["stage"]] = b
        row.addStretch(1)
        self.extra.addLayout(row)             # 選ぶものは全部、説明の文より上（150%の最初の画面に入れる）
        first = next((s for s in stages if s["stage"] == self.ctx.get("rz_first")), None)
        m = self.ctx.get("rz_machine")
        unit = self.ctx.get("rz_unit") or 1
        model = self.host.e_model.text().strip()
        if m:
            line = f"機械はいま「{RZ.STAGE_JA[m]}」の状態です。"
            col = "#17212B"
        else:
            line = (self.ctx.get("rz_machine_note") or "機械の状態は、まだ読んでいません。") + " はじめはフルクロ。"
            col = "#8A6A00"
        lb = QtWidgets.QLabel(line)
        lb.setObjectName("rz_machine")
        lb.setWordWrap(True)
        lb.setStyleSheet(f"font-size:14px; font-weight:700; color:{col};")
        self.extra.addWidget(lb)
        r = QtWidgets.QPushButton("状態を読み直す（読むだけ）")
        r.setObjectName("sub")
        r.setCursor(QtCore.Qt.PointingHandCursor)
        r.setStyleSheet("padding:4px 10px; font-size:13px; font-weight:700;")
        r.clicked.connect(self._rz_reread)
        rrow = QtWidgets.QHBoxLayout()
        rrow.addWidget(r)
        rrow.addStretch(1)
        if first is not None:
            rel = RZ.relation(m, first["stage"])
            same_model = bool(unit >= 2 and model and model == self.ctx.get("rz_prev_model"))
            if unit >= 2 and self._rz_two_ctrl():
                msg, col = "別の号機です。測定機とLANを移して、機械に入れる手順から。", "#8A6A00"
            elif unit >= 2 and rel == "same" and same_model:
                msg, col = "このまま測れます。機械に書く・プログラムを送る手順は、飛ばします。", "#16864C"
            elif unit >= 2 and rel == "same":
                msg, col = "型式が前の1台と違うので、機械に入れる手順から進みます。", "#8A6A00"
            elif unit >= 2 and rel == "switch":
                msg, col = f"{RZ.STAGE_JA[first['stage']]}に切り替えます（{SWITCH_TEXT}）。", "#8A6A00"
            elif unit >= 2:
                msg, col = "機械の状態を読めないので、飛ばさずに、機械に入れる手順から進みます。", "#8A6A00"
            else:
                msg, col = "最初の1台は、機械に入れる手順から進みます。", "#5A6876"
            n = QtWidgets.QLabel(msg)
            if unit < 2:                                   # いつも同じ文なので、画面には出さず吹き出しに（縦を詰める。150% の画面で収めるため）
                n.setVisible(False)
                lb.setToolTip(msg)
            n.setObjectName("rz_note")
            n.setWordWrap(True)
            n.setStyleSheet(f"font-size:14px; font-weight:700; color:{col};")
            self.extra.addWidget(n)
        self.extra.addLayout(rrow)

    def _rz_two_ctrl(self):
        return self.ctx.get("rz_ctrl") == "two"

    def _rz_ctrl_row(self):
        """同じ製品が2台あるとき、制御装置は1つか2つか（2026-12-19 ゆうさん「制御装置がひとつなのか二つなのかでフローチャートが変わる」）。
        1つ: 製品を載せ替える（同じ状態なら書く・送るを飛ばす）。2つ: 製品は別の号機につないだまま、測定機とLANを次の号機へ移す
        （次の1台も、その号機に書く・送る）。最初の1台のときだけ聞く。"""
        if (self.ctx.get("rz_unit") or 1) >= 2:
            return
        two = self._rz_two_ctrl()
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(8)
        q = QtWidgets.QLabel("制御装置は？")
        q.setObjectName("rz_ctrl_q")
        q.setToolTip("同じ製品がもう1台あるとき、制御装置は1つ（製品を載せ替える）か、2つ（台ごとに別の号機）か")
        q.setStyleSheet("color:#17212B; font-size:14px; font-weight:700;")
        row.addWidget(q)
        for label, val in (("1つ", "one"), ("2つ（別号機）", "two")):
            on = (two and val == "two") or (not two and val == "one")
            b = QtWidgets.QPushButton(("✓ " if on else "") + label)
            b.setObjectName("rz_ctrl_" + val)
            b.setCursor(QtCore.Qt.PointingHandCursor)
            b.setStyleSheet("padding:4px 10px; font-size:13px;" + (" background:#E3F4EA; border:2px solid #16864C; font-weight:700;" if on else ""))
            b.clicked.connect(lambda _c=False, v=val: self._rz_ctrl_pick(v))
            row.addWidget(b)
        row.addStretch(1)
        self.extra.addLayout(row)

    def _rz_ctrl_pick(self, val):
        self.ctx["rz_ctrl"] = val
        self._render()

    def _rz_center_row(self):
        """傾斜のとき: 測り終えたあと、続けてセンタハイトも測るか（2026-12-19 ゆうさん「間にセンタハイトあることもある」）。
        する: 1台目のセミのあと、載せ替える前に、センタハイトの流れへ（終わったらここへ戻る）。"""
        try:
            if not self.host.is_tilt():
                return
        except Exception:
            return
        on = bool(self.ctx.get("rz_center"))
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(8)
        q = QtWidgets.QLabel("センタハイトも？")                      # 質問とボタンを1行に（150%の画面で縦に収めるため）
        q.setObjectName("rz_center_q")
        q.setToolTip("測り終えたあと、続けてセンタハイト（±90°）も測りますか？（セミクロのまま、セミの分割の結果で測ります）")
        q.setStyleSheet("color:#17212B; font-size:14px; font-weight:700;")
        row.addWidget(q)
        for label, val in (("測らない", False), ("測る", True)):
            b = QtWidgets.QPushButton(("✓ " if on == val else "") + label)
            b.setObjectName("rz_center_" + ("on" if val else "off"))
            b.setCursor(QtCore.Qt.PointingHandCursor)
            b.setStyleSheet("padding:4px 10px; font-size:13px;" + (" background:#E3F4EA; border:2px solid #16864C; font-weight:700;" if on == val else ""))
            b.clicked.connect(lambda _c=False, v=val: self._rz_center_pick(v))
            row.addWidget(b)
        row.addStretch(1)
        self.extra.addLayout(row)

    def _rz_center_pick(self, on):
        self.ctx["rz_center"] = bool(on)
        self._render()

    def _rz_center_pending(self):
        """セミクロの工程が終わって、センタハイトをする予定で、まだ済んでいない（センタハイトはセミクロのまま、セミの分割の結果で測る）。"""
        return bool(self.rz is not None and self.rz.current["stage"] == RZ.STAGE_SEMI and self.ctx.get("rz_center")
                    and not self.ctx.get("rz_center_done") and not self.ctx.get("rz_return_mode"))

    def _rz_keep_semi_data(self):
        """セミクロの傾斜分割を保存したとき、その結果を覚えておく（センタハイトの指令角に使う。再現性の結果では上書きしない）。"""
        try:
            if self.rz is None or self.rz.current["stage"] != RZ.STAGE_SEMI or not self.host.is_tilt():
                return
            d = self.host.data
            if d and d.get("wheel_cw") and d["wheel_cw"][0]:
                import copy
                self._rz_semi_data = copy.deepcopy(d)
        except Exception:
            pass

    def _rz_go_center(self):
        """つづけてセンタハイトへ。セミクロのまま、直前に測ったセミの分割の結果で。終わったらこの測定の終わりの画面へ戻る。"""
        if not self._unsaved_ok():
            return
        self.ctx["ch_state"] = "keep"
        self.ctx["rz_center_back"] = True
        self._start_flow("center")

    def _rz_center_back(self):
        """センタハイトが終わった: 機械はセミクロのまま（フルへ切り替えていない）。測定の終わりの画面へ戻る。
        最後の工程がセミで、フルへもどす選びがあるときは、先にその質問へ。"""
        c = self.ctx
        c.update(rz_center_done=True, rz_center_back=False)
        self.flow = "measure"
        self.history = []
        if self.rz is not None and self.rz.can_return() and not c.get("rz_return_done") and not c.get("rz_return_mode"):
            self._enter(INDEX["rz_return"])
        else:
            self._enter(INDEX["finish"])

    def _rz_pick_first(self, stage):
        self.ctx["rz_first"], self.ctx["rz_first_user"] = stage, True
        self._render()

    def _rz_reread(self):
        self.ctx["rz_first_user"] = False
        self._rz_read()
        self._render()

    def _rz_art_items(self, plan=None):
        if self.rz is not None:
            stages = list(self.rz.stages)
        else:
            plan = plan or self._rz_plan()
            stages = list(plan["stages"]) if plan else []
            first = self.ctx.get("rz_first")
            stages.sort(key=lambda s: 0 if s["stage"] == first else 1)
        return [(RZ.STAGE_JA[s["stage"]], CK_TEXT(s), s["kind"]) for s in stages]

    # ------------------------------------------------------------ 予定を決めて先へ
    def _rz_confirm(self):
        """「つづけて測ります」の「次へ」: 1台ぶんの進み具合を作り、最初の工程を測定の画面に入れる。"""
        plan = self._rz_plan()
        if not plan or len(plan["stages"]) < 2 or plan["problems"]:
            return
        c = self.ctx
        machine = c.get("rz_machine")
        first = c.get("rz_first") or RZ.default_first(plan["stages"], machine)
        unit = c.get("rz_unit") or 1
        self.rz = RZ.Run(plan, first, machine, unit)
        model = self.host.e_model.text().strip()
        skip = self.rz.skip_write(model, c.get("rz_prev_model"), machine) and not self._rz_two_ctrl()     # 別の制御装置は、書く・送るを飛ばさない
        c.update(rz_planned=True, rz_pos=0, rz_skip_write=skip, handoff=False, skip_machine=False, cycled=False,
                 cycled_in_wizard=False, powered_on=False, prog=c.get("prog") or "auto", params=c.get("params") or "auto")
        self._rz_apply_current()
        if skip:
            c["handoff"] = True
            self.history.append(self.i)
            self._enter(INDEX["fields"])
            return
        if unit >= 2:                                       # 載せ替えで切り替える: はじめの電源・非常停止の所から
            self.history.append(self.i)
            self._enter(self._rz_first_needed())
            return
        j = easy_flow.next_index(self.i, self.st, self._all_ctx(), self.flow)
        if j is not None:
            self.history.append(self.i)
            self._enter(j)

    def _rz_first_needed(self):
        c = self._all_ctx()
        for j in range(INDEX["machine_in"], len(STEPS)):        # 号機を選ぶ頁から（機械の操作は号機のあと。11章 E5）
            if self.flow in STEPS[j]["fl"] and easy_flow.needed(STEPS[j]["id"], self.st, c):
                return j
        return INDEX["machine_in"]

    def _rz_apply_current(self):
        """いまの工程の種類・何を測るかを、測定の画面に入れる。「機械に入れる」画面へ渡す選び（セミにする・分け方）も決める。"""
        st = self.rz.current
        self.ctx["rz_semi"] = st["stage"] == RZ.STAGE_SEMI
        self.ctx["rz_choice"] = st["ck"]
        try:
            self.host.easy_rz_apply(st)
        except Exception as e:
            self._notice = f"測り方を入れられませんでした: {e}"

    # ------------------------------------------------------------ 機械に入れ終えた・飛ばした
    def _rz_after_wizard(self, res):
        """「機械に入れる」が終わった: 実際に書いたのが、予定の状態か確かめる。違っても止めない（人の選び）が、はっきり出す。"""
        if self.rz is None:
            return
        want = RZ.STAGE_SEMI if (self.ctx.get("rz_return_mode") is False and self.ctx.get("rz_semi")) else RZ.STAGE_FULL
        got = RZ.STAGE_SEMI if res.get("semi_written") else (RZ.STAGE_FULL if (res.get("has_full_product") or want == RZ.STAGE_FULL) else want)
        self.rz.mark_machine(got)
        self.ctx["rz_machine"] = got
        if got != want:
            self._notice = (f"予定は{RZ.STAGE_JA[want]}ですが、{RZ.STAGE_JA[got]}の値で書きました。"
                            "このまま測ると、保存の名前の末尾とずれます。")

    def _rz_skip_machine(self):
        if self.rz is not None:
            target = RZ.STAGE_FULL if self.ctx.get("rz_return_mode") else self.rz.current["stage"]
            self.rz.mark_machine(target)

    # ------------------------------------------------------------ 1つ目が終わった → 次の工程
    def _rz_finish_lines(self):
        """finish の画面: (見出し, 文の一覧, 次へのボタンの文 or None)。"""
        rz = self.rz
        if self.ctx.get("rz_return_mode"):
            return "フルクロにもどしました", ["機械に、製品の値を書いてもどしました。", "書いたあとの読み戻しで、合っていることを確かめてください。"], None
        cur = rz.current
        if not rz.is_last:
            nx = rz.upcoming
            how = READY_TEXT if self._rz_switch(stage=nx["stage"]) else f"機械を切り替えます（{SWITCH_TEXT}）。"
            return (f"{cur['label']}が終わりました",
                    [f"つぎは {nx['label']}（{RZ.STAGE_JA[nx['stage']]}）です。", how,
                     "保存した結果は、そのまま残ります。"], f"つぎは{RZ.STAGE_JA[nx['stage']]} ▶")
        lines = [f"{cur['label']}が終わりました。", "ぜんぶ測り終わりました。"]
        if self.ctx.get("rz_return_answered") and not self.ctx.get("rz_return_mode"):
            lines.append("フルクロには、もどしていません。機械はいま「" + RZ.STAGE_JA.get(rz.machine or cur["stage"], "セミクロ") + "」の状態です（最後に測ったのがこの状態です）。")
        return "連続測定が終わりました", lines, None

    def _rz_advance(self):
        rz = self.rz
        if rz is None or not rz.advance():
            return
        c = self.ctx
        c.update(handoff=False, skip_machine=False, cycled=False, cycled_in_wizard=False, powered_on=False, prog=c.get("prog") or "auto",
                 params=c.get("params") or "auto", rz_pos=rz.pos, rz_skip_write=False, finish_seen=False)
        try:
            self.host.easy_rz_discard()
        except Exception:
            pass
        self._rz_apply_current()
        self.history.append(self.i)
        self._enter(self._rz_first_needed())

    def _rz_leave_unit_ok(self):
        """制御装置が2つのとき、次の号機へ移る前に、この号機に送ったプログラムを消すか聞く（移るとつなぎ直すまで消せない）。
        消す前は、別のプログラムを選んでから消す（focas_ops.free_main_before_delete）。移ってよいなら True。"""
        try:
            settings = self.host.settings
            rows = sent_programs.pending(settings)
        except Exception:
            return True
        if not rows:
            return True
        nums = "・".join(f"O{int(r['number']):04d}" for r in rows)
        if not self._yesno(f"この号機に、アプリが送ったプログラム（{nums}）が残っています。\n"
                           "次の号機へ移る前に消しますか？（消す前に、別のプログラムを選んでから消します）",
                           "消してから移る", "消さずに移る"):
            return True
        try:
            self._open_sent_cleanup(settings)
        except Exception as e:
            self._notice = f"プログラムを消す窓を開けませんでした: {e}"
            return False
        try:
            if sent_programs.pending(settings):
                self._notice = "まだ残っています。消し終えてから、もう一度「つぎの1台へ」を押してください（消さずに移ることもできます）。"
                self._render()
                return False
        except Exception:
            pass
        return True

    def _rz_next_unit(self):
        """載せ替えて、同じ型式の次の1台。機械はいまの状態のまま（同じ状態なら、書く・送るを飛ばせる）。"""
        if self.rz is None:
            return
        two = self._rz_two_ctrl()
        if two and not self._rz_leave_unit_ok():
            return
        self.rz_last_machine = None if two else self.rz.machine         # 別の制御装置の状態は、前の1台からは分からない
        seiban = str(self.ctx.get("rz_seiban") or "")
        model = self.host.e_model.text().strip()
        unit = (self.ctx.get("rz_unit") or 1) + 1
        self.rz = None
        try:
            self.host.easy_new_unit()
        except Exception as e:
            self._notice = f"次の1台を始められませんでした: {e}"
        prev_choice = dict(prog=self.ctx.get("prog") or "auto", params=self.ctx.get("params") or "auto")      # 人が選んだ「手で」を引き継ぐ
        once = self.ctx.get("rz_once") or {}
        center = bool(self.ctx.get("rz_center"))
        ctrl = self.ctx.get("rz_ctrl") or "one"
        self.ctx.update(RZ_CTX_RESET)
        self.ctx.update(rz_once=once, rz_center=center, rz_ctrl=ctrl, rz_unit=unit, rz_prev_model=model, ws_done=False, ws_skip=False, handoff=False, skip_machine=False, cycled=False,
                        cycled_in_wizard=False, powered_on=False, prog=prev_choice["prog"], params=prev_choice["params"], finish_seen=False)
        if two:                                            # 次の号機を選び直す。伝票番号・測り方は、前の1台のものを初めから入れる
            self.ctx.pop("last_axes", None)
            self.ctx["unit"] = ""
            try:
                if seiban:
                    self.ctx["other_preset"] = {"query": seiban, "measure_tilt": bool(self.host.is_tilt())}
            except Exception:
                pass
        self.history.append(self.i)
        self._enter(INDEX["rz_plan"])

    # ------------------------------------------------------------ 最後に、フルへもどすか
    def _build_rz_return(self):
        b = self._act_button("フルクロにもどす（おすすめ）", self._rz_return_yes)
        self._extra_widgets["act"] = b
        r = QtWidgets.QPushButton("もどさない（このまま）")
        r.setObjectName("sub")
        r.setCursor(QtCore.Qt.PointingHandCursor)
        r.clicked.connect(self._rz_return_no)
        self.extra.addWidget(r)
        if self._rz_switch(stage=RZ.STAGE_FULL):
            self._small_note(READY_TEXT)
        self._small_note("もどすときは、受注伝票番号の製品の値を機械に書きます。いまの機械の値は、書く前に控えます。")

    def _rz_return_no(self):
        self.ctx.update(rz_return_answered=True, rz_return_done=True)
        self._next()

    def _rz_return_yes(self):
        rz = self.rz
        if rz is None:
            return
        full = next((s for s in rz.stages if s["stage"] == RZ.STAGE_FULL), None)
        c = self.ctx
        c.update(rz_return_answered=True, rz_return_mode=True, rz_semi=False, rz_choice=full["ck"] if full else None,
                 handoff=False, skip_machine=False, cycled=False, cycled_in_wizard=False, powered_on=False, prog=c.get("prog") or "auto",
                 params=c.get("params") or "auto", rz_skip_write=False)
        self.history.append(self.i)
        self._enter(self._rz_first_needed())


def CK_TEXT(st):
    return RZ.WHAT_JA.get(st["ck"], "")
