# Golden files: source and status

**Status: PROVISIONAL.** Every file below is a copy of a spec fixture or harness output made while the specs were
written, so that the parity tests can run before the goldens are frozen. They are not frozen goldens: WP1b replaces
them per the freeze gate of design section 11.3 (fix3 commit hash, date, command per file, gate result for P15, P17,
P18 and P23) and rewrites this file. Until then, a golden that changes when frozen is reported to the package that
owns its test.

## Where the provisional copies come from

- Source program: `/home/user/fanfic_fix2/index.html` and `test/fake-llm.mjs` at commit `40d84d2` ("Fix findings from
  the second review pass"), clean working tree. That commit carries none of the review fixes P15, P17, P18 or P23,
  so the goldens that depend on them (`llm/golden.json` engLimits, splitText with CJK texts, windowed align and the
  call sequence; `exports/golden-exports.json` zoomed html) show the code before those fixes.
- Harness scripts: `/tmp/claude-0/s/774633803909/scratchpad/py/spec/` (outside the repository), run with Node 22 on
  2026-12-08.
- Copied into `tests/golden/` unchanged on 2026-12-09 (WP1a).
- Checked on 2026-12-09 (WP1a): `core/core_example_makeSample.json` and `core/core_example_serialized.json` are byte
  for byte what `makeSample()` and `serialize(makeSample())` of `/home/user/fanfic_fix3/index.html` at `3e0c07b` write
  with `JSON.stringify(v, null, 1)`; `canon_beat_mapper/data/example.json` is the same file as the second.

| File | Copied from (`spec/`) | Made by | sha256 |
|---|---|---|---|
| `core/core_example_makeSample.json` | `fixtures/` | `JSON.stringify(makeSample(), null, 1)` (core.md) | `518564aaed82d5d0eafc502631bb8e9391cf9179d80bc9fd77dd4bc7951cb552` |
| `core/core_example_serialized.json` | `fixtures/` | `JSON.stringify(serialize(makeSample()), null, 1)` (core.md) | `fc7f6597c0a439db70db1e6e3b166aa05aaccf04412ec90e882e72d4c5dfafde` |
| `core/core_example_scores.json` | `fixtures/` | `scoreFic(original, fic)` for fa, fb, fc, `div` replaced by its event id (core.md) | `643180fcc4a5318f06818dd61f5a446e2ba3017e05cd81bb2df735a9c9fb374d` |
| `quickscore/cases_seed1.json` | `quickscore_harness/` | `python3 gen.py 1 cases_seed1.json` | `5f2b8fc5fec8b911223289ed5c2737639f6962387ad9ec702398e47f53213110` |
| `quickscore/golden_seed1.json` | `quickscore_harness/` | `node run_js.mjs cases_seed1.json golden_seed1.json` | `631021082da62d1296f5a3b91c466559cf8ba21224d333d5b2c9b3b720bb51b5` |
| `map/golden-chrome.json` | `map-harness/` | `python3 chrome-golden.py` (headless Chrome, Overpass loaded) | `5640202c0ea23712bca4cd6cb3a933b2614dfe28b3a3ca43a762a2e321e7abed` |
| `map/golden-map.json` | `map-harness/` | `node replay.mjs` | `61c294de49dc2169250b42c560a086b2ea7f125651ad308a3a9ac680fea2dcd8` |
| `map/overpass-metrics.json` | `map-harness/` | `python3 chrome-metrics.py` (headless Chrome) | `d903a540d6e53388c236b6cffdd14fee6bb10f959a1bf7d2e54d024b6f97fa2b` |
| `exports/golden-exports.json` | `exports-harness/` | `node golden.mjs` (date text `12/8/2026`, iso `2026-12-08T12:00:00.000Z`) | `c0edd07b0f4e1f26d8c6bed6ef7837e6f94b86968901bb7408d5e43796246f83` |
| `llm/golden.json` | `llm-harness/` | `node golden.mjs > golden.json` | `bf930eeb9fe55f7e1dd10eb1ce3a7c294bf91b407dc3771821bae5faeaaa0769` |
| `llm/sch.json` | `llm-harness/` | `node schemas.mjs > sch.json` | `da2a421a5fa52698da6aae290c71c182323369e43e98bc26f26602f1b8f82928` |
| `tabs/golden-tabs.json` | `tabs-harness/` | `TZ=UTC LANG=en_US.UTF-8 node golden.mjs` | `0988f6746c5515df7d2cca01dfd36b6bc5bcd826125e5c6a28395a1259e8bd78` |

## Not made yet (WP1b)

Tests that read these skip with `golden not frozen yet: <name>` until WP1b adds them:
`jscompat/stringify.json`, `llm/listing.json`, `strings/fix3-literals.json`, `strings/fates.json`,
`constants/shared.json`.

`jscompat/stringify.json` is read by `tests/test_jscompat.py` (`test_golden_stringify`) in this shape:
`{"stringify": {"<case>": {"compact": "...", "indent1": "..."}}, "toString": {"<case>": "..."}}`, where `<case>`
names an entry of `STRINGIFY_CASES` or `NUMBER_CASES` in that test (each lists the JavaScript expression the Node
script evaluates).
