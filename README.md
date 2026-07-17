# AppSecAFS

Two modules:
- [`jira_metrics/`](#jira-appsec-dashboard-metrics-jira_metrics) -- trend-aware Jira findings metrics (Project 1/2).
- [`ticket_pinger/`](#appsec-ticket-triage-pinger-ticket_pinger) -- Teams bot that pings owners of stale/aging tickets and aggregates their responses (Project 3).

Both share `jira_metrics.extract` / `jira_metrics.transform` / `jira_metrics.models` as the single Jira extraction layer -- `ticket_pinger` imports these rather than re-implementing Jira access.

## Setup (both modules)

```bash
pip install -r requirements-dev.txt
cp .env.example .env   # fill in JIRA_* and, for ticket_pinger, TEAMS_*/TICKET_PINGER_*
```

## Tests

```bash
pytest
```

---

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
  transform.py  Pure functions: severity counts, risk score, aging, staleness, WoW delta, build_report
  store.py      SQLite snapshot storage + JSON snapshot/report export
  __main__.py   CLI: extract -> transform -> store -> print summary
  fixtures/     Sample Jira search response used by --dry-run and tests
tests/          pytest unit tests for transform/store/extract (no live Jira needed)
```

`Finding` also carries `assignee_name` / `assignee_email` (from the Jira
`assignee` field) -- unused by the metrics deck but is what `ticket_pinger`
uses to address the ticket owner in a ping.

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
- **Aging**: open findings past their severity's SLA threshold (clock starts at `created`), default `Critical=15d, High=30d, Medium=60d, Low=90d` — tune in `models.DEFAULT_SLA_DAYS` or via `Config.sla_days`.
- **Stale**: open findings with no Jira activity (clock is `updated`, not `created`) in `Config.stale_days` (default 14, `JIRA_STALE_DAYS`) — this is what feeds `ticket_pinger`, and is intentionally a separate threshold from the SLA-aging clock above.
- **WoW delta**: per-severity open-count difference vs. the most recent prior snapshot; `null`/`n/a` until a second run exists.

`transform.py` and `store.py` are pure/local and fully covered without
network access; `extract.py` tests exercise JQL building and issue
normalization against the bundled fixture.

---

# AppSec Ticket Triage Pinger (`ticket_pinger`)

Pings the owners of stale/aging AppSec tickets in a Teams channel with an
Adaptive Card ("Still in progress" / "Blocked" / "Done"), collects their
button clicks, and compiles the responses into one summary before O&I --
feeding Project 2's deck as a "ticket status" slide instead of you chasing
people in DMs.

## Access path: confirm with IT/Teams admin first

This ships as **Path A** from the project spec: a Teams **Incoming
Webhook** (no bot registration) posting Adaptive Cards whose buttons
`Action.Http` POST straight to a webhook endpoint you control. No Teams
admin/bot approval needed to stand this up — an Incoming Webhook is
configured per-channel by whoever owns that channel (Teams → channel → **⋯**
→ Workflows → "Post to a channel when a webhook request is received").

The tradeoff: Incoming Webhooks are channel-only and send-only, so this can
ping in the channel but can't DM an individual ticket owner. If per-owner
DMs turn out to matter, that's **Path B**: register an Azure Bot (Bot
Framework SDK), deploy it, and use the Graph API for DMs — but that needs
Teams admin/IT approval for the bot registration. Check what's actually
permissible given your access before assuming Path B; nothing here depends
on it.

## Layout

```
ticket_pinger/
  config.py        Env-driven config: Teams webhook URL, response endpoint, signing secret, DB path
  signing.py        HMAC(ping_id, secret) -- see "Response authentication" below
  cards.py          Adaptive Card templates: per-ticket ping + aggregate summary
  teams_client.py   Posts a card to the channel via the Incoming Webhook
  store.py          SQLite: one row per ping sent, one row per response received
  webhook_app.py    Flask response-collection endpoint (Action.Http POST target)
  aggregate.py      Pure functions: compile responses into counts + a summary message
  __main__.py       CLI: `send` (ping stale tickets) and `aggregate` (compile + post summary)
tests/               pytest unit tests for signing/cards/store/aggregate/webhook + one
                     send -> respond -> aggregate integration test (no live Teams/Jira needed)
```

Stale-ticket sourcing reuses `jira_metrics.extract` / `jira_metrics.transform.stale_findings`
directly — there's no separate Jira client here.

## Response authentication

An Incoming Webhook has no bot behind it, so there's no Teams-signed request
to verify when a button is clicked — the card's `Action.Http` action calls
your endpoint directly. Rather than embedding a shared secret in the card
JSON (which every recipient can see), each card is stamped with a per-ping
token: `HMAC-SHA256(ping_id, TICKET_PINGER_SIGNING_SECRET)`. The endpoint
recomputes the token from the ping id and compares — a valid token only
proves "this click came from a card we actually sent for this ping", it
never exposes the raw secret. `webhook_app.py` also rejects a response whose
`ticket_key` doesn't match the `ping_id` it was issued for.

## Setup

```bash
cp .env.example .env
# fill in TEAMS_INCOMING_WEBHOOK_URL, TICKET_PINGER_SIGNING_SECRET
# (generate one: python -c "import secrets; print(secrets.token_hex(32))")
# and TICKET_PINGER_RESPONSE_BASE_URL once the webhook_app is deployed/reachable
```

## Running

Try the full flow end-to-end with no Jira/Teams access, using the same
bundled fixture `jira_metrics` uses for its own dry-run:

```bash
python -m ticket_pinger send --dry-run       # prints the cards it would post, records pings locally
python -m ticket_pinger aggregate --dry-run  # prints the summary it would post
```

For real:

```bash
# 1. Start the response-collection endpoint somewhere reachable from Teams
#    (locally for testing: http://localhost:8000, tunneled with e.g. ngrok;
#    for real rollout, deploy as an Azure Function HTTP trigger or any small
#    WSGI host -- handle_response_payload() in webhook_app.py is the part
#    that actually needs porting, the Flask route around it is a thin shim).
python -m ticket_pinger.webhook_app

# 2. Ping owners of tickets stale past JIRA_STALE_DAYS
python -m ticket_pinger send --project APPSEC --project PLATFORM

# 3. Once responses land (or the day of O&I), compile and post the summary
python -m ticket_pinger aggregate
```

Useful flags:
- `send --dry-run` — use the bundled Jira fixture and print cards instead of posting to Teams.
- `send --stale-days N` — override `JIRA_STALE_DAYS` for one run.
- `aggregate --batch-id <id>` — summarize a specific batch instead of the most recent (`send` prints the batch id it created).
- `aggregate --dry-run` — print the summary card instead of posting it.
- `--db-path` on either command — override `TICKET_PINGER_DB_PATH`.

Each `send` run is one **batch** (`pings` table row per ticket, keyed by
`batch_id`); `aggregate` joins that batch against every response recorded
since, so it's safe to run `aggregate` more than once as responses trickle
in before O&I.

## Test end-to-end with a dummy ticket

Before pointing this at a real channel: run `send --dry-run`, copy one
card's `Action.Http` body out of the printed JSON, and POST it to a locally
running `webhook_app` to confirm a click is recorded and shows up in
`aggregate`:

```bash
python -m ticket_pinger.webhook_app &
curl -X POST http://localhost:8000/respond -H "Content-Type: application/json" \
  -d '{"ping_id": "...", "ticket_key": "...", "response": "blocked", "token": "..."}'
python -m ticket_pinger aggregate --dry-run
```

`tests/test_ticket_pinger_main.py` runs this same send → respond → aggregate
sequence as an automated test.
