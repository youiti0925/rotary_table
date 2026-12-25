# -*- coding: utf-8 -*-
"""はじめてモード: 機械の様子（非常停止・操作モード・運転中・アラーム・つながっているか）を1秒ごとに読むだけ（Qt なし）。

- 書かない・控えも取らない。LAN を探し回らない（台帳の IP と設定の focas_host に 8193 で声をかけるだけ）。
- つなぎ直し（電源の入れ直し）も、切れたら「見えない」、戻ったら「見える」として自動で追う。
- かんたん作成の窓が機械に書いている間は pause()（同じ機械に2本つながないため）。終わったら resume()。
- 読めなかった値は None のまま渡す（推測で埋めない）。
"""
import threading
import time

from . import easy_flow, focas_client, focas_find, wizard_probe


class MachinePoller:
    def __init__(self, settings, client_factory=None, *, port_open=None, interval=1.0):
        self.settings = settings
        self.factory = client_factory or (lambda st: focas_client.make_client(st))
        self.port_open = port_open or focas_find.port_open
        self.interval = float(interval)
        self._lock = threading.Lock()
        self._st = easy_flow.OFFLINE
        self._host = ""
        self._paused = threading.Event()
        self._excl = threading.Event()        # run_exclusive が自分の接続を使っている間
        self._stop = threading.Event()
        self._thread = None
        self._client = None
        self._axis_names = None          # つないだときに読んだ軸の名前（取り外しのビットを名前にする）
        self._want_bl = None             # バックラッシ補正（1851・1852）を読む軸の文字。None=読まない（作業標準の手順にいるときだけ読む）
        self._bl = None
        self._bl_at = 0.0
        self._stall_axis = ""            # 「運転中なのに動かない」の理由を探すときの軸の文字（自動運転の手順にいる間だけ画面が入れる）
        self._stall_blk, self._stall_since, self._stall_text, self._stall_at = None, None, "", 0.0
        self._want_read = frozenset()    # 手順に入っているあいだだけ読むもの: "prog"（呼び出し中のプログラム番号）・"rapid"（早送りオーバーライド G0014）
        self.last_error = ""

    # --- 画面から使う
    def start(self):
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        c = self._client
        if c is not None:
            try:
                c.abort()
            except Exception:
                pass
        t = self._thread
        if t is not None and t is not threading.current_thread():
            t.join(3)

    def pause(self):
        """窓が機械に書いている間。つないでいたら切る（同じ機械へ2本つながない）。"""
        self._paused.set()
        deadline = time.time() + 5
        while self._client is not None and time.time() < deadline:
            time.sleep(0.05)
        self._set(easy_flow.OFFLINE)

    def resume(self):
        self._paused.clear()

    def state(self):
        with self._lock:
            return dict(self._st)

    def host(self):
        return self._host

    def want_backlash(self, axes):
        """作業標準の「バックラッシ補正が 0 か」の手順にいる間だけ、その軸の 1851・1852 を読む（読むだけ。書かない）。
        axes=軸の文字の並び（空なら、つないだ機械の全部の軸）。None でやめる。"""
        self._want_bl = None if axes is None else [str(a).upper()[:1] for a in axes if a]
        self._bl, self._bl_at = None, 0.0

    def want_stall(self, axis):
        """運転中なのに軸が動かないときの理由を探すときの軸（文字）。"""
        self._stall_axis = str(axis or "").upper()[:1]

    def _read_stall(self, status, now=None):
        """運転中で、動作中の表示でもドウェルでもなく、同じブロックのまま 8 秒経ったら、PMC の信号から理由を探す（読むだけ）。見つからなければ ""。"""
        now = time.monotonic() if now is None else now
        vals = (status or {}).get("values") or {}
        blk = (status or {}).get("blk")
        if vals.get("run") == 3 and vals.get("motion") != 2 and blk is not None:
            if blk != self._stall_blk or self._stall_since is None:
                self._stall_blk, self._stall_since, self._stall_text = blk, now, ""
            elif now - self._stall_since >= 8.0 and now - self._stall_at >= 5.0:
                self._stall_at = now
                from . import stall_check
                try:
                    self._stall_text = stall_check.explain(self._client, self._axis_names, self._stall_axis)
                except Exception:
                    self._stall_text = ""
            return self._stall_text
        self._stall_blk, self._stall_since, self._stall_text = None, None, ""
        return ""

    def want_read(self, kinds):
        """「プログラムを呼び出す」「早送りを合わせる」の手順にいる間だけ、機械から読む（読むだけ。書かない）。kinds={"prog","rapid"} の一部。None で読まない。"""
        self._want_read = frozenset(kinds or ())

    def run_exclusive(self, fn):
        """窓の見張りを止めて、同じ機械へ2本つながないようにして fn(client, host, port) を流す（裏の糸から呼ぶ）。
        つなげなければ None。終わったら見張りを戻す。"""
        self.pause()
        self._excl.set()                       # 見張りの糸は、止まっている間も _drop している。いま作る接続を落とさせない（2026-12-25 本物: 'NoneType' object has no attribute 'call'）
        try:
            if not self._connect():
                return None
            client = self._client
            if client is None:
                return None
            try:
                port = int(self.settings.get("focas_port", focas_find.DEFAULT_PORT))
            except (TypeError, ValueError):
                port = focas_find.DEFAULT_PORT
            return fn(client, self._host, port)
        finally:
            self._drop()
            self._excl.clear()
            self.resume()

    def axis_names(self):
        """つないだときに読んだ軸の名前（読めていなければ None）。"""
        return list(self._axis_names) if self._axis_names else None

    # --- 中身
    def _set(self, st):
        with self._lock:
            self._st = st

    def _drop(self):
        c, self._client = self._client, None
        if c is not None:
            try:
                c.call("disconnect")
            except Exception:
                pass
            try:
                c.close()
            except Exception:
                pass

    def _connect(self):
        try:
            port = int(self.settings.get("focas_port", focas_find.DEFAULT_PORT))
        except (TypeError, ValueError):
            port = focas_find.DEFAULT_PORT
        reg = focas_find.registry_path(self.settings)
        host = next((ip for ip in wizard_probe.candidate_hosts(self.settings, reg)
                     if self.port_open(ip, port, timeout=0.3)), "")
        if not host:
            return False
        client = self.factory(self.settings)
        self._client = client
        client.call("connect", {"host": host, "port": port,
                                "timeout": focas_client.connect_timeout(self.settings),
                                "families": dict(self.settings.get("focas_families") or {})})
        self._host = host
        try:
            self._axis_names = (client.call("identify") or {}).get("axis_names") or None
        except Exception:
            self._axis_names = None
        return True

    def poll_once(self):
        """1回読む。つながっていなければつなぐ。戻り値: いまの状態。"""
        if self._client is None and not self._connect():
            self._set(easy_flow.OFFLINE)
            return self.state()
        status = self._client.call("status")
        try:
            alarms = (self._client.call("alarms") or {}).get("alarms") or []
        except Exception:
            alarms = None                 # 読めなかった（「アラームなし」とは別。推測で空にしない）
        self._set(easy_flow.machine_state(status, alarms, online=True, detached=self._read_detached(),
                                          backlash=self._read_backlash(),
                                          prog=self._read_prog(), rapid=self._read_rapid(),
                                          stall=self._read_stall(status)))
        return self.state()

    def _read_prog(self):
        """いま呼び出してあるメインのプログラム番号。頼まれていない・読めなければ None（実機未確認の読み方。読めなくても人が「やりました」で進める）。"""
        if "prog" not in self._want_read:
            return None
        try:
            r = self._client.call("prog_number") or {}
            return int(r.get("main"))
        except Exception:
            return None

    def _read_rapid(self):
        """早送りオーバーライド（%）。PMC の G0014 の下2ビット。頼まれていない・読めなければ None。"""
        if "rapid" not in self._want_read:
            return None
        try:
            g = (self._client.call("pmc_read", {"area": "G", "start": easy_flow.RAPID_G, "end": easy_flow.RAPID_G}) or {}).get("bytes") or []
            return easy_flow.rapid_from_g14(g[0]) if g else None
        except Exception:
            return None

    def _read_detached(self):
        """操作盤の軸取り外しのスイッチ（PMC G0124・F0110）から、取り外し中の軸。読めなければ None（写真で人が確かめる）。"""
        if not self._axis_names:
            return None
        try:
            g = (self._client.call("pmc_read", {"area": "G", "start": 124, "end": 124}) or {}).get("bytes") or [0]
            f = (self._client.call("pmc_read", {"area": "F", "start": 110, "end": 110}) or {}).get("bytes") or [0]
        except Exception:
            return None
        return easy_flow.detached_axes(self._axis_names, g[0], f[0])

    def _read_backlash(self):
        """測る軸の 1851・1852（2秒ごと）。頼まれていない・軸の名前が読めていないときは None。"""
        want = self._want_bl
        if want is None or not self._axis_names:
            return None
        if self._bl is not None and time.time() - self._bl_at < 2.0:
            return self._bl
        names = [str(n).upper()[:1] for n in self._axis_names]
        out = {}
        for a in (want or names):
            if a not in names:
                continue
            got = {}
            for no in easy_flow.BACKLASH_PARAMS:
                try:
                    r = self._client.call("param_read", {"no": int(no), "label": f"A{names.index(a) + 1}"}) or {}
                    got[no] = r.get("value")
                except Exception:
                    got[no] = None
            out[a] = got
        self._bl, self._bl_at = out, time.time()
        return out

    def _run(self):
        while not self._stop.is_set():
            if self._paused.is_set():
                if not self._excl.is_set():
                    self._drop()
                self._stop.wait(0.2)
                continue
            try:
                self.poll_once()
            except Exception as e:           # 切れた・読めない → 見えない扱いにして、次の回でつなぎ直す
                self.last_error = str(e)
                self._drop()
                self._set(easy_flow.OFFLINE)
            self._stop.wait(self.interval)
        self._drop()
