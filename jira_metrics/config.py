"""Configuration for the Jira AppSec metrics pipeline.

Everything here is overridable via environment variables (see .env.example)
so the same code runs against any AFS Jira instance without edits. The
fields marked REQUIRED must be supplied by whoever wires this up against the
real Jira instance -- we don't know your project keys or custom field IDs.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from jira_metrics.models import DEFAULT_RISK_WEIGHTS, DEFAULT_SLA_DAYS, Severity

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    # python-dotenv is a convenience, not a hard requirement -- fall back to
    # whatever is already in the environment.
    pass


class ConfigError(RuntimeError):
    pass


def _split_csv(value: str | None) -> list[str]:
    if not value:
        return []
    return [v.strip() for v in value.split(",") if v.strip()]


@dataclass
class Config:
    # --- Auth (REQUIRED) -------------------------------------------------
    # Jira Cloud REST API v3 uses HTTP Basic auth with your account email +
    # an API token (https://id.atlassian.com/manage-profile/security/api-tokens).
    # Confirm with the AFS Jira admin whether a service account token already
    # exists for automation before minting a personal one.
    jira_base_url: str = ""
    jira_email: str = ""
    jira_api_token: str = ""

    # --- JQL scoping (REQUIRED: project_keys) -----------------------------
    # Jira project key(s) that hold synced Snyk/Semgrep/RHACS findings.
    project_keys: list[str] = field(default_factory=list)
    # Optional label filter, e.g. ["security-finding"], to narrow the JQL
    # further if the project also contains non-finding tickets.
    tool_labels: list[str] = field(default_factory=list)

    # --- Field mapping (confirm these against your Jira instance) --------
    # If severity is tracked in a custom field instead of the built-in
    # "priority" field, set JIRA_SEVERITY_FIELD_ID to that field's id
    # (e.g. "customfield_10042"). Leave unset to use `priority.name`.
    severity_field_id: str | None = None
    # Label prefixes used to derive repo / source tool, e.g. "repo:my-service"
    # or "tool:snyk". Adjust to match how your sync pipeline tags issues.
    repo_label_prefix: str = "repo:"
    tool_label_prefix: str = "tool:"

    # --- Metrics thresholds ------------------------------------------------
    risk_weights: dict[Severity, int] = field(default_factory=lambda: dict(DEFAULT_RISK_WEIGHTS))
    sla_days: dict[Severity, int] = field(default_factory=lambda: dict(DEFAULT_SLA_DAYS))
    # Days of no Jira activity before an open ticket counts as "stale" for
    # the ticket-triage-pinger (Project 3). Independent of sla_days above.
    stale_days: int = 14

    # --- Storage -----------------------------------------------------------
    db_path: str = "jira_metrics/data/snapshots.db"
    json_snapshot_dir: str = "jira_metrics/data/snapshots"
    report_dir: str = "jira_metrics/data/reports"

    # --- Pagination ----------------------------------------------------
    page_size: int = 100

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            jira_base_url=os.environ.get("JIRA_BASE_URL", "").rstrip("/"),
            jira_email=os.environ.get("JIRA_EMAIL", ""),
            jira_api_token=os.environ.get("JIRA_API_TOKEN", ""),
            project_keys=_split_csv(os.environ.get("JIRA_PROJECT_KEYS")),
            tool_labels=_split_csv(os.environ.get("JIRA_TOOL_LABELS")),
            severity_field_id=os.environ.get("JIRA_SEVERITY_FIELD_ID") or None,
            repo_label_prefix=os.environ.get("JIRA_REPO_LABEL_PREFIX", "repo:"),
            tool_label_prefix=os.environ.get("JIRA_TOOL_LABEL_PREFIX", "tool:"),
            db_path=os.environ.get("JIRA_METRICS_DB_PATH", "jira_metrics/data/snapshots.db"),
            json_snapshot_dir=os.environ.get(
                "JIRA_METRICS_SNAPSHOT_DIR", "jira_metrics/data/snapshots"
            ),
            report_dir=os.environ.get("JIRA_METRICS_REPORT_DIR", "jira_metrics/data/reports"),
            stale_days=int(os.environ.get("JIRA_STALE_DAYS", "14")),
        )

    def validate(self, require_auth: bool = True) -> None:
        missing = []
        if require_auth:
            if not self.jira_base_url:
                missing.append("JIRA_BASE_URL")
            if not self.jira_email:
                missing.append("JIRA_EMAIL")
            if not self.jira_api_token:
                missing.append("JIRA_API_TOKEN")
        if not self.project_keys:
            missing.append("JIRA_PROJECT_KEYS")
        if missing:
            raise ConfigError(
                "Missing required config: "
                + ", ".join(missing)
                + ". Set these in your environment or .env file -- see .env.example. "
                "Confirm JIRA_PROJECT_KEYS and JIRA_SEVERITY_FIELD_ID with your AFS "
                "Jira admin if you're not sure of the values."
            )
