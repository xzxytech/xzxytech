"""Environment-driven configuration. No secrets in code."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Route:
    """One inbound source mapped to one downstream endpoint."""

    source: str
    secret: str
    downstream_url: str
    downstream_secret: str = ""
    allowed_event_types: tuple[str, ...] = ()  # empty = allow all
    timeout_seconds: float = 10.0


@dataclass(frozen=True)
class Config:
    host: str = "0.0.0.0"
    port: int = 8080
    db_path: str = "data/gateway.db"
    admin_api_key: str = ""
    max_body_bytes: int = 1_048_576
    signature_tolerance_seconds: int = 300
    max_attempts: int = 5
    base_delay_seconds: float = 1.0
    max_delay_seconds: float = 300.0
    worker_poll_seconds: float = 0.25
    circuit_failure_threshold: int = 5
    circuit_cooldown_seconds: float = 60.0
    rate_limit_per_minute: int = 600
    log_level: str = "INFO"
    routes: dict[str, Route] = field(default_factory=dict)
    using_dev_defaults: bool = False

    def validate(self) -> None:
        if not (1 <= self.port <= 65535):
            raise ValueError("PORT must be 1-65535")
        if self.max_attempts < 1:
            raise ValueError("MAX_ATTEMPTS must be >= 1")
        if self.max_body_bytes < 1024:
            raise ValueError("MAX_BODY_BYTES must be >= 1024")
        if not self.routes:
            raise ValueError("at least one route is required")
        for r in self.routes.values():
            if not r.secret:
                raise ValueError(f"route {r.source!r} has an empty secret")
            if not r.downstream_url.startswith(("http://", "https://")):
                raise ValueError(f"route {r.source!r} downstream_url must be http(s)")


def _route_from_dict(source: str, raw: dict[str, Any]) -> Route:
    return Route(
        source=source,
        secret=str(raw.get("secret", "")),
        downstream_url=str(raw.get("downstream_url", "")),
        downstream_secret=str(raw.get("downstream_secret", "")),
        allowed_event_types=tuple(raw.get("allowed_event_types", []) or []),
        timeout_seconds=float(raw.get("timeout_seconds", 10.0)),
    )


def load_routes(env: dict[str, str]) -> tuple[dict[str, Route], bool]:
    """Routes come from ROUTES_FILE (JSON) or ROUTES_JSON.

    Fallback (local quick-start only): a single ``demo`` source whose secret
    and downstream come from WEBHOOK_SECRET / DOWNSTREAM_URL. The caller is
    told via the second return value so it can log a loud warning.
    """
    routes_file = env.get("ROUTES_FILE", "").strip()
    routes_json = env.get("ROUTES_JSON", "").strip()
    raw: dict[str, Any] | None = None
    if routes_file:
        raw = json.loads(Path(routes_file).read_text(encoding="utf-8"))
    elif routes_json:
        raw = json.loads(routes_json)
    if raw is not None:
        if not isinstance(raw, dict) or not raw:
            raise ValueError("routes config must be a non-empty JSON object")
        return {s: _route_from_dict(s, v) for s, v in raw.items()}, False

    secret = env.get("WEBHOOK_SECRET", "").strip()
    downstream = env.get("DOWNSTREAM_URL", "").strip()
    dev = not secret
    route = Route(
        source=env.get("WEBHOOK_SOURCE", "demo").strip() or "demo",
        secret=secret or "dev-secret-change-me",
        downstream_url=downstream or "http://127.0.0.1:9000/hook",
    )
    return {route.source: route}, dev


def config_from_env(env: dict[str, str] | None = None) -> Config:
    e = dict(os.environ if env is None else env)
    routes, dev = load_routes(e)
    cfg = Config(
        host=e.get("HOST", "0.0.0.0"),
        port=int(e.get("PORT", "8080")),
        db_path=e.get("DB_PATH", "data/gateway.db"),
        admin_api_key=e.get("ADMIN_API_KEY", ""),
        max_body_bytes=int(e.get("MAX_BODY_BYTES", "1048576")),
        signature_tolerance_seconds=int(e.get("SIGNATURE_TOLERANCE_SECONDS", "300")),
        max_attempts=int(e.get("MAX_ATTEMPTS", "5")),
        base_delay_seconds=float(e.get("BASE_DELAY_SECONDS", "1.0")),
        max_delay_seconds=float(e.get("MAX_DELAY_SECONDS", "300")),
        worker_poll_seconds=float(e.get("WORKER_POLL_SECONDS", "0.25")),
        circuit_failure_threshold=int(e.get("CIRCUIT_FAILURE_THRESHOLD", "5")),
        circuit_cooldown_seconds=float(e.get("CIRCUIT_COOLDOWN_SECONDS", "60")),
        rate_limit_per_minute=int(e.get("RATE_LIMIT_PER_MINUTE", "600")),
        log_level=e.get("LOG_LEVEL", "INFO").upper(),
        routes=routes,
        using_dev_defaults=dev,
    )
    cfg.validate()
    return cfg
