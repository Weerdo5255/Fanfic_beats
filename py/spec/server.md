# Spec: Node server, tests, mocks, docs (area "server")

Sources (read-only): `/home/user/fanfic_fix2/server.mjs` (1193 lines), `/home/user/fanfic_fix2/test/server.test.mjs` (593),
`test/mock-anthropic.mjs` (144), `test/mock-ollama.mjs` (125), `test/fake-llm.mjs` (125), `package.json`, `README.md`,
`.env.example`, `.gitignore`. Line numbers below are of those files. "page" = `index.html`.

Related specs (same folder): `llm.md` (the page's `serverLLM` / `call_model`, prompts, error codes on the page side),
`queue.md` (job queue, retries 30 s / 2 min / 5 min), `storage.md` (projects on disk, cross-tab merge), `dialogs.md`
(Engines dialog, section 7.7 repeats this server contract).

## 0. Baseline facts

- `node --test test/server.test.mjs`: 19 of 19 pass (run 2026-12-08, `TMPDIR` pointed at a scratch folder; the tests
  leave nothing in the project folder).
- Node SDK: `@anthropic-ai/sdk` 1.18.0 (`package.json` `^1.18.0`), Node >= 20, ESM (`"type": "module"`).
- Python available for the port: venv `/home/user/.venvs/cbm` = Python 3.13.18 with `anthropic` 2.18.0, `httpx2` 2.18.1
  (httpx API: `AsyncClient`, `Client`, `stream`, `Timeout`, `ReadTimeout`, `ConnectError`), `anyio` 4.16, `pydantic`
  2.14, `pytest` 9.2. NOT installed: aiohttp, starlette, fastapi, uvicorn, httpx, websockets, python-dotenv. So the
  Python server is stdlib HTTP (or a small asyncio server) + `anthropic` + `httpx2` for Ollama, unless dependencies are
  added.
- Verified against the Node mock with the Python SDK (script run in scratch, results in section 19):
  `beta.messages.stream(..., betas=[FALLBACK_BETA], fallbacks='default')` sends `anthropic-beta:
  server-side-fallback-2026-07-01`; plain `messages.stream` sends no `anthropic-beta`; `models.retrieve` gives
  `capabilities.effort` as an `EffortCapability` object (`xhigh` may be `None`); `stop_details.category` works; in
  middleware `request.headers['x-stainless-retry-count']` is NOT visible (use `request.retries_taken`); with no key and
  no profile the SDK raises `TypeError("Could not resolve authentication method...")` at request time, not
  `CredentialsError`.

## 1. Classification of every name

Legend: python = moves to Python; page = stays in page JS; both = needed on both sides (source of truth named); drop =
not needed (what replaces it named). No display code lives in this area, so nothing is "page".

### 1.1 server.mjs

| Name | Lines | Class | Note |
|---|---|---|---|
| header comment / usage | 1-12 | python | Usage and precedence rules (section 3, 4). |
| `APP_DIR` | 27 | python | Folder of the program; holds `index.html`, `.env.example`, default `.env`. |
| `INDEX_FILE` | 28 | python | `APP_DIR/index.html`. |
| `BODY_LIMIT` | 29 | python | `8 * 1024 * 1024` bytes (8 MiB). See open question 3. |
| `PROBE_MAX_AGE_MS` | 30 | python | `60_000`. |
| `ANTHROPIC_MAX_RETRIES` | 31 | python | `4`. |
| `ANTHROPIC_TIMEOUT_MS` | 32 | python | `30 * 60 * 1000` (Python SDK: `timeout=1800.0`). |
| `PING_AFTER_MS` | 33 | python | `10_000` (checked every 1000 ms). |
| `PROGRESS_EVERY_MS` | 34 | python | `500`. |
| `PROVIDERS` | 35 | python | `['anthropic', 'ollama']` (order matters for loops and for `Allow`-style messages). |
| `EFFORTS` | 36 | both | `['low','medium','high','xhigh','max']`. Python is source of truth; page has its own copy at index.html 2936 for the Effort select. |
| `FALLBACK_MODELS` | 38 | python | `/^claude-(fable-5-[12]|mythos-5-[12]|opus-5(-5)?|sonnet-5-5)$/`. |
| `FALLBACK_BETA` | 39 | python | `'server-side-fallback-2026-07-01'`. |
| `MODEL_RE` | 40 | python | `/^[\w.:\/@+-]{0,120}$/` (JS `\w` is ASCII; Python needs `re.ASCII`). |
| `KEY_RE` | 41 | python | `/^[\x21-\x7e]{8,400}$/`. |
| `CSP` | 42-43 | python | Exact string in section 6.6. |
| `DEFAULTS` | 45-62 | python | Section 4.1. Page has fallbacks of its own (`a.effort || 'high'`, `o.numCtx || 16384`). |
| `KNOWN_KEYS` | 63 | python | `Object.keys(DEFAULTS)` in that order (order is visible in `overridden`). |
| `SHELL_ENV` | 69 | python | Section 4.2. |
| `ESCAPES` | 73 | python | `{n:'\n', r:'\r', t:'\t'}`. |
| `splitValue(rest)` | 76-96 | python | Section 5.2. |
| `LINE_RE` | 98 | python | `/^(\s*)(export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$/`. |
| `parseEnv(text)` (exported) | 101-108 | python | Section 5.1. |
| `formatEnvValue(value)` (exported) | 111-115 | python | Section 5.3. |
| `updateEnvText(text, updates)` (exported) | 118-131 | python | Section 5.4. |
| `normalizeOllamaHost(raw)` (exported) | 134-143 | python | Section 11.1. |
| `bumpEffort(effort)` (exported) | 146-150 | python | Section 10.4. |
| `state` | 154-161 | python | `{envPath, cli:{port,host}, file:{sig, exists, vars}, cfg, fingerprints:{anthropic, ollama}, started}`. |
| `intIn(v, lo, hi, dflt)` | 164 | python | Section 4.3 (JS `Number()` semantics). |
| `stripBrackets(h)` | 165 | python | `h.replace(/^\[(.*)\]$/, '$1')`. |
| `buildConfig(vars)` | 167-196 | python | Section 4.3. |
| `refreshConfig(force)` | 199-223 | python | Section 4.4. |
| `envWritable()` | 225-231 | python | Section 4.5. |
| `writeChain` | 233 | python | Serialises `.env` writes (Python: a lock). |
| `writeEnvFile(updates)` | 235-263 | python | Section 5.5. |
| `HttpError` | 267-269 | python | `(status, code, message)`; becomes a JSON error response. |
| `LlmError` | 271-274 | python | `(code, message, status?)`; becomes an NDJSON `error` line / job error. |
| `bad(msg)` | 275 | python | raises `HttpError(400, 'bad_request', msg)`. |
| `isObj(v)` | 276 | python | non-null, object, not array (Python: `isinstance(v, dict)`). |
| `redact(text)` | 279-284 | python | Section 6.4. |
| `sendJson(res, status, obj, headers)` | 286-296 | python | Section 6.5. |
| `sendError(...)` | 297 | python | body `{error:{code, message}}`. |
| `readBody(req)` | 299-314 | python | Section 6.3. |
| `readJson(req)` | 316-322 | python | Section 6.3. |
| `sleep(ms, signal)` | 324-329 | python | Cancellable sleep; on abort raises `LlmError('cancelled','The request was cancelled.')`. |
| `retryAfterMs(headers)` | 331-340 | python | Section 9.3. |
| `Semaphore` | 345-383 | python | Section 8. |
| `semaphores` | 385-388 | python | One per provider; limit read live from config. |
| `activeJobs` | 389 | python | Set of abort controllers of running `/api/llm` streams; aborted on shutdown. |
| `openStream(req, res)` | 394-445 | python | Section 7 (the event sink; NDJSON transport only if `/api/llm` is kept). |
| `llmContext` | 450 | python | `AsyncLocalStorage` -> Python `contextvars.ContextVar`. |
| `retryNotice(request, next)` | 456-480 | python | SDK middleware, section 10.2. |
| `anthropicClients` | 483 | python | Cache keyed `apiKey + '\0' + baseUrl`. |
| `anthropicClient(a)` | 484-495 | python | Section 10.1. |
| `NO_KEY` | 497 | python | Message text, section 13. |
| `anthropicError(e, a, model)` | 500-531 | python | Section 10.6. |
| `effortCaps` | 534 | python | Cache model -> caps or null. |
| `effortCapsFor(client, model, signal)` | 535-546 | python | Section 10.4. |
| `fitEffort(effort, caps)` (exported) | 548-553 | python | Section 10.4. |
| `runAnthropic(job, cfg, out)` | 555-611 | python | Section 10.3, 10.5. |
| `probeAnthropic(cfg)` | 613-620 | python | Section 12.1. |
| `listAnthropicModels(cfg)` | 622-625 | python | Section 12.3. |
| `ollamaHeaders(o, extra)` | 629 | python | Adds `Authorization: Bearer <OLLAMA_API_KEY>` only when a key is set. |
| `unreachable(o)` | 630 | python | Message text, section 13. |
| `errorDetail(res)` | 632-636 | python | Section 11.3. |
| `ollamaHttpError(status, detail, o, model)` | 638-647 | python | Section 11.3. |
| `ollamaGet(o, p, timeoutMs)` | 650-660 | python | Section 11.4. |
| `probeOllama(cfg)` | 662-674 | python | Section 12.1. |
| `listOllamaModels(cfg)` | 676-682 | python | Section 12.3. |
| `stripThink` | 684 | python | `s.replace(/<think>[\s\S]*?<\/think>/g, '')` (case-sensitive). |
| `runOllama(job, cfg, out)` | 686-788 | python | Section 11.5. |
| `probes` | 792-795 | python | Section 12.1. |
| `probe(provider, {since})` | 802-815 | python | Section 12.1. |
| `reprobe(provider)` | 818-822 | python | Section 12.1. |
| `refreshStaleProbes()` | 824-829 | python | Section 12.1. |
| `configPayload()` | 831-852 | both | Python produces it (source of truth); page reads it (Engines dialog, engine availability, default models). Section 12.2. |
| `validateJob(body)` | 856-865 | python | Section 7.1. |
| `handleLlm(req, res)` | 867-890 | python | Section 7.2. Page no longer calls it in the Python design; keep as internal call + optional `/api/llm` route (open question 1). |
| `validateSettings(body)` | 892-950 | python | Section 6.8.4. |
| `handleSettings(req, res)` | 952-962 | python | Section 6.8.4. |
| `handleTest(req, res)` | 964-981 | python | Section 6.8.3. |
| `handleModels(res, url)` | 983-994 | python | Section 6.8.2. |
| `handleConfig(res, url)` | 996-1003 | python | Section 6.8.1. |
| `API_ROUTES` | 1005-1011 | python | Section 6.8. |
| `hostnameOf(host)` | 1016-1019 | python | Section 6.2. |
| `hostAllowed(host, cfg)` | 1021-1028 | python | Section 6.2. |
| `serveIndex(req, res)` | 1030-1044 | python | Section 6.6. |
| `handle(req, res)` | 1046-1079 | python | Section 6.1 (guard order). |
| `onRequest(req, res)` | 1081-1090 | python | Section 6.7. |
| `HELP` | 1094-1104 | python | Section 3.1 (wording: replace `node server.mjs`). |
| `parseArgs(argv)` | 1106-1123 | python | Section 3.1. |
| `isLoopback(h)` | 1125 | python | `h === 'localhost' || h === '::1' || /^127\./.test(h)`. |
| `urlHost(h)` | 1126 | python | IPv6 (contains `:`) -> `[h]`. |
| `statusLine(name)` | 1128-1140 | python | Section 3.2. |
| `main()` | 1142-1188 | python | Section 3.2, 3.3. |
| `isMain` | 1190-1193 | drop | Lets tests import helpers without starting the server. Replaced by `if __name__ == "__main__":` / a console entry point; helpers importable as a module. |

### 1.2 test/server.test.mjs (all port to a pytest suite)

| Name | Lines | Class | Note |
|---|---|---|---|
| `ROOT`, `SERVER` | 18-19 | python | Paths of the app; Python: package dir and the module to run. |
| `KEY` | 20 | python | `'test-key'` (shared with the Claude mock). |
| `CSP` | 21 | python | Expected CSP string (must equal server's). |
| `STORY` | 23-25 | python | Romeo and Juliet in 9 sentences (verbatim fixture). |
| `EXTRACT` | 26 | python | `` `You are a story analyst. Reply with only JSON.\n\nTITLE: Romeo and Juliet\nSTORY TEXT:\n<<<\n${STORY}\n>>>` `` |
| `SCHEMA` | 27 | python | `{type:'object', properties:{summary:{type:'string'}, events:{type:'array'}}, required:['summary','events'], additionalProperties:true}` |
| `wait` | 29 | python | sleep helper. |
| `freePort()` | 31-37 | python | Bind 127.0.0.1:0, read port, close. |
| `request(...)` | 40-64 | python | Section 15.1. |
| `llm(...)` | 67-95 | python | Section 15.1. |
| `startServer(envFile, extraEnv)` | 98-121 | python | Section 15.1 (env isolation differs for the Python SDK). |
| `before` hook | 125-143 | python | Section 15.2. |
| `after` hook | 145-150 | python | Stops server and mocks, deletes tmp dir. |
| `post`, `get`, `settings` | 152-154 | python | Shorthands. |
| 19 tests | 158-593 | python | Section 15.3, one entry each. |

### 1.3 Mocks and the fake LLM (port to Python; keep runnable standalone)

| Name | File:lines | Class | Note |
|---|---|---|---|
| `KEY`, `ERROR_TYPES` | mock-anthropic 22-23 | python | Section 16.1. |
| `startMockAnthropic(opts)` | mock-anthropic 25-133 | python | Section 16.1. |
| standalone block | mock-anthropic 136-144 | python | `python -m <pkg>.mock_anthropic --port N --delay MS`. |
| `isMain` (mock-anthropic) | 136 | drop | `__main__` guard; `NODE_TEST_CONTEXT` check not needed under pytest. |
| `MODELS` | mock-ollama 18-21 | python | Section 16.2. |
| `startMockOllama(opts)` | mock-ollama 23-113 | python | Section 16.2. |
| standalone block | mock-ollama 118-125 | python | README tells users to run it to try the page without a model. |
| `isMain` (mock-ollama) | 117 | drop | as above. |
| `FUNCS`, `RELS`, `NOT_NAMES` | fake-llm 5-11 | python | Section 16.3. |
| `fakeReply`, `storyText`, `extraction`, `consolidation`, `idsOf`, `beatsFor`, `alignment` | fake-llm 14-125 | python | Section 16.3. |

### 1.4 Docs and packaging

| File | Class | Note |
|---|---|---|
| `README.md` | python | Rewrite for Python (section 17.1); keep behaviour claims that remain true. |
| `.env.example` | python | Ship verbatim next to the Python app (the "start from example" write path and a test depend on its text). |
| `.gitignore` | python | Keep `.env`; replace `node_modules/` with Python entries (`__pycache__/`, `.venv/`, the projects data folder). |
| `package.json` | drop | Replaced by `pyproject.toml` (or `requirements.txt`): `anthropic>=2.18`, `httpx2` (already a dependency of anthropic 2.18), `pytest` for tests; `start` -> `python -m <pkg>`; `test` -> `pytest`. |
| `package-lock.json` | drop | Python lock file if wanted. |

## 2. What changes in the Python design (area summary)

Today: the page runs analysis and calls `POST /api/llm`; the server only proxies one model call at a time, keeps keys in
`.env`, and answers engine-settings calls. In Python the server process owns everything, so:

- Keep unchanged (same routes, same shapes, same messages): `GET /api/config`, `GET /api/models`, `POST /api/test`,
  `POST /api/settings`, serving `index.html`, all request guards (Host, `X-CBM`, Origin, `Sec-Fetch-Site`, OPTIONS),
  `redact`, the `.env` reader/writer, precedence rules, probes, CLI flags, shutdown.
- The provider layer (`runAnthropic`, `runOllama`, semaphores, retry notices, idle timeout, error mapping) becomes an
  internal Python API called by the job runner (`llm.md` section 8.2 `call_model`). Its event sink replaces
  `openStream`: same events (`queued`, `start`, `progress`, `retry`, `done`, `error`), same throttling and rules, delivered
  to the job record instead of an HTTP stream.
- `POST /api/llm` may stay as a thin route over the same internal call (recommended: it lets the Python test suite
  mirror the Node tests 1:1 and helps debugging), but the page no longer needs it.
- Cancellation: today the page aborts by closing the `/api/llm` request (`res.on('close')`). In Python, cancelling a
  job (page command), deleting a project, or shutting down must abort the provider call the same way (upstream request
  closed; Ollama stops generating).
- Concurrency limits stay at the provider-call level (`ANTHROPIC_CONCURRENCY` / `OLLAMA_CONCURRENCY`), shared by all
  jobs, with the `queued ahead N` notice.
- New project/job routes (other specs) must sit behind the same guards and `redact`, and must never serve files from the
  data folder or anything other than the page.
- Browser-only machinery this area touches: none directly. Note for the push channel the page will need (job progress,
  project changes in other tabs): `EventSource` cannot send the `X-CBM` header, so either use `fetch()` streaming (as the
  page already does for NDJSON) or exempt that one GET route and rely on Host/Origin/Sec-Fetch-Site (risk 18).

## 3. CLI, startup, shutdown

### 3.1 Flags (`parseArgs`, 1106-1123; `HELP`, 1094-1104)

HELP text (verbatim, adapt the command name):

```
Canon Beat Mapper local server

Usage: node server.mjs [--port <n>] [--host <addr>] [--env <path>]

  --port <n>     Port to listen on (default: PORT in .env, else 8787)
  --host <addr>  Address to listen on (default: HOST in .env, else 127.0.0.1)
  --env <path>   Settings file (default: .env next to server.mjs)
  -h, --help     Show this help

Settings (shell environment > .env > defaults): see .env.example.
```

Rules:
- `-h` / `--help` anywhere -> print HELP to stdout, exit 0 (processed in order; an earlier bad flag exits first).
- `--name=value` form accepted for any `--` flag (split at the first `=`, only when `=` is not at index 0).
- Only `--port`, `--host`, `--env`; anything else (including positional args) -> stderr
  `Unknown option: <arg>\nRun: node server.mjs --help`, exit 2.
- Missing value (`--port` as last arg) -> `<flag> needs a value.` + the Run line, exit 2. With `--flag=` the value is `''`.
- `--port`: must match `/^\d+$/` and be <= 65535, else `--port must be a number from 0 to 65535, not "<val>".`, exit 2.
  `0` = any free port.
- `--host`: any string (stored raw; `''` is kept and would bind all interfaces: edge case, keep or reject).
- `--env`: path; `''` -> default. Resolved with `path.resolve` (absolute, symlinks NOT resolved: use
  `os.path.abspath`, not `Path.resolve()`). Default `APP_DIR/.env`.
- Later occurrences override earlier ones.

### 3.2 Startup (`main`, 1142-1174; `statusLine`, 1128-1140)

1. `state.envPath`, `state.cli = {port, host}`; `refreshConfig(true)` (started is false, so no probe yet).
2. Create the HTTP server; listen on `cfg.port`, `cfg.host`.
3. Listen errors -> stderr and exit 1:
   - `EADDRINUSE`: `Port ${port} is already in use on ${host}. Stop the other program, or pick another port, e.g.: npm start -- --port ${port + 1} (or set PORT in .env)`
   - `EACCES`: `Not allowed to listen on port ${port}. Pick a port above 1024, e.g.: npm start -- --port 8787`
   - `EADDRNOTAVAIL` or `ENOTFOUND`: `Can't listen on HOST=${host}: this machine has no such address. Use 127.0.0.1.`
   - other: `Server error: ${message}`
   (Python: `OSError.errno` EADDRINUSE/EACCES/EADDRNOTAVAIL; `socket.gaierror` for ENOTFOUND; replace `npm start --`
   with the Python command.)
4. On listening (actual port from the socket):
   - stdout `Canon Beat Mapper is running at http://${all ? '127.0.0.1' : urlHost(host)}:${port}/${all ? ' (listening on all interfaces)' : ''}`
     where `all = host === '0.0.0.0' || host === '::'`. A test matches `/Canon Beat Mapper is running at http:\/\/127\.0\.0\.1:\d+\//`.
   - if `!isLoopback(host)`: stderr warning `Warning: HOST=${host} is not a loopback address. Anyone who can reach this machine on port ${port} can use the page and spend your API key.` + (all ? ` Other devices also need this machine's name or address in ALLOWED_HOSTS.` : '').
   - `state.started = true`; probe both providers (await both); print `statusLine('anthropic')` then `statusLine('ollama')`:
     - Claude ready: `Claude API: ready (model ${model}${effort ? `, effort ${effort}` : ''}${apiKey ? `, key …${last4}` : ', signed in without a key'})`
     - Claude not ready: `Claude API: not ready. ${error}`
     - Ollama ready: `Ollama: ready at ${host}${version ? ` (version ${version})` : ''}, ${n} model${n === 1 ? '' : 's'}; ${model ? `using ${model}` : 'no model chosen yet'}`
     - Ollama not ready: `Ollama: not available. ${error}`
   A test asserts the output contains `Claude API: not ready` and `Ollama: ready` (second server).
5. Binding `::` must be dual-stack (Node does this by default); Python needs an AF_INET6 socket with `IPV6_V6ONLY=0`.

### 3.3 Shutdown (1176-1187)

SIGINT / SIGTERM: first signal -> print `\n${sig}: shutting down.`, abort every active LLM call (stops upstream
generation), stop accepting, close all connections, exit 0 when closed, or force exit 0 after 2000 ms. A second signal
while stopping -> exit 1 at once. Python: also stop the job runner cleanly (jobs resume on next start, see `queue.md`).

## 4. Settings

### 4.1 Keys and defaults (`DEFAULTS`, 45-62; order = `KNOWN_KEYS`)

| Key | Default | Parsed as (`buildConfig`) |
|---|---|---|
| `PORT` | `8787` | `--port` wins; else `intIn(.env PORT, 0, 65535, 8787)`. Shell value ignored. |
| `HOST` | `127.0.0.1` | `--host` wins; else `.env HOST || '127.0.0.1'`; then `stripBrackets`. Shell value ignored. |
| `ALLOWED_HOSTS` | `''` | comma list -> trim, lowercase, drop empty; `[v6]:port`/`[v6]` -> `v6`; `name:port` (exactly one `:`) -> `name`; else as is (bare IPv6 kept). |
| `ANTHROPIC_API_KEY` | `''` | trimmed string. |
| `ANTHROPIC_MODEL` | `claude-opus-5-5` | `|| default` (empty means default). |
| `ANTHROPIC_EFFORT` | `high` | lowercased; `''` kept (= send no effort, model default); one of EFFORTS kept; anything else -> `high`. |
| `ANTHROPIC_MAX_TOKENS` | `64000` | `intIn(1, 10_000_000, 64000)`. |
| `ANTHROPIC_BASE_URL` | `''` | trimmed string (no normalisation). |
| `ANTHROPIC_CONCURRENCY` | `4` | `intIn(1, 64, 4)`. |
| `OLLAMA_HOST` | `http://127.0.0.1:11434` | `normalizeOllamaHost`. |
| `OLLAMA_MODEL` | `''` | trimmed string. |
| `OLLAMA_API_KEY` | `''` | trimmed string. |
| `OLLAMA_NUM_CTX` | `16384` | `intIn(256, 10_000_000, 16384)`. |
| `OLLAMA_CONCURRENCY` | `1` | `intIn(1, 64, 1)`. |
| `OLLAMA_KEEP_ALIVE` | `10m` | `|| '10m'`; if `/^-?\d+$/` -> integer (seconds, sent as a JSON number), else the string (Go duration). |
| `OLLAMA_IDLE_TIMEOUT_SEC` | `900` | `''` -> default; `Number(raw)` finite and >= 0 -> `raw * 1000` ms (fractions allowed; `0` disables the idle timeout); else 900000. |

The config object (`state.cfg`):
`{port, host, allowedHosts: [..], anthropic: {apiKey, model, effort, maxTokens, baseUrl, concurrency}, ollama: {host, model, apiKey, numCtx, concurrency, keepAlive, idleTimeoutMs}}`.

Note the API (`/api/settings`) can set only a subset (section 6.8.4) and with narrower ranges (numCtx 1024..1048576,
Ollama concurrency 1..8) than hand-edited `.env` accepts here.

### 4.2 Precedence (`SHELL_ENV`, 69; `get`, 168)

`get(k) = String(SHELL_ENV[k] ?? fileVars[k] ?? DEFAULTS[k]).trim()`.
- `SHELL_ENV` = known keys present AND non-empty in the process environment at startup, EXCEPT `HOST` and `PORT`
  (shells set those for other purposes, e.g. tcsh exports `HOST`). Snapshot once at startup; later env changes ignored.
- `.env` values (re-read when the file changes), then `DEFAULTS`.
- `--port` / `--host` beat everything.
- An empty `.env` value is a real value `''` (then the `||` fallbacks above apply where listed).
- `overridden` in the config payload = `KNOWN_KEYS` (in DEFAULTS order) that are in `SHELL_ENV`. Saving a setting that is
  overridden still writes `.env`, but the shell value keeps winning (test asserts this).
- Python must NOT load `.env` into `os.environ` (that would turn file values into shell overrides and leak into the SDK's
  own env lookups).

### 4.3 `intIn` (164) and number parsing

`intIn(v, lo, hi, dflt)`: `t = String(v).trim()`; `n = t === '' ? NaN : Number(t)`; return `n` if integer and in
`[lo, hi]`, else `dflt`. JS `Number()` accepts `'0x10'` (16), `'0b11'`, `'0o7'`, `'1e3'` (1000), `'+5'`, `'5.0'` (5),
`'.5e1'` (5); rejects `'1_000'`, `'12abc'`. Decide: emulate (small helper) or document the narrower Python parse
(risk 3). `OLLAMA_IDLE_TIMEOUT_SEC` uses `Number(raw)` directly (fractions, hex, exponent allowed).

### 4.4 `refreshConfig(force=false)` (199-223)

Called at the start of EVERY request (`handle`), in `probe()`, in `handleLlm` (before opening the stream and again after
the semaphore is acquired), in `handleModels`.
1. `stat(envPath)`; signature `${mtimeMs}:${size}:${ino}` or `'missing'`. If not forced and signature unchanged and a
   config exists -> return cached config. (Python: use `st_mtime_ns`; a test rewrites the file with the same size.)
2. Read and `parseEnv` the file (read error -> log `Could not read <path>: <msg>`, use `{}`).
3. `state.file = {sig, exists, vars}`; `state.cfg = buildConfig(vars)`.
4. Connection fingerprints: anthropic `apiKey + '\0' + baseUrl`; ollama `host + '\0' + apiKey`. For each provider whose
   fingerprint changed: store it; anthropic -> clear the client cache; if `state.started` -> `reprobe(provider)`.
   (First call sets fingerprints without probing since `started` is false.)
5. `pump()` both semaphores (a concurrency change applies at once to queued requests).
6. Return config.

### 4.5 `envWritable()` (225-231)

True if the env file's directory is writable and, when the file exists, the file is writable (`access W_OK`).

## 5. The .env file

### 5.1 `parseEnv(text)` (101-108)

Split on `/\r?\n/`; each line matching `LINE_RE` sets `vars[m[3]] = splitValue(m[4]).value`; later lines win;
non-matching lines (comments, blanks, `1Q=bad`) ignored. Result is a plain dict (no prototype keys).
`LINE_RE = /^(\s*)(export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$/`: in JS `.` does not match `\r`, `\u2028`, `\u2029`,
so a line containing a lone `\r` does NOT match (it is ignored). Python: `re.fullmatch` with `[^\r\n\u2028\u2029]*` for
`(.*)`. `exportL=2` parses as key `exportL`.

### 5.2 `splitValue(rest)` (76-96) -> `{value, comment}`

`lead` = leading whitespace length; `v = rest[lead:]`; `tail(s)` = `s` if `/^\s+#/` matches else `''`.
1. `v` starts with `"`: scan from index 1; `\` + next char -> `ESCAPES[next] ?? next` (`\n`,`\r`,`\t`; `\\`->`\`,
   `\"`->`"`, `\q`->`q`); a `"` ends it -> `{value, comment: tail(after)}` (text after the closing quote that is not a
   ` #` comment is dropped: `G="x" trailing` -> `x`). No closing quote -> fall through to step 4 (value keeps the `"`).
2. `v` starts with `'`: `end = v.indexOf("'", 1)`; found -> `{value: v[1:end], comment: tail(after)}` (no escapes); not
   found -> fall through (value keeps the `'`).
3. `lead > 0` and `v` starts with `#` -> `{value: '', comment: rest}` (`KEY= # note`).
4. Unquoted: first match of `/\s+#.*$/` -> value = `v[:match].trim()`, comment = the match; none -> value `v.trim()`,
   comment `''`. So `hash#inside` keeps `#`; `C=#x` (no space before `#`) -> `#x`.

### 5.3 `formatEnvValue(value)` (111-115)

`v = String(value)`; if `v` has none of `/[\s#"'\\]/` -> `v` raw (also `''`, `x=y`, `$HOME`, backticks, `é`). Else
`"` + v with `\`->`\\`, `"`->`\"`, `\n`->`\n`, `\r`->`\r`, `\t`->`\t` + `"`. Invariant: `parseEnv('K=' + formatEnvValue(v)).K === v`
for every string without NUL (tested with the values in section 15.3 test 1).

### 5.4 `updateEnvText(text, updates)` (118-131)

- `eol = '\r\n'` if the text contains any `\r\n`, else `'\n'`.
- `lines = text ? text.split(/\r?\n/) : []`; drop ONE trailing empty element.
- Every line matching `LINE_RE` whose key is in `updates` (ALL duplicates, not just the first) becomes
  `${indent}${exportPrefix}${KEY}=${formatEnvValue(new)}${splitValue(oldRest).comment}`: indentation kept, the matched
  `export\s+` text kept verbatim, spaces around `=` dropped, the old value replaced, an inline ` # comment` kept.
- Keys not found are appended at the end as `KEY=value`, in the insertion order of `updates`.
- Output = lines joined with `eol` plus a final `eol`. Everything else (comments, blank lines, unknown keys) unchanged.

Edge results (run against the real code):

| Input | Updates | Output |
|---|---|---|
| `A=1\nA=2 # c\nB = 3\n  export  C="q" # cc\n` | `{A:'x', B:'y y', C:'', D:'new'}` | `A=x\nA=x # c\nB="y y"\n  export  C= # cc\nD=new\n` |
| `A=1\r\nB=2\r\n` | `{B:'3', Z:'4'}` | `A=1\r\nB=3\r\nZ=4\r\n` |
| `''` | `{A:'1'}` | `A=1\n` |
| `A=1` | `{A:'2'}` | `A=2\n` |
| `A=1\n\n\n` | `{A:'2'}` | `A=2\n\n\n` |
| `# header\nexport K0=old # note\nOTHER=1\n` | K0..K9 | starts `# header\nexport K0=plain # note\nOTHER=1\n` (test 1) |

`parseEnv` edge results: `A="abc`->`"abc`; `B='abc`->`'abc`; `C=#x`->`#x`; `D= #x`->`''`; `E=a #b #c`->`a`;
`F="a\qb"`->`aqb`; `H="x"  # c`->`x`; `I='x' # c`->`x`; `J = spaced value `->`spaced value`; `export   K=1`->`1`;
`  M=3`->`3`; `N="a\\nb"`->`a\nb` (literal backslash + n); `O=a<TAB>b`->`a<TAB>b`; `P=x<NBSP>#y`->`x`; `R==x`->`=x`;
`S=a<CR>b` -> not parsed.

### 5.5 `writeEnvFile(updates)` (235-263)

Serialised (each write waits for the previous; a failure does not break the chain).
1. Read the env file. ENOENT -> start from `.env.example` in the env file's folder, else `APP_DIR/.env.example`, else
   `''` (so comments come along). Other read errors propagate.
2. Temp file in the same folder: `.${basename}.${pid}.${12 hex random}.tmp`, opened exclusive-create (`wx`) with mode
   0600; write `updateEnvText(text, updates)` UTF-8; fsync; close.
3. `chmod 0600` (beats umask), then rename over the env file (atomic). On failure remove the temp file and rethrow.
   Result: file mode is always 0600 after a save (even if it was 0644 before; test asserts), no `.tmp` left behind.
   (A symlinked `.env` is replaced by a regular file; keep or handle deliberately.)

## 6. HTTP layer

### 6.1 Request handling order (`handle`, 1046-1079)

1. `cfg = refreshConfig()`.
2. Host guard (DNS rebinding): `hostAllowed(Host header || '')` false -> 403 `forbidden`
   `This server only answers requests addressed to localhost. To use another hostname, add it to ALLOWED_HOSTS in .env.`
   (applies to every path, including `/`).
3. `OPTIONS` (any path) -> 403 `forbidden` `Cross-origin requests are not allowed.` (no CORS at all).
4. Parse path: `new URL('http://localhost' + (url starts with '/' ? url : '/' + url))`; `pathname` (not percent-decoded,
   so `/api/%63onfig` is a 404; WHATWG resolves dot segments and turns `\` into `/`: `/api/../index.html` ->
   `/index.html`, `/api\config` -> `/api/config`; `//x/api/config` stays a path -> 404; query string available to
   routes, fragment dropped).
5. Paths starting `/api/`:
   a. header `x-cbm` must be exactly `'1'`, else 403 `forbidden` `Missing X-CBM header.` (a custom header forces a CORS
      preflight, which step 3 refuses).
   b. if an `Origin` header is present: lowercased it must equal `http://<host header lowercased>` or
      `https://<same>`, else 403 `forbidden` `Cross-origin requests are not allowed.`
   c. if `Sec-Fetch-Site` is present and not `same-origin` / `none` -> 403 `forbidden` `Cross-site requests are not allowed.`
   d. route lookup: unknown -> 404 `not_found` `No such API route: ${pathname}`; method not in the route -> 405
      `method_not_allowed` `Use ${methods.join(' or ')} for ${pathname}.` with header `Allow: ${methods.join(', ')}`
      (`HEAD` on API routes is 405 too).
6. `/` or `/index.html`: GET or HEAD -> `serveIndex`; other methods -> 405 `method_not_allowed` `Use GET.` with
   `Allow: GET, HEAD`.
7. Anything else -> 404 `not_found` `Not found.` (never any other file: `.env`, `server.mjs`, data, etc.).

### 6.2 `hostnameOf` (1016-1019), `hostAllowed` (1021-1028)

`hostnameOf(host)`: empty or containing any of whitespace, `@`, `/`, `\`, `?`, `#` -> null; else WHATWG
`new URL('http://' + host).hostname` with brackets stripped, lowercased; parse failure (e.g. port > 65535) -> null.
WHATWG normalisation applies (lowercase; IPv4 shorthand `127.1` -> `127.0.0.1`; IPv6 compressed).
`hostAllowed`: null -> false; `localhost`, `127.0.0.1`, `::1` -> true; in `allowedHosts` -> true; equal to the configured
`cfg.host` (lowercased) unless that is `0.0.0.0` or `::` -> true; else false.

### 6.3 Bodies (`readBody` 299-314, `readJson` 316-322)

- `Content-Length` > 8 MiB -> 413 `too_large` `The request body is larger than 8 MB.` at once (body drained, not read);
  otherwise count streamed bytes and fail the same way past 8 MiB. The 413 response carries `Connection: close`.
- Body decoded UTF-8. `JSON.parse` failure -> 400 `bad_request` `The request body is not valid JSON.`; parsed value not
  an object (array, null, number, string) -> 400 `bad_request` `The request body must be a JSON object.`

### 6.4 `redact(text)` (279-284)

Applied to every JSON response body and every NDJSON line after serialisation: each configured key (`ANTHROPIC_API_KEY`,
`OLLAMA_API_KEY`) of length >= 8 that occurs in the text is replaced by `…`. (Only the raw form is matched; a key with
`"` or `\` appears JSON-escaped and would not be caught: improve in Python by also replacing the escaped form.) Python
must also redact anything it persists (job error messages in queue/project files) and log lines.

### 6.5 JSON responses (`sendJson` 286-296)

Headers: `Content-Type: application/json; charset=utf-8`, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`,
`Content-Length`, plus extras. Error body: `{"error": {"code": "...", "message": "..."}}`.

### 6.6 `serveIndex` (1030-1044)

Reads `index.html` from disk on each request (edits show on reload). Missing -> 404 JSON `not_found`
`index.html was not found next to server.mjs (${INDEX_FILE}).` Headers (tested exactly):
`Content-Type: text/html; charset=utf-8`, `Content-Length`, `Cache-Control: no-cache`, `X-Content-Type-Options: nosniff`,
`Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`, `Content-Security-Policy:` the CSP below. HEAD sends headers
only.

CSP (one line, exact):
`default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'`
(the page loads the Overpass font from Google Fonts, index.html 8-10; everything else is inline). If the Python page is
split into several files, serve them from an explicit allow-list, same headers.

### 6.7 `onRequest` (1081-1090)

Any exception from a handler: headers already sent (e.g. stream open) -> destroy the socket; `HttpError` -> its status,
code, message (413 adds `Connection: close`); anything else -> log, 500 `internal` `Internal error: ${message}`.

### 6.8 Routes (`API_ROUTES`, 1005-1011)

| Path | Method | Handler |
|---|---|---|
| `/api/config` | GET | `handleConfig` |
| `/api/models` | GET | `handleModels` |
| `/api/test` | POST | `handleTest` |
| `/api/llm` | POST | `handleLlm` |
| `/api/settings` | POST | `handleSettings` |

#### 6.8.1 `GET /api/config[?probe=1]` (996-1003)

`probe=1`: start fresh probes of both providers (reusing any started at/after now) and wait for both; else
`refreshStaleProbes()` (background) and answer at once. 200 with `configPayload()` (section 12.2).

#### 6.8.2 `GET /api/models?provider=anthropic|ollama` (983-994)

Bad/missing provider -> 400 `bad_request` `"provider" must be "anthropic" or "ollama".` Then `refreshConfig()`; list
models (section 12.3). Success -> 200 `{models: [...]}`. Failure -> 200 `{models: [], error: message}` (anthropic error
mapped through `anthropicError(e, cfg.anthropic)` with no model, so a 404 reads "Check ANTHROPIC_BASE_URL").
Anthropic items are exactly `{id, name}`; Ollama items `{id, name, size, family, params}`.

#### 6.8.3 `POST /api/test {provider}` (964-981)

Body via `readJson`; bad provider -> 400 (same message). Fresh probe (`since = now`), then:
- Ollama ready: `Connected to Ollama${version ? ' ' + version : ''} at ${host}, with ${n} model${n === 1 ? '' : 's'} installed.` +
  (no model: ` Choose a model in Engine settings.` | installed (`m === model || m === model + ':latest'`):
  ` "${model}" is ready.` | else ` "${model}" is not installed. Pull it with: ollama pull ${model}`)
- Claude ready: ``Connected to the Claude API${baseUrl ? ` at ${baseUrl}` : ''}, using ${apiKey ? `the API key ending ${last4}` : 'credentials from your environment or `ant auth login`'}.``
- not ready: the probe's error.
Response 200 `{ok: !!ready, message, models}` where `models` = Ollama names, always `[]` for anthropic (its probe
lists one model only, which would replace the page's full list).

#### 6.8.4 `POST /api/settings` (892-962)

Body: `{anthropic?: {apiKey?, clearKey?, model?, effort?, baseUrl?}, ollama?: {host?, model?, apiKey?, clearKey?, numCtx?, concurrency?}}`.
Unknown fields ignored. Validation (`validateSettings`), all failures 400 `bad_request`, checked in this order:
1. Any string anywhere in the body (recursively, unknown fields included) containing `\r`, `\n` or `\0` ->
   `Values may not contain line breaks or NUL characters.`
2. `anthropic` present and not an object -> `"anthropic" must be an object.`; same for `ollama` (`{ollama: 'x'}`,
   `{anthropic: null}` are rejected).
3. anthropic: key, then model, effort, baseUrl. ollama: host, model, key, numCtx, concurrency.
   - key(section, ENV_KEY, name): `clearKey` present and not boolean -> `"${name}.clearKey" must be true or false.`;
     `clearKey` true with a truthy `apiKey` -> `Send either "${name}.apiKey" or "${name}.clearKey", not both.`;
     `clearKey` true -> set `''`; `apiKey` undefined/null/`''` -> unchanged; else must be a string matching `KEY_RE`
     (not trimmed) -> `"${name}.apiKey" must be 8 to 400 printable characters with no spaces.`
   - model: must be a string (`"${name}" must be a string.`), trimmed, `MODEL_RE` (`"${name}" is not a valid model name.`);
     `''` allowed (Claude: falls back to default; Ollama: clears the model).
   - effort: must be exactly one of `''` and EFFORTS (no trim, case-sensitive) ->
     `"anthropic.effort" must be one of: low, medium, high, xhigh, max, or empty.`
   - baseUrl (empty allowed) / host (empty not allowed): string, trimmed; must parse as a URL with protocol `http:` or
     `https:` and a hostname -> else `"${name}" must be an http:// or https:// URL.`; user name or password ->
     `"${name}" may not contain a user name or password.`; stored as the trimmed string with trailing `/`s removed (not
     normalised).
   - numCtx 1024..1048576, concurrency 1..8: a JS integer, or a string of digits only (trimmed) -> stored as
     `String(n)`; else `"${name}" must be a whole number from ${lo} to ${hi}.` (2048.5, booleans, `'1e3'` rejected).
Names used in messages: `anthropic.model`, `anthropic.baseUrl`, `ollama.host`, `ollama.model`, `ollama.numCtx`,
`ollama.concurrency`, and `anthropic`/`ollama` for keys. Env keys written: `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`,
`ANTHROPIC_EFFORT`, `ANTHROPIC_BASE_URL`, `OLLAMA_HOST`, `OLLAMA_MODEL`, `OLLAMA_API_KEY`, `OLLAMA_NUM_CTX`,
`OLLAMA_CONCURRENCY`. Not settable over HTTP: PORT, HOST, ALLOWED_HOSTS, ANTHROPIC_MAX_TOKENS, ANTHROPIC_CONCURRENCY,
OLLAMA_KEEP_ALIVE, OLLAMA_IDLE_TIMEOUT_SEC.

`handleSettings`: `since = now` (taken BEFORE writing); if there are updates -> `writeEnvFile` (failure -> 500
`write_failed` `Could not write ${envPath}: ${message}`); `refreshConfig(true)` (reprobes providers whose connection
fingerprint changed); then wait for a fresh probe of BOTH providers (probes started at/after `since` are reused, so a
reprobe from step 2 counts); 200 `configPayload()`. A rejected request never touches the file. The key never appears in
the response (only `keyHint`).

## 7. `/api/llm` and the LLM event protocol

### 7.1 Request (`validateJob`, 856-865)

Body `{provider, model?, prompt, system?, schema?, deep?}`; 400 `bad_request` messages:
- provider not in PROVIDERS -> `"provider" must be "anthropic" or "ollama".`
- model not undefined/null and (not a string or not `MODEL_RE`) -> `"model" must be a model name of up to 120 characters.`
- prompt not a string or blank after trim -> `"prompt" must be a non-empty string.`
- system not undefined/null and not a string -> `"system" must be a string.`
- schema not undefined/null and not an object -> `"schema" must be a JSON Schema object.`
- deep not undefined/null and not boolean -> `"deep" must be true or false.`
Normalised job: `{provider, model: model || '', prompt, system: system || '', schema: schema || null, deep: !!deep}`.
The page never sends `system` (llm.md 8.1).

### 7.2 Flow (`handleLlm`, 867-890)

1. Validate (400/413 are plain HTTP errors, before any stream).
2. `refreshConfig()`; open the stream: HTTP 200 with `Content-Type: application/x-ndjson; charset=utf-8`,
   `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, `X-Accel-Buffering: no`; headers flushed at once;
   `TCP_NODELAY`. From here every outcome is an NDJSON line.
3. Ollama with neither `job.model` nor `OLLAMA_MODEL` -> error line `model_not_found` `Choose an Ollama model in Engine settings.`
4. Acquire the provider semaphore; while waiting send `{type:'queued', ahead}` whenever `ahead` changes (nothing if a
   slot is free at once).
5. `refreshConfig()` again (settings may have changed while queued); run the provider with that config.
6. Success -> `{type:'done', ...result}`; release the slot.
7. Errors: `LlmError` -> `{type:'error', code, message}` plus `status` only when set; any other exception -> code
   `api_error`, message `Unexpected error: ${message}` (logged).
8. Always end the stream (stop ping timer, forget the abort controller).

### 7.3 Lines (all objects, one per line, `\n`-terminated, redacted)

| type | Fields | When |
|---|---|---|
| `queued` | `ahead` (int >= 1) | waiting for a slot; each time the count changes |
| `start` | `provider`, `model` (exactly these 3 keys; test deep-equals) | Claude: after the effort-capability lookup, just before the stream; Ollama: before the first fetch |
| `progress` | `chars` (cumulative output characters), `phase` (`'thinking'` or `'writing'`) | throttled: sent if the phase changed or >= 500 ms since the last progress line |
| `retry` | `attempt` (1-based), `waitMs` (rounded int), `message` | a provider-level retry, ONLY while `chars === 0` (no output streamed yet) |
| `ping` | | when nothing was written for >= 10 s (timer checks every 1 s) |
| `done` | `text`, `usage: {input, output}`, `stopReason`, `model`, `warning?` | success; `warning` key absent unless set (test asserts `undefined`) |
| `error` | `code`, `message`, `status?` | failure |

`openStream` (394-445) helpers: `send(obj)` (no-op after end or when the socket is gone), `start(provider, model)`,
`progress(phase)`, `addChars(n, phase='writing')` (adds then calls `progress`), `retry(attempt, waitMs, message)`,
`end()`. The client going away (response `close` or socket `close`; also if already destroyed) aborts the call unless
the stream already finished; the socket listener is removed at end (keep-alive sockets are reused).

Python mapping: an `EventSink` object with the same methods and an abort/cancel token; the job runner's sink updates
the job record (`llm.md` 8.2: queued -> `ctx.sub(...)`, start -> `ctx.started`, progress -> `ctx.chars`, retry ->
`ctx.sub(...)`); the optional `/api/llm` route's sink writes NDJSON.

## 8. Concurrency (`Semaphore`, 345-383)

- FIFO queue; `limit()` is a function read each time (live from config).
- `acquire(signal, onQueued)`: already aborted -> raise `cancelled`; enqueue; `pump()`. Resolves with an idempotent
  `release()` (second call does nothing) which decrements `active` and pumps.
- `pump()`: while queue non-empty and `active < limit()`: dequeue, detach its abort listener, `active++`, grant. Then
  `notify()`.
- `notify()`: `over = max(0, active - limit())`; for each waiter at index i: `ahead = over + i + 1`; call
  `onQueued(ahead)` only if it differs from the waiter's last value (initial -1).
- Abort while waiting: remove from the queue, `notify()` the rest, raise `cancelled` (`The request was cancelled.`).
- `pump()` is also run by every `refreshConfig()` so a raised limit frees waiters at once.
- Test: with `OLLAMA_CONCURRENCY=1`, second call's first line is `{type:'queued', ahead:1}` then `start` ... `done`; the
  first call has no `queued` line.

## 9. Shared helpers

### 9.1 Errors

`HttpError(status, code, message)` -> JSON response. `LlmError(code, message, status?)` -> event `error`; `status` (the
provider's HTTP status) is kept only when truthy. The page does not retry `api_error` with a status < 500 other than
408/409 (index.html 2424; `queue.md` 9.1).

### 9.2 `sleep(ms, signal)` (324-329)

Resolves after `ms`; rejects with `LlmError('cancelled', 'The request was cancelled.')` if aborted before or during.

### 9.3 `retryAfterMs(headers)` (331-340)

1. `parseFloat(retry-after-ms)` > 0 -> that.
2. `retry-after` missing -> null.
3. `parseFloat(retry-after)` not NaN -> seconds * 1000 (JS parseFloat: leading number of the string, so `1.5x` -> 1500;
   `0` or negative values are returned as is, giving an immediate retry).
4. Else HTTP date: ms until then if > 0, else null.

## 10. Claude API calls

### 10.1 Client (`anthropicClient`, 484-495)

One client per `apiKey + '\0' + baseUrl`, options `maxRetries: 4`, `timeout: 30 min`, `middleware: [retryNotice]`;
`apiKey` passed only if set (otherwise the SDK looks for an `ant auth login` profile / its own env vars); `baseURL`
passed only if set. Cache cleared when the anthropic fingerprint changes, on `CredentialsError`, and on a 401 when no key
is set (so a new `ant auth login` is picked up). Construction failure in `runAnthropic` (560-561): key set ->
`api_error` `Could not set up the Claude API client: ${message}`, else `no_key` NO_KEY.

Python: `anthropic.AsyncAnthropic(api_key=..., base_url=..., max_retries=4, timeout=1800.0, middleware=[...])` (sync
`Anthropic` also has middleware). Python SDK reads profiles from `ANTHROPIC_CONFIG_DIR` or `~/.config/anthropic` (not
`XDG_CONFIG_HOME`).

### 10.2 Retry notices (`retryNotice`, 456-480)

SDK middleware, runs once per HTTP attempt, only inside an LLM call's context (`llmContext.run` around the stream call,
577-580; the effort lookup and probes run outside it, so they never notify).
- `attempt` = SDK retry count of this attempt (Node: header `x-stainless-retry-count`; Python: `request.retries_taken`,
  verified that the header is NOT visible in Python middleware). `more = attempt < 4`. `backoff = min(500 * 2^attempt, 8000)`.
- Transport failure (no response) and `more` and not aborted -> `onRetry(attempt + 1, backoff, 'Could not reach the Claude API. Retrying.')`, re-raise.
- Response not OK and `more`: retryable if `x-should-retry` is `'true'`, or it is not `'false'` and status is 408,
  409, 429 or >= 500. Then `onRetry(attempt + 1, retryAfterMs(headers) ?? backoff, why + ' Retrying.')` with `why` =
  429: `The Claude API rate limit was reached.`; 529: `Claude is overloaded.`; else `The Claude API answered HTTP ${status}.`
- `onRetry` is the sink's `retry` (only reported while no output was streamed).

### 10.3 Request construction (`runAnthropic`, 555-580)

- `model = job.model || ANTHROPIC_MODEL`.
- `want = job.deep ? bumpEffort(cfg.effort) : cfg.effort`; `effort = want ? fitEffort(want, await effortCapsFor(...)) : want`
  (no capability lookup when `want` is `''`).
- params: `{model, max_tokens: ANTHROPIC_MAX_TOKENS, messages: [{role:'user', content: prompt}]}`; `system` only if
  non-empty; `output_config` only if non-empty: `effort` if set, `format: {type:'json_schema', schema}` if a schema was
  given. Never `temperature`, `top_p`, `top_k`, `thinking` (current models reject sampling params; thinking is adaptive
  by default).
- `FALLBACK_MODELS.test(model)` -> `client.beta.messages.stream({...params, betas: [FALLBACK_BETA], fallbacks: 'default'})`
  (betas travel as the `anthropic-beta` header, not in the body; `fallbacks: 'default'` in the body: if the model
  declines for policy reasons, the API reruns on its default fallback model). Else `client.messages.stream(params)`.
  Both with the abort signal. Always streaming.
- Stream events: `content_block_start` with block type `thinking`/`redacted_thinking` -> `progress('thinking')`; type
  `text` -> `progress('writing')`; each text delta -> `addChars(len(delta), 'writing')`.
  Python: iterate the `MessageStream`; raw `content_block_start` events and `text` events (`event.text` is the delta)
  are both yielded; then `get_final_message()`.

### 10.4 Effort (`bumpEffort` 146-150, `effortCapsFor` 535-546, `fitEffort` 548-553)

- `bumpEffort('')`/undefined -> `'high'`; known level -> next level, `max` stays `max`; unknown -> unchanged.
- `effortCapsFor(client, model)`: cached per model id (cache is global, NOT cleared when key/base URL change). On miss:
  `client.models.retrieve(model, {timeout: 10 s, maxRetries: 1, signal})`; cache `capabilities.effort` or null. On error:
  404 -> cache null (a proxy without this endpoint is asked once); other errors -> not cached, return null.
- `fitEffort(effort, caps)`: `!effort || !caps` -> effort unchanged; `!caps.supported` -> `''`; else from the asked level
  downwards, the first level `L` with `caps[L] && caps[L].supported` -> `L`; none -> `''`. Unknown level -> `''`.
  Tests: noX = `{supported:true, low/medium/high/max:{supported:true}, xhigh:null}`: `fitEffort('xhigh', noX) = 'high'`,
  `fitEffort('max', noX) = 'max'`, `fitEffort('high', {supported:false}) = ''`, `fitEffort('xhigh', null) = 'xhigh'`,
  `fitEffort('', noX) = ''`. Python: caps is a pydantic `EffortCapability` (`xhigh: Optional`) - convert with
  `model_dump()` or use `getattr`.

### 10.5 Result and stop reasons (589-610)

`finalMessage()` errors -> `anthropicError(e, cfg.anthropic, model)`. Then, before reading content:
- `refusal` -> `refused` `Claude declined this request${category ? ` (category: ${category})` : ''}. Try rephrasing the text, or use another engine.` (`stop_details.category`)
- `max_tokens` -> `truncated` `Claude's reply hit the ${maxTokens}-token output limit before it finished. Raise ANTHROPIC_MAX_TOKENS in .env, or analyse a shorter text.`
- `model_context_window_exceeded` -> `truncated` `The text and the reply together filled ${model}'s context window, so the reply was cut off. Choose a model with a larger context window, or analyse a shorter text.`
- otherwise: `{text: join of all text blocks, usage: {input: input_tokens ?? 0, output: output_tokens ?? 0}, stopReason: stop_reason, model: msg.model || model}` (no `warning` for Claude).

### 10.6 Error mapping (`anthropicError`, 500-531), most specific first

`detail = String(e.apiMessage || e.message || e).slice(0, 400)` (Python: `e.api_message or e.message or str(e)`).

| Exception | code | message | status |
|---|---|---|---|
| already `LlmError` | as is | | |
| `CredentialsError` (Python: also the `TypeError` "Could not resolve authentication method", risk 8) | `no_key` | NO_KEY (clears client cache) | |
| `AuthenticationError` (401) | `auth` | key set: `The Claude API rejected the API key (HTTP 401). Check ANTHROPIC_API_KEY in Engine settings.`; no key: ``The Claude API rejected the saved sign-in (HTTP 401). Run `ant auth login` again, or add an API key in Engine settings.`` (clears cache) | |
| `PermissionDeniedError` (403) | `auth` | `This API key is not allowed to do that (HTTP 403): ${detail}` | |
| `NotFoundError` (404) | `model_not_found` | with model: `The Claude API has no model "${model}" for this key. Choose another model in Engine settings.`; without: `The Claude API answered "not found" (HTTP 404). Check ANTHROPIC_BASE_URL.` | |
| `RateLimitError` (429) | `rate_limited` | `The Claude API rate limit was reached and retries ran out. Wait a minute and try again, or lower ANTHROPIC_CONCURRENCY.` | |
| `OverloadedError` or any APIError with status 529 | `overloaded` | `Claude is overloaded right now and retries ran out. Try again in a few minutes.` | |
| `BadRequestError` (400) | `bad_request` | `The Claude API rejected the request: ${detail}` | |
| `ContentTooLargeError` (413) | `bad_request` | `The text is too large for the Claude API (HTTP 413). Shorten it and try again.` | |
| `APIConnectionTimeoutError` (Python `APITimeoutError`) | `timeout` | `The Claude API did not answer in time. Try again.` | |
| `APIUserAbortError` (Python: our own cancel) | `cancelled` | `The request was cancelled.` | |
| `APIConnectionError` | `unreachable` | base URL set: `Can't reach the Claude API at ${baseUrl}. Check ANTHROPIC_BASE_URL and your connection.`; else `Can't reach the Claude API. Check your internet connection.` | |
| `PaymentRequiredError` (402) | `api_error` | `The Claude API reports a billing problem (HTTP 402): ${detail}` | 402 |
| other `APIError` | `api_error` | `The Claude API returned an error${status ? ` (HTTP ${status})` : ''}: ${detail}` | status |
| anything else | `api_error` | `The Claude API call failed: ${detail}` | |

NO_KEY (497): ``No ANTHROPIC_API_KEY in .env, and no `ant auth login` sign-in was found. Add an API key in Engine settings.``

## 11. Ollama calls

### 11.1 `normalizeOllamaHost(raw)` (134-143)

`s = trim(raw) || DEFAULTS.OLLAMA_HOST`; has a scheme if `/^[a-z][a-z0-9+.-]*:\/\//i`; parse WHATWG URL (`'http://' + s`
when no scheme; parse failure -> `s` minus trailing `/`s); no scheme and no port -> port `11434`; hostname `0.0.0.0` ->
`127.0.0.1`; `[::]` -> `[::1]`; return `(origin + pathname)` minus trailing `/`s (userinfo, query, hash dropped; host
lowercased; default ports dropped). Edge results (real code):

| Input | Output |
|---|---|
| `''`, `'  '` | `http://127.0.0.1:11434` |
| `0.0.0.0` | `http://127.0.0.1:11434` |
| `0.0.0.0:11500` | `http://127.0.0.1:11500` |
| `myhost:8080` | `http://myhost:8080` |
| `myhost:80` | `http://myhost:11434` (default port 80 is dropped by the URL parser, then 11434 added) |
| `http://myhost:80` | `http://myhost` |
| `https://x:443` | `https://x` |
| `localhost` | `http://localhost:11434` |
| `[::]`, `[::]:9000`, `http://[::]:11434/` | `http://[::1]:11434`, `http://[::1]:9000`, `http://[::1]:11434` |
| `http://user:pw@h:1/p/?q=1#x` | `http://h:1/p` |
| `HTTP://Ollama.Example.COM/api/` | `http://ollama.example.com/api` |
| `127.1` | `http://127.0.0.1:11434` |
| `ollama.com/` | `http://ollama.com:11434` |
| `https://ollama.com/` | `https://ollama.com` |
| `bad host name` | `bad host name` |
| `http://` | `http:` |

### 11.2 Headers

`Authorization: Bearer ${OLLAMA_API_KEY}` on every Ollama request (probe, tags, chat) only when a key is set (test
asserts no header without a key); `Content-Type: application/json` on chat.

### 11.3 Error text (`errorDetail` 632-636, `ollamaHttpError` 638-647)

`errorDetail(res)`: body text; if JSON with `error`: string -> it, object -> `error.message || JSON.stringify(error)`,
cut to 300 chars; else trimmed text cut to 300.
`ollamaHttpError(status, detail, o, model)`, first match wins:
1. model given and (status 404 or detail matches `/model .*not found/i`) -> `model_not_found` `Ollama has no model "${model}". Pull it with: ollama pull ${model}`
2. 401/403 -> `auth` `Ollama at ${host} refused the request (HTTP ${status}). Check OLLAMA_API_KEY in Engine settings.`
3. 400 -> `bad_request` `Ollama rejected the request: ${detail || 'HTTP 400'}`
4. 429 -> `rate_limited` `Ollama is limiting requests. Wait a little and try again.`
5. 503 -> `overloaded` `Ollama is busy with other requests. Try again shortly, or lower OLLAMA_CONCURRENCY.`
6. else -> `api_error` `Ollama at ${host} answered HTTP ${status}${detail ? `: ${detail}` : ''}.` with `status`.

### 11.4 `ollamaGet(o, path, timeoutMs)` (650-660)

GET `host + path` with the timeout. Timeout -> `timeout` `Ollama at ${host} did not answer within ${timeoutMs / 1000} seconds.`;
other network failure -> `unreachable` `Can't reach Ollama at ${host}. Is it running? Start it with: ollama serve`;
not OK -> `ollamaHttpError(status, detail, o, null)`; body not JSON -> `api_error` `${host} answered, but not like Ollama does. Check OLLAMA_HOST.`

### 11.5 `runOllama(job, cfg, out)` (686-788)

Request: `POST ${host}/api/chat`, body (this key order):
`{model, messages, stream: true, format: job.schema || 'json', options: {num_ctx: OLLAMA_NUM_CTX, temperature: 0.2}, keep_alive: OLLAMA_KEEP_ALIVE}`
where `model = job.model || OLLAMA_MODEL` and `messages` = optional `{role:'system', content: system}` then
`{role:'user', content: prompt}`. `out.start('ollama', model)` before the first request.

Cancellation and idle timeout: own abort controller, aborted when the caller cancels, or when Ollama sends nothing for
`idleTimeoutMs` (timer `kick()` armed before each attempt and re-armed on every received chunk, so it covers connect,
waiting for headers and gaps between chunks; `idleTimeoutMs = 0` disables it).

Retries (712-730): on a non-OK response read `detail` and `ra = retryAfterMs(headers)`; if status is 429 or 503 and
`attempt < 2` and NOT `ra > 60000` -> `waitMs = ra ?? [2000, 5000][attempt]`; `retry(attempt + 1, waitMs,
429 ? 'Ollama is limiting requests. Retrying.' : 'Ollama is busy. Retrying.')`; stop the idle timer during the wait;
cancellable sleep; try again. Longer waits are left to the job queue's backoff (the semaphore slot is held while
waiting here). Otherwise throw `ollamaHttpError(status, detail, o, model)`.

Reading the NDJSON reply (733-761): decode UTF-8 incrementally; split on `\n`; trim; skip empty; per line:
- not JSON -> ignored;
- `obj.error` -> `api_error` `Ollama reported an error: ${String(error).slice(0, 300)}`;
- `message.thinking` non-empty -> `progress('thinking')`;
- `message.content` non-empty -> append to `content`, mark output received; phase = `thinking` if the last `<think>` in
  the accumulated content is after the last `</think>`, else `writing`; `addChars(len, phase)`;
- `obj.done` -> `final = obj`.
A trailing line without `\n` is handled at the end. No `final` -> `api_error`
`Ollama closed the connection before the reply was complete. Try again.`

Result (765-774): `input = prompt_eval_count ?? 0`, `output = eval_count ?? 0`; `full = input >= 0.98 * numCtx`.
- `done_reason === 'length'` -> `truncated`: full: `The text filled the model's context window (num_ctx ${numCtx} tokens), so the reply was cut off. Raise OLLAMA_NUM_CTX in Engine settings, or shorten the text.`;
  else `The reply was cut off before it finished (num_ctx ${numCtx} tokens). Raise OLLAMA_NUM_CTX in Engine settings, or shorten the text.`
- else `{text: stripThink(content).trim(), usage: {input, output}, stopReason: done_reason || 'stop', model: final.model || model}`
  plus, when `full`, `warning: `The prompt used ${input} of ${numCtx} context tokens, so Ollama may have cut the start of the text to fit. Raise OLLAMA_NUM_CTX in Engine settings, or shorten the text.``
  (the page turns any `warning` into error `context_full`, llm.md 8.1).

Error mapping (775-782): `LlmError` other than `cancelled` -> as is; `cancelled` not caused by the idle timer -> as is;
idle timer fired -> `timeout` `Ollama sent nothing for ${round(idleTimeoutMs / 1000)} seconds, so the request was stopped. Try a smaller model, or raise OLLAMA_IDLE_TIMEOUT_SEC.`;
caller cancelled -> `cancelled`; output already received -> `unreachable`
`The connection to Ollama at ${host} dropped in the middle of the reply. Try again.`; else `unreachable` (connect message, 11.4).
Finally: clear the timer, unlink from the caller's signal, and if not complete abort the request (stops Ollama generating).

## 12. Probes and the config payload

### 12.1 Probe state (`probes` 792-795, `probe` 802-815, `reprobe` 818-822, `refreshStaleProbes` 824-829)

Per provider: `{ready: null|true|false, error: '', checkedAt: ISO|null, checkedMs: 0, models: [], version (ollama only): '', inflight, inflightSince, gen}`.
- `probe(provider, {since = 0})`: `refreshConfig()` first (a settings change starts its own fresh probe); if an
  in-flight probe started at or after `since` -> return it; else `gen++` and start a new probe; on completion, if
  `gen` is unchanged, store its result plus `checkedAt` (ISO) and `checkedMs`; clear `inflight` when done. Use
  `since = now` for a fresh probe.
- `reprobe(provider)`: reset `ready:null, error:'', checkedAt:null, checkedMs:0, models:[], inflight:null` (+ `version:''`),
  `gen++`, `probe(provider)` (errors swallowed).
- `refreshStaleProbes()`: for each provider with no in-flight probe and (never checked or checked > 60 s ago), start a
  background probe.
- `probeAnthropic(cfg)` (613-620): `models.list({limit: 1}, {timeout: 10 s, maxRetries: 0})` -> `{ready: true, error: '', models: [ids]}`;
  failure -> `{ready: false, error: anthropicError(e, cfg.anthropic).message, models: []}`.
- `probeOllama(cfg)` (662-674): in parallel `GET /api/version` (5 s, failure tolerated) and `GET /api/tags` (5 s) ->
  `{ready: true, error: '', version: String(version || ''), models: [name || model for each, non-empty]}`; tags failure
  -> `{ready: false, error: message, version: '', models: []}`.

### 12.2 `configPayload()` (831-852) - shape (key order kept)

```
{ app: 'canon-beat-mapper', version: 1,
  envFile: { path: <absolute env path>, exists: bool, writable: bool },
  anthropic: { keySet: bool, keyHint: '…' + last 4 chars | '', model, effort ('' allowed), baseUrlCustom: bool,
               ready: true|false|null, error: string, checkedAt: ISO|null },
  ollama: { host, model, numCtx, keySet: bool, concurrency, ready, error, models: [names], version, checkedAt },
  overridden: [KNOWN_KEYS set in the shell, DEFAULTS order] }
```
Never the keys themselves. `app` is the page's server-identity check (index.html 1195, 3025).

### 12.3 Model lists

- Claude (`listAnthropicModels`, 622-625): `models.list({limit: 100}, {timeout: 15 s, maxRetries: 1})` -> first page only,
  `[{id, name: display_name || id}]`.
- Ollama (`listOllamaModels`, 676-682): `/api/tags` (5 s) -> `[{id: name || model, name: name || model, size: size ?? 0, family: details.family || '', params: details.parameter_size || ''}]`.

## 13. Error codes (complete vocabulary of this area)

HTTP JSON errors: `bad_request` 400, `forbidden` 403, `not_found` 404, `method_not_allowed` 405, `too_large` 413,
`write_failed` 500, `internal` 500.
LLM errors (`LlmError` codes): `cancelled`, `no_key`, `auth`, `model_not_found`, `rate_limited`, `overloaded`,
`bad_request`, `timeout`, `unreachable`, `api_error` (may carry `status`), `refused`, `truncated`.
Page-side codes built on these (owned by llm.md / queue.md): `context_full` (from `done.warning`), `invalid_json`,
`unreachable` for a lost local-server connection, and the page's `TRANSIENT` set `rate_limited, overloaded, timeout,
unreachable, api_error` (index.html 1267). In Python the queue reads `LlmError.code`/`status` directly.

## 14. Page code that consumes this server (reference; owned by other specs)

| Page name | index.html lines | Uses | Python fate (other spec) |
|---|---|---|---|
| `srvFetch` | 1188 | adds `x-cbm: 1`, `cache: no-store`, JSON content type | page keeps it for all calls |
| `probeServer(deep)` | 1189-1200 | `GET /api/config[?probe=1]` (8 s / 25 s timeouts), checks `app` | page (llm.md, dialogs.md) |
| `engState`, `engUsable`, `engDefOK`, `srvDefModel` | 1201-1220 | `anthropic.ready/keySet/model`, `ollama.ready/model` | see llm.md 3.2 |
| `modelList(e)` | 1222-1230 | `GET /api/models` (12 s timeout) | page |
| `engLimits` | 1235-1243 | `ollama.numCtx` | python (sizing moves to Python) |
| `serverLLM`, `llmJSON` | 1276-1329 | `POST /api/llm` stream | python (`call_model`, llm.md 8-9) |
| `errMsg`, `runJob` retry policy | 2276-2308, 2411-2434 | error codes and `status` | python (queue.md 9) |
| Engines dialog (`openEngDlg`, `renderEngBody`, `updEngStatus`, `engChanges`, `saveEngines`, `testEngine`) | 2936-3045 | `/api/config`, `/api/settings`, `/api/test`, `/api/models` | page (dialogs.md 7) |

Notes from the consumers: the page's Effort select cannot choose `''` (it shows `a.effort || 'high'`); the page's
context-size input has `min=2048` while the server accepts 1024; after a successful save the page calls
`probeServer(true)` again although `/api/settings` already waited for fresh probes.

## 15. Tests (`test/server.test.mjs`)

### 15.1 Harness

- `request(port, method, path, {headers, body, cbm=true})`: sends `X-CBM: 1` unless `cbm:false`; JSON-encodes non-string
  bodies with `Content-Type: application/json` and `Content-Length`; resolves `{status, headers, text, json}` (json
  undefined if not JSON); a socket error after the response arrived is ignored.
- `llm(port, body, onLine)`: POST `/api/llm`, parses NDJSON lines as they arrive, calls `onLine(line, req)` (a test can
  destroy the request from there); resolves `{status, headers, lines, last}` on end or close; an error after the test
  destroyed the request resolves `{lines: [], aborted: true}`.
- `startServer(envFile, extraEnv)`: free port; child env = parent env minus `/^(ANTHROPIC_|OLLAMA_)/`, `PORT`, `HOST`,
  `ALLOWED_HOSTS`, `NODE_TEST_CONTEXT`; `XDG_CONFIG_HOME = <tmp>/xdg` so no `ant auth login` profile is found (Python:
  set `ANTHROPIC_CONFIG_DIR` to an empty tmp folder instead, and keep `HOME` out of reach if needed); then `extraEnv`;
  spawn `node server.mjs --port <p> --env <file>`; collect stdout+stderr; poll `GET /api/config` every 100 ms until 200,
  15 s deadline, fail if the child exits early. `stop()` = SIGTERM and wait for exit.
- Tests run sequentially in file order against one shared server; several tests change settings and restore them.

### 15.2 Fixture (`before`, 125-143)

Mock Ollama and mock Claude on free ports; tmp dir; `.env` (mode 0644):
```
# Canon Beat Mapper test settings
# a comment that must survive
FOO=bar # an unknown key with a comment

ANTHROPIC_BASE_URL=<mock claude url>
ANTHROPIC_API_KEY=test-key
export OLLAMA_HOST=<mock ollama url>
OLLAMA_MODEL=mock-llm:1b
UNRELATED="keep me"
```
(lines joined with `\n`, the array ends with `''`, so the file ends with a single `\n` after `UNRELATED="keep me"`;
there is one blank line after the `FOO=` line.)

### 15.3 The 19 tests

1. `.env parser reads back what the writer writes` (158-167): values `plain`, `with space`, `hash#inside`, `say "hi"`,
   `it's`, `back\slash`, `mix "a" #b \c 'd'`, `''`, `a=b`, ``!#$%&()*+,-./:;<=>?@[]^_`{|}~`` as K0..K9 written by
   `updateEnvText('# header\nexport K0=old # note\nOTHER=1\n', ...)` parse back exactly (plus `OTHER: '1'`); text starts
   `# header\nexport K0=plain # note\nOTHER=1\n`; `parseEnv("A='single # quoted'\nB=x # comment\n  export C = \"q\\\"\" # c\nD=\nE= # only a comment\n")`
   = `{A:'single # quoted', B:'x', C:'q"', D:'', E:''}`; `formatEnvValue('simple-value') === 'simple-value'`.
2. `helpers: Ollama host normalisation and effort bump` (169-181): four `normalizeOllamaHost` cases (table 11.1);
   `bumpEffort` over EFFORTS = `medium, high, xhigh, max, max`; the five `fitEffort` cases (10.4).
3. `fake LLM: parts, consolidation, alignment and windowed beats` (183-201): part 2 of 3 covering 33%-66% -> 9 events,
   all `pos` in [33, 66], first four weights `minor, minor, detail, major`, characters include Romeo and Juliet;
   consolidation over `e1..e4` -> `major = ['e3']`; alignment listing (OC1, OC2, O1, O2 / FC1, F1, F2, F3) -> `charMap
   [{canon:'OC1', fic:'FC1'}]`, beats `[F1,O1,same], [F2,O2,altered], [F3,null,new]`, `omitted []`; listing + `Reply with
   ONLY the beats array.` -> keys exactly `['beats']`; `'hello'` -> `{ok:true}`.
4. `GET /api/config reports settings and probes, and never the key` (205-228): `?probe=1` 200, `cache-control: no-store`,
   `app`, `version 1`, `envFile` deep-equals `{path: envFile, exists: true, writable: true}`, `keyHint` ends with `-key`,
   `keySet`, model `claude-opus-5-5`, effort `high`, `baseUrlCustom`, both `ready === true`, `ollama.host === mock url`,
   model `mock-llm:1b`, `numCtx 16384`, version `0.5.7-mock`, models `['mock-llm:1b', 'mock-llm:8b']`, both `checkedAt`,
   `overridden []`, response text has no key.
5. `guards: Host, X-CBM, Origin, Sec-Fetch-Site, OPTIONS, unknown paths` (230-249): Host `evil.example:<p>` -> 403;
   `GET /` with Host `evil.example` -> 403; Host `localhost:<p>` -> 200; no X-CBM -> 403; Origin `http://evil.example`
   -> 403 with code `forbidden`; Origin `http://127.0.0.1:<p>` -> 200; `Sec-Fetch-Site: cross-site` -> 403,
   `same-origin` -> 200; `OPTIONS /api/llm` -> 403; `/.env` -> 404 without the key; `/server.mjs` -> 404 (Python: also
   the Python source files); `/api/nope` -> 404; `GET /api/llm` -> 405.
6. `GET / serves index.html with the security headers` (251-263): `/` and `/index.html` without X-CBM: 200, exact
   content type, CSP, `X-Frame-Options DENY`, nosniff, `Referrer-Policy no-referrer`, `Cache-Control no-cache`, body has `<html`.
7. `bodies over 8 MB get 413; invalid /api/llm bodies get 400` (265-275): 9 MiB prompt -> 413 `too_large`; bodies
   `{provider:'nope', prompt:'x'}`, `{provider:'ollama'}`, `{provider:'ollama', prompt:'x', schema:[1]}`,
   `{provider:'anthropic', prompt:'x', model:'bad model!'}` -> 400 `bad_request`; `{not json` -> 400.
8. `GET /api/models and POST /api/test` (279-296): Ollama models `[id, name, family, params]` =
   `[mock-llm:1b, mock-llm:1b, llama, 1B]`, `[mock-llm:8b, mock-llm:8b, llama, 8B]`, `size` a number; Claude models
   deep-equal `[{id:'claude-opus-5-5', name:'Claude Opus 5.5'}]`; `provider=x` -> 400; test ollama -> `ok`, message
   `/Connected to Ollama/`, models list; test anthropic -> `ok`, `models []`, no key in text.
9. `/api/llm with Ollama streams to a done line with the extracted events` (300-328): 200, NDJSON content type,
   `no-store`; first line deep-equals `{type:'start', provider:'ollama', model:'mock-llm:1b'}`; a `progress` line with
   phase `writing` and chars > 0; last `done`; `JSON.parse(text).events.length === 9`; model; `stopReason 'stop'`; usage
   input/output > 0; `warning` undefined. Request sent to Ollama: `format 'json'`, `options.num_ctx 16384`,
   `options.temperature 0.2`, `stream true`, `keep_alive '10m'`, roles `[system, user]`, no `authorization` header.
   With `schema` and `model: 'mock-llm:8b'`: `format` deep-equals the schema, model used.
10. `/api/llm with Ollama: missing model, truncation, full context, <think>, mid-stream error` (330-351):
    `missing-model` -> `model_not_found` with the exact message; `length-model` -> `truncated` matching `/OLLAMA_NUM_CTX/`;
    `full-ctx-model` -> `done` with `warning` matching `/context/`; `think-model` -> `done`, text parses to 9 events, a
    `progress` line with phase `thinking`; `error-model` -> `api_error`.
11. `/api/llm with Anthropic: schema, effort, server-side fallback; deep bumps effort` (355-395): `done`; first line
    `{type:'start', provider:'anthropic', model:'claude-opus-5-5'}`; progress `thinking` and `writing`; 9 events;
    `stopReason 'end_turn'`; model; usage > 0. Sent body: `output_config.format = {type:'json_schema', schema: SCHEMA}`,
    `output_config.effort 'high'`, `fallbacks 'default'`, header `anthropic-beta` contains the beta name, `model`,
    `max_tokens 64000`, `system 'Be terse.'`, `stream true`, and no `temperature`, `top_p`, `top_k`, `thinking`, `betas`
    keys. `deep: true` with prompt `hello` -> reply `{ok:true}`, effort `xhigh`, no `format`. Deep on
    `claude-sonnet-4-6` -> effort `high`; `claude-haiku-4-5` -> no effort; `claude-haiku-5-5` (not a fallback model) ->
    no `fallbacks`, no `anthropic-beta` header.
12. `/api/llm with Anthropic: missing model, refusal, truncation, retry` (397-415): `missing-model` -> `model_not_found`;
    `refuse-model` -> `refused` with `/cyber/`; `truncate-model` -> `truncated`; after `failNext(529)` a `retry` line with
    `attempt 1`, `waitMs > 0`, and the call ends `done`.
13. `a wrong Claude API key gives an auth error line` (417-429): settings `{anthropic:{apiKey:'wrong-key-123'}}` -> 200,
    `keyHint '…-123'`, `ready false`, no key in text; LLM call -> `error` `auth`, key not in any line; restoring the key
    -> `ready true`.
14. `pointing OLLAMA_HOST at a closed port gives unreachable` (431-443): settings host -> echoed, `ready false`, error
    `/ollama serve/`; LLM call -> `unreachable` with the exact connect message; restore -> `ready true`.
15. `/api/settings keeps other lines, writes 0600, validates, never echoes the key` (447-490): save Claude
    model/effort/key `sk-secret_"#key"` and Ollama model/numCtx 8192/concurrency 2 -> 200, `no-store`, values echoed,
    key absent (`sk-secret` not in text). File: starts with the three original lines + blank line, keeps
    `UNRELATED="keep me"`, `export OLLAMA_HOST=` replaced in place, `OLLAMA_MODEL=mock-llm:8b`, key parses back exactly,
    mode 0600, no `.tmp` files. 13 bad bodies -> 400 `bad_request` and the file is byte-identical:
    `{anthropic:{model:'a\nb'}}`, `{ollama:{model:'x\r'}}`, `{anthropic:{apiKey:'abc\u0000defghij'}}`,
    `{anthropic:{apiKey:'short'}}`, `{anthropic:{apiKey:'has a space'}}`, `{anthropic:{effort:'extreme'}}`,
    `{anthropic:{baseUrl:'ftp://x'}}`, `{ollama:{host:'not a url'}}`, `{ollama:{numCtx:10}}`, `{ollama:{numCtx:2048.5}}`,
    `{ollama:{concurrency:9}}`, `{anthropic:{model:'bad model'}}`, `{ollama:'x'}`. `clearKey` -> `keySet false`, file has
    `\nANTHROPIC_API_KEY=\n`. Restore all.
16. `editing .env by hand is picked up on the next request` (492-501): rewrite `OLLAMA_MODEL=mock-llm:1b` -> `8b` (same
    size) -> next `/api/config` shows `8b`; restore -> `1b`.
17. `closing the client request aborts the upstream Ollama call` (505-521): mock delay 200 ms; destroy the client
    request at the first `progress` line; within 5 s the mock records `aborted: true, finished: false`.
    Python equivalent (also): cancelling a running job aborts the upstream request the same way.
18. `with OLLAMA_CONCURRENCY=1 a second call is queued` (523-540): mock delay 300 ms; start A, wait for its `start`,
    start B; B's lines begin `{type:'queued', ahead:1}`, then `start`, end `done`; A has no `queued`.
19. `without a .env file: shell variables override, no key, and settings start from .env.example` (544-593): second
    server, env file missing, shell `OLLAMA_HOST=<mock>`, `OLLAMA_NUM_CTX=4096`, `OLLAMA_IDLE_TIMEOUT_SEC=1`.
    `overridden` = `['OLLAMA_HOST', 'OLLAMA_NUM_CTX', 'OLLAMA_IDLE_TIMEOUT_SEC']` (DEFAULTS order); `envFile.exists false`;
    numCtx 4096; Ollama model `''`; Claude `keySet false`, `keyHint ''`, `ready false`, error matches
    `/No ANTHROPIC_API_KEY in \.env/`. Ollama call -> `model_not_found` `/Choose an Ollama model in Engine settings/`;
    Claude call -> `no_key`. Save `{ollama:{model:'mock-llm:1b', numCtx:8192}}` -> 200, file exists, numCtx still 4096
    (shell wins), model saved; file text contains `# Claude model ID.\nANTHROPIC_MODEL=claude-opus-5-5\n` (copied from
    `.env.example`) and `\nOLLAMA_NUM_CTX=8192\n`; mode 0600; Ollama call `done`. Mock delay 1500 ms with idle timeout 1 s
    -> `timeout` matching `/OLLAMA_IDLE_TIMEOUT_SEC/`. Output contains the running line, `Claude API: not ready`,
    `Ollama: ready`.

Python suite: same 19 cases under pytest (session/module fixture for mocks and the server, tests in file order), plus
job-level equivalents for 17 and 18 once jobs drive the provider layer.

## 16. Mocks

### 16.1 Mock Claude API (`mock-anthropic.mjs`)

`startMockAnthropic({port=0, delayMs=0, host='127.0.0.1'})` -> `{url, port, last(), requests(), setDelay(ms), failNext(status, times=1), close()}`.
`close()` destroys open sockets then closes. Auth: `x-api-key: test-key` or `Authorization: Bearer test-key` (SDK 1.x and
Python 2.18 send Bearer), else 401 `invalid x-api-key`. Errors: status + `{type:'error', error:{type, message}, request_id:'req_mock'}`,
header `request-id: req_mock`; types 400 `invalid_request_error`, 401 `authentication_error`, 403 `permission_error`,
404 `not_found_error`, 429 `rate_limit_error`, 500 `api_error`, 529 `overloaded_error`, other `api_error`.
Routes:
- `GET /v1/models` (auth) -> `{data:[{type:'model', id:'claude-opus-5-5', display_name:'Claude Opus 5.5', created_at:'2026-01-01T00:00:00Z'}], has_more:false, first_id, last_id}` (query ignored).
- `GET /v1/models/{id}` (auth) -> `{type:'model', id, display_name:id, created_at, capabilities:{effort: caps}}` for
  `claude-opus-5-5` (supported; all five levels supported), `claude-sonnet-4-6` (supported; low/medium/high/max
  supported, `xhigh: null`), `claude-haiku-4-5` (`supported:false`, every level `{supported:false}` except `xhigh: null`);
  others 404 `model: {id}`. (Level helper: not-on levels are `{supported:false}`, except xhigh which is `null`.)
- `POST /v1/messages` (any query, e.g. `?beta=true`): `requests++`; bad JSON -> 400 `invalid JSON`; record
  `last = {body, headers, query, aborted:false, finished:false}` (before auth); 401 if not authed; `failNext` queue ->
  that status `Mock failure` (one per call); model `missing-model` -> 404; `stream` not true -> 400
  `mock only supports stream: true`. Prompt = last `user` message content (string, or text blocks joined `\n`); reply
  text = compact `JSON.stringify(fakeReply(prompt))`; stop reason `refusal` for `refuse-model`, `max_tokens` for
  `truncate-model`, else `end_turn`. SSE (`text/event-stream`, `no-cache`, `request-id`), each event
  `event: <type>\ndata: <json with type>\n\n`:
  `message_start` (id `msg_mock`, model = request model, usage `input_tokens = ceil(len(prompt)/4) + 10`, output 1),
  `content_block_start` index 0 thinking (`thinking:''`, `signature:''`), `content_block_delta` `signature_delta`
  `mock-signature`, `content_block_stop` 0, `content_block_start` index 1 text, text deltas of 40 chars each (delay
  before each; refusal sends only the first 40 chars), `content_block_stop` 1, `message_delta` with `stop_reason`,
  `stop_sequence:null`, `stop_details` (refusal: `{type:'refusal', category:'cyber', explanation:'mock refusal'}`, else
  null), usage `output_tokens = ceil(len(sent)/4)`; `message_stop`. `aborted` set if the client closes before the end;
  `finished` at the end. Checks `res.destroyed` around each delay.
- anything else -> 404 `Not found: ${method} ${path}`.
Standalone: `--port` (default 0), `--delay` (default 0); prints
`Mock Claude API listening on <url>. Use ANTHROPIC_BASE_URL=<url> and ANTHROPIC_API_KEY=test-key`; closes on SIGINT/SIGTERM.

### 16.2 Mock Ollama (`mock-ollama.mjs`)

`startMockOllama({port=0, delayMs=0, host='127.0.0.1'})` -> `{url, port, last(), requests(), setDelay(ms), close()}`.
No auth checks. JSON responses `application/json; charset=utf-8`.
- `GET /api/version` -> `{version:'0.5.7-mock'}`.
- `GET /api/tags` -> models `mock-llm:1b` (size 1300000000, family llama, 1B) and `mock-llm:8b` (4900000000, llama, 8B),
  each `{name, model, modified_at:'2026-01-01T00:00:00Z', size, digest:'sha256:mock', details:{format:'gguf', family, families:[family], parameter_size, quantization_level:'Q4_0'}}`.
- `POST /api/chat`: `requests++`; bad JSON -> 400 `{error:'invalid JSON'}`; record `last = {body, headers, aborted, finished}`;
  no model -> 400 `model is required`; `missing-model` -> 404 `model "missing-model" not found, try pulling it first`.
  Prompt = last user message `String(content)`; text = (`think-model`: `<think>Mock reasoning about the story.</think>\n`
  prefix) + compact JSON of `fakeReply(prompt)`; `numCtx = options.num_ctx || 2048`; prompt tokens = `numCtx` for
  `full-ctx-model`, else `ceil(len/4) + 10`. 200 `application/x-ndjson`; each line `{model, created_at: now ISO, ...}`;
  40-char chunks `{message:{role:'assistant', content}, done:false}` with delay before each; `error-model`: at the second
  chunk send `{error:'mock failure in the middle of the reply'}` and end; then delay; final
  `{message:{role:'assistant', content:''}, done:true, done_reason: 'length' for length-model else 'stop', total_duration:1000, load_duration:10, prompt_eval_count, eval_count: ceil(len(text)/4)}`.
  Ignores `format`, `keep_alive`, `options` other than num_ctx, and `stream:false`.
- else 404 `{error:'not found'}`.
Standalone defaults: `--port 11434`, `--delay 30`; prints `Mock Ollama listening on <url> (models: mock-llm:1b, mock-llm:8b)`.

### 16.3 Fake LLM (`fake-llm.mjs`)

`fakeReply(prompt)` dispatch, in order: `/STORY TEXT:\s*<<</` -> `extraction`; contains `Consolidate them into one view`
-> `consolidation`; contains `ONLY the beats array` -> `{beats: beatsFor(p)}`; contains `FANFIC:` -> `alignment`; else
`{ok: true}`.
- `storyText(p)`: from `STORY TEXT:`, the first `<<<` after it to the LAST `>>>` in the prompt (or to the end), trimmed;
  no `<<<` -> `''`.
- `extraction(p)`: range `[lo, hi] = [0, 100]`, or the numbers of `/roughly (\d+(?:\.\d+)?)% to (\d+(?:\.\d+)?)%/` when
  `/PART (\d+) of (\d+)/` is also present. Characters: words `/\b[A-Z][a-z]+\b/` (ASCII) not in `NOT_NAMES`, counted;
  those with count >= 2 in first-seen order, at most 8 -> `{id:'c'+n, name, aliases:[], role: 1st 'protagonist', 2nd
  'antagonist', rest 'supporting', traits:['determined','curious'], motivations:['to see it through'], arc:'static'}`.
  Sentences: matches of `/[^.!?]+[.!?]*/g` containing a letter, at most 40, offset = match start + its leading whitespace.
  Event n (1-based): `id 'e'+n`, `pos = Math.round((lo + (hi-lo) * off / max(1, len(text))) * 10) / 10` (JS round half
  up), `title` = first 5 whitespace-separated words joined by space with trailing `[.!?,;:]+` removed, `summary` = first
  200 chars, `weight` = n%4==0 `major`, else n%3==0 `detail`, else `minor`; `function` = FUNCS[(n-1) % 4] (`setup`,
  `rising action`, `climax`, `resolution`); `chars` = unique ids of name words in the sentence, or `['c1']` when none and
  characters exist; `drivers` = `[{c: chars[0], why:'mock motive'}]` or `[]`; `outcome 'mock outcome'`. Top level:
  `summary` = `A story of ${count} sentences. ${first}` cut to 400 (or `An empty story.`), `logline` = first sentence cut
  to 160 (or `Nothing happens.`), `themes ['mock','test']`, characters, events.
- `consolidation(p)`: ids from lines `/^(e\d+) \|/gm`; `{summary:'Mock consolidated summary.', logline:'Mock logline.', themes:['mock'], major: ids at 1-based positions divisible by 3, characters: []}`.
- `beatsFor(p)`: `canonCount` = number of lines `/^O(\d+) \|/gm`; for each line `/^F(\d+) \|/gm` (number n, index i):
  `canon = n <= canonCount ? 'O'+n : null`, `rel = canon ? RELS[i % 3] : 'new'` (`same`, `altered`, `inverted`),
  `sim 0.7`, `note 'mock'`.
- `alignment(p)`: OC numbers `/^OC(\d+)\b/gm`, FC numbers `/^FC(\d+)\b/gm`; `charMap` zips them; `beats = beatsFor(p)`;
  `omitted` = O ids not used as a canon -> `{canon, note:'mock'}`; `characters` per pair `{canon, fic, status:'faithful', traitSim:0.8, motiveSim:0.7, keptTraits:[], lostTraits:[], newTraits:[], note:'mock'}`;
  `themes {shared:[], dropped:[], added:[]}`, `divergence 'mock divergence'`, `verdict 'mock verdict'`.
- `NOT_NAMES` (8-11): `The A An And But Or So If Then When While After Before As At By For From In Into On Of To With He She It They We You I His Her Its Their Our Your My This That These Those There Here What Who Why How One Two Three All Some No Not Yes Now Later Soon Meanwhile Finally At Once Even Still Yet Every Each Mr Mrs Ms Dr Sir Lady Lord Chapter Part Title Story`.
The fake LLM matches the page's prompt wording: index.html 1335 (`PART n of m ... roughly a% to b%`), 1356-1359
(`STORY TEXT:\n<<<\n...\n>>>`), 1450 (`Consolidate them into one view`, `EVENTS:` lines `e<n> | ...`), 1477-1481 and
1497-1503 (`OC<n> ...`, `FC<n> ...`, `O<n> | ...`, `F<n> | ...`, `FANFIC: "..."`, `Reply with ONLY the beats array`).
The Python prompt builders must keep these strings, or the mock replies degrade to `{ok: true}`.

## 17. Docs and packaging

### 17.1 README.md (127 lines) - what the Python README must keep, change, drop

Keep (still true): the description and the five relations (same/altered/inverted/new/dropped, lines 5-11); the feature
list (timeline, tabs, projects, exports, job queue, zoom); Claude API notes (`ant auth login`, Console account vs
claude.ai, the Claude Code `/login` caution, default `claude-opus-5-5` at `high`, deep read = one step higher, long texts
read in parts); Ollama notes (num_ctx default 16384, bigger models match better, invalid replies retried once, remote
Ollama via `OLLAMA_HOST`/`OLLAMA_API_KEY`, keep `OLLAMA_CONCURRENCY` at 1); queue behaviour (lines 96-101: original read
first, fanfic read then compared automatically, Compare again re-runs only the comparison, jobs keep running across
project switches and land in the project they started from, resume from the last finished step after a reload, retry
after 30 s / 2 min / 5 min); zoom section (103-111); the project file format
`{ "format": "canon-beat-mapper", "version": 1, "exported": "<ISO time>", "project": { ... } }`; key safety (keys stay
in `.env`, the page sees only the last four characters; keep `HOST=127.0.0.1`).
Change: install/run (`npm install`, `npm start`, Node 20) -> Python version, venv, `pip install`, `python -m ...`;
options line (`--port --host --env`, plus any data-folder flag); "Where projects are kept" -> files on disk (folder,
backups); "the queue is kept in the browser ... one tab runs the queue" -> the Python program runs the queue, every tab
shows it; tests (`npm test`) -> `pytest`; mock Ollama command -> the Python module.
Drop: the claude.ai artifact row and `window.claude` engine; "index.html opened directly: quick offline only"
(open question 11); IndexedDB mentions; "Save file to keep a copy" as the only backup (projects are files now).

### 17.2 .env.example (38 lines)

Ship unchanged (all 16 keys with their comment lines, in DEFAULTS order). The header says shell variables win except
HOST and PORT. Test 19 depends on `# Claude model ID.\nANTHROPIC_MODEL=claude-opus-5-5\n` appearing in a new `.env`. If a
new key is added (e.g. a data folder), add it here, to DEFAULTS and to the README.

### 17.3 package.json, .gitignore

`package.json`: name `canon-beat-mapper`, private, `start: node server.mjs`, `test: node --test test/server.test.mjs`,
dependency `@anthropic-ai/sdk ^1.18.0`, `engines.node >=20` -> replaced by Python packaging. `.gitignore`: `.env`,
`node_modules/` -> keep `.env`, add Python caches, venv and the default data folder if it lives in the repo.

## 18. Page needs (from the Python server, for the display code tied to this area)

1. `GET /api/config` with the exact payload of 12.2 (`app` identity check; `anthropic.ready/keySet/keyHint/model/effort/error/baseUrlCustom`;
   `ollama.ready/host/model/models/version/numCtx/concurrency/keySet/error`; `envFile.path/exists/writable`;
   `overridden`). `?probe=1` waits for fresh probes (the page allows 25 s), plain answers at once (8 s timeout).
2. `POST /api/settings`, `POST /api/test`, `GET /api/models?provider=` exactly as in 6.8 (Engines dialog,
   dialogs.md 7.7).
3. Engine availability for the run dialog and defaults (today computed in the page from (1): `engState`/`engDefOK`);
   the Python server may add a computed `engines` summary (api / ollama / quick with ok + reason), dropping `claude`.
4. Per running job, the LLM progress the provider layer produces: waiting-for-slot count (`queued ahead`), model in use
   (`start`/`done.model`), cumulative output characters and phase (`thinking`/`writing`), retry notices (message and
   wait), usage totals, and on failure the error code, message and status (or the composed `errMsg` text, queue.md 9.2).
5. A push channel for job and project changes that works with the `X-CBM` guard (fetch-streamed NDJSON with periodic
   `ping` lines, like `/api/llm` today), so every tab sees the same queue and project edits.
6. Every `/api/*` route keeps requiring `x-cbm: 1`; the page's `srvFetch` already sends it.

## 19. Port risks (easy to lose or get wrong)

1. JS regex `.` does not match `\r`/`\u2028`/`\u2029`: `LINE_RE` ignores lines with a lone CR; Python `.` matches `\r`.
2. JS `\w`, `\b`, `[A-Z]` are ASCII: `MODEL_RE` must use `re.ASCII` in Python (else `é` becomes a valid model name);
   fake-llm name and sentence regexes likewise. JS `\s` vs Python `\s` differ slightly (e.g. U+FEFF).
3. `intIn`/idle timeout use JS `Number()` (hex, exponent, `+5`, `5.0` accepted). Emulate or document the deviation.
4. WHATWG URL behaviour in `normalizeOllamaHost`, `hostnameOf`, settings URL validation: default-port removal
   (`myhost:80` -> `:11434`), IPv4 shorthand, lowercase, bracketed IPv6, userinfo/query/hash dropped. `urllib.parse` does
   none of this: write a helper and test it with table 11.1. The router's path parse also resolves dot segments and
   backslashes (6.1 step 4); never map URL paths to files.
5. `Math.round` is half-up; Python `round` is half-even (fake-llm `pos`): use `math.floor(x * 10 + 0.5) / 10`.
6. Compact JSON: `JSON.stringify` has no spaces; use `json.dumps(obj, separators=(',', ':'), ensure_ascii=False)` for
   mock replies and NDJSON lines.
7. JS string lengths are UTF-16 units (progress chars, 40-char chunks, `slice(0, 300/400)`); Python counts code points.
   Harmless, but tests should not assert exact char counts for non-BMP text.
8. Python SDK with no key and no profile raises `TypeError("Could not resolve authentication method...")` at request
   time (verified), not `CredentialsError`: map it to `no_key` with NO_KEY (tests 19 and the probe error depend on it).
9. Python SDK middleware does not expose `x-stainless-retry-count` in `request.headers` (verified `None`): use
   `request.retries_taken` (0 on the first attempt) and `request.max_retries`.
10. Python SDK profile lookup uses `ANTHROPIC_CONFIG_DIR` / `~/.config/anthropic`, not `XDG_CONFIG_HOME`: test isolation
    must set `ANTHROPIC_CONFIG_DIR` to an empty folder. The SDK also reads `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`,
    `ANTHROPIC_BASE_URL` from `os.environ` when not passed; never put `.env` values into `os.environ`.
11. No `APIUserAbortError` in Python: cancellation comes from task cancellation or closing the stream. Check the cancel
    flag before mapping exceptions so a cancel is reported as `cancelled`, not `unreachable`. Prefer `AsyncAnthropic` +
    task cancel so SDK retry sleeps are interrupted too.
12. Error class order: Python `APITimeoutError` subclasses `APIConnectionError`; `OverloadedError` subclasses
    `InternalServerError`; keep the most-specific-first order of 10.6. Use `status_code`, `api_message`.
13. Client-disconnect detection: Node's `close` event fires at once; Python stdlib servers only notice on a failed write
    (pings are 10 s apart). Test 17 needs the upstream aborted within 5 s: watch the socket for EOF, or run the call in a
    task that a reader cancels.
14. `.env` change detection: use `st_mtime_ns`, size and inode (test 16 rewrites with equal size).
15. Report `envFile.path` with `os.path.abspath` (Node `path.resolve` does not resolve symlinks; `Path.resolve()` does,
    which breaks the test's equality on systems with symlinked temp dirs).
16. `.env` write: exclusive-create temp file with mode 0600, `fchmod`/`chmod` 0600 (umask), fsync, `os.replace`, remove
    temp on failure, one writer at a time; start from `.env.example` (env dir first, then APP_DIR) when missing; keep
    `.env.example` next to the Python app.
17. Binding `::`/IPv6 needs AF_INET6 and dual-stack; `0.0.0.0` / `::` print `127.0.0.1` in the running line.
18. `EventSource` cannot send `X-CBM`: a push channel must use fetch streaming or a deliberate guard exemption.
19. `redact` only replaces the raw key: also redact JSON-escaped forms and anything persisted (job errors) or logged.
20. Effort capability cache is keyed by model only and survives key/base URL changes (keep or improve on purpose).
21. Probe semantics: `gen` makes older results stale; `since` decides reuse; `/api/settings` takes `since` before the
    write and waits for fresh probes of both providers; `/api/config` without `probe=1` must answer at once.
22. `keep_alive` is a JSON number when the setting is an integer string, else a string (`'10m'` asserted).
23. Exact shapes asserted: `start` line has exactly `type, provider, model`; `done.warning` absent (not null) when unset;
    Claude model list items exactly `{id, name}`; `/api/test` returns `models: []` for anthropic.
24. Semaphore: `queued` only when actually waiting; `ahead = max(0, active - limit) + index + 1`; notify only on change;
    live limit; pump on every config refresh; release idempotent; abort while queued removes the waiter.
25. Retry notices only while no output has been streamed (`chars === 0`), for both providers.
26. Ollama: retries only for 429/503, at most 2, waits 2 s then 5 s or Retry-After (skip waiting here if > 60 s); idle
    timer paused during that wait; the semaphore slot is held meanwhile; idle timeout covers connect + headers + gaps;
    `0` disables it; on any early exit the upstream request is aborted.
27. `stripThink` (server) is case-sensitive; the page's `parseLoose` strips `<think>` case-insensitively; an unclosed
    `<think>` stays in the server's text.
28. Startup order: config read before `started = true` (no reprobe on the first read), probes after listening, then the
    two status lines (tests read them).
29. `updateEnvText` rewrites every duplicate line of a key, drops spaces around `=`, keeps the `export` text and indent,
    keeps an inline comment only when whitespace precedes `#`; appends new keys in insertion order; CRLF preserved.
30. Fake-LLM parity depends on the prompt marker strings (16.3); a Python prompt edit can silently turn mock replies
    into `{ok: true}`.
31. 413 is decided from `Content-Length` before reading, with `Connection: close`; the Python server must not read (or
    must discard) the rest of an oversized body.
32. Python SDK capability objects are pydantic models (`xhigh` Optional, other capability fields may be missing in mock
    data): read `capabilities.effort` defensively.

## 20. Open questions

1. Keep `POST /api/llm` (same NDJSON protocol) as a public route for tests and debugging, or make the provider layer
   internal only? Recommended: keep; it costs little and lets the 19 tests port 1:1.
2. Where do projects and the queue live on disk (default folder, `--data` flag and/or a `.env` key), and should that key
   join DEFAULTS, `.env.example`, `overridden` and the config payload?
3. Body limit: 8 MiB is too small for importing a project with several novel-length texts (storage.md also flags this).
   Raise it for import/text routes only?
4. Push channel for job progress and cross-tab project changes: fetch-streamed NDJSON (fits the `X-CBM` guard) or SSE
   with an exemption?
5. Should `/api/settings` also accept `ANTHROPIC_MAX_TOKENS`, `ANTHROPIC_CONCURRENCY`, `OLLAMA_KEEP_ALIVE`,
   `OLLAMA_IDLE_TIMEOUT_SEC` now that the page is the only UI?
6. Page vs server mismatches: context size min 2048 (page) vs 1024 (server); effort `''` not selectable in the page. Keep?
7. Compute engine availability (`engState`) on the server and send it in `/api/config`?
8. Server stack: stdlib only (`ThreadingHTTPServer` + an asyncio loop thread for jobs and provider calls) or a small
   asyncio HTTP server? No web framework is installed in the venv.
9. Startup error texts name `npm start -- --port N`; replace with the Python command (wording to choose).
10. Key the effort-capability cache by (base URL, key, model)?
11. Is opening `index.html` directly (file://, no server) still a goal? With all engines in Python, it could only show a
    saved project file read-only, or not work at all.
12. Should `HEAD` on `/api/*` stay 405 and `--host ''` stay accepted (binds all interfaces)?
