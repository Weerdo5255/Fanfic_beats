// Writes the three core example fixtures from index.html (read-only, see load.mjs): makeSample(),
// serialize(makeSample()) and scoreFic(original, fic) for each fanfic of the example (div replaced by its event id),
// each as JSON.stringify(v, null, 1).
// Usage: node core.mjs   (OUT_DIR sets the output folder; default: next to this script)
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { loadCore } from './load.mjs';
const out = process.env.OUT_DIR || path.dirname(fileURLToPath(import.meta.url));
const write = (name, v) => fs.writeFileSync(path.join(out, name), JSON.stringify(v, null, 1));
const X = loadCore();
const p = X.makeSample();
write('core_example_makeSample.json', p);
write('core_example_serialized.json', X.serialize(X.makeSample()));
X.setP(p);
const o = p.stories[p.originalId];
write('core_example_scores.json', Object.fromEntries(p.ficIds.map(id => {
  const s = X.scoreFic(o, p.stories[id]);
  return [id, { ...s, div: s.div ? s.div.id : null }];
})));
console.log('wrote 3 files to', out);
