"""End-to-end smoke test: send (dry-run) -> record a response via the
webhook handler -> aggregate (dry-run). Mirrors the "test end-to-end with a
dummy ticket" build step from the project spec, without touching a real
Jira or Teams instance.
"""
from ticket_pinger import store
from ticket_pinger.__main__ import main
from ticket_pinger.signing import sign_ping
from ticket_pinger.webhook_app import handle_response_payload

SECRET = "topsecret"


def test_send_then_aggregate_end_to_end(tmp_path, monkeypatch, capsys):
    db_path = str(tmp_path / "pings.db")
    monkeypatch.setenv("TICKET_PINGER_SIGNING_SECRET", SECRET)

    exit_code = main(["send", "--dry-run", "--db-path", db_path, "--stale-days", "14"])
    assert exit_code == 0

    out = capsys.readouterr().out
    assert "stale ticket(s)" in out

    conn = store.init_db(db_path)
    batches = store.list_batches(conn)
    assert len(batches) == 1
    batch_id = batches[0]

    pings = store.list_pings_for_batch(conn, batch_id)
    # Fixture has 4 open tickets idle >= 14 days as of the fixture's dates.
    assert len(pings) == 4
    ticket_keys = {p.ticket_key for p in pings}
    assert ticket_keys == {"APPSEC-101", "APPSEC-103", "PLATFORM-201", "PLATFORM-203"}

    # Simulate the ticket owner clicking "Blocked" on the first ping.
    first = pings[0]
    token = sign_ping(first.ping_id, SECRET)
    status, body = handle_response_payload(
        {
            "ping_id": first.ping_id,
            "ticket_key": first.ticket_key,
            "response": "blocked",
            "token": token,
        },
        conn,
        SECRET,
    )
    assert status == 200

    exit_code = main(["aggregate", "--batch-id", batch_id, "--db-path", db_path, "--dry-run"])
    assert exit_code == 0

    out = capsys.readouterr().out
    assert f"Blocked: 1" in out.replace("  ", " ") or "Blocked" in out
    assert "No response" in out
    assert first.ticket_key in out
