"""Historical trend series for the WoW line chart.

Reads every stored snapshot (jira_metrics.store) and re-derives severity
counts per run via jira_metrics.transform.severity_counts -- pure reuse of
Project 1's logic, no re-parsing of raw findings here.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Optional

from jira_metrics.models import Snapshot
from jira_metrics.transform import severity_counts


def load_all_snapshots(conn: sqlite3.Connection) -> list[Snapshot]:
    """All stored snapshots, oldest first."""
    rows = conn.execute("SELECT data FROM snapshots ORDER BY run_at ASC").fetchall()
    return [Snapshot.from_dict(json.loads(data)) for (data,) in rows]


def build_trend_series(
    conn: sqlite3.Connection, limit: Optional[int] = 8
) -> list[tuple[datetime, dict]]:
    """[(run_at, severity_counts), ...] oldest -> newest, capped to the most
    recent `limit` snapshots so the trend chart stays readable."""
    snapshots = load_all_snapshots(conn)
    if limit is not None and len(snapshots) > limit:
        snapshots = snapshots[-limit:]
    return [(s.run_at, severity_counts(s.findings)) for s in snapshots]
