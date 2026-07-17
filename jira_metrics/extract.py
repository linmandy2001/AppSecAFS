"""Extraction layer: pull SCA/SAST/DAST findings out of Jira as issues.

Uses the Jira Cloud REST API v3 `/rest/api/3/search` endpoint with a JQL
query, paginating via startAt/maxResults.
"""
from __future__ import annotations

import time
from typing import Iterable, Iterator, Optional

import requests

from jira_metrics.config import Config
from jira_metrics.models import Finding, Severity, parse_jira_datetime

SEARCH_ENDPOINT = "/rest/api/3/search"

# Fields we actually need -- keep this narrow, Jira issue payloads are huge.
DEFAULT_FIELDS = [
    "summary",
    "status",
    "priority",
    "labels",
    "issuetype",
    "project",
    "created",
    "updated",
    "resolutiondate",
    "assignee",
]


class JiraApiError(RuntimeError):
    pass


class JiraClient:
    def __init__(
        self,
        base_url: str,
        email: str,
        api_token: str,
        session: Optional[requests.Session] = None,
        timeout: int = 30,
        max_retries: int = 3,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self.session = session or requests.Session()
        self.session.auth = (email, api_token)
        self.session.headers.update({"Accept": "application/json"})

    def search(
        self, jql: str, fields: Iterable[str], page_size: int = 100
    ) -> Iterator[dict]:
        """Yield raw Jira issue dicts matching `jql`, paginating as needed."""
        start_at = 0
        while True:
            payload = self._search_page(jql, fields, start_at, page_size)
            issues = payload.get("issues", [])
            yield from issues

            start_at += len(issues)
            total = payload.get("total", 0)
            if not issues or start_at >= total:
                break

    def _search_page(
        self, jql: str, fields: Iterable[str], start_at: int, page_size: int
    ) -> dict:
        url = f"{self.base_url}{SEARCH_ENDPOINT}"
        params = {
            "jql": jql,
            "startAt": start_at,
            "maxResults": page_size,
            "fields": ",".join(fields),
        }
        last_error: Optional[Exception] = None
        for attempt in range(self.max_retries):
            resp = self.session.get(url, params=params, timeout=self.timeout)
            if resp.status_code == 429 or resp.status_code >= 500:
                last_error = JiraApiError(
                    f"Jira search failed with {resp.status_code}: {resp.text[:200]}"
                )
                retry_after = float(resp.headers.get("Retry-After", 2 ** attempt))
                time.sleep(retry_after)
                continue
            if not resp.ok:
                raise JiraApiError(
                    f"Jira search failed with {resp.status_code}: {resp.text[:500]}"
                )
            return resp.json()
        raise last_error or JiraApiError("Jira search failed after retries")


def build_jql(config: Config) -> str:
    """Build the JQL used to pull findings for the configured projects.

    Adjust this to match your instance's actual sync pipeline -- e.g. add an
    `issuetype in (...)` clause if findings use a dedicated issue type, or
    swap the labels clause for a custom field equality check.
    """
    clauses = []

    projects = ", ".join(f'"{p}"' for p in config.project_keys)
    clauses.append(f"project in ({projects})")

    if config.tool_labels:
        labels = ", ".join(f'"{label}"' for label in config.tool_labels)
        clauses.append(f"labels in ({labels})")

    return " AND ".join(clauses) + " ORDER BY created ASC"


def _extract_label_value(labels: list[str], prefix: str) -> Optional[str]:
    for label in labels:
        if label.startswith(prefix):
            return label[len(prefix):]
    return None


def normalize_issue(raw: dict, config: Config) -> Finding:
    """Convert a raw Jira issue payload into a Finding."""
    fields = raw.get("fields", {})
    labels = fields.get("labels", []) or []

    if config.severity_field_id:
        severity_raw = fields.get(config.severity_field_id)
        if isinstance(severity_raw, dict):
            severity_raw = severity_raw.get("value") or severity_raw.get("name")
    else:
        priority = fields.get("priority") or {}
        severity_raw = priority.get("name")
    severity = Severity.from_str(severity_raw)

    status_obj = fields.get("status") or {}
    status_name = status_obj.get("name", "")
    status_category = (status_obj.get("statusCategory") or {}).get("key", "")
    is_open = status_category != "done"

    issuetype = (fields.get("issuetype") or {}).get("name", "")
    project_key = (fields.get("project") or {}).get("key", raw.get("key", "").split("-")[0])

    repo = _extract_label_value(labels, config.repo_label_prefix)
    source_tool = _extract_label_value(labels, config.tool_label_prefix)

    assignee = fields.get("assignee") or {}

    return Finding(
        key=raw.get("key", ""),
        project=project_key,
        summary=fields.get("summary", "") or "",
        severity=severity,
        status=status_name,
        is_open=is_open,
        labels=labels,
        issue_type=issuetype,
        repo=repo,
        source_tool=source_tool,
        created_at=parse_jira_datetime(fields.get("created")),
        updated_at=parse_jira_datetime(fields.get("updated")),
        resolved_at=parse_jira_datetime(fields.get("resolutiondate")),
        url=f"{config.jira_base_url}/browse/{raw.get('key', '')}" if config.jira_base_url else "",
        assignee_name=assignee.get("displayName"),
        assignee_email=assignee.get("emailAddress"),
    )


def fetch_findings(client: JiraClient, config: Config) -> list[Finding]:
    jql = build_jql(config)
    fields = list(DEFAULT_FIELDS)
    if config.severity_field_id:
        fields.append(config.severity_field_id)

    findings = []
    for raw_issue in client.search(jql, fields, page_size=config.page_size):
        findings.append(normalize_issue(raw_issue, config))
    return findings
