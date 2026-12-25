"""試験用の「測定条件_種類別.xlsx」を、試験の中で作る（会社の表の写しを /tmp に置いて読むのをやめる）。
列は会社の表と同じ。行は RTV-223 と RTV-223,SA の分だけ（試験が使う物）。"""
from pathlib import Path

ROT_HEAD = ['型式', '測定の種類', 'スケール名', '歯数', 'ホイール刻み', 'ウォーム刻み', 'ウォーム範囲', 'ウォーム開始', 'ブロック数', '回数',
            '再現開始', '再現終了', 'メモ', 'MINA', 'MINB', 'MAXA', 'MAXB', '傾きH', '傾きW', '条件の名前']
TILT_HEAD = ['型式', '測定の種類', 'スケール名', '開始角度', '終了角度', '刻み', 'ウォーム刻み', 'ウォーム範囲', 'ウォーム開始', 'ブロック数', '回数',
             '再現開始', '再現終了', 'メモ', '傾きH', '傾きW', '条件の名前']
BASE_ROWS = [
    ('RTV-223', None, None, None, 10, 0.5, 5, 0, None, None, None, None, '今までの登録（試験用）'),
    ('RTV-223', 'セミ・駆動装置', None, None, 10, 0.5, 5, 0, None, None, None, None, '試験用'),
    ('RTV-223,SA', 'セミ・モーター', None, None, 5, 0.5, 5, 0, 4, 7, 0, 270, '試験用'),
    ('RTV-223,SA', 'セミ・駆動装置', None, None, 10, 0.5, 5, 0, None, None, None, None, '試験用'),
    ('RTV-223,SA', 'フル・スケール付き', None, None, 10, 0.5, 5, 0, 4, 7, 0, 270, '試験用'),
]
SC_ROWS = [
    ('RTV-223,SC', 'セミ・モーター', None, None, 5, 0.5, 5, 0, 4, 7, 0, 270, '試験用の行'),
    ('RTV-223,SC', 'フル・スケール付き', None, None, 10, 0.5, 5, 0, 4, 7, 0, 270, '試験用の行'),
]


def make(path, extra=()):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "回転"
    ws.append(ROT_HEAD)
    for r in list(BASE_ROWS) + list(extra):
        ws.append(list(r))
    t = wb.create_sheet("傾斜")
    t.append(TILT_HEAD)
    w = wb.create_sheet("測る予定")
    w.append(['型式', '回転/傾斜', 'フルで測る', 'セミで測る', 'セミの種類', 'メモ'])
    d = wb.create_sheet("説明")
    d.append(['測定条件を、測定の種類ごとに登録する表です。アプリはこの表を読みます（書き換えません）。'])
    wb.save(str(path))
    return Path(path)
