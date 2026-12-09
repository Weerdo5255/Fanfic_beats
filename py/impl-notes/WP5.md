# WP5 notes (job queue and job bodies)

State on 2026-12-09: done. Files: `canon_beat_mapper/queue.py`, `canon_beat_mapper/jobrun.py`, `tests/test_queue.py`,
`tests/test_jobrun.py`. Written against DESIGN 2.10 and 4 (with 3.4 jobs.json and 3.7 lock rules), spec/queue.md, and
fix3 at 3e0c07b (`index.html` jobAnalyse/alignJob/runJob/pump 2368-2580, including P13 and P14).

What is there:
- `queue.py`: `JobQueue(data, store, engines, settings, prefs, hub)` with the design 2.10 methods (`start`, `stop`,
  `snapshot`, `view`, `check`, `enqueue`, `bulk`, `command`, `set_queue`, `clear`, `cancel_where`, `pending`, `pump`),
  one worker thread per running job, a wake thread (a `Condition` on the queue lock) for waiting jobs, jobs.json
  snapshots taken under the queue lock and written after it under a separate file lock (an older snapshot never
  overwrites a newer one; a failed write is logged and the queue keeps its state).
- `jobrun.py`: `JobCtx`, `run_job`, `run_analyse` (jobAnalyse, with the P18 note), `run_compare` (alignJob).
- P13: the blockedBy rule and running-first `pending()` of 3e0c07b (an analysis does not wait for a comparison of
  the same text that has not started; a queued comparison of that text gets the note "the comparison queued for it
  uses the new beats"). P14: `bulk` queues only texts of the one project it is called for.
- P18: `gap_note = "no beats came back for part {a, b} of the text; check the map"` (from `ctx.cp['gaps']` after the
  extraction), joined with "; " before any later note of the same job.

## Tests

`/home/user/.venvs/cbm/bin/python -m pytest tests/test_queue.py tests/test_jobrun.py -q`: 64 passed (45 + 19) in about
4 s; also 64 passed on Python 3.10 (`uv run --no-project --offline --python 3.10 --with pytest`), and four parallel
runs at once all passed (timing check). Whole suite (`/home/user/.venvs/cbm/bin/python -m pytest -q`): 575 passed,
1 skipped, no failures in other packages.

The tests use stand-ins for the hub (records publish/coalesce, `flush()` runs the pending `make()`s), Engines and
Settings; the store, prefs, providers' `CancelToken`, quick and llm modules are the real ones. LLM jobs run against a
provider stand-in patched onto `providers.run_provider` (no sockets). Everything runs offline; nothing binds a port.

## Deviations

1. blockedBy follows fix3 3e0c07b (P13), not the design 4.4 text: a job waits for any running job on its text (or, for
   a comparison, on its original); a comparison waits for any live analysis of its text or its original; otherwise it
   waits for a live job ahead of it on the same text, except that an analysis does not wait for a comparison that has
   not started. `pending(pid, sid)` returns the text's running job first, else its first live job (fix3).
2. Extra public names used by `jobrun.py` and tests: `is_live`, `JobQueue.add_job`, `set_order`, `live_jobs`,
   `jobs_changed`, `touch`, `set_fields`, `save_checkpoint`, `persist`, and `bulk_items(p, which)` (the selection of
   design 4.7, also usable on the in-memory example). Constants: `KINDS`, `LIVE`, `FINISHED`, `COMMANDS`, `BULK`,
   `RETRY_DELAYS_MS`, `BAD_ENGINE`.
3. `enqueue` also refuses an unknown `kind` (400 `invalid` `Unknown job kind.`) and a non-string model for a server
   engine (400 `invalid` `"model" must be a string.`); `bulk` refuses an unknown `which` (400 `invalid`
   `"which" must be "unanalysed" or "compare-all".`). The design leaves these to the route's body checks; the queue
   checks them too so it never stores such a job. `client` and `quiet` are accepted and not used (they belong to the
   page's toasts).
4. Loading jobs.json (3.4): `version` must be 1; a record without a non-empty string `id`/`pid`/`sid` or with an
   unknown `kind` is dropped (logged), as is a second record with the same id; unknown keys are dropped and mistyped
   fields get their defaults; an unknown status becomes `failed` with `This job was stored in an unknown state.`
   (errCode `error`); a live job whose engine is not in ENGINES (a stored `claude`) becomes `failed` `bad_engine` at
   load, not at its start (same result before anything runs).
5. A body that returns while the queue is stopping records `done` and sends `jobEnded`, as 4.12 says; the 4.14 table
   says `jobEnded` is "not during shutdown". 4.12 is the more specific rule (it means the shutdown-raised case).
   `stop()` itself sends no `jobs` event.
6. A `cancel` of a running job answers `{applied: true}` and changes nothing visible until the body ends (the job then
   becomes `cancelled`, or `done` if its result was already stored); the design says "mark the job as being
   cancelled", which here is the token itself (`token.is_set()`).
7. Store errors in job bodies become LlmError: `gone` -> `gone`, `write_failed` -> `save_failed` (with the store's
   message), any other code (e.g. `read_failed`) keeps its code and message.
8. `JobCtx.settings` (WP3's request) is the queue's Settings; `JobCtx.cp` is a deep copy of the job's checkpoint and
   `save()` stores a deep copy, so the pipeline never changes the stored record in place.
9. P18 detail: the note is set when the analysis is stored. An analysis resumed in phase `align` (only its comparison
   left) does not set it again, because the checkpoint holding the gaps was cleared when the analysis was stored; the
   note of the earlier attempt stays after a restart unless a later step replaces it (a manual retry clears notes).

## Requests

- WP6 (`App`): build `JobQueue(data, store, engines, settings, prefs, hub)`; call `queue.start()` after the server is
  bound and `queue.stop(timeout)` in `App.stop`. The bulk route on the example can call
  `queue.bulk_items(make_sample(), which)` (or the resolved in-memory example) to decide whether anything would be
  queued: an empty selection can answer `{n: 0}` without materializing the example. `hub.coalesce` `make()` may return
  None (a progress event for a job removed meanwhile): skip the publish then. Route 21: check the command name (400
  `Unknown job command.`) before the job id (404), which is the order `command()` uses.
- DESIGN owner: update 4.4 to the fix3 3e0c07b blockedBy rule and running-first `pending` (deviation 1).

## Open issues

- None known in this package. The `jobs`/`progress` events are tested against a hub stand-in only; the real
  EventHub (WP6) is not there yet.
