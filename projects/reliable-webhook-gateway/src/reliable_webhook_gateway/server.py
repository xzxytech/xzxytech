"""HTTP API (standard-library http.server, threaded).

    POST /webhooks/{source}          signed intake -> 202 / 200 dup / 409
    GET  /healthz                    liveness
    GET  /readyz                     readiness (DB reachable)
    GET  /metrics                    Prometheus text format
    GET  /api/events?status=&source= admin: list events
    GET  /api/events/{id}            admin: event + attempt history
    GET  /api/dead-letters           admin: dead-letter queue
    POST /api/dead-letters/{id}/replay  admin: redeliver a dead letter

Admin endpoints require ``X-Api-Key`` matching ADMIN_API_KEY; when the key
is unset they are disabled (503) rather than open.
"""
from __future__ import annotations

import hmac
import json
import logging
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from .config import Config
from .delivery import DeliveryWorker
from .observability import get_logger, log_event
from .security import payload_hash, validate_event, verify_signature
from .store import ClaimResult, EventStore


class RateLimiter:
    """Fixed-window per-source limiter (single-process)."""

    def __init__(self, per_minute: int):
        self.per_minute = per_minute
        self._buckets: dict[str, tuple[int, int]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, now: float | None = None) -> bool:
        if self.per_minute <= 0:
            return True
        window = int((time.time() if now is None else now) // 60)
        with self._lock:
            bucket_window, count = self._buckets.get(key, (window, 0))
            if bucket_window != window:
                bucket_window, count = window, 0
            count += 1
            self._buckets[key] = (bucket_window, count)
            return count <= self.per_minute


class Gateway:
    """Owns config/store/worker so tests can build one without sockets."""

    def __init__(self, config: Config, transport=None):
        self.config = config
        self.logger = get_logger("gateway", config.log_level)
        self.store = EventStore(config.db_path)
        self.limiter = RateLimiter(config.rate_limit_per_minute)
        kwargs: dict[str, Any] = {}
        if transport is not None:
            kwargs["transport"] = transport
        self.worker = DeliveryWorker(config, self.store, self.logger, **kwargs)
        if config.using_dev_defaults:
            log_event(self.logger, logging.WARNING,
                      "dev_defaults_in_use",
                      detail="WEBHOOK_SECRET unset: using dev secret and demo "
                             "route. Set ROUTES_FILE/ROUTES_JSON for real use.")
        if not config.admin_api_key:
            log_event(self.logger, logging.WARNING, "admin_api_disabled",
                      detail="ADMIN_API_KEY unset: /api/* endpoints return 503")

    def start_worker(self) -> None:
        self.worker.start()

    def shutdown(self) -> None:
        self.worker.stop()
        self.store.close()


def make_handler(gateway: Gateway) -> type[BaseHTTPRequestHandler]:
    cfg = gateway.config
    logger = gateway.logger

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "ReliableWebhookGateway/1.0"

        # -- plumbing -----------------------------------------------------
        def log_message(self, fmt: str, *args: Any) -> None:  # silence default
            pass

        def _send_json(self, status: int, body: dict[str, Any]) -> None:
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Request-Id", self._request_id)
            self.end_headers()
            self.wfile.write(data)

        def _send_text(self, status: int, text: str, content_type: str) -> None:
            data = text.encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _error(self, status: int, code: str, message: str, **extra: Any) -> None:
            self._send_json(status, {"error": {"code": code, "message": message, **extra}})

        def _admin_authorized(self) -> bool:
            if not cfg.admin_api_key:
                self._error(503, "admin_disabled",
                            "ADMIN_API_KEY is not configured; admin API is disabled")
                return False
            provided = self.headers.get("X-Api-Key", "")
            if not hmac.compare_digest(provided, cfg.admin_api_key):
                self._error(401, "unauthorized", "invalid or missing X-Api-Key")
                return False
            return True

        # -- routing ------------------------------------------------------
        def do_GET(self) -> None:
            self._request_id = uuid.uuid4().hex[:16]
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            query = parse_qs(parsed.query)
            try:
                if path == "/healthz":
                    self._send_json(200, {"status": "ok"})
                elif path == "/readyz":
                    ready = gateway.store.ping()
                    self._send_json(200 if ready else 503,
                                    {"status": "ready" if ready else "not_ready"})
                elif path == "/metrics":
                    self._metrics()
                elif path == "/api/events":
                    if self._admin_authorized():
                        self._list_events(query)
                elif path.startswith("/api/events/"):
                    if self._admin_authorized():
                        self._get_event(path.rsplit("/", 1)[-1])
                elif path == "/api/dead-letters":
                    if self._admin_authorized():
                        events = gateway.store.list_events(status="dead_letter", limit=100)
                        self._send_json(200, {"dead_letters": [e.public_dict() for e in events]})
                else:
                    self._error(404, "not_found", f"no route for GET {path}")
            except BrokenPipeError:
                pass
            except Exception:
                logger.exception("unhandled GET error")
                self._safe_500()

        def do_POST(self) -> None:
            self._request_id = uuid.uuid4().hex[:16]
            path = urlparse(self.path).path.rstrip("/") or "/"
            try:
                if path.startswith("/webhooks/"):
                    self._intake(path[len("/webhooks/"):])
                elif path.startswith("/api/dead-letters/") and path.endswith("/replay"):
                    if self._admin_authorized():
                        event_pk = path[len("/api/dead-letters/"):-len("/replay")]
                        self._replay(event_pk)
                else:
                    self._error(404, "not_found", f"no route for POST {path}")
            except BrokenPipeError:
                pass
            except Exception:
                logger.exception("unhandled POST error")
                self._safe_500()

        def _safe_500(self) -> None:
            try:
                self._error(500, "internal_error", "internal server error")
            except Exception:
                pass

        # -- intake -------------------------------------------------------
        def _intake(self, source: str) -> None:
            route = cfg.routes.get(source)
            if route is None:
                self._error(404, "unknown_source", f"no route configured for source {source!r}")
                return
            if not gateway.limiter.allow(source):
                log_event(logger, logging.WARNING, "rate_limited", source=source)
                self._error(429, "rate_limited", "too many requests for this source")
                return
            content_type = self.headers.get("Content-Type", "")
            if "application/json" not in content_type:
                self._error(415, "unsupported_media_type", "Content-Type must be application/json")
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length <= 0:
                self._error(400, "empty_body", "request body is empty")
                return
            if length > cfg.max_body_bytes:
                self._error(413, "payload_too_large",
                            f"body exceeds {cfg.max_body_bytes} bytes")
                return
            raw = self.rfile.read(length)

            ok, reason = verify_signature(
                route.secret,
                self.headers.get("X-Webhook-Timestamp"),
                raw,
                self.headers.get("X-Webhook-Signature"),
                tolerance_seconds=cfg.signature_tolerance_seconds,
            )
            if not ok:
                log_event(logger, logging.WARNING, "rejected_signature",
                          source=source, reason=reason, request_id=self._request_id)
                self._error(401, "invalid_signature", reason)
                return
            try:
                event = json.loads(raw)
            except (ValueError, UnicodeDecodeError):
                self._error(400, "invalid_json", "body is not valid JSON")
                return
            errors = validate_event(event, route.allowed_event_types)
            if errors:
                log_event(logger, logging.WARNING, "rejected_schema",
                          source=source, errors=errors, request_id=self._request_id)
                self._error(400, "validation_failed", "event failed schema validation",
                            details=errors)
                return

            result, stored = gateway.store.claim(source, event, payload_hash(raw))
            if result == ClaimResult.NEW:
                log_event(logger, logging.INFO, "accepted", source=source,
                          event_id=stored.event_id, event_type=stored.event_type,
                          request_id=self._request_id)
                self._send_json(202, {"status": "accepted", "id": stored.id,
                                      "event_id": stored.event_id})
            elif result == ClaimResult.DUPLICATE:
                log_event(logger, logging.INFO, "duplicate_ignored", source=source,
                          event_id=stored.event_id, request_id=self._request_id)
                self._send_json(200, {"status": "duplicate_ignored", "id": stored.id,
                                      "event_id": stored.event_id,
                                      "delivery_status": stored.status})
            else:
                log_event(logger, logging.WARNING, "idempotency_conflict",
                          source=source, event_id=stored.event_id,
                          request_id=self._request_id)
                self._error(409, "idempotency_conflict",
                            "event_id already exists with a different payload")

        # -- admin --------------------------------------------------------
        def _list_events(self, query: dict[str, list[str]]) -> None:
            status = (query.get("status") or [None])[0]
            source = (query.get("source") or [None])[0]
            try:
                limit = int((query.get("limit") or ["50"])[0])
            except ValueError:
                limit = 50
            events = gateway.store.list_events(status=status, source=source, limit=limit)
            self._send_json(200, {"events": [e.public_dict() for e in events]})

        def _get_event(self, event_pk: str) -> None:
            event = gateway.store.get(event_pk)
            if event is None:
                self._error(404, "not_found", "event not found")
                return
            body = event.public_dict()
            body["payload"] = event.payload
            body["attempt_history"] = gateway.store.attempts_for(event_pk)
            self._send_json(200, body)

        def _replay(self, event_pk: str) -> None:
            # Drain any unread body so keep-alive stays sane.
            length = int(self.headers.get("Content-Length") or 0)
            if length:
                self.rfile.read(length)
            event = gateway.store.replay(event_pk)
            if event is None:
                existing = gateway.store.get(event_pk)
                if existing is None:
                    self._error(404, "not_found", "event not found")
                else:
                    self._error(409, "not_dead_letter",
                                f"only dead-lettered events can be replayed "
                                f"(current status: {existing.status})")
                return
            log_event(logger, logging.INFO, "dead_letter_replayed",
                      event_id=event.event_id, source=event.source)
            self._send_json(202, {"status": "replay_queued", "id": event.id,
                                  "event_id": event.event_id})

        def _metrics(self) -> None:
            counts = gateway.store.counts_by_status()
            lines = [
                "# HELP webhook_events Events by delivery status",
                "# TYPE webhook_events gauge",
            ]
            for status, n in counts.items():
                if status.startswith("_"):
                    continue
                lines.append(f'webhook_events{{status="{status}"}} {n}')
            lines += [
                "# HELP webhook_delivery_attempts_total Delivery attempts made",
                "# TYPE webhook_delivery_attempts_total counter",
                f"webhook_delivery_attempts_total {counts['_attempts_total']}",
            ]
            self._send_text(200, "\n".join(lines) + "\n",
                            "text/plain; version=0.0.4; charset=utf-8")

    return Handler


def serve(gateway: Gateway) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((gateway.config.host, gateway.config.port),
                                 make_handler(gateway))
    server.daemon_threads = True
    return server
