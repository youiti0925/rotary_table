# -*- coding: utf-8 -*-
"""センタハイト用の ±90°: 機械へ送ったプログラムを、PCのボタンで1つずつ動かす（Qt なし）

制御装置の前から離れて作業するため、PCのボタンを押すと SwitchBot で「起動ボタン」を1回押し、
機械の状態（cnc_statinfo）を読んで「動き出した→止まった」を知らせる。
  * 運転開始そのものは FOCAS では行わない（cnc_start / cnc_search は使わない。決まりのまま）。
    起動を押すのは SwitchBot（無ければ・押せなければ「起動ボタンを押してください」と人に出す）。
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
    return {k: int(v.get(k, 0)) for k in ("run", "motion", "aut", "emergency", "alarm")}


def is_busy(st):
    return st["run"] == RUN_BUSY or st["motion"] == 1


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
    def __init__(self, client, settings, *, press=switchbot.press_bot,
                 configured=switchbot.bot_configured, sleep=time.sleep,
                 clock=time.monotonic, poll=0.3):
        self.client, self.settings = client, settings
        self._press, self._configured = press, configured
        self._sleep, self._clock, self._poll = sleep, clock, poll

    note = ""

    def step(self, *, start_wait=15.0, manual_start_wait=120.0, move_wait=300.0,
             progress=None):
        """起動を1回押して（押せなければ人に頼んで）、動き出して止まるまで読む。

        返り値 dict: ok, mode(押し方), note(起動の案内), message(結果)("bot"/"manual"), message, started, stopped, state
        押す前に読んで、動いている・非常停止・アラームのときは押さずに ok=False で返す。
        """
        say = progress or (lambda m: None)
        st = read_state(self.client)
        bad = [p for p in problems(st) if not p.startswith("モード")]
        if bad:
            return dict(ok=False, mode="", started=False, stopped=False, state=st,
                        message="押しませんでした: " + "・".join(bad))
        mode, note = "manual", "起動ボタンを押してください"
        if self._configured(self.settings):
            ok, msg = self._press(self.settings)
            if ok:
                mode, note = "bot", "SwitchBot で起動ボタンを押しました"
            else:
                note = f"SwitchBot で押せませんでした（{msg}）。起動ボタンを押してください"
        else:
            note = "SwitchBot が未設定です。起動ボタンを押してください"
        say(note)
        self.note = note
        wait = start_wait if mode == "bot" else manual_start_wait
        started = self._wait(lambda s: is_busy(s), wait)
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

    def _wait(self, cond, seconds):
        end = self._clock() + seconds
        while True:
            if cond(read_state(self.client)):
                return True
            if self._clock() >= end:
                return False
            self._sleep(self._poll)
