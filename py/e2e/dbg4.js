const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch();
  const w = Number(process.argv[2] || 1280);
  const out = {};
  for (const u of ['http://127.0.0.1:9595/', 'http://127.0.0.1:9590/']) {
    const ctx = await b.newContext({ viewport: { width: w, height: 900 } }); await ctx.route(/^https?:\/\/(?!127\.0\.0\.1[:/])/, r => r.abort());
    const pg = await ctx.newPage(); await pg.goto(u);
    await pg.waitForFunction(() => document.querySelectorAll('#map .st').length > 10); await pg.waitForTimeout(1500);
    if (process.argv[3]) await pg.click(process.argv[3], { force: true }), await pg.waitForTimeout(600);
    out[u] = await pg.evaluate(() => [...document.querySelectorAll('header, header > *, .wrap, .band, #tiles, #pname, #finding, #status, #mapWrap, #map, #detail, #tabs, #tabBody, #tabBody > *, footer, #job')].map(n => { const r = n.getBoundingClientRect(); return (n.id || n.tagName + '.' + n.className) + ' ' + [r.x, r.y + scrollY, r.width, r.height].map(v => Math.round(v * 10) / 10).join(','); }));
    await ctx.close();
  }
  const [a, c] = Object.values(out);
  for (let i = 0; i < Math.max(a.length, c.length); i++) if (a[i] !== c[i]) console.log('js:', a[i], '\npy:', c[i]);
  console.log('compared', a.length, c.length);
  await b.close();
})();
