---
name: dashboard-view-to-pptx
description: Convert an HTML dashboard (ECharts charts, AG Grid tables, live MCP or API data) into an editable PowerPoint deck that contains exactly what is visible at given scroll positions, with real PowerPoint charts and tables. Use whenever someone wants a web dashboard, HTML report or BI-style page exported to PPT/PPTX/slides, wants "what's on screen" as a slide, asks for editable charts from ECharts, or is debugging dom-to-pptx, html2pptx or an "Export to PowerPoint" button. Not for writing a new deck from notes.
---

# Dashboard view to PowerPoint

One scrolled view of the dashboard becomes one slide. Text and tables stay editable. Charts become real PowerPoint charts because ECharts already holds the numbers; only charts that PowerPoint cannot draw faithfully become pictures.

## Why not point a converter straight at the page

Converters read page elements, not what the viewer sees. On a live dashboard this fails quietly:

- AG Grid keeps hidden rows in the page. They appear in the slide and can cover other content.
- Cards that are partly scrolled away get squashed.
- ECharts draws on a canvas, so the numbers are lost.

`scripts/slide_view.js` first builds a clean copy of the visible area. `dom-to-pptx` converts that copy, and `add_charts.py` adds the real charts.

## Steps

1. **Set up.** In the working folder: `npm install dom-to-pptx`, and `pip install python-pptx playwright` if missing. Chrome or Chromium is needed; set `CHROME` if it is not found.
2. **Look at the page.** Find the selector for the cards (the boxes that hold one chart, table or KPI each), the header, the element that scrolls (omit it if the whole page scrolls), and an expression that is true once data has loaded.
3. **Write `config.json`:**

```json
{
  "url": "http://localhost:8080/dashboard.html",
  "ready": "window.READY === true",
  "width": 1280, "height": 720,
  "slide": { "cards": ".card", "header": "#head", "scroller": "#main" },
  "views": [
    { "name": "Top" },
    { "name": "Lots 120+", "run": "document.querySelector('#main').scrollTop = 612; gridApi.ensureIndexVisible(119, 'top')" }
  ]
}
```

   `run` is JavaScript that puts the page in the wanted state: scroll, filter, zoom. Keep the window 16:9 so the slide is not distorted.

   **Pages where a choice loads new data** (a dropdown, date picker or search box): use one view per choice. Fire the page's own event, wait for the *new* data, and say what must appear:

```json
{ "name": "Group B",
  "run": "const s = document.querySelector('#group'); s.value = 'B'; s.dispatchEvent(new Event('change', {bubbles: true}))",
  "ready": "document.querySelector('#title').textContent.includes('group B')",
  "expect": ["B-100"] }
```

   Old charts usually stay on screen while new data loads, so a loose `ready` exports the previous choice's data under the new label. Pick a `ready` that is only true for the new choice, never "a chart exists". `expect` stops the export if the text is missing. For a custom dropdown built from ordinary elements, click it and then the option, or call the page's own load function.

4. **Export:** `python scripts/export_views.py config.json -o out/`
   With a company template: add `--template company.pptx --layout "Title Only"`.
5. **Check the numbers:** `python scripts/check_deck.py out/`. It compares the deck with what was read from the page, and fails if the filters changed but all data stayed the same (a sign of old data).
6. **Look at the slides.** Render `out/deck.pptx` to images and compare each with `out/view-N.png`. This step matters: the number check cannot notice an extra series, an overlap or unreadable text.
7. **Compare with the source once.** For important decks, compare a few chart and table values with the MCP or API response itself, since step 5 only proves the deck matches the page.
8. **Report** what became a picture and why, and which cards were skipped. Both are printed by step 4 and saved in `out/manifest.json`.

## Options in `slide`

| Option | Meaning |
|---|---|
| `minVisible` | Share of a card that must be on screen to be included. Default 0.9 |
| `rowNote` | Text added to a grid's title. Default `" (rows {first}–{last} of {total})"`; `false` turns it off. Translate it to the page's language, and `emptyNote` (default `" (no rows)"`) too |
| `charts` | `"picture"` turns off real charts |
| `background` | Any CSS colour. Transparent by default when a template is used |

If ECharts or AG Grid is bundled and not on `window`, add a top-level `"libs"` string holding a JavaScript object: `"{echarts: myApp.echarts, grids: [{el: '#grid', api: myApp.gridApi}]}"`.

## What becomes a real chart

Line, bar (grouped, stacked, horizontal), pie, doughnut and scatter. The chart uses the numbers on screen, so zoom and legend choices are respected.

These stay pictures on purpose: heatmaps and wafer maps, mixed bar and line, second axes, log or time axes, stacked lines, and charts with limit lines, because PowerPoint would lose the limits. Tell the user; do not silently change the chart type to make it fit.

## Known limits

- Dropdowns and text boxes become plain text showing the current choice. An open menu is not captured.
- Fonts are not embedded. Use fonts the readers have.
- A template needs 16:9 slides. The dashboard header can cover the template's title area; leave out `header` if so.
- The page is opened in a fresh browser without the user's sign-in. For a protected dashboard, or for an Export button inside the product, read `references/in-product.md`.

## Changing the scripts

Run `pytest tests` from the skill folder. The browser tests also need `npm install dom-to-pptx echarts ag-grid-community` and Chrome, and are skipped without them. Set `NODE_MODULES` if the packages are elsewhere.
