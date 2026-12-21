# -*- coding: utf-8 -*-
"""検査アプリ連動の小さな窓の中身（Qt なし。2026-12-20）。

清水さん「検査アプリの小さい画面分割アプリに出てても良さそうだね邪魔にならない程度の」。
分割測定アプリが受けた指令・測り直しから、今どのロットのどの台を、どの段で測っているかを1行にする。
測り直しの時は、製品検査の不良内容の一覧（settings/config の complaintOptions）から選べるようにする。
選んだ理由は remeasure_reason として検査アプリへ返す（検査アプリはその回の修正に入れる）。
⚠値は指令と検査アプリの設定から来た物だけ。無い欄は出さない（作らない）。
"""
import time

TILT_SUGGEST = ("傾きNG再測定",)
PREC_SUGGEST = ("分割精度不良",)


def suggest_reason(kind, options):
    """測り直しの種類から、一覧の中の見当を1つ（検査アプリの remeasureReasonFor と同じ順）。無ければ ''。"""
    opts = [str(o) for o in (options or []) if str(o or "").strip()]
    if kind == "tilt":
        tries = [lambda o: o == "傾きNG再測定", lambda o: "傾き" in o and "再測定" in o, lambda o: "傾き" in o]
    elif kind == "precision":
        tries = [lambda o: o == "分割精度不良", lambda o: "精度" in o]
    else:
        tries = []
    for t in tries:
        for o in opts:
            if t(o):
                return o
    return ""


ABORT_REASONS = ("測定失敗（途中で止まった）", "測定失敗（置き方・プログラムの間違い）")


def ordered_options(options, suggested):
    """おすすめを先頭に。"""
    opts = [str(o) for o in (options or []) if str(o or "").strip()]
    if suggested and suggested in opts:
        return [suggested] + [o for o in opts if o != suggested]
    return opts


STAGE_LABEL = {"controller": "制御装置用意", "jig": "治具設置・測定準備", "program": "測定プログラムと測定アプリ用意",
               "measure": "自動測定", "result": "測定結果を確認", "center": "平均高さ・通りの差・軸心平行・センターハイト"}


class LinkState:
    """窓に出す中身。GUI はこれを読んで描くだけ。"""

    def __init__(self, now=time.time):
        self._now = now
        self.reset()

    def reset(self):
        self.work_id = None
        self.model = self.machine = self.mode = self.step = self.lot = ""
        self.phase = ""            # "準備" / "測定中" / "測り直し" / "終わった"
        self.started = None        # 測り始めた時刻（秒）
        self.round = 0
        self.judgement = ""
        self.ask = None            # {"round", "kind", "options", "suggested"} 不良内容を選ぶ時
        self.picked = {}           # round -> 選んだ理由
        self.insp = None           # 製品検査の今の作業・次の作業（rotaryStatus の中身）
        self.own_stage = ""        # この PC が今いる段（製品検査へ知らせた物）
        self.own_stage_at = 0.0    # それを知らせた時刻（秒）
        self.product_stage = ""    # 製品検査で始まった段（stage の指令）
        self.product_title = ""

    def prepare(self, cmd):
        wid = cmd.get("workId") or cmd.get("work_id")
        if wid != self.work_id:
            self.reset()
        self.work_id = wid
        self._take(cmd)
        self.product_stage = self.product_title = ""     # 製品検査は🔗の工程へ進んだ（前の段の「作業中」を残さない）
        self.phase = "準備"

    def _take(self, cmd):
        for k, attr in (("model", "model"), ("machine", "machine"), ("mode", "mode"),
                        ("stepTitle", "step"), ("lotLabel", "lot")):
            v = str((cmd or {}).get(k) or "").strip()
            if v:
                setattr(self, attr, v)

    def capturing(self, work_id, cmd=None):
        if work_id and work_id != self.work_id:
            self.reset()
            self.work_id = work_id
        self._take(cmd)                 # 測定開始の指令の工程名で見出しを替える（2026-12-20 家PCの試し: 「準備」のままだった）
        self.product_stage = self.product_title = ""
        self.phase = "測定中"
        self.started = self._now()
        self.round = 0
        self.judgement = ""

    def done(self, judgement, rnd=0):
        self.phase = "終わった"
        self.judgement = str(judgement or "")
        self.round = int(rnd or 0)

    def remeasure(self, rnd, kind, options):
        self.phase = "測り直し"
        self.round = int(rnd or 0)
        sug = suggest_reason(kind, options)
        self.ask = {"round": self.round, "kind": kind or "", "options": ordered_options(options, sug), "suggested": sug}

    def abort(self, rnd, options):
        """測定を中止した（通常画面の中止・はじめてモードで止めた・窓の測定中止）。なぜ中止したかを選ぶ（中止の2つを先頭に）。"""
        self.phase = "中止"
        self.round = int(rnd or 0)
        opts = [str(o) for o in (options or []) if str(o or "").strip()]
        head = [o for o in ABORT_REASONS if o in opts]
        self.ask = {"round": self.round, "kind": "abort", "options": head + [o for o in opts if o not in head],
                    "suggested": "", "abort": True}

    def reason_wait(self, options):
        """製品検査で理由が空の回がある（rotaryStatus の reasonWait）。この台の物で、今ほかに聞いていなければ聞く。聞いたら True。"""
        w = (self.insp_raw or {}).get("reasonWait") if hasattr(self, "insp_raw") else None
        if not isinstance(w, dict) or self.ask or self.phase in ("測定中",):
            return False
        if self.work_id and w.get("workId") and w.get("workId") != self.work_id:
            return False
        rnd = int(w.get("round") or 0)
        if rnd <= 0 or self.picked.get(rnd):
            return False
        opts = [str(o) for o in (options or []) if str(o or "").strip()]
        head = [o for o in ABORT_REASONS if o in opts] if w.get("abort") else []
        self.ask = {"round": rnd, "kind": "abort" if w.get("abort") else "", "options": head + [o for o in opts if o not in head],
                    "suggested": "", "abort": bool(w.get("abort")), "wait": True}
        return True

    def pick(self, reason):
        """不良内容を選んだ。返り値 (round, reason) を検査アプリへ送る。選ぶ時でなければ None。"""
        r = str(reason or "").strip()
        if not self.ask or not r:
            return None
        rnd = self.ask["round"]
        self.picked[rnd] = r
        self.ask = None
        return rnd, r

    def later(self):
        self.ask = None

    def set_inspection(self, doc):
        """製品検査が書く rotaryStatus（今の作業・次の作業・最後の結果）。自分のロットの物だけ受ける。"""
        if not isinstance(doc, dict):
            return
        wid = str(self.work_id or "")
        lot = str(doc.get("lotId") or "")
        if lot and wid and not wid.startswith(lot + "_u"):
            return                                  # 別のロットの状態は出さない
        self.insp = {k: str(doc.get(k) or "") for k in ("current", "currentStatus", "next", "lastMsg", "mode", "stage", "workId")}
        self.insp_raw = doc
        if self.product_stage and self.insp.get("stage") and self.insp["stage"] != self.product_stage:
            self.product_stage = self.product_title = ""   # 製品検査が先の工程へ進んだ（2026-12-20 家PCの試し: 一番上が前の工程のままだった）
        try:
            self.insp_at = float(doc.get("updatedAtEpoch") or 0) / 1000.0
        except (TypeError, ValueError):
            self.insp_at = 0.0

    def set_own_stage(self, stage):
        self.own_stage = str(stage or "")
        self.own_stage_at = self._now()

    def set_product_stage(self, cmd):
        """製品検査で段の工程が始まった（stage の指令）。別の台の物なら台も替える。"""
        wid = cmd.get("workId") or cmd.get("work_id")
        if wid and wid != self.work_id:
            self.reset()
            self.work_id = wid
        self._take(cmd)
        self.product_stage = str(cmd.get("stage") or "")
        self.product_title = str(cmd.get("stepTitle") or "")
        if not self.phase:
            self.phase = "準備"

    def product_remeasure(self, work_id, rnd):
        """製品検査で修正作業（測り直し）を始めた（測定開始の指令に remeasure が付いて来た）。"""
        if work_id and work_id != self.work_id:
            self.reset()
            self.work_id = work_id
        self.phase = "測り直し"
        self.round = int(rnd or 0)
        self.ask = None
        self.picked.setdefault(self.round, "製品検査で選びました")

    def mismatch(self):
        """製品検査とこの PC の段が食い違っているか。製品検査がこちらの知らせを読んだ後（状態の時刻が新しい）も違う時だけ。
        戻り値 (製品検査の段, この PC の段) または None。"""
        d = self.insp or {}
        ps, own = d.get("stage") or "", self.own_stage
        if not ps or not own or ps == own:
            return None
        if d.get("workId") and self.work_id and d.get("workId") != self.work_id:
            return None                            # 製品検査は別の台を見ている
        if getattr(self, "insp_at", 0.0) <= self.own_stage_at:
            return None                            # まだこちらの知らせを読んでいない（すぐ合うはず）
        return ps, own

    def ui_allowed(self):
        """測定完了・次へを押してよいか。測っている間は押せない（合否が付く前に工程を閉じない。2026-12-20 家PCの試し）。"""
        cur = bool((self.insp or {}).get("current"))
        return cur and self.phase not in ("測定中", "測り直し", "中止")

    def inspection_lines(self):
        """3行目以降: 「今: 5. 分割測定 #1（作業中）」「次: 6. 外観 #1」。製品検査から来ていなければ空。"""
        d = self.insp or {}
        out = []
        if d.get("current"):
            out.append(f"今: {d['current']}" + (f"（{d['currentStatus']}）" if d.get("currentStatus") else ""))
        elif self.insp is not None:
            out.append("今: 製品検査で作業中の工程はありません")
        if d.get("next"):
            out.append(f"次: {d['next']}")
        return out

    def headline(self):
        """1行目: 例「🔗 TEST-RENDO-1（TEST-RENDO・回転分割）工程5 測定開始」。指令に無い欄は出さない。"""
        if not self.work_id:
            return ""
        who = self.machine or self.work_id
        sub = "・".join(x for x in (self.model, self.mode) if x)
        line = f"🔗 {who}" + (f"（{sub}）" if sub else "")
        if self.lot:
            line += f" {self.lot}"
        if self.step:
            line += f" {self.step}"
        return line

    def status(self):
        """2行目: 今の段と経過。"""
        if not self.work_id:
            return ""
        if self.phase == "測定中" and self.started:
            sec = max(0, int(self._now() - self.started))
            return f"測定中 {sec // 60:02d}:{sec % 60:02d}"
        if self.ask and self.ask.get("wait"):
            return f"製品検査で、測り直し{self.ask['round']}回目の理由が空のままです。えらんでください"
        if self.phase == "中止":
            p = self.picked.get(self.round)
            return f"測定を中止しました（{self.round}回目）" + (f"・理由: {p}" if p else "。なぜ中止したか えらんでください")
        if self.phase == "測り直し" and self.picked.get(self.round) == "製品検査で選びました":
            return f"測り直し {self.round}回目（製品検査で修正作業にしました）"
        if self.phase == "測り直し":
            p = self.picked.get(self.round)
            return f"測り直し {self.round}回目" + (f"（不良内容: {p}）" if p else "（不良内容をえらんでください）")
        if self.phase == "終わった":
            return "測り終わり" + (f"・判定 {self.judgement}" if self.judgement else "") + (f"（測り直し{self.round}回のあと）" if self.round else "")
        if self.phase == "準備" and self.product_stage and self.product_stage not in ("program",):
            return f"製品検査: 「{self.product_title or STAGE_LABEL.get(self.product_stage, self.product_stage)}」を作業中"
        if self.phase == "準備":
            return "準備が来ました。測定開始を待っています"
        return ""
