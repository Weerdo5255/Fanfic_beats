/* Canon Beat Mapper page: wiring (clicks, keys, the map's pointer gestures, form controls) and boot. Loaded last. */

/* ================= clicks ================= */
document.addEventListener('click', async ev => {
  const t = ev.target.closest('button,[data-k],[data-lane],[data-tile]'); if (!t) return;
  if (t.dataset.k) { const [k, a, b] = t.dataset.k.split('|'); ui.sel = k === 'c' ? { t: 'c', id: a } : { t: 'f', fid: a, id: b }; if (k === 'f') ui.fic = a; $('#tip').hidden = true; drawMap(); renderDetail(); revealSel(); return; }
  if (t.dataset.lane) { ui.fic = t.dataset.lane; render(); return; }
  if (t.dataset.tile) { ui.fic = t.dataset.tile; ui.tab = 'scores'; render(); $('#tabs').scrollIntoView({ behavior: 'smooth', block: 'start' }); return; }
  if (t.dataset.goto) { const [, a, b] = t.dataset.goto.split('|'); ui.sel = { t: 'f', fid: a, id: b }; ui.fic = a; drawMap(); renderDetail(); revealSel(); return; }
  if (t.dataset.laneToggle) { op('toggle_lane', { sid: t.dataset.laneToggle }, { busy: [t] }); return; }
  if (t.dataset.tab && t.closest('#tabs')) { ui.tab = t.dataset.tab; try { history.replaceState(null, '', '#' + ui.tab); } catch (e) { } renderTab(); return; }
  if (t.dataset.fic) { ui.fic = t.dataset.fic; render(); return; }
  if (t.dataset.dt) { setDsTab(t.dataset.dt); return; }
  if (t.dataset.copy) { ev.preventDefault(); copyFromOther(Number(t.dataset.copy)); return; }
  if (t.dataset.x) { doExport(t.dataset.x); return; }
  if (t.dataset.jact) { const id = t.dataset.jid; if (t.dataset.jact === 'open') { const j = jobById(id); if (j) { openJobs(false); openProject(j.pid); } } else jobCmd(t.dataset.jact, id); return; }
  if (t.dataset.etest) { testEngine(t.dataset.etest); return; }
  const act = t.dataset.act; if (!act) return;
  const sid = t.dataset.sid;
  if (act === 'addfic') { if (!orig()) return; openStoryDlg('addfic'); }
  else if (act === 'analyse') sendJob('analyse', sid, { eng: t.dataset.eng || defEng(), model: t.dataset.model != null && t.dataset.eng !== 'quick' ? t.dataset.model : null });   // the engine on the label
  else if (act === 'runopts') openRunDlg(t.dataset.kind || 'analyse', sid);
  else if (act === 'realign') sendJob('compare', sid);
  else if (act === 'realignall' || act === 'queueall') sendBulk(act === 'realignall' ? 'compare-all' : 'unanalysed');
  else if (act === 'engines') openEngDlg();
  else if (act === 'jobs') openJobs(true);
  else if (act === 'edittext') openStoryDlg('edit', sid);
  else if (act === 'removefic') {
    const f = P.stories[sid], pid0 = P.id;
    if (await confirmBox('Remove this fanfic?', `“${f.title}” and its analysis will be removed from this project. You can undo straight after.`, 'Remove')) {
      if ((await op('remove_fanfic', { sid }, { pid: pid0 })).ok) toast('Removed. Undo is above the map.');
    }
  }
  else if (act === 'delproject') deleteProject();
  else if (act === 'editbeat') openBeatDlg(sid, t.dataset.eid);
  else if (act === 'addbeat') openBeatDlg(sid, null, t.dataset.pos);
});
$('#mapWrap').addEventListener('keydown', ev => { const g = ev.target.closest && ev.target.closest('[data-k]'); if (g && (ev.key === 'Enter' || ev.key === ' ')) { ev.preventDefault(); g.dispatchEvent(new MouseEvent('click', { bubbles: true })); setTimeout(() => { const n = $(`#mapWrap [data-k="${CSS.escape(g.dataset.k)}"]`); if (n) n.focus(); }, 0); } });

/* ================= map: Ctrl/⌘ + wheel or pinch to zoom, drag to pan ================= */
const mapWrap = $('#mapWrap');
let zAcc = 1, zAx = null, zRaf = 0;
const zoomBy = (f, x) => { zAcc *= f; zAx = x; if (!zRaf) zRaf = requestAnimationFrame(() => { zRaf = 0; const t = clamp(ui.zoom * zAcc, ZMIN, ZMAX); zoomTo(t, zAx); zAcc = t / ui.zoom; }); };   // keep what rounding did not apply
mapWrap.addEventListener('wheel', ev => {
  if (!(ev.ctrlKey || ev.metaKey) || !mapReady()) return;
  ev.preventDefault();
  const dy = ev.deltaMode === 1 ? ev.deltaY * 16 : ev.deltaMode === 2 ? ev.deltaY * 400 : ev.deltaY;
  zoomBy(Math.exp(-clamp(dy, -200, 200) * .0025), ev.clientX);
}, { passive: false });
mapWrap.addEventListener('scroll', updHeads, { passive: true });
const touchPts = new Map(); let pinch = null, drag = null, justDragged = false;
mapWrap.addEventListener('pointerdown', ev => {
  if (ev.pointerType === 'touch') {
    touchPts.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
    if (touchPts.size === 2 && mapReady()) { const [a, b] = [...touchPts.values()]; pinch = { d: Math.hypot(a.x - b.x, a.y - b.y) || 1, z: ui.zoom }; }
    return;
  }
  if (ev.button !== 0 || mapWrap.scrollWidth <= mapWrap.clientWidth + 2) return;
  drag = { x: ev.clientX, sl: mapWrap.scrollLeft, id: ev.pointerId, on: false };
});
const endPtr = ev => {
  touchPts.delete(ev.pointerId); if (touchPts.size < 2) pinch = null;
  if (drag && ev.pointerId === drag.id) { if (drag.on) { justDragged = true; setTimeout(() => { justDragged = false; }, 0); try { mapWrap.releasePointerCapture(ev.pointerId); } catch (e) { } } drag = null; mapWrap.classList.remove('dragging'); }
};
mapWrap.addEventListener('pointerup', endPtr); mapWrap.addEventListener('pointercancel', endPtr);
mapWrap.addEventListener('click', ev => { if (justDragged) { ev.stopPropagation(); ev.preventDefault(); } }, true);
mapWrap.addEventListener('pointermove', ev => {
  if (ev.pointerType === 'touch' && touchPts.has(ev.pointerId)) {
    touchPts.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
    if (pinch && touchPts.size === 2) { const [a, b] = [...touchPts.values()]; const d = Math.hypot(a.x - b.x, a.y - b.y) || 1; zAcc = 1; zoomBy(pinch.z * d / pinch.d / ui.zoom, (a.x + b.x) / 2); }
  }
  if (drag && ev.pointerId === drag.id) {
    const dx = ev.clientX - drag.x;
    if (!drag.on && Math.abs(dx) > 5) { drag.on = true; try { mapWrap.setPointerCapture(ev.pointerId); } catch (e) { } mapWrap.classList.add('dragging'); $('#tip').hidden = true; }
    if (drag.on) { mapWrap.scrollLeft = drag.sl - dx; return; }
  }
  const g = ev.target.closest && ev.target.closest('[data-k]'); const tip = $('#tip');
  if (!g || ev.pointerType === 'touch') { tip.hidden = true; return; }
  tip.innerHTML = tipFor(g.dataset.k); tip.hidden = false;
  const r = tip.getBoundingClientRect(); let x = ev.clientX + 14, y = ev.clientY + 16;
  if (x + r.width > innerWidth - 8) x = ev.clientX - r.width - 14; if (y + r.height > innerHeight - 8) y = ev.clientY - r.height - 12;
  tip.style.left = x + 'px'; tip.style.top = y + 'px';
});
$('#mapWrap').addEventListener('pointerleave', () => { $('#tip').hidden = true; });

/* ================= controls ================= */
$('#projSel').addEventListener('change', e => openProject(e.target.value));
$('#pname').addEventListener('change', async e => {
  const v = e.target.value.trim(); if (!v || v === P.name) { e.target.value = P.name; return; }
  const r = await op('rename', { name: v }, { busy: [e.target] });
  if (!r.ok) { e.target.value = P.name; fitName(); }     // show the stored name again
});
$('#pname').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); e.target.blur(); } });
$('#pname').addEventListener('input', fitName);
$('#bNew').addEventListener('click', () => openStoryDlg('newproject'));
$('#bAddFic').addEventListener('click', () => openStoryDlg('addfic'));
$('#bUndo').addEventListener('click', undo);
$('#bOpen').addEventListener('click', () => $('#openFile').click());
$('#openFile').addEventListener('change', e => { const f = e.target.files[0]; e.target.value = ''; if (f) importProject(f); });
$('#bSave').addEventListener('click', () => doExport('json'));
$('#bExport').addEventListener('click', () => $('#dlgExport').showModal());
$('#jobStop').addEventListener('click', e => { const id = e.currentTarget.dataset.jid; if (id) jobCmd('cancel', id); });
$('#jobOpen').addEventListener('click', () => openJobs(true));
$('#bJobs').addEventListener('click', () => openJobs($('#jobsPanel').hidden));
$('#jpClose').addEventListener('click', () => openJobs(false));
$('#jpPause').addEventListener('click', () => setQueue({ paused: !JQ.paused }));
$('#jpConc').addEventListener('change', e => setQueue({ conc: Number(e.target.value) }));
$('#jpClear').addEventListener('click', () => jobCmd('clear'));
$('#jobsPanel').addEventListener('keydown', e => { if (e.key === 'Escape') { e.preventDefault(); openJobs(false); } });
$('#zIn').addEventListener('click', () => zoomStep(1));
$('#zOut').addEventListener('click', () => zoomStep(-1));
$('#zFit').addEventListener('click', () => { zoomTo(1); mapWrap.scrollLeft = 0; });
$('#zRange').addEventListener('input', e => zoomTo(Math.pow(2, Number(e.target.value))));
$('#dsEngSel').addEventListener('change', e => { e.target.removeAttribute('data-auto'); fillModelSel($('#dsModel'), e.target.value, defModel(e.target.value)); updEngineUi(); });
$('#drEng').addEventListener('change', e => { fillModelSel($('#drModel'), e.target.value, defModel(e.target.value)); updRunUi(); });
$('#drGo').addEventListener('click', runFromDlg);
$('#fRun').addEventListener('submit', e => { if (e.submitter && e.submitter.value === 'cancel') return; e.preventDefault(); runFromDlg(); });
$('#engSave').addEventListener('click', () => saveEngines(false));
$('#dlgEng').addEventListener('close', () => {      // refresh the engine pickers of a dialog left open underneath
  if ($('#dlgStory').open) { updEngineUi(); fillModelSel($('#dsModel'), $('#dsEngSel').value, $('#dsModel').value || defModel($('#dsEngSel').value)); }
  if ($('#dlgRun').open) { fillEngSel($('#drEng'), $('#drEng').value); fillModelSel($('#drModel'), $('#drEng').value, $('#drModel').value || defModel($('#drEng').value)); updRunUi(); }
});
// Enter in a text field would submit the form through its first button, the header Close: run the main action instead
for (const [f, go] of [['#fEng', () => saveEngines(false)], ['#fRun', runFromDlg], ['#fStory', () => {}], ['#fBeat', saveBeat]]) $(f).addEventListener('keydown', e => { if (e.key === 'Enter' && !e.isComposing && e.target.matches('input')) { e.preventDefault(); go(); } });
$('#fEng').addEventListener('submit', e => { if (e.submitter && e.submitter.value === 'cancel') return; e.preventDefault(); });
$('#dsLoad').addEventListener('click', () => $('#dsFile').click());
$('#dsFile').addEventListener('change', e => { const f = e.target.files[0]; e.target.value = ''; loadIntoText(f); });
$('#dsText').addEventListener('input', updWc);
$('#dsText').addEventListener('dragover', e => e.preventDefault());
$('#dsText').addEventListener('drop', e => { const f = e.dataTransfer && e.dataTransfer.files[0]; if (f) { e.preventDefault(); loadIntoText(f); } });
$('#dsSave').addEventListener('click', () => submitStory(false));
$('#dsGo').addEventListener('click', () => submitStory(true));
$('#fStory').addEventListener('submit', e => { if (e.submitter && e.submitter.value === 'cancel') return; e.preventDefault(); });
$('#fBeat').addEventListener('submit', e => { if (e.submitter && e.submitter.value === 'cancel') return; e.preventDefault(); saveBeat(); });
$('#dbOk').addEventListener('click', saveBeat);
$('#dbDel').addEventListener('click', deleteBeat);
$('#dbPos').addEventListener('input', e => $('#dbPosOut').textContent = e.target.value + '%');
$('#dbMatch').addEventListener('change', e => { $('#dbRel').disabled = !e.target.value; });
$('#doCopy').addEventListener('click', async () => { const ta = $('#doBody textarea'); if (!ta) return; try { await navigator.clipboard.writeText(ta.value); toast('Copied.'); } catch (e) { ta.select(); toast('Select all and copy.', true); } });
$('#migGo').addEventListener('click', runMigration);
$('#migNo').addEventListener('click', endMigration);
$('#startRetry').addEventListener('click', () => location.reload());

/* ================= keyboard ================= */
document.addEventListener('keydown', e => {
  const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName) || document.querySelector('dialog[open]');
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z' && !e.shiftKey && !typing) { e.preventDefault(); undo(); return; }
  if (typing || e.ctrlKey || e.metaKey || e.altKey || !mapReady() || (document.activeElement && document.activeElement.closest('#jobsPanel'))) return;
  // zoom around the focused beat while it is in view (not scrolled away, not under the pinned lane names)
  const fb = document.activeElement && document.activeElement.closest ? document.activeElement.closest('#mapWrap [data-k]') : null;
  const fr = fb && fb.getBoundingClientRect(), wr = mapWrap.getBoundingClientRect(), fx = fr && fr.left + fr.width / 2;
  const left = wr.left + (mapWrap.scrollLeft > 4 && ui.mapGeo ? ui.mapGeo.L : 0);
  const ax = fr && fx > left && fx < wr.left + mapWrap.clientWidth ? fx : undefined;
  if (e.key === '+' || e.key === '=') { e.preventDefault(); zoomStep(1, ax); }
  else if (e.key === '-' || e.key === '_') { e.preventDefault(); zoomStep(-1, ax); }
  else if (e.key === '0') { e.preventDefault(); zoomTo(1, ax); if (ax == null) mapWrap.scrollLeft = 0; }
});

/* ================= window ================= */
window.addEventListener('hashchange', () => { const h = location.hash.slice(1); if (TAB_NAMES.includes(h) && h !== ui.tab) { ui.tab = h; renderTab(); } });
// another tab imported the browser version's projects or dismissed the offer
window.addEventListener('storage', e => { if (e.key === 'cbm:migrated' && e.newValue) $('#migBanner').hidden = true; });
// a tab hidden for 2 minutes lets go of its event stream; shown again, it reconnects and catches up
let booted = false, hiddenTimer = 0;
document.addEventListener('visibilitychange', () => {
  clearTimeout(hiddenTimer); hiddenTimer = 0;
  if (!booted) return;
  if (document.visibilityState === 'hidden') hiddenTimer = setTimeout(closeEvents, 120000);
  else openEvents();
});
let lastW = 0;
const ro = new ResizeObserver(() => { const w = $('#mapWrap').clientWidth; if (P && Math.abs(w - lastW) > 4) { lastW = w; drawMap(); } });
ro.observe($('#mapWrap'));
let nameW = 0;   // the title box wraps differently when the header layout changes width
new ResizeObserver(() => { const w = $('#pname').clientWidth; if (w && w !== nameW) { nameW = w; fitName(); } }).observe($('#pname'));
if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => { fitName(); if (P) drawMap(); });

/* ================= boot ================= */
async function start() {
  if (!/^https?:$/.test(location.protocol)) { showStartMsg(false); return; }   // opened from a file: the program serves the page
  const h = location.hash.slice(1); if (TAB_NAMES.includes(h)) ui.tab = h;
  setStatus('connecting');
  const c = await api('GET', '/api/config', null, { timeout: 8000 });
  if (!c.ok || !c.data || c.data.app !== 'canon-beat-mapper') { showStartMsg(true); return; }
  setCfg(c.data);
  const r = await api('GET', '/api/projects/example?client=' + CLIENT);
  if (!r.ok) { showStartMsg(true); return; }
  exampleView = structuredClone(r.data.project);
  applyView(r.data, { force: true });
  renderProjSel(); render(); updEngineUi(); setStatus('sample');
  booted = true;
  openEvents();      // hello, config, projects (the project used last opens), jobs
}
start();
