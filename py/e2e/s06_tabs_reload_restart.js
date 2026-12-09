// Two tabs on one project see each other's changes (rename, lane, beat edit, new fanfic, job progress, deletion);
// a reload while a job runs (the job carries on); a server restart with a queued and a running job (both resume,
// the page reconnects and shows Not connected meanwhile; a change sent while it is down is refused with a toast).
const L = require('./lib');

(async () => {
  const t = new L.T('s06 two tabs, reload, restart');
  await L.ctl('/start', { fresh: true });
  await L.ctl('/delay', { claude: 0, ollama: 0 });
  await L.launch();
  const a = await L.open(t);
  const pid = await L.newProject(a, { name: 'Shared', eng: 'quick' });
  await a.waitForFunction(() => P.stories[P.originalId].an, null, { timeout: 15000 });
  const fid = await L.addFic(a, { title: 'Tam Rows Out', text: L.FIC, eng: 'quick' });
  await a.waitForFunction(id => SC[id], fid, { timeout: 15000 });
  // tab B (same browser profile: it opens the project used last)
  const b = await L.open(t, { ctx: a.context() });
  await b.waitForFunction(p => P.id === p, pid);
  t.check(true, 'second tab opens the project used last', '');
  // rename in A -> B
  await a.fill('#pname', 'Shared and renamed'); await a.press('#pname', 'Enter');
  await b.waitForFunction(() => P.name === 'Shared and renamed' && $('#pname').value === 'Shared and renamed');
  await b.waitForFunction(() => $('#projSel').selectedOptions[0].textContent === 'Shared and renamed');
  t.check(true, 'B sees the rename (title and project list)', '');
  // B adds a fanfic -> A
  const f2 = await L.addFic(b, { title: 'Ivy', text: L.FIC2, eng: 'quick' });
  await a.waitForFunction(id => P.ficIds.includes(id) && SC[id], f2, { timeout: 15000 });
  t.check(true, 'A sees the fanfic B added, with its score', '');
  // lane hidden in B -> A
  await b.click('#laneChips .chip >> nth=0');
  await a.waitForFunction(id => P.hidden.includes(id), fid);
  t.eq(await a.$$eval('#laneChips .chip', c => c.map(x => x.getAttribute('aria-pressed'))), ['false', 'true'], 'A shows the lane hidden');
  await b.click('#laneChips .chip >> nth=0');
  await a.waitForFunction(() => !P.hidden.length);
  // A edits a canon beat while B has it selected: B's selection is cleared, its detail follows
  const e0 = await a.evaluate(() => orig().an.events[0].id);
  await b.click(`#map [data-k="c|${e0}"]`);
  await a.click(`#map [data-k="c|${e0}"]`);
  await a.click('#detail button[data-act="editbeat"]');
  await a.fill('#dbLabel', 'Edited in tab A');
  await a.click('#dbOk');
  await b.waitForFunction(e => orig().an.events.find(x => x.id === e).title === 'Edited in tab A', e0);
  t.check(/Edited in tab A/.test(await b.textContent('#map')), 'B redraws the map with the new title', '');
  // undo in A after B's change of another field: Undone.
  await a.click('#bUndo');
  await L.waitToast(a, /^Undone/);
  await b.waitForFunction(e => orig().an.events.find(x => x.id === e).title !== 'Edited in tab A', e0);
  t.check(true, 'B sees A\'s undo', '');
  // a stale beat dialog: B opens the beat dialog, A re-analyses the original meanwhile
  await b.click(`#map [data-k="c|${e0}"]`);
  await b.click('#detail button[data-act="editbeat"]');
  await a.click('#t-sources');
  await a.click('#tabBody button[data-act="analyse"][data-eng="quick"]');
  await b.waitForFunction(() => JQ.jobs.filter(j => j.kind === 'analyse' && j.status === 'done').length >= 3, null, { timeout: 15000 });
  await b.waitForFunction(r => P.rev > r, await b.evaluate(() => P.rev));
  await b.fill('#dbLabel', 'Too late');
  await b.click('#dbOk');
  const st = await L.waitToast(b, /^ERR That text was analysed again/);
  t.check(st && !(await b.evaluate(() => $('#dlgBeat').open)), 'stale beat dialog refused with the stale toast and closed', st);
  // job progress seen in both tabs
  await L.ctl('/delay', { ollama: 40 });
  await a.click('#tabBody button[data-act="runopts"][data-sid="' + fid + '"]');
  await a.selectOption('#drEng', 'ollama');
  await a.click('#drGo');
  await b.waitForFunction(() => JQ.jobs.some(j => j.status === 'running' && j.eng === 'ollama'), null, { timeout: 10000 });
  await b.waitForFunction(() => !$('#job').hidden && /^Analysing “Tam Rows Out”/.test($('#jobL').textContent));
  t.check(true, 'B shows A\'s running job in its pill', '');
  // reload B while the job runs: the job carries on and B shows it again
  await L.reload(b);
  await b.waitForFunction(() => JQ.jobs.some(j => j.status === 'running'), null, { timeout: 10000 });
  t.check(true, 'after a reload the running job is still listed as running', '');
  // reload A (which queued it) too
  await L.reload(a);
  await a.waitForFunction(() => JQ.jobs.some(j => j.status === 'running'));
  const jobId = await a.evaluate(() => JQ.jobs.find(j => j.status === 'running').id);
  await a.waitForFunction(id => JQ.jobs.find(j => j.id === id).status === 'done', jobId, { timeout: 60000 });
  t.check(true, 'the job finished after the reloads', '');
  t.check(await a.evaluate(id => P.stories[id].engine === 'ollama', fid), 'its analysis landed in the project', '');

  // restart: one running, one queued (concurrency 1)
  await L.ctl('/delay', { ollama: 80 });
  await a.click('#t-sources');
  await a.evaluate(() => setQueue({ conc: 1 }));
  for (const sid of [fid, f2]) {
    await a.click(`#tabBody button[data-act="runopts"][data-sid="${sid}"]`);
    await a.selectOption('#drEng', 'ollama');
    await a.click('#drGo');
    await a.waitForFunction(s => JQ.jobs.some(j => j.sid === s && ['queued', 'running'].includes(j.status)), sid);
  }
  await a.waitForFunction(() => JQ.jobs.filter(j => j.status === 'running').length === 1 && JQ.jobs.filter(j => j.status === 'queued').length === 1);
  const before = await a.evaluate(() => JQ.jobs.filter(j => ['running', 'queued'].includes(j.status)).map(j => j.id));
  const stop = await L.ctl('/stop', {});
  t.check(stop.code === 0 && stop.seconds < 5, 'program stops promptly with a running job', stop);
  await a.waitForFunction(() => $('#status').textContent === 'Not connected', null, { timeout: 10000 });
  t.check(true, 'page says Not connected', '');
  // a change while it is down
  await L.clearToasts(a);
  await a.fill('#pname', 'While down'); await a.press('#pname', 'Enter');
  const off = await L.waitToast(a, /not answering/);
  t.eq(off, 'ERR Canon Beat Mapper is not answering, so that change was not saved.', 'offline toast');
  t.eq(await a.inputValue('#pname'), 'Shared and renamed', 'the name field shows the stored name again');
  const start = await L.ctl('/start', {});
  t.check(start.ok, 'program restarted', start);
  await a.waitForFunction(() => SRV.on && $('#status').textContent === 'Saved on this computer', null, { timeout: 20000 });
  t.check(true, 'page reconnected by itself', '');
  await b.waitForFunction(() => SRV.on, null, { timeout: 20000 });
  const jobsAfter = await a.evaluate(ids => ids.map(id => (JQ.jobs.find(j => j.id === id) || {}).status), before);
  t.check(jobsAfter.every(s => ['queued', 'running', 'done'].includes(s)), 'both jobs still in the queue after the restart', jobsAfter);
  await L.ctl('/delay', { ollama: 0 });
  await a.waitForFunction(ids => ids.every(id => (JQ.jobs.find(j => j.id === id) || {}).status === 'done'), before, { timeout: 60000 });
  t.check(true, 'both jobs finished after the restart', '');
  const resumed = await a.evaluate(id => JQ.jobs.find(j => j.id === id), before[0]);
  t.check(resumed.attempts >= 1, 'the interrupted job ran again', resumed);

  // deleting the project in B: A leaves it with a toast
  await b.click('#t-sources');
  await b.click('#tabBody button[data-act="delproject"]');
  await b.click('#dcYes');
  await L.waitToast(b, /^Project deleted\.$/);
  const gone = await L.waitToast(a, /deleted in another tab/);
  t.eq(gone, 'ERR This project was deleted in another tab.', 'A told the project was deleted elsewhere');
  await a.waitForFunction(() => P.sample);
  await b.waitForFunction(() => P.sample);
  t.check(true, 'both tabs show the example (no project left)', '');
  t.check(!a.errors.length && !b.errors.length, 'no console errors', [a.errors, b.errors]);
  await L.browser.close();
  t.done();
})().catch(e => { console.error(e); process.exitCode = 2; if (L.browser) L.browser.close(); });
