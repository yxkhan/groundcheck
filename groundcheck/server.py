"""Tiny local HTTP server (stdlib only) exposing the checker to the browser UI.

    GET  /              the single-page UI
    GET  /api/examples  bundled example cases (reference text included)
    POST /api/check     {"reference", "answer", "question"?, "options"?} -> report JSON
"""

from __future__ import annotations

import json
from dataclasses import replace
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .cases import load_cases
from .checker import check
from .models import Config

WEB_DIR = Path(__file__).resolve().parent / "web"
MAX_BODY = 1_000_000


class Handler(BaseHTTPRequestHandler):
    server_version = "groundcheck/1.0"

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                                    "script-src 'self' 'unsafe-inline'")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, payload) -> None:
        self._send(status, json.dumps(payload).encode(), "application/json; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802
        if self.path in ("/", "/index.html"):
            self._send(HTTPStatus.OK, (WEB_DIR / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/api/examples":
            self._json(HTTPStatus.OK, [
                {"id": c.id, "description": c.description, "reference": c.reference,
                 "question": c.question or "", "answer": c.answer} for c in load_cases()])
        else:
            self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/api/check":
            return self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_BODY:
                return self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "body missing or too large"})
            data = json.loads(self.rfile.read(length))
            opts = data.get("options") or {}
            cfg = replace(Config(), use_windows=bool(opts.get("windows")),
                          omissions_affect_verdict=bool(opts.get("strict_omissions")))
            report = check(str(data.get("reference", "")), str(data.get("answer", "")),
                           (data.get("question") or None), cfg)
            self._json(HTTPStatus.OK, report.to_dict())
        except (ValueError, json.JSONDecodeError, AttributeError) as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

    def log_message(self, fmt: str, *args) -> None:
        print(f"[groundcheck] {self.address_string()} {fmt % args}")


def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"groundcheck UI running at http://{host}:{port}  (Ctrl+C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        httpd.server_close()
