from datetime import datetime, timezone

from ticket_pinger import store

NOW = datetime(2026, 7, 17, tzinfo=timezone.utc)


def make_ping(ping_id, batch_id="batch-1", ticket_key="APPSEC-101"):
    return store.Ping(
        ping_id=ping_id,
        batch_id=batch_id,
        ticket_key=ticket_key,
        project="APPSEC",
        severity="Critical",
        summary="SQL injection",
        assignee_name="Priya Nair",
        assignee_email="priya.nair@example.com",
        days_since_update=16,
        url="https://example.atlassian.net/browse/APPSEC-101",
        sent_at=NOW,
    )


def test_record_and_get_ping(tmp_path):
    conn = store.init_db(str(tmp_path / "pings.db"))
    store.record_ping(conn, make_ping("ping-1"))

    ping = store.get_ping(conn, "ping-1")
    assert ping is not None
    assert ping.ticket_key == "APPSEC-101"
    assert ping.assignee_name == "Priya Nair"


def test_get_ping_returns_none_for_unknown_id(tmp_path):
    conn = store.init_db(str(tmp_path / "pings.db"))
    assert store.get_ping(conn, "nope") is None


def test_list_pings_for_batch_only_returns_matching_batch(tmp_path):
    conn = store.init_db(str(tmp_path / "pings.db"))
    store.record_ping(conn, make_ping("ping-1", batch_id="batch-1", ticket_key="APPSEC-101"))
    store.record_ping(conn, make_ping("ping-2", batch_id="batch-2", ticket_key="APPSEC-102"))

    pings = store.list_pings_for_batch(conn, "batch-1")
    assert [p.ping_id for p in pings] == ["ping-1"]


def test_latest_responses_for_batch_uses_most_recent_response(tmp_path):
    conn = store.init_db(str(tmp_path / "pings.db"))
    store.record_ping(conn, make_ping("ping-1"))

    store.record_response(conn, "ping-1", "APPSEC-101", "blocked", NOW)
    store.record_response(conn, "ping-1", "APPSEC-101", "done", NOW.replace(hour=12))

    latest = store.latest_responses_for_batch(conn, "batch-1")
    assert latest["ping-1"]["response"] == "done"


def test_latest_responses_for_batch_omits_pings_with_no_response(tmp_path):
    conn = store.init_db(str(tmp_path / "pings.db"))
    store.record_ping(conn, make_ping("ping-1"))

    latest = store.latest_responses_for_batch(conn, "batch-1")
    assert latest == {}


def test_list_batches_returns_distinct_batches(tmp_path):
    conn = store.init_db(str(tmp_path / "pings.db"))
    store.record_ping(conn, make_ping("ping-1", batch_id="batch-1"))
    store.record_ping(conn, make_ping("ping-2", batch_id="batch-2", ticket_key="APPSEC-102"))

    assert set(store.list_batches(conn)) == {"batch-1", "batch-2"}
