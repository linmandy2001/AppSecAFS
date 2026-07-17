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

---

# O&I Deck Automation (`deck_automation`)

Replaces the manual Monday/Wednesday screenshot-into-PPTX process. Reads
`jira_metrics`' metrics report and snapshot history directly (no
re-parsing of Jira data) and populates a pre-built `.pptx` template with
native, editable python-pptx chart objects — a clustered bar chart for
findings by severity, a line chart for the week-over-week trend, and a
table for aging/SLA-breaching findings.

## Layout

```
deck_automation/
  build_template.py   Builds/rebuilds template.pptx -- run once, or whenever branding changes
  template.pptx        The committed template: placeholder charts/table/text, named shapes
  trend.py              Reads jira_metrics' snapshot DB, re-derives a WoW trend series
  populate_deck.py      Core: report + trend -> filled-in copy of the template
  narrative.py           Phase 2 (optional): Claude-generated narrative bullets, metrics-grounded
  __main__.py            CLI: python -m deck_automation
  output/                Generated decks (gitignored) -- drop these into SharePoint/Teams manually
```

**Why a template instead of building slides from scratch:** `populate_deck.py` never
creates a slide. It opens `template.pptx`, looks up shapes by name
(`severity_chart`, `trend_chart`, `aging_table`, ...), and swaps in real data via
`Chart.replace_data()` and direct text-run edits. Whatever layout/branding gets
approved once in the template is exactly what every week's deck looks like.

## Setup

```bash
pip install -r requirements.txt   # includes python-pptx
```

## Running

Once Project 1 has produced a report (`python -m jira_metrics` or `--dry-run`):

```bash
python -m deck_automation
```

Defaults: reads `jira_metrics/data/reports/latest.json` and
`jira_metrics/data/snapshots.db`, writes
`deck_automation/output/OI_Deck_<date>.pptx`. Useful flags:

- `--report`, `--db-path`, `--template`, `--output` — override any path.
- `--trend-weeks N` — how many stored snapshots to plot on the trend chart (default 8).
- `--aging-rows N` — how many aging findings the table shows before truncating (default 10).

## Rebuilding the template

If the deck's branding or layout changes, edit `build_template.py` and regenerate:

```bash
python -m deck_automation.build_template   # overwrites deck_automation/template.pptx
```

Commit the regenerated `template.pptx` — it's a binary build artifact but it's the
one that's meant to be hand-approved once and reused, so it's checked in rather
than generated fresh on every run.

## Phase 2: narrative bullets (optional, toggleable)

```bash
pip install -r requirements-narrative.txt   # adds the anthropic package
export ANTHROPIC_API_KEY=...
python -m deck_automation --narrative
```

Each chart's narrative box gets a 2-3 sentence bullet from the Claude API. The
prompt passes **only** the exact metrics dict for that chart (see
`narrative.severity_metrics` / `trend_metrics` / `aging_metrics`) with a system
prompt that forbids citing any number not present in it — this is meant to
prevent hallucinated figures in a deck that goes to leadership. If the API key
or the `anthropic` package is missing, or any individual call fails, generation
is skipped for that chart and the deck still builds — narrative is always
additive, never blocking.

## Delivery

Currently manual: copy the generated `.pptx` from `deck_automation/output/` into
the SharePoint/Teams-synced O&I deck folder. Automating that drop is a
reasonable next step once the chart automation itself has proven out — the CLI
already prints the full output path to make scripting that hand-off
straightforward.

## Tests

```bash
pytest
```

`tests/test_deck_automation.py` covers the trend-series derivation, chart-data
construction (including the single-vs-two-series case when there's no prior
snapshot yet), an end-to-end template-populate-reopen-and-assert round trip, and
the narrative layer's grounding contract (no live API calls in tests).
