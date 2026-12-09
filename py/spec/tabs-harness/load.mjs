// Loads the detail-strip and tab rendering code of index.html (read-only) into a sandbox with stubbed DOM, storage,
// engine and queue state, so renderDetail / tabScores / tabMatrix / tabChars / tabAnalysis / tabSources can be run
// from node. Line numbers are those of fix3 at the freeze commit 3e0c07b (spec/freeze/src/index.html, the default;
// opts.index or CBM_INDEX override it). Usage:
//   import { loadTabs } from './load.mjs';
//   const T = loadTabs({ ls: { 'cbm:engine': 'api' } });
//   const p = T.makeSample(); T.setP(p); T.computeAll(); T.ui.fic = 'fa';
//   T.tabScores();  T.renderDetail(); T.el('#detail').innerHTML
import fs from 'node:fs';
const L = (src, a, b) => src.slice(a - 1, b).join('\n');           // 1-based inclusive line range
export function loadTabs(opts = {}) {
  const src = fs.readFileSync(opts.index || process.env.CBM_INDEX || new URL('../freeze/src/index.html', import.meta.url).pathname, 'utf8').split('\n');
  const check = (n, start) => { if (!src[n - 1].startsWith(start)) throw new Error(`index.html line ${n} moved: ${src[n - 1].slice(0, 60)}`); };
  check(461, 'const $ ='); check(508, 'function makeSample()'); check(798, 'const orig'); check(1202, 'const ENG = {');
  check(1790, '/* ================= scoring'); check(1868, 'const SEGS'); check(1911, 'const tierOf'); check(2137, '/* ---------- detail strip');
  check(2281, 'function tabSources()'); check(2336, 'const Q = {'); check(2665, 'const JST'); check(2677, 'function storyJobText(sid)');
  const body = [
    L(src, 461, 506),                     // helpers, REL, relChip, mctx/tw/fitText, CH/EV/DT/byPos/AL
    L(src, 508, 786),                     // makeSample
    'let P = null;',
    "let aiState = __opts.aiState || 'off';",
    "const ui = { tab: 'scores', sel: null, fic: null, undo: [], dlg: null, edit: null, zoom: 1, mapGeo: null, run: null };",
    L(src, 798, 800),                     // orig, fics, visFics
    L(src, 1202, 1243),                   // ENG, isSrvEng, SRV, srvFetch, probeServer (unused), engState, engUsable, engDefOK, defEng, defModel, srvDefModel, engDesc
    'if (__opts.srv) Object.assign(SRV, __opts.srv);',
    L(src, 1790, 1836),                   // scoring
    L(src, 1868, 1869),                   // SEGS, segBar
    L(src, 1911, 1912),                   // tierOf, thrOf
    L(src, 2137, 2298),                   // THIS AREA
    L(src, 2336, 2351),                   // Q, jobLive, pendingJob, lastFailed
    L(src, 2665, 2683),                   // JST, jobTitle, dur, elapsed, jobDyn, storyJobText
  ].join('\n');
  const els = {};
  const el = s => els[s] || (els[s] = { innerHTML: '', hidden: false, attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } });
  const tabs = ['scores', 'matrix', 'characters', 'analysis', 'sources'].map(t => ({ dataset: { tab: t }, attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } }));
  const $ = s => el(s), $$ = s => s === '#tabs .tab' ? tabs : [];
  const document = { createElement: () => ({ getContext: () => ({ font: '', measureText: s => ({ width: String(s).length * 7 }) }) }) };
  const ls = opts.ls || {};
  const localStorage = { getItem: k => (k in ls ? ls[k] : null), setItem: (k, v) => { ls[k] = String(v); } };
  const names = ['makeSample', 'ui', 'computeAll', 'scoreFic', 'canonNum', 'verdictFor', 'pickDefault', 'validSel', 'charName', 'driversHtml', 'charsHtml',
    'renderDetail', 'renderTab', 'meter', 'tabScores', 'howHtml', 'tabMatrix', 'traitTags', 'CST', 'statusChip', 'tabChars', 'themeTags', 'tabAnalysis',
    'engineLabel', 'tabSources', 'Q', 'SRV', 'ENG', 'defEng', 'defModel', 'engState', 'storyJobText', 'pendingJob', 'lastFailed', 'REL', 'WLBL', 'esc', 'pct', 'trunc'];
  const f = new Function('document', 'window', 'localStorage', 'location', 'fetch', '$$$', '$$$$', '__opts',
    `const __$ = $$$, __$$ = $$$$;\n${body.replace(/^const \$ = .*$/m, () => 'const $ = __$;').replace(/^const \$\$ = .*$/m, () => 'const $$ = __$$;')}\nreturn { ${names.join(', ')}, setP: v => { P = v; }, getP: () => P, getSC: () => SC, setAi: v => { aiState = v; } };`);
  const T = f(document, {}, localStorage, { protocol: 'file:' }, () => { throw new Error('no fetch'); }, $, $$, opts);
  T.el = el; T.tabsEls = tabs; T.ls = ls;
  return T;
}
