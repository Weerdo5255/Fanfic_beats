// Look of a user's project in both versions: the same project made through the page (quick engine), the queue
// paused with a job waiting, then screenshots compared (as compare.js). Dates and times differ by nature.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const L = require('./lib');

const OUT = path.join(__dirname, 'out', 'cmp2');
fs.mkdirSync(OUT, { recursive: true });
const SITES = { js: 'http://127.0.0.1:9595/', py: 'http://127.0.0.1:9590/' };
const status = () => document.querySelector('#status').textContent;

async function build(b, site) {
  const ctx = await b.newContext({ locale: 'en-US', timezoneId: 'UTC', viewport: { width: 1280, height: 900 } });
  await ctx.route(/^https?:\/\/(?!127\.0\.0\.1[:/])/, r => r.abort());
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push(e.message));
  await pg.goto(SITES[site]);
  await pg.waitForFunction(() => document.querySelectorAll('#map .st').length > 10);
  await pg.waitForTimeout(1500);
  await pg.click('#bNew');
  await pg.fill('#dsName', 'Lighthouse'); await pg.fill('#dsStoryTitle', 'The Grey Rock Light'); await pg.fill('#dsText', L.ORIG);
  await pg.selectOption('#dsEngSel', 'quick'); await pg.click('#dsGo');
  await pg.waitForFunction(() => [...document.querySelectorAll('#projSel option')].some(o => o.selected && o.textContent === 'Lighthouse') && document.querySelectorAll('#map .st').length > 3, null, { timeout: 20000 });
  for (const [title, text, go] of [['Tam Rows Out', L.FIC, '#dsGo'], ['Ivy', L.FIC2, '#dsSave']]) {
    await pg.click('#bAddFic'); await pg.fill('#dsStoryTitle', title); await pg.fill('#dsText', text);
    await pg.selectOption('#dsEngSel', 'quick'); await pg.click(go);
    await pg.waitForFunction(t => [...document.querySelectorAll('.tile .tn')].some(n => n.textContent === t), title);
  }
  await pg.waitForFunction(() => document.querySelector('.tile .big'), null, { timeout: 20000 });
  await pg.waitForTimeout(1500);
  await pg.mouse.move(1, 1);
  const shots = {};
  const shot = async (name, what) => { const f = path.join(OUT, `${name}-${site}.png`); if (what === 'page') await pg.screenshot({ path: f }); else if (what === 'full') await pg.screenshot({ path: f, fullPage: true }); else await (await pg.$(what)).screenshot({ path: f }); shots[name] = f; };
  await pg.evaluate(() => window.scrollTo(0, 0));
  await shot('hero', 'header');
  await shot('map', 'section.band');
  for (const t of ['scores', 'matrix', 'characters', 'analysis', 'sources']) { await pg.click('#t-' + t); await pg.waitForTimeout(200); await pg.mouse.move(1, 1); await shot('tab-' + t, '#tabBody'); }
  await pg.click('.tile >> nth=0'); await pg.waitForTimeout(400); await shot('fic-scores', '#tabBody');
  // a fic beat selected
  await pg.click('#map .st[data-k^="f|"] >> nth=2'); await pg.waitForTimeout(300); await pg.mouse.move(1, 1); await shot('detail-fic', '#detail');
  await pg.click('#map .st[data-k^="c|"] >> nth=4'); await pg.waitForTimeout(300); await pg.mouse.move(1, 1); await shot('detail-canon', '#detail');
  // queue paused, a job waiting
  await pg.click('#bJobs'); await pg.click('#jpPause'); await pg.waitForTimeout(300); await pg.click('#jpClose');
  await pg.click('#t-sources'); await pg.waitForTimeout(200);
  await pg.click('#tabBody .src >> nth=2 >> button[data-act="analyse"] >> nth=0');
  await pg.waitForTimeout(800);
  await pg.mouse.move(1, 1);
  await shot('pill', 'page');
  await shot('sources-queued', '#tabBody');
  await pg.click('#jobOpen'); await pg.waitForTimeout(400); await pg.mouse.move(1, 1);
  await shot('panel', '#jobsPanel');
  // export dialog and the png/svg file sizes
  await ctx.close();
  return { shots, errs };
}

(async () => {
  await fetch('http://127.0.0.1:9593/start', { method: 'POST', body: '{"fresh": true}' });
  const b = await chromium.launch();
  const js = await build(b, 'js'), py = await build(b, 'py');
  console.log('errors', js.errs, py.errs);
  const { diff } = require('./cmpdiff');
  for (const k of Object.keys(js.shots)) {
    const d = await diff(b, js.shots[k], py.shots[k], path.join(OUT, `${k}-diff.png`));
    console.log(`${d.n ? 'DIFF' : 'same'} ${k.padEnd(16)} ${String(d.n).padStart(7)} px  sizes ${d.size.join(',')}  rows ${d.n ? d.rows.join('-') : ''}`);
  }
  await b.close();
})().catch(e => { console.error(e); process.exitCode = 2; });
