# Python port: decisions (settled; the design must follow these)

The user chose "Everything in Python": Python owns analysis (Claude API, Ollama, quick), comparison scoring, the job
queue, project storage (files on disk) and exports. The web page becomes a display client that shows results and sends
edits. Specs of today's code: /tmp/claude-0/s/774633803909/scratchpad/py/spec/*.md (G1-G16 refer to missing.md section 2).

The port is based on the JavaScript version as it will be on main after the review fixes now being made in
/home/user/fanfic_fix3 (index.html, server.mjs). Logic fixes made there (for example the analysis pipeline and the HTML
report) must be carried into Python.

## D1 Edits are operations applied by Python (G1)
Discrete operations, one HTTP request each, applied by Python under the per-project lock to the latest stored project.
Python mints ids (rid) and timestamps (nowIso format, see D25), materializes the example, applies every rule (saveBeat,
deleteBeat, fixOmitted, add/edit/copy/remove fanfic, rename, lane toggle, new project, import), and records undo.
No three-way merge is needed: each op changes only its own fields of the current stored project, so tabs never lose
each other's edits. The merge rules of storage.md survive only as the behaviour to keep.

## D2 The example project (G2, G9)
Python owns makeSample (must be identical to the JS; fixture core_example_makeSample.json). It is served at pid
"example", never stored. Any op or enqueue (including the bulk ones) addressed to "example" materializes it into a new
project and the answer carries the new pid. Two guards against double materialization:
(a) the page sends all ops through a per-tab serial queue (each request waits for the previous answer) and rewrites
    "example" to the pid a materialization returned;
(b) every request carries `client` (a random per-page-load id); Python remembers, per client, which project it made
    from the example and maps later "example" requests from that client to it.

## D3 Story texts are not in the project payload (G3)
The project payload carries per story `words` (wordCount), `chars`, `hasText`, not `text`.
GET .../stories/{sid}/text returns the text for the edit dialog (which shows "Loading…" and keeps Save disabled until it
arrives). Bulk "Analyse all" runs in Python, so the page needs no texts for it.

## D4 Errors (G4)
One envelope everywhere: HTTP status + `{"error": {"code": "...", "message": "..."}}`. Codes: invalid (400),
forbidden (403), not_found (404, unknown route or job), gone (410, project or story deleted or missing),
stale (409, beat dialog out of date), not_analysed (409), bad_engine (400), too_large (413), plus the engine/provider
codes the queue and errMsg already use (no_key, unreachable, model_not_found, context_full, truncated, refused, ...).
The design lists every route's possible codes.

## D5 Push channel (G5)
GET /api/events?client=<id>: fetch-streamed NDJSON (the page reads it with fetch + ReadableStream so the x-cbm header
guard still applies), a ping line every 15 s. One event list with exact payloads, at least:
hello {now, clientId}; projects {list} (list changed); project {pid, rev, updated, changed: [sid...], deleted?, by?:
clientId, job?: jobId}; jobs {now, jobs: [...]} (snapshot on any structural change) and progress {now, id, step,
chars, ...} (small, frequent); jobEnded {job, outcome} (for toasts, sent to all pages, the page decides whether to show
it: only if that project is open or this page enqueued it); config {...} when engine status or settings change.
On reconnect the page resyncs everything (project list, open project, jobs, config).

## D6 Routes (G6)
Settle one consistent route set in the design. Required shape decisions:
- Ops: POST /api/projects/{pid}/ops/{name} with JSON {client, ...args}; answer {pid, rev, project?, result?, undo:
  {available}} (project = full payload of D7 when it changed).
- New project: POST /api/projects {client, name, title, author, text, analyse?{eng, model, deep, remember}}.
- Import: POST /api/import (a project file, body up to 64 MiB). Delete: DELETE /api/projects/{pid}.
- Enqueue: POST /api/jobs {client, kind, pid, sid, eng?, model?, deep?, remember?}; bulk: POST /api/jobs/bulk
  {client, pid, which: "unanalysed"|"compare-all", eng?, model?} -> {pid, n, eng, model}.
- Job commands: POST /api/jobs/{id}/{cmd} (cancel, retry, remove, up, down); POST /api/queue {paused?, conc?};
  POST /api/jobs/clear (finished ones).
- Other projects' fanfics for the copy picker: GET /api/fanfics?exclude={pid} (Python appends the example's fanfics when
  the open project is not the example).
- Exports: GET /api/projects/{pid}/export/{kind}?zoom=&fic=&date= with kind in svg, html, md, csv, json. PNG is made by
  the page from the SVG (svgToPng stays in the page).
- Settings and engines: GET /api/config (engine states, defaults, prefs, settings), POST /api/settings (writes .env),
  POST /api/test, GET /api/models?engine=, POST /api/prefs.

## D7 Derived data (G7)
Python computes scores (computeAll) and sends them with the project as `scores: {fid: <exactly the SC entry shape>}`;
`div` stays the canon event id. The page never computes scores. The project payload also carries per story `anFp` and
`alFp` (fingerprints of an/al, for D12). Jobs: Python sends the job list (records without checkpoint data); the page
keeps pendingJob/lastFailed/storyJobText/jobRow over that list (display code unchanged where possible).

## D8 Default engine and model (G8)
Python owns them: data/prefs.json holds {engine, models: {api, ollama}, queue: {paused, conc}}. Python computes the
default engine and model with today's engDefOK rules and sends them in /api/config as `defaults: {eng, model}`. An
enqueue without eng uses Python's default. `remember: true` (story/run dialogs) updates prefs. copy_fanfic's automatic
compare uses Python's default. Zoom, last-opened project and lane chips' UI state stay in the page (localStorage).

## D9 Between sending an edit and the answer (G10)
No optimistic updates. The page disables the control or dialog buttons that sent it, shows the status "Saving…", then
applies the answer (project + scores) and re-renders. A new beat is selected once the answer returns its id.

## D10 Python not answering (G11)
A failed op shows a toast ("Canon Beat Mapper is not answering, so that change was not saved.") and the status line
shows "Not connected"; no outbox. The event stream reconnects with backoff (1 s doubling to 10 s); on reconnect the page
resyncs (D5). Opening the page from file:// shows how to start the program.

## D11 Undo (G12)
Python keeps an undo stack per (client, pid) in memory: at most 20 steps; dropped when the client's event stream has
been closed for 10 minutes, and on server restart. A step records, for each field the op touched, its value before and
after: project fields (name, hidden, ficIds, originalId, ...) and whole story records (including text when the op
edited it). Undo restores a field only if its current value still equals the step's after-value. ficIds is special:
re-insert ids the op removed at their old index (if the story exists), remove ids the op added, keep ids other tabs
added. Lane toggles record no undo step (as today). Job results are not undo steps (deliberate simplification). Undo
never reverts the example's materialization (the id stays). Toasts: "Undone.", "Undone in part: some of it was changed
since, in another tab or by an analysis or comparison.", "Nothing was undone: it was all changed since, in another tab
or by an analysis or comparison." (DESIGN.md 13.1 E13: how undo treats an added story that a job wrote into, and data
it puts back that a newer analysis has superseded.)

## D12 Beat dialog staleness (G13)
save_beat/delete_beat carry the anFp of the story, the anFp of the original and the alFp of the story (fanfic) taken
when the dialog opened; Python refuses with 409 stale if any changed (this also fixes P9/P10 of the latest review:
only refuse when the relevant beat data changed, see /tmp/claude-0/s/774633803909/scratchpad/review/check_problems.md).
Project events list changed story ids so the page clears ui.sel / ui.fic when its story changed or was removed.

## D13 Migration (G14)
The page served by Python checks the old IndexedDB database "canon-beat-mapper" (same origin) for projects. If any exist
and localStorage "cbm:migrated" is not set, it shows a one-line banner: "N projects from the browser version are
stored in this browser. [Import them] [Dismiss]". Import POSTs each record to /api/import (ids kept when free), then
sets the flag. Jobs are not migrated. claude.ai projects: save as a project file there, import here.

## D14 No-server mode is dropped (G15)
The page requires the Python program. Opened from file:// or anywhere without the program it shows how to start it.
The claude.ai artifact stays the earlier browser-only version; the README says so. The 'claude' (claude.ai) engine is
removed from the pickers; stories it analysed keep the label "Claude".

## D15 Server time (G16)
hello, jobs and progress events carry the server's `now`; the page keeps a clock offset for elapsed() and countdowns.

## D16 Program stack
Python >= 3.10, standard library only for the server (http.server.ThreadingHTTPServer, threading, urllib for Ollama,
json). The `anthropic` package (>=2.18,<3; built on httpx2) is required only for the Claude API engine and is imported
lazily: without it the API engine shows "Install the anthropic package (pip install anthropic)". The zero-argument
client picks up ANTHROPIC_API_KEY or an `ant auth login` profile; keep today's model default (claude-opus-5-5), effort
high, deep reads one step higher via fitEffort against models.retrieve capabilities, streaming, refusal fallback
(client.beta.messages.stream with betas=["server-side-fallback-2026-07-01"], fallbacks="default"), stop-reason handling
(max_tokens/model_context_window_exceeded -> truncated, refusal) exactly as server.mjs does today. No thinking parameter
(adaptive by default).
Job queue: in-process scheduler thread + worker threads, cooperative cancellation (threading.Event, closing streams).
On shutdown (SIGINT/SIGTERM) running jobs are stored as queued with their attempt given back.

## D17 Storage on disk
Data directory: --data DIR, else CBM_DATA_DIR from .env, else ./data next to the .env file. Layout:
data/projects/<pid>.json (the project file format, the same JSON the export writes, plus rev), data/jobs.json,
data/prefs.json, data/.lock (one server per data dir; a second one refuses to start). Atomic writes (temp file +
os.replace). Per-project threading locks; delete takes the lock too, and a job result for a deleted project fails with
gone and never re-creates the file. The server reads project files from disk on each request (no stale cache).

## D18 Command line
`python -m canon_beat_mapper` = serve. Subcommands: serve [--port --host --env --data --open], list, export PROJECT
--format svg|html|md|csv|json [--zoom Z] [-o FILE], import FILE... (import refuses while a server holds the data lock:
"Stop the server first, or import from the page"). Help and error hints use these commands (no npm).

## D19 Map
The live map stays in the page's JavaScript (it redraws on every zoom frame). Python ports the export branch of mapSVG
(map-harness/map_ref.py, overpass-metrics.json) for exports; a parity test compares Python's export SVG with the
JavaScript's output on the harness fixtures. The CLI exports SVG, not PNG.

## D20 Exports
svg, html, md, csv, json are built by Python (exports-harness/exports_ref.py and golden-exports.json); the page
downloads them. The report date: the page sends its toLocaleDateString() text; the CLI uses the local date formatted
like "8 December 2026"? (pick a fixed format and document it).

## D21 Engines
Python computes engine states (today's engState rules) and sends them in /api/config: {api: {ok, why}, ollama: {ok,
why}, quick: {ok: true}}. Engine settings dialog unchanged in function (writes .env through Python).

## D22 Security
Keep the x-cbm: 1 header guard on every /api route (including /api/events), the Host-header allow-list (ALLOWED_HOSTS)
and the body limits (8 MiB default; 64 MiB for import, new project and story-text ops).

## D23 Wording
Storage: "Saved on this computer"; delete dialog: "...will be removed from this computer". errMsg unreachable for the
API: "Could not reach the Claude API." Engine help text and startup hints name the Python commands. Collect every
changed user-visible string in one table in the design.

## D24 Parity policy
Deterministic logic must give the same output as the JavaScript on the harness fixtures: quick engine, scoring,
hashStr, cleanAn, cleanAl, splitText, prompts and listings, the export builders and the export SVG. Keep the JS
behaviours the specs list (UTF-16 lengths where the JS counts them, Math.round half up, toISOString timestamps, JSON
with ints for integral numbers, indent 1, key order). Allowed deviations (document them): NaN motiveSim becomes 0
(null in JSON); a surrogate pair cut in half by truncation drops the dangling half.

## D25 Fix or keep
Fix: tabs bugs B1-B3 (unescaped title, model, weight), Enter cancelling the beat dialog. Keep quirks Q1-Q3 for parity.
Imports: normalize like hydrate does today, and drop malformed events or matches instead of failing later. Enforce the
90-character project-name limit in Python; other field limits stay page-side as today.

## D26 Tests and layout
Repository layout after the port: canon_beat_mapper/ (package; web/index.html is the page), tests/ (pytest: unit,
parity against frozen golden fixtures from the JavaScript, API tests against a live server with Python mock Anthropic
and mock Ollama servers), pyproject.toml, requirements.txt, README.md, .env.example. Node files are removed
(server.mjs, package.json, package-lock.json, test/*.mjs). Browser end-to-end tests run during development with
Playwright; an optional pytest browser smoke test is skipped when Python Playwright is not installed.

## D27 Comparison report
New export kinds `report` (one HTML file) and `reportzip` (a ZIP bundle with the HTML, a Markdown summary, each graph
as SVG and the numbers as CSV), specified in REPORT.md; page, HTTP API and command line, like the other exports.
Stdlib only and deterministic (the date text is passed in, ZIP entries have fixed timestamps); no JavaScript in the file.
Colours are the page's relation colours (light altered one step darker, `#c98500`, for 3:1 on white) plus
palette.md's blue ramp, validated.
