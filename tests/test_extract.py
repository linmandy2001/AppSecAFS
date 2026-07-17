import json
from pathlib import Path

from jira_metrics.config import Config
from jira_metrics.extract import build_jql, normalize_issue
from jira_metrics.models import Severity

FIXTURE_PATH = Path(__file__).parent.parent / "jira_metrics" / "fixtures" / "sample_search_response.json"


def load_fixture_issues():
    with open(FIXTURE_PATH) as f:
        return json.load(f)["issues"]


def test_build_jql_includes_projects_and_labels():
    config = Config(project_keys=["APPSEC", "PLATFORM"], tool_labels=["security-finding"])
    jql = build_jql(config)
    assert 'project in ("APPSEC", "PLATFORM")' in jql
    assert 'labels in ("security-finding")' in jql
    assert jql.endswith("ORDER BY created ASC")


def test_build_jql_without_labels():
    config = Config(project_keys=["APPSEC"])
    jql = build_jql(config)
    assert "labels" not in jql


def test_normalize_issue_maps_severity_status_and_labels():
    config = Config(project_keys=["APPSEC"], jira_base_url="https://example.atlassian.net")
    raw = load_fixture_issues()[0]  # APPSEC-101, Critical, open, repo/tool labels

    finding = normalize_issue(raw, config)

    assert finding.key == "APPSEC-101"
    assert finding.project == "APPSEC"
    assert finding.severity == Severity.CRITICAL
    assert finding.is_open is True
    assert finding.repo == "checkout-service"
    assert finding.source_tool == "semgrep"
    assert finding.url == "https://example.atlassian.net/browse/APPSEC-101"
    assert finding.created_at is not None


def test_normalize_issue_marks_done_status_category_as_closed():
    config = Config(project_keys=["APPSEC"])
    raw = next(i for i in load_fixture_issues() if i["key"] == "APPSEC-105")

    finding = normalize_issue(raw, config)

    assert finding.is_open is False
    assert finding.resolved_at is not None


def test_normalize_issue_maps_assignee_name_and_email():
    config = Config(project_keys=["APPSEC"])
    raw = load_fixture_issues()[0]  # APPSEC-101, assigned to Priya Nair

    finding = normalize_issue(raw, config)

    assert finding.assignee_name == "Priya Nair"
    assert finding.assignee_email == "priya.nair@example.com"


def test_normalize_issue_handles_unassigned_ticket():
    config = Config(project_keys=["APPSEC"])
    raw = {
        "key": "APPSEC-998",
        "fields": {
            "summary": "unassigned finding",
            "status": {"name": "Open", "statusCategory": {"key": "new"}},
            "priority": {"name": "Low"},
            "labels": [],
            "issuetype": {"name": "Vulnerability"},
            "project": {"key": "APPSEC"},
            "created": "2026-07-01T09:15:00.000+0000",
            "assignee": None,
        },
    }
    finding = normalize_issue(raw, config)
    assert finding.assignee_name is None
    assert finding.assignee_email is None


def test_normalize_issue_uses_custom_severity_field_when_configured():
    config = Config(project_keys=["APPSEC"], severity_field_id="customfield_10099")
    raw = {
        "key": "APPSEC-999",
        "fields": {
            "summary": "custom field severity",
            "status": {"name": "Open", "statusCategory": {"key": "new"}},
            "labels": [],
            "issuetype": {"name": "Vulnerability"},
            "project": {"key": "APPSEC"},
            "created": "2026-07-01T09:15:00.000+0000",
            "customfield_10099": {"value": "High"},
        },
    }
    finding = normalize_issue(raw, config)
    assert finding.severity == Severity.HIGH
