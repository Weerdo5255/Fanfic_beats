import { loadLlm } from './load.mjs';
const L = loadLlm();
// '. ' starting exactly at index size (end) -> part of size+1
const size = 10; const t = 'abcdefghij. klmnopqrstuvwxyz';
console.log(L.splitText(t, size).map(p => JSON.stringify(p)));
const t2 = 'abcdefghij\nklmnopqrstuvwxyz';
console.log(L.splitText(t2, size).map(p => JSON.stringify(p)));
console.log(L.S([1, null, 'a'], 10), L.S(true, 10), L.S({}, 20), L.S(1.0, 5), L.weightOf(undefined), L.weightOf('Not major'));
