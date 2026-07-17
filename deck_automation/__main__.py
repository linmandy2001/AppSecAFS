"""CLI entrypoint: Project 1's metrics report + snapshot history -> a
populated O&I deck .pptx.

Usage:
    python -m deck_automation                    # uses jira_metrics' latest.json / snapshots.db
    python -m deck_automation --narrative         # + Phase 2 Claude narrative bullets
    python -m deck_automation --report path/to/report.json --output out.pptx
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

from deck_automation import narrative, trend
from deck_automation.build_template import TEMPLATE_PATH
from deck_automation.populate_deck import load_report, populate_deck
from jira_metrics import store

DEFAULT_REPORT = Path("jira_metrics/data/reports/latest.json")
DEFAULT_DB = Path("jira_metrics/data/snapshots.db")
DEFAULT_OUTPUT_DIR = Path("deck_automation/output")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Populate the O&I deck template from Project 1's Jira metrics report"
    )
    parser.add_argument(
        "--report", default=str(DEFAULT_REPORT),
        help="Path to Project 1's report JSON (default: jira_metrics' latest.json)",
    )
    parser.add_argument(
        "--db-path", default=str(DEFAULT_DB),
        help="Path to the snapshots SQLite DB, used for the WoW trend chart",
    )
    parser.add_argument(
        "--template", default=str(TEMPLATE_PATH),
        help="Path to the deck template (default: deck_automation/template.pptx)",
    )
    parser.add_argument(
        "--output", default=None,
        help="Output .pptx path (default: deck_automation/output/OI_Deck_<date>.pptx)",
    )
    parser.add_argument(
        "--trend-weeks", type=int, default=8,
        help="Max snapshots to plot on the WoW trend chart (default: 8)",
    )
    parser.add_argument(
        "--aging-rows", type=int, default=10,
        help="Max rows shown on the aging/SLA table (default: 10)",
    )
    parser.add_argument(
        "--narrative", action="store_true",
        help="Phase 2: generate narrative bullets via the Claude API (requires ANTHROPIC_API_KEY)",
    )
    parser.add_argument("--narrative-model", default=narrative.DEFAULT_MODEL)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    report_path = Path(args.report)
    if not report_path.exists():
        print(
            f"Report not found: {report_path}\n"
            "Run `python -m jira_metrics` (Project 1) first to generate one, "
            "or pass --report explicitly.",
            file=sys.stderr,
        )
        return 1
    report = load_report(report_path)

    trend_series: list[tuple[datetime, dict]] = []
    db_path = Path(args.db_path)
    if db_path.exists():
        conn = store.init_db(str(db_path))
        trend_series = trend.build_trend_series(conn, limit=args.trend_weeks)
    else:
        print(f"No snapshot DB found at {db_path} -- trend chart will be empty.", file=sys.stderr)

    narratives: dict[str, str] = {}
    if args.narrative:
        narratives = narrative.generate_all_narratives(
            report, trend_series, model=args.narrative_model
        )
        if not narratives:
            print(
                "Narrative generation skipped (no ANTHROPIC_API_KEY, missing "
                "`anthropic` package, or all calls failed) -- deck still built.",
                file=sys.stderr,
            )

    if args.output:
        output_path = Path(args.output)
    else:
        run_at = datetime.fromisoformat(report["run_at"])
        output_path = DEFAULT_OUTPUT_DIR / f"OI_Deck_{run_at.strftime('%Y%m%d')}.pptx"

    result_path = populate_deck(
        template_path=args.template,
        report=report,
        trend_series=trend_series,
        output_path=output_path,
        narratives=narratives,
        aging_max_rows=args.aging_rows,
    )
    print(f"Wrote deck: {result_path}")
    print("Drop this file into the SharePoint/Teams O&I deck folder to publish.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
