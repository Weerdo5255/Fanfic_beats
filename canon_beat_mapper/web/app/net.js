/* Canon Beat Mapper page: talking to the program. Requests, the per-tab request queue, applying answers, the event
   stream and resync, project actions, and the one-time migration from the browser version. */

/* ================= status line ================= */
let statusState = 'connecting';
let streamLost = false;      // the event stream dropped and has not said hello again
// extra: the reason of a failed save (status 'error')
function setStatus(st, extra) {
  statusState = st;
  const t = {
    connecting: 'Connecting…',
    loading: 'Loading project…',
    saving: 'Saving…',
    saved: 'Saved on this computer',
    sample: 'Example project. Your edits become a new project saved on this computer.',
    offline: 'Not connected',
    error: 'Save failed: ' + (extra || '')
  }[st] || '';
  $('#status').textContent = t;
}
// the status line when nothing is under way
const restStatus = () => setStatus(streamLost ? 'offline' : P && P.sample ? 'sample' : 'saved');
const offlineToast = () => toast('Canon Beat Mapper is not answering, so that change was not saved.', true);

/* ================= requests ================= */
// resolves {ok: true, data, headers} or {ok: false, status, code, message}; no answer, a timeout or an answer that
// is not JSON gives code 'offline'. blob: a successful answer is read as a Blob (exports).
async function api(method, path, body, { timeout = 15000, blob = false } = {}) {
  const ctl = new AbortController(); const timer = timeout ? setTimeout(() => ctl.abort(), timeout) : null;
  try {
    const opt = { method, cache: 'no-store', headers: { 'x-cbm': '1' }, signal: ctl.signal };
    if (body != null) { opt.body = typeof body === 'string' ? body : JSON.stringify(body); opt.headers['content-type'] = 'application/json'; }
    const res = await fetch(path, opt);
    const headers = Object.fromEntries(res.headers);
    if (res.ok && blob) return { ok: true, data: await res.blob(), headers };
    const j = await res.json().catch(() => undefined);
    if (res.ok && j !== undefined) return { ok: true, data: j, headers };
    if (j && j.error && j.error.code) return { ok: false, status: res.status, code: j.error.code, message: String(j.error.message || '') };
    return { ok: false, status: res.status, code: 'offline', message: '' };
  } catch (e) {
    return { ok: false, status: 0, code: 'offline', message: '' };
  } finally { clearTimeout(timer); }
}
const BIG_OPS = new Set(['add_fanfic', 'edit_story']);   // story texts: bodies up to 64 MB
const pidPath = pid => '/api/projects/' + encodeURIComponent(pid);

// the per-tab request queue: every request that changes a project or the queue waits for the answer to the one before
let sendTail = Promise.resolve(), sendN = 0;
const idleWaiters = [];
function send(fn) {
  if (!sendN++) setStatus('saving');
  const run = sendTail.then(fn).catch(e => { console.error(e); return { ok: false, status: 0, code: 'internal', message: String(e && e.message || e) }; });
  sendTail = run;
  return run.finally(() => {
    if (--sendN) return;
    if (statusState === 'saving') restStatus();
    for (const r of idleWaiters.splice(0)) r();
    if (heldEnds.size) setTimeout(announceHeld, 0);      // after the callers' own toasts
  });
}
// resolves once no request of the queue is under way
const idle = () => sendN ? new Promise(r => idleWaiters.push(r)) : Promise.resolve();
// the project a request for pid goes to: the example's edits go to the project they made from it
const pidFor = pid => pid === 'example' && exAlias ? exAlias : pid;
// disable the controls that sent a request until its answer arrives; returns a function that puts them back
function holdBusy(busy) {
  const els = (busy || []).filter(Boolean), was = els.map(b => b.disabled);
  els.forEach(b => { b.disabled = true; });
  return () => els.forEach((b, i) => { b.disabled = was[i]; });
}

// the page's reaction to an error answer; what: the kind of request ('op', 'job', 'jobcmd', 'create', 'import', ...)
function sendFailed(r, what, name) {
  const c = r.code;
  if (c === 'offline') { offlineToast(); setStatus('offline'); return; }
  if (c === 'write_failed') { toast(r.message, true); setStatus('error', r.message); return; }
  if (c === 'title_required' && name === 'save_beat') { const f = $('#dbLabel'); if (f) f.focus(); return; }
  if (c === 'title_required' || c === 'text_required') { const f = $(c === 'title_required' ? '#dsStoryTitle' : '#dsText'); if ($('#dlgStory').open) f.focus(); }
  else if (c === 'stale') { if ($('#dlgBeat').open) $('#dlgBeat').close(); render(); }
  else if (c === 'gone' && what === 'job') return;
  else if (c === 'not_found' && what === 'jobcmd') return;
  toast(r.message, true);
}
// toasts for a job an answer queued ({pid, job, dup, ahead}), as the browser version showed them
function jobToast(a, quiet) {
  const j = a && a.job; if (!j || quiet) return;
  if (a.dup) toast('That is already in the queue.');
  else if (j.eng !== 'quick') toast(`${j.kind === 'analyse' ? 'Analysis' : 'Comparison'} of “${trunc(j.stitle, 32)}” queued with ${engDesc(j.eng, j.model)}${a.ahead ? `, after ${a.ahead} other job${a.ahead === 1 ? '' : 's'}` : ''}.`);
}
// the toasts for the job an op or new-project answer queued, or for why the queue refused it (the caller's follow-up)
function jobFollow(d) {
  if (d.job) jobToast(d.job, false);
  else if (d.jobError && d.jobError.code !== 'gone') toast(d.jobError.message, true);
}
// a job this page queued: its end is announced even when another project is open. An end that came first is announced
// on a timer, after the toasts the caller shows for the answer that names the job (its queued toast).
function claimJob(id) {
  myJobs.add(id);
  const d = unclaimedEnds.get(id);
  if (d) { unclaimedEnds.delete(id); heldEnds.delete(id); setTimeout(() => onJobEnded(d), 0); }
}
const noteJob = a => { if (a && a.job) claimJob(a.job.id); };

// an edit of a project (design 5.4). Resolves the request's result; on success the answer is applied first, on an
// error the page reacts as design 8.3 says. Job toasts are the caller's (jobFollow).
function op(name, args = {}, { busy = [], pid = P.id } = {}) {
  const release = holdBusy(busy);
  return send(async () => {
    const reqPid = pidFor(pid);
    const r = await api('POST', pidPath(reqPid) + '/ops/' + name, { client: CLIENT, ...args }, { timeout: BIG_OPS.has(name) ? 120000 : 15000 });
    release();
    if (r.ok) { applyAnswer(r.data, reqPid); noteJob(r.data.job); } else sendFailed(r, 'op', name);
    return r;
  });
}
// queue an analysis ('analyse') or comparison ('compare') of story sid; resolves the request's result
function sendJob(kind, sid, { eng = null, model = null, deep = false, remember = false, quiet = false, pid = P.id } = {}) {
  return send(async () => {
    const reqPid = pidFor(pid);
    const r = await api('POST', '/api/jobs', { client: CLIENT, kind, pid: reqPid, sid, eng: eng || null, model: model == null ? null : model, deep: !!deep, remember: !!remember });
    if (r.ok) { applyAnswer(r.data, reqPid); jobToast(r.data, quiet); noteJob(r.data); } else sendFailed(r, 'job');
    return r;
  });
}
// queue every text not analysed yet ('unanalysed') or every comparison again ('compare-all') with the default engine
function sendBulk(which, { pid = P.id } = {}) {
  return send(async () => {
    const reqPid = pidFor(pid);
    const r = await api('POST', '/api/jobs/bulk', { client: CLIENT, pid: reqPid, which });
    if (!r.ok) { sendFailed(r, 'job'); return r; }
    const d = r.data, n = d.n;
    applyAnswer(d, reqPid);
    if (n) toast(`${n} ${which === 'compare-all' ? (n === 1 ? 'comparison' : 'comparisons') : (n === 1 ? 'analysis' : 'analyses')} queued with ${engDesc(d.eng, d.model)}.`);
    for (const id of d.ids || []) claimJob(id);
    return r;
  });
}
// a job command (cancel, retry, now, up, down, remove), or 'clear' (every finished job)
function jobCmd(cmd, id) {
  return send(async () => {
    const r = cmd === 'clear' ? await api('POST', '/api/jobs/clear', { client: CLIENT })
      : await api('POST', '/api/jobs/' + encodeURIComponent(id) + '/' + cmd, { client: CLIENT });
    if (!r.ok) sendFailed(r, 'jobcmd');
    return r;
  });
}
// pause or resume the queue, or set how many jobs run at once
function setQueue(o) {
  return send(async () => {
    const r = await api('POST', '/api/queue', { client: CLIENT, ...o });
    if (r.ok) onJobs(r.data); else sendFailed(r, 'queue');
    return r;
  });
}

/* ================= applying answers ================= */
// the open project's entry in the project list follows the view at once (the list event comes a moment later)
function syncListEntry() {
  if (!P || P.sample) return;
  const e = projList.find(x => x.id === P.id);
  if (e) { e.name = P.name; e.updated = P.updated; e.nf = P.ficIds.length; }
}
// the newest rev project events announced per pid, also for projects not shown yet (one being opened or just made)
const announced = new Map();
function installView(v) {
  const was = P && P.id;
  P = v; SC = v.scores || {}; VD = v.verdicts || {};
  seenRev = Math.max(v.id === was ? seenRev : announced.get(v.id) || 0, v.rev || 0);
  if (pendingSel.clear) ui.sel = null;
  if (ui.fic && !P.stories[ui.fic]) ui.fic = null;
  pendingSel = { clear: false };
  syncListEntry();
  if (seenRev > P.rev) fetchOpen();      // events announced a newer rev before this view arrived
}
const updUndo = () => { $('#bUndo').disabled = !undoAvail; };
// an op, enqueue or bulk answer, in the order the requests were sent. reqPid: the pid the request went to.
function applyAnswer(r, reqPid) {
  if (!r || !P) return;
  const rev = r.rev != null ? r.rev : r.project ? r.project.rev : null;
  if (reqPid === 'example' && r.pid !== 'example') {
    // the example became a project of its own: the tab shows it if it still shows the example
    exAlias = r.pid;
    if (P.sample && r.project) {
      installView(r.project); undoAvail = !!(r.undo && r.undo.available);
      lsSet('cbm:last', r.pid); updUndo(); renderProjSel(); render();
    }
    return;
  }
  if (r.pid !== pidFor(P.id)) return;      // the user switched to another project meanwhile
  if (rev != null && rev > P.rev) {
    if (r.project) { installView(r.project); renderProjSel(); render(); }
    else fetchOpen();                     // this request changed nothing, but the stored project is newer
  }
  if (r.undo) undoAvail = r.undo.available;
  updUndo();
}
// a project read (GET). force: an explicit open, a resync after hello, or the open after the project was deleted.
// Without force only a newer view of the open project is installed, so an older one never replaces a newer one.
function applyView(r, { force = false } = {}) {
  if (!force && (!P || r.pid !== pidFor(P.id) || !(r.rev > P.rev))) return false;
  installView(r.project);
  undoAvail = !!(r.undo && r.undo.available); updUndo();
  return true;
}
// fetch the open project while the event stream has announced a newer rev than the page shows (one fetch at a time)
let fetchingOpen = false;
async function fetchOpen() {
  if (fetchingOpen) return;
  fetchingOpen = true;
  try {
    for (let n = 0; n < 5 && P && !P.sample && seenRev > P.rev; n++) {
      const pid = P.id;
      const r = await api('GET', pidPath(pid) + '?client=' + CLIENT);
      if (r.ok) { if (applyView(r.data)) { renderProjSel(); render(); } }
      else { if (r.code === 'gone') projectGone(pid); break; }    // other failures: the next event or resync tries again
    }
  } finally { fetchingOpen = false; }
}
// a new project answer (new project, import): open it
function openAnswer(d) {
  exAlias = null; pendingSel = { clear: false };
  applyView(d, { force: true });
  undoAvail = !!(d.undo && d.undo.available); updUndo();
  lsSet('cbm:last', d.pid);
  ui.sel = null; ui.fic = null;
  renderProjSel(); render();
}

/* ================= project actions ================= */
let openSeq = 0;
let exampleView = null;      // the example as the program sent it at start, to leave a deleted project at once
// close the dialogs that act on the open project, so they cannot act on the project opened in its place (a cancelled confirmation answers no)
function closeProjDlgs() { for (const d of $$('#dlgConfirm, #dlgBeat, #dlgRun, #dlgExport, #dlgStory')) if (d.open && !(d.id === 'dlgStory' && ui.dlg && ui.dlg.mode === 'newproject')) d.close(); }
// leave the open project at once (it was deleted): show the example until the next project has loaded
function leaveProject() {
  if (exampleView) { P = structuredClone(exampleView); SC = P.scores || {}; VD = P.verdicts || {}; }
  exAlias = null; undoAvail = false; updUndo();
  ui.sel = null; ui.fic = null; ui.edit = null; closeProjDlgs(); renderProjSel(); render();
}
// the open project was deleted in another tab (or is gone): close it here and open another
function projectGone(pid) {
  if (!P || P.sample || P.id !== pid) return;
  projList = projList.filter(x => x.id !== pid);
  if (lsGet('cbm:last') === pid) lsSet('cbm:last', '');
  closeProjDlgs(); toast('This project was deleted in another tab.', true);
  leaveProject();
  openProject(projList[0] ? projList[0].id : 'example');
}
async function openProject(id) {
  const my = ++openSeq;
  await idle();           // edits already sent land before the switch
  if (my !== openSeq) return false;
  if (id !== 'example') setStatus('loading');
  // open=1: the program drops this page's undo history (and, for the example, the project its edits made)
  const r = await api('GET', pidPath(id) + '?client=' + CLIENT + '&open=1');
  if (my !== openSeq) return false;
  if (!r.ok) { toast('Could not load that project.', true); renderProjSel(); restStatus(); return false; }
  exAlias = null; pendingSel = { clear: false };
  applyView(r.data, { force: true });
  undoAvail = false; updUndo();
  if (id !== 'example') lsSet('cbm:last', id);
  ui.sel = null; ui.fic = null;
  restStatus(); renderProjSel(); render();
  return true;
}
async function deleteProject() {
  if (P.sample) { const next = projList[0]; if (next) openProject(next.id); else toast('This is the example. Create a project with New project.'); return; }
  const pid0 = P.id;
  const ok = await confirmBox('Delete this project?', `“${P.name}” and every text in it will be removed from this computer. Save a project file first if you may want it back.`, 'Delete project');
  if (!ok || pidFor(pid0) !== pidFor(P.id)) return;     // closed meanwhile (deleted in another tab): the project open now was not the one asked about
  const pid = pidFor(pid0);
  const r = await send(() => api('DELETE', pidPath(pid) + '?client=' + CLIENT));
  if (!r.ok) {
    if (r.code === 'offline') { offlineToast(); setStatus('offline'); }
    else toast(r.code === 'gone' ? r.message : 'Could not delete it.', true);
    return;
  }
  projList = projList.filter(p => p.id !== pid);
  if (lsGet('cbm:last') === pid) lsSet('cbm:last', '');
  toast('Project deleted.');
  if (pidFor(pid0) !== pidFor(P.id)) { renderProjSel(); return; }
  leaveProject();
  openProject(projList[0] ? projList[0].id : 'example');
}
// a new project from the story dialog: {name, title, author, text, analyse?: {eng, model, deep, remember}}
function createProject(args, { busy = [] } = {}) {
  const release = holdBusy(busy);
  return send(async () => {
    const r = await api('POST', '/api/projects', { client: CLIENT, ...args }, { timeout: 120000 });
    release();
    if (r.ok) { openAnswer(r.data); noteJob(r.data.job); } else sendFailed(r, 'create');
    return r;
  });
}
async function importProject(file) {
  let text; try { text = await file.text(); } catch (e) { toast('That file is not a project file.', true); return; }
  const r = await send(() => api('POST', '/api/import?client=' + CLIENT, text, { timeout: 120000 }));
  if (!r.ok) { sendFailed(r, 'import'); return; }
  openAnswer(r.data);
  toast(`Opened “${r.data.project.name}”.`);
}
async function undo() {
  if (!undoAvail) return;
  const r = await op('undo', {}, { busy: [$('#bUndo')] });
  if (!r.ok) return;
  const t = { all: 'Undone.', part: 'Undone in part: some of it was changed since, in another tab or by an analysis or comparison.', none: 'Nothing was undone: it was all changed since, in another tab or by an analysis or comparison.' }[(r.data.result || {}).outcome];
  if (t) toast(t);
}
// one export of the open project, as the program builds it, after this page's edits have landed. PNG is drawn by
// the page from the SVG: kind 'png' fetches the svg with the file name of the PNG. Rejects with {code, message}.
async function exportFile(kind) {
  await idle();
  const k = kind === 'png' ? 'svg' : kind;
  const q = new URLSearchParams({ client: CLIENT, zoom: String(ui.zoom), date: new Date().toLocaleDateString() });
  if (ui.fic) q.set('fic', ui.fic);
  const r = await api('GET', pidPath(pidFor(P.id)) + '/export/' + k + '?' + q, null, { timeout: 0, blob: true });
  if (!r.ok) throw r;
  const m = /filename="([^"]*)"/.exec(r.headers['content-disposition'] || '');
  let name = m ? m[1] : 'export.' + k;
  if (kind === 'png') name = name.replace(/\.svg$/, '.png');
  return { blob: r.data, name, w: Number(r.headers['x-cbm-width']), h: Number(r.headers['x-cbm-height']) };
}

/* ================= engine settings ================= */
function setCfg(c) {
  SRV.cfg = c; SRV.at = Date.now();
  if (c.ollama && Array.isArray(c.ollama.models) && c.ollama.models.length) SRV.models.ollama = c.ollama.models.map(m => typeof m === 'string' ? { id: m, name: m } : { id: String(m.id || m.name), name: String(m.name || m.id) });
}
// read the config again; deep: the program checks both engines first. Resolves whether it answered.
async function probeServer(deep) {
  const r = await api('GET', '/api/config' + (deep ? '?probe=1' : ''), null, { timeout: deep ? 30000 : 8000 });
  if (r.ok && r.data && r.data.app === 'canon-beat-mapper') { setCfg(r.data); return true; }
  return false;
}

/* ================= the event stream ================= */
let evCtl = null, evTimer = null, evDelay = 1000;
let firstProjects = true, firstJobs = true;
// read the program's event stream; on end or error reconnect after 1 s, doubling to 10 s (reset by hello)
async function openEvents() {
  clearTimeout(evTimer); evTimer = null;
  if (evCtl) return;
  const ctl = new AbortController(); evCtl = ctl;
  let last = Date.now();
  const dog = setInterval(() => { if (Date.now() - last > 40000) ctl.abort(); }, 5000);   // pings come every 15 s
  try {
    const res = await fetch('/api/events?client=' + CLIENT, { headers: { 'x-cbm': '1' }, cache: 'no-store', signal: ctl.signal });
    if (!res.ok || !res.body) throw new Error('The event stream answered ' + res.status);
    const rd = res.body.getReader(), dec = new TextDecoder();
    let buf = '';
    for (;;) {
      const { value, done } = await rd.read();
      if (done) break;
      last = Date.now();
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n')) >= 0) {
        const line = buf.slice(0, i); buf = buf.slice(i + 1);
        if (!line.trim()) continue;
        let m; try { m = JSON.parse(line); } catch (e) { continue; }
        try { onEvent(m); } catch (e) { console.error(e); }
      }
    }
  } catch (e) { }
  clearInterval(dog);
  if (evCtl !== ctl) return;      // closed on purpose
  evCtl = null; SRV.on = false; streamLost = true;
  setStatus('offline');
  evTimer = setTimeout(openEvents, evDelay); evDelay = Math.min(evDelay * 2, 10000);
}
// close the stream on purpose (a tab hidden for a while); openEvents() opens it again
function closeEvents() {
  clearTimeout(evTimer); evTimer = null;
  const c = evCtl; evCtl = null; SRV.on = false;
  if (c) c.abort();
}
function onEvent(d) {
  switch (d.type) {
    case 'hello': onHello(d); break;
    case 'ping': clockOffset = d.now - Date.now(); break;
    case 'config': onConfig(d); break;
    case 'projects': onProjects(d); break;
    case 'project': onProject(d); break;
    case 'jobs':
      onJobs(d);
      // the browser version's settings and projects are looked at once, when the program's state is known
      if (firstJobs) { firstJobs = false; migratePrefs(); checkMigration(); }
      break;
    case 'progress': onProgress(d); break;
    case 'jobEnded': onJobEnded(d); break;
  }
}
function onHello(d) {
  clockOffset = d.now - Date.now();
  SRV.on = true; JQ.seq = -1; streamLost = false; evDelay = 1000;
  if (sendN) setStatus('saving'); else restStatus();     // send() puts the status back once the last one is answered
  resync();
}
// after (re)connecting: the snapshots follow hello; only the open project is fetched
async function resync() {
  if (!P || P.sample) return;
  const pid = P.id;
  const r = await api('GET', pidPath(pid) + '?client=' + CLIENT);
  if (!P || P.id !== pid) return;
  if (r.ok) { applyView(r.data, { force: true }); renderProjSel(); render(); }
  else if (r.code === 'gone') projectGone(pid);
}
function onConfig(d) {
  const deflt = () => defEng() + ' ' + defModel(defEng()), was = deflt();
  setCfg(d);
  updEngineUi();
  if ($('#dlgEng').open) updEngStatus();
  if (!P) return;
  // the Analyse buttons of the map and the Scores tab name the default engine
  const moved = deflt() !== was;
  if (moved && !mapReady()) keepFocus(drawMap);
  if (moved || ui.tab === 'sources') keepFocus(renderTab);
}
function onProjects(d) {
  projList = Array.isArray(d.list) ? d.list : [];
  syncListEntry(); renderProjSel();
  if (!firstProjects) return;
  firstProjects = false;
  // at start, open the project used last, or the newest
  if (P && P.sample && !exAlias && projList.length) {
    const want = lsGet('cbm:last');
    openProject(projList.some(p => p.id === want) ? want : projList[0].id);
  }
}
function onProject(d) {
  if (d.deleted) announced.delete(d.pid); else announced.set(d.pid, Math.max(announced.get(d.pid) || 0, d.rev));
  if (!P || P.sample || d.pid !== P.id) return;
  if (d.deleted) { if (d.by !== CLIENT) projectGone(d.pid); return; }
  seenRev = Math.max(seenRev, d.rev);
  // any analysis stored into the open project clears the selection; so does another tab's change of the selected story
  const s = ui.sel, ssid = s ? (s.t === 'c' ? P.originalId : s.fid) : null;
  const clear = d.jobKind === 'analyse' || (d.by !== CLIENT && !!ssid && (d.changed || []).includes(ssid));
  if (d.rev > P.rev) { if (clear) pendingSel.clear = true; fetchOpen(); }
  else if (clear && ui.sel) { ui.sel = null; render(); }      // the view shown already has that change
}
function onJobs(d) {
  if (!(d.seq > JQ.seq)) return;      // older than the list the page has
  JQ = d; clockOffset = d.now - Date.now();
  scheduleJobsUi(true);
}
function onProgress(d) {
  if (!(d.seq > JQ.seq)) return;
  JQ.seq = d.seq; clockOffset = d.now - Date.now();
  const j = jobById(d.id); if (!j) return;
  for (const k of ['status', 'step', 'sub', 'prog', 'chars', 'modelUsed', 'usage']) if (k in d) j[k] = d[k];
  scheduleJobsUi(false);
}
// a job ended: say so if it belongs to the open project or this page queued it. The end of a job not known as this
// page's waits while a request of this page is under way: that request may be the one that queued it, and a job can
// end before the answer that queued it arrives (that answer's queued toast comes first).
function onJobEnded(d) {
  const j = d.job; if (!j || !P) return;
  if (!myJobs.has(j.id) && (j.pid !== P.id || sendN)) {
    unclaimedEnds.set(j.id, d);
    if (j.pid === P.id) heldEnds.add(j.id);
    if (unclaimedEnds.size > 50) unclaimedEnds.delete(unclaimedEnds.keys().next().value);
    return;
  }
  if (d.outcome === 'done') toast(`${j.kind === 'analyse' ? 'Analysed' : 'Compared'} “${trunc(j.stitle, 36)}”${j.note ? `; ${j.note}` : ''}.`);
  else if (d.outcome === 'failed') toast(`Could not ${j.kind === 'analyse' ? 'analyse' : 'compare'} “${trunc(j.stitle, 30)}”: ${j.error}`, true);
}
// once no request is under way: announce the held ends that no answer claimed (jobs another tab queued)
function announceHeld() {
  if (sendN) return;
  for (const id of [...heldEnds]) {
    heldEnds.delete(id);
    const d = unclaimedEnds.get(id);
    if (d) { unclaimedEnds.delete(id); onJobEnded(d); }
  }
}

/* ================= the browser version's data ================= */
// the browser version kept the engine choices and queue settings in this browser: hand them to the program once,
// unless a choice was already made there, then forget them
async function migratePrefs() {
  const c = SRV.cfg; if (!c) return;
  const body = { client: CLIENT }, sent = [];
  const e = lsGet('cbm:engine');
  if (e != null) { if (c.prefs.engine === '' && (e === 'api' || e === 'ollama' || e === 'quick')) { body.engine = e; sent.push('cbm:engine'); } else lsDel('cbm:engine'); }
  for (const k of ['api', 'ollama']) {
    const v = lsGet('cbm:model:' + k); if (v == null) continue;
    if (v && c.prefs.models[k] === '') { (body.models = body.models || {})[k] = v; sent.push('cbm:model:' + k); } else lsDel('cbm:model:' + k);
  }
  if (sent.length) { const r = await api('POST', '/api/prefs', body, { timeout: 15000 }); if (r.ok) sent.forEach(lsDel); }
  const qp = lsGet('cbm:qpaused');
  if (qp != null) { if (qp === '1' && JQ.paused === false) { if ((await setQueue({ paused: true })).ok) lsDel('cbm:qpaused'); } else lsDel('cbm:qpaused'); }
  const qc = lsGet('cbm:qconc'), n = clamp(Math.floor(Number(qc)) || 1, 1, 3);
  if (qc != null) { if (n !== 1 && JQ.conc === 1) { if ((await setQueue({ conc: n })).ok) lsDel('cbm:qconc'); } else lsDel('cbm:qconc'); }
}
// the browser version's projects, read from its database without creating it; null when there is none
function readOldProjects(countOnly) {
  return new Promise(res => {
    if (!window.indexedDB) { res(null); return; }
    let req; try { req = indexedDB.open('canon-beat-mapper'); } catch (e) { res(null); return; }
    req.onupgradeneeded = () => { try { req.transaction.abort(); } catch (e) { } };   // it did not exist: create nothing
    req.onerror = () => res(null);
    req.onblocked = () => res(null);
    req.onsuccess = () => {
      const db = req.result;
      try {
        if (!db.objectStoreNames.contains('projects')) { db.close(); res(null); return; }
        const tx = db.transaction('projects', 'readonly'), os = tx.objectStore('projects');
        const q = countOnly ? os.count() : os.getAll();
        q.onsuccess = () => res(q.result);
        q.onerror = () => res(null);
        tx.oncomplete = tx.onabort = () => db.close();
      } catch (e) { db.close(); res(null); }
    };
  });
}
async function checkMigration() {
  if (lsGet('cbm:migrated')) return;
  const n = await readOldProjects(true);
  if (!n) return;
  $('#migText').textContent = n === 1 ? '1 project from the browser version is stored in this browser.' : `${n} projects from the browser version are stored in this browser.`;
  $('#migBanner').hidden = false;
}
// one tab at a time imports (where the browser has Web Locks); a tab that waited finds the import done
async function runMigration() {
  $('#migGo').disabled = true; $('#migNo').disabled = true;
  try { await (navigator.locks ? navigator.locks.request('cbm:migration', importOld) : importOld()); }
  finally { $('#migGo').disabled = false; $('#migNo').disabled = false; }
}
// the ids of the records the program has accepted so far (cbm:imported), so that trying again sends only the others
function importedIds() {
  try { const v = JSON.parse(lsGet('cbm:imported') || '[]'); return new Set(Array.isArray(v) ? v : []); } catch (e) { return new Set(); }
}
async function importOld() {
  if (lsGet('cbm:migrated')) { $('#migBanner').hidden = true; return; }     // imported or dismissed in another tab
  const list = await readOldProjects(false) || [], done = importedIds();
  let ok = 0, offline = false;
  for (const rec of list) {
    if (done.has(rec.id)) { ok++; continue; }
    const body = JSON.stringify({ format: 'canon-beat-mapper', version: 1, exported: new Date().toISOString(), project: rec });
    const r = await send(() => api('POST', '/api/import?client=' + CLIENT, body, { timeout: 120000 }));
    if (r.ok) { ok++; done.add(rec.id); lsSet('cbm:imported', JSON.stringify([...done])); }
    else if (r.code === 'offline') { offline = true; break; }
  }
  if (offline) { offlineToast(); setStatus('offline'); return; }   // the banner stays, to try again
  endMigration();
  undoAvail = false; updUndo();      // importing drops this page's undo history
  const n = list.length;
  toast(ok === n ? (n === 1 ? 'Imported 1 project.' : `Imported ${n} projects.`) : `Imported ${ok} of ${n} projects. The others could not be read.`, ok !== n);
}
// imported or dismissed: not offered again, in this tab or another (main.js hides the others' banners)
function endMigration() { lsSet('cbm:migrated', '1'); lsDel('cbm:imported'); $('#migBanner').hidden = true; }

// the program is not running (or the page was opened from a file): say how to start it, the page behind it inert
function showStartMsg(retry) {
  for (const n of document.body.children) if (n.id !== 'startMsg') n.inert = true;
  $('#startMsg').hidden = false; $('#startRetry').hidden = !retry;
  if (retry) $('#startRetry').focus();
}
