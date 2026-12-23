# -*- coding: utf-8 -*-
"""センタハイト用の ±90°: 機械へ送ったプログラムを、PCのボタンで1つずつ動かす（Qt なし）

制御装置の前から離れて作業するため、PCのボタンを押すと SwitchBot で「起動ボタン」を1回押し、
機械の状態（cnc_statinfo）を読んで「動き出した→止まった」を知らせる。
  * 起動のしかたは3つ: SwitchBot（既定）／FOCAS（サイクルスタートの信号 ST を1回入れて戻す
    helper の cycle_start。cnc_start は使わない。実機未確認）／人が押す。
    SwitchBot も FOCAS も効かなかったときは「起動ボタンを押してください」と人に出して待つ。
  * プログラムは位置ごとに M00 で止まるので、1回押すごとに次の M00（最後は M30）まで進む。
"""
import time

from . import switchbot

STEP_LABELS = ("0°を出す", "+90°へ", "-90°へ", "0°へ戻る")

# 運転の状態（focas_helper.STATUS_TEXT）: run 0=リセット 1=停止 2=一時停止 3=運転中、motion 1=移動中
RUN_BUSY = 3


def read_state(client):
    """機械の状態を {"run","motion","aut","emergency","alarm"} で返す（読むだけ）"""
    res = client.call("status")
    v = res.get("values", res)
    out = {k: int(v.get(k, 0)) for k in ("run", "motion", "aut", "emergency", "alarm")}
    if (res.get("text") or {}).get("alarm") == "書込許可のみ（SW0100）":
        out["alarm"] = 0                       # 書込許可が入っているだけ。故障のアラームではない
    return out


def is_busy(st):
    return st["run"] == RUN_BUSY or st["motion"] == 1


def backup_problem(backup_info, cnc_id):
    """控えが無い・不完全・別の機械のものなら理由（大丈夫なら空）。ゆうさん 2026-12-17「絶対やる前に控えとってね」"""
    if not backup_info:
        return "控えがありません"
    if not backup_info.get("complete"):
        return "控えが不完全です"
    if not cnc_id or backup_info.get("cnc_id") != cnc_id:
        return "控えがこの機械のものか確かめられません"
    return ""


def problems(st):
    """今は押さない方がよい理由（空なら大丈夫）"""
    out = []
    if st["emergency"] == 1:
        out.append("非常停止中です")
    if st["alarm"] == 1:
        out.append("アラームが出ています")
    if is_busy(st):
        out.append("機械が動いています")
    if st["aut"] != 1:
        out.append("モードがメモリ（MEM）ではありません")
    return out


class Runner:
    def __init__(self, client, settings, *, method="bot", press=switchbot.press_bot,
                 configured=switchbot.bot_configured, sleep=time.sleep,
                 clock=time.monotonic, poll=0.3, backup_info=None, cnc_id=None,
                 require_backup=True):
        self.client, self.settings = client, settings
        self.method = method                      # "bot" / "focas" / "manual"
        self.backup_info, self.cnc_id, self.require_backup = backup_info, cnc_id, require_backup
        self._press, self._configured = press, configured
        self._sleep, self._clock, self._poll = sleep, clock, poll

    note = ""

    def step(self, *, start_wait=15.0, manual_start_wait=120.0, move_wait=300.0,
             progress=None):
        """起動を1回押して（押せなければ人に頼んで）、動き出して止まるまで読む。

        返り値 dict: ok, mode("bot"/"focas"/"manual"), note(起動の案内), message(結果), started, stopped, state
        押す前に読んで、動いている・非常停止・アラームのときは押さずに ok=False で返す。
        """
        say = progress or (lambda m: None)
        if self.require_backup:                  # 控えが取れていなければ何もしない（押さない・書かない）
            why = backup_problem(self.backup_info, self.cnc_id)
            if why:
                return dict(ok=False, mode="", started=False, stopped=False, state=None,
                            message=f"動かしません: {why}。先に『つなぐ』で控えを取ってください")
        st = read_state(self.client)
        bad = [p for p in problems(st) if not p.startswith("モード")]
        if bad:
            return dict(ok=False, mode="", started=False, stopped=False, state=st,
                        message="押しませんでした: " + "・".join(bad))
        mode, note, started_now = "manual", "起動ボタンを押してください", False
        if self.method == "focas":
            mode, note, started_now = self._focas_start()
        elif self.method == "manual":
            note = "起動ボタンを押してください"
        elif self._configured(self.settings):
            ok, msg = self._press(self.settings)
            if ok:
                mode, note = "bot", "SwitchBot で起動ボタンを押しました"
            else:
                note = f"SwitchBot で押せませんでした（{msg}）。起動ボタンを押してください"
        else:
            note = "SwitchBot が未設定です。起動ボタンを押してください"
        say(note)
        self.note = note
        wait = start_wait if mode in ("bot", "focas") else manual_start_wait
        started = (mode == "focas" and started_now) or self._wait(lambda s: is_busy(s), wait)
        if not started:
            return dict(ok=False, mode=mode, started=False, stopped=False,
                        state=read_state(self.client),
                        message=note + "。動き出しませんでした（待ち時間が過ぎました）")
        say("動いています…")
        stopped = self._wait(lambda s: not is_busy(s), move_wait)
        st = read_state(self.client)
        if not stopped:
            return dict(ok=False, mode=mode, started=True, stopped=False, state=st,
                        message="動き出しましたが、止まりませんでした（待ち時間が過ぎました）。機械を見てください")
        if st["alarm"] == 1:
            return dict(ok=False, mode=mode, started=True, stopped=True, state=st,
                        message="止まりましたが、アラームが出ています")
        return dict(ok=True, mode=mode, started=True, stopped=True, state=st,
                    note=note, message="止まりました")

    def _focas_start(self):
        """FOCAS で ST を1回入れて戻す。返り値 (mode, 案内, もう動き出したか)。効かなければ manual に落とす。"""
        from .focas_helper import CYCLE_START_CONFIRM
        args = {"confirm": CYCLE_START_CONFIRM,
                "byte": int(self.settings.get("focas_st_byte", 7)),
                "bit": int(self.settings.get("focas_st_bit", 2))}
        try:
            res = self.client.call("cycle_start", args)
        except Exception as e:  # noqa: BLE001 - 理由を画面に出して、人が押す形に落とす
            msg = getattr(e, "message", "") or str(e)
            return "manual", f"FOCASで起動できませんでした（{msg}）。起動ボタンを押してください", False
        if res.get("started"):
            return "focas", f"FOCASで起動の信号（{res.get('address', '')}）を入れました", True
        if res.get("unsure"):
            return "manual", ("始まったか確かめられませんでした。起動は送り直していません。機械の角度を見て、"
                              "まだ動いていない時だけ起動ボタンを押してください"), False
        why = ("信号は入りましたが動きませんでした" if res.get("seen_on")
               else "信号が入りませんでした（ラダーが上書きしている機械かもしれません）")
        return "manual", f"FOCASの起動は効きませんでした（{why}）。起動ボタンを押してください", False

    def _wait(self, cond, seconds):
        end = self._clock() + seconds
        while True:
            if cond(read_state(self.client)):
                return True
            if self._clock() >= end:
                return False
            self._sleep(self._poll)
