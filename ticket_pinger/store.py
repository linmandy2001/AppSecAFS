"""Storage layer for ticket_pinger: which pings were sent, and what owners
clicked back.

SQLite, one row per ping and one row per response (a ticket owner can click
more than once -- e.g. "Blocked" now, "Done" tomorrow -- so responses are
append-only and aggregation always uses the latest one per ping).
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

_SCHEMA = """
CREATE TABLE IF NOT EXISTS pings (
    ping_id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL,
    ticket_key TEXT NOT NULL,
    project TEXT NOT NULL,
    severity TEXT,
    summary TEXT,
    assignee_name TEXT,
    assignee_email TEXT,
    days_since_update INTEGER,
    url TEXT,
    sent_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS responses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ping_id TEXT NOT NULL,
    ticket_key TEXT NOT NULL,
    response TEXT NOT NULL,
    responded_at TEXT NOT NULL,
    FOREIGN KEY (ping_id) REFERENCES pings (ping_id)
);
"""


@dataclass
class Ping:
    ping_id: str
    batch_id: str
    ticket_key: str
    project: str
    severity: Optional[str]
    summary: str
    assignee_name: Optional[str]
    assignee_email: Optional[str]
    days_since_update: Optional[int]
    url: str
    sent_at: datetime


def init_db(db_path: str) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.executescript(_SCHEMA)
    conn.commit()
    return conn


def record_ping(conn: sqlite3.Connection, ping: Ping) -> None:
    conn.execute(
        """INSERT OR REPLACE INTO pings
           (ping_id, batch_id, ticket_key, project, severity, summary,
            assignee_name, assignee_email, days_since_update, url, sent_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            ping.ping_id,
            ping.batch_id,
            ping.ticket_key,
            ping.project,
            ping.severity,
            ping.summary,
            ping.assignee_name,
            ping.assignee_email,
            ping.days_since_update,
            ping.url,
            ping.sent_at.isoformat(),
        ),
    )
    conn.commit()


def get_ping(conn: sqlite3.Connection, ping_id: str) -> Optional[Ping]:
    row = conn.execute(
        """SELECT ping_id, batch_id, ticket_key, project, severity, summary,
                  assignee_name, assignee_email, days_since_update, url, sent_at
           FROM pings WHERE ping_id = ?""",
        (ping_id,),
    ).fetchone()
    if row is None:
        return None
    return Ping(
        ping_id=row[0],
        batch_id=row[1],
        ticket_key=row[2],
        project=row[3],
        severity=row[4],
        summary=row[5],
        assignee_name=row[6],
        assignee_email=row[7],
        days_since_update=row[8],
        url=row[9],
        sent_at=datetime.fromisoformat(row[10]),
    )


def record_response(
    conn: sqlite3.Connection, ping_id: str, ticket_key: str, response: str, responded_at: datetime
) -> None:
    conn.execute(
        "INSERT INTO responses (ping_id, ticket_key, response, responded_at) VALUES (?, ?, ?, ?)",
        (ping_id, ticket_key, response, responded_at.isoformat()),
    )
    conn.commit()


def list_pings_for_batch(conn: sqlite3.Connection, batch_id: str) -> list[Ping]:
    rows = conn.execute(
        """SELECT ping_id, batch_id, ticket_key, project, severity, summary,
                  assignee_name, assignee_email, days_since_update, url, sent_at
           FROM pings WHERE batch_id = ? ORDER BY sent_at""",
        (batch_id,),
    ).fetchall()
    return [
        Ping(
            ping_id=r[0],
            batch_id=r[1],
            ticket_key=r[2],
            project=r[3],
            severity=r[4],
            summary=r[5],
            assignee_name=r[6],
            assignee_email=r[7],
            days_since_update=r[8],
            url=r[9],
            sent_at=datetime.fromisoformat(r[10]),
        )
        for r in rows
    ]


def latest_responses_for_batch(conn: sqlite3.Connection, batch_id: str) -> dict[str, dict]:
    """ping_id -> latest {"response": ..., "responded_at": ...} for every
    ping in the batch that has at least one response."""
    rows = conn.execute(
        """SELECT r.ping_id, r.response, r.responded_at
           FROM responses r
           JOIN pings p ON p.ping_id = r.ping_id
           WHERE p.batch_id = ?
           ORDER BY r.responded_at ASC""",
        (batch_id,),
    ).fetchall()
    latest: dict[str, dict] = {}
    for ping_id, response, responded_at in rows:
        latest[ping_id] = {"response": response, "responded_at": responded_at}
    return latest


def list_batches(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT DISTINCT batch_id FROM pings ORDER BY sent_at DESC"
    ).fetchall()
    return [r[0] for r in rows]
