# -*- coding: utf-8 -*-
"""社内サーバー（PocketBase・CR0230）への読み書き。FirestoreSync と同じ形で使える。

2026-12-20 ゆうさん: 製品検査は 12/21 から社内サーバーで動く。分割測定アプリとの連動
（rotaryMeasurements / rotaryCommands / rotaryEvents）も社内サーバーへ向ける。
「検査アプリが親（指示を出す方）」。

社内サーバーの形（final_inspection の tools/migration/pbSchema.mjs・
product-inspection の src/data/pbDocStore.js を読んで合わせた）:
- 1書類 = 棚 `docs` の1行 {ns, col, docId, data(JSON), rev, lastCmd, lastCmdHash, lastCmdAt}。
  ns は製品検査なら "product-inspection-v1"（Firestore の artifacts/{ここ}）。
- 新しく作る: rev=1 で create（作成は UNIQUE(ns,col,docId) で1台に決まる）。
- 直す: 棚 `doc_gates` に {scope:"doc:ns/col/docId", claimId:"rev:N"} を create して
  「rev を N→N+1 に進める権利」を取ってから update（rev=N+1）。取れなければ読み直して、もう一度。
  ⚠rev を進めずに data だけ書き換えない（製品検査の画面は rev で新旧を見分ける）。
- ログイン: 端末ごとのアカウント（棚 device_users）。**合言葉はこのPCに覚えない**。
  覚えるのは札（token）だけ（app_dir()/社内サーバーの札.json）。6時間ごとに延ばし、401 なら1回延ばして送り直す。
- https の確かめは切らない。社内の証明書（ca.crt）は設定 webapp_pb_ca で渡せる（空なら Windows の証明書の置き場）。

依存: 標準ライブラリだけ（Qt なし。試験で偽のサーバーを相手にできるよう、送り口 opener を差し替えられる）。
"""

import hashlib
import json
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DOCS_COL = "docs"
GATES_COL = "doc_gates"
DEVICE_COL = "device_users"
SESSION_FILE = "社内サーバーの札.json"
REFRESH_EVERY_SEC = 6 * 60 * 60
STALE_GATE_SEC = 60
MAX_ATTEMPTS = 6


class PbError(Exception):
    """社内サーバーが断った（status つき）。"""

    def __init__(self, status, body, url):
        super().__init__(f"HTTP {status}: {str(body)[:200]}")
        self.status = status
        self.body = body
        self.url = url

    @property
    def is_unique(self):
        if self.status != 400:
            return False
        text = json.dumps(self.body, ensure_ascii=False) if not isinstance(self.body, str) else self.body
        return any(k in text for k in ("validation_not_unique", "UNIQUE constraint", "already exists"))


class NotLoggedIn(Exception):
    pass


def _esc(value):
    """PocketBase の filter の文字列に入れる（" と \\ を外す）。"""
    return str(value).replace("\\", "\\\\").replace('"', '\\"')


def doc_key(ns, col, doc_id):
    return f"{ns}/{col}/{doc_id}"


def gate_scope(ns, col, doc_id):
    return f"doc:{doc_key(ns, col, doc_id)}"


def payload_hash(data):
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


# ──────────────────────────────────────────────
#  札（token）の保管。合言葉は持たない
# ──────────────────────────────────────────────

def read_session(path):
    try:
        v = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(v, dict) or v.get("v") != 1 or not v.get("token"):
        return None
    return v


def write_session(path, *, token, record=None, collection=DEVICE_COL, url="", prev=None):
    rec = record or {}
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    data = dict(v=1, url=str(url or (prev or {}).get("url") or ""), collection=collection, token=str(token),
                recordId=str(rec.get("id") or (prev or {}).get("recordId") or ""),
                email=str(rec.get("email") or (prev or {}).get("email") or ""),
                label=str(rec.get("label") or (prev or {}).get("label") or ""),
                savedAt=(prev or {}).get("savedAt") or now, refreshedAt=now,
                refreshedEpoch=int(time.time()))
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)
    return data


def read_device_login(path):
    """社内サーバーの管理の道具が作る device-login.json を読む（{kind:"onprem-device-login", email, password, label}）。
    ⚠読んだ合言葉はログインに1回使うだけ。このアプリは保存しない。"""
    v = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(v, dict) or not v.get("email") or not v.get("password"):
        raise ValueError("端末のログインのファイルではありません（email と合言葉が入っていません）")
    return v


# ──────────────────────────────────────────────
#  送り口
# ──────────────────────────────────────────────

def make_ssl_context(ca_path=""):
    """https の確かめは必ずする。ca_path があれば社内の証明書も信じる。"""
    ctx = ssl.create_default_context()
    if ca_path:
        ctx.load_verify_locations(cafile=str(ca_path))
    return ctx


class PbSync:
    """FirestoreSync と同じ使い方（configured / push_document / list_documents / update_fields / delete_document）。"""

    def __init__(self, url, ns, collection="rotaryMeasurements", *, session_path=None, ca_path="",
                 owner="", opener=None, now=time.time):
        self.url = str(url or "").rstrip("/")
        self.ns = str(ns or "")
        self.collection = collection
        self.session_path = Path(session_path) if session_path else None
        self.ca_path = str(ca_path or "")
        self.owner = str(owner or "")
        self._opener = opener
        self._now = now
        self._session = read_session(self.session_path) if self.session_path else None

    # ----- 状態 -----

    def configured(self) -> bool:
        return bool(self.url and self.ns)

    def logged_in(self) -> bool:
        return bool(self._session and self._session.get("token"))

    # ----- HTTP -----

    def _open(self, request, timeout):
        if self._opener is not None:
            return self._opener(request, timeout)
        return urllib.request.urlopen(request, timeout=timeout, context=make_ssl_context(self.ca_path))

    def _raw(self, method, path, body=None, *, token=None, timeout=20.0):
        full = self.url + path
        headers = {"Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if token:
            headers["Authorization"] = token
        request = urllib.request.Request(full, data=data, method=method, headers=headers)
        try:
            with self._open(request, timeout) as response:
                text = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            text = exc.read().decode("utf-8", "replace")
            try:
                parsed = json.loads(text) if text else None
            except ValueError:
                parsed = text
            raise PbError(exc.code, parsed, full)
        return json.loads(text) if text else None

    def _req(self, method, path, body=None, timeout=20.0):
        """ログイン済みで送る。古い札は延ばしてから。401 は1回だけ延ばして送り直す。"""
        if not self.logged_in():
            raise NotLoggedIn("社内サーバーにログインしていません")
        self._refresh_if_old()
        try:
            return self._raw(method, path, body, token=self._session["token"], timeout=timeout)
        except PbError as exc:
            if exc.status != 401:
                raise
            self.refresh()
            return self._raw(method, path, body, token=self._session["token"], timeout=timeout)

    # ----- ログイン -----

    def login(self, email, password, collection=DEVICE_COL):
        """1回だけ合言葉でログインして、札だけ覚える。"""
        auth = self._raw("POST", f"/api/collections/{collection}/auth-with-password",
                         {"identity": email, "password": password})
        if not auth or not auth.get("token"):
            raise PbError(400, "札が返りませんでした", self.url)
        self._session = dict(token=auth["token"], collection=collection)
        if self.session_path:
            self._session = write_session(self.session_path, token=auth["token"], record=auth.get("record"),
                                          collection=collection, url=self.url)
        return self._session

    def login_with_file(self, device_login_path):
        v = read_device_login(device_login_path)
        return self.login(v["email"], v["password"], v.get("collection") or DEVICE_COL)

    def refresh(self):
        col = (self._session or {}).get("collection") or DEVICE_COL
        try:
            auth = self._raw("POST", f"/api/collections/{col}/auth-refresh", {}, token=(self._session or {}).get("token"))
        except PbError as exc:
            if exc.status in (401, 403, 404):
                self.logout()
                raise NotLoggedIn("社内サーバーの札が切れました。もう一度ログインしてください") from exc
            raise
        prev = self._session
        self._session = dict(prev or {}, token=auth["token"], refreshedEpoch=int(self._now()))
        if self.session_path:
            self._session = write_session(self.session_path, token=auth["token"], record=auth.get("record"),
                                          collection=col, url=self.url, prev=prev)
        return self._session

    def _refresh_if_old(self):
        last = float((self._session or {}).get("refreshedEpoch") or 0)
        if last and self._now() - last > REFRESH_EVERY_SEC:
            self.refresh()

    def logout(self):
        self._session = None
        if self.session_path:
            try:
                self.session_path.unlink()
            except OSError:
                pass

    # ----- 書類 -----

    def _find(self, col, doc_id):
        flt = f'ns="{_esc(self.ns)}" && col="{_esc(col)}" && docId="{_esc(doc_id)}"'
        res = self._req("GET", f"/api/collections/{DOCS_COL}/records?perPage=1&skipTotal=1&filter="
                        + urllib.parse.quote(flt))
        items = (res or {}).get("items") or []
        return items[0] if items else None

    def _claim_gate(self, col, doc_id, rev):
        try:
            self._req("POST", f"/api/collections/{GATES_COL}/records",
                      {"scope": gate_scope(self.ns, col, doc_id), "claimId": f"rev:{rev}", "owner": self.owner})
            return "ok"
        except PbError as exc:
            if exc.is_unique:
                return "taken"
            raise

    def _release_stale_gate(self, col, doc_id, rev):
        """返されないまま古くなった門だけ外す（新しい門は外さない）。"""
        flt = f'scope="{_esc(gate_scope(self.ns, col, doc_id))}" && claimId="rev:{rev}"'
        try:
            res = self._req("GET", f"/api/collections/{GATES_COL}/records?perPage=1&skipTotal=1&filter="
                            + urllib.parse.quote(flt))
        except PbError:
            return
        for g in (res or {}).get("items") or []:
            created = _parse_pb_time(g.get("created"))
            if created is not None and self._now() - created > STALE_GATE_SEC:
                try:
                    self._req("DELETE", f"/api/collections/{GATES_COL}/records/{g['id']}")
                except PbError:
                    pass

    def save(self, doc_id, data, *, collection=None, merge=False, cmd_id=None):
        """作る or 直す。merge=True なら今の中身に重ねる。戻り値 {rev, created, alreadyApplied}。"""
        col = collection or self.collection
        cmd_id = cmd_id or f"nd287:{col}/{doc_id}:{int(self._now() * 1000)}"
        for _attempt in range(MAX_ATTEMPTS):
            cur = self._find(col, doc_id)
            body = dict(cur.get("data") or {}, **data) if (merge and cur) else dict(data)
            h = payload_hash(body)
            stamp = dict(lastCmd=cmd_id, lastCmdHash=h, lastCmdAt=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
            if cur and cur.get("lastCmd") == cmd_id and cur.get("lastCmdHash") == h:
                return dict(rev=int(cur.get("rev") or 0), created=False, alreadyApplied=True)
            if not cur:
                try:
                    self._req("POST", f"/api/collections/{DOCS_COL}/records",
                              dict(ns=self.ns, col=col, docId=doc_id, data=body, rev=1, sourceUpdatedAt=None, **stamp))
                    return dict(rev=1, created=True, alreadyApplied=False)
                except PbError as exc:
                    if exc.is_unique:          # 同じ時にほかが作った: 読み直して直す側へ
                        continue
                    raise
            rev = int(cur.get("rev") or 0)
            g = self._claim_gate(col, doc_id, rev)
            if g == "taken":
                self._release_stale_gate(col, doc_id, rev)
                continue
            self._req("PATCH", f"/api/collections/{DOCS_COL}/records/{cur['id']}", dict(data=body, rev=rev + 1, **stamp))
            return dict(rev=rev + 1, created=False, alreadyApplied=False)
        raise PbError(409, f"保存が{MAX_ATTEMPTS}回やり直しても通りませんでした（{doc_key(self.ns, col, doc_id)}）", self.url)

    # ----- FirestoreSync と同じ口 -----

    def push_document(self, doc_id, data, collection=None, timeout=20.0):
        if not self.configured():
            return False, "Web連携が未設定（webapp_pb_url）"
        col = collection or self.collection
        try:
            self.save(doc_id, data, collection=col)
            return True, f"社内サーバーへ送信OK: {col}/{doc_id}"
        except NotLoggedIn as exc:
            return False, f"送信失敗: {exc}"
        except PbError as exc:
            return False, f"送信失敗 HTTP {exc.status}: {str(exc.body)[:200]}"
        except Exception as exc:  # 網の切れ・証明書など
            return False, f"送信失敗: {exc}"

    def get_document(self, doc_id, collection=None):
        """1件読む（中身の dict。無ければ None）。検査アプリの設定（settings/config の不良内容の一覧）を読むのに使う。"""
        rec = self._find(collection or self.collection, doc_id)
        if not rec:
            return None
        data = rec.get("data")
        return data if isinstance(data, dict) else None

    def list_documents(self, collection=None, timeout=20.0, where=None):
        """[(doc_id, data)]。where={欄: 値} はサーバーで絞る（data の中の欄）。"""
        if not self.configured():
            return []
        col = collection or self.collection
        flt = f'ns="{_esc(self.ns)}" && col="{_esc(col)}"'
        for k, v in (where or {}).items():
            flt += f' && data.{k}="{_esc(v)}"'
        out, page = [], 1
        while True:
            res = self._req("GET", f"/api/collections/{DOCS_COL}/records?perPage=200&page={page}&skipTotal=1&filter="
                            + urllib.parse.quote(flt), timeout=timeout)
            items = (res or {}).get("items") or []
            out.extend((it.get("docId"), it.get("data") or {}) for it in items)
            if len(items) < 200 or page >= 20:
                return out
            page += 1

    def update_fields(self, doc_id, fields, collection=None, timeout=20.0):
        try:
            self.save(doc_id, dict(fields), collection=collection, merge=True)
            return True, "更新OK"
        except Exception as exc:
            return False, f"更新失敗: {exc}"

    def delete_document(self, doc_id, collection=None, timeout=20.0):
        """試験用。消すと製品検査の画面からも消える。"""
        try:
            cur = self._find(collection or self.collection, doc_id)
            if cur:
                self._req("DELETE", f"/api/collections/{DOCS_COL}/records/{cur['id']}")
            return True, "削除OK"
        except Exception as exc:
            return False, f"削除失敗: {exc}"


def _parse_pb_time(value):
    """PocketBase の時刻（"2026-12-20 07:00:00.123Z"）→ epoch 秒。読めなければ None。"""
    if not value:
        return None
    s = str(value).replace("T", " ").rstrip("Z").split(".")[0]
    try:
        import calendar
        return calendar.timegm(time.strptime(s, "%Y-%m-%d %H:%M:%S"))
    except ValueError:
        return None


# ──────────────────────────────────────────────
#  どちらへ送るかを決める（設定 webapp_backend）
# ──────────────────────────────────────────────

def make_web_sync(settings, collection=None, *, app_dir=None):
    """設定から送り口を作る。webapp_backend が "firestore" なら今までの FirestoreSync、それ以外は社内サーバー。"""
    s = settings or {}
    col = collection or str(s.get("webapp_collection") or "rotaryMeasurements")
    if str(s.get("webapp_backend") or "pocketbase").lower() == "firestore":
        from .firestore_sync import FirestoreSync
        return FirestoreSync(api_key=str(s.get("webapp_api_key") or ""),
                             project_id=str(s.get("webapp_project_id") or ""),
                             app_data_id=str(s.get("webapp_data_id") or ""), collection=col)
    if app_dir is None:
        from .settings import app_dir as _app_dir
        app_dir = _app_dir()
    import socket
    return PbSync(url=str(s.get("webapp_pb_url") or ""), ns=str(s.get("webapp_data_id") or ""), collection=col,
                  session_path=Path(app_dir) / SESSION_FILE, ca_path=str(s.get("webapp_pb_ca") or ""),
                  owner=f"nd287:{socket.gethostname()}")
