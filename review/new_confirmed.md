
### N31 [medium] Zoomed-in PNG export makes canvases larger than iOS Safari allows
@ index.html:2935
P: The new scale factor k = max(.25, min(2, 16000/w, sqrt(1.2e8/(w*h)))) caps the canvas area at 120 M pixels. iOS Safari's limit is 16,777,216 pixels (4096 squared). Before this change the export was about 1280 px wide at k=2, so it went over that limit only with about 30 lanes. Now that the export width follows the zoom, k stays at 2 until w reaches 8000, and the canvas grows past the iOS limit at moderate zoom. On iOS the canvas then fails: getContext returns null, which throws and shows 'Export failed', or toBlob returns null. svgToPng does not check for a null blob. In a plain tab, plainDownload wraps null as new Blob([null]), which saves a .png file containing the text 'null' and still shows the 'Saved' toast.
SCEN: Sizes measured in Chromium for the 3-fanfic example: zoom 600% gives a 13320x1324 canvas (17.6 M px), zoom 800% gives 16000x1202 (19.2 M px), both over the iOS limit. With 6 fanfics, 400% gives 9016x2092 (18.9 M px). On an iPhone or iPad, export PNG at that zoom and the export fails or saves a broken file. The app is laid out for phones (it was tested at 390 px wide). I could not run iOS Safari here; the limit is the documented one.
 - real=true: The bug is real. The change is already committed on the branch, so the working tree is clean and I compared against main.

What changed:
- On main, svgToPng (old line 1881) always used k=2 on a 1280-wide export: `c.width = w * 2; c.height = h * 2`. The canvas was 2560 wide, so it went over 4096² only once the map was taller than about 3276 px (dozens of lanes).
- Now exportSvg (index.html:2931) calls mapSVG(true, 1280), and mapSVG (1783-1801) takes `z = ui.zoom`. It sets `plotW = max((fitW - L - R) * max(1, z), ...)` with fitW = 1280, and `H = yC + 36 + lanes*LH + 64`. So the export width grow
   FIX: In svgToPng (index.html:2935-2938), cap the canvas area below 4096² and turn a null blob into an error:

  const k = Math.max(.25, Math.min(2, 16000 / w, Math.sqrt(1.6e7 / (w * h))));   // iOS WebKit caps canvas area at 4096*4096
  ...
  return new Promise((res, rej) => c.toBlob(b => b ? res(b) : rej(new Error('canvas too large')), 'image/png'));

The rejection makes doExport show "Export failed." instead of saving a file that contains "null" with a "Saved" toast. On desktop, very zoomed exports come out at slightly lower resolution: at zoom 8, k goes from about 1.82 to about 1.65. If that matters, apply the 1.6e7 cap only on iOS or iPadOS (/iP(hone|ad|od)/ in the user agent, or MacIntel with navigator.maxTouchPoints > 1) and keep 1.2e8 elsewhere.
 - real=true: The bug is real, but it happens in fewer cases than the report says, because the iOS limit it quotes is out of date.

The code: index.html:2934 is exportSvg = mapSVG(true, 1280). Since this change, the export width is W = 204 + 1076*zoom. Line 2935 picks the scale k = max(.25, min(2, 16000/w, sqrt(1.2e8/(w*h)))), so a canvas can reach 120 M px. Line 2938 resolves toBlob with whatever it returns. Nothing checks for a null result: not svgToPng, not doExport (3009), not saveFile (2912). On main, k was always 2 and W was 1280.

I measured in Chromium by duplicating fanfics in the example project a
   FIX: In svgToPng (index.html:2932-2939), try smaller areas when the browser refuses the canvas, and never return a null blob:

async function svgToPng(svg, w, h) {
  const img = new Image();
  await new Promise((res, rej) => { img.onload = res; img.onerror = rej; img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg); });
  for (const maxA of [1.2e8, 6.7e7, 1.67e7]) {   // desktop, iOS 18+, iOS 17 and older
    const k = Math.max(.25, Math.min(2, 16000 / w, Math.sqrt(maxA / (w * h))));
    const c = document.createElement('canvas'); c.width = Math.round(w * k); c.height = Math.round(h * k);
    const g = c.getContext('2d'); if (!g) continue;
    g.scale(k, k); g.fillStyle = '#fff'; g.fillRect(0, 0, w, h); g.drawImage(img, 0, 0, w, h);
    const b = await new Promise(res => c.toBlob(res, 'image/png'));
    if (b) return b;
  }
  throw new Error('The map is too large to export as PNG at this zoom.');
}

An even smaller fix is to cap the area at 16777216 for everyone and reject a null blob in toBlob (`c.toBlob(b => b ? res(b) : rej(new Error('too large')), 'image/png')`). That lowers PNG resolution for very large, zoomed-in maps on desktop as well. The null check alone is enough to stop the "null" .png from being saved with a "Saved" toast.

### N32 [low] Slow Ctrl+wheel or trackpad pinch input is thrown away near 50% zoom
@ index.html:3058
P: zoomBy collects factors in zAcc, and on each animation frame resets zAcc to 1 before calling zoomTo(ui.zoom*k). zoomTo rounds the target to 0.001 and returns when the change is under 1e-4. A small per-frame step below about 0.0005/z is lost instead of carried over. At 50%, any frame with |deltaY| under about 0.4 does nothing, so a slow pinch never leaves 50%. Rounding the other way also makes slow zoom-in overshoot.
SCEN: I sent 60 Ctrl+wheel events with deltaY -0.3, one per animation frame, over the map. Starting at 0.5 the zoom stayed at 0.5 (expected about 0.523). Starting at 0.75 it reached 0.81 (expected 0.785). With deltaY -1 it moved from 0.5 to 0.56 (expected 0.581). How often this happens depends on the deltas each trackpad sends for a slow pinch.
 - real=true: The bug is real. I traced it in /home/user/fanfic_beats/index.html and checked it with a small node simulation (/tmp/claude-0/s/774633803909/scratchpad/wf/zoom-quant/sim.js).

Code path:
- Line 3063, wheel handler: `zoomBy(Math.exp(-clamp(dy, -200, 200) * .0025), ev.clientX)`. With deltaY -0.3 the factor is exp(0.00075), about 1.00075.
- Line 3058: `zAcc *= f; ... requestAnimationFrame(() => { zRaf = 0; const k = zAcc; zAcc = 1; zoomTo(ui.zoom * k, zAx); })`. The accumulated factor is used once and then thrown away. Nothing that zoomTo fails to apply is kept.
- Line 1956: `z = clamp(Math.round
   FIX: On line 3058, keep the part of the factor that was not applied instead of resetting it to 1. Clamp first so nothing builds up at ZMIN or ZMAX:

const zoomBy = (f, x) => { zAcc *= f; zAx = x; if (!zRaf) zRaf = requestAnimationFrame(() => { zRaf = 0; const t = clamp(ui.zoom * zAcc, ZMIN, ZMAX); zoomTo(t, zAx); zAcc = t / ui.zoom; }); };

The leftover factor stays within about ±0.0005/z, so later frames keep adding to it until a 0.001 step is reached. At ZMIN or ZMAX, t equals ui.zoom, so the leftover is 1. Touch pinch still resets zAcc to 1 before each call, so it behaves as before. With this change the simulation gives 0.523, 0.785, 0.581 and 1.046 for the four cases above.
 - real=true: The bug is real. In index.html:3058, `zoomBy` multiplies wheel factors into `zAcc`. On each animation frame it runs `const k = zAcc; zAcc = 1; zoomTo(ui.zoom * k, zAx)`, so the factor is reset before `zoomTo` has used it. `zoomTo` (line 1956) then rounds the target with `Math.round(z * 1000) / 1000` and returns early when `Math.abs(z - ui.zoom) < 1e-4`. Any change that rounds back to the current zoom is lost. Otherwise `ui.zoom` takes the rounded value, so each frame's rounding error is also lost instead of carried forward.

Nothing prevents this. `ui.zoom` is only written at line 1960 (`zoomT
   FIX: Keep the part of the factor that `zoomTo` did not apply (index.html line 3058):

```js
const zoomBy = (f, x) => { zAcc *= f; zAx = x; if (!zRaf) zRaf = requestAnimationFrame(() => { zRaf = 0; const t = clamp(ui.zoom * zAcc, ZMIN, ZMAX); zoomTo(t, zAx); zAcc = t / ui.zoom; }); };
```

When `zoomTo` makes no change, `zAcc` keeps the whole factor. When it rounds, `zAcc` keeps the small leftover. Clamping `t` stops factors from piling up past the zoom limits. Touch pinch still works because it sets `zAcc = 1` before calling `zoomBy`. In the same simulation this gives 0.523, 0.785 and 0.581, matching the expected values.

### N33 [medium] Effort is sent whatever the model supports: deep reads ask for xhigh on 4.6-era models, and Haiku 4.5 gets effort on every call
@ server.mjs:144
P: runAnthropic always sends output_config.effort: the configured effort, or bumpEffort(effort) for deep reads (lines 528 and 534). It never checks what the chosen model accepts. bumpEffort('high') returns 'xhigh', which Opus 4.6, Sonnet 4.6 and Opus 4.5 do not accept. Claude Haiku 4.5 rejects the effort parameter altogether. bumpEffort('') returns 'high', so leaving the effort empty in .env (the only way, because the page's effort select has no empty option) still sends an effort on deep reads. /api/models lists these models, so the page's model picker offers them.
SCEN: With the defaults (ANTHROPIC_EFFORT=high), pick claude-sonnet-4-6 or claude-opus-4-6 in the model picker and run a deep read. The request goes out with effort 'xhigh' and the API answers 400. The job fails with code bad_request, which is not transient, so it is not retried. With claude-haiku-4-5, every request carries effort 'high' and fails. Emptying ANTHROPIC_EFFORT in .env fixes normal reads but not deep reads: I confirmed against a mock that a deep request with an empty effort still sends output_config.effort 'high'.
 - real=true: The bug is real. I traced the path and ran bumpEffort() myself: bumpEffort('high') returns 'xhigh' and bumpEffort('') returns 'high'.

1. The picker offers the older models. server.mjs:586 listAnthropicModels returns every id from GET /v1/models (limit 100), with no capability filter. index.html:1133 modelList stores the list, and index.html:2584 fillModelSel puts every id into #dsModel and #drModel. So claude-sonnet-4-6, claude-opus-4-6, claude-opus-4-5 and claude-haiku-4-5, which the API still serves, can be picked. Nothing on the page or the server maps a model to the effort levels it suppo
   FIX: In server.mjs, fit the effort to the chosen model before sending it: look up the model's capabilities once, cache them, and send the highest supported level at or below the one asked for. Send no effort when the model has none. When the lookup fails, send the effort as before, so mocks and proxies keep working.

```js
const effortCaps = new Map(); // model -> Promise<capabilities.effort | null>
async function fitEffort(client, model, want) {
  if (!want) return '';
  if (!effortCaps.has(model)) effortCaps.set(model, client.models.retrieve(model, { timeout: 10_000, maxRetries: 1 })
    .then(m => (m && m.capabilities && m.capabilities.effort) || null)
    .catch(() => { effortCaps.delete(model); return null; }));
  const e = await effortCaps.get(model);
  if (!e) return want;            // unknown: send as before
  if (!e.supported) return '';    // e.g. claude-haiku-4-5: omit effort
  for (let i = EFFORTS.indexOf(want); i >= 0; i--) if (e[EFFORTS[i]] && e[EFFORTS[i]].supported) return EFFORTS[i];
  return '';
}
```

In runAnthropic, create the client first (move the `client = anthropicClient(a)` try/catch above the params), then:

```js
const effort = await fitEffort(client, model, job.deep ? bumpEffort(a.effort) : a.effort);
```

Build `oc` from that value as now (`if (effort) oc.effort = effort;`). Also add a server test where the mock's /v1/models/{id} reports effort unsupported, or no xhigh, and assert that output_config.effort is left out or clamped.
 - real=true: I looked for a guard and found none.

- **server.mjs 527-536 (runAnthropic):** the code sets `model = job.model || a.model` and `effort = job.deep ? bumpEffort(a.effort) : a.effort`, then sends `oc.effort = effort` whenever effort is non-empty. Nothing checks which model was chosen. The only model-specific branch is FALLBACK_MODELS (line 38), and it only adds the fallback beta.
- **server.mjs 144-147 (bumpEffort):** `''` becomes `'high'` and `'high'` becomes `'xhigh'`. The default ANTHROPIC_EFFORT is `'high'` (line 51), so with defaults every deep read sends `'xhigh'`. test/server.test.mjs:375
   FIX: In server.mjs, make the effort fit the model before building `output_config`. Ask the Models API what the model supports (`capabilities.effort`), cache the answer per model, and fall back to a small static table when the lookup fails:

```js
const effortCaps = new Map(); // model id -> capabilities.effort, or null if unknown
async function effortCapsFor(client, model) {
  if (!effortCaps.has(model)) {
    let caps = null;
    try { caps = (await client.models.retrieve(model, { timeout: 10_000, maxRetries: 1 })).capabilities?.effort ?? null; } catch { /* unknown */ }
    if (!caps) { // static fallback for models whose limits are known
      if (/^claude-(haiku-4|sonnet-4-5|sonnet-4-0|sonnet-4-2|opus-4-[01]|3)/.test(model)) caps = { supported: false };
      else if (/^claude-opus-4-5/.test(model)) caps = { supported: true, low: { supported: true }, medium: { supported: true }, high: { supported: true } };
      else if (/^claude-(opus|sonnet)-4-6/.test(model)) caps = { supported: true, low: { supported: true }, medium: { supported: true }, high: { supported: true }, max: { supported: true } };
    }
    effortCaps.set(model, caps);
  }
  return effortCaps.get(model);
}
/** Lower an effort level until the model accepts it; '' when the model takes no effort. */
function fitEffort(effort, caps) {
  if (!effort || !caps) return effort;
  if (!caps.supported) return '';
  for (let i = EFFORTS.indexOf(effort); i >= 0; i--) if (caps[EFFORTS[i]]?.supported) return EFFORTS[i];
  return '';
}
```

In runAnthropic, create the client before building `params`, then replace line 528 with:

```js
const effort = fitEffort(job.deep ? bumpEffort(a.effort) : a.effort, await effortCapsFor(client, model));
```

The rest stays as it is: `if (effort) oc.effort = effort;` already leaves effort

### N34 [low] Testing the Claude API cuts the model list to one, because /api/test returns the probe's limit: 1 result (and the test cannot catch it)
@ server.mjs:579
P: probeAnthropic stores page.data from models.list({ limit: 1 }) as probes.anthropic.models. handleTest returns those as `models` (line 940). The page's testEngine (index.html line 2863) stores any non-empty list in SRV.models.api, replacing the full list that modelList('api') loaded, and updEngLists() then rebuilds the eaModels datalist from it. test/server.test.mjs:288 asserts deepEqual(at.json.models, ['claude-opus-5-5']). It passes only because mock-anthropic serves a single model, so the truncation never shows.
SCEN: I ran a mock /v1/models with three models on port 9332. GET /api/models returned all three, but POST /api/test {provider:'anthropic'} returned models: ['claude-opus-5-5']. In the page, open Engines… (the datalist holds all models) and press Test under Claude API: the Model suggestions shrink to one model until the dialog is opened again or settings are saved. The first paint of the run and story model selects also shows only that one model until modelList answers.
 - real=true: The bug is real. I traced it in the code and reproduced it.

Server side (/home/user/fanfic_beats/server.mjs):
- Line 579: `probeAnthropic` calls `models.list({ limit: 1 }, ...)`. Line 580 returns `models: page.data.map(m => m.id)`, so the list holds at most one id.
- Line 768: `probe()` copies that result into `probes.anthropic` with `Object.assign(p, r, ...)`, so `probes.anthropic.models` holds one id.
- Line 928: `handleTest` runs `await probe(provider, { since: Date.now() })`. Line 940 sends `{ ok, message, models: p.models }`, so the one-id list goes to the page.
- By contrast, `/api/mode
   FIX: Make the page stop taking the Anthropic model list from /api/test (it is only a connection probe), at index.html line 2863:

  if (j && Array.isArray(j.models) && j.models.length && provider === 'ollama') SRV.models.ollama = j.models.map(m => typeof m === 'string' ? { id: m, name: m } : { id: String(m.id || m.name), name: String(m.name || m.id) });

For the Claude API, refresh from the full list instead: `if (provider === 'anthropic') modelList('api').then(updEngLists);`

Alternative on the server: change line 940 to `models: provider === 'ollama' ? p.models : []`, and update the expectation at test/server.test.mjs:288 to `[]`.
 - real=true: The bug is real. I traced the whole path and found nothing that stops it.
- server.mjs:577-584: probeAnthropic calls `models.list({ limit: 1 })` and returns `models: page.data.map(m => m.id)`. That is only the first page, one model.
- server.mjs:768-771: probe() copies that result into probes.anthropic with Object.assign, so probes.anthropic.models holds that one id.
- server.mjs:925-943: handleTest re-probes (`probe(provider, { since: Date.now() })`) and then sends `models: p.models` for both providers with no provider check, so POST /api/test {provider:'anthropic'} returns one id.
- The full
   FIX: In server.mjs handleTest (line ~942), stop sending the Anthropic probe's one-item list:
  sendJson(res, 200, { ok: !!p.ready, message, models: provider === 'ollama' ? p.models : [] });
The page already ignores an empty list (index.html:2863 checks `j.models.length`), so the full list from /api/models stays. In test/server.test.mjs:288, change the expected value to `assert.deepEqual(at.json.models, []);`.
Another fix, on the page side only: at index.html:2863, only replace the list when `provider === 'ollama'`.

### N35 [low] Empty PORT= or OLLAMA_IDLE_TIMEOUT_SEC= in .env means 0 (random port, no idle timeout), not the default
@ server.mjs:161
P: intIn(get('PORT'), 0, 65535, 8787) turns '' into Number('') = 0, which passes the range check, so the server listens on a random port. Likewise idle = Number('') = 0 passes `idle >= 0` (line 190), which turns the idle timeout off. For other keys an empty value means the default (HOST, the models, OLLAMA_KEEP_ALIVE, NUM_CTX, CONCURRENCY, MAX_TOKENS), and for shell variables empty counts as unset (line 66). These two keys are the exception.
SCEN: A user clears the value, writing `PORT=` in .env to get the default, and restarts. The server comes up on an ephemeral port. The page now has a different origin from http://localhost:8787, so its IndexedDB projects and queue seem to be gone. With `OLLAMA_IDLE_TIMEOUT_SEC=`, a hung Ollama request never times out and holds the only Ollama slot (concurrency 1), so the rest of the Ollama queue waits until the job is cancelled.
 - real=true: The bug is real. I traced the path and reproduced the parsing with a small script.

**Parsing an empty value**
1. A line `PORT=` in .env goes through `parseEnv` (line 103) to `splitValue('')`. That returns `{ value: '' }` (line 93), so `vars.PORT === ''`. The script prints `{"PORT":"","OLLAMA_IDLE_TIMEOUT_SEC":"",...}`.
2. `get` (line 165) is `String(SHELL_ENV[k] ?? vars[k] ?? DEFAULTS[k]).trim()`.
   - `SHELL_ENV` leaves out empty or unset shell variables (line 67).
   - `?? ` only falls through on null or undefined, so `''` is returned and `DEFAULTS.PORT` is never used.

**PORT**
- Line 170:
   FIX: Treat an empty value as missing for these two keys.

In server.mjs:

- Line 161:
  `const intIn = (v, lo, hi, dflt) => { const s = String(v).trim(); const n = s === '' ? NaN : Number(s); return Number.isInteger(n) && n >= lo && n <= hi ? n : dflt; };`
- Line 168:
  `const idle = Number(get('OLLAMA_IDLE_TIMEOUT_SEC') || DEFAULTS.OLLAMA_IDLE_TIMEOUT_SEC);`

The other `intIn` callers have a lower bound of 1, so the change only affects PORT. An explicit `PORT=0` or `OLLAMA_IDLE_TIMEOUT_SEC=0` still means a random port or no idle timeout.
 - real=true: The PORT half is real. The idle-timeout half is real in the config but has almost no effect.

PORT: In server.mjs line 165, `get` is `String(SHELL_ENV[k] ?? vars[k] ?? DEFAULTS[k]).trim()`. `??` only falls through on null or undefined. A .env line `PORT=` gives `vars.PORT === ''`, so `get('PORT')` returns `''` and never reaches DEFAULTS.PORT `'8787'`. Line 161 `intIn` then computes `Number('')`, which is 0. That is an integer inside the allowed range 0..65535, so line 170 sets `port = 0`. Line 1122 `server.listen(0, ...)` binds a random port. I checked this in node by running the real `parseEn
   FIX: Treat an empty value as unset for these two numeric keys. Don't change `get()` itself: `ANTHROPIC_EFFORT=''` intentionally means "use the model's default".

In server.mjs line 161:
const intIn = (v, lo, hi, dflt) => { const s = String(v).trim(); const n = s === '' ? NaN : Number(s); return Number.isInteger(n) && n >= lo && n <= hi ? n : dflt; };

In server.mjs line 168:
const idleRaw = get('OLLAMA_IDLE_TIMEOUT_SEC'); const idle = idleRaw === '' ? NaN : Number(idleRaw);
(Line 190 then falls back to 900_000.)

### N36 [low] Generic HOST/PORT shell variables silently replace the 127.0.0.1:8787 defaults
@ server.mjs:67
P: SHELL_ENV takes any non-empty HOST and PORT from the process environment, and they win over .env and the defaults. Those names are often set for other reasons. tcsh exports HOST as the machine's hostname, and many dev shells export PORT for another app. The server then binds to whatever HOST resolves to, or to the other app's port.
SCEN: A tcsh user runs `npm start` with HOST=mylaptop.local in the environment. The server listens on the LAN address, and hostAllowed accepts Host 'mylaptop.local' because it equals the configured host. Anyone on the LAN can open the page and spend the API key. On other machines it exits with "Can't listen on HOST=...", although the user never set HOST. With PORT=3000 exported for another project, it reports EADDRINUSE or runs on 3000, which changes the page origin and its IndexedDB.
 - real=true: The code path is as reported, and I reproduced it. One part of the report overstates it.

Trace:
- server.mjs:67 `const SHELL_ENV = Object.fromEntries(KNOWN_KEYS.filter(k => process.env[k]).map(k => [k, process.env[k]]));`. KNOWN_KEYS includes the bare names PORT and HOST (lines 46-47).
- server.mjs:165 `const get = k => String(SHELL_ENV[k] ?? vars[k] ?? DEFAULTS[k]).trim();`. A shell value wins over .env and the defaults.
- server.mjs:170-171: port is `state.cli.port ?? intIn(get('PORT'), ...)` and host is `stripBrackets(state.cli.host ?? (get('HOST') || DEFAULTS.HOST))`. Without --port or --
   FIX: Stop taking the generic names HOST and PORT from the inherited shell. The bind address and port should come only from .env or --host/--port (or from app-specific names such as CBM_HOST/CBM_PORT if shell overrides are still wanted).

server.mjs:67:
  const SHELL_ENV = Object.fromEntries(KNOWN_KEYS.filter(k => k !== 'HOST' && k !== 'PORT' && process.env[k]).map(k => [k, process.env[k]]));

Then update the hints that tell users to set PORT in the shell:
- line 1111: `pick another port, e.g.: npm start -- --port ${cfg.port + 1}`
- line 1113: `Pick a port above 1024, e.g.: npm start -- --port 8787`
- HELP lines 1058-1059: "default: PORT from .env, else 8787" and "default: HOST from .env, else 127.0.0.1"
- the .env.example header: say that HOST and PORT are read only from this file or from --host/--port.

Because of this filter, the `overridden` list at line 811 no longer reports HOST or PORT, which is correct.
 - real=true: The report is right about the code. I looked for a guard that stops a shell HOST or PORT from taking over and found none; the only mitigations are messages.

- server.mjs:67: `SHELL_ENV` copies every non-empty `KNOWN_KEYS` entry from `process.env`, and `KNOWN_KEYS` includes `PORT` and `HOST` (lines 46-47).
- server.mjs:165: `get = k => SHELL_ENV[k] ?? vars[k] ?? DEFAULTS[k]`, so the shell value beats `.env`.
- server.mjs:170-171: `port`/`host` use `--port`/`--host` first and `get('PORT')`/`get('HOST')` otherwise.
- server.mjs:1122: `server.listen(cfg.port, cfg.host)`.
- server.mjs:981-987: `ho
   FIX: In server.mjs line 67, stop taking HOST from the shell, so the listen address comes only from .env, --host, or the 127.0.0.1 default:

const SHELL_ENV = Object.fromEntries(KNOWN_KEYS.filter(k => k !== 'HOST' && process.env[k]).map(k => [k, process.env[k]]));

Then update the matching text:
- the HELP line for --host (line 1059): default is "HOST in .env, else 127.0.0.1";
- the .env.example comment saying shell variables take precedence: HOST is the exception.

PORT can stay, because it is the conventional variable and the EADDRINUSE hint relies on it. If PORT should be excluded too, also change the hints at lines 1111 and 1113 to suggest --port.

### N37 [low] stop_reason model_context_window_exceeded is reported as a successful 'done'
@ server.mjs:561
P: runAnthropic turns only 'refusal' and 'max_tokens' into errors. A reply that stopped because input plus output hit the model's context window (stop_reason 'model_context_window_exceeded') is returned as done with truncated JSON text.
SCEN: With a 200K-context model and a long comparison prompt (the page allows up to 600000 characters for the Claude API, plus max_tokens 64000), generation stops at the context limit. The page gets truncated text, parseLoose fails, the page asks again, gets the same result, and fails the job with invalid_json. It should have been a 'truncated' error with an actionable message.
 - real=true: The gap in the code is real. The case that triggers it is narrow, and the user sees a worse message, not a different outcome.

Code path:
- server.mjs:531 sends `max_tokens: a.maxTokens` (default ANTHROPIC_MAX_TOKENS '64000', line 52).
- server.mjs:557-558 reads `msg = await stream.finalMessage()`.
- Lines 561-567 check only two stop reasons: `if (msg.stop_reason === 'refusal') {...}` and `if (msg.stop_reason === 'max_tokens') { throw new LlmError('truncated', ...) }`.
- Any other stop_reason falls through to lines 568-574: `const text = msg.content.filter(b => b.type === 'text')...; return { 
   FIX: In server.mjs runAnthropic, right after the max_tokens check (line 567), add:

  if (msg.stop_reason === 'model_context_window_exceeded') {
    throw new LlmError('truncated', `The text filled ${model}'s context window, so the reply was cut off. Choose a model with a larger context window, or analyse a shorter text.`);
  }

'truncated' is not in the page's TRANSIENT set, and llmJSON only asks again on invalid_json. So the job fails at once with the cut-off message instead of a second paid request followed by invalid_json.
 - real=true: The bug is real but rare. I found nothing that stops it.

How the code behaves now:
- In runAnthropic (/home/user/fanfic_beats/server.mjs), line 561 turns stop_reason 'refusal' into an error and line 565 does the same for 'max_tokens'. Every other stop reason falls through to lines 569-574, which return { text, usage, stopReason, model }.
- handleLlm (line 840) sends that object as `{type:'done', ...result}` without checking stopReason.
- On the page, serverLLM (index.html ~1186-1226) returns done.text and ignores stopReason.
- llmJSON (index.html 1226-1238) passes that text to parseLoose. JSO
   FIX: In runAnthropic in /home/user/fanfic_beats/server.mjs, add this right after the `max_tokens` check (line 565-567), before the text is read:

  if (msg.stop_reason === 'model_context_window_exceeded') {
    throw new LlmError('truncated', `Claude's reply was cut off because the text and the reply together filled ${model}'s context window. Choose a model with a larger context window, or analyse a shorter text.`);
  }

The page already maps 'truncated' to "The reply was cut off before it finished. Try a shorter text." It does not retry on that code, so the duplicate request also goes away.

### N38 [low] An Ollama 429/503 retry sleeps for any Retry-After while holding the slot, and the idle timer reports it as Ollama going quiet
@ server.mjs:684
P: The retry loop sleeps for retryAfterMs(res.headers) with no upper bound, while the Ollama semaphore slot is held. kick() was called before the fetch, and nothing pauses the idle timer during the sleep.
SCEN: An Ollama proxy or Ollama cloud answers 429 with Retry-After: 3600. The request holds the only Ollama slot. After OLLAMA_IDLE_TIMEOUT_SEC (900 s) the idle timer aborts the sleep, and the job fails with 'Ollama sent nothing for 900 seconds... raise OLLAMA_IDLE_TIMEOUT_SEC', which is misleading. Every other Ollama job waits behind it the whole time.
 - real=true: The report is right. I traced the code and reproduced it.

How it happens, in server.mjs runOllama (lines 650-748):
- Line 677: `kick();` runs before each fetch. It arms `idleTimer = setTimeout(() => { idled = true; ctrl.abort(); }, o.idleTimeoutMs)` (line 671).
- Lines 683-687: on a 429 or 503 the code computes `const waitMs = retryAfterMs(res.headers) ?? [2000, 5000][attempt];`. retryAfterMs (lines 327-336) has no upper limit. The code then runs `await sleep(waitMs, ctrl.signal);`. Nothing clears or re-arms idleTimer before this sleep.
- If waitMs is longer than the idle timeout still left, 
   FIX: In server.mjs, in the 429/503 branch of the Ollama retry loop (around lines 684-687), cap the wait and stop the idle timer during the deliberate sleep. The next loop iteration's kick() re-arms the timer.

```js
if ((res.status === 429 || res.status === 503) && attempt < 2) {
  const waitMs = Math.min(retryAfterMs(res.headers) ?? [2000, 5000][attempt], 60_000);
  out.retry(attempt + 1, waitMs, res.status === 429 ? 'Ollama is limiting requests. Retrying.' : 'Ollama is busy. Retrying.');
  clearTimeout(idleTimer); // a wait we chose is not Ollama going quiet
  await sleep(waitMs, ctrl.signal);
  continue;
}
```

If the limit outlasts the two capped retries, the loop throws ollamaHttpError(429/503), which maps to rate_limited or overloaded. Those codes are transient, so the page's 30 s / 2 min / 5 min backoff takes over with the slot released, and the job reports the right cause.
 - real=true: The bug is real. I reproduced it.

Code path in /home/user/fanfic_beats/server.mjs:
- L327-336: `retryAfterMs` returns whatever Retry-After the server sends (seconds, ms or an HTTP date), with no upper limit.
- L675-690 (`runOllama`): `kick()` starts the idle timer, and then the fetch returns 429/503. The code sleeps `retryAfterMs(res.headers) ?? [2000,5000][attempt]` with `await sleep(waitMs, ctrl.signal)`. Nothing caps that wait, and nothing clears the idle timer before it.
- L669-671: after `o.idleTimeoutMs` (default 900 s, L190), the idle timer sets `idled=true` and calls `ctrl.abort()`. T
   FIX: In server.mjs `runOllama` (L683-689), add a cap on the wait. If the wait would be too long, fail straight away as rate_limited or overloaded. Also stop the idle timer during our own sleep. The loop's `kick()` re-arms the timer before the next fetch.

```js
if ((res.status === 429 || res.status === 503) && attempt < 2) {
  const ra = retryAfterMs(res.headers);
  if (!(ra > 60_000)) {                       // like the Anthropic SDK: honour Retry-After only up to 60 s
    const waitMs = ra ?? [2000, 5000][attempt];
    out.retry(attempt + 1, waitMs, res.status === 429 ? 'Ollama is limiting requests. Retrying.' : 'Ollama is busy. Retrying.');
    clearTimeout(idleTimer);                  // our own wait is not Ollama going quiet
    await sleep(waitMs, ctrl.signal);
    continue;
  }
}
throw ollamaHttpError(res.status, detail, o, model);   // 429 -> rate_limited, 503 -> overloaded
```

### N39 [medium] Model picker carries the previous engine's model into the new engine's list, and the wrong model is sent and remembered
@ index.html:2588
P: fillModelSel sets sel.dataset.eng = eng before its first paint(), so the check `sel.dataset.eng === eng ? (sel.value || cur) : cur` is always true on that first paint. `want` then becomes sel.value, which still holds the model chosen for the previous engine (or from an earlier, cancelled opening of the dialog). paint() adds that id to the new engine's list with ids.unshift(want) and selects it. The modelList() repaint keeps it, because sel.value is now that id. A related problem: switching to quick or claude never resets dataset.eng, so a pending modelList() for the old engine repaints its list into the disabled select, and that value carries over on the next switch.
SCEN: Reproduced in Chromium against the mock servers. (a) New project dialog with the engine set to Claude API. Switch to Ollama and pick mock-llm:1b, then switch back to Claude API. The API model list becomes ['', 'mock-llm:1b'] with mock-llm:1b selected. Click Create and analyse: the job is {eng:'api', model:'mock-llm:1b'}, and localStorage cbm:model:api is set to 'mock-llm:1b'. (b) cbm:model:api='claude-sonnet-4-5' is remembered. Sources > Options… opens with Claude API / claude-sonnet-4-5. Switch the engine to Ollama: the Ollama list is ['', 'claude-sonnet-4-5', 'mock-llm:1b'] with claude-sonnet-4-5 selected. 'Use this engine by default' is ticked by default, so Add to queue stores cbm:model:ollama='claude-sonnet-4-5'. Ollama then fails the job with model_not_found (the real Claude API would 404 on 'mock-llm:1b'). Every later one-click 'Analyse with Ollama' uses the bad model until the user picks another one.
 - real=true: The bug is real. I traced it in /home/user/fanfic_beats/index.html and reproduced it in Chromium against my own mock servers (ports 9890/9891/9892, all stopped afterwards).

Code path:
1. Changing the engine runs line 3123 (`$('#dsEngSel').addEventListener('change', e => { fillModelSel($('#dsModel'), e.target.value, defModel(e.target.value)); ...`) or line 3124 for #drEng.
2. Line 2586: `sel.disabled = false; sel.dataset.eng = eng;` sets the tag before the first paint.
3. Line 2594: `paint(SRV.models[eng] || [])` runs synchronously. Line 2588 is `const want = sel.dataset.eng === eng ? (sel.val
   FIX: In index.html fillModelSel (lines 2584-2597): on the first paint, use only `cur`, and record the engine in the non-server branch too, so that a pending repaint for an old engine is dropped:

async function fillModelSel(sel, eng, cur) {
  sel.dataset.eng = eng;
  if (!isSrvEng(eng)) { sel.innerHTML = `<option value="">${eng === 'claude' ? 'Chosen by claude.ai' : 'No model needed'}</option>`; sel.disabled = true; return; }
  sel.disabled = false;
  let first = true;
  const paint = list => {
    const def = srvDefModel(eng); const want = first ? (cur || '') : (sel.value || cur || ''); first = false;
    ...rest of paint unchanged...
  };
  paint(SRV.models[eng] || []);
  const list = await modelList(eng);
  if (sel.dataset.eng === eng) paint(list);
}

The second paint still keeps a model the user picks while the list is loading. A stale id from another engine, or from a dialog that was cancelled earlier, can no longer reach the new list.
 - real=true: The report is real. I found nothing that stops it.

index.html:2586 sets `sel.dataset.eng = eng` before the first `paint()` at 2594. So in the check at 2588 (`sel.dataset.eng === eng ? (sel.value || cur || '') : cur || ''`) the condition is always true.

When the engine changes, the handlers at 3123 (#dsEngSel) and 3124 (#drEng) call `fillModelSel(sel, newEng, defModel(newEng))`. At that moment the model select still holds the previous engine's options and value. So `want = sel.value`, which is the old engine's model, whenever that value is not '' (Default). Line 2590 then adds it with `ids.un
   FIX: Use `cur` on the first paint and keep the user's live choice only on the repaint after the fetch. Also record the engine in the non-server branch so a stale fetch cannot repaint:

```js
async function fillModelSel(sel, eng, cur) {
  sel.dataset.eng = eng;
  if (!isSrvEng(eng)) { sel.innerHTML = `<option value="">${eng === 'claude' ? 'Chosen by claude.ai' : 'No model needed'}</option>`; sel.disabled = true; return; }
  sel.disabled = false;
  const paint = (list, keep) => {
    const def = srvDefModel(eng); const want = (keep && sel.value) || cur || '';
    ...unchanged...
  };
  paint(SRV.models[eng] || [], false);
  const list = await modelList(eng);
  if (sel.dataset.eng === eng) paint(list, true);
}
```

On the first paint, `cur` (the remembered model for the new engine) is used, so neither the previous engine's value nor a cancelled dialog's value leaks in. The repaint still keeps a model the user picked while the list was loading.

### N40 [medium] Engine settings shows stale values after its re-check, so Test or Save writes old settings back over newer .env values
@ index.html:2765
P: openEngDlg runs renderEngBody() from the cached SRV.cfg, which can be up to about 2 minutes old: the page refreshes every 60 s, and a non-deep /api/config only re-reads .env when a probe is stale. It then runs a deep probe that updates SRV.cfg, but unless SRV.on flipped it only calls updEngStatus(). The input fields (eoModel, eoHost, eoCtx, eoConc, eaModel, eaEffort) keep the old values. engChanges() compares those old field values against the new SRV.cfg, finds 'changes', and saveEngines writes them to .env. testEngine calls saveEngines(true) silently whenever engChanges() is non-null.
SCEN: Reproduced. The page is loaded with OLLAMA_MODEL=mock-llm:8b. The user edits .env by hand to OLLAMA_MODEL=mock-llm:1b, which the README invites, then opens Engines… within a minute or so. After the check, SRV.cfg.ollama.model is 'mock-llm:1b' but the Model field still shows 'mock-llm:8b', and engChanges() returns {ollama:{model:'mock-llm:8b'}}. The user clicks Test on the Claude API: .env goes back to OLLAMA_MODEL=mock-llm:8b with no message. The same happens when a second tab changed the settings, or when the user changes any one field and clicks Save to .env.
 - real=true: The bug is real, and I reproduced it against my own server on ports 9900-9902. In the reproduction, the page loaded with OLLAMA_MODEL=mock-llm:8b, then I edited the env file to mock-llm:1b and opened Engines. After the check, SRV.cfg.ollama.model was 'mock-llm:1b' but #eoModel still showed 'mock-llm:8b', and engChanges() returned {"ollama":{"model":"mock-llm:8b"}}. Clicking Test on the Claude API wrote OLLAMA_MODEL=mock-llm:8b back to the file. Scratch script: /tmp/claude-0/s/774633803909/scratchpad/wf/engdlg/t.js.

Code path:
1. index.html:2760 `renderEngBody(); $('#dlgEng').showModal();` fil
   FIX: Compare the fields with the values they were filled from, not with the latest SRV.cfg. Then re-fill the fields after the check if the user has not edited anything.

1) In renderEngBody, remember the snapshot used to fill the fields: add `engShown = SRV.cfg;` (declare `let engShown = null;` next to EFFORTS).

2) In engChanges (2823), compare against that snapshot: `const c = engShown || SRV.cfg || {}, a = c.anthropic || {}, o = c.ollama || {};`. Fields the user did not touch then never count as changes, so neither Test nor Save writes old values back.

3) In openEngDlg, replace line 2765 with `if (was !== SRV.on || !engChanges()) renderEngBody(); else updEngStatus();`. This runs while engShown still holds the pre-check snapshot. If the user has not typed anything, including a key or the remove-key box, the fields are re-filled with the fresh values. If they have, their input is kept and only what they changed will be sent.

4) In saveEngines, after `SRV.cfg = j;`, always call `renderEngBody()` instead of `if (keyChange) renderEngBody(); else updEngStatus();`. The fields and engShown then match what the server now holds, including values changed elsewhere. The key inputs are cleared anyway.
 - real=true: The bug is real. I found no guard, re-render or caller that prevents it, and a simulation reproduces it.

How it happens in index.html:
- **L2760:** openEngDlg calls renderEngBody(). That fills eaModel, eaEffort, eoHost, eoModel, eoCtx and eoConc from the cached SRV.cfg (L2772, L2789-2798).
- **L2763:** it then awaits probeServer(true). Inside, L1108 sets SRV.cfg to the fresh payload.
- **L2765:** `if (was !== SRV.on) renderEngBody(); else updEngStatus();`. When SRV.on did not change, only the status lines and the file note are updated (L2810-2821). The input values are never refreshed.
- **L2
   FIX: Diff against the config the form was rendered from, not the live SRV.cfg, and refresh the fields when the user has not typed anything yet:

1. Add `let engBase = null;` next to EFFORTS. In renderEngBody, set `engBase = SRV.cfg;` before building the form.
2. In engChanges (L2823), use `const c = engBase || {}` instead of `SRV.cfg || {}`.
3. In saveEngines, after `SRV.cfg = j;` (L2844), add `engBase = j;`. The fields now hold what was just saved; the keyChange path re-renders, which also sets engBase.
4. In openEngDlg (L2765), replace the line with `if (was !== SRV.on || !engChanges()) renderEngBody(); else updEngStatus();`. Untouched fields then show the re-read .env values, and partly edited forms keep the user's input.

With steps 1-3, a field the user did not change is never sent back. That also covers SRV.cfg being refreshed by the 60-s timer or by testEngine's probeServer(false) while the dialog is open.

### N41 [medium] 'Engine settings' link inside the add-story / new-project dialog closes that dialog and throws away the pasted story
@ index.html:2759
P: openEngDlg closes every other open dialog (`for (const d of $$('dialog[open]')) if (d.id !== 'dlgEng') d.close();`). updEngineUi puts an 'Engine settings' link in #dsEngNote inside dlgStory. Nothing reopens the story dialog afterwards. The next openStoryDlg clears dsName, dsStoryTitle, dsAuthor and dsText.
SCEN: Reproduced. Click New project, type a project name and title, and paste the original's text. The engine select shows 'Claude API (no API key)', so the user clicks 'Engine settings' in the note to add the key. The story dialog closes. After closing Engines and clicking New project again, the text field is empty, and the pasted story and title are gone. This is the natural first-run path on the local server.
 - real=true: The bug is real. I traced it in the code and reproduced it in Chromium (file:// mode, script at /tmp/claude-0/s/774633803909/scratchpad/wf/engdlg/t.js).

Code path:
1. Clicking #bNew runs openStoryDlg('newproject') (line 3104), which shows #dlgStory (line 2626). openStoryDlg always calls updEngineUi() (line 2625). Line 2612 writes `<button class="linkbtn" type="button" data-act="engines">Engine settings</button>` into #dsEngNote, which sits inside #dsPaste in #dlgStory (line 361). The New project dialog shows the paste tab, so the link is visible.
2. The link has type="button", so the form is 
   FIX: Stack the Engines dialog on top of the open dialog instead of closing it, then refresh the underlying dialog's engine fields when Engines closes. Chromium supports nested modal dialogs. I checked this: with both dialogs open, Escape closes only #dlgEng, and #dlgStory stays open with its text.

1. In openEngDlg (index.html line 2759), delete the line `for (const d of $$('dialog[open]')) if (d.id !== 'dlgEng') d.close();`.
2. Next to the other listeners (around line 3127), add:
```js
$('#dlgEng').addEventListener('close', () => {
  if ($('#dlgStory').open) { updEngineUi(); fillModelSel($('#dsModel'), $('#dsEngSel').value, $('#dsModel').value || defModel($('#dsEngSel').value)); }
  if ($('#dlgRun').open) { fillEngSel($('#drEng'), $('#drEng').value); fillModelSel($('#drModel'), $('#drEng').value, $('#drModel').value || defModel($('#drEng').value)); updRunUi(); }
});
```
updEngineUi already calls fillEngSel(sel, cur), which keeps the current choice when it is still available.

Smaller alternative: keep the close-all, but remember the dialogs it closed and call showModal() on them again in a one-time 'close' listener on #dlgEng. Closing a dialog does not clear its fields, so the input comes back. Do not route the reopen through openStoryDlg, because that clears the fields.
 - real=true: I couldn't refute this one. The code confirms it and a Playwright run reproduces it. Both the 'Engine settings' link inside the story dialog (index.html:2612) and the loop that closes other dialogs (index.html:2759) are new on this branch. Main only had plain text in #dsEngNote and no such loop, so this change introduced the bug.

How it happens:
- updEngineUi (2608-2613) puts `<button class="linkbtn" type="button" data-act="engines">` into #dsEngNote, which sits inside dlgStory (341-373). The button has type="button", so it does not submit the form, and #fStory's submit handler (3138) never s
   FIX: Let the engine dialog open on top of the story dialog instead of closing it. Then refresh the story dialog's engine picker when the engine dialog closes.

In openEngDlg (index.html:2759):
  for (const d of $$('dialog[open]')) if (d.id !== 'dlgEng' && d.id !== 'dlgStory') d.close();

Add once, next to the other listeners (around line 3127):
  $('#dlgEng').addEventListener('close', () => { if ($('#dlgStory').open) { const s = $('#dsEngSel'); fillModelSel($('#dsModel'), s.value, defModel(s.value)); updEngineUi(); } });

Calling showModal() while another modal dialog is open is allowed: dlgEng sits above dlgStory, and Escape or Close dismisses only dlgEng. Afterwards the story dialog is still open with its fields as the user left them. Its engine and model lists show the new settings, for example 'Claude API' becomes usable once a key is saved.

### N42 [medium] One-click 'Analyse with X' buttons run whatever defEng() returns at click time, not the engine on the label
@ index.html:3037
P: In main the analyse buttons carried data-eng explicitly. Now the primary buttons have no data-eng: the label is built from defEng() at render time (map empty state line 1935, Sources line 2145, Scores line 2057), and the click handler calls defEng() again. defEng() changes without a re-render: the 60 s probe refresh re-renders only the Sources tab, and only when no dialog is open. A transient probe failure marks the engine not ok ('key not working' / 'not reachable'). A cbm:engine change in another tab also changes it. Quick jobs also run with no 'queued with' toast.
SCEN: Reproduced. cbm:engine='ollama', and a new project whose original is not analysed shows 'Analyse with Ollama · mock-llm:8b' on the map. The 60 s refresh then learns Ollama is unreachable (simulated by setting SRV.cfg.ollama.ready=false, as probeServer does). Clicking the still-labelled Ollama button queues and runs the job on the Claude API (jobs: ['api/']). The story text goes to Anthropic, at a cost, although the button promised the local model. With no API key the button runs Quick instead and replaces an LLM analysis with an approximate one.
 - real=true: The bug is real. I traced it in the code and reproduced it with a real outage: I stopped my own mock Ollama instead of setting SRV.cfg by hand.

Main, before the change: every analyse button had its engine fixed on the button. index.html line 1440 has `data-eng="claude"`, lines 1512 and 1598 likewise, and the click calls `analyse(sid, t.dataset.eng)`.

The branch: the main analyse buttons no longer carry data-eng.
- Line 1934/1935 (empty map): `const de = defEng(); ... data-act="analyse" data-sid=... >Analyse with ${esc(engDesc(de, defModel(de)))}`. Only the 'Quick analyse' button has `data-en
   FIX: Put the engine and model the label was built from on the button, and use them on click.
- index.html line 1935: give the primary button `data-eng="${de}" data-model="${esc(defModel(de))}"`.
- Line 2057: compute `const de = defEng();` and add `data-eng="${de}" data-model="${esc(defModel(de))}"` to the 'Analyse with …' button.
- Line 2145: add `data-eng="${de}" data-model="${esc(dm)}"` to the 'Analyse/Re-analyse with …' button.
- Line 3037: change the handler to `enqueue('analyse', sid, { eng: t.dataset.eng || defEng(), model: t.dataset.model != null && t.dataset.eng !== 'quick' ? t.dataset.model : undefined })`.

With this, the button always runs the engine it names. Ollama jobs then wait and retry as designed, and enqueue still refuses engines that cannot run at all (lines 2234-2235). The minimum is data-eng alone; data-model also keeps the model on the label.
 - real=true: The bug is real. I found nothing that stops it. Line numbers are from /home/user/fanfic_beats/index.html as it is now. The working tree is clean, and HEAD c5f2bbf holds these changes. In main (0b84710) each button carried data-eng="claude" or data-eng="quick", for example main:1440, 1512 and 1598, so the label always matched the engine that ran.

The label is fixed when the page is drawn. The engine is chosen again when the button is clicked:
- Line 1934/1935 (map, empty state): `const de = defEng()` and the label `Analyse with ${engDesc(de, defModel(de))}`, with no data-eng.
- Line 2057 (Scor
   FIX: Record the engine and model on the buttons when they are drawn, and use them on click instead of calling defEng() again.

- Line 1935: add `data-eng="${esc(de)}" data-model="${esc(defModel(de))}"` to the primary map button.
- Line 2057: compute `const de2 = defEng()` once, then use it for both the label and `data-eng="${esc(de2)}"` (plus `data-model`).
- Line 2145: add `data-eng="${esc(de)}" data-model="${esc(dm)}"` to the Analyse/Re-analyse button.
- Line 3037: change the handler to `else if (act === 'analyse') enqueue('analyse', sid, { eng: t.dataset.eng || defEng(), model: t.dataset.model != null ? t.dataset.model : undefined });`

If the engine is down when the job runs, the job then fails or retries with a clear "Ollama not reachable" error instead of silently moving to another engine. Optionally, also redraw the page (call render()) in the 60 s refresh when the result of defEng() has changed, so the label shows the current default.

### N43 [medium] Pressing Enter in an Engine settings field closes the dialog without saving (same for the run dialog)
@ index.html:3128
P: In #fEng and #fRun the first submit button is the header 'Close' (value=cancel). Enter in a text, password, url or number field, or on the run dialog's checkboxes, triggers implicit submission through that default button. The submit handlers return early for submitter.value === 'cancel', so the dialog closes. The fEng handler's preventDefault and the fRun handler's runFromDlg() never run on Enter.
SCEN: Reproduced. Open Engines…, type a new Ollama model (or paste an API key into the password field) and press Enter. The dialog closes, .env is unchanged (OLLAMA_MODEL still mock-llm:8b), there is no message, and the typed key is discarded. In Options…, pressing Enter on 'Deep read' closes the dialog instead of adding the job. (The add-story dialog has the same structure: Enter in the title closes it and loses the pasted text. That part already exists in main.)
 - real=true: The bug is real. I traced it in the code and reproduced it in Chromium against a running server.

Markup:
- index.html:443-446: `<form method="dialog" id="fEng">`. The first submit button in tree order is the header button at line 444: `<button class="btn sm" value="cancel" type="submit" formnovalidate>Close</button>`. `#engSave` (line 446) is `type="button"`, so it can never be the default button.
- index.html:426-438: `#fRun` has the same layout. The header Close (line 427) and the footer Cancel (line 438) are both `type="submit" value="cancel"`. `#drGo` is `type="button"`.

What happens on 
   FIX: Intercept Enter on inputs in these forms before implicit submission can happen. Calling preventDefault on keydown suppresses the keypress, so no submission occurs. Add this next to the handlers at line 3126-3128:

```js
const onEnter = (f, go) => $(f).addEventListener('keydown', e => { if (e.key === 'Enter' && !e.isComposing && e.target.tagName === 'INPUT') { e.preventDefault(); go(); } });
onEnter('#fRun', runFromDlg);
onEnter('#fEng', () => saveEngines(false));   // or () => {} to just keep the dialog open, as the existing submit handler intended
onEnter('#fStory', () => {});                 // optional: the same pre-existing issue in the add-story dialog
```

Selects, buttons and textareas are unaffected, because the check is `tagName === 'INPUT'`.

An alternative fix in the markup: make every value=cancel button in `#fEng` and `#fRun` `type="button"` with a click handler that calls `closest('dialog').close('cancel')`. The forms then have no default submit button. In `#fEng` the multiple text fields block implicit submission, and in `#fRun` checkboxes do not trigger it. Changing only the header Close button is not enough, because the footer Cancel/Close (also value=cancel) would become the default button. Adding a display:none default button is also not enough: WebKit skips buttons that are not rendered and falls through to Close.
 - real=true: The bug is real. I looked for something that would stop it and found nothing. I reproduced it in Chromium against my own server and mocks on ports 9930 to 9932.

Markup in /home/user/fanfic_beats/index.html:
- Line 427 (#fRun) and line 444 (#fEng): the first submit button in each form, in tree order, is the header Close, `<button class="btn sm" value="cancel" type="submit" formnovalidate>`.
- The primary actions, #drGo (line 438) and #engSave (line 446), are type="button". So under the HTML rules for implicit submission, the header Close is the form's default button.
- Pressing Enter in an inp
   FIX: Make Enter run the dialog's main action before implicit submission can reach the Close button. Add these lines next to the submit listeners near line 3126 of index.html:

for (const [f, go] of [['#fEng', () => saveEngines(false)], ['#fRun', runFromDlg]]) $(f).addEventListener('keydown', e => { if (e.key === 'Enter' && !e.isComposing && e.target.matches('input')) { e.preventDefault(); go(); } });

I verified this in Chromium by injecting it through a route:
- Enter in #eoModel shows 'Saved to .env.', the env file then reads OLLAMA_MODEL=new-model:1b, and the dialog stays open.
- Enter on #drDeep runs runFromDlg.

Real clicks on Close and Cancel still close the dialog. The same pattern would fix the older #fStory and #fBeat dialogs, using submitStory(true) and saveBeat.

### N44 [low] Test after typing a key shows no result: the output element is replaced before the result is written
@ index.html:2856
P: testEngine captures `out` (#etAnthropic or #etOllama) and then calls saveEngines(true). When the change includes a key (apiKey or clearKey), saveEngines calls renderEngBody(), which replaces #engBody.innerHTML. 'Testing…' and the ✓/✗ message are then written to the detached old span.
SCEN: Reproduced. Open Engines…, type the API key into the Claude API key field and click Test, the obvious first step. The key is saved ('Saved to .env.'), but the Test result next to the button stays blank. Only the status line updates.
 - real=true: I traced this by reading the code and did not run it. The path always fails the same way.

1. The click handler at index.html:3032 calls `testEngine(t.dataset.etest)`.
2. index.html:2856 runs `const out = $(provider === 'anthropic' ? '#etAnthropic' : '#etOllama');`. `$` is `r.querySelector(s)` (line 461), so `out` is the span that exists at that moment.
3. index.html:2857 runs `if (engChanges() && !(await saveEngines(true))) return;`. With a typed key, `engChanges()` sets `A1.apiKey = v('eaKey')` (line 2825; line 2832 does the same for the Ollama key, and `clearKey` comes from the Remove check
   FIX: In testEngine (index.html:2855-2866), find the output span again after the save, each time it is written, instead of keeping the node from before the save:

```js
async function testEngine(provider) {
  const sel = provider === 'anthropic' ? '#etAnthropic' : '#etOllama';
  const say = t => { const n = $(sel); if (n) n.textContent = t; };
  if (engChanges() && !(await saveEngines(true))) return;
  say('Testing…');
  try {
    const r = await srvFetch('/api/test', { method: 'POST', body: JSON.stringify({ provider }) });
    const j = await r.json().catch(() => null);
    say(j ? (j.ok ? '✓ ' : '✗ ') + (j.message || (j.error && j.error.message) || '') : `The server answered ${r.status}.`);
    ...unchanged...
  } catch (e) { say('✗ The local server did not answer.'); }
}
```

A smaller fix is to move the `const out = $(...)` line below the `saveEngines` line. Looking the span up on every write also covers a redraw from the dialog's first probe (line 2765) that lands while the test is still running.
 - real=true: The bug is real. I found nothing that prevents it.

1. index.html:2856. testEngine takes `out = $('#etAnthropic' or '#etOllama')` (`$` is `querySelector`, line 461) before anything is saved.
2. index.html:2857. When engChanges() returns something, testEngine calls saveEngines(true).
3. index.html:2846-2847. If the change includes a key (anthropic or ollama apiKey/clearKey), saveEngines calls renderEngBody().
4. index.html:2784-2803. renderEngBody() replaces `#engBody.innerHTML`, and that HTML holds both new `#etAnthropic` and `#etOllama` spans. The span held in `out` is now detached.
5. index.
   FIX: In testEngine (index.html:2855-2858), look the element up after the save instead of before it, for example:

```js
async function testEngine(provider) {
  if (engChanges() && !(await saveEngines(true))) return;
  const out = $(provider === 'anthropic' ? '#etAnthropic' : '#etOllama');
  if (!out) return;
  out.textContent = 'Testing…';
  ...
```

This swaps lines 2856 and 2857 and adds a null guard, so the writes go to the span that renderEngBody created.

### N45 [low] An add-story dialog opened before the first server probe answers stays on Quick when the engines become available
@ index.html:2610
P: updEngineUi keeps `cur = sel.value` and calls fillEngSel(sel, cur). If the dialog opened while the server engines were still disabled, cur is 'quick', so it stays 'quick' even though defEng() is now api or ollama. The model select is not refreshed either. The startup deep probe waits for both provider probes, which takes up to about 10 s.
SCEN: Reproduced with /api/config delayed by 3 s. Load the page and click New project at once: the engine is 'quick'. After the probe answers, the select is still 'quick' while defEng() is 'ollama'. A user who pastes and clicks Create and analyse gets a Quick analysis.
 - real=true: I traced the code and the reported behaviour happens. I did not run it.

1. On load, start() (index.html:3172) fires `probeServer(true)` without awaiting it. Until it answers, SRV.on is false. Outside claude.ai, aiState is 'off' (3170).
2. The user clicks New project, so #bNew (3104) calls openStoryDlg('newproject'). At 2624, `const de = defEng(); fillEngSel($('#dsEngSel'), de); fillModelSel(... $('#dsEngSel').value ...)`.
   - defEng() (1129) tries ['claude','api','ollama'] with engState. engState returns `{ok:false, why:'needs the local server'}` for api and ollama because `!SRV.on || !SRV.c
   FIX: Keep following the default engine until the user changes the select, and refresh the model select whenever the engine changes on its own.

In openStoryDlg (2624), mark the selection as automatic:
  const de = defEng(); const es = $('#dsEngSel'); fillEngSel(es, de); es.dataset.auto = '1'; fillModelSel($('#dsModel'), es.value, defModel(es.value)); $('#dsDeep').checked = false;

In the change listener (3123), clear the mark first:
  $('#dsEngSel').addEventListener('change', e => { delete e.target.dataset.auto; fillModelSel($('#dsModel'), e.target.value, defModel(e.target.value)); updEngineUi(); });

In updEngineUi (2610), replace `const cur = sel.value; fillEngSel(sel, cur);` with:
  const was = sel.value; fillEngSel(sel, sel.dataset.auto ? defEng() : was);
  if (sel.value !== was) fillModelSel($('#dsModel'), sel.value, defModel(sel.value));

An engine the user chose explicitly, including Quick, still stays. The same change also covers the claude.ai path, where cl.use('sample') resolving calls updEngineUi (3168).
 - real=true: The bug is real. I found nothing in the code that prevents it.

- **Nothing blocks the dialog during the probe.** At index.html:3172, start() fires `probeServer(true)` without waiting for it, then calls `render(); updEngineUi()` when the probe answers. The New project and Add fanfic buttons (3104/3105) and the addfic action (3036) open `openStoryDlg` at any time.
- **Before the probe answers, both server engines are disabled.** `SRV.on`/`SRV.cfg` are unset, so `engState('api')` returns false ("needs the local server", line 1116) and `engUsable('ollama')` is `SRV.on`, also false (1128). `openSt
   FIX: Only keep the current value when the user actually picked an engine; otherwise re-apply the default:

- openStoryDlg (line 2624), before filling: `delete $('#dsEngSel').dataset.picked;`
- The `#dsEngSel` change listener (line 3123): add `e.target.dataset.picked = '1';` before the existing calls.
- updEngineUi:
```js
function updEngineUi() {
  const sel = $('#dsEngSel'); if (!sel.options.length) return;
  const prev = sel.value;
  fillEngSel(sel, sel.dataset.picked ? prev : defEng());
  if (sel.value !== prev) fillModelSel($('#dsModel'), sel.value, defModel(sel.value));
  $('#dsDeep').disabled = sel.value === 'quick';
  $('#dsEngNote').innerHTML = ...; // unchanged
}
```

### N46 [low] Ollama counts as ready with no model configured, so defEng() picks an engine whose one-click jobs always fail
@ index.html:1124
P: engState('ollama') is ok whenever ready !== false. OLLAMA_MODEL defaults to ''. When Ollama is running but no model is set (and the Claude API is not set up), defEng() returns 'ollama' with model ''. Every one-click Analyse, 'Analyse all' and 'Compare again' fails at once: the server answers model_not_found ('Choose an Ollama model in Engine settings'), which is not a transient error. Quick, which would work, is not offered as the default.
SCEN: Fresh install with `ollama serve` running and models pulled, no .env model and no Anthropic key. Sources says 'Analyses run with Ollama · default model'. 'Analyse all not yet analysed' queues every text, and each job fails.
 - real=true: The bug is real. I traced it in the code and reproduced the server side with mock Ollama on port 9961 and server.mjs on port 9960, using an env file with OLLAMA_MODEL empty and no Anthropic key.

1. Server config. `OLLAMA_MODEL` defaults to '' (server.mjs:56, `.env.example:27` `OLLAMA_MODEL=`). `buildConfig` sets `model: get('OLLAMA_MODEL')` (server.mjs:184). `probeOllama` returns `ready: true` whenever `/api/version` and `/api/tags` answer (server.mjs:630-631), whether or not a model is configured. My run of `/api/config` returned `anthropic {keySet:false, ready:false}` and `ollama {ready:tru
   FIX: Count Ollama as a default engine only when a model can be resolved, either a remembered one or the server's OLLAMA_MODEL. Change only defEng, so engUsable, the engine pickers and the explicit model selection in the dialogs keep working (index.html:1129):

const engDefOK = e => engState(e).ok && (e !== 'ollama' || !!(defModel(e) || srvDefModel(e)));
function defEng() { const p = lsGet('cbm:engine'); if (p && ENG[p] && engDefOK(p)) return p; return ['claude', 'api', 'ollama'].find(engDefOK) || 'quick'; }

defModel and srvDefModel are const arrows declared just below (1130-1131). That is safe because defEng only runs after the script has initialised.

With no model chosen, defEng() now returns 'quick', so one-click Analyse, Analyse all and Compare again work, and the Sources note reads "Analyses run with Quick…". Ollama can still be picked with a model in Options… or the Add dialog. Remembering that choice (cbm:engine plus cbm:model:ollama) makes it the default again.

Optional, separate: for code model_not_found with no model set, have errMsg use the server's "Choose an Ollama model in Engine settings." text instead of "That model is not installed".
 - real=true: I found nothing that stops this from happening.

- index.html:1124: engState('ollama') returns ok whenever SRV.cfg.ollama.ready !== false. It never looks at whether a model is set.
- server.mjs:626-634: probeOllama sets ready:true as soon as /api/tags answers, whether or not OLLAMA_MODEL is set. server.mjs:56 gives OLLAMA_MODEL a default of '', and .env.example:27 leaves it empty.
- index.html:1129: on a fresh install there is no 'cbm:engine' in localStorage. Off claude.ai the 'claude' engine is not ok, and with no key (index.html:1120) neither is 'api'. So defEng() returns 'ollama'.
- index.h
   FIX: In index.html line 1124, stop treating Ollama as ready when no model is configured on the server and none is saved in the browser:

if (e === 'ollama') { const o = SRV.cfg.ollama || {}; if (o.ready === false) return { ok: false, why: 'not reachable' }; if (!o.model && !lsGet('cbm:model:ollama')) return { ok: false, why: 'no model chosen' }; return { ok: true }; }

Effects of the change:
- defEng() then falls back to 'api' or 'quick'.
- The engine pickers still let the user choose Ollama, because engUsable('ollama') depends only on SRV.on. The option shows '(no model chosen)'.
- The Sources note no longer claims Ollama will run the analyses.

### N47 [low] 'Analyse all' toast says 'analysises'
@ index.html:3044
P: The plural is built as 'analysis' + 'es'.
SCEN: Two unanalysed texts, then click 'Analyse all not yet analysed (2)'. The toast reads '2 analysises queued with …'.
 - real=true: The bug is real. The faulty line was added in this change; HEAD has no match for it.

How it happens:
1. index.html:2152 renders the button `data-act="queueall"` with the label "Analyse all not yet analysed (N)". With two texts that have no analysis yet, N is 2.
2. Clicking it reaches the click handler at line 3040: `else if (act === 'realignall' || act === 'queueall') {`.
3. Line 3042 builds the list: `[o, ...fics()].filter(x => x && !x.an && x.text.trim() && (P.sample || !pendingJob(P.id, x.id)))`. That gives the 2 unanalysed texts.
4. Line 3043 runs `for (const x of list) if (await enqueue(
   FIX: At index.html:3044, choose the whole word instead of adding a suffix:
if (n) toast(`${n} ${act === 'realignall' ? (n === 1 ? 'comparison' : 'comparisons') : (n === 1 ? 'analysis' : 'analyses')} queued with ${engDesc(defEng(), defModel(defEng()))}.`);
 - real=true: The report is right. Line 3044 of /home/user/fanfic_beats/index.html is new in this diff (HEAD has no such toast). It builds the word as `${act === 'realignall' ? 'comparison' : 'analysis'}${n === 1 ? '' : act === 'realignall' ? 's' : 'es'}`. For act 'queueall' and n >= 2 that gives 'analysis' + 'es' = 'analysises'. Nothing prevents n >= 2. The list at line 3042 is [orig, ...fics()], filtered to texts that are not analysed, have text, and have no pending job. n is the number of enqueue() calls that return a truthy value. enqueue (line 2228) returns the job, or the existing job when it is alrea
   FIX: At index.html line 3044, choose the whole word instead of adding a suffix: if (n) toast(`${n} ${act === 'realignall' ? (n === 1 ? 'comparison' : 'comparisons') : (n === 1 ? 'analysis' : 'analyses')} queued with ${engDesc(defEng(), defModel(defEng()))}.`);
