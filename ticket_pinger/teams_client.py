"""Posts Adaptive Cards to a Teams channel via an Incoming Webhook.

Path A only -- no bot registration, so this can only post to the channel
the webhook was created for (send-only, no DMs). See the README for the
Path B (Bot Framework + Graph API) tradeoff if per-owner DMs are needed.
"""
from __future__ import annotations

import time
from typing import Optional

import requests


class TeamsWebhookError(RuntimeError):
    pass


class TeamsWebhookClient:
    def __init__(
        self,
        webhook_url: str,
        session: Optional[requests.Session] = None,
        timeout: int = 15,
        max_retries: int = 3,
    ):
        if not webhook_url:
            raise TeamsWebhookError("Teams incoming webhook URL is not configured")
        self.webhook_url = webhook_url
        self.timeout = timeout
        self.max_retries = max_retries
        self.session = session or requests.Session()

    def post(self, message_envelope: dict) -> None:
        """POST a message envelope (see cards.wrap_for_incoming_webhook) to
        the channel. Raises TeamsWebhookError on a non-retryable failure."""
        last_error: Optional[Exception] = None
        for attempt in range(self.max_retries):
            resp = self.session.post(self.webhook_url, json=message_envelope, timeout=self.timeout)
            if resp.status_code == 429 or resp.status_code >= 500:
                last_error = TeamsWebhookError(
                    f"Teams webhook post failed with {resp.status_code}: {resp.text[:200]}"
                )
                retry_after = float(resp.headers.get("Retry-After", 2 ** attempt))
                time.sleep(retry_after)
                continue
            if not resp.ok:
                raise TeamsWebhookError(
                    f"Teams webhook post failed with {resp.status_code}: {resp.text[:500]}"
                )
            return
        raise last_error or TeamsWebhookError("Teams webhook post failed after retries")
