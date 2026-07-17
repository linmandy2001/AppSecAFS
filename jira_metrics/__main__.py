"""CLI entrypoint: extract findings from Jira -> compute metrics -> store a
snapshot -> print a summary to stdout for manual verification.

Usage:
    python -m jira_metrics --dry-run                 # no Jira access needed
    python -m jira_metrics --project APPSEC --project PLATFORM
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from jira_metrics import extract, store, transform
from jira_metrics.config import Config, ConfigError
from jira_metrics.models import Finding, Severity, Snapshot, utcnow

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_search_response.json"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Jira AppSec metrics pipeline")
    parser.add_argument(
        "--project",
        action="append",
        dest="projects",
        help="Jira project key to pull findings from (repeatable). Overrides JIRA_PROJECT_KEYS.",
    )
    parser.add_argument("--db-path", help="Override the SQLite snapshot DB path")
    parser.add_argument("--snapshot-dir", help="Override the JSON snapshot output dir")
    parser.add_argument("--report-dir", help="Override the metrics report output dir")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Use bundled sample findings instead of calling Jira (no credentials required)",
    )
    parser.add_argument(
        "--print-json", action="store_true", help="Also print the full report JSON to stdout"
    )
    return parser.parse_args(argv)


def build_config(args: argparse.Namespace) -> Config:
    config = Config.from_env()
    if args.projects:
        config.project_keys = args.projects
    if args.db_path:
        config.db_path = args.db_path
    if args.snapshot_dir:
        config.json_snapshot_dir = args.snapshot_dir
    if args.report_dir:
        config.report_dir = args.report_dir
    if args.dry_run and not config.project_keys:
        # Matches the projects used in the bundled fixture.
        config.project_keys = ["APPSEC", "PLATFORM"]
    return config


def load_fixture_findings(config: Config) -> list[Finding]:
    with open(FIXTURE_PATH) as f:
        payload = json.load(f)
    return [extract.normalize_issue(issue, config) for issue in payload["issues"]]


def _format_delta(value: int | None) -> str:
    if value is None:
        return "n/a"
    return f"+{value}" if value > 0 else str(value)


def print_summary(report: dict, dry_run: bool = False) -> None:
    severities = [s.value for s in Severity if s != Severity.INFO]

    print(f"Jira AppSec Metrics — run at {report['run_at']}")
    if dry_run:
        print("[DRY RUN: using bundled sample data, nothing was sent to Jira]")
    if report["previous_run_at"]:
        print(f"Compared against previous snapshot at {report['previous_run_at']}")
    else:
        print("No previous snapshot found yet -- WoW deltas will appear starting next run.")
    print()

    header = f"{'Project':<14}" + "".join(f"{s:>10}" for s in severities) + f"{'Risk':>8}{'Aging':>8}"
    print(header)
    print("-" * len(header))
    for project, data in report["projects"].items():
        counts = data["open_counts"]
        row = f"{project:<14}" + "".join(f"{counts.get(s, 0):>10}" for s in severities)
        row += f"{data['risk_score']:>8}{len(data['aging']):>8}"
        print(row)
        deltas = data["wow_delta"]
        if deltas:
            delta_row = "  WoW Δ:      " + "  ".join(
                f"{s}:{_format_delta(deltas.get(s))}" for s in severities
            )
            print(delta_row)
    print("-" * len(header))

    totals = report["totals"]
    row = f"{'TOTAL':<14}" + "".join(f"{totals['open_counts'].get(s, 0):>10}" for s in severities)
    row += f"{totals['risk_score']:>8}{len(totals['aging']):>8}"
    print(row)
    print()

    if totals["aging"]:
        print("Top aging findings (over SLA):")
        for item in totals["aging"][:5]:
            print(
                f"  {item['key']:<14} [{item['severity']:<8}] {item['project']:<10} "
                f"{item['days_open']}d open (SLA {item['sla_threshold_days']}d, "
                f"+{item['over_by_days']}d over)"
            )


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    config = build_config(args)

    try:
        config.validate(require_auth=not args.dry_run)
    except ConfigError as e:
        print(f"Config error: {e}", file=sys.stderr)
        return 1

    if args.dry_run:
        findings = load_fixture_findings(config)
    else:
        client = extract.JiraClient(config.jira_base_url, config.jira_email, config.jira_api_token)
        findings = extract.fetch_findings(client, config)

    run_at = utcnow()
    snapshot = Snapshot(run_at=run_at, findings=findings)

    conn = store.init_db(config.db_path)
    previous = store.get_previous_snapshot(conn, before=run_at)
    report = transform.build_report(
        findings, previous, config.sla_days, config.risk_weights, as_of=run_at
    )

    store.save_snapshot(conn, snapshot)
    snapshot_path = store.export_json_snapshot(snapshot, config.json_snapshot_dir)
    report_path = store.export_report(report, config.report_dir, run_at)

    print_summary(report, dry_run=args.dry_run)
    print(f"\nSnapshot: {snapshot_path}\nReport:   {report_path}")

    if args.print_json:
        print("\n" + json.dumps(report, indent=2))

    return 0


if __name__ == "__main__":
    sys.exit(main())
