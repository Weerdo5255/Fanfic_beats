// Loads the example project and the scoring code of index.html (read-only) into a sandbox:
// makeSample, serialize (with storyBody) and scoreFic. Line numbers are those of fix3 at the freeze commit 3e0c07b
// (spec/freeze/src/index.html, the default; CBM_INDEX or the index argument override it).
//   import { loadCore } from './load.mjs'; const X = loadCore(); X.setP(p); X.scoreFic(o, f);
import fs from 'node:fs';
const L = (src, a, b) => src.slice(a - 1, b).join('\n');           // 1-based inclusive line range
export function loadCore(index) {
  const src = fs.readFileSync(index || process.env.CBM_INDEX || new URL('../freeze/src/index.html', import.meta.url).pathname, 'utf8').split('\n');
  const check = (n, start) => { if (!src[n - 1].startsWith(start)) throw new Error(`index.html line ${n} moved: ${src[n - 1].slice(0, 60)}`); };
  check(465, 'const clamp'); check(470, 'const trunc'); check(476, 'const sp ='); check(477, 'const FNS'); check(478, 'const REL');
  check(495, '/* ================= example project'); check(508, 'function makeSample()'); check(798, 'const orig');
  check(810, 'function storyBody'); check(1790, '/* ================= scoring'); check(1838, '/* ================= rendering');
  const body = [
    L(src, 465, 465), L(src, 470, 470), L(src, 476, 484),   // clamp, trunc, sp, FNS, REL
    L(src, 495, 507), L(src, 508, 786),                     // sample helpers, makeSample
    'let P = null;',
    L(src, 798, 800),                                       // orig, fics, visFics
    L(src, 810, 817),                                       // storyBody, serialize
    L(src, 1790, 1836),                                     // scoring
  ].join('\n');
  return new Function(`${body}\nreturn { makeSample, serialize, scoreFic, setP: v => { P = v; } };`)();
}
