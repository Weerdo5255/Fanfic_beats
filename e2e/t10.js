// Targeted checks for the four review findings: cross-tab saves, leader hand-off, save-before-done, job order.
const { chromium } = require('playwright');
const U = 'http://127.0.0.1:8788/';
const src = require('fs').readFileSync(__dirname + '/t1.js', 'utf8');
const grab = n => { const s = src.indexOf('const ' + n + ' = `') + n.length + 10; return src.slice(s, src.indexOf('`', s)); };
const ORIG = grab('ORIG'), FIC = grab('FIC'), FIC2 = grab('FIC2');
let fails = 0; const ok = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) fails++; };
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext({ viewport: { width: 1280, height: 900 } });
  await ctx.route(U, async route => { const r = await route.fetch(); let h = await r.text();
    h = h.replace('if (hot && hot.ready) hot.ready(start);', 'window.T = { get Q() { return Q; }, get P() { return P; }, idbGet, enqueue: (...a) => enqueue(...a), jobCmd, flushSave, queueSave, jobById, jobLive, bc };\nif (hot && hot.ready) hot.ready(start);');
    await route.fulfill({ response: r, body: h }); });
  const errs = []; const watch = (p, n) => { p.on('pageerror', e => errs.push(n + ' ' + e.message)); p.on('console', m => { if (m.type() === 'error') errs.push(n + ' console ' + m.text()); }); };
  const A = await ctx.newPage(); watch(A, 'A'); await A.goto(U); await A.waitForTimeout(1200);
  const idle = async (pg, max = 300) => { for (let i = 0; i < max; i++) { const n = await pg.evaluate(() => T.Q.jobs.filter(j => ['queued', 'running', 'waiting'].includes(j.status)).length); if (!n) return true; await pg.waitForTimeout(250); } return false; };
  const stored = pg => pg.evaluate(async () => { const r = await T.idbGet(T.P.id); return { rev: r.rev, name: r.name, fics: r.ficIds.map(id => ({ t: r.stories[id].title, an: !!r.stories[id].an, al: !!r.stories[id].al })) }; });
  const view = pg => pg.evaluate(() => { const P = T.P; return { name: P.name, fics: P.ficIds.map(id => ({ t: P.stories[id].title, an: !!P.stories[id].an, al: !!P.stories[id].al })) }; });
  const addFic = async (pg, t, x) => { await pg.click('#bAddFic'); await pg.fill('#dsStoryTitle', t); await pg.fill('#dsText', x); await pg.click('#dsGo'); for (let i = 0; i < 40; i++) { if (await pg.evaluate(t => T.Q.jobs.some(j => j.stitle === t), t)) break; await pg.waitForTimeout(100); } };

  await A.click('#bNew'); await A.fill('#dsName', 'Merge test'); await A.fill('#dsStoryTitle', 'Grey Rock'); await A.fill('#dsText', ORIG);
  await A.selectOption('#dsEngSel', 'ollama'); await A.click('#dsGo'); await idle(A);
  const B = await ctx.newPage(); watch(B, 'B'); await B.goto(U); await B.waitForTimeout(1500);
  ok(await B.evaluate(() => T.P.name) === 'Merge test', 'tab B opened the same project');
  ok(await A.evaluate(() => T.Q.leader) && !(await B.evaluate(() => T.Q.leader)), 'A leads, B follows');

  // 1a. B holds a dialog open (and has a pending edit) while A stores a result; B's later save must keep it
  await B.click('#bAddFic'); await B.waitForTimeout(200);                 // B: dialog open
  await addFic(A, 'Tam Rows Out', FIC); await idle(A);                      // A: analyse + compare, saved
  ok((await stored(A)).fics.some(f => f.t === 'Tam Rows Out' && f.an && f.al), 'result stored by A');
  await B.waitForTimeout(500);
  ok((await view(B)).fics.some(f => f.t === 'Tam Rows Out' && f.an && f.al), 'B merged A\'s result in while its dialog was open');
  await B.keyboard.press('Escape');
  await B.evaluate(() => { T.P.name = 'Merge test (renamed in B)'; T.queueSave(); }); await B.evaluate(() => T.flushSave());
  const s1 = await stored(A);
  ok(s1.name === 'Merge test (renamed in B)' && s1.fics.some(f => f.t === 'Tam Rows Out' && f.an && f.al), 'B\'s save kept A\'s result and wrote B\'s rename: ' + JSON.stringify(s1));
  // a stale save: B edits from a copy that predates A's change (simulate a missed message)
  await B.evaluate(() => { T.bc.onmessage = null; });                       // B stops hearing other tabs
  await addFic(A, 'Ivy', FIC2); await idle(A);
  await B.evaluate(() => { T.P.name = 'Merge test (stale B)'; T.queueSave(); }); const okSave = await B.evaluate(() => T.flushSave());
  const s2 = await stored(A);
  ok(okSave && s2.name === 'Merge test (stale B)' && s2.fics.some(f => f.t === 'Ivy' && f.an && f.al), 'a stale tab\'s save still keeps the other tab\'s new fanfic and result: ' + JSON.stringify(s2));
  ok((await view(B)).fics.some(f => f.t === 'Ivy'), 'and the stale tab now shows it');
  await B.reload(); await B.waitForTimeout(1500);

  // 1b. A (leader) has a dialog open; B adds a fanfic and queues it: the job must find the new text
  await A.click('#bExport'); await A.waitForTimeout(200);
  await addFic(B, 'Late Fic', FIC); await B.waitForTimeout(300);
  await idle(A);
  const lj = await A.evaluate(() => T.Q.jobs.filter(j => j.stitle === 'Late Fic').map(j => j.status + (j.error ? ': ' + j.error : '')));
  ok(lj.length && lj.every(s => s === 'done'), 'job for a fanfic added in another tab ran: ' + JSON.stringify(lj));
  await A.keyboard.press('Escape');
  ok((await view(A)).fics.some(f => f.t === 'Late Fic' && f.an && f.al), 'A shows the other tab\'s fanfic with its result');
  ok((await stored(A)).fics.some(f => f.t === 'Late Fic' && f.an && f.al), 'and it is stored');

  // 4. order: re-analyse the original with 3 analysed fics; their compare jobs get distinct keys right after it
  await A.evaluate(() => T.jobCmd('pause', null, false));
  await A.evaluate(async () => { await T.enqueue('analyse', T.P.originalId, { eng: 'ollama', quiet: true }); });
  await A.waitForTimeout(300); await A.evaluate(() => T.jobCmd('pause', null, true));
  for (let i = 0; i < 200; i++) { if (await A.evaluate(() => !T.Q.jobs.some(j => j.status === 'running'))) break; await A.waitForTimeout(250); }
  const ords = await A.evaluate(() => { const Q = T.Q, jobLive = T.jobLive; const live = Q.jobs.filter(jobLive); const par = Q.jobs.filter(j => j.kind === 'analyse' && j.sid === T.P.originalId).pop(); return { par: par.ord, kids: live.map(j => ({ t: j.stitle, k: j.kind, ord: j.ord })) }; });
  const ks = ords.kids.map(x => x.ord);
  ok(ks.length === 3 && new Set(ks).size === 3 && ks.every(o => o > ords.par), 'compare jobs have distinct keys after the original: ' + JSON.stringify(ords));
  const before = await A.evaluate(() => T.Q.jobs.filter(T.jobLive).map(j => j.stitle));
  await A.evaluate(() => { const lv = T.Q.jobs.filter(T.jobLive); T.jobCmd('down', lv[0].id); });
  const after = await A.evaluate(() => T.Q.jobs.filter(T.jobLive).map(j => j.stitle));
  ok(after[0] === before[1] && after[1] === before[0], 'move down swaps them: ' + before + ' -> ' + after);
  await A.evaluate(() => T.jobCmd('pause', null, false)); await idle(A);

  // 2. hand-off: A cancels a running job and closes at once; B must not run it again
  await A.evaluate(async () => { await T.enqueue('analyse', T.P.ficIds[0], { eng: 'ollama', quiet: true }); });
  for (let i = 0; i < 40; i++) { if (await A.evaluate(() => T.Q.jobs.some(j => j.status === 'running'))) break; await A.waitForTimeout(100); }
  const jid = await A.evaluate(() => { const j = T.Q.jobs.find(j => j.status === 'running'); T.jobCmd('cancel', j.id); return j.id; });
  await A.close();
  await B.waitForTimeout(2500);
  const st = await B.evaluate(id => ({ leader: T.Q.leader, s: (T.jobById(id) || {}).status }), jid);
  ok(st.leader && st.s === 'cancelled', 'after the leader closed straight after a stop, the new leader keeps it stopped: ' + JSON.stringify(st));

  console.log('ERRORS', errs); console.log(fails ? fails + ' FAILED' : 'ALL PASSED');
  await b.close();
})();
