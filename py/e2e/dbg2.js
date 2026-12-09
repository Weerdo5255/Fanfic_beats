const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(); await ctx.route(/^https?:\/\/(?!127\.0\.0\.1[:/])/, r => r.abort());
  const p = await ctx.newPage(); p.on('pageerror', e => console.log('ERR', e.message));
  await p.goto('http://127.0.0.1:9595/'); await p.waitForTimeout(3000);
  console.log(await p.evaluate(() => { try { return { P: P && P.id, on: SRV.on, cfg: !!SRV.cfg }; } catch (e) { return String(e); } }));
  await b.close();
})();
