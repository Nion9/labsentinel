"""SQLite-backed store for metric history and the alert log.

stdlib sqlite3 only. History powers the dashboard sparklines and lets the
tool answer "what was this host doing an hour ago" after a restart. The
alert log is durable so on-call has a record, not just live state.
"""
from __future__ import annotations

import sqlite3
import threading
import time
from typing import Dict, List

from .models import Alert

_SCHEMA = """
CREATE TABLE IF NOT EXISTS metrics (
    host_id TEXT NOT NULL,
    ts      REAL NOT NULL,
    cpu     REAL, mem REAL, disk REAL,
    state   TEXT
);
CREATE INDEX IF NOT EXISTS idx_metrics_host_ts ON metrics(host_id, ts);

CREATE TABLE IF NOT EXISTS alerts (
    id          TEXT PRIMARY KEY,
    host_id     TEXT, host_name TEXT,
    severity    TEXT, message TEXT,
    opened_at   REAL, resolved_at REAL, active INTEGER
);
"""


class Store:
    def __init__(self, path: str = "labsentinel.db", retain_seconds: int = 86400):
        # check_same_thread=False + a lock: one poller thread writes, the
        # HTTP threads read.
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        self.retain_seconds = retain_seconds
        with self.lock:
            self.conn.executescript(_SCHEMA)
            self.conn.commit()

    def record_metric(self, host_id: str, cpu: float, mem: float, disk: float, state: str) -> None:
        with self.lock:
            self.conn.execute(
                "INSERT INTO metrics(host_id, ts, cpu, mem, disk, state) VALUES (?,?,?,?,?,?)",
                (host_id, time.time(), cpu, mem, disk, state),
            )
            self.conn.commit()

    def prune(self) -> None:
        cutoff = time.time() - self.retain_seconds
        with self.lock:
            self.conn.execute("DELETE FROM metrics WHERE ts < ?", (cutoff,))
            self.conn.commit()

    def history(self, host_id: str, limit: int = 60) -> Dict[str, List[float]]:
        with self.lock:
            rows = self.conn.execute(
                "SELECT ts, cpu, mem, disk FROM metrics WHERE host_id=? "
                "ORDER BY ts DESC LIMIT ?",
                (host_id, limit),
            ).fetchall()
        rows = list(reversed(rows))
        return {
            "ts":   [r["ts"] for r in rows],
            "cpu":  [r["cpu"] for r in rows],
            "mem":  [r["mem"] for r in rows],
            "disk": [r["disk"] for r in rows],
        }

    def upsert_alert(self, alert: Alert) -> None:
        with self.lock:
            self.conn.execute(
                "INSERT INTO alerts(id,host_id,host_name,severity,message,opened_at,resolved_at,active) "
                "VALUES (?,?,?,?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET resolved_at=excluded.resolved_at, active=excluded.active",
                (alert.id, alert.host_id, alert.host_name, alert.severity,
                 alert.message, alert.opened_at, alert.resolved_at, int(alert.active)),
            )
            self.conn.commit()

    def recent_alerts(self, limit: int = 50) -> List[dict]:
        with self.lock:
            rows = self.conn.execute(
                "SELECT * FROM alerts ORDER BY opened_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def close(self) -> None:
        with self.lock:
            self.conn.close()
