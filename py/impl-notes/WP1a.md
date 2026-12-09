# WP1a notes (foundation code)

State on 2026-12-09: done. Files: `pyproject.toml`, `requirements.txt`, `.gitignore`, `canon_beat_mapper/__init__.py`,
`jscompat.py`, `model.py`, `errors.py`, `example.py`, `data/example.json`, `tests/__init__.py`, `tests/conftest.py`,
`tests/test_jscompat.py`, `tests/test_model.py`, `tests/test_errors.py`, `tests/test_example.py`, plus one added line
in the provisional `tests/golden/SOURCE.md`.

Tests: `python -m pytest tests/test_jscompat.py tests/test_model.py tests/test_errors.py tests/test_example.py -q`:
96 passed, 2 skipped (`jscompat/stringify.json` not frozen yet; `normalize.py` of WP4 not landed yet). Also passed on
Python 3.10 (`/root/.local/bin/uv run --no-project --python 3.10 --with pytest python -m pytest -p no:cacheprovider ...`).
A wheel built from a copy of the tree holds `web/**` and `data/*`, the console script, the extras, and no `tests`.

## What this run checked and changed (the earlier interrupted run's work was reviewed)

- Every expected value in `test_jscompat.py` (all `JSON.stringify`, `String(number)`, `Math.log` cases, trunc, slug,
  toLowerCase, whitespace, Date.parse cases) re-run in Node 22: all equal.
- `data/example.json` and both core fixtures equal what fix3 `3e0c07b` `makeSample()` / `serialize(makeSample())`
  write (regenerated with `work/WP1a/gen_example.mjs`).
- `err_msg` compared with fix3 `errMsg` run in Node for 21 codes x 3 engines, with and without a message: equal except
  the D23 `unreachable` text for `api` (the test table holds the D23 text).
- `jscompat.py`: invisible characters in source (U+1680, U+2028, U+FEFF, U+FFFD ... raw in `JS_WS`, `_WS_CHARS` and
  `lone_to_fffd`) replaced by escapes; integers beyond the double range no longer raise `OverflowError` in
  `js_num`/`js_json`; `js_lower` keeps a normal string normal when it also holds a lone surrogate.
- `model.py`: `fics` skips ids whose story is not a dict (JS `.filter(Boolean)`), `al_fp` encodes plainly (js_json
  output never holds surrogates).
- New: `tests/test_model.py`, `tests/test_errors.py`, `tests/test_example.py`.

## Deviations

1. `trunc(s, n)`: the design writes `js_trim_end(u16slice(s, 0, n - 1)) + '…'`. Implemented: slice the UTF-16 units,
   `trimEnd` as JS does (it stops at a dangling high surrogate), then drop the dangling half. The two differ only when
   whitespace comes right before a cut pair: JS gives `'ab \ud83d…'`, this gives `'ab …'` (JS minus the dangling half,
   exactly D24's allowed deviation), the design's formula would give `'ab…'`. Note for WP2: `map_ref.trunc` keeps the
   lone surrogate (JS-exact), so a parity case that cuts a pair compares under the D24 rule.
2. `.gitignore` has `/data/` (root only) instead of `data/`: `data/` would also ignore `canon_beat_mapper/data/`, so
   new package data (`overpass-metrics.json` of WP2, `env.example` of WP3) would be left out by `git add`. The default
   data folder (`./data` next to `./.env`) is still ignored. `node_modules/` stays until the integrator removes the Node
   files.
3. `js_num`/`js_json` of an int outside the double range: `Infinity`/`-Infinity` (js_json: `null`), as the number
   would be after `JSON.parse`; the design's `js_num(float(v))` would raise.
4. `ms_from_iso` accepts what V8's `Date.parse` accepts for the ISO format (any day 1-31, `24:00:00.000`), and returns
   None for anything else (design: "this exact format").
5. `LlmError`: `status` 0 is stored as None (JS sets `status` only when truthy); `str(e)` is the message, or the code
   when the message is empty.

## Requests

1. Design 10.1/10.2 (whoever edits DESIGN.md; WP1b builds `strings/fates.json` from it): `err_msg` drops the four
   claude.ai-only `errMsg` texts as 2.3 says, but no row lists them as removed, so `test_strings.py` would fail on them:
   `Claude was not allowed for this page. Reload and allow it, or choose another engine.`,
   `Claude is not available in this view.`, `Claude is not available on this account.`,
   `Sign in to Claude again, then retry.` Suggested row in 10.2: "`errMsg` codes `not_granted`, `not_available`,
   `sampling_disabled`, `session_expired` | (those texts) | removed (D14)".
2. Design 13.1 row E10 says "(2.3)" where it means section 2.4. Typo only.

## For WP1b

Scripts in `/tmp/claude-0/s/774633803909/scratchpad/py/work/WP1a/`: `dump_cases.py` + `check.mjs` evaluate the
`STRINGIFY_CASES`/`NUMBER_CASES` expressions of `test_jscompat.py` in Node (the base for `jscompat/stringify.json`,
shape in `SOURCE.md`); `errmsg.mjs` runs fix3 `errMsg`; `gen_example.mjs` regenerates the two core example fixtures
from any index.html.

## For other packages

- `golden(name)` parses the file on every call, so callers may change what they get; a missing file skips the test.
- `test_example.py::test_fixtures_describe_the_same_project` starts running once `canon_beat_mapper/normalize.py`
  exists: it needs `normalize.hydrate` and `normalize.serialize` with the 2.9 signatures (checked here against
  `exports_ref.serialize` and fix3's `hydrate`).
- `trunc`, `u16slice` take and return normal Python strings; `to_js`/`from_js` convert for code that must index UTF-16
  units (the quick engine).
