"""Shared data models for the Jira AppSec metrics pipeline.

These types are the contract between extract -> transform -> store, and are
also what Project 2 (the PPTX deck automation) should import instead of
re-parsing Jira JSON itself.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from enum import Enum
from typing import Optional


class Severity(str, Enum):
    CRITICAL = "Critical"
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"
    INFO = "Info"

    @classmethod
    def from_str(cls, value: Optional[str]) -> Optional["Severity"]:
        if not value:
            return None
        normalized = value.strip().lower()
        for member in cls:
            if member.value.lower() == normalized:
                return member
        # Jira "priority" fields commonly use Highest/Lowest instead of
        # Critical/Info -- map the common aliases we see from Snyk/Semgrep/
        # RHACS -> Jira priority sync pipelines.
        aliases = {
            "highest": cls.CRITICAL,
            "blocker": cls.CRITICAL,
            "major": cls.HIGH,
            "minor": cls.MEDIUM,
            "lowest": cls.INFO,
            "trivial": cls.INFO,
        }
        return aliases.get(normalized)


# Severity-weighted risk score, per Project 1 spec.
DEFAULT_RISK_WEIGHTS: dict[Severity, int] = {
    Severity.CRITICAL: 10,
    Severity.HIGH: 5,
    Severity.MEDIUM: 2,
    Severity.LOW: 1,
    Severity.INFO: 0,
}

# "Aging" SLA thresholds in days. Critical > 15 days is the one explicitly
# called out in the spec; the rest are reasonable defaults -- tune per your
# org's actual SLA policy.
DEFAULT_SLA_DAYS: dict[Severity, int] = {
    Severity.CRITICAL: 15,
    Severity.HIGH: 30,
    Severity.MEDIUM: 60,
    Severity.LOW: 90,
    Severity.INFO: 180,
}

# Jira "statusCategory" keys that mean the issue is resolved/closed.
DONE_STATUS_CATEGORY_KEYS = {"done"}


def parse_jira_datetime(value: Optional[str]) -> Optional[datetime]:
    """Parse a Jira REST API v3 timestamp, e.g. '2024-01-15T10:23:45.000+0000'."""
    if not value:
        return None
    fmts = ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z")
    for fmt in fmts:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Finding:
    """A single SCA/SAST/DAST finding, normalized from a Jira issue."""

    key: str
    project: str
    summary: str
    severity: Optional[Severity]
    status: str
    is_open: bool
    labels: list[str] = field(default_factory=list)
    issue_type: str = ""
    repo: Optional[str] = None
    source_tool: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
    url: str = ""
    assignee_name: Optional[str] = None
    assignee_email: Optional[str] = None

    def age_days(self, as_of: Optional[datetime] = None) -> Optional[int]:
        """Days the finding has been open (or was open until resolution)."""
        if self.created_at is None:
            return None
        end = self.resolved_at if (self.resolved_at and not self.is_open) else (as_of or utcnow())
        return (end - self.created_at).days

    def days_since_update(self, as_of: Optional[datetime] = None) -> Optional[int]:
        """Days since the issue last changed -- the "stale" clock (distinct
        from age_days, which tracks time-since-created for SLA purposes)."""
        if self.updated_at is None:
            return None
        return ((as_of or utcnow()) - self.updated_at).days

    def to_dict(self) -> dict:
        d = asdict(self)
        d["severity"] = self.severity.value if self.severity else None
        d["created_at"] = self.created_at.isoformat() if self.created_at else None
        d["updated_at"] = self.updated_at.isoformat() if self.updated_at else None
        d["resolved_at"] = self.resolved_at.isoformat() if self.resolved_at else None
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Finding":
        return cls(
            key=d["key"],
            project=d["project"],
            summary=d.get("summary", ""),
            severity=Severity.from_str(d.get("severity")),
            status=d.get("status", ""),
            is_open=d.get("is_open", False),
            labels=d.get("labels", []) or [],
            issue_type=d.get("issue_type", ""),
            repo=d.get("repo"),
            source_tool=d.get("source_tool"),
            created_at=_parse_iso(d.get("created_at")),
            updated_at=_parse_iso(d.get("updated_at")),
            resolved_at=_parse_iso(d.get("resolved_at")),
            url=d.get("url", ""),
            assignee_name=d.get("assignee_name"),
            assignee_email=d.get("assignee_email"),
        )


def _parse_iso(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    return datetime.fromisoformat(value)


@dataclass
class Snapshot:
    """A point-in-time capture of all findings pulled from Jira."""

    run_at: datetime
    findings: list[Finding] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "run_at": self.run_at.isoformat(),
            "findings": [f.to_dict() for f in self.findings],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Snapshot":
        return cls(
            run_at=datetime.fromisoformat(d["run_at"]),
            findings=[Finding.from_dict(f) for f in d.get("findings", [])],
        )
