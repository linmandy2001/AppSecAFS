"""CLI entrypoint for the AppSec ticket triage pinger.

Usage:
    # Ping stale ticket owners (dry-run: prints cards instead of posting)
    python -m ticket_pinger send --dry-run
    python -m ticket_pinger send --project APPSEC --project PLATFORM

    # Compile responses into one summary before O&I
    python -m ticket_pinger aggregate --dry-run
    python -m ticket_pinger aggregate --batch-id 20260717T090000Z
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path

from jira_metrics import extract as jira_extract
from jira_metrics import transform as jira_transform
from jira_metrics.config import Config as JiraConfig
from jira_metrics.config import ConfigError as JiraConfigError
from jira_metrics.models import utcnow

from ticket_pinger import store
from ticket_pinger.aggregate import build_summary, format_summary_text
from ticket_pinger.cards import build_summary_card, build_ticket_card, wrap_for_incoming_webhook
from ticket_pinger.config import Config as PingerConfig
from ticket_pinger.config import ConfigError as PingerConfigError
from ticket_pinger.teams_client import TeamsWebhookClient

JIRA_FIXTURE_PATH = (
    Path(__file__).parent.parent / "jira_metrics" / "fixtures" / "sample_search_response.json"
)


def load_fixture_findings(jira_config: JiraConfig):
    with open(JIRA_FIXTURE_PATH) as f:
        payload = json.load(f)
    return [jira_extract.normalize_issue(issue, jira_config) for issue in payload["issues"]]


def cmd_send(args: argparse.Namespace) -> int:
    jira_config = JiraConfig.from_env()
    if args.projects:
        jira_config.project_keys = args.projects
    if args.dry_run and not jira_config.project_keys:
        jira_config.project_keys = ["APPSEC", "PLATFORM"]
    if args.stale_days is not None:
        jira_config.stale_days = args.stale_days

    pinger_config = PingerConfig.from_env()
    if args.db_path:
        pinger_config.db_path = args.db_path

    try:
        jira_config.validate(require_auth=not args.dry_run)
        pinger_config.validate(require_webhook=not args.dry_run)
    except (JiraConfigError, PingerConfigError) as e:
        print(f"Config error: {e}", file=sys.stderr)
        return 1

    if args.dry_run:
        findings = load_fixture_findings(jira_config)
    else:
        client = jira_extract.JiraClient(
            jira_config.jira_base_url, jira_config.jira_email, jira_config.jira_api_token
        )
        findings = jira_extract.fetch_findings(client, jira_config)

    run_at = utcnow()
    stale = jira_transform.stale_findings(findings, jira_config.stale_days, as_of=run_at)
    batch_id = run_at.strftime("%Y%m%dT%H%M%SZ")

    if not stale:
        print(f"No stale tickets found (threshold: {jira_config.stale_days} days idle). Nothing to send.")
        return 0

    conn = store.init_db(pinger_config.db_path)
    teams_client = None
    if not args.dry_run:
        teams_client = TeamsWebhookClient(pinger_config.teams_webhook_url)

    print(f"Batch {batch_id}: {len(stale)} stale ticket(s) (threshold: {jira_config.stale_days}d idle)")
    for item in stale:
        ping_id = f"{batch_id}-{uuid.uuid4().hex[:8]}"
        card = build_ticket_card(
            ping_id=ping_id,
            ticket_key=item["key"],
            summary=item["summary"],
            severity=item["severity"],
            project=item["project"],
            days_since_update=item["days_since_update"],
            url=item["url"],
            assignee_name=item["assignee_name"],
            response_base_url=pinger_config.response_base_url,
            signing_secret=pinger_config.signing_secret,
        )
        envelope = wrap_for_incoming_webhook(card)

        if args.dry_run:
            print(f"\n[DRY RUN] Would post card for {item['key']} ({item['assignee_name'] or 'unassigned'}):")
            print(json.dumps(envelope, indent=2))
        else:
            teams_client.post(envelope)
            print(f"  Sent ping for {item['key']} -> {item['assignee_name'] or 'unassigned'}")

        store.record_ping(
            conn,
            store.Ping(
                ping_id=ping_id,
                batch_id=batch_id,
                ticket_key=item["key"],
                project=item["project"],
                severity=item["severity"],
                summary=item["summary"],
                assignee_name=item["assignee_name"],
                assignee_email=item["assignee_email"],
                days_since_update=item["days_since_update"],
                url=item["url"],
                sent_at=run_at,
            ),
        )

    print(f"\nRecorded {len(stale)} ping(s) under batch {batch_id} in {pinger_config.db_path}")
    print(f"Run `python -m ticket_pinger aggregate --batch-id {batch_id}` once responses come in.")
    return 0


def cmd_aggregate(args: argparse.Namespace) -> int:
    pinger_config = PingerConfig.from_env()
    if args.db_path:
        pinger_config.db_path = args.db_path

    try:
        pinger_config.validate(require_webhook=not args.dry_run)
    except PingerConfigError as e:
        print(f"Config error: {e}", file=sys.stderr)
        return 1

    conn = store.init_db(pinger_config.db_path)

    batch_id = args.batch_id
    if not batch_id:
        batches = store.list_batches(conn)
        if not batches:
            print("No batches found -- run `python -m ticket_pinger send` first.", file=sys.stderr)
            return 1
        batch_id = batches[0]

    pings = store.list_pings_for_batch(conn, batch_id)
    if not pings:
        print(f"No pings found for batch {batch_id}.", file=sys.stderr)
        return 1

    responses = store.latest_responses_for_batch(conn, batch_id)
    summary = build_summary(pings, responses)
    lines = format_summary_text(summary, batch_id)

    print("\n".join(lines))

    card = build_summary_card(f"AppSec ticket triage summary -- {batch_id}", lines)
    envelope = wrap_for_incoming_webhook(card)

    if args.dry_run:
        print("\n[DRY RUN] Would post summary card:")
        print(json.dumps(envelope, indent=2))
    else:
        TeamsWebhookClient(pinger_config.teams_webhook_url).post(envelope)
        print("\nPosted summary to Teams channel.")

    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="AppSec ticket triage pinger")
    sub = parser.add_subparsers(dest="command", required=True)

    send = sub.add_parser("send", help="Ping owners of stale/aging tickets")
    send.add_argument("--project", action="append", dest="projects", help="Jira project key (repeatable)")
    send.add_argument("--stale-days", type=int, help="Override JIRA_STALE_DAYS")
    send.add_argument("--db-path", help="Override the ticket_pinger SQLite DB path")
    send.add_argument(
        "--dry-run", action="store_true", help="Use bundled sample findings, print cards instead of posting"
    )
    send.set_defaults(func=cmd_send)

    aggregate = sub.add_parser("aggregate", help="Compile responses into one summary")
    aggregate.add_argument("--batch-id", help="Batch to summarize (defaults to the most recent)")
    aggregate.add_argument("--db-path", help="Override the ticket_pinger SQLite DB path")
    aggregate.add_argument(
        "--dry-run", action="store_true", help="Print the summary card instead of posting to Teams"
    )
    aggregate.set_defaults(func=cmd_aggregate)

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
