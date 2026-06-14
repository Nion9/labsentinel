#!/usr/bin/env python3
"""uptime_report.py — availability summary from LabSentinel's history.

Reads the metrics table written by the monitor and reports, per host, the
share of samples in which the host was reachable (state != "down") over a
window. Pure stdlib.

  ./uptime_report.py --db labsentinel.db --hours 24
"""
from __future__ import annotations

import argparse
import sqlite3
import time


def main() -> int:
    ap = argparse.ArgumentParser(description="Availability report")
    ap.add_argument("--db", default="labsentinel.db")
    ap.add_argument("--hours", type=float, default=24)
    args = ap.parse_args()

    since = time.time() - args.hours * 3600
    conn = sqlite3.connect(args.db)
    rows = conn.execute(
        "SELECT host_id, "
        "       SUM(CASE WHEN state='down' THEN 0 ELSE 1 END) AS up, "
        "       COUNT(*) AS total "
        "FROM metrics WHERE ts >= ? GROUP BY host_id ORDER BY host_id",
        (since,),
    ).fetchall()
    conn.close()

    if not rows:
        print(f"no samples in the last {args.hours:g}h (db: {args.db})")
        return 0

    print(f"availability over last {args.hours:g}h")
    print("-" * 44)
    for host_id, up, total in rows:
        avail = (up / total * 100) if total else 0
        bar = "#" * int(avail / 5)
        print(f"{host_id:<22} {avail:6.2f}%  {bar}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
