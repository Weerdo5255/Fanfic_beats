const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch();
  for (const w of [720, 390]) {
    const pg = await b.newPage({ viewport: { width: w, height: 900 } });
    await pg.goto(process.argv[2] || 'http://127.0.0.1:8788/'); await pg.waitForTimeout(1200);
    await pg.selectOption('#projSel', 'example'); await pg.waitForTimeout(300);
    console.log(w, await pg.evaluate(() => { const r = s => { const e = document.querySelector(s); const b = e.getBoundingClientRect(); return s + ' ' + Math.round(b.top) + '-' + Math.round(b.bottom) + ' mt=' + getComputedStyle(e).marginTop; }; return [r('#pname'), r('#finding'), r('.head > div'), r('#tiles')]; }));
    await pg.close();
  }
  await b.close();
})();
