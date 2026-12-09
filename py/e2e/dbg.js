const L = require('./lib');
(async () => {
  const t = new L.T('dbg');
  await L.launch();
  const pg = await L.open(t);
  await pg.fill('#pname', 'X'); await pg.press('#pname', 'Enter');
  await pg.waitForFunction(() => !P.sample);
  await pg.click('#t-sources');
  await pg.click('#tabBody button[data-act="edittext"][data-sid="fc"]');
  await pg.waitForFunction(() => !$('#dsSave').disabled);
  await pg.fill('#dsText', 'Juliet wakes early and leaves Verona with Romeo. They live quietly in Mantua.\r\nTybalt never finds them.');
  await pg.selectOption('#dsEngSel', 'quick');
  await pg.click('#dsGo');
  await pg.waitForFunction(() => !$('#dlgStory').open);
  await L.sleep(2000);
  console.log(await pg.evaluate(() => ({ w: P.stories.fc.words, an: P.stories.fc.an && P.stories.fc.an.events.length, jobs: JQ.jobs.map(j => [j.kind, j.status, j.error]), toasts: __toasts })));
  await L.browser.close();
})();
