// Queue display while a job runs and after one fails, in both versions (looked at side by side; times differ).
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const L = require('./lib');

const OUT = path.join(__dirname, 'out', 'cmp3');
fs.mkdirSync(OUT, { recursive: true });
const SITES = { js: 'http://127.0.0.1:9595/', py: 'http://127.0.0.1:9590/' };

async function build(b, site) {
  const ctx = await b.newContext({ locale: 'en-US', timezoneId: 'UTC', viewport: { width: 1280, height: 900 } });
  await ctx.route(/^https?:\/\/(?!127\.0\.0\.1[:/])/, r => r.abort());
  const pg = await ctx.newPage();
  await pg.goto(SITES[site]);
  await pg.waitForFunction(() => document.querySelectorAll('#map .st').length > 10);
  await pg.waitForTimeout(1500);
  await pg.click('#bNew');
  await pg.fill('#dsName', 'Lighthouse'); await pg.fill('#dsStoryTitle', 'The Grey Rock Light'); await pg.fill('#dsText', L.ORIG);
  await pg.selectOption('#dsEngSel', 'quick'); await pg.click('#dsGo');
  await pg.waitForFunction(() => [...document.querySelectorAll('#projSel option')].some(o => o.selected && o.textContent === 'Lighthouse') && document.querySelectorAll('#map .st').length > 3, null, { timeout: 20000 });
  await L.ctl('/delay', { ollama: 60 });
  await pg.click('#bAddFic'); await pg.fill('#dsStoryTitle', 'Tam Rows Out'); await pg.fill('#dsText', L.FIC);
  await pg.selectOption('#dsEngSel', 'ollama'); await pg.waitForTimeout(500); await pg.click('#dsGo');
  await pg.waitForFunction(() => !document.querySelector('#job').hidden && /Analysing/.test(document.querySelector('#jobL').textContent), null, { timeout: 10000 });
  await pg.waitForTimeout(2500);
  await pg.screenshot({ path: path.join(OUT, `running-pill-${site}.png`) });
  await pg.click('#t-sources'); await pg.waitForTimeout(300);
  await (await pg.$('#tabBody')).screenshot({ path: path.join(OUT, `running-sources-${site}.png`) });
  await pg.click('#jobOpen'); await pg.waitForTimeout(1200);
  await (await pg.$('#jobsPanel')).screenshot({ path: path.join(OUT, `running-panel-${site}.png`) });
  await pg.click('#jpClose');
  await L.ctl('/delay', { ollama: 0 });
  await pg.waitForFunction(() => document.querySelector('#job').hidden, null, { timeout: 60000 });
  // a failing model
  await pg.click('#tabBody button[data-act="runopts"] >> nth=1');
  await pg.selectOption('#drEng', 'ollama'); await pg.waitForTimeout(400);
  await pg.evaluate(() => { const s = document.querySelector('#drModel'); s.innerHTML += '<option value="missing-model">missing-model</option>'; s.value = 'missing-model'; });
  await pg.uncheck('#drRemember');
  await pg.click('#drGo');
  await pg.waitForFunction(() => /Last analysis failed/.test(document.querySelector('#tabBody').textContent), null, { timeout: 20000 });
  await pg.waitForTimeout(500);
  await pg.screenshot({ path: path.join(OUT, `failed-toast-${site}.png`) });
  await (await pg.$('#tabBody')).screenshot({ path: path.join(OUT, `failed-sources-${site}.png`) });
  await pg.click('#bJobs'); await pg.waitForTimeout(500);
  await (await pg.$('#jobsPanel')).screenshot({ path: path.join(OUT, `failed-panel-${site}.png`) });
  await ctx.close();
}

(async () => {
  await fetch('http://127.0.0.1:9593/start', { method: 'POST', body: '{"fresh": true}' });
  const b = await chromium.launch();
  await build(b, 'js'); await build(b, 'py');
  await b.close();
})().catch(e => { console.error(e); process.exitCode = 2; });
