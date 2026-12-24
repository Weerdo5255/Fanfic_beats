# Canon Beat Mapper, Python port: design

This is the document implementers follow. It applies decisions D1-D26 (`decisions.md`) to the specs in `spec/*.md`.
Section 13 lists the places where it departs from or adds to a decision, the open risks, and the review fixes fix3
does not have yet. The "Revision notes" section at the end lists the critics' 42 problems with r1 and what r2 did.

Sources and precedence:

- Behaviour comes from `/home/user/fanfic_fix3/index.html` and `server.mjs` at the commit that becomes main. Read them;
  never edit them. Where fix3 and a spec disagree on logic, fix3 wins (decisions preamble). Line numbers below refer to
  fix3 as read on 2026-12-09 (index.html 3414 lines, server.mjs 1193 lines); lines added in the revision (marked
  "r2") were read later the same day from HEAD 40d84d2 plus the working tree (index.html 3420 lines). They drift; the
  function names are the stable reference.
- Review problems P15 and P17-P23 (`review/check_problems.md`) are not in fix3: a re-check of HEAD 40d84d2 plus the
  working tree found none of them (for example `dimOK` at index.html 1942 has no lane check, the keydown handler at
  3378-3383 uses the unconditional `ax`, and there is no `.st.tick:focus-visible` rule). This design specifies every one
  of them in the module that owns it: P15, P17, P18 in 2.6 and 4.9; P23 in 9.2; P19-P22 in 8.9. P16 does not apply (it
  is a Node `MaxListeners` warning in server.mjs; Python's `/api/llm` watcher has no listener limit). Rule for all of
  them: if fix3 lands a different variant before the goldens are frozen, port fix3's variant (and regenerate the
  goldens it affects). Section 11.3 has the freeze gate and 13.3 the open dependencies with the test that proves each.
- Words: "page" is the browser client (`web/`). "Python" or "the server" is the program. "Op" is an edit operation
  (D1). "Client" is the random id that one page load sends with every request (D2).

Notation: JSON shapes are written as JSON or as `{key, key?}` lists, where `?` marks an optional key. ISO timestamps are
`YYYY-MM-DDTHH:MM:SS.mmmZ` (UTC, 3 fraction digits), the format of JS `toISOString()`. "ms" values are integer epoch
milliseconds. A "UTF-16 length" counts UTF-16 code units, the way JS `length` does.

---------------------------------------------------------------------------------------------------------------------

## 1. Overview and repository layout

### 1.1 What runs where

```
browser page (display client)                       Python program (one process per data directory)
  web/index.html + web/app/*.js                       ThreadingHTTPServer (stdlib), HTTP/1.1
  - renders map, tabs, dialogs, queue panel           - /api routes: projects, ops, jobs, exports, engines
  - sends ops, enqueues, job commands  ---- HTTP -->  - ProjectStore: data/projects/<pid>.json, locks
  - reads one NDJSON event stream    <--- stream ---  - JobQueue: scheduler + worker threads, data/jobs.json
  - keeps view state (zoom, selection, tab)           - engines: quick, Claude API (anthropic SDK), Ollama
  - makes PNG from the server's SVG                   - scoring, export builders, undo, example project
```

The page holds no project data of its own. It shows what Python sends, sends one request per user action, and waits
for the answer before it shows the result (D9). Python applies every rule, mints ids and timestamps, stores projects,
runs jobs, and pushes changes to every open page (D5).

### 1.2 Repository layout after the port

Every file, its contents, and its owner (work package, section 12).

| Path | Holds | Owner |
|---|---|---|
| `pyproject.toml` | name `canon-beat-mapper`, version `2.0.0`, `requires-python >=3.10`, no required dependencies, optional `api = ["anthropic>=2.18,<3"]`, `test = ["pytest>=8"]`, `browser = ["playwright>=1.45"]`; package data `web/**`, `data/*`; console script `canon-beat-mapper = canon_beat_mapper.cli:main`; pytest config (`testpaths = ["tests"]`, `pythonpath = ["."]`, marker `browser`); `tests` is not a package of the distribution | WP1 |
| `requirements.txt` | `anthropic>=2.18,<3` (the one runtime dependency, optional at runtime) and `pytest>=8` | WP1 |
| `.gitignore` | `.env`, `/data/`, `/.venv/`, `/venv/` (the README's environment), `/build/`, `/dist/` (left by `pip install .` and builds), `/node_modules/` (left by the Node version in a checkout upgraded in place), `__pycache__/`, `*.egg-info/`, `.pytest_cache/`, `*.tmp` | WP1 |
| `README.md` | install, start, settings, engines, data folder, CLI, migration from the browser version, the claude.ai artifact note (D14), tests | WP6 |
| `.env.example` | settings template (server.md 17.2 plus `CBM_DATA_DIR`); byte-identical to `canon_beat_mapper/data/env.example` | WP3 |
| `canon_beat_mapper/__init__.py` | `__version__ = "2.0.0"`, `APP = "canon-beat-mapper"` | WP1 |
| `canon_beat_mapper/__main__.py` | `from .cli import main; raise SystemExit(main())` | WP6 |
| `canon_beat_mapper/cli.py` | argument parsing; `serve`, `list`, `export`, `import` | WP6 |
| `canon_beat_mapper/jscompat.py` | JS-compatibility helpers (2.1) | WP1 |
| `canon_beat_mapper/model.py` | shared constants and small helpers: labels, ids, `orig/fics/vis_fics`, fingerprints (2.2) | WP1 |
| `canon_beat_mapper/errors.py` | `ApiError`, `LlmError`, `TRANSIENT`, `err_msg` (2.3) | WP1 |
| `canon_beat_mapper/example.py` | the example project (2.4) | WP1 |
| `canon_beat_mapper/data/example.json` | `serialize(makeSample())`, from fixture `core_example_serialized.json` | WP1 |
| `canon_beat_mapper/data/overpass-metrics.json` | text measurement table, from `map-harness/overpass-metrics.json` | WP2 |
| `canon_beat_mapper/data/env.example` | copy of `.env.example` used when `.env` is missing | WP3 |
| `canon_beat_mapper/quick.py` | quick offline engine (2.5) | WP2 |
| `canon_beat_mapper/scoring.py` | `score_fic`, `compute_all`, `canon_num`, `verdict_for` (2.5) | WP2 |
| `canon_beat_mapper/textmeasure.py` | `TableMeasure`, `fit_text` (2.5) | WP2 |
| `canon_beat_mapper/mapsvg.py` | export branch of `mapSVG`, `finding` (2.5) | WP2 |
| `canon_beat_mapper/exports.py` | csv, md, html, project file, names, MIME, `build_export` (2.5, 9) | WP2 |
| `canon_beat_mapper/report/` | the comparison report: numbers, sentences, tables, graphs, HTML, Markdown and ZIP (9.5, REPORT.md) | after the port |
| `canon_beat_mapper/llm.py` | LLM pipeline: limits, schemas, prompts, parsing, cleaning, extract, align (2.6) | WP3 |
| `canon_beat_mapper/providers/__init__.py` | `call_model`, `Sink`, provider dispatch (2.7) | WP3 |
| `canon_beat_mapper/providers/semaphore.py` | FIFO semaphore with live limit (2.7) | WP3 |
| `canon_beat_mapper/providers/anthropic.py` | Claude API calls through the SDK (2.7) | WP3 |
| `canon_beat_mapper/providers/ollama.py` | Ollama calls through `http.client` (2.7) | WP3 |
| `canon_beat_mapper/settings.py` | `.env` parsing and writing, config building, precedence (2.8) | WP3 |
| `canon_beat_mapper/engines.py` | probes, config payload, engine states, defaults, prefs, model lists, test (2.8) | WP3 |
| `canon_beat_mapper/normalize.py` | `hydrate`, `serialize`, `story_body`, `normalize_import`, `read_project_file` (2.9) | WP4 |
| `canon_beat_mapper/store.py` | `DataDir`, `ProjectStore`, `Prefs` file, atomic writes, locks (2.9, 3) | WP4 |
| `canon_beat_mapper/undo.py` | `UndoStore`, diffs, undo steps (2.9) | WP4 |
| `canon_beat_mapper/ops.py` | the edit operations and the example map (2.9, 5.4) | WP4 |
| `canon_beat_mapper/payload.py` | project view (D3, D7), project list, fanfics list (2.9, 7) | WP4 |
| `canon_beat_mapper/queue.py` | `JobQueue`: records, order, dependencies, dedup, pump, commands, persistence (2.10, 4) | WP5 |
| `canon_beat_mapper/jobrun.py` | `JobCtx`, `run_analyse`, `run_compare` (2.10, 4) | WP5 |
| `canon_beat_mapper/events.py` | `Scheduler` (one timer thread), `EventHub`, client registry and expiry (2.11, 6) | WP6 |
| `canon_beat_mapper/server.py` | HTTP server, guards, body reading, static files, streaming (2.11, 5) | WP6 |
| `canon_beat_mapper/api.py` | route table and handlers (2.11, 5) | WP6 |
| `canon_beat_mapper/app.py` | `App`: builds and wires settings, store, queue, hub, engines; start and stop (2.11) | WP6 |
| `canon_beat_mapper/web/index.html` | markup and CSS of today's page, with the script moved out (8.1) | WP7 |
| `canon_beat_mapper/web/app/base.js` | shared page state and helpers (8.8) | WP7 |
| `canon_beat_mapper/web/app/net.js` | request queue, API calls, event stream, resync, project actions, migration (8.8) | WP7 |
| `canon_beat_mapper/web/app/view.js` | hero, legend, chips, live map, zoom, selection, detail, five tabs, queue display (8.8) | WP8 |
| `canon_beat_mapper/web/app/dialogs.js` | toast, tooltip, confirm, story/beat/run/engine/export dialogs, PNG (8.8) | WP8 |
| `canon_beat_mapper/web/app/main.js` | event wiring, keyboard, map gestures, boot (8.8) | WP7 |
| `tests/__init__.py` | empty: makes `tests` a regular package, so `from tests.mocks import ...` and `python -m tests.mocks.mock_anthropic` never resolve to another installed `tests` package | WP1 |
| `tests/conftest.py` | shared fixtures: `golden(name)`, `tmp_data`, `client_id`; removes the proxy variables (11.2) | WP1 |
| `tests/golden/` | frozen JS outputs and `SOURCE.md` (11.3) | WP1 (WP1b) |
| `tests/test_shared_constants.py` | the page's copies of `FNS`, `REL`, `CST`, `WLBL`, `EFFORTS`, `ENG` labels and the `howHtml` weights equal the Python values (2.2, D25) | WP7 |
| `tests/test_strings.py`, `tests/golden/strings/fix3-literals.json` | every user-visible literal of fix3 is either still in the page or listed in section 10 (10.3) | WP7 (golden: WP1b) |
| `tests/test_jscompat.py`, `tests/test_model.py`, `tests/test_example.py`, `tests/test_errors.py` | WP1 unit and parity tests | WP1 |
| `tests/test_quick.py`, `tests/test_scoring.py`, `tests/test_mapsvg.py`, `tests/test_exports.py` | WP2 tests | WP2 |
| `tests/mocks/__init__.py`, `tests/mocks/fake_llm.py`, `tests/mocks/mock_anthropic.py`, `tests/mocks/mock_ollama.py` | Python ports of the Node mocks (11.4) | WP3 |
| `tests/test_settings.py`, `tests/test_llm.py`, `tests/test_providers.py`, `tests/test_engines.py` | WP3 tests | WP3 |
| `tests/test_normalize.py`, `tests/test_store.py`, `tests/test_ops.py`, `tests/test_undo.py`, `tests/test_payload.py` | WP4 tests | WP4 |
| `tests/test_queue.py`, `tests/test_jobrun.py` | WP5 tests | WP5 |
| `tests/api/conftest.py`, `tests/api/test_server_port.py`, `tests/api/test_projects_api.py`, `tests/api/test_jobs_api.py`, `tests/api/test_events_api.py`, `tests/test_cli.py` | WP6 tests | WP6 |
| `tests/browser/conftest.py`, `tests/browser/test_smoke.py` | optional Playwright tests (skipped without Python Playwright) | WP7 |
| `tests/browser/test_views.py` | optional Playwright check of view.js against `golden-tabs.json` | WP8 |
| `tests/test_report_*.py`, `tests/browser/test_report.py`, `tests/golden/report/` | the comparison report's tests and goldens (REPORT.md 8) | after the port |

Removed (D26): `server.mjs`, `package.json`, `package-lock.json`, `test/*.mjs` and the old `index.html` at the
repository root (its content moves to `canon_beat_mapper/web/`). The Node harness scripts stay outside the repository
(in the scratchpad `spec/` folders); only their frozen outputs enter `tests/golden/`.

Runtime folders (not in the repository): `.env` (default `./.env` in the current folder) and the data folder (section 3).

---------------------------------------------------------------------------------------------------------------------

## 2. Python modules

Signatures use Python 3.10 syntax. Project, story, analysis, alignment and job values are plain `dict`s whose key order
is the stored JSON order (JS insertion order). No dataclasses for stored data: key order and unknown keys must survive.
"Ports" names the spec section and the fix3 lines.

### 2.1 `jscompat.py` (WP1): JS behaviour in one place

Ports: quickscore.md 2 (all subsections), core.md 2.2-2.10, map.md 3.2 and 4.1, exports.md 2.11, storage.md 3.1,
`quickscore_ref.py` lines 16-175, `map_ref.py` 20-80, `exports_ref.py` 25-75 and 330-380. Dependencies: stdlib only.
Every other module uses these helpers instead of writing its own.

```python
UNDEF: object                                   # JS undefined (distinct from None = null)
JS_WS: str                                      # regex class body: '\t\n\x0b\x0c\r \xa0  -     　﻿'

# numbers
def js_round(x: float) -> float                 # Math.round: f = floor(x); f + 1 if x - f >= 0.5 else f; NaN/inf pass through.
                                                # Returns int when finite (JSON writes ints the same as integral floats).
def clamp(v, a, b)                              # Math.max(a, Math.min(b, v)) with JS NaN propagation
def js_min(*xs) -> float; def js_max(*xs) -> float   # NaN if any argument is NaN; js_min() = inf, js_max() = -inf
def js_log(x: float) -> float                   # fdlibm __ieee754_log, bit-identical to V8 (quickscore_ref.js_log)
def js_num(v) -> str                            # Number.prototype.toString (map_ref.js_num): '4', '0.1', '1e+21', '1e-7', 'NaN'
def js_str(v) -> str                            # String(v)/template coercion: None->'null', UNDEF->'undefined', bool->'true'/'false',
                                                # numbers via js_num, list -> ','.join(js_str(x) or '' for null/undefined items)
def js_truthy(v) -> bool                        # false for None, UNDEF, False, 0, 0.0, NaN, ''; true otherwise (also [] and {})

# strings (Python str holds code points; JS strings hold UTF-16 units)
def to_js(s: str) -> str                        # astral characters -> surrogate pairs (a str of UTF-16 units)
def from_js(s: str) -> str                      # join valid surrogate pairs back; lone surrogates stay
def u16len(s: str) -> int                       # len(to_js(s))
def u16slice(s: str, a: int, b: int | None = None) -> str
                                                # JS s.slice(a, b) on UTF-16 units; a pair cut in half loses the dangling
                                                # half (D24 allowed deviation: JS would keep a lone surrogate)
def trunc(s, n: int) -> str                     # core.md 2.8: s = js_str-ish (None/'' -> ''); if u16len(s) > n:
                                                # js_trim_end(u16slice(s, 0, n - 1)) + '…'
def js_trim(s: str) -> str; def js_trim_start(s: str) -> str; def js_trim_end(s: str) -> str   # JS_WS set
def js_lower(s: str) -> str                     # String.prototype.toLowerCase (quickscore_ref.js_lower)
def js_split_ws(s: str) -> list[str]            # s.split(/\s+/) with JS_WS
def word_count(t) -> int                        # (String(t||'').match(/\S+/g)||[]).length with JS_WS
def lone_to_fffd(s: str) -> str                 # lone surrogates -> U+FFFD (bytes of a text file, like a Blob)

# time
def now_ms() -> int                             # int(time.time() * 1000)
def iso_from_ms(ms: int) -> str                 # time.strftime('%Y-%m-%dT%H:%M:%S', gmtime(ms // 1000)) + f'.{ms % 1000:03d}Z'
def now_iso() -> str                            # iso_from_ms(now_ms())
def ms_from_iso(s: str) -> int | None           # Date.parse for this exact format; None if it does not match

# ids and hashing
def hash_str(s: str) -> str                     # core.md 2.9: FNV-1a 32-bit over UTF-16 units, offset 2166136261,
                                                # Math.imul(h, 16777619) >>> 0 per unit; result base36(h) + ':' + str(u16len(s)).
                                                # Goldens: '' -> 'ztntfp:0', 'a' -> '1r9wi7g:1', 'Romeo and Juliet' -> 'piscvr:16'
def base36(n: int) -> str
def slug(s) -> str                              # storage.md 3.1: lower, runs of [^a-z0-9] -> '-', strip one leading and one
                                                # trailing '-', cut to 40, '' -> 'story' (exports_ref.slug)
def esc(s) -> str                               # & < > " ' -> &amp; &lt; &gt; &quot; &#39;; s via js_str

# JSON
def parse_json(text: str):                      # json.loads; NaN/Infinity literals rejected (JSON.parse does);
                                                # \ud800-style escapes of lone surrogates kept as lone surrogates;
                                                # integer literals read as JSON.parse reads them: a Python int while
                                                # |n| < 2**53, otherwise the nearest float, ±inf past the double range
                                                # (so hydrate and the import repairs drop or zero them)
def js_json(v, indent: int | None = None) -> str
    # JSON.stringify(v, null, indent): own writer (not json.dumps), so that
    # - key order is kept; dict keys are str;
    # - bool -> 'true'/'false' (checked before int); int -> str(int) when abs(v) < 2**53, else as the double it
    #   stands for (js_num(float(v)), ±inf -> 'null' past the double range), so Math.round results and stored
    #   numbers of 2**53 or more print with JavaScript's digits (js_num follows the same int rule);
    #   float: NaN/±inf -> 'null', every other float
    #   -> js_num(v) (integral floats too: 3.0 -> '3', 1e21 -> '1e+21', 1e-5 -> '0.00001', never str(int(v)));
    # - str escapes exactly as JSON.stringify: \" \\ \b \f \n \r \t, other U+0000-U+001F as \u00XX (lowercase hex),
    #   lone surrogates as \udXXX (lowercase), everything else raw (non-ASCII, U+2028, U+2029 unescaped);
    # - UNDEF values in dicts are skipped, in lists written 'null';
    # - indent=None: no spaces at all ('{"a":1,"b":[1,2]}');
    #   indent=1: one item per line, '"key": value', ',' at line end, empty containers '[]'/'{}', no trailing newline.
def js_key_order(d: dict) -> dict               # exports_ref.js_key_order: array-index keys ascending, then insertion order
```

Regex rules for every port (quickscore.md 2.3-2.5): compile ASCII-semantics patterns with `re.ASCII` (JS `\w`, `\b`,
`\d` are ASCII); write JS `$` as `\Z`; use `re.sub(..., count=1)` where the JS `replace` has no `g` flag; use the JS_WS
class instead of `\s`, `str.strip()` and `str.split()`. Sums are explicit left folds in the JS order (no `sum()`,
no `math.fsum`), and expressions keep the JS operation order (quickscore.md 2.8-2.9).

### 2.2 `model.py` (WP1): shared constants and helpers

Ports: core.md 2.2, 2.14, 2.15, 3.7, 5.1 (`orig`, `fics`, `visFics`); quickscore.md 3 (`RELW`, `WEIGHTW`, `WLBL`);
tabs.md 3.8 (`CST`); llm.md 3.1 (`ENG`). Dependencies: `jscompat`.

```python
FNS: list[str]                                  # index.html 477, verbatim order
REL: dict                                       # 478-484: {'same': {'label': 'Same beat', 'verb': 'Keeps', 'c': 'same'}, ...}
RELW = {'same': 1, 'altered': .6, 'inverted': .3}
WEIGHTW = {'major': 2, 'minor': 1, 'detail': .5}
WLBL = {'major': 'major beat', 'minor': 'minor beat', 'detail': 'small detail'}
CST = {'faithful': ('same', 'Faithful'), 'changed': ('alt', 'Changed'), 'absent': ('om', 'Absent'), 'new': ('ink', 'New')}
                                                # index.html 2232 (r2): [css class, label]; Python uses the keys (2.9)
EFFORTS = ('low', 'medium', 'high', 'xhigh', 'max')   # index.html 2971 (r2); settings validation and the engines dialog
ENG = {'claude': ('Claude on claude.ai', 'Claude'), 'api': ('Claude API', 'Claude API'),
       'ollama': ('Ollama (local model)', 'Ollama'), 'quick': ('Quick offline (approximate)', 'Quick')}
                                                # (name, short); 'claude' stays only as a label for stories it analysed (D14)
ENGINES = ('api', 'ollama', 'quick')            # engines that can run jobs
SERVER_ENGINES = ('api', 'ollama')
WEIGHTS = ('major', 'minor', 'detail'); RELS = ('same', 'altered', 'inverted', 'new')
SAFE_ID = re.compile(r'[A-Za-z0-9_-]{1,64}\Z')  # project ids that can be file names; also story/job/client id checks
CLIENT_ID = re.compile(r'[A-Za-z0-9_-]{8,64}\Z')
NAME_MAX = 90                                   # project name, UTF-16 units (D25)

def rid() -> str                                # core.md 2.2: 7 random base-36 chars (secrets) + base36(now_ms())[-4:]
def new_id(prefix: str, taken=()) -> str        # prefix + rid(), retried while in `taken`
def new_beat_id(events: list) -> str            # 'e' + rid()[:6], retried while an event has that id
def orig(p: dict) -> dict | None                # p['stories'].get(p.get('originalId'))
def fics(p: dict) -> list[dict]                 # ficIds mapped to stories, missing skipped
def vis_fics(p: dict) -> list[dict]             # fics(p) minus ids in p['hidden']
def eng_desc(eng: str, model: str, server_default: str) -> str   # llm.md 3: short + (' · ' + (model or default or 'default model'))
def an_fp(s: dict | None) -> str                # analysis VERSION fingerprint (section 5.5): '' if no s or no s['an'], else
                                                # 'a' + sha1(js_json([s.get('analyzedAt'), s.get('engine')]).encode()).hexdigest()[:12]
def al_fp(s: dict | None) -> str                # comparison CONTENT fingerprint: '' if no s or no s['al'], else
                                                # 'c' + sha1(js_json(s['al']).encode('utf-8', 'surrogatepass')).hexdigest()[:12]
def edited_after(analyzed_at: str | None) -> str  # a textEdited for a text changed after that analysis: now_iso(),
                                                # but at least 1 ms after analyzed_at (undo 5.5 step 6, analysis 4.8)
```

Shared constants and texts (D25). Some constants exist twice: in `model.py` and in the page (`FNS`, `REL`, `WLBL`,
`CST` in `base.js`; `EFFORTS` in `dialogs.js`; `ENG` names in `base.js`; the `RELW`/`WEIGHTW` values and the overall
weights 40/10/20/15/15 written out in `howHtml` in `view.js`). Both copies are kept, with today's values. D25's quirks
Q1-Q3 are display rules of `view.js` and stay as they are (tabs.md). `tests/test_shared_constants.py` extracts the page
copies from `web/app/*.js` (a regex per constant, then `json.loads` after quoting keys) and compares them with the
Python values; for `howHtml` it checks that the numbers `1`, `0.6`, `0.3`, `double`, `half` and `40% … 10% … 20% …
15% … 15%` in its text match `RELW`, `WEIGHTW` and the weights in `scoring.score_fic`.

`an_fp` changes exactly when a new analysis is stored (every analysis write sets `analyzedAt`, section 4.8), which is
when beat ids can be reassigned. It does not change when someone edits, adds or deletes a beat. `al_fp` changes on any
change to the comparison. Both are computed only by Python; the page treats them as opaque strings.

### 2.3 `errors.py` (WP1)

Ports: server.md 9.1 and 13; queue.md 9; index.html `errMsg` 2298-2329, `TRANSIENT` 1289.

```python
class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, headers: dict | None = None)
class LlmError(Exception):                      # provider, pipeline and job errors
    def __init__(self, code: str, message: str = '', status: int | None = None)
TRANSIENT = frozenset({'rate_limited', 'overloaded', 'timeout', 'unreachable', 'api_error'})
def retryable(code: str, status: int | None) -> bool
    # code in TRANSIENT and not (code == 'api_error' and status is not None and 400 <= status < 500
    #                            and status not in (408, 409));
    # the JS rule is `status && status < 500`: the same for every status the JS sees (map_error never gives a
    # status below 400; an SSE error event after HTTP 200 has none), and a stray 2xx/3xx can never make it final
def err_msg(e: LlmError, eng: str) -> str
    # errMsg verbatim (index.html 2298-2329) without the claude.ai-only codes not_granted, not_available,
    # sampling_disabled, session_expired; 'unreachable' for eng 'api' reads 'Could not reach the Claude API.' (D23).
    # extra = ' ' + trunc(e.message, 180) when e.message is a non-empty str and (no table entry, or code in
    # bad_request, api_error, unreachable, refused, model_not_found, save_failed, empty, empty_completion).
    # Result: (m or f'Analysis failed{f" ({c})" if c else ""}.') + extra.
def redact(text: str, keys: list[str]) -> str
    # server.md 6.4: every configured key of length >= 8 that occurs raw, or in its json-escaped form, becomes '…'
```

Any other exception reaching a job becomes `LlmError('error', str(e))` after it is logged with its traceback
(errCode `error`, text `Analysis failed (error). <message>`; this matches JS, where the code is missing and
`errCode` becomes `'error'`).

### 2.4 `example.py` (WP1)

Ports: core.md 4 (`makeSample` 508-786, materialization 4.4). Dependencies: `jscompat`, package data.

```python
EXAMPLE_ID = 'example'
EXAMPLE_PNAME = 'Example project'               # pname of the example's fanfics in the copy picker (index.html 1083)
def make_sample() -> dict                       # deep copy of data/example.json (key order kept); fresh object per call
def materialize(sample: dict, taken) -> dict    # p['id'] = new_id('p', taken); p['created'] = now_iso(); returns p
```

`data/example.json` is `core_example_serialized.json` (the `project` value of `serialize(makeSample())`). `make_sample()`
never carries `sample: true`; the view builder adds `sample` (section 7).

`make_sample()` therefore returns the serialized form, not the raw `makeSample()` object: its stories have every
`storyBody` key in `storyBody` order (`model: null`, `textEdited: null`, and `al: null` on the original), and it has
no `sample` key. This is a recorded deviation from D2's "identical to the JS" (section 13, E10). It is the form
fix3 itself stores when the example is materialized (`materialize` then `serialize`), and no display rule tells
`undefined` from `null` for these keys. Tests (`test_example.py`): (1) `make_sample() == core_example_serialized.json`
(JSON-equal and same key order); (2) `serialize(hydrate(core_example_makeSample.json without 'sample')) ==
core_example_serialized.json`, which proves the two fixtures describe the same project. Nothing compares
`make_sample()` with `core_example_makeSample.json` directly.

### 2.5 Deterministic ports (WP2): quick engine, scoring, export SVG, exports

All four start from the reference ports in `spec/`. Each function keeps the name of the reference function, the JS
behaviour list of quickscore.md 2, and the golden tests of section 11.3.

`quick.py` (ports quickscore.md 4.3-4.7, index.html 1628-1785, `quickscore_ref.py` 176-570):

```python
def stem(w: str) -> str
def sentences_of(text: str) -> list
def find_names(sents: list) -> list
def quick_extract(text: str) -> dict            # an: {summary, logline, themes, chars, events}; keys in JS order
def quick_align(oa: dict, fa: dict) -> dict     # al: {beats, omitted, chars, charMap, themes, divergence, verdict, engine: 'quick'}
```

Allowed deviation (D24): a NaN `motiveSim` is written as JSON `null` and read as 0 by scoring.

`scoring.py` (ports quickscore.md 4.8-4.11, index.html 1786-1833, `quickscore_ref.py` 571-700):

```python
def score_fic(o: dict | None, f: dict) -> dict | None   # SC entry; 'div' is the canon EVENT dict (internal form)
def compute_all(p: dict) -> dict                        # {fid: score | None} for fics(p), ficIds order
def canon_num(p: dict, eid: str) -> int                 # index + 1, 0 if not found
def verdict_for(f: dict, s: dict | None) -> str
def score_view(s: dict | None) -> dict | None           # copy of s with 'div' replaced by the event id (D7); None stays None
def verdicts(p: dict, scores: dict) -> dict             # {fid: verdict_for(story, internal score)}
```

`textmeasure.py` (ports map.md 3, `map_ref.py` 83-160):

```python
class TableMeasure:                             # tw(s, size, wt) from data/overpass-metrics.json
    def __init__(self, path: str | None = None)
    def __call__(self, s: str, size: float = 13, wt: int = 600) -> float
def fit_text(tw, s: str, mx: float, size: float = 13, wt: int = 600) -> str
DEFAULT_MEASURE: TableMeasure                    # created lazily, shared, thread-safe (read-only table)
```

`mapsvg.py` (ports map.md 4 and 5, index.html 1903-2065 export branch, `map_ref.py` 159-600):

```python
PAL_EXP: dict; LVL: dict
def thr_of(z: float) -> int
def spread(items, a, b, gap=4)
def finding(p: dict, sc: dict) -> str           # map.md 6.3; used by the md/html report
def map_svg(p: dict, sc: dict, tw, exp: bool, avail_w: float, zoom: float, fic: str | None = None, sel=None) -> dict
    # {svg, W, H, ...}; zoom is a parameter (P23), never global state
def export_svg(p: dict, tw=None, zoom: float = 1, fic: str | None = None) -> dict
    # zoom clamped to [0.5, 12] (non-numbers -> 1); fic defaults to the first id in ficIds whose story exists;
    # lone surrogates in the output -> U+FFFD; avail_w 1280
```

`exports.py` (ports exports.md 2, index.html 3116-3240, `exports_ref.py`):

```python
MIME: dict                                      # exports_ref.MIME
SUFFIX: dict                                    # '-beat-map.svg', '-report.html', '-report.md', '-beat-matrix.csv', '.json'
def file_name(p: dict, kind: str) -> str        # slug(p['name']) + SUFFIX[kind]
def csv_cell(v) -> str
def build_csv(p: dict, sc: dict) -> str
def build_md(p: dict, sc: dict, date_text: str) -> str
def md_to_html_body(md: str, figure_html: str) -> str
def build_html(p: dict, md: str, svg: str, w: float, print_svg: str = '') -> str   # P23, section 9.2
def project_file(p: dict, exported: str) -> str # js_json({format, version: 1, exported, project: serialize(p)}, indent=1)
def build_export(p: dict, kind: str, *, zoom=1, fic=None, date_text: str, now_iso: str, tw=None) -> tuple[bytes, str, str]
    # (body bytes, Content-Type, file name); raises ApiError(409, 'not_analysed', 'Analyse the original first.')
    # for every kind except 'json' when the original has no analysis
def local_date_text(d: datetime.date | None = None) -> str   # CLI date: f'{d.day} {MONTH[d.month - 1]} {d.year}', '8 December 2026'
```

`build_export` uses the internal scores (`div` as event dict), `serialize` from `normalize.py`, and `export_svg`.

### 2.6 `llm.py` (WP3): the LLM pipeline

Ports llm.md 4-12 and 14, index.html 1256-1626 (`AI_MAX` to `cleanAl`), plus P15, P17 and P18. Dependencies:
`jscompat`, `errors`, `providers.call_model`. Prompt texts are copied verbatim from fix3 (llm.md 10.1, 11.2); the
golden tests (11.3) compare every prompt byte for byte.

```python
AI_MAX = 140000; AI_PART = 110000
CJK = re.compile('[　-ヿ㐀-鿿가-힯豈-﫿＀-￯]')
def chars_per_token(text: str) -> float
    # P15: s = text; if not s: 3.2; n = count of CJK matches (each is one UTF-16 unit); L = u16len(s);
    # return L / (n / 1.1 + (L - n) / 3.2). Exactly 3.2 when n == 0, so non-CJK limits and checkpoint keys do not change.
def eng_limits(eng: str, text: str, num_ctx: int) -> dict
    # llm.md 4 with '* 3.2' replaced by '* chars_per_token(text)' in both formulas; math.floor, clamp as there.
    # Non-Ollama: {max: 140000, part: 110000, align: 600000}
SCH: dict                                       # llm.md 5 verbatim (llm-harness/sch.json)
def parse_loose(text: str)                      # llm.md 7; raises LlmError('invalid_json')
def llm_json(prompt: str, ctx, schema: dict | None)   # llm.md 9: call_model, parse, one re-ask on invalid_json
```

The pipeline functions keep the JS parameter lists one for one (fix3 index.html, r2 lines; JS `undefined` defaults
become Python defaults; `from` is a keyword, so it is `frm`):

```python
def extract_prompt(title: str, text: str, part: dict | None, deep: bool) -> str
    # extractPrompt(title, text, part, deep) 1354; part = {i, n, a, b, per} or None (llm.md 10.1)
def S(v, n: int) -> str                         # S(v, n) 1383: trunc(js_trim(v) if str else ('' if None else js_str(v)), n)
def A(v) -> list                                # A(v) 1384
def weight_of(w) -> str                         # weightOf(w) 1385
def clean_an(raw, rng: dict | None) -> dict     # cleanAn(raw, range) 1386; rng = {a, b} or None (0..100) (llm.md 10.2)
def split_text(t: str, size: int) -> list       # splitText(t, size) 1409 (llm.md 10.3): t.lastIndexOf('\n', end) is
                                                # rfind('\n', 0, end + 1); t.lastIndexOf('. ', end) is rfind('. ', 0, end + 2)
def llm_extract(story: dict, ctx) -> dict       # llmExtract(story, ctx) 1420; story = {title, text}; llm.md 10.4 with
                                                # lim = eng_limits(ctx.eng, story['text'], ctx.num_ctx()) (P15) and P18
def ev_list_line(an: dict, e: dict, i: int, ep: str, compact: bool) -> str      # evListLine(an, e, i, ep, compact) 1496
def listing(an: dict, ep: str, cp: str, compact: bool = False, frm: int = 0, to: int | None = None) -> str
                                                # listing(an, ep, cp, compact, from = 0, to = an.events.length) 1499;
                                                # to=None means len(an['events'])
REL_RULES: str                                  # 1505, verbatim
def align_prompt(o: dict, f: dict, w: dict | None) -> str
                                                # alignPrompt(o, f, w) 1512; w = None or {compact, from, to, beatsOnly}
                                                # (dict keys as the JS, 'from' included) (llm.md 11.2)
def llm_align(o: dict, f: dict, ctx) -> dict    # llmAlign(o, f, ctx) 1548 (llm.md 11.3): full = align_prompt(o, f, None)
                                                # first, then lim = eng_limits(ctx.eng, full, ctx.num_ctx()) (P15);
                                                # ask() per P17; the result gets al['engine'] = ctx.eng (1585)
def clean_al(raw, oa: dict, fa: dict) -> dict   # cleanAl(raw, oa, fa) 1587 (llm.md 11.4); returns engine 'claude',
                                                # which llm_align overwrites, exactly as the JS
```

`eng_limits(eng, text, num_ctx)` is the one deliberate signature change: JS `engLimits(eng)` reads `SRV.cfg` for
`numCtx`, and P15 needs the text. The golden tests (11.3) call every function above with the harness arguments,
including `extract_prompt` with `part = {i: 1, n: 3, a: 33.333, b: 66.5, per: 12}` (`extractPromptPart`),
`align_prompt` with `{compact: True, from: 0, to: 5}` and `{compact: True, from: 5, to: 9, beatsOnly: True}`
(`alignPromptWin0`, `alignPromptWin1`), and `clean_an` with `{a: 10, b: 20}` (`cleanAnEdge`). WP1b adds to the llm
golden: `listing` with `compact` true and false and a `from`/`to` window, and `ev_list_line` for an event with and
without outcome and drivers, both `compact` values.

P17, the `ask()` helper inside `llm_align` (replaces the loop inside `ask` at fix3 index.html 1552-1560):

```
best = None
for t in range(2):
    if t: ctx.sub('Beat matches came back for only some events; asking again…' if best['got']
                  else 'No usable beat matches came back; asking again…')
    r = llm_json(prompt, ctx, schema); obj = r if isinstance(r, dict) else {}
    beats = [b for b in A(obj.get('beats')) if in_win(b)]
    got = len({int(re.search(r'\d+', b['fic']).group()) for b in beats})
    if best is None or got > best['got']: best = {'got': got, 'r': {**obj, 'beats': beats}}
    if not nF or got * 2 >= e0 - s0: return best['r']
if best['got']: return best['r']
raise LlmError('empty_completion', f'No beat matches came back{what}.')
```

P18, in `llm_extract` (replaces the throw at fix3 index.html 1444, `No beats came back for part …`): when a part is asked
twice and still has no events and the part is real, do not raise; append its 1-based number to `cp['gaps']`
(`cp['gaps'] = [*cp.get('gaps', []), i + 1]`), store the empty part as today (`cp['parts'][i] = an; ctx.save()`), and
continue. The existing check after merging (no events at all -> `LlmError('empty')`) stays. `run_analyse` turns the gaps
into a job note (section 4.9). The single-request path (the text fits in one request) sets `ctx.cp = None` before it
reads, so a checkpoint left by an earlier read in parts (for example before `num_ctx` was raised and the job retried)
does not bring its gaps into the note: the note reports only the gaps of the read that produced the map. The new `cp`
is not saved there, so a failed single read leaves the job's stored checkpoint as it was. (The patched JS copy the
`llm/golden.json` cases come from, `p18.diff` of `tests/golden/SOURCE.md`, keeps the old checkpoint here; no golden
case covers it.)

The `ctx` interface `llm.py` uses is `JobCtx` (2.10): `eng, model, deep, cp, num_ctx(), step(), sub(), prog(),
chars(), started(), usage(), save(), check_cancel()`.

### 2.7 `providers/` (WP3): model calls

Ports server.md 7-11 (`openStream`, `Semaphore`, `runAnthropic`, `runOllama`, error mapping) and llm.md 8
(`serverLLM`). Dependencies: `settings`, `errors`, `jscompat`; `anthropic` imported lazily inside
`providers/anthropic.py`.

```python
# providers/__init__.py
class CancelToken:                              # one per job attempt, per /api/llm request, per probe
    def is_set(self) -> bool
    def wait(self, timeout_s: float) -> bool    # threading.Event.wait: True as soon as cancelled
    def on_cancel(self, fn: Callable[[], None]) -> Callable[[], None]
        # registers a closer and returns an idempotent unregister. If the token is already cancelled, fn is called at
        # once (on the caller's thread) and the returned unregister does nothing.
    def cancel(self) -> None
        # the ONE way to cancel: under the token's own small lock set the event and take the list of closers (and
        # empty it); release the lock; then call each closer (exceptions logged, never raised). Idempotent.
        # Used by the job cancel command, JobQueue.cancel_where, shutdown and the /api/llm EOF watcher.
class Sink(Protocol):                           # replaces the NDJSON stream object of server.mjs
    cancel: CancelToken
    def queued(self, ahead: int) -> None
    def start(self, provider: str, model: str) -> None
    def progress(self, chars: int, phase: str) -> None      # phase 'thinking' | 'writing'
    def retry(self, attempt: int, wait_ms: int, message: str) -> None
def validate_job(body: dict) -> dict
    # validateJob: ApiError 400 `invalid` with the JS messages, before any stream (route 7 calls it first)
def run_provider(provider: str, job: dict, settings, sink: Sink) -> dict
    # job = {provider: 'anthropic'|'ollama', model, prompt, system, schema, deep}, already checked by validate_job
    # (call_model validates itself and turns a refusal into LlmError('bad_request', message, 400));
    # Ollama without job.model and OLLAMA_MODEL -> LlmError('model_not_found', 'Choose an Ollama model in Engine settings.');
    # acquires the provider semaphore (reporting sink.queued), re-reads settings, runs the provider with an
    # Output wrapping the sink (openStream's char count, 0.5 s progress throttle, retry notices only before output);
    # no anthropic package: LlmError('no_sdk', NO_SDK);
    # returns {text, usage: {input, output}, stopReason, model, warning?}
def call_model(prompt: str, ctx, schema: dict | None) -> str
    # llm.md 8.2 (serverLLM 1298-1336): provider = 'anthropic' if ctx.eng == 'api' else 'ollama';
    # who = 'Ollama' if provider == 'ollama' else 'the Claude API'; a JobSink adapter maps
    #   queued(n)  -> ctx.sub(f'Waiting for {who}: {n} request{"" if n == 1 else "s"} ahead') when n > 0,
    #                 else ctx.sub(f'Waiting for {who}…')
    #   start      -> ctx.started(model)
    #   progress   -> ctx.chars(chars, phase)
    #   retry      -> ctx.sub(f'{message or "Busy"}; trying again in {max(1, js_round(wait_ms / 1000))} s')
    # result.warning -> raise LlmError('context_full', warning); ctx.usage(result.usage); ctx.started(result.model)
    # when result.model; returns result.text. These are fix3's texts (serverLLM 1314, 1317); the provider's retry
    # message (below) is the `message` part.

# providers/semaphore.py
class FifoSemaphore:
    def __init__(self, limit: Callable[[], int])
    def acquire(self, cancel: CancelToken, on_queued: Callable[[int], None]) -> Callable[[], None]
        # server.md 8: FIFO; ahead = over + index + 1 reported only when it changes; while waiting, a closer
        # registered with cancel.on_cancel notifies the semaphore's Condition, so a cancel wakes the waiter at once ->
        # LlmError('cancelled', 'The request was cancelled.'); returns an idempotent release()
    def pump(self) -> None                       # called (by the scheduler thread, 2.11) after settings change so a
                                                 # raised limit frees waiters
    # Lock rule (3.7): the semaphore lock is a leaf. acquire/release/pump decide under it who is admitted and which
    # `ahead` numbers changed, release it, and only then call on_queued callbacks.

# providers/anthropic.py
def sdk_available() -> bool                      # importlib.util.find_spec('anthropic') is not None, cached
NO_SDK = 'Install the anthropic package (pip install anthropic)'
def client_for(a) -> 'anthropic.Anthropic'       # a = cfg['anthropic']; cached per apiKey + '\0' + baseUrl;
                                                 # max_retries=0, timeout=anthropic.Timeout(1800, connect=10)
                                                 # (TIMEOUT_S, CONNECT_TIMEOUT_S: Node fetch's connect limit)
def retry1(client) -> 'anthropic.Anthropic'      # client.with_options(max_retries=1), cached per base client (a dict
                                                 # keyed by id(client), dropped with the base client)
def run(job: dict, cfg, out: Output) -> dict
def probe(cfg) -> dict                           # server.md 12.1: client_for(cfg).models.list(limit=1, timeout=10)
                                                 # (the cached client already has max_retries=0)
def list_models(cfg) -> list[dict]               # server.md 12.3: retry1(client).models.list(limit=100, timeout=15),
                                                 # first page only, [{id, name}]
def bump_effort(e: str) -> str; def fit_effort(e: str, caps) -> str
def effort_caps_for(client, model, cancel) -> dict | None
                                                 # retry1(client).models.retrieve(model, timeout=10); caches
                                                 # capabilities.effort or None (server.md 10.3)
def map_error(e: BaseException, a, model: str | None = None) -> LlmError   # a = cfg['anthropic']; server.md 10.6

# providers/ollama.py
def normalize_host(raw: str) -> str              # server.md 11.1 table
def run(job: dict, cfg, out: Output) -> dict
def probe(cfg) -> dict; def list_models(cfg) -> list[dict]
```

Claude API retry loop (replaces the SDK retries and the `retryNotice` middleware of server.md 10.1-10.2; the result is
the same notices and waits, and a cancel interrupts the wait). The SDK client is built with `max_retries=0`.
For `attempt` in 0..4: open the stream (`client.beta.messages.stream(**params, betas=[FALLBACK_BETA],
fallbacks='default')` when `FALLBACK_MODELS` matches the model, else `client.messages.stream(**params)`). If it raises
before any stream event arrived, and `attempt < 4`, and the error is retryable, then: `wait_ms = retry_after_ms(headers)`
if that is not None and `<= 60000`, else `min(500 * 2 ** attempt, 8000)`; `sink.retry(attempt + 1, wait_ms, why + '
Retrying.')` where `why` is `Could not reach the Claude API.` for a connection error or timeout, `The Claude API rate
limit was reached.` for 429, `Claude is overloaded.` for 529, else `The Claude API answered HTTP {status}.`; wait on
`sink.cancel` for `wait_ms`; try again. Retryable means a connection error or timeout, or an `APIStatusError` whose
`x-should-retry` header is `true`, or is not `false` and the status is 408, 409, 429 or >= 500. Errors after the first
event are never retried (same as the SDK). The wait is `sink.cancel.wait(wait_ms / 1000)`, which returns at once on a
cancel.

Cancel of a Claude stream. `stream.close()` from another thread does not wake a reader that is blocked in `recv` (the
review tested SDK 2.18 with httpx2 on Linux: httpcore's sync close is a plain `sock.close()`, and the reader stayed
blocked until the next bytes arrived, up to the 1800 s read timeout). The closer therefore shuts the socket down
first:

```python
def closer():
    try:
        ns = stream.response.extensions.get('network_stream')
        sock = ns.get_extra_info('socket') if ns is not None else None
        if sock is not None: sock.shutdown(socket.SHUT_RDWR)   # wakes the blocked recv at once
    except OSError: pass
    try: stream.close()
    except Exception: pass
```

The reader then gets an exception (it looks like `APIConnectionError(... Bad file descriptor)`); every `except` path
checks `sink.cancel.is_set()` first and, if set, raises `LlmError('cancelled', 'The request was cancelled.')` instead
of mapping the error (`unreachable` would be wrong). If `network_stream` or `get_extra_info('socket')` is missing (an
SDK change), the closer still calls `stream.close()` and logs once that cancellation may wait for the next bytes;
WP3's test then fails, so the change is seen.

Gaps before a closer exists (every stage between the last `check_cancel()` and the moment a closer is registered):

1. Semaphore admission: the semaphore's own closer wakes the waiter (above).
2. Effort lookup (`models.retrieve`, at most 10 s plus one retry): not interrupted; `sink.cancel.is_set()` is checked
   right after it returns.
3. Opening the stream (`__enter__`, which waits for the response headers): not interruptible from outside. Right after
   `__enter__` returns, the provider registers the closer and then checks `sink.cancel.is_set()` again; if set, it
   calls the closer itself and raises `cancelled`. A cancel during the header wait therefore takes effect when the
   headers arrive (normally under a second), and no model output is read.
4. Retry waits: `sink.cancel.wait(...)`.

Everything else in server.md 10.3-10.6 (parameters, effort, stream events to `progress`, stop reasons, error table,
`NO_KEY`) is unchanged, with four additions that give what the JS SDK and Node give where the Python SDK differs:

1. An `APIStatusError` whose status is below 400 (an SSE `error` event after the HTTP 200 header, e.g.
   `overloaded_error` mid-stream) becomes `LlmError('api_error', 'The Claude API returned an error: <detail>')` with
   no status (the JS SDK gives it none), so a job waits and retries it (30 s, 2 min, 5 min). It is not mapped to
   `overloaded`, whose text says the retries ran out.
2. A stream that ends before `message_stop` (the body closed cleanly mid-reply): `get_final_message()` is called only
   after a `message_stop` event; otherwise, after the cancel check, `LlmError('api_error', 'The Claude API call failed:
   stream ended without producing a Message with role=assistant')` with no status (the JS SDK's error and the JS
   mapping), so a job retries it and the consolidation re-ask rethrows it as transient instead of using a partial
   reply.
3. The prompt and system text are sent through `lone_to_fffd` (valid pairs kept, lone surrogates as U+FFFD, which is
   also what Ollama decodes from the escaped JSON the Ollama path sends): the SDK writes the body as UTF-8, which
   cannot hold a lone surrogate. A `UnicodeEncodeError` while the SDK encodes the body (e.g. a lone surrogate in a
   schema sent to `/api/llm`) becomes `LlmError('bad_request', 'The request could not be sent: <detail>')`, which is
   not retried; nothing is sent.
4. The client timeout is `anthropic.Timeout(30 min, connect=10 s)`; an `APITimeoutError` whose cause is the
   transport's `ConnectTimeout` maps to `unreachable` (`Can't reach the Claude API …`), as Node's fetch reports a
   connect that gets no answer. A read timeout still maps to `timeout`. SDK 2.18 calls take no per-call `max_retries` (the review found `TypeError: ... unexpected
keyword argument 'max_retries'` for both `Models.retrieve()` and `Models.list()`): the effort lookup and the model list
use `retry1(client)` as written above, never a `max_retries=` argument. Python names: `anthropic.APIConnectionError`,
`APITimeoutError`, `APIStatusError`, `AuthenticationError`, `PermissionDeniedError`, `NotFoundError`,
`RateLimitError`, `BadRequestError`, `InternalServerError`; a 529 is any `APIStatusError` with `status_code == 529`.

"No credentials" (no key and no `ant auth login` profile) appears in two ways with SDK 2.18, and both map to
`LlmError('no_key', NO_KEY)` (the probe shows the NO_KEY text):

- `anthropic.CredentialsError`, raised by the `Anthropic()` constructor when `ANTHROPIC_CONFIG_DIR` is set but holds no
  usable profile (for example an empty folder), or later when a profile token cannot be refreshed;
- `TypeError` whose message starts with `Could not resolve authentication method`, raised by the request when
  `ANTHROPIC_CONFIG_DIR` is not set and no key or profile resolves (the usual production case).

Any other `TypeError` is a programming error: it is logged with its traceback and becomes `LlmError('error', str(e))`.
`anthropic.AnthropicError` as such is never mapped to `no_key` (it is the base class of every SDK error).

Ollama transport: `http.client.HTTPConnection`/`HTTPSConnection` built from the normalised host, not `urllib`
(section 13, E2). When `OLLAMA_HOST` has no port, the scheme's default port (80/443) is passed explicitly, so an IPv6
literal such as `http://[::1]` is not read as host:port. Connecting waits at most `min(idle timeout,
CONNECT_TIMEOUT_S)` (`CONNECT_TIMEOUT_S = 10`, Node fetch's connect limit; 10 s when the idle timeout is off). A
failed connect (any `OSError`) is `unreachable` (`Can't reach Ollama at <host>. …`), except when the idle timeout was
the shorter limit and ran out, which is the idle `timeout`. After the connect, `sock.settimeout(idle_timeout_s or
None)` gives the idle timeout for the headers and every read. Only a socket timeout (`TimeoutError` with `errno`
None) counts as the idle timeout; a kernel `ETIMEDOUT` does not (it is `unreachable`, or the dropped-connection text
once output came). The provider calls `conn.connect()` itself, registers the closer (`sock.shutdown(socket.SHUT_RDWR)`, then
`conn.close()`, which stops Ollama generating) right after the socket exists, re-checks `sink.cancel.is_set()`, and
only then sends the request. Request body, retries (429/503, 2 s then 5 s, honouring `retry-after` up to 60 s; waits
through `sink.cancel.wait`), NDJSON reading, `<think>` phase and the result and error rules are server.md 11.2-11.5
unchanged.

### 2.8 `settings.py` and `engines.py` (WP3)

`settings.py` ports server.md 4 and 5 (`DEFAULTS`, `KNOWN_KEYS`, `SHELL_ENV`, `intIn`, `buildConfig`,
`refreshConfig`, `parseEnv`, `splitValue`, `formatEnvValue`, `updateEnvText`, `writeEnvFile`, `envWritable`,
`validateSettings`). Dependencies: stdlib.

```python
DEFAULTS: dict                                   # server.md 4.1 order, plus 'CBM_DATA_DIR': '' as the LAST key
KNOWN_KEYS: tuple
def parse_env(text: str) -> dict
def update_env_text(text: str, updates: dict) -> str
def format_env_value(v: str) -> str
def int_in(v, lo: int, hi: int, dflt: int) -> int   # emulates JS Number(): '0x10', '1e3', '+5', '5.0', '.5e1' accepted
class Settings:
    def __init__(self, env_path: str, cli: dict, shell_env: Mapping[str, str])   # shell snapshot taken once at start
    def config(self, force: bool = False) -> dict  # refreshConfig: re-reads .env when st_mtime_ns/size/ino change;
                                                   # returns the cached dict (treat as read-only)
    on_change: Callable[[list[str]], None] | None  # set by App to `lambda provs: scheduler.call_soon(...)` (2.11):
                                                   # it only queues work and returns; never called under the lock
    def env_writable(self) -> bool
    def write(self, updates: dict) -> None         # writeEnvFile: template data/env.example when .env is missing,
                                                   # temp file + os.replace, mode 0600; raises ApiError(500, 'write_failed', ...)
    # Settings lock (threading.Lock, a leaf, 3.7): `config()` holds it while it stats, re-reads and rebuilds the cache;
    # `write()` holds it for the whole read .env -> update_env_text -> atomic write -> cache refresh, so two
    # POST /api/settings never drop each other's changes. Both collect the changed providers under the lock and call
    # `on_change(changed)` after releasing it.
    def overridden(self) -> list[str]
    def data_dir(self, cli_data: str | None) -> str   # section 3.1
def validate_settings(body: dict) -> dict          # server.md 6.8.4; ApiError(400, 'invalid', <same messages>)
```

Python never loads `.env` into `os.environ` (server.md 4.2). `DEFAULTS` keeps today's values, among them
`ANTHROPIC_MODEL = 'claude-opus-5-5'` and `ANTHROPIC_EFFORT = 'high'` (D16).

`engines.py` ports server.md 12 and 6.8.1-6.8.3, llm.md 3.2-3.3 (`engState`, `engDefOK`, `defEng`, `defModel`,
`srvDefModel`). Dependencies: `settings`, `providers`, `store.Prefs`.

```python
class Engines:
    def __init__(self, settings: Settings, prefs: 'Prefs', publish: Callable[[], None])
    def probe(self, provider: str, since_ms: int = 0) -> Future   # server.md 12.1, one in-flight probe per provider
    def refresh_stale(self) -> None                 # background probes older than 60 s
    def states(self) -> dict                        # D21, rules below
    def defaults(self) -> dict                      # {'eng': e, 'model': default_model(e)}
    def default_engine(self) -> str
    def default_model(self, eng: str) -> str        # prefs.models[eng] or '' (server engines), '' for quick
    def server_model(self, eng: str) -> str         # ANTHROPIC_MODEL / OLLAMA_MODEL, '' for quick
    def remember(self, eng: str, model: str) -> None   # prefs.update(fn) with fn: engine = eng; models[eng] = model
                                                       # (server engines); one read-modify-write under the prefs lock
    def config_payload(self) -> dict                # section 5.6
    def models(self, eng: str) -> dict              # {'models': [...]} or {'models': [], 'error': msg}
    def test(self, eng: str) -> dict                # {'ok', 'message', 'models'} (server.md 6.8.3)
```

Engine states (D21), computed from the probe state:

| Engine | Rule (first match) |
|---|---|
| `quick` | `{ok: true}` |
| `api` | SDK missing: `{ok: false, why: 'needs the anthropic package'}`; probe `ready === true`: `{ok: true}`; no key set: `{ok: false, why: 'no API key'}`; `ready === false`: `{ok: false, why: 'key not working'}`; else (not probed yet) `{ok: true}` |
| `ollama` | `ready === false`: `{ok: false, why: 'not reachable'}`; else `{ok: true}` |

Defaults (D8): `def_ok(e) = states[e].ok and (e != 'ollama' or default_model('ollama') or server_model('ollama'))`.
`default_engine()` = `prefs.engine` if it is one of `ENGINES` and `def_ok` (quick always qualifies); else the first of
`api`, `ollama` that qualifies; else `quick`. A stored `claude` never qualifies. With the SDK missing,
`anthropic.ready` is `false` and `anthropic.error` is `NO_SDK`, so the Engines dialog shows that text.

Server-side probe refresh: while at least one event stream is open, the scheduler (2.11) calls `refresh_stale()` every
60 s (the page no longer polls). Any change in a probe result (`ready`, `error`, `models`, `version`), in prefs, or in
the settings publishes a `config` event (section 6) through `publish`, which only calls `hub.coalesce('config', ...)`.
Probe state (results, in-flight futures, `checkedAt`) is guarded by the Engines lock, a leaf (3.7): probes run on
their own daemon threads with no lock held, store their result under the lock, and call `publish()` after releasing
it. Settings changes reach Engines through the scheduler: `App` sets `settings.on_change` to queue, on the scheduler
thread, `semaphore.pump()` for each changed provider, a fresh probe of it, and `publish()`.

### 2.9 Storage, ops, undo, payload (WP4)

`normalize.py` ports storage.md 2.2-2.3 (`storyBody`, `serialize`, `hydrate`) and 3.2 (import validation), D25.

```python
STORY_KEYS = ('id', 'role', 'title', 'author', 'engine', 'model', 'analyzedAt', 'textEdited', 'an', 'al', 'text')
def story_body(s: dict, with_text: bool = True) -> dict   # storage.md 2.2 defaults and key order
def serialize(p: dict) -> dict                  # storage.md 2.1 keys; stories keyed by s['id'] in js_key_order
def hydrate(raw: dict) -> dict                  # storage.md 2.3
def check_project_file(data) -> dict            # returns data['project'] or raises
    # ApiError(400, 'invalid', 'That file is not a project file.')  (not a JSON object)
    # ApiError(400, 'invalid', 'That file is not a Canon Beat Mapper project.')  (format, project, stories, originalId)
def normalize_import(raw: dict) -> tuple[dict, int]   # (project, number of dropped or repaired items); rules below
```

`normalize_import` rules (D25): start from `hydrate`. Then, without changing anything that is already well-formed:
`stories` must be a dict, else the file is refused (`That file is not a Canon Beat Mapper project.`); a story that is
not a dict is dropped; a story without a string `id` gets its key as id; `role` must be `original` or `fanfic`, else it
becomes `original` when the id is `originalId`, otherwise `fanfic`; `title` not a string becomes `''`; `an` that is not
a dict becomes `null`; in `an`: `events` not a list becomes `[]`, an event is dropped unless it is a dict with a non-empty
string `id` (not seen before in this analysis) and a finite number `pos` (not bool); a kept event gets `''` for a
missing or non-string `title`, `summary`, `fn`, `outcome`, `[]` for non-list `chars`, `drivers`, and `weight` not in
`major/minor/detail` becomes `minor`; `chars` not a list becomes `[]` and a character is dropped unless it is a dict
with a string `id`; `summary`, `logline` not strings become `''`, `themes` not a list becomes `[]`. `al` that is not a
dict, or whose story has no `an`, becomes `null`; in `al`: `beats` and `omitted` not dicts become `{}`; a beat entry is
dropped unless it is a dict whose `o` is `null` or a string and whose `rel` is one of `same/altered/inverted/new`; an
entry with `o` null gets `rel: 'new'`; `sim` not a finite number becomes 0; `note` not a string becomes `''`; an
`omitted` value that is not a string becomes `''`; `chars` not a list becomes `[]` (entries that are not dicts
dropped); `charMap` not a dict becomes `{}`; `themes` not a dict becomes `{shared: [], dropped: [], added: []}`.
`ficIds` keeps only ids of stories with role `fanfic`, without duplicates. If `originalId` names no story with role
`original`, the file is refused (`That file is not a Canon Beat Mapper project.`). Every fix adds 1 to the count.

Characters (the same coercions, so that `statusChip` (`CST[st][0]`), `quick_align`, scoring and the exports never see a
wrong type):

- `an.chars` entries (after the `id` check above): `name` not a non-empty string: the character is dropped; `role` not
  a string becomes `'supporting'`; `arc` not a string becomes `''`; `aliases`, `traits`, `motives` not lists become
  `[]`, and inside them every item that is not a string is dropped. A character id seen twice in one analysis: the
  later one is dropped. Event `chars` items that are not strings are dropped; `drivers` items are kept only if they are
  dicts with string `c` and `why`.
- `al.chars` entries (dicts only, see above): `o` and `f` must each be `null` or a string (else `null`); an entry with
  both `null` is dropped; `status` not a key of `CST` (`faithful`, `changed`, `absent`, `new`) is recomputed with
  `cleanAl`'s rule: `'new'` when `o` is null, `'absent'` when `f` is null, otherwise `'changed'`; `kept`, `lost`,
  `added` not lists become `[]`, and items that are not strings are dropped; `traitSim` and `motiveSim` not finite
  numbers (or bools) become `0`, and numbers are clamped to 0..1; `note` not a string becomes `''`.
- `al.charMap`: entries whose key or value is not a string are dropped. `al.themes` (a dict): `shared`, `dropped`,
  `added` not lists become `[]`, non-string items dropped. `divergence`, `verdict` not strings become `''`; `engine`
  not a string becomes `'claude'` (the label of the old default); `stale` other than `true` is removed.

Ids (exports.md 7.8: ids must work as path segments and inside `data-k`/`data-goto` values, which split on `|`):

- A story whose id fails `SAFE_ID` (`[A-Za-z0-9_-]{1,64}`, which also excludes `|`, `/` and spaces) gets a new id
  `'s' + rid()` (not in the project). Every reference is remapped in the same pass: the `stories` key and the
  record's `id`, `originalId`, `ficIds`, `hidden`.
- An event whose id fails `SAFE_ID` gets `new_beat_id(events)`. References remapped: within that story's `an`
  nothing refers to events; if the story is the original, every fanfic's `al.beats[*].o` and `al.omitted` keys; if
  the story is a fanfic, its own `al.beats` keys. A character id that fails `SAFE_ID` becomes `'c' + str(n)` with the
  first free `n`, remapped in that analysis's event `chars` and `drivers[*].c`, and in `al.chars[*].o`/`f` and
  `al.charMap` of the comparisons that point at it (the fanfic's own `al` for its characters; every fanfic's `al` for
  the original's).
- Each re-id adds 1 to the count. Import tests (`test_normalize.py`) include fixtures with a story id `a|b`, a story id
  `x/y`, an event id `e 1`, an `al.chars` entry with `status: 'weird'`, `kept: 'str'`, `traitSim: '0.5'`, an
  `an.chars` entry with `traits: null`, and a fanfic whose `al.charMap` has a numeric value. Each expects a clean
  project (all ids pass `SAFE_ID`, every reference resolves) and, through the API (`test_projects_api.py`), a 200
  answer whose view renders and exports (csv, md, html, svg) without a 500.

`store.py` (section 3 gives the formats):

```python
class DataDir:
    def __init__(self, path: str)                # creates path and path/projects
    def lock(self, info: str) -> None            # raises DataDirBusy(owner_info) if another process holds data/.lock
    def unlock(self) -> None
    def holder(self) -> str | None               # contents of .lock if it is held by someone else
class Gone(ApiError):                             # 410 'gone', 'That project was deleted.'
class ProjectStore:
    def __init__(self, data: DataDir, notify: Callable[[dict], None])   # notify(event) for 'project' events
    def lock(self, pid: str) -> ContextManager      # per-project threading.RLock (created on demand)
    def exists(self, pid: str) -> bool
    def get(self, pid: str) -> dict               # read file now (no cache), hydrate, set p['rev']; Gone if missing
    def list(self) -> list[dict]                  # [{id, name, updated, nf}] newest first (section 3.3)
    def new_pid(self) -> str                      # 'p' + rid() that has no file
    def create(self, p: dict, *, by: str | None = None) -> dict   # rev 1, updated now; writes; 'project' event; id must be free
    def update(self, pid: str, fn: Callable[[dict], Any], *, by: str | None = None, job: str | None = None,
               job_kind: str | None = None) -> Update      # job/job_kind go into the 'project' event (6.2)
    def delete(self, pid: str, *, by: str | None = None) -> None   # under the lock; Gone if missing; 'project' deleted event
    job_writes: JobWrites                         # what jobs stored, recorded by jobrun under the project lock (5.5)
class Update(NamedTuple):
    result: Any; diff: 'Diff'; rev: int; project: dict    # project after the write (or unchanged copy if diff is empty)
class Prefs:                                       # data/prefs.json
    def __init__(self, data: DataDir)
    def get(self) -> dict                          # deep copy
    def update(self, fn: Callable[[dict], None]) -> bool
        # under the prefs lock: copy, fn(copy) mutates it, normalise (3.5); if it differs from the current value,
        # atomic write, replace, return True; else False. The only way to change prefs (remember, POST /api/prefs,
        # POST /api/queue, the localStorage migration of 8.7), so concurrent changes never drop each other.
    def set(self, **changes) -> bool               # update(lambda d: d.update(changes)) for whole top-level keys
```

`ProjectStore.notify` is wired by `App` (2.11) to one function:
`lambda ev: (hub.publish('project', ev), hub.coalesce('projects', 0.2, lambda: ('projects', {'list': store.list()})))`.
That is the only source of `projects` events for project changes; there is no separate list watcher. The store calls
`notify` while it holds the project lock (so `project` events are in `rev` order per pid); both hub calls only queue
work under the hub lock (a leaf) and return.

`update(pid, fn)`: under `lock(pid)`: `p = get(pid)` (Gone if missing), `before = copy.deepcopy(p)` (cheap: strings
are shared, not copied), `result = fn(p)` (fn mutates `p`, may raise `ApiError`/`LlmError` before changing anything),
`diff = diff_project(before, p)`; if the diff is empty, return without writing; else `p['updated'] = now_iso()`,
`p['rev'] = before['rev'] + 1`, atomic write (an `OSError` raises `ApiError(500, 'write_failed', save_err(e))` and the
file stays as it was), then `notify` the `project` event while still holding the lock, and return.

`undo.py`:

```python
PFIELDS = ('name', 'created', 'originalId', 'hidden')       # project fields with plain before/after entries
SFIELDS = ('role', 'title', 'author', 'engine', 'model', 'analyzedAt', 'textEdited', 'an', 'al', 'text')
JOB_ONLY = ('engine', 'model', 'analyzedAt')    # story fields only analyses write (5.5 step 2)
class Diff:                                        # what one write changed
    fields: dict          # key -> (before, after) for PFIELDS
    fic_ids: tuple        # (before list, after list) or None
    stories: dict         # sid -> (before record | None, after record | None)
    orig_fp: str          # an_fp of the original after the write (5.5 step 6)
    def empty(self) -> bool
    def changed_sids(self) -> list[str]            # sids added, removed or with any SFIELD changed, in after-order then removed
def diff_project(before: dict, after: dict) -> Diff
class UndoStore:
    def __init__(self, depth: int = 20)
    def push(self, client: str, pid: str, diff: Diff) -> None
    def pop(self, client: str, pid: str) -> 'Step | None'
    def available(self, client: str, pid: str) -> bool
    def drop_client(self, client: str) -> None; def drop_project(self, pid: str) -> None
class JobWrites:                                   # what jobs stored in this run (5.5 steps 2 and 6), in memory,
                                                   # at most LIMIT = 20000 entries (the oldest go); ProjectStore.job_writes
    def analysed(self, pid: str, s: dict, text: str) -> None   # s holds the analysis a job made from text
    def compared(self, pid: str, s: dict) -> None  # s holds the comparison a job made
    def made(self, pid: str, s: dict, key: str) -> bool        # s[key] ('an' | 'al') is what a job stored (None is)
    def text_of(self, pid: str, s: dict) -> str | None         # text_fp of the text s's analysis was made from
def text_fp(text: str) -> str                      # sha1 hex of the text (UTF-8, lone surrogates kept)
def step_from_diff(diff: Diff) -> 'Step'           # entries, section 5.5
def apply_undo(p: dict, step: 'Step', jobs: JobWrites | None = None) -> str
                                                   # mutates p; returns 'all' | 'part' | 'none' (section 5.5);
                                                   # jobs None: nothing known about job writes
```

`ops.py` implements every op of section 5.4 and the example map (D2 guard b):

```python
class Ops:
    def __init__(self, store: ProjectStore, undo: UndoStore, queue: 'JobQueue', engines: Engines)
    def client_lock(self, client: str) -> ContextManager
        # one threading.Lock per client id (created on demand, dropped when no request holds or waits for it). Held
        # for the whole of every
        # op, create, import, enqueue and bulk request of that client that names 'example', so two requests of one
        # client can never both materialize (D2 guard b). It is the outermost lock (3.7).
    def resolve(self, pid: str, client: str) -> str | None
        # pid unchanged when pid != 'example'; for 'example': the mapped pid when the map has one for this client and
        # that project still exists, else None (= the example itself, not materialized)
    def materialize(self, client: str, prepare: Callable[[dict], Any] | None = None) -> tuple[str, dict, Any]
        # caller holds client_lock(client). p = make_sample(); p['id'] = store.new_pid(); p['created'] = now_iso();
        # result = prepare(p) (may raise: nothing stored); store.create(p, by=client); map client -> p['id'];
        # returns (pid, project_view(stored), result)
    def resolve_or_materialize(self, pid: str, client: str, check: Callable[[dict], None] | None = None) -> tuple[str, dict | None]
        # used by api.py before queue.enqueue and queue.bulk. Caller holds client_lock(client) when pid == 'example'.
        # resolve(); if it gives a pid: (pid, None). Else run check(make_sample()) first (the enqueue or bulk
        # refusals of 4.6/4.7 against the in-memory example; a refusal raises and nothing is stored), then
        # materialize(client) and return (new pid, its view).
    def run(self, pid: str, name: str, client: str, args: dict) -> dict   # the op answer of section 5.4
    def create_project(self, client: str, args: dict) -> dict
    def import_file(self, client: str | None, text: str) -> dict          # client None: the command line (no undo drop)
    def delete_project(self, pid: str, client: str) -> dict
    def forget_client(self, client: str) -> None    # drop the example map entry (with undo expiry, and on open=1)
```

`JobQueue` never imports `example.py` and never calls `store.create`: materialization for jobs happens in `api.py`
through `Ops.resolve_or_materialize`, before `queue.enqueue`/`queue.bulk` are called with the real pid (4.6, 4.7).
The example map itself (`client -> pid`) is guarded by the ops map lock, a leaf (3.7).

`payload.py` (section 7):

```python
def project_view(p: dict, *, sample: bool = False) -> dict    # the ProjectView of section 7
def answer(p: dict, client: str | None, undo: UndoStore, *, sample=False, result=None, project=True) -> dict
def fanfics(store: ProjectStore, exclude: str | None) -> list[dict]
```

### 2.10 `queue.py` and `jobrun.py` (WP5)

Ports queue.md 2-12 (index.html 2331-2652) and llm.md 2. Section 4 gives the behaviour.

```python
class JobQueue:
    def __init__(self, data: DataDir, store: ProjectStore, engines: Engines, settings: Settings, prefs: Prefs,
                 hub: 'EventHub')
    lock: threading.RLock
    seq: int                                        # +1 under the lock for every jobs/progress payload built (6.2)
    before_orig: set[str]                           # running fanfic analyses stored before the original (4.9)
    def start(self) -> None                         # load jobs.json, startup recovery, start the wake thread, pump
    def stop(self, timeout: float = 2.0) -> None    # shutdown rules of section 4.12
    def snapshot(self) -> dict                      # {now, seq, paused, conc, jobs: [JobView]}
    def view(self, j: dict) -> dict                 # JobView
    def check(self, p: dict, kind: str, sid: str) -> None
        # the refusals of 4.6 steps 5-7 against a project dict (stored or the in-memory example); no lock, no change
    def enqueue(self, client: str, pid: str, kind: str, sid: str, *, eng=None, model=None, deep=False,
                remember=False, quiet=False) -> dict    # {pid, job, dup, ahead}; ApiError on refusal
        # pid is a real stored pid (api.py resolved or materialized 'example' first). Steps 1-7 of 4.6 run with no
        # queue lock held (they read the project, Engines and prefs); only step 8 takes the queue lock.
    def bulk(self, client: str, pid: str, which: str, *, eng=None, model=None) -> dict   # {pid, n, eng, model, ids}
    def command(self, job_id: str, cmd: str) -> dict    # {applied: bool}; ApiError 404 not_found
    def set_queue(self, paused: bool | None, conc: int | None) -> dict   # snapshot
    def clear(self) -> dict                         # {removed: n}
    def cancel_where(self, pid: str, sid: str | None = None) -> int
    def pending(self, pid: str, sid: str) -> dict | None
    def pump(self) -> None

class JobCtx:                                       # llm.md 2
    eng: str; model: str; deep: bool; cp: dict | None; cancel: CancelToken   # providers.CancelToken (2.7)
    def num_ctx(self) -> int                        # current OLLAMA_NUM_CTX from settings.config()
    def step(self, t: str) -> None; def sub(self, t: str) -> None; def prog(self, i: int, n: int) -> None
    def chars(self, c: int, phase: str | None = None) -> None; def started(self, m: str) -> None
    def usage(self, u: dict) -> None; def save(self) -> None
    def check_cancel(self) -> None                  # raises LlmError('cancelled', 'The request was cancelled.')
    def on_cancel(self, fn) -> Callable[[], None]

def run_job(q: JobQueue, j: dict, ctx: JobCtx) -> None     # dispatch; raises LlmError on failure
def run_analyse(q: JobQueue, j: dict, ctx: JobCtx) -> None # jobAnalyse (queue.md 10.6) + P18 note
def run_compare(q: JobQueue, j: dict, ctx: JobCtx) -> None # alignJob (queue.md 10.7)
```

### 2.11 `events.py`, `server.py`, `api.py`, `app.py`, `cli.py` (WP6)

```python
# events.py
class Scheduler:                                    # ONE daemon thread: a heap of (due, seq, fn) and a Condition
    def call_at(self, due_s: float, fn: Callable[[], None]) -> None    # time.monotonic() based
    def call_soon(self, fn) -> None; def call_later(self, delay_s: float, fn) -> None
    def every(self, period_s: float, fn) -> None    # re-arms itself after fn returns
    def stop(self) -> None
    # fn always runs on the scheduler thread with no lock held; an exception is logged and the loop goes on.
    # Users: hub coalescing, the client janitor (every 60 s), the probe refresh (every 60 s), settings on_change work.
class Conn:                                         # one open /api/events stream
    client: str; q: queue.Queue                     # bounded (1000 lines)
    dead: bool                                      # set by publish when q is full; the stream thread ends the stream
    prelude: list | None                            # buffer while the connect snapshots are built (6.1)
class EventHub:
    def __init__(self, sched: Scheduler)
    def connect(self, client: str) -> Conn          # registers the Conn (prelude pending); marks an older Conn of the
                                                    # same client dead
    def disconnect(self, conn: Conn) -> None        # records closed_at for the client; called by the stream's thread
    def publish(self, type_: str, payload: dict, to: str | None = None) -> None
        # never blocks and never calls out: under the hub lock, put the line on each Conn (into conn.prelude while it
        # is pending); a full queue only sets conn.dead = True (no disconnect() here: that would re-take the lock)
    def coalesce(self, key: str, delay_s: float, make: Callable[[], tuple[str, dict] | None]) -> None
        # under the hub lock: if no call is pending for key, schedule one; the scheduled call runs make() on the
        # scheduler thread with no lock held, then publish(); make() may take the queue lock or call store.list()
    def touch(self, client: str) -> None            # any request from a client counts as activity
    def has_streams(self) -> bool
    on_expire: list[Callable[[str], None]]          # called (on the scheduler thread, no lock held) with a client id
                                                    # 10 min after its last stream closed (or after its last request if
                                                    # it never opened one)

# server.py
class Server(ThreadingHTTPServer):                  # protocol HTTP/1.1, dual-stack '::'
    daemon_threads = True
    allow_reuse_address = (os.name != 'nt')         # on Windows SO_REUSEADDR would let a second server bind a used port
    request_queue_size = 64
    def __init__(self, app: 'App', host: str, port: int)   # binds and listens in __init__ (port errors raise here)
    def server_bind(self)                           # socketserver.TCPServer.server_bind only: no socket.getfqdn()
                                                    # (it can take seconds for '::'); server_name = host, server_port set
    def handle_error(self, request, client_address) # silent for ConnectionError/TimeoutError (a client that resets a
                                                    # kept-alive connection between requests: Node prints nothing);
                                                    # socketserver's traceback report for anything else
class Handler(BaseHTTPRequestHandler):              # do_GET/HEAD/POST/PUT/PATCH/DELETE/OPTIONS -> handle()
    body_state: str                                 # per request: 'none' (no body), 'unread', 'read' (5.1)
def norm_path(target: str) -> tuple[str, dict]      # server.md 6.1 step 4 (WHATWG path rules), query dict
def hostname_of(host: str) -> str | None; def host_allowed(host: str, cfg: dict) -> bool   # server.md 6.2
def read_body(handler, limit: int) -> bytes         # Content-Length or chunked; 413 too_large past limit (5.1)
def drain_body(handler, cap_bytes: int = 1 << 30, cap_s: float = 30.0) -> bool
                                                    # read and discard the unread body; False past a cap
def send_json(handler, status: int, obj, headers=None) -> None   # js_json, redacted; applies the early-answer rule (5.1)
class NdjsonStream:                                 # chunked NDJSON writer with an EOF watcher thread
    def __init__(self, handler, on_close: Callable[[], None]); def send(self, obj: dict) -> bool; def end(self) -> None

# api.py
ROUTES: list[Route]                                 # (method set, path regex, handler, body limit)
def dispatch(app, handler, method: str, path: str, query: dict) -> None

# app.py
class App:
    def __init__(self, env_path: str, cli: dict, data_dir: str | None, *, shell_env=os.environ)
    settings: Settings; data: DataDir; store: ProjectStore; prefs: Prefs; engines: Engines
    undo: UndoStore; sched: Scheduler; hub: EventHub; queue: JobQueue; ops: Ops; server: Server | None
    signal: str | None                              # the name of the first SIGINT/SIGTERM
    def start(self) -> None                         # the startup order below
    def stop(self) -> None                          # the shutdown order below; runs on the main thread
class StartError(Exception)                         # the program cannot start: cli prints it, exit 1
def cant_use_data(path: str, e: OSError) -> str     # "Can't use the data folder <path>: <strerror>." (9.4)
def venv_hint() -> str | None                       # the .venv line after the no-SDK line (9.4)
def install_signal_handlers(app: App) -> None       # SIGINT/SIGTERM handlers (signals, below)
def wait_for_signal(app: App) -> str                # waits for the first signal; returns its name

# cli.py
def main(argv: list[str] | None = None) -> int      # section 9.4
```

Threads. Every thread the program starts is created with `daemon=True`: request handler threads
(`daemon_threads`), job workers, the queue's wake thread, the scheduler, probe threads, the `/api/llm` EOF watchers and
the thread that runs `serve_forever()`. The main thread runs no requests.

Startup order (`serve`, `App.start`): (0) on the main thread, the signal handlers (below); (1) settings; (2) data
folder and its lock (3.7): `App.start` raises `StartError` (printed by `cli`, exit 1) when another server holds the
lock, and with `Can't use the data folder <data>: <reason>.` (9.4) when `DataDir(...)` or the lock raises `OSError`
(a folder that cannot be created or written); (3) stores, prefs,
undo, scheduler, hub, engines, ops, queue objects (nothing started); (4) `Server(...)`: bind and listen (a port error
prints the hint of server.md 3.2 and exits 1 before any job has started or been marked running); (5) `queue.start()`
(recovery, wake thread, first pump); (6) scheduler timers (janitor, probe refresh) and the first probes; (7)
`serve_forever()` on a daemon thread; (8) the startup lines, `--open`. The main thread then waits on `stop_event`.

Signals: handlers for SIGINT and SIGTERM (SIGTERM where the platform has it) are installed in the main thread by
`app.install_signal_handlers(app)`, which `App.start()` calls first, before startup step 1, so a signal during startup
is a clean shutdown too. The first signal stores its name in `App.signal` and sets `stop_event`. While the startup
lines wait for the first probes (`concurrent.futures.wait(probes, 0.1)` in a loop), they stop waiting once
`stop_event` is set and skip the probe status lines and `--open`; `wait_for_signal(app)` (which installs the handlers
again, harmlessly) then returns at once with `App.signal`. The main thread wakes and runs `App.stop()`:
`server.shutdown()` (legal here: it is
called from a thread other than the one running `serve_forever`) and `server.server_close()`; `queue.stop()` (4.12);
`hub.close_all()` (every stream gets `dead = True`); `sched.stop()`; wait up to 2 s in total for workers and stream
threads (`join` with the remaining time); flush stdout/stderr; `os._exit(0)` if any non-finished thread remains, else
return 0. A second signal at any time calls `os._exit(1)` at once (server.md 3.3). The data-dir lock is released by
the OS when the process ends.

---------------------------------------------------------------------------------------------------------------------

## 3. Data on disk

### 3.1 Where

The data directory (D17) is, first match: `--data DIR` (relative to the current folder); `CBM_DATA_DIR` read through
the settings precedence (shell environment, then `.env`; a relative value is relative to the folder of the `.env`
file); `<folder of the .env file>/data`. The `.env` path is `--env PATH`, else `./.env` in the current folder
(`os.path.abspath`, symlinks not resolved). `serve`, `list`, `export` and `import` resolve it the same way.

```
<data>/
  .lock                       held by the running server (and by `import` while it runs)
  projects/<pid>.json         one file per project
  jobs.json                   the job queue
  prefs.json                  default engine and models, queue pause and concurrency
  *.tmp                       short-lived temp files of atomic writes (removed at start if older than 1 hour)
```

### 3.2 Project file: `projects/<pid>.json`

The project file format of the export (storage.md 3.1) with `rev` added, written with `js_json(obj, indent=1)` as UTF-8
(lone surrogates escaped as `\udXXX`, as `JSON.stringify` writes them):

```json
{
 "format": "canon-beat-mapper",
 "version": 1,
 "exported": "2026-12-09T10:15:02.114Z",
 "rev": 7,
 "project": {
  "id": "pk3j9a2bmq4x1",
  "name": "Romeo and Juliet: fanfic comparison",
  "created": "2026-12-01T09:00:00.000Z",
  "updated": "2026-12-09T10:15:02.114Z",
  "originalId": "s8f2k1q0ab3c",
  "ficIds": ["sq0w8e7r6t5y"],
  "hidden": [],
  "stories": { "s8f2k1q0ab3c": { "id": "s8f2k1q0ab3c", "role": "original", "...": "storyBody key order" } }
 }
}
```

- `exported` is the time of this write; `rev` starts at 1 and increases by 1 on every write. `project` is the
  canonical form `serialize(hydrate(serialize(p)))` (key order of storage.md 2.1-2.2, stories in `js_key_order`; it
  equals `serialize(p)` for every project that is already canonical, and drops dangling `ficIds`), so a stored file can
  be opened by Open file and by `import` and equals what `get()` gives.
- The file name stem must equal `project.id` and match `SAFE_ID`. Python never writes the example (`example`).
- Reading (`ProjectStore.get`): parse; `format` must be `canon-beat-mapper`, `version` must be 1 (a higher version is
  refused: the file is skipped in the list with a log line, and `get` answers 500 `read_failed` `That project was saved
  by a newer version of Canon Beat Mapper.`); `rev` missing or not an int means 0; then `hydrate(project)`.
  A file that does not parse, whose id differs from its name, or whose project is not in the shape the program writes
  (every `stories` value an object whose `id` is its key, with `title`, `author` and `text` strings and `an`, `al`
  objects where present; `ficIds` and `hidden` lists and `originalId` a string where present; reason `its project data
  is not in the expected shape`), is skipped in the list with one log line per change of its stat key, and `get`
  answers 500 `read_failed` `Could not read <path>: <reason>.` These files are never deleted or overwritten
  automatically.
- Files written by the browser version reach the data folder only through import (API, page migration or CLI), which
  normalises them (2.9) and writes the current format.

### 3.3 Project list

`ProjectStore.list()` returns `[{id, name, updated, nf}]`, `nf = len(ficIds)`, sorted by `updated` descending (string
compare), ties by `id`; a missing `updated` sorts last (storage.md 2.4 allows this). To avoid re-reading every file,
the list keeps per file `(st_mtime_ns, st_size, st_ino) -> {id, name, updated, nf}` and re-reads a file only when its
stat key changes. This cache holds list metadata only; project data is always read from disk (D17).

### 3.4 `jobs.json`

```json
{"format": "canon-beat-mapper-jobs", "version": 1, "jobs": [ <job records, (ord, id) order, all fields of 4.1, cp included> ]}
```

Written with `js_json(obj)` (compact) by atomic replace. Write points are queue.md 11 except progress-only changes
(`step`, `sub`, `prog`, `chars`, `modelUsed`, `usage`): these are not written on their own; the next write of any kind
includes the current values. The reason is that the file holds every checkpoint and a running job restarts from its
checkpoint anyway (4.12). A write error is logged and the in-memory state is kept (queue.md 11).

How a write happens (`JobQueue.persist()`), so that no queue operation waits for serialisation or `fsync`:
(1) under the queue lock: `wseq += 1`, and take a snapshot: a list of shallow copies of the job records in
`(ord, id)` order. A record's `cp` is never mutated in place (`ctx.save()` assigns a new deep copy, `cp = None`
replaces it), so the snapshot can share it. (2) Release the queue lock. (3) Under the jobs-file lock (a separate
`threading.Lock`, never held together with the queue lock): if `wseq` of this snapshot is greater than
`written_seq`, serialise, `atomic_write`, set `written_seq`; else skip (a newer snapshot was already written). The
caller does the write itself, so `ctx.save()` still returns only after its checkpoint is on disk (queue.md 10.4).
Storing each job's `cp` in its own file is a possible later change, not planned.

Reading at start: a
missing file means an empty queue; a file that does not parse is renamed to `jobs.json.bad-<ms>` and the queue starts
empty (log line); a record with missing fields gets the defaults of 4.1; a record with an unknown `status` becomes
`failed` with `error: 'This job was stored in an unknown state.'`, `errCode: 'error'`; a record without a string
`id`, `pid` or `sid` is dropped.

### 3.5 `prefs.json`

```json
{"engine": "", "models": {"api": "", "ollama": ""}, "queue": {"paused": false, "conc": 1}}
```

Missing file or keys mean these defaults; `conc` is clamped to 1..3; `engine` must be one of `ENGINES` or `''`.
Written compact by atomic replace whenever a value changes (remember on enqueue, `POST /api/prefs`, `POST /api/queue`,
the one-time localStorage migration of 8.7), always through `Prefs.update(fn)` (2.9): one read-modify-write under the
prefs lock, so two concurrent changes (for example remembers for `api` and `ollama`) never drop each other.

### 3.6 Atomic writes

`atomic_write(path, data: bytes)`: write `<dir>/.<name>.<8 hex>.tmp`, flush, `os.fsync`, `os.replace(tmp, path)`,
then fsync the directory where the platform allows (skip on Windows). On Windows, `os.replace` may fail with
`PermissionError` while a reader has the file open: retry up to 10 times, 20 ms apart. On any failure the temp file is
removed and the target is unchanged. Mode of new files: 0o600 for `.env` (server.md 5.5), default umask for data files.

`save_err(e)` (storage.md 7): `errno` ENOSPC or EDQUOT gives `Storage is full. Delete old projects or save a project
file.`; otherwise `str(e)`.

### 3.7 Locks

| Lock | Kind | Protects | Taken by |
|---|---|---|---|
| data-dir lock | OS file lock on `data/.lock` (`fcntl.flock(LOCK_EX\|LOCK_NB)`; Windows `msvcrt.locking(LK_NBLCK, 1)`) | one server per data folder (D17) | `serve` for its lifetime; `import` while it runs |
| client lock | `threading.Lock` per client id (`Ops.client_lock`) | materialization of the example for that client (D2 guard b) | ops, create, import, enqueue, bulk of that client that name `example` |
| project lock | `threading.RLock` per pid, created on demand (`ProjectStore.lock`) | read-modify-write of one project file; delete | every op, job write, delete, import/create of that id |
| queue lock | one `threading.RLock` in `JobQueue` | job list, order, statuses, `seq`/`wseq`, wake time | queue methods, `JobCtx` methods |
| jobs-file lock | `threading.Lock` in `JobQueue` | writing `jobs.json`, `written_seq` (3.4) | `persist()` after the queue lock is released |
| prefs lock | leaf | `prefs.json` | `Prefs.get/update/set` |
| settings lock | leaf | `.env` cache and `.env` writes (2.8) | `Settings.config/write` |
| engines lock | leaf | probe results, in-flight probes, model list cache | `Engines` methods |
| semaphore lock | leaf, one per provider (a `Condition`) | the FIFO of waiters, running count | `FifoSemaphore` methods |
| ops map lock | leaf | the example map `client -> pid` | `Ops.resolve/materialize/forget_client` |
| list-cache lock | leaf | the stat-keyed list cache (3.3) | `ProjectStore.list` |
| undo lock | leaf | the stacks | `UndoStore` methods |
| job-writes lock | leaf | what jobs stored (5.5) | `JobWrites` methods (taken by jobrun's write `fn` and by undo under the project lock) |
| hub lock | leaf | connections, client registry, pending coalesce keys | `EventHub` methods |
| scheduler lock | leaf (the scheduler's `Condition`) | the timer heap | `Scheduler` methods |
| token lock | leaf, one per `CancelToken` | the event and its closers | `CancelToken` methods |

Order (outer to inner): client lock, then project lock, then leaf locks; or queue lock, then leaf locks; the jobs-file
lock is taken with no other lock held, except the client lock (4.6 holds it until an enqueue on the example has
written `jobs.json`). Rules:

1. Never take a project lock while holding the queue lock, and never the queue lock while holding a project lock. Ops
   release the project lock before they call the queue (cancel, enqueue); jobs call `store.update` without the queue
   lock and take the queue lock afterwards.
2. A leaf lock is held only around its own data. Nothing is called while a leaf lock is held: no callback
   (`on_change`, `on_queued`, `on_expire`, `notify`), no `publish`/`coalesce` of another object, no `make()`, no closer,
   no provider or file call except the lock's own file. Work found under a leaf lock is collected, the lock is
   released, then the work is done.
3. While a project lock is held, a thread may only: read and write that project's file, compute the change
   (`fn`), call `UndoStore` and `hub.publish`/`hub.coalesce` (which only queue work). It never calls `Engines`,
   `Settings`, providers or the queue. So a job's write `fn` gets every value it needs before `store.update`
   (4.8: `engines.server_model(eng)` is read first).
4. While the queue lock is held, a thread may call `hub.publish`/`hub.coalesce`, `Prefs.update`/`get` and
   `threading.Event.set`, and start threads; it never calls `Engines`, `Settings`, providers, closers, the store or
   `persist()`'s file write. Closers of a cancelled job are collected under the queue lock and run (through
   `CancelToken.cancel()`) after it is released.
5. Coalesced `make()` functions, `on_expire` callbacks and settings `on_change` work run on the scheduler thread with no
   lock held. `make()` may take the queue lock (jobs, progress) or call `store.list()` (projects) or
   `engines.config_payload()` (config), and may publish; nothing it does can wait for the hub lock while holding it.
6. `CancelToken.cancel()`, `FifoSemaphore` notifications, `Settings.on_change` and `publish` on a full queue follow
   rule 2: decide under the lock, act after releasing it. `publish` never calls `disconnect` (it only sets
   `conn.dead`); the stream's own thread calls `hub.disconnect`.

Reads (`get`, `list`) take no project lock: atomic replace means a reader sees the old or the new file, never a mix.
WP6 adds a debug mode (`CBM_TEST=1` and `CBM_LOCKCHECK=1`) that wraps every lock above in a checker raising
`AssertionError` when rule 1 or 2 is broken; the API tests run with it on.

`.lock` content: `pid=<os pid> port=<port> started=<iso>`. A second `serve` on the same folder exits 1 with
`Another Canon Beat Mapper server is using <data> (<content>). Stop it first, or use --data to pick another folder.`
`import` exits 1 with `The server is running on <data>. Stop the server first, or import from the page.` (D18).
`list` and `export` take no lock.

### 3.8 Ids

Project `'p' + rid()` (no file with that name), story `'s' + rid()` (not in the project), beat `'e' + rid()[:6]` (not
in that analysis), job `'j' + rid()` (not in the queue), client ids are made by the page (8.3). Imported project ids
are kept when they match `SAFE_ID`, are not `example`, and no file has that id (storage.md 3.2). Imported story, event
and character ids that fail `SAFE_ID` are replaced and every reference remapped (2.9).

---------------------------------------------------------------------------------------------------------------------

## 4. The job queue

Everything in queue.md 2-12 holds unless this section says otherwise. Threads replace asyncio: one wake thread, one
worker thread per running job, and the queue lock (3.7) around every change of the job list.

### 4.1 Job record

Exactly queue.md 2 (field names, types, initial values): `id, kind, pid, pname, sid, stitle, role, oid, eng, model,
deep, status, ord, created, started, finished, step, sub, prog, chars, error, errCode, note, attempts, retryAt, cp,
phase, usage, modelUsed`. `eng` is one of `api`, `ollama`, `quick` (a stored `claude` job becomes `failed` at start
with errCode `bad_engine` and error `That engine is not available here. Choose another engine.`). `error` texts are
redacted before they are stored.

JobView (what pages receive, D7): the record without `cp`, plus `resumable = bool(cp) or phase != ''` and
`blockedBy = id of blocked_by(j)` for `queued`/`waiting` jobs, else `null`.

### 4.2 Statuses and transitions

queue.md 3 unchanged. Live = `queued`, `running`, `waiting`; finished = `done`, `failed`, `cancelled`.

### 4.3 Ordering

queue.md 5 unchanged: sort key `(ord, id)`; new `ord = now_ms() * 1000 + (seq % 1000)` with a per-process counter;
`set_order(live_list)` with `floor(prev) + 1`; `retry` keeps `ord`.

### 4.4 Dependencies

fix3 3e0c07b (P13). `blocked_by(j)` = the first job `k` in sorted order with `k is not j`, `k` live, `k.pid == j.pid`,
on the same text (`k.sid == j.sid`, or `j.kind == 'compare'` and `k.sid == j.oid`), and one of: `k.status ==
'running'`; `j.kind == 'compare'` and `k.kind == 'analyse'`; `(k.ord, k.id) < (j.ord, j.id)` unless `j.kind ==
'analyse'` and `k.kind == 'compare'` (an analysis does not wait for a comparison of its text that has not started).
`pending(pid, sid)` = the running job of that pid and sid, else the first live one (fix3).

### 4.5 Dedup

`add_job` returns an existing job with `status == 'queued'` and equal `kind, pid, sid, eng, model or '', bool(deep)`
(queue.md 7). The answer then has `dup: true` and nothing changes.

### 4.6 Enqueue (`POST /api/jobs`)

Who does what: `api.py` runs steps 1-2 (and, for `example`, the checks 5-7 against the in-memory example before it
materializes); `JobQueue.enqueue` runs steps 3-8 with the real pid. Only step 8 takes the queue lock. Each refusal is
an `ApiError`. A refusal changes nothing, with one exception: step 4 (`remember`) has already been applied when a
later step refuses, as today.

1. `client` valid (400 `invalid` `Missing client id.`); `kind` in `analyse`, `compare` (400 `invalid`
   `Unknown job kind.`).
2. Project (`api.py`): when `pid != 'example'`, use it (`SAFE_ID` failure or missing file: 410 `gone` `That project was
   deleted.`). When `pid == 'example'`: under `ops.client_lock(client)`, `ops.resolve_or_materialize(pid, client,
   check=lambda p: queue.check(p, kind, sid))`: a mapped pid is used as it is; otherwise steps 5-7 run against
   `make_sample()` in memory, and only if they pass is the example materialized (stored as a new project, `rev` 1,
   `by: client`). The client lock is held until `queue.enqueue` returns, so a second request of the same client waits
   and then resolves to the same project. The answer then carries the new `pid` and the full `project` view
   (`api.py` adds `project` to the queue's answer).
3. Engine: `eng` missing or `null` means `engines.default_engine()`; `eng` not in `ENGINES`: 400 `bad_engine`
   `That engine is not available here. Choose another engine.` `model`: for server engines, missing or `null` means
   `engines.default_model(eng)`; for quick it is `''`. `deep = bool(deep) and eng != 'quick'`.
4. `remember` true and `eng != 'quick'`: `engines.remember(eng, model)` (before the remaining checks, as today;
   publishes `config`).
5. Story missing: 410 `gone` `That text is no longer in this project.` (the page shows nothing for this one).
6. `kind == 'analyse'` and `js_trim(text) == ''`: 409 `notext` `Add the text of “{trunc(title, 30)}” first.`
7. `kind == 'compare'`: `sid == originalId`: 400 `invalid` `The original cannot be compared with itself.`;
   original missing or without `an`: 409 `noorig` `Analyse the original first.`; story without `an`: 409 `nofic`
   `Analyse this fanfic first.`
   Steps 5-7 are `JobQueue.check(p, kind, sid)` on the project read from disk (no lock).
8. Under the queue lock: `add_job({kind, pid, pname: p.name, sid, stitle: s.title, role: s.role, oid: p.originalId,
   eng, model, deep})`; not a duplicate: take the `jobs.json` snapshot, `coalesce('jobs')`, `pump()`; release the
   lock; write the snapshot (3.4). Answer 200 `{pid, job: JobView, dup, ahead, project?}` with `ahead` = number of
   live jobs `k != job` with `k.ord < job.ord`.

The page builds the toasts from the answer (queue.md 10.1): duplicate (not quiet) `That is already in the queue.`;
queued (not quiet, eng not quick) ``{Analysis|Comparison} of “{trunc(stitle, 32)}” queued with {engDesc}{, after N
other job(s)}.``; refusals show `error.message` as an error toast, except `gone` (silent).

### 4.7 Bulk enqueue (`POST /api/jobs/bulk`)

`{client, pid, which, eng?, model?}`. `which`: `unanalysed` or `compare-all` (else 400 `invalid`). Example resolution
as 4.6 step 2, with `check` = "the selection below is not empty and `compare-all` has an analysed original" (so a bulk
request that would queue nothing never materializes the example); engine defaults as 4.6 step 3. Selection
(queue.md 10.2), original first then `ficIds` order:

- `unanalysed`: `[original, *fics]` with no `an`, non-blank text, and no pending job (`pending(pid, sid)` is None).
- `compare-all`: every fic with `an`; if the original has no `an`: 409 `noorig` `Analyse the original first.`

Each item runs 4.6 steps 5-8 with `quiet`; refusals are skipped; duplicates count. Answer 200
`{pid, n, eng, model, ids: [job ids], project?}`. The page toasts ``{n} {analysis|analyses|comparison|comparisons}
queued with {engDesc(eng, model)}.`` when `n > 0`.

### 4.8 What a job writes (under which lock)

All project writes go through `store.update(pid, fn, job=j.id)`, so they run under that project's lock against the
current file (queue.md 8, D17), and send one `project` event with `job` set. Rules:

- Analysis stored (queue.md 8.1): before `store.update`, with no lock held, the worker computes
  `model_value = (j.modelUsed or j.model or engines.server_model(eng) or None)` for server engines, else `None` (rule 3
  of 3.7: `fn` never calls `Engines`). `fn` raises `LlmError('gone')` if the story is missing; sets `an`,
  `engine = j.eng`, `model = model_value`,
  `analyzedAt = readAt` (taken before the text was read, 4.9 step 1), and records it with
  `store.job_writes.analysed(pid, story, text read)` for undo (5.5); when the story's text is no longer the text the
  job read and `textEdited` is not later than `readAt` (an undo put an older text back with its older `textEdited`,
  5.5 step 6), `textEdited = edited_after(readAt)`, so the analysis shows as older than the text; if the story's
  current role is `original`, every fanfic in `ficIds` that has an `al` gets `al['stale'] = True`; else the story's
  `al = None`. Returns `{role, fics: [{id, title} of analysed fanfics], origReady, pname}`.
- Comparison stored (queue.md 8.2): `fn` raises `gone` if the fanfic is missing; if the original is missing, or the
  original's or the fanfic's `analyzedAt` differs from the values read when the comparison started, sets
  `al['stale'] = True` and the job note `one of the texts was re-analysed meanwhile, so compare it again`; then
  `f['al'] = al` and `store.job_writes.compared(pid, f)`.
- Nothing else is ever written by a job (queue.md 8.3).
- A missing project: `store.update` raises `Gone`, the job fails with errCode `gone` (`The project or text was
  removed.`) and nothing is re-created. A write error: errCode `save_failed`, message `save_err(e)`.
- Job results are not undo steps (D11).

### 4.9 Job bodies (`jobrun.py`)

`run_analyse` is queue.md 10.6 with these Python details: the quick engine runs in the worker thread
(`ctx.step('Scanning sentences for events and names…')`, no 20 ms sleep); after the analysis is stored, under the queue
lock in one block (no lock release between the scan and the inserts): `phase = 'align'`, `cp = None`,
`pname = info.pname or pname`, persist now, then the auto-compare rules (a) and (b) of queue.md 10.6 steps 7-10.

P18 note: right after the analysis is computed (before it is stored), `gaps = (ctx.cp or {}).get('gaps') or []`,
`gap_note = f"no beats came back for part {', '.join(map(str, gaps))} of the text; check the map" if gaps else ''`.
After `phase = 'align'` set `note = gap_note`. Every later note assignment in `run_analyse` (`comparing N fanfic(s)
with it next`, `analyse the original to compare it`, `it will be compared when the original is done`, `the
comparison queued for it uses the new beats`) becomes
`'; '.join(x for x in (gap_note, text) if x)`. The comparison note of 4.8 replaces the note as today.

A fanfic stored before the original (the quick engine, or conc 2+, can store a fanfic's beats while the original's
job is still analysing; whichever write lands first, the fanfic must be compared exactly once). When `origReady` is
false, the fanfic job's lock block (above) also adds the job's id to `queue.before_orig`; `JobQueue._finish` removes
it. The original's `_compare_fics` does not skip a fanfic whose only live job is such a marked analysis: it queues that
fanfic's comparison and removes the mark. After its lock block and persist, the fanfic job (`origReady` false) calls
`_orig_came_meanwhile`: it re-reads the project; if the original's analysis has landed and the mark is still set (so the
original's job has already passed this fanfic by), it removes the mark and takes the comparison through `_compare_step`
(now, or queued after a live original job). If the original is not analysed yet, nothing changes and the note stays
`analyse the original to compare it`. The marks change only under the queue lock, so the original's job and the
fanfic's job never both queue a comparison; the path without a race is unchanged (the original's job queues it).

`run_compare` is queue.md 10.7: quick engine `ctx.step('Matching beats by shared words and ideas…')`,
`quick_align(O.an, F.an)`; else `llm_align(O, F, ctx)`; then the write of 4.8.

### 4.10 Concurrency

Global: `conc` (1..3, prefs) limits running non-quick jobs together (queue.md 10.3). Quick jobs ignore it. Per engine:
every model request takes a slot of the provider's FIFO semaphore (`ANTHROPIC_CONCURRENCY` default 4,
`OLLAMA_CONCURRENCY` default 1, read live from settings); while waiting the job's `sub` is
`Waiting for {who}: {n} request(s) ahead` (2.7). `pump()` runs under the queue lock, marks a job `running` before it
looks at the next one, then starts the worker thread for it.

### 4.11 Pause, retries, checkpoints, cancellation, progress

- Pause: `paused` stops new starts only (queue.md 10.3); persisted in prefs.
- End of an attempt (fix3 `runJob` 2436-2461, queue.md 9.1, 10.5): if `run_job` RETURNED normally, the job is `done`
  (`cp = None`, `step = sub = ''`, `prog = None`), even when a cancel arrived after the result was stored. Only when it
  RAISED: cancelled (the token is cancelled, or code `cancelled`) gives `cancelled`; `retryable(code, status)` and
  `attempts <= 3` gives `waiting` with `retryAt = now_ms() + [30_000, 120_000, 300_000][attempts - 1]`,
  `error = err_msg(e, eng)`, `errCode = code`; otherwise `failed`, `error = err_msg(e, eng)`,
  `errCode = code or 'error'`. The wake thread sleeps until the earliest `max(300, retryAt - now + 50)` ms (a
  `threading.Condition` that `pump` notifies), then pumps.
- Checkpoints: `ctx.save()` puts a deep copy of `ctx.cp` into the job and writes `jobs.json` (3.4) before it returns
  (queue.md 10.4).
- Cancellation: every attempt has a `CancelToken` (2.7). `cancel` on a running job: under the queue lock, mark the job
  as being cancelled and take its token; release the lock; `token.cancel()` (sets the event, then runs the closers that
  close the Claude stream socket or the Ollama socket, or wake a semaphore wait). The LLM layer checks the token before
  each request (`ctx.check_cancel()`), and providers re-check it right after they register their closer (2.7), so a
  cancel that arrives before a closer exists is not lost. A project write in progress is never interrupted; work that
  does not check the token runs to its end (queue.md 10.5). `cancel` on a queued or waiting job: `cancelled`,
  `finished = now`. `cancel_where` and shutdown use the same collect-then-cancel order.
- Progress: each `JobCtx` progress method updates the record under the queue lock and asks the hub to coalesce a
  `progress` event for that job (key `progress:<id>`, at most one per 250 ms per job, built by `make()` from the record
  at send time, under the queue lock, with the next `seq`).
- Commands (queue.md 10.8) with two tightenings: `retry` applies only to `failed` and `cancelled` jobs, `remove` only to
  finished jobs (others answer `{applied: false}`). `now` applies to `waiting`. `up`/`down` exactly as queue.md 10.8
  (build the live list before swapping). Unknown job id: 404 `not_found` `No such job.`
- `cancel_where(pid, sid=None)` cancels every live job with that pid (and sid); it is called by `delete_project`,
  `remove_fanfic` and an `undo` that removes an added story (5.5 step 2), not exposed as a route.

### 4.12 Shutdown and startup recovery

Startup (`JobQueue.start`): load `jobs.json` (3.4) and prefs; every `running` job becomes `queued` with `step = ''`,
`sub = ''`, `attempts = max(0, attempts - 1)` (`cp`, `phase`, `started` kept); persist; `ready = True`; start the wake
thread; `pump()`. `waiting` jobs keep their stored `retryAt` (wall-clock ms).

Shutdown (SIGINT/SIGTERM, D16; `App.stop` on the main thread, 2.11): under the queue lock set `stopping = True` (no
new starts); every running job becomes `queued` in memory with `step = ''`, `sub = ''`, `attempts = max(0, attempts -
1)`, `finished = None`, and its token is collected; take the `jobs.json` snapshot; release the lock; write it; then
`token.cancel()` for each collected token. A worker that ends while `stopping`:

- returned normally (its result was stored before the cancel reached it): it records `done` as usual (`cp = None`,
  `finished = now`), persists, and sends `jobEnded` (to whatever streams are still open). This avoids re-running a
  comparison after the restart (an extra model call);
- raised (cancelled or any error): it changes no status (the record stays `queued`) and sends no `jobEnded`; it may
  still store a checkpoint or `phase` (it persists the in-memory record, whose status is already `queued`).

The program waits up to 2 s in total for workers and connections, then exits 0 (`os._exit(0)` if a daemon worker is
still blocked); a second signal exits 1 at once (server.md 3.3).

### 4.13 Staleness rules

- `analyzedAt = readAt` (time before the text was read, ISO string).
- Re-analysing the original marks every existing comparison stale (`al.stale = true`); re-analysing a fanfic removes its
  comparison (`al = null`).
- A comparison is stored stale if either text was re-analysed while it ran (4.8).
- The Sources tab warning "The text was edited after the last analysis." stays `textEdited > analyzedAt` (string
  compare, page). An analysis whose text was changed under it without a later `textEdited` (an undo) sets one (4.8).
- Undo follows the same rules for what it puts back (5.5 step 6): a comparison restored after the original was
  analysed again is stale; a text restored after its story was analysed again from another text counts as edited
  after that analysis.
- `lastFailed(pid, sid, since=story.analyzedAt)` keeps queue.md 10.10 and runs in the page over the job list (8.6).

### 4.14 Events the queue sends

| Event | When |
|---|---|
| `jobs` | after any structural change (enqueue, start, end, status, order, command, pause, conc, clear, recovery), coalesced 100 ms (key `jobs`) |
| `progress` | after progress changes of one job, coalesced 250 ms per job |
| `jobEnded` | when a job ends `done` or `failed` (not `cancelled`, not `waiting`, not during shutdown) |
| `project` | by the store, for every job write (with `job` and `jobKind`) |
| `projects` | by the store's `notify` (wired by `App`, 2.9) after every write, coalesced 200 ms (key `projects`) |
| `config` | when `remember` changes prefs (through `Engines`) |

---------------------------------------------------------------------------------------------------------------------

## 5. The HTTP API

### 5.1 Common rules

Server: `ThreadingHTTPServer` subclass, `protocol_version = 'HTTP/1.1'` (keep-alive; chunked streams),
`daemon_threads = True`, `allow_reuse_address = (os.name != 'nt')`, `request_queue_size = 64`, `server_bind` without
`getfqdn` (2.11). Binding `::` or `0.0.0.0` as in server.md 3.2 (an `AF_INET6` socket with `IPV6_V6ONLY = 0` for
`::`). Startup lines, listen errors and the loopback warning are server.md 3.2 with the command names of section 10.

Request handling order (server.md 6.1, D22), for every method and path:

1. `settings.config()` (re-reads `.env` if it changed).
2. Host guard: `host_allowed(Host header)` false gives 403 `forbidden` `This server only answers requests addressed to
   localhost. To use another hostname, add it to ALLOWED_HOSTS in .env.`
3. `OPTIONS` (any path): 403 `forbidden` `Cross-origin requests are not allowed.`
4. Path: `norm_path` (server.md 6.1 step 4; no percent-decoding except `%2e` inside dot segments).
5. Paths starting `/api/`:
   a. header `x-cbm` must equal `1`, else 403 `forbidden` `Missing X-CBM header.`;
   b. an `Origin` header must equal `http://<host>` or `https://<host>` (lowercased), else 403 `forbidden`
      `Cross-origin requests are not allowed.`;
   c. `Sec-Fetch-Site`, if present, must be `same-origin` or `none`, else 403 `forbidden` `Cross-site requests are not
      allowed.`;
   d. route lookup: no route matches: 404 `not_found` `No such API route: <path>`; the method is not allowed:
      405 `method_not_allowed` `Use <methods joined " or "> for <path>.` with `Allow`.
6. `/`, `/index.html`, `/app/base.js`, `/app/net.js`, `/app/view.js`, `/app/dialogs.js`, `/app/main.js`: GET or HEAD
   serves the file from `canon_beat_mapper/web/` (read from disk on each request); other methods 405 `Use GET.` with
   `Allow: GET, HEAD`. Headers: `Content-Type` (`text/html; charset=utf-8` or `text/javascript; charset=utf-8`),
   `Content-Length`, `Cache-Control: no-cache`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`,
   `X-Frame-Options: DENY`, and on the HTML the CSP of server.md 6.6 unchanged (`script-src 'self' 'unsafe-inline'`
   already allows the five script files). A missing file: 404 `not_found` `<name> was not found in the package
   (<path>).`
7. Anything else: 404 `not_found` `Not found.`

Bodies: JSON request bodies must be objects (400 `invalid` `The request body must be a JSON object.`; unparsable
400 `invalid` `The request body is not valid JSON.`). Limits: 8 MiB, except 64 MiB for `POST /api/import`,
`POST /api/projects`, and the ops `add_fanfic` and `edit_story` (D22). The limit is known from the path before the
body is read. Both `Content-Length` and chunked request bodies are accepted.

Too large (413): a Python server that answers and closes while the client is still sending makes the client see a
connection error, not the 413 (the review reproduced it 20 times of 20 with `http.client` and a 9 MiB body:
`BrokenPipeError`, no answer; a browser shows a network error, so the page would show the "not answering" toast). So,
as Node does (server.md 6.3): when `Content-Length` is over the limit, or a chunked body passes it while being read,
the handler drains the rest with `drain_body` (read and discard in 64 KiB chunks; chunked bodies to their final
chunk) up to a cap of 1 GiB in total or 30 s; then it sends 413 `too_large` `The request body is larger than 8 MB.`
(or `64 MB`) with `Connection: close` and closes. Past the cap it closes without an answer.

Answers sent before the body was read (one rule in `send_json`/`handle()`, using `Handler.body_state`): with HTTP/1.1
keep-alive, an answer sent while the request body is still on the connection would leave those bytes to be parsed as
the next request (the review saw a POST to an unknown route followed by a GET on the same connection get a `501` HTML
page). This happens for the guard 403s, 404 unknown route, 405, 410 for a bad path pid, 400 missing client id from the
query, and any error raised before `read_body`. Rule: if a request has a body (`Content-Length > 0` or chunked) and
`body_state == 'unread'` when the answer is sent, the handler first drains it (`drain_body`, same caps; past a cap:
close without answer), then sends the answer with `Connection: close` and sets `close_connection = True`. Answers sent
after `read_body` keep the connection open.

Responses: JSON via `js_json` (compact), `Content-Type: application/json; charset=utf-8`, `Cache-Control: no-store`,
`X-Content-Type-Options: nosniff`, `Content-Length`; every JSON body and NDJSON line passes through `redact`.

Error envelope (D4): HTTP status plus `{"error": {"code": "...", "message": "..."}}`. Codes used by the routes:

| Code | Status | Meaning |
|---|---|---|
| `invalid` | 400 | malformed request or argument (replaces server.mjs `bad_request` for HTTP validation errors) |
| `title_required` | 400 | `Give it a title.` (story dialog focuses the title) |
| `text_required` | 400 | `Paste or load the text to analyse.` (story dialog focuses the text) |
| `bad_engine` | 400 | unknown or unavailable engine |
| `forbidden` | 403 | guards |
| `not_found` | 404 | unknown route, unknown job |
| `method_not_allowed` | 405 | |
| `stale` | 409 | beat dialog out of date (5.5) |
| `not_analysed` | 409 | export needs an analysed original |
| `notext`, `noorig`, `nofic` | 409 | enqueue refusals (4.6) |
| `gone` | 410 | project or story deleted or missing |
| `too_large` | 413 | body over its limit |
| `internal` | 500 | unexpected exception: `Internal error: <message>` (logged with traceback) |
| `write_failed` | 500 | a data file or `.env` could not be written (`save_err` text) |
| `read_failed` | 500 | a project file could not be read (3.2) |

Engine/provider codes (`no_key`, `auth`, `unreachable`, `model_not_found`, `context_full`, `truncated`, `refused`,
`rate_limited`, `overloaded`, `timeout`, `api_error`, `bad_request`, `invalid_json`, `empty`, `empty_completion`,
`cancelled`, `save_failed`) appear in job records (`errCode`) and in `/api/llm` lines, never as route errors.

Client id: every mutating route takes `client` (in the JSON body, or the `client` query parameter for `DELETE`,
`POST /api/import` and `GET` routes). It must match `CLIENT_ID`; where it is required and missing or malformed: 400
`invalid` `Missing client id.` Each request with a client id counts as activity for that client (`hub.touch`).

Path parameters: `pid` must be `example` or match `SAFE_ID`, else 410 `gone` `That project was deleted.`; `sid`, job
`id` must match `SAFE_ID`, else 410 `gone` (story) or 404 `not_found` (job).

### 5.2 Route table

| # | Method and path | Body / query | Answer 200 | Errors | Events sent |
|---|---|---|---|---|---|
| 1 | `GET /api/events?client=` | | NDJSON stream (section 6) | 400 invalid | `hello` and snapshots to this stream |
| 2 | `GET /api/config[?probe=1]` | | config payload (5.6) | | `config` if a probe changed |
| 3 | `GET /api/models?engine=api\|ollama` (also `provider=anthropic\|ollama`) | | `{models}` or `{models: [], error}` | 400 invalid `"engine" must be "api" or "ollama".` | |
| 4 | `POST /api/test` | `{engine}` (or `{provider}`) | `{ok, message, models}` (server.md 6.8.3) | 400 invalid, 413 | `config` if the probe changed |
| 5 | `POST /api/settings` | server.md 6.8.4 | config payload | 400 invalid (same messages), 413, 500 write_failed | `config` |
| 6 | `POST /api/prefs` | `{client, engine?, model?, models?}` | `{defaults, prefs}` | 400 invalid (client, body), bad_engine, 413, 500 write_failed | `config` |
| 7 | `POST /api/llm` | server.md 7.1 | NDJSON lines (server.md 7.3) | 400 invalid, 413 | |
| 8 | `GET /api/projects` | | `{projects: [{id, name, updated, nf}]}` | | |
| 9 | `POST /api/projects` | `{client, name, title, author, text, analyse?}` | op answer (5.3) + `job?`/`jobError?` | 400 invalid, title_required, text_required, 413, 500 write_failed | `project`, `projects`, `jobs` |
| 10 | `GET /api/projects/{pid}?client=[&open=1]` | | `{pid, rev, project, undo}` | 400 invalid (client), 410 gone, 500 read_failed | |
| 11 | `DELETE /api/projects/{pid}?client=` | | `{pid, deleted: true, cancelled: n}` | 400 invalid (client; example), 410 gone, 500 write_failed | `project` (deleted), `projects`, `jobs` |
| 12 | `GET /api/projects/{pid}/stories/{sid}/text` | | `{pid, sid, rev, text}` | 410 gone, 500 read_failed | |
| 13 | `POST /api/projects/{pid}/ops/{name}` | `{client, ...args}` | op answer (5.3) | 400 invalid (client, body, unknown op `Unknown operation.`), 413, per op (5.4), 410 gone, 500 read_failed, 500 write_failed | `project`, `projects`; per op `jobs` |
| 14 | `GET /api/projects/{pid}/export/{kind}?zoom=&fic=&date=` | | file bytes | 400 invalid, 409 not_analysed, 410 gone, 500 read_failed | |
| 15 | `POST /api/import?client=` | the project file text (64 MiB) | op answer (5.3) with `result: {name, reId, fixed}` | 400 invalid, 413, 500 write_failed | `project`, `projects` |
| 16 | `GET /api/fanfics?exclude=` | | `{fanfics: [{pid, pname, sid, title, author, analysed}]}` | | |
| 17 | `GET /api/jobs` | | `{now, seq, paused, conc, jobs}` | | |
| 18 | `POST /api/jobs` | `{client, kind, pid, sid, eng?, model?, deep?, remember?}` | `{pid, job, dup, ahead, project?}` | 4.6, 413, 500 read_failed, 500 write_failed (materialization) | `jobs`, maybe `project`, `projects`, `config` |
| 19 | `POST /api/jobs/bulk` | `{client, pid, which, eng?, model?}` | `{pid, n, eng, model, ids, project?}` | 4.7, 413, 500 read_failed, 500 write_failed (materialization) | `jobs`, maybe `project`, `projects` |
| 20 | `POST /api/jobs/clear` | `{client}` | `{removed: n}` | 400 invalid (client, body), 413 | `jobs` |
| 21 | `POST /api/jobs/{id}/{cmd}` | `{client}`; cmd in `cancel, retry, now, remove, up, down` | `{applied: bool}` | 400 invalid (client, body, cmd `Unknown job command.`), 404 not_found, 413 | `jobs` |
| 22 | `POST /api/queue` | `{client, paused?, conc?}` | `{now, seq, paused, conc, jobs}` | 400 invalid (client, body, types), 413, 500 write_failed (prefs) | `jobs` |

Every route can also answer 403 `forbidden` (guards), 404/405 (5.1 step 5d) and 500 `internal`. `413` is listed
where the route reads a body.

Notes per route:

- (2) The payload is also sent as the `config` event. `probe=1` starts fresh probes of both providers and waits for
  them (server.md 6.8.1).
- (6) `engine`, when given, must be in `ENGINES` and becomes `prefs.engine`; `model` (with `engine`) is stored for that
  engine when it is a server engine; `models` is an object whose `api`/`ollama` string values are stored. One
  `Prefs.update`. Used by the one-time preference migration (8.7); remembering otherwise travels with enqueue.
- (7) Diagnostic route kept from server.mjs so the provider layer can be tested on its own (server.md 7). The page
  never calls it. The NDJSON stream detects a closed client with a watcher thread that polls the socket for EOF every
  250 ms and sets the sink's cancel event (server.md test 17).
- (10) `pid == 'example'` answers the example view (`rev` 0, `sample: true`), whatever the example map says.
  `open=1` (sent by the page's `openProject`, by nothing else) first drops every undo stack of this client
  (`undo.drop_client(client)`), then answers with `undo.available: false`. This keeps fix3's rule that opening or
  switching projects clears the undo history (fix3 `openProject` 3093 r2, also `importProject`, new project,
  `projectGone`). Creating a project (route 9) and importing (route 15) do the same for the client before they answer.
  Resync fetches (8.4) do not send `open=1` and keep the history.
- (12) For `example`, the text comes from `make_sample()`.
- (14) `kind` in `svg, html, md, csv, json, report, reportzip` (else 400 invalid `Unknown export kind.`); `zoom` a
  number (else 1), clamped to [0.5, 12]; `fic` a fanfic id in `ficIds` (else the first fanfic that exists); `date` at
  most 100 UTF-16 units (else cut), default `local_date_text()`. `report` and `reportzip` (the comparison report, 9.5)
  ignore `zoom` and `fic`. The example can be exported without materializing. Answer headers: `Content-Type` =
  `MIME[kind] + '; charset=utf-8'` (9.1; `reportzip` is `application/zip` alone), `Content-Disposition: attachment;
  filename="<file_name>"` (always ASCII), `Content-Length`, `Cache-Control: no-store`, `nosniff`; for `svg` also
  `X-CBM-Width` and `X-CBM-Height` (`js_num(W)`, `js_num(H)` of `export_svg`, the same text as the root's `width` and
  `height` attributes), which the page needs for `svgToPng` (9.1). Section 9.
- (15) The body is the file's bytes decoded as UTF-8 (`errors='surrogatepass'` not needed: invalid UTF-8 gives 400
  invalid `That file is not a project file.`). Rules: `check_project_file`, `normalize_import`, the id rules of 3.8; a
  re-id appends ` (imported)` to the name; names are cut to 90 UTF-16 units (the base name is cut first so the suffix
  stays); a non-string or blank name becomes `Untitled project`; `updated = now`, `rev = 1`; `created` kept (or now if
  missing). `result.reId` tells whether the id changed; `result.fixed` is the normalise count. The page migration
  (8.7) uses the same route.
- (16) Every stored project except `exclude`, in list order, each project's stories in insertion order with role
  `fanfic`: `{pid, pname: name, sid, title, author, analysed: bool(an)}`. When `exclude != 'example'`, the example's
  three fanfics follow with `pid: 'example'`, `pname: 'Example project'`, `analysed: true` (index.html 1083).
- (21) `cancel` on a live job, `retry` on failed/cancelled, `now` on waiting, `remove` on finished, `up`/`down` on
  queued/waiting; otherwise `applied: false`.
- (22) `paused` must be a bool; `conc` a number, clamped to 1..3 after `int()`; both persisted in prefs.

### 5.3 The op answer

Ops (route 13), new project (9) and import (15) answer with one shape, also used by `GET` project (10):

```
{ "pid": "<pid the op was applied to; differs from the request path pid after a materialization>",
  "rev": <int>,
  "project": <ProjectView, section 7; present when the project changed or was created>,
  "result": { ...op specific... },
  "undo": { "available": <bool for (client, pid)> },
  "job": { pid, job, dup, ahead }      // only when the op queued a job (create/add/edit with analyse, copy_fanfic)
  "jobError": { code, message }        // only when that enqueue was refused; the op itself succeeded
}
```

### 5.4 Edit operations

Common rules for every op (D1, dialogs.md 5):

1. Validate `client` and the op's arguments (400 `invalid` with the message given per op; a wrong type of a known
   argument says `"<name>" must be <type>.`).
2. Resolve the project (5.4.1). The op runs under the project lock on the current stored project, through
   `store.update` (2.9) or, after a materialization, on the fresh example in memory followed by `store.create`.
3. Text normalisation: single-line fields (`name`, `title`, `author`, beat `title`, match `rel`, match `note`: fix3's
   `#dbNote` is an `<input>`) lose every CR and LF (browsers strip them from `<input>` values) and are `js_trim`med;
   multi-line fields (`text`, beat `summary`) turn CRLF and lone CR into LF (`text` is not trimmed; `summary` is
   trimmed).
4. If the op changed nothing, nothing is written: the answer has the current `rev`, no `project`, and no undo step.
5. Otherwise `updated = now_iso()`, `rev + 1`, atomic write, `project` event with `changed` and `by: client`, a
   `projects` event (coalesced), and an undo step for (client, pid) unless the op is `toggle_lane` or `undo` (5.5).
6. Follow-up actions run after the project lock is released: job cancellation (remove_fanfic), enqueue
   (add_fanfic/edit_story with `analyse`, copy_fanfic).

#### 5.4.1 Example and materialization (D2)

`Ops.resolve(pid, client)` (2.9): if `pid != 'example'`, use it (missing: 410 gone `That project was deleted.`). If
`pid == 'example'`, the whole request runs under `ops.client_lock(client)`: if the example map has an entry for
`client` and that project still exists, use the mapped pid; else `Ops.materialize(client, prepare)` with `prepare` =
apply the op to `p` in memory (an op error leaves nothing stored): `p = make_sample()`, `p.id = store.new_pid()`,
`p.created = now_iso()`, `prepare(p)`, then `store.create(p, by=client)` (rev 1, `updated` now), map `client -> p.id`,
and record the op's undo step (diff against the fresh example) under `(client, p.id)`. The answer's `pid` is the new id
and it always includes `project`. Every op materializes, including `toggle_lane` (as today). `undo` on `example`
answers `{outcome: 'empty'}` without materializing. Enqueue and bulk on `example` use
`Ops.resolve_or_materialize` (4.6 step 2), under the same client lock, so an op followed by an enqueue from one client
makes one project. The map entry is removed when its project is deleted or when the client expires (6.4).

#### 5.4.2 The ops

| Op | Arguments | Rules (port of) | `result` | Errors | Undo step |
|---|---|---|---|---|---|
| `rename` | `name` | `#pname` change handler, index.html 3318: normalised name; blank or equal to the current name: no change. Longer than 90 UTF-16 units: 400 invalid `The project name can be at most 90 characters.` | `{name}` | invalid | yes |
| `toggle_lane` | `sid` | lane chip handler (3240 area): `sid` must be in `ficIds` (else 410 gone `That text is no longer in this project.`); remove it from `hidden` if present, else append it | `{sid, hidden: bool}` | gone | no (D11) |
| `add_fanfic` | `title, author, text, analyse?` | `submitStory` addfic (dialogs.md 5.2): title blank: `title_required`; `analyse` and text blank: `text_required`; new story `{id, role: 'fanfic', title, author, text, engine: None, analyzedAt: None, an: None, al: None}` (this key order), `ficIds.append(sid)`. Then, if `analyse`: enqueue `analyse` (4.6 with the `analyse` object's `eng, model, deep, remember`) | `{sid}` | title_required, text_required | yes |
| `edit_story` | `sid, title?, author?, text?, analyse?` | `submitStory` edit (dialogs.md 5.3): only the fields sent are set; story missing: 410 gone `That text is no longer in this project.`; `title` sent and blank: `title_required`; `analyse` and the resulting text blank: `text_required`; `textEdited = now_iso()` only when `text` was sent and differs from the stored text; `an`, `al`, `analyzedAt` kept. Then optional enqueue | `{sid, textChanged: bool}` | gone, title_required, text_required | yes |
| `copy_fanfic` | `fromPid, fromSid` | `copyFromOther` (dialogs.md 5.4, index.html 2859-2871): source = `make_sample()` story when `fromPid == 'example'`, else the stored project's story (read without its lock); missing or not a fanfic: 410 gone `Could not load that fanfic.`; `copy = deepcopy(src)` with `id = new sid`, `role = 'fanfic'`, `al = None` (keys keep the source order); add to stories and `ficIds`. Then, if `copy.an` and the target's original has `an`: enqueue `compare` with `eng = 'quick' if copy.engine == 'quick' else default engine`, default model, not deep, not quiet | `{sid, title}` | gone | yes |
| `remove_fanfic` | `sid` | `removefic` handler (3262 area): story missing or not in `ficIds`: 410 gone; remove from `ficIds`, delete the story (`hidden` keeps the id, as today). Then `queue.cancel_where(pid, sid)` | `{sid, cancelled: n}` | gone | yes |
| `save_beat` | `sid, eid, base, title, summary, weight, fn, pos, match?` | `saveBeat` (index.html 2911-2930) with the staleness rules of 5.5 | `{eid, matchSkipped: bool}` | invalid, title_required, stale, gone | yes |
| `delete_beat` | `sid, eid, base` | `deleteBeat` (2931-2939) with 5.5 | `{eid}` | stale, gone | yes |
| `undo` | none | 5.5 | `{outcome: 'all'\|'part'\|'none'\|'empty'}` | | no |

`save_beat` arguments: `eid` a string or `null` (new beat); `base = {anFp, origAnFp, alFp}` (strings, `''` allowed);
`title` (blank after normalising: `title_required`, no toast on the page); `summary` string; `weight` in
`major/minor/detail`; `fn` a non-blank string of at most 80 UTF-16 units; `pos` an integer (or integral float) 0..100,
stored as a JSON integer; `match` `{o: string|null, rel, note}` with `rel` in `same/altered/inverted`, required when
`base.alFp != ''`. Violations: 400 invalid `Invalid beat.`

`save_beat` effect, after the checks of 5.5, in this order (fix3 2911-2930, dialogs.md 5.6):

```python
s = p['stories'][sid]; events = s['an']['events']
e = next((x for x in events if x['id'] == eid), None) if eid else None
if e is None:
    eid = new_beat_id(events); e = {'id': eid, 'chars': [], 'drivers': [], 'outcome': ''}; events.append(e)
e['title'] = title; e['summary'] = summary; e['weight'] = weight; e['fn'] = fn; e['pos'] = pos
events.sort(key=lambda x: x['pos'])                     # stable; ids never renumbered
match_ok = s['role'] == 'fanfic' and s.get('al') and not s['al'].get('stale') \
           and base['alFp'] != '' and al_fp(s) == base['alFp']
if match_ok:
    o = match['o'] or None; prev = s['al']['beats'].get(eid) or {}
    if o:
        entry = {'o': o, 'rel': match['rel']}
        if prev.get('o') != o: entry['sim'] = .6
        elif 'sim' in prev: entry['sim'] = prev['sim']      # same match kept: keep its sim (no key if it had none)
        entry['note'] = match['note']
    else:
        entry = {'o': None, 'rel': 'new', 'sim': 0, 'note': match['note']}
    s['al']['beats'][eid] = entry; fix_omitted(p, s)
match_skipped = base['alFp'] != '' and not match_ok
if s['role'] == 'original':
    for fid in p['ficIds']:
        f = p['stories'].get(fid)
        if f and f.get('al') and not f['al'].get('stale'): fix_omitted(p, f)
```

Key order of a match entry: `o, rel, sim, note`.
`fix_omitted(p, f)` is dialogs.md 5.8 verbatim. `delete_beat` effect is dialogs.md 5.7 verbatim (fix3 2931-2939).
The page, after a successful `save_beat`, selects `{t: role == 'original' ? 'c' : 'f', fid: sid, id: result.eid}`,
renders and calls `revealSel()`; when `result.matchSkipped` it toasts `A new comparison came in while the dialog was
open, so the beat's match was not changed. Open it again to change it.` After `delete_beat`: `ui.sel = null`, toast
`Beat deleted. Undo is above the map.`

`POST /api/projects` (create_project, dialogs.md 5.1): `title_required`, then `text_required` when `analyse`; name =
normalised `name`, or if blank `f'{title}: fanfic comparison'` cut to 90 UTF-16 units (`js_trim_end` after the cut);
a given name over 90 units: 400 invalid `The project name can be at most 90 characters.` New project
`{id, name, created: now, updated: now, originalId: sid, ficIds: [], hidden: [], stories: {sid: {id, role:
'original', title, author, text, engine: None, analyzedAt: None, an: None, al: None}}}`, stored with `rev` 1, no undo
step. Then the optional enqueue. Answer: 5.3 with `result: {sid}`.

`DELETE /api/projects/{pid}`: `example`: 400 invalid `The example cannot be deleted.`; else
`queue.cancel_where(pid)`, then `store.delete(pid)` under the project lock (410 gone if missing), drop the undo stacks
of `pid`, drop example-map entries that point to it; events `project {pid, deleted: true, by}`, `projects`, `jobs`.
Job writes that arrive later fail with `gone` and never re-create the file (D17).

### 5.5 Undo and beat staleness

Undo steps (D11, section 13 E4 and E13). `step_from_diff(diff)` makes these entries from one write's `Diff`:

| Entry | Made when | Fields |
|---|---|---|
| `{kind: 'field', key, before, after}` | a key of `PFIELDS` changed | `name`, `created`, `originalId`, `hidden` |
| `{kind: 'story', sid, before, after}` | a story was added (`before` null) or removed (`after` null) | the whole record, text included; a removal also keeps `index` (its place in the story order) and `origFp` |
| `{kind: 'sfield', sid, key, before, after}` | a key of `SFIELDS` of a story present before and after changed | the field value (`text` only when the op changed it); an `al` entry also keeps `origFp`, a `text` entry `at` and `edited`; `textEdited` has no entry of its own when the text changed with it |
| `{kind: 'ficIds', removed: [{id, index}], added: [id]}` | `ficIds` changed | ids removed with their old index; ids added |

`origFp` is `an_fp` of the project's original after the write (the analysis version the story's comparison was made
against); `at` is the story's `analyzedAt` after the write; `edited` is `[textEdited before, textEdited after]` (the
second is the edit's time). They serve step 6 below. `textEdited` only dates the text, so it follows the text's entry
(step 6) instead of being restored by the equality rule.

What jobs wrote (`JobWrites`, `store.job_writes`): jobrun records, under the project lock as it stores a result, the
`an` of each analysis with a fingerprint of the text the job read (keyed by story, `analyzedAt` and engine) and the
`al` of each comparison (fingerprinted without `stale` and `omitted`, which the original's analysis, undo and
`fix_omitted` change). In memory, at most 20000 entries (the oldest go), gone at restart like the stacks. It tells a
job's result from a hand edit (step 2) and an analysis of the text put back from one of another text (step 6).

Stack per `(client, pid)`, at most 20 steps (oldest dropped); dropped for a client when it expires (6.4) and when that
client opens a project, creates one or imports one (route 10 `open=1`, routes 9 and 15: fix3 clears its single undo
stack on every open or switch, so undo after switching away and back never reaches an edit made before the switch);
dropped for a project when it is deleted, and at restart. Materialization is never undone: steps live under the new
pid.

`apply_undo(p, step, store.job_writes)` (op `undo`, under the project lock): pop the newest step of `(client, pid)`;
none: answer `{outcome: 'empty'}`, no write. Then:

1. Field entries: if `p[key] == after` (deep equality), set `p[key] = deepcopy(before)` and count it applied; else
   count it skipped.
2. Story entries: `cur = p['stories'].get(sid)`. A removed story (`after` null) is put back when `cur` is `None`: at
   its old position in the story order, or last when the project now has fewer stories, as fix3's whole-project
   snapshot did (applied; else skipped). An added story (`before` null) is deleted when it exists and only jobs
   changed it since: every field still equals `after` except `engine`, `model`, `analyzedAt` (`JOB_ONLY`: only
   analyses write them), `textEdited` (it dates the text, and the text itself is compared; an undo's or an analysis's
   marker of step 6 must not keep it), and `an` and `al` where `job_writes.made` says they are what a job stored
   (applied; else skipped, so a title, author, text or role changed since keeps it, and so does a beat or match
   edited by hand in any tab, as D11 keeps other tabs' changes; a beat edit that was undone again does not). An add
   or copy is thus undone in one step even after its analysis or comparison landed, and after the user's own later
   edits of it were undone, which job results being no undo steps (D11) would otherwise prevent; fix3 needs one step
   per job result there. After the write, `ops` cancels the live jobs of
   every story the undo deleted (`queue.cancel_where(pid, sid)` after the lock, as `remove_fanfic`), so no job writes
   into it (a running one that reaches its write fails `gone`, 4.8) and none waits for it.
3. Story-field entries: when the story exists and `story[key] == after`, set `story[key] = deepcopy(before)`
   (applied); else skipped.
4. `ficIds` (follows story existence after steps 2-3): remove ids in `added` whose story no longer exists; re-insert
   each id in `removed` whose story exists and that is not in `ficIds`, at `min(index, len(ficIds))`, in the order of
   `removed`; keep every other id, including ids other tabs added. Finally drop any id with no story. Not counted.
5. Outcome over the counted entries: all applied `all` (toast `Undone.`), some `part` (`Undone in part: some of it was
   changed since, in another tab or by an analysis or comparison.`), none `none` (`Nothing was undone: it was all
   changed since, in another tab or by an analysis or comparison.`). With `none` nothing is written. The step is
   consumed in every case. If the write fails, the step is pushed back and the error returned.
6. Data put back is not shown as current once a newer analysis superseded it (the rules of 4.8 and 4.13, applied as
   each entry of steps 2-3 is applied): when a removed story or an `al` comes back with a non-null `al` and
   `an_fp(original)` now differs from the entry's `origFp`, its `al['stale'] = True` (the page shows "Compare again"
   and the scores leave it out, as for any stale comparison); when a `text` comes back, `textEdited` gets the value
   it had before the edit (`edited[0]`) unless the story was analysed again since (its `analyzedAt` differs from the
   entry's `at`) from another text than the one put back: then `textEdited = edited_after(analyzedAt)` (now, at least
   1 ms after `analyzedAt`), so the page's "The text was edited after the last analysis." shows. Which text the
   analysis was made from comes from `job_writes.text_of`; when that is unknown, an analysis whose `analyzedAt` is not
   before the edit's time (`edited[1]`) read the edited text or a later one, and one before it read the text put back.
   An analysis still running at undo time stores its result later; it sets `textEdited` the same way when the text it
   read is no longer the story's text (4.8).

Beat staleness (D12, fix3 `beatDlgStale` 2903-2910, P9, P10). When the beat dialog opens, the page keeps
`base = {anFp: story.anFp, origAnFp: original ? original.anFp : '', alFp: matchBoxShown ? story.alFp : ''}`
(`matchBoxShown` = fanfic, `al` present and not stale, original analysed: the fix3 `isFic` test). `save_beat` and
`delete_beat` check, under the lock, after resolving the example (the fingerprints are content-based, so they still
match after a materialization):

1. the story exists and has `an`;
2. `an_fp(story) == base.anFp`;
3. if `base.alFp != ''`: `an_fp(original) == base.origAnFp`;
4. if `eid`: an event with that id exists;
5. `save_beat` only: if `match.o`: the original has an event with that id.

Rules 1-4 apply to `save_beat` and `delete_beat` alike (fix3 `beatDlgStale` runs before both; `delete_beat` always
has an `eid`, so rule 4 always applies to it and refuses when the beat is already gone); rule 5 only to `save_beat`,
because a delete sends no match. `test_ops.py` has a case for each rule and each op: `delete_beat` after another
client deleted the same beat (rule 4: `stale`), after the story was analysed again (rule 2), and, for a fanfic beat
whose dialog showed the match box, after the original was analysed again (rule 3).

Any failure: 409 `stale` `That text was analysed again, or this beat or its match was removed, while the dialog was
open, so the beat was not changed. Open it again.` The page closes the dialog, renders, and shows it as an error toast.
A changed `al` alone is not a refusal: the beat is saved and its match is skipped (`matchSkipped`, 5.4.2), as fix3
does. A deleted project: 410 gone (the page shows `This project was deleted in another tab.` through the event).

### 5.6 Config payload (`GET /api/config`, `config` event)

server.md 12.2 (keys in that order) plus:

```
{ "app": "canon-beat-mapper", "version": 1, "serverVersion": "2.0.0",
  "envFile": {path, exists, writable},
  "anthropic": {keySet, keyHint, model, effort, baseUrlCustom, ready, error, checkedAt, sdk: bool},
  "ollama": {host, model, numCtx, keySet, concurrency, ready, error, models, version, checkedAt},
  "overridden": [...],
  "engines": {"api": {"ok": bool, "why"?: str}, "ollama": {...}, "quick": {"ok": true}},
  "defaults": {"eng": "api|ollama|quick", "model": "<default model of that engine, '' = server default>"},
  "prefs": {"engine": "", "models": {"api": "", "ollama": ""}},
  "dataDir": "<absolute path>" }
```

Never any key. `anthropic.sdk` is false when the `anthropic` package cannot be imported; then `ready: false`,
`error: 'Install the anthropic package (pip install anthropic)'`.

---------------------------------------------------------------------------------------------------------------------

## 6. The event stream

### 6.1 Transport (D5)

`GET /api/events?client=<id>` with header `x-cbm: 1` (the page reads it with `fetch` and a `ReadableStream`, so the
header guard applies). Answer 200, `Content-Type: application/x-ndjson; charset=utf-8`, `Cache-Control: no-store`,
`X-Content-Type-Options: nosniff`, `X-Accel-Buffering: no`, `Transfer-Encoding: chunked`, `TCP_NODELAY`. Each event is
one compact JSON object on one line: `{"type": "<name>", ...payload}`. A `ping` line is written when nothing was
written for 15 s (when the environment has `CBM_TEST=1`, `CBM_TEST_PING_S` may lower this for tests). The handler
thread waits on its connection queue with a 1 s timeout; between waits it checks the
socket for EOF (`select` readable and `recv(1, MSG_PEEK) == b''`); EOF or a write error ends the stream and calls
`hub.disconnect`. Between waits it also checks `conn.dead`: a second stream with the same client id marks the first
dead, and so does `publish` when the queue (1000 lines) is full; the stream thread then ends that stream within 1 s and
calls `hub.disconnect` itself. The page reconnects and resyncs.

On connect the server writes, in this order: `hello`, `config`, `projects`, `jobs`. These are the resync snapshots
(D5); after `hello` the page only has to fetch the project it shows. So that no event is lost and none overtakes a
snapshot: (1) `hub.connect` registers the Conn with `prelude = []`: from then on `publish` appends its lines to the
prelude buffer instead of the queue; (2) the handler builds the four snapshots with no hub lock held (`jobs` takes the
queue lock and gets the next `seq`); (3) under the hub lock it puts `hello`, `config`, `projects`, `jobs` on the queue,
then the buffered lines in order, and sets `prelude = None`. A buffered `jobs` or `progress` line that was built before
the snapshot has a lower `seq`, and the page ignores it (8.4); a buffered `config` or `projects` line is at least as new
as the snapshot (its `make()` ran later or reads the same state), so sending it again is harmless.

### 6.2 Events

All times: `now` is server epoch ms (D15).

| Event | Payload | Sent to | When |
|---|---|---|---|
| `hello` | `{now, clientId, serverVersion, started}` (`started` = server start ISO) | this stream | first line of every stream |
| `ping` | `{now}` | this stream | 15 s without a line |
| `config` | the config payload (5.6) | all | on connect; after `POST /api/settings`, `/api/prefs`, a `remember`, a `.env` change seen by `settings.config()`, and any probe result change (`ready`, `error`, `models`, `version`); coalesced 200 ms (key `config`) |
| `projects` | `{list: [{id, name, updated, nf}]}` | all | on connect; after every project create, write, rename, import or delete; coalesced 200 ms (key `projects`) |
| `project` | `{pid, rev, updated, changed: [sid], deleted?: true, by?: clientId, job?: jobId, jobKind?: 'analyse' \| 'compare'}` | all | after every project write (op, undo, job result, create, import, materialization: `changed` = every sid) and delete (`deleted: true`, `rev` = last rev, `changed: []`); sent while the project lock is held, so per pid the events are in `rev` order |
| `jobs` | `{now, seq, paused, conc, jobs: [JobView in (ord, id) order]}` | all | on connect; after any structural queue change, coalesced 100 ms (4.14) |
| `progress` | `{now, seq, id, status, step, sub, prog, chars, modelUsed, usage}` | all | progress of one running job, at most every 250 ms per job |
| `jobEnded` | `{job: JobView, outcome: 'done' \| 'failed'}` | all | a job ended done or failed; the page shows the toast only if the job's project is open or this page queued the job (D5) |

`by` is the client id of the request that caused the write (absent for job writes and the CLI). `job` and `jobKind`
are set for job writes; `jobKind` names what the write stores: `analyse` for an analysis, `compare` for a comparison,
also the comparison step of an analyse job (so the page clears its selection when an analysis lands, as fix3's
`jobAnalyse` does, and keeps it through the comparison that follows). `changed` lists sids whose story record was added, removed or changed (`Diff.changed_sids`).
`seq` is `JobQueue.seq` (one counter for `jobs` and `progress`, increased under the queue lock each time a payload is
built; it restarts with the server, and a new stream's `hello` tells the page to reset it).

### 6.3 Coalescing

`hub.coalesce(key, delay, make)`: under the hub lock, if no call is pending for `key`, ask the scheduler (2.11) to run
one after `delay`; return. When it runs, on the scheduler thread with no lock held: clear the pending mark (under the
hub lock), call `make()` (which builds the payload from current state, taking the queue lock if needed), and publish
the result to all streams. Several triggers inside the delay produce one event with the latest state. No
`threading.Timer` threads are created.

### 6.4 Clients and expiry

The hub keeps per client: open stream (or none), `closed_at`, `last_seen`. A client expires 10 minutes after its last
stream closed, or, if it never opened a stream, 10 minutes after its last request. A janitor job on the scheduler runs
every 60 s: under the hub lock it collects the expired ids and forgets them, then (lock released) calls the
`on_expire` callbacks: `undo.drop_client(client)` and `ops.forget_client(client)` (example map). A client with an open
stream never expires.

---------------------------------------------------------------------------------------------------------------------

## 7. The project payload (ProjectView)

`project_view(p)` is what the page holds as `P` (D3, D7). It is the stored project with the story texts replaced by
derived fields, plus `rev`, `sample`, `scores` and `verdicts`:

```
ProjectView = {
  id, name, created, updated, originalId, ficIds, hidden,           // as stored (serialize order)
  stories: { <sid>: StoryView },                                     // stored order
  rev: int,                                                          // 0 for the example
  sample: bool,                                                      // true only for the example
  scores: { <fid>: Score | null },                                   // one key per ficIds entry whose story exists
  verdicts: { <fid>: string }                                        // verdict_for(f, score); '' when none
}
StoryView = { id, role, title, author, engine, model, analyzedAt, textEdited, an, al,   // storyBody order, no text
              words: int,       // word_count(text)
              chars: int,       // u16len(text)
              hasText: bool,    // js_trim(text) != ''
              anFp: str,        // an_fp(story)
              alFp: str }       // al_fp(story)
Score = the SC entry of scoreFic (quickscore.md 4.8 step 9, same keys and order) with "div" = canon event id or null
```

`scores` and `verdicts` are computed on every view (no cache); NaN never crosses the wire (`js_json` writes `null`).
The page never computes scores (D7). Example (shortened; the example project, fanfic "Wake Before Dawn"):

```json
{
 "pid": "example", "rev": 0,
 "project": {
  "id": "example", "name": "Romeo and Juliet: three fics compared", "created": "2026-12-01T10:00:00.000Z", "updated": "2026-12-01T10:00:00.000Z",
  "originalId": "o1", "ficIds": ["fa", "fb", "fc"], "hidden": [],
  "stories": {
   "o1": {"id": "o1", "role": "original", "title": "Romeo and Juliet", "author": "William Shakespeare (summary)",
          "engine": "sample", "model": null, "analyzedAt": "2026-12-01T10:00:00.000Z", "textEdited": null,
          "an": {"summary": "…", "logline": "…", "themes": ["…"], "chars": ["…"], "events": ["…"]}, "al": null,
          "words": 1840, "chars": 10512, "hasText": true, "anFp": "a1b2c3d4e5f6a", "alFp": ""},
   "fa": {"id": "fa", "role": "fanfic", "title": "Wake Before Dawn", "…": "…",
          "al": {"beats": {"…": {"o": "e1", "rel": "same", "sim": 0.9, "note": "…"}}, "omitted": {}, "…": "…"},
          "words": 1210, "chars": 6904, "hasText": true, "anFp": "a9f8e7d6c5b4a", "alFp": "c0123456789ab"}
  },
  "rev": 0, "sample": true,
  "scores": {"fa": {"retention": 0.6716417910447762, "order": 0.9916666666666667, "drift": 20.4375,
                    "chars": 0.7227272727272727, "motives": 0.7136363636363636, "invention": 0.058823529411764705,
                    "overall": 0.7601362173091761,
                    "counts": {"same": 11, "altered": 3, "inverted": 2, "omitted": 8, "new": 1},
                    "majT": 12, "majK": 10, "kept": 16, "total": 24,
                    "status": {"e1": "same", "…": "…"}, "best": {"e1": "e1", "…": "…"},
                    "div": "e17", "divRel": "inverted", "nf": 17},
             "fb": {"…": "…"}, "fc": {"…": "…"}},
  "verdicts": {"fa": "Reads as a close retelling: …", "fb": "…", "fc": "…"}
 },
 "undo": {"available": false}
}
```

(Exact values: fixtures `core_example_serialized.json` and `core_example_scores.json`; `words`, `chars` and the
fingerprints above are illustrative. `core_example_serialized.json` is the bare project object, not a project file.) The page uses `SC = view.scores`, `VD = view.verdicts`, and looks up the
divergence event as `orig().an.events.find(e => e.id === s.div)`.

---------------------------------------------------------------------------------------------------------------------

## 8. The page

### 8.1 Files and what changes

The page keeps today's markup, CSS, display code and interaction code. The script moves out of `index.html` into five
classic scripts loaded at the end of `<body>` in this order: `/app/base.js`, `/app/net.js`, `/app/view.js`,
`/app/dialogs.js`, `/app/main.js` (no modules: top-level `function`, `const` and `let` stay shared globals, so the code
moves without renaming). `index.html` keeps the head (fonts, CSP-compatible), the markup of lines 1-456 and the CSS,
with these markup changes: the `<meta name="claude:search">` tag is removed; a hidden migration banner
`<div id="migBanner" class="mig" role="status" hidden>` with `#migText`, `#migGo` ("Import them") and `#migNo`
("Dismiss") is added under the header bar; a hidden full-page panel `<section id="startMsg" hidden>` (8.7) is added;
the static markup texts of section 10 change; the CSS gets the P21 rule (8.9). The `#jpNote` text is set by
`renderJobsUi` in JS (fix3 2721 area), so it changes in `view.js` (WP8), not in the markup.

Removed from the page (now in Python or dropped): all storage (IndexedDB, claude.ai account storage, `cbm:local`),
the three-way merge and its base, the save scheduler, the BroadcastChannel and Web Locks code, the in-page job queue
and job runner, the LLM pipeline (`engLimits` to `cleanAl`), the quick engine, scoring, `hashStr`, `rid`, `nowIso`,
`slug`, the example builders, the export builders, the claude.ai engine and downloads, hot reload, and the
`beforeunload` guard.

Rewritten: every place that changed the project (`mutate` callers) now sends an op and applies the answer; enqueue and
job commands become requests; the project list, open, delete and import use the API; the queue display reads the job
list from events; the engines dialog talks to the same endpoints with the claude.ai part removed; exports fetch files
from Python (PNG is still made in the page from the SVG).

Kept as is: the live map (`mapSVG` with `exp = false`), zoom, selection, tooltips, keyboard, the five tabs, the detail
strip, the hero and the queue panel's rendering. fix3 does not carry the fixes of P19-P22; the page port adds them
(8.9), unless fix3 lands its own variant before the freeze, in which case the port takes fix3's.

### 8.2 Page state (`base.js`)

```js
let P = null;          // ProjectView (section 7) of the open project; P.sample true for the example
let SC = {}, VD = {};  // P.scores, P.verdicts (set by applyView)
let projList = [];     // from 'projects' events and GET /api/projects
const SRV = { on: false, cfg: null, models: {}, at: 0 };   // kept from fix3 (1209), new sources:
                       //   on:     true while the event stream is connected (after 'hello'), false when it drops
                       //   cfg:    the config payload (5.6), from the 'config' event, GET /api/config and the
                       //           POST /api/settings answer
                       //   models: per engine ('api', 'ollama'): [{id, name, params?, size?}], from cfg.ollama.models on
                       //           every config, from GET /api/models answers and from POST /api/test answers
                       //   at:     Date.now() when cfg was last set
                       // In this document `CFG` is short for `SRV.cfg`; the page code uses `SRV.cfg`.
let JQ = { paused: false, conc: 1, jobs: [], now: 0, seq: -1 };   // last 'jobs' snapshot, progress merged in
let undoAvail = false; // answer.undo.available for the open project
let seenRev = 0;       // highest rev seen in 'project' events for P.id (8.4)
const ui = { ...as today, without undo; edit: {pid, sid, eid, base} | null };
let clockOffset = 0;   // server now - Date.now(), updated from hello/jobs/progress/ping (D15)
const srvNow = () => Date.now() + clockOffset;
```

There is no 60 s probe timer in the page: the server refreshes probes and pushes `config` (2.8).

### 8.3 The client request queue (D2, D9) (`net.js`)

```js
const CLIENT = [...crypto.getRandomValues(new Uint8Array(16))].map(b => b.toString(16).padStart(2, '0')).join('');
```

(`getRandomValues` works on plain `http://` hosts too; `randomUUID` does not.)

`api(method, path, body, {timeout})`: `fetch` with `x-cbm: 1`, `cache: 'no-store'`, JSON body when given; resolves
`{ok: true, data, headers}` or `{ok: false, status, code, message}`; a network failure, a timeout, or a non-JSON answer
gives `{ok: false, code: 'offline'}`. Timeouts, per request (each at least the server's own wait for that route):

| Request | Timeout |
|---|---|
| boot `GET /api/config` | 8 s |
| `GET /api/config?probe=1`, `POST /api/settings`, `POST /api/test` (the server waits for fresh probes, server.md 6.8) | 30 s |
| `GET /api/models` (15 s plus one retry on the Claude side) | 35 s |
| `add_fanfic`, `edit_story`, `POST /api/projects`, `POST /api/import` (bodies up to 64 MiB) | 120 s |
| exports | none |
| everything else | 15 s |

Engine requests (`/api/config`, `/api/settings`, `/api/test`, `/api/models`, `/api/prefs`) do not go through `send()`
and never set the global status: their failures show in the engines dialog with fix3's texts (`Not saved: …`, `✗ …`,
section 10) or leave the model list as it was. Only a failure of the boot config fetch shows `#startMsg` (8.7). So an
engine save never makes an op wait behind a 30 s probe.

`send(fn)`: the per-tab serial queue for every request that changes project or queue state: ops, create, import,
delete, enqueue, bulk, job commands and `POST /api/queue`. Each waits for the previous answer. While any is in flight
the status line shows `Saving…` (status key `saving`). `idle()` returns a promise that resolves when the queue is empty
(exports wait on it, queue.md 15 item 10).

Which project a request is for. In the port every applied view replaces `P` with a new object, so page code never
compares `P` objects (fix3's `d.p !== P`, `P !== p0`, `P !== gp` would fire on every background job update). Instead:

- Every action captures `pid0 = P.id` when the user acts, or when its dialog opens (`ui.dlg.pid`, `ui.edit.pid`,
  `ui.run.pid`), together with the story id where fix3 checks the story. The request is sent to `pidFor(pid0)`.
- `pidFor(pid)` is `pid === 'example' && exAlias ? exAlias : pid`. `exAlias` is set when an answer materialized the
  example in this tab (below) and cleared whenever the page opens a project or the example (`openProject`, new
  project, import, `projectGone`); opening the example sends `open=1`, which also drops this client's example-map entry
  on the server (5.2 note 10), so editing a freshly opened example makes a new project, as in fix3.
- "Still on the same project" is `pidFor(pid0) === pidFor(P.id)`. Where fix3 refuses because the project or story
  changed while a dialog was open, the port makes the same test with pids and keeps fix3's toast:

| fix3 function | fix3 test | Port test (before the request is sent) | Toast when it fails (unchanged) |
|---|---|---|---|
| `submitStory` (edit, addfic) | `d.p !== P \|\| (edit && !P.stories[d.sid])` | `pidFor(d.pid) !== pidFor(P.id) \|\| (edit && !P.stories[d.sid])` | `That project or text was closed or removed while the dialog was open, so nothing was saved.` |
| `copyFromOther` | `P !== p0` | `pidFor(ui.dlg.pid) !== pidFor(P.id)` | `That project was closed while the dialog was open, so nothing was added.` |
| `deleteProject` (P5 fix) | `!ok \|\| P !== gp` after the confirm, `P !== gp` after the delete | `pidFor(pid0) !== pidFor(P.id)` at the same two points | none (returns; after the delete: `renderProjSel()` only) |
| `enqueue` | `p0 = P` (the job is for the project that was open) | the request carries `pidFor(pid0)`; no refusal | none |
| `queueall` / `realignall` | `P === p0` inside the loop | one bulk request with `pidFor(pid0)`; no loop, no test | none |
| beat dialog | `P.id === d.pid` in `beatDlgStale` | `pidFor(ui.edit.pid) !== pidFor(P.id)` closes the dialog and shows the stale toast; otherwise the server's `stale` decides (5.5) | `That text was analysed again, or this beat or its match was removed, while the dialog was open, so the beat was not changed. Open it again.` |
| run dialog | (none) | the request carries `pidFor(ui.run.pid)` | none |

`op(name, args, {busy, pid = P.id})` = `send(() => api('POST', '/api/projects/' + pidFor(pid) + '/ops/' + name,
{client: CLIENT, ...args}))`; the default `pid` is evaluated when `op` is called, not when the closure runs. `busy`
is a list of elements disabled until the answer arrives (D9). On success: `applyAnswer(r, pid)`, then the caller's
follow-up (selection, toasts, job toasts from `r.job`/`r.jobError`), done only if `r.pid === pidFor(P.id)` for
follow-ups that touch the view (selection, `ui.fic`); toasts always.

`applyAnswer(r, reqPid)` (op, create and import answers, in `send` order):

1. Materialization: `reqPid === 'example'` and `r.pid !== 'example'`: `exAlias = r.pid`. If the example is still what
   the tab shows (`P.sample`), install `r.project` (`P`, `SC`, `VD`, `seenRev = r.rev`), `lsSet('cbm:last', r.pid)`,
   `renderProjSel()` (D2 guard a). If the user opened something else meanwhile, the tab does not switch.
2. Otherwise, if `r.pid !== pidFor(P.id)` (the user switched away): ignore `project` and `undo`.
3. Same project: if `r.project` and `r.rev > P.rev`, install it and render. If `r.rev <= P.rev`, keep `P` (an equal
   `rev` is the same stored content; a lower one is older than what the tab shows). If `r.rev > P.rev` and the answer
   has no `project` (this op changed nothing, but the stored project is newer than the view), call `fetchOpen()` (8.4).
4. `undoAvail = r.undo.available` (op answers come in `send` order and each reflects this client's stack after it).

Error answers of `send` requests, by code:

| Code | Page reaction |
|---|---|
| `offline` | error toast `Canon Beat Mapper is not answering, so that change was not saved.`, status `offline` (D10); no retry, no outbox |
| `title_required`, `text_required` | focus `#dsStoryTitle` / `#dsText`, error toast with the message (`Give it a title.` / `Paste or load the text to analyse.`) |
| `stale` | close the beat dialog, `render()`, error toast with the message |
| `gone` | enqueue and bulk: silent. Ops, delete: error toast with the message; the `project` event (`deleted`) does the navigation |
| `not_found` | job commands: silent. Other: error toast with the message |
| `write_failed` | error toast with the message; status `error` (`Save failed: <message>`) |
| `invalid`, `bad_engine`, `notext`, `noorig`, `nofic`, `not_analysed`, `too_large`, `forbidden`, `method_not_allowed`, `read_failed`, `internal` | error toast with the message |

After any error answer the status goes back to `saved`/`sample` (except `offline` and `write_failed`). `DELETE`
failures other than `offline` and `gone` show fix3's `Could not delete it.`

### 8.4 The event-stream reader and resync (D5, D10, D15)

`openEvents()`: `fetch('/api/events?client=' + CLIENT, {headers: {'x-cbm': '1'}, cache: 'no-store'})`; read
`res.body.getReader()` through a streaming `TextDecoder`; split on `\n`; `JSON.parse` each non-empty line; dispatch by
`type`. A watchdog aborts the fetch when no line (pings included) arrived for 40 s. On end or error: status `offline`,
reconnect after 1 s, doubling to 10 s at most (1, 2, 4, 8, 10, 10, ...); the delay resets after a `hello`.

On `hello`: `clockOffset = now - Date.now()`; `SRV.on = true`; `JQ.seq = -1`; status back to `saved`/`sample`, or
`Saving…` while a request of this page is under way (`sendN > 0`; `send()` puts the resting status back once the last
one is answered, and a request that itself fails offline still sets `offline`); then resync: if `P` is a stored project, `GET /api/projects/{pid}?client=` and `applyView(r, {force: true})` (a 410 runs
`projectGone`). `config`, `projects` and `jobs` arrive as the next lines. When the stream ends: `SRV.on = false`.

`applyView(r, {force})` (GET answers): with `force` (explicit open, resync after `hello`, the open after
`projectGone`), install `r.project` whatever its `rev`, set `seenRev = r.rev` (as built: `installView` sets
`seenRev = max(r.rev, announced[pid])` when the pid changes, where `announced` keeps the newest rev of every pid named
by a `project` event (a deletion forgets the pid), and calls `fetchOpen()` if that is newer, so the events of a new
project that arrive before its answer are not lost), `undoAvail = r.undo.available`. Without
`force`, install only if `r.pid === pidFor(P.id)` and `r.rev > P.rev` (then also take `undoAvail`); otherwise drop it.
A dropped older view never overwrites a newer one (for example an op answer that arrived first).

`fetchOpen()`: at most one project fetch in flight. When it finishes (applied or dropped): if `seenRev > P.rev`, fetch
again. Example: an event for rev 5 starts a fetch; this tab's op answer installs rev 6; the event for rev 6 arrives
(`seenRev = 6`, no new fetch because 6 > 6 is false); the rev-5 fetch returns and is dropped; `seenRev` (6) is not
above `P.rev` (6), so the tab correctly stays on rev 6. Had another tab written rev 7 meanwhile, its event would have
set `seenRev = 7` and the check would fetch once more. A fetch can never return a `rev` below the event that caused it
for long: the event is sent after the file is written.

Handlers:

- `config`: `SRV.cfg = data`, `SRV.at = Date.now()`, `SRV.models.ollama` from `data.ollama.models` when it is a
  non-empty list (fix3's mapping, `probeServer` 1219); `updEngineUi()`; re-render the Sources tab (keeping focus) and
  the engines dialog status when open (`updEngStatus`).
- `projects`: `projList = data.list`; `renderProjSel()`.
- `project`: record `announced[data.pid] = data.rev` (or forget the pid when `data.deleted`); then if `data.pid !==
  pidFor(P.id)` ignore (the list arrives separately). If `data.deleted`: unless `data.by ===
  CLIENT`, run `projectGone()` (toast `This project was deleted in another tab.`, close project dialogs, open the
  first remaining project or the example). Else: `seenRev = max(seenRev, data.rev)`; record the event's effects in
  `pendingSel`: `clear = true` when `data.jobKind === 'analyse'` (fix3 `jobAnalyse` 2529: any analysis stored into the
  open project clears the selection, whoever queued it), or when the event is not by this client and `ui.sel` points
  into a story in `data.changed` (`sel.t === 'c'` means the original; storage.md 4.2 step 7). If `data.rev > P.rev`,
  `fetchOpen()`. When a view is installed, `pendingSel` is applied (`ui.sel = null` if `clear`; `ui.fic = null` when it
  names a story that no longer exists) and reset. A view installed by `applyAnswer` resets it too, after applying it.
- `jobs`: ignore if `data.seq <= JQ.seq` (an older snapshot, 6.1); else `JQ = data`, `clockOffset` from `now`,
  `scheduleJobsUi(true)`.
- `progress`: ignore if `data.seq <= JQ.seq` (built before the snapshot the tab holds); else merge the fields into the
  job with that id in `JQ.jobs` (nothing if the id is not there), `scheduleJobsUi(false)`.
- `jobEnded`: if `job.pid === P.id || myJobs.has(job.id)`: toast ``{Analysed|Compared} “{trunc(stitle, 36)}”{; note}.``
  (done) or error toast ``Could not {analyse|compare} “{trunc(stitle, 30)}”: {error}`` (failed) (queue.md 10.5).
  `myJobs` holds the ids of jobs this page queued (from enqueue, bulk, op and new-project answers). Any other end is
  kept in `unclaimedEnds` (the last 50): a job can end before the answer that queued it arrives (a new project's quick
  analysis), and `claimJob` announces such an end when the answer names the job. While a request of this page is
  under way (`sendN > 0`), the end of an open-project job not in `myJobs` is held too (`unclaimedEnds` plus
  `heldEnds`): that request may be the one that queued it. When the request queue goes idle, `send()` schedules
  `announceHeld()`, which announces the held ends that no answer claimed (jobs queued by another tab). `claimJob`
  announces a held end on a timer (`setTimeout(…, 0)`), so the caller's queued toast (`sendJob`'s `jobToast`, or
  `jobFollow` after an op or a new project) always comes first, also for a job that fails at once.

Hidden tabs: when the page has been hidden (`visibilitychange`) for 2 minutes it closes its stream; when it becomes
visible it reopens it and resyncs (section 13, E7).

### 8.5 User actions and their requests

| Action (today's code) | Request | Page before / after |
|---|---|---|
| Boot (`start`) | `GET /api/config` (8 s), `GET /api/projects/example`, `openEvents()` | 8.7 |
| Open project (`#projSel`, job row `open`) (`openProject`) | `GET /api/projects/{pid}?client=&open=1` | status `Loading project…`; on success `applyView(r, {force: true})`, `cbm:last`, reset `ui.sel`, `ui.fic`, `exAlias = null`, `undoAvail = false` (the server dropped this client's undo history, 5.2 note 10); on error toast `Could not load that project.` and keep the current project |
| Open example | `GET /api/projects/example?client=&open=1` | as today; `exAlias = null` (the server also drops this client's example-map entry) |
| Rename (`#pname` change) | op `rename {name}` | input disabled until answer |
| Lane chip | op `toggle_lane {sid}` | chip disabled until answer |
| Undo (`#bUndo`, Ctrl/Cmd+Z) | op `undo` | toast by `result.outcome` (5.5); `empty`: nothing; button disabled while `!undoAvail` |
| New project (`#dsGo` newproject) | `POST /api/projects {client, name, title, author, text, analyse?}` | first fix3's two client-side checks, unchanged (`submitStory` 2844-2845 r2): blank title: focus `#dsStoryTitle`, error toast `Give it a title.`, no request; analysing with a blank text: focus `#dsText`, error toast `Paste or load the text to analyse.`, no request. Then the request; the dialog stays open with buttons disabled; success: close, open the answer's project (reset ui, `cbm:last`, `exAlias = null`); `title_required`/`text_required` from Python (same strings): focus that field and the same toast; job toasts |
| Add fanfic (`#dsGo` addfic) | op `add_fanfic` | the same-project test of 8.3, then the two client-side checks as above, then the request; success: `ui.fic = result.sid` |
| Edit story (`#dsGo` edit) | op `edit_story` with only the changed fields | the dialog opens with `#dsText` showing `Loading…` and Save disabled until `GET .../stories/{sid}/text` answers (D3); a failed fetch closes the dialog with toast `Could not load that text.`; on submit: the same-project test (8.3), the two client-side checks, then the request |
| Copy from another project (`data-copy`) | `GET /api/fanfics?exclude={P.id}` when the tab opens; op `copy_fanfic {fromPid, fromSid}` | close dialog; the same-project test (8.3, toast `That project was closed while the dialog was open, so nothing was added.`); request; toast `Added “{title}”.`; job toasts |
| Save beat (`#dbOk`, Enter in `#fBeat`) | op `save_beat` | dialog buttons disabled; success: close, select, `revealSel()`; `stale`: close, render, error toast |
| Delete beat (`#dbDel`) | op `delete_beat` | success: close, `ui.sel = null`, toast `Beat deleted. Undo is above the map.` |
| Remove fanfic (`removefic`) | confirm, then op `remove_fanfic {sid}` | toast `Removed. Undo is above the map.` |
| Delete project (`delproject`) | `pid0 = P.id`; confirm; same-project test (8.3); then `DELETE /api/projects/{pidFor(pid0)}?client=` | toast `Project deleted.`; if the tab still shows that project: open `projList[0]` (after removing it) or the example; else `renderProjSel()` only. Other failures: `Could not delete it.` On the example: unchanged local behaviour (open the newest project, or toast `This is the example. Create a project with New project.`) |
| Open file (`#openFile`) | read the file as text in the page, `POST /api/import?client=` with that text | open the answer's project (`exAlias = null`; the server dropped this client's undo history); toast `Opened “{name}”.`; errors as error toasts |
| Analyse / Quick analyse / Compare again (`data-act` `analyse`, `realign`), run dialog `#drGo`, story dialog `analyse` | `POST /api/jobs {client, kind, pid, sid, eng, model, deep, remember}` | toasts of 4.6; `remember` true from the story dialog when analysing with a non-quick engine, and from the run dialog when `#drRemember` is checked and the engine is not quick |
| Analyse all / Compare all again (`queueall`, `realignall`) | `POST /api/jobs/bulk {client, pid, which: 'unanalysed' \| 'compare-all'}` | toast of 4.7 |
| Job row buttons (`data-jact`), `#jobStop` | `POST /api/jobs/{id}/{cancel\|now\|retry\|up\|down\|remove}` | none; `open` stays page-only |
| `#jpPause`, `#jpConc` | `POST /api/queue {paused}` / `{conc}` | |
| `#jpClear` | `POST /api/jobs/clear` | |
| Engines dialog open (`openEngDlg`) | `GET /api/config?probe=1` (30 s, outside `send`) | as today without the claude.ai part |
| `#engSave`, Enter in `#fEng` | `POST /api/settings` (30 s, outside `send`) | `Saved to .env. Checking…` then `Saved to .env.` (the answer is already the probed config, so no second fetch) |
| `data-etest` | `POST /api/test {provider}` (30 s, outside `send`; the buttons keep fix3's `anthropic`/`ollama` values) | as today |
| Model lists (`modelList`) | `GET /api/models?engine=` (35 s, outside `send`) | as today |
| Export dialog `data-x` (`doExport`) | `await idle()`, then `GET /api/projects/{pid}/export/{kind}?zoom=&fic=&date=` (PNG: the svg kind, then `svgToPng(svg, W, H)` with `W = Number(headers['x-cbm-width'])`, `H = Number(headers['x-cbm-height'])`) | download the blob with the name from `Content-Disposition` (PNG: `-beat-map.svg` -> `-beat-map.png`); `not_analysed`: error toast `Analyse the original first.`; PNG too big: today's toast |
| Save file (`#bSave`) | the json export | as above |

`pid` in every request is `pidFor(pid0)`, with `pid0` captured as 8.3 says. Export dialog `date` is
`new Date().toLocaleDateString()`, `zoom` is `ui.zoom`, `fic` is `ui.fic`.

### 8.6 Queue display over the job list

`pendingJob`, `lastFailed`, `blockedBy` (by `j.blockedBy` id), `jobDyn`, `storyJobText`, `jobRow`, `renderJobsUi`,
`updJobDyn` keep their code (queue.md 13), reading `JQ.jobs` (sorted by the server) and `JQ.paused`/`JQ.conc`.
`elapsed()` and the retry countdown use `srvNow()`. `j.cp || j.phase` tests become `j.resumable`. The 1 s tick stays.
The example shows no job lines.

### 8.7 Boot, file:// and migration (D13, D14)

Boot (`start`, rewritten): (1) if `location.protocol` is not `http:` or `https:`, show `#startMsg` and stop. (2) `ui.tab`
from the hash, `ui.zoom` from `cbm:zoom`. (3) `GET /api/config` with an 8 s timeout; if it fails or `app !==
'canon-beat-mapper'`, show `#startMsg` (with a `Try again` button that reloads) and stop. (4) `GET
/api/projects/example?client=`, render it at once, status `sample`. (5) `openEvents()`. (6) On the first `projects`
event: if `P.sample` and the list is not empty, open `cbm:last` when listed, else the newest project (core.md 8 step
5). (7) After the first `hello`, run the preference migration, then the migration check.

Preference migration (one time, D8): fix3 kept the engine choices and queue settings in localStorage (`cbm:engine`,
`cbm:model:api`, `cbm:model:ollama`, `cbm:qpaused`, `cbm:qconc`). After the first `hello` (as built: on the first
`jobs` event of the first stream, so `SRV.cfg.prefs`, `JQ.paused` and `JQ.conc` are the program's values), for each of these keys that
is present: if Python's value is still the default (`SRV.cfg.prefs.engine === ''`, `SRV.cfg.prefs.models[e] === ''`;
for the queue, `JQ.paused === false` and `JQ.conc === 1`), send it: one `POST /api/prefs {client, engine?, models?}`
with only the values to migrate (outside `send`; a stored `claude` engine is not sent), and `POST /api/queue {client,
paused: v === '1'}` / `{client, conc: Number(v)}` through `send`. Then, whether it was sent or not, remove the key, so
a later load never overrides a choice made in the new version. A failed request leaves the key in place for the next load. `cbm:local` and
`cbm:local:*` (browser-version storage lists) are left alone; `cbm:last` and `cbm:zoom` stay page state (D8).

`#startMsg` text: `Canon Beat Mapper runs as a small program on your computer, and this page needs it. To start it,
open a terminal in the Canon Beat Mapper folder, activate its environment if you made one (. .venv/bin/activate,
Windows .venv\Scripts\activate), and run: python -m canon_beat_mapper — then open the address it prints (normally
http://127.0.0.1:8787/).` The two activate commands, the command and the address are in `<code>`. (A Python without
the environment would start the program without the `anthropic` package, as the README says.) `showStartMsg` sets
`inert` on every other child of `body` before it shows `#startMsg`, so the page behind it cannot be focused or used
(Tab reaches only `Try again`).

Migration: if `localStorage['cbm:migrated']` is not set and `indexedDB` exists, open database `canon-beat-mapper`
without a version. If `onupgradeneeded` fires, the database did not exist: abort that transaction (nothing is created)
and stop. Else, if it has a `projects` store, count its records; with N > 0 show `#migBanner` with `N projects from the
browser version are stored in this browser.` (N = 1: `1 project from the browser version is stored in this
browser.`). `Import them`: for each record, `POST /api/import?client=` with body `JSON.stringify({format:
'canon-beat-mapper', version: 1, exported: new Date().toISOString(), project: record})` (the record's `rev` is ignored
by the server), one at a time through `send`; then set `cbm:migrated = '1'`, hide the banner and toast `Imported N
projects.` (or `Imported K of N projects. The others could not be read.`). `Dismiss`: set the flag and hide. Jobs are not
migrated. The banner is shown again on the next load only if the flag is unset.

Several tabs and an interrupted import (`runMigration`, `importOld`, `endMigration`): `Import them` runs `importOld`
one tab at a time through `navigator.locks.request('cbm:migration', …)` where Web Locks exist (directly otherwise). If
`cbm:migrated` is set by then (another tab imported or dismissed), it hides the banner and imports nothing. After each
accepted record its id is added to `localStorage['cbm:imported']` (a JSON list); a later try skips records whose id is
there and counts them as imported, so `Import them` again after an offline stop does not duplicate projects. On
completion `endMigration()` sets `cbm:migrated`, removes `cbm:imported` and hides the banner; `Dismiss` is
`endMigration()` too. A `storage` event that sets `cbm:migrated` hides the banner in the other open tabs (`main.js`).

### 8.8 JS functions by name and their fate

Fates: **keep** (moved unchanged into the named file), **edit** (kept, changed as noted), **new**, **remove** (deleted;
`py:` names the Python replacement).

`base.js` (WP7):

| Function or name (index.html line) | Fate |
|---|---|
| `$` 461, `$$` 462, `esc` 463, `clamp` 465, `pct` 466, `wordCount` 467, `fmtWhen` 469, `trunc` 470, `lsGet` 473, `lsSet` 474, `withTimeout` 475, `FNS` 477, `REL` 478, `relChip` 485, `mctx` 486, `tw` 487, `fitText` 488, `ZMIN` 793, `ZMAX` 793, `ZSTOPS` 793, `orig` 798, `fics` 799, `visFics` 800, `WLBL` 1788, `CST` 2232, `canonNum` 1825, `JST` 2653, `jobTitle` 2654, `dur` 2655 | keep |
| `ui` 794 | edit: `undo` removed; `edit` holds `{pid, sid, eid, base}` |
| `P` 789, `projList` 790, `SC` 1789 | edit: filled from answers and events (8.2) |
| `ENG` 1202, `isSrvEng` 1208, `engDesc` 1243, `sameModel` 1253 | keep (`claude` label kept for stored stories) |
| `engState` 1223 | edit: `e => SRV.cfg ? (SRV.cfg.engines[e] \|\| { ok: false }) : { ok: false, why: 'checking…' }` (Python's states, D21) |
| `engUsable` 1238 | keep (fix3 code `e === 'ollama' ? SRV.on : engState(e).ok`; `SRV.on` now means the event stream is connected) |
| `engDefOK` 1239 | remove (Python decides the default, D8) |
| `defEng` 1240, `defModel` 1241 | edit: `defEng = () => SRV.cfg ? SRV.cfg.defaults.eng : 'quick'`; `defModel = e => SRV.cfg && isSrvEng(e) ? (SRV.cfg.prefs.models[e] \|\| '') : ''` |
| `srvDefModel` 1242 | keep (reads `SRV.cfg.anthropic.model` / `SRV.cfg.ollama.model`, unchanged) |
| `elapsed` 2656 | edit: uses `srvNow()` |
| `UNFIN` 2333, `jobLive` 2334, `jobById` 2335, `jobCmp` 2336, `pendingJob` 2338, `lastFailed` 2340 | edit: read `JQ.jobs` |
| `blockedBy` 2361 | edit: `j => j.blockedBy ? jobById(j.blockedBy) : null` |
| `CLIENT`, `JQ`, `VD`, `undoAvail`, `seenRev`, `exAlias`, `myJobs`, `unclaimedEnds`, `heldEnds`, `pendingSel`, `clockOffset`, `srvNow` | new |
| `rid` 464, `nowIso` 468, `hashStr` 471, `slug` 472, `sp` 476 | remove (py: `jscompat`, `model`) |
| `CH` 496, `EV` 497, `DT` 498, `byPos` 499, `AL` 500, `makeSample` 508 | remove (py: `example.py`; the page fetches the example) |
| `AI` 791, `aiState` 791, `DL` 792, `TAB` 795, `bc` 796, `bcPost` 797, `CHUNK` 803 | remove (dropped; `aiState === 'checking'` in `tabSources` becomes `!SRV.cfg`, W3) |
| `SRV` 1209 | edit: kept with the same keys; filled from the sources of 8.2 (config event, `GET /api/config`, settings and test answers, `GET /api/models`) |

`net.js` (WP7):

| Function or name | Fate |
|---|---|
| `srvFetch` 1210 | edit: becomes `api()` (8.3) |
| `probeServer` 1211 | edit: `api('GET', '/api/config' + (deep ? '?probe=1' : ''), null, {timeout: deep ? 30000 : 8000})`; on success sets `SRV.cfg`, `SRV.at` and `SRV.models.ollama` as fix3 does; does not set `SRV.on` (the event stream does); no 60 s timer (the server pushes `config`) |
| `statusState` 1161 | keep |
| `setStatus` 1162 | edit: keys `connecting` (`Connecting…`), `loading` (`Loading project…`), `saving`, `saved`, `sample`, `offline`, `error`; texts in section 10 |
| `openProject` 3077, `importProject` 3104 | edit: requests of 8.5 (`open=1`; `exAlias = null`) |
| `deleteProject` 3089 | edit: request of 8.5; the identity checks `P !== gp` become `pidFor(pid0) !== pidFor(P.id)` (8.3, keeps the P5 fix) |
| `projectGone` 1004, `closeProjDlgs` 1002 | keep (triggered by the `project` deleted event or a 410) |
| `undo` 1192 | edit: sends op `undo`, toasts by outcome |
| `mutate` 1186 | remove; each caller sends its op (8.5) |
| `enqueue` 2377 | edit: `sendJob(kind, sid, o)` -> `POST /api/jobs` for `pidFor(pid0)` (`pid0` captured at the action, replacing `p0 = P`, 8.3); toasts from the answer (4.6); the job id goes into `myJobs` |
| `jobCmd` 2573 | edit: job command and queue requests; `cancelwhere` removed (server does it) |
| `externalProjectChange` 2635 | edit: becomes the `project` event handler (8.4) |
| `api`, `send`, `idle`, `pidFor`, `op`, `applyAnswer`, `applyView`, `openEvents`, `onEvent`, `resync`, `announceHeld`, `checkMigration`, `runMigration`, `importOld`, `importedIds`, `endMigration` (Import them's end and Dismiss), `showStartMsg` | new |
| `store` 806, `kindOf` 807, `setLocal` 808, `storyBody` 810, `serialize` 815, `hydrate` 818, `accountDocs` 824, `sigOf` 836, `saveAccount` 837, `loadAccount` 849, `idbOpen` 866, `idbReqIn` 874, `idbReq` 875, `idbAll` 876, `idbGet` 877, `idbPut` 878, `idbDel` 879, `pbase` 885, `pgen` 886, `dropped` 887, `PKEYS` 888, `SKEYS` 889, `hv` 890, `canon` 891, `mkBase` 893, `setBase` 898, `rebaseUndo` 900, `rebaseLive` 915, `idbSaveLive` 942, `idbUpdate` 962, `readLive` 981, `syncLive` 989, `initStore` 1023, `listProjects` 1046, `loadProject` 1060, `removeProject` 1066, `fetchStory` 1086, `saveTimer` 1091, `saveChain` 1091, `pendingSave` 1091, `queueSave` 1092, `flushSave` 1101, `saveAcct` 1110, `lastSaveErr` 1126, `saveNow` 1128, `saveErr` 1153, `savedList` 1155, `snapshot` 1177, `pushUndo` 1180, `materialize` 1181 | remove (py: `store.py`, `normalize.py`, `ops.py`, `undo.py`; the migration reader is new and minimal) |
| `otherFics` 1071 | edit: `GET /api/fanfics?exclude=` |
| `Q` 2331, `qLoaded` 2332, `sortJobs` 2337, `jobStore` 2346, `saveJob` 2347, `dropJobs` 2348, `jobsBcT` 2350, `jobsChanged` 2351, `saveTimers` 2352, `touch` 2354, `setOrder` 2363, `addJob` 2369, `pumpT` 2405, `pump` 2406, `jobCtx` 2420, `runJob` 2433, `getProject` 2460, `pLocks` 2467, `lockProject` 2468, `withProject` 2475, `snap` 2508, `jobAnalyse` 2509, `jobCompare` 2556, `alignJob` 2557, `reloadJobs` 2597, `lateCmds` 2604, `initQueue` 2605 | remove (py: `queue.py`, `jobrun.py`) |
| `AI_MAX` 1256, `AI_PART` 1256, `engLimits` 1257, `SCH` 1268, `TRANSIENT` 1289, `parseLoose` 1290, `serverLLM` 1298, `llmJSON` 1338, `extractPrompt` 1354, `S` 1383, `A` 1384, `weightOf` 1385, `cleanAn` 1386, `splitText` 1409, `llmExtract` 1420, `evListLine` 1496, `listing` 1499, `REL_RULES` 1505, `alignPrompt` 1512, `llmAlign` 1548, `cleanAl` 1587, `errMsg` 2298 | remove (py: `llm.py`, `providers/`, `errors.py`) |
| `STOPW` 1628, `stem` 1629, `SYNG` 1630, `SYN` 1642, `CUEW` 1643, `TRAITW` 1644, `CAPSTOP` 1645, `TITLEW` 1646, `sentencesOf` 1648, `findNames` 1653, `quickExtract` 1680, `quickAlign` 1732, `RELW` 1786, `WEIGHTW` 1787, `scoreFic` 1790, `computeAll` 1824, `verdictFor` 1826 | remove (py: `quick.py`, `scoring.py`; `VD` replaces `verdictFor`) |

`view.js` (WP8):

| Function or name | Fate |
|---|---|
| `render` 1834 | edit: no `computeAll`; `SC`/`VD` come from `applyView`; status `sample`/`saved` as today |
| `renderProjSel` 1843, `SEGS` 1863, `segBar` 1864, `fitName` 1865, `renderHero` 1866, `legendSvg` 1884, `renderLegend` 1894, `rad` 1904, `tierOf` 1906, `thrOf` 1907, `LVL` 1908, `spread` 1909, `ficShown` 1915, `mapReady` 2066, `drawMap` 2067, `updHeads` 2086, `updZoomUi` 2087, `zoomTo` 2095, `zoomStep` 2105, `selTier` 2111, `validSel` 2143, `charName` 2148, `driversHtml` 2149, `charsHtml` 2150, `renderTab` 2185, `meter` 2190, `traitTags` 2229, `statusChip` 2233, `themeTags` 2254, `jbtn` 2672, `keepFocus` 2688, `jobsUiQ` 2694, `jobsUiBig` 2700 r2, `jobsSig` 2700 r2, `scheduleJobsUi` 2695, `openJobs` 2733, `tipFor` 2742 | keep |
| `finding` 1851, `pickDefault` 2133, `renderDetail` 2151 | edit: `s.div` is an id; look up the event in the original's events |
| `renderLaneChips` 1897 | keep (the click goes through main.js) |
| `PAL_EXP` 1903 | keep |
| `mapSVG` 1920 | edit: `mapSVG(exp, availW, z = ui.zoom)` with the P23 parameter (the page only calls `exp = false`); P19 lane check in `dimOK` (8.9) |
| `revealSel` 2119 | edit: P19 guard (8.9) |
| `tabScores` 2191 | edit: `s.div` id lookup |
| `howHtml` 2205 | edit: wording W1 (section 10) |
| `tabMatrix` 2214 | edit: escape an unknown weight (B3) |
| `tabChars` 2234 | edit: escape the fic title in the column label (B1) |
| `tabAnalysis` 2255 | edit: verdict from `VD[fid]`; `s.div` lookup |
| `engineLabel` 2271 | edit: escape the model (B2) |
| `tabSources` 2276 | edit: `s.words` and `s.hasText` instead of `s.text`; `llmOK` over `['api', 'ollama']`; engNote: W3 (`!SRV.cfg` replaces `aiState === 'checking'`, text unchanged), W2 wording; `queueall` count uses `hasText` |
| `jobDyn` 2657, `storyJobText` 2665, `jobRow` 2673, `renderJobsUi` 2700, `updJobDyn` 2723 | edit: `j.resumable`, `JQ`, `srvNow`; `renderJobsUi` sets the new `#jpNote` text (section 10; WP8 only) |

`dialogs.js` (WP8):

| Function or name | Fate |
|---|---|
| `toastT` 2740, `toast` 2741, `confirmBox` 2751, `setDsTab` 2754, `updWc` 2818, `updRunUi` 2955, `EFFORTS` 2965, `engShown` 2966, `stLine` 2980, `plainDownload` 3119, `showOut` 3133, `svgToPng` 3144 | keep |
| `fillModelSel` 2771, `updEngLists` 3017, `engChanges` 3033, `updEngStatus` 3021 | keep (they read `SRV.cfg` and `SRV.models`, which keep their shape, 8.2) |
| `readFile` 2819, `loadIntoText` 2829 | keep in the page (E11): the browser owns the file picker and drop; only the decoded text goes to Python. dialogs.md classed `readFile` as Python; this design does not |
| `loadOtherList` 2760 | edit: `GET /api/fanfics` |
| `engNoteText` 2786 | edit: `claude` entry removed; `api` wording (section 10) |
| `updEngineUi` 2796, `fillEngSel` | edit: engine options are `api`, `ollama`, `quick` only (D14) |
| `openStoryDlg` 2803 | edit: edit mode fetches the text (8.5) and remembers the opening values to send only changed fields |
| `submitStory` 2834 | edit: request of 8.5; keeps fix3's two client-side checks and toasts (`Give it a title.`, `Paste or load the text to analyse.`); the identity check `d.p !== P` becomes `pidFor(d.pid) !== pidFor(P.id)` with the same toast (8.3); `ui.dlg` holds `pid`, not `p`; the dialog closes on success, not before |
| `copyFromOther` 2859 | edit: request of 8.5; `P !== p0` becomes `pidFor(ui.dlg.pid) !== pidFor(P.id)` with the same toast (8.3) |
| `openBeatDlg` 2872 | edit: `ui.edit = {pid, sid, eid, base}` (5.5) |
| `fixOmitted` 2893, `beatDlgStale` 2903 | remove (py: `ops.py`; staleness is the server's `stale`) |
| `saveBeat` 2911, `deleteBeat` 2931 | edit: ops `save_beat`/`delete_beat`; Enter in `#fBeat` saves instead of cancelling (D25) |
| `openRunDlg` 2943, `runFromDlg` 2956 | edit: enqueue request with `remember` |
| `openEngDlg` 2967 | edit: the `window.claude`/protocol guard is dropped (always true here); `probeServer(true)` is the 30 s `?probe=1` fetch; the rest (`was !== SRV.on`, `engChanges()`, `modelList('api')`) unchanged |
| `renderEngBody` 2981 | edit: the claude.ai fieldset and the `!SRV.on` "server not running" branch (with `#engRetry`) removed; the fields come from `SRV.cfg` as today |
| `saveEngines` 3047 | edit: `srvFetch` -> `api('POST', '/api/settings', body, {timeout: 30000})` outside `send`; `SRV.cfg = j` kept; the second `probeServer(true)` is dropped (the answer is the probed config); texts in section 10 |
| `testEngine` 3063 | edit: `srvFetch` -> `api('POST', '/api/test', {provider}, {timeout: 30000})`; the `SRV.models` update kept; the trailing `probeServer(false)` dropped (a changed probe arrives as a `config` event) |
| `modelList` 1244 | edit: `api('GET', '/api/models?engine=' + e, null, {timeout: 35000})`; the `SRV.on` check and the `SRV.models[e]` update kept |
| `exportSvg` 3143, `saveFile` 3125, `doExport` 3221 | edit: fetch the file from Python; `saveFile` keeps the plain download and the `showOut` fallback, without the claude.ai branch |
| `baseName` 3116, `MIME` 3117, `csvCell` 3157, `buildCsv` 3158, `buildMd` 3172, `buildHtml` 3201 | remove (py: `exports.py`) |

`main.js` (WP7):

| Function or name | Fate |
|---|---|
| the document click dispatcher and `data-act` handlers (3236-3270; r2 3242-3277) | edit: each handler calls the request of 8.5 (`laneToggle` -> op `toggle_lane`; `queueall`/`realignall` -> one bulk request; `removefic` -> confirm then op `remove_fanfic`, no `cancelwhere`); the `#engRetry` branch is removed |
| `#mapWrap` keydown (Enter/Space on a beat, r2 3278) | keep |
| document keydown (shortcuts, 3368-3378; r2 3375-3384) | edit: Ctrl/Cmd+Z sends op `undo`; P20 in-view anchor and P22 `'0'` (8.9) |
| the Enter-in-form loop (r2 3357) | edit: `['#fBeat', saveBeat]` added, so Enter in a beat field saves instead of cancelling (D25) |
| `mapWrap` 3273, `zAcc` 3274, `zAx` 3274, `zRaf` 3274, `zoomBy` 3275, `touchPts` 3283, `pinch` 3283, `drag` 3283, `justDragged` 3283, `endPtr` 3293, `lastW` 3380, `ro` 3381, `nameW` 3383 | keep |
| map listeners: `wheel`, `scroll`, `pointerdown`, `pointerup`, `pointercancel`, capture `click`, `pointermove`, `pointerleave` (r2 3283-3323) | keep |
| `#projSel` change, `#pname` keydown and input, `#bNew`, `#bAddFic`, `#bUndo`, `#bOpen`, `#openFile` change, `#bSave`, `#bExport`, `#jobOpen`, `#bJobs`, `#jpClose`, `#jobsPanel` keydown, `#zIn`, `#zOut`, `#zFit`, `#zRange`, `#dsEngSel` change, `#drEng` change, `#drGo`, `#fRun` submit, `#engSave`, `#dlgEng` close, `#fEng` submit, `#dsLoad`, `#dsFile` change, `#dsText` input/dragover/drop, `#dsSave`, `#dsGo`, `#fStory` submit, `#fBeat` submit, `#dbOk`, `#dbDel`, `#dbPos` input, `#dbMatch` change, `#doCopy`, `hashchange`, the two `ResizeObserver`s, `document.fonts.ready` (r2 3324-3392) | keep (they call functions whose fate is given above) |
| `#pname` change (r2 3325) | edit: sends op `rename` |
| `#jobStop` click | edit: `jobCmd('cancel', id)` -> `POST /api/jobs/{id}/cancel` |
| `#jpPause` click | edit: `jobCmd('pause', null, !Q.paused)` -> `POST /api/queue {paused: !JQ.paused}` (`Q` no longer exists) |
| `#jpConc` change | edit: -> `POST /api/queue {conc: Number(value)}` |
| `#jpClear` click | edit: -> `POST /api/jobs/clear` |
| `window` `storage` listener (1016) | remove (it followed `cbm:local` of the account mode) |
| `bc.onmessage` (r2 2647) | remove (BroadcastChannel; events replace it) |
| `beforeunload` listener | remove |
| `visibilitychange` listener | edit: closes and reopens the event stream (8.4) instead of flushing saves |
| `start` 3388 | edit: boot of 8.7 |
| `hot` 3409 | remove |

### 8.9 Review fixes the page carries (P19-P22)

fix3 (HEAD 40d84d2 plus the working tree, re-checked for this revision) has none of these. The page port adds them as
below. If fix3 lands a different variant before the freeze, port fix3's variant instead and update this section; the
browser tests below then check fix3's behaviour.

**P19** (`view.js`, WP8): a selected fic beat whose lane is hidden must not dim the map, and must not make
`revealSel` raise the zoom. Variant chosen: keep the selection (the detail strip keeps showing the beat the user picked;
`validSel` is unchanged), and draw the map as if nothing were selected while its lane is hidden. In `mapSVG`
(fix3 1942 r2):

```js
const dimOK = !!(sel && !sel.auto && selTier(sel) >= thr && (sel.t === 'c' || lanes.some(f => f.id === sel.fid)));
```

and at the top of `revealSel` (fix3 2119-2120 r2):

```js
const sel = ui.sel; if (!sel || sel.auto || !mapReady() || (sel.t === 'f' && !visFics().some(f => f.id === sel.fid))) return;
```

**P20** (`main.js`, WP7): in the document keydown handler (fix3 3379-3380 r2) the focused beat is the zoom anchor only
while its centre is inside the map view and not under the pinned lane-name panel (which covers the first
`ui.mapGeo.L` px once the map is scrolled, as `revealSel` already assumes):

```js
const fb = document.activeElement && document.activeElement.closest ? document.activeElement.closest('#mapWrap [data-k]') : null;
const fr = fb && fb.getBoundingClientRect(), wr = mapWrap.getBoundingClientRect(), fx = fr && fr.left + fr.width / 2;
const left = wr.left + (mapWrap.scrollLeft > 4 && ui.mapGeo ? ui.mapGeo.L : 0);
const ax = fr && fx > left && fx < wr.left + mapWrap.clientWidth ? fx : undefined;
```

`'+'`/`'='` and `'-'`/`'_'` pass this `ax` to `zoomStep` as today.

**P21** (`index.html` CSS, WP7): fix3 line 80 becomes

```css
#map .st:focus-visible .ring,#map .st.tick:focus-visible circle:first-child{stroke:var(--same);stroke-width:3}
```

so a focused hidden-beat notch (`.st.tick`, whose first child is the transparent r=7 hit circle) shows a ring.

**P22** (`main.js`, WP7): the `'0'` branch of the same handler (fix3 3383 r2) becomes

```js
else if (e.key === '0') { e.preventDefault(); zoomTo(1, ax); if (ax == null) mapWrap.scrollLeft = 0; }
```

using P20's in-view `ax`. `#zFit` (the toolbar button) is unchanged: `zoomTo(1); mapWrap.scrollLeft = 0;`.

Tests (P19 in `tests/browser/test_views.py` by WP8, P20-P22 in `tests/browser/test_smoke.py` by WP7; optional per
11.5, required on one developer machine by the merge gate 11.6), each a port of the review's reproduction:

- P19: select `f|fa|e14` ('Flight from Verona'), hide lane `fa`: every station's opacity is `1` (no dimming), the
  detail strip still shows the beat; editing it to weight `detail` and saving leaves `ui.zoom` at 1.
- P20: at 300 %, focus `c|e10`, scroll the map 1500 px away, press `=`: the story position at the view centre moves by
  less than 0.5 points; with the beat in view, `=` keeps the beat's x within 2 px.
- P21: at 200 %, Tab to `c|d1`, press `-`: the focused element is `g.st.tick` and its first circle's computed
  `stroke-width` is `3px`.
- P22: viewport 420 px wide, zoom 200 %, focus `c|d5`, press `0`: zoom 1 and the beat's box lies inside `#mapWrap`'s
  box right of the lane-name panel; with no beat focused, `0` gives `scrollLeft === 0`.

---------------------------------------------------------------------------------------------------------------------

## 9. Exports and the CLI

### 9.1 What Python builds (D19, D20)

`build_export(p, kind, zoom, fic, date_text, now_iso)` (exports.py) from the stored project (texts included) or the
example. Scores are the internal form (`div` as event dict). Byte rules of exports.md 2 and 7 hold: csv, md, html and
json bytes equal fix3's for the same project, zoom, fic and date text; the SVG follows map.md (export branch,
`TableMeasure` widths in production).

| Kind | Content-Type | File name | Builder |
|---|---|---|---|
| `svg` | `image/svg+xml; charset=utf-8` | `<slug>-beat-map.svg` | `export_svg(p, DEFAULT_MEASURE, zoom, fic)['svg']`, lone surrogates -> U+FFFD |
| `html` | `text/html; charset=utf-8` | `<slug>-report.html` | `build_html` (9.2) |
| `md` | `text/markdown; charset=utf-8` | `<slug>-report.md` | `build_md(p, sc, date_text)` |
| `csv` | `text/csv; charset=utf-8` | `<slug>-beat-matrix.csv` | `build_csv(p, sc)` |
| `json` | `application/json; charset=utf-8` | `<slug>.json` | `project_file(p, now_iso)` (texts included, no `rev`) |
| `report` | `text/html; charset=utf-8` | `<slug>-comparison-report.html` | `report.render.build_report_html(p, date_text, tw)` (9.5) |
| `reportzip` | `application/zip` | `<slug>-comparison-report.zip` | `report.render.build_report_zip(p, date_text, tw)` (9.5) |

(`MIME` is `exports_ref.MIME`: `image/svg+xml`, `text/html`, `text/markdown`, `text/csv`, `application/json`, then the
port's `text/html` and `application/zip` for `report` and `reportzip`; the HTTP `Content-Type` is that value plus `;
charset=utf-8`, except for `reportzip`, whose bytes are a ZIP file.) Text bytes: UTF-8 with lone surrogates replaced by
U+FFFD (`encode_text`), except `json`, whose `JSON.stringify` escapes keep lone surrogates as `\udXXX` text. `png` stays
in the page (`svgToPng` with today's scale rule and `too_big` toast). `svgToPng(svg, w, h)` needs the map's `W` and `H`,
which the page no longer computes: the `svg` answer carries them as `X-CBM-Width` and `X-CBM-Height` (5.2 note 14), and
the page passes `Number(header)`. Tests: `test_projects_api.py` checks that both headers equal the root `<svg>`'s
`width` and `height` attributes for zoom 0.5, 1 and 12; `test_smoke.py` exports PNG at zoom 0.5, 1 and 12 and checks the
image is `round(W*k) x round(H*k)` with `k = max(.25, min(2, 16000 / W, sqrt(1.2e8 / (W * H))))` (exports.md 9), opaque
white.

### 9.2 HTML report with the print figure (P23)

`build_html(p, md, svg, w, print_svg)`: as exports_ref, with two changes from P23. (1) At the `## Scores` line the
figure is `<figure class="scr">{svg}</figure><figure class="prt">{print_svg}</figure>` when `print_svg` is not empty,
else `<figure>{svg}</figure>` as today. (2) The style string's
`th{color:#5a606a}@media print{h2{break-before:auto}figure{break-inside:avoid}figure svg{max-width:100%}}` becomes
`th{color:#5a606a}.prt{display:none}@media print{h2{break-before:auto}figure{break-inside:avoid}figure svg{max-width:100%}.scr{display:none}.prt{display:block}}`.
`build_export` passes `print_svg = map_svg(p, sc, tw, True, 1280, 1, fic)['svg']` when the export SVG's `W > 1280` and
`zoom > 1`, else `''`. Output for zoom <= 1 is unchanged.

### 9.3 Export requests from the page

Route 14 (5.2). The page waits for its request queue to be idle first, so its last edit is included.

### 9.4 The command line (D18)

`python -m canon_beat_mapper [COMMAND] [OPTIONS]` (also the `canon-beat-mapper` script). No command, or a first argument
that starts with `-`, means `serve`. Options use `--name value` or `--name=value`; later occurrences win; `-h`/`--help`
prints the help of that command and exits 0. Unknown option: stderr `Unknown option: <arg>` and
`Run: python -m canon_beat_mapper <command> --help`, exit 2. Missing value: `<flag> needs a value.` plus the Run line,
exit 2. Common options: `--env PATH`, `--data DIR` (3.1). A data folder that cannot be created, read or written
(including its `.lock`): `Can't use the data folder <data>: <reason>.` (the system's text, e.g. `Read-only file
system`), exit 1, from every command that opens it.

Main help text:

```
Canon Beat Mapper

Usage: python -m canon_beat_mapper [command] [options]

Commands:
  serve                 Start the program and serve the page (the default)
  list                  List the projects in the data folder
  export PROJECT        Write one export of a project to a file
  import FILE...        Add project files to the data folder (with the server stopped)

Options for every command:
  --env <path>   Settings file (default: .env in the current folder)
  --data <dir>   Data folder (default: CBM_DATA_DIR in .env, else a "data" folder next to the settings file)
  -h, --help     Show help for a command

Settings (shell environment > .env > defaults): see .env.example.
```

`serve [--port N] [--host ADDR] [--env PATH] [--data DIR] [--open]`: server.md 3.1 rules for `--port` (digits, <= 65535,
`--port must be a number from 0 to 65535, not "<val>".`, exit 2) and `--host`; `--open` opens the page in the default
browser (`webbrowser.open`) once listening. Startup: settings, data-dir lock (3.7), stores, queue start, listen, the
running line and status lines of server.md 3.2 (with `python -m canon_beat_mapper --port <p+1>` in the port-in-use
hint and `--port 8787` in the permission hint), then `Data folder: <path>` and the line
`Claude API: not available. Install the anthropic package (pip install anthropic)` when the SDK is missing. After it,
when this Python is not a virtual environment (`sys.prefix == sys.base_prefix`) and the folder that holds the
`canon_beat_mapper` package has a `.venv` folder (the README's environment, started with the wrong Python), one more
line: `If you installed it in .venv, start the program with .venv/bin/python -m canon_beat_mapper, or activate .venv
first.` (`.venv\Scripts\python` on Windows; `app.venv_hint()`).

`list [--env] [--data]`: one line per project, newest first: `<id>  <updated>  <nf> fanfic(s)  <name>` (two spaces
between columns; `fanfic` when nf is 1); no projects: `No projects in <data>.` Exit 0. A data folder that does not
exist is not created: it has no projects.

`export PROJECT --format svg|html|md|csv|json|report|reportzip [--zoom Z] [-o FILE] [--env] [--data]`: `PROJECT` is a
project id, `example`, or a project name (exact, then case-insensitive; more than one match: `More than one project is
called "<name>": <ids>. Use the id.` exit 1; none: `No project "<PROJECT>" in <data>.` exit 1). `--format` required
(else `--format is required: svg, html, md, csv, json, report or reportzip.` exit 2). `example` never opens the data
folder; a data folder that does not exist is not created (it has no projects). `--zoom` a number (clamped as the route).
The date text is `local_date_text()` (`8 December 2026`). `-o FILE` writes there; `-o -` writes to stdout; default: the
export's file name in the current folder (`-o -` with `reportzip` writes the ZIP bytes). Not analysed: `Analyse the
original first.` exit 1. Success: `Wrote <path>.` on stderr (nothing when writing to stdout).

`import FILE... [--env] [--data]`: takes the data-dir lock (refusal of 3.7, exit 1). Each file is read as UTF-8 and runs
the import route's rules (5.2 note 15). Per file: `Imported “<name>” as <pid>.` or `<file>: <message>`. Exit 1 if any
file failed, else 0.

### 9.5 Comparison report

The comparison report (`report`, `reportzip`) is specified in REPORT.md. It is new in the port (no browser-version
golden); its goldens are made by the port and checked by eye (REPORT.md 8).

---------------------------------------------------------------------------------------------------------------------

## 10. User-visible strings that change

### 10.1 Page strings

Old from fix3 index.html, new for the port. Strings not listed stay byte-identical; 10.3 says how that is checked.
Rows marked "unchanged" are listed because their source or trigger changes.

| Where | Old | New |
|---|---|---|
| status `saved` (`setStatus`) | `Saved to ${where}` (`your Claude account` / `this browser`) | `Saved on this computer` |
| status `sample` | `Example project. Your edits become a new project saved to ${where}.` / `Example project. Saving is unavailable here; use Save file to keep work.` | `Example project. Your edits become a new project saved on this computer.` |
| status `connecting` | `Connecting to storage…` | `Connecting…` |
| status `memory` | `Not saved between visits here: use Save file to keep your work` | removed |
| status `offline` (new) | | `Not connected` |
| status `saving` | `Saving…` | unchanged (now shown while a request is in flight, D9) |
| status `error` | `Save failed: <reason>` | unchanged (used for `write_failed` answers) |
| toast, request failed (new, D10) | | `Canon Beat Mapper is not answering, so that change was not saved.` |
| status text, account refused save (fix3 1146) | `Your account storage refused the save, so this project is kept in this browser.` | removed |
| delete confirm message | `“<name>” and every text in it will be removed from <your account\|this browser>. Save a project file first if you may want it back.` | `“<name>” and every text in it will be removed from this computer. Save a project file first if you may want it back.` |
| undo toast | `Undone` | `Undone.` |
| undo toasts (new, D11) | | `Undone in part: some of it was changed since, in another tab or by an analysis or comparison.` / `Nothing was undone: it was all changed since, in another tab or by an analysis or comparison.` |
| enqueue toast, server not running | `Start the local server to use ${ENG[eng].short}: run npm start, then open http://localhost:8787.` | removed (the request-failed toast covers it) |
| enqueue toast, claude engine | `Claude is not available here. Choose another engine.` | `That engine is not available here. Choose another engine.` (code `bad_engine`) |
| edit story, text missing (new) | | `That text is no longer in this project.` |
| edit dialog while the text loads (new, D3) | | `Loading…` (in `#dsText`; Save disabled) |
| edit dialog, text fetch failed (new) | | `Could not load that text.` |
| beat dialog stale | (fix3 text) `That text was analysed again, or this beat or its match was removed, while the dialog was open, so the beat was not changed. Open it again.` | unchanged (now the server's `stale` message) |
| `#jpNote` | `The queue is kept in this browser: close or reload the page and it resumes from the last finished step.` / `This queue lasts only while the page is open.` / ` Another tab is running it.` | `The queue runs in the Canon Beat Mapper program: it keeps going when you close or reload this page, and resumes from the last finished step if the program restarts.` |
| `howHtml` (W1) | `(Claude, the Claude API or a local Ollama model)` | `(the Claude API or a local Ollama model)` |
| Sources engine note (W2) | `Only quick offline analysis is available here. To read stories with a model, run the local server for the Claude API or Ollama, or open this page on claude.ai.` | `Only quick offline analysis is available right now. To read stories with a model, add a Claude API key or start Ollama.` (button kept) |
| `engNoteText('api')` | `The Claude API reads for story function and motive. The local server sends the text with the key from your .env file. Long texts are read in parts.` | `The Claude API reads for story function and motive. Canon Beat Mapper sends the text with the key from your .env file. Long texts are read in parts.` |
| `engNoteText('claude')`, engine option `Claude on claude.ai` | `Claude reads for story function and motive, on your own Claude account. Long texts are read in parts.` | removed from the pickers (D14); the `Claude` label stays for stories it analysed |
| `engState` why | `only on claude.ai`, `needs the local server` | removed; new `needs the anthropic package` |
| Engines dialog, claude.ai fieldset | `Claude on claude.ai`, `Available: analyses run on your own Claude account.`, `Checking…`, `Only when this page is open as an artifact on claude.ai.` | removed |
| Engines dialog, server-off branch | `These run through a small local server…`, `In the project folder run npm install, then npm start.`, `Open http://localhost:8787.`, `Set your Claude API key…`, the `ant auth login` note, the `.env.example` hint, `Check again` | removed (the page cannot run without the program) |
| Engines dialog save failed | `Not saved: the local server did not answer.` | `Not saved: Canon Beat Mapper is not answering.` |
| Engines dialog test failed | `✗ The local server did not answer.` | `✗ Canon Beat Mapper is not answering.` |
| Engines dialog, Claude API without SDK (new) | | status line shows `Install the anthropic package (pip install anthropic)` |
| start message (new, D14) | | `Canon Beat Mapper runs as a small program on your computer, and this page needs it. To start it, open a terminal in the Canon Beat Mapper folder, activate its environment if you made one (. .venv/bin/activate, Windows .venv\Scripts\activate), and run: python -m canon_beat_mapper — then open the address it prints (normally http://127.0.0.1:8787/).` + button `Try again` |
| migration banner (new, D13) | | `N projects from the browser version are stored in this browser.` (`1 project … is stored …` for N = 1) + `Import them` / `Dismiss`; toasts `Imported N projects.` / `Imported K of N projects. The others could not be read.` |
| `#doNote` (export copy dialog) | `Downloads aren't available in this view` | unchanged (fallback only) |
| story dialog checks | `Give it a title.`, `Paste or load the text to analyse.` | unchanged: still checked in the page before any request; Python sends the same texts as `title_required`/`text_required` (8.3) |
| dialog closed meanwhile | `That project or text was closed or removed while the dialog was open, so nothing was saved.`, `That project was closed while the dialog was open, so nothing was added.` | unchanged (now a pid test, 8.3) |
| delete failed | `Could not delete it.` | unchanged (any `DELETE` failure except `offline` and `gone`) |
| project load and import | `Could not load that project.`, `Opened “<name>”.`, `That file is not a project file.`, `That file is not a Canon Beat Mapper project.` | unchanged (the last two now come from Python's import errors) |
| file loading (story dialog) | `Save that file as plain text or HTML first, then load it.`, `Could not read that file.` | unchanged (`loadIntoText` stays in the page, E11) |
| job sub-status, waiting | `Waiting for <who>: <n> request(s) ahead`, `Waiting for <who>…` | unchanged (built by Python's `call_model`, 2.7) |
| job sub-status, retry | `<message>; trying again in <s> s` (`s = max(1, round(waitMs / 1000))`) | unchanged (Python, `js_round`) |
| job sub-status, re-asks | `The reply was not valid data; asking again…`, `No beats came back for this part; asking again…`, `No usable beat matches came back; asking again…` | unchanged (Python) |
| Sources engine note while checking (W3) | `Checking which analysis engines are available…` | unchanged text; shown while `SRV.cfg` is null (before the first config arrives) instead of while `aiState === 'checking'`; otherwise the `llmOK` branch or W2 |
| download toasts (claude.ai only) | `Download cancelled.`, `Another download is waiting. Try again in a moment.` | removed (no claude.ai downloads) |
| download done | `Saved <file name>` | unchanged (plain download path) |
| status while a project loads | `Loading project…` | unchanged |
| Engines dialog check | `Checking engines…`, `Nothing has changed.`, `Saving…`, `Not saved: <server message>`, `Not saved: the server answered <status>`, `Testing…`, `The server answered <status>.` | unchanged |
| Engines dialog, `#engRetry` button | `Check again` | removed (with the server-off branch) |
| export dialog buttons (new, REPORT.md) | | `Comparison report`, `HTML with graphs and summaries of every difference; prints to PDF`, `Report bundle`, `ZIP with the comparison report, each graph as SVG and the numbers as CSV` |
| toast, report bundle without downloads (new, REPORT.md) | | `Downloads aren't available in this view. Export the comparison report instead.` |

### 10.2 Python strings

Strings that change against server.mjs and the JS `errMsg`, and new ones:

| Where | Old | New |
|---|---|---|
| `err_msg('unreachable', 'api')` | `Could not reach the Claude API or the local server.` | `Could not reach the Claude API.` (D23) |
| HTTP 400 code | `bad_request` | `invalid` (messages unchanged) |
| models/test bad engine | `"provider" must be "anthropic" or "ollama".` | `"engine" must be "api" or "ollama".` (the `provider` form keeps its old message) |
| index missing | `index.html was not found next to server.mjs (<path>).` | `<name> was not found in the package (<path>).` |
| HELP | `Usage: node server.mjs [--port <n>] [--host <addr>] [--env <path>]` and `--env <path>  Settings file (default: .env next to server.mjs)` | section 9.4 |
| unknown option | `Run: node server.mjs --help` | `Run: python -m canon_beat_mapper <command> --help` |
| port in use | `… e.g.: npm start -- --port ${port + 1} (or set PORT in .env)` | `… e.g.: python -m canon_beat_mapper --port ${port + 1} (or set PORT in .env)` |
| port not allowed | `… e.g.: npm start -- --port 8787` | `… e.g.: python -m canon_beat_mapper --port 8787` |
| Claude probe without SDK (new) | | `Install the anthropic package (pip install anthropic)` |
| data dir busy (new) | | `Another Canon Beat Mapper server is using <data> (<lock info>). Stop it first, or use --data to pick another folder.` |
| import while running (new, D18) | | `The server is running on <data>. Stop the server first, or import from the page.` |
| new route errors (new) | | `That project was deleted.`, `That text is no longer in this project.`, `Could not load that fanfic.`, `The example cannot be deleted.`, `The original cannot be compared with itself.`, `The project name can be at most 90 characters.`, `Unknown export kind.`, `Unknown job kind.`, `No such job.`, `Missing client id.`, `Invalid beat.`, `That project was saved by a newer version of Canon Beat Mapper.`, `Could not read <path>: <reason>.`, `This job was stored in an unknown state.` |
| body too large (413) | `The request body is larger than 8 MB.` | built from the route's limit (5.1): `The request body is larger than 8 MB.` or `The request body is larger than 64 MB.` |
| `errMsg` codes `not_granted`, `not_available`, `sampling_disabled`, `session_expired` | `Claude was not allowed for this page. Reload and allow it, or choose another engine.`, `Claude is not available in this view.`, `Claude is not available on this account.`, `Sign in to Claude again, then retry.` | removed: `err_msg` has no claude.ai-only codes (2.3, D14) |
| `err_msg('no_sdk')` (new) | | `Install the anthropic package (pip install anthropic)` (the job's error text when a Claude API job runs without the package) |
| startup line | `Canon Beat Mapper is running at http://${…}:${port}/${…}` | unchanged (printed from `App.url()`) |
| P18 job note (new) | | `no beats came back for part <list> of the text; check the map` |
| README, `.env.example` | npm commands, `node server.mjs` | Python commands (`python -m canon_beat_mapper`, `pip install anthropic`); `.env.example` gains `CBM_DATA_DIR` |
| import of a project without a usable name (new) | | `Untitled project` (and ` (imported)` appended on a re-id, as fix3) |
| new route errors (new, r2) | | `Unknown operation.`, `Unknown job command.` |
| P17 sub-status (new) | | `Beat matches came back for only some events; asking again…` |
| CLI (new, 9.4) | | the main help text of 9.4; `Unknown option: <arg>`; `<flag> needs a value.`; `Run: python -m canon_beat_mapper <command> --help`; `--port must be a number from 0 to 65535, not "<val>".`; `Data folder: <path>`; `Claude API: not available. Install the anthropic package (pip install anthropic)`; `<id>  <updated>  <nf> fanfic(s)  <name>`; `No projects in <data>.`; `More than one project is called "<name>": <ids>. Use the id.`; `No project "<PROJECT>" in <data>.`; `--format is required: svg, html, md, csv, json, report or reportzip.`; `Analyse the original first.`; `Wrote <path>.`; `Imported “<name>” as <pid>.`; `<file>: <message>`; `Can't use the data folder <data>: <reason>.`; `If you installed it in .venv, start the program with <python> -m canon_beat_mapper, or activate .venv first.` |
| cancel of a stalled Claude stream (log only) | | `Cancelling may wait for the next bytes from the Claude API (the SDK hides the socket).` (2.7; logged once) |
| Claude request body that cannot be encoded (new, 2.7) | | `The request could not be sent: <detail>` (`bad_request`, not retried) |
| comparison report (new, REPORT.md) | | every text of REPORT.md 2, 3 and 4 (graph titles, legends, tooltips, empty states, sentences, README.txt, method) |

### 10.3 How completeness is checked (D23)

D23 needs every user-visible string to have a stated fate. WP1b generates `tests/golden/strings/fix3-literals.json`
from fix3 at the freeze commit with a small script kept in `spec/` (run with Node outside the repository, like the
other harnesses). It lists: (a) every JS string or template-literal text part, of at least 3 characters with a letter,
that is an argument of `toast(`, `confirmBox(`, `setStatus(` or `say(`, the value of a `setStatus` table entry, an
`errMsg` table value, or is assigned to `.textContent`, `.innerHTML`, `.title`, `.placeholder` or `aria-label`; (b) the
text nodes and `title`/`placeholder`/`aria-label` attributes of the static markup (lines 1-456). Template
placeholders `${…}` become `<…>`. `tests/test_strings.py` (WP7) then checks each entry: it must occur verbatim
(placeholders as wildcards) in `canon_beat_mapper/web/**` or in a Python module that produces page text
(`errors.py`, `jobrun.py`, `llm.py`, `providers/__init__.py`, `queue.py`, `ops.py`, `api.py`, `normalize.py`,
`store.py`, `engines.py`), or it must appear in the "Old" column of 10.1 or 10.2 as
changed or removed (the test reads this table from a copy saved as `tests/golden/strings/fates.json`, which WP1b makes
from this section and every later edit of this section updates). Any other literal fails the test with its text, so a
string that disappears without a row here is caught. The same script lists the `server.mjs` literals passed to
`console.log`/`console.error`/`console.warn`, `sendError(`, `bad(`, `die(`, `new LlmError(`/`ApiError(`/`HttpError(`
(server.mjs has no `fail(`) and the help text, checked the same way against `cli.py`, `server.py`, `api.py`,
`app.py`, `settings.py`, `engines.py`, `events.py`, `errors.py`, `llm.py`, `providers/*.py` and 10.2. The page list
also covers all three `confirmBox` arguments, `setAttribute('title' | 'placeholder', …)`, `ctx.sub(…)` and the
`engNoteText` table (WP1b). A text a script cannot see (built from a value at run time) is listed in
`test_strings.py`'s `EXCEPTIONS` with its reason.

---------------------------------------------------------------------------------------------------------------------

## 11. Tests

All tests are pytest, run with `python -m pytest` from the repository root. No Node at test time.

### 11.1 Unit tests (per module, owned by the module's work package)

- `test_jscompat.py`: `js_round` (2.5, -2.5, 0.49999999999999994), `js_num` table (integers, 0.1, 1e21, 1e-7,
  1.5e-6, -0), `js_json` against frozen `JSON.stringify` outputs (indent 1 and compact, NaN, nested empty, lone
  surrogate, U+2028, control chars), `hash_str` goldens, `now_iso` format regex, `u16len`/`u16slice`/`trunc` with emoji,
  `slug`, `esc`, `word_count` with JS whitespace, `js_log` on frozen values; `js_json` of integral floats (`3.0` ->
  `3`, `1e21` -> `1e+21`, `-0.0` -> `0`) and of `True` (`true`, not `1`).
- `test_model.py`: `rid` shape, `an_fp`/`al_fp` (stable, `''` for none, an edit of one beat keeps `an_fp`).
- `test_errors.py`: every `err_msg` code for each engine, the `extra` rule, `retryable` (api_error 400 final,
  408/409/500/None retryable), `redact` (raw and escaped key).
- `test_settings.py`: server.md tests 1, 2 (parser, writer, normalise host, effort) and `int_in` JS-number cases.
- `test_providers.py`: against the Python mocks (11.4): stream to done, start/progress/retry notices (and the job
  sub-status texts of 2.7: `Waiting for … ahead`, `Waiting for …`, `…; trying again in N s`), stop reasons, error
  mapping, semaphore queueing, cancel closes the upstream request (mock records `aborted`), Ollama idle timeout.
  Cancel timing, the case the fast-chunk mock cannot catch: the mock Claude API (and the mock Ollama) sends one delta
  and then stalls for 15 s (`set_stall(1, 15)`); `token.cancel()` from another thread ends the call with
  `LlmError('cancelled')` within 1 s, and the mock sees the connection close within 1 s. Cancel before the closer
  exists: a cancel while waiting for the semaphore, during the retry wait, and while the mock holds the response
  headers for 2 s (`set_header_delay(2)`) each end in `cancelled` with no model output read (the last one within 0.5 s
  of the headers). `CancelToken.on_cancel` on a cancelled token calls the closer at once. The effort lookup and the
  model list send no `max_retries` argument and retry once on a 500 (`count(path) == 2`). No credentials:
  `CredentialsError` at construction and the `TypeError('Could not resolve authentication method…')` at request time
  both give `no_key` with the NO_KEY text; any other `TypeError` gives `error`.
- `test_normalize.py`, `test_store.py`: canonical form round trip, import rules (re-id, ` (imported)`, unsafe ids, name
  cut, malformed events and matches dropped, counts), the character coercions and story/event/character re-ids of 2.9
  with their fixtures, atomic write leaves no temp file, data-dir lock refusal (second process), list ordering and stat
  cache; `Prefs.update` from 8 threads at once loses no change.
- `test_ops.py`, `test_undo.py`: every op of 5.4.2 including materialization (both guards; an op then an enqueue on
  `example` from one client, sent from two threads, make one project), `resolve_or_materialize` with a failing `check`
  stores nothing, staleness rules 1-5 for `save_beat` and rules 1-4 for `delete_beat` (5.5) and `matchSkipped`,
  `fix_omitted`, undo outcomes `all`/`part`/`none`/`empty` with interleaved changes from a second client and from a job
  write, the `ficIds` rules, the 20-step limit, `open=1`/create/import dropping the client's stacks; undo of an add or
  copy after its analysis or comparison landed (removed, `all`, its jobs cancelled) and blocked by a title changed
  since; undo of a removal after the original was analysed again (stale comparison, no score) and of a text edit after
  its re-analysis (`textEdited > analyzedAt`); in `test_undo.py` `JobWrites` and the rules of 5.5 steps 2 and 6 with
  and without it (a hand edit of `an` or `al` keeps an add; a text entry carries `edited`; the text an analysis was
  made from, or its time when unknown, decides the hint); in `test_jobrun.py` the same with real quick and model
  jobs: an analysis still running at undo time, an add undone after its re-analysed text edit was undone (also when
  that analysis landed after the edit's undo), an edit made while an analysis of the old text ran, an edit and its
  edit back each analysed (two `all`, no hint), a beat or match edited by another client keeping an add, and an add
  removed once that edit was undone.
- `test_payload.py`: view of the example equals fixture values (scores of `core_example_scores.json` with `div` ids),
  `words`/`chars`/`hasText`, no `text` key anywhere.
- `test_queue.py`, `test_jobrun.py`: queue.md 18 list in full, with fake providers (a `call_model` stub) and the quick
  engine; plus P18 note, startup recovery, shutdown storing running jobs as queued, `jobs.json` round trip with `cp`;
  a job whose body returns after a late cancel is `done`; a job that returns while stopping records `done`, one that
  raises while stopping stays `queued`; `persist()` from two threads never writes an older snapshot over a newer one,
  and the queue lock is not held during the file write (a slow `atomic_write` stub does not block `snapshot()`);
  `seq` grows across `jobs` and `progress` payloads; an enqueue refused on `example` stores no project.

### 11.2 API tests (WP6)

`tests/api/conftest.py` starts, per module: the mock Claude API and mock Ollama (11.4) on free ports, a temp folder with
the `.env` of server.md 15.2 and an empty data folder, and the server as a subprocess `python -m canon_beat_mapper
serve --port <free> --env <file> --data <dir>` with an environment stripped of `ANTHROPIC_*`, `OLLAMA_*`, `PORT`,
`HOST`, `ALLOWED_HOSTS`, `CBM_DATA_DIR`, and with `ANTHROPIC_CONFIG_DIR` and `HOME` pointed at empty temp folders. Proxy variables are removed too (`http_proxy`,
`https_proxy`, `all_proxy`, `no_proxy` and their upper-case forms), and `NO_PROXY=127.0.0.1,localhost,::1` is set,
for the server subprocess and, through `tests/conftest.py`, for the test process itself: httpx (used by the SDK) and
`urllib` follow `HTTP_PROXY`/`ALL_PROXY` and do not skip localhost on their own. Test HTTP clients use `http.client`,
which ignores proxy variables. The server runs with `CBM_TEST=1 CBM_LOCKCHECK=1` (3.7). It polls `GET /api/config`
every 100 ms (15 s deadline) and stops the server with SIGTERM.

- `test_server_port.py`: the 19 tests of server.md 15.3 in order, with the 400 code `invalid` instead of `bad_request`,
  `/api/models?engine=` alongside `?provider=`, and `/server.mjs` replaced by `/canon_beat_mapper/server.py` and
  `/.env` (both 404). Test 7 (9 MiB prompt -> 413 `too_large`) is run with both `http.client` and
  `urllib.request`, and both must receive the 413 JSON (5.1: the body is drained first). Added: a 70 MiB import gets
  413 with `The request body is larger than 64 MB.`; a POST with a small JSON body to `/api/nope` gets the 404 JSON
  with `Connection: close`, and a GET `/api/config` sent next through the same `http.client.HTTPConnection` (which
  reconnects after a close) gets a normal 200 JSON answer, never a `501`/`400` HTML page made from the leftover body
  (5.1 early-answer rule); the same for a 403 (missing `x-cbm`) and a 405; a raw socket test sends the POST and the
  GET back to back on one connection and reads exactly one answer before the close. No credentials in production form: a second server started
  with `HOME` set to an empty folder and no `ANTHROPIC_CONFIG_DIR`, no key and the real Claude base URL replaced by the
  mock: `GET /api/config?probe=1` shows `anthropic.ready: false` with the NO_KEY text, and an `api` job fails with
  `errCode: 'no_key'` (skipped without the `anthropic` package).
- `test_projects_api.py`: create, list, get, text, every op through HTTP, example materialization (two requests from one
  client make one project; two clients make two), undo per client, undo of a copy after its quick comparison landed
  and of an add after its re-analysed text edit was undone (5.5 step 2), import (all rules, 64 MiB limit), delete (jobs
  cancelled, later job write fails `gone`, file not re-created), fanfics list, exports (bytes equal
  `exports.build_export` for the same inputs; `not_analysed`; example; `X-CBM-Width`/`X-CBM-Height` equal the root
  `<svg>` attributes at zoom 0.5, 1 and 12), guards on the new routes (missing `x-cbm` on `/api/events` is 403), the
  import fixtures of 2.9 (bad characters data, unsafe ids) answer 200 and their exports answer 200, `open=1` clears
  undo, enqueue and bulk on `example` after an op from the same client reuse its project, a refused enqueue on
  `example` (`compare` of the original) leaves the project list empty; every op answer's `rev` is strictly above the
  `rev` of the `project` event sent before it and equal to the one sent for it (the server half of the out-of-order
  rule of 8.4; the page half is the browser test of 11.5).
- `test_jobs_api.py`: enqueue refusals and toasts data, dedup, bulk counts, commands, pause/conc, a quick job end to end
  (`jobs`, `progress`, `project`, `jobEnded` events), an Ollama job against the mock with fake-LLM replies, cancel of a
  running Ollama job aborts the mock request within 5 s (server.md test 17 at job level), `OLLAMA_CONCURRENCY=1` shows
  `Waiting for Ollama: 1 request ahead` on the second job (test 18 at job level), restart recovery: SIGTERM during a
  multi-part analysis, restart, the job resumes with `Resuming…` and fewer provider calls.
- `test_events_api.py`: first lines `hello`, `config`, `projects`, `jobs`; `project` events carry `changed` and `by`
  (and `job`, `jobKind` for job writes); ping after 15 s (patched interval via `CBM_TEST_PING_S` read only when
  `CBM_TEST=1`); a second stream with the same client closes the first; while a quick job runs, ten streams connect and
  each sees `jobs.seq` and `progress.seq` strictly increasing after its own snapshot, and no event published after
  `hello` is missing (compare with a stream that was open the whole time); SIGTERM with a stalled mock Claude job and
  an open stream: the process exits within 3 s with code 0.
- `test_cli.py`: help texts, `list`, `export` (file bytes equal the route's), `import` refusal while a server holds the
  lock, `import` success, exit codes.

### 11.3 Parity tests and frozen goldens

Goldens are produced once from fix3 at the freeze commit with the harness scripts in `spec/` (run by WP1b with Node
outside the repository) and copied into `tests/golden/`. `tests/golden/SOURCE.md` records the fix3 commit hash, the date,
the command for each file, and the gate result below. The harness loaders slice index.html by line ranges: WP1b updates
those ranges to the freeze commit before generating. Goldens are never regenerated by tests.

**Freeze gate.** Goldens that depend on a review fix are frozen only from fix3 code that contains it. Before generating,
WP1b runs these checks on the candidate commit and records each result in `SOURCE.md`:

| Fix | Check on the candidate fix3 commit | Goldens that depend on it |
|---|---|---|
| P15 | `engLimits` takes the text and scales by a characters-per-token value with a CJK count (2.6 `chars_per_token`); `grep -n 'engLimits' index.html` shows a text argument at every call site | `llm/golden.json` (`engLimits`, `splitText` with CJK texts) |
| P17 | `grep -c 'Beat matches came back for only some events' index.html` is at least 1 (the re-ask of 2.6) | `llm/golden.json` (windowed align cases) |
| P18 | `llmExtract` no longer throws `No beats came back for part` and records gaps (`grep -n 'gaps' index.html` inside `llmExtract`), and the job note of 4.9 exists | `llm/golden.json` call sequence; `test_jobrun.py` note text |
| P23 | the HTML export has the `.prt` print figure of 9.2 (`grep -c 'class="prt"' index.html` is at least 1) | `exports/golden-exports.json` (zoomed html) |

If a check fails, WP1b has two choices, and records which in `SOURCE.md`: (a) wait for fix3; or (b) generate the goldens
from a copy of the candidate index.html with the fix applied as specified in this document (2.6 for P15/P17/P18, 9.2 for
P23), keeping the patched file and its diff next to `SOURCE.md`. With (b) the dependency stays open in 13.3 until fix3
lands the fix; when it lands in a different form, WP1b regenerates the affected golden from fix3 and the owning package
follows fix3's form. Goldens that depend on no review fix (quickscore, map, tabs, core, jscompat) are frozen at once.
P19-P22 are page-only and have no golden: they are checked by the browser tests of 8.9. P16 needs nothing (13.3).

| Golden file (in `tests/golden/`) | Made by | Checked by | Compares |
|---|---|---|---|
| `quickscore/golden_seed1.json`, `quickscore/cases_seed1.json` | `quickscore_harness/run_js.mjs`, `run_pairs.mjs` | `test_quick.py`, `test_scoring.py` | `quick_extract`, `quick_align`, `score_fic` outputs (JSON-equal; numbers bit-equal) |
| `map/golden-map.json`, `map/golden-chrome.json`, `map/overpass-metrics.json` | `map-harness/replay.mjs`, `chrome-golden.py` | `test_mapsvg.py` | export SVG strings, W, H for the 19 scenarios (fake measure); `TableMeasure` widths against Chrome |
| `exports/golden-exports.json` | `exports-harness/golden.mjs` | `test_exports.py` | csv, md, html, svg, json bytes for 34 scenarios (date `12/8/2026`); after P23 includes zoomed html |
| `llm/golden.json`, `llm/sch.json` | `llm-harness/golden.mjs`, `edge.mjs` | `test_llm.py` | `engLimits` (with P15: also CJK texts), `splitText`, every prompt, `parseLoose`, extract and align single/multi/windowed with scripted replies (P17 cases), `cleanAn`/`cleanAl` edge cases, the call sequence |
| `core/core_example_makeSample.json`, `core/core_example_serialized.json`, `core/core_example_scores.json` | spec fixtures | `test_example.py`, `test_payload.py` | `make_sample()`, `serialize`, scores |
| `jscompat/stringify.json` (new) | a short Node script added to `spec/` by WP1b | `test_jscompat.py` | `JSON.stringify` and `Number#toString` outputs for the value table, including `1e21`, `-1e21`, `1.5e300`, `5e-7`, `-0`, `NaN`, `Infinity` |
| `llm/listing.json` (new) | a short Node script in `llm-harness/` (WP1b) | `test_llm.py` | `evListLine` and `listing` with `ep`, `cp`, `compact`, `from`, `to` over the example analyses; `extractPrompt` with `part` and `deep` |
| `strings/fix3-literals.json`, `strings/fates.json` (new) | WP1b's string-extraction script (10.3) | `test_strings.py` | every user-visible literal of fix3 index.html and server.mjs with its fate (unchanged, changed, removed) |
| `constants/shared.json` (new) | a short Node script (WP1b) that evaluates the fix3 constants | `test_shared_constants.py` | the D25 constants (2.1) in Python and in `web/app/base.js` equal fix3's |
| `tabs/golden-tabs.json` | `tabs-harness/golden.mjs` | `tests/browser/test_views.py` (optional) | view.js tab HTML for 28 scenarios, with the documented differences (B1-B3, W1-W3 of 8.8 `tabSources`, `div` id) |
| `report/*` (new, not from fix3) | the port: `python -m tests.test_report_golden --regen`, checked by eye (REPORT.md 8) | `test_report_golden.py`, `test_report_data.py` | the comparison report of the example (9.5) |

Allowed deviations in parity checks (D24): NaN `motiveSim` compares as `null`; a surrogate pair cut by truncation loses
its dangling half. Any other difference fails the test.

### 11.4 Mock servers (WP3, `tests/mocks/`)

Python ports of `test/mock-anthropic.mjs`, `test/mock-ollama.mjs` and `test/fake-llm.mjs` with the behaviour of
server.md 16.1-16.3 (routes, auth, SSE and NDJSON shapes, delays, `failNext`, special model names, `last()`,
`requests()`, `aborted`/`finished` flags). Each is a `ThreadingHTTPServer` in a thread:
`start_mock_anthropic(port=0, delay_ms=0) -> Mock` and `start_mock_ollama(port=0, delay_ms=0) -> Mock` with
`.url, .port, .last(), .requests(), .set_delay(ms), .fail_next(status, times=1), .close()`, plus the options the cancel
and retry tests of 11.1 need (new; the Node mocks have none of them): `.set_stall(after: int, seconds: float)` (send
`after` stream deltas or NDJSON lines, flush, then send nothing for `seconds` before the rest), `.set_header_delay(
seconds)` (read the request, then wait before sending the status line), `.count(path) -> int` (requests seen per path,
so a test can see one retry), and per-request `aborted` (the client closed the socket before the reply ended, seen as
a write error or EOF on the socket within 0.1 s, checked by a reader thread while stalled). Each mock thread handles a
stalled request without blocking other requests (`ThreadingHTTPServer`, `daemon_threads = True`). The mocks are bound
to `127.0.0.1` and tests reach them with the proxy variables removed (11.2). Both also run standalone:
`python -m tests.mocks.mock_anthropic --port N --delay MS` (prints `Mock Claude API listening on <url>. Use
ANTHROPIC_BASE_URL=<url> and ANTHROPIC_API_KEY=test-key`) and `python -m tests.mocks.mock_ollama` (defaults port 11434,
delay 30). `fake_llm.fake_reply(prompt)` is the dispatcher of server.md 16.3 (JS `Math.round` via `js_round`).

### 11.5 Optional browser tests (WP7, WP8)

`tests/browser/conftest.py` skips the whole folder when `playwright` cannot be imported or no browser is installed. It
starts the server with the mocks (as 11.2). `test_smoke.py`: load the page; the example renders; add a fanfic with
quick analysis and see its lane; edit a beat; undo; copy a fanfic from another project, wait for its comparison, and
Undo removes it with `Undone.`; add a fanfic, edit its text with a quick analysis, and three Undos take back the
edit, the add and a rename, each with `Undone.`; open a second tab and see the change arrive; delete the project;
the start message on a closed port; the P20-P22 cases of 8.9 (P19 is in `test_views.py`); the dialog pid checks of 8.3 (a background job
finishing while the story dialog is open does not refuse the save; deleting the project in a second tab does, with
today's toast). Out-of-order answers (8.4 rules): Playwright's `page.route` holds the event-triggered
`GET /api/projects/{pid}` for 1 s while the tab's own `rename` op answers at once; after both arrive the title shown
is the new one, `P.rev` equals the op answer's `rev`, and the undo button is enabled; the same with the op answer held
instead of the GET. `test_views.py`: inject the golden-tabs scenarios into the page and compare the tab HTML; the P19 case of 8.9.

### 11.6 Merge gate

Before merge: (1) every unit, parity and API test passes on Linux with Python 3.10 and 3.13, with and without the
`anthropic` package installed (without it, Claude API tests are skipped and the `NO_SDK` texts are asserted); (2) the
browser tests, including the P19-P22 and out-of-order cases, pass on at least one developer machine with Playwright
(recorded in the pull request); (2b) WP1b is done: every golden is frozen per the gate of 11.3, and 13.3 lists what is
still open; (3) no file of the
Node version remains; (4) `python -m canon_beat_mapper --help` and a manual run against a real Ollama or Claude key are
noted in the pull request when available.

---------------------------------------------------------------------------------------------------------------------

## 12. Work packages

Eight packages. Each file has exactly one owner (the table in 1.2). WP1a lands first; WP2-WP4, WP7-WP8 and WP1b then
run in parallel; WP5 and WP6 start in parallel against the interfaces of section 2 and finish last. Nothing waits for
the fix3 freeze except WP1b, and the merge waits for WP1b (11.6). A package may add private
helpers inside its own files only; a change to a shared interface (section 2, 5, 6, 7) is agreed with the owners of
every package that uses it and recorded in this document.

### WP1 Foundation (first), in two stages

WP1 owns its files in both stages; the stages only order the work.

**WP1a: code (lands first; unblocks WP2-WP8).**

- Files: `pyproject.toml`, `requirements.txt`, `.gitignore`, `canon_beat_mapper/__init__.py`, `jscompat.py`,
  `model.py`, `errors.py`, `example.py`, `data/example.json`, `tests/__init__.py`, `tests/conftest.py`,
  `tests/test_jscompat.py`, `tests/test_model.py`, `tests/test_errors.py`, `tests/test_example.py`.
- Inputs: 2.1-2.4; `quickscore_ref.py`, `map_ref.py`, `exports_ref.py` (helpers), the spec fixtures, fix3 `errMsg`.
- Interfaces provided: everything in 2.1-2.4; fixtures `golden(name) -> parsed JSON` (skips the test with
  `golden not frozen yet: <name>` while the file is missing), `tmp_data` (empty data folder), `client_id`.
- Done when: its tests pass (a test whose golden WP1b has not made yet skips through the `golden` fixture); the
  package imports with no third-party module. The spec fixtures and harness outputs already in `spec/` (`core/`,
  `quickscore/`, `map/`, `exports/`, `llm/`, `tabs/`) are copied into `tests/golden/` as provisional goldens so WP2-WP4
  can test at once; `SOURCE.md` marks them provisional.

**WP1b: frozen goldens (runs beside the other packages; required before merge).**

- Files: `tests/golden/**` (with `SOURCE.md`), the extraction scripts kept in `spec/` (outside the repository).
- Inputs: 11.3 (freeze gate), 10.3 (string list), the harnesses.
- Done when: every golden of 11.3 is frozen per the gate and recorded in `SOURCE.md`, including
  `strings/fix3-literals.json`, `strings/fates.json`, `llm/listing.json`, `constants/shared.json` and
  `jscompat/stringify.json`; the open dependencies of 13.3 are listed there with their state. A golden that changes
  when frozen (it differed from the provisional copy) is reported to the owning package, which fixes its code.

### WP2 Deterministic engines and exports

- Files: `quick.py`, `scoring.py`, `textmeasure.py`, `mapsvg.py`, `exports.py`, `data/overpass-metrics.json`,
  `tests/test_quick.py`, `tests/test_scoring.py`, `tests/test_mapsvg.py`, `tests/test_exports.py`.
- Inputs: 2.5, 9.1-9.2; quickscore.md, map.md, exports.md; the three reference ports (move them in, replacing their
  private helpers with `jscompat`); P23.
- Interfaces: 2.5 (`build_export` uses `normalize.serialize` from WP4: until it lands, tests use the reference
  `serialize`; the function contract is storage.md 2.1-2.2).
- Tests: parity against `quickscore/`, `map/`, `exports/`, `core/` goldens; P23 figure for zoom > 1 and none for
  zoom <= 1; `local_date_text`.

### WP3 Engines: settings, providers, LLM pipeline, mocks

- Files: `settings.py`, `engines.py`, `llm.py`, `providers/__init__.py`, `providers/semaphore.py`,
  `providers/anthropic.py`, `providers/ollama.py`, `data/env.example`, `.env.example`, `tests/mocks/*`,
  `tests/test_settings.py`, `tests/test_llm.py`, `tests/test_providers.py`, `tests/test_engines.py`.
- Inputs: 2.6-2.8, 5.6, 11.4; llm.md, server.md 3-5, 7-12, 16; P15, P17, P18 (pipeline part).
- Interfaces: `Settings`, `Engines`, `call_model`, `run_provider`, `llm_extract`, `llm_align`, `eng_limits`; the
  `JobCtx` protocol it consumes (2.10) is fixed here and implemented by WP5. `Engines` needs `store.Prefs` (WP4):
  use a dict-backed stand-in until it lands.
- Tests: settings parser/writer/precedence; llm goldens; providers and probes against the mocks, with and without the
  `anthropic` package (`sdk_available` patched); `config_payload` shape; engine states and defaults table.

### WP4 Storage, operations, undo, payload

- Files: `normalize.py`, `store.py`, `undo.py`, `ops.py`, `payload.py`, `tests/test_normalize.py`,
  `tests/test_store.py`, `tests/test_ops.py`, `tests/test_undo.py`, `tests/test_payload.py`.
- Inputs: 2.9, 3, 5.4, 5.5, 7; storage.md, core.md 4, 6, 7; dialogs.md 5; fix3 `saveBeat`, `deleteBeat`, `fixOmitted`,
  `beatDlgStale`, `copyFromOther`, `submitStory`.
- Interfaces: `DataDir`, `ProjectStore`, `Prefs`, `UndoStore`, `Ops`, `project_view`, `answer`, `fanfics`. `Ops`
  calls `queue.enqueue` and `queue.cancel_where` (WP5) and `engines.default_engine/default_model` (WP3) through the
  signatures of 2.8 and 2.10; tests use stubs. `payload.project_view` calls WP2's `scoring.compute_all` and
  `scoring.verdict_for` (2.5): until WP2 lands, WP4 imports them from the reference port `quickscore_ref.py` through a
  two-line shim in its test conftest (`tests/test_payload.py` only), and `test_payload.py` checks the scores against
  `core_example_scores.json` either way.
- Tests: 11.1 lists.

### WP5 Job queue

- Files: `queue.py`, `jobrun.py`, `tests/test_queue.py`, `tests/test_jobrun.py`.
- Inputs: 2.10, 4; queue.md; llm.md 2; fix3 2331-2652; P18 (note part).
- Interfaces: `JobQueue`, `JobCtx`, `run_job`. Uses `ProjectStore.update` (WP4), `call_model`/`llm_*`/`quick_*` (WP3,
  WP2), `EventHub.publish/coalesce` (WP6; tests use a recording stub with the same methods).
- Tests: queue.md 18 in full; recovery and shutdown; JobView never has `cp`; events emitted per 4.14.

### WP6 HTTP server, events, app, CLI, README

- Files: `server.py`, `api.py`, `events.py`, `app.py`, `cli.py`, `__main__.py`, `README.md`, `tests/api/*`,
  `tests/test_cli.py`.
- Inputs: 2.11, 3.7 (lock rules and the `CBM_LOCKCHECK` checker), 5 (with the body-drain and early-answer rules of
  5.1), 6 (prelude, `seq`), 9.3-9.4, 10 (Python strings); server.md 3, 6, 15, 17.
- Interfaces: the HTTP contract of sections 5 and 6, implemented by calling WP2-WP5 modules; the `Scheduler` (2.11)
  that the hub (coalescing, client janitor) and WP3 (probe refresh, settings `on_change` work) use through its
  `call_later`/`every` signatures (WP3 tests use a manual stand-in that runs callbacks on demand); the thread and
  signal layout of 2.11 and 4.12.
- Tests: 11.2.

### WP7 Page: shell, network, state and wiring

- Files: `web/index.html`, `web/app/base.js`, `web/app/net.js`, `web/app/main.js`, `tests/browser/conftest.py`,
  `tests/browser/test_smoke.py`, `tests/test_shared_constants.py`, `tests/test_strings.py`.
- Inputs: 8 (all), 10 (page strings for its files), 5, 6, 7; fix3 index.html lines 1-456, 458-503, 789-800, 1002-1210,
  2331-2340, 2573-2652, 3236-3414; exports.md 3-4; core.md 7-8.
- Interfaces provided to WP8 (globals): state of 8.2; `api`, `send`, `idle`, `op(name, args, {busy, pid})`,
  `sendJob(kind, sid, {eng, model, deep, remember, quiet, pid})`, `jobCmd(cmd, id)`, `setQueue({paused, conc})`,
  `applyAnswer`, `openProject`, `deleteProject`, `importProject`, `exportFile(kind) -> Promise<{blob, name, w, h}>`
  (`w`/`h` from `X-CBM-Width`/`X-CBM-Height`; `'png'` fetches the svg kind under the PNG's name; rejects with the
  `api()` error object), `setStatus`; as built also `createProject(args, {busy})`, `sendBulk(which, {pid})`,
  `jobFollow`, `jobToast`, `setCfg`, `restStatus`, `probeServer`, `pidFor`, `lsDel`, `TAB_NAMES`. `op`, `sendJob`,
  `sendBulk` and `createProject` apply the answer and show the 8.3 error toasts themselves (`sendFailed`) and resolve
  `{ok, data}` or `{ok: false, code, message}`. Uses from WP8: `render`, `renderProjSel`, `scheduleJobsUi`, `toast`, `confirmBox`, `updEngineUi`,
  `updEngStatus`, `openStoryDlg`, `openBeatDlg`, `openRunDlg`, `openEngDlg`, `openJobs`, `zoomTo`, `zoomStep`,
  `revealSel`.
- Review fixes: P20, P21, P22 (8.9); the pid checks of 8.3 for `submitStory`, `copyFromOther`, `deleteProject` and
  the enqueue paths; the `applyAnswer`/`applyView`/`fetchOpen` rev rules of 8.3-8.4; the page `SRV` of 8.2 and the
  localStorage migration of 8.7.
- Tests: 11.5 smoke test (with the P20-P22 and out-of-order cases), `test_shared_constants.py`, `test_strings.py`.

### WP8 Page: views and dialogs

- Files: `web/app/view.js`, `web/app/dialogs.js`, `tests/browser/test_views.py`.
- Inputs: 8.1, 8.5, 8.6, 8.8 (view.js and dialogs.js rows), 10 (page strings for its files); tabs.md, map.md 6,
  dialogs.md 2-4 and 6-8, queue.md 13; fix3 index.html 1834-2297 and 2653-3235 (display and dialog functions).
- Interfaces: the WP7 globals above; provides the functions WP7 uses.
- Review fixes: P19 (8.9); W3 (`engNote` while `SRV.cfg` is null, 8.8); `#jpNote` text (set by `renderJobsUi`; WP8
  only, the markup in `index.html` keeps an empty element).
- Tests: `test_views.py` (optional), which also holds the P19 browser case of 8.9 (WP8 owns the view code it checks).

---------------------------------------------------------------------------------------------------------------------

## 13. Exceptions to the decisions, and open risks

### 13.1 Exceptions and clarifications

| # | Decision | What this design does instead or in addition | Why | Smallest change to the decision |
|---|---|---|---|---|
| E1 | D7, D12 (fingerprints) | `anFp` is a fingerprint of the analysis version (`analyzedAt` and `engine`), not of the `an` content. `alFp` is a content fingerprint. A changed `alFp` does not refuse `save_beat`: the beat is saved and only its match is skipped (`matchSkipped`, toast), as fix3 does. | A content `anFp` changes when another tab edits any other beat, which would bring back P9, which D12 says must be fixed. Refusing on `alFp` would drop the user's typed edits, which P10's fix avoids. Both behaviours are fix3's. | D12: "refuse with 409 stale when the story or original was analysed again, or the beat or chosen match is gone; a changed comparison only skips the match." |
| E2 | D16 (urllib for Ollama) | Ollama calls use stdlib `http.client`, not `urllib.request`. | A cancel must close the socket while a streamed reply is read, and the idle timeout must cover every read; `urllib`'s opener hides the connection. `urllib` also applies `HTTP_PROXY` settings to the Ollama host, which Node's `fetch` never did. | D16: "standard library only (`http.client` for Ollama)". |
| E3 | D26 (`web/index.html` is the page) | The page is `web/index.html` plus five scripts in `web/app/`, served from a fixed allow-list. | Two implementers can own the page in parallel without sharing a file; the CSP already allows same-origin scripts. | D26: "web/index.html and web/app/*.js are the page". |
| E4 | D11 (undo records whole story records) | Whole story records only for stories added or removed; for a story present before and after, one entry per changed field. | With whole records, any job result on a story (an analysis landing) would block the undo of a title edit on it. Per-field entries match today's per-field merge (`rebaseUndo`) and D11's "for each field the op touched". | D11: "whole story records for added and removed stories; changed stories field by field". |
| E5 | D6 (route set) | Additions: `GET /api/projects`, `GET /api/projects/{pid}`, `GET /api/jobs`, `POST /api/jobs/{id}/now` ("Retry now"), `POST /api/llm` (diagnostic, used by the ported tests), the five static script paths. Bulk answers add `ids`; enqueue and bulk answers add `project` after a materialization; ops may add `job`/`jobError`. | The page needs to load a project and the queue state, retry a waiting job now, and know which jobs it queued (for `jobEnded` toasts, D5). | none needed if D6 is read as "at least". |
| E6 | D10, D11 (connection while hidden) | A tab hidden for 2 minutes closes its event stream and reopens it (with resync) when shown. Its undo history then expires 10 minutes after the close. | Browsers allow about 6 HTTP/1.1 connections per host; each open tab holds one for its stream, so many open tabs would stall requests. | D11: "dropped when the client's event stream has been closed for 10 minutes (a hidden tab closes its stream after 2 minutes)". |
| E7 | D4 (codes) | Extra codes: `title_required`, `text_required`, `notext`/`noorig`/`nofic` (409), `method_not_allowed`, `internal`, `write_failed`, `read_failed`. HTTP 400 validation errors use `invalid` everywhere, also in the ported settings tests that expected `bad_request`. | Dialog focus needs the two field codes; the enqueue refusals keep their queue codes; the rest come from server.mjs. | none needed ("plus"). |
| E8 | D13 (banner text) | Singular form for one project: `1 project from the browser version is stored in this browser.` | Grammar. | none. |
| E9 | queue.md 11 within D17 | Progress-only job changes are not written to `jobs.json` on their own. | One file holds every checkpoint; a running job restarts from its checkpoint anyway. | none (D17 does not set write points). |
| E10 | D2 (`make_sample` identical to the JS) | `make_sample()` returns the serialized form (`core_example_serialized.json`: every `storyBody` key, `model: null`, `textEdited: null`, `al: null` on the original, no `sample` key), not the raw `makeSample()` object (2.4). | The raw form exists in fix3 only in memory; fix3 itself stores the serialized form when the example is materialized, and no display rule tells `undefined` from `null` for these keys. One canonical form means one code path for the example and stored projects. `test_example.py` proves the two fixtures are the same project. | D2: "identical to the JS example after `serialize`". |
| E11 | dialogs.md (spec classification, not a D rule) | `readFile` and `loadIntoText` (file picker and drop decoding in the story dialog) stay in the page; only the decoded text is sent. | The browser owns the `File` object; sending raw bytes to Python would need a new upload route and the same decoding rules on both sides for no user gain. D1 (Python does the work) covers analysis, storage and exports, not reading a file the user picked in the browser. | none (D1 read as "the work on project data"). |
| E12 | D8 (prefs in Python) and D6 (routes) | Route 6 `POST /api/prefs` takes `{client, engine?, model?, models?}`: `models` (a map) is added so the one-time localStorage migration of 8.7 can send both stored model names in one request. Undo stacks are dropped on open/create/import (`open=1`, 5.5). | The migration needs to send what fix3 kept in `cbm:engine`/`cbm:model:*`; dropping undo on open keeps fix3's behaviour (it clears its stack on every switch). | none needed (both read D6/D11 as "at least"). |
| E13 | D11 (undo restores a field only while it equals the step's after-value) | An added story (add or copy) is removed while only jobs changed it since: `engine`, `model`, `analyzedAt`, and `an`/`al` where they are what a job stored (`JobWrites`, in memory); `textEdited` is not compared (it dates the text, which is). A changed title, author, text or role, or a beat or match edited by hand in any tab, still keeps it. Live jobs of a story the undo removed are cancelled. `textEdited` follows the text's entry instead of having its own. Data an undo puts back is marked when a newer analysis superseded it: a restored comparison made against an earlier analysis of the original gets `stale`; a restored text whose story was analysed again from another text gets a `textEdited` after that analysis, else its `textEdited` from before the edit (5.5 steps 2 and 6). | Job results are not undo steps, so by the plain rule the add's own analysis or comparison blocked its undo (outcome `none`, step used up), and the next Undo then reverted an older unrelated edit. Restoring old data next to a newer analysis showed comparisons and analyses as current that no longer matched what they were made from. Telling a job's result from a hand edit keeps D11's rule that other tabs' changes are kept; knowing which text an analysis read avoids a false "edited after the last analysis". | D11: "...an added story is removed while only jobs changed it; what undo puts back is marked stale or edited when a newer analysis of other data has superseded it." |

No decision was found unworkable.

### 13.2 Open risks

1. **fix3 is still moving.** Line numbers in this document will drift, and P15/P17-P23 may land in a different form or
   not at all. Mitigation: the freeze gate of 11.3 (goldens that depend on a review fix are frozen only from code that
   has it, or from a recorded patched copy); 13.3 lists each open dependency with its test; logic follows fix3 at the
   freeze commit; WP owners re-read the named functions, not the line numbers.
2. **Browser connection limit** (E6). Six or more visible tabs on one host can still exhaust connections. Mitigation:
   the hidden-tab rule; the README says to use one or two tabs. A later fix is HTTP/2 or one shared stream per browser
   (BroadcastChannel), not planned.
3. **Thread-per-connection server.** Each event stream holds a thread. Fine for one user on one machine; not designed
   for many users.
4. **Large projects.** Every view recomputes scores and fingerprints and reads the file (texts up to 64 MiB). Expected
   to stay under 100 ms for normal projects; measure with a 20 MiB project in WP4 tests and add a stat-keyed view cache
   only if needed (D17 forbids caching project data, so such a cache must key on the file's stat).
5. **Undo granularity.** A job writing `an` or `al` into a story after a beat edit makes that edit's undo skip (`none` or
   `part`). This is the intended rule (D11) but users may read it as a failure. The toast texts name both causes
   (`changed since, in another tab or by an analysis or comparison`). An add or copy is undone in one step even after
   its analysis or comparison landed, unless its beats were edited by hand since (5.5 step 2, E13). Where fix3 takes
   a job result back as its own undo step (in the
   tab that runs the queue), undo here keeps the newer result and marks what it puts back (5.5 step 6): a fanfic put
   back after the original was analysed again shows a stale comparison ("Compare again"), and a text put back after a
   re-analysis of another text shows "The text was edited after the last analysis." with the newer beats, so one
   more re-analysis is needed to see the beats of the restored text. `JobWrites` is in memory: after a restart the
   undo stacks are gone too, so nothing relies on it across one.
6. **anthropic SDK details.** The review established for SDK 2.18 with httpx2 that `stream.close()` from another thread
   does not wake a blocked read (so the closer shuts the socket down first, 2.7), that `max_retries` is not a per-call
   argument (so `with_options(max_retries=1)` is used), and that the no-credentials case raises either
   `CredentialsError` or a `TypeError` (2.7). Still to verify in WP3 tests against the real package: the path to the
   socket (`response.extensions['network_stream'].get_extra_info('socket')`; if it is missing, the closer falls back to
   `stream.close()` and logs the 10.2 line once), the fallback beta call (`betas=[...]`, `fallbacks='default'`) and the
   `capabilities.effort` field names (the mock checks headers and bodies). A later SDK may move any of these; the
   pinned range `>=2.18,<3` limits that.
7. **Windows.** File locks (`msvcrt`), `os.replace` on open files, no SIGTERM (Ctrl+C only), dual-stack binding. CI runs
   on Linux only; Windows is best effort and listed in the README.
8. **Clock.** `retryAt` and `now` are wall-clock ms; a system clock change moves retry times. Same as today.
9. **Event queue overflow** (1000 lines) closes a slow stream; the page resyncs. Rare at local speeds.
10. **Two tabs editing the example** each make their own project (as today, core.md 4.4). Guard (b) only joins requests
    of the same client.
11. **`/api/llm` stays** as a route that spends API credit; it has the same guards as every route and is documented as
    diagnostic.
12. **IndexedDB migration** depends on the browser profile and origin: the Python page must be opened at the same origin
    (scheme, host, port) the browser version used, usually `http://localhost:8787` or `http://127.0.0.1:8787`, which are
    different origins. The README tells users to open the address they used before, and to use Save file / Open file
    otherwise.

### 13.3 Open dependencies on fix3 (state on 2026-12-09: fix3 3e0c07b has P17; the others are not in fix3)

| Fix | Specified in | Until fix3 has it | Test that proves the port has it |
|---|---|---|---|
| P15 (CJK-aware `engLimits`) | 2.6 `chars_per_token`, `eng_limits` | `llm/golden.json` engLimits/splitText rows for CJK texts are made from the patched copy (11.3 gate, choice b) or wait | `test_llm.py`: CJK text gets a smaller part size; non-CJK limits unchanged (golden) |
| P17 (re-ask on a partial windowed match) | 2.6 `ask()` | windowed align goldens from the patched copy or wait | `test_llm.py`: scripted replies with a short window give two calls and the better reply; the P17 sub-status text |
| P18 (empty part becomes a note, not a failure) | 2.6 `llm_extract`, 4.9 note | call-sequence goldens from the patched copy or wait | `test_llm.py`: a part with no events twice records `cp['gaps']`; `test_jobrun.py`: the job is `done` with the note of 10.2 |
| P19 (hidden lane does not dim the map) | 8.9 | no golden; the page code of 8.9 | `tests/browser/test_views.py` P19 case |
| P20 (zoom anchor only when the focused beat is in view) | 8.9 | no golden | `tests/browser/test_smoke.py` P20 case |
| P21 (focus ring on a hidden-beat notch) | 8.9 | no golden | `tests/browser/test_smoke.py` P21 case |
| P22 (`0` keeps the focused beat in view) | 8.9 | no golden | `tests/browser/test_smoke.py` P22 case |
| P23 (print figure in the HTML report) | 9.2 | `exports/golden-exports.json` zoomed html from the patched copy or wait | `test_exports.py`: zoom 2 export has the `.prt` figure at 1280 px; zoom <= 1 output equal to the golden |
| P16 (Node `MaxListeners` warning) | n/a | nothing: Python's `/api/llm` watcher has no listener limit | none needed |

When fix3 lands one of these in a different form, the owning package follows fix3's form, WP1b regenerates the goldens
it affects, and this table and the section named in the second column are updated.

---------------------------------------------------------------------------------------------------------------------

## Revision notes

Revision r2 (2026-12-09) answers the 42 problems the critics found in r1. fix3 was re-read for it (HEAD 40d84d2 plus the
working tree); new line references are marked "r2". Every problem below is resolved in the body; none was rejected. The
"Where" column names the sections to read.

| # | Sev. | Problem | What was done | Where |
|---|---|---|---|---|
| 1 | important | P19-P22 assumed to be in fix3; nothing specified them; goldens could lock bugs in | Each of P19-P22 is now specified in the page module that owns it, with code and a browser test per fix. A freeze gate stops goldens being frozen from code without P15/P17/P18/P23 (or records a patched copy). An open-dependency table lists each fix with its test. | Preamble, 8.9, 11.3, 13.3 |
| 2 | important | Page identity checks (`d.p !== P`, `P !== p0`, `P !== gp`) would fire after every applyView | New rule: the page captures `pidFor(P.id)` (and the sid) when a dialog or flow starts and compares pids, never `P` objects. A table lists each function (submitStory, copyFromOther, deleteProject, the enqueue `p0` check, queueall, beat dialog) with the old test, the new test and today's toast, unchanged. Fate rows say "edit: identity check -> pid check". | 8.3, 8.8, 10.1 |
| 3 | important | No rev ordering between op answers and event-triggered GETs | `applyAnswer` installs only `rev > P.rev` for the same pid; `applyView` without `force` likewise; `force` only for an explicit open, resync after `hello`, and after `projectGone`. Server-side API test that op answers and events carry ordered revs; browser test with held responses both ways. | 8.3, 8.4, 11.2, 11.5 |
| 4 | important | `SRV` removed but still read by many kept functions | A page-side `SRV = {on, cfg, models, at}` is kept in `base.js`, filled from `GET /api/config`, the `config` event and `/api/models`; each function that reads it has a fate row naming its source; the 60 s probe timer is dropped (the server pushes `config`). | 8.2, 8.4, 8.8 |
| 5 | important | Story dialog validation toasts dropped or contradicted | `submitStory` keeps both client checks and toasts (`Give it a title.`, `Paste or load the text to analyse.`); Python also validates (`title_required`, `text_required`) and the page maps them to the same strings and focus. 8.5 wording fixed; both strings listed as unchanged. | 8.3, 8.5, 10.1 |
| 6 | important | llm.py signatures did not match the JS | Signatures now follow the JS exactly: `extract_prompt(title, text, part, deep)`, `clean_an(raw, rng)`, `ev_list_line(an, e, i, ep, compact)`, `listing(an, ep, cp, compact, frm, to)`, `align_prompt(o, f, w)`, `clean_al(raw, oa, fa)` with `al['engine'] = ctx.eng` set by the caller, each with its fix3 line. New `llm/listing.json` golden covers the extra arguments. | 2.6, 11.3 |
| 7 | important | `normalize_import` left `al.chars`, `an.chars` and nested values unchecked | Rules added for `an.chars` (name, role, ids), `al.chars` (`o`/`f`, `status` a `CST` key, `kept`/`lost`/`added` lists of strings, `traitSim`/`motiveSim` finite numbers clamped to 0..1, else 0), event `chars`/`drivers`, `charMap`, `themes`, and `al.beats`; fixtures with bad data import with 200 and export without errors. | 2.9, 11.1, 11.2 |
| 8 | minor | Imported story and event ids not checked | Story, event and character ids failing `SAFE_ID` (which excludes `\|`, `/`, spaces) are re-issued with every reference remapped (`ficIds`, `originalId`, `al.beats`, matches, `al.chars`). | 2.9 |
| 9 | minor | `make_sample` form differed from the makeSample fixture | Stated that `make_sample()` returns the serialized form; tests compare it with the serialized fixture and prove the two fixtures are the same project; recorded as E10. | 2.4, 13.1 E10 |
| 10 | minor | When undo stacks are cleared | A client's stack for a project is dropped when that client opens a project (route 10 `open=1`), creates or imports one, as fix3 clears its stack on every switch; also on client expiry, project delete and restart. Opening the example also drops the client's example-map entry. | 5.5, 5.4.1, 13.1 E12 |
| 11 | minor | readFile/loadIntoText kept in the page without an exception | Recorded as E11 with the reason; fate row says so. | 8.8, 13.1 E11 |
| 12 | minor | Progress mapping dropped two sub-status texts | `call_model` maps the retry notice to `<message>; trying again in N s` (N = `max(1, round(waitMs/1000))`) and the queue notice to `Waiting for <who>: <reason>` / `Waiting for <who>…`, as fix3 1314-1317. Tested in `test_providers.py`. | 2.6, 2.7, 11.1 |
| 13 | minor | Strings table incomplete | Missing rows added (removed engine-dialog strings, `Could not delete it.`, `Untitled project`, the CLI strings, W3, the copy/submit dialog toasts). Completeness is now checked mechanically: WP1b extracts every user-visible literal of fix3 and server.mjs into a golden and `test_strings.py` fails on any literal that is neither still present nor listed as changed or removed. The full list is generated at the freeze commit, not by hand now, because fix3 is still changing. | 10.1-10.3, 11.3 |
| 14 | minor | Fate table missed listeners and secondary names | Rows added for the click/keydown/map/Enter-loop/`#pname`/BroadcastChannel listeners (`#jpPause` now reads `JQ.paused`), the `storage` listener (removed), `ZMAX`/`ZSTOPS`/`zAx`/`zRaf`/pinch/drag/`justDragged` (keep), `jobsUiBig`/`jobsSig` (keep), `saveChain`/`pendingSave`/`aiState` (remove), `AI_PART` (moves to `llm.py`). | 8.8 |
| 15 | minor | PNG needs W and H | The `svg` export answer carries `X-CBM-Width`/`X-CBM-Height` (the root's attribute text); the page passes them to `svgToPng`; API test checks they equal the root attributes. | 5.2, 9.3, 11.2 |
| 16 | minor | Shared constants not stated nor tested | 2.2 states which constants exist twice (D25) and that both copies keep today's values; `test_shared_constants.py` (WP7) compares the page copies with the Python values and a fix3 golden. | 2.2, 1.2, 11.3 |
| 17 | minor | Route error lists incomplete | Every route lists `invalid` client, `read_failed` on reads, `write_failed` on writes, 413 where a body is read, and the page's code table covers each code. | 5.2, 8.3 |
| 18 | minor | No migration of localStorage preferences | One-time migration after the first `hello`: `cbm:engine`, `cbm:model:*`, `cbm:qpaused`, `cbm:qconc` are sent when Python still has the default, then removed; route 6 accepts `models` for this (E12). | 8.7, 5.2, 13.1 E12 |
| 19 | minor | `delete_beat` staleness; `ui.sel` clearing narrower than fix3 | Rules 1-4 apply to `delete_beat` (rule 4 refuses a beat already gone; rule 5 is about the match, which a delete does not send); tests per rule and op. Selection clearing follows fix3 through `pendingSel` applied when the next view is installed. | 5.5, 8.4, 11.1 |
| 20 | important | `stream.close()` from another thread does not stop a Claude stream | The closer shuts the socket down (`network_stream` -> `socket.shutdown(SHUT_RDWR)`) and then closes the stream; the error is mapped to `cancelled` when the token is set; fallback and log line when the socket is not reachable; test with a stalling mock. | 2.7, 4.11, 10.2, 11.1, 11.4 |
| 21 | important | Cancel before the closer exists is lost | `CancelToken.on_cancel` calls the closer at once when already cancelled; providers re-check the token right after registering; semaphore waits and retry waits are cancellable; tests for each gap including delayed headers. | 2.7, 4.11, 11.1 |
| 22 | important | `max_retries` per call is not accepted by SDK 2.18 | Per-call `max_retries` removed; `retry1(client)` = cached `client.with_options(max_retries=1)` for the effort lookup and model list. Test counts one retry on a 500. | 2.7, 11.1 |
| 23 | important | 413 without reading the body breaks the client | As Node does, an over-limit body is drained (read and discarded, up to 1 GiB or 30 s) before the 413 is sent with `Connection: close`; past that cap the server closes without an answer. Tested with `http.client` and `urllib`. | 5.1, 11.2 |
| 24 | important | Early answers on keep-alive leave the body on the connection | One rule in `send_json`: an answer sent while a declared body is still unread (guard 403s, 404, 405, 410 bad pid, 400 missing client, early errors) first drains the body (same caps), then answers with `Connection: close`; answers after `read_body` keep the connection. Tests send a second request on the same connection. | 5.1, 11.2 |
| 25 | important | Enqueue/bulk materialization through a map `Ops` owns | Materialization is done by `Ops.resolve_or_materialize(pid, client, check)` in `api.py` before `queue.enqueue`/`bulk` get a real pid; the check runs on the in-memory example first, so the queue never sees `example`. | 2.9, 4.6, 4.7, 5.4.1 |
| 26 | important | Lock table incomplete; deadlock chains | All locks listed (settings, engines, semaphore, ops map, list cache, undo, hub, scheduler, token); six rules: leaf locks call nothing, `make()`/callbacks run on the scheduler thread with no lock, job write `fn` gets settings first, closers run outside the queue lock, `publish` only marks a full Conn dead. A lock-check debug mode runs in the API tests. | 3.7, 2.11, 4.8, 6.3 |
| 27 | important | Older view could overwrite a newer one | `fetchOpen` keeps one fetch in flight and refetches only while `seenRev > P.rev`; non-forced views with `rev <= P.rev` are dropped (worked example in the text). | 8.4 |
| 28 | important | Preamble said P19-P22 were in fix3 | Preamble corrected (none of P15, P17-P23 is in fix3 at HEAD 40d84d2 plus the working tree) and points to where each is specified; 8.1 no longer says fix3 carries them. | Preamble, 8.1, 8.9 |
| 29 | important | Server threads and signal handling unspecified | `serve_forever` runs on a daemon thread; the main thread waits on a stop event set by the signal handlers; `App.stop` on the main thread calls `server.shutdown()`, `queue.stop()`, closes streams, waits up to 2 s, then `os._exit(0)`; second signal exits 1. All background threads are daemons. The port is bound before `queue.start()`. | 2.11, 4.12, 9.4 |
| 30 | minor | A refused enqueue could still materialize the example | Checks run on the in-memory example; materialization happens only when they pass (25); "nothing is changed by a refusal" is now true; test that a refused enqueue leaves the project list empty. | 4.6, 4.7, 11.1, 11.2 |
| 31 | minor | `projects` event source did not exist | `ProjectStore.notify` (called on every write, create, import and delete) is wired by `App` to publish the `project` event and coalesce a `projects` list event (200 ms); that is the only source, and 4.14 and 6.2 point to it. | 2.9, 4.14, 6.2 |
| 32 | minor | Page timeout shorter than server waits | `api()` takes a per-call timeout, each at least the server's own wait: probe, settings and test 30 s, model list 35 s, large bodies 120 s, exports none, boot config 8 s, others 15 s. Engine requests stay outside `send()` so they never hold up ops. | 8.3, 8.8 |
| 33 | minor | Lost updates in prefs and `.env` | `Prefs.update(fn)` does one read-modify-write under the prefs lock and is the only way to change prefs; `Settings.write` re-reads `.env` under the settings lock; tests with 8 threads. | 2.8, 2.9, 3.5, 11.1 |
| 34 | minor | No-credentials case appears two ways | Both `CredentialsError` and the `TypeError('Could not resolve authentication method…')` map to `no_key` with the NO_KEY text; other `TypeError`s map to `error`; unit test for both and an API test of the production path (empty HOME, no `ANTHROPIC_CONFIG_DIR`). | 2.7, 11.1, 11.2 |
| 35 | minor | Proxy variables not removed in tests | `tests/conftest.py` removes every proxy variable, sets `NO_PROXY` for loopback, and test clients use `http.client`; the server is started with the same environment. | 11.2, 1.2 |
| 36 | minor | W3 undefined | W3 defined: `Checking which analysis engines are available…` while `SRV.cfg` is null; otherwise the `llmOK` branch or W2. | 8.8, 10.1 |
| 37 | minor | WP dependencies and test layout | WP4 lists its dependency on WP2 `scoring` with a reference-port shim until WP2 lands; WP1 split into WP1a (code, unblocks everyone) and WP1b (frozen goldens, needed only for merge); `tests/__init__.py` and `pythonpath = ["."]` added (owner WP1); `#jpNote` belongs to WP8 only. | 12, 1.2, 8.1 |
| 38 | minor | End-of-attempt rule could mark a stored result cancelled | A body that returned is `done` even after a late cancel; only a raised attempt can be `cancelled`, `waiting` or `failed`; while stopping, a returned body records `done`, a raised one stays `queued`; tests for both. | 4.11, 4.12, 11.1 |
| 39 | minor | Connect snapshots versus lines published meanwhile | `hub.connect` registers the Conn with a prelude buffer; snapshots are built with no hub lock; the four snapshot lines go first, then the buffered lines; `seq` lets the page drop job lines older than its snapshot; API test with ten streams. | 6.1, 2.11, 11.2 |
| 40 | minor | Every `ctx.save()` rewrote `jobs.json` under the queue lock | Snapshot under the queue lock, write under a separate jobs-file lock with `wseq`/`written_seq` so an older snapshot never overwrites a newer one; progress-only changes are not written on their own (E9); tests for both. | 3.4, 3.7, 11.1 |
| 41 | minor | `js_json` of integral floats >= 1e21 | Numbers always go through `js_num` (`1e21` -> `1e+21`, `-0.0` -> `0`), never `str(int(v))`; `True` -> `true`; golden from Node. | 2.1, 11.1, 11.3 |
| 42 | minor | stdlib server details (`allow_reuse_address` on Windows and others) | `allow_reuse_address = (os.name != 'nt')` (so a used port fails and the port-in-use hint shows on Windows too), `daemon_threads = True`, `request_queue_size = 64`, `server_bind` without `getfqdn`, the dual-stack bind of `::`, and the body limits are specified; one `Scheduler` thread (heap plus `Condition`) replaces per-event `threading.Timer` threads for coalescing, the janitor, probe refresh and settings work. | 5.1, 2.11 |

Not resolved: none. Decisions D1-D26 were all followed; the three new exception rows (E10-E12) are clarifications that
need no change to a decision beyond the wording given in their last column.

Integration (2026-12-09, after all packages were written): the deviations the packages recorded were brought into
the body where they change a shared interface or a stated rule: 2.7 (`validate_job`, the providers' `Output`, the
`anthropic` section passed to `client_for`/`map_error`, code `no_sdk`), 2.9 (`import_file` has no `keep_lock_free`; the
client lock is dropped when unused), 3.2 (the file holds the canonical form), 3.7 (the jobs-file lock may be taken
under a client lock, 4.6), 4.4 (fix3 3e0c07b's blockedBy rule and running-first `pending`, P13), 4.9 (the fourth later
note), 5.4 rule 3 (the match note is single-line), 5.5 (undo puts a removed story back at its old position), 8.4/8.7
(the page's `announced` revs; the preference migration runs on the first `jobs` event), 10.1-10.3 (rows for texts that
had none; the module and sink lists the string check uses), 11.5 (`rename`), 12 WP7 (the globals as built), 13.3
(P17 is in fix3). `strings/fates.json` was made again from 10.1-10.2.

Review fixes (2026-12-09, after the adversarial review of the port): the fixes are written into the sections they
change: 2.1 (`parse_json` reads integer literals as doubles; `js_json`/`js_num` write ints of 2**53 or more as the
double they stand for), 2.3 (`retryable` makes only a 4xx `api_error` final), 2.6 (the single-request read drops a
leftover checkpoint), 2.7 (Claude: an error event after HTTP 200, a stream without `message_stop`, lone surrogates, the
10 s connect limit; Ollama: the connect limit, socket-timeout-only idle timeout, the default port of an IPv6 host),
2.10 and 4.9 (`before_orig`: a fanfic stored before the original is compared exactly once), 2.11 (signal handlers
first in `App.start`; a data folder that cannot be used is a `StartError`; `Server.handle_error` is silent for a client
that resets a kept-alive connection), 3.2 (the shape check of project files), 8.4 (held job ends, status after
`hello` with a request under way), 8.7 (migration one tab at a time and resumable; the start message names the
environment and makes the page behind it inert), 8.8 (the new page names), 9.4 and 10.2 (the data-folder line, the
`.venv` hint, `The request could not be sent: …`), 10.1 (start message), 1.2 (`.gitignore`). `strings/fates.json` was
made again from 10.1-10.2.

Undo follow-up (2026-12-09, the two undo findings the review set aside): 5.5 steps 2 and 6 and the entry table (an added
story is removed while only jobs changed it, and the undo cancels its live jobs; restored comparisons are marked
stale after the original was analysed again; a restored text keeps the "edited after the last analysis" hint after a
re-analysis of another text), 2.2 (`edited_after`), 2.9 (`JOB_ONLY`, `JobWrites`, `Diff.orig_fp`,
`ProjectStore.job_writes`), 3.7 (the job-writes lock, a leaf), 4.8 and 4.13 (an analysis whose text an undo changed
under it sets `textEdited`; jobs record what they stored), 4.11 (`cancel_where` callers), 10.1 and 5.5 step 5 (the
undo toasts name analyses and comparisons as well as other tabs), 11.1, 11.2 and 11.5 (tests), 13.1 E13, 13.2 item 5.
`strings/fates.json` was made again from 10.1-10.2. After the check of that fix: `textEdited` follows the text's entry
and is not compared for an add; `JobWrites` tells a job's `an`/`al` from a hand edit (an add with hand-edited beats is
kept) and which text an analysis read (no false hint when the analysis is of the text put back).
