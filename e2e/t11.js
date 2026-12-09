// Checks the page fixes from the second review: N31, N32, N39-N47.
const { chromium } = require('playwright');
const fs = require('fs');
const U = 'http://127.0.0.1:8788/';
const ORIG = fs.readFileSync(__dirname + '/t1.js', 'utf8').match(/const ORIG = `([^`]*)`/)[1];
const FIC = fs.readFileSync(__dirname + '/t1.js', 'utf8').match(/const FIC = `([^`]*)`/)[1];
let fails = 0;
const ok = (c, m, x) => { console.log((c ? 'PASS ' : 'FAIL ') + m + (x !== undefined ? ': ' + JSON.stringify(x) : '')); if (!c) fails++; };
const hook = ctx => ctx.route(U, async route => {
  const r = await route.fetch(); let h = await r.text();
  h = h.replace('if (hot && hot.ready) hot.ready(start);', 'window.T = { get SRV() { return SRV; }, defEng, get zoom() { return ui.zoom; }, zoomTo };\nif (hot && hot.ready) hot.ready(start);');
  await route.fulfill({ response: r, body: h });
});
const post = (pg, path, body) => pg.evaluate(async ([p, b]) => (await fetch(p, { method: 'POST', headers: { 'x-cbm': '1', 'content-type': 'application/json' }, body: JSON.stringify(b) })).json(), [path, body]);
const cfg = pg => pg.evaluate(async () => (await fetch('/api/config', { headers: { 'x-cbm': '1' } })).json());
const opts = (pg, sel) => pg.$$eval(sel + ' option', os => os.map(o => o.value));
const isOpen = (pg, id) => pg.$eval(id, d => d.open);
const waitFor = async (fn, ms = 15000) => { const t = Date.now(); while (Date.now() - t < ms) { if (await fn()) return true; await new Promise(r => setTimeout(r, 150)); } return false; };

(async () => {
  const b = await chromium.launch();
  const errs = [];
  const mk = async (route) => { const ctx = await b.newContext({ viewport: { width: 1280, height: 900 }, acceptDownloads: true }); await hook(ctx); if (route) await route(ctx); const pg = await ctx.newPage(); pg.on('pageerror', e => errs.push('pageerror ' + e.message)); pg.on('console', m => { if (m.type() === 'error') errs.push('console ' + m.text()); }); return { ctx, pg }; };
  const { pg } = await mk();
  await pg.goto(U); await pg.waitForTimeout(1500);
  const c0 = await cfg(pg);

  // N39: the model picked for one engine is not carried into another engine's list
  await pg.click('#bNew'); await pg.waitForTimeout(200);
  await pg.fill('#dsName', 'Dialog test'); await pg.fill('#dsStoryTitle', 'Grey Rock'); await pg.fill('#dsText', ORIG);
  await pg.selectOption('#dsEngSel', 'ollama'); await pg.waitForTimeout(400);
  await pg.selectOption('#dsModel', 'mock-llm:1b');
  await pg.selectOption('#dsEngSel', 'api'); await pg.waitForTimeout(400);
  const apiOpts = await opts(pg, '#dsModel');
  ok(!apiOpts.includes('mock-llm:1b') && await pg.$eval('#dsModel', s => s.value) === '', 'N39 switching Ollama -> API does not carry the Ollama model', apiOpts);
  await pg.selectOption('#dsEngSel', 'ollama'); await pg.waitForTimeout(400);
  ok(await pg.$eval('#dsModel', s => s.value) !== 'claude-opus-5-5', 'N39 and back again', await pg.$eval('#dsModel', s => s.value));

  // N41: Engine settings from inside the story dialog keeps the story dialog and its text
  await pg.click('#dsEngNote [data-act="engines"]'); await pg.waitForTimeout(600);
  ok(await isOpen(pg, '#dlgEng') && await isOpen(pg, '#dlgStory'), 'N41 engines opens on top of the story dialog');
  await pg.keyboard.press('Escape'); await pg.waitForTimeout(300);
  ok(!(await isOpen(pg, '#dlgEng')) && await isOpen(pg, '#dlgStory') && (await pg.$eval('#dsText', t => t.value)) === ORIG, 'N41 closing engines leaves the story dialog with its text');

  // N43 (story): Enter in a text field does not close the story dialog
  await pg.focus('#dsStoryTitle'); await pg.keyboard.press('Enter'); await pg.waitForTimeout(200);
  ok(await isOpen(pg, '#dlgStory'), 'N43 Enter in the story title keeps the dialog open');

  // N45 (same session): the auto engine follows the default; an explicit pick stays
  ok(!(await pg.$eval('#dsEngSel', s => 'auto' in s.dataset)), 'N45 an explicit pick clears the auto flag');
  await pg.click('#fStory .dlg-h button[value="cancel"]'); await pg.waitForTimeout(200);

  // N40: the engine form is refilled with what .env holds after the re-check, and Test does not write old values back
  await post(pg, '/api/settings', { ollama: { model: 'mock-llm:1b' } });       // changed behind the page's back
  await pg.click('#t-sources'); await pg.waitForTimeout(200);
  await pg.click('#tabBody [data-act="engines"]');
  await waitFor(async () => (await pg.textContent('#engMsg')) === '' && await pg.$('#eoModel'));
  ok(await pg.$eval('#eoModel', i => i.value) === 'mock-llm:1b', 'N40 the form shows the re-read model', await pg.$eval('#eoModel', i => i.value));
  await pg.click('[data-etest="ollama"]');
  await waitFor(async () => /^[✓✗]/.test(await pg.textContent('#etOllama')));
  ok((await cfg(pg)).ollama.model === 'mock-llm:1b', 'N40 Test did not write the old model back', (await cfg(pg)).ollama.model);

  // N43 (engines): Enter in a field saves and keeps the dialog open
  await pg.fill('#eoConc', '2'); await pg.focus('#eoConc'); await pg.keyboard.press('Enter');
  await waitFor(async () => /Saved to \.env\./.test(await pg.textContent('#engMsg')));
  ok(await isOpen(pg, '#dlgEng') && (await cfg(pg)).ollama.concurrency === 2, 'N43 Enter saves and the dialog stays open', { open: await isOpen(pg, '#dlgEng'), msg: await pg.textContent('#engMsg'), conc: (await cfg(pg)).ollama.concurrency });

  // N44: Test after an edit shows its result next to the button
  await pg.fill('#eoConc', String(c0.ollama.concurrency || 1));
  await pg.click('[data-etest="ollama"]');
  const shown = await waitFor(async () => /^[✓✗]/.test(await pg.textContent('#etOllama')));
  ok(shown && (await cfg(pg)).ollama.concurrency === (c0.ollama.concurrency || 1), 'N44 Test after an edit saves and shows the result', await pg.textContent('#etOllama'));
  await post(pg, '/api/settings', { ollama: { model: c0.ollama.model } });
  await pg.click('#fEng .dlg-h button[value="cancel"]'); await pg.waitForTimeout(300);

  // N42: a one-click Analyse button runs the engine on its label, even if the default changed since it was drawn
  await pg.click('#bNew'); await pg.waitForTimeout(200);
  await pg.fill('#dsName', 'Button test'); await pg.fill('#dsStoryTitle', 'Grey Rock'); await pg.fill('#dsText', ORIG);
  await pg.click('#dsSave'); await pg.waitForTimeout(800);
  await pg.click('#t-scores').catch(() => {});
  const btn = await pg.$('#mapWrap [data-act="analyse"][data-eng]');
  const lbl = btn ? await btn.evaluate(x => ({ eng: x.dataset.eng, model: x.dataset.model, text: x.textContent })) : null;
  ok(!!lbl && lbl.eng === await pg.evaluate(() => T.defEng()), 'N42 the map button carries its engine', lbl);
  await pg.evaluate(() => localStorage.setItem('cbm:engine', 'quick'));
  await btn.click(); await pg.waitForTimeout(500);
  const toast1 = await pg.textContent('#toast');
  ok(lbl && lbl.eng !== 'quick' && !/Quick/.test(toast1), 'N42 clicking it after the default changed still uses the labelled engine', toast1);
  await pg.evaluate(() => localStorage.removeItem('cbm:engine'));

  // N47: plural toast
  for (const t of ['Fic one', 'Fic two']) {
    await pg.click('#t-sources'); await pg.waitForTimeout(200);
    await pg.click('#tabBody [data-act="addfic"]'); await pg.waitForTimeout(200);
    await pg.fill('#dsStoryTitle', t); await pg.fill('#dsText', FIC); await pg.click('#dsSave'); await pg.waitForTimeout(600);
  }
  await pg.click('#t-sources'); await pg.waitForTimeout(200);
  await pg.click('#tabBody [data-act="queueall"]'); await pg.waitForTimeout(800);
  const toast2 = await pg.textContent('#toast');
  ok(/^2 analyses queued/.test(toast2), 'N47 plural reads "analyses"', toast2);

  // N46: Ollama with no model chosen is not the default engine
  const d46 = await pg.evaluate(() => { const o = T.SRV.cfg.ollama, m = o.model; localStorage.setItem('cbm:engine', 'ollama'); localStorage.removeItem('cbm:model:ollama'); o.model = ''; const d = T.defEng(); o.model = m; const d2 = T.defEng(); localStorage.removeItem('cbm:engine'); return [d, d2]; });
  ok(d46[0] !== 'ollama' && d46[1] === 'ollama', 'N46 no model -> not the default; with a model -> default', d46);

  // N32: slow Ctrl+wheel input near 50% still zooms
  await pg.selectOption('#projSel', 'example'); await pg.waitForTimeout(400);
  await pg.evaluate(() => T.zoomTo(0.5)); await pg.waitForTimeout(200);
  const z = await pg.evaluate(async () => { const w = document.getElementById('mapWrap'), r = w.getBoundingClientRect(); for (let i = 0; i < 60; i++) { w.dispatchEvent(new WheelEvent('wheel', { deltaY: -0.3, ctrlKey: true, clientX: r.left + 300, clientY: r.top + 100, bubbles: true, cancelable: true })); await new Promise(res => requestAnimationFrame(() => requestAnimationFrame(res))); } return T.zoom; });
  ok(z > 0.515 && z < 0.53, 'N32 60 small wheel steps from 50% add up (expect about 0.523)', z);

  // N31: when the browser refuses a large canvas, PNG export falls back to a smaller one instead of saving "null"
  await pg.evaluate(() => { T.zoomTo(8); const g = HTMLCanvasElement.prototype.getContext; HTMLCanvasElement.prototype.getContext = function (...a) { return this.width * this.height > 16777216 ? null : g.apply(this, a); }; });
  await pg.waitForTimeout(300);
  await pg.click('#bExport'); const [dl] = await Promise.all([pg.waitForEvent('download', { timeout: 20000 }), pg.click('[data-x="png"]')]);
  const p = await dl.path(); const buf = fs.readFileSync(p);
  const isPng = buf.slice(1, 4).toString() === 'PNG'; const W = buf.readUInt32BE(16), H = buf.readUInt32BE(20);
  ok(isPng && W * H <= 16777216, 'N31 PNG export fits a 16.7 M pixel canvas limit', { isPng, W, H });
  // and when no canvas works at all, it says so instead of saving a broken file
  await pg.evaluate(() => { HTMLCanvasElement.prototype.getContext = () => null; });
  let dl2 = null; pg.once('download', d => { dl2 = d; });
  await pg.evaluate(() => { window.toasts = []; new MutationObserver(() => window.toasts.push(document.getElementById('toast').textContent)).observe(document.getElementById('toast'), { childList: true, characterData: true, subtree: true }); });
  await pg.click('#bExport'); await pg.click('[data-x="png"]'); await pg.waitForTimeout(1500);
  const toast3 = await pg.evaluate(() => window.toasts);
  ok(!dl2 && toast3.some(t => /too large to export as PNG.*export SVG/.test(t)), 'N31 an impossible canvas shows a message, no download', toast3);

  // N45: a story dialog opened before the first probe answers moves to the default engine once it does
  const { pg: pg2 } = await mk(ctx => ctx.route('**/api/config*', async r => { await new Promise(res => setTimeout(res, 3000)); await r.continue(); }));
  await pg2.goto(U); await pg2.waitForTimeout(400);
  await pg2.click('#bNew'); await pg2.waitForTimeout(200);
  const before = await pg2.$eval('#dsEngSel', s => s.value);
  await pg2.waitForTimeout(6000);
  const after = await pg2.$eval('#dsEngSel', s => s.value), def = await pg2.evaluate(() => T.defEng());
  ok(after === def && def !== 'quick', 'N45 the engine follows the default once the server answers', { before, after, def, model: await pg2.$eval('#dsModel', s => ({ dis: s.disabled, v: s.value, n: s.options.length })) });

  console.log('ERRORS', errs.filter(e => !/Failed to load resource/.test(e)));
  console.log(fails ? `${fails} FAILED` : 'ALL PASSED');
  await b.close();
})().catch(e => { console.error(e); process.exit(1); });
