"""Run from the skill folder: pytest tests

The browser tests also need, in the current folder: npm install dom-to-pptx echarts ag-grid-community
They are skipped when those packages, Chrome or playwright are missing.
"""

import functools
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from pptx import Presentation

SKILL_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts"))
from add_charts import add_charts, parse_colour  # noqa: E402
from check_deck import check  # noqa: E402

NODE_MODULES = Path(os.environ.get("NODE_MODULES", "node_modules")).resolve()
SELECT_B = (
    "const select = document.getElementById('group'); select.value = 'B';"
    "select.dispatchEvent(new Event('change', { bubbles: true }));"
)


def write_deck(folder, native, slide_count=1):
    presentation = Presentation()
    for _ in range(slide_count):
        presentation.slides.add_slide(presentation.slide_layouts[6])
    presentation.save(folder / "deck.pptx")
    chart = {
        "title": "Yield",
        "colours": {"text": "rgb(60, 60, 60)", "line": "rgb(220, 220, 220)"},
        "box": {"left": 10, "top": 10, "width": 400, "height": 200},
        "native": native,
    }
    view = {"view": "one", "width": 1280, "tables": [], "charts": [chart]}
    view |= {"included": ["Yield"], "warnings": []}
    (folder / "manifest.json").write_text(json.dumps({"views": [view]}), encoding="utf-8")


def bar_chart(values):
    return {
        "type": "bar",
        "categories": ["W1", "W2", "W3"],
        "y": {"min": 0, "max": 10, "step": 5},
        "series": [{"name": "N5", "color": "#1b6ca8", "values": values}],
    }


@pytest.mark.parametrize(
    ("css_colour", "expected"),
    [("#1b6ca8", "1B6CA8"), ("#abc", "AABBCC"), ("rgba(1, 2, 3, 0.5)", "010203")],
)
def test_parse_colour_knownFormats_returnsRgb(css_colour, expected):
    assert str(parse_colour(css_colour)) == expected


def test_parse_colour_unknownFormat_returnsNone():
    assert parse_colour("url(#pattern)") is None


def test_add_charts_barWithGap_isEditableAndMatches(tmp_path):
    write_deck(tmp_path, bar_chart([1.5, None, 3]))
    add_charts(tmp_path)
    shapes = Presentation(tmp_path / "deck.pptx").slides[0].shapes
    chart = next(shape.chart for shape in shapes if shape.has_chart)
    assert list(chart.plots[0].series[0].values) == [1.5, None, 3]
    assert check(tmp_path) == []


def test_add_charts_templateSlideFirst_isRemoved(tmp_path):
    write_deck(tmp_path, bar_chart([1, 2, 3]), slide_count=2)
    add_charts(tmp_path)
    assert len(Presentation(tmp_path / "deck.pptx").slides) == 1
    assert check(tmp_path) == []


def test_check_changedNumber_reportsProblem(tmp_path):
    write_deck(tmp_path, bar_chart([1, 2, 3]))
    add_charts(tmp_path)
    manifest_path = tmp_path / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["views"][0]["charts"][0]["native"]["series"][0]["values"] = [1, 2, 4]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert check(tmp_path) == ["slide 1: chart 'Yield', series 'N5' has wrong numbers"]


@pytest.fixture
def dashboard_url():
    pytest.importorskip("playwright")
    if not any(map(shutil.which, ("google-chrome", "chromium"))) and "CHROME" not in os.environ:
        pytest.skip("Chrome not found")
    for package in ("dom-to-pptx", "echarts", "ag-grid-community"):
        if not (NODE_MODULES / package).exists():
            pytest.skip(f"{package} not installed")

    class Handler(http.server.SimpleHTTPRequestHandler):
        def translate_path(self, path):
            if path == "/dropdown.html":
                return str(SKILL_DIR / "tests/fixtures/dropdown.html")
            return super().translate_path(path)

        def log_message(self, *args):
            pass

    handler = functools.partial(Handler, directory=str(NODE_MODULES))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/dropdown.html"
    server.shutdown()


def run_export(folder, url, second_view):
    config = {
        "url": url,
        "ready": "document.querySelector('.ag-row') !== null",
        "slide": {"cards": ".card", "header": "#bar"},
        "views": [{"name": "A"}, {"name": "B", "run": SELECT_B, **second_view}],
    }
    (folder / "config.json").write_text(json.dumps(config), encoding="utf-8")
    bundle = NODE_MODULES / "dom-to-pptx/dist/dom-to-pptx.bundle.js"
    command = [sys.executable, str(SKILL_DIR / "scripts/export_views.py")]
    command += [str(folder / "config.json"), "-o", str(folder), "--bundle", str(bundle)]
    return subprocess.run(command, capture_output=True, text=True, check=False)


def test_export_waitsForNewGroup_showsNewData(tmp_path, dashboard_url):
    second_view = {
        "ready": "document.getElementById('title').textContent.endsWith('group B')",
        "expect": ["B-100"],
    }
    result = run_export(tmp_path, dashboard_url, second_view)
    assert result.returncode == 0, result.stderr
    views = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))["views"]
    assert views[1]["filters"] == {"Part ID group": "Group B"}
    assert views[1]["tables"][0]["rows"][0][0] == "B-100"
    assert 0 < len(views[1]["tables"][0]["rows"]) < 40  # visible rows only
    assert check(tmp_path) == []


def test_export_looseReadyRule_flagsOldData(tmp_path, dashboard_url):
    result = run_export(tmp_path, dashboard_url, {})
    assert result.returncode == 0, result.stderr
    assert any("STALE?" in problem for problem in check(tmp_path))


def test_export_expectedTextMissing_stops(tmp_path, dashboard_url):
    result = run_export(tmp_path, dashboard_url, {"expect": ["B-100"]})
    assert result.returncode != 0
    assert "old data" in result.stderr
    assert not (tmp_path / "deck.pptx").exists()
