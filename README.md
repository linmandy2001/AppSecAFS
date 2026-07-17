# Jira AppSec Dashboard Metrics (`jira_metrics`)

Pulls SCA/SAST/DAST findings (Snyk/Semgrep/RHACS, synced into Jira as
issues) via the Jira REST API v3, and computes trend-aware, risk-weighted
metrics: week-over-week severity deltas, SLA-aging findings, and a
severity-weighted risk score per project/repo. Snapshots are stored so each
run can diff against the previous one without re-querying Jira.

This is a shared module by design — Project 2 (deck automation) should
`import jira_metrics.transform` / `jira_metrics.models` directly rather than
re-implementing this logic.

## Layout

```
jira_metrics/
  models.py     Finding / Snapshot dataclasses, Severity enum, default weights & SLAs
  config.py     Env-driven configuration (auth, JQL scoping, field mapping, thresholds)
  extract.py    JiraClient (paginated /rest/api/3/search), JQL builder, issue normalization
  transform.py  Pure functions: severity counts, risk score, aging, WoW delta, build_report
  store.py      SQLite snapshot storage + JSON snapshot/report export
  __main__.py   CLI: extract -> transform -> store -> print summary
  fixtures/     Sample Jira search response used by --dry-run and tests
tests/          pytest unit tests for transform/store/extract (no live Jira needed)
```

## Setup

```bash
pip install -r requirements-dev.txt
cp .env.example .env   # fill in JIRA_BASE_URL / JIRA_EMAIL / JIRA_API_TOKEN / JIRA_PROJECT_KEYS
```

**Before wiring this up against a real Jira instance, confirm with your AFS
Jira admin:**
- Whether a service account + API token already exists for automation, or
  whether you need to request one.
- The actual Jira project key(s) your Snyk/Semgrep/RHACS findings sync into.
- Whether severity is tracked via the built-in `priority` field or a custom
  field (if custom, get its field id, e.g. `customfield_10042`, and set
  `JIRA_SEVERITY_FIELD_ID`).
- The label (or field) convention used to tag a finding's source repo and
  originating tool, if you want those broken out (`JIRA_REPO_LABEL_PREFIX`,
  `JIRA_TOOL_LABEL_PREFIX`; defaults are `repo:` / `tool:`).

`extract.build_jql()` is intentionally a small, editable function — adjust
it if findings need an `issuetype in (...)` clause or a custom-field
equality check instead of a labels filter.

## Running

Try it end-to-end with no Jira access, using bundled sample data:

```bash
python -m jira_metrics --dry-run
```

Run it twice in a row (dry-run writes to the same local SQLite DB) to see a
second run pick up the first as its WoW baseline.

Once credentials and project keys are confirmed, run for real:

```bash
python -m jira_metrics --project APPSEC --project PLATFORM
```

Useful flags:
- `--dry-run` — use `jira_metrics/fixtures/sample_search_response.json` instead of calling Jira.
- `--print-json` — also dump the full report JSON to stdout.
- `--db-path`, `--snapshot-dir`, `--report-dir` — override storage locations (defaults under `jira_metrics/data/`, gitignored).

Each run writes:
- A row in the SQLite snapshot DB (`jira_metrics/data/snapshots.db`) — the diff baseline for next run's WoW deltas.
- A timestamped + `latest.json` snapshot of raw findings (`jira_metrics/data/snapshots/`).
- A timestamped + `latest.json` metrics report (`jira_metrics/data/reports/`) — **this is what Project 2 should read.**

## Metrics

- **Risk score**: `sum(weight[severity] * open_count[severity])`, default weights `Critical=10, High=5, Medium=2, Low=1`.
- **Aging**: open findings past their severity's SLA threshold, default `Critical=15d, High=30d, Medium=60d, Low=90d` — tune in `models.DEFAULT_SLA_DAYS` or via `Config.sla_days`.
- **WoW delta**: per-severity open-count difference vs. the most recent prior snapshot; `null`/`n/a` until a second run exists.

## Tests

```bash
pytest
```

`transform.py` and `store.py` are pure/local and fully covered without
network access; `extract.py` tests exercise JQL building and issue
normalization against the bundled fixture.
