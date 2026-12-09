// Look of the new page against the JavaScript version: the same steps on the example project in both, a screenshot
// of each state, and a pixel comparison (count of differing pixels and a diff image where they differ).
// JavaScript version: node /home/user/fanfic_fix3/server.mjs on 9595; Python program on 9590 (lab).
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const OUT = path.join(__dirname, 'out', 'cmp');
fs.mkdirSync(OUT, { recursive: true });
const SITES = { js: 'http://127.0.0.1:9595/', py: 'http://127.0.0.1:9590/' };
const only = process.argv[2] ? new RegExp(process.argv[2]) : null;

// each state: [name, viewport width, steps(page), what to shoot: 'page' | 'full' | selector]
const STATES = [
  ['top', 1280, async pg => { }, 'page'],
  ['full', 1280, async pg => { }, 'full'],
  ['zoom50', 1280, async pg => { await pg.click('#zOut'); }, 'section.band'],
  ['zoom150', 1280, async pg => { await pg.click('#zIn'); }, 'section.band'],
  ['zoom200', 1280, async pg => { await pg.click('#zIn'); await pg.click('#zIn'); }, 'section.band'],
  ['zoom300scroll', 1280, async pg => { for (let i = 0; i < 3; i++) await pg.click('#zIn'); await pg.$eval('#mapWrap', w => { w.scrollLeft = 900; }); await pg.waitForTimeout(250); }, 'section.band'],
  ['canonbeat', 1280, async pg => { await pg.click('#map [data-k="c|e10"]'); }, 'full'],
  ['ficbeat', 1280, async pg => { await pg.click('#map .st[data-k^="f|fb|"] >> nth=3'); }, 'full'],
  ['lanehidden', 1280, async pg => { await pg.click('#laneChips .chip >> nth=1'); await pg.waitForTimeout(300); }, 'section.band', true],
  ['tickclick', 1280, async pg => { await pg.click('#map .tick[data-k^="c|"] >> nth=0', { force: true }); await pg.waitForTimeout(400); }, 'full'],
  ...['scores', 'matrix', 'characters', 'analysis', 'sources'].map(t => ['tab-' + t, 1280, async pg => { await pg.click('#t-' + t); await pg.waitForTimeout(150); }, '#tabBody']),
  ['fic-scores', 1280, async pg => { await pg.click('.tile >> nth=2'); await pg.waitForTimeout(400); }, '#tabBody'],
  ['dlg-new', 1280, async pg => { await pg.click('#bNew'); await pg.waitForTimeout(600); }, 'page'],
  ['dlg-addfic-other', 1280, async pg => { await pg.click('#bAddFic'); await pg.click('#dsTabs [data-dt="other"]'); await pg.waitForTimeout(600); }, 'page'],
  ['dlg-export', 1280, async pg => { await pg.click('#bExport'); await pg.waitForTimeout(300); }, 'page'],
  ['dlg-beat', 1280, async pg => { await pg.click('#map [data-k="c|e10"]'); await pg.click('#detail button[data-act="editbeat"]'); await pg.waitForTimeout(300); }, 'page'],
  ['dlg-beat-fic', 1280, async pg => { await pg.click('#map .st[data-k^="f|fa|"] >> nth=2'); await pg.click('#detail button[data-act="editbeat"]'); await pg.waitForTimeout(300); }, 'page'],
  ['dlg-run', 1280, async pg => { await pg.click('#t-sources'); await pg.click('#tabBody button[data-act="runopts"] >> nth=1'); await pg.waitForTimeout(600); }, 'page'],
  ['dlg-engines', 1280, async pg => { await pg.click('#t-sources'); await pg.click('#tabBody button[data-act="engines"]'); await pg.waitForTimeout(2500); }, 'page'],
  ['dlg-confirm', 1280, async pg => { await pg.click('#t-sources'); await pg.click('#tabBody button[data-act="removefic"] >> nth=0'); await pg.waitForTimeout(300); }, 'page'],
  ['jobs-empty', 1280, async pg => { await pg.click('#bJobs'); await pg.waitForTimeout(300); }, 'page'],
  ['w720', 720, async pg => { }, 'full'],
  ['w390', 390, async pg => { }, 'full'],
  ['w390-zoom2', 390, async pg => { await pg.click('#zIn'); await pg.click('#zIn'); }, 'page'],
  ['tooltip', 1280, async pg => { const b = await pg.$eval('#map [data-k="c|e10"]', n => { const r = n.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; }); await pg.mouse.move(b.x, b.y); await pg.waitForTimeout(200); }, 'page'],
];

async function shoot(b, site, [name, w, steps, what]) {
  const ctx = await b.newContext({ locale: 'en-US', timezoneId: 'UTC', viewport: { width: w, height: 900 } });
  await ctx.route(/^https?:\/\/(?!127\.0\.0\.1[:/])/, r => r.abort());
  const pg = await ctx.newPage();
  const errs = [];
  pg.on('pageerror', e => errs.push(e.message));
  await pg.goto(SITES[site]);
  await pg.waitForFunction(() => document.querySelectorAll('#map .st').length > 10 && /^Example project/.test(document.querySelector('#status').textContent));
  await pg.waitForTimeout(1200);       // engine probe and fonts settle
  await pg.mouse.move(1, 1);
  await steps(pg);
  await pg.mouse.move(1, 1).catch(() => {});
  await pg.waitForTimeout(400);        // transitions end
  if (name === 'tooltip') await steps(pg);
  const file = path.join(OUT, `${name}-${site}.png`);
  if (what === 'page') await pg.screenshot({ path: file });
  else if (what === 'full') await pg.screenshot({ path: file, fullPage: true });
  else await (await pg.$(what)).screenshot({ path: file });
  await ctx.close();
  return { file, errs };
}

const { diff } = require('./cmpdiff');

(async () => {
  await fetch('http://127.0.0.1:9593/start', { method: 'POST', body: '{"fresh": true}' });
  const b = await chromium.launch();
  const report = [];
  for (const st of STATES) {
    if (only && !only.test(st[0])) continue;
    try {
      const js = await shoot(b, 'js', st), py = await shoot(b, 'py', st);
      if (st[4]) await fetch('http://127.0.0.1:9593/start', { method: 'POST', body: '{"fresh": true}' });   // it made a project
      const d = await diff(b, js.file, py.file, path.join(OUT, `${st[0]}-diff.png`));
      report.push({ name: st[0], n: d.n, size: d.size.join('x'), rows: d.rows, errs: [...js.errs, ...py.errs] });
      console.log(`${d.n ? 'DIFF' : 'same'} ${st[0].padEnd(18)} ${String(d.n).padStart(7)} px  sizes ${d.size.join(',')}  rows ${d.n ? d.rows.join('-') : ''} ${js.errs.concat(py.errs).join(' | ')}`);
    } catch (e) { console.log(`ERR  ${st[0]}: ${e.message.split('\n')[0]}`); }
  }
  fs.writeFileSync(path.join(OUT, 'report.json'), JSON.stringify(report, null, 1));
  await b.close();
})();
