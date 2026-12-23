"""偽物の機械: アプリが作った測定プログラム（文字）を1行ずつたどり、完了信号（M80）のたびに「その時の軸の位置」を返す。

本物の機械と同じく、G91（今の位置からの移動量）の軸の指令を足していくだけ。サブプログラム（M98 P… L…）も呼ぶ。
カウンター（表示器）は M80 のたびにその位置を送ってくる物として使う（tests/test_measure_order.py）。"""
import re


def positions(text, axis="Z", mcode="M80", start=0.0):
    progs, cur = {}, None
    for line in text.replace("\r", "").split("\n"):
        line = re.sub(r"\(.*?\)", "", line).strip()
        if not line or line == "%":
            continue
        m = re.match(r"O(\d+)", line)
        if m:
            cur = int(m.group(1))
            progs[cur] = []
            line = line[m.end():].strip()
            if not line:
                continue
        progs[cur].append(line)
    main = next(iter(progs))
    pos, out = [float(start)], []

    def run(no, depth=0):
        assert depth < 8
        for line in progs[no]:
            if line.startswith("G04"):
                continue                                   # 待ち（G04 X… の X は軸ではない）
            m = re.search(r"M98P(\d+)(?:L(\d+))?", line)
            if m:
                for _ in range(int(m.group(2) or 1)):
                    run(int(m.group(1)), depth + 1)
                continue
            m = re.search(axis + r"(-?\d*\.?\d*)", line)
            if m and m.group(1) not in ("", "-"):
                pos[0] += float(m.group(1))
            if mcode in line:
                out.append(pos[0])
            if "M99" in line:
                return
            if "M30" in line:
                return
    run(main)
    return out
