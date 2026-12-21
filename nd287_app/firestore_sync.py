# -*- coding: utf-8 -*-
"""product-inspection（Firebase/Firestore）への測定結果送信

product-inspection は Firestore の
    artifacts/{APP_DATA_ID}/public/data/{collection}/{docId}
にデータを置き、匿名認証ユーザーに読み書きを許可している
（firestore.rules で確認済み）。本モジュールは同じ場所の
rotaryMeasurements コレクションへ、セーブ時に測定結果を書き込む。

- 認証: Identity Toolkit REST の匿名サインアップ → idToken（期限内は再利用、
  refreshToken で更新）
- 書き込み: Firestore REST の PATCH（ドキュメントIDを指定して作成/上書き）
- 依存: 標準ライブラリのみ
"""

import base64
import json
import time
import urllib.error
import urllib.parse
import urllib.request

IDENTITY_BASE = "https://identitytoolkit.googleapis.com/v1"
SECURE_TOKEN_BASE = "https://securetoken.googleapis.com/v1"
FIRESTORE_BASE = "https://firestore.googleapis.com/v1"


# ──────────────────────────────────────────────
#  Firestore の値エンコード
# ──────────────────────────────────────────────

def to_firestore_value(value):
    if value is None:
        return {"nullValue": None}
    if isinstance(value, bool):
        return {"booleanValue": value}
    if isinstance(value, int):
        return {"integerValue": str(value)}
    if isinstance(value, float):
        return {"doubleValue": value}
    if isinstance(value, str):
        return {"stringValue": value}
    if isinstance(value, bytes):
        return {"stringValue": base64.b64encode(value).decode("ascii")}
    if isinstance(value, (list, tuple)):
        return {"arrayValue": {"values": [to_firestore_value(v) for v in value]}}
    if isinstance(value, dict):
        return {"mapValue": {"fields": to_firestore_fields(value)}}
    return {"stringValue": str(value)}


def to_firestore_fields(data: dict) -> dict:
    return {str(k): to_firestore_value(v) for k, v in data.items()}


def from_firestore_value(value: dict):
    if "nullValue" in value:
        return None
    if "booleanValue" in value:
        return value["booleanValue"]
    if "integerValue" in value:
        return int(value["integerValue"])
    if "doubleValue" in value:
        return float(value["doubleValue"])
    if "stringValue" in value:
        return value["stringValue"]
    if "timestampValue" in value:
        return value["timestampValue"]
    if "arrayValue" in value:
        return [from_firestore_value(v)
                for v in value["arrayValue"].get("values", [])]
    if "mapValue" in value:
        return from_firestore_fields(value["mapValue"].get("fields", {}))
    return None


def from_firestore_fields(fields: dict) -> dict:
    return {k: from_firestore_value(v) for k, v in (fields or {}).items()}


# ──────────────────────────────────────────────
#  匿名認証
# ──────────────────────────────────────────────

def anonymous_sign_in(api_key: str, timeout: float = 15.0) -> dict:
    """匿名ユーザーでサインインし {idToken, refreshToken, expiresIn} を返す"""
    url = f"{IDENTITY_BASE}/accounts:signUp?key={api_key}"
    body = json.dumps({"returnSecureToken": True}).encode("utf-8")
    request = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def refresh_id_token(api_key: str, refresh_token: str,
                     timeout: float = 15.0) -> dict:
    url = f"{SECURE_TOKEN_BASE}/token?key={api_key}"
    body = urllib.parse.urlencode({
        "grant_type": "refresh_token", "refresh_token": refresh_token,
    }).encode("utf-8")
    request = urllib.request.Request(
        url, data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return {"idToken": payload.get("id_token"),
            "refreshToken": payload.get("refresh_token"),
            "expiresIn": payload.get("expires_in", "3600")}


# ──────────────────────────────────────────────
#  送信クライアント
# ──────────────────────────────────────────────

class FirestoreSync:
    def __init__(self, api_key: str, project_id: str, app_data_id: str,
                 collection: str = "rotaryMeasurements"):
        self.api_key = api_key
        self.project_id = project_id
        self.app_data_id = app_data_id
        self.collection = collection
        self._id_token = None
        self._refresh_token = None
        self._token_expiry = 0.0

    def configured(self) -> bool:
        return bool(self.api_key and self.project_id and self.app_data_id)

    def _ensure_token(self):
        now = time.time()
        if self._id_token and now < self._token_expiry - 60:
            return
        if self._refresh_token:
            try:
                payload = refresh_id_token(self.api_key, self._refresh_token)
                self._id_token = payload["idToken"]
                self._refresh_token = payload.get("refreshToken", self._refresh_token)
                self._token_expiry = now + float(payload.get("expiresIn") or 3600)
                return
            except Exception:
                pass  # リフレッシュ失敗時は匿名サインインし直す
        payload = anonymous_sign_in(self.api_key)
        self._id_token = payload["idToken"]
        self._refresh_token = payload.get("refreshToken")
        self._token_expiry = now + float(payload.get("expiresIn") or 3600)

    def _document_url(self, doc_id: str, collection: str = None) -> str:
        col = collection or self.collection
        path = (f"projects/{self.project_id}/databases/(default)/documents/"
                f"artifacts/{self.app_data_id}/public/data/"
                f"{urllib.parse.quote(col)}/{urllib.parse.quote(doc_id)}")
        return f"{FIRESTORE_BASE}/{path}"

    def push_document(self, doc_id: str, data: dict,
                      collection: str = None, timeout: float = 20.0):
        """ドキュメントを作成/上書きする。(成功, メッセージ)"""
        if not self.configured():
            return False, "Web連携が未設定です（webapp_api_key など）"
        try:
            self._ensure_token()
            body = json.dumps({"fields": to_firestore_fields(data)}).encode("utf-8")
            request = urllib.request.Request(
                self._document_url(doc_id, collection), data=body, method="PATCH",
                headers={"Content-Type": "application/json",
                         "Authorization": f"Bearer {self._id_token}"})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                json.loads(response.read().decode("utf-8"))
            return True, f"Webアプリへ送信OK: {self.collection}/{doc_id}"
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:200]
            return False, f"送信失敗 HTTP {exc.code}: {detail}"
        except Exception as exc:
            return False, f"送信失敗: {exc}"

    def _collection_url(self, collection: str = None) -> str:
        col = collection or self.collection
        return (f"{FIRESTORE_BASE}/projects/{self.project_id}/databases/(default)/"
                f"documents/artifacts/{self.app_data_id}/public/data/"
                f"{urllib.parse.quote(col)}")

    def _data_document_url(self) -> str:
        """artifacts/{app_data_id}/public/data ドキュメント（各コレクションの親）。"""
        return (f"{FIRESTORE_BASE}/projects/{self.project_id}/databases/(default)/"
                f"documents/artifacts/{self.app_data_id}/public/data")

    def list_collection_ids(self, timeout: float = 20.0):
        """公開データ配下のコレクション名一覧を返す（rotaryMeasurements や制御装置など）。

        どのコレクションに制御装置情報があるか画面で選べるようにするための一覧。
        """
        if not self.configured():
            return []
        self._ensure_token()
        url = self._data_document_url() + ":listCollectionIds"
        body = json.dumps({"pageSize": 100}).encode("utf-8")
        request = urllib.request.Request(
            url, data=body, method="POST",
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {self._id_token}"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8") or "{}")
        return payload.get("collectionIds", [])

    def list_documents(self, collection: str = None, timeout: float = 20.0, where=None):
        """コレクション内のドキュメントを [(doc_id, fields_dict), …] で返す。
        where={欄: 値} は社内サーバー（pb_sync）と同じ口。Firebase では runQuery の等しい条件で絞る（読めなければ全部読んで手元で絞る）。
        2026-12-21 点検: 前は先頭300件しか読まず where も使わなかったので、指令が300件を超えると新しい指令を見落とした。"""
        if not self.configured():
            return []
        self._ensure_token()
        where = {k: v for k, v in (where or {}).items() if v not in (None, "")}
        if where:
            try:
                return self._run_query(collection, where, timeout)
            except Exception:
                pass
        out, token = [], ""
        for _ in range(30):                              # 300件×30頁まで
            url = self._collection_url(collection) + "?pageSize=300" + (f"&pageToken={urllib.parse.quote(token)}" if token else "")
            request = urllib.request.Request(url, headers={"Authorization": f"Bearer {self._id_token}"})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8") or "{}")
            for doc in payload.get("documents", []):
                fields = from_firestore_fields(doc.get("fields", {}))
                if all(str(fields.get(k)) == str(v) for k, v in where.items()):
                    out.append((doc["name"].rsplit("/", 1)[1], fields))
            token = payload.get("nextPageToken") or ""
            if not token:
                break
        return out

    def _run_query(self, collection, where, timeout):
        col = collection or self.collection
        filters = [{"fieldFilter": {"field": {"fieldPath": k}, "op": "EQUAL",
                                    "value": to_firestore_fields({"v": v})["v"]}} for k, v in where.items()]
        where_q = filters[0] if len(filters) == 1 else {"compositeFilter": {"op": "AND", "filters": filters}}
        body = json.dumps({"structuredQuery": {"from": [{"collectionId": col}], "where": where_q, "limit": 1000}}).encode("utf-8")
        request = urllib.request.Request(
            self._data_document_url() + ":runQuery", data=body, method="POST",
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self._id_token}"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            rows = json.loads(response.read().decode("utf-8") or "[]")
        out = []
        for r in rows or []:
            doc = r.get("document")
            if doc:
                out.append((doc["name"].rsplit("/", 1)[1], from_firestore_fields(doc.get("fields", {}))))
        return out

    def get_document(self, doc_id: str, collection: str = None, timeout: float = 20.0):
        """1件読む。無ければ None。社内サーバー（pb_sync）と同じ口（製品検査の今の作業・不良内容の一覧を読む窓が使う）。
        2026-12-21 点検: Firebase の時はこれが無く、小さな窓に製品検査の今の作業も不良内容の一覧も出なかった。"""
        if not self.configured():
            return None
        self._ensure_token()
        request = urllib.request.Request(self._document_url(doc_id, collection),
                                         headers={"Authorization": f"Bearer {self._id_token}"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                doc = json.loads(response.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise
        return from_firestore_fields(doc.get("fields", {}))

    def update_fields(self, doc_id: str, fields: dict, collection: str = None,
                      timeout: float = 20.0):
        """指定フィールドだけ更新する（updateMaskで部分更新）。(成功, メッセージ)"""
        try:
            self._ensure_token()
            mask = "&".join(f"updateMask.fieldPaths={urllib.parse.quote(k)}"
                            for k in fields)
            url = self._document_url(doc_id, collection) + "?" + mask
            body = json.dumps({"fields": to_firestore_fields(fields)}).encode("utf-8")
            request = urllib.request.Request(
                url, data=body, method="PATCH",
                headers={"Content-Type": "application/json",
                         "Authorization": f"Bearer {self._id_token}"})
            with urllib.request.urlopen(request, timeout=timeout):
                pass
            return True, "更新OK"
        except Exception as exc:
            return False, f"更新失敗: {exc}"

    def delete_document(self, doc_id: str, collection: str = None,
                        timeout: float = 20.0):
        """テスト用: ドキュメントを削除する。(成功, メッセージ)"""
        try:
            self._ensure_token()
            request = urllib.request.Request(
                self._document_url(doc_id, collection), method="DELETE",
                headers={"Authorization": f"Bearer {self._id_token}"})
            with urllib.request.urlopen(request, timeout=timeout):
                pass
            return True, "削除OK"
        except Exception as exc:
            return False, f"削除失敗: {exc}"


ADJACENT_LIMIT = 10.0   # 隣接誤差の統一規格[秒]（gui.ADJACENT_SPEC と同じ。単一誤差は参考なので見ない）


def ng_items(results, adjacent_limit=None) -> list:
    """結果行のうち規格外の物の名前。
    「NG…」で始まる値（傾きの判定など）に加え、値の後ろに NG が付く行（総合バックラッシ）と、
    10秒を超えた隣接誤差も数える。2026-12-20: 画面はバックラッシNGなのに「判定 OK」で送っていた。"""
    out = []
    for k, v in results:
        name, value = str(k), str(v).strip()
        ng = value.startswith("NG") or (name.startswith("総合バックラッシ") and value.endswith("NG"))
        if not ng and name.endswith("隣接誤差"):
            try:
                ng = float(value.rstrip('"')) > (ADJACENT_LIMIT if adjacent_limit is None else adjacent_limit)
            except ValueError:
                pass
        if ng:
            out.append(name)
    return out


def overall_judgement(results, adjacent_limit=None) -> str:
    """結果行（[項目, 値]の列）から総合判定を出す。NGが1つでもあればNG。
    adjacent_limit: 型式の精度規格の隣接誤差（無ければ統一規格10秒）。型式の割出精度などは「精度規格 …」の行が NG を持つ。"""
    if ng_items(results, adjacent_limit):
        return "NG"
    values = [str(v).strip() for _, v in results]
    if any(v.startswith("OK") or v.endswith("OK") for v in values):
        return "OK"
    return "判定なし"


def build_measurement_doc(*, model, machine, operator, date, temperature, mode,
                          results, comment="", plot_png: bytes = None,
                          saved_files=None, adjacent_limit=None) -> dict:
    """セーブ時にFirestoreへ送るドキュメントを組み立てる（純関数）"""
    doc = dict(
        source="nd287_app",
        model=model, machine=machine, operator=operator,
        date=date, temperature=temperature, mode=mode,
        comment=comment,
        judgement=overall_judgement(results, adjacent_limit),
        results=[{"item": k, "value": str(v)} for k, v in results],
        savedAt=time.strftime("%Y-%m-%dT%H:%M:%S"),
        savedAtEpoch=int(time.time() * 1000),
    )
    if saved_files:
        doc["savedFiles"] = [str(p) for p in saved_files]
    if plot_png:
        doc["plotPng"] = base64.b64encode(plot_png).decode("ascii")
    return doc
