// 1. Re-runs every scenario of golden-chrome.json in node with the widths Chrome recorded and checks the output is
//    byte-identical (proves the sandbox runs the real code faithfully).
// 2. Writes golden-map.json: per scenario the input project (after the scenario's mutation), ui state, the
//    Chrome output (expected), the recorded tw() calls, and the output with the deterministic fakeMeasure.
// Usage: node replay.mjs
import fs from 'node:fs';
import { createRequire } from 'node:module';
import { loadMap, replayMeasure, fakeMeasure } from './load.mjs';
const here = new URL('.', import.meta.url).pathname;
const G = JSON.parse(fs.readFileSync(here + 'golden-chrome.json', 'utf8'));
const SCN = createRequire(import.meta.url)('./scenarios.js');
const pick = r => ({ svg: r.svg, heads: r.heads, W: r.W, H: r.H, hidden: r.hidden, thr: r.thr, geo: r.geo });
let bad = 0; const outS = [];
for (const sc of SCN) {
  const g = G.scenarios.find(x => x.name === sc.name);
  const run = measure => {
    const M = loadMap({ measure });
    const p = M.makeSample(); if (sc.mutate) new Function('p', sc.mutate)(p);
    const p0 = JSON.parse(JSON.stringify(p));
    M.setP(p); M.computeAll(); M.ui.zoom = sc.zoom; M.ui.fic = sc.fic; M.ui.sel = null;
    if (sc.display) M.ui.sel = sc.sel === 'auto' ? M.pickDefault() : sc.sel;
    const r = sc.display ? M.mapSVG(false, sc.availW) : M.mapSVG(true, 1280);
    return { p0, r, sel: M.ui.sel, finding: M.finding() };
  };
  const a = run(replayMeasure(g.tw));
  const same = JSON.stringify(pick(a.r)) === JSON.stringify(pick(g));
  if (!same) { bad++; console.log('MISMATCH', sc.name); } else console.log('ok', sc.name);
  const b = run(fakeMeasure);
  outS.push({ name: sc.name, display: !!sc.display, availW: sc.display ? sc.availW : 1280, zoom: sc.zoom, fic: sc.fic, sel: a.sel, project: a.p0, finding: a.finding, expected: pick(g), tw: g.tw, expectedFake: pick(b.r) });
}
fs.writeFileSync((process.env.OUT_DIR ? process.env.OUT_DIR + '/' : here) + 'golden-map.json', JSON.stringify({ note: 'expected = Chrome (Overpass loaded) output; tw = [size, weight, text, width] Chrome measured; expectedFake = same scenario with fakeMeasure from load.mjs', ua: G.ua, scenarios: outS }));
console.log('wrote golden-map.json');
process.exit(bad ? 1 : 0);
