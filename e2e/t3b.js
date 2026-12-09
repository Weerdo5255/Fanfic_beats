const { chromium } = require('playwright');
const U = 'http://127.0.0.1:8788/';
const src = require('fs').readFileSync(__dirname + '/t1.js', 'utf8');
const grab = n => { const s = src.indexOf('const ' + n + ' = `') + n.length + 10; return src.slice(s, src.indexOf('`', s)); };
const ORIG = grab('ORIG'), FIC = grab('FIC'), FIC2 = grab('FIC2');
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext({ viewport: { width: 1280, height: 900 } });
  const pg = await ctx.newPage();
  const errs = []; const watch = (p, n) => { p.on('pageerror', e => errs.push(n + ' pageerror ' + e.message)); p.on('console', m => { if (m.type() === 'error') errs.push(n + ' console ' + m.text()); }); };
  watch(pg, 'A');
  await pg.goto(U); await pg.waitForTimeout(1200);
  const rows = async p => (p || pg).$$eval('#jpList .jrow', rs => rs.map(r => r.querySelector('b').textContent + ' | ' + r.querySelector('.jst').textContent));
  await pg.click('#bNew'); await pg.fill('#dsName', 'Slow test'); await pg.fill('#dsStoryTitle', 'Grey Rock'); await pg.fill('#dsText', ORIG);
  await pg.selectOption('#dsEngSel', 'ollama'); await pg.click('#dsGo'); await pg.waitForTimeout(200);
  for (const [t, x] of [['Tam Rows Out', FIC], ['Ivy', FIC2]]) { await pg.click('#bAddFic'); await pg.fill('#dsStoryTitle', t); await pg.fill('#dsText', x); await pg.click('#dsGo'); await pg.waitForTimeout(150); }
  await pg.waitForTimeout(800);
  console.log('pill:', await pg.textContent('#jobL'));
  await pg.click('#bJobs'); await pg.waitForTimeout(200);
  console.log('rows0', await rows());
  console.log('dyn', await pg.$$eval('[data-jdyn]', ds => ds.map(d => d.textContent)));
  await pg.click('#jpPause'); await pg.waitForTimeout(200);
  console.log('paused btn:', await pg.textContent('#jpPause'), '| note:', await pg.textContent('#jpNote'));
  const pg2 = await ctx.newPage(); watch(pg2, 'B'); await pg2.goto(U); await pg2.waitForTimeout(1200);
  await pg2.click('#bJobs'); await pg2.waitForTimeout(200);
  console.log('tab2 rows', await rows(pg2), '| tab2 note', await pg2.textContent('#jpNote'));
  for (const r of await pg2.$$('#jpList .jrow')) if ((await r.textContent()).includes('Ivy')) { const c = await r.$('[data-jact="cancel"]'); if (c) await c.click(); }
  await pg2.waitForTimeout(400);
  console.log('after cancel in tab2 (tab1 view)', await rows());
  for (let i = 0; i < 80; i++) { const s = await rows(); if (!s.some(x => /Running/i.test(x))) break; await pg.waitForTimeout(250); }
  console.log('while paused', await rows());
  await pg.click('#jpPause'); await pg.waitForTimeout(600);
  console.log('resumed', await rows());
  await pg.waitForTimeout(700);
  console.log('before close dyn', await pg.$$eval('[data-jdyn]', ds => ds.map(d => d.textContent).filter(Boolean)));
  await pg.close();
  await pg2.waitForTimeout(1500);
  console.log('tab2 after leader closed', await rows(pg2), '|', await pg2.textContent('#jpNote'));
  for (let i = 0; i < 120; i++) { const s = await rows(pg2); if (!s.some(x => /Running|Queued|Waiting/i.test(x))) break; await pg2.waitForTimeout(300); }
  console.log('tab2 final', await rows(pg2));
  await pg2.click('#jpClose');
  console.log('tiles', await pg2.$$eval('.tile', ts => ts.map(t => t.textContent.slice(0, 60))));
  await pg2.click('#bJobs');
  for (const r of await pg2.$$('#jpList .jrow')) { const t = await r.textContent(); if (t.includes('Ivy') && /Stopped|Cancel/.test(t)) { const rb = await r.$('[data-jact="retry"]'); if (rb) await rb.click(); } }
  await pg2.waitForTimeout(300); console.log('after retry', await rows(pg2)); for (let i = 0; i < 160; i++) { const s = await rows(pg2); if (!s.some(x => /Running|Queued|Waiting/i.test(x))) break; await pg2.waitForTimeout(300); } console.log('after retry finished', await rows(pg2));
  await pg2.click('#jpClose'); await pg2.selectOption('#projSel', 'example'); await pg2.waitForTimeout(300);
  for (let i = 0; i < 160; i++) { const n = await pg2.$eval('#jobsBadge', x => x.hidden ? 0 : +x.textContent); if (!n) break; await pg2.waitForTimeout(300); }
  await pg2.click('#bJobs'); await pg2.waitForTimeout(200);
  console.log('done rows, other project open', await rows(pg2), '| open btns', await pg2.$$eval('[data-jact="open"]', x => x.length));
  const ob = await pg2.$('[data-jact="open"]'); if (ob) { await ob.click(); await pg2.waitForTimeout(400); }
  console.log('project now', await pg2.$eval('#projSel', s => s.selectedOptions[0].textContent));
  console.log('tiles', await pg2.$$eval('.tile', ts => ts.map(t => t.textContent.slice(0, 60))));
  console.log('ERRORS', errs); await b.close();
})();
