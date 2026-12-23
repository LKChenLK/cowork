#!/usr/bin/env python3
"""Export scrolled dashboard views to one editable PowerPoint deck.

usage: export_views.py config.json -o out/   (see SKILL.md for the config)
"""

import argparse
import base64
import io
import json
import os
import shutil
import sys
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright
from pptx import Presentation

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from add_charts import add_charts  # noqa: E402

RUN_VIEW_JS = "async (code) => { await (0, eval)('(async () => {' + code + '})()'); }"
BUILD_SLIDE_JS = """async ([config, libs]) => {
  if (libs) config.libs = (0, eval)('(' + libs + ')');
  const { slide, manifest } = await SlideView.build(config);
  window.__slides.push(slide);
  document.body.append(slide);
  manifest.text = slide.innerText;
  slide.remove();
  return manifest;
}"""
EXPORT_JS = """async ([template, layout]) => {
  window.__slides.forEach((slide) => document.body.append(slide));
  const options = { skipDownload: true, autoEmbedFonts: false, svgAsVector: true };
  if (template) {
    options.template = Uint8Array.from(atob(template), (character) => character.charCodeAt(0));
    if (layout) options.defaultBaseLayout = layout;
  }
  const blob = await domToPptx.exportToPptx(window.__slides, options);
  return await new Promise((resolve) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(',')[1]);
    reader.readAsDataURL(blob);
  });
}"""


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("config", type=Path)
    parser.add_argument("-o", "--out", type=Path, default=Path("out"))
    parser.add_argument(
        "--bundle",
        type=Path,
        default=Path("node_modules/dom-to-pptx/dist/dom-to-pptx.bundle.js"),
    )
    parser.add_argument("--template", type=Path, help="company .pptx to build on")
    parser.add_argument("--layout", help="layout name in the template")
    parser.add_argument(
        "--chrome",
        default=os.environ.get("CHROME")
        or shutil.which("google-chrome")
        or shutil.which("chromium"),
    )
    return parser.parse_args()


def prepared_template(path):
    """dom-to-pptx refuses templates without a slide or a notes master, so add them in memory."""
    presentation = Presentation(path)
    if len(presentation.slides):
        slide = presentation.slides[0]
    else:
        slide = presentation.slides.add_slide(presentation.slide_layouts[0])
    _ = slide.notes_slide  # reading it creates the notes master
    buffer = io.BytesIO()
    presentation.save(buffer)
    return base64.b64encode(buffer.getvalue()).decode()


def data_fingerprint(manifest):
    tables = [[table["columns"], table["rows"]] for table in manifest["tables"]]
    return json.dumps(tables + [chart.get("native") for chart in manifest["charts"]])


def wait_until_ready(page, config, view, name):
    # Old charts often stay on screen while a dropdown's data loads.
    try:
        for expression in filter(None, (config.get("ready"), view.get("ready"))):
            page.wait_for_function(expression, timeout=view.get("timeout", 60000))
    except PlaywrightError as error:
        sys.exit(f"{name}: data was not ready. Nothing exported. {str(error)[:200]}")
    page.wait_for_timeout(view.get("wait", 400))


def capture_view(page, config, view, name, screenshot_path):
    if view.get("run"):
        page.evaluate(RUN_VIEW_JS, view["run"])
    wait_until_ready(page, config, view, name)
    page.screenshot(path=str(screenshot_path))
    manifest = page.evaluate(BUILD_SLIDE_JS, [config["slide"], config.get("libs")])
    manifest["view"] = name
    content = [manifest["tables"], manifest["charts"]]
    slide_text = manifest.pop("text") + json.dumps(content, ensure_ascii=False)
    missing = [text for text in view.get("expect", []) if text not in slide_text]
    if missing:
        sys.exit(
            f"{name}: expected {missing} on the slide but it is not there. "
            "The page may still show old data. Nothing exported."
        )
    return manifest


def flag_stale_data(manifest, earlier_manifests):
    for earlier in earlier_manifests:
        has_data = manifest["tables"] or manifest["charts"]
        filters_changed = earlier["filters"] != manifest["filters"]
        if has_data and filters_changed and data_fingerprint(earlier) == data_fingerprint(manifest):
            manifest["warnings"].append(
                f"STALE? The filters differ from '{earlier['view']}' but all data is identical"
            )


def export(config, args):
    page_errors, manifests = [], []
    # Chrome refuses to run as root (common in containers) with its own sandbox on.
    running_as_root = hasattr(os, "geteuid") and os.geteuid() == 0
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=args.chrome, args=["--no-sandbox"] if running_as_root else []
        )
        viewport = {"width": config.get("width", 1280), "height": config.get("height", 720)}
        page = browser.new_context(viewport=viewport, bypass_csp=True).new_page()
        page.on("pageerror", lambda error: page_errors.append(str(error)[:300]))
        page.goto(config["url"])
        wait_until_ready(page, config, {}, "page")
        page.add_script_tag(path=str(SCRIPT_DIR / "slide_view.js"))
        page.add_script_tag(path=str(args.bundle))
        page.evaluate("window.__slides = []")
        for number, view in enumerate(config["views"], 1):
            name = view.get("name", f"view {number}")
            screenshot_path = args.out / f"view-{number}.png"
            manifest = capture_view(page, config, view, name, screenshot_path)
            flag_stale_data(manifest, manifests)
            manifests.append(manifest)
        template = prepared_template(args.template) if args.template else None
        deck = page.evaluate(EXPORT_JS, [template, args.layout])
        browser.close()
    (args.out / "deck.pptx").write_bytes(base64.b64decode(deck))
    manifest_text = json.dumps(
        {"views": manifests, "page_errors": page_errors}, ensure_ascii=False, indent=1
    )
    (args.out / "manifest.json").write_text(manifest_text, encoding="utf-8")
    add_charts(args.out)
    return manifests, page_errors


def main():
    args = parse_args()
    if not args.bundle.exists():
        sys.exit(f"Missing {args.bundle}. Run: npm install dom-to-pptx")
    config = json.loads(args.config.read_text(encoding="utf-8"))
    args.out.mkdir(parents=True, exist_ok=True)
    if args.template:
        config["slide"].setdefault("background", "transparent")  # let the template show
    manifests, page_errors = export(config, args)
    for manifest in manifests:
        pictures = [
            f"{chart['title']} ({chart['picture']})"
            for chart in manifest["charts"]
            if "picture" in chart
        ]
        print(
            f"{manifest['view']}: {len(manifest['tables'])} tables, "
            f"{len(manifest['charts']) - len(pictures)} editable charts; "
            f"pictures: {pictures or 'none'}; "
            f"skipped: {[card['title'] for card in manifest['skipped']] or 'none'}; "
            f"filters: {manifest['filters'] or 'none'}; warnings: {manifest['warnings'] or 'none'}"
        )
    print(f"Wrote {args.out / 'deck.pptx'} | page errors: {page_errors or 'none'}")


if __name__ == "__main__":
    main()
