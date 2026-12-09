const { chromium } = require('playwright');
const U = 'http://127.0.0.1:8788/';
const src = require('fs').readFileSync(__dirname + '/t1.js', 'utf8');
const grab = n => { const s = src.indexOf('const ' + n + ' = `') + n.length + 10; return src.slice(s, src.indexOf('`', s)); };
const ORIG = grab('ORIG'), FIC = grab('FIC'), FIC2 = grab('FIC2');
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext({ viewport: { width: 1280, height: 900 } });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push('pageerror ' + e.message)); pg.on('console', m => { if (m.type() === 'error') errs.push('console ' + m.text()); });
  await pg.goto(U); await pg.waitForTimeout(1200);
  const rows = async () => pg.$$eval('#jpList .jrow', rs => rs.map(r => r.querySelector('b').textContent + ' | ' + r.querySelector('.jst').textContent));
  const waitIdle = async (max = 200) => { for (let i = 0; i < max; i++) { const n = await pg.$eval('#jobsBadge', x => x.hidden ? 0 : +x.textContent); if (!n) return; await pg.waitForTimeout(300); } console.log('TIMEOUT waiting'); };
  await pg.click('#bNew'); await pg.fill('#dsName', 'Reload test'); await pg.fill('#dsStoryTitle', 'Grey Rock'); await pg.fill('#dsText', ORIG);
  await pg.selectOption('#dsEngSel', 'ollama'); await pg.click('#dsGo'); await pg.waitForTimeout(200);
  await pg.click('#bAddFic'); await pg.fill('#dsStoryTitle', 'Tam Rows Out'); await pg.fill('#dsText', FIC); await pg.click('#dsGo');
  await waitIdle();
  // stop a running job, then retry it
  await pg.click('#bAddFic'); await pg.fill('#dsStoryTitle', 'Ivy'); await pg.fill('#dsText', FIC2); await pg.click('#dsGo'); await pg.waitForTimeout(900);
  console.log('pill', await pg.textContent('#jobL'), '| stop visible', await pg.isVisible('#jobStop'));
  await pg.click('#jobStop'); await pg.waitForTimeout(400);
  await pg.click('#bJobs'); console.log('after stop', await rows());
  await pg.click('#jpList .jrow.cancelled [data-jact="retry"]'); await pg.waitForTimeout(300);
  console.log('after retry', await rows());
  await pg.click('#jpClose');
  // switch to another project while it runs, then reload the page mid-job
  await pg.selectOption('#projSel', 'example'); await pg.waitForTimeout(700);
  console.log('pill on other project', await pg.textContent('#jobL'));
  await pg.reload(); await pg.waitForTimeout(1500);
  console.log('after reload project', await pg.$eval('#projSel', s => s.selectedOptions[0].textContent), '| badge', await pg.textContent('#jobsBadge'));
  await pg.click('#bJobs'); console.log('rows after reload', await rows());
  await pg.click('#jpClose');
  await waitIdle();
  await pg.click('#bJobs'); await pg.waitForTimeout(200);
  console.log('final', await rows(), '| open btns', await pg.$$eval('[data-jact="open"]', x => x.length));
  console.log('ivy dyn', await pg.$$eval('[data-jdyn]', ds => ds.map(d => d.textContent).filter(Boolean)));
  await pg.click('#jpClose');
  console.log('project now', await pg.$eval('#projSel', s => s.selectedOptions[0].textContent));
  console.log('tiles', await pg.$$eval('.tile', ts => ts.map(t => t.textContent.slice(0, 60))));
  // queue all / compare all again from sources tab
  await pg.click('#t-sources'); await pg.waitForTimeout(200);
  console.log('source buttons', await pg.$$eval('#tabBody [data-act]', bs => [...new Set(bs.map(b => b.dataset.act + ':' + b.textContent.trim()))].slice(0, 14)));
  const rb = await pg.$('#tabBody [data-act="realignall"]'); if (rb) { await rb.click(); await pg.waitForTimeout(300); console.log('realignall pill', await pg.textContent('#jobL')); await waitIdle(); }
  console.log('tiles after compare again', await pg.$$eval('.tile', ts => ts.map(t => t.textContent.slice(0, 60))));
  console.log('ERRORS', errs); await b.close();
})();
