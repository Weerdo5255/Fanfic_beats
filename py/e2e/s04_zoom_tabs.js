// Zoom with the buttons, the slider, the keys (+ = - _ 0) and Ctrl+wheel; P20-P22 keyboard cases; the zoom kept in
// localStorage; the five tabs (scores, matrix, characters, analysis, sources) with the hash; tooltip; detail strip;
// keyboard selection with Enter.
const L = require('./lib');

const zoom = pg => pg.evaluate(() => ui.zoom);
const centrePos = pg => pg.evaluate(() => { const w = $('#mapWrap'), g = ui.mapGeo; return (w.scrollLeft + w.clientWidth / 2 - g.L) / g.plotW * 100; });
const centreOn = (pg, k) => pg.evaluate(k => { const w = $('#mapWrap'), r = $(`#mapWrap [data-k="${k}"]`).getBoundingClientRect(); w.scrollLeft += r.left - w.getBoundingClientRect().left - w.clientWidth / 2; }, k);
const box = (pg, k) => pg.evaluate(k => { const r = $(`#mapWrap [data-k="${k}"]`).getBoundingClientRect(); return { left: r.left, right: r.right, x: r.left + r.width / 2 }; }, k);

(async () => {
  const t = new L.T('s04 zoom, keys, tabs');
  await L.ctl('/start', { fresh: true });
  await L.launch();
  let pg = await L.open(t);
  // buttons
  await pg.click('#zIn'); t.eq(await zoom(pg), 1.5, 'zoom in button: 150%');
  t.check(/^150% · /.test(await pg.textContent('#zLvl')), 'zoom label follows', await pg.textContent('#zLvl'));
  await pg.click('#zIn'); t.eq(await zoom(pg), 2, 'zoom in again: 200%');
  t.check(/Every beat, down to small details/.test(await pg.textContent('#zLvl')), 'small details shown at 200%', await pg.textContent('#zLvl'));
  const nDetail = await pg.$$eval('#map [data-k^="c|d"]', x => x.filter(n => !n.classList.contains('tick')).length);
  t.check(nDetail > 0, 'detail beats drawn as stations at 200%', nDetail);
  await pg.click('#zOut'); await pg.click('#zOut'); await pg.click('#zOut');
  t.eq(await zoom(pg), 0.5, 'zoom out to 50%');
  t.check(/Major beats only/.test(await pg.textContent('#zLvl')), 'major only at 50%', await pg.textContent('#zLvl'));
  t.check(await pg.$eval('#zOut', b => b.disabled), 'zoom out disabled at the minimum', '');
  await pg.click('#zFit'); t.eq(await zoom(pg), 1, 'fit: 100%');
  // slider
  await pg.$eval('#zRange', r => { r.value = '2'; r.dispatchEvent(new Event('input', { bubbles: true })); });
  t.eq(await zoom(pg), 4, 'slider value 2 gives 400%');
  t.check(await pg.evaluate(() => $('#mapWrap').scrollWidth > $('#mapWrap').clientWidth * 2), 'map wider than its view at 400%', '');
  // keys
  await pg.evaluate(() => { zoomTo(1); document.activeElement.blur(); });
  await pg.keyboard.press('+'); t.eq(await zoom(pg), 1.5, '+ zooms in');
  await pg.keyboard.press('='); t.eq(await zoom(pg), 2, '= zooms in');
  await pg.keyboard.press('-'); t.eq(await zoom(pg), 1.5, '- zooms out');
  await pg.keyboard.press('_'); t.eq(await zoom(pg), 1, '_ zooms out');
  await pg.keyboard.press('='); await pg.keyboard.press('0'); t.eq(await zoom(pg), 1, '0 resets');
  // keys are ignored while typing
  await pg.focus('#pname'); await pg.keyboard.press('='); t.eq(await zoom(pg), 1, '= in the name field does not zoom');
  await pg.evaluate(() => document.activeElement.blur());
  // Ctrl+wheel over the map zooms around the pointer; a plain wheel does not
  const wr = await pg.$eval('#mapWrap', n => { const r = n.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + 60 }; });
  await pg.mouse.move(wr.x, wr.y);
  await pg.mouse.wheel(0, 200); await L.sleep(100);
  t.eq(await zoom(pg), 1, 'a plain wheel does not zoom');
  await pg.keyboard.down('Control');
  for (let i = 0; i < 4; i++) { await pg.mouse.wheel(0, -200); await L.sleep(60); }
  await pg.keyboard.up('Control');
  await L.sleep(100);
  const zw = await zoom(pg);
  t.check(zw > 2 && zw <= 12, 'Ctrl+wheel up zooms in', zw);
  await pg.keyboard.down('Control');
  for (let i = 0; i < 12; i++) { await pg.mouse.wheel(0, 200); await L.sleep(40); }
  await pg.keyboard.up('Control'); await L.sleep(100);
  t.eq(await zoom(pg), 0.5, 'Ctrl+wheel down stops at 50%');
  // the zoom is kept for the next load
  await pg.evaluate(() => zoomTo(3));
  await L.reload(pg);
  t.eq(await zoom(pg), 3, 'zoom kept across a reload (cbm:zoom)');

  // P20: the focused beat is the anchor only while it is in view
  await pg.evaluate(() => zoomTo(3));
  await pg.focus('#mapWrap [data-k="c|e10"]');
  await pg.evaluate(() => { $('#mapWrap').scrollLeft += 1500; });
  let pos = await centrePos(pg);
  await pg.keyboard.press('=');
  t.eq(await zoom(pg), 4, 'P20: = zooms to 400%');
  t.check(Math.abs(await centrePos(pg) - pos) < 0.5, 'P20: with the beat scrolled away the view centre stays', [pos, await centrePos(pg)]);
  await pg.evaluate(() => zoomTo(3));
  await centreOn(pg, 'c|e10');
  await pg.focus('#mapWrap [data-k="c|e10"]');
  let x = (await box(pg, 'c|e10')).x;
  await pg.keyboard.press('=');
  t.check(Math.abs((await box(pg, 'c|e10')).x - x) <= 2, 'P20: with the beat in view it stays put', [x, (await box(pg, 'c|e10')).x]);
  // P21: Tab to a hidden-beat notch, zoom out: the notch keeps a visible focus ring
  await pg.evaluate(() => { zoomTo(2); $('#mapWrap').scrollLeft = 0; });
  await pg.focus('#zFit');
  let found = false;
  for (let i = 0; i < 80 && !found; i++) { await pg.keyboard.press('Tab'); found = await pg.evaluate(() => document.activeElement.dataset && document.activeElement.dataset.k === 'c|d1'); }
  t.check(found, 'P21: Tab reaches c|d1', '');
  await pg.keyboard.press('-');
  t.eq(await zoom(pg), 1.5, 'P21: - zooms out to 150%');
  t.check(await pg.evaluate(() => document.activeElement.matches('g.st.tick')), 'P21: focus stays on the notch', await pg.evaluate(() => document.activeElement.outerHTML.slice(0, 120)));
  t.eq(await pg.evaluate(() => getComputedStyle(document.activeElement.querySelector('circle')).strokeWidth), '3px', 'P21: the notch shows a 3px ring');
  // Enter on a focused beat selects it and keeps focus
  await pg.evaluate(() => zoomTo(1));
  await pg.focus('#mapWrap [data-k="c|e5"]');
  await pg.keyboard.press('Enter');
  await L.sleep(50);
  t.check(await pg.evaluate(() => ui.sel && ui.sel.id === 'e5' && document.activeElement.dataset.k === 'c|e5'), 'Enter selects the focused beat and keeps focus', await pg.evaluate(() => ui.sel));
  t.eq(await pg.textContent('#detail .dnum'), String(await pg.evaluate(() => canonNum('e5'))), 'detail strip shows the number of e5');
  // tooltip on hover
  const bb = await pg.$eval('#mapWrap .st:not(.tick)[data-k="c|e10"]', n => { const r = n.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; });
  await pg.mouse.move(bb.x, bb.y);
  const n10 = await pg.evaluate(() => canonNum('e10'));
  t.check(await pg.isVisible('#tip') && (await pg.textContent('#tip b')).startsWith(n10 + '. '), 'tooltip names the hovered beat', await pg.textContent('#tip'));
  await pg.mouse.move(5, 5);
  // a fic beat
  const fk = await pg.evaluate(() => `f|fa|${P.stories.fa.an.events[2].id}`);
  await pg.click(`#mapWrap [data-k="${fk}"]`);
  t.check(/Against the original/.test(await pg.textContent('#detail')), 'fic beat detail', '');
  t.eq(await pg.evaluate(() => ui.fic), 'fa', 'clicking a fic beat selects its fic');

  // P22 on a narrow page
  const pn = await L.open(t, { viewport: { width: 420, height: 900 } });
  await pn.evaluate(() => zoomTo(2));
  await centreOn(pn, 'c|d5');
  await pn.focus('#mapWrap [data-k="c|d5"]');
  await pn.keyboard.press('0');
  t.eq(await zoom(pn), 1, 'P22: 0 goes to 100%');
  const b5 = await box(pn, 'c|d5');
  const w = await pn.evaluate(() => { const r = $('#mapWrap').getBoundingClientRect(); return { left: r.left, right: r.right, sl: $('#mapWrap').scrollLeft, L: ui.mapGeo.L }; });
  const left = w.left + (w.sl > 4 ? w.L : 0);
  t.check(left <= b5.left && b5.right <= w.right, 'P22: the focused beat stays in view, right of the lane names', { b5, w });
  await pn.evaluate(() => { zoomTo(2); $('#mapWrap').scrollLeft = 400; document.activeElement.blur(); });
  await pn.keyboard.press('0');
  t.eq(await pn.evaluate(() => [ui.zoom, $('#mapWrap').scrollLeft]), [1, 0], 'P22: no beat focused: 0 scrolls back to the start');
  await L.shot(pn, 's04-narrow', { fullPage: true });

  // tabs
  pg = await L.open(t, { url: L.U + '#matrix' });
  t.eq(await pg.evaluate(() => ui.tab), 'matrix', 'hash opens the matrix tab');
  t.check(await pg.$$eval('#tabBody table tr', r => r.length) > 10, 'matrix table rows', '');
  for (const tab of ['scores', 'matrix', 'characters', 'analysis', 'sources']) {
    await pg.click('#t-' + tab);
    t.eq(await pg.evaluate(() => [ui.tab, location.hash]), [tab, '#' + tab], `tab ${tab} selected and in the hash`);
    t.eq(await pg.getAttribute('#t-' + tab, 'aria-selected'), 'true', `tab ${tab} aria-selected`);
    const txt = await pg.textContent('#tabBody');
    t.check(txt.length > 200, `tab ${tab} has content`, txt.slice(0, 100));
    await L.shot(pg, 's04-tab-' + tab, { fullPage: true });
  }
  await pg.evaluate(() => { location.hash = '#characters'; });
  await pg.waitForFunction(() => ui.tab === 'characters');
  t.check(true, 'hashchange switches the tab', '');
  // tile click: scores tab for that fic
  await pg.click('.tile >> nth=2');
  t.eq(await pg.evaluate(() => [ui.tab, ui.fic]), ['scores', 'fc'], 'tile opens the scores tab of its fic');
  t.check(!pg.errors.length && !pn.errors.length, 'no console errors', [pg.errors, pn.errors]);
  await L.browser.close();
  t.done();
})().catch(e => { console.error(e); process.exitCode = 2; if (L.browser) L.browser.close(); });
