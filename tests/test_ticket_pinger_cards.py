import json

from ticket_pinger.cards import build_summary_card, build_ticket_card, wrap_for_incoming_webhook
from ticket_pinger.signing import sign_ping, verify_ping


def test_build_ticket_card_includes_three_response_actions():
    card = build_ticket_card(
        ping_id="batch-1-abc",
        ticket_key="APPSEC-101",
        summary="SQL injection in checkout service",
        severity="Critical",
        project="APPSEC",
        days_since_update=16,
        url="https://example.atlassian.net/browse/APPSEC-101",
        assignee_name="Priya Nair",
        response_base_url="http://localhost:8000",
        signing_secret="topsecret",
    )
    titles = [a["title"] for a in card["actions"]]
    assert titles == ["Still in progress", "Blocked", "Done"]
    for action in card["actions"]:
        assert action["type"] == "Action.Http"
        assert action["method"] == "POST"
        assert action["url"] == "http://localhost:8000/respond"


def test_build_ticket_card_action_body_carries_valid_signed_token():
    card = build_ticket_card(
        ping_id="batch-1-abc",
        ticket_key="APPSEC-101",
        summary="SQL injection",
        severity="Critical",
        project="APPSEC",
        days_since_update=16,
        url="https://example.atlassian.net/browse/APPSEC-101",
        assignee_name="Priya Nair",
        response_base_url="http://localhost:8000",
        signing_secret="topsecret",
    )
    body = json.loads(card["actions"][0]["body"])
    assert body["ping_id"] == "batch-1-abc"
    assert body["ticket_key"] == "APPSEC-101"
    assert body["response"] == "in_progress"
    assert verify_ping("batch-1-abc", body["token"], "topsecret") is True
    # A different secret must not be able to forge the same token.
    assert body["token"] != sign_ping("batch-1-abc", "wrong-secret")


def test_build_ticket_card_does_not_leak_raw_secret():
    card = build_ticket_card(
        ping_id="batch-1-abc",
        ticket_key="APPSEC-101",
        summary="SQL injection",
        severity="Critical",
        project="APPSEC",
        days_since_update=16,
        url="https://example.atlassian.net/browse/APPSEC-101",
        assignee_name="Priya Nair",
        response_base_url="http://localhost:8000",
        signing_secret="topsecret",
    )
    assert "topsecret" not in json.dumps(card)


def test_wrap_for_incoming_webhook_uses_adaptive_card_content_type():
    envelope = wrap_for_incoming_webhook({"type": "AdaptiveCard"})
    assert envelope["type"] == "message"
    assert envelope["attachments"][0]["contentType"] == "application/vnd.microsoft.card.adaptive"
    assert envelope["attachments"][0]["content"] == {"type": "AdaptiveCard"}


def test_build_summary_card_includes_all_lines():
    card = build_summary_card("Summary", ["line one", "line two"])
    texts = [b["text"] for b in card["body"]]
    assert "line one" in texts
    assert "line two" in texts
