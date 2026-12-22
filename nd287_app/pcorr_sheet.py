# -*- coding: utf-8 -*-
"""客先に渡すピッチエラー補正表（A4に印刷して渡す。2026-12-14 ゆうさん）。Qt なし。

客先の制御装置には社内で書かない。そのため「要るパラメータ」と「補正点ごとの補正量」を1枚の表にして渡す。
  FANUC   … 累積（各点に前の点との差。機械が基準点から積み上げる）。参考に各点の絶対補正も並べる。
  三菱    … 単一（各点にその点の補正量をそのまま）。
形は社内に見本が見つからなかったので自分で決めた: ①見出し（型式・機番・制御装置・軸・方式）②要るパラメータ③補正点の表④注意（未確認を含む）。
"""
import html

PORTRAIT_MAX_ROWS = 40   # これを超えたら横向き（A4縦に収まらない）


def orientation(n_rows):
    return "portrait" if n_rows <= PORTRAIT_MAX_ROWS else "landscape"


def _esc(x):
    return html.escape(str(x))


def sheet_data(params, maker, *, rotary, interval_deg):
    """画面と同じ params から、表に載せる中身を作る。
    返り値: dict(title, method, config=[(番号,意味,値)], head=[列名], rows=[[..]], notes=[..])"""
    if maker == "meldas":
        cfg = [(f"#{n}", f"{name}: {d}", v) for (n, name, v, d) in params["config"]]
        rows = [[f"#{no}", f"{a:g}", f"{v:+d}" if v else "0"] for (no, a, v) in params["data"]]
        head = ["補正データ番号", "角度[°]", "補正量（単一）"]
        title, method = "ピッチ誤差補正表（三菱）", "単一（各点にその点の補正量をそのまま入れる）"
    else:
        cfg = [(f"No.{n}", f"{d}（軸{ax}）", v) for (n, ax, v, d) in params["config"]]
        rows = [[str(no), f"{a:g}", f"{inc:+d}" if inc else "0", f"{cum:+d}" if cum else "0"]
                for (no, a, cum, inc) in params["points"]]
        if not rotary and params.get("abs_points"):
            a0, c0 = params["abs_points"][0]        # 負側の端の位置。番号は無い（積み上げの行き止まり）
            rows.insert(0, ["―", f"{a0:g}", "―", f"{c0:+d}" if c0 else "0"])
        head = ["補正点番号", "角度[°]", "補正量（累積用・前の点との差）", "参考: 絶対補正"]
        title, method = "ピッチエラー補正表（FANUC）", "累積（各点に前の点との差を入れ、機械が基準点から積み上げる）"
    method += "／回転軸（1回転で閉じる）" if rotary else "／直線軸"
    notes = list(params.get("notes", []))
    if maker == "meldas":
        notes.append("三菱の補正量の単位・#4007の単位・基準番号の置き方は説明書で未確認です。入れる前に説明書と突き合わせてください。")
    notes.append(f"補正間隔 {interval_deg:g}°。補正量の単位は検出単位（パラメータ表の値のとおり）。")
    return dict(title=title, method=method, config=cfg, head=head, rows=rows, notes=notes)


def build_html(sd, meta):
    """meta: [(項目, 値)]。A4に印刷する HTML（QTextDocument 用の素朴な HTML）。"""
    th = "style='border:1px solid #777;background:#e8edf3;padding:2px 6px;'"
    td = "style='border:1px solid #777;padding:2px 6px;text-align:right;'"
    tdl = "style='border:1px solid #777;padding:2px 6px;text-align:left;'"
    h = [f"<h2>{_esc(sd['title'])}</h2>"]
    h.append("<table cellspacing='0'>" + "".join(
        f"<tr><td {tdl}><b>{_esc(k)}</b></td><td {tdl}>{_esc(v)}</td></tr>" for k, v in
        list(meta) + [("入れ方", sd["method"])]) + "</table>")
    h.append("<h3>① 設定するパラメータ</h3><table cellspacing='0'><tr>"
             f"<th {th}>番号</th><th {th}>意味</th><th {th}>値</th></tr>"
             + "".join(f"<tr><td {tdl}>{_esc(a)}</td><td {tdl}>{_esc(b)}</td><td {td}>{_esc(c)}</td></tr>"
                       for a, b, c in sd["config"]) + "</table>")
    h.append("<h3>② 補正点ごとの補正量</h3><table cellspacing='0'><tr>"
             + "".join(f"<th {th}>{_esc(x)}</th>" for x in sd["head"]) + "</tr>"
             + "".join("<tr>" + "".join(f"<td {td}>{_esc(c)}</td>" for c in r) + "</tr>" for r in sd["rows"])
             + "</table>")
    h.append("<p style='font-size:9pt;'>" + "<br>".join("※ " + _esc(n) for n in sd["notes"]) + "</p>")
    return "".join(h)


def xlsx_sheets(sd, meta):
    """Excel 用のシート定義（excel_export.write_xlsx に渡す）。"""
    info = [[k, v] for k, v in list(meta) + [("入れ方", sd["method"])]]
    return [dict(name="パラメータ", headers=["番号", "意味", "値"],
                 rows=[list(c) for c in sd["config"]] + [[], *info]),
            dict(name="補正点", headers=sd["head"], rows=sd["rows"])]
