import json
from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("pptx")

from pptx import Presentation

from deck_automation import narrative, trend
from deck_automation.build_template import (
    AGING_DATA_ROWS,
    SEVERITIES,
    TEMPLATE_PATH,
    build_template,
)
from deck_automation.populate_deck import (
    build_severity_chart_data,
    build_trend_chart_data,
    populate_aging_table,
    populate_deck,
    populate_severity_chart,
    previous_counts_from_totals,
)
from jira_metrics import store
from jira_metrics.models import Finding, Severity, Snapshot

NOW = datetime(2026, 7, 17, tzinfo=timezone.utc)


def make_finding(key, project="APPSEC", severity=Severity.HIGH, created_days_ago=1):
    return Finding(
        key=key,
        project=project,
        summary=f"finding {key}",
        severity=severity,
        status="Open",
        is_open=True,
        created_at=NOW - timedelta(days=created_days_ago),
    )


def make_report(with_previous=True):
    open_counts = {"Critical": 3, "High": 2, "Medium": 2, "Low": 0, "Info": 0}
    wow_delta = {"Critical": 1, "High": 0, "Medium": -1, "Low": 0, "Info": 0} if with_previous else None
    aging = [
        {
            "key": "APPSEC-103", "project": "APPSEC", "repo": None, "severity": "High",
            "days_open": 76, "sla_threshold_days": 30, "over_by_days": 46, "url": "",
        },
        {
            "key": "PLATFORM-203", "project": "PLATFORM", "repo": None, "severity": "Critical",
            "days_open": 31, "sla_threshold_days": 15, "over_by_days": 16, "url": "",
        },
    ]
    return {
        "run_at": NOW.isoformat(),
        "previous_run_at": (NOW - timedelta(days=7)).isoformat() if with_previous else None,
        "projects": {},
        "totals": {
            "open_counts": open_counts,
            "total_open": 7,
            "risk_score": 44,
            "aging": aging,
            "wow_delta": wow_delta,
        },
    }


# --- build_template -------------------------------------------------------


def test_build_template_creates_expected_shapes(tmp_path, monkeypatch):
    out = tmp_path / "template.pptx"
    monkeypatch.setattr("deck_automation.build_template.TEMPLATE_PATH", out)
    build_template()
    assert out.exists()

    prs = Presentation(str(out))
    names = {shape.name for slide in prs.slides for shape in slide.shapes if shape.name}
    for expected in (
        "deck_title", "deck_subtitle",
        "severity_chart", "severity_narrative",
        "trend_chart", "trend_narrative",
        "aging_table", "aging_footnote", "aging_narrative",
    ):
        assert expected in names


def test_committed_template_exists():
    assert TEMPLATE_PATH.exists(), "run `python -m deck_automation.build_template` and commit the result"


# --- previous_counts_from_totals / chart data builders --------------------


def test_previous_counts_from_totals_reconstructs_last_week():
    totals = make_report(with_previous=True)["totals"]
    previous = previous_counts_from_totals(totals)
    assert previous["Critical"] == 2  # 3 current - 1 delta
    assert previous["Medium"] == 3  # 2 current - (-1) delta


def test_previous_counts_from_totals_none_without_delta():
    totals = make_report(with_previous=False)["totals"]
    assert previous_counts_from_totals(totals) is None


def test_build_severity_chart_data_includes_both_series_when_previous_known():
    chart_data = build_severity_chart_data(make_report(with_previous=True)["totals"])
    series_names = [s.name for s in chart_data]
    assert series_names == ["This Week", "Last Week"]


def test_build_severity_chart_data_single_series_without_previous():
    chart_data = build_severity_chart_data(make_report(with_previous=False)["totals"])
    assert [s.name for s in chart_data] == ["This Week"]


def test_build_trend_chart_data_one_series_per_severity():
    series = [
        (NOW - timedelta(days=7), {"Critical": 2, "High": 1, "Medium": 1, "Low": 0}),
        (NOW, {"Critical": 3, "High": 2, "Medium": 2, "Low": 0}),
    ]
    chart_data = build_trend_chart_data(series)
    assert [s.name for s in chart_data] == SEVERITIES


# --- trend.py ---------------------------------------------------------------


def test_build_trend_series_reads_all_snapshots_oldest_first(tmp_path):
    conn = store.init_db(str(tmp_path / "snapshots.db"))
    for days_ago in (14, 7, 0):
        snapshot = Snapshot(
            run_at=NOW - timedelta(days=days_ago),
            findings=[make_finding(f"A-{days_ago}", severity=Severity.CRITICAL)],
        )
        store.save_snapshot(conn, snapshot)

    series = trend.build_trend_series(conn, limit=8)
    assert [run_at for run_at, _ in series] == sorted(run_at for run_at, _ in series)
    assert len(series) == 3
    assert all(counts["Critical"] == 1 for _, counts in series)


def test_build_trend_series_caps_to_limit(tmp_path):
    conn = store.init_db(str(tmp_path / "snapshots.db"))
    for days_ago in range(10, 0, -1):
        store.save_snapshot(
            conn, Snapshot(run_at=NOW - timedelta(days=days_ago), findings=[])
        )
    series = trend.build_trend_series(conn, limit=3)
    assert len(series) == 3
    assert series[-1][0] == max(run_at for run_at, _ in series)


# --- populate_deck end-to-end -----------------------------------------------


def test_populate_deck_fills_charts_and_table(tmp_path):
    template_path = tmp_path / "template.pptx"
    import deck_automation.build_template as bt

    original_path = bt.TEMPLATE_PATH
    bt.TEMPLATE_PATH = template_path
    try:
        build_template()
    finally:
        bt.TEMPLATE_PATH = original_path

    report = make_report(with_previous=True)
    trend_series = [
        (NOW - timedelta(days=7), {"Critical": 2, "High": 1, "Medium": 1, "Low": 0}),
        (NOW, report["totals"]["open_counts"]),
    ]
    output_path = tmp_path / "out.pptx"

    result = populate_deck(
        template_path=template_path,
        report=report,
        trend_series=trend_series,
        output_path=output_path,
        narratives={"severity": "Critical findings rose driven by APPSEC."},
    )
    assert result == output_path
    assert output_path.exists()

    prs = Presentation(str(output_path))
    shapes = {s.name: s for slide in prs.slides for s in slide.shapes if s.name}

    assert shapes["deck_subtitle"].text_frame.text == "Week of July 17, 2026"

    severity_chart = shapes["severity_chart"].chart
    this_week = next(s for s in severity_chart.series if s.name == "This Week")
    assert list(this_week.values) == [3.0, 2.0, 2.0, 0.0]

    trend_chart = shapes["trend_chart"].chart
    critical_series = next(s for s in trend_chart.series if s.name == "Critical")
    assert list(critical_series.values) == [2.0, 3.0]

    table = shapes["aging_table"].table
    assert table.cell(1, 0).text == "APPSEC-103"
    assert table.cell(1, 5).text == "+46d"
    assert table.cell(3, 0).text == ""  # unused row cleared

    assert shapes["severity_narrative"].text_frame.text == "Critical findings rose driven by APPSEC."
    assert shapes["trend_narrative"].text_frame.text == ""  # not provided -> left blank


def test_populate_aging_table_notes_truncation(tmp_path):
    import deck_automation.build_template as bt

    template_path = tmp_path / "template.pptx"
    original_path = bt.TEMPLATE_PATH
    bt.TEMPLATE_PATH = template_path
    try:
        build_template()
    finally:
        bt.TEMPLATE_PATH = original_path

    prs = Presentation(str(template_path))
    table_shape = next(
        s for slide in prs.slides for s in slide.shapes if s.name == "aging_table"
    )
    aging = [
        {
            "key": f"A-{i}", "project": "APPSEC", "severity": "High",
            "days_open": 40 + i, "sla_threshold_days": 30, "over_by_days": 10 + i,
        }
        for i in range(AGING_DATA_ROWS + 3)
    ]
    shown, total = populate_aging_table(table_shape, aging, max_rows=AGING_DATA_ROWS)
    assert len(shown) == AGING_DATA_ROWS
    assert total == AGING_DATA_ROWS + 3


# --- narrative.py (grounding contract, no live API calls) -------------------


def test_generate_all_narratives_skips_without_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    result = narrative.generate_all_narratives(make_report(), trend_series=[], api_key=None)
    assert result == {}


def test_severity_metrics_contains_only_reported_numbers():
    totals = make_report(with_previous=True)["totals"]
    metrics = narrative.severity_metrics(totals)
    assert metrics["open_counts"] == totals["open_counts"]
    assert metrics["risk_score"] == totals["risk_score"]
    assert metrics["wow_delta"] == totals["wow_delta"]


def test_generate_narrative_sends_grounded_prompt():
    calls = {}

    class FakeMessages:
        def create(self, **kwargs):
            calls.update(kwargs)

            class Block:
                type = "text"
                text = "Critical findings rose by 1 to 3, driven by APPSEC."

            class Response:
                content = [Block()]

            return Response()

    class FakeClient:
        messages = FakeMessages()

    metrics = {"open_counts": {"Critical": 3}, "wow_delta": {"Critical": 1}}
    text = narrative.generate_narrative(FakeClient(), "Findings by Severity", metrics)

    assert text == "Critical findings rose by 1 to 3, driven by APPSEC."
    assert json.loads(json.dumps(metrics)) is not None
    assert "Critical" in calls["messages"][0]["content"]
    assert str(metrics["open_counts"]["Critical"]) in calls["messages"][0]["content"]
    assert calls["system"] == narrative.SYSTEM_PROMPT
