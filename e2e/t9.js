const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch(); const pg = await b.newPage({ viewport: { width: 1280, height: 900 } });
  const errs = []; pg.on('pageerror', e => errs.push(e.message));
  await pg.goto('http://127.0.0.1:8788/'); await pg.waitForTimeout(1200);
  await pg.selectOption('#projSel', 'example'); await pg.waitForTimeout(300);
  const m = async () => pg.evaluate(() => { const a = document.querySelector('#pname').getBoundingClientRect(), f = document.querySelector('#finding').getBoundingClientRect(); return Math.round(a.height) + ' gap ' + Math.round(f.top - a.bottom); });
  console.log('1280', await m());
  await pg.setViewportSize({ width: 720, height: 900 }); await pg.waitForTimeout(300); console.log('720', await m());
  await pg.setViewportSize({ width: 390, height: 900 }); await pg.waitForTimeout(300); console.log('390', await m());
  await pg.setViewportSize({ width: 1280, height: 900 }); await pg.waitForTimeout(300); console.log('1280', await m());
  console.log('ERR', errs); await b.close();
})();
