# -*- coding: utf-8 -*-
"""型式から製品データ（T/R の .prm）を探して、使える可能性のあるパラメータを一覧にする（Qt なし）。

なぜ: 修理品など受注伝票番号が無いものは、受注番号で探す今の入口（seiban_flow.find_seiban_files）では
製品データに届かない（2026-12-05 利用者）。型式で共有の製品データを探し、候補を一覧で見せて人が選ぶ。
選んだあとは受注番号で探したときと同じ流れ（使える制御装置のリスト → 人が選ぶ → つなぐ → 軸は自動）。

一覧の1行 = 中身が同じ製品データのまとまり:
  - 同じ受注伝票番号の T（傾斜）と R（回転）は組（2軸）として1行にする。
  - 中身（パラメータの値。個体データ 1850〜1852 は除く）・モーター・検出器が同じものは1行にまとめ、
    件数と伝票番号の一覧を持つ。使うのは、そのうち番号のいちばん大きい（新しい）伝票のデータ。
各行に出すもの（利用者の指定）: モーター型式・2軸か・ファナックか・モーター容量・フルクロ/セミクロ・
フルクロなら位置を読む検出器（Separate Detector 欄）。

読むだけ。共有の製品データ（約1.6万件）は1件ずつ開くと遅い（1件約20ms）ので、
  1) 先頭 4KB だけ読んだ見出し（型式・モーターなど）を索引に保存し、更新日時と大きさが同じものは読み直さない
  2) 型式が合ったものだけ全文を読み（フル/セミ・2020・中身）、それも索引に保存する
"""
import hashlib
import json
import os
import re
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import fanuc_param, prm_format, seiban_flow

INDEX_VERSION = 1
DETAIL_VERSION = 2                            # 全文の読み方を変えたら上げる（2: 1815 の * の桁を読む）。古い結果は読み直す
INDEX_NAME = "製品の一覧索引.json"
EXTS = (".prm", ".txt", ".dat")
SAME_EXCLUDE = ("1850", "1851", "1852")      # 個体データ（param_build.ZERO_INDIVIDUAL_PARAMS と同じ。中身の比べには入れない）
MAX_DETAIL = 800                              # 1回の検索で全文を読む上限（索引にあるものは数えない）

HEAD_KEYS = {"Seiban": "seiban", "Model": "model", "Axis": "axis", "Motor Model": "motor",
             "Motor Number": "motor_no", "Motor Detector": "motor_det", "Separate Detector": "sep_det",
             "Separate Convert.": "sep_conv", "Servo Amp Model": "amp", "Gear Rate": "gear", "DATE": "date"}


# ------------------------------------------------------------------ 型式の照合
def norm_model(s) -> str:
    """全角→半角・大文字・空白とハイフンを詰める（RTV - 231 も ＲＴＶ２３１ も RTV231）。"""
    t = unicodedata.normalize("NFKC", str(s or "")).upper()
    return re.sub(r"[\s\-_‐−ー]", "", t)


def match_level(query, model):
    """0=型式がそのまま同じ／1=カンマの前が同じ（RTV-231 と RTV-231,AA）／2=入れた文字を含む。合わなければ None。"""
    q, m = norm_model(query), norm_model(model)
    if not q or not m:
        return None
    if q == m:
        return 0
    if q.split(",")[0] == m.split(",")[0]:
        return 1
    if q in m:
        return 2
    return None


# ------------------------------------------------------------------ 索引
def _load(path):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        if d.get("v") == INDEX_VERSION and isinstance(d.get("f"), dict):
            return d["f"]
    except Exception:
        pass
    return {}


def _save(path, files):
    try:
        tmp = str(path) + ".tmp"
        Path(tmp).write_text(json.dumps({"v": INDEX_VERSION, "f": files}, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    except Exception:
        pass                                   # 索引が書けなくても探せる（毎回読むので遅いだけ）


def _seiban_of(name, head_seiban):
    s = str(head_seiban or "").strip()
    if s:
        return s
    m = re.match(r"\d+", name[1:])
    return m.group(0) if m else name.rpartition(".")[0][1:]


def read_head(path) -> dict:
    """先頭 4KB の見出し（.prm のヘッダ）。N 形式（ヘッダ無し）は空の欄になる。"""
    with open(path, "rb") as fh:
        hb = fh.read(4096)
    doc = prm_format.parse_prm(hb.decode("cp932", errors="replace"))
    return {v: prm_format.header_get(doc, k, "").strip() for k, v in HEAD_KEYS.items()}


def loop_mode(value, bit=1, full_when=1) -> str:
    """製品データの 1815 からフル/セミ。'フル'／'セミ'／'機械'（その桁が * ＝製品は決めず、機械の値のまま）／''（行が無い・読めない）。
    社内の .prm のビットの値は '**0*****' のように * が混ざる（* の桁は書かない）。fanuc_param.closed_loop_mode は
    0/1 だけの並びしか読めず、* が1つでもあると読めない（会社PC で TWA-160 の一部が「不明」になった。2026-12-05）。"""
    if value is None:
        return ""
    s = str(value).strip().lstrip("'\"").strip()
    if len(s) > 1 and set(s) <= set("01*"):
        s = s.rjust(bit + 1, "*")
        c = s[len(s) - 1 - bit]
        if c == "*":
            return "機械"
        return "フル" if int(c) == full_when else "セミ"
    return fanuc_param.closed_loop_mode(value, bit, full_when)


def read_detail(path, loop=("1815", 1, 1)) -> dict:
    """全文を読んで: フル/セミ（1815 #1）・2020・系統（FANUC か）・中身の指紋（個体データを除く値）。"""
    text = Path(path).read_bytes().decode("cp932", errors="replace")
    head = {}
    if fanuc_param.looks_like_fanuc_prm(text):          # 実機の N 形式。ヘッダが無いので値だけ
        vals = {}
        for ln in text.splitlines():
            m = re.match(r"N0*(\d+)", ln.strip())
            if m:
                vals[m.group(1)] = ln.strip()
        system, mode, motor_id = "FANUC", "", ""
    else:
        doc = prm_format.parse_prm(text)
        head = {v: prm_format.header_get(doc, k, "").strip() for k, v in HEAD_KEYS.items()}
        vals = {n: v for (n, v, _j, _e) in prm_format.iter_params(doc) if v != ""}
        system = seiban_flow.detect_system(text, head.get("motor", ""), head.get("amp", ""))
        mode = loop_mode(vals.get(str(loop[0])), int(loop[1]), int(loop[2]))
        motor_id = str(vals.get("2020") or "").strip().lstrip("'")
    same = hashlib.sha1("\n".join(f"{k}={vals[k]}" for k in sorted(vals) if k not in SAME_EXCLUDE)
                        .encode("utf-8")).hexdigest()[:16]
    return {"system": system, "mode": mode, "motor_id": motor_id, "same": same, "n": len(vals), "dv": DETAIL_VERSION}


WORKERS = 16                                  # 共有のファイルを同時に開く数（1件ずつだと約1.6万件で 469 秒かかった。2026-12-05 会社PC）
_scan_lock = threading.Lock()                  # 索引を作るのは同時に1つだけ（先に始めた分を待って使う）
STATE = {"done": 0, "total": 0, "busy": False, "started": 0.0}     # 進み具合（裏で作っている分も、待つ側が見られる）


def eta_text(done, total, started):
    """「残り 約3分」。始めて間もないときや、残りが分からないときは空。"""
    el = time.time() - started
    if done < 50 or el < 2 or total <= done:
        return ""
    left = el / done * (total - done)
    return f"残り 約{int(left // 60) + 1}分" if left >= 60 else f"残り 約{max(1, int(left))}秒"


def scan(folder, *, index_path="", cancel=None, progress=None, prefixes=("T", "R"), workers=WORKERS):
    """製品の場所の全ファイルの見出し {名前: rec}。rec は HEAD_KEYS の欄＋ "sig"（更新日時・大きさ）＋（読んだものは）"d"（全文の結果）。
    更新日時と大きさが同じものは索引から返す（読むのは新しい・変わったものだけ。同時に workers 本ずつ開く）。
    cancel() が真なら None。progress(済み, 全部) を時々呼ぶ。ほかで作っている最中なら、それを待ってから索引を使う。"""
    t_wait = time.time()
    while not _scan_lock.acquire(timeout=0.5):        # 裏で作っている最中（開いたときに始めた分）→ その進み具合を見せて待つ
        if cancel and cancel():
            return None
        if progress and STATE["busy"]:
            progress(STATE["done"], STATE["total"])
    try:
        return _scan(folder, index_path, cancel, progress, prefixes, workers)
    finally:
        STATE["busy"] = False
        _scan_lock.release()


def _scan(folder, index_path, cancel, progress, prefixes, workers):
    cache = _load(index_path) if index_path else {}
    with os.scandir(folder) as it:
        entries = sorted((e for e in it
                          if e.name[:1].upper() in prefixes
                          and ("." + e.name.rpartition(".")[2].lower()) in EXTS),
                         key=lambda e: e.name)
    out, todo, total = {}, [], len(entries)
    for e in entries:
        try:
            st = e.stat()                             # Windows は一覧と一緒に来るので速い（ファイルは開かない）
            if not e.is_file():
                continue
            sig = [int(st.st_mtime_ns), int(st.st_size)]
        except OSError:
            continue
        c = cache.get(e.name)
        if c and c.get("sig") == sig:
            out[e.name] = c
        else:
            todo.append((e.name, e.path, sig))
    STATE.update(done=total - len(todo), total=total, busy=True, started=time.time())
    if progress:
        progress(STATE["done"], total)

    def one(item):
        name, path, sig = item
        try:
            rec = read_head(path)
        except Exception:
            rec = {v: "" for v in HEAD_KEYS.values()}
        rec["sig"] = sig
        return name, rec
    dirty = False
    if todo:
        with ThreadPoolExecutor(max_workers=max(1, int(workers))) as ex:
            futs = [ex.submit(one, t) for t in todo]
            for n, f in enumerate(as_completed(futs)):
                name, rec = f.result()
                out[name] = rec
                dirty = True
                STATE["done"] += 1
                if cancel and cancel():
                    for x in futs:
                        x.cancel()
                    if index_path:
                        _save(index_path, {**cache, **out})      # 止めても、読んだ所までは次に使う
                    return None
                if progress and n % 100 == 0:
                    progress(STATE["done"], total)
                if index_path and n % 2000 == 1999:
                    _save(index_path, {**cache, **out})
    if progress:
        progress(total, total)
    if index_path and (dirty or len(out) != len(cache)):
        _save(index_path, out)
    return out


def warm(folder, index_path):
    """画面を開いたときに、裏で索引を作っておく（読むだけ）。型式で探すときには、もうできているか、続きから待つだけになる。"""
    from .settings import background_search_on
    if not background_search_on() or not folder or not index_path or _scan_lock.locked():
        return None

    def run():
        try:
            if Path(folder).is_dir():
                scan(folder, index_path=index_path)
        except Exception:
            pass
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


# ------------------------------------------------------------------ 一覧
def axis_info(rec, motor_caps=None) -> dict:
    """1ファイル（1軸ぶん）の、一覧に出す中身。"""
    d = rec.get("d") or {}
    cap, src = seiban_flow.product_capacity(rec.get("amp", ""), rec.get("motor", ""), rec.get("motor_no", ""),
                                            d.get("motor_id", ""), motor_caps)
    mode = d.get("mode", "")
    return {"kind": seiban_flow.PREFIX_KIND.get((rec.get("axis") or "")[:1].upper(), rec.get("_kind", "")),
            "motor": rec.get("motor", ""), "motor_no": rec.get("motor_no", ""), "motor_id": d.get("motor_id", ""),
            "system": d.get("system") or seiban_flow.detect_system("", rec.get("motor", ""), rec.get("amp", "")),
            "capacity": cap, "capacity_src": src, "voltage": seiban_flow.motor_voltage(rec.get("motor", "")),
            "mode": mode, "encoder": rec.get("sep_det", "") if mode == "フル" else "",
            "motor_det": rec.get("motor_det", ""), "gear": str(rec.get("gear", "")).lstrip("'"),
            "dd": seiban_flow.is_dd_motor(rec.get("motor", ""))}


def _snum(s):
    m = re.match(r"\d+", str(s or ""))
    return int(m.group(0)) if m else -1


def search(folder, query, *, index_path="", motor_caps=None, loop=("1815", 1, 1), cancel=None, progress=None,
           max_detail=MAX_DETAIL):
    """型式で製品データを探して、中身の同じものをまとめた一覧を返す。読むだけ。
    戻り値 None（止めた）か dict:
      groups … [{"level","model","two_axis","axes":[axis_info...],"files":{種別: パス},"seiban"（使う伝票）,
                 "seibans"（同じ中身の伝票。新しい順）,"count","fanuc"（全部の軸が FANUC）,"date"}]
      n_files（型式が合ったファイルの数）・n_index（索引の件数）・too_many（全文を読む上限に当たった）"""
    if not str(query or "").strip() or not folder or not Path(folder).is_dir():
        return {"groups": [], "n_files": 0, "n_index": 0, "too_many": False}
    heads = scan(folder, index_path=index_path, cancel=cancel, progress=progress)
    if heads is None:
        return None
    by_seiban = {}
    for name, rec in heads.items():
        sb = _seiban_of(name, rec.get("seiban"))
        kind = seiban_flow.PREFIX_KIND.get(name[:1].upper(), "")
        by_seiban.setdefault(sb, {}).setdefault(kind, name)    # 同じ伝票・同じ種別が2本あれば名前順の先（find_seiban_files と同じ）
    hit_seibans = {}
    for name, rec in heads.items():
        lv = match_level(query, rec.get("model"))
        if lv is None:
            continue
        sb = _seiban_of(name, rec.get("seiban"))
        hit_seibans[sb] = min(lv, hit_seibans.get(sb, 9))
    # 型式が合った伝票のファイル（組の相手も）の全文を読む（索引に無いものだけ。上限あり）
    want = [(sb, kind, name) for sb in hit_seibans for kind, name in by_seiban.get(sb, {}).items()]
    need = [name for sb, kind, name in sorted(want, key=lambda t: -_snum(t[0]))
            if not (heads[name].get("d") and heads[name]["d"].get("loop") == list(map(str, loop))
                    and heads[name]["d"].get("dv") == DETAIL_VERSION)]
    too_many = len(need) > max_detail
    need = need[:max_detail]
    dirty = False
    if need:
        def one(name):
            try:
                d = read_detail(str(Path(folder) / name), loop)
                d["loop"] = list(map(str, loop))
                return name, d
            except Exception:
                return name, None
        with ThreadPoolExecutor(max_workers=WORKERS) as ex:
            futs = [ex.submit(one, n) for n in need]
            for i, f in enumerate(as_completed(futs)):
                name, d = f.result()
                if d is not None:
                    heads[name]["d"] = d
                    dirty = True
                if cancel and cancel():
                    for x in futs:
                        x.cancel()
                    break
                if progress and i % 20 == 0:
                    progress(-1 - i, len(need))            # 負の数＝全文を読んでいる途中
    if index_path and dirty:
        _save(index_path, heads)
    groups = {}
    n_files = 0
    for sb, lv in hit_seibans.items():
        files = by_seiban.get(sb, {})
        recs = []
        for kind in ("傾斜", "回転"):
            name = files.get(kind)
            if not name or not (heads[name].get("d")):
                continue
            r = dict(heads[name])
            r["_kind"] = kind
            recs.append((kind, name, r))
        if not recs:
            continue
        n_files += len(recs)
        axes = [axis_info(r, motor_caps) for _k, _n, r in recs]
        for a, (kind, _n, _r) in zip(axes, recs):
            a["kind"] = a["kind"] or kind
        key = tuple((a["kind"], a["motor"], a["motor_no"], a["mode"], a["encoder"], a["gear"], a["system"],
                     r["d"].get("same", "")) for a, (_k, _n, r) in zip(axes, recs))
        model = next((r.get("model") for _k, _n, r in recs if r.get("model")), "")
        g = groups.get(key)
        if g is None:
            g = groups[key] = {"level": lv, "model": model, "axes": axes, "two_axis": len(axes) >= 2,
                               "files": {}, "seiban": "", "seibans": [], "count": 0, "date": "",
                               "fanuc": all(a["system"] == "FANUC" for a in axes)}
        g["level"] = min(g["level"], lv)
        g["seibans"].append(sb)
        g["count"] += 1
        if _snum(sb) > _snum(g["seiban"]) or not g["seiban"]:
            g["seiban"] = sb
            g["model"] = model or g["model"]
            g["files"] = {k: str(Path(folder) / n) for k, n, _r in recs}
            g["date"] = next((r.get("date") for _k, _n, r in recs if r.get("date")), "")
    out = list(groups.values())
    for g in out:
        g["seibans"].sort(key=_snum, reverse=True)
    out.sort(key=lambda g: (not g["fanuc"], g["level"], -g["count"], -_snum(g["seiban"])))
    return {"groups": out, "n_files": n_files, "n_index": len(heads), "too_many": too_many}


# ------------------------------------------------------------------ 画面に出す文
def axes_text(g) -> str:
    """軸の欄: 2軸（傾斜＋回転）／回転だけ／傾斜だけ。"""
    kinds = [a["kind"] for a in g["axes"]]
    if len(kinds) >= 2:
        return "2軸（" + "＋".join(kinds) + "）"
    return (kinds[0] + "だけ") if kinds else "—"


def loop_text(a) -> str:
    return {"フル": "フルクロ", "セミ": "セミクロ", "機械": "決めていない（機械のまま）"}.get(a.get("mode"), "不明（1815 が読めない）")


def encoder_text(a) -> str:
    if a.get("mode") != "フル":
        return "—"
    return a.get("encoder") or "（データに記載なし）"


def capacity_text(a) -> str:
    if a.get("system") != "FANUC":
        return "—"
    return " ".join(x for x in (a.get("capacity") or "容量不明", a.get("voltage") or "") if x)


def system_text(a) -> str:
    return "ファナック" if a.get("system") == "FANUC" else (a.get("system") or "不明")


def group_from_item(fdict, source_label, loop=("1815", 1, 1)) -> dict:
    """かんたん作成の特注パラ（Excel）・登録(DB)の候補（_custom_item / _db_item の形）→ 一覧の1行（product の行と同じ形）。
    検出器は特注・登録には書いてないので出さない。フル/セミは値に 1815 があれば読む。"""
    m = fdict.get("meta") or {}
    vals = fdict.get("values") or {}
    mode = loop_mode(vals.get(str(loop[0])), int(loop[1]), int(loop[2])) if vals else ""
    a = {"kind": fdict.get("kind") or m.get("kind") or "回転", "motor": m.get("motor", ""),
         "motor_no": m.get("motor_no", ""), "motor_id": "", "system": m.get("system") or "FANUC",
         "capacity": m.get("capacity", ""), "capacity_src": m.get("capacity_src", ""), "voltage": m.get("voltage", ""),
         "mode": mode, "encoder": "", "motor_det": "", "gear": str(m.get("gear") or m.get("gear_db") or "").lstrip("'"),
         "dd": bool(m.get("dd"))}
    return {"level": 9, "model": m.get("model", ""), "axes": [a], "two_axis": False, "files": {},
            "seiban": "", "seibans": [], "count": 1, "date": "", "fanuc": a["system"] == "FANUC",
            "source": source_label, "item": fdict, "name": fdict.get("name", "")}


def group_from_items(fdicts, source_label, loop=("1815", 1, 1), note="") -> dict:
    """特注パラ1ファイル（回転・傾斜の1〜2軸ぶんの候補）→ 一覧の1行。2軸なら two_axis（製品データの T と R の組と同じ形）。
    g["item"] は先頭の1件（型式の標準に出どころを残す用）、g["items"] が全部。"""
    gs = [group_from_item(f, source_label, loop) for f in fdicts]
    g = dict(gs[0])
    g["axes"] = [x["axes"][0] for x in gs]
    g["two_axis"] = len(gs) > 1
    g["items"] = list(fdicts)
    if note:
        g["name"] = f"{g.get('name', '')}　{note}".strip()
    return g


def source_text(g) -> str:
    """もとのデータの欄: 受注伝票の製品データなら番号と件数、特注・登録ならその名前。"""
    if g.get("source"):
        return f"{g['source']}（{g.get('name') or ''}）".replace("（）", "")
    more = f"・同じ中身 {g['count']}件" if g.get("count", 1) > 1 else ""
    return f"伝票 {g.get('seiban') or '—'}{more}"


def card_lines(g) -> list:
    """はじめてモードの札に出す行（1行目: 型式・軸・メーカー、軸ごとに モーター・容量・フル/セミ・検出器、最後にもとのデータ）。"""
    a0 = g["axes"][0] if g.get("axes") else {}
    lines = [f"{g.get('model') or '型式なし'}　{axes_text(g)}　{system_text(a0)}"]
    for a in g.get("axes") or []:
        loop = loop_text(a)
        if a.get("mode") == "フル":
            loop += f"・検出器 {encoder_text(a)}"
        head = f"{a['kind']}: " if g.get("two_axis") else ""
        lines.append(f"{head}{a.get('motor') or 'モーター不明'}（{capacity_text(a)}）　{loop}")
    lines.append(source_text(g))
    return lines
