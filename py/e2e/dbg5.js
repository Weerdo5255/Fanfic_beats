const L = require('./lib');
const t = new L.T('dbg');
(async () => {
  await L.launch();
  const pg = await L.open(t);
  await pg.click('#bNew');
  await pg.selectOption('#dsEngSel', 'ollama');
  await pg.waitForTimeout(1500);
  console.log(await pg.evaluate(() => ({ opts: [...$('#dsModel').options].map(o => o.value + '|' + o.textContent), tag: $('#dsModel').tagName, html: $('#dsModel').outerHTML.slice(0, 300) })));
  await pg.selectOption('#dsEngSel', 'api');
  await pg.waitForTimeout(500);
  console.log(await pg.evaluate(() => ({ opts: [...$('#dsModel').options].map(o => o.value + '|' + o.textContent), v: $('#dsModel').value })));
  await L.browser.close();
})();
