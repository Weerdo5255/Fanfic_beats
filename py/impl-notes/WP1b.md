# WP1b: frozen goldens

## State

Done. Every golden of design 11.3 is frozen from fix3 `3e0c07b` (clean tree, HEAD of `/home/user/fanfic_fix3`) and
recorded in `tests/golden/SOURCE.md` (commit, date 2026-12-09, command and sha256 per file, gate result, patched
copies, shapes of the new files, open dependencies of 13.3).

Gate on fix3 `3e0c07b`: P15 FAIL, P17 PASS, P18 FAIL, P23 FAIL. Choice (b): `llm/golden.json` and `llm/listing.json`
come from fix3 + P15 + P18, `exports/golden-exports.json` from fix3 + P23; the patched copies and diffs are in
`tests/golden/patched/` and `spec/freeze/`.

One driver remakes everything: `bash spec/freeze/freeze.sh /home/user/cbm_py --install` (spec = 
`/tmp/claude-0/s/774633803909/scratchpad/py/spec`).

## Files

Repository (`tests/golden/`): `SOURCE.md` (rewritten), `exports/golden-exports.json` (changed), `llm/golden.json`
(extended), new `llm/listing.json`, `jscompat/stringify.json`, `constants/shared.json`, `strings/fix3-literals.json`,
`strings/fates.json`, `patched/{index.p15-p18.html, index.p23.html, p15.diff, p18.diff, p23.diff}`. Unchanged bytes:
`core/*`, `quickscore/*`, `map/*`, `llm/sch.json`, `tabs/golden-tabs.json`.

spec/ (outside the repository): `freeze/{freeze.sh, make_patched.py, gate.sh, src/ (fix3 copies), patched/,
patches/, out/}`; loaders moved to fix3 line ranges with first-line checks: `quickscore_harness/{load.mjs,
load_pairs.mjs}`, `map-harness/{load.mjs, replay.mjs, chrome-golden.py}`, `exports-harness/{load.mjs, golden.mjs}`,
`tabs-harness/{load.mjs, golden.mjs}`, `llm-harness/{load.mjs, golden.mjs}`; new `core-harness/{load.mjs, core.mjs}`,
`llm-harness/listing.mjs`, `jscompat-harness/{stringify.mjs, check_cases.py}`, `constants-harness/shared.mjs`,
`strings-harness/{extract.mjs, fates.py}`.

## Goldens changed from the provisional copies (by owner)

- WP2 (`test_exports.py`): `exports/golden-exports.json`: `html` of `zoom3-fic-fb` and `zoom12-wide` now carry the
  P23 print figure and style; `note` text changed. All other scenarios and kinds are the same bytes. `test_exports.py`
  passes as is: it now compares the zoomed reports directly with the golden.
- WP3 (`test_llm.py`): `llm/golden.json`: keys `engLimits` .. `cleanAlEdge` are byte-equal to the provisional copy
  (a text without CJK gets exactly 3.2 characters per token); new keys `alignInputs`, `cjk` (P15), `gap`, `gapAll`
  (P18), `alignPartialThenFull`, `alignPartialKept` (P17), `alignSingleNoneThenOne`, `alignSingleEmpty`,
  `alignWindowEmpty`; each new call record holds `reply`. New file `llm/listing.json`. Shapes in SOURCE.md.
  Scratch checks against the current `llm.py`: all nine new cases replay equal
  (`work/WP1b/llmcheck.py tests/golden/llm/golden.json`), and `ev_list_line`/`listing`/`extract_prompt` equal 234/234
  rows of `listing.json`.
- WP1 (`test_jscompat.py`): `jscompat/stringify.json` now exists; `test_golden_stringify` runs and passes.
- WP7: `constants/shared.json` and `strings/*.json` are new (shapes in SOURCE.md).
- WP5 (`test_jobrun.py`): no golden; the P18 note text in the patched copy is the one `jobrun.py` writes.

## Tests

- Golden readers: `pytest -q tests/test_exports.py tests/test_llm.py tests/test_jscompat.py tests/test_quick.py
  tests/test_scoring.py tests/test_mapsvg.py tests/test_example.py tests/test_payload.py`: 153 passed (before the
  install the first three gave 118 passed, 1 skipped: the stringify golden).
- Whole suite: `/home/user/.venvs/cbm/bin/python -m pytest -q`: 576 passed in 21.10 s. No failures in other packages.
- Driver checks: map replay 19/19 ok; `check_cases.py`: cases agree (27 stringify, 25 numbers, 12 logs); every output
  except the two changed files equals the provisional bytes.

## Deviations

1. `map/golden-chrome.json` and `map/overpass-metrics.json` are carried over from the 2026-12-08 Chrome run (fix2),
   not measured again: they record Chrome's text widths, the map code is the same in fix2 and fix3 apart from the line
   shift, and `replay.mjs` reproduces all 19 scenarios from fix3 with them. Measuring again would only record this
   machine's Chrome and fonts.
2. The shapes of the new llm keys and of `listing.json` are WP1b's (11.3 names only their content).
3. `fix3-literals.json` lists more than 10.3 names, to reach texts the design's own fate rows talk about: all three
   `confirmBox` arguments, `setAttribute('title' | 'placeholder', …)`, innerHTML values tokenized as markup,
   `ctx.sub(…)` (job sub-status), the `engNoteText` table, and on the server `console.warn`, `bad`, `die`,
   `LlmError`, `ApiError`, `HttpError` (server.mjs has no `fail(`). Values resolve through `?:`/`||`, every
   combination of a `+` concatenation (so `#jpNote`'s four texts are listed) and consts of the enclosing function.
4. `fates.json` adds `literals` ([{pool, text}], the fix3 literals each row names), a SUPPLEMENT for the "Engines
   dialog, server-off branch" row (its markup text nodes) and one EXTRA row, marked `2.3`, for the four claude.ai-only
   errMsg texts that 2.3 removes but no 10.x row lists (WP1a request 1).
5. P23 patch: the style rules change only when the print figure is written, so zoom <= 1 reports equal fix3 (9.2 "zoom
   <= 1 unchanged", WP2 request 2). The print map is `mapSVG(true, 1280, 1)` with a new `z` parameter.
6. P18 patch: the gap note also goes before fix3's fourth later note, `the comparison queued for it uses the new
   beats`, which the 4.9 list leaves out ("every later note assignment").
7. The patched copies and diffs are also kept in `tests/golden/patched/` ("next to SOURCE.md", 11.3).
8. The core goldens are now made by `core-harness/core.mjs` from fix3 (same bytes as the hand-made fixtures).
9. The provisional `gen.py` command was wrong: it is `python3 gen.py 1 60 <out>`.

## Requests

1. WP3: add `test_llm.py` cases for `llm/listing.json` (`ev_list_line`, `listing`, `extract_prompt`) and for the new
   `llm/golden.json` keys (replay `calls[i]['reply']` in order; compare result or error, log, cp key and calls). The
   port already matches them (scratch checks above). These are the 13.3 tests for P15/P17/P18.
2. WP2: `test_exports.py`'s branch that rewrites a golden without `class="prt"` (the 9.2 substitutions) no longer runs
   with the frozen golden; keep it only if a pre-P23 golden can come back.
3. WP7 (`test_strings.py`, `test_shared_constants.py`): read the shapes in SOURCE.md. `fix3-literals.json` now lists the
   `ctx.sub` texts (they live in `llm.py`/`providers`) and job notes (`jobrun.py`); texts may also have moved to
   `queue.py`, `ops.py` or `api.py`, so check the module list of 10.3 against where the port writes page text.
   `constants/shared.json` keeps fix3's JS shapes (`ENG` values are `{name, short}`, `CST` values are arrays), and
   `ZSTOPS` is not in `mapsvg.py`.
4. DESIGN owner: (a) add the 10.2 row for the errMsg codes `not_granted`, `not_available`, `sampling_disabled`,
   `session_expired` (then drop EXTRA from `fates.py` and rerun it); (b) 10.3: server.mjs has no `fail(`; state the
   wider sink list of deviation 3; (c) 4.9: add the fourth note, `the comparison queued for it uses the new beats`;
   (d) 13.3's heading says none of the fixes is in fix3, but P17 is in `3e0c07b` (line 1557).
5. After any edit of DESIGN.md 10.1/10.2: rerun `python3 spec/strings-harness/fates.py` (or `freeze.sh`) so
   `strings/fates.json` follows (its `sectionSha256` shows when it is stale).

## Open issues

- P15, P18, P23 stay open in 13.3: their goldens come from patched copies. When fix3 lands one, `make_patched.py`
  stops (its replacement no longer matches); regenerate as SOURCE.md says and report changes to the owners.
- P19-P22 were not checked against fix3 (page-only, no golden).
- 10.3's sinks do not reach texts built in view functions' returned templates (tab views, `howHtml`, the Sources
  engine notes W2/W3, `engState` reasons, the claude.ai fieldset, `#engRetry`): those fix3 texts are not in
  `fix3-literals.json`, so `test_strings.py` will not check them. Several fates rows therefore have no `literals`.
