# -*- coding: utf-8 -*-
"""回転の通し測定の模擬（2026-12-22 35号機 RTT-457,WB の朝の場面）。
SimMachine: 送られた NC プログラムを1行ずつ本当に実行する偽の機械（送り 0%・シングルブロックつき）。
SimCarto: CARTO の画面の部品の模擬。本物の carto_run.Capture がこれを操作する（条件の欄・実行中・保存・前のテストの残り）。
時計は偽物で、待ちは一瞬で進む。"""
import re

from nd287_app import carto_run as R, carto_uia as U


class Refused(Exception):
    kind = "not_ready"

    def __init__(self, message):
        super().__init__(message)
        self.message = message


class SimMachine:
    LOST = 0.0012                    # 逆向きのときの遅れ（ロストモーション）[°]

    def __init__(self, clk, axis="A", pos=0.0):
        self.clk, self.axis, self.pos = clk, axis, pos
        self.override, self.sbk = 100, False
        self.programs, self.selected = {}, 1
        self.t0, self.steps, self.starts, self.calls = None, [], 0, []

    def _compile(self, data):
        out, pos, last, rel = [], self.pos, 1, False
        for line in data.decode("ascii").splitlines():
            rel = True if "G91" in line else False if "G90" in line else rel
            m = re.match(r"G0[01]" + self.axis + r"(-?[\d.]+)", line)
            if m:
                new = pos + float(m.group(1)) if rel else float(m.group(1))
                last = 1 if new >= pos else -1
                out.append((max(0.05, abs(new - pos) / 60.0), "移動中", pos, new, last))
                pos = new
            elif line.startswith("G04X"):
                out.append((float(line[4:]), "ドウェル", pos, pos, last))
        return out

    def now(self):
        """(ブロックの番号, 動作, 位置, 向き, 停止の長さ)。止まっていれば None。"""
        if self.t0 is None:
            return None
        left = self.clk.t - self.t0
        for n, (sec, motion, a, b, sign) in enumerate(self.steps):
            if left < sec:
                return n, motion, a + (b - a) * left / sec, sign, sec
            left -= sec
        self.pos, self.t0 = self.steps[-1][3], None
        return None

    def stops_since(self, t, length):
        """時刻 t から今までに終わった、長さ length の停止の数（CARTO が取る点）。"""
        if self.t0 is None and not self.steps:
            return 0
        acc, n = self.start_time, 0
        for sec, motion, *_ in self.steps:
            acc += sec
            if acc > self.clk.t:
                break
            if acc > t and motion == "ドウェル" and abs(sec - length) < 1e-6:
                n += 1
        return n

    def angle(self):
        got = self.now()
        return self.pos if got is None else got[2] - (self.LOST if got[3] < 0 else 0.0)

    def close(self): pass

    def call(self, cmd, args=None, **kw):
        self.calls.append(cmd)
        if cmd == "status":
            got = self.now()
            run = got is not None
            return {"values": {"run": 3 if run else 0, "motion": 0 if not run else 2 if got[1] == "ドウェル" else 1, "emergency": 0, "alarm": 0, "aut": 1},
                    "text": {"run": "運転中" if run else "リセット", "motion": got[1] if run else "なし", "alarm": "なし", "emergency": "なし"},
                    "blk": got[0] if run else 0}
        if cmd == "run_flags":
            return {"sbk": self.sbk, "dry": False, "mlk": False, "skip": False}
        if cmd == "pmc_read":
            return {"bytes": [0, 0x31, 0, 0, 0, 255 - self.override]} if args["start"] == 7 else {"bytes": [0]}
        if cmd == "position":
            got = self.now()
            return {"value": {self.axis: round(self.pos if got is None else got[2], 4)}}
        if cmd == "identify":
            return {"cnc_id": "SIM35", "axis_names": ["X", "Y", "Z", "A", "B"]}
        if cmd == "prog_select":
            self.selected = int(args["number"])
            return {"selected": True, "before": {"main": 1}, "after": {"main": self.selected}}
        if cmd == "prog_number":
            return {"main": self.selected, "running": self.selected}
        if cmd == "cycle_start":                              # 本物のヘルパーと同じく、送り 0%・シングルブロックは断る
            if self.override == 0 or self.sbk:
                raise Refused("起動しません: 送りオーバーライドが0%、またはシングルブロック")
            self.steps, self.t0 = self._compile(self.programs[self.selected]), self.clk.t
            self.start_time = self.clk.t
            self.starts += 1
            self.clk.sleep(0.5)
            return {"address": "G7.2", "seen_on": True, "started": True, "diag": {}}
        raise AssertionError("偽の機械が知らない命令: " + cmd)


FIELDS = ("最初のターゲット", "最後のターゲット", "間隔", "実行回数", "オーバーラン", "公差", "安定時間", "テストタイトル")


class SimCarto:
    """部品は (auto_id, 名前)。欄は縦の位置で見分ける（type_at の y）。"""

    feed_notice = False              # 再現性の途中で「プログラムされた送り速度の変更」（OK 無し）を出すか

    def __init__(self, machine, leftover=False):
        self.m = machine
        self.running, self.unsaved, self.asking = leftover, False, False
        self.waiting = leftover                       # 前に止めたテスト: 機械が来ないまま「オーバーランを待っています」
        self.kind, self.fields, self.saved, self.runs, self.log = "pendulum", {}, [], [], []
        self.state = "オーバーランを待っています" if leftover else ""

    # --- 窓（carto_uia.Window の代わり） ---
    def front(self): pass
    def release(self): pass

    def type_at(self, x, y, text):
        name = FIELDS[int(y) // 100 - 1]
        if name != "テストタイトル" and (self.running or self.unsaved):
            raise U.UiaError("CARTO の欄に入りません（実行中のテストがある）")
        self.fields[name] = str(text)
        self.log.append(f"{name}={text}")

    def _points(self):
        f = self.fields
        try:
            return int(round((float(f["最後のターゲット"]) - float(f["最初のターゲット"])) / float(f["間隔"]))) + 1
        except KeyError:
            return 0

    def _tick(self):
        if self.running and not self.waiting:
            need = 2 * self._points() * int(self.fields["実行回数"])
            got = self.m.stops_since(self.t_start, 5.0)
            self.state = "オーバーランを待っています" if not got else f"データを取得しています {got}/{need}"
            if got >= need:
                self.running, self.unsaved, self.state = False, True, "テストを完了しました"

    def elements(self, visible=True):
        self._tick()
        w, free = self, not self.running and not self.unsaved

        class E:
            hwnd = 0

            def __init__(s, auto_id="", name="", kind=None, enabled=True, act=None, val="", y=0):
                s.auto_id, s.name, s.control_type, s.enabled, s.act, s.val, s.y = auto_id, name, kind, enabled, act, val, y

            def rect(s): return 0, s.y, 10, s.y + 10
            def value(s): return s.val
            def current_name(s): return s.name

            def click(s):
                if not s.enabled:
                    raise U.UiaError("画面の操作に失敗しました（3 / 0x80040200）")
                if s.act:
                    s.act()
            invoke = expand = click

        def abort():
            w.running, w.waiting, w.unsaved, w.state = False, False, True, "テストを停止しました"
            w.log.append("中止")

        def begin():
            w.running, w.t_start, w.state = True, w.m.clk.t, "オーバーランを待っています"
            w.runs.append((w.kind, dict(w.fields)))
            w.log.append("開始")

        def ask():
            w.asking = True

        def ok():
            w.saved.append(w.fields["テストタイトル"])
            w.asking = w.unsaved = False
            w.log.append("保存 " + w.saved[-1])

        def pick(kind):
            w.kind = kind
        els = [E(n, n) for n in ("データ設定", "データ取得", "アライメント")]
        els += [E("TestLayoutView_TargetsTreeNode"), E("TestLayoutView_InstrumentsTreeNode"),
                E("XR20StatusView_Status", "接続"), E("LaserForRotaryStatusView_StatusTextBox", "OK"),
                E("DroView_PositionTextBlock", f"{self.m.angle():.5f}°"),
                E("DataCaptureView_TestStateLabel", self.state),
                E("DataCaptureView_AbortButton", enabled=self.running, act=abort),
                E("DataCaptureView_StartButton", enabled=free, act=begin),
                E("DataCaptureView_SaveButton", enabled=self.unsaved, act=ask),
                E("TestTargetsView_TargetSequenceKindComboBox", enabled=free, val=self.kind if free else ""),
                E("TestTargetsView_NumberOfRunsTextBox", val=self.fields.get("実行回数", "")),
                E("TestTargetsView_TargetsPerRunTextBox", val=str(self._points())), E("", "自動", U.TEXT)]
        els += [E("", n, U.LISTITEM, act=lambda k=k: pick(k)) for k, n in R.SEQUENCE_ITEM.items()]
        els += [E("", n, U.TEXT, y=100 * (i + 1)) for i, n in enumerate(FIELDS) if n != "テストタイトル" or self.asking]
        if self.feed_notice and self.running and self.kind == "pendulum" and self.state.startswith("データを取得"):
            # 2026-12-22 実機: 再現性の動き出しで出た表示。「閉じる」は CARTO の窓を閉じるボタン（確認に「はい」でテストが止まる）
            els += [E("", "プログラムされた送り速度の変更", U.TEXT), E("", "閉じる", U.BUTTON, act=abort), E("", "はい", U.BUTTON, act=abort)]
        if self.asking:
            els += [E("", "機械オペレータ", U.TEXT), E("", "OK", U.BUTTON, act=ok)]
        return els
