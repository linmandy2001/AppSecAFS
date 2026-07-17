"""Fill the O&I deck template with data from Project 1's metrics report.

Never rebuilds slides -- opens template.pptx, finds the placeholder chart /
table / text shapes by name (set in build_template.py), and swaps in real
data via Chart.replace_data() and direct run-text edits. This keeps every
run's output visually identical to whatever template got approved once.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.text.text import TextFrame

from deck_automation.build_template import AGING_COLUMNS, AGING_DATA_ROWS, SEVERITIES


def load_report(path: str | Path) -> dict:
    with open(path) as f:
        return json.load(f)


def _index_shapes_by_name(prs: Presentation) -> dict[str, object]:
    shapes = {}
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.name:
                shapes[shape.name] = shape
    return shapes


def _set_run_text(text_frame: TextFrame, text: str) -> None:
    """Write `text` into the frame's first run, preserving whatever font
    formatting that run already has (unlike text_frame.text = ..., which
    collapses the paragraph to a fresh, unstyled run)."""
    para = text_frame.paragraphs[0]
    if para.runs:
        para.runs[0].text = text
        for extra in para.runs[1:]:
            extra.text = ""
    else:
        para.text = text
    for para in text_frame.paragraphs[1:]:
        para.text = ""


def previous_counts_from_totals(totals: dict) -> Optional[dict]:
    """Reconstruct last week's per-severity counts from this week's counts
    minus the WoW delta -- avoids needing a second report on disk."""
    delta = totals.get("wow_delta")
    if delta is None:
        return None
    current = totals["open_counts"]
    return {s: current.get(s, 0) - delta.get(s, 0) for s in current}


def build_severity_chart_data(totals: dict) -> CategoryChartData:
    chart_data = CategoryChartData()
    chart_data.categories = SEVERITIES
    chart_data.add_series("This Week", [totals["open_counts"].get(s, 0) for s in SEVERITIES])
    previous = previous_counts_from_totals(totals)
    if previous is not None:
        chart_data.add_series("Last Week", [previous.get(s, 0) for s in SEVERITIES])
    return chart_data


def build_trend_chart_data(trend_series: list[tuple[datetime, dict]]) -> CategoryChartData:
    chart_data = CategoryChartData()
    chart_data.categories = [f"{run_at.month}/{run_at.day}" for run_at, _ in trend_series]
    for severity in SEVERITIES:
        chart_data.add_series(severity, [counts.get(severity, 0) for _, counts in trend_series])
    return chart_data


def populate_severity_chart(shape, totals: dict) -> None:
    shape.chart.replace_data(build_severity_chart_data(totals))


def populate_trend_chart(shape, trend_series: list[tuple[datetime, dict]]) -> None:
    if not trend_series:
        return
    shape.chart.replace_data(build_trend_chart_data(trend_series))


def populate_aging_table(
    shape, aging: list[dict], max_rows: int = AGING_DATA_ROWS
) -> tuple[list[dict], int]:
    table = shape.table
    data_rows = len(table.rows) - 1
    shown = aging[:max_rows]
    for r in range(data_rows):
        if r < len(shown):
            item = shown[r]
            values = [
                item["key"],
                item["project"],
                item["severity"],
                str(item["days_open"]),
                str(item["sla_threshold_days"]),
                f"+{item['over_by_days']}d",
            ]
        else:
            values = [""] * len(AGING_COLUMNS)
        for c, value in enumerate(values):
            _set_run_text(table.cell(r + 1, c).text_frame, value)
    return shown, len(aging)


def populate_deck(
    template_path: str | Path,
    report: dict,
    trend_series: list[tuple[datetime, dict]],
    output_path: str | Path,
    narratives: Optional[dict[str, str]] = None,
    aging_max_rows: int = AGING_DATA_ROWS,
) -> Path:
    narratives = narratives or {}
    prs = Presentation(str(template_path))
    shapes = _index_shapes_by_name(prs)

    run_at = datetime.fromisoformat(report["run_at"])
    _set_run_text(shapes["deck_subtitle"].text_frame, f"Week of {run_at.strftime('%B %d, %Y')}")

    totals = report["totals"]
    populate_severity_chart(shapes["severity_chart"], totals)
    populate_trend_chart(shapes["trend_chart"], trend_series)
    shown, total_aging = populate_aging_table(
        shapes["aging_table"], totals["aging"], aging_max_rows
    )

    footnote = shapes.get("aging_footnote")
    if footnote is not None:
        remaining = total_aging - len(shown)
        note = f"+{remaining} additional aging finding(s) not shown." if remaining > 0 else ""
        _set_run_text(footnote.text_frame, note)

    for key, box_name in (
        ("severity", "severity_narrative"),
        ("trend", "trend_narrative"),
        ("aging", "aging_narrative"),
    ):
        box = shapes.get(box_name)
        if box is not None:
            _set_run_text(box.text_frame, narratives.get(key, ""))

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_path))
    return output_path
