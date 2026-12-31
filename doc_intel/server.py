import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from .config import Config
from .errors import DocIntelError, ValidationError
from .service import DocumentService
from .store import JsonStore

log = logging.getLogger("doc_intel.server")
WEB = Path(__file__).parent / "web" / "index.html"


def make_handler(svc, config):
    class Handler(BaseHTTPRequestHandler):
        server_version = "DocIntel/1.0"

        def log_message(self, fmt, *args):
            log.info("%s - %s", self.address_string(), fmt % args)

        def _send(self, code, body, ctype="application/json"):
            raw = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                             "style-src 'self' 'unsafe-inline'")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _body(self):
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise ValidationError("invalid Content-Length") from None
            if n < 0 or n > config.max_body_bytes:
                raise ValidationError("request body too large")
            if n == 0:
                return {}
            try:
                return json.loads(self.rfile.read(n))
            except json.JSONDecodeError:
                raise ValidationError("body must be valid JSON") from None

        def _object_body(self):
            data = self._body()
            if not isinstance(data, dict):
                raise ValidationError("request body must be a JSON object")
            return data

        @staticmethod
        def _limit(q):
            try:
                return int(q.get("limit", ["100"])[0])
            except ValueError:
                raise ValidationError("limit must be an integer") from None

        def do_GET(self):
            u = urlparse(self.path)
            path = u.path.rstrip("/") or "/"
            q = parse_qs(u.query)
            parts = [unquote(x) for x in path.split("/")]
            try:
                if path == "/":
                    return self._send(200, WEB.read_bytes(),
                                      "text/html; charset=utf-8")
                if path == "/health":
                    return self._send(200, {"status": "ok", **svc.analytics()})
                if path == "/api/analytics":
                    return self._send(200, svc.analytics())
                if path == "/api/documents":
                    return self._send(200, svc.list_documents(
                        q.get("status", [None])[0],
                        q.get("category", [None])[0], self._limit(q)))
                if path == "/api/search":
                    return self._send(200, svc.search(
                        q.get("q", [""])[0], self._limit(q) if "limit" in q else 10,
                        q.get("category", [None])[0],
                        q.get("status", [None])[0]))
                if len(parts) == 4 and parts[1:3] == ["api", "documents"]:
                    return self._send(200, svc.get_document(parts[3]))
                return self._send(404, {"error": "not found", "path": path})
            except DocIntelError as e:
                return self._send(e.status, {"error": str(e)})
            except Exception:
                log.exception("unhandled")
                return self._send(500, {"error": "internal error"})

        def do_POST(self):
            path = urlparse(self.path).path.rstrip("/") or "/"
            parts = [unquote(x) for x in path.split("/")]
            try:
                data = self._object_body()
                if path == "/api/documents":
                    return self._send(201, svc.ingest(data))
                if path == "/api/analyse" or path == "/api/analyze":
                    return self._send(200, svc.analyse_text(data))
                if len(parts) == 5 and parts[1:3] == ["api", "documents"]:
                    if parts[4] == "process":
                        return self._send(200, svc.process(parts[3]))
                    if parts[4] == "transition":
                        return self._send(200, svc.transition(parts[3], data))
                return self._send(404, {"error": "not found", "path": path})
            except DocIntelError as e:
                return self._send(e.status, {"error": str(e)})
            except Exception:
                log.exception("unhandled")
                return self._send(500, {"error": "internal error"})

    return Handler


def serve(config=None, seed=False):
    config = config or Config.from_env()
    svc = DocumentService(JsonStore(config.data_path))
    if seed:
        from .demo_data import seed_demo
        print("Demo seed:", json.dumps(seed_demo(svc)["analytics"]))
    httpd = ThreadingHTTPServer((config.host, config.port),
                                make_handler(svc, config))
    print(f"AI document intelligence on http://{config.host}:{config.port}  "
          "(Ctrl+C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
