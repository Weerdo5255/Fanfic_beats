const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch(); const pg = await b.newPage({ viewport: { width: 1280, height: 900 } });
  const errs = []; pg.on('pageerror', e => errs.push('pageerror ' + e.message)); pg.on('console', m => { if (m.type() === 'error') errs.push('console ' + m.text()); });
  await pg.goto('http://127.0.0.1:8788/'); await pg.waitForTimeout(1500);
  // use the example project (has detail beats)
  await pg.selectOption('#projSel', 'example'); await pg.waitForTimeout(500);
  const info = async tag => { const r = await pg.evaluate(() => ({ w: document.querySelector('#map').getAttribute('width'), st: document.querySelectorAll('#map .st:not(.tick)').length, ticks: document.querySelectorAll('#map .tick').length, lbl: document.querySelector('#zLvl').textContent, sl: document.querySelector('#mapWrap').scrollLeft, heads: document.querySelector('#mapHeads').classList.contains('on') })); console.log(tag, JSON.stringify(r)); };
  await pg.click('#zFit').catch(() => {}); await info('fit');
  await pg.click('#zOut'); await info('out');
  await pg.click('#zIn'); await pg.click('#zIn'); await info('1.5');
  await pg.screenshot({ path: 'z15.png', clip: { x: 0, y: 380, width: 1280, height: 520 } });
  await pg.click('#zIn'); await info('2');
  await pg.click('#zIn'); await info('3');
  await pg.$eval('#mapWrap', w => w.scrollLeft = 900); await pg.waitForTimeout(250); await info('scrolled');
  await pg.screenshot({ path: 'z3.png', clip: { x: 0, y: 380, width: 1280, height: 560 } });
  // ctrl+wheel at a point
  const box = await pg.$eval('#mapWrap', w => { const r = w.getBoundingClientRect(); return { x: r.left + 600, y: r.top + 100 }; });
  await pg.mouse.move(box.x, box.y); await pg.keyboard.down('Control'); await pg.mouse.wheel(0, 300); await pg.keyboard.up('Control'); await pg.waitForTimeout(300); await info('wheel out');
  // keyboard
  await pg.click('h2#mapTitle', { force: true }).catch(() => {});
  await pg.evaluate(() => document.activeElement.blur()); await pg.keyboard.press('0'); await pg.waitForTimeout(100); await info('key 0');
  await pg.keyboard.press('-'); await info('key -');
  // click a tick (hidden detail beat) -> should zoom in and select it
  const tick = await pg.$('#map .tick[data-k^="c|"]');
  if (tick) { await tick.click({ force: true }); await pg.waitForTimeout(500); await info('after tick'); console.log('detail:', (await pg.textContent('#detail .dtit')).slice(0, 80)); }
  // drag to pan
  await pg.click('#zIn'); await pg.click('#zIn'); await pg.click('#zIn');
  const sl0 = await pg.$eval('#mapWrap', w => w.scrollLeft);
  await pg.mouse.move(box.x, box.y + 40); await pg.mouse.down(); await pg.mouse.move(box.x - 300, box.y + 40, { steps: 6 }); await pg.mouse.up();
  console.log('drag pan', sl0, '->', await pg.$eval('#mapWrap', w => w.scrollLeft));
  await pg.setViewportSize({ width: 390, height: 844 }); await pg.waitForTimeout(400); await info('phone');
  const ov = await pg.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1);
  console.log('phone overflow', ov);
  await pg.screenshot({ path: 'phone.png', fullPage: false });
  console.log('ERRORS', errs); await b.close();
})();
