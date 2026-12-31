import json
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer

from doc_intel import DocumentService
from doc_intel.config import Config
from doc_intel.demo_data import INVOICE, seed_demo
from doc_intel.server import make_handler


class TestApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.svc = DocumentService()
        seed_demo(cls.svc)
        cls.httpd = ThreadingHTTPServer(
            ("127.0.0.1", 0), make_handler(cls.svc, Config(max_body_bytes=8192)))
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def req(self, method, path, body=None, raw=None):
        data = raw if raw is not None else (
            json.dumps(body).encode() if body is not None else None)
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", data=data, method=method,
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=5) as resp:
                payload = resp.read()
                return resp.status, resp.headers, (
                    json.loads(payload) if payload[:1] in (b"{", b"[")
                    else payload.decode())
        except urllib.error.HTTPError as e:
            return e.code, e.headers, json.loads(e.read() or b"{}")

    def test_health_and_security_headers(self):
        code, headers, body = self.req("GET", "/health")
        self.assertEqual(code, 200)
        self.assertEqual(body["status"], "ok")
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(headers.get("X-Frame-Options"), "DENY")
        self.assertIn("Content-Security-Policy", headers)

    def test_ui_served_with_escaping(self):
        code, _, body = self.req("GET", "/")
        self.assertEqual(code, 200)
        self.assertIn("AI Document Intelligence", body)
        self.assertIn("esc(", body)
        self.assertIn("textContent", body)

    def test_ingest_process_verify_flow(self):
        code, _, doc = self.req("POST", "/api/documents",
                                {"title": "API invoice", "text": INVOICE})
        self.assertEqual(code, 201)
        self.assertEqual(doc["status"], "pending")
        code, _, doc = self.req("POST", f"/api/documents/{doc['id']}/process",
                                {})
        self.assertEqual(doc["category"], "invoice")
        code, _, doc = self.req(
            "POST", f"/api/documents/{doc['id']}/transition",
            {"status": "verified", "by": "api-checker"})
        self.assertEqual(code, 200)
        self.assertEqual(doc["status"], "verified")

    def test_analyse_endpoint(self):
        code, _, body = self.req("POST", "/api/analyse", {"text": INVOICE})
        self.assertEqual(code, 200)
        self.assertEqual(body["fields"]["total"], 99120.0)

    def test_list_search_analytics(self):
        code, _, docs = self.req("GET", "/api/documents?status=pending")
        self.assertEqual(code, 200)
        self.assertTrue(all(d["status"] == "pending" for d in docs))
        q = urllib.parse.quote("invoice total due")
        code, _, results = self.req("GET", f"/api/search?q={q}")
        self.assertTrue(results)
        self.assertIn("score", results[0])
        code, _, analytics = self.req("GET", "/api/analytics")
        self.assertIn("by_category", analytics)

    def test_validation_and_not_found(self):
        code, _, _ = self.req("POST", "/api/documents", {"title": "x"})
        self.assertEqual(code, 422)
        code, _, _ = self.req("GET", "/api/documents/doc-9999")
        self.assertEqual(code, 404)
        code, _, _ = self.req("GET", "/api/search")
        self.assertEqual(code, 422)

    def test_body_size_cap_and_bad_json(self):
        code, _, body = self.req("POST", "/api/documents", raw=b"x" * 9000)
        self.assertEqual(code, 422)
        self.assertIn("too large", body["error"])
        code, _, _ = self.req("POST", "/api/documents", raw=b"{bad")
        self.assertEqual(code, 422)
        code, _, _ = self.req("POST", "/api/documents", raw=b"[1]")
        self.assertEqual(code, 422)


if __name__ == "__main__":
    unittest.main()
