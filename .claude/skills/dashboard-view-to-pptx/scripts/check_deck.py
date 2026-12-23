#!/usr/bin/env python3
"""Check that every exported table and chart matches manifest.json.

usage: check_deck.py out/
"""

import json
import sys
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE


def clean(text):
    return " ".join(str(text).replace("\xa0", " ").split())


def flatten(shapes):
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from flatten(shape.shapes)
        else:
            yield shape


def same_number(actual, expected):
    if actual is None or expected is None:
        return actual is expected
    return abs(actual - expected) < 1e-9


def chart_problems(charts_by_name, chart_info):
    title, native = chart_info["title"], chart_info["native"]
    candidates = charts_by_name.get(f"Chart: {title}", [])
    if not candidates:
        return [f"chart '{title}' missing"]
    plot = candidates.pop(0).plots[0]
    problems = []
    if len(plot.series) != len(native["series"]):
        problems.append(f"chart '{title}' has {len(plot.series)} series")
    for series, source in zip(plot.series, native["series"]):
        is_scatter = native["type"] == "scatter"
        expected = [point[1] for point in source["points"]] if is_scatter else source["values"]
        actual = list(series.values)
        if (
            series.name != source["name"]
            or len(actual) != len(expected)
            or not all(map(same_number, actual, expected))
        ):
            problems.append(f"chart '{title}', series '{source['name']}' has wrong numbers")
    labels = [str(category) for category in plot.categories]
    if native["type"] != "scatter" and labels != native["categories"]:
        problems.append(f"chart '{title}' has wrong labels")
    return problems


def slide_problems(slide, view):
    shapes = list(flatten(slide.shapes))
    problems = []
    tables = [
        [[clean(cell.text) for cell in row.cells] for row in shape.table.rows]
        for shape in shapes
        if getattr(shape, "has_table", False)
    ]
    for table in view["tables"]:
        expected = [[clean(text) for text in row] for row in [table["columns"], *table["rows"]]]
        if expected not in tables:
            problems.append(f"table '{table['title']}' does not match the dashboard")
    charts_by_name = {}
    for shape in shapes:
        if getattr(shape, "has_chart", False):
            charts_by_name.setdefault(shape.name, []).append(shape.chart)
    for chart_info in view["charts"]:
        if "native" in chart_info:
            problems += chart_problems(charts_by_name, chart_info)
    picture_count = sum(shape._element.tag.endswith("}pic") for shape in shapes)
    if picture_count < sum("picture" in chart_info for chart_info in view["charts"]):
        problems.append("chart pictures missing")
    if not view["included"]:
        problems.append("nothing was visible")
    problems += [warning for warning in view["warnings"] if warning.startswith("STALE?")]
    return problems


def check(out_dir):
    """Return a list of problems. An empty list means the deck matches the manifest."""
    out_dir = Path(out_dir)
    views = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))["views"]
    slides = list(Presentation(out_dir / "deck.pptx").slides)
    problems = []
    if len(slides) != len(views):
        problems.append(f"{len(slides)} slides for {len(views)} views")
    for number, (slide, view) in enumerate(zip(slides, views), 1):
        problems += [f"slide {number}: {problem}" for problem in slide_problems(slide, view)]
    return problems


def main():
    out_dir = Path(sys.argv[1])
    views = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))["views"]
    for number, view in enumerate(views, 1):
        editable = sum("native" in chart_info for chart_info in view["charts"])
        print(
            f"slide {number} ({view['view']}): {len(view['tables'])} tables, "
            f"{editable} editable charts, {len(view['charts']) - editable} chart pictures"
        )
        for warning in view["warnings"]:
            print(f"  note: {warning}")
    problems = check(out_dir)
    if problems:
        print("FAILED\n- " + "\n- ".join(problems))
        sys.exit(1)
    print("PASSED: tables and editable charts match the dashboard")


if __name__ == "__main__":
    main()
