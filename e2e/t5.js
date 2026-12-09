const { chromium } = require('playwright');
const fs = require('fs');
const U = 'http://127.0.0.1:8788/';
const ENV = __dirname + '/.env';
const src = fs.readFileSync(__dirname + '/t1.js', 'utf8');
const grab = n => { const s = src.indexOf('const ' + n + ' = `') + n.length + 10; return src.slice(s, src.indexOf('`', s)); };
const ORIG = grab('ORIG'), FIC = grab('FIC');
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext({ viewport: { width: 1280, height: 900 } });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push('pageerror ' + e.message)); pg.on('console', m => { if (m.type() === 'error') errs.push('console ' + m.text()); });
  const bodies = []; pg.on('response', async r => { if (r.url().includes('/api/')) { try { bodies.push(r.url() + ' ' + await r.text()); } catch {} } });
  await pg.goto(U); await pg.waitForTimeout(1500);
  await pg.click('#t-sources'); await pg.click('#tabBody [data-act="engines"]'); await pg.waitForTimeout(800);
  console.log('dialog text:', (await pg.textContent('#engBody')).replace(/\s+/g, ' ').slice(0, 700));
  console.log('api models', await pg.$$eval('#eaModels option, #eaModel option', o => o.map(x => x.value || x.textContent)).catch(() => 'n/a'));
  console.log('ollama models', await pg.$$eval('#eoModels option, #eoModel option', o => o.map(x => x.value || x.textContent)).catch(() => 'n/a'));
  // change the key, model, context, then save
  await pg.fill('#eaKey', 'sk-ant-SECRET-NEW-123456');
  await pg.fill('#eoCtx', '16384');
  await pg.click('#engSave'); await pg.waitForTimeout(1500);
  console.log('engMsg', await pg.textContent('#engMsg'));
  const env = fs.readFileSync(ENV, 'utf8');
  console.log('.env now:\n' + env.replace(/sk-ant-SECRET-NEW-123456/, '<NEW KEY>'));
  console.log('key leaked in a response?', bodies.some(x => x.includes('SECRET-NEW')), '| hint shown', (await pg.textContent('#engBody')).match(/…\w{2,6}|\w*3456\b/g));
  console.log('key field value after save:', JSON.stringify(await pg.inputValue('#eaKey')));
  await pg.click('[data-provider="anthropic"], #engBody button:has-text("Test")').catch(() => {});
  const tb = await pg.$$('#engBody button'); console.log('engine buttons', await Promise.all(tb.map(x => x.textContent())));
  for (const x of tb) { const t = await x.textContent(); if (/^Test/.test(t)) { await x.click(); await pg.waitForTimeout(1200); } }
  console.log('test results', await pg.textContent('#etAnthropic'), '||', await pg.textContent('#etOllama'));
  await pg.keyboard.press('Escape'); await pg.waitForTimeout(200);
  // analyse with the Claude API engine
  await pg.click('#bNew'); await pg.fill('#dsName', 'API test'); await pg.fill('#dsStoryTitle', 'Grey Rock'); await pg.fill('#dsText', ORIG);
  console.log('engines', await pg.$$eval('#dsEngSel option', os => os.map(o => o.value + (o.disabled ? '(off)' : '') + ':' + o.textContent)));
  await pg.selectOption('#dsEngSel', 'api'); await pg.waitForTimeout(300);
  console.log('api model choices', await pg.$$eval('#dsModel option', os => os.map(o => o.value)));
  await pg.check('#dsDeep').catch(() => {});
  await pg.click('#dsGo'); await pg.waitForTimeout(200);
  await pg.click('#bAddFic'); await pg.fill('#dsStoryTitle', 'Tam Rows Out'); await pg.fill('#dsText', FIC);
  console.log('fic default engine', await pg.inputValue('#dsEngSel')); await pg.click('#dsGo');
  for (let i = 0; i < 100; i++) { const n = await pg.$eval('#jobsBadge', x => x.hidden ? 0 : +x.textContent); if (!n) break; await pg.waitForTimeout(300); }
  await pg.click('#bJobs'); await pg.waitForTimeout(200);
  console.log('rows', await pg.$$eval('#jpList .jrow', rs => rs.map(r => r.textContent.replace(/\s+/g, ' ').slice(0, 160))));
  await pg.click('#jpClose');
  console.log('tiles', await pg.$$eval('.tile', ts => ts.map(t => t.textContent.slice(0, 60))));
  const anth = fs.readFileSync(__dirname + '/anth.log', 'utf8'); console.log('anth log tail:', anth.slice(-600));
  console.log('ERRORS', errs); await b.close();
})();
