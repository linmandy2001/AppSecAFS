"""Adaptive Card templates for pinging a stale ticket's owner.

Pure functions -- no network I/O -- so they're easy to unit test and to
preview (dump the JSON and paste it into the Adaptive Cards designer:
https://adaptivecards.io/designer/).
"""
from __future__ import annotations

from ticket_pinger.signing import sign_ping

ADAPTIVE_CARD_SCHEMA = "http://adaptivecards.io/schemas/adaptive-card.json"
ADAPTIVE_CARD_VERSION = "1.4"

# (response value stored in the DB, button label)
RESPONSE_OPTIONS = [
    ("in_progress", "Still in progress"),
    ("blocked", "Blocked"),
    ("done", "Done"),
]


def build_ticket_card(
    ping_id: str,
    ticket_key: str,
    summary: str,
    severity: str | None,
    project: str,
    days_since_update: int,
    url: str,
    assignee_name: str | None,
    response_base_url: str,
    signing_secret: str,
) -> dict:
    """Build the Adaptive Card for a single stale-ticket ping.

    Each response button is an Action.Http POST straight to our collection
    endpoint (see webhook_app.py) carrying a per-ping HMAC token -- see
    signing.py for why we sign instead of embedding the raw secret.
    """
    token = sign_ping(ping_id, signing_secret)
    respond_url = f"{response_base_url}/respond"

    greeting = f"Hi {assignee_name}," if assignee_name else "Hi,"

    actions = []
    for value, label in RESPONSE_OPTIONS:
        actions.append(
            {
                "type": "Action.Http",
                "title": label,
                "method": "POST",
                "url": respond_url,
                "headers": [{"name": "Content-Type", "value": "application/json"}],
                "body": (
                    '{"ping_id": "%s", "ticket_key": "%s", "response": "%s", "token": "%s"}'
                    % (ping_id, ticket_key, value, token)
                ),
            }
        )

    return {
        "$schema": ADAPTIVE_CARD_SCHEMA,
        "type": "AdaptiveCard",
        "version": ADAPTIVE_CARD_VERSION,
        "body": [
            {
                "type": "TextBlock",
                "text": "AppSec ticket status check",
                "weight": "Bolder",
                "size": "Medium",
            },
            {
                "type": "TextBlock",
                "text": greeting,
                "wrap": True,
            },
            {
                "type": "TextBlock",
                "text": (
                    f"**[{ticket_key}]({url})** has had no activity in "
                    f"{days_since_update} days: {summary}"
                ),
                "wrap": True,
            },
            {
                "type": "FactSet",
                "facts": [
                    {"title": "Project", "value": project},
                    {"title": "Severity", "value": severity or "Unset"},
                    {"title": "Idle", "value": f"{days_since_update} days"},
                ],
            },
            {
                "type": "TextBlock",
                "text": "What's the status? (one click, no login needed)",
                "wrap": True,
                "isSubtle": True,
            },
        ],
        "actions": actions,
    }


def wrap_for_incoming_webhook(card: dict) -> dict:
    """Wrap an Adaptive Card in the envelope a Teams Incoming Webhook expects."""
    return {
        "type": "message",
        "attachments": [
            {
                "contentType": "application/vnd.microsoft.card.adaptive",
                "content": card,
            }
        ],
    }


def build_summary_card(title: str, text_lines: list[str]) -> dict:
    """Plain informational card used for the pre-O&I aggregation summary."""
    body = [{"type": "TextBlock", "text": title, "weight": "Bolder", "size": "Medium"}]
    body.extend({"type": "TextBlock", "text": line, "wrap": True} for line in text_lines)
    return {
        "$schema": ADAPTIVE_CARD_SCHEMA,
        "type": "AdaptiveCard",
        "version": ADAPTIVE_CARD_VERSION,
        "body": body,
    }
