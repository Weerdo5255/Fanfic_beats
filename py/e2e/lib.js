// Shared helpers for the browser walkthrough of the Python port (integrator, part 2).
// The lab (lab.py) must be running: program on 9590, mocks on 9591/9592, control on 9593.
const { chromium } = require('playwright');
const path = require('path');
const fs = require('fs');

const U = 'http://127.0.0.1:9590/';
const CTL = 'http://127.0.0.1:9593';
const OUT = path.join(__dirname, 'out');
fs.mkdirSync(OUT, { recursive: true });

const ORIG = `Mara Vell runs the lighthouse on Grey Rock with her brother Tam. A storm wrecks a ship on the reef and Mara rows out to save the only survivor, a stranger called Ivo who says he is a cartographer. Tam distrusts him and searches his bag, finding maps of the island's caves marked with crosses. Mara confronts Ivo, who admits he is hunting a smuggler's hoard that his father died looking for. She decides to help him because the lighthouse is failing and they need money. Tam secretly warns the harbour master, Odile, who sends men to watch the rock. In the caves Mara and Ivo find the hoard, but also the bones of Ivo's father, killed by the smugglers. Odile arrives and reveals she was the smugglers' leader all along; she wants the hoard for herself. Tam, horrified, turns on Odile and helps Mara and Ivo escape through a flooded tunnel. Odile drowns when the tide rises. Mara uses the treasure to repair the lighthouse, Ivo stays to map the coast, and Tam becomes the new harbour master.`;
const FIC = `In this version Tam is the one who rows out in the storm and saves Ivo, a stranger who claims to be a cartographer. Mara distrusts him and finds his maps of the caves. Ivo confesses he is looking for the hoard that killed his father. Tam agrees to help him for the money. Mara goes to Odile the harbour master for advice, and Odile tells her the smugglers are long gone. In the caves Tam and Ivo find nothing but the bones of Ivo's father. Odile follows them and holds them at gunpoint, but Mara has already called the coastguard, who arrest Odile. There is no treasure; Ivo buries his father and leaves on the next boat, and Mara and Tam keep the lighthouse running.`;
const FIC2 = `Mara Vell keeps the Grey Rock light alone after her brother leaves for the city. One winter night she pulls a half-drowned woman, Ivy, from a wreck. Ivy is a treasure hunter with maps of the caves. They fall in love while searching. Odile the harbour master tries to buy the lighthouse to get at the caves. Mara refuses. In the caves they find the hoard and the bones of Ivy's mother. Odile confesses to the old murder and is taken away. Mara and Ivy restore the lighthouse together.`;

async function ctl(p, body) {
  const r = await fetch(CTL + p, body === undefined ? {} : { method: 'POST', body: JSON.stringify(body), headers: { 'content-type': 'application/json' } });
  const t = await r.text();
  try { return JSON.parse(t); } catch (e) { return t; }
}
// a request to the program, as the page makes it
async function api(method, p, body) {
  const opt = { method, headers: { 'x-cbm': '1' } };
  if (body !== undefined) { opt.body = typeof body === 'string' ? body : JSON.stringify(body); opt.headers['content-type'] = 'application/json'; }
  const r = await fetch(U.replace(/\/$/, '') + p, opt);
  const t = await r.text();
  let data; try { data = JSON.parse(t); } catch (e) { data = t; }
  return { status: r.status, data, headers: Object.fromEntries(r.headers) };
}

class T {
  constructor(name) { this.name = name; this.n = 0; this.fails = []; this.t0 = Date.now(); }
  check(cond, what, detail) {
    this.n++;
    if (cond) console.log(`ok   ${what}`);
    else { this.fails.push(`${what}: ${typeof detail === 'string' ? detail : JSON.stringify(detail)}`); console.log(`FAIL ${what}: ${String(typeof detail === 'string' ? detail : JSON.stringify(detail)).slice(0, 800)}`); }
    return !!cond;
  }
  eq(a, b, what) { return this.check(JSON.stringify(a) === JSON.stringify(b), what, { got: a, want: b }); }
  done() {
    console.log(`\n${this.name}: ${this.n - this.fails.length}/${this.n} checks passed in ${((Date.now() - this.t0) / 1000).toFixed(1)} s`);
    for (const f of this.fails) console.log('  FAIL ' + f);
    process.exitCode = this.fails.length ? 1 : 0;
  }
}

const READY = () => typeof P !== 'undefined' && !!P && SRV.on;
const RECORD = () => {
  if (window.__rec) return; window.__rec = true; window.__toasts = [];
  const t = toast; toast = (m, err) => { __toasts.push((err ? 'ERR ' : '') + m); t(m, err); };
};

let browser = null;
async function launch() { browser = await chromium.launch(); return browser; }

// a page in a context of its own (or in ctx); errors: uncaught page errors and console errors (not the blocked fonts)
async function open(t, { url = U, ctx = null, viewport = { width: 1280, height: 900 }, ready = true, record = true, offlineFonts = true } = {}) {
  if (!ctx) {
    ctx = await browser.newContext({ locale: 'en-US', timezoneId: 'UTC', viewport, acceptDownloads: true });
    if (offlineFonts) await ctx.route(/^https?:\/\/(?!127\.0\.0\.1[:/])/, r => r.abort());
  }
  const page = await ctx.newPage();
  page.setDefaultTimeout(15000);
  page.errors = [];
  page.on('pageerror', e => { page.errors.push('pageerror ' + e.message); t.check(false, 'no uncaught page error', e.message + '\n' + (e.stack || '')); });
  page.on('console', m => { if (m.type() === 'error' && !/fonts\.(googleapis|gstatic)|ERR_FAILED|net::ERR|^Failed to load resource: the server responded with a status of (4\d\d)/.test(m.text() + JSON.stringify(m.location()))) page.errors.push('console ' + m.text()); });
  if (url) {
    await page.goto(url);
    if (ready) { await page.waitForFunction(READY); if (record) await page.evaluate(RECORD); }
  }
  return page;
}
async function reload(page) { await page.reload(); await page.waitForFunction(READY); await page.evaluate(RECORD); }
const toasts = page => page.evaluate(() => window.__toasts.slice());
const clearToasts = page => page.evaluate(() => { window.__toasts.length = 0; });
async function waitToast(page, re, timeout = 15000) {
  const src = re.source, flags = re.flags;
  try { await page.waitForFunction(([s, f]) => window.__toasts.some(x => new RegExp(s, f).test(x)), [src, flags], { timeout }); }
  catch (e) { e.message += '\ntoasts: ' + JSON.stringify(await toasts(page)) + '\njobs: ' + JSON.stringify(await page.evaluate(() => JQ.jobs.map(j => [j.kind, j.status, j.eng, j.error]))); throw e; }
  return (await toasts(page)).find(x => re.test(x));
}
const sleep = ms => new Promise(r => setTimeout(r, ms));
const state = page => page.evaluate(() => ({ pid: P && P.id, sample: P && P.sample, rev: P && P.rev, name: P && P.name, status: $('#status').textContent, nf: P ? P.ficIds.length : 0, undo: undoAvail, jobs: JQ.jobs.map(j => ({ id: j.id, kind: j.kind, status: j.status, stitle: j.stitle, eng: j.eng })) }));
// wait until no job of the open project is unfinished (the program's list as the page has it)
async function waitJobsIdle(page, timeout = 30000) {
  await page.waitForFunction(() => JQ.jobs.length && JQ.jobs.every(j => !['queued', 'running', 'waiting'].includes(j.status)), null, { timeout });
}
async function newProject(page, { name = 'Lighthouse test', title = 'The Grey Rock Light', text = ORIG, eng = 'quick', analyse = true, model = null } = {}) {
  await page.click('#bNew');
  await page.fill('#dsName', name); await page.fill('#dsStoryTitle', title); await page.fill('#dsText', text);
  await page.selectOption('#dsEngSel', eng);
  if (model != null) { await page.waitForFunction(m => [...$('#dsModel').options].some(o => o.value === m), model); await page.selectOption('#dsModel', model); }
  const before = await page.evaluate(() => P.id);
  await page.click(analyse ? '#dsGo' : '#dsSave');
  await page.waitForFunction(b => P.id !== b && !$('#dlgStory').open, before);
  return page.evaluate(() => P.id);
}
async function addFic(page, { title, text, eng = 'quick', analyse = true, author = '' }) {
  await page.click('#bAddFic');
  await page.fill('#dsStoryTitle', title); await page.fill('#dsAuthor', author); await page.fill('#dsText', text);
  await page.selectOption('#dsEngSel', eng);
  const n = await page.evaluate(() => P.ficIds.length);
  await page.click(analyse ? '#dsGo' : '#dsSave');
  await page.waitForFunction(n => P.ficIds.length > n && !$('#dlgStory').open, n);
  return page.evaluate(() => P.ficIds[P.ficIds.length - 1]);
}
async function shot(page, name, opts = {}) { const p = path.join(OUT, name + '.png'); await page.screenshot({ path: p, ...opts }); return p; }

module.exports = { U, CTL, OUT, ORIG, FIC, FIC2, ctl, api, T, READY, RECORD, launch, open, reload, toasts, clearToasts, waitToast, sleep, state, waitJobsIdle, newProject, addFic, shot, get browser() { return browser; } };
