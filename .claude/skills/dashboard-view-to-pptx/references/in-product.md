# Using this inside a product

`slide_view.js` and `dom-to-pptx` both run in the viewer's own browser, so the export keeps their sign-in, filters and scroll position, and data does not go to a server.

```js
const { slide, manifest } = await SlideView.build({ cards: '.card', header: '#head', scroller: '#main' });
document.body.append(slide);
try {
  const blob = await domToPptx.exportToPptx(slide, { skipDownload: true, autoEmbedFonts: false, svgAsVector: true });
  // Next: add real charts from manifest.charts (see below), then offer the file for download.
} finally { slide.remove(); }
```

**Real charts.** The gaps are described in `manifest.charts`: each has `box` (pixels) and `native` (type, categories, series). `add_charts.py` fills them with python-pptx, which needs a server. To stay in the browser, use PptxGenJS `addChart()`, for example through pptx-automizer. That browser step is not included or tested here. Until it exists, set `charts: 'picture'`, otherwise the slide has empty gaps.

**Rules worth keeping**

- Disable the Export button while a dropdown's data is loading, and ignore replies for an earlier choice. Otherwise the deck can show one group's name with another group's data.
- Load data once and use it for both the screen and the deck.
- Bundle the libraries; do not load them from a CDN on pages with blocked network access.
- An editable chart carries its numbers inside the file. Export only what is shown, and treat the deck as leaving the dashboard's access controls.
- Pin the versions of dom-to-pptx, ECharts and AG Grid, and rerun the checks before upgrading. Chart reading uses ECharts' internal model, which can change. Tested with dom-to-pptx 2.1.3, ECharts 6.1.0 and AG Grid 37.0.0.

**Why not html2pptx (GX-Alex)?** It reloads the page in its own browser, so the scroll position is lost. In testing it also skipped the whole AG Grid, wrote tables as loose text boxes, and left a broken notes link in the file.
