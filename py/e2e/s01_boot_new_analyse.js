// Example project loads with scores and map; new project; add fanfics; analyse with quick, the Claude API (mock)
// and Ollama (mock); the job toasts; the map, tiles and tabs after the analyses.
const L = require('./lib');

(async () => {
  const t = new L.T('s01 boot, new project, analyses');
  await L.ctl('/start', { fresh: true });
  await L.ctl('/delay', { claude: 20, ollama: 20 });
  const b = await L.launch();
  const pg = await L.open(t);
  let s = await L.state(pg);
  t.check(s.sample && s.pid === 'example', 'example project opens on an empty data folder', s);
  t.check(/^Example project\./.test(s.status), 'status says it is the example', s.status);
  const tiles = await pg.$$eval('.tile', ts => ts.map(x => x.textContent));
  t.check(tiles.length === 3 && tiles.every(x => /\d+%similar/.test(x)), 'three tiles with scores', tiles);
  const nSt = await pg.$$eval('#map .st', x => x.length);
  t.check(nSt > 10, 'map stations drawn', nSt);
  t.check(/tracks the original most closely/.test(await pg.textContent('#finding')), 'finding sentence', await pg.textContent('#finding'));
  t.check(/^100% · Major and minor beats/.test(await pg.textContent('#zLvl')), 'zoom label at 100%', await pg.textContent('#zLvl'));
  t.check(await pg.isVisible('#sampleNote'), 'sample note shown', '');
  t.eq(await pg.$$eval('#projSel option', o => o.map(x => x.textContent)), ['Example: Romeo and Juliet'], 'project list has only the example');
  t.check(await pg.$eval('#bUndo', x => x.disabled), 'undo disabled', '');
  await L.shot(pg, 's01-example');

  // engine options in the new-project dialog
  await pg.click('#bNew');
  const opts = await pg.$$eval('#dsEngSel option', os => os.map(o => o.value + (o.disabled ? '(off)' : '')));
  t.eq(opts, ['api', 'ollama', 'quick'], 'engine options: api, ollama, quick (no claude.ai)');
  t.eq(await pg.inputValue('#dsEngSel'), 'api', 'default engine is the Claude API (ready)');
  await pg.selectOption('#dsEngSel', 'ollama');
  await pg.waitForFunction(() => $('#dsModel').options.length > 1);
  const models = await pg.$$eval('#dsModel option', os => os.map(o => o.value));
  t.check(models[0] === '' && models.length >= 2, 'ollama model list filled', models);
  // client-side checks
  await pg.fill('#dsName', 'X'); await pg.fill('#dsStoryTitle', ''); await pg.click('#dsGo');
  t.eq((await L.toasts(pg)).pop(), 'ERR Give it a title.', 'blank title refused in the page');
  await pg.fill('#dsStoryTitle', 'T'); await pg.fill('#dsText', '   '); await pg.click('#dsGo');
  t.eq((await L.toasts(pg)).pop(), 'ERR Paste or load the text to analyse.', 'blank text refused when analysing');
  t.check(await pg.evaluate(() => document.activeElement.id === 'dsText'), 'focus on the text', '');
  await pg.click('#dlgStory button[value="cancel"]');

  // new project analysed with quick
  const pid = await L.newProject(pg, { eng: 'quick' });
  s = await L.state(pg);
  t.check(!s.sample && pid && pid !== 'example', 'new project opened', s);
  t.eq(s.name, 'Lighthouse test', 'project name');
  await pg.waitForFunction(() => P.stories[P.originalId].an, null, { timeout: 15000 });
  t.check(await pg.$$eval('#map .st', x => x.length) > 3, 'original analysed by quick: stations on the map', '');
  t.check(await pg.evaluate(() => lsGet('cbm:last')) === pid, 'cbm:last remembers the project', '');
  t.check(/Saved on this computer/.test(await pg.textContent('#status')), 'status saved', await pg.textContent('#status'));
  const list = await pg.$$eval('#projSel option', o => o.map(x => x.textContent));
  t.check(list[0] === 'Lighthouse test' && list.includes('Example: Romeo and Juliet'), 'project list: new project then the example', list);

  // add a fanfic analysed with the Claude API (mock)
  await L.clearToasts(pg);
  const f1 = await L.addFic(pg, { title: 'Tam Rows Out', text: L.FIC, eng: 'api', author: 'R. Writer' });
  t.check(f1, 'fanfic added', f1);
  const q1 = await L.waitToast(pg, /queued with Claude API/);
  t.check(/^Analysis of “Tam Rows Out” queued with Claude API · claude-/.test(q1), 'queued toast names the engine', q1);
  await L.waitToast(pg, /^Analysed “Tam Rows Out”/, 30000);
  await pg.waitForFunction(id => SC[id], f1);
  const sc1 = await pg.evaluate(id => SC[id], f1);
  t.check(sc1 && sc1.total > 0, 'fanfic compared: score present', sc1);
  await pg.waitForFunction(id => (JQ.jobs.find(j => j.sid === id) || {}).status === 'done', f1);
  const job1 = await pg.evaluate(id => JQ.jobs.find(j => j.sid === id), f1);
  t.check(job1 && job1.eng === 'api' && job1.status === 'done', 'Claude API job done', job1);
  t.check(await pg.evaluate(id => P.stories[id].engine === 'api', f1), 'analysis engine api', await pg.evaluate(id => P.stories[id].engine, f1));

  // add a fanfic analysed with Ollama (mock)
  const f2 = await L.addFic(pg, { title: 'Ivy', text: L.FIC2, eng: 'ollama' });
  await L.waitToast(pg, /^Analysed “Ivy”/, 30000);
  await pg.waitForFunction(id => SC[id], f2);
  t.check(await pg.evaluate(id => P.stories[id].engine === 'ollama', f2), 'analysis engine ollama', '');
  // a fanfic added without analysing
  const f3 = await L.addFic(pg, { title: 'Unread', text: L.FIC2.replace(/Ivy/g, 'Ada'), analyse: false });
  t.check(await pg.evaluate(id => !P.stories[id].an, f3), 'fanfic added without analysing has no analysis', '');
  const tiles2 = await pg.$$eval('.tile', ts => ts.map(x => x.textContent));
  t.check(tiles2.length === 3 && /Not analysed yet/.test(tiles2[2]), 'three tiles, the last not analysed', tiles2);
  t.check(await pg.$$eval('#laneChips .chip', x => x.length) === 3, 'three lane chips', '');
  t.check(/tracks the original most closely/.test(await pg.textContent('#finding')), 'finding compares the fics', await pg.textContent('#finding'));
  // analyse the third from its tile's lane button (quick, the Analyse button on the map)
  await pg.click('#t-sources');
  const btns = await pg.$$eval('#tabBody button[data-act]', bs => bs.map(b => b.dataset.act + ':' + b.textContent.trim()));
  t.check(btns.some(x => /^queueall:/.test(x)), 'Sources tab offers analyse all', btns);
  await L.clearToasts(pg);
  await pg.click('#tabBody button[data-act="queueall"]');
  const qa = await L.waitToast(pg, /queued with/);
  t.check(/^1 analysis queued with Ollama · mock-llm:1b\.$/.test(qa), 'analyse all toast (the remembered engine: Ollama)', qa);
  await L.waitToast(pg, /^Analysed “Unread”/, 30000);
  await pg.waitForFunction(id => SC[id], f3);
  t.check(true, 'third fanfic analysed and scored', '');
  await L.shot(pg, 's01-project');
  t.check(!pg.errors.length, 'no console errors', pg.errors);
  await b.close();
  t.done();
})().catch(e => { console.error(e); process.exitCode = 2; if (L.browser) L.browser.close(); });
