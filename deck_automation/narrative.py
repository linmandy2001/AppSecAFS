"""Phase 2 (optional): short narrative bullets per chart, generated via the
Claude API. Strictly grounded in the metrics dict -- prompts pass only the
exact numbers being charted, and the system prompt forbids citing anything
else, so there's nothing left for the model to hallucinate from.

Toggle with --narrative on the CLI. Requires ANTHROPIC_API_KEY and the
`anthropic` package (see requirements-narrative.txt); if either is missing,
generation is skipped and the deck still renders with empty narrative boxes
-- this step is always additive, never blocking.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from typing import Optional

DEFAULT_MODEL = os.environ.get("DECK_NARRATIVE_MODEL", "claude-sonnet-5")

SYSTEM_PROMPT = (
    "You write 2-3 sentence narrative bullets for a weekly AppSec findings "
    "deck aimed at engineering leadership. Use only the numbers given in the "
    "JSON metrics below -- never invent, estimate, or restate a number "
    "differently than given. If a metric isn't present, don't mention it. "
    "Be direct and specific (name the severity or project driving a change), "
    "no hedging language, no generic filler."
)


def _grounded_prompt(label: str, metrics: dict) -> str:
    return (
        f"Metrics for the '{label}' chart (JSON, the only numbers you may cite):\n"
        f"{json.dumps(metrics, indent=2)}\n\n"
        "Write the 2-3 sentence narrative for this chart."
    )


def severity_metrics(totals: dict) -> dict:
    return {
        "open_counts": totals["open_counts"],
        "wow_delta": totals.get("wow_delta"),
        "risk_score": totals["risk_score"],
    }


def trend_metrics(trend_series: list[tuple[datetime, dict]]) -> dict:
    return {
        "weeks": [
            {"run_at": run_at.isoformat(), "counts": counts} for run_at, counts in trend_series
        ]
    }


def aging_metrics(totals: dict) -> dict:
    aging = totals.get("aging", [])
    return {"total_aging": len(aging), "top_aging": aging[:5]}


def generate_narrative(client, label: str, metrics: dict, model: str = DEFAULT_MODEL) -> str:
    response = client.messages.create(
        model=model,
        max_tokens=200,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": _grounded_prompt(label, metrics)}],
    )
    return "".join(block.text for block in response.content if block.type == "text").strip()


def generate_all_narratives(
    report: dict,
    trend_series: list[tuple[datetime, dict]],
    api_key: Optional[str] = None,
    model: str = DEFAULT_MODEL,
) -> dict[str, str]:
    """{} if narrative generation can't run at all (no key, no package) --
    the deck still builds fine without it. Per-chart failures are skipped
    individually rather than aborting the whole set."""
    api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return {}
    try:
        import anthropic
    except ImportError:
        print(
            "anthropic package not installed -- `pip install -r "
            "requirements-narrative.txt` to enable --narrative.",
            file=sys.stderr,
        )
        return {}

    client = anthropic.Anthropic(api_key=api_key)
    totals = report["totals"]
    narratives: dict[str, str] = {}
    for label, key, metrics in (
        ("Findings by Severity", "severity", severity_metrics(totals)),
        ("Week-over-Week Trend", "trend", trend_metrics(trend_series)),
        ("Aging Findings (Over SLA)", "aging", aging_metrics(totals)),
    ):
        try:
            narratives[key] = generate_narrative(client, label, metrics, model=model)
        except Exception as e:
            print(f"Narrative generation failed for '{label}': {e}", file=sys.stderr)
    return narratives
