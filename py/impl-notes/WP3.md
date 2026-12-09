# WP3 notes (settings, engines, providers, LLM pipeline, mocks)

State on 2026-12-09: done. Files (all new except `.env.example`):
`canon_beat_mapper/settings.py`, `engines.py`, `llm.py`, `providers/__init__.py`, `providers/semaphore.py`,
`providers/anthropic.py`, `providers/ollama.py`, `data/env.example`, `.env.example` (CBM_DATA_DIR appended),
`tests/mocks/__init__.py`, `tests/mocks/base.py`, `tests/mocks/fake_llm.py`, `tests/mocks/mock_anthropic.py`,
`tests/mocks/mock_ollama.py`, `tests/test_settings.py`, `tests/test_llm.py`, `tests/test_providers.py`,
`tests/test_engines.py`.

Sources: DESIGN.md 1-2 (2.6-2.8, 2.10 JobCtx), 3.1, 5.6, 11.1, 11.4, 12; llm.md; server.md 4-12, 15-16; fix3
`index.html`/`server.mjs`/`test/*.mjs` at 3e0c07b. P15, P17 and P18 (pipeline part) are implemented as the design
writes them.

## Checks done

- `.env` parser/writer, `intIn` and `Number()`: every case in `tests/test_settings.py` (PARSE/FORMAT/UPDATE/INT/NUMBER
  tables) was run through fix3 server.mjs's own functions on Node 22 (scratch `work/WP3/envnode.mjs`).
- WHATWG URL subset (`settings.parse_url`, used by `normalize_ollama_host` and the settings validation): 83 cases
  against Node 22 `new URL` (scratch `work/WP3/urlnode.mjs`), all equal.
- LLM pipeline: every golden of `llm/golden.json` and `llm/sch.json` equal, including the logs, checkpoint keys and the
  request sequence (`calls`), through the real `call_model` with a fake `run_provider`.
- Every SDK call checked against the installed anthropic 2.18 source and run against the Python mock:
  `Anthropic(max_retries=0, timeout=1800, api_key?, base_url?)`, `with_options(max_retries=1)`,
  `models.retrieve(model, timeout=10)`, `models.list(limit=1|100, timeout=10|15)`, `messages.stream(**params)`,
  `beta.messages.stream(**params, betas=[...], fallbacks='default')`, `get_final_message()`, the stream's
  `response.extensions['network_stream'].get_extra_info('socket')` (present: the cancel tests pass in < 1 s).
- SDK 2.18 sends the API key as `Authorization: Bearer <key>` (not `x-api-key`); the mock accepts both.

## Tests

- `/home/user/.venvs/cbm/bin/python -m pytest tests/test_settings.py tests/test_llm.py tests/test_providers.py
  tests/test_engines.py -q`: 246 passed (about 11 s; three runs of test_providers.py, no flakes).
- Whole suite `python -m pytest -q` from /home/user/cbm_py: 511 passed, 1 skipped (the `jscompat/stringify.json`
  golden, not frozen yet). No failures in other packages.
- Python 3.10 without the anthropic package (`uv run --no-project --offline --python 3.10 --with pytest`): 224 passed,
  22 skipped (the Claude API tests); the NO_SDK texts are asserted. Same on 3.13 without the package. Python 3.10 WITH
  the package was not run: the offline uv cache has no anthropic for 3.10.
- Mocks bind 127.0.0.1 port 0, are closed by module fixtures; no process left running.

## Deviations

1. `providers.anthropic.run(job, cfg, out)` and `providers.ollama.run(job, cfg, out)` take an `Output` (the
   openStream helpers: char count, 0.5 s progress throttle, retry notices only before output) that wraps the `Sink`,
   instead of the raw Sink. `run_provider` builds it.
2. `run_provider(provider, job, settings, sink)` expects a job already checked by `providers.validate_job(body)`
   (ApiError 400 `invalid`, the JS messages, before any stream, as server.md 7.2 step 1). `call_model` validates
   itself and turns a refusal into `LlmError('bad_request', message, 400)`.
3. `client_for(a)` and `map_error(e, a, model=None)` take the anthropic settings section (`cfg['anthropic']`), as
   the JS `anthropicClient(a)`/`anthropicError(e, a, model)`.
4. New error code `no_sdk` (message NO_SDK) when a Claude request runs without the package (see Requests, WP1).
5. Claude retry wait: `retry_after_ms` is used when `0 < ms <= 60000`; the design writes `<= 60000` with no lower
   bound. A `retry-after: 0` (or negative) gets the normal backoff, as both SDKs do (the JS SDK treats 0 as unset, and
   Python SDK 2.18 uses a retry-after only when it is > 0).
6. Engines re-probe a provider only when its connection fingerprint changes (key + base URL; host + key), as fix3's
   `refreshConfig`; `settings_changed(changed)` pumps the changed providers' semaphores and publishes for any change.
7. `Engines.models(eng)` and `Engines.test(eng)` accept `api`, `anthropic` or `ollama`.
8. `Engines.probe(...)` returns a Future whose result is None (the state is read with `config_payload()`/`states()`).
   Probes are not cancellable; they are bounded by their timeouts (10 s Claude, 5 s Ollama).
9. `settings.build_config` adds a last key `dataDir` (trimmed CBM_DATA_DIR) to the server.md 4.1 config dict;
   `Settings.data_dir()` reads it.
10. `Settings.write` template order: `<.env folder>/.env.example` first, then the packaged `data/env.example` (fix3
    order; the design names only the packaged one). Lone surrogates are written as U+FFFD.
11. Non-ASCII Ollama host names go through Python's `idna` codec (IDNA 2003); Node uses UTS 46, which differs for a
    few characters such as `ß`. ASCII and `xn--` hosts match Node.
12. Mocks: `fail_next(status, times=1, *, path=None, headers=None)` (path: any route, default the streamed one;
    headers: e.g. `retry-after-ms`, `x-should-retry`); both mocks have it. `set_header_delay` applies to every route
    (also `/v1/models/...`). The shared plumbing is in `tests/mocks/base.py` (under `tests/mocks/*`).
13. JS prototype quirks (`look['constructor']` and similar inherited keys) in `clean_an`/`clean_al` are not emulated.
14. Ollama: `conn.connect()` itself is not interruptible by a cancel (bounded by the idle timeout); a cancel during
    the header wait or the stream shuts the socket at once.
15. `_semaphores` are kept per `Settings` object (WeakKeyDictionary); `providers.pump(settings, providers)` is the
    pump entry point (`Engines.settings_changed` calls it).

## Requests

- WP5 (`JobCtx`, 2.10): `call_model` reads `ctx.settings` (the `Settings` to run with) and `ctx.cancel`
  (`providers.CancelToken`) besides the attributes listed in 2.10; please provide `settings`.
- WP6 (`App`): set `settings.on_change = lambda provs: sched.call_soon(lambda: engines.settings_changed(provs))`
  (on_change may be called with an empty list: a change outside both providers, still worth a `config` publish).
  `/api/llm`: `job = providers.validate_job(body)` first (400 before the stream), then
  `providers.run_provider(job['provider'], job, settings, sink)` with a sink that writes NDJSON (its `cancel` token set
  by the EOF watcher). Startup and `/api/config?probe=1`: `engines.probe(p, since).result()` for both providers;
  every 60 s while streams are open: `engines.refresh_stale()`. `Engines` takes the data folder for `dataDir` from
  `prefs.path`. `settings.parse_url(s)` (WHATWG subset, None on failure) is there if `hostname_of` needs it.
- WP1 (optional): an `err_msg` text for the new code `no_sdk` (today it shows "Analysis failed (no_sdk)…"); and
  `js_number` (JS `Number()` on a string) could move to `jscompat` (it lives in `settings.py`, `llm.py` imports it).

## Open issues

- `llm/golden.json` is the provisional fix2 copy. The fake-LLM run never reaches the P17 re-ask or the P18 gap, and
  its texts have no CJK, so the frozen fix3 golden should be equal; recheck when WP1b freezes it. `llm/listing.json`
  (listing and ev_list_line goldens) has no test yet: its shape is not known until WP1b writes it.
- Claude API tests on Python 3.10 with the package installed were not run (no network for the package).
