const { chromium } = require('playwright');
const fs = require('fs');
const src = fs.readFileSync(__dirname + '/t1.js', 'utf8');
const grab = n => { const s = src.indexOf('const ' + n + ' = `') + n.length + 10; return src.slice(s, src.indexOf('`', s)); };
const ORIG = grab('ORIG'), FIC = grab('FIC');
(async () => {
  const b = await chromium.launch(); const pg = await (await b.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
  const errs = []; pg.on('pageerror', e => errs.push('pageerror ' + e.message)); pg.on('console', m => { if (m.type() === 'error') errs.push('console ' + m.text()); });
  await pg.goto('http://127.0.0.1:8788/'); await pg.waitForTimeout(1500);
  await pg.click('#bNew'); await pg.fill('#dsName', 'API test'); await pg.fill('#dsStoryTitle', 'Grey Rock'); await pg.fill('#dsText', ORIG);
  console.log('engines', await pg.$$eval('#dsEngSel option', os => os.map(o => o.value + (o.disabled ? '(off)' : '') + ':' + o.textContent)));
  console.log('default', await pg.inputValue('#dsEngSel'));
  await pg.selectOption('#dsEngSel', 'api'); await pg.waitForTimeout(300);
  console.log('api models', await pg.$$eval('#dsModel option', os => os.map(o => o.value + ':' + o.textContent)), '| note', await pg.textContent('#dsEngNote'));
  await pg.check('#dsDeep'); await pg.click('#dsGo'); await pg.waitForTimeout(300);
  await pg.click('#bAddFic'); await pg.fill('#dsStoryTitle', 'Tam Rows Out'); await pg.fill('#dsText', FIC);
  console.log('fic default engine', await pg.inputValue('#dsEngSel')); await pg.click('#dsGo'); await pg.waitForTimeout(600);
  for (let i = 0; i < 100; i++) { const n = await pg.$eval('#jobsBadge', x => x.hidden ? 0 : +x.textContent); if (!n) break; await pg.waitForTimeout(300); }
  await pg.click('#bJobs'); await pg.waitForTimeout(200);
  console.log('rows', await pg.$$eval('#jpList .jrow', rs => rs.map(r => r.textContent.replace(/\s+/g, ' ').slice(0, 170))));
  await pg.click('#jpClose');
  console.log('tiles', await pg.$$eval('.tile', ts => ts.map(t => t.textContent.slice(0, 60))));
  console.log('anth requests:', (fs.readFileSync(__dirname + '/anth.log', 'utf8').match(/\n/g) || []).length);
  console.log('ERRORS', errs); await b.close();
})();
