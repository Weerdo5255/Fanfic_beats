# Review fixes: integration of the fixers' work (2026-12-09)

Four fixers changed the port to fix the confirmed findings of the adversarial review (groups: core, Python engines,
server and packaging, page). This step carried out every request in their reports, ran the whole suite with both
virtual environments, ran the integrator's browser walkthrough (s01-s08) against the program on ports 9760-9763, and
fixed the one defect the walkthrough showed. Nothing was committed and git state is unchanged. No process is left
running; ports 9760-9779 are free (9760 had only TIME_WAIT sockets for a minute after the lab stopped).

## Findings: fixed and skipped

All findings are now fixed. The two that a fixer could not finish in their own files (core 2, server 2) were finished
in this step from their requests.

| Group | Finding | State | Where |
|---|---|---|---|
| core | 1 `parse_json` kept unlimited-size integers (import 500, CLI traceback, other digits in exports) | fixed by the fixer | `jscompat.py` |
| core | 2 lone surrogates in project names crash `list`/`import` on the command line | **skipped by the fixer, fixed here** (its request) | `cli.py` |
| engines | 1 Claude error event mid-stream (HTTP 200 + SSE `error`) failed the job instead of retrying | fixed by the fixer | `providers/anthropic.py` |
| engines | 2 Analyse all with the quick engine left some fanfics uncompared | fixed by the fixer | `jobrun.py`, `queue.py` |
| engines | 3 a Claude stream without `message_stop` was taken as a reply | fixed by the fixer | `providers/anthropic.py` |
| engines | 4 lone surrogates made every Claude API request fail locally | fixed by the fixer | `providers/anthropic.py` |
| engines | 5 no 10 s connect timeout (Ollama, Claude API), wrong error text | fixed by the fixer | `providers/ollama.py`, `providers/anthropic.py` |
| engines | 6 `OLLAMA_HOST` with a bracketed IPv6 literal and no port | fixed by the fixer | `providers/ollama.py` |
| engines | 7 stale P18 gap note after a retry that reads the text in one request | fixed by the fixer | `llm.py` |
| engines | 8 Ctrl+C / SIGTERM during the startup probes gave a traceback | fixed by the fixer | `app.py` |
| server | 1 a data folder that cannot be created or written gave a traceback; `export example` created the data folder | fixed by the fixer (cleanup moved into `App.start` here, see below) | `cli.py`, `app.py` |
| server | 2 a project file of the wrong shape answered 500 `internal` / CLI `KeyError` | **partly fixed by the fixer (tests, design), finished here**: the shape check in `store.py` | `store.py` |
| server | 3 `.gitignore` did not ignore `.venv/`, `build/`, `dist/`, `node_modules/` | fixed by the fixer | `.gitignore` |
| server | 4 README did not say to activate the venv in each new terminal | fixed by the fixer; start message and `.venv` hint added here (its requests) | `README.md`, `index.html`, `app.py` |
| page | (14) a job that fails at once: its error toast replaced by a stale queued toast | fixed by the fixer | `net.js`, `base.js` |
| page | (3) a second open tab still offered the migration and imported every old project again | fixed by the fixer | `net.js`, `main.js` |
| page | (15) title/author typed while the Edit text dialog loaded were not saved | fixed by the fixer | `dialogs.js` |
| page | (16) Import them again after an interrupted import duplicated projects | fixed by the fixer | `net.js` |
| page | (17) status stayed `Not connected` after a reconnect with a request under way | fixed by the fixer | `net.js` |
| page | (18) the start message left the page behind it usable by keyboard | fixed by the fixer | `net.js` |

Skipped: none.

The page fix for (14) also closes the INTEGRATION.md part 2 open issue "a new project's `Analysed …` toast can come
before its `… queued with …` toast".

## Requests from the fixers and what was done

Core fixer:
- cli.py (finding 2): done. `_list` and `_import` print names through `lone_to_fffd` (import changed to
  `from .jscompat import js_lower, lone_to_fffd`). Regression test `tests/test_cli.py::
  test_list_and_import_write_lone_surrogates_in_names_as_fffd` (subprocess, `PYTHONIOENCODING=utf-8`, also passes
  `--env` so the repository's `.env`, if any, is not read).
- DESIGN 2.1: done (`parse_json` integer rule; `js_json`/`js_num` int rule now `abs(v) < 2**53`).

Engines fixer:
- DESIGN 2.7 Claude error rules: done, the four additions as a numbered list after the "Everything else in server.md
  10.3-10.6 … is unchanged" note; `client_for` comment shows `anthropic.Timeout(1800, connect=10)`. New 10.2 row for
  `The request could not be sent: <detail>`.
- DESIGN 2.7 Ollama transport: done (connect limit, `unreachable` vs idle `timeout`, socket timeout only, default port).
- DESIGN 2.11 signals: done (handlers first in `App.start`, the probe wait stops on `stop_event`, `App.signal`).
  The optional extra `install_signal_handlers(app)` call in `cli._serve` was **not** added: `App.start` already
  installs the handlers first on the main thread, so a second call in `cli` would only repeat it.
- DESIGN 4.9 handshake: done (new paragraph; `before_orig` also added to the 2.10 `JobQueue` listing).
- DESIGN 4.9/2.6 P18 (optional): done in 2.6 (the single-request read sets `ctx.cp = None`; the note reports only the
  gaps of the read that made the map; `p18.diff` keeps the old checkpoint, no golden covers it). `p18.diff` and the
  goldens were left as they are (optional, the goldens pass).
- errors.py (optional): done. `retryable` makes an `api_error` final only for `400 <= status < 500` (not 408/409);
  `tests/test_errors.py::test_retryable` also checks status 0 and 200; DESIGN 2.3 explains the difference from the JS
  rule (none for any status the JS sees).

Server and packaging fixer:
- store.py shape check (needed): done, the fixer's patch (`_shape_ok`, reason `its project data is not in the expected
  shape`). Unit tests in `tests/test_store.py`: `test_a_project_file_of_the_wrong_shape_is_read_failed_and_not_listed`
  (the two requested payloads plus five more: story id not its key, non-string title, `al` a list, `hidden` a string,
  `originalId` a number; get() is 500 `read_failed` with the exact text, list() skips it with the log line, delete()
  still removes it) and `test_the_shape_check_accepts_what_the_program_writes` (created projects, the example, and a
  file with every optional field null). The two strict `xfail` markers were removed from `tests/api/
  test_projects_api.py` and `tests/test_cli.py`; both tests pass.
- `#startMsg` and `tests/test_strings.py` (recommended): done, the requested text with the two activate commands in
  `<code>`; the literal in `test_new_page_texts_present` changed to match.
- app.py `.venv` hint (optional): done. `app.venv_hint()`: when the anthropic SDK is missing, this Python is not a
  virtual environment (`sys.prefix == sys.base_prefix`) and the folder holding the package has `.venv`, the startup
  lines add `If you installed it in .venv, start the program with .venv/bin/python -m canon_beat_mapper, or activate
  .venv first.` (`.venv\Scripts\python` on Windows). DESIGN 9.4 and the 10.2 CLI row name it. Test
  `tests/test_app.py::test_venv_hint`.
- app.py StartError cleanup (optional): done. `App.start` raises `StartError(cant_use_data(path, e))` when
  `DataDir(...)` or `data.lock(...)` raises `OSError` (new helper `app.cant_use_data`, which `cli._cant_use` now uses
  too, so the text is in one place); the `except OSError` branch in `cli._serve` is deleted. Test
  `tests/test_app.py::test_a_data_folder_that_cannot_be_used_is_a_start_error` (restores pytest's signal handlers,
  which `App.start` replaces on the main thread); the fixer's CLI subprocess tests still pass. DESIGN 2.11 startup
  step 2 and the `app.py` listing updated.

Page fixer:
- DESIGN 8.4 `jobEnded` bullet (held ends, `announceHeld`, `claimJob` on a timer): done.
- DESIGN 8.4 hello handling (`Saving…` while a request is under way): done.
- DESIGN 8.7 migration (Web Locks, `cbm:imported`, `endMigration`, `storage` event): done, new paragraph.
- DESIGN 8.7 start message `inert`: done.
- DESIGN 8.8 tables: done (`heldEnds`; `announceHeld`, `importOld`, `importedIds`, `endMigration`).

Also: `tests/golden/strings/fates.json` was made again with `fates.py` after the 10.1/10.2 edits (rows changed: the
start message, the CLI row; one new row; no `changed`/`removed` row moved, so no literal changed fate); new sha256
`e7a87eb6f7d1f401b20456634a4b422da8d681572d5ae57c75875344a2dcc6a2` in `tests/golden/SOURCE.md` with a note. Rerunning
`fates.py` on the final DESIGN.md gives the same bytes. DESIGN.md has a "Review fixes" revision note at the end.

## Defect found by the walkthrough and fixed here

The first walkthrough run (all 287 checks passing) left one traceback in the program's output during s06:
`ConnectionResetError` from `http.server`'s `handle_one_request` reading the next request line, printed by
socketserver's default `handle_error`. A browser that resets an idle kept-alive connection (tab reloaded or closed)
makes the program print a traceback in the user's terminal; Node prints nothing. It is not a regression of the fixes
(`server.py` was unchanged since HEAD; reproduced with a raw socket and `SO_LINGER 0`: one traceback per reset).

Fix: `server.Server.handle_error` returns silently for `ConnectionError`/`TimeoutError` and keeps socketserver's
report for anything else. Test `tests/api/test_server_port.py::
test_a_kept_alive_connection_reset_by_the_client_prints_no_traceback` (reads the whole answer, then resets; fails
without the fix, passes with it). DESIGN 2.11 `server.py` listing updated. Second walkthrough run: no traceback.

## Files changed in this step

- `canon_beat_mapper/cli.py`: `lone_to_fffd` in `list`/`import`; `_cant_use` uses `app.cant_use_data`; the
  `except OSError` branch of `_serve` removed.
- `canon_beat_mapper/app.py`: `cant_use_data`, `venv_hint`; `App.start` turns a data-folder `OSError` into
  `StartError`; the hint after `NO_SDK_LINE`.
- `canon_beat_mapper/store.py`: `_shape_ok` and its check in `_parse_file`.
- `canon_beat_mapper/errors.py`: `retryable` 4xx rule.
- `canon_beat_mapper/server.py`: `Server.handle_error`.
- `canon_beat_mapper/web/index.html`: `#startMsg` text.
- `tests/test_cli.py`, `tests/test_store.py`, `tests/test_app.py`, `tests/test_errors.py`,
  `tests/api/test_server_port.py`, `tests/api/test_projects_api.py` (xfail removed), `tests/test_strings.py`.
- `tests/golden/strings/fates.json`, `tests/golden/SOURCE.md`.
- `docs/port/DESIGN.md`: 2.1, 2.3, 2.6, 2.7, 2.10, 2.11, 4.9, 8.4, 8.7, 8.8, 9.4, 10.2, revision notes.

## Tests

- Before this step (fixers' tree): project venv 725 passed, 52 skipped, 2 xfailed.
- After: project venv (`/home/user/.venvs/cbm/bin/python -m pytest -q`): **739 passed, 52 skipped** in 72 s.
  Playwright venv (`PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers …/WP7/pwvenv/bin/python -m pytest -q`): **756 passed,
  35 skipped** in 86 s (browser tests run; the Claude API tests skip, no anthropic package there). No failures.
- Browser walkthrough: `lab.py` and s01-s08 copied to `work/review/retest/` with the ports changed (9590-9593 ->
  9760-9763; s05's unreachable Ollama 9599 -> 9769). s07 needs a fix3 `.env` pointing at the mocks: a copy of
  `work/INTEGRATION2/fix3env/.env` with only the ports changed is in `work/review/retest/fix3env/`, and s07's `ENVDIR`
  points there. Run twice (before and after the `handle_error` fix): 35, 42, 45, 56, 45, 23, 23, 18 = **287/287 both
  times**, no console errors, no lock-rule message; logs in `work/review/retest/run1/` and `work/review/retest/`.
- `ruff check` on the changed files: no new findings (the same pre-existing ones as at HEAD).

## Open issues

- Still standing from INTEGRATION.md: `fates.py`'s `2.3` EXTRA row (repeats the 10.2 row), `test_exports.py`'s
  pre-P23 branch, wheel build not re-verified, `HOST=localhost` binds the first address only, the hidden-tab stream
  close is not browser-tested, the pill can read `Analysing …` up to 100 ms after the end toast, `undo.available` can
  read false for a moment between `store.update` and `undo.push`.
- A held job end (page fix 14) is announced only once the page's request queue is idle, so during a long request (an
  import of many old projects) another tab's job toasts wait until it ends. Harmless; noted for completeness.

## Undo follow-up

The two medium undo findings the review set aside, fixed after HEAD 2c4dfb0 (uncommitted, with the `test_engines.py`
port fix kept). Reproduced first with the reviewer scripts (copies in `work/undofix/impl/`, ports 9800):
`t1_undo_copy.py` (undo of a copy or an add with analysis: `none`, and the next undo reverted the rename),
`t5_undo_edit_text.py` (old text back with the new text's beats, no hint), `t6_undo_remove_stale.py` (restored fanfic
with a current-looking comparison against the replaced canon beats); after the fix also `h1_http.py`, `c2.py`,
`http_add.py` and the browser script `undo_copy2.js` (Undo 1 removes the copy with `Undone.`, Undo 2 the rename).

- A (added story kept after its job): `undo.apply_undo` deletes an added story when every field except
  `JOB_FIELDS = (engine, model, analyzedAt, an, al)` still equals the step's after-record (what `jobrun` writes:
  `_store_analysis` sets an/engine/model/analyzedAt and al None or al.stale, `run_compare` sets al). A changed title,
  author, text, textEdited or role still keeps it (`none`; refined after the check, below: `textEdited` is not
  compared, and a hand-edited `an`/`al` keeps it). `Ops._undo` then cancels the live jobs of every story the
  undo deleted (`queue.cancel_where(pid, sid)` after the lock, as `remove_fanfic`). D11 kept: job results are still
  no undo steps.
- B (superseded data shown as current): entries now keep what they were made against: removal entries and `al` entries
  `origFp` (an_fp of the original after the write), `text` entries `at` (the story's analyzedAt after the write).
  `undo._settle` runs as each entry is applied: an `al` put back (with a removed story or by an `al` entry) gets
  `stale: True` when an_fp(original) differs from `origFp`; a `text` put back gets `textEdited =
  edited_after(analyzedAt)` when the story's analyzedAt differs from `at` (refined after the check, below: only when
  that analysis was made from another text). `model.edited_after` is now, but at least 1
  ms after analyzedAt, so the page's `textEdited > analyzedAt` test holds even in the same millisecond. An analysis
  running at undo time: `jobrun._store_analysis` now gets the text it analysed and, when the story's text differs and
  textEdited is not later than read_at (an undo put the older text and textEdited back), sets `textEdited =
  edited_after(read_at)`. A queued job reads the restored text, so nothing is needed there.
- Toasts: `Undone in part: some of it was changed since, in another tab or by an analysis or comparison.` and
  `Nothing was undone: it was all changed since, in another tab or by an analysis or comparison.` (net.js,
  test_strings.py, DESIGN 5.5 and 10.1, DECISIONS D11). `fates.json` regenerated with `fates.py` (only that row's `new`
  text and the section hash changed), sha256 `dd4ebc3b…2259769` in `tests/golden/SOURCE.md`.
- Docs: DESIGN 2.2, 2.9, 4.8, 4.11, 4.13, 5.5 (entry table, steps 2, 5, 6), 11.1, 11.2, 11.5, 13.1 E13 (new: the
  exception to D11's equality rule), 13.2 item 5, revision notes.
- Tests (each new one fails on 2c4dfb0, except the six that pin today's behaviour: the user-field cases and the title
  change by another client): `test_undo.py` (+9: add removed after job writes; add kept for each user field,
  parametrized; removal and `al` entry marked stale after the original changed, not otherwise; text put back after a
  re-analysis keeps the hint, not otherwise; `test_step_entries` has the new `origFp`), `test_ops.py` (+5: add with
  analysis and comparison landed, then undo removes it, cancels its jobs after the lock, next undo is the rename; copy
  after its comparison; title changed by another client still blocks; remove, original re-analysed, undo: stale and no
  score; text edit after its re-analysis), `test_jobrun.py` (+3, real queue and Ops: edit the original with a quick
  re-analysis and its compares, undo: hint, comparisons not stale and pointing at existing canon beats, no further
  step; an analysis running at undo time lands with textEdited after it; undo of an added fanfic whose analysis is
  running cancels it; the `_store_analysis` hook of `test_fanfic_stored_before_the_original_is_compared_once` now
  passes its arguments through), `tests/api/test_projects_api.py` (+1: copy with quick comparison, undo over HTTP),
  `tests/browser/test_smoke.py` (+1: copy from another project in the page, comparison toast, Undo removes it with
  `Undone.`).
- Suites: project venv **757 passed, 53 skipped** (66 s); Playwright venv **775 passed, 35 skipped** (80 s). ruff on
  the changed files: only the findings already at HEAD.
- Left open: an analysis can still write `textEdited` into an added story (an add, then a text edit with re-analysis,
  undone while that analysis runs); that blocks the add's undo (`none`, toast true) (fixed after the check, below).
  Beat-level drift is not marked:
  a fanfic put back after another tab edited or deleted canon beats (the analysis version unchanged) keeps matches to
  a deleted canon beat until compared again (scores already count those as new); an `an` of the original put back by
  undo of a canon-beat edit does not rerun `fix_omitted` on fanfics compared since. Neither is new.

### After the check of the undo follow-up

Five problems from the check (scripts in `work/undofix/checker/`; my copies with ports 9860-9861 and a slow mock
Ollama in `work/undofix/fix2/`). All five were real; all are fixed. Each has a regression test that fails on the first
fix (rebuilt in `work/undofix/fix2/before_tree/`) and passes now.

1. (medium) An add could not be undone once its text edit with re-analysis had been undone: that undo set `textEdited`
   (the "edited after the last analysis" marker), and the add's check counted `textEdited` as a user field (`none`,
   step used up, the next Undo reverted the rename). Also with the analysis run separately, and with a copy.
5. (low) The same through jobrun: an analysis landing after the edit's undo wrote that marker.
   Fix for both: the add's check does not compare `textEdited` (it dates the text; the text is compared).
3. and 4. (low) A false "edited after the last analysis" hint when the analysis stored since was made from the text the
   undo put back (an analysis of the old text that landed after the edit; an edit and its edit back, each analysed).
   In the second case the edit's own `textEdited` entry also turned the second undo into `part`.
   Fix: `textEdited` no longer has its own entry when the text changed with it; the text entry keeps `edited`
   (`textEdited` before and after) and puts back the old value unless the story's analysis since was made from another
   text. Which text an analysis read comes from the new `undo.JobWrites` (`store.job_writes`), recorded by
   `jobrun._store_analysis` under the project lock; when unknown, the analysis's time against the edit's time decides.
2. (low) The add's undo threw away another tab's hand edits of the added story's beats or matches (`all`), while a
   title edit there kept it. Fix: `JobWrites` also records the `an` of each analysis and the `al` of each comparison
   (without `stale` and `omitted`); the add's check accepts a changed `an`/`al` only when it is what a job stored.
   fix3 loses those edits; the port now keeps them, as D11 keeps other tabs' changes. A hand edit undone again no
   longer blocks the add.

`JobWrites` is in memory and bounded (20000 entries), like the undo stacks; its lock is a leaf (lock check wraps it).

Tests: `test_jobrun.py` +8 (real queue, quick and model jobs: the add after its re-analysed edit was undone, twice
parametrized; the add after an analysis that landed under the edit's undo; an edit made while an analysis of the old
text ran; an edit and its edit back each analysed; a hand edit by another client keeps the add, new beat or match;
the add removed after that edit was undone), `test_undo.py` (rules with and without `JobWrites`, the text entry's
`edited`, the time fallback, `JobWrites` itself; the `textEdited` user-field case moved: it no longer keeps an add),
`test_ops.py` (its job-write helpers record in `store.job_writes` as jobrun does), `tests/api/test_projects_api.py` +1
(the add after its re-analysed edit was undone, over HTTP), `tests/browser/test_smoke.py` +1 (the same in the page:
three Undos, each `Undone.`). Manual: `h_s1.py`, `h_s9.py`, `h_hint.py` (HTTP, 9860) and `b_s1.js` (Node Playwright)
give the expected results; the earlier repros `t1`, `t5`, `t6`, `h1_http.py`, `c2.py`, `http_add.py` still do.

Suites: project venv **776 passed, 54 skipped**; Playwright venv **795 passed, 35 skipped**. `fates.json` regenerated:
unchanged (no 10.1/10.2 edit). Docs: DESIGN 2.9, 3.7 lock table, 4.8, 4.13, 5.5 (entry table, `JobWrites`, steps 2
and 6), 11.1, 11.2, 11.5, 13.1 E13, 13.2 item 5, revision note.

Left open (not new): the one-millisecond race where an analysis takes its `readAt`, an edit lands, and only then the
analysis reads the text (its `analyzedAt` predates the text it read); `JobWrites` gives the exact text for the undo
rule, but the page's own `textEdited > analyzedAt` test still shows the hint in that case, as before.
