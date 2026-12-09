/* Canon Beat Mapper page: what the page shows (hero, map, detail strip, tabs, queue display, tooltip).
   It draws P, SC, VD and JQ as the program sent them and changes nothing itself; user actions go through main.js. */

/* ================= rendering ================= */
function render() {
  if (ui.fic && !P.stories[ui.fic]) ui.fic = null;
  if (!ui.fic) ui.fic = (fics()[0] || {}).id || null;
  if (!validSel(ui.sel)) ui.sel = pickDefault();
  renderHero(); renderLegend(); renderLaneChips(); drawMap(); renderDetail(); renderTab();
  $('#bUndo').disabled = !undoAvail;
  if (statusState === 'sample' || statusState === 'saved') restStatus();   // keeps Not connected, Saving…, Save failed
}
function renderProjSel() {
  if (!P) return;
  const list = projList.slice();
  if (!P.sample && !list.some(x => x.id === P.id)) list.unshift({ id: P.id, name: P.name });
  const opts = list.map(p => `<option value="${esc(p.id)}"${p.id === P.id ? ' selected' : ''}>${esc(trunc(p.name, 60))}</option>`);
  const ex = `<option value="example"${P.sample ? ' selected' : ''}>Example: Romeo and Juliet</option>`;
  $('#projSel').innerHTML = (P.sample ? [ex, ...opts] : [...opts, ex]).join('');
}
// a score names its first departure by canon event id
const divEvent = s => s && s.div ? orig().an.events.find(e => e.id === s.div) || null : null;
function finding() {
  const o = orig();
  if (!o) return 'Add the original story to start.';
  if (!o.an) return `Analyse “${o.title}” to map its beats, then add fanfics to compare against it.`;
  const nMaj = o.an.events.filter(e => e.weight === 'major').length;
  const sc = fics().map(f => [f, SC[f.id]]).filter(x => x[1]);
  if (!sc.length) return fics().length ? `The original maps to ${o.an.events.length} beats (${nMaj} major). Analyse the fanfics to see how they line up.` : `The original maps to ${o.an.events.length} beats (${nMaj} major). Add a fanfic to compare.`;
  if (sc.length === 1) { const [f, s] = sc[0], dv = divEvent(s); return `“${f.title}” is ${pct(s.overall)} similar: it keeps or reworks ${s.kept} of ${s.total} canon beats${dv ? ` and first departs at beat ${canonNum(dv.id)}, “${dv.title}”` : ''}.`; }
  sc.sort((a, b) => b[1].overall - a[1].overall);
  const [bf, bs] = sc[0], [wf, ws] = sc[sc.length - 1];
  return `“${bf.title}” tracks the original most closely (${pct(bs.overall)}, ${bs.counts.same} beats unchanged); “${wf.title}” departs furthest (${pct(ws.overall)}, ${ws.counts.inverted + ws.counts.omitted} beats inverted or dropped).`;
}
const SEGS = [['same', 'same'], ['altered', 'alt'], ['inverted', 'inv'], ['omitted', 'om']];
const segBar = (s, cls = 'stack') => `<div class="${cls}" aria-hidden="true">${SEGS.map(([k, c]) => s.counts[k] ? `<i style="flex:${s.counts[k]};background:var(--${c})"></i>` : '').join('')}</div>`;
function fitName() { const t = $('#pname'); t.style.height = 'auto'; t.style.height = t.scrollHeight + 'px'; }
function renderHero() {
  const pn = $('#pname'); if (document.activeElement !== pn) pn.value = P.name;
  pn.setAttribute('aria-label', 'Project name');
  $('#finding').textContent = finding();
  $('#sampleNote').hidden = !P.sample;
  const tiles = fics().map(f => {
    const s = SC[f.id];
    const pj = !P.sample && pendingJob(P.id, f.id);
    const pjt = pj ? (pj.status === 'running' ? (pj.kind === 'analyse' ? 'Analysing…' : 'Comparing…') : pj.status === 'waiting' ? 'Waiting to retry' : 'Queued') : '';
    const body = s ? `<div class="big">${pct(s.overall)}<small>similar</small></div>${segBar(s)}<div class="cap">${s.counts.same} same · ${s.counts.altered} altered · ${s.counts.inverted} inverted · ${s.counts.omitted} dropped · ${s.counts.new} new${pjt ? ` · ${pjt}` : ''}</div>`
      : `<div class="cap">${pjt || (f.an ? 'Needs comparing with the original' : 'Not analysed yet')}</div>`;
    return `<button class="tile" type="button" data-tile="${esc(f.id)}"><div class="tn">${esc(f.title)}</div>${body}</button>`;
  });
  if (!tiles.length) tiles.push(`<button class="tile empty" type="button" data-act="addfic">Add a fanfic to compare</button>`);
  $('#tiles').innerHTML = tiles.join('');
  $('#tiles').classList.toggle('one', tiles.length <= 4);
  fitName();
}
const legendSvg = k => {
  const c = { same: 'var(--same)', altered: 'var(--alt)', inverted: 'var(--inv)' }[k];
  if (k === 'new') return `<svg width="16" height="16" viewBox="0 0 16 16"><path d="M8 1 15 8 8 15 1 8Z" fill="var(--ink)"/></svg>`;
  if (k === 'omitted') return `<svg width="16" height="16" viewBox="0 0 16 16"><circle cx="8" cy="8" r="5.5" fill="none" stroke="var(--om)" stroke-width="2" stroke-dasharray="3 2"/></svg>`;
  if (k === 'major') return `<svg width="20" height="20" viewBox="0 0 20 20"><circle cx="10" cy="10" r="8" fill="var(--bg)" stroke="var(--ink)" stroke-width="3"/></svg>`;
  if (k === 'minor') return `<svg width="20" height="20" viewBox="0 0 20 20"><circle cx="10" cy="10" r="5.5" fill="var(--bg)" stroke="var(--ink)" stroke-width="2.5"/></svg>`;
  if (k === 'detail') return `<svg width="20" height="20" viewBox="0 0 20 20"><circle cx="10" cy="10" r="3.6" fill="var(--bg)" stroke="var(--ink)" stroke-width="2"/></svg>`;
  const dash = k === 'altered' ? ' stroke-dasharray="5 3"' : k === 'inverted' ? ' stroke-dasharray="1.5 3"' : '';
  return `<svg width="30" height="16" viewBox="0 0 30 16"><path d="M2 8H16" stroke="${c}" stroke-width="3" stroke-linecap="round"${dash}/><circle cx="22" cy="8" r="6" fill="${c}"/></svg>`;
};
function renderLegend() {
  $('#legend').innerHTML = [['same', 'Same beat'], ['altered', 'Altered'], ['inverted', 'Inverted'], ['new', 'New in fic'], ['omitted', 'Dropped from canon'], ['major', 'Major'], ['minor', 'Minor'], ['detail', 'Small detail']].map(([k, l]) => `<span>${legendSvg(k)}${l}</span>`).join('');
}
function renderLaneChips() {
  const fs = fics();
  $('#laneChips').innerHTML = fs.length > 1 ? fs.map(f => `<button class="chip" type="button" data-lane-toggle="${esc(f.id)}" aria-pressed="${!(P.hidden || []).includes(f.id)}"><b></b>${esc(trunc(f.title, 34))}</button>`).join('') : '';
}

/* ---------- the beat map ---------- */
const PAL_EXP = { bg: '#ffffff', ink: '#121418', mut: '#5a606a', line: '#e4e6ea', rail: '#b9bec6', same: '#1f6fd1', alt: '#e89a00', inv: '#d42a5b', om: '#9aa0a8', fl: '#9097a1', onsame: '#ffffff', oninv: '#ffffff', onalt: '#121418' };
const rad = e => e.weight === 'major' ? 13 : e.weight === 'detail' ? 8 : 10.5;
// semantic zoom: below 1 only major beats show, from 1 minor beats too, from 2 small details as well
const tierOf = e => e.weight === 'major' ? 3 : e.weight === 'detail' ? 1 : 2;
const thrOf = z => z < 1 ? 3 : z < 2 ? 2 : 1;
const LVL = { 3: 'Major beats only', 2: 'Major and minor beats', 1: 'Every beat, down to small details' };
function spread(items, a, b, gap = 4) {
  items.sort((p, q) => p.x - q.x);
  for (let i = 0; i < items.length; i++) { const it = items[i]; it.x = Math.max(it.x, a + it.r); if (i) it.x = Math.max(it.x, items[i - 1].x + items[i - 1].r + it.r + gap); }
  for (let i = items.length - 1; i >= 0; i--) { const it = items[i]; it.x = Math.min(it.x, b - it.r); if (i < items.length - 1) it.x = Math.min(it.x, items[i + 1].x - items[i + 1].r - it.r - gap); }
}
// a fic beat shows if its own weight is shown at this zoom, or if it matches a canon beat that is shown
function ficShown(f, e, thr, cShown) {
  if (tierOf(e) >= thr) return true;
  const al = f.al; if (!al || al.stale) return false;
  const b = al.beats[e.id]; return !!(b && b.o && b.rel !== 'new' && cShown.has(b.o));
}
function mapSVG(exp, availW, z = ui.zoom) {
  const thr = thrOf(z);
  const col = k => exp ? PAL_EXP[k] : `var(--${k})`;
  const o = orig(), oa = o && o.an;
  const lanes = visFics();
  const narrow = !exp && availW < 560;
  const L = narrow ? 104 : 178, R = 26;
  const cShownEv = oa ? oa.events.filter(e => tierOf(e) >= thr) : [];
  const cShown = new Set(cShownEv.map(e => e.id));
  const fShownEv = f => f.an ? f.an.events.filter(e => ficShown(f, e, thr, cShown)) : [];
  const need = evs => evs.reduce((a, e) => a + 2 * rad(e) + 5, 0) * 1.12;
  const fitW = exp ? 1280 : availW;
  const plotW = Math.round(Math.max((fitW - L - R) * Math.max(1, z), need(cShownEv), ...lanes.map(f => need(fShownEv(f))), 300));
  const W = L + R + plotW;
  const x0 = L, x1 = W - R; const X = p => x0 + clamp(p, 0, 100) / 100 * (x1 - x0);
  const rowsN = z >= 2 ? 3 : 2;
  const ficLabels = z >= 1.5;
  const TOP = exp ? 70 : 0; const yC = TOP + (rowsN === 3 ? 108 : 84); const LH = ficLabels ? 128 : 104;
  const H = yC + 36 + lanes.length * LH + (exp ? 64 : 10);
  const lblW = (narrow ? 90 : 150) * (z >= 3 ? 1.7 : z >= 1.5 ? 1.35 : 1);
  const font = 'Overpass, Arial, Helvetica, sans-serif';
  const halo = exp ? ` stroke="${PAL_EXP.bg}" stroke-width="4" paint-order="stroke" stroke-linejoin="round"` : ` style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round"`;
  const sel = exp ? null : ui.sel; const dimOK = !!(sel && !sel.auto && selTier(sel) >= thr && (sel.t === 'c' || lanes.some(f => f.id === sel.fid))); const out = []; const heads = [];   // dim the rest only while the selected beat is drawn
  let hidden = 0;
  out.push(`<svg ${exp ? 'xmlns="http://www.w3.org/2000/svg" ' : 'id="map" '}width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" font-family="${font}" role="img" aria-label="Beat map comparing ${esc(o ? o.title : 'the original')} with ${lanes.length} fanfic${lanes.length === 1 ? '' : 's'}. ${LVL[thr]}.">`);
  if (exp) {
    out.push(`<rect width="${W}" height="${H}" fill="${PAL_EXP.bg}"/>`);
    out.push(`<text x="24" y="38" font-size="24" font-weight="800" fill="${PAL_EXP.ink}">${esc(P.name)}</text><text x="24" y="60" font-size="14" fill="${PAL_EXP.mut}">${esc(trunc(finding(), 170))}</text>`);
  }
  // canon lane
  const cx = {}; let cItems = [];
  const canonHead = `<text x="16" y="${yC - 6}" font-size="13" fill="${col('mut')}">Original</text><text x="16" y="${yC + 13}" font-size="15" font-weight="800" fill="${col('ink')}">${esc(fitText(o ? o.title : '', L - 26, 15, 800))}</text>`;
  out.push(`<g class="lanehead">${canonHead}</g>`); heads.push(canonHead);
  out.push(`<line x1="${x0 - 12}" y1="${yC}" x2="${x1 + 12}" y2="${yC}" stroke="${col('ink')}" stroke-width="6" stroke-linecap="round"/>`);
  if (oa) {
    const num = Object.fromEntries(oa.events.map((e, i) => [e.id, i + 1]));
    cItems = cShownEv.map(e => ({ e, i: num[e.id] - 1, x: X(e.pos), r: rad(e) }));
    spread(cItems, x0, x1, 5); cItems.forEach(it => cx[it.e.id] = it.x);
    for (const e of oa.events) if (!cShown.has(e.id)) { cx[e.id] = X(e.pos); hidden++; }
    // labels: rows above the line, most important beats placed first
    const rows = Array.from({ length: rowsN }, () => []); const rowY = [yC - 26, yC - 50, yC - 74];
    const leaders = [], texts = [];
    const order = [...cItems].sort((a, b) => tierOf(b.e) - tierOf(a.e) || a.x - b.x);
    for (const it of order) {
      const tier = tierOf(it.e), size = tier === 1 ? 12 : 13, wt = tier === 3 ? 600 : 400;
      const txt = fitText(it.e.title, tier === 1 ? lblW * .85 : lblW, size, wt); if (!txt) continue;
      const w = tw(txt, size, wt) + 10; const c = clamp(it.x, w / 2 + 2, W - w / 2 - 2);
      const ri = rows.findIndex(row => row.every(([a, b]) => c + w / 2 < a || c - w / 2 > b));
      if (ri < 0) continue;
      rows[ri].push([c - w / 2, c + w / 2]);
      const dim = dimOK && sel.t === 'c' && sel.id !== it.e.id;
      if (ri > 0) leaders.push(`<line x1="${it.x}" y1="${rowY[ri] + 5}" x2="${it.x}" y2="${yC - it.r - 18}" stroke="${col('rail')}" stroke-width="1" opacity="${dim ? .45 : 1}"/>`);
      texts.push(`<text x="${c}" y="${rowY[ri]}" text-anchor="middle" font-size="${size}" font-weight="${wt}" fill="${col(tier === 3 ? 'ink' : 'mut')}" opacity="${dim ? .45 : 1}"${halo}>${esc(txt)}</text>`);
    }
    out.push(...leaders, ...texts);
    // beats hidden at this zoom: small notches in the line, still clickable
    for (const e of oa.events) if (!cShown.has(e.id)) out.push(`<g class="st tick" data-k="c|${esc(e.id)}" tabindex="-1" role="button" aria-label="Canon beat ${num[e.id]}: ${esc(e.title)} (zoom in to show)"><circle cx="${cx[e.id]}" cy="${yC}" r="7" fill="transparent"/><circle cx="${cx[e.id]}" cy="${yC}" r="2.3" fill="${col('bg')}"/></g>`);
    for (const it of cItems) {
      const e = it.e; const on = sel && sel.t === 'c' && sel.id === e.id;
      const rel = sel && sel.t === 'f' && P.stories[sel.fid] && P.stories[sel.fid].al && (P.stories[sel.fid].al.beats[sel.id] || {}).o === e.id;
      const dim = dimOK && !on && !rel;
      const fs = e.weight === 'detail' ? 11 : 13;
      out.push(`<g class="st" data-k="c|${esc(e.id)}" tabindex="${exp ? -1 : 0}" role="button" aria-label="Canon beat ${it.i + 1}: ${esc(e.title)}" opacity="${dim ? .55 : 1}"><circle class="ring" cx="${it.x}" cy="${yC}" r="${it.r + 5}" fill="none" stroke="${on || rel ? col('ink') : 'transparent'}" stroke-width="2"/><circle cx="${it.x}" cy="${yC}" r="${it.r + 6}" fill="transparent"/><circle cx="${it.x}" cy="${yC}" r="${it.r}" fill="${col('bg')}" stroke="${col('ink')}" stroke-width="${e.weight === 'major' ? 3.5 : e.weight === 'detail' ? 2.5 : 3}"/><text x="${it.x}" y="${yC + fs * .35}" text-anchor="middle" font-size="${fs}" font-weight="800" fill="${col('ink')}">${it.i + 1}</text></g>`);
    }
  }
  // fic lanes
  lanes.forEach((f, li) => {
    const top = yC + 36 + li * LH, yR = top + 14, yF = top + 68;
    const s = SC[f.id]; const fa = f.an, al = f.al;
    const usable = fa && al && !al.stale && s;
    out.push(`<line x1="0" y1="${top - 4}" x2="${W}" y2="${top - 4}" stroke="${col('line')}" stroke-width="1"/>`);
    const sub = !fa ? 'Not analysed yet' : !usable ? 'Needs comparing again' : `${pct(s.overall)} similar`;
    const selLane = ui.fic === f.id;
    const headTxt = `<text x="16" y="${yF - 6}" font-size="15" font-weight="${selLane ? 800 : 600}" fill="${col('ink')}">${esc(fitText(f.title, L - 26, 15, selLane ? 800 : 600))}</text><text x="16" y="${yF + 14}" font-size="13" fill="${col('mut')}">${esc(sub)}</text>`;
    out.push(`<g class="lanehead" data-lane="${esc(f.id)}"><rect x="0" y="${top}" width="${L - 8}" height="${LH - 8}" fill="transparent"/>${headTxt}</g>`);
    heads.push(`<line x1="0" y1="${top - 4}" x2="${L}" y2="${top - 4}" stroke="${col('line')}" stroke-width="1"/><g class="lanehead" data-lane="${esc(f.id)}" style="cursor:pointer"><rect x="0" y="${top}" width="${L - 8}" height="${LH - 8}" fill="transparent"/>${headTxt}</g>`);
    out.push(`<line x1="${x0 - 12}" y1="${yR}" x2="${x1 + 12}" y2="${yR}" stroke="${col('rail')}" stroke-width="2" stroke-linecap="round"/>`);
    const shown = fa ? new Set(fShownEv(f).map(e => e.id)) : new Set();
    const linked = new Set(); if (usable) for (const id of shown) { const b = al.beats[id]; if (b && b.o && b.rel !== 'new') linked.add(b.o); }
    if (oa) for (const e of oa.events) {
      if (!cShown.has(e.id) && !linked.has(e.id)) continue;
      const x = cx[e.id], small = !cShown.has(e.id);
      const st = usable ? (s.status[e.id] || 'omitted') : null;
      const hi = sel && sel.t === 'c' && sel.id === e.id;
      if (!st) out.push(`<circle cx="${x}" cy="${yR}" r="3.5" fill="${col('rail')}"/>`);
      else if (st === 'omitted') out.push(`<circle cx="${x}" cy="${yR}" r="${hi ? 7 : small ? 3.5 : 5}" fill="${col('bg')}" stroke="${col('om')}" stroke-width="2" stroke-dasharray="3 2.2"/>`);
      else out.push(`<circle cx="${x}" cy="${yR}" r="${hi ? 6.5 : small ? 3 : 4.5}" fill="${col(REL[st].c)}"/>`);
    }
    out.push(`<line x1="${x0 - 12}" y1="${yF}" x2="${x1 + 12}" y2="${yF}" stroke="${col('fl')}" stroke-width="5" stroke-linecap="round"/>`);
    if (!fa) { out.push(`<text x="${(x0 + x1) / 2}" y="${yF + 30}" text-anchor="middle" font-size="13" fill="${col('mut')}">Analyse this fanfic in Sources to place its beats</text>`); return; }
    for (const e of fa.events) if (!shown.has(e.id)) { hidden++; out.push(`<g class="st tick" data-k="f|${esc(f.id)}|${esc(e.id)}" tabindex="-1" role="button" aria-label="${esc(f.title)} beat: ${esc(e.title)} (zoom in to show)"><circle cx="${X(e.pos)}" cy="${yF}" r="7" fill="transparent"/><circle cx="${X(e.pos)}" cy="${yF}" r="2" fill="${col('bg')}"/></g>`); }
    const items = fa.events.filter(e => shown.has(e.id)).map(e => ({ e, x: X(e.pos), r: rad(e) })); spread(items, x0, x1, 5);
    const conns = [], stations = [], labels = [];
    const lrows = ficLabels ? [[], []] : [[]];
    const lblOrder = [];
    for (const it of items) {
      const e = it.e; const b = usable ? al.beats[e.id] : null;
      const rel = !usable ? 'unk' : (b && b.o && b.rel !== 'new' && cx[b.o] != null ? b.rel : 'new');
      const on = sel && sel.t === 'f' && sel.fid === f.id && sel.id === e.id;
      const lk = sel && sel.t === 'c' && b && b.o === sel.id && rel !== 'new';
      const dim = dimOK && !on && !lk;
      const op = dim ? .3 : 1;
      if (rel === 'same' || rel === 'altered' || rel === 'inverted') {
        const ox = cx[b.o], y1 = yF - it.r - 1, y2 = yR + (cShown.has(b.o) ? 5 : 3), my = (y1 + y2) / 2;
        const dash = rel === 'altered' ? ' stroke-dasharray="6 4"' : rel === 'inverted' ? ' stroke-dasharray="1.5 4.5"' : '';
        conns.push(`<path d="M${it.x} ${y1} C${it.x} ${my} ${ox} ${my} ${ox} ${y2}" fill="none" stroke="${col(REL[rel].c)}" stroke-width="${on || lk ? 3.5 : 2.5}" stroke-linecap="round"${dash} opacity="${dim ? .18 : .95}"/>`);
      }
      const n = rel !== 'new' && rel !== 'unk' ? cx[b.o] != null ? canonNum(b.o) : '' : '';
      const ring = `<circle class="ring" cx="${it.x}" cy="${yF}" r="${it.r + 5}" fill="none" stroke="${on || lk ? col('ink') : 'transparent'}" stroke-width="2"/><circle cx="${it.x}" cy="${yF}" r="${it.r + 6}" fill="transparent"/>`;
      const fs = e.weight === 'detail' ? 10 : 13;
      let shape;
      if (rel === 'new') { const d = it.r + 2; shape = `<path d="M${it.x} ${yF - d} L${it.x + d} ${yF} L${it.x} ${yF + d} L${it.x - d} ${yF} Z" fill="${col('ink')}" stroke="${col('bg')}" stroke-width="2"/><text x="${it.x}" y="${yF + (e.weight === 'detail' ? 4 : 5)}" text-anchor="middle" font-size="${e.weight === 'detail' ? 12 : 15}" font-weight="800" fill="${col('bg')}">+</text>`; }
      else if (rel === 'unk') shape = `<circle cx="${it.x}" cy="${yF}" r="${it.r}" fill="${col('om')}" stroke="${col('bg')}" stroke-width="2"/>`;
      else { const fillK = REL[rel].c; const txtK = { same: 'onsame', alt: 'onalt', inv: 'oninv' }[fillK]; shape = `<circle cx="${it.x}" cy="${yF}" r="${it.r}" fill="${col(fillK)}" stroke="${col('bg')}" stroke-width="2"/><text x="${it.x}" y="${yF + fs * .35}" text-anchor="middle" font-size="${fs}" font-weight="800" fill="${col(txtK)}">${n}</text>`; }
      const aria = `${f.title} beat: ${e.title}. ${rel === 'new' ? 'New in fic' : rel === 'unk' ? '' : REL[rel].verb + ' canon beat ' + n}`;
      stations.push(`<g class="st" data-k="f|${esc(f.id)}|${esc(e.id)}" tabindex="${exp ? -1 : 0}" role="button" aria-label="${esc(aria)}" opacity="${op}">${ring}${shape}</g>`);
      if (ficLabels || (rel === 'new' && e.weight === 'major' && !narrow)) lblOrder.push({ it, rel, op });
    }
    lblOrder.sort((a, b) => (b.rel === 'new') - (a.rel === 'new') || tierOf(b.it.e) - tierOf(a.it.e) || a.it.x - b.it.x);
    for (const { it, rel, op } of lblOrder) {
      const tier = tierOf(it.e), size = ficLabels ? 12 : 13, wt = tier === 3 || rel === 'new' ? 600 : 400;
      const txt = fitText(it.e.title, ficLabels ? lblW * .9 : 140, size, wt); if (!txt) continue;
      const w = tw(txt, size, wt) + 10; const c = clamp(it.x, x0 + w / 2 - 20, W - w / 2 - 2);
      const ri = lrows.findIndex(row => row.every(([a, zz]) => c + w / 2 < a || c - w / 2 > zz)); if (ri < 0) continue;
      lrows[ri].push([c - w / 2, c + w / 2]);
      const y = ficLabels ? yF + 31 + ri * 16 : yF + it.r + 17;
      labels.push(`<text x="${c}" y="${y}" text-anchor="middle" font-size="${size}" font-weight="${wt}" fill="${col(rel === 'new' || tier === 3 ? 'ink' : 'mut')}" opacity="${op}"${halo}>${esc(txt)}</text>`);
    }
    out.push(...conns, ...stations, ...labels);
  });
  if (exp) {
    const ly = H - 26; let lx = 24;
    const item = (draw, label) => { out.push(draw(lx), `<text x="${lx + 30}" y="${ly + 5}" font-size="13" fill="${PAL_EXP.mut}">${label}</text>`); lx += 30 + tw(label, 13, 400) + 22; };
    item(x => `<circle cx="${x + 10}" cy="${ly}" r="8" fill="${PAL_EXP.same}"/>`, 'Same beat');
    item(x => `<circle cx="${x + 10}" cy="${ly}" r="8" fill="${PAL_EXP.alt}"/>`, 'Altered (dashed link)');
    item(x => `<circle cx="${x + 10}" cy="${ly}" r="8" fill="${PAL_EXP.inv}"/>`, 'Inverted (dotted link)');
    item(x => `<path d="M${x + 10} ${ly - 9} L${x + 19} ${ly} L${x + 10} ${ly + 9} L${x + 1} ${ly} Z" fill="${PAL_EXP.ink}"/>`, 'New in fic');
    item(x => `<circle cx="${x + 10}" cy="${ly}" r="6" fill="#fff" stroke="${PAL_EXP.om}" stroke-width="2" stroke-dasharray="3 2.2"/>`, 'Dropped canon beat');
    item(x => `<circle cx="${x + 10}" cy="${ly}" r="8" fill="#fff" stroke="${PAL_EXP.ink}" stroke-width="3"/>`, 'Numbers = canon beat');
    out.push(`<text x="${W - 24}" y="${ly + 5}" text-anchor="end" font-size="13" fill="${PAL_EXP.mut}">${esc(LVL[thr])}${hidden ? ` (${hidden} smaller beats not shown)` : ''}</text>`);
  }
  out.push('</svg>');
  const hw = L - 6;
  const headSvg = exp ? '' : `<svg width="${hw}" height="${H}" viewBox="0 0 ${hw} ${H}" font-family="${font}" aria-hidden="true"><rect width="${hw}" height="${H}" fill="${col('bg')}"/><line x1="${hw - .5}" y1="0" x2="${hw - .5}" y2="${H}" stroke="${col('line')}"/>${heads.join('')}</svg>`;
  return { svg: out.join(''), W, H, heads: headSvg, geo: { L, plotW: x1 - x0 }, hidden, thr };
}
function mapReady() { const o = orig(); return !!(o && o.an); }
function drawMap() {
  const wrap = $('#mapWrap'); const o = orig();
  if (!o || !o.an) {
    ui.mapGeo = null; wrap.classList.remove('pan');
    const pj = o && !P.sample ? pendingJob(P.id, o.id) : null; const de = defEng();
    wrap.innerHTML = `<div class="empty-map"><p>${o ? `“${esc(o.title)}” has not been analysed yet. Map its beats to draw the timeline.` : 'This project has no original yet.'}</p>${o ? (pj ? `<p class="jline" data-jl="${esc(o.id)}">${esc(storyJobText(o.id))}</p><p><button class="btn" type="button" data-act="jobs">Show the queue</button></p>` : `<button class="btn pri" type="button" data-act="analyse" data-sid="${esc(o.id)}" data-eng="${de}" data-model="${esc(defModel(de))}">Analyse with ${esc(engDesc(de, defModel(de)))}</button> <button class="btn" type="button" data-act="runopts" data-kind="analyse" data-sid="${esc(o.id)}">Options…</button> ${de === 'quick' ? '' : `<button class="btn" type="button" data-act="analyse" data-sid="${esc(o.id)}" data-eng="quick">Quick analyse</button>`}`) : ''}</div>`;
    updZoomUi(null); return;
  }
  const w = wrap.clientWidth || 900; const sl = wrap.scrollLeft;
  const m = mapSVG(false, w - 2);
  const fa = document.activeElement, fk = fa && fa !== wrap && wrap.contains(fa) && fa.dataset ? fa.dataset.k : null;   // the focused beat survives the redraw
  wrap.innerHTML = `<div class="mapin" style="width:${m.W}px"><div class="mapheads" id="mapHeads">${m.heads}</div>${m.svg}</div>`;
  wrap.scrollLeft = sl;
  if (fk) { const n = wrap.querySelector(`[data-k="${CSS.escape(fk)}"]`); if (n) n.focus({ preventScroll: true }); }
  ui.mapGeo = m.geo;
  wrap.style.scrollPaddingLeft = (m.geo.L + 8) + 'px';      // a beat that gets focus is scrolled clear of the pinned lane names
  wrap.classList.toggle('pan', m.W > w + 2);
  updHeads(); updZoomUi(m);
}
function updHeads() { const h = $('#mapHeads'); if (h) h.classList.toggle('on', $('#mapWrap').scrollLeft > 4); }
function updZoomUi(m) {
  const ok = !!m; const z = ui.zoom;
  $('#zRange').value = String(Math.log2(z)); $('#zRange').disabled = !ok;
  $('#zOut').disabled = !ok || z <= ZMIN + 1e-6; $('#zIn').disabled = !ok || z >= ZMAX - 1e-6; $('#zFit').disabled = !ok || Math.abs(z - 1) < 1e-6;
  $('#zRange').setAttribute('aria-valuetext', `${Math.round(z * 100)}%, ${LVL[thrOf(z)]}`);
  $('#zLvl').textContent = ok ? `${Math.round(z * 100)}% · ${LVL[m.thr]}${m.hidden ? ` · ${m.hidden} smaller hidden` : ''}` : '';
}
// zoom to z, keeping the story position under clientX (or the middle of the view) where it was
function zoomTo(z, clientX) {
  z = clamp(Math.round(z * 1000) / 1000, ZMIN, ZMAX); if (!mapReady() || Math.abs(z - ui.zoom) < 1e-4) return;
  const wrap = $('#mapWrap'), g = ui.mapGeo, r = wrap.getBoundingClientRect();
  const vx = clientX == null ? wrap.clientWidth / 2 : clamp(clientX - r.left, 0, wrap.clientWidth);
  const frac = g ? (wrap.scrollLeft + vx - g.L) / g.plotW : 0;
  ui.zoom = z; lsSet('cbm:zoom', String(z));
  if (ui.sel && ui.sel.auto) { ui.sel = pickDefault(); renderDetail(); }
  drawMap();
  const g2 = ui.mapGeo; if (g && g2) { wrap.scrollLeft = g2.L + frac * g2.plotW - vx; updHeads(); }
}
function zoomStep(dir, clientX) {
  const z = ui.zoom;
  const next = dir > 0 ? ZSTOPS.find(s => s > z + 1e-3) : [...ZSTOPS].reverse().find(s => s < z - 1e-3);
  if (next != null) zoomTo(next, clientX);
}
// which zoom shows a selected beat: its own weight, or the weight of the canon beat it matches
function selTier(sel) {
  const o = orig(); if (!sel || !o || !o.an) return 3;
  if (sel.t === 'c') { const e = o.an.events.find(x => x.id === sel.id); return e ? tierOf(e) : 3; }
  const f = P.stories[sel.fid]; const e = f && f.an && f.an.events.find(x => x.id === sel.id); if (!e) return 3;
  let t = tierOf(e); const b = f.al && !f.al.stale && f.al.beats[e.id];
  if (b && b.o && b.rel !== 'new') { const c = o.an.events.find(x => x.id === b.o); if (c) t = Math.max(t, tierOf(c)); }
  return t;
}
function revealSel(smooth = true) {
  const sel = ui.sel; if (!sel || sel.auto || !mapReady() || (sel.t === 'f' && !visFics().some(f => f.id === sel.fid))) return;
  const t = selTier(sel);
  if (t < thrOf(ui.zoom)) { ui.zoom = t === 2 ? Math.max(1, Math.min(ui.zoom, 1.99)) : 2; lsSet('cbm:zoom', String(ui.zoom)); drawMap(); }
  const key = sel.t === 'c' ? `c|${sel.id}` : `f|${sel.fid}|${sel.id}`;
  const wrap = $('#mapWrap'); const n = $(`#mapWrap .st:not(.tick)[data-k="${CSS.escape(key)}"]`); if (!n) return;
  const r = n.getBoundingClientRect(), w = wrap.getBoundingClientRect(), L = ui.mapGeo ? ui.mapGeo.L : 0;
  if (r.left < w.left + (wrap.scrollLeft > 4 ? L : 0) || r.right > w.right - 8) {
    const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
    wrap.scrollTo({ left: wrap.scrollLeft + (r.left + r.width / 2) - (w.left + w.width / 2), behavior: smooth && !reduce ? 'smooth' : 'auto' });
  }
}

/* ---------- detail strip ---------- */
function pickDefault() {
  const o = orig(); if (!o || !o.an || !o.an.events.length) return null;
  let best = null, bestN = -Infinity; const thr = thrOf(ui.zoom);
  for (const e of o.an.events) {
    let n = 0; for (const f of visFics()) { const s = SC[f.id]; if (s && s.status[e.id] !== 'same') n++; }
    const k = n + (e.weight === 'major' ? 1.5 : e.weight === 'detail' ? -.5 : 0) + (tierOf(e) >= thr ? 100 : 0);
    if (k > bestN) { bestN = k; best = e; }
  }
  return { t: 'c', id: best.id, auto: true };
}
function validSel(s) {
  if (!s) return false; const o = orig();
  if (s.t === 'c') return !!(o && o.an && o.an.events.some(e => e.id === s.id));
  const f = P.stories[s.fid]; return !!(f && f.an && f.an.events.some(e => e.id === s.id));
}
const charName = (an, id) => ((an.chars || []).find(c => c.id === id) || {}).name || id;
const driversHtml = (an, e) => e.drivers && e.drivers.length ? `<p><b>Why:</b> ${e.drivers.map(d => `${esc(charName(an, d.c))} ${esc(d.why)}`).join('; ')}</p>` : '';
const charsHtml = (an, e) => e.chars && e.chars.length ? `<div class="tags" style="margin-top:8px">${e.chars.map(c => `<span class="tag">${esc(charName(an, c))}</span>`).join('')}</div>` : '';
function renderDetail() {
  const box = $('#detail'); const o = orig();
  if (!o || !o.an) { box.hidden = true; return; }
  box.hidden = false;
  if (!validSel(ui.sel)) ui.sel = pickDefault();
  const sel = ui.sel; if (!sel) { box.innerHTML = '<p class="note">Select a station on the map to see its details.</p>'; return; }
  if (sel.t === 'c') {
    const i = o.an.events.findIndex(e => e.id === sel.id); const e = o.an.events[i];
    const rows = visFics().map(f => {
      const s = SC[f.id];
      if (!s) return `<li><b>${esc(f.title)}</b> <span class="note">${f.an ? 'needs comparing again' : 'not analysed'}</span></li>`;
      const st = s.status[e.id] || 'omitted';
      if (st === 'omitted') return `<li>${relChip('omitted')} <b>${esc(f.title)}</b><div class="note">${esc(f.al.omitted[e.id] || 'No corresponding beat.')}</div></li>`;
      const matches = f.an.events.filter(x => (f.al.beats[x.id] || {}).o === e.id);
      return matches.map(fe => { const b = f.al.beats[fe.id]; return `<li><button type="button" data-goto="f|${esc(f.id)}|${esc(fe.id)}">${relChip(b.rel)} <b>${esc(f.title)}</b> · ${Math.round(fe.pos)}%: ${esc(fe.title)}<div class="note">${esc(b.note || fe.summary)}</div></button></li>`; }).join('');
    }).join('');
    box.innerHTML = `<div class="dhead"><span class="dnum">${i + 1}</span><div class="dtit"><h3>${esc(e.title)}</h3><p class="meta">Original · ${WLBL[e.weight] || esc(e.weight)} · ${esc(e.fn)} · ${Math.round(e.pos)}% through</p></div><div class="dact"><button class="btn sm" type="button" data-act="editbeat" data-sid="${esc(o.id)}" data-eid="${esc(e.id)}">Edit beat</button><button class="btn sm" type="button" data-act="addbeat" data-sid="${esc(o.id)}" data-pos="${e.pos}">Add beat</button></div></div>
    <div class="dgrid"><div><h4>What happens</h4><p>${esc(e.summary)}</p>${e.outcome ? `<p><b>Result:</b> ${esc(e.outcome)}</p>` : ''}${driversHtml(o.an, e)}${charsHtml(o.an, e)}</div>
    <div><h4>In the fanfics</h4>${rows ? `<ul class="flist">${rows}</ul>` : '<p class="note">Add a fanfic to see how it treats this beat.</p>'}</div></div>`;
  } else {
    const f = P.stories[sel.fid]; const e = f.an.events.find(x => x.id === sel.id);
    const b = f.al && !f.al.stale ? f.al.beats[e.id] : null;
    const oe = b && b.o ? o.an.events.find(x => x.id === b.o) : null;
    const rel = oe ? b.rel : b ? 'new' : null;
    const right = !b ? '<p class="note">This fanfic needs comparing with the original before its beats can be matched.</p>'
      : oe ? `<p>${relChip(rel)} canon beat ${canonNum(oe.id)}: <b>${esc(oe.title)}</b></p><p class="note">${esc(b.note)}</p><p style="margin-top:8px">${esc(oe.summary)}</p>${driversHtml(o.an, oe)}`
        : `<p>${relChip('new')}</p><p class="note">${esc(b.note || 'No canon counterpart.')}</p>`;
    const fillC = rel && rel !== 'new' ? REL[rel].c : 'ink';
    box.innerHTML = `<div class="dhead"><span class="dnum f" style="background:var(--${fillC});color:var(--${fillC === 'alt' ? 'onalt' : fillC === 'ink' ? 'bg' : 'onsame'})">${oe ? canonNum(oe.id) : '+'}</span><div class="dtit"><h3>${esc(e.title)}</h3><p class="meta">${esc(f.title)} · ${WLBL[e.weight] || esc(e.weight)} · ${esc(e.fn)} · ${Math.round(e.pos)}% through${oe ? ` (canon: ${Math.round(oe.pos)}%)` : ''}</p></div><div class="dact"><button class="btn sm" type="button" data-act="editbeat" data-sid="${esc(f.id)}" data-eid="${esc(e.id)}">Edit or rematch</button><button class="btn sm" type="button" data-act="addbeat" data-sid="${esc(f.id)}" data-pos="${e.pos}">Add beat</button></div></div>
    <div class="dgrid"><div><h4>In “${esc(f.title)}”</h4><p>${esc(e.summary)}</p>${e.outcome ? `<p><b>Result:</b> ${esc(e.outcome)}</p>` : ''}${driversHtml(f.an, e)}${charsHtml(f.an, e)}</div><div><h4>Against the original</h4>${right}</div></div>`;
  }
}

/* ---------- tabs ---------- */
function renderTab() {
  $$('#tabs .tab').forEach(t => t.setAttribute('aria-selected', String(t.dataset.tab === ui.tab)));
  $('#tabBody').setAttribute('aria-labelledby', 't-' + ui.tab);
  $('#tabBody').innerHTML = ({ scores: tabScores, matrix: tabMatrix, characters: tabChars, analysis: tabAnalysis, sources: tabSources }[ui.tab] || tabScores)();
}
const meter = (label, v, txt) => `<div class="mrow"><span>${label}</span><div class="mtrack"><i style="width:${clamp(v, 0, 1) * 100}%"></i></div><span class="n">${txt || pct(v)}</span></div>`;
function tabScores() {
  const fs = fics(); const o = orig(); const de = defEng();
  if (!o || !o.an) return '<p class="lede">Analyse the original first; scores compare each fanfic against its beats.</p>';
  if (!fs.length) return `<p class="lede">No fanfics yet. <button class="btn sm pri" type="button" data-act="addfic">Add a fanfic</button></p>`;
  const rows = fs.map(f => {
    const s = SC[f.id];
    if (!s) return `<div class="srow"><div><h3>${esc(f.title)}</h3><p class="meta">${esc(f.author || '')}</p></div><div><p class="note">${f.an ? 'This fanfic needs comparing with the current original.' : 'Not analysed yet.'}</p><p class="jline" data-jl="${esc(f.id)}" hidden></p><p style="margin-top:8px">${P.sample || !pendingJob(P.id, f.id) ? (f.an ? `<button class="btn sm" type="button" data-act="realign" data-sid="${esc(f.id)}">Compare again</button>` : `<button class="btn sm" type="button" data-act="analyse" data-sid="${esc(f.id)}" data-eng="${de}" data-model="${esc(defModel(de))}">Analyse with ${esc(ENG[de].short)}</button>`) : ''}</p></div></div>`;
    const dv = divEvent(s), div = dv ? `First departure: beat ${canonNum(dv.id)}, “${esc(dv.title)}” (${REL[s.divRel].label.toLowerCase()}) at ${Math.round(dv.pos)}% of canon.` : 'No departure from canon beats.';
    return `<div class="srow"><div><h3>${esc(f.title)}</h3><p class="meta">${esc(f.author || 'Unknown author')} · ${f.an.events.length} beats</p><div class="big">${pct(s.overall)}<small>similar overall</small></div><p class="note" style="margin-top:8px">${div}</p></div>
    <div><div style="font-size:14px">Canon beats: ${s.counts.same} same, ${s.counts.altered} altered, ${s.counts.inverted} inverted, ${s.counts.omitted} dropped; ${s.counts.new} new beats added</div>${segBar(s, 'seg')}
    <div class="meters">${meter('Beats kept (weighted)', s.retention)}${meter('Major beats kept', s.majT ? s.majK / s.majT : 0, `${s.majK}/${s.majT}`)}${meter('Order preserved', s.order)}${meter('Motivations', s.motives)}${meter('Characters', s.chars)}${meter('Invented beats', s.invention)}${meter('Pacing shift', clamp(s.drift / 50, 0, 1), Math.round(s.drift) + ' pts')}</div></div></div>`;
  }).join('');
  return `<div class="sec"><h2>How close each fanfic stays to the original</h2><p class="lede">Similarity weighs kept beats (major beats count double, small details half), their order, characters' motivations and traits, and how much is invented. Pacing shift is the average distance between where a beat falls in canon and in the fic.</p>${rows}</div>${howHtml()}`;
}
function howHtml() {
  return `<details class="how"><summary>How the scores are worked out</summary>
  <ul><li><b>Beats kept</b>: each canon beat scores 1 if a fic keeps it, 0.6 if altered, 0.3 if inverted, 0 if dropped; major beats count double and small details half.</li>
  <li><b>Order preserved</b>: share of pairs of kept beats that appear in the same order as canon.</li>
  <li><b>Motivations</b> and <b>Characters</b>: the motive and trait similarity of each canon character's counterpart (0 if absent), with protagonists and antagonists counting double.</li>
  <li><b>Invented beats</b>: share of the fic's beats with no canon counterpart.</li>
  <li><b>Similarity overall</b> = 40% beats kept + 10% order + 20% motivations + 15% characters + 15% (1 − invented).</li></ul>
  <p>Beat matches come from a language model's reading of both stories (the Claude API or a local Ollama model), or from word and concept overlap in quick offline mode, which is approximate. Any match can be corrected with “Edit or rematch”.</p></details>`;
}
function tabMatrix() {
  const o = orig(); if (!o || !o.an) return '<p class="lede">Analyse the original to build the matrix.</p>';
  const fs = fics();
  const head = `<tr><th class="n">#</th><th>Canon beat</th><th>Weight</th><th class="n">At</th>${fs.map(f => `<th>${esc(trunc(f.title, 28))}</th>`).join('')}</tr>`;
  const body = o.an.events.map((e, i) => `<tr class="${e.weight === 'major' ? 'maj' : e.weight === 'detail' ? 'det' : ''}"><td class="n">${i + 1}</td><td>${esc(e.title)}</td><td>${esc(e.weight)}</td><td class="n">${Math.round(e.pos)}%</td>${fs.map(f => {
    const s = SC[f.id]; if (!s) return '<td class="note">n/a</td>';
    const st = s.status[e.id] || 'omitted';
    if (st === 'omitted') return `<td>${relChip('omitted')}</td>`;
    const fe = f.an.events.find(x => x.id === s.best[e.id]);
    return `<td>${relChip(st)} <span class="note" style="white-space:nowrap">at ${Math.round(fe.pos)}%</span></td>`;
  }).join('')}</tr>`).join('');
  const foot = `<tr><td></td><td><b>New beats in fic</b></td><td></td><td></td>${fs.map(f => { const s = SC[f.id]; if (!s) return '<td></td>'; const nb = f.an.events.filter(x => { const b = f.al.beats[x.id]; return !b || !b.o || b.rel === 'new'; }); return `<td><b>${nb.length}</b>${nb.length ? `<div class="note">${nb.map(x => esc(trunc(x.title, 34))).join('; ')}</div>` : ''}</td>`; }).join('')}</tr>
  <tr><td></td><td><b>Similarity</b></td><td></td><td></td>${fs.map(f => `<td><b>${SC[f.id] ? pct(SC[f.id].overall) : 'n/a'}</b></td>`).join('')}</tr>`;
  return `<div class="sec"><h2>Every canon beat, fic by fic</h2><p class="lede">Rows follow the original's beats in order; each column shows how a fanfic handles that beat and where it falls in the fic.</p><div class="scroll"><table class="tbl">${head}${body}${foot}</table></div></div>`;
}
function traitTags(kept, lost, added) {
  return `<div class="tags">${kept.map(t => `<span class="tag">${esc(t)}</span>`).join('')}${lost.map(t => `<span class="tag lost">${esc(t)}</span>`).join('')}${added.map(t => `<span class="tag add">+ ${esc(t)}</span>`).join('')}</div>`;
}
const statusChip = st => `<span class="rel ${st === 'absent' ? 'omitted' : st === 'new' ? 'new' : ''}" style="--c:var(--${CST[st][0]})"><i></i>${CST[st][1]}</span>`;
function tabChars() {
  const o = orig(); if (!o || !o.an) return '<p class="lede">Analyse the original to compare characters.</p>';
  const fs = fics().filter(f => SC[f.id]);
  const overview = fs.length ? `<div class="scroll"><table class="tbl"><tr><th>Canon character</th>${fs.map(f => `<th>${esc(trunc(f.title, 26))}</th>`).join('')}</tr>${o.an.chars.map(c => `<tr><td><b>${esc(c.name)}</b><div class="note">${esc(c.role)}</div></td>${fs.map(f => { const a = f.al.chars.find(x => x.o === c.id); if (!a) return '<td></td>'; const fc = a.f ? f.an.chars.find(x => x.id === a.f) : null; return `<td>${statusChip(a.status)}${fc && fc.name !== c.name ? `<div class="note">as ${esc(fc.name)}</div>` : ''}${a.f ? `<div class="note" style="white-space:nowrap">motive ${pct(a.motiveSim)} · traits ${pct(a.traitSim)}</div>` : ''}</td>`; }).join('')}</tr>`).join('')}</table></div>` : '<p class="note">Analyse a fanfic to compare its characters.</p>';
  const cur = fs.find(f => f.id === ui.fic) || fs[0];
  let detail = '';
  if (cur) {
    const al = cur.al;
    const cards = al.chars.map(a => {
      const oc = a.o ? o.an.chars.find(c => c.id === a.o) : null, fc = a.f ? cur.an.chars.find(c => c.id === a.f) : null;
      const side = (c, label, tags) => c ? `<div><div class="role">${label}</div><h4>${esc(c.name)} <span class="role">${esc(c.role)}</span></h4>${tags}<ul>${c.motives.map(m => `<li>${esc(m)}</li>`).join('') || '<li class="note">No motivation stated</li>'}</ul>${c.arc ? `<p class="note" style="margin-top:6px">${esc(c.arc)}</p>` : ''}</div>` : `<div><div class="role">${label}</div><p class="note" style="margin-top:6px">${label === 'Canon' ? 'Not in the original' : 'Does not appear'}</p></div>`;
      const ocTags = oc ? traitTags(oc.traits, [], []) : '';
      const kept = a.kept.length || a.lost.length || a.added.length ? a : { kept: [], lost: [], added: fc ? fc.traits : [] };
      const fcTags = fc ? traitTags(kept.kept, kept.lost, kept.added) : '';
      return `<div class="ccard"><div style="display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center">${statusChip(a.status)}<b>${esc(oc ? oc.name : fc ? fc.name : '')}</b></div><div class="cc">${side(oc, 'Canon', ocTags)}${side(fc, 'In “' + esc(trunc(cur.title, 30)) + '”', fcTags)}</div>${a.o && a.f ? `<div class="cfoot"><span class="minim">Motives <span class="mtrack"><i style="width:${a.motiveSim * 100}%"></i></span> ${pct(a.motiveSim)}</span><span class="minim">Traits <span class="mtrack"><i style="width:${a.traitSim * 100}%"></i></span> ${pct(a.traitSim)}</span>${a.note ? `<span>${esc(a.note)}</span>` : ''}</div>` : a.note ? `<div class="cfoot"><span>${esc(a.note)}</span></div>` : ''}</div>`;
    }).join('');
    detail = `<div class="sec"><h2>Characters in “${esc(cur.title)}”</h2><div class="seg-ctl">${fs.map(f => `<button type="button" data-fic="${esc(f.id)}" aria-pressed="${f.id === cur.id}">${esc(trunc(f.title, 30))}</button>`).join('')}</div><p class="lede">Struck-through traits are canon traits the fic drops; outlined ones are new.</p><div class="cgrid">${cards}</div></div>`;
  }
  return `<div class="sec"><h2>Who survives the adaptation</h2><p class="lede">Each canon character's counterpart in every fanfic, including role swaps in alternate universes, with how closely their motivation and traits match.</p>${overview}</div>${detail}`;
}
const themeTags = (list, cls = '') => list && list.length ? `<span class="tags" style="display:inline-flex">${list.map(t => `<span class="tag ${cls}">${esc(t)}</span>`).join('')}</span>` : '<span class="note">none</span>';
function tabAnalysis() {
  const o = orig(); if (!o || !o.an) return '<p class="lede">Analyse the original to see its structure.</p>';
  const an = o.an; const maj = an.events.filter(e => e.weight === 'major');
  const fnCount = {}; an.events.forEach(e => fnCount[e.fn] = (fnCount[e.fn] || 0) + 1);
  const canon = `<div class="sec"><h2>The original: ${esc(o.title)}</h2><div class="two"><div>${an.logline ? `<p class="logline">${esc(an.logline)}</p>` : ''}<p>${esc(an.summary)}</p><p style="margin-top:10px"><b>Themes:</b> ${themeTags(an.themes)}</p><p class="note" style="margin-top:10px">${an.events.length} beats (${maj.length} major), ${an.chars.length} characters. ${Object.entries(fnCount).map(([k, v]) => `${v} ${esc(k)}`).join(', ')}.</p></div>
  <div><h4 style="font-size:15px;margin-bottom:4px">Major beats</h4><ol class="blist">${maj.map(e => `<li><b>${esc(e.title)}</b> <span class="note">${esc(e.fn)}, ${Math.round(e.pos)}%</span></li>`).join('')}</ol></div></div></div>`;
  const blocks = fics().map(f => {
    const s = SC[f.id];
    if (!f.an) return `<div class="fblock"><h3 style="font-size:20px">${esc(f.title)}</h3><p class="note">Not analysed yet.</p></div>`;
    const al = f.al, dv = divEvent(s);
    return `<div class="fblock"><h3 style="font-size:20px">${esc(f.title)}${s ? ` <span class="note" style="font-weight:600">${pct(s.overall)} similar</span>` : ''}</h3><p class="meta">${esc(f.author || 'Unknown author')} · ${engineLabel(f)}</p>
    <div class="two" style="margin-top:10px"><div>${f.an.logline ? `<p class="logline" style="font-size:18px">${esc(f.an.logline)}</p>` : ''}<p>${esc(VD[f.id] || '')}</p>${al && al.divergence ? `<p style="margin-top:8px"><b>Where it departs:</b> ${esc(al.divergence)}</p>` : dv ? `<p style="margin-top:8px"><b>First departure:</b> beat ${canonNum(dv.id)}, “${esc(dv.title)}” (${REL[s.divRel].label.toLowerCase()}).</p>` : ''}</div>
    <div>${al && !al.stale ? `<p><b>Themes kept:</b> ${themeTags(al.themes.shared)}</p><p style="margin-top:6px"><b>Dropped:</b> ${themeTags(al.themes.dropped, 'lost')}</p><p style="margin-top:6px"><b>Added:</b> ${themeTags(al.themes.added, 'add')}</p>` : '<p class="note">Compare with the original to see theme changes.</p>'}<p style="margin-top:10px">${esc(f.an.summary)}</p></div></div></div>`;
  }).join('');
  return canon + (blocks ? `<div class="sec"><h2>The fanfics against it</h2>${blocks}</div>` : '') + howHtml();
}
function engineLabel(s) {
  if (!s.an) return 'not analysed';
  const e = { claude: 'analysed with Claude', api: 'analysed with the Claude API', ollama: 'analysed with Ollama', quick: 'quick offline analysis (approximate)', sample: 'example analysis written for this page' }[s.engine] || 'analysed';
  return e + (s.model && isSrvEng(s.engine) ? ` (${esc(s.model)})` : '') + (s.analyzedAt && s.engine !== 'sample' ? ' ' + fmtWhen(s.analyzedAt) : '');
}
function tabSources() {
  const o = orig(); const de = defEng(), dm = defModel(de);
  const card = s => {
    const isO = s.role === 'original';
    const stale = !isO && s.an && (!s.al || s.al.stale) && o && o.an;
    const edited = s.an && s.textEdited && s.analyzedAt && s.textEdited > s.analyzedAt;
    const pend = !P.sample && pendingJob(P.id, s.id);
    const jl = storyJobText(s.id);
    return `<div class="src"><div><div class="note">${isO ? 'Original' : 'Fanfic'} · ${s.words.toLocaleString()} words · ${engineLabel(s)}</div><h3>${esc(s.title)}${s.author ? ` <span class="note" style="font-weight:400">by ${esc(s.author)}</span>` : ''}</h3>${s.an ? `<p class="note">${s.an.events.length} beats (${s.an.events.filter(e => e.weight === 'major').length} major, ${s.an.events.filter(e => e.weight === 'detail').length} small details), ${s.an.chars.length} characters</p>` : ''}${stale && !pend ? '<p class="warn">The original changed since this was compared. Compare again to refresh its matches.</p>' : ''}${edited && !pend ? '<p class="warn">The text was edited after the last analysis.</p>' : ''}<p class="jline${/^Last .* failed/.test(jl) ? ' bad' : ''}" data-jl="${esc(s.id)}"${jl ? '' : ' hidden'}>${esc(jl)}</p></div>
    <div class="acts"><button class="btn sm" type="button" data-act="edittext" data-sid="${esc(s.id)}">Edit text</button>${pend ? `<button class="btn sm" type="button" data-act="jobs">Show in queue</button>` : `<button class="btn sm${s.an ? '' : ' pri'}" type="button" data-act="analyse" data-sid="${esc(s.id)}" data-eng="${de}" data-model="${esc(dm)}">${s.an ? 'Re-analyse' : 'Analyse'} with ${esc(ENG[de].short)}</button><button class="btn sm" type="button" data-act="runopts" data-kind="analyse" data-sid="${esc(s.id)}">Options…</button>${de === 'quick' ? '' : `<button class="btn sm" type="button" data-act="analyse" data-sid="${esc(s.id)}" data-eng="quick">Quick analyse</button>`}${!isO && s.an && o && o.an ? `<button class="btn sm" type="button" data-act="realign" data-sid="${esc(s.id)}">Compare again</button>` : ''}`}${isO ? '' : `<button class="btn sm danger" type="button" data-act="removefic" data-sid="${esc(s.id)}">Remove</button>`}</div></div>`;
  };
  const llmOK = ['api', 'ollama'].some(e => engState(e).ok);
  const engNote = llmOK ? `Analyses run with <b>${esc(engDesc(de, dm))}</b>. Each one joins the <button class="linkbtn" type="button" data-act="jobs">queue</button>, so you can line up several slow analyses and keep working. <button class="linkbtn" type="button" data-act="engines">Change engines</button>`
    : !SRV.cfg ? 'Checking which analysis engines are available…'
      : `Only quick offline analysis is available right now. To read stories with a model, add a Claude API key or start Ollama. <button class="linkbtn" type="button" data-act="engines">How to set up engines</button>`;
  const todo = [o, ...fics()].filter(s => s && !s.an && s.hasText && (P.sample || !pendingJob(P.id, s.id)));
  return `<div class="sec"><h2>Texts in this project</h2><p class="lede">${engNote}</p>${o ? card(o) : ''}${fics().map(card).join('')}<p style="margin-top:16px;display:flex;flex-wrap:wrap;gap:8px"><button class="btn pri" type="button" data-act="addfic">Add fanfic</button><button class="btn" type="button" data-act="queueall" ${todo.length ? '' : 'disabled'}>Analyse all not yet analysed${todo.length ? ` (${todo.length})` : ''}</button><button class="btn" type="button" data-act="realignall" ${fics().some(f => f.an) && o && o.an ? '' : 'disabled'}>Compare all again</button><button class="btn danger" type="button" data-act="delproject">${P.sample ? 'Close example' : 'Delete project'}</button></p></div>`;
}

/* ---------- queue display ---------- */
function jobDyn(j) {
  if (j.status === 'running') return [j.step, j.sub, j.chars ? `${j.chars.toLocaleString()} characters received` : '', elapsed(j)].filter(Boolean).join(' · ');
  if (j.status === 'waiting') return `${j.error || 'Busy.'} Trying again ${j.retryAt > srvNow() ? 'in ' + dur(j.retryAt - srvNow()) : 'now'} (attempt ${j.attempts + 1} of 4).`;
  if (j.status === 'queued') { const b = blockedBy(j); return JQ.paused ? 'Queue paused.' : b ? `Waits for “${trunc(b.stitle, 30)}” to finish.` : j.resumable ? 'Will resume where it stopped.' : 'Waiting for a free slot.'; }
  if (j.status === 'done') return `Done in ${elapsed(j)}${j.note ? `; ${j.note}` : ''}.${j.usage && (j.usage.input || j.usage.output) ? ` ${(j.usage.input + j.usage.output).toLocaleString()} tokens.` : ''}`;
  if (j.status === 'cancelled') return `Stopped ${fmtWhen(j.finished)}.${j.resumable ? ' Retry resumes where it stopped.' : ''}`;
  return fmtWhen(j.finished);
}
function storyJobText(sid) {
  if (!P || P.sample) return '';
  const j = pendingJob(P.id, sid);
  if (j) return j.status === 'running' ? `${jobTitle(j, true)}: ${j.step || 'starting…'}` : j.status === 'waiting' ? `Waiting to retry: ${j.error || ''}` : `Queued: ${j.kind === 'analyse' ? 'analysis' : 'comparison'} with ${engDesc(j.eng, j.model)}.`;
  const s = P.stories[sid]; const f = lastFailed(P.id, sid, s && s.analyzedAt);
  return f ? `Last ${f.kind === 'analyse' ? 'analysis' : 'comparison'} failed: ${f.error}` : '';
}
const jbtn = (op, j, label, aria) => `<button class="btn" type="button" data-jact="${op}" data-jid="${esc(j.id)}"${aria ? ` aria-label="${esc(aria)}"` : ''}>${label}</button>`;
function jobRow(j, lv) {
  const live = jobLive(j); const i = lv.indexOf(j);
  const pc = j.prog && j.prog.n ? j.prog.i / j.prog.n : null;
  const bar = j.status === 'running' ? `<div class="jbar${pc == null || pc === 0 ? ' ind' : ''}" aria-hidden="true"><i style="width:${pc ? Math.max(4, pc * 100) : 30}%"></i></div>` : '';
  const acts = [
    live ? jbtn('cancel', j, j.status === 'running' ? 'Stop' : 'Cancel') : '',
    j.status === 'waiting' ? jbtn('now', j, 'Retry now') : '',
    j.status === 'failed' || j.status === 'cancelled' ? jbtn('retry', j, 'Retry') : '',
    i > 0 ? jbtn('up', j, '↑', 'Move up') : '', i >= 0 && i < lv.length - 1 ? jbtn('down', j, '↓', 'Move down') : '',
    j.status === 'done' && (!P || P.id !== j.pid) ? jbtn('open', j, 'Open project') : '',
    !live ? jbtn('remove', j, 'Remove') : ''
  ].join('');
  return `<li class="jrow ${j.status}"><div class="jt"><b title="${esc(jobTitle(j))}">${esc(jobTitle(j))}</b><span class="jst">${JST[j.status]}</span></div><div class="note">${esc(trunc(j.pname, 40))} · ${esc(engDesc(j.eng, j.modelUsed || j.model))}${j.deep ? ' · deep read' : ''}</div>${bar}<div class="note" data-jdyn="${esc(j.id)}"></div>${j.status === 'failed' && j.error ? `<div class="warn">${esc(j.error)}</div>` : ''}<div class="jacts">${acts}</div></li>`;
}
// re-render, then put focus back on the equivalent control
function keepFocus(fn) {
  const a = document.activeElement, d = a && a.dataset || {};
  const key = d.jact ? `[data-jact="${d.jact}"][data-jid="${d.jid}"]` : d.act ? `[data-act="${d.act}"]${d.sid ? `[data-sid="${d.sid}"]` : ''}${d.eng ? `[data-eng="${d.eng}"]` : ''}` : null;
  fn();
  if (key && a && !a.isConnected) { const n = document.querySelector(key); if (n) n.focus({ preventScroll: true }); }
}
let jobsUiQ = false, jobsUiBig = false, jobsSig = '';
function scheduleJobsUi(big) {
  jobsUiBig = jobsUiBig || !!big; if (jobsUiQ) return; jobsUiQ = true;
  const go = () => { if (!jobsUiQ) return; jobsUiQ = false; const b = jobsUiBig; jobsUiBig = false; renderJobsUi(); if (b && P) { renderHero(); if (ui.tab === 'sources' || ui.tab === 'scores') keepFocus(renderTab); if (!mapReady()) keepFocus(drawMap); } };
  requestAnimationFrame(go); setTimeout(go, 250);   // rAF pauses in background tabs
}
function renderJobsUi() {
  const live = JQ.jobs.filter(jobLive), running = JQ.jobs.filter(j => j.status === 'running');
  const badge = $('#jobsBadge'); badge.hidden = !live.length; badge.textContent = String(live.length); badge.classList.toggle('idle', !running.length);
  $('#bJobs').setAttribute('aria-label', live.length ? `Jobs: ${running.length} running, ${live.length - running.length} waiting` : 'Jobs');
  const open = !$('#jobsPanel').hidden;
  const show = !!live.length && !open;
  $('#job').hidden = !show; document.body.classList.toggle('has-pill', show);
  if (show) {
    const cur = running[0] || live[0];
    $('#jobL').textContent = running.length ? jobTitle(cur, true) + (running.length > 1 ? ` and ${running.length - 1} more` : '') : JQ.paused ? 'Queue paused' : `${live.length} job${live.length === 1 ? '' : 's'} waiting`;
    $('#jobStop').hidden = !running.length; $('#jobStop').dataset.jid = running.length ? cur.id : '';
    $('#jobPb').hidden = !running.length;
  }
  if (open) {
    const lv = JQ.jobs.filter(x => x.status === 'queued' || x.status === 'waiting');
    const html = JQ.jobs.length ? JQ.jobs.map(j => jobRow(j, lv)).join('') : '<li class="jempty">Nothing queued. Analyses you start join this queue, run one after another, and keep going in the background while you work.</li>';
    if (html !== jobsSig) { jobsSig = html; keepFocus(() => { $('#jpList').innerHTML = html; }); }
    $('#jpPause').textContent = JQ.paused ? 'Resume queue' : 'Pause queue'; $('#jpPause').setAttribute('aria-pressed', String(JQ.paused));
    $('#jpConc').value = String(JQ.conc); $('#jpClear').disabled = !JQ.jobs.some(j => !jobLive(j));
    $('#jpNote').textContent = 'The queue runs in the Canon Beat Mapper program: it keeps going when you close or reload this page, and resumes from the last finished step if the program restarts.';
  }
  updJobDyn();
}
function updJobDyn() {
  for (const n of $$('[data-jdyn]')) { const j = jobById(n.dataset.jdyn); if (j) n.textContent = jobDyn(j); }
  for (const n of $$('[data-jl]')) { const t = storyJobText(n.dataset.jl); n.textContent = t; n.hidden = !t; n.classList.toggle('bad', /^Last .* failed/.test(t)); }
  if (!$('#job').hidden) {
    const live = JQ.jobs.filter(jobLive), running = live.filter(j => j.status === 'running'), cur = running[0];
    const more = live.length - running.length;
    $('#jobS').textContent = [cur ? [cur.step, cur.sub].filter(Boolean).join(' · ') : (live[0] ? jobDyn(live[0]) : ''), more ? `${more} more queued` : ''].filter(Boolean).join(' · ');
  }
}
setInterval(() => { if (JQ.jobs.some(j => j.status === 'running' || j.status === 'waiting')) updJobDyn(); }, 1000);
function openJobs(on) {
  const p = $('#jobsPanel'); if (p.hidden === !on) return;
  p.hidden = !on; $('#bJobs').setAttribute('aria-expanded', String(on)); jobsSig = '';
  renderJobsUi(); (on ? $('#jpClose') : $('#bJobs')).focus();
}

/* ---------- tooltip ---------- */
function tipFor(k) {
  const [t, a, b] = k.split('|'); const o = orig();
  if (t === 'c') { const i = o.an.events.findIndex(e => e.id === a); const e = o.an.events[i]; return `<b>${i + 1}. ${esc(e.title)}</b><span class="m">${WLBL[e.weight] || esc(e.weight)} · ${esc(e.fn)} · ${Math.round(e.pos)}%</span><br>${esc(trunc(e.summary, 160))}`; }
  const f = P.stories[a]; const e = f.an.events.find(x => x.id === b); const bt = f.al && !f.al.stale ? f.al.beats[e.id] : null;
  const oe = bt && bt.o ? o.an.events.find(x => x.id === bt.o) : null;
  return `<b>${esc(e.title)}</b><span class="m">${esc(trunc(f.title, 40))} · ${Math.round(e.pos)}%</span><br>${oe ? `${REL[bt.rel].verb} canon ${canonNum(oe.id)}: ${esc(oe.title)}` : bt ? 'New in fic' : 'Not compared yet'}${bt && bt.note ? `<br><span class="m">${esc(trunc(bt.note, 140))}</span>` : ''}`;
}
