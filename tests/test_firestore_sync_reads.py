# -*- coding: utf-8 -*-
"""Firebase の送り口の読み（2026-12-21 点検: 1件読み・300件を超える一覧・条件で絞る）。通信は偽物で置き換える。"""
import io, json, os, sys, unittest, urllib.error
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from nd287_app import firestore_sync as F


def _doc(i, station, status):
    return {"name": f"projects/p/databases/(default)/documents/artifacts/a/public/data/rotaryCommands/c{i:04d}",
            "fields": {"station": {"stringValue": station}, "status": {"stringValue": status}}}


class _Resp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False


class TestFirestoreReads(unittest.TestCase):
    def setUp(self):
        self.s = F.FirestoreSync(api_key="k", project_id="p", app_data_id="a", collection="rotaryMeasurements")
        self.s._ensure_token = lambda: None
        self.s._id_token = "t"

    def test_get_document(self):
        body = json.dumps({"fields": {"current": {"stringValue": "測定"}}}).encode()
        with mock.patch("urllib.request.urlopen", return_value=_Resp(body)):
            self.assertEqual(self.s.get_document("CR0579", collection="rotaryStatus"), {"current": "測定"})
        err = urllib.error.HTTPError("u", 404, "nf", {}, io.BytesIO(b""))
        with mock.patch("urllib.request.urlopen", side_effect=err):
            self.assertIsNone(self.s.get_document("x", collection="rotaryStatus"))

    def test_run_query(self):
        rows = [{"document": _doc(1, "CR0579", "pending")}, {"readTime": "x"}]
        seen = {}
        def fake(req, timeout=0):
            seen["url"] = req.full_url; seen["body"] = json.loads(req.data)
            return _Resp(json.dumps(rows).encode())
        with mock.patch("urllib.request.urlopen", side_effect=fake):
            out = self.s.list_documents("rotaryCommands", where={"station": "CR0579", "status": "pending"})
        self.assertEqual([d for d, _ in out], ["c0001"])
        self.assertTrue(seen["url"].endswith("/public/data:runQuery"))
        self.assertEqual(seen["body"]["structuredQuery"]["where"]["compositeFilter"]["op"], "AND")

    def test_paged_list_when_query_fails(self):
        page1 = {"documents": [_doc(i, "CR0579" if i % 2 else "CR0001", "pending") for i in range(300)], "nextPageToken": "n2"}
        page2 = {"documents": [_doc(300, "CR0579", "pending"), _doc(301, "CR0579", "done")]}
        calls = []
        def fake(req, timeout=0):
            calls.append(req.full_url)
            if req.full_url.endswith(":runQuery"):
                raise urllib.error.HTTPError("u", 400, "bad", {}, io.BytesIO(b""))
            return _Resp(json.dumps(page2 if "pageToken=n2" in req.full_url else page1).encode())
        with mock.patch("urllib.request.urlopen", side_effect=fake):
            out = self.s.list_documents("rotaryCommands", where={"station": "CR0579", "status": "pending"})
        ids = [d for d, _ in out]
        self.assertIn("c0300", ids)               # 300件を超えた後の新しい指令も読む
        self.assertNotIn("c0301", ids)            # 済んだ指令は絞る
        self.assertNotIn("c0000", ids)            # 別のPC宛ては絞る
        self.assertEqual(len(ids), 151)


if __name__ == "__main__":
    unittest.main()
