#!/usr/bin/env python3
"""Put real, editable PowerPoint charts into the gaps that slide_view.js left.

usage: add_charts.py out/   (export_views.py calls this for you)
"""

import json
import re
import sys
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData, XyChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import (
    XL_CHART_TYPE,
    XL_LEGEND_POSITION,
    XL_MARKER_STYLE,
    XL_TICK_LABEL_POSITION,
)
from pptx.util import Pt


def parse_colour(css_colour):
    """Return an RGBColor for '#rgb', '#rrggbb' or 'rgb(...)', or None if it is something else."""
    if not css_colour:
        return None
    hex_match = re.match(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})(?![0-9a-fA-F])", css_colour)
    if hex_match:
        digits = hex_match[1]
        if len(digits) == 3:
            digits = "".join(digit * 2 for digit in digits)
        return RGBColor.from_string(digits.upper())
    rgb_match = re.match(r"rgba?\((\d+)\D+(\d+)\D+(\d+)", css_colour)
    return RGBColor(*map(int, rgb_match.groups())) if rgb_match else None


def chart_type_for(native):
    if native["type"] == "scatter":
        return XL_CHART_TYPE.XY_SCATTER
    if native["type"] == "line":
        return XL_CHART_TYPE.LINE_MARKERS
    if native["type"] == "pie":
        return XL_CHART_TYPE.DOUGHNUT if native.get("doughnut") else XL_CHART_TYPE.PIE
    if native.get("horizontal"):
        return XL_CHART_TYPE.BAR_STACKED if native.get("stacked") else XL_CHART_TYPE.BAR_CLUSTERED
    return XL_CHART_TYPE.COLUMN_STACKED if native.get("stacked") else XL_CHART_TYPE.COLUMN_CLUSTERED


def chart_data_for(native):
    if native["type"] == "scatter":
        chart_data = XyChartData()
        for source in native["series"]:
            series = chart_data.add_series(source["name"])
            for x_value, y_value in source["points"]:
                series.add_data_point(x_value, y_value)
        return chart_data
    chart_data = CategoryChartData()
    chart_data.categories = native["categories"]
    for source in native["series"]:
        chart_data.add_series(source["name"], source["values"])
    return chart_data


def style_series(series, source, kind):
    if kind == "pie":
        for point_index, css_colour in enumerate(source["colors"]):
            colour = parse_colour(css_colour)
            if colour:
                fill = series.points[point_index].format.fill
                fill.solid()
                fill.fore_color.rgb = colour
        return
    colour = parse_colour(source.get("color"))
    if kind == "bar":
        if colour:
            series.format.fill.solid()
            series.format.fill.fore_color.rgb = colour
        return
    series.marker.style = XL_MARKER_STYLE.CIRCLE
    series.marker.size = 6
    if colour:
        series.marker.format.fill.solid()
        series.marker.format.fill.fore_color.rgb = colour
        series.marker.format.line.color.rgb = colour
    if kind == "scatter":
        series.format.line.fill.background()
        return
    series.smooth = False
    series.format.line.width = Pt(1.75)
    if colour:
        series.format.line.color.rgb = colour


def style_axes(chart, native, grid_colour):
    value_axis, category_axis = chart.value_axis, chart.category_axis
    value_axis.has_major_gridlines = True
    value_axis.major_gridlines.format.line.color.rgb = grid_colour
    value_axis.format.line.fill.background()
    # Same scale as the dashboard, so the chart tells the same story.
    value_axis.minimum_scale = native["y"]["min"]
    value_axis.maximum_scale = native["y"]["max"]
    if native["y"].get("step"):
        value_axis.major_unit = native["y"]["step"]
    category_axis.has_major_gridlines = False
    category_axis.format.line.color.rgb = grid_colour
    # Keep labels at the edge when the axes cross at zero.
    value_axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    category_axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    if native["type"] == "scatter":
        category_axis.minimum_scale = native["x"]["min"]
        category_axis.maximum_scale = native["x"]["max"]
        if native["x"].get("step"):
            category_axis.major_unit = native["x"]["step"]
    if native["type"] == "bar":
        chart.plots[0].gap_width = 45
        chart.plots[0].overlap = 100 if native.get("stacked") else 0


def add_chart(slide, chart_info, emu_per_pixel):
    native, box = chart_info["native"], chart_info["box"]
    position = [int(box[side] * emu_per_pixel) for side in ("left", "top", "width", "height")]
    frame = slide.shapes.add_chart(chart_type_for(native), *position, chart_data_for(native))
    frame.name = f"Chart: {chart_info['title']}"
    chart = frame.chart
    chart.has_title = False
    chart.font.size = Pt(10)
    chart.font.color.rgb = parse_colour(chart_info["colours"]["text"])
    chart.has_legend = len(native["series"]) > 1 or native["type"] == "pie"
    if chart.has_legend:
        chart.legend.position = XL_LEGEND_POSITION.TOP
        chart.legend.include_in_layout = False
    for series, source in zip(chart.plots[0].series, native["series"]):
        style_series(series, source, native["type"])
    if native["type"] != "pie":
        style_axes(chart, native, parse_colour(chart_info["colours"]["line"]))


def add_charts(out_dir):
    out_dir = Path(out_dir)
    views = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))["views"]
    presentation = Presentation(out_dir / "deck.pptx")
    # A template's own slides come first: remove them so that slides line up with views.
    slide_ids = presentation.slides._sldIdLst
    for slide_id in list(slide_ids)[: max(0, len(slide_ids) - len(views))]:
        presentation.part.drop_rel(slide_id.rId)
        slide_ids.remove(slide_id)
    for slide, view in zip(presentation.slides, views):
        for chart_info in view["charts"]:
            if "native" in chart_info:
                add_chart(slide, chart_info, presentation.slide_width / view["width"])
    presentation.save(out_dir / "deck.pptx")


if __name__ == "__main__":
    add_charts(sys.argv[1])
