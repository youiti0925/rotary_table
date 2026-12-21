# -*- coding: utf-8 -*-
"""社内サーバー（PocketBase）への送り口 pb_sync の試験。偽のサーバーを相手にする（実機の確認ではない）。

2026-12-20 ゆうさん: 製品検査は 12/21 から社内サーバー（CR0230）で動く。分割測定アプリとの連動も
社内サーバーへ向ける。検査アプリが親（指示を出す方）。
書き方は product-inspection の src/data/pbDocStore.js に合わせた（作る=rev 1・直す=doc_gates の門を取って rev+1）。
"""
import io
import json
import re
import sys
import tempfile
import unittest
import urllib.error
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from nd287_app import pb_sync as P  # noqa: E402


class _Resp:
    def __init__(self, body):
        self._b = json.dumps(body).encode("utf-8") if body is not None else b""

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakePB:
    """docs・doc_gates・device_users だけを持つ偽の社内サーバー。"""

    def __init__(self):
        self.docs = {}        # id -> record
        self.gates = {}       # (scope, claimId) -> record
        self.n = 0
        self.users = {"cr0579@device.local": "x" * 24}
        self.tokens = set()
        self.log = []
        self.fail_next = []   # 次に返す HTTP の失敗（status）

    def _id(self):
        self.n += 1
        return f"r{self.n:05d}"

    def _err(self, url, code, body):
        raise urllib.error.HTTPError(url, code, "x", {}, io.BytesIO(json.dumps(body).encode("utf-8")))

    @staticmethod
    def _match(rec, flt):
        for key, val in re.findall(r'([\w.]+)="((?:[^"\\]|\\.)*)"', flt):
            val = val.replace('\\"', '"').replace("\\\\", "\\")
            if key.startswith("data."):
                got = (rec.get("data") or {}).get(key[5:])
            else:
                got = rec.get(key)
            if str(got) != val:
                return False
        return True

    def __call__(self, req, timeout):
        url = req.full_url
        method = req.get_method()
        body = json.loads(req.data.decode("utf-8")) if req.data else None
        auth = req.headers.get("Authorization")
        path = urllib.parse.urlparse(url).path
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        self.log.append((method, path, body))
        if self.fail_next:
            self._err(url, self.fail_next.pop(0), {"message": "fail"})
        if path.endswith("/auth-with-password"):
            if self.users.get(body["identity"]) != body["password"]:
                self._err(url, 400, {"message": "Failed to authenticate."})
            t = f"tok{len(self.tokens) + 1}"
            self.tokens.add(t)
            return _Resp({"token": t, "record": {"id": "u1", "email": body["identity"], "label": "CR0579 分割"}})
        if path.endswith("/auth-refresh"):
            if auth not in self.tokens:
                self._err(url, 401, {"message": "expired"})
            t = f"tok{len(self.tokens) + 1}"
            self.tokens.add(t)
            return _Resp({"token": t, "record": {"id": "u1"}})
        if auth not in self.tokens:
            self._err(url, 401, {"message": "unauthorized"})
        m = re.match(r"/api/collections/(\w+)/records(?:/(\w+))?$", path)
        col, rid = m.group(1), m.group(2)
        store = self.docs if col == "docs" else self.gates
        if method == "GET":
            flt = q.get("filter", [""])[0]
            items = [r for r in (store.values()) if self._match(r, flt)]
            per, page = int(q.get("perPage", ["30"])[0]), int(q.get("page", ["1"])[0])
            return _Resp({"items": items[(page - 1) * per: page * per]})
        if method == "POST":
            if col == "docs":
                if any(r["ns"] == body["ns"] and r["col"] == body["col"] and r["docId"] == body["docId"] for r in store.values()):
                    self._err(url, 400, {"data": {"docId": {"code": "validation_not_unique"}}})
                rec = dict(body, id=self._id())
                store[rec["id"]] = rec
                return _Resp(rec)
            key = (body["scope"], body["claimId"])
            if any((g["scope"], g["claimId"]) == key for g in store.values()):
                self._err(url, 400, {"data": {"claimId": {"code": "validation_not_unique"}}})
            rec = dict(body, id=self._id(), created="2026-12-20 07:00:00.000Z")
            store[rec["id"]] = rec
            return _Resp(rec)
        if method == "PATCH":
            store[rid].update(body)
            return _Resp(store[rid])
        if method == "DELETE":
            store.pop(rid, None)
            return _Resp(None)
        raise AssertionError(method)


def make(fake, tmp, **kw):
    return P.PbSync("https://192.168.66.1:8441", "product-inspection-v1", "rotaryMeasurements",
                    session_path=Path(tmp) / P.SESSION_FILE, owner="nd287:CR0579", opener=fake, **kw)


class TestLogin(unittest.TestCase):
    def test_keeps_token_only_never_password(self):
        fake = FakePB()
        with tempfile.TemporaryDirectory() as tmp:
            dl = Path(tmp) / "device-login.json"
            dl.write_text(json.dumps({"kind": "onprem-device-login", "v": 1, "collection": "device_users",
                                      "email": "cr0579@device.local", "password": "x" * 24, "label": "CR0579 分割"}),
                          encoding="utf-8")
            s = make(fake, tmp)
            self.assertFalse(s.logged_in())
            s.login_with_file(dl)
            saved = (Path(tmp) / P.SESSION_FILE).read_text(encoding="utf-8")
            self.assertIn("tok1", saved)
            self.assertNotIn("x" * 24, saved)          # 合言葉はこのPCに残さない
            self.assertTrue(make(fake, tmp).logged_in())   # 開き直しても札で入れる

    def test_not_logged_in_is_a_retryable_failure(self):
        """ログイン前の送信は「送信失敗」（送り待ちに預ける側）。未設定扱いにして捨てない。"""
        with tempfile.TemporaryDirectory() as tmp:
            ok, msg = make(FakePB(), tmp).push_document("A_1", {"x": 1})
            self.assertFalse(ok)
            self.assertTrue(msg.startswith("送信失敗"))
            from nd287_app import outbox
            self.assertTrue(outbox.web_retry(msg))

    def test_401_refreshes_once_and_resends(self):
        fake = FakePB()
        with tempfile.TemporaryDirectory() as tmp:
            s = make(fake, tmp)
            s.login("cr0579@device.local", "x" * 24)
            fake.fail_next = [401]
            ok, _ = s.push_document("A_1", {"x": 1})
            self.assertTrue(ok)
            self.assertEqual(len(fake.docs), 1)


class TestWrite(unittest.TestCase):
    def setUp(self):
        self.fake = FakePB()
        self.tmp = tempfile.TemporaryDirectory()
        self.s = make(self.fake, self.tmp.name)
        self.s.login("cr0579@device.local", "x" * 24)

    def tearDown(self):
        self.tmp.cleanup()

    def test_create_is_rev1_in_product_namespace(self):
        ok, msg = self.s.push_document("260976K_20261220-160000", {"model": "RWE-200", "judgement": "OK"})
        self.assertTrue(ok, msg)
        rec = list(self.fake.docs.values())[0]
        self.assertEqual((rec["ns"], rec["col"], rec["docId"], rec["rev"]),
                         ("product-inspection-v1", "rotaryMeasurements", "260976K_20261220-160000", 1))
        self.assertEqual(rec["data"]["model"], "RWE-200")
        self.assertTrue(rec["lastCmd"] and rec["lastCmdHash"])
        self.assertFalse(self.fake.gates)                # 作るときは門を取らない（作成は UNIQUE で1台に決まる）

    def test_update_takes_gate_and_bumps_rev_and_merges(self):
        self.fake.tokens.add("t")
        self.s.push_document("W1_prepare", {"type": "prepare", "status": "pending", "station": "CR0579"},
                             collection="rotaryCommands")
        ok, _ = self.s.update_fields("W1_prepare", {"status": "done"}, collection="rotaryCommands")
        self.assertTrue(ok)
        rec = list(self.fake.docs.values())[0]
        self.assertEqual(rec["rev"], 2)
        self.assertEqual(rec["data"], {"type": "prepare", "status": "done", "station": "CR0579"})
        self.assertEqual([(g["scope"], g["claimId"]) for g in self.fake.gates.values()],
                         [("doc:product-inspection-v1/rotaryCommands/W1_prepare", "rev:1")])

    def test_gate_taken_reads_again_and_never_writes_without_gate(self):
        self.s.push_document("D", {"a": 1})
        rid = list(self.fake.docs)[0]
        # ほかの端末が rev 1→2 の門を取って書いた
        self.fake.gates["g"] = {"id": "g", "scope": "doc:product-inspection-v1/rotaryMeasurements/D",
                                "claimId": "rev:1", "created": "2099-01-01 00:00:00.000Z"}
        self.fake.docs[rid].update(rev=2, data={"a": 2})
        ok, _ = self.s.update_fields("D", {"b": 1})
        self.assertTrue(ok)
        rec = self.fake.docs[rid]
        self.assertEqual(rec["rev"], 3)                  # 読み直して 2→3 で書いた
        self.assertEqual(rec["data"], {"a": 2, "b": 1})  # ほかの端末の中身を消していない

    def test_list_filters_on_server_by_station_and_pending(self):
        for i, (st, status) in enumerate([("CR0579", "pending"), ("CR0579", "done"), ("PC-3", "pending")]):
            self.s.push_document(f"W{i}", {"station": st, "status": status}, collection="rotaryCommands")
        self.s.push_document("other", {"station": "CR0579", "status": "pending"}, collection="rotaryEvents")
        got = self.s.list_documents("rotaryCommands", where={"station": "CR0579", "status": "pending"})
        self.assertEqual([d for d, _ in got], ["W0"])

    def test_filter_value_is_escaped(self):
        self.assertEqual(P._esc('a"b\\c'), 'a\\"b\\\\c')

    def test_same_command_twice_is_applied_once(self):
        self.s.save("X", {"a": 1}, cmd_id="c1")
        r = self.s.save("X", {"a": 1}, cmd_id="c1")
        self.assertTrue(r["alreadyApplied"])
        self.assertEqual(list(self.fake.docs.values())[0]["rev"], 1)


class TestChooseBackend(unittest.TestCase):
    def test_default_is_onprem_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = P.make_web_sync({"webapp_data_id": "product-inspection-v1",
                                 "webapp_pb_url": "https://192.168.66.1:8441"}, "rotaryCommands", app_dir=tmp)
            self.assertIsInstance(s, P.PbSync)
            self.assertEqual((s.ns, s.collection), ("product-inspection-v1", "rotaryCommands"))
            self.assertEqual(s.session_path, Path(tmp) / P.SESSION_FILE)

    def test_firestore_when_chosen(self):
        from nd287_app.firestore_sync import FirestoreSync
        s = P.make_web_sync({"webapp_backend": "firestore", "webapp_api_key": "k", "webapp_project_id": "p",
                             "webapp_data_id": "product-inspection-v1"}, "rotaryEvents", app_dir="/tmp")
        self.assertIsInstance(s, FirestoreSync)
        self.assertEqual(s.collection, "rotaryEvents")

    def test_settings_default_points_to_cr0230(self):
        from nd287_app.settings import DEFAULTS
        self.assertEqual(DEFAULTS["webapp_backend"], "pocketbase")
        self.assertTrue(DEFAULTS["webapp_pb_url"].startswith("https://"))
        self.assertFalse(DEFAULTS["webapp_sync_enabled"])     # 入れただけでは何も送らない（今までどおり）
        self.assertFalse(DEFAULTS["webapp_commands_enabled"])


if __name__ == "__main__":
    unittest.main()
