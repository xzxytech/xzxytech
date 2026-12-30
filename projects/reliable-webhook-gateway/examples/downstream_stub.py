#!/usr/bin/env python3
"""Synthetic downstream for demos — NOT a real service.

    POST /hook          always 200
    POST /flaky         503 for the first 2 calls per Idempotency-Key, then 200
    POST /always-503    always 503 (drives events into the dead-letter queue)
    POST /bad-request   always 400 (permanent failure, no retries)
    GET  /received      JSON list of what arrived (demo inspection)

Run: python3 examples/downstream_stub.py [port]   (default 9000)
"""
from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

received: list[dict] = []
flaky_counts: dict[str, int] = {}
lock = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # keep demo output clean
        pass

    def _reply(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/received":
            with lock:
                self._reply(200, {"received": list(received)})
        elif self.path == "/healthz":
            self._reply(200, {"status": "ok"})
        else:
            self._reply(404, {"error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = {"_unparsed": raw.decode(errors="replace")}
        key = self.headers.get("Idempotency-Key", "")
        with lock:
            received.append({"path": self.path, "idempotency_key": key,
                             "attempt": self.headers.get("X-Delivery-Attempt"),
                             "event_id": payload.get("event_id")})
            if self.path == "/flaky":
                flaky_counts[key] = flaky_counts.get(key, 0) + 1
                count = flaky_counts[key]
            else:
                count = 0
        if self.path == "/hook":
            self._reply(200, {"ok": True})
        elif self.path == "/flaky":
            if count <= 2:
                self._reply(503, {"error": "temporarily unavailable (synthetic)"})
            else:
                self._reply(200, {"ok": True, "recovered_after": count - 1})
        elif self.path == "/always-503":
            self._reply(503, {"error": "down (synthetic)"})
        elif self.path == "/bad-request":
            self._reply(400, {"error": "permanent rejection (synthetic)"})
        else:
            self._reply(404, {"error": "not found"})


def make_server(port: int = 0) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    return server


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9000
    print(f"synthetic downstream stub on http://127.0.0.1:{port} "
          f"(/hook /flaky /always-503 /bad-request /received)")
    make_server(port).serve_forever()
