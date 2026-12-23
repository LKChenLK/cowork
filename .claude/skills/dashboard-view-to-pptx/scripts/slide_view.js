// Builds a clean slide element holding only what the viewer can see right now.
// Usage: const {slide, manifest} = await SlideView.build(config)
// config: { cards, header, scroller, minVisible, rowNote, libs:{echarts, grids:[{el, api}]} }
(() => {
  const resolveElement = (target) => (typeof target === 'string' ? document.querySelector(target) : target);
  const box = (element) => element.getBoundingClientRect();
  const cut = (first, second) => ({
    top: Math.max(first.top, second.top),
    bottom: Math.min(first.bottom, second.bottom),
    left: Math.max(first.left, second.left),
    right: Math.min(first.right, second.right),
  });
  const nums = (cssColour) => (cssColour.match(/[\d.]+/g) || [0, 0, 0]).map(Number);
  function colours(element) {
    // text, background and a faint line colour that suits both
    let backdrop = element;
    while (backdrop && /rgba\(0, 0, 0, 0\)|transparent/.test(getComputedStyle(backdrop).backgroundColor))
      backdrop = backdrop.parentElement;
    const textRgb = nums(getComputedStyle(element).color),
      backdropRgb = backdrop ? nums(getComputedStyle(backdrop).backgroundColor) : [255, 255, 255];
    const mix = (share) =>
      'rgb(' +
      [0, 1, 2]
        .map((channel) => Math.round(backdropRgb[channel] + (textRgb[channel] - backdropRgb[channel]) * share))
        .join(', ') +
      ')';
    return {
      text: mix(0.75),
      line: mix(0.16),
    };
  }

  // Copy an element with its final look, so page CSS selectors no longer matter.
  const isField = (element) =>
    element.matches(
      'select, textarea, input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=button]):not([type=submit]):not([type=password])',
    );
  const fieldText = (element) =>
    element.tagName === 'SELECT'
      ? [...element.selectedOptions].map((option) => option.textContent.trim()).join(', ')
      : element.value;
  function copyStyled(src, stopAt) {
    if (src.nodeType !== 1) return src.cloneNode(false);
    // A copied dropdown or text box loses its current value, so write that value as plain text.
    const field = isField(src),
      dst = field ? document.createElement('div') : src.cloneNode(false);
    dst.removeAttribute('id');
    const computedStyle = getComputedStyle(src);
    let css = '';
    for (const property of computedStyle)
      if (
        !/^(-webkit-(?!text-fill)|animation|transition|inline-size|block-size|perspective-origin|transform-origin)/.test(
          property,
        )
      )
        css += `${property}:${computedStyle.getPropertyValue(property)};`;
    dst.style.cssText = css;
    if (field) {
      dst.textContent = fieldText(src);
      Object.assign(dst.style, {
        display: 'flex',
        alignItems: 'center',
        boxSizing: 'border-box',
        whiteSpace: 'nowrap',
        overflow: 'hidden',
        lineHeight: 'normal',
      });
      return dst;
    }
    if (stopAt.has(src)) return dst;
    for (const child of src.childNodes)
      if (child.nodeType === 1 || child.nodeType === 3) dst.append(copyStyled(child, stopAt));
    return dst;
  }

  // Read the numbers ECharts is showing now (after zoom and legend clicks).
  // Returns {spec} for a real PowerPoint chart, or {why} when a picture is safer.
  function chartSpec(inst) {
    const option = inst.getOption(),
      model = inst.getModel(),
      list = model.getSeries().filter((series) => !model.isSeriesFiltered(series)); // legend-hidden series stay hidden
    const types = [...new Set(list.map((series) => series.subType))];
    if (!list.length)
      return {
        why: 'no visible series',
      };
    if (list.every((series) => !series.getData().count()))
      return {
        why: 'no data',
      };
    if (types.length > 1)
      return {
        why: `mixed types (${types.join(', ')})`,
      };
    const type = types[0];
    if (!['line', 'bar', 'pie', 'scatter'].includes(type))
      return {
        why: `${type} has no simple PowerPoint chart`,
      };
    if (option.visualMap?.length)
      return {
        why: 'uses a colour scale',
      };
    const has = (markKind) => list.some((series) => series.get([markKind, 'data'])?.length);
    if (has('markLine') || has('markArea') || has('markPoint'))
      return {
        why: 'has limit lines or marks that PowerPoint would lose',
      };
    const color = (series, itemIndex) => {
      const seriesData = series.getData(),
        visualStyle =
          (itemIndex == null ? seriesData.getVisual('style') : seriesData.getItemVisual(itemIndex, 'style')) || {};
      const paint = visualStyle.fill && visualStyle.fill !== 'none' ? visualStyle.fill : visualStyle.stroke;
      return typeof paint === 'string' ? paint : null;
    };
    const clean = (value) => (typeof value === 'number' && Number.isFinite(value) ? value : null);
    if (type === 'pie') {
      if (list.length > 1)
        return {
          why: 'several pies in one chart',
        };
      const seriesData = list[0].getData(),
        dim = seriesData.mapDimension('value');
      const idx = [...Array(seriesData.count()).keys()];
      return {
        spec: {
          type,
          doughnut: parseFloat([].concat(list[0].get('radius'))[1] ? [].concat(list[0].get('radius'))[0] : 0) > 0,
          categories: idx.map((itemIndex) => seriesData.getName(itemIndex)),
          series: [
            {
              name: list[0].name,
              values: idx.map((itemIndex) => clean(seriesData.get(dim, itemIndex))),
              colors: idx.map((itemIndex) => color(list[0], itemIndex)),
            },
          ],
        },
      };
    }
    if (list.some((series) => series.coordinateSystem?.type !== 'cartesian2d'))
      return {
        why: 'not on ordinary axes',
      };
    if ((option.yAxis?.length || 0) > 1 && (option.xAxis?.length || 0) >= 1)
      return {
        why: 'has a second axis',
      };
    if ((option.xAxis?.length || 0) > 1)
      return {
        why: 'has a second axis',
      };
    const xAxisType = option.xAxis[0].type,
      yAxisType = option.yAxis[0].type;
    if (xAxisType === 'log' || yAxisType === 'log')
      return {
        why: 'uses a log scale',
      };
    const range = (axisName) => {
      const scale = model.getComponent(axisName, 0).axis.scale,
        extent = scale.getExtent(),
        ticks = scale.getTicks().map((tick) => tick.value ?? tick);
      const step = ticks.length > 2 ? +(ticks[2] - ticks[1]).toPrecision(10) : null;
      return {
        min: extent[0],
        max: extent[1],
        step,
      };
    };
    if (type === 'scatter') {
      if (xAxisType !== 'value' || yAxisType !== 'value')
        return {
          why: 'scatter without two number axes',
        };
      return {
        spec: {
          type,
          x: range('xAxis'),
          y: range('yAxis'),
          series: list.map((series) => {
            const seriesData = series.getData();
            return {
              name: series.name,
              color: color(series),
              points: [...Array(seriesData.count()).keys()].map((itemIndex) => [
                seriesData.get(seriesData.mapDimension('x'), itemIndex),
                seriesData.get(seriesData.mapDimension('y'), itemIndex),
              ]),
            };
          }),
        },
      };
    }
    if ((xAxisType === 'category') === (yAxisType === 'category'))
      return {
        why: `${xAxisType}/${yAxisType} axes`,
      };
    const cat = xAxisType === 'category' ? 'x' : 'y',
      val = cat === 'x' ? 'y' : 'x';
    const labels = model.getComponent(cat + 'Axis', 0).getCategories();
    const maps = list.map((series) => {
      const seriesData = series.getData(),
        valuesByOrdinal = new Map();
      for (let itemIndex = 0; itemIndex < seriesData.count(); itemIndex++)
        valuesByOrdinal.set(
          seriesData.get(seriesData.mapDimension(cat), itemIndex),
          clean(seriesData.get(seriesData.mapDimension(val), itemIndex)),
        );
      return valuesByOrdinal;
    });
    const ords = [...new Set(maps.flatMap((valuesByOrdinal) => [...valuesByOrdinal.keys()]))].sort(
      (left, right) => left - right,
    );
    const stacks = list.map((series) => series.get('stack') || null),
      stacked = stacks.every((stackName) => stackName && stackName === stacks[0]);
    if (!stacked && stacks.some(Boolean))
      return {
        why: 'partly stacked',
      };
    if (type === 'line' && stacked)
      return {
        why: 'stacked lines',
      };
    return {
      spec: {
        type,
        stacked,
        horizontal: cat === 'y',
        y: range(val + 'Axis'),
        categories: ords.map((ordinal) => String(labels[ordinal])),
        series: list.map((series, seriesIndex) => ({
          name: series.name,
          color: color(series),
          values: ords.map((ordinal) => maps[seriesIndex].get(ordinal) ?? null),
        })),
      },
    };
  }
  function chartNode(element, inst, echarts) {
    const width = element.clientWidth,
      height = element.clientHeight,
      tmp = document.createElement('div');
    tmp.style.cssText = `width:${width}px;height:${height}px`;
    const vectorChart = echarts.init(tmp, null, {
      renderer: 'svg',
      width: width,
      height: height,
    });
    try {
      vectorChart.setOption({
        ...inst.getOption(),
        animation: false,
      });
      const svg = new DOMParser().parseFromString(vectorChart.renderToSVGString(), 'image/svg+xml').documentElement;
      // Invisible helper boxes would otherwise appear as outlines in PowerPoint.
      svg.querySelectorAll('text,tspan').forEach((node) => {
        node.removeAttribute('stroke');
        node.style.stroke = '';
      }); // text halos double up in PowerPoint
      svg.querySelectorAll('rect,path').forEach((node) => {
        const noFill =
          node.getAttribute('fill') === 'none' ||
          node.getAttribute('fill') === 'transparent' ||
          node.getAttribute('fill-opacity') === '0';
        const noLine =
          !node.getAttribute('stroke') ||
          node.getAttribute('stroke') === 'none' ||
          node.getAttribute('stroke-width') === '0';
        if (noLine) node.removeAttribute('stroke');
        if (noFill && noLine) node.remove();
      });
      return document.importNode(svg, true);
    } catch (renderError) {
      const img = new Image(width, height); // picture fallback
      img.src = inst.getDataURL({
        pixelRatio: 2,
        backgroundColor: 'transparent',
      });
      return img;
    } finally {
      vectorChart.dispose();
    }
  }
  function gridTable(element, api, view) {
    const all = [];
    for (let rowIndex = 0; rowIndex < api.getDisplayedRowCount(); rowIndex++)
      all.push(api.getDisplayedRowAtIndex(rowIndex));
    const domRow = [...element.querySelectorAll('.ag-row[row-index]')].find(
      (rowElement) => all[+rowElement.getAttribute('row-index')],
    );
    let rows = [];
    if (domRow) {
      const zero = box(domRow).top - all[+domRow.getAttribute('row-index')].rowTop; // screen position of row 0
      const pixelRange = api.getVerticalPixelRange();
      const top = Math.max(zero + pixelRange.top, view.top),
        bottom = Math.min(zero + pixelRange.bottom, view.bottom);
      const slack = (rowNode) => rowNode.rowHeight * 0.1; // a row counts as visible when at most 10% of it is cut off
      rows = all
        .map((rowNode, rowIndex) => ({
          rowNode,
          rowIndex,
        }))
        .filter(
          ({ rowNode }) =>
            zero + rowNode.rowTop >= top - slack(rowNode) &&
            zero + rowNode.rowTop + rowNode.rowHeight <= bottom + slack(rowNode),
        );
    }
    const gridBox = box(element);
    const cols = api.getAllDisplayedColumns().filter((column) => {
      const headerCell = element.querySelector(`.ag-header-cell[col-id="${CSS.escape(column.getColId())}"]`);
      if (!headerCell) return false;
      const headerBox = box(headerCell),
        mid = (headerBox.left + headerBox.right) / 2;
      return mid > gridBox.left && mid < gridBox.right;
    });
    const line0 = colours(domRow || element).line,
      widths = cols.map((column) => column.getActualWidth());
    const table = document.createElement('table');
    table.style.cssText = `width:${Math.min(
      gridBox.width,
      widths.reduce((total, columnWidth) => total + columnWidth, 0),
    )}px;border-collapse:collapse;table-layout:fixed;font-family:${getComputedStyle(element).fontFamily}`;
    const cell = (tag, text, ref, rowHeight, extra) => {
      const cellElement = document.createElement(tag),
        refStyle = ref && getComputedStyle(ref);
      const right =
        ref &&
        (/ag-right-aligned/.test(ref.className) || refStyle.textAlign === 'right' || refStyle.textAlign === 'end');
      const line = 16,
        pad = Math.max(2, Math.floor((rowHeight - line - 1) / 2));
      // Real padding keeps the row height; a CSS height alone is lost in PowerPoint.
      cellElement.style.cssText = `padding:${pad}px 12px;line-height:${line}px;font-size:13px;text-align:${right ? 'right' : 'left'};border-bottom:1px solid ${line0};color:${refStyle ? refStyle.color : '#222'};font-weight:${refStyle && +refStyle.fontWeight >= 600 ? 700 : tag === 'th' ? 700 : 400};${refStyle && refStyle.backgroundColor !== 'rgba(0, 0, 0, 0)' ? `background:${refStyle.backgroundColor};` : ''}${extra || ''}`;
      cellElement.textContent = text ?? '';
      return cellElement;
    };
    const head = document.createElement('tr');
    const names = cols.map((column) =>
      api.getDisplayNameForColumn
        ? api.getDisplayNameForColumn(column, null)
        : column.getColDef().headerName || column.getColId(),
    );
    const headerHeight = element.querySelector('.ag-header')?.clientHeight || 34;
    cols.forEach((column, columnIndex) =>
      head.append(
        cell(
          'th',
          names[columnIndex],
          element.querySelector(`.ag-header-cell[col-id="${CSS.escape(column.getColId())}"]`),
          headerHeight,
          `width:${widths[columnIndex]}px;box-sizing:border-box;`,
        ),
      ),
    );
    table.append(document.createElement('thead'));
    table.firstChild.append(head);
    const body = document.createElement('tbody');
    table.append(body);
    const out = rows.map(({ rowNode, rowIndex }) => {
      const tableRow = document.createElement('tr');
      const vals = cols.map((column) => {
        const ref = element.querySelector(
          `.ag-row[row-index="${rowIndex}"] [col-id="${CSS.escape(column.getColId())}"]`,
        );
        const val = api.getCellValue
          ? api.getCellValue({
              rowNode: rowNode,
              colKey: column,
              useFormatter: true,
            })
          : ref?.textContent;
        const text = val == null ? '' : String(val);
        tableRow.append(cell('td', text, ref, rowNode.rowHeight));
        return text;
      });
      body.append(tableRow);
      return vals;
    });
    return {
      table: table,
      info: {
        columns: names,
        rows: out,
        first: rows.length ? rows[0].rowIndex + 1 : 0,
        last: rows.length ? rows.at(-1).rowIndex + 1 : 0,
        total: all.length,
      },
    };
  }
  async function build(cfg = {}) {
    const minVisible = cfg.minVisible ?? 0.9;
    const echarts = cfg.libs?.echarts || window.echarts,
      agGridLibrary = window.agGrid;
    const viewWidth = document.documentElement.clientWidth,
      viewHeight = window.innerHeight;
    const screen = {
      top: 0,
      left: 0,
      right: viewWidth,
      bottom: viewHeight,
    };
    const view = cfg.scroller
      ? cut(box(resolveElement(cfg.scroller)), screen)
      : {
          ...screen,
        };
    const header = cfg.header && resolveElement(cfg.header);
    if (header && !cfg.scroller && box(header).bottom > 0) view.top = Math.max(view.top, box(header).bottom); // sticky header covers cards
    const manifest = {
      width: viewWidth,
      height: viewHeight,
      filters: {},
      tables: [],
      charts: [],
      included: [],
      skipped: [],
      warnings: [],
    };
    const slide = document.createElement('div');
    slide.className = 'slide-view';
    const background =
      cfg.background ||
      [cfg.scroller && resolveElement(cfg.scroller), document.body, document.documentElement]
        .filter(Boolean)
        .map((element) => getComputedStyle(element).backgroundColor)
        .find((colour) => colour !== 'rgba(0, 0, 0, 0)') ||
      '#ffffff';
    slide.style.cssText = `position:absolute;left:0;top:0;width:${viewWidth}px;height:${viewHeight}px;overflow:hidden;background:${background};z-index:2147483000`;
    const place = (src, node) => {
      const sourceBox = box(src);
      node.style.position = 'absolute';
      node.style.margin = '0';
      node.style.boxSizing = 'border-box';
      node.style.inset = 'auto';
      node.style.left = sourceBox.left + 'px';
      node.style.top = sourceBox.top + 'px';
      node.style.width = sourceBox.width + 'px';
      node.style.height = sourceBox.height + 'px';
      slide.append(node);
    };
    for (const element of document.querySelectorAll('select, input, textarea'))
      if (isField(element) && box(element).width && fieldText(element)) {
        const label =
          element.labels?.[0]?.textContent ||
          element.getAttribute('aria-label') ||
          element.placeholder ||
          element.previousElementSibling?.textContent ||
          element.name ||
          element.id ||
          'field';
        manifest.filters[label.trim().slice(0, 60)] = fieldText(element);
      }
    const cards = [...document.querySelectorAll(cfg.cards)].filter((card) => !card.closest('.slide-view'));
    if (!cards.length) throw new Error(`No cards match "${cfg.cards}"`);
    for (const card of cards) {
      const cardBox = box(card),
        title = (card.querySelector('h1,h2,h3,h4')?.textContent || card.innerText || '')
          .trim()
          .split('\n')[0]
          .slice(0, 60);
      if (!cardBox.width || !cardBox.height) continue;
      const seen =
        Math.max(0, Math.min(cardBox.bottom, view.bottom) - Math.max(cardBox.top, view.top)) /
        Math.min(cardBox.height, view.bottom - view.top);
      if (seen < minVisible) {
        if (seen > 0)
          manifest.skipped.push({
            title,
            visible: +seen.toFixed(2),
          });
        continue;
      }
      const swaps = [],
        stop = new Set();
      const note = [];
      if (echarts)
        for (const element of [card, ...card.querySelectorAll('[_echarts_instance_]')]) {
          const inst = echarts.getInstanceByDom?.(element);
          if (inst) {
            stop.add(element);
            swaps.push([
              element,
              () => {
                let result;
                try {
                  result =
                    cfg.charts === 'picture'
                      ? {
                          why: 'pictures requested',
                        }
                      : chartSpec(inst);
                } catch (readError) {
                  result = {
                    why: 'could not read its data: ' + readError.message,
                  };
                }
                const chartBox = box(element),
                  chartInfo = {
                    title,
                    colours: colours(card),
                    box: {
                      left: chartBox.left,
                      top: chartBox.top,
                      width: chartBox.width,
                      height: chartBox.height,
                    },
                  };
                manifest.charts.push(
                  result.spec
                    ? {
                        ...chartInfo,
                        native: result.spec,
                      }
                    : {
                        ...chartInfo,
                        picture: result.why,
                      },
                );
                if (!result.spec) return chartNode(element, inst, echarts);
                const gap = document.createElement('div');
                gap.style.cssText = `width:${chartBox.width}px;height:${chartBox.height}px`;
                return gap; // filled later by add_charts.py
              },
            ]);
          }
        }
      for (const root of card.querySelectorAll('.ag-root-wrapper')) {
        const given = cfg.libs?.grids?.find((grid) => resolveElement(grid.el)?.contains(root));
        const element = given ? resolveElement(given.el) : root;
        let api = given?.api;
        for (
          let ancestor = root;
          !api && ancestor && ancestor !== card.parentElement;
          ancestor = ancestor.parentElement
        )
          api = agGridLibrary?.getGridApi?.(ancestor);
        if (!api) {
          manifest.warnings.push(`Grid in "${title}" has no API: pass libs.grids`);
          continue;
        }
        stop.add(element);
        swaps.push([
          element,
          () => {
            const grid = gridTable(root, api, view);
            manifest.tables.push({
              title,
              ...grid.info,
            });
            if (!grid.info.rows.length) manifest.warnings.push(`Grid in "${title}" has no visible rows`);
            note.push(grid.info);
            return grid.table;
          },
        ]);
      }
      const canvases = [...card.querySelectorAll('canvas')].filter(
        (canvas) => ![...stop].some((replaced) => replaced.contains(canvas)),
      );
      canvases.forEach((canvas) => {
        stop.add(canvas);
        swaps.push([
          canvas,
          () => {
            const image = new Image(canvas.clientWidth, canvas.clientHeight);
            image.src = canvas.toDataURL();
            return image;
          },
        ]);
      });
      if (canvases.length) manifest.warnings.push(`"${title}" has a canvas that is not ECharts: exported as a picture`);
      // Mark, copy, then swap by path so nested wrappers keep their layout.
      swaps.forEach(([element], swapIndex) => element.setAttribute('data-sv', swapIndex));
      const copy = copyStyled(card, stop);
      swaps.forEach(([element, make], swapIndex) => {
        const spot = copy.matches?.(`[data-sv="${swapIndex}"]`) ? copy : copy.querySelector(`[data-sv="${swapIndex}"]`);
        element.removeAttribute('data-sv');
        const node = make();
        if (spot.tagName === 'CANVAS') spot.replaceWith(node);
        else spot.replaceChildren(node);
      });
      // Ordinary tables in cards taller than the screen: keep visible rows only.
      const src = [...card.querySelectorAll('table')],
        dst = [...copy.querySelectorAll('table')];
      if (!stop.size)
        src.forEach((table, tableIndex) =>
          [...table.rows].forEach((row, rowIndex) => {
            const rowBox = box(row);
            if (row.closest('tbody') && (rowBox.top < view.top - 1 || rowBox.bottom > view.bottom + 1))
              dst[tableIndex].rows[rowIndex].dataset.drop = 1;
          }),
        );
      copy.querySelectorAll('[data-drop]').forEach((row) => row.remove());
      const heading = copy.querySelector('h1,h2,h3,h4');
      if (heading && note.length && cfg.rowNote !== false)
        heading.append(
          !note[0].total
            ? cfg.emptyNote || ' (no rows)'
            : (cfg.rowNote || ' (rows {first}–{last} of {total})')
                .replace('{first}', note[0].first)
                .replace('{last}', note[0].last)
                .replace('{total}', note[0].total),
        );
      place(card, copy);
      manifest.included.push(title);
    }
    if (header) {
      place(header, copyStyled(header, new Set()));
      manifest.included.unshift(header.innerText.trim().split('\n')[0]);
    }
    await Promise.all([...slide.querySelectorAll('img')].map((image) => image.decode?.().catch(() => {})));
    return {
      slide,
      manifest,
    };
  }
  window.SlideView = {
    build,
  };
})();
