"""Transform layer: derive WoW deltas, aging findings, and risk scores.

All functions here are pure (no I/O) so they're easy to unit test and safe
for Project 2 to import directly.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Optional

from jira_metrics.models import (
    DEFAULT_RISK_WEIGHTS,
    DEFAULT_SLA_DAYS,
    Finding,
    Severity,
    Snapshot,
    utcnow,
)

ALL_SEVERITIES = list(Severity)


def group_by_project(findings: list[Finding]) -> dict[str, list[Finding]]:
    grouped: dict[str, list[Finding]] = defaultdict(list)
    for finding in findings:
        grouped[finding.project].append(finding)
    return dict(grouped)


def severity_counts(findings: list[Finding], open_only: bool = True) -> dict[str, int]:
    """Count findings per severity tier. Unclassified severities are skipped."""
    counts = {s.value: 0 for s in ALL_SEVERITIES}
    for finding in findings:
        if open_only and not finding.is_open:
            continue
        if finding.severity is None:
            continue
        counts[finding.severity.value] += 1
    return counts


def risk_score(
    counts: dict[str, int], weights: Optional[dict[Severity, int]] = None
) -> int:
    """Severity-weighted risk score: sum(weight[severity] * open_count[severity])."""
    weights = weights or DEFAULT_RISK_WEIGHTS
    return sum(counts.get(severity.value, 0) * weight for severity, weight in weights.items())


def aging_findings(
    findings: list[Finding],
    sla_days: Optional[dict[Severity, int]] = None,
    as_of: Optional[datetime] = None,
) -> list[dict]:
    """Open findings that have exceeded their severity's SLA threshold."""
    sla_days = sla_days or DEFAULT_SLA_DAYS
    as_of = as_of or utcnow()
    aged = []
    for finding in findings:
        if not finding.is_open or finding.severity is None or finding.created_at is None:
            continue
        threshold = sla_days.get(finding.severity)
        if threshold is None:
            continue
        age = finding.age_days(as_of=as_of)
        if age is not None and age > threshold:
            aged.append(
                {
                    "key": finding.key,
                    "project": finding.project,
                    "repo": finding.repo,
                    "severity": finding.severity.value,
                    "days_open": age,
                    "sla_threshold_days": threshold,
                    "over_by_days": age - threshold,
                    "url": finding.url,
                }
            )
    aged.sort(key=lambda a: a["over_by_days"], reverse=True)
    return aged


def stale_findings(
    findings: list[Finding],
    stale_days: int,
    as_of: Optional[datetime] = None,
) -> list[dict]:
    """Open findings with no Jira activity (status/comment/field change) in
    `stale_days` -- the ticket-triage-pinger's trigger, independent of the
    created-date SLA aging clock above."""
    as_of = as_of or utcnow()
    stale = []
    for finding in findings:
        if not finding.is_open:
            continue
        days_idle = finding.days_since_update(as_of=as_of)
        if days_idle is not None and days_idle >= stale_days:
            stale.append(
                {
                    "key": finding.key,
                    "project": finding.project,
                    "repo": finding.repo,
                    "severity": finding.severity.value if finding.severity else None,
                    "summary": finding.summary,
                    "assignee_name": finding.assignee_name,
                    "assignee_email": finding.assignee_email,
                    "days_since_update": days_idle,
                    "url": finding.url,
                }
            )
    stale.sort(key=lambda s: s["days_since_update"], reverse=True)
    return stale


def wow_delta(
    current_counts: dict[str, int], previous_counts: Optional[dict[str, int]]
) -> Optional[dict[str, int]]:
    """Per-severity week-over-week delta. None if there's no prior snapshot."""
    if previous_counts is None:
        return None
    return {
        severity: current_counts.get(severity, 0) - previous_counts.get(severity, 0)
        for severity in current_counts
    }


def _project_report(
    findings: list[Finding],
    previous_findings: Optional[list[Finding]],
    sla_days: dict[Severity, int],
    weights: dict[Severity, int],
    as_of: datetime,
) -> dict:
    counts = severity_counts(findings)
    previous_counts = severity_counts(previous_findings) if previous_findings is not None else None
    return {
        "open_counts": counts,
        "total_open": sum(counts.values()),
        "risk_score": risk_score(counts, weights),
        "aging": aging_findings(findings, sla_days, as_of=as_of),
        "wow_delta": wow_delta(counts, previous_counts),
    }


def build_report(
    findings: list[Finding],
    previous_snapshot: Optional[Snapshot],
    sla_days: Optional[dict[Severity, int]] = None,
    weights: Optional[dict[Severity, int]] = None,
    as_of: Optional[datetime] = None,
) -> dict:
    """Assemble the full metrics report: per-project breakdown + totals."""
    sla_days = sla_days or DEFAULT_SLA_DAYS
    weights = weights or DEFAULT_RISK_WEIGHTS
    as_of = as_of or utcnow()

    by_project = group_by_project(findings)
    previous_by_project = (
        group_by_project(previous_snapshot.findings) if previous_snapshot else {}
    )

    projects_report = {}
    for project, project_findings in sorted(by_project.items()):
        previous_findings = previous_by_project.get(project) if previous_snapshot else None
        projects_report[project] = _project_report(
            project_findings, previous_findings, sla_days, weights, as_of
        )

    total_counts = severity_counts(findings)
    total_previous_counts = (
        severity_counts(previous_snapshot.findings) if previous_snapshot else None
    )

    return {
        "run_at": as_of.isoformat(),
        "previous_run_at": previous_snapshot.run_at.isoformat() if previous_snapshot else None,
        "projects": projects_report,
        "totals": {
            "open_counts": total_counts,
            "total_open": sum(total_counts.values()),
            "risk_score": risk_score(total_counts, weights),
            "aging": aging_findings(findings, sla_days, as_of=as_of),
            "wow_delta": wow_delta(total_counts, total_previous_counts),
        },
    }
