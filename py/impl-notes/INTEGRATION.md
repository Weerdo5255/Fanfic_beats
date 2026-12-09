# Integration notes, part 1 (2026-12-09)

Integrator part 1: every notes file read (WP1a, WP1b, WP2-WP8), every request and deviation between packages handled,
the whole suite run, and the program exercised end to end over HTTP on ports 9580 (server), 9581 (mock Claude API)
and 9582 (mock Ollama). Nothing committed; no process left running.

## Changes to the repository

| File | Change | Why (request) |
|---|---|---|
| `tests/test_llm.py` | New tests: `test_listings_match_javascript` (all 154 `evListLine`, 60 `listing`, 20 `extractPrompt` rows of `llm/listing.json`); a `replay` fixture that answers each request with the recorded reply of a golden case; `test_cjk_matches_javascript` (P15: `charsPerToken`, every `engLimits` row, `splitText`, the CJK extraction and alignment with their logs, cp keys and calls), `test_gaps_match_javascript` (P18: `gap` with its resume that asks nothing, `gapAll`), `test_align_reasks_match_javascript` x5 (P17: `alignPartialThenFull`, `alignPartialKept`, `alignSingleNoneThenOne`, `alignSingleEmpty`, `alignWindowEmpty`). The comparison also asserts that both ended the same way (result or error). Mutation-checked: P15 off fails the CJK test; a changed P17 sub-status fails the re-ask cases. | WP1b request 1 (the 13.3 tests for P15/P17/P18) |
| `canon_beat_mapper/web/app/view.js` | `render()` now calls `restStatus()` only when the status is `sample` or `saved`, so it no longer overwrites `Not connected`, `Saving…` or `Save failed: …` when the example is drawn. | WP7 request 3 |
| `canon_beat_mapper/errors.py`, `tests/test_errors.py` | `err_msg` text for the new code `no_sdk`: `Install the anthropic package (pip install anthropic)` (was "Analysis failed (no_sdk). …"); test added. | WP3 request to WP1 |
| `docs/port/DESIGN.md` | 2.7 (`validate_job`; providers' `run(job, cfg, out: Output)`; `client_for(a)`/`map_error(e, a, model=None)` take `cfg['anthropic']`; `no_sdk`), 2.9 (`import_file(client: str \| None, text)` without `keep_lock_free`; client lock dropped when unused; `forget_client` drops only the map entry), 3.2 (the file holds the canonical form `serialize(hydrate(serialize(p)))`), 3.7 (jobs-file lock may be taken under a client lock, as 4.6 needs), 4.4 (fix3 3e0c07b blockedBy rule and running-first `pending`, P13), 4.9 (fourth later note `the comparison queued for it uses the new beats`), 5.4 rule 3 (match note single-line), 5.5 (undo puts a removed story back at its old position), 8.4 (`announced` revs and `installView`'s catch-up fetch), 8.7 (preference migration on the first `jobs` event), 10.1 (`engNoteText('claude')` old text quoted; `.env.example` hint in the server-off row), 10.2 (rows: 413 text built from the limit; the four claude.ai `errMsg` codes removed; `err_msg('no_sdk')`; startup line unchanged), 10.3 (page and server module lists and sink list as `test_strings.py` uses them), 11.5 (`set_title` -> `rename`), 12 WP7 (the globals as built, `exportFile`'s `{blob, name, w, h}`), 13.1 E10 (`(2.3)` -> `(2.4)`), 13.3 heading (P17 is in fix3), and a closing "Integration" paragraph in the revision notes. | WP1a 1-2, WP1b 4, WP3 deviations, WP4 4, WP5, WP6, WP7 1-2 |
| `docs/port/spec/map.md` | 3.1 step 2: a missing character adds `probe['�']`, not `adv['�']` (which the table does not have). | WP2 request 1 |
| `tests/golden/strings/fates.json` | Made again with `spec/strings-harness/fates.py DESIGN.md fix3-literals.json` after the 10.1/10.2 edits (new sha256 `28a24f33…79ef`, `sectionSha256` matches the current design). | WP1b request 5 |
| `tests/golden/SOURCE.md` | New sha256 of `fates.json`; note that the `2.3` EXTRA row now repeats the new 10.2 row. | same |
| `tests/test_strings.py` | `EXCEPTIONS` keeps only the startup line (printed from `App.url()`); the engNoteText claude text, `.env.example` and the 8 MB text are now named by design rows. | WP7 request 1 |
| `docs/port/README.md` | State line brought up to date (all packages written, integration under way). | stale text |

## Requests and deviations: what was done with each

- WP1a 1 (10.2 row for the claude.ai errMsg codes): row added; `fates.json` remade. 2 (E10 typo): fixed.
- WP1b 1 (llm golden tests): done (above). 2 (`test_exports.py` pre-P23 branch): kept; it only runs for a pre-P23
  golden and costs nothing; noted for a later cleanup. 3 (WP7 string/constant tests read the shapes): already done by
  WP7. 4 a-d: done in DESIGN.md. 5: `fates.json` remade.
- WP2 1: map.md fixed. 2: done by WP1b. 3 (svg size headers): WP6 calls `export_svg`; the e2e script checks that
  `X-CBM-Width` equals the root's `width`. 4: done by WP7 (`test_shared_constants.py`).
- WP3 requests to WP5 (`ctx.settings`) and WP6 (`on_change`, `validate_job`, probes, `refresh_stale`): present in
  `jobrun.py`, `app.py`, `api.py`. Optional WP1 items: `no_sdk` text added; `js_number` left in `settings.py` (moving it
  is cosmetic and touches three modules). Deviations 1-3 recorded in DESIGN 2.7; the others are internal or already
  described (5: retry-after 0 uses the normal backoff; 11: IDNA 2003 for non-ASCII Ollama hosts; 13: JS prototype
  quirks not emulated).
- WP4 1-3 (wiring in WP6/WP5): present (`app.py` `on_expire`, `api.get_project` `open=1`, `Ops(store, undo, queue,
  engines)`). 4: DESIGN.md edited (keep_lock_free dropped, single-line note, undo position, canonical file, client
  lock lifetime). Deviation 3 (blank rename of the example stores nothing) and 10 (copy from an unreadable project is
  500 `read_failed`) are fix3 behaviour and stay as recorded in WP4's notes.
- WP5: App wiring present; 4.4 updated. Deviation 3 (queue also refuses unknown kind / non-string model / bad `which`)
  matches what the routes answer (the e2e script checks the route answers).
- WP6: 3.7 vs 4.6 settled in 3.7 (the checker already followed 4.6).
- WP7 1: rows added, EXCEPTIONS reduced to the startup line; 2: DESIGN 8.4, 8.7, 12, 11.5 updated; 3: view.js fixed.
- WP8 (race of a new project's events): already fixed by WP7 (`announced`).

## Tests

- Whole suite before any change: 690 passed, 46 skipped (browser tests: no Playwright in the project venv) in 54 s.
- Browser tests with WP7's scratch venv (`work/WP7/pwvenv`, `PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers`), after the
  view.js change: `tests/browser` 45 passed, 1 skipped (the dropped claude.ai scenario).
- After all changes (final runs): project venv `/home/user/.venvs/cbm/bin/python -m pytest -q` from the repository:
  698 passed, 46 skipped in 52 s (the 8 new tests included; the skips are the browser tests). WP7's Playwright
  venv (no anthropic package there): 716 passed, 28 skipped in 63 s (browser tests run; Claude API tests skipped).
  `tests/test_llm.py` alone: 38 passed. No failures in any package.

## End-to-end HTTP check

Script: `/tmp/claude-0/s/774633803909/scratchpad/py/work/INTEGRATION/e2e.py` (run with the project venv; exit 0 when
every check passes; its temp folder is removed on success). It starts the mocks in-process on 9581/9582, writes a
`.env` (dummy key `test-key`, `ANTHROPIC_BASE_URL`, `OLLAMA_HOST`, `OLLAMA_MODEL`) in a temp folder, and runs
`python -m canon_beat_mapper serve --port 9580 --env <.env> --data <temp>/data` with `CBM_TEST=1 CBM_LOCKCHECK=1
CBM_TEST_PING_S=2` and the proxy/ANTHROPIC_/OLLAMA_/CBM_ variables stripped. 250 checks, all passing, twice in a row:

- static files (7 paths, HEAD, CSP and headers), every guard of 5.1 (x-cbm, Origin, Sec-Fetch-Site, Host, OPTIONS),
  404/405 with `Allow`, bad JSON, non-object body, a 9 MiB body answered 413 (drained, not a broken pipe);
- event stream: hello/config/projects/jobs order, ping, `project`/`projects`/`jobs`/`progress`/`jobEnded` events
  (6.2 keys), `seq` never going back, a second stream of a client ending the first;
- routes 2-7: config with probe, models (engine and provider forms, both refusals), test, settings (applied, `.env`
  comment kept, `config` event, refusal, a hand edit of `.env` seen on the next request), prefs (and `bad_engine`),
  `/api/llm` streamed to `done` for both providers;
- routes 8-16: list, example view, story text, fanfics (with and without `exclude`), materialization by
  `toggle_lane` (one project per client, events to the other client), rename/undo, create with quick analysis,
  `add_fanfic` analysed by the Claude API mock and by the Ollama mock (each compared inside the same job),
  `edit_story` (title, text with CRLF stored as LF), `save_beat` new and edit, invalid beat, stale `delete_beat`
  after another client's re-analysis, delete and undo, `copy_fanfic` (queues a compare), `remove_fanfic` and undo
  back to its old place, undo `none` after another client's change, exports svg/html/md/csv/json (size headers, P23
  print figure at zoom 2, none at zoom 1, png refused, example export, `not_analysed`), import (junk, bad UTF-8, a
  re-id with ` (imported)`), delete (event, 410 after, example refused, live jobs cancelled);
- routes 17-22: enqueue (dup, bad engine, unknown kind, original compared with itself, missing story), pause,
  up/down/now/remove/cancel/retry, unknown command 400, unknown job 404, conc clamp, a Claude 529 retried inside the
  call, an Ollama 500 making the job `waiting` and `now` running it, a failed job (`model_not_found`), clear, bulk
  compare-all / unanalysed / on the example with nothing to do, enqueue on the example materializing;
- restart: SIGINT with a running Ollama job and a queued job (exit 0 in under 5 s), `jobs.json` holds both as queued,
  restart keeps them, `paused` and `conc`; both finish after resuming; a second server on the same data folder exits 1;
  `import` from the command line while the server runs is refused; no lock rule broken and no traceback in the log.

No failure of the program was found; the four first-run failures were mistakes in the script (the package was not
importable from the temp folder; a fanfic's analysis compares inside its own job, not in a second job; a single Claude
529 is retried inside the call; the Ollama mock's missing model is named `missing-model`; `match.rel` must be
same/altered/inverted even when `o` is null).

## Open issues (for part 2 or later)

- `spec/strings-harness/fates.py` (outside the repository) still has the `2.3` EXTRA row; it repeats the new 10.2 row
  and can be dropped there, then `fates.json` remade.
- `tests/test_exports.py` keeps its pre-P23 branch (WP1b request 2); harmless, removable once the golden is final.
- Not re-verified here: a wheel build (no setuptools in the venv, none in uv's offline cache, Debian's setuptools
  fails on `install_layout`); WP1a's check found `web/**` and `data/*` in the wheel, and `web/**/*` covers `web/app/`.
- WP6 open issues stand: `HOST=localhost` binds the first `getaddrinfo` result only.
- WP7 open issues stand: the hidden-tab stream close is not browser-tested; a deletion announced while a project is
  opening is noticed only at the next request.
- The JavaScript files at the root (index.html, server.mjs, package*.json, test/*.mjs) and `node_modules/` in
  `.gitignore` are for the final integrator step.

---------------------------------------------------------------------------------------------------------------------

# Integration notes, part 2 (2026-12-09)

Integrator part 2: the program walked through in Chromium (Node Playwright), its look compared with the JavaScript
version screen by screen, two bugs fixed, the Node version removed (D26), the whole suite run again. Nothing committed;
no process left running at the end.

## Set-up (scratch, outside the repository)

All in `/tmp/claude-0/s/774633803909/scratchpad/py/e2e/`:

- `lab.py` (project venv): mock Claude API on 9591 and mock Ollama on 9592 in-process; the program as a subprocess on
  9590 (`python -m canon_beat_mapper serve --port 9590 --env <lab>/env/.env --data <lab>/dataN`, `CBM_TEST=1
  CBM_LOCKCHECK=1`, proxy/ANTHROPIC_/OLLAMA_/CBM_ variables stripped); a control server on 9593 (`/start {fresh}`
  rewrites `.env` and takes a new data folder, `/stop {sig}`, `/restart`, `/delay`, `/fail`, `/state`, `/log`, `/quit`).
- `lib.js`: helpers (pages with offline fonts, toast recording, `newProject`, `addFic`, `waitJobsIdle`, checks).
- The JavaScript version for comparison: `node /home/user/fanfic_fix3/server.mjs --port 9595` with its own `.env` in
  `work/INTEGRATION2/fix3env/` pointing at the same mocks (started with `ANTHROPIC_BASE_URL` and the proxy variables
  unset: the shell's `ANTHROPIC_BASE_URL` otherwise wins over `.env`).
- Old browser tests (`scratchpad/e2e/t1.js`-`t11.js`) adapted into the scenarios below (t1/t3/t4: s01-s03; t2: s04,
  s08 and `compare.js`; t5/t11 engines: s05, s08; t6/t10 tabs and order: s02, s06; t7 files: s05; t8/t9 layout: s08
  and the 720/390 px comparisons).

## Walkthrough: scenarios and results (final run, after every change)

| Script | Covers | Result |
|---|---|---|
| `s01_boot_new_analyse.js` | example with scores and map; engine list and default; new project; add fanfics; analyse with quick, Claude API (mock) and Ollama (mock), progress, remembered engine | 35/35 |
| `s02_queue.js` | queue panel: pause/resume, reorder, concurrency 1-2, stop, retry, waiting job with countdown and Retry now, failed job (missing model), remove, clear, pill and its Stop, Compare again, Compare all, a second page seeing the concurrency | 42/42 |
| `s03_edits.js` | rename, edit a beat, add a beat, delete a beat, undo of each (button and Ctrl+Z), hide/show a lane, match by hand, edit text with re-analysis | 45/45 |
| `s04_zoom_tabs.js` | zoom with buttons, keys (+ - 0) and Ctrl+wheel; P20 (anchor only in view), P21 (focus ring on a notch, Tab to a notch), P22 (0 keeps the focused beat); the five tabs and a fanfic's scores | 56/56 |
| `s05_settings_copy_files.js` | engine settings save (button and Enter), Test buttons, bad key, unreachable Ollama, restore; `config` event in another page; copy a fanfic from another project; exports json/svg/png/html/md/csv downloaded and checked (PNG proportions, P23 zoomed html); import json; junk import refused; delete a project; close the example | 45/45 |
| `s06_tabs_reload_restart.js` | two tabs on one project (rename, fanfic, lane, beat edit, stale beat dialog, deletion); a running job seen in the other tab; reload during a running job (it continues); program stopped and started with a running and a queued job (both finish), offline toast, reconnect | 23/23 |
| `s07_migration_file.js` | fix3 run on 9590 to fill IndexedDB and localStorage, then the Python program on the same address: banner, preferences moved, Import them, one broken record, Dismiss, no database created when none; the page from file:// (start message without Try again); start message with Try again when the program does not answer | 23/23 |
| `s08_dialogs_pan.js` | story dialog model list per engine, Engines on top of the story dialog, Enter in the story title; a notch click zooms in and selects; drag to pan; no sideways scroll at 390 px; title layout at 1280/720/390; a job that ends before the answer that queued it (new) | 18/18 |

All 287 checks pass; no uncaught page error and no console error in any page.

## Look compared with the JavaScript version

`compare.js` (example project: 30 states incl. zoom 50-300 %, a selected canon/fanfic beat, a hidden lane, a notch
click, the five tabs, every dialog, the empty queue panel, 720 and 390 px, a tooltip), `compare2.js` (a project made
through the page in both: hero, map, tabs, beat details, the pill, the queue panel) and `compare3.js` (the queue panel
and pill with a running Ollama job, and with a failed job) screenshot both versions and diff them pixel by pixel
(`cmpdiff.js`; images in `e2e/out/cmp*`). Every state is identical except the text section 10 changes on purpose:

- status line `…saved on this computer.` (was `…saved to this browser.`);
- the engine notes in the run and story dialogs, the engines dialog without the claude.ai fieldset;
- the queue panel note (`The queue runs in the Canon Beat Mapper program: …`);
- times printed to the minute and toasts caught in one screenshot only (timing, not layout).

## Bugs found and fixed

| # | Found by | Bug | Fix |
|---|---|---|---|
| 1 | `compare2.js` (a different beat selected after a fanfic's analysis) | The comparison step of an analyse job was written with `jobKind: 'analyse'`, so the page cleared the selection again after the comparison; fix3 clears it only when the analysis lands. | `canon_beat_mapper/jobrun.py`: `_write(q, j, fn, kind)` takes the kind of the write; `_store_analysis` passes `'analyse'`, `run_compare` `'compare'` (also inside an analyse job). `tests/test_jobrun.py`: the analyse-job test expects `[('analyse', ['fa']), ('compare', ['fa'])]`. `docs/port/DESIGN.md` 6.2: `jobKind` names what the write stores. |
| 2 | s02 failing once in eight runs (no `Analysed …` toast) | A job that ends before the page has the answer that queued it (a new project's quick or fast analysis: the event comes while the example is still open) was dropped by `onJobEnded` (not the open project, not yet in `myJobs`), so its toast never showed. | `web/app/base.js`: `unclaimedEnds` (job id -> `jobEnded` event, last 50). `web/app/net.js`: `onJobEnded` keeps such an end; `claimJob(id)` (used by `noteJob` and the bulk answer) adds the id to `myJobs` and announces a kept end; the queued toast now comes before the claim in `sendJob` and `sendBulk`. `tests/browser/test_smoke.py::test_new_project_catches_up_with_events_before_its_answer` now also waits for the `Analysed “Romeo and Juliet”.` toast and checks it shows once (fails with the fix switched off, passes with it); s08 checks the same with the answer held 1.5 s. DESIGN 8 (`jobEnded` handling, globals table). |

## Node version removed (D26)

- Deleted: `server.mjs`, `package.json`, `package-lock.json`, `index.html` (root), `test/fake-llm.mjs`,
  `test/mock-anthropic.mjs`, `test/mock-ollama.mjs`, `test/server.test.mjs` (and the empty `test/` folder).
- `.gitignore`: `node_modules/` dropped.
- `tests/mocks/{fake_llm,mock_anthropic,mock_ollama}.py`: the first docstring line says they are ports of the Node
  version's mocks (the files they named are gone).
- `docs/port/README.md`: state paragraph (integrated; the JavaScript version is removed and stays in the history at
  3e0c07b, which is an ancestor of this branch).
- `README.md`: already describes only the Python program (checked: no Node, npm or server.mjs instructions); unchanged.
- Nothing in `tests/` reads the removed files (the golden fixtures are frozen copies; `test_server_port.py` asks for
  `/server.mjs` only to check it is not served).

## Tests

- Whole suite, project venv, from the repository: `/home/user/.venvs/cbm/bin/python -m pytest -q`:
  **698 passed, 46 skipped** in 55 s (the skips are the browser tests: no Playwright in that venv).
- WP7's Playwright venv (`work/WP7/pwvenv`, `PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers`): whole suite **716 passed,
  28 skipped** in 65 s (browser tests run; the Claude API tests skip without `anthropic`); `tests/browser` alone 45
  passed, 1 skipped (the dropped claude.ai scenario).
- Browser walkthrough: 287/287 checks (table above). `tests/test_jobrun.py tests/api`: 77 passed after fix 1.

## Deviations

None new. The two fixes follow fix3's behaviour and are written into DESIGN 6.2 and 8.

## Open issues

- A job's end toast can come up to 100 ms before the coalesced `jobs` snapshot, so the pill may still read
  `Analysing …` for that long; not visible as a difference in the comparison.
- In the race of fix 2, the `Analysed …` toast of a new project's Claude/Ollama analysis can come before its
  `… queued with …` toast (the caller shows that one after the answer); rare and harmless.
- A `GET` of a project between its `store.update` and the `undo.push` can report `undo.available: false` for a
  moment; the op's answer sets it right.
- Still standing from part 1: the hidden-tab stream close is not browser-tested; `fates.py`'s `2.3` EXTRA row;
  `test_exports.py`'s pre-P23 branch; wheel build not re-verified; `HOST=localhost` binds the first address only.
- `ruff` with an extended rule set flags pre-existing style points in `tests/mocks/fake_llm.py`,
  `tests/mocks/mock_anthropic.py` and the deliberate NaN test `v == v` in `jobrun.py`; untouched.
- The zoom slider is compared visually but not dragged by a script.
