# WP8 notes (page views and dialogs: view.js, dialogs.js)

State on 2026-12-09: done. Written against DESIGN 7, 8 (8.2-8.5, 8.9), 10.1-10.3 and 11.5, from the browser
version's display and dialog code (fix3 `index.html` lines about 1838-2299, 2669-2760 and the dialog section).

Files:
- `canon_beat_mapper/web/app/view.js`: hero, map (`mapSVG`, lanes, zoom, focus), detail strip, the five tabs, the queue
  panel display (`jobDyn`, rows, 1 s refresh), tooltip. Draws P, SC, VD and JQ as the program sent them; no
  computing (`computeAll` is gone), `srvNow()` for retry countdowns, `JQ.paused`, `j.resumable`, `#bUndo` follows
  `undoAvail`, the status line follows `P.sample`. Fixes B1-B3 (escaping), wordings W1-W3, and P19 (8.9).
- `canon_beat_mapper/web/app/dialogs.js`: toasts, confirm box, story dialog (new project, add fanfic, edit: text loaded
  from `/stories/{sid}/text`, only changed fields sent), copy-from-other (`/api/fanfics`, `copy_fanfic`), beat dialog
  (`save_beat`/`delete_beat` with base fingerprints, `matchSkipped` toast, stale dialog), run options (`sendJob`),
  engine settings (`/api/settings`, `/api/test`, `/api/models`), exports (`exportFile` from net.js, PNG drawn here).
- `tests/browser/test_views.py`: golden-tabs parity (27 of the 28 scenarios of `tests/golden/tabs/golden-tabs.json`
  drawn by the live page from view-form data) and the P19 test. Uses WP7's `tests/browser/conftest.py` fixtures
  (`server`, `pages`), so it is skipped without Playwright and Chromium, and fails on any uncaught page error.

## Tests

- `/home/user/.venvs/cbm/bin/python -m pytest tests/browser/test_views.py -q`: 29 skipped (that venv has no
  Playwright, so WP7's conftest skips the folder).
- With a scratch venv that has Playwright 1.63 and the Chromium of `/opt/pw-browsers` (`PLAYWRIGHT_BROWSERS_PATH`):
  `tests/browser/test_views.py` 28 passed, 1 skipped (`example-claude-ready-legacy`: the claude.ai engine is gone,
  D14) in about 11 s; the whole `tests/browser` folder with WP7's smoke tests: 44 passed, 1 skipped in about 26 s.
- The P19 test was checked to fail with the browser version's `dimOK` and `revealSel` put back (scratch copy).
- Whole suite (`/home/user/.venvs/cbm/bin/python -m pytest -q`): 690 passed, 45 skipped (the browser tests) in about
  54 s; no failures in other packages.
- Manual smoke runs (scratch scripts, live server on port 0 with the mocks): every dialog, the queue rows for each
  status, tooltip, zoom, exports (svg, png, csv, md, html, json), the stale beat dialog after another client's delete,
  a double Enter in the beat dialog (one save), and the edit dialog's loading state. No page errors.
- One run of the browser folder hung in WP7's smoke tests and one failed (`'Analysed “Lark Song”.' == 'Undone.'`)
  while WP7 was still editing `net.js` and `test_smoke.py`; after their edits both modules pass together.

## Deviations

- Golden expectations get the 10.1 wordings W1 and W2 and the escaping fixes B1 (fic title in the character cards;
  `esc` also turns `'` into `&#39;`), B2 (model name in the engine label) and B3 (unknown beat weights), applied in
  `ported()`; the golden file itself is not changed.
- `mapSVG(exp, availW, z)` keeps its `exp` branch (the PNG/SVG export uses the program's SVG, but the design keeps the
  signature).
- `exportSvg` is gone: `exportFile('png')` (net.js) fetches the SVG with the PNG's name and size and `svgToPng` draws
  it. `plainDownload` takes a Blob only (`MIME` is gone); `saveFile` reads the blob's text for the `showOut` fallback.
  The export catch also maps `not_analysed` to "Analyse the original first."
- `saveEngines`: no app-mode check; the answer goes through `setCfg` (net.js). "Saved to .env. Checking…" is replaced
  by "Saved to .env." once the status is redrawn (the model list refresh runs in the background, not awaited, so a
  test of the key is not held up to 35 s).
- `updEngStatus` is unchanged: without the SDK the program's state already says "Install the anthropic package (pip
  install anthropic)", so no `sdk` branch was added.
- Strings with apostrophes are written in double quotes and the "Not saved…" message is built from whole literals, so
  the 10.3 string check finds them verbatim.
- `saveBeat`/`deleteBeat` return while `#dbOk` is disabled (a request in flight), so a second Enter cannot send twice.
  `beatDlgGone()` is a new helper for their pid check (8.3): close, redraw, and the stale-dialog toast as an
  error.
- The edit dialog sends only the fields that differ from what it loaded (title and author trimmed); the browser
  version rewrote all three.
- P19: only `dimOK` and the `revealSel` guard changed, as the design's code says; the canon ring of a selected fic
  beat whose lane is hidden still shows (it marks the matched canon beat, which is visible).

## Requests

- WP7 (net.js): a race when a new project is made with "analyse now". The `project` events for the new pid arrive
  while `P` is still the example, so `onProject` drops them; `openAnswer` then installs rev 1 and the rev 2 written by
  the quick analysis is never fetched until another event. Seen in a smoke run: events (pid, 1), (pid, 2) before the
  answer (pid, 1). Suggest: remember the newest rev announced for any pid and have `openAnswer`/`openProject` fetch
  again when it is newer than the rev installed.
- None other. (Literals the port no longer has verbatim, such as `engNoteText`'s claude text and `.env.example`, are
  already in WP7's `tests/test_strings.py` EXCEPTIONS or found in the Python modules it now scans.)

## Open issues

- The browser tests need Python Playwright and Chromium; the project venv has neither, so they are skipped there.
- One toast at a time: a toast shown after an action (for example "Undone." or "Added “…”.") can be replaced at once by
  the `jobEnded` toast of a job that ends at that moment. As in the browser version; not changed.
