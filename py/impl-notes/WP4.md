# WP4 notes (storage, operations, undo, project payload)

State on 2026-12-09: done. Files: `canon_beat_mapper/normalize.py`, `store.py`, `undo.py`, `ops.py`, `payload.py`,
and `tests/test_normalize.py`, `test_store.py`, `test_undo.py`, `test_ops.py`, `test_payload.py`.

An earlier run wrote all ten files (checkpoint e310d3c). This run reviewed them against DESIGN.md 2, 3, 5.5, 6, 7 and
12 and against fix3 (`index.html`, `server.mjs` at 3e0c07b), and fixed:
- `undo`: undoing the removal of a fanfic put the story back last; it now goes back to its old position
  (`Diff.before_sids`, step entry `index`), so the story order equals the one before the op, as fix3's whole-project
  snapshot restored it.
- `ops`: renaming the example to a blank or unchanged name stored a copy of the example; fix3's `#pname` handler
  returns before `mutate`, so nothing is stored now (`_Plan.materialize_unchanged`).
- `ops.save_beat` rule 5 (match points to a deleted canon beat) applied also when the request had no match box
  (`base.alFp == ''`); fix3 checks the match only when the box is shown.
- `store`: the file got `serialize(p)`, not the canonical form; a dangling `ficIds` entry could reach the disk while
  `get()` gave the repaired form. It now writes `serialize(hydrate(serialize(p)))` (design I6).
- Deeply nested JSON (Python's `json` parses it, but the walk hits RecursionError): import gives 400 `invalid` with
  the "not a project file" message; a stored file like that is treated as an unreadable file; prefs fall back to
  defaults.
- Prefs: an infinite `queue.conc` raised OverflowError; it is clamped before `int()`.
- An invisible U+FEFF literal in `read_project_file` (and its test) is now written `'﻿'`.
- `test_create_project` compared `created == updated`; store.create sets `updated` itself, so the two can differ by
  a millisecond (flaky in the whole suite). It now checks `created <= updated`.

## Tests

`/home/user/.venvs/cbm/bin/python -m pytest tests/test_normalize.py tests/test_store.py tests/test_undo.py
tests/test_ops.py tests/test_payload.py -q`: 127 passed (also on Python 3.10 via
`uv run --no-project --python 3.10 --with pytest`). Whole suite: 265 passed, 1 skipped (`jscompat/stringify.json`
golden not frozen yet). No failures in other packages.

Timing on a 20 MiB project (scratch script `work/WP4/timing.py`): `js_json` 0.09 s, create 0.13 s, update 0.25 s,
get 0.07 s, `project_view` 0.56 s; a small project's update about 7 ms. No view cache was needed.

## Deviations

1. Match note is single-line (`line()`), as fix3's `<input id="dbNote">`; design 5.4 rule 3 says multi-line.
2. save_beat rule 5 applies only when `base.alFp != ''` (a match box was shown); a `match` sent with `alFp ''` is
   ignored, as fix3 ignored the hidden box. `matchSkipped` is `alFp != '' and not match_ok`.
3. A blank or unchanged rename of the example answers with the example and stores nothing; every other op that
   changes nothing on the example still materializes it (design 5.3), because the page called `mutate` for them.
4. `import_file(client: str | None, text)`: no `keep_lock_free` keyword (design 6 names it but never says what it
   does); `client` None means the command line and drops no undo stacks.
5. Client locks are refcounted and dropped when no one holds or waits for them, not in `forget_client` (design 6
   line "dropped in forget_client"); a lock dropped while held could let two requests materialize the example.
   `forget_client` drops only the example map entry.
6. Undo puts a removed story back at its old index (or last if the project has fewer stories now). Design 5.5 does
   not say where; fix3 restored the whole snapshot, so the old position.
7. The store writes the canonical form (see above); design 3 says `serialize(p)`. They differ only for a project
   that is not canonical (dangling ficIds etc.).
8. normalize extras beyond design 7.2, all from the page's tolerant reading: non-string `engine`, `model`,
   `analyzedAt`, `textEdited` become null; non-string `author`/`text` become ''; a beat without `o` gets `o: null`;
   a missing `sim` is not added; duplicate story ids are dropped (first wins); `hydrate` keeps only string ficIds.
9. Rename normalises the name to one line, although fix3's `#pname` is a textarea (it allowed a newline that the
   list then showed collapsed). NAME_MAX is checked after that.
10. copy_fanfic: a source project that exists but cannot be read gives the store's 500 `read_failed`; only a missing
    project or story gives 410 `gone` (design names only the 410).
11. A new project's `created` and `updated` may differ by a few ms (store.create sets `updated`).
12. Deep JSON: 400 `invalid` on import, unreadable-file handling for a stored file (see above).

## Requests

1. WP6 (server): call `ops.forget_client(client)` together with `undo.drop_client(client)` on client expiry
   (`on_expire`), and call `ops.forget_client(client)` when a client opens the example (`GET ...?open=1`), so its
   next edit makes a fresh copy, as fix3 did.
2. WP6: route 15 and the CLI import call `ops.import_file(client_or_None, text)` (no `keep_lock_free`); route 9 calls
   `ops.create_project(client, body)`; DELETE calls `ops.delete_project(pid, client)`; route 13 calls
   `ops.run(pid, name, client, body)` (`name == 'undo'` included). Enqueue and bulk on the example: hold
   `ops.client_lock(client)` and call `ops.resolve_or_materialize(pid, client, check)`.
3. WP5 (queue) and WP3 (engines), used by `ops` through the constructor `Ops(store, undo, queue, engines)`:
   `queue.enqueue(client, pid, kind, sid, *, eng=None, model=None, deep=False, remember=False, quiet=False)` (design
   6; ops never passes `quiet`) returning `{pid, job, dup, ahead}` and raising ApiError on refusal (ops turns that
   into `jobError`; the op itself stands); `queue.cancel_where(pid, sid=None) -> int`;
   `engines.default_engine() -> str`. Ops calls them only after the project lock is released. Tests use fakes.
4. DESIGN.md owner: define or drop `keep_lock_free` in `import_file` (design 6); change 5.4 rule 3 to a single-line
   match note; say in 5.5 that undo of a removed story restores its position; say in 3 that the file holds the
   canonical form; move "dropped in forget_client" for the client lock to "dropped when unused".

## For other packages

- `store.atomic_write(path, data)` and `store.save_err(e)` are public: WP5 can use them for `jobs.json`. WP3 writes
  `.env` with mode 0600 itself.
- Locks for the WP6 lock check: `ProjectStore` per-project RLocks (`lock(pid)`) with `_locks_lock` and `_list_lock`
  as leaves; `UndoStore._lock` (leaf); `Prefs._lock` (leaf); `Ops._map_lock` (leaf); per-client locks
  (`Ops.client_lock`, taken before a project lock, never inside one). `follow` hooks (enqueue, cancel) run after the
  project lock is released.
- `Update.project` and the `Diff` records are shared with undo steps: treat them as read-only.
- `payload.project_view(p, sample=...)` and `payload.answer(p, client, undo, ...)` build the answers of design 5.3;
  `payload.fanfics(store, exclude)` is the copy dialog list.

## Open issues

None blocking. The API-level import/export round trip (`tests/test_projects_api.py`) belongs to WP6.
