from datetime import datetime, timezone

from ticket_pinger import store
from ticket_pinger.signing import sign_ping
from ticket_pinger.webhook_app import handle_response_payload

NOW = datetime(2026, 7, 17, tzinfo=timezone.utc)
SECRET = "topsecret"


def seed_ping(conn, ping_id="ping-1", ticket_key="APPSEC-101"):
    store.record_ping(
        conn,
        store.Ping(
            ping_id=ping_id,
            batch_id="batch-1",
            ticket_key=ticket_key,
            project="APPSEC",
            severity="Critical",
            summary="finding",
            assignee_name="Priya Nair",
            assignee_email="priya.nair@example.com",
            days_since_update=16,
            url="https://example.atlassian.net/browse/APPSEC-101",
            sent_at=NOW,
        ),
    )


def test_handle_response_payload_records_valid_response(tmp_path):
    conn = store.init_db(str(tmp_path / "pings.db"))
    seed_ping(conn)
    token = sign_ping("ping-1", SECRET)

    status, body = handle_response_payload(
        {"ping_id": "ping-1", "ticket_key": "APPSEC-101", "response": "blocked", "token": token},
        conn,
        SECRET,
    )

    assert status == 200
    assert body["status"] == "recorded"
    latest = store.latest_responses_for_batch(conn, "batch-1")
    assert latest["ping-1"]["response"] == "blocked"


def test_handle_response_payload_rejects_missing_fields(tmp_path):
    conn = store.init_db(str(tmp_path / "pings.db"))
    status, body = handle_response_payload({"ping_id": "ping-1"}, conn, SECRET)
    assert status == 400
    assert "error" in body


def test_handle_response_payload_rejects_invalid_response_value(tmp_path):
    conn = store.init_db(str(tmp_path / "pings.db"))
    seed_ping(conn)
    token = sign_ping("ping-1", SECRET)

    status, body = handle_response_payload(
        {"ping_id": "ping-1", "ticket_key": "APPSEC-101", "response": "on_fire", "token": token},
        conn,
        SECRET,
    )
    assert status == 400


def test_handle_response_payload_rejects_forged_token(tmp_path):
    conn = store.init_db(str(tmp_path / "pings.db"))
    seed_ping(conn)

    status, body = handle_response_payload(
        {"ping_id": "ping-1", "ticket_key": "APPSEC-101", "response": "done", "token": "not-a-real-token"},
        conn,
        SECRET,
    )
    assert status == 401


def test_handle_response_payload_rejects_token_signed_for_different_ping(tmp_path):
    conn = store.init_db(str(tmp_path / "pings.db"))
    seed_ping(conn, ping_id="ping-1")
    seed_ping(conn, ping_id="ping-2", ticket_key="APPSEC-102")
    token_for_ping_2 = sign_ping("ping-2", SECRET)

    status, body = handle_response_payload(
        {"ping_id": "ping-1", "ticket_key": "APPSEC-101", "response": "done", "token": token_for_ping_2},
        conn,
        SECRET,
    )
    assert status == 401


def test_handle_response_payload_rejects_unknown_ping_id(tmp_path):
    conn = store.init_db(str(tmp_path / "pings.db"))
    token = sign_ping("ghost-ping", SECRET)

    status, body = handle_response_payload(
        {"ping_id": "ghost-ping", "ticket_key": "APPSEC-101", "response": "done", "token": token},
        conn,
        SECRET,
    )
    assert status == 404


def test_handle_response_payload_rejects_ticket_key_mismatch(tmp_path):
    conn = store.init_db(str(tmp_path / "pings.db"))
    seed_ping(conn, ping_id="ping-1", ticket_key="APPSEC-101")
    token = sign_ping("ping-1", SECRET)

    status, body = handle_response_payload(
        {"ping_id": "ping-1", "ticket_key": "APPSEC-999", "response": "done", "token": token},
        conn,
        SECRET,
    )
    assert status == 422


def test_flask_app_respond_endpoint_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setenv("TICKET_PINGER_DB_PATH", str(tmp_path / "pings.db"))
    monkeypatch.setenv("TICKET_PINGER_SIGNING_SECRET", SECRET)
    monkeypatch.setenv("TEAMS_INCOMING_WEBHOOK_URL", "https://example.invalid/webhook")

    from ticket_pinger.config import Config
    from ticket_pinger.webhook_app import create_app

    config = Config.from_env()
    app = create_app(config)
    conn = store.init_db(config.db_path)
    seed_ping(conn)

    client = app.test_client()
    token = sign_ping("ping-1", SECRET)
    resp = client.post(
        "/respond",
        json={"ping_id": "ping-1", "ticket_key": "APPSEC-101", "response": "done", "token": token},
    )
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "recorded"

    health = client.get("/healthz")
    assert health.status_code == 200
