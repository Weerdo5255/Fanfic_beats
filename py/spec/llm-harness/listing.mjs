// Golden outputs of evListLine, listing and extractPrompt (index.html, read-only, see load.mjs) over the example
// project's analyses, for llm/listing.json. None of the three depends on a review fix.
// Usage: node listing.mjs > listing.json
//
// Shape:
//   evListLine:    [{story, i, ep, compact, out}]            story: a story id of the example, or 'edge' (edgeAn)
//   listing:       [{story, ep, cp, compact, from, to, out}] to: null when the JS call left it out (default: all events)
//   extractPrompt: [{title, text, part, deep, out}]          part: null or {i, n, a, b, per}
//   edgeAn:        the analysis used for story 'edge'
import { loadLlm } from './load.mjs';
import { loadCore } from '../core-harness/load.mjs';

const L = loadLlm();
const p = loadCore().makeSample();
const out = { evListLine: [], listing: [], extractPrompt: [] };

// an analysis with the cases the example lacks: no outcome, no drivers, a driver whose character is unknown
// ('undefined <why>' in the JS), aliases, empty traits and motives, half positions
const o1 = p.stories.o1.an;
const ev = (i, over) => ({ ...o1.events[i], ...over });
out.edgeAn = {
  ...o1,
  chars: [{ ...o1.chars[0], aliases: ['Romeo Montague', 'the boy'] }, { ...o1.chars[1], traits: [], motives: [] }],
  events: [
    ev(0, { pos: 2.5, outcome: '', drivers: [] }),
    ev(1, { pos: 12.5, outcome: 'He leaves.', drivers: [] }),
    ev(2, { pos: 0.49999999999999994, outcome: '', drivers: [{ c: o1.chars[0].id, why: 'wants peace' }] }),
    ev(3, { pos: 99.5, drivers: [{ c: 'nobody', why: 'unknown' }, { c: o1.chars[1].id, why: 'loves him' }] }),
  ],
};
const stories = [['o1', o1, 'O', 'OC'], ...p.ficIds.map(id => [id, p.stories[id].an, 'F', 'FC']), ['edge', out.edgeAn, 'O', 'OC']];

for (const [story, an, ep] of stories)
  for (const compact of [false, true])
    an.events.forEach((e, i) => out.evListLine.push({ story, i, ep, compact, out: L.evListLine(an, e, i, ep, compact) }));

for (const [story, an, ep, cp] of stories) {
  const n = an.events.length;
  for (const compact of [false, true])
    for (const [from, to] of [[undefined, undefined], [0, n], [2, 5], [n - 1, undefined], [0, 0], [3, 3]])
      out.listing.push({ story, ep, cp, compact, from: from ?? 0, to: to ?? null, out: from === undefined ? L.listing(an, ep, cp, compact) : to === undefined ? L.listing(an, ep, cp, compact, from) : L.listing(an, ep, cp, compact, from, to) });
}

const parts = [null, { i: 0, n: 2, a: 0, b: 50, per: 18 }, { i: 1, n: 3, a: 33.333, b: 66.5, per: 12 }, { i: 2, n: 3, a: 66.66666666666667, b: 100, per: 6 }, { i: 3, n: 8, a: 37.5, b: 49.5, per: 6 }];
for (const id of ['o1', 'fa']) {
  const s = p.stories[id];
  for (const part of parts)
    for (const deep of [false, true])
      out.extractPrompt.push({ title: s.title, text: s.text, part, deep, out: L.extractPrompt(s.title, s.text, part, deep) });
}
console.log(JSON.stringify(out, null, 1));
