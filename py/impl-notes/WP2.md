# WP2 notes (deterministic engines and exports)

State on 2026-12-09: done. Files: `canon_beat_mapper/quick.py`, `scoring.py`, `textmeasure.py`, `mapsvg.py`,
`exports.py`, `data/overpass-metrics.json` (byte copy of `spec/map-harness/overpass-metrics.json`, sha256
`d903a540d6e53388c236b6cffdd14fee6bb10f959a1bf7d2e54d024b6f97fa2b`, same as `tests/golden/map/`), and
`tests/test_quick.py`, `tests/test_scoring.py`, `tests/test_mapsvg.py`, `tests/test_exports.py`.

Tests: `python -m pytest tests/test_quick.py tests/test_scoring.py tests/test_mapsvg.py tests/test_exports.py -q`:
41 passed (also on Python 3.10 via `uv run --no-project --python 3.10 --with pytest`). Whole suite: 138 passed,
1 skipped (`jscompat/stringify.json` not frozen yet).

Parity reached (provisional goldens):
- `quickscore/golden_seed1.json`: 73 extracts, 91 aligns, 186 score cases. All byte-equal in `js_json` form except
  extract 49, which differs only by D24 (see Deviations 1).
- `core/core_example_scores.json`: `score_view` of the example's scores equals the file byte for byte (indent 1).
- `map/golden-map.json` (19 scenarios, export and live modes): fake widths 19/19, replayed Chrome widths 19/19,
  `TableMeasure` 18/19 (the miss is `z1.5-escapes-and-long-titles`, the Cyrillic/CJK/emoji label map.md 3.1 accepts).
  `TableMeasure` against the Chrome width logs: 286 of 288 Latin strings bit-equal, the rest within 5e-5 px;
  non-Latin within 1 px.
- `exports/golden-exports.json` (34 scenarios): csv, md, svg, W, H, html, json and file names byte-equal; the two
  zoomed html reports equal the golden after the two P23 substitutions of 9.2.

## Deviations

1. D24 (allowed): `quick` (`trunc` of notes, summaries, motives) and the export map's finding line
   (`trunc(finding, 170)`) use `jscompat.trunc`, which drops the dangling high surrogate of a cut pair (WP1a
   deviation 1). Golden extract 49 holds `…celebration \ud83c…`; Python gives `…celebration …`. `test_quick.py`
   compares under the D24 rule: equal, or equal once `\udXXX` right before `…` is removed from the JS text.
2. Not D24, JS-exact on purpose: `fit_text` keeps the lone half of a cut pair (it is measured, so dropping it would
   move labels), and the HTML converter's `ln.slice(1, -1)` works on UTF-16 units (golden
   `table-line-ends-in-emoji`). Both lone halves become U+FFFD when the file is written (`lone_to_fffd`).
3. `TableMeasure` fallback width: map.md 3.1 (and `map_ref.TableMeasure`) add `adv['\ufffd']` for a missing
   character, but the metrics file has no U+FFFD in `adv` (Overpass lacks the glyph), so the reference raises
   `KeyError` on any lone surrogate or missing non-wide BMP character (`'\u2713'`, Arabic, ...). No golden scenario
   reaches that branch. `TableMeasure` uses `probe['\ufffd']`, the Chrome width of U+FFFD stored in the same file
   (Chrome measured a lone `\ud83c` at the same width, `probe['\ud83c']`), e.g. 8.008010864257812 at 13 px / 400.
4. `map_svg` keeps the live-map branch (`exp=False`, `sel`) next to the export branch the design names, so the three
   display scenarios of `golden-map.json` stay tested. Production code only calls the export branch.
5. Public names beyond 2.5: `mapsvg.pct`, `mapsvg.export_zoom(z)` (the clamp of `export_svg`: non-numbers, bools
   and NaN give 1, then [0.5, 12]; usable by route 14 and the CLI), `mapsvg.EXPORT_W`, `ZMIN`, `ZMAX`, `FONT`;
   `textmeasure.Measure` (the `tw` callable type); `exports.METHOD` (the report's method sentence).
6. `exports.MIME`/`SUFFIX` hold the five kinds of 9.1 (svg, html, md, csv, json), not `png`: 2.5 says
   "`exports_ref.MIME`", which has `png`, while 9.1 lists five values and keeps PNG in the page. `build_export`
   raises `ApiError(400, 'invalid', 'Unknown export kind.')` for any other kind, `png` included.
7. `build_html`: the P23 style change is applied only together with the print figure (when `print_svg` is not
   empty), so output for zoom <= 1, and for any report without a print figure, is fix3's byte for byte (9.2 "Output
   for zoom <= 1 is unchanged").
8. `build_export` resolves `fic=None` to the first fanfic itself (same rule as `export_svg`) and draws the map once
   with the scores it already computed, instead of calling `export_svg`; the svg bytes equal
   `export_svg(p, tw, zoom, fic)['svg']` (tested). It does not validate `fic`: an unknown id just bolds no lane.
9. `quick_align` returns `None` (JSON null) for a NaN `motiveSim` (D24); the tests also check no NaN is left.
10. P23 was not checked against JavaScript: after the port the page no longer builds the report, so there is no JS
    P23 to run. The tests build the expected post-P23 html from the pre-P23 golden with the two substitutions of 9.2
    (print svg = `map_svg(p, sc, tw, True, 1280, 1, fic)['svg']`, root `width="1280"`), and accept a golden frozen
    after P23 (one that already contains `class="prt"`) as it is.

## Requests

1. Whoever edits map.md / DESIGN.md: map.md 3.1 step 2 should read "a lone surrogate or other missing character adds
   `probe['\ufffd']`" (Deviation 3). `spec/map-harness/map_ref.py` has the `KeyError` bug.
2. WP1b (freezing `exports/golden-exports.json` "from the patched copy"): the patch must do exactly 9.2: figure pair
   `<figure class="scr">…</figure><figure class="prt">…</figure>` only when `W > 1280` and zoom > 1, the print map
   is `mapSVG(true, 1280)` drawn at zoom 1 with the same bold lane, and the style string change only in that case.
   `test_exports.py` reads either a pre-P23 or a post-P23 golden.
3. Route 14 / CLI owner: the `svg` answer needs `X-CBM-Width`/`X-CBM-Height`, which `build_export` does not return
   (its contract is `(bytes, Content-Type, file name)`). Call `export_svg(p, DEFAULT_MEASURE, zoom, fic)` for that kind
   (bytes `lone_to_fffd(svg).encode()` are what `build_export` writes), or ask WP2 to add the size to the result.
   `build_export` also expects the route to have replaced an invalid `fic` by `None` (5.2 note 14).
4. WP7 (`test_shared_constants.py`): the overall weights are inline in `scoring.score_fic`
   (`overall = .4 * retention + .1 * order + .2 * motives + .15 * chars + .15 * (1 - invention)`); the report's
   copy of the method text is `exports.METHOD`.

## For other packages

- Scores: `compute_all(p)` gives the internal form (`div` is the canon event dict); `score_view` makes the stored/
  answer form (`div` is the id); `verdicts(p, scores)` gives `{fid: verdict}`.
- `DEFAULT_MEASURE` is created at import and reads the table on its first call (thread-safe); a size/weight pair the
  table lacks raises `ValueError('No text widths for weight <wt> at <size> px.')`.
- `local_date_text(d=None)` uses `datetime.date.today()` (local date).
- `mapsvg.py` had a backslash inside an f-string expression (valid on 3.12 only); fixed, and every WP2 file now parses
  and passes on Python 3.10.

Scratch: `/tmp/claude-0/s/774633803909/scratchpad/py/work/WP2/` holds `qcheck.py`, `scheck.py`, `mcheck.py`,
`echeck.py` (golden parity reports per scenario) and copies of fix2/fix3 `index.html` used for reading.
