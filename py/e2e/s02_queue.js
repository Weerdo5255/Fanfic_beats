// Queue panel: pause, reorder, concurrency, cancel (stop), retry, retry now (waiting), failed job, remove, clear;
// the pill and its Stop button; Compare again and Compare all.
const L = require('./lib');

const rows = pg => pg.$$eval('#jpList .jrow', rs => rs.map(r => ({ t: r.querySelector('b').textContent, st: r.querySelector('.jst').textContent, dyn: r.querySelector('[data-jdyn]').textContent, acts: [...r.querySelectorAll('[data-jact]')].map(b => b.dataset.jact), id: (r.querySelector('[data-jid]') || {}).dataset ? r.querySelector('[data-jid]').dataset.jid : null })));
const jobs = pg => pg.evaluate(() => JQ.jobs.map(j => ({ id: j.id, t: j.stitle, kind: j.kind, st: j.status, eng: j.eng, model: j.model, err: j.error })));

(async () => {
  const t = new L.T('s02 queue panel');
  await L.ctl('/start', { fresh: true });
  await L.ctl('/delay', { claude: 0, ollama: 0 });
  await L.launch();
  const pg = await L.open(t);
  const pid = await L.newProject(pg, { eng: 'ollama' });
  await L.waitToast(pg, /^Analysed “The Grey Rock Light”/, 30000);
  await pg.waitForFunction(() => defEng() === 'ollama');
  t.check(true, 'Ollama remembered as the default engine', '');
  const fa = await L.addFic(pg, { title: 'Alpha', text: L.FIC, analyse: false });
  const fb = await L.addFic(pg, { title: 'Bravo', text: L.FIC2, analyse: false });
  const fc = await L.addFic(pg, { title: 'Charlie', text: L.FIC.replace(/Tam/g, 'Tim'), analyse: false });

  // pause, then queue three analyses with Ollama from the Sources tab
  await pg.click('#bJobs');
  t.check(await pg.isVisible('#jobsPanel'), 'jobs panel opens', '');
  t.eq(await pg.textContent('#jpPause'), 'Pause queue', 'pause button text');
  await pg.click('#jpPause');
  await pg.waitForFunction(() => JQ.paused === true);
  t.eq(await pg.textContent('#jpPause'), 'Resume queue', 'paused: button says resume');
  await pg.click('#jpClose');
  await pg.click('#t-sources');
  for (const sid of [fa, fb, fc]) {
    await pg.click(`#tabBody button[data-act="analyse"][data-sid="${sid}"][data-eng="ollama"]`);
    await pg.waitForFunction(s => JQ.jobs.some(j => j.sid === s), sid);
  }
  const tl = await L.toasts(pg);
  t.check(tl.some(x => /^Analysis of “Charlie” queued with Ollama · mock-llm:1b, after 2 other jobs\.$/.test(x)), 'queued toast counts the jobs ahead', tl);
  t.check(await pg.isVisible('#job'), 'pill shown while jobs wait', '');
  t.eq(await pg.textContent('#jobL'), 'Queue paused', 'pill says queue paused');
  t.eq(await pg.textContent('#jobsBadge'), '3', 'badge counts 3 live jobs');
  t.check(/Queued: analysis with Ollama/.test(await pg.textContent(`[data-jl="${fa}"]`)), 'Sources line says queued', await pg.textContent(`[data-jl="${fa}"]`));
  await pg.click('#jobOpen');
  let r = await rows(pg);
  t.eq(r.filter(x => x.st === 'Queued').map(x => x.t), ['Analyse “Alpha”', 'Analyse “Bravo”', 'Analyse “Charlie”'], 'three queued rows in order');
  t.check(r.filter(x => x.st === 'Queued').every(x => x.dyn === 'Queue paused.'), 'rows say Queue paused.', r);
  // reorder: Charlie up twice, Alpha down once
  const idOf = async title => (await jobs(pg)).find(j => j.t === title && j.st === 'queued').id;
  const idC = await idOf('Charlie'), idA = await idOf('Alpha'), idB = await idOf('Bravo');
  await pg.click(`#jpList [data-jact="up"][data-jid="${idC}"]`);
  await pg.waitForFunction(id => JQ.jobs.filter(j => j.status === 'queued')[1].id === id, idC);
  await pg.click(`#jpList [data-jact="up"][data-jid="${idC}"]`);
  await pg.waitForFunction(id => JQ.jobs.filter(j => j.status === 'queued')[0].id === id, idC);
  r = await rows(pg);
  t.eq(r.filter(x => x.st === 'Queued').map(x => x.t), ['Analyse “Charlie”', 'Analyse “Alpha”', 'Analyse “Bravo”'], 'Charlie moved to the top');
  t.check(!r.find(x => x.t === 'Analyse “Charlie”').acts.includes('up'), 'top row has no up button', r);
  t.check(!r.find(x => x.t === 'Analyse “Bravo”').acts.includes('down'), 'last row has no down button', r);
  await pg.click(`#jpList [data-jact="down"][data-jid="${idA}"]`);
  await pg.waitForFunction(id => JQ.jobs.filter(j => j.status === 'queued')[2].id === id, idA);
  t.check(true, 'Alpha moved down', '');
  // focus stays on the moved row's button (keepFocus)
  // concurrency 2, slow model, resume
  await L.ctl('/delay', { ollama: 60 });
  await pg.selectOption('#jpConc', '2');
  await pg.waitForFunction(() => JQ.conc === 2);
  await pg.click('#jpPause');
  await pg.waitForFunction(() => JQ.jobs.filter(j => j.status === 'running').length === 2, null, { timeout: 10000 });
  r = await rows(pg);
  t.eq(r.filter(x => x.st === 'Running').map(x => x.t), ['Analyse “Charlie”', 'Analyse “Bravo”'], 'two run at once, in queue order');
  t.check(r.filter(x => x.st === 'Queued').every(x => x.dyn === 'Waiting for a free slot.'), 'the third waits for a slot', r);
  // stop a running job from its row
  await pg.click(`#jpList [data-jact="cancel"][data-jid="${idB}"]`);
  await pg.waitForFunction(id => JQ.jobs.find(j => j.id === id).status === 'cancelled', idB);
  r = await rows(pg);
  const rb = r.find(x => x.t === 'Analyse “Bravo”');
  t.check(rb.st === 'Stopped' && rb.acts.includes('retry') && rb.acts.includes('remove'), 'stopped row offers retry and remove', rb);
  await pg.waitForFunction(() => JQ.jobs.filter(j => j.status === 'running').length === 2, null, { timeout: 10000 });
  t.check(true, 'the queued job started in the freed slot', '');
  // retry the stopped job: queued again
  await pg.click(`#jpList [data-jact="retry"][data-jid="${idB}"]`);
  await pg.waitForFunction(id => ['queued', 'running'].includes(JQ.jobs.find(j => j.id === id).status), idB);
  t.check(true, 'retry puts the stopped job back in the queue', '');
  await pg.click('#jpClose');
  // the pill's Stop button stops the job it shows
  const pillId = await pg.getAttribute('#jobStop', 'data-jid');
  t.check(pillId && /^Analysing “/.test(await pg.textContent('#jobL')), 'pill names a running job', await pg.textContent('#jobL'));
  await pg.click('#jobStop');
  await pg.waitForFunction(id => JQ.jobs.find(j => j.id === id).status === 'cancelled', pillId);
  t.check(true, 'pill Stop cancels the running job', '');
  await L.ctl('/delay', { ollama: 0 });
  await pg.waitForFunction(() => !JQ.jobs.some(j => ['queued', 'running', 'waiting'].includes(j.status)), null, { timeout: 60000 });
  // retry it so every fic is analysed
  await pg.evaluate(id => jobCmd('retry', id), pillId);
  await pg.waitForFunction(id => JQ.jobs.find(j => j.id === id).status === 'done', pillId, { timeout: 30000 });
  const js = await jobs(pg);
  t.check(js.filter(j => j.st === 'done').length >= 4, 'all analyses done after retries', js);

  // a transient Ollama failure: the job waits to retry; Retry now runs it
  await L.ctl('/fail', { which: 'ollama', status: 500, times: 1 });
  await pg.click('#t-sources');
  await pg.click(`#tabBody button[data-act="realign"][data-sid="${fa}"]`);
  await pg.waitForFunction(s => JQ.jobs.some(j => j.sid === s && j.kind === 'compare' && j.status === 'waiting'), fa, { timeout: 15000 });
  await pg.click('#bJobs');
  r = await rows(pg);
  const rw = r.find(x => x.st === 'Retrying soon');
  t.check(rw && /Trying again in \d+ s \(attempt 2 of 4\)\./.test(rw.dyn) && rw.acts.includes('now'), 'waiting row: countdown and Retry now', rw);
  t.check(/^Waiting to retry: /.test(await pg.evaluate(s => storyJobText(s), fa)), 'Sources line: waiting to retry', '');
  await pg.click(`#jpList [data-jact="now"]`);
  await pg.waitForFunction(s => JQ.jobs.some(j => j.sid === s && j.kind === 'compare' && j.status === 'done'), fa, { timeout: 15000 });
  t.check(true, 'Retry now ran the waiting comparison', '');
  t.check((await L.toasts(pg)).some(x => /^Compared “Alpha”/.test(x)), 'compared toast', await L.toasts(pg));

  // a failing model: the job fails, the row shows the error, Sources shows the last failure
  await pg.click('#jpClose');
  await pg.click(`#tabBody button[data-act="runopts"][data-sid="${fb}"]`);
  await pg.selectOption('#drEng', 'ollama');
  await pg.evaluate(() => { const s = $('#drModel'); s.innerHTML += '<option value="missing-model">missing-model</option>'; s.value = 'missing-model'; });
  await pg.uncheck('#drRemember');
  await pg.click('#drGo');
  await L.waitToast(pg, /^ERR Could not analyse “Bravo”:/, 20000);
  const ft = (await L.toasts(pg)).find(x => /Could not analyse/.test(x));
  t.check(/not found|pull/i.test(ft), 'failure toast names the missing model', ft);
  t.eq(await pg.evaluate(() => defModel('ollama')), '', 'remember unchecked: default model unchanged');
  await pg.waitForFunction(s => /^Last analysis failed: /.test(storyJobText(s)), fb);
  t.check(await pg.$eval(`[data-jl="${fb}"]`, n => n.classList.contains('bad') && !n.hidden), 'Sources shows the failure in red', '');
  await pg.click('#bJobs');
  r = await rows(pg);
  const rf = r.find(x => x.st === 'Failed');
  t.check(rf && rf.acts.includes('retry') && rf.acts.includes('remove'), 'failed row offers retry and remove', rf);
  t.check(await pg.$eval('#jpList .jrow.failed .warn', n => n.textContent.length > 5), 'failed row shows the error', '');
  // remove the failed job, then clear the finished ones
  const nBefore = (await jobs(pg)).length;
  await pg.click('#jpList .jrow.failed [data-jact="remove"]');
  await pg.waitForFunction(n => JQ.jobs.length === n - 1, nBefore);
  t.check(true, 'remove drops one finished job', '');
  t.check(!(await pg.$eval('#jpClear', b => b.disabled)), 'clear enabled with finished jobs', '');
  await pg.click('#jpClear');
  await pg.waitForFunction(() => JQ.jobs.length === 0);
  t.check(/Nothing queued/.test(await pg.textContent('#jpList')), 'empty queue text', await pg.textContent('#jpList'));
  t.check(await pg.$eval('#jpClear', b => b.disabled), 'clear disabled when empty', '');
  t.check(/runs in the Canon Beat Mapper program/.test(await pg.textContent('#jpNote')), 'queue note', await pg.textContent('#jpNote'));
  // Escape closes the panel
  await pg.focus('#jpClose'); await pg.keyboard.press('Escape');
  t.check(await pg.isHidden('#jobsPanel'), 'Escape closes the panel', '');

  // compare all again
  await L.clearToasts(pg);
  await pg.click('#tabBody button[data-act="realignall"]');
  const ca = await L.waitToast(pg, /comparisons? queued/);
  t.check(/^3 comparisons queued with Ollama · mock-llm:1b\.$/.test(ca), 'compare all toast', ca);
  await pg.waitForFunction(() => JQ.jobs.filter(j => j.kind === 'compare' && j.status === 'done').length === 3, null, { timeout: 30000 });
  // the queue settings are the program's: a second page sees conc 2 and the order
  const p2 = await L.open(t);
  t.eq(await p2.evaluate(() => JQ.conc), 2, 'second page sees concurrency 2');
  await p2.click('#bJobs');
  t.eq(await p2.inputValue('#jpConc'), '2', 'second page panel shows concurrency 2');
  t.check(!pg.errors.length && !p2.errors.length, 'no console errors', [pg.errors, p2.errors]);
  await L.browser.close();
  t.done();
})().catch(e => { console.error(e); process.exitCode = 2; if (L.browser) L.browser.close(); });
