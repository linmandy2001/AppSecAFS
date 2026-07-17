from datetime import datetime, timezone

from ticket_pinger.aggregate import build_summary, format_summary_text
from ticket_pinger.store import Ping

NOW = datetime(2026, 7, 17, tzinfo=timezone.utc)


def make_ping(ping_id, ticket_key, assignee_name="Priya Nair"):
    return Ping(
        ping_id=ping_id,
        batch_id="batch-1",
        ticket_key=ticket_key,
        project="APPSEC",
        severity="Critical",
        summary="finding",
        assignee_name=assignee_name,
        assignee_email="a@example.com",
        days_since_update=16,
        url=f"https://example.atlassian.net/browse/{ticket_key}",
        sent_at=NOW,
    )


def test_build_summary_counts_each_response_type():
    pings = [
        make_ping("p1", "APPSEC-101"),
        make_ping("p2", "APPSEC-102"),
        make_ping("p3", "APPSEC-103"),
        make_ping("p4", "APPSEC-104"),
    ]
    responses = {
        "p1": {"response": "in_progress", "responded_at": NOW.isoformat()},
        "p2": {"response": "blocked", "responded_at": NOW.isoformat()},
        "p3": {"response": "done", "responded_at": NOW.isoformat()},
    }
    summary = build_summary(pings, responses)

    assert summary["total_pinged"] == 4
    assert summary["counts"] == {"in_progress": 1, "blocked": 1, "done": 1, "no_response": 1}
    assert [r["ticket_key"] for r in summary["no_response"]] == ["APPSEC-104"]
    assert [r["ticket_key"] for r in summary["blocked"]] == ["APPSEC-102"]


def test_build_summary_with_no_responses_at_all():
    pings = [make_ping("p1", "APPSEC-101")]
    summary = build_summary(pings, {})
    assert summary["counts"]["no_response"] == 1
    assert summary["tickets"][0]["response"] is None


def test_format_summary_text_flags_blocked_and_no_response_sections():
    pings = [make_ping("p1", "APPSEC-101"), make_ping("p2", "APPSEC-102")]
    responses = {"p1": {"response": "blocked", "responded_at": NOW.isoformat()}}
    summary = build_summary(pings, responses)

    lines = format_summary_text(summary, "batch-1")
    text = "\n".join(lines)
    assert "batch-1" in text
    assert "Blocked (needs attention before O&I):" in text
    assert "APPSEC-101" in text
    assert "No response -- chase manually:" in text
    assert "APPSEC-102" in text
