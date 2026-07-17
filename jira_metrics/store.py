"""Storage layer: lightweight snapshot persistence so metrics can be diffed
week-over-week without re-querying Jira.

Primary store is SQLite (one row per run, full snapshot as JSON) since it
makes "give me the previous snapshot" trivial. Each run is also written out
as a flat JSON file for portability / easy consumption by Project 2.
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

from jira_metrics.models import Snapshot

_SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_at TEXT NOT NULL UNIQUE,
    data TEXT NOT NULL
);
"""


def init_db(db_path: str) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute(_SCHEMA)
    conn.commit()
    return conn


def save_snapshot(conn: sqlite3.Connection, snapshot: Snapshot) -> int:
    cur = conn.execute(
        "INSERT OR REPLACE INTO snapshots (run_at, data) VALUES (?, ?)",
        (snapshot.run_at.isoformat(), json.dumps(snapshot.to_dict())),
    )
    conn.commit()
    return cur.lastrowid


def get_previous_snapshot(
    conn: sqlite3.Connection, before: datetime
) -> Optional[Snapshot]:
    """Most recent snapshot strictly before `before` -- used as the baseline
    for week-over-week deltas."""
    row = conn.execute(
        "SELECT data FROM snapshots WHERE run_at < ? ORDER BY run_at DESC LIMIT 1",
        (before.isoformat(),),
    ).fetchone()
    if row is None:
        return None
    return Snapshot.from_dict(json.loads(row[0]))


def get_snapshot_closest_to(
    conn: sqlite3.Connection, target: datetime, exclude_run_at: Optional[datetime] = None
) -> Optional[Snapshot]:
    """Snapshot whose run_at is closest to `target` (e.g. ~7 days ago), for
    WoW comparisons that tolerate runs not landing exactly on a schedule."""
    rows = conn.execute("SELECT run_at, data FROM snapshots").fetchall()
    best: Optional[tuple[float, str]] = None
    for run_at_str, data in rows:
        if exclude_run_at and run_at_str == exclude_run_at.isoformat():
            continue
        run_at = datetime.fromisoformat(run_at_str)
        diff = abs((run_at - target).total_seconds())
        if best is None or diff < best[0]:
            best = (diff, data)
    if best is None:
        return None
    return Snapshot.from_dict(json.loads(best[1]))


def list_snapshots(conn: sqlite3.Connection) -> list[datetime]:
    rows = conn.execute("SELECT run_at FROM snapshots ORDER BY run_at").fetchall()
    return [datetime.fromisoformat(r[0]) for r in rows]


def export_json_snapshot(snapshot: Snapshot, snapshot_dir: str) -> str:
    """Write the snapshot to <snapshot_dir>/<timestamp>.json and refresh
    <snapshot_dir>/latest.json. Returns the timestamped file path."""
    os.makedirs(snapshot_dir, exist_ok=True)
    stamp = snapshot.run_at.strftime("%Y%m%dT%H%M%SZ")
    path = os.path.join(snapshot_dir, f"{stamp}.json")
    payload = json.dumps(snapshot.to_dict(), indent=2)
    with open(path, "w") as f:
        f.write(payload)
    with open(os.path.join(snapshot_dir, "latest.json"), "w") as f:
        f.write(payload)
    return path


def export_report(report: dict, report_dir: str, run_at: datetime) -> str:
    """Write the transform-layer report to <report_dir>/<timestamp>.json and
    refresh <report_dir>/latest.json. This is what Project 2 should read."""
    os.makedirs(report_dir, exist_ok=True)
    stamp = run_at.strftime("%Y%m%dT%H%M%SZ")
    path = os.path.join(report_dir, f"{stamp}.json")
    payload = json.dumps(report, indent=2)
    with open(path, "w") as f:
        f.write(payload)
    with open(os.path.join(report_dir, "latest.json"), "w") as f:
        f.write(payload)
    return path
