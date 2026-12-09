// Records what the detail strip and the five tabs render today, for every scenario in scenarios.js.
// Usage: TZ=UTC LANG=en_US.UTF-8 node golden.mjs   -> writes golden-tabs.json next to this script.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { loadTabs } from './load.mjs';
import { TAB_SCENARIOS } from './scenarios.js';
const here = path.dirname(fileURLToPath(import.meta.url));
const out = { locale: Intl.DateTimeFormat().resolvedOptions().locale, tz: Intl.DateTimeFormat().resolvedOptions().timeZone, node: process.version, scenarios: [] };
for (const sc of TAB_SCENARIOS) {
  const T = loadTabs(sc.opts || {});
  const p = T.makeSample();
  if (sc.mutate) new Function('p', 'Q', sc.mutate)(p, T.Q);
  T.setP(p); T.computeAll();
  const fics = p.ficIds.map(id => p.stories[id]).filter(Boolean);
  const r = { name: sc.name, opts: sc.opts || {}, mutate: sc.mutate || '', project: JSON.parse(JSON.stringify(p)), jobs: JSON.parse(JSON.stringify(T.Q.jobs)),
    scores: Object.fromEntries(Object.entries(T.getSC()).map(([k, s]) => [k, s ? { ...s, div: s.div ? s.div.id : null } : null])),
    verdicts: Object.fromEntries(fics.map(f => [f.id, T.verdictFor(f, T.getSC()[f.id])])),
    engine: { defEng: T.defEng(), defModel: T.defModel(T.defEng()), states: Object.fromEntries(['claude', 'api', 'ollama', 'quick'].map(e => [e, T.engState(e)])) },
    storyJobText: Object.fromEntries(Object.keys(p.stories).map(id => [id, T.storyJobText(id)])),
    engineLabel: Object.fromEntries(Object.values(p.stories).map(s => [s.id, T.engineLabel(s)])),
    tabs: {}, characters: {}, detail: [], pickDefault: {} };
  T.ui.fic = (fics[0] || {}).id || null;           // render() sets this before rendering (1815)
  for (const t of ['scores', 'matrix', 'analysis', 'sources']) r.tabs[t] = T[{ scores: 'tabScores', matrix: 'tabMatrix', analysis: 'tabAnalysis', sources: 'tabSources' }[t]]();
  for (const fid of [null, ...fics.map(f => f.id)]) { T.ui.fic = fid; r.characters[String(fid)] = T.tabChars(); }
  T.ui.fic = (fics[0] || {}).id || null;
  T.ui.tab = 'matrix'; T.renderTab(); r.renderTab = { body: T.el('#tabBody').innerHTML === r.tabs.matrix, labelledby: T.el('#tabBody').attrs['aria-labelledby'], selected: T.tabsEls.map(x => x.attrs['aria-selected']) };
  T.ui.tab = 'bogus'; T.renderTab(); r.renderTabUnknown = { sameAsScores: T.el('#tabBody').innerHTML === r.tabs.scores, labelledby: T.el('#tabBody').attrs['aria-labelledby'], selected: T.tabsEls.map(x => x.attrs['aria-selected']) };
  for (const z of [0.5, 1, 1.5, 2, 4]) { T.ui.zoom = z; r.pickDefault[z] = T.pickDefault(); }
  T.ui.zoom = 1;
  const sels = [null];
  const o = p.stories[p.originalId];
  if (o && o.an) for (const e of o.an.events) sels.push({ t: 'c', id: e.id });
  for (const f of fics) if (f.an) for (const e of f.an.events) sels.push({ t: 'f', fid: f.id, id: e.id });
  sels.push({ t: 'c', id: 'nope' }, { t: 'f', fid: 'nope', id: 'e1' });
  for (const s of sels) {
    T.ui.sel = s ? { ...s } : null; T.el('#detail').innerHTML = ''; T.el('#detail').hidden = false;
    T.renderDetail();
    r.detail.push({ sel: s, selAfter: T.ui.sel, hidden: T.el('#detail').hidden, html: T.el('#detail').innerHTML });
  }
  out.scenarios.push(r);
}
const dest = path.join(process.env.OUT_DIR || here, 'golden-tabs.json');
fs.writeFileSync(dest, JSON.stringify(out, null, 1));
console.log('scenarios', out.scenarios.length, 'locale', out.locale, out.tz, 'bytes', fs.statSync(dest).size);
