# Golden files: source and status

**Status: FROZEN** on 2026-12-09 (WP1b) from fix3 commit `3e0c07b`, under the freeze gate of design 11.3. fix3 has
P17 but not P15, P18 or P23, so the goldens that depend on those three were made from patched copies of fix3's
index.html (gate choice (b)); the copies and their diffs are kept in `patched/`. Those dependencies stay open (see
"Open dependencies" below). Tests never regenerate these files.

## Source

- fix3: `/home/user/fanfic_fix3`, commit `3e0c07b737f999d690bcd73a1eba8ee9975b798f` (2026-12-09 01:19:06 +0000, "Fix
  problems found by the check of the review fixes"), clean working tree. The harnesses read copies made with
  `git show 3e0c07b:<file>`:

  | fix3 file | sha256 |
  |---|---|
  | `index.html` | `563949da0acd27ba0093069f62fa28184bb8522048a52f8ff04d9a1ea2cd2eb3` |
  | `server.mjs` | `2f20e5a797a307f2c5764e904182ea8f8af0a0af5fde9bbc653ae5a664e328e8` |
  | `test/fake-llm.mjs` | `4c8fc34e9f0ca82288eaad53ad35225f391655ea147c480d965ba4d9d9125a37` |

- Harness scripts: `/tmp/claude-0/s/774633803909/scratchpad/py/spec/` (outside the repository; below, paths are
  relative to it). The fix3 copies are in `freeze/src/`. Every loader slices index.html by fix3 `3e0c07b` line ranges
  and checks the first line of each slice, so a different index.html stops the run instead of loading the wrong code.
- Tools: Node v22.23.5, Python 3.13.18, acorn 8.18.0 and acorn-walk 8.3.5 (for `strings-harness/extract.mjs`), with
  `TZ=UTC LANG=en_US.UTF-8`.
- One driver makes everything: `bash freeze/freeze.sh /home/user/cbm_py --install` builds the patched copies, runs the
  gate on fix3 and on each copy, runs every harness below into `freeze/out/`, and copies the results and `patched/`
  here. Run on 2026-12-09.

## Freeze gate (design 11.3)

`bash freeze/gate.sh <index.html>` runs the checks of the 11.3 table:

| Fix | Check | fix3 `3e0c07b` | `patched/index.p15-p18.html` | `patched/index.p23.html` |
|---|---|---|---|---|
| P15 | `function engLimits(eng, text)`, `charsPerToken(text)` with the CJK ranges of 2.6, every `engLimits(` call passes a text | FAIL (call: `engLimits(ctx.eng)`) | PASS (calls: `engLimits(ctx.eng, full)`, `engLimits(ctx.eng, story.text)`) | FAIL |
| P17 | `Beat matches came back for only some events` found at least once | PASS (1) | PASS (1) | PASS (1) |
| P18 | `llmExtract` has no `No beats came back for part` throw, records `cp.gaps`, the 4.9 job note exists | FAIL (1 throw, no gaps, no note) | PASS (no throw, 2 lines with `cp.gaps`, note found) | FAIL |
| P23 | `class="prt"` found | FAIL | FAIL | PASS |

Choice: **(b)** for P15, P18 and P23; P17 is in fix3. P19-P22 have no golden (browser tests of 8.9); P16 needs nothing.

## Patched copies (`patched/`)

Made by `python3 freeze/make_patched.py`, which applies each fix to `freeze/src/index.html` as text replacements that
must each match exactly once (so the script stops when fix3 changes the code it patches).

| File | What | sha256 |
|---|---|---|
| `index.p15-p18.html` | fix3 + P15 + P18 (3437 lines); read by `llm-harness` | `cbcc74179e685db7a1f989b81f26c6a4c812f1a395ce1944b45b649f3075b0e0` |
| `index.p23.html` | fix3 + P23 (3427 lines, fix3's line numbers); read by `exports-harness` | `da01153c4d480c4d11cd290d5228af50669b9d445b3640cde5beaa149baf2baa` |
| `p15.diff` | fix3 -> fix3 + P15 | `35804c342fe1e98f83b0cc91cec680138682f77e6de7bb8c25f049061ed8e5d8` |
| `p18.diff` | fix3 + P15 -> fix3 + P15 + P18 | `65e868cde45f1b3adcaa07c7f81bcad2f8a7149f1d9465337288b61b744ee8d8` |
| `p23.diff` | fix3 -> fix3 + P23 | `a72d5e1307370e7f1d10822b5901ba066fc7d5e25120879028758fdfab76d9a6` |

- **P15** (design 2.6): new `charsPerToken(t)`: `n` = count of characters in the CJK ranges
  `　-ヿ㐀-鿿가-힯豈-﫿＀-￯`; `n ? len / (n / 1.1 + (len - n) / 3.2) : 3.2`.
  `engLimits(eng, text)` uses it in place of the constant `3.2` in both formulas. `llmExtract` sizes parts from
  `story.text`; `llmAlign` sizes from the full prompt `alignPrompt(o, f, null)`. A text without CJK gets exactly 3.2,
  so every non-CJK limit is unchanged.
- **P18** (design 2.6 and 4.9): when a part of a text with real content still has no events after the re-ask,
  `llmExtract` appends its 1-based number to `cp.gaps` instead of throwing. `jobAnalyse` reads `ctx.cp.gaps` after
  `llmExtract` and sets the note `no beats came back for part <list> of the text; check the map`, which it keeps in
  front of each later note, joined with `; `.
- **P23** (design 9.2): `mapSVG(exp, availW, z = ui.zoom)`; `buildHtml` makes a print copy `mapSVG(true, 1280, 1)`
  when `W > 1280` and `ui.zoom > 1`, writes `<figure class="scr">…</figure><figure class="prt">…</figure>` and adds
  `.prt{display:none}` and, in `@media print`, `.scr{display:none}.prt{display:block}`. At zoom <= 1 or `W <= 1280` the
  report is byte for byte fix3's.

## Files

Commands run in the named harness folder; `<out>` is `freeze/out/<folder>`. "Provisional" is the copy WP1a made from
fix2 `40d84d2` (sha256 as recorded then).

| File | Made from | Command | Against the provisional copy | sha256 |
|---|---|---|---|---|
| `core/core_example_makeSample.json` | fix3 | `core-harness`: `OUT_DIR=<out> node core.mjs` | same | `518564aaed82d5d0eafc502631bb8e9391cf9179d80bc9fd77dd4bc7951cb552` |
| `core/core_example_serialized.json` | fix3 | same run | same | `fc7f6597c0a439db70db1e6e3b166aa05aaccf04412ec90e882e72d4c5dfafde` |
| `core/core_example_scores.json` | fix3 | same run (`scoreFic(original, fic)` for fa, fb, fc, `div` replaced by its event id) | same | `643180fcc4a5318f06818dd61f5a446e2ba3017e05cd81bb2df735a9c9fb374d` |
| `quickscore/cases_seed1.json` | `gen.py` (no fix3 code) | `quickscore_harness`: `python3 gen.py 1 60 <out>/cases_seed1.json` | same | `5f2b8fc5fec8b911223289ed5c2737639f6962387ad9ec702398e47f53213110` |
| `quickscore/golden_seed1.json` | fix3 | `node run_js.mjs <out>/cases_seed1.json <out>/golden_seed1.json` | same | `631021082da62d1296f5a3b91c466559cf8ba21224d333d5b2c9b3b720bb51b5` |
| `map/golden-map.json` | fix3 | `map-harness`: `OUT_DIR=<out> node replay.mjs` (19/19 scenarios ok) | same | `61c294de49dc2169250b42c560a086b2ea7f125651ad308a3a9ac680fea2dcd8` |
| `map/golden-chrome.json` | carried over (below) | `python3 chrome-golden.py` (headless Chrome, Overpass loaded), 2026-12-08 | same file | `5640202c0ea23712bca4cd6cb3a933b2614dfe28b3a3ca43a762a2e321e7abed` |
| `map/overpass-metrics.json` | carried over (below) | `python3 chrome-metrics.py` (headless Chrome), 2026-12-08 | same file | `d903a540d6e53388c236b6cffdd14fee6bb10f959a1bf7d2e54d024b6f97fa2b` |
| `exports/golden-exports.json` | `patched/index.p23.html` | `exports-harness`: `OUT_DIR=<out> node golden.mjs` (date text `12/8/2026`, iso `2026-12-08T12:00:00.000Z`) | **changed**: `html` of `zoom3-fic-fb` and `zoom12-wide` (P23), `note` | `7120b243acd1da464afead07ff937a823980f9fca1ce91ebe9f5c059369aac7d` |
| `llm/golden.json` | `patched/index.p15-p18.html`, fix3 `test/fake-llm.mjs` | `llm-harness`: `node golden.mjs > <out>/golden.json` | **extended**: keys `engLimits` .. `cleanAlEdge` same; new keys below | `b3c0f9db78bb9ddd866536df72316665d2b83016d5ebce3ec62ef5e39daedb28` |
| `llm/sch.json` | fix3 (schemas untouched by the patches) | `node schemas.mjs > <out>/sch.json` | same | `da2a421a5fa52698da6aae290c71c182323369e43e98bc26f26602f1b8f82928` |
| `llm/listing.json` | `patched/index.p15-p18.html` (listing code untouched by the patches) | `node listing.mjs > <out>/listing.json` | new | `0ef3e5e60cd92a0dd063c4e7cb332f96d66533d821d26e02b61f06f28029830e` |
| `tabs/golden-tabs.json` | fix3 | `tabs-harness`: `TZ=UTC LANG=en_US.UTF-8 OUT_DIR=<out> node golden.mjs` | same | `0988f6746c5515df7d2cca01dfd36b6bc5bcd826125e5c6a28395a1259e8bd78` |
| `jscompat/stringify.json` | Node v22.23.5 itself | `jscompat-harness`: `python3 check_cases.py /home/user/cbm_py`, then `node stringify.mjs > <out>/stringify.json` | new | `bda3819e6dab20dd38b06b2dd28dd0e34c9ef69ca4228f28fdffb36fe0f6bb0e` |
| `constants/shared.json` | fix3 | `constants-harness`: `node shared.mjs > <out>/shared.json` | new | `539707787a83fd1e760446b7d34fd45a53ac5293a244780954d349df426c3dcf` |
| `strings/fix3-literals.json` | fix3 index.html, server.mjs | `strings-harness`: `node extract.mjs > <out>/fix3-literals.json` | new | `d38cd7d813c07cdf618923c170ae757e629195395142ca5a88fe47cd1938d983` |
| `strings/fates.json` | `docs/port/DESIGN.md` 10.1-10.2 and `fix3-literals.json` | `python3 fates.py /home/user/cbm_py/docs/port/DESIGN.md <out>/fix3-literals.json > <out>/fates.json` | new | `08541118e975c643d0dc6fc397ed580c8168ac784a1591c644f77a1c64d316fb` |
| `report/example-charts/01-scores.svg` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `c75a3e4ea2287b2f191a88735935e65376f647d1c9d0243b1e320b0771ac07cf` |
| `report/example-charts/02-beat-fates.svg` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `4e015750ba4f0a532168dc92bbc1733c113f4030022c138f1bf2f7b3e1cb1b2a` |
| `report/example-charts/03-canon-coverage.svg` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `7fddd727ef22ef73ce9fc7087c9450920570518fd4aedc8985dc5318e24105f4` |
| `report/example-charts/04-timing.svg` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `c5a871244c1984dedd33238a7d548769b519d0ebe923db2872cbc621f7a2101f` |
| `report/example-charts/05-closeness.svg` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `c99732358d75edc69555e56042e018f93904728e61869d91638ba3e2af6b7096` |
| `report/example-charts/06-characters.svg` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `8defde4ad4d8193252baf84f0ea2b7d1fa328301463188802dacf967ec907f51` |
| `report/example-charts/07-themes.svg` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `f73d884f22f29cb5f5363e8762170b0d3a382436a4cb97f84a58bab28c1ea3db` |
| `report/example-charts/08-agreement.svg` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `52e8635ff6498a7e73fe82ff94977c695c52252d03969464fbfad9fd904dfc16` |
| `report/example-charts/09-disagreement.svg` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `e6b6aefb5d07d264eee60d190b7cada77dd7c4e8e2366de98928d214379d2110` |
| `report/example-charts/10-timeline-map.svg` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `87ed404c3769310ca6858302d275fd0017b533888b267e79ca1636233865f31c` |
| `report/example-data.json` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `45d1ea9bcae9ad91972d2a0ada23c265b7756cca4007855780db2f0c2e6af5f0` |
| `report/example-data/01-scores.csv` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `42cf0c7ded3d87ef7a13bd12c01d9031d5dadebee114e903f1a751a887eac3b2` |
| `report/example-data/02-beat-fates.csv` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `e8d4f0df32e94b1e48603ed47563f2bb3446aadb03b60299c8be873ac710e86a` |
| `report/example-data/03-canon-coverage.csv` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `511d22e2296c8e1f8d14f819439026dfbd5a27a7428619ab2ebbb219e9c004e7` |
| `report/example-data/04-timing.csv` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `13cda26b1f71c89ebc906481867e0c5bffdcaa2659f545c0862dfdf7f3d0a031` |
| `report/example-data/05-closeness.csv` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `5ccd831dedf5c8d7b66b7b7e0d498f1a344608505b9b0b9ee2952983ae2e6a88` |
| `report/example-data/06-characters.csv` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `7a807346d04bb922a82364dd7ea985665db443e0a4786a60c5b940784e6e22d2` |
| `report/example-data/07-themes.csv` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `04a4d8e670ce541c3882b0bc54e10e6e08a65bbca2c52b708b877b9c1c07678d` |
| `report/example-data/08-agreement.csv` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `eedcc7545b399401445058919cb847c68f7776496058b9d62dd4a34ac5e6fc58` |
| `report/example-data/09-disagreement.csv` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `ed67ee6404aff6390e770fba9681c2b18a50e42563b76cb73035c6350a1fd6b4` |
| `report/example-report.html` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `83372a7584350570e941d06b192ff8af53524bac481540f2bcc673e36fd20d87` |
| `report/example-summary.md` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `4dc5e57d462a53f7f732fd91a2f5418b627e080ea89581dc4b1e35ac99e1dc02` |
| `report/example-zip-names.json` | the port (no browser-version source) | from the repository root: `python -m tests.test_report_golden --regen`; checked by eye with `tests/test_report_render_check.py` on 2026-12-24 | new | `86d07366d18fcf53d1480ab3d0eb216b4114003c12eb58efec5b1f63ebe6c7fc` |

Notes on the table:

- The provisional record gave `python3 gen.py 1 cases_seed1.json`; `gen.py` takes seed, count and output file, so the
  command that makes that file is `python3 gen.py 1 60 cases_seed1.json`.
- The core files were hand-made spec fixtures; `core-harness/core.mjs` now makes them from fix3 (`JSON.stringify(v,
  null, 1)`) and gives the same bytes.
- The Chrome files are carried over because they record Chrome's text widths for the map scenarios, not fix3 output:
  the map code (index.html 1790-2152) is the same in fix2 `40d84d2` and fix3 `3e0c07b` apart from the line shift, and
  `replay.mjs` reproduces every scenario's Chrome output from fix3 with them (19/19). Measuring again would only
  record this machine's Chrome and fonts. `chrome-golden.py` now loads fix3 if it is ever run again.
- `exports/golden-exports.json` made from unpatched fix3 (`CBM_INDEX=freeze/src/index.html`) has the provisional
  scenarios exactly; P23 changes only the two zoomed html reports. `zoom0.5` and every non-html export are unchanged.

## Shapes of the new goldens

- `llm/golden.json`, keys after `cleanAlEdge` (the review-fix cases; each call record also holds the reply text sent,
  `reply`, so a port replays the calls in order; a case is `{eng, numCtx, result | error {code, message}, log, cpKey,
  calls}` where `log` is the ctx callback log as in `extractSingle`):
  - `alignInputs`: `{o, f}`, the two analysed stories the align cases use.
  - `cjk` (P15): `texts` (named sample texts, `story` and `fic` are generated CJK stories), `charsPerToken` per text,
    `engLimits` rows `{eng, numCtx, text, lim}` for ollama at `numCtx` 0 and 2048..65536 and for api, `splitText`
    (`numCtx` 8192, the CJK story: part size and part lengths), `extract` (the CJK story extracted by ollama at 8192:
    result, log, cp key, calls), `align` (full prompt length and its characters per token, `lim`, result, calls).
  - `gap` (P18): part 2 of 3 answered empty twice: the result, `gaps` `[2]`, events per part, and `resume` (running
    again from the saved checkpoint makes no call and keeps the gaps).
  - `gapAll` (P18): every part empty: error `{code: 'empty', message: null}`, `gaps` `[1, 2]`.
  - `alignPartialThenFull`, `alignPartialKept` (P17): windowed align (ollama, 4096) where each window's first reply
    matches one beat; the re-ask answers in full, or with two beats (the better reply is kept).
  - `alignSingleNoneThenOne` (api): a first reply whose only beat is outside the story, then one beat.
    `alignSingleEmpty` (api) and `alignWindowEmpty` (ollama): every reply empty, giving the errors
    `No beat matches came back.` and `No beat matches came back for part 1 of 5.`
- `llm/listing.json`: `{evListLine: [{story, i, ep, compact, out}] (154), listing: [{story, ep, cp, compact, from, to,
  out}] (60; `to` null means the default), extractPrompt: [{title, text, part, deep, out}] (20), edgeAn}`. Stories are
  the example's analyses plus `edgeAn` (no outcome, no drivers, an unknown driver id, aliases, empty traits and
  motives, half positions); `part` is null or `{i, n, a, b, per}` (part index and count, start and end percent,
  the most events to list).
- `jscompat/stringify.json`: `{node, stringify: {<case>: {expr, compact, indent1}}, toString: {<case>: "..."},
  log: [[x, Math.log(x)]]}`; `<case>` names an entry of `STRINGIFY_CASES` (27) or `NUMBER_CASES` (25) in
  `tests/test_jscompat.py`, `log` has 12 rows. `check_cases.py` stops the run if those tables differ from the test's.
- `constants/shared.json`: `FNS`, `REL`, `RELW`, `WEIGHTW`, `WLBL`, `CST`, `EFFORTS`, `ENG`, `ZMIN`, `ZMAX`, `ZSTOPS`
  as fix3 defines them; `overallWeights` (`retention`, `order`, `motives`, `chars`, `invention`, read from scoreFic's
  overall line); `howHtml` (`text`, fix3's howHtml with its W1 wording; `same`, `altered`, `inverted`, `major`,
  `detail`, `percent` as it states them); `maxlength` of the page inputs (`pname`, `dsName`, `dsStoryTitle`,
  `dsAuthor`, `dbLabel`, `dbSum`, `dbNote`).
- `strings/fix3-literals.json`: `{commit, sha256, placeholder: '<…>', rules, page: [...], server: [...]}`, each entry
  `{text, raw?, kind, lines, fn}`. What is listed (design 10.3, widened as WP1b's notes say) is stated at the top of
  `extract.mjs`: page sinks `toast`, `confirmBox`, `say`, `setStatus` extra, `ctx.sub`, the tables of `setStatus`,
  `errMsg` and `engNoteText`, assignments to `.textContent`/`.innerHTML`/`.title`/`.placeholder`, `setAttribute` of
  `aria-label`/`title`/`placeholder`, and the static markup; server sinks `console.log/error/warn`, `sendError`,
  `bad`, `die`, `LlmError`, `ApiError`, `HttpError` and `HELP`. 266 page and 83 server entries.
- `strings/fates.json`: `{source, sectionSha256, placeholder, rows: [{table, where, old, new, fate, literals}]}`. One
  row per row of DESIGN.md 10.1 and 10.2 (in order; `sectionSha256` is the sha256 of the text from `### 10.1` up to
  `### 10.3`), plus one row marked `2.3` for errMsg's claude.ai-only texts that design 2.3 removes. `old` holds the
  Old column's code spans, `fate` is `removed`, `unchanged`, `new` or `changed`, and `literals` lists
  `{pool, text}` entries of `fix3-literals.json` the row names (rules at the top of `fates.py`). When DESIGN.md 10.1
  or 10.2 changes, rerun `fates.py`. Rerun by the integrator on 2026-12-09 after the 10.1/10.2 edits (rows for the
  413 text, the errMsg claude.ai codes, `no_sdk` and the startup line); the `2.3` row now repeats the 10.2 errMsg
  row and can be dropped from `fates.py`'s `EXTRA`. Rerun again after the review fixes (2026-12-09): the start
  message row (activate the environment), the CLI row (data folder line, `.venv` hint) and a new row for `The
  request could not be sent: <detail>`; no `changed` or `removed` row changed, so no literal's fate moved.
  Rerun after the undo follow-up (2026-12-09): only the `new` text of the `undo toasts (new, D11)` row changed (the
  two toasts now say `changed since, in another tab or by an analysis or comparison`), with the section hash; no
  literal's fate moved.
  Rerun after the comparison report (2026-12-24): new rows `export dialog buttons (new, REPORT.md)` and `toast,
  report bundle without downloads (new, REPORT.md)` in 10.1 and `comparison report (new, REPORT.md)` in 10.2, the CLI
  row's format message (`--format is required: svg, html, md, csv, json, report or reportzip.`), with the section
  hash; no `changed` or `removed` row changed, so no literal's fate moved.
- `report/*`: the comparison report's goldens (REPORT.md 8) are not from fix3 and not frozen with the rest: the port
  makes them with `python -m tests.test_report_golden --regen` (run only on purpose; it first runs checks (a) to (f2)
  of `test_report_charts.py` on the example and writes nothing if one fails), for the example project at date text
  `24 December 2026` with `DEFAULT_MEASURE`. They were checked by eye on 2026-12-24 with
  `python -m tests.test_report_render_check OUT` (screenshots in light and dark, phone, grayscale print and the A4
  PDF). `report/SOURCE.md` repeats their sha256.

## Open dependencies (design 13.3), state on 2026-12-09

| Fix | In fix3 `3e0c07b` | Goldens it affects | State |
|---|---|---|---|
| P15 | no | `llm/golden.json` `cjk` (from `patched/index.p15-p18.html`); the non-CJK `engLimits`, `splitText` rows are the same with or without it | open: patched copy |
| P17 | yes (re-ask in `llmAlign`, line 1557) | `llm/golden.json` `alignWindowed`, `alignPartialThenFull`, `alignPartialKept`, `alignWindowEmpty` | closed |
| P18 | no | `llm/golden.json` `gap`, `gapAll` (from `patched/index.p15-p18.html`); the note text `test_jobrun.py` checks | open: patched copy |
| P19-P22 | not checked (page-only) | none: browser tests of 8.9 | no golden |
| P23 | no | `exports/golden-exports.json` `zoom3-fic-fb`, `zoom12-wide` html (from `patched/index.p23.html`) | open: patched copy |
| P16 | n/a | none | nothing needed |

When fix3 lands one of the open fixes: copy the new fix3 files into `freeze/src/`, update the loaders' line checks,
drop that fix from `make_patched.py` (its replacements no longer match, which stops the script) and point the harness
at `freeze/src/index.html` once no fix it needs is patched, rerun `freeze/freeze.sh --install`, and report every
golden that changes to the package that owns its test. If fix3's form differs from the patched one, the owning package
follows fix3's form (13.3).
