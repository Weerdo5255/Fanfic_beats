// Loads the quick engine + scoring code from index.html (read-only) into a sandbox and exports it.
import fs from 'node:fs';
// fix3 at the freeze commit 3e0c07b (spec/freeze/src); CBM_INDEX overrides it
const src = fs.readFileSync(process.env.CBM_INDEX || new URL('../freeze/src/index.html', import.meta.url).pathname, 'utf8').split('\n');
const check = (n, start) => { if (!src[n - 1].startsWith(start)) throw new Error(`index.html line ${n} moved: ${src[n - 1].slice(0, 60)}`); };
check(465, 'const clamp'); check(470, 'const trunc'); check(475, 'const withTimeout'); check(495, '/* ================= example project'); check(508, 'function makeSample()');
check(1632, '/* ================= quick offline engine'); check(1838, '/* ================= rendering');
const L = (a, b) => src.slice(a - 1, b).join('\n');
const code = [
  L(465, 465), L(470, 470), L(475, 484),       // clamp, trunc, sp, FNS, REL
  L(495, 507), L(508, 786),                      // sample helpers + makeSample
  'let __PAIRS = []; let P = null; const orig = () => P && P.stories[P.originalId]; const fics = () => P ? P.ficIds.map(id => P.stories[id]).filter(Boolean) : [];',
  L(1632, 1836).replace('pairs.sort((a, b) => b.comb - a.comb);', 'pairs.sort((a, b) => b.comb - a.comb); __PAIRS.push(pairs.map(p => [p.i, p.j, p.sim, p.comb]));'),
  'return { pairsLog: __PAIRS, setP: p => { P = p; }, getSC: () => SC, clamp, trunc, makeSample, STOPW, stem, SYNG, SYN, CUEW, TRAITW, CAPSTOP, TITLEW, sentencesOf, findNames, quickExtract, quickAlign, RELW, WEIGHTW, WLBL, scoreFic, computeAll, canonNum, verdictFor };'
].join('\n');
export default new Function(code)();
