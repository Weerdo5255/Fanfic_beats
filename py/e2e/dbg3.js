const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch();
  for (const u of ['http://127.0.0.1:9595/', 'http://127.0.0.1:9590/']) {
    const ctx = await b.newContext({ viewport: { width: 1280, height: 900 } }); await ctx.route(/^https?:\/\/(?!127\.0\.0\.1[:/])/, r => r.abort());
    const pg = await ctx.newPage(); await pg.goto(u);
    await pg.waitForFunction(() => document.querySelectorAll('#map .st').length > 10); await pg.waitForTimeout(1200);
    await pg.click('#zIn');
    const r = [];
    for (let i = 0; i < 8; i++) { r.push(await pg.evaluate(() => [document.querySelector('#mapWrap').scrollLeft, document.querySelector('#map').getAttribute('width'), (document.querySelector('#mapHeads') || {}).style ? document.querySelector('#mapHeads').style.cssText : '-'])); await pg.waitForTimeout(150); }
    console.log(u, JSON.stringify(r));
    await ctx.close();
  }
  await b.close();
})();
