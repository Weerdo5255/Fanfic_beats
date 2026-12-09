// Loads the export builders of index.html (read-only) into a sandbox so buildCsv / buildMd / buildHtml / exportSvg /
// serialize can be run from node. Text widths come from an injected measure function (default: fakeMeasure of the map
// harness, deterministic). Date is replaced so buildMd's date and nowIso() are fixed. Line numbers are those of fix3 at the
// freeze commit 3e0c07b; the default file is fix3 + P23 (spec/freeze/patched/index.p23.html, same line numbers, design 11.3
// gate choice b); opts.index or CBM_INDEX override it.
//   import { loadExports } from './load.mjs';
//   const X = loadExports({ dateText: '12/8/2026', iso: '2026-12-08T12:00:00.000Z' });
//   const p = X.makeSample(); X.setP(p); X.computeAll(); X.ui.zoom = 1; X.ui.fic = 'fa';
//   X.buildCsv(); X.buildMd(); X.buildHtml(); X.exportSvg(); X.baseName();
import fs from 'node:fs';
import { fakeMeasure } from '../map-harness/load.mjs';
const L = (src, a, b) => src.slice(a - 1, b).join('\n');           // 1-based inclusive line range
export function loadExports(opts = {}) {
  const src = fs.readFileSync(opts.index || process.env.CBM_INDEX || new URL('../freeze/patched/index.p23.html', import.meta.url).pathname, 'utf8').split('\n');
  const check = (n, start) => { if (!src[n - 1].startsWith(start)) throw new Error(`index.html line ${n} moved: ${src[n - 1].slice(0, 60)}`); };
  check(461, 'const $ ='); check(508, 'function makeSample()'); check(793, 'const ZMIN'); check(798, 'const orig'); check(810, 'function storyBody');
  check(1790, '/* ================= scoring'); check(1838, '/* ================= rendering'); check(2148, 'function validSel(s)');
  check(2237, 'const CST'); check(3127, '/* ================= exports'); check(3233, 'async function doExport(kind)');
  const body = [
    L(src, 461, 506),                     // helpers, REL, relChip, mctx/tw/fitText, CH/EV/DT/byPos/AL
    L(src, 508, 786),                     // makeSample
    'let P = null; let DL = null;',
    L(src, 793, 793),                     // ZMIN, ZMAX, ZSTOPS
    "const ui = { tab: 'scores', sel: null, fic: null, undo: [], dlg: null, edit: null, zoom: 1, mapGeo: null, run: null };",
    L(src, 798, 800),                     // orig, fics, visFics
    L(src, 810, 817),                     // storyBody, serialize
    L(src, 1790, 1836),                   // scoring
    L(src, 1838, 2152),                   // rendering (finding, mapSVG ...)
    L(src, 2237, 2237),                   // CST
    L(src, 3127, 3245),                   // exports
  ].join('\n');
  const names = ['makeSample', 'ui', 'computeAll', 'finding', 'verdictFor', 'canonNum', 'serialize', 'nowIso', 'slug', 'esc', 'pct',
    'baseName', 'MIME', 'exportSvg', 'csvCell', 'buildCsv', 'buildMd', 'buildHtml', 'CST', 'REL', 'orig', 'fics', 'visFics'];
  const measure = opts.measure || fakeMeasure;
  const document = { createElement: () => ({ getContext: () => { const c = { font: '', measureText: s => ({ width: measure(c.font, s) }) }; return c; } }) };
  const dateText = opts.dateText || '12/8/2026', iso = opts.iso || '2026-12-08T12:00:00.000Z';
  class FixedDate { toLocaleDateString() { return dateText; } toISOString() { return iso; } }
  const f = new Function('document', 'window', 'localStorage', 'Date',
    `${body}\nreturn { ${names.join(', ')}, setP: v => { P = v; }, getP: () => P, getSC: () => SC };`);
  return f(document, {}, { getItem: () => null, setItem: () => {} }, FixedDate);
}
