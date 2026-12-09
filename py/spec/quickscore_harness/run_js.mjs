import fs from 'node:fs';
import q from './load.mjs';
const [, , inFile, outFile] = process.argv;
const { texts } = JSON.parse(fs.readFileSync(inFile, 'utf8'));
const snap = x => JSON.parse(JSON.stringify(x));
let seed = 12345; const rnd = () => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; };
const sample = q.makeSample();
const allTexts = [...texts, sample.stories.o1.text, sample.stories.fa.text, sample.stories.fb.text, sample.stories.fc.text];
const extracts = allTexts.map(t => q.quickExtract(t));
const alignCases = [];
const usable = extracts.map((a, i) => i).filter(i => extracts[i].events.length);
for (let k = 0; k + 1 < usable.length; k++) alignCases.push({ oa: snap(extracts[usable[k]]), fa: snap(extracts[usable[k + 1]]) });
for (let k = 1; k < usable.length; k += 3) alignCases.push({ oa: snap(extracts[usable[0]]), fa: snap(extracts[usable[k]]) });
for (const id of ['fa', 'fb', 'fc']) alignCases.push({ oa: snap(sample.stories.o1.an), fa: snap(sample.stories[id].an) });
const n0 = allTexts.length;
for (const id of ['fa', 'fb', 'fc']) alignCases.push({ oa: snap(extracts[n0 - 4]), fa: snap(extracts[n0 - (id === 'fa' ? 3 : id === 'fb' ? 2 : 1)]) });
// LLM-shaped original against quick fic and vice versa
alignCases.push({ oa: snap(sample.stories.o1.an), fa: snap(extracts[n0 - 3]) });
alignCases.push({ oa: snap(extracts[n0 - 4]), fa: snap(sample.stories.fb.an) });
const aligns = alignCases.map(c => q.quickAlign(snap(c.oa), snap(c.fa)));
// scoring cases
const scoreCases = [];
alignCases.forEach((c, i) => {
  const al = snap(aligns[i]);
  scoreCases.push({ o: { an: c.oa }, f: { an: c.fa, al } });
  // a mutated copy: user edits, odd but valid data
  const m = snap(al); const fa = snap(c.fa); const oa = snap(c.oa);
  const oids = oa.events.map(e => e.id);
  for (const e of fa.events) {
    const r = rnd();
    if (r < .25) m.beats[e.id] = { o: oids[Math.floor(rnd() * oids.length)] || null, rel: ['same', 'altered', 'inverted'][Math.floor(rnd() * 3)], sim: .6, note: '' };
    else if (r < .3) m.beats[e.id] = { o: 'gone', rel: 'same', sim: .6, note: '' };
    else if (r < .35) delete m.beats[e.id];
    else if (r < .4) m.beats[e.id] = { o: null, rel: 'new', sim: 0, note: '' };
    if (rnd() < .2) e.pos = Math.round(rnd() * 100);
  }
  for (const e of oa.events) { const r = rnd(); if (r < .15) e.weight = 'major'; else if (r < .2) e.weight = 'detail'; else if (r < .22) e.weight = 'weird'; }
  for (const c2 of oa.chars) { const r = rnd(); if (r < .3) c2.role = ['protagonist', 'Antagonist', 'love interest', 'mentor', '', undefined][Math.floor(rnd() * 6)]; }
  if (rnd() < .1) m.stale = true;
  scoreCases.push({ o: { an: snap(oa) }, f: { an: fa, al: snap(m) } });
});
for (const id of ['fa', 'fb', 'fc']) scoreCases.push({ o: snap(sample.stories.o1), f: snap(sample.stories[id]) });
scoreCases.push({ o: null, f: snap(sample.stories.fa) });
const scores = scoreCases.map(c => {
  const s = q.scoreFic(c.o, c.f);
  q.setP({ originalId: 'o', ficIds: ['f'], stories: { o: { ...(c.o || {}), id: 'o' }, f: { ...c.f, id: 'f' } } });
  return s ? { ...s, div: s.div ? s.div.id : null, divNum: s.div ? q.canonNum(s.div.id) : null, verdict: q.verdictFor(c.f, s) } : { none: true, verdict: q.verdictFor(c.f, s) };
});
fs.writeFileSync(outFile, JSON.stringify({ texts: allTexts, extracts, alignCases, aligns, scoreCases, scores }));
console.log('texts', allTexts.length, 'aligns', aligns.length, 'scores', scores.length);
