"""Build the O&I deck placeholder template.

Run this once (or whenever the deck's branding/layout changes) to
(re)generate deck_automation/template.pptx:

    python -m deck_automation.build_template

populate_deck.py never rebuilds slides from scratch -- it opens this file,
finds the chart/table/text shapes created here by name, and swaps in real
data on every run. That's what keeps every week's deck visually identical
to whatever layout got approved once.
"""
from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt

TEMPLATE_PATH = Path(__file__).parent / "template.pptx"

SLIDE_WIDTH = Inches(13.333)
SLIDE_HEIGHT = Inches(7.5)

NAVY = RGBColor(0x1E, 0x27, 0x61)
ICE_BLUE = RGBColor(0xCA, 0xDC, 0xFC)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
SLATE = RGBColor(0x44, 0x4B, 0x66)

SEVERITIES = ["Critical", "High", "Medium", "Low"]
SEVERITY_COLORS = {
    "Critical": RGBColor(0xC0, 0x39, 0x2B),
    "High": RGBColor(0xE6, 0x7E, 0x22),
    "Medium": RGBColor(0xF1, 0xC4, 0x0F),
    "Low": RGBColor(0x27, 0xAE, 0x60),
}

AGING_COLUMNS = ["Key", "Project", "Severity", "Days Open", "SLA (days)", "Over By"]
AGING_DATA_ROWS = 10


def _blank_slide(prs: Presentation):
    return prs.slides.add_slide(prs.slide_layouts[6])  # "Blank" layout


def _add_title_bar(slide, text: str):
    box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.3), Inches(0.7))
    box.name = "slide_title"
    tf = box.text_frame
    tf.text = text
    run = tf.paragraphs[0].runs[0]
    run.font.size = Pt(28)
    run.font.bold = True
    run.font.color.rgb = NAVY


def _add_narrative_box(slide, name: str):
    box = slide.shapes.add_textbox(Inches(0.5), Inches(6.55), Inches(12.3), Inches(0.75))
    box.name = name
    tf = box.text_frame
    tf.word_wrap = True
    tf.text = ""
    run = tf.paragraphs[0].add_run()
    run.text = ""
    run.font.size = Pt(12)
    run.font.italic = True
    run.font.color.rgb = SLATE


def build_title_slide(prs: Presentation) -> None:
    slide = _blank_slide(prs)

    bg = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, SLIDE_WIDTH, SLIDE_HEIGHT)
    bg.fill.solid()
    bg.fill.fore_color.rgb = NAVY
    bg.line.fill.background()
    bg.shadow.inherit = False

    title_box = slide.shapes.add_textbox(Inches(1), Inches(2.8), Inches(11.3), Inches(1.2))
    title_box.name = "deck_title"
    tf = title_box.text_frame
    tf.text = "O&I Security Findings — Weekly Update"
    run = tf.paragraphs[0].runs[0]
    run.font.size = Pt(40)
    run.font.bold = True
    run.font.color.rgb = WHITE

    subtitle_box = slide.shapes.add_textbox(Inches(1), Inches(4.0), Inches(11.3), Inches(0.6))
    subtitle_box.name = "deck_subtitle"
    tf = subtitle_box.text_frame
    tf.text = "Week of <run date>"
    run = tf.paragraphs[0].runs[0]
    run.font.size = Pt(18)
    run.font.color.rgb = ICE_BLUE


def build_severity_slide(prs: Presentation) -> None:
    slide = _blank_slide(prs)
    _add_title_bar(slide, "Findings by Severity")

    chart_data = CategoryChartData()
    chart_data.categories = SEVERITIES
    chart_data.add_series("This Week", (0, 0, 0, 0))
    chart_data.add_series("Last Week", (0, 0, 0, 0))

    gframe = slide.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED,
        Inches(0.8), Inches(1.2), Inches(11.7), Inches(5.1),
        chart_data,
    )
    gframe.name = "severity_chart"
    chart = gframe.chart
    chart.has_title = False
    chart.has_legend = True
    chart.legend.position = XL_LEGEND_POSITION.BOTTOM
    chart.legend.include_in_layout = False

    plot = chart.plots[0]
    plot.has_data_labels = True
    plot.data_labels.number_format = "0"
    plot.data_labels.number_format_is_linked = False

    chart.series[0].format.fill.solid()
    chart.series[0].format.fill.fore_color.rgb = NAVY
    chart.series[1].format.fill.solid()
    chart.series[1].format.fill.fore_color.rgb = ICE_BLUE

    _add_narrative_box(slide, "severity_narrative")


def build_trend_slide(prs: Presentation) -> None:
    slide = _blank_slide(prs)
    _add_title_bar(slide, "Week-over-Week Trend")

    chart_data = CategoryChartData()
    chart_data.categories = ["W-3", "W-2", "W-1", "Current"]
    for severity in SEVERITIES:
        chart_data.add_series(severity, (0, 0, 0, 0))

    gframe = slide.shapes.add_chart(
        XL_CHART_TYPE.LINE_MARKERS,
        Inches(0.8), Inches(1.2), Inches(11.7), Inches(5.1),
        chart_data,
    )
    gframe.name = "trend_chart"
    chart = gframe.chart
    chart.has_title = False
    chart.has_legend = True
    chart.legend.position = XL_LEGEND_POSITION.BOTTOM
    chart.legend.include_in_layout = False

    for series, severity in zip(chart.plots[0].series, SEVERITIES):
        series.format.line.color.rgb = SEVERITY_COLORS[severity]
        series.smooth = False

    _add_narrative_box(slide, "trend_narrative")


def build_aging_slide(prs: Presentation) -> None:
    slide = _blank_slide(prs)
    _add_title_bar(slide, "Aging Findings (Over SLA)")

    rows, cols = AGING_DATA_ROWS + 1, len(AGING_COLUMNS)
    gframe = slide.shapes.add_table(
        rows, cols, Inches(0.5), Inches(1.2), Inches(12.3), Inches(5.0)
    )
    gframe.name = "aging_table"
    table = gframe.table

    widths = [Inches(1.6), Inches(2.3), Inches(1.8), Inches(2.0), Inches(2.0), Inches(2.6)]
    for col, width in zip(table.columns, widths):
        col.width = width

    for c, header in enumerate(AGING_COLUMNS):
        cell = table.cell(0, c)
        cell.text = header
        cell.fill.solid()
        cell.fill.fore_color.rgb = NAVY
        run = cell.text_frame.paragraphs[0].runs[0]
        run.font.bold = True
        run.font.color.rgb = WHITE
        run.font.size = Pt(13)

    for r in range(1, rows):
        for c in range(cols):
            cell = table.cell(r, c)
            run = cell.text_frame.paragraphs[0].add_run()
            run.text = ""
            run.font.size = Pt(12)
            run.font.color.rgb = SLATE

    footnote = slide.shapes.add_textbox(Inches(0.5), Inches(6.25), Inches(12.3), Inches(0.3))
    footnote.name = "aging_footnote"
    tf = footnote.text_frame
    run = tf.paragraphs[0].add_run()
    run.text = ""
    run.font.size = Pt(11)
    run.font.italic = True
    run.font.color.rgb = SLATE

    _add_narrative_box(slide, "aging_narrative")


def build_template() -> Path:
    prs = Presentation()
    prs.slide_width = SLIDE_WIDTH
    prs.slide_height = SLIDE_HEIGHT

    build_title_slide(prs)
    build_severity_slide(prs)
    build_trend_slide(prs)
    build_aging_slide(prs)

    prs.save(str(TEMPLATE_PATH))
    return TEMPLATE_PATH


if __name__ == "__main__":
    path = build_template()
    print(f"Wrote template: {path}")
