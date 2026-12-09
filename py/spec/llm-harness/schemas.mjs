import { loadLlm } from './load.mjs';
const L = loadLlm();
console.log(JSON.stringify(L.SCH, null, 1));
