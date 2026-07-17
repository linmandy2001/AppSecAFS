from datetime import datetime, timedelta, timezone

from jira_metrics.models import Finding, Severity, Snapshot
from jira_metrics.transform import (
    aging_findings,
    build_report,
    risk_score,
    severity_counts,
    stale_findings,
    wow_delta,
)

NOW = datetime(2026, 7, 17, tzinfo=timezone.utc)


def make_finding(
    key,
    project="APPSEC",
    severity=Severity.HIGH,
    is_open=True,
    created_days_ago=1,
    resolved=False,
    updated_days_ago=None,
    assignee_name=None,
    assignee_email=None,
):
    created = NOW - timedelta(days=created_days_ago)
    updated = NOW - timedelta(days=updated_days_ago if updated_days_ago is not None else created_days_ago)
    return Finding(
        key=key,
        project=project,
        summary=f"finding {key}",
        severity=severity,
        status="Open" if is_open else "Done",
        is_open=is_open,
        created_at=created,
        updated_at=updated,
        resolved_at=NOW if resolved else None,
        assignee_name=assignee_name,
        assignee_email=assignee_email,
    )


def test_severity_counts_only_counts_open_by_default():
    findings = [
        make_finding("A-1", severity=Severity.CRITICAL, is_open=True),
        make_finding("A-2", severity=Severity.CRITICAL, is_open=False, resolved=True),
        make_finding("A-3", severity=Severity.HIGH, is_open=True),
    ]
    counts = severity_counts(findings)
    assert counts[Severity.CRITICAL.value] == 1
    assert counts[Severity.HIGH.value] == 1
    assert counts[Severity.MEDIUM.value] == 0


def test_risk_score_uses_default_weights():
    counts = {"Critical": 2, "High": 1, "Medium": 3, "Low": 4, "Info": 100}
    # 2*10 + 1*5 + 3*2 + 4*1 + 100*0 = 20+5+6+4+0 = 35
    assert risk_score(counts) == 35


def test_aging_findings_flags_only_findings_over_sla():
    findings = [
        make_finding("A-1", severity=Severity.CRITICAL, created_days_ago=20),  # over 15d SLA
        make_finding("A-2", severity=Severity.CRITICAL, created_days_ago=5),  # under SLA
        make_finding("A-3", severity=Severity.LOW, created_days_ago=20),  # under 90d SLA
    ]
    aged = aging_findings(findings, as_of=NOW)
    assert [a["key"] for a in aged] == ["A-1"]
    assert aged[0]["over_by_days"] == 5


def test_aging_findings_excludes_closed_findings():
    findings = [make_finding("A-1", severity=Severity.CRITICAL, created_days_ago=100, is_open=False, resolved=True)]
    assert aging_findings(findings, as_of=NOW) == []


def test_stale_findings_flags_only_open_tickets_idle_past_threshold():
    findings = [
        make_finding("A-1", updated_days_ago=20, assignee_name="Priya Nair"),  # stale
        make_finding("A-2", updated_days_ago=3),  # fresh
        make_finding("A-3", updated_days_ago=20, is_open=False, resolved=True),  # closed, excluded
    ]
    stale = stale_findings(findings, stale_days=14, as_of=NOW)
    assert [s["key"] for s in stale] == ["A-1"]
    assert stale[0]["days_since_update"] == 20
    assert stale[0]["assignee_name"] == "Priya Nair"


def test_stale_findings_threshold_is_inclusive():
    findings = [make_finding("A-1", updated_days_ago=14)]
    stale = stale_findings(findings, stale_days=14, as_of=NOW)
    assert [s["key"] for s in stale] == ["A-1"]


def test_stale_findings_sorted_most_idle_first():
    findings = [
        make_finding("A-1", updated_days_ago=15),
        make_finding("A-2", updated_days_ago=40),
        make_finding("A-3", updated_days_ago=20),
    ]
    stale = stale_findings(findings, stale_days=14, as_of=NOW)
    assert [s["key"] for s in stale] == ["A-2", "A-3", "A-1"]


def test_wow_delta_none_without_previous():
    assert wow_delta({"Critical": 1}, None) is None


def test_wow_delta_computes_difference():
    current = {"Critical": 5, "High": 2}
    previous = {"Critical": 3, "High": 4}
    delta = wow_delta(current, previous)
    assert delta["Critical"] == 2
    assert delta["High"] == -2


def test_build_report_groups_by_project_and_totals():
    findings = [
        make_finding("A-1", project="APPSEC", severity=Severity.CRITICAL),
        make_finding("A-2", project="APPSEC", severity=Severity.HIGH),
        make_finding("B-1", project="PLATFORM", severity=Severity.MEDIUM),
    ]
    report = build_report(findings, previous_snapshot=None, as_of=NOW)

    assert set(report["projects"].keys()) == {"APPSEC", "PLATFORM"}
    assert report["projects"]["APPSEC"]["open_counts"]["Critical"] == 1
    assert report["projects"]["APPSEC"]["risk_score"] == 10 + 5
    assert report["totals"]["total_open"] == 3
    assert report["totals"]["wow_delta"] is None
    assert report["previous_run_at"] is None


def test_build_report_computes_wow_delta_against_previous_snapshot():
    previous_findings = [make_finding("A-1", project="APPSEC", severity=Severity.CRITICAL)]
    previous_snapshot = Snapshot(run_at=NOW - timedelta(days=7), findings=previous_findings)

    current_findings = [
        make_finding("A-1", project="APPSEC", severity=Severity.CRITICAL),
        make_finding("A-2", project="APPSEC", severity=Severity.CRITICAL),
    ]
    report = build_report(current_findings, previous_snapshot=previous_snapshot, as_of=NOW)

    assert report["totals"]["wow_delta"]["Critical"] == 1
    assert report["projects"]["APPSEC"]["wow_delta"]["Critical"] == 1
