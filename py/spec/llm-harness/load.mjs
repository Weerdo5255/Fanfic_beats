// Loads the LLM-pipeline section of index.html (read-only) into a sandbox so its functions can be called from node.
// The default file is fix3 at the freeze commit 3e0c07b with P15 and P18 applied (spec/freeze/patched/index.p15-p18.html,
// design 11.3 gate choice b); opts.index or CBM_INDEX override it. The section is found by its first and last lines, so
// the same loader reads fix3 itself (lines 1202-1630) and the patched copy (lines 1202-1636).
// Usage: import { loadLlm } from './load.mjs'; const L = loadLlm({ numCtx: 16384 });
import fs from 'node:fs';
export function loadLlm(opts = {}) {
  const file = opts.index || process.env.CBM_INDEX || new URL('../freeze/patched/index.p15-p18.html', import.meta.url).pathname;
  const src = fs.readFileSync(file, 'utf8').split('\n');
  const check = (n, start) => { if (!src[n - 1].startsWith(start)) throw new Error(`index.html line ${n} moved: ${src[n - 1].slice(0, 60)}`); };
  check(461, 'const $ ='); check(477, 'const FNS'); check(1202, 'const ENG = {');
  const end = src.findIndex((l, i) => i > 1202 && l.startsWith('/* ================= quick offline engine')) - 1;   // 1-based: cleanAl's '}'
  if (end < 1202 || src[end - 1] !== '}' || src[end] !== '') throw new Error('end of cleanAl not found');
  const helpers = src.slice(460, 477).join('\n');      // lines 461-477
  const body = src.slice(1201, end).join('\n');        // lines 1202 to the end of cleanAl
  const names = ['ENG','isSrvEng','SRV','engState','engUsable','engDefOK','defEng','defModel','srvDefModel','engDesc','sameModel','AI_MAX','AI_PART','engLimits','SCH','TRANSIENT','parseLoose','serverLLM','llmJSON','extractPrompt','S','A','weightOf','cleanAn','splitText','llmExtract','evListLine','listing','REL_RULES','alignPrompt','llmAlign','cleanAl','hashStr','trunc','clamp','FNS'];
  if (/^function charsPerToken\(/m.test(body)) names.push('charsPerToken');     // P15 (patched copy)
  const f = new Function('window', 'location', 'fetch', 'localStorage', 'document', 'setAiState',
    `let AI = null, aiState = 'off';\n${helpers}\n${body}\nsetAiState(v => { aiState = v.aiState; AI = v.AI; });\nreturn { ${names.join(', ')} };`);
  const L = f({}, { protocol: 'http:' }, opts.fetch || (() => Promise.reject(new Error('no fetch'))), { getItem: () => null, setItem: () => {} }, {}, setter => { L_set = setter; });
  var L_set;
  if (opts.numCtx) { L.SRV.on = true; L.SRV.cfg = { app: 'canon-beat-mapper', anthropic: { keySet: true, ready: true, model: 'claude-opus-5-5' }, ollama: { numCtx: opts.numCtx, model: 'm', ready: true } }; }
  return L;
}
