// The constants that exist both in Python and in the page (design 2.2, D25), evaluated from index.html (read-only),
// for constants/shared.json. Line numbers are those of fix3 at the freeze commit 3e0c07b (spec/freeze/src/index.html,
// the default; CBM_INDEX overrides it).
// Usage: node shared.mjs > shared.json
//
// Shape: FNS, REL, RELW, WEIGHTW, WLBL, CST, EFFORTS, ENG as in the page; ZMIN, ZMAX, ZSTOPS;
//   overallWeights: the coefficients of scoreFic's overall score, by score name ('invention' weighs 1 - invention);
//   howHtml: the text howHtml() returns, and the numbers it states (beat values, major/detail words, percentages);
//   maxlength: the maxlength attribute of each text field of the static markup, by element id.
import fs from 'node:fs';
const src = fs.readFileSync(process.env.CBM_INDEX || new URL('../freeze/src/index.html', import.meta.url).pathname, 'utf8').split('\n');
const check = (n, start) => { if (!src[n - 1].startsWith(start)) throw new Error(`index.html line ${n} moved: ${src[n - 1].slice(0, 60)}`); };
check(477, 'const FNS'); check(478, 'const REL'); check(484, '};'); check(793, 'const ZMIN'); check(1202, 'const ENG = {'); check(1207, '};');
check(1791, 'const RELW'); check(1792, 'const WEIGHTW'); check(1793, 'const WLBL'); check(1824, '  const overall = ');
check(2210, 'function howHtml()'); check(2237, 'const CST'); check(2977, 'const EFFORTS');
const L = (a, b) => src.slice(a - 1, b).join('\n');
const howEnd = src.findIndex((l, i) => i >= 2210 && l === '}') + 1;
const code = [L(477, 484), L(793, 793), L(1202, 1207), L(1791, 1793), L(2237, 2237), L(2977, 2977), L(2210, howEnd)].join('\n');
const C = new Function(`${code}\nreturn { FNS, REL, RELW, WEIGHTW, WLBL, CST, EFFORTS, ENG, ZMIN, ZMAX, ZSTOPS, how: howHtml() };`)();

const overallWeights = {};
const formula = /const overall = (.+);$/.exec(src[1823])[1];
for (const m of formula.matchAll(/(\.?\d+(?:\.\d+)?) \* (\(1 - )?(\w+)\)?/g)) overallWeights[m[3]] = Number(m[1]);
const how = C.how;
const beats = /scores 1 if a fic keeps it, ([\d.]+) if altered, ([\d.]+) if inverted, 0 if dropped; major beats count (\w+) and small details (\w+)/.exec(how);
const pcts = /= (\d+)% beats kept \+ (\d+)% order \+ (\d+)% motivations \+ (\d+)% characters \+ (\d+)% \(1 − invented\)/.exec(how);
if (!beats || !pcts) throw new Error('howHtml text changed');
const maxlength = {};
for (const l of src.slice(0, 456)) for (const m of l.matchAll(/<(?:input|textarea)[^>]*\bid="([^"]+)"[^>]*\bmaxlength="(\d+)"|<(?:input|textarea)[^>]*\bmaxlength="(\d+)"[^>]*\bid="([^"]+)"/g)) maxlength[m[1] || m[4]] = Number(m[2] || m[3]);
const { how: _, ...rest } = C;
console.log(JSON.stringify({ ...rest, overallWeights,
  howHtml: { text: how, same: 1, altered: Number(beats[1]), inverted: Number(beats[2]), major: beats[3], detail: beats[4],
    percent: { retention: +pcts[1], order: +pcts[2], motives: +pcts[3], chars: +pcts[4], invention: +pcts[5] } },
  maxlength }, null, 1));
