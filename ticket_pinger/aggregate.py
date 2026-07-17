"""Compile collected Adaptive Card responses into one O&I-ready summary.

Pure functions -- no I/O -- operating on the store.Ping / response dicts so
they're trivial to unit test.
"""
from __future__ import annotations

from ticket_pinger.store import Ping

RESPONSE_LABELS = {
    "in_progress": "Still in progress",
    "blocked": "Blocked",
    "done": "Done",
    None: "No response yet",
}


def build_summary(pings: list[Ping], responses: dict[str, dict]) -> dict:
    """responses: ping_id -> {"response": ..., "responded_at": ...}, as
    returned by store.latest_responses_for_batch."""
    rows = []
    counts = {"in_progress": 0, "blocked": 0, "done": 0, "no_response": 0}
    for ping in pings:
        resp = responses.get(ping.ping_id)
        response_value = resp["response"] if resp else None
        counts["no_response" if response_value is None else response_value] += 1
        rows.append(
            {
                "ticket_key": ping.ticket_key,
                "project": ping.project,
                "severity": ping.severity,
                "assignee_name": ping.assignee_name,
                "days_since_update": ping.days_since_update,
                "url": ping.url,
                "response": response_value,
                "responded_at": resp["responded_at"] if resp else None,
            }
        )

    rows.sort(key=lambda r: (r["response"] is not None, r["ticket_key"]))

    return {
        "total_pinged": len(pings),
        "counts": counts,
        "no_response": [r for r in rows if r["response"] is None],
        "blocked": [r for r in rows if r["response"] == "blocked"],
        "tickets": rows,
    }


def format_summary_text(summary: dict, batch_id: str) -> list[str]:
    """Lines for a plain-text / Adaptive Card summary message."""
    counts = summary["counts"]
    lines = [
        f"Batch `{batch_id}` -- {summary['total_pinged']} stale tickets pinged.",
        f"Still in progress: {counts['in_progress']}  |  "
        f"Blocked: {counts['blocked']}  |  Done: {counts['done']}  |  "
        f"No response: {counts['no_response']}",
    ]

    if summary["blocked"]:
        lines.append("")
        lines.append("Blocked (needs attention before O&I):")
        for row in summary["blocked"]:
            lines.append(f"  - [{row['ticket_key']}]({row['url']}) ({row['project']})")

    if summary["no_response"]:
        lines.append("")
        lines.append("No response -- chase manually:")
        for row in summary["no_response"]:
            who = row["assignee_name"] or "unassigned"
            lines.append(f"  - [{row['ticket_key']}]({row['url']}) ({row['project']}, {who})")

    return lines
