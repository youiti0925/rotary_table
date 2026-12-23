# -*- coding: utf-8 -*-
"""23号機のくせを入れた偽の機械（2026-12-23）。プログラム・パラメータ・控えは、本物のヘルパー＋偽の DLL（fake_client）。
動き（起動・位置・運転の状態）は carto_sim.SimMachine。1つの client として両方を受ける。

入れたくせ（23号機 12-23 の実機の記録）:
  枠の残りが少ない（remaining。0 なら DLL が「データ不正」で断る）／M00 で止まると *SP が 0・*SP=0 では起動が効かない
  ／1回だけ書いた起動は拾わない事がある（single_ok=False）／リセットしても SW0100 は消えない
  ／運転の切り替え（モード）は書いても元へ戻る／途中で LAN が切れる（cut_when）・電源が切れる（power_off）
"""
from nd287_app import focas_client as C
from tests.carto_sim import Refused, SimMachine
from tests.fake_client import DirectClient

PATH = "//CNC_MEM/USER/PATH1/"
MOTION = {"reset", "run_flags", "pmc_read", "position", "prog_select", "prog_number", "cycle_start"}


class Machine23(SimMachine):
    def __init__(self, clk, axis="X", remaining=0, scenario=None):
        super().__init__(clk, axis=axis)
        self.back = DirectClient(dict({"remaining": remaining}, **(scenario or {})))
        self.lib = self.back.machine
        self.lib.alarms = [(100, 0, 0, "PARAMETER ENABLE SWITCH ON")]      # 書込許可の SW0100 が出たまま
        self.sp, self.single_ok, self.singles, self.cut, self.cut_when, self.on = 1, False, 0, False, None, True
        self.selected = 900
        self.log = []

    # --- 機械の中のプログラム（正は DLL の側）
    def names(self):
        return sorted(int(p.rsplit("/O", 1)[1]) for p in self.lib.programs if p.startswith(PATH + "O"))

    def put(self, number, text):
        self.lib.add_program(f"{PATH}O{number}", text.encode(), "")

    def data(self, number):
        return self.lib.programs[f"{PATH}O{number}"][0]

    def _program(self, number):
        path = f"{PATH}O{number}"
        if path not in self.lib.programs:
            raise Refused(f"O{number} がありません")
        return self.lib.programs[path][0]

    def power_off(self):
        self.on, self.back.connected, self.t0, self.pending, self.sp = False, False, None, [], 1

    def power_on(self):
        """電源の入れ直し: リセット状態・メモリ運転。サーボの初期化の印（2000#1）は 1 に戻る（23号機では未確認の仮定）。"""
        self.on, self.cut = True, False
        self.back.hp.connected = False
        self.lib.alarms = [(100, 0, 0, "PARAMETER ENABLE SWITCH ON")]

    # --- client
    def start(self):
        return self

    def call(self, cmd, args=None, **kw):
        self.log.append(cmd)
        if self.cut_when and self.cut_when(self, cmd, args or {}):
            self.cut = True
        if self.cut or not self.on:
            if cmd == "connect" and self.on and not self.cut:
                pass
            else:
                raise C.FocasError("lost", "機械とのつながりが切れました")
        got = self.now()
        st = self.lib.status
        st["run"], st["motion"] = (3 if got else 1 if self.pending else 0), (1 if got else 0)
        if cmd == "prog_select" and got is None and not self.pending:
            if args["number"] not in self.names():
                raise Refused(f"O{args['number']} がありません")
        if cmd == "pmc_read" and args.get("area") == "G" and args.get("start") == 8:
            return {"bytes": [0x20 if self.sp else 0]}
        if cmd == "cycle_start":
            if self.pending:
                self.sp = 0                                          # M00 で止まると、機械が *SP を落とす
            if not self.sp:
                raise Refused("*SP が 0 です。操作盤の起動ボタンを1回押してください")
            if not (args or {}).get("burst") and not self.single_ok:
                self.singles += 1
                return {"address": "G7.2", "seen_on": True, "started": False, "blk_moved": False, "diag": {}}
        if cmd in MOTION or cmd == "status":
            res = SimMachine.call(self, cmd, args, **kw)
            if cmd == "status" and "values" in res:
                res["values"]["alarm"] = 1                           # SW0100
                if self.back.connected:                              # 非常停止・つまみは DLL の側が正。動きは模擬の側
                    real = self.back.call("status")
                    for k in ("values", "text"):
                        res[k] = dict(real[k], **{n: v for n, v in res[k].items() if n in ("run", "motion")})
                    res["values"]["alarm"] = 1
            return res
        return self.back.call(cmd, args)

    def close(self):
        pass

