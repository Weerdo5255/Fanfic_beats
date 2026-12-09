// Migration from the browser version: the JavaScript version (fix3, Node server) runs on the same address first and
// stores two projects in IndexedDB plus engine and queue choices in localStorage; then the Python program takes the
// address. The page offers to import the projects (banner), imports them, and hands over the choices once.
// Also: Dismiss; the page opened from file://; the start message when the program does not answer.
const L = require('./lib');
const { spawn } = require('child_process');
const path = require('path');

const FIX3 = '/home/user/fanfic_fix3/server.mjs';
const ENVDIR = '/tmp/claude-0/s/774633803909/scratchpad/py/work/INTEGRATION2/fix3env';

function startNode(port) {
  const env = { ...process.env, NO_PROXY: '127.0.0.1' };
  for (const k of Object.keys(env)) if (/^(ANTHROPIC_|OLLAMA_)|_proxy$|_PROXY$/i.test(k)) delete env[k];
  const p = spawn('node', [FIX3, '--port', String(port), '--env', path.join(ENVDIR, '.env')], { env, stdio: ['ignore', 'pipe', 'pipe'] });
  return new Promise((res, rej) => { let out = ''; p.stdout.on('data', d => { out += d; if (/is running at/.test(out)) res(p); }); p.on('exit', c => rej(new Error('node exited ' + c + out))); });
}

(async () => {
  const t = new L.T('s07 migration, file://, start message');
  await L.ctl('/stop', {});
  await L.launch();
  const ctx = await L.browser.newContext({ locale: 'en-US', timezoneId: 'UTC', viewport: { width: 1280, height: 900 } });
  await ctx.route(/^https?:\/\/(?!127\.0\.0\.1[:/])/, r => r.abort());

  // ---- the browser version on the same address
  const node = await startNode(9590);
  const old = await ctx.newPage();
  old.on('pageerror', e => t.check(false, 'browser version: no page error', e.message));
  await old.goto(L.U);
  // the browser version keeps its state in a block: only the page itself can be read
  await old.waitForFunction(() => /^Example project/.test(document.querySelector('#status').textContent) && document.querySelectorAll('#map .st').length > 0, null, { timeout: 15000 });
  await old.waitForTimeout(1500);    // its engine probe
  // project 1: quick analysis, a fanfic
  await old.click('#bNew');
  await old.fill('#dsName', 'Old project one'); await old.fill('#dsStoryTitle', 'The Grey Rock Light'); await old.fill('#dsText', L.ORIG);
  await old.selectOption('#dsEngSel', 'quick');
  await old.click('#dsGo');
  await old.waitForFunction(() => [...document.querySelectorAll('#projSel option')].some(o => o.selected && o.textContent === 'Old project one') && document.querySelectorAll('#map .st').length > 3, null, { timeout: 15000 });
  await old.click('#bAddFic');
  await old.fill('#dsStoryTitle', 'Tam Rows Out'); await old.fill('#dsText', L.FIC);
  await old.selectOption('#dsEngSel', 'ollama');
  await old.waitForTimeout(300);
  await old.click('#dsGo');
  await old.waitForFunction(() => document.querySelector('.tile .big'), null, { timeout: 30000 });
  // the queue settings of the browser version
  await old.click('#bJobs');
  await old.selectOption('#jpConc', '3');
  await old.click('#jpClose');
  // project 2 (not analysed)
  await old.click('#bNew');
  await old.fill('#dsName', 'Old project two'); await old.fill('#dsStoryTitle', 'Second story'); await old.fill('#dsText', 'A short text about a lighthouse keeper.');
  await old.click('#dsSave');
  await old.waitForFunction(() => [...document.querySelectorAll('#projSel option')].some(o => o.selected && o.textContent === 'Old project two'));
  await old.waitForTimeout(1500);     // its save timer
  const ls = await old.evaluate(() => ({ engine: localStorage.getItem('cbm:engine'), mo: localStorage.getItem('cbm:model:ollama'), conc: localStorage.getItem('cbm:qconc') }));
  t.check(ls.engine === 'ollama' && ls.conc === '3', 'browser version stored its choices', ls);
  const nOld = await old.evaluate(() => new Promise(r => { const q = indexedDB.open('canon-beat-mapper'); q.onsuccess = () => { const db = q.result; const c = db.transaction('projects').objectStore('projects').count(); c.onsuccess = () => { r(c.result); db.close(); }; }; }));
  t.eq(nOld, 2, 'browser version stored two projects in IndexedDB');
  await old.close();
  node.kill('SIGINT');
  await new Promise(r => node.on('exit', r));

  // ---- the Python program on the same address, with an empty data folder
  t.check((await L.ctl('/start', { fresh: true })).ok, 'Python program started', '');
  const pg = await L.open(t, { ctx });
  await pg.waitForFunction(() => !$('#migBanner').hidden, null, { timeout: 10000 });
  t.eq(await pg.textContent('#migText'), '2 projects from the browser version are stored in this browser.', 'banner text');
  await L.shot(pg, 's07-banner');
  // the choices were handed over once and removed
  await pg.waitForFunction(() => localStorage.getItem('cbm:engine') === null && localStorage.getItem('cbm:qconc') === null, null, { timeout: 10000 });
  const cfg = await L.api('GET', '/api/config');
  t.eq([cfg.data.prefs.engine, cfg.data.prefs.models.ollama], ['ollama', ls.mo || ''], 'engine choice moved to the program');
  await pg.waitForFunction(() => JQ.conc === 3);
  t.check(true, 'queue concurrency moved to the program (3)', '');
  // import them
  await pg.click('#migGo');
  const imp = await L.waitToast(pg, /^Imported /, 20000);
  t.eq(imp, 'Imported 2 projects.', 'import toast');
  t.check(await pg.isHidden('#migBanner'), 'banner hidden after the import', '');
  t.eq(await pg.evaluate(() => localStorage.getItem('cbm:migrated')), '1', 'migrated flag set');
  await pg.waitForFunction(() => projList.length === 2);
  const names = await pg.evaluate(() => projList.map(p => p.name).sort());
  t.eq(names, ['Old project one', 'Old project two'], 'both projects listed');
  // open the first and check its content came across
  const p1 = await pg.evaluate(() => projList.find(p => p.name === 'Old project one').id);
  await pg.selectOption('#projSel', p1);
  await pg.waitForFunction(id => P.id === id, p1);
  const v = await pg.evaluate(() => ({ nf: P.ficIds.length, an: !!orig().an, fan: !!P.stories[P.ficIds[0]].an, sc: !!SC[P.ficIds[0]], eng: P.stories[P.ficIds[0]].engine }));
  t.eq(v, { nf: 1, an: true, fan: true, sc: true, eng: 'ollama' }, 'imported project keeps analyses and scores');
  const txt = await L.api('GET', `/api/projects/${p1}/stories/${await pg.evaluate(() => P.originalId)}/text?client=0123456789abcdef0123456789abcdef`);
  t.check(txt.status === 200 && txt.data.text === L.ORIG, 'imported text intact', txt.status);
  // the next load does not offer the banner again
  await L.reload(pg);
  await L.sleep(800);
  t.check(await pg.isHidden('#migBanner'), 'no banner after migrating', '');
  // Dismiss on another profile
  const ctx2 = await L.browser.newContext({ locale: 'en-US', viewport: { width: 1280, height: 900 } });
  const q = await ctx2.newPage();
  await q.goto(L.U);
  await q.evaluate(() => new Promise(r => { const o = indexedDB.open('canon-beat-mapper', 2); o.onupgradeneeded = () => o.result.createObjectStore('projects', { keyPath: 'id' }); o.onsuccess = () => { const db = o.result; const tx = db.transaction('projects', 'readwrite'); tx.objectStore('projects').put({ id: 'pjunk1', name: 'Broken', stories: 5 }); tx.oncomplete = () => { db.close(); r(); }; }; }));
  await q.reload();
  await q.waitForFunction(() => !$('#migBanner').hidden, null, { timeout: 10000 });
  t.eq(await q.textContent('#migText'), '1 project from the browser version is stored in this browser.', 'one-project banner text');
  await q.evaluate(() => { window.__t = []; const o = toast; toast = (m, e) => { __t.push(m); o(m, e); }; });
  await q.click('#migGo');
  await q.waitForFunction(() => __t.length);
  t.eq(await q.evaluate(() => __t[0]), 'Imported 0 of 1 projects. The others could not be read.', 'a broken record is reported');
  // Dismiss
  await q.evaluate(() => localStorage.removeItem('cbm:migrated'));
  await q.reload();
  await q.waitForFunction(() => !$('#migBanner').hidden, null, { timeout: 10000 });
  await q.click('#migNo');
  t.check(await q.isHidden('#migBanner') && await q.evaluate(() => localStorage.getItem('cbm:migrated') === '1'), 'Dismiss hides and remembers', '');
  // a browser without the old database: nothing created
  const ctx3 = await L.browser.newContext();
  const r3 = await ctx3.newPage();
  await r3.goto(L.U);
  await r3.waitForFunction(() => typeof JQ !== 'undefined' && JQ.seq >= 0, null, { timeout: 10000 });
  await L.sleep(500);
  const dbs = await r3.evaluate(() => indexedDB.databases ? indexedDB.databases().then(d => d.map(x => x.name)) : []);
  t.eq(dbs, [], 'no database created when there was none');
  t.check(await r3.isHidden('#migBanner'), 'no banner without old projects', '');

  // ---- file://
  const f = await L.open(t, { url: 'file:///home/user/cbm_py/canon_beat_mapper/web/index.html', ready: false });
  await f.waitForFunction(() => !$('#startMsg').hidden);
  const sm = await f.textContent('#startMsg');
  t.check(/runs as a small program on your computer/.test(sm) && /python -m canon_beat_mapper/.test(sm) && /http:\/\/127\.0\.0\.1:8787\//.test(sm), 'file:// shows the start message', sm);
  t.check(await f.isHidden('#startRetry'), 'no Try again from a file', '');
  await L.shot(f, 's07-file');
  // the program does not answer: start message with Try again
  const g = await L.open(t, { url: null });
  await g.route('**/api/config', r => r.abort());
  await g.goto(L.U);
  await g.waitForFunction(() => !$('#startMsg').hidden);
  t.check(await g.isVisible('#startRetry'), 'Try again shown when the program does not answer', '');
  await g.unroute('**/api/config');
  await g.click('#startRetry');
  await g.waitForFunction(() => typeof P !== 'undefined' && P && SRV.on);
  t.check(await g.isHidden('#startMsg'), 'Try again reloads into the app', '');
  t.check(!pg.errors.length, 'no console errors', pg.errors);
  await L.browser.close();
  t.done();
})().catch(e => { console.error(e); process.exitCode = 2; if (L.browser) L.browser.close(); });
