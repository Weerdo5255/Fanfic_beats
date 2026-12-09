# WP7 notes (page shell, network layer, state and wiring)

State on 2026-12-09: done. Written against DESIGN 8 (all), 5-7, 10.1/10.3, 11.5 and fix3 `index.html` at 3e0c07b
(markup 1-457, helpers, storage/undo/engines/queue/project actions/listeners/boot). Tested against the real Python
server with the mocks, together with WP8's `view.js`/`dialogs.js`.

## Files

- `canon_beat_mapper/web/index.html`: fix3 lines 1-457 with the `claude:search` meta removed, the P21 CSS rule, CSS for
  `.mig`/`.start`, `#migBanner` (`#migText`, `#migGo` "Import them", `#migNo` "Dismiss") under the header bar,
  `#startMsg` (8.7 text, `Try again`) and the five script tags.
- `canon_beat_mapper/web/app/base.js`: helpers and state of 8.2 / fate table (base.js rows); `engState` is the design
  formula; new `lsDel`, `TAB_NAMES`.
- `canon_beat_mapper/web/app/net.js`: status line, `api`, `send`/`idle`, `pidFor`, `op`, `sendJob`, `sendBulk`, `jobCmd`,
  `setQueue`, `applyAnswer`/`applyView`/`installView`/`fetchOpen`, the error table of 8.3 (`sendFailed`), job toasts
  (`jobToast`, `jobFollow`), project actions (`openProject`, `deleteProject`, `createProject`, `importProject`, `undo`,
  `projectGone`, `closeProjDlgs`), `exportFile`, `setCfg`/`probeServer`, the event stream (`openEvents`,
  `closeEvents`, `onEvent` and handlers, `resync`), preference migration, IndexedDB migration, `showStartMsg`.
- `canon_beat_mapper/web/app/main.js`: click dispatcher, map keyboard/pointer handlers, control listeners, document
  keydown with P20/P22, Enter loop with `#fBeat`, banner/start buttons, `visibilitychange` (close the stream after
  2 min hidden, reopen when shown), `start()` (8.7).
- `tests/test_strings.py`, `tests/test_shared_constants.py`, `tests/browser/conftest.py`, `tests/browser/test_smoke.py`.

## Tests

- `/home/user/.venvs/cbm/bin/python -m pytest tests/test_strings.py tests/test_shared_constants.py tests/browser -q`:
  30 passed, 46 skipped (that venv has no Playwright; the conftest skips every test in `tests/browser`).
- Browser tests with a scratch venv (`/tmp/claude-0/s/774633803909/scratchpad/py/work/WP7/pwvenv`: Python Playwright
  1.63 + pytest, `PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers`): `tests/browser` 45 passed, 1 skipped (WP8's dropped
  claude.ai scenario) in about 26 s; run three more times, no flakes. `test_smoke.py` alone: 17 passed in about 15 s.
- Mutation checks: with `applyView`'s rev rule removed the out-of-order test fails (the shown revs go 7, 6, 7); with
  the new-project catch-up fetch removed `test_new_project_catches_up_with_events_before_its_answer` fails.
- Whole suite, project venv: 690 passed, 46 skipped in about 54 s. Whole suite, scratch venv (browser tests on,
  no anthropic package): 708 passed, 28 skipped in about 65 s. No failures in other packages.
- Manual runs (scratch scripts, server on port 0 with the mocks): boot, add fanfic with quick analysis, beat edit,
  undo, second tab, rename, delete, migration banner and start message screenshots. No page errors (the only console
  error is the blocked Google fonts request, which tests refuse on purpose).

## Deviations

1. `op()`, `sendJob()`, `sendBulk()`, `createProject()` apply the answer and handle error answers themselves (the 8.3
   error table lives in `sendFailed`), and resolve the `api()` result (`{ok, data}` or `{ok: false, code, message}`).
   Job toasts of op/new-project answers are the caller's follow-up (8.3), through the shared `jobFollow(r.data)`;
   `sendJob` shows the enqueue toasts itself (fate of `enqueue`). Every queued job id goes into `myJobs`.
2. Globals beyond the 12 interface list, used across files: `createProject(args, {busy})` (WP8's new-project submit),
   `sendBulk(which, {pid})`, `jobFollow`, `jobToast`, `setCfg`, `restStatus`, `probeServer`, `pidFor`, `lsDel`,
   `TAB_NAMES`. `op`, `sendJob`, `sendBulk` take an optional `pid` (the `pid0` of 8.3; default `P.id` at call time).
3. `exportFile(kind)` resolves `{blob, name, w, h}` (`w`/`h` from `X-CBM-Width`/`X-CBM-Height`) and rejects with the
   `api()` error object; `'png'` fetches the svg kind under the PNG's file name.
4. The preference migration and the IndexedDB check run on the first `jobs` event of the first stream (right after
   `hello` and `config`), so the values compared (`SRV.cfg.prefs`, `JQ.paused`, `JQ.conc`) are the program's current
   ones. 8.7 says "after the first hello".
5. Migration import: an `offline` answer stops it, leaves `cbm:migrated` unset and the banner shown (to try again);
   one project gives `Imported 1 project.` (8.7 only has `Imported N projects.`).
6. Script tags use relative paths (`app/base.js`), so a page opened from a file still loads them and shows
   `#startMsg` (8.7 step 1); served by the program they are the same URLs as `/app/...`.
7. Boot also shows `#startMsg` when `GET /api/projects/example` fails.
8. `config` event: besides 8.4's Sources tab and engines dialog, the current tab and the not-ready map are redrawn
   when the default engine or model changed (their Analyse buttons name it; fix3 re-rendered everything after a
   settings save, and another tab now learns of it only through this event).
9. WP8's request (race): `project` events for a pid that is not shown yet (a new project made with "analyse now", a
   materialization, a project being opened) were dropped, so the page could stay on rev 1 after the quick analysis
   wrote rev 2. net.js now keeps `announced` (pid -> newest announced rev; a deletion forgets the pid), and
   `installView` sets `seenRev = max(rev of the view, announced rev)` when the pid changes and calls `fetchOpen()` if
   that is newer. So `applyView(r, {force})` no longer sets `seenRev = r.rev` outright (8.4).
10. A failed rename puts the stored name back in `#pname`.
11. Browser tests: the out-of-order cases hold the answer inside the page (a wrapped `fetch`: the request goes out at
    once, its answer is handed over 1 s late) instead of `page.route`, which would send the request late and so get
    the newest state; the first case adds a rename by another client so the held read is really older. Every view
    the page draws is recorded and must never go back in rev. `rename` stands in for 11.5's `set_title` (no such op).
12. Browser tests, dialog pid checks: deleting the project in another tab closes the story dialog (`closeProjDlgs`,
    as fix3) with `This project was deleted in another tab.`, so the refusal with today's toast is tested with the
    text removed in another tab (`edit && !P.stories[d.sid]`), and the deletion case checks that the dialog closes.
13. `test_strings.py`: page literals are looked for in `web/**` and `errors, jobrun, llm, providers/__init__` plus
    `queue, ops, api, normalize, store, engines`; server literals in 10.3's list plus `app, events, errors, llm`.
    A literal also matches when the code assembles it (Python: every text a string expression can give, with `+`,
    `x if c else y`, `or`; scripts: the glue `' + '` and `' + (x || '` removed). Four `EXCEPTIONS`, each with its
    reason (see Requests 1).
14. `test_shared_constants.py` also checks `ZSTOPS`/`ZMIN`/`ZMAX`, the overall weights read from `scoring.score_fic`, and
    the input `maxlength`s of `index.html` against `constants/shared.json`.

## Requests

1. DESIGN owner / WP1b (`fates.json`, then drop the matching `EXCEPTIONS` in `tests/test_strings.py`):
   (a) 10.2 has no row for the old `The request body is larger than 8 MB.` (now 64 MB);
   (b) 10.1 rows that describe instead of quote: `engNoteText('claude')` (`Claude reads for story function and motive,
   on your own Claude account. Long texts are read in parts.`) and the server-off branch's `.env.example` fragment;
   (c) 10.3's module lists: page text also comes from `queue.py`, `ops.py`, `api.py`, `normalize.py`, `store.py`,
   `engines.py`; server text also from `app.py`, `events.py`, `errors.py`, `llm.py`;
   (d) `Canon Beat Mapper is running at http://…` is printed from `App.url()` (a string check cannot see it; tests/api
   checks the line) - fine as an exception, noted for completeness.
2. DESIGN owner: 12 (WP7 interface) and 8.3/8.4: record deviations 1-4 and 9 (the extra globals, `exportFile`'s
   shape, when the migration runs, the per-pid announced revs); 11.5 says `set_title`, which is `rename`.
3. WP8 (`view.js` `render`): `if (P.sample) setStatus('sample'); else if (statusState === 'sample')
   setStatus('saved');` overwrites `Not connected`, `Saving…` and `Save failed: …` whenever the example is drawn
   (for example the stream drops, then a lane click renders). Suggest `if (statusState === 'sample' || statusState
   === 'saved') restStatus();` (`restStatus` is in net.js and picks `offline`/`sample`/`saved`).

## Open issues

- Browser tests need Python Playwright and Chromium; the project venv has neither, so they are skipped there.
- Closing the event stream after 2 minutes hidden (and reopening on show) is not covered by a browser test.
- A deletion announced while the page is opening that project is not noticed until the next request (`gone` toast).
- One toast at a time: a `jobEnded` toast can replace an action's toast at once (as in fix3); tests read a recorded
  toast list.
