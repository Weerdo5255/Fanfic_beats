# Spec: analysis engines and the LLM pipeline (index.html lines 1178-1603)

Area owner: "Analysis engines and LLM pipeline". Source of truth for this spec: `/home/user/fanfic_fix2/index.html`
lines 1178-1603 (the quick offline engine starts at line 1605 and is another area), plus the places outside that range
that call into it or that it calls (listed in section 1.2). `server.mjs` is described only where its `/api/llm` contract
shapes the pipeline (section 8); the server area spec owns `runAnthropic`/`runOllama` in detail.

All verbatim source excerpts in this file were copied mechanically from index.html (read-only) by
`/tmp/claude-0/s/774633803909/scratchpad/py/spec/llm-harness/build.py`, so they are exact.

Parity harness (node, does not modify the app): `/tmp/claude-0/s/774633803909/scratchpad/py/spec/llm-harness/`
- `load.mjs` loads lines 461-477 and 1180-1603 of index.html into a sandbox and returns the functions (`loadLlm({ numCtx, fetch })`).
- `golden.mjs` runs the real JS pipeline against `test/fake-llm.mjs` through a fake `/api/llm` NDJSON stream and writes
  `golden.json`: engLimits, splitText part sizes, all prompt variants, parseLoose cases, single-request and 3-part extraction
  (with the ctx call log), single and 5-window alignment (with the ctx call log and checkpoint keys), every request's prompt
  length/schema, and two hand-made edge cases for `cleanAn` / `cleanAl`. Python parity tests should reproduce these
  (compare parsed JSON, not text: JS writes `12`, Python `12.0`).
- `sch.json` is `JSON.stringify(SCH)`: the four JSON schemas exactly as sent.

---------------------------------------------------------------------------------------------------------------------

## 0. What the area does, in one paragraph

A story's text is turned into an analysis `an` (summary, logline, themes, characters, events/"beats") by one or more
LLM requests (`llmExtract`); a fanfic's `an` is compared with the original's `an` into an alignment `al` (beat matches,
omissions, character mapping, theme changes, divergence, verdict) by one or more LLM requests (`llmAlign`). Prompts ask
for JSON; replies are parsed leniently (`parseLoose`) and then normalised defensively (`cleanAn`, `cleanAl`), so any
reply, however malformed, becomes a valid `an`/`al` or a coded error. Long inputs are split (text parts for extraction,
fic-event windows for alignment) so each request fits the engine's context; finished pieces are checkpointed in the job
(`ctx.cp`) so a stopped, failed or reloaded job resumes where it stopped. Engines: `claude` (window.claude on claude.ai),
`api` (Claude API via the local server), `ollama` (via the local server), `quick` (no model; separate area).

## 1. Inventory and classification

### 1.1 Names in lines 1178-1603

| Name | Lines | Class | Role / notes |
|---|---|---|---|
| `ENG` | 1180-1185 | both | Engine ids and labels. Python is the source of truth for the ids it can run (`api`, `ollama`, `quick`); the page renders `name`/`short`. Keep the `claude` entry only as a label (old stories have `engine: 'claude'`), never runnable in Python. |
| `isSrvEng` | 1186 | both | `e in ('api','ollama')`: engines that take a model name. |
| `SRV` | 1187 | page | Page-side cache of the server's `/api/config` (`on`, `cfg`, `models{api,ollama}`, `at`). Python keeps the real state; the page keeps this cache for display. |
| `srvFetch` | 1188 | page | fetch wrapper: `cache:'no-store'`, header `x-cbm: 1`, `content-type: application/json` when there is a body. Keep for page->Python calls (the Python server should keep the `x-cbm` CSRF guard; server area). |
| `probeServer(deep)` | 1189-1200 | page | Polls `/api/config` (`?probe=1` when deep; timeouts 25 s / 8 s via `withTimeout`), checks `j.app === 'canon-beat-mapper'`, fills `SRV`. The `window.claude` / non-http guard (line 1190) is dropped: the page is always served by Python. |
| `engState(e)` | 1201-1214 | both | `{ok, why}` per engine. Python computes it (it owns probe results) and sends it; page shows `why`. Rules in 3.2. |
| `engUsable` | 1216 | both | Can a job be queued with this engine now (Ollama: whenever the server is up, so jobs wait for Ollama to start). Python validates enqueue with it; page disables options. |
| `engDefOK` | 1217 | both | Engine may be the default: usable now and, for Ollama, a model chosen (pref or server default). |
| `defEng()` | 1218 | both | Default engine: stored preference if `engDefOK`, else first of `['claude','api','ollama']` that is `engDefOK`, else `'quick'`. Python drops `'claude'` from the list. Where the preference lives is an open question (17). |
| `defModel(e)` | 1219 | page | Preferred model for `api`/`ollama` from localStorage `cbm:model:<e>` ('' = server default). Python never needs it if the page always sends `model` explicitly. |
| `srvDefModel(e)` | 1220 | both | Server default model: `ANTHROPIC_MODEL` (default `claude-opus-5-5`) / `OLLAMA_MODEL` (default ''). Python owns it; page shows "Default: X". |
| `engDesc(e, m)` | 1221 | both | Label `"<short> · <model or server default or 'default model'>"` for api/ollama, `"<short>"` otherwise. Page uses it in toasts and job rows; Python may use it in logs/CLI. Page is source of truth for wording. |
| `modelList(e)` | 1222-1230 | page | GET `/api/models?provider=anthropic|ollama` (12 s timeout), normalises to `{id,name,params,size}`, caches in `SRV.models[e]`. Python serves the endpoint (server area). |
| `sameModel(a,b)` | 1231 | both | Equal, or equal after stripping a trailing `:latest` from both. Both empty-guarded (`!!a && !!b`). |
| `AI_MAX`, `AI_PART` | 1234 | python | 140000 / 110000 characters. |
| `engLimits(eng)` | 1235-1243 | python | Per-request character limits (section 4). |
| `SCH` | 1246-1265 | python | JSON schemas `extract`, `consolidate`, `align`, `alignBeats` (section 5). |
| `TRANSIENT` | 1267 | python | `{'rate_limited','overloaded','timeout','unreachable','api_error'}` (section 6). |
| `parseLoose(t)` | 1268-1274 | python | Lenient JSON extraction from a reply (section 7). |
| `serverLLM(prompt, ctx, schema)` | 1276-1315 | python | Page's NDJSON client for `/api/llm`. In Python the HTTP hop disappears: becomes a direct provider call with the same ctx side effects and error behaviour (section 8). |
| `llmJSON(prompt, ctx, schema)` | 1316-1330 | python | One logical request: cancellation check, engine dispatch, parse, one re-ask on `invalid_json` (section 9). The `claude` branch (1320-1323) is dropped. |
| `extractPrompt(title, text, part, deep)` | 1332-1360 | python | Extraction prompt (section 10.1). |
| `S(v, n)` | 1361 | python | String-normalise-and-truncate helper used by all cleaning. |
| `A(v)` | 1362 | python | `v` if it is an array, else `[]`. |
| `weightOf(w)` | 1363 | python | `'major'` if `/major/i` matches `String(w)`, else `'detail'` if `/detail/i`, else `'minor'`. |
| `cleanAn(raw, range)` | 1364-1386 | python | Reply -> `an` (section 10.2). |
| `splitText(t, size)` | 1387-1395 | python | Text -> parts at line/sentence breaks (section 10.3). |
| `llmExtract(story, ctx)` | 1398-1473 | python | Extraction driver: single request or parts + merge + consolidation, with checkpoints (section 10.4). |
| `evListLine(an, e, i, ep, compact)` | 1474-1476 | python | One event line of a listing (section 11.1). |
| `listing(an, ep, cp, compact, from, to)` | 1477-1482 | python | Characters + events listing used in comparison prompts (11.1). |
| `REL_RULES` | 1483-1488 | python | Relation rules text shared by both comparison prompt variants (11.2). |
| `alignPrompt(o, f, w)` | 1490-1523 | python | Comparison prompt, full or windowed or beats-only (11.2). |
| `llmAlign(o, f, ctx)` | 1526-1564 | python | Comparison driver: one request or fic-event windows, `ask` helper with re-ask, checkpoints (11.3). |
| `cleanAl(raw, oa, fa)` | 1565-1603 | python | Reply -> `al` (11.4). |

### 1.2 Names outside the range that this area depends on or that depend on it

| Name | Lines | Class | Why it matters here |
|---|---|---|---|
| `clamp(v,a,b)` | 465 | both | `max(a, min(b, v))`. |
| `trunc(s,n)` | 470 | both | `s = String(s ?? '')`; if `len > n`: `s.slice(0, n-1).trimEnd() + '…'` (U+2026, so result length <= n). Used by `S` and step texts. |
| `hashStr(s)` | 471 | python | FNV-1a 32-bit over UTF-16 code units, `(h>>>0).toString(36) + ':' + s.length`. Used for checkpoint keys (1407, 1552); the storage area also uses it. |
| `withTimeout(p, ms)` | 475 | page | Promise race; resolves `null` on timeout or rejection. Only the page's probes use it. |
| `FNS` | 477 | both | The 11 story functions; enum in `SCH.extract` and listed in the extraction prompt; the page's beat editor (2854) offers them. Python is source of truth; keep identical copies (test it). |
| `AI`, `aiState` | 791 | drop | claude.ai sampling handle (`window.claude.use('sample')`, set at 3360-3364) and its state `'checking'|'ready'|'off'`. Provided the `claude` engine. Replaced by: nothing (the Python version runs `api`/`ollama`/`quick`). |
| `errMsg(e, eng)` | 2276-2308 | (queue area) | User-facing text per error code; reproduced in section 6 because this area produces the codes. |
| `jobCtx(j, signal)` | 2398-2410 | (queue area) | Builds the `ctx` this area consumes (section 2). |
| `runJob` | 2411-2436 | (queue area) | Uses `TRANSIENT` for job-level retries (section 6). |
| `jobAnalyse` / `alignJob` | 2489-2535 / 2537-2551 | (queue area) | Call `llmExtract` (2499) and `llmAlign` (2545); store `an`/`al`. |
| `enqueue` checks | 2360-2366 | (queue area) | Rejects `claude` when `aiState !== 'ready'`, server engines when `!SRV.on`; `model` only for server engines; `deep` forced false for `quick`. |
| `fillEngSel`, `fillModelSel`, `engNoteText`, `engineLabel` | 2747-2775, 2250-2253 | page | Display of engines/models/labels (page needs, section 16). |

Counts for this area (1.1 plus the shared helpers classified in 1.2): python 22, page 6, both 12, drop 2.

## 2. The `ctx` object (interface between the queue and this area)

Built by `jobCtx` (2398-2410). Fields and what the pipeline expects of them:

| Member | Type | Called by | Effect in the JS queue (keep in Python) |
|---|---|---|---|
| `eng` | `'claude'|'api'|'ollama'` | everywhere | engine of the job (`quick` never reaches this area) |
| `model` | string, '' = server default | serverLLM | sent as `model` (`ctx.model || undefined`) |
| `deep` | bool | extractPrompt, checkpoint key, serverLLM | deep read: more/smaller beats, effort bumped one level on the Claude API (`bumpEffort`, server.mjs 146-150; `''` -> `'high'`), `modelTier:'complex'` on claude.ai |
| `signal` | AbortSignal | llmJSON, serverLLM | cancellation; any abort becomes `{code:'cancelled'}` |
| `cp` | object or null | llmExtract, llmAlign | the job's checkpoint (`j.cp`), may be REPLACED by the pipeline (`ctx.cp = {...}`); `save()` copies `ctx.cp` back to `j.cp` |
| `step(t)` | | drivers | `j.step = t; j.sub = ''; j.chars = 0` |
| `sub(t)` | | llmJSON, serverLLM, drivers | `j.sub = t` (secondary status line) |
| `prog(i, n)` | | drivers | `j.prog = {i, n}` (progress bar: i of n done) |
| `chars(c, phase)` | | serverLLM `progress` | `j.chars = c` (phase ignored); clears `j.sub` if it starts with `Waiting` |
| `started(m)` | | serverLLM `start` and `done` | `j.modelUsed = m` if non-empty string; clears a `Waiting…` sub |
| `usage(u)` | | serverLLM `done` | adds `u.input`/`u.output` (Number or 0) into `j.usage = {input, output}` (accumulates over every request of the job, including re-asks; a request that ends in an error adds nothing) |
| `save()` | async | drivers after each finished piece | `j.cp = ctx.cp; saveJob(j)` (persist the job with its checkpoint) and notify other tabs |

All `step/sub/prog/chars/started` calls also `touch(j,false)`: UI refresh and a throttled (1.2 s) persist. Python: the
job object is updated in memory, persisted per the queue spec, and pushed to pages (SSE/websocket/poll, per the
architecture). `save()` must persist synchronously-enough that a crash right after it resumes from the saved piece.

Python shape proposal: `class JobCtx: eng, model, deep, cancel_event, cp; step(), sub(), prog(), chars(), started(),
usage(), save()`. Cancellation must abort the in-flight provider HTTP request (the JS abort propagates to the server,
which aborts the SDK stream / Ollama fetch; for Ollama closing the connection is what stops generation).

## 3. Engines

Verbatim, index.html lines 1178-1231:

~~~~js
/* ================= analysis engines ================= */
// claude: Claude through claude.ai (artifact view). api / ollama: through the local server (server.mjs), which keeps keys in .env. quick: no model.
const ENG = {
  claude: { name: 'Claude on claude.ai', short: 'Claude' },
  api: { name: 'Claude API', short: 'Claude API' },
  ollama: { name: 'Ollama (local model)', short: 'Ollama' },
  quick: { name: 'Quick offline (approximate)', short: 'Quick' }
};
const isSrvEng = e => e === 'api' || e === 'ollama';
const SRV = { on: false, cfg: null, models: {}, at: 0 };
const srvFetch = (path, opt = {}) => fetch(path, { cache: 'no-store', ...opt, headers: { 'x-cbm': '1', ...(opt.body ? { 'content-type': 'application/json' } : {}), ...(opt.headers || {}) } });
async function probeServer(deep) {
  if (window.claude || !/^https?:$/.test(location.protocol)) return false;
  try {
    const r = await withTimeout(srvFetch('/api/config' + (deep ? '?probe=1' : '')), deep ? 25000 : 8000);
    if (!r) return SRV.on;
    const j = r.ok ? await r.json().catch(() => null) : null;
    if (!j || j.app !== 'canon-beat-mapper') { SRV.on = false; return false; }
    SRV.on = true; SRV.cfg = j; SRV.at = Date.now();
    if (j.ollama && Array.isArray(j.ollama.models) && j.ollama.models.length) SRV.models.ollama = j.ollama.models.map(m => typeof m === 'string' ? { id: m, name: m } : { id: String(m.id || m.name), name: String(m.name || m.id) });
    return true;
  } catch (e) { return SRV.on; }
}
function engState(e) {
  if (e === 'quick') return { ok: true };
  if (e === 'claude') return aiState === 'ready' ? { ok: true } : { ok: false, why: aiState === 'checking' ? 'checking…' : 'only on claude.ai' };
  if (!SRV.on || !SRV.cfg) return { ok: false, why: 'needs the local server' };
  if (e === 'api') {
    const a = SRV.cfg.anthropic || {};
    if (a.ready === true) return { ok: true };
    if (!a.keySet) return { ok: false, why: 'no API key' };
    if (a.ready === false) return { ok: false, why: 'key not working' };
    return { ok: true };
  }
  if (e === 'ollama') { const o = SRV.cfg.ollama || {}; return o.ready === false ? { ok: false, why: 'not reachable' } : { ok: true }; }
  return { ok: false };
}
// an engine can be queued when it can work now, or (Ollama) once it is started
const engUsable = e => e === 'ollama' ? SRV.on : engState(e).ok;
const engDefOK = e => engState(e).ok && (e !== 'ollama' || !!(defModel(e) || srvDefModel(e)));   // Ollama is a default only once a model is chosen
function defEng() { const p = lsGet('cbm:engine'); if (p && ENG[p] && engDefOK(p)) return p; return ['claude', 'api', 'ollama'].find(engDefOK) || 'quick'; }
const defModel = e => isSrvEng(e) ? (lsGet('cbm:model:' + e) || '') : '';
const srvDefModel = e => SRV.cfg ? ((e === 'api' ? (SRV.cfg.anthropic || {}).model : e === 'ollama' ? (SRV.cfg.ollama || {}).model : '') || '') : '';
const engDesc = (e, m) => (ENG[e] || ENG.quick).short + (isSrvEng(e) ? ' · ' + (m || srvDefModel(e) || 'default model') : '');
async function modelList(e) {
  if (!SRV.on || !isSrvEng(e)) return [];
  try {
    const r = await withTimeout(srvFetch('/api/models?provider=' + (e === 'api' ? 'anthropic' : 'ollama')), 12000);
    const j = r && r.ok ? await r.json().catch(() => null) : null;
    if (j && Array.isArray(j.models)) SRV.models[e] = j.models.map(m => typeof m === 'string' ? { id: m, name: m } : { id: String(m.id || m.name), name: String(m.name || m.id), params: m.params || '', size: m.size || 0 });
  } catch (e2) { }
  return SRV.models[e] || [];
}
const sameModel = (a, b) => !!a && !!b && (a === b || a.replace(/:latest$/, '') === b.replace(/:latest$/, ''));
~~~~

### 3.1 Labels (ENG)

`claude`: "Claude on claude.ai" / "Claude"; `api`: "Claude API" / "Claude API"; `ollama`: "Ollama (local model)" / "Ollama";
`quick`: "Quick offline (approximate)" / "Quick". `engDesc` falls back to `ENG.quick` for unknown ids.

### 3.2 engState rules (Python version)

- `quick` -> ok.
- `claude` -> JS: ok only when `aiState === 'ready'`, else why `'checking…'` / `'only on claude.ai'`. Python: always
  `{ok:false, why:'only on claude.ai'}` (or omit from the selectable list; open question 17).
- server engines with the server not on -> `'needs the local server'`. In Python the server is the program, so this case
  only exists page-side when the page lost its connection to Python.
- `api`: probe `ready === true` -> ok; else no key set (`!keySet`) -> `'no API key'`; else `ready === false` -> `'key not working'`;
  else (probe not finished, `ready === null`) -> ok. Note: with no key but an `ant auth login` profile, the state is
  `'no API key'` until a probe succeeds (`ready === true` is checked first).
- `ollama`: `ready === false` -> `'not reachable'`, else ok.
- `engUsable(ollama)` is true whenever the server is on, even if Ollama is not reachable: the job waits and retries
  (`unreachable` is transient).

### 3.3 Defaults

`defEng`: stored preference `cbm:engine` (set when the user analyses with an engine other than quick from the story
dialog, 2819, or ticks "remember" in Run options, 2930; `cbm:model:<eng>` stored at the same time) if valid and
`engDefOK`; else first `engDefOK` of `claude, api, ollama`; else `quick`. Ollama is a default only once a model is chosen
(`defModel('ollama') || srvDefModel('ollama')`). The stored story model is `j.modelUsed || j.model || srvDefModel(eng) || null`
(2503): the model actually reported by the provider wins.

## 4. Size limits (engLimits)

Verbatim, index.html lines 1233-1243:

~~~~js
// size limits, in characters, for one request. Ollama's depend on the context window (num_ctx) set for the server.
const AI_MAX = 140000, AI_PART = 110000;
function engLimits(eng) {
  if (eng === 'ollama') {
    const n = Number(SRV.cfg && SRV.cfg.ollama && SRV.cfg.ollama.numCtx) || 16384;
    const room = n - Math.min(8192, Math.floor(n * .4));     // tokens left after the reply
    const chars = Math.floor((room - 1500) * 3.2);            // ~3.2 characters per token, minus the instructions
    return { max: clamp(chars, 4000, AI_MAX), part: clamp(chars, 4000, AI_PART), align: clamp(Math.floor((room - 500) * 3.2), 6000, 600000) };
  }
  return { max: AI_MAX, part: AI_PART, align: 600000 };
}
~~~~

- Non-Ollama engines: `max = 140000` (whole text in one extraction request if `len(text.trim()) <= max`),
  `part = 110000` (part size when split), `align = 600000` (max comparison/consolidation prompt length).
- Ollama: `n = Number(cfg.ollama.numCtx) || 16384` (server setting `OLLAMA_NUM_CTX`, 256..10,000,000, default 16384);
  `room = n - min(8192, floor(n*0.4))`; `chars = floor((room-1500)*3.2)`;
  `max = clamp(chars, 4000, 140000)`, `part = clamp(chars, 4000, 110000)`, `align = clamp(floor((room-500)*3.2), 6000, 600000)`.
  Use `math.floor` (not `int()`): the inner value can be negative for small `n`.
- In JS the page reads `numCtx` from its cached `SRV.cfg` (runJob probes first if it has none, 2417). Python reads the
  current setting directly.
- Values (computed by the harness):

| numCtx | max | part | align |
|---|---|---|---|
| 256 / 1024 / 2048 | 4000 | 4000 | 6000 |
| 4096 | 4000 | 4000 | 6265 |
| 8192 | 10931 | 10931 | 14131 |
| 16384 (default) | 26659 | 26659 | 29859 |
| 32768 | 73843 | 73843 | 77043 |
| 65536 | 140000 | 110000 | 181900 |
| 131072 | 140000 | 110000 | 391616 |
| 1048576 | 140000 | 110000 | 600000 |

There is no token limit in the page; output tokens are capped server-side (`ANTHROPIC_MAX_TOKENS`, default 64000;
Ollama by `num_ctx`), and a cut-off reply is the `truncated` error.

## 5. JSON schemas (SCH)

Verbatim, index.html lines 1245-1265:

~~~~js
// JSON schemas: the Claude API and Ollama both constrain their replies to these
const SCH = (() => {
  const str = { type: 'string' }, num = { type: 'number' }, strs = { type: 'array', items: str }, nstr = { anyOf: [str, { type: 'null' }] };
  const obj = props => ({ type: 'object', properties: props, required: Object.keys(props), additionalProperties: false });
  const arr = items => ({ type: 'array', items });
  const beat = obj({ fic: str, canon: nstr, rel: { type: 'string', enum: ['same', 'altered', 'inverted', 'new'] }, sim: num, note: str });
  return {
    extract: obj({
      summary: str, logline: str, themes: strs,
      characters: arr(obj({ id: str, name: str, aliases: strs, role: str, traits: strs, motivations: strs, arc: str })),
      events: arr(obj({ id: str, pos: num, title: str, summary: str, weight: { type: 'string', enum: ['major', 'minor', 'detail'] }, function: { type: 'string', enum: FNS }, chars: strs, drivers: arr(obj({ c: str, why: str })), outcome: str }))
    }),
    consolidate: obj({ summary: str, logline: str, themes: strs, major: strs, characters: arr(obj({ id: str, traits: strs, motivations: strs, arc: str })) }),
    align: obj({
      charMap: arr(obj({ canon: str, fic: str })), beats: arr(beat), omitted: arr(obj({ canon: str, note: str })),
      characters: arr(obj({ canon: nstr, fic: nstr, status: { type: 'string', enum: ['faithful', 'changed', 'absent', 'new'] }, traitSim: num, motiveSim: num, keptTraits: strs, lostTraits: strs, newTraits: strs, note: str })),
      themes: obj({ shared: strs, dropped: strs, added: strs }), divergence: str, verdict: str
    }),
    alignBeats: obj({ beats: arr(beat) })
  };
})();
~~~~

Both providers constrain replies to these (Claude API: `output_config.format = {type:'json_schema', schema}`; Ollama:
`format: schema`, or `'json'` when no schema). Every object has `required` = all its keys and `additionalProperties:false`.
`nstr` = `{anyOf:[{type:'string'},{type:'null'}]}`. Exact JSON (from `sch.json`, key order as sent):

`SCH.extract`:
```json
{"type":"object","properties":{"summary":{"type":"string"},"logline":{"type":"string"},"themes":{"type":"array","items":{"type":"string"}},"characters":{"type":"array","items":{"type":"object","properties":{"id":{"type":"string"},"name":{"type":"string"},"aliases":{"type":"array","items":{"type":"string"}},"role":{"type":"string"},"traits":{"type":"array","items":{"type":"string"}},"motivations":{"type":"array","items":{"type":"string"}},"arc":{"type":"string"}},"required":["id","name","aliases","role","traits","motivations","arc"],"additionalProperties":false}},"events":{"type":"array","items":{"type":"object","properties":{"id":{"type":"string"},"pos":{"type":"number"},"title":{"type":"string"},"summary":{"type":"string"},"weight":{"type":"string","enum":["major","minor","detail"]},"function":{"type":"string","enum":["setup","backstory","inciting incident","rising action","turning point","midpoint","crisis","climax","falling action","resolution","subplot"]},"chars":{"type":"array","items":{"type":"string"}},"drivers":{"type":"array","items":{"type":"object","properties":{"c":{"type":"string"},"why":{"type":"string"}},"required":["c","why"],"additionalProperties":false}},"outcome":{"type":"string"}},"required":["id","pos","title","summary","weight","function","chars","drivers","outcome"],"additionalProperties":false}}},"required":["summary","logline","themes","characters","events"],"additionalProperties":false}
```
`SCH.consolidate`:
```json
{"type":"object","properties":{"summary":{"type":"string"},"logline":{"type":"string"},"themes":{"type":"array","items":{"type":"string"}},"major":{"type":"array","items":{"type":"string"}},"characters":{"type":"array","items":{"type":"object","properties":{"id":{"type":"string"},"traits":{"type":"array","items":{"type":"string"}},"motivations":{"type":"array","items":{"type":"string"}},"arc":{"type":"string"}},"required":["id","traits","motivations","arc"],"additionalProperties":false}}},"required":["summary","logline","themes","major","characters"],"additionalProperties":false}
```
`SCH.align`:
```json
{"type":"object","properties":{"charMap":{"type":"array","items":{"type":"object","properties":{"canon":{"type":"string"},"fic":{"type":"string"}},"required":["canon","fic"],"additionalProperties":false}},"beats":{"type":"array","items":{"type":"object","properties":{"fic":{"type":"string"},"canon":{"anyOf":[{"type":"string"},{"type":"null"}]},"rel":{"type":"string","enum":["same","altered","inverted","new"]},"sim":{"type":"number"},"note":{"type":"string"}},"required":["fic","canon","rel","sim","note"],"additionalProperties":false}},"omitted":{"type":"array","items":{"type":"object","properties":{"canon":{"type":"string"},"note":{"type":"string"}},"required":["canon","note"],"additionalProperties":false}},"characters":{"type":"array","items":{"type":"object","properties":{"canon":{"anyOf":[{"type":"string"},{"type":"null"}]},"fic":{"anyOf":[{"type":"string"},{"type":"null"}]},"status":{"type":"string","enum":["faithful","changed","absent","new"]},"traitSim":{"type":"number"},"motiveSim":{"type":"number"},"keptTraits":{"type":"array","items":{"type":"string"}},"lostTraits":{"type":"array","items":{"type":"string"}},"newTraits":{"type":"array","items":{"type":"string"}},"note":{"type":"string"}},"required":["canon","fic","status","traitSim","motiveSim","keptTraits","lostTraits","newTraits","note"],"additionalProperties":false}},"themes":{"type":"object","properties":{"shared":{"type":"array","items":{"type":"string"}},"dropped":{"type":"array","items":{"type":"string"}},"added":{"type":"array","items":{"type":"string"}}},"required":["shared","dropped","added"],"additionalProperties":false},"divergence":{"type":"string"},"verdict":{"type":"string"}},"required":["charMap","beats","omitted","characters","themes","divergence","verdict"],"additionalProperties":false}
```
`SCH.alignBeats`:
```json
{"type":"object","properties":{"beats":{"type":"array","items":{"type":"object","properties":{"fic":{"type":"string"},"canon":{"anyOf":[{"type":"string"},{"type":"null"}]},"rel":{"type":"string","enum":["same","altered","inverted","new"]},"sim":{"type":"number"},"note":{"type":"string"}},"required":["fic","canon","rel","sim","note"],"additionalProperties":false}}},"required":["beats"],"additionalProperties":false}
```

Invariants: `extract.events[].function` enum is `FNS` in that order; `weight` enum `major|minor|detail`; beat `rel` enum
`same|altered|inverted|new`; character `status` enum `faithful|changed|absent|new`. The schemas use the reply field
names (`function`, `motivations`, `keptTraits`...), which differ from the stored `an`/`al` names (`fn`, `motives`, `kept`...).
The claude.ai engine received no schema (only the prompt's JSON example).

## 6. Error codes

Errors are plain objects `{code, message?, status?}` thrown through the pipeline. Python: `class LlmError(Exception)`
with `code`, `message` (default ''), `status` (default 0).

`TRANSIENT` (1267) = `rate_limited, overloaded, timeout, unreachable, api_error`. Used:
1. by `llmExtract` consolidation (1458): a transient or `cancelled` error propagates; any OTHER error is swallowed and
   consolidation is skipped for good (`cp.syn = {}`);
2. by `runJob` (2424, queue area): a transient error on attempt <= 3 sets the job `waiting` with
   `retryAt = now + [30 s, 120 s, 300 s][attempts-1]`, except `api_error` with an HTTP `status` < 500 other than 408/409,
   which fails at once.

Codes this area raises itself:

| Code | Where | Message |
|---|---|---|
| `cancelled` | llmJSON 1319 (signal aborted before a request), serverLLM 1280/1306 (abort during fetch/stream) | none |
| `invalid_json` | parseLoose 1272-1273 (no `{...}` span, or JSON.parse failed); re-asked once by llmJSON | none |
| `empty` | llmExtract 1403 (single request, no events), 1422 (a part with >= 1500 non-blank chars gave no events twice), 1446 (no events after merging parts) | 1422 only: ``No beats came back for part ${i + 1} of ${n}.`` |
| `empty_completion` | llmAlign `ask` 1538 (two replies with no beat in the window, and the fic has events) | ``No beat matches came back${what}.`` with `what` = '' or `` for part ${k + 1} of ${wins.length}`` |
| `context_full` | serverLLM 1313 (the `done` line carries `warning`: Ollama prompt used >= 98% of num_ctx) | the server's warning text |
| `not_available` | llmJSON 1321 (claude engine without a ready `AI`) | none. Python: raise for any job/request with `eng == 'claude'` |
| `unreachable` | serverLLM: fetch failed (1280: 'The local server did not answer. Is it still running?'), stream broke (1307: 'The connection to the local server was lost.'), no `done` line (1309: 'The reply ended early.'), HTTP 404 | these three messages are about the page<->server hop and disappear in Python |
| `bad_request` / `api_error` | serverLLM 1283 for a non-200 `/api/llm` response without its own code (400 -> bad_request, 404 -> unreachable, else api_error) | page<->server hop only; disappears |

Codes passed through from the providers (server.mjs; Python providers must raise the same codes): `no_key`, `auth`,
`model_not_found` (also: Ollama with no model at all, server.mjs 872-874, 'Choose an Ollama model in Engine settings.'),
`rate_limited`, `overloaded`, `bad_request`, `timeout`, `unreachable`, `api_error` (+`status`), `refused`, `truncated`,
`cancelled`. claude.ai-only codes that Python never produces: `not_granted`, `sampling_disabled`, `session_expired`,
`prompt_too_large` (and claude.ai's own `invalid_json`/`empty_completion`/`refused`/`rate_limited`).

Job-level codes (queue area, listed for completeness): `gone`, `save_failed`, `notext`, `noorig`, `nofic`.

User-facing text, `errMsg` (2276-2308, queue area; `who` = 'Ollama' | 'The Claude API' | 'Claude'):

Verbatim, index.html lines 2276-2308:

~~~~js
function errMsg(e, eng) {
  const c = e && e.code;
  const who = eng === 'ollama' ? 'Ollama' : eng === 'api' ? 'The Claude API' : 'Claude';
  const m = {
    not_granted: 'Claude was not allowed for this page. Reload and allow it, or choose another engine.',
    not_available: 'Claude is not available in this view.',
    sampling_disabled: 'Claude is not available on this account.',
    rate_limited: `${who} is busy or a usage limit was reached.`,
    overloaded: `${who} is overloaded right now.`,
    prompt_too_large: 'That text is too long for one request. Try a shorter text or a summary.',
    invalid_json: `${who}'s reply could not be read as data, twice.`,
    refused: `${who} declined to analyse this text.`,
    session_expired: 'Sign in to Claude again, then retry.',
    empty_completion: `${who} returned nothing.`,
    empty: 'No beats were found in that text.',
    no_key: 'No Claude API key is set. Add one in Engines.',
    auth: 'The Claude API key was rejected. Check it in Engines.',
    context_full: 'The text did not fit in Ollama’s context, so Ollama cut part of it. Raise the context size (num_ctx) in Engines, or use a shorter text.',
    truncated: eng === 'ollama' ? 'The reply was cut off. Raise the context size (num_ctx) in Engines, or use a shorter text.' : 'The reply was cut off before it finished. Try a shorter text.',
    model_not_found: eng === 'ollama' ? 'That model is not installed in Ollama. Pull it with “ollama pull”, or pick another in Engines.' : 'That model is not available to this API key. Pick another in Engines.',
    unreachable: eng === 'ollama' ? 'Could not reach Ollama. Is it running?' : eng === 'api' ? 'Could not reach the Claude API or the local server.' : 'Could not reach Claude.',
    timeout: `${who} took too long to answer.`,
    bad_request: 'The request was rejected.',
    api_error: `${who} returned an error.`,
    gone: 'The project or text was removed.',
    save_failed: 'The result could not be saved.',
    notext: 'This text is empty.',
    noorig: 'The original has not been analysed yet.',
    nofic: 'This fanfic has not been analysed yet.'
  }[c];
  const extra = e && typeof e.message === 'string' && e.message && (!m || ['bad_request', 'api_error', 'unreachable', 'refused', 'model_not_found', 'save_failed', 'empty', 'empty_completion'].includes(c)) ? ' ' + trunc(e.message, 180) : '';
  return (m || `Analysis failed${c ? ` (${c})` : ''}.`) + extra;
}
~~~~

The `message` is appended (truncated to 180) for unknown codes and for `bad_request, api_error, unreachable, refused,
model_not_found, save_failed, empty, empty_completion`. E.g. a window that gave no matches twice on Ollama reads
"Ollama returned nothing. No beat matches came back for part 2 of 5."

## 7. parseLoose

Verbatim, index.html lines 1268-1274:

~~~~js
function parseLoose(t) {
  let s = String(t == null ? '' : t).replace(/<think>[\s\S]*?<\/think>/gi, '').trim();
  const fence = /```(?:json)?\s*([\s\S]*?)```/i.exec(s); if (fence) s = fence[1];
  const a = s.indexOf('{'), b = s.lastIndexOf('}');
  if (a < 0 || b <= a) throw { code: 'invalid_json' };
  try { return JSON.parse(s.slice(a, b + 1)); } catch (e) { throw { code: 'invalid_json' }; }
}
~~~~

Steps: `String(t ?? '')`; remove every `<think>…</think>` block (case-insensitive, non-greedy, across lines); trim; if a
fenced block ```` ```json … ``` ```` or ```` ``` … ``` ```` exists, keep only the inner text of the FIRST one; take from the
first `{` to the last `}`; if there is none (`a < 0 || b <= a`) or `JSON.parse` fails -> `invalid_json`. The result is
always an object (dict). Python: `re.sub(r'<think>[\s\S]*?</think>', '', s, flags=re.I)`,
`re.search(r'```(?:json)?\s*([\s\S]*?)```', s, re.I)`, `json.loads(..., parse_constant=<raise>)` (JS rejects
`NaN`/`Infinity`, Python accepts them by default). Strip with JS whitespace semantics (section 14).

## 8. serverLLM -> the Python provider call

Verbatim, index.html lines 1275-1315:

~~~~js
// one request through the local server, read as a stream of JSON lines
async function serverLLM(prompt, ctx, schema) {
  const provider = ctx.eng === 'api' ? 'anthropic' : 'ollama';
  let res;
  try { res = await srvFetch('/api/llm', { method: 'POST', body: JSON.stringify({ provider, model: ctx.model || undefined, prompt, schema, deep: !!ctx.deep }), signal: ctx.signal }); }
  catch (e) { if (ctx.signal && ctx.signal.aborted) throw { code: 'cancelled' }; throw { code: 'unreachable', message: 'The local server did not answer. Is it still running?' }; }
  if (!res.ok || !res.body) {
    const j = await res.json().catch(() => null); const er = j && (typeof j.error === 'object' ? j.error : j);
    throw { code: (er && er.code) || (res.status === 400 ? 'bad_request' : res.status === 404 ? 'unreachable' : 'api_error'), message: er && typeof er.message === 'string' ? er.message : (typeof (j && j.error) === 'string' ? j.error : ''), status: res.status };
  }
  const rd = res.body.getReader(), dec = new TextDecoder(); let buf = '', done = null;
  const who = provider === 'ollama' ? 'Ollama' : 'the Claude API';
  const line = ln => {
    let m; try { m = JSON.parse(ln); } catch (e) { return; }
    if (!m || typeof m !== 'object') return;
    if (m.type === 'queued') ctx.sub(m.ahead ? `Waiting for ${who}: ${m.ahead} request${m.ahead === 1 ? '' : 's'} ahead` : `Waiting for ${who}…`);
    else if (m.type === 'start') ctx.started(m.model);
    else if (m.type === 'progress') ctx.chars(Number(m.chars) || 0, m.phase);
    else if (m.type === 'retry') ctx.sub(`${m.message || 'Busy'}; trying again in ${Math.max(1, Math.round((m.waitMs || 0) / 1000))} s`);
    else if (m.type === 'done') done = m;
    else if (m.type === 'error') throw { code: m.code || 'api_error', message: m.message || '', status: Number(m.status) || 0 };
  };
  try {
    for (;;) {
      const { value, done: end } = await rd.read();
      if (end) break;
      buf += dec.decode(value, { stream: true });
      let i; while ((i = buf.indexOf('\n')) >= 0) { const ln = buf.slice(0, i).trim(); buf = buf.slice(i + 1); if (ln) line(ln); }
    }
    if (buf.trim()) line(buf.trim());
  } catch (e) {
    if (ctx.signal && ctx.signal.aborted) throw { code: 'cancelled' };
    throw e && e.code ? e : { code: 'unreachable', message: 'The connection to the local server was lost.' };
  }
  if (!done) throw { code: 'unreachable', message: 'The reply ended early.' };
  ctx.usage(done.usage);
  if (done.model) ctx.started(done.model);
  // Ollama filled its context, so it cut the start of the prompt: a map built from that would be missing part of the text
  if (done.warning) throw { code: 'context_full', message: String(done.warning) };
  return done.text;
}
~~~~

### 8.1 What the JS does (the contract to keep)

Request: `POST /api/llm` body `{provider: eng==='api' ? 'anthropic' : 'ollama', model: ctx.model || undefined, prompt,
schema, deep: !!ctx.deep}`. No `system` is ever sent by the page. The reply is NDJSON lines; each line handled as:

| Line `type` | Fields | Page effect |
|---|---|---|
| `queued` | `ahead` (>= 1) | `ctx.sub(ahead ? 'Waiting for ' + who + ': ' + ahead + ' request' + (ahead===1?'':'s') + ' ahead' : 'Waiting for ' + who + '…')`, `who` = 'Ollama' or 'the Claude API' |
| `start` | `provider`, `model` | `ctx.started(model)` |
| `progress` | `chars` (cumulative output chars), `phase` (`thinking`/`writing`) | `ctx.chars(Number(chars)||0, phase)` |
| `retry` | `attempt`, `waitMs`, `message` | ``ctx.sub(`${message || 'Busy'}; trying again in ${max(1, round(waitMs/1000))} s`)`` |
| `done` | `text`, `usage{input,output}`, `stopReason`, `model`, `warning?` | remembered; after the stream ends: `ctx.usage(usage)`; `ctx.started(model)` if set; if `warning` -> throw `context_full` with it; return `text` |
| `error` | `code`, `message`, `status?` | throw `{code: code || 'api_error', message: message || '', status: Number(status)||0}` |
| `ping` / unknown / non-JSON | | ignored |

### 8.2 Python replacement: `call_model(prompt, ctx, schema) -> str`

1. `provider = 'anthropic' if ctx.eng == 'api' else 'ollama'`; read current settings.
2. Ollama with neither `ctx.model` nor `OLLAMA_MODEL` -> `LlmError('model_not_found', 'Choose an Ollama model in Engine settings.')`.
3. Acquire the provider's FIFO semaphore (server.mjs 345-388; size `ANTHROPIC_CONCURRENCY` default 4,
   `OLLAMA_CONCURRENCY` default 1, read live from settings); while waiting, report `ahead` changes through `ctx.sub` with
   the `queued` wording above. Cancellation while waiting -> `cancelled`.
4. Run the provider (server.mjs `runAnthropic` 555-611, `runOllama` 686-788; server area spec) with callbacks:
   `start(model)` -> `ctx.started(model)`; output progress -> `ctx.chars(total_chars)` throttled like `openStream`
   (a progress event at most every 500 ms unless the phase changes, server.mjs 421-427); provider retry notices ->
   `ctx.sub` with the `retry` wording, ONLY before any output was received (server.mjs 436).
5. On success: `ctx.usage({input, output})`; `ctx.started(result.model)` if set; if `result.warning` -> raise
   `LlmError('context_full', warning)` (usage is still counted); return `result.text` (Ollama: `<think>` stripped, trimmed).
6. Any unexpected exception -> `api_error` with message `'Unexpected error: ' + str(e)` (server.mjs 884).
7. Release the semaphore in all cases.

## 9. llmJSON

Verbatim, index.html lines 1316-1330:

~~~~js
async function llmJSON(prompt, ctx, schema) {
  for (let attempt = 0; ; attempt++) {
    try {
      if (ctx.signal && ctx.signal.aborted) throw { code: 'cancelled' };
      if (ctx.eng === 'claude') {
        if (!AI || aiState !== 'ready') throw { code: 'not_available' };
        return await AI.json(prompt, { signal: ctx.signal, modelTier: ctx.deep ? 'complex' : 'default', cache: false });
      }
      return parseLoose(await serverLLM(prompt, ctx, schema));
    } catch (e) {
      if (e && e.code === 'invalid_json' && attempt === 0) { ctx.sub('The reply was not valid data; asking again…'); continue; }
      throw e;
    }
  }
}
~~~~

- Before each attempt: if cancelled -> `cancelled`.
- `claude` engine (dropped): `AI.json(prompt, {signal, modelTier: deep ? 'complex' : 'default', cache: false})` returned
  parsed JSON itself, no schema.
- Server engines: `parseLoose(call_model(prompt, ctx, schema))`.
- On `invalid_json` at the first attempt: `ctx.sub('The reply was not valid data; asking again…')` and send the SAME
  prompt again (same schema). A second `invalid_json` propagates. Every other error propagates at once (provider-level
  retries already happened inside the provider).
- Worst case per logical request: 2 provider calls. Within `llmExtract` parts and `llmAlign` windows, a logical request can
  itself be asked twice (empty results), so up to 4 provider calls per piece.

## 10. Extraction

### 10.1 extractPrompt (prompt text, verbatim JS template)

Verbatim, index.html lines 1332-1360:

~~~~js
function extractPrompt(title, text, part, deep) {
  const cap = deep ? 60 : 36;
  const span = part
    ? `This is PART ${part.i + 1} of ${part.n} of one long story. It covers roughly ${Math.round(part.a)}% to ${Math.round(part.b)}% of the whole text. Give each event's "pos" as its position in the WHOLE story (a number between ${Math.round(part.a)} and ${Math.round(part.b)}). List at most ${part.per} events for this part, and only characters who appear in it.`
    : deep ? `List between 12 and ${cap} events: roughly one per 200 words of story text, and 12 to 24 for a short summary.`
      : `List between 8 and ${cap} events: roughly one per 300 words of story text, and 8 to 16 for a short summary.`;
  return `You are a story analyst. Map the plot of the story below as structured data. Work from story function and meaning, not from wording. The text may be a complete story, an excerpt, or a plot summary.
${span}

Reply with only JSON in exactly this shape:
{"summary":"3-4 sentences","logline":"one sentence","themes":["up to 6 one- or two-word themes"],
"characters":[{"id":"c1","name":"the name most used","aliases":["other names or titles used for them"],"role":"protagonist|antagonist|deuteragonist|love interest|mentor|ally|foil|supporting|minor","traits":["3-6 short personality traits"],"motivations":["1-3 short phrases: what they want, and why if stated"],"arc":"one short sentence on how they change, or 'static'"}],
"events":[{"id":"e1","pos":12,"title":"3-6 word label","summary":"what happens, one sentence under 30 words","weight":"major|minor|detail","function":"setup|backstory|inciting incident|rising action|turning point|midpoint|crisis|climax|falling action|resolution|subplot","chars":["c1"],"drivers":[{"c":"c1","why":"the motivation behind their action here, under 12 words"}],"outcome":"what changes as a result, under 15 words"}]}

Rules:
- Events in the order the reader meets them. "pos" is 0-100: how far through the text the event is narrated.
- "major" marks a beat the plot could not lose without becoming a different story (usually 5-12 of them).
- "detail" marks a small moment a close reader would notice but a plot summary would skip: an errand, a gesture, a brief exchange, a clue. ${deep ? 'Include them: a deep read should catch the small beats too.' : 'Use it sparingly.'}
- Everything else is "minor".
- ${deep ? 'Keep distinct actions as separate beats' : 'Merge tiny actions into one beat'} and skip pure description.
- Up to 12 characters: everyone who drives or is changed by a beat. Refer to them by id in "chars" and "drivers".
- Use only what the text states or clearly implies.

TITLE: ${title}
STORY TEXT:
<<<
${text}
>>>`;
}
~~~~

Variables: `cap = deep ? 60 : 36`. `span` line is one of three:
- part (`part = {i, n, a, b, per}`): ``This is PART ${i+1} of ${n} of one long story. It covers roughly ${round(a)}% to ${round(b)}% of the whole text. Give each event's "pos" as its position in the WHOLE story (a number between ${round(a)} and ${round(b)}). List at most ${per} events for this part, and only characters who appear in it.``
- whole text, deep: ``List between 12 and ${cap} events: roughly one per 200 words of story text, and 12 to 24 for a short summary.``
- whole text, normal: ``List between 8 and ${cap} events: roughly one per 300 words of story text, and 8 to 16 for a short summary.``

Deep also changes the "detail" rule tail (`'Include them: a deep read should catch the small beats too.'` vs
`'Use it sparingly.'`) and the merge rule (`'Keep distinct actions as separate beats'` vs `'Merge tiny actions into one beat'`).
`round` = JS `Math.round` (section 14). Title and text are inserted raw (no escaping); the text is between `<<<` and `>>>`
lines. For parts the text inserted is the part (untrimmed); for one request it is `story.text.trim()`.

### 10.2 S, A, weightOf, cleanAn

Verbatim, index.html lines 1361-1386:

~~~~js
const S = (v, n) => trunc(typeof v === 'string' ? v.trim() : (v == null ? '' : String(v)), n);
const A = v => Array.isArray(v) ? v : [];
const weightOf = w => /major/i.test(String(w)) ? 'major' : /detail/i.test(String(w)) ? 'detail' : 'minor';
function cleanAn(raw, range) {
  const r = raw && typeof raw === 'object' && !Array.isArray(raw) ? raw : {};
  const chars = [], look = {};
  for (const c of A(r.characters).slice(0, 14)) {
    if (!c || typeof c !== 'object') continue;
    const name = S(c.name, 60); if (!name) continue;
    const id = 'c' + (chars.length + 1);
    const aliases = A(c.aliases).map(a => S(a, 50)).filter(Boolean).slice(0, 6);
    [S(c.id, 30), name, ...aliases].forEach(k => { if (k) { look[k] = look[k] || id; look[k.toLowerCase()] = look[k.toLowerCase()] || id; } });
    chars.push({ id, name, aliases, role: S(c.role, 30).toLowerCase() || 'supporting', traits: A(c.traits).map(a => S(a, 40).toLowerCase()).filter(Boolean).slice(0, 8), motives: A(c.motivations || c.motives).map(a => S(a, 140)).filter(Boolean).slice(0, 4), arc: S(c.arc, 220) });
  }
  const fc = x => { const k = S(x, 60); return look[k] || look[k.toLowerCase()] || null; };
  const lo = range ? range.a : 0, hi = range ? range.b : 100;
  const list = A(r.events), evs = [];
  list.forEach((e, i) => {
    if (!e || typeof e !== 'object') return;
    const title = S(e.title, 70) || S(e.summary, 40); if (!title) return;
    let pos = Number(e.pos); if (!isFinite(pos)) pos = lo + (hi - lo) * (i + .5) / list.length;
    evs.push({ id: '', pos: Math.round(clamp(pos, lo, hi) * 10) / 10, title, summary: S(e.summary, 280), weight: weightOf(e.weight), fn: S(e.function || e.fn, 30).toLowerCase() || 'rising action', chars: [...new Set(A(e.chars).map(fc).filter(Boolean))], drivers: A(e.drivers).map(d => d && typeof d === 'object' ? { c: fc(d.c), why: S(d.why, 140) } : null).filter(d => d && d.c && d.why), outcome: S(e.outcome, 170) });
  });
  evs.sort((a, b) => a.pos - b.pos); evs.forEach((e, i) => e.id = 'e' + (i + 1));
  return { summary: S(r.summary, 1200), logline: S(r.logline, 280), themes: A(r.themes).map(t => S(t, 30).toLowerCase()).filter(Boolean).slice(0, 8), chars, events: evs };
}
~~~~

`S(v, n)`: string -> JS-trimmed; null/undefined -> ''; anything else -> `String(v)` (JS conversion, section 14); then `trunc(…, n)`.

`cleanAn(raw, range)` -> `an` (range = `{a, b}` in percent for a part, else 0..100):
- `r` = raw if it is a plain object (not array), else `{}`.
- Characters: take the FIRST 14 entries of `A(r.characters)` (invalid entries count towards the 14), skip non-objects
  (arrays are objects: they pass the check and then fail on name) and entries whose `S(name,60)` is empty. New ids
  `c1, c2, …` in kept order. `aliases = A(aliases).map(S 50).filter(non-empty).slice(0,6)` (case kept);
  `role = S(role,30).lower() || 'supporting'`; `traits = A(traits).map(S 40 lower).filter.slice(0,8)`;
  `motives = A(c.motivations || c.motives).map(S 140).filter.slice(0,4)` (JS `||`: a truthy non-array `motivations`,
  e.g. a string, gives `[]` and does NOT fall back; an EMPTY ARRAY is truthy in JS and also does not fall back);
  `arc = S(arc,220)`.
- Lookup table `look`: for each kept character, keys `S(c.id,30)`, the name, each alias; each key also lower-cased;
  first character to claim a key keeps it. `fc(x) = look[S(x,60)] || look[S(x,60).lower()] || null`.
- Events: for each entry `e` at index `i` of `A(r.events)` (index counts skipped entries): skip non-objects; `title =
  S(e.title,70) || S(e.summary,40)`, skip if empty; `pos = Number(e.pos)`, if not finite `lo + (hi-lo)*(i+0.5)/len(list)`;
  stored `pos = round(clamp(pos, lo, hi)*10)/10` (JS round half up: 16.25 -> 16.3); `summary S 280`;
  `weight = weightOf(e.weight)`; `fn = S(e.function || e.fn, 30).lower() || 'rising action'` (not checked against FNS);
  `chars = unique(A(e.chars).map(fc).filter(truthy))` (first-occurrence order); `drivers = A(e.drivers)` -> for objects
  `{c: fc(d.c), why: S(d.why,140)}`, keep those with both truthy; `outcome S 170`.
- Sort events by `pos` (stable), then ids `e1..eN` in that order.
- `summary S 1200`, `logline S 280`, `themes = A(themes).map(S 30 lower).filter.slice(0,8)`.
- Edge cases verified by the harness (`golden.json` `cleanAnEdge`): `pos: null` -> `Number(null) = 0` -> clamped to `lo`
  (not the fallback); `pos: '55.55'` -> 55.55; `pos: 'x'` -> fallback; theme `7` -> `'7'`; ids `x` and alias `annie`
  resolve to the same character, deduplicated.

### 10.3 splitText

Verbatim, index.html lines 1387-1395:

~~~~js
function splitText(t, size) {
  const parts = []; let i = 0;
  while (i < t.length) {
    let end = Math.min(t.length, i + size);
    if (end < t.length) { const br = t.lastIndexOf('\n', end); if (br > i + size * .6) end = br; else { const dot = t.lastIndexOf('. ', end); if (dot > i + size * .6) end = dot + 1; } }
    parts.push(t.slice(i, end)); i = end;
  }
  return parts;
}
~~~~

Greedy: from `i`, `end = min(len, i+size)`; if not at the end of the text, cut at the last `'\n'` at or before `end`
if it lies after `i + 0.6*size` (the part excludes that newline; the next part starts with it), else at the last `'. '`
at or before `end` if after `i + 0.6*size` (cut after the period: `end = dot+1`), else hard cut at `end`.
JS `lastIndexOf(x, end)` finds a match STARTING at index <= end, so in Python use `t.rfind('\n', 0, end + 1)` and
`t.rfind('. ', 0, end + 2)` (a `'. '` starting exactly at `end` is allowed; the part is then `size+1` chars long).
Parts concatenate back to the exact text. Harness: a 2,963-char text at size 1000 -> parts 732, 744, 743, 744.

### 10.4 llmExtract

Verbatim, index.html lines 1396-1473:

~~~~js
// ctx: { eng, model, deep, signal, cp, step(), sub(), prog(), chars(), started(), usage(), save() }
// Long texts are read part by part; each finished part is kept in ctx.cp so a stopped or interrupted job resumes where it was.
async function llmExtract(story, ctx) {
  const lim = engLimits(ctx.eng); const text = story.text.trim();
  if (text.length <= lim.max) {
    ctx.step('Reading the story and mapping beats, characters and motives…'); ctx.prog(0, 1);
    const an = cleanAn(await llmJSON(extractPrompt(story.title, text, null, ctx.deep), ctx, SCH.extract));
    if (!an.events.length) throw { code: 'empty' };
    return an;
  }
  const parts = splitText(text, lim.part); const n = parts.length; const per = Math.max(6, Math.ceil((ctx.deep ? 60 : 36) / n));
  const key = hashStr(text) + '|' + lim.part + '|' + (ctx.deep ? 'd' : '');
  if (!ctx.cp || ctx.cp.kind !== 'extract' || ctx.cp.key !== key) ctx.cp = { kind: 'extract', key, parts: [], syn: null };
  const cp = ctx.cp;
  let off = 0;
  for (let i = 0; i < n; i++) {
    const a = off / text.length * 100, b = (off + parts[i].length) / text.length * 100; off += parts[i].length;
    if (cp.parts[i]) continue;
    ctx.step(`Mapping part ${i + 1} of ${n}…`); ctx.prog(i, n + 1);
    // a part with real text and no beats is a bad reply, not a quiet stretch: ask once more, then stop (finished parts are kept)
    const real = parts[i].trim().length >= 1500; let an;
    for (let t = 0; t < 2; t++) {
      if (t) ctx.sub('No beats came back for this part; asking again…');
      an = cleanAn(await llmJSON(extractPrompt(story.title, parts[i], { i, n, a, b, per }, ctx.deep), ctx, SCH.extract), { a, b });
      if (an.events.length || !real) break;
    }
    if (!an.events.length && real) throw { code: 'empty', message: `No beats came back for part ${i + 1} of ${n}.` };
    cp.parts[i] = an;
    await ctx.save();
  }
  const chars = [], byName = {}; const events = []; const sums = []; const themes = {};
  for (const an of cp.parts) {
    const remap = {};
    for (const c of an.chars) {
      const keys = [c.name, ...c.aliases].map(k => k.toLowerCase());
      let tgt = keys.map(k => byName[k]).find(Boolean);
      if (!tgt) { tgt = { ...c, id: 'c' + (chars.length + 1), traits: [...c.traits], motives: [...c.motives], aliases: [...c.aliases] }; chars.push(tgt); }
      else { tgt.traits = [...new Set([...tgt.traits, ...c.traits])].slice(0, 8); tgt.motives = [...new Set([...tgt.motives, ...c.motives])].slice(0, 4); tgt.aliases = [...new Set([...tgt.aliases, ...c.aliases])].slice(0, 8); if (c.arc) tgt.arc = c.arc; }
      keys.forEach(k => byName[k] = tgt); remap[c.id] = tgt.id;
    }
    for (const e of an.events) events.push({ ...e, chars: e.chars.map(c => remap[c]).filter(Boolean), drivers: e.drivers.map(d => ({ ...d, c: remap[d.c] })).filter(d => d.c) });
    if (an.summary) sums.push(an.summary);
    an.themes.forEach(t => themes[t] = (themes[t] || 0) + 1);
  }
  events.sort((x, y) => x.pos - y.pos); events.forEach((e, i) => e.id = 'e' + (i + 1));
  // keep the 14 characters the beats mention most (in order of first appearance), and drop mentions of the rest
  const refs = {}; events.forEach(e => { e.chars.forEach(c => refs[c] = (refs[c] || 0) + 1); e.drivers.forEach(d => refs[d.c] = (refs[d.c] || 0) + 1); });
  const kept = new Set((chars.length > 14 ? chars.slice().sort((x, y) => (refs[y.id] || 0) - (refs[x.id] || 0)).slice(0, 14) : chars).map(c => c.id));
  events.forEach(e => { e.chars = e.chars.filter(c => kept.has(c)); e.drivers = e.drivers.filter(d => kept.has(d.c)); });
  const out = { summary: sums.join(' '), logline: '', themes: Object.entries(themes).sort((x, y) => y[1] - x[1]).map(x => x[0]).slice(0, 6), chars: chars.filter(c => kept.has(c.id)), events };
  if (!events.length) throw { code: 'empty' };
  if (!cp.syn) {
    ctx.step('Weighing major beats across the whole story…'); ctx.prog(n, n + 1);
    const evLine = (e, full) => `${e.id} | ${Math.round(e.pos)}% | ${e.weight} | ${e.title}${full ? ': ' + e.summary : ''}`;
    const prompt = full => `These beats and characters were extracted part by part from one long story titled "${story.title}". Consolidate them into one view of the whole story.
Reply with only JSON: {"summary":"3-4 sentences","logline":"one sentence","themes":["up to 6"],"major":["ids of the 6-12 beats the plot could not lose"],"characters":[{"id":"c1","traits":["3-6"],"motivations":["1-3"],"arc":"one sentence"}]}
CHARACTERS:
${out.chars.map(c => `${c.id} ${c.name} (${c.role}); traits: ${c.traits.join(', ')}; wants: ${c.motives.join('; ')}`).join('\n')}
EVENTS:
${out.events.map(e => evLine(e, full)).join('\n')}`;
    let pr = prompt(true); if (pr.length > lim.align) pr = prompt(false);
    try { cp.syn = await llmJSON(pr, ctx, SCH.consolidate) || {}; }
    catch (e) { if (e && (e.code === 'cancelled' || TRANSIENT.has(e.code))) throw e; cp.syn = {}; }
    await ctx.save();
  }
  const syn = cp.syn;
  if (syn && typeof syn === 'object') {
    if (syn.summary) out.summary = S(syn.summary, 1200);
    out.logline = S(syn.logline, 280);
    if (A(syn.themes).length) out.themes = A(syn.themes).map(t => S(t, 30).toLowerCase()).slice(0, 8);
    // only ids that name a beat count ("E5" and "5" mean e5); if none does, the weights from the parts stay
    const ids = new Set(out.events.map(e => e.id));
    const maj = new Set(A(syn.major).map(x => { const m = /^e?(\d+)$/i.exec(S(x, 10)); return m ? 'e' + Number(m[1]) : ''; }).filter(id => ids.has(id)));
    if (maj.size) out.events.forEach(e => e.weight = maj.has(e.id) ? 'major' : e.weight === 'major' ? 'minor' : e.weight);
    for (const c of A(syn.characters)) { const t = out.chars.find(x => x.id === S(c && c.id, 10)); if (t) { if (A(c.traits).length) t.traits = A(c.traits).map(x => S(x, 40).toLowerCase()).slice(0, 8); if (A(c.motivations).length) t.motives = A(c.motivations).map(x => S(x, 140)).slice(0, 4); if (c.arc) t.arc = S(c.arc, 220); } }
  }
  return out;
}
~~~~

Single request (`len(text) <= lim.max`, text = `story.text.trim()`): `ctx.step('Reading the story and mapping beats,
characters and motives…')`, `ctx.prog(0, 1)`, `an = cleanAn(llmJSON(extractPrompt(title, text, None, deep), SCH.extract))`;
no events -> `empty` (no re-ask on this path); return `an`. No checkpoint is read or written.

Multi-part:
1. `parts = splitText(text, lim.part)`, `n = len(parts)`, `per = max(6, ceil((deep ? 60 : 36) / n))`.
2. Checkpoint key `hashStr(text) + '|' + lim.part + '|' + ('d' if deep else '')`. If `ctx.cp` is missing, has another
   `kind`, or another `key`: `ctx.cp = {kind:'extract', key, parts: [], syn: None}` (an old checkpoint is silently
   discarded: changing the text, `OLLAMA_NUM_CTX` or deep restarts the reading).
3. For each part `i` (offsets accumulate over ALL parts, done or not): `a = off/len*100`, `b = (off+len(part))/len*100`.
   Skip if `cp.parts[i]` is set. Else `ctx.step('Mapping part {i+1} of {n}…')`, `ctx.prog(i, n+1)`; ask up to twice:
   `an = cleanAn(llmJSON(extractPrompt(title, part, {i,n,a,b,per}, deep), SCH.extract), {a, b})`; stop when `an` has
   events or the part is not "real" (`len(part.trim()) < 1500`); before the second ask `ctx.sub('No beats came back for
   this part; asking again…')`. Still no events on a real part -> `empty` with ``No beats came back for part ${i + 1} of ${n}.``
   Else `cp.parts[i] = an` (the CLEANED part analysis) and `await ctx.save()`.
4. Merge (always recomputed from `cp.parts`, in part order):
   - Characters by name: `keys = [c.name, *c.aliases]` lower-cased; target = first key already in `byName`. New target:
     a copy of `c` with id `c{len(chars)+1}` (role, name, arc from this first sighting). Existing target: `traits =
     unique(old+new)[:8]`, `motives = unique(old+new)[:4]`, `aliases = unique(old+new)[:8]` (8 here, 6 in cleanAn; the
     new part's NAME is not added as an alias), `arc` replaced if the new one is non-empty. Then every key maps to the
     target (later parts can re-point a key). `remap[part char id] = target id`.
   - Events: copy with `chars = [remap[c] for c in e.chars if remap[c]]` (no de-duplication: two part characters merged into
     one target can leave a repeated id) and `drivers` remapped, dropping unmapped.
   - `sums` = non-empty part summaries; theme counts across parts.
   - Sort all events by `pos` (stable), renumber `e1..`.
   - Character cap 14: `refs[id]` = number of mentions in `e.chars` plus `e.drivers` over all events. If more than 14
     characters: keep the 14 with most refs (stable sort, ties by first appearance); otherwise keep all. Remove mentions
     of dropped characters from events' `chars`/`drivers`. `out.chars` = kept characters in first-appearance order (ids
     are NOT renumbered, so gaps such as c1,c2,c4 are possible).
   - `out = {summary: ' '.join(sums) (no length cap), logline: '', themes: top 6 by count (ties: JS object key order,
     section 14), chars, events}`. No events at all -> `empty`.
5. Consolidation, only if `cp.syn` is None: `ctx.step('Weighing major beats across the whole story…')`,
   `ctx.prog(n, n+1)`. Prompt (verbatim template at lines 1449-1455 above): full version with `: summary` on each
   event line; if its length > `lim.align`, the compact version without summaries (no further fallback).
   `cp.syn = llmJSON(prompt, SCH.consolidate) or {}`. On error: `cancelled` or TRANSIENT -> propagate (the parts stay
   checkpointed); any other error -> `cp.syn = {}` (consolidation skipped for good, even on resume). `await ctx.save()`.
6. Apply `syn` (when it is an object; `{}` changes only the logline):
   - `summary`: replaced by `S(syn.summary,1200)` if truthy.
   - `logline = S(syn.logline, 280)` always ('' when missing).
   - `themes`: if `A(syn.themes)` non-empty -> `A(syn.themes).map(S 30 lower).slice(0, 8)` (8 here vs 6 from parts; NO
     empty filter here).
   - `major`: each item `S(x,10)` matched by `/^e?(\d+)$/i` -> `'e' + int(digits)` ("E5", "5", "e05" all mean e5), kept only
     if it names an event. If at least one does: those events become `major`, any other `major` becomes `minor`, `detail`
     and `minor` unchanged. If none does, the per-part weights stay.
   - `characters`: for each entry whose `S(c.id,10)` equals a kept character id: `traits` replaced if `A(c.traits)`
     non-empty (`map(S 40 lower).slice(0,8)`, no empty filter), `motives` replaced if `A(c.motivations)` non-empty
     (`map(S 140).slice(0,4)`), `arc = S(c.arc,220)` if `c.arc` truthy.
7. Return `out`. (The caller clears the checkpoint: `jobAnalyse` sets `j.cp = null; ctx.cp = null` before comparing.)

Harness check (`golden.json` `extractMulti`): 8,381-char text, Ollama numCtx 4096 -> 3 parts, call log
`step 'Mapping part 1 of 3…'`, `prog 0 4`, …, `step 'Weighing major beats…'`, `prog 3 4`, a `save` after each part and
after consolidation; key `m4u8wm:8381|4000|`.

## 11. Comparison

### 11.1 evListLine and listing

Verbatim, index.html lines 1474-1482:

~~~~js
function evListLine(an, e, i, ep, compact) {
  return `${ep}${i + 1} | ${Math.round(e.pos)}% | ${e.weight} | ${e.fn} | ${e.title}: ${e.summary}${compact ? '' : (e.outcome ? ' Outcome: ' + e.outcome : '') + (e.drivers.length ? ' Why: ' + e.drivers.map(d => (an.chars.find(c => c.id === d.c) || {}).name + ' ' + d.why).join('; ') : '')}`;
}
function listing(an, ep, cp, compact, from = 0, to = an.events.length) {
  return `Characters:
${an.chars.map((c, i) => `${cp}${i + 1} ${c.name}${c.aliases.length ? ' (also ' + c.aliases.join(', ') + ')' : ''}, ${c.role}; traits: ${c.traits.join(', ') || 'n/a'}; wants: ${c.motives.join('; ') || 'n/a'}`).join('\n')}
Events (id | position | weight | function | label: summary):
${an.events.slice(from, to).map((e, i) => evListLine(an, e, from + i, ep, compact)).join('\n')}`;
}
~~~~

- Event line: ``${ep}${i+1} | ${round(pos)}% | ${weight} | ${fn} | ${title}: ${summary}``; when not compact, plus
  `` Outcome: ${outcome}`` if non-empty and `` Why: `` + drivers joined by `'; '`, each `name + ' ' + why` (a driver whose
  character is missing prints JS `undefined` as the name; cannot happen for cleaned data unless a user edit removed the
  character).
- Character line: ``${cp}${i+1} ${name}`` + `` (also a, b)`` if aliases + ``, ${role}; traits: ${traits.join(', ') || 'n/a'}; wants: ${motives.join('; ') || 'n/a'}``.
- `listing` = `"Characters:\n" + char lines + "\nEvents (id | position | weight | function | label: summary):\n" + event lines`
  for events `from..to` (numbering continues from `from`, so window lines carry their global ids).
- Ids in prompts are POSITIONAL: `O<n>`/`F<n>` = n-th event, `OC<n>`/`FC<n>` = n-th character of the analyses as passed.
  `cleanAl` maps them back by position, so prompt building and cleaning must use the same snapshot (alignJob takes a deep
  copy, 2541).

### 11.2 REL_RULES and alignPrompt (prompt text, verbatim)

Verbatim, index.html lines 1483-1523:

~~~~js
const REL_RULES = `  rel "same": same story function and essentially the same thing happens, even if setting or wording differ.
  rel "altered": same story function, but the cause, participants, stakes or details change meaningfully.
  rel "inverted": the beat is there but its outcome or meaning is reversed (a death averted, a betrayal turned into loyalty).
  rel "new": no canon counterpart, and canon is null.
  sim is 0-1, how close the two beats are in meaning. note: under 18 words naming what is kept and what changed.
  Map two fic events to one canon event only when the fic splits that beat.`;
// w: null for one request covering everything; else { compact, from, to, beatsOnly } for a window of the fic's events
function alignPrompt(o, f, w) {
  const oa = o.an, fa = f.an, nF = fa.events.length;
  const from = w ? w.from : 0, to = w ? w.to : nF;
  const win = from > 0 || to < nF, range = `F${from + 1}..F${to}`;
  const head = `You compare a fan work with its source ("canon") by story beats, character motivation and ideas, not by wording. A fic may change setting (an AU), point of view or tone and still keep a beat.

CANON: "${o.title}"
${listing(oa, 'O', 'OC', w && w.compact)}

FANFIC: "${f.title}"${fa.summary ? `\nWhole fic in brief: ${fa.summary}` : ''}${win ? `\nOnly events ${range} of its ${nF} events are listed here; the rest are compared separately.` : ''}
${listing(fa, 'F', 'FC', w && w.compact, from, to)}
`;
  if (w && w.beatsOnly) return `${head}
Reply with ONLY the beats array, as JSON: {"beats":[{"fic":"F${from + 1}","canon":"O3","rel":"same","sim":0.8,"note":"..."}]}
- beats: exactly one entry per fic event ${range}, in order. "canon" is the corresponding canon event id, or null.
${REL_RULES}`;
  return `${head}
Reply with only JSON:
{"charMap":[{"canon":"OC1","fic":"FC2"}],
"beats":[{"fic":"F${from + 1}","canon":"O3","rel":"same","sim":0.8,"note":"..."}],
"omitted":[{"canon":"O7","note":"..."}],
"characters":[{"canon":"OC1","fic":"FC1","status":"faithful","traitSim":0.8,"motiveSim":0.7,"keptTraits":["..."],"lostTraits":["..."],"newTraits":["..."],"note":"..."}],
"themes":{"shared":["..."],"dropped":["..."],"added":["..."]},
"divergence":"...","verdict":"..."}

How to fill it:
- charMap: pair each fic character with the canon character they are, or whose role they take over (an AU barista can be canon's prince). Leave out characters with no counterpart.
- beats: exactly one entry per fic event ${range}, in order. "canon" is the corresponding canon event id, or null.
${REL_RULES}
- omitted: every canon event no fic event corresponds to, with a note under 15 words on what its absence changes.${win ? ' Judge from the brief of the whole fic as well as the events listed.' : ''}
- characters: one entry per canon character (fic null and status "absent" if missing), plus fic-only characters with canon null and status "new". status "faithful" when traits and motivations match, else "changed". traitSim and motiveSim 0-1. note: under 22 words comparing what they want and why.
- divergence: one sentence on where (which beat, roughly how far through) and how the fic first departs from canon.
- verdict: 2-3 sentences on how similar the two stories are in beats and ideas.`;
}
~~~~

Structure: `head` = intro paragraph, blank line, `CANON: "<title>"`, canon listing (prefixes `O`/`OC`), blank line,
`FANFIC: "<title>"`, then `\nWhole fic in brief: <fa.summary>` if the summary is non-empty (also in the non-windowed
prompt), then `\nOnly events F<from+1>..F<to> of its <nF> events are listed here; the rest are compared separately.`
when windowed, newline, fic listing (prefixes `F`/`FC`, events from..to), newline. Then either the beats-only tail
(windows after the first) or the full tail. `compact` applies to BOTH listings. `range = F<from+1>..F<to>`.
Titles inserted raw inside double quotes (no escaping).
Rendered examples (exact strings): `golden.json` keys `alignPromptFull`, `alignPromptWin0` (window 0, compact, full
instructions), `alignPromptWin1` (beats-only window); for extraction `extractPromptSingle`, `extractPromptDeep`,
`extractPromptPart`.

### 11.3 llmAlign

Verbatim, index.html lines 1524-1564:

~~~~js
// Compares a fic with the original. When the listings do not fit the engine's context, the fic's events are sent in windows:
// the first request returns everything for its window, the rest return only beats. Finished windows are kept in ctx.cp.
async function llmAlign(o, f, ctx) {
  const oa = o.an, fa = f.an, nF = fa.events.length, lim = engLimits(ctx.eng);
  const full = alignPrompt(o, f, null);
  // a reply counts only if it matches at least one of the fic events it was asked about; ask once more, then stop
  const ask = async (prompt, schema, s0, e0, what) => {
    const inWin = b => { const m = /^F(\d+)$/i.exec(String(b && b.fic || '').trim()); return !!m && +m[1] > s0 && +m[1] <= e0; };
    for (let t = 0; t < 2; t++) {
      if (t) ctx.sub('No usable beat matches came back; asking again…');
      const r = await llmJSON(prompt, ctx, schema), obj = r && typeof r === 'object' && !Array.isArray(r) ? r : {};
      const beats = A(obj.beats).filter(inWin);     // ids outside the window would override the window that lists them
      if (beats.length || !nF) return { ...obj, beats };
    }
    throw { code: 'empty_completion', message: `No beat matches came back${what}.` };
  };
  let raw;
  if (full.length <= lim.align || nF < 2) {
    ctx.step(`Comparing with “${trunc(o.title, 30)}”…`); ctx.prog(0, 1);
    raw = await ask(full, SCH.align, 0, nF, '');
  } else {
    const base = alignPrompt(o, f, { compact: true, from: 0, to: 0 }).length + 400;
    const lines = fa.events.map((e, i) => evListLine(fa, e, i, 'F', true).length + 1);
    const avail = Math.max(1500, lim.align - base), wins = [];
    for (let i = 0, start = 0, acc = 0; i <= nF; i++) {
      if (i === nF || (acc + lines[i] > avail && i > start)) { wins.push([start, i]); start = i; acc = 0; if (i === nF) break; }
      acc += lines[i];
    }
    const key = hashStr(full) + '|' + wins.map(w => w[1]).join(',');     // the windows' bounds: finished windows are reused only if they match
    if (!ctx.cp || ctx.cp.kind !== 'align' || ctx.cp.key !== key) ctx.cp = { kind: 'align', key, done: [] };
    const cp = ctx.cp;
    for (let k = 0; k < wins.length; k++) {
      if (cp.done[k]) continue;
      ctx.step(`Comparing with “${trunc(o.title, 30)}”, part ${k + 1} of ${wins.length}…`); ctx.prog(k, wins.length);
      cp.done[k] = await ask(alignPrompt(o, f, { compact: true, from: wins[k][0], to: wins[k][1], beatsOnly: k > 0 }), k ? SCH.alignBeats : SCH.align, wins[k][0], wins[k][1], ` for part ${k + 1} of ${wins.length}`);
      await ctx.save();
    }
    raw = { ...cp.done[0], beats: cp.done.flatMap(r => A(r && r.beats)) };
  }
  const al = cleanAl(raw, oa, fa); al.engine = ctx.eng; return al;
}
~~~~

Single request when `len(full) <= lim.align` OR `nF < 2` (so a 0- or 1-event fic always goes in one request, whatever its
size): `ctx.step('Comparing with “<trunc(o.title,30)>”…')` (curly quotes U+201C/U+201D), `ctx.prog(0, 1)`,
`raw = ask(full, SCH.align, 0, nF, '')`. No checkpoint.

`ask(prompt, schema, s0, e0, what)`: up to two `llmJSON` calls; before the second `ctx.sub('No usable beat matches came
back; asking again…')`. `obj` = reply if a plain object else `{}`; `beats = [b for b in A(obj.beats) if inWin(b)]` where
`inWin` matches `String(b && b.fic || '').trim()` against `/^F(\d+)$/i` with `s0 < number <= e0` (ids outside the window are
dropped so they cannot override the window that lists them). Return `{**obj, beats}` when `beats` is non-empty or `nF == 0`;
after two tries `empty_completion` (section 6).

Windowed (`len(full) > lim.align` and `nF >= 2`):
1. `base = len(alignPrompt(o, f, {compact: True, from: 0, to: 0})) + 400` (prompt with no fic events; the canon listing is
   compact but complete).
2. `lines[i] = len(evListLine(fa, e, i, 'F', True)) + 1`; `avail = max(1500, lim.align - base)`.
3. Windows: walk `i = 0..nF`; when `i == nF`, or adding `lines[i]` would exceed `avail` and the window already has an event
   (`i > start`), close `[start, i)`; then `start = i`, `acc = 0`; add `lines[i]`. Every window has >= 1 event.
4. Key: `hashStr(full) + '|' + ','.join(end of each window)`. Reset `ctx.cp = {kind:'align', key, done: []}` if kind/key differ.
5. For each window `k` not in `cp.done`: `ctx.step('Comparing with “<t>”, part {k+1} of {W}…')`, `ctx.prog(k, W)`;
   window 0: full instructions, compact listing of its events, `SCH.align`; windows k>0: `beatsOnly`, `SCH.alignBeats`.
   `cp.done[k] = ask(..., wins[k][0], wins[k][1], ' for part {k+1} of {W}')`; `await ctx.save()`.
6. `raw = {**cp.done[0], beats: concat(A(r.beats) for r in cp.done)}` (charMap/omitted/characters/themes/divergence/verdict
   come only from window 0, whose model saw the whole-fic brief).
7. `al = cleanAl(raw, oa, fa); al.engine = ctx.eng`.

Known limitation (keep, or raise as an open question): only the FIC is windowed. The canon listing is always sent whole,
so with a long canon and a small Ollama context every window can exceed `lim.align` (harness: numCtx 4096, 90 canon
events -> 5 windows of ~15-17k chars against a 6,265-char limit), and Ollama then reports a full context
(`context_full`). Harness check: window ends `11,22,33,44,50`, key `1p944k3:28337|11,22,33,44,50`.

### 11.4 cleanAl

Verbatim, index.html lines 1565-1603:

~~~~js
function cleanAl(raw, oa, fa) {
  const r = raw && typeof raw === 'object' && !Array.isArray(raw) ? raw : {};
  const idx = (pfx, list) => x => { const m = new RegExp('^' + pfx + '(\\d+)$', 'i').exec(String(x == null ? '' : x).trim()); return m ? (list[Number(m[1]) - 1] || {}).id || null : null; };
  const oE = idx('O', oa.events), fE = idx('F', fa.events), oC = idx('OC', oa.chars), fC = idx('FC', fa.chars);
  const beats = {};
  for (const b of A(r.beats)) {
    if (!b || typeof b !== 'object') continue;
    const f = fE(b.fic); if (!f || beats[f]) continue;
    const o = oE(b.canon); let rel = String(b.rel || '').toLowerCase();
    if (!o || rel === 'new') { beats[f] = { o: null, rel: 'new', sim: 0, note: S(b.note, 170) }; continue; }
    if (!['same', 'altered', 'inverted'].includes(rel)) rel = 'altered';
    beats[f] = { o, rel, sim: clamp(Number(b.sim) || 0, 0, 1), note: S(b.note, 170) };
  }
  for (const e of fa.events) if (!beats[e.id]) beats[e.id] = { o: null, rel: 'new', sim: 0, note: '' };
  const used = new Set(Object.values(beats).map(b => b.o).filter(Boolean));
  const omitted = {};
  for (const m of A(r.omitted)) { const o = m && oE(m.canon); if (o && !used.has(o)) omitted[o] = S(m.note, 170); }
  for (const e of oa.events) if (!used.has(e.id) && !(e.id in omitted)) omitted[e.id] = '';
  const chars = [], seenO = new Set(), seenF = new Set();
  const strs = v => A(v).map(x => S(x, 40).toLowerCase()).filter(Boolean).slice(0, 8);
  for (const c of A(r.characters)) {
    if (!c || typeof c !== 'object') continue;
    const o = oC(c.canon), f = fC(c.fic);
    if (!o && !f) continue; if (o && seenO.has(o)) continue; if (!o && seenF.has(f)) continue;
    let status = String(c.status || '').toLowerCase();
    if (!o) status = 'new'; else if (!f) status = 'absent'; else if (!['faithful', 'changed'].includes(status)) status = 'changed';
    const both = o && f;
    chars.push({ o, f, status, traitSim: both ? clamp(Number(c.traitSim) || 0, 0, 1) : 0, motiveSim: both ? clamp(Number(c.motiveSim) || 0, 0, 1) : 0, kept: strs(c.keptTraits), lost: strs(c.lostTraits), added: strs(c.newTraits), note: S(c.note, 200) });
    if (o) seenO.add(o); if (f) seenF.add(f);
  }
  for (const c of oa.chars) if (!seenO.has(c.id)) chars.push({ o: c.id, f: null, status: 'absent', traitSim: 0, motiveSim: 0, kept: [], lost: c.traits.slice(), added: [], note: '' });
  for (const c of fa.chars) if (!seenF.has(c.id)) chars.push({ o: null, f: c.id, status: 'new', traitSim: 0, motiveSim: 0, kept: [], lost: [], added: c.traits.slice(), note: '' });
  const charMap = {};
  for (const m of A(r.charMap)) { const o = m && oC(m.canon), f = m && fC(m.fic); if (o && f) charMap[f] = o; }
  for (const c of chars) if (c.o && c.f) charMap[c.f] = c.o;
  const th = r.themes && typeof r.themes === 'object' ? r.themes : {};
  const tl = v => A(v).map(x => S(x, 30).toLowerCase()).filter(Boolean).slice(0, 8);
  return { beats, omitted, chars, charMap, themes: { shared: tl(th.shared), dropped: tl(th.dropped), added: tl(th.added) }, divergence: S(r.divergence, 320), verdict: S(r.verdict, 700), engine: 'claude' };
}
~~~~

- `idx(pfx, list)(x)`: `String(x ?? '').trim()` matched by `^<pfx>(\d+)$` (case-insensitive; `O` does not match `OC1`
  because digits must follow directly) -> `list[n-1].id`, or None. Python must guard `n >= 1` (`O0` -> JS `list[-1]` is
  undefined; Python `list[-1]` is the last element) and `n <= len(list)`.
- `beats` (dict keyed by fic event id; key order = reply order, then the missing ones in fic order): for each object `b`:
  `f = fE(b.fic)`, skip if None or already set (first wins). `o = oE(b.canon)`; `rel = String(b.rel || '').lower()`.
  No `o` or `rel == 'new'` -> `{o: None, rel: 'new', sim: 0, note: S(note,170)}`. Else `rel` not in same/altered/inverted ->
  `'altered'`; `sim = clamp(Number(b.sim) || 0, 0, 1)`; `{o, rel, sim, note}`. Fic events without an entry ->
  `{o: None, rel: 'new', sim: 0, note: ''}`.
- `used` = canon ids that some beat points to (several fic beats may share one canon beat).
- `omitted` (dict canon id -> note): from `A(r.omitted)`, valid unused canon ids, `S(note,170)`, a LATER duplicate overwrites;
  then every unused canon event not yet present -> ''.
- `chars` (list): for each object `c`: `o = oC(c.canon)`, `f = fC(c.fic)`; skip if neither; skip if `o` already seen; skip if
  no `o` and `f` already seen (a fic character CAN pair with two canon characters). `status = String(c.status||'').lower()`;
  no `o` -> 'new'; no `f` -> 'absent'; else not faithful/changed -> 'changed'. Both set -> `traitSim`/`motiveSim =
  clamp(Number(x)||0,0,1)`, else 0. `kept/lost/added` from `keptTraits/lostTraits/newTraits` (S 40 lower, non-empty, max 8);
  `note S 200`. Then every unseen canon character -> `{o, f: None, status:'absent', traitSim:0, motiveSim:0, kept:[],
  lost: copy of its traits, added:[], note:''}`; every unseen fic character -> `{o: None, f, status:'new', …, lost:[],
  added: copy of its traits}`.
- `charMap` (dict fic char id -> canon char id): pairs from `A(r.charMap)` with both ids valid (later overwrite), then every
  `chars` entry with both ids overwrites (`charMap[c.f] = c.o`, in list order, so the last pairing of a fic character wins).
- `themes`: `r.themes` if an object (an array yields empty lists) -> `shared/dropped/added` = S 30 lower, non-empty, max 8.
- `divergence S 320`, `verdict S 700`, `engine: 'claude'` (overwritten by llmAlign with the real engine).
- Harness edge case (`golden.json` `cleanAlEdge`) covers: case-insensitive rel, duplicate fic id, `O0`, unknown rel with
  sim 3 -> 1, omitted overwrite, fic character paired twice, charMap override (`{"c2":"c2","c1":"c2"}`).

## 12. Data shapes

`an` (stored on a story; same shape from the quick engine):
```
{ summary: str, logline: str, themes: [str],
  chars:  [{ id: 'c<n>', name: str, aliases: [str], role: str, traits: [str], motives: [str], arc: str }],
  events: [{ id: 'e<n>', pos: float 0-100 (1 decimal), title: str, summary: str, weight: 'major'|'minor'|'detail',
             fn: str, chars: ['c<n>'], drivers: [{ c: 'c<n>', why: str }], outcome: str }] }
```
Invariants: events sorted by `pos`, ids `e1..eN` in that order; character ids unique (`c<n>`, gaps possible after a
multi-part merge); every id in `chars`/`drivers` names a character of the same `an`.

`al` (stored on a fanfic story):
```
{ beats:   { <fic event id>: { o: <canon event id>|null, rel: 'same'|'altered'|'inverted'|'new', sim: 0..1, note: str } },
  omitted: { <canon event id>: note str },              # every canon event no beat points to
  chars:   [{ o: <canon char id>|null, f: <fic char id>|null, status: 'faithful'|'changed'|'absent'|'new',
              traitSim: 0..1, motiveSim: 0..1, kept: [str], lost: [str], added: [str], note: str }],
  charMap: { <fic char id>: <canon char id> },
  themes:  { shared: [str], dropped: [str], added: [str] },
  divergence: str, verdict: str, engine: 'claude'|'api'|'ollama'|'quick',
  stale?: true }                                        # set by alignJob/jobAnalyse (queue area)
```
Invariants: `beats` has exactly one entry per fic event; `rel == 'new'` iff `o` is null; every canon event is either some
beat's `o` or a key of `omitted`, never both.

Checkpoints (`j.cp`, persisted with the job, JSON-serialisable):
```
{ kind: 'extract', key: '<hashStr(text)>|<lim.part>|<"d" or "">', parts: [an_part | null ...], syn: null | {} | <raw consolidation reply> }
{ kind: 'align',   key: '<hashStr(full prompt)>|<window ends joined by ",">', done: [ {<raw reply fields>, beats: [<in-window beats>]} ...] }
```
Story fields written by the queue with the result: `engine`, `model` (server engines only: provider-reported model, else
job model, else server default, else null), `analyzedAt` (time the text was READ, not when the job finished).

## 13. claude.ai engine versus the local server

- Uses `window.claude` (claude.ai artifact only; all DROPPED in Python): `AI`/`aiState` (791, set at 3360-3364 from
  `window.claude.use('sample')`), `ENG.claude`, `engState('claude')` (1203), `'claude'` first in `defEng` (1218),
  `llmJSON`'s claude branch (1320-1323: `AI.json` with `modelTier` and `cache:false`, no schema), `probeServer`'s
  early return when `window.claude` exists (1190: on claude.ai the page never looks for a local server), and the claude.ai
  error codes in `errMsg`. Queue-side: `pump` waits while `aiState === 'checking'` (2392), `runJob` turns `aiState` off on
  `not_granted`/`sampling_disabled` (2428), `enqueue` refuses `claude` unless ready (2361).
  Behaviour provided: analysis on the user's own claude.ai account with no key or server. Replacement: none (Claude API
  with a key or `ant auth login`, or Ollama). Stories/projects that say `engine: 'claude'` must still load and display
  ("analysed with Claude"); re-analysis must pick another engine.
- Uses the local server (moves into Python itself): `SRV`, `srvFetch`, `probeServer`, `modelList`, `serverLLM`
  (`/api/config`, `/api/models`, `/api/llm`), and `engState` for `api`/`ollama`.
- Engine-agnostic (shared by claude.ai and server engines; port as is): `engLimits` (Ollama differs), `SCH` (claude.ai
  ignored it), `TRANSIENT`, `parseLoose` (server engines only), prompts, cleaning, splitting, windows, checkpoints.

## 14. JS semantics the port must reproduce (port risks)

Implement these once in a `jscompat` module and use them everywhere in this area:

1. `js_round(x)` = JS `Math.round` (half up toward +inf): `r = floor(x); return r + 1 if x - r >= 0.5 else r` (int).
   Python `round()` is banker's: `round(162.5) = 162` but JS gives 163, so `pos` 16.25 must become 16.3. Used in: cleanAn
   `pos` (`js_round(p*10)/10`), extractPrompt `a`/`b`, evListLine/evLine `pos`, retry seconds.
2. `js_number(v)` = JS `Number(v)`: None -> 0 (so `pos: null` clamps to `lo`!), bool -> 0/1, str -> trimmed, '' -> 0,
   decimal/exponent literals, `Infinity`, `0x/0o/0b` ints, anything else NaN (Python `float()` wrongly accepts 'nan', 'inf',
   '1_0'); list -> `js_number(js_string(list))` (`[] -> 0`, `[5] -> 5`); dict -> NaN. `Number(x) || 0` maps NaN and 0 to 0.
   `isFinite` rejects NaN/±inf.
3. `js_string(v)` = JS `String(v)` for non-strings: True -> 'true', integral floats without '.0' (`1.0 -> '1'`),
   list -> items joined by ',' (None -> ''), dict -> '[object Object]'. Python `str()` differs for all of these.
4. JS truthiness for `||`/`&&`/`if`: `[]` and `{}` are TRUTHY in JS, falsy in Python. `c.motivations || c.motives`,
   `e.function || e.fn`, `e.title || …`, `if (c.arc)`, `if (syn.summary)`, `b.fic || ''`, `b.rel || ''` must use a
   `js_truthy`/`js_or` helper (falsy only: None, False, 0, NaN, '').
5. Type checks: "object" in `typeof x === 'object'` includes arrays: `if (!c || typeof c !== 'object') continue` lets an
   array through (it then has no fields). `r && typeof r === 'object' && !Array.isArray(r)` = `isinstance(r, dict)`.
   Property access on non-dicts (strings, numbers, lists) yields undefined: use a `get(x, key)` that returns None.
6. `trim()`/`trimEnd()`: JS whitespace = `\t\n\v\f\r`, space, ` `, ` `, ` - `, ` `, ` `,
   ` `, ` `, `　`, `﻿`. Python `strip()` also strips `\x1c-\x1f`, `\x85` and does not strip `﻿`.
7. `\d` in JS regexes is ASCII only; in Python use `[0-9]` or `re.ASCII` (`/^F(\d+)$/i`, `/^e?(\d+)$/i`, cleanAl's idx).
8. Negative indexes: guard `n >= 1` in `idx` (11.4).
9. String length/slicing: JS counts UTF-16 code units, Python code points. Affects `trunc` positions, `len(text) <=
   lim.max`, `splitText` offsets, `pos` of parts, `hashStr`. Only texts with astral characters (emoji) differ. Recommended:
   code points in Python everywhere EXCEPT `hash_str`, which should hash UTF-16 code units and use the UTF-16 length to stay
   identical to JS keys (cheap: `s.encode('utf-16-le')`). Parity tests should avoid astral characters elsewhere.
10. `hash_str`: `h = 2166136261; for unit: h ^= unit; h = (h * 16777619) & 0xFFFFFFFF`; base-36 lowercase of `h`;
    `+ ':' + utf16_len`. Harness values: `''` -> `ztntfp:0`, `'a'` -> `1r9wi7g:1`, `'hello world'` -> `1n91413:11`.
11. Sorting: JS `sort` is stable; use Python `sorted` with keys (`pos`; `-refs`; `-count`).
12. Object key order: JS orders integer-like keys ('0', '7', '1984') first, ascending, before insertion order. This changes
    tie order of merged `themes` (Object.entries at 1445) when a theme is a number-like string. Emulate (cheap) or accept.
    The `look` table's prototype keys (`constructor`, `__proto__`) are a JS quirk: do not emulate.
13. `JSON.parse` vs `json.loads`: reject `NaN`/`Infinity` (`parse_constant`). JS turns big integers into floats; harmless.
14. Number formatting in prompts: only integers are rendered (`round(...)`, counts); make sure Python renders `12`, not `12.0`.
15. The retry sub-status concatenates the server's message, which already ends in "Retrying.", giving
    "The Claude API rate limit was reached. Retrying.; trying again in 2 s". Keep for parity or tidy deliberately.
16. Float arithmetic: keep the JS operation order so results are bit-identical (`off / len * 100`,
    `lo + (hi - lo) * (i + 0.5) / len`, `(room - 1500) * 3.2`, `n * 0.4`), and use true division.

## 15. Test fixtures that depend on prompt wording

`test/fake-llm.mjs` (and both mock servers built on it) recognise prompts by markers. If the Python port reuses these
mocks (or ports `fakeReply` to Python), the prompt texts must keep: `STORY TEXT:` followed by `<<<` (extraction),
`PART <i> of <n>` and `roughly <a>% to <b>%` (part range), `Consolidate them into one view` (consolidation), event lines
`^e<n> |` in the consolidation prompt, `ONLY the beats array` (beats-only windows), `FANFIC:` (comparison), listing lines
`^O<n> |`, `^F<n> |`, `^OC<n>`, `^FC<n>`. `test/server.test.mjs` 183-200 tests these markers.

## 16. Page needs (what the display code tied to this area needs from the Python server)

1. Engine catalogue: ids, `name`, `short`, per-engine `{ok, why}`, `usable`, `defOk`, and the server default model per
   engine (`/api/config`, today `SRV.cfg.anthropic.{keySet, ready, model, effort, error}` and
   `SRV.cfg.ollama.{host, model, numCtx, ready, error, models}`), refreshed on demand (`probe=1`) and periodically (the page
   polls every 60 s while open).
2. Model lists per engine (`/api/models?provider=`) as `{id, name, params?, size?}`; `sameModel` on the page to hide the
   default's duplicate.
3. Enqueue API accepting `{kind: 'analyse'|'compare', pid, sid, eng, model ('' = server default), deep}`; Python rejects
   `eng == 'claude'` and unknown engines with a clear message, ignores `model` for `quick`, forces `deep = false` for quick.
4. Live job progress for the queue panel and the story tiles: `status, step, sub, prog {i, n}, chars, modelUsed, usage
   {input, output}, attempts, retryAt, error (errMsg text), errCode, note, deep, eng, model`; pushed or polled often enough
   that "N characters received" and "Waiting for Ollama: 2 requests ahead" are live (today ~1.2 s persistence, immediate
   in-tab UI).
5. Results: each story's `an` (section 12), `engine`, `model`, `analyzedAt`; each fanfic's `al` including `stale` and
   `engine`; the page derives scores/map from them (scoring area).
6. Text for the engine notes (`engNoteText`): Ollama host (to say "on this computer" or "at <host>"), `numCtx`, `ready`.
7. Optional: per-engine limits (`engLimits`) if the page wants to say how many parts a text will need (today it only says
   "long texts are read in parts" above 25,000 words).

## 17. Open questions

1. Where do the default-engine/model preferences live: per browser (localStorage `cbm:engine`, `cbm:model:<eng>`, page
   sends explicit `eng`/`model` with every enqueue) or in Python's settings (shared by all browsers and a CLI)? The
   original-analysis job auto-queues fanfic comparisons with the job's own `eng`/`model` (2516), which needs no default.
2. Show `claude` as a disabled engine ("only on claude.ai") in the Python version, or remove it from the list and keep it
   only as a label for old stories?
3. Keep the canon-not-windowed limitation (11.3) for parity, or also window/compact the canon listing for small Ollama
   contexts (behaviour change)?
4. Keep the swallow-all-non-transient rule for consolidation (an `auth` or `refused` error there is silently ignored and
   never retried, 1458)?
5. Keep the untidy retry sub-status wording (14.15)?
6. Should Python checkpoints stay compatible with keys computed by the JS (only relevant if browser-side jobs are migrated;
   IndexedDB jobs will not be)? If not, `hash_str` may use any stable hash, but porting it exactly is cheap.
