/* Canon Beat Mapper page: shared state and helpers (loaded first; the five page scripts share their top-level names).
   The page shows what the Canon Beat Mapper program sends and sends one request per user action (app/net.js). */

/* ================= helpers ================= */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const pct = v => Math.round((v || 0) * 100) + '%';
const wordCount = t => (String(t || '').match(/\S+/g) || []).length;
const fmtWhen = iso => { try { return iso ? new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : ''; } catch (e) { return ''; } };
const trunc = (s, n) => { s = String(s ?? ''); return s.length > n ? s.slice(0, n - 1).trimEnd() + '…' : s; };
const lsGet = k => { try { return localStorage.getItem(k); } catch (e) { return null; } };
const lsSet = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { } };
const lsDel = k => { try { localStorage.removeItem(k); } catch (e) { } };
const withTimeout = (p, ms) => Promise.race([Promise.resolve(p).catch(() => null), new Promise(r => setTimeout(() => r(null), ms))]);
const FNS = ['setup', 'backstory', 'inciting incident', 'rising action', 'turning point', 'midpoint', 'crisis', 'climax', 'falling action', 'resolution', 'subplot'];
const REL = {
  same: { label: 'Same beat', verb: 'Keeps', c: 'same' },
  altered: { label: 'Altered', verb: 'Alters', c: 'alt' },
  inverted: { label: 'Inverted', verb: 'Inverts', c: 'inv' },
  new: { label: 'New in fic', verb: 'Adds', c: 'ink' },
  omitted: { label: 'Dropped', verb: 'Drops', c: 'om' }
};
const relChip = r => `<span class="rel ${r}" style="--c:var(--${REL[r].c})"><i></i>${REL[r].label}</span>`;
const mctx = document.createElement('canvas').getContext('2d');
const tw = (s, size = 13, wt = 600) => { mctx.font = `${wt} ${size}px Overpass, Arial, sans-serif`; return mctx.measureText(s).width; };
const fitText = (s, max, size = 13, wt = 600) => {
  s = String(s || ''); if (tw(s, size, wt) <= max) return s;
  let lo = 0, hi = s.length;
  while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (tw(s.slice(0, mid) + '…', size, wt) <= max) lo = mid; else hi = mid - 1; }
  return lo > 1 ? s.slice(0, lo).trimEnd() + '…' : '';
};
const WLBL = { major: 'major beat', minor: 'minor beat', detail: 'small detail' };
const CST = { faithful: ['same', 'Faithful'], changed: ['alt', 'Changed'], absent: ['om', 'Absent'], new: ['ink', 'New'] };
const TAB_NAMES = ['scores', 'matrix', 'characters', 'analysis', 'sources'];

/* ================= state ================= */
// one random id per page load, sent with every request (getRandomValues works on plain http hosts too)
const CLIENT = [...crypto.getRandomValues(new Uint8Array(16))].map(b => b.toString(16).padStart(2, '0')).join('');
let P = null;                // the open project as the program sent it (ProjectView); P.sample is true for the example
let projList = [];           // [{id, name, updated, nf}], newest first
let SC = {}, VD = {};        // P.scores and P.verdicts
let JQ = { paused: false, conc: 1, jobs: [], now: 0, seq: -1 };   // the last job list, progress merged in
let undoAvail = false;       // this page can undo a change of the open project
let seenRev = 0;             // the highest rev the event stream announced for the open project
let exAlias = null;          // the project this page's edits made from the example, while the example is what it opened
const myJobs = new Set();    // ids of jobs this page queued (their end is announced even in another project)
const unclaimedEnds = new Map();   // job id -> jobEnded event of a job not known as this page's (yet: the answer that queued it may come later)
const heldEnds = new Set();  // ids in unclaimedEnds of open-project jobs that ended while a request of this page was under way
let pendingSel = { clear: false };   // what project events asked of the selection, applied with the next view
let clockOffset = 0;         // the program's clock minus this one
const srvNow = () => Date.now() + clockOffset;
const ZMIN = 0.5, ZMAX = 12, ZSTOPS = [0.5, 1, 1.5, 2, 3, 4, 6, 8, 12];
const ui = { tab: 'scores', sel: null, fic: null, dlg: null, edit: null, zoom: clamp(Number(lsGet('cbm:zoom')) || 1, ZMIN, ZMAX), mapGeo: null, run: null };
const orig = () => P && P.stories[P.originalId];
const fics = () => P ? P.ficIds.map(id => P.stories[id]).filter(Boolean) : [];
const visFics = () => fics().filter(f => !(P.hidden || []).includes(f.id));
const canonNum = id => { const o = orig(); const i = o && o.an ? o.an.events.findIndex(e => e.id === id) : -1; return i + 1; };

/* ================= analysis engines ================= */
// api / ollama: run by the program, which keeps keys in .env. quick: no model. claude: only a label for stories analysed on claude.ai.
const ENG = {
  claude: { name: 'Claude on claude.ai', short: 'Claude' },
  api: { name: 'Claude API', short: 'Claude API' },
  ollama: { name: 'Ollama (local model)', short: 'Ollama' },
  quick: { name: 'Quick offline (approximate)', short: 'Quick' }
};
const isSrvEng = e => e === 'api' || e === 'ollama';
// on: the event stream is connected; cfg: the program's config payload; models: per engine [{id, name, params?, size?}]
const SRV = { on: false, cfg: null, models: {}, at: 0 };
const engState = e => SRV.cfg ? (SRV.cfg.engines[e] || { ok: false }) : { ok: false, why: 'checking…' };
// an engine can be queued when it can work now, or (Ollama) once it is started
const engUsable = e => e === 'ollama' ? SRV.on : engState(e).ok;
const defEng = () => SRV.cfg ? SRV.cfg.defaults.eng : 'quick';
const defModel = e => SRV.cfg && isSrvEng(e) ? (SRV.cfg.prefs.models[e] || '') : '';
const srvDefModel = e => SRV.cfg ? ((e === 'api' ? (SRV.cfg.anthropic || {}).model : e === 'ollama' ? (SRV.cfg.ollama || {}).model : '') || '') : '';
const engDesc = (e, m) => (ENG[e] || ENG.quick).short + (isSrvEng(e) ? ' · ' + (m || srvDefModel(e) || 'default model') : '');
const sameModel = (a, b) => !!a && !!b && (a === b || a.replace(/:latest$/, '') === b.replace(/:latest$/, ''));

/* ================= the job list (kept by the program) ================= */
const UNFIN = new Set(['queued', 'running', 'waiting']);
const jobLive = j => UNFIN.has(j.status);
const jobById = id => JQ.jobs.find(j => j.id === id);
const jobCmp = (a, b) => (a.ord - b.ord) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
// a running job first: an analysis can run while a comparison of the same text queued before it waits
const pendingJob = (pid, sid) => JQ.jobs.find(j => j.pid === pid && j.sid === sid && j.status === 'running') || JQ.jobs.find(j => j.pid === pid && j.sid === sid && jobLive(j)) || null;
// the latest failure on a text since it was analysed, unless a later job of the same kind (or a later comparison, for an analysis that failed while comparing) succeeded
function lastFailed(pid, sid, since) {
  let r = null;
  for (const j of JQ.jobs) if (j.pid === pid && j.sid === sid && j.status === 'failed' && (!since || String(j.finished) > since)
    && !JQ.jobs.some(k => k.pid === pid && k.sid === sid && k.status === 'done' && String(k.finished) > String(j.finished) && (k.kind === j.kind || (k.kind === 'compare' && j.phase === 'align')))) r = j;
  return r;
}
// the job this one waits for (the program works it out)
const blockedBy = j => j.blockedBy ? jobById(j.blockedBy) : null;
const JST = { queued: 'Queued', running: 'Running', waiting: 'Retrying soon', done: 'Done', failed: 'Failed', cancelled: 'Stopped' };
const jobTitle = (j, ing) => `${j.kind === 'analyse' ? (ing ? 'Analysing' : 'Analyse') : (ing ? 'Comparing' : 'Compare')} “${trunc(j.stitle, 44)}”`;
function dur(ms) { const s = Math.max(0, Math.round(ms / 1000)); return s < 60 ? `${s} s` : s < 3600 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${Math.floor(s / 3600)} h ${Math.floor(s % 3600 / 60)} min`; }
const elapsed = j => j.started ? dur((j.finished ? Date.parse(j.finished) : srvNow()) - Date.parse(j.started)) : '';
