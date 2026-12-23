# -*- coding: utf-8 -*-
"""機械につながない時に、人が打つ CARTO 用プログラム（ファナックの書き方・サブプログラムあり。Qt なし）。

2026-12-23 ゆうさん「ブラザーとかオークマだとプログラム送れない」「サブプログラムありでね」「普通のファナックと書き方一緒だった」
「メルダスもブラザーも一緒」。設計 /mnt/project-files/設計/つながない制御装置でCARTOを測る流れ_設計_20261223.md 2章。
見本と作る道具: /mnt/project-files/CARTO用プログラム_手打ち/（tools/fanuc_hand_gen.py）。番号・形はそれと同じ。

決まり
- 動き（どれだけ動いて何秒止まるか）の並びは carto_nc.build（サブなし）と1つも変えない。CARTO の条件と食い違うと点が取れない。
  サブを全部ほどいた物が build と同じになる試験（tests/test_carto_nc_subs.py）で固定している。
- 段と段のあいだは待ち（G04）だけ。M00 は使わない。全部「今の位置から」の差で動く。
- 番号は見本のとおり（サブ 7901〜7919・本体 7920・段だけ 7921〜・試し 7991・7992）。段の中身は本体にも段だけの本体にもそのまま並べる（段ごとのサブは作らない。見本 14:33 版）。本体の番号を変えると全部が同じだけずれる。
- 回転だけ。読み取りの段（read）・等間隔でない並びは作らない（ValueError）。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import carto_nc
from .carto_nc import _num

BASE = 7920                       # 見本の本体の番号。ほかの番号はここからの相対で決まる
TEST_FEED = 60.0                  # 試し用（向き）の送り[°/分]。ゆっくり
TEST_DEG = 2.0                    # 試し用（向き）で動く量[°]
TEST_DWELL = 3.0
PROTECTED = 8000                  # O8000 以上は保護される番号（人が打てない）

# 番号の置き場（見本と同じ並びになるよう、使う順に取る）
_STEP_POOL = (7903, 7904, 7905, 7906, 7907, 7912, 7913, 7914, 7915)
_APPROACH_POOL = ((7901, 7902), (7908, 7909), (7910, 7911))
_PAIR = 7916
_PENDULUM_POOL = (7918, 7919, 7917)
_RUN_POOL = (7941, 7942, 7943)
_STAGE = 7921
_TEST_DIR, _TEST_ONE = 7991, 7992
STAGE_NAMES = ("WHEEL", "WORM", "REPEAT")
STAGE_JA = ("ホイール", "ウォーム", "再現性")


@dataclass
class Prog:
    number: int
    name: str                      # 画面に出す題（O行のカッコの中は大文字ASCIIだけ）
    lines: list                    # O行を除く
    role: str                      # "test" / "sub" / "main" / "stage"
    ja: str = ""

    @property
    def header(self):
        return f"O{self.number}({self.name})"

    @property
    def all_lines(self):
        return [self.header] + list(self.lines)

    def text(self):
        return "\n".join(self.all_lines)


@dataclass
class SubSet:
    progs: list = field(default_factory=list)      # 打つ順（試し → サブ → 本体 → 段だけの本体）
    shots: int = 0
    main: int = BASE
    stage_numbers: list = field(default_factory=list)
    axis: str = "A"
    reverse: bool = False
    sections: int = 0

    def by_number(self):
        return {p.number: p for p in self.progs}

    def totals(self):
        """(本数, 行数（O行を含む）, 測る点の数)。"""
        return len(self.progs), sum(len(p.all_lines) for p in self.progs), self.shots

    def bytes(self):
        from . import fanuc
        out = ["%"]
        for p in self.progs:
            out += p.all_lines
        out.append("%")
        return fanuc.nc_bytes("\n".join(out) + "\n")


def _name(i):
    return STAGE_NAMES[i] if i < len(STAGE_NAMES) else f"STAGE {i + 1}"


def build(sections, *, number=BASE, axis="A", reverse=False, switch_dwell=carto_nc.SWITCH_DWELL, comment="CARTO",
          dwell_s=carto_nc.DWELL, big_dwell_s=carto_nc.BIG_MOVE_DWELL, big_deg=carto_nc.BIG_MOVE_DEG):
    """sections（carto_run.Conditions の並び）→ SubSet。carto_nc.build と同じ動き・同じ測る回数。"""
    sections = list(sections)
    if not sections:
        raise ValueError("測る条件がありません")
    shift = int(number) - BASE
    sign = -1.0 if reverse else 1.0
    axis = str(axis or "A").upper()[:1]
    for c in sections:
        if getattr(c, "read", False):
            raise ValueError("画面の数字を読む段は、機械につながない通しでは作れません")
        if not c.uniform:
            raise ValueError("再現性の位置が等間隔ではありません")

    def mv(v):
        return f"G00{axis}{_num(sign * v)}"

    def dw(t):
        return f"G04X{_num(t)}"

    subs, order = {}, []                 # 番号 → Prog / 作った順

    def sub(key_number, name, lines, ja="サブ（呼ばれる側）"):
        n = key_number + shift
        if n >= PROTECTED or n < 1:
            raise ValueError(f"プログラム番号が O{n} になります。O{PROTECTED - 1} 以下になる番号にしてください")
        subs[n] = Prog(n, name, lines, "sub", ja)
        return n

    def call(n, count=1):
        return f"M98P{n}" + (f"L{count}" if count > 1 else "")

    approach = {}                         # 行き過ぎ量 → (行き, 戻り) の番号

    def approach_pair(over):
        if over not in approach:
            if len(approach) >= len(_APPROACH_POOL):
                raise ValueError("行き過ぎ量の種類が多すぎます")
            a, b = _APPROACH_POOL[len(approach)]
            nm = "APPROACH" if not approach else f"APPROACH {len(approach) + 1}"
            body = lambda s: [mv(-s * over), dw(carto_nc.OVERRUN_DWELL), mv(s * over), dw(dwell_s), "M99"]   # noqa: E731
            approach[over] = (sub(a, nm + " +", body(+1), "サブ: 手前から入って1点測る（行き過ぎて戻る）"),
                              sub(b, nm + " -", body(-1), "サブ: 奥から入って1点測る（行き過ぎて戻る）"))
        return approach[over]

    def pair_lines(over):                 # 行って戻る1回分（見本は呼び出しにせず、中に並べる）
        return [mv(-over), dw(carto_nc.OVERRUN_DWELL), mv(over), dw(dwell_s), mv(over), dw(carto_nc.OVERRUN_DWELL), mv(-over), dw(dwell_s), "M99"]

    steps = {}                            # 動く量 → 番号

    def step_sub(v):
        key = round(v, 6)
        if key not in steps:
            if len(steps) >= len(_STEP_POOL):
                raise ValueError("刻みの種類が多すぎます")
            sec = big_dwell_s if abs(v) >= big_deg else dwell_s
            steps[key] = sub(_STEP_POOL[len(steps)], f"STEP {v:+g}", [mv(v), dw(sec), "M99"], f"サブ: {v:+g}°動いて {sec:g} 秒止まる")
        return steps[key]

    shots = 0
    bodies = []                           # 段ごとの本体の行（本体にも、段だけの本体にも、そのまま入れる）
    pend_n = iter(_PENDULUM_POOL)
    run_n = iter(_RUN_POOL)
    pair_n = None
    for i, c in enumerate(sections):
        ap, am = approach_pair(c.overrun)
        T, R = c.targets, c.runs
        if c.sequence == "pendulum":
            deltas = [(c.positions[t] - c.positions[t - 1]) if c.positions else c.interval for t in range(1, T)]
            if R > 1:
                if pair_n is None:
                    pair_n = (c.overrun, sub(_PAIR, "PAIR", pair_lines(c.overrun), "サブ: 行って戻る1回分"))
                elif pair_n[0] != c.overrun:
                    raise ValueError("再現性の行き過ぎ量が段ごとに違います")
            tail = [call(pair_n[1], R - 1)] if R > 1 else []
            body = [call(ap), call(am)] + tail
            groups = []                                    # 続く同じ刻みは L でまとめる
            for d in deltas:
                if groups and abs(groups[-1][0] - d) < 1e-9:
                    groups[-1][1] += 1
                else:
                    groups.append([d, 1])
            for d, n in groups:
                p = sub(next(pend_n), f"STEP{abs(d):g}" + (f" + {R - 1} PAIR" if R > 1 else ""), [call(step_sub(d)), call(am)] + tail + ["M99"],
                         f"サブ: {d:+g}°動いて、行って戻る" + (f"を {R} 回" if R > 1 else ""))
                body.append(call(p, n))
            if c.last and i == len(sections) - 1:
                body.append(mv(-c.last))                   # 再現性は最後の位置で終わる。0° へ戻して終える（carto_nc.build と同じ）
            shots += T * 2 * R
        else:
            one = [call(ap)]
            if T > 1:
                one.append(call(step_sub(c.interval), T - 1))
            one.append(call(am))
            if T > 1:
                one.append(call(step_sub(-c.interval), T - 1))
            if R > 1:
                rn = sub(next(run_n), "ONE RUN", one + ["M99"], "サブ: 行って帰る1回分")
                body = [call(rn, R)]
            else:
                body = one
            shots += T * 2 * R
        bodies.append(body)
    main_lines = ["G91"]
    for i, body in enumerate(bodies):
        if i:
            main_lines.append(dw(switch_dwell))
        main_lines += body
    main_lines += ["G90", "M30"]
    main = Prog(int(number), comment, main_lines, "main", "通しの本体")
    stages = []
    for i, body in enumerate(bodies):
        stages.append(Prog(_STAGE + i + shift, f"{_name(i)} ONLY", ["G91"] + body + ["G90", "M30"], "stage", f"{STAGE_JA[i] if i < 3 else f'{i + 1}段目'}だけ"))

    over0 = sections[0].overrun

    def tg(v):
        return f"{_num(sign * v)}"

    tests = [
        Prog(_TEST_DIR + shift, "DIR CHECK SLOW",
             ["G91", "G94", f"G01{axis}{tg(TEST_DEG)}F{_num(TEST_FEED)}", dw(TEST_DWELL), f"G01{axis}{tg(-TEST_DEG)}F{_num(TEST_FEED)}", "G90", "M30"],
             "test", "試し用（向きを見る）"),
        Prog(_TEST_ONE + shift, "ONE POINT",
             ["G91", mv(-over0), dw(carto_nc.OVERRUN_DWELL), mv(over0), dw(dwell_s), "G90", "M30"],
             "test", "試し用（1点だけ）"),
    ]
    for p in tests:
        if p.number >= PROTECTED:
            raise ValueError(f"プログラム番号が O{p.number} になります。O{PROTECTED - 1} 以下になる番号にしてください")
    for p in stages:
        if p.number >= PROTECTED:
            raise ValueError(f"プログラム番号が O{p.number} になります。O{PROTECTED - 1} 以下になる番号にしてください")
    ordered = tests + [subs[n] for n in sorted(subs)] + [main] + stages
    return SubSet(ordered, shots, int(number), [p.number for p in stages], axis, reverse, len(sections))


# ---------------------------------------------------------------- 動きの並びに展開（試験・点の数の確認用）

def expand(progset, start=None):
    """start（既定は本体）から、サブを全部ほどいた動き [("move", 今の位置からの角度), ("dwell", 秒)]。
    carto_nc.build の動きと同じ形（G00 の差し分だけ）。試し用の G01 も move に数える。"""
    progs = progset.by_number()
    axis = progset.axis
    events, pos, depth = [], [0.0], [0]

    def go(n, d):
        depth[0] = max(depth[0], d)
        if d > 5:
            raise ValueError("サブの入れ子が深すぎます")
        for ln in progs[n].lines:
            if ln in ("G91", "G90", "G94", "M30", "M99"):
                continue
            m = re.match(r"^M98P(\d+)(?:L(\d+))?$", ln)
            if m:
                for _ in range(int(m.group(2) or 1)):
                    go(int(m.group(1)), d + 1)
                continue
            m = re.match(r"^G0[01]%s(-?[0-9.]+)(?:F[0-9.]+)?$" % axis, ln)
            if m:
                pos[0] += float(m.group(1))
                events.append(("move", round(pos[0], 4)))
                continue
            m = re.match(r"^G04X([0-9.]+)$", ln)
            if m:
                events.append(("dwell", float(m.group(1))))
                continue
            raise ValueError(f"読めない行: {ln}")
    go(progset.main if start is None else start, 0)
    return events, depth[0]


def flat_events(lines, axis="A"):
    """carto_nc.build が返す行（サブなし）から、expand と同じ形の動きを取る。"""
    events, pos = [], 0.0
    for ln in lines:
        m = re.match(r"^G00%s(-?[0-9.]+)$" % axis, ln)
        if m:
            pos += float(m.group(1))
            events.append(("move", round(pos, 4)))
            continue
        m = re.match(r"^G04X([0-9.]+)$", ln)
        if m:
            events.append(("dwell", float(m.group(1))))
    return events


def html_line(line):
    """1行を画面用の HTML に。測り方で変わる数字（角度・回数・秒・送り）を青い太字にする（番号 O…・M98 P… は黒のまま）。"""
    import html as _h

    def blue(m):
        return m.group(1) + '<b style="color:#1F5FBF">' + m.group(2) + "</b>"
    pat = re.compile(r"(G0[01][A-Z]|G04X|M98P\d+L|F)(-?[0-9.]+)")
    out, last = [], 0
    for m in pat.finditer(line):
        out.append(_h.escape(line[last:m.start()]))
        out.append(_h.escape(m.group(1)) + '<b style="color:#1F5FBF">' + _h.escape(m.group(2)) + "</b>")
        last = m.end()
    out.append(_h.escape(line[last:]))
    return "".join(out)
