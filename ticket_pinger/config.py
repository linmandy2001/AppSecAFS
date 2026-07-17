"""Configuration for the AppSec ticket triage pinger.

Reuses jira_metrics.Config for Jira access + the stale-days threshold, and
adds the Teams/webhook-specific settings on top.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass


class ConfigError(RuntimeError):
    pass


@dataclass
class Config:
    # --- Teams (REQUIRED to actually send pings) ---------------------------
    # Incoming Webhook URL for the target Teams channel. Set up via
    # Teams -> channel -> Workflows -> "Post to a channel when a webhook
    # request is received".
    teams_webhook_url: str = ""

    # --- Response collection endpoint --------------------------------------
    # Public HTTPS base URL of the ticket_pinger webhook_app -- Adaptive Card
    # buttons POST here. Adjust once deployed (e.g. an Azure Function URL).
    response_base_url: str = "http://localhost:8000"
    # HMAC secret used to sign each ping so the response endpoint can verify
    # a submission wasn't forged/replayed for a different ticket, without
    # ever embedding the raw secret in a card a ticket owner can see.
    signing_secret: str = ""

    # --- Storage -------------------------------------------------------------
    db_path: str = "ticket_pinger/data/pings.db"

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            teams_webhook_url=os.environ.get("TEAMS_INCOMING_WEBHOOK_URL", ""),
            response_base_url=os.environ.get(
                "TICKET_PINGER_RESPONSE_BASE_URL", "http://localhost:8000"
            ).rstrip("/"),
            signing_secret=os.environ.get("TICKET_PINGER_SIGNING_SECRET", ""),
            db_path=os.environ.get("TICKET_PINGER_DB_PATH", "ticket_pinger/data/pings.db"),
        )

    def validate(self, require_webhook: bool = True) -> None:
        missing = []
        if require_webhook and not self.teams_webhook_url:
            missing.append("TEAMS_INCOMING_WEBHOOK_URL")
        # Required even in --dry-run: card tokens are signed locally, and a
        # batch's tokens must stay valid if it's later posted for real.
        if not self.signing_secret:
            missing.append("TICKET_PINGER_SIGNING_SECRET")
        if missing:
            raise ConfigError(
                "Missing required config: "
                + ", ".join(missing)
                + ". Set these in your environment or .env file -- see .env.example. "
                "Confirm with your Teams admin/IT whether an Incoming Webhook is "
                "permitted before wiring this up for real."
            )
