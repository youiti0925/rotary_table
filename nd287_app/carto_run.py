"""CARTO Capture で1つの測定（ホイール／ウォーム／再現性）を進める。

画面の操作は carto_uia（画面の部品を読んで押す）。ここは手順と、失敗の見分けだけ。
手順と注意は docs/CARTO取り込み_設計_20261216.md（§19・§21・§22）。
"""
from __future__ import annotations

import time
from contextlib import contextmanager
from dataclasses import dataclass

from . import carto_uia as U

CAPTURE_TITLE = "CARTO - Capture"

SEQUENCE_ITEM = {"positioning": "Linear", "pendulum": "Pendulum"}   # 一覧の項目の名前（画面の表示は日本語）


def light_good(laser):
    """レーザーの光が十分か。「光線遮断」も「光量低下」も合っていない扱い（2026-12-21 18号機: 光量低下で止まり、光が無いまま先へ進んだ）。"""
    t = str(laser or "")
    return bool(t) and "遮断" not in t and "低下" not in t


# 今 CARTO の画面で何をしているか（止まったとき「どこで」を言うための目印。2026-12-22 回転フルクロで条件入れの途中に3分以上、窓なしで止まった）
WHERE = {"text": "", "since": 0.0}


def mark(text):
    WHERE["text"], WHERE["since"] = text, time.monotonic()


OPS = []                            # 操作ごとにかかった秒（text, 秒）。準備の内訳を記録に出すための材料（2026-12-24 ゆうさん「CARTOの操作が遅い」）


@contextmanager
def doing(text):
    """この操作の間だけ目印を付ける。終われば（失敗でも）外側の目印に戻す＝測定中やジョグの待ちを「止まった」と言わない。"""
    before = dict(WHERE)
    mark(text)
    t0 = time.monotonic()
    try:
        yield
    finally:
        OPS.append((text, time.monotonic() - t0))
        WHERE.update(before, since=time.monotonic())


def ops_summary(top=8):
    """OPS を、秒の多い順に「名前 秒」で並べた1行にする。合計と、記録した操作の数も付ける。"""
    if not OPS:
        return ""
    total = sum(t for _x, t in OPS)
    big = sorted(OPS, key=lambda o: -o[1])[:top]
    return f"操作 {len(OPS)} 回・合計 {total:.0f} 秒。長い順: " + "／".join(f"{x} {t:.1f}秒" for x, t in big)


@dataclass(frozen=True)
class Conditions:
    """CARTO に入れる条件。NC プログラムと同じ値から作る（食い違うと点が取れない）。"""
    first: float
    last: float
    interval: float
    runs: int = 1
    overrun: float = 4.0
    sequence: str = "positioning"      # positioning＝ぐるぐる / pendulum＝その位置で連続
    positions: tuple = ()              # 再現性の位置を1つずつ決めたとき（等間隔でなくてよい）。空なら first〜last を interval で並べる

    read: bool = False                 # CARTO の取得を使わず、止まるたびに画面の角度を読む段（0.002°刻みのウォーム）
    fixed_tolerance: float = 0.0       # 人が決めた公差[°]。0 は自動
    stability: float | None = None     # CARTO の安定範囲[°]。None なら欄に触らない

    @property
    def uniform(self):
        """CARTO の「最初・最後・間隔」で入れられる並びか。"""
        p = self.positions
        return not p or all(abs((b - a) - (p[1] - p[0])) < 1e-6 for a, b in zip(p, p[1:]))

    @property
    def targets(self):
        if self.positions:
            return len(self.positions)
        if not self.interval:
            return 1
        return int(round((self.last - self.first) / self.interval)) + 1

    @property
    def tolerance(self):
        """公差はピッチの 20%（2026-12-16 実機の 2 例）。大きいピッチと 1 点だけの再現性は 0.5°
        （120° 刻みで 24° にすると CARTO が警告を出す。実機で確認）。人が決めた値があればそれ。"""
        if self.fixed_tolerance:
            return self.fixed_tolerance
        # 下限 0.001°（0.002°刻みは 2割の 0.0004° では取れず、0.001° で行きが取れた。実機）
        return min(max(round(abs(self.interval) * 0.2, 5), 0.001), 0.5) if self.interval else 0.5


def wheel(pitch):
    return Conditions(0.0, 360.0, float(pitch))


def worm(span, divisions):
    return Conditions(0.0, float(span), float(span) / divisions)


def repeat(points=4, runs=7):
    interval = 360.0 / points if points > 1 else 0.0
    return Conditions(0.0, 360.0 - interval if points > 1 else 0.0, interval, runs=runs, sequence="pendulum")


# --- 傾斜（開始〜終了。2026-12-18 35号機 B軸 RTT-457,WB） -------------------------

def tilt_wheel(start, end, pitch):
    return Conditions(float(start), float(end), float(pitch))


def tilt_repeat(start, end, points=5, runs=7, positions=None):
    """開始〜終了を points 箇所に等分して、その位置で連続。positions があればその位置（小さい順・2か所以上）。"""
    if positions and len(positions) > 1:
        pos = tuple(float(v) for v in positions)
        step = pos[1] - pos[0]
        even = all(abs((b - a) - step) < 1e-6 for a, b in zip(pos, pos[1:]))
        return Conditions(pos[0], pos[-1], step if even else 0.0, runs=runs, sequence="pendulum", positions=pos)
    interval = (end - start) / (points - 1) if points > 1 else 0.0
    return Conditions(float(start), float(end) if points > 1 else float(start), float(interval),
                      runs=runs, sequence="pendulum")


# --- 失敗の見分け（2026-12-16 に実機で見たもの。§22） ---------------------------------

def classify(*, message="", state="", xr20="", laser=""):
    """画面の文字から (種類, 人への案内) を返す。問題が無ければ None。"""
    text = f"{message} {state}"
    if "XR20" in message and "検出" in message or xr20 == "切断":
        return "xr20", "XR20 が切れています。電源と電池を確かめてつなぎ直してください"
    if "光線遮断" in laser:
        return "laser", "レーザーが返っていません（光線遮断）。合わせ直してください"
    if "Data loss" in text:
        return "data_loss", "測定の途中でデータが途切れました。この測定をもう一回測ります"
    if "失敗" in text:
        return "failed", f"CARTO の測定が失敗しました: {message or state}"
    return None


RETRY_KINDS = ("data_loss",)           # 人が何も直さなくても測り直せるもの（測り直しは1回まで）


# 画面を切り替えたあと、その画面にだけある部品（出たら次へ進める。実機で出るかは未確認＝出なくても今までの待ちの上限で進む）
STEP_MARKER = {"データ取得": "DataCaptureView_StartButton", "アライメント": "XR20AlignmentView_ReferenceButton",
               "データ設定": "TestLayoutView_TargetsTreeNode"}
TAB_MARKER = {"Targets": "TestTargetsView_NumberOfRunsTextBox"}
FEED_POPUP = "プログラムされた送り速度"


class CartoError(RuntimeError):
    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


class Capture:
    settle = None                   # CARTO の安定時間[秒]。None なら CARTO の今の値のまま

    def __init__(self, window=None, sleep=time.sleep):
        self.w = window or U.Window(CAPTURE_TITLE)
        self.sleep = sleep

    def release(self):
        self.w.release()

    def show(self):
        """CARTO の画面を前に出す（固定はしない）。機械が動き出す時に、人が CARTO を見られるように（2026-12-22 ゆうさん「始めるときCarto画面にしておいて」）。"""
        self.w.front()
        self.w.release()

    # --- 読む -----------------------------------------------------------------
    def _find(self, auto_id=None, name=None, kind=None, visible=True):
        for e in self.w.elements(visible):
            if ((auto_id is None or e.auto_id == auto_id) and (name is None or e.name == name)
                    and (kind is None or e.control_type == kind)):
                return e
        return None

    def _need(self, auto_id=None, name=None, kind=None):
        e = self._find(auto_id, name, kind)
        if e is None:
            raise CartoError("screen", f"CARTO の画面に「{name or auto_id}」がありません")
        return e

    def status(self):
        names = {"messageBoxText": "message", "DataCaptureView_TestStateLabel": "state",
                 "XR20StatusView_Status": "xr20", "LaserForRotaryStatusView_StatusTextBox": "laser"}
        out = dict.fromkeys(names.values(), "")
        els = self.w.elements()
        for e in els:
            if e.auto_id in names:
                out[names[e.auto_id]] = e.name
        self._popup(els)
        return out

    def signal_strength(self):
        """光の強さ（DROView_SignalStrengthBar の値）。読めなければ None（読めない時は光の判断に使わない）。部品は最初に1回探して覚える。"""
        el = getattr(self, "_sig_el", None)
        try:
            if el is None:
                el = self._find("DROView_SignalStrengthBar")
                self._sig_el = el
            return None if el is None else el.range_value()
        except Exception:
            self._sig_el = None
            return None

    popup_log = None                # 窓を閉じたときの一言を渡す先（say）。None なら記録だけ
    field_log = None                # 値が同じで入れなかった欄の一言を渡す先（say）。None なら言わない

    def _popup(self, els):
        """測定中に CARTO が出す「プログラムされた送り速度の変更」の表示。確認窓の「OK」がある時だけ押す。
        「閉じる」「はい」などは押さない（2026-12-22 266492CRY 再現性: OK が無い表示で「閉じる」→「はい」と押し、CARTO のテストを自分で止めた。
        「閉じる」は CARTO の窓そのものを閉じるボタンの名前でもある）。OK が無ければ触らず、出ている部品の名前を記録に出す。"""
        if not any(FEED_POPUP in (e.name or "") for e in els):
            self._popup_told = False
            return False
        btn = next((e for e in els if e.control_type == U.BUTTON
                    and ((e.auto_id or "") == "MessageBoxControl_OkButton" or (e.name or "").strip() == "OK")), None)
        if btn is not None:
            btn.invoke()
            self.sleep(0.5)
            if self.popup_log:
                self.popup_log(f"CARTO の「{FEED_POPUP}」の窓を「OK」で閉じました")
            return True
        if self.popup_log and not getattr(self, "_popup_told", False):
            self._popup_told = True
            words = "・".join(f"{(e.name or '').strip()}[{e.auto_id or ''}]" for e in els
                             if FEED_POPUP in (e.name or "") or (e.control_type == U.BUTTON and "MessageBox" in (e.auto_id or "")))
            self.popup_log(f"CARTO に「{FEED_POPUP}」の表示が出ています。触らずに測定を続けます（{words}）")
        return False

    def recover_home(self, say=lambda t: None):
        """通しの始めに、CARTO を始められる画面（データ設定・データ取得・アライメントへ行ける所）へ戻す（前のテストの失敗画面などから）。
        開いたままの確認窓は OK／閉じるで閉じ、動いている・止めたままの測定はやめる。戻せなければ、いま画面に出ている言葉を理由として止める。"""
        for _ in range(3):
            els = self.w.elements()
            boxes = [e for e in els if (e.auto_id or "").startswith("MessageBoxControl_") and e.control_type == U.BUTTON]
            closer = next((e for e in boxes if (e.name or "").strip() in ("OK", "閉じる")), None)
            if closer is not None:
                closer.invoke()
                self.sleep(1.0)
                continue
            break
        if self.abort():
            say("CARTO に前の測定が実行中のまま残っていたので、終わらせます")
            for _ in range(20):                      # 終わるまで待つ（実行中のままだと条件の欄が入力できない。2026-12-22 回転フルクロ 0x80040200）
                e = self._find("DataCaptureView_AbortButton")
                if e is None or not e.enabled:
                    break
                self.sleep(1.0)
            else:
                raise CartoError("screen", "CARTO の前の測定を終わらせられません。CARTO の画面で「中止」を押してから、もう一度始めてください")
            say("前の測定を終わらせました（取れていた点は、名前を分けて保存します）")
        if self.keep_stopped_data():
            say("CARTO に前の測定が保存されないまま残っていたので、名前を分けて保存しました")
        s = self.status()
        if self._find("DataCaptureView_StartButton") is None:
            try:
                self.step("データ取得")
            except CartoError:
                pass
        if self._find("DataCaptureView_StartButton") is None and self._find("データ設定") is None and self._find("XR20AlignmentView_ReferenceButton") is None:
            raise CartoError("screen", "CARTO が始められる画面ではありません"
                                       f"（今: {s.get('state') or '表示なし'}／{s.get('message') or 'メッセージなし'}）。CARTO の画面を測定の画面（ホーム）へ戻してください")
        return s

    def angle_text(self):
        """右上の角度の表示の文字。"""
        e = self._find("DroView_PositionTextBlock", visible=False)
        return e.name if e is not None else ""

    def xr_text(self):
        """XR20 の読み（XR20StatusView_Reading）の文字。機械が実際に動くと追って変わる。大きい角度の表示（DroView_PositionTextBlock）は、
        光学キャリブレーションや「ターゲットに移動」で機械が止まったままでも飛ぶ（2026-12-24 261700: pos +4.57 の時 xr は 0.00002 のまま）ので、動いた判断には使わない。"""
        e = self._find("XR20StatusView_Reading", visible=False)
        return e.name if e is not None else ""

    def table(self):
        """測定の表（DataCaptureView_DataGrid）に出ている文字。表が無ければ None。"""
        grid = self._find("DataCaptureView_DataGrid")
        if grid is None:
            return None
        left, top, right, bottom = grid.rect()
        out = []
        for e in self.w.elements():
            x, y, x2, y2 = e.rect()
            if e.control_type == U.TEXT and left <= x and x2 <= right and top <= y and y2 <= bottom:
                out.append(e.name)
        return tuple(out) or None

    def check(self):
        bad = classify(**self.status())
        if bad:
            raise CartoError(*bad)

    # --- 押す・書く -----------------------------------------------------------
    def step(self, name):
        """下の段の「アライメント」「データ設定」「データ取得」。"""
        with doing(f"下の段「{name}」を押す"):
            self.w.front()
            self._need(auto_id=name).click()
        marker = STEP_MARKER.get(name)          # 切り替わった画面にだけある部品が出たら進む（最長は今までの固定待ちと同じ 1.5 秒）
        self._settle(lambda: marker is not None and self._find(marker) is not None, 1.5, first=0.5)

    def tab(self, node):
        with doing(f"左の「{node}」の欄を開く"):
            self._need(auto_id=f"TestLayoutView_{node}TreeNode").click()
        marker = TAB_MARKER.get(node)
        self._settle(lambda: marker is not None and self._find(marker) is not None, 1.0, first=0.4)

    def _settle(self, ready, total, first=0.0, tick=0.2):
        """最短 first 秒待ち、ready() が真になるまで待つ。真にならなくても total 秒で進む（時間の上限は今までの固定待ちのまま）。"""
        waited = 0.0
        if first:
            self.sleep(first)
            waited = first
        while True:
            try:
                if ready():
                    return True
            except Exception:
                pass
            if waited >= total:
                return False
            self.sleep(tick)
            waited += tick

    def _put(self, label, value, box_x):
        """欄に値を入れる。欄の部品（入力欄）が読めるときは、今の値が欲しい値と同じなら入れない・入れたあとも部品の値で確かめる
        （押して全選択コピーする読み戻しの約2秒を省く）。欄の部品が見つからないときは今までどおり押して打って読み戻す。"""
        with doing(f"「{label}」の欄に {value} を入れる"):
            els = self.w.elements()
            lab = next((e for e in els if e.name == label and e.control_type == U.TEXT), None)
            if lab is None:
                raise CartoError("screen", f"CARTO の画面に「{label}」がありません")
            left, top, right, bottom = lab.rect()
            y = (top + bottom) // 2
            field = U.field_at(els, box_x, y)
            if field is not None:
                try:
                    if U.same_value(value, field.value()):
                        if self.field_log:
                            self.field_log(f"「{label}」は今 {value} なので入れません")
                        return
                except U.UiaError:
                    field = None
            self._type(box_x, y, value, field, label)

    def _type(self, x, y, value, field, label):
        """欄に打って、入ったか確かめる。読み戻しが空・違う時は、CARTO を前へ出し直し、画面の部品の値を直接読んで確かめる。
        入っていなければ待って入れ直し（3回まで）、それでも確かめられなければ止める（確かめられないまま進まない）。"""
        for attempt in (1, 2, 3):
            try:
                if field is None:
                    U.type_at(x, y, value)
                else:
                    U.type_at(x, y, value, field=field)
                return
            except U.UiaError as e:
                if self.field_log:
                    self.field_log(f"「{label}」に {value} を入れた確かめが通りません（{attempt}回目）: {e}")
                self.sleep(1.5)
                try:
                    self.w.front()
                except Exception:
                    pass
                try:
                    field = U.field_at(self.w.elements(), x, y)
                    if field is not None and U.same_value(value, field.value()):
                        return
                except U.UiaError:
                    field = None
                if attempt == 3:
                    raise

    def keep_stopped_data(self):
        """途中で止めた測定が保存されていないと、条件の欄が押せない（2026-12-18 実機 0x80040200）。名前を分けて残す。"""
        button = self._find("DataCaptureView_SaveButton")
        state = (self.status() or {}).get("state", "")
        if button is None or not button.enabled or not any(t in state for t in ("テストを停止しました", "テストを完了しました")):
            return False
        self.save(("途中停止_" if "停止" in state else "未保存_") + time.strftime("%Y%m%d_%H%M%S"))
        return True

    def choose_sequence(self, kind):
        """シーケンスの種類を選び、選べたか読み戻す（2026-12-21 18号機: 選んだつもりが前のテストの「ペンジュラム」のままだった）。
        読んだ値が別の種類なら選び直し、3回で直らなければ止める。値が読めない・見分けられないときは止めずに記録だけ残す。"""
        for _attempt in range(3):
            combo = self._need("TestTargetsView_TargetSequenceKindComboBox")
            if not combo.enabled:                    # 前のテストのデータが残っていると条件の欄が無効（0x80040200。2026-12-22 回転フルクロ・12-18 実機）
                self.keep_stopped_data()
                combo = self._need("TestTargetsView_TargetSequenceKindComboBox")
                if not combo.enabled:
                    raise CartoError("screen", "CARTO の「シーケンスの種類」の欄が操作できません（前のテストのデータが残っていませんか）。"
                                               "CARTO の画面で前のテストを保存するか破棄してから、「最初から」を押してください")
            try:
                combo.expand()
            except U.UiaError as e:
                raise CartoError("screen", f"CARTO の「シーケンスの種類」の欄を開けません（{e}）。前のテストのデータが残っていないか、"
                                           "CARTO の画面に窓が出ていないか確かめてください") from e
            self._settle(lambda: self._find(name=SEQUENCE_ITEM[kind], kind=U.LISTITEM) is not None, 0.5, first=0.1, tick=0.1)
            item = self._find(name=SEQUENCE_ITEM[kind], kind=U.LISTITEM)     # 開いた一覧の項目（押して選ぶ。実機で確認）
            if item is None:
                raise CartoError("screen", "シーケンスの種類が選べません")
            item.click()
            self._settle(lambda: self.sequence_now() == kind, 0.8, first=0.2, tick=0.1)
            got = self.sequence_now()
            if got == kind or got is None:          # 読めない・見分けられない時は止めない（2026-12-21 18号機: 画面は「位置決め」なのに読み戻せず止まった）
                return
        raise CartoError("screen", f"シーケンスの種類を {'位置決め(Linear)' if kind == 'positioning' else 'ペンジュラム'} にできません"
                                   f"（{'ペンジュラム' if kind == 'positioning' else '位置決め'}のままです）。CARTO の画面で手で選んでください")

    def sequence_now(self):
        """いまの選択を読む。"positioning" / "pendulum"。読めない・見分けられなければ None。"""
        try:
            combo = self._need("TestTargetsView_TargetSequenceKindComboBox")
            text = f"{combo.value() or ''} {getattr(combo, 'name', '') or ''}".lower()      # 値が空でも名前に出ることがある
        except Exception:
            return None
        if "pendulum" in text or "ペンジュラム" in text or "ペンデュラム" in text:
            return "pendulum"
        if "linear" in text or "位置決め" in text:
            return "positioning"
        return None

    def dump_parts(self, path):
        """いまの CARTO の画面の部品（種類・ID・名前・位置）を全部 path へ書く（読むだけ）。光の強さのバー（Signal strength）の部品名と
        値の形を決める材料（2026-12-21）。書けなくても測定は止めない。"""
        try:
            els = self.w.elements(False)
            with open(path, "w", encoding="utf-8") as f:
                for e in els:
                    try:
                        rect = e.rect()
                    except Exception:
                        rect = ""
                    f.write(f"{e.control_type}\t{e.auto_id}\t{e.name}\t{rect}\n")
            return True
        except Exception:
            return False

    # --- XR20 のジョグ（アライメント画面。部品名は実機で未確認。見つからなければ None を返し、部品の一覧を残す） ----------
    def align_jog(self, dump_path=None):
        """アライメント画面の XR20 ジョグ（＋／－・大）と、画面左の角度のカウンターを探して、xr_jog.follow に渡せる部品を返す。
        名前に jog／ジョグ・counter／カウンターを含む部品から探す。見つからないときは None（手で合わせてもらう）。
        dump_path があれば、アライメント画面の部品の名前を全部そこへ書く（次に正しい名前を決める材料）。"""
        self.step("アライメント")
        self.sleep(1.0)
        els = self.w.elements()
        if dump_path:
            try:
                with open(dump_path, "w", encoding="utf-8") as f:
                    for e in els:
                        f.write(f"{e.control_type}\t{e.auto_id}\t{e.name}\t{e.rect()}\n")
            except OSError:
                pass

        # 自動ID の完全一致で探す（名前は空・画面の位置や倍率に頼らない。2026-12-21 会社PCの実機で読んだ名前）。CW と CCW の取り違えを避けるため、部分一致は使わない
        by_id = {}
        for e in els:
            by_id.setdefault(e.auto_id, e)
        plus, minus = by_id.get(JOG_IDS["plus"]), by_id.get(JOG_IDS["minus"])
        small_plus, small_minus = by_id.get(JOG_IDS["small_plus"]), by_id.get(JOG_IDS["small_minus"])
        counter = by_id.get(JOG_IDS["counter"])
        if plus is None or minus is None or counter is None:
            return None
        return CaptureJog(self, plus, minus, counter, small_plus, small_minus)

    def set_targets(self, c: Conditions):
        if not c.uniform:
            raise CartoError("screen", "再現性の位置が等間隔ではありません。CARTO の窓には「最初・最後・間隔」しか入れていません"
                                       "（位置を1つずつ入れる画面は未確認）。等間隔にするか、CARTO のターゲットを手で入れてください")
        self.keep_stopped_data()
        self.step("データ設定")
        self.tab("Targets")
        self.choose_sequence(c.sequence)
        left, _t, right, _b = self._need("TestTargetsView_NumberOfRunsTextBox").rect()
        x = (left + right) // 2
        self._put("最初のターゲット", f"{c.first:g}", x)
        self._put("最後のターゲット", f"{c.last:g}", x)
        if c.interval:
            self._put("間隔", f"{c.interval:g}", x)
        self._put("実行回数", str(c.runs), x)
        self._put("オーバーラン", f"{c.overrun:g}", x)
        got = (self._need("TestTargetsView_TargetsPerRunTextBox").value(),
               self._need("TestTargetsView_NumberOfRunsTextBox").value())
        if got != (str(c.targets), str(c.runs)):
            raise CartoError("screen", f"条件が入っていません（点数・回数が {got}。欲しいのは {c.targets}・{c.runs}）")
        # 入れ終わったあと、もう一度シーケンスの種類を読み戻す（前回の再現＝ペンジュラムが残ったまま測り始めない）。読めないときは止めない
        now = self.sequence_now()
        if now is not None and now != c.sequence:          # 読めない時は止めない（2026-12-21 18号機: 画面は「位置決め」なのに読めず2回止まった）
            raise CartoError("screen", f"シーケンスの種類が {'位置決め(Linear)' if c.sequence == 'positioning' else 'ペンジュラム'} になっていません"
                                       f"（{'ペンジュラム' if now == 'pendulum' else '位置決め'}のままです）。測りません")

    def set_tolerance(self, c: Conditions):
        self.tab("Instruments")
        auto = self._need(name="自動", kind=U.TEXT).rect()      # 値の欄は「送り速度検出」の「自動」と同じ列
        x = (auto[0] + auto[2]) // 2
        self._put("公差", f"{c.tolerance:g}", x)
        if self.settle is not None:            # 同じ列の欄。入れたあと読み戻して確かめる（違えば止まる）
            self._put("安定時間", f"{self.settle:g}", x)
        if c.stability is not None:
            self._put("安定範囲", f"{c.stability:g}", x)

    # --- リファレンス（XR20 の基準取り） ------------------------------------------
    def reference(self, timeout=150, force=False):
        """XR20 のリファレンスが済んでいなければ取る。取ったら True（通し測定の最初に必ず確かめる）。

        CARTO の表示「リファレンス未実施」を読んで判断する。開始を押したあとに「リファレンス」の
        小窓が出ることもある（2026-12-16 実機）。取っているあいだは光線遮断が一時的に出る。"""
        if not force and "リファレンス" not in self.status().get("xr20", ""):
            return False                    # force=True（0° で合わせた後の通しの最初）は、表示が Ok でも必ず取る（2026-12-21 ゆうさん「リファレンスしたの？」「してないよ」）
        prompt = self._find("DatumPromptView_Datum")
        if prompt is not None:
            prompt.invoke()
        else:
            self.step("アライメント")
            self._need("XR20AlignmentView_ReferenceButton").invoke()
        end = time.monotonic() + timeout
        self.sleep(2.0)                                  # 押した直後は表示がまだ変わらない（読みが早いと終わったと見違える）
        while True:
            s = self.status()
            if "リファレンス" not in s["xr20"] and s["laser"] != "光線遮断" and s["xr20"]:
                break
            if time.monotonic() > end:
                raise CartoError("reference", "XR20 のリファレンスが終わりません（レーザーの合わせと XR20 を確かめてください）")
            self.sleep(0.5)
        if s["xr20"] == "切断":
            raise CartoError(*classify(xr20="切断"))
        return True

    def start(self, timeout=180):
        """リファレンス → テスト開始 → 較正が終わって「オーバーランを待っています」になるまで待つ。"""
        with doing("リファレンス確認"):
            self.reference()
        self.step("データ取得")
        before = self.status().get("state", "")
        self._need("DataCaptureView_StartButton").invoke()
        # 開始の直後は、小窓（リファレンス）か状態の変わりが出るまで待つ（最長は今までの固定 3 秒と同じ）
        self._settle(lambda: self._find("DatumPromptView_Datum") is not None or self.status().get("state", "") != before, 3.0, first=0.5, tick=0.25)
        with doing("開始後のリファレンス確認"):
            self.reference()                 # 開始のあとに小窓が出たときはここで取る
        with doing("CARTO の較正待ち（縮められない）"):
            return self.wait_state("オーバーランを待っています", timeout)

    def wait_state(self, text, timeout):
        end = time.monotonic() + timeout
        while True:
            s = self.status()
            bad = classify(**s)
            if bad and bad[0] == "laser" and text == "テストを完了しました" and text in s["state"]:
                return s["state"]        # 点は取り終わっている。戻りの移動で光が切れただけ（2026-12-18）
            if bad and not (bad[0] == "failed" and not s["message"]):     # 前の失敗の文字が残っているだけなら待つ
                raise CartoError(*bad)
            if text in s["state"]:
                return s["state"]
            if time.monotonic() > end:
                raise CartoError("timeout", f"CARTO が「{text}」になりません（今: {s['state'] or '表示なし'}）")
            self.sleep(1.0)

    def abort(self):
        """測定中・起動待ちの CARTO の測定をやめる（次に開始できる状態へ）。動いていなければ何もしない。"""
        e = self._find("DataCaptureView_AbortButton")
        if e is None or not e.enabled:
            return False
        e.invoke()
        self.sleep(1.5)
        yes = self._find("MessageBoxControl_YesButton")
        if yes is not None:
            yes.invoke()
            self.sleep(1.0)
        return True

    def save(self, title):
        self.w.front()                     # 測っているあいだに別の窓へ移っていても、CARTO に打つ
        self._need("DataCaptureView_SaveButton").invoke()
        self._settle(lambda: self._find(name="テストタイトル", kind=U.TEXT) is not None, 1.5, first=0.3, tick=0.2)
        box = self._need(name="テストタイトル", kind=U.TEXT).rect()
        ok = self._need(name="OK", kind=U.BUTTON) if self._find(name="OK", kind=U.BUTTON) else None
        op = self._need(name="機械オペレータ", kind=U.TEXT).rect()
        x = op[2] + (op[2] - op[0])
        self._type(x, (box[1] + box[3]) // 2, title, U.field_at(self.w.elements(), x, (box[1] + box[3]) // 2), "テストタイトル")
        ok = ok or self._need(name="OK", kind=U.TEXT)
        ok.click()
        self._settle(lambda: self._find(name="テストタイトル", kind=U.TEXT) is None, 3.0, first=0.5, tick=0.3)
        button = self._find("DataCaptureView_SaveButton")
        if (button is not None and not button.enabled
                and self._find(name="テストタイトル", kind=U.TEXT) is None):
            return                       # 保存済み。このあと 0° へ戻る途中の光線遮断は失敗にしない
        self.check()


JOG_IDS = {"plus": "XR20AlignmentView_JogLargeCWButton", "minus": "XR20AlignmentView_JogLargeCCWButton",
           "small_plus": "XR20AlignmentView_JogSmallCWButton", "small_minus": "XR20AlignmentView_JogSmallCCWButton",
           "counter": "XR20StatusView_Reading"}     # 大 CCW＝マイナス（手で押した実測 約4.6°/秒）・角度は Reading の名前（例「0.00002°」）


class CaptureJog:
    """xr_jog.follow に渡す、CARTO のジョグの操作（実機で未確認）。read=カウンター[°]・tap=1回押す(0.5°)・hold=長押し・ok=信号が光線遮断でない。"""

    def __init__(self, capture, plus, minus, counter, small_plus=None, small_minus=None):
        self.cap, self.plus, self.minus, self.counter = capture, plus, minus, counter
        self.small_plus, self.small_minus = small_plus, small_minus

    def read(self):
        from . import carto_read
        try:                                           # 名前は探した時の写しなので、毎回読み直す（2026-12-21 18号機: 写しのままで
            live = getattr(self.counter, "current_name", None)      # カウンターが動いても「あと 40°」のまま回し続け、2回一周した）
            return carto_read.parse_angle(live() if callable(live) else self.counter.name)
        except Exception:
            return None

    def _button(self, sign):
        return self.plus if sign > 0 else self.minus

    def tap(self, sign):
        ((self.small_plus or self.plus) if sign > 0 else (self.small_minus or self.minus)).click()     # かっこは読みやすさのため（Python では元の書き方でも同じ動き。2026-12-21 に誤って一周の原因と書いた→訂正）

    def hold(self, sign, seconds):
        left, top, right, bottom = self._button(sign).rect()
        U.press_hold((left + right) // 2, (top + bottom) // 2, seconds, until=self.ok)      # 光が戻ったらすぐ離す（良い所を行き過ぎない）

    def ok(self):
        s = self.cap.status()
        x = s.get("xr20", "") or ""
        return light_good(s.get("laser")) and "切断" not in x and "エラー" not in x and "リファレンス" not in x
