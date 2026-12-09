# WP6 notes (HTTP server, event hub, app wiring, CLI, README)

State on 2026-12-09: done. Written against DESIGN 1-2, 2.11, 3.7, 5, 6, 9.3-9.4, 10, 11.2 and server.md 3, 6, 15, 17.
An earlier run had left `server.py`, `events.py` and part of `api.py`; they were reviewed against the design and
finished, then `app.py`, `cli.py`, `__main__.py`, `README.md` and the tests were written.

Files:
- `canon_beat_mapper/server.py`: stdlib `ThreadingHTTPServer` (HTTP/1.1, daemon threads, dual stack), host/origin
  guards, the 8 MiB / 64 MiB body limits with the early-answer drain rule, the JSON error envelope, chunked NDJSON
  streams, static files of `web/` with the security headers, `peer_closed` (via `selectors`, so it works above fd 1023).
- `canon_beat_mapper/events.py`: `Scheduler`, `Conn` (prelude buffering, `kill()` wake sentinel), `EventHub`
  (coalescing, per-client streams, second stream ends the first, pings, `close_all` on shutdown).
- `canon_beat_mapper/api.py`: every route of design 5 (`Route` table), `export_file` and `zoom_arg` shared with the CLI.
- `canon_beat_mapper/app.py`: `App` (startup order, status lines, data-dir lock, `stop()`), `wait_for_signal`, and the
  3.7 lock checker (on with `CBM_TEST=1 CBM_LOCKCHECK=1`; prints "Lock rule broken: ..." to stderr).
- `canon_beat_mapper/cli.py`, `canon_beat_mapper/__main__.py`: `serve`, `list`, `export`, `import` with the 9.4 help.
- `README.md`: rewritten for the Python server (running, settings, options, data folder, migration, tests).

## Tests

`/home/user/.venvs/cbm/bin/python -m pytest tests/api tests/test_cli.py -q`: 84 passed in about 32 s
(test_server_port 26, test_projects_api 17, test_jobs_api 9, test_events_api 6, test_cli 26). On Python 3.10
(`uv run --offline --no-project --python 3.10 --with pytest`): 79 passed, 5 skipped (the anthropic SDK is not installed
there; the Claude parts of those tests are skipped or check the NO_SDK answers instead).
Whole suite (`/home/user/.venvs/cbm/bin/python -m pytest -q`): 660 passed in about 52 s, no failures in other packages.

The API tests start the real server as a subprocess (`python -m canon_beat_mapper --port 0`, port read from the
"running at" line) against the Python mocks in `tests/mocks` (also on port 0), with a temp `.env`, data folder, HOME
and ANTHROPIC_CONFIG_DIR, `CBM_TEST=1 CBM_LOCKCHECK=1`, and the inherited ANTHROPIC_/OLLAMA_/CBM_/PORT/HOST/
ALLOWED_HOSTS variables stripped. Teardown fails a module if the server log has a "Lock rule broken" line. Everything
is offline.

Manual check: started the server on 9550 against `mock_anthropic` (9551) and `mock_ollama` (9552), checked config,
models, settings, projects (create/op/undo/export/import), enqueue/cancel, `/api/events` and the guards with curl
(`x-cbm: 1`); also the refusals "folder in use", "import while the server runs" and "port in use"; Ctrl+C ends the
streams and exits 0 in about 0.33 s (most of it `server.shutdown()`'s poll interval). All processes are stopped.

## Deviations

- `App.stop()` returns whether every job and stream ended within 2 s; `cli` then calls `os._exit(0)` when they did not,
  so a stuck worker thread cannot hold the process open.
- New CLI strings not in 9.4: `Unknown command: <arg>` + `Run: python -m canon_beat_mapper --help` (exit 2); per-command
  `--help` texts; `Name the project to export: its id, "example" or its name.`; `Name at least one project file to
  import.`; `Could not write <out>: <error>`.
- Lock checker: `CancelToken` locks are not checked. It allows the jobs-file lock to be taken while a client lock is held
  (and nothing else): design 3.7 says the jobs-file lock is taken with no lock held, but design 4.6 holds the client lock
  until an enqueue on the example has written jobs.json. Every other 3.7 rule is checked as written.
- The data-dir lock is released by the OS when the process ends, not in `stop()`. `.lock` records the configured port
  (0 with `--port 0`).
- With no anthropic SDK the NO_SDK line is printed after "Data folder" and no other Claude status line is printed.
- `/api/prefs`: `engine` must be one of ENGINES (so `''` is refused with `bad_engine`), model values must be strings.
- SVG export goes through `export_svg` with its own `not_analysed` check.
- `open=1` on the example also forgets that client's example mapping (`Ops.forget_client`).
- `bulk` on the example with an empty selection answers `{pid: 'example', n: 0, ...}` without materializing it.
- Route 21 checks in the order command, id, body client. `enqueue` with a non-string `sid` answers 410 (STORY_GONE).
- `/api/models` with neither `engine` nor `host` answers the engine message.
- Errors produced by `http.server` itself (garbled request line, bad headers) are answered as the JSON envelope
  (`invalid`, 400 or the status http.server chose) with `Connection: close`; `default_request_version = 'HTTP/1.0'`
  so Python 3.10 sends a status line for those too. The `Server` header has no Python version.
- Logging is configured at WARNING (`%(message)s`), so httpx request lines do not reach the console.
- The restart test checks that a job resumed by the number of calls and the prompts sent (no `PART 1 of`), not by the
  transient "Resuming…" step text.
- The static page test accepts the 404 "index.html was not found in the package (...)" while `web/` (WP7) is missing.

## Requests

None needed for WP6 to work. For the integrator: design 3.7 ("the jobs-file lock is taken with no lock held") and 4.6
(client lock held until the example's enqueue has written jobs.json) disagree; the checker follows 4.6.

## Open issues

- `web/` (WP7) is not there yet, so `/` and `/index.html` answer 404 with the message above; the test switches to the
  200 checks once `web/index.html` exists.
- With `HOST=localhost` the server binds the first `getaddrinfo` result only (dual stack when that is `::`).
- Earlier timings of 1.5-2 s from SIGINT to exit were measured while the startup checks were still running; once the
  status lines are printed, exit takes about 0.33 s. The events test asserts under 3 s with a stalled Claude job.
