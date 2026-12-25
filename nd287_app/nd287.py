# -*- coding: utf-8 -*-
"""ND287 シリアル通信層

通信仕様（HEIDENHAIN ND287, X31 RS-232C 経由）:
    - 現在値要求 = CTRL B (0x02) を送信
    - ND287 はコマンド正常受信時に ACK (0x06) を返すことがある
    - 測定値は ASCII 1行（CR/LF 終端）で返る
    - 角度表示は本体設定により DEG（十進度）または度分秒（DMS）
ボーレート等は本体の INSTALLATION SETUP に合わせること（標準: 9600 8E1）。
"""

import re
import threading
import time

REQUEST_CMD = b"\x02"  # CTRL B = 現在値要求
ACK = b"\x06"
TERM = b"\r\n"

SERIAL_DEFAULTS = dict(baudrate=9600, bytesize=8, parity="E", stopbits=1, timeout=1.0)

# ND287が対応するボーレート（総当たり診断用、ありそうな順）
ALL_BAUDS = [9600, 19200, 38400, 57600, 115200, 4800, 2400, 1200, 600, 300, 150, 110]


def parse_angle(raw: bytes):
    """ND287 の応答バイト列を角度[度]に変換する。

    DEG（十進度）と度分秒（DMS）の両対応。単位記号やゴミ文字が混じっても
    符号付き数値だけを頑健に拾う。解釈できなければ None。
    """
    if not raw:
        return None
    raw = raw.replace(ACK, b"")
    # ND287 は7ビットASCIIで送る。ポートを8ビット(8E1)で開いていると偶数パリティが
    # bit7 に紛れ込み、'4'(0x34)→0xB4('´') のように先頭の桁が数字と認識されず落ちて
    # しまう（→0.000000と誤読）。度記号 '°'(0xB0) だけは本物の8ビット文字なので残し、
    # それ以外は bit7 を落として素の7ビットASCIIへ戻す。'0'(0x30)は偶数パリティで
    # 0xB0 にはならないので、この処理で '°' と混同することはない。正しく7ビット/8ビットが
    # 一致している通常時は bit7 が立たないので、この変換は何も変えない（無害）。
    raw = bytes(b if b == 0xB0 else b & 0x7F for b in raw)
    # latin-1 は全バイトを1:1で文字化する。ascii+ignore だと度記号(0xB0等)が
    # 消えて「123°45」→「12345」のように桁が合体する事故が起きるため不可。
    text = raw.decode("latin-1").strip()
    if not text:
        return None
    nums = re.findall(r"[-+]?\d+(?:\.\d+)?", text)
    if not nums:
        return None
    # 符号は数字の前にある '-' で判断する。ND287 は "+  50.00.10.0" のように符号が
    # 数字から離れて出るため、数値トークンに付いた符号だけ見ると負を取りこぼす。
    first_digit = next((i for i, c in enumerate(text) if c.isdigit()), len(text))
    sign = -1.0 if "-" in text[:first_digit] else 1.0

    # (1) ドット区切りの度分秒（DD.MM.SS または DD.MM.SS.t）。ND287のDMS出力は ° ' " では
    #     なくドットで区切ることがあり、"50.00.10.0" を 50.00（十進度）と誤読して分・秒が
    #     落ちていた（50°00'10.0"=50.00278° が 50.0 になる）。ドットが2つ以上ある数値塊は
    #     必ず度・分・秒(・秒の小数) として読む。
    dotted = re.search(r"\d+\.\d+(?:\.\d+)+", text)
    if dotted and not re.search(r"[°'\"]", text):
        parts = dotted.group(0).split(".")
        d = float(parts[0])
        m = float(parts[1]) if len(parts) > 1 else 0.0
        # 3つ目以降は秒。4つ目があれば秒の小数（例 10,0 → 10.0秒）
        s = float(".".join(parts[2:])) if len(parts) > 2 else 0.0
        return sign * (d + m / 60.0 + s / 3600.0)

    # (2) 記号(° ' ")つき、または空白区切りで数値ブロックが3つ以上並ぶ度分秒
    if re.search(r"[°'\"]", text) or len(nums) >= 3:
        v = [abs(float(x)) for x in nums[:3]]
        d = v[0]
        m = v[1] if len(v) > 1 else 0.0
        s = v[2] if len(v) > 2 else 0.0
        return sign * (d + m / 60.0 + s / 3600.0)

    # (3) 十進度
    return sign * abs(float(nums[0]))


def deg_to_dms(deg: float) -> str:
    """十進度 → 度分秒表記（例 +123°45'06.7"）"""
    sign = "-" if deg < 0 else "+"
    a = abs(deg)
    d = int(a)
    mf = (a - d) * 60.0
    m = int(mf)
    s = (mf - m) * 60.0
    if s >= 59.95:  # 丸めで 60.0" にならないよう繰り上げ
        s = 0.0
        m += 1
        if m >= 60:
            m = 0
            d += 1
    return f"{sign}{d}°{m:02d}'{s:04.1f}\""


def extract_angles(buf: bytes):
    """受信バッファから完結した行を取り出して角度に変換する。

    (角度のリスト, 未完の残りバッファ) を返す。
    """
    angles = []
    while b"\n" in buf:
        line, buf = buf.split(b"\n", 1)
        angle = parse_angle(line.rstrip(b"\r"))
        if angle is not None:
            angles.append(angle)
    return angles, buf


# 8E1 で見つからない時に、同じボーレートで試す（データビット, パリティ, 停止ビット）。HEIDENHAIN の機種には 7ビット偶数の物がある
VARIANTS = ((7, "E", 2), (7, "E", 1), (8, "E", 2), (8, "N", 1), (8, "N", 2), (7, "O", 1), (7, "N", 1), (7, "N", 2))


SEARCH_BAUDS = (4800, 9600, 19200, 115200, 38400, 57600, 2400, 1200)
SEARCH_FIRST_FORMATS = ((7, "E", 2), (7, "E", 1), (8, "E", 1), (8, "N", 1))


def search_order(cur):
    """自動で探す順。今の設定は先に試し済み。次に 速度(4800/9600/19200/115200) × よくある形式(7E2・7E1・8E1・8N1)、そのあと残りを全部。
    cur = (baud, bits, parity, stop)"""
    seen = {tuple(cur)}
    out = []
    first_bauds = [cur[0]] + [b for b in SEARCH_BAUDS[:4] if b != cur[0]]
    plan = [(b, f) for f in SEARCH_FIRST_FORMATS for b in first_bauds]
    plan += [(b, f) for f in VARIANTS for b in first_bauds]
    plan += [(b, f) for f in tuple(SEARCH_FIRST_FORMATS) + VARIANTS for b in SEARCH_BAUDS]
    for b, (bits, par, stop) in plan:
        k = (b, bits, par, stop)
        if k not in seen:
            seen.add(k)
            out.append(k)
    return out


def device_from_settings(settings):
    """設定（port/baudrate/parity/bytesize/stopbits）から表示器の通信部品を作る。"""
    return ND287Device(settings.get("port"), settings.get("baudrate"), settings.get("parity"),
                       bytesize=settings.get("bytesize"), stopbits=settings.get("stopbits") or 1)


class ND287Device:
    """pyserial ラッパ。各割出ポイントで静止後に read_angle() で1点取得する。

    port を None または "auto" にすると、open() 時に全シリアルポートへ
    CTRL B を送って応答するポートを探す（自動検出）。
    """

    def __init__(self, port: str = None, baudrate: int = None, parity: str = None,
                 timeout: float = None, bytesize: int = None, stopbits: int = 1):
        self.stopbits = 2 if stopbits == 2 else 1
        self.port = port
        self._auto = port in (None, "", "auto")
        self.baudrate = baudrate or SERIAL_DEFAULTS["baudrate"]
        self.parity = parity or SERIAL_DEFAULTS["parity"]
        self.bytesize = bytesize or SERIAL_DEFAULTS["bytesize"]
        self.timeout = timeout if timeout is not None else SERIAL_DEFAULTS["timeout"]
        self.ser = None
        self.adopted = None
        self._cancel = threading.Event()
        self.progress = None                        # 探している間の知らせ（文を受け取る関数。裏のスレッドから呼ばれる）
        self._rxbuf = b""

    @property
    def dummy(self):
        return False

    def open(self):
        import serial

        self._cancel.clear()
        if self._auto:
            ports = list_serial_ports()
            if not ports:
                raise RuntimeError(
                    "シリアルポートが1つもありません"
                    "（USB-シリアル変換器の接続とドライバを確認してください）"
                )
            found = find_nd287_port(self.baudrate, self.parity, ports, self.bytesize, self.stopbits)
            self.adopted = None
            if found is None:                       # 決めた設定で見つからない: 速度・7ビット・停止2ビットなども順に試して、当たった設定を使う
                cur = (self.baudrate, self.bytesize, self.parity.upper(), self.stopbits)
                for baud, bits, par, stop in search_order(cur):
                    if self._cancel.is_set():
                        raise RuntimeError("表示器を探すのを止めました")
                    self._report(f"表示器を探しています… {baud} bps・{bits}ビット・パリティ{par}・停止{stop}（{', '.join(ports)}）")
                    found = find_nd287_port(baud, par, ports, bits, stop)
                    if found is not None:
                        self.baudrate, self.bytesize, self.parity, self.stopbits = baud, bits, par, stop
                        self.adopted = (bits, par, stop, baud)
                        break
            if found is None:
                raise RuntimeError(
                    f"ND287が見つかりません（探索: {', '.join(ports)}。"
                    "速度 4800〜115200、7・8ビット、偶数・なし、停止1・2 を試しました）。"
                    "配線・表示器の通信設定を確かめるか、「通信診断」で確認してください"
                )
            self.port = found

        parity_map = {
            "N": serial.PARITY_NONE,
            "E": serial.PARITY_EVEN,
            "O": serial.PARITY_ODD,
        }
        self.ser = serial.Serial(
            port=self.port,
            baudrate=self.baudrate,
            bytesize=serial.SEVENBITS if self.bytesize == 7 else serial.EIGHTBITS,
            parity=parity_map[self.parity.upper()],
            stopbits=serial.STOPBITS_TWO if self.stopbits == 2 else serial.STOPBITS_ONE,
            timeout=self.timeout,
            # 書き込みタイムアウト必須: フロー制御で詰まったポート
            # （Bluetooth仮想COM等）でwrite()が無期限に固まるのを防ぐ
            write_timeout=1.0,
        )

    def _report(self, text):
        if self.progress:
            try:
                self.progress(text)
            except Exception:
                pass

    def cancel_search(self):
        self._cancel.set()

    def close(self):
        self._cancel.set()                          # 探している途中なら止める（つなぎ直し・設定変更・終了）
        if self.ser:
            self.ser.close()
            self.ser = None

    def prepare_point(self, target_deg: float, direction: int):
        """実機では何もしない（ダミーデバイスとのインターフェース合わせ）"""

    def flush_input(self):
        """受信バッファを空にする（取込開始時に古いデータを捨てる）"""
        self._rxbuf = b""
        if self.ser:
            self.ser.reset_input_buffer()

    def poll_received(self):
        """ND287側から送られてきた値を非ブロッキングで回収する。

        本体のPRINTキーやX41トリガで送信された行を、届いた順の角度リストで返す。
        """
        if not self.ser or not self.ser.in_waiting:
            return []
        self._rxbuf += self.ser.read(self.ser.in_waiting)
        angles, self._rxbuf = extract_angles(self._rxbuf)
        return angles

    def read_angle(self):
        """CTRL B を送り、表示値1点を読む。"""
        self.ser.reset_input_buffer()
        self.ser.write(REQUEST_CMD)
        for _ in range(4):                          # ND281系は値の行のあとに空行が付く(P51)。空行や前の点の残りの空行は読み飛ばす
            line = self.ser.read_until(TERM)
            if not line:
                return None                         # 時間切れ
            if line.strip(b"\r\n \x00"):
                return parse_angle(line)
        return None


def _is_bluetooth_port(info) -> bool:
    """Bluetooth仮想COMか（ND287がBluetoothであることはなく、開くのも遅いため後回し）"""
    text = f"{info.description or ''} {getattr(info, 'hwid', '') or ''}".lower()
    return "bluetooth" in text or "bthenum" in text


def _sorted_port_infos():
    from serial.tools import list_ports

    return sorted(list_ports.comports(), key=lambda p: (_is_bluetooth_port(p), p.device))


def list_serial_ports():
    """PC上のシリアルポート名一覧（USB変換器等を先、Bluetooth仮想COMを後）"""
    return [p.device for p in _sorted_port_infos()]


def probe_port(port: str, baudrate: int = None, parity: str = None, bytesize: int = None, stopbits: int = 1) -> bool:
    """ポートに CTRL B を送り、角度として解釈できる応答が返れば True。

    探索を速く回すため読み取りタイムアウトは短め（0.5秒）。
    """
    dev = ND287Device(port, baudrate, parity, timeout=0.5, bytesize=bytesize, stopbits=stopbits)
    try:
        dev.open()
        try:
            return dev.read_angle() is not None
        finally:
            dev.close()
    except Exception:
        return False


def find_nd287_port(baudrate: int = None, parity: str = None, ports=None, bytesize: int = None, stopbits: int = 1):
    """全ポートを順に試し、ND287 が応答したポート名を返す。無ければ None。

    注意: 探索中、各ポートに CTRL B (0x02) を1バイト送信する。ND287以外の
    シリアル機器が同じPCに接続されている場合は --port で明示指定すること。
    """
    if ports is None:
        ports = list_serial_ports()
    for port in ports:
        if probe_port(port, baudrate, parity, bytesize, stopbits):
            return port
    return None


class _PortUnusable(Exception):
    pass


def _try_setting(device_name, baud, par, bits, send=True, wait=0.5, stop=1):
    """1つの設定で開いて（必要なら）CTRL Bを送り、受信バイト列を返す。"""
    dev = ND287Device(device_name, baud, par, timeout=wait, bytesize=bits, stopbits=stop)
    try:
        dev.open()
        try:
            dev.ser.reset_input_buffer()
            if send:
                dev.ser.write(REQUEST_CMD)
            return dev.ser.read(64)
        finally:
            dev.close()
    except Exception as e:
        raise _PortUnusable(str(e))


def _describe(raw, label, lines):
    """受信結果をレポート行にする。解釈できたら True を返す。"""
    if raw == REQUEST_CMD:
        lines.append(
            f"  {label}: 送信したCTRL B(02)がそのまま返ってきました"
            " ＝ ループバック接続（2-3ピン短絡）です。PCからここまでの経路は正常です"
        )
        return False
    hexs = " ".join(f"{b:02X}" for b in raw[:32])
    text = raw.decode("latin-1", "replace").strip()
    angle = parse_angle(raw)
    if angle is not None:
        lines.append(f"  {label}: 受信 {len(raw)}bytes [{hexs}] \"{text}\""
                     f" → 角度として読めました: {angle:.6f}°")
        lines.append(f"  ★ この設定（{label}）で通信できます。「設定」画面に入力してください")
        return True
    lines.append(f"  {label}: 受信 {len(raw)}bytes [{hexs}] \"{text}\" → 角度として読めません")
    return False


def _scan_one_port(device_name, bauds, parities):
    """1ポートに対して設定の組み合わせを試し、レポート行を返す。"""
    lines = []
    got_bytes = False

    # 送信せずに聞くだけ（連続出力モードや別機器の通信を検出）
    try:
        raw = _try_setting(device_name, bauds[0], parities[0], 8, send=False, wait=1.0)
    except _PortUnusable as e:
        lines.append(f"  ポートを開けません ({e})")
        return lines
    if raw:
        got_bytes = True
        lines.append("  【送信なしで受信あり】こちらから要求していないのにデータが来ています")
        lines.append("  （ND287の連続出力モード、または別のPC/機器の通信が混ざっている可能性があります）")
        _describe(raw, f"{bauds[0]} 8{parities[0]}1 受信のみ", lines)

    # 通常スキャン（8ビット × 指定ボーレート × パリティ）
    tried = set()
    for baud in bauds:
        for par in parities:
            tried.add((baud, par, 8))
            try:
                raw = _try_setting(device_name, baud, par, 8)
            except _PortUnusable as e:
                lines.append(f"  {baud} 8{par}1: ポートを開けません/送信失敗 ({e})")
                return lines
            if not raw:
                lines.append(f"  {baud} 8{par}1: 応答なし")
                continue
            got_bytes = True
            if _describe(raw, f"{baud} 8{par}1", lines):
                return lines

    # 8ビット1ストップで応答が無い → 7ビット・停止2ビットも試す（HEIDENHAINは7ビット偶数・停止1か2が標準の機種がある）
    if not got_bytes:
        for baud in bauds:
            for bits, par, stop in ((7, "E", 1), (7, "E", 2), (8, "E", 2), (8, "N", 2), (7, "O", 1), (7, "N", 1)):
                try:
                    raw = _try_setting(device_name, baud, par, bits, stop=stop)
                except _PortUnusable:
                    continue
                label = f"{baud} {bits}{par}{stop}"
                if not raw:
                    continue
                got_bytes = True
                if _describe(raw, label, lines):
                    return lines
        if not got_bytes:
            lines.append("  7ビット・停止2ビットも含めて応答なし")

    # 何か受信しているのに解釈できない → 全設定の総当たり（7ビット・低ボーレート・奇数パリティ込み）
    if got_bytes:
        lines.append("  → 受信はありますが角度として読めないため、全設定を順に試します（最大30秒ほど）")
        for baud in ALL_BAUDS:
            for par in ("E", "N", "O"):
                for bits in (8, 7):
                    if (baud, par, bits) in tried:
                        continue
                    try:
                        raw = _try_setting(device_name, baud, par, bits)
                    except _PortUnusable:
                        continue
                    if raw and _describe(raw, f"{baud} {bits}{par}1", lines):
                        return lines
        lines.append("  全設定を試しても、角度として読める応答はありませんでした。")
        lines.append("  → ND287本体のインターフェイス設定画面の値（ボーレート/データビット/")
        lines.append("    パリティ）を直接確認してください。信号レベル（RS-232C用で")
        lines.append("    ない TTL変換器の使用）が原因の場合もあります")
    return lines


def scan_report(preferred_baud=None, preferred_parity=None):
    """通信診断: 全シリアルポート×複数ボーレートで CTRL B を送り、生の応答を集める。

    どのポートで何が返ってくるか（または何も返らないか）を人が読める
    レポート文字列で返す。
    """
    lines = ["=== ND287 通信診断 ===",
             "ND287の電源を入れ、ケーブルを接続した状態で実行してください。", ""]
    ports = _sorted_port_infos()
    if not ports:
        lines.append("シリアルポートが1つも見つかりません。")
        lines.append("・USB-シリアル変換器がPCに挿さっているか")
        lines.append("・デバイスマネージャーの「ポート(COMとLPT)」にCOMが出ているか")
        lines.append("　（出ていなければ変換器のドライバを入れる）")
        return "\n".join(lines)

    bauds = []
    for b in [preferred_baud or SERIAL_DEFAULTS["baudrate"], 9600, 19200, 38400, 57600, 115200]:
        if b not in bauds:
            bauds.append(b)
    parities = []
    for p in [(preferred_parity or SERIAL_DEFAULTS["parity"]).upper(), "N"]:
        if p not in parities:
            parities.append(p)

    lines.append(f"検出されたシリアルポート: {len(ports)}件")
    for info in ports:
        lines.append("")
        lines.append(f"[{info.device}] {info.description}")
        lines.extend(_scan_one_port(info.device, bauds, parities))
    lines.append("")
    lines.append("どのポートでも応答が無い場合の確認:")
    lines.append("・ND287本体のINSTALLATION SETUPでデータインターフェースがX31(RS-232C)になっているか")
    lines.append("・ケーブル配線（クロス/ストレート）が合っているか")
    return "\n".join(lines)


class DummyDevice(ND287Device):
    """実機なしで画面と一連の流れを確認するための疑似デバイス。

    指令角度に「ランダム誤差＋周期成分＋CCW時のバックラッシ」を乗せて返す。
    """

    def __init__(self):
        super().__init__(port="(dummy)")
        import numpy as np

        self._np = np
        self._rng = np.random.default_rng(1)
        self._target = 0.0
        self._direction = +1

    @property
    def dummy(self):
        return True

    def open(self):
        pass

    def close(self):
        pass

    def prepare_point(self, target_deg: float, direction: int):
        self._target = target_deg
        self._direction = direction

    def read_angle(self):
        np = self._np
        time.sleep(0.02)
        err = self._rng.normal(0.0, 2.0) / 3600.0
        wob = 3.0 / 3600.0 * np.sin(np.radians(self._target * 8.0))
        backlash = (1.5 / 3600.0) if self._direction < 0 else 0.0
        return self._target + err + wob + backlash
