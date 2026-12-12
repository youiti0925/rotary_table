# -*- coding: utf-8 -*-
"""今回なにを測るか（1か所だけに持つ入れ物）。

2026-12-12 画面写真の矛盾の洗い出し「原因1」: 型式・回転か傾斜か・種類・条件の出どころ・号機を、頁ごとに別々に
覚えていたため、決めたことを聞き直したり、前の製品の値が残ったりした。ここに1つだけ持ち、主画面・はじめてモード・
機械に入れる画面は、ここを読む・ここに書くだけにする。Qt を使わない（試験で単体に使える）。

持ち主は主画面（MainWindow.now）に1つだけ。
- 読む: now.tilt などをそのまま読む。
- 書く: now.set(tilt=True) など。変わった項目の名前の組が、listeners に渡る。
- 型式が変わった: now.set_model(m)。型式以外は全部「まだ」（None・空）に戻る。前の製品の値は残さない。
"""

FIELDS = ("model", "seiban", "tilt", "what", "cond_source", "unit", "products", "cond_once", "rz_once")
COND_SOURCES = ("登録", "会社の一覧", "過去の測定", "式の仮", "手(今回だけ)")


class MeasureNow:
    def __init__(self):
        self.kind = {False: "", True: ""}          # 軸（False=回転／True=傾斜）ごとの測定の種類。主画面の kind_by_axis と同じ dict
        self.listeners = []
        self._clear(keep_model=False)

    def _clear(self, keep_model):
        if not keep_model:
            self.model = ""
        self.seiban = ""
        self.tilt = None                           # None=まだ／False=回転／True=傾斜
        self.what = None                           # None／"division"／"repeat"／"both"
        self.cond_source = {False: None, True: None}
        self.unit = ""
        self.products = []
        self.cond_once = ""                        # 今回だけ手で入れた型式（登録していない）
        self.rz_once = {}                          # フルクロのあと続けてセミクロ（今回だけ）
        for t in (False, True):                    # dict は入れ替えず中身だけ消す（主画面が同じ dict を持っている）
            self.kind[t] = ""

    def _tell(self, changed):
        if not changed:
            return
        for fn in list(self.listeners):
            try:
                fn(frozenset(changed))
            except Exception:
                pass

    def set(self, **kw):
        changed = set()
        for k, v in kw.items():
            if k == "kind":                        # kind=(tilt, 種類)
                t, name = v
                if self.kind.get(bool(t), "") != (name or ""):
                    self.kind[bool(t)] = name or ""
                    changed.add("kind")
                continue
            if k == "cond_source":                 # cond_source=(tilt, 出どころ)
                t, src = v
                if self.cond_source.get(bool(t)) != src:
                    self.cond_source[bool(t)] = src
                    changed.add("cond_source")
                continue
            if k not in FIELDS:
                raise KeyError(k)
            if getattr(self, k) != v:
                setattr(self, k, v)
                changed.add(k)
        self._tell(changed)
        return changed

    def set_model(self, model):
        """型式が変わったら、型式以外を全部「まだ」に戻す（同じ型式なら何もしない）。"""
        model = (model or "").strip()
        if model == self.model:
            return set()
        self._clear(keep_model=False)
        self.model = model
        self._tell({"model", "reset"})
        return {"model", "reset"}

    def snapshot(self):
        d = {k: getattr(self, k) for k in FIELDS}
        d["kind"] = dict(self.kind)
        d["cond_source"] = dict(self.cond_source)
        return d
