import fs from 'node:fs';
import q from './load_pairs.mjs';
const G = JSON.parse(fs.readFileSync(process.argv[2] || 'golden_seed1.json', 'utf8'));
G.alignCases.forEach(c => q.quickAlign(JSON.parse(JSON.stringify(c.oa)), JSON.parse(JSON.stringify(c.fa))));
fs.writeFileSync('pairs_js.json', JSON.stringify(q.pairsLog));
console.log(q.pairsLog.length, q.pairsLog.reduce((a, p) => a + p.length, 0));
