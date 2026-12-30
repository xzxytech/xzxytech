"""Durable event store (SQLite, WAL).

The idempotency guarantee rests on a database UNIQUE constraint on
(source, event_id) — not on an in-memory dict — so dedup survives restarts.
Delivery state is a small explicit state machine:

    pending -> delivering -> delivered
                          -> retry_scheduled -> delivering -> ...
                          -> dead_letter -> (manual replay) -> pending
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

STATUSES = ("pending", "delivering", "retry_scheduled", "delivered", "dead_letter")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    event_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at REAL NOT NULL DEFAULT 0,
    last_error TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    UNIQUE (source, event_id)
);
CREATE INDEX IF NOT EXISTS idx_events_due
    ON events (status, next_attempt_at);
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_pk TEXT NOT NULL REFERENCES events(id),
    attempt_no INTEGER NOT NULL,
    outcome TEXT NOT NULL,
    http_status INTEGER,
    error TEXT NOT NULL DEFAULT '',
    duration_ms REAL NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_attempts_event ON attempts (event_pk);
"""


@dataclass
class Event:
    id: str
    source: str
    event_id: str
    event_type: str
    payload: dict[str, Any]
    payload_hash: str
    status: str
    attempts: int
    next_attempt_at: float
    last_error: str
    created_at: float
    updated_at: float

    def public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "source": self.source,
            "event_id": self.event_id,
            "event_type": self.event_type,
            "status": self.status,
            "attempts": self.attempts,
            "last_error": self.last_error or None,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class ClaimResult:
    NEW = "new"
    DUPLICATE = "duplicate"
    CONFLICT = "conflict"


class EventStore:
    """Thread-safe store; one connection guarded by a lock (single-process)."""

    def __init__(self, db_path: str):
        if db_path != ":memory:":
            Path(db_path).expanduser().parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.executescript(_SCHEMA)
            # Crash recovery: anything left mid-delivery becomes due again.
            self._conn.execute(
                "UPDATE events SET status='retry_scheduled', next_attempt_at=0 "
                "WHERE status='delivering'"
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def ping(self) -> bool:
        try:
            with self._lock:
                self._conn.execute("SELECT 1").fetchone()
            return True
        except sqlite3.Error:
            return False

    # -- intake -----------------------------------------------------------
    def claim(
        self, source: str, event: dict[str, Any], payload_hash: str
    ) -> tuple[str, Event]:
        """Atomically claim (source, event_id) before any side effect."""
        now = time.time()
        pk = uuid.uuid4().hex
        with self._lock:
            try:
                self._conn.execute(
                    "INSERT INTO events (id, source, event_id, event_type,"
                    " payload_json, payload_hash, status, attempts,"
                    " next_attempt_at, created_at, updated_at)"
                    " VALUES (?,?,?,?,?,?,'pending',0,0,?,?)",
                    (
                        pk,
                        source,
                        event["event_id"],
                        event["event_type"],
                        json.dumps(event, ensure_ascii=False),
                        payload_hash,
                        now,
                        now,
                    ),
                )
                self._conn.commit()
                return ClaimResult.NEW, self._get_by_pk(pk)  # type: ignore[return-value]
            except sqlite3.IntegrityError:
                self._conn.rollback()
                existing = self._get_by_source_event(source, event["event_id"])
                assert existing is not None
                if existing.payload_hash == payload_hash:
                    return ClaimResult.DUPLICATE, existing
                return ClaimResult.CONFLICT, existing

    # -- delivery ---------------------------------------------------------
    def claim_due(self, now: float | None = None) -> Event | None:
        """Take the oldest due event and mark it delivering (one worker)."""
        current = time.time() if now is None else now
        with self._lock:
            row = self._conn.execute(
                "SELECT id FROM events WHERE status IN ('pending','retry_scheduled')"
                " AND next_attempt_at <= ? ORDER BY created_at LIMIT 1",
                (current,),
            ).fetchone()
            if row is None:
                return None
            self._conn.execute(
                "UPDATE events SET status='delivering', updated_at=? WHERE id=?",
                (current, row["id"]),
            )
            self._conn.commit()
            return self._get_by_pk(row["id"])

    def record_attempt(
        self,
        event_pk: str,
        attempt_no: int,
        outcome: str,
        http_status: int | None,
        error: str,
        duration_ms: float,
    ) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO attempts (event_pk, attempt_no, outcome, http_status,"
                " error, duration_ms, created_at) VALUES (?,?,?,?,?,?,?)",
                (event_pk, attempt_no, outcome, http_status, error, duration_ms, time.time()),
            )
            self._conn.commit()

    def mark_delivered(self, event_pk: str, attempts: int) -> None:
        self._update(event_pk, "delivered", attempts, 0.0, "")

    def mark_retry(self, event_pk: str, attempts: int, next_at: float, error: str) -> None:
        self._update(event_pk, "retry_scheduled", attempts, next_at, error)

    def mark_dead_letter(self, event_pk: str, attempts: int, error: str) -> None:
        self._update(event_pk, "dead_letter", attempts, 0.0, error)

    def _update(self, pk: str, status: str, attempts: int, next_at: float, error: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE events SET status=?, attempts=?, next_attempt_at=?,"
                " last_error=?, updated_at=? WHERE id=?",
                (status, attempts, next_at, error, time.time(), pk),
            )
            self._conn.commit()

    def replay(self, event_pk: str) -> Event | None:
        """Reset a dead-lettered (or failed) event for redelivery."""
        with self._lock:
            cur = self._conn.execute(
                "UPDATE events SET status='pending', attempts=0, next_attempt_at=0,"
                " last_error='', updated_at=? WHERE id=? AND status='dead_letter'",
                (time.time(), event_pk),
            )
            self._conn.commit()
            if cur.rowcount == 0:
                return None
            return self._get_by_pk(event_pk)

    # -- queries ----------------------------------------------------------
    def get(self, event_pk: str) -> Event | None:
        with self._lock:
            return self._get_by_pk(event_pk)

    def get_by_source_event(self, source: str, event_id: str) -> Event | None:
        with self._lock:
            return self._get_by_source_event(source, event_id)

    def list_events(
        self, status: str | None = None, source: str | None = None, limit: int = 50
    ) -> list[Event]:
        limit = max(1, min(limit, 500))
        sql = "SELECT * FROM events WHERE 1=1"
        params: list[Any] = []
        if status:
            sql += " AND status=?"
            params.append(status)
        if source:
            sql += " AND source=?"
            params.append(source)
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [self._row_to_event(r) for r in rows]

    def attempts_for(self, event_pk: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT attempt_no, outcome, http_status, error, duration_ms,"
                " created_at FROM attempts WHERE event_pk=? ORDER BY id",
                (event_pk,),
            ).fetchall()
        return [dict(r) for r in rows]

    def counts_by_status(self) -> dict[str, int]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT status, COUNT(*) AS n FROM events GROUP BY status"
            ).fetchall()
            total_attempts = self._conn.execute(
                "SELECT COUNT(*) AS n FROM attempts"
            ).fetchone()["n"]
        counts = {s: 0 for s in STATUSES}
        for r in rows:
            counts[r["status"]] = r["n"]
        counts["_attempts_total"] = total_attempts
        return counts

    # -- internals --------------------------------------------------------
    def _get_by_pk(self, pk: str) -> Event | None:
        row = self._conn.execute("SELECT * FROM events WHERE id=?", (pk,)).fetchone()
        return self._row_to_event(row) if row else None

    def _get_by_source_event(self, source: str, event_id: str) -> Event | None:
        row = self._conn.execute(
            "SELECT * FROM events WHERE source=? AND event_id=?", (source, event_id)
        ).fetchone()
        return self._row_to_event(row) if row else None

    @staticmethod
    def _row_to_event(row: sqlite3.Row) -> Event:
        return Event(
            id=row["id"],
            source=row["source"],
            event_id=row["event_id"],
            event_type=row["event_type"],
            payload=json.loads(row["payload_json"]),
            payload_hash=row["payload_hash"],
            status=row["status"],
            attempts=row["attempts"],
            next_attempt_at=row["next_attempt_at"],
            last_error=row["last_error"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
