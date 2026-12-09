// Loads the map-rendering section of index.html (read-only) into a sandbox so mapSVG and friends can be called
// from node with an injected text-width function. Line numbers are those of fix3 at the freeze commit 3e0c07b
// (spec/freeze/src/index.html, the default; opts.index or CBM_INDEX override it). Usage:
//   import { loadMap } from './load.mjs';
//   const M = loadMap({ measure: (font, s) => width });   // font is e.g. '600 13px Overpass, Arial, sans-serif'
//   const p = M.makeSample(); M.setP(p); M.computeAll(); M.ui.zoom = 1; M.ui.fic = 'fa'; M.ui.sel = null;
//   const { svg, W, H, heads, geo, hidden, thr } = M.mapSVG(true, 1280);
import fs from 'node:fs';
const L = (src, a, b) => src.slice(a - 1, b).join('\n');           // 1-based inclusive line range
export function loadMap(opts = {}) {
  const src = fs.readFileSync(opts.index || process.env.CBM_INDEX || new URL('../freeze/src/index.html', import.meta.url).pathname, 'utf8').split('\n');
  const check = (n, start) => { if (!src[n - 1].startsWith(start)) throw new Error(`index.html line ${n} moved: ${src[n - 1].slice(0, 60)}`); };
  check(461, 'const $ ='); check(508, 'function makeSample()'); check(793, 'const ZMIN'); check(798, 'const orig'); check(1791, 'const RELW'); check(1839, 'function render()'); check(2148, 'function validSel(s)');
  const body = [
    L(src, 461, 506),                     // helpers, REL, relChip, mctx/tw/fitText, CH/EV/DT/byPos/AL
    L(src, 508, 786),                     // makeSample
    'let P = null;',
    L(src, 793, 793),                     // ZMIN, ZMAX, ZSTOPS
    "const ui = { tab: 'scores', sel: null, fic: null, undo: [], dlg: null, edit: null, zoom: 1, mapGeo: null, run: null };",
    L(src, 798, 800),                     // orig, fics, visFics
    L(src, 1790, 1836),                   // scoring: RELW, WEIGHTW, WLBL, SC, scoreFic, computeAll, canonNum, verdictFor
    L(src, 1838, 2152),                   // rendering: render .. validSel
  ].join('\n');
  const names = ['makeSample', 'ui', 'computeAll', 'scoreFic', 'canonNum', 'verdictFor', 'finding', 'mapSVG', 'spread', 'ficShown', 'rad', 'tierOf', 'thrOf', 'LVL', 'PAL_EXP', 'SEGS', 'segBar', 'legendSvg', 'selTier', 'pickDefault', 'validSel', 'tw', 'fitText', 'esc', 'trunc', 'pct', 'clamp', 'REL', 'orig', 'fics', 'visFics', 'ZMIN', 'ZMAX', 'ZSTOPS'];
  const measure = opts.measure || ((font, s) => { throw new Error('no measure function given'); });
  const document = { createElement: () => ({ getContext: () => { const c = { font: '', measureText: s => ({ width: measure(c.font, s) }) }; return c; } }) };
  const lsGet = () => null, lsSet = () => {};
  const f = new Function('document', 'window', 'localStorage', '__lsGet', '__lsSet',
    `${body}\nreturn { ${names.join(', ')}, setP: v => { P = v; }, getP: () => P, getSC: () => SC };`);
  return f(document, {}, { getItem: () => null, setItem: () => {} }, lsGet, lsSet);
}
// A measure function that replays widths recorded in Chrome (golden-chrome.json: scenario.tw = [[size, weight, text, width], ...]).
export const fontArgs = font => { const m = /^(?:(\d+) )?(\d+(?:\.\d+)?)px /.exec(font); return [Number(m[2]), Number(m[1] || 400)]; };
export function replayMeasure(log) {
  const m = new Map(log.map(([size, wt, s, w]) => [size + '|' + wt + '|' + s, w]));
  return (font, s) => { const [size, wt] = fontArgs(font); const k = size + '|' + wt + '|' + s; if (!m.has(k)) throw new Error('width not recorded: ' + JSON.stringify([size, wt, s])); return m.get(k); };
}
// A deterministic stand-in for property tests (same formula must be used on the Python side):
// width = sum over UTF-16 code units u of ((u % 7) + 4) * size / 10 * weight / 600, summed left to right in doubles.
export function fakeMeasure(font, s) {
  const [size, wt] = fontArgs(font);
  let w = 0; for (let i = 0; i < s.length; i++) w += ((s.charCodeAt(i) % 7) + 4) * size / 10 * wt / 600;
  return w;
}
