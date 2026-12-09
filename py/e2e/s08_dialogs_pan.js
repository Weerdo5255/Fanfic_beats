// Story dialog engine and model lists, engines dialog on top of the story dialog, Enter in the story dialog,
// a notch click, drag to pan, and no sideways scroll on a phone (adapted from the old t2, t8, t11 checks).
const L = require('./lib');
const t = new L.T('s08 dialogs and pan');

(async () => {
  await L.ctl('/start', { fresh: true });
  await L.launch();
  const pg = await L.open(t);
  const opts = sel => pg.$$eval(sel + ' option', os => os.map(o => o.value));
  const isOpen = id => pg.$eval(id, d => d.open);

  // the model picked for one engine is not carried into another engine's list
  await pg.click('#bNew');
  await pg.fill('#dsName', 'Dialog test'); await pg.fill('#dsStoryTitle', 'Grey Rock'); await pg.fill('#dsText', L.ORIG);
  await pg.selectOption('#dsEngSel', 'ollama');
  await pg.waitForFunction(() => [...$('#dsModel').options].some(o => o.value === 'mock-llm:8b'));
  await pg.selectOption('#dsModel', 'mock-llm:8b');
  await pg.selectOption('#dsEngSel', 'api');
  await pg.waitForTimeout(400);
  const apiOpts = await opts('#dsModel');
  t.check(!apiOpts.includes('mock-llm:8b') && await pg.inputValue('#dsModel') === '', 'switching Ollama to API does not carry the Ollama model', apiOpts);
  await pg.selectOption('#dsEngSel', 'ollama'); await pg.waitForTimeout(400);
  t.check(!/^claude/.test(await pg.inputValue('#dsModel')), 'and back again the Ollama list has no Claude model', await pg.inputValue('#dsModel'));

  // Engine settings from inside the story dialog keeps the story dialog and its text
  await pg.click('#dsEngNote [data-act="engines"]');
  await pg.waitForFunction(() => $('#dlgEng').open);
  t.check(await isOpen('#dlgStory'), 'engines opens on top of the story dialog');
  await pg.keyboard.press('Escape'); await pg.waitForTimeout(300);
  t.check(!(await isOpen('#dlgEng')) && await isOpen('#dlgStory') && (await pg.inputValue('#dsText')) === L.ORIG, 'closing engines leaves the story dialog with its text');

  // Enter in a text field does not close the story dialog
  await pg.focus('#dsStoryTitle'); await pg.keyboard.press('Enter'); await pg.waitForTimeout(200);
  t.check(await isOpen('#dlgStory'), 'Enter in the story title keeps the dialog open');
  await pg.click('#fStory .dlg-h button[value="cancel"]'); await pg.waitForTimeout(200);
  t.check(!(await isOpen('#dlgStory')), 'Close shuts the story dialog');
  t.check(await pg.evaluate(() => P.sample), 'cancelling made no project');

  // a notch (hidden detail beat) zooms in and selects its beat
  const z0 = await pg.evaluate(() => ui.zoom);
  await pg.click('#map .tick[data-k^="c|"] >> nth=0', { force: true });
  await pg.waitForTimeout(500);
  const after = await pg.evaluate(() => ({ zoom: ui.zoom, sel: ui.sel, ticks: document.querySelectorAll('#map .tick').length, title: $('#detail .dtit') && $('#detail .dtit').textContent }));
  t.check(after.zoom > z0 && after.sel && after.sel.t === "c" && /^d/.test(after.sel.id), 'clicking a notch zooms in and selects the detail beat', after);
  t.check(after.title && after.title.length > 3, 'the detail panel shows the beat', after.title);

  // drag to pan
  for (let i = 0; i < 3; i++) await pg.click('#zIn');
  const box = await pg.$eval('#mapWrap', w => { const r = w.getBoundingClientRect(); return { x: r.left + 600, y: r.top + 140 }; });
  const sl0 = await pg.$eval('#mapWrap', w => w.scrollLeft);
  await pg.mouse.move(box.x, box.y); await pg.mouse.down(); await pg.mouse.move(box.x - 300, box.y, { steps: 6 }); await pg.mouse.up();
  const sl1 = await pg.$eval('#mapWrap', w => w.scrollLeft);
  t.check(sl1 > sl0 + 200, 'dragging the map pans it', { sl0, sl1 });

  // a phone: no sideways scroll of the page, at fit and zoomed in
  await pg.setViewportSize({ width: 390, height: 844 }); await pg.waitForTimeout(400);
  t.check(!(await pg.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)), 'no sideways page scroll at 390 px (zoomed)');
  await pg.click('#zFit').catch(() => pg.keyboard.press('0')); await pg.waitForTimeout(300);
  t.check(!(await pg.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)), 'no sideways page scroll at 390 px (fit)');
  // title block layout at 720 and 390 (old t8, t9): the name sits above the finding without overlap
  for (const w of [1280, 720, 390]) {
    await pg.setViewportSize({ width: w, height: 900 }); await pg.waitForTimeout(300);
    const m = await pg.evaluate(() => { const a = $('#pname').getBoundingClientRect(), f = $('#finding').getBoundingClientRect(); return { h: Math.round(a.height), gap: Math.round(f.top - a.bottom) }; });
    t.check(m.h > 0 && m.gap >= 0 && m.gap < 40, `title and finding laid out at ${w} px`, m);
  }

  // a job that ends before the answer that queued it arrives is still announced (the answer held back 1.5 s)
  await pg.setViewportSize({ width: 1280, height: 900 });
  await pg.route('**/api/projects', async r => {
    if (r.request().method() !== 'POST') return r.continue();
    const res = await r.fetch(); await L.sleep(1500); await r.fulfill({ response: res });
  });
  await L.clearToasts(pg);
  const evs = [];
  await pg.exposeFunction('__ev', x => evs.push(x));
  await pg.evaluate(() => { const o = onJobEnded; onJobEnded = d => { __ev(d.job.id); o(d); }; });
  await L.newProject(pg, { name: 'Early end', eng: 'quick' });
  const late = await L.waitToast(pg, /^Analysed “The Grey Rock Light”/, 10000).catch(e => null);
  t.check(late && evs.length === 2, 'a new project\'s analysis that ended before its answer is announced (from the stream, then when claimed)', { late, evs, toasts: await L.toasts(pg) });
  await L.sleep(300);
  t.eq((await L.toasts(pg)).filter(x => /^Analysed/.test(x)).length, 1, 'and only once');
  await pg.unroute('**/api/projects');

  t.eq(pg.errors, [], 'no console errors');
  await L.browser.close();
  t.done();
})().catch(async e => { console.log('CRASH', e); t.check(false, 'script ran', e.message); try { await L.browser.close(); } catch (_) { } t.done(); });
