"""HMAC signing for ping response tokens.

Adaptive Card buttons posted via a Teams Incoming Webhook call our response
endpoint directly (Action.Http) -- there's no bot registration in Path A to
authenticate the request through Teams' own signature. Instead, each card is
stamped with a per-ping token = HMAC(secret, ping_id). The response endpoint
recomputes the token server-side and compares; the raw secret never appears
in a card, so a ticket owner (or anyone who screenshots/forwards the card)
only ever sees a token that's useless for forging a response to any other
ping.
"""
from __future__ import annotations

import hashlib
import hmac


def sign_ping(ping_id: str, secret: str) -> str:
    if not secret:
        raise ValueError("signing secret must not be empty")
    return hmac.new(secret.encode(), ping_id.encode(), hashlib.sha256).hexdigest()


def verify_ping(ping_id: str, token: str, secret: str) -> bool:
    if not secret or not token:
        return False
    expected = sign_ping(ping_id, secret)
    return hmac.compare_digest(expected, token)
