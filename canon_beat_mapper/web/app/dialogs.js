/* Canon Beat Mapper page: toasts and the dialogs (story, copy, beat, run options, engine settings, exports).
   Each dialog sends its request through net.js and shows the answer; the program decides and stores. */

/* ================= toast ================= */
let toastT = null;
function toast(msg, err) { const t = $('#toast'); t.textContent = msg; t.className = 'toast' + (err ? ' err' : ''); t.hidden = false; clearTimeout(toastT); toastT = setTimeout(() => t.hidden = true, err ? 6500 : 2800); }
/* ================= dialogs ================= */
function confirmBox(title, msg, yes = 'Confirm') {
  return new Promise(res => { const d = $('#dlgConfirm'); $('#dcTitle').textContent = title; $('#dcMsg').textContent = msg; $('#dcYes').textContent = yes; d.returnValue = ''; d.onclose = () => res(d.returnValue === 'yes'); d.showModal(); });
}
function setDsTab(which) {
  $$('#dsTabs .tab').forEach(b => b.setAttribute('aria-selected', String(b.dataset.dt === which)));
  $('#dsPaste').hidden = which !== 'paste'; $('#dsOther').hidden = which !== 'other';
  $('#dsSave').hidden = which !== 'paste'; $('#dsGo').hidden = which !== 'paste';
  if (which === 'other') loadOtherList();
}
async function loadOtherList() {
  const box = $('#dsOtherList'); box.innerHTML = '<p class="note">Loading…</p>';
  const r = await api('GET', '/api/fanfics?exclude=' + encodeURIComponent(P.id) + '&client=' + CLIENT);
  const list = r.ok && Array.isArray(r.data.fanfics) ? r.data.fanfics : [];
  box.innerHTML = list.length ? list.map((x, i) => `<label><input type="radio" name="dsOther" value="${i}"><span><b>${esc(x.title)}</b><br><span class="note">${esc(x.pname)}${x.author ? ' · ' + esc(x.author) : ''}${x.analysed ? '' : ' · not analysed'}</span></span><button class="btn sm pri" type="button" data-copy="${i}" style="margin-left:auto">Add</button></label>`).join('') : '<p class="note">No fanfics in your other projects yet.</p>';
  box._list = list;
}
/* ---------- engine pickers ---------- */
function fillEngSel(sel, cur) {
  sel.innerHTML = ['api', 'ollama', 'quick'].map(e => { const st = engState(e); return `<option value="${e}"${engUsable(e) ? '' : ' disabled'}>${esc(ENG[e].name)}${st.ok ? '' : ` (${esc(st.why || 'unavailable')})`}</option>`; }).join('');
  sel.value = engUsable(cur) ? cur : 'quick';
}
async function fillModelSel(sel, eng, cur) {
  const same = sel.dataset.eng === eng; sel.dataset.eng = eng;     // set first, so a late repaint for another engine is dropped
  if (!isSrvEng(eng)) { sel.innerHTML = '<option value="">No model needed</option>'; sel.disabled = true; return; }
  sel.disabled = false;
  const paint = (list, keep) => {      // keep the shown choice only if it belongs to this engine
    const def = srvDefModel(eng); const want = (keep && sel.value) || cur || '';
    const ids = list.map(m => m.id).filter(id => !sameModel(id, def));
    if (want && !ids.includes(want) && !sameModel(want, def)) ids.unshift(want);
    sel.innerHTML = `<option value="">Default${def ? `: ${esc(def)}` : ''}</option>` + ids.map(id => `<option value="${esc(id)}">${esc(id)}</option>`).join('');
    sel.value = ids.includes(want) ? want : '';
  };
  paint(SRV.models[eng] || [], same);
  const list = await modelList(eng);
  if (sel.dataset.eng === eng) paint(list, true);
}
function engNoteText(eng) {
  const o = (SRV.cfg && SRV.cfg.ollama) || {};
  const local = /^(https?:\/\/)?(localhost|127\.|\[?::1)/i.test(o.host || 'localhost');
  return {
    api: 'The Claude API reads for story function and motive. Canon Beat Mapper sends the text with the key from your .env file. Long texts are read in parts.',
    ollama: `A model in Ollama ${local ? 'on this computer' : `at ${o.host}`} reads the text${local ? ', so it never leaves your machine' : ''}. Local models are slower and less exact than Claude; long texts are read in parts sized to the model's context (${Number(o.numCtx || 16384).toLocaleString()} tokens).${o.ready === false ? ' Ollama is not reachable right now: jobs will wait and retry.' : ''}`,
    quick: 'Quick analysis finds events and names by keywords, without a model. Treat its matches as a starting point.'
  }[eng] || '';
}
function updEngineUi() {
  const sel = $('#dsEngSel'); if (!sel.options.length) return;
  const was = sel.value; fillEngSel(sel, sel.dataset.auto ? defEng() : was);     // follow the default until the user picks an engine
  if (sel.value !== was) fillModelSel($('#dsModel'), sel.value, defModel(sel.value));
  $('#dsDeep').disabled = sel.value === 'quick';
  $('#dsEngNote').innerHTML = `${esc(engNoteText(sel.value))} <button class="linkbtn" type="button" data-act="engines">Engine settings</button>`;
}
async function openStoryDlg(mode, sid) {
  const d = ui.dlg = { mode, sid, pid: P.id, base: null };
  const s = sid ? P.stories[sid] : null;
  $('#dsTitle').textContent = { addfic: 'Add a fanfic', newproject: 'New comparison project', edit: `Edit “${trunc(s ? s.title : '', 40)}”` }[mode];
  $('#dsNameRow').hidden = mode !== 'newproject';
  $('#dsTitleLbl').textContent = mode === 'newproject' || (s && s.role === 'original') ? 'Original title' : 'Fanfic title';
  $('#dsTabs').hidden = mode !== 'addfic';
  // the view has no story texts: an edit waits for the text before it can be saved
  const loading = mode === 'edit';
  $('#dsName').value = ''; $('#dsStoryTitle').value = s ? s.title : ''; $('#dsAuthor').value = s ? s.author : ''; $('#dsText').value = loading ? 'Loading…' : '';
  $('#dsText').readOnly = loading; $('#dsSave').disabled = loading; $('#dsGo').disabled = loading;
  $('#dsGo').textContent = mode === 'edit' ? 'Save and re-analyse' : mode === 'newproject' ? 'Create and analyse' : 'Add and analyse';
  $('#dsSave').textContent = mode === 'edit' ? 'Save' : mode === 'newproject' ? 'Create without analysing' : 'Add without analysing';
  const de = defEng(), es = $('#dsEngSel'); fillEngSel(es, de); es.dataset.auto = '1'; fillModelSel($('#dsModel'), es.value, defModel(es.value)); $('#dsDeep').checked = false;
  updEngineUi(); updWc(); setDsTab('paste');
  $('#dlgStory').showModal();
  (mode === 'newproject' ? $('#dsName') : $('#dsStoryTitle')).focus();
  if (!loading) return;
  // only changed fields are sent: the title and author the dialog opened with, and the text once it has loaded
  d.base = { title: $('#dsStoryTitle').value.trim(), author: $('#dsAuthor').value.trim(), text: null };
  const r = await api('GET', '/api/projects/' + encodeURIComponent(pidFor(d.pid)) + '/stories/' + encodeURIComponent(sid) + '/text?client=' + CLIENT);
  if (ui.dlg !== d || !$('#dlgStory').open) return;
  if (!r.ok) { $('#dlgStory').close(); toast('Could not load that text.', true); return; }
  $('#dsText').value = r.data.text; $('#dsText').readOnly = false; $('#dsSave').disabled = false; $('#dsGo').disabled = false; updWc();
  d.base.text = $('#dsText').value;
}
const updWc = () => { const n = wordCount($('#dsText').value); $('#dsWc').textContent = `${n.toLocaleString()} words${n > 25000 ? ' · long texts are read in parts' : ''}`; };
async function readFile(file) {
  const t = await file.text();
  if (/\.html?$/i.test(file.name) || /^\s*<(!doctype|html)/i.test(t)) {
    const doc = new DOMParser().parseFromString(t, 'text/html');
    doc.querySelectorAll('script,style,noscript').forEach(n => n.remove());
    doc.querySelectorAll('p,div,br,h1,h2,h3,h4,li,blockquote').forEach(n => n.append('\n'));
    return (doc.body ? doc.body.textContent : '').replace(/\n{3,}/g, '\n\n').trim();
  }
  return t;
}
async function loadIntoText(file) {
  if (!file) return;
  if (/\.(docx?|pdf|epub)$/i.test(file.name)) { toast('Save that file as plain text or HTML first, then load it.', true); return; }
  try { $('#dsText').value = await readFile(file); if (!$('#dsStoryTitle').value) $('#dsStoryTitle').value = file.name.replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' '); updWc(); } catch (e) { toast('Could not read that file.', true); }
}
async function submitStory(analyseNow) {
  const d = ui.dlg;
  if (d.mode !== 'newproject' && (pidFor(d.pid) !== pidFor(P.id) || (d.mode === 'edit' && !P.stories[d.sid]))) { $('#dlgStory').close(); toast('That project or text was closed or removed while the dialog was open, so nothing was saved.', true); return; }
  const title = $('#dsStoryTitle').value.trim(); const text = $('#dsText').value; const author = $('#dsAuthor').value.trim();
  if (!title) { $('#dsStoryTitle').focus(); toast('Give it a title.', true); return; }
  if (analyseNow && !text.trim()) { $('#dsText').focus(); toast('Paste or load the text to analyse.', true); return; }
  const eng = $('#dsEngSel').value || 'quick', model = isSrvEng(eng) ? $('#dsModel').value : '', deep = eng !== 'quick' && $('#dsDeep').checked;
  const analyse = analyseNow ? { eng, model, deep, remember: eng !== 'quick' } : undefined;
  const busy = [$('#dsSave'), $('#dsGo')];
  let r;
  if (d.mode === 'newproject') r = await createProject({ name: $('#dsName').value.trim(), title, author, text, analyse }, { busy });
  else if (d.mode === 'addfic') r = await op('add_fanfic', { title, author, text, analyse }, { busy, pid: d.pid });
  else {
    const changed = {}, b = d.base;
    if (title !== b.title) changed.title = title;
    if (author !== b.author) changed.author = author;
    if (text !== b.text) changed.text = text;
    r = await op('edit_story', { sid: d.sid, ...changed, analyse }, { busy, pid: d.pid });
  }
  if (!r.ok) return;
  if (ui.dlg === d) $('#dlgStory').close();
  if (d.mode === 'addfic' && r.data.pid === pidFor(P.id)) { ui.fic = r.data.result.sid; render(); }
  jobFollow(r.data);
}
async function copyFromOther(i) {
  const list = $('#dsOtherList')._list || []; const x = list[i]; if (!x) return;
  const d = ui.dlg; $('#dlgStory').close();
  if (pidFor(d.pid) !== pidFor(P.id)) { toast('That project was closed while the dialog was open, so nothing was added.', true); return; }
  const r = await op('copy_fanfic', { fromPid: x.pid, fromSid: x.sid }, { pid: d.pid });
  if (!r.ok) return;
  if (r.data.pid === pidFor(P.id)) { ui.fic = r.data.result.sid; render(); }
  toast(`Added “${r.data.result.title}”.`);
  jobFollow(r.data);
}
function openBeatDlg(sid, eid, pos) {
  const s = P.stories[sid]; if (!s || !s.an) return;
  const e = eid ? s.an.events.find(x => x.id === eid) : null;
  $('#dbTitle').textContent = e ? (s.role === 'original' ? 'Edit canon beat' : 'Edit or rematch beat') : 'Add a beat';
  $('#dbLabel').value = e ? e.title : ''; $('#dbSum').value = e ? e.summary : ''; $('#dbWeight').value = e ? e.weight : 'minor';
  const fns = [...new Set([...FNS, e ? e.fn : ''])].filter(Boolean);
  $('#dbFn').innerHTML = fns.map(f => `<option${e && e.fn === f ? ' selected' : ''}>${esc(f)}</option>`).join('');
  const p0 = e ? e.pos : clamp(Number(pos) + 2, 0, 100); $('#dbPos').value = Math.round(p0); $('#dbPosOut').textContent = Math.round(p0) + '%';
  const o = orig(); const isFic = s.role === 'fanfic' && s.al && !s.al.stale && o && o.an;
  // the analyses the dialog was built from: the program changes nothing if one of them changed meanwhile
  ui.edit = { pid: P.id, sid, eid: e ? e.id : null, base: { anFp: s.anFp, origAnFp: o ? o.anFp : '', alFp: isFic ? s.alFp : '' } };
  $('#dbMatchBox').hidden = !isFic; $('#dbNoteRow').hidden = !isFic;
  if (isFic) {
    const b = e ? s.al.beats[e.id] : null;
    $('#dbMatch').innerHTML = `<option value="">None: new in this fic</option>` + o.an.events.map((x, i) => `<option value="${esc(x.id)}"${b && b.o === x.id ? ' selected' : ''}>${i + 1}. ${esc(trunc(x.title, 50))}</option>`).join('');
    $('#dbRel').value = b && b.o ? b.rel : 'same'; $('#dbNote').value = b ? b.note || '' : '';
    $('#dbRel').disabled = !$('#dbMatch').value;
  }
  $('#dbDel').hidden = !e;
  $('#dlgBeat').showModal(); $('#dbLabel').focus();
}
// the beat dialog's project was closed while it was open: change nothing
function beatDlgGone() {
  $('#dlgBeat').close(); render();
  toast('That text was analysed again, or this beat or its match was removed, while the dialog was open, so the beat was not changed. Open it again.', true);
}
async function saveBeat() {
  const d = ui.edit; if (!d || $('#dbOk').disabled) return;     // disabled: this dialog's request is under way
  if (pidFor(d.pid) !== pidFor(P.id)) { beatDlgGone(); return; }
  const title = $('#dbLabel').value.trim(); if (!title) { $('#dbLabel').focus(); return; }
  const args = { sid: d.sid, eid: d.eid, base: d.base, title, summary: $('#dbSum').value.trim(), weight: $('#dbWeight').value, fn: $('#dbFn').value, pos: Number($('#dbPos').value) };
  if (d.base.alFp) args.match = { o: $('#dbMatch').value || null, rel: $('#dbRel').value, note: $('#dbNote').value.trim() };
  const r = await op('save_beat', args, { busy: [$('#dbOk'), $('#dbDel')], pid: d.pid });
  if (!r.ok) return;
  if (ui.edit === d) $('#dlgBeat').close();
  const s = P.stories[d.sid];
  if (r.data.pid === pidFor(P.id) && s) { ui.sel = { t: s.role === 'original' ? 'c' : 'f', fid: d.sid, id: r.data.result.eid }; render(); revealSel(); }   // zoom in if the beat is below the current level
  if (r.data.result.matchSkipped) toast("A new comparison came in while the dialog was open, so the beat's match was not changed. Open it again to change it.");
}
async function deleteBeat() {
  const d = ui.edit; if (!d || $('#dbDel').disabled) return;
  if (pidFor(d.pid) !== pidFor(P.id)) { beatDlgGone(); return; }
  const r = await op('delete_beat', { sid: d.sid, eid: d.eid, base: d.base }, { busy: [$('#dbOk'), $('#dbDel')], pid: d.pid });
  if (!r.ok) return;
  if (ui.edit === d) $('#dlgBeat').close();
  if (r.data.pid === pidFor(P.id)) { ui.sel = null; render(); }
  toast('Beat deleted. Undo is above the map.');
}

/* ---------- run options ---------- */
function openRunDlg(kind, sid) {
  const s = P.stories[sid]; if (!s) return;
  ui.run = { pid: P.id, kind, sid };
  $('#drTitle').textContent = `${kind === 'analyse' ? 'Analyse' : 'Compare'} “${trunc(s.title, 40)}”`;
  $('#drLede').textContent = kind === 'analyse'
    ? (s.role === 'original' ? "Maps the original's beats, characters and motives. Every analysed fanfic is then compared with it again." : "Maps this fanfic's beats, characters and motives, then compares them with the original.")
    : "Matches this fanfic's beats and characters with the original again, keeping both analyses as they are.";
  $('#drDeepRow').hidden = kind !== 'analyse';
  const de = defEng(); fillEngSel($('#drEng'), de); fillModelSel($('#drModel'), $('#drEng').value, defModel($('#drEng').value));
  $('#drDeep').checked = false; $('#drRemember').checked = true; updRunUi();
  $('#dlgRun').showModal();
}
function updRunUi() { const e = $('#drEng').value; $('#drDeep').disabled = e === 'quick'; $('#drNote').textContent = engNoteText(e); $('#drGo').textContent = e === 'quick' ? 'Run now' : 'Add to queue'; }
function runFromDlg() {
  const r = ui.run; if (!r) return;
  const eng = $('#drEng').value, model = isSrvEng(eng) ? $('#drModel').value : '', deep = r.kind === 'analyse' && eng !== 'quick' && $('#drDeep').checked;
  $('#dlgRun').close();
  sendJob(r.kind, r.sid, { eng, model, deep, remember: $('#drRemember').checked && eng !== 'quick', pid: r.pid }).then(() => { if (ui.tab === 'sources') renderTab(); });
}

/* ---------- engine settings (written to .env by Canon Beat Mapper) ---------- */
const EFFORTS = ['low', 'medium', 'high', 'xhigh', 'max'];
let engShown = null;      // the settings the form was filled from
async function openEngDlg() {
  $('#engMsg').textContent = '';
  for (const d of $$('dialog[open]')) if (d.id !== 'dlgEng' && d.id !== 'dlgStory' && d.id !== 'dlgRun') d.close();   // those two stay open underneath
  renderEngBody(); $('#dlgEng').showModal();
  const was = SRV.on; $('#engMsg').textContent = 'Checking engines…';
  await probeServer(true);
  if (!$('#dlgEng').open) return;
  if (was !== SRV.on || !engChanges()) renderEngBody(); else updEngStatus();     // refill untouched fields with what .env holds now
  $('#engMsg').textContent = ''; render();
  if (SRV.on) modelList('api').then(updEngLists);
}
const stLine = (ok, txt) => `<span class="dot ${ok === true ? 'ok' : ok === false ? 'bad' : ''}"></span><span>${txt}</span>`;
function renderEngBody() {
  engShown = SRV.cfg;
  const c = SRV.cfg || {}, a = c.anthropic || {}, o = c.ollama || {};
  $('#engBody').innerHTML = `
  <fieldset class="eng"><legend>Claude API</legend>
    <div class="estat" id="esApi"></div>
    <label class="f">API key <span class="h">${a.keySet ? `a key ending ${esc(a.keyHint || '')} is saved; leave blank to keep it` : 'from console.anthropic.com; or leave blank and sign in with ant auth login'}</span><input type="password" id="eaKey" autocomplete="new-password" spellcheck="false" placeholder="${a.keySet ? 'Keep the saved key' : 'sk-ant-…'}"></label>
    ${a.keySet ? '<label class="chk"><input type="checkbox" id="eaClear"> Remove the saved key</label>' : ''}
    <div class="frow"><label class="f">Model<input type="text" id="eaModel" list="eaModels" value="${esc(a.model || '')}" spellcheck="false" autocomplete="off"><datalist id="eaModels"></datalist></label>
    <label class="f">Effort <span class="h">deep reads go one step higher</span><select id="eaEffort">${EFFORTS.map(x => `<option value="${x}"${x === (a.effort || 'high') ? ' selected' : ''}>${x}</option>`).join('')}</select></label></div>
    <div><button class="btn sm" type="button" data-etest="anthropic">Test</button> <span class="note" id="etAnthropic" role="status"></span></div>
  </fieldset>
  <fieldset class="eng"><legend>Ollama</legend>
    <div class="estat" id="esOll"></div>
    <div class="frow"><label class="f">Host<input type="url" id="eoHost" value="${esc(o.host || '')}" spellcheck="false" autocomplete="off"></label>
    <label class="f">Model<input type="text" id="eoModel" list="eoModels" value="${esc(o.model || '')}" spellcheck="false" autocomplete="off" placeholder="e.g. llama3.1"><datalist id="eoModels"></datalist></label></div>
    <div class="frow"><label class="f">Context size <span class="h">num_ctx, in tokens; 16384 or more suits long stories</span><input type="number" id="eoCtx" min="2048" max="1048576" step="1024" value="${esc(o.numCtx || 16384)}"></label>
    <label class="f">Requests at once <span class="h">1 unless Ollama runs several in parallel</span><input type="number" id="eoConc" min="1" max="8" value="${esc(o.concurrency || 1)}"></label></div>
    <label class="f">API key <span class="h">optional: only for a remote Ollama behind a proxy that asks for one</span><input type="password" id="eoKey" autocomplete="new-password" spellcheck="false" placeholder="${o.keySet ? 'Keep the saved key' : 'Not needed for a local Ollama'}"></label>
    ${o.keySet ? '<label class="chk"><input type="checkbox" id="eoClear"> Remove the saved key</label>' : ''}
    <div><button class="btn sm" type="button" data-etest="ollama">Test</button> <span class="note" id="etOllama" role="status"></span></div>
  </fieldset>
  <p class="note" id="engFile"></p>`;
  updEngStatus(); updEngLists();
}
function updEngLists() {
  const dl = (id, list) => { const n = $('#' + id); if (n) n.innerHTML = list.map(m => `<option value="${esc(m.id)}">${esc(m.name !== m.id ? m.name : '')}</option>`).join(''); };
  dl('eaModels', SRV.models.api || []); dl('eoModels', SRV.models.ollama || []);
}
function updEngStatus() {
  const c = SRV.cfg || {}, a = c.anthropic || {}, o = c.ollama || {}, ef = c.envFile || {};
  if ($('#esApi')) $('#esApi').innerHTML = stLine(a.ready, a.ready === true ? `Ready${a.keySet ? '' : ', signed in without a key'}.` : a.ready === false ? `Not working: ${esc(a.error || 'unknown error')}` : a.keySet ? `A key ending ${esc(a.keyHint || '')} is saved; not tested yet.` : 'No key saved.');
  if ($('#esOll')) {
    const names = (SRV.models.ollama || []).map(m => m.id);
    const missing = o.ready === true && o.model && !names.some(n => sameModel(n, o.model));
    $('#esOll').innerHTML = stLine(o.ready === true && !missing ? true : o.ready === false || missing ? false : null, o.ready === true ? `Running${o.version ? ` (version ${esc(o.version)})` : ''} with ${names.length} model${names.length === 1 ? '' : 's'} installed.${missing ? ` “${esc(o.model)}” is not one of them: run <code>ollama pull ${esc(o.model)}</code>.` : ''}${!o.model ? ' Choose a model.' : ''}` : o.ready === false ? `Not reachable at ${esc(o.host || '')}: ${esc(o.error || 'no answer')}` : 'Not checked yet.');
  }
  const f = $('#engFile'); if (!f) return;
  const ov = (c.overridden || []).filter(Boolean);
  f.innerHTML = `Settings are saved to <code>${esc(ef.path || '.env')}</code>${ef.exists ? '' : ' (created on first save)'}.${ef.writable === false ? ' <span class="warn">The server cannot write that file; edit it by hand.</span>' : ''}${ov.length ? ` <span class="warn">Set in the server's shell, which wins over .env until the server restarts without it: ${ov.map(esc).join(', ')}.</span>` : ''}`;
}
function engChanges() {
  const c = engShown || SRV.cfg || {}, a = c.anthropic || {}, o = c.ollama || {}; const A1 = {}, O1 = {};
  const v = id => ($('#' + id) ? $('#' + id).value.trim() : '');
  if (v('eaKey')) A1.apiKey = v('eaKey'); else if ($('#eaClear') && $('#eaClear').checked) A1.clearKey = true;
  if (v('eaModel') && v('eaModel') !== (a.model || '')) A1.model = v('eaModel');
  if ($('#eaEffort') && $('#eaEffort').value !== (a.effort || 'high')) A1.effort = $('#eaEffort').value;
  if (v('eoHost') && v('eoHost') !== (o.host || '')) O1.host = v('eoHost');
  if (v('eoModel') !== (o.model || '')) O1.model = v('eoModel');
  const ctx = Number(v('eoCtx')); if (ctx && ctx !== Number(o.numCtx)) O1.numCtx = ctx;
  const cc = Number(v('eoConc')); if (cc && cc !== Number(o.concurrency)) O1.concurrency = cc;
  if (v('eoKey')) O1.apiKey = v('eoKey'); else if ($('#eoClear') && $('#eoClear').checked) O1.clearKey = true;
  const body = {}; if (Object.keys(A1).length) body.anthropic = A1; if (Object.keys(O1).length) body.ollama = O1;
  return Object.keys(body).length ? body : null;
}
async function saveEngines(quiet) {
  const body = engChanges();
  if (!body) { if (!quiet) $('#engMsg').textContent = 'Nothing has changed.'; return true; }
  $('#engMsg').textContent = 'Saving…'; $('#engSave').disabled = true;
  try {
    const r = await api('POST', '/api/settings', body, { timeout: 30000 });
    if (!r.ok) { $('#engMsg').textContent = r.code === 'offline' ? 'Not saved: Canon Beat Mapper is not answering.' : r.message ? 'Not saved: ' + r.message : `Not saved: the server answered ${r.status}`; return false; }
    setCfg(r.data); renderEngBody();      // the fields now show what the server holds, and the key inputs are empty
    $('#engMsg').textContent = 'Saved to .env. Checking…';
    updEngStatus(); modelList('api').then(updEngLists);     // the answer is the config after a fresh check
    $('#engMsg').textContent = 'Saved to .env.'; render();
    return true;
  } finally { $('#engSave').disabled = false; }
}
async function testEngine(provider) {
  const say = t => { const n = $(provider === 'anthropic' ? '#etAnthropic' : '#etOllama'); if (n) n.textContent = t; };   // saving redraws the form, so look the span up each time
  if (engChanges() && !(await saveEngines(true))) return;
  say('Testing…');
  const r = await api('POST', '/api/test', { provider }, { timeout: 30000 });
  const j = r.ok ? r.data : null;
  say(j ? (j.ok ? '✓ ' : '✗ ') + (j.message || '') : r.code === 'offline' ? '✗ Canon Beat Mapper is not answering.' : r.message ? '✗ ' + r.message : `The server answered ${r.status}.`);
  if (j && Array.isArray(j.models) && j.models.length) SRV.models[provider === 'anthropic' ? 'api' : 'ollama'] = j.models.map(m => typeof m === 'string' ? { id: m, name: m } : { id: String(m.id || m.name), name: String(m.name || m.id) });
  updEngStatus(); updEngLists(); render();
}
async function modelList(e) {
  if (!SRV.on || !isSrvEng(e)) return [];
  const r = await api('GET', '/api/models?engine=' + e, null, { timeout: 35000 });
  if (r.ok && Array.isArray(r.data.models)) SRV.models[e] = r.data.models.map(m => typeof m === 'string' ? { id: m, name: m } : { id: String(m.id || m.name), name: String(m.name || m.id), params: m.params || '', size: m.size || 0 });
  return SRV.models[e] || [];
}

/* ================= exports (built by Canon Beat Mapper; PNG drawn here from the SVG) ================= */
function plainDownload(filename, blob) {
  const url = URL.createObjectURL(blob), a = document.createElement('a');
  a.href = url; a.download = filename; a.hidden = true; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}
async function saveFile(filename, blob, kind) {
  try { plainDownload(filename, blob); toast('Saved ' + filename); return; } catch (e) { }
  if (kind === 'reportzip') { toast("Downloads aren't available in this view. Export the comparison report instead.", true); return; }   // a ZIP cannot be shown as text
  showOut(filename, kind === 'png' ? blob : await blob.text(), kind);
}
function showOut(filename, data, kind) {
  $('#doTitle').textContent = filename; const body = $('#doBody');
  if (kind === 'png') {
    const url = URL.createObjectURL(data);
    body.innerHTML = `<img class="outimg" alt="Beat map image" src="${url}">`; $('#doNote').textContent = "Downloads aren't available in this view. Right-click or long-press the image to save it."; $('#doCopy').hidden = true;
  } else {
    body.innerHTML = '<textarea class="out" readonly></textarea>'; $('textarea', body).value = data; $('#doNote').textContent = "Downloads aren't available in this view, so here is the file's content to copy."; $('#doCopy').hidden = false;
  }
  $('#dlgOut').showModal();
}
async function svgToPng(svg, w, h) {
  const img = new Image();
  await new Promise((res, rej) => { img.onload = res; img.onerror = rej; img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg); });
  for (const maxA of [1.2e8, 6.7e7, 1.67e7]) {   // canvas area limits: desktop, iOS 18+, older iOS
    const k = Math.max(.25, Math.min(2, 16000 / w, Math.sqrt(maxA / (w * h))));
    const c = document.createElement('canvas'); c.width = Math.round(w * k); c.height = Math.round(h * k);
    const g = c.getContext('2d'); if (!g) continue;
    g.scale(k, k); g.fillStyle = '#fff'; g.fillRect(0, 0, w, h); g.drawImage(img, 0, 0, w, h);
    const b = await new Promise(res => c.toBlob(res, 'image/png'));
    if (b) return b;
  }
  throw Object.assign(new Error('The map is too large to export as PNG at this zoom.'), { code: 'too_big' });
}
async function doExport(kind) {
  $('#dlgExport').close();
  const o = orig();
  if (kind !== 'json' && (!o || !o.an)) { toast('Analyse the original first.', true); return; }
  try {
    const f = await exportFile(kind);
    await saveFile(f.name, kind === 'png' ? await svgToPng(await f.blob.text(), f.w, f.h) : f.blob, kind);
  } catch (e) { toast(e && e.code === 'too_big' ? e.message + ' Zoom out, or export SVG.' : e && e.code === 'not_analysed' ? 'Analyse the original first.' : 'Export failed.', true); }
}
