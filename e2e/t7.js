const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1280, height: 900 }, acceptDownloads: true });
  const pg = await ctx.newPage();
  const errs = []; pg.on('pageerror', e => errs.push('pageerror ' + e.message)); pg.on('console', m => { if (m.type() === 'error') errs.push('console ' + m.text()); });
  await pg.goto('http://127.0.0.1:8788/'); await pg.waitForTimeout(1200);
  await pg.selectOption('#projSel', 'example'); await pg.waitForTimeout(300);
  for (let i = 0; i < 6; i++) await pg.click('#zIn');
  console.log('zoom', await pg.textContent('#zLvl'), 'w', await pg.$eval('#map', m => m.getAttribute('width')));
  for (const x of ['png', 'svg', 'html']) {
    await pg.click('#bExport'); const [dl] = await Promise.all([pg.waitForEvent('download', { timeout: 20000 }), pg.click(`[data-x="${x}"]`)]);
    const p = __dirname + '/out.' + x; await dl.saveAs(p); const st = fs.statSync(p);
    let dim = ''; if (x === 'png') { const buf = fs.readFileSync(p); dim = buf.readUInt32BE(16) + 'x' + buf.readUInt32BE(20); }
    if (x === 'svg') { const s = fs.readFileSync(p, 'utf8'); dim = (s.match(/width="(\d+)" height="(\d+)"/) || []).slice(1).join('x') + ' ticks:' + (s.match(/class="[^"]*tick/g) || []).length + ' detail beats(r=8):' + (s.match(/ r="8"/g) || []).length; }
    console.log(x, dl.suggestedFilename(), st.size, dim);
    await pg.waitForTimeout(300);
  }
  await pg.setViewportSize({ width: 720, height: 900 }); await pg.waitForTimeout(400);
  console.log('720 overflow', await pg.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1));
  await pg.screenshot({ path: 'w720.png' });
  // file:// mode
  const fp = await ctx.newPage(); const ferr = []; fp.on('pageerror', e => ferr.push(e.message)); fp.on('console', m => { if (m.type() === 'error') ferr.push(m.text()); });
  await fp.goto('file:///home/user/fanfic_beats/index.html'); await fp.waitForTimeout(1500);
  await fp.click('#t-sources');
  console.log('file:// lede', (await fp.textContent('#tabBody .lede')).replace(/\s+/g, ' ').slice(0, 260));
  await fp.click('#bNew'); console.log('file:// engines', await fp.$$eval('#dsEngSel option', os => os.map(o => o.value + (o.disabled ? '(off)' : ''))), '| note', (await fp.textContent('#dsEngNote')).slice(0, 200));
  await fp.keyboard.press('Escape');
  await fp.click('#t-sources'); await fp.click('#tabBody [data-act="engines"]'); await fp.waitForTimeout(500);
  console.log('file:// engines dialog', (await fp.textContent('#engBody')).replace(/\s+/g, ' ').slice(0, 500));
  console.log('file:// errors', ferr);
  console.log('ERRORS', errs); await b.close();
})();
